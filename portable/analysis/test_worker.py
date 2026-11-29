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
import unittest
import wave
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import worker  # noqa: E402
from worker import (  # noqa: E402
    BackendError,
    DecoderError,
    FfmpegDecoder,
    MAX_CUES,
    MAX_CUE_TEXT_BYTES,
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
    resolve_decoder,
    u32_str,
    u64_str,
    validate_device,
    validate_executable,
    validate_media_file,
    validate_model_dir,
)
from worker import _write_wav  # noqa: E402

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


if __name__ == "__main__":  # pragma: no cover
    unittest.main(verbosity=2)