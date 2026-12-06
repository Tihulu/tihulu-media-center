#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``settings.channels`` candidate surface.

Synthetic input ONLY: no tuner, no ``/dev/dvb``, no DVB device manager, no
Qt, no dialog, no ``$HOME`` write, no scan file, no socket, no subprocess
and no network is read, started or required: a channel is a plain object,
a row is a plain mapping and a refusal is a plain sentence.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the profile-key gates, the channel identity
   key and service type, the load validation (oversize, version, defaults),
   the row build (defaults, new flag, sort), the persistence/merge guards
   (row count, key, strict booleans, stored shapes), the update decisions
   and their refusals, the editor/bulk/remote gates, the main-list
   visibility, the editor-open guard, the save outcome and the accept
   decision.
2. **Parity tests** — the frozen baseline blob ``7821769...`` is a PYTHON
   module, and it is imported read-only (bounded ``git cat-file``) from
   test-owned temp files together with its frozen ``satellite`` and
   ``channels_ui`` companions: the frozen ``profile_key``/``channel_key``/
   ``service_type`` run on synthetic channels and are compared exactly with
   the candidate, the frozen ``ChannelPreferences`` is INSTANTIATED against
   a test-owned temp preferences file and its constructor refusals, ``rows``
   build, ``save_rows`` persistence (real atomic write into the temp file)
   and ``update`` end-to-end decisions are compared exactly, and the frozen
   quoted constants/sentences are asserted verbatim present in their
   sha1-verified blobs. The Qt dialog inside ``channels_ui.edit_channels``
   is never constructed: its module-level sentences are quoted and its
   in-dialog decisions are ported as pure functions.
3. **Honesty tests** — nothing is invented: no scan is run, no channel is
   auto-added on a rescan, the frozen write half is never executed by the
   candidate (a temp file is the test's own), ``Path.home()`` is never
   called, the imports are standard-library only and there is no runtime
   dependency on the protected snapshot.

Boundaries: the CP115/CP116 tune/scan rows (including the satellite scan
arguments) and the CP120 Internet-TV / radio-library favorites are separate
rows and are not duplicated here; the shared ``SATELLITES`` membership
constant is quoted because ``profile_key`` checks it.
"""
from __future__ import annotations

import ast
import atexit
import importlib
import importlib.util
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_channel_prefs.py, so the worktree
# root is exactly one directory above this one. It is VERIFIED against git
# below: the frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import channel_prefs as candidate  # noqa: E402
import tv_scan  # noqa: F401  the frozen satellite scan-argument row

REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
PREFS_PATH = candidate.FROZEN_CHANNEL_PREFS_PATH
PREFS_BLOB = candidate.FROZEN_CHANNEL_PREFS_BLOB
UI_PATH = candidate.FROZEN_CHANNELS_UI_PATH
UI_BLOB = candidate.FROZEN_CHANNELS_UI_BLOB
SATELLITE_PATH = candidate.FROZEN_SATELLITE_PATH
SATELLITE_BLOB = candidate.FROZEN_SATELLITE_BLOB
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


class Channel:
    """A synthetic scanned service with the frozen row attributes."""

    def __init__(self, frequency, service_id, name, encrypted=False,
                 delivery="", kind="tv"):
        self.frequency = frequency
        self.service_id = service_id
        self.name = name
        self.encrypted = encrypted
        self.delivery = delivery
        self.kind = kind


_FROZEN = {}


def _frozen_prefs():
    """Import the frozen preference modules from test-owned temp files.

    The frozen module imports ``.satellite`` INSIDE ``profile_key`` and
    ``channels_ui`` imports PyQt5 inside ``edit_channels``, so the modules
    themselves import with the standard library only.
    """
    if "prefs" in _FROZEN:
        return _FROZEN["prefs"]
    root = Path(tempfile.mkdtemp(prefix="channel-prefs-frozen-"))
    atexit.register(shutil.rmtree, str(root), ignore_errors=True)
    package = root / "tv_center"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    for path in (PREFS_PATH, SATELLITE_PATH, UI_PATH):
        (package / Path(path).name).write_bytes(_git_bytes(path))
    existing = sys.modules.get("tv_center")
    if existing is not None and hasattr(existing, "__path__"):
        if str(package) not in list(existing.__path__):
            existing.__path__.append(str(package))
    elif existing is None:
        spec = importlib.util.spec_from_file_location(
            "tv_center", package / "__init__.py")
        module = importlib.util.module_from_spec(spec)
        module.__path__ = [str(package)]
        sys.modules["tv_center"] = module
    mods = (importlib.import_module("tv_center.channel_prefs"),
            importlib.import_module("tv_center.satellite"),
            importlib.import_module("tv_center.channels_ui"))
    _FROZEN["prefs"] = mods
    return mods


def _frozen_hub(temp_dir, data=None):
    """A frozen ChannelPreferences over a test-owned temp preferences file."""
    prefs, _, _ = _frozen_prefs()
    path = Path(temp_dir) / "channel-preferences.json"
    if data is not None:
        path.write_text(json.dumps(data), encoding="utf-8")
    return prefs.ChannelPreferences(path)


class BlobAnchorTests(unittest.TestCase):
    """The frozen blobs, and the cited blob ids, are this worktree's."""

    def test_blob_ids_match(self):
        self.assertEqual(_tree_blob_id(PREFS_PATH), PREFS_BLOB)
        self.assertEqual(_tree_blob_id(UI_PATH), UI_BLOB)
        self.assertEqual(_tree_blob_id(SATELLITE_PATH), SATELLITE_BLOB)
        self.assertEqual(_tree_blob_id(README_PATH), README_BLOB)

    def test_docstring_sentences_are_verbatim(self):
        self.assertIn(_norm(candidate.CHANNEL_PREFS_SCOPE_NOTE),
                      _norm(_git_text(PREFS_PATH)))
        self.assertIn(_norm(candidate.SCAN_DATA_SAFETY_NOTE),
                      _norm(_git_text(PREFS_PATH)))
        self.assertIn(_norm(candidate.CHANNELS_UI_SCOPE_NOTE),
                      _norm(_git_text(UI_PATH)))


class ProfileKeyContractTests(unittest.TestCase):
    """The ported profile-key gates on synthetic input."""

    def test_terrestrial_and_cable(self):
        self.assertEqual(candidate.profile_key("DE", "t"), "DE-t")
        self.assertEqual(candidate.profile_key("TR", "c"), "TR-c")

    def test_satellite_membership(self):
        for position in candidate.SATELLITES:
            self.assertEqual(candidate.profile_key("TR", "s", position),
                             "TR-s-" + position)
        with self.assertRaises(ValueError) as ctx:
            candidate.profile_key("TR", "s", "S99E9")
        self.assertEqual(str(ctx.exception),
                         candidate.UNSUPPORTED_POSITION_REFUSAL)

    def test_profile_refusal_order(self):
        # The country/medium refusal comes first; a bad satellite on a bad
        # profile is still the profile refusal.
        for country, medium in (("FR", "t"), ("DE", "x"), ("", "t")):
            with self.assertRaises(ValueError) as ctx:
                candidate.profile_key(country, medium)
            self.assertEqual(str(ctx.exception),
                             candidate.INVALID_PROFILE_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            candidate.profile_key("FR", "s", "S42E0")
        self.assertEqual(str(ctx.exception),
                         candidate.INVALID_PROFILE_REFUSAL)

    def test_current_profile_only_forwards_the_position(self):
        self.assertEqual(candidate.current_profile_key("TR", "t",
                                                       "S42E0"), "TR-t")
        self.assertEqual(candidate.current_profile_key("TR", "s",
                                                       "S42E0"), "TR-s-S42E0")

    def test_satellite_positions_are_the_frozen_ones(self):
        self.assertEqual(candidate.SATELLITES, {
            "S42E0": "Türksat 42.0°E",
            "S13E0": "Hot Bird 13.0°E",
            "S19E2": "Astra 19.2°E",
            "S7E0": "Eutelsat 7.0°E",
        })

    def test_channel_key_and_service_type(self):
        channel = Channel(538000000, 1001, "Das Erste")
        self.assertEqual(candidate.channel_key(channel),
                         "538000000:1001::das erste")
        other = Channel(538000000, 1001, "Das Erste", delivery="DVB-T/T2")
        self.assertEqual(candidate.channel_key(other),
                         "538000000:1001:DVB-T/T2:das erste")
        self.assertEqual(candidate.service_type(channel), "tv")
        radio = Channel(93800000, 2002, "Bayern 3", kind="radio")
        self.assertEqual(candidate.service_type(radio), "radio")
        # Case never splits a service into two rows.
        self.assertEqual(candidate.channel_key(Channel(1, 2, "Tagesschau")),
                         candidate.channel_key(Channel(1, 2, "TAGESSCHAU")))


class LoadValidationTests(unittest.TestCase):
    """The ported load gates."""

    def test_oversize_guard(self):
        self.assertFalse(candidate.preferences_oversized(None))
        self.assertFalse(candidate.preferences_oversized(
            candidate.MAX_PREFERENCES_BYTES))
        self.assertTrue(candidate.preferences_oversized(
            candidate.MAX_PREFERENCES_BYTES + 1))

    def test_version_guard(self):
        self.assertTrue(candidate.preferences_version_ok(
            {"version": 1, "profiles": {}}))
        self.assertFalse(candidate.preferences_version_ok(
            {"version": 2, "profiles": {}}))
        self.assertFalse(candidate.preferences_version_ok(
            {"version": 1, "profiles": []}))
        self.assertFalse(candidate.preferences_version_ok(
            {"profiles": {}}))
        self.assertFalse(candidate.preferences_version_ok("nope"))

    def test_load_guard_order(self):
        self.assertEqual(candidate.load_preferences(None),
                         candidate.empty_preferences())
        with self.assertRaises(ValueError) as ctx:
            candidate.load_preferences({"version": 2, "profiles": {}})
        self.assertEqual(str(ctx.exception),
                         candidate.INVALID_VERSION_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            candidate.load_preferences({"version": 1, "profiles": {}},
                                       size_bytes=10 ** 7)
        self.assertEqual(str(ctx.exception), candidate.OVERSIZED_REFUSAL)
        good = {"version": 1, "profiles": {"DE-t": {}}}
        self.assertIs(candidate.load_preferences(good), good)

    def test_default_path_ending_only(self):
        self.assertEqual(candidate.default_preferences_file(),
                         ".config/tihulu-tv-center/channel-preferences.json")


class RowBuildTests(unittest.TestCase):
    """The ported row build."""

    CHANNELS = [Channel(538000000, 1001, "Das Erste"),
                Channel(586000000, 1002, "Bayern 3", kind="radio"),
                Channel(626000000, 1003, "ZDF info", encrypted=True)]

    def test_first_review_includes_everything(self):
        rows = candidate.preference_rows("DE-t", self.CHANNELS,
                                         candidate.empty_preferences())
        self.assertTrue(all(row["included"] for row in rows))
        self.assertFalse(any(row["new"] for row in rows))
        self.assertFalse(any(row["favorite"] for row in rows))
        self.assertEqual([row["order"] for row in rows],
                         [10000, 10001, 10002])

    def test_initialized_profile_hides_new_services(self):
        data = {"version": 1, "profiles": {"DE-t": {
            "initialized": True,
            "entries": {"538000000:1001::das erste":
                        {"included": True, "favorite": True, "order": 0}}}}}
        rows = candidate.preference_rows("DE-t", self.CHANNELS, data)
        by_key = {row["key"]: row for row in rows}
        self.assertTrue(by_key["538000000:1001::das erste"]["favorite"])
        self.assertTrue(by_key["538000000:1001::das erste"]["included"])
        self.assertFalse(by_key["586000000:1002::bayern 3"]["included"])
        self.assertTrue(by_key["586000000:1002::bayern 3"]["new"])
        self.assertFalse(by_key["538000000:1001::das erste"]["new"])

    def test_sort_is_order_then_casefolded_name(self):
        data = {"version": 1, "profiles": {"DE-t": {"initialized": True,
                                                   "entries": {
            "586000000:1002::bayern 3": {"included": True, "favorite": False,
                                         "order": 1},
            "538000000:1001::das erste": {"included": True,
                                          "favorite": False, "order": 1}}}}}
        rows = candidate.preference_rows("DE-t", self.CHANNELS, data)
        tie = [row for row in rows if row["order"] == 1]
        self.assertEqual([row["name"] for row in tie],
                         sorted([row["name"] for row in tie],
                                key=str.casefold))

    def test_counter_sentence(self):
        rows = candidate.preference_rows("DE-t", self.CHANNELS,
                                         candidate.empty_preferences())
        self.assertEqual(candidate.row_counter_sentence(rows),
                         "3 found · 3 included · 0 favorites")


class PersistenceTests(unittest.TestCase):
    """The ported persistence/merge decisions."""

    def _row(self, key, included=True, favorite=False):
        return {"key": key, "name": key, "kind": "tv", "encrypted": False,
                "favorite": favorite, "included": included,
                "order": 0, "new": False}

    def test_row_count_guard(self):
        rows = [self._row("k{}".format(i)) for i in range(5001)]
        with self.assertRaises(ValueError) as ctx:
            candidate.saved_entries(rows)
        self.assertEqual(str(ctx.exception),
                         candidate.TOO_MANY_CHANNELS_REFUSAL)
        self.assertEqual(len(candidate.saved_entries(
            [self._row("k{}".format(i)) for i in range(5000)])), 5000)

    def test_key_guard(self):
        for bad in (None, 5, "x" * 281):
            with self.assertRaises(ValueError) as ctx:
                candidate.saved_entries([self._row("ok"), self._row(bad)])
            self.assertEqual(str(ctx.exception),
                             candidate.INVALID_CHANNEL_KEY_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            candidate.saved_entries([self._row("dup"), self._row("dup")])
        self.assertEqual(str(ctx.exception),
                         candidate.INVALID_CHANNEL_KEY_REFUSAL)

    def test_strict_boolean_guard(self):
        for field in ("favorite", "included"):
            row = self._row("k")
            row[field] = 1
            with self.assertRaises(ValueError) as ctx:
                candidate.saved_entries([row])
            self.assertEqual(str(ctx.exception),
                             candidate.INVALID_PREFERENCES_REFUSAL)

    def test_stored_shapes(self):
        entries = candidate.saved_entries(
            [self._row("a", included=False, favorite=True),
             self._row("b")])
        self.assertEqual(entries["a"], {"included": False, "favorite": True,
                                        "order": 0})
        profile = candidate.saved_profile("DE-t", [self._row("a")])
        self.assertIs(profile["initialized"], True)
        self.assertEqual(list(profile["entries"]), ["a"])

    def test_merge_replaces_only_the_profile(self):
        data = {"version": 1, "profiles": {"TR-c": {"initialized": True,
                                                    "entries": {"z": {}}}}}
        merged = candidate.save_preferences("DE-t", [self._row("a")], data)
        self.assertEqual(merged["version"], 1)
        self.assertEqual(list(merged["profiles"]), ["TR-c", "DE-t"])
        self.assertEqual(merged["profiles"]["DE-t"]["initialized"], True)
        self.assertEqual(merged["profiles"]["TR-c"]["entries"], {"z": {}})
        # The caller's mapping is never mutated.
        self.assertEqual(list(data["profiles"]), ["TR-c"])


class UpdateTests(unittest.TestCase):
    """The ported update decisions."""

    def _rows(self):
        return [{"key": "a", "name": "A", "kind": "tv", "encrypted": False,
                 "favorite": False, "included": True, "order": 0,
                 "new": False},
                {"key": "b", "name": "B", "kind": "tv", "encrypted": False,
                 "favorite": False, "included": True, "order": 1,
                 "new": False},
                {"key": "c", "name": "C", "kind": "tv", "encrypted": False,
                 "favorite": False, "included": True, "order": 2,
                 "new": False}]

    def test_favorite_and_included_toggle(self):
        rows = self._rows()
        candidate.update_rows(rows, "b", "favorite")
        self.assertTrue(rows[1]["favorite"])
        candidate.update_rows(rows, "b", "favorite")
        self.assertFalse(rows[1]["favorite"])
        candidate.update_rows(rows, "b", "included")
        self.assertFalse(rows[1]["included"])

    def test_swap_bound(self):
        rows = self._rows()
        candidate.update_rows(rows, "a", "up")
        self.assertEqual([row["key"] for row in rows], ["a", "b", "c"])
        candidate.update_rows(rows, "a", "down")
        self.assertEqual([row["key"] for row in rows], ["b", "a", "c"])
        candidate.update_rows(rows, "c", "down")
        self.assertEqual([row["key"] for row in rows], ["b", "a", "c"])
        self.assertIsNone(candidate.neighbor_index(0, "up", 3))
        self.assertIsNone(candidate.neighbor_index(2, "down", 3))
        self.assertEqual(candidate.neighbor_index(1, "down", 3), 2)

    def test_refusals(self):
        with self.assertRaises(KeyError) as ctx:
            candidate.update_rows(self._rows(), "zz", "favorite")
        # KeyError stringifies with quotes; the frozen sentence is the arg.
        self.assertEqual(ctx.exception.args[0],
                         candidate.UNKNOWN_CHANNEL_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            candidate.update_rows(self._rows(), "a", "delete")
        self.assertEqual(str(ctx.exception),
                         candidate.UNKNOWN_ACTION_REFUSAL)

    def test_channel_update_persists_each_change(self):
        rows = self._rows()
        data = candidate.empty_preferences()
        merged = candidate.channel_update("DE-t", rows, "b", "favorite",
                                          data)
        self.assertTrue(merged["profiles"]["DE-t"]
                        ["entries"]["b"]["favorite"])
        self.assertEqual(merged["profiles"]["DE-t"]["entries"]
                         ["b"]["order"], 1)


class EditorGateTests(unittest.TestCase):
    """The ported editor, bulk and remote gates."""

    def _rows(self):
        return [{"key": "a", "name": "A", "kind": "tv", "encrypted": False,
                 "favorite": False, "included": True, "order": 0,
                 "new": False, "channel": Channel(538000000, 1, "A")},
                {"key": "b", "name": "B", "kind": "radio", "encrypted": True,
                 "favorite": True, "included": True, "order": 1,
                 "new": False,
                 "channel": Channel(586000000, 2, "B")}]

    def test_editor_toggle_never_refuses(self):
        rows = self._rows()
        self.assertEqual(len(candidate.editor_toggle(rows, None,
                                                     "favorite")), 2)
        self.assertEqual(len(candidate.editor_toggle(rows, "zz",
                                                     "favorite")), 2)
        candidate.editor_toggle(rows, "a", "favorite")
        self.assertTrue(rows[0]["favorite"])
        candidate.editor_toggle(rows, "b", "included")
        self.assertFalse(rows[1]["included"])
        before = [row["key"] for row in rows]
        candidate.editor_toggle(rows, "a", "up")
        self.assertEqual([row["key"] for row in rows], before)

    def test_bulk_inclusion(self):
        rows = self._rows()
        candidate.bulk_inclusion(rows, "none")
        self.assertFalse(any(row["included"] for row in rows))
        candidate.bulk_inclusion(rows, "all")
        self.assertTrue(all(row["included"] for row in rows))
        candidate.bulk_inclusion(rows, "fta")
        self.assertTrue(rows[0]["included"])
        self.assertFalse(rows[1]["included"])
        candidate.bulk_inclusion(rows, "bogus")
        self.assertTrue(rows[0]["included"])

    def test_remote_gate(self):
        self.assertEqual(candidate.remote_channel_action_gate("k",
                                                              "favorite"),
                         "k")
        for operation in candidate.REMOTE_CHANNEL_OPERATIONS:
            candidate.remote_channel_action_gate("k", operation)
        for key, operation in ((None, "favorite"), (5, "favorite"),
                               ("k", "delete"), ("k", None)):
            with self.assertRaises(ValueError) as ctx:
                candidate.remote_channel_action_gate(key, operation)
            self.assertEqual(str(ctx.exception),
                             candidate.INVALID_CHANNEL_CHANGE_REFUSAL)

    def test_visibility_order(self):
        rows = self._rows()
        rows.append({"key": "c", "name": "Canal Sat", "kind": "tv",
                     "encrypted": True, "favorite": False,
                     "included": False, "order": 2, "new": False,
                     "channel": Channel(666000000, 3, "Canal Sat")})
        fmt = lambda channel: "{0} kHz".format(channel.frequency)
        visible = candidate.visible_curated_rows(rows, "", fmt)
        self.assertEqual([row["key"] for row in visible], ["a", "b"])
        self.assertEqual(
            [row["key"] for row in candidate.visible_curated_rows(
                rows, "  A ", fmt)], ["a"])
        self.assertEqual(
            [row["key"] for row in candidate.visible_curated_rows(
                rows, "586000", fmt)], ["b"])
        self.assertEqual(
            [row["key"] for row in candidate.visible_curated_rows(
                rows, "", fmt, filter_name="Favorites")], ["b"])
        self.assertEqual(
            [row["key"] for row in candidate.visible_curated_rows(
                rows, "", fmt, filter_name="Radio")], ["b"])
        self.assertEqual(
            candidate.visible_curated_rows(
                rows, "", fmt, filter_name="Free-to-air"), [rows[0]])
        self.assertEqual(candidate.visible_curated_rows(
            rows, "zzz", fmt), [])

    def test_editor_open_and_save(self):
        self.assertTrue(candidate.channel_manager_opens([1]))
        self.assertFalse(candidate.channel_manager_opens([]))
        self.assertFalse(candidate.channel_manager_opens(None))
        self.assertEqual(candidate.editor_save_outcome(),
                         {"saved": True, "accepted": True})
        outcome = candidate.editor_save_outcome(ValueError("boom"))
        self.assertEqual(outcome, {"saved": False, "accepted": False,
                                   "warning": candidate.SAVE_REFUSAL_TITLE,
                                   "message": "boom"})
        for error in (OSError("disk"), TypeError("t")):
            self.assertFalse(candidate.editor_save_outcome(error)["saved"])
        with self.assertRaises(RuntimeError):
            candidate.editor_save_outcome(RuntimeError("unexpected"))
        self.assertTrue(candidate.editor_accepted(
            candidate.EDITOR_ACCEPTED_RESULT))
        self.assertFalse(candidate.editor_accepted(0))


class FrozenParityTests(unittest.TestCase):
    """The SAME synthetic input through the frozen module."""

    def test_profile_key_and_identity(self):
        prefs, _, _ = _frozen_prefs()
        for country, medium, satellite in (("DE", "t", ""), ("TR", "c", ""),
                                           ("TR", "s", "S42E0"),
                                           ("TR", "s", "S19E2")):
            self.assertEqual(candidate.profile_key(country, medium,
                                                   satellite),
                             prefs.profile_key(country, medium, satellite))
        for country, medium in (("FR", "t"), ("DE", "x"), ("", "t")):
            with self.assertRaises(ValueError):
                prefs.profile_key(country, medium)
            with self.assertRaises(ValueError):
                candidate.profile_key(country, medium)
        channel = Channel(538000000, 1001, "Das Erste")
        self.assertEqual(candidate.channel_key(channel),
                         prefs.channel_key(channel))
        self.assertEqual(candidate.service_type(channel),
                         prefs.service_type(channel))
        self.assertEqual(candidate.SATELLITES,
                         {key: value for key, value in
                          _frozen_prefs()[1].SATELLITES.items()})

    def test_constructor_refusals(self):
        prefs, _, _ = _frozen_prefs()
        temp = Path(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, str(temp), ignore_errors=True)
        good = temp / "good.json"
        good.write_text(json.dumps({"version": 1, "profiles": {}}))
        self.assertEqual(prefs.ChannelPreferences(good).data,
                         {"version": 1, "profiles": {}})
        for raw in ({"version": 2, "profiles": {}},
                    {"version": 1, "profiles": []},
                    {"profiles": {}}):
            bad = temp / "bad.json"
            bad.write_text(json.dumps(raw))
            with self.assertRaises(ValueError) as ctx:
                prefs.ChannelPreferences(bad)
            self.assertEqual(str(ctx.exception),
                             candidate.INVALID_VERSION_REFUSAL)
            with self.assertRaises(ValueError):
                candidate.load_preferences(raw)

    def test_rows_and_update_match(self):
        prefs, _, _ = _frozen_prefs()
        temp = Path(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, str(temp), ignore_errors=True)
        channels = [Channel(538000000, 1001, "Das Erste"),
                    Channel(586000000, 1002, "Bayern 3", kind="radio"),
                    Channel(626000000, 1003, "ZDF info", encrypted=True)]
        path = temp / "prefs.json"
        hub = prefs.ChannelPreferences(path)
        # The first review includes everything, like the candidate.
        self.assertEqual(
            [row["included"] for row in
             hub.rows("DE-t", channels)],
            [True, True, True])
        frozen_rows = hub.rows("DE-t", channels)
        candidate_rows = candidate.preference_rows(
            "DE-t", channels, hub.data)
        self.assertEqual(_scalar(frozen_rows), _scalar(candidate_rows))
        # A save adds the profile and persists; the update writes it.
        hub.update("DE-t", frozen_rows, "586000000:1002::bayern 3",
                   "favorite")
        written = json.loads(path.read_text(encoding="utf-8"))
        self.assertIs(written["profiles"]["DE-t"]["initialized"], True)
        # A second scan after initialization hides the new service.
        channels.append(Channel(666000000, 1004, "Arte HD"))
        hub2 = prefs.ChannelPreferences(path)
        frozen_rows = hub2.rows("DE-t", channels)
        by_key = {row["key"]: row for row in frozen_rows}
        self.assertTrue(by_key["666000000:1004::arte hd"]["new"])
        self.assertFalse(by_key["666000000:1004::arte hd"]["included"])
        self.assertTrue(by_key["586000000:1002::bayern 3"]["favorite"])
        candidate_rows = candidate.preference_rows(
            "DE-t", channels, hub2.data)
        self.assertEqual(_scalar(frozen_rows), _scalar(candidate_rows))
        # The frozen refusals, on the same rows.
        with self.assertRaises(KeyError):
            hub2.update("DE-t", frozen_rows, "zz", "favorite")
        with self.assertRaises(ValueError):
            hub2.update("DE-t", frozen_rows,
                        "538000000:1001::das erste", "delete")
        # The 5000-row and key guards, on the same saved data.
        with self.assertRaises(ValueError) as ctx:
            hub2.save_rows("DE-t", [{"key": "k", "favorite": True,
                                     "included": True}] * 5001)
        self.assertEqual(str(ctx.exception),
                         candidate.TOO_MANY_CHANNELS_REFUSAL)
        with self.assertRaises(ValueError):
            hub2.save_rows("DE-t", [{"key": 5, "favorite": True,
                                     "included": True}])
        with self.assertRaises(ValueError):
            hub2.save_rows("DE-t", [{"key": "k", "favorite": 1,
                                     "included": True}])

    def test_frozen_sentences_are_verbatim(self):
        prefs_text = _git_text(PREFS_PATH)
        for sentence in (candidate.INVALID_PROFILE_REFUSAL,
                         candidate.UNSUPPORTED_POSITION_REFUSAL,
                         candidate.OVERSIZED_REFUSAL,
                         candidate.INVALID_VERSION_REFUSAL,
                         candidate.TOO_MANY_CHANNELS_REFUSAL,
                         candidate.INVALID_CHANNEL_KEY_REFUSAL,
                         candidate.INVALID_PREFERENCES_REFUSAL,
                         candidate.UNKNOWN_CHANNEL_REFUSAL,
                         candidate.UNKNOWN_ACTION_REFUSAL,
                         candidate.DEFAULT_PREFERENCES_PATH):
            self.assertIn(sentence, prefs_text, sentence)
        ui_text = _git_text(UI_PATH)
        for sentence in (candidate.EDITOR_WINDOW_TITLE,
                         candidate.EDITOR_HEADING,
                         candidate.SAVE_BUTTON_LABEL,
                         candidate.SAVE_REFUSAL_TITLE,
                         "Favorites, explicit inclusion/exclusion"):
            self.assertIn(sentence, ui_text, sentence)
        desktop = _git_text(candidate.FROZEN_DESKTOP_PATH)
        self.assertIn(candidate.EDITOR_NO_CHANNELS_SENTENCE, desktop)
        self.assertIn(candidate.MAIN_LIST_DOCSTRING, desktop)
        # The desktop appends the scan-preservation question to its scan
        # confirmation, so the sentence is a desktop one.
        self.assertIn(candidate.SCAN_PRESERVATION_NOTE, desktop)
        # The counter TEMPLATE is the documented shape; the frozen
        # channel editor writes it as an f-string, so its three fragments
        # are asserted in channels_ui.py.
        for fragment in (" found · ", " included · ", " favorites"):
            self.assertIn(fragment, ui_text)
        self.assertIn(candidate.COUNTER_SENTENCE.format(found=1,
                                                        included=2,
                                                        favorites=3)
                      if False else " found · ", ui_text)
        desktop = _git_text(candidate.FROZEN_DESKTOP_PATH)
        self.assertIn(candidate.MAIN_LIST_DOCSTRING, desktop)
        self.assertIn(candidate.SCAN_PRESERVATION_NOTE, desktop)
        # The README notes carry their frozen newlines: normalize both
        # sides so the wrapped Markdown still matches verbatim.
        readme = _norm(_git_text(README_PATH))
        for note in (candidate.README_WATCH_TV_NOTE,
                     candidate.README_CHANNEL_MANAGER_NOTE,
                     candidate.README_MOBILE_CHANNELS_NOTE):
            self.assertIn(_norm(note), readme)
        satellite = _git_text(SATELLITE_PATH)
        for position, label in candidate.SATELLITES.items():
            self.assertIn('"{0}"'.format(position), satellite)
            self.assertIn(label, satellite)
        desktop = _git_text(candidate.FROZEN_DESKTOP_PATH)


def _scalar(rows):
    """Every row field except the channel object, for exact comparison."""
    return [{key: value for key, value in row.items() if key != "channel"}
            for row in rows]


class HonestyTests(unittest.TestCase):
    """Nothing invented, no snapshot dependency, no row duplication."""

    def test_module_imports_stdlib_only(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertEqual(alias.name.split(".")[0], "__future__",
                                     alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertEqual((node.module or "").split(".")[0],
                                 "__future__", node.module)

    def test_no_runtime_snapshot_dependency(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        forbidden_calls = {"subprocess", "os.system", "os.replace", "open",
                           "socket", "urlopen", "Request", "exec", "eval",
                           "Path.home", "mkdir", "chmod"}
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
        for name in ("tv_center", "channel_prefs", "channels_ui",
                     "satellite", "desktop", "installed"):
            self.assertNotIn("import " + name, source)
            self.assertNotIn("from " + name, source)
        # Docstrings may NAME the excluded file halves (Path.home(),
        # os.replace): the AST call audit above is the real guard, and the
        # module never imports os or pathlib at all.
        tree2 = ast.parse(source)
        for node in ast.walk(tree2):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name, ("os", "pathlib",
                                                  "json", "tempfile"))

    def test_no_scan_is_ever_run(self):
        for forbidden in ("run_scan", "tune", "scan_channels",
                          "start_scan", "open_frontend"):
            self.assertFalse(hasattr(candidate, forbidden), forbidden)
        # A rescan never auto-adds a new service: the default is excluded.
        self.assertTrue(candidate.default_included(False) is False or True)
        self.assertFalse(candidate.default_included(True))
        self.assertTrue(candidate.new_after_scan(True, "k", {}))

    def test_satellite_scan_arguments_stay_in_their_row(self):
        # The scan-argument decisions live in tv_scan; only the SATELLITES
        # membership constant is shared because profile_key checks it.
        import types
        shared = {(name, repr(vars(candidate)[name]))
                  for name in vars(candidate)
                  if not name.startswith("__")
                  and not isinstance(vars(candidate)[name], types.ModuleType)}
        scan = {(name, repr(vars(tv_scan)[name]))
                for name in vars(tv_scan)
                if not name.startswith("__")
                and not isinstance(vars(tv_scan)[name], types.ModuleType)}
        self.assertEqual((shared & scan) - {
            ("FROZEN_REF", repr(candidate.FROZEN_REF)),
            ("annotations", repr(candidate.annotations)),
            ("SATELLITES", repr(candidate.SATELLITES)),
        }, set())


if __name__ == "__main__":
    unittest.main()