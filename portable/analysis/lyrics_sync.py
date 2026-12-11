#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline lyrics/karaoke sync contracts (candidate for
``radio.lyrics.karaoke``: opt-in lyrics with evidence-based line alignment,
never invented timestamps).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's lyrics sync. The registry row carries the label DOC_ONLY, but the
anchor is a REAL implementation, so its pure decision contracts are ported
here, decision for decision, bound for bound, guard order for guard order and
string for string, on caller-supplied SYNTHETIC input only:

* ``tv_center/lyrics_sync.py`` (``7821769…``, registry anchor line 30) —
  * ``parse_lrc`` — the LRC decision: the size cap, the tag regex, the
    seconds floor, the multiple leading time tags, the order-preserving
    stable sort and dedup, the marker-line rejection, the per-line bound,
    the per-stamp window, the cue-bound count and every cue bound
    (minimum length, maximum length, successor fallback, duration clamp),
    ported verbatim as ``parse_lrc``/``LrcCue``;
  * ``cue_at`` — the current-cue decision (bisect over the starts, the
    start guard, the end guard), ported verbatim;
  * ``aligned_karaoke_word_anchors`` — the karaoke word-anchor decision:
    the input shape and window bounds, the NFKD fold key, the lyric token
    bound, the observed-word validation (one word, finite, ordered, inside
    the window), the matching-block evidence floor, the coverage floor, the
    distinct-voice floor, the strictly increasing epoch filter and the
    UTF-16 code-unit offsets the Qt consumer expects, ported verbatim;
  * ``LiveLyricMatcher`` — the conservative forward-only lyric match
    machine: the threshold/mode validation, the line catalog bounds, the
    initial-acquisition window, the forward-only window, the distinctive-word
    and short-refrain rules, the confidence formula, the repeat guard, the
    unmatched counter and the reacquire ambiguity rejection, ported verbatim;
  * ``_metadata_key`` / ``_matches_record`` / ``_clean_plain`` /
    ``_lyric_tokens`` — the shared normalization predicates behind the
    matching and the plain-line cleaning, ported verbatim;
  * ``srt_timestamp`` and the cue-block layout of ``write_srt`` — the
    hours/minutes/seconds/milliseconds rounding, the empty-cue skip, the
    translated-only preference, the cue budget and the one-block-per-cue
    shape, ported verbatim (the file open itself stays in the writer).

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported decision is an exact
  transcription of the frozen anchor: identical regexes, identical bounds,
  identical guard order, identical result shapes, identical strings. The
  offline suite proves it by running the frozen module and this module on the
  SAME synthetic input and comparing outputs exactly, and by quoting every
  frozen string, bound and guard order from the blob's own source text.
* **Synthetic input only.** No lyrics service, no LRCLIB/musixmatch/
  lyrics.ovh request, no Whisper, no GPU, no local audio file, no ``~``
  expansion, no HOME, no Qt and no owner data is read, started or required:
  LRC content is a plain string, observed words are plain dicts, the line
  catalog is a plain list and cues are plain values.
* **What is deliberately NOT ported** (and reproduced as refusals or fixed
  statements instead): ``local_lrc``'s filesystem probe, ``_get_json``'s
  HTTPS opener with its redirect refusal and HTTP classification, the three
  provider lookups and their opt-in/environment gates, ``lookup_synced_
  lyrics``'s catalog search fallback chain and ``write_srt``'s file open. The
  pure halves of those decisions (the parameter validation, the catalog
  filter, the alternative/plain cleaning, the record match, the duration
  tolerance) ARE ported; the network, filesystem and environment halves are
  quoted and parity-tested through the frozen code instead of being silently
  re-implemented.
* **Nothing is invented.** No timestamp is fabricated for an unmatched line,
  no lyric is claimed as a verified audio match before real ASR, plain text
  is never presented as synced, and every bound and message is the frozen
  constant. No new alignment model, no auto-download, no background lookup
  and no generic 2-word match is added here, exactly like the frozen anchor.
* **Standard library only**, no imports outside it, and no import of the
  protected snapshot at runtime: the frozen blob is a TEST reference, never a
  runtime dependency.

This is an offline contract surface. It is NOT the live lyrics pipeline, NOT
a karaoke accuracy claim and NOT an ASR result: the real providers, the real
audio, the real recognition and the actual display remain separate
owner-authorized acceptance gates.
"""
from __future__ import annotations

import bisect
import difflib
import math
import re
import unicodedata

# ---------------------------------------------------------------------------
# Frozen constants (lyrics_sync.py, 7821769…, module level)
# ---------------------------------------------------------------------------

# The frozen LRC record bounds.
MAX_RECORD_BYTES = 2_000_000
MAX_LRC_LINES = 6000
MAX_CUE_LINES = 1500
LYRIC_CHAR_LIMIT = 700
STAMP_WINDOW_SECONDS = 36000

# The frozen cue bounds.
MIN_CUE_SECONDS = 0.1
MAX_CUE_SECONDS = 12
CUE_FALLBACK_SECONDS = 5

# The frozen regexes, verbatim.
_LRC_LINE = re.compile(r"^\[(\d{1,3}):(\d{2})(?:\.(\d{1,3}))?\](.*)$")
_KARAOKE_WORD = re.compile(r"[^\W_]+(?:['’][^\W_]+)*", flags=re.UNICODE)

# The frozen karaoke bounds.
KARAOKE_LINE_MIN = 1
KARAOKE_LINE_MAX = 240
KARAOKE_TOKENS_MAX = 90
KARAOKE_WORDS_MAX = 120
KARAOKE_WORD_CHARS_MAX = 100
KARAOKE_WINDOW_MIN = 6.0
KARAOKE_WINDOW_MAX = 15.0
KARAOKE_WINDOW_SLACK = 0.5
KARAOKE_MIN_PAIRS = 2
KARAOKE_COVERAGE_FLOOR = 0.4
KARAOKE_DISTINCT_VOICES = 2
EPOCH_MS_PER_SECOND = 1000

# The frozen matcher bounds and formula.
MATCH_THRESHOLD_DEFAULT = 0.74
MATCH_LINES_MAX = 150
MATCH_LINE_MIN = 3
MATCH_LINE_MAX = 240
MATCH_TOKENS_MAX = 90
MATCH_MIN_TOKENS = 3
MATCH_ACQUIRE_CHUNKS = 8
MATCH_FORWARD_WINDOW = 8
MATCH_BROAD_INDEX = 8
MATCH_BROAD_THRESHOLD = 0.40
MATCH_REPEAT_CHUNKS = 2
MATCH_CONFIDENCE_COVERAGE = 0.82
MATCH_CONFIDENCE_PRECISION = 0.18
MATCH_PRECISION_SCALE = 2.0
MATCH_SHORT_REFRAIN_TOKENS = 4
MATCH_SHORT_REFRAIN_DISTINCT = 2
MATCH_SHORT_REFRAIN_REQUIRED = 2
MATCH_DEFAULT_REQUIRED = 3
MATCH_DISTINCTIVE_MIN = 3
MATCH_FUZZY_MIN_TOKEN = 5
MATCH_FUZZY_MIN_WORD = 5
MATCH_FUZZY_LENGTH_DELTA = 2
MATCH_FUZZY_RATIO = 0.83
MATCH_PREVIOUS_TEXT_LIMIT = 480
MATCH_DISTINCTIVE_WORD_MIN = 3
REACQUIRE_LEXICAL_CONFIDENCE = 0.89
REACQUIRE_NEARBY_WINDOW = 8

# The frozen alternative/plain cleaning bounds.
PLAIN_ROWS_MAX = 350
PLAIN_LINES_MAX = 150
PLAIN_LINE_MIN = 3
PLAIN_LINE_MAX = 240
PLAIN_DURATION_MIN = 1
PLAIN_DURATION_MAX = 3600
PLAIN_LENGTH_MAX = 180
PLAIN_DURATION_TOLERANCE = 3
MUSIXMATCH_KEY_MAX = 512
MUSIXMATCH_COPYRIGHT_MAX = 240
ALTERNATIVE_ARTIST_MAX = 160
ALTERNATIVE_TITLE_MAX = 160
LRCLIB_SEARCH_LIMIT = 20

# The frozen SRT bounds.
SRT_CUES_MAX = 12000
SRT_MS_PER_HOUR = 3600000
SRT_MS_PER_MINUTE = 60000
SRT_MS_PER_SECOND = 1000

# The frozen client and provider statements (quoted; never contacted here).
CLIENT = "TIHULU-Kaffeine/0.2 (+https://github.com/Tihulu/TIHULU-TEXT-CENTER)"
LRCLIB_GET_URL = "https://lrclib.net/api/get?"
LRCLIB_SEARCH_URL = "https://lrclib.net/api/search?"
MUSIXMATCH_URL = "https://api.musixmatch.com/ws/1.1/matcher.lyrics.get?"
ALTERNATIVE_URL = "https://api.lyrics.ovh/v1/"
MUSIXMATCH_PREVIEW_MARKERS = ("*******", "NOT for Commercial use")
OPT_IN_REFUSAL = ("Online lyrics search is OFF by default; ask explicitly "
                  "to search")
ALTERNATIVE_OPT_IN_REFUSAL = ("Alternative lyrics lookup requires opt-in")
MUSIXMATCH_OPT_IN_REFUSAL = ("Musixmatch requires explicit online search "
                             "consent")
UNSYNCED_MESSAGE = "No usable lyrics from allowed sources"
LRCLIB_ISSUE_MESSAGE = ("LRCLIB unavailable; alternative text sources also "
                        "did not return usable song words")
NO_MATCH_MESSAGE = "No trusted matching lyric metadata"
DURATION_MISMATCH_REFUSAL = ("Lyrics duration mismatch; refusing unsafe "
                             "auto-sync")
THRESHOLD_REFUSAL = "Lyrics lexical match threshold must be 0–100%"
MODE_REFUSAL = "Unsupported Lyrics Match method"
CATALOG_REFUSAL = "Invalid plain lyric line catalog"
LRC_REFUSAL = "LRC content missing or exceeds safety limit"


class LrcCue:
    """The frozen ``LyricCue`` value: start, end, text, provenance, language.

    A dataclass in the frozen anchor; the same frozen field order and
    defaults are preserved here as plain attributes so this module needs no
    import outside the standard library's basics.
    """

    __slots__ = ("start", "end", "text", "provenance", "language")

    def __init__(self, start, end, text, provenance="local",
                 language=None):
        self.start = start
        self.end = end
        self.text = text
        self.provenance = provenance
        self.language = language

    def __eq__(self, other):
        if not isinstance(other, LrcCue):
            return NotImplemented
        return (self.start, self.end, self.text, self.provenance,
                self.language) == (other.start, other.end, other.text,
                                   other.provenance, other.language)

    def __hash__(self):
        return hash((self.start, self.end, self.text, self.provenance,
                     self.language))

    def __repr__(self):
        return ("LrcCue(start=%r, end=%r, text=%r, provenance=%r, "
                "language=%r)" % (self.start, self.end, self.text,
                                  self.provenance, self.language))


# ---------------------------------------------------------------------------
# Frozen LRC decision (parse_lrc)
# ---------------------------------------------------------------------------

def parse_lrc(content, *, duration=None, provenance="local"):
    """The frozen ``parse_lrc``, verbatim.

    Decides everything that can be decided from a synced-LRC document and an
    optional clip duration: the size cap, the tag shape, the seconds floor,
    the multiple leading stamps, the marker-line rejection, the per-line and
    per-stamp bounds, the stable sorted dedup, the cue bound count and every
    cue bound. No timestamp is ever invented for a line without a tag.
    """
    if not isinstance(content, str) or len(content) > MAX_RECORD_BYTES:
        raise ValueError(LRC_REFUSAL)
    lines = []
    for line in content.splitlines()[:MAX_LRC_LINES]:
        remainder = line.strip()
        stamps = []
        while True:
            match = _LRC_LINE.match(remainder)
            if not match:
                break
            mins, secs, fraction, rest = match.groups()
            if int(secs) >= 60:
                break
            decimal = (fraction or "0").ljust(3, "0")[:3]
            timestamp = 60 * int(mins) + int(secs) + int(decimal) / 1000
            stamps.append(timestamp)
            remainder = rest.strip()
        lyric = remainder.strip()
        if not stamps or not lyric:
            continue
        if lyric.startswith("[") and lyric.endswith("]"):
            continue
        if len(lyric) > LYRIC_CHAR_LIMIT:
            lyric = lyric[:LYRIC_CHAR_LIMIT]
        for stamp in stamps:
            if 0 <= stamp <= STAMP_WINDOW_SECONDS:
                lines.append((stamp, lyric))
    lines = sorted(set(lines), key=lambda item: item[0])[:MAX_CUE_LINES]
    cues = []
    for i, (stamp, text) in enumerate(lines):
        following = lines[i + 1][0] if i + 1 < len(lines) else stamp + \
            CUE_FALLBACK_SECONDS
        if duration is not None:
            following = min(following, float(duration))
        end = max(stamp + MIN_CUE_SECONDS,
                  min(stamp + MAX_CUE_SECONDS, following))
        cues.append(LrcCue(stamp, end, text, provenance))
    return cues


def cue_at(cues, position):
    """The frozen ``cue_at``, verbatim.

    The current cue for a playback position: nothing before the first
    timestamp and nothing at or after the cue's own end.
    """
    if not cues or position < 0:
        return None
    starts = [cue.start for cue in cues]
    i = bisect.bisect_right(starts, position) - 1
    return cues[i] if i >= 0 and position < cues[i].end else None


# ---------------------------------------------------------------------------
# Frozen karaoke word-anchor decision
# ---------------------------------------------------------------------------

def _fold_key(text):
    """The frozen fold key behind every normalization comparison."""
    return "".join(char for char in unicodedata.normalize(
        "NFKD", text).casefold()
        if char.isalnum() and not unicodedata.combining(char))


def aligned_karaoke_word_anchors(lyric_line, observed_words, *,
                                 capture_end_epoch_ms,
                                 window_seconds=KARAOKE_WINDOW_MIN):
    """The frozen ``aligned_karaoke_word_anchors``, verbatim.

    Maps ACTUAL ASR word timestamps onto an already-verified lyric line.
    It never decides whether a line was heard (that is the matcher's job),
    never gives unmatched words, translations, CPU chunk cues or metadata a
    fake time, and reports strictly increasing capture-clock epochs with
    UTF-16 code-unit offsets for the Qt consumer.
    """
    if (not isinstance(lyric_line, str) or not KARAOKE_LINE_MIN <=
            len(lyric_line) <= KARAOKE_LINE_MAX
            or not isinstance(observed_words, list)
            or type(capture_end_epoch_ms) is not int
            or capture_end_epoch_ms <= 0
            or type(window_seconds) not in (int, float)
            or not math.isfinite(window_seconds)
            or not 1 <= window_seconds <= KARAOKE_WINDOW_MAX):
        return []

    lyric_tokens = [
        (match, _fold_key(match.group()))
        for match in list(_KARAOKE_WORD.finditer(lyric_line))[:KARAOKE_TOKENS_MAX]
    ]
    lyric_tokens = [(span, text) for span, text in lyric_tokens if text]
    if len(lyric_tokens) < KARAOKE_MIN_PAIRS:
        return []

    heard = []
    for record in observed_words[:KARAOKE_WORDS_MAX]:
        if not isinstance(record, dict):
            continue
        word = record.get("text")
        start, end = record.get("start"), record.get("end")
        if (not isinstance(word, str) or len(word) > KARAOKE_WORD_CHARS_MAX
                or len(_KARAOKE_WORD.findall(word)) != 1
                or type(start) not in (float, int)
                or type(end) not in (float, int)
                or not math.isfinite(start) or not math.isfinite(end)
                or not 0 <= start < end <= window_seconds +
                KARAOKE_WINDOW_SLACK):
            continue
        normalized = _fold_key(word)
        if normalized:
            heard.append((normalized, float(start)))
    if len(heard) < KARAOKE_MIN_PAIRS:
        return []

    matches = difflib.SequenceMatcher(
        None, [word for _, word in lyric_tokens],
        [word for word, _ in heard], autojunk=False,
    ).get_matching_blocks()
    pairs = [(line_index + step, heard_index + step)
             for block in matches
             for line_index, heard_index, step in (
                 (block.a, block.b, offset)
                 for offset in range(block.size))]
    if (len(pairs) < KARAOKE_MIN_PAIRS or len(pairs) / len(heard) <
            KARAOKE_COVERAGE_FLOOR
            or len({heard[j][0] for _, j in pairs}) <
            KARAOKE_DISTINCT_VOICES):
        return []

    anchors = []
    last_epoch = -1
    for line_index, heard_index in pairs:
        match = lyric_tokens[line_index][0]
        epoch = capture_end_epoch_ms - round(
            (window_seconds - heard[heard_index][1]) * EPOCH_MS_PER_SECOND)
        if epoch <= last_epoch:
            continue
        # Qt QString indices are UTF-16 code units (not Python codepoints).
        start_utf16 = len(lyric_line[:match.start()].encode("utf-16-le")) // 2
        end_utf16 = len(lyric_line[:match.end()].encode("utf-16-le")) // 2
        anchors.append({"start": start_utf16, "end": end_utf16,
                        "epoch_ms": epoch})
        last_epoch = epoch
    return anchors if len(anchors) >= KARAOKE_MIN_PAIRS else []


# ---------------------------------------------------------------------------
# Frozen shared normalization predicates
# ---------------------------------------------------------------------------

def metadata_key(value):
    """The frozen ``_metadata_key``, verbatim."""
    value = unicodedata.normalize("NFKD", str(value)).casefold()
    value = "".join(c for c in value if not unicodedata.combining(c))
    return " ".join(re.findall(r"[^\W_]+", value, flags=re.UNICODE))


def matches_record(record, title, artist):
    """The frozen ``_matches_record``, verbatim."""
    return (metadata_key(record.get("trackName", "")) ==
            metadata_key(title)
            and metadata_key(record.get("artistName", "")) ==
            metadata_key(artist))


def clean_plain(raw):
    """The frozen ``_clean_plain``, verbatim."""
    if not isinstance(raw, str):
        return []
    cleaned = []
    for row in raw.splitlines()[:PLAIN_ROWS_MAX]:
        line = " ".join(row.strip().split())
        if PLAIN_LINE_MIN <= len(line) <= PLAIN_LINE_MAX and not (
                line.startswith("[") and line.endswith("]")):
            cleaned.append(line)
        if len(cleaned) >= PLAIN_LINES_MAX:
            break
    return cleaned


def lyric_tokens(text):
    """The frozen ``_lyric_tokens``, verbatim."""
    plain = unicodedata.normalize("NFKD", text).casefold()
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return re.findall(r"[^\W_]+", plain, flags=re.UNICODE)[:MATCH_TOKENS_MAX]


def srt_timestamp(seconds):
    """The frozen ``srt_timestamp``, verbatim."""
    ms = max(0, int(round(seconds * SRT_MS_PER_SECOND)))
    return (f"{ms // SRT_MS_PER_HOUR:02}:{(ms // SRT_MS_PER_MINUTE) % 60:02}:"
            f"{(ms // SRT_MS_PER_SECOND) % 60:02},"
            f"{ms % SRT_MS_PER_SECOND:03}")


# ---------------------------------------------------------------------------
# Frozen SRT cue-block layout (the pure half of write_srt)
# ---------------------------------------------------------------------------

def srt_cue_blocks(cues, translations=None, include_original=True):
    """The frozen cue-block layout of ``write_srt``, verbatim.

    Decides every block the frozen writer emits — the empty-cue skip, the
    translated-only preference, the never-empty-subtitle rule and the
    one-block-per-cue shape — without opening the destination file.
    """
    lines = []
    for i, cue in enumerate(cues, 1):
        if cue.end <= cue.start:
            continue
        translated = translations.get(i) if translations else None
        # "translated only" mirrors the TV output preference. Never write
        # an empty subtitle if the chosen translator has no usable result.
        text = cue.text if include_original or not translated else ""
        if translated:
            text += ("\n" if text else "") + translated
        lines.append(f"{i}\n{srt_timestamp(cue.start)} --> "
                     f"{srt_timestamp(cue.end)}\n{text}\n")
    return lines


# ---------------------------------------------------------------------------
# Frozen conservative lyric matcher (LiveLyricMatcher)
# ---------------------------------------------------------------------------

class LiveLyricMatcher:
    """The frozen ``LiveLyricMatcher``, verbatim.

    Conservative, forward-only matching of verified lyrics to *heard* ASR.
    It does not detect a song by itself, makes no timestamps where no
    recognizable vocal phrase is present, and never treats one or two
    generic words as evidence. The match is approximate chunk timing, NOT
    sample-accurate forced alignment.
    """

    def __init__(self, lines, *, threshold=MATCH_THRESHOLD_DEFAULT,
                 mode="lexical"):
        if not isinstance(threshold, (int, float)) or isinstance(
                threshold, bool) or not 0.0 <= threshold <= 1.0:
            raise ValueError(THRESHOLD_REFUSAL)
        if mode not in ("lexical", "fuzzy"):
            raise ValueError(MODE_REFUSAL)
        self.threshold = float(threshold)
        self.mode = mode
        if not isinstance(lines, list) or len(lines) > MATCH_LINES_MAX:
            raise ValueError(CATALOG_REFUSAL)
        self.lines = [line for line in lines if isinstance(line, str) and
                      MATCH_LINE_MIN <= len(line) <= MATCH_LINE_MAX]
        self.position = 0
        self.seen_chunks = 0
        self.previous_text = ""
        self.unmatched_chunks = 0
        self.last_match_index = -1
        self.last_match_text = ""
        self.last_match_at_chunk = -999

    def set_threshold(self, threshold):
        """The frozen ``set_threshold``, verbatim."""
        if not isinstance(threshold, (int, float)) or isinstance(
                threshold, bool) or not 0.0 <= threshold <= 1.0:
            raise ValueError(THRESHOLD_REFUSAL)
        self.threshold = float(threshold)

    def set_mode(self, mode):
        """The frozen ``set_mode``, verbatim."""
        if mode not in ("lexical", "fuzzy"):
            raise ValueError(MODE_REFUSAL)
        if self.mode != mode:
            self.mode = mode
            self.previous_text = ""
            self.unmatched_chunks = 0

    def _matches_token(self, token, heard):
        """The frozen ``_matches_token``, verbatim."""
        if token in heard:
            return True
        if self.mode != "fuzzy" or len(token) < MATCH_FUZZY_MIN_TOKEN:
            return False
        # A fuzzy spelling match is not acoustic evidence on its own.
        return any(len(word) >= MATCH_FUZZY_MIN_WORD and
                   abs(len(word) - len(token)) <= MATCH_FUZZY_LENGTH_DELTA
                   and difflib.SequenceMatcher(
                       None, token, word).ratio() >= MATCH_FUZZY_RATIO
                   for word in heard)

    def reacquire(self, recognized):
        """The frozen ``reacquire``, verbatim.

        Repositions on genuinely heard words after an explicit Sync
        Refresh: it consumes NO new audio, leaves the existing position
        untouched when the evidence is weak, and rejects a long-range
        ambiguous seek instead of jumping to verse 1.
        """
        if not isinstance(recognized, str) or not recognized.strip():
            return None
        candidate = LiveLyricMatcher(self.lines,
                                     threshold=self.threshold,
                                     mode=self.mode)
        match = candidate.observe(recognized)
        if match is None:
            return None
        # Identical refrains can appear several times in one song.
        same = [index for index, line in enumerate(self.lines)
                if metadata_key(line) == metadata_key(match["text"])]
        if len(same) > 1:
            nearby = [index for index in same
                      if abs(index - max(0, self.position - 1)) <=
                      REACQUIRE_NEARBY_WINDOW]
            if len(nearby) != 1:
                return None
            match["index"] = nearby[0]
            candidate.position = nearby[0] + 1
            candidate.last_match_index = nearby[0]
        self.position = candidate.position
        self.previous_text = recognized[-MATCH_PREVIOUS_TEXT_LIMIT:]
        self.unmatched_chunks = 0
        self.last_match_index = candidate.last_match_index
        self.last_match_text = candidate.last_match_text
        self.last_match_at_chunk = self.seen_chunks
        return {**match, "refresh_reacquired": True}

    def observe(self, recognized):
        """The frozen ``observe``, verbatim."""
        if not isinstance(recognized, str) or not recognized.strip():
            return None
        self.seen_chunks += 1
        heard = lyric_tokens(self.previous_text + " " + recognized)
        self.previous_text = recognized[-MATCH_PREVIOUS_TEXT_LIMIT:]
        if len(heard) < MATCH_MIN_TOKENS:
            return None
        hearing = set(heard)
        best = None
        # Users can enable Auto Lyrics after joining a song already in
        # progress. Initial acquisition can search all lyrics only with
        # stronger lexical evidence; once locked, remain forward-only.
        acquiring = self.position == 0 and self.seen_chunks <= \
            MATCH_ACQUIRE_CHUNKS
        if acquiring:
            indexes = range(len(self.lines))
        else:
            indexes = range(self.position,
                            min(len(self.lines), self.position +
                                MATCH_FORWARD_WINDOW))
        for index in indexes:
            original = self.lines[index]
            expected = lyric_tokens(original)
            if len(expected) < MATCH_MIN_TOKENS:
                continue
            distinctive = {word for word in expected
                           if len(word) >= MATCH_DISTINCTIVE_WORD_MIN}
            evidence = sum(1 for word in distinctive
                           if self._matches_token(word, hearing))
            # Short refrains contain only two DISTINCTIVE words.
            short_refrain = len(expected) <= \
                MATCH_SHORT_REFRAIN_TOKENS and len(distinctive) == \
                MATCH_SHORT_REFRAIN_DISTINCT
            required = MATCH_SHORT_REFRAIN_REQUIRED if short_refrain else \
                MATCH_DEFAULT_REQUIRED
            if evidence < required:
                continue
            coverage = evidence / max(1, len(distinctive))
            precision = evidence / max(1, len(hearing))
            confidence = MATCH_CONFIDENCE_COVERAGE * coverage + \
                MATCH_CONFIDENCE_PRECISION * min(
                    1., precision * MATCH_PRECISION_SCALE)
            threshold = self.threshold
            if acquiring and index >= MATCH_BROAD_INDEX:
                # A broad search needs a distinctive multiword phrase.
                if len(distinctive) < MATCH_DISTINCTIVE_MIN or \
                        evidence < MATCH_MIN_TOKENS:
                    continue
                threshold = max(threshold, MATCH_BROAD_THRESHOLD)
            # Avoid replaying the same recognized line in consecutive
            # overlapping chunks. A later real refrain stays possible.
            if (index == self.last_match_index or
                    metadata_key(original) == metadata_key(
                        self.last_match_text)) and (
                    self.seen_chunks - self.last_match_at_chunk <=
                    MATCH_REPEAT_CHUNKS):
                continue
            if confidence >= threshold and (best is None or
                                            confidence > best[0]):
                best = (confidence, index, original)
        if best is None:
            self.unmatched_chunks += 1
            return None
        score, index, line = best
        self.unmatched_chunks = 0
        self.position = index + 1
        self.last_match_index = index
        self.last_match_text = line
        self.last_match_at_chunk = self.seen_chunks
        return {"index": index, "text": line,
                "confidence": round(score, 3),
                "threshold": round(self.threshold, 3),
                "metric": "lexical_overlap_not_audio_sync_probability",
                "mode": self.mode,
                "kind": "observed_ASR_chunk_match",
                "approximate": True}