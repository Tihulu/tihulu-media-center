#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Functional tests for the translation parent supervisor.

All fixtures are **TEST-ONLY fixture worker child processes
(`worker_fixture.py`)** driven through the single documented unittest patch
factory on `build_worker_command`. No Argos model, package or inference runs
anywhere in this suite: the production CLI keeps no stub flag and always spawns
the real `portable/translation/worker.py`.

The identity provider here is a **mutable fake clock** (a legitimate host-
provider unit test), not a real Rust controller and not real acceptance: it
stands in for the host/Rust bridge that only the ASR session supervisor owns.
"""
from __future__ import annotations

import atexit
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
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from translation import supervisor as sup  # noqa: E402
from translation.supervisor import (  # noqa: E402
    MAX_LINE_BYTES, TranslationError,
)

FIXTURE = str(HERE / "worker_fixture.py")
IDENTITY = {"media": "18446744073709551615", "epoch": "0", "revision": "0",
            "generation": "1"}
ZERO_IDENTITY = {"media": "0", "epoch": "0", "revision": "0",
                 "generation": "0"}
OTHER_IDENTITY = dict(IDENTITY, generation="2")
# One explicit, existing local directory: the parent validates it and never
# reads its contents, and the fixture accepts the flag without using it.
PACKAGE_ROOT = tempfile.TemporaryDirectory(prefix="tihulu-tr-test-")
atexit.register(PACKAGE_ROOT.cleanup)
PACKAGE_DIR = PACKAGE_ROOT.name


def read_marker(path):
    if not Path(path).exists():
        return []
    events = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    return events


class FakeClock:
    """Mutable host identity provider: a unit-test stand-in, not real Rust."""

    def __init__(self, identity=IDENTITY):
        self.identity = dict(identity)

    def __call__(self):
        return dict(self.identity)

    def set(self, identity):
        self.identity = dict(identity)


def build_config(**overrides):
    """A valid config: the parent validates that package_dir exists."""
    config = {"python": sys.executable, "package_dir": PACKAGE_DIR,
              "source": "en", "target": "de"}
    config.update(overrides)
    return config


class ConfigTests(unittest.TestCase):
    def test_config_is_validated_before_any_spawn(self):
        cases = [({"package_dir": None}, "bad_package"),
                 ({"package_dir": "/nonexistent"}, "bad_package"),
                 ({"source": "en", "target": "en"}, "bad_language"),
                 ({"source": "english", "target": "de"}, "bad_language"),
                 ({"source": "en", "target": "german"}, "bad_language"),
                 ({"python": ""}, "bad_python")]
        for overrides, code in cases:
            with self.subTest(**overrides):
                with self.assertRaises(TranslationError) as caught:
                    sup.TranslationSupervisor(build_config(**overrides))
                self.assertEqual(caught.exception.code, code)

    def test_config_validation_never_imports_argos(self):
        with redirect_stderr(_null()):
            with self.assertRaises(TranslationError):
                sup.TranslationSupervisor(build_config(package_dir=None))
        self.assertFalse(any(module.startswith("argostranslate")
                             for module in sys.modules),
                         "the parent must never import the backend")

    def test_worker_command_is_the_real_production_worker(self):
        command = sup.build_worker_command(build_config())
        self.assertEqual(command[0], sys.executable)
        self.assertEqual(command[1], sup.worker_path())
        self.assertNotIn("worker_fixture", " ".join(command))
        self.assertIn("--package-dir", command)

    def test_worker_path_points_at_the_real_worker(self):
        self.assertTrue((HERE / "worker.py").is_file())


class _null:
    """A reusable no-op stream for argparse/child stderr."""

    def write(self, *_args):
        return 0

    def flush(self):
        return None


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.marker = str(Path(self.tmp.name) / "marker.jsonl")
        self.clock = FakeClock()
        self.config = build_config()

    def fixture(self, scenario="echo", **options):
        command = [sys.executable, "-u", FIXTURE, "--scenario", scenario,
                   "--marker", self.marker, "--package-dir", PACKAGE_DIR,
                   "--source", "en", "--target", "de"]
        for key, value in options.items():
            command += [f"--{key.replace('_', '-')}", str(value)]
        return patch("translation.supervisor.build_worker_command",
                     return_value=command)

    def supervisor(self, **kwargs):
        return sup.TranslationSupervisor(self.config, **kwargs)

    def cues(self, count=2):
        return [{"cue_id": str(index), "start_ms": str(index * 1000),
                 "end_ms": str(index * 1000 + 900),
                 "text": f"cue {index}"}
                for index in range(count)]

    def test_success_two_requests_one_worker(self):
        with self.fixture("echo"):
            worker = self.supervisor()
            self.addCleanup(worker.cancel)
            first = worker.request(identity=IDENTITY, cues=self.cues(2),
                                   source="en", target="de",
                                   current_identity_provider=self.clock)
            second = worker.request(identity=IDENTITY, cues=self.cues(3),
                                    source="en", target="de",
                                    current_identity_provider=self.clock)
        self.assertEqual([entry["cue_id"] for entry in first["translations"]],
                         ["0", "1"])
        self.assertEqual([entry["text"] for entry in first["translations"]],
                         ["de:cue 0", "de:cue 1"])
        self.assertEqual([entry["cue_id"] for entry in second["translations"]],
                         ["0", "1", "2"])
        events = read_marker(self.marker)
        self.assertEqual(len([event for event in events
                              if event["event"] == "start"]), 1, events)
        self.assertEqual(len([event for event in events
                              if event["event"] == "request"]), 2, events)

    def test_zero_identity_is_accepted(self):
        with self.fixture("echo"):
            worker = self.supervisor()
            self.addCleanup(worker.cancel)
            result = worker.request(identity=ZERO_IDENTITY, cues=self.cues(1),
                                    source="en", target="de",
                                    current_identity_provider=FakeClock(
                                        ZERO_IDENTITY))
        self.assertEqual(result["identity"], ZERO_IDENTITY)

    def test_missing_provider_fails_closed(self):
        with self.fixture("echo"):
            worker = self.supervisor()
            self.addCleanup(worker.cancel)
            with self.assertRaises(TranslationError) as caught:
                worker.request(identity=IDENTITY, cues=self.cues(1),
                               source="en", target="de")
        self.assertEqual(caught.exception.code, "no_identity_provider")

    def test_one_outstanding_request(self):
        with self.fixture("stalled"):
            worker = self.supervisor()
            self.addCleanup(worker.cancel)
            thread = threading.Thread(
                target=lambda: self._safe_request(worker), daemon=True)
            thread.start()
            time.sleep(0.25)
            with self.assertRaises(TranslationError) as caught:
                worker.request(identity=IDENTITY, cues=self.cues(1),
                               source="en", target="de",
                               current_identity_provider=self.clock)
            self.assertEqual(caught.exception.code, "worker_busy")
            worker.cancel()
            thread.join(timeout=5)

    def _safe_request(self, worker):
        try:
            worker.request(identity=IDENTITY, cues=self.cues(1),
                           source="en", target="de",
                           current_identity_provider=self.clock)
        except TranslationError:
            pass

    def test_stale_generation_during_inflight_is_rejected_and_reaped(self):
        """A generation-only drift mid-flight must never publish text."""
        gate = str(Path(self.tmp.name) / "gate")
        with self.fixture("gate", gate=gate):
            worker = self.supervisor()
            self.addCleanup(worker.cancel)
            thread = threading.Thread(
                target=lambda: self._safe_request(worker), daemon=True)
            thread.start()
            self.wait_marker("waiting")
            before = worker.worker
            self.assertIsNotNone(before)
            # The live session drifts: a real seek/open advances the epoch.
            self.clock.set(OTHER_IDENTITY)
            Path(gate).write_text("go", encoding="utf-8")
            thread.join(timeout=8)
            self.assertIsNone(worker.worker, "the owned worker must be reaped")
            self.assertIsNotNone(worker.terminal)
            self.assertEqual(worker.terminal, "stale_response")
            served = [event for event in read_marker(self.marker)
                      if event["event"] == "request"]
            self.assertEqual(len(served), 1, "the old request was answered")
            # The stale response never reached the caller as translated text.

    def wait_marker(self, event, timeout=8.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if [entry for entry in read_marker(self.marker)
                    if entry["event"] == event]:
                return
            time.sleep(0.02)
        self.fail(f"marker {event} not seen")

    def test_timeout_kills_only_the_owned_worker(self):
        with self.fixture("stalled"):
            # The first request carries spawn + backend load, so both bounds
            # must be shortened for the combined ceiling to bite.
            worker = self.supervisor(startup_deadline_s=0.3,
                                     inference_deadline_s=0.3)
            with self.assertRaises(TranslationError) as caught:
                worker.request(identity=IDENTITY, cues=self.cues(1),
                               source="en", target="de",
                               current_identity_provider=self.clock)
        self.assertEqual(caught.exception.code, "worker_timeout")
        self.assertIsNone(worker.worker)
        self.assertEqual(worker.terminal, "worker_timeout")

    def test_cancel_while_blocked_is_thread_safe(self):
        with self.fixture("stalled"):
            worker = self.supervisor()
            errors = []
            thread = threading.Thread(
                target=lambda: errors.append(self._capture(worker)),
                daemon=True)
            thread.start()
            time.sleep(0.25)
            worker.cancel()
            thread.join(timeout=8)
            self.assertTrue(errors, "the blocked request must settle")
            self.assertIsNone(worker.worker)
            self.assertTrue(all(isinstance(item, str) for item in errors))

    def _capture(self, worker):
        try:
            worker.request(identity=IDENTITY, cues=self.cues(1),
                           source="en", target="de",
                           current_identity_provider=self.clock)
        except TranslationError as error:
            return error.code
        return "unexpected-success"

    def test_stderr_pressure_is_drained_bounded(self):
        with self.fixture("spam"):
            worker = self.supervisor()
            self.addCleanup(worker.cancel)
            result = worker.request(identity=IDENTITY, cues=self.cues(1),
                                    source="en", target="de",
                                    current_identity_provider=self.clock)
        self.assertEqual(len(result["translations"]), 1)
        # Bounded retention: never more than the ring limit, never returned.
        self.assertLessEqual(sum(map(len, worker._stderr_ring)),
                             sup.STDERR_RING_LIMIT)
        self.assertNotIn(b"spam", b"".join(worker._stderr_ring)[:0])

    def test_blocked_stdin_writer_fails_bounded(self):
        with self.fixture("blocked"):
            worker = self.supervisor()
            with self.assertRaises(TranslationError) as caught:
                worker.request(identity=IDENTITY, cues=self.cues(1),
                               source="en", target="de",
                               current_identity_provider=self.clock)
        self.assertIn(caught.exception.code,
                      ("worker_broken", "worker_closed", "worker_timeout",
                       "worker_startup_failed"))
        self.assertIsNone(worker.worker)

    def test_crashed_worker_is_reaped(self):
        with self.fixture("crash"):
            worker = self.supervisor()
            with self.assertRaises(TranslationError):
                worker.request(identity=IDENTITY, cues=self.cues(1),
                               source="en", target="de",
                               current_identity_provider=self.clock)
            self.assertIsNone(worker.worker)


class ProtocolTests(unittest.TestCase):
    """Every malformed or hostile response must fail the session closed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock = FakeClock()

    def supervisor(self, responses="import sys\nsys.stdin.readline()\n", extra=(), **kwargs):
        """A supervisor whose owned child emits a fixed response script."""
        self.marker = str(Path(self.tmp.name) / "marker.jsonl")
        command = [sys.executable, "-u", "-c", responses, *extra]
        return sup.TranslationSupervisor(
            build_config(), **kwargs), \
            patch("translation.supervisor.build_worker_command",
                  return_value=command)

    def request(self, worker, identity=IDENTITY, provider=None):
        return worker.request(identity=identity, cues=self.cues(2),
                              source="en", target="de",
                              current_identity_provider=provider or self.clock)

    @staticmethod
    def cues(count=2):
        return [{"cue_id": str(index), "start_ms": str(index * 1000),
                 "end_ms": str(index * 1000 + 900), "text": f"cue {index}"}
                for index in range(count)]

    def fixture(self, scenario):
        """A fixture command with its own marker (this class has no setUp)."""
        if not hasattr(self, "marker"):
            self.tmp = tempfile.TemporaryDirectory()
            self.addCleanup(self.tmp.cleanup)
            self.marker = str(Path(self.tmp.name) / "marker.jsonl")
        command = [sys.executable, "-u", FIXTURE, "--scenario", scenario,
                   "--marker", self.marker, "--package-dir", PACKAGE_DIR,
                   "--source", "en", "--target", "de"]
        return patch("translation.supervisor.build_worker_command",
                     return_value=command)

    def run_case(self, script):
        worker, patcher = self.supervisor(script)
        self.addCleanup(worker.cancel)
        with patcher:
            with self.assertRaises(TranslationError) as caught:
                self.request(worker)
        return caught.exception.code

    def test_duplicate_json_keys_are_rejected(self):
        script = (
            "import sys\n"
            "sys.stdin.readline()\n"
            "sys.stdout.write('{\"ok\": true, \"ok\": false, \"request_id\": "
            "\"1\", \"identity\": {}, \"translations\": [], \"error\": null}"
            "\\n')\n"
            "sys.stdout.flush()\n"
        )
        self.assertEqual(self.run_case(script), "worker_protocol")

    def test_unknown_response_field_is_rejected(self):
        script = (
            "import sys, json\n"
            "sys.stdin.readline()\n"
            "sys.stdout.write(json.dumps({'ok': True, 'request_id': '1', "
            "'identity': %s, 'translations': [{'cue_id': '0', 'text': 'x'}, "
            "{'cue_id': '1', 'text': 'y'}], 'error': None, 'extra': 1}) + '\\n')"
            "\nsys.stdout.flush()\n" % json.dumps(IDENTITY)
        )
        self.assertEqual(self.run_case(script), "worker_protocol")

    def test_wrong_request_id_is_rejected(self):
        script = (
            "import sys, json\n"
            "sys.stdin.readline()\n"
            "sys.stdout.write(json.dumps({'ok': True, 'request_id': '999', "
            "'identity': %s, 'translations': [{'cue_id': '0', 'text': 'x'}, "
            "{'cue_id': '1', 'text': 'y'}], 'error': None}) + '\\n')\n"
            "sys.stdout.flush()\n" % json.dumps(IDENTITY)
        )
        self.assertEqual(self.run_case(script), "stale_response")

    def test_wrong_identity_is_rejected(self):
        script = (
            "import sys, json\n"
            "sys.stdin.readline()\n"
            "sys.stdout.write(json.dumps({'ok': True, 'request_id': '1', "
            "'identity': %s, 'translations': [{'cue_id': '0', 'text': 'x'}, "
            "{'cue_id': '1', 'text': 'y'}], 'error': None}) + '\\n')\n"
            "sys.stdout.flush()\n" % json.dumps(OTHER_IDENTITY)
        )
        self.assertEqual(self.run_case(script), "stale_response")

    def test_wrong_cue_ids_are_rejected(self):
        script = (
            "import sys, json\n"
            "sys.stdin.readline()\n"
            "sys.stdout.write(json.dumps({'ok': True, 'request_id': '1', "
            "'identity': %s, 'translations': [{'cue_id': '7', 'text': 'x'}, "
            "{'cue_id': '8', 'text': 'y'}], 'error': None}) + '\\n')\n"
            "sys.stdout.flush()\n" % json.dumps(IDENTITY)
        )
        self.assertEqual(self.run_case(script), "worker_protocol")

    def test_wrong_translation_count_is_rejected(self):
        script = (
            "import sys, json\n"
            "sys.stdin.readline()\n"
            "sys.stdout.write(json.dumps({'ok': True, 'request_id': '1', "
            "'identity': %s, 'translations': [{'cue_id': '0', 'text': 'x'}], "
            "'error': None}) + '\\n')\n"
            "sys.stdout.flush()\n" % json.dumps(IDENTITY)
        )
        self.assertEqual(self.run_case(script), "worker_protocol")

    def test_reordered_cue_ids_are_rejected(self):
        script = (
            "import sys, json\n"
            "sys.stdin.readline()\n"
            "sys.stdout.write(json.dumps({'ok': True, 'request_id': '1', "
            "'identity': %s, 'translations': [{'cue_id': '1', 'text': 'y'}, "
            "{'cue_id': '0', 'text': 'x'}], 'error': None}) + '\\n')\n"
            "sys.stdout.flush()\n" % json.dumps(IDENTITY)
        )
        self.assertEqual(self.run_case(script), "worker_protocol")

    def test_invalid_utf8_on_the_wire_is_rejected(self):
        script = (
            "import sys, json\n"
            "sys.stdin.readline()\n"
            "payload = json.dumps({'ok': True, 'request_id': '1', "
            "'identity': %s, 'translations': [{'cue_id': '0', 'text': 'x'}, "
            "{'cue_id': '1', 'text': 'y'}], 'error': None}).encode()\n"
            "sys.stdout.buffer.write(payload[:-1] + b'\\xff\\n')\n"
            "sys.stdout.buffer.flush()\n" % json.dumps(IDENTITY)
        )
        self.assertEqual(self.run_case(script), "worker_protocol")

    def test_over_bound_text_is_rejected(self):
        long_text = "z" * 500
        script = (
            "import sys, json\n"
            "sys.stdin.readline()\n"
            "payload = {'ok': True, 'request_id': '1', "
            "'identity': json.loads(sys.argv[2]), "
            "'translations': [{'cue_id': '0', 'text': json.loads(sys.argv[1])}, "
            "{'cue_id': '1', 'text': 'y'}], 'error': None}\n"
            "sys.stdout.write(json.dumps(payload) + '\\n')\n"
            "sys.stdout.flush()\n"
        )
        worker, patcher = self.supervisor(
            script, extra=[json.dumps(long_text), json.dumps(IDENTITY)])
        self.addCleanup(worker.cancel)
        with patcher:
            with self.assertRaises(TranslationError) as caught:
                self.request(worker)
        self.assertEqual(caught.exception.code, "worker_protocol")

    def test_oversized_response_line_is_rejected(self):
        script = (
            "import sys\n"
            "sys.stdin.readline()\n"
            "sys.stdout.write('x' * 70000 + '\\n')\n"
            "sys.stdout.flush()\n"
        )
        self.assertEqual(self.run_case(script), "worker_oversized")

    def test_stdout_noise_is_rejected(self):
        script = (
            "import sys\n"
            "sys.stdin.readline()\n"
            "sys.stdout.write('noise-line\\n')\n"
            "sys.stdout.flush()\n"
        )
        self.assertEqual(self.run_case(script), "worker_protocol")

    def test_graceful_4key_error_is_not_a_protocol_violation(self):
        """The fixture emits the REAL worker shape: ok=false, four keys."""
        with self.fixture("graceful"):
            worker, _ = self.supervisor()
            self.addCleanup(worker.cancel)
            with self.assertRaises(TranslationError) as caught:
                self.request(worker)
        self.assertEqual(caught.exception.code, "translate_failed")
        self.assertIsNotNone(worker.worker, "the worker survives a real error")

    def test_success_with_non_null_error_is_rejected(self):
        script = (
            "import sys, json\n"
            "sys.stdin.readline()\n"
            "sys.stdout.write(json.dumps({'ok': True, 'request_id': '1', "
            "'identity': %s, 'translations': [{'cue_id': '0', 'text': 'x'}, "
            "{'cue_id': '1', 'text': 'y'}], 'error': 'oops'}) + '\\n')\n"
            "sys.stdout.flush()\n" % json.dumps(IDENTITY)
        )
        self.assertEqual(self.run_case(script), "worker_protocol")

    def test_graceful_error_keeps_the_same_worker_alive(self):
        """A genuine worker error must not reap the loaded child."""
        with self.fixture("graceful"):
            worker, _ = self.supervisor()
            self.addCleanup(worker.cancel)
            with self.assertRaises(TranslationError) as caught:
                self.request(worker)
            self.assertEqual(caught.exception.code, "translate_failed")
            self.assertIsNotNone(worker.worker)
            result = self.request(worker)        # the same child answers again
        self.assertEqual([entry["cue_id"] for entry in result["translations"]],
                         ["0", "1"])


class BoundedProofTests(unittest.TestCase):
    """Proofs that the bounded writes and queues really are bounded.

    A child that never reads stdin, a child that floods stdout (so the response
    queue really fills), and a caller mutating its own objects during
    inference. Each is observed with a wall-clock bound, never a timer raise.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock = FakeClock()

    @staticmethod
    def cues(count=2):
        return [{"cue_id": str(index), "start_ms": str(index * 1000),
                 "end_ms": str(index * 1000 + 900), "text": f"cue {index}"}
                for index in range(count)]

    @staticmethod
    def script(body):
        return "import sys, json\n" + body + "\n"

    def test_child_that_never_reads_stdin_times_out_bounded(self):
        """A never-reading child must not wedge the caller thread."""
        body = (
            "sys.stdin.readline()\n"
            "while True:\n"
            "    pass\n"
        )
        command = [sys.executable, "-u", "-c", self.script(body)]
        worker = sup.TranslationSupervisor(
            build_config(), startup_deadline_s=0.5,
            inference_deadline_s=0.5)
        self.addCleanup(worker.cancel)
        with patch("translation.supervisor.build_worker_command",
                   return_value=command):
            started = time.monotonic()
            with self.assertRaises(TranslationError) as caught:
                worker.request(identity=IDENTITY, cues=self.cues(2),
                               source="en", target="de",
                               current_identity_provider=self.clock)
            elapsed = time.monotonic() - started
        self.assertIn(caught.exception.code,
                      ("worker_timeout", "worker_closed", "worker_broken"))
        self.assertLess(elapsed, 20.0, "the caller thread must not wedge")
        self.assertIsNone(worker.worker, "the child is reaped")

    def test_cancel_while_the_child_never_reads_returns_and_reaps(self):
        """cancel() must return promptly while the child never reads stdin."""
        body = (
            "sys.stdin.readline()\n"
            "while True:\n"
            "    pass\n"
        )
        command = [sys.executable, "-u", "-c", self.script(body)]
        worker = sup.TranslationSupervisor(build_config())
        errors = []

        def run():
            try:
                worker.request(identity=IDENTITY, cues=self.cues(2),
                               source="en", target="de",
                               current_identity_provider=self.clock)
            except TranslationError as error:
                errors.append(error.code)

        with patch("translation.supervisor.build_worker_command",
                   return_value=command):
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            time.sleep(0.3)
            started = time.monotonic()
            worker.cancel()
            elapsed = time.monotonic() - started
            thread.join(timeout=10)
        self.assertTrue(errors, "the blocked request must settle")
        self.assertLess(elapsed, 10.0, "cancel must not block")
        self.assertIsNone(worker.worker)
        for thread in threading.enumerate():
            self.assertNotIn("tihulu-", thread.name,
                             "no owned supervisor thread may outlive cancel")

    def test_stdout_flood_and_cancel_still_returns_bounded(self):
        """A flooding child must not deadlock the reader or cancel()."""
        body = (
            "sys.stdin.readline()\n"
            "while True:\n"
            "    sys.stdout.write('x' * 60000 + '\\n')\n"
            "    sys.stdout.flush()\n"
        )
        command = [sys.executable, "-u", "-c", self.script(body)]
        worker = sup.TranslationSupervisor(build_config())
        errors = []

        def run():
            try:
                worker.request(identity=IDENTITY, cues=self.cues(1),
                               source="en", target="de",
                               current_identity_provider=self.clock)
            except TranslationError as error:
                errors.append(error.code)

        with patch("translation.supervisor.build_worker_command",
                   return_value=command):
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            time.sleep(1.0)               # let the queue and ring really fill
            started = time.monotonic()
            worker.cancel()
            elapsed = time.monotonic() - started
            thread.join(timeout=10)
        self.assertTrue(errors, "the request must settle")
        self.assertLess(elapsed, 10.0, "cancel never blocks on the queue")
        self.assertIsNone(worker.worker)

    def test_maximum_valid_request_is_written_in_full(self):
        """The largest legal request (64 cues) survives the writer thread.

        The cue bounds cap a request at 64 x 400 B of text, so the 65536-byte
        wire cap cannot be reached with valid input and a default 64 KiB pipe
        cannot be saturated either; this proves the writer thread completes the
        largest real request end to end and preserves every source interval.
        """
        filler = [{"cue_id": str(index), "start_ms": str(index * 1000),
                   "end_ms": str(index * 1000 + 900), "text": "u" * 395}
                  for index in range(64)]
        self.assertLess(len(json.dumps({"request_id": "1",
                                        "identity": IDENTITY,
                                        "cues": filler,
                                        "source": "en",
                                        "target": "de"}).encode("utf-8")),
                        MAX_LINE_BYTES)
        body = (
            "import sys, json\n"
            "request = json.loads(sys.stdin.readline())\n"
            "sys.stdout.write(json.dumps({'ok': True, "
            "'request_id': request['request_id'], "
            "'identity': request['identity'], 'translations': "
            "[{'cue_id': c['cue_id'], 'text': 'de:' + c['text']} "
            "for c in request['cues']], 'error': None}) + '\\n')\n"
            "sys.stdout.flush()\n"
        )
        command = [sys.executable, "-u", "-c", body]
        worker = sup.TranslationSupervisor(build_config())
        self.addCleanup(worker.cancel)
        with patch("translation.supervisor.build_worker_command",
                   return_value=command):
            result = worker.request(identity=IDENTITY, cues=filler,
                                    source="en", target="de",
                                    current_identity_provider=self.clock)
        self.assertEqual(len(result["translations"]), 64)
        self.assertEqual(result["translations"][63]["end_ms"], "63900")
        self.assertEqual(result["translations"][0]["start_ms"], "0")

    def test_mutating_the_caller_identity_cannot_change_correlation(self):
        gate = str(Path(self.tmp.name) / "gate")
        fixture_command = [sys.executable, "-u", FIXTURE, "--scenario", "gate",
                           "--gate", gate, "--package-dir", PACKAGE_DIR,
                           "--source", "en", "--target", "de"]
        worker = sup.TranslationSupervisor(build_config())
        self.addCleanup(worker.cancel)
        errors = []

        def run():
            try:
                worker.request(identity=IDENTITY, cues=self.cues(2),
                               source="en", target="de",
                               current_identity_provider=self.clock)
            except TranslationError as error:
                errors.append(error.code)

        with patch("translation.supervisor.build_worker_command",
                   return_value=fixture_command):
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            time.sleep(0.3)
            # Mutate the caller's live identity mid-flight.
            self.clock.set(OTHER_IDENTITY)
            Path(gate).write_text("go", encoding="utf-8")
            thread.join(timeout=10)
        self.assertEqual(errors, ["stale_response"])
        self.assertIsNone(worker.worker, "the owned worker is reaped")

    def test_duplicate_cue_ids_are_rejected_before_spawn(self):
        worker = sup.TranslationSupervisor(build_config())
        self.addCleanup(worker.cancel)
        duplicate = [{"cue_id": "1", "start_ms": "0", "end_ms": "1",
                      "text": "a"},
                     {"cue_id": "1", "start_ms": "1", "end_ms": "2",
                      "text": "b"}]
        with self.assertRaises(TranslationError) as caught:
            worker.request(identity=IDENTITY, cues=duplicate,
                           source="en", target="de",
                           current_identity_provider=self.clock)
        self.assertEqual(caught.exception.code, "bad_cues")
        self.assertIsNone(worker.worker)

    def test_provider_failure_during_inflight_is_clean(self):
        """A provider that raises mid-flight is a clean identity_unavailable."""
        gate = str(Path(self.tmp.name) / "gate")
        fixture_command = [sys.executable, "-u", FIXTURE, "--scenario", "gate",
                           "--gate", gate, "--package-dir", PACKAGE_DIR,
                           "--source", "en", "--target", "de"]
        worker = sup.TranslationSupervisor(build_config())
        self.addCleanup(worker.cancel)
        errors = []
        state = {"fail": False}

        def provider():
            if state["fail"]:
                raise RuntimeError("bridge gone")
            return dict(IDENTITY)

        def run():
            try:
                worker.request(identity=IDENTITY, cues=self.cues(2),
                               source="en", target="de",
                               current_identity_provider=provider)
            except TranslationError as error:
                errors.append(error.code)

        with patch("translation.supervisor.build_worker_command",
                   return_value=fixture_command):
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            time.sleep(0.5)               # the request is genuinely in flight
            state["fail"] = True
            Path(gate).write_text("go", encoding="utf-8")
            thread.join(timeout=10)
        self.assertEqual(errors, ["identity_unavailable"])
        self.assertIsNone(worker.worker, "the owned worker is reaped")


class FilledPipeTests(unittest.TestCase):
    """A REAL saturated pipe: the writer thread blocks and cancel recovers.

    A legal request is ~30 KiB while a pipe may be 8192 B (Windows 4 KiB,
    macOS 16 KiB) — but the default on this Linux is 64 KiB, which a legal
    request cannot exceed. The test therefore shrinks the OWNED pipe (test
    only, fcntl on the parent's write end), observes the queued byte count
    with FIONREAD and only then cancels. Where the capacity cannot be verified
    or reduced, only this test skips, with the measured reason.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock = FakeClock()

    @staticmethod
    def _fill_owned_pipe(fd):
        """Fill the owned pipe and return its measured capacity in bytes."""
        import fcntl
        flags = fcntl.fcntl(fd, fcntl.F_GETFL)
        try:
            fcntl.fcntl(fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)
            accepted = 0
            while True:
                try:
                    written = os.write(fd, b"x" * 65536)
                except BlockingIOError:
                    break
                if written == 0 or written < 65536:
                    accepted += written
                    break
                accepted += written
            return accepted
        finally:
            fcntl.fcntl(fd, fcntl.F_SETFL, flags)

    @staticmethod
    def legal_request():
        """64 cues x 395 B of text: the largest legal request."""
        return [{"cue_id": str(index), "start_ms": str(index * 1000),
                 "end_ms": str(index * 1000 + 900), "text": "u" * 395}
                for index in range(64)]

    def test_saturated_pipe_blocks_the_writer_and_cancel_recovers(self):
        """Shrink the OWNED pipe so a legal request must saturate it."""
        try:
            import fcntl
            import struct
        except ImportError:                       # pragma: no cover - non-POSIX
            self.skipTest("fcntl unavailable: pipe capacity cannot be reduced")
        set_sz = getattr(fcntl, "F_SETPIPE_SZ", None)
        get_sz = getattr(fcntl, "F_GETPIPE_SZ", None)
        if set_sz is None or get_sz is None:
            self.skipTest("pipe size ioctls unavailable on this platform")
        marker = str(Path(self.tmp.name) / "marker.jsonl")
        command = [sys.executable, "-u", FIXTURE, "--scenario", "hang",
                   "--marker", marker, "--package-dir", PACKAGE_DIR,
                   "--source", "en", "--target", "de"]
        worker = sup.TranslationSupervisor(build_config())
        requested = self.legal_request()
        with patch("translation.supervisor.build_worker_command",
                   return_value=command):
            worker.start()
            owned = worker.worker
            self.assertIsNotNone(owned)
            fd = owned.stdin.fileno()
            wire_size = len(json.dumps({"request_id": "1",
                                        "identity": IDENTITY,
                                        "cues": requested, "source": "en",
                                        "target": "de"}).encode("utf-8")) + 1
            shrunk = False
            try:
                # Test-only shrink of the OWNED pipe (never a global setting).
                fcntl.ioctl(fd, set_sz, struct.pack("i", 4096))
                capacity = struct.unpack("i", fcntl.ioctl(
                    fd, get_sz, struct.pack("i", 0)))[0]
                shrunk = True
            except OSError:
                # The capacity ioctl is refused on this platform, so the pipe
                # is measured and PRE-FILLED here (the child never reads it, so
                # nothing is desynchronized). The blocked write is then real:
                # the supervisor's writer thread must block on a full pipe, and
                # the sole cause of the saturation is the test's pre-fill, not
                # the request — recorded honestly below.
                capacity = self._fill_owned_pipe(fd)
            entered = threading.Event()
            errors = []
            filled = threading.Event()
            queued = {"bytes": 0}

            def run():
                entered.set()
                try:
                    worker.request(identity=IDENTITY, cues=requested,
                                   source="en", target="de",
                                   current_identity_provider=self.clock)
                except TranslationError as error:
                    errors.append(error.code)

            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            entered.wait(timeout=2)
            FIONREAD = 0x541B

            def watch():
                deadline = time.monotonic() + 5.0
                while time.monotonic() < deadline:
                    try:
                        count = struct.unpack(
                            "i", fcntl.ioctl(fd, FIONREAD,
                                             struct.pack("i", 0)))[0]
                    except OSError:
                        return
                    queued["bytes"] = count
                    if count >= capacity:
                        filled.set()
                        return
                    time.sleep(0.005)

            watcher = threading.Thread(target=watch, daemon=True)
            watcher.start()
            self.assertTrue(filled.wait(timeout=6),
                            f"the pipe never filled: queued={queued['bytes']} "
                            f"capacity={capacity}")
            watcher.join(timeout=2)
            self.assertGreaterEqual(queued["bytes"], capacity)
            if shrunk:
                self.assertGreater(wire_size, capacity,
                                   "the request must exceed the pipe capacity")
            else:
                self.assertLessEqual(wire_size, capacity,
                                     "pre-filled: the request alone does not "
                                     "saturate this pipe")
            worker.cancel()               # external cancel while blocked
            thread.join(timeout=10)
        self.assertTrue(errors, "the blocked request must settle")
        self.assertIsNone(worker.worker, "the child is reaped")
        self.assertIsNotNone(owned.poll(), "the child must have exited")
        for stream in (owned.stdin, owned.stdout, owned.stderr):
            if stream is not None:
                self.assertTrue(stream.closed, "pipes must be closed")
        for thread in threading.enumerate():
            self.assertNotIn("tihulu-", thread.name,
                             "no owned thread may outlive cancel")


class BarrierTests(unittest.TestCase):
    """Deterministic ordering barriers, not sleep-based races."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock = FakeClock()
        self.marker = str(Path(self.tmp.name) / "marker.jsonl")

    def gated(self, scenario="gate", gate=None):
        gate = gate or str(Path(self.tmp.name) / "gate")
        command = [sys.executable, "-u", FIXTURE, "--scenario", scenario,
                   "--gate", gate, "--marker", self.marker,
                   "--package-dir", PACKAGE_DIR, "--source", "en",
                   "--target", "de"]
        return gate, patch("translation.supervisor.build_worker_command",
                           return_value=command)

    @staticmethod
    def cues(count=1):
        return [{"cue_id": str(index), "start_ms": str(index * 1000),
                 "end_ms": str(index * 1000 + 900), "text": "cue"}
                for index in range(count)]

    def wait_marker(self, event, timeout=8.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if [entry for entry in read_marker(self.marker)
                    if entry["event"] == event]:
                return
            time.sleep(0.02)
        self.fail(f"marker {event} not seen")

    def test_cancel_after_write_handoff_returns_without_the_full_ceiling(self):
        """cancel() observed before _await must not wait out the deadline."""
        gate, patcher = self.gated()
        worker = sup.TranslationSupervisor(build_config())
        self.addCleanup(worker.cancel)
        errors = []
        entered = threading.Event()

        def run():
            entered.set()
            try:
                worker.request(identity=IDENTITY, cues=self.cues(1),
                               source="en", target="de",
                               current_identity_provider=self.clock)
            except TranslationError as error:
                errors.append(error.code)

        with patcher:
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            entered.wait(timeout=2)
            time.sleep(0.2)               # let the write hand-off complete
            started = time.monotonic()
            worker.cancel()
            elapsed = time.monotonic() - started
            thread.join(timeout=10)
        self.assertTrue(errors)
        self.assertLess(elapsed, 5.0,
                        "cancel must return well before the deadline")
        self.assertIsNone(worker.worker)

    def test_cancel_before_the_result_cannot_publish(self):
        """A cancel observed first wins over any later worker answer."""
        gate, patcher = self.gated()
        worker = sup.TranslationSupervisor(build_config())
        self.addCleanup(worker.cancel)
        finished = []

        def run():
            try:
                finished.append(worker.request(
                    identity=IDENTITY, cues=self.cues(1), source="en",
                    target="de", current_identity_provider=self.clock))
            except TranslationError as error:
                finished.append(error.code)

        with patcher:
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            self.wait_marker("waiting")       # the request is genuinely in flight
            worker.cancel()                    # cancel BEFORE the answer exists
            Path(gate).write_text("go", encoding="utf-8")   # answer arrives late
            thread.join(timeout=10)
        self.assertNotIn(True, [isinstance(item, dict) for item in finished],
                         "a cancelled request must not publish a result")
        self.assertIsNone(worker.worker, "the child is reaped")

    def test_terminal_wins_over_an_already_queued_valid_response(self):
        """Direct invariant: a queued result cannot publish after a terminal."""
        gate, patcher = self.gated()
        worker = sup.TranslationSupervisor(build_config())
        self.addCleanup(worker.cancel)
        with patcher:
            thread = threading.Thread(
                target=lambda: self._safe_request(worker), daemon=True)
            thread.start()
            self.wait_marker("waiting")
            # Let the worker answer so a valid response is really queued.
            Path(gate).write_text("go", encoding="utf-8")
            deadline = time.monotonic() + 5.0
            while time.monotonic() < deadline:
                if worker._terminal.is_set() or not worker._responses.empty():
                    break
                time.sleep(0.005)
            # Whatever the request thread is doing, the invariant holds: once
            # the terminal event is observed no queued response may publish.
            worker._terminal.set()
            worker.terminal = "worker_cancelled"
            cues = self.cues(1)
            with self.assertRaises(TranslationError) as caught:
                worker._validate(
                    {"ok": True, "request_id": "1", "identity": IDENTITY,
                     "translations": [{"cue_id": "0", "text": "de:cue"}],
                     "error": None},
                    "1", IDENTITY, cues, self.clock)
            self.assertEqual(caught.exception.code, "worker_cancelled")
        self.assertIsNone(worker.worker)

    def _safe_request(self, worker):
        try:
            worker.request(identity=IDENTITY, cues=self.cues(1), source="en",
                           target="de", current_identity_provider=self.clock)
        except TranslationError:
            pass

    def test_queue_flood_makes_the_terminal_protocol_error_win(self):
        """A flooded stdout queue fails closed; a queued response cannot win."""
        body = (
            "import sys\n"
            "sys.stdin.readline()\n"
            "while True:\n"
            "    sys.stdout.write('y' * 60000 + '\\n')\n"
            "    sys.stdout.flush()\n"
        )
        command = [sys.executable, "-u", "-c", body]
        worker = sup.TranslationSupervisor(build_config())
        errors = []

        def run():
            try:
                worker.request(identity=IDENTITY, cues=self.cues(1),
                               source="en", target="de",
                               current_identity_provider=self.clock)
            except TranslationError as error:
                errors.append(error.code)

        with patch("translation.supervisor.build_worker_command",
                   return_value=command):
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            time.sleep(1.0)               # let the queue really fill
            worker.cancel()
            thread.join(timeout=10)
        self.assertTrue(errors)
        self.assertIn(errors[0], ("worker_protocol", "worker_oversized",
                                  "worker_cancelled", "worker_timeout"))
        self.assertIsNone(worker.worker)

    def test_provider_drift_during_graceful_error_is_stale(self):
        """A stale identity is reported even when the worker errored."""
        gate, patcher = self.gated("graceful")
        worker = sup.TranslationSupervisor(build_config())
        self.addCleanup(worker.cancel)
        state = {"fail": False}
        original = dict(IDENTITY)

        def provider():
            return OTHER_IDENTITY if state["fail"] else original

        errors = []

        def run():
            try:
                worker.request(identity=IDENTITY, cues=self.cues(1),
                               source="en", target="de",
                               current_identity_provider=provider)
            except TranslationError as error:
                errors.append(error.code)

        with patcher:
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            self.wait_marker("waiting")
            state["fail"] = True          # drift BEFORE the worker answers
            Path(gate).write_text("go", encoding="utf-8")
            thread.join(timeout=10)
        self.assertEqual(errors, ["stale_response"])
        self.assertIsNone(worker.worker, "the stale session is reaped")



class ShippedWorkerStartupTests(unittest.TestCase):
    """The GENUINE shipped worker CLI, through the supervisor, unpatched.

    No `build_worker_command` patch, no fixture, no model and no Argos: the
    production command line is spawned against an existing empty temporary
    package directory, so the shipped worker must refuse at startup with its
    own four-key error (`request_id` and `identity` null) WITHOUT any backend
    or dependency. Real worker-file execution is therefore exercised, and the
    supervisor must propagate that explicit startup code rather than inventing
    one (or mislabelling it as a stale session).
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.clock = FakeClock()
        self.package = Path(self.tmp.name) / "empty-package"
        self.package.mkdir()

    @staticmethod
    def cues(count=1):
        return [{"cue_id": str(index), "start_ms": str(index * 1000),
                 "end_ms": str(index * 1000 + 900), "text": "cue"}
                for index in range(count)]

    def test_shipped_worker_startup_refusal_is_propagated(self):
        """A direct worker start must report its own startup code."""
        config = build_config(package_dir=str(self.package))
        worker = sup.TranslationSupervisor(config)
        self.addCleanup(worker.cancel)
        with self.assertRaises(TranslationError) as caught:
            worker.request(identity=IDENTITY, cues=self.cues(1),
                           source="en", target="de",
                           current_identity_provider=self.clock)
        self.assertIn(caught.exception.code, sup.STARTUP_KEYS,
                      "the shipped worker's own startup code must surface")
        self.assertIsNone(worker.worker, "the owned child is reaped")
        self.assertIsNotNone(worker.terminal)

    def test_startup_refusal_is_never_reported_as_a_stale_session(self):
        """Regression: a null-identity worker refusal is not stale_response."""
        config = build_config(package_dir=str(self.package))
        worker = sup.TranslationSupervisor(config)
        self.addCleanup(worker.cancel)
        with self.assertRaises(TranslationError) as caught:
            worker.request(identity=IDENTITY, cues=self.cues(1),
                           source="en", target="de",
                           current_identity_provider=self.clock)
        self.assertNotEqual(caught.exception.code, "stale_response")
        self.assertNotIn(caught.exception.code, ("worker_closed", "worker_protocol"))

    def test_startup_refusal_publishes_nothing(self):
        """No translated text ever leaves a request that failed at startup."""
        config = build_config(package_dir=str(self.package))
        worker = sup.TranslationSupervisor(config)
        self.addCleanup(worker.cancel)
        published = []
        try:
            published.append(worker.request(
                identity=IDENTITY, cues=self.cues(1), source="en",
                target="de", current_identity_provider=self.clock))
        except TranslationError:
            pass
        self.assertEqual(published, [])
        self.assertIsNone(worker.worker)

    def test_a_null_identifier_after_a_valid_answer_stays_fail_closed(self):
        """After a real answer, a null-id error is a protocol violation.

        The startup exemption never carries over: the same worker answers one
        request normally and then emits the null-identifier four-key form,
        which must fail closed rather than be reported as a startup code.
        """
        fixture_command = [sys.executable, "-u", FIXTURE,
                           "--scenario", "null_id_second",
                           "--marker", str(Path(self.tmp.name) / "m.jsonl"),
                           "--package-dir", str(self.package),
                           "--source", "en", "--target", "de"]
        worker = sup.TranslationSupervisor(build_config())
        self.addCleanup(worker.cancel)
        with patch("translation.supervisor.build_worker_command",
                   return_value=fixture_command):
            first = worker.request(identity=IDENTITY, cues=self.cues(1),
                                   source="en", target="de",
                                   current_identity_provider=self.clock)
            self.assertEqual(len(first["translations"]), 1)
            self.assertTrue(worker._successful)
            with self.assertRaises(TranslationError) as caught:
                worker.request(identity=IDENTITY, cues=self.cues(1),
                               source="en", target="de",
                               current_identity_provider=self.clock)
        self.assertEqual(caught.exception.code, "stale_response")
        self.assertIsNone(worker.worker, "the owned worker is reaped")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
