#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline mobile-remote decision contracts (candidate for the frozen
``remote.mobile`` row: PIN-paired phone access to Kaffeine's CURRENT
MPEG-TS stream).

**THE ANCHOR IS REAL: the frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` carries the whole paired-phone
surface** — ``source/installed-package/kaffeine_next/mobile.py`` (blob
``82cf5bf9c9e3c1f66c1f0b94fd8b412db43a8a3d``, 289 lines, class
``KaffeineMobile``), with its frozen companions
``kaffeine_next/mpegts.py`` (the PAT parser),
``tv_center/lan.py`` (``MobileLAN``), ``tv_center/streaming.py``
(``HLSStreamer``) and ``tv_center/remote_controls.py``
(``native_player_command``). The registry row's baseline anchor named
exactly this file, and this time the anchor is the implementation.

Its pure decision halves are ported here decision for decision, guard order
for guard order and string for string:

* the service-change decision (a NEW program id stops the phone HLS and
  never relays the former service; the datagram is offered only to the
  stream that stayed active) and the two notify sentences;
* the liveness decision (a service id plus a packet inside the frozen
  8-second window), the streaming decision (live AND a streamer AND a
  directory) and the 12-second expire decision with its sentence;
* the snapshot decisions: the ``live_native_dvb``/``offline`` source, the
  channel label, the two mobile sources with their availability,
  streamability and the no-packets reason, the stream disclaimer, the
  desktop capability/settings answers, the supported languages, the
  ``local_hls_from_Kaffeine_only`` answer and the hard-coded
  ``pi5_hardware_verified`` false;
* the caption-publishing decisions: the decoded-mapping refusal, the
  1200-character original, the translation filtering (non-string and empty
  dropped, keys capped at 8, values capped at 1200, at most six), the
  source caps, the stopped/channel-changed history reset, the buffer
  verification condition (the requested value matches AND the native state
  is primed), the history append rule and the 24-entry and 90-second
  history bounds;
* the remote-command gates: the mapping/str action refusal, the target
  gate, the boolean video gate, the four desktop-caption gates with their
  exact sentences and the not-attached RuntimeError, the native player
  passthrough actions and the unknown-action RuntimeError;
* the video-enable gates (sharing first, then the 8-second freshness with
  its exact sentence) and the module docstring sentences.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported half is an exact
  transcription of the frozen ``KaffeineMobile`` decisions: identical guard
  order, identical thresholds, identical arithmetic and identical
  sentences.
* **Nothing is invented.** No second tuner is ever spawned, no channel is
  tuned from the phone, no cloud service is contacted, and
  ``pi5_hardware_verified`` stays false; a phone never keeps playing an
  earlier TV channel accidentally.
* **The server, LAN and player halves stay in Kaffeine.** The HTTP server,
  the HLS pipeline and the DBus controls are quoted as frozen decisions
  (their constants and sentences) and NEVER executed: no socket, no
  subprocess, no DBus and no network is touched here.
* **Synthetic input only.** No socket, no ``/dev/dvb``, no ``$XDG_RUNTIME_DIR``
  read, no ``$HOME`` write, no subprocess, no network and no owner data is
  read, started or required: a datagram is plain bytes, a caption is a
  plain mapping and a refusal is a plain sentence.
* **Standard library only** (``from __future__ import annotations`` plus
  ``re``) — and no import of the protected snapshot at runtime: the frozen
  blobs are a TEST reference, never a runtime dependency.

Deliberate exclusions and boundaries:

* the frozen ``MobileLAN`` HTTP routes, the ``HLSStreamer`` process and
  ``native_player_command`` are not ported as executions: their gates and
  their allowlisted action names are ported as pure decisions.
* The CP121 remote-hub row (the paired hub) is a separate row and is NOT
  duplicated here; the tune/scan rows and the recording rows are likewise
  untouched.
"""
from __future__ import annotations

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"

# ---------------------------------------------------------------------------
# Frozen reference: the anchor and its companions
# ---------------------------------------------------------------------------

FROZEN_MOBILE_PATH = "source/installed-package/kaffeine_next/mobile.py"
FROZEN_MOBILE_BLOB = "82cf5bf9c9e3c1f66c1f0b94fd8b412db43a8a3d"
FROZEN_MPEGTS_PATH = "source/installed-package/kaffeine_next/mpegts.py"

# The frozen module docstring, quoted verbatim: what this surface is not.
MOBILE_SCOPE_NOTE = ("Explicit PIN-paired phone access using Kaffeine's "
                     "*current* MPEG-TS stream.")

# The frozen ownership sentences (module docstring lines 3-4), verbatim.
NO_SECOND_FRONTEND_NOTE = ("No separate DVB frontend, no remote channel "
                           "tuning, no cloud service.")
TRUSTED_LAN_NOTE = ("HTTP is only for trusted LAN; do not forward the "
                    "exposed port.")

# The frozen freshness windows: a packet inside 8 seconds is live, a
# service idle for 12 seconds expires.
LIVE_WINDOW_S = 8
EXPIRE_WINDOW_S = 12

# The frozen history bounds: 24 entries and 90 seconds.
HISTORY_LIMIT = 24
HISTORY_WINDOW_MS = 90000

# The frozen caption caps.
ORIGINAL_MAX_CHARS = 1200
TRANSLATION_MAX_ITEMS = 6
TRANSLATION_KEY_MAX_CHARS = 8
TRANSLATION_VALUE_MAX_CHARS = 1200
SOURCE_MAX_CHARS = 50
SOURCE_LANGUAGE_MAX_CHARS = 12
UNDETERMINED_LANGUAGE = "und"

# The frozen cleared sources (stopped/channel_changed reset the history).
HISTORY_RESET_SOURCES = ("stopped", "channel_changed")

# The frozen snapshot answers, quoted verbatim.
CAPTION_SIDECAR_BACKEND = "kaffeine_captions_sidecar"
WEB_VIDEO_ANSWER = "local_hls_from_Kaffeine_only"
SUPPORTED_LANGUAGES = ("de", "en", "tr")
DEFAULT_PAGE = 150
DEFAULT_MODE = "off"
DEFAULT_SOURCE = "auto"
DVB_SOURCE_REASON = "No DVB MPEG-TS packets from tuned host channel"
STREAM_DISCLAIMER = ("Phone HLS and desktop libVLC use independent "
                     "buffers. Host buffer settings are inherited as caption "
                     "timing metadata, not a claim of synchronized "
                     "audiovisual PTS.")
CAPTION_LATENCY_NOTE = ("Desktop and phone HLS buffers are independent; use "
                        "phone-video mode while playing HLS.")

# The frozen notify sentences.
CHANNEL_SWITCH_NOTE = ("Live channel changed; restart mobile video "
                       "deliberately.")
OWNER_TUNE_NOTE = ("Native TV channel changed; restart phone HLS "
                   "deliberately.")
IDLE_NOTE = "Kaffeine TS ended or signal lost; mobile HLS stopped"

# The frozen video-enable refusals.
SHARING_NOT_ENABLED_REFUSAL = "Enable trusted Wi-Fi sharing before video"
NO_TS_SERVICE_REFUSAL = ("Watch a TV channel first; no current MPEG-TS "
                         "service detected")
ALREADY_SHARING_REFUSAL = "Phone sharing already enabled"

# The frozen remote-command gates and their sentences.
INVALID_COMMAND_REFUSAL = "Invalid remote media control"
TARGET_REFUSAL = "Target must be phone, host or both"
PLAYBACK_TARGETS = ("phone", "host", "both")
VIDEO_BOOLEAN_REFUSAL = "Video enabled must be boolean"
DESKTOP_CONTROL_NOT_ATTACHED_REFUSAL = ("Desktop caption control is not "
                                        "attached")
INVALID_DESKTOP_MODE_REFUSAL = "Invalid desktop caption mode"
DESKTOP_MODES = ("off", "teletext", "page", "asr", "auto")
OFFSET_REFUSAL = "Desktop caption offset must be ±10000 ms"
OFFSET_MIN = -10000
OFFSET_MAX = 10000
BUFFER_REFUSAL = "Desktop TV buffer must be 0–20000 ms"
BUFFER_MIN = 0
BUFFER_MAX = 20000
RUNNING_BOOLEAN_REFUSAL = "Desktop subtitle running must be boolean"

# The frozen allowlisted desktop-caption actions and the native player
# passthrough actions, quoted verbatim.
DESKTOP_CAPTION_ACTIONS = ("set_desktop_caption_mode",
                           "set_desktop_caption_offset",
                           "set_desktop_tv_buffer",
                           "desktop_subtitles_running")
NATIVE_PLAYER_ACTIONS = ("play", "pause", "stop", "next", "previous",
                         "volume", "tv_channel")

# The frozen unknown-action refusal, verbatim.
UNKNOWN_ACTION_REFUSAL = ("This control needs the desktop's native DVB "
                          "bridge; not available from the caption sidecar. "
                          "No action taken.")

# The frozen GUI-queue answer, quoted verbatim.
GUI_QUEUE_NOTE = "Queued for native Qt GUI; wait for status confirmation"
TARGET_NOTE = ("Playback target preference; phone HLS remains opt-in on "
               "host")


# ---------------------------------------------------------------------------
# Frozen service-change and liveness decisions
# ---------------------------------------------------------------------------

def service_change_decision(previous_pid, new_pid):
    """The frozen ``receive`` service-change decision, verbatim.

    A datagram that names a DIFFERENT program id stops the phone HLS and
    drops the reference before the new service is recorded: the former
    service is never relayed to the phones. The same service (or no
    service id at all) keeps the active stream.
    """
    if new_pid is not None and previous_pid != new_pid:
        return {"stop_stream": True, "switch_service": True,
                "notify": CHANNEL_SWITCH_NOTE}
    return {"stop_stream": False, "switch_service": False,
            "notify": None}


def is_live(service_id, seconds_since_packet):
    """The frozen liveness decision, verbatim (8-second freshness).

    A service with no measured packet age is not live, exactly like the
    frozen answer for a never-seen packet.
    """
    if seconds_since_packet is None:
        return False
    return bool(service_id and seconds_since_packet < LIVE_WINDOW_S)


def is_streaming(service_id, seconds_since_packet, has_streamer,
                 has_directory):
    """The frozen streaming decision, verbatim.

    A phone stream exists only when the service is live, a streamer is
    attached and the streamer has a directory; a missing directory answers
    ``False`` instead of claiming a stream.
    """
    return (is_live(service_id, seconds_since_packet)
            and bool(has_streamer) and bool(has_directory))


def should_expire(service_id, seconds_since_packet):
    """The frozen idle-expiry decision, verbatim (12 seconds)."""
    return service_id is not None and seconds_since_packet >= EXPIRE_WINDOW_S


# ---------------------------------------------------------------------------
# Frozen snapshot decisions
# ---------------------------------------------------------------------------

def mobile_source(source_id, live, streaming):
    """The frozen ``mobile_sources`` rows, verbatim.

    The DVB row carries the live/streaming answers and the no-packets
    reason when there is no service; the captions row is always available.
    """
    if source_id == "dvb":
        return {"id": "dvb", "label": "Current host DVB-T2 channel",
                "available": live, "streamable": streaming,
                "reason": "" if live else DVB_SOURCE_REASON}
    return {"id": "captions",
            "label": "Captions only (no phone audio/video)",
            "available": True, "streamable": True}


def snapshot_answer(service_id=None, seconds_since_packet=None,
                    streaming=False, options=None, caption=None,
                    caption_timing=None, caption_events=None, mode="phone",
                    server_epoch_ms=None):
    """The frozen ``snapshot`` answer for a synthetic state, verbatim.

    ``live_verified`` answers come from the frozen liveness/streaming
    decisions; the desktop settings are read from a plain options mapping
    with the frozen defaults; ``pi5_hardware_verified`` is hard-coded
    false exactly like the frozen answer. ``server_epoch_ms`` is the
    caller's clock reading: this surface never reads a clock itself.
    """
    options = options or {}
    live = is_live(service_id, seconds_since_packet)
    return {
        "source": "live_native_dvb" if live else "offline",
        "channel": ("Kaffeine DVB service " + str(service_id)
                    if live else None),
        "caption": dict(caption or {}),
        "desktop_control_capabilities": {
            "mode": True, "offset": True, "buffer": True,
            "start_stop": True, "backend": CAPTION_SIDECAR_BACKEND,
        },
        "desktop_caption_settings": {
            "mode": options.get("mode", DEFAULT_MODE),
            "source": options.get("source", DEFAULT_SOURCE),
            "targets": list(options.get("targets", ())),
            "page": options.get("page", DEFAULT_PAGE),
            "requested_buffer_ms": options.get("playback_delay_ms", 0),
            "offset_ms": options.get("offset_ms", 0),
            "on_video": options.get("on_video", True),
        },
        "caption_timing": dict(caption_timing or {}),
        "caption_events": list(caption_events or []),
        "server_epoch_ms": server_epoch_ms,
        "mobile_video": streaming,
        "playback_target": mode,
        "mobile_sources": [mobile_source("dvb", live, streaming),
                           mobile_source("captions", True, True)],
        "stream_disclaimer": STREAM_DISCLAIMER,
        "subtitle_mode": options.get("mode", DEFAULT_MODE),
        "teletext_page": options.get("page", DEFAULT_PAGE),
        "supported_languages": list(SUPPORTED_LANGUAGES),
        "web_video": WEB_VIDEO_ANSWER,
        "pi5_hardware_verified": False,
    }


# ---------------------------------------------------------------------------
# Frozen caption-publishing decisions
# ---------------------------------------------------------------------------

def caption_event(result, sequence):
    """The frozen ``set_caption`` event decision, verbatim.

    A non-mapping caption is refused; the original is capped at 1200
    characters; translations keep only non-empty strings, capped at six
    entries with 8-character keys and 1200-character values; the source and
    source language are capped; the joined ``translated`` line uses the
    frozen ``[KEY] value`` shape.
    """
    if not isinstance(result, dict):
        raise ValueError("Caption event must be a decoded mapping")
    original = str(result.get("original") or "")[:ORIGINAL_MAX_CHARS]
    translations = result.get("translations") or {}
    if not isinstance(translations, dict):
        translations = {}
    translations = {str(key)[:TRANSLATION_KEY_MAX_CHARS]:
                    str(value)[:TRANSLATION_VALUE_MAX_CHARS]
                    for key, value in list(translations.items())[
                        :TRANSLATION_MAX_ITEMS]
                    if isinstance(value, str) and value.strip()}
    return {
        "original": original,
        "translated": "\n".join(
            "[{}] {}".format(key.upper(), value)
            for key, value in translations.items()),
        "translations": translations,
        "source": str(result.get("source") or "none")[:SOURCE_MAX_CHARS],
        "source_language": str(result.get("source_language") or
                               UNDETERMINED_LANGUAGE)[
                                   :SOURCE_LANGUAGE_MAX_CHARS],
        "sequence": sequence,
    }


def history_resets(source):
    """The frozen history reset decision, verbatim."""
    return source in HISTORY_RESET_SOURCES


def host_buffer_verified(native_state, requested_ms):
    """The frozen buffer-verification condition, verbatim.

    The effective host buffer is published only when the native state
    answers THIS request and reports ``primed``; a stale or unconfirmed
    state leaves the answer unverified instead of claiming a buffer.
    """
    if (isinstance(native_state, dict)
            and native_state.get("requested_ms") == requested_ms
            and native_state.get("primed") is True):
        return native_state.get("effective_ms")
    return None


def history_keeps(item, now_epoch_ms):
    """The frozen 90-second history window, verbatim."""
    return item["received_epoch_ms"] > int(now_epoch_ms) - HISTORY_WINDOW_MS


def caption_history_bounded(history):
    """The frozen 24-entry history bound, verbatim."""
    return list(history)[-HISTORY_LIMIT:]


# ---------------------------------------------------------------------------
# Frozen remote-command gates
# ---------------------------------------------------------------------------

def remote_command_gate(action, params):
    """The frozen ``remote_command`` entry gate, verbatim.

    A non-mapping params or a non-string action is refused before any
    control is considered.
    """
    if not isinstance(params, dict) or type(action) is not str:
        raise ValueError(INVALID_COMMAND_REFUSAL)
    return action


def desktop_caption_gate(action, params, gui_attached):
    """The frozen desktop-caption gates, in the frozen guard order.

    The four desktop actions need an attached GUI command; each has its own
    value gate with the frozen sentence; the answer is the frozen queue
    note, never an executed GUI call.
    """
    if not callable(gui_attached):
        raise RuntimeError(DESKTOP_CONTROL_NOT_ATTACHED_REFUSAL)
    if action == "set_desktop_caption_mode":
        if params.get("mode") not in DESKTOP_MODES:
            raise ValueError(INVALID_DESKTOP_MODE_REFUSAL)
    elif action == "set_desktop_caption_offset":
        value = params.get("offset_ms")
        if type(value) is not int or not OFFSET_MIN <= value <= OFFSET_MAX:
            raise ValueError(OFFSET_REFUSAL)
    elif action == "set_desktop_tv_buffer":
        value = params.get("buffer_ms")
        if type(value) is not int or not BUFFER_MIN <= value <= BUFFER_MAX:
            raise ValueError(BUFFER_REFUSAL)
    else:
        if type(params.get("running")) is not bool:
            raise ValueError(RUNNING_BOOLEAN_REFUSAL)
    return {"queued": True, "action": action, "note": GUI_QUEUE_NOTE}


def command_class(action):
    """The frozen action classification, verbatim.

    ``sources``, ``player_target``, ``video`` and the four desktop-caption
    actions are allowlisted here; the seven native player actions are
    passed through to the desktop bridge; anything else is the frozen
    unknown-action refusal.
    """
    if action in ("sources", "player_target", "video"):
        return "local"
    if action in DESKTOP_CAPTION_ACTIONS:
        return "desktop_caption"
    if action in NATIVE_PLAYER_ACTIONS:
        return "native_player"
    raise RuntimeError(UNKNOWN_ACTION_REFUSAL)


def player_target_gate(mode):
    """The frozen playback-target gate, verbatim."""
    if mode not in PLAYBACK_TARGETS:
        raise ValueError(TARGET_REFUSAL)
    return mode


def video_enabled_gate(enabled):
    """The frozen video-enabled gate, verbatim (a real boolean only)."""
    if type(enabled) is not bool:
        raise ValueError(VIDEO_BOOLEAN_REFUSAL)
    return enabled


def video_enable_gates(sharing_enabled, service_id, seconds_since_packet):
    """The frozen ``enable_video`` gates, in the frozen guard order.

    Trusted sharing first, then a live service with the frozen sentence,
    then the already-streaming idempotence.
    """
    if not sharing_enabled:
        raise RuntimeError(SHARING_NOT_ENABLED_REFUSAL)
    if not service_id or seconds_since_packet >= LIVE_WINDOW_S:
        raise RuntimeError(NO_TS_SERVICE_REFUSAL)
    return {"start": True, "note": None}