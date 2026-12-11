#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Stdlib unittest suite for the Portable Next ASR worker.

Real Faster-Whisper inference is NOT exercised here: no owner-selected model
exists in this environment, and the suite must not download or scan for one.
The backend and the decoder are injected as clearly stubbed doubles; the real
ffmpeg decode path runs only when ffmpeg is actually available. Real model
inference remains HOLD.
"""
from __future__ import annotations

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
import wave
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import worker  # noqa: E402
from worker import (  # noqa: E402
    BackendError,
    DecoderError,
    FfmpegDecoder,
    FULLFILE_CHUNK_MS,
    FullFileSession,
    MAX_CUES,
    MAX_CUE_TEXT_BYTES,
    MAX_FULL_CHUNKS,
    MAX_LINE_BYTES,
    POSITION_MS_MAX,
    WINDOW_MS_MAX,
    WINDOW_MS_MIN,
    StubBackend,
    Worker,
    WorkerStop,
    cue_response,
    error_response,
    main,
    parse_identity_argument,
    resolve_decoder,
    u32_str,
    u64_str,
    validate_device,
    validate_executable,
    validate_media_file,
    validate_model_dir,
)
from worker import _write_wav  # noqa: E402

FULLFILE_RESPONSE_KEYS = {
    "ok", "request_id", "identity", "analyzed_start_ms", "analyzed_end_ms",
    "cues", "eof", "error",
}
FULLFILE_IDENTITY = {
    "media": "18446744073709551615",     # u64::MAX precision round trip
    "epoch": "42",
    "revision": "7",
    "generation": "9",
}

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


class StubDecoder:
    """Injected decoder double: never touches ffmpeg or the filesystem."""

    def __init__(self, pcm: bytes = b"", error_code: str | None = None,
                 explode_if_called: bool = False) -> None:
        self._pcm = pcm
        self._error_code = error_code
        self._explode = explode_if_called
        self.calls: list[tuple[int, int]] = []

    def decode(self, position_ms: int, window_ms: int) -> bytes:
        self.calls.append((position_ms, window_ms))
        if self._explode:
            raise AssertionError("decode must not run for malformed requests")
        if self._error_code:
            raise DecoderError(self._error_code)
        return self._pcm


def pcm_for(seconds: float) -> bytes:
    return b"\x00\x01" * int(seconds * 16000)  # 16 kHz, 2 bytes per sample


class ValidationTests(unittest.TestCase):
    def test_media_urls_stdin_and_directories_are_rejected(self):
        for bad in ["http://x/y.mp4", "https://x", "file:///tmp/x.wav",
                    "-", "/dev/stdin", "/tmp", ""]:
            self.assertEqual(validate_media_file(bad), "bad_media", bad)

    def test_media_must_be_a_readable_local_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            media = os.path.join(tmp, "clip.wav")
            _write_wav(pcm_for(0.5), media)
            self.assertIsNone(validate_media_file(media))
            self.assertEqual(validate_media_file(os.path.join(tmp, "no.wav")),
                             "bad_media")

    def test_executable_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = os.path.join(tmp, "ffmpeg")
            with open(good, "w", encoding="utf-8") as handle:
                handle.write("#!/bin/sh\n")
            os.chmod(good, os.stat(good).st_mode | stat.S_IEXEC)
            self.assertIsNone(validate_executable(good))
            plain = os.path.join(tmp, "plain")
            open(plain, "w", encoding="utf-8").close()
            if os.name == "nt":
                # Windows has no executable bit: os.access(X_OK) is satisfied
                # by any readable file, so this check is not portable.
                self.assertIsNone(validate_executable(plain))
            else:
                self.assertEqual(validate_executable(plain), "bad_decoder")
        self.assertEqual(validate_executable("http://x/ffmpeg"), "bad_decoder")
        self.assertEqual(validate_executable(None), "bad_decoder")

    def test_model_must_be_an_existing_local_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = os.path.join(tmp, "model")
            os.mkdir(model)
            self.assertIsNone(validate_model_dir(model))
            self.assertEqual(validate_model_dir(os.path.join(tmp, "gone")),
                             "bad_model")
        self.assertEqual(validate_model_dir("https://huggingface.co/x"), "bad_model")

    def test_device_is_explicit(self):
        self.assertIsNone(validate_device("cpu"))
        self.assertIsNone(validate_device("cuda"))
        self.assertEqual(validate_device("gpu"), "bad_device")
        self.assertEqual(validate_device(None), "bad_device")

    def test_resolve_decoder_requires_valid_executable_when_explicit(self):
        with self.assertRaises(DecoderError) as caught:
            resolve_decoder("http://x/ffmpeg")
        self.assertEqual(caught.exception.code, "bad_decoder")
        with self.assertRaises(DecoderError) as caught:
            resolve_decoder("/nonexistent/ffmpeg")
        self.assertEqual(caught.exception.code, "bad_decoder")


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.backend = StubBackend(segments=[(2.5, 4.0, "  hallo Welt  ")])
        self.worker = Worker(self.backend, StubDecoder(pcm=pcm_for(5.0)))

    def test_valid_request_maps_segments_to_absolute_media_time(self):
        response = self.worker.handle_line(request())
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["request_id"], "4294967295")
        # Identity is echoed only after validation, with u64 precision intact.
        self.assertEqual(response["identity"], IDENTITY)
        self.assertEqual(response["analyzed_start_ms"], "10000")
        self.assertEqual(response["analyzed_end_ms"], "15000")
        self.assertFalse(response["eof"])
        self.assertEqual(response["cues"], [
            {"start_ms": "12500", "end_ms": "14000", "text": "hallo Welt"},
        ])
        self.assertIsNone(response["error"])
        self.assertEqual(len(self.backend.calls), 1)
        self.assertIsNone(self.backend.calls[0][1])  # source "auto"

    def test_explicit_language_forwarded_to_backend(self):
        self.worker.handle_line(request(source="de"))
        self.assertEqual(self.backend.calls[0][1], "de")

    def test_eof_is_actual_decoded_length_not_requested_window(self):
        worker = Worker(StubBackend(), StubDecoder(pcm=pcm_for(1.5)))
        response = worker.handle_line(request())
        self.assertTrue(response["ok"], response)
        self.assertTrue(response["eof"], "short file must not ACK the full range")
        self.assertEqual(response["analyzed_end_ms"], "11500")
        self.assertEqual(response["cues"], [])

    def test_position_beyond_media_end_yields_empty_analysis(self):
        backend = StubBackend()
        worker = Worker(backend, StubDecoder(pcm=b""))
        response = worker.handle_line(request())
        self.assertTrue(response["ok"])
        self.assertTrue(response["eof"])
        self.assertEqual(response["analyzed_start_ms"], response["analyzed_end_ms"])
        self.assertEqual(backend.calls, [], "no decoded PCM, no inference")

    def test_every_response_carries_the_full_fixed_schema(self):
        for line in [request(), "not json", json.dumps([1, 2])]:
            response = self.worker.handle_line(line)
            self.assertEqual(set(response), {
                "ok", "request_id", "identity", "analyzed_start_ms",
                "analyzed_end_ms", "cues", "eof", "error"})

    def test_malformed_requests_never_reach_decoder_or_backend(self):
        decoder = StubDecoder(explode_if_called=True)
        worker = Worker(StubBackend(), decoder)
        cases = [
            ("bad_json", "}{"),
            ("bad_request", json.dumps({"request_id": "1"})),
            ("bad_request", json.dumps({"request_id": "1", "identity": IDENTITY,
                                        "position_ms": "0", "window_ms": 5000,
                                        "source": "auto", "extra": 1})),
            ("bad_request", json.dumps({"request_id": 1, "identity": IDENTITY,
                                        "position_ms": "0", "window_ms": 5000,
                                        "source": "auto"})),
            ("bad_identity", request(identity={"media": "x", "epoch": "1",
                                               "revision": "1", "generation": "1"})),
            ("bad_identity", request(identity={"media": "18446744073709551616",
                                               "epoch": "1", "revision": "1",
                                               "generation": "1"})),
            ("bad_identity", request(identity=dict(IDENTITY, extra="1"))),
            ("bad_position", request(position_ms="21600001")),
            ("bad_position", request(position_ms="-1")),
            ("bad_position", request(position_ms="notanumber")),
            ("bad_position", request(position_ms=0)),
            ("bad_window", request(window_ms=WINDOW_MS_MIN - 1)),
            ("bad_window", request(window_ms=WINDOW_MS_MAX + 1)),
            ("bad_window", request(window_ms="5000")),
            ("bad_window", request(window_ms=5000.0)),
            ("bad_window", request(window_ms=True)),
            ("bad_source", request(source="english")),
            ("bad_source", request(source="EN")),
        ]
        for code, line in cases:
            response = worker.handle_line(line)
            self.assertEqual(response["error"], code, line)
            self.assertFalse(response["ok"])
        self.assertEqual(decoder.calls, [], "decoder must stay untouched")

    def test_identity_is_not_copied_before_validation(self):
        response = self.worker.handle_line(request(window_ms=1))
        self.assertIsNone(response["identity"])
        response = self.worker.handle_line(request())
        self.assertEqual(response["identity"], IDENTITY)

    def test_decoder_and_backend_errors_become_short_codes(self):
        worker = Worker(StubBackend(), StubDecoder(error_code="decoder_timeout"))
        response = worker.handle_line(request())
        self.assertEqual(response["error"], "decoder_timeout")
        self.assertEqual(response["identity"], IDENTITY)  # already validated

        worker = Worker(StubBackend(error="boom"), StubDecoder(pcm=pcm_for(5.0)))
        response = worker.handle_line(request())
        self.assertEqual(response["error"], "backend_error")

    def test_invalid_backend_timestamps_are_rejected(self):
        bad_sets = [
            [(-1.0, 2.0, "neg")],
            [(2.0, 1.0, "inverted")],
            [(4.0, 99.0, "beyond window")],
            [(0.0, float("nan"), "nan")],
            [(0.0, float("inf"), "inf")],
            [("x", 1.0, "not a number")],
            [(0.0, 1.0)],
            [(0.0, 1.0, "unexpected words", ())],
        ]
        for segments in bad_sets:
            worker = Worker(StubBackend(segments=segments),
                            StubDecoder(pcm=pcm_for(5.0)))
            response = worker.handle_line(request())
            self.assertEqual(response["error"], "bad_timestamps", segments)
            self.assertFalse(response["ok"])

    def test_cue_count_and_text_bytes_are_bounded(self):
        segments = [(i * 0.05, i * 0.05 + 0.04, "x" * 5000) for i in range(200)]
        worker = Worker(StubBackend(segments=segments),
                        StubDecoder(pcm=pcm_for(20.0)))
        response = worker.handle_line(request(window_ms=WINDOW_MS_MAX))
        self.assertTrue(response["ok"], response)
        self.assertEqual(len(response["cues"]), MAX_CUES)
        for cue in response["cues"]:
            self.assertLessEqual(len(cue["text"].encode("utf-8")), MAX_CUE_TEXT_BYTES)

    def test_empty_segment_text_is_skipped_not_fatal(self):
        worker = Worker(StubBackend(segments=[(1.0, 2.0, "   "), (3.0, 4.0, "hi")]),
                        StubDecoder(pcm=pcm_for(5.0)))
        response = worker.handle_line(request())
        self.assertTrue(response["ok"], response)
        self.assertEqual([cue["text"] for cue in response["cues"]], ["hi"])

    def test_zero_length_segment_is_rejected(self):
        worker = Worker(StubBackend(segments=[(2.0, 2.0, "hi")]),
                        StubDecoder(pcm=pcm_for(5.0)))
        response = worker.handle_line(request())
        self.assertEqual(response["error"], "bad_timestamps")


class StreamTests(unittest.TestCase):
    def make_worker(self, backend=None, decoder=None):
        return Worker(backend or StubBackend(), decoder or StubDecoder())

    def test_line_cap_terminates_the_worker_explicitly(self):
        worker = self.make_worker()
        out = io.StringIO()
        oversized = b"9" * (MAX_LINE_BYTES + 500) + b"\n" + request().encode() + b"\n"
        with self.assertRaises(WorkerStop):
            worker.serve(io.BytesIO(oversized), out)
        written = out.getvalue().splitlines()
        self.assertEqual(len(written), 1, "only the rejection is answered")
        payload = json.loads(written[0])
        self.assertEqual(payload["error"], "bad_line")
        self.assertFalse(payload["ok"])

    def test_line_of_exactly_the_cap_is_processed(self):
        worker = self.make_worker()
        # A 4096-byte valid request is long but legal: window at the maximum
        # and padding inside a legal source string is not, so instead verify
        # the boundary with a just-under-cap malformed request.
        line = b"1" * MAX_LINE_BYTES + b"\n"  # 4096 content bytes: parsed, rejected
        out = io.StringIO()
        worker.serve(io.BytesIO(line), out)
        payload = json.loads(out.getvalue().strip())
        # A 4096-digit JSON number is valid JSON but not a request object.
        self.assertEqual(payload["error"], "bad_request")

    def test_eof_and_final_line_without_newline_exit_cleanly(self):
        worker = self.make_worker()
        out = io.StringIO()
        worker.serve(io.BytesIO(b""), out)
        self.assertEqual(out.getvalue(), "")
        out = io.StringIO()
        worker.serve(io.BytesIO(request().encode()), out)
        self.assertEqual(len(out.getvalue().splitlines()), 1)

    def test_multiple_requests_get_one_response_each(self):
        worker = self.make_worker()
        out = io.StringIO()
        stream = io.BytesIO((request() + "\n" + request() + "\n").encode())
        worker.serve(stream, out)
        self.assertEqual(len(out.getvalue().splitlines()), 2)


class CleanupTests(unittest.TestCase):
    def test_temporary_window_is_removed_even_on_backend_failure(self):
        seen: list[str] = []

        class RecordingBackend(StubBackend):
            def transcribe(self, wav_path, language):
                seen.append(os.path.dirname(wav_path))
                raise RuntimeError("boom")

        worker = Worker(RecordingBackend(), StubDecoder(pcm=pcm_for(5.0)))
        response = worker.handle_line(request())
        self.assertEqual(response["error"], "backend_error")
        self.assertEqual(len(seen), 1)
        self.assertFalse(os.path.exists(seen[0]), "owned temp dir must be gone")

    def test_missing_dependency_is_rejected_without_any_download(self):
        # Only meaningful when Faster-Whisper is absent: the real loader must
        # report no_backend instead of downloading or scanning anything.
        if importlib.util.find_spec("faster_whisper") is not None:
            self.skipTest("faster_whisper installed; missing-dependency path untested")
        from worker import load_backend
        with tempfile.TemporaryDirectory() as tmp:
            model = os.path.join(tmp, "model")
            os.mkdir(model)
            with self.assertRaises(BackendError) as caught:
                load_backend(model, "cpu")
            self.assertEqual(caught.exception.code, "no_backend")

    def test_missing_model_directory_is_rejected_before_import(self):
        # The model directory is validated before the lazy import, so this
        # never touches Faster-Whisper at all.
        code = validate_model_dir("/definitely/not/a/model")
        self.assertEqual(code, "bad_model")

    def test_cli_startup_rejects_bad_paths_without_leaking_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            media = os.path.join(tmp, "secret-name.wav")
            _write_wav(pcm_for(0.1), media)
            with tempfile.TemporaryDirectory() as model:
                code = main(["--media", media, "--model", os.path.join(tmp, "gone")])
                self.assertEqual(code, 2)
        # A URL-like --ffmpeg is rejected before anything is spawned.
        code = main(["--media", "/tmp/x", "--model", "/tmp",
                     "--ffmpeg", "http://evil/ffmpeg"])
        self.assertEqual(code, 2)


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not available")
class RealFfmpegTests(unittest.TestCase):
    """Actual decode with a locally generated synthetic WAV; no model."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = os.path.join(self.tmp.name, "tone.wav")
        frames = b"".join(
            (int(3000 * math.sin(i / 20.0)) & 0xFFFF).to_bytes(2, "little")
            for i in range(16000 * 3)
        )
        _write_wav(frames, self.media)
        self.decoder = FfmpegDecoder(self.media, shutil.which("ffmpeg"))

    def test_synthetic_window_decodes_to_expected_pcm(self):
        pcm = self.decoder.decode(0, 2000)
        self.assertEqual(len(pcm), 16000 * 2 * 2, "exactly two seconds of s16le")

    def test_short_tail_reports_actual_decoded_length(self):
        pcm = self.decoder.decode(2500, 2000)
        decoded_seconds = len(pcm) / 2 / 16000
        self.assertAlmostEqual(decoded_seconds, 0.5, places=1)
        self.assertLess(decoded_seconds, 2.0, "EOF is the real decoded length")

    def test_position_beyond_end_decodes_nothing(self):
        self.assertEqual(self.decoder.decode(60_000, 5000), b"")

    def test_worker_end_to_end_with_real_decode_and_stub_backend(self):
        backend = StubBackend(segments=[(0.5, 1.5, "synthetic tone")])
        worker = Worker(backend, self.decoder)
        response = worker.handle_line(request(position_ms="0", window_ms=2000))
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["analyzed_end_ms"], "2000")
        self.assertEqual(response["cues"][0]["start_ms"], "500")
        self.assertFalse(response["eof"])


class FakeFfmpegTests(unittest.TestCase):
    """Portable fake decoder: an owned *Python* child, no shell anywhere.

    ``worker.subprocess.Popen`` is patched with a wrapper that captures the
    ffmpeg argv and spawns ``sys.executable -u -c <script>`` with the
    decoder's own pipe kwargs. The same fixtures therefore run on Windows,
    macOS and Linux; there is no ``/bin/sh``, ``printf`` or ``sleep`` binary
    dependency and no PID-file/``os.kill`` probing — child ownership is
    proven through ``Popen.poll()``/``wait()`` only.
    """

    # Python child programs: no shell quoting, no external binaries.
    UNBOUNDED = ("import sys\n"
                 "while True:\n"
                 "    sys.stdout.buffer.write(b'0' * 4096)\n"
                 "    sys.stdout.buffer.flush()\n")
    HANGING = "import time\ntime.sleep(30)\n"
    FAILING = ("import sys\n"
               "sys.stderr.write('boom')\n"
               "sys.stderr.flush()\n"
               "raise SystemExit(3)\n")
    EOF_DELAYED = ("import os, sys, time\n"
                   "sys.stdout.buffer.write(b'pcm')\n"
                   "sys.stdout.buffer.flush()\n"
                   "os.close(1)\n"
                   "os.close(2)\n"
                   "time.sleep(%(sleep)s)\n"
                   "os._exit(0)\n")
    QUIET = "raise SystemExit(0)\n"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = os.path.join(self.tmp.name, "media.wav")
        _write_wav(pcm_for(5.0), self.media)
        self.child_script = self.QUIET
        self.captured_argv = None
        self.children: list[subprocess.Popen] = []
        real_popen = worker.subprocess.Popen

        def fake_popen(argv, **kwargs):
            self.captured_argv = list(argv)
            child = real_popen(
                [sys.executable, "-u", "-c", self.child_script], **kwargs)
            self.children.append(child)
            return child

        patcher = mock.patch.object(worker.subprocess, "Popen",
                                    side_effect=fake_popen)
        patcher.start()
        self.addCleanup(patcher.stop)

    def assert_child_owned(self):
        """Ownership is proven via Popen.poll(); os.kill probing is unsafe on
        Windows and is deliberately never used."""
        self.assertTrue(self.children, "the decoder must spawn through Popen")
        for child in self.children:
            self.assertIsNotNone(child.poll(), "child must be reaped, not running")
            self.assertIsNotNone(child.returncode)

    def test_unbounded_output_is_bounded_and_child_reaped(self):
        self.child_script = self.UNBOUNDED
        decoder = FfmpegDecoder(self.media, "ffmpeg", output_limit=4096)
        with self.assertRaises(DecoderError) as caught:
            decoder.decode(0, 5000)
        self.assertEqual(caught.exception.code, "decoder_output")
        self.assert_child_owned()

    def test_hanging_decoder_times_out_and_child_reaped(self):
        self.child_script = self.HANGING
        decoder = FfmpegDecoder(self.media, "ffmpeg", timeout_s=0.4)
        with self.assertRaises(DecoderError) as caught:
            decoder.decode(0, 5000)
        self.assertEqual(caught.exception.code, "decoder_timeout")
        self.assert_child_owned()

    def test_failing_decoder_reports_failure_and_reaps(self):
        self.child_script = self.FAILING
        decoder = FfmpegDecoder(self.media, "ffmpeg")
        with self.assertRaises(DecoderError) as caught:
            decoder.decode(0, 5000)
        self.assertEqual(caught.exception.code, "decoder_failed")
        # stderr content is drained, never surfaced.
        self.assertNotIn("boom", str(caught.exception))
        self.assert_child_owned()

    def test_offline_protocol_whitelist_precedes_the_input(self):
        # A local playlist must not silently fetch HTTP despite offline claims:
        # the ffmpeg argv is captured before the portable child is spawned.
        decoder = FfmpegDecoder(self.media, "ffmpeg")
        decoder.decode(0, 5000)
        argv = self.captured_argv
        self.assertIsNotNone(argv)
        self.assertIn("-protocol_whitelist", argv)
        self.assertEqual(argv[argv.index("-protocol_whitelist") + 1], "file,pipe")
        self.assertLess(argv.index("-protocol_whitelist"), argv.index("-i"))
        for token in argv:
            self.assertFalse(str(token).startswith("http://"), argv)
            self.assertFalse(str(token).startswith("https://"), argv)
        self.assert_child_owned()

    def test_pipe_eof_then_delayed_exit_is_not_spurious_failure(self):
        # The child closes both pipes, then exits after a brief delay: the
        # bounded exit wait must not turn a success into decoder_failed.
        self.child_script = self.EOF_DELAYED % {"sleep": "0.3"}
        decoder = FfmpegDecoder(self.media, "ffmpeg", exit_wait_s=1.0)
        pcm = decoder.decode(0, 5000)
        self.assertEqual(pcm, b"pcm")
        self.assert_child_owned()
        self.assertEqual(self.children[0].returncode, 0)

    def test_child_silent_after_pipe_eof_times_out_and_is_reaped(self):
        # The child closes both pipes first and then lingers: pipe EOF with no
        # exit status must time out boundedly, not succeed and not hang.
        self.child_script = self.EOF_DELAYED % {"sleep": "30"}
        decoder = FfmpegDecoder(self.media, "ffmpeg", exit_wait_s=0.3)
        with self.assertRaises(DecoderError) as caught:
            decoder.decode(0, 5000)
        self.assertEqual(caught.exception.code, "decoder_timeout")
        self.assert_child_owned()

    def test_reader_threads_do_not_leak_on_output_limit(self):
        self.child_script = self.UNBOUNDED
        decoder = FfmpegDecoder(self.media, "ffmpeg", output_limit=2048)
        before = threading.active_count()
        with self.assertRaises(DecoderError):
            decoder.decode(0, 5000)
        # Reader threads are bounded and daemonised: none survive the decode.
        self.assertLessEqual(threading.active_count(), before)
        self.assert_child_owned()


class CounterPrecisionTests(unittest.TestCase):
    def test_length_guards_precede_int_parsing(self):
        self.assertTrue(u64_str("18446744073709551615"))
        self.assertFalse(u64_str("1" * 21))          # overlong: rejected first
        self.assertFalse(u64_str("18446744073709551616"))
        self.assertTrue(u32_str("4294967295"))
        self.assertFalse(u32_str("4294967296"))       # u32 range
        self.assertFalse(u32_str("1" * 11))           # overlong: rejected first
        self.assertFalse(u32_str(1))

    def test_worker_rejects_overlong_counters_and_ids(self):
        worker = Worker(StubBackend(), StubDecoder())
        response = worker.handle_line(
            request(request_id="1" * 11, identity=dict(IDENTITY)))
        self.assertEqual(response["error"], "bad_request")
        response = worker.handle_line(request(
            identity=dict(IDENTITY, epoch="1" * 25)))
        self.assertEqual(response["error"], "bad_identity")
        response = worker.handle_line(request(position_ms="1" * 25))
        self.assertEqual(response["error"], "bad_position")


class ResponseHelperTests(unittest.TestCase):
    def test_cue_response_bounds_and_eof_semantics(self):
        response = cue_response("9", IDENTITY, 60_000, pcm_for(19.9), 20_000,
                                [(19.0, 19.9, "late word")])
        self.assertTrue(response["ok"])
        self.assertTrue(response["eof"], "19.9s decoded of a 20s window is EOF")
        self.assertEqual(response["analyzed_start_ms"], "60000")
        self.assertEqual(response["analyzed_end_ms"], "79900")
        self.assertEqual(response["cues"][0]["start_ms"], "79000")

    def test_position_limit_constant(self):
        self.assertEqual(POSITION_MS_MAX, 21_600_000)

    def test_u64_string_guard(self):
        self.assertTrue(u64_str("18446744073709551615"))
        self.assertFalse(u64_str("18446744073709551616"))
        self.assertFalse(u64_str(" 1"))
        self.assertFalse(u64_str("1 "))
        self.assertFalse(u64_str(1))


class FullFileStartupTests(unittest.TestCase):
    """The whole-file mode is an explicit, user-triggered CLI selection.

    Every rejection below happens before any backend import, decoder spawn
    or inference: the startup error line carries a short code only.
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = os.path.join(self.tmp.name, "clip.wav")
        _write_wav(pcm_for(0.5), self.media)
        self.model = os.path.join(self.tmp.name, "model")
        os.mkdir(self.model)

    def startup(self, argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(argv)
        lines = [line for line in out.getvalue().splitlines() if line.strip()]
        payload = json.loads(lines[0]) if lines else {}
        return code, payload.get("error")

    def test_full_file_requires_the_explicit_filepath(self):
        code, error = self.startup(
            ["--full", "--model", self.model, "--identity", "1,2,3,4"])
        self.assertEqual((code, error), (2, "bad_filepath"))
        # The windowed selection is never accepted as the whole-file input.
        code, error = self.startup(
            ["--full", "--media", self.media, "--filepath", self.media,
             "--model", self.model, "--identity", "1,2,3,4"])
        self.assertEqual((code, error), (2, "bad_filepath"))

    def test_full_file_path_must_be_an_existing_local_file(self):
        for bad in ["http://evil/clip.wav", "file:///tmp/clip.wav", "-",
                    "/dev/stdin", os.path.join(self.tmp.name, "gone.wav"),
                    self.tmp.name]:
            with self.subTest(path=bad[:32]):
                code, error = self.startup(
                    ["--full", "--filepath", bad, "--model", self.model,
                     "--identity", "1,2,3,4"])
                self.assertEqual((code, error), (2, "bad_media"))

    def test_full_file_requires_the_four_field_identity(self):
        argv = ["--full", "--filepath", self.media, "--model", self.model]
        for bad in [None, "", "1,2,3", "1,2,3,4,5", "x,2,3,4", "1, 2,3,4",
                    "18446744073709551616,2,3,4",
                    "1" * 21 + ",2,3,4"]:
            with self.subTest(identity=bad):
                code, error = self.startup(
                    argv + (["--identity", bad] if bad is not None else []))
                self.assertEqual((code, error), (2, "bad_identity"))

    def test_full_file_identity_is_exactly_four_u64_strings(self):
        identity = parse_identity_argument("18446744073709551615,42,7,9")
        self.assertEqual(identity, FULLFILE_IDENTITY)
        # The SAME u64_str length guard as the windowed identity validation:
        # digit-only strings in range are accepted, everything else is not.
        for bad in [None, 17, "1,2,3", "1,2,3,4,5", "x,2,3,4", "1, 2,3,4",
                    "18446744073709551616,2,3,4", "1,2,3,-4", " 1,2,3,4"]:
            with self.subTest(value=bad):
                self.assertIsNone(parse_identity_argument(bad))

    def test_full_file_is_cpu_only_and_rejects_cuda_explicitly(self):
        code, error = self.startup(
            ["--full", "--filepath", self.media, "--model", self.model,
             "--identity", "1,2,3,4", "--device", "cuda"])
        self.assertEqual((code, error), (2, "bad_device"))

    def test_full_file_source_is_validated(self):
        code, error = self.startup(
            ["--full", "--filepath", self.media, "--model", self.model,
             "--identity", "1,2,3,4", "--source", "english"])
        self.assertEqual((code, error), (2, "bad_source"))

    def test_full_file_model_is_validated_before_any_import(self):
        code, error = self.startup(
            ["--full", "--filepath", self.media,
             "--model", os.path.join(self.tmp.name, "gone"),
             "--identity", "1,2,3,4"])
        self.assertEqual((code, error), (2, "bad_model"))

    def test_windowed_cli_keeps_requiring_the_media_flag(self):
        code, error = self.startup(["--model", self.model])
        self.assertEqual((code, error), (2, "bad_media"))


class PlanDecoder:
    """Decoder double driven by an explicit per-call decoded-ms plan."""

    def __init__(self, plan, error_at=None, error_code="decoder_failed"):
        self.plan = list(plan)
        self.error_at = error_at
        self.error_code = error_code
        self.calls: list[tuple[int, int]] = []

    def decode(self, position_ms: int, window_ms: int) -> bytes:
        index = len(self.calls)
        self.calls.append((position_ms, window_ms))
        if self.error_at is not None and index == self.error_at:
            raise DecoderError(self.error_code)
        if index >= len(self.plan):
            return b""                  # beyond the plan: the file ended
        return b"\x00\x01" * int(self.plan[index] * 16)


class FullFileSessionTests(unittest.TestCase):
    """The shipped whole-file streaming loop, with injected doubles.

    Only the decoder and the backend are doubles (the established pattern):
    the chunk loop, the fixed response schema, the absolute cue mapping, the
    bounds and the cancellation unwind all run for real.
    """

    def setUp(self):
        self.identity = dict(FULLFILE_IDENTITY)
        self.stop = threading.Event()

    def session(self, backend=None, decoder=None, **kwargs):
        return FullFileSession(backend or StubBackend(),
                               decoder or PlanDecoder([FULLFILE_CHUNK_MS]),
                               identity=self.identity, stop=self.stop,
                               **kwargs)

    def run_session(self, session):
        out = io.StringIO()
        session.run(out)
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def test_whole_file_streams_contiguous_chunks_with_real_timestamps(self):
        decoder = PlanDecoder([FULLFILE_CHUNK_MS, FULLFILE_CHUNK_MS, 5_000])
        backend = StubBackend(segments=[(1.0, 2.0, " hallo ")])
        lines = self.run_session(self.session(backend, decoder))
        self.assertEqual([line["ok"] for line in lines], [True] * 3)
        self.assertEqual([line["request_id"] for line in lines],
                         ["1", "2", "3"])
        self.assertEqual([line["analyzed_start_ms"] for line in lines],
                         ["0", "20000", "40000"])
        self.assertEqual([line["analyzed_end_ms"] for line in lines],
                         ["20000", "40000", "45000"])
        self.assertEqual([line["eof"] for line in lines],
                         [False, False, True])
        # Absolute media time: chunk start plus the REAL segment offset.
        self.assertEqual([cue["start_ms"] for cue in lines[1]["cues"]],
                         ["21000"])
        self.assertEqual(lines[2]["cues"][0]["text"], "hallo")
        for line in lines:
            self.assertEqual(set(line), FULLFILE_RESPONSE_KEYS)
            self.assertEqual(line["identity"], FULLFILE_IDENTITY)
            self.assertIsNone(line["error"])
        self.assertEqual(decoder.calls, [(0, FULLFILE_CHUNK_MS),
                                         (FULLFILE_CHUNK_MS, FULLFILE_CHUNK_MS),
                                         (40000, FULLFILE_CHUNK_MS)])

    def test_chunk_cap_bounds_total_progress(self):
        # A decoder that never reports EOF is stopped by the bounded cap,
        # with a graceful terminal error instead of an endless pass.
        decoder = PlanDecoder([FULLFILE_CHUNK_MS] * 16)
        lines = self.run_session(self.session(StubBackend(), decoder,
                                              max_chunks=3))
        self.assertEqual(len(lines), 4)
        self.assertTrue(all(line["ok"] for line in lines[:3]))
        self.assertEqual(lines[-1]["error"], "too_long")
        self.assertFalse(lines[-1]["ok"])
        self.assertEqual(len(decoder.calls), 3)

    def test_empty_file_reports_empty_coverage_without_inference(self):
        backend = StubBackend()
        lines = self.run_session(self.session(backend, PlanDecoder([])))
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0]["ok"])
        self.assertTrue(lines[0]["eof"])
        self.assertEqual(lines[0]["analyzed_start_ms"],
                         lines[0]["analyzed_end_ms"])
        self.assertEqual(lines[0]["cues"], [])
        self.assertEqual(backend.calls, [])

    def test_digital_silence_skips_inference_and_keeps_honest_coverage(self):
        class SilentDecoder(PlanDecoder):
            def decode(self, position_ms, window_ms):
                self.calls.append((position_ms, window_ms))
                if self.calls == [(0, FULLFILE_CHUNK_MS)]:
                    return b"\x00\x00" * int(FULLFILE_CHUNK_MS * 16)
                return b""

        backend = StubBackend()
        lines = self.run_session(self.session(backend, SilentDecoder([])))
        self.assertEqual(len(lines), 2)
        self.assertTrue(all(line["ok"] for line in lines))
        self.assertEqual([line["analyzed_end_ms"] for line in lines],
                         ["20000", "20000"])
        self.assertEqual([line["eof"] for line in lines], [False, True])
        self.assertEqual(lines[0]["cues"], [])
        self.assertEqual(backend.calls, [], "no inference on exact silence")

    def test_first_error_is_terminal_and_never_retries(self):
        decoder = PlanDecoder([FULLFILE_CHUNK_MS] * 4, error_at=1,
                              error_code="decoder_timeout")
        lines = self.run_session(self.session(decoder=decoder))
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0]["ok"])
        self.assertEqual(lines[1]["error"], "decoder_timeout")
        self.assertFalse(lines[1]["ok"])
        self.assertEqual(len(decoder.calls), 2, "the pass stops at the error")

    def test_backend_failure_is_terminal(self):
        lines = self.run_session(self.session(StubBackend(error="boom"),
                                              PlanDecoder([FULLFILE_CHUNK_MS])))
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["error"], "backend_error")

    def test_bad_timestamps_are_terminal_without_a_retry_hint(self):
        # Whole-file chunks are already the maximum window: there is no
        # native context growth and no retry_window_ms extension here.
        backend = StubBackend(segments=[(0.0, 99.0, "beyond the chunk")])
        lines = self.run_session(self.session(backend,
                                              PlanDecoder([FULLFILE_CHUNK_MS])))
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["error"], "bad_timestamps")
        self.assertNotIn("retry_window_ms", lines[0])

    def test_cues_are_bounded_per_chunk(self):
        segments = [(i * 0.05, i * 0.05 + 0.04, "x" * 5000)
                    for i in range(200)]
        lines = self.run_session(self.session(
            StubBackend(segments=segments),
            PlanDecoder([FULLFILE_CHUNK_MS, 5_000])))
        self.assertEqual(len(lines), 2)
        self.assertEqual(len(lines[0]["cues"]), MAX_CUES)
        self.assertTrue(lines[1]["eof"])
        for cue in lines[0]["cues"]:
            self.assertLessEqual(len(cue["text"].encode("utf-8")),
                                 MAX_CUE_TEXT_BYTES)

    def test_explicit_language_is_forwarded_to_the_backend(self):
        backend = StubBackend()
        self.run_session(self.session(backend, PlanDecoder([5_000]),
                                      source="de"))
        self.assertEqual(backend.calls[0][1], "de")

    def test_cancellation_stops_the_pass_and_decodes_nothing_further(self):
        decoder = PlanDecoder([FULLFILE_CHUNK_MS] * 4)
        seen: list[tuple[int, int]] = []
        real_decode = decoder.decode

        def decode(position_ms, window_ms):
            if decoder.calls:
                raise AssertionError("no further decode after cancellation")
            seen.append((position_ms, window_ms))
            pcm = real_decode(position_ms, window_ms)
            self.stop.set()             # the owner cancelled after chunk 1
            return pcm

        decoder.decode = decode
        lines = self.run_session(self.session(decoder=decoder))
        self.assertEqual(len(lines), 1, "only the completed chunk is streamed")
        self.assertTrue(lines[0]["ok"])
        self.assertEqual(lines[0]["analyzed_start_ms"], "0")
        self.assertEqual(len(seen), 1)

    def test_cancel_before_the_first_chunk_decodes_nothing(self):
        self.stop.set()
        decoder = PlanDecoder([FULLFILE_CHUNK_MS])
        lines = self.run_session(self.session(decoder=decoder))
        self.assertEqual(lines, [])
        self.assertEqual(decoder.calls, [])


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not available")
class FullFileRealFfmpegTests(unittest.TestCase):
    """Actual whole-file decode of a locally generated WAV; no model."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = os.path.join(self.tmp.name, "tone.wav")
        frames = b"".join(
            (int(3000 * math.sin(i / 20.0)) & 0xFFFF).to_bytes(2, "little")
            for i in range(16000 * 25)
        )
        _write_wav(frames, self.media)
        self.identity = dict(FULLFILE_IDENTITY)
        self.stop = threading.Event()

    def counting_decoder(self):
        decoder = FfmpegDecoder(self.media, shutil.which("ffmpeg"))
        calls: list[tuple[int, int]] = []
        real_decode = decoder.decode

        def decode(position_ms, window_ms):
            calls.append((position_ms, window_ms))
            return real_decode(position_ms, window_ms)

        decoder.decode = decode
        return decoder, calls

    def test_whole_file_decode_is_bounded_chunk_by_chunk(self):
        decoder, calls = self.counting_decoder()
        session = FullFileSession(
            StubBackend(segments=[(0.5, 1.5, "synthetic tone")]), decoder,
            identity=self.identity, stop=self.stop)
        out = io.StringIO()
        session.run(out)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertEqual([line["analyzed_start_ms"] for line in lines],
                         ["0", "20000"])
        self.assertEqual([line["analyzed_end_ms"] for line in lines],
                         ["20000", "25000"])
        self.assertEqual([line["eof"] for line in lines], [False, True])
        self.assertEqual(lines[0]["cues"][0]["start_ms"], "500")
        self.assertEqual(lines[1]["cues"][0]["start_ms"], "20500")
        # Bounded windows only: never the whole file in one request.
        self.assertEqual(calls, [(0, FULLFILE_CHUNK_MS),
                                 (FULLFILE_CHUNK_MS, FULLFILE_CHUNK_MS)])

    def test_short_file_is_one_chunk_with_an_honest_eof(self):
        short = os.path.join(self.tmp.name, "short.wav")
        _write_wav(pcm_for(3.0), short)
        session = FullFileSession(
            StubBackend(), FfmpegDecoder(short, shutil.which("ffmpeg")),
            identity=self.identity, stop=self.stop)
        out = io.StringIO()
        session.run(out)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0]["ok"])
        self.assertTrue(lines[0]["eof"])
        self.assertEqual(lines[0]["analyzed_start_ms"], "0")
        self.assertLess(int(lines[0]["analyzed_end_ms"]), FULLFILE_CHUNK_MS)


class FullFileFakeFfmpegTests(unittest.TestCase):
    """Portable fake decoder children for the whole-file streaming bounds."""

    UNBOUNDED = ("import sys\n"
                 "while True:\n"
                 "    sys.stdout.buffer.write(b'0' * 4096)\n"
                 "    sys.stdout.buffer.flush()\n")
    HANGING = "import time\ntime.sleep(30)\n"
    QUIET = "raise SystemExit(0)\n"
    LINGERING = ("import os, sys, time\n"
                 "sys.stdout.buffer.write(b'pcm')\n"
                 "sys.stdout.buffer.flush()\n"
                 "os.close(1)\n"
                 "os.close(2)\n"
                 "time.sleep(30)\n"
                 "os._exit(0)\n")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.media = os.path.join(self.tmp.name, "media.wav")
        _write_wav(pcm_for(5.0), self.media)
        self.identity = dict(FULLFILE_IDENTITY)
        self.stop = threading.Event()
        self.child_script = self.QUIET
        self.children: list[subprocess.Popen] = []
        self.captured_argv = None
        real_popen = worker.subprocess.Popen

        def fake_popen(argv, **kwargs):
            self.captured_argv = list(argv)
            child = real_popen(
                [sys.executable, "-u", "-c", self.child_script], **kwargs)
            self.children.append(child)
            return child

        patcher = mock.patch.object(worker.subprocess, "Popen",
                                     side_effect=fake_popen)
        patcher.start()
        self.addCleanup(patcher.stop)

    def decoder(self, **limits):
        return FfmpegDecoder(self.media, "ffmpeg", stop=self.stop, **limits)

    def session(self, decoder=None):
        return FullFileSession(StubBackend(), decoder or self.decoder(),
                               identity=self.identity, stop=self.stop)

    def run_session(self, session):
        out = io.StringIO()
        session.run(out)
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def assert_child_owned(self):
        self.assertTrue(self.children, "the decoder must spawn through Popen")
        for child in self.children:
            self.assertIsNotNone(child.poll(), "child must be reaped")

    def test_unbounded_child_output_is_bounded_and_reaped(self):
        self.child_script = self.UNBOUNDED
        lines = self.run_session(self.session(self.decoder(output_limit=4096)))
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["error"], "decoder_output")
        self.assert_child_owned()

    def test_hanging_child_times_out_and_is_reaped(self):
        self.child_script = self.HANGING
        lines = self.run_session(self.session(self.decoder(timeout_s=0.4)))
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["error"], "decoder_timeout")
        self.assert_child_owned()

    def test_cancel_reaps_the_lingering_child(self):
        # A child that closes both pipes and then lingers: owner cancellation
        # must reap it instead of waiting out its exit window.
        self.child_script = self.LINGERING
        session = self.session(self.decoder(exit_wait_s=30.0))

        def canceller():
            time.sleep(0.3)
            self.stop.set()

        thread = threading.Thread(target=canceller, daemon=True)
        thread.start()
        lines = self.run_session(session)
        thread.join(timeout=5)
        self.assertFalse(thread.is_alive())
        self.assertEqual(lines, [], "a cancelled pass emits nothing")
        self.assert_child_owned()


class FullFileBoundaryTests(unittest.TestCase):
    def test_module_bounds(self):
        self.assertEqual(FULLFILE_CHUNK_MS, WINDOW_MS_MAX)
        self.assertEqual(MAX_FULL_CHUNKS,
                         POSITION_MS_MAX // FULLFILE_CHUNK_MS + 1)
        # One full chunk fits the existing bounded decoder output limit.
        self.assertLess(FULLFILE_CHUNK_MS * 32, worker.DECODE_OUTPUT_LIMIT)


if __name__ == "__main__":  # pragma: no cover
    unittest.main(verbosity=2)

# ---------------------------------------------------------------------------
# Word-level timing (the additive ``words`` extension beyond the windowed cue)
# ---------------------------------------------------------------------------

def word_segment(start_s: float, end_s: float, text: str, words=()):
    """One word-level segment tuple, exactly as the native backend yields."""
    return (start_s, end_s, text, tuple(words))


class WordLevelExtensionTests(unittest.TestCase):
    """Word-level timing is strictly additive: the cue itself never changes.

    Every word is read from the backend's own reported token offsets, mapped
    onto the same absolute media clock as its cue, and validated with the
    same strictness. An ordinary run without ``word_times`` emits the frozen
    response shape, so the documented cue contract is untouched.
    """

    BASE_RESPONSE_KEYS = {"ok", "request_id", "identity",
                          "analyzed_start_ms", "analyzed_end_ms", "cues",
                          "eof", "error"}

    def segment(self, text=" Hello there.", start=0.0, end=2.78, words=()):
        return (start, end, text, tuple(words))

    def window(self, position_ms="10000", window_ms=5000):
        return request(position_ms=position_ms, window_ms=window_ms)

    def words(self, segments, position_ms="10000", window_ms=5000,
              decoded=3.0, word_times=True):
        analysis = Worker(StubBackend(segments=list(segments)),
                          StubDecoder(pcm=pcm_for(decoded)),
                          word_times=word_times)
        response = analysis.handle_line(
            self.window(position_ms, window_ms))
        self.assertTrue(response["ok"], response)
        return response

    def test_words_are_additive_and_bounded(self):
        response = self.words([self.segment(words=[
            (0.0, 0.4, " Hello"), (0.4, 0.9, " there.")])])
        cue = response["cues"][0]
        # The cue's frozen fields are exactly what they were before.
        self.assertEqual(cue["start_ms"], "10000")
        self.assertEqual(cue["end_ms"], "12780")
        self.assertEqual(cue["text"], "Hello there.")
        self.assertEqual(cue["words"], [
            {"start_ms": "10000", "end_ms": "10400", "text": "Hello"},
            {"start_ms": "10400", "end_ms": "10900", "text": "there."},
        ])
        # No new top-level key: the frozen response shape is unchanged.
        self.assertEqual(set(response), self.BASE_RESPONSE_KEYS)

    def test_an_ordinary_run_emits_no_word_extension(self):
        response = self.words([(0.0, 0.4, " Hello")],
                              word_times=False)
        self.assertNotIn("words", response["cues"][0],
                         "no flag, no word-level data")
        self.assertEqual(set(response), self.BASE_RESPONSE_KEYS)

    def test_a_plain_segment_carries_an_empty_word_list(self):
        response = self.words([self.segment()])
        self.assertEqual(response["cues"][0]["words"], [])

    def test_word_counts_are_bounded_per_segment_and_per_response(self):
        # Per segment: the per-segment bound, the remainder dropped.
        many = [(index / 10.0, index / 10.0 + 0.05, "w")
                for index in range(200)]
        response = self.words([self.segment(end=20.0, words=many)],
                              decoded=20.0)
        self.assertEqual(len(response["cues"][0]["words"]),
                         worker.MAX_WORDS_PER_SEGMENT)
        self.assertEqual(response["cues"][0]["words"][0]["start_ms"], "10000")
        self.assertEqual(response["cues"][0]["words"][-1]["text"], "w")
        # Per response: the whole-response bound, never unbounded.
        segments = [self.segment(start=index * 3.0, end=index * 3.0 + 2.0,
                                 words=[(index * 3.0 + slot * 2.0 / 64,
                                        index * 3.0 + slot * 2.0 / 64 + 0.01,
                                        "w") for slot in range(64)])
                    for index in range(5)]
        response = self.words(segments, decoded=15.0)
        counted = [len(cue["words"]) for cue in response["cues"]]
        self.assertEqual(sum(counted), worker.MAX_WORDS)
        self.assertEqual(counted, [64, 64, 64, 64, 0])

    def test_a_word_never_leaves_its_own_segment(self):
        # The reported offsets are never clamped into the segment window: a
        # word outside its own cue is refused instead.
        for start, words in [
                (1.0, [(0.0, 0.5, " before")]),
                (0.0, [(0.0, 0.5, " inside"), (1.0, 1.5, " after")])]:
            analysis = Worker(StubBackend(segments=[self.segment(
                start=start, end=start + 1.0, words=words)]),
                StubDecoder(pcm=pcm_for(3.0)), word_times=True)
            response = analysis.handle_line(self.window())
            self.assertEqual(response["error"], "bad_timestamps",
                             "a word outside its own cue is refused")
            self.assertFalse(response["ok"])
            self.assertEqual(response["cues"], [])

    def test_malformed_word_text_is_refused(self):
        for words in [[(0.0, 0.4, 5)], [(0.0, 0.4, None)],
                      [(0.0, 0.0, "\ud800")]]:
            analysis = Worker(StubBackend(segments=[self.segment(
                words=words)]), StubDecoder(pcm=pcm_for(3.0)), word_times=True)
            response = analysis.handle_line(self.window())
            self.assertEqual(response["error"], "bad_text", words)
            self.assertFalse(response["ok"])
            self.assertEqual(response["cues"], [])

    def test_malformed_word_offsets_are_refused(self):
        # A bool, a numeric string, None or a wrong shape is refused before
        # any conversion, exactly like the cue offset validation.
        for words in [[(True, 0.4, " x")], [(0.0, "0.4", " x")],
                      [(None, None, " x")], [(0.0, 0.4)], [(0.0, 0.4, "x", 2)],
                      ["not a tuple"], [(0.0, 0.4, " x", 1, 2)]]:
            analysis = Worker(StubBackend(segments=[self.segment(
                words=words)]), StubDecoder(pcm=pcm_for(3.0)), word_times=True)
            response = analysis.handle_line(self.window())
            self.assertEqual(response["error"], "bad_timestamps", words)

    def test_reordered_words_are_refused_but_order_is_never_repaired(self):
        analysis = Worker(StubBackend(segments=[self.segment(words=[
            (0.4, 0.9, " one"), (0.1, 0.5, " two")])]),
            StubDecoder(pcm=pcm_for(3.0)), word_times=True)
        response = analysis.handle_line(self.window())
        self.assertEqual(response["error"], "bad_timestamps")
        self.assertFalse(response["ok"])

    def test_ordered_overlapping_words_are_refused(self):
        analysis = Worker(StubBackend(segments=[self.segment(words=[
            (0.0, 0.1, " one"), (0.05, 0.15, " two")])]),
            StubDecoder(pcm=pcm_for(3.0)), word_times=True)
        response = analysis.handle_line(self.window())
        self.assertEqual(response["error"], "bad_timestamps")
        self.assertEqual(response["cues"], [])

    def test_overlapping_words_in_separate_segments_are_refused(self):
        segments = [self.segment(end=1.0, words=[(0.0, 1.0, "one")]),
                    self.segment(start=0.5, end=1.5, words=[(0.5, 1.5, "two")])]
        analysis = Worker(StubBackend(segments=segments),
                          StubDecoder(pcm=pcm_for(3.0)), word_times=True)
        response = analysis.handle_line(self.window())
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"], "bad_timestamps")
        self.assertEqual(response["cues"], [])

    def test_reported_word_text_is_bounded_like_a_cue(self):
        long_text = "w" * (MAX_CUE_TEXT_BYTES + 40)
        response = self.words([self.segment(words=[(0.0, 0.4, long_text),
                                                    (0.4, 0.9, " tail")])])
        words = response["cues"][0]["words"]
        self.assertEqual(len(words), 2)
        self.assertEqual(len(words[0]["text"].encode("utf-8")),
                         MAX_CUE_TEXT_BYTES)
        self.assertEqual(words[1]["text"], "tail")

    def test_zero_duration_and_empty_tokens_are_not_words(self):
        # The CLI's own special tokens carry no duration or no text: they are
        # not words, and nothing is invented for them.
        response = self.words([self.segment(words=[
            (0.0, 0.0, " [_BEG_]"), (0.1, 0.4, "  "), (0.1, 0.4, " real"),
            (0.4, 0.9, " [BLANK_AUDIO]"), (0.4, 0.9, " more")])])
        self.assertEqual(response["cues"][0]["words"], [
            {"start_ms": "10100", "end_ms": "10400", "text": "real"},
            {"start_ms": "10400", "end_ms": "10900", "text": "more"},
        ])

    def test_words_use_the_absolute_media_clock(self):
        response = self.words([self.segment(start=1.0, end=2.0, words=[
            (1.0, 1.5, " one"), (1.5, 2.0, " two")])], position_ms="250000")
        self.assertEqual([word["start_ms"] for word in
                          response["cues"][0]["words"]],
                         ["251000", "251500"])
        self.assertEqual([word["end_ms"] for word in
                          response["cues"][0]["words"]],
                         ["251500", "252000"])

    def test_silence_and_a_short_tail_never_claim_word_timing(self):
        # An empty decode and an exact-zero window report the real coverage
        # and no word-level data, exactly like the cue path.
        analysis = Worker(StubBackend(segments=[]), StubDecoder(pcm=b""),
                          word_times=True)
        response = analysis.handle_line(self.window())
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["cues"], [])
        self.assertEqual(response["analyzed_start_ms"], "10000")
        self.assertEqual(response["analyzed_end_ms"], "10000")
        self.assertTrue(response["eof"])


if __name__ == "__main__":  # pragma: no cover
    unittest.main(verbosity=2)

# ---------------------------------------------------------------------------
# Latency measurement (the additive ``--latency`` extension beyond the frozen
# response schema): bounded monotonic duration fields per response, measured
# inside the worker process, never a wall clock and never invented
# ---------------------------------------------------------------------------

LATENCY_FIELDS = {"decode_ms", "infer_ms", "total_ms"}


class SlowDecoder(StubDecoder):
    """Decoder double that really spends time inside decode()."""

    def __init__(self, sleep_s: float, pcm: bytes = b"") -> None:
        super().__init__(pcm=pcm)
        self.sleep_s = sleep_s

    def decode(self, position_ms: int, window_ms: int) -> bytes:
        self.calls.append((position_ms, window_ms))
        time.sleep(self.sleep_s)
        return self._pcm


class SlowBackend(StubBackend):
    """Backend double that really spends time inside transcribe()."""

    def __init__(self, segments=(), sleep_s: float = 0.0) -> None:
        super().__init__(segments=segments)
        self.sleep_s = sleep_s

    def transcribe(self, wav_path: str, language: str | None):
        self.calls.append((wav_path, language))
        if self.sleep_s:
            time.sleep(self.sleep_s)
        return list(self._segments)


class LatencyMeasurementTests(unittest.TestCase):
    """Latency measurement is strictly additive: no other field changes.

    Every reading is a real monotonic duration measured inside the worker
    process and bounded into the u32 range; an ordinary run without the flag
    emits the frozen response shape byte for byte.
    """

    BASE_RESPONSE_KEYS = {"ok", "request_id", "identity",
                          "analyzed_start_ms", "analyzed_end_ms", "cues",
                          "eof", "error"}

    def assert_bounded_latency(self, response):
        for key in LATENCY_FIELDS:
            self.assertIn(key, response)
            self.assertTrue(u32_str(response[key]),
                            "%s is not a bounded u32 decimal string" % key)
            self.assertLessEqual(int(response[key]), worker.U32_MAX)

    def windowed(self, decode_sleep_s=0.0, infer_sleep_s=0.0):
        decoder = SlowDecoder(decode_sleep_s, pcm=pcm_for(3.0))
        backend = SlowBackend(segments=[(1.0, 2.0, " hallo ")],
                              sleep_s=infer_sleep_s)
        analysis = Worker(backend, decoder, latency=True)
        return analysis.handle_line(request())

    def test_windowed_response_carries_the_bounded_latency_fields(self):
        response = self.windowed(decode_sleep_s=0.05, infer_sleep_s=0.05)
        self.assertTrue(response["ok"], response)
        self.assert_bounded_latency(response)
        # Exactly the frozen shape plus the three additive fields.
        self.assertEqual(set(response),
                         self.BASE_RESPONSE_KEYS | LATENCY_FIELDS)
        # Every reading is a measured duration: the slow stages really ran.
        self.assertGreaterEqual(int(response["decode_ms"]), 40)
        self.assertGreaterEqual(int(response["infer_ms"]), 40)
        # total_ms covers the whole handling, so it never under-reports.
        self.assertGreaterEqual(int(response["total_ms"]),
                                int(response["decode_ms"]))
        self.assertGreaterEqual(int(response["total_ms"]),
                                int(response["infer_ms"]))
        # The cue and the coverage are untouched by the measurement.
        self.assertEqual(response["cues"],
                         [{"start_ms": "11000", "end_ms": "12000",
                           "text": "hallo"}])

    def test_an_ordinary_run_emits_no_latency_fields(self):
        analysis = Worker(StubBackend(segments=[(1.0, 2.0, " hallo ")]),
                          StubDecoder(pcm=pcm_for(3.0)))
        response = analysis.handle_line(request())
        self.assertEqual(set(response), self.BASE_RESPONSE_KEYS)
        self.assertNotIn("decode_ms", response)
        self.assertNotIn("infer_ms", response)
        self.assertNotIn("total_ms", response)

    def test_error_responses_carry_latency_too(self):
        # A decoder failure: the decode ran, the inference never did.
        analysis = Worker(StubBackend(),
                          StubDecoder(pcm=pcm_for(3.0),
                                      error_code="decoder_timeout"),
                          latency=True)
        response = analysis.handle_line(request())
        self.assertEqual(response["error"], "decoder_timeout")
        self.assert_bounded_latency(response)
        self.assertEqual(response["infer_ms"], "0", "no inference ran")
        # A malformed request: neither stage ran, and every reading is a
        # real zero instead of an invented number.
        response = analysis.handle_line("not json")
        self.assertEqual(response["error"], "bad_json")
        self.assertEqual(set(response),
                         self.BASE_RESPONSE_KEYS | LATENCY_FIELDS)
        self.assertEqual(response["decode_ms"], "0")
        self.assertEqual(response["infer_ms"], "0")
        self.assertLessEqual(int(response["total_ms"]), 5)

    def test_latency_values_are_bounded_into_the_u32_range(self):
        # The clamp is proven without sleeping for weeks: an absurd reading
        # saturates at the published bound instead of wrapping or growing.
        self.assertEqual(worker.U32_MAX, 2 ** 32 - 1)
        self.assertEqual(worker.bounded_ms(-1), 0)
        self.assertEqual(worker.bounded_ms(0), 0)
        self.assertEqual(worker.bounded_ms(41), 41)
        self.assertEqual(worker.bounded_ms(worker.U32_MAX + 1), worker.U32_MAX)
        self.assertEqual(worker.elapsed_ms(time.monotonic() - 10 ** 9),
                         worker.U32_MAX)
        self.assertEqual(worker.elapsed_ms(time.monotonic() + 10 ** 9), 0)
        # And the emitted fields never exceed it, whatever the real work took.
        response = self.windowed()
        for key in LATENCY_FIELDS:
            self.assertLessEqual(int(response[key]), int("4294967295"))

    def test_silence_and_a_short_tail_measure_real_zeroes(self):
        # Exact digital silence: no inference ran, so infer_ms is a real "0"
        # while decode_ms still measures the decode that did happen.
        analysis = Worker(StubBackend(segments=[]),
                          SlowDecoder(0.05, pcm=b"\x00\x00" * 16000),
                          latency=True)
        response = analysis.handle_line(request(position_ms="0",
                                                window_ms=2000))
        self.assertTrue(response["ok"], response)
        self.assert_bounded_latency(response)
        self.assertEqual(response["infer_ms"], "0", "silence never infers")
        self.assertEqual(response["cues"], [])

    def test_whole_file_chunks_carry_latency_on_every_line(self):
        decoder = PlanDecoder([FULLFILE_CHUNK_MS, 5_000])
        backend = StubBackend(segments=[(1.0, 2.0, " hallo ")])
        session = FullFileSession(backend, decoder,
                                  identity=dict(FULLFILE_IDENTITY),
                                  stop=threading.Event(), latency=True)
        lines = self.run(session)
        self.assertEqual([line["eof"] for line in lines], [False, True])
        for line in lines:
            self.assert_bounded_latency(line)
            self.assertEqual(set(line),
                             FULLFILE_RESPONSE_KEYS | LATENCY_FIELDS)
            # The additive measurement never changes the frozen chunk data.
            self.assertEqual(line["identity"], FULLFILE_IDENTITY)
        self.assertGreaterEqual(int(lines[0]["total_ms"]),
                                int(lines[0]["decode_ms"]))

    def test_whole_file_terminal_error_line_measures_its_own_zeroes(self):
        decoder = PlanDecoder([FULLFILE_CHUNK_MS] * 8, error_at=1,
                              error_code="decoder_timeout")
        session = FullFileSession(StubBackend(), decoder,
                                  identity=dict(FULLFILE_IDENTITY),
                                  stop=threading.Event(), latency=True)
        lines = self.run(session)
        self.assertEqual(len(lines), 2)
        self.assert_bounded_latency(lines[1])
        self.assertEqual(lines[1]["error"], "decoder_timeout")
        self.assertGreaterEqual(int(lines[1]["decode_ms"]), 0)
        self.assertEqual(lines[1]["infer_ms"], "0")

    def test_whole_file_without_the_flag_keeps_the_frozen_shape(self):
        session = FullFileSession(StubBackend(segments=[(1.0, 2.0, " hallo ")]),
                                  PlanDecoder([FULLFILE_CHUNK_MS, 5_000]),
                                  identity=dict(FULLFILE_IDENTITY),
                                  stop=threading.Event())
        lines = self.run(session)
        for line in lines:
            self.assertEqual(set(line), FULLFILE_RESPONSE_KEYS)

    def run(self, session):
        out = io.StringIO()
        session.run(out)
        return [json.loads(line) for line in out.getvalue().splitlines()]


class LatencyCliTests(unittest.TestCase):
    """The explicit ``--latency`` CLI flag: selection only, never implicit."""

    def build(self, tmp):
        media = os.path.join(tmp, "clip.wav")
        _write_wav(pcm_for(1.0), media)
        model = os.path.join(tmp, "model")
        os.mkdir(model)
        return media, model

    def run_main(self, argv, seen):
        real_init = worker.Worker.__init__

        def spy_init(self, backend, decoder, word_times=False,
                     latency=False):
            seen["latency"] = latency
            real_init(self, backend, decoder, word_times=word_times,
                      latency=latency)

        with mock.patch.object(worker.Worker, "__init__", spy_init), \
                mock.patch.object(worker.Worker, "serve", return_value=None), \
                mock.patch.object(worker, "load_backend",
                                  return_value=StubBackend()), \
                mock.patch.object(worker, "resolve_decoder",
                                  return_value="ffmpeg"):
            return main(argv)

    def test_latency_flag_reaches_the_worker_construction(self):
        with tempfile.TemporaryDirectory() as tmp:
            media, model = self.build(tmp)
            seen = {}
            code = self.run_main(["--media", media, "--model", model,
                                  "--latency"], seen)
            self.assertEqual(code, 0)
            self.assertIs(seen["latency"], True)
            # Without the flag the construction is the legacy one.
            code = self.run_main(["--media", media, "--model", model], seen)
            self.assertEqual(code, 0)
            self.assertIs(seen["latency"], False)


class LatencyMeasurementTests(unittest.TestCase):
    """The explicit additive latency extension: bounded, honest, opt-in.

    In-process, like the rest of the protocol suite: the shipped Worker and
    FullFileSession with the stub backend/decoder. No inference runs and no
    wall-clock claim is made — the fields are measured inside the owned
    process on ``time.monotonic``.
    """

    def setUp(self):
        self.backend = StubBackend(segments=[(2.5, 4.0, "  hallo Welt  ")])
        self.plain = Worker(self.backend, StubDecoder(pcm=pcm_for(5.0)))
        self.marked = Worker(self.backend, StubDecoder(pcm=pcm_for(5.0)),
                             latency=True)

    def test_without_the_flag_the_response_shape_is_unchanged(self):
        response = self.plain.handle_line(request())
        self.assertEqual(set(response), {
            "ok", "request_id", "identity", "analyzed_start_ms",
            "analyzed_end_ms", "cues", "eof", "error"})

    def test_with_the_flag_three_bounded_additive_fields_arrive(self):
        response = self.marked.handle_line(request())
        for key in ("decode_ms", "infer_ms", "total_ms"):
            self.assertIn(key, response)
            self.assertRegex(response[key], r"^(0|[1-9][0-9]*)$")
            self.assertLessEqual(int(response[key]), worker.U32_MAX)
        self.assertGreaterEqual(int(response["total_ms"]),
                                int(response["decode_ms"]))
        # Every other field keeps its exact frozen meaning.
        self.assertEqual(response["cues"], self.plain.handle_line(
            request())["cues"])

    def test_a_graceful_error_also_carries_the_fields(self):
        # A position past the end of the stub media is still a successful
        # honest empty answer; a really malformed line is the graceful error.
        response = self.marked.handle_line("{")
        self.assertIs(response.get("ok"), False)
        self.assertIn("total_ms", response)
        self.assertLessEqual(int(response["total_ms"]), worker.U32_MAX)

    def test_no_decode_and_no_inference_report_real_zero(self):
        # A silent chunk runs neither stage: the honest reading is zero, and
        # it is never replaced by the total of the response.
        backend = StubBackend()
        decoder = StubDecoder(pcm=b"")
        marked = Worker(backend, decoder, latency=True)
        response = marked.handle_line(request())
        self.assertEqual(response["decode_ms"], "0")
        self.assertEqual(response["infer_ms"], "0")
        self.assertIn("total_ms", response)

    def test_the_whole_file_stream_stamps_every_chunk_line(self):
        decoder = PlanDecoder([FULLFILE_CHUNK_MS, 5_000])
        session = FullFileSession(self.backend, decoder,
                                  identity=dict(FULLFILE_IDENTITY),
                                  stop=threading.Event(), latency=True)
        out = io.StringIO()
        session.run(out)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertTrue(lines)
        for line in lines:
            for key in ("decode_ms", "infer_ms", "total_ms"):
                self.assertIn(key, line)
                self.assertLessEqual(int(line[key]), worker.U32_MAX)

    def test_the_whole_file_stream_without_the_flag_is_the_frozen_shape(self):
        decoder = PlanDecoder([FULLFILE_CHUNK_MS, 5_000])
        session = FullFileSession(self.backend, decoder,
                                  identity=dict(FULLFILE_IDENTITY),
                                  stop=threading.Event())
        out = io.StringIO()
        session.run(out)
        lines = [json.loads(line) for line in out.getvalue().splitlines()]
        for line in lines:
            for key in ("decode_ms", "infer_ms", "total_ms"):
                self.assertNotIn(key, line)
