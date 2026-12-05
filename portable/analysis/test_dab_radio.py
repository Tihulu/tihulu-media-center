#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``radio.dab`` candidate surface.

Synthetic input ONLY: no welle-cli, no SDR, no ``/dev`` node, no
``127.0.0.1:7979`` connection, no browser, no archive write, no HOME and no
owner data is read, started or required. Payloads are plain JSON ``bytes``,
channels are plain strings, timestamps are plain ints/floats and plans are
plain dicts of plain values.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the label selection order, the whitespace
   collapse, the service-id and timestamp shapes, the channel preset
   degradation, the local-endpoint allow-list, the mux-JSON refusals and
   derived rows, and the archive plan with its frozen conditions.
2. **Parity tests** — the SAME synthetic input is fed to the SHIPPED
   candidate (``portable/analysis/dab_radio.py``) and to the FROZEN
   baseline blobs (``7821769…``, read read-only through a bounded
   ``git cat-file`` and imported from test-owned temp files inside a
   ``textcenter`` package): the frozen ``parse_mux``, ``_label``,
   ``_safe_sid`` and ``_real_timestamp`` run directly on the synthetic
   payloads, and the frozen ``DABReader.refresh`` is executed verbatim
   against synthetic fetchers and a recording store, comparing the archive
   decision exactly.
3. **Honesty tests** — nothing is invented: an unknown channel is never
   archived with a fabricated frequency, a boot-uptime clock is never
   archived as a receive time, a short response is never a slide, and the
   candidate imports the standard library only with no runtime dependency
   on the protected snapshot.

The frozen blobs are the parity reference, never a runtime dependency of the
candidate: the candidate module imports the standard library only.
"""
from __future__ import annotations

import ast
import importlib
import json
import random
import re
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_dab_radio.py, so the worktree root is
# exactly one directory above this one. It is VERIFIED against git below: the
# frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import dab_radio as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_PACKAGE_FILES = {
    "dab_bridge": "source/installed-package/textcenter/dab_bridge.py",
    "core": "source/installed-package/textcenter/core.py",
    "media": "source/installed-package/textcenter/media.py",
}
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Verbatim lines of the frozen anchors, quoted so a silent drift of the
# candidate cannot hide behind the parity comparison.
FROZEN_LINES = {
    "dab_bridge": (
        'DAB_HZ={"5C":178_352_000,"11D":222_064_000}',
        'BASE="http://127.0.0.1:7979"',
        'MUX_LIMIT=350_000',
        'raise DABError("Unsupported local welle-cli path")',
        'raise DABError("welle-cli returned non-200 response")',
        'raise DABError("welle-cli local web receiver not reachable on port 7979")',
        'raise DABError("welle-cli response exceeds size limit")',
        'if not (path in ("/mux.json","/channel") or re.fullmatch(r"/slide/0x[0-9a-fA-F]{4,8}",path)):',
        'raise DABError("DAB service JSON too large")',
        'raise DABError("Invalid welle-cli JSON") from exc',
        'raise DABError("Invalid DAB mux object")',
        'raise DABError("Refusing non-welle-cli local endpoint")',
        'raise DABError("Invalid or excessive DAB service records")',
        'if not re.fullmatch(r"(?:[5-9]|1[0-3])[A-F]",channel):',
        'channel="UNKNOWN"',
        'for key in ("utf8label","utf8_label","label","text","shortlabel"):',
        're.fullmatch(r"0x[0-9a-fA-F]{4,8}",value):',
        'if type(epoch) not in (int,float) or not 1_500_000_000 <= epoch <= 4_100_000_000:',
        '"dls":_label(svc.get("dls_label"),512),',
        '"program_type":_label(svc.get("ptystring"),80),',
        '"audio_advertised":bool(svc.get("url_mp3")),',
        '"name":_label(svc.get("label")) or "Unlabelled decoded service",',
        '"receiver":"already_running_welle_cli","channel":channel,',
        '"frequency_hz":DAB_HZ.get(channel),',
        '"radio_not_retuned":True,',
        '"not_official_alert":True,',
        'channel=self.fetcher("/channel",64).decode("ascii",errors="ignore").strip().upper()',
        'for service in mux["services"][:48]:',
        'source=f"welle:{channel}:{sid}"',
        '"title":"DAB+ DLS dynamic label",',
        '"language":"und","frequency_hz":freq,"medium":"dab_dls",',
        '"provenance":"welle-cli mux.json; read-only local DAB decoder bridge",',
        'raw=self.fetcher("/slide/"+sid,MAX_IMAGE)',
        'if len(raw)<40:continue',
        'medium="dab_mot",station=service["name"],source_id=source,',
        'provenance="welle-cli MOT slideshow; read-only local receiver",',
        'mux["imported_dls"]=imported',
        'mux["saved_mot_images"]=saved',
        'mux["archive_notice"]="Unknown channel frequency; displayed data not archived"',
    ),
    "media": (
        "MAX_IMAGE = 320*1024",
        'if not isinstance(raw,bytes) or not 40 <= len(raw) <= MAX_IMAGE:',
        'raise ValueError("Received image must be a 40 B\u2013320 KiB PNG/JPEG")',
        'VALID_MEDIA = {"dab_mot", "fm_rds2_logo"}',
    ),
    "core": (
        "def clean_text(value: object, limit: int = 4000) -> str:",
        'return re.sub(r"\\s+", " ", value).strip()[:limit]',
        "def utc_now() -> str:",
    ),
}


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


def _load_frozen_package():
    """Import the frozen `textcenter` bridge modules from test-owned files.

    The three blobs are written into a test-owned package directory and
    imported as ``textcenter.<name>``, so the frozen relative imports
    (``from .core import Store, clean_text, utc_now`` and
    ``from .media import MediaStore, MAX_IMAGE``) resolve exactly as in the
    protected snapshot. Only module-level code runs: no bridge method that
    touches a socket, the filesystem or a database is ever called, except
    the frozen ``DABReader.refresh`` which is driven with synthetic fetchers
    and a recording store in the parity suite.
    """
    if not ROOT_VERIFIED:
        return None, None
    temp = tempfile.mkdtemp(prefix="tihulu-frozen-")
    package = Path(temp) / "textcenter"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    for name, path in FROZEN_PACKAGE_FILES.items():
        blob = _frozen_source(path)
        if blob is None:
            return None, None
        (package / f"{name}.py").write_bytes(blob)
    sys.path.insert(0, temp)
    try:
        modules = {name: importlib.import_module(f"textcenter.{name}")
                   for name in FROZEN_PACKAGE_FILES}
    except (ImportError, SyntaxError, OSError, ValueError):
        return None, None
    finally:
        sys.path.remove(temp)
    return modules, temp


FROZEN, FROZEN_TEMP = _load_frozen_package()
FROZEN_READY = FROZEN is not None


def skip_unless_frozen(func):
    """Mark a parity test as skipped when the frozen blobs are unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blobs unreadable from this worktree"
                               )(func)


def frozen_source_of(name):
    """One frozen blob as text."""
    return _frozen_source(FROZEN_PACKAGE_FILES[name]).decode("utf-8",
                                                              "replace")


# ---------------------------------------------------------------------------
# Synthetic helpers (plain in-process values, no receiver and no network).
# ---------------------------------------------------------------------------
CHANNEL_NAME = "5C"


def mux_payload(services, channel=CHANNEL_NAME, software="welle-cli 2.0",
                ensemble=None):
    """One synthetic welle-cli mux document."""
    return json.dumps({
        "receiver": {"software": {"name": software}},
        "ensemble": ensemble,
        "services": services,
    }).encode("utf-8")


def service(sid="0x1234", label=None, dls=None, dls_time=None, mot_time=None,
            pty=None, mp3=None):
    """One synthetic decoded DAB service record."""
    record = {"sid": sid}
    if label is not None:
        record["label"] = label
    if dls is not None:
        record["dls_label"] = dls
    if dls_time is not None:
        record["dls_time"] = dls_time
    if mot_time is not None:
        record["mot_time"] = mot_time
    if pty is not None:
        record["ptystring"] = pty
    if mp3 is not None:
        record["url_mp3"] = mp3
    return record


REAL_TIME = 1_700_000_000          # inside the frozen decoder window
UNIX_UPTIME = 123_456              # a boot clock, never a receive time


def recording_reader():
    """One frozen DABReader driven by synthetic fetchers and no database.

    The constructor's ``MediaStore(store)`` opens a SQLite schema, so the
    instance is built without calling it: the store and media halves are
    recording stand-ins, exactly like the frozen ``fetcher`` parameter.
    """
    bridge = FROZEN["dab_bridge"].DABReader.__new__(
        FROZEN["dab_bridge"].DABReader)
    calls = []

    class Store:
        def import_data(self, payload):
            calls.append(("import", payload))
            return payload

    class Media:
        def save(self, **payload):
            calls.append(("save", payload))
            return payload

    bridge.store = Store()
    bridge.media = Media()
    return bridge, calls


def channel_fetcher(channel=CHANNEL_NAME):
    """One synthetic fetcher answering only /channel."""
    def fetch(path, limit):
        if path == "/channel":
            return channel.encode("ascii")
        raise AssertionError("unexpected endpoint %r" % path)
    return fetch


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class TextContractTests(unittest.TestCase):
    """The frozen label selection and whitespace collapse."""

    def test_a_string_is_collapsed_and_bounded(self):
        self.assertEqual(candidate.clean_text("  a \n b\tc  "), "a b c")
        self.assertEqual(candidate.clean_text("x" * 50, 10), "x" * 10)
        self.assertEqual(candidate.clean_text(None), "")
        self.assertEqual(candidate.clean_text(5), "")

    def test_the_label_order_is_the_frozen_one(self):
        for key in ("utf8label", "utf8_label", "label", "text",
                    "shortlabel"):
            self.assertEqual(candidate.decoder_label({key: "  Radio  "}),
                             "Radio", key)

    def test_the_first_present_key_wins_recursively(self):
        self.assertEqual(candidate.decoder_label(
            {"label": {"text": {"shortlabel": "  Deep  "}}}), "Deep")
        self.assertEqual(candidate.decoder_label(
            {"shortlabel": "Short", "label": "Long"}), "Long")

    def test_a_non_string_non_mapping_is_the_empty_string(self):
        for value in (None, 5, [], 5.0, True):
            self.assertEqual(candidate.decoder_label(value), "")

    def test_the_dls_and_program_type_bounds_are_the_frozen_ones(self):
        self.assertEqual(len(candidate.decoder_label(
            "d" * 900, candidate.DLS_LABEL_LIMIT)),
            candidate.DLS_LABEL_LIMIT)
        self.assertEqual(len(candidate.decoder_label(
            "p" * 900, candidate.PTY_LABEL_LIMIT)),
            candidate.PTY_LABEL_LIMIT)

    def test_the_default_label_bound(self):
        self.assertEqual(len(candidate.decoder_label("l" * 900)),
                         candidate.LABEL_LIMIT)


class SidAndTimeContractTests(unittest.TestCase):
    """The frozen service-id and decoder-time shapes."""

    def test_a_safe_sid_is_a_hex_string(self):
        for sid in ("0x1234", "0xABCDEF", "0x12345678", "0x0000",
                    "0xffffffff"):
            self.assertEqual(candidate.safe_sid(sid), sid)

    def test_an_unsafe_sid_is_discarded(self):
        for sid in (None, 5, "0x123", "0x123456789", "1234", "0X1234",
                    "0x12g4", [], {}):
            self.assertIsNone(candidate.safe_sid(sid), sid)

    def test_a_real_decoder_time_becomes_a_utc_second_string(self):
        self.assertEqual(candidate.decoder_timestamp(REAL_TIME),
                         datetime.fromtimestamp(REAL_TIME,
                                                timezone.utc).isoformat(
                             timespec="seconds"))

    def test_an_uptime_clock_or_non_time_is_never_a_receive_time(self):
        for value in (UNIX_UPTIME, 0, -1, 1_499_999_999, 4_100_000_001,
                      True, str(REAL_TIME), None, []):
            self.assertIsNone(candidate.decoder_timestamp(value), value)

    def test_an_overflowing_value_is_refused_not_crashed(self):
        self.assertIsNone(candidate.decoder_timestamp(4_100_000_000_000))


class ChannelContractTests(unittest.TestCase):
    """The frozen channel preset degradation and source id."""

    def test_the_two_verified_presets_carry_their_frequency(self):
        self.assertEqual(candidate.DAB_HZ, {"5C": 178_352_000,
                                            "11D": 222_064_000})

    def test_the_channel_answer_is_normalized_the_frozen_way(self):
        self.assertEqual(candidate.channel_label(b"  5c \n"),
                         "5C")
        self.assertEqual(candidate.channel_label(b"\xff\xfe5C"), "5C")

    def test_a_preset_name_is_kept(self):
        self.assertEqual(candidate.normalized_channel("5C"), "5C")
        self.assertEqual(candidate.normalized_channel("11D"), "11D")

    def test_an_unverified_channel_degrades_to_unknown(self):
        # The frozen regex is a SHAPE test (block 5-9 or 10-13, an
        # upper-case A-F sub-channel letter): a lowercase or short name
        # degrades, a well-shaped one keeps its name (see the next test).
        for channel in ("5c", "", "5", "AA", "14A", "4C", "12G", "1A", "9e"):
            self.assertEqual(candidate.normalized_channel(channel),
                             candidate.UNKNOWN_CHANNEL, channel)

    def test_a_well_formed_but_unpreset_channel_keeps_its_name(self):
        # Only the two verified presets carry a frequency; every other
        # well-shaped block is displayed under its own name.
        for channel in ("9E", "13F", "6A", "11D", "5C"):
            self.assertEqual(candidate.normalized_channel(channel), channel)

    def test_a_non_string_channel_raises_like_the_frozen_regex(self):
        with self.assertRaises(TypeError):
            candidate.normalized_channel(5)

    def test_the_source_id_is_the_frozen_one(self):
        self.assertEqual(candidate.service_source_id("5C", "0x1234"),
                         "welle:5C:0x1234")


class EndpointContractTests(unittest.TestCase):
    """The frozen local-endpoint allow-list."""

    def test_the_three_fixed_shapes_are_allowed(self):
        for path in ("/channel", "/mux.json", "/slide/0x1234",
                     "/slide/0xABCDEF12"):
            self.assertTrue(candidate.local_endpoint_allowed(path), path)
            self.assertIsNone(candidate.local_endpoint_refusal(path), path)

    def test_a_foreign_or_traversal_path_is_refused(self):
        for path in ("/retune", "/channel/1", "/slide/0x12", "/slide/",
                     "/slide/0x123456789", "/mux.json?x=1", "/", "",
                     "/slide/0X1234", "/SETTINGS", "/../etc/passwd",
                     "/slide/0x1234/extra"):
            self.assertFalse(candidate.local_endpoint_allowed(path), path)
            self.assertEqual(candidate.local_endpoint_refusal(path),
                             candidate.UNSUPPORTED_ENDPOINT_REFUSAL, path)


class MuxContractTests(unittest.TestCase):
    """The frozen mux document decision."""

    def test_a_healthy_mux_yields_the_frozen_result(self):
        payload = mux_payload(
            [service(label="  Radio  5C  ", dls="Song title",
                     dls_time=REAL_TIME, mot_time=REAL_TIME, pty="Pop music",
                     mp3="http://127.0.0.1:7979/stream.mp3")],
            ensemble={"label": "Ensemble  label"})
        mux = candidate.parse_mux(payload, "5C")
        self.assertEqual(mux["receiver"], candidate.RECEIVER_STATEMENT)
        self.assertEqual(mux["channel"], "5C")
        self.assertEqual(mux["frequency_hz"], 178_352_000)
        self.assertEqual(mux["ensemble"], "Ensemble label")
        self.assertTrue(mux["radio_not_retuned"])
        self.assertTrue(mux["not_official_alert"])
        self.assertIn("checked_at", mux)
        row = mux["services"][0]
        self.assertEqual(row["sid"], "0x1234")
        self.assertEqual(row["name"], "Radio 5C")
        self.assertEqual(row["dls"], "Song title")
        self.assertEqual(row["program_type"], "Pop music")
        self.assertTrue(row["audio_advertised"])
        self.assertEqual(len(mux["services"]), 1)

    def test_an_unlabelled_service_gets_the_frozen_fallback(self):
        mux = candidate.parse_mux(mux_payload([service(label={})]), "5C")
        self.assertEqual(mux["services"][0]["name"],
                         candidate.UNLABELLED_SERVICE)

    def test_an_oversized_payload_is_refused(self):
        payload = b" " * (candidate.MUX_LIMIT + 1)
        with self.assertRaises(candidate.DABError) as caught:
            candidate.parse_mux(payload, "5C")
        self.assertEqual(str(caught.exception),
                         candidate.MUX_TOO_LARGE_REFUSAL)

    def test_an_unparsable_or_non_object_payload_is_refused(self):
        for payload, message in (
                (b"not json", candidate.INVALID_JSON_REFUSAL),
                (b"[1, 2]", candidate.INVALID_MUX_REFUSAL),
                (b'"string"', candidate.INVALID_MUX_REFUSAL)):
            with self.assertRaises(candidate.DABError) as caught:
                candidate.parse_mux(payload, "5C")
            self.assertEqual(str(caught.exception), message, payload)

    def test_a_foreign_local_endpoint_is_never_parsed_as_dab(self):
        for software in ("vlc", "", None, {}):
            payload = mux_payload([service()], software=software)
            with self.assertRaises(candidate.DABError) as caught:
                candidate.parse_mux(payload, "5C")
            self.assertEqual(str(caught.exception),
                             candidate.NON_WELLE_REFUSAL, software)

    def test_the_software_prefix_is_case_insensitive(self):
        payload = mux_payload([service()], software="WeLlE-Cli")
        self.assertEqual(len(candidate.parse_mux(payload, "5C")["services"]),
                         1)

    def test_an_excessive_or_malformed_service_list_is_refused(self):
        for services in ("nope", {}, "x" * 3):
            payload = mux_payload(services)
            with self.assertRaises(candidate.DABError) as caught:
                candidate.parse_mux(payload, "5C")
            self.assertEqual(str(caught.exception),
                             candidate.EXCESSIVE_SERVICES_REFUSAL, services)
        payload = mux_payload([service(sid="0x%04x" % index)
                               for index in range(candidate.MAX_SERVICE_RECORDS
                                                   + 1)])
        with self.assertRaises(candidate.DABError) as caught:
            candidate.parse_mux(payload, "5C")
        self.assertEqual(str(caught.exception),
                         candidate.EXCESSIVE_SERVICES_REFUSAL)

    def test_an_unsafe_sid_record_is_skipped_not_guessed(self):
        mux = candidate.parse_mux(
            mux_payload([service(sid="0x12"), service(sid=None),
                         service(sid="1234"), service(sid="0x1234")]), "5C")
        self.assertEqual([row["sid"] for row in mux["services"]], ["0x1234"])

    def test_an_unverified_channel_is_displayed_without_a_frequency(self):
        mux = candidate.parse_mux(mux_payload([service()]), "9E")
        self.assertEqual(mux["channel"], "9E")
        self.assertIsNone(mux["frequency_hz"])


class ArchiveContractTests(unittest.TestCase):
    """The frozen archive plan conditions."""

    def plan(self, services, channel=CHANNEL_NAME, include_images=True):
        mux = candidate.parse_mux(mux_payload(services), channel)
        return candidate.archive_plan(mux, include_images=include_images)

    def test_a_dls_event_requires_both_a_label_and_a_real_time(self):
        plan = self.plan([service(dls="Song", dls_time=REAL_TIME,
                                  mot_time=REAL_TIME)], include_images=False)
        self.assertEqual(plan["imported_dls"], 1)
        event = plan["dls_events"][0]
        self.assertEqual(event["source_id"], "welle:5C:0x1234")
        self.assertEqual(event["title"], candidate.DLS_TITLE)
        self.assertEqual(event["language"], candidate.DLS_LANGUAGE)
        self.assertEqual(event["medium"], candidate.DLS_MEDIUM)
        self.assertEqual(event["frequency_hz"], 178_352_000)
        self.assertEqual(event["provenance"], candidate.DLS_PROVENANCE)
        self.assertEqual(event["received_at"],
                         candidate.decoder_timestamp(REAL_TIME))
        self.assertEqual(plan["mot_slides"], [])

    def test_a_label_without_a_real_time_is_never_archived(self):
        plan = self.plan([service(dls="Song", dls_time=UNIX_UPTIME)],
                         include_images=False)
        self.assertEqual(plan["imported_dls"], 0)
        self.assertEqual(plan["dls_events"], [])

    def test_a_real_time_without_a_label_is_never_archived(self):
        plan = self.plan([service(dls_time=REAL_TIME)], include_images=False)
        self.assertEqual(plan["imported_dls"], 0)

    def test_a_slide_requires_a_real_mot_time(self):
        plan = self.plan([service(dls="Song", dls_time=REAL_TIME,
                                  mot_time=REAL_TIME)])
        self.assertEqual(len(plan["mot_slides"]), 1)
        slide = plan["mot_slides"][0]
        self.assertEqual(slide["endpoint"], "/slide/0x1234")
        self.assertEqual(slide["medium"], candidate.MOT_MEDIUM)
        self.assertEqual(slide["provenance"], candidate.MOT_PROVENANCE)
        self.assertEqual(plan["mot_slide_floor_bytes"],
                         candidate.MIN_SLIDE_BYTES)
        self.assertEqual(plan["mot_slide_fetch_limit"],
                         candidate.SLIDE_FETCH_LIMIT)

    def test_a_slide_without_images_requested_is_not_planned(self):
        plan = self.plan([service(mot_time=REAL_TIME)], include_images=False)
        self.assertEqual(plan["mot_slides"], [])

    def test_an_unverified_channel_is_never_archived(self):
        plan = self.plan([service(dls="Song", dls_time=REAL_TIME,
                                  mot_time=REAL_TIME)], channel="9E")
        self.assertEqual(plan["imported_dls"], 0)
        self.assertEqual(plan["dls_events"], [])
        self.assertEqual(plan["mot_slides"], [])
        self.assertEqual(plan["archive_notice"], candidate.ARCHIVE_NOTICE)

    def test_at_most_the_frozen_services_are_planned(self):
        services = [service(sid="0x%04x" % index, dls="Song %d" % index,
                            dls_time=REAL_TIME, mot_time=REAL_TIME)
                    for index in range(candidate.ARCHIVE_SERVICE_LIMIT + 5)]
        plan = self.plan(services)
        self.assertEqual(plan["imported_dls"],
                         candidate.ARCHIVE_SERVICE_LIMIT)
        self.assertEqual(len(plan["mot_slides"]),
                         candidate.ARCHIVE_SERVICE_LIMIT)

    def test_the_slide_floor_decision(self):
        self.assertTrue(candidate.mot_slide_accepted(b"x" * 40))
        self.assertFalse(candidate.mot_slide_accepted(b"x" * 39))
        self.assertFalse(candidate.mot_slide_accepted(b""))


# ---------------------------------------------------------------------------
# 2. Parity tests: the same synthetic input to frozen blob and candidate.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenMuxParityTests(unittest.TestCase):
    """dab_bridge.parse_mux, document for document."""

    def test_randomized_mux_documents_match_the_frozen_one(self):
        frozen = FROZEN["dab_bridge"]
        rng = random.Random(53)
        channels = ["5C", "11D", "9E", "12A", "5c", "13F", "4C", ""]
        labels = [None, "Radio 5C", "  X \n Y ", "x" * 900, {"label": "N"},
                  {"utf8label": "U"}, {"text": "T"}, {"shortlabel": "S"},
                  {"label": {"text": "Deep"}}, "", {}]
        times = [None, REAL_TIME, UNIX_UPTIME, 0, 1_499_999_999,
                 4_100_000_001, True, str(REAL_TIME)]
        for _ in range(120):
            services = []
            for _ in range(rng.randint(0, 5)):
                services.append(service(
                    sid=rng.choice(["0x1234", "0xabcd", "0x12", None,
                                    "0x123456789", "1234"]),
                    label=rng.choice(labels),
                    dls=rng.choice(labels),
                    dls_time=rng.choice(times),
                    mot_time=rng.choice(times),
                    pty=rng.choice(labels),
                    mp3=rng.choice([None, "http://127.0.0.1:7979/a.mp3",
                                    "", "yes"])))
            channel = rng.choice(channels)
            software = rng.choice(["welle-cli", "WeLlE", "vlc", None, {}])
            payload = mux_payload(services, channel, software)
            # The frozen and candidate DABError classes are distinct types
            # with the same base (RuntimeError), so a refusal is compared by
            # its frozen message.
            try:
                expected = frozen.parse_mux(payload, channel)
            except RuntimeError as exc:
                expected = ("raised", str(exc))
            try:
                found = candidate.parse_mux(payload, channel)
            except RuntimeError as exc:
                found = ("raised", str(exc))
            # `checked_at` is the frozen wall-clock field: compare
            # everything else exactly, and that key's presence.
            if isinstance(expected, dict) and isinstance(found, dict):
                expected = {k: v for k, v in expected.items()
                            if k != "checked_at"}
                found = {k: v for k, v in found.items()
                         if k != "checked_at"}
            self.assertEqual(found, expected, (payload, channel))

    def test_the_private_helpers_match_the_frozen_ones(self):
        frozen = FROZEN["dab_bridge"]
        rng = random.Random(59)
        for _ in range(80):
            value = rng.choice([
                None, 5, 5.0, True, [], {}, "", "  a \n b ", "x" * 900,
                {"utf8label": "U"}, {"label": "L"}, {"text": "T"},
                {"shortlabel": "S"}, {"label": {"text": "Deep"}},
                {"label": 5}, {"label": None}])
            self.assertEqual(candidate.decoder_label(value),
                             frozen._label(value), value)
            sid = rng.choice(["0x1234", "0xABCDEF", "0x12", None, 5, "0X1234",
                              "1234"])
            self.assertEqual(candidate.safe_sid(sid),
                             frozen._safe_sid(sid), sid)
            epoch = rng.choice([REAL_TIME, UNIX_UPTIME, 0, None, True,
                                "1700000000", 1.4e18, -5])
            self.assertEqual(candidate.decoder_timestamp(epoch),
                             frozen._real_timestamp(epoch), epoch)


@skip_unless_frozen
class FrozenRefreshParityTests(unittest.TestCase):
    """DABReader.refresh, executed against synthetic fetchers and a store."""

    def test_the_frozen_refresh_decides_the_same_archive(self):
        services = [
            service(dls="Song A", dls_time=REAL_TIME, mot_time=REAL_TIME),
            service(sid="0x5678", dls="Song B", dls_time=UNIX_UPTIME),
            service(sid="0x9abc", mot_time=REAL_TIME),
            service(sid="0xdef0", dls="Song D", dls_time=REAL_TIME),
        ]
        payload = mux_payload(services)
        slides = {"0x1234": b"x" * 64, "0x9abc": b"y" * 32}

        def fetcher(path, limit):
            if path == "/channel":
                return b"5c"
            if path == "/mux.json":
                return payload
            sid = path.rsplit("/", 1)[-1]
            return slides[sid]

        bridge, calls = recording_reader()
        bridge.fetcher = fetcher
        result = bridge.refresh(include_images=True)
        plan = candidate.archive_plan(
            candidate.parse_mux(payload, "5C"))
        self.assertEqual(result["imported_dls"], plan["imported_dls"])
        # A planned slide is fetched and then skipped when it is shorter
        # than the frozen floor, so the saved count is the passing subset.
        saved = sum(
            1 for slide in plan["mot_slides"]
            if candidate.mot_slide_accepted(
                slides[slide["endpoint"].rsplit("/", 1)[-1]]))
        self.assertEqual(result["saved_mot_images"], saved)
        self.assertEqual(len(calls), len(plan["dls_events"]) + saved)
        for call, event in zip([c for c in calls if c[0] == "import"],
                               plan["dls_events"]):
            self.assertEqual(call[1]["events"][0]["source_id"],
                             event["source_id"])
            self.assertEqual(call[1]["events"][0]["body"], event["body"])
        self.assertEqual(result["saved_mot_images"],
                         sum(1 for slide in plan["mot_slides"]
                             if candidate.mot_slide_accepted(
                                 slides[slide["endpoint"].rsplit("/", 1)[-1]])))
        self.assertNotIn("archive_notice", result)

    def test_the_frozen_refresh_reports_the_unknown_channel_notice(self):
        payload = mux_payload([service(dls="Song", dls_time=REAL_TIME)])

        def fetcher(path, limit):
            if path == "/channel":
                return b"xx"          # normalizes to "XX": no preset
            return payload

        bridge, calls = recording_reader()
        bridge.fetcher = fetcher
        result = bridge.refresh(include_images=True)
        self.assertEqual(result["channel"], "UNKNOWN")
        self.assertIsNone(result["frequency_hz"])
        self.assertEqual(result["imported_dls"], 0)
        self.assertEqual(calls, [])
        self.assertEqual(result["archive_notice"],
                         candidate.ARCHIVE_NOTICE)


@skip_unless_frozen
class FrozenQuoteTests(unittest.TestCase):
    """Every verbatim frozen line the composition claims to mirror."""

    def test_the_quoted_lines_exist_in_their_frozen_blobs(self):
        for name, lines in FROZEN_LINES.items():
            text = frozen_source_of(name)
            for line in lines:
                self.assertIn(line, text, f"{name}: {line!r}")


# ---------------------------------------------------------------------------
# 3. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is invented, fabricated or silently claimed."""

    def test_the_candidate_imports_the_standard_library_only(self):
        allowed = {"__future__", "json", "re", "datetime"}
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
        # The frozen anchors are NAMED in the docstring (as documentation);
        # what matters is that no executable statement reaches them and that
        # the candidate file itself lives in the portable analysis package.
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

    def test_no_network_filesystem_or_database_call_exists(self):
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        # Pure computation only: a bytes decode is text handling, not IO.
        forbidden = {"build_opener", "urlopen", "Request", "system",
                     "popen", "connect", "executescript", "execute",
                     "open", "stat", "expanduser", "home", "mkdir",
                     "write_text", "read_text", "is_file", "glob",
                     "getenv", "environ"}
        called = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(
                    node.func, "id", None)
                if name:
                    called.add(name)
        self.assertFalse(called & forbidden, sorted(called & forbidden))

    def test_an_unknown_channel_never_gets_a_fabricated_frequency(self):
        mux = candidate.parse_mux(mux_payload([service()]), "9E")
        self.assertIsNone(mux["frequency_hz"])
        self.assertNotIn("178352000",
                         str(candidate.archive_plan(mux)))

    def test_an_uptime_clock_is_never_archived_as_a_receive_time(self):
        plan = candidate.archive_plan(candidate.parse_mux(
            mux_payload([service(dls="Song", dls_time=UNIX_UPTIME)]), "5C"))
        self.assertEqual(plan["dls_events"], [])
        self.assertNotIn(str(UNIX_UPTIME),
                         json.dumps(plan, default=str))

    def test_a_short_response_is_never_a_slide(self):
        self.assertFalse(candidate.mot_slide_accepted(b""))
        self.assertFalse(candidate.mot_slide_accepted(b"x" * 39))
        self.assertTrue(candidate.mot_slide_accepted(b"x" * 40))

    def test_no_third_preset_or_background_polling_is_invented(self):
        self.assertEqual(candidate.DAB_HZ, {"5C": 178_352_000,
                                            "11D": 222_064_000})
        for name in dir(candidate):
            self.assertNotIn(name, ("refresh", "poll", "start", "retune",
                                    "post"), name)
            self.assertFalse(name.startswith(("refresh_", "poll_")), name)

    def test_no_retune_or_welle_start_is_reproduced(self):
        self.assertTrue(candidate.RADIO_NOT_RETUNED)
        self.assertEqual(candidate.RECEIVER_STATEMENT,
                         "already_running_welle_cli")


if __name__ == "__main__":
    unittest.main()