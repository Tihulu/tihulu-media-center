#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline radio auto-language lock contracts (candidate for
``radio.language``: conservative speech-language lock for intermittent music
and dialogue, never a DAB DLS guess).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's radio language lock. The registry row carries the label DOC_ONLY
with the reason "no radio language-lock source", but the anchor is a REAL
implementation, so its pure decision contract is ported here, decision for
decision, bound for bound, guard order for guard order and string for string,
on caller-supplied SYNTHETIC input only:

* ``tv_center/radio_language.py`` (``7821769eb7aed576dd426ec18ffce3696d93a00d``,
  registry anchor line 20, ``RadioLanguageLock`` line 34) —
  * ``RadioLanguageDecision`` — the frozen decision value: language, pending,
    reason, confidence and locked, in the frozen field order, kept as a plain
    value class with the same field order and tuple equality so that a
    candidate decision can be compared field for field with the frozen
    dataclass across module boundaries;
  * ``RadioLanguageLock.__init__`` — the frozen state (language, candidate,
    candidate_runs), ported verbatim;
  * ``observe`` — the whole frozen decision, ported verbatim: the detected-tag
    validation (a ``str`` of 2–3 alphabetic characters), the ``und``/``auto``
    non-language rejection, the lowercasing, the confidence coercion through
    ``float`` with its three failure modes and the range rejection, the
    no-reliable-detection branch with its candidate reset, the same-language
    confirmation, the candidate-run counting, the >= 0.92 strong initial
    lock, the two-matching-windows confirmation, the pending and retained
    fallbacks, and every reason string.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported decision is an exact
  transcription of the frozen anchor: identical bounds, identical guard
  order, identical result shape, identical strings. The offline suite proves
  it by running the frozen module and this module on the SAME synthetic
  input and comparing every decision field exactly, and by quoting every
  frozen line, bound and guard order from the blob's own source text.
* **Synthetic input only.** No Whisper, no faster-whisper, no GPU, no tuner,
  no SDR/DAB radio, no local audio file, no ``~`` expansion, no HOME, no Qt,
  no subprocess and no owner data is read, started or required: a detection
  is a plain string or ``None`` and a confidence is a plain number.
* **What is deliberately NOT ported** (and quoted as companion statements,
  parity-tested through the frozen code instead of being silently
  re-implemented): ``radio_ai.decode_radio_live``'s PCM capture loop, its
  ``subprocess.Popen`` tuner read, ``_near_silent_pcm``, ``_chunk_cues`` and
  model/backend selection, its ``float(detection.get("confidence") or 0.0)``
  caller normalization and its ``translation_state`` companion. Those halves
  decide on device, file, subprocess and network state; this surface only
  reproduces the decision that follows from an already-produced detection.
* **Nothing is invented.** No language is ever fabricated for a music or
  near-silence window, an unverified candidate is never published as the
  source language, a single musical false positive never removes a verified
  language, a switch needs two corroborating windows, and DAB DLS metadata
  is never treated as a language. The reason vocabulary is the frozen one;
  no new state, metric or auto-selection is added here, exactly like the
  frozen anchor.
* **Standard library only**, no imports outside ``__future__``, and no import
  of the protected snapshot at runtime: the frozen blob is a TEST reference,
  never a runtime dependency.

This is an offline contract surface. It is NOT the live radio pipeline, NOT
an ASR result, NOT a translation result and NOT a DLS reader: the real
tuner, the real Whisper, the real translation and the actual subtitles remain
separate owner-authorized acceptance gates.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Frozen constants (radio_language.py, 7821769…, module and class level)
# ---------------------------------------------------------------------------

# The frozen detection-tag bounds: an ISO-639 style 2–3 letter code.
LANGUAGE_CODE_MIN_LEN = 2
LANGUAGE_CODE_MAX_LEN = 3

# The frozen codes that are explicitly NOT a language detection.
NON_LANGUAGE_CODES = ("und", "auto")

# The frozen confidence thresholds and run count.
WEAK_SPEECH_CONFIDENCE_FLOOR = 0.72
STRONG_INITIAL_CONFIDENCE = 0.92
CONFIRMING_WINDOWS = 2

# The frozen reason vocabulary, quoted verbatim. These describe what the lock
# decided about a window; they are never a finished ASR or translation claim.
REASON_WAITING = "waiting_for_reliable_whisper_language"
REASON_RETAINED_MUSIC = "retained_confirmed_language_during_music"
REASON_CONFIRMED = "confirmed_language"
REASON_STRONG_INITIAL = "strong_initial_language"
REASON_TWO_WINDOWS = "confirmed_two_matching_windows"
REASON_PENDING = "initial_language_confirmation_pending"
REASON_RETAINED_SWITCH = ("retained_confirmed_language_while_switch_is_"
                          "unverified")

# The frozen DAB DLS statement, quoted from the anchor docstring: DLS text is
# song-presenter metadata, never a source-language detection.
DLS_IS_NOT_LANGUAGE = "never treat DAB DLS metadata as language"

# What this surface is, stated once so no caller mistakes it for the live
# radio pipeline or for a finished ASR/translation result.
CANDIDATE_SCOPE = ("offline_radio_language_lock_contract_not_a_live_radio_"
                   "asr_or_translation_result")


class RadioLanguageDecision:
    """The frozen ``RadioLanguageDecision`` value: language, pending, reason,
    confidence, locked.

    A frozen dataclass in the anchor; the same frozen field order is
    preserved here as plain attributes so this module needs no import outside
    ``__future__``, and equality/hash stay value based so a candidate
    decision can be compared field for field with the frozen one.
    """

    __slots__ = ("language", "pending", "reason", "confidence", "locked")

    def __init__(self, language, pending, reason, confidence, locked):
        # The anchor is a FROZEN dataclass: a published decision value is
        # never rewritten. The same refusal to write is mirrored here (the
        # anchor raises dataclasses.FrozenInstanceError, which is an
        # AttributeError subclass).
        object.__setattr__(self, "language", language)
        object.__setattr__(self, "pending", pending)
        object.__setattr__(self, "reason", reason)
        object.__setattr__(self, "confidence", confidence)
        object.__setattr__(self, "locked", locked)

    def __setattr__(self, name, value):
        raise AttributeError(
            "RadioLanguageDecision is a frozen decision value: cannot assign "
            "to field %r" % (name,))

    def __delattr__(self, name):
        raise AttributeError(
            "RadioLanguageDecision is a frozen decision value: cannot delete "
            "field %r" % (name,))

    def as_tuple(self):
        """The five frozen fields, in the frozen order, for comparison."""
        return (self.language, self.pending, self.reason,
                self.confidence, self.locked)

    def __eq__(self, other):
        if not isinstance(other, RadioLanguageDecision):
            return NotImplemented
        return self.as_tuple() == other.as_tuple()

    def __hash__(self):
        return hash(self.as_tuple())

    def __repr__(self):
        return ("RadioLanguageDecision(language=%r, pending=%r, reason=%r, "
                "confidence=%r, locked=%r)" % self.as_tuple())


# ---------------------------------------------------------------------------
# Frozen conservative radio language lock (RadioLanguageLock)
# ---------------------------------------------------------------------------

class RadioLanguageLock:
    """The frozen ``RadioLanguageLock``, verbatim.

    High-confidence initial lock, two-window confirmation for weaker speech.
    An initial >= 0.92 confidence language is usable immediately; an initial
    0.72–0.92 confidence candidate requires two consecutive observations. A
    source switch always takes two strong matching observations. A single
    musical false positive must not make an already-verified language vanish.
    """

    def __init__(self):
        self.language: str | None = None
        self.candidate: str | None = None
        self.candidate_runs = 0

    def observe(self, detected, confidence):
        """The frozen ``observe``, verbatim.

        Decides everything that can be decided from one Whisper-style
        detection and its confidence: the tag validation, the non-language
        code rejection, the confidence coercion and range rejection, the
        no-reliable-detection branch, the same-language confirmation, the
        candidate-run counting, the strong initial lock, the two-window
        confirmation and the pending/retained fallbacks. It never invents a
        language for a window that carries no reliable detection, and never
        drops a verified language because of one musical window.
        """
        if not isinstance(detected, str) or not (
                LANGUAGE_CODE_MIN_LEN <= len(detected) <= LANGUAGE_CODE_MAX_LEN
                and detected.isalpha()):
            detected = None
        else:
            detected = detected.lower()
            if detected in NON_LANGUAGE_CODES:
                detected = None
        try:
            probability = float(confidence)
        except (ValueError, TypeError, OverflowError):
            probability = 0.
        if not 0. <= probability <= 1.:
            probability = 0.
        if detected is None or probability < WEAK_SPEECH_CONFIDENCE_FLOOR:
            self.candidate = None
            self.candidate_runs = 0
            return RadioLanguageDecision(
                self.language, self.language is None,
                REASON_WAITING if self.language is None
                else REASON_RETAINED_MUSIC,
                probability, self.language is not None)
        if detected == self.language:
            self.candidate = None
            self.candidate_runs = 0
            return RadioLanguageDecision(self.language, False,
                                         REASON_CONFIRMED, probability, True)
        if detected == self.candidate:
            self.candidate_runs += 1
        else:
            self.candidate = detected
            self.candidate_runs = 1
        if self.language is None and probability >= STRONG_INITIAL_CONFIDENCE:
            self.language = detected
            self.candidate = None
            self.candidate_runs = 0
            return RadioLanguageDecision(detected, False,
                                         REASON_STRONG_INITIAL, probability,
                                         True)
        if self.candidate_runs >= CONFIRMING_WINDOWS:
            self.language = detected
            self.candidate = None
            self.candidate_runs = 0
            return RadioLanguageDecision(detected, False,
                                         REASON_TWO_WINDOWS, probability, True)
        return RadioLanguageDecision(
            self.language, self.language is None,
            REASON_PENDING if self.language is None
            else REASON_RETAINED_SWITCH,
            probability, self.language is not None)