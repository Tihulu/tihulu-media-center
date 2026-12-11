#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline EPG decision contracts (candidate for the frozen ``tv.epg`` row:
EPG browse / record from EPG, whose accepted evidence is **real EIT**).

**THE FINDING, STATED PLAINLY: the frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` contains NO real EPG
implementation.** No EIT table/section parser, no event/descriptor decoder,
no now/next selection, no schedule window, no past-event filter and no
record-from-EPG decision exists anywhere in that tree. The registry row's
``MISSING`` candidate reason — ``no EPG source`` — is accurate, and this
module does not pretend otherwise.

Frozen paths searched (``git ls-tree -r`` → 460 blobs, then ``git grep`` /
``git cat-file`` over every match):

* no path in the whole frozen tree matches ``epg``, ``guide``, ``eit``,
  ``programme`` or ``schedule`` in its NAME — the closest names are
  ``source/installed-package/tv_center/web/mobile.js`` (a polling helper
  called ``scheduleEvents``, unrelated to broadcast schedules) and
  ``source/installed-package/tv_center/radio_dls_metadata.py``;
* the upstream C++ EPG source ``src/dvb/dvbepg.cpp`` is NOT in the tree:
  it exists only as a *string literal target* inside
  ``source/installed-package/kaffeine_next/patch_upstream.py`` (line 20 of
  its ``PATHS`` tuple and line 2024), i.e. a file the patcher intends to
  rewrite in a clean upstream checkout, never a blob here;
* ``git grep -i "dvbepg\\|EitSection\\|table_id.*0x4e\\|event_id\\|epgEvent"``
  over the frozen tree returns only those same ``patch_upstream.py`` string
  literals, the two ``DvbEpgDialog`` C++ declarations it patches in
  ``src/dvb/dvbtab.h`` (lines 1884-1886), and the README prose below;
* the candidate tree offers nothing either: ``portable/ui/index.html``
  disables its TV nav button (line 16) with the honest notice at line 189,
  and ``dom-contract.test.js`` holds no EPG contract.

What the frozen tree DOES carry for EPG is therefore **prose and two real
pure decision halves**, both ported here decision for decision, guard order
for guard order and string for string:

* ``source/installed-package/kaffeine_next/patch_upstream.py`` (frozen ref
  ``7821769…``, blob ``e5de236e7c8fde637ea8d3264c6abd52a3d1d351``) — the
  only frozen code that makes an EPG *decision*:

  * the four global EPG genre/category tables and their frozen shapes
    (lines 2027-2031: ``("contentStr", "[16][16]")``, ``("nibble1Str",
    "[16]")``, ``("braNibble1Str", "[16]")``, ``("braNibble2Str",
    "[16][16]")``) with the frozen ``const`` qualifier rule
    (``"const " if name != "braNibble2Str" else ""``, line 2032), ported as
    ``EPG_GENRE_TABLES`` and ``epg_table_qualifier``;
  * the frozen declaration decision (line 2033: ``"static " + qualifier +
    "QByteArray " + name + dimensions + " = {"``), ported as
    ``epg_table_declaration``;
  * the two frozen refusals with their exact sentences (line 2036
    ``"Missing EPG genre table: " + name`` and line 2039
    ``"Unterminated EPG genre table: " + name``), ported verbatim inside
    ``epg_genre_table_rewrite``;
  * the frozen lazy function-local-static rewrite (lines 2040-2045) and the
    frozen call-site rewrite (line 2046: ``name + "[nibble1]"`` →
    ``name + "()[nibble1]"``), ported as ``epg_genre_table_rewrite`` and
    ``epg_genre_call_rewrite`` — the patch that stopped Kaffeine's static
    EPG genre translations from running before the KDE translation domain
    was configured;
  * the frozen ``src/dvb/dvbtab.h`` C++ patch (lines 1884-1886) that adds
    ``class DvbScanDialog;`` / ``QPointer<DvbScanDialog> scanDialog;``
    beside ``DvbEpgDialog``, quoted below as module-level constants and
    NEVER executed;
* ``source/installed-package/textcenter/capabilities.py`` (frozen ref
  ``7821769…``, blob ``dd335c99dcd59df0ef37aa287ec854bc6be3b4b1``) — the
  only EPG *catalogue state* in the frozen tree (lines 28-30) and its
  frozen dependency branch (lines 129-133), ported as
  ``DAB_EPG_CAPABILITY`` / ``DAB_METADATA_FAMILY`` and
  ``epg_capability_row``, including the frozen ``"live_verified":False``
  of line 115 which is hard-coded regardless of any inventory;
* ``source/installed-package/textcenter/scan_catalog.py`` (frozen ref
  ``7821769…``, blob ``15afae1c3356bc732da92c7d117069e02ff10f1f``) — the
  frozen per-feature readiness decision for that same EPG identifier
  (lines 13-20, 42-57) with its frozen band mapping
  ``"dab_epg": "dab"`` (line 16) and the frozen reason sentences, ported as
  ``epg_scan_row``; its frozen ``DVB_FEATURES`` set (line 20) is quoted to
  record that **no DVB/TV EPG identifier exists in the frozen catalogue at
  all**;
* ``source/installed-package/textcenter/fm_survey.py`` (frozen ref
  ``7821769…``, blob ``f63ee2cbb39e5697a1f7f1673b6c167da918abdf``) — the
  frozen band profile the EPG row resolves to (line 42), ported as
  ``EPG_BAND_LABEL``;
* the verbatim capability sentences quoted in the last section: the
  row's own baseline anchor
  ``source/installed-package/kaffeine_next/README.md`` (frozen ref
  ``7821769…``, blob ``33f9224d48e3a01d2f9acec864f02eda4eee6031``, lines
  38-44, 79-82, 311-312 and 367-369) and
  ``source/installed-package/tv_center/README.md`` (frozen ref
  ``7821769…``, blob ``7842729b336caee90d9cc43fd81de34e63c47b67``, lines
  148 and 202).

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** The genre-table decisions are an
  exact transcription of the frozen ``transform`` half: identical table
  names and dimensions, identical qualifier rule, identical declaration
  string, identical guard order (declaration presence, then terminator
  presence), identical refusal sentences and identical rewrite arithmetic.
  The catalogue and scan rows are exact transcriptions of the frozen
  ``capability_catalog`` / ``scan_capabilities`` branches, identical keys,
  identical defaults and identical reason sentences.
* **Nothing is invented.** There is no EIT parser, no event model, no
  title/synopsis field, no start-time/duration arithmetic, no now/next
  choice, no past-event filter, no schedule window, no genre-index lookup
  and no record-from-EPG scheduling in this module, because the frozen tree
  carries none. The frozen ``contentStr`` / ``nibble1Str`` /
  ``braNibble1Str`` / ``braNibble2Str`` tables themselves are NOT
  transcribed either: their 16×16 string bodies live in the absent
  ``dvbepg.cpp``, and inventing genre labels would be fabrication. This
  surface decides the table *patching* and the *readiness state*, and never
  a programme.
* **Synthetic input only.** No tuner, no ``/dev/dvb``, no DVB device
  manager, no welle-cli, no survey object, no socket, no subprocess, no
  HOME, no network and no owner data is read, started or required: source
  text is a plain string, an inventory is a plain mapping, an availability
  answer is a plain mapping and a refusal is a plain sentence.
* **The decoders and the device halves stay in Kaffeine.** The EIT
  demux/filter, the DVB frontend, the EPG database and the record action
  belong to Kaffeine's native UI, which the frozen README prose records
  verbatim as the owner; this module only decides.
* **Standard library only** (nothing beyond ``from __future__ import
  annotations``) — and no import of the protected snapshot at runtime: the
  frozen blobs are a TEST reference, never a runtime dependency.

Deliberate exclusions and boundaries:

* ``src/dvb/dvbepg.cpp`` is not transcribed because it is not in the frozen
  tree; only the two string literals that reference it are quoted.
* The DAB+ EPG row is the ONLY EPG row the frozen tree describes, and its
  frozen state is ``planned`` with a welle-cli dependency; it is ported as
  a readiness decision, never as a schedule decoder.
* The teletext page gate, the PSI/PAT/PMT discovery and the audit of
  ``portable/analysis/tv_teletext.py`` are a separate row and are NOT
  duplicated here; likewise the tune/scan rows (``tv_tune.py``,
  ``tv_scan.py``), the recording rows and the registry/guard
  (``portable/preservation/``) which nobody here may edit.
* The registry row stays exactly as the coordinator and the guard own it:
  this module is a candidate *surface*, not a registry update, and
  ``tv.epg`` remains ``MISSING``/``DOC_ONLY`` in
  ``docs/portable-next/feature-preservation.json`` until the owner accepts
  real EIT evidence on real hardware.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Frozen reference: the paths searched in 7821769eb7aed576dd426ec18ffce3696d93a00d
# ---------------------------------------------------------------------------
# Recorded because the row's finding is a NEGATIVE one. Every path below was
# listed with ``git ls-tree -r`` and grep-ed for epg/EIT/event/programme
# content; none of them holds an EPG implementation.

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"

# The frozen upstream C++ EPG source, referenced by patch_upstream.py but
# ABSENT from the frozen tree (line 20 of PATHS, line 2024 of the blob).
ABSENT_EPG_SOURCE = "src/dvb/dvbepg.cpp"

# The frozen header patch_upstream.py edits beside the EPG dialog.
ABSENT_EPG_TAB_HEADER = "src/dvb/dvbtab.h"

# The searched installed-package paths (the frozen tree's whole payload
# lives under source/installed-package; the rest is only README/manifest).
SEARCHED_FROZEN_PATHS = (
    "source/installed-package/kaffeine_next/",
    "source/installed-package/textcenter/",
    "source/installed-package/tv_center/",
)

# The row's own baseline anchor in the registry (documentation_only_not_implementation).
BASELINE_ANCHOR_PATH = "source/installed-package/kaffeine_next/README.md"
BASELINE_ANCHOR_BLOB = "33f9224d48e3a01d2f9acec864f02eda4eee6031"

# The registry row's CURRENT recorded labels, quoted from the candidate
# documents that own them (docs/portable-next/feature-preservation.json and
# docs/portable-next/evidence/feature-audit-20261201-part3.json, updated by
# CP118), NOT from the frozen snapshot. The pre-CP118 candidate reason was
# ``no EPG source``; CP118 re-recorded the row with the verified negative
# finding, and a test keeps these constants in sync with the live row.
BASELINE_STATUS = "DOC_ONLY"
BASELINE_REASON = "documentation_only_not_implementation"
CANDIDATE_STATUS = "MISSING"
CANDIDATE_REASON = ("CP118: no frozen EPG implementation exists (460 blobs "
                    "searched); the candidate surface only ports the "
                    "genre-table patch and the readiness decisions; real "
                    "EIT evidence is still required")


# ---------------------------------------------------------------------------
# Frozen EPG genre-table decisions (patch_upstream.py, 7821769…)
# ---------------------------------------------------------------------------

# The frozen upstream revision the patch targets (patch_upstream.py lines
# 12-13): quoting it keeps the patched file identifiable without ever
# fetching the upstream repository.
UPSTREAM_TAG = "v2.0.19"
UPSTREAM_REVISION = "e7ea15b86dafed3b20b151cbcb080578ab8e2d5c"

# The four frozen global EPG category tables and their frozen dimensions
# (patch_upstream.py lines 2027-2031), quoted verbatim as a frozen tuple of
# (name, dimensions) pairs. Their 16×16 string BODIES are not transcribed:
# they live in the absent dvbepg.cpp.
EPG_GENRE_TABLES = (
    ("contentStr", "[16][16]"),
    ("nibble1Str", "[16]"),
    ("braNibble1Str", "[16]"),
    ("braNibble2Str", "[16][16]"),
)

# The frozen qualifier rule (line 2032): braNibble2Str is the only table
# declared without ``const``.
EPG_CONST_TABLES = frozenset(name for name, _ in EPG_GENRE_TABLES
                             if name != "braNibble2Str")

# The frozen ``};`` terminator the search for the table body stops at, and
# the frozen ``= {`` opening the value list. The frozen literals ``close+2``
# and ``[:-2]`` are the length of this terminator.
EPG_TABLE_TERMINATOR = "};"
VALUE_OPENING = "= {"

# The frozen call-site suffix and its lazy replacement (line 2046).
EPG_INDEX_CALL = "[nibble1]"
EPG_LAZY_INDEX_CALL = "()[nibble1]"

# The two frozen refusal sentences (lines 2036 and 2039), verbatim. A
# missing or unterminated table is never silently skipped.
MISSING_TABLE_REFUSAL = "Missing EPG genre table: "
UNTERMINATED_TABLE_REFUSAL = "Unterminated EPG genre table: "

# The frozen C++ half of the dvbtab.h patch (lines 1884-1886), quoted
# verbatim from the blob: the frozen source writes the patched strings as
# PYTHON ESCAPES (``\\t``, ``\\n``), so these constants carry that frozen
# source text exactly as it appears in patch_upstream.py, and a test
# asserts their verbatim presence in the sha1-verified blob. These halves
# are NEVER executed here: Qt/C++ is not importable, so the constants
# carry the frozen text and guard order only.
DVB_TAB_SOURCE_PATH = ABSENT_EPG_TAB_HEADER
DVB_EPG_DIALOG_FORWARD_DECLARATION = "class DvbEpgDialog;"
DVB_EPG_DIALOG_PATCHED_FORWARD = ("class DvbEpgDialog;\\n"
                                  "class DvbScanDialog;")
DVB_EPG_DIALOG_MEMBER = "\\tQPointer<DvbEpgDialog> epgDialog;"
DVB_EPG_DIALOG_PATCHED_MEMBER = ("\\tQPointer<DvbEpgDialog> epgDialog;"
                                 "\\n\\tQPointer<DvbScanDialog> "
                                 "scanDialog;")


def epg_table_qualifier(name):
    """The frozen ``const`` qualifier rule for a genre table, verbatim.

    ``"const "`` for every table except ``braNibble2Str``, which the frozen
    patch leaves mutable. The name must be one of the frozen four: an
    unknown table is refused rather than being declared by guesswork.
    """
    if name not in {frozen for frozen, _ in EPG_GENRE_TABLES}:
        raise ValueError(MISSING_TABLE_REFUSAL + name)
    return "const " if name in EPG_CONST_TABLES else ""


def epg_table_declaration(name):
    """The frozen declaration string the patcher searches for, verbatim.

    ``"static " + qualifier + "QByteArray " + name + dimensions + " = {"``
    — the exact text the frozen ``find`` must locate, so a renamed or
    reformatted upstream table is reported instead of being patched.
    """
    dimensions = dict(EPG_GENRE_TABLES)[name]
    return ("static " + epg_table_qualifier(name) + "QByteArray " + name +
            dimensions + " = {")


def epg_genre_table_rewrite(source):
    """The frozen lazy-static rewrite of the four EPG genre tables, verbatim.

    The frozen bug this preserves: the global ``contentStr`` /
    ``nibble1Str`` / ``braNibble1Str`` / ``braNibble2Str`` tables ran
    ``kli18n().toString()`` during global initialization, BEFORE main had
    configured KLocalizedString's application domain — so the static EPG
    category names were translated with an empty domain. The frozen fix
    turns each table into a function-local static and returns a reference,
    which preserves every existing translation while deferring the first
    use.

    Guard order, exactly the frozen order: locate the declaration, refuse
    when it is missing; locate the ``};`` terminator, refuse when it is
    missing; only then rewrite. The source is a plain string and the answer
    is a plain string — no file is read or written.
    """
    for name, dimensions in EPG_GENRE_TABLES:
        qualifier = epg_table_qualifier(name)
        declaration = epg_table_declaration(name)
        first = source.find(declaration)
        if first < 0:
            raise ValueError(MISSING_TABLE_REFUSAL + name)
        close = source.find(EPG_TABLE_TERMINATOR, first)
        if close < 0:
            raise ValueError(UNTERMINATED_TABLE_REFUSAL + name)
        original = source[first:close + len(EPG_TABLE_TERMINATOR)]
        values = original.split(VALUE_OPENING, 1)[1]
        function = ("static " + qualifier + "QByteArray (&" + name + "())" +
                    dimensions + "\n{\n\tstatic " + qualifier +
                    "QByteArray values" + dimensions + " = {" +
                    values[:-len(EPG_TABLE_TERMINATOR)] +
                    "};\n\treturn values;\n}")
        source = (source[:first] + function +
                  source[close + len(EPG_TABLE_TERMINATOR):])
        source = epg_genre_call_rewrite(name, source)
    return source


def epg_genre_call_rewrite(name, source):
    """The frozen call-site rewrite, verbatim.

    ``name + "[nibble1]"`` becomes ``name + "()[nibble1]"``. Applied to
    every one of the four frozen names, exactly like the frozen patch: a
    table that is still indexed directly after the rewrite would silently
    reintroduce the initialization-order bug.
    """
    if name not in {frozen for frozen, _ in EPG_GENRE_TABLES}:
        raise ValueError(MISSING_TABLE_REFUSAL + name)
    return source.replace(name + EPG_INDEX_CALL,
                          name + EPG_LAZY_INDEX_CALL)


# ---------------------------------------------------------------------------
# Frozen EPG catalogue-state decisions (textcenter/capabilities.py, 7821769…)
# ---------------------------------------------------------------------------

# The frozen capability row (capabilities.py lines 28-30), quoted verbatim
# as the frozen six-tuple (identifier, group, title, state, requirements,
# purpose). This is the ONLY EPG row in the frozen tree, it is a DAB+ radio
# row, and its frozen state is ``planned``.
DAB_EPG_CAPABILITY = ("dab_epg", "Broadcast radio", "DAB+ EPG / SPI",
                      "planned",
                      "DAB decoder supporting programme/service information",
                      "Schedule and programme guide")

# The frozen identifier this row is grouped with in the dependency branch
# (capabilities.py line 129), quoted verbatim.
DAB_METADATA_FAMILY = frozenset({"dab_dls", "dab_journaline", "dab_mot",
                                 "dab_epg", "dab_tpeg"})

# The frozen decoder key the branch probes, and the frozen hard-coded
# ``False`` of line 132: a live DAB metadata connection is never claimed.
DAB_DECODER_KEY = "welle-cli"
DAB_LIVE_METADATA_CONNECTED = False

# The frozen ``"live_verified":False`` (capabilities.py line 115) is
# hard-coded for every row in the catalogue, whatever the inventory says.
LIVE_VERIFIED_ALWAYS_FALSE = False

# The frozen catalogue docstring (capabilities.py lines 3-4), quoted
# verbatim: an entry existing is not a working receiver.
CATALOGUE_NOT_A_RECEIVER_NOTE = ("All entries are represented, even when the "
                                 "decoder/hardware/rights/integration is NOT "
                                 "available. This catalogue is not a list of "
                                 "working live receivers.")

# The frozen catalogue docstring first line (capabilities.py line 1).
CATALOGUE_SCOPE_NOTE = ("Explicit feature contracts and deployment gates for "
                        "the entire Text Center scope.")

# The frozen ``capability_catalog`` docstring (capabilities.py line 107).
CATALOGUE_INVENTORY_NOTE = ("Read-only catalogue; installed tools != proven "
                            "receiver lock or reception.")


def epg_capability_row(inventory=None):
    """The frozen ``capability_catalog`` row for the EPG identifier, verbatim.

    The frozen six keys are returned in the frozen order, with the frozen
    ``live_verified`` hard-coded to ``False`` and the frozen dependency
    branch attached only when the identifier belongs to the frozen
    ``DAB_METADATA_FAMILY`` (``dab_epg`` does). An installed welle-cli is
    reported as installed and never as a proven EPG: the second dependency
    key is the frozen ``False`` constant, not a computed answer.

    ``inventory`` is a plain mapping shaped like the frozen
    ``{"decoders": {...}}`` argument; nothing is probed, opened or read.
    """
    identifier, group, title, state, required, purpose = DAB_EPG_CAPABILITY
    inv = inventory or {}
    decoders = inv.get("decoders") or {}
    item = {
        "id": identifier, "group": group, "title": title,
        "state": state, "requirements": required, "purpose": purpose,
        "live_verified": LIVE_VERIFIED_ALWAYS_FALSE,
    }
    if identifier in DAB_METADATA_FAMILY:
        item["dependency_status"] = {
            "welle_cli_installed": bool(decoders.get(DAB_DECODER_KEY)),
            "live_dab_metadata_connected": DAB_LIVE_METADATA_CONNECTED,
        }
    return item


# ---------------------------------------------------------------------------
# Frozen EPG readiness decisions (textcenter/scan_catalog.py, 7821769…)
# ---------------------------------------------------------------------------

# The frozen band mapping for the EPG identifier (scan_catalog.py line 16):
# the DAB+ EPG row is surveyed as DAB Band III *energy* only.
EPG_SPECTRUM_BAND = "dab"

# The frozen band label the row resolves to (fm_survey.py line 42),
# quoted verbatim.
EPG_BAND_LABEL = "DAB Band III / DLS / Journaline / MOT"

# The frozen band bounds and survey range for that band (fm_survey.py lines
# 42-43), quoted verbatim: an energy survey window, not an EPG capture.
EPG_BAND_BOUNDS_HZ = (174_000_000, 240_000_000)
EPG_BAND_RANGE = "174M:240M:250k"

# The frozen row defaults before any branch is taken (scan_catalog.py lines
# 35-41), quoted verbatim: an unclaimed feature is passively checked, never
# decodable.
SCAN_ROW_DEFAULTS = {
    "medium": "unknown", "scan_type": "passive_dependency",
    "can_survey_now": False, "can_decode_now": False,
    "band": None, "band_label": None, "reason": "",
}

# The frozen spectrum-branch values (scan_catalog.py lines 49-52).
SCAN_MEDIUM_RF = "rf_receiver"
SCAN_TYPE_RF_SPECTRUM = "rf_spectrum"

# The frozen set of identifiers whose reason keeps the explicit-decoder
# confirmation instead of the energy-only sentence (line 55). ``dab_epg``
# is NOT in it, so the EPG row always gets the energy-only sentence.
SPECTRUM_CONFIRM_IDENTIFIERS = frozenset({"fm_rds", "fm_rtplus"})

# The two frozen reason suffixes (scan_catalog.py lines 54 and 56),
# quoted verbatim.
SPECTRUM_ENERGY_ONLY_SUFFIX = (". Spectrum is energy-only; dedicated "
                               "protocol decoder not connected.")
SPECTRUM_CONFIRM_SUFFIX = (". Confirm any candidate separately with explicit "
                           "rtl_fm/redsea decoding.")

# The frozen ``DVB_FEATURES`` set (scan_catalog.py line 20), quoted
# verbatim: the only DVB identifiers the frozen scan catalogue knows are
# teletext and HbbTV. There is NO ``dvb_epg`` identifier, which is the
# scan-side proof of this row's finding.
DVB_SCAN_FEATURES = frozenset({"dvb_teletext", "hbbtv"})

# The frozen scan docstring first lines (scan_catalog.py lines 3-6),
# quoted verbatim: a survey never decodes.
SCAN_NOT_DECODING_NOTE = ("A passive check exists for every feature in the "
                          "requested catalogue. A user-initiated rtl_power "
                          "*energy* survey exists only for known RF bands. "
                          "It never decodes DAB/DRM/RTTY/APRS/NAVTEX by "
                          "itself and cannot search online protocols via "
                          "the antenna. DVB requires separate frontend/"
                          "service management.")

# The frozen per-feature docstring (scan_catalog.py line 30).
SCAN_ROW_NOTE = ("One row for each feature: passive inventory + honest "
                 "action constraints.")


def epg_scan_row(availability=None):
    """The frozen ``scan_capabilities`` row for the EPG identifier, verbatim.

    The frozen branch taken for ``dab_epg``: it is in the frozen
    ``SPECTRUM_FEATURES`` mapping, so the row claims ``rf_receiver`` /
    ``rf_spectrum``, the DAB band and its label, a survey answer taken from
    the already-computed availability, and a decode answer that is ALWAYS
    ``False``. The reason is the frozen availability sentence plus the
    frozen energy-only suffix, because ``dab_epg`` is not one of the frozen
    identifiers that earn the confirm-separately sentence.

    ``availability`` is a plain mapping shaped like the frozen
    ``survey.availability(band)`` return value — the survey itself is never
    run, requested or imported here. An EPG that could be surveyed as
    energy is never therefore an EPG that can be decoded.
    """
    row = {"id": DAB_EPG_CAPABILITY[0], "title": DAB_EPG_CAPABILITY[2],
           "group": DAB_EPG_CAPABILITY[1],
           "implementation": DAB_EPG_CAPABILITY[3],
           "requirements": DAB_EPG_CAPABILITY[4]}
    row.update(SCAN_ROW_DEFAULTS)
    availability = availability or {}
    identifier = DAB_EPG_CAPABILITY[0]
    if identifier in DVB_SCAN_FEATURES:
        # The frozen DVB branch is quoted for contrast only: no frozen EPG
        # identifier belongs here, so an EPG row never reaches it.
        row["medium"] = "dvb_receiver"
        row["scan_type"] = "dvb_service_adapter_pending"
        return row
    band = EPG_SPECTRUM_BAND
    row.update({
        "medium": SCAN_MEDIUM_RF, "scan_type": SCAN_TYPE_RF_SPECTRUM,
        "band": band, "band_label": EPG_BAND_LABEL,
        "can_survey_now": bool(availability.get("ready")),
        "can_decode_now": False,
        "reason": availability["reason"] + (
            SPECTRUM_CONFIRM_SUFFIX
            if identifier in SPECTRUM_CONFIRM_IDENTIFIERS
            else SPECTRUM_ENERGY_ONLY_SUFFIX),
    })
    return row


def epg_readiness(inventory=None, availability=None):
    """The composed frozen answer for the only frozen EPG row.

    Not a new decision: it returns the frozen capability row and the frozen
    scan row for the same ``dab_epg`` identifier, so the two frozen halves
    cannot drift apart. Both answers stay negative — a planned dependency,
    an unverified live state and an undecodable schedule — exactly like the
    frozen sources.

    ``availability`` must therefore carry a ``reason`` sentence, exactly
    like the frozen ``survey.availability(band)`` return value: the frozen
    scan row indexes ``availability["reason"]`` directly, so a survey
    answer without one raises the frozen ``KeyError`` rather than having a
    sentence invented for it. An ``inventory`` without decoders is answered
    normally - only the survey side is strict.
    """
    return {
        "capability": epg_capability_row(inventory),
        "scan": epg_scan_row(availability),
    }


# ---------------------------------------------------------------------------
# Verbatim frozen capability sentences (README.md, patch_upstream.py,
# tv_center/README.md — 7821769…)
# ---------------------------------------------------------------------------

# The frozen ownership sentence (patch_upstream.py lines 5-6, blob
# e5de236e…), quoted verbatim: EPG stays owned by Kaffeine.
KAFFEINE_OWNS_EPG_NOTE = ("Kaffeine continues to own scanning, EPG, "
                          "Teletext, stream filtering and libVLC. Only "
                          "explicit user actions start Whisper and "
                          "translation.")

# The frozen single-interface sentence (kaffeine_next/README.md lines
# 38-44, blob 33f9224d… — the row's own baseline anchor), quoted verbatim
# through the end of the sentence with the Markdown emphasis kept.
ONE_DEFAULT_TV_INTERFACE_NOTE = ("**There is now only one default television "
                                 "interface:** Kaffeine's original channel "
                                 "sidebar, live player, normal playback "
                                 "controls, EPG, channel editor, Teletext "
                                 "and recording UI. Opening either "
                                 "`tihulu-tv-center` or `tihulu-kaffeine` "
                                 "launches **Kaffeine's Television tab**. The "
                                 "separate Python player and w_scan_cpp "
                                 "scanner have been withdrawn from the "
                                 "default route; the old preview is available "
                                 "explicitly through `tihulu-tv-center "
                                 "legacy-player` for debugging only.")

# The frozen "Real TV" ownership sentence (kaffeine_next/README.md lines
# 79-82, blob 33f9224d…), quoted verbatim.
REAL_TV_OWNS_EPG_NOTE = ("- **Real TV:** upstream Kaffeine owns USB DVB "
                         "device, discovery/scanning, EPG, favorites, "
                         "DVR/timeshift, built-in Teletext and existing "
                         "libVLC player. The user's Kaffeine scan results, "
                         "not new synthetic channel catalogs, are the "
                         "starting point.")

# The frozen OSD-preservation sentence (kaffeine_next/README.md lines
# 311-312, blob 33f9224d…), quoted verbatim: the caption work must not
# replace the existing EPG/Teletext OSD.
OSD_PRESERVED_NOTE = ("The companion remains on top for caption "
                      "diagnostics, but the subtitles are now **also drawn "
                      "natively inside Kaffeine's actual video widget** "
                      "without replacing libVLC or Kaffeine's existing "
                      "EPG/Teletext OSD.")

# The frozen i18n acceptance sentence (kaffeine_next/README.md lines
# 367-369, blob 33f9224d…), quoted verbatim — it is the user-visible
# symptom of the initialization-order bug this module's rewrite fixes.
EPG_I18N_NOTE = ("- **kf.i18n: Using an empty domain:** Kaffeine's static "
                 "EPG genre translations are now initialized on first use, "
                 "after the KDE translation domain is configured, not "
                 "during global initialization.")

# The frozen patch comment that states the bug itself
# (patch_upstream.py lines 2021-2023, blob e5de236e…), quoted verbatim with
# the Python comment markers kept.
EPG_TABLE_INIT_NOTE = ("# Global EPG category tables previously executed "
                       "kli18n().toString() # BEFORE main initialized "
                       "KLocalizedString's application domain. # Lazy "
                       "function-local statics preserve all existing "
                       "translations.")

# The frozen TV Center scan sentence (tv_center/README.md lines 147-148,
# blob 7842729b…), quoted verbatim: EPG service indexing is incomplete.
EPG_INDEXING_INCOMPLETE_NOTE = ("Country-aware full auto-scanning is "
                                "implemented for DE/TR and DVB-T/T2 or "
                                "DVB-C with w-scan-cpp. EPG service "
                                "indexing and hardware acceptance remain "
                                "incomplete.")

# The frozen acceptance-gap sentence (tv_center/README.md lines 200-203,
# blob 7842729b…), quoted verbatim: EPG is one of the items that must be
# verified on real devices before a stable release.
EPG_ACCEPTANCE_GAP_NOTE = ("Unit tests run without RF hardware. Real DVB-T2 "
                           "lock, service selection, Teletext page "
                           "extraction, French subtitles, subtitles on "
                           "video, model latency, Pi 5 acceleration, all "
                           "scanners, EPG and the Pages local connection "
                           "must be verified on real devices before a "
                           "stable release.")