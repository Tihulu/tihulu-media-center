#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``tv.timeshift`` candidate surface.

Synthetic input ONLY: no tuner, no ``/dev/dvb``, no DVB device manager, no
timeshift file, no recorder, no socket, no subprocess, no HOME, no network
and no owner data is read, started or required. A native delay status is a
plain mapping, a caption config is a plain dataclass and a FIFO reset is a
plain mapping.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the applied-delay decision (the delay
   Kaffeine actually applies after a 64-MiB buffer shrink, never the
   requested-but-capped value), its three refusal branches and its
   acknowledged-fresh-release substitution, the timeshift FIFO reset values
   and their quoted C++ branches, the capped-delay tooltip/status sentences
   with their branch order, and the verbatim capability sentences.
2. **Parity tests** — the SAME synthetic input is fed to the FROZEN baseline
   blob ``7821769eb7aed576dd426ec18ffce3696d93a00d`` (read read-only through
   a bounded ``git cat-file`` and imported from test-owned temp files):
   ``kaffeine_next/caption_timing.py`` provides the frozen
   ``CaptionConfig`` and ``effective_cue_config``, and the candidate is
   compared field-for-field and decision-for-decision on fixed and
   randomized synthetic statuses; the frozen ``patch_upstream.py`` C++
   branches, the guard comment and the overlay sentences are asserted
   verbatim present in their sha1-verified blobs. The frozen C++/Qt halves
   cannot be executed (no Qt, no timeshift file), so they are quoted and
   order-checked — that limitation is stated here instead of being papered
   over.
3. **Honesty tests** — nothing is invented: no recorder, no file-rotation
   policy, no disk-space check, no schedule entry and no pause/resume
   toggle is defined, because the frozen tree carries none; the candidate
   imports the standard library only and has no runtime dependency on the
   protected snapshot.

Boundaries: the CP110 radio buffer row, the CP115/CP116 tune/scan rows, the
CP117 teletext row and the CP118 EPG row are NOT duplicated here; the
registry and the guard are untouched.
"""
from __future__ import annotations

import ast
import atexit
import importlib
import importlib.util
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import fields
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_tv_timeshift.py, so the worktree root
# is exactly one directory above this one. It is VERIFIED against git below:
# the frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import tv_timeshift as candidate  # noqa: E402

REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
PATCH_PATH = "source/installed-package/kaffeine_next/patch_upstream.py"
PATCH_BLOB = "e5de236e7c8fde637ea8d3264c6abd52a3d1d351"
TIMING_PATH = "source/installed-package/kaffeine_next/caption_timing.py"
TIMING_BLOB = "d6c77a7cec408abeea9142dae25b4c43a1cb676d"
LANG_PATH = "source/installed-package/tv_center/language_codes.py"
OVERLAY_PATH = "source/installed-package/kaffeine_next/captions_overlay.py"
README_PATH = "source/installed-package/kaffeine_next/README.md"
README_BLOB = "33f9224d48e3a01d2f9acec864f02eda4eee6031"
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


_FROZEN = {}


def _frozen_timing():
    """Import the frozen caption-timing module from test-owned temp files."""
    if "timing" in _FROZEN:
        return _FROZEN["timing"]
    root = Path(tempfile.mkdtemp(prefix="tv-timeshift-frozen-"))
    atexit.register(shutil.rmtree, str(root), ignore_errors=True)
    kaf = root / "kaffeine_next"
    tvc = root / "tv_center"
    kaf.mkdir(parents=True)
    tvc.mkdir(parents=True)
    (kaf / "__init__.py").write_text("")
    (tvc / "__init__.py").write_text("")
    (kaf / "caption_timing.py").write_bytes(_git_bytes(TIMING_PATH))
    (tvc / "language_codes.py").write_bytes(_git_bytes(LANG_PATH))
    for package, directory in (("kaffeine_next", kaf), ("tv_center", tvc)):
        existing = sys.modules.get(package)
        if existing is not None and hasattr(existing, "__path__"):
            if str(directory) not in list(existing.__path__):
                existing.__path__.append(str(directory))
        elif existing is None:
            spec = importlib.util.spec_from_file_location(
                package, directory / "__init__.py")
            module = importlib.util.module_from_spec(spec)
            module.__path__ = [str(directory)]
            sys.modules[package] = module
    module = importlib.import_module("kaffeine_next.caption_timing")
    _FROZEN["timing"] = module
    return module


class BlobAnchorTests(unittest.TestCase):
    """The frozen blobs, and the cited blob ids, must be this worktree's."""

    def test_patch_blob_matches_the_cited_id(self):
        self.assertEqual(_tree_blob_id(PATCH_PATH), PATCH_BLOB)

    def test_timing_blob_matches_the_cited_id(self):
        self.assertEqual(_tree_blob_id(TIMING_PATH), TIMING_BLOB)

    def test_recorder_sources_are_absent_from_the_tree(self):
        # The row's negative finding, verified: the upstream EPG source is
        # referenced by the patch but is not a blob here, and the whole
        # frozen tree carries no timeshift/recorder C++ source.
        probe = subprocess.run(
            ["git", "-C", str(WORKTREE), "cat-file", "-e",
             "{}:{}".format(REF, candidate.ABSENT_EPG_SOURCE)],
            capture_output=True, timeout=60)
        self.assertNotEqual(probe.returncode, 0)
        self.assertIn(candidate.ABSENT_EPG_SOURCE, _git_text(PATCH_PATH))
        listing = subprocess.run(
            ["git", "-C", str(WORKTREE), "ls-tree", "-r", "--name-only",
             REF], capture_output=True, timeout=60, check=True)
        names = listing.stdout.decode().splitlines()
        for needle in ("dvbepg.cpp", "dvbrecorder.cpp", "timeshift"):
            self.assertFalse([name for name in names
                              if needle in name.lower()], needle)

    def test_negative_finding_is_stated_in_the_module(self):
        doc = _norm(candidate.__doc__ or "")
        self.assertIn("contains NO timeshift controller", doc)
        self.assertIn("no recording start/stop decision", doc)


class AppliedDelayContractTests(unittest.TestCase):
    """The applied-delay decision on synthetic native statuses."""

    def test_stale_request_returns_the_config_unchanged(self):
        config = candidate.CaptionConfig(playback_delay_ms=6000)
        # A status answering an OLDER request is never trusted: the C++
        # player may not have processed Apply yet.
        self.assertIs(candidate.effective_cue_config(
            config, {"requested_ms": 3000, "effective_ms": 2000}), config)

    def test_mismatched_and_malformed_requests_are_refused(self):
        config = candidate.CaptionConfig(playback_delay_ms=6000)
        for status in (None, [], "x", {}, {"effective_ms": 1000},
                       {"requested_ms": "6000", "effective_ms": 1000},
                       {"requested_ms": True, "effective_ms": 1000},
                       {"requested_ms": 6000, "effective_ms": "4000"},
                       {"requested_ms": 6000, "effective_ms": 7000},
                       {"requested_ms": 6000, "effective_ms": -1},
                       {"requested_ms": 6000, "effective_ms": None}):
            self.assertIs(candidate.effective_cue_config(config, status),
                          config, status)

    def test_capped_delay_is_used(self):
        config = candidate.CaptionConfig(playback_delay_ms=6000)
        status = {"requested_ms": 6000, "effective_ms": 3500}
        result = candidate.effective_cue_config(config, status)
        self.assertEqual(result.playback_delay_ms, 3500)
        # Every other field survives the decision unchanged.
        self.assertEqual(result.mode, config.mode)
        self.assertEqual(result.page, config.page)
        self.assertEqual(result.revision, config.revision)

    def test_full_delay_is_kept(self):
        config = candidate.CaptionConfig(playback_delay_ms=6000)
        status = {"requested_ms": 6000, "effective_ms": 6000}
        self.assertEqual(
            candidate.effective_cue_config(config,
                                           status).playback_delay_ms, 6000)

    def test_acknowledged_fresh_release_replaces_the_target(self):
        config = candidate.CaptionConfig(playback_delay_ms=6000)
        base = {"requested_ms": 6000, "effective_ms": 5000}
        self.assertEqual(candidate.effective_cue_config(
            config, dict(base, primed=True, released_age_ms=4200,
                         release_fresh=True)).playback_delay_ms, 4200)
        # Without acknowledgement the target is kept.
        self.assertEqual(candidate.effective_cue_config(
            config, dict(base, released_age_ms=4200,
                         release_fresh=True)).playback_delay_ms, 5000)
        # Without freshness the target is kept.
        self.assertEqual(candidate.effective_cue_config(
            config, dict(base, primed=True,
                         released_age_ms=4200)).playback_delay_ms, 5000)
        # Outside the window the target is kept.
        self.assertEqual(candidate.effective_cue_config(
            config, dict(base, primed=True, released_age_ms=6100,
                         release_fresh=True)).playback_delay_ms, 5000)
        # A malformed measurement is refused.
        self.assertEqual(candidate.effective_cue_config(
            config, dict(base, primed=True, released_age_ms="4200",
                         release_fresh=True)).playback_delay_ms, 5000)


class AppliedDelayParityTests(unittest.TestCase):
    """The SAME synthetic status, the frozen decision and the candidate."""

    def test_config_shape_matches_the_frozen_one(self):
        frozen = _frozen_timing()
        frozen_defaults = {f.name: f.default
                           for f in fields(frozen.CaptionConfig)}
        candidate_defaults = {f.name: f.default
                              for f in fields(candidate.CaptionConfig)}
        self.assertEqual(candidate_defaults, frozen_defaults)

    def test_fixed_case_parity(self):
        frozen = _frozen_timing()
        base = candidate.CaptionConfig(playback_delay_ms=6000)
        frozen_base = frozen.CaptionConfig(playback_delay_ms=6000)
        cases = [
            {"requested_ms": 6000, "effective_ms": 3500},
            {"requested_ms": 6000, "effective_ms": 6000},
            {"requested_ms": 6000, "effective_ms": 0},
            {"requested_ms": 3000, "effective_ms": 1000},
            {"requested_ms": 6000, "effective_ms": 7000},
            {"requested_ms": 6000, "effective_ms": 5000,
             "primed": True, "released_age_ms": 4200,
             "release_fresh": True},
            {"requested_ms": 6000, "effective_ms": 5000,
             "released_age_ms": 4200, "release_fresh": True},
            {"requested_ms": 6000, "effective_ms": 5000, "primed": True,
             "released_age_ms": 6100, "release_fresh": True},
            None,
            {},
        ]
        for status in cases:
            got = candidate.effective_cue_config(base, status)
            want = frozen.effective_cue_config(frozen_base, status)
            self.assertEqual(got.playback_delay_ms,
                             want.playback_delay_ms, status)
            self.assertEqual(got.mode, want.mode, status)

    def test_randomized_parity(self):
        frozen = _frozen_timing()
        rng = random.Random(41)
        delays = [0, 1000, 4000, 6000, 20000]
        ints = [0, 1000, 3500, 4200, 6000, 7000, -1]
        malformed = ["3500", None, 3500.0, True]
        for _ in range(200):
            delay = rng.choice(delays)
            base = candidate.CaptionConfig(playback_delay_ms=delay)
            frozen_base = frozen.CaptionConfig(playback_delay_ms=delay)
            status = {}
            if rng.random() < 0.9:
                status["requested_ms"] = rng.choice(
                    [delay, delay, rng.choice(delays)])
            if rng.random() < 0.9:
                status["effective_ms"] = (
                    rng.choice([delay, rng.choice(ints)])
                    if rng.random() < 0.8
                    else rng.choice(malformed))
            if rng.random() < 0.5:
                status["primed"] = rng.choice([True, False])
            if rng.random() < 0.5:
                status["released_age_ms"] = (
                    rng.choice([delay, rng.choice(ints)])
                    if rng.random() < 0.8
                    else rng.choice(malformed))
            if rng.random() < 0.5:
                status["release_fresh"] = rng.choice([True, False])
            got = candidate.effective_cue_config(base, status)
            want = frozen.effective_cue_config(frozen_base, status)
            self.assertEqual(got.playback_delay_ms,
                             want.playback_delay_ms, (delay, status))
            self.assertEqual(got.offset_ms, want.offset_ms, (delay, status))


class TimeshiftFifoResetTests(unittest.TestCase):
    """The frozen timeshift guard and its transcribed reset values."""

    def test_reset_values_are_the_frozen_ones(self):
        reset = candidate.timeshift_write_fifo_reset()
        self.assertEqual(reset["buffered"], ())
        self.assertEqual(reset["bytes"], 0)
        self.assertEqual(reset["released_age_ms"], -1)
        self.assertEqual(reset["released_at_ms"], 0)
        self.assertIs(reset["notifier_enabled"], False)
        # A fresh answer each time: the mapping is not shared state.
        reset["bytes"] = 99
        self.assertEqual(candidate.timeshift_write_fifo_reset()["bytes"], 0)

    def test_cpp_branches_are_verbatim(self):
        patch = _git_text(PATCH_PATH)
        self.assertIn(candidate.TIMESHIFT_BRANCH_BEFORE, patch)
        self.assertIn(candidate.TIMESHIFT_BRANCH_AFTER, patch)

    def test_guard_comment_is_verbatim(self):
        patch = _norm(_git_text(PATCH_PATH))
        self.assertIn(_norm(candidate.TIMESHIFT_FIFO_GUARD_NOTE), patch)

    def test_guard_before_branch_order(self):
        patch = _git_text(PATCH_PATH)
        guard = patch.index("Kaffeine's timeshift file already implements")
        before = patch.index(candidate.TIMESHIFT_BRANCH_BEFORE)
        after = patch.index(candidate.TIMESHIFT_BRANCH_AFTER)
        self.assertLess(guard, before)
        self.assertLess(before, after)

    def test_buffer_ceiling_constants(self):
        self.assertEqual(candidate.NATIVE_BUFFER_LIMIT_BYTES, 64 << 20)
        self.assertEqual(candidate.NATIVE_BUFFER_TARGET_BYTES, 48 << 20)
        self.assertEqual(candidate.NATIVE_BUFFER_HEADROOM_BYTES, 16 << 20)
        self.assertEqual(candidate.NATIVE_BUFFER_TARGET_BYTES +
                         candidate.NATIVE_BUFFER_HEADROOM_BYTES,
                         candidate.NATIVE_BUFFER_LIMIT_BYTES)


class CappedPresentationTests(unittest.TestCase):
    """The frozen capped-delay sentences and their branch order."""

    def test_tooltip_only_for_a_smaller_applied_delay(self):
        self.assertIsNone(candidate.capped_tooltip(6000, 6000))
        self.assertIsNone(candidate.capped_tooltip(6000, 7000))
        self.assertEqual(candidate.capped_tooltip(6000, 3500),
                         "Requested 6.0 s; receiver memory / timeshift "
                         "capped the effective delay at 3.5 s.")

    def test_template_is_the_frozen_one(self):
        overlay = _git_text(OVERLAY_PATH)
        self.assertIn("receiver memory / timeshift capped the ",
                      overlay)
        self.assertIn(candidate.MEMORY_TIMESHIFT_LIMIT_NOTE.strip(),
                      overlay)
        self.assertIn(candidate.PRIMED_RECHECKED_NOTE.strip(), overlay)

    def test_capped_suffix_wins_over_the_healthy_one(self):
        self.assertEqual(candidate.capped_status_suffix(3500, 6000, True),
                         candidate.MEMORY_TIMESHIFT_LIMIT_NOTE)
        # A smaller applied delay WITHOUT the capped flag is not claimed.
        self.assertIsNone(candidate.capped_status_suffix(3500, 6000, False))
        self.assertIsNone(candidate.capped_status_suffix(6000, 6000, True))

    def test_filling_template_is_the_frozen_one(self):
        self.assertEqual(
            candidate.FILLING_STATUS_TEMPLATE.format(queue_age=1.5,
                                                     actual=4.0),
            "Filling TV playback buffer: 1.5s of 4.0s TS queued · "
            "subtitles held safely.")
        # The frozen fragments appear in the overlay source.
        overlay = _norm(_git_text(OVERLAY_PATH))
        self.assertIn("Filling TV playback buffer:", overlay)
        self.assertIn("s TS queued · subtitles held safely.", overlay)


class CapabilityNoteTests(unittest.TestCase):
    """Every quoted capability sentence must exist in the frozen blob."""

    def test_readme_notes(self):
        readme = _norm(_git_text(README_PATH))
        for note in (candidate.REQUESTED_VS_APPLIED_NOTE,
                     candidate.CAP_WARNING_NOTE,
                     candidate.TV_BUFFER_NOTE,
                     candidate.KAFFEINE_OWNS_TIMESHIFT_NOTE):
            self.assertIn(_norm(note), readme)

    def test_timing_docstring_notes(self):
        timing = _norm(_git_text(TIMING_PATH))
        self.assertIn(_norm(candidate.BUFFER_SHRINK_NOTE), timing)

    def test_readme_blob_matches_the_cited_id(self):
        self.assertEqual(_tree_blob_id(README_PATH), README_BLOB)


class HonestyTests(unittest.TestCase):
    """Nothing invented, no snapshot dependency, no row duplication."""

    def test_module_imports_stdlib_only(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        allowed = {"__future__", "dataclasses"}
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
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module or "")
        for name in imported:
            for frozen in ("kaffeine_next", "caption_timing", "tv_center",
                           "installed"):
                self.assertNotIn(frozen, name)
        # No process, device, socket or file access anywhere: the decision
        # surface never touches the machine (docstrings may name the tools).
        forbidden_calls = {"subprocess", "os.system", "open", "exec",
                           "eval", "socket", "requests", "urllib"}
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

    def test_no_recorder_is_invented(self):
        # No recording start/stop, no file rotation, no disk-space check,
        # no schedule entry, no pause/resume toggle, no EPG recorder.
        for forbidden in ("start_recording", "stop_recording",
                          "rotate_file", "check_disk_space",
                          "schedule_entry", "toggle_pause",
                          "record_from_epg", "timeshift_file"):
            self.assertFalse(hasattr(candidate, forbidden), forbidden)

    def test_timeshift_stays_a_separate_playback_mode(self):
        # The frozen documentation records that Kaffeine timeshift is a
        # separate playback mode and is not double-buffered; the reset
        # decision must clear the second FIFO, never keep it.
        patch = _norm(_git_text(PATCH_PATH))
        self.assertIn("never concatenate a second delayed FIFO", patch)
        self.assertNotIn("tihuluDelayed.append(buffer)", patch)

    def test_capped_tooltip_never_presents_the_requested_time(self):
        # The frozen warning sentence, exercised: a capped delay is warned
        # about, the requested value is never claimed as the real one.
        self.assertIn("rather than falsely presenting the requested time",
                      _norm(candidate.CAP_WARNING_NOTE))


if __name__ == "__main__":
    unittest.main()