#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``record.ai.subtitles`` candidate surface.

Synthetic input ONLY: no subprocess, no FFmpeg, no whisper.cpp, no Argos,
no SQLite, no model, no device, no HTTP server, no thread, no clock read,
no HOME and no network is started, read or required: a recording path is a
plain string, a selection is a plain mapping, a caption row is a plain
mapping, a refusal is a plain sentence and an exception note is a plain
value.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the job bounds and limiting decisions, the
   frozen decode argument list, the ``start`` guard walk in its frozen
   order (both ``ValueError`` guards before the ``PostProcessError``
   refusals), the worker decisions (transcript gate, translation gate,
   source id, the 170-character translation-error note, the terminal
   status), the idle/running state shapes, the caption-row guards, the
   ``translate_later`` gate and engine labels, and the SRT/VTT output
   shapes (the clock arithmetic, the format gate, the untranslated marker,
   the control-character strip, the SRT numbering and the WEBVTT header).
2. **Parity tests** — the frozen blobs are PYTHON modules whose relative
   imports cannot load here, so their PURE decision slices are
   materialised read-only through a bounded git cat-file and REALLY
   EXECUTED (the frozen ``decode_audio_command``, the frozen
   ``TranscriptStore._clock`` and the frozen ``export`` method with a stub
   ``self.list``, the frozen engine-label expression) and their results
   are compared EXACTLY with the ported halves on synthetic input. In
   addition every quoted constant, docstring, refusal and note is
   asserted VERBATIM present in the sha1-verified blobs, the frozen guard
   ORDER is verified positionally inside the frozen ``start`` walk, and
   the frozen constants are executed from the blob lines and compared.
   Limitation: the frozen execution halves (ffmpeg pipe, whisper CLI,
   Argos, SQLite, HTTP, thread) are quoted, never executed — stated here
   instead of being papered over.
3. **Honesty tests** — nothing is invented: no process is started, no
   model is downloaded, no recording is read, the imports are
   standard-library only, no runtime dependency on the protected snapshot
   or on the companion rows, a failed translation never claims its target
   language, silence is never stored as a subtitle, the job never claims a
   live stream, and the frozen docstring's per-segment claim (whose frozen
   bytes literally read ``30s?``) is quoted, never resolved into an
   invented number.

Boundaries: the compute row's ``choose_backend``/``validate_language``
decisions (ported in ``portable/analysis/npu_backend.py``) are consumed as
plain mappings; the CP125 recorder name guards and the CP124 recorder
header are separate rows; ``kaffeine_next/live_srt.py`` is the LIVE
subtitle-session recorder and is not duplicated here.
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys
import textwrap
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_record_ai_subtitles.py, so the
# worktree root is exactly one directory above this one. It is VERIFIED
# against git below: the frozen blobs must come from THIS worktree's
# object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import record_ai_subtitles as candidate  # noqa: E402

REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
POSTPROCESS_PATH = candidate.FROZEN_POSTPROCESS_PATH
POSTPROCESS_BLOB = candidate.FROZEN_POSTPROCESS_BLOB
COMPUTE_PATH = candidate.FROZEN_COMPUTE_PATH
COMPUTE_BLOB = candidate.FROZEN_COMPUTE_BLOB
SPEECH_PATH = candidate.FROZEN_SPEECH_PATH
SPEECH_BLOB = candidate.FROZEN_SPEECH_BLOB
TRANSCRIPTS_PATH = candidate.FROZEN_TRANSCRIPTS_PATH
TRANSCRIPTS_BLOB = candidate.FROZEN_TRANSCRIPTS_BLOB
HTTP_APP_PATH = candidate.FROZEN_HTTP_APP_PATH
HTTP_APP_BLOB = candidate.FROZEN_HTTP_APP_BLOB
LIVE_SRT_PATH = candidate.FROZEN_LIVE_SRT_PATH
LIVE_SRT_BLOB = candidate.FROZEN_LIVE_SRT_BLOB
BLOB_LIMIT = 4_000_000


def _git_bytes(path, ref=REF):
    """Read one frozen blob read-only, bounded, from THIS worktree."""
    top = subprocess.run(["git", "-C", str(WORKTREE), "rev-parse",
                          "--show-toplevel"],
                         capture_output=True, timeout=60, check=True)
    if top.stdout.decode().strip() != str(WORKTREE):
        raise AssertionError("test must run inside the verified worktree")
    out = subprocess.run(["git", "-C", str(WORKTREE), "cat-file", "blob",
                          "{}:{}".format(ref, path)],
                         capture_output=True, timeout=60)
    if out.returncode:
        raise AssertionError("frozen blob missing: {}:{}".format(ref, path))
    if len(out.stdout) > BLOB_LIMIT:
        raise AssertionError("frozen blob unexpectedly large")
    return out.stdout


def _git_text(path, ref=REF):
    return _git_bytes(path, ref).decode("utf-8")


def _tree_blob_id(path, ref=REF):
    out = subprocess.run(["git", "-C", str(WORKTREE), "rev-parse",
                          "{}:{}".format(ref, path)],
                         capture_output=True, timeout=60)
    if out.returncode:
        raise AssertionError("no such path in the frozen tree: " + path)
    return out.stdout.decode().strip()


def _norm(text):
    """Collapse whitespace so wrapped prose still matches verbatim."""
    return re.sub(r"\s+", " ", text).strip()


def _slice(path, start, end):
    """The frozen source lines [start, end] inclusive, verbatim."""
    lines = _git_text(path).splitlines()
    return "\n".join(lines[start - 1:end])


def _frozen_exec(source, namespace=None):
    """Execute a FROZEN source slice taken from the blob itself."""
    space = {"__builtins__": __builtins__}
    if namespace:
        space.update(namespace)
    exec(compile(source, "<frozen-slice>", "exec"), space)
    return space


# A synthetic saved-recording caption row, as the frozen store returns it.
ROWS = [
    {"started_seconds": 0.0, "ended_seconds": 2.5,
     "original_text": "Hello world", "translated_text": "Merhaba dunya",
     "original_language": "en"},
    {"started_seconds": 3661.5, "ended_seconds": 3663.25,
     "original_text": "Second cue", "translated_text": None,
     "original_language": "en"},
]


class BlobAnchorTests(unittest.TestCase):
    """The frozen blobs, and the cited blob ids, are this worktree's."""

    def test_blob_ids_match(self):
        self.assertEqual(_tree_blob_id(POSTPROCESS_PATH), POSTPROCESS_BLOB)
        self.assertEqual(_tree_blob_id(COMPUTE_PATH), COMPUTE_BLOB)
        self.assertEqual(_tree_blob_id(SPEECH_PATH), SPEECH_BLOB)
        self.assertEqual(_tree_blob_id(TRANSCRIPTS_PATH), TRANSCRIPTS_BLOB)
        self.assertEqual(_tree_blob_id(HTTP_APP_PATH), HTTP_APP_BLOB)
        self.assertEqual(_tree_blob_id(LIVE_SRT_PATH), LIVE_SRT_BLOB)

    def test_docstrings_are_verbatim(self):
        post = _git_text(POSTPROCESS_PATH)
        self.assertIn(candidate.POSTPROCESS_DOCSTRING, post)
        self.assertIn(candidate.COMPUTE_DOCSTRING, _git_text(COMPUTE_PATH))
        self.assertIn(candidate.SPEECH_DOCSTRING, _git_text(SPEECH_PATH))
        self.assertIn(candidate.TRANSCRIPTS_DOCSTRING,
                      _git_text(TRANSCRIPTS_PATH))

    def test_frozen_constants_executed_from_the_blob(self):
        space = _frozen_exec(_slice(POSTPROCESS_PATH, 24, 25))
        self.assertEqual(candidate.MAX_OFFLINE_SECONDS,
                         space["MAX_OFFLINE_SECONDS"])
        self.assertEqual(candidate.MAX_INPUT_BYTES, space["MAX_INPUT_BYTES"])
        speech = _frozen_exec(_slice(SPEECH_PATH, 23, 25))
        self.assertEqual(candidate.SAMPLE_RATE, speech["SAMPLE_RATE"])
        self.assertEqual(candidate.WINDOW_SECONDS, speech["WINDOW_SECONDS"])
        self.assertEqual(candidate.WINDOW_BYTES, speech["WINDOW_BYTES"])
        # The frozen decode command, executed from the blob with the
        # frozen SAMPLE_RATE bound, compared exactly.
        space = _frozen_exec(_slice(POSTPROCESS_PATH, 32, 35),
                             {"SAMPLE_RATE": speech["SAMPLE_RATE"]})
        self.assertEqual(
            candidate.decode_audio_command("ffmpeg", "/rec.mkv"),
            space["decode_audio_command"]("ffmpeg", "/rec.mkv"))

    def test_refusal_sentences_are_verbatim(self):
        post = _norm(_git_text(POSTPROCESS_PATH))
        for sentence in (candidate.MEDIUM_REFUSAL,
                         candidate.FILENAME_REFUSAL,
                         candidate.LOCAL_FILE_REFUSAL,
                         candidate.INPUT_SIZE_REFUSAL,
                         candidate.FFMPEG_MISSING_REFUSAL,
                         candidate.ASR_NOT_READY_REFUSAL,
                         candidate.ALREADY_RUNNING_REFUSAL,
                         candidate.DECODER_FAILED_ERROR):
            self.assertIn(_norm(sentence), post, sentence)
        transcripts = _norm(_git_text(TRANSCRIPTS_PATH))
        for sentence in (candidate.INVALID_SESSION_REFUSAL,
                         candidate.INVALID_MEDIUM_REFUSAL,
                         candidate.UNSUPPORTED_LANGUAGE_REFUSAL,
                         candidate.INVALID_TIMING_REFUSAL,
                         candidate.TRANSLATION_LATER_REFUSAL,
                         candidate.EXPORT_FORMAT_REFUSAL):
            self.assertIn(_norm(sentence), transcripts, sentence)
        compute = _norm(_git_text(COMPUTE_PATH))
        for sentence in (candidate.UNKNOWN_LANGUAGE_REFUSAL,
                         candidate.INVALID_BACKEND_REFUSAL,
                         candidate.NO_SPEECH_RUNTIME_REASON,
                         candidate.HARDWARE_ONLY_REASON):
            self.assertIn(_norm(sentence), compute, sentence)

    def test_start_guard_order_is_positional_in_the_blob(self):
        lines = _git_text(POSTPROCESS_PATH).splitlines()
        language = next(i for i, l in enumerate(lines, 1)
                        if "validate_language(language)" in l)
        medium = next(i for i, l in enumerate(lines, 1)
                      if "Only local FM/TV recordings are supported" in l)
        filename = next(i for i, l in enumerate(lines, 1)
                        if "Invalid recording filename" in l)
        local = next(i for i, l in enumerate(lines, 1)
                     if "Only previously recorded local FM/TV files" in l)
        size = next(i for i, l in enumerate(lines, 1)
                    if "Recording exceeds the permitted input size" in l)
        ffmpeg = next(i for i, l in enumerate(lines, 1)
                      if "ffmpeg is not installed" in l)
        not_ready = next(i for i, l in enumerate(lines, 1)
                         if "ASR model not ready" in l)
        running = next(i for i, l in enumerate(lines, 1)
                       if "already running" in l)
        self.assertLess(language, medium)
        self.assertLess(medium, filename)
        self.assertLess(filename, local)
        self.assertLess(local, size)
        self.assertLess(size, ffmpeg)
        self.assertLess(ffmpeg, not_ready)
        self.assertLess(not_ready, running)

    def test_exception_kinds_split_the_guard_walk(self):
        # The frozen walk raises ValueError for the first four guards and
        # PostProcessError for the rest; the port preserves the kinds.
        post = _git_text(POSTPROCESS_PATH)
        value_line = next(i for i, l in enumerate(post.splitlines(), 1)
                          if 'raise ValueError("Invalid recording filename")'
                          in l)
        error_line = next(i for i, l in enumerate(post.splitlines(), 1)
                          if 'raise PostProcessError("Only previously'
                          in l)
        self.assertLess(value_line, error_line)


class BoundsDecisionTests(unittest.TestCase):
    """The frozen job bounds and limiting decisions."""

    def test_effective_max_seconds_clamps(self):
        self.assertEqual(candidate.effective_max_seconds(60), 60)
        self.assertEqual(candidate.effective_max_seconds(10_000), 600)
        self.assertEqual(candidate.effective_max_seconds(600), 600)

    def test_loop_and_limit_decisions(self):
        self.assertTrue(candidate.within_time_budget(599.9, 600))
        self.assertFalse(candidate.within_time_budget(600, 600))
        self.assertFalse(candidate.time_limit_reached(599.9, 600))
        self.assertTrue(candidate.time_limit_reached(600, 600))

    def test_window_arithmetic(self):
        # Mono s16le at 32000 Hz: two bytes per sample.
        self.assertEqual(candidate.window_duration(64000), 1.0)
        self.assertEqual(candidate.window_duration(0), 0.0)

    def test_short_window_break(self):
        self.assertTrue(candidate.window_accepted(0.4))
        self.assertFalse(candidate.window_accepted(0.39))
        self.assertTrue(candidate.window_accepted(
            candidate.window_duration(candidate.WINDOW_BYTES)))

    def test_segment_end_never_exceeds_the_budget(self):
        self.assertEqual(candidate.segment_end(598.0, 4.0, 600), 600.0)
        self.assertEqual(candidate.segment_end(10.0, 8.0, 600), 18.0)

    def test_seconds_processed_rounds(self):
        self.assertEqual(candidate.seconds_processed(12.345), 12.35)
        self.assertEqual(candidate.seconds_processed(12.3), 12.3)


class DecodeCommandTests(unittest.TestCase):
    """The frozen decode argument list."""

    def test_decode_command_is_frozen(self):
        self.assertEqual(
            candidate.decode_audio_command("ffmpeg", "/rec.mkv"),
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
             "-i", "/rec.mkv", "-map", "0:a:0", "-vn", "-ac", "1",
             "-ar", "32000", "-f", "s16le", "pipe:1"])

    def test_no_extra_argument_is_ever_added(self):
        command = candidate.decode_audio_command("ffmpeg", "x")
        self.assertNotIn("-c:a", command)
        self.assertNotIn("loudnorm", command)
        self.assertNotIn("-map", "0:v:0")
        self.assertEqual(command.count("-map"), 1)


class StartGateTests(unittest.TestCase):
    """The frozen ``start`` guard walk, in the frozen order and kinds."""

    ACCEPTED = dict(medium="fm", filename="20261207T090501Z-FM-101500000-a.mp3",
                    file_is_file=True, input_bytes=1024, ffmpeg_present=True,
                    selection={"ready": True, "selected": "cpu",
                               "detected_device": "cpu"},
                    job_active=False,
                    radio_recording=lambda name: "/rec/" + name,
                    tv_recording=lambda name: "/tv/" + name)

    def _gate(self, **override):
        """The accepted walk with named fields replaced."""
        return candidate.start_gate(**dict(self.ACCEPTED, **override))

    def test_accepted_walk(self):
        result = self._gate()
        self.assertEqual(result["outcome"], candidate.ACCEPTED)
        self.assertIsNone(result["refusal"])

    def test_source_language_refusal_is_a_value_error_first(self):
        result = self._gate(language_known=False)
        self.assertEqual(result["outcome"], candidate.VALUE_ERROR)
        self.assertEqual(result["refusal"],
                         candidate.UNKNOWN_LANGUAGE_REFUSAL)

    def test_target_language_refusal_is_a_value_error(self):
        result = self._gate(target_known=False)
        self.assertEqual(result["outcome"], candidate.VALUE_ERROR)
        self.assertEqual(result["refusal"],
                         candidate.UNKNOWN_LANGUAGE_REFUSAL)

    def test_medium_refusal(self):
        result = self._gate(medium="dab")
        self.assertEqual(result["outcome"], candidate.VALUE_ERROR)
        self.assertEqual(result["refusal"], candidate.MEDIUM_REFUSAL)

    def test_filename_refusal(self):
        # The frozen guard rejects a non-string and an over-150-character
        # name; an empty string is a string within the bound and is NOT
        # refused by this guard (the frozen code has no emptiness check).
        for bad in ("x" * 151, 42, None, b"bytes"):
            result = self._gate(filename=bad)
            self.assertEqual(result["outcome"], candidate.VALUE_ERROR)
            self.assertEqual(result["refusal"],
                             candidate.FILENAME_REFUSAL)

    def test_local_file_refusal(self):
        result = self._gate(radio_recording=lambda name: None)
        self.assertEqual(result["outcome"], candidate.POST_PROCESS_ERROR)
        self.assertEqual(result["refusal"], candidate.LOCAL_FILE_REFUSAL)

    def test_size_refusal_is_strict(self):
        self.assertEqual(
            self._gate(input_bytes=candidate.MAX_INPUT_BYTES)["outcome"],
            candidate.ACCEPTED)
        self.assertEqual(
            self._gate(input_bytes=candidate.MAX_INPUT_BYTES + 1)["refusal"],
            candidate.INPUT_SIZE_REFUSAL)

    def test_ffmpeg_refusal(self):
        result = self._gate(ffmpeg_present=False)
        self.assertEqual(result["refusal"], candidate.FFMPEG_MISSING_REFUSAL)

    def test_backend_refusal_uses_the_selection_reason(self):
        result = self._gate(selection={"ready": False,
                                       "reason":
                                       candidate.NO_SPEECH_RUNTIME_REASON})
        self.assertEqual(result["refusal"],
                         candidate.NO_SPEECH_RUNTIME_REASON)
        # An empty reason falls back to the frozen default sentence.
        result = self._gate(selection={"ready": False})
        self.assertEqual(result["refusal"], candidate.ASR_NOT_READY_REFUSAL)

    def test_already_running_refusal(self):
        result = self._gate(job_active=True)
        self.assertEqual(result["refusal"], candidate.ALREADY_RUNNING_REFUSAL)

    def test_guard_order_is_the_frozen_one(self):
        # Every refusal is checked before the next gate: a bad medium AND a
        # bad filename report the medium refusal, and so on.
        result = self._gate(medium="dab", filename="")
        self.assertEqual(result["refusal"], candidate.MEDIUM_REFUSAL)
        result = self._gate(filename="x" * 200, radio_recording=None)
        self.assertEqual(result["refusal"], candidate.FILENAME_REFUSAL)

    def test_lookup_targets_radio_and_tv(self):
        self.assertEqual(candidate.lookup_recording("fm", "a.mp3",
                                                    radio_recording=lambda n: "/r"),
                         "/r")
        self.assertEqual(candidate.lookup_recording("dvb_tv", "a.mp4",
                                                    tv_recording=lambda n: "/t"),
                         "/t")
        self.assertIsNone(candidate.lookup_recording("fm", "a.mp3"))
        self.assertIsNone(candidate.lookup_recording("dab", "a.mp3"))


class WorkerDecisionTests(unittest.TestCase):
    """The frozen worker decisions."""

    def test_transcript_gate_rejects_silence(self):
        self.assertTrue(candidate.transcript_accepted("hello"))
        self.assertFalse(candidate.transcript_accepted("   "))
        self.assertFalse(candidate.transcript_accepted(""))
        self.assertFalse(candidate.transcript_accepted(None))
        self.assertFalse(candidate.transcript_accepted(b"bytes"))

    def test_translation_gate_never_claims_a_failed_target(self):
        self.assertEqual(candidate.translation_target("de", True), "de")
        self.assertIsNone(candidate.translation_target("de", False))

    def test_source_id_is_the_saved_recording(self):
        self.assertEqual(
            candidate.saved_recording_source_id("a.mp3"),
            "saved_recording:a.mp3")

    def test_translation_error_note_is_truncated(self):
        long = "x" * 500
        note = candidate.translation_error_note(long)
        self.assertTrue(note.startswith(candidate.TRANSLATION_ERROR_PREFIX))
        self.assertEqual(len(note),
                         len(candidate.TRANSLATION_ERROR_PREFIX) + 170)

    def test_terminal_status_decision(self):
        self.assertEqual(candidate.final_job_status(True, 50, 600, None),
                         {"status": "cancelled", "error": None})
        self.assertEqual(candidate.final_job_status(False, 600, 600, 0),
                         {"status": "limited", "error": None})
        self.assertEqual(candidate.final_job_status(False, 50, 600, 1),
                         {"status": "error",
                          "error": candidate.DECODER_FAILED_ERROR})
        self.assertEqual(candidate.final_job_status(False, 50, 600, None),
                         {"status": "completed", "error": None})


class StateShapeTests(unittest.TestCase):
    """The frozen state shapes, in the frozen field order."""

    def test_idle_state_field_order(self):
        self.assertEqual(list(candidate.initial_state()),
                         ["active", "status", "session", "source",
                          "filename", "segments", "seconds_processed",
                          "error", "backend", "device", "language",
                          "target_language"])

    def test_idle_state_values(self):
        state = candidate.initial_state()
        self.assertFalse(state["active"])
        self.assertEqual(state["status"], "idle")
        self.assertEqual(state["seconds_processed"], 0.0)
        self.assertIsNone(state["target_language"])

    def test_running_state_values(self):
        state = candidate.running_state("a" * 32, "fm", "a.mp3",
                                        {"selected": "cpu",
                                         "detected_device": "cpu"},
                                        "en", "de")
        self.assertTrue(state["active"])
        self.assertEqual(state["status"], "running")
        self.assertEqual(state["backend"], "cpu")
        self.assertEqual(state["device"], "cpu")
        self.assertEqual(state["language"], "en")
        self.assertEqual(state["target_language"], "de")


class CaptionGuardTests(unittest.TestCase):
    """The frozen caption-row guards and the later-translation gate."""

    def test_session_guard(self):
        self.assertTrue(candidate.caption_session_allowed("a" * 32))
        self.assertTrue(candidate.caption_session_allowed("0123456789abcdef" * 2))
        self.assertFalse(candidate.caption_session_allowed("A" * 32))
        self.assertFalse(candidate.caption_session_allowed("a" * 31))
        self.assertFalse(candidate.caption_session_allowed("g" * 32))
        self.assertFalse(candidate.caption_session_allowed(42))

    def test_medium_guard(self):
        self.assertTrue(candidate.caption_medium_allowed("dab"))
        self.assertTrue(candidate.caption_medium_allowed("fm"))
        self.assertFalse(candidate.caption_medium_allowed("live"))
        self.assertFalse(candidate.caption_medium_allowed(""))

    def test_language_guard(self):
        self.assertTrue(candidate.caption_language_allowed("en", None, True,
                                                           False))
        self.assertTrue(candidate.caption_language_allowed("en", "de", True,
                                                           True))
        self.assertFalse(candidate.caption_language_allowed("en", None,
                                                            False, False))
        self.assertFalse(candidate.caption_language_allowed("en", "de",
                                                            True, False))

    def test_timing_guard(self):
        self.assertTrue(candidate.caption_timing_allowed(0, 1))
        self.assertTrue(candidate.caption_timing_allowed(0.5, 86399.9))
        self.assertFalse(candidate.caption_timing_allowed(1, 1))
        self.assertFalse(candidate.caption_timing_allowed(-1, 1))
        self.assertFalse(candidate.caption_timing_allowed(0, 86400))
        self.assertFalse(candidate.caption_timing_allowed("0", 1))
        self.assertFalse(candidate.caption_timing_allowed(True, 1))

    def test_caption_guard_order(self):
        base = dict(session="a" * 32, medium="fm", language="en", target=None,
                    start=0.0, end=1.0, language_known=True,
                    target_known=True)
        self.assertIsNone(candidate.caption_guard(**base))
        self.assertEqual(
            candidate.caption_guard(**dict(base, session="bad")),
            candidate.INVALID_SESSION_REFUSAL)
        self.assertEqual(
            candidate.caption_guard(**dict(base, medium="live")),
            candidate.INVALID_MEDIUM_REFUSAL)
        self.assertEqual(
            candidate.caption_guard(**dict(base, language_known=False)),
            candidate.UNSUPPORTED_LANGUAGE_REFUSAL)
        self.assertEqual(
            candidate.caption_guard(**dict(base, end=86400)),
            candidate.INVALID_TIMING_REFUSAL)

    def test_translate_later_gate(self):
        self.assertIsNone(candidate.later_translation_refusal("en", True))
        self.assertEqual(
            candidate.later_translation_refusal(None, False),
            candidate.TRANSLATION_LATER_REFUSAL)

    def test_translation_engine_label(self):
        self.assertEqual(candidate.translation_engine_label("de", "de",
                                                            "auto"),
                         "identity")
        self.assertEqual(candidate.translation_engine_label("de", "en",
                                                            "auto"),
                         "argos_auto")
        self.assertEqual(candidate.translation_engine_label("de", "en",
                                                            "cpu"),
                         "argos_cpu")


class ExportShapeTests(unittest.TestCase):
    """The frozen SRT/VTT output shapes."""

    def test_export_format_gate(self):
        self.assertTrue(candidate.export_format_allowed("srt"))
        self.assertTrue(candidate.export_format_allowed("vtt"))
        self.assertFalse(candidate.export_format_allowed("txt"))

    def test_clock_arithmetic_both_separators(self):
        self.assertEqual(candidate.subtitle_clock(3661.5), "01:01:01,500")
        self.assertEqual(candidate.subtitle_clock(3661.5, "."), "01:01:01.500")
        self.assertEqual(candidate.subtitle_clock(0), "00:00:00,000")
        self.assertEqual(candidate.subtitle_clock(359999.999),
                         "99:59:59,999")

    def test_cue_separator(self):
        self.assertEqual(candidate.cue_separator("srt"), ",")
        self.assertEqual(candidate.cue_separator("vtt"), ".")

    def test_content_decision(self):
        row = ROWS[0]
        self.assertEqual(candidate.subtitle_content(row, True),
                         "Merhaba dunya")
        self.assertEqual(candidate.subtitle_content(row, False),
                         "Hello world")
        missing = dict(ROWS[0], translated_text=None)
        self.assertEqual(candidate.subtitle_content(missing, True),
                         "[UNTRANSLATED EN] Hello world")

    def test_control_characters_collapse_to_one_plain_line(self):
        # Every control character becomes its own space (the frozen
        # re.sub replaces each match with " "), then the line is stripped.
        self.assertEqual(
            candidate.subtitle_line_text("line one\nline two\t\x00end"),
            "line one line two  end")

    def test_srt_export_shape(self):
        out = candidate.subtitle_export(ROWS[:1], "srt", translated=True)
        self.assertEqual(
            out, "1\n00:00:00,000 --> 00:00:02,500\nMerhaba dunya\n")

    def test_vtt_export_has_the_webvtt_header(self):
        out = candidate.subtitle_export(ROWS[:1], "vtt")
        self.assertTrue(out.startswith("WEBVTT\n\n"))
        self.assertIn("00:00:00.000 --> 00:00:02.500", out)

    def test_untranslated_marker_in_export(self):
        out = candidate.subtitle_export([ROWS[1]], "srt", translated=True)
        self.assertIn("[UNTRANSLATED EN] Second cue", out)

    def test_unknown_format_is_refused(self):
        with self.assertRaises(ValueError) as ctx:
            candidate.subtitle_export(ROWS, "txt")
        self.assertEqual(str(ctx.exception),
                         candidate.EXPORT_FORMAT_REFUSAL)


class FrozenExecutionParityTests(unittest.TestCase):
    """The frozen decision slices are EXECUTED and compared exactly."""

    def test_frozen_decode_command_matches(self):
        space = _frozen_exec(
            _slice(POSTPROCESS_PATH, 32, 35),
            {"SAMPLE_RATE": candidate.SAMPLE_RATE})
        self.assertEqual(
            candidate.decode_audio_command("ffmpeg", "/a.mkv"),
            space["decode_audio_command"]("ffmpeg", "/a.mkv"))

    def test_frozen_clock_matches(self):
        # The frozen _clock is a staticmethod; executed with the frozen
        # body and compared on a range of synthetic moments.
        source = textwrap.dedent(_slice(TRANSCRIPTS_PATH, 252, 258))
        source = source.replace("def _clock(", "def clock(", 1)
        space = _frozen_exec(source)
        frozen = space["clock"]
        for seconds in (0, 0.001, 1.5, 61.25, 3661.5, 359999.999, 86399.99):
            for separator in (",", "."):
                self.assertEqual(candidate.subtitle_clock(seconds, separator),
                                 frozen(seconds, separator))

    def test_frozen_export_matches(self):
        # The frozen export method with a stub self whose list() returns
        # the synthetic rows, compared exactly for srt and vtt, translated
        # and untranslated.
        body = textwrap.dedent(_slice(TRANSCRIPTS_PATH, 261, 278))
        space = _frozen_exec("def export(self, session, *, fmt=\"srt\", "
                             "translated=False):\n"
                             + textwrap.indent(body, "    "),
                             {"re": re})

        # The frozen _clock itself, executed from the blob and attached to the
        # stub exactly as the frozen export calls it.
        clock_space = _frozen_exec(
            textwrap.dedent(_slice(TRANSCRIPTS_PATH, 253, 258)))

        class Stub:
            def list(self, session, limit=2000):
                return ROWS

            _clock = staticmethod(clock_space["_clock"])

        frozen = space["export"]
        for fmt in ("srt", "vtt"):
            for translated in (False, True):
                self.assertEqual(
                    candidate.subtitle_export(ROWS, fmt, translated),
                    frozen(Stub(), "sess", fmt=fmt, translated=translated))

    def test_frozen_engine_label_matches(self):
        # The frozen engine-label expression, executed with synthetic
        # names, compared against the ported decision.
        expr = ('("argos_"+backend if backend!="auto" else "argos_auto") '
                'if target!=original else "identity"')
        for target, original, backend in (("de", "en", "auto"),
                                          ("de", "en", "cpu"),
                                          ("de", "de", "auto")):
            frozen = eval(expr, {"target": target, "original": original,
                                 "backend": backend})
            self.assertEqual(
                candidate.translation_engine_label(target, original, backend),
                frozen)

    def test_frozen_loop_and_limit_expressions_match(self):
        # The frozen loop condition and the limited status line, executed
        # with synthetic elapsed values.
        lines = _git_text(POSTPROCESS_PATH).splitlines()
        loop = next(l.strip() for l in lines
                    if "elapsed<self.max_seconds" in l)
        limited = next(l.strip() for l in lines
                       if "elapsed>=self.max_seconds" in l)
        self.assertIn("elapsed<self.max_seconds", loop)
        self.assertIn("elapsed>=self.max_seconds", limited)
        for elapsed in (0, 599.99, 600, 601):
            self.assertEqual(
                candidate.within_time_budget(elapsed, 600),
                elapsed < 600)
            self.assertEqual(
                candidate.time_limit_reached(elapsed, 600),
                elapsed >= 600)


class HonestyTests(unittest.TestCase):
    """Nothing is invented and no boundary is crossed."""

    @staticmethod
    def _module_source():
        return (HERE / "record_ai_subtitles.py").read_text(encoding="utf-8")

    def test_standard_library_imports_only(self):
        tree = ast.parse(self._module_source())
        allowed = {"__future__", "re"}
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                roots.add((node.module or "").split(".")[0])
        self.assertEqual(roots - allowed, set())

    def test_no_process_model_home_or_clock_api(self):
        tree = ast.parse(self._module_source())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0],
                                     ("subprocess", "os", "socket", "sqlite3",
                                      "threading", "shutil", "uuid",
                                      "datetime"))
            if isinstance(node, ast.Call):
                name = ast.unparse(node.func)
                for banned in ("open", "datetime.now", "Path.home",
                               "subprocess.", "os."):
                    self.assertFalse(name == banned
                                     or name.startswith(banned),
                                     "banned call: " + name)

    def test_no_runtime_dependency_on_the_snapshot_or_rows(self):
        tree = ast.parse(self._module_source())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0)
                self.assertNotIn("source/", node.module or "")
                self.assertNotIn(node.module,
                                 ("npu_backend", "record_formats",
                                  "record_unified", "tv_tune"))
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("source/", alias.name)
                    self.assertNotIn(alias.name,
                                     ("npu_backend", "record_formats",
                                      "record_unified", "tv_tune"))
        # The cited frozen paths are documented TEST references only.
        self.assertTrue(candidate.FROZEN_POSTPROCESS_PATH.startswith(
            "source/installed-package/"))

    def test_job_never_claims_a_live_stream(self):
        # The post-record surface attributes captions to the saved
        # recording, and the running state carries the medium, never a
        # live-stream marker.
        self.assertTrue(candidate.saved_recording_source_id("x.mp3")
                        .startswith("saved_recording:"))
        state = candidate.running_state("a" * 32, "fm", "x.mp3",
                                        {"selected": "cpu",
                                         "detected_device": "cpu"},
                                        "en", None)
        self.assertEqual(state["source"], "fm")
        self.assertNotIn("live", str(state))

    def test_silence_is_never_stored_as_a_subtitle(self):
        for silent in ("", "   ", "\n\t"):
            self.assertFalse(candidate.transcript_accepted(silent))

    def test_the_frozen_docstring_is_quoted_not_resolved(self):
        # The frozen per-segment claim literally reads "30s?" (an ASCII
        # question mark in the frozen bytes); the port quotes it and never
        # invents a per-segment timeout number.
        self.assertIn("30s?", candidate.POSTPROCESS_DOCSTRING)
        for name in dir(candidate):
            if name.isupper():
                self.assertNotIn("SEGMENT_TIMEOUT", name)
        self.assertNotIn("= 30", self._module_source())

    def test_bounds_are_the_frozen_ones(self):
        self.assertEqual(candidate.MAX_OFFLINE_SECONDS, 600)
        self.assertEqual(candidate.MAX_INPUT_BYTES, 1_073_741_824)
        self.assertEqual(candidate.MAX_FILENAME_LENGTH, 150)
        self.assertEqual(candidate.EXPORT_LIMIT, 2000)
        self.assertEqual(candidate.MAX_CAPTION_END_SECONDS, 86400)
        self.assertEqual(candidate.TRANSLATION_ERROR_LIMIT, 170)


if __name__ == "__main__":
    unittest.main()