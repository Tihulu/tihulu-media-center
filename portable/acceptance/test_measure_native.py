#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for the native microbenchmark CLI.

Standard library only, mocked `subprocess` only: no model, no media, no
ffmpeg, no whisper.cpp binary, no HOME and no private file is ever read, and
no inference is performed. `analysis.worker.FfmpegDecoder` is the shipped
decoder and is patched at the process boundary, never reimplemented.
"""
from __future__ import annotations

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

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import analysis.worker as worker_module  # noqa: E402
import measure_native as bench  # noqa: E402

AMPLITUDE = b"\x01\x00" * 16_000          # 1.0 s of non-zero PCM
SILENCE = b"\x00\x00" * 16_000            # 1.0 s of digital zero


class FakeProcess:
    """A bounded stand-in for the whisper.cpp child (no real process)."""

    def __init__(self, stderr: bytes = b"", returncode: int = 0) -> None:
        self.returncode = returncode
        self.killed = False
        self.waited = False
        self.stdin = self.stdout = None
        reader, writer = os.pipe()
        os.write(writer, stderr)
        os.close(writer)
        self.stderr = os.fdopen(reader, "rb")
        self.closed = False

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        self.waited = True
        return self.returncode

    def kill(self):
        self.killed = True


def patch_popen(stderr=b"", returncode=0, argv_out=None, kwargs_out=None,
                write_json=True):
    """Mock the CLI child, optionally writing its -of JSON like whisper.cpp."""
    def fake_popen(argv, **kwargs):
        if argv_out is not None:
            argv_out.append(argv)
        if kwargs_out is not None:
            kwargs_out.update(kwargs)
        if write_json and "-of" in argv:
            Path(argv[argv.index("-of") + 1] + ".json").write_bytes(
                b'{"transcription": []}')
        return FakeProcess(stderr, returncode)
    return patch.object(bench.subprocess, "Popen", side_effect=fake_popen)


def patch_decoder(pcm=AMPLITUDE):
    return patch.object(worker_module.FfmpegDecoder, "decode",
                        lambda self_, *a, **kw: pcm)


class TimingParseTests(unittest.TestCase):
    """Only narrowly recognized whisper_print_timings lines are accepted."""

    def test_recognized_load_and_total(self):
        text = ("whisper_print_timings:     load time =  1234.5 ms\n"
                "whisper_print_timings:    total time =  6789.25 ms\n"
                "whisper_print_timings:   decode time =   100.0 ms\n"
                "some other line\n")
        self.assertEqual(bench.parse_timings(text), (1234.5, 6789.25))

    def test_unrecognized_and_hostile_lines_are_ignored(self):
        for text in ("", "load time = 5 ms\n",
                     "whisper_print_timings: load time = 5s\n",
                     "whisper_print_timings: load time = -5 ms\n",
                     "whisper_print_timings: load time = 5 ms extra\n",
                     "whisper_print_timings: mel time = 5 ms\n"):
            with self.subTest(text=text[:44]):
                self.assertEqual(bench.parse_timings(text), (None, None))

    def test_non_finite_and_absurd_values_are_unknown(self):
        for text in ("whisper_print_timings:    total time = inf ms\n",
                     "whisper_print_timings:    total time = nan ms\n",
                     "whisper_print_timings:    total time = 1e309 ms\n",
                     "whisper_print_timings:    total time = "
                     f"{bench.TIMING_MAX_MS + 1:.0f} ms\n"):
            with self.subTest(text=text[:44]):
                self.assertEqual(bench.parse_timings(text), (None, None))

    def test_total_zero_is_visible_not_silently_dropped(self):
        self.assertEqual(
            bench.parse_timings("whisper_print_timings:    total time"
                                " = 0 ms\n"), (None, 0.0))


class OutputDirTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_empty_existing_directory_is_accepted(self):
        path = Path(self.tmp.name) / "out"
        path.mkdir()
        self.assertIsNone(bench.validate_output_dir(str(path)))

    def test_new_directory_is_created(self):
        path = Path(self.tmp.name) / "fresh"
        self.assertIsNone(bench.validate_output_dir(str(path)))
        self.assertTrue(path.is_dir())

    def test_non_empty_directory_is_refused_without_deleting(self):
        path = Path(self.tmp.name) / "used"
        path.mkdir()
        (path / "keep.txt").write_text("x", encoding="utf-8")
        self.assertEqual(bench.validate_output_dir(str(path)),
                         "output_dir_not_empty")
        self.assertTrue((path / "keep.txt").is_file(),
                        "nothing present may be deleted")

    def test_symlinked_output_dir_is_refused(self):
        real = Path(self.tmp.name) / "real"
        real.mkdir()
        link = Path(self.tmp.name) / "link"
        link.symlink_to(real, target_is_directory=True)
        self.assertEqual(bench.validate_output_dir(str(link)),
                         "bad_output_dir")

    def test_file_where_a_directory_belongs_is_refused(self):
        path = Path(self.tmp.name) / "file"
        path.write_text("x", encoding="utf-8")
        self.assertEqual(bench.validate_output_dir(str(path)),
                         "bad_output_dir")


class WindowTests(unittest.TestCase):
    """One window through mocked children only: no model, no inference."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.media = str(base / "media.wav")
        wav_file(self.media)
        self.model = str(base / "model.bin")
        Path(self.model).write_bytes(b"x")
        self.cli = str(base / "whisper-cli")
        Path(self.cli).write_bytes(b"x")
        os.chmod(self.cli, 0o755)
        self.out = str(base / "out")
        os.mkdir(self.out)

    def decoder(self):
        return worker_module.FfmpegDecoder(self.media, "ffmpeg")

    def measure(self, pcm=AMPLITUDE, stderr=b"", returncode=0, ordinal=0):
        argv_out, kwargs_out = [], {}
        with patch_popen(stderr, returncode, argv_out, kwargs_out), \
                patch_decoder(pcm):
            result = bench.measure_window(self.decoder(), self.cli,
                                          self.model, 0, 5_000, "en",
                                          self.out, ordinal)
        return result, argv_out, kwargs_out

    def test_artifacts_land_exclusively_under_the_output_dir(self):
        self.measure(stderr=b"whisper_print_timings:     load time = 12.5 ms\n")
        files = sorted(os.listdir(self.out))
        self.assertEqual(files, ["window-0-0.json", "window-0-0.wav"], files)
        self.assertEqual(os.path.getsize(os.path.join(self.out,
                                                      "window-0-0.wav")),
                         44 + len(AMPLITUDE))

    def test_cli_argv_and_child_stdio_are_exact(self):
        _, argv_out, kwargs_out = self.measure()
        argv = argv_out[0]
        self.assertEqual(argv[:3], [self.cli, "-m", self.model])
        self.assertEqual(argv[3], "-f")
        self.assertTrue(argv[4].startswith(self.out), argv[4])
        self.assertTrue(argv[4].endswith("window-0-0.wav"), argv[4])
        self.assertEqual(argv[5], "-oj")
        self.assertEqual(argv[6], "-of")
        self.assertTrue(argv[7].startswith(self.out), argv[7])
        self.assertEqual(argv[8:], ["-ng", "-l", "en"])
        self.assertEqual(kwargs_out["stdout"], subprocess.DEVNULL)
        self.assertEqual(kwargs_out["stdin"], subprocess.DEVNULL)

    def test_wall_span_includes_the_spawn(self):
        """A deterministic clock: the span starts BEFORE the spawn happens."""
        calls: list[str] = []
        values = iter([10.0, 10.5, 10.6, 10.7, 10.9, 10.95])

        def fake_clock():
            calls.append("clock")
            return next(values, 10.95)

        def counting_popen(argv, **kwargs):
            calls.append("popen")
            Path(argv[argv.index("-of") + 1] + ".json").write_bytes(b"{}")
            return FakeProcess()

        with patch.object(bench.subprocess, "Popen", counting_popen), \
                patch.object(bench.time, "monotonic", fake_clock), \
                patch_decoder(AMPLITUDE):
            result = bench.measure_window(self.decoder(), self.cli,
                                          self.model, 0, 5_000, "en",
                                          self.out, 0)
        self.assertIn("clock", calls[:calls.index("popen")],
                      "a clock read precedes the spawn")
        # decode 0.5s, wav 0.1s, then the CLI span 10.9 -> 10.95.
        self.assertEqual(result["decode_ms"], 500.0)
        self.assertEqual(result["wav_write_ms"], 100.0)
        self.assertEqual(result["cli_wall_ms"], 50.0)
        self.assertEqual(result["model_load_ms"], None)

    def test_metrics_are_numeric_and_the_payload_is_serializable(self):
        result, _, _ = self.measure(
            stderr=b"whisper_print_timings:     load time = 12.5 ms\n")
        self.assertEqual(result["model_load_ms"], 12.5)
        self.assertEqual(result["decoded_ms"], 1000)
        self.assertIs(result["zero_pcm"], False)
        self.assertIs(result["empty_decode"], False)
        self.assertIs(result["cli_skipped"], False)
        self.assertIs(result["cli_timing_zero"], False)
        json.dumps(result, allow_nan=False)

    def test_empty_decode_skips_the_cli_and_writes_nothing(self):
        with patch_popen() as popen:
            result, _, _ = self.measure(pcm=b"")
        self.assertFalse(popen.called, "an empty decode must not spawn a CLI")
        self.assertIs(result["empty_decode"], True)
        self.assertIs(result["cli_skipped"], True)
        self.assertIs(result["zero_pcm"], False)
        self.assertIsNone(result["cli_wall_ms"])
        self.assertIsNone(result["cli_returncode"])
        self.assertEqual(result["decoded_ms"], 0)
        self.assertEqual(os.listdir(self.out), [])

    def test_exact_digital_zero_skips_the_cli_like_the_shipped_worker(self):
        """A non-empty all-zero window skips the CLI, exactly as the worker."""
        with patch_popen() as popen:
            result, argv_out, _ = self.measure(pcm=SILENCE)
        self.assertIs(result["zero_pcm"], True)
        self.assertIs(result["empty_decode"], False)
        self.assertIs(result["cli_skipped"], True,
                      "exact digital zero must skip, matching the worker")
        self.assertFalse(popen.called, "the CLI must not be spawned")
        self.assertEqual(argv_out, [])
        self.assertIsNone(result["cli_wall_ms"])
        self.assertIsNone(result["model_load_ms"])
        self.assertIsNone(result["cli_total_ms"])
        self.assertIsNone(result["cli_returncode"])
        self.assertEqual(result["cli_json_bytes"], 0)
        self.assertEqual(result["decoded_ms"], 1000)
        self.assertEqual(os.listdir(self.out), [], "no WAV may be written")

    def test_nonzero_amplitude_audio_is_always_measured(self):
        """Amplitude-1 PCM is real audio: the CLI must run and be reported."""
        result, argv_out, _ = self.measure()
        self.assertIs(result["zero_pcm"], False)
        self.assertIs(result["empty_decode"], False)
        self.assertIs(result["cli_skipped"], False)
        self.assertTrue(argv_out, "non-zero audio must reach the CLI")
        self.assertIsNotNone(result["cli_wall_ms"])
        self.assertEqual(result["decoded_ms"], 1000)
        self.assertEqual(os.listdir(self.out),
                         ["window-0-0.json", "window-0-0.wav"])

    def test_missing_cli_json_is_explicit_not_silent_success(self):
        with patch.object(bench.os.path, "isfile",
                          lambda path: not path.endswith(".json")):
            with self.assertRaises(bench.MeasureError) as caught:
                self.measure()
        self.assertEqual(caught.exception.code, "whisper_no_output")

    def test_failed_cli_child_fails_closed_with_a_short_code(self):
        with self.assertRaises(bench.MeasureError) as caught:
            self.measure(returncode=1)
        self.assertEqual(caught.exception.code, "whisper_failed")

    def test_oversized_cli_json_is_refused(self):
        with patch.object(bench.os.path, "isfile", lambda path: True), \
                patch.object(bench.os.path, "getsize",
                             lambda path: bench.JSON_OUTPUT_LIMIT + 1):
            with self.assertRaises(bench.MeasureError) as caught:
                self.measure()
        self.assertEqual(caught.exception.code, "whisper_output_too_large")

    def test_existing_artifact_is_never_overwritten(self):
        claim = os.path.join(self.out, "window-0-0.wav")
        Path(claim).write_bytes(b"previous-evidence")
        with self.assertRaises(bench.MeasureError) as caught:
            self.measure()
        self.assertEqual(caught.exception.code, "output_exists")
        self.assertEqual(Path(claim).read_bytes(), b"previous-evidence")

    def test_decoder_failure_is_a_short_code_without_a_path(self):
        def boom(self_, *a, **kw):
            raise worker_module.DecoderError("/private/asset/path")

        with patch.object(worker_module.FfmpegDecoder, "decode", boom):
            with self.assertRaises(bench.MeasureError) as caught:
                bench.measure_window(self.decoder(), self.cli, self.model,
                                     0, 5_000, "en", self.out, 0)
        self.assertEqual(caught.exception.code, "decode_failed")

    def test_timeout_reaps_bounded_and_never_leaks_the_reader(self):
        """A hung child is killed, reaped and its drain thread joined."""
        threads_before = threading.active_count()
        hung = FakeProcess()
        hung.poll = lambda: None                    # never exits on its own
        hung.wait = lambda timeout=None: (_ for _ in ()).throw(
            subprocess.TimeoutExpired("cmd", timeout or 0))
        killed = []

        def kill_and_exit():
            killed.append(True)
            hung.returncode = -9

        hung.kill = kill_and_exit
        with patch.object(bench.subprocess, "Popen", return_value=hung), \
                patch_decoder(AMPLITUDE):
            with self.assertRaises(bench.MeasureError) as caught:
                bench.measure_window(self.decoder(), self.cli, self.model,
                                     0, 5_000, "en", self.out, 0)
        self.assertEqual(caught.exception.code, "whisper_timeout")
        self.assertTrue(killed, "the child must be killed")
        self.assertTrue(hung.stderr.closed, "the owned pipe must be closed")
        self.assertEqual(threading.active_count(), threads_before)


class CliGuardTests(unittest.TestCase):
    """Every explicit input is required and strictly validated."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        wav_file(str(base / "media.wav"))
        (base / "model.bin").write_bytes(b"x")
        cli = base / "whisper-cli"
        cli.write_bytes(b"x")
        os.chmod(cli, 0o755)
        self.base = {"--ffmpeg": sys.executable, "--whisper-cli": str(cli),
                     "--model": str(base / "model.bin"),
                     "--media": str(base / "media.wav"),
                     "--output-dir": str(base / "out")}

    def argv(self, extra=()):
        fields = dict(self.base)
        fields.update(dict(extra))
        argv = []
        for key, value in fields.items():
            argv += [key, value]
        return argv

    def run_cli(self, extra=()):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            status = bench.main(self.argv(extra))
        return status, out.getvalue(), err.getvalue()

    def test_position_and_window_guards(self):
        cases = [(("--window-ms", "1999"), "bad_window"),
                 (("--window-ms", "20001"), "bad_window"),
                 (("--positions", "0,12000,24000,36000"), "bad_positions"),
                 (("--positions", ""), "bad_positions"),
                 (("--positions", "0,12000,x"), "bad_positions"),
                 (("--positions", str(6 * 3600 * 1000 + 1)), "bad_positions")]
        for extra, code in cases:
            with self.subTest(extra=extra):
                status, out, _ = self.run_cli([extra])
                self.assertEqual(status, 2)
                self.assertEqual(json.loads(out)["error"], code)

    def test_missing_required_flags_exit_two(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            bench.main([])

    def test_successful_payload_is_numeric_and_path_free(self):
        window = {"position_ms": 0, "decode_ms": 1.0, "wav_write_ms": 0.5,
                  "cli_wall_ms": 2.0, "decoded_ms": 5000, "empty_decode": False,
                  "zero_pcm": False, "cli_skipped": False,
                  "model_load_ms": 1.0, "cli_total_ms": 2.0,
                  "cli_timing_zero": False, "cli_returncode": 0,
                  "cli_json_bytes": 12}
        with patch.object(bench, "measure_window", return_value=dict(window)):
            status, out, _ = self.run_cli()
        self.assertEqual(status, 0)
        self.assertNotIn("NaN", out)
        self.assertNotIn("Infinity", out)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["position_count"], 3)
        self.assertEqual(payload["skipped_windows"], 0)
        for entry in payload["windows"]:
            for key, value in entry.items():
                if key in ("zero_pcm", "empty_decode", "cli_skipped",
                           "cli_timing_zero"):
                    self.assertIsInstance(value, bool, key)
                else:
                    self.assertIsInstance(value, (int, float, type(None)), key)
        # No path, model name, stderr or caption text anywhere.
        self.assertNotIn("model.bin", out)
        self.assertNotIn("media.wav", out)
        self.assertNotIn("whisper-cli", out)
        self.assertNotIn(self.tmp.name, out)


def wav_file(path: str, seconds: float = 1.0) -> None:
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16_000)
        handle.writeframes(b"\x00\x01" * int(seconds * 16_000))



if __name__ == "__main__":  # pragma: no cover
    unittest.main()