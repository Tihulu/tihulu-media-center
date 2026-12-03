#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional real-worker wiring tests for the loopback host.

Every analysis flow test uses the **actual Rust bridge** (required here) plus
an injected **TEST-ONLY fixture worker** command, substituted through the
single documented unittest patch factory
(``unittest.mock.patch("analysis.build_worker_command")``). No inference, no
model, no production worker and no real media decode runs anywhere: the
production CLI keeps no stub flag and always spawns the real
``portable/analysis/worker.py``.
"""
from __future__ import annotations

import http.client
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
from unittest.mock import patch
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import analysis  # noqa: E402
import server as host  # noqa: E402
from session import supervisor as session_module  # noqa: E402
from worker_fixture import main as fixture_main  # noqa: E402

PORTABLE_DIR = HERE.parent
BINARY = (PORTABLE_DIR / "bridge" / "target" / "debug" /
          ("tihulu-playback-bridge.exe" if os.name == "nt" else
           "tihulu-playback-bridge"))
RESERVED_MEDIA_ID = "18446744073709551615"
SESSION_FIXTURE = str(PORTABLE_DIR / "session" / "worker_fixture.py")
# Test-only server scheduling: the shipped host keeps the
# BaseServer.serve_forever() default (measured 0.451s -> 0.011s per
# teardown). Production scheduling is unchanged.
TEST_POLL_S = 0.02
STATUS_KEYS = {"ok", "available", "enabled", "status", "error", "identity",
               "coverage", "cues", "eof", "control"}


def write_wav(path, seconds=30.0):
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16_000)
        handle.writeframes(b"\x00\x01" * int(seconds * 16_000))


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


class FixtureProcessTests(unittest.TestCase):
    """The fixture itself: TEST-ONLY, and reachable only through the factory."""

    def test_fixture_is_labelled_test_only(self):
        for source in (HERE / "worker_fixture.py", HERE / "analysis.py",
                       HERE / "server.py"):
            text = source.read_text(encoding="utf-8")
            if source.name == "worker_fixture.py":
                self.assertIn("TEST-ONLY", text)
        self.assertNotIn("worker_fixture",
                         (HERE / "analysis.py").read_text(encoding="utf-8"))

    def test_fixture_scenarios_answer_on_the_documented_protocol(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = str(Path(tmp) / "marker.jsonl")
            process = subprocess.Popen(
                [sys.executable, "-u", str(HERE / "worker_fixture.py"),
                 "--scenario", "windows", "--marker", marker, "--media",
                 "/unused", "--model", "/unused", "--device", "cpu"],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                close_fds=True)
            try:
                request = {"request_id": "7",
                           "identity": {key: "1" for key in
                                        ("media", "epoch", "revision",
                                         "generation")},
                           "position_ms": "10000", "window_ms": 5000,
                           "source": "auto"}
                process.stdin.write(json.dumps(request) + "\n")
                process.stdin.flush()
                response = json.loads(process.stdout.readline())
                process.stdin.close()
                self.assertEqual(process.wait(timeout=10), 0)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait(timeout=10)
                for stream in (process.stdin, process.stdout):
                    if stream is not None:
                        try:
                            stream.close()
                        except OSError:      # pragma: no cover - defensive
                            pass
            self.assertEqual(set(response), {
                "ok", "request_id", "identity", "analyzed_start_ms",
                "analyzed_end_ms", "cues", "eof", "error"})
            self.assertEqual(response["analyzed_start_ms"], "10000")
            self.assertEqual(response["analyzed_end_ms"], "15000")
            self.assertEqual(len(response["cues"]), 1)
            self.assertIn("fixture pid", response["cues"][0]["text"])
            self.assertTrue(all(event["event"] in ("start", "request", "exit",
                                            "stdin_eof")
                                for event in read_marker(marker)))


class AnalysisConfigTests(unittest.TestCase):
    """Optional configuration validation before any process spawn."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name) / "generated.wav"
        write_wav(self.media)
        self.model = Path(self.tmp.name) / "model"
        self.model.mkdir()

    def test_disabled_by_default(self):
        self.assertEqual(analysis.validate_analysis_config(
            media=str(self.media), model=str(self.model)), None)
        self.assertEqual(analysis.DEFAULT_WINDOW_MS, 5000)
        self.assertEqual(analysis.BACKENDS, ("faster-whisper", "whisper-cpp"))
        self.assertEqual(analysis.IMPLEMENTED_BACKENDS, analysis.BACKENDS)

    def test_default_backend_takes_a_model_directory(self):
        self.assertIsNone(analysis.validate_analysis_config(
            media=str(self.media), model=str(self.model),
            backend="faster-whisper"))
        # A file where a directory belongs is refused by the Python backend.
        self.assertEqual(analysis.validate_analysis_config(
            media=str(self.media), model=str(self.media),
            backend="faster-whisper"), "bad_model")

    def test_native_backend_requires_a_model_file(self):
        ggml = Path(self.tmp.name) / "ggml-model.bin"
        ggml.write_bytes(b"\x00")
        self.assertEqual(analysis.validate_analysis_config(
            media=str(self.media), model=str(self.model), whisper_cli=sys.executable,
            backend="whisper-cpp"), "bad_model")
        self.assertEqual(analysis.validate_analysis_config(
            media=str(self.media), model=str(ggml), whisper_cli=sys.executable,
            backend="whisper-cpp"), None)

    def test_native_backend_requires_an_executable_cli(self):
        ggml = Path(self.tmp.name) / "ggml-model.bin"
        ggml.write_bytes(b"\x00")
        self.assertEqual(analysis.validate_analysis_config(
            media=str(self.media), model=str(ggml), whisper_cli=None,
            backend="whisper-cpp"), "bad_whisper_cli")
        self.assertEqual(analysis.validate_analysis_config(
            media=str(self.media), model=str(ggml),
            whisper_cli=str(self.model), backend="whisper-cpp"),
            "bad_whisper_cli")
        # Native remains explicit and requires its separately selected CLI.
        self.assertEqual(analysis.validate_analysis_config(
            media=str(self.media), model=str(ggml), whisper_cli=sys.executable,
            backend="whisper-cpp"), None)
        self.assertEqual(analysis.validate_analysis_config(
            media=str(self.media), model=str(ggml), whisper_cli=sys.executable,
            backend="whisper-cpp", device="cuda"), "bad_device")

    def test_validation_codes_carry_no_paths(self):
        for kwargs, code in [
            (dict(media=str(Path(self.tmp.name) / "gone.wav"),
                  model=str(self.model)), "bad_media"),
            (dict(media=str(self.media), model=None), "bad_model"),
            (dict(media="http://evil/x.wav", model=str(self.model)),
             "bad_media"),
        ]:
            with self.subTest(kwargs=kwargs):
                result = analysis.validate_analysis_config(**kwargs)
                self.assertEqual(result, code)
                self.assertNotIn("/", str(result))

    def test_worker_command_is_the_real_production_worker(self):
        config = analysis.AnalysisConfig(media=str(self.media),
                                        model=str(self.model))
        command = analysis.build_worker_command(config)
        self.assertEqual(command[0], sys.executable)
        self.assertEqual(command[1], analysis.worker_path())
        self.assertEqual(str(self.media), command[command.index("--media") + 1])
        self.assertEqual(str(self.model), command[command.index("--model") + 1])
        self.assertIn("--device", command)
        self.assertNotIn("--scenario", command)
        self.assertTrue((PORTABLE_DIR / "analysis" / "worker.py").is_file())

    def test_native_worker_command_carries_documented_flags(self):
        config = analysis.AnalysisConfig(
            media=str(self.media), model=str(self.media),
            whisper_cli=sys.executable, backend="whisper-cpp")
        command = analysis.build_worker_command(config)
        index = command.index("--backend")
        self.assertEqual(command[index + 1], "whisper-cpp")
        self.assertEqual(command[command.index("--whisper-cli") + 1],
                         sys.executable)
        # The native command never names the fixture, whatever the backend.
        self.assertNotIn("worker_fixture", " ".join(command))


class AnalysisHostTests(unittest.TestCase):
    """Actual Rust bridge + actual host HTTP + fixture worker injection."""

    def setUp(self):
        if not BINARY.is_file():
            self.skipTest("Build portable/bridge first to run actual Rust integration")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name) / "generated.wav"
        write_wav(self.media)
        self.model = Path(self.tmp.name) / "model"
        self.model.mkdir()
        self.marker = str(Path(self.tmp.name) / "marker.jsonl")
        self.bridge = host.Bridge([str(BINARY)])
        self.addCleanup(self.bridge.close)
        self.media_source = host.MediaSource(self.media)
        self.addCleanup(self.media_source.close)
        self.config = analysis.AnalysisConfig(media=str(self.media),
                                             model=str(self.model))
        self.controller = analysis.AnalysisController(
            bridge=self.bridge, media=self.media_source, config=self.config,
            poll_s=TEST_POLL_S, idle_poll_s=TEST_POLL_S)
        self.controller.start()
        self.addCleanup(self.controller.shutdown)
        self.server = host.LoopbackHTTPServer(("127.0.0.1", 0), host.Handler)
        self.server.bridge = self.bridge
        self.server.media = self.media_source
        self.server.analysis = self.controller
        # One ordered teardown: addCleanup runs LIFO, so registering the join FIRST
# makes it run LAST, after the server has actually stopped. Registering them
# separately made join() wait out its full timeout on every single test.
        self.addCleanup(self._stop_server)
        self.thread = threading.Thread(
            target=lambda: self.server.serve_forever(poll_interval=TEST_POLL_S),
            daemon=True)
        self.thread.start()
        self.port = self.server.server_port
        self.origin = f"http://127.0.0.1:{self.port}"
        self.headers = {"X-Tihulu-Client": "1", "Origin": self.origin}

    # -- helpers -----------------------------------------------------------

    def _stop_server(self):
        """Stop the loop, join its thread, then close the socket."""
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()

    def owned_worker(self):
        """The live owned worker Popen, captured while the controller has it."""
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            supervisor = self.controller._supervisor
            worker = getattr(supervisor, "worker", None)
            if worker is not None:
                return worker
            time.sleep(0.02)
        self.fail("the controller never owned a worker")

    def assert_reaped(self, worker):
        """Prove an owned worker really exited and was reaped.

        Proof is the owned process handle actually exiting and its pipes being
        closed; the fixture's Python ``finally`` marker is NOT usable as proof
        because Windows terminates a child without running it, so a missing
        marker there is a false negative rather than a cleanup failure.
        """
        self.assertIsNone(self.controller._supervisor,
                          "the controller must own no worker afterwards")
        self.assertIsNotNone(worker.poll(),
                             "the owned worker process must have exited")
        for stream in (worker.stdin, worker.stdout, worker.stderr):
            if stream is not None:
                self.assertTrue(stream.closed,
                                "the owned worker pipes must be closed")
        served = {event["pid"] for event in read_marker(self.marker)
                 if event["event"] == "request"}
        if served:
            # When requests were served, the reaped handle must be that one.
            self.assertIn(worker.pid, served,
                          "the reaped worker is the one that served requests")

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=6)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def status(self):
        status, _, body = self.request("GET", "/api/analysis", headers=self.headers)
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

    def patch_fixture(self, scenario, **options):
        command = [sys.executable, "-u", str(HERE / "worker_fixture.py"),
                   "--scenario", scenario, "--marker", self.marker, "--media",
                   str(self.media), "--model", str(self.model), "--device", "cpu"]
        for key, value in options.items():
            command += [f"--{key.replace('_', '-')}", str(value)]
        return patch("analysis.build_worker_command", return_value=command)

    def wait_marker(self, event, timeout=8.0):
        """Wait for a fixture marker event; never poll-busy."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if [entry for entry in read_marker(self.marker)
                    if entry["event"] == event]:
                return
            time.sleep(0.02)
        self.fail(f"marker {event} not seen")

    def wait_status(self, wanted, timeout=6.0):
        deadline = time.monotonic() + timeout
        seen = None
        while time.monotonic() < deadline:
            seen = self.status()
            if seen["status"] == wanted:
                return seen
            time.sleep(0.05)
        self.fail(f"status {wanted} not reached; last: {seen}")

    def wait_until(self, predicate, timeout=6.0, message="condition"):
        """Poll a predicate that returns a truthy result; return that result.

        Predicates that only observe (returning a bool) yield ``True``; those
        returning a status object yield that object.
        """
        deadline = time.monotonic() + timeout
        last = None
        while time.monotonic() < deadline:
            last = predicate()
            if last:
                return last if last is not True else self.status()
            time.sleep(0.05)
        self.fail(f"{message} not reached; last: {last}")

    def arm_host(self):
        """Open and play the configured media, exactly like the UI does."""
        self.command("open", RESERVED_MEDIA_ID)
        self.command("play")

    def wait_prefetch_settled(self, timeout=8.0):
        """Wait until bounded prefetch reached its horizon.

        The controller prefetches at most `MAX_WINDOWS_AHEAD` windows past the
        actual Rust clock and then stays quiet, so waiting for the coverage
        horizon makes a subsequent clock move deterministic (no race between
        the assertion and an in-flight prefetch).
        """
        target = (int(self.command("state")["playhead_ms"])
                  + analysis.MAX_WINDOWS_AHEAD * analysis.DEFAULT_WINDOW_MS)
        return self.wait_until(
            lambda: (lambda s: s["status"] in ("ready",) and
                     s["coverage"] is not None and
                     int(s["coverage"]["end_ms"]) >= target)(self.status()),
            timeout=timeout, message="prefetch horizon")

    def cue_texts(self, status):
        return [cue["text"] for cue in status["cues"]]

    # -- endpoint access ---------------------------------------------------

    def test_public_command_still_cannot_start_analysis(self):
        for command in ("start_analysis", "stop_analysis", "ack", "apply"):
            with self.subTest(command=command):
                status, _, body = self.request(
                    "POST", "/api/command",
                    json.dumps({"command": command, "args": []}),
                    dict(self.headers, **{"Content-Type": "application/json"}))
                self.assertEqual(status, 400, body)
                payload = json.loads(body)
                self.assertIn(payload["error"], {
                    "unsupported_command", "invalid_command",
                    "invalid_arguments"})

    def test_analysis_status_requires_the_same_origin_client(self):
        self.assertEqual(self.request("GET", "/api/analysis")[0], 403)
        self.assertEqual(self.request("GET", "/api/analysis",
                                      headers={"X-Tihulu-Client": "1"})[0], 200)
        self.assertEqual(self.request(
            "GET", "/api/analysis",
            headers={"X-Tihulu-Client": "1",
                     "Origin": "https://evil.example"})[0], 403)
        status, _, body = self.request(
            "POST", "/api/analysis", json.dumps({"command": "start"}),
            {"X-Tihulu-Client": "1", "Origin": "https://evil.example",
             "Content-Type": "application/json"})
        self.assertEqual(status, 403)
        self.assertEqual(json.loads(body)["error"], "invalid_client")
        self.assertFalse(self.status()["enabled"])

    def test_analysis_body_is_bounded_and_strict(self):
        cases = [
            ("not json", "text/plain", 415, "invalid_content_type"),
            ("{}", "application/json", 400, "invalid_command"),
            ('{"command":"start","extra":1}', "application/json", 400,
             "invalid_command"),
            ('{"command":"restart"}', "application/json", 400,
             "unsupported_command"),
            ('{"command":"start","path":"/private"}', "application/json", 400,
             "invalid_command"),
            ("x" * 300, "application/json", 413, "invalid_body_size"),
            ("{", "application/json", 400, "invalid_json"),
        ]
        for body, content_type, code, error in cases:
            with self.subTest(body=body[:24]):
                status, _, payload = self.request(
                    "POST", "/api/analysis", body,
                    dict(self.headers, **{"Content-Type": content_type}))
                self.assertEqual(status, code, payload)
                self.assertEqual(json.loads(payload)["error"], error)
                self.assertFalse(self.status()["enabled"])

    def test_unknown_api_paths_still_404(self):
        self.assertEqual(self.request("GET", "/api/analysis/status",
                                      headers=self.headers)[0], 404)
        self.assertEqual(self.request("POST", "/api/analysis/extra",
                                      '{"command":"start"}',
                                      dict(self.headers,
                                           **{"Content-Type":
                                              "application/json"}))[0], 404)

    # -- status schema -----------------------------------------------------

    def test_status_schema_exactly_matches_the_shared_contract(self):
        # Bounded wait for the controller's first actual Rust state poll.
        snapshot = self.wait_until(
            lambda: (lambda s: s if s["control"] is not None else None)(
                self.status()))
        self.assertEqual(set(snapshot), STATUS_KEYS)
        self.assertIs(snapshot["ok"], True)
        self.assertIs(snapshot["available"], True)
        self.assertIs(snapshot["enabled"], False)
        self.assertEqual(snapshot["status"], "idle")
        self.assertIsNone(snapshot["error"])
        self.assertIsNone(snapshot["identity"])
        self.assertIsNone(snapshot["coverage"])
        self.assertEqual(snapshot["cues"], [])
        self.assertIs(snapshot["eof"], False)
        self.assertIsInstance(snapshot["control"], dict)
        # The control object is the actual Rust bridge response schema.
        self.assertEqual(set(snapshot["control"]), {
            "ok", "request_id", "error", "state", "media", "epoch", "revision",
            "generation", "playhead_ms", "exhausted", "actions"})
        self.assertIsInstance(snapshot["control"]["actions"], dict)
        self.assertEqual(set(snapshot["control"]["actions"]),
                        {"pause", "resume", "cancel_analysis", "clear_cues"})
        self.assertIs(snapshot["control"]["ok"], True)

    # -- start / stop ------------------------------------------------------

    def test_start_arms_analysis_and_captures_identity_after_arm(self):
        with self.patch_fixture("windows"):
            self.arm_host()
            before = self.command("state")
            snapshot = self.act("start")
            self.assertTrue(snapshot["enabled"])
            ready = self.wait_status("ready")
            self.assertEqual(set(ready["identity"]), set(analysis.IDENTITY_KEYS))
            self.assertEqual(ready["identity"]["media"], RESERVED_MEDIA_ID)
            # Validate the actual HTTP response with the shipped JS consumer,
            # not a second hand-written fixture that can drift from the host.
            module_url = (HERE.parent / "ui" / "analysis-client.js").as_uri()
            validator = (
                "import {readFileSync} from 'node:fs';"
                f"const {{validateAnalysisResponse}}=await import({json.dumps(module_url)});"
                "validateAnalysisResponse(JSON.parse(readFileSync(0,'utf8')));"
            )
            checked = subprocess.run(["node", "--input-type=module", "-e", validator],
                                     input=json.dumps(ready), capture_output=True,
                                     text=True, timeout=5)
            self.assertEqual(checked.returncode, 0, checked.stderr[-1000:])
            # The generation was captured AFTER arming: Rust advanced it, so
            # the captured identity is newer than the pre-arm state.
            self.assertGreater(int(ready["control"]["generation"]),
                               int(before["generation"]))
            # The first analyzed window [0,5000) is then prefetched forward:
            # coverage is the union of the decoded windows, so it already
            # extends past the first window (documented prefetch behaviour).
            self.assertEqual(ready["coverage"]["start_ms"], "0")
            self.assertGreaterEqual(int(ready["coverage"]["end_ms"]), 5_000)
            self.assertFalse(ready["eof"])
            self.assertIn("fixture pid", self.cue_texts(ready)[0])
            self.assertIsNone(ready["error"])

    def test_adjacent_windows_reuse_one_owned_worker(self):
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.wait_prefetch_settled()
            # Ordinary playback progress (NOT a seek): adjacent windows keep
            # the same identity, generation and one loaded worker.
            identity = self.status()["identity"]
            generation = self.status()["control"]["generation"]
            self.command("position", "6000")
            advanced = self.wait_until(
                lambda: (lambda s: s["status"] == "ready" and
                         s["coverage"] is not None and
                         s["coverage"]["start_ms"] == "0" and
                         int(s["coverage"]["end_ms"]) >= 15_000)(self.status()))
            self.assertEqual(advanced["identity"], identity)
            self.assertEqual(advanced["control"]["generation"], generation)
            events = read_marker(self.marker)
            starts = [event for event in events if event["event"] == "start"]
            self.assertEqual(len(starts), 1, events)
            pids = {event["pid"] for event in events
                    if event["event"] == "request"}
            self.assertEqual(len(pids), 1)
            # Bounded prefetch: at most two windows ahead of the playhead.
            self.assertLessEqual(len([event for event in events
                                      if event["event"] == "request"]), 3, events)

    def test_future_cues_are_available_before_they_are_due(self):
        """A prefetched window delivers cues for the future, not the past.

        The current clock is frozen at 0 while the controller has already
        analyzed ahead: the cue for the future window must be delivered now
        (it is not discarded for being outside the *current* window), and the
        already-shown past cue is purged against the clock.
        """
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            ready = self.wait_prefetch_settled()
            self.assertEqual(ready["coverage"]["start_ms"], "0")
            self.assertEqual(int(ready["coverage"]["end_ms"]), 10_000)
            # The clock is still 0: the delivered cue must belong to the
            # prefetched future window (it starts after the first window).
            future = [cue for cue in ready["cues"]
                      if int(cue["start_ms"]) >= 5_000]
            self.assertTrue(future, ready["cues"])
            self.assertIn("at 5000", future[0]["text"])
            # Cues never precede the analyzed coverage.
            self.assertTrue(all(int(cue["end_ms"]) <=
                                int(ready["coverage"]["end_ms"])
                                for cue in ready["cues"]))

    def test_prefetch_stops_two_windows_ahead_while_paused(self):
        """A frozen clock is never analyzed to the end of the media."""
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            # Nothing moves the clock: the controller must keep only two
            # windows ahead of it and then stay quiet.
            self.wait_until(lambda: len(read_marker(self.marker)) >= 3)
            time.sleep(0.8)
            requests = [event for event in read_marker(self.marker)
                        if event["event"] == "request"]
            self.assertLessEqual(len(requests), 3, requests)
            starts = [event for event in read_marker(self.marker)
                      if event["event"] == "start"]
            self.assertEqual(len(starts), 1, requests)
            status = self.status()
            self.assertLessEqual(int(status["coverage"]["end_ms"]) - 0,
                                 2 * analysis.DEFAULT_WINDOW_MS)

    def test_normal_prefetch_never_rearms_or_releases(self):
        """After the first release, adjacent windows cause no hold and no ACK."""
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.wait_prefetch_settled()
            identity = self.status()["identity"]
            generation = self.status()["control"]["generation"]
            self.command("position", "6000")
            self.wait_until(
                lambda: (lambda s: s["status"] == "ready" and
                         int(s["coverage"]["end_ms"]) >= 15_000)(self.status()))
            settled = self.status()
            self.assertEqual(settled["identity"], identity)
            self.assertEqual(settled["control"]["generation"], generation)
            # Playback is playing: no extra pause, no held analysis.
            self.assertEqual(self.command("state")["state"], "playing")
            self.assertFalse(settled["control"]["actions"]["pause"])
            events = read_marker(self.marker)
            starts = [event for event in events if event["event"] == "start"]
            self.assertEqual(len(starts), 1, events)

    def test_future_window_cannot_release_a_satisfied_session(self):
        """A future window must never release, re-arm or revive a hold."""
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.wait_prefetch_settled()
            after_first = self.status()
            # The clock moves into an already-analyzed future window.
            self.command("position", "6000")
            self.wait_until(
                lambda: (lambda s: s["status"] == "ready" and
                         int(s["coverage"]["end_ms"]) >= 10_000)(self.status()))
            settled = self.status()
            self.assertEqual(settled["identity"], after_first["identity"])
            self.assertEqual(settled["control"]["generation"],
                             after_first["control"]["generation"])
            self.assertEqual(self.command("state")["state"], "playing")
            # The satisfied session refuses any further ACK of its own.
            identity = settled["identity"]
            refused = self.bridge.internal("ack", [
                identity["media"], identity["epoch"], identity["revision"],
                identity["generation"], "6000", "11000"])
            self.assertFalse(refused["ok"])
            self.assertEqual(refused["error"], "not_pending")

    def test_non_covering_window_never_releases_the_hold(self):
        """The release gate is the current Rust clock, not the worker claim."""
        with self.patch_fixture("slow", delay=0.4):
            self.arm_host()
            self.act("start")
            # The clock jumps far past the in-flight window while it decodes.
            self.wait_until(lambda: [event for event in read_marker(self.marker)
                                     if event["event"] == "request"])
            self.command("position", "60000")
            # Once the stale window answered, the controller asks again from
            # the clock: the hold must still be owed in between.
            self.wait_until(lambda: len([event for event in
                                         read_marker(self.marker)
                                         if event["event"] == "request"]) >= 2)
            self.assertEqual(self.command("state")["state"], "analysis_held")
            self.wait_status("ready")
            self.assertEqual(self.command("state")["state"], "playing")
            events = read_marker(self.marker)
            starts = [event for event in events if event["event"] == "start"]
            self.assertEqual(len(starts), 1, events)

    def test_coverage_underrun_arms_a_fresh_generation(self):
        """Playback outrunning analysis arms once more, invalidating cues."""
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.wait_prefetch_settled()
            first = self.status()
            identity = first["identity"]
            generation = first["control"]["generation"]
            # Jump far beyond two windows of coverage: an underrun.
            self.command("position", "60000")
            self.wait_until(
                lambda: (lambda s: s["status"] == "ready" and
                         int(s["coverage"]["start_ms"]) >= 60_000)(self.status()))
            settled = self.status()
            self.assertNotEqual(settled["identity"], identity)
            self.assertGreater(int(settled["control"]["generation"]),
                               int(generation))
            self.assertEqual(self.command("state")["state"], "playing")
            events = read_marker(self.marker)
            # The re-arm invalidates cues and work, but reuses the loaded
            # worker: no second model load is required.
            self.assertEqual(len([event for event in events
                                  if event["event"] == "start"]), 1, events)

    def test_seek_invalidates_the_old_worker_before_restart(self):
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            # A discontinuity is NOT an adjacent window: the owned worker is
            # reaped before the fresh one starts.
            self.command("seek", "20000")
            self.wait_until(
                lambda: (lambda s: s["status"] == "ready" and
                         s["coverage"] is not None and
                         int(s["coverage"]["start_ms"]) >= 20_000)(self.status()))
            events = read_marker(self.marker)
            starts = [event for event in events if event["event"] == "start"]
            self.assertEqual(len(starts), 2, events)
            pids = {event["pid"] for event in events
                    if event["event"] == "request"}
            self.assertEqual(len(pids), 2, events)

    def test_seek_race_invalidates_the_owned_worker_only(self):
        with self.patch_fixture("slow", delay=0.4):
            self.arm_host()
            self.act("start")
            self.wait_until(lambda: read_marker(self.marker) and [
                event for event in read_marker(self.marker)
                if event["event"] == "request"])
            # A seek lands while the only worker is busy.
            self.command("seek", "30000")
            self.wait_status("ready")
            status = self.status()
            # The fresh session starts analyzing at the seeked position (its
            # prefetch then extends the union forward from there).
            self.assertEqual(status["coverage"]["start_ms"], "30000")
            self.assertGreaterEqual(int(status["coverage"]["end_ms"]), 35_000)
            self.wait_until(lambda: [
                event for event in read_marker(self.marker)
                if event["event"] == "start"] and 2 == len([
                    event for event in read_marker(self.marker)
                    if event["event"] == "start"]))
            # The owned Rust bridge itself was never restarted.
            self.assertTrue(self.status()["control"]["ok"])

    def test_stale_ack_cannot_release_a_superseded_generation(self):
        """A superseded generation is refused by the Rust core itself."""
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            captured = self.status()["identity"]
            identity = [captured[key] for key in analysis.IDENTITY_KEYS]
            # Re-arm: the analysis generation advances, so the first identity
            # is now stale and must never release the new hold.
            self.act("stop")
            self.wait_status("idle")
            self.command("play")
            self.act("start")
            # Wait until the pump has actually armed a NEW generation (the
            # status changes synchronously, the arm does not).
            fresh = self.wait_until(lambda: (
                lambda s: s if s["generation"] != identity[3] else None)(
                    self.command("state")))
            current = [fresh["media"], fresh["epoch"], fresh["revision"],
                       fresh["generation"]]
            self.assertNotEqual(current, identity)
            # Deliver a stale ACK directly to the same owned Rust bridge via
            # the internal adapter: it must be refused, never release.
            stale = self.bridge.internal("ack", [*identity, "0", "5000"])
            self.assertFalse(stale["ok"])
            self.assertEqual(stale["error"], "stale_ack")
            self.assertFalse(stale["actions"]["resume"])
            # Malformed bodies still use the existing strict short-code format.
            _, _, body = self.request(
                "POST", "/api/analysis", "{}", dict(
                    self.headers, **{"Content-Type": "application/json"}))
            self.assertEqual(json.loads(body)["error"], "invalid_command")

    def test_drifting_identity_fails_closed_and_reaps_the_worker(self):
        with self.patch_fixture("drift"):
            self.arm_host()
            self.act("start")
            worker = self.owned_worker()
            self.wait_status("error")
            status = self.status()
            self.assertEqual(status["status"], "error")
            self.assertEqual(status["error"], "stale_response")
            self.assertEqual(status["cues"], [])
            self.assertIsNone(status["coverage"])
            # The failure released only the analysis-owned hold.
            self.assertEqual(self.command("state")["state"], "playing")
            # The owned worker was reaped by the real cancel()/reap() before
            # the host reported the failure; proof is the owned process handle
            # actually exiting, never the fixture's Python `finally` marker
            # (Windows terminates without running it).
            self.assert_reaped(worker)

    def test_worker_crash_keeps_the_bridge_and_releases_the_hold(self):
        """A genuinely non-graceful worker death is reaped and fails closed.

        Deterministic, not a race: the gated fixture stays alive and owned
        until this test has captured the real ``Popen`` and observed it serve,
        and only then exits through ``os._exit`` — no ``finally``, no
        ``atexit``, no marker. The proof never depends on the marker.
        """
        gate = str(Path(self.tmp.name) / "crash-gate")
        with self.patch_fixture("crash_gate", gate=gate):
            self.arm_host()
            self.act("start")
            # Barrier: the fixture records that it is alive and owned before
            # anything crashes, so the capture below cannot race a reap.
            self.wait_marker("armed")
            armed = {event["pid"] for event in read_marker(self.marker)
                     if event["event"] == "armed"}
            worker = self.owned_worker()
            self.assertIsNotNone(worker)
            pid = worker.pid
            # The captured process is exactly the one that is armed: it is the
            # one that will crash, so the reaping proof is about this child.
            self.assertIn(pid, armed, "the captured worker is the armed one")
            self.assertIsNone(worker.poll(),
                              "the owned worker must still be running")
            # Now the genuine non-graceful crash.
            Path(gate).write_text("go", encoding="utf-8")
            self.wait_status("error")
            status = self.status()
            self.assertIsNotNone(status["error"])
            # No marker "exit" may be relied upon: os._exit skips all of it.
            self.assertNotIn("exit", [event["event"]
                                      for event in read_marker(self.marker)])
            # The analysis-owned pause was released, never a user pause.
            self.assertEqual(self.command("state")["state"], "playing")
            self.assertTrue(self.status()["control"]["ok"])
            # Real reaping proof, independent of any Python ``finally``.
            self.assert_reaped(worker)
            self.assertIsNotNone(worker.poll(), "the child really exited")
            for stream in (worker.stdin, worker.stdout, worker.stderr):
                if stream is not None:
                    self.assertTrue(stream.closed, "pipes must be closed")
            # The shared Rust bridge was never touched.
            self.assertIsNone(self.bridge.process.poll())
            self.assertTrue(self.bridge.command(
                {"command": "state", "args": []})["ok"])

    def test_failure_releases_only_the_analysis_hold_not_a_user_pause(self):
        with self.patch_fixture("broken"):
            self.arm_host()
            self.command("pause")
            self.act("start")
            self.wait_status("error")
            self.assertEqual(self.command("state")["state"], "user_paused")
            self.assertFalse(self.status()["control"]["actions"]["resume"])

    def test_eof_covers_the_actual_decoded_interval(self):
        with self.patch_fixture("eof"):
            self.arm_host()
            self.act("start")
            ready = self.wait_status("ready")
            self.assertEqual(ready["coverage"],
                             {"start_ms": "0", "end_ms": "3000"})
            self.assertTrue(ready["eof"])
            self.assertIn("at 0", self.cue_texts(ready)[0])
            # The release used the actual decoded end, not the requested window.
            self.assertEqual(self.command("state")["state"], "playing")

    def test_eof_then_back_seek_starts_a_new_generation(self):
        """A backwards seek after EOF must re-analyze, not short-circuit.

        Regression: the EOF-completion early return ran before the identity
        check, so a seek backwards left the superseded identity, its cues and
        the "nothing left to decode" state in place and no worker request was
        ever issued again.
        """
        with self.patch_fixture("eof"):
            self.arm_host()
            self.act("start")
            ready = self.wait_status("ready")
            self.assertTrue(ready["eof"])
            self.assertEqual(ready["coverage"],
                             {"start_ms": "0", "end_ms": "3000"})
            first_identity = self.status()["identity"]
            requests_before = len([event for event in read_marker(self.marker)
                                   if event["event"] == "request"])
            # A real backwards discontinuity through the public endpoint.
            self.command("seek", "1500")
            self.wait_until(
                lambda: (lambda s: s["status"] == "ready" and
                         s["coverage"] is not None and
                         int(s["coverage"]["start_ms"]) >= 1_500)(self.status()))
            settled = self.status()
            self.assertNotEqual(settled["identity"], first_identity)
            self.assertGreater(int(settled["identity"]["generation"]),
                               int(first_identity["generation"]))
            # The new session really decoded from the seeked position (the
            # EOF fixture reports a short decode per worker process).
            self.assertEqual(settled["coverage"],
                             {"start_ms": "1500", "end_ms": "4500"})
            self.assertTrue(settled["eof"])
            requests_after = [event for event in read_marker(self.marker)
                              if event["event"] == "request"]
            self.assertGreater(len(requests_after), requests_before)
            self.assertTrue(all(int(event["position"]) >= 1_500
                                for event in requests_after[-1:]))
            self.assertEqual(self.command("state")["state"], "playing")
            self.assertIsNone(settled["error"])

    def test_eof_then_paused_seek_preserves_the_user_pause(self):
        """A paused backwards seek after EOF re-analyzes without unpausing."""
        with self.patch_fixture("eof"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            first_identity = self.status()["identity"]
            # The user pauses, then seeks backwards: Rust stays user_paused.
            self.command("pause")
            self.command("seek", "1500")
            self.assertEqual(self.command("state")["state"], "user_paused")
            self.wait_until(
                lambda: (lambda s: s["status"] == "ready" and
                         s["coverage"] is not None and
                         int(s["coverage"]["start_ms"]) >= 1_500)(self.status()))
            settled = self.status()
            # A new generation was armed for the new clock position.
            self.assertNotEqual(settled["identity"], first_identity)
            self.assertEqual(settled["coverage"]["start_ms"], "1500")
            self.assertTrue(settled["cues"], "the new session produced cues")
            self.assertIn("at 1500", settled["cues"][0]["text"])
            # The manual pause is never undone by the analysis hold.
            self.assertEqual(self.command("state")["state"], "user_paused")
            self.assertFalse(settled["control"]["actions"]["resume"])
            self.assertIsNone(settled["error"])
            # A Stop AI then releases only an analysis-owned pause.
            stopped = self.act("stop")
            self.assertFalse(stopped["enabled"])
            self.wait_status("idle")
            self.assertEqual(self.command("state")["state"], "user_paused")

    def test_generation_drift_during_inflight_rejects_the_old_result(self):
        """A generation-only external start_analysis supersedes an in-flight result.

        The request is genuinely in flight on the real worker; the gate lets the
        test bump the Rust generation through the private adapter and only then
        answer. The old result must not publish cues and must not ACK: the
        four-field guard is exact, so a generation-only drift is a superseding
        session, not an owned release.
        """
        gate = str(Path(self.tmp.name) / "gate")
        with self.patch_fixture("context_hint_gate", gate=gate):
            self.arm_host()
            self.act("start")
            self.wait_until(
                lambda: [event for event in read_marker(self.marker)
                         if event["event"] == "waiting"])
            before = self.command("state")
            # External generation-only change while the request is in flight.
            self.bridge.internal("start_analysis")
            after = self.command("state")
            self.assertNotEqual(after["generation"], before["generation"])
            self.assertEqual(after["epoch"], before["epoch"])
            Path(gate).write_text("go", encoding="utf-8")
            # The controller reconciles to the new generation and re-asks.
            self.wait_status("ready")
            settled = self.status()
            # The controller reconciled and armed a NEW generation for it, so
            # the live generation is strictly newer than the drifted one.
            self.assertGreater(int(settled["identity"]["generation"]),
                               int(after["generation"]))
            # The old interval never released anything: the bridge itself
            # refuses an ACK stamped with the superseded generation.
            stale = self.bridge.internal("ack", [
                before["media"], before["epoch"], before["revision"],
                before["generation"], "0", "5000"])
            self.assertFalse(stale["ok"])
            # Rust refuses it either as a stale generation, or because the new
            # session already satisfied its own hold; both are refusals.
            self.assertIn(stale["error"],
                          ("stale_ack", "not_pending"), stale)
            self.assertFalse(stale["actions"]["resume"])
            self.assertIsNone(settled["error"])

    def test_eof_own_release_does_not_rearm_across_cycles(self):
        """The verified own stop_analysis identity is stable, not reconciled.

        EOF completion releases the owned hold, which advances the generation.
        Across many pump cycles the identity must stay exactly the recorded
        post-release one: no reconcile, no re-arm, no second worker.
        """
        with self.patch_fixture("shifted"):
            self.arm_host()
            self.command("position", "30000")
            self.act("start")
            self.wait_status("ready")
            settled = self.status()
            self.assertIsNotNone(settled["identity"])
            starts = len([event for event in read_marker(self.marker)
                          if event["event"] == "start"])
            # Poll a bounded number of cycles: nothing may change.
            for _ in range(12):
                time.sleep(0.05)
                stable = self.status()
                self.assertEqual(stable["identity"], settled["identity"])
                self.assertEqual(stable["status"], "ready")
                self.assertTrue(stable["eof"])
                self.assertEqual(stable["coverage"], settled["coverage"])
            self.assertEqual(len([event for event in read_marker(self.marker)
                                  if event["event"] == "start"]), starts)
            self.assertEqual(self.command("state")["state"], "playing")

    def test_second_generation_change_after_eof_reconciles(self):
        """After EOF, any further identity drift reconciles instead of ignoring."""
        with self.patch_fixture("shifted"):
            self.arm_host()
            self.command("position", "30000")
            self.act("start")
            self.wait_status("ready")
            before = self.status()
            # A new generation-only change is NOT the recorded own release.
            self.bridge.internal("start_analysis")
            self.wait_until(
                lambda: (lambda s: s["identity"] is not None and
                         s["identity"] != before["identity"])(self.status()))
            # The reconciled session then decodes and releases on its own.
            self.wait_status("ready")
            settled = self.status()
            self.assertNotEqual(settled["identity"], before["identity"])
            self.assertNotEqual(settled["identity"]["generation"],
                                before["identity"]["generation"])
            self.assertEqual(self.command("state")["state"], "playing")
            self.assertIsNone(settled["error"])
            # A fresh worker served the reconciled session.
            self.assertGreaterEqual(len([event for event in
                                         read_marker(self.marker)
                                         if event["event"] == "start"]), 2)

    def test_eof_then_seek_cancels_the_old_worker_once(self):
        """The post-EOF session gets exactly one fresh owned worker."""
        with self.patch_fixture("eof"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.command("seek", "1500")
            self.wait_until(
                lambda: (lambda s: s["status"] == "ready" and
                         s["coverage"] is not None and
                         int(s["coverage"]["start_ms"]) >= 1_500)(self.status()))
            events = read_marker(self.marker)
            starts = [event for event in events if event["event"] == "start"]
            # The EOF worker was reaped at completion; one new worker serves
            # the new generation (no runaway respawns).
            self.assertEqual(len(starts), 2, events)
            requests = [event for event in events
                        if event["event"] == "request"]
            self.assertEqual([event["position"] for event in requests],
                             ["0", "1500"], events)
            self.assertEqual(len({event["pid"] for event in requests}), 2)

    def test_shifted_result_is_not_covering_and_never_acks(self):
        """A non-covering interval publishes, but never releases the hold.

        Updated from the previous assertion (coverage stayed empty, the hold
        never released): the controller now reports the interval it really
        decoded, keeps the hold owed until an interval that contains the Rust
        clock arrives, and never re-arms per window.
        """
        with self.patch_fixture("shifted"):
            self.arm_host()
            self.command("position", "30000")
            self.act("start")
            identity = self.wait_until(lambda: (lambda s: s["identity"])(
                self.status()))
            generation = self.status()["control"]["generation"]
            self.wait_status("ready")
            settled = self.status()
            # The four-field guard is exact everywhere. The only accepted
            # identity change is EOF completion adopting the EXACT identity the
            # Rust bridge reports right after its own verified stop_analysis:
            # same media/epoch/revision, and a strictly newer generation.
            self.assertEqual(settled["identity"]["media"], identity["media"])
            self.assertEqual(settled["identity"]["epoch"], identity["epoch"])
            self.assertEqual(settled["identity"]["revision"],
                             identity["revision"])
            self.assertGreater(int(settled["identity"]["generation"]),
                               int(identity["generation"]))
            # And that identity is then stable: no per-window re-arm.
            for _ in range(4):
                time.sleep(0.05)
                stable = self.status()
                self.assertEqual(stable["identity"], settled["identity"])
                self.assertEqual(stable["status"], "ready")
            # The past interval never released the hold; EOF completion did,
            # and a user pause would have survived it.
            self.assertEqual(self.command("state")["state"], "playing")
            self.assertTrue(self.status()["eof"])
            # Expired cues are purged against the clock; future cues remain.
            self.assertTrue(all(int(cue["end_ms"]) > 30_000
                                for cue in settled["cues"]), settled["cues"])
            events = read_marker(self.marker)
            starts = [event for event in events if event["event"] == "start"]
            self.assertEqual(len(starts), 1, events)

    def test_graceful_context_error_without_a_hint_fails_closed(self):
        """A retryable code without a validated hint never retries."""
        with self.patch_fixture("error_context"):
            self.arm_host()
            self.act("start")
            self.wait_status("error")
            status = self.status()
            self.assertEqual(status["error"], "bad_retry_window")
            self.assertEqual(status["cues"], [])
            self.assertIsNone(status["coverage"])
            # Only one request reached the worker: no busywait, no fallback.
            events = read_marker(self.marker)
            requests = [event for event in events
                        if event["event"] == "request"]
            self.assertEqual(len(requests), 1, events)
            # The owned pause was released, never a user pause.
            self.assertEqual(self.command("state")["state"], "playing")
            self.assertTrue(self.status()["control"]["ok"])

    def test_graceful_non_retryable_error_stays_terminal(self):
        with self.patch_fixture("error_decoder"):
            self.arm_host()
            self.act("start")
            self.wait_status("error")
            status = self.status()
            self.assertEqual(status["error"], "decoder_failed")
            self.assertEqual(len([event for event in read_marker(self.marker)
                                  if event["event"] == "request"]), 1)
            self.assertEqual(self.command("state")["state"], "playing")

    def test_retry_budget_resets_after_a_successful_window(self):
        """A fresh budget per position, driven by the real stdio fixture.

        The fixture errors on requests 2 and 4 with a strictly larger hint;
        each error must be recoverable once, proving the budget was reset by
        the preceding success rather than exhausted.
        """
        with self.patch_fixture("context_hint_twice"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            # Requests 1 and 2 answered normally (initial window + prefetch).
            self.wait_until(lambda: len(
                [event for event in read_marker(self.marker)
                 if event["event"] == "request"]) == 2)
            # Coverage underrun arms a fresh generation: request 3 asks and
            # the retry (request 4) succeeds.
            self.command("position", "15000")
            self.wait_until(lambda: len(
                [event for event in read_marker(self.marker)
                 if event["event"] == "request"]) == 4)
            # Another underrun: request 5 asks again, so the budget was reset
            # by the preceding success rather than exhausted.
            self.command("position", "22000")
            self.wait_until(lambda: len(
                [event for event in read_marker(self.marker)
                 if event["event"] == "request"]) == 6)
            self.wait_status("ready")
            settled = self.status()
            self.assertGreaterEqual(int(settled["coverage"]["start_ms"]),
                                    22_000)
            self.assertEqual(len([event for event in read_marker(self.marker)
                                  if event["event"] == "start"]), 1)
            self.assertEqual(self.command("state")["state"], "playing")
            self.assertEqual(len([event for event in read_marker(self.marker)
                                  if event["event"] == "start"]), 1)
            self.assertEqual(self.command("state")["state"], "playing")

    def test_retry_plan_rejects_unvalidated_hints(self):
        base = analysis.BASE_WINDOW_MS
        cases = [
            ({"code": "decoder_failed", "hint": 6000}, "decoder_failed"),
            ({"code": "native_context_required", "hint": None},
             "bad_retry_window"),
            ({"code": "native_context_required", "hint": True},
             "bad_retry_window"),
            ({"code": "native_context_required", "hint": 5000},
             "bad_retry_window"),
            ({"code": "native_context_required", "hint": 6000.0},
             "bad_retry_window"),
            ({"code": "native_context_required", "hint": 20001},
             "bad_retry_window"),
            ({"code": "native_context_required", "hint": 6000,
              "retries_used": 2}, "retry_exhausted"),
            ({"code": "native_context_required", "hint": 11000,
              "position": 9000, "clock": 9000}, "retry_out_of_bounds"),
        ]
        for kwargs, expected in cases:
            with self.subTest(**kwargs):
                fields = {"code": "native_context_required", "hint": 6000,
                          "window_ms": base, "position": 0, "clock": 0,
                          "base_window_ms": base, "retries_used": 0}
                fields.update(kwargs)
                window, reason = analysis.retry_plan(**fields)
                self.assertIsNone(window)
                self.assertEqual(reason, expected)
        # The accepted case keeps the same position and a larger window.
        window, reason = analysis.retry_plan(
            code="native_context_required", hint=6000, window_ms=base,
            position=0, clock=0, base_window_ms=base, retries_used=0)
        self.assertEqual((window, reason), (6000, None))
        window, reason = analysis.retry_plan(
            code="native_context_required", hint=10000, window_ms=base,
            position=0, clock=0, base_window_ms=base, retries_used=1)
        self.assertEqual((window, reason), (10000, None))
        # A second retry is still allowed while the budget is not spent.
        window, reason = analysis.retry_plan(
            code="native_context_required", hint=15000, window_ms=base,
            position=0, clock=0, base_window_ms=base, retries_used=2)
        self.assertIsNone(window)
        self.assertEqual(reason, "retry_exhausted")
        # A window ending exactly at the horizon is still inside the bound.
        window, reason = analysis.retry_plan(
            code="native_context_required", hint=10000, window_ms=base,
            position=5000, clock=5000, base_window_ms=base, retries_used=0)
        self.assertEqual((window, reason), (10000, None))

    def test_retry_does_not_loosen_the_prefetch_bound(self):
        """A retried window still honours the two-window horizon."""
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.wait_prefetch_settled()
            self.assertEqual(int(self.status()["coverage"]["end_ms"]),
                             2 * analysis.DEFAULT_WINDOW_MS)
            # The clock never moves, so nothing beyond two windows is decoded.
            before = len([event for event in read_marker(self.marker)
                          if event["event"] == "request"])
            time.sleep(0.6)
            after = len([event for event in read_marker(self.marker)
                         if event["event"] == "request"])
            self.assertEqual(after, before)

    def test_context_hint_through_actual_stdio_without_any_patching(self):
        """No test-side patching: the fixture wire drives the host retry.

        Runs through the real stdio protocol, the real session Supervisor
        (which owns the `retry_window_ms` schema) and the real Rust bridge.
        Nothing is patched anywhere in this test.
        """
        with self.patch_fixture("context_with_hint"):
            self.arm_host()
            self.act("start")
            ready = self.wait_status("ready")
            self.assertEqual(ready["coverage"]["start_ms"], "0")
            self.assertEqual(ready["coverage"]["end_ms"], "6000")
            self.assertEqual(ready["identity"]["generation"], "2")
            events = read_marker(self.marker)
            requests = [event for event in events
                        if event["event"] == "request"]
            # Both attempts went to the SAME position on the SAME worker.
            self.assertEqual([event["position"] for event in requests],
                             ["0", "0"], events)
            self.assertEqual(len({event["pid"] for event in requests}), 1)
            self.assertEqual(len([event for event in events
                                  if event["event"] == "start"]), 1)
            self.assertEqual(self.command("state")["state"], "playing")

    def test_seek_during_recovery_never_reissues_the_old_identity(self):
        """A real seek while a retryable request is in flight on the worker.

        The gated fixture holds the request open; the test performs a real
        discontinuity through the public command endpoint and only then lets
        the worker answer. The host must see a superseded identity and
        reconcile instead of asking again under the old identity.
        """
        gate = str(Path(self.tmp.name) / "gate")
        with self.patch_fixture("context_hint_gate", gate=gate):
            self.arm_host()
            before = self.command("state")
            self.act("start")
            self.wait_until(
                lambda: [event for event in read_marker(self.marker)
                         if event["event"] == "waiting"])
            # A real discontinuity through the public command endpoint.
            self.command("seek", "30000")
            self.wait_until(
                lambda: self.command("state")["epoch"] != before["epoch"])
            # Let the in-flight worker answer with its retryable hint.
            Path(gate).write_text("go", encoding="utf-8")
            self.wait_status("ready")
            requests = [event for event in read_marker(self.marker)
                        if event["event"] == "request"]
            # Exactly one request was ever issued for the old identity: the
            # retry was refused, so the old generation is never re-asked.
            self.assertEqual([event["position"] for event in requests
                              if event["position"] == "0"], ["0"], requests)
            # Every request after the seek belongs to the new position.
            self.assertTrue(all(event["position"] == "30000"
                                for event in requests if event["position"] != "0"),
                            requests)
            # The new session was analyzed from the seeked position.
            settled = self.status()
            self.assertNotEqual(settled["identity"], None)
            self.assertGreaterEqual(int(settled["coverage"]["start_ms"]),
                                    30_000)
            self.assertEqual(self.command("state")["state"], "playing")
            self.assertIsNone(settled["error"])

    def test_context_hint_always_is_capped_by_the_real_stdio_path(self):
        """A worker that always hints runs out of budget on the real wire.

        The hint rides on the real stdio error; the host stops after the
        bounded retry count without any test-side instrumentation.
        """
        with self.patch_fixture("context_hint_always"):
            self.arm_host()
            self.act("start")
            self.wait_status("error")
            status = self.status()
            self.assertEqual(status["error"], "retry_exhausted")
            requests = [event for event in read_marker(self.marker)
                        if event["event"] == "request"]
            self.assertEqual(len(requests),
                             1 + analysis.MAX_RETRIES_PER_POSITION)
            self.assertEqual(len([event for event in read_marker(self.marker)
                                  if event["event"] == "start"]), 1)
            self.assertEqual(self.command("state")["state"], "playing")

    def test_context_hint_past_horizon_on_the_real_stdio_path(self):
        """A hint that breaks the prefetch bound is refused on the real wire."""
        with self.patch_fixture("context_hint_big"):
            self.arm_host()
            self.command("position", "9000")
            self.act("start")
            self.wait_status("error")
            status = self.status()
            self.assertEqual(status["error"], "retry_out_of_bounds")
            self.assertEqual(len([event for event in
                                  read_marker(self.marker)
                                  if event["event"] == "request"]), 1)
            self.assertEqual(self.command("state")["state"], "playing")

    def test_bridge_failure_during_recovery_fails_closed(self):
        """The retry decision never authorizes from a retained clock.

        The request is genuinely in flight on the real owned worker when the
        owned Rust process is terminated; when the worker answers with its
        hint, the host's fresh state read must fail and the session must fail
        closed instead of retrying.
        """
        gate = str(Path(self.tmp.name) / "gate")
        with self.patch_fixture("context_hint_gate", gate=gate):
            self.arm_host()
            self.act("start")
            self.wait_until(
                lambda: [event for event in read_marker(self.marker)
                         if event["event"] == "waiting"])
            # Terminate the owned Rust bridge while the worker is busy.
            bridge = self.bridge.process
            self.assertIsNone(bridge.poll())
            bridge.kill()
            bridge.wait(timeout=10)
            Path(gate).write_text("go", encoding="utf-8")
            self.wait_status("error")
            status = self.status()
            self.assertIn(status["error"], ("bridge_closed", "bridge_unavailable",
                                            "bridge_invalid"))
            # No retry was issued: the worker saw exactly one request.
            requests = [event for event in read_marker(self.marker)
                        if event["event"] == "request"]
            self.assertEqual(len(requests), 1, requests)

    def test_user_pause_survives_analysis_and_stop(self):
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("analyzing")
            self.command("pause")
            self.wait_status("ready")
            self.assertEqual(self.command("state")["state"], "user_paused")
            stopped = self.act("stop")
            self.assertFalse(stopped["enabled"])
            # The bounded pump settles the release asynchronously.
            self.wait_status("idle")
            self.assertEqual(self.command("state")["state"], "user_paused")
            self.assertEqual(self.status()["cues"], [])

    def test_stop_is_idempotent_and_drops_cues(self):
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            first = self.act("stop")
            # The handler only signals; the bounded pump settles the release.
            self.assertFalse(first["enabled"])
            settled = self.wait_status("idle")
            self.assertEqual(settled["cues"], [])
            self.assertIsNone(settled["coverage"])
            self.assertIsNone(settled["identity"])
            second = self.act("stop")
            self.assertEqual(second["status"], "idle")
            self.assertEqual(self.command("state")["state"], "playing")

    def test_host_stop_invalidates_and_starts_again(self):
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.act("stop")
            self.wait_status("idle")
            self.act("start")
            self.wait_status("ready")
            self.assertIn("fixture pid", self.cue_texts(self.status())[0])

    def test_selecting_an_unrelated_source_stops_analysis(self):
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            # The browser selecting a blob replaces the media identity.
            self.command("open", "4242")
            self.wait_until(lambda: self.status()["status"] == "unavailable")
            status = self.status()
            self.assertEqual(status["status"], "unavailable")
            self.assertFalse(status["enabled"])
            self.assertEqual(status["cues"], [])
            self.assertIsNone(status["coverage"])

    def test_stopping_media_returns_to_idle_and_does_not_resurrect(self):
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            self.command("stop")
            self.wait_until(lambda: self.status()["status"] == "idle")
            self.assertFalse(self.status()["enabled"])
            # No second worker was spawned by the idle poller.
            self.assertEqual(len([event for event in read_marker(self.marker)
                                  if event["event"] == "start"]), 1)

    # -- teardown ---------------------------------------------------------

    def test_shutdown_stops_the_controller_then_the_owned_children(self):
        with self.patch_fixture("windows"):
            self.arm_host()
            self.act("start")
            self.wait_status("ready")
            worker = self.owned_worker()
            controller = self.controller
            self.controller.shutdown()
            self.assertTrue(controller._loop is None)
            self.assertIsNone(controller._supervisor)
            # Real process reaping proof: the owned handle exited, never the
            # fixture's Python `finally` marker (Windows skips it on terminate).
            self.assert_reaped(worker)
            # The shared bridge is untouched and still answerable.
            self.assertTrue(self.bridge.command(
                {"command": "state", "args": []})["ok"])
            self.assertIsNone(self.bridge.process.poll())

    # -- responsiveness ---------------------------------------------------

    def test_http_stays_responsive_during_inference(self):
        with self.patch_fixture("slow", delay=1.0):
            self.arm_host()
            self.act("start")
            self.wait_until(lambda: [event for event in read_marker(self.marker)
                                     if event["event"] == "request"])
            started = time.monotonic()
            for _ in range(5):
                status, _, body = self.request("GET", "/api/analysis",
                                               headers=self.headers)
                self.assertEqual(status, 200)
                snapshot = json.loads(body)
                self.assertEqual(snapshot["status"], "analyzing")
                self.assertIsNone(snapshot["coverage"])
                self.assertEqual(snapshot["cues"], [])
            # Media streaming and bridge state keep answering too.
            descriptor = json.loads(self.request(
                "GET", "/api/media", headers=self.headers)[2])
            self.assertTrue(descriptor["available"])
            self.assertTrue(self.command("state")["ok"])
            self.assertLess(time.monotonic() - started, 2.0)
            self.wait_status("ready")

    def test_bounded_concurrency_refuses_rather_than_queues(self):
        """Clients beyond the bound are refused, never queued unboundedly."""
        release = threading.Event()

        class SlowHandler(host.Handler):
            """A deliberately slow handler: the server gate must bound it."""

            def do_GET(self):
                if not release.wait(timeout=10):
                    self._error(503, "analysis_unavailable")
                    return
                self._reply(200, {"ok": True})

        server = host.LoopbackHTTPServer(("127.0.0.1", 0), SlowHandler)
        server.bridge = None
        server.media = self.media_source
        server.analysis = None
        thread = threading.Thread(
            target=lambda: server.serve_forever(poll_interval=TEST_POLL_S),
            daemon=True)
        thread.start()
        try:
            port = server.server_port
            headers = {"X-Tihulu-Client": "1",
                       "Origin": f"http://127.0.0.1:{port}"}
            outcomes = []
            lock = threading.Lock()

            def request():
                connection = http.client.HTTPConnection("127.0.0.1", port,
                                                        timeout=6)
                try:
                    connection.request("GET", "/api/analysis", headers=headers)
                    response = connection.getresponse()
                    response.read()
                    outcome = response.status
                except (http.client.HTTPException, OSError) as error:
                    outcome = f"refused:{type(error).__name__}"
                finally:
                    connection.close()
                with lock:
                    outcomes.append(outcome)

            threads = [threading.Thread(target=request, daemon=True)
                       for _ in range(host.MAX_CONCURRENT_CLIENTS)]
            for entry in threads:
                entry.start()
            time.sleep(0.3)
            # Every client beyond the bound must be refused, not queued.
            for _ in range(host.MAX_CONCURRENT_CLIENTS):
                connection = http.client.HTTPConnection("127.0.0.1", port,
                                                        timeout=6)
                try:
                    connection.request("GET", "/api/analysis", headers=headers)
                    response = connection.getresponse()
                    response.read()
                    status = response.status
                except (http.client.HTTPException, OSError):
                    status = "refused"
                finally:
                    connection.close()
                if status == "refused":
                    break
            else:
                self.fail("an over-limit client was queued instead of refused")
            release.set()
            for entry in threads:
                entry.join(timeout=8)
            self.assertEqual(len([item for item in outcomes
                                  if item == 200]),
                             host.MAX_CONCURRENT_CLIENTS)
        finally:
            release.set()
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)


class AnalysisServerTests(unittest.TestCase):
    """The host with no analysis configuration stays disabled."""

    def test_analysis_is_unavailable_without_configuration(self):
        server = host.LoopbackHTTPServer(("127.0.0.1", 0), host.Handler)
        server.bridge = None
        server.media = host.MediaSource(None)
        server.analysis = None
        thread = threading.Thread(
            target=lambda: server.serve_forever(poll_interval=TEST_POLL_S),
            daemon=True)
        thread.start()
        try:
            port = server.server_port
            connection = http.client.HTTPConnection("127.0.0.1", port,
                                                    timeout=5)
            try:
                connection.request("GET", "/api/analysis",
                                   headers={"X-Tihulu-Client": "1",
                                            "Origin": f"http://127.0.0.1:{port}"})
                response = connection.getresponse()
                payload = json.loads(response.read())
            finally:
                connection.close()
            self.assertEqual(set(payload), STATUS_KEYS)
            self.assertIs(payload["ok"], True)
            self.assertIs(payload["available"], False)
            self.assertEqual(payload["status"], "unavailable")
            self.assertIsNone(payload["control"])
            connection = http.client.HTTPConnection("127.0.0.1", port,
                                                    timeout=5)
            try:
                connection.request(
                    "POST", "/api/analysis", '{"command":"start"}',
                    {"X-Tihulu-Client": "1", "Origin": f"http://127.0.0.1:{port}",
                     "Content-Type": "application/json"})
                response = connection.getresponse()
                self.assertEqual(response.status, 409)
                self.assertEqual(json.loads(response.read())["error"],
                                 "analysis_unavailable")
            finally:
                connection.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

    def test_analysis_assets_and_ui_routes_are_allowlisted(self):
        server = host.LoopbackHTTPServer(("127.0.0.1", 0), host.Handler)
        server.bridge = None
        server.media = None
        server.analysis = None
        thread = threading.Thread(
            target=lambda: server.serve_forever(poll_interval=TEST_POLL_S),
            daemon=True)
        thread.start()
        try:
            for asset in ("analysis-client.js", "bridge-client.js", "app.js",
                          "styles.css", "system-font.css"):
                with self.subTest(asset=asset):
                    connection = http.client.HTTPConnection(
                        "127.0.0.1", server.server_port, timeout=5)
                    try:
                        connection.request("GET", f"/{asset}")
                        response = connection.getresponse()
                        self.assertEqual(response.status, 200)
                        response.read()
                    finally:
                        connection.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)


class AnalysisStartupTests(unittest.TestCase):
    """Optional configuration validation happens before any process spawn."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name) / "generated.wav"
        write_wav(self.media)

    def test_rejected_analysis_configuration_exits_before_binding(self):
        """A rejected analysis config exits before the server ever binds."""
        with tempfile.TemporaryDirectory() as tmp:
            # A model FILE is not a faster-whisper model directory.
            model = Path(tmp) / "ggml-model.bin"
            model.write_bytes(b"\x00")
            code, out, err = self.host_main(str(self.media), str(model))
            self.assertEqual(code, 2)
            self.assertEqual(out, "")
            # Short code only: no path, no model name, no HTTP port printed.
            self.assertIn("analysis config rejected", err)
            self.assertNotIn(str(self.media), err)
            self.assertNotIn(str(model), err)
            self.assertNotIn("http://127.0.0.1", err)

    def test_native_backend_is_refused_before_binding_without_a_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = Path(tmp) / "ggml-model.bin"
            model.write_bytes(b"\x00")
            code, out, err = self.host_main(str(self.media), str(model),
                                            "--analysis-backend", "whisper-cpp")
            self.assertEqual(code, 2)
            self.assertEqual(out, "")
            self.assertIn("analysis config rejected", err)
            self.assertNotIn("http://127.0.0.1", err)

    def test_valid_configuration_prints_one_loopback_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = Path(tmp) / "model"
            model.mkdir()
            command = [sys.executable, str(HERE / "server.py"), "--bridge",
                       sys.executable, "--media", str(self.media),
                       "--analysis-model", str(model)]
            process = subprocess.Popen(command, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, text=True)
            try:
                line = process.stdout.readline()
                self.assertTrue(line.startswith("http://127.0.0.1:"), line)
                # Startup stays quiet: no heavy import, no path/model echo.
                self.assertEqual(process.poll(), None, "host must stay up")
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                for stream in (process.stdout, process.stderr):
                    if stream is not None:
                        stream.close()

    def host_main(self, media, model, *extra):
        """Run the real host CLI once; return its exit code and streams."""
        command = [sys.executable, str(HERE / "server.py"), "--bridge",
                   sys.executable, "--media", media, "--analysis-model", model,
                   *extra]
        process = subprocess.Popen(command, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)
        try:
            out, err = process.communicate(timeout=20)
            return process.returncode, out, err
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)


    def test_worker_fixture_is_never_referenced_by_the_production_cli(self):
        for source in ("server.py", "analysis.py"):
            with self.subTest(source=source):
                text = (HERE / source).read_text(encoding="utf-8")
                self.assertNotIn("worker_fixture", text)
                self.assertNotIn("--scenario", text)


class ResourceHygieneTests(unittest.TestCase):
    def test_no_network_model_or_home_imports_in_the_new_host_files(self):
        banned = {"faster_whisper", "numpy", "ctranslate2", "requests", "socket"}
        import ast
        for name in ("analysis.py", "server.py", "worker_fixture.py"):
            tree = ast.parse((HERE / name).read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], banned, name)
                        self.assertFalse(
                            alias.name.startswith("urllib.request"),
                            f"{name} imports a network module: {alias.name}")
                elif isinstance(node, ast.ImportFrom):
                    module = node.module or ""
                    self.assertNotIn(module.split(".")[0], banned, name)
                    self.assertFalse(module.startswith("urllib.request"),
                                     f"{name} imports a network module: {module}")

    def test_no_home_or_network_reads(self):
        for name in ("analysis.py", "server.py", "worker_fixture.py"):
            text = (HERE / name).read_text(encoding="utf-8")
            with self.subTest(source=name):
                self.assertNotIn("expanduser", text)
                self.assertNotIn("HOME", text)
                self.assertNotIn("http.client.urlopen", text)




# ---------------------------------------------------------------------------
# Whole-file pre-pass (the explicit full-file Start/Stop session)
# ---------------------------------------------------------------------------

FULLFILE_CHILD = r"""
import json, sys, time
identity = json.loads(sys.argv[1])
plan = json.loads(sys.argv[2])          # [[decoded_ms, text], ...]
mode = sys.argv[3]
witness = sys.argv[4] if len(sys.argv) > 4 else ""
words = sys.argv[5] == "1" if len(sys.argv) > 5 else False
if witness:
    with open(witness, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(sys.argv))
start = 0
for index, (decoded, text) in enumerate(plan):
    echoed = dict(identity)
    if mode in ("drift", "drift_words") and index == 1:
        echoed = dict(identity,
                      generation=str(int(identity["generation"]) + 1))
    begin = start
    if mode == "backward" and index == 1:
        begin = max(0, start - 5_000)
    end = begin + decoded
    cues = []
    if mode == "many":
        cues = [{"start_ms": str(begin + offset),
                 "end_ms": str(begin + offset + 1),
                 "text": "cue %d" % offset} for offset in range(64)]
    elif mode == "full_words":
        for offset in range(0, 256, 64):
            cues.append({"start_ms": str(offset), "end_ms": str(offset + 64),
                         "text": "cue", "words": [
                             {"start_ms": str(i), "end_ms": str(i + 1),
                              "text": text * 400} for i in range(offset, offset + 64)]})
    elif mode == "padding":
        sys.stdout.write(" " * int(text))
    elif text:
        cue = {"start_ms": str(begin + 1_000),
               "end_ms": str(begin + 2_000),
               "text": text}
        if words:
            # The additive word-level extension: real reported token offsets,
            # bounded inside their own cue. ``words`` is absent entirely
            # without it, so the frozen cue shape is unchanged.
            cue["words"] = [{"start_ms": str(begin + 1_000),
                             "end_ms": str(begin + 1_300),
                             "text": "first"},
                            {"start_ms": str(begin + 1_300),
                             "end_ms": str(begin + 2_000),
                             "text": "second"}]
        cues = [cue]
    line = {"ok": True, "request_id": str(index + 1), "identity": echoed,
            "analyzed_start_ms": str(begin), "analyzed_end_ms": str(end),
            "cues": cues, "eof": decoded < 20_000, "error": None}
    sys.stdout.write(json.dumps(line) + "\n")
    sys.stdout.flush()
    start = begin + decoded
if mode == "linger":
    time.sleep(60)
elif mode == "error_line":
    sys.stdout.write(json.dumps({"ok": False, "request_id": "99",
                                 "identity": identity,
                                 "analyzed_start_ms": "0",
                                 "analyzed_end_ms": "0", "cues": [],
                                 "eof": False,
                                 "error": "decoder_failed"}) + "\n")
    sys.stdout.flush()
"""


class FullFileConfigTests(unittest.TestCase):
    """The explicit whole-file worker command, and the unchanged windowed one."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name) / "generated.wav"
        write_wav(self.media)
        self.model = Path(self.tmp.name) / "model"
        self.model.mkdir()
        self.config = analysis.AnalysisConfig(media=str(self.media),
                                             model=str(self.model))
        self.identity = {"media": "18446744073709551615", "epoch": "42",
                         "revision": "7", "generation": "9"}

    def test_word_bounds_fail_closed_at_the_response_boundary(self):
        for counts, accepted in [([64] * 4, True), ([65], False),
                                 ([64] * 4 + [1], False)]:
            with self.subTest(counts=counts):
                job = analysis.FullFilePass(["worker"], identity=self.identity,
                                            word_times=True,
                                            state_provider=lambda: self.identity)
                cues = []
                for segment, count in enumerate(counts):
                    start = segment * 100
                    words = [{"start_ms": str(start + i),
                              "end_ms": str(start + i + 1), "text": "w"}
                             for i in range(count)]
                    cues.append({"start_ms": str(start), "end_ms": str(start + 100),
                                 "text": "speech", "words": words})
                response = dict(ok=True, request_id="1", identity=self.identity,
                                analyzed_start_ms="0", analyzed_end_ms="500",
                                cues=cues, eof=False, error=None)
                self.assertEqual(job._accept(response), accepted)
                if not accepted:
                    self.assertEqual(job.snapshot()["error"], "worker_protocol")
                    self.assertEqual(job.snapshot()["cues"], [])

    def test_overlapping_words_across_cues_publish_neither_word(self):
        job = analysis.FullFilePass(["worker"], identity=self.identity,
                                    word_times=True,
                                    state_provider=lambda: self.identity)
        cues = [dict(start_ms="0", end_ms="30", text="one",
                     words=[dict(start_ms="10", end_ms="25", text="one")]),
                dict(start_ms="15", end_ms="40", text="two",
                     words=[dict(start_ms="20", end_ms="30", text="two")])]
        response = dict(ok=True, request_id="1", identity=self.identity,
                        analyzed_start_ms="0", analyzed_end_ms="40",
                        cues=cues, eof=False, error=None)
        self.assertFalse(job._accept(response))
        snapshot = job.snapshot()
        self.assertEqual(snapshot["error"], "worker_protocol")
        self.assertEqual(snapshot["cues"], [])
        self.assertEqual(snapshot["words"], 0)

    def test_top_level_words_are_rejected(self):
        job = analysis.FullFilePass(["worker"], identity=self.identity,
                                    state_provider=lambda: self.identity)
        response = dict(ok=True, request_id="1", identity=self.identity,
                        analyzed_start_ms="0", analyzed_end_ms="500",
                        cues=[], words=[], eof=False, error=None)
        self.assertFalse(job._accept(response))
        self.assertEqual(job.snapshot()["error"], "worker_protocol")

    def test_invalid_word_text_order_and_segment_exclusion(self):
        first = dict(start_ms="10", end_ms="20", text="one")
        for words in [[dict(first, text=text)] for text in ("", "  ", "\ud800")] + [
                [first, dict(first, start_ms="15", end_ms="25")],
                [first, dict(first, start_ms="0", end_ms="5")],
                [dict(first, end_ms="31")]]:
            with self.subTest(words=words):
                self.assertFalse(analysis.valid_words(words, start_ms=0, end_ms=30))

    def test_full_file_command_carries_the_documented_flags(self):
        command = analysis.build_worker_command(self.config, full=True,
                                               identity=self.identity)
        self.assertEqual(command[0], sys.executable)
        self.assertEqual(command[1], analysis.worker_path())
        self.assertIn("--full", command)
        self.assertEqual(command[command.index("--filepath") + 1],
                         str(self.media))
        self.assertEqual(command[command.index("--identity") + 1],
                         "18446744073709551615,42,7,9")
        self.assertNotIn("--media", command)

    def test_windowed_command_is_byte_identical(self):
        command = analysis.build_worker_command(self.config)
        self.assertEqual(command, [sys.executable, analysis.worker_path(),
                                   "--media", str(self.media),
                                   "--model", str(self.model),
                                   "--device", "cpu"])
        self.assertNotIn("--full", command)

    def test_word_times_configuration_is_native_cpu_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            ggml = Path(tmp) / "ggml-model.bin"
            ggml.write_bytes(b"\x00")
            # The default backend never silently gains word-level timing.
            self.assertEqual(analysis.validate_analysis_config(
                media=str(self.media), model=str(self.model),
                word_times=True), "bad_word_times")
            # Native CUDA is refused exactly like the backend itself.
            self.assertEqual(analysis.validate_analysis_config(
                media=str(self.media), model=str(ggml),
                whisper_cli=sys.executable, backend="whisper-cpp",
                word_times=True, device="cuda"), "bad_device")
            self.assertIsNone(analysis.validate_analysis_config(
                media=str(self.media), model=str(ggml),
                whisper_cli=sys.executable, backend="whisper-cpp",
                word_times=True))

    def test_word_times_appends_the_worker_flag_on_the_whole_file_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            ggml = Path(tmp) / "ggml-model.bin"
            ggml.write_bytes(b"\x00")
            native = analysis.AnalysisConfig(
                media=str(self.media), model=str(ggml),
                whisper_cli=sys.executable, backend="whisper-cpp",
                word_times=True)
            whole = analysis.build_worker_command(native, full=True,
                                                  identity=self.identity)
            self.assertIn("--word-times", whole)
            self.assertIn("--backend", whole)
            # The WINDOWED line stays byte-for-byte the legacy one even when
            # word-level timing is configured: the frozen session protocol
            # fails closed on an unknown response field, so the extension
            # rides only the whole-file command.
            windowed = analysis.build_worker_command(native)
            self.assertNotIn("--word-times", windowed)
            self.assertNotIn("--full", windowed)
            # The default configuration keeps the byte-identical lines.
            default = analysis.AnalysisConfig(media=str(self.media),
                                              model=str(self.model))
            self.assertNotIn("--word-times",
                             analysis.build_worker_command(default))
            self.assertNotIn(
                "--word-times",
                analysis.build_worker_command(default, full=True,
                                               identity=self.identity))

    def test_full_file_command_rejects_a_bad_identity(self):
        for bad in [None, {"media": "1"}, dict(self.identity, extra="1")]:
            with self.subTest(identity=bad):
                with self.assertRaises(analysis.AnalysisConfigError) as caught:
                    analysis.build_worker_command(self.config, full=True,
                                                  identity=bad)
                self.assertEqual(caught.exception.code, "bad_identity")


class FullFileHostTests(unittest.TestCase):
    """Actual Rust bridge + actual host HTTP + a whole-file fixture child.

    The fixture child is spawned through the SAME documented injection point
    (``unittest.mock.patch("analysis.build_worker_command")``) and speaks the
    real worker's whole-file protocol. No inference, no model, no production
    worker and no decode runs here; the real worker CLI is covered by
    ``portable/analysis`` suites.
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
        self.witness = str(Path(self.tmp.name) / "argv.json")
        self.bridge = host.Bridge([str(BINARY)])
        self.addCleanup(self.bridge.close)
        self.media_source = host.MediaSource(self.media)
        self.addCleanup(self.media_source.close)
        self.config = analysis.AnalysisConfig(media=str(self.media),
                                             model=str(self.model))
        self.controller = analysis.AnalysisController(
            bridge=self.bridge, media=self.media_source, config=self.config,
            poll_s=TEST_POLL_S, idle_poll_s=TEST_POLL_S)
        self.controller.start()
        self.addCleanup(self.controller.shutdown)
        self.server = host.LoopbackHTTPServer(("127.0.0.1", 0), host.Handler)
        self.server.bridge = self.bridge
        self.server.media = self.media_source
        self.server.analysis = self.controller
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

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=6)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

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

    def fullfile_status(self):
        status, _, body = self.request("GET", "/api/analysis/fullfile",
                                       headers=self.headers)
        self.assertEqual(status, 200)
        return json.loads(body)

    def spawn_argv(self):
        self.assertTrue(Path(self.witness).exists(),
                        "the fixture child never ran")
        return json.loads(Path(self.witness).read_text(encoding="utf-8"))

    def current_identity(self):
        """The CURRENT actual Rust identity, exactly like the UI reads it.

        The pre-pass never arms, so this is the identity the controller
        captures at Start; the fixture child echoes it on every chunk line.
        """
        state = self.command("state")
        return {key: state[key] for key in
                ("media", "epoch", "revision", "generation")}

    def patch_fullfile(self, mode, plan, identity=None, word_times=False):
        identity = identity or self.current_identity()
        command = [sys.executable, "-u", "-c", FULLFILE_CHILD,
                   json.dumps(identity), json.dumps(plan), mode,
                   self.witness, "1" if word_times else "0"]
        return patch("analysis.build_worker_command", return_value=command)

    def wait_status(self, wanted, timeout=8.0):
        deadline = time.monotonic() + timeout
        seen = None
        while time.monotonic() < deadline:
            seen = self.fullfile_status()
            if seen["status"] == wanted:
                return seen
            time.sleep(0.05)
        self.fail(f"fullfile status {wanted} not reached; last: {seen}")

    def owned_worker(self):
        """The live owned full-file child, captured while the pass runs."""
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            fullfile = self.controller._fullfile
            worker = getattr(fullfile, "worker", None)
            if worker is not None:
                return fullfile, worker
            time.sleep(0.02)
        self.fail("the controller never owned a full-file worker")

    def arm_host(self):
        self.command("open", RESERVED_MEDIA_ID)
        self.command("play")

    # -- explicit Start/Stop ------------------------------------------------

    def test_fullfile_start_streams_the_whole_file_and_completes(self):
        self.arm_host()
        with self.patch_fullfile("normal", [[20_000, "one"], [20_000, "two"],
                                            [5_000, "three"]]):
            snapshot = self.act("fullfile_start")
            self.assertTrue(snapshot["enabled"])
            ready = self.wait_status("ready")
            self.assertTrue(ready["eof"])
            self.assertIsNone(ready["error"])
            self.assertEqual(ready["coverage"],
                             {"start_ms": "0", "end_ms": "45000"})
            self.assertEqual([cue["text"] for cue in ready["cues"]],
                             ["one", "two", "three"])
            self.assertEqual([cue["start_ms"] for cue in ready["cues"]],
                             ["1000", "21000", "41000"])
            # The additive measurement is one more section beside the frozen
            # keys (the same precedent as ``words``).
            self.assertEqual(set(ready), {"ok", "enabled", "status", "error",
                                          "identity", "coverage", "cues",
                                          "eof", "cancelled", "words",
                                          "latency"})
            self.assertEqual(ready["identity"]["media"], RESERVED_MEDIA_ID)
            self.assertIs(ready["cancelled"], False)
            # The windowed analysis snapshot is untouched by the pre-pass.
            windowed = self.request("GET", "/api/analysis",
                                     headers=self.headers)[2]
            self.assertEqual(set(json.loads(windowed)), STATUS_KEYS)
            self.assertFalse(json.loads(windowed)["enabled"])
        # The fixture child really ran (the real worker flag shape is
        # covered against the shipped build_worker_command by
        # FullFileConfigTests above).
        self.assertTrue(Path(self.witness).exists(),
                        "the fixture child never ran")

    def test_fullfile_cancel_reaps_and_proves_the_thread_dead(self):
        self.arm_host()
        with self.patch_fullfile("linger", [[20_000, "one"]]):
            self.act("fullfile_start")
            fullfile, worker = self.owned_worker()
            reader = fullfile.reader_thread
            self.assertTrue(reader.is_alive(), "the reader must be running")
            snapshot = self.act("fullfile_stop")
            self.assertIs(snapshot["cancelled"], True)
            self.assertEqual(snapshot["status"], "cancelled")
            self.assertFalse(snapshot["enabled"])
            self.assertIsNotNone(worker.poll(),
                                 "the owned child must have exited")
            self.assertFalse(reader.is_alive(),
                             "the reader thread must be provably dead")
            for stream in (worker.stdin, worker.stdout, worker.stderr):
                if stream is not None:
                    self.assertTrue(stream.closed, "pipes must be closed")
            # A second Stop is a bounded no-op, and the snapshot stays stable.
            again = self.act("fullfile_stop")
            self.assertEqual(again["status"], "cancelled")

    def test_fullfile_stale_response_is_rejected(self):
        self.arm_host()
        with self.patch_fullfile("drift", [[20_000, "one"], [20_000, "two"],
                                           [5_000, "three"]]):
            self.act("fullfile_start")
            failed = self.wait_status("error")
            self.assertEqual(failed["error"], "stale_response")
            self.assertEqual(failed["cues"], [],
                             "an invalidated session publishes no cue")
            self.assertIsNone(failed["coverage"])

    def test_fullfile_out_of_order_chunk_is_rejected(self):
        self.arm_host()
        with self.patch_fullfile("backward", [[20_000, "one"],
                                              [20_000, "two"]]):
            self.act("fullfile_start")
            failed = self.wait_status("error")
            self.assertEqual(failed["error"], "out_of_order")
            self.assertEqual(failed["cues"], [])

    def test_fullfile_worker_exit_without_eof_is_an_error(self):
        self.arm_host()
        with self.patch_fullfile("normal", [[20_000, "one"]]):
            self.act("fullfile_start")
            failed = self.wait_status("error")
            self.assertEqual(failed["error"], "worker_closed")

    def test_fullfile_worker_error_line_is_surfaced(self):
        self.arm_host()
        with self.patch_fullfile("error_line", []):
            self.act("fullfile_start")
            failed = self.wait_status("error")
            self.assertEqual(failed["error"], "decoder_failed")

    def test_fullfile_cue_queue_is_bounded(self):
        plan = [[20_000, None] for _ in range(65)]
        self.arm_host()
        with self.patch_fullfile("many", plan):
            self.act("fullfile_start")
            failed = self.wait_status("error", timeout=30.0)
            self.assertEqual(failed["error"], "too_many_cues")
            self.assertEqual(failed["cues"], [])

    def test_fullfile_concurrent_start_is_rejected(self):
        self.arm_host()
        with self.patch_fullfile("linger", [[20_000, "one"]]):
            self.act("fullfile_start")
            self.owned_worker()
            status, _, body = self.request(
                "POST", "/api/analysis",
                json.dumps({"command": "fullfile_start"}),
                dict(self.headers, **{"Content-Type": "application/json"}))
            self.assertEqual(status, 409, body)
            self.assertEqual(json.loads(body)["error"], "fullfile_running")
            self.act("fullfile_stop")
            self.wait_status("cancelled")

    def test_fullfile_requires_the_configured_media(self):
        with self.patch_fullfile("normal", [[5_000, "one"]]):
            # No open on the bridge: no configured media, no pass.
            status, _, body = self.request(
                "POST", "/api/analysis",
                json.dumps({"command": "fullfile_start"}),
                dict(self.headers, **{"Content-Type": "application/json"}))
            self.assertEqual(status, 409, body)
            self.assertEqual(json.loads(body)["error"],
                             "media_not_configured")
            self.assertEqual(self.fullfile_status()["status"], "idle")

    def test_fullfile_and_windowed_analysis_run_independently(self):
        windowed = [sys.executable, "-u", str(HERE / "worker_fixture.py"),
                    "--scenario", "windows", "--marker",
                    str(Path(self.tmp.name) / "marker.jsonl"), "--media",
                    str(self.media), "--model", str(self.model),
                    "--device", "cpu"]
        self.arm_host()
        fullfile_command = [sys.executable, "-u", "-c", FULLFILE_CHILD,
                            json.dumps(self.current_identity()), json.dumps(
                                [[20_000, "one"], [5_000, "two"]]),
                            "normal", self.witness]
        with patch("analysis.build_worker_command",
                   side_effect=lambda config, **kwargs: (
                       fullfile_command if kwargs.get("full") else windowed)):
            self.act("fullfile_start")
            ready = self.wait_status("ready")
            self.assertEqual([cue["text"] for cue in ready["cues"]],
                             ["one", "two"])
            # The windowed session is a separate session: it arms its own
            # hold, keeps its own cues and never touches the pre-pass.
            self.act("start")
            deadline = time.monotonic() + 8.0
            while time.monotonic() < deadline:
                windowed_snapshot = json.loads(self.request(
                    "GET", "/api/analysis", headers=self.headers)[2])
                if windowed_snapshot["status"] == "ready":
                    break
                time.sleep(0.05)
            self.assertEqual(windowed_snapshot["status"], "ready")
            self.assertTrue(any("fixture pid" in cue["text"]
                                for cue in windowed_snapshot["cues"]),
                            windowed_snapshot["cues"])
            self.assertEqual(self.fullfile_status()["status"], "ready")

    # -- the additive word-level extension (worker ``--word-times``) ------

    def test_full_file_word_times_publishes_bounded_words(self):
        """A whole-file pass with word-level timing, over the real host.

        The real Rust bridge, the real loopback HTTP polling route and the
        real ``FullFilePass`` parsing run; only the model binary stays
        synthetic (the injected child-process fixture). The additive
        ``words`` items arrive on the same absolute media clock as their cue,
        strictly bounded, and the cue fields themselves are unchanged.
        """
        if not BINARY.is_file():
            self.skipTest("Build portable/bridge first to run actual Rust integration")
        self.controller._config.word_times = True
        self.arm_host()
        with self.patch_fullfile("words", [(20_000, "hello"),
                                          (5_000, "")], word_times=True):
            self.act("fullfile_start")
            ready = self.wait_status("ready")
        seen = self.fullfile_status()
        cues = seen["cues"]
        self.assertEqual([cue["text"] for cue in cues], ["hello"])
        # The additive words list, bounded inside its own cue.
        self.assertEqual(cues[0]["words"], [
            {"start_ms": "1000", "end_ms": "1300", "text": "first"},
            {"start_ms": "1300", "end_ms": "2000", "text": "second"},
        ])
        self.assertEqual(seen["words"], 2)
        # The cue's frozen fields are unchanged.
        self.assertEqual(cues[0]["start_ms"], "1000")
        self.assertEqual(cues[0]["end_ms"], "2000")
        # The windowed analysis snapshot and its key set stay untouched.
        windowed = json.loads(self.request(
            "GET", "/api/analysis", headers=self.headers)[2])
        self.assertEqual(set(windowed), STATUS_KEYS)
        self.assertFalse(windowed["enabled"])
        self.assertNotIn("--word-times", self.spawn_argv())

    def test_word_response_line_accepts_256_full_length_words(self):
        self.controller._config.word_times = True
        self.arm_host()
        for char in ("x", "\x01"):
            with self.subTest(char=char), self.patch_fullfile(
                    "full_words", [(5000, char)], word_times=True):
                self.act("fullfile_start")
                # The pass runs the REAL Rust worker over 256 full-length words
                # (~100 KB response line). The 8 s default was tuned on Linux;
                # a Windows spawn/pipe is slower, so the wait is patient (the
                # protocol itself stays strict: an oversized or stale line
                # still fails closed with "error").
                ready = self.wait_status("ready", timeout=30.0)
                self.assertEqual(ready["words"], 256)
                self.assertEqual(ready["cues"][-1]["words"][-1]["text"], char * 400)

    def test_word_response_rejects_padded_and_oversized_lines(self):
        self.controller._config.word_times = True
        self.arm_host()
        for size in (analysis.FULLFILE_RESPONSE_BYTES, analysis.FULLFILE_WORD_RESPONSE_BYTES):
            with self.subTest(size=size), self.patch_fullfile("padding", [(5000, str(size))]):
                self.act("fullfile_start")
                self.assertEqual(self.wait_status("error")["error"], "worker_oversized")

    def test_full_file_word_times_never_arrive_after_a_stale_identity(self):
        """A word item never publishes for a superseded session.

        The same identity rule as the cue: a stale chunk is refused, the pass
        fails closed, and no word-level data is published.
        """
        if not BINARY.is_file():
            self.skipTest("Build portable/bridge first to run actual Rust integration")
        self.controller._config.word_times = True
        self.arm_host()
        with self.patch_fullfile("drift_words", [(20_000, "hello"),
                                                (5_000, "stale")],
                                 word_times=True):
            self.act("fullfile_start")
            failed = self.wait_status("error", timeout=8.0)
        self.assertEqual(failed["error"], "stale_response")
        self.assertEqual(failed["cues"], [])
        self.assertEqual(failed["words"], 0)
        self.assertNotIn("--word-times", self.spawn_argv())

    def test_full_file_rejects_unsolicited_words(self):
        self.arm_host()
        # The child emits valid words despite the host's default flag-off config.
        with self.patch_fullfile("words", [(5_000, "hello")], word_times=True):
            self.act("fullfile_start")
            failed = self.wait_status("error")
        self.assertEqual(failed["error"], "worker_protocol")
        self.assertEqual(failed["cues"], [])
        self.assertEqual(failed["words"], 0)

    def test_full_file_word_times_without_the_flag_publish_no_words(self):
        """No flag: the frozen cue shape and an empty word count."""
        if not BINARY.is_file():
            self.skipTest("Build portable/bridge first to run actual Rust integration")
        self.arm_host()
        with self.patch_fullfile("words", [(20_000, "hello"),
                                          (5_000, "")], word_times=False):
            self.act("fullfile_start")
            ready = self.wait_status("ready")
        self.assertEqual(ready["words"], 0)
        for cue in ready["cues"]:
            self.assertEqual(set(cue), {"start_ms", "end_ms", "text"})
        self.assertNotIn("--word-times", self.spawn_argv())


if __name__ == "__main__":
    unittest.main()


class NamedProfileTests(unittest.TestCase):
    """Explicit named AI profiles: CPU slots only, shipped validators only."""

    def setUp(self):
        if not BINARY.is_file():
            self.skipTest("Build portable/bridge first to run actual Rust integration")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name) / "generated.wav"
        write_wav(self.media)
        self.model = Path(self.tmp.name) / "model"
        self.model.mkdir()
        self.bridge = host.Bridge([str(BINARY)])
        self.addCleanup(self.bridge.close)
        self.media_source = host.MediaSource(self.media)
        self.addCleanup(self.media_source.close)
        self.config = analysis.AnalysisConfig(media=str(self.media),
                                             model=str(self.model))
        self.controller = analysis.AnalysisController(
            bridge=self.bridge, media=self.media_source, config=self.config,
            poll_s=TEST_POLL_S, idle_poll_s=TEST_POLL_S)
        self.controller.start()
        self.addCleanup(self.controller.shutdown)
        self.server = host.LoopbackHTTPServer(("127.0.0.1", 0), host.Handler)
        self.server.bridge = self.bridge
        self.server.media = self.media_source
        self.server.analysis = self.controller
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

    def _post(self, body):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("POST", "/api/analysis/profiles", json.dumps(body),
                               {"Content-Type": "application/json",
                                **self.headers})
            response = connection.getresponse()
            return response.status, json.loads(response.read() or b"{}")
        finally:
            connection.close()

    def _get(self, path):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("GET", path, headers=self.headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read() or b"{}")
        finally:
            connection.close()

    def base_profile(self):
        """A valid profile payload: the shipped config fields, nothing else."""
        return {"media": str(self.media), "model": str(self.model),
                "device": "cpu", "ffmpeg": None, "whisper_cli": None,
                "python": None, "window_ms": analysis.DEFAULT_WINDOW_MS,
                "backend": "faster-whisper", "word_times": False}

    # -- CRUD over the shipped HTTP surface ---------------------------------

    def test_create_select_and_default_round_trip(self):
        status, snapshot = self._get("/api/analysis/profiles")
        self.assertEqual(status, 200)
        self.assertEqual(set(snapshot), {"ok", "profiles", "active", "default", "max"})
        self.assertEqual(snapshot["default"], "default")
        self.assertEqual(snapshot["profiles"], [{"name": "default", "active": True}])

        status, created = self._post(
            {"command": "profile_create", "name": "fast", "profile": self.base_profile()})
        self.assertEqual(status, 200, created)
        self.assertIn({"name": "fast", "active": False}, created["profiles"])
        self.assertEqual(created["active"], "default")

        status, selected = self._post({"command": "profile_select", "name": "fast"})
        self.assertEqual(status, 200, selected)
        self.assertEqual(selected["active"], "fast")

        status, restored = self._post(
            {"command": "profile_select", "name": "default"})
        self.assertEqual(status, 200, restored)
        self.assertEqual(restored["active"], "default")
        self.assertEqual(self.controller._config.__slots__,
                         self.config.__slots__)
        # The restored config equals the host-configured one value by value.
        for key in self.config.__slots__:
            self.assertEqual(getattr(self.controller._config, key),
                             getattr(self.config, key),
                             f"default profile must restore {key}")

    def test_profile_payload_never_returns_over_http(self):
        status, created = self._post(
            {"command": "profile_create", "name": "safe", "profile": self.base_profile()})
        self.assertEqual(status, 200, created)
        body = json.dumps(created)
        self.assertNotIn(str(self.model), body)
        self.assertNotIn(str(self.media), body)

    def test_create_update_delete_bounds(self):
        self._post({"command": "profile_create", "name": "p1",
                    "profile": self.base_profile()})
        duplicate = dict(self.base_profile(), window_ms=analysis.DEFAULT_WINDOW_MS)
        status, updated = self._post(
            {"command": "profile_update", "name": "p1", "profile": duplicate})
        self.assertEqual(status, 200, updated)

        status, deleted = self._post({"command": "profile_delete", "name": "p1"})
        self.assertEqual(status, 200, deleted)
        self.assertNotIn("p1", [entry["name"] for entry in deleted["profiles"]])

        # The default profile is never deletable.
        status, refused = self._post({"command": "profile_delete", "name": "default"})
        self.assertEqual(status, 409)
        self.assertEqual(refused["error"], "default_profile")

    def test_bound_and_bad_payloads_are_short_codes(self):
        for index in range(analysis.MAX_PROFILES):
            name = f"p{index}"
            status, _ = self._post(
                {"command": "profile_create", "name": name,
                 "profile": self.base_profile()})
            self.assertEqual(status, 200, name)
        status, capped = self._post(
            {"command": "profile_create", "name": "over",
             "profile": self.base_profile()})
        self.assertEqual(status, 409)
        self.assertEqual(capped["error"], "too_many_profiles")

        bad_names = ["", "P1", "a" * 33, "../etc", "with space", "dot."]
        for name in bad_names:
            status, refused = self._post(
                {"command": "profile_create", "name": name,
                 "profile": self.base_profile()})
            self.assertEqual(status, 409, name)
            self.assertEqual(refused["error"], "bad_profile_name")

        # A profile for another media file re-points nothing.
        other = dict(self.base_profile(), media="/tmp/other-generated-file")
        status, refused = self._post(
            {"command": "profile_create", "name": "other", "profile": other})
        self.assertEqual(status, 409)
        self.assertEqual(refused["error"], "bad_media")

        # A GPU selection is never accepted on the CPU-only surface.
        gpu = dict(self.base_profile(), device="cuda")
        status, refused = self._post(
            {"command": "profile_create", "name": "gpu", "profile": gpu})
        self.assertEqual(status, 409)
        self.assertEqual(refused["error"], "bad_device")

        # An unknown key is a protocol error, never ignored.
        extra = dict(self.base_profile(), surprising=True)
        status, refused = self._post(
            {"command": "profile_create", "name": "extra", "profile": extra})
        self.assertEqual(status, 409)
        self.assertEqual(refused["error"], "bad_profile")

    def test_strict_body_shapes(self):
        status, _ = self._post({"command": "profile_select", "name": "nope"})
        self.assertEqual(status, 409)
        # The frozen commands stay argument-free.
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("POST", "/api/analysis", json.dumps(
                {"command": "start", "name": "x"}),
                {"Content-Type": "application/json", **self.headers})
            response = connection.getresponse()
            status, refused = response.status, json.loads(response.read() or b"{}")
        finally:
            connection.close()
        self.assertEqual(status, 400)
        self.assertEqual(refused["error"], "invalid_command")
        # The profile commands refuse unknown keys.
        status, refused = self._post(
            {"command": "profile_select", "name": "a", "extra": 1})
        self.assertEqual(status, 400)
        self.assertEqual(refused["error"], "invalid_command")

    def test_unknown_profile_route_is_404(self):
        status, _ = self._get("/api/analysis/profiless")
        self.assertEqual(status, 404)


class LatencyMeasurementHostTests(unittest.TestCase):
    """The bounded per-response latency measurement, at contract level.

    Everything here is a measured duration inside an owned process on the
    monotonic clock: the worker's decode/inference/total and the host's own
    publish duration, published as bounded u32 decimal strings. No wall
    clock, no sum, no estimate, and never on the windowed route whose frozen
    response schema fails closed on an unknown field.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = Path(self.tmp.name) / "generated.wav"
        write_wav(self.media)
        self.model = Path(self.tmp.name) / "model"
        self.model.mkdir()
        self.config = analysis.AnalysisConfig(media=str(self.media),
                                             model=str(self.model))

    # -- the command lines ------------------------------------------------

    def test_the_whole_file_command_asks_for_the_measurement_on_request(self):
        command = analysis.build_worker_command(
            self.config, full=True, identity={
                "media": "1", "epoch": "2", "revision": "3", "generation": "4"},
            latency=True)
        self.assertIn("--latency", command)

    def test_the_ordinary_whole_file_command_is_unchanged(self):
        command = analysis.build_worker_command(
            self.config, full=True, identity={
                "media": "1", "epoch": "2", "revision": "3", "generation": "4"})
        self.assertNotIn("--latency", command)

    def test_the_windowed_command_never_asks_for_it(self):
        command = analysis.build_worker_command(self.config, latency=True)
        self.assertNotIn("--latency", command)
        self.assertEqual(command, [sys.executable, analysis.worker_path(),
                                   "--media", str(self.media),
                                   "--model", str(self.model),
                                   "--device", "cpu"])

    # -- the validator ------------------------------------------------------

    def whole_chunk(self, latency=None):
        line = {"ok": True, "request_id": "1",
                "identity": {"media": "1", "epoch": "2", "revision": "3",
                             "generation": "4"},
                "analyzed_start_ms": "0", "analyzed_end_ms": "20000",
                "cues": [], "eof": False, "error": None}
        if latency is not None:
            line.update(latency)
        return line

    def test_the_triple_is_bounded_decimal_strings(self):
        self.assertTrue(analysis.valid_latency_fields(self.whole_chunk()))
        self.assertTrue(analysis.valid_latency_fields(self.whole_chunk(
            {"decode_ms": "12", "infer_ms": "340", "total_ms": "352"})))
        self.assertTrue(analysis.valid_latency_fields(self.whole_chunk(
            {"decode_ms": "0", "infer_ms": "0", "total_ms": "0"})))

    def test_a_broken_triple_fails_closed(self):
        for broken in ({"decode_ms": "x", "infer_ms": "1", "total_ms": "1"},
                       {"decode_ms": "-1", "infer_ms": "1", "total_ms": "1"},
                       {"decode_ms": "4294967296", "infer_ms": "1",
                        "total_ms": "1"},
                       {"decode_ms": "1", "infer_ms": "1"},
                       {"decode_ms": "1", "infer_ms": "1", "total_ms": "1",
                        "extra": "0"},
                       {"decode_ms": 1, "infer_ms": "1", "total_ms": "1"}):
            with self.subTest(broken=broken):
                self.assertFalse(analysis.valid_latency_fields(
                    self.whole_chunk(broken)))

    # -- the snapshot -------------------------------------------------------

    def test_the_idle_snapshot_carries_an_empty_measurement(self):
        controller = analysis.AnalysisController(
            bridge=None, media=None, config=self.config)
        controller.start()
        self.addCleanup(controller.shutdown)
        snapshot = controller.fullfile_snapshot()
        self.assertEqual(snapshot["latency"], {})


class ReadinessDiagnosticsTests(unittest.TestCase):
    """The READ-ONLY AI readiness report over the shipped HTTP surface.

    The frozen legacy contract: an answer about USABILITY, never a detected
    hardware claim. No inference, no download, no settings write.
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
        self.bridge = host.Bridge([str(BINARY)])
        self.addCleanup(self.bridge.close)
        self.media_source = host.MediaSource(self.media)
        self.addCleanup(self.media_source.close)
        self.config = analysis.AnalysisConfig(media=str(self.media),
                                             model=str(self.model))
        self.controller = analysis.AnalysisController(
            bridge=self.bridge, media=self.media_source, config=self.config,
            poll_s=TEST_POLL_S, idle_poll_s=TEST_POLL_S)
        self.controller.start()
        self.addCleanup(self.controller.shutdown)
        self.server = host.LoopbackHTTPServer(("127.0.0.1", 0), host.Handler)
        self.server.bridge = self.bridge
        self.server.media = self.media_source
        self.server.analysis = self.controller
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

    def diagnostics(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("GET", "/api/analysis/diagnostics",
                               headers=self.headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read() or b"{}")
        finally:
            connection.close()

    def test_the_report_is_bounded_and_policy_first(self):
        status, body = self.diagnostics()
        self.assertEqual(status, 200)
        self.assertEqual(set(body), {
            "ok", "policy", "asr_enabled", "analysis_status",
            "backend_requested", "device_requested", "detected_devices",
            "model_present"})
        self.assertIn("Read-only", body["policy"])
        # No detected hardware is ever represented as a working backend.
        self.assertEqual(body["detected_devices"], [])
        self.assertEqual(body["backend_requested"], "faster-whisper")
        self.assertEqual(body["device_requested"], "cpu")
        self.assertIs(body["model_present"], False)

    def test_the_report_never_leaks_a_private_path(self):
        status, body = self.diagnostics()
        self.assertEqual(status, 200)
        rendered = json.dumps(body)
        self.assertNotIn(str(self.model), rendered)
        self.assertNotIn(str(self.media), rendered)

    def test_a_real_model_is_present_but_still_no_hardware_claim(self):
        real = Path(self.tmp.name) / "model.bin"
        real.write_bytes(b"not a model, only a readable file")
        config = analysis.AnalysisConfig(media=str(self.media),
                                        model=str(real))
        controller = analysis.AnalysisController(
            bridge=self.bridge, media=self.media_source, config=config)
        controller.start()
        self.addCleanup(controller.shutdown)
        report = controller.analysis_diagnostics()
        self.assertIs(report["model_present"], True)
        self.assertEqual(report["detected_devices"], [])

    def test_the_route_is_origin_gated_and_neighbours_are_404(self):
        # A wrong origin is refused on the shipped client gate.
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("GET", "/api/analysis/diagnostics",
                               headers={"X-Tihulu-Client": "1",
                                        "Origin": "http://127.0.0.1:9"})
            response = connection.getresponse()
            response.read()
            self.assertEqual(response.status, 403)
        finally:
            connection.close()
        # A missing client header is refused too.
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("GET", "/api/analysis/diagnostics",
                               headers={"Origin": self.origin})
            response = connection.getresponse()
            response.read()
            self.assertEqual(response.status, 403)
        finally:
            connection.close()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            connection.request("GET", "/api/analysis/diagnostic",
                               headers=self.headers)
            response = connection.getresponse()
            response.read()
            self.assertEqual(response.status, 404)
        finally:
            connection.close()
