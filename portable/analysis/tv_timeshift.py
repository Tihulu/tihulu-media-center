#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline DVB timeshift decision contracts (candidate for the frozen
``tv.timeshift`` row: DVR/timeshift, whose accepted evidence is **real
recording**).

**THE FINDING: the frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` contains NO timeshift
controller, NO playback recorder and NO recording scheduler.** Kaffeine
owns the timeshift/recording UI in native C++ (the timeshift file writer,
``src/dvb/dvbepg.cpp`` and the upstream recorder sources are not blobs in
this tree, exactly as CP118 recorded for the EPG source), and the frozen
README prose says so verbatim (``Kaffeine timeshift is already a separate
playback mode and is not double-buffered``). The one recorder that IS a
blob here — ``captions_overlay.py``'s live SRT caption recorder — belongs
to the recording rows, NOT to this row, and is deliberately not ported.
What the frozen tree DOES carry are the guard decisions around the native
timeshift ownership, and they are ported here decision for decision, guard
order for guard order and string for string:

* ``source/installed-package/kaffeine_next/patch_upstream.py`` (frozen ref
  ``7821769…``, blob ``e5de236e7c8fde637ea8d3264c6abd52a3d1d351``, lines
  1084-1099) — the frozen timeshift guard: ``Kaffeine's timeshift file
  already implements its own media timeline; never concatenate a second
  delayed FIFO while timeshift is enabled``. The frozen ``change`` clears
  the TIHULU delayed FIFO (buffer, byte count, released age, released
  timestamp) and disables the notifier before the buffer is written to
  the timeshift file; the old branch is quoted verbatim and the reset
  values are transcribed as ``timeshift_write_fifo_reset``.
* ``source/installed-package/kaffeine_next/caption_timing.py`` (frozen ref
  ``7821769…``, blob ``d6c77a7cec408abeea9142dae25b4c43a1cb676d``, lines
  52-84 and 297-318) — the frozen ``CaptionConfig`` shape and the frozen
  ``effective_cue_config`` decision: use the delay Kaffeine ACTUALLY
  applies after a 64-MiB buffer shrink caused by a high-bitrate service,
  timeshift or a recovery cooldown, never the requested-but-capped value.
  A status from an older user request is rejected, a non-``int`` delay is
  rejected, an out-of-range delay is rejected, and only an acknowledged,
  fresh release measurement replaces the target duration.
* ``source/installed-package/kaffeine_next/captions_overlay.py`` (frozen
  ref ``7821769…``) — the frozen capped-delay presentation decision
  (the tooltip when the applied delay is smaller than the requested one
  and the pinned ``Memory/timeshift limit; rechecking.`` status), quoted
  verbatim with its branch order.
* the verbatim capability sentences from
  ``source/installed-package/kaffeine_next/README.md`` (frozen ref
  ``7821769…``, blob ``33f9224d48e3a01d2f9acec864f02eda4eee6031``, lines
  236-246 and 330-334) and the frozen ``caption_timing.py`` docstring.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** The delayed-FIFO reset and the
  applied-delay decision are exact transcriptions of the frozen halves:
  identical guard order, identical refusals, identical arithmetic and
  identical strings.
* **Nothing is invented.** There is no recording start/stop decision, no
  file-rotation policy, no disk-space check, no schedule entry and no
  timeshift pause/resume toggle in this module, because the frozen tree
  carries none for this row: this surface decides the guards around the
  native timeshift file and the caption delay the player actually applied,
  and never a recording.
* **Synthetic input only.** No tuner, no ``/dev/dvb``, no DVB device
  manager, no timeshift file, no socket, no subprocess, no HOME, no
  network and no owner data is read, started or required: a native status
  is a plain mapping, a config is a plain dataclass and a reset is a plain
  mapping.
* **The recorder and the playback half stay in Kaffeine.** The frozen
  README records verbatim that Kaffeine owns DVR/timeshift; this module
  only decides the boundaries around that ownership.
* **Standard library only** (``from __future__ import annotations`` plus
  ``dataclasses``) — and no import of the protected snapshot at runtime:
  the frozen blobs are a TEST reference, never a runtime dependency.

Deliberate exclusions and boundaries:

* the timeshift file writer, the upstream recorder sources and the EPG
  recorder are not transcribed: none of them is a blob in the frozen tree
  (verified in the test suite for the EPG source).
* The CP110 radio buffer row, the CP115/CP116 tune/scan rows, the CP117
  teletext row and the CP118 EPG row are NOT duplicated here; the registry
  and the guard (``portable/preservation/``) are untouched.
* The registry row stays as the coordinator and the guard own it: this
  module is a candidate surface, not a registry update, and ``tv.timeshift``
  is only promoted after real recording evidence on real hardware.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"

# ---------------------------------------------------------------------------
# Frozen reference: the paths searched in 7821769eb7aed576dd426ec18ffce3696d93a00d
# ---------------------------------------------------------------------------

# The frozen upstream C++ EPG source, referenced by the patch but ABSENT
# from the frozen tree (patch_upstream.py's PATHS tuple, line 20): the
# timeshift/recording C++ sources the README names are not blobs here
# either. Verified by a test, not asserted blindly.
ABSENT_EPG_SOURCE = "src/dvb/dvbepg.cpp"

# The frozen buffer ceiling the applied-delay decision respects
# (README.md lines 236-238, quoted): the native FIFO keeps 64 MiB of
# transport-stream data with a ~48 MiB target and 16 MiB of headroom.
NATIVE_BUFFER_LIMIT_BYTES = 64 * 1024 * 1024
NATIVE_BUFFER_TARGET_BYTES = 48 * 1024 * 1024
NATIVE_BUFFER_HEADROOM_BYTES = 16 * 1024 * 1024


# ---------------------------------------------------------------------------
# Frozen caption config and applied-delay decision
# (kaffeine_next/caption_timing.py, blob d6c77a7c…)
# ---------------------------------------------------------------------------

# The frozen caption-source modes, verbatim (line 24).
MODE = ("auto", "teletext", "asr", "page", "off")

# The frozen quick-select language presets, verbatim (line 25).
LANGS = ("de", "en", "tr", "fr")


@dataclass
class CaptionConfig:
    """The frozen ``CaptionConfig`` shape, transcribed field for field.

    Only the fields the frozen ``effective_cue_config`` decision reads are
    load-bearing here (``playback_delay_ms``); the rest of the shape is
    transcribed so a real caption configuration keeps its frozen identity
    and no field is silently invented or dropped.
    """
    mode: str = "auto"
    source: str = "de"
    target: str = "tr"
    target_languages: tuple = ("tr",)
    page: int = 150
    teletext_pid: "int | None" = None
    teletext_language: "str | None" = None
    audio_pid: "int | None" = None
    audio_language: "str | None" = None
    spoken_auto: bool = False
    speaker_enabled: bool = False
    show_speaker_numbers: bool = True
    show_voice_types: bool = False
    break_speaker_lines: bool = False
    show_sound_events: bool = False
    separate_overlapping_voices: bool = False
    readable_pacing: bool = True
    live_priority: bool = True
    music_transcription: bool = False
    speech_priority: bool = False
    speaker_provider: str = "resemblyzer"
    speaker_aliases: tuple = ()
    offset_ms: int = 0
    playback_delay_ms: int = 0
    automatic_sync: bool = False
    on_video: bool = True
    render_mode: str = "native"
    show_original: bool = True
    show_translation: bool = True
    position: str = "bottom"
    font_px: int = 25
    opacity: int = 70
    text_opacity: int = 100
    text_color: str = "#FFFFFF"
    background_color: str = "#000000"
    revision: int = 0


def effective_cue_config(config, native_status):
    """The frozen ``effective_cue_config`` decision, guard order verbatim.

    Kaffeine's 64-MiB DVB buffer can temporarily shrink for high-bitrate
    services, timeshift, or recovery. The answer is the delay Kaffeine
    ACTUALLY applies, never a requested-but-capped value:

    1. a non-mapping status, a non-``int`` ``requested_ms`` or a request
       that does not match the applied configuration returns the config
       unchanged — a status from an older user request is never trusted,
       because the C++ player may not have processed ``Apply`` yet;
    2. a non-``int`` ``effective_ms`` or one outside ``0 …
       playback_delay_ms`` returns the config unchanged;
    3. only an acknowledged (``primed``), fresh (``release_fresh``) release
       measurement inside the same window replaces the target duration,
       because the native FIFO's measured TS age is more informative than
       the target — but the player may add further decode latency, so this
       is best effort and libVLC's own output latency is not measured.

    ``native_status`` is a plain mapping shaped like Kaffeine's per-second
    effective-delay status; nothing is read from the player here.
    """
    if (not isinstance(native_status, dict) or
            type(native_status.get("requested_ms")) is not int or
            native_status["requested_ms"] != config.playback_delay_ms):
        return config
    actual = native_status.get("effective_ms")
    if type(actual) is not int or not 0 <= actual <= config.playback_delay_ms:
        return config
    observed = native_status.get("released_age_ms")
    if (native_status.get("primed") and
            type(observed) is int and 0 <= observed <= config.playback_delay_ms
            and native_status.get("release_fresh")):
        actual = observed
    return replace(config, playback_delay_ms=actual)


# ---------------------------------------------------------------------------
# Frozen timeshift FIFO reset (patch_upstream.py lines 1084-1099,
# blob e5de236e…)
# ---------------------------------------------------------------------------

# The frozen guard comment, verbatim, with the Python comment markers.
TIMESHIFT_FIFO_GUARD_NOTE = ("# Kaffeine's timeshift file already implements "
                             "its own media timeline; # never concatenate a "
                             "second delayed FIFO while timeshift is enabled.")

# The frozen ``else`` branch the patch searches for, quoted VERBATIM as the
# frozen patch_upstream.py SOURCE TEXT: the C++ block is written inside a
# triple-quoted string whose TABS are ``\\t`` escapes while its line breaks
# are real newlines, so the constants carry that exact mixed text (a test
# asserts their verbatim presence in the sha1-verified blob).
TIMESHIFT_BRANCH_BEFORE = ("\\t} else {\n"
                            "\\t\\tnotifier->setEnabled(false);\n"
                            "\\t\\ttimeShiftFile.write(buffer); // FIXME "
                            "avoid buffer reallocation")

# The frozen replacement, quoted VERBATIM as the same frozen source text.
TIMESHIFT_BRANCH_AFTER = ("\\t} else {\n"
                           "\\t\\ttihuluDelayed.clear();\n"
                           "\\t\\ttihuluDelayedBytes = 0;\n"
                           "\\t\\ttihuluReleasedAgeMs = -1;\n"
                           "\\t\\ttihuluReleasedAtMs = 0;\n"
                           "\\t\\tnotifier->setEnabled(false);\n"
                           "\\t\\ttimeShiftFile.write(buffer); // FIXME "
                           "avoid buffer reallocation")

# The frozen reset values the replacement installs, transcribed as a plain
# mapping: a cleared FIFO, a zero byte count, a negative unknown released
# age, a zero released timestamp and a disabled notifier.
FIFO_RESET = {
    "buffered": (),
    "bytes": 0,
    "released_age_ms": -1,
    "released_at_ms": 0,
    "notifier_enabled": False,
}


def timeshift_write_fifo_reset():
    """The frozen reset applied when the buffer goes to the timeshift file.

    The frozen patch clears the TIHULU delayed FIFO and its measurements
    before the chunk is appended to Kaffeine's own timeshift file: the
    native file already implements the media timeline, so a second delayed
    FIFO would double-delay the stream. The answer is a plain mapping — no
    FIFO, timeshift file or notifier is touched here.
    """
    return dict(FIFO_RESET)


# ---------------------------------------------------------------------------
# Frozen capped-delay presentation (kaffeine_next/captions_overlay.py)
# ---------------------------------------------------------------------------

# The frozen tooltip sentence template (captions_overlay.py), quoted
# verbatim: when the APPLIED delay is smaller than the requested one, the
# panel says the receiver memory / timeshift capped it — it never presents
# the requested time as what the viewer is watching.
CAPPED_TOOLTIP_TEMPLATE = ("Requested {requested_seconds:.1f} s; receiver "
                           "memory / timeshift capped the effective delay "
                           "at {effective_seconds:.1f} s.")

# The frozen pinned-status suffix for a capped delay, quoted verbatim
# (the ``· `` separator and the sentence are the frozen text).
MEMORY_TIMESHIFT_LIMIT_NOTE = " · Memory/timeshift limit; rechecking."

# The frozen pinned-status suffix for a healthy primed buffer, quoted
# verbatim, so the capped branch cannot silently claim it.
PRIMED_RECHECKED_NOTE = " · Primed and periodically rechecked."

# The frozen pinned-status prefix while the FIFO fills, quoted verbatim.
FILLING_STATUS_TEMPLATE = ("Filling TV playback buffer: {queue_age:.1f}s of "
                           "{actual:.1f}s TS queued · subtitles held safely.")


def capped_tooltip(requested_ms, effective_ms):
    """The frozen capped-delay tooltip decision, verbatim.

    Only a smaller APPLIED delay earns the sentence: a full delay answers
    ``None`` instead of inventing a cap.
    """
    if effective_ms >= requested_ms:
        return None
    return CAPPED_TOOLTIP_TEMPLATE.format(
        requested_seconds=requested_ms / 1000,
        effective_seconds=effective_ms / 1000)


def capped_status_suffix(effective_ms, requested_ms, capped):
    """The frozen pinned-status branch order, verbatim.

    ``capped`` is the native status flag; the capped sentence wins over the
    healthy one, and a delay that was not applied yet answers the unconfirmed
    sentence instead.
    """
    if effective_ms >= requested_ms:
        return None
    if capped:
        return MEMORY_TIMESHIFT_LIMIT_NOTE
    return None


# ---------------------------------------------------------------------------
# Verbatim frozen capability sentences
# (kaffeine_next/README.md blob 33f9224d…, caption_timing.py docstring)
# ---------------------------------------------------------------------------

# The frozen "Requested vs actually applied" sentence (README.md lines
# 236-238), quoted verbatim with the Markdown emphasis kept.
REQUESTED_VS_APPLIED_NOTE = ("the native playback FIFO keeps a 64 MiB maximum "
                             "and computes a safer bitrate-limited delay "
                             "with ~48 MiB of target capacity and 16 MiB of "
                             "headroom.")

# The frozen warning sentence (README.md lines 241-244), quoted verbatim.
CAP_WARNING_NOTE = ("When a high-bitrate channel, timeshift or a recovery "
                    "cooldown reduces the effective delay, the panel warns "
                    "rather than falsely presenting the requested time as "
                    "what the viewer is actually watching.")

# The frozen "TV playback buffer" capability bullet (README.md lines
# 330-334), quoted verbatim.
TV_BUFFER_NOTE = ("**TV playback buffer:** 0–20 seconds. The native "
                  "Kaffeine MPEG-TS FIFO keeps **audio and video "
                  "together** and optionally delays both behind the "
                  "immediate RF/Whisper capture. This enables more "
                  "realistic alignment without shifting audio relative to "
                  "the picture. The delay queue is bounded to 64 MiB. "
                  "Kaffeine timeshift is already a separate playback mode "
                  "and is not double-buffered.")

# The frozen ownership sentence (README.md lines 79-80), quoted verbatim.
KAFFEINE_OWNS_TIMESHIFT_NOTE = ("upstream Kaffeine owns USB DVB device, "
                                "discovery/scanning, EPG, favorites, "
                                "DVR/timeshift, built-in Teletext and "
                                "existing libVLC player.")

# The frozen docstring sentence (caption_timing.py lines 302-303), quoted
# verbatim: the buffer can shrink for timeshift among other causes.
BUFFER_SHRINK_NOTE = ("Kaffeine's 64-MiB DVB buffer can temporarily shrink "
                      "for high-bitrate services, timeshift, or recovery.")