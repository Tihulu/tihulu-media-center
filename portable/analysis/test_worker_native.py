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
import math
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import worker  # noqa: E402
from worker import (  # noqa: E402
    BackendError,
    FULLFILE_CHUNK_MS,
    FullFileSession,
    StubBackend,
    WhisperCppBackend,
    Worker,
    WINDOW_MS_MAX,
    WorkerError,
    _write_wav,
    error_response,
    is_non_speech_marker,
    main,
    validate_backend,
    validate_model_file,
    validate_whisper_cli,
    whisper_entry,
)

RESPONSE_KEYS = {
    "ok", "request_id", "identity", "analyzed_start_ms", "analyzed_end_ms",
    "cues", "eof", "error",
}

# The genuine spawn, captured at import time: patching
# ``worker.subprocess.Popen`` patches the shared subprocess module attribute,
# so a test that must ALSO run a real child keeps this reference.
REAL_POPEN = subprocess.Popen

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


class WindowDecoder:
    """Decoder double that decodes exactly the requested window."""

    def __init__(self, pcm: bytes) -> None:
        self._pcm = pcm
        self.calls: list[tuple[int, int]] = []

    def decode(self, position_ms: int, window_ms: int) -> bytes:
        self.calls.append((position_ms, window_ms))
        return self._pcm[:window_ms * 32]      # 16 kHz s16le: 32 bytes per ms


class FakeWhisperCliFixture:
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
tokens = os.environ.get('TIHULU_TEST_WHISPER_TOKENS')
entry = '{"offsets":{"from":0,"to":2780},"text":" Hello there."}'
if tokens and '-ojf' in argv:
    entry = entry[:-1] + ',"tokens":' + tokens + '}'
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
        # A benign, explicitly local decoder executable: startup validation
        # (isfile + X_OK) must never depend on an ambient PATH/HOME, and CI
        # Linux images ship no ffmpeg. It is never spawned in these tests.
        self.ffmpeg = os.path.join(self.tmp.name, "ffmpeg")
        with open(self.ffmpeg, "w", encoding="utf-8") as handle:
            handle.write("#!/bin/sh\n")
        os.chmod(self.ffmpeg, os.stat(self.ffmpeg).st_mode | stat.S_IEXEC)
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
        # Pinned word-level tokens, or None for no token-level output: the
        # additive ``words`` extension is present ONLY when the CLI was
        # actually asked for ``-ojf``.
        self.tokens = None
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
            if self.tokens is not None:
                child_env["TIHULU_TEST_WHISPER_TOKENS"] = json.dumps(
                    self.tokens)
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

    def word_transcribe(self, tokens, **kwargs):
        """One full transcribe() with ``word_times=True`` on the CLI."""
        self.tokens = tokens
        backend = WhisperCppBackend(self.cli, self.model,
                                    word_times=kwargs.pop("word_times", True))
        return list(backend.transcribe(self.wav, kwargs.pop("language", None)))

    def startup(self, argv):
        """Run main() to a startup decision only; serve is never reached."""
        out = io.StringIO()
        with mock.patch.object(worker.Worker, "serve", return_value=None), \
                contextlib.redirect_stdout(out):
            code = main(argv)
        lines = [json.loads(line) for line in out.getvalue().splitlines()
                 if line.strip()]
        return code, lines


class FakeWhisperCliTests(FakeWhisperCliFixture, unittest.TestCase):
    """The fixture above, exercised against the shipped worker code."""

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
            (self.cli, os.path.join(self.tmp.name, "gone"), "bad_model"),
            (self.cli, self.tmp.name, "bad_model"),        # a directory
            ("", self.model, "bad_whisper_cli"),
            (self.cli, "", "bad_model"),
        ]
        for cli, model, code in cases:
            with self.assertRaises(BackendError, msg=(cli, model)) as caught:
                WhisperCppBackend(cli, model)
            self.assertEqual(caught.exception.code, code, (cli, model))

        # The executable-bit denial, proven two ways with no platform skip
        # and no pretending: first the REAL platform semantics where they
        # deny (POSIX: a regular file without +x), then a narrowly scoped
        # simulation so a platform whose os.access(X_OK) is existence-only
        # (Windows) still proves the fail-closed constructor path.
        if not os.access(self.model, os.X_OK):
            with self.assertRaises(BackendError, msg=self.model) as caught:
                WhisperCppBackend(self.model, self.model)
            self.assertEqual(caught.exception.code, "bad_whisper_cli")

        real_access = os.access

        def denied_access(path, mode, _real=real_access):
            if mode == os.X_OK and path == self.model:
                return False          # the executable bit is genuinely absent
            return _real(path, mode)

        with mock.patch.object(worker.os, "access", denied_access):
            with self.assertRaises(BackendError, msg=self.model) as caught:
                WhisperCppBackend(self.model, self.model)
        self.assertEqual(caught.exception.code, "bad_whisper_cli")

        # Explicit, readable, regular inputs are accepted without validation
        # of the model binary itself.
        self.assertIsNotNone(WhisperCppBackend(self.cli, self.model))

    def test_constructor_path_validation_is_not_execution_anywhere(self):
        # Windows-style X_OK (existence-only) acceptance, pinned everywhere.
        # On a platform where os.access(path, X_OK) is satisfied by mere
        # existence, a non-executable regular file passes constructor
        # validation: the check is path validation, NOT execution and NOT a
        # portable-executable format check (the owner configures the real
        # native CLI, so none is justified). The simulated acceptance is
        # asserted on every platform, and the genuine execution failure is
        # proven fail-closed at runtime instead.
        plain = os.path.join(self.tmp.name, "plain-cli")
        with open(plain, "w", encoding="utf-8") as handle:
            handle.write("not a portable executable\n")
        real_access = os.access

        def existence_access(path, mode, _real=real_access):
            if mode == os.X_OK and path == plain:
                return True           # Windows-style existence semantics
            return _real(path, mode)

        with mock.patch.object(worker.os, "access", existence_access):
            backend = WhisperCppBackend(plain, self.model)
        self.assertEqual(backend.cli, plain)
        self.assertEqual(backend.model, self.model)

        # The real exec of a non-executable file fails closed at runtime:
        # Popen raises OSError and the owned-child path reports whisper_failed
        # without ever starting a child, and the temp tree is removed.
        def refusing_popen(argv, **kwargs):
            raise PermissionError(13, "Permission denied")

        with mock.patch.object(worker.subprocess, "Popen",
                               side_effect=refusing_popen):
            with self.assertRaises(BackendError) as caught:
                list(backend.transcribe(self.wav, None))
        self.assertEqual(caught.exception.code, "whisper_failed")
        self.assertEqual(self.captured_argv, None,
                         "a refused exec spawns nothing")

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
        constructed: list = []
        real_backend = worker.WhisperCppBackend

        def factory(cli, model, **kwargs):
            instance = real_backend(cli, model, **kwargs)
            constructed.append(instance)
            return instance

        with mock.patch.object(worker, "WhisperCppBackend",
                               side_effect=factory) as spy:
            code, lines = self.startup([
                "--media", self.wav, "--model", self.model,
                "--backend", "whisper-cpp", "--whisper-cli", self.cli,
                "--ffmpeg", self.ffmpeg])
        self.assertEqual(code, 0)
        self.assertEqual(lines, [], "no startup error line")
        # The REAL native backend object was constructed from the explicit
        # CLI/model pair - not a constant return value.
        spy.assert_called_once_with(self.cli, self.model,
                                     word_times=False)
        self.assertEqual(len(constructed), 1)
        self.assertIsInstance(constructed[0], WhisperCppBackend)
        self.assertNotIn("faster_whisper", sys.modules)
        self.assertEqual(self.captured_argv, None,
                         "startup never spawns the CLI")

    def test_startup_selects_the_native_backend_object(self):
        constructed: list = []
        real_backend = worker.WhisperCppBackend

        def factory(cli, model, **kwargs):
            instance = real_backend(cli, model, **kwargs)
            constructed.append(instance)
            return instance

        with mock.patch.object(worker, "WhisperCppBackend",
                               side_effect=factory) as spy:
            code, _lines = self.startup([
                "--media", self.wav, "--model", self.model,
                "--backend", "whisper-cpp", "--whisper-cli", self.cli,
                "--ffmpeg", self.ffmpeg])
        self.assertEqual(code, 0)
        spy.assert_called_once_with(self.cli, self.model,
                                     word_times=False)
        self.assertEqual(len(constructed), 1,
                         "the actual native backend object must be built")
        self.assertIsInstance(constructed[0], WhisperCppBackend)
        self.assertEqual(constructed[0].cli, self.cli)
        self.assertEqual(constructed[0].model, self.model)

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


class ExactSilenceSkipTests(unittest.TestCase):
    """Exact digital zero is skipped before the backend; nothing else is.

    Proven cause: real CPU runs on the all-zero windows decoded between
    chapters hallucinate text whose offsets then fail the worker's window
    validation (``bad_timestamps``). Skipping inference keeps the real decoded
    coverage. The guard is exact equality to zero across the whole buffer —
    never an amplitude threshold, VAD heuristic or quiet-speech drop — and the
    strict zero-length/out-of-window ASR timestamp checks are untouched.
    """

    def test_exact_zero_window_skips_inference_but_reports_real_coverage(self):
        backend = StubBackend(segments=[(0.0, 1.0, "never produced")])
        analysis = Worker(backend, StubDecoder(pcm=b"\x00" * 64000))
        response = analysis.handle_line(request(position_ms="5000",
                                                window_ms=2000))
        self.assertTrue(response["ok"], response)
        self.assertEqual(backend.calls, [],
                         "exact zero must never reach the backend")
        self.assertEqual(response["cues"], [])
        self.assertEqual(response["analyzed_start_ms"], "5000")
        self.assertEqual(response["analyzed_end_ms"], "7000")
        self.assertFalse(response["eof"], "a fully decoded window is not EOF")

    def test_exact_zero_short_tail_still_reports_actual_eof(self):
        backend = StubBackend()
        analysis = Worker(backend, StubDecoder(pcm=b"\x00" * 16000))
        response = analysis.handle_line(request(position_ms="2500",
                                                window_ms=2000))
        self.assertTrue(response["ok"], response)
        self.assertEqual(backend.calls, [])
        self.assertEqual(response["analyzed_start_ms"], "2500")
        self.assertEqual(response["analyzed_end_ms"], "3000")
        self.assertTrue(response["eof"], "0.5 s decoded of a 2 s window is EOF")

    def test_a_single_nonzero_sample_still_transcribes(self):
        # No amplitude threshold and no quiet-speech drop: exactly one
        # nonzero sample is not digital zero and must reach the backend.
        pcm = bytearray(b"\x00" * 64000)
        pcm[-2:] = b"\x01\x00"
        backend = StubBackend(segments=[(1.0, 2.0, "quiet words")])
        analysis = Worker(backend, StubDecoder(pcm=bytes(pcm)))
        response = analysis.handle_line(request(position_ms="0",
                                                window_ms=2000))
        self.assertTrue(response["ok"], response)
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(response["cues"], [
            {"start_ms": "1000", "end_ms": "2000", "text": "quiet words"},
        ])

    def test_tiny_amplitude_speech_is_not_dropped(self):
        # Amplitude 1 everywhere: still transcription, never silence-skipped.
        pcm = b"\x01\x00" * 16000        # 1 s at amplitude 1
        backend = StubBackend(segments=[(0.0, 0.5, "very quiet words")])
        analysis = Worker(backend, StubDecoder(pcm=pcm))
        response = analysis.handle_line(request(position_ms="0",
                                                window_ms=2000))
        self.assertTrue(response["ok"], response)
        self.assertEqual(len(backend.calls), 1)
        self.assertEqual(response["cues"][0]["text"], "very quiet words")
        self.assertTrue(response["eof"], "1 s decoded of a 2 s window is EOF")


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not available")
class RealSilenceFfmpegTests(unittest.TestCase):
    """A locally generated all-zero window through the real ffmpeg decoder."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = os.path.join(self.tmp.name, "silence.wav")
        _write_wav(b"\x00\x00" * (16000 * 8), self.media)   # 8 s digital zero
        self.decoder = worker.FfmpegDecoder(self.media, shutil.which("ffmpeg"))

    def test_real_silence_skips_inference_and_reports_coverage(self):
        backend = StubBackend(segments=[(0.0, 1.0, "never produced")])
        analysis = Worker(backend, self.decoder)
        response = analysis.handle_line(request(position_ms="5000",
                                                window_ms=2000))
        self.assertTrue(response["ok"], response)
        self.assertEqual(backend.calls, [])
        self.assertEqual(response["analyzed_start_ms"], "5000")
        self.assertEqual(response["analyzed_end_ms"], "7000")
        self.assertFalse(response["eof"])

    def test_real_silence_tail_reports_actual_eof(self):
        # A short tail at the file end: EOF is the actual decoded length.
        backend = StubBackend()
        analysis = Worker(backend, self.decoder)
        response = analysis.handle_line(request(position_ms="7500",
                                                window_ms=2000))
        self.assertTrue(response["ok"], response)
        self.assertEqual(backend.calls, [])
        self.assertEqual(response["analyzed_start_ms"], "7500")
        self.assertEqual(response["analyzed_end_ms"], "8000")
        self.assertTrue(response["eof"])


class BlankAudioMarkerTests(FakeWhisperCliFixture, unittest.TestCase):
    """The exact whisper.cpp non-speech marker is padding, not spoken text.

    Filtering sits after ``whisper_entry``'s strict shape/type/order
    validation and before the worker's cue window validation: a valid marker
    yields no cue and no speech timestamp error (its padding window may exceed
    the decoded length), invalid marker entries are still rejected, and
    ordinary speech timestamps are still strictly validated. No clamping, no
    invented timing, no regex, no generic text dropping.
    """

    MARKER = " [BLANK_AUDIO]"

    def marker_body(self, offsets, marker=None, metadata=False) -> None:
        entry = {"offsets": offsets,
                 "text": self.MARKER if marker is None else marker}
        if metadata:
            entry = {"timestamps": {"from": "00:00:00,000",
                                    "to": "00:00:09,000"}, **entry}
        self.body = json.dumps({"transcription": [entry]})

    def test_canonical_marker_with_known_metadata_is_not_a_cue(self):
        # Position 27000, decoded 5 s, native padding offsets 0..9000 ms.
        self.marker_body({"from": 0, "to": 9000}, metadata=True)
        self.assertEqual(self.transcribe(), [])
        self.assert_child_owned()

    def test_marker_only_window_keeps_valid_coverage_and_honest_eof(self):
        self.marker_body({"from": 0, "to": 9000})
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          StubDecoder(pcm=pcm_for(5.0)))
        # A fully decoded 5 s window: coverage stands, no EOF is claimed and
        # the 9000 ms padding never becomes a cue or a timestamp error.
        response = analysis.handle_line(request(position_ms="27000",
                                                window_ms=5000))
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["cues"], [])
        self.assertEqual(response["analyzed_start_ms"], "27000")
        self.assertEqual(response["analyzed_end_ms"], "32000")
        self.assertFalse(response["eof"], "decoded exactly the 5 s window")
        self.assert_child_owned()
        # The same short decode of a longer requested window is EOF, because
        # the real decoded length is short — the worker decides, not padding.
        response = analysis.handle_line(request(position_ms="27000",
                                                window_ms=WINDOW_MS_MAX))
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["cues"], [])
        self.assertEqual(response["analyzed_end_ms"], "32000")
        self.assertTrue(response["eof"], "5 s decoded of a 20 s window")

    def test_marker_after_short_tail_reports_actual_eof(self):
        self.marker_body({"from": 0, "to": 9000})
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          StubDecoder(pcm=pcm_for(1.0)))
        response = analysis.handle_line(request(position_ms="1000",
                                                window_ms=2000))
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["cues"], [])
        self.assertEqual(response["analyzed_end_ms"], "2000")
        self.assertTrue(response["eof"], "1 s decoded of a 2 s window")

    def test_invalid_marker_entries_remain_rejected(self):
        invalid = [
            {"from": -1, "to": 9000},                 # negative
            {"from": 9000, "to": 0},                  # inverted
            {"from": True, "to": 9000},               # bool is not int
            {"from": 0.0, "to": 9000.0},              # float is not int
            {"from": "0", "to": "9000"},              # string is not int
            {"from": 0, "to": 18446744073709551616},  # beyond u64
        ]
        for offsets in invalid:
            self.marker_body(offsets)
            with self.assertRaises(BackendError, msg=offsets) as caught:
                self.transcribe()
            self.assertEqual(caught.exception.code, "bad_timestamps", offsets)
        # A marker entry without the pinned offsets shape is rejected too.
        self.body = json.dumps({"transcription": [{"text": self.MARKER}]})
        with self.assertRaises(BackendError) as caught:
            self.transcribe()
        self.assertEqual(caught.exception.code, "bad_timestamps")

    def test_speech_with_out_of_window_offsets_still_fails(self):
        # Identical offsets with ordinary speech text must still fail: the
        # marker filter never clamps or drops speech timing.
        self.body = json.dumps({"transcription": [
            {"offsets": {"from": 0, "to": 9000}, "text": " real words"}]})
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          StubDecoder(pcm=pcm_for(5.0)))
        response = analysis.handle_line(request(position_ms="27000",
                                                window_ms=WINDOW_MS_MAX))
        self.assertEqual(response["error"], "bad_timestamps")

    def test_marker_and_speech_mixed_yields_only_speech(self):
        self.body = json.dumps({"transcription": [
            {"offsets": {"from": 0, "to": 9000}, "text": " [BLANK_AUDIO] "},
            {"offsets": {"from": 0, "to": 1000}, "text": " real words"}]})
        self.assertEqual(self.transcribe(), [(0.0, 1.0, " real words")])

    def test_unflagged_marker_and_speech_with_null_tokens_are_byte_identical(self):
        entries = [{"offsets": {"from": 0, "to": 9000}, "text": self.MARKER},
                   {"offsets": {"from": 0, "to": 1000}, "text": "speech"}]

        def response_bytes():
            self.body = json.dumps({"transcription": entries})
            out = io.StringIO()
            Worker(WhisperCppBackend(self.cli, self.model),
                   StubDecoder(pcm=pcm_for(5.0))).serve(
                       io.BytesIO(request().encode()), out)
            return out.getvalue().encode()

        baseline = response_bytes()
        self.assertEqual(json.loads(baseline)["cues"], [
            {"start_ms": "10000", "end_ms": "11000", "text": "speech"}])
        for entry in entries:
            entry["tokens"] = None
        self.assertEqual(response_bytes(), baseline)

    def test_marker_lookalike_user_text_is_not_dropped(self):
        near = ["[blank_audio]", "BLANK_AUDIO", " [BLANK_AUDIO] said",
                "[BLANK_AUDIO][BLANK_AUDIO]", "[BLANK_AUDIO]."]
        for text in near:
            self.body = json.dumps({"transcription": [
                {"offsets": {"from": 0, "to": 1000}, "text": text}]})
            self.assertEqual(self.transcribe(), [(0.0, 1.0, text)], text)


class NonSpeechMarkerTests(unittest.TestCase):
    def test_exact_marker_only(self):
        self.assertTrue(is_non_speech_marker(" [BLANK_AUDIO] "))
        self.assertTrue(is_non_speech_marker("[BLANK_AUDIO]"))
        self.assertFalse(is_non_speech_marker("[BLANK_AUDIO] said"))
        self.assertFalse(is_non_speech_marker("[blank_audio]"))
        self.assertFalse(is_non_speech_marker("BLANK_AUDIO"))
        self.assertFalse(is_non_speech_marker("[BLANK_AUDIO][BLANK_AUDIO]"))
        self.assertFalse(is_non_speech_marker(""))
        self.assertFalse(is_non_speech_marker("blank"))


class NativeContextRetryTests(FakeWhisperCliFixture, unittest.TestCase):
    """A native boundary overrun is a graceful bounded hint, not a cue.

    The whisper.cpp CLI pads its prediction past the decoded audio (a cut
    final word runs to 6000 ms inside a 5000 ms window). Well-formed integer
    ordinary-speech offsets that need more actual audio therefore answer
    ``native_context_required`` with ``retry_window_ms``: no cue, no clamped
    or invented time, no coverage claim, no cancellation. Every other case
    keeps the exact terminal ``bad_timestamps`` behavior.
    """

    SPEECH = "This is the green chapter, the green garden is quiet."

    def speech_body(self, to_ms: int, from_ms: int = 0, text=None) -> None:
        self.body = json.dumps({"transcription": [
            {"offsets": {"from": from_ms, "to": to_ms},
             "text": self.SPEECH if text is None else text}]})

    def test_full_window_overrun_returns_hint_not_a_cue(self):
        # Position 10000, requested 5000, native offsets 0..6000.
        self.speech_body(6000)
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          StubDecoder(pcm=pcm_for(5.0)))
        response = analysis.handle_line(
            request(position_ms="10000", window_ms=5000))
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"], "native_context_required")
        self.assertEqual(response["retry_window_ms"], 6000)
        self.assertEqual(response["cues"], [],
                         "the overrunning cue is never emitted")
        self.assertEqual(response["analyzed_start_ms"], "0")
        self.assertEqual(response["analyzed_end_ms"], "0",
                         "a graceful error claims no coverage")
        self.assertEqual(response["identity"], IDENTITY)
        self.assertFalse(response["eof"])
        self.assertEqual(set(response), RESPONSE_KEYS | {"retry_window_ms"})
        self.assert_child_owned()
        base = self.captured_base()
        self.assertFalse(os.path.exists(base + ".json"))
        self.assertFalse(os.path.exists(os.path.dirname(base)))

    def test_retry_window_decodes_the_actual_context_and_succeeds(self):
        self.speech_body(6000)
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          WindowDecoder(pcm_for(7.0)))
        response = analysis.handle_line(
            request(position_ms="10000", window_ms=6000))
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["cues"], [{
            "start_ms": "10000", "end_ms": "16000", "text": self.SPEECH}])
        self.assertFalse(response["eof"])
        self.assertNotIn("retry_window_ms", response)

    def test_short_eof_overrun_keeps_honest_bad_timestamps(self):
        self.speech_body(6000)
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          StubDecoder(pcm=pcm_for(3.0)))
        response = analysis.handle_line(
            request(position_ms="10000", window_ms=5000))
        self.assertEqual(response["error"], "bad_timestamps")
        self.assertNotIn("retry_window_ms", response)

    def test_overrun_beyond_window_max_is_not_hinted(self):
        self.speech_body(21_000)
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          StubDecoder(pcm=pcm_for(20.0)))
        response = analysis.handle_line(
            request(position_ms="0", window_ms=WINDOW_MS_MAX))
        self.assertEqual(response["error"], "bad_timestamps")
        self.assertNotIn("retry_window_ms", response)

    def test_needed_context_inside_a_larger_window_is_accepted(self):
        # Identical offsets with an honestly larger request: ordinary result.
        self.speech_body(6000)
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          StubDecoder(pcm=pcm_for(7.0)))
        response = analysis.handle_line(
            request(position_ms="10000", window_ms=7000))
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["cues"][0]["end_ms"], "16000")
        self.assertNotIn("retry_window_ms", response)

    def test_zero_length_or_padding_entries_never_produce_a_hint(self):
        analysis = Worker(WhisperCppBackend(self.cli, self.model),
                          StubDecoder(pcm=pcm_for(5.0)))
        # Zero-length ordinary speech stays a terminal bad_timestamps.
        self.speech_body(0, from_ms=100, text="x")
        response = analysis.handle_line(request(position_ms="0",
                                                window_ms=5000))
        self.assertEqual(response["error"], "bad_timestamps")
        self.assertNotIn("retry_window_ms", response)
        # Marker padding stays filtered: no cue, no error, no hint.
        self.speech_body(6000, text=" [BLANK_AUDIO]")
        response = analysis.handle_line(request(position_ms="0",
                                                window_ms=5000))
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["cues"], [])
        self.assertNotIn("retry_window_ms", response)

    def test_generic_backend_overrun_is_not_hinted(self):
        # A non-native backend keeps the exact previous terminal behavior.
        backend = StubBackend(segments=[(0.0, 6.0, " out of window")])
        analysis = Worker(backend, StubDecoder(pcm=pcm_for(5.0)))
        response = analysis.handle_line(request(position_ms="0",
                                                window_ms=5000))
        self.assertEqual(response["error"], "bad_timestamps")
        self.assertNotIn("retry_window_ms", response)

    def test_same_worker_continues_gracefully_after_a_hint(self):
        self.speech_body(6000)
        decoder = WindowDecoder(pcm_for(7.0))
        analysis = Worker(WhisperCppBackend(self.cli, self.model), decoder)
        first = analysis.handle_line(request(position_ms="10000",
                                             window_ms=5000))
        self.assertEqual(first["error"], "native_context_required")
        self.assertEqual(decoder.calls, [(10000, 5000)])
        # The hinted window decodes its own actual context and succeeds: the
        # same worker instance keeps serving, nothing was cancelled.
        second = analysis.handle_line(request(position_ms="10000",
                                              window_ms=6000))
        self.assertTrue(second["ok"], second)
        self.assertEqual(second["cues"], [{
            "start_ms": "10000", "end_ms": "16000", "text": self.SPEECH}])
        self.assertEqual(decoder.calls[-1], (10000, 6000))
        # A later ordinary request still works on the same instance.
        self.speech_body(1000)
        third = analysis.handle_line(request(position_ms="0", window_ms=2000))
        self.assertTrue(third["ok"], third)
        self.assertEqual(third["cues"][0]["text"], self.SPEECH)

    def test_error_response_rejects_invalid_hints(self):
        for bad in (True, False, 1999, 20001, 6000.0, "6000", -1, 0):
            with self.assertRaises(WorkerError, msg=repr(bad)):
                error_response("native_context_required", "1", IDENTITY,
                               retry_window_ms=bad)
        hinted = error_response("native_context_required", "1", IDENTITY,
                                retry_window_ms=6000)
        self.assertEqual(hinted["retry_window_ms"], 6000)
        self.assertNotIn("retry_window_ms",
                         error_response("decoder_failed", "1", IDENTITY))




class ChunkPlanDecoder:
    """Decoder double driven by an explicit per-call decoded-ms plan."""

    def __init__(self, plan) -> None:
        self.plan = list(plan)
        self.calls: list[tuple[int, int]] = []

    def decode(self, position_ms: int, window_ms: int) -> bytes:
        index = len(self.calls)
        self.calls.append((position_ms, window_ms))
        if index >= len(self.plan):
            return b""                  # beyond the plan: the file ended
        return b"\x00\x01" * int(self.plan[index] * 16)


class FullFileNativeSessionTests(FakeWhisperCliFixture, unittest.TestCase):
    """Whole-file mode on the explicit whisper.cpp backend.

    The fake native CLI is re-invoked once per bounded chunk exactly like the
    real one; the decoder stays an injected double. Real native inference
    over the whole file remains HOLD (no owner CLI or model exists here).
    """

    IDENTITY = {
        "media": "18446744073709551615",
        "epoch": "42",
        "revision": "7",
        "generation": "9",
    }

    def setUp(self):
        super().setUp()
        self.stop = threading.Event()

    def session(self, decoder, source="auto"):
        backend = WhisperCppBackend(self.cli, self.model, stop=self.stop)
        return FullFileSession(backend, decoder, identity=self.IDENTITY,
                               source=source, stop=self.stop)

    def run_session(self, session):
        out = io.StringIO()
        session.run(out)
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def test_each_chunk_invokes_the_native_cli_and_maps_absolute_time(self):
        decoder = ChunkPlanDecoder([FULLFILE_CHUNK_MS, 5_000])
        lines = self.run_session(self.session(decoder))
        self.assertEqual(len(lines), 2)
        self.assertEqual([line["analyzed_start_ms"] for line in lines],
                         ["0", "20000"])
        self.assertEqual([line["analyzed_end_ms"] for line in lines],
                         ["20000", "25000"])
        self.assertEqual([line["eof"] for line in lines], [False, True])
        # The pinned native offsets 0..2780 ms per chunk, on absolute time.
        self.assertEqual([cue["start_ms"] for cue in lines[0]["cues"]], ["0"])
        self.assertEqual([cue["end_ms"] for cue in lines[0]["cues"]], ["2780"])
        self.assertEqual([cue["start_ms"] for cue in lines[1]["cues"]],
                         ["20000"])
        self.assertEqual([cue["end_ms"] for cue in lines[1]["cues"]],
                         ["22780"])
        self.assertEqual(lines[1]["cues"][0]["text"], "Hello there.")
        for line in lines:
            self.assertEqual(line["identity"], self.IDENTITY)
        # The pinned argv schema runs per chunk, CPU only, without a language
        # flag on the auto path, and every child is owned and reaped.
        self.assertIn("-ng", self.captured_argv)
        self.assertNotIn("-l", self.captured_argv)
        self.assertEqual(self.captured_argv[:4],
                         [self.cli, "-m", self.model, "-f"])
        self.assert_child_owned()
        # The backend's own temporary tree is gone after every chunk.
        self.assertFalse(os.path.exists(self.captured_base() + ".json"))
        self.assertTrue(os.path.exists(self.witness),
                        "a genuine temporary JSON file was created")

    def test_explicit_language_appends_l_per_chunk(self):
        lines = self.run_session(self.session(
            ChunkPlanDecoder([5_000]), source="de"))
        self.assertEqual(len(lines), 1)
        argv = self.captured_argv
        self.assertEqual(argv[argv.index("-l") + 1], "de")
        self.assertIn("-ng", argv)

    def test_oversize_native_json_is_rejected_and_terminal(self):
        self.mode = "oversize"
        lines = self.run_session(self.session(
            ChunkPlanDecoder([FULLFILE_CHUNK_MS] * 4)))
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["error"], "whisper_output")
        self.assertFalse(lines[0]["ok"])
        self.assert_child_owned()

    def test_cancel_reaps_the_in_flight_native_child(self):
        self.mode = "slow"              # the child never answers, then sleeps
        session = self.session(ChunkPlanDecoder([FULLFILE_CHUNK_MS] * 4))

        def canceller():
            time.sleep(0.3)
            self.stop.set()

        thread = threading.Thread(target=canceller, daemon=True)
        thread.start()
        started = time.monotonic()
        lines = self.run_session(session)
        elapsed = time.monotonic() - started
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(lines, [], "a cancelled pass emits nothing")
        self.assert_child_owned()
        # The owned child was reaped by the cancellation, never by its 120 s
        # native timeout: the whole pass stays far below that deadline.
        self.assertLess(elapsed, 10.0)


class FullFileNativeStartupTests(FakeWhisperCliFixture, unittest.TestCase):
    """Explicit native startup validation for the whole-file mode."""

    def test_full_file_requires_the_native_cli(self):
        code, lines = self.startup(
            ["--full", "--filepath", self.wav, "--model", self.model,
             "--identity", "1,2,3,4", "--backend", "whisper-cpp"])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_whisper_cli")

    def test_full_file_rejects_native_cuda_explicitly(self):
        code, lines = self.startup(
            ["--full", "--filepath", self.wav, "--model", self.model,
             "--identity", "1,2,3,4", "--backend", "whisper-cpp",
             "--whisper-cli", self.cli, "--device", "cuda"])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_device")


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not available")
class FullFileNativeFfmpegTests(FakeWhisperCliFixture, unittest.TestCase):
    """The shipped whole-file CLI end to end, native backend.

    Only the model binary stays synthetic: the real ffmpeg decodes the whole
    locally generated file in bounded chunks and the fake native CLI answers
    each chunk with the pinned JSON. A dispatching Popen wrapper sends a
    whisper.cpp argv to the fake child and every other argv (the real decode)
    to the real spawn.
    """

    def setUp(self):
        super().setUp()
        self.media = os.path.join(self.tmp.name, "tone.wav")
        frames = b"".join(
            (int(3000 * math.sin(i / 20.0)) & 0xFFFF).to_bytes(2, "little")
            for i in range(16000 * 25)
        )
        _write_wav(frames, self.media)
        whisper_child = worker.subprocess.Popen

        def dispatching_popen(argv, **kwargs):
            if "-oj" in argv or "-ojf" in argv:
                return whisper_child(argv, **kwargs)
            return REAL_POPEN(argv, **kwargs)

        patcher = mock.patch.object(worker.subprocess, "Popen",
                                    side_effect=dispatching_popen)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_whole_file_cli_streams_real_decode_and_native_cues(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main([
                "--full", "--filepath", self.media, "--model", self.model,
                "--identity", "18446744073709551615,42,7,9",
                "--backend", "whisper-cpp", "--whisper-cli", self.cli,
                "--ffmpeg", shutil.which("ffmpeg")])
        self.assertEqual(code, 0)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertEqual([line["analyzed_start_ms"] for line in lines],
                         ["0", "20000"])
        self.assertEqual([line["analyzed_end_ms"] for line in lines],
                         ["20000", "25000"])
        self.assertEqual([line["eof"] for line in lines], [False, True])
        self.assertEqual(lines[0]["cues"][0]["start_ms"], "0")
        self.assertEqual(lines[0]["cues"][0]["end_ms"], "2780")
        self.assertEqual(lines[1]["cues"][0]["start_ms"], "20000")
        self.assertEqual(lines[1]["cues"][0]["end_ms"], "22780")
        self.assertEqual(lines[1]["cues"][0]["text"], "Hello there.")
        for line in lines:
            self.assertEqual(set(line), RESPONSE_KEYS)
            self.assertEqual(line["identity"], {
                "media": "18446744073709551615", "epoch": "42",
                "revision": "7", "generation": "9"})
        self.assert_child_owned()


if __name__ == "__main__":
    unittest.main(verbosity=2)

# ---------------------------------------------------------------------------
# Word-level timing on the native whisper-cpp backend
# ---------------------------------------------------------------------------

def pinned_tokens():
    """The pinned CLI shape: text, offsets and its own display metadata."""
    return [
        {"timestamps": {"from": "00:00:00,000", "to": "00:00:00,760"},
         "offsets": {"from": 0, "to": 760}, "text": " Hello",
         "id": 843, "p": 0.99, "t_dtw": -1},
        {"timestamps": {"from": "00:00:00,760", "to": "00:00:00,900"},
         "offsets": {"from": 760, "to": 900}, "text": " there.",
         "id": 523, "p": 0.98, "t_dtw": -1},
        {"timestamps": {"from": "00:00:02,780", "to": "00:00:02,780"},
         "offsets": {"from": 2780, "to": 2780}, "text": " [_TT_1]",
         "id": 50913, "p": 0.1, "t_dtw": -1},
    ]


def native_word_analysis(cli, model, decoder, tokens):
    """One real native word-level run against the shipped worker code."""
    return Worker(WhisperCppBackend(cli, model, word_times=True), decoder,
                  word_times=True)


class NativeWordTimeFlagTests(FakeWhisperCliFixture, unittest.TestCase):
    """The explicit ``--word-times`` flag: native CPU full JSON."""

    def test_word_times_selects_full_json(self):
        segments = self.word_transcribe(pinned_tokens())
        argv = self.captured_argv
        self.assertEqual(argv,
                         [self.cli, "-m", self.model, "-f", self.wav,
                          "-ojf", "-of", argv[7], "-ng"])
        self.assertNotIn("-l", argv)              # source "auto" omits it
        self.assertEqual(segments[0][3], ((0.0, 0.76, " Hello"),
                                          (0.76, 0.9, " there."),
                                          (2.78, 2.78, " [_TT_1]")))
        self.assert_child_owned()

    def test_word_times_preserves_language_flag(self):
        self.word_transcribe(pinned_tokens(), language="de")
        argv = self.captured_argv
        self.assertEqual(argv[9:], ["-l", "de"])

    def test_no_word_times_means_no_cli_flag_and_no_tokens(self):
        segments = self.word_transcribe(None, word_times=False)
        self.assertEqual(self.captured_argv[:9],
                         [self.cli, "-m", self.model, "-f", self.wav,
                          "-oj", "-of", self.captured_argv[7], "-ng"])
        self.assertNotIn("--word-times", self.captured_argv)
        self.assertEqual(len(segments[0]), 3)

    def test_startup_rejects_word_times_on_the_default_backend(self):
        code, lines = self.startup([
            "--media", self.wav, "--model", os.path.join(self.tmp.name, "m"),
            "--word-times"])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_word_times")
        self.assertEqual(self.captured_argv, None,
                         "a rejected selection must never spawn the CLI")

    def test_startup_rejects_word_times_on_native_cuda(self):
        code, lines = self.startup([
            "--media", self.wav, "--model", self.model,
            "--backend", "whisper-cpp", "--whisper-cli", self.cli,
            "--word-times", "--device", "cuda"])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_device")
        self.assertEqual(self.captured_argv, None)

    def test_full_file_startup_rejects_word_times_on_the_default_backend(self):
        code, lines = self.startup([
            "--full", "--filepath", self.wav,
            "--model", os.path.join(self.tmp.name, "m"),
            "--identity", "1,2,3,4", "--word-times"])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_word_times")
        self.assertEqual(self.captured_argv, None)


class NativeWordTests(FakeWhisperCliFixture, unittest.TestCase):
    """Real child-process token output into bounded absolute media time."""

    def test_only_repairable_word_reports_get_a_window_hint(self):
        for word_end, text, error, hint in [
                (7000, "word", "bad_timestamps", None),
                (6000, "word", "native_context_required", 6000),
                (6000, "\ud800", "bad_text", None)]:
            with self.subTest(word_end=word_end, text=text):
                self.body = json.dumps({"transcription": [{
                    "offsets": {"from": 0, "to": 6000}, "text": "speech",
                    "tokens": [{"offsets": {"from": word_end - 500, "to": word_end},
                                "text": text}]}]})
                backend = WhisperCppBackend(self.cli, self.model, word_times=True)
                response = Worker(backend, StubDecoder(pcm=pcm_for(5.0)),
                                  word_times=True).handle_line(request())
                self.assertEqual(response["error"], error)
                self.assertEqual(response["cues"], [])
                if hint is None:
                    self.assertNotIn("retry_window_ms", response)
                else:
                    self.assertEqual(int(response["retry_window_ms"]), hint)

    def test_malformed_parsed_segment_never_publishes_or_requests_retry(self):
        class MalformedBackend(WhisperCppBackend):
            def _parse(self, path):
                for segment in super()._parse(path):
                    yield segment[:2] + extra

        for word_times, end_ms, extra in [
                (False, 1000, ()),
                (False, 6000, ("speech", ())),
                (True, 1000, ("speech", ((0.0, 0.5, "word"),), "extra"))]:
            with self.subTest(word_times=word_times, extra=extra):
                self.body = json.dumps({"transcription": [{
                    "offsets": {"from": 0, "to": end_ms}, "text": "speech"}]})
                backend = MalformedBackend(self.cli, self.model, word_times=word_times)
                response = Worker(backend, StubDecoder(pcm=pcm_for(5.0)),
                                  word_times=word_times).handle_line(request())
                self.assertEqual(response["error"], "bad_timestamps")
                self.assertNotIn("retry_window_ms", response)
                self.assertEqual(response["cues"], [])

    def run_lines(self, session):
        out = io.StringIO()
        session.run(out)
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def test_native_tokens_become_bounded_absolute_words(self):
        self.tokens = pinned_tokens()
        analysis = native_word_analysis(self.cli, self.model,
                                        StubDecoder(pcm=pcm_for(5.0)),
                                        self.tokens)
        response = analysis.handle_line(request(position_ms="10000",
                                                window_ms=5000))
        self.assertTrue(response["ok"], response)
        cue = response["cues"][0]
        self.assertEqual(cue["start_ms"], "10000")
        self.assertEqual(cue["end_ms"], "12780")
        self.assertEqual(cue["text"], "Hello there.")
        self.assertEqual(cue["words"], [
            {"start_ms": "10000", "end_ms": "10760", "text": "Hello"},
            {"start_ms": "10760", "end_ms": "10900", "text": "there."},
        ])
        self.assert_child_owned()

    def test_the_windows_word_data_never_breaks_the_cue_fields(self):
        self.tokens = [{"offsets": {"from": 100, "to": 600}, "text": " Hello",
                        "id": 1, "p": 0.5, "t_dtw": -1}]
        analysis = native_word_analysis(self.cli, self.model,
                                        StubDecoder(pcm=pcm_for(5.0)),
                                        self.tokens)
        first = analysis.handle_line(request(position_ms="10000",
                                             window_ms=5000))
        self.assertTrue(first["ok"], first)
        self.assertEqual([word["text"] for word in
                          first["cues"][0]["words"]], ["Hello"])
        # Missing tokens on a later request must fail closed.
        self.tokens = None
        second = analysis.handle_line(request(position_ms="15000",
                                             window_ms=5000))
        self.assertEqual(second["error"], "bad_timestamps")
        self.assertEqual(second["cues"], [])
        self.assert_child_owned()

    def test_a_word_outside_its_own_segment_is_refused(self):
        # A token past its own segment is a malformed word-level report; the
        # worker refuses it instead of clamping it into the window.
        self.tokens = [{"offsets": {"from": 9000, "to": 9100}, "text": " x",
                        "id": 1, "p": 0.5, "t_dtw": -1}]
        analysis = native_word_analysis(self.cli, self.model,
                                        StubDecoder(pcm=pcm_for(5.0)),
                                        self.tokens)
        response = analysis.handle_line(request(position_ms="10000",
                                                window_ms=5000))
        self.assertEqual(response["error"], "bad_timestamps")
        self.assertFalse(response["ok"])
        self.assert_child_owned()

    def test_a_malformed_token_entry_is_refused_by_the_backend(self):
        from worker import whisper_words
        cases = [
            {"offsets": {"from": 0, "to": 1000}, "text": " x",
             "tokens": "not a list"},
            {"offsets": {"from": 0, "to": 1000}, "text": " x",
             "tokens": ["not an object"]},
            {"offsets": {"from": 0, "to": 1000}, "text": " x",
             "tokens": [{"text": " x"}]},
            {"offsets": {"from": 0, "to": 1000}, "text": " x",
             "tokens": [{"offsets": {"from": True, "to": 10}, "text": " x"}]},
            {"offsets": {"from": 0, "to": 1000}, "text": " x",
             "tokens": [{"offsets": {"from": 0, "to": 10, "e": 1},
                         "text": " x"}]},
            {"offsets": {"from": 0, "to": 1000}, "text": " x",
             "tokens": [{"offsets": {"from": 0, "to": 10},
                         "text": 5, "id": 1, "p": 0.1, "t_dtw": -1}]},
            {"offsets": {"from": 0, "to": 1000}, "text": " x",
             "tokens": [{"offsets": {"from": 900, "to": 10}, "text": " x"}]},
            {"offsets": {"from": 0, "to": 1000}, "text": " x",
             "tokens": [{"offsets": {"from": 0, "to": 10}, "text": " x",
                         "unknown": 1}]},
        ]
        codes = ("bad_timestamps", "bad_text")
        for entry in cases:
            with self.subTest(entry=entry):
                with self.assertRaises(BackendError) as caught:
                    whisper_words(entry)
            self.assertIn(caught.exception.code, codes, entry)

    def test_missing_and_empty_token_lists_are_distinct(self):
        from worker import whisper_words
        with self.assertRaises(BackendError) as caught:
            whisper_words({"text": " x"})
        self.assertEqual(caught.exception.code, "bad_timestamps")
        self.assertEqual(whisper_words({"tokens": []}), ())
        # The CLI's own display metadata is the only extra key allowed.
        entry = {"offsets": {"from": 0, "to": 10}, "text": " x",
                 "tokens": [{"offsets": {"from": 0, "to": 500}, "text": " a",
                             "timestamps": {"from": "00:00:00,000",
                                            "to": "00:00:00,500"},
                             "id": 1, "p": 0.9, "t_dtw": -1}]}
        self.assertEqual(whisper_words(entry), ((0.0, 0.5, " a"),))

    def test_whole_file_native_word_timing_is_additive(self):
        self.tokens = [{"offsets": {"from": 1000, "to": 2000},
                        "text": " Hello", "id": 1, "p": 0.9, "t_dtw": -1}]
        session = FullFileSession(
            WhisperCppBackend(self.cli, self.model, word_times=True),
            ChunkPlanDecoder([5_000]),
            identity={"media": "1", "epoch": "2", "revision": "3",
                      "generation": "4"},
            word_times=True)
        lines = self.run_lines(session)
        self.assertEqual(len(lines), 1)
        cue = lines[0]["cues"][0]
        self.assertEqual(set(cue), {"start_ms", "end_ms", "text", "words"})
        self.assertEqual(cue["words"], [
            {"start_ms": "1000", "end_ms": "2000", "text": "Hello"}])
        self.assertEqual(cue["start_ms"], "0")
        self.assertEqual(cue["end_ms"], "2780")
        self.assertIn("-ojf", self.captured_argv)
        self.assert_child_owned()


if __name__ == "__main__":
    unittest.main(verbosity=2)
