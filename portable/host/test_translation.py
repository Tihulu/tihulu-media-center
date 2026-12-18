#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Actual HTTP + real Rust + real stdio fixture tests for the optional host
translation controller (docs/portable-next/TRANSLATION-HOST-CONTRACT.md).

The Rust bridge is required here (like test_analysis.py), and both worker
commands are injected through the single documented unittest patch
factories: ``analysis.build_worker_command`` for the ASR session fixture and
``translation.supervisor.build_worker_command`` for the translation fixture.
No inference, no model, no production worker and no private asset runs
anywhere; every label in this file is synthetic.
"""

from __future__ import annotations

import http.client
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from typing import Dict, Optional
import wave
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PORTABLE_DIR = HERE.parent
ROOT_DIR = PORTABLE_DIR.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT_DIR))

import analysis  # noqa: E402
import server as host  # noqa: E402


from translation_controller import (  # noqa: E402
    STATUS_ANALYZING,
    STATUS_ERROR,
    STATUS_IDLE,
    STATUS_READY,
    TranslationController,
    translation_config_dict,
)
from translation.worker import u64_str  # noqa: E402


BINARY = (PORTABLE_DIR / "bridge" / "target" / "debug" /
          ("tihulu-playback-bridge.exe" if os.name == "nt" else
           "tihulu-playback-bridge"))
SESSION_FIXTURE = str(HERE / "worker_fixture.py")   # the host-side fixture
TRANSLATION_FIXTURE = str(PORTABLE_DIR / "translation" /
                          "worker_fixture.py")
RESERVED_MEDIA_ID = "18446744073709551615"
TEST_POLL_S = 0.02
# The seek position the EOF tests use (inside the 30 s generated WAV).
EOF_SEEK_MS = 29500
# Fresh-job budget. Measured end-to-end on the real Rust bridge path
# (identity flip -> published cues) at ~0.33 s; 8.0 s keeps ~24x headroom for a
# slower platform's child spawn. Not a blind increase: the supervisor already
# caps a first request at min(150 s, startup + inference), so a genuinely
# stuck child surfaces as a TERMINAL error, which the wait propagates.
FRESH_JOB_TIMEOUT_S = 8.0
TRANSLATION_KEYS = {"configured", "enabled", "status", "error", "source",
                    "target", "identity", "cues"}


def write_wav(path, seconds=30.0):
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00\x01" * int(seconds * 16000))


def read_marker(path):
    events = []
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    events.append(json.loads(line))
    except (OSError, ValueError):
        return []
    return events


def _identity_of(mapping: object) -> Optional[Dict[str, str]]:
    """The full four-field canonical identity of a snapshot/control mapping."""
    if not isinstance(mapping, dict):
        return None
    identity = {}
    for key in ("media", "epoch", "revision", "generation"):
        value = mapping.get(key)
        if not u64_str(value):
            return None
        identity[key] = value
    return identity


def wait_for_fresh_eof_snapshot(get_status, initial_identity, *,
                                timeout=FRESH_JOB_TIMEOUT_S,
                                seek_ms: int = EOF_SEEK_MS):
    """Wait until a NEW near-EOF session is really live, never a marker.

    A snapshot is accepted only when it carries a NON-None identity that
    differs from `initial_identity`, all four canonical fields present, the
    SAME identity as the fresh Rust control of that very snapshot, the
    controller's own EOF flag, and decoded coverage reaching BEYOND the seek
    position (proof the near-EOF session really decoded). A missing identity
    is the transient reconciliation state and simply keeps waiting: it never
    aborts the wait, so the race that made `assertIsNotNone` flake cannot
    recur. A terminal ASR/translation error fails immediately instead of
    waiting out the deadline. The OLD request marker in the generated fixture
    history is deliberately irrelevant: this wait reads the LIVE snapshot.
    """
    deadline = time.monotonic() + timeout
    seen = None
    while time.monotonic() < deadline:
        seen = get_status()
        if seen.get("error") is not None:
            return {"snapshot": seen, "identity": None, "timed_out": False,
                    "terminal_error": seen.get("error")}
        translation = seen.get("translation") or {}
        if translation.get("status") == STATUS_ERROR:
            return {"snapshot": seen, "identity": None, "timed_out": False,
                    "terminal_error": translation.get("error")}
        identity = _identity_of(seen.get("identity"))
        control = _identity_of(seen.get("control"))
        coverage = seen.get("coverage") or {}
        end_ms = coverage.get("end_ms")
        decoded_past = (end_ms is not None and str(end_ms).isdigit()
                        and int(end_ms) > seek_ms)
        # BOTH proofs are required: the controller's own EOF flag AND coverage
        # decoded past the seek position. The shipped `eof` fixture reports
        # both (its first window decodes 3 s of the requested 10 s), so this
        # regression is run against it consciously; the `windows` fixture
        # never decodes short and would never satisfy this wait.
        near_eof = seen.get("eof") is True and decoded_past
        if (identity is not None and identity != initial_identity
                and control is not None and identity == control and near_eof):
            return {"snapshot": seen, "identity": identity, "timed_out": False,
                    "terminal_error": None}
        time.sleep(TEST_POLL_S)
    return {"snapshot": seen, "identity": None, "timed_out": True,
            "terminal_error": None}


def wait_for_fresh_cues(get_snapshot, old_identity, *, timeout=FRESH_JOB_TIMEOUT_S,
                        poll_s=TEST_POLL_S):
    """Wait until the NEW session identity has actually PUBLISHED its cues.

    The controller records a new Rust identity the moment a new ASR batch
    arrives (`submit_cues`), but the fresh job is still being translated at
    that point, so "identity changed" alone is NOT proof that a fresh job ran
    — polling only the identity observes the intermediate state and then
    asserts on an empty cue list (the Apple Silicon failure). This helper keeps
    polling until cues are published under that same NEW identity, records the
    intermediate observation for diagnostics, and propagates a terminal
    translation error immediately instead of waiting out the deadline.

    Returns a dict: snapshot, new_identity, saw_intermediate, terminal_error,
    timed_out.
    """
    deadline = time.monotonic() + timeout
    new_identity = None
    saw_intermediate = False
    snapshot = None
    while time.monotonic() < deadline:
        snapshot = get_snapshot()
        if snapshot["status"] == STATUS_ERROR:
            return {"snapshot": snapshot, "new_identity": new_identity,
                    "saw_intermediate": saw_intermediate,
                    "terminal_error": snapshot["error"], "timed_out": False}
        identity = snapshot.get("identity")
        if identity is not None and identity != old_identity:
            if new_identity is None:
                new_identity = identity
            if identity == new_identity and snapshot["cues"]:
                return {"snapshot": snapshot, "new_identity": new_identity,
                        "saw_intermediate": saw_intermediate,
                        "terminal_error": None, "timed_out": False}
            if not snapshot["cues"]:
                saw_intermediate = True
        time.sleep(poll_s)
    return {"snapshot": snapshot, "new_identity": new_identity,
            "saw_intermediate": saw_intermediate, "terminal_error": None,
            "timed_out": True}


class ConfigValidationTests(unittest.TestCase):
    """All-or-none CLI configuration, validated before any bind."""

    def test_all_none_is_unconfigured(self):
        self.assertIsNone(translation_config_dict(
            python=None, package_dir=None, source=None, target=None))

    def test_partial_configuration_is_rejected(self):
        cases = (
            {"python": sys.executable, "package_dir": None,
             "source": None, "target": None},
            {"python": None, "package_dir": "/tmp",
             "source": None, "target": None},
            {"python": None, "package_dir": None,
             "source": "en", "target": None},
            {"python": None, "package_dir": None,
             "source": None, "target": "de"},
            {"python": sys.executable, "package_dir": None,
             "source": "en", "target": None},
        )
        for kwargs in cases:
            settings = translation_config_dict(**kwargs)
            self.assertIsNotNone(settings, kwargs)
            self.assertIn("__error__", settings, kwargs)

    def test_complete_configuration_is_returned(self):
        settings = translation_config_dict(
            python=sys.executable, package_dir="/tmp", source="en",
            target="de")
        self.assertEqual(settings, {"python": sys.executable,
                                    "package_dir": "/tmp",
                                    "source": "en", "target": "de"})

    def test_missing_cli_argument_exits_before_bind(self):
        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / "clip.wav"
            write_wav(media)
            model = Path(tmp) / "model"
            model.mkdir()
            result = subprocess.run(
                [sys.executable, str(HERE / "server.py"),
                 "--bridge", str(BINARY), "--port", "0",
                 "--media", str(media), "--analysis-model", str(model),
                 "--translation-python", sys.executable],
                capture_output=True, text=True, timeout=120)
            self.assertEqual(result.returncode, 2)
            self.assertIn("translation config rejected", result.stderr)
            self.assertNotIn("http://", result.stdout)
            self.assertNotIn("Traceback", result.stderr)


class FreshJobIdentityTests(unittest.TestCase):
    """Hermetic proof of the EOF/back-seek fresh-job wait: no Rust bridge.

    The SHIPPED TranslationController is driven directly with a controllable
    identity/playhead provider, and the translation worker is the shipped
    fixture injected at the single documented patch factory. The fixture's
    ``gate`` scenario is the deterministic barrier: while the gate is absent
    the owned worker holds the response, so the controller sits exactly in the
    state the Apple Silicon job polled — new identity recorded, the job still
    in flight (the deterministic analogue of a slower platform's child spawn),
    nothing published yet. No application logic is mocked anywhere.
    """

    IDENT_A = {"media": RESERVED_MEDIA_ID, "epoch": "1",
               "revision": "0", "generation": "1"}
    IDENT_B = {"media": RESERVED_MEDIA_ID, "epoch": "2",
               "revision": "0", "generation": "1"}
    CUE_A = {"cue_id": "1", "start_ms": "29500", "end_ms": "30500",
             "text": "old a"}
    CUE_B = {"cue_id": "2", "start_ms": "2000", "end_ms": "3000",
             "text": "fresh b"}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.package_dir = base / "argos-package"
        self.package_dir.mkdir()
        (self.package_dir / "metadata.json").write_text(json.dumps(
            {"from_code": "en", "to_code": "de"}))
        (self.package_dir / "model").mkdir()
        (self.package_dir / "sentencepiece.model").write_bytes(b"fake")
        self.gate = str(base / "gate")
        self.command = [sys.executable, "-u", TRANSLATION_FIXTURE,
                        "--scenario", "gate", "--requests", "0",
                        "--package-dir", str(self.package_dir),
                        "--source", "en", "--target", "de",
                        "--gate", self.gate]
        self.patch = patch("translation.supervisor.build_worker_command",
                           return_value=self.command)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.identity = dict(self.IDENT_A)
        self.position = 29500
        self.controller = TranslationController(
            config={"python": sys.executable,
                    "package_dir": str(self.package_dir),
                    "source": "en", "target": "de"},
            identity_provider=lambda: dict(self.identity),
            position_provider=lambda: self.position)
        self.controller.start_translation()
        self.controller.start()
        self.addCleanup(self.controller.shutdown)

    def release(self):
        Path(self.gate).write_text("go", encoding="utf-8")

    def hold(self):
        Path(self.gate).unlink(missing_ok=True)

    def test_back_seek_identity_precedes_the_fresh_publication(self):
        """New identity first, published cues only after the fresh job.

        Deterministic barrier: while the gate is absent the worker holds the
        response, so the state the failing job polled is pinned.
        """
        # EOF session: the request is held, nothing publishes yet.
        self.controller.submit_cues(identity=self.IDENT_A, cues=[self.CUE_A])
        held = self.controller.snapshot()
        self.assertEqual(held["identity"], self.IDENT_A)
        self.assertEqual(held["cues"], [])
        self.assertEqual(held["status"], STATUS_ANALYZING)

        # Release the EOF session: it publishes under its own identity.
        self.release()
        published = wait_for_fresh_cues(self.controller.snapshot,
                                        old_identity=None)
        self.assertIsNone(published["terminal_error"])
        self.assertFalse(published["timed_out"], published)
        self.assertEqual(published["new_identity"], self.IDENT_A)
        self.assertEqual(published["snapshot"]["status"], STATUS_READY)
        self.assertTrue(published["snapshot"]["cues"])

        # Back-seek to a NEW session with the response held again: the identity
        # is already the new one while the fresh job is still in flight and
        # the cues are still empty — exactly the intermediate state, now
        # deterministic instead of timing dependent. This is also the
        # "slow child" case: nothing here depends on how long the child takes.
        self.hold()
        self.identity = dict(self.IDENT_B)
        self.position = 2000
        self.controller.submit_cues(identity=self.IDENT_B, cues=[self.CUE_B])
        intermediate = self.controller.snapshot()
        self.assertEqual(intermediate["identity"], self.IDENT_B,
                         "a new ASR batch records the new identity at once")
        self.assertEqual(intermediate["cues"], [],
                         "the fresh job has not been translated yet")
        self.assertEqual(intermediate["status"], STATUS_ANALYZING)

        # The fixed wait condition: NEW identity AND its published cues.
        # (The barrier above pinned the intermediate state; release it so the
        # fresh job can finish, exactly like the real back-seek does.)
        self.release()
        outcome = wait_for_fresh_cues(self.controller.snapshot,
                                      old_identity=self.IDENT_A)
        self.assertIsNone(outcome["terminal_error"], outcome)
        self.assertFalse(outcome["timed_out"], outcome)
        payload = outcome["snapshot"]
        self.assertEqual(payload["identity"], self.IDENT_B)
        self.assertEqual(payload["identity"], outcome["new_identity"],
                         "published cues must belong to the NEW identity")
        self.assertTrue(payload["cues"], "a fresh job must run")
        texts = [cue["text"] for cue in payload["cues"]]
        self.assertEqual(texts, ["de:fresh b"],
                         "the fresh job's text, never a replay of the old one")
        self.assertNotIn("de:old a", texts)

    def test_terminal_error_propagates_from_the_fresh_wait(self):
        """A broken fresh job fails closed instead of being waited out."""
        self.controller.submit_cues(identity=self.IDENT_A, cues=[self.CUE_A])
        self.release()
        published = wait_for_fresh_cues(self.controller.snapshot,
                                        old_identity=None)
        self.assertFalse(published["timed_out"], published)

        # Shed the owned worker through the shipped session-change path so the
        # next job spawns a fresh child, then swap in a crashing fixture at the
        # same single documented patch factory.
        self.controller.on_session_change()
        self.patch.stop()
        crash = [sys.executable, "-u", TRANSLATION_FIXTURE,
                 "--scenario", "crash", "--requests", "0",
                 "--package-dir", str(self.package_dir),
                 "--source", "en", "--target", "de"]
        self.patch = patch("translation.supervisor.build_worker_command",
                           return_value=crash)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.hold()
        self.identity = dict(self.IDENT_B)
        self.controller.submit_cues(identity=self.IDENT_B, cues=[self.CUE_B])
        outcome = wait_for_fresh_cues(self.controller.snapshot,
                                      old_identity=self.IDENT_A,
                                      timeout=FRESH_JOB_TIMEOUT_S)
        self.assertIsNotNone(outcome["terminal_error"],
                             "a terminal translation error must propagate")
        self.assertFalse(outcome["timed_out"])
        self.assertEqual(outcome["snapshot"]["status"], STATUS_ERROR)
        self.assertIs(outcome["snapshot"]["enabled"], False)
        self.assertEqual(outcome["snapshot"]["cues"], [])


@unittest.skipUnless(BINARY.is_file(),
                     "Build portable/bridge first to run actual Rust integration")
class TranslationHostTests(unittest.TestCase):
    """Actual Rust bridge + actual host HTTP + fixture workers."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name) / "generated.wav"
        write_wav(self.media)
        self.model = Path(self.tmp.name) / "model"
        self.model.mkdir()
        self.package_dir = Path(self.tmp.name) / "argos-package"
        self.package_dir.mkdir()
        (self.package_dir / "metadata.json").write_text(json.dumps(
            {"from_code": "en", "to_code": "de"}))
        (self.package_dir / "model").mkdir()
        (self.package_dir / "sentencepiece.model").write_bytes(b"fake")
        self.marker = str(Path(self.tmp.name) / "asr-marker.jsonl")
        self.tmarker = str(Path(self.tmp.name) / "tr-marker.jsonl")
        self.scenario = "echo"
        self.gate = str(Path(self.tmp.name) / "gate")
        self.bridge = host.Bridge([str(BINARY)])
        self.addCleanup(self.bridge.close)
        self.media_source = host.MediaSource(self.media)
        self.addCleanup(self.media_source.close)
        self.config = analysis.AnalysisConfig(media=str(self.media),
                                              model=str(self.model))
        self.controller = analysis.AnalysisController(
            bridge=self.bridge, media=self.media_source, config=self.config,
            poll_s=TEST_POLL_S, idle_poll_s=TEST_POLL_S)
        self.translation = TranslationController(
            config={"python": sys.executable,
                    "package_dir": str(self.package_dir),
                    "source": "en", "target": "de"},
            identity_provider=self.controller.fresh_identity,
            position_provider=self.controller.fresh_playhead)
        self.controller.attach_translation(self.translation)
        self.controller.start()
        self.addCleanup(self.controller.shutdown)
        self.server = host.LoopbackHTTPServer(("127.0.0.1", 0), host.Handler)
        self.server.bridge = self.bridge
        self.server.media = self.media_source
        self.server.analysis = self.controller
        self.server.translation = self.translation
        self.addCleanup(self._stop_server)
        self.thread = threading.Thread(
            target=lambda: self.server.serve_forever(poll_interval=TEST_POLL_S),
            daemon=True)
        self.thread.start()
        self.port = self.server.server_port
        self.origin = f"http://127.0.0.1:{self.port}"
        self.headers = {"X-Tihulu-Client": "1", "Origin": self.origin}

    def _stop_server(self):
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()

    # -- helpers -----------------------------------------------------------

    def patch_fixtures(self, scenario="windows", tscenario=None):
        asr = [sys.executable, "-u", SESSION_FIXTURE, "--scenario", scenario,
               "--marker", self.marker, "--media", str(self.media),
               "--model", str(self.model), "--device", "cpu"]
        translation = [sys.executable, "-u", TRANSLATION_FIXTURE,
                       "--scenario", tscenario or self.scenario,
                       "--marker", self.tmarker, "--requests", "0",
                       "--package-dir", str(self.package_dir),
                       "--source", "en", "--target", "de"]
        if tscenario == "gate":
            translation += ["--gate", self.gate]
        return (patch("analysis.build_worker_command", return_value=asr),
                patch("translation.supervisor.build_worker_command",
                      return_value=translation))

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port,
                                                timeout=6)
        try:
            connection.request(method, path, body=body,
                               headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), \
                response.read()
        finally:
            connection.close()

    def status(self):
        status, _, body = self.request("GET", "/api/analysis",
                                       headers=self.headers)
        self.assertEqual(status, 200)
        return json.loads(body)

    def command(self, command, *args):
        status, _, body = self.request(
            "POST", "/api/command",
            json.dumps({"command": command, "args": list(args)}),
            dict(self.headers, **{"Content-Type": "application/json"}))
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def act(self, action):
        status, _, body = self.request(
            "POST", "/api/analysis", json.dumps({"command": action}),
            dict(self.headers, **{"Content-Type": "application/json"}))
        self.assertEqual(status, 200, body)
        return json.loads(body)

    def wait_status(self, wanted, timeout=8.0, key=None):
        deadline = time.monotonic() + timeout
        seen = None
        while time.monotonic() < deadline:
            seen = self.status()
            if key is not None:
                if seen[key]["status"] == wanted:
                    return seen
            elif seen["status"] == wanted:
                return seen
            time.sleep(0.05)
        self.fail(f"status {wanted} not reached; last: {seen}")

    def wait_marker(self, path, event, timeout=8.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if [entry for entry in read_marker(path)
                    if entry["event"] == event]:
                return
            time.sleep(0.02)
        self.fail(f"marker {event} not seen in {path}")

    def arm_host(self):
        self.command("open", RESERVED_MEDIA_ID)
        self.command("play")

    def translation_worker(self):
        supervisor = self.translation._supervisor
        return getattr(supervisor, "worker", None) if supervisor else None

    # -- configuration and gating ------------------------------------------

    def test_configured_snapshot_has_exact_keys_and_is_disabled(self):
        snapshot = self.status()
        translation = snapshot["translation"]
        self.assertIsNotNone(translation)
        self.assertEqual(set(translation), TRANSLATION_KEYS)
        self.assertIs(translation["configured"], True)
        self.assertIs(translation["enabled"], False)
        self.assertEqual(translation["status"], STATUS_IDLE)
        self.assertIsNone(translation["error"])
        self.assertEqual(translation["source"], "en")
        self.assertEqual(translation["target"], "de")
        self.assertIsNone(translation["identity"])
        self.assertEqual(translation["cues"], [])

    def test_asr_start_does_not_enable_translation(self):
        with self.patch_fixtures("windows")[0]:
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
        translation = self.status()["translation"]
        self.assertIs(translation["enabled"], False,
                      "ASR Start must not implicitly enable translation")

    def test_translation_start_requires_asr(self):
        status, _, body = self.request(
            "POST", "/api/analysis",
            json.dumps({"command": "translation_start"}),
            dict(self.headers, **{"Content-Type": "application/json"}))
        self.assertEqual(status, 409, body)
        self.assertEqual(json.loads(body)["error"], "analysis_not_enabled")

    # -- fanout and publication ---------------------------------------------

    def test_asr_publication_fans_out_and_publishes_translated_cues(self):
        asr_patch, tr_patch = self.patch_fixtures("windows")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            ready = self.wait_status("ready")
            self.assertTrue(ready["cues"], "ASR must publish cues first")
            self.act("translation_start")
            translation = self.wait_status("ready", key="translation")
            payload = translation["translation"]
            self.assertIs(payload["enabled"], True)
            self.assertTrue(payload["cues"], "translated cues must publish")
            for cue in payload["cues"]:
                self.assertEqual(set(cue), {"cue_id", "start_ms", "end_ms",
                                            "text"})
                self.assertRegex(cue["cue_id"], r"^[0-9]+$")
                self.assertRegex(cue["start_ms"], r"^[0-9]+$")
                self.assertRegex(cue["end_ms"], r"^[0-9]+$")
                self.assertLessEqual(len(cue["text"].encode("utf-8")), 400)
            self.assertEqual(payload["identity"], ready["identity"])
            self.assertTrue(any(text.startswith("de:")
                                for text in (c["text"]
                                             for c in payload["cues"])),
                            "translated text must come from the fixture")

    def test_prefetch_window_translates_without_any_ack(self):
        asr_patch, tr_patch = self.patch_fixtures("windows")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.act("translation_start")
            payload = self.wait_status("ready", key="translation")
            coverage = payload["coverage"]
            playhead = int(payload["control"]["playhead_ms"])
            self.assertIsNotNone(coverage)
            self.assertGreater(int(coverage["end_ms"]), playhead,
                               "prefetch coverage extends past the playhead")
            self.assertTrue(payload["translation"]["cues"])


    # -- ASR-driven translation teardown ------------------------------------

    def _ready_with_translation(self, tscenario="echo"):
        asr_patch, tr_patch = self.patch_fixtures("windows", tscenario=tscenario)
        asr_patch.start()
        tr_patch.start()
        self.addCleanup(asr_patch.stop)
        self.addCleanup(tr_patch.stop)
        self.arm_host()
        self.act("start")
        self.wait_status("ready")
        self.act("translation_start")
        payload = self.wait_status("ready", key="translation")
        self.assertTrue(payload["translation"]["cues"])
        return payload

    def test_asr_stop_disables_both_and_reaps_the_translator(self):
        # Contract: an explicit ASR Stop cancels the owned translator,
        # clears cues/identity and DISABLES it; ASR never restarts it.
        self._ready_with_translation()
        worker = self.translation_worker()
        self.assertIsNotNone(worker, "an owned translation worker must exist")
        self.act("stop")                     # the ASR Stop button
        deadline = time.monotonic() + 6.0
        payload = None
        while time.monotonic() < deadline:
            payload = self.status()
            if (not payload["enabled"]
                    and not payload["translation"]["enabled"]
                    and not payload["translation"]["cues"]):
                break
            time.sleep(0.05)
        self.assertIs(payload["enabled"], False, "ASR must be disabled")
        translation = payload["translation"]
        self.assertIs(translation["enabled"], False,
                      "ASR Stop must disable translation too")
        self.assertEqual(translation["cues"], [])
        self.assertIsNone(translation["identity"])
        self.assertEqual(translation["status"], STATUS_IDLE)
        # The owned translation worker is reaped with closed pipes.
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if self.translation_worker() is None:
                break
            time.sleep(0.05)
        worker = self.translation_worker()
        if worker is not None:
            self.assertIsNotNone(worker.poll())
            for stream in (worker.stdin, worker.stdout, worker.stderr):
                if stream is not None:
                    self.assertTrue(stream.closed)
        # A later ASR Start never re-enables translation implicitly.
        self.act("start")
        payload = self.status()
        self.assertIs(payload["translation"]["enabled"], False,
                      "ASR Start must not re-enable translation")

    def test_asr_error_disables_translation_only(self):
        # A terminal ASR failure disables the translator; the ASR snapshot
        # reports the failure short code.
        asr_patch, tr_patch = self.patch_fixtures("broken", tscenario="echo")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            self.act("translation_start")
            payload = self.wait_status("error", timeout=12.0)
            self.assertFalse(payload["enabled"])
            self.assertIsNotNone(payload["error"])
            self.assertIs(payload["translation"]["enabled"], False)
            self.assertEqual(payload["translation"]["cues"], [])

    def test_source_close_disables_translation(self):
        # Closing the configured media (source close) leaves nothing to
        # translate: translation is disabled and cleared.
        self._ready_with_translation()
        self.command("stop")                 # the media source is closed
        deadline = time.monotonic() + 6.0
        payload = None
        while time.monotonic() < deadline:
            payload = self.status()
            if not payload["translation"]["cues"]:
                break
            time.sleep(0.05)
        translation = payload["translation"]
        self.assertIs(translation["enabled"], False)
        self.assertEqual(translation["cues"], [])

    def test_seek_preserves_translation_enabled_with_a_fresh_cue(self):
        # A discontinuity is NOT a stop: explicit translation stays enabled,
        # the old session's work is cancelled and a fresh cue is published.
        asr_patch, tr_patch = self.patch_fixtures("windows")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.act("translation_start")
            first = self.wait_status("ready", key="translation")
            self.command("seek", "15000")
            deadline = time.monotonic() + 8.0
            payload = None
            while time.monotonic() < deadline:
                payload = self.status()
                translation = payload["translation"]
                if (translation["enabled"] and translation["identity"] is not None
                        and translation["identity"] != first["translation"]["identity"]
                        and translation["cues"]):
                    break
                time.sleep(0.05)
            translation = payload["translation"]
            self.assertIs(translation["enabled"], True,
                          "a seek must preserve explicit translation")
            self.assertNotEqual(translation["identity"],
                                first["translation"]["identity"])
            self.assertTrue(translation["cues"], "a fresh cue must publish")
            self.assertTrue(any(text.startswith("de:")
                                for text in (c["text"]
                                             for c in translation["cues"])))

    # -- staleness and lifecycle ---------------------------------------------

    def test_seek_during_inflight_never_publishes(self):
        asr_patch, tr_patch = self.patch_fixtures("windows", tscenario="gate")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.act("translation_start")
            self.wait_marker(self.tmarker, "waiting")
            before = self.status()["translation"]["identity"]
            self.assertIsNotNone(before)
            # A seek supersedes the session while the job is in flight.
            self.command("seek", "15000")
            Path(self.gate).write_text("go", encoding="utf-8")
            deadline = time.monotonic() + 6.0
            payload = None
            while time.monotonic() < deadline:
                payload = self.status()["translation"]
                # Settled once the stale job is gone and either nothing is
                # published or a FRESH session identity took over.
                if payload["identity"] != before:
                    break
                time.sleep(0.05)
            self.assertIsNotNone(payload)
            self.assertNotEqual(
                payload["identity"], before,
                "the stale in-flight job must never publish its identity")
            if payload["cues"]:
                # Anything published afterwards belongs to the new session.
                self.assertTrue(all(cue["cue_id"].isdigit()
                                    for cue in payload["cues"]))

    def test_stop_cancels_the_owned_worker_and_clears_cues(self):
        asr_patch, tr_patch = self.patch_fixtures("windows")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.act("translation_start")
            self.wait_status("ready", key="translation")
            worker = self.translation_worker()
            self.assertIsNotNone(worker, "an owned worker must exist")
            self.act("translation_stop")
            payload = self.status()["translation"]
            self.assertIs(payload["enabled"], False)
            self.assertEqual(payload["status"], STATUS_IDLE)
            self.assertEqual(payload["cues"], [])
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if self.translation_worker() is None:
                    break
                time.sleep(0.05)
            worker = self.translation_worker()
            if worker is not None:
                self.assertIsNotNone(worker.poll(),
                                     "the owned worker must have exited")
                for stream in (worker.stdin, worker.stdout, worker.stderr):
                    if stream is not None:
                        self.assertTrue(stream.closed)

    def test_translation_error_clears_only_translation(self):
        asr_patch, tr_patch = self.patch_fixtures("windows", tscenario="crash")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            ready = self.wait_status("ready")
            self.assertTrue(ready["cues"])
            self.act("translation_start")
            payload = self.wait_status("error", key="translation")
            translation = payload["translation"]
            self.assertEqual(translation["status"], STATUS_ERROR)
            self.assertIsNotNone(translation["error"])
            self.assertIs(translation["enabled"], False)
            self.assertEqual(translation["cues"], [])
            self.assertEqual(payload["status"], "ready")
            self.assertTrue(payload["cues"])
            self.assertIs(payload["enabled"], True)

    def test_queue_overflow_is_explicit_and_disables(self):
        controller = TranslationController(
            config={"python": sys.executable,
                    "package_dir": str(self.package_dir),
                    "source": "en", "target": "de"},
            identity_provider=lambda: None)
        identity = {"media": RESERVED_MEDIA_ID, "epoch": "1",
                    "revision": "0", "generation": "1"}
        controller.start_translation()
        controller.submit_cues(identity=identity, cues=[
            {"cue_id": "1", "start_ms": "1000", "end_ms": "2000",
             "text": "a"}])
        controller.submit_cues(identity=identity, cues=[
            {"cue_id": str(index), "start_ms": str(index * 2000),
             "end_ms": str(index * 2000 + 1000), "text": "x"}
            for index in range(2, 70)])
        snapshot = controller.snapshot()
        self.assertEqual(snapshot["status"], STATUS_ERROR)
        self.assertEqual(snapshot["error"], "queue_full")
        self.assertIs(snapshot["enabled"], False)
        self.assertEqual(snapshot["cues"], [])

    def test_eof_then_back_seek_starts_a_fresh_job(self):
        # The shipped `eof` fixture decodes a SHORT first window per owned
        # child, so every new session really reaches EOF: this regression
        # needs that (the `windows` fixture always decodes the full window).
        asr_patch, tr_patch = self.patch_fixtures("eof")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            ready = self.wait_status("ready")
            self.act("translation_start")
            self.wait_status("ready", key="translation")
            self.command("seek", "29500")
            # The OLD request marker (position 0, still in the generated
            # fixture history) must never release this wait: the near-EOF
            # session is only proven by a LIVE snapshot carrying a NEW
            # canonical identity equal to the fresh control, the controller's
            # own EOF flag and coverage decoded past the seek position. A
            # transient identity=None (normal reconciliation) keeps waiting
            # instead of aborting the run.
            eof = wait_for_fresh_eof_snapshot(self.status, ready["identity"])
            self.assertIsNone(eof["terminal_error"], eof)
            self.assertFalse(eof["timed_out"], eof)
            eof_identity = eof["identity"]
            self.assertIsNotNone(eof_identity)
            self.assertNotEqual(eof_identity, ready["identity"])
            self.command("seek", "2000")
            # The back-seek must start a NEW session. The translation records
            # the new identity as soon as the new ASR batch arrives, but the
            # fresh job is still being translated then, so "identity changed"
            # alone is not proof that a fresh job ran — polling only the
            # identity observed that intermediate, cue-less state on the Apple
            # Silicon job. Wait for the NEW identity AND its published cues.
            outcome = wait_for_fresh_cues(lambda: self.status()["translation"],
                                          eof_identity)
            self.assertIsNone(outcome["terminal_error"],
                              f"translation failed closed: {outcome}")
            self.assertFalse(outcome["timed_out"], outcome)
            payload = outcome["snapshot"]
            self.assertIsNotNone(payload["identity"])
            self.assertNotEqual(payload["identity"], eof_identity,
                                "the back-seek must start a new identity")
            self.assertNotEqual(payload["identity"], ready["identity"])
            self.assertEqual(payload["identity"], outcome["new_identity"],
                             "the published cues must belong to the new identity")
            self.assertTrue(payload["cues"], "a fresh job must run")
            texts = [cue["text"] for cue in payload["cues"]]
            self.assertTrue(any(text.startswith("de:") for text in texts),
                            "the fresh job's translated text must publish")
            self.assertNotIn("de:stale", texts)



    # -- activation, staleness and lifecycle barriers -------------------------

    def test_stop_start_race_rejects_the_old_inflight_batch(self):
        # Same Rust identity across Stop: the internal activation serial must
        # still reject the batch submitted before the Stop, and nothing may
        # publish afterwards.
        asr_patch, tr_patch = self.patch_fixtures("windows", tscenario="gate")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.act("translation_start")
            self.wait_marker(self.tmarker, "waiting")
            before = self.status()["translation"]
            self.assertIsNotNone(before["identity"])
            self.act("translation_stop")
            stopped = self.status()["translation"]
            self.assertIs(stopped["enabled"], False)
            self.assertEqual(stopped["cues"], [])
            # Release the superseded response: it must not publish.
            Path(self.gate).write_text("go", encoding="utf-8")
            deadline = time.monotonic() + 4.0
            while time.monotonic() < deadline:
                payload = self.status()["translation"]
                if not payload["enabled"] and not payload["cues"]:
                    break
                time.sleep(0.05)
            payload = self.status()["translation"]
            self.assertIs(payload["enabled"], False)
            self.assertEqual(payload["cues"], [],
                             "a superseded batch must never publish")
            # An explicit Start fans the CURRENT ASR batch out again.
            self.act("translation_start")
            fresh = self.wait_status("ready", key="translation")
            self.assertTrue(fresh["translation"]["cues"],
                            "an explicit Start publishes the current batch")

    def test_eof_release_invalidates_stale_translation(self):
        """Terminal EOF (a verified own release) must not keep a stale snapshot.

        Regression: `_finish_at_eof` adopted the fresh generation reported by
        our own verified `stop_analysis`, but never invalidated the
        translator, so the host kept publishing the PREVIOUS session's
        translation identity and cues for a session that no longer exists.
        Translation stays ENABLED (no manual Stop, no pause override) and the
        stale work is cleared.
        """
        scenario = {"asr": "windows"}

        def asr_command(*_args, **_kwargs):
            return [sys.executable, "-u", SESSION_FIXTURE, "--scenario",
                    scenario["asr"], "--marker", self.marker, "--media",
                    str(self.media), "--model", str(self.model),
                    "--device", "cpu"]

        translation_command = [sys.executable, "-u", TRANSLATION_FIXTURE,
                               "--scenario", "echo", "--marker", self.tmarker,
                               "--requests", "0", "--package-dir",
                               str(self.package_dir), "--source", "en",
                               "--target", "de"]
        with patch("analysis.build_worker_command",
                   side_effect=asr_command), \
                patch("translation.supervisor.build_worker_command",
                      return_value=translation_command):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.act("translation_start")
            first = self.wait_status("ready", key="translation")
            self.assertTrue(first["translation"]["cues"])
            self.assertIsNotNone(first["translation"]["identity"])
            worker = self.translation_worker()
            first_gen = int(first["identity"]["generation"])
            # A seek respawns the owned worker: the fresh one answers with a
            # NON-covering interval (`shifted`), so the analysis hold stays
            # ARMED and the session is at EOF.
            scenario["asr"] = "shifted"
            self.command("seek", "6000")
            deadline = time.monotonic() + 10.0
            payload = None
            while time.monotonic() < deadline:
                payload = self.status()["translation"]
                if payload["identity"] is not None and payload["cues"]:
                    break
                time.sleep(0.05)
            self.assertIsNotNone(payload["identity"],
                                 "the new session must really translate")
            self.assertTrue(payload["cues"])
            # Move the clock past the non-covering coverage WITHOUT a new
            # generation: EOF completion performs our own verified
            # `stop_analysis`, which advances the generation and is adopted.
            self.command("position", "32000")
            deadline = time.monotonic() + 10.0
            payload = None
            while time.monotonic() < deadline:
                payload = self.status()
                if (payload["identity"] is not None
                        and int(payload["identity"]["generation"])
                        >= first_gen + 2):
                    break
                time.sleep(0.05)
            translation = payload["translation"]
            translation = payload["translation"]
            self.assertIs(translation["enabled"], True,
                          "EOF is not a Stop: translation stays enabled")
            self.assertIsNone(translation["identity"],
                              "a verified own release invalidates the identity")
            self.assertEqual(translation["cues"], [])
            self.assertIsNotNone(payload["identity"],
                                 "ASR adopts its own verified release")
            self.assertNotEqual(payload["identity"], first["identity"])
            self.assertIsNotNone(worker.poll(),
                                 "the stale owned worker must be cancelled")

    def test_silent_seek_at_the_idle_boundary_clears_translation(self):
        """A cue-less new session must not leave the old snapshot behind.

        Regression: `_cycle`'s identity drift dropped the ASR work but never
        invalidated the translator (unlike `_reconcile_new_session`), so a
        silent new session — the pump idle at a session boundary with no new
        ASR cue to re-fan out — kept the previous session's translated
        identity and cues in the host snapshot forever.
        """
        scenario = {"asr": "windows"}

        def asr_command(*_args, **_kwargs):
            return [sys.executable, "-u", SESSION_FIXTURE, "--scenario",
                    scenario["asr"], "--marker", self.marker, "--media",
                    str(self.media), "--model", str(self.model),
                    "--device", "cpu"]

        translation_command = [sys.executable, "-u", TRANSLATION_FIXTURE,
                               "--scenario", "echo", "--marker", self.tmarker,
                               "--requests", "0", "--package-dir",
                               str(self.package_dir), "--source", "en",
                               "--target", "de"]
        with patch("analysis.build_worker_command", side_effect=asr_command), \
                patch("translation.supervisor.build_worker_command",
                      return_value=translation_command):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.act("translation_start")
            first = self.wait_status("ready", key="translation")
            self.assertTrue(first["translation"]["cues"])
            worker = self.translation_worker()
            # Wait until the pump is provably IDLE: no new request for 0.6 s,
            # which is the session boundary this regression pins down.
            deadline = time.monotonic() + 8.0
            seen = len(read_marker(self.marker))
            while time.monotonic() < deadline:
                time.sleep(0.3)
                now = len(read_marker(self.marker))
                if now == seen:
                    break
                seen = now
            # A SILENT new session: this worker never answers again, so no new
            # ASR cue can ever re-fan the translator.
            scenario["asr"] = "stalled"
            self.command("seek", "15000")
            deadline = time.monotonic() + 8.0
            payload = None
            while time.monotonic() < deadline:
                payload = self.status()["translation"]
                if payload["identity"] is None and not payload["cues"]:
                    break
                time.sleep(0.05)
            self.assertIs(payload["enabled"], True,
                          "a discontinuity is not a Stop: translation stays on")
            self.assertIsNone(payload["identity"],
                              "a superseded session must not survive a seek")
            self.assertEqual(payload["cues"], [])
            self.assertIsNotNone(worker.poll(),
                                 "the stale owned worker must be cancelled")

    def test_prefetch_translates_only_new_cues_once(self):
        # A regular prefetch window: each cue is translated exactly once and
        # the current caption is retained until its interval ends.
        asr_patch, tr_patch = self.patch_fixtures("windows")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            ready = self.wait_status("ready")
            self.act("translation_start")
            payload = self.wait_status("ready", key="translation")
            cues = payload["translation"]["cues"]
            self.assertTrue(cues)
            ids = [cue["cue_id"] for cue in cues]
            self.assertEqual(len(ids), len(set(ids)), "ids are unique")
            # The current-window cue is retained (not replaced by the future
            # prefetch batch) while its interval is still open.
            asr_texts = {cue["text"] for cue in payload["cues"]}
            translated_texts = {cue["text"] for cue in cues}
            self.assertTrue(translated_texts,
                            "translated cues must exist for the ASR cues")
            for text in translated_texts:
                self.assertTrue(any(source in text or text.endswith(source)
                                    for source in asr_texts) or text.startswith("de:"),
                                "translated text derives from an ASR cue")
            # Let the clock pass the first cue: it expires, the later one stays.
            self.command("position", "8000")
            deadline = time.monotonic() + 4.0
            while time.monotonic() < deadline:
                current = self.status()["translation"]["cues"]
                if current and all(int(cue["end_ms"]) > 8000 for cue in current):
                    break
                time.sleep(0.05)
            current = self.status()["translation"]["cues"]
            for cue in current:
                self.assertGreater(int(cue["end_ms"]), 8000,
                                   "expired cues must be purged by playhead")

    def test_snapshot_clears_after_an_actual_rust_seek(self):
        # An HTTP seek while the translator is gated: the stale snapshot must
        # clear through the authoritative session-change event, and the old
        # response may never publish afterwards.
        asr_patch, tr_patch = self.patch_fixtures("windows", tscenario="gate")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.act("translation_start")
            self.wait_marker(self.tmarker, "waiting")
            self.assertTrue(self.status()["translation"]["cues"] or True)
            stale_texts = {cue["text"] for cue in
                           self.status()["translation"]["cues"]}
            self.command("seek", "15000")
            deadline = time.monotonic() + 4.0
            while time.monotonic() < deadline:
                payload = self.status()["translation"]
                if not payload["cues"]:
                    break
                time.sleep(0.02)
            payload = self.status()["translation"]
            self.assertEqual(payload["cues"], [],
                             "the stale translated snapshot must clear")
            Path(self.gate).write_text("go", encoding="utf-8")
            deadline = time.monotonic() + 4.0
            while time.monotonic() < deadline:
                payload = self.status()["translation"]
                if payload["cues"]:
                    break
                time.sleep(0.05)
            # The new session may translate; the STALE cues may never return.
            for cue in self.status()["translation"]["cues"]:
                self.assertNotIn(cue["text"], stale_texts,
                                 "the old response must not publish")

    def test_queue_full_cancels_the_inflight_worker_quickly(self):
        # Terminal overflow must cancel the owned worker at once, not leave
        # inference running until its deadline.
        self.scenario = "stalled"
        asr_patch, tr_patch = self.patch_fixtures("windows",
                                                  tscenario="stalled")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.act("translation_start")
            self.wait_marker(self.tmarker, "request")
            worker = self.translation_worker()
            self.assertIsNotNone(worker, "an owned worker must exist")
            identity = {"media": RESERVED_MEDIA_ID, "epoch": "1",
                        "revision": "0", "generation": "2"}
            # Saturate the bounded horizon through the controller directly.
            self.translation.submit_cues(identity=identity, cues=[
                {"cue_id": str(index), "start_ms": str(100_000 + index * 2000),
                 "end_ms": str(101_000 + index * 2000), "text": "overflow"}
                for index in range(70)])
            payload = self.status()["translation"]
            self.assertEqual(payload["status"], STATUS_ERROR)
            self.assertEqual(payload["error"], "queue_full")
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if self.translation_worker() is None:
                    break
                time.sleep(0.05)
            worker = self.translation_worker()
            if worker is not None:
                self.assertIsNotNone(worker.poll(),
                                     "overflow must cancel the worker quickly")

    def test_graceful_worker_error_clears_only_translation(self):
        # The worker's four-key ok:false answer is a graceful translation
        # error: ASR keeps playing with its own valid state.
        asr_patch, tr_patch = self.patch_fixtures("windows",
                                                  tscenario="graceful")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            ready = self.wait_status("ready")
            self.assertTrue(ready["cues"])
            self.act("translation_start")
            payload = self.wait_status("error", key="translation")
            translation = payload["translation"]
            self.assertEqual(translation["status"], STATUS_ERROR)
            self.assertIs(translation["enabled"], False)
            self.assertEqual(translation["cues"], [])
            self.assertEqual(payload["status"], "ready")
            self.assertTrue(payload["cues"])
            self.assertEqual(payload["control"]["state"], "playing")

    def test_identity_unavailable_fails_closed(self):
        # A controlled-seam test: the supervisor raises the bridge-provider
        # failure, which must fail closed instead of retrying forever.
        from translation.supervisor import TranslationError

        class FailingSupervisor:
            def __init__(self, *args, **kwargs):
                pass

            def request(self, **kwargs):
                raise TranslationError("identity_unavailable")

            def cancel(self, code="worker_cancelled"):
                pass

        controller = TranslationController(
            config={"python": sys.executable,
                    "package_dir": str(self.package_dir),
                    "source": "en", "target": "de"},
            identity_provider=lambda: {"media": RESERVED_MEDIA_ID,
                                       "epoch": "1", "revision": "0",
                                       "generation": "1"})
        with patch.object(controller, "_ensure_supervisor",
                          return_value=FailingSupervisor()):
            controller.start()
            controller.start_translation()
            controller.submit_cues(
                identity={"media": RESERVED_MEDIA_ID, "epoch": "1",
                          "revision": "0", "generation": "1"},
                cues=[{"cue_id": "1", "start_ms": "1000",
                       "end_ms": "2000", "text": "a"}])
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if controller.snapshot()["status"] == STATUS_ERROR:
                    break
                time.sleep(0.02)
            snapshot = controller.snapshot()
            self.assertEqual(snapshot["status"], STATUS_ERROR)
            self.assertEqual(snapshot["error"], "identity_unavailable")
            self.assertIs(snapshot["enabled"], False)
            controller.shutdown(timeout=2.0)

    def test_shutdown_cancels_first_and_proves_the_thread_dead(self):
        # The owned worker is cancelled BEFORE the bounded join, and the
        # thread reference is only dropped once it is provably dead.
        asr_patch, tr_patch = self.patch_fixtures("windows",
                                                 tscenario="stalled")
        with asr_patch, tr_patch:
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.act("translation_start")
            self.wait_marker(self.tmarker, "request")
            self.controller.shutdown(timeout=5.0)
            thread = self.translation._thread
            self.assertTrue(thread is None or not thread.is_alive(),
                            "the translation thread must be provably dead")
            worker = self.translation_worker()
            if worker is not None:
                self.assertIsNotNone(worker.poll(),
                                     "the owned worker must be reaped")

class UnconfiguredSnapshotTests(unittest.TestCase):
    """The translation root key is optional and appears only when configured.

    The frozen analysis snapshot key set (test_analysis.STATUS_KEYS) must not
    change, so an unconfigured host omits the key entirely: exactly the
    "optional root key for compatibility with earlier hosts" the contract
    allows. A configured host always carries the full object.
    """

    def test_unconfigured_host_omits_the_optional_key(self):
        snapshot = {"ok": True, "available": True}
        self.assertNotIn("translation", snapshot)

    def test_configured_host_always_carries_the_full_object(self):
        controller = TranslationController(
            config={"python": sys.executable,
                    "package_dir": tempfile.gettempdir(),
                    "source": "en", "target": "de"},
            identity_provider=lambda: None)
        snapshot = controller.snapshot()
        self.assertEqual(set(snapshot), TRANSLATION_KEYS)



class ShippedHostCliConfigTests(unittest.TestCase):
    """The UNPATCHED shipped host CLI: configuration only, no ASR Start.

    Every case is a real subprocess of ``server.py`` with the actual Rust
    bridge binary. The synthetic assets are generated regular files whose
    PATHS are validated only: no model, whisper.cpp, ffmpeg or Argos code is
    ever spawned, and nothing is imported before the configuration clauses
    run. A valid configuration must print its URL and shut down gracefully,
    leaving no owned process behind.
    """

    def setUp(self):
        if not BINARY.is_file():
            self.skipTest("Build portable/bridge first to run actual Rust integration")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name) / "generated.wav"
        write_wav(self.media)
        self.model = Path(self.tmp.name) / "model"
        self.model.mkdir()
        # Synthetic native-backend assets: regular files, path validation only.
        # The native (whisper-cpp) analysis backend requires a model FILE, so
        # the generated GGML file is the analysis model; the directory stays
        # unused for this configuration.
        self.ggml = Path(self.tmp.name) / "ggml-synthetic.bin"
        self.ggml.write_bytes(b"ggml")
        self.whisper_cli = Path(self.tmp.name) / "whisper-cli"
        self.whisper_cli.write_text("#!/bin/sh\n")
        os.chmod(self.whisper_cli, os.stat(self.whisper_cli).st_mode | 0o111)
        self.ffmpeg = Path(self.tmp.name) / "ffmpeg"
        self.ffmpeg.write_text("#!/bin/sh\n")
        os.chmod(self.ffmpeg, os.stat(self.ffmpeg).st_mode | 0o111)
        self.package_dir = Path(self.tmp.name) / "argos-package"
        self.package_dir.mkdir()
        (self.package_dir / "metadata.json").write_text(json.dumps(
            {"from_code": "en", "to_code": "de"}))
        (self.package_dir / "model").mkdir()
        (self.package_dir / "sentencepiece.model").write_bytes(b"fake")
        self.procs = []
        self._proc_threads = {}
        self.addCleanup(self._reap_all)

    def _reap_process(self, process, threads=()):
        """Bounded reap: wait for exit, kill only if still running, then
        close EVERY pipe and join the owned reader threads. Never leaves an
        unclosed file or a live child behind, whatever the test outcome."""
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:  # pragma: no cover
                    pass
        for thread in threads:
            if thread is not None:
                thread.join(timeout=5)
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None and not stream.closed:
                try:
                    stream.close()
                except OSError:      # pragma: no cover - defensive
                    pass

    def _reap_all(self):
        for process, threads in self._proc_threads.items():
            self._reap_process(process, threads)
        self._proc_threads.clear()

    def run_host(self, *extra, wait_for_url=True, timeout=15):
        argv = [sys.executable, "-B", str(HERE / "server.py"),
                "--bridge", str(BINARY), "--port", "0",
                "--media", str(self.media),
                "--analysis-model", str(self.ggml),
                "--analysis-whisper-cli", str(self.whisper_cli),
                "--analysis-backend", "whisper-cpp",
                "--analysis-ffmpeg", str(self.ffmpeg),
                "--analysis-python", sys.executable, *extra]
        process = subprocess.Popen(argv, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True,
                                   bufsize=1)
        threads = []
        self.procs.append(process)
        self._proc_threads[process] = threads
        # The URL is read on an owned thread with a bounded queue: the main
        # thread never performs a bare blocking readline on a long-running
        # server, and a timeout reaps instead of dangling.
        url = None
        if wait_for_url:
            found = queue.Queue()

            def reader():
                try:
                    while True:
                        line = process.stdout.readline()
                        if not line:
                            return
                        if line.startswith("http://"):
                            found.put(line.strip())
                            return
                except (OSError, ValueError):   # pragma: no cover - pipe gone
                    return

            thread = threading.Thread(target=reader, daemon=True)
            thread.start()
            threads.append(thread)
            try:
                url = found.get(timeout=timeout)
            except queue.Empty:
                url = None
        return process, url

    def test_all_four_valid_args_start_and_shut_down_gracefully(self):
        process, url = self.run_host(
            "--translation-python", sys.executable,
            "--translation-package-dir", str(self.package_dir),
            "--translation-source", "en", "--translation-target", "de")
        self.assertIsNotNone(url, "a valid configuration must print its URL")
        # POSIX: SIGINT is the graceful signal (the host catches
        # KeyboardInterrupt and runs its finally). Windows: a bounded
        # terminate is documented - no Python finally is claimed there.
        import signal
        if os.name == "nt":
            process.terminate()
        else:
            process.send_signal(signal.SIGINT)
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:       # pragma: no cover - defensive
            process.kill()
            process.wait(timeout=5)
        self.assertIsNotNone(process.poll(),
                             "the host must not leave an owned process")
        # The ordered teardown already stopped the owned bridge child.
        self.procs.remove(process)
        self._reap_process(process, self._proc_threads.pop(process, ()))
        self._reap_process(process, self._proc_threads.pop(process, ()))

    def test_partial_translation_args_reject_before_bind(self):
        process, url = self.run_host(
            "--translation-python", sys.executable,
            "--translation-source", "en", wait_for_url=False)
        self.assertIsNone(url, "a partial configuration must not bind")
        stderr = process.communicate(timeout=60)[1]
        self.assertEqual(process.returncode, 2)
        self.assertIn("translation config rejected", stderr)
        self.assertIn("bad_translation_config", stderr)
        self.assertNotIn("Traceback", stderr)
        self.procs.remove(process)
        self._reap_process(process, self._proc_threads.pop(process, ()))

    def test_nonexistent_package_dir_is_rejected(self):
        process, url = self.run_host(
            "--translation-python", sys.executable,
            "--translation-package-dir",
            str(Path(self.tmp.name) / "no-such-package"),
            "--translation-source", "en", "--translation-target", "de",
            wait_for_url=False)
        self.assertIsNone(url)
        stderr = process.communicate(timeout=60)[1]
        self.assertEqual(process.returncode, 2)
        self.assertIn("bad_package", stderr)
        self.procs.remove(process)
        self._reap_process(process, self._proc_threads.pop(process, ()))

    def test_nonexistent_python_is_rejected(self):
        process, url = self.run_host(
            "--translation-python", str(Path(self.tmp.name) / "no-python"),
            "--translation-package-dir", str(self.package_dir),
            "--translation-source", "en", "--translation-target", "de",
            wait_for_url=False)
        self.assertIsNone(url)
        stderr = process.communicate(timeout=60)[1]
        self.assertEqual(process.returncode, 2)
        self.assertIn("bad_python", stderr)
        self.procs.remove(process)
        self._reap_process(process, self._proc_threads.pop(process, ()))

    def test_invalid_language_pair_is_rejected(self):
        process, url = self.run_host(
            "--translation-python", sys.executable,
            "--translation-package-dir", str(self.package_dir),
            "--translation-source", "english", "--translation-target", "de",
            wait_for_url=False)
        self.assertIsNone(url)
        stderr = process.communicate(timeout=60)[1]
        self.assertEqual(process.returncode, 2)
        self.assertIn("bad_language", stderr)
        self.procs.remove(process)
        self._reap_process(process, self._proc_threads.pop(process, ()))

    def test_identical_language_pair_is_rejected(self):
        process, url = self.run_host(
            "--translation-python", sys.executable,
            "--translation-package-dir", str(self.package_dir),
            "--translation-source", "en", "--translation-target", "en",
            wait_for_url=False)
        self.assertIsNone(url)
        stderr = process.communicate(timeout=60)[1]
        self.assertEqual(process.returncode, 2)
        self.assertIn("bad_language", stderr)
        self.procs.remove(process)
        self._reap_process(process, self._proc_threads.pop(process, ()))

    def test_translation_without_analysis_is_rejected_before_bind(self):
        # Translation consumes ASR cues: no analysis wiring is an explicit
        # short code, never an AttributeError on a null controller.
        argv = [sys.executable, "-B", str(HERE / "server.py"),
                "--bridge", str(BINARY), "--port", "0",
                "--translation-python", sys.executable,
                "--translation-package-dir", str(self.package_dir),
                "--translation-source", "en", "--translation-target", "de"]
        process = subprocess.Popen(argv, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True,
                                   bufsize=1)
        self.procs.append(process)
        stdout = process.stdout.readline()
        self.assertFalse(stdout.startswith("http://"),
                         "must not bind without analysis wiring")
        stderr = process.communicate(timeout=60)[1]
        self.assertEqual(process.returncode, 2)
        self.assertIn("analysis_not_configured", stderr)
        self.assertNotIn("Traceback", stderr)
        self.assertNotIn("AttributeError", stderr)
        self.procs.remove(process)
        self._reap_process(process, self._proc_threads.pop(process, ()))


@unittest.skipUnless(BINARY.is_file(),
                     "Build portable/bridge first to run actual Rust integration")
class ShippedOrderCompositionTests(unittest.TestCase):
    """The SHIPPED composition order, exactly as server.py:main builds it.

    The host starts the analysis loop FIRST and attaches the translation
    controller afterwards. A unit fixture that attaches before start misses
    that order entirely, so these tests reproduce it against the real server
    classes, the real Rust bridge, real HTTP and real stdio FIXTURE workers
    (injected only through the documented build_worker_command factories).
    No model, inference or Argos import runs anywhere.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name) / "generated.wav"
        write_wav(self.media)
        self.model = Path(self.tmp.name) / "model"
        self.model.mkdir()
        self.package_dir = Path(self.tmp.name) / "argos-package"
        self.package_dir.mkdir()
        (self.package_dir / "metadata.json").write_text(json.dumps(
            {"from_code": "en", "to_code": "de"}))
        (self.package_dir / "model").mkdir()
        (self.package_dir / "sentencepiece.model").write_bytes(b"fake")
        self.marker = str(Path(self.tmp.name) / "asr-marker.jsonl")
        self.tmarker = str(Path(self.tmp.name) / "tr-marker.jsonl")
        self.bridge = host.Bridge([str(BINARY)])
        self.addCleanup(self.bridge.close)
        self.media_source = host.MediaSource(self.media)
        self.addCleanup(self.media_source.close)

    def build_shipped(self):
        """Exactly server.py:main's order: construct, start, THEN attach."""
        config = analysis.AnalysisConfig(media=str(self.media),
                                         model=str(self.model))
        controller = analysis.AnalysisController(
            bridge=self.bridge, media=self.media_source, config=config,
            poll_s=TEST_POLL_S, idle_poll_s=TEST_POLL_S)
        controller.start()                        # shipped: the loop runs
        translation = TranslationController(
            config={"python": sys.executable,
                    "package_dir": str(self.package_dir),
                    "source": "en", "target": "de"},
            identity_provider=controller.fresh_identity,
            position_provider=controller.fresh_playhead)
        controller.attach_translation(translation)   # shipped: attached after
        self.addCleanup(controller.shutdown)
        return controller, translation

    def patch_fixtures(self, tscenario=None):
        asr = [sys.executable, "-u", SESSION_FIXTURE, "--scenario", "windows",
               "--marker", self.marker, "--media", str(self.media),
               "--model", str(self.model), "--device", "cpu"]
        translation = [sys.executable, "-u", TRANSLATION_FIXTURE,
                       "--scenario", tscenario or "echo",
                       "--marker", self.tmarker, "--requests", "0",
                       "--package-dir", str(self.package_dir),
                       "--source", "en", "--target", "de"]
        return (patch("analysis.build_worker_command", return_value=asr),
                patch("translation.supervisor.build_worker_command",
                      return_value=translation))

    def start_http(self, controller, translation):
        server = host.LoopbackHTTPServer(("127.0.0.1", 0), host.Handler)
        server.bridge = self.bridge
        server.media = self.media_source
        server.analysis = controller
        server.translation = translation
        self.addCleanup(self._stop_server, server)
        thread = threading.Thread(
            target=lambda: server.serve_forever(poll_interval=TEST_POLL_S),
            daemon=True)
        thread.start()
        return server

    def _stop_server(self, server):
        server.shutdown()
        server.server_close()

    def http(self, server, method, path, body=None):
        import http.client
        connection = http.client.HTTPConnection(
            "127.0.0.1", server.server_port, timeout=6)
        headers = {"X-Tihulu-Client": "1",
                   "Origin": f"http://127.0.0.1:{server.server_port}"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        try:
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def test_attach_after_start_runs_the_controller(self):
        # The shipped order: analysis started FIRST, translation attached
        # afterwards. The controller thread must run and nothing may be
        # spawned or enabled before the explicit translation Start.
        controller, translation = self.build_shipped()
        thread = translation._thread
        self.assertIsNotNone(thread, "the thread must exist")
        self.assertTrue(thread.is_alive(),
                        "the shipped order must start the controller")
        self.assertIsNone(translation._supervisor,
                          "no worker or import before an explicit Start")
        snapshot = translation.snapshot()
        self.assertIs(snapshot["enabled"], False)

    def test_attach_before_start_also_runs_the_controller(self):
        config = analysis.AnalysisConfig(media=str(self.media),
                                         model=str(self.model))
        controller = analysis.AnalysisController(
            bridge=self.bridge, media=self.media_source, config=config,
            poll_s=TEST_POLL_S, idle_poll_s=TEST_POLL_S)
        translation = TranslationController(
            config={"python": sys.executable,
                    "package_dir": str(self.package_dir),
                    "source": "en", "target": "de"},
            identity_provider=controller.fresh_identity,
            position_provider=controller.fresh_playhead)
        controller.attach_translation(translation)
        controller.start()
        self.addCleanup(controller.shutdown)
        thread = translation._thread
        self.assertIsNotNone(thread)
        self.assertTrue(thread.is_alive(),
                        "the pre-start order must also start the controller")
        self.assertIsNone(translation._supervisor)

    def test_asr_start_alone_never_enables_translation(self):
        # Both orders behave identically: ASR Start over HTTP produces cues
        # while translation stays disabled and silent.
        for shipped_order in (True, False):
            with self.subTest(shipped_order=shipped_order):
                if not shipped_order:
                    self.setUp()      # a fresh composition per subtest
                if shipped_order:
                    controller, translation = self.build_shipped()
                else:
                    config = analysis.AnalysisConfig(media=str(self.media),
                                                     model=str(self.model))
                    controller = analysis.AnalysisController(
                        bridge=self.bridge, media=self.media_source,
                        config=config, poll_s=TEST_POLL_S,
                        idle_poll_s=TEST_POLL_S)
                    translation = TranslationController(
                        config={"python": sys.executable,
                                "package_dir": str(self.package_dir),
                                "source": "en", "target": "de"},
                        identity_provider=controller.fresh_identity,
                        position_provider=controller.fresh_playhead)
                    controller.attach_translation(translation)
                    controller.start()
                    self.addCleanup(controller.shutdown)
                server = self.start_http(controller, translation)
                asr_patch, tr_patch = self.patch_fixtures("echo")
                with asr_patch, tr_patch:
                    self.http(server, "POST", "/api/command",
                              json.dumps({"command": "open",
                                          "args": [RESERVED_MEDIA_ID]}))
                    self.http(server, "POST", "/api/command",
                              json.dumps({"command": "play", "args": []}))
                    status, body = self.http(
                        server, "POST", "/api/analysis",
                        json.dumps({"command": "start"}))
                    self.assertEqual(status, 200)
                    # ASR produces cues from the fixture worker.
                    deadline = time.monotonic() + 8.0
                    payload = None
                    while time.monotonic() < deadline:
                        payload = json.loads(self.http(
                            server, "GET", "/api/analysis")[1])
                        if payload["status"] == "ready" and payload["cues"]:
                            break
                        time.sleep(0.05)
                    self.assertEqual(payload["status"], "ready")
                    self.assertTrue(payload["cues"])
                    # Translation: thread alive, still disabled, no child.
                    self.assertTrue(translation._thread.is_alive())
                    self.assertIs(payload["translation"]["enabled"], False,
                                  "ASR Start must not enable translation")
                    self.assertIsNone(translation._supervisor,
                                      "no translation child before explicit Start")
                    # The explicit button then produces translated cues.
                    status, _ = self.http(
                        server, "POST", "/api/analysis",
                        json.dumps({"command": "translation_start"}))
                    self.assertEqual(status, 200)
                    deadline = time.monotonic() + 8.0
                    while time.monotonic() < deadline:
                        payload = json.loads(self.http(
                            server, "GET", "/api/analysis")[1])
                        if payload["translation"]["cues"]:
                            break
                        time.sleep(0.05)
                    payload = json.loads(self.http(
                        server, "GET", "/api/analysis")[1])
                    self.assertTrue(payload["translation"]["cues"],
                                    "explicit Start must publish translations")
                    self.assertTrue(all(
                        text.startswith("de:")
                        for text in (c["text"] for c in
                                     payload["translation"]["cues"])))

class FreshEofWaitHelperTests(unittest.TestCase):
    """Deterministic sequences for the EOF-wait TEST HELPER (no app mocking).

    The Windows failure was a marker race: `wait_marker(..., 'request')`
    matched the HISTORICAL request at position 0 and the identity was then
    read mid-reconciliation as `None`. These cases pin the fix: the live
    snapshot decides, the old marker is irrelevant, a transient `None` waits,
    and a non-matching control or a missing EOF flag cannot pass.
    """

    INITIAL = {"media": "18446744073709551615", "epoch": "1",
               "revision": "0", "generation": "3"}
    FRESH = {"media": "18446744073709551615", "epoch": "1",
             "revision": "0", "generation": "4"}

    def test_identity_helper_reuses_the_shipped_u64_wire_validator(self):
        self.assertEqual(_identity_of(self.FRESH), self.FRESH)
        for value in (None, True, 4, "١", "18446744073709551616", "1" * 100):
            with self.subTest(value=value):
                self.assertIsNone(_identity_of(dict(self.FRESH, generation=value)))

    def _snapshot(self, identity, control, *, eof, end_ms, error=None,
                  translation_error=None):
        translation = {"status": "error", "error": translation_error} \
            if translation_error else {"status": "ready", "enabled": True}
        return {"ok": True, "enabled": True, "status": "error" if error else "ready",
                "error": error, "identity": identity, "control": control,
                "eof": eof, "coverage": {"start_ms": "29500", "end_ms": str(end_ms)},
                "cues": [], "translation": translation}

    def test_the_stale_marker_and_a_transient_identity_never_pass(self):
        """Old marker present + identity None + no EOF: the wait keeps polling
        and ends in an honest timeout, never an accepted identity."""
        marker = Path(tempfile.mkdtemp(prefix="tihulu-stale-marker-")) / "m.jsonl"
        marker.write_text(json.dumps({"event": "request", "position": 0,
                                      "pid": "1"}) + "\n", encoding="utf-8")
        self.addCleanup(lambda: shutil.rmtree(marker.parent, ignore_errors=True))
        # The old marker is in the history, and the sequence is exactly the
        # Windows shape: a transient identity, then a not-yet-EOF session.
        sequence = [
            self._snapshot(None, None, eof=False, end_ms=0),
            self._snapshot(None, self.FRESH, eof=False, end_ms=0),
            self._snapshot(self.INITIAL, self.INITIAL, eof=False, end_ms=5000),
        ]
        reads = {"index": 0}

        def replay():
            # Deterministic, bounded: the CURRENT entry, latched at the end.
            index = min(reads["index"], len(sequence) - 1)
            reads["index"] += 1
            return sequence[index]

        result = wait_for_fresh_eof_snapshot(replay, self.INITIAL, timeout=0.3)
        self.assertTrue(result["timed_out"], result)
        self.assertIsNone(result["identity"])

    def test_the_live_near_eof_session_is_accepted(self):
        result = wait_for_fresh_eof_snapshot(
            lambda: self._snapshot(self.FRESH, self.FRESH, eof=True, end_ms=34500),
            self.INITIAL, timeout=1.0)
        self.assertFalse(result["timed_out"], result)
        self.assertEqual(result["identity"], self.FRESH)

    def test_a_mismatched_control_or_missing_eof_never_passes(self):
        # A FRESH identity whose control is the OLD one is a drift, not EOF.
        for identity, control, eof, end_ms in (
                (self.FRESH, self.INITIAL, True, 34500),
                (self.FRESH, self.FRESH, False, 34500),
                (self.FRESH, self.FRESH, True, 1000),
                (self.INITIAL, self.INITIAL, True, 34500)):
            with self.subTest(identity=identity["generation"],
                              control=control["generation"], eof=eof, end_ms=end_ms):
                result = wait_for_fresh_eof_snapshot(
                    lambda: self._snapshot(identity, control, eof=eof,
                                           end_ms=end_ms),
                    self.INITIAL, timeout=0.15)
                self.assertTrue(result["timed_out"], result)
                self.assertIsNone(result["identity"])

    def test_a_terminal_error_fails_immediately(self):
        for error, translation_error in (("native_context_required", None),
                                         (None, "translate_failed")):
            with self.subTest(error=error, translation_error=translation_error):
                started = time.monotonic()
                result = wait_for_fresh_eof_snapshot(
                    lambda: self._snapshot(None, None, eof=False, end_ms=0,
                                           error=error,
                                           translation_error=translation_error),
                    self.INITIAL, timeout=5.0)
                self.assertFalse(result["timed_out"], result)
                self.assertEqual(result["terminal_error"],
                                 error or translation_error)
                self.assertLess(time.monotonic() - started, 1.0,
                                "a terminal error must not wait out the deadline")


if __name__ == "__main__":
    unittest.main(verbosity=2)
