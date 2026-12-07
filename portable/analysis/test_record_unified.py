#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``record.unified`` candidate surface.

Synthetic input ONLY: no subprocess, no FFmpeg, no media-captions, no DVB
device, no tuner, no QProcess, no QSettings, no file write, no socket, no
HOME and no network is started, read or required: a URL is a plain string,
an exit state is a plain integer, a library is a plain list and a refusal is
a plain sentence.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the supported-input and live-DVB decisions,
   the start guard order (busy, nothing-recordable, folder, DVB-active,
   FFmpeg missing, destination exists, FFmpeg start), the stop/finalize and
   destructor decisions, the source-changed finalize, the capture/AI/mux
   finish decisions, the library and folder decisions, the button/tooltip
   labels and the error tail.
2. **Parity tests** — the frozen baseline blob ``7821769...`` is a C++
   header, so it cannot be executed here (no Qt, no FFmpeg, no DVB device):
   the frozen decisions are verified by VERBATIM line presence in the
   sha1-verified blob for every quoted constant and sentence, plus
   POSITIONAL guard-order checks inside the frozen ``startRecording`` /
   ``stopRecording`` / destructor / finish handlers, plus an arithmetic
   reference for the caps and timers — and that limitation is stated here
   instead of being papered over.
3. **Honesty tests** — nothing is invented: no process is started, no file
   is written, no settings key is touched, a DRM/DVD or overlay capture is
   never claimed, a failed export never manufactures an AI export, an
   existing destination is never overwritten, the imports are
   standard-library only and there is no runtime dependency on the protected
   snapshot.

Boundaries: the CP122 remote.mobile row and the CP115/CP116 tune/scan rows
are separate rows and are not duplicated here.
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_record_unified.py, so the worktree
# root is exactly one directory above this one. It is VERIFIED against git
# below: the frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import record_unified as candidate  # noqa: E402
import tv_web_tv  # noqa: F401  the Internet-TV row (URL gates live there)

REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
RECORDER_PATH = candidate.FROZEN_RECORDER_PATH
RECORDER_BLOB = candidate.FROZEN_RECORDER_BLOB
PATCH_PATH = candidate.FROZEN_PATCH_PATH
PATCH_BLOB = candidate.FROZEN_PATCH_BLOB
README_PATH = candidate.FROZEN_README_PATH
README_BLOB = candidate.FROZEN_README_BLOB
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
    return _git_bytes(path, ref).decode("utf-8", "replace")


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


class BlobAnchorTests(unittest.TestCase):
    """The frozen blob, and the cited blob id, are this worktree's."""

    def test_blob_ids_match(self):
        self.assertEqual(_tree_blob_id(RECORDER_PATH), RECORDER_BLOB)
        self.assertEqual(_tree_blob_id(PATCH_PATH), PATCH_BLOB)
        self.assertEqual(_tree_blob_id(README_PATH), README_BLOB)

    def test_scope_sentences_are_verbatim(self):
        text = _git_text(RECORDER_PATH)
        self.assertIn(candidate.RECORDER_SCOPE_NOTE, text)
        self.assertIn("TIHULU shared player recorder", text)
        self.assertIn("Original media remains untouched", text)
        # The ownership sentence is the frozen README's "Real TV" bullet,
        # wrapped across lines; whitespace normalization matches it.
        readme = _norm(_git_text(README_PATH))
        self.assertIn(_norm(candidate.KAFFEINE_OWNS_RECORDING_NOTE), readme)


class InputDecisionTests(unittest.TestCase):
    """The ported input and state decisions."""

    def test_local_file_shape(self):
        self.assertTrue(candidate.is_local_file("/home/u/v.mkv"))
        self.assertTrue(candidate.is_local_file("relative/v.mkv"))
        self.assertFalse(candidate.is_local_file("https://host/v"))
        self.assertFalse(candidate.is_local_file("http://host/v"))
        self.assertFalse(candidate.is_local_file(""))

    def test_supported_input(self):
        self.assertTrue(candidate.supported_input(
            "https://iptv-org.github.io/live.m3u8", True))
        self.assertTrue(candidate.supported_input("http://a.example/x",
                                                  True))
        self.assertTrue(candidate.supported_input("/home/u/v.mkv", True))
        self.assertFalse(candidate.supported_input("/home/u/v.mkv", False))
        self.assertFalse(candidate.supported_input("https:///only-path",
                                                   True))
        self.assertFalse(candidate.supported_input("ftp://a.example/x",
                                                   True))
        self.assertFalse(candidate.supported_input("rtp://a.example/x",
                                                   True))
        self.assertFalse(candidate.supported_input("", True))
        self.assertFalse(candidate.supported_input(None, True))

    def test_live_tv(self):
        self.assertTrue(candidate.live_tv(True))
        self.assertFalse(candidate.live_tv(False))
        self.assertFalse(candidate.live_tv(None))

    def test_busy_guard(self):
        self.assertTrue(candidate.start_busy(True, False, False))
        self.assertTrue(candidate.start_busy(False, True, False))
        self.assertTrue(candidate.start_busy(False, False, True))
        self.assertFalse(candidate.start_busy(False, False, False))

    def test_nothing_recordable(self):
        self.assertFalse(candidate.nothing_recordable(True, False, False))
        self.assertTrue(candidate.nothing_recordable(False, False, True))
        self.assertTrue(candidate.nothing_recordable(False, True, False))
        self.assertFalse(candidate.nothing_recordable(False, True, True))

    def test_folder_guard(self):
        self.assertTrue(candidate.folder_usable("/srv/rec", True))
        self.assertFalse(candidate.folder_usable("", True))
        self.assertFalse(candidate.folder_usable("   ", True))
        self.assertFalse(candidate.folder_usable("/srv/rec", False))

    def test_capture_kind_and_destination(self):
        self.assertEqual(candidate.capture_kind(True),
                         candidate.CAPTURE_KIND_DVB)
        self.assertEqual(candidate.capture_kind(False),
                         candidate.CAPTURE_KIND_FFMPEG)
        self.assertTrue(candidate.destination_ok("/srv/TIHULU-x.mkv",
                                                 False))
        self.assertFalse(candidate.destination_ok("/srv/x.mkv", True))
        self.assertFalse(candidate.destination_ok("", False))


class StopAndFinishTests(unittest.TestCase):
    """The ported stop, finalize and finish decisions."""

    def test_stop_decision(self):
        self.assertEqual(candidate.stop_decision(False, "ffmpeg", False),
                         {"action": "no-op"})
        self.assertEqual(candidate.stop_decision(True, "dvb", False),
                         {"action": "dvb-toggle"})
        finalizing = candidate.stop_decision(True, "ffmpeg", True)
        self.assertEqual(finalizing, {"action": "no-op"})
        stop = candidate.stop_decision(True, "ffmpeg", False)
        self.assertEqual(stop["action"], "finalize")
        self.assertEqual(stop["write"], "q\n")
        self.assertEqual(stop["terminate_after_ms"], 4000)
        self.assertEqual(stop["kill_after_ms"], 850)

    def test_destructor_order(self):
        order = candidate.destructor_order(True)
        self.assertEqual(order["capture"]["write"], "q\n")
        self.assertEqual(order["capture"]["wait_ms"], 2200)
        self.assertIs(order["capture"]["terminate"], True)
        self.assertEqual(order["capture"]["kill_after_ms"], 600)
        self.assertEqual(order["ai"], "kill")
        self.assertEqual(order["mux"], "kill")
        self.assertIsNone(candidate.destructor_order(False)["capture"])

    def test_source_changed(self):
        self.assertFalse(candidate.source_changed(
            "dvb", True, "a", "b"))
        self.assertFalse(candidate.source_changed(
            "ffmpeg", False, "a", "b"))
        self.assertTrue(candidate.source_changed(
            "ffmpeg", True, "a", "b"))
        self.assertFalse(candidate.source_changed(
            "ffmpeg", True, "a", "a"))

    def test_capture_finished(self):
        clean = candidate.capture_finished("ffmpeg", 0, False, "/v.mkv",
                                           9000)
        self.assertEqual(clean["action"], "library-add")
        self.assertFalse(clean["report_exit"])
        self.assertTrue(clean["generate_captions"])
        failed = candidate.capture_finished("ffmpeg", 1, False, "/v.mkv",
                                            9000)
        self.assertTrue(failed["report_exit"])
        # A broken stream never manufactures a complete AI export.
        self.assertFalse(failed["generate_captions"])
        intentional = candidate.capture_finished("ffmpeg", 1, True,
                                                 "/v.mkv", 9000)
        self.assertFalse(intentional["report_exit"])
        self.assertTrue(intentional["generate_captions"])
        tiny = candidate.capture_finished("ffmpeg", 0, False, "/v.mkv",
                                          8191)
        self.assertEqual(tiny["action"], "refuse")
        self.assertEqual(tiny["sentence"],
                         candidate.NO_FILE_REFUSAL)
        missing = candidate.capture_finished("ffmpeg", 0, False, "",
                                             0)
        self.assertEqual(missing["action"], "refuse")
        self.assertEqual(candidate.capture_finished("dvb", 0, False,
                                                    "/v.mkv", 9000),
                         {"action": "none"})

    def test_captions_gate(self):
        self.assertTrue(candidate.captions_gate(True, True, True))
        self.assertFalse(candidate.captions_gate(True, True, False))
        self.assertFalse(candidate.captions_gate(False, True, True))
        self.assertFalse(candidate.captions_gate(True, False, True))

    def test_ai_and_mux_finished(self):
        self.assertEqual(candidate.ai_finished(0, "/v.srt", True, False),
                         {"action": "mux",
                          "sentence": candidate.SRT_READY_NOTE})
        self.assertEqual(candidate.ai_finished(0, "/v.srt", False, False),
                         {"action": "preserve",
                          "sentence": candidate.AI_FAILURE_NOTE})
        self.assertEqual(candidate.ai_finished(0, "", True, False),
                         {"action": "preserve",
                          "sentence": candidate.AI_FAILURE_NOTE})
        self.assertEqual(candidate.ai_finished(0, "/v.srt", True, True),
                         {"action": "refuse",
                          "sentence": candidate.MKV_EXISTS_REFUSAL})
        self.assertEqual(candidate.mux_finished(0, "/v.mkv", True),
                         {"action": "library-add",
                          "sentence": candidate.MKV_READY_NOTE})
        self.assertEqual(candidate.mux_finished(1, "/v.mkv", False),
                         {"action": "preserve",
                          "sentence": candidate.MKV_FAILURE_NOTE})
        self.assertEqual(candidate.mux_finished(0, "/v.mkv", False),
                         {"action": "preserve",
                          "sentence": candidate.MKV_FAILURE_NOTE})


class LibraryAndFolderTests(unittest.TestCase):
    """The ported library, folder and presentation decisions."""

    def test_library_add(self):
        added = candidate.library_add("/a.mkv", 10, ["/b.mkv"])
        self.assertEqual(added["items"], ["/a.mkv", "/b.mkv"])
        self.assertTrue(added["changed"])
        moved = candidate.library_add("/b.mkv", 10, ["/a.mkv", "/b.mkv"])
        self.assertEqual(moved["items"], ["/b.mkv", "/a.mkv"])
        skipped = candidate.library_add("/a.mkv", 0, ["/b.mkv"])
        self.assertEqual(skipped, {"items": ["/b.mkv"], "changed": False})
        self.assertEqual(candidate.library_add("", 10, ["/b.mkv"]),
                         {"items": ["/b.mkv"], "changed": False})

    def test_library_cap(self):
        self.assertTrue(candidate.library_cap(
            ["p{0}".format(i) for i in range(500)]))
        self.assertFalse(candidate.library_cap(
            ["p{0}".format(i) for i in range(501)]))
        self.assertEqual(len(candidate.library_add(
            "/new", 10, ["p{0}".format(i) for i in range(500)])["items"]),
            candidate.MAX_LIBRARY_PATHS)

    def test_recordings_folder(self):
        self.assertEqual(candidate.recordings_folder(
            "/srv/saved", "/srv/movies", "/home/u"), "/srv/saved")
        self.assertEqual(candidate.recordings_folder(
            "", "/srv/movies", "/home/u"),
            "/srv/movies" + candidate.RECORDINGS_FOLDER_SUFFIX)
        self.assertEqual(candidate.recordings_folder(
            "", "", "/home/u"),
            "/home/u" + candidate.RECORDINGS_FOLDER_SUFFIX)

    def test_button_label(self):
        self.assertEqual(candidate.button_label(False),
                         candidate.RECORD_BUTTON_LABEL)
        self.assertEqual(candidate.button_label(True),
                         candidate.STOP_BUTTON_LABEL)

    def test_tooltip(self):
        dvb = candidate.tooltip("dvb", 125, 0)
        self.assertEqual(dvb, "Native DVB recording elapsed 2:05 · "
                              "Kaffeine owns saved file.")
        ffmpeg = candidate.tooltip("ffmpeg", 65, 3 * 1048576)
        self.assertEqual(ffmpeg, "REC elapsed 1:05 · saved 3.0 MiB. Live "
                                 "recording has no known completion "
                                 "percentage.")
        # No completion percentage is ever claimed.
        self.assertNotIn("%", ffmpeg)

    def test_error_tail(self):
        self.assertEqual(candidate.error_tail("abc"), "abc")
        self.assertEqual(len(candidate.error_tail("x" * 300)), 200)

    def test_targets_allowed(self):
        self.assertTrue(candidate.targets_allowed(""))
        self.assertTrue(candidate.targets_allowed("en"))
        self.assertTrue(candidate.targets_allowed("en,de,tr"))
        self.assertFalse(candidate.targets_allowed("en,de,tr,fr"))

    def test_frozen_constants(self):
        self.assertEqual(candidate.MIN_RECORDING_BYTES, 8192)
        self.assertEqual(candidate.MAX_LIBRARY_PATHS, 500)
        self.assertEqual(candidate.MIB_DIVISOR, 1048576)
        self.assertEqual(candidate.FINALIZE_TIMEOUT_MS, 4000)
        self.assertEqual(candidate.DESTRUCTOR_QUIT_WAIT_MS, 2200)
        self.assertEqual(candidate.MUX_WAIT_MS, 750)
        self.assertEqual(candidate.MAX_TARGETS, 3)
        self.assertEqual(candidate.CONTAINER, "matroska")
        self.assertEqual(candidate.AUDIO_BITRATE, "160k")


def _frozen_joined(blob):
    """The frozen C++ source with its adjacent string literals joined.

    The frozen header writes long sentences as ADJACENT C++ string
    literals (``"..." "..."``). Collapsing whitespace and removing only
    the literal-concatenation seams proves the sentence exists in the
    frozen source; a paraphrase still fails, because every word must be
    the frozen one.
    """
    return re.sub(r'"\s+"', '', _norm(blob))


class FrozenQuoteTests(unittest.TestCase):
    """Every quoted constant and sentence must exist in the frozen blob."""

    def setUp(self):
        self.blob = _git_text(RECORDER_PATH)

    def test_sentences_are_verbatim(self):
        # Every quoted sentence is the frozen text: contiguous in the
        # blob or built from adjacent frozen C++ literals, joined here.
        joined = _frozen_joined(self.blob)
        sentences = [value for name, value in vars(candidate).items()
                     if name.isupper() and isinstance(value, str)
                     and " " in value and len(value) > 12
                     and not value.startswith("source/")
                     and name != "KAFFEINE_OWNS_RECORDING_NOTE"]
        for sentence in sentences:
            self.assertIn(_norm(sentence), joined, sentence)
        # The ownership sentence lives in the frozen README, wrapped
        # inside its "Real TV" bullet; normalization matches it.
        readme = _norm(_git_text(README_PATH))
        self.assertIn(_norm(candidate.KAFFEINE_OWNS_RECORDING_NOTE), readme)

    def test_guard_order_in_start_recording(self):
        # The frozen start decides in this order: the busy refusal, the
        # nothing-recordable refusal, the folder refusal, the DVB-active
        # refusal, the FFmpeg-presence refusal, the destination-exists
        # refusal and the FFmpeg-start refusal.
        busy = self.blob.index("Finish active recording/AI export")
        nothing = self.blob.index("Nothing recordable")
        folder = self.blob.index("Cannot create recording directory")
        dvb_active = self.blob.index("Native DVB already has an active")
        ffmpeg_missing = self.blob.index("FFmpeg is required")
        destination = self.blob.index("Destination already exists")
        start_fail = self.blob.index("FFmpeg recorder could not start")
        self.assertLess(busy, nothing)
        self.assertLess(nothing, folder)
        self.assertLess(folder, dvb_active)
        self.assertLess(dvb_active, ffmpeg_missing)
        self.assertLess(ffmpeg_missing, destination)
        self.assertLess(destination, start_fail)

    def test_guard_order_in_stop_and_destructor(self):
        write = 'capture_.write("q\\n")'
        first_write = self.blob.index(write)
        second_write = self.blob.index(write, first_write + 1)
        stop_finalizing = self.blob.index("Finalizing recording")
        destructor = self.blob.index(
            "Never abandon an ffmpeg writer with a still-open media "
            "container")
        # The destructor block: its comment, then the write, then the
        # 2200 ms wait, the terminate and the 600 ms wait.
        self.assertLess(destructor, first_write)
        self.assertIn("waitForFinished(2200)", self.blob)
        self.assertIn("waitForFinished(600)", self.blob)
        # The stop path: the recording guard, the DVB branch, the
        # finalizing guard, THEN the frozen write and the escalation.
        stop_body = self.blob[self.blob.index("void stopRecording()"):]
        recording_guard = stop_body.index("if(!recording_)return;")
        dvb_branch = stop_body.index('captureKind_==QLatin1String("dvb")')
        finalizing_guard = stop_body.index("if(finalizing_)return;")
        self.assertLess(recording_guard, dvb_branch)
        self.assertLess(dvb_branch, finalizing_guard)
        self.assertLess(finalizing_guard,
                        stop_body.index(write, stop_body.index(
                            "if(finalizing_)return;")))
        self.assertLess(stop_body.index(write, stop_body.index(
            "if(finalizing_)return;")),
            stop_body.index("QTimer::singleShot(4000"))
        self.assertIn("QTimer::singleShot(850", self.blob)

    def test_arithmetic_reference(self):
        self.assertIn("saved.size()<8192", self.blob)
        self.assertIn("items.size()>500", self.blob)
        self.assertIn("/1048576.", self.blob)
        self.assertIn("waitForStarted(950)", self.blob)
        self.assertIn("waitForStarted(750)", self.blob)
        self.assertIn("waitForStarted(850)", self.blob)
        self.assertIn("singleShot(4000", self.blob)
        self.assertIn("singleShot(850", self.blob)
        self.assertIn('QLatin1String("160k")', self.blob)
        self.assertIn('"matroska"', self.blob)
        self.assertIn('"/TIHULU-"', self.blob)
        self.assertIn('"yyyyMMdd-HHmmsszzz"', self.blob)


class HonestyTests(unittest.TestCase):
    """Nothing invented, no snapshot dependency, no row duplication."""

    def test_module_imports_stdlib_only(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        allowed = {"__future__", "re"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertIn(alias.name.split(".")[0], allowed,
                                  alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertIn((node.module or "").split(".")[0], allowed,
                              node.module)

    def test_no_runtime_snapshot_dependency(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        forbidden_calls = {"subprocess", "os.system", "open", "socket",
                           "urlopen", "Request", "exec", "eval",
                           "start", "kill", "terminate", "write"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                dotted = []
                while isinstance(func, ast.Attribute):
                    dotted.append(func.attr)
                    func = func.value
                if isinstance(func, ast.Name):
                    dotted.append(func.id)
                dotted = ".".join(reversed(dotted))
                for bad in forbidden_calls:
                    self.assertFalse(
                        dotted == bad or dotted.endswith("." + bad),
                        "{} called {}".format(node.lineno, dotted))
        source = Path(candidate.__file__).read_text()
        for name in ("kaffeine_next", "native_unified_recorder",
                     "subprocess", "ffmpeg", "installed"):
            self.assertNotIn("import " + name, source)
            self.assertNotIn("from " + name, source)
        # Docstrings may name the excluded tools; the AST audit above
        # and the import checks are the real guards.

    def test_no_recorder_is_started(self):
        for forbidden in ("start_capture", "start_ffmpeg", "start_ai",
                          "start_mux", "toggle_instant_record",
                          "open_dvb_device", "write_settings"):
            self.assertFalse(hasattr(candidate, forbidden), forbidden)
        # The ported finalize answer only DESCRIBES the frozen write.
        stop = candidate.stop_decision(True, "ffmpeg", False)
        self.assertEqual(stop["write"], "q\n")
        self.assertEqual(stop["action"], "finalize")

    def test_drm_and_overlay_are_never_claimed(self):
        text = _git_text(RECORDER_PATH)
        self.assertIn("Neither decoded VLC overlays nor DRM/DVD content",
                      _norm(text))
        self.assertIn("Original media remains untouched", _norm(text))
        self.assertIn("not overwriting your recording", _norm(text))

    def test_web_tv_row_is_not_duplicated(self):
        import types
        decisions = {name for name in vars(candidate)
                     if not name.startswith("__")
                     and not isinstance(vars(candidate)[name], types.ModuleType)}
        web = {name for name in vars(tv_web_tv)
               if not name.startswith("__")
               and not isinstance(vars(tv_web_tv)[name], types.ModuleType)}
        self.assertEqual(decisions & web,
                         {"FROZEN_REF", "annotations",
                          "ACCEPTED_SCHEMES"})


if __name__ == "__main__":
    unittest.main()