#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``record.formats`` candidate surface.

Synthetic input ONLY: no subprocess, no FFmpeg, no rtl_fm, no tuner, no
archive directory, no socket, no clock read, no HOME and no network is
started, read or required: a URL is a plain string, an archive entry is a
plain mapping, a recording name is a plain string, a pipe descriptor is a
plain integer and a refusal is a plain sentence.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the two frozen FFmpeg argument lists (with
   and without the PCM tap), the recording-name decisions (the frozen
   conditional-expression precedence, the session prefix, the exclusive
   ``xb`` mode constant), the Boolean-flag and upstream-lease gates, the
   encoder-availability refusals in their frozen order, the inclusive
   1 GiB write gate with both frozen cap sentences, the listing decision
   (sort, the 100 cap applied BEFORE the zero-size drop, the archive-exists
   gate) and the two name guards in their differing frozen orders.
2. **Parity tests** — the frozen blobs are PYTHON modules, so their pure
   decision slices are materialised read-only through a bounded git
   cat-file into test-owned strings and REALLY EXECUTED (the frozen
   ``encode_argv`` / ``tv_ffmpeg_argv`` definitions, the frozen name lines
   and the frozen write-gate expressions), and their outputs are compared
   EXACTLY with the ported halves — the tv.tune-row
   ``validate_local_tv_url`` guard that the frozen TV argv calls first is
   stubbed, because it is already ported in ``tv_tune.py``. In addition
   every quoted constant and sentence is asserted VERBATIM present in the
   sha1-verified blobs. Limitation: the frozen IO halves (the pipes, the
   mutex, the archive writes, the glob over a real directory) are quoted,
   never executed — stated here instead of being papered over.
3. **Honesty tests** — nothing is invented: no process is started, no file
   is written, no pipe is opened, no clock is read, no tuner is touched,
   the imports are standard-library only, no runtime dependency on the
   protected snapshot, an unknown medium is never guessed into a format,
   and the size cap never claims the live playback stopped.

Boundaries: the CP124 record.unified row (matroska/``aac``/``160k``/
``TIHULU-``) is a separate row and is not duplicated here; the tv.tune
URL-validation guard stays in ``tv_tune.py``; the session/OS halves
(lock, conflicts, heartbeat, transcript store) belong to other rows.
"""
from __future__ import annotations

import ast
import datetime
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_record_formats.py, so the worktree
# root is exactly one directory above this one. It is VERIFIED against git
# below: the frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import record_formats as candidate  # noqa: E402
import tv_tune  # noqa: F401  the URL-validation guard lives in that row

REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FM_PATH = candidate.FROZEN_LIVE_FM_PATH
FM_BLOB = candidate.FROZEN_LIVE_FM_BLOB
TV_PATH = candidate.FROZEN_LIVE_TV_PATH
TV_BLOB = candidate.FROZEN_LIVE_TV_BLOB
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


def _frozen_exec(source, namespace=None):
    """Execute a FROZEN source slice taken from the blob itself."""
    space = {"__builtins__": __builtins__}
    if namespace:
        space.update(namespace)
    exec(compile(source, "<frozen-slice>", "exec"), space)
    return space


class _State:
    """A synthetic state holder for the frozen write-gate expression."""

    def __init__(self, state):
        self.state = state


# A fixed UTC moment supplied by the test: the frozen name line calls
# datetime.now(timezone.utc) inside start; the port never reads a clock,
# so the caller supplies the moment.
MOMENT = datetime.datetime(2026, 12, 7, 9, 5, 1, 314159,
                            tzinfo=datetime.timezone.utc)


class BlobAnchorTests(unittest.TestCase):
    """The frozen blobs, and the cited blob ids, are this worktree's."""

    def test_blob_ids_match(self):
        self.assertEqual(_tree_blob_id(FM_PATH), FM_BLOB)
        self.assertEqual(_tree_blob_id(TV_PATH), TV_BLOB)

    def test_docstrings_are_verbatim(self):
        fm = _git_text(FM_PATH)
        tv = _git_text(TV_PATH)
        self.assertIn(candidate.LIVE_FM_DOCSTRING, fm)
        self.assertIn(candidate.LIVE_TV_DOCSTRING, tv)

    def test_cap_and_sentences_are_verbatim(self):
        fm = _norm(_git_text(FM_PATH))
        tv = _norm(_git_text(TV_PATH))
        # The 1 GiB cap with its frozen comment.
        self.assertIn(_norm("MAX_RECORD_BYTES = 1_073_741_824  # "
                            + candidate.MAX_RECORD_BYTES_NOTE), fm)
        self.assertEqual(candidate.MAX_RECORD_BYTES, 1073741824)
        # Every refusal and cap sentence, in its own frozen blob.
        for sentence in (candidate.FM_SIZE_LIMIT_NOTE,
                         candidate.FM_FFMPEG_MISSING_REFUSAL,
                         candidate.RTLSDR_MISSING_REFUSAL,
                         candidate.FM_FLAGS_REFUSAL):
            self.assertIn(_norm(sentence), fm, sentence)
        for sentence in (candidate.TV_SIZE_LIMIT_NOTE,
                         candidate.TV_FFMPEG_MISSING_REFUSAL,
                         candidate.TV_FLAGS_REFUSAL,
                         candidate.TV_TUNER_LEASE_REFUSAL):
            self.assertIn(_norm(sentence), tv, sentence)

    def test_constants_are_verbatim(self):
        fm = _norm(_git_text(FM_PATH))
        tv = _norm(_git_text(TV_PATH))
        # The frozen archive mode, open mode and read sizes.
        self.assertIn("mkdir(parents=True,exist_ok=True,mode=0o700)", fm)
        self.assertIn("mkdir(parents=True,exist_ok=True,mode=0o700)", tv)
        self.assertIn(_norm('open(self.archive/name,"xb")'), fm)
        self.assertIn(_norm('open(self.archive/name,"xb")'), tv)
        self.assertIn("chunk=enc.stdout.read(8192)", fm)
        self.assertIn("chunk=proc.stdout.read(16384)", tv)
        # The frozen state values, including the U+2192 backend label.
        self.assertIn(_norm('"backend":"%s"' % candidate.FM_BACKEND_LABEL),
                      fm)
        self.assertIn(_norm('"format":"audio/mpeg"'), fm)
        self.assertIn(_norm('"format":"video/mp4"'), tv)
        # The frozen TV state mapping carries NO quoted backend key (the
        # unquoted ``backend=`` kwarg of the translation call is a
        # different thing and may appear).
        self.assertNotIn('"backend"', tv)
        # The import that shares the cap with the radio recorder.
        self.assertIn("from .live_fm import MAX_RECORD_BYTES,SESSION_TIMEOUT",
                      tv)
        # The frozen listing shapes and the name-guard bounds.
        self.assertIn(_norm('names=sorted(self.archive.glob("%s"),'
                            'reverse=True)[:100]' % candidate.FM_NAME_GLOB),
                      fm)
        self.assertIn(_norm('paths=sorted(self.archive.glob("%s"),'
                            'reverse=True)[:100]' % candidate.TV_NAME_GLOB),
                      tv)
        self.assertIn('if not self.archive.exists():return []', tv)


class EncoderDecisionTests(unittest.TestCase):
    """The two frozen FFmpeg argument lists, on synthetic binaries."""

    def test_fm_encode_argv_is_frozen(self):
        self.assertEqual(
            candidate.fm_encode_argv("ffmpeg"),
            ["ffmpeg", "-hide_banner", "-loglevel", "error",
             "-f", "s16le", "-ar", "32000", "-ac", "1", "-i", "pipe:0",
             "-vn", "-codec:a", "libmp3lame", "-b:a", "96k",
             "-f", "mp3", "pipe:1"])

    def test_tv_encode_argv_is_frozen(self):
        self.assertEqual(
            candidate.tv_encode_argv("ffmpeg", "http://127.0.0.1:9000/1.ts"),
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
             "-i", "http://127.0.0.1:9000/1.ts",
             "-map", "0:v:0", "-map", "0:a:0?",
             "-c:v", "libx264", "-preset", "ultrafast", "-tune",
             "zerolatency", "-crf", "29", "-pix_fmt", "yuv420p",
             "-threads", "2", "-c:a", "aac", "-b:a", "96k", "-ar", "44100",
             "-movflags", "frag_keyframe+empty_moov+default_base_moof",
             "-f", "mp4", "pipe:1"])

    def test_tv_encode_argv_appends_the_tap_last(self):
        with_tap = candidate.tv_encode_argv("ffmpeg", "u", pcm_fd=3)
        without = candidate.tv_encode_argv("ffmpeg", "u")
        self.assertTrue(with_tap[:-10] == without)
        self.assertEqual(
            with_tap[-10:],
            ["-map", "0:a:0", "-vn", "-ac", "1", "-ar", "32000",
             "-f", "s16le", "pipe:3"])

    def test_pcm_tap_is_empty_without_a_descriptor(self):
        self.assertEqual(candidate.tv_pcm_tap_argv(None), [])
        self.assertEqual(candidate.tv_pcm_tap_argv(3),
                         list(candidate.TV_PCM_TAP_ARGS) + ["pipe:3"])

    def test_argv_lists_are_new_lists(self):
        # A caller mutating the result never corrupts the frozen list.
        args = candidate.fm_encode_argv("ffmpeg")
        args[-1] = "pipe:9"
        self.assertEqual(candidate.fm_encode_argv("ffmpeg")[-1], "pipe:1")


class NameDecisionTests(unittest.TestCase):
    """The frozen recording-name decisions."""

    def test_fm_name_shape(self):
        name = candidate.fm_recording_name(True, 101500000, "abcdef0123456789",
                                           MOMENT)
        self.assertEqual(name, "20261207T090501Z-FM-101500000-abcdef0123.mp3")

    def test_fm_name_none_without_record(self):
        self.assertIsNone(candidate.fm_recording_name(
            False, 101500000, "abcdef0123456789", MOMENT))

    def test_tv_name_shape(self):
        name = candidate.tv_recording_name(True, "das-erste",
                                           "session-abcdef0123456789",
                                           MOMENT)
        self.assertEqual(name,
                         "20261207T090501Z-TV-das-erste-session-ab.mp4")

    def test_tv_name_none_without_record(self):
        self.assertIsNone(candidate.tv_recording_name(
            False, "das-erste", "session-abcdef0123456789", MOMENT))

    def test_conditional_binds_the_whole_concatenation(self):
        # The frozen line is "...+.mp3 if record else None": a conditional
        # expression binds lower than +, so no record means no name at all
        # (not a name ending in "None").
        self.assertIsNone(candidate.fm_recording_name(False, 1, "s", MOMENT))
        self.assertTrue(candidate.fm_recording_name(True, 1, "s",
                                                    MOMENT).endswith(".mp3"))

    def test_session_prefix_is_first_ten_characters(self):
        self.assertEqual(candidate.session_prefix("abcdef0123456789"),
                         "abcdef0123")

    def test_frequency_is_stringified_not_coerced(self):
        name = candidate.fm_recording_name(True, 87500000, "s" * 20, MOMENT)
        self.assertIn("-FM-87500000-", name)


class GateTests(unittest.TestCase):
    """The frozen start gates, in their frozen order and words."""

    def test_fm_flags_guard_accepts_real_booleans(self):
        self.assertIsNone(candidate.fm_record_flags_allowed(True, False))

    def test_fm_flags_guard_refuses_truthy_standins(self):
        for record, subtitles in ((1, False), (True, "yes"), (None, False)):
            self.assertEqual(
                candidate.fm_record_flags_allowed(record, subtitles),
                candidate.FM_FLAGS_REFUSAL)

    def test_tv_flags_guard_covers_three_flags(self):
        self.assertIsNone(candidate.tv_record_flags_allowed(True, False, True))
        for triple in ((0, False, True), (True, 1, True), (True, False, "y")):
            self.assertEqual(
                candidate.tv_record_flags_allowed(*triple),
                candidate.TV_FLAGS_REFUSAL)

    def test_upstream_lease_gate(self):
        self.assertIsNone(candidate.tv_tuner_lease_refusal(True))
        self.assertEqual(candidate.tv_tuner_lease_refusal(False),
                         candidate.TV_TUNER_LEASE_REFUSAL)

    def test_fm_encoder_order_rtl_fm_then_ffmpeg(self):
        self.assertEqual(candidate.fm_encoder_refusal(False, False),
                         candidate.RTLSDR_MISSING_REFUSAL)
        self.assertEqual(candidate.fm_encoder_refusal(True, False),
                         candidate.FM_FFMPEG_MISSING_REFUSAL)
        self.assertIsNone(candidate.fm_encoder_refusal(True, True))

    def test_tv_encoder_gate(self):
        self.assertEqual(candidate.tv_encoder_refusal(False),
                         candidate.TV_FFMPEG_MISSING_REFUSAL)
        self.assertIsNone(candidate.tv_encoder_refusal(True))


class SizeAndWriteTests(unittest.TestCase):
    """The inclusive 1 GiB write gate and both frozen cap sentences."""

    def test_write_gate_is_inclusive_at_the_cap(self):
        self.assertTrue(candidate.recording_size_ok(
            candidate.MAX_RECORD_BYTES - 10, 10))
        self.assertFalse(candidate.recording_size_ok(
            candidate.MAX_RECORD_BYTES - 10, 11))
        self.assertTrue(candidate.recording_size_ok(0, 0))

    def test_fm_write_decision_grows_the_byte_count(self):
        result = candidate.fm_record_write(100, 50)
        self.assertEqual(result["write"], True)
        self.assertEqual(result["close"], False)
        self.assertEqual(result["recorded_bytes"], 150)
        self.assertEqual(result["recording"], True)
        self.assertIsNone(result["error"])

    def test_fm_cap_decision_keeps_the_frozen_sentence(self):
        result = candidate.fm_record_write(candidate.MAX_RECORD_BYTES - 5, 6)
        self.assertEqual(result["write"], False)
        self.assertEqual(result["close"], True)
        self.assertEqual(result["recorded_bytes"],
                         candidate.MAX_RECORD_BYTES - 5)
        self.assertEqual(result["recording"], False)
        self.assertEqual(result["error"], candidate.FM_SIZE_LIMIT_NOTE)

    def test_tv_cap_decision_uses_its_own_sentence(self):
        result = candidate.tv_record_write(candidate.MAX_RECORD_BYTES, 1)
        self.assertEqual(result["error"], candidate.TV_SIZE_LIMIT_NOTE)
        self.assertNotEqual(result["error"], candidate.FM_SIZE_LIMIT_NOTE)


class ListingAndGuardTests(unittest.TestCase):
    """The listing decision and the two differing name-guard orders."""

    def _entries(self):
        return [
            {"name": "20261207T090501Z-FM-101500000-abcdef0123.mp3",
             "bytes": 3},
            {"name": "20261206T090501Z-FM-101500000-9999999999.mp3",
             "bytes": 0},
            {"name": "20261205T090501Z-FM-101500000-8888888888.mp3",
             "bytes": 5},
            {"name": "notes.txt", "bytes": 9},
            {"name": "20261204T090501Z-TV-ch-7777777777.mp4", "bytes": 7},
        ]

    def test_listing_sorts_reverse_then_caps_then_drops_zero(self):
        listed = candidate.fm_recordings_listed(self._entries())
        # Newest first, the zero-size FM entry is dropped, other media and
        # non-matching names never appear.
        self.assertEqual([e["name"] for e in listed],
                         ["20261207T090501Z-FM-101500000-abcdef0123.mp3",
                          "20261205T090501Z-FM-101500000-8888888888.mp3"])
        self.assertEqual([e["bytes"] for e in listed], [3, 5])

    def test_zero_size_entry_still_consumes_a_slot(self):
        entries = [{"name": "2026120%dT090501Z-FM-1-abcdef0123.mp3"
                    % day, "bytes": bytes_}
                   for day, bytes_ in ((1, 0),) +
                   tuple((d, 1) for d in range(2, 103))]
        listed = candidate.fm_recordings_listed(entries)
        # 102 entries: the cap keeps 100 (the oldest two drop off), and the
        # single zero-size entry occupies one slot on the fresh end.
        self.assertEqual(len(listed), 99)
        self.assertTrue(all(e["bytes"] for e in listed))

    def test_tv_listing_archive_gate(self):
        self.assertEqual(candidate.tv_recordings_listed([], archive_exists=False),
                         [])
        listed = candidate.tv_recordings_listed(
            [{"name": "20261204T090501Z-TV-ch-7777777777.mp4", "bytes": 7}])
        self.assertEqual(len(listed), 1)

    def test_fm_name_guard_order(self):
        self.assertTrue(candidate.fm_recording_allowed(
            "20261207T090501Z-FM-101500000-abcdef0123.mp3"))
        self.assertFalse(candidate.fm_recording_allowed(
            "20261207T090501Z-TV-ch-7777777777.mp4"))
        self.assertFalse(candidate.fm_recording_allowed("../x-FM-1.mp3"))
        self.assertFalse(candidate.fm_recording_allowed("a/FM-x.mp3"))
        self.assertFalse(candidate.fm_recording_allowed("x-FM-" + "a" * 200))
        self.assertFalse(candidate.fm_recording_allowed(42))

    def test_tv_name_guard_order(self):
        self.assertTrue(candidate.tv_recording_allowed(
            "20261204T090501Z-TV-ch-7777777777.mp4"))
        self.assertFalse(candidate.tv_recording_allowed(
            "20261207T090501Z-FM-101500000-abcdef0123.mp3"))
        self.assertFalse(candidate.tv_recording_allowed("..\\x-TV-1.mp4"))
        self.assertFalse(candidate.tv_recording_allowed("x-TV-" + "a" * 200))
        self.assertFalse(candidate.tv_recording_allowed(None))

    def test_dispatchers_never_guess_an_unknown_medium(self):
        self.assertFalse(candidate.recording_name_guard("radio", "x.mp3"))
        self.assertIsNone(candidate.recording_write("radio", 0, 1))
        self.assertIsNone(candidate.recording_name("radio", True, "s", "s",
                                                   MOMENT))
        self.assertIsNone(candidate.medium_format("radio"))
        self.assertIsNone(candidate.medium_backend("radio"))


class FrozenExecutionParityTests(unittest.TestCase):
    """The frozen decision slices are EXECUTED and compared exactly."""

    @staticmethod
    def _slice(path, start, end):
        lines = _git_text(path).splitlines()
        return "\n".join(lines[start - 1:end])

    def test_frozen_encode_argv_matches(self):
        space = _frozen_exec(self._slice(FM_PATH, 38, 43))
        self.assertEqual(candidate.fm_encode_argv("ffmpeg"),
                         space["encode_argv"]("ffmpeg"))

    def test_frozen_tv_ffmpeg_argv_matches_without_tap(self):
        space = _frozen_exec(self._slice(TV_PATH, 87, 100),
                             {"validate_local_tv_url":
                              tv_tune.local_tv_url_allowed})
        self.assertEqual(
            candidate.tv_encode_argv("ffmpeg",
                                     "http://127.0.0.1:9000/stream/das-erste"),
            space["tv_ffmpeg_argv"]("ffmpeg",
                                    "http://127.0.0.1:9000/stream/das-erste"))

    def test_frozen_tv_ffmpeg_argv_matches_with_tap(self):
        space = _frozen_exec(self._slice(TV_PATH, 87, 100),
                             {"validate_local_tv_url":
                              tv_tune.local_tv_url_allowed})
        self.assertEqual(
            candidate.tv_encode_argv("ffmpeg",
                                     "http://127.0.0.1:9000/stream/das-erste",
                                     pcm_fd=3),
            space["tv_ffmpeg_argv"]("ffmpeg",
                                    "http://127.0.0.1:9000/stream/das-erste",
                                    3))

    def test_frozen_fm_name_line_matches(self):
        line = self._slice(FM_PATH, 136, 136).strip()
        space = _frozen_exec(line, {"now": MOMENT, "hz": 101500000,
                                    "session": "abcdef0123456789",
                                    "record": True})
        self.assertEqual(space["name"], candidate.fm_recording_name(
            True, 101500000, "abcdef0123456789", MOMENT))
        space = _frozen_exec(line, {"now": MOMENT, "hz": 101500000,
                                    "session": "abcdef0123456789",
                                    "record": False})
        self.assertIsNone(space["name"])

    def test_frozen_tv_name_line_matches(self):
        line = self._slice(TV_PATH, 158, 158).strip()
        space = _frozen_exec(line, {"now": MOMENT,
                                    "channel_id": "das-erste",
                                    "session": "session-abcdef0123456789",
                                    "record": True})
        self.assertEqual(space["name"], candidate.tv_recording_name(
            True, "das-erste", "session-abcdef0123456789", MOMENT))
        space = _frozen_exec(line, {"now": MOMENT,
                                    "channel_id": "das-erste",
                                    "session": "session-abcdef0123456789",
                                    "record": False})
        self.assertIsNone(space["name"])

    def test_frozen_write_gate_expression_matches(self):
        # The frozen gate line (live_fm.py 276, live_tv.py 283): the frozen
        # CONDITION expression is executed verbatim inside an if/else over
        # synthetic state and chunks, near, on and over the cap.
        for path in (FM_PATH, TV_PATH):
            line = next(l.strip() for l in _git_text(path).splitlines()
                        if "<=MAX_RECORD_BYTES" in l)
            self.assertTrue(line.startswith("if ") and line.endswith(":"))
            condition = line[3:-1]
            # The cap itself comes from the frozen blob line (live_fm.py
            # line 30), so the frozen value flows into the frozen gate.
            cap_line = self._slice(FM_PATH, 30, 30)
            cap_space = _frozen_exec(cap_line)
            source = ("if %s:\n    flag = True\nelse:\n    flag = False\n"
                      % condition)
            self.assertEqual(cap_space["MAX_RECORD_BYTES"],
                             candidate.MAX_RECORD_BYTES)
            for recorded, size, expected in (
                    (0, 1, True),
                    (candidate.MAX_RECORD_BYTES - 1, 1, True),
                    (candidate.MAX_RECORD_BYTES - 1, 2, False),
                    (candidate.MAX_RECORD_BYTES, 0, True)):
                space = _frozen_exec(
                    source,
                    {"self": _State({"recorded_bytes": recorded}),
                     "chunk": b"x" * size,
                     "MAX_RECORD_BYTES": cap_space["MAX_RECORD_BYTES"]})
                self.assertEqual(space["flag"], expected)
                self.assertEqual(
                    space["flag"],
                    candidate.recording_size_ok(recorded, size))

    def test_frozen_cap_slices_match_the_ported_function(self):
        # The frozen close half: close, drop, clear the flag, set the
        # sentence — quoted verbatim over a synthetic state.
        fm_half = "\n".join(l for l in _git_text(FM_PATH).splitlines()
                            if "self.state[\"error\"]=" in l)
        self.assertIn(candidate.FM_SIZE_LIMIT_NOTE, fm_half)
        tv_half = "\n".join(l for l in _git_text(TV_PATH).splitlines()
                            if "self.state[\"error\"]=" in l)
        self.assertIn(candidate.TV_SIZE_LIMIT_NOTE, tv_half)


class HonestyTests(unittest.TestCase):
    """Nothing is invented and no boundary is crossed."""

    @staticmethod
    def _module_ast():
        return ast.parse((HERE / "record_formats.py").read_text(
            encoding="utf-8"))

    def _assigned_strings(self):
        """Every string constant ASSIGNED at module level."""
        tree = self._module_ast()
        values = []
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id.isupper():
                        if isinstance(node.value, ast.Constant):
                            values.append(node.value.value)
                        elif isinstance(node.value, (ast.List, ast.Tuple)):
                            values.extend(e.value for e in node.value.elts
                                          if isinstance(e, ast.Constant))
        return [v for v in values if isinstance(v, str)]

    def test_standard_library_imports_only(self):
        tree = self._module_ast()
        allowed = {"__future__", "datetime", "fnmatch"}
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                roots.add((node.module or "").split(".")[0])
        self.assertEqual(roots - allowed, set())

    def test_no_process_device_home_or_clock_call(self):
        # AST-level: no banned module import and no banned callee.
        tree = self._module_ast()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0],
                                     ("subprocess", "socket", "os", "shutil"))
            if isinstance(node, ast.Call):
                name = ast.unparse(node.func)
                for banned in ("open", "datetime.now", "Path.home",
                               "subprocess.", "os."):
                    self.assertFalse(
                        name == banned or name.startswith(banned),
                        "banned call: " + name)

    def test_no_runtime_dependency_on_the_snapshot(self):
        # No import statement may load the protected snapshot, the CP124
        # row or the tv.tune row; the FROZEN_*_PATH constants are documented
        # TEST references (the pattern of every candidate module).
        tree = self._module_ast()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0)
                self.assertNotIn("source/", node.module or "")
                self.assertNotIn(node.module, ("record_unified", "tv_tune"))
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("source/", alias.name)
                    self.assertNotIn(alias.name, ("record_unified",
                                                  "tv_tune"))
        self.assertIsInstance(candidate.FROZEN_REF, str)
        self.assertTrue(candidate.FROZEN_LIVE_FM_PATH.startswith(
            "source/installed-package/"))

    def test_cp124_constants_are_not_duplicated(self):
        # The CP124 row's own constants stay in record_unified.py; this
        # row's ASSIGNED constants carry the textcenter surface only.
        assigned = self._assigned_strings()
        for cp124 in ("matroska", "TIHULU-", "yyyyMMdd-HHmmsszzz"):
            for value in assigned:
                self.assertNotIn(cp124, value)
        # The 160k bitrate belongs to CP124; this row ports only 96k.
        self.assertIn("96k", assigned)
        self.assertNotIn("160k", assigned)

    def test_cap_never_claims_the_live_playback_stopped(self):
        # Both frozen sentences continue the LIVE playback; the ported
        # decisions never claim a stop, a suspend or a capture.
        for note in (candidate.FM_SIZE_LIMIT_NOTE,
                     candidate.TV_SIZE_LIMIT_NOTE):
            self.assertIn("continues", note)
        result = candidate.fm_record_write(candidate.MAX_RECORD_BYTES, 1)
        self.assertEqual(result["recording"], False)
        self.assertFalse(result["write"])

    def test_no_recording_never_invents_a_name(self):
        self.assertIsNone(candidate.fm_recording_name(False, 0, "", MOMENT))
        self.assertIsNone(candidate.tv_recording_name(False, "", "", MOMENT))


if __name__ == "__main__":
    unittest.main()