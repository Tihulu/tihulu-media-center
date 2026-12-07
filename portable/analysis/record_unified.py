#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline unified-recording decision contracts (candidate for the frozen
``record.unified`` row: the shared player recorder — FFmpeg external
process, native Kaffeine TV instant recording, optional offline Whisper
sidecars).

**THE ANCHOR IS REAL: the frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` carries the whole recorder** —
``source/installed-package/kaffeine_next/native_unified_recorder.h`` (blob
``36b84f9486d48e73745eccd075ba9da8a06a0010``, 483 lines, class
``TihuluUnifiedRecorder``, patched into the upstream tree by
``patch_upstream.py``). The registry row's baseline anchor named exactly
this file, and this time the anchor is the implementation.

Its pure decision halves are ported here decision for decision, guard order
for guard order and string for string:

* the supported-input decision (a valid URL that is an existing local file
  or an http/https URL with a host) and the live-DVB decision (a live view
  with a device);
* the start guard order: the busy refusal (an active capture/AI/mux), the
  nothing-recordable refusal (a non-live source that is neither supported
  nor playing), the directory refusal (an empty folder or a failed mkpath),
  the live-DVB active-recording refusal, the FFmpeg-presence refusal, the
  destination-exists refusal and the FFmpeg-start refusal;
* the stop decision (the DVB toggle versus the FFmpeg ``q\\n`` finalize with
  its 4000/850 ms escalation), the destructor order (``q\\n``, 2200 ms,
  terminate, 600 ms, then the AI/mux kills) and the source-changed
  finalize decision;
* the capture-finished decisions (the non-zero exit report, the 8192-byte
  minimum file, the library add, the optional caption generation with its
  clean-exit condition);
* the AI-finished decisions (the failure preservation sentence, the SRT
  existence, the MKV-destination-exists refusal) and the mux-finished
  decisions (ready versus preserved-on-failure);
* the library decision (a zero-size file is skipped, deduplication, the
  prepend and the 500-path cap), the folder decision (the saved folder, the
  Movies location, the home fallback and the ``/TIHULU Recordings``
  suffix) and the frozen constants (8192 bytes, 500 paths, 750/950/850/
  4000/2200/600 ms, the ``TIHULU-`` prefix, the timestamp shape, the
  ``en,de,tr`` default targets, the matroska container and the 160k audio
  bitrate).

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported half is an exact
  transcription of the frozen widget: identical guard order, identical
  thresholds, identical arithmetic and identical sentences.
* **Nothing is invented.** A DRM/DVD or an overlay capture is never claimed,
  an unexpected stream failure never manufactures a complete AI export, and
  a destination that already exists is never overwritten.
* **The Qt and process halves stay in Kaffeine.** QProcess, QSettings,
  QStandardPaths, QFileDialog and the Kaffeine recording model are quoted as
  frozen decisions (their constants and sentences) and NEVER executed: no
  process is started, no file is written, no settings key is touched and no
  DVB device is opened here.
* **Synthetic input only.** A URL is a plain string, an elapsed state is a
  plain mapping, a library is a plain list and a refusal is a plain
  sentence: no subprocess, no socket, no device and no network.
* **Standard library only** (``from __future__ import annotations`` and
  ``re``) — and no import of the protected snapshot at runtime: the frozen
  blobs are a TEST reference, never a runtime dependency.

Deliberate exclusions and boundaries:

* the frozen FFmpeg/media-captions argument lists are quoted as frozen
  constants and never executed: this surface decides the guards, it never
  records;
* the Kaffeine-side instant-recording toggle (``toggleInstantRecord``) and
  its recording model are quoted, never called;
* the CP122 remote.mobile row and the CP115/CP116 tune/scan rows are
  separate rows and are not duplicated here.
"""
from __future__ import annotations

import re

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"

# ---------------------------------------------------------------------------
# Frozen reference: the anchor itself
# ---------------------------------------------------------------------------

FROZEN_RECORDER_PATH = ("source/installed-package/kaffeine_next/"
                        "native_unified_recorder.h")
FROZEN_RECORDER_BLOB = "36b84f9486d48e73745eccd075ba9da8a06a0010"
FROZEN_PATCH_PATH = "source/installed-package/kaffeine_next/patch_upstream.py"
FROZEN_PATCH_BLOB = "e5de236e7c8fde637ea8d3264c6abd52a3d1d351"
FROZEN_README_PATH = "source/installed-package/kaffeine_next/README.md"
FROZEN_README_BLOB = "33f9224d48e3a01d2f9acec864f02eda4eee6031"
FROZEN_UNIFIED_DOC_PATH = ("source/installed-package/kaffeine_next/"
                           "UNIFIED_RECORDING.md")

# The frozen header comment, quoted verbatim with the C comment markers.
RECORDER_SCOPE_NOTE = ("/*\n * TIHULU shared player recorder. LGPL-compatible "
                       "FFmpeg external process,\n * native Kaffeine TV "
                       "instant recording, optional offline Whisper "
                       "sidecars.\n * Neither decoded VLC overlays nor DRM/DVD "
                       "content are falsely claimed as\n * being captured. "
                       "Original media remains untouched.\n */")

# The frozen ownership sentence, quoted verbatim from the README.
KAFFEINE_OWNS_RECORDING_NOTE = ("upstream Kaffeine owns USB DVB device, "
                                "discovery/scanning, EPG, favorites, "
                                "DVR/timeshift, built-in Teletext and "
                                "existing libVLC player.")

# The frozen shared UI labels, quoted verbatim.
RECORD_BUTTON_LABEL = "● REC"
STOP_BUTTON_LABEL = "■ STOP REC"
LIBRARY_BUTTON_LABEL = "Recordings"
RECORD_TOOLTIP = ("Record current playable source; Stop finishes recording. "
                  "Choose whether to generate optional offline subtitles "
                  "afterward.")

# The frozen sizes, counts and timers.
MIN_RECORDING_BYTES = 8192
MAX_LIBRARY_PATHS = 500
MIB_DIVISOR = 1048576
ELAPSED_INTERVAL_MS = 1000
STATUS_MESSAGE_MS = 12000
FINALIZE_TIMEOUT_MS = 4000
FINALIZE_KILL_MS = 850
DESTRUCTOR_QUIT_WAIT_MS = 2200
DESTRUCTOR_TERMINATE_WAIT_MS = 600
AI_WAIT_MS = 850
CAPTURE_WAIT_MS = 950
MUX_WAIT_MS = 750

# The frozen recording file decisions.
FILENAME_PREFIX = "TIHULU-"
TIMESTAMP_SHAPE = "yyyyMMdd-HHmmsszzz"
CONTAINER = "matroska"
AUDIO_CODEC = "aac"
AUDIO_BITRATE = "160k"
DEFAULT_TARGETS = "en,de,tr"
MAX_TARGETS = 3
RECORDINGS_FOLDER_SUFFIX = "/TIHULU Recordings"
FOLDER_SETTINGS_KEY = "folder"
PATHS_SETTINGS_KEY = "paths"

# The frozen accepted stream schemes.
ACCEPTED_SCHEMES = ("https", "http")
HTTP_SCHEMES = ("https", "http")

# The frozen capture kinds.
CAPTURE_KIND_FFMPEG = "ffmpeg"
CAPTURE_KIND_DVB = "dvb"

# The frozen report sentences, quoted verbatim.
BUSY_REFUSAL = ("Finish active recording/AI export before starting "
                "another.")
NOTHING_RECORDABLE_REFUSAL = ("Open a local video/audio, Internet TV, "
                              "Internet radio or DAB/analog stream first. "
                              "For live DVB-T2, tune a TV channel. Protected "
                              "DVD/optical-disc capture is not supported.")
DVB_PREFERRED_NOTE = ("DVB-T2: use native Kaffeine recording to avoid "
                      "opening a second tuner. After stopping, import its "
                      "output file from the Kaffeine recording folder.")
FFMPEG_INTRO_NOTE = ("Record the current media source from now into a new "
                     "MKV. Player overlays are not burned into video; "
                     "optional SRT is generated afterward and embedded as a "
                     "selectable subtitle track.")
NO_DIRECTORY_REFUSAL = "Cannot create recording directory."
DVB_ACTIVE_REFUSAL = ("Native DVB already has an active recording. Use "
                      "Kaffeine Television recordings to avoid toggling an "
                      "unrelated recording or interrupting it.")
FFMPEG_MISSING_REFUSAL = "FFmpeg is required to record this stream."
DESTINATION_EXISTS_REFUSAL = ("Destination already exists. Recording was "
                              "not started.")
FFMPEG_START_REFUSAL = "FFmpeg recorder could not start."
DVB_START_NOTE = ("Native DVB instant-record requested; confirm Kaffeine "
                  "recording indicator. Stop here to finalize.")
SOURCE_CHANGED_NOTE = ("Player changed source; finalizing the previous "
                       "recording.")
FINALIZING_NOTE = ("Finalizing recording; it will appear in Recordings when "
                   "saved.")
REC_SAVING_NOTE = "REC · saving source stream to %1"
FFMPEG_EXIT_NOTE = "FFmpeg exited (%1): %2"
NO_FILE_REFUSAL = ("No usable recording file was produced. Check the stream "
                   "and FFmpeg logs.")
RECORDED_NOTE = "Recorded %1 · %2 bytes. Open from Recordings."
AI_FAILURE_NOTE = "Recording preserved. AI subtitles unavailable: %1"
SRT_READY_NOTE = "Subtitle SRT saved; embedding selectable track in MKV…"
MKV_EXISTS_REFUSAL = ("SRT exists but MKV destination already exists; not "
                      "overwriting your recording.")
MUX_START_REFUSAL = ("SRT saved but MKV mux could not start (FFmpeg "
                     "missing).")
MKV_READY_NOTE = "Subtitled MKV ready: %1"
MKV_FAILURE_NOTE = "Original and SRT preserved; MKV export failed: %1"
DVB_STOP_NOTE = ("Native DVB record stop requested. Select the resulting "
                 "Kaffeine TV recording from Recordings → Import; it is not "
                 "automatically identified or modified.")
AI_START_NOTE = "Recording saved. Offline AI is creating real-timestamp SRT…"
AI_START_REFUSAL = "Recording saved; cannot start installed AI companion."

# The frozen tooltip sentences, quoted verbatim.
DVB_TOOLTIP_TEMPLATE = ("Native DVB recording elapsed %1:%2 · Kaffeine owns "
                        "saved file.")
FFMPEG_TOOLTIP_TEMPLATE = ("REC elapsed %1:%2 · saved %3 MiB. Live "
                           "recording has no known completion percentage.")
RECORDING_PROGRESS_TOOLTIP = "Recording in progress. Stop to finalize the file."
IDLE_TOOLTIP = "Record current source · optional offline subtitles."

# The frozen ffmpeg write command (quoted, never executed).
FFMPEG_QUIT_COMMAND = "q\n"


# ---------------------------------------------------------------------------
# Frozen input and state decisions
# ---------------------------------------------------------------------------

def is_local_file(path):
    """The frozen ``url.isLocalFile()`` shape decision for a plain path."""
    return bool(path) and not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", path)


def supported_input(url, local_file_exists):
    """The frozen ``supportedInput`` decision, verbatim.

    A valid URL that is an existing local file, or an http/https URL with a
    non-empty host; anything else is not recordable.
    """
    if not url:
        return False
    if is_local_file(url):
        return bool(local_file_exists)
    scheme = url.split("://", 1)[0].lower() if "://" in url else ""
    if scheme not in ACCEPTED_SCHEMES:
        return False
    host = url.split("://", 1)[1].split("/", 1)[0]
    return bool(host)


def live_tv(live_view_with_device):
    """The frozen live-DVB decision, verbatim (a live view with a device)."""
    return bool(live_view_with_device)


def start_busy(active_capture, active_ai, active_mux):
    """The frozen busy guard, verbatim (any active process refuses)."""
    return bool(active_capture or active_ai or active_mux)


def nothing_recordable(live, url_ok, playing):
    """The frozen nothing-recordable guard, verbatim.

    A NON-live source is refused when it is neither supported nor playing;
    live DVB is judged by its device instead of the player URL.
    """
    if live:
        return False
    return not url_ok or not playing


def folder_usable(folder, mkpath_ok):
    """The frozen folder guard, verbatim (empty or failed mkpath)."""
    if not folder or not folder.strip():
        return False
    return bool(mkpath_ok)


def capture_kind(live):
    """The frozen capture-kind decision, verbatim."""
    return CAPTURE_KIND_DVB if live else CAPTURE_KIND_FFMPEG


def destination_ok(path, exists):
    """The frozen destination guard, verbatim (never overwrite a file)."""
    return bool(path) and not exists


# ---------------------------------------------------------------------------
# Frozen stop, finalize and destructor decisions
# ---------------------------------------------------------------------------

def stop_decision(recording, kind, finalizing):
    """The frozen stop decision, verbatim.

    A stopped-or-finalizing recorder answers ``no-op``; the DVB kind toggles
    the native recording, the FFmpeg kind finalizes with the frozen write.
    """
    if not recording:
        return {"action": "no-op"}
    if kind == CAPTURE_KIND_DVB:
        return {"action": "dvb-toggle"}
    if finalizing:
        return {"action": "no-op"}
    return {"action": "finalize", "write": FFMPEG_QUIT_COMMAND,
            "terminate_after_ms": FINALIZE_TIMEOUT_MS,
            "kill_after_ms": FINALIZE_KILL_MS}


def destructor_order(running):
    """The frozen destructor order, verbatim.

    A still-running capture is finalized with the frozen write, then the
    escalation; the AI and mux processes are killed without escalation.
    """
    return {"capture": {"write": FFMPEG_QUIT_COMMAND,
                        "wait_ms": DESTRUCTOR_QUIT_WAIT_MS,
                        "terminate": True,
                        "kill_after_ms": DESTRUCTOR_TERMINATE_WAIT_MS}
            if running else None,
            "ai": "kill", "mux": "kill"}


def source_changed(kind, recording_url_valid, recordable_url, current_url):
    """The frozen source-changed finalize decision, verbatim.

    Only a valid FFmpeg recording whose source really changed is finalized;
    the DVB kind is judged by Kaffeine's own indicator instead.
    """
    if kind != CAPTURE_KIND_FFMPEG:
        return False
    if not recording_url_valid:
        return False
    return recordable_url != current_url


# ---------------------------------------------------------------------------
# Frozen finish decisions
# ---------------------------------------------------------------------------

def capture_finished(kind, exit_code, intentional_stop, path, size):
    """The frozen capture-finished decisions, in the frozen order.

    The non-zero exit is reported (with the error tail) only when the stop
    was NOT intentional; a missing or too-small file is refused; otherwise
    the library add and the optional caption generation run — and a failed
    export still generates captions only on a clean exit or an intentional
    stop, never on a broken stream.
    """
    if kind != CAPTURE_KIND_FFMPEG:
        return {"action": "none"}
    report_exit = exit_code != 0 and not intentional_stop
    if not path or size < MIN_RECORDING_BYTES:
        return {"action": "refuse", "sentence": NO_FILE_REFUSAL,
                "report_exit": report_exit}
    return {"action": "library-add",
            "report_exit": report_exit,
            "generate_captions": bool(exit_code == 0
                                      or intentional_stop),
            "recorded": True}


def captions_gate(requested, wanted, clean_exit):
    """The frozen caption-generation gate, verbatim."""
    return bool(requested and wanted and clean_exit)


def ai_finished(exit_code, srt_path, srt_exists, mkv_exists):
    """The frozen AI-finished decisions, verbatim."""
    if exit_code != 0 or not srt_path or not srt_exists:
        return {"action": "preserve", "sentence": AI_FAILURE_NOTE}
    if mkv_exists:
        return {"action": "refuse", "sentence": MKV_EXISTS_REFUSAL}
    return {"action": "mux", "sentence": SRT_READY_NOTE}


def mux_finished(exit_code, path, exists):
    """The frozen mux-finished decision, verbatim."""
    if exit_code == 0 and path and exists:
        return {"action": "library-add", "sentence": MKV_READY_NOTE}
    return {"action": "preserve", "sentence": MKV_FAILURE_NOTE}


def library_add(path, size, items):
    """The frozen library decision, verbatim.

    A zero-size file is skipped, an existing entry is not duplicated, a new
    entry is prepended and the list never grows past 500 paths.
    """
    if not path or not size:
        return {"items": list(items or []), "changed": False}
    entries = list(items or [])
    if path in entries:
        entries.remove(path)
    entries.insert(0, path)
    return {"items": entries[:MAX_LIBRARY_PATHS], "changed": True}


def library_cap(items):
    """The frozen 500-path cap, verbatim."""
    return len(items) <= MAX_LIBRARY_PATHS


def recordings_folder(saved, movies_location, home_path):
    """The frozen folder decision, verbatim.

    The saved folder wins; otherwise the Movies location with the frozen
    suffix; otherwise the home path with the same suffix.
    """
    if saved:
        return saved
    base = movies_location or home_path or ""
    return base + RECORDINGS_FOLDER_SUFFIX


# ---------------------------------------------------------------------------
# Frozen presentation decisions
# ---------------------------------------------------------------------------

def button_label(recording):
    """The frozen record-button label, verbatim."""
    return STOP_BUTTON_LABEL if recording else RECORD_BUTTON_LABEL


def tooltip(kind, seconds, bytes_saved):
    """The frozen elapsed-tooltip decision, verbatim.

    The DVB kind reports the elapsed time and Kaffeine's ownership; the
    FFmpeg kind reports the saved MiB and never claims a completion
    percentage.
    """
    minutes = max(0, seconds) // 60
    rest = "%02d" % (max(0, seconds) % 60)
    if kind == CAPTURE_KIND_DVB:
        return DVB_TOOLTIP_TEMPLATE.replace("%1", str(minutes)).replace(
            "%2", rest)
    mib = "%0.1f" % (max(0, bytes_saved) / MIB_DIVISOR)
    return FFMPEG_TOOLTIP_TEMPLATE.replace("%1", str(minutes)).replace(
        "%2", rest).replace("%3", mib)


def error_tail(text, limit=200):
    """The frozen error-tail decision, verbatim (the last N characters)."""
    if not isinstance(text, str):
        return ""
    return text[-limit:]


def targets_allowed(targets):
    """The frozen translation-targets decision, verbatim.

    An empty field means no translation; more than three comma-separated
    targets is refused.
    """
    text = (targets or "").strip()
    if not text:
        return True
    return len([part for part in text.split(",") if part.strip()]) <= MAX_TARGETS