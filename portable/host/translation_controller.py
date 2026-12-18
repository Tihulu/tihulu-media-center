#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional translation controller for the Portable Next host.

Implements docs/portable-next/TRANSLATION-HOST-CONTRACT.md:

* an independent controller thread owning ONE `TranslationSupervisor`
  (one owned translation worker process), with at most one in-flight batch
  plus one coalesced pending batch, bounded to 64 cues and the wire cap;
* the host assigns stable per-identity decimal `cue_id`s from a bounded
  counter (u64 overflow fails closed as `queue_full`, never wraps). A cue
  already queued, in flight or published is never re-translated, and the
  bounded horizon is expired by the ACTUAL Rust playhead - never silently
  evicted while unexpired;
* never sends a Rust hold/ACK/pause/resume intent and never decodes audio:
  it consumes only ASR cues that already passed the fresh four-field
  identity gate in `AnalysisController._publish_and_settle`;
* no additional ACK exists: every newly published ASR batch - including
  normal prefetch windows - is eligible;
* a fresh four-field Rust identity is checked before submit AND before
  publication, so a stale translation can never publish or survive;
* every activation (start/stop/invalidate) carries an internal serial, so
  an in-flight batch from a superseded activation is rejected even when the
  Rust identity itself is unchanged (a Stop/Start race);
* published cues are MERGED and expired by the real playhead, so the
  current caption survives a future prefetch batch until its interval ends;
* a translation error clears ONLY translation state and disables
  translation; ASR is untouched and never auto-restarts;
* cancellation is prompt and bounded, and dispatched OUTSIDE every lock: no
  bridge call is ever made while this controller's lock is held, so the
  analysis snapshot path can never deadlock against it.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

# The translation PACKAGE lives in portable/translation. This file's name
# deliberately differs from the package name: a host file called
# translation.py would shadow the package whenever portable/host precedes
# portable/ on sys.path (the shipped runner and the host CLI both do), which
# broke the supervisor import. Make portable/ importable under its real name
# so the documented test injection point
# (translation.supervisor.build_worker_command) stays the single patch target.
_PORTABLE_DIR = str(Path(__file__).resolve().parents[1])
if _PORTABLE_DIR not in sys.path:
    sys.path.insert(0, _PORTABLE_DIR)

from translation.supervisor import TranslationSupervisor  # noqa: E402

U64_MAX = 2 ** 64 - 1
MAX_CUES = 64                     # bounded batch, published horizon and map
STATUS_IDLE = "idle"
STATUS_ANALYZING = "analyzing"
STATUS_READY = "ready"
STATUS_ERROR = "error"
SHUTDOWN_TIMEOUT_S = 5.0
IDENTITY_KEYS = ("media", "epoch", "revision", "generation")

# A superseded activation or an explicit stop is NOT a translation failure;
# identity_unavailable fails closed (no infinite background retries);
# stale_response recovers only when a NEW session fans out explicitly.
SILENT_CODES = frozenset({"worker_cancelled", "translation_stopped",
                          "stale_response"})
FAIL_CLOSED_CODES = frozenset({"identity_unavailable"})


def translation_config_dict(*, python: Optional[str],
                            package_dir: Optional[str],
                            source: Optional[str],
                            target: Optional[str]) -> Optional[Dict[str, str]]:
    """All four explicit values, or None when translation is unconfigured.

    All-or-none: a partial configuration is rejected before any bind.
    """
    values = (python, package_dir, source, target)
    if all(value is None for value in values):
        return None
    if any(value is None for value in values):
        return {"__error__": "bad_translation_config"}
    if any(not isinstance(value, str) or not value for value in values):
        return {"__error__": "bad_translation_config"}
    return {"python": python, "package_dir": package_dir,
            "source": source, "target": target}


class TranslationController:
    """One owned translation worker; bounded, ASR-fed, Rust-gated."""

    def __init__(self, *, config: Dict[str, str],
                 identity_provider: Callable[[], Optional[Dict[str, str]]],
                 position_provider: Optional[Callable[[], Optional[int]]] = None,
                 startup_deadline_s: float = 120.0,
                 inference_deadline_s: float = 60.0) -> None:
        self.config = dict(config)
        self._identity_provider = identity_provider
        self._position_provider = position_provider
        self._startup_deadline_s = float(startup_deadline_s)
        self._inference_deadline_s = float(inference_deadline_s)
        self._condition = threading.Condition(threading.RLock())
        self._enabled = False
        self._status = STATUS_IDLE
        self._error: Optional[str] = None
        self._identity: Optional[Dict[str, str]] = None
        self._cues: List[Dict[str, str]] = []
        self._pending: Optional[Dict[str, Any]] = None
        self._inflight: Optional[Dict[str, Any]] = None
        # Bounded per-identity horizon and id bookkeeping.
        self._cue_map: "OrderedDict[tuple, str]" = OrderedDict()
        self._reserved: "OrderedDict[str, None]" = OrderedDict()
        self._done: "OrderedDict[str, int]" = OrderedDict()
        self._next_cue_id = 1
        # Activation serial: bumped by start/stop/invalidate/shutdown so an
        # in-flight batch can never publish for a superseded activation.
        self._activation = 0
        self._supervisor: Optional[TranslationSupervisor] = None
        self._quit = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        """Start the controller thread; spawns no worker and loads no model."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._quit.clear()
        self._thread = threading.Thread(target=self._loop,
                                        name="tihulu-translation",
                                        daemon=True)
        self._thread.start()

    def shutdown(self, timeout: float = SHUTDOWN_TIMEOUT_S) -> bool:
        """Stop the thread, then the owned worker.

        The owned worker is cancelled FIRST (bounded, outside every lock) so
        a blocked request unwinds, then the thread is joined until it really
        ends. The reference is only dropped once the thread is provably
        dead; a survivor keeps its reference for a later bounded retry.
        """
        with self._condition:
            self._activation += 1
            self._reset_locked()
            self._quit.set()
        self._wake.set()
        self._cancel_supervisor()          # prompt: unblocks the request
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            deadline = time.monotonic() + max(0.0, timeout)
            while thread.is_alive():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                thread.join(timeout=remaining)
            if thread.is_alive():
                return False               # bounded: never silently dropped
        self._thread = None
        return True

    # -- HTTP actions -------------------------------------------------------

    def start_translation(self) -> Dict[str, Any]:
        """Explicit Start only: ASR must already be enabled by the caller.

        The activation is bumped here too, so an in-flight batch from a
        previous activation can never publish into the new one.
        """
        with self._condition:
            self._activation += 1
            self._enabled = True
            self._error = None
            self._identity = None
            self._cues = []
            self._pending = None
            self._inflight = None
            self._cue_map = OrderedDict()
            self._reserved = OrderedDict()
            self._done = OrderedDict()
            self._next_cue_id = 1
            self._status = STATUS_IDLE
        self._wake.set()
        return self.snapshot()

    def stop_translation(self) -> Dict[str, Any]:
        """Explicit Stop: cancel the owned worker, clear translation only."""
        with self._condition:
            self._activation += 1
            self._reset_locked()
            self._enabled = False
        self._cancel_supervisor()          # outside the lock: no publication
        return self.snapshot()

    # -- ASR fanout (called from the analysis thread, never blocking) -------

    def submit_cues(self, *, identity: Dict[str, str],
                    cues: List[Dict[str, str]]) -> None:
        """Queue one ASR cue batch; returns immediately, never translates."""
        if not identity or not cues:
            return
        # The playhead read happens BEFORE the lock: no bridge call is ever
        # made while this controller's condition is held.
        position = self._position_ms()
        overflow = False
        with self._condition:
            if not self._enabled or self._status == STATUS_ERROR:
                return
            if self._identity is not None and identity != self._identity:
                self._reset_locked()
                self._activation += 1
            self._identity = dict(identity)
            prepared = self._assign_ids_locked(cues, position)
            if prepared is None:
                overflow = True             # queue_full already failed closed
            elif not self._merge_pending_locked(prepared):
                overflow = True
            elif self._inflight is None and self._status != STATUS_ANALYZING:
                self._status = STATUS_ANALYZING
        if overflow:
            # Terminal overflow cancels the owned worker promptly.
            self._cancel_supervisor()
            return
        self._wake.set()

    def on_session_change(self) -> None:
        """ASR stop/error/source drift: drop translation state and cancel.

        The cancellation is prompt and bounded and runs OUTSIDE every lock,
        so the analysis pump never waits on a join while holding its own
        condition; the owned worker dies and the in-flight request unwinds
        within the supervisor's bounded await budget.
        """
        with self._condition:
            self._activation += 1
            self._reset_locked()
        self._cancel_supervisor()

    # -- state ---------------------------------------------------------------

    def snapshot(self) -> Dict[str, Any]:
        with self._condition:
            return {
                "configured": True,
                "enabled": self._enabled,
                "status": self._status,
                "error": self._error,
                "source": self.config["source"],
                "target": self.config["target"],
                "identity": dict(self._identity) if self._identity else None,
                "cues": [dict(cue) for cue in self._cues],
            }

    # -- bounded cue-id bookkeeping -------------------------------------------

    def _new_id_locked(self) -> Optional[str]:
        if self._next_cue_id > U64_MAX:
            self._queue_full_locked()
            return None
        cue_id = str(self._next_cue_id)
        self._next_cue_id += 1
        self._reserved[cue_id] = None
        while len(self._reserved) > MAX_CUES:
            self._reserved.popitem(last=False)
        return cue_id

    def _assign_ids_locked(self, cues: List[Dict[str, str]],
                           position: Optional[int]
                           ) -> Optional[List[Dict[str, str]]]:
        """Assign ids to NEW cues only; never re-queue known work.

        A cue is known when its interval/text maps to an id that is still
        queued, in flight or already published (unexpired). Expired
        horizons are purged by the actual playhead before anything is
        dropped, and an unexpired overflow fails closed instead of being
        silently evicted.
        """
        self._expire_locked(position)
        prepared: List[Dict[str, str]] = []
        for cue in cues:
            key = (cue["start_ms"], cue["end_ms"], cue["text"])
            cue_id = self._cue_map.get(key)
            if cue_id is not None and (cue_id in self._reserved
                                       or cue_id in self._done):
                continue                    # already queued, in flight or done
            if cue_id is None:
                if len(self._cue_map) >= MAX_CUES:
                    self._queue_full_locked()
                    return None
                cue_id = self._new_id_locked()
                if cue_id is None:
                    return None
                self._cue_map[key] = cue_id
            prepared.append({"cue_id": cue_id,
                             "start_ms": cue["start_ms"],
                             "end_ms": cue["end_ms"],
                             "text": cue["text"]})
        return prepared

    def _merge_pending_locked(self, prepared: List[Dict[str, str]]) -> bool:
        if self._pending is None:
            candidate = list(prepared)
        else:
            known = {cue["cue_id"] for cue in self._pending["cues"]}
            candidate = self._pending["cues"] + [
                cue for cue in prepared if cue["cue_id"] not in known]
        merged: "OrderedDict[str, Dict[str, str]]" = OrderedDict()
        for cue in candidate:
            merged.setdefault(cue["cue_id"], cue)
        if len(merged) > MAX_CUES:
            self._queue_full_locked()
            return False
        self._pending = {"activation": self._activation,
                         "identity": dict(self._identity),
                         "cues": list(merged.values())}
        return True

    def _queue_full_locked(self) -> None:
        """Terminal queue overflow: explicit, never a silent drop."""
        self._pending = None
        self._inflight = None
        self._cues = []
        self._status = STATUS_ERROR
        self._error = "queue_full"
        self._enabled = False
        self._cue_map = OrderedDict()
        self._reserved = OrderedDict()
        self._done = OrderedDict()

    def _reset_locked(self) -> None:
        self._identity = None
        self._cues = []
        self._pending = None
        self._inflight = None
        self._cue_map = OrderedDict()
        self._reserved = OrderedDict()
        self._done = OrderedDict()
        self._next_cue_id = 1
        if self._status not in (STATUS_ERROR, STATUS_IDLE):
            self._status = STATUS_IDLE

    def _fail_locked(self, code: str) -> None:
        """Terminal translation failure: translation-only, ASR untouched."""
        self._error = code
        self._status = STATUS_ERROR
        self._enabled = False
        self._cues = []
        self._pending = None
        self._inflight = None

    def _expire_locked(self, position: Optional[int]) -> None:
        """Purge the bounded horizon and the published list by playhead."""
        if position is None:
            return
        for key in [key for key, _id in self._cue_map.items()
                    if int(key[1]) <= position]:
            del self._cue_map[key]
        for cue_id in [key for key, end in self._done.items()
                       if end <= position]:
            del self._done[cue_id]
        self._cues = [cue for cue in self._cues
                      if int(cue["end_ms"]) > position]
        if len(self._cues) > MAX_CUES:
            self._cues = self._cues[-MAX_CUES:]

    # -- provider reads (NEVER under this controller's lock) ------------------

    def _fresh_identity(self) -> Optional[Dict[str, str]]:
        try:
            identity = self._identity_provider()
        except Exception:
            return None
        return self._canonical_identity(identity)

    def _position_ms(self) -> Optional[int]:
        if self._position_provider is None:
            return None
        try:
            position = self._position_provider()
        except Exception:
            return None
        if type(position) is not int or position < 0:
            return None
        return position

    @staticmethod
    def _canonical_identity(identity: Any) -> Optional[Dict[str, str]]:
        """The full four-field Rust identity, validated by the worker's own
        canonical validator semantics: decimal strings, never fabricated."""
        if not isinstance(identity, dict) or set(identity) != set(IDENTITY_KEYS):
            return None
        from translation.worker import validate_identity
        if not validate_identity(identity):
            return None
        return {key: identity[key] for key in IDENTITY_KEYS}

    # -- worker thread ---------------------------------------------------------

    def _loop(self) -> None:
        while not self._quit.is_set():
            self._wake.wait(timeout=0.05)   # bounded: prompt cancellation
            self._wake.clear()
            if self._quit.is_set():
                return
            batch = self._take_pending()
            if batch is not None:
                self._process(batch)
                continue
            self._expire_published()        # no batch: keep the list fresh

    def _expire_published(self) -> None:
        """Purge expired published cues by the ACTUAL Rust playhead.

        The bridge read happens before the lock is taken, so a snapshot held
        by the analysis thread can never deadlock against this controller.
        """
        position = self._position_ms()
        if position is None:
            return
        with self._condition:
            if not self._enabled and not self._cues:
                return
            self._expire_locked(position)

    def _take_pending(self) -> Optional[Dict[str, Any]]:
        with self._condition:
            if self._pending is None or not self._enabled:
                return None
            batch = self._pending
            self._pending = None
            self._inflight = batch
            self._status = STATUS_ANALYZING
            return batch

    def _process(self, batch: Dict[str, Any]) -> None:
        try:
            supervisor = self._ensure_supervisor()
            response = supervisor.request(
                identity=batch["identity"],
                cues=[dict(cue) for cue in batch["cues"]],
                source=self.config["source"], target=self.config["target"],
                current_identity_provider=self._fresh_identity)
        except Exception as error:                     # TranslationError etc.
            self._handle_failure(getattr(error, "code", "translate_failed"),
                                 batch["activation"])
            return
        self._publish(batch, response)

    def _publish(self, batch: Dict[str, Any], response: Dict[str, Any]) -> None:
        """Publish only while the CURRENT activation and Rust identity hold.

        All provider reads happen BEFORE the lock is taken, so no bridge call
        is ever made while this condition is held.
        """
        fresh = self._fresh_identity()
        position = self._position_ms()
        translations = response.get("translations")
        if not isinstance(translations, list):
            self._handle_failure("translate_failed", batch["activation"])
            return
        with self._condition:
            self._inflight = None
            if batch["activation"] != self._activation:
                return          # superseded by start/stop/invalidate: silent
            if not self._enabled:
                return          # stopped: no publication at all
            if (fresh is None or batch["identity"] != self._identity
                    or response.get("identity") != batch["identity"]
                    or fresh != self._identity):
                # A seek/reopen/apply superseded this work mid-flight.
                self._reset_locked()
                return
            self._expire_locked(position)
            published = self._build_published_locked(batch, translations)
            if published is None:
                self._fail_locked("translate_failed")
                return
            merged: "OrderedDict[str, Dict[str, str]]" = OrderedDict()
            for cue in self._cues + published:
                merged[cue["cue_id"]] = cue
            ordered = sorted(merged.values(),
                             key=lambda cue: int(cue["start_ms"]))
            if position is not None:
                ordered = [cue for cue in ordered
                           if int(cue["end_ms"]) > position]
            self._cues = ordered[-MAX_CUES:]
            for cue in published:
                self._done[cue["cue_id"]] = int(cue["end_ms"])
                self._reserved.pop(cue["cue_id"], None)
            while len(self._done) > MAX_CUES:
                self._done.popitem(last=False)
            self._status = STATUS_READY if self._pending is None \
                else STATUS_ANALYZING
        self._wake.set()

    def _build_published_locked(self, batch: Dict[str, Any],
                                translations: List[Any]
                                ) -> Optional[List[Dict[str, str]]]:
        by_id = {cue["cue_id"]: cue for cue in batch["cues"]}
        published: List[Dict[str, str]] = []
        for item in translations:
            if not isinstance(item, dict):
                return None
            cue_id = item.get("cue_id")
            text = item.get("text")
            source = by_id.get(cue_id)
            if source is None or not isinstance(text, str):
                return None
            try:
                encoded = text.encode("utf-8")
            except UnicodeEncodeError:
                return None
            if len(encoded) > 400:
                return None
            published.append({"cue_id": cue_id,
                              "start_ms": source["start_ms"],
                              "end_ms": source["end_ms"],
                              "text": text})
        if len(published) != len(batch["cues"]):
            return None
        return published

    def _handle_failure(self, code: str, activation: int) -> None:
        """A worker failure: fail closed, recover or stay silent per code."""
        with self._condition:
            self._inflight = None
            if activation != self._activation:
                return          # superseded by start/stop/invalidate
            if code in SILENT_CODES:
                if code == "stale_response":
                    # Recovery is explicit: the next session's fanout only.
                    self._reset_locked()
            elif code in FAIL_CLOSED_CODES:
                self._fail_locked(code)     # never an infinite background retry
            else:
                self._fail_locked(code)
        self._cancel_supervisor()      # a retry gets a fresh owned worker

    def _ensure_supervisor(self) -> TranslationSupervisor:
        with self._condition:
            if self._supervisor is None:
                self._supervisor = TranslationSupervisor(
                    dict(self.config),
                    startup_deadline_s=self._startup_deadline_s,
                    inference_deadline_s=self._inference_deadline_s)
            return self._supervisor

    def _cancel_supervisor(self) -> None:
        """Bounded cancellation, dispatched outside every controller lock."""
        with self._condition:
            supervisor = self._supervisor
            self._supervisor = None
            self._inflight = None
        if supervisor is not None:
            try:
                supervisor.cancel("translation_stopped")
            except Exception:
                pass
