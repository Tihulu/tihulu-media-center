#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``radio.lyrics.karaoke`` candidate surface.

Synthetic input ONLY: no lyrics service, no LRCLIB/musixmatch/lyrics.ovh
request, no Whisper, no GPU, no local audio file, no ``~`` expansion, no
HOME, no Qt and no owner data is read, started or required. LRC content is
a plain string, observed words are plain dicts, the line catalog is a plain
list and cues are plain values.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the LRC parse and every cue bound, the
   current-cue decision, the karaoke word-anchor decision with its evidence
   floors and UTF-16 offsets, the shared normalization predicates, the SRT
   timestamp and cue-block layout, and the conservative forward-only lyric
   matcher with its threshold/mode validation, distinctive-word and
   short-refrain rules, confidence formula, repeat guard and reacquire
   ambiguity rejection.
2. **Parity tests** — the SAME synthetic input is fed to the SHIPPED
   candidate (``portable/analysis/lyrics_sync.py``) and to the FROZEN
   baseline blob (``7821769…``, read read-only through a bounded
   ``git cat-file`` and imported from a test-owned temp file):
   ``parse_lrc``/``cue_at``/``aligned_karaoke_word_anchors``, the frozen
   helpers and the whole ``LiveLyricMatcher`` machine (constructor,
   ``observe``, ``reacquire``, ``set_threshold``, ``set_mode``) must agree
   exactly, and every frozen string, bound and guard order is quoted
   verbatim.
3. **Honesty tests** — nothing is invented: an unmatched line never gets a
   timestamp, plain text is never presented as synced, no lyric is claimed
   as a verified audio match before real ASR, one or two generic words are
   never evidence, and the candidate imports the standard library only with
   no runtime dependency on the protected snapshot.

The frozen blob is the parity reference, never a runtime dependency of the
candidate: the candidate module imports the standard library only.
"""
from __future__ import annotations

import ast
import importlib.util
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_lyrics_sync.py, so the worktree root is
# exactly one directory above this one. It is VERIFIED against git below: the
# frozen blob must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import lyrics_sync as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_PATH = "source/installed-package/tv_center/lyrics_sync.py"
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Verbatim lines of the frozen anchor, quoted so a silent drift of the
# candidate cannot hide behind the parity comparison.
FROZEN_LINES = (
    '_LRC_LINE = re.compile(r"^\\[(\\d{1,3}):(\\d{2})(?:\\.(\\d{1,3}))?\\](.*)$")',
    '_MAX_RECORD_BYTES = 2_000_000',
    '_CLIENT = "TIHULU-Kaffeine/0.2 (+https://github.com/Tihulu/TIHULU-TEXT-CENTER)"',
    'raise ValueError("LRC content missing or exceeds safety limit")',
    'for line in content.splitlines()[:6000]:',
    'if int(secs) >= 60:',
    'decimal = (fraction or "0").ljust(3, "0")[:3]',
    'timestamp = 60 * int(mins) + int(secs) + int(decimal) / 1000',
    'if lyric.startswith("[") and lyric.endswith("]"):',
    'if len(lyric) > 700:',
    'lyric = lyric[:700]',
    'if 0 <= stamp <= 36000:',
    'lines = sorted(set(lines), key=lambda item: item[0])[:1500]',
    'following = lines[i+1][0] if i+1 < len(lines) else stamp + 5',
    'following = min(following, float(duration))',
    'end = max(stamp + 0.1, min(stamp + 12, following))',
    '_KARAOKE_WORD = re.compile(r"[^\\W_]+(?:[\'\u2019][^\\W_]+)*", flags=re.UNICODE)',
    'if (not isinstance(lyric_line, str) or not 1 <= len(lyric_line) <= 240',
    'or capture_end_epoch_ms <= 0',
    'or not 1 <= window_seconds <= 15):',
    'for match in list(_KARAOKE_WORD.finditer(lyric_line))[:90]',
    'for record in observed_words[:120]:',
    'or not 0 <= start < end <= window_seconds + .5):',
    'if len(heard) < 2:',
    'len(pairs) / len(heard) < .4',
    'len({heard[j][0] for _, j in pairs}) < 2):',
    'epoch = capture_end_epoch_ms - round(',
    '(window_seconds - heard[heard_index][1]) * 1000)',
    'start_utf16 = len(lyric_line[:match.start()].encode("utf-16-le")) // 2',
    'return anchors if len(anchors) >= 2 else []',
    'i = bisect.bisect_right(starts, position) - 1',
    'return cues[i] if i >= 0 and position < cues[i].end else None',
    'raise ValueError("Lyrics lexical match threshold must be 0\u2013100%")',
    'raise ValueError("Unsupported Lyrics Match method")',
    'raise ValueError("Invalid plain lyric line catalog")',
    'confidence=0.82*coverage+0.18*min(1.,precision*2.)',
    'threshold=max(threshold,0.40)',
    'acquiring=self.position==0 and self.seen_chunks<=8',
    'indexes=range(self.position,min(len(self.lines),self.position+8))',
    'required=2 if short_refrain else 3',
    'ms=max(0,int(round(seconds*1000)))',
    'raise ValueError("Subtitle cue budget exceeded (12000 cues)")',
    'text = cue.text if include_original or not translated else ""',
    '"alignment":"awaiting_real_audio_ASR"',
    'raise PermissionError(',
    '"Online lyrics search is OFF by default; ask explicitly to search")',
    'raise ValueError("Lyrics duration mismatch; refusing unsafe auto-sync")',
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


def _frozen_source():
    """Bounded, read-only frozen-blob read (blob only, never a tree)."""
    try:
        probe = subprocess.run(
            ["git", "cat-file", "blob", f"{FROZEN_REF}:{FROZEN_PATH}"],
            cwd=str(WORKTREE), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or probe.stdout is None:
        return None
    if len(probe.stdout) > BLOB_MAX_BYTES:
        return None
    return probe.stdout


def _load_frozen():
    """Import the frozen single-file module from a test-owned temp file."""
    blob = _frozen_source()
    if blob is None:
        return None
    with tempfile.TemporaryDirectory(prefix="tihulu-frozen-") as temp:
        path = Path(temp) / "lyrics_sync.py"
        path.write_bytes(blob)
        spec = importlib.util.spec_from_file_location(
            "_frozen_lyrics_sync", path)
        module = importlib.util.module_from_spec(spec)
        # The frozen module uses a dataclass, whose decorator resolves its
        # annotations through sys.modules: register before executing.
        sys.modules[spec.name] = module
        try:
            spec.loader.exec_module(module)
        except BaseException:
            sys.modules.pop(spec.name, None)
            raise
        return module


FROZEN = _load_frozen()
FROZEN_READY = FROZEN is not None


def skip_unless_frozen(func):
    """Mark a parity test as skipped when the frozen blob is unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blob unreadable from this worktree"
                               )(func)


# ---------------------------------------------------------------------------
# Synthetic helpers (plain in-process values, no service and no audio).
# ---------------------------------------------------------------------------
def lrc(*rows):
    """One synthetic synced-LRC document from (stamp, text) rows."""
    return "".join(row + "\n" for row in rows)


def word(text, start, end):
    """One synthetic ASR word record."""
    return {"text": text, "start": start, "end": end}


CATALOG = [
    "İstanbul sokaklarında yürüyorum",
    "Gül kokar gül açar akşam oldu",
    "Deniz mavi gökyüzü bulutsuz",
    "Rüzgar eser yapraklar savrulur",
    "Şehir uyanır işe koşar insan",
]


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class LrcContractTests(unittest.TestCase):
    """The frozen LRC decision and every cue bound."""

    def test_a_simple_document_yields_the_frozen_cues(self):
        cues = candidate.parse_lrc(lrc("[00:00.00]Merhaba",
                                       "[00:05.50]Dunya"))
        # The successor clamps the first cue and the fallback opens the last.
        self.assertEqual([(c.start, c.end, c.text) for c in cues],
                         [(0.0, 5.5, "Merhaba"), (5.5, 10.5, "Dunya")])
        self.assertEqual(cues[0].provenance, "local")
        self.assertIsNone(cues[0].language)

    def test_a_second_line_bounds_the_previous_cue(self):
        cues = candidate.parse_lrc(lrc("[00:01.00]Bir",
                                       "[00:04.00]Iki",
                                       "[00:06.00]Uc"))
        self.assertEqual([(c.start, c.end) for c in cues],
                         [(1.0, 4.0), (4.0, 6.0), (6.0, 11.0)])

    def test_the_cue_length_is_bounded_both_ways(self):
        # A long silence yields the 12-second maximum cue, and the next
        # stamp yields the 0.1-second minimum.
        cues = candidate.parse_lrc(lrc("[00:10.00]Uzun",
                                       "[00:40.00]Son"))
        self.assertEqual([(c.start, c.end) for c in cues],
                         [(10.0, 22.0), (40.0, 45.0)])
        # The 0.1-second minimum only applies when the successor is nearer.
        cues = candidate.parse_lrc(lrc("[00:10.00]Kisa",
                                       "[00:10.05]Sonra"))
        self.assertEqual(cues[0].end, 10.1)

    def test_the_duration_clamps_the_last_cue(self):
        cues = candidate.parse_lrc(lrc("[00:10.00]Klip"), duration=15.0)
        self.assertEqual(cues[0].end, 15.0)
        # A duration inside the earlier cue never extends it.
        cues = candidate.parse_lrc(lrc("[00:10.00]Klip"), duration=9.0)
        self.assertEqual(cues[0].end, 10.1)

    def test_multiple_leading_stamps_all_become_cues(self):
        cues = candidate.parse_lrc("[00:01.00][00:03.00]Ayni\n")
        self.assertEqual([(c.start, c.text) for c in cues],
                         [(1.0, "Ayni"), (3.0, "Ayni")])

    def test_equal_stamps_are_deduplicated_in_order(self):
        cues = candidate.parse_lrc(lrc("[00:02.00]B",
                                       "[00:01.00]A",
                                       "[00:01.00]A"))
        self.assertEqual([(c.start, c.text) for c in cues],
                         [(1.0, "A"), (2.0, "B")])

    def test_marker_lines_and_tag_only_lines_are_ignored(self):
        cues = candidate.parse_lrc(lrc("[ar:Istanbul]", "[00:01.00]Gercek"))
        self.assertEqual([(c.text) for c in cues], ["Gercek"])

    def test_a_line_without_a_stamp_or_text_is_skipped(self):
        cues = candidate.parse_lrc(lrc("[00:01.00]", "[ar:x]",
                                       "[00:02.00]Var"))
        self.assertEqual([c.text for c in cues], ["Var"])

    def test_the_seconds_floor_stops_the_stamp_walk(self):
        # A minute field is fine, a seconds field of 60+ ends the stamps.
        cues = candidate.parse_lrc(lrc("[00:61.00]Gecersiz",
                                       "[01:30.00]Gecerli"))
        self.assertEqual([c.text for c in cues], ["Gecerli"])

    def test_the_stamp_window_and_line_bound_are_the_frozen_ones(self):
        cues = candidate.parse_lrc(lrc("[00:10.00]" + "x" * 800))
        self.assertEqual(cues[0].text, "x" * 700)
        # The frozen tag regex caps the minutes field at 1-3 digits, so a
        # five-digit minute is not a stamp at all; the 5-digit hour window
        # 36000.00 is reachable only through 600:00.00.
        cues = candidate.parse_lrc(lrc("[600:00.00]Pencere icinde"))
        self.assertEqual([c.text for c in cues], ["Pencere icinde"])
        cues = candidate.parse_lrc(lrc("[36001.00]Pencere disi"))
        self.assertEqual(cues, [])

    def test_an_absent_or_oversized_document_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.parse_lrc(None)
        self.assertEqual(str(caught.exception),
                         "LRC content missing or exceeds safety limit")
        with self.assertRaises(ValueError):
            candidate.parse_lrc("x" * (candidate.MAX_RECORD_BYTES + 1))

    def test_the_cue_decision(self):
        cues = candidate.parse_lrc(lrc("[00:01.00]Bir",
                                       "[00:04.00]Iki"))
        self.assertIsNone(candidate.cue_at(cues, 0.5))
        self.assertIsNone(candidate.cue_at(cues, -1))
        self.assertIsNone(candidate.cue_at([], 1.0))
        self.assertEqual(candidate.cue_at(cues, 1.0).text, "Bir")
        self.assertEqual(candidate.cue_at(cues, 3.9).text, "Bir")
        self.assertIsNone(candidate.cue_at(cues, 4.0 + 11.0 + 1))
        self.assertEqual(candidate.cue_at(cues, 4.5).text, "Iki")


class KaraokeContractTests(unittest.TestCase):
    """The frozen karaoke word-anchor decision."""

    def test_a_matched_line_yields_increasing_utf16_anchors(self):
        anchors = candidate.aligned_karaoke_word_anchors(
            "Merhaba dunya bugun",
            [word("Merhaba", 0.0, 0.5), word("dunya", 0.5, 1.0),
             word("bugun", 1.0, 1.5)],
            capture_end_epoch_ms=100_000, window_seconds=3.0)
        self.assertGreaterEqual(len(anchors), 2)
        self.assertEqual([a["epoch_ms"] for a in anchors],
                         sorted(a["epoch_ms"] for a in anchors))
        for anchor in anchors:
            self.assertLess(anchor["start"], anchor["end"])
        # UTF-16 offsets of "Merhaba" are 0..7 code units (7 letters).
        self.assertEqual(anchors[0]["start"], 0)
        self.assertEqual(anchors[0]["end"], 7)

    def test_a_unicode_line_uses_utf16_code_units(self):
        anchors = candidate.aligned_karaoke_word_anchors(
            "İstanbul sokaklar",
            [word("İstanbul", 0.0, 0.5), word("sokaklar", 0.5, 1.0)],
            capture_end_epoch_ms=50_000, window_seconds=2.0)
        self.assertTrue(anchors)
        # "İstanbul" is 8 UTF-16 code units (İ is one unit), and the
        # second word starts after the space at index 9.
        self.assertEqual(anchors[0], {"start": 0, "end": 8,
                                     "epoch_ms": 48000})
        self.assertEqual(anchors[1]["start"], 9)
        self.assertGreater(anchors[1]["epoch_ms"], anchors[0]["epoch_ms"])

    def test_a_bad_input_shape_yields_no_anchors(self):
        for lyric, words, epoch, window in (
                (None, [], 1, 6.0),
                ("", [], 1, 6.0),
                ("x" * 241, [], 1, 6.0),
                ("Merhaba dunya", "nolist", 1, 6.0),
                ("Merhaba dunya", [], 0, 6.0),
                ("Merhaba dunya", [], True, 6.0),
                ("Merhaba dunya", [], 1, 0.5),
                ("Merhaba dunya", [], 1, 16.0),
                ("Merhaba dunya", [], 1, float("nan"))):
            self.assertEqual(
                candidate.aligned_karaoke_word_anchors(
                    lyric, words, capture_end_epoch_ms=epoch,
                    window_seconds=window), [])

    def test_a_short_line_or_few_words_is_never_anchored(self):
        self.assertEqual(candidate.aligned_karaoke_word_anchors(
            "Merhaba", [word("Merhaba", 0, 1)], capture_end_epoch_ms=1,
            window_seconds=6.0), [])
        self.assertEqual(candidate.aligned_karaoke_word_anchors(
            "Merhaba dunya",
            [word("Merhaba", 0, 1)], capture_end_epoch_ms=1,
            window_seconds=6.0), [])

    def test_an_unmatched_or_out_of_window_word_is_ignored(self):
        candidates = [word("Merhaba", 0.0, 0.5),
                      word("dunya", 0.5, 1.0),
                      word("kedi", 1.0, 1.5)]     # not in the line
        anchors = candidate.aligned_karaoke_word_anchors(
            "Merhaba dunya bugun", candidates,
            capture_end_epoch_ms=100_000, window_seconds=3.0)
        self.assertTrue(anchors)
        # Only the two matched words receive timing.
        self.assertLessEqual(len(anchors), 2)

    def test_a_malformed_word_record_is_skipped(self):
        for record in ({"text": "Merhaba dunya", "start": 0, "end": 1},
                       {"text": "Merhaba", "start": 1, "end": 1},
                       {"text": "Merhaba", "start": 1, "end": 0},
                       {"text": "Merhaba", "start": 0, "end": 99},
                       {"text": 5, "start": 0, "end": 1},
                       {"start": 0, "end": 1},
                       "not a dict"):
            self.assertEqual(candidate.aligned_karaoke_word_anchors(
                "Merhaba dunya bugun", [record, word("dunya", 0.1, 0.2)],
                capture_end_epoch_ms=1, window_seconds=6.0), [])


class PlainAndMetadataContractTests(unittest.TestCase):
    """The frozen shared normalization predicates."""

    def test_the_metadata_key_folds_case_and_accents(self):
        self.assertEqual(candidate.metadata_key("İstanbul"),
                         candidate.metadata_key("istanbul"))
        self.assertEqual(candidate.metadata_key("Gül  Kokar"),
                         "gul kokar")

    def test_a_record_matches_only_on_both_fields(self):
        self.assertTrue(candidate.matches_record(
            {"trackName": "Gül Kokar", "artistName": "Ahmet Kaya"},
            "gul kokar", "AHMET kaya"))
        self.assertFalse(candidate.matches_record(
            {"trackName": "Gül Kokar", "artistName": "Baskan"},
            "gul kokar", "ahmet kaya"))

    def test_the_plain_cleaning_bounds(self):
        cleaned = candidate.clean_plain("ab\n[ar:tr]\nTam satir\n" +
                                        "x" * 300 + "\n" + "Tam satir")
        self.assertEqual(cleaned, ["Tam satir", "Tam satir"])
        self.assertEqual(candidate.clean_plain(None), [])
        self.assertEqual(candidate.clean_plain(5), [])

    def test_the_token_fold(self):
        self.assertEqual(candidate.lyric_tokens("Gül, KOKAR!"),
                         ["gul", "kokar"])
        self.assertEqual(candidate.lyric_tokens(""), [])


class SrtContractTests(unittest.TestCase):
    """The frozen SRT timestamp and cue-block layout."""

    def test_the_timestamp_rounding(self):
        self.assertEqual(candidate.srt_timestamp(0), "00:00:00,000")
        self.assertEqual(candidate.srt_timestamp(3661.25),
                         "01:01:01,250")
        self.assertEqual(candidate.srt_timestamp(-5), "00:00:00,000")
        self.assertEqual(candidate.srt_timestamp(359999.999),
                         "99:59:59,999")

    def test_the_cue_blocks_skip_empty_cues(self):
        cues = [candidate.LrcCue(1.0, 0.5, "bos"),
                candidate.LrcCue(1.0, 3.0, "Merhaba")]
        blocks = candidate.srt_cue_blocks(cues)
        self.assertEqual(len(blocks), 1)
        # The frozen numbering follows the cue index, not the emitted block.
        self.assertEqual(blocks[0],
                         "2\n00:00:01,000 --> 00:00:03,000\nMerhaba\n")

    def test_the_translated_only_preference_never_writes_empty(self):
        cues = [candidate.LrcCue(1.0, 3.0, "Merhaba")]
        blocks = candidate.srt_cue_blocks(
            cues, translations={1: "Hello"}, include_original=False)
        self.assertEqual(blocks[0],
                         "1\n00:00:01,000 --> 00:00:03,000\nHello\n")
        blocks = candidate.srt_cue_blocks(
            [candidate.LrcCue(1.0, 3.0, "Merhaba")],
            translations=None, include_original=False)
        self.assertEqual(blocks[0],
                         "1\n00:00:01,000 --> 00:00:03,000\nMerhaba\n")

    def test_a_translation_appends_to_the_original(self):
        cues = [candidate.LrcCue(1.0, 3.0, "Merhaba")]
        blocks = candidate.srt_cue_blocks(
            cues, translations={1: "Hello"}, include_original=True)
        self.assertIn("Merhaba\nHello", blocks[0])


class MatcherContractTests(unittest.TestCase):
    """The frozen conservative forward-only matcher."""

    def test_the_constructor_validation(self):
        with self.assertRaises(ValueError) as caught:
            candidate.LiveLyricMatcher(CATALOG, threshold=1.5)
        self.assertEqual(str(caught.exception),
                         "Lyrics lexical match threshold must be 0–100%")
        with self.assertRaises(ValueError):
            candidate.LiveLyricMatcher(CATALOG, threshold=True)
        with self.assertRaises(ValueError) as mode:
            candidate.LiveLyricMatcher(CATALOG, mode="acoustic")
        self.assertEqual(str(mode.exception),
                         "Unsupported Lyrics Match method")
        with self.assertRaises(ValueError) as catalog:
            candidate.LiveLyricMatcher("not a list")
        self.assertEqual(str(catalog.exception),
                         "Invalid plain lyric line catalog")
        with self.assertRaises(ValueError):
            candidate.LiveLyricMatcher(["x"] * 151)
        # Short and long lines are dropped from the catalog.
        self.assertEqual(candidate.LiveLyricMatcher(["ab", "x" * 241,
                                                     CATALOG[0]]).lines,
                         [CATALOG[0]])

    def test_a_heard_line_matches_forward_only(self):
        matcher = candidate.LiveLyricMatcher(CATALOG)
        match = matcher.observe(CATALOG[1])
        self.assertEqual(match["index"], 1)
        self.assertEqual(match["text"], CATALOG[1])
        self.assertEqual(match["kind"], "observed_ASR_chunk_match")
        self.assertTrue(match["approximate"])
        self.assertEqual(match["metric"],
                         "lexical_overlap_not_audio_sync_probability")
        self.assertEqual(matcher.position, 2)

    def test_one_or_two_generic_words_are_never_evidence(self):
        matcher = candidate.LiveLyricMatcher(CATALOG)
        # Fewer than three tokens never reach the line search at all.
        self.assertIsNone(matcher.observe("ve bir"))
        self.assertEqual(matcher.unmatched_chunks, 0)
        # A generic three-token phrase still fails every line's evidence.
        self.assertIsNone(matcher.observe("ve bir iki"))
        self.assertEqual(matcher.unmatched_chunks, 1)
        self.assertIsNone(matcher.observe(""))
        self.assertIsNone(matcher.observe(None))

    def test_the_forward_window_blocks_a_distant_jump(self):
        matcher = candidate.LiveLyricMatcher(CATALOG)
        matcher.observe(CATALOG[1])
        self.assertEqual(matcher.position, 2)
        # The forward window spans 8 lines, so line 4 is reachable; a line
        # far beyond it (a longer catalog) is not.
        matcher = candidate.LiveLyricMatcher(CATALOG + ["ek satir %d" % i
                                                       for i in range(20)])
        matcher.observe(CATALOG[1])
        self.assertEqual(matcher.position, 2)
        self.assertIsNone(matcher.observe(matcher.lines[-1]))
        self.assertEqual(matcher.position, 2)

    def test_a_repeat_within_two_chunks_is_not_replayed(self):
        matcher = candidate.LiveLyricMatcher(CATALOG)
        first = matcher.observe(CATALOG[1])
        self.assertIsNotNone(first)
        self.assertIsNone(matcher.observe(CATALOG[1]))

    def test_the_threshold_and_mode_setters_validate(self):
        matcher = candidate.LiveLyricMatcher(CATALOG)
        matcher.set_threshold(0.9)
        self.assertEqual(matcher.threshold, 0.9)
        with self.assertRaises(ValueError):
            matcher.set_threshold("yuksek")
        matcher.set_mode("fuzzy")
        self.assertEqual(matcher.mode, "fuzzy")
        self.assertEqual(matcher.previous_text, "")
        self.assertEqual(matcher.unmatched_chunks, 0)
        with self.assertRaises(ValueError):
            matcher.set_mode("acoustic")

    def test_the_reacquire_rejects_an_ambiguous_long_seek(self):
        duplicated = ["Ayni satir bir bir", "Ayni satir bir bir",
                      "Baska bir satir tamamen"]
        matcher = candidate.LiveLyricMatcher(duplicated)
        self.assertIsNone(matcher.reacquire(duplicated[0]))

    def test_the_reacquire_consumes_no_audio_and_reports_the_refresh(self):
        matcher = candidate.LiveLyricMatcher(CATALOG)
        match = matcher.reacquire(CATALOG[2])
        self.assertIsNotNone(match)
        self.assertTrue(match["refresh_reacquired"])
        self.assertEqual(matcher.seen_chunks, 0)


# ---------------------------------------------------------------------------
# 2. Parity tests: the same synthetic input to frozen blob and candidate.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenLrcParityTests(unittest.TestCase):
    """lyrics_sync.parse_lrc / cue_at, document for document."""

    def test_randomized_documents_match_the_frozen_parser(self):
        rng = random.Random(61)
        stamps = ["00:00.00", "00:00.50", "00:01.00", "00:12.34",
                  "01:30.00", "00:61.00", "36000.00", "36001.00",
                  "99:59.999", "00:00", "00:00.5"]
        texts = ["Merhaba dunya", "  bosluklu  ", "[ar:tr]", "x" * 800,
                 "", "Gül kokar", "T E S T", "line\nbreak"]
        for _ in range(200):
            rows = []
            for _ in range(rng.randint(0, 8)):
                rows.append("[%s]%s" % (rng.choice(stamps),
                                        rng.choice(texts)))
            content = "\n".join(rows) + rng.choice(["", "\n"])
            duration = rng.choice([None, 1.0, 15.0, 60.0, 3600.0])
            provenance = rng.choice(["local", "LRCLIB"])
            try:
                expected = [(c.start, c.end, c.text, c.provenance,
                             c.language)
                            for c in FROZEN.parse_lrc(
                                content, duration=duration,
                                provenance=provenance)]
            except ValueError as exc:
                expected = ("raised", str(exc))
            try:
                found = [(c.start, c.end, c.text, c.provenance, c.language)
                         for c in candidate.parse_lrc(
                             content, duration=duration,
                             provenance=provenance)]
            except ValueError as exc:
                found = ("raised", str(exc))
            self.assertEqual(found, expected, (content, duration))

    def test_the_cue_decision_matches_the_frozen_one(self):
        cues = candidate.parse_lrc(lrc("[00:01.00]Bir",
                                       "[00:04.00]Iki",
                                       "[00:06.00]Uc"))
        for position in (-1, 0, 0.99, 1.0, 3.99, 4.0, 5.99, 6.0, 18.0,
                         100.0):
            self.assertEqual(
                candidate.cue_at(cues, position),
                FROZEN.cue_at(cues, position), position)


@skip_unless_frozen
class FrozenKaraokeParityTests(unittest.TestCase):
    """aligned_karaoke_word_anchors, anchor for anchor."""

    def test_randomized_inputs_match_the_frozen_decision(self):
        rng = random.Random(67)
        lines = ["Merhaba dunya bugun", "Gül kokar gül açar",
                 "İstanbul sokaklarında", "x", "", "T E S T SEITE"]
        words = ["Merhaba", "dunya", "bugun", "gul", "Istanbul",
                 "sokaklarinda", "kedi"]
        for _ in range(200):
            line = rng.choice(lines)
            records = []
            for _ in range(rng.randint(0, 5)):
                record = {"text": rng.choice(words),
                          "start": round(rng.uniform(0, 8), 3),
                          "end": round(rng.uniform(0, 8), 3)}
                if rng.choice([True, False]):
                    record["text"] = rng.choice([None, 5, "two words"])
                records.append(record)
            epoch = rng.choice([1, 50_000, 1_700_000_000_000])
            window = rng.choice([1.0, 3.0, 6.0, 15.0])
            try:
                expected = FROZEN.aligned_karaoke_word_anchors(
                    line, records, capture_end_epoch_ms=epoch,
                    window_seconds=window)
            except (TypeError, ValueError):
                expected = ("raised",)
            try:
                found = candidate.aligned_karaoke_word_anchors(
                    line, records, capture_end_epoch_ms=epoch,
                    window_seconds=window)
            except (TypeError, ValueError):
                found = ("raised",)
            self.assertEqual(found, expected, (line, records, epoch,
                                               window))


@skip_unless_frozen
class FrozenMatcherParityTests(unittest.TestCase):
    """LiveLyricMatcher, chunk for chunk."""

    def drive(self, matcher, chunks):
        """Feed the frozen and candidate matchers the same chunks."""
        frozen = FROZEN.LiveLyricMatcher(
            matcher.lines, threshold=matcher.threshold, mode=matcher.mode)
        outcomes = []
        for chunk in chunks:
            frozen_match = frozen.observe(chunk)
            candidate_match = matcher.observe(chunk)
            self.assertEqual(candidate_match, frozen_match, chunk)
            outcomes.append((frozen_match, matcher.position,
                             matcher.seen_chunks, matcher.unmatched_chunks,
                             matcher.previous_text,
                             matcher.last_match_index,
                             matcher.last_match_text,
                             matcher.last_match_at_chunk))
        return outcomes

    def test_randomized_chunk_sequences_match_the_frozen_machine(self):
        rng = random.Random(71)
        chunks = CATALOG + ["ve bir", "Gül kokar gül aeker",
                            "Deniz mavi gökyüzü bulutsuz",
                            "Şehir uyanır işe koşar insan",
                            "Rüzgar eser yapraklar savrulur",
                            "anlamsiz kelimeler burada", CATALOG[1]]
        for mode in ("lexical", "fuzzy"):
            for threshold in (0.74, 0.4, 0.95):
                matcher = candidate.LiveLyricMatcher(
                    CATALOG, threshold=threshold, mode=mode)
                self.drive(matcher, rng.sample(
                    chunks, rng.randint(1, 10)))

    def test_the_setters_and_state_match_the_frozen_machine(self):
        for mode in ("lexical", "fuzzy"):
            candidate_matcher = candidate.LiveLyricMatcher(
                CATALOG, mode=mode)
            frozen = FROZEN.LiveLyricMatcher(CATALOG, mode=mode)
            candidate_matcher.set_threshold(0.6)
            frozen.set_threshold(0.6)
            self.assertEqual(candidate_matcher.threshold,
                             frozen.threshold)
            candidate_matcher.set_mode("fuzzy")
            frozen.set_mode("fuzzy")
            self.assertEqual((candidate_matcher.mode,
                              candidate_matcher.previous_text,
                              candidate_matcher.unmatched_chunks),
                             (frozen.mode, frozen.previous_text,
                              frozen.unmatched_chunks))

    def test_the_reacquire_decision_matches_the_frozen_one(self):
        for catalog, heard in (
                (CATALOG, CATALOG[2]),
                (["Ayni satir bir bir", "Ayni satir bir bir",
                  "Baska bir satir tamamen"], "Ayni satir bir bir"),
                (CATALOG, "ve bir"),
                (CATALOG, "")):
            candidate_matcher = candidate.LiveLyricMatcher(catalog)
            frozen = FROZEN.LiveLyricMatcher(catalog)
            candidate_before = candidate_matcher.position
            found = candidate_matcher.reacquire(heard)
            expected = frozen.reacquire(heard)
            self.assertEqual(found, expected, (catalog, heard))
            if found is None:
                self.assertEqual(candidate_matcher.position,
                                 candidate_before)
                self.assertEqual(candidate_matcher.seen_chunks, 0)

    def test_the_helpers_match_the_frozen_ones(self):
        rng = random.Random(73)
        values = ["Gül Kokar", "İSTANBUL", "T E S T", "",
                  "ünlü  karakter", "a-b c_d", "  "]
        for value in values:
            self.assertEqual(candidate.metadata_key(value),
                             FROZEN._metadata_key(value), value)
            self.assertEqual(candidate.lyric_tokens(value),
                             FROZEN._lyric_tokens(value), value)
        # The metadata key tolerates non-strings; the token fold does not
        # (the frozen normalize requires a str), exactly as in the anchor.
        for value in (None, 5):
            self.assertEqual(candidate.metadata_key(value),
                             FROZEN._metadata_key(value), value)
            with self.assertRaises(TypeError):
                candidate.lyric_tokens(value)
            with self.assertRaises(TypeError):
                FROZEN._lyric_tokens(value)
        raws = [None, 5, "ab\n[ar:tr]\nTam satir\n" + "x" * 300,
                "\n\n\n", "a" * 240 + "\n"]
        for raw in raws:
            self.assertEqual(candidate.clean_plain(raw),
                             FROZEN._clean_plain(raw), raw)
        for record, title, artist in (
                ({"trackName": "Gül", "artistName": "Ahmet"}, "gul",
                 "ahmet"),
                ({}, "gul", "ahmet"),
                ({"trackName": "X", "artistName": "Y"}, "a", "b")):
            self.assertEqual(
                candidate.matches_record(record, title, artist),
                FROZEN._matches_record(record, title, artist))

    def test_the_srt_layout_matches_the_frozen_one(self):
        for seconds in (0, 1, 3661.25, 359999.999, -5, 0.0005):
            self.assertEqual(candidate.srt_timestamp(seconds),
                             FROZEN.srt_timestamp(seconds), seconds)


@skip_unless_frozen
class FrozenQuoteTests(unittest.TestCase):
    """Every verbatim frozen line the composition claims to mirror."""

    def test_the_quoted_lines_exist_in_the_frozen_blob(self):
        source = _frozen_source()
        if source is None:
            self.skipTest("frozen blob unreadable")
        text = source.decode("utf-8", "replace")
        for line in FROZEN_LINES:
            self.assertIn(line, text, line)

    def test_the_guard_order_is_the_frozen_source_order(self):
        source = _frozen_source()
        if source is None:
            self.skipTest("frozen blob unreadable")
        text = source.decode("utf-8", "replace")
        parse = text[text.index("def parse_lrc"):text.index(
            "_KARAOKE_WORD")]
        self.assertLess(parse.index("stamps = []"),
                        parse.index("if int(secs) >= 60:"))
        self.assertLess(parse.index("if not stamps or not lyric:"),
                        parse.index("for stamp in stamps:"))
        self.assertLess(parse.index("lines = sorted(set(lines)"),
                        parse.index("cues = []"))
        anchor = text[text.index("def aligned_karaoke_word_anchors"):
                      text.index("def cue_at")]
        self.assertLess(anchor.index("if len(lyric_tokens) < 2:"),
                        anchor.index("heard = []"))
        self.assertLess(anchor.index("heard = []"),
                        anchor.index("matches = SequenceMatcher("))


# ---------------------------------------------------------------------------
# 3. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is invented, fabricated or silently claimed."""

    def test_the_candidate_imports_the_standard_library_only(self):
        allowed = {"__future__", "bisect", "difflib", "math", "re",
                   "unicodedata"}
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

    def test_no_network_filesystem_or_clock_call_exists(self):
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        forbidden = {"urlopen", "build_opener", "Request", "getenv",
                     "environ", "open", "stat", "expanduser", "resolve",
                     "is_file", "mkdir", "write_text", "monotonic",
                     "time"}
        called = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(
                    node.func, "id", None)
                if name:
                    called.add(name)
        self.assertFalse(called & forbidden, sorted(called & forbidden))

    def test_an_unmatched_line_never_gets_an_invented_timestamp(self):
        cues = candidate.parse_lrc("[00:01.00]Var\n[etiket]\n")
        self.assertEqual([c.start for c in cues], [1.0])
        self.assertIsNone(candidate.cue_at(cues, 0.5))

    def test_a_short_line_is_never_karaoke_anchored(self):
        self.assertEqual(candidate.aligned_karaoke_word_anchors(
            "Tek", [word("Tek", 0, 1)], capture_end_epoch_ms=1,
            window_seconds=6.0), [])

    def test_no_provider_or_lookup_is_reproduced(self):
        # The provider lookups are quoted decisions, never re-implemented:
        # this surface holds no URL, no key and no request builder.
        for name in dir(candidate):
            self.assertNotIn(name, ("_get_json", "lookup_synced_lyrics",
                                    "lookup_alternative_plain",
                                    "lookup_musixmatch_licensed_plain",
                                    "local_lrc", "write_srt"), name)

    def test_the_opt_in_statements_are_quoted_not_performed(self):
        self.assertIn("OFF by default", candidate.OPT_IN_REFUSAL)
        self.assertIn("opt-in", candidate.ALTERNATIVE_OPT_IN_REFUSAL)

    def test_no_invented_match_metric_is_added(self):
        matcher = candidate.LiveLyricMatcher(CATALOG)
        match = matcher.observe(CATALOG[1])
        self.assertEqual(match["metric"],
                         "lexical_overlap_not_audio_sync_probability")
        self.assertTrue(match["approximate"])


if __name__ == "__main__":
    unittest.main()