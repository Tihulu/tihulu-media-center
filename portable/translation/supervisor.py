#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Bounded parent supervisor for the standalone translation worker.

Separate from the ASR session supervisor on purpose: translation is *text*
work over cues that ASR already produced, so it shares no audio schema, no
ACK, no hold and no retiming. This module owns exactly one owned
`portable/translation/worker.py` child and at most one in-flight request.

Guarantees enforced here:

* one lazily spawned owned child, kept alive across adjacent requests;
* one outstanding request: a concurrent call fails closed with `worker_busy`;
* **a dedicated writer thread** plus an event/queue performs the stdin write,
  and a shared absolute monotonic deadline covers the write, the response and
  the first request's spawn and backend load. A blocked or full pipe therefore
  surfaces as a deadline/cancel, never a wedged caller thread;
* cancellation kills and reaps the child (shedding a write blocked on a full
  pipe), then joins every owned thread under a bound;
* the wire request is capped at 65536 bytes and the identity plus every cue is
  deep-copied before validation, so a caller mutating its own objects during
  inference cannot change request correlation;
* identity is the canonical four-field u64 decimal contract (zero allowed); the
  caller's provider is consulted before the request and again after the
  response, and a provider failure is a clean `identity_unavailable`;
* every response is validated strictly against the shapes the real worker
  emits: five keys with `error: null` on success, four keys with a non-null
  short code on a graceful error (which does not kill the session);
* failures terminate and reap **only** the owned child: every pipe closed, the
  bounded reader threads joined, stderr retained as a bounded 4 KiB ring that
  is never returned;
* translation never ACKs, holds, pauses or retimes anything.
"""
from __future__ import annotations

import json
import math
import os
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PORTABLE_DIR = Path(__file__).resolve().parents[1]
if str(PORTABLE_DIR) not in sys.path:
    sys.path.insert(0, str(PORTABLE_DIR))
# Read-only reuse of the shipped worker's validators. Importing them must not
# import the backend: worker.py imports .backend lazily inside its CLI path.
from translation.worker import (  # noqa: E402
    MAX_CUES, MAX_CUE_TEXT_BYTES, MAX_LINE_BYTES, u64_str, validate_cue,
    validate_identity, validate_language, valid_utf8_text,
)

STDERR_RING_LIMIT = 4096            # bounded stderr retention, never returned
STARTUP_DEADLINE_S = 120.0          # first request: spawn + backend load
INFERENCE_DEADLINE_S = 60.0         # every later request
COMBINED_FIRST_S = 150.0            # one shared absolute first-request ceiling
MAX_DEADLINE_S = COMBINED_FIRST_S   # a single bound may not exceed it
SPAWN_GRACE_S = 0.25                # bounded child-death detection window
WRITER_POLL_S = 0.05                # bounded wake-up while draining stdin
READ_POLL_S = 0.02
U32_MAX = 2 ** 32 - 1
SHORT_CODE = re.compile(r"[a-z][a-z0-9_]{0,39}")
SUCCESS_KEYS = {"ok", "request_id", "identity", "translations", "error"}
ERROR_KEYS = {"ok", "request_id", "identity", "error"}
# The shipped worker emits its startup refusal as a four-key error with BOTH
# request_id and identity null before any request is ever accepted. These are
# the only codes that form may carry; anything else is a protocol violation.
STARTUP_KEYS = frozenset({"bad_package_dir", "model_error", "package_not_found",
                          "backend_unavailable", "bad_language"})
CANCEL_CODE = re.compile(r"[a-z][a-z0-9_]{0,39}\Z")


class TranslationError(Exception):
    """Short, code-only failure; never carries raw paths or worker output."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def worker_path() -> str:
    """Path of the real translation worker CLI (never a stub, never a fixture)."""
    return str(PORTABLE_DIR / "translation" / "worker.py")


def validate_translation_config(*, python: Optional[str], package_dir: Optional[str],
                                source: Optional[str],
                                target: Optional[str]) -> Optional[str]:
    """Strict local validation before any spawn; never imports Argos."""
    if (not isinstance(python, str) or not python or len(python) > 1024
            or "\x00" in python or not os.path.isfile(python)):
        return "bad_python"
    if not isinstance(package_dir, str) or not package_dir or len(package_dir) > 1024:
        return "bad_package"
    if "://" in package_dir or not os.path.isdir(package_dir):
        return "bad_package"
    if not validate_language(source) or not validate_language(target):
        return "bad_language"
    if source == target:
        return "bad_language"
    return None


def build_worker_command(config: Dict[str, Any]) -> List[str]:
    """The production worker command line.

    This is also the documented test injection point: tests substitute a
    synthetic fixture command through ``unittest.mock.patch`` on this module
    global only. The production path never stubs a backend.
    """
    return [config["python"], worker_path(),
            "--package-dir", config["package_dir"],
            "--source", config["source"], "--target", config["target"]]


def validate_deadline(value: Any) -> Optional[str]:
    """A finite, strictly positive, bounded deadline in seconds."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "bad_deadline"
    if not math.isfinite(float(value)):
        return "bad_deadline"
    if not 0.0 < float(value) <= MAX_DEADLINE_S:
        return "bad_deadline"
    return None


def _pairs_unique(pairs):
    """Reject duplicate JSON keys at every nesting level (fail closed)."""
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise TranslationError("worker_protocol")
        result[key] = value
    return result


def _reject_constant(name: str) -> Any:
    raise TranslationError("worker_protocol")


def _snapshot(identity: Dict[str, str],
              cues: List[Dict[str, str]]) -> Tuple[Dict[str, str],
                                                   List[Dict[str, str]]]:
    """Deep-owned copies: caller mutation during inference cannot correlate."""
    copy = {key: identity[key] for key in identity}
    return copy, [dict(cue) for cue in cues]


class TranslationSupervisor:
    """One owned worker per identity; one outstanding request at a time."""

    def __init__(self, config: Dict[str, Any], *,
                 startup_deadline_s: float = STARTUP_DEADLINE_S,
                 inference_deadline_s: float = INFERENCE_DEADLINE_S) -> None:
        error = validate_translation_config(**config)
        if error:
            raise TranslationError(error)
        for deadline in (startup_deadline_s, inference_deadline_s):
            if validate_deadline(deadline):
                raise TranslationError("bad_deadline")
        self.config = dict(config)
        self.startup_deadline_s = float(startup_deadline_s)
        self.inference_deadline_s = float(inference_deadline_s)
        self.sequence = 0
        self.terminal: Optional[str] = None
        self.started = False
        self._requests = 0
        self._successful = False        # this worker has answered a request
        self._process: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()        # one outstanding request
        self._lifecycle = threading.RLock()  # start/cancel serialization
        self._responses: "queue.Queue" = queue.Queue(maxsize=2)
        self._writer: "queue.Queue" = queue.Queue(maxsize=1)
        self._writer_thread: Optional[threading.Thread] = None
        self._reader: Optional[threading.Thread] = None
        self._stderr: Optional[threading.Thread] = None
        self._stderr_ring: List[bytes] = []
        self._draining = threading.Event()
        self._deadline = threading.Event()
        self._terminal = threading.Event()   # set on any terminal failure

    # -- lifecycle ---------------------------------------------------------

    @property
    def worker(self) -> Optional[subprocess.Popen]:
        return self._process

    def __enter__(self) -> "TranslationSupervisor":
        self.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.cancel()

    def start(self) -> None:
        """Spawn the owned worker and its bounded reader threads."""
        if self.terminal:
            raise TranslationError(self.terminal)
        if self.started:
            return
        with self._lifecycle:
            if self.terminal:
                raise TranslationError(self.terminal)
            if self.started:
                return
            try:
                self._process = subprocess.Popen(
                    build_worker_command(self.config), stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    close_fds=True)
            except OSError as exc:
                raise TranslationError("worker_spawn_failed") from exc
            self._draining.set()
            self._deadline.clear()
            self._terminal.clear()
            self._successful = False     # a fresh worker has answered nothing
            self._stderr = threading.Thread(target=self._drain_stderr,
                                            daemon=True)
            # Reader threads from the spawn itself: nothing is ever read
            # synchronously, so a descendant holding a pipe cannot wedge start.
            self._reader = threading.Thread(target=self._read_stdout,
                                            daemon=True)
            self._writer_thread = threading.Thread(target=self._write_stdin,
                                                   daemon=True)
            self._stderr.start()
            self._reader.start()
            self._writer_thread.start()
            self.started = True

    def cancel(self, code: str = "worker_cancelled") -> None:
        """Kill and reap the owned worker; never blocks, always idempotent."""
        if not isinstance(code, str) or not CANCEL_CODE.fullmatch(code):
            code = "worker_cancelled"       # a caller-supplied code is untrusted
        if not self.terminal:
            self.terminal = code
        # The event is the wake-up: the response queue is never required to
        # carry the terminal error and is never drained here, so a waiter can
        # never miss the notification and wait out the whole deadline.
        self._terminal.set()
        self._deadline.set()                # shed a write blocked on a full pipe
        self._notify(TranslationError(code))
        # Drop a queued-but-unaccepted request and hand the writer its stop
        # sentinel, both without ever blocking this (shutdown) path.
        while True:
            try:
                self._writer.get_nowait()
            except queue.Empty:
                break
        try:
            self._writer.put_nowait(None)
        except queue.Full:              # pragma: no cover - writer is draining
            pass
        with self._lifecycle:
            self._kill_and_reap()
        self.started = False

    def _kill_and_reap(self) -> None:
        """Terminate the child, wait bounded, close pipes, join all threads."""
        process = self._process
        if process is None:
            return
        self._draining.clear()
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:   # pragma: no cover
                    process.wait(timeout=2)
        else:
            process.wait(timeout=2)         # already exited: reap immediately
        # Join the writer BEFORE stdin closes, so it cannot hold the pipe lock.
        if self._writer_thread is not None and self._writer_thread.ident is not None:
            self._writer_thread.join(timeout=2.0)
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass
        for thread in (self._reader, self._stderr):
            if thread is not None and thread.ident is not None:
                thread.join(timeout=2.0)     # pipe EOF releases a blocked reader
        self._reader = None
        self._stderr = None
        self._writer_thread = None
        self._process = None

    def _notify(self, item) -> None:
        """Never a blocking put: shutdown paths must not deadlock."""
        try:
            self._responses.put_nowait(item)
        except queue.Full:
            pass                            # the reader already signalled

    def _drain_queue(self) -> None:
        while True:
            try:
                self._responses.get_nowait()
            except queue.Empty:
                return

    # -- owned threads -----------------------------------------------------

    def _drain_stderr(self) -> None:
        process = self._process
        if process is None or process.stderr is None:
            return
        total = 0
        while self._draining.is_set():
            try:
                data = os.read(process.stderr.fileno(), 8192)
            except (OSError, ValueError):
                return
            if not data:
                return
            total += len(data)
            if total > STDERR_RING_LIMIT:
                total = STDERR_RING_LIMIT
            self._stderr_ring.append(data)
            while sum(map(len, self._stderr_ring)) > STDERR_RING_LIMIT:
                self._stderr_ring.pop(0)

    def _read_stdout(self) -> None:
        """Bounded line reader; on a full queue it fails the session closed."""
        process = self._process
        if process is None or process.stdout is None:
            return
        while True:
            try:
                line = process.stdout.readline(MAX_LINE_BYTES + 1)
            except (OSError, ValueError):
                self._notify(TranslationError("worker_closed"))
                return
            if not line:
                self._notify(TranslationError("worker_closed"))
                return
            if len(line) > MAX_LINE_BYTES or not line.endswith(b"\n"):
                self._notify(TranslationError("worker_oversized"))
                return
            try:
                self._responses.put_nowait(line)
            except queue.Full:
                # Never block the reader: the session is terminally failed.
                # The event (not the queue) is the authoritative signal, so an
                # already-queued response can never outrank the terminal.
                if not self.terminal:
                    self.terminal = "worker_protocol"
                self._terminal.set()
                self._notify(TranslationError("worker_protocol"))
                return

    def _write_stdin(self) -> None:
        """The only thread that touches stdin; all writes are deadline-bounded."""
        while True:
            item = self._writer.get()
            if item is None:
                return
            wire = item
            process = self._process
            if process is None or process.stdin is None:
                return
            view = memoryview(wire)
            try:
                while view:
                    if self._deadline.is_set():
                        return                     # the caller is shedding us
                    written = process.stdin.write(view)
                    if written is None:
                        time.sleep(WRITER_POLL_S)
                        continue
                    view = view[written:]
                process.stdin.flush()
            except (OSError, ValueError):
                return                              # the pipe is gone; reap covers it
            finally:
                self._writer.task_done()

    # -- requests ----------------------------------------------------------

    def next_request_id(self) -> str:
        self.sequence += 1
        if self.sequence > U32_MAX:
            self.cancel("worker_counter_exhausted")
            raise TranslationError("worker_counter_exhausted")
        return str(self.sequence)

    def request(self, *, identity: Dict[str, str], cues: List[Dict[str, str]],
                source: str, target: str,
                current_identity_provider=None) -> Dict[str, Any]:
        """Translate one bounded batch of cues; returns source-timed cues."""
        if current_identity_provider is None:
            raise TranslationError("no_identity_provider")
        try:
            before = current_identity_provider()
        except Exception:
            raise TranslationError("identity_unavailable") from None
        # Outbound guards, all before the worker is touched.
        identity, cues = _snapshot(identity, cues)
        if not validate_identity(identity):
            raise TranslationError("bad_identity")
        if identity != before:
            raise TranslationError("stale_response")   # already superseded
        if (not isinstance(cues, list) or not cues or len(cues) > MAX_CUES):
            raise TranslationError("bad_cues")
        seen = set()
        for cue in cues:
            if not validate_cue(cue) or cue["cue_id"] in seen:
                raise TranslationError("bad_cues")
            seen.add(cue["cue_id"])
        if (not validate_language(source) or not validate_language(target)
                or source != self.config["source"]
                or target != self.config["target"]):
            raise TranslationError("bad_language")
        if not self._lock.acquire(blocking=False):
            raise TranslationError("worker_busy")
        try:
            self._reject_unsolicited()
            request_id = self.next_request_id()
            payload = {"request_id": request_id, "identity": identity,
                       "cues": [dict(cue) for cue in cues],
                       "source": source, "target": target}
            wire = (json.dumps(payload) + "\n").encode("utf-8")
            if len(wire) > MAX_LINE_BYTES:
                raise TranslationError("request_too_long")
            deadline_s = self.startup_deadline_s if self._requests == 0 \
                else self.inference_deadline_s
            if self._requests == 0:
                # One combined ceiling for spawn + backend load + inference.
                deadline_s = min(COMBINED_FIRST_S,
                                 deadline_s + self.inference_deadline_s)
            self._requests += 1
            # The clock starts BEFORE the spawn, so the very same absolute
            # deadline covers the write, the response and a first-request
            # spawn plus backend load.
            started = time.monotonic()
            deadline = started + deadline_s
            if not self.started:
                self.start()
            self._deadline.clear()
            self._terminal.clear()
            # The hand-off itself is bounded by the SAME absolute deadline:
            # a writer still blocked on a previous pipe cannot wedge the caller.
            try:
                self._writer.put(wire, timeout=max(0.0, deadline - time.monotonic()))
            except queue.Full:
                self.cancel("worker_timeout")
                raise TranslationError("worker_timeout") from None
            response = self._await(max(0.0, deadline - time.monotonic()))
            return self._validate(response, request_id, identity, cues,
                                  current_identity_provider)
        finally:
            self._lock.release()

    def _reject_unsolicited(self) -> None:
        """Unsolicited stdout data or EOF fails closed, never ignored.

        One persistent worker answers exactly one response per request, so a
        non-empty queue at request start means an unsolicited line or a failed
        reader. The session fails closed instead of discarding evidence.
        """
        try:
            self._responses.get_nowait()
        except queue.Empty:
            return
        self.cancel("worker_protocol")
        raise TranslationError("worker_protocol")

    def _await(self, deadline_s: float) -> Dict[str, Any]:
        # CANCEL wins: the terminal event is observed before anything is
        # published, so a queued response can never survive a cancel.
        while True:
            if self._terminal.is_set() and self._responses.empty():
                # Observed by the request thread, never by a reader: reap here.
                self.cancel(self.terminal or "worker_cancelled")
                raise TranslationError(self.terminal or "worker_cancelled")
            budget = min(0.05, max(0.0, deadline_s))
            try:
                item = self._responses.get(timeout=budget)
            except queue.Empty:
                deadline_s -= budget
                if deadline_s <= 0 or self._terminal.is_set():
                    self.cancel("worker_timeout")
                    raise TranslationError("worker_timeout") from None
                continue
            break
        if isinstance(item, TranslationError):
            # Observed by the request thread: reap the owned child here.
            code = self.terminal or item.code
            self.cancel(code)
            raise TranslationError(code)
        try:
            response = json.loads(item.decode("utf-8"),
                                  object_pairs_hook=_pairs_unique,
                                  parse_constant=_reject_constant)
        except (UnicodeDecodeError, ValueError, TranslationError):
            self.cancel("worker_protocol")
            raise TranslationError("worker_protocol") from None
        if not isinstance(response, dict):
            self.cancel("worker_protocol")
            raise TranslationError("worker_protocol") from None
        return response

    def _check_fresh(self, identity: Dict[str, str], provider) -> None:
        """Re-check the live identity before anything is published."""
        try:
            after = provider()
        except Exception:
            # In-flight: the identity can no longer be proven, so the owned
            # worker is reaped rather than left serving a superseded session.
            self.cancel("identity_unavailable")
            raise TranslationError("identity_unavailable") from None
        if after != identity:
            self.cancel("stale_response")
            raise TranslationError("stale_response")

    def _validate(self, response: Dict[str, Any], request_id: str,
                  identity: Dict[str, str], cues: List[Dict[str, str]],
                  provider) -> Dict[str, Any]:
        """Strict validation against the real worker's two response shapes."""
        # Nothing is published once a terminal failure was observed: a cancel
        # or a queue-full reader always wins over a queued valid response.
        if self._terminal.is_set():
            # CANCEL wins over a queued valid response, and it is reaped.
            self.cancel(self.terminal or "worker_cancelled")
            raise TranslationError(self.terminal or "worker_cancelled")
        if not isinstance(response.get("ok"), bool):
            self.cancel("worker_protocol")
            raise TranslationError("worker_protocol")
        if response["ok"]:
            if set(response) != SUCCESS_KEYS or response["error"] is not None:
                self.cancel("worker_protocol")
                raise TranslationError("worker_protocol")
        elif (set(response) != ERROR_KEYS
                or not isinstance(response["error"], str)
                or not SHORT_CODE.fullmatch(response["error"])):
            self.cancel("worker_protocol")
            raise TranslationError("worker_protocol")
        # The startup form is only valid for a worker that has never answered:
        # both identifiers null and an allowlisted code. Its own code is
        # propagated — never mislabelled as a stale session — and nothing is
        # published for it.
        if (not response["ok"] and not self._successful
                and response["request_id"] is None
                and response["identity"] is None
                and response["error"] in STARTUP_KEYS):
            self.cancel(response["error"])
            raise TranslationError(response["error"])
        if response["request_id"] != request_id:
            self.cancel("stale_response")      # wrong correlation
            raise TranslationError("stale_response")
        if response["identity"] != identity:
            self.cancel("stale_response")
            raise TranslationError("stale_response")
        if not response["ok"]:
            # A graceful per-request error is a valid response, not a protocol
            # violation: the session survives and the short code is surfaced.
            code = response["error"]
            if not SHORT_CODE.fullmatch(code):
                self.cancel("worker_protocol")
                raise TranslationError("worker_protocol")
            # The live identity is re-checked BEFORE the code propagates, so a
            # stale session is cancelled and reaped rather than being reported
            # as a translation failure.
            self._check_fresh(identity, provider)
            raise TranslationError(code)
        translations = response["translations"]
        if not isinstance(translations, list) or len(translations) != len(cues):
            self.cancel("worker_protocol")
            raise TranslationError("worker_protocol")
        for entry in translations:
            if not isinstance(entry, dict) or set(entry) != {"cue_id", "text"}:
                self.cancel("worker_protocol")
                raise TranslationError("worker_protocol")
            if not isinstance(entry["cue_id"], str) or not u64_str(entry["cue_id"]):
                self.cancel("worker_protocol")
                raise TranslationError("worker_protocol")
            text = entry["text"]
            if (not isinstance(text, str) or not text
                    or not valid_utf8_text(text)
                    or len(text.encode("utf-8")) > MAX_CUE_TEXT_BYTES):
                self.cancel("worker_protocol")
                raise TranslationError("worker_protocol")
        if [entry["cue_id"] for entry in translations] != [
                cue["cue_id"] for cue in cues]:
            self.cancel("worker_protocol")     # exact set, request order
            raise TranslationError("worker_protocol")
        self._check_fresh(identity, provider)
        self._successful = True          # this worker has now answered
        # Source-timed cues: the original interval preserved, text replaced.
        return {"identity": dict(identity),
                "translations": [
                    {"cue_id": cue["cue_id"], "start_ms": cue["start_ms"],
                     "end_ms": cue["end_ms"],
                     "text": translation["text"]}
                    for cue, translation in zip(cues, translations)]}


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit("library only; no CLI entry point")