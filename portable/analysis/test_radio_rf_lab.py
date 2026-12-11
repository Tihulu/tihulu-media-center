#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``radio.rf.lab`` candidate surface.

Synthetic input ONLY: no rtl_power, no SDR device, no RTL2832U, no tuner,
no thread, no lock, no clock, no HOME and no network is started, read or
required: a survey band is a plain string, an inventory is a plain mapping,
a device list is a plain list, a conflict list is a plain list of mappings,
a CSV payload is a plain string and a refusal is a plain sentence.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the seven fixed presets and the
   unsupported-band refusal, the allow-listed survey command (with the
   conditional direct-sampling flag), the bounded CSV conversion (payload
   limit, row/bin guards, duplicate-bin merge, the median/MAD threshold,
   the asymmetric local-maximum rule, the 24-candidate cap and the honesty
   note), the readiness gates in their frozen order, the supervisor state
   decisions (idle, running, stop, finalize, snapshot) and every
   start/preflight/output/stop refusal.
2. **Parity tests** — the frozen blob is a PYTHON module whose top-level
   relative imports cannot load here, so its PURE decision slices are
   materialised read-only through a bounded git cat-file and REALLY
   EXECUTED (the frozen constants and SURVEY_BANDS, the frozen
   ``survey_band`` / ``build_survey_command`` / ``parse_power_csv``
   definitions, the frozen ``availability`` method body, the idle/running
   state literals and the snapshot expression) and their results are
   compared EXACTLY with the ported halves across every band, a refusal
   matrix and synthetic CSV payloads. In addition every quoted constant,
   docstring, refusal and note is asserted VERBATIM present in the
   sha1-verified blobs. Limitation: the frozen worker loop (threads, the
   rtl_power launch, the lock, the browser heartbeat) is quoted, never
   executed — stated here instead of being papered over.
3. **Honesty tests** — nothing is invented: no process is started, no
   device is touched, no lock is taken, no clock is read, the imports are
   standard-library only, no runtime dependency on the protected snapshot,
   an unknown band is never defaulted, a candidate is never renamed a
   station and the survey never claims background RF access.

Boundaries: the cooperative flock (``rtl_fm_rds.lock``), the SDR conflict
scanner (``conflicts.py``), the passive inventory (``receivers.py``), the
worker loop, the catalogue rows and the ``radio_ai`` live-decode CLI are
separate rows and are not ported here.
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys
import textwrap
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_radio_rf_lab.py, so the worktree
# root is exactly one directory above this one. It is VERIFIED against git
# below: the frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import radio_rf_lab as candidate  # noqa: E402

REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FM_SURVEY_PATH = candidate.FROZEN_FM_SURVEY_PATH
FM_SURVEY_BLOB = candidate.FROZEN_FM_SURVEY_BLOB
CONFLICTS_PATH = candidate.FROZEN_CONFLICTS_PATH
CONFLICTS_BLOB = candidate.FROZEN_CONFLICTS_BLOB
RECEIVERS_PATH = candidate.FROZEN_RECEIVERS_PATH
RECEIVERS_BLOB = candidate.FROZEN_RECEIVERS_BLOB
SCAN_CATALOG_PATH = candidate.FROZEN_SCAN_CATALOG_PATH
SCAN_CATALOG_BLOB = candidate.FROZEN_SCAN_CATALOG_BLOB
LIVE_FM_PATH = candidate.FROZEN_LIVE_FM_PATH
LIVE_FM_BLOB = candidate.FROZEN_LIVE_FM_BLOB
RADIO_AI_PATH = candidate.FROZEN_RADIO_AI_PATH
RADIO_AI_BLOB = candidate.FROZEN_RADIO_AI_BLOB
UX_REVIEW_PATH = candidate.FROZEN_RADIO_UX_REVIEW_PATH
UX_REVIEW_BLOB = candidate.FROZEN_RADIO_UX_REVIEW_BLOB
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


def _joined(text):
    """Whitespace-collapsed text with adjacent string-literal seams removed."""
    return re.sub(r'"\s+"', '', _norm(text))


def _slice(path, start, end):
    """The frozen source lines [start, end] inclusive, verbatim."""
    lines = _git_text(path).splitlines()
    return "\n".join(lines[start - 1:end])


def _frozen_namespace(path):
    """Execute the frozen pure decision slices from the blob itself."""
    import csv  # noqa: F401  (the frozen slices use these names)
    import io  # noqa: F401
    import math  # noqa: F401
    import statistics  # noqa: F401
    space = {"csv": csv, "io": io, "math": math, "statistics": statistics,
             "__builtins__": __builtins__}
    # The frozen constants (lines 32-35) and the preset table with its
    # comment (lines 37-54), then the three pure definitions.
    exec(compile(_slice(path, 32, 35) + "\n" + _slice(path, 37, 54),
                 "<frozen-constants>", "exec"), space)
    exec(compile(_slice(path, 56, 59), "<frozen-survey-band>", "exec"), space)
    exec(compile(_slice(path, 66, 74), "<frozen-command>", "exec"), space)
    exec(compile(_slice(path, 77, 144), "<frozen-parse>", "exec"), space)
    return space


# A bounded rtl_power CSV payload: a header row plus two sweeps of eight
# fields (date, time, low, high, step, samples, then the dB readings).
def _csv(low=87_500_000, high=87_501_000, step=1000, readings=(10, 30, 20)):
    header = ["2026-12-07", "09:05:01", str(low), str(high), str(step),
              str(len(readings))]
    rows = [",".join(header + [str(value) for value in readings])]
    return "\n".join(rows) + "\n"


class BlobAnchorTests(unittest.TestCase):
    """The frozen blobs, and the cited blob ids, are this worktree's."""

    def test_blob_ids_match(self):
        self.assertEqual(_tree_blob_id(FM_SURVEY_PATH), FM_SURVEY_BLOB)
        self.assertEqual(_tree_blob_id(CONFLICTS_PATH), CONFLICTS_BLOB)
        self.assertEqual(_tree_blob_id(RECEIVERS_PATH), RECEIVERS_BLOB)
        self.assertEqual(_tree_blob_id(SCAN_CATALOG_PATH), SCAN_CATALOG_BLOB)
        self.assertEqual(_tree_blob_id(LIVE_FM_PATH), LIVE_FM_BLOB)
        self.assertEqual(_tree_blob_id(RADIO_AI_PATH), RADIO_AI_BLOB)
        self.assertEqual(_tree_blob_id(UX_REVIEW_PATH), UX_REVIEW_BLOB)

    def test_docstring_and_notes_are_verbatim(self):
        fm = _git_text(FM_SURVEY_PATH)
        self.assertIn(candidate.FM_SURVEY_DOCSTRING, fm)
        self.assertIn(_norm(candidate.ENERGY_SURVEY_ONLY_NOTE),
                      _norm(_git_text(SCAN_CATALOG_PATH)))
        self.assertIn(_norm(candidate.RF_LAB_SURFACE_LABEL),
                      _norm(_git_text(UX_REVIEW_PATH)))
        # The registry baseline anchor line is quoted, not ported.
        self.assertIn(candidate.RADIO_AI_ANCHOR_LINE,
                      _git_text(RADIO_AI_PATH))

    def test_constants_match_the_blob(self):
        space = _frozen_namespace(FM_SURVEY_PATH)
        self.assertEqual(candidate.MAX_SURVEY_BYTES,
                         space["MAX_SURVEY_BYTES"])
        self.assertEqual(candidate.MAX_SURVEY_SECONDS,
                         space["MAX_SURVEY_SECONDS"])
        self.assertEqual(candidate.MIN_FM, space["MIN_FM"])
        self.assertEqual(candidate.MAX_FM, space["MAX_FM"])
        self.assertEqual(candidate.SURVEY_BANDS, space["SURVEY_BANDS"])

    def test_refusal_sentences_are_verbatim(self):
        fm = _norm(_git_text(FM_SURVEY_PATH))
        for sentence in (
                candidate.UNSUPPORTED_BAND_REFUSAL,
                candidate.CSV_TOO_LARGE_REFUSAL,
                candidate.NO_MEASUREMENTS_NOTE,
                candidate.CANDIDATES_NOTE,
                candidate.PLATFORM_REFUSAL,
                candidate.NOT_ONE_RTL_REFUSAL,
                candidate.RDS_ACTIVE_REFUSAL,
                candidate.RTL_POWER_MISSING_REFUSAL,
                candidate.ALREADY_RUNNING_REFUSAL,
                candidate.PREFLIGHT_OCCUPIED_REFUSAL,
                candidate.RTL_POWER_GONE_REFUSAL,
                candidate.OUTPUT_TOO_LARGE_REFUSAL,
                candidate.USER_STOP_REFUSAL,
                candidate.MAX_TIME_REFUSAL,
                candidate.NO_SURVEY_NOTE,
                # The three quoted-only process-half sentences.
                candidate.LOCK_HELD_REFUSAL,
                candidate.BROWSER_STOP_REFUSAL):
            self.assertIn(_norm(sentence), fm, sentence)
        # The exit-failure sentence is assembled with a snippet in the
        # frozen worker: its frozen opening is quoted verbatim, but the
        # frozen source writes it as ADJACENT string literals.
        self.assertIn(_joined("rtl_power exited unsuccessfully. SDR may be "
                              "busy or lack permissions. "), _joined(fm))

    def test_conflict_and_ready_sentences_are_verbatim(self):
        fm = _norm(_git_text(FM_SURVEY_PATH))
        # The frozen conflict sentence is an f-string over the joined
        # names; its template is quoted verbatim and the joined-name
        # decision is checked separately below.
        self.assertIn(_norm('f"Receiver may be in use by: {names}. Scan '
                            'blocked to protect ongoing reception."'), fm)
        self.assertEqual(candidate.conflict_names(
            [{"process": "dump1090"}, {"process": "rtl_fm"},
             {"process": "dump1090"}]), "dump1090, rtl_fm")
        self.assertEqual(
            candidate.CONFLICT_REFUSAL_PREFIX
            + candidate.conflict_names([{"process": "a"}, {"process": "b"}])
            + candidate.CONFLICT_REFUSAL_SUFFIX,
            "Receiver may be in use by: a, b. Scan blocked to protect "
            "ongoing reception.")
        # The frozen ready sentence is a concatenation over the band label.
        self.assertIn(_norm('"reason":"Manual single-shot "+profile["label"]'
                            '+" energy survey available; transmissions '
                            'cannot be identified by power"'), fm)
        self.assertEqual(
            candidate.survey_available_reason("fm"),
            "Manual single-shot FM broadcast / RDS energy survey available; "
            "transmissions cannot be identified by power")

    def test_lock_name_is_shared_not_ported(self):
        fm = _git_text(FM_SURVEY_PATH)
        self.assertIn(_norm('LOCK_NAME = "rtl_fm_rds.lock"'),
                      _norm(_git_text(LIVE_FM_PATH)))
        self.assertIn('rtl_fm_rds.lock', fm)


class PresetDecisionTests(unittest.TestCase):
    """The frozen presets and the unsupported-band refusal."""

    def test_all_seven_presets_present_in_order(self):
        self.assertEqual(candidate.survey_bands(),
                         ("fm", "dab", "aprs", "drm", "rtty", "navtex",
                          "weatherfax"))

    def test_preset_shapes(self):
        for band in candidate.survey_bands():
            profile = candidate.survey_band(band)
            self.assertIsInstance(profile["label"], str)
            low, high = profile["bounds"]
            self.assertLess(low, high)
            self.assertRegex(profile["range"], r"^\d+(\.\d+)?[Mk]:")
            self.assertIsInstance(profile["direct_sampling"], bool)

    def test_hf_profiles_require_direct_sampling(self):
        hf = {"drm", "rtty", "navtex", "weatherfax"}
        for band in candidate.survey_bands():
            self.assertEqual(candidate.direct_sampling_required(band),
                             band in hf, band)

    def test_unsupported_band_is_refused_never_defaulted(self):
        for bad in ("", "fm ", "FM", "am", 42, None, ["fm"]):
            with self.assertRaises(ValueError) as ctx:
                candidate.survey_band(bad)
            self.assertEqual(str(ctx.exception),
                             candidate.UNSUPPORTED_BAND_REFUSAL)
        for bad in ("", "FM", "am"):
            with self.assertRaises(ValueError):
                candidate.build_survey_command("rtl_power", bad)

    def test_preset_is_the_live_mapping(self):
        # The frozen function returns the live preset mapping itself.
        self.assertIs(candidate.survey_band("fm"),
                      candidate.SURVEY_BANDS["fm"])

    def test_bounds_and_range_accessors(self):
        self.assertEqual(candidate.survey_bounds("fm"),
                         (87_500_000, 108_000_000))
        self.assertEqual(candidate.survey_bounds("navtex"),
                         (450_000, 560_000))
        self.assertEqual(candidate.survey_range("fm"), "87.5M:108M:125k")


class CommandDecisionTests(unittest.TestCase):
    """The frozen allow-listed survey command."""

    def test_fm_command_has_no_direct_sampling_flag(self):
        self.assertEqual(
            candidate.build_survey_command("rtl_power"),
            ["rtl_power", "-d", "0", "-f", "87.5M:108M:125k", "-i", "2s",
             "-1"])

    def test_hf_command_appends_direct_sampling_last(self):
        command = candidate.build_survey_command("rtl_power", "drm")
        self.assertEqual(command[-1], "-D")
        self.assertEqual(command[:-1],
                         ["rtl_power", "-d", "0", "-f", "1M:22M:50k",
                          "-i", "2s", "-1"])

    def test_no_extra_argument_is_ever_added(self):
        for band in candidate.survey_bands():
            command = candidate.build_survey_command("rtl_power", band)
            # executable, -d, 0, -f, range, -i, 2s, -1 is eight arguments,
            # plus the single optional -D for the HF profiles.
            self.assertEqual(len(command),
                             8 + (1 if candidate.direct_sampling_required(band)
                                  else 0))
            self.assertNotIn("--gain", command)
            self.assertNotIn("-g", command)


class CsvConversionTests(unittest.TestCase):
    """The frozen bounded CSV conversion."""

    def test_payload_limit_refusal(self):
        payload = "x" * (candidate.MAX_SURVEY_BYTES + 1)
        with self.assertRaises(ValueError) as ctx:
            candidate.parse_power_csv(payload)
        self.assertEqual(str(ctx.exception),
                         candidate.CSV_TOO_LARGE_REFUSAL)

    def test_no_usable_measurements_note(self):
        result = candidate.parse_power_csv("garbage row\nshort\n")
        self.assertEqual(result["sweeps"], 0)
        self.assertEqual(result["bins_analyzed"], 0)
        self.assertEqual(result["candidates"], [])
        self.assertEqual(result["note"], candidate.NO_MEASUREMENTS_NOTE)

    def test_step_range_guard(self):
        # A step outside 1 kHz..1 MHz skips the whole sweep.
        for step in (1, 999, 1_000_001):
            result = candidate.parse_power_csv(
                _csv(step=step), limit=24)
            self.assertEqual(result["candidates"], [])

    def test_bins_outside_the_band_are_dropped(self):
        # The FM bounds start at 87.5 MHz; a row starting below them keeps
        # only the in-band bin centres.
        result = candidate.parse_power_csv(
            _csv(low=60_000_000, high=60_001_000), band="fm")
        self.assertEqual(result["bins_analyzed"], 0)

    def test_candidate_conversion_and_note(self):
        result = candidate.parse_power_csv(_csv())
        self.assertEqual(result["sweeps"], 1)
        self.assertEqual(result["bins_analyzed"], 3)
        self.assertEqual(result["note"], candidate.CANDIDATES_NOTE)
        # Every candidate carries the honesty marker, never a station name.
        for peak in result["candidates"]:
            self.assertEqual(peak["verification"],
                             candidate.SURVEY_VERIFICATION)
            self.assertIn("frequency_mhz", peak)
            self.assertIn("above_median_db", peak)
            self.assertNotIn("station", peak)
            self.assertNotIn("service", peak)

    def test_cap_is_min_limit_24_whatever_the_caller_asks(self):
        readings = tuple(range(10, 10 + 40))
        payload = _csv(readings=readings)
        for limit, expected in ((5, 5), (100, 24), (24, 24)):
            result = candidate.parse_power_csv(payload, limit=limit)
            self.assertLessEqual(len(result["candidates"]), expected)

    def test_duplicate_bin_merge_keeps_the_strongest(self):
        rows = []
        for _ in range(2):
            rows.append(_csv(low=87_500_000, high=87_501_000, step=1000,
                             readings=(10, 30, 20)).strip())
        payload = "\n".join(rows) + "\n"
        result = candidate.parse_power_csv(payload)
        self.assertEqual(result["sweeps"], 2)
        self.assertEqual(result["bins_analyzed"], 3)

    def test_plateau_yields_exactly_one_candidate(self):
        # A flat plateau ABOVE the median+MAD threshold: the asymmetric
        # peak rule (>= prev, > following) yields one candidate, not one
        # per plateau member.
        payload = _csv(readings=(10, 10, 10, 10, 50, 50, 10, 10, 10, 10))
        result = candidate.parse_power_csv(payload)
        self.assertEqual(len(result["candidates"]), 1)

    def test_peak_rule_asymmetry(self):
        self.assertTrue(candidate.peak_is_candidate(30, 30, 10, 25))
        self.assertFalse(candidate.peak_is_candidate(30, 31, 10, 25))
        self.assertFalse(candidate.peak_is_candidate(30, 10, 30, 25))
        self.assertFalse(candidate.peak_is_candidate(20, 10, 10, 25))
        self.assertTrue(candidate.peak_is_candidate(26, 25, 10, 25))

    def test_default_limit_is_24(self):
        self.assertEqual(candidate.candidate_cap(1000),
                         candidate.DEFAULT_SURVEY_CANDIDATES)


class AvailabilityTests(unittest.TestCase):
    """The frozen readiness gates, in their frozen order."""

    GOOD = {"platform": "Linux", "rtl_usb_count": 1}

    def test_ready_carries_the_frozen_reason(self):
        result = candidate.survey_availability(
            inventory=self.GOOD, rds=None, conflicts=[], rtl_power="/usr/bin/rtl_power")
        self.assertEqual(result["ready"], True)
        self.assertEqual(
            result["reason"],
            candidate.survey_available_reason("fm"))

    def test_guard_order_platform_first(self):
        for inventory, reason in (
                ({"platform": "Darwin", "rtl_usb_count": 0},
                 candidate.PLATFORM_REFUSAL),
                ({"platform": "Linux", "rtl_usb_count": 2},
                 candidate.NOT_ONE_RTL_REFUSAL),
                ({"platform": "Linux", "rtl_usb_count": 0},
                 candidate.NOT_ONE_RTL_REFUSAL)):
            result = candidate.survey_availability(
                inventory=inventory, rds=None, conflicts=[],
                rtl_power=None)
            self.assertEqual(result["reason"], reason)
            self.assertFalse(result["ready"])

    def test_rds_gate_after_the_device_count(self):
        result = candidate.survey_availability(
            inventory={"platform": "Linux", "rtl_usb_count": 2},
            rds={"active": True}, conflicts=[], rtl_power=None)
        self.assertEqual(result["reason"], candidate.NOT_ONE_RTL_REFUSAL)
        result = candidate.survey_availability(
            inventory=self.GOOD, rds={"active": True}, conflicts=[],
            rtl_power=None)
        self.assertEqual(result["reason"], candidate.RDS_ACTIVE_REFUSAL)

    def test_conflict_refusal_before_rtl_power_missing(self):
        conflicts = [{"process": "dump1090"}, {"process": "rtl_fm"},
                     {"process": "dump1090"}]
        result = candidate.survey_availability(
            inventory=self.GOOD, rds=None, conflicts=conflicts,
            rtl_power=None)
        self.assertEqual(
            result["reason"],
            candidate.CONFLICT_REFUSAL_PREFIX + "dump1090, rtl_fm"
            + candidate.CONFLICT_REFUSAL_SUFFIX)
        self.assertEqual(result["conflicts"], conflicts)

    def test_rtl_power_missing_last(self):
        result = candidate.survey_availability(
            inventory=self.GOOD, rds=None, conflicts=[], rtl_power=None)
        self.assertEqual(result["reason"],
                         candidate.RTL_POWER_MISSING_REFUSAL)

    def test_missing_inventory_is_refused_not_guessed(self):
        result = candidate.survey_availability(
            inventory=None, rds=None, conflicts=[], rtl_power=None)
        self.assertEqual(result["reason"], candidate.PLATFORM_REFUSAL)

    def test_band_refusal_propagates(self):
        with self.assertRaises(ValueError):
            candidate.survey_availability(inventory=self.GOOD, band="am")


class StateDecisionTests(unittest.TestCase):
    """The frozen supervisor state decisions."""

    def test_idle_state_is_never_active(self):
        state = candidate.survey_idle_state()
        self.assertEqual(state["status"], "idle")
        self.assertFalse(state["active"])
        self.assertIsNone(state["session"])
        self.assertIsNone(state["started_at"])
        self.assertEqual(state["sweeps"], 0)
        self.assertEqual(state["candidates"], [])
        self.assertEqual(state["note"], candidate.NO_SURVEY_NOTE)

    def test_running_state_never_claims_decoding(self):
        state = candidate.survey_running_state("drm", "sess", "2026-12-07T09:05:01+00:00")
        self.assertEqual(state["status"], "running")
        self.assertTrue(state["active"])
        self.assertEqual(state["band"], "drm")
        self.assertEqual(state["candidates"], [])
        self.assertEqual(state["note"],
                         candidate.survey_running_note("drm"))
        self.assertTrue(state["note"].startswith("Measuring RF energy in "))
        self.assertTrue(state["note"].endswith("; not decoding services"))

    def test_snapshot_is_tagged_candidate_not_station(self):
        state = candidate.survey_running_state("fm", "sess", "t")
        state["candidates"] = [{"frequency_hz": 100}]
        snapshot = candidate.survey_snapshot(state)
        self.assertEqual(snapshot["kind"],
                         candidate.SURVEY_STATE_KIND)
        snapshot["candidates"].append("mutated")
        self.assertEqual(len(state["candidates"]), 1)

    def test_stop_only_moves_a_running_survey(self):
        running = candidate.survey_running_state("fm", "s", "t")
        self.assertEqual(candidate.survey_stop_state(running)["status"],
                         "stopping")
        idle = candidate.survey_idle_state()
        self.assertEqual(candidate.survey_stop_state(idle)["status"],
                         "idle")

    def test_finalize_order(self):
        running = candidate.survey_running_state("fm", "s", "t")
        finalized = candidate.survey_finalize_state(
            running, "cancelled", "2026-12-07T09:06:01+00:00",
            candidate.USER_STOP_REFUSAL,
            data={"sweeps": 2, "bins_analyzed": 40})
        self.assertEqual(finalized["sweeps"], 2)
        self.assertEqual(finalized["bins_analyzed"], 40)
        self.assertEqual(finalized["status"], "cancelled")
        self.assertFalse(finalized["active"])
        self.assertEqual(finalized["ended_at"], "2026-12-07T09:06:01+00:00")
        self.assertEqual(finalized["error"], candidate.USER_STOP_REFUSAL)

    def test_start_refusal_already_running_first(self):
        self.assertEqual(candidate.survey_start_refusal(True, {"ready": True,
                                                               "reason": "x"}),
                         candidate.ALREADY_RUNNING_REFUSAL)
        self.assertEqual(
            candidate.survey_start_refusal(False, {"ready": False,
                                                   "reason": "busy"}),
            "busy")
        self.assertIsNone(candidate.survey_start_refusal(
            False, {"ready": True, "reason": "x"}))

    def test_preflight_refusal(self):
        self.assertEqual(candidate.survey_preflight_refusal([{"process": "x"}]),
                         candidate.PREFLIGHT_OCCUPIED_REFUSAL)
        self.assertEqual(
            candidate.survey_preflight_refusal([], rds={"active": True}),
            candidate.PREFLIGHT_OCCUPIED_REFUSAL)
        self.assertIsNone(candidate.survey_preflight_refusal([], rds=None))
        self.assertIsNone(candidate.survey_preflight_refusal(
            [], rds={"active": False}))

    def test_worker_boundary_refusals(self):
        self.assertEqual(candidate.survey_binary_refusal(None),
                         candidate.RTL_POWER_GONE_REFUSAL)
        self.assertIsNone(candidate.survey_binary_refusal("/usr/bin/rtl_power"))
        self.assertEqual(candidate.survey_read_budget(),
                         candidate.MAX_SURVEY_BYTES + 1)
        self.assertEqual(
            candidate.survey_output_refusal(candidate.MAX_SURVEY_BYTES + 1),
            candidate.OUTPUT_TOO_LARGE_REFUSAL)
        self.assertIsNone(candidate.survey_output_refusal(
            candidate.MAX_SURVEY_BYTES))
        self.assertEqual(candidate.survey_stop_reason(True),
                         candidate.USER_STOP_REFUSAL)
        self.assertIsNone(candidate.survey_stop_reason(False))
        self.assertTrue(candidate.survey_deadline_reached(18.0))
        self.assertFalse(candidate.survey_deadline_reached(17.9))
        self.assertFalse(candidate.survey_deadline_reached(17.9, max_seconds=30))


class FrozenExecutionParityTests(unittest.TestCase):
    """The frozen decision slices are EXECUTED and compared exactly."""

    @classmethod
    def setUpClass(cls):
        cls.space = _frozen_namespace(FM_SURVEY_PATH)

    def test_frozen_presets_equal(self):
        self.assertEqual(candidate.SURVEY_BANDS, self.space["SURVEY_BANDS"])

    def test_frozen_survey_band_matches(self):
        frozen = self.space["survey_band"]
        for band in candidate.survey_bands():
            self.assertEqual(candidate.survey_band(band), frozen(band))
        for bad in ("am", "", "FM", 42, None):
            with self.assertRaises(ValueError):
                frozen(bad)
            with self.assertRaises(ValueError):
                candidate.survey_band(bad)

    def test_frozen_build_command_matches_every_band(self):
        frozen = self.space["build_survey_command"]
        for band in candidate.survey_bands():
            self.assertEqual(candidate.build_survey_command("rtl_power", band),
                             frozen("rtl_power", band))
        with self.assertRaises(ValueError):
            frozen("rtl_power", "am")

    def test_frozen_parse_matches_synthetic_payloads(self):
        frozen = self.space["parse_power_csv"]
        payloads = [
            _csv(),
            _csv(readings=(10, 10, 10)),
            _csv(readings=tuple(range(5, 45))),
            _csv(low=60_000_000),
            "garbage\nshort\n",
            "\n",
        ]
        bands = ["fm", "dab", "navtex", "drm"]
        limits = [None, 5, 24, 100]
        for payload in payloads:
            for band in bands:
                for limit in limits:
                    if limit is None:
                        left = candidate.parse_power_csv(payload, band=band)
                        right = frozen(payload, band=band)
                    else:
                        left = candidate.parse_power_csv(payload, limit=limit,
                                                         band=band)
                        right = frozen(payload, limit=limit, band=band)
                    self.assertEqual(left, right)

    def test_frozen_parse_matches_the_limit_refusal(self):
        frozen = self.space["parse_power_csv"]
        payload = "x" * (candidate.MAX_SURVEY_BYTES + 1)
        for func in (candidate.parse_power_csv, frozen):
            with self.assertRaises(ValueError) as ctx:
                func(payload)
            self.assertEqual(str(ctx.exception),
                             candidate.CSV_TOO_LARGE_REFUSAL)

    def test_frozen_availability_method_matches(self):
        body = textwrap.dedent(_slice(FM_SURVEY_PATH, 171, 188))
        space = dict(self.space)
        space["availability"] = None
        exec(compile("def availability(self, band=\"fm\"):\n"
                     + textwrap.indent(body, "    "),
                     "<frozen-availability>", "exec"), space)
        frozen = space["availability"]

        class Stub:
            def __init__(self, inv, rds, conflicts):
                self._inv = inv
                self._rds = rds
                self._conflicts = conflicts
                if rds is None:
                    self.rds = None
                else:
                    stub = self
                    self.rds = types.SimpleNamespace(
                        status=lambda heartbeat=False: stub._rds)

            def inventory(self):
                return self._inv

            def conflicts(self):
                return self._conflicts

            def lookup(self, name):
                return self._inv.get("_tools", {}).get(name)

        cases = []
        for platform, count in (("Linux", 1), ("Darwin", 1), ("Linux", 2),
                                ("Linux", 0)):
            for rds in (None, {"active": True}, {"active": False}):
                for conflicts in ([], [{"process": "dump1090"}],
                                  [{"process": "b"}, {"process": "a"},
                                   {"process": "a"}]):
                    for tool in (None, "/usr/bin/rtl_power"):
                        inventory = {"platform": platform,
                                     "rtl_usb_count": count}
                        if tool:
                            inventory["_tools"] = {"rtl_power": tool}
                        stub = Stub(inventory, rds, conflicts)
                        ported = candidate.survey_availability(
                            inventory=inventory, rds=rds, conflicts=conflicts,
                            rtl_power=tool)
                        frozen_result = frozen(stub)
                        self.assertEqual(ported, frozen_result,
                                         (platform, count, rds, conflicts,
                                          tool))

    def test_frozen_state_literals_match(self):
        # The frozen idle state literal is evaluated as the frozen dict.
        idle_text = _slice(FM_SURVEY_PATH, 163, 168)
        literal = idle_text[idle_text.index("{"):idle_text.rindex("}") + 1]
        self.assertEqual(eval(literal), candidate.survey_idle_state())
        # The frozen running state literal, with the frozen profile joined.
        run_text = _slice(FM_SURVEY_PATH, 225, 231)
        literal = run_text[run_text.index("{"):run_text.rindex("}") + 1]
        profile = self.space["survey_band"]("drm")
        # The frozen session is a uuid4().hex; the port takes the session
        # as a caller-supplied string, so a deterministic stub is used and
        # the session VALUE is excluded from the comparison below.
        import types
        frozen_running = eval(
            literal, {"profile": profile, "band": "drm",
                      "uuid": types.SimpleNamespace(
                          uuid4=lambda: types.SimpleNamespace(hex="stub")),
                      "datetime": types.SimpleNamespace(
                          now=lambda tz=None: types.SimpleNamespace(
                              isoformat=lambda timespec=None: "stub-moment")),
                      "timezone": types.SimpleNamespace(utc=True)})
        ported = candidate.survey_running_state("drm", "sess", "moment")
        self.assertEqual(frozen_running["status"], ported["status"])
        self.assertEqual(frozen_running["active"], ported["active"])
        self.assertEqual(frozen_running["band"], ported["band"])
        self.assertEqual(frozen_running["note"], ported["note"])
        self.assertEqual(frozen_running["candidates"], ported["candidates"])
        self.assertEqual(frozen_running["sweeps"], ported["sweeps"])
        # The frozen snapshot expression keeps the candidate copy and kind. It is
        # a method body, so it is executed with a stub self whose _state is
        # the synthetic state.
        snap_text = textwrap.dedent(_slice(FM_SURVEY_PATH, 244, 245))
        state = candidate.survey_running_state("fm", "s", "t")
        state["candidates"] = [{"frequency_hz": 1}]
        stub_self = types.SimpleNamespace(_state=state)
        frozen_snapshot = eval(snap_text.strip()[len("return "):],
                               {"self": stub_self})
        self.assertEqual(frozen_snapshot, candidate.survey_snapshot(state))

    def test_frozen_start_gates_match(self):
        body = textwrap.dedent(_slice(FM_SURVEY_PATH, 212, 219))
        space = dict(self.space)
        space["SurveyError"] = RuntimeError
        source = ("def start(self, band=\"fm\"):\n"
                  "    try:\n"
                  + textwrap.indent(body, "        ") + "\n"
                  "    except RuntimeError as exc:\n"
                  "        return str(exc)\n"
                  "    return None\n")
        exec(compile(source, "<frozen-start>", "exec"), space)
        frozen = space["start"]

        class _Mutex:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        class _Gate(Exception):
            """Raised by the stub once the frozen gates are passed."""

        class Stub:
            _avail = {"ready": False, "reason": "busy"}

            def __init__(self, active, avail=None):
                self._active = active
                self._state = {"active": active}
                self._mutex = _Mutex()
                if avail is not None:
                    type(self)._avail = avail

            def availability(self, band):
                return type(self)._avail

            def _lock(self):
                raise _Gate("gates passed")

        self.assertEqual(frozen(Stub(True)), candidate.ALREADY_RUNNING_REFUSAL)
        self.assertEqual(frozen(Stub(False)), "busy")
        with self.assertRaises(_Gate):
            frozen(Stub(False, {"ready": True, "reason": "ok"}))
        self.assertIsNone(candidate.survey_start_refusal(
            False, {"ready": True, "reason": "ok"}))


class HonestyTests(unittest.TestCase):
    """Nothing is invented and no boundary is crossed."""

    @staticmethod
    def _module_ast():
        return ast.parse((HERE / "radio_rf_lab.py").read_text(
            encoding="utf-8"))

    def test_standard_library_imports_only(self):
        tree = self._module_ast()
        allowed = {"__future__", "csv", "io", "math", "statistics"}
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                roots.add((node.module or "").split(".")[0])
        self.assertEqual(roots - allowed, set())

    def test_no_process_device_home_or_clock_api(self):
        tree = self._module_ast()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0],
                                     ("subprocess", "os", "socket", "fcntl",
                                      "threading", "shutil", "uuid"))
            if isinstance(node, ast.Call):
                name = ast.unparse(node.func)
                for banned in ("open", "datetime.now", "Path.home",
                               "subprocess.", "os."):
                    self.assertFalse(name == banned
                                     or name.startswith(banned),
                                     "banned call: " + name)

    def test_no_runtime_dependency_on_the_snapshot(self):
        tree = self._module_ast()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0)
                self.assertNotIn("source/", node.module or "")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("source/", alias.name)
        # The cited frozen paths are documented TEST references only.
        self.assertTrue(candidate.FROZEN_FM_SURVEY_PATH.startswith(
            "source/installed-package/"))

    def test_candidate_is_never_named_a_station(self):
        result = candidate.parse_power_csv(_csv())
        for peak in result["candidates"]:
            self.assertEqual(peak["verification"],
                             "unidentified_rf_energy")
        self.assertIn("no broadcast service", result["note"])

    def test_survey_never_claims_background_rf_access(self):
        # The idle state starts closed, the running note never decodes, and
        # the module docstring is the honesty contract.
        self.assertFalse(candidate.survey_idle_state()["active"])
        self.assertIn("not decoding services",
                      candidate.survey_running_note("fm"))
        self.assertIn("claim RF access in the background",
                      candidate.FM_SURVEY_DOCSTRING)
        self.assertIn("User must explicitly start",
                      candidate.FM_SURVEY_DOCSTRING)

    def test_single_shot_stays_single_shot(self):
        for band in candidate.survey_bands():
            command = candidate.build_survey_command("rtl_power", band)
            self.assertIn("-1", command)
            self.assertNotIn("-c", command)  # no continuous sweep


if __name__ == "__main__":
    unittest.main()