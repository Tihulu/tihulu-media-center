#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Functional tests for the Portable Next analysis session package.

All fixtures are **owned Python child processes** (`worker_fixture.py`), never
the production worker and never a model: no ASR runs anywhere in this suite.
The Rust bridge is exercised only when its binary exists, and is *required*
when `TIHULU_REQUIRE_BRIDGE=1` (otherwise the bridge tests skip).
"""
from __future__ import annotations

import ast
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import wave
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

SESSION_DIR = Path(__file__).resolve().parent
PORTABLE_DIR = SESSION_DIR.parent
REPO_ROOT = PORTABLE_DIR.parent
sys.path.insert(0, str(PORTABLE_DIR))

from session import cli as cli_module  # noqa: E402
from session import supervisor as sup  # noqa: E402
from session.supervisor import WINDOW_MS_MAX, WINDOW_MS_MIN  # noqa: E402

FIXTURE = str(SESSION_DIR / "worker_fixture.py")
IDENTITY = {
    "media": "18446744073709551615",
    "epoch": "7",
    "revision": "3",
    "generation": "2",
}
BRIDGE_BIN = None
for _candidate in (PORTABLE_DIR / "bridge" / "target" / "debug" / "tihulu-playback-bridge",
                   PORTABLE_DIR / "bridge" / "target" / "release" / "tihulu-playback-bridge"):
    if _candidate.exists():
        BRIDGE_BIN = str(_candidate)
        break
if os.name == "nt":
    _candidate = PORTABLE_DIR / "bridge" / "target" / "debug" / "tihulu-playback-bridge.exe"
    if _candidate.exists():
        BRIDGE_BIN = str(_candidate)
REQUIRE_BRIDGE = os.environ.get("TIHULU_REQUIRE_BRIDGE") == "1"
POSITION = 10_000
WINDOW = 5_000


def fixture_supervisor(scenario: str, **kwargs) -> sup.Supervisor:
    return sup.Supervisor(
        [sys.executable, "-u", FIXTURE, "--scenario", scenario], **kwargs)


def write_wav(path: str, seconds: float = 5.0) -> None:
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16_000)
        handle.writeframes(b"\x00\x01" * int(seconds * 16_000))


def setUpModule():
    if REQUIRE_BRIDGE and not BRIDGE_BIN:
        raise AssertionError(
            "TIHULU_REQUIRE_BRIDGE=1 but the tihulu-playback-bridge binary "
            "was not found under portable/bridge/target/")


class WorkerSupervisorTests(unittest.TestCase):
    def tearDown(self):
        # Never leave an owned child behind, whatever the scenario.
        for supervisor in list(getattr(self, "_supervisors", [])):
            if supervisor.worker is not None:
                supervisor.cancel()

    def track(self, supervisor: sup.Supervisor) -> sup.Supervisor:
        if not hasattr(self, "_supervisors"):
            self._supervisors = []
        self._supervisors.append(supervisor)
        return supervisor

    def test_valid_request_maps_absolute_time_and_covers(self):
        supervisor = self.track(fixture_supervisor("ok"))
        result = supervisor.request(
            identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertTrue(result.response["ok"])
        self.assertEqual(result.response["request_id"], "1")
        self.assertEqual(result.response["identity"], IDENTITY)
        self.assertEqual(result.response["analyzed_start_ms"], "10000")
        self.assertEqual(result.response["analyzed_end_ms"], "15000")
        self.assertFalse(result.response["eof"])
        self.assertTrue(result.covered)
        self.assertEqual(result.cues, [{
            "start_ms": "12500", "end_ms": "14000", "text": "fixture speech",
        }])
        self.assertIsNotNone(supervisor.worker)  # one-shot fixture still owned

    def test_short_eof_reports_actual_decoded_length(self):
        supervisor = self.track(fixture_supervisor("short_eof"))
        # Position 12000, real decoded length 2500: the ACK range ends at
        # 14500, not at the requested 17000.
        result = supervisor.request(
            identity=IDENTITY, position_ms=12_000, window_ms=WINDOW)
        self.assertTrue(result.response["eof"])
        self.assertEqual(result.response["analyzed_start_ms"], "12000")
        self.assertEqual(result.response["analyzed_end_ms"], "14500")
        self.assertTrue(result.covered)
        # A shifted analysis (a seek happened during inference) no longer
        # covers the requested position, so no host may gate an ACK.
        supervisor = self.track(fixture_supervisor("shifted"))
        result = supervisor.request(
            identity=IDENTITY, position_ms=10_000, window_ms=WINDOW)
        self.assertEqual(result.response["analyzed_start_ms"], "5000")
        self.assertEqual(result.response["analyzed_end_ms"], "7500")
        self.assertFalse(result.covered)

    def test_wrong_correlation_is_stale_and_terminal(self):
        supervisor = self.track(fixture_supervisor("wrong_correlation"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "stale_response")
        self.assertIsNone(supervisor.worker, "the owned child must be reaped")
        self.assertIsNotNone(supervisor.terminal)

    def test_wrong_identity_is_stale_and_reaped(self):
        supervisor = self.track(fixture_supervisor("wrong_identity"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "stale_response")
        self.assertIsNone(supervisor.worker)

    def test_oversized_response_fails_closed(self):
        supervisor = self.track(fixture_supervisor("oversized"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "worker_oversized")
        self.assertIsNone(supervisor.worker)

    def test_invalid_utf8_response_fails_closed(self):
        supervisor = self.track(fixture_supervisor("invalid_utf8"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "worker_protocol")
        self.assertIsNone(supervisor.worker)

    def test_invalid_json_response_fails_closed(self):
        supervisor = self.track(fixture_supervisor("bad_json"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "worker_protocol")

    def test_cue_beyond_decoded_window_fails_closed(self):
        supervisor = self.track(fixture_supervisor("bad_cues"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "worker_protocol")

    def test_crashed_worker_is_reaped(self):
        supervisor = self.track(fixture_supervisor("runtime_error"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "worker_closed")
        self.assertIsNone(supervisor.worker)

    def test_graceful_error_response_is_not_a_protocol_violation(self):
        supervisor = self.track(fixture_supervisor("error_response"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "decoder_failed")
        self.assertIsNone(caught.exception.retry_window_ms)

    def test_session_error_retry_window_defaults_to_none(self):
        # Backward compatible: every pre-existing failure carries no hint.
        self.assertIsNone(sup.SessionError("decoder_failed").retry_window_ms)
        self.assertEqual(sup.SessionError("worker_timeout").code,
                         "worker_timeout")

    def test_native_context_hint_is_graceful_and_exposes_the_window(self):
        supervisor = self.track(fixture_supervisor("native_context_hint"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "native_context_required")
        self.assertEqual(caught.exception.retry_window_ms, WINDOW + 1000)
        # Graceful: nothing cancelled, the owned worker still serves.
        self.assertIsNotNone(supervisor.worker)
        self.assertIsNone(supervisor.terminal)
        # The hinted window is a valid, strictly larger window the host may
        # re-request with the real decoded coverage.
        self.assertTrue(sup.valid_window(caught.exception.retry_window_ms))
        self.assertGreater(caught.exception.retry_window_ms, WINDOW)

    def test_native_context_hint_is_relative_to_the_request_window(self):
        # The strictly-above rule is checked against THIS request's window.
        supervisor = self.track(fixture_supervisor("native_context_hint"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=2000)
        self.assertEqual(caught.exception.code, "native_context_required")
        self.assertEqual(caught.exception.retry_window_ms, 3000)
        self.assertIsNotNone(supervisor.worker)

    def test_hint_on_a_foreign_error_code_fails_closed(self):
        supervisor = self.track(fixture_supervisor("hint_wrong_code"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "worker_protocol")
        self.assertIsNone(supervisor.worker, "an invalid hint must reap")

    def test_hint_on_a_success_response_fails_closed(self):
        supervisor = self.track(fixture_supervisor("hint_on_ok"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "worker_protocol")
        self.assertIsNone(supervisor.worker)

    def test_hint_of_wrong_type_fails_closed(self):
        supervisor = self.track(fixture_supervisor("hint_bool"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "worker_protocol")
        self.assertIsNone(supervisor.worker)

    def test_hint_not_above_the_request_window_fails_closed(self):
        supervisor = self.track(fixture_supervisor("hint_below_window"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "worker_protocol")
        self.assertIsNone(supervisor.worker)

    def test_hint_above_window_max_fails_closed(self):
        supervisor = self.track(fixture_supervisor("hint_above_max"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "worker_protocol")
        self.assertIsNone(supervisor.worker)

    def test_hint_with_unknown_fields_fails_closed(self):
        supervisor = self.track(fixture_supervisor("hint_unknown_field"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "worker_protocol")
        self.assertIsNone(supervisor.worker)

    def test_hint_with_drifted_identity_is_stale_and_reaped(self):
        # A graceful hint must never outrank identity: correlation and
        # identity are checked before the error branch, so a drifted identity
        # is a terminal stale response with the owned child reaped.
        supervisor = self.track(fixture_supervisor("hint_wrong_identity"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "stale_response")
        self.assertIsNone(caught.exception.retry_window_ms,
                          "no graceful hint may escape a stale response")
        self.assertIsNone(supervisor.worker, "the owned child must be reaped")
        self.assertIsNotNone(supervisor.terminal)

    def test_hint_with_wrong_request_id_is_stale_and_reaped(self):
        supervisor = self.track(fixture_supervisor("hint_wrong_correlation"))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "stale_response")
        self.assertIsNone(caught.exception.retry_window_ms,
                          "no graceful hint may escape a stale response")
        self.assertIsNone(supervisor.worker)
        self.assertIsNotNone(supervisor.terminal)

    def test_deadline_exceeded_fails_terminally_and_reaps(self):
        supervisor = self.track(fixture_supervisor(
            "timeout", startup_deadline_s=0.4, inference_deadline_s=0.4))
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "worker_timeout")
        self.assertIsNone(supervisor.worker, "timeout must reap the child")
        self.assertEqual(supervisor.terminal, "worker_timeout")

    def test_cancel_in_flight_reaps_only_the_owned_worker(self):
        supervisor = self.track(fixture_supervisor("timeout"))
        outcome: list[str] = []

        def run():
            try:
                supervisor.request(
                    identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
                outcome.append("unexpected-success")
            except sup.SessionError as error:
                outcome.append(error.code)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        time.sleep(0.15)           # the worker is genuinely busy
        supervisor.cancel()
        thread.join(timeout=5)
        self.assertIn(outcome[0], ("worker_cancelled", "worker_timeout"))
        self.assertIsNone(supervisor.worker)
        # A cancelled supervisor is terminal and never revives.
        with self.assertRaises(sup.SessionError):
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)

    def test_one_outstanding_request(self):
        supervisor = self.track(fixture_supervisor("timeout"))
        errors: list[str] = []

        def run():
            try:
                supervisor.request(
                    identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW)
            except sup.SessionError as error:
                errors.append(error.code)

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        time.sleep(0.15)
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(
                identity=IDENTITY, position_ms=POSITION, window_ms=WINDOW,
                request_id="5")
        self.assertEqual(caught.exception.code, "worker_busy")
        supervisor.cancel()
        thread.join(timeout=5)


class RequestGuardTests(unittest.TestCase):
    def test_overlong_request_is_rejected_before_spawn(self):
        self.assertEqual(sup.validate_request_line("x" * 5000),
                         "request_too_long")
        self.assertIsNone(sup.validate_request_line("short"))

    def test_identity_position_and_window_guards_precede_spawn(self):
        supervisor = fixture_supervisor("ok")
        for kwargs, code in [
            ({"identity": dict(IDENTITY, epoch="1" * 21)}, "bad_identity"),
            ({"identity": dict(IDENTITY, media="notanumber")}, "bad_identity"),
            ({"identity": dict(IDENTITY, generation="18446744073709551616")},
             "bad_identity"),
            ({"window_ms": WINDOW_MS_MIN - 1}, "bad_window"),
            ({"window_ms": WINDOW_MS_MAX + 1}, "bad_window"),
            ({"window_ms": "5000"}, "bad_window"),
            ({"source": "english"}, "bad_source"),
        ]:
            fields = {"identity": IDENTITY, "position_ms": POSITION,
                      "window_ms": WINDOW}
            fields.update(kwargs)
            with self.assertRaises(sup.SessionError) as caught:
                supervisor.request(**fields)
            self.assertEqual(caught.exception.code, code, kwargs)
        self.assertIsNone(supervisor.worker, "guards must not spawn the worker")

    def test_position_guard(self):
        supervisor = fixture_supervisor("ok")
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(identity=IDENTITY, position_ms=-1,
                               window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "bad_position")
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(identity=IDENTITY,
                               position_ms=21_600_001, window_ms=WINDOW)
        self.assertEqual(caught.exception.code, "bad_position")
        self.assertIsNone(supervisor.worker)

    def test_request_id_guard(self):
        supervisor = fixture_supervisor("ok")
        with self.assertRaises(sup.SessionError) as caught:
            supervisor.request(identity=IDENTITY, position_ms=POSITION,
                               window_ms=WINDOW, request_id="4294967296")
        self.assertEqual(caught.exception.code, "bad_request_id")
        self.assertIsNone(supervisor.worker)

    def test_deadline_bounds(self):
        with self.assertRaises(sup.SessionError) as caught:
            sup.Supervisor([sys.executable, FIXTURE], startup_deadline_s=121.0)
        self.assertEqual(caught.exception.code, "bad_deadline")
        with self.assertRaises(sup.SessionError) as caught:
            sup.Supervisor([sys.executable, FIXTURE], inference_deadline_s=0)
        self.assertEqual(caught.exception.code, "bad_deadline")

    def test_position_provider_is_used_when_no_explicit_position(self):
        supervisor = fixture_supervisor("ok")
        try:
            supervisor.position_provider = lambda: 10_000
            result = supervisor.request(identity=IDENTITY, window_ms=WINDOW)
            self.assertTrue(result.covered)
            owned = supervisor.worker
        finally:
            supervisor.cancel()
        self.assertIsNotNone(owned.poll())
        for stream in (owned.stdin, owned.stdout, owned.stderr):
            self.assertTrue(stream.closed)

    def test_position_provider_is_refreshed_after_worker_returns(self):
        positions = iter((10000, 20000))
        supervisor = fixture_supervisor("ok", position_provider=lambda: next(positions))
        try:
            result = supervisor.request(identity=IDENTITY, window_ms=WINDOW)
            self.assertFalse(result.covered)
        finally:
            supervisor.cancel()


class CliTests(unittest.TestCase):
    def test_missing_required_arguments_exit_two(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
            cli_module.main([])
        self.assertEqual(caught.exception.code, 2)

    def test_cli_never_stubs_the_backend(self):
        command = sup.build_worker_command(cli_module.build_parser().parse_args([
            "--media", "/tmp/x", "--model", "/tmp/m", "--bridge", "/tmp/b",
            "--python", sys.executable, "--device", "cpu",
            "--position", "0", "--window", "2000",
        ]))
        self.assertEqual(command[0], sys.executable)
        self.assertTrue(command[1].endswith(os.path.join("analysis", "worker.py")),
                        command)
        self.assertNotIn("worker_fixture", " ".join(command))

    def test_cli_rejects_bad_inputs_without_spawning(self):
        with tempfile.TemporaryDirectory() as tmp:
            media = os.path.join(tmp, "clip.wav")
            write_wav(media)
            model = os.path.join(tmp, "model")
            os.mkdir(model)
            cases = [
                (["--media", "http://x/y.wav", "--model", model,
                  "--bridge", "/tmp/b", "--position", "0", "--window", "2000"],
                 "bad_media"),
                (["--media", media, "--model", os.path.join(tmp, "gone"),
                  "--bridge", "/tmp/b", "--position", "0", "--window", "2000"],
                 "bad_model"),
                (["--media", "http://x/y.wav", "--model", model,
                  "--bridge", "/tmp/b", "--position", "0", "--window", "2000"],
                 "bad_media"),
                (["--media", media, "--model", model, "--bridge", "/tmp/b",
                  "--position", "0", "--window", "1999"], "bad_window"),
                (["--media", media, "--model", model, "--bridge", "/tmp/b",
                  "--position", "0", "--window", "2000"],
                 "bridge_missing"),
            ]
            for argv, code in cases:
                out = io.StringIO()
                err = io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    status = cli_module.main(argv)
                if code is None:
                    self.assertEqual(status, 2)  # argparse refusal
                    continue
                self.assertEqual(status, 2, argv)
                self.assertEqual(json.loads(out.getvalue())["error"], code, argv)


def ack_snapshot(ok: bool, error=None, resume: bool = False) -> dict:
    """A deterministic ack-shaped snapshot for unittest-injected responses."""
    return {
        "ok": ok,
        "request_id": "0",
        "error": error,
        "state": "analysis_held",
        "media": None,
        "epoch": "0",
        "revision": "0",
        "generation": "0",
        "playhead_ms": "0",
        "exhausted": False,
        "actions": {"pause": False, "resume": resume,
                    "cancel_analysis": False, "clear_cues": False},
    }


@unittest.skipUnless(BRIDGE_BIN, "bridge binary not built "
                    "(TIHULU_REQUIRE_BRIDGE=1 requires it)")
class CliSessionIntegrationTests(unittest.TestCase):
    """Actual `main()` + real Rust bridge; only the worker is injected.

    The production worker command is still built by `main()`, but the
    `Supervisor` it would spawn is replaced (via `unittest.mock` only, never
    a production CLI flag) with a real `Supervisor` driving the test-only
    `worker_fixture.py`: no model, no inference, no owner files, no network.
    """

    POSITION = 10_000
    WINDOW = 5_000

    def run_session_cli(self, scenario="ok", bridge_wrapper=None,
                        argv_extra=()):
        """Run `main()` once; return (status, parsed JSON line)."""
        with tempfile.TemporaryDirectory() as tmp:
            media = os.path.join(tmp, "clip.wav")
            write_wav(media)
            model = os.path.join(tmp, "model")
            os.mkdir(model)
            argv = ["--media", media, "--model", model,
                    "--bridge", BRIDGE_BIN,
                    "--position", str(self.POSITION),
                    "--window", str(self.WINDOW),
                    *argv_extra]
            real_supervisor = sup.Supervisor

            def factory(command, **kwargs):
                # The CLI's own worker command is discarded only here, inside
                # the test; production behaviour is unchanged.
                return real_supervisor(
                    [sys.executable, "-u", FIXTURE, "--scenario", scenario],
                    **kwargs)

            out = io.StringIO()
            with contextlib.ExitStack() as stack:
                stack.enter_context(
                    mock.patch.object(sup, "Supervisor", factory))
                if bridge_wrapper is not None:
                    stack.enter_context(
                        mock.patch.object(sup.BridgeClient, "command",
                                          bridge_wrapper))
                stack.enter_context(redirect_stdout(out))
                status = cli_module.main(argv)
            payload = json.loads(out.getvalue())
            return status, payload

    @staticmethod
    def ack_override(ok: bool, error=None, resume: bool = False):
        # Capture the real method BEFORE the patch installs this wrapper.
        real = sup.BridgeClient.command

        def wrapper(self, command, args=None):
            if command == "ack":
                return ack_snapshot(ok, error, resume)
            return real(self, command, args)

        return wrapper

    @staticmethod
    def drifting_second_state(drift_epoch_by=1):
        """Drift the identity of the post-inference state read."""
        real = sup.BridgeClient.command
        reads = []

        def wrapper(self, command, args=None):
            result = real(self, command, args)
            if command == "state":
                reads.append(command)
                if len(reads) >= 2:  # the fresh read after the worker returned
                    drifted = dict(result)
                    drifted["epoch"] = str(int(result["epoch"]) + drift_epoch_by)
                    return drifted
            return result

        return wrapper

    def test_default_reserved_handle_is_opened(self):
        status, payload = self.run_session_cli(scenario="ok")
        self.assertEqual(status, 0)
        self.assertTrue(payload["ok"])
        # No --media-handle: the reserved u64 max handle was opened instead.
        self.assertEqual(payload["identity"]["media"], str(2 ** 64 - 1))
        self.assertTrue(payload["hold_armed"])

    def test_explicit_handle_is_used(self):
        status, payload = self.run_session_cli(
            scenario="ok", argv_extra=["--media-handle", "4242"])
        self.assertEqual(status, 0)
        self.assertEqual(payload["identity"]["media"], "4242")

    def test_identity_is_captured_after_arm(self):
        status, payload = self.run_session_cli(scenario="ok")
        self.assertEqual(status, 0)
        identity = payload["identity"]
        # Drive a reference bridge through the same explicit sequence and
        # compare: the summary identity must be the POST-arm generation.
        reference = sup.BridgeClient(BRIDGE_BIN)
        self.addCleanup(reference.close)
        pre_arm = reference.command("open", [str(2 ** 64 - 1)])
        self.assertEqual(pre_arm["media"], identity["media"])
        reference.command("play")
        reference.command("position", [str(self.POSITION)])
        armed = reference.command("start_analysis")
        armed_generation = armed["generation"]
        post_arm = reference.state()
        self.assertEqual(identity["generation"], post_arm["generation"])
        self.assertEqual(identity["generation"], armed_generation)
        # The pre-arm snapshot would have been stale: the generation moved.
        self.assertNotEqual(identity["generation"],
                            str(int(armed_generation) - 1))

    def test_covered_window_ack_releases_hold(self):
        status, payload = self.run_session_cli(scenario="ok")
        self.assertEqual(status, 0)
        self.assertTrue(payload["covered"])
        self.assertEqual(payload["ack_gate"], "released")
        self.assertTrue(payload["ack"]["ok"])
        self.assertTrue(payload["ack"]["actions"]["resume"])

    def test_covered_ack_without_resume_is_accepted_not_rejected(self):
        status, payload = self.run_session_cli(
            scenario="ok",
            bridge_wrapper=self.ack_override(ok=True, resume=False))
        self.assertEqual(status, 0)
        self.assertTrue(payload["covered"])
        self.assertEqual(payload["ack_gate"], "accepted")
        self.assertTrue(payload["ack"]["ok"])
        self.assertFalse(payload["ack"]["actions"]["resume"])

    def test_ack_rejection_is_never_claimed_accepted(self):
        status, payload = self.run_session_cli(
            scenario="ok",
            bridge_wrapper=self.ack_override(ok=False, error="not_pending"))
        self.assertEqual(status, 0)
        self.assertTrue(payload["covered"])
        self.assertEqual(payload["ack_gate"], "ack_rejected")
        self.assertFalse(payload["ack"]["ok"])
        self.assertEqual(payload["ack"]["error"], "not_pending")

    def test_stale_controller_state_gates_stale_state(self):
        status, payload = self.run_session_cli(
            scenario="ok", bridge_wrapper=self.drifting_second_state())
        self.assertEqual(status, 0)
        self.assertTrue(payload["covered"])
        # A drifted controller identity must never release the hold.
        self.assertEqual(payload["ack_gate"], "stale_state")
        self.assertIsNone(payload["ack"])

    def test_uncovered_position_is_not_covered(self):
        status, payload = self.run_session_cli(scenario="shifted")
        self.assertEqual(status, 0)
        self.assertFalse(payload["covered"])
        self.assertEqual(payload["ack_gate"], "not_covered")
        self.assertIsNone(payload["ack"])


@unittest.skipUnless(BRIDGE_BIN, "bridge binary not built "
                    "(TIHULU_REQUIRE_BRIDGE=1 requires it)")
class RustBridgeIntegrationTests(unittest.TestCase):
    """Actual Rust bridge + fixture worker wiring; no ASR anywhere."""

    def session_supervisor(self, scenario="ok", **kwargs):
        supervisor = fixture_supervisor(scenario, **kwargs)
        self.addCleanup(supervisor.cancel)
        return supervisor

    def test_full_window_flow_gates_ack_on_coverage(self):
        bridge = sup.BridgeClient(BRIDGE_BIN)
        try:
            self.assertFalse(bridge.state()["media"])
            bridge.command("open", ["12345"])
            bridge.command("play")
            arm = bridge.command("start_analysis")
            self.assertTrue(arm["actions"]["pause"], "bridge must freeze playback")
            # Identity is captured from the CURRENT Rust state: start_analysis
            # advanced the generation, so an earlier snapshot would be stale.
            identity = {key: bridge.state()[key] for key in sup.IDENTITY_KEYS}
            bridge.command("position", ["10000"])
            supervisor = self.session_supervisor("ok")
            result = supervisor.request(
                identity=identity, position_ms=10_000, window_ms=5_000)
            self.assertTrue(result.covered)
            ack = bridge.command(
                "ack", [identity["media"], identity["epoch"], identity["revision"],
                        identity["generation"], "10000", "15000"])
            self.assertTrue(ack["ok"])
            self.assertTrue(ack["actions"]["resume"])
            self.assertEqual(bridge.state()["state"], "playing")
        finally:
            bridge.close()

    def test_short_eof_ack_only_covers_decoded_interval(self):
        bridge = sup.BridgeClient(BRIDGE_BIN)
        try:
            bridge.command("open", ["7"])
            bridge.command("play")
            bridge.command("start_analysis")
            identity = {key: bridge.state()[key] for key in sup.IDENTITY_KEYS}
            supervisor = self.session_supervisor("short_eof")
            # 12000 is inside the real decoded interval 12000..14500.
            result = supervisor.request(
                identity=identity, position_ms=12_000, window_ms=5_000)
            self.assertTrue(result.covered)
            bridge.command("position", ["12000"])
            ack = bridge.command(
                "ack", [identity["media"], identity["epoch"], identity["revision"],
                        identity["generation"], "12000", "14500"])
            self.assertTrue(ack["actions"]["resume"])
        finally:
            bridge.close()

    def test_cancel_reaps_only_the_owned_worker(self):
        bridge = sup.BridgeClient(BRIDGE_BIN)
        try:
            bridge.command("open", ["9"])
            bridge.command("play")
            bridge.command("start_analysis")
            supervisor = self.session_supervisor("timeout", startup_deadline_s=0.4,
                                                 inference_deadline_s=0.4)
            errors: list[str] = []

            def run():
                try:
                    supervisor.request(
                        identity={key: bridge.state()[key] for key in sup.IDENTITY_KEYS},
                        position_ms=10_000, window_ms=5_000)
                except sup.SessionError as error:
                    errors.append(error.code)

            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            time.sleep(0.15)
            supervisor.cancel()
            thread.join(timeout=5)
            self.assertIn(errors[0], ("worker_cancelled", "worker_timeout"))
            self.assertIsNone(supervisor.worker)
            # The bridge process was never touched by the worker cancellation.
            self.assertIsNone(bridge.process.poll(), "bridge must stay alive")
            self.assertTrue(bridge.state()["ok"])
            # A stale worker result can never release the bridge hold either.
            stale = bridge.command(
                "ack", ["9", "0", "0", "1", "0", "1000"])
            self.assertFalse(stale["actions"]["resume"])
        finally:
            bridge.close()


class SourceHygieneTests(unittest.TestCase):
    """No model imports anywhere; the CLI references the real worker only."""

    SOURCES = ("__init__.py", "supervisor.py", "cli.py", "worker_fixture.py")

    def test_no_model_or_network_imports(self):
        banned = {"faster_whisper", "numpy", "ctranslate2", "requests",
                  "urllib", "http", "socket"}
        for name in self.SOURCES:
            tree = ast.parse((SESSION_DIR / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], banned, name)
                elif isinstance(node, ast.ImportFrom):
                    self.assertNotIn((node.module or "").split(".")[0], banned, name)

    def test_session_sources_never_import_the_analysis_worker(self):
        for name in ("supervisor.py", "cli.py", "__init__.py"):
            source = (SESSION_DIR / name).read_text(encoding="utf-8")
            self.assertNotIn("import worker", source, name)

    def test_worker_fixture_is_test_only_and_labeled(self):
        source = (SESSION_DIR / "worker_fixture.py").read_text(encoding="utf-8")
        self.assertIn("TEST-ONLY", source)
        cli_source = (SESSION_DIR / "cli.py").read_text(encoding="utf-8")
        self.assertNotIn("worker_fixture", cli_source)


if __name__ == "__main__":  # pragma: no cover
    unittest.main(verbosity=2)
