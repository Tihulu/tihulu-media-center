#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline radio extra-buffer decision contracts (candidate for the frozen
``radio.buffer`` row: the per-station libVLC network-cache decision).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's per-station radio buffer. The registry row carries no anchor, but
the frozen snapshot at ``7821769eb7aed576dd426ec18ffce3696d93a00d`` carries a
REAL implementation of the decision contract in three places, and its pure
decision halves are ported here, decision for decision, bound for bound,
guard order for guard order and string for string:

* ``source/installed-package/kaffeine_next/native_radio_tab.h`` (frozen ref
  ``7821769…``, blob ``f9c8f7053f3bbb231ab99492c205d3c6902b44a5``) — the DAB
  radio tab's extra-buffer controls and their decision halves:
  * the buffer bounds (line 1495: ``bufferMs_->setRange(0,60000)``), the
    step (line 1496: ``setSingleStep(500)``) and the slider range
    (line 1512: ``mainBufferSlider_->setRange(0,120)``), ported as
    ``BUFFER_MIN_MS``/``BUFFER_MAX_MS``/``BUFFER_STEP_MS``/
    ``SLIDER_MAX_STEPS``;
  * the stored-preference chain (lines 1499–1502: ``radioBufferDesiredMs``
    falling back to the legacy ``playbackBufferMs`` falling back to
    ``12000``, clamped with ``qBound``), ported as
    ``stored_buffer_preference`` with ``LEGACY_DEFAULT_BUFFER_MS``;
  * the opt-in gate (line 1504: ``radioBufferEnabled`` defaults to false,
    and the frozen comment lines 1507–1509: ``Legacy 12s network cache is
    intentionally NOT reenabled just because an earlier installation had
    saved it``), ported as ``DEFAULT_BUFFER_ENABLED`` and
    ``requested_playback_buffer_ms`` (line 4918:
    ``return quickBuffer_->isChecked()?selectedBufferMs():0;`` — an OFF
    gate requests NO extra cache at all);
  * the clamp decision (line 4915: ``selectedBufferMs`` is
    ``qBound(0,bufferMs_->value()*(bufferUnitsSeconds_?1000:1),60000)``),
    ported as ``clamp_buffer_ms`` and ``selected_buffer_ms``;
  * the slider round trip (line 1513: ``setValue(qBound(0,
    (bufferMs_->value()+250)/500,120))`` and line 1535:
    ``setBufferDisplayMs(value*500)``) and the seconds display conversion
    (line 4926: ``qBound(0,(bounded+500)/1000,60):bounded``), ported as
    ``slider_step_for_buffer``/``buffer_ms_for_slider_step``/
    ``display_value_for_buffer``;
  * the persistence decision (lines 4929–4932: apply always writes
    ``radioBufferDesiredMs`` = the selected value, ``radioBufferEnabled``
    and ``playbackBufferMs`` = the gated desired value), ported as
    ``buffer_persistence``;
  * the apply decision (lines 4926–4960): unchanged first (line 4934:
    ``if(desired==activePlaybackCacheMs_)`` answers the frozen unchanged
    message and NEVER restarts audio), then the playing branch guarded by
    the station-identifier pattern (lines 4941–4943:
    ``^(?:0x)?[A-Fa-f0-9]{1,8}$``), which reopens the media because
    ``libVLC network cache applies to media OPEN, not existing stream``
    (lines 4944–4946), and otherwise defers to the next station, ported as
    ``apply_radio_buffer_decision`` with the three frozen status strings
    quoted verbatim (``%1`` placeholders included, rendered by
    ``render_status``);
  * the advisory estimate (lines 6028–6046): a rolling 8-sample lag
    window, its p80 by frozen index arithmetic, the recommendation
    ``((6000+p80+sentenceHoldMs+3000+499)/500)*500`` clamped to 60000,
    the 4-sample minimum, the 30 s cooldown and the 1500 ms advisory
    delta, ported as ``rolling_lag_samples``/``p80_lag_sample``/
    ``recommended_buffer_ms``/``auto_adjusts_now``/
    ``advisory_difference_noticed``, all ADVISORY: the frozen comments
    (lines 6040–6043) ``Advisory only: no slider/prefs mutation and no
    automatic libVLC/Whisper restart every time ASR latency changes`` are
    quoted, not ported as behaviour;
* ``source/installed-package/tv_center/radio_ai.py`` (frozen ref
  ``7821769…``, blob ``3a66a85401f1c5db08cd9fc83387c9aaf1664085``) — the
  ASR worker's host-cache guard (lines 105–107: the integer type check,
  the 0–60000 bound and the frozen ``ValueError`` refusal, ported as
  ``validate_host_audio_cache``) and the frozen capability statements
  (lines 774–775 and 786: the ``lag_note`` and
  ``"host_buffer_accuracy":"requested_not_DAC_verified"``);
* ``source/installed-package/tv_center/performance_lab.py`` (frozen ref
  ``7821769…``, blob ``780b1151e8c8e307fdc9bf920a07da3dbac80dda``) — the
  benchmark's buffer bound (lines 242–243: ``0 <= current_buffer_ms <=
  60000`` raising ``Invalid buffer``, ported as
  ``validate_benchmark_buffer``), the never-decrease rule (lines 49–53:
  the suggestion never drops below the existing buffer, ported as
  ``end_to_end_latency_s`` and ``suggested_buffer_ms``) and the frozen
  ``recommend`` note and the RF refusal (lines 60–61 and 97);
* ``source/installed-package/kaffeine_next/RADIO_UX_SYNC_REVIEW.md``
  (frozen ref ``7821769…``, blob
  ``6b9c63a818cda99628740bf21a2ca75afc1b8b46``) — the documented bounds
  and the requested-versus-applied duality, quoted as capability
  statements (``SAFETY_CEILING_NOTE``, ``RECOMMENDATION_FORMULA_NOTE``,
  ``REQUESTED_APPLIED_NOTE``).

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported decision is an
  exact transcription of the frozen anchor: identical bounds, identical
  clamp semantics (``qBound``), identical gate order, identical refusal
  strings, identical guard order. The offline suite proves it by executing
  the frozen ``radio_ai`` guard and the frozen ``performance_lab``
  ``recommend`` on the SAME synthetic inputs and comparing the answers
  exactly, and by quoting every frozen C++ line, constant and guard order
  from the blob's own source text (the Qt halves cannot execute in Python,
  so their parity is verbatim presence plus an arithmetic reference of the
  quoted C++ expressions, stated explicitly in the suite).
* **Synthetic input only.** No libVLC, no welle.io/welle-cli receiver, no
  USB/DAB adapter, no QSettings, no HOME, no network and no owner data is
  read, started or required: values are plain numbers, strings and
  booleans.
* **The player, settings and UI halves stay in the live tab.** The Qt
  widgets, the ``QSettings`` store, the libVLC player reopen, the caption
  worker stop/restart, the queue clears and the status labels are the
  quoted mechanism: this surface decides the bound, the gate, the clamp,
  the persistence payload, the apply branch, the advisory estimate and
  the validation, and never touches a widget, a settings file, a media
  URL or a subprocess.
* **Nothing is invented.** The 0–60000 ms range, the 500 ms step, the
  120-step slider, the 12000 ms legacy default, the 6000 ms capture and
  3000 ms safety terms, the 1500 ms delta, the 8/4-sample window, the
  30 s cooldown and every refusal string are the frozen constants. No
  automatic restart, no silent retune, no preemptive buffering, no
  automatic Apply and no DAC claim is added here, exactly like the frozen
  anchor.
* **Standard library only** (``math`` and ``re``) — and no import of the
  protected snapshot at runtime: the frozen blobs are a TEST reference,
  never a runtime dependency.

This is an offline contract surface. It is NOT the live radio buffer
control, NOT a libVLC configuration action and NOT a speaker-delay
measurement: the actual network-cache request at stream OPEN, the media
reopen and the QSettings writes remain separate owner-authorized
acceptance gates. A requested buffer is never proof of delivered audio
delay, exactly as the frozen anchor requires.
"""
from __future__ import annotations

import math
import re

# ---------------------------------------------------------------------------
# Frozen constants (native_radio_tab.h, 7821769…)
# ---------------------------------------------------------------------------

# The frozen buffer bounds (line 1495) and step (line 1496): an extra
# buffer request only exists inside 0–60000 ms and moves in 500 ms steps.
BUFFER_MIN_MS = 0
BUFFER_MAX_MS = 60000
BUFFER_STEP_MS = 500

# The frozen slider range (line 1512): 120 steps of the 500 ms step cover
# the whole 0–60 s span.
SLIDER_MAX_STEPS = 120

# The seconds-display bound of the spinbox (line 4926, the 60 in
# ``qBound(0,(bounded+500)/1000,60)``).
SPINBOX_MAX_SECONDS = 60

# The frozen stored-preference fallback (line 1501): the legacy 12000 ms
# network cache value is only remembered, never re-enabled (comment lines
# 1507–1509).
LEGACY_DEFAULT_BUFFER_MS = 12000

# The frozen opt-in default (line 1504): extra buffering is OFF until the
# owner explicitly enables it.
DEFAULT_BUFFER_ENABLED = False

# The frozen advisory-estimate terms (line 6031): 6000 ms captured audio
# plus the observed p80 plus the sentence carry, the 3000 ms safety margin
# and the 499 ms rounding bias that lands on the 500 ms step.
ESTIMATE_CAPTURE_MS = 6000
ESTIMATE_SAFETY_MARGIN_MS = 3000
ESTIMATE_ROUNDING_BIAS_MS = 499

# The frozen advisory thresholds (lines 6028–6046).
LAG_SAMPLE_LIMIT = 8
LAG_SAMPLE_MINIMUM = 4
AUTO_ADJUST_COOLDOWN_MS = 30000
ADVISORY_DELTA_MS = 1500

# The frozen frozen worker overhead inside the latency estimate
# (performance_lab.py line 53: ``+0.8``).
ASR_OVERHEAD_S = 0.8

# The frozen apply outcomes (native_radio_tab.h lines 4934–4960).
APPLY_UNCHANGED = "unchanged"
APPLY_REOPEN = "reopen"
APPLY_DEFERRED = "deferred"
APPLY_REFUSED = "refused"

# The frozen status strings (lines 4936–4937, 4957–4959), quoted verbatim
# with their ``%1`` placeholders; ``render_status`` substitutes the value
# the frozen ``.arg()`` call would.
STATUS_UNCHANGED = "Radio extra buffer unchanged: %1 ms. No audio restart."
STATUS_REOPEN = ("Requested %1ms cache at media reopen; captions restarted "
                 "to discard old audio timeline. DAC delay unverified.")
STATUS_DEFERRED = ("Extra cache %1ms saved for the next station. "
                   "No receiver restart.")

# The frozen advisory strings (lines 6044–6053), quoted verbatim.
ADVISORY_FORMAT = ("Whisper p80 %1 ms · sentence hold %2 ms · estimated "
                   "needed buffer %3 ms (safety ceiling 60000 ms)%4. "
                   "Live output clock NOT verified.")
ADVISORY_CEILING_NOTE = (" · Above maximum: try fewer target languages or "
                         "faster model")
ADVISORY_SUGGESTION = ("Suggested audio cache %1 ms · currently %2 ms. "
                       "Advice only, radio and AI captions uninterrupted.")

# The frozen refusals and notes.
HOST_CACHE_REFUSAL = "Radio audio cache must be 0–60000 ms"
BENCHMARK_BUFFER_REFUSAL = "Invalid buffer"
PERFORMANCE_NOTE = ("One local six-second file is a sample, not guaranteed "
                    "live DVB throughput. Existing buffer is never decreased "
                    "and settings change only after explicit GUI "
                    "confirmation.")
RF_REFUSAL = ("Check RF reception and MPEG-TS audio PID; buffer cannot "
              "recreate lost RF packets.")

# The frozen capability statements (radio_ai.py lines 774–775 and 786),
# quoted verbatim.
HOST_BUFFER_ACCURACY = "requested_not_DAC_verified"
PLAYER_CACHING_NOTE = ("Radio ASR reads original welle stream. Player "
                       "caching is an estimate, not a confirmed libVLC "
                       "presentation clock.")

# The frozen tooltips (lines 1550–1553 and 1520–1523), quoted verbatim.
BUFFER_TOOLTIP = ("Radio libVLC network cache requested at stream OPEN. "
                  "Range 0–60000 ms (safety limit, 60 s). If changed "
                  "during playback it remains PENDING until Apply or the "
                  "next station; not verified physical DAC/ALSA delay.")
SLIDER_TOOLTIP = ("Requested extra audio cache 0–60 s, 0.5 s steps. "
                  "Remains pending until Apply buffer, which may briefly "
                  "restart audio. Not a measurement of actual speaker/DAC "
                  "delay.")

# The frozen comments that ARE the contract (lines 589, 4945, 6041–6043).
SLIDER_PENDING_COMMENT = ("Moving a buffer slider is only a PENDING "
                          "preference. No retune.")
REOPEN_MEDIA_COMMENT = ("libVLC network cache applies to media OPEN, not "
                        "existing stream. Explicitly reopen when the owner "
                        "chooses a new buffer; this can briefly interrupt "
                        "sound.")
ADVISORY_COMMENT = ("Advisory only: no slider/prefs mutation and no "
                    "automatic libVLC/Whisper restart every time ASR "
                    "latency changes. Offset and actual playback cache "
                    "remain fixed until explicit user Apply, as with the "
                    "stable TV captions.")

# The documented statements (RADIO_UX_SYNC_REVIEW.md, blob 6b9c63a8…).
SAFETY_CEILING_NOTE = ("The earlier radio buffer was capped at 20,000 "
                       "milliseconds. The UI and the actual libVLC "
                       "per-media network-caching setting now both allow "
                       "0–60,000 milliseconds (a finite safety ceiling).")
RECOMMENDATION_FORMULA_NOTE = ("Recommendation = 6,000 ms captured audio + "
                               "observed p80 Whisper processing + sentence "
                               "carry delay + 3,000 ms safety margin, "
                               "rounded to 500 ms. This is a compute "
                               "estimate, NOT a measurement of audio "
                               "actually reaching the speakers.")
REQUESTED_APPLIED_NOTE = ("An auto recommendation saves a requested value "
                          "for NEXT station tune. The active stream has a "
                          "separately recorded applied value, used for "
                          "subtitle scheduling and the progress bar. No "
                          "automatic audio restart by default. If users "
                          "explicitly allow auto audio restart, it is "
                          "limited to at most once per 180 seconds and at "
                          "least 5,000 ms of meaningful increased demand. "
                          "Manual Apply restarts the live DAB audio and "
                          "resets the AI worker to prevent using the "
                          "previous timeline. An interruption is possible.")

# The frozen playing-station guard (line 4942), the same identifier class
# the frozen worker validates (radio_ai.py line 33,
# ``re.compile(r"(?:0x)?[A-Fa-f0-9]{1,8}\Z")`` with ``fullmatch``).
PLAYING_SID_PATTERN = r"(?:0x)?[A-Fa-f0-9]{1,8}\Z"


# ---------------------------------------------------------------------------
# Frozen bounds and clamp decisions
# ---------------------------------------------------------------------------

def clamp_buffer_ms(value):
    """The frozen ``qBound(0,…,60000)`` clamp, verbatim (lines 4915, 4921).

    Any requested value is pulled back into the frozen 0–60000 ms window:
    a negative request becomes 0 and an above-ceiling request becomes the
    60000 ms safety ceiling itself, never an invented larger number. The
    frozen spinbox range (line 1495) and the slider range (line 1512)
    already keep the UI inside this window; the clamp is the decision a
    stored or programmatic value still passes through.
    """
    return max(BUFFER_MIN_MS, min(int(value), BUFFER_MAX_MS))


def selected_buffer_ms(buffer_ms, units_seconds=False):
    """The frozen ``selectedBufferMs`` decision, verbatim (lines 4914–4915).

    The selected extra-buffer value is the widget value expressed in
    milliseconds (seconds units are multiplied by 1000, exactly like the
    frozen ternary) and then clamped to the frozen window. A caller that
    already holds milliseconds leaves ``units_seconds`` false.
    """
    return clamp_buffer_ms(buffer_ms*(1000 if units_seconds else 1))


def requested_playback_buffer_ms(enabled, selected_ms):
    """The frozen opt-in gate, verbatim (lines 4917–4918).

    An enabled gate requests the SELECTED value — which the frozen gate
    reads through ``selectedBufferMs()``, so the request is always the
    clamped one; a disabled gate requests NO extra cache at all, so the
    demodulator and device latency are never silently replaced by a cache
    request the owner never enabled.
    """
    return clamp_buffer_ms(selected_ms) if enabled else 0


def stored_buffer_preference(desired_ms, legacy_ms=None):
    """The frozen stored-preference chain, verbatim (lines 1499–1502).

    The remembered desired value wins when present; otherwise the legacy
    ``playbackBufferMs`` value is remembered; otherwise the frozen 12000 ms
    default applies. Remembering is NOT enabling: the legacy value is only
    preserved for the next explicit enable (comment lines 1507–1509), and
    the gate default stays OFF (``DEFAULT_BUFFER_ENABLED``).
    """
    if desired_ms is None:
        if legacy_ms is None:
            return LEGACY_DEFAULT_BUFFER_MS
        return int(legacy_ms)
    return int(desired_ms)


def initial_spinbox_value(desired_ms=None, legacy_ms=None):
    """The frozen constructor read, verbatim (lines 1499–1502).

    The remembered preference clamped with the frozen ``qBound``: a stored
    value outside 0–60000 ms is pulled back into the window instead of
    reaching the player.
    """
    return clamp_buffer_ms(stored_buffer_preference(desired_ms, legacy_ms))


# ---------------------------------------------------------------------------
# Frozen display conversions (slider <-> spinbox)
# ---------------------------------------------------------------------------

def slider_step_for_buffer(buffer_ms):
    """The frozen pending-slider position, verbatim (line 1513).

    A millisecond value maps to its 500 ms step with the frozen rounding
    bias ``+250`` (round to the NEAREST step, not up), clamped to the
    120-step slider. Moving the slider stays a pending preference: no
    retune happens here (comment line 589).
    """
    return max(0, min((int(buffer_ms)+250)//BUFFER_STEP_MS,
                      SLIDER_MAX_STEPS))


def buffer_ms_for_slider_step(step):
    """The frozen slider-to-milliseconds read, verbatim (line 1535).

    One slider step is exactly 500 ms, so the display value is the step
    times the frozen step; the spinbox conversion then re-clamps it.
    """
    return int(step)*BUFFER_STEP_MS


def display_value_for_buffer(buffer_ms, units_seconds=False):
    """The frozen ``setBufferDisplayMs`` decision, verbatim (lines 4920–4924).

    The pending value is clamped to the frozen window first, then shown in
    the spinbox: seconds units round UP to the next whole second with the
    frozen ``+500`` bias clamped to 60 (line 4926: ``qBound(0,(bounded+500)
    /1000,60):bounded``), millisecond units show the bounded value.
    """
    bounded = clamp_buffer_ms(buffer_ms)
    if units_seconds:
        return max(0, min((bounded+500)//1000, SPINBOX_MAX_SECONDS))
    return bounded


def render_status(format_text, value):
    """The frozen ``.arg()`` substitution of a ``%1`` status placeholder.

    The frozen status strings carry ``%1`` placeholders filled by
    QString::arg; this substitutes the single argument so the offline
    surface can report the very sentence the live tab would set. Exactly
    one placeholder is substituted, like the frozen single ``.arg()``
    call; no other placeholder, no translation and no re-wording happens
    here.
    """
    return format_text.replace("%1", str(value), 1)


# ---------------------------------------------------------------------------
# Frozen persistence and apply decisions
# ---------------------------------------------------------------------------

def buffer_persistence(enabled, selected_ms):
    """The frozen apply persistence payload, verbatim (lines 4929–4932).

    Applying writes exactly three values: the DESIRED selection is always
    remembered (``radioBufferDesiredMs``), the gate state is remembered
    (``radioBufferEnabled``) and the playback cache is the GATED value
    (``playbackBufferMs`` — 0 while the gate is OFF). The requested and
    the applied value therefore stay distinguishable, exactly like the
    documented next-station/active-stream duality
    (``REQUESTED_APPLIED_NOTE``).
    """
    desired = requested_playback_buffer_ms(enabled, selected_ms)
    return {
        "radioBufferDesiredMs": clamp_buffer_ms(selected_ms),
        "radioBufferEnabled": bool(enabled),
        "playbackBufferMs": desired,
    }


def is_valid_playing_sid(sid):
    """The frozen playing-station guard, verbatim (lines 4941–4943).

    Only a well-formed welle station identifier may trigger a media
    reopen: the frozen ``QRegularExpression``
    ``^(?:0x)?[A-Fa-f0-9]{1,8}$`` is applied with full-match semantics
    (the same class the frozen worker compiles at radio_ai.py line 33), so
    an ``0x`` prefix is optional and at most eight hex digits follow.
    """
    return (isinstance(sid, str)
            and re.fullmatch(PLAYING_SID_PATTERN, sid) is not None)


def apply_radio_buffer_decision(enabled, selected_ms, active_ms, playing,
                                sid):
    """The frozen ``applyRadioBuffer`` decision, verbatim (lines 4926–4960).

    Decides what an explicit Apply does, in the frozen order:

    1. the desired value is the GATED one (OFF requests nothing);
    2. an unchanged request answers the frozen unchanged status and NEVER
       restarts audio (lines 4934–4938);
    3. while a station is playing, a malformed station identifier refuses
       the reopen (lines 4941–4943) — nothing is reopened, no status;
    4. otherwise the frozen decision is a media REOPEN, because the libVLC
       network cache applies at media OPEN and not to the existing stream
       (lines 4944–4946), with the frozen reopen status;
    5. with nothing playing the request is DEFERRED to the next station
       with the frozen deferred status (lines 4958–4960).

    Returns the frozen triple ``(outcome, desired_ms, status)``. The
    caption-worker restart and queue clears the frozen branch performs are
    the quoted mechanism, executed by the live tab only.
    """
    desired = requested_playback_buffer_ms(enabled, selected_ms)
    if desired == active_ms:
        return APPLY_UNCHANGED, desired, render_status(STATUS_UNCHANGED,
                                                       desired)
    if playing:
        if not is_valid_playing_sid(sid):
            return APPLY_REFUSED, desired, None
        return APPLY_REOPEN, desired, render_status(STATUS_REOPEN, desired)
    return APPLY_DEFERRED, desired, render_status(STATUS_DEFERRED, desired)


# ---------------------------------------------------------------------------
# Frozen advisory estimate (auto size · ASR + safety)
# ---------------------------------------------------------------------------

def rolling_lag_samples(samples):
    """The frozen rolling lag window, verbatim (lines 6027–6029).

    At most the last eight observed inference samples are kept: an older
    sample never outlives a newer one, and the window bounds the estimate
    just like the frozen ``while(lagSamples_.size()>8)`` loop.
    """
    kept = [sample for sample in samples][-LAG_SAMPLE_LIMIT:]
    return kept


def p80_lag_sample(samples):
    """The frozen p80 of the rolling window, verbatim (line 6030).

    The sorted window's element at frozen index ``size()*4/5`` — the same
    truncated integer arithmetic the C++ uses — is the observed p80. An
    empty window has no p80 and answers ``None``; nothing is extrapolated.
    """
    values = sorted(int(sample) for sample in samples)
    if not values:
        return None
    return values[len(values)*4//5]


def recommended_buffer_ms(p80_ms, sentence_hold_ms):
    """The frozen auto-size recommendation, verbatim (lines 6031–6032).

    6000 ms of captured audio plus the observed p80 plus the sentence
    carry delay plus a 3000 ms safety margin, rounded UP onto the 500 ms
    step with the frozen 499 bias, then clamped to the 60000 ms ceiling.
    The formula is the documented compute estimate
    (``RECOMMENDATION_FORMULA_NOTE``); it is never a DAC measurement.
    """
    raw = ((ESTIMATE_CAPTURE_MS + int(p80_ms) + int(sentence_hold_ms)
            + ESTIMATE_SAFETY_MARGIN_MS + ESTIMATE_ROUNDING_BIAS_MS)
           // BUFFER_STEP_MS) * BUFFER_STEP_MS
    return clamp_buffer_ms(raw)


def recommendation_above_ceiling(p80_ms, sentence_hold_ms):
    """The frozen ceiling notice, verbatim (line 6048).

    True exactly when the RAW rounded estimate exceeds the frozen ceiling,
    so the frozen note about fewer target languages or a faster model is
    shown with the clamped recommendation.
    """
    raw = ((ESTIMATE_CAPTURE_MS + int(p80_ms) + int(sentence_hold_ms)
            + ESTIMATE_SAFETY_MARGIN_MS + ESTIMATE_ROUNDING_BIAS_MS)
           // BUFFER_STEP_MS) * BUFFER_STEP_MS
    return raw > BUFFER_MAX_MS


def auto_adjusts_now(enabled, sample_count, now_ms, last_adjustment_ms):
    """The frozen advisory gate, verbatim (lines 6033–6034).

    An estimate is only produced when the owner enabled auto size, at
    least four samples were observed and the last adjustment is older
    than the frozen 30 s cooldown. Even then it stays advisory
    (``ADVISORY_COMMENT``): no slider, preference, player or worker is
    changed by this decision.
    """
    return (bool(enabled) and sample_count >= LAG_SAMPLE_MINIMUM
            and now_ms-last_adjustment_ms > AUTO_ADJUST_COOLDOWN_MS)


def advisory_difference_noticed(recommended_ms, selected_ms):
    """The frozen advisory delta, verbatim (line 6050).

    A suggestion is only surfaced when it differs from the selected value
    by at least the frozen 1500 ms, so a small estimate change never
    nags the owner about an already-suitable buffer.
    """
    return abs(int(recommended_ms)-int(selected_ms)) >= ADVISORY_DELTA_MS


# ---------------------------------------------------------------------------
# Frozen validation guards (radio_ai.py and performance_lab.py)
# ---------------------------------------------------------------------------

def validate_host_audio_cache(host_audio_cache_ms):
    """The frozen ASR-worker host-cache guard, verbatim (radio_ai.py 105–107).

    The host may only report an INTEGER cache inside 0–60000 ms: a bool, a
    float, a string or an out-of-bound number is refused with the frozen
    message before any capture, model or output decision happens. The
    accepted value is handed back unchanged; the live worker ports it to
    its own welle.io client.
    """
    if (type(host_audio_cache_ms) is not int or
            not 0 <= host_audio_cache_ms <= BUFFER_MAX_MS):
        raise ValueError(HOST_CACHE_REFUSAL)
    return host_audio_cache_ms


def validate_benchmark_buffer(current_buffer_ms):
    """The frozen benchmark buffer bound, verbatim (performance_lab.py 242–243).

    The offline benchmark only runs with a buffer argument inside
    0–60000 ms; anything else raises the frozen ``Invalid buffer``
    refusal before any local file is opened.
    """
    if not 0 <= current_buffer_ms <= BUFFER_MAX_MS:
        raise ValueError(BENCHMARK_BUFFER_REFUSAL)
    return current_buffer_ms


def end_to_end_latency_s(asr_s, translation_s):
    """The frozen end-to-end latency term, verbatim (performance_lab.py 53).

    The measured ASR time plus the measured translation time plus the
    frozen 0.8 s overhead is the compute latency the suggestion is sized
    from; a missing measurement means no latency and is carried as
    ``None`` by the caller.
    """
    return asr_s+translation_s+ASR_OVERHEAD_S


def suggested_buffer_ms(latency_s, current_buffer_ms):
    """The frozen never-decrease rule, verbatim (performance_lab.py 49–53).

    The suggested buffer is the measured latency rounded UP to the next
    half second in milliseconds, but NEVER below the existing buffer: an
    existing larger buffer survives every recommendation, and only an
    explicit owner action may lower it (``PERFORMANCE_NOTE``). Without a
    latency the existing buffer is the suggestion.
    """
    if latency_s is None:
        return int(current_buffer_ms)
    return int(max(int(current_buffer_ms),
                   math.ceil(latency_s*2)/2*1000))