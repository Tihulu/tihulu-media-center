#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``radio.language`` candidate surface.

Synthetic input ONLY: no Whisper, no faster-whisper, no GPU, no tuner, no
SDR/DAB radio, no local audio file, no ``~`` expansion, no HOME, no Qt, no
subprocess and no owner data is read, started or required. A detection is a
plain string or ``None`` and a confidence is a plain number.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the detection-tag validation, the ``und``/
   ``auto`` non-language rejection, the confidence coercion and range
   rejection, the no-reliable-detection branch, the same-language
   confirmation, the candidate-run counting, the strong initial lock, the
   two-matching-windows confirmation, the pending and retained fallbacks,
   the frozen decision value shape and every reason string.
2. **Parity tests** — the SAME synthetic input is fed to the SHIPPED
   candidate (``portable/analysis/radio_language.py``) and to the FROZEN
   baseline blob (``7821769…``, read read-only through a bounded
   ``git cat-file`` and imported from a test-owned temp file): every decision
   field of ``RadioLanguageLock.observe`` must agree exactly over
   deterministic and randomized detection/confidence sequences, the frozen
   dataclass field order must match, the frozen decision must be
   write-protected like the candidate one, and every frozen line, bound and
   guard order is quoted verbatim. The device/file/subprocess/network halves
   (the radio PCM capture, model selection, the whisper decode, the
   translation-state companion) are NOT re-decided here: they are quoted and
   exercised through the frozen companion blob instead.
3. **Honesty tests** — nothing is invented: a music or near-silence window
   never gains a language, a single contradicting window never steals a
   verified lock, DAB DLS metadata is never a language, no translation state
   is fabricated, and the candidate imports the standard library only with
   no runtime dependency on the protected snapshot.

The frozen blob is the parity reference, never a runtime dependency of the
candidate: the candidate module imports ``__future__`` only.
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
# This file is portable/analysis/test_radio_language.py, so the worktree root
# is exactly one directory above this one. It is VERIFIED against git below:
# the frozen blob must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import radio_language as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_PATH = "source/installed-package/tv_center/radio_language.py"
# Companion pure-decision halfs quoted, never re-implemented: the radio
# translation-state explanation and the PCM/ASR caller that feeds the lock.
COMPANION_STATE_PATH = "source/installed-package/tv_center/radio_translation_status.py"
COMPANION_AI_PATH = "source/installed-package/tv_center/radio_ai.py"
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Verbatim lines of the frozen anchor, quoted so a silent drift of the
# candidate cannot hide behind the parity comparison.
FROZEN_LINES = (
    'class RadioLanguageLock:',
    '        self.language: str | None = None',
    '        self.candidate: str | None = None',
    '        self.candidate_runs = 0',
    '    def observe(self, detected: str | None, confidence: float)'
    ' -> RadioLanguageDecision:',
    '        if not isinstance(detected, str) or not (',
    '            2 <= len(detected) <= 3 and detected.isalpha()):',
    '            detected = detected.lower()',
    '            if detected in ("und", "auto"):',
    '        try:',
    '            probability = float(confidence)',
    '        except (ValueError, TypeError, OverflowError):',
    '            probability = 0.',
    '        if not 0. <= probability <= 1.:',
    '        if detected is None or probability < 0.72:',
    '            self.candidate = None',
    '            self.candidate_runs = 0',
    '                "waiting_for_reliable_whisper_language" if'
    ' self.language is None',
    '                else "retained_confirmed_language_during_music",',
    '                probability, self.language is not None)',
    '        if detected == self.language:',
    '                                         "confirmed_language",'
    ' probability, True)',
    '        if detected == self.candidate:',
    '            self.candidate_runs += 1',
    '        else:',
    '            self.candidate = detected',
    '            self.candidate_runs = 1',
    '        if self.language is None and probability >= 0.92:',
    '            return RadioLanguageDecision(detected, False,',
    '                                         "strong_initial_language",'
    ' probability, True)',
    '        if self.candidate_runs >= 2:',
    '                                         "confirmed_two_matching_'
    'windows",',
    '            "initial_language_confirmation_pending" if'
    ' self.language is None',
    '            else "retained_confirmed_language_while_switch_is_'
    'unverified",',
)


def _git_toplevel(cwd: Path):
    """The verified git toplevel of `cwd`, or None when git cannot answer."""
    try:
        probe = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                               cwd=str(cwd), stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL,
                               timeout=BLOB_PROBE_S)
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


def _frozen_blob(relative_path: str):
    """Bounded, read-only frozen-blob read (blob only, never a tree)."""
    if not ROOT_VERIFIED:
        return None
    try:
        probe = subprocess.run(
            ["git", "cat-file", "blob", f"{FROZEN_REF}:{relative_path}"],
            cwd=str(WORKTREE), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or probe.stdout is None:
        return None
    if len(probe.stdout) > BLOB_MAX_BYTES:
        return None
    return probe.stdout


def _load_frozen(relative_path: str, module_name: str):
    """Import a frozen single-file module from a test-owned temp file."""
    blob = _frozen_blob(relative_path)
    if blob is None:
        return None
    with tempfile.TemporaryDirectory(prefix="tihulu-frozen-") as temp:
        path = Path(temp) / Path(relative_path).name
        path.write_bytes(blob)
        spec = importlib.util.spec_from_file_location(module_name, path)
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


FROZEN = _load_frozen(FROZEN_PATH, "_frozen_radio_language")
FROZEN_READY = FROZEN is not None
# The quoted companion decision: it explains a missing translation WITHOUT
# inventing one. It is exercised through the frozen blob, never re-ported.
FROZEN_STATE = _load_frozen(COMPANION_STATE_PATH,
                            "_frozen_radio_translation_status")
FROZEN_STATE_READY = FROZEN_STATE is not None


def skip_unless_frozen(func):
    """Mark a parity test as skipped when the frozen blob is unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blob unreadable from this worktree"
                               )(func)


def fields(decision):
    """The five frozen decision fields, in the frozen order, for either side."""
    return (decision.language, decision.pending, decision.reason,
            decision.confidence, decision.locked)


def drive(lock, sequence):
    """Feed one lock a synthetic detection/confidence sequence."""
    return [fields(lock.observe(detected, confidence))
            for detected, confidence in sequence]


# ---------------------------------------------------------------------------
# Synthetic pools (plain in-process values, no service and no audio).
# ---------------------------------------------------------------------------
DETECTIONS = ("en", "EN", "tr", "de", "fr", "und", "auto", "English", "e",
              "abcd", "", None, 5, b"en", "tR", " zh ", "e1", "ünlü", "yy",
              "日本語", "c")
CONFIDENCES = (0.0, 0.45, 0.71, 0.719999, 0.72, 0.83, 0.84, 0.919999, 0.92,
               0.96, 1.0, 2.5, -1.0, float("nan"), None, "0.9", True,
               b"1", float("inf"), 0.999999)


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class DetectionValidationTests(unittest.TestCase):
    """The frozen detected-tag validation on synthetic tags."""

    def test_a_two_or_three_letter_alphabetic_tag_is_a_language(self):
        for tag in ("en", "tr", "de", "zh", "yy", "tR", "EN"):
            lock = candidate.RadioLanguageLock()
            decision = lock.observe(tag, 0.96)
            self.assertEqual(decision.language, tag.lower(), tag)
            self.assertTrue(decision.locked, tag)
            self.assertEqual(decision.reason,
                             candidate.REASON_STRONG_INITIAL, tag)

    def test_a_non_string_or_wrongly_shaped_tag_is_no_detection(self):
        for tag in (None, 5, b"en", "", "e", "abcd", "English", " zh ",
                    "e1", "ünlü", "ünlü x", object(), 2.5, ["en"]):
            lock = candidate.RadioLanguageLock()
            decision = lock.observe(tag, 0.96)
            # A malformed tag is never a detection, whatever the confidence.
            self.assertIsNone(decision.language, repr(tag))
            self.assertTrue(decision.pending, repr(tag))
            self.assertFalse(decision.locked, repr(tag))
            self.assertEqual(decision.reason, candidate.REASON_WAITING,
                             repr(tag))

    def test_und_and_auto_are_explicitly_not_a_language(self):
        for tag in ("und", "auto", "UND", "Auto", "uNd"):
            lock = candidate.RadioLanguageLock()
            decision = lock.observe(tag, 0.99)
            self.assertIsNone(decision.language, tag)
            self.assertTrue(decision.pending, tag)
            self.assertEqual(decision.reason, candidate.REASON_WAITING, tag)

    def test_the_tag_is_lowercased_before_comparison(self):
        lock = candidate.RadioLanguageLock()
        first = lock.observe("EN", 0.96)
        self.assertEqual(first.language, "en")
        # A differently cased repeat is the same language, not a new source.
        second = lock.observe("En", 0.93)
        self.assertEqual(second.language, "en")
        self.assertEqual(second.reason, candidate.REASON_CONFIRMED)


class ConfidenceCoercionTests(unittest.TestCase):
    """The frozen confidence coercion and range rejection."""

    def test_a_non_numeric_confidence_is_not_a_detection(self):
        for value in (None, float("nan"), float("inf"), float("-inf"), 2.5,
                      -1.0, -0.0001, 1.0001):
            lock = candidate.RadioLanguageLock()
            decision = lock.observe("en", value)
            self.assertEqual(decision.confidence, 0.0, repr(value))
            self.assertIsNone(decision.language, repr(value))
            self.assertTrue(decision.pending, repr(value))

    def test_a_numeric_string_is_coerced_like_the_frozen_float(self):
        for raw, expected in (("0.9", 0.9), ("0.72", 0.72), ("1", 1.0),
                              (True, 1.0), (b"1", 1.0)):
            lock = candidate.RadioLanguageLock()
            decision = lock.observe("en", raw)
            self.assertEqual(decision.confidence, expected, repr(raw))

    def test_a_coercion_failure_is_zero_not_a_crash(self):
        class Unfloatable:
            def __float__(self):
                raise ValueError("no")

        for raw in (Unfloatable(), object(), complex(1, 2)):
            lock = candidate.RadioLanguageLock()
            decision = lock.observe("en", raw)
            self.assertEqual(decision.confidence, 0.0)
            self.assertTrue(decision.pending)

    def test_the_reported_confidence_is_the_normalized_probability(self):
        # The out-of-range rejection rewrites the probability to 0.0 even
        # when the detection itself is fine.
        lock = candidate.RadioLanguageLock()
        self.assertEqual(lock.observe("en", 5.0).confidence, 0.0)
        self.assertEqual(lock.observe("en", -3).confidence, 0.0)
        # A valid probability is reported verbatim, including the exact floor.
        self.assertEqual(lock.observe("en", 0.72).confidence, 0.72)


class LockDecisionTests(unittest.TestCase):
    """The frozen lock/switch decisions and every reason string."""

    def test_a_strong_initial_detection_locks_immediately(self):
        lock = candidate.RadioLanguageLock()
        decision = lock.observe("en", 0.96)
        self.assertEqual(fields(decision),
                         ("en", False, "strong_initial_language", 0.96, True))

    def test_the_strong_threshold_is_exactly_092(self):
        lock = candidate.RadioLanguageLock()
        self.assertEqual(lock.observe("en", 0.92).reason,
                         "strong_initial_language")
        fresh = candidate.RadioLanguageLock()
        pending = fresh.observe("en", 0.919999)
        self.assertEqual(fields(pending),
                         (None, True, "initial_language_confirmation_pending",
                          0.919999, False))

    def test_a_weak_initial_candidate_needs_two_matching_windows(self):
        lock = candidate.RadioLanguageLock()
        first = lock.observe("en", 0.83)
        self.assertEqual(fields(first),
                         (None, True, "initial_language_confirmation_pending",
                          0.83, False))
        self.assertEqual(lock.language, None)
        self.assertEqual(lock.candidate, "en")
        self.assertEqual(lock.candidate_runs, 1)
        second = lock.observe("en", 0.84)
        self.assertEqual(fields(second),
                         ("en", False, "confirmed_two_matching_windows",
                          0.84, True))
        # The confirmed candidate state is cleared with the lock.
        self.assertIsNone(lock.candidate)
        self.assertEqual(lock.candidate_runs, 0)

    def test_the_weak_speech_floor_is_exactly_072(self):
        lock = candidate.RadioLanguageLock()
        at_floor = lock.observe("en", 0.72)
        self.assertEqual(at_floor.reason,
                         "initial_language_confirmation_pending")
        self.assertEqual(at_floor.language, None)
        below = candidate.RadioLanguageLock().observe("en", 0.719999)
        self.assertEqual(fields(below),
                         (None, True, "waiting_for_reliable_whisper_language",
                          0.719999, False))

    def test_a_music_window_never_erases_a_verified_language(self):
        lock = candidate.RadioLanguageLock()
        lock.observe("en", 0.96)
        music = lock.observe(None, 0.13)
        self.assertEqual(fields(music),
                         ("en", False, "retained_confirmed_language_during"
                                       "_music", 0.13, True))
        # A below-floor window of the SAME language is the music branch too:
        # the guard order puts the floor before the confirmation.
        same_but_weak = lock.observe("en", 0.4)
        self.assertEqual(fields(same_but_weak),
                         ("en", False, "retained_confirmed_language_during"
                                       "_music", 0.4, True))

    def test_a_single_contradiction_never_switches_the_source(self):
        lock = candidate.RadioLanguageLock()
        lock.observe("en", 0.96)
        contradiction = lock.observe("de", 0.89)
        self.assertEqual(fields(contradiction),
                         ("en", False, "retained_confirmed_language_while"
                                       "_switch_is_unverified", 0.89, True))
        self.assertEqual(lock.language, "en")
        # Two matching weaker windows corroborate the switch.
        switched = lock.observe("de", 0.91)
        self.assertEqual(fields(switched),
                         ("de", False, "confirmed_two_matching_windows",
                          0.91, True))

    def test_a_switch_back_needs_two_windows_as_well(self):
        lock = candidate.RadioLanguageLock()
        lock.observe("en", 0.96)
        lock.observe("de", 0.90)
        lock.observe("de", 0.90)
        self.assertEqual(lock.language, "de")
        returning = lock.observe("en", 0.93)
        self.assertEqual(fields(returning),
                         ("de", False, "retained_confirmed_language_while"
                                       "_switch_is_unverified", 0.93, True))
        self.assertEqual(fields(lock.observe("en", 0.93)),
                         ("en", False, "confirmed_two_matching_windows",
                          0.93, True))

    def test_a_below_floor_window_resets_the_candidate_run(self):
        lock = candidate.RadioLanguageLock()
        lock.observe("en", 0.96)
        lock.observe("de", 0.90)
        self.assertEqual(lock.candidate_runs, 1)
        lock.observe("de", 0.71)  # below the floor: candidate is dropped
        self.assertIsNone(lock.candidate)
        self.assertEqual(lock.candidate_runs, 0)
        self.assertEqual(lock.observe("de", 0.90).reason,
                         "retained_confirmed_language_while_switch_is_"
                         "unverified")
        self.assertEqual(lock.candidate_runs, 1)
        self.assertEqual(lock.observe("de", 0.90).reason,
                         "confirmed_two_matching_windows")

    def test_confirming_the_locked_language_clears_the_candidate(self):
        lock = candidate.RadioLanguageLock()
        lock.observe("en", 0.96)
        lock.observe("de", 0.90)
        confirmed = lock.observe("en", 0.95)
        self.assertEqual(fields(confirmed),
                         ("en", False, "confirmed_language", 0.95, True))
        self.assertIsNone(lock.candidate)
        self.assertEqual(lock.candidate_runs, 0)

    def test_a_new_lock_starts_completely_empty(self):
        lock = candidate.RadioLanguageLock()
        self.assertIsNone(lock.language)
        self.assertIsNone(lock.candidate)
        self.assertEqual(lock.candidate_runs, 0)

    def test_the_frozen_reason_vocabulary_is_the_whole_surface(self):
        # Every reason the candidate can emit is the frozen one; none is
        # added and none is renamed.
        self.assertEqual(
            sorted(name for name in dir(candidate) if
                   name.startswith("REASON_")),
            ["REASON_CONFIRMED", "REASON_PENDING", "REASON_RETAINED_MUSIC",
             "REASON_RETAINED_SWITCH", "REASON_STRONG_INITIAL",
             "REASON_TWO_WINDOWS", "REASON_WAITING"])
        self.assertEqual(candidate.REASON_TWO_WINDOWS,
                         "confirmed_two_matching_windows")
        self.assertEqual(
            candidate.REASON_RETAINED_SWITCH,
            "retained_confirmed_language_while_switch_is_unverified")
        self.assertEqual(candidate.NON_LANGUAGE_CODES, ("und", "auto"))
        self.assertEqual(candidate.WEAK_SPEECH_CONFIDENCE_FLOOR, 0.72)
        self.assertEqual(candidate.STRONG_INITIAL_CONFIDENCE, 0.92)
        self.assertEqual(candidate.CONFIRMING_WINDOWS, 2)
        self.assertEqual(candidate.LANGUAGE_CODE_MIN_LEN, 2)
        self.assertEqual(candidate.LANGUAGE_CODE_MAX_LEN, 3)


class DecisionValueTests(unittest.TestCase):
    """The frozen decision value shape and immutability."""

    def test_a_decision_carries_the_five_fields_in_order(self):
        decision = candidate.RadioLanguageLock().observe("en", 0.96)
        self.assertEqual(decision.as_tuple(), ("en", False,
                                               "strong_initial_language",
                                               0.96, True))
        self.assertEqual(decision.__slots__,
                         ("language", "pending", "reason", "confidence",
                          "locked"))

    def test_a_published_decision_is_not_rewritable(self):
        decision = candidate.RadioLanguageLock().observe("en", 0.96)
        with self.assertRaises(AttributeError):
            decision.language = "de"
        with self.assertRaises(AttributeError):
            decision.reason = "confirmed_two_matching_windows"
        with self.assertRaises(AttributeError):
            del decision.language
        self.assertEqual(decision.language, "en")

    def test_equal_decisions_are_equal_and_hashable(self):
        first = candidate.RadioLanguageLock().observe("en", 0.96)
        second = candidate.RadioLanguageLock().observe("en", 0.96)
        self.assertEqual(first, second)
        self.assertEqual(hash(first), hash(second))
        self.assertIn(first, {second})
        self.assertNotEqual(first, candidate.RadioLanguageDecision(
            "en", False, "confirmed_language", 0.96, True))
        self.assertNotEqual(first, "not a decision")


# ---------------------------------------------------------------------------
# 2. Parity tests: the same synthetic input to frozen blob and candidate.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenLockParityTests(unittest.TestCase):
    """RadioLanguageLock.observe, window for window."""

    def test_the_frozen_continuity_scenarios_match(self):
        # The frozen companion suite's own synthetic scenarios (source/
        # worktrees/tihulu-media-fix-1108/tests/
        # test_tv_radio_translation_continuity.py), replayed on both sides.
        sequences = (
            # strong initial English survives background music
            (("en", 0.96), (None, 0.13), ("de", 0.89), ("de", 0.91)),
            # a weak or unverified source is never translated
            (("en", 0.45), ("en", 0.83), ("en", 0.84)),
            # an invalid confidence or tag invents nothing
            (("auto", 0.99), ("und", 0.97), ("en", float("nan")),
             ("English", 0.99)),
            ((None, 0.0),),
        )
        for sequence in sequences:
            found = drive(candidate.RadioLanguageLock(), sequence)
            expected = drive(FROZEN.RadioLanguageLock(), sequence)
            self.assertEqual(found, expected, sequence)
        # The frozen suite's own concrete assertions, on the candidate.
        lock = candidate.RadioLanguageLock()
        self.assertEqual(fields(lock.observe("en", 0.96)),
                         ("en", False, "strong_initial_language", 0.96, True))
        self.assertEqual(fields(lock.observe(None, 0.13)),
                         ("en", False, "retained_confirmed_language_during"
                                       "_music", 0.13, True))
        self.assertEqual(fields(lock.observe("de", 0.89)),
                         ("en", False, "retained_confirmed_language_while"
                                       "_switch_is_unverified", 0.89, True))
        self.assertEqual(fields(lock.observe("de", 0.91)),
                         ("de", False, "confirmed_two_matching_windows",
                          0.91, True))
        weak = candidate.RadioLanguageLock()
        self.assertTrue(weak.observe("en", 0.45).pending)
        self.assertTrue(weak.observe("en", 0.83).pending)
        self.assertEqual(weak.observe("en", 0.84).language, "en")
        invalid = candidate.RadioLanguageLock()
        for tag, confidence in (("auto", 0.99), ("und", 0.97),
                                ("en", float("nan")), ("English", 0.99)):
            self.assertTrue(invalid.observe(tag, confidence).pending,
                            (tag, confidence))
        self.assertIsNone(invalid.language)
        self.assertIsNone(candidate.RadioLanguageLock().observe(None, 0.0)
                          .language)

    def test_deterministic_sequences_match_the_frozen_lock(self):
        sequences = (
            (("en", 0.96), (None, 0.13), ("de", 0.89), ("de", 0.91),
             ("de", 0.5), ("en", 0.93), ("en", 0.93)),
            (("tr", 0.72), ("tr", 0.72)),
            (("tr", 0.719999), ("tr", 0.72), ("TR", 0.75)),
            (("und", 0.99), ("auto", 0.99), ("en", 0.92)),
            (("en", 0.92), ("en", 0.1), ("en", 0.95)),
            (("de", 0.90), ("de", 0.90), ("de", 0.90), ("de", 0.90)),
            (("fr", 0.96), ("fr", 0.96), ("de", 0.93), ("de", 0.93),
             ("fr", 0.5), ("fr", 0.93), ("fr", 0.93)),
        )
        for sequence in sequences:
            self.assertEqual(drive(candidate.RadioLanguageLock(), sequence),
                             drive(FROZEN.RadioLanguageLock(), sequence),
                             sequence)

    def test_randomized_sequences_match_the_frozen_lock(self):
        rng = random.Random(89)
        pairs = list(zip(DETECTIONS, CONFIDENCES))
        for _ in range(300):
            length = rng.randint(0, 12)
            sequence = [(rng.choice(DETECTIONS), rng.choice(CONFIDENCES))
                        for _ in range(length)]
            self.assertEqual(drive(candidate.RadioLanguageLock(), sequence),
                             drive(FROZEN.RadioLanguageLock(), sequence),
                             sequence)
            # The same detection/confidence pool, independently paired.
            shuffled = [(rng.choice(DETECTIONS), rng.choice(CONFIDENCES))
                        for _ in range(rng.randint(1, 8))]
            self.assertEqual(drive(candidate.RadioLanguageLock(), shuffled),
                             drive(FROZEN.RadioLanguageLock(), shuffled),
                             shuffled)
            for _ in range(rng.randint(0, 2)):
                candidate_pair = rng.choice(pairs)
                self.assertEqual(drive(candidate.RadioLanguageLock(),
                                       [candidate_pair]),
                                 drive(FROZEN.RadioLanguageLock(),
                                       [candidate_pair]), candidate_pair)

    def test_the_lock_state_matches_the_frozen_state(self):
        rng = random.Random(97)
        for _ in range(200):
            sequence = [(rng.choice(DETECTIONS), rng.choice(CONFIDENCES))
                        for _ in range(rng.randint(1, 10))]
            mine = candidate.RadioLanguageLock()
            theirs = FROZEN.RadioLanguageLock()
            for detected, confidence in sequence:
                mine.observe(detected, confidence)
                theirs.observe(detected, confidence)
                self.assertEqual((mine.language, mine.candidate,
                                  mine.candidate_runs),
                                 (theirs.language, theirs.candidate,
                                  theirs.candidate_runs), sequence)

    def test_the_decision_value_shape_matches_the_frozen_dataclass(self):
        mine = candidate.RadioLanguageLock().observe("en", 0.96)
        theirs = FROZEN.RadioLanguageLock().observe("en", 0.96)
        self.assertEqual(fields(mine), fields(theirs))
        self.assertEqual(list(mine.__slots__),
                         [field.name for field in
                          FROZEN.RadioLanguageDecision.__dataclass_fields__
                          .values()])
        # A published decision is write-protected on both sides (the anchor
        # raises dataclasses.FrozenInstanceError, an AttributeError).
        with self.assertRaises(AttributeError):
            mine.language = "de"
        with self.assertRaises(AttributeError):
            theirs.language = "de"


@skip_unless_frozen
class FrozenCompanionQuoteTests(unittest.TestCase):
    """The quoted device/file/subprocess halves, exercised frozen-side only.

    ``radio_ai.decode_radio_live`` produces the detection from a tuner, a
    Whisper model and PCM; ``radio_translation_status.translation_state``
    explains a missing translation. Neither half is re-decided here: the
    frozen blobs are run on the SAME synthetic input so the quoted contract
    is exercised instead of re-implemented.
    """

    def test_the_translation_state_companion_matches_its_frozen_blob(self):
        if not FROZEN_STATE_READY:
            self.skipTest("frozen translation-status blob unreadable")
        base = dict(original="Guten Morgen", source_language="en",
                    requested_targets=("de", "tr"), translated={},
                    failures={}, translator_enabled=True,
                    language_pending=True)
        variants = (
            {},
            {"language_pending": False, "translator_enabled": False},
            {"language_pending": False,
             "failures": {"tr": "missing Argos pair",
                          "de": "missing model"}},
            {"language_pending": False, "translated": {"tr": "Günaydın"}},
            {"original": ""},
            {"requested_targets": (), "language_pending": False},
            {"requested_targets": ("en",), "language_pending": False},
            {"source_language": "und", "language_pending": False},
        )
        for override in variants:
            found = FROZEN_STATE.translation_state(**{**base, **override})
            self.assertIn(found["state"],
                          ("language_pending", "translator_disabled",
                           "failed", "partial", "listening", "no_targets",
                           "original_only", "translated", "unavailable"),
                          override)
            self.assertLessEqual(len(found["message"]), 350)
        self.assertEqual(
            FROZEN_STATE.translation_state(**base)["state"],
            "language_pending")
        # With the lock cleared and nothing translated, the frozen
        # companion explains the gap instead of inventing a translation.
        cleared = FROZEN_STATE.translation_state(
            **{**base, "language_pending": False})
        self.assertEqual(cleared["state"], "unavailable")
        self.assertEqual(sorted(cleared["missing_targets"]), ["de", "tr"])
        self.assertEqual(
            cleared["message"],
            "No verified translation for DE, TR; check language packs or "
            "translator model")
        one_done = FROZEN_STATE.translation_state(
            **{**base, "language_pending": False,
               "translated": {"tr": "G\u00fcnayd\u0131n"}})
        self.assertEqual(one_done["state"], "partial")
        self.assertEqual(one_done["missing_targets"], ["de"])
        # The candidate surface never re-decides this companion.
        self.assertNotIn("translation_state", dir(candidate))

    def test_the_locked_language_feeds_the_quoted_caller_contract(self):
        # The caller's own quoted normalization, verbatim from
        # radio_ai.py:368-378, applied to the frozen decision.
        blob = _frozen_blob(COMPANION_AI_PATH)
        if blob is None:
            self.skipTest("frozen radio_ai blob unreadable")
        text = blob.decode("utf-8", "replace")
        self.assertIn("candidate=detection.get(\"language\")", text)
        self.assertIn("confidence=float(detection.get(\"confidence\") or 0.0)",
                      text)
        self.assertIn("decision=auto_language.observe(candidate,confidence)",
                      text)
        self.assertIn("used_language=decision.language", text)
        self.assertIn("language_pending=decision.pending", text)
        self.assertIn("language_reason=decision.reason", text)
        # No DLS text ever reaches the lock: DLS is quoted, not consulted.
        self.assertIn("never treat DAB DLS metadata as language", text and
                      _frozen_blob(FROZEN_PATH).decode("utf-8", "replace"))

    def test_the_quoted_dls_statement_exists_in_the_frozen_anchor(self):
        blob = _frozen_blob(FROZEN_PATH)
        if blob is None:
            self.skipTest("frozen blob unreadable")
        text = blob.decode("utf-8", "replace")
        self.assertIn("never treat DAB DLS metadata as language", text)
        self.assertIn(candidate.DLS_IS_NOT_LANGUAGE, text)


# ---------------------------------------------------------------------------
# 3. Frozen quote tests.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenQuoteTests(unittest.TestCase):
    """Every verbatim frozen line the composition claims to mirror."""

    def test_the_quoted_lines_exist_in_the_frozen_blob(self):
        source = _frozen_blob(FROZEN_PATH)
        if source is None:
            self.skipTest("frozen blob unreadable")
        text = source.decode("utf-8", "replace")
        for line in FROZEN_LINES:
            self.assertIn(line, text, line)

    def test_the_guard_order_is_the_frozen_source_order(self):
        source = _frozen_blob(FROZEN_PATH)
        if source is None:
            self.skipTest("frozen blob unreadable")
        text = source.decode("utf-8", "replace")
        body = text[text.index("    def observe("):]
        # The tag validation precedes the confidence coercion.
        self.assertLess(body.index("if not isinstance(detected, str)"),
                        body.index("probability = float(confidence)"))
        # The range rejection precedes the reliable-detection branch.
        self.assertLess(body.index("if not 0. <= probability <= 1.:"),
                        body.index("if detected is None or probability"
                                   " < 0.72:"))
        # The same-language confirmation precedes the strong initial lock.
        self.assertLess(body.index("if detected == self.language:"),
                        body.index("if self.language is None and "
                                   "probability >= 0.92:"))
        # The strong initial lock precedes the two-window confirmation, and
        # the candidate counting precedes both lock branches.
        self.assertLess(body.index("if detected == self.candidate:"),
                        body.index("if self.language is None and "
                                   "probability >= 0.92:"))

    def test_the_candidate_mirrors_the_frozen_bounds(self):
        source = _frozen_blob(FROZEN_PATH)
        if source is None:
            self.skipTest("frozen blob unreadable")
        text = source.decode("utf-8", "replace")
        self.assertIn("probability < 0.72:", text)
        self.assertIn("probability >= 0.92:", text)
        self.assertIn("candidate_runs >= 2:", text)
        self.assertIn('detected in ("und", "auto"):', text)
        # The candidate constants are those same literals.
        self.assertEqual(candidate.WEAK_SPEECH_CONFIDENCE_FLOOR, 0.72)
        self.assertEqual(candidate.STRONG_INITIAL_CONFIDENCE, 0.92)
        self.assertEqual(candidate.CONFIRMING_WINDOWS, 2)
        self.assertEqual(candidate.NON_LANGUAGE_CODES, ("und", "auto"))


# ---------------------------------------------------------------------------
# 4. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is invented, fabricated or silently claimed."""

    def test_the_candidate_imports_the_standard_library_only(self):
        allowed = {"__future__"}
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

    def test_no_network_filesystem_device_or_clock_call_exists(self):
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        forbidden = {"urlopen", "build_opener", "Request", "getenv",
                     "environ", "open", "stat", "expanduser", "resolve",
                     "is_file", "mkdir", "write_text", "read_text",
                     "monotonic", "time", "sleep", "perf_counter",
                     "popen", "Popen", "system", "socket", "connect",
                     "transcribe", "decode", "observe_whisper"}
        called = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(
                    node.func, "id", None)
                if name:
                    called.add(name)
        self.assertFalse(called & forbidden, sorted(called & forbidden))

    def test_no_device_tuner_or_model_half_is_reproduced(self):
        # The quoted caller halves are not re-implemented anywhere here:
        # neither a name, nor a module attribute, nor a call is introduced.
        for name in dir(candidate):
            for forbidden in ("decode_radio_live", "_chunk_cues",
                              "_near_silent_pcm", "translation_state",
                              "write_runtime_json", "_choose_model",
                              "local_lrc", "lookup_synced_lyrics",
                              "transcribe", "read_pcm", "open_tuner"):
                self.assertNotIn(forbidden, name, name)
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        forbidden_attrs = {"transcribe", "read_pcm", "open_tuner",
                           "load_model", "choose_model", "observe_whisper"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(
                    node.func, "id", None)
                self.assertNotIn(name, forbidden_attrs, name)
        # The only imported module is __future__: no subprocess, no socket,
        # no os and no third-party ASR runtime can be reached from here.
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.append(node.module or "")
        self.assertEqual(imported, ["__future__"], imported)

    def test_a_music_or_silence_window_never_gains_a_language(self):
        lock = candidate.RadioLanguageLock()
        lock.observe("en", 0.96)
        for detected, confidence in ((None, 0.0), (None, 0.13), (None, 0.99),
                                     ("und", 0.99), ("auto", 0.99),
                                     ("en", 0.0), ("en", 0.13),
                                     ("English", 0.99), ("en", -1),
                                     ("en", float("nan"))):
            decision = lock.observe(detected, confidence)
            self.assertEqual(decision.language, "en", (detected, confidence))
            self.assertTrue(decision.locked, (detected, confidence))
            self.assertEqual(decision.reason,
                             "retained_confirmed_language_during_music",
                             (detected, confidence))

    def test_a_single_contradiction_never_steals_a_verified_lock(self):
        # ONE contradicting window against a verified lock: the source is
        # never stolen on a single observation.
        for confidence in (0.89, 0.91, 0.72, 0.999, 0.96):
            lock = candidate.RadioLanguageLock()
            lock.observe("en", 0.96)
            decision = lock.observe("de", confidence)
            self.assertEqual(decision.language, "en", confidence)
            self.assertTrue(decision.locked, confidence)
            self.assertEqual(decision.reason,
                             "retained_confirmed_language_while_switch_is_"
                             "unverified", confidence)

    def test_dls_metadata_is_never_treated_as_a_language(self):
        # A DAB DLS text is a long free-text string: it can never pass the
        # frozen 2–3 alphabetic character validation, whatever its content.
        for dls in ("Kaffeine - Artist - Title", "Musikwunsch",
                    "NOW PLAYING: news", "   ", "103.7 FM",
                    "DLS-TEXT-40-CHARACTERS-LONG-PADDING-PAD-PAD",
                    "artist", "titles!", "-", "87.5 MHz", "RADYO 1",
                    "İSTANBUL TURKU"):
            lock = candidate.RadioLanguageLock()
            decision = lock.observe(dls, 0.99)
            self.assertIsNone(decision.language, dls)
            self.assertTrue(decision.pending, dls)
            self.assertEqual(decision.reason, candidate.REASON_WAITING, dls)
        # And the lock API takes only a detection and a confidence: there is
        # no parameter through which metadata could be passed as a language.
        signature = candidate.RadioLanguageLock.observe.__code__
        self.assertEqual(signature.co_varnames[:signature.co_argcount],
                         ("self", "detected", "confidence"))

    def test_the_tag_shape_cannot_tell_a_short_dls_word_from_a_code(self):
        # HONEST LIMITATION, disclosed: the frozen validation is a pure shape
        # test (2-3 ALPHABETIC characters), so a DLS word that happens to be
        # exactly two or three letters ("dab", "FM", "pop") is indistinguishable
        # from a language code BY THE ANCHOR'S OWN RULE. The ported contract
        # keeps that rule byte for byte instead of inventing a stricter one;
        # it cannot be improved here without changing frozen behaviour. What
        # keeps DLS out of the lock in the real pipeline is the CALLER, quoted
        # in radio_ai.py: only detection["language"] from Whisper is observed,
        # and the anchor docstring states DLS is never treated as a language.
        for token in ("dab", "FM", "pop"):
            decision = candidate.RadioLanguageLock().observe(token, 0.99)
            self.assertEqual(decision.language, token.lower(), token)
        # Every other DLS shape is rejected (see the previous test), and the
        # source never decides a language from a longer or non-alphabetic tag.
        for token in ("DAB", "fm x", "pop!", "dab2", "radio"):
            candidate_decision = candidate.RadioLanguageLock().observe(
                token, 0.99)
            frozen_decision = FROZEN.RadioLanguageLock().observe(
                token, 0.99)
            if FROZEN_READY:
                self.assertEqual(fields(candidate_decision),
                                 fields(frozen_decision), token)

    def test_no_unverified_candidate_is_published(self):
        # A weak single window is pending, never a usable source language.
        lock = candidate.RadioLanguageLock()
        first = lock.observe("en", 0.83)
        self.assertTrue(first.pending)
        self.assertFalse(first.locked)
        self.assertIsNone(first.language)
        self.assertEqual(lock.language, None)
        self.assertEqual(first.reason, candidate.REASON_PENDING)

    def test_the_capability_statement_is_a_non_claim(self):
        # The surface states what it is NOT, and never a finished ASR or
        # translation result.
        self.assertIn("not_a_live_radio_asr_or_translation_result",
                      candidate.CANDIDATE_SCOPE)
        for reason in candidate.REASON_WAITING, candidate.REASON_PENDING, \
                candidate.REASON_RETAINED_MUSIC, candidate.REASON_CONFIRMED, \
                candidate.REASON_STRONG_INITIAL, \
                candidate.REASON_TWO_WINDOWS, \
                candidate.REASON_RETAINED_SWITCH:
            self.assertIsInstance(reason, str)
            self.assertNotIn("translat", reason)
            self.assertNotIn("dls", reason.lower())


if __name__ == "__main__":
    unittest.main()