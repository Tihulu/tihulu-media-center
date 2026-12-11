#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``radio.buffer`` candidate surface.

Synthetic input ONLY: no libVLC, no welle.io/welle-cli receiver, no
USB/DAB adapter, no QSettings, no HOME, no network and no owner data is
read, started or required. Values are plain numbers, strings and booleans.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the bounds and step, the clamp, the opt-in
   gate, the stored-preference chain, the slider/seconds conversions, the
   persistence payload, the apply decision (unchanged / reopen / refused /
   deferred) with the frozen status strings, the advisory estimate and its
   gates, and the two frozen validation guards.
2. **Parity tests** — the frozen code is executed on the SAME synthetic
   inputs wherever it can execute in Python, and quoted wherever it
   cannot:
   * the frozen ``radio_ai.py`` host-cache guard lines are extracted
     VERBATIM from the frozen blob and executed (``exec`` of the frozen
     text), so the executed code IS the frozen code;
   * the frozen ``performance_lab.py`` ``recommend`` is executed directly
     (bounded, read-only blob import) on the same synthetic measurements,
     and its ``minimum_buffer_ms``/``note`` are compared to the shipped
     candidate;
   * the frozen ``performance_lab.py`` ``Invalid buffer`` guard lines are
     extracted and executed the same way;
   * the frozen ``native_radio_tab.h`` (Qt/C++) CANNOT execute in Python:
     its parity is (a) the verbatim presence of every frozen line, bound,
     string and comment in the blob's own source text and (b) an
     arithmetic reference of the quoted C++ expressions (the documented
     ``qBound`` and C++ truncating division), stated explicitly here;
   * the documented ``RADIO_UX_SYNC_REVIEW.md`` statements are quoted
     verbatim the same way.
3. **Honesty tests** — nothing is invented: an OFF gate never requests a
   cache, an unchanged request never restarts audio, a malformed station
   identifier is refused, an empty lag window has no p80, no automatic
   restart exists, the candidate imports the standard library only and
   has no runtime dependency on the protected snapshot.

The frozen blobs are the parity reference, never a runtime dependency of
the candidate module.
"""
from __future__ import annotations

import ast
import importlib.util
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_radio_buffer.py, so the worktree root
# is exactly one directory above this one. It is VERIFIED against git below:
# the frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import radio_buffer as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_PATHS = {
    "native_radio_tab.h":
        "source/installed-package/kaffeine_next/native_radio_tab.h",
    "radio_ai.py":
        "source/installed-package/tv_center/radio_ai.py",
    "performance_lab.py":
        "source/installed-package/tv_center/performance_lab.py",
    "RADIO_UX_SYNC_REVIEW.md":
        "source/installed-package/kaffeine_next/RADIO_UX_SYNC_REVIEW.md",
}
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Verbatim lines of the frozen anchors, quoted so a silent drift of the
# candidate cannot hide behind the parity comparison.
FROZEN_LINES = {
    "native_radio_tab.h": (
        'bufferMs_->setRange(0,60000);',
        'bufferMs_->setSingleStep(500);',
        'radioSettings.value(QLatin1String("playbackBufferMs"),12000)).toInt(),',
        'radioSettings.value(QLatin1String("radioBufferEnabled"),false).toBool());',
        '// Legacy 12s network cache is intentionally NOT reenabled just',
        'activePlaybackCacheMs_=quickBuffer_->isChecked()?bufferMs_->value():0;',
        'radioSettings.setValue(QLatin1String("playbackBufferMs"),activePlaybackCacheMs_);',
        'mainBufferSlider_->setRange(0,120);',
        'mainBufferSlider_->setValue(qBound(0,(bufferMs_->value()+250)/500,120));',
        '// Moving a buffer slider is only a PENDING preference. No retune.',
        'setBufferDisplayMs(value*500);',
        'int selectedBufferMs() const {',
        'return qBound(0,bufferMs_->value()*(bufferUnitsSeconds_?1000:1),60000);',
        'int requestedPlaybackBufferMs() const {',
        'return quickBuffer_->isChecked()?selectedBufferMs():0;',
        'void setBufferDisplayMs(int milliseconds) {',
        'const int bounded=qBound(0,milliseconds,60000);',
        'qBound(0,(bounded+500)/1000,60):bounded);',
        'void applyRadioBuffer() {',
        'radioSettings.setValue(QLatin1String("radioBufferDesiredMs"),selectedBufferMs());',
        'radioSettings.setValue(QLatin1String("playbackBufferMs"),desired);',
        'if(desired==activePlaybackCacheMs_) {',
        'syncStatus_->setText(tr("Radio extra buffer unchanged: %1 ms. "',
        '"No audio restart.").arg(desired));',
        'if (!QRegularExpression(QLatin1String("^(?:0x)?[A-Fa-f0-9]{1,8}$"))',
        '.match(sid).hasMatch()) return;',
        '// libVLC network cache applies to media OPEN, not existing',
        'syncStatus_->setText(tr("Requested %1ms cache at media reopen; "',
        'syncStatus_->setText(tr("Extra cache %1ms saved for the next station. "',
        '"No receiver restart.").arg(desired));',
        'while(lagSamples_.size()>8) lagSamples_.removeFirst();',
        'std::sort(values.begin(),values.end());',
        'const int p80=values[values.size()*4/5];',
        'const int rawRecommended=',
        '((6000+p80+sentenceHoldMs+3000+499)/500)*500;',
        'const int recommended=qBound(0,rawRecommended,60000);',
        'if(autoSync_->isChecked() && lagSamples_.size()>=4 &&',
        'now-lastAdjustmentMs_>30000) {',
        'if(qAbs(recommended-selectedBufferMs())>=1500)',
        '" · Above maximum: try fewer target languages or faster model"):',
        '// Advisory only: no slider/prefs mutation and no automatic',
        'radioSettings.value(QLatin1String("radioBufferDesiredMs"),',
        'bufferMs_->setToolTip(tr("Radio libVLC network cache requested at stream OPEN. "',
        '"Range 0–60000 ms (safety limit, 60 s). If changed during playback "',
        '"Requested extra audio cache 0–60 s, 0.5 s steps. "',
        'autoSync_->setChecked(quickBuffer_->isChecked() &&',
    ),
    "radio_ai.py": (
        'if (type(host_audio_cache_ms) is not int or',
        'not 0<=host_audio_cache_ms<=60000):',
        'raise ValueError("Radio audio cache must be 0–60000 ms")',
        '"lag_note":"Radio ASR reads original welle stream. Player caching "',
        '"is an estimate, not a confirmed libVLC presentation clock.",',
        '"host_buffer_accuracy":"requested_not_DAC_verified",',
        '_SID = re.compile(r"(?:0x)?[A-Fa-f0-9]{1,8}\\Z")',
    ),
    "performance_lab.py": (
        'if not 0 <= current_buffer_ms <= 60000:',
        'raise ValueError("Invalid buffer")',
        'def recommend(measurements, current_buffer_ms=0, clip_seconds=6):',
        'suggested_buffer = (max(int(current_buffer_ms),',
        'math.ceil(latency*2)/2*1000)',
        'if latency is not None else int(current_buffer_ms))',
        'latency = (fastest["elapsed_s"]+translation_s+0.8) if fastest else None',
        '"minimum_buffer_ms":int(suggested_buffer),',
        '"note":("One local six-second file is a sample, not guaranteed live DVB "',
        '"throughput. Existing buffer is never decreased and settings "',
        '"change only after explicit GUI confirmation."),',
        '"Check RF reception and MPEG-TS audio PID; buffer cannot recreate lost RF packets."',
    ),
    "RADIO_UX_SYNC_REVIEW.md": (
        'The earlier radio buffer was capped at 20,000 milliseconds. The UI and the actual libVLC per-media network-caching setting now both allow 0–60,000 milliseconds (a finite safety ceiling).',
        'Recommendation = 6,000 ms captured audio + observed p80 Whisper processing + sentence carry delay + 3,000 ms safety margin, rounded to 500 ms. This is a compute estimate, NOT a measurement of audio actually reaching the speakers.',
        'An auto recommendation saves a requested value for NEXT station tune.',
    ),
}

# The frozen guard texts, extracted line-for-line from their blobs and
# executed by the parity layer. Each entry is the first line of the guard
# block and how many lines the block spans.
FROZEN_GUARDS = {
    "radio_ai.py": {
        "first": '    if (type(host_audio_cache_ms) is not int or',
        "lines": 3,
        "argument": "host_audio_cache_ms",
    },
    "performance_lab.py": {
        "first": '    if not 0 <= current_buffer_ms <= 60000:',
        "lines": 2,
        "argument": "current_buffer_ms",
    },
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


def _frozen_blob(name):
    """Bounded, read-only frozen-blob read (blob only, never a tree)."""
    path = FROZEN_PATHS[name]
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


def _frozen_text(name):
    blob = _frozen_blob(name)
    if blob is None:
        return None
    return blob.decode("utf-8", "replace")


def _load_frozen_module(name):
    """Import a frozen single-file module from a test-owned temp file."""
    blob = _frozen_blob(name)
    if blob is None:
        return None
    with tempfile.TemporaryDirectory(prefix="tihulu-frozen-") as temp:
        path = Path(temp) / name
        path.write_bytes(blob)
        spec = importlib.util.spec_from_file_location(
            f"_frozen_{name.replace('.', '_')}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


def _extract_guard(name):
    """Execute the frozen guard lines, extracted verbatim from the blob.

    The frozen guard block (an ``if`` with its ``raise``) is sliced out of
    the blob's own source text, wrapped in a function header and the
    frozen pass-through return, and executed: the executed code IS the
    frozen code. Returns the callable, or None when the blob is unreadable
    or the anchor block moved.
    """
    text = _frozen_text(name)
    guard = FROZEN_GUARDS[name]
    if text is None:
        return None
    lines = text.splitlines()
    try:
        start = lines.index(guard["first"])
    except ValueError:
        return None
    block = lines[start:start+guard["lines"]]
    source = ("def _frozen_guard(%s):\n" % guard["argument"]
              + "\n".join(block) + "\n    return %s\n" % guard["argument"])
    namespace = {}       # no built help needed: the frozen text is plain
    try:
        exec(compile(source, f"<frozen {name}>", "exec"), namespace)
    except (SyntaxError, ValueError):
        return None
    return namespace["_frozen_guard"]


FROZEN_GUARD_CALLS = {name: _extract_guard(name)
                      for name in FROZEN_GUARDS}
FROZEN_LAB = _load_frozen_module("performance_lab.py")
FROZEN_READY = (all(value is not None for value in FROZEN_GUARD_CALLS.values())
                and FROZEN_LAB is not None)


def skip_unless_frozen(func):
    """Mark a parity test as skipped when a frozen blob is unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blob unreadable from this worktree"
                               )(func)


def run_guard(name, value):
    """The frozen guard's answer for one synthetic value.

    Returns ``("accepted", value)`` or ``("raised", message)`` — the same
    classification the candidate comparison uses.
    """
    guard = FROZEN_GUARD_CALLS[name]
    try:
        return ("accepted", guard(value))
    except ValueError as exc:
        return ("raised", str(exc))


def run_candidate_guard(name, value):
    """The candidate's answer for the same synthetic value."""
    if name == "radio_ai.py":
        function = candidate.validate_host_audio_cache
    else:
        function = candidate.validate_benchmark_buffer
    try:
        return ("accepted", function(value))
    except ValueError as exc:
        return ("raised", str(exc))


# The documented qBound and C++ truncating division the frozen Qt code
# uses; the arithmetic reference below is built from these ONLY, so the
# quoted C++ lines and this reference cannot drift apart silently.
def qbound(low, value, high):
    return max(low, min(value, high))


def c_div(value, divisor):
    """C++ integer division (truncating), like ``(a+b)/500`` on ints."""
    quotient = abs(value)//divisor
    return -quotient if value < 0 else quotient


# ---------------------------------------------------------------------------
# Synthetic helpers (plain numbers, no widget, settings or player).
# ---------------------------------------------------------------------------
def asr_measurement(elapsed_s, backend="cpu", model_path="/tmp/model"):
    """One synthetic successful ASR measurement, as ``recommend`` reads it."""
    return {"kind": "asr", "status": "ok", "nonempty_text": True,
            "elapsed_s": elapsed_s, "backend": backend,
            "model_path": model_path}


def translation_measurement(engine, source, target, elapsed_s):
    """One synthetic successful translation measurement."""
    return {"kind": "translation", "status": "ok", "engine": engine,
            "source": source, "target": target, "elapsed_s": elapsed_s}


def two_pair_measurements(asr_s=2.5, first_s=1.0, second_s=1.5):
    """Both requested directions covered by one engine, deterministically."""
    return [
        asr_measurement(asr_s),
        translation_measurement("argos", "de", "en", first_s),
        translation_measurement("argos", "de", "tr", second_s),
    ]


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class BoundContractTests(unittest.TestCase):
    """The frozen bounds, step, defaults and clamp decisions."""

    def test_the_frozen_bounds_and_step(self):
        self.assertEqual(candidate.BUFFER_MIN_MS, 0)
        self.assertEqual(candidate.BUFFER_MAX_MS, 60000)
        self.assertEqual(candidate.BUFFER_STEP_MS, 500)
        self.assertEqual(candidate.SLIDER_MAX_STEPS, 120)
        self.assertEqual(candidate.SPINBOX_MAX_SECONDS, 60)

    def test_the_frozen_defaults(self):
        self.assertEqual(candidate.LEGACY_DEFAULT_BUFFER_MS, 12000)
        self.assertIs(candidate.DEFAULT_BUFFER_ENABLED, False)

    def test_the_clamp_pulls_out_of_window_values_back(self):
        self.assertEqual(candidate.clamp_buffer_ms(0), 0)
        self.assertEqual(candidate.clamp_buffer_ms(60000), 60000)
        self.assertEqual(candidate.clamp_buffer_ms(60001), 60000)
        self.assertEqual(candidate.clamp_buffer_ms(-5), 0)
        self.assertEqual(candidate.clamp_buffer_ms(14500), 14500)

    def test_the_selected_value_converts_seconds_units(self):
        self.assertEqual(candidate.selected_buffer_ms(12, True), 12000)
        self.assertEqual(candidate.selected_buffer_ms(12000), 12000)
        self.assertEqual(candidate.selected_buffer_ms(12), 12)
        self.assertEqual(candidate.selected_buffer_ms(0, True), 0)
        self.assertEqual(candidate.selected_buffer_ms(61, True), 60000)


class GateContractTests(unittest.TestCase):
    """The frozen opt-in gate and stored-preference chain."""

    def test_an_enabled_gate_requests_the_selected_value(self):
        self.assertEqual(
            candidate.requested_playback_buffer_ms(True, 9000), 9000)
        self.assertEqual(
            candidate.requested_playback_buffer_ms(True, 0), 0)

    def test_a_disabled_gate_requests_no_extra_cache(self):
        self.assertEqual(
            candidate.requested_playback_buffer_ms(False, 9000), 0)
        self.assertEqual(
            candidate.requested_playback_buffer_ms(False, 60000), 0)

    def test_the_stored_preference_chain(self):
        self.assertEqual(candidate.stored_buffer_preference(9000), 9000)
        self.assertEqual(candidate.stored_buffer_preference(None, 7000), 7000)
        self.assertEqual(candidate.stored_buffer_preference(None),
                         candidate.LEGACY_DEFAULT_BUFFER_MS)

    def test_the_initial_spinbox_value_is_clamped(self):
        self.assertEqual(candidate.initial_spinbox_value(9000), 9000)
        self.assertEqual(candidate.initial_spinbox_value(None, 7000), 7000)
        self.assertEqual(candidate.initial_spinbox_value(),
                         candidate.LEGACY_DEFAULT_BUFFER_MS)
        self.assertEqual(candidate.initial_spinbox_value(99000), 60000)


class DisplayContractTests(unittest.TestCase):
    """The frozen slider and seconds display conversions."""

    def test_the_slider_step_rounds_to_the_nearest_step(self):
        self.assertEqual(candidate.slider_step_for_buffer(0), 0)
        self.assertEqual(candidate.slider_step_for_buffer(250), 1)
        self.assertEqual(candidate.slider_step_for_buffer(60000), 120)
        self.assertEqual(candidate.slider_step_for_buffer(60001), 120)

    def test_the_slider_step_back_to_milliseconds(self):
        self.assertEqual(candidate.buffer_ms_for_slider_step(0), 0)
        self.assertEqual(candidate.buffer_ms_for_slider_step(120), 60000)

    def test_the_seconds_display_rounds_up_and_clamps(self):
        self.assertEqual(candidate.display_value_for_buffer(60000, True), 60)
        self.assertEqual(candidate.display_value_for_buffer(0, True), 0)
        self.assertEqual(candidate.display_value_for_buffer(59999, True), 60)
        self.assertEqual(candidate.display_value_for_buffer(14500), 14500)
        self.assertEqual(candidate.display_value_for_buffer(60001), 60000)

    def test_the_status_renderer_substitutes_the_single_argument(self):
        self.assertEqual(candidate.render_status("x %1 y", 7), "x 7 y")
        self.assertEqual(
            candidate.render_status(candidate.STATUS_UNCHANGED, 9000),
            "Radio extra buffer unchanged: 9000 ms. No audio restart.")


class PersistenceContractTests(unittest.TestCase):
    """The frozen apply persistence payload."""

    def test_an_enabled_apply_writes_the_gated_value(self):
        stored = candidate.buffer_persistence(True, 9000)
        self.assertEqual(stored["radioBufferDesiredMs"], 9000)
        self.assertIs(stored["radioBufferEnabled"], True)
        self.assertEqual(stored["playbackBufferMs"], 9000)

    def test_a_disabled_apply_writes_zero_cache_but_keeps_the_desire(self):
        stored = candidate.buffer_persistence(False, 9000)
        self.assertEqual(stored["radioBufferDesiredMs"], 9000)
        self.assertIs(stored["radioBufferEnabled"], False)
        self.assertEqual(stored["playbackBufferMs"], 0)

    def test_the_desire_is_clamped_before_it_is_remembered(self):
        stored = candidate.buffer_persistence(True, 99000)
        self.assertEqual(stored["radioBufferDesiredMs"], 60000)
        self.assertEqual(stored["playbackBufferMs"], 60000)


class ApplyContractTests(unittest.TestCase):
    """The frozen apply decision and its status strings."""

    def test_an_unchanged_request_never_restarts_audio(self):
        outcome, desired, status = candidate.apply_radio_buffer_decision(
            True, 9000, 9000, True, "0x12ab")
        self.assertEqual(outcome, candidate.APPLY_UNCHANGED)
        self.assertEqual(desired, 9000)
        self.assertEqual(
            status, "Radio extra buffer unchanged: 9000 ms. No audio restart.")

    def test_an_unchanged_request_holds_even_while_playing(self):
        # A disabled gate desiring 0 against an active 0 is unchanged too.
        outcome, _, _ = candidate.apply_radio_buffer_decision(
            False, 0, 0, True, "12ab")
        self.assertEqual(outcome, candidate.APPLY_UNCHANGED)

    def test_a_changed_request_while_playing_reopens(self):
        outcome, desired, status = candidate.apply_radio_buffer_decision(
            True, 9000, 0, True, "0x12ab")
        self.assertEqual(outcome, candidate.APPLY_REOPEN)
        self.assertEqual(desired, 9000)
        self.assertEqual(
            status, "Requested 9000ms cache at media reopen; captions "
                    "restarted to discard old audio timeline. DAC delay "
                    "unverified.")

    def test_a_malformed_station_refuses_the_reopen(self):
        for sid in ("", "zzz", "0x123456789", "0x12abz", None, 42):
            outcome, _, status = candidate.apply_radio_buffer_decision(
                True, 9000, 0, True, sid)
            self.assertEqual(outcome, candidate.APPLY_REFUSED, sid)
            self.assertIsNone(status)

    def test_a_well_formed_station_identifier_is_accepted(self):
        for sid in ("12ab", "0x12ab", "0", "ABCDEF01", "a"):
            self.assertTrue(candidate.is_valid_playing_sid(sid), sid)

    def test_a_changed_request_without_playback_is_deferred(self):
        outcome, desired, status = candidate.apply_radio_buffer_decision(
            True, 9000, 0, False, "")
        self.assertEqual(outcome, candidate.APPLY_DEFERRED)
        self.assertEqual(desired, 9000)
        self.assertEqual(
            status, "Extra cache 9000ms saved for the next station. "
                    "No receiver restart.")

    def test_a_disabled_changed_request_while_playing_reopens_to_zero(self):
        # Turning the gate OFF against an active cache is a change too:
        # the GATED desired value is 0, so the frozen branch reopens the
        # media for the 0 ms cache instead of answering "unchanged".
        outcome, desired, _ = candidate.apply_radio_buffer_decision(
            False, 9000, 9000, True, "12ab")
        self.assertEqual(outcome, candidate.APPLY_REOPEN)
        self.assertEqual(desired, 0)

    def test_the_frozen_status_strings_are_the_frozen_ones(self):
        self.assertEqual(candidate.STATUS_UNCHANGED,
                         "Radio extra buffer unchanged: %1 ms. "
                         "No audio restart.")
        self.assertEqual(candidate.STATUS_REOPEN,
                         "Requested %1ms cache at media reopen; captions "
                         "restarted to discard old audio timeline. DAC "
                         "delay unverified.")
        self.assertEqual(candidate.STATUS_DEFERRED,
                         "Extra cache %1ms saved for the next station. "
                         "No receiver restart.")


class AdvisoryContractTests(unittest.TestCase):
    """The frozen advisory estimate and its gates."""

    def test_the_rolling_window_keeps_the_last_eight(self):
        samples = list(range(12))
        self.assertEqual(candidate.rolling_lag_samples(samples),
                         [4, 5, 6, 7, 8, 9, 10, 11])

    def test_the_p80_uses_the_frozen_index_arithmetic(self):
        window = [10, 20, 30, 40, 50, 60, 70, 80]
        self.assertEqual(candidate.p80_lag_sample(window), 70)
        self.assertEqual(candidate.p80_lag_sample([5]), 5)

    def test_an_empty_window_has_no_p80(self):
        self.assertIsNone(candidate.p80_lag_sample([]))

    def test_the_recommendation_formula_and_ceiling(self):
        # 6000 + 700 + 5000 + 3000 + 499 = 15199 -> floor onto 500 ms
        # steps = 15000 (the frozen 499 bias rounds UP from 14700).
        self.assertEqual(candidate.recommended_buffer_ms(700, 5000), 15000)
        # A no-load estimate still carries capture plus safety: 9499 ms
        # rounds to 9000.
        self.assertEqual(candidate.recommended_buffer_ms(0, 0), 9000)
        # An above-ceiling estimate is clamped to the frozen ceiling.
        self.assertEqual(
            candidate.recommended_buffer_ms(50000, 40000), 60000)
        self.assertTrue(candidate.recommendation_above_ceiling(50000, 40000))
        self.assertFalse(candidate.recommendation_above_ceiling(700, 5000))

    def test_the_advisory_gate(self):
        self.assertTrue(candidate.auto_adjusts_now(True, 4, 60000, 0))
        self.assertFalse(candidate.auto_adjusts_now(True, 3, 60000, 0))
        self.assertFalse(candidate.auto_adjusts_now(True, 4, 29999, 0))
        self.assertTrue(candidate.auto_adjusts_now(True, 4, 30001, 0))
        self.assertFalse(candidate.auto_adjusts_now(False, 8, 90000, 0))

    def test_the_advisory_delta(self):
        self.assertTrue(candidate.advisory_difference_noticed(10500, 9000))
        self.assertFalse(candidate.advisory_difference_noticed(10499, 9000))
        self.assertTrue(candidate.advisory_difference_noticed(10501, 9000))

    def test_the_advisory_strings_are_the_frozen_ones(self):
        self.assertEqual(candidate.ADVISORY_CEILING_NOTE,
                         " · Above maximum: try fewer target languages or "
                         "faster model")
        self.assertEqual(candidate.ADVISORY_SUGGESTION,
                         "Suggested audio cache %1 ms · currently %2 ms. "
                         "Advice only, radio and AI captions uninterrupted.")
        self.assertIn("no automatic libVLC/Whisper restart",
                      candidate.ADVISORY_COMMENT)


class ValidationContractTests(unittest.TestCase):
    """The frozen validation guards and the never-decrease rule."""

    def test_the_host_cache_guard_accepts_the_window(self):
        for value in (0, 1, 12000, 60000):
            self.assertEqual(
                candidate.validate_host_audio_cache(value), value)

    def test_the_host_cache_guard_refuses_everything_else(self):
        for value in (60001, -1, True, False, 2.5, "500", None):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_host_audio_cache(value)
            self.assertEqual(str(caught.exception),
                             candidate.HOST_CACHE_REFUSAL)

    def test_the_benchmark_guard(self):
        for value in (0, 60000):
            self.assertEqual(candidate.validate_benchmark_buffer(value),
                             value)
        for value in (-1, 60001):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_benchmark_buffer(value)
            self.assertEqual(str(caught.exception),
                             candidate.BENCHMARK_BUFFER_REFUSAL)

    def test_the_end_to_end_latency_term(self):
        self.assertEqual(candidate.end_to_end_latency_s(2.5, 2.5), 5.8)
        self.assertEqual(candidate.end_to_end_latency_s(0, 0),
                         candidate.ASR_OVERHEAD_S)

    def test_the_never_decrease_rule(self):
        # 5.8 s -> ceil(11.6)/2*1000 = 6000 ms.
        self.assertEqual(candidate.suggested_buffer_ms(5.8, 0), 6000)
        self.assertEqual(candidate.suggested_buffer_ms(5.8, 9000), 9000)
        # 1.3 s -> ceil(2.6) = 3 -> 1500 ms.
        self.assertEqual(candidate.suggested_buffer_ms(1.3, 0), 1500)
        # No latency keeps the existing buffer.
        self.assertEqual(candidate.suggested_buffer_ms(None, 4200), 4200)

    def test_the_frozen_refusal_and_note_strings(self):
        self.assertEqual(candidate.HOST_CACHE_REFUSAL,
                         "Radio audio cache must be 0–60000 ms")
        self.assertEqual(candidate.BENCHMARK_BUFFER_REFUSAL,
                         "Invalid buffer")
        self.assertEqual(candidate.PERFORMANCE_NOTE,
                         "One local six-second file is a sample, not "
                         "guaranteed live DVB throughput. Existing buffer "
                         "is never decreased and settings change only after "
                         "explicit GUI confirmation.")
        self.assertEqual(candidate.RF_REFUSAL,
                         "Check RF reception and MPEG-TS audio PID; buffer "
                         "cannot recreate lost RF packets.")


class CapabilityContractTests(unittest.TestCase):
    """The frozen capability statements, quoted."""

    def test_the_capability_statements(self):
        self.assertEqual(candidate.HOST_BUFFER_ACCURACY,
                         "requested_not_DAC_verified")
        self.assertEqual(candidate.PLAYER_CACHING_NOTE,
                         "Radio ASR reads original welle stream. Player "
                         "caching is an estimate, not a confirmed libVLC "
                         "presentation clock.")
        self.assertIn("0–60,000 milliseconds (a finite safety ceiling)",
                      candidate.SAFETY_CEILING_NOTE)
        self.assertIn("rounded to 500 ms",
                      candidate.RECOMMENDATION_FORMULA_NOTE)
        self.assertIn("separately recorded applied value",
                      candidate.REQUESTED_APPLIED_NOTE)

    def test_the_frozen_tooltips_and_comments(self):
        self.assertEqual(candidate.BUFFER_TOOLTIP,
                         "Radio libVLC network cache requested at stream "
                         "OPEN. Range 0–60000 ms (safety limit, 60 s). If "
                         "changed during playback it remains PENDING until "
                         "Apply or the next station; not verified physical "
                         "DAC/ALSA delay.")
        self.assertEqual(candidate.SLIDER_TOOLTIP,
                         "Requested extra audio cache 0–60 s, 0.5 s steps. "
                         "Remains pending until Apply buffer, which may "
                         "briefly restart audio. Not a measurement of "
                         "actual speaker/DAC delay.")
        self.assertEqual(candidate.SLIDER_PENDING_COMMENT,
                         "Moving a buffer slider is only a PENDING "
                         "preference. No retune.")


# ---------------------------------------------------------------------------
# 2. Parity tests.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenGuardParityTests(unittest.TestCase):
    """The frozen Python guards, executed on the same synthetic values."""

    HOST_VALUES = (0, 1, 12000, 60000, 60001, -1, True, False, 2.5, "500",
                   None)
    BENCH_VALUES = (0, 1, 60000, 60001, -1)

    def test_the_host_cache_guard_matches_the_frozen_one(self):
        for value in self.HOST_VALUES:
            self.assertEqual(run_candidate_guard("radio_ai.py", value),
                             run_guard("radio_ai.py", value), value)

    def test_the_benchmark_guard_matches_the_frozen_one(self):
        for value in self.BENCH_VALUES:
            self.assertEqual(
                run_candidate_guard("performance_lab.py", value),
                run_guard("performance_lab.py", value), value)


@skip_unless_frozen
class FrozenRecommendParityTests(unittest.TestCase):
    """The frozen ``performance_lab.recommend``, executed verbatim."""

    def test_the_measured_latency_sizes_the_suggestion(self):
        result = FROZEN_LAB.recommend(two_pair_measurements(),
                                      current_buffer_ms=0)
        self.assertEqual(result["minimum_buffer_ms"],
                         candidate.suggested_buffer_ms(
                             candidate.end_to_end_latency_s(2.5, 2.5), 0))

    def test_the_note_is_the_frozen_one(self):
        result = FROZEN_LAB.recommend(two_pair_measurements())
        self.assertEqual(result["note"], candidate.PERFORMANCE_NOTE)

    def test_the_existing_buffer_is_never_decreased(self):
        result = FROZEN_LAB.recommend(two_pair_measurements(),
                                      current_buffer_ms=9000)
        self.assertEqual(result["minimum_buffer_ms"], 9000)
        self.assertEqual(
            candidate.suggested_buffer_ms(
                candidate.end_to_end_latency_s(2.5, 2.5), 9000), 9000)

    def test_no_measurements_keep_the_existing_buffer(self):
        result = FROZEN_LAB.recommend([], current_buffer_ms=4200)
        self.assertEqual(result["minimum_buffer_ms"], 4200)
        self.assertEqual(
            candidate.suggested_buffer_ms(None, 4200), 4200)


@skip_unless_frozen
class FrozenQuoteTests(unittest.TestCase):
    """Every verbatim frozen line the composition claims to mirror."""

    def test_the_quoted_lines_exist_in_the_frozen_blobs(self):
        for name, lines in FROZEN_LINES.items():
            text = _frozen_text(name)
            if text is None:
                self.skipTest("frozen blob unreadable")
            for line in lines:
                self.assertIn(line, text, (name, line))


@skip_unless_frozen
class FrozenArithmeticParityTests(unittest.TestCase):
    """The frozen Qt/C++ expressions, quoted and arithmetically mirrored.

    The C++ cannot execute in Python, so this layer states the parity
    method explicitly: the candidate is compared against an arithmetic
    reference built ONLY from the documented ``qBound`` and C++ truncating
    division, while the frozen lines themselves are quoted verbatim by
    ``FrozenQuoteTests``. The reference is written next to the frozen text
    it mirrors so a silent drift of either is visible here.
    """

    def reference_slider_step(self, buffer_ms):
        # native_radio_tab.h line 1513:
        # qBound(0,(bufferMs_->value()+250)/500,120)
        return qbound(0, c_div(buffer_ms+250, 500), 120)

    def reference_display_seconds(self, buffer_ms):
        # native_radio_tab.h lines 4921–4926:
        # const int bounded=qBound(0,milliseconds,60000);
        # qBound(0,(bounded+500)/1000,60):bounded
        bounded = qbound(0, buffer_ms, 60000)
        return qbound(0, c_div(bounded+500, 1000), 60)

    def reference_recommended(self, p80_ms, sentence_hold_ms):
        # native_radio_tab.h lines 6031–6032:
        # ((6000+p80+sentenceHoldMs+3000+499)/500)*500, qBound(0,…,60000)
        raw = c_div(6000+p80_ms+sentence_hold_ms+3000+499, 500)*500
        return qbound(0, raw, 60000)

    def test_the_clamp_matches_the_quoted_qbound(self):
        for value in (-5, 0, 1, 250, 499, 500, 999, 59999, 60000, 60001,
                      99000):
            self.assertEqual(candidate.clamp_buffer_ms(value),
                             qbound(0, value, 60000), value)

    def test_the_slider_step_matches_the_quoted_expression(self):
        for value in (-5, 0, 1, 250, 499, 500, 1000, 59999, 60000, 60001):
            self.assertEqual(candidate.slider_step_for_buffer(value),
                             self.reference_slider_step(value), value)

    def test_the_seconds_display_matches_the_quoted_expression(self):
        for value in (0, 1, 499, 500, 999, 14500, 59999, 60000, 60001):
            self.assertEqual(candidate.display_value_for_buffer(value, True),
                             self.reference_display_seconds(value), value)

    def test_the_recommendation_matches_the_quoted_expression(self):
        for p80, hold in ((0, 0), (700, 5000), (1000, 0), (50000, 40000)):
            self.assertEqual(
                candidate.recommended_buffer_ms(p80, hold),
                self.reference_recommended(p80, hold), (p80, hold))

    def test_the_p80_matches_the_quoted_index_arithmetic(self):
        for window in ([10, 20, 30, 40, 50, 60, 70, 80], [1, 2], [3],
                       list(range(8))):
            values = sorted(window)
            reference = values[len(values)*4//5]
            self.assertEqual(candidate.p80_lag_sample(window), reference,
                             window)


# ---------------------------------------------------------------------------
# 3. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is invented, restarted or silently claimed."""

    def test_the_candidate_imports_the_standard_library_only(self):
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0]
                                for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertTrue(imported <= {"__future__", "math", "re"}, imported)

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

    def test_no_widget_settings_player_or_process_action_exists(self):
        # No OBJECT that could act: the module holds decisions and frozen
        # constants, never a widget, a settings store, a player, a process
        # or a file.
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        called = set()
        named = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(
                    node.func, "id", None)
                if name:
                    called.add(name.lower())
            elif isinstance(node, ast.Attribute):
                named.add(node.attr.lower())
        for marker in ("qsettings", "setvalue", "settext", "play",
                       "subprocess", "popen", "environ", "expanduser",
                       "open", "monotonic", "sleep"):
            self.assertNotIn(marker, called, marker)
            self.assertNotIn(marker, named, marker)

    def test_no_automatic_restart_is_invented(self):
        # The frozen anchors are ADVISORY: no callable in this module can
        # restart audio, retune the receiver or reopen the media. The
        # frozen reopen DECISION is a string this module returns; the
        # quoted strings and the frozen advisory comment are the only
        # places the words appear.
        actions = [name for name in dir(candidate)
                   if callable(getattr(candidate, name))]
        for name in actions:
            for word in ("restart", "retune", "reopen"):
                self.assertNotIn(word, name.lower(), name)
        self.assertIn("no automatic libVLC/Whisper restart",
                      candidate.ADVISORY_COMMENT)

    def test_the_apply_decision_never_mutates_its_inputs(self):
        enabled = True
        selected = 9000
        outcome, desired, status = candidate.apply_radio_buffer_decision(
            enabled, selected, 0, True, "12ab")
        self.assertIs(enabled, True)
        self.assertEqual(selected, 9000)
        self.assertEqual(outcome, candidate.APPLY_REOPEN)
        self.assertEqual(desired, 9000)

    def test_the_rolling_window_returns_a_new_list(self):
        samples = [3, 1, 2]
        kept = candidate.rolling_lag_samples(samples)
        self.assertEqual(samples, [3, 1, 2])
        self.assertEqual(kept, [3, 1, 2])

    def test_an_empty_lag_window_never_fabricates_a_sample(self):
        self.assertIsNone(candidate.p80_lag_sample([]))
        self.assertEqual(candidate.rolling_lag_samples([]), [])

    def test_the_module_holds_no_executable_protected_blob(self):
        # The frozen blobs are a TEST reference: the candidate module must
        # not carry the frozen implementation inside itself. The frozen
        # PATHS and expressions are cited as prose (in the docstring, like
        # every other portable row); what must never appear is frozen CODE
        # — the Qt widget/settings calls and the frozen Python
        # definitions. The module docstring is excluded from the scan.
        source = Path(candidate.__file__).read_text(encoding="utf-8")
        opening = source.index('"""')
        end = source.index('"""', opening+3) + 3
        code = source[end:]
        for marker in ("bufferMs_->", "quickBuffer_->",
                       "new QCheckBox(", "QSettings radioSettings(",
                       "new QSlider(", "new QSpinBox(",
                       "QRegularExpression(",
                       "syncStatus_->", "mainBufferSlider_",
                       "activePlaybackCacheMs_",
                       "def recommend(", "def diagnose_live(",
                       "class BoundedRadioCapture", "checked_runtime_output",
                       "def decode_radio_live("):
            self.assertNotIn(marker, code, marker)


if __name__ == "__main__":
    unittest.main()