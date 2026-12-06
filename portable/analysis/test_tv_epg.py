#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``tv.epg`` candidate surface.

Synthetic input ONLY: no tuner, no ``/dev/dvb``, no DVB device manager, no
welle-cli, no survey object, no socket, no subprocess, no HOME, no network
and no owner data is read, started or required. An EPG source is a plain
string, an inventory is a plain mapping, an availability answer is a plain
mapping and a refusal is a plain sentence.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the four EPG genre tables and their frozen
   qualifier/declaration rules, the rewrite guard order (declaration, then
   terminator) and its two refusal sentences, the call-site rewrite, the
   quoted dvbtab.h C++ patch, the DAB+ EPG capability row (a ``planned``
   dependency whose ``live_verified`` is hard-coded ``False``), the scan
   readiness row (energy-only, never decodable) and the verbatim capability
   sentences.
2. **Parity tests** — the SAME synthetic EPG source is driven through the
   FROZEN baseline blob ``7821769eb7aed576dd426ec18ffce3696d93a00d`` (read
   read-only through a bounded ``git cat-file``): the frozen EPG
   genre-table patch block is EXTRACTED verbatim from
   ``kaffeine_next/patch_upstream.py`` between its own ``epg =
   "src/dvb/dvbepg.cpp"`` and ``files[epg] = source_epg`` line anchors and
   executed from that extracted text against a prepared ``files`` mapping,
   and the rewritten source — and every raised refusal message — is
   compared BYTE-FOR-BYTE with the candidate. ``textcenter/
   capabilities.py`` and ``textcenter/scan_catalog.py`` are imported from
   their own blobs (test-owned temp files) and the frozen
   ``dab_epg``-branch answers are compared exactly. Every frozen C++/Qt
   line and every prose sentence is asserted verbatim present in its
   sha1-verified blob; the limitation that C++ cannot be executed is stated
   here instead of being papered over.
3. **Honesty tests** — nothing is invented: the module records the negative
   finding (the frozen tree carries NO real EPG implementation) instead of
   pretending one exists, no EIT/event/schedule decoder is defined, an
   installed decoder is never reported as a proven EPG, an energy survey
   is never reported as decoding, the imports are standard-library only and
   there is no runtime dependency on the protected snapshot.

Boundaries: the CP116 ``fix_sql_free_key`` anchor, the CP115/CP116
tune/scan surfaces and the CP117 teletext surface are NOT duplicated here;
the one shared sentence (``KAFFEINE_OWNS_EPG_NOTE``) is the same frozen
patch_upstream quote that CP117 also transcribes, and that overlap is
recorded by a test instead of being hidden.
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
import textwrap
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_tv_epg.py, so the worktree root is
# exactly one directory above this one. It is VERIFIED against git below:
# the frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import tv_epg as candidate  # noqa: E402

REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
PATCH_PATH = "source/installed-package/kaffeine_next/patch_upstream.py"
PATCH_BLOB = "e5de236e7c8fde637ea8d3264c6abd52a3d1d351"
KAFFEINE_README = "source/installed-package/kaffeine_next/README.md"
KAFFEINE_README_BLOB = "33f9224d48e3a01d2f9acec864f02eda4eee6031"
TVCENTER_README = "source/installed-package/tv_center/README.md"
TVCENTER_README_BLOB = "7842729b336caee90d9cc43fd81de34e63c47b67"
CAPABILITIES_PATH = "source/installed-package/textcenter/capabilities.py"
SCAN_CATALOG_PATH = "source/installed-package/textcenter/scan_catalog.py"
FM_SURVEY_PATH = "source/installed-package/textcenter/fm_survey.py"
# fm_survey pulls its frozen siblings in at module level, so the whole
# frozen dependency chain is materialised or not at all.
TEXTCENTER_FILES = {
    "capabilities": CAPABILITIES_PATH,
    "scan_catalog": SCAN_CATALOG_PATH,
    "fm_survey": FM_SURVEY_PATH,
    "conflicts": "source/installed-package/textcenter/conflicts.py",
    "receivers": "source/installed-package/textcenter/receivers.py",
    "core": "source/installed-package/textcenter/core.py",
}
REGISTRY = "docs/portable-next/feature-preservation.json"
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


def _frozen_textcenter():
    """Import the frozen catalogue modules from test-owned temp files."""
    if "textcenter" in _FROZEN:
        return _FROZEN["textcenter"]
    root = Path(tempfile.mkdtemp(prefix="tv-epg-frozen-"))
    atexit.register(shutil.rmtree, str(root), ignore_errors=True)
    package = root / "textcenter"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    for name, path in TEXTCENTER_FILES.items():
        (package / "{}.py".format(name)).write_bytes(_git_bytes(path))
    existing = sys.modules.get("textcenter")
    if existing is not None and hasattr(existing, "__path__"):
        if str(package) not in list(existing.__path__):
            existing.__path__.append(str(package))
    elif existing is None:
        spec = importlib.util.spec_from_file_location(
            "textcenter", package / "__init__.py")
        module = importlib.util.module_from_spec(spec)
        module.__path__ = [str(package)]
        sys.modules["textcenter"] = module
    mods = (importlib.import_module("textcenter.capabilities"),
            importlib.import_module("textcenter.scan_catalog"),
            importlib.import_module("textcenter.fm_survey"))
    _FROZEN["textcenter"] = mods
    return mods


def _frozen_epg_block():
    """The frozen EPG patch block, extracted verbatim from its own anchors."""
    text = _git_text(PATCH_PATH)
    lines = text.splitlines(True)
    start = end = None
    for index, line in enumerate(lines):
        if line.strip() == 'epg = "src/dvb/dvbepg.cpp"':
            start = index
        if line.strip() == "files[epg] = source_epg":
            end = index
            break
    if start is None or end is None or end <= start:
        raise AssertionError("frozen EPG patch block anchors not found")
    block = "".join(lines[start:end + 1])
    # Sanity: the block must still read as the frozen patch.
    if "Missing EPG genre table: " not in block:
        raise AssertionError("extracted block is not the frozen EPG patch")
    return block


def _frozen_rewrite(source):
    """Run the FROZEN extracted block against one synthetic EPG source."""
    namespace = {"files": {"src/dvb/dvbepg.cpp": source}}
    exec(compile(textwrap.dedent(_frozen_epg_block()),
                 "<frozen-epg-block>", "exec"), namespace)
    return namespace["files"]["src/dvb/dvbepg.cpp"]


def _frozen_refusal(source):
    """The frozen block's refusal sentence, or None when it rewrote."""
    try:
        _frozen_rewrite(source)
    except ValueError as error:
        return str(error)
    return None


def _table(name, dimensions, body):
    """One frozen-style table declaration with a body."""
    qualifier = "" if name == "braNibble2Str" else "const "
    return ("static " + qualifier + "QByteArray " + name + dimensions +
            " = {" + body + "};")


def _synthetic_dvbepg(bodies, extra=""):
    """A synthetic dvbepg.cpp-like source holding the given tables.

    A name absent from ``bodies`` is genuinely absent from the source: no
    empty-body declaration is emitted, so the frozen "Missing EPG genre
    table" refusal really triggers.
    """
    return extra + "\n".join(
        _table(name, dimensions, bodies[name])
        for name, dimensions in candidate.EPG_GENRE_TABLES
        if name in bodies) + "\n"


class BlobAnchorTests(unittest.TestCase):
    """The frozen blobs, and the cited blob ids, must be this worktree's."""

    def test_patch_blob_matches_the_cited_id(self):
        self.assertEqual(_tree_blob_id(PATCH_PATH), PATCH_BLOB)

    def test_readme_blobs_match_the_cited_ids(self):
        self.assertEqual(_tree_blob_id(KAFFEINE_README), KAFFEINE_README_BLOB)
        self.assertEqual(_tree_blob_id(TVCENTER_README),
                         TVCENTER_README_BLOB)

    def test_upstream_epg_source_is_absent_from_the_tree(self):
        # The row's negative finding, verified: the upstream EPG source is
        # referenced by the patch but is NOT a blob in the frozen tree.
        probe = subprocess.run(
            ["git", "-C", str(WORKTREE), "cat-file", "-e",
             "{}:{}".format(REF, candidate.ABSENT_EPG_SOURCE)],
            capture_output=True, timeout=60)
        self.assertNotEqual(probe.returncode, 0)
        probe_tab = subprocess.run(
            ["git", "-C", str(WORKTREE), "cat-file", "-e",
             "{}:{}".format(REF, candidate.ABSENT_EPG_TAB_HEADER)],
            capture_output=True, timeout=60)
        self.assertNotEqual(probe_tab.returncode, 0)
        self.assertIn(candidate.ABSENT_EPG_SOURCE,
                      _git_text(PATCH_PATH))
        self.assertIn(candidate.ABSENT_EPG_TAB_HEADER,
                      _git_text(PATCH_PATH))

    def test_negative_finding_is_stated_in_the_module(self):
        doc = _norm(candidate.__doc__ or "")
        self.assertIn("contains NO real EPG implementation", doc)
        self.assertIn("No EIT table/section parser", doc)
        self.assertTrue(candidate.SEARCHED_FROZEN_PATHS)
        self.assertIn("source/installed-package/kaffeine_next/",
                      candidate.SEARCHED_FROZEN_PATHS)


class GenreTableContractTests(unittest.TestCase):
    """The frozen genre tables, qualifiers and declaration strings."""

    def test_table_tuple_is_the_frozen_one(self):
        self.assertEqual(candidate.EPG_GENRE_TABLES, (
            ("contentStr", "[16][16]"),
            ("nibble1Str", "[16]"),
            ("braNibble1Str", "[16]"),
            ("braNibble2Str", "[16][16]"),
        ))

    def test_qualifier_rule(self):
        self.assertEqual(candidate.epg_table_qualifier("contentStr"),
                         "const ")
        self.assertEqual(candidate.epg_table_qualifier("nibble1Str"),
                         "const ")
        self.assertEqual(candidate.epg_table_qualifier("braNibble1Str"),
                         "const ")
        self.assertEqual(candidate.epg_table_qualifier("braNibble2Str"), "")

    def test_unknown_table_is_refused_by_name(self):
        for call in (candidate.epg_table_qualifier,
                     lambda name: candidate.epg_genre_call_rewrite(
                         name, "")):
            with self.assertRaises(ValueError) as ctx:
                call("nibble2Str")
            self.assertEqual(str(ctx.exception),
                             candidate.MISSING_TABLE_REFUSAL + "nibble2Str")

    def test_declaration_strings_are_the_frozen_search_text(self):
        expected = {
            "contentStr": "static const QByteArray contentStr[16][16] = {",
            "nibble1Str": "static const QByteArray nibble1Str[16] = {",
            "braNibble1Str": "static const QByteArray braNibble1Str[16] = {",
            "braNibble2Str": "static QByteArray braNibble2Str[16][16] = {",
        }
        patch = _git_text(PATCH_PATH)
        # The frozen DECISION is the concatenation itself; the final search
        # text is built by it, and the rewrite parity below compares the
        # built text byte-for-byte with the frozen patch's own answer.
        self.assertIn('"static " + qualifier + "QByteArray " + name + '
                      'dimensions + " = {"', patch)
        for name, text in expected.items():
            self.assertEqual(candidate.epg_table_declaration(name), text)

    def test_frozen_constants(self):
        self.assertEqual(candidate.MISSING_TABLE_REFUSAL,
                         "Missing EPG genre table: ")
        self.assertEqual(candidate.UNTERMINATED_TABLE_REFUSAL,
                         "Unterminated EPG genre table: ")
        self.assertEqual(candidate.EPG_TABLE_TERMINATOR, "};")
        self.assertEqual(candidate.VALUE_OPENING, "= {")
        self.assertEqual(candidate.EPG_INDEX_CALL, "[nibble1]")
        self.assertEqual(candidate.EPG_LAZY_INDEX_CALL, "()[nibble1]")
        self.assertEqual(candidate.UPSTREAM_TAG, "v2.0.19")
        self.assertEqual(candidate.UPSTREAM_REVISION,
                         "e7ea15b86dafed3b20b151cbcb080578ab8e2d5c")
        patch = _git_text(PATCH_PATH)
        self.assertIn('TAG = "v2.0.19"', patch)
        self.assertIn(candidate.UPSTREAM_REVISION, patch)

    def test_cpp_patch_quotes_are_verbatim(self):
        patch = _git_text(PATCH_PATH)
        self.assertIn(candidate.DVB_EPG_DIALOG_FORWARD_DECLARATION, patch)
        self.assertIn("class DvbScanDialog;", patch)
        self.assertIn(candidate.DVB_EPG_DIALOG_MEMBER, patch)
        # The patched strings appear as the frozen PYTHON ESCAPES: the
        # constants carry that source text, not the decoded C++.
        self.assertIn("\\nclass DvbScanDialog;", patch)
        self.assertIn("\\tQPointer<DvbScanDialog> scanDialog;", patch)
        self.assertIn(candidate.ABSENT_EPG_TAB_HEADER, patch)


class GenreRewriteContractTests(unittest.TestCase):
    """The lazy-static rewrite and its guard order on synthetic sources."""

    def test_missing_declaration_is_refused_by_name(self):
        # One table at a time: the refusal always names the FIRST table of
        # the frozen loop whose declaration is absent.
        for name, dimensions in candidate.EPG_GENRE_TABLES:
            bodies = {other: '"x"' for other, _ in candidate.EPG_GENRE_TABLES
                      if other != name}
            source = _synthetic_dvbepg(bodies)
            with self.assertRaises(ValueError) as ctx:
                candidate.epg_genre_table_rewrite(source)
            self.assertEqual(str(ctx.exception),
                             candidate.MISSING_TABLE_REFUSAL + name)
            # Parity: the frozen block refuses with the same sentence.
            self.assertEqual(_frozen_refusal(source),
                             candidate.MISSING_TABLE_REFUSAL + name)

    def test_unterminated_table_is_refused_by_name(self):
        # The frozen terminator search stops at the first ``};`` after the
        # declaration, so only a table with NO terminator anywhere after it
        # is refused — the last table of the frozen loop.
        bodies = {name: '"x"' for name, _ in candidate.EPG_GENRE_TABLES}
        source = _synthetic_dvbepg(bodies)
        broken = source[:source.rfind("};")]
        with self.assertRaises(ValueError) as ctx:
            candidate.epg_genre_table_rewrite(broken)
        self.assertEqual(str(ctx.exception),
                         candidate.UNTERMINATED_TABLE_REFUSAL +
                         "braNibble2Str")
        self.assertEqual(_frozen_refusal(broken),
                         candidate.UNTERMINATED_TABLE_REFUSAL +
                         "braNibble2Str")

    def test_refusal_leaves_the_source_untouched(self):
        bodies = {other: '"x"' for other, _ in candidate.EPG_GENRE_TABLES
                  if other != "nibble1Str"}
        source = _synthetic_dvbepg(bodies)
        try:
            candidate.epg_genre_table_rewrite(source)
        except ValueError:
            pass
        else:
            self.fail("the missing nibble1Str must be refused")
        self.assertEqual(source, _synthetic_dvbepg(bodies))

    def test_full_rewrite_defers_every_table(self):
        bodies = {"contentStr": '"A", "B"', "nibble1Str": '"C"',
                  "braNibble1Str": '"D"', "braNibble2Str": '"E", "F"'}
        calls = "\n".join("void use{n}() {{ t = {name}[nibble1]; }}".format(
            n=index, name=name)
            for index, (name, _) in enumerate(candidate.EPG_GENRE_TABLES))
        source = calls + "\n" + _synthetic_dvbepg(bodies) + "\n"
        out = candidate.epg_genre_table_rewrite(source)
        for name, _ in candidate.EPG_GENRE_TABLES:
            self.assertIn(name + "()[nibble1]", out)
            self.assertNotIn(name + "[nibble1]", out.replace(
                name + "()[nibble1]", name + "X"))
        self.assertIn("static const QByteArray (&contentStr())[16][16]", out)
        self.assertIn("static QByteArray (&braNibble2Str())[16][16]", out)
        self.assertIn("\treturn values;\n}", out)
        # The value bodies survive the rewrite verbatim.
        self.assertIn('"A", "B"', out)
        self.assertIn('"E", "F"', out)
        # The original global declarations are gone.
        self.assertNotIn("static const QByteArray contentStr[16][16] = {", out)

    def test_call_site_rewrite_alone(self):
        out = candidate.epg_genre_call_rewrite(
            "nibble1Str", "a = nibble1Str[nibble1]; b = nibble1Str;\n")
        self.assertEqual(out, "a = nibble1Str()[nibble1]; b = nibble1Str;\n")
        # A differently named table is never rewritten.
        self.assertEqual(
            candidate.epg_genre_call_rewrite("nibble1Str",
                                             "c = nibble1StrExtra[nibble1];"),
            "c = nibble1StrExtra[nibble1];")


class GenreRewriteParityTests(unittest.TestCase):
    """The SAME synthetic source, the frozen block and the candidate."""

    def test_fixed_case_is_byte_identical(self):
        bodies = {"contentStr": '"one", "two", "three"',
                  "nibble1Str": '"a"', "braNibble1Str": '"b"',
                  "braNibble2Str": '"c", "d"'}
        source = ("void use() { t = contentStr[nibble1]; }\n"
                  + _synthetic_dvbepg(bodies)
                  + "void use2() { u = braNibble2Str[nibble1]; }\n")
        self.assertEqual(candidate.epg_genre_table_rewrite(source),
                         _frozen_rewrite(source))

    def test_randomized_parity(self):
        rng = random.Random(31)
        words = ["alpha", "beta", "gamma", "delta", "x", "yy", "zzz"]
        for _ in range(40):
            bodies = {}
            for name, _ in candidate.EPG_GENRE_TABLES:
                bodies[name] = ", ".join(
                    '"{}"'.format(rng.choice(words))
                    for _ in range(rng.randint(1, 4)))
            order = list(candidate.EPG_GENRE_TABLES)
            rng.shuffle(order)
            source = "void f() { c = contentStr[nibble1]; }\n"
            source += "\n".join(
                _table(name, dimensions, bodies[name])
                for name, dimensions in order)
            self.assertEqual(candidate.epg_genre_table_rewrite(source),
                             _frozen_rewrite(source))

    def test_refusal_messages_are_identical(self):
        expected = _frozen_refusal("int main() { return 0; }\n")
        self.assertEqual(expected, "Missing EPG genre table: contentStr")
        with self.assertRaises(ValueError) as ctx:
            candidate.epg_genre_table_rewrite("int main() { return 0; }\n")
        self.assertEqual(str(ctx.exception), expected)
        bodies = {name: '"x"' for name, _ in candidate.EPG_GENRE_TABLES}
        unterminated = _synthetic_dvbepg(bodies)
        unterminated = unterminated[:unterminated.rfind("};")]
        frozen_unterminated = _frozen_refusal(unterminated)
        with self.assertRaises(ValueError) as ctx:
            candidate.epg_genre_table_rewrite(unterminated)
        self.assertEqual(str(ctx.exception), frozen_unterminated)
        self.assertEqual(frozen_unterminated,
                         "Unterminated EPG genre table: braNibble2Str")


class CppQuoteOrderTests(unittest.TestCase):
    """The quoted C++ patch keeps its frozen order and markers."""

    def test_dialog_members_follow_the_frozen_order(self):
        self.assertEqual(candidate.DVB_EPG_DIALOG_PATCHED_FORWARD,
                         candidate.DVB_EPG_DIALOG_FORWARD_DECLARATION +
                         "\\nclass DvbScanDialog;")
        self.assertEqual(candidate.DVB_EPG_DIALOG_PATCHED_MEMBER,
                         candidate.DVB_EPG_DIALOG_MEMBER +
                         "\\n\\tQPointer<DvbScanDialog> scanDialog;")
        patch = _git_text(PATCH_PATH)
        epg_at = patch.index("class DvbEpgDialog;")
        scan_at = patch.index("class DvbScanDialog;")
        self.assertLess(epg_at, scan_at)


class CapabilityRowTests(unittest.TestCase):
    """The frozen DAB+ EPG capability row and its hard-coded honesty."""

    def test_row_tuple_is_the_frozen_one(self):
        self.assertEqual(candidate.DAB_EPG_CAPABILITY, (
            "dab_epg", "Broadcast radio", "DAB+ EPG / SPI", "planned",
            "DAB decoder supporting programme/service information",
            "Schedule and programme guide"))

    def test_row_shape_and_hard_coded_false(self):
        row = candidate.epg_capability_row()
        self.assertEqual(row["id"], "dab_epg")
        self.assertEqual(row["state"], "planned")
        self.assertIs(row["live_verified"], False)
        self.assertIn("welle_cli_installed", row["dependency_status"])
        self.assertIs(row["dependency_status"]
                      ["live_dab_metadata_connected"], False)

    def test_installed_decoder_is_never_a_proven_epg(self):
        full = {"decoders": {"welle-cli": True, "rtl_sdr": True}}
        row = candidate.epg_capability_row(full)
        self.assertIs(row["dependency_status"]["welle_cli_installed"], True)
        self.assertIs(row["live_verified"], False)
        self.assertIs(row["dependency_status"]
                      ["live_dab_metadata_connected"], False)
        empty = candidate.epg_capability_row({"decoders": {}})
        self.assertIs(empty["dependency_status"]["welle_cli_installed"], False)

    def test_frozen_parity_of_the_row(self):
        capabilities, _, _ = _frozen_textcenter()
        inventory = {"decoders": {"welle-cli": True}}
        frozen_row = None
        for row in capabilities.capability_catalog(inventory):
            if row.get("id") == "dab_epg":
                frozen_row = row
                break
        self.assertIsNotNone(frozen_row)
        candidate_row = candidate.epg_capability_row(inventory)
        for key in ("id", "group", "title", "state", "requirements",
                    "purpose", "live_verified"):
            self.assertEqual(candidate_row[key], frozen_row[key], key)
        self.assertEqual(candidate_row["dependency_status"],
                         frozen_row["dependency_status"])

    def test_catalogue_sentences_are_verbatim(self):
        capabilities, _, _ = _frozen_textcenter()
        text = Path(capabilities.__file__).read_text()
        self.assertIn(_norm(candidate.CATALOGUE_NOT_A_RECEIVER_NOTE),
                      _norm(text))
        self.assertIn(_norm(candidate.CATALOGUE_SCOPE_NOTE), _norm(text))
        self.assertIn(_norm(candidate.CATALOGUE_INVENTORY_NOTE), _norm(text))


class ScanRowTests(unittest.TestCase):
    """The frozen EPG scan-readiness row: energy-only, never decodable."""

    def test_no_epg_identifier_in_the_dvb_scan_features(self):
        self.assertEqual(candidate.DVB_SCAN_FEATURES,
                         frozenset({"dvb_teletext", "hbbtv"}))
        self.assertNotIn("dvb_epg", candidate.DVB_SCAN_FEATURES)
        self.assertNotIn("epg", candidate.DVB_SCAN_FEATURES)

    def test_row_defaults_are_the_frozen_ones(self):
        self.assertEqual(candidate.SCAN_ROW_DEFAULTS, {
            "medium": "unknown", "scan_type": "passive_dependency",
            "can_survey_now": False, "can_decode_now": False,
            "band": None, "band_label": None, "reason": "",
        })

    def test_spectrum_branch_values(self):
        row = candidate.epg_scan_row(
            {"ready": True, "reason": "DAB Band III visible"})
        self.assertEqual(row["medium"], candidate.SCAN_MEDIUM_RF)
        self.assertEqual(row["scan_type"], candidate.SCAN_TYPE_RF_SPECTRUM)
        self.assertEqual(row["band"], "dab")
        self.assertEqual(row["band_label"], candidate.EPG_BAND_LABEL)
        self.assertIs(row["can_survey_now"], True)
        self.assertIs(row["can_decode_now"], False)
        self.assertEqual(row["reason"],
                         "DAB Band III visible" +
                         candidate.SPECTRUM_ENERGY_ONLY_SUFFIX)

    def test_energy_only_never_becomes_decoding(self):
        ready = candidate.epg_scan_row({"ready": True, "reason": "r"})
        not_ready = candidate.epg_scan_row({"ready": False, "reason": "r"})
        self.assertIs(ready["can_decode_now"], False)
        self.assertIs(not_ready["can_decode_now"], False)
        self.assertIs(not_ready["can_survey_now"], False)

    def test_confirm_suffix_is_never_claimed_for_epg(self):
        self.assertNotIn("dab_epg", candidate.SPECTRUM_CONFIRM_IDENTIFIERS)
        self.assertNotIn(candidate.SPECTRUM_CONFIRM_SUFFIX,
                         candidate.epg_scan_row(
                             {"ready": True, "reason": "r"})["reason"])

    def test_frozen_parity_of_the_scan_row(self):
        _, scan_catalog, _ = _frozen_textcenter()

        class StubSurvey:
            """The frozen survey seam, driven with a synthetic answer."""

            def __init__(self):
                self.bands = set()

            def availability(self, band):
                self.bands.add(band)
                return {"ready": True, "reason": "DAB Band III visible"}

        survey = StubSurvey()
        frozen_rows = scan_catalog.scan_capabilities({}, survey)
        self.assertIn("dab", survey.bands)
        frozen_row = next(row for row in frozen_rows
                          if row["id"] == "dab_epg")
        availability = {"ready": True, "reason": "DAB Band III visible"}
        candidate_row = candidate.epg_scan_row(availability)
        for key in ("medium", "scan_type", "can_survey_now",
                    "can_decode_now", "band", "band_label", "reason"):
            self.assertEqual(candidate_row[key], frozen_row[key], key)

    def test_missing_reason_fails_like_the_frozen_row(self):
        # The frozen row deliberately reads availability["reason"]: a
        # survey answer without a reason is refused, never filled in.
        _, scan_catalog, _ = _frozen_textcenter()

        class EmptySurvey:
            def availability(self, band):
                return {"ready": False}

        with self.assertRaises(KeyError):
            scan_catalog.scan_capabilities({}, EmptySurvey())
        with self.assertRaises(KeyError):
            candidate.epg_scan_row({"ready": False})

    def test_composed_readiness_keeps_the_two_halves_together(self):
        readiness = candidate.epg_readiness(
            {"decoders": {"welle-cli": True}},
            {"ready": True, "reason": "DAB Band III visible"})
        self.assertEqual(readiness["capability"]["id"], "dab_epg")
        self.assertEqual(readiness["scan"]["id"], "dab_epg")
        self.assertIs(readiness["capability"]["live_verified"], False)
        self.assertIs(readiness["scan"]["can_decode_now"], False)


class CapabilityNoteTests(unittest.TestCase):
    """Every quoted capability sentence must exist in the frozen blob."""

    def test_readme_notes(self):
        readme = _norm(_git_text(KAFFEINE_README))
        for note in (candidate.ONE_DEFAULT_TV_INTERFACE_NOTE,
                     candidate.REAL_TV_OWNS_EPG_NOTE,
                     candidate.OSD_PRESERVED_NOTE,
                     candidate.EPG_I18N_NOTE):
            self.assertIn(_norm(note), readme)

    def test_patch_notes(self):
        patch = _norm(_git_text(PATCH_PATH))
        for note in (candidate.KAFFEINE_OWNS_EPG_NOTE,
                     candidate.EPG_TABLE_INIT_NOTE):
            self.assertIn(_norm(note), patch)

    def test_tv_center_readme_notes(self):
        readme = _norm(_git_text(TVCENTER_README))
        for note in (candidate.EPG_INDEXING_INCOMPLETE_NOTE,
                     candidate.EPG_ACCEPTANCE_GAP_NOTE):
            self.assertIn(_norm(note), readme)

    def test_shared_sentence_overlap_is_recorded_not_hidden(self):
        # The Kaffeine-owns-EPG sentence is also transcribed by CP117
        # (tv.teletext) from the SAME frozen patch_upstream blob; it is a
        # shared quote, not a duplicated decision.
        import tv_teletext  # noqa: F401
        import tv_teletext as teletext
        self.assertEqual(teletext.KAFFEINE_OWNS_TELETEXT_NOTE,
                         candidate.KAFFEINE_OWNS_EPG_NOTE)
        self.assertIn(_norm(candidate.KAFFEINE_OWNS_EPG_NOTE),
                      _norm(_git_text(PATCH_PATH)))


class RegistryLabelTests(unittest.TestCase):
    """The quoted registry labels must match the real registry row."""

    def test_labels_match_the_registry(self):
        data = json.loads((WORKTREE / REGISTRY).read_text())
        row = next(item for item in data["features"]
                   if item["id"] == "tv.epg")
        self.assertEqual(candidate.BASELINE_STATUS, row["baseline"]["status"])
        self.assertEqual(candidate.BASELINE_REASON,
                         row["baseline"]["reason"])
        self.assertEqual(candidate.CANDIDATE_STATUS,
                         row["candidate"]["status"])
        self.assertEqual(candidate.CANDIDATE_REASON,
                         row["candidate"]["reason"])


def _takes_arg(function):
    try:
        import inspect
        return len(inspect.signature(function).parameters) >= 1
    except (TypeError, ValueError):  # pragma: no cover - defensive
        return False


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
        forbidden = {"subprocess", "os.system", "open", "exec", "eval",
                     "socket", "requests", "urllib"}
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
                for bad in forbidden:
                    self.assertFalse(dotted == bad or
                                     dotted.endswith("." + bad),
                                     "{} called {}".format(node.lineno,
                                                           dotted))
        source = Path(candidate.__file__).read_text()
        for name in ("patch_upstream", "capabilities", "scan_catalog"):
            self.assertNotIn("import " + name, source)
            self.assertNotIn("from " + name, source)

    def test_no_epg_decoder_is_invented(self):
        # No EIT parser, no event model, no now/next choice, no schedule
        # window, no past-event filter, no record-from-EPG decision.
        for forbidden in ("parse_eit", "eit_section", "epg_event", "events",
                          "now_next", "schedule_window", "record_from_epg",
                          "past_events", "decode_event"):
            self.assertFalse(hasattr(candidate, forbidden), forbidden)

    def test_band_bounds_are_the_frozen_energy_window(self):
        _, _, fm_survey = _frozen_textcenter()
        text = Path(fm_survey.__file__).read_text()
        self.assertIn('"174M:240M:250k"', text)
        self.assertIn(candidate.EPG_BAND_RANGE, text)
        self.assertEqual(candidate.EPG_BAND_BOUNDS_HZ,
                         (174_000_000, 240_000_000))
        self.assertEqual(candidate.EPG_SPECTRUM_BAND, "dab")

    def test_dvb_branch_is_never_taken_for_epg(self):
        for availability in ({"ready": True, "reason": "r"},
                             {"ready": False, "reason": "r"},
                             {"ready": True,
                              "reason": "DAB Band III visible"}):
            row = candidate.epg_scan_row(availability)
            self.assertNotEqual(row["medium"], "dvb_receiver")
            self.assertNotEqual(row["scan_type"],
                                "dvb_service_adapter_pending")
            self.assertEqual(row["band"], "dab")


if __name__ == "__main__":
    unittest.main()