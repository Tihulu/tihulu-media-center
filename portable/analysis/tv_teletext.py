#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline DVB Teletext decision contracts (candidate for the frozen
``tv.teletext`` row: Kaffeine's built-in Teletext owns the page/PID surface and
the broadcaster descriptors; this surface decides, it never decodes).

The registry row carries the DOC_ONLY baseline label and the anchor
``source/installed-package/kaffeine_next/captions_overlay.py`` (the caption
overlay module, whose class body starts at line 39) — i.e. a documentation
anchor with no located teletext source. The frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` nevertheless carries REAL
teletext implementations, and their pure decision halves are ported here,
decision for decision, table for table, guard order for guard order and
string for string:

* ``source/installed-package/kaffeine_next/teletext_match.py`` (frozen ref
  ``7821769…``, blob ``f70b6a6fe511d75d73eed3190d900b3512f2bb72``) — the
  continuous, bounded DVB Teletext versus spoken-audio ASR audit, the
  mechanism that keeps unverified broadcaster captions off the screen:

  * the bounded tokenizer (``[:120]`` tokens, NFKC + casefold, word
    characters only), ported as ``speech_tokens`` with
    ``MAX_SPEECH_TOKENS``;
  * the connector-word table, the words that can never prove
    audio-to-subtitle identity, ported as ``CONNECTOR_WORDS``;
  * the language comparison gate (DVB ISO3, Whisper ISO2 and NLLB script
    tags compare equally; ``auto``/``und`` are not languages), ported as
    ``spoken_language_code`` with the transcribed frozen
    ``language_codes.language_code`` validator it calls;
  * the verdict decision (``matching`` / ``conflicting`` / ``unknown``),
    with the frozen thresholds ``.55`` similarity, ``.65`` lexical with
    ``.4`` common, the ``.12``/``.38`` conflict pair, the 5-token minimum
    and the 4-character / 3-word content rules, ported as ``compare_text``;
  * the audit state machine with its hysteretic recovery, ported as
    ``TeletextAudit``: the four frozen limits and their
    ``ValueError`` refusal, the three remembered neighbouring clips, the
    one-clip adjacency rule (a remembered line further than one capture
    away is STALE), the double-check recovery, every status sentence and
    every reason sentence, and the four frozen terminal outcomes
    (``missing``, ``switched``, ``recovered``, ``delayed``);
* ``source/installed-package/kaffeine_next/subtitle_tracks.py`` (frozen ref
  ``7821769…``, blob ``06026044214cc186596268948dca8a63e064ae2b``) — the
  broadcast-signalled Teletext page discovery, read from the copied
  service's PAT/PMT:

  * the frozen language table, ported as ``LANGUAGE``;
  * the frozen teletext page decode (teletext_descriptor ``0x56``, type
    ``0x02`` or ``0x05``, magazine ``& 7 or 8``, BCD page, the frozen
    ``100 <= page <= 899`` bound), the frozen track ordering
    (``language, page, pid, hearing_impaired``) and the frozen
    ``TeletextTrack`` table shape, ported inside ``TeletextSubtitleDiscovery``
    and ``TeletextTrack``;
  * the frozen PSI validation and bounds — 188-byte alignment, sync byte
    ``0x47``, transport-error skip, PID and adaptation-field-control
    gating, the continuity-counter discontinuity drop, the pointer-field
    arithmetic, the 4096-byte section-buffer cap, the
    ``9 <= section_length <= 1021`` bound and the CRC-32/MPEG-2 check —
    ported verbatim as ``mpeg_crc32`` and the ``offer``/``_feed`` halves;
  * the frozen "never guess whose subtitles they are" PAT decision (a
    preferred service must match, a single program is used, an ambiguous
    multiplex publishes NOTHING), ported in ``TeletextAudit``'s sibling
    ``TeletextSubtitleDiscovery._pat``;
* ``source/installed-package/tv_center/captions.py`` (frozen ref
  ``7821769…``, blob ``2e0714110832c6cfe7521563cbb5dfa964295968``) — the
  libzvbi teletext page selection of the Text Center side:

  * the frozen page bound ``100 <= page <= 899`` or the literal
    ``subtitle`` selector, ported as ``teletext_page_allowed`` with the
    frozen refusal sentence;
  * the frozen "never fall back to another language/PID after a user's
    selection" stream decision, ported as ``teletext_stream_index``;
* ``source/installed-package/kaffeine_next/patch_upstream.py`` (frozen ref
  ``7821769…``, blob ``e5de236e7c8fde637ea8d3264c6abd52a3d1d351``),
  ``README.md`` (blob ``33f9224d48e3a01d2f9acec864f02eda4eee6031``, the
  row's own baseline anchor) and ``TV_CAPTION_CHANNEL_TRANSITIONS.md``
  (blob ``a4b69bc39930f8b218bd776238f727ec6f7fe859``) — the frozen
  capability statements, quoted as ``BUILT_IN_TELETEXT_NOTE``,
  ``ONE_INTERFACE_NOTE``, ``CAPTION_AND_TELETEXT_NOTE``,
  ``TELETEXT_DESCRIPTOR_NOTE``, ``TELETEXT_REMAINS_READABLE_NOTE``,
  ``OWNED_BY_ORIGINAL_PROVIDERS_NOTE``, ``PAGE_REVERTS_NOTE``,
  ``CAPTION_MENU_LABEL``, ``CAPTION_SOCKET_NOTE`` and
  ``VERIFICATION_NOTE``.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported decision is an
  exact transcription of the frozen anchor: identical thresholds and
  bounds, identical status and reason sentences (the frozen ``·`` and
  ``±`` characters included), identical table entries, identical guard
  order and identical section arithmetic. The offline suite proves it by
  executing the frozen Python anchors on the SAME synthetic inputs and
  comparing the answers exactly: the frozen ``teletext_match.compare_text``
  / ``TeletextAudit``, the frozen ``subtitle_tracks.TeletextSubtitleDiscovery``
  and the frozen ``tv_center/captions`` page guard and stream decision
  all run directly, and every frozen C++ line, constant and guard order is
  quoted from the blob's own source text (the Qt halves cannot execute in
  Python, so their parity is verbatim presence plus an arithmetic
  reference of the quoted expressions, stated explicitly in the suite).
* **Synthetic input only.** No tuner, no ``/dev/dvb``, no DVB device
  manager, no socket, no ``$XDG_RUNTIME_DIR`` read, no MPEG-TS stream from
  a device, no libzvbi, no ffmpeg/ffprobe, no Qt, no fuser, no subprocess,
  no HOME, no network and no owner data is read, started or required:
  captions are plain strings, pages are plain integers, refusals are
  plain sentences and PSI sections are synthetic byte strings built by
  the test itself.
* **The decoders and the file halves stay in Kaffeine and TEXT CENTER.**
  The libzvbi page decode, the ffmpeg/ffprobe invocation, the socket
  datagram receive, the overlay rendering and the marker read are the
  quoted mechanism: this surface decides the verdict, the probe cadence,
  the fallback and recovery branches, the teletext page table and
  ordering, the PSI bounds and the page/stream selection, and never
  touches a device, a settings file, a media file or a subprocess.
* **Nothing is invented.** The three verdicts, the four audit limits, the
  two remembered-clip rules, the 100–899 page window, the ``0x56``
  descriptor types and every status sentence are the frozen constants. No
  extra language is offered, no unverified page is presented as a
  subtitle, no corpus similarity is upgraded into semantic proof, and an
  unrelated-language caption set is never reported as conflicting —
  exactly like the frozen anchor.
* **Standard library only** (``re``, ``unicodedata``, ``difflib``,
  ``collections`` and ``dataclasses``) — and no import of the protected
  snapshot at runtime: the frozen blobs are a TEST reference, never a
  runtime dependency.

This is an offline contract surface. It is NOT a teletext decode, NOT a
subtitle selection and NOT proof of reception: the actual libzvbi page
decode, the real RF reception and the overlay presentation remain
separate owner-authorized acceptance gates. The channel handoff that
follows a retune is the shipped ``channel_handoff`` row, and the ASR word
cue / caption queue rows own ``captions_overlay.py``'s queue and cue
halves; both are deliberately NOT duplicated here.

A deliberate, documented overlap: the transcribed ``language_codes``
validator and its ``ISO_639_1`` / ``LANGUAGE_ALIASES`` tables transcribe
the same frozen ``tv_center/language_codes.py`` anchor that
``translation_market.py`` also transcribes, because this row's
``spoken_language_code`` gate IS the frozen ``_normalize_spoken_lang``
call. No decision differs between the two transcriptions, and both are
parity-tested against the frozen function itself.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from difflib import SequenceMatcher
import re
import unicodedata

# ---------------------------------------------------------------------------
# Frozen constants (teletext_match.py, 7821769…)
# ---------------------------------------------------------------------------

# The frozen decision outcomes, quoted verbatim.
VERDICT_MATCHING = "matching"
VERDICT_CONFLICTING = "conflicting"
VERDICT_UNKNOWN = "unknown"
VERDICT_DELAYED = "delayed"
VERDICT_MISSING = "missing"

# The frozen audit terminal outcomes, quoted verbatim.
OUTCOME_SWITCHED = "switched"
OUTCOME_RECOVERED = "recovered"

# The frozen tokenizer bound: at most 120 tokens are compared.
MAX_SPEECH_TOKENS = 120

# The frozen similarity / lexical evidence thresholds.
SIMILARITY_MATCH_MIN = 0.55
LEXICAL_MATCH_MIN = 0.65
COMMON_MATCH_MIN = 0.40
LEXICAL_CONFLICT_MAX = 0.12
SIMILARITY_CONFLICT_MAX = 0.38

# The frozen content-word rules.
MIN_TEXT_TOKENS = 5
CONTENT_WORD_MIN_LENGTH = 4
CONFLICT_CONTENT_WORDS = 3

# The frozen audit limits (the ``TeletextAudit.__init__`` defaults).
DEFAULT_MAXIMUM = 4
DEFAULT_REQUIRED_CONFLICTS = 3
DEFAULT_PROBE_INTERVAL = 3
DEFAULT_REQUIRED_RECOVERIES = 2

# The frozen remembered-neighbour bound and the frozen per-clip text bound.
REMEMBERED_CLIPS = 3
REMEMBERED_TEXT_CHARS = 2500

# The frozen limits refusal, verbatim.
AUDIT_LIMITS_REFUSAL = "Teletext audit limits must be positive"

# The frozen status sentences, quoted verbatim including the ``·`` separator.
STATUS_CHECKING = "TELETEXT · CHECKING"
STATUS_SYNCED = "TELETEXT · SYNCED"
STATUS_DELAY_CHECK = "TELETEXT · DELAY CHECK"
STATUS_MISMATCH = "TELETEXT · MISMATCH"
STATUS_ASR_FALLBACK = "WHISPER · AUTO FALLBACK"

# The frozen reason sentences, quoted verbatim. The two counting reasons
# keep the frozen f-string shape and fill the live counters.
REASON_WAITING = "waiting for actual broadcaster speech"
REASON_NO_TEXT = "No usable broadcaster subtitle text; Whisper active"
REASON_RECHECKING = "Rechecking broadcaster captions against live audio"
REASON_RECOVERED = "Recovered; two verified matching audio checks"
REASON_NO_VERIFICATION = "No reliable same-language spoken verification yet"
REASON_REQUESTED_MISMATCH = "Confirmed repeated Teletext/speech mismatch"
REASON_DELAY = ("Neighbouring real speech suggests ±1 capture lag "
                "({delayed_count}/{required_conflicts}); checking "
                "timeline, actual DAC/video PTS not calibrated")
REASON_PTS_UNCALIBRATED = ("Repeated Teletext delay with no reliable measured "
                           "PTS correction; using heard Whisper until "
                           "corroborated again")
REASON_MISMATCH_COUNT = "{conflicts}/{required_conflicts} independent mismatches"
REASON_SYNCED = "Current caption text corroborated by real speech"

# High-frequency connector words cannot prove audio-to-subtitle identity
# (teletext_match.py, 7821769…), quoted verbatim as a frozen set.
CONNECTOR_WORDS = frozenset("""
der die das den dem des ein eine einer eines einem und oder aber über auf
ist sind war waren wird werden nicht mit von aus für im in am an zum zur
dass weil wie was wer wo wenn wir ihr sie er es ich du mir dir ja nein
the and with from that this have were will about there for you are they
bir ve ile için ama gibi olan daha çok bu şu biz siz onlar ben sen var yok
""".split())


# ---------------------------------------------------------------------------
# Frozen language validation (tv_center/language_codes.py, 7821769…)
# ---------------------------------------------------------------------------
# Transcribed because the frozen ``_normalize_spoken_lang`` calls it. The
# same frozen anchor is transcribed by ``translation_market.py``; that
# overlap is deliberate and parity-tested against the frozen function.

# The frozen ISO 639-1 vocabulary (language_codes.py, 7821769…). Invalid
# placeholders such as 'zz' are rejected rather than being mistaken for a
# language whose model is unavailable.
ISO_639_1 = frozenset("""
aa ab ae af ak am an ar as av ay az ba be bg bh bi bm bn bo br bs
ca ce ch co cr cs cu cv cy da de dv dz ee el en eo es et eu fa ff
fi fj fo fr fy ga gd gl gn gu gv ha he hi ho hr ht hu hy hz ia id
ie ig ii ik io is it iu ja jv ka kg ki kj kk kl km kn ko kr ks ku
kv kw ky la lb lg li ln lo lt lu lv mg mh mi mk ml mn mr ms mt my
na nb nd ne ng nl nn no nr nv ny oc oj om or os pa pi pl ps pt qu
rm rn ro ru rw sa sc sd se sg si sk sl sm sn so sq sr ss st su sv
sw ta te tg th ti tk tl tn to tr ts tt tw ty ug uk ur uz ve vi vo
wa wo xh yi yo za zh zu
""".split())

# Common TV-language ISO-639-2 aliases map to the ISO-639-1 code used by
# Argos. Other valid 3-letter language codes are kept unchanged.
LANGUAGE_ALIASES = {
    "deu": "de", "ger": "de", "eng": "en", "tur": "tr",
    "fra": "fr", "fre": "fr", "spa": "es", "ita": "it",
    "nld": "nl", "dut": "nl", "pol": "pl", "por": "pt",
    "rus": "ru", "ukr": "uk", "ara": "ar", "zho": "zh",
    "chi": "zh", "jpn": "ja", "kor": "ko", "hin": "hi",
    "swe": "sv", "nor": "no", "dan": "da", "fin": "fi",
    "ell": "el", "gre": "el", "ces": "cs", "cze": "cs",
    "ron": "ro", "rum": "ro", "hun": "hu", "slk": "sk",
    "slo": "sk", "bul": "bg", "hrv": "hr", "srp": "sr",
    "cat": "ca", "heb": "he", "ind": "id", "vie": "vi",
    "tha": "th",
}

# The frozen ``language_code()`` shapes: a bare ISO 2/3-letter code.
_ISO_CODE = re.compile(r"[a-z]{2,3}")

# The two frozen non-language sentinels a spoken language may not be.
NON_LANGUAGE_CODES = ("auto", "und")


def language_code(code):
    """The frozen ``language_code`` validator, transcribed verbatim.

    A non-string is refused, the trimmed value is lower-cased, ``-``
    becomes ``_``, only a 2/3-letter ISO shape is accepted, the frozen
    alias table is applied and a 2-letter result outside the frozen
    ISO 639-1 vocabulary is refused. Placeholders such as ``zz`` are
    rejected rather than treated as a language whose model is unavailable.
    The NLLB script-tag branch is not transcribed: the teletext gate
    strips the tag itself before calling this, and the only caller here
    is the frozen ``_normalize_spoken_lang``.
    """
    if not isinstance(code, str):
        raise ValueError("Choose an ISO language code such as es, pl, ar or ja")
    value = code.strip()
    value = value.lower().replace("-", "_")
    if not _ISO_CODE.fullmatch(value):
        raise ValueError("Language must be a 2/3-letter ISO code; NLLB also "
                          "accepts eng_Latn")
    normalized = LANGUAGE_ALIASES.get(value, value)
    if len(normalized) == 2 and normalized not in ISO_639_1:
        raise ValueError(f"Unknown ISO language code: {value}")
    return normalized


# ---------------------------------------------------------------------------
# Frozen Teletext-versus-speech audit decisions (teletext_match.py)
# ---------------------------------------------------------------------------

def speech_tokens(text):
    """The frozen ``_tokens`` bound, verbatim.

    NFKC-normalized, case-folded word characters only, capped at 120
    tokens. The cap is what keeps the comparison bounded on a 6-second
    clip; the word-character rule is what keeps punctuation, escapes and
    page-furniture out of the evidence.
    """
    clean = unicodedata.normalize("NFKC", str(text or "")).casefold()
    return re.findall(r"[^\W_]+", clean, flags=re.UNICODE)[:MAX_SPEECH_TOKENS]


def spoken_language_code(value):
    """The frozen ``_normalize_spoken_lang`` decision, verbatim.

    DVB ISO3 codes, Whisper ISO2 codes and NLLB script tags compare
    equally, so ``deu``, ``de`` and ``deu_Latn`` are one language. A
    non-string, an invalid ISO code and the two non-language sentinels
    (``auto`` is a speech-detection mode, ``und`` is the DVB "undefined")
    all answer ``None``: an absent language is never a guessed language.
    """
    if not isinstance(value, str):
        return None
    value = value.strip()
    if "_" in value and len(value.split("_", 1)[0]) == 3:
        value = value.split("_", 1)[0]
    try:
        normalized = language_code(value)
    except ValueError:
        return None
    return normalized if normalized not in NON_LANGUAGE_CODES else None


def compare_text(teletext, spoken, teletext_language, spoken_language):
    """The frozen verdict decision: matching/conflicting/unknown only.

    Not a semantic and not a timestamp guarantee. The language gate comes
    first: a caption set in a different language than the heard audio
    stays UNKNOWN rather than being reported as a false mismatch, so
    translated or unrelated-language subtitles are never confused with a
    broadcaster error. Then the evidence bounds: fewer than five tokens on
    either side is UNKNOWN. Only then do the frozen thresholds apply —
    a strong lexical match, or a combined similarity plus shared-word
    score, is MATCHING; three or more content words on both sides with
    almost no overlap is CONFLICTING; everything between stays UNKNOWN.
    """
    broadcaster_lang = spoken_language_code(teletext_language)
    audio_lang = spoken_language_code(spoken_language)
    if not broadcaster_lang or not audio_lang or broadcaster_lang != audio_lang:
        return VERDICT_UNKNOWN
    a, b = speech_tokens(teletext), speech_tokens(spoken)
    if len(a) < MIN_TEXT_TOKENS or len(b) < MIN_TEXT_TOKENS:
        return VERDICT_UNKNOWN
    common = len(set(a) & set(b)) / max(1, min(len(set(a)), len(set(b))))
    similarity = SequenceMatcher(None, a, b, autojunk=False).ratio()
    content_a = {w for w in a if len(w) >= CONTENT_WORD_MIN_LENGTH
                 and w not in CONNECTOR_WORDS}
    content_b = {w for w in b if len(w) >= CONTENT_WORD_MIN_LENGTH
                 and w not in CONNECTOR_WORDS}
    lexical = (len(content_a & content_b) /
               max(1, min(len(content_a), len(content_b))))
    if similarity >= SIMILARITY_MATCH_MIN or (lexical >= LEXICAL_MATCH_MIN
                                              and common >= COMMON_MATCH_MIN):
        return VERDICT_MATCHING
    if (len(content_a) >= CONFLICT_CONTENT_WORDS
            and len(content_b) >= CONFLICT_CONTENT_WORDS
            and lexical <= LEXICAL_CONFLICT_MAX
            and similarity < SIMILARITY_CONFLICT_MAX):
        return VERDICT_CONFLICTING
    return VERDICT_UNKNOWN


class TeletextAudit:
    """The frozen hysteretic Teletext-versus-speech audit, verbatim.

    Initial and periodic speech probes with hysteretic recovery. On
    fallback ASR continues every clip; the old Teletext is sampled only
    periodically. Two independent matching checks are required to return.
    ``delayed`` is a suspected caption shift, NOT measured video/audio PTS.
    """

    def __init__(self, maximum=DEFAULT_MAXIMUM,
                 required_conflicts=DEFAULT_REQUIRED_CONFLICTS,
                 probe_interval=DEFAULT_PROBE_INTERVAL,
                 required_recoveries=DEFAULT_REQUIRED_RECOVERIES):
        if min(maximum, required_conflicts, probe_interval,
               required_recoveries) < 1:
            raise ValueError(AUDIT_LIMITS_REFUSAL)
        self.maximum = maximum
        self.required_conflicts = required_conflicts
        self.probe_interval = probe_interval
        self.required_recoveries = required_recoveries
        self.reset()

    def reset(self):
        self.attempts = 0
        self.conflicts = 0
        self.delayed_count = 0
        self.prefer_asr = False
        self.complete = False
        self.clips = 0
        self.recoveries = 0
        self.last_verdict = VERDICT_UNKNOWN
        self.last_reason = REASON_WAITING
        self.status = STATUS_CHECKING
        self._previous = deque(maxlen=REMEMBERED_CLIPS)

    def mark_clip(self):
        """Call exactly once per selected-service capture, not per UI tick."""
        self.clips += 1

    def needs_probe(self):
        # After any discrepancy, sample adjacent captures until stable;
        # otherwise use low-cost periodic probes throughout the programme.
        return (self.clips <= self.maximum or
                self.last_verdict in (VERDICT_CONFLICTING, VERDICT_DELAYED,
                                      VERDICT_MISSING) or
                self.clips % self.probe_interval == 0)

    def missing(self):
        self.prefer_asr = True
        self.delayed_count = 0
        self.recoveries = 0
        self.last_verdict = VERDICT_MISSING
        self.last_reason = REASON_NO_TEXT
        self.status = STATUS_ASR_FALLBACK
        return VERDICT_MISSING

    def observe(self, teletext, spoken, source_lang, speech_lang):
        # Direct audit consumers may supply one observed clip at a time,
        # without calling mark_clip(). The live CaptionTap already calls
        # mark_clip() once before each decoding window. Never double-count.
        if self.clips <= self.attempts:
            self.mark_clip()
        verdict = compare_text(teletext, spoken, source_lang, speech_lang)
        if verdict == VERDICT_CONFLICTING:
            # Speech and Teletext may be one capture apart. Check bounded
            # neighbouring verified snippets before calling a mismatch.
            for (prior_teletext, prior_spoken, prior_source, prior_speech,
                    prior_clip) in self._previous:
                # A six-second adjacent clip might be a subtitle delay;
                # a remembered line from 18–36 seconds ago is STALE, not
                # evidence to keep retaining unrelated programme captions.
                if self.clips - prior_clip != 1:
                    continue
                if (compare_text(teletext, prior_spoken, source_lang,
                                 prior_speech) == VERDICT_MATCHING or
                        compare_text(prior_teletext, spoken, prior_source,
                                     speech_lang) == VERDICT_MATCHING):
                    verdict = VERDICT_DELAYED
                    break
        if spoken and teletext:
            self._previous.append((str(teletext)[:REMEMBERED_TEXT_CHARS],
                                   str(spoken)[:REMEMBERED_TEXT_CHARS],
                                   source_lang, speech_lang, self.clips))
        self.attempts += 1
        self.last_verdict = verdict
        if self.prefer_asr:
            # Never return to old subtitles on one lucky matching phrase.
            if verdict == VERDICT_MATCHING:
                self.recoveries += 1
                if self.recoveries >= self.required_recoveries:
                    self.prefer_asr = False
                    self.conflicts = 0
                    self.recoveries = 0
                    self.status = STATUS_SYNCED
                    self.last_reason = REASON_RECOVERED
                    return OUTCOME_RECOVERED
            elif verdict != VERDICT_UNKNOWN:
                self.recoveries = 0
            self.status = STATUS_ASR_FALLBACK
            self.last_reason = REASON_RECHECKING
            return verdict
        if verdict == VERDICT_MATCHING:
            self.conflicts = 0
            self.delayed_count = 0
            self.complete = True
            self.status = STATUS_SYNCED
            self.last_reason = REASON_SYNCED
        elif verdict == VERDICT_DELAYED:
            self.conflicts = 0
            self.delayed_count += 1
            self.status = STATUS_DELAY_CHECK
            self.last_reason = REASON_DELAY.format(
                delayed_count=self.delayed_count,
                required_conflicts=self.required_conflicts)
            if self.delayed_count >= self.required_conflicts:
                # Exact audio/video PTS calibration isn't available here.
                # Never continue showing confirmed delayed programme text
                # indefinitely or claim a fabricated subtitle correction.
                self.prefer_asr = True
                self.complete = True
                self.recoveries = 0
                self.status = STATUS_ASR_FALLBACK
                self.last_reason = REASON_PTS_UNCALIBRATED
                return OUTCOME_SWITCHED
        elif verdict == VERDICT_CONFLICTING:
            self.delayed_count = 0
            self.conflicts += 1
            self.status = STATUS_MISMATCH
            self.last_reason = REASON_MISMATCH_COUNT.format(
                conflicts=self.conflicts,
                required_conflicts=self.required_conflicts)
            if self.conflicts >= self.required_conflicts:
                self.prefer_asr = True
                self.complete = True
                self.recoveries = 0
                self.status = STATUS_ASR_FALLBACK
                self.last_reason = REASON_REQUESTED_MISMATCH
                return OUTCOME_SWITCHED
        else:
            self.last_reason = REASON_NO_VERIFICATION
            if self.status != STATUS_SYNCED:
                self.status = STATUS_CHECKING
        return verdict


# ---------------------------------------------------------------------------
# Frozen broadcast-signalled teletext page tables (subtitle_tracks.py)
# ---------------------------------------------------------------------------

# The frozen declared-language table, quoted verbatim: a broadcaster's
# own ISO 639 language, mapped to the source hint this surface offers.
LANGUAGE = {
    "deu": "de", "ger": "de", "de": "de",
    "eng": "en", "en": "en",
    "tur": "tr", "tr": "tr",
    "fra": "fr", "fre": "fr", "fr": "fr",
    "spa": "es", "es": "es", "ita": "it", "it": "it",
    "nld": "nl", "dut": "nl", "pol": "pl", "por": "pt", "rus": "ru",
    "ukr": "uk", "ara": "ar",
}

# The frozen teletext page window shared by both frozen anchors.
TELETEXT_PAGE_MIN = 100
TELETEXT_PAGE_MAX = 899

# The frozen descriptor tag and the two frozen selectable subtitle types.
TELETEXT_DESCRIPTOR_TAG = 0x56
TELETEXT_SUBTITLE_KINDS = (2, 5)

# The frozen PSI bounds: the aligned 188-byte datagram, the section-length
# window, the section-buffer cap and the sync byte.
TS_PACKET_BYTES = 188
TS_SYNC_BYTE = 0x47
SECTION_LENGTH_MIN = 9
SECTION_LENGTH_MAX = 1021
SECTION_BUFFER_MAX_BYTES = 4096
PAT_TABLE_ID = 0x00
PMT_TABLE_ID = 0x02


@dataclass(frozen=True)
class TeletextTrack:
    """The frozen ``TeletextTrack`` table shape, verbatim."""
    pid: int
    page: int
    language: str
    hearing_impaired: bool = False

    @property
    def language_hint(self):
        return LANGUAGE.get(self.language.lower())

    @property
    def display(self):
        return (f"{self.language.upper()} · Teletext {self.page} · PID {self.pid}"
                + (" · hearing impaired" if self.hearing_impaired else ""))

    def as_dict(self):
        return {"pid": self.pid, "page": self.page,
                "language": self.language, "source_hint": self.language_hint,
                "hearing_impaired": self.hearing_impaired,
                "label": self.display}


@dataclass(frozen=True)
class BroadcastAudioTrack:
    """The frozen ``BroadcastAudioTrack`` table shape, verbatim.

    Collected by the SAME frozen PMT pass that collects the teletext
    tracks, so it is transcribed with them: separating the two halves
    would change the frozen ``_pmt`` decision. Choosing one is the shipped
    audio-selection row and is NOT ported here.
    """
    pid: int
    language: str
    visual_impaired: bool = False

    def as_dict(self):
        return {
            "pid": self.pid, "language": self.language,
            "source_hint": LANGUAGE.get(self.language.lower()),
            "visual_impaired": self.visual_impaired,
            "label": (f"{self.language.upper()} · Audio PID {self.pid}" +
                      (" · audio description" if self.visual_impaired else "")),
        }


def mpeg_crc32(data):
    """The frozen CRC-32/MPEG-2 check, verbatim.

    A section whose CRC does not resolve to zero is silently dropped, so a
    corrupt or foreign section can never publish a teletext page. This is
    the only checksum the frozen parser accepts.
    """
    result = 0xffffffff
    for byte in data:
        result ^= byte << 24
        for _ in range(8):
            result = ((result << 1) ^
                      (0x04c11db7 if result & 0x80000000 else 0)) & 0xffffffff
    return result


class TeletextSubtitleDiscovery:
    """The frozen broadcast-signalled teletext page discovery, verbatim.

    Accumulate bounded PSI sections across packets and datagrams. Does not
    interpret unverified pages as subtitles. PAT/PMT CRC, lengths,
    transport errors and section continuation are checked before
    publishing. Only the teletext descriptor's own type 2 or type 5 pages
    become selectable captions; a news page is never offered as speech.
    """

    def __init__(self):
        self.service_id = None
        self.pmt_pid = None
        self.tracks = ()
        self.audio_tracks = ()
        self._buffers = {}
        self._continuity = {}

    def clear(self):
        self.service_id = None
        self.pmt_pid = None
        self.tracks = ()
        self.audio_tracks = ()
        self._buffers.clear()
        self._continuity.clear()

    def snapshot(self):
        return [t.as_dict() for t in self.tracks]

    def snapshot_audio(self):
        return [t.as_dict() for t in self.audio_tracks]

    def offer(self, chunk, preferred_service_id=None):
        # Kaffeine usually sends a selected-service TS. If its PAT still
        # includes more than one service, prefer the real tuned program ID
        # rather than mixing tracks from a neighbouring channel.
        self._preferred = preferred_service_id
        old = (self.service_id, self.pmt_pid, self.tracks, self.audio_tracks)
        if not isinstance(chunk, bytes) or len(chunk) % TS_PACKET_BYTES:
            return False
        for i in range(0, len(chunk), TS_PACKET_BYTES):
            packet = chunk[i:i + TS_PACKET_BYTES]
            if packet[0] != TS_SYNC_BYTE or packet[1] & 0x80:
                continue
            pid = ((packet[1] & 0x1f) << 8) | packet[2]
            if pid not in (0, self.pmt_pid):
                continue
            afc = (packet[3] >> 4) & 3
            if afc not in (1, 3):
                continue
            start = 4
            if afc == 3:
                if start >= TS_PACKET_BYTES:
                    continue
                start += packet[4] + 1
            if start >= TS_PACKET_BYTES:
                continue
            cc = packet[3] & 15
            previous = self._continuity.get(pid)
            self._continuity[pid] = cc
            if previous is not None and cc != ((previous + 1) & 15):
                self._buffers.pop(pid, None)
            payload = packet[start:]
            if packet[1] & 0x40:
                if not payload:
                    continue
                pointer = payload[0]
                if 1 + pointer > len(payload):
                    self._buffers.pop(pid, None)
                    continue
                if pointer and pid in self._buffers:
                    self._feed(pid, payload[1:1 + pointer])
                self._buffers.pop(pid, None)
                self._feed(pid, payload[1 + pointer:])
            elif pid in self._buffers:
                self._feed(pid, payload)
        return old != (self.service_id, self.pmt_pid, self.tracks,
                       self.audio_tracks)

    def _feed(self, pid, content):
        if not content:
            return
        buf = self._buffers.setdefault(pid, bytearray())
        buf.extend(content)
        if len(buf) > SECTION_BUFFER_MAX_BYTES:
            buf.clear()
            return
        while len(buf) >= 3:
            if buf[0] == 0xff:
                buf.clear()
                break
            length = ((buf[1] & 0x0f) << 8) | buf[2]
            if length < SECTION_LENGTH_MIN or length > SECTION_LENGTH_MAX:
                buf.clear()
                break
            total = 3 + length
            if len(buf) < total:
                break
            section = bytes(buf[:total])
            del buf[:total]
            if mpeg_crc32(section) != 0:
                continue
            if pid == 0 and section[0] == PAT_TABLE_ID:
                self._pat(section)
            elif pid == self.pmt_pid and section[0] == PMT_TABLE_ID:
                self._pmt(section)

    def _pat(self, section):
        end = len(section) - 4
        if end < 12:
            return
        programs = []
        for i in range(8, end - 3, 4):
            service = (section[i] << 8) | section[i + 1]
            pid = ((section[i + 2] & 0x1f) << 8) | section[i + 3]
            if service:
                programs.append((service, pid))
        if not programs:
            return
        preferred = getattr(self, "_preferred", None)
        if preferred is not None:
            matches = [entry for entry in programs if entry[0] == preferred]
            if not matches:
                self.tracks = ()
                self.audio_tracks = ()
                return
            service, pmt_pid = matches[0]
        elif len(programs) == 1:
            service, pmt_pid = programs[0]
        else:
            # Never guess whose subtitles they are in a multiplex.
            self.tracks = ()
            self.audio_tracks = ()
            return
        if (service, pmt_pid) != (self.service_id, self.pmt_pid):
            self.service_id, self.pmt_pid = service, pmt_pid
            self.tracks = ()
            self.audio_tracks = ()
            self._buffers = {0: self._buffers.get(0, bytearray())}
            self._continuity.pop(pmt_pid, None)

    def _pmt(self, section):
        if len(section) < 16:
            return
        program = (section[3] << 8) | section[4]
        if program != self.service_id:
            return
        program_info_len = ((section[10] & 0x0f) << 8) | section[11]
        start = 12 + program_info_len
        end = len(section) - 4
        if start > end:
            return
        tracks = set()
        audio_tracks = set()
        i = start
        while i + 5 <= end:
            stream_type = section[i]
            audio_languages = []
            private_audio = False
            pid = ((section[i + 1] & 0x1f) << 8) | section[i + 2]
            desc_len = ((section[i + 3] & 0x0f) << 8) | section[i + 4]
            desc_end = i + 5 + desc_len
            if desc_end > end:
                return
            desc_at = i + 5
            while desc_at + 2 <= desc_end:
                tag = section[desc_at]
                size = section[desc_at + 1]
                entry_start = desc_at + 2
                entry_end = entry_start + size
                if entry_end > desc_end:
                    break
                if tag == 0x0a and size % 4 == 0:
                    # ISO 639 audio-language descriptor; type=3 denotes
                    # audio intended for visually impaired listeners.
                    for j in range(entry_start, entry_end, 4):
                        raw = section[j:j + 3]
                        if all(97 <= byte <= 122 for byte in raw):
                            audio_languages.append((raw.decode("ascii"),
                                                    section[j + 3] == 3))
                if tag in (0x6a, 0x7a, 0x7c, 0x7b):
                    # AC-3, enhanced AC-3 and AAC descriptor signalled
                    # inside a private-data elementary stream.
                    private_audio = True
                if tag == TELETEXT_DESCRIPTOR_TAG and size % 5 == 0:
                    for j in range(entry_start, entry_end, 5):
                        raw = section[j:j + 3]
                        if not all(97 <= b <= 122 for b in raw):
                            continue
                        language = raw.decode("ascii")
                        kind = section[j + 3] >> 3
                        mag = section[j + 3] & 7 or 8
                        bcd = section[j + 4]
                        tens, units = bcd >> 4, bcd & 15
                        page = mag * 100 + tens * 10 + units
                        if (kind in TELETEXT_SUBTITLE_KINDS and tens <= 9
                                and units <= 9
                                and TELETEXT_PAGE_MIN <= page <= TELETEXT_PAGE_MAX):
                            tracks.add(TeletextTrack(pid, page, language,
                                                     hearing_impaired=kind == 5))
                desc_at = entry_end
            # Only advertise identified audio types. In particular, DVB
            # private-stream type 0x06 also carries Teletext, not just AC3.
            if stream_type in (0x03, 0x04, 0x0f, 0x11, 0x81) or (
                    stream_type == 0x06 and private_audio):
                for language, descriptive in (audio_languages or [("und", False)]):
                    audio_tracks.add(BroadcastAudioTrack(pid, language,
                                                         descriptive))
            i = desc_end
        self.tracks = tuple(sorted(
            tracks, key=lambda t: (t.language, t.page, t.pid, t.hearing_impaired)))
        self.audio_tracks = tuple(sorted(
            audio_tracks, key=lambda t: (t.language, t.visual_impaired, t.pid)))


# ---------------------------------------------------------------------------
# Frozen teletext page and stream selection (tv_center/captions.py)
# ---------------------------------------------------------------------------

# The frozen page refusal sentence, verbatim: a page is either the frozen
# broadcaster-marked selector or a page inside the frozen window.
TELETEXT_PAGE_REFUSAL = "Teletext page must be 100-899 or 'subtitle'"

# The frozen libzvbi selector for broadcaster-marked caption pages.
TELETEXT_SUBTITLE_SELECTOR = "subtitle"


def teletext_page_allowed(page):
    """The frozen ``teletext_from_clip`` page gate, verbatim.

    ``'subtitle'`` is FFmpeg/libzvbi's special selector for
    broadcaster-marked caption pages. Anything else must be a real
    ``int`` inside the frozen 100–899 window — never an arbitrary
    Teletext page 150 news page read as speech, and never a float, a bool
    or a string digit that merely looks like a page.
    """
    if page != TELETEXT_SUBTITLE_SELECTOR:
        if type(page) is not int:
            return False
        return TELETEXT_PAGE_MIN <= page <= TELETEXT_PAGE_MAX
    return True


def teletext_stream_index(streams, teletext_pid=None):
    """The frozen ``_sub_stream`` stream decision, verbatim.

    Only a ``dvb_teletext`` stream of the SAME tuned service is returned,
    and when the operator selected a PID, only that PID. The frozen last
    sentence is the contract: never fall back to another language or PID
    after a user's selection — the answer is ``None`` instead.
    """
    for stream in streams:
        if stream.get("codec_name") != "dvb_teletext":
            continue
        if teletext_pid is not None:
            # ffprobe stream id is normally e.g. '0x013f'.
            try:
                stream_pid = int(str(stream.get("id", "")), 0)
            except (TypeError, ValueError):
                continue
            if stream_pid != teletext_pid:
                continue
        return stream["index"]
    # Never fall back to another language/PID after a user's selection.
    return None


# ---------------------------------------------------------------------------
# Frozen capability statements (README.md, TV_CAPTION_CHANNEL_TRANSITIONS.md,
# patch_upstream.py, 7821769…)
# ---------------------------------------------------------------------------

# The row's own baseline anchor: README.md "Feature architecture → Real TV"
# (blob 33f9224d…), quoted verbatim.
BUILT_IN_TELETEXT_NOTE = ("upstream Kaffeine owns USB DVB device, "
                          "discovery/scanning, EPG, favorites, "
                          "DVR/timeshift, built-in Teletext and existing "
                          "libVLC player. The user's Kaffeine scan results, "
                          "not new synthetic channel catalogs, are the "
                          "starting point.")
ONE_INTERFACE_NOTE = ("**There is now only one default television "
                      "interface:** Kaffeine's original channel sidebar, "
                      "live player, normal playback controls, EPG, "
                      "channel editor, Teletext and recording UI.")

# The frozen "Caption and Teletext" capability statement (README.md,
# blob 33f9224d…), quoted verbatim.
CAPTION_AND_TELETEXT_NOTE = ("a separate always-on-top caption controller "
                             "offers real Teletext page 100-899, broadcaster "
                             "subtitle, Whisper ASR and fallback. Source and "
                             "translated captions are displayed together, "
                             "with actual processing latency.")
TELETEXT_DESCRIPTOR_NOTE = ("The caption settings now discover actual "
                            "**DVB Teletext subtitle descriptors** from the "
                            "currently copied service's PAT/PMT tables. "
                            "Choose the real language, PID and page in "
                            "**Broadcast subtitle channel**, then press "
                            "**Apply**. This follows Kaffeine's own "
                            "subtitle menu behavior without inventing "
                            "nonexistent language channels.")
TELETEXT_REMAINS_READABLE_NOTE = ("Original Teletext remains readable even if "
                                  "Whisper or translation is unavailable.")

# The frozen ownership statements (patch_upstream.py lines 1527 and 5,
# blob e5de236e…), quoted verbatim.
OWNED_BY_ORIGINAL_PROVIDERS_NOTE = ("Broadcast Teletext/DVB tracks remain "
                                    "owned by their original providers.")
KAFFEINE_OWNS_TELETEXT_NOTE = ("Kaffeine continues to own scanning, EPG, "
                               "Teletext, stream filtering and libVLC. Only "
                               "explicit user actions start Whisper and "
                               "translation.")

# The frozen channel-handoff sentence for a manual page
# (TV_CAPTION_CHANNEL_TRANSITIONS.md line 30, blob a4b69bc…), verbatim.
PAGE_REVERTS_NOTE = ("An old manually selected Teletext page reverts to Auto.")

# The frozen menu label (patch_upstream.py lines 618, 714 and 728,
# blob e5de236e…), verbatim.
CAPTION_MENU_LABEL = "Live Teletext / Whisper subtitles"

# The frozen socket-boundary statement (patch_upstream.py lines 754-755,
# blob e5de236e…), verbatim — the C++ comment markers are the frozen text.
CAPTION_SOCKET_NOTE = ("// Best-effort datagrams are dropped when no "
                       "caption listener exists. // No blocking, no extra "
                       "DVB frontend open, no effect on libVLC output.")

# The frozen verification statement (TV_CAPTION_CHANNEL_TRANSITIONS.md),
# quoted verbatim: passing tests never proves RF reception.
VERIFICATION_NOTE = ("Passing CI does not prove successful physical channel "
                    "retuning or accurate audio/video PTS on the user's "
                    "Pop!_OS / Hauppauge DVB-T2 receiver.")