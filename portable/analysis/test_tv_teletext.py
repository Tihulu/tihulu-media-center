#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``tv.teletext`` candidate surface.

Synthetic input ONLY: no MPEG-TS stream, no tuner, no ``/dev/dvb``, no
ffmpeg, no ffprobe, no libzvbi, no socket, no ``$XDG_RUNTIME_DIR`` read, no
HOME, no network and no owner data is read, started or required. Pages are
plain integers, packets are plain byte strings, captions and speech are
plain texts and verdicts are plain sentences.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the page gate (``'subtitle'`` or a real
   ``int`` inside 100-899, never a bool/float/string digit), the stream
   selection (only a ``dvb_teletext`` stream of the SAME service, only the
   selected PID, never a fallback), the audit's positive-limit refusal and
   its status/reason sentences, the evidence bounds (five tokens on both
   sides) and the verbatim frozen capability notes.
2. **Parity tests** — the SAME synthetic input is fed to the FROZEN
   baseline blobs (ref ``7821769eb7aed576dd426ec18ffce3696d93a00d``, read
   read-only through a bounded ``git cat-file`` and imported from
   test-owned temp files): ``kaffeine_next/teletext_match.py``
   (``compare_text``, ``TeletextAudit``, ``_tokens``,
   ``_normalize_spoken_lang``) and ``kaffeine_next/subtitle_tracks.py``
   (``TeletextSubtitleDiscovery`` with synthetic PAT/PMT sections,
   ``mpeg_crc32``, ``TeletextTrack``, ``BroadcastAudioTrack``), plus
   ``tv_center/language_codes.py`` (``language_code``); every answer is
   compared exactly with the candidate. The frozen
   ``tv_center/captions.py`` half (``teletext_from_clip`` page gate and
   ``_sub_stream``) cannot be imported here — it shells out to ffprobe and
   imports ``textcenter.compute`` — so it is verified by verbatim quotes
   plus positional guard-order checks, and that limitation is stated
   explicitly instead of being papered over.
3. **Honesty tests** — nothing is invented: an invalid page is never
   widened, an unknown language is never a guessed language, a
   mismatched-language caption is never reported as conflicting, the audit
   never clears its ASR latch on one lucky phrase, the candidate imports
   the standard library only and has no runtime dependency on the
   protected snapshot.

Boundary with CP106: the owner-marker reader anchored at
``source/installed-package/kaffeine_next/captions_overlay.py`` (line 39)
belongs to CP106 and is NOT re-tested here; this surface only quotes the
frozen overlay's capability sentences as documentation. A test below
asserts this module defines no marker-reader of its own, so the anchor
keeps exactly one owner.
"""
from __future__ import annotations

import ast
import atexit
import importlib
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_tv_teletext.py, so the worktree root
# is exactly one directory above this one. It is VERIFIED against git
# below: the frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import tv_teletext as candidate  # noqa: E402

REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_TELETEXT = "source/installed-package/kaffeine_next/teletext_match.py"
FROZEN_TRACKS = "source/installed-package/kaffeine_next/subtitle_tracks.py"
FROZEN_LANG = "source/installed-package/tv_center/language_codes.py"
FROZEN_CAPTIONS = "source/installed-package/tv_center/captions.py"
FROZEN_README = "source/installed-package/kaffeine_next/README.md"
FROZEN_TRANSITIONS = ("source/installed-package/kaffeine_next/"
                      "TV_CAPTION_CHANNEL_TRANSITIONS.md")
FROZEN_PATCH = "source/installed-package/kaffeine_next/patch_upstream.py"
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


def _norm(text):
    """Collapse whitespace so wrapped prose still matches verbatim."""
    return re.sub(r"\s+", " ", text).strip()


_FROZEN = {}


def _frozen():
    """Materialise the frozen Python anchors once, in test-owned temp files.

    The frozen blobs are the parity reference, never a runtime dependency
    of the candidate: they live in a private temp directory that is
    removed when the test process exits. Several analysis test files
    share the whole-suite process, so an already-registered
    ``kaffeine_next``/``tv_center`` package (from another test file's own
    temp directory) is extended with this file's directory instead of
    being replaced — the frozen teletext sources keep their exact
    absolute imports and no other file loses its modules.
    """
    if "mods" in _FROZEN:
        return _FROZEN["mods"]
    root = Path(tempfile.mkdtemp(prefix="tv-teletext-frozen-"))
    atexit.register(shutil.rmtree, str(root), ignore_errors=True)
    for package, files in (("kaffeine_next",
                            (("teletext_match", FROZEN_TELETEXT),
                             ("subtitle_tracks", FROZEN_TRACKS))),
                           ("tv_center",
                            (("language_codes", FROZEN_LANG),))):
        pkg_dir = root / package
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "__init__.py").write_text("")
        for name, blob_path in files:
            (pkg_dir / "{}.py".format(name)).write_bytes(
                _git_bytes(blob_path))
        existing = sys.modules.get(package)
        if existing is not None and hasattr(existing, "__path__"):
            if str(pkg_dir) not in list(existing.__path__):
                existing.__path__.append(str(pkg_dir))
        elif existing is None:
            spec = importlib.util.spec_from_file_location(
                package, pkg_dir / "__init__.py")
            module = importlib.util.module_from_spec(spec)
            module.__path__ = [str(pkg_dir)]
            sys.modules[package] = module
    mods = (importlib.import_module("kaffeine_next.teletext_match"),
            importlib.import_module("kaffeine_next.subtitle_tracks"),
            importlib.import_module("tv_center.language_codes"))
    _FROZEN["mods"] = mods
    return mods


def _crc32(data):
    """The frozen MPEG-2 CRC-32 (poly 0x04c11db7, init 0xffffffff, MSB-first)."""
    r = 0xffffffff
    for b in data:
        r ^= b << 24
        for _ in range(8):
            r = ((r << 1) ^ (0x04c11db7 if r & 0x80000000 else 0)) & 0xffffffff
    return r


def _section(table_id, body):
    """One synthetic PSI section: header + body + correct CRC."""
    body = bytes(body)
    ln = len(body) + 4
    head = bytearray(3) + body
    head[0] = table_id
    head[1] = 0xc0 | ((ln >> 8) & 0x0f)
    head[2] = ln & 0xff
    return bytes(head) + _crc32(bytes(head)).to_bytes(4, "big")


def _packet(pid, payload, pusi=True):
    """One synthetic 188-byte TS packet carrying the section verbatim."""
    p = bytearray(188)
    p[0] = candidate.TS_SYNC_BYTE
    p[1] = (0x40 if pusi else 0) | ((pid >> 8) & 0x1f)
    p[2] = pid & 0xff
    p[3] = 0x10
    p[4] = 0  # pointer_field
    p[5:5 + len(payload)] = payload
    return bytes(p)


def _pat(programs):
    """A synthetic PAT: (service, pmt_pid) entries, single or multiplex."""
    body = struct.pack(">HBBB", 1, 0xc1, 0, 0)
    for service, pmt_pid in programs:
        body += struct.pack(">HH", service, pmt_pid)
    return _section(candidate.PAT_TABLE_ID, body)


def _pmt(service, streams):
    """A synthetic PMT: (pid, stream_type, descriptor) entries."""
    body = struct.pack(">HBBBHH", service, 0xc1, 0, 0, 0x1fff, 0)
    for stream_pid, stream_type, descriptor in streams:
        body += bytes([stream_type, 0xe0 | ((stream_pid >> 8) & 0x1f),
                       stream_pid & 0xff, 0xf0, len(descriptor)])
        body += bytes(descriptor)
    return _section(candidate.PMT_TABLE_ID, body)


def _teletext_descriptor(language, kind, magazine, page_bcd):
    return bytes([candidate.TELETEXT_DESCRIPTOR_TAG, 5]) + (
        language.encode("ascii") if isinstance(language, str)
        else bytes(language)) + bytes([(kind << 3) | magazine, page_bcd])


def _bcd(page):
    return ((page // 10 % 10) << 4) | (page % 10)


def _offer_both(packets, preferred=None):
    """Drive the SAME synthetic packets through frozen and candidate."""
    frozen_tt, frozen_st, _ = _frozen()
    a = frozen_st.TeletextSubtitleDiscovery()
    b = candidate.TeletextSubtitleDiscovery()
    for chunk in packets:
        if isinstance(chunk, tuple):
            ra = a.offer(chunk[0], preferred_service_id=preferred)
            rb = b.offer(chunk[0], preferred_service_id=preferred)
        else:
            ra = a.offer(chunk)
            rb = b.offer(chunk)
        if ra != rb:
            return a, b, False
    return a, b, True


class WorktreeAnchorTests(unittest.TestCase):
    """The frozen blobs must come from THIS worktree, nothing else."""

    def test_blob_is_reachable_and_bounded(self):
        text = _git_text(FROZEN_TELETEXT)
        self.assertIn("Continuous, bounded DVB Teletext", text)
        self.assertIn("def compare_text", text)
        self.assertIn("class TeletextAudit", text)

    def test_track_blob_is_reachable(self):
        text = _git_text(FROZEN_TRACKS)
        self.assertIn("class TeletextSubtitleDiscovery", text)
        self.assertIn("def mpeg_crc32", text)
        self.assertIn("PAT/PMT CRC, lengths,", text)


class TeletextPageGateTests(unittest.TestCase):
    """The frozen page gate: 'subtitle' or a real int in 100-899."""

    def test_subtitle_selector_is_accepted(self):
        self.assertIs(candidate.teletext_page_allowed(
            candidate.TELETEXT_SUBTITLE_SELECTOR), True)

    def test_window_bounds_are_inclusive(self):
        self.assertIs(candidate.teletext_page_allowed(100), True)
        self.assertIs(candidate.teletext_page_allowed(899), True)
        self.assertIs(candidate.teletext_page_allowed(150), True)

    def test_out_of_window_pages_are_refused(self):
        self.assertIs(candidate.teletext_page_allowed(99), False)
        self.assertIs(candidate.teletext_page_allowed(900), False)
        self.assertIs(candidate.teletext_page_allowed(0), False)
        self.assertIs(candidate.teletext_page_allowed(1000), False)

    def test_lookalike_pages_are_never_widened(self):
        # A bool is an int in Python; the frozen gate refuses it anyway.
        self.assertIs(candidate.teletext_page_allowed(True), False)
        self.assertIs(candidate.teletext_page_allowed(False), False)
        self.assertIs(candidate.teletext_page_allowed(None), False)
        self.assertIs(candidate.teletext_page_allowed("150"), False)
        self.assertIs(candidate.teletext_page_allowed("subtitle "), False)
        self.assertIs(candidate.teletext_page_allowed(150.0), False)

    def test_refusal_sentence_is_the_frozen_one(self):
        self.assertEqual(candidate.TELETEXT_PAGE_REFUSAL,
                         "Teletext page must be 100-899 or 'subtitle'")
        # The frozen source carries the same sentence verbatim.
        self.assertIn(candidate.TELETEXT_PAGE_REFUSAL,
                      _git_text(FROZEN_CAPTIONS))


class TeletextStreamIndexTests(unittest.TestCase):
    """The frozen stream decision: same service, selected PID, no fallback."""

    def test_first_dvb_teletext_stream_is_selected(self):
        streams = [{"index": 0, "codec_name": "h264"},
                   {"index": 3, "codec_name": "dvb_teletext",
                    "id": "0x0101"}]
        self.assertEqual(candidate.teletext_stream_index(streams), 3)

    def test_non_teletext_service_has_no_stream(self):
        streams = [{"index": 0, "codec_name": "h264"},
                   {"index": 1, "codec_name": "aac"}]
        self.assertIsNone(candidate.teletext_stream_index(streams))
        self.assertIsNone(candidate.teletext_stream_index([]))

    def test_selected_pid_wins(self):
        streams = [{"index": 1, "codec_name": "dvb_teletext",
                    "id": "0x0101"},
                   {"index": 5, "codec_name": "dvb_teletext",
                    "id": "0x013f"}]
        self.assertEqual(candidate.teletext_stream_index(streams, 0x013f), 5)

    def test_unparsable_stream_id_is_skipped(self):
        streams = [{"index": 1, "codec_name": "dvb_teletext", "id": "abc"},
                   {"index": 2, "codec_name": "dvb_teletext",
                    "id": "0x0101"}]
        self.assertEqual(candidate.teletext_stream_index(streams, 257), 2)

    def test_no_pid_match_never_falls_back(self):
        streams = [{"index": 1, "codec_name": "dvb_teletext",
                    "id": "0x0101"},
                   {"index": 5, "codec_name": "dvb_teletext",
                    "id": "0x013f"}]
        # The operator selected a PID that is absent: the answer is None,
        # never the other language's teletext stream.
        self.assertIsNone(candidate.teletext_stream_index(streams, 0x0200))

    def test_frozen_guard_order(self):
        text = _git_text(FROZEN_CAPTIONS)
        body = text[text.index("def _sub_stream"):]
        self.assertIn("# Never fall back to another language/PID "
                      "after a user's selection.", body)
        self.assertLess(body.index("for stream in streams"),
                        body.index("Never fall back"))
        self.assertIn('stream.get("codec_name") != "dvb_teletext"', body)


class TeletextAuditContractTests(unittest.TestCase):
    """Audit limits, initial state and the frozen status sentences."""

    def test_defaults_are_positive(self):
        self.assertGreaterEqual(candidate.DEFAULT_MAXIMUM, 1)
        self.assertGreaterEqual(candidate.DEFAULT_REQUIRED_CONFLICTS, 1)
        self.assertGreaterEqual(candidate.DEFAULT_PROBE_INTERVAL, 1)
        self.assertGreaterEqual(candidate.DEFAULT_REQUIRED_RECOVERIES, 1)

    def test_non_positive_limits_are_refused(self):
        for kwargs in ({"maximum": 0}, {"maximum": -1},
                       {"required_conflicts": 0},
                       {"probe_interval": 0},
                       {"required_recoveries": 0}):
            with self.assertRaises(ValueError) as ctx:
                candidate.TeletextAudit(**kwargs)
            self.assertEqual(str(ctx.exception),
                             candidate.AUDIT_LIMITS_REFUSAL)
        self.assertEqual(candidate.AUDIT_LIMITS_REFUSAL,
                         "Teletext audit limits must be positive")

    def test_initial_state_waits_for_speech(self):
        audit = candidate.TeletextAudit()
        self.assertEqual(audit.status, candidate.STATUS_CHECKING)
        self.assertEqual(audit.last_reason, candidate.REASON_WAITING)
        self.assertEqual(audit.last_verdict, candidate.VERDICT_UNKNOWN)
        self.assertFalse(audit.prefer_asr)
        self.assertTrue(audit.needs_probe())

    def test_status_sentences_are_the_frozen_ones(self):
        self.assertEqual(candidate.STATUS_CHECKING, "TELETEXT · CHECKING")
        self.assertEqual(candidate.STATUS_SYNCED, "TELETEXT · SYNCED")
        self.assertEqual(candidate.STATUS_DELAY_CHECK, "TELETEXT · DELAY CHECK")
        self.assertEqual(candidate.STATUS_MISMATCH, "TELETEXT · MISMATCH")
        self.assertEqual(candidate.STATUS_ASR_FALLBACK,
                         "WHISPER · AUTO FALLBACK")
        frozen = _git_text(FROZEN_TELETEXT)
        for sentence in ("TELETEXT · CHECKING", "TELETEXT · SYNCED",
                         "TELETEXT · DELAY CHECK", "TELETEXT · MISMATCH",
                         "WHISPER · AUTO FALLBACK"):
            self.assertIn(sentence, frozen)

    def test_verdict_and_outcome_vocabulary(self):
        self.assertEqual(candidate.VERDICT_MATCHING, "matching")
        self.assertEqual(candidate.VERDICT_CONFLICTING, "conflicting")
        self.assertEqual(candidate.VERDICT_UNKNOWN, "unknown")
        self.assertEqual(candidate.VERDICT_DELAYED, "delayed")
        self.assertEqual(candidate.VERDICT_MISSING, "missing")
        self.assertEqual(candidate.OUTCOME_SWITCHED, "switched")
        self.assertEqual(candidate.OUTCOME_RECOVERED, "recovered")

    def test_evidence_bounds_are_frozen(self):
        self.assertEqual(candidate.MAX_SPEECH_TOKENS, 120)
        self.assertEqual(candidate.MIN_TEXT_TOKENS, 5)
        self.assertEqual(candidate.CONFLICT_CONTENT_WORDS, 3)
        self.assertEqual(candidate.REMEMBERED_CLIPS, 3)
        self.assertEqual(candidate.REMEMBERED_TEXT_CHARS, 2500)

    def test_thresholds_are_ordered(self):
        self.assertGreater(candidate.SIMILARITY_MATCH_MIN,
                           candidate.SIMILARITY_CONFLICT_MAX)
        self.assertGreater(candidate.LEXICAL_MATCH_MIN,
                           candidate.LEXICAL_CONFLICT_MAX)
        self.assertLessEqual(candidate.COMMON_MATCH_MIN,
                             candidate.LEXICAL_MATCH_MIN)


class FrozenCapabilityNoteTests(unittest.TestCase):
    """Every quoted capability sentence must exist in the frozen blob."""

    def test_readme_notes(self):
        readme = _norm(_git_text(FROZEN_README))
        for note in (candidate.BUILT_IN_TELETEXT_NOTE,
                     candidate.ONE_INTERFACE_NOTE,
                     candidate.CAPTION_AND_TELETEXT_NOTE,
                     candidate.TELETEXT_DESCRIPTOR_NOTE,
                     candidate.TELETEXT_REMAINS_READABLE_NOTE):
            self.assertIn(_norm(note), readme)

    def test_patch_notes(self):
        patch = _norm(_git_text(FROZEN_PATCH))
        for note in (candidate.OWNED_BY_ORIGINAL_PROVIDERS_NOTE,
                     candidate.KAFFEINE_OWNS_TELETEXT_NOTE,
                     candidate.CAPTION_MENU_LABEL,
                     candidate.CAPTION_SOCKET_NOTE):
            self.assertIn(_norm(note), patch)
        # The reversion sentence is NOT a patch_upstream quote; it lives
        # in the transitions document and is asserted there instead.
        self.assertNotIn(_norm(candidate.PAGE_REVERTS_NOTE), patch)

    def test_transition_notes(self):
        transitions = _norm(_git_text(FROZEN_TRANSITIONS))
        for note in (candidate.PAGE_REVERTS_NOTE,
                     candidate.VERIFICATION_NOTE):
            self.assertIn(_norm(note), transitions)

    def test_page_gate_sentence_position(self):
        text = _git_text(FROZEN_CAPTIONS)
        body = text[text.index("def teletext_from_clip"):]
        self.assertIn('if page != "subtitle" and (type(page) is not int '
                      'or not 100 <= page <= 899):', body)
        # The page gate refuses BEFORE any capture is probed.
        self.assertLess(body.index('raise ValueError("Teletext page'),
                        body.index("_sub_stream(path"))


class LanguageValidatorParityTests(unittest.TestCase):
    """The transcribed ``language_code`` follows the frozen validator."""

    def test_valid_codes_match(self):
        _, _, frozen_lang = _frozen()
        for code in ("de", "deu", "DE", "DEU", "de ", " fr", "tur",
                     "zh", "ja"):
            self.assertEqual(candidate.language_code(code),
                             frozen_lang.language_code(code), code)

    def test_alias_table_matches(self):
        _, _, frozen_lang = _frozen()
        for code in list(candidate.LANGUAGE_ALIASES)[:20]:
            self.assertEqual(candidate.language_code(code),
                             frozen_lang.language_code(code), code)

    def test_invalid_codes_refuse_like_the_frozen_one(self):
        _, _, frozen_lang = _frozen()
        for code in ("zz", "x", "d", "eng_Latn", "e1", "de1", "", "  ",
                     "de-", "-de"):
            try:
                expected = frozen_lang.language_code(code)
            except ValueError:
                expected = "ValueError"
            try:
                got = candidate.language_code(code)
            except ValueError:
                got = "ValueError"
            self.assertEqual(got, expected, code)
        for bad in (None, 5, True, 1.5, [], {}):
            with self.assertRaises(ValueError):
                candidate.language_code(bad)


class SpeechTokenParityTests(unittest.TestCase):
    """The bounded tokenizer follows the frozen ``_tokens`` exactly."""

    def test_fixed_cases(self):
        frozen_tt, _, _ = _frozen()
        self.assertEqual(candidate.speech_tokens(None),
                         frozen_tt._tokens(None))
        self.assertEqual(candidate.speech_tokens("Das Wetter, morgen!"),
                         frozen_tt._tokens("Das Wetter, morgen!"))
        self.assertEqual(
            candidate.speech_tokens("ÉCOLE №5 caf\u00e9"),
            frozen_tt._tokens("ÉCOLE №5 caf\u00e9"))

    def test_randomized_parity(self):
        frozen_tt, _, _ = _frozen()
        rng = random.Random(21)
        words = ["Wetter", "morgen,", "sonnig!", "und", "die", "Region",
                 "caf\u00e9", "na\u00efve", "№5", "3", "x", "\u00fcber",
                 "Fu\u00dfball", "Bundesliga"]
        for _ in range(200):
            text = " ".join(rng.choice(words)
                            for _ in range(rng.randint(0, 40)))
            self.assertEqual(candidate.speech_tokens(text),
                             frozen_tt._tokens(text), text)

    def test_token_cap_is_bounded(self):
        long_text = " ".join(["wort"] * 400)
        self.assertLessEqual(len(candidate.speech_tokens(long_text)),
                             candidate.MAX_SPEECH_TOKENS)


class SpokenLanguageParityTests(unittest.TestCase):
    """The language gate treats ISO3, ISO2 and script tags as one."""

    def test_fixed_cases(self):
        frozen_tt, _, _ = _frozen()
        for value in ("deu", "de", "ger", "deu_Latn", "DEU ", "auto",
                      "und", "eng", None, 5, "zz"):
            self.assertEqual(candidate.spoken_language_code(value),
                             frozen_tt._normalize_spoken_lang(value),
                             repr(value))

    def test_randomized_parity(self):
        frozen_tt, _, _ = _frozen()
        rng = random.Random(22)
        pool = ["deu", "de", "ger", "deu_Latn", "tur", "tr", "eng", "en",
                "auto", "und", "zz", "", " ", "DEU", "de_u", "fra", "fr"]
        for _ in range(150):
            value = rng.choice(pool)
            self.assertEqual(candidate.spoken_language_code(value),
                             frozen_tt._normalize_spoken_lang(value),
                             repr(value))


class CompareTextContractTests(unittest.TestCase):
    """The verdict decision on synthetic captions and speech."""

    def test_identical_text_matches(self):
        self.assertEqual(
            candidate.compare_text("Wetter morgen sonnig und warm",
                                   "Wetter morgen sonnig und warm",
                                   "deu", "de"),
            candidate.VERDICT_MATCHING)

    def test_same_language_no_overlap_conflicts(self):
        self.assertEqual(
            candidate.compare_text(
                "Wetter morgen sonnig und warm in der Region",
                "Bundesliga Ergebnisse vom Wochenende im Sueden",
                "deu", "de"),
            candidate.VERDICT_CONFLICTING)

    def test_different_language_is_unknown_not_conflicting(self):
        # A translated caption set is never reported as a broadcaster error.
        self.assertEqual(
            candidate.compare_text("The weather tomorrow is sunny",
                                   "Wetter morgen sonnig und warm",
                                   "eng", "de"),
            candidate.VERDICT_UNKNOWN)

    def test_absent_language_is_unknown(self):
        for spoken in ("deu", "de"):
            self.assertEqual(
                candidate.compare_text("Wetter morgen sonnig und warm",
                                       "Wetter morgen sonnig und warm",
                                       spoken, "auto"),
                candidate.VERDICT_UNKNOWN)
            self.assertEqual(
                candidate.compare_text("Wetter morgen sonnig und warm",
                                       "Wetter morgen sonnig und warm",
                                       spoken, "und"),
                candidate.VERDICT_UNKNOWN)

    def test_too_little_text_is_unknown(self):
        self.assertEqual(
            candidate.compare_text("Es regnet", "Es schneit",
                                   "deu", "de"),
            candidate.VERDICT_UNKNOWN)
        self.assertEqual(
            candidate.compare_text("", "Wetter morgen sonnig und warm",
                                   "deu", "de"),
            candidate.VERDICT_UNKNOWN)

    def test_connector_words_alone_cannot_match(self):
        # Two DIFFERENT connector-only lines share no content word, so the
        # lexical evidence path can never call them the same broadcast.
        self.assertEqual(
            candidate.compare_text("und der die das mit von aus fuer im",
                                   "in am an zum zur fuer ist sind war und",
                                   "deu", "de"),
            candidate.VERDICT_UNKNOWN)


class CompareTextParityTests(unittest.TestCase):
    """The same synthetic evidence produces the same frozen verdict."""

    GERMAN = ("wetter morgen sonnig warm region bundesliga ergebnisse "
              "wochenende fussball tabelle sueden nordsee berge schnee "
              "regen wind wolken hier dort heute nacht").split()

    def test_fixed_cases(self):
        frozen_tt, _, _ = _frozen()
        cases = [
            ("Wetter morgen sonnig und warm",
             "Wetter morgen sonnig und warm", "deu", "de"),
            ("Wetter morgen sonnig und warm in der Region",
             "Bundesliga Ergebnisse vom Wochenende im Sueden", "deu", "de"),
            ("Fussball Bundesliga Tabelle Ergebnisse Sueden",
             "Tabelle Sueden Bundesliga Fussball Ergebnisse", "deu", "de"),
            ("The weather tomorrow is sunny and warm",
             "Wetter morgen sonnig und warm", "eng", "de"),
            ("", "Wetter morgen sonnig und warm", "deu", "de"),
            ("Es regnet", "Es schneit heute", "deu", "de"),
        ]
        for teletext, spoken, src, speech in cases:
            self.assertEqual(candidate.compare_text(teletext, spoken,
                                                    src, speech),
                             frozen_tt.compare_text(teletext, spoken,
                                                    src, speech),
                             (teletext, spoken, src, speech))

    def test_randomized_parity(self):
        frozen_tt, _, _ = _frozen()
        rng = random.Random(23)
        langs = ["deu", "de", "ger", "en", "eng", "fr", "tur", "tr", None,
                 "auto", "deu_Latn", "zz"]
        for _ in range(250):
            a = " ".join(rng.choice(self.GERMAN)
                         for _ in range(rng.randint(0, 12)))
            b = " ".join(rng.choice(self.GERMAN)
                         for _ in range(rng.randint(0, 12)))
            src = rng.choice(langs)
            speech = rng.choice(langs)
            self.assertEqual(candidate.compare_text(a, b, src, speech),
                             frozen_tt.compare_text(a, b, src, speech),
                             (a, b, src, speech))


class TeletextAuditParityTests(unittest.TestCase):
    """The hysteretic audit follows the frozen one clip for clip."""

    def _run(self, frozen_audit, cand_audit, steps):
        for step in steps:
            action = step[0]
            if action == "clip":
                frozen_audit.mark_clip()
                cand_audit.mark_clip()
            elif action == "missing":
                self.assertEqual(frozen_audit.missing(),
                                 cand_audit.missing())
            elif action == "observe":
                _, teletext, spoken, src, speech = step
                self.assertEqual(frozen_audit.observe(teletext, spoken,
                                                      src, speech),
                                 cand_audit.observe(teletext, spoken,
                                                    src, speech))
            elif action == "reset":
                frozen_audit.reset()
                cand_audit.reset()
            self.assertEqual(frozen_audit.status, cand_audit.status)
            self.assertEqual(frozen_audit.last_reason,
                             cand_audit.last_reason)
            self.assertEqual(frozen_audit.last_verdict,
                             cand_audit.last_verdict)
            self.assertEqual(frozen_audit.prefer_asr,
                             cand_audit.prefer_asr)
            self.assertEqual(frozen_audit.conflicts, cand_audit.conflicts)
            self.assertEqual(frozen_audit.delayed_count,
                             cand_audit.delayed_count)
            self.assertEqual(frozen_audit.attempts, cand_audit.attempts)
            self.assertEqual(frozen_audit.clips, cand_audit.clips)
            self.assertEqual(frozen_audit.recoveries,
                             cand_audit.recoveries)
            self.assertEqual(frozen_audit.needs_probe(),
                             cand_audit.needs_probe())

    def test_confirmed_match_syncs(self):
        frozen_tt, _, _ = _frozen()
        a = frozen_tt.TeletextAudit()
        b = candidate.TeletextAudit()
        self._run(a, b, [
            ("clip",),
            ("observe", "Wetter morgen sonnig und warm",
             "Wetter morgen sonnig und warm", "deu", "de"),
        ])
        self.assertEqual(b.status, candidate.STATUS_SYNCED)
        self.assertEqual(b.last_reason, candidate.REASON_SYNCED)

    def test_repeated_mismatch_switches_to_asr(self):
        frozen_tt, _, _ = _frozen()
        a = frozen_tt.TeletextAudit(required_conflicts=2)
        b = candidate.TeletextAudit(required_conflicts=2)
        steps = []
        for _ in range(2):
            steps.append(("clip",))
            steps.append(("observe",
                          "Wetter morgen sonnig und warm in der Region",
                          "Bundesliga Ergebnisse vom Wochenende im Sueden",
                          "deu", "de"))
        self._run(a, b, steps)
        self.assertTrue(b.prefer_asr)
        self.assertEqual(b.status, candidate.STATUS_ASR_FALLBACK)
        self.assertEqual(b.last_reason, candidate.REASON_REQUESTED_MISMATCH)

    def test_delayed_chain_switches_without_pts_claim(self):
        # Speech and Teletext one capture apart: the current pair
        # conflicts, but the current Teletext line matches the PRIOR
        # speech, which is the frozen one-capture lag evidence.
        frozen_tt, _, _ = _frozen()
        a = frozen_tt.TeletextAudit(required_conflicts=2)
        b = candidate.TeletextAudit(required_conflicts=2)
        speech = "Wetter morgen sonnig und warm in der Region"
        captions = "Fussball Bundesliga Tabelle Ergebnisse Sueden heute"
        # Each clip's Teletext equals the PREVIOUS clip's speech: one
        # capture of lag. The pair conflicts, the neighbour matches, so
        # the frozen answer is ``delayed`` — and repeated delay without a
        # measured PTS correction ends in the ASR fallback sentence.
        steps = []
        for index in range(3):
            teletext = captions if index % 2 == 0 else speech
            spoken = speech if index % 2 == 0 else captions
            steps.append(("clip",))
            steps.append(("observe", teletext, spoken, "deu", "de"))
        self._run(a, b, steps)
        self.assertEqual(b.status, candidate.STATUS_ASR_FALLBACK)
        self.assertEqual(b.last_reason,
                         candidate.REASON_PTS_UNCALIBRATED)
        self.assertIn("no reliable measured PTS",
                      candidate.REASON_PTS_UNCALIBRATED)

    def test_missing_text_falls_back(self):
        frozen_tt, _, _ = _frozen()
        a = frozen_tt.TeletextAudit()
        b = candidate.TeletextAudit()
        self._run(a, b, [("clip",), ("missing",)])
        self.assertEqual(b.status, candidate.STATUS_ASR_FALLBACK)
        self.assertEqual(b.last_reason, candidate.REASON_NO_TEXT)

    def test_recovery_needs_two_verified_matches(self):
        frozen_tt, _, _ = _frozen()
        a = frozen_tt.TeletextAudit()
        b = candidate.TeletextAudit()
        matching = ("observe", "Wetter morgen sonnig und warm",
                    "Wetter morgen sonnig und warm", "deu", "de")
        self._run(a, b, [
            ("clip",), ("missing",), ("clip",), matching,
        ])
        # One lucky matching phrase never clears the ASR latch.
        self.assertTrue(b.prefer_asr)
        self.assertEqual(b.status, candidate.STATUS_ASR_FALLBACK)
        self._run(a, b, [("clip",), matching])
        self.assertFalse(b.prefer_asr)
        self.assertEqual(b.last_reason, candidate.REASON_RECOVERED)
        self.assertEqual(b.status, candidate.STATUS_SYNCED)

    def test_randomized_sequence_parity(self):
        frozen_tt, _, _ = _frozen()
        rng = random.Random(24)
        texts = ["Wetter morgen sonnig und warm",
                 "Fussball Bundesliga Ergebnisse Sueden", "", "Kurz",
                 "Tabelle Sueden Bundesliga Fussball Ergebnisse",
                 "Regen und Schnee morgen in Berlin",
                 "Die Sonne scheint heute ueber der Region"]
        langs = ["deu", "de", "ger", "en", None, "auto"]
        for _ in range(40):
            a = frozen_tt.TeletextAudit()
            b = candidate.TeletextAudit()
            steps = []
            for _ in range(rng.randint(1, 10)):
                roll = rng.random()
                if roll < 0.25:
                    steps.append(("clip",))
                elif roll < 0.35:
                    steps.append(("missing",))
                elif roll < 0.42:
                    steps.append(("reset",))
                else:
                    steps.append(("observe", rng.choice(texts),
                                  rng.choice(texts), rng.choice(langs),
                                  rng.choice(langs)))
            self._run(a, b, steps)


class CrcParityTests(unittest.TestCase):
    """The frozen CRC-32/MPEG-2 arithmetic, referenced exactly."""

    def test_check_value(self):
        self.assertEqual(candidate.mpeg_crc32(b"123456789"), 0x0376e6e7)

    def test_randomized_parity(self):
        _, frozen_st, _ = _frozen()
        rng = random.Random(25)
        for _ in range(120):
            data = bytes(rng.randrange(256)
                         for _ in range(rng.randint(0, 64)))
            self.assertEqual(candidate.mpeg_crc32(data),
                             frozen_st.mpeg_crc32(data), data)
        self.assertEqual(candidate.mpeg_crc32(b""),
                         frozen_st.mpeg_crc32(b""))


class DiscoveryParityTests(unittest.TestCase):
    """PAT/PMT discovery follows the frozen tables exactly."""

    def test_single_program_pat_selects_the_service(self):
        a, b, ok = _offer_both([_packet(0, _pat([(100, 200)]))],
                               preferred=100)
        self.assertTrue(ok)
        self.assertEqual(a.service_id, 100)
        self.assertEqual(a.pmt_pid, 200)
        self.assertEqual((b.service_id, b.pmt_pid), (100, 200))

    def test_multiplex_without_preference_never_guesses(self):
        a, b, ok = _offer_both([_packet(0, _pat([(100, 200), (101, 201)]))])
        self.assertTrue(ok)
        self.assertIsNone(a.service_id)
        self.assertEqual((a.service_id, a.pmt_pid),
                         (b.service_id, b.pmt_pid))

    def test_teletext_subtitle_descriptor_becomes_a_track(self):
        desc = _teletext_descriptor("deu", 5, 1, _bcd(150))
        a, b, ok = _offer_both([
            (_packet(0, _pat([(100, 200)])), 100),
            _packet(200, _pmt(100, [(0x0101, 0x06, desc)])),
        ], preferred=100)
        self.assertTrue(ok)
        self.assertEqual(a.snapshot(), b.snapshot())
        self.assertEqual(len(a.tracks), 1)
        track = a.tracks[0]
        self.assertEqual(track.pid, 0x0101)
        self.assertEqual(track.page, 150)
        self.assertEqual(track.language, "deu")
        self.assertTrue(track.hearing_impaired)
        self.assertEqual(a.snapshot()[0]["label"],
                         "DEU · Teletext 150 · PID 257 · "
                         "hearing impaired")

    def test_plain_subtitle_kind_two_is_not_hearing_impaired(self):
        desc = _teletext_descriptor("eng", 2, 1, _bcd(100))
        a, b, ok = _offer_both([
            (_packet(0, _pat([(100, 200)])), 100),
            _packet(200, _pmt(100, [(0x0101, 0x06, desc)])),
        ], preferred=100)
        self.assertTrue(ok)
        self.assertEqual(a.snapshot(), b.snapshot())
        self.assertFalse(a.tracks[0].hearing_impaired)
        self.assertEqual(a.tracks[0].page, 100)

    def test_news_page_is_never_offered_as_speech(self):
        desc = _teletext_descriptor("deu", 3, 1, _bcd(150))
        a, b, ok = _offer_both([
            (_packet(0, _pat([(100, 200)])), 100),
            _packet(200, _pmt(100, [(0x0101, 0x06, desc)])),
        ], preferred=100)
        self.assertTrue(ok)
        self.assertEqual(a.snapshot(), b.snapshot())
        self.assertEqual(a.tracks, ())

    def test_out_of_window_page_is_refused(self):
        for page in (99, 900, 1000, 0):
            bcd = ((page // 10 % 10) << 4) | (page % 10)
            desc = _teletext_descriptor("deu", 2, 8, bcd)
            a, b, ok = _offer_both([
                (_packet(0, _pat([(100, 200)])), 100),
                _packet(200, _pmt(100, [(0x0101, 0x06, desc)])),
            ], preferred=100)
            self.assertTrue(ok, page)
            self.assertEqual(a.snapshot(), b.snapshot())
            self.assertEqual(a.tracks, (), page)

    def test_corrupted_crc_is_dropped(self):
        good = _packet(0, _pat([(100, 200)]))
        broken = bytearray(good)
        broken[10] ^= 0xff
        a, b, ok = _offer_both([(bytes(broken), 100)], preferred=100)
        self.assertTrue(ok)
        self.assertIsNone(a.service_id)
        self.assertEqual(a.service_id, b.service_id)

    def test_audio_language_descriptor_tracks_audio(self):
        # A DVB private stream (0x06) carrying an AC-3 descriptor is
        # advertised as audio, never mistaken for a teletext page; an
        # ISO 639 language descriptor with audio_type 3 marks it as
        # intended for visually impaired listeners.
        desc = _teletext_descriptor("deu", 2, 1, _bcd(150))
        ac3 = bytes([0x6a, 0x01, 0x00])
        audio_lang = bytes([0x0a, 0x04]) + b"deu" + b"\x03"
        a, b, ok = _offer_both([
            (_packet(0, _pat([(100, 200)])), 100),
            _packet(200, _pmt(100, [(0x0101, 0x06, desc),
                                    (0x0102, 0x06, ac3 + audio_lang),
                                    (0x0103, 0x04, audio_lang)])),
        ], preferred=100)
        self.assertTrue(ok)
        self.assertEqual(a.snapshot(), b.snapshot())
        self.assertEqual(a.snapshot_audio(), b.snapshot_audio())
        self.assertEqual([t.language for t in a.audio_tracks],
                         ["deu", "deu"])
        self.assertTrue(all(t.visual_impaired
                            for t in a.audio_tracks))
        # Sorted by (language, visual_impaired, pid): the AC-3 private
        # stream comes first, the plain audio stream second.
        self.assertEqual([t.pid for t in a.audio_tracks],
                         [0x0102, 0x0103])
        # The teletext track itself stays exactly one page.
        self.assertEqual(len(a.tracks), 1)

    def test_oversized_section_buffer_is_bounded(self):
        frozen_tt, frozen_st, _ = _frozen()
        filler = b"\xff" * 5000
        a, b, ok = _offer_both([_packet(200, filler)])
        self.assertTrue(ok)
        self.assertEqual(len(a._buffers.get(200, b"")), 0)
        self.assertEqual(a._buffers.keys(), b._buffers.keys())

    def test_randomized_table_parity(self):
        rng = random.Random(26)
        langs = [b"deu", b"eng", b"tur", b"fra"]
        pages = [150, 899, 100, 888, 201, 99, 999]
        for _ in range(60):
            programs = [(100 + t, 200 + t)
                        for t in range(rng.randint(1, 3))]
            streams = []
            for index in range(rng.randint(0, 3)):
                kind = rng.choice([2, 3, 5, 7, 0, 1])
                magazine = rng.choice([1, 8, 2])
                page = rng.choice(pages)
                streams.append((0x0101 + index, 0x06,
                                _teletext_descriptor(
                                    rng.choice(langs), kind, magazine,
                                    _bcd(page))))
            packets = [(_packet(0, _pat(programs)), 100)]
            if programs:
                packets.append(_packet(programs[0][1],
                                       _pmt(programs[0][0], streams)))
            a, b, ok = _offer_both(packets, preferred=100)
            self.assertTrue(ok)
            self.assertEqual(a.snapshot(), b.snapshot())
            self.assertEqual(a.snapshot_audio(), b.snapshot_audio())
            self.assertEqual([t.as_dict() for t in a.tracks],
                             [t.as_dict() for t in b.tracks])

    def test_track_and_audio_shapes_match(self):
        _, frozen_st, _ = _frozen()
        frozen_track = frozen_st.TeletextTrack(257, 150, "deu", True)
        cand_track = candidate.TeletextTrack(257, 150, "deu", True)
        self.assertEqual(frozen_track.as_dict(), cand_track.as_dict())
        self.assertEqual(frozen_track.display, cand_track.display)
        self.assertEqual(cand_track.display,
                         "DEU · Teletext 150 · PID 257 · "
                         "hearing impaired")
        frozen_audio = frozen_st.BroadcastAudioTrack(258, "deu", True)
        cand_audio = candidate.BroadcastAudioTrack(258, "deu", True)
        self.assertEqual(frozen_audio.as_dict(), cand_audio.as_dict())
        self.assertEqual(cand_audio.as_dict()["label"],
                         "DEU · Audio PID 258 · audio description")


class HonestyTests(unittest.TestCase):
    """Nothing invented, no snapshot dependency, no CP106 duplication."""

    def test_candidate_imports_stdlib_only(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        allowed = {"__future__", "collections", "dataclasses", "difflib",
                   "re", "unicodedata"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertIn(alias.name.split(".")[0], allowed,
                                  alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertIn((node.module or "").split(".")[0], allowed,
                              node.module)

    def test_candidate_has_no_runtime_snapshot_dependency(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module or "")
        for name in imported:
            self.assertNotIn("kaffeine_next", name)
            self.assertNotIn("tv_center", name)
            self.assertNotIn("installed", name)
        # No process, device, socket or file access anywhere in the module:
        # the decision surface never touches the machine. Docstrings may
        # name the frozen tools; the AST must not call them.
        forbidden_calls = {"subprocess", "os.system", "os.popen",
                           "os.exec", "open", "exec", "eval",
                           "socket", "pty"}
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

    def test_test_file_imports_stdlib_only(self):
        tree = ast.parse(Path(__file__).read_text())
        allowed = {"__future__", "ast", "atexit", "importlib", "random",
                   "re", "shutil", "struct", "subprocess", "sys",
                   "tempfile", "unittest", "pathlib", "tv_teletext"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertIn(alias.name.split(".")[0], allowed,
                                  alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertIn((node.module or "").split(".")[0], allowed,
                              node.module)

    def test_no_owner_marker_reader_is_duplicated(self):
        # CP106 owns the captions_overlay.py owner-marker reader; this
        # surface must not define a second one for the same anchor.
        marker_names = [name for name in dir(candidate)
                        if "marker" in name.lower()]
        self.assertEqual(marker_names, [])
        overlay = _git_text(
            "source/installed-package/kaffeine_next/captions_overlay.py")
        self.assertIn("marker", overlay.lower())

    def test_page_gate_never_widens_on_synthetic_input(self):
        for page in (True, False, None, "150", 150.0, "subtitle ", 99, 900):
            self.assertIs(candidate.teletext_page_allowed(page), False,
                          page)

    def test_audit_never_fabricates_verification(self):
        audit = candidate.TeletextAudit()
        # Too little evidence on either side stays unknown, forever.
        for _ in range(5):
            self.assertEqual(audit.observe("kurz", "knapp", "deu", "de"),
                             candidate.VERDICT_UNKNOWN)
        self.assertEqual(audit.status, candidate.STATUS_CHECKING)
        self.assertFalse(audit.prefer_asr)

    def test_scan_result_is_not_rf_reception(self):
        # The frozen verification sentence is carried verbatim: passing
        # these tests never proves physical reception.
        self.assertIn("Passing CI does not prove", candidate.VERIFICATION_NOTE)


if __name__ == "__main__":
    unittest.main()