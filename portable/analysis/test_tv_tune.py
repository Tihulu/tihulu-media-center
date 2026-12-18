#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``tv.tune`` candidate surface.

Synthetic input ONLY: no tuner, no ``/dev/dvb``, no DVB device manager, no
socket, no ``$XDG_RUNTIME_DIR`` read, no MPEG-TS stream, no Qt, no fuser, no
subprocess, no HOME, no network and no owner data is read, started or
required. Source names are plain strings, frequencies are plain integers,
refusals are plain sentences and markers are plain byte strings.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the targeted scan source and its prepend,
   the detected-frequency table and its transponder properties, the
   connected-frontend inventory, the reacquire retry decision and its
   frozen validity guard, the four refusal branches and their sentences,
   the two diagnostic notes with their placeholder rendering, the
   observe-only owner marker gate, the loopback relay URL guard, the
   operator-configured channel decision, the relay availability decision,
   the lease gate and the channel selection.
2. **Parity tests** — the SAME synthetic input is fed to the FROZEN
   baseline blobs (``7821769…``, read read-only through a bounded
   ``git cat-file`` and imported from test-owned temp files):
   ``tv_tune_state.read_native_tune`` reads caller-built marker files and
   ``live_tv.validate_local_tv_url`` / ``load_channels`` run directly on the
   synthetic payload, and every answer is compared exactly with the
   candidate; every frozen C++ line, constant and guard order is quoted
   verbatim from ``patch_upstream.py``'s own blob.
3. **Honesty tests** — nothing is invented: an invalid marker is never
   guessed, an unknown channel never falls back, a loopback URL is never
   widened, a configured channel is never presented as RF reception, and
   the candidate imports the standard library only with no runtime
   dependency on the protected snapshot.

The frozen blobs are the parity reference, never a runtime dependency of the
candidate: the candidate module imports the standard library only.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_tv_tune.py, so the worktree root is
# exactly one directory above this one. It is VERIFIED against git below: the
# frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import tv_tune as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_BLOBS = {
    "tv_tune_state": "source/installed-package/kaffeine_next/tv_tune_state.py",
    "live_tv": "source/installed-package/textcenter/live_tv.py",
    "patch_upstream": "source/installed-package/kaffeine_next/patch_upstream.py",
}
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Verbatim lines of the frozen C++ anchor (patch_upstream.py), quoted so a
# silent drift of the candidate cannot hide behind the parity comparison.
FROZEN_CPP_LINES = (
    'if (type == DvbT2)',
    'list.prepend(QLatin1String("TIHULU tested: 538 / 586 / 626 MHz"));',
    'scanSource.second == QLatin1String("TIHULU tested: 538 / 586 / 626 MHz")) {',
    'const int hz[] = { 538000000, 586000000, 626000000 };',
    't2->bandwidth = DvbT2Transponder::Bandwidth8MHz;',
    't2->modulation = DvbT2Transponder::ModulationAuto;',
    't2->fecRateHigh = DvbTransponderBase::FecAuto;',
    't2->fecRateLow = DvbTransponderBase::FecAuto;',
    't2->transmissionMode = DvbT2Transponder::TransmissionModeAuto;',
    't2->guardInterval = DvbT2Transponder::GuardIntervalAuto;',
    't2->hierarchy = DvbT2Transponder::HierarchyAuto;',
    't2->streamId = 0; // previously tested PLP 0; other PLPs require discovery',
    'if (entry.device == NULL) continue;',
    '++connectedDvbFrontends;',
    'if (configured->name.isEmpty()) continue;',
    'usableSources.append(configured->name);',
    'if (configured->name == requestedSource)',
    'hasConnectedMatchingSource = true;',
    'const bool recording = manager->getRecordingModel()->hasActiveRecordings();',
    'if (hasConnectedMatchingSource && !recording &&',
    'internal->tihuluDeviceRetryCount < 2) {',
    'const int attempt = ++internal->tihuluDeviceRetryCount;',
    'QTimer::singleShot(attempt * 400, this, [this,epoch]() {',
    'if (internal->tihuluTuneEpoch != epoch ||',
    'channel.constData() == NULL) return;',
    '"TIHULU DVB channel retune pending: source=\'%s\', "',
    '"No connected DVB television tuner is available. "',
    '"This TV channel uses the source \'%1\', but no connected "',
    '"Open Television → Configure Television and match the DVB-T2 "',
    '"No tuner reset or channel settings were performed."',
)


def _git_toplevel(cwd: Path):
    """The verified git toplevel of `cwd`, or None when git cannot answer."""
    try:
        probe = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                               cwd=str(cwd), stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or not probe.stdout:
        return None
    try:
        return Path(probe.stdout.decode("utf-8", "replace").strip())
    except ValueError:
        return None


GIT_ROOT = _git_toplevel(HERE)
ROOT_VERIFIED = GIT_ROOT is not None and GIT_ROOT == WORKTREE


def _frozen_source(path: str):
    """Bounded, read-only frozen-blob read (blob only, never a tree)."""
    try:
        probe = subprocess.run(
            ["git", "cat-file", "blob", f"{FROZEN_REF}:{path}"],
            cwd=str(WORKTREE), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or probe.stdout is None:
        return None
    if len(probe.stdout) > BLOB_MAX_BYTES:
        return None
    return probe.stdout


def _load_frozen(name: str):
    """Import one frozen module from a test-owned package directory.

    ``live_tv.py`` uses relative imports (``from .speech import ...``), so
    the frozen blobs are written into a test-owned ``textcenter`` package
    directory and imported as ``textcenter.<name>``: the frozen relative
    imports resolve exactly as they do in the protected snapshot. Only
    module-level code runs, and the two imported siblings are pure helpers.
    """
    blob = _frozen_source(FROZEN_BLOBS[name])
    if blob is None:
        return None
    listing = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", FROZEN_REF,
         "source/installed-package/textcenter/"],
        cwd=str(WORKTREE), stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    names = [line for line in listing.stdout.decode("utf-8",
                                                    "replace").splitlines()
             if line.endswith(".py")] if listing.returncode == 0 else []
    temp = tempfile.mkdtemp(prefix="tihulu-frozen-")
    package = Path(temp) / "textcenter"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    for path in names:
        source = _frozen_source(path)
        if source is not None:
            (package / Path(path).name).write_bytes(source)
    companion = Path(temp) / "tv_center"
    companion.mkdir()
    (companion / "__init__.py").write_text("", encoding="utf-8")
    language = _frozen_source(
        "source/installed-package/tv_center/language_codes.py")
    if language is not None:
        (companion / "language_codes.py").write_bytes(language)
    sys.path.insert(0, temp)
    (package / f"{name}.py").write_bytes(blob)
    spec = importlib.util.spec_from_file_location(
        f"textcenter.{name}", package / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except (ImportError, SyntaxError, OSError, ValueError):
        sys.modules.pop(spec.name, None)
        return None
    return module


FROZEN_STATE = _load_frozen("tv_tune_state")
FROZEN_LIVE = _load_frozen("live_tv")
FROZEN_READY = FROZEN_STATE is not None and FROZEN_LIVE is not None


def skip_unless_frozen(func):
    """Mark a parity test as skipped when a frozen blob is unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blobs unreadable from this worktree"
                               )(func)


# ---------------------------------------------------------------------------
# Synthetic helpers (plain in-process values, no device and no marker file).
# ---------------------------------------------------------------------------
SOCKET = "/run/user/1000/tihulu-dvb-4242.sock"
MARKER = b"7 1001 2002\n"


def device(configs, present=True):
    """One synthetic DVB device configuration entry."""
    return {"device": "usb0" if present else None, "configs": configs}


def entry_sources(*names):
    """One synthetic per-source configuration list."""
    return [{"name": name} for name in names]


def channel(id, name, url):
    """One synthetic operator-configured channel entry."""
    return {"id": id, "name": name, "url": url}


URL = "http://127.0.0.1:8443/stream/news"


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class ScanSourceContractTests(unittest.TestCase):
    """The frozen targeted scan source and its prepend decision."""

    def test_the_targeted_source_is_the_frozen_label(self):
        self.assertEqual(candidate.TARGETED_SCAN_SOURCE,
                         "TIHULU tested: 538 / 586 / 626 MHz")
        self.assertEqual(candidate.SOURCE_TYPE_T2, "DvbT2")

    def test_the_targeted_source_is_prepended_for_t2_only(self):
        listed = candidate.scan_source_list(["Auto", "Astra 19.2E"], "DvbT2")
        self.assertEqual(listed[0], candidate.TARGETED_SCAN_SOURCE)
        self.assertEqual(listed[1:], ["Auto", "Astra 19.2E"])
        for source_type in ("DvbC", "DvbS", "DvbIP", "ATSC", "DvbT"):
            self.assertEqual(
                candidate.scan_source_list(["Auto"], source_type), ["Auto"])

    def test_the_targeted_match_is_exact(self):
        self.assertTrue(candidate.is_targeted_scan_source(
            candidate.TARGETED_SCAN_SOURCE))
        for name in ("TIHULU tested: 538 / 586 MHz", "tihulu tested", "",
                     "Auto", "TIHULU tested: 538 / 586 / 626 MHz extra"):
            self.assertFalse(candidate.is_targeted_scan_source(name), name)


class FrequencyContractTests(unittest.TestCase):
    """The frozen detected-frequency table and transponder properties."""

    def test_the_detected_frequencies_are_the_frozen_three(self):
        self.assertEqual(candidate.TESTED_FREQUENCIES_HZ,
                         (538000000, 586000000, 626000000))

    def test_every_transponder_carries_the_frozen_auto_properties(self):
        for frequency in candidate.TESTED_FREQUENCIES_HZ:
            properties = candidate.t2_transponder_properties(frequency)
            self.assertEqual(properties["frequency"], int(frequency))
            self.assertEqual(properties["bandwidth"], candidate.T2_BANDWIDTH)
            self.assertEqual(properties["modulation"], candidate.T2_MODULATION)
            self.assertEqual(properties["fec_rate_high"], candidate.T2_FEC_RATE_HIGH)
            self.assertEqual(properties["fec_rate_low"], candidate.T2_FEC_RATE_LOW)
            self.assertEqual(properties["transmission_mode"],
                             candidate.T2_TRANSMISSION_MODE)
            self.assertEqual(properties["guard_interval"],
                             candidate.T2_GUARD_INTERVAL)
            self.assertEqual(properties["hierarchy"], candidate.T2_HIERARCHY)
            self.assertEqual(properties["stream_id"],
                             candidate.TESTED_PLP_STREAM_ID)

    def test_the_known_list_is_exactly_the_three_detected_multiplexes(self):
        listed = candidate.targeted_transponders()
        self.assertEqual(len(listed), 3)
        self.assertEqual([row["frequency"] for row in listed],
                         list(candidate.TESTED_FREQUENCIES_HZ))

    def test_the_tested_plp_is_zero(self):
        self.assertEqual(candidate.TESTED_PLP_STREAM_ID, 0)


class FrontendInventoryContractTests(unittest.TestCase):
    """The frozen connected-frontend inventory decisions."""

    def test_a_null_device_never_counts(self):
        configs = [device(entry_sources("T")), device([], present=False)]
        self.assertEqual(candidate.connected_frontend_count(configs), 1)

    def test_a_present_frontend_without_a_source_still_counts(self):
        self.assertEqual(candidate.connected_frontend_count(
            [device([]), device(entry_sources("T"))]), 2)

    def test_the_usable_names_skip_an_empty_or_absent_name(self):
        configs = [device([{"name": "T"}, {"name": ""}, {"name": None}]),
                   device([{"name": "T2"}], present=False)]
        self.assertEqual(candidate.usable_source_names(configs), ["T"])

    def test_a_malformed_config_list_is_skipped(self):
        configs = [{"device": "usb0", "configs": "not a list"},
                   device(entry_sources("T"))]
        self.assertEqual(candidate.usable_source_names(configs), ["T"])
        configs = [{"device": "usb0"},
                   device(entry_sources("T"))]
        self.assertEqual(candidate.usable_source_names(configs), ["T"])

    def test_the_match_requires_an_exact_source_name(self):
        names = ["T-HD", "T2"]
        self.assertTrue(candidate.source_matches_connected("T2", names))
        self.assertFalse(candidate.source_matches_connected("t2", names))
        self.assertFalse(candidate.source_matches_connected("T-HD-2", names))

    def test_the_source_inventory_is_independent_of_the_count(self):
        configs = [device([]), device(entry_sources("T2"))]
        self.assertEqual(candidate.connected_frontend_count(configs), 2)
        self.assertFalse(candidate.source_matches_connected(
            "T", candidate.usable_source_names(configs)))
        self.assertTrue(candidate.source_matches_connected(
            "T2", candidate.usable_source_names(configs)))


class ReacquireContractTests(unittest.TestCase):
    """The frozen reacquire retry decision and its validity guard."""

    def test_the_settling_delay_is_the_frozen_multiple(self):
        self.assertEqual(candidate.REACQUIRE_BACKOFF_MS, 400)
        for attempt in (1, 2, 3):
            self.assertEqual(candidate.reacquire_retry_delay_ms(attempt),
                             400 * attempt)

    def test_a_retry_needs_a_matching_source_no_recording_and_a_bound(self):
        decision = candidate.tune_reacquire_decision(True, False, 0)
        self.assertEqual(decision, ("retry", 1, 400))
        decision = candidate.tune_reacquire_decision(True, False, 1)
        self.assertEqual(decision, ("retry", 2, 800))

    def test_an_unmatched_source_or_a_recording_refuses(self):
        for matching, recording in ((False, False), (True, True)):
            self.assertEqual(
                candidate.tune_reacquire_decision(matching, recording, 0),
                ("refuse", 0, 0))

    def test_the_attempt_bound_is_a_real_bound(self):
        self.assertEqual(candidate.MAX_REACQUIRE_ATTEMPTS, 2)
        self.assertEqual(
            candidate.tune_reacquire_decision(True, False, 2), ("refuse", 2, 0))
        self.assertEqual(
            candidate.tune_reacquire_decision(True, False, 3), ("refuse", 3, 0))

    def test_the_deferred_replay_requires_the_same_epoch(self):
        self.assertTrue(candidate.retry_still_valid(7, 7, True))
        self.assertFalse(candidate.retry_still_valid(7, 8, True))
        self.assertFalse(candidate.retry_still_valid(7, 7, False))

    def test_the_deferred_replay_requires_a_selected_channel(self):
        self.assertTrue(candidate.retry_still_valid(7, 7, True))
        self.assertFalse(candidate.retry_still_valid(7, 7, ""))


class RefusalBranchContractTests(unittest.TestCase):
    """The frozen refusal-branch order and their sentences."""

    def test_a_recording_explains_the_failure_first(self):
        self.assertEqual(candidate.frontend_refusal_branch(
            True, 0, False), candidate.BRANCH_RECORDING)
        self.assertEqual(candidate.frontend_refusal_message(
            True, 0, False), candidate.REFUSAL_RECORDING)

    def test_a_zero_frontend_count_reports_no_tuner(self):
        self.assertEqual(candidate.frontend_refusal_branch(
            False, 0, True), candidate.BRANCH_NO_TUNER)
        self.assertEqual(candidate.frontend_refusal_message(
            False, 0, True), candidate.REFUSAL_NO_TUNER)

    def test_a_missing_exact_source_reports_the_mismatch(self):
        branch = candidate.frontend_refusal_branch(False, 2, False)
        self.assertEqual(branch, candidate.BRANCH_SOURCE_MISMATCH)
        sentence = candidate.frontend_refusal_message(
            False, 2, False, "T-HD", ["T2", "Astra"])
        self.assertIn("T-HD", sentence)
        self.assertIn("T2, Astra", sentence)
        self.assertIn(candidate.REFUSAL_SOURCE_MISMATCH.split("%1")[0], sentence)

    def test_a_matched_but_unacquired_frontend_is_the_last_branch(self):
        self.assertEqual(candidate.frontend_refusal_branch(
            False, 2, True), candidate.BRANCH_NOT_ACQUIRED)
        self.assertEqual(candidate.frontend_refusal_message(
            False, 2, True), candidate.REFUSAL_NOT_ACQUIRED)

    def test_no_refusal_suggests_a_permission_change_or_a_reset(self):
        # Only the stock recording sentence keeps its frozen permission
        # wording; the three TIHULU branches never suggest one.
        self.assertIn("permissions are wrong", candidate.REFUSAL_RECORDING)
        for sentence in (candidate.REFUSAL_NO_TUNER, candidate.REFUSAL_SOURCE_MISMATCH,
                         candidate.REFUSAL_NOT_ACQUIRED):
            self.assertNotIn("permission", sentence.lower())
        self.assertIn("No tuner reset or channel settings were performed.",
                      candidate.REFUSAL_NOT_ACQUIRED)


class DiagnosticNoteContractTests(unittest.TestCase):
    """The frozen diagnostic notes and their placeholder rendering."""

    def test_the_pending_note_uses_the_frozen_argument_order(self):
        note = candidate.retune_pending_note("T-HD", 2)
        self.assertIn("source='T-HD'", note)
        self.assertIn("attempt 2/2", note)

    def test_the_unusable_note_uses_the_frozen_argument_order(self):
        note = candidate.unusable_frontend_note("T-HD", 2, ["T2"], True, 2)
        self.assertIn("source='T-HD'", note)
        self.assertIn("connected receivers=2", note)
        self.assertIn("source matches connected tuner=1", note)
        self.assertIn("attempts=2", note)
        self.assertIn("--diagnose-tuner", note)

    def test_the_render_substitutes_each_placeholder_once(self):
        rendered = candidate.render_placeholders("a=%1 b=%2 c=%1", "X", "Y")
        self.assertEqual(rendered, "a=X b=Y c=X")

    def test_the_diagnostic_render_fills_the_earliest_placeholder(self):
        rendered = candidate.render_diagnostic("a=%s b=%d c=%s", "X", 7, "Z")
        self.assertEqual(rendered, "a=X b=7 c=Z")

    def test_a_value_is_never_inserted_without_a_placeholder(self):
        self.assertEqual(candidate.render_diagnostic("no specifier", "X"),
                         "no specifier")


class OwnerMarkerContractTests(unittest.TestCase):
    """The frozen observe-only owner marker gate."""

    def test_the_private_socket_name_pattern(self):
        self.assertEqual(candidate.socket_owner_pid(
            "tihulu-dvb-4242.sock"), "4242")
        for name in ("tihulu-dvb-.sock", "tihulu-dvb-12345678901.sock",
                     "other-dvb-1.sock", "tihulu-dvb-42.txt", "",
                     "dir/tihulu-dvb-1.sock", None):
            self.assertIsNone(candidate.socket_owner_pid(name), name)

    def test_the_marker_name_is_the_sibling_of_the_socket(self):
        self.assertEqual(
            candidate.marker_name_for_socket(SOCKET),
            "tihulu-tv-tune-4242.txt")

    def test_a_relative_path_or_a_foreign_name_is_ignored(self):
        self.assertIsNone(candidate.marker_name_for_socket(
            "tihulu-dvb-1.sock"))
        self.assertIsNone(candidate.marker_name_for_socket(
            "/run/user/1000/other.sock"))
        self.assertIsNone(candidate.marker_name_for_socket(SOCKET,
                                                           absolute_path=False))

    def test_the_file_guard_requires_an_owner_private_regular_file(self):
        facts = {"regular_file": True, "symlink": False,
                 "owner_uid": 1000, "expected_uid": 1000,
                 "size": 80}
        self.assertTrue(candidate.marker_read_allowed(**facts))
        for field, value in (("regular_file", False), ("symlink", True),
                             ("owner_uid", 1001), ("size", 81)):
            broken = dict(facts)
            broken[field] = value
            self.assertFalse(candidate.marker_read_allowed(**broken), field)

    def test_the_marker_payload_grammar(self):
        self.assertEqual(candidate.tune_marker_identity(MARKER), (7, 1001,
                                                                  2002))
        self.assertEqual(candidate.tune_marker_identity(b"1 0 0\n"),
                         (1, 0, 0))

    def test_an_invalid_payload_is_never_guessed(self):
        for raw in (b"0 1 2", b"1 65536 2", b"1 2 65536", b"1 0 2",
                    b"1 2", b"1 2 3 4", b"1  2 3", "text", None, b"1 2 3x"):
            self.assertIsNone(candidate.tune_marker_identity(raw), raw)

    def test_the_composed_gate_answers_none_for_every_failed_gate(self):
        self.assertIsNone(candidate.observe_owner_marker(
            "other.sock", MARKER))
        self.assertIsNone(candidate.observe_owner_marker(SOCKET, MARKER,
                                                        absolute_path=False))
        self.assertIsNone(candidate.observe_owner_marker(SOCKET, MARKER,
                                                        file_facts={
                                                            "regular_file": False,
                                                            "symlink": False,
                                                            "owner_uid": 1000,
                                                            "expected_uid": 1000,
                                                            "size": 80}))
        self.assertIsNone(candidate.observe_owner_marker(SOCKET, b"0 1 2"))
        self.assertEqual(candidate.observe_owner_marker(SOCKET, MARKER),
                         (7, 1001, 2002))


class RelayUrlContractTests(unittest.TestCase):
    """The frozen loopback relay URL guard."""

    def test_a_loopback_channel_url_is_accepted(self):
        self.assertEqual(candidate.local_tv_url_allowed(URL), URL)
        self.assertEqual(candidate.local_tv_url_allowed(
            "http://127.0.0.1:8443/stream/a"), "http://127.0.0.1:8443/stream/a")

    def test_a_long_or_non_string_url_is_refused(self):
        for value in ("http://127.0.0.1:8443/stream/" + "x" * 600, None, 8443):
            with self.assertRaises(ValueError) as caught:
                candidate.local_tv_url_allowed(value)
            self.assertEqual(str(caught.exception),
                             candidate.TV_SOURCE_LONG_REFUSAL)
        # A non-ASCII character passes the length gate and is refused by
        # the frozen character rule instead, exactly like the anchor.
        with self.assertRaises(ValueError) as caught:
            candidate.local_tv_url_allowed(
                "http://127.0.0.1:8443/stream/\u00e9")
        self.assertEqual(str(caught.exception),
                         candidate.TV_SOURCE_CHARS_REFUSAL)

    def test_a_remote_or_credentialed_url_is_refused(self):
        for value in ("https://127.0.0.1:8443/stream/a",
                      "http://192.168.1.5:8443/stream/a",
                      "http://user:pw@127.0.0.1:8443/stream/a",
                      "http://127.0.0.1:8443/stream/a#frag"):
            with self.assertRaises(ValueError) as caught:
                candidate.local_tv_url_allowed(value)
            self.assertEqual(str(caught.exception),
                             candidate.TV_SOURCE_LOOPBACK_REFUSAL)

    def test_a_privileged_or_absent_port_is_refused(self):
        for value in ("http://127.0.0.1/stream/a",
                      "http://127.0.0.1:80/stream/a"):
            with self.assertRaises(ValueError) as caught:
                candidate.local_tv_url_allowed(value)
            self.assertEqual(str(caught.exception),
                             candidate.TV_SOURCE_PORT_REFUSAL)
        # A port above 65535 is refused by the URL parser itself, before
        # the frozen range check, exactly like the anchor.
        with self.assertRaises(ValueError) as caught:
            candidate.local_tv_url_allowed("http://127.0.0.1:65536/stream/a")
        self.assertEqual(str(caught.exception), "Port out of range 0-65535")

    def test_a_non_stream_path_is_refused(self):
        for value in ("http://127.0.0.1:8443/", "http://127.0.0.1:8443/stream/",
                      "http://127.0.0.1:8443/other"):
            with self.assertRaises(ValueError) as caught:
                candidate.local_tv_url_allowed(value)
            self.assertEqual(str(caught.exception),
                             candidate.TV_SOURCE_PATH_REFUSAL)

    def test_a_query_or_control_character_is_refused(self):
        for value in ("http://127.0.0.1:8443/stream/a?x=1",
                      "http://127.0.0.1:8443/stream/a\n"):
            with self.assertRaises(ValueError) as caught:
                candidate.local_tv_url_allowed(value)
            self.assertEqual(str(caught.exception),
                             candidate.TV_SOURCE_CHARS_REFUSAL)

    def test_the_frozen_url_bound_is_six_hundred(self):
        self.assertEqual(candidate.TV_SOURCE_URL_MAX_CHARS, 600)


class ChannelConfigContractTests(unittest.TestCase):
    """The frozen operator-configured channel decision."""

    def payload(self, entries):
        """One synthetic channel configuration object."""
        return {"version": 1, "channels": entries}

    def test_a_versioned_list_of_channel_objects_is_accepted(self):
        channels = candidate.channel_entries_allowed(
            self.payload([channel("news", "News TV", URL)]))
        self.assertEqual(channels, [{"id": "news", "name": "News TV",
                                     "url": URL,
                                     "source_status": candidate.CHANNEL_SOURCE_STATUS}])

    def test_the_frozen_cap_is_sixty_four(self):
        entries = [channel("c%d" % index, "Name%d" % index, URL)
                   for index in range(candidate.MAX_CHANNELS + 8)]
        channels = candidate.channel_entries_allowed(self.payload(entries))
        self.assertEqual(len(channels), candidate.MAX_CHANNELS)

    def test_a_non_object_or_wrong_version_payload_is_empty(self):
        for payload in (None, "string", [], {"version": 2, "channels": []},
                        {"version": 1}, {"version": 1, "channels": "no"}):
            self.assertEqual(candidate.channel_entries_allowed(payload), [])

    def test_a_bad_url_discards_the_entry_before_the_identifier(self):
        channels = candidate.channel_entries_allowed(
            self.payload([channel("good", "Good", "https://example.com/x")]))
        self.assertEqual(channels, [])

    def test_a_bad_identifier_or_duplicate_is_discarded(self):
        # The frozen duplicate rule keeps the FIRST entry of an identifier
        # and discards the later ones; a malformed identifier never enters.
        channels = candidate.channel_entries_allowed(
            self.payload([channel("x" * 33, "Long", URL),
                          channel("dup", "One", URL),
                          channel("dup", "Two", URL),
                          channel("good", "Good", URL)]))
        self.assertEqual([(row["id"], row["name"]) for row in channels],
                         [("dup", "One"), ("good", "Good")])

    def test_an_empty_name_is_discarded(self):
        channels = candidate.channel_entries_allowed(
            self.payload([channel("good", "   ", URL)]))
        self.assertEqual(channels, [])

    def test_the_name_is_bounded_to_the_frozen_hundred(self):
        channels = candidate.channel_entries_allowed(
            self.payload([channel("good", "N" * 200, URL)]))
        self.assertEqual(len(channels[0]["name"]),
                         candidate.CHANNEL_NAME_MAX_CHARS)

    def test_every_accepted_entry_carries_the_frozen_capability(self):
        for row in candidate.channel_entries_allowed(
                self.payload([channel("good", "Good", URL)])):
            self.assertEqual(row["source_status"],
                             "operator_configured_not_rf_verified")


class RelaySessionContractTests(unittest.TestCase):
    """The frozen relay availability, lease and channel decisions."""

    def test_an_unconfigured_relay_has_no_channels(self):
        self.assertEqual(candidate.tv_relay_availability([], True, False),
                         {"ready": False,
                          "reason": candidate.AVAILABILITY_NO_CHANNELS})

    def test_a_missing_ffmpeg_or_an_active_session_refuses(self):
        for ffmpeg, active, reason in (
                (False, False, candidate.AVAILABILITY_NO_FFMPEG),
                (True, True, candidate.AVAILABILITY_ALREADY_ACTIVE)):
            self.assertEqual(candidate.tv_relay_availability([URL], ffmpeg,
                                                             active),
                             {"ready": False, "reason": reason})

    def test_a_ready_reason_is_never_a_tuner_lock(self):
        ready = candidate.tv_relay_availability([URL], True, False)
        self.assertTrue(ready["ready"])
        self.assertIn("not a DVB tuner lock", ready["reason"])

    def test_the_three_flags_must_be_real_booleans(self):
        for flags in ((1, False, True), (False, "yes", True),
                      (False, False, None)):
            with self.assertRaises(ValueError) as caught:
                candidate.requires_boolean_flags(*flags)
            self.assertEqual(str(caught.exception),
                             "TV flags must be Boolean")
        self.assertTrue(candidate.requires_boolean_flags(True, False, True))

    def test_the_lease_requires_the_owner_authorization(self):
        with self.assertRaises(candidate.UpstreamLeaseRefused) as caught:
            candidate.require_upstream_lease(False)
        self.assertEqual(str(caught.exception),
                         candidate.UPSTREAM_LEASE_REFUSAL)
        self.assertTrue(candidate.require_upstream_lease(True))

    def test_the_lease_refusal_is_a_runtime_error(self):
        self.assertTrue(issubclass(candidate.UpstreamLeaseRefused,
                                   RuntimeError))

    def test_an_unknown_channel_is_never_fallen_back_to(self):
        channels = [channel("news", "News", URL)]
        for channel_id in (None, "", "music", "News"):
            with self.assertRaises(ValueError) as caught:
                candidate.selected_relay_channel(channels, channel_id)
            self.assertEqual(str(caught.exception),
                             candidate.UNKNOWN_CHANNEL_REFUSAL)

    def test_a_configured_channel_is_selected_exactly(self):
        channels = [channel("news", "News", URL)]
        self.assertEqual(candidate.selected_relay_channel(channels, "news"),
                         channels[0])


# ---------------------------------------------------------------------------
# 2. Parity tests: the same synthetic input to frozen blob and candidate.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenMarkerParityTests(unittest.TestCase):
    """tv_tune_state.read_native_tune, marker for marker."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="tihulu-parity-")
        self.root = Path(self.temp.name)
        self.addCleanup(self.temp.cleanup)

    def write_marker(self, name, raw):
        """Caller-built marker file in a test-owned runtime directory."""
        path = self.root / name
        path.write_bytes(raw)
        return path

    def test_the_frozen_reader_and_the_candidate_agree(self):
        cases = [b"7 1001 2002\n", b"1 0 0\n", b"0 1 2", b"1 65536 2",
                 b"1 2 65536", b"1 0 2", b"1 2", b"1  2 3", "text".encode(),
                 b"1 2 3 4", b""]
        for raw in cases:
            socket = self.write_marker("tihulu-dvb-4242.sock", b"")
            marker = self.write_marker("tihulu-tv-tune-4242.txt", raw)
            expected = FROZEN_STATE.read_native_tune(socket)
            facts = {"regular_file": True, "symlink": False,
                     "owner_uid": os.getuid(), "expected_uid": os.getuid(),
                     "size": marker.stat().st_size}
            found = candidate.observe_owner_marker(socket, raw,
                                                   file_facts=facts)
            self.assertEqual(found, expected, (raw, expected))

    def test_a_relative_path_and_a_foreign_name_agree(self):
        for socket in ("tihulu-dvb-1.sock", "/x/y/other.sock"):
            self.assertEqual(
                FROZEN_STATE.read_native_tune(socket),
                candidate.observe_owner_marker(socket, b"1 1 1"))

    def test_the_size_and_ownership_guards_agree(self):
        socket = self.write_marker("tihulu-dvb-7.sock", b"")
        marker = self.write_marker("tihulu-tv-tune-7.txt", b"1 1 1\n")
        original = os.getuid
        try:
            os.getuid = lambda: 99
            frozen_refused = FROZEN_STATE.read_native_tune(socket)
        finally:
            os.getuid = original
        facts = {"regular_file": True, "symlink": False,
                 "owner_uid": 99, "expected_uid": os.getuid(),
                 "size": marker.stat().st_size}
        self.assertIsNone(frozen_refused)
        self.assertIsNone(candidate.observe_owner_marker(socket, b"1 1 1\n",
                                                         file_facts=facts))

    def test_randomized_markers_agree(self):
        rng = random.Random(89)
        socket = self.write_marker("tihulu-dvb-99.sock", b"")
        for _ in range(200):
            epoch = rng.randint(0, 5)
            raw = b"%d %d %d\n" % (epoch, rng.randint(0, 70000),
                                   rng.randint(0, 70000))
            if rng.choice([True, False]):
                raw = raw.replace(b" ", b"  ")
            marker = self.write_marker("tihulu-tv-tune-99.txt", raw)
            facts = {"regular_file": True, "symlink": False,
                     "owner_uid": os.getuid(), "expected_uid": os.getuid(),
                     "size": marker.stat().st_size}
            self.assertEqual(
                candidate.observe_owner_marker(socket, raw,
                                               file_facts=facts),
                FROZEN_STATE.read_native_tune(socket), raw)


@skip_unless_frozen
class FrozenRelayParityTests(unittest.TestCase):
    """live_tv.validate_local_tv_url / load_channels, input for input."""

    def test_randomized_urls_agree(self):
        rng = random.Random(97)
        hosts = ["127.0.0.1", "localhost", "192.168.1.5", ""]
        ports = ["8443", "80", "65536", "abc", ""]
        paths = ["/stream/news", "/stream/", "/", "/other", "/stream/a b"]
        for _ in range(200):
            value = "%s://%s:%s%s" % (rng.choice(["http", "https", "ftp"]),
                                      rng.choice(hosts),
                                      rng.choice(ports),
                                      rng.choice(paths))
            if rng.choice([True, False]):
                value += "?x=1"
            try:
                expected = FROZEN_LIVE.validate_local_tv_url(value)
            except ValueError as exc:
                expected = ("raised", str(exc))
            try:
                found = candidate.local_tv_url_allowed(value)
            except ValueError as exc:
                found = ("raised", str(exc))
            self.assertEqual(found, expected, value)

    def test_the_channel_decisions_agree(self):
        rng = random.Random(101)
        urls = ["http://127.0.0.1:8443/stream/news", "https://example.com/x",
                "http://127.0.0.1/stream/a", None, 5]
        keys = ["news", "music", "x" * 33, "", "dup"]
        for _ in range(120):
            entries = []
            for _ in range(rng.randint(0, 5)):
                entries.append({"id": rng.choice(keys),
                                "name": rng.choice(["News", " ", None, "N" * 300]),
                                "url": rng.choice(urls)})
            payload = {"version": 1, "channels": entries}
            if entries and rng.choice([True, False]):
                payload["version"] = rng.choice([1, 2, "1"])
            with tempfile.TemporaryDirectory(prefix="tihulu-parity-") as temp:
                path = Path(temp) / "channels.json"
                path.write_text(json.dumps(payload), encoding="utf-8")
                expected = FROZEN_LIVE.load_channels(path)
                found = candidate.channel_entries_allowed(payload)
            self.assertEqual(found, expected, payload)


@skip_unless_frozen
class FrozenCppQuoteTests(unittest.TestCase):
    """Every verbatim frozen C++ line the composition claims to mirror."""

    def test_the_quoted_lines_exist_in_the_frozen_blob(self):
        source = _frozen_source(FROZEN_BLOBS["patch_upstream"])
        if source is None:
            self.skipTest("frozen blob unreadable")
        text = source.decode("utf-8", "replace")
        for line in FROZEN_CPP_LINES:
            self.assertIn(line, text, line)

    def test_the_cpp_guard_order_is_the_frozen_source_order(self):
        source = _frozen_source(FROZEN_BLOBS["patch_upstream"])
        if source is None:
            self.skipTest("frozen blob unreadable")
        text = source.decode("utf-8", "replace")
        block = text[text.index("QStringList usableSources;"):]
        self.assertLess(block.index("if (entry.device == NULL) continue;"),
                        block.index("++connectedDvbFrontends;"))
        self.assertLess(block.index("++connectedDvbFrontends;"),
                        block.index("if (configured->name.isEmpty()) continue;"))
        self.assertLess(block.index("usableSources.append(configured->name);"),
                        block.index("if (configured->name == requestedSource)"))
        self.assertLess(block.index("const bool recording = manager->"),
                        block.index("if (hasConnectedMatchingSource && !recording &&"))
        self.assertLess(block.index("internal->tihuluDeviceRetryCount < 2) {"),
                        block.index("const int attempt = ++internal->"))
        self.assertLess(block.index("QTimer::singleShot(attempt * 400"),
                        block.index("internal->tihuluTuneEpoch != epoch ||"))
        retry = block[block.index("if (hasConnectedMatchingSource && !recording &&"):]
        self.assertLess(retry.index("const int attempt = ++internal->"),
                        retry.index("QTimer::singleShot(attempt * 400"))
        self.assertLess(retry.index("if (recording) {"),
                        retry.index("} else if (connectedDvbFrontends == 0) {"))
        self.assertLess(retry.index("} else if (connectedDvbFrontends == 0) {"),
                        retry.index("} else if (!hasConnectedMatchingSource) {"))
        self.assertLess(retry.index("} else if (!hasConnectedMatchingSource) {"),
                        retry.index("No tuner reset or channel settings were performed."))


# ---------------------------------------------------------------------------
# 3. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is invented, guessed or silently claimed."""

    def test_the_candidate_imports_the_standard_library_only(self):
        allowed = {"__future__", "re", "pathlib", "urllib"}
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0]
                                for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertTrue(imported <= allowed, imported - allowed)

    def test_the_candidate_never_depends_on_the_protected_snapshot(self):
        self.assertNotIn("source/installed-package",
                         candidate.__file__.replace("\\", "/"))
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("installed-package", alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertNotIn("installed-package", node.module or "")

    def test_no_device_subprocess_or_network_call_exists(self):
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        forbidden = {"open", "stat", "lstat", "is_file", "is_symlink",
                     "expanduser", "resolve", "glob", "mkdir", "write_text",
                     "read_text", "getenv", "environ", "urlopen",
                     "build_opener", "Request", "geteuid", "system",
                     "popen", "run"}
        called = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(
                    node.func, "id", None)
                if name:
                    called.add(name)
        self.assertFalse(called & forbidden, sorted(called & forbidden))

    def test_an_invalid_marker_is_never_guessed(self):
        for raw in (b"0 1 2", b"1 0 2", b"1 2", b"1 2 3 4", b""):
            self.assertIsNone(candidate.tune_marker_identity(raw), raw)

    def test_an_unknown_channel_never_falls_back(self):
        for channel_id in (None, "", "unknown"):
            with self.assertRaises(ValueError):
                candidate.selected_relay_channel(
                    [channel("news", "News", URL)], channel_id)

    def test_a_loopback_url_is_never_widened(self):
        for value in ("http://192.168.1.5:8443/stream/a",
                      "http://127.0.0.1:8443/stream/a?x=1"):
            with self.assertRaises(ValueError):
                candidate.local_tv_url_allowed(value)

    def test_a_configured_channel_is_never_presented_as_rf(self):
        for row in candidate.channel_entries_allowed(
                {"version": 1, "channels": [channel("news", "News", URL)]}):
            self.assertEqual(row["source_status"],
                             "operator_configured_not_rf_verified")

    def test_the_availability_reason_is_never_a_lock(self):
        ready = candidate.tv_relay_availability([URL], True, False)
        self.assertIn("not a DVB tuner lock", ready["reason"])

    def test_no_second_tuner_or_sweep_is_invented(self):
        # The frozen anchors tune nothing here: three detected multiplexes,
        # a bounded retry, a quoted source list and an observe-only marker.
        self.assertEqual(len(candidate.TESTED_FREQUENCIES_HZ), 3)
        self.assertEqual(candidate.MAX_REACQUIRE_ATTEMPTS, 2)
        self.assertIn("No second frontend open", candidate.SAME_TUNER_NOTE)
        self.assertIn("Passing CI does not prove", candidate.VERIFICATION_NOTE)


if __name__ == "__main__":
    unittest.main()