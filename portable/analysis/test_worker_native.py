#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Stdlib unittest suite for the explicit whisper.cpp native backend.

Real whisper.cpp inference is NOT exercised here: no owner-selected CLI or
GGML model is used, and the suite must not download, scan for or invoke one.
The native CLI is faked with the same portable pattern as the fake decoder:
``worker.subprocess.Popen`` is wrapped to capture the real argv and spawn an
owned *Python* child that writes the pinned whisper.cpp JSON to the ``-of``
output base exactly like the real CLI — no shell, no stub flags, no raw path
logs. The argv schema, output bounds, deadline handling and owned cleanup all
run for real while only the model binary stays synthetic. Real native
inference remains HOLD.
"""
from __future__ import annotations

import builtins
import contextlib
import importlib.util
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import worker  # noqa: E402
from worker import (  # noqa: E402
    BackendError,
    WhisperCppBackend,
    Worker,
    _write_wav,
    main,
    validate_backend,
    validate_model_file,
    validate_whisper_cli,
    whisper_entry,
)

IDENTITY = {
    "media": "18446744073709551615",     # u64::MAX precision round trip
    "epoch": "42",
    "revision": "7",
    "generation": "1",
}


def request(**overrides) -> str:
    payload = {
        "request_id": "4294967295",      # u32::MAX as a decimal string
        "identity": dict(IDENTITY),
        "position_ms": "10000",
        "window_ms": 5000,
        "source": "auto",
    }
    payload.update(overrides)
    return json.dumps(payload)


def pcm_for(seconds: float) -> bytes:
    return b"\x00\x01" * int(seconds * 16000)  # 16 kHz, 2 bytes per sample


class StubDecoder:
    """Injected decoder double: never touches ffmpeg or the filesystem."""

    def __init__(self, pcm: bytes = b"") -> None:
        self._pcm = pcm
        self.calls: list[tuple[int, int]] = []

    def decode(self, position_ms: int, window_ms: int) -> bytes:
        self.calls.append((position_ms, window_ms))
        return self._pcm


class FakeWhisperCliTests(unittest.TestCase):
    """Portable fake native CLI: an owned *Python* child, no shell anywhere.

    ``worker.subprocess.Popen`` is wrapped to capture the real whisper.cpp
    argv and spawn ``sys.executable -u -c <script>`` with the worker's own
    pipe kwargs and stdin. The child parses the captured argv, writes the
    pinned JSON to the ``-of`` output base and mirrors it to a witness file
    that outlives the backend's owned temporary tree, so a genuinely created
    temporary JSON file is provable after cleanup. Child ownership is proven
    through ``Popen.poll()``/``wait()`` only — never ``os.kill``, which is
    unsafe on Windows.
    """

    # Python child programs: no shell quoting, no external binaries.
    SCRIPT = """import json, os, sys, time
argv = json.loads(os.environ['TIHULU_TEST_WHISPER_ARGV'])
base = argv[argv.index('-of') + 1]
mode = os.environ.get('TIHULU_TEST_WHISPER_MODE', 'ok')
witness = os.environ.get('TIHULU_TEST_WHISPER_WITNESS')
entry = '{"offsets":{"from":0,"to":2780},"text":" Hello there."}'
if mode == 'oversize':
    body = '{"transcription":[' + ','.join([entry] * 26000) + ']}'
elif mode == 'too_many':
    body = '{"transcription":[' + ','.join([entry] * 1500) + ']}'
elif mode == 'malformed':
    body = '{"transcription": [ this is not json'
elif mode == 'custom':
    body = os.environ['TIHULU_TEST_WHISPER_BODY']
elif mode == 'missing':
    body = None
else:
    body = '{"transcription":[' + entry + ']}'
if body is not None:
    with open(base + '.json', 'w', encoding='utf-8') as handle:
        handle.write(body)
    if witness:
        with open(witness, 'wb') as handle:
            handle.write(body.encode('utf-8'))
if mode == 'slow':
    sys.stdout.write('progress noise\\n')
    sys.stdout.flush()
    time.sleep(30)
elif mode == 'chatty':
    for index in range(6000):
        sys.stdout.write('progress noise %d\\n' % index)
        sys.stderr.write('warning noise %d\\n' % index)
    sys.stdout.flush()
    sys.stderr.flush()
elif mode == 'fail':
    sys.stderr.write('native failure\\n')
    sys.stderr.flush()
    raise SystemExit(3)
else:
    sys.stdout.write('progress noise\\n')
    sys.stdout.flush()
    sys.stderr.write('warning noise\\n')
    sys.stderr.flush()
"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cli = os.path.join(self.tmp.name, "whisper-cli")
        with open(self.cli, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n")
        os.chmod(self.cli, os.stat(self.cli).st_mode | stat.S_IEXEC)
        self.model = os.path.join(self.tmp.name, "ggml-model.bin")
        with open(self.model, "wb") as handle:
            handle.write(b"ggml")  # a regular file; never opened as a model
        self.wav = os.path.join(self.tmp.name, "window.wav")
        _write_wav(pcm_for(5.0), self.wav)
        self.witness = os.path.join(self.tmp.name, "witness.json")
        self.child_script = self.SCRIPT
        self.captured_argv = None
        self.children: list[subprocess.Popen] = []
        self.mode = "ok"
        self.body = None
        real_popen = worker.subprocess.Popen

        def fake_popen(argv, **kwargs):
            self.captured_argv = list(argv)
            child_env = dict(os.environ)
            child_env["TIHULU_TEST_WHISPER_ARGV"] = json.dumps(list(argv))
            if self.body is not None:
                child_env["TIHULU_TEST_WHISPER_MODE"] = "custom"
                child_env["TIHULU_TEST_WHISPER_BODY"] = self.body
            else:
                child_env["TIHULU_TEST_WHISPER_MODE"] = self.mode
            child_env["TIHULU_TEST_WHISPER_WITNESS"] = self.witness
            child = real_popen(
                [sys.executable, "-u", "-c", self.child_script],
                env=child_env, **kwargs)
            self.children.append(child)
            return child

        patcher = mock.patch.object(worker.subprocess, "Popen",
                                    side_effect=fake_popen)
        patcher.start()
        self.addCleanup(patcher.stop)

    # -- helpers -------------------------------------------------------

    def captured_base(self) -> str:
        """The backend's own ``-of`` output base, captured from the argv."""
        argv = self.captured_argv
        self.assertIsNotNone(argv)
        self.assertIn("-of", argv)
        return argv[argv.index("-of") + 1]

    def assert_child_owned(self):
        """Ownership is proven via Popen.poll(); os.kill probing is unsafe on
        Windows and is deliberately never used."""
        self.assertTrue(self.children, "the CLI must spawn through Popen")
        for child in self.children:
            self.assertIsNotNone(child.poll(), "child must be reaped, not running")
            self.assertIsNotNone(child.returncode)

    def transcribe(self, language=None, backend=None):
        """One full transcribe() through the fake native CLI."""
        backend = backend or WhisperCppBackend(self.cli, self.model)
        return list(backend.transcribe(self.wav, language))

    def startup(self, argv):
        """Run main() to a startup decision only; serve is never reached."""
        out = io.StringIO()
        with mock.patch.object(worker.Worker, "serve", return_value=None), \
                contextlib.redirect_stdout(out):
            code = main(argv)
        lines = [json.loads(line) for line in out.getvalue().splitlines()
                 if line.strip()]
        return code, lines

    # -- argv schema and pinned JSON offsets ---------------------------

    def test_pinned_argv_and_offsets_yield_second_tuples(self):
        segments = self.transcribe()
        argv = self.captured_argv
        self.assertEqual(argv[:7],
                         [self.cli, "-m", self.model, "-f", self.wav,
                          "-oj", "-of"])
        self.assertTrue(argv[7].endswith("whisper"), argv[7])
        self.assertNotEqual(os.path.dirname(argv[7]), self.tmp.name,
                            "the -of base lives in the backend's own temp tree")
        self.assertEqual(len(argv), 9)
        self.assertEqual(argv[8], "-ng")          # CPU only, native initial
        self.assertNotIn("-l", argv)              # source "auto" omits it
        self.assertEqual(segments, [(0.0, 2.78, " Hello there.")])
        # The owned child really created a temporary JSON file at the base.
        with open(self.witness, "rb") as handle:
            self.assertIn(b'"offsets"', handle.read())
        self.assert_child_owned()
        base = self.captured_base()
        self.assertFalse(os.path.exists(base + ".json"))
        self.assertFalse(os.path.exists(os.path.dirname(base)))

    def test_pinned_document_offsets_are_used_not_invented(self):
        # A real -oj document carries informational top-level keys plus the
        # actual per-segment millisecond offsets.
        self.body = json.dumps({
            "systeminfo": "synthetic",
            "model": {"type": "base", "multilingual": True, "vocab": 51864,
                      "weights": 0, "n_vocab": 51864},
            "params": {"model": "synthetic", "language": "en",
                       "translate": False},
            "result": {"language": "en"},
            "transcription": [
                {"offsets": {"from": 0, "to": 2780}, "text": " Hello there."},
                {"offsets": {"from": 2780, "to": 3530},
                 "text": " General Kenobi."},
            ],
        })
        self.assertEqual(self.transcribe(),
                         [(0.0, 2.78, " Hello there."),
                          (2.78, 3.53, " General Kenobi.")])

    def test_explicit_language_appends_l_after_the_pinned_flags(self):
        self.transcribe(language="de")
        argv = self.captured_argv
        self.assertEqual(argv[:9],
                         [self.cli, "-m", self.model, "-f", self.wav,
                          "-oj", "-of", argv[7], "-ng"])
        self.assertEqual(argv[9:], ["-l", "de"])

    def test_empty_text_entries_pass_through_for_the_worker(self):
        # The backend never drops or rewrites text: the worker skips empties.
        self.body = json.dumps({"transcription": [
            {"offsets": {"from": 100, "to": 200}, "text": "  "},
            {"offsets": {"from": 300, "to": 400}, "text": " real words "},
        ]})
        self.assertEqual(self.transcribe(),
                         [(0.1, 0.2, "  "), (0.3, 0.4, " real words ")])

    # -- deadline, bounds and output validation -------------------------

    def test_deadline_timeout_reaps_child_and_cleans_owned_temp(self):
        self.mode = "slow"
        with self.assertRaises(BackendError) as caught:
            self.transcribe(backend=WhisperCppBackend(
                self.cli, self.model, timeout_s=0.4))
        self.assertEqual(caught.exception.code, "whisper_timeout")
        self.assert_child_owned()
        base = self.captured_base()
        self.assertFalse(os.path.exists(base))
        self.assertFalse(os.path.exists(os.path.dirname(base)))

    def test_oversize_json_is_rejected_before_any_load(self):
        self.mode = "oversize"
        with self.assertRaises(BackendError) as caught:
            self.transcribe()
        self.assertEqual(caught.exception.code, "whisper_output")
        self.assert_child_owned()
        self.assertGreater(os.path.getsize(self.witness), 1024 * 1024)

    def test_too_many_transcription_entries_are_rejected_bounded(self):
        # Under 1 MiB, but far past the pinned-shape entry bound.
        self.mode = "too_many"
        with self.assertRaises(BackendError) as caught:
            self.transcribe()
        self.assertEqual(caught.exception.code, "whisper_output")
        self.assertLess(os.path.getsize(self.witness), 1024 * 1024)

    def test_malformed_json_is_rejected(self):
        self.mode = "malformed"
        with self.assertRaises(BackendError) as caught:
            self.transcribe()
        self.assertEqual(caught.exception.code, "whisper_output")
        self.assert_child_owned()

    def test_missing_output_file_is_rejected(self):
        self.mode = "missing"
        with self.assertRaises(BackendError) as caught:
            self.transcribe()
        self.assertEqual(caught.exception.code, "whisper_output")

    def test_invented_or_mistyped_offsets_are_rejected(self):
        cases = [
            # no offsets at all: an invented duration must never appear
            '{"transcription": [{"text": "no offsets"}]}',
            '{"transcription": ["not an object"]}',
            # incomplete, extra or wrong-shaped pinned keys
            '{"transcription": [{"offsets": {"from": 0}, "text": "x"}]}',
            '{"transcription": [{"offsets": {"from": 0, "to": 10, '
            '"extra": 1}, "text": "x"}]}',
            '{"transcription": [{"offsets": {"from": 0, "to": 10}, '
            '"text": "x", "speaker": "me"}]}',
            '{"transcription": [{"offsets": {"from": 0, "to": 10}}]}',
            # strict u64 typing: bools, floats and numeric strings are not ints
            '{"transcription": [{"offsets": {"from": true, "to": 10}, '
            '"text": "x"}]}',
            '{"transcription": [{"offsets": {"from": 0.0, "to": 10.0}, '
            '"text": "x"}]}',
            '{"transcription": [{"offsets": {"from": "0", "to": "10"}, '
            '"text": "x"}]}',
            # u64 range and ordering
            '{"transcription": [{"offsets": {"from": -1, "to": 10}, '
            '"text": "x"}]}',
            '{"transcription": [{"offsets": {"from": 0, '
            '"to": 18446744073709551616}, "text": "x"}]}',
            '{"transcription": [{"offsets": {"from": 100, "to": 50}, '
            '"text": "x"}]}',
        ]
        for body in cases:
            self.body = body
            with self.assertRaises(BackendError, msg=body) as caught:
                self.transcribe()
            self.assertEqual(caught.exception.code, "bad_timestamps", body)

    def test_non_string_text_is_rejected(self):
        self.body = ('{"transcription": [{"offsets": {"from": 0, "to": 10}, '
                     '"text": 5}]}')
        with self.assertRaises(BackendError) as caught:
            self.transcribe()
        self.assertEqual(caught.exception.code, "bad_text")

    def test_structural_json_problems_are_rejected(self):
        for body in ["[]", "{}", "null", '{"result": {}}',
                     '{"transcription": {}}']:
            self.body = body
            with self.assertRaises(BackendError, msg=body) as caught:
                self.transcribe()
            self.assertEqual(caught.exception.code, "whisper_output", body)

    def test_nonzero_exit_is_reported_as_whisper_failed(self):
        self.mode = "fail"
        with self.assertRaises(BackendError) as caught:
            self.transcribe()
        self.assertEqual(caught.exception.code, "whisper_failed")
        self.assert_child_owned()

    def test_spawn_failure_leaks_no_raw_path(self):
        with mock.patch.object(worker.subprocess, "Popen",
                               side_effect=OSError("cannot spawn")):
            with self.assertRaises(BackendError) as caught:
                self.transcribe()
        self.assertEqual(caught.exception.code, "whisper_failed")
        self.assertNotIn(self.cli, str(caught.exception))

    def test_chatty_child_pipes_are_drained_bounded_and_reaped(self):
        # 6000 stdout and 6000 stderr lines: far past the drain bound, so a
        # bounded-but-alive reader proves no deadlock and no capture_output.
        self.mode = "chatty"
        self.assertEqual(self.transcribe(), [(0.0, 2.78, " Hello there.")])
        self.assert_child_owned()

    # -- owned child cleanup --------------------------------------------

    def test_reap_terminates_then_kills_then_waits_exactly(self):
        child = mock.Mock()
        child.poll.return_value = None
        child.wait.side_effect = [subprocess.TimeoutExpired("cli", 10), None]
        WhisperCppBackend._reap(child)
        child.terminate.assert_called_once_with()
        child.kill.assert_called_once_with()
        self.assertEqual(child.wait.call_count, 2)

    def test_reap_of_an_exited_child_only_closes_pipes(self):
        child = mock.Mock()
        child.poll.return_value = 0
        WhisperCppBackend._reap(child)
        child.terminate.assert_not_called()
        child.kill.assert_not_called()
        child.wait.assert_not_called()

    # -- lazy import boundary --------------------------------------------

    def test_native_path_never_attempts_the_faster_whisper_import(self):
        attempted: list[str] = []
        real_import = builtins.__import__

        def guard(name, *args, **kwargs):
            if name == "faster_whisper" or name.startswith("faster_whisper."):
                attempted.append(name)
            return real_import(name, *args, **kwargs)

        with mock.patch.object(builtins, "__import__", side_effect=guard):
            self.transcribe()
        self.assertEqual(attempted, [])
        self.assertNotIn("faster_whisper", sys.modules)

    # -- worker integration ---------------------------------------------

    def test_worker_maps_native_offsets_to_absolute_media_time(self):
        self.body = json.dumps({"transcription": [
            {"offsets": {"from": 2500, "to": 4000}, "text": " hallo Welt "}]})
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          StubDecoder(pcm=pcm_for(5.0)))
        response = analysis.handle_line(request())
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["identity"], IDENTITY)
        self.assertEqual(response["cues"], [
            {"start_ms": "12500", "end_ms": "14000", "text": "hallo Welt"},
        ])
        self.assertFalse(response["eof"])
        self.assert_child_owned()

    def test_native_offsets_beyond_decoded_window_are_rejected(self):
        # Existing worker window validation still gates native timing.
        self.body = json.dumps({"transcription": [
            {"offsets": {"from": 60000, "to": 61000}, "text": " too late"}]})
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          StubDecoder(pcm=pcm_for(1.0)))
        response = analysis.handle_line(request())
        self.assertEqual(response["error"], "bad_timestamps")
        self.assertFalse(response["ok"])
        self.assert_child_owned()

    def test_zero_length_native_segment_is_rejected(self):
        self.body = json.dumps({"transcription": [
            {"offsets": {"from": 100, "to": 100}, "text": " x"}]})
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          StubDecoder(pcm=pcm_for(5.0)))
        response = analysis.handle_line(request())
        self.assertEqual(response["error"], "bad_timestamps")

    def test_error_responses_never_carry_raw_paths(self):
        self.mode = "malformed"
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          StubDecoder(pcm=pcm_for(5.0)))
        response = analysis.handle_line(request())
        self.assertEqual(response["error"], "whisper_output")
        rendered = json.dumps(response)
        self.assertNotIn(self.cli, rendered)
        self.assertNotIn(self.model, rendered)
        self.assertNotIn(self.tmp.name, rendered)

    def test_backend_constructor_rejects_invalid_explicit_inputs(self):
        cases = [
            ("http://evil/cli", self.model, "bad_whisper_cli"),
            (os.path.join(self.tmp.name, "gone"), self.model,
             "bad_whisper_cli"),
            (self.model, self.model, "bad_whisper_cli"),   # not executable
            (self.cli, os.path.join(self.tmp.name, "gone"), "bad_model"),
            (self.cli, self.tmp.name, "bad_model"),        # a directory
            ("", self.model, "bad_whisper_cli"),
            (self.cli, "", "bad_model"),
        ]
        for cli, model, code in cases:
            with self.assertRaises(BackendError, msg=(cli, model)) as caught:
                WhisperCppBackend(cli, model)
            self.assertEqual(caught.exception.code, code, (cli, model))
        # Explicit, readable, regular inputs are accepted without validation
        # of the model binary itself.
        self.assertIsNotNone(WhisperCppBackend(self.cli, self.model))

    # -- explicit startup selection --------------------------------------

    def test_startup_requires_whisper_cli_for_the_native_backend(self):
        code, lines = self.startup([
            "--media", self.wav, "--model", self.model,
            "--backend", "whisper-cpp"])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_whisper_cli")
        self.assertEqual(self.captured_argv, None, "nothing may be spawned")

    def test_startup_rejects_an_unresolvable_cli_despite_any_path_binary(self):
        # No PATH lookup, no environment detection, no auto-selection: only
        # an explicit existing local executable is accepted.
        code, lines = self.startup([
            "--media", self.wav, "--model", self.model,
            "--backend", "whisper-cpp",
            "--whisper-cli", "whisper-cli-not-a-real-path"])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_whisper_cli")

    def test_startup_rejects_native_cuda_explicitly(self):
        code, lines = self.startup([
            "--media", self.wav, "--model", self.model,
            "--backend", "whisper-cpp", "--whisper-cli", self.cli,
            "--device", "cuda"])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_device")
        self.assertEqual(self.captured_argv, None,
                         "a rejected cuda run must never silently switch")
        self.assertNotIn(self.cli, json.dumps(lines))

    def test_startup_uses_the_native_backend_without_importing_faster_whisper(
            self):
        code, lines = self.startup([
            "--media", self.wav, "--model", self.model,
            "--backend", "whisper-cpp", "--whisper-cli", self.cli])
        self.assertEqual(code, 0)
        self.assertEqual(lines, [], "no startup error line")
        self.assertNotIn("faster_whisper", sys.modules)

    def test_startup_selects_the_native_backend_object(self):
        with mock.patch.object(worker, "WhisperCppBackend",
                               side_effect=worker.WhisperCppBackend) as factory:
            code, _lines = self.startup([
                "--media", self.wav, "--model", self.model,
                "--backend", "whisper-cpp", "--whisper-cli", self.cli])
        self.assertEqual(code, 0)
        factory.assert_called_once_with(self.cli, self.model)

    def test_startup_rejects_a_directory_native_model_file(self):
        code, lines = self.startup([
            "--media", self.wav, "--model", self.tmp.name,
            "--backend", "whisper-cpp", "--whisper-cli", self.cli])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_model")

    def test_default_backend_is_still_faster_whisper(self):
        # The owner default is unchanged: no --backend means the FW path,
        # which needs a model directory (not a file) and never a CLI.
        code, lines = self.startup([
            "--media", self.wav, "--model", os.path.join(self.tmp.name,
                                                         "gone")])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_model")
        self.assertEqual(self.captured_argv, None)

    def test_default_backend_loads_faster_whisper_not_the_native_cli(self):
        if importlib.util.find_spec("faster_whisper") is not None:
            self.skipTest("faster_whisper installed; default path differs")
        model_dir = os.path.join(self.tmp.name, "model")
        os.mkdir(model_dir)
        code, lines = self.startup(["--media", self.wav, "--model", model_dir])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "no_backend",
                         "the default must stay faster-whisper")
        self.assertEqual(self.captured_argv, None)


class NativeValidationTests(unittest.TestCase):
    def test_backend_selection_is_explicit_only(self):
        self.assertIsNone(validate_backend("faster-whisper"))
        self.assertIsNone(validate_backend("whisper-cpp"))
        self.assertEqual(validate_backend("whisper-cli"), "bad_backend")
        self.assertEqual(validate_backend(""), "bad_backend")
        self.assertEqual(validate_backend(None), "bad_backend")
        self.assertEqual(validate_backend(1), "bad_backend")

    def test_whisper_cli_must_be_an_explicit_local_executable(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = os.path.join(tmp, "whisper-cli")
            with open(good, "w", encoding="utf-8") as handle:
                handle.write("#!/bin/sh\n")
            os.chmod(good, os.stat(good).st_mode | stat.S_IEXEC)
            self.assertIsNone(validate_whisper_cli(good))
            plain = os.path.join(tmp, "plain")
            open(plain, "w", encoding="utf-8").close()
            if os.name == "nt":
                # Windows has no executable bit: os.access(X_OK) is satisfied
                # by any readable file, so this check is not portable.
                self.assertIsNone(validate_whisper_cli(plain))
            else:
                self.assertEqual(validate_whisper_cli(plain),
                                 "bad_whisper_cli")
        for bad in ["http://x/cli", "https://x/cli", "-",
                    "/definitely/not/a/cli", "", None, 7, "x" * 2000]:
            self.assertEqual(validate_whisper_cli(bad), "bad_whisper_cli",
                             repr(bad))

    def test_model_file_must_be_an_existing_regular_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = os.path.join(tmp, "ggml-model.bin")
            open(model, "wb").close()
            self.assertIsNone(validate_model_file(model))
            # A directory is the faster-whisper shape, not a native model.
            self.assertEqual(validate_model_file(tmp), "bad_model")
            self.assertEqual(validate_model_file(os.path.join(tmp, "gone")),
                             "bad_model")
            self.assertEqual(validate_model_file("-"), "bad_model")
            self.assertEqual(validate_model_file("/dev/stdin"), "bad_model")
            long_path = os.path.join(tmp, "x" * 2000)
        for bad in ["https://huggingface.co/x", "", None, 7, long_path]:
            self.assertEqual(validate_model_file(bad), "bad_model", repr(bad))


class WhisperEntryTests(unittest.TestCase):
    def test_pinned_entry_converts_milliseconds_to_seconds(self):
        self.assertEqual(
            whisper_entry({"offsets": {"from": 0, "to": 2780},
                          "text": " Hello there."}),
            (0.0, 2.78, " Hello there."))
        self.assertEqual(
            whisper_entry({"offsets": {"from": 2780, "to": 3530},
                          "text": " General Kenobi."}),
            (2.78, 3.53, " General Kenobi."))

    def test_zero_length_offsets_pass_through_for_worker_validation(self):
        # The backend reports exactly what the CLI said; the worker rejects
        # zero-length segments (bad_timestamps) instead of inventing length.
        self.assertEqual(
            whisper_entry({"offsets": {"from": 100, "to": 100},
                           "text": " x"}),
            (0.1, 0.1, " x"))


if __name__ == "__main__":
    unittest.main(verbosity=2)