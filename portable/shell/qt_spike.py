#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Linux-only Qt WebEngine feasibility spike (NOT a shell selection).

A bounded experiment answering exactly one question: can the shipped
`portable/ui` run inside a Qt WebEngine view against the shipped
`portable/host/server.py` on this Linux machine? It is NOT a final shell, NOT
parity, NOT packaging, and it never claims codec or inference capability.

Verified API (PySide6 6.9.2, public docs/metadata only - no QApplication was
created by the author): `QtWidgets.QApplication` (the view is a QWidget),
`QtCore.qInstallMessageHandler`, `QtCore.QTimer`, `QtWebEngineCore.QWebEnginePage`,
`QtWebEngineCore.QWebEngineProfile`,
`QtWebEngineCore.QWebEngineUrlRequestInterceptor`,
`QWebEngineProfile.setUrlRequestInterceptor`,
`QWebEnginePage.load/download/PermissionDeniedByUser`.

Run order is one-way: the allowed origin page load latches `loaded` and starts
the fixed smoke probe once; a periodic FIXED sampler watches the private probe
window var (never caller JavaScript) and only a REAL play+seek+paused advances
- into the OPTIONAL whole-file captions pre-pass phase when it was explicitly
requested (`--smoke-fullfile`, which requires `--smoke-inference`), then into
the OPTIONAL SRT-export acceptance phase when it was explicitly requested
(`--smoke-export`, which requires `--smoke-fullfile`), then into the optional
native inference phase, otherwise straight to the one-shot denial probes. The
export phase drives the EXISTING `#export-srt-btn` after the pre-pass reports
READY and proves the in-memory blob anchor, the bounded `.srt` name and the
object-URL revoke, all through ONE bounded recorder that is removed again; its
facts ride in ONE nested report object with its own fixed key set, so the flat
report contract above stays exactly as it was. The pre-pass phase realizes the frozen legacy order: no pass exists
before its explicit click, the EXISTING transport Stop cancels and reaps it,
an explicit restart completes on the real CPU host, and only then does
playback start. Its facts ride in ONE nested report object with its own fixed
key set, so the flat report contract above stays exactly as it was. A
single-shot deadline then closes the window and stops the timer. No busy loop
and no callback after a delete. Renderer console output is suppressed at the
FILE-DESCRIPTOR level, so no
`javaScriptConsoleMessage` override is installed: nothing keeps raw console
text, and the only renderer diagnostics that reach the report are the FIXED
short static codes in `PROBE_ERRORS` plus NUMERIC states (`media_error_code`,
`media_network_state`, `media_ready_state`, `backend_probe_status`) - never a
path, a model identifier, a URL or a response body.

If - and ONLY if - the browser refuses a programmatic `play()` with a caught
`play_not_allowed`, ONE permitted synthetic Qt widget gesture is delivered
inside the OWNED view (`QtTest.QTest.mouseClick` on the view's focus proxy at
the centre of the EXISTING `#play-pause-btn`, computed by the fixed constant
`GESTURE_RECT_PROBE`). It is bounded: `--smoke` only, one click per run, and
only a finite integral point INSIDE the owned widget, otherwise
`gesture_point_invalid`. A missing `PySide6.QtTest` is the short code
`qt_test_unavailable` - never an install. No autoplay, sandbox, CSP,
permission or any engine setting is changed, no unsafe env is set and no OS or
global input is used. `gesture_sent` records synthetic Qt input (NOT a human
gesture): the browser-trusted path can only be accepted at actual runtime.

Hard boundaries:
* PySide6 is imported ONLY after the owned environment exists, and only
  inside functions, so unit tests and `--help` stay dependency-free; a missing
  Qt/display is a clear HOLD exit code - never a fallback, never an install;
* native ASR/Argos inference is OPT-IN ONLY: `--inference-config` names one
  small explicit JSON file (<= 16 KiB, strict keys) whose keys map onto
  EXISTING host flags, and `--smoke-inference` (which requires that file,
  `--smoke` and a complete translation section) runs the fixed native probe.
  Nothing is scanned, discovered or downloaded: only local file METADATA is
  inspected, no model or caption content is read, and no key can name a
  script, an arbitrary argv element, a port or the bridge;
* the owned host is the SHIPPED server launched through the hardened lifecycle
  in `portable/acceptance/acceptance.py` (imported, not copied). The host is
  spawned only AFTER Qt imported successfully, and is stopped in a finally;
* an owned ephemeral HOME/XDG profile is installed BEFORE any Qt import and
  restored on exit (including a pre-existing sandbox-disable flag, which is
  refused rather than silently dropped);
* inherited unsafe `QTWEBENGINE_CHROMIUM_FLAGS` /
  `QTWEBENGINE_DISABLE_SANDBOX` are REFUSED with a short code - never
  honored, never bypassed, never extended with new flags;
* a genuine `QWebEngineUrlRequestInterceptor` on the owned profile denies
  every non-same-origin request (remote/`file:`/custom scheme, including
  subresources) before it reaches the network; navigation is denied by a real
  QWebEnginePage subclass; new windows, popups, downloads and permission
  requests are denied; certificate errors keep the engine default (deny);
* stdout carries only short sanitized statuses or the fixed JSON report; Qt
  logs are additionally sunk at the FILE-DESCRIPTOR level across the Qt
  section and restored before the JSON is printed.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import math
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

PORTABLE_DIR = Path(__file__).resolve().parents[1]
ACCEPTANCE_PATH = PORTABLE_DIR / "acceptance" / "acceptance.py"
SERVER_SCRIPT = PORTABLE_DIR / "host" / "server.py"

DEFAULT_DURATION_S = 15.0
MAX_DURATION_S = 30.0
SMOKE_BUDGET_S = 12.0
# An EXPLICIT inference run (--smoke-inference) owns one longer, still bounded
# window: the native ASR + Argos path needs a real model load and a first
# translation, and it never borrows the baseline 12 s budget.
INFERENCE_BUDGET_S = 45.0
INFERENCE_STARTUP_S = 40.0        # honest host-startup bound for that path
# An EXPLICIT whole-file pre-pass (--smoke-fullfile, which requires
# --smoke-inference) owns its own longer, still bounded window: the CPU
# full-file ASR pass over the generated fixture needs a real model load and
# the complete file transcribed before playback may start, and it never
# borrows the baseline or the native budgets.
FULLFILE_BUDGET_S = 320.0
# The FIXED whole-file pre-pass probe: one bounded wait per step, in page
# milliseconds. The elapsed caps below are generous on purpose - a real CPU
# model load and a whole-file transcription are not fast paths - and every
# one of them is finite. The steps run SEQUENTIALLY, so the page-level
# deadline is the sum of every step cap (plus a small margin): a worst-case
# walk through all of them can never be cut short by the module deadline.
FULLFILE_SNAPSHOT_TIMEOUT_MS = 10000    # the initial no-auto observation
FULLFILE_ANALYZE_TIMEOUT_MS = 90000     # the pass really started analysing
FULLFILE_STOP_TIMEOUT_MS = 20000        # the transport-stop cancellation
FULLFILE_READY_TIMEOUT_MS = 180000      # the complete CPU pass (ready)
FULLFILE_PLAYBACK_TIMEOUT_MS = 8000     # playback after the complete pass
FULLFILE_PROBE_TIMEOUT_MS = 310000      # the sum of every step, plus margin
# The OPTIONAL SRT-export acceptance phase (--smoke-export, which requires
# --smoke-fullfile) owns its own short, still bounded window: the export is an
# in-page transaction over the ALREADY completed pre-pass, so it needs no model
# load and no transcription. One bounded wait per step, in page milliseconds;
# the steps run SEQUENTIALLY, so the page-level deadline is the sum of every
# step cap plus a small margin.
EXPORT_OFFER_TIMEOUT_MS = 8000          # the control really became offered
EXPORT_REMUX_TIMEOUT_MS = 8000          # the opt-in's honest refusal
EXPORT_ANCHOR_TIMEOUT_MS = 8000         # the export really produced an anchor
EXPORT_PROBE_TIMEOUT_MS = 26000         # the sum of every step, plus margin
EXPORT_BUDGET_S = 40.0                  # the window bound for that path
POLL_INTERVAL_MS = 250
PREFERRED_TEMP_ROOT = "/tmp/opencode"
TITLE = "TIHULU Portable Next - Qt WebEngine spike (Linux feasibility only)"
REPORT_KEYS = ("loaded", "wall_seconds", "media_duration", "play", "seek",
               "paused", "button_ready", "clicked", "media_ready",
               "probe_error", "playing", "play_blocked",
               "media_error_code", "media_network_state",
               "media_ready_state", "media_source_set",
               "backend_probe_status", "backend_media_open",
               "window_error", "promise_rejection", "gesture_sent",
               "gesture_error", "asr_clicked", "asr_ready",
               "caption_original", "paused_for_translation",
               "translation_clicked", "translated_cleared",
               "translated_ready", "identity_ok", "identity_fields",
               "asr_stop_clicked", "asr_stopped", "overlays_cleared",
               "stop_analysis_disabled", "stop_translation_disabled",
               "seek_clicked", "seek_cleared", "seek_translated",
               "seek_identity_ok", "seek_error",
               "appearance_open_clicked", "appearance_changed",
               "appearance_cancel_clicked", "appearance_restored",
               "appearance_identity_ok", "appearance_error",
               "translation_stop_clicked", "translation_stopped",
               "translation_stop_analysis_enabled",
               "translation_stop_translation_disabled",
               "translation_restart_clicked", "translation_restarted",
               "translation_restart_error", "eof_seek_clicked",
               "eof_reached", "eof_overlays_cleared", "eof_identity_ok",
               "eof_controller_eof", "eof_error",
               "recovery_seek_clicked", "recovery_cleared",
               "recovery_captions", "recovery_identity_ok",
               "recovery_paused", "recovery_error",
               "eof_html_ended", "eof_after_end_snapshot",
               "eof_asr_control_match", "eof_translation_identity_null",
               "eof_tid_agrees_with_asr", "eof_tid_matches_24_prior",
               "eof_sections_enabled",
               "audio_slider_changed", "audio_mute_toggled",
               "audio_level_retained", "audio_restored",
               "audio_identity_pause_ok", "audio_mute_clicked",
               "audio_restore_mute_clicked", "audio_restore_level_clicked",
               "audio_error",
                # The user-facing TRANSPORT STOP: one transaction that stops
                # playback AND cancels the AI caption job (ASR + translation).
                "transport_stop_clicked", "transport_stopped",
                "transport_stopped_at_origin", "transport_status_stopped",
                "transport_overlays_cleared", "transport_asr_restart_ready",
                "transport_analysis_idle", "transport_stop_error",
                "inference_error",
               "navigation_denied", "network_denied",
               "metrics_error", "closed_owned_host")
UNSAFE_ENV = ("QTWEBENGINE_CHROMIUM_FLAGS", "QTWEBENGINE_DISABLE_SANDBOX")
PROFILE_ENV = ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME")
# The optional inference configuration: ONE small explicit JSON file whose
# keys map onto EXISTING host CLI flags only. Nothing is scanned, discovered,
# defaulted or downloaded: an operator supplies the file, the values are
# explicit local paths/codes, and no key can name a script, an arbitrary
# argv element, a port or a bridge.
INFERENCE_CONFIG_MAX_BYTES = 16 * 1024
INFERENCE_CONFIG_MAX_PATH = 1024
INFERENCE_ANALYSIS_KEYS = ("python", "model", "backend", "whisper_cli",
                           "ffmpeg", "device")
INFERENCE_TRANSLATION_KEYS = ("translation_python", "package_dir",
                              "source", "target")
INFERENCE_CONFIG_KEYS = frozenset(INFERENCE_ANALYSIS_KEYS
                                  + INFERENCE_TRANSLATION_KEYS)
INFERENCE_BACKENDS = ("faster-whisper", "whisper-cpp")
INFERENCE_DEVICES = ("cpu",)            # CPU only, initially
INFERENCE_LANGUAGE = r"^[a-z]{2,3}$"    # ISO 639-1 style codes, no free text
# The fixed host flag each config key may name. A key that is not in this
# table is refused BEFORE anything is read or spawned.
INFERENCE_FLAG_MAP = {
    "model": "--analysis-model",
    "backend": "--analysis-backend",
    "whisper_cli": "--analysis-whisper-cli",
    "python": "--analysis-python",
    "ffmpeg": "--analysis-ffmpeg",
    "device": "--analysis-device",
    "translation_python": "--translation-python",
    "package_dir": "--translation-package-dir",
    "source": "--translation-source",
    "target": "--translation-target",
}
# Short STATIC inference error codes: booleans and codes only, never a
# caption, a cue, a model identifier, a path or a response body.
# The OPTIONAL whole-file pre-pass phase (--smoke-fullfile) adds ONE nested
# report object with its own fixed key set. The flat REPORT_KEYS above stay
# EXACTLY as frozen: an earlier client (and the frozen contract tests) see the
# same top-level report with or without the phase, and the pre-pass facts can
# never be confused with the native-phase facts beside them.
FULLFILE_REPORT_KEYS = ("no_auto", "clicked", "analysis_seen",
                        "transport_stop_clicked", "cancelled", "reaped",
                        "stopped_at_origin", "restarted", "ready", "cpu_real",
                        "cues_full", "cue_count", "timestamps_monotonic",
                        "playback_enabled", "error")
FULLFILE_ERRORS = (
    "missing_elements", "fullfile_no_snapshot", "fullfile_auto_started",
    "fullfile_not_offered", "fullfile_label", "fullfile_start_rejected",
    "fullfile_not_analyzing", "fullfile_stop_missing",
    "fullfile_cancel_failed", "fullfile_stop_not_at_origin",
    "fullfile_stop_status", "fullfile_not_reaped",
    "fullfile_ready_timeout", "fullfile_failed", "fullfile_cancelled_again",
    "fullfile_identity_invalid", "fullfile_no_cues",
    "fullfile_coverage_short", "fullfile_timestamps_unordered",
    "fullfile_transport_unavailable", "fullfile_playback_blocked")
# The OPTIONAL SRT-export acceptance phase (--smoke-export) adds ONE more
# nested report object with its own fixed key set. The flat REPORT_KEYS above
# and the full-file keys beside them stay EXACTLY as frozen, so an earlier
# client (and the frozen contract tests) see the same top-level report with or
# without this phase. Every fact is a boolean or ONE bounded count: no cue
# text, no blob bytes, no download path, no reason text and no model
# identifier can ever reach the report.
EXPORT_REPORT_KEYS = ("button_offered", "clicked", "anchor_created",
                      "href_blob", "filename_bounded", "url_created",
                      "url_revoked", "blob_bounded", "cue_count",
                      "cues_monotonic", "no_file_written",
                      "remux_offered", "remux_default_off",
                      "remux_on_disabled", "remux_reason_present", "error")
# Short STATIC export error codes: booleans and codes only, never a message, a
# cue, a blob byte, a URL, a private path or a response body.
EXPORT_ERRORS = (
    "export_not_offered", "export_no_anchor",
    "export_href_not_blob", "export_filename_unbounded",
    "export_url_not_created", "export_url_not_revoked",
    "export_blob_unbounded", "export_no_cues", "export_cues_unordered",
    "export_cue_arrow", "export_networked", "export_remux_default_on",
    "export_remux_not_disabled", "export_remux_silent", "export_timeout")
# The MKV remux opt-in: the frozen baseline names it as the alternative SRT
# source ("no SRT sidecar or MKV remux source"), and there is NO host server
# route for a container remux. The control is therefore an OPT-IN that defaults
# OFF and, when an owner turns it ON, must refuse HONESTLY - disabled with a
# bounded non-empty reason - never silently. The FIXED probe below enforces
# exactly that contract the moment the control exists, and records its plain
# absence as a fact instead of pretending the option is there.
EXPORT_REMUX_ID = "export-mkv-remux"
EXPORT_REMUX_REASON_MAX = 200        # a bounded honest reason, never its text
INFERENCE_ERRORS = ("missing_elements", "transport_unavailable",
                    "play_blocked", "asr_not_available", "caption_timeout",
                    "pause_timeout", "translation_not_configured",
                    "identity_mismatch", "translated_timeout",
                    "asr_stop_timeout", "seek_no_result", "seek_no_ui",
                    "appearance_no_ui", "appearance_no_change",
                    "appearance_no_restore", "appearance_identity_mismatch",
                    "translation_stop_failed", "translation_restart_failed",
                    "eof_seek_failed", "eof_not_reached",
                    "eof_identity_mismatch", "eof_overlays_stale",
                    "recovery_seek_failed", "recovery_not_paused",
                    "recovery_no_captions", "recovery_identity_mismatch",
                    "audio_no_ui", "audio_muted_not_boolean",
                    "audio_pause_failed", "audio_base_snapshot_failed",
                    "audio_volume_unfinished", "audio_mute_unfinished",
                    "audio_restore_mute_failed", "audio_restore_level_failed",
                    "audio_identity_mismatch",
                     # The TRANSPORT STOP phase: one bounded short code per
                     # unmet fact, never a message, a path or a caption.
                     "stop_missing", "stop_not_paused", "stop_not_at_origin",
                     "stop_status", "stop_overlays_stale", "stop_asr_label",
                     "stop_analysis_busy")
# The OPTIONAL timing hook: one closed set of event names, one short code for
# a dropped write. Nothing else is ever emitted and nothing is ever read back.
METRICS_EVENTS = ("qt_ready", "window_loaded", "media_ready", "closed")
METRICS_MAX_LINE_BYTES = 256
METRICS_FD_MIN = 3
METRICS_ERRORS = ("metrics_dropped",)
# Short STATIC probe error codes. The fixed JavaScript never emits a raw
# String(exception), a message, a stack, a raw DOMException name, frame
# content, a private path, a URL or a console line: only these codes, so the
# report can say WHY a media probe stopped without leaking.
PROBE_ERRORS = ("missing_elements", "button_not_ready", "media_not_ready",
                "probe_timeout", "play_not_allowed", "play_not_supported",
                "play_aborted", "play_rejected", "play_unavailable")
# The ONLY DOMException names the fixed probe may read, each mapped to one
# short static code. Every other name, every message and every stack is
# collapsed to `play_rejected` - a raw name never reaches the report.
PLAY_ERROR_CODES = {"NotAllowedError": "play_not_allowed",
                    "NotSupportedError": "play_not_supported",
                    "AbortError": "play_aborted"}
# The ONLY probe code a permitted synthetic gesture may try to clear: the
# browser's user-gesture requirement on play(). Anything else is not a gesture
# problem, and a missing module or an invalid target is a short HOLD - never
# an install, never a fallback.
GESTURE_TRIGGER_CODES = ("play_not_allowed",)
GESTURE_ERRORS = ("qt_test_unavailable", "gesture_point_invalid",
                  "gesture_failed")

# The single FIXED probe: a constant, never arbitrary caller JavaScript. It
# writes only into window.__tihuluSpikeProbe. The shipped UI shows the open
# button ASYNCHRONOUSLY (it starts `hidden` and the bridge client discovery
# un-hides it), so the probe must NOT click early: it publishes its fixed
# object FIRST, binds the media handlers BEFORE any click, and waits for the
# button to exist AND be usable (not hidden, not disabled) through a
# MutationObserver plus ONE bounded timer (<= 8 s). At that deadline it
# refreshes the NUMERIC media states, classifies the failure (no click vs no
# metadata vs no seek) and attempts one same-origin backend probe. No busy
# loop, no early click, no injected code, no retry, no download.
SMOKE_PROBE = r"""
(function () {
  var out = {started:false, play:false, seeked:false, paused:false,
             duration:0, button_ready:false, clicked:false,
             media_ready:false, error:null, target:0,
             playing:false, play_blocked:false,
             media_error_code:0, media_network_state:0, media_ready_state:0,
             media_source_set:false, backend_probe_status:0,
             backend_media_open:false, window_error:false,
             promise_rejection:false};
  function finish() { window.__tihuluSpikeProbe = out; }
  finish();                                  // the fixed object exists FIRST
  var done = false;                          // nothing runs after the deadline
  var video = document.getElementById('video-player');
  var btn = document.getElementById('open-configured-btn');
  var observers = [];
  if (!video) { out.error = 'missing_elements'; finish(); return; }

  function usable(candidate) {
    // The shipped control is `hidden` before discovery and is never merely
    // `disabled`: BOTH must be false before a click can mean anything.
    return !!(candidate && !candidate.hidden && !candidate.disabled);
  }
  function snapshot() {              // numeric states ONLY, never a URL
    out.media_error_code = (video.error && typeof video.error.code === 'number')
                           ? (video.error.code | 0) : 0;
    out.media_network_state = typeof video.networkState === 'number'
                              ? (video.networkState | 0) : 0;
    out.media_ready_state = typeof video.readyState === 'number'
                            ? (video.readyState | 0) : 0;
    out.media_source_set = !!(video.src || video.currentSrc);
  }
  function onWindowError() { out.window_error = true; snapshot(); }
  function onRejection() { out.promise_rejection = true; }
  if (window.addEventListener) {
    window.addEventListener('error', onWindowError);
    window.addEventListener('unhandledrejection', onRejection);
  }
  function teardown() {
    done = true;                      // no subsequent click, ever
    for (var i = 0; i < observers.length; i++) {
      try { observers[i].disconnect(); } catch (e) {}
    }
    if (window.removeEventListener) {
      window.removeEventListener('error', onWindowError);
      window.removeEventListener('unhandledrejection', onRejection);
    }
  }

  var backend_attempted = false;
  function probeBackend(force) {
    if (backend_attempted || (done && !force)) { return; }
    backend_attempted = true;
    if (typeof fetch !== 'function') { return; }
    // Same-origin, fixed path, fixed header: ONLY the status number and the
    // boolean "does the host own media" are recorded - never a path, a model
    // identifier or a response body.
    fetch('/api/state', {method: 'GET', cache: 'no-store',
                         headers: {'X-Tihulu-Client': '1'}})
      .then(function (response) {
        out.backend_probe_status = typeof response.status === 'number'
                                   ? response.status : 0;
        return response.json();
      })
      .then(function (data) {
        out.backend_media_open = !!(data && data.media !== null &&
                                     data.media !== undefined);
        finish();
      })
      .catch(function () { finish(); });
  }

  function onMeta() {
    if (out.started || done) { return; }
    out.started = true;
    out.media_ready = true;
    out.duration = (video.duration && isFinite(video.duration))
                   ? video.duration : 0;
    snapshot();
    var p = video.play();
    if (p && typeof p.then === 'function') {
      p.then(afterPlay).catch(function (err) {
        // ONLY an allowlisted DOMException name is read here; no exception is
        // ever coerced to text, and the message, the stack and a raw name
        // NEVER reach the report.
        out.error = playFailure(err);
        out.play_blocked = true;
        snapshot();
        // Published NOW, but NOT torn down: the media listeners stay bound so
        // a permitted synthetic gesture that starts the app's own play() is
        // still observed as a REAL 'playing' event.
        finish();
      });
    } else if (p !== undefined) {
      afterPlay();
    } else {
      out.error = 'play_unavailable';
      teardown(); finish();
    }
  }
  function onPlaying() {
    if (done) { return; }
    // The engine's OWN 'playing' event: the ONLY place a block is cleared,
    // and `out.play` is the ACTUAL element state at that moment.
    out.playing = true;
    out.play = !video.paused;
    out.error = null;
    out.play_blocked = false;
    afterPlay();                     // guarded: never a second seek
  }
  function playFailure(err) {
    // One allowlisted name -> one short static code. Everything else, a
    // missing error, a non-object error and a raw name collapse to the same
    // generic code, so no engine detail can propagate.
    var names = {NotAllowedError: 'play_not_allowed',
                 NotSupportedError: 'play_not_supported',
                 AbortError: 'play_aborted'};
    if (err && typeof err === 'object') {
      var name = err.name;
      if (typeof name === 'string' &&
          Object.prototype.hasOwnProperty.call(names, name)) {
        return names[name];
      }
    }
    return 'play_rejected';
  }
  var seek_started = false;             // ONE seek: the promise OR the event
  function afterPlay() {
    if (done || seek_started) { return; }
    seek_started = true;
    out.play = !video.paused;
    out.target = Math.min(0.5, video.duration || 0.5);
    video.currentTime = out.target;
  }
  function onSeeked() {
    if (out.seeked || done) { return; }
    if (Math.abs(video.currentTime - out.target) < 0.05) {
      out.seeked = true;
    }
    setTimeout(function () {
      if (done) { return; }
      video.pause();
      if (video.paused) { out.paused = true; }
      teardown(); finish();
    }, 500);
  }
  // The 'playing' listener is bound BEFORE any click too, so the app's own
  // playback - started by a permitted synthetic gesture - is observed as a
  // REAL engine event and never mistaken for the promise path.
  video.addEventListener('error', function () { snapshot(); });
  video.addEventListener('loadedmetadata', onMeta);
  video.addEventListener('seeked', onSeeked);
  video.addEventListener('playing', onPlaying);

  var clicked = false;
  function clickOnce() {
    if (clicked || done) { return; }           // exactly one click, ever
    clicked = true;
    out.clicked = true;
    btn.click();
    snapshot();
    probeBackend(false);
    if (video.readyState >= 1) { onMeta(); }   // already-ready guard
  }
  function waitReady() {
    var found = document.getElementById('open-configured-btn');
    if (found) { btn = found; }
    if (usable(btn)) {
      out.button_ready = true;
      clickOnce();
      return;
    }
    var watched = btn || (document.documentElement || null);
    if (window.MutationObserver && watched) {
      var mo = new MutationObserver(function () {
        // A button that is not in the document yet is queried AGAIN here.
        btn = document.getElementById('open-configured-btn') || btn;
        if (usable(btn)) {
          mo.disconnect();
          out.button_ready = true;
          clickOnce();
        }
      });
      observers.push(mo);
      mo.observe(watched, {attributes:true, childList:true, subtree:true});
    }
  }
  waitReady();
  // ONE bounded timer (<= 8 s): never a busy loop, always a short code, and
  // every observer/timer is torn down before the final object is written.
  setTimeout(function () {
    if (done) { return; }
    done = true;
    snapshot();                     // refresh the numeric states BEFORE the
    btn = document.getElementById('open-configured-btn') || btn;
    // A recorded block code is NEVER overwritten: the deadline only
    // classifies a failure that has no code yet.
    if (!out.error) {
      if (!out.clicked) { out.error = 'button_not_ready'; }
      else if (!out.started) { out.error = 'media_not_ready'; }
      else if (!out.paused) { out.error = 'probe_timeout'; }
    }
    probeBackend(true);
    teardown();
    finish();
  }, 8000);
})();
"""
# A fixed denial probe: an request to a non-routable public host that MUST be
# blocked by the interceptor before any wire traffic happens. It is kept as a
# constant for documentation, but it is NEVER dialled: the shipped host CSP
# already refuses a renderer fetch before Qt sees it, so it cannot prove the
# interceptor. The app-side `page.download()` is the wire-level proof.
DENIAL_PROBE = "fetch('https://example.invalid/probe', {mode: 'no-cors'}).catch(function(){})"
# A fixed post-load navigation attempt to a non-routable public host. It
# reaches acceptNavigationRequest (the host CSP does not govern top-level
# navigation) and is never dialled.
NAV_PROBE = ("try { window.location.href = 'https://example.invalid/'; }"
             "catch (e) {}")
# The FIXED sampler: it reads ONLY the private probe window var. The periodic
# timer passes this constant - never arbitrary caller JavaScript - so no input
# reaches the engine from outside this module.
PROBE_READ = "JSON.stringify(window.__tihuluSpikeProbe || null)"
# The FIXED rect query: it reads ONLY the geometry of the EXISTING
# `#play-pause-btn` and answers with two finite numbers, the centre in page
# coordinates. It can never answer with a selector, a path, a URL or engine
# text, and it is never an arbitrary caller expression.
GESTURE_RECT_PROBE = r"""
(function () {
  var el = document.getElementById('play-pause-btn');
  if (!el) { return 'null'; }
  var r = el.getBoundingClientRect();
  var x = r.left + r.width / 2;
  var y = r.top + r.height / 2;
  if (!isFinite(x) || !isFinite(y)) { return 'null'; }
  return JSON.stringify({x: Math.round(x), y: Math.round(y)});
})();
"""
# The app-side download target: non-routable, so the ONLY way it can be
# refused is the profile interceptor blocking it BEFORE the wire.
DOWNLOAD_PROBE_URL = "https://example.invalid/probe"

# The single FIXED native inference probe: a constant, never arbitrary caller
# JavaScript, and only reachable through `--smoke-inference`. It drives the
# SHIPPED UI through its own existing controls - `#play-pause-btn`,
# `#seek-slider`, `#asr-btn`, `#translation-btn` - and the SHIPPED overlays
# (`#caption-overlay`, `#translated-overlay`). The seek is performed through
# the app's OWN seek contract (the slider value plus a real `change` event,
# whose handler sets the element's currentTime); the probe never toggles the
# transport, never pokes `currentTime` itself and never sends a private Rust
# intent. The seek runs BEFORE the ASR stop, while both pipelines are live and
# the element is manually paused, and it demands a FRESH identity after the
# old DOM was cleared. It writes ONLY booleans, bounded counts and short
# static codes: never a caption, a cue, an identity value, a model identifier,
# a path or a response body.
SMOKE_INFERENCE_DEADLINE_MS = 40000
SEEK_POSITION_S = 24                       # the FIXED seek position
SEEK_POSITION_TOLERANCE_S = 1.0            # a bounded tolerance around it
INFERENCE_PROBE = r"""
(function () {
  var out = {asr_clicked:false, asr_ready:false, caption_original:false,
             paused_for_translation:false, translation_clicked:false,
             translated_cleared:false, translated_ready:false,
             identity_ok:false, identity_fields:0, asr_stop_clicked:false,
             asr_stopped:false, overlays_cleared:false,
             stop_analysis_disabled:false, stop_translation_disabled:false,
             seek_clicked:false, seek_cleared:false, seek_translated:false,
             seek_identity_ok:false, seek_error:null,
             appearance_open_clicked:false, appearance_changed:false,
             appearance_cancel_clicked:false, appearance_restored:false,
             appearance_identity_ok:false, appearance_error:null,
             translation_stop_clicked:false, translation_stopped:false,
             translation_stop_analysis_enabled:false,
             translation_stop_translation_disabled:false,
             translation_restart_clicked:false, translation_restarted:false,
             translation_restart_error:null,
             eof_seek_clicked:false, eof_reached:false,
             eof_overlays_cleared:false, eof_identity_ok:false,
             eof_controller_eof:false, eof_error:null,
             recovery_seek_clicked:false, recovery_cleared:false,
             recovery_captions:false, recovery_identity_ok:false,
             recovery_paused:false, recovery_error:null,
             eof_html_ended:false, eof_after_end_snapshot:false,
             eof_asr_control_match:false, eof_translation_identity_null:false,
             eof_tid_agrees_with_asr:false, eof_tid_matches_24_prior:false,
             eof_sections_enabled:false,
             // The AUDIO-ISOLATION phase's own contract, declared up front so
             // a probe that never reaches them can never look complete.
             audio_slider_changed:false, audio_mute_toggled:false,
             audio_level_retained:false, audio_restored:false,
             audio_identity_pause_ok:false, audio_error:null,
             // The user-facing TRANSPORT STOP contract, declared up front so
             // a probe that never reaches it can never look complete.
             transport_stop_clicked:false, transport_stopped:false,
             transport_stopped_at_origin:false,
             transport_status_stopped:false,
             transport_overlays_cleared:false,
             transport_asr_restart_ready:false,
             transport_analysis_idle:false, transport_stop_error:null,
             error:null};
  function finish() { window.__tihuluInferenceProbe = out; }
  finish();                                  // the fixed object exists FIRST
  var done = false;                          // nothing after the deadline
  var POLL_MS = 100;                         // bounded poll, never a busy loop
  var IDENTITY_KEYS = ['media', 'epoch', 'revision', 'generation'];
  var fetch_inflight = false;                // exactly ONE request, ever
  var snapshot_token = 0;                    // the phase a response belongs to
  var current_phase = null;                   // the phase currently in force
  var phase_seq = 0;                          // retires superseded wait loops
  // The LATEST COMPLETED snapshot per phase. A phase's predicate only ever
  // reads its OWN record, never a flag latched by an earlier phase.
  var phase_snapshots = {};
  var postseek_identity = null;               // captured at the seek success
  var eof_identity = null;                    // captured at the EOF phase
  var translation_stop_seen = null;           // the last stop-phase
                                                // snapshot
  var identity_seen = false;                 // a real snapshot was parsed once
  var identity_drift = false;                // a REAL mismatch was observed
  // The TRANSPORT STOP runs ONCE, while the first ASR session is live; the
  // restarted session then continues the original native run.
  var transport_stop_done = false;
  var preseed_identity = null;               // captured internally, never read
  var appearance_before = null;             // captured inline overlay styles
  var sizeInput = null;                     // the shipped appearance control
  var optionsBtn = null;                    // the shipped options button
  var video = document.getElementById('video-player');
  var asrBtn = document.getElementById('asr-btn');
  var translationBtn = document.getElementById('translation-btn');
  var caption = document.getElementById('caption-overlay');
  var translated = document.getElementById('translated-overlay');
  var transport = document.getElementById('play-pause-btn');
  var seekSlider = document.getElementById('seek-slider');
  var stopBtn = document.getElementById('stop-btn');
  var playbackStatus = document.getElementById('playback-status');
  if (!video || !asrBtn || !translationBtn || !seekSlider) {
    out.error = 'missing_elements'; finish(); return;
  }
  function usable(el) { return !!(el && !el.hidden && !el.disabled); }
  function textOf(el) { return (el && el.textContent) ? String(el.textContent) : ''; }
  function clockValid() {
    return typeof video.currentTime === 'number' && isFinite(video.currentTime)
        && typeof video.duration === 'number' && isFinite(video.duration)
        && video.duration > 0;
  }
  function canonicalIdentity(value) {
    // All four fields, each a canonical u64 decimal (zero allowed). A missing
    // object, a primitive, a bool, an empty value, a float or a non-decimal
    // string is NOT a canonical identity - no numeric conversion is attempted.
    if (!value || typeof value !== 'object') { return null; }
    for (var i = 0; i < IDENTITY_KEYS.length; i++) {
      var field = value[IDENTITY_KEYS[i]];
      if (typeof field !== 'string' || !/^[0-9]{1,20}$/.test(field)) {
        return null;
      }
      // The u64 ceiling is compared as TEXT: parseInt would silently lose
      // precision above 2^53 and reject a perfectly valid canonical value.
      if (field.length > 20) { return null; }
      if (field.length === 20 && field > '18446744073709551615') {
        return null;
      }
    }
    return true;
  }
  function identityEqual(a, b) {
    if (!canonicalIdentity(a) || !canonicalIdentity(b)) { return false; }
    for (var i = 0; i < IDENTITY_KEYS.length; i++) {
      if (a[IDENTITY_KEYS[i]] !== b[IDENTITY_KEYS[i]]) { return false; }
    }
    return true;
  }
  function identityChanged(before, after) {
    // A FRESH identity must differ from the captured pre-seek one.
    if (!canonicalIdentity(before) || !canonicalIdentity(after)) {
      return false;
    }
    for (var i = 0; i < IDENTITY_KEYS.length; i++) {
      if (before[IDENTITY_KEYS[i]] !== after[IDENTITY_KEYS[i]]) { return true; }
    }
    return false;
  }
  // The ONLY same-origin read: a fixed path, a fixed header, and ONLY the
  // booleans/counts derived from it are ever stored - never a value, a cue, a
  // path or a response body. Each response carries the phase token it was
  // issued under, so a stale in-flight response can NEVER validate a later
  // phase.
  function readSnapshot(phase) {
    if (fetch_inflight || done) { return; }        // one in flight, ever
    // The token advances only when the PHASE changes, so every response from
    // the current phase may latch its own flags, while a response issued
    // under an earlier phase can NEVER validate a later one.
    if (phase !== current_phase) {
      current_phase = phase;
      snapshot_token += 1;
    }
    fetch_inflight = true;
    var token = snapshot_token;
    // The element's own state AS OF THE ISSUE of this read: a response that
    // was requested before the real end can NEVER validate it, whatever it
    // says when it lands.
    var read_issued_ended = (video.ended === true);
    fetch('/api/analysis', {method: 'GET', cache: 'no-store',
                            headers: {'X-Tihulu-Client': '1'}})
      .then(function (response) { return response.json(); })
      .then(function (data) {
        var stale = (token !== snapshot_token || done);
        if (stale) { return; }          // a later phase superseded this read
        var t = data && data.translation;
        var asr = data && data.identity;
        var tid = t && t.identity;
        var control = data && data.control;
        // The trusted control identity is required UNCONDITIONALLY: a missing,
        // primitive, boolean, empty or non-canonical control can never pass by
        // falling through a truthiness check.
        var controlOk = canonicalIdentity(control) !== null;
        if (!controlOk) { identity_drift = true; }
        // A pending/unset translation identity is NOT a mismatch: it is the
        // normal state while the first translation is still loading.
        var pending = !canonicalIdentity(tid);
        var tidMatchesAsr = (!pending && canonicalIdentity(asr) !== null &&
                             identityEqual(tid, asr));
        var tidMatchesControl = (controlOk && !pending &&
                                 identityEqual(tid, control));
        if (!pending && !(tidMatchesAsr && tidMatchesControl)) {
          // The translated identity must MATCH the root ASR identity AND the
          // fresh control identity from this very same validated snapshot.
          identity_drift = true;
        }
        var matched = (!identity_drift && !pending && tidMatchesAsr &&
                       tidMatchesControl && controlOk);
        // The COMPLETED record for THIS phase, and nowhere else.
        var record = {
          phase: phase, complete: true,
          asr: asr, control: control, tid: tid, matched: matched,
          pending_translation: pending,
          asr_enabled: (data && data.enabled === true),
          asr_disabled: (data && data.enabled === false),
          translation_enabled: (t && t.enabled === true),
          translation_disabled: (t && t.enabled === false),
          // ALL THREE identities of THIS snapshot equal the captured post-seek
          // one: the translated identity, the root ASR identity and the fresh
          // trusted control identity, each compared for real. The ASR + control
          // pair is also recorded alone, because the SHIPPED translation stop
          // CLEARS the translation identity (so it can never match there).
          asr_control_matches_postseek:
              (postseek_identity !== null &&
               identityEqual(asr, postseek_identity) &&
               identityEqual(control, postseek_identity)),
          identity_matches_postseek:
              (postseek_identity !== null &&
               identityEqual(tid, postseek_identity) &&
               identityEqual(asr, postseek_identity) &&
               identityEqual(control, postseek_identity)),
          // The SHIPPED TranslationController.stop_translation() resets its
          // identity to None: a disabled translation MUST report null.
          translation_identity_null: (tid === null || tid === undefined),
          paused: (video.paused === true),
          // The element's own ended flag AS OF THE ISSUE of this read: a
          // response requested before the real end can never validate a
          // later EOF fact.
          ended_at_read: (read_issued_ended === true),
          // --- the EOF gate's independent, sanitised facts -------------
          // The ASR + control pair agrees with each other, all four fields,
          // canonical on both sides: a missing or primitive control is a
          // rejection, never a pass.
          asr_control_agree: (canonicalIdentity(asr) !== null &&
                              canonicalIdentity(control) !== null &&
                              identityEqual(asr, control)),
          // A published translation identity agrees with the CURRENT
          // ASR/control pair (all four fields), or there is none to agree.
          tid_agrees_with_asr: (!(tid === null || tid === undefined) &&
                                canonicalIdentity(tid) !== null &&
                                canonicalIdentity(asr) !== null &&
                                canonicalIdentity(control) !== null &&
                                identityEqual(tid, asr) &&
                                identityEqual(tid, control)),
          // A published translation identity is still the PREVIOUS session's
          // one: the diagnosis of a stale fanout, with no value published.
          tid_matches_prior: (!(tid === null || tid === undefined) &&
                              canonicalIdentity(tid) !== null &&
                              postseek_identity !== null &&
                              identityEqual(tid, postseek_identity)),
          sections_enabled: (data && data.enabled === true &&
                             t && t.enabled === true),
          html_ended: (video.ended === true),
          // The SHIPPED snapshot's own EOF flag: never inferred from the DOM.
          analysis_eof: (data && data.eof === true),
          analysis_status: (data && typeof data.status === 'string')
                           ? data.status : null
        };
        phase_snapshots[phase] = record;
        // The post-seek identity is captured ONLY from a completed seek-phase
        // snapshot that really matched; it is never the pre-seek one.
        if (phase === 'seek' && matched) {
          postseek_identity = {media: tid.media, epoch: tid.epoch,
                               revision: tid.revision,
                               generation: tid.generation};
        }
        if (phase === 'translation_stop') {
          // A TRANSLATION-only stop: ASR must stay ENABLED and only the
          // translation section may be disabled. Captured per read and
          // latched only on success.
          translation_stop_seen = {
            asr_enabled: (data && data.enabled === true),
            translation_disabled: (t && t.enabled === false)
          };
        }
        if (phase === 'stop' || phase === 'seek') {
          // The snapshot is the authority for the stop/seek contract.
          out.stop_analysis_disabled = (data && data.enabled === false);
          out.stop_translation_disabled = (t && t.enabled === false);
        }
        if (phase === 'translated') {
          // The FIRST translated result: its identity is validated here and
          // never re-latched, so a later phase cannot rewrite it.
          identity_seen = true;
          out.identity_fields = matched ? 4 : 0;
          out.identity_ok = matched;
          if (matched && !preseed_identity) {
            // The first validated identity is the pre-seek one: captured
            // internally and never emitted.
            preseed_identity = {media: tid.media, epoch: tid.epoch,
                                revision: tid.revision,
                                generation: tid.generation};
          }
        }
        if (phase === 'seek') {
          // A post-seek result must be FRESH: it validates against the same
          // snapshot AND differs from the captured pre-seek identity. The
          // already-proven first result is never overwritten.
          out.seek_identity_ok = (matched && preseed_identity !== null &&
                                  identityChanged(preseed_identity, tid));
        }
        finish();
      })
      .catch(function () { finish(); })   // a transport failure stays pending
      .then(function () { fetch_inflight = false; });
  }
  // ONE bounded poll per step: it always ends, and never runs after the
  // module-level deadline has written its verdict.
  function waitFor(predicate, cap_ms, onOk, onFail) {
    var waited = 0;
    var seq = phase_seq;                      // this poll belongs to one phase
    function tick() {
      // A superseded phase's poll is retired: it never latches a later fact.
      if (done || seq !== phase_seq) { return; }
      if (predicate()) { onOk(); return; }
      waited += POLL_MS;
      if (waited >= cap_ms) { onFail(); return; }
      setTimeout(tick, POLL_MS);
    }
    tick();
  }
  function fail(code) { out.error = code; done = true; finish(); }

  function ensurePlaying(next) {
    if (!video.paused) { next(); return; }
    if (!usable(transport)) { fail('transport_unavailable'); return; }
    transport.click();                      // the EXISTING transport resumes
    waitFor(function () { return !video.paused; }, 5000, next,
            function () { fail('play_blocked'); });
  }
  function startASR() {
    // Exactly ONE start click, on the existing control, and only when it is
    // usable: the button is shown only for configured media.
    if (!usable(asrBtn)) { fail('asr_not_available'); return; }
    out.asr_clicked = true;
    asrBtn.click();
    finish();
    waitFor(function () {
      return asrBtn.getAttribute &&
             asrBtn.getAttribute('aria-pressed') === 'true';
    }, 20000, afterASR, function () { fail('asr_not_available'); });
  }
  function afterASR() {
    out.asr_ready = true;
    finish();
    waitFor(function () {
      return textOf(caption).length > 0 && clockValid();
    }, 20000, afterCaption, function () { fail('caption_timeout'); });
  }
  function afterCaption() {
    out.caption_original = true;
    finish();
    if (!transport_stop_done) {
      // The user-facing TRANSPORT STOP, on the LIVE ASR session: it must stop
      // playback AND cancel the AI caption job in ONE transaction. The element
      // is still playing here, so the pause and the rewind are real facts.
      startTransportStopPhase();
      return;
    }
    // Pause the ACTUAL element through the EXISTING transport BEFORE any
    // translation is enabled: the horizon cannot expire while the first
    // translation loads, and the app's own pause path is used. The pause is
    // preserved through the seek and the stop that follow.
    if (!video.paused) {
      if (!usable(transport)) { fail('transport_unavailable'); return; }
      transport.click();
    }
    waitFor(function () { return video.paused === true; }, 5000, afterPause,
            function () { fail('pause_timeout'); });
  }
  // The TRANSPORT STOP phase: ONE bounded wait for the shipped contract. The
  // element must be PAUSED and REWOUND to the origin, the status must read
  // Stopped, both overlays must be empty, the ASR Start control must be
  // offered again ('Start Captions') and the same-origin snapshot must report
  // the analysis section disabled and idle. Nothing here pokes the element:
  // the click goes through the EXISTING #stop-btn, and the app's own handler
  // performs the pause, the rewind and the analysis stop.
  function startTransportStopPhase() {
    phase_seq += 1;               // retire the previous poll
    if (!usable(stopBtn)) {
      out.transport_stop_error = 'stop_missing';
      fail('stop_missing');
      return;
    }
    out.transport_stop_clicked = true;
    stopBtn.click();
    finish();
    waitFor(function () {
      readSnapshot('transport_stop');
      var record = phase_snapshots['transport_stop'];
      out.transport_stopped = (video.paused === true);
      out.transport_stopped_at_origin =
          (typeof video.currentTime === 'number' &&
           isFinite(video.currentTime) && Math.abs(video.currentTime) < 0.5);
      out.transport_status_stopped =
          (!!playbackStatus && textOf(playbackStatus).trim() === 'Stopped');
      out.transport_overlays_cleared =
          (textOf(caption).length === 0 && textOf(translated).length === 0);
      out.transport_asr_restart_ready =
          (textOf(asrBtn).trim() === 'Start Captions');
      out.transport_analysis_idle =
          !!(record && record.asr_disabled === true &&
             record.analysis_status === 'idle');
      return out.transport_stopped && out.transport_stopped_at_origin &&
             out.transport_status_stopped && out.transport_overlays_cleared &&
             out.transport_asr_restart_ready && out.transport_analysis_idle;
    }, 10000, verifyTransportStop, function () {
      if (!out.transport_stopped) {
        out.transport_stop_error = 'stop_not_paused';
        fail('stop_not_paused');
      } else if (!out.transport_stopped_at_origin) {
        out.transport_stop_error = 'stop_not_at_origin';
        fail('stop_not_at_origin');
      } else if (!out.transport_status_stopped) {
        out.transport_stop_error = 'stop_status';
        fail('stop_status');
      } else if (!out.transport_overlays_cleared) {
        out.transport_stop_error = 'stop_overlays_stale';
        fail('stop_overlays_stale');
      } else if (!out.transport_asr_restart_ready) {
        out.transport_stop_error = 'stop_asr_label';
        fail('stop_asr_label');
      } else {
        out.transport_stop_error = 'stop_analysis_busy';
        fail('stop_analysis_busy');
      }
    });
  }
  function verifyTransportStop() {
    transport_stop_done = true;
    finish();
    // The Stop cancelled the AI caption job: the run resumes EXACTLY like a
    // user would - playback first, then a fresh ASR session on the EXISTING
    // control - and the original native run continues unchanged.
    ensurePlaying(startASR);
  }
  function afterPause() {
    out.paused_for_translation = true;
    finish();
    // The existing translation button is visible ONLY when the host is
    // configured AND ASR is running: `usable` IS the configured proof.
    if (!usable(translationBtn)) {
      fail('translation_not_configured');
      return;
    }
    out.translation_clicked = true;
    translationBtn.click();
    finish();
    waitFor(function () {
      if (textOf(translated).length === 0) { out.translated_cleared = true; }
      // The snapshot is read only ONCE the translated overlay exists, then
      // kept fresh on a bounded cadence until the identity actually matches.
      if (textOf(translated).length > 0) {
        readSnapshot('translated');
      }
      return out.translated_cleared &&
             textOf(translated).length > 0 && out.identity_ok;
    }, 20000, afterTranslated, function () {
      // A real drift is distinct from a pending identity that never
      // resolved, and both are distinct from an overlay that never arrived.
      if (identity_drift) { fail('identity_mismatch'); }
      else if (!out.translated_cleared ||
               textOf(translated).length === 0) { fail('translated_timeout'); }
      else { fail('identity_mismatch'); }
    });
  }
  function afterTranslated() {
    out.translated_ready = true;
    finish();
    // The seek runs HERE - before the ASR stop, while both pipelines are live
    // and the element is manually paused.
    startSeekPhase();
  }
  // The deterministic seek through the app's OWN seek control: the probe sets
  // the existing slider's value to the fixed 24 s position and lets the app's
  // `change` handler perform the seek. No transport toggle, no currentTime
  // poke and no private Rust intent.
  function seekTo(seconds) {
    // The EXISTING slider is the app's OWN seek path: set its value to the
    // percentage the control itself defines and dispatch a real change event,
    // whose handler sets the element's currentTime. Never a direct poke, and
    // no private Rust intent.
    if (!usable(seekSlider)) { return false; }
    var duration = (typeof video.duration === 'number' &&
                    isFinite(video.duration)) ? video.duration : 0;
    if (duration <= 0) { return false; }
    var percentage = (seconds / duration) * 100;
    if (!isFinite(percentage) || percentage < 0 || percentage > 100) {
      return false;
    }
    seekSlider.value = String(percentage);
    if (typeof seekSlider.dispatchEvent === 'function' &&
        typeof window.Event === 'function') {
      seekSlider.dispatchEvent(new window.Event('change', {bubbles: true}));
    }
    return true;
  }
  function startSeekPhase() {
    phase_seq += 1;               // retire the previous poll
    if (!usable(seekSlider)) {
      out.seek_error = 'seek_no_ui';
      finishStopPhase();
      return;
    }
    var duration = (typeof video.duration === 'number' &&
                    isFinite(video.duration)) ? video.duration : 0;
    if (duration <= 0) { out.seek_error = 'seek_no_ui'; finishStopPhase(); return; }
    var percentage = (24 / duration) * 100;
    if (!isFinite(percentage) || percentage < 0 || percentage > 100) {
      out.seek_error = 'seek_no_ui';
      finishStopPhase();
      return;
    }
    out.seek_clicked = true;
    if (!seekTo(24)) {
      out.seek_error = 'seek_no_ui';
      finishStopPhase();
      return;
    }
    finish();
    waitFor(function () {
      // BOTH old overlays must clear again - the original caption AND the
      // translated one - before `seek_cleared` may latch. A stale original
      // caption that survives the seek is a failure, not a pass.
      if (textOf(caption).length === 0 && textOf(translated).length === 0) {
        out.seek_cleared = true;
      }
      if (textOf(translated).length > 0) { readSnapshot('seek'); }
      // Success needs a FRESH translated result, the original caption rendered
      // again at the sought position, a fresh validated identity, the element
      // AT the sought position and the manual pause preserved.
      return out.seek_cleared && out.seek_identity_ok &&
             textOf(translated).length > 0 &&
             textOf(caption).length > 0 &&
             video.currentTime >= (24 - 1.0) &&
             video.currentTime <= (24 + 1.0) &&
             video.paused === true;
    }, 10000, finishSeekPhase, function () {
      // The seek is its own step with its own short code; it never rewrites
      // the already-proven first translation.
      out.seek_error = out.seek_error || 'seek_no_result';
      finishStopPhase();
    });
  }
  function finishSeekPhase() {
    out.seek_translated = true;
    finish();
    startAppearancePhase();
  }
  // APPEARANCE preview + cancel, through the SHIPPED controls only:
  // `#caption-options-btn` opens the panel (the overlays then show the PENDING
  // appearance), `#caption-size` changes it, and closing the panel again
  // CANCELS - the app resets the pending appearance from the applied one and
  // restores both overlays. Nothing is persisted: no Apply action is ever
  // taken, so the host identity cannot move.
  function startAppearancePhase() {
    phase_seq += 1;               // retire the previous poll
    optionsBtn = document.getElementById('caption-options-btn');
    sizeInput = document.getElementById('caption-size');
    if (!usable(optionsBtn) || !sizeInput) {
      out.appearance_error = 'appearance_no_ui';
      return;
    }
    out.appearance_open_clicked = true;
    optionsBtn.click();
    finish();
    waitFor(function () {
      return usable(sizeInput) && !optionsBtn.disabled;
    }, 5000, changeAppearance, function () {
      out.appearance_error = 'appearance_no_ui';
      return;
    });
  }
  function otherSize(control) {
    // A VALID OTHER value from the control's OWN min/max/step: the shipped
    // range input is min 50, max 200, step 10 and starts at 100, but the value
    // is read from the control instead of assumed, so a baseline that is
    // already at one extreme still yields a real change.
    var min = parseFloat(control.min);
    var max = parseFloat(control.max);
    var step = parseFloat(control.step);
    var value = parseFloat(control.value);
    if (!isFinite(min) || !isFinite(max) || !isFinite(step) || step <= 0 ||
        !isFinite(value)) { return null; }
    var up = value + step;
    while (up <= max + 1e-9) {
      if (Math.abs(up - value) > 1e-9) { return String(up); }
      up += step;
    }
    var down = value - step;
    while (down >= min - 1e-9) {
      if (Math.abs(down - value) > 1e-9) { return String(down); }
      down -= step;
    }
    return null;                                // a range with one value only
  }
  function changeAppearance() {
    phase_seq += 1;               // retire the previous poll
    var next = otherSize(sizeInput);
    if (next === null) {
      out.appearance_error = 'appearance_no_ui';
      fail('appearance_no_ui');
      return;
    }
    sizeInput.value = next;
    appearance_before = {caption: computedFontSize(caption),
                         translated: computedFontSize(translated)};
    if (appearance_before.caption === null ||
        appearance_before.translated === null) {
      out.appearance_error = 'appearance_no_ui';
      fail('appearance_no_ui');
      return;
    }
    if (typeof sizeInput.dispatchEvent === 'function' &&
        typeof window.Event === 'function') {
      sizeInput.dispatchEvent(new window.Event('input', {bubbles: true}));
    }
    finish();
    waitFor(function () {
      // BOTH overlays must show the new computed style immediately, and a
      // COMPLETED snapshot of THIS phase must still carry the post-seek
      // identity on all three fields with the manual pause preserved.
      return appearance_changed_both() && appearance_preview_ok();
    }, 5000, cancelAppearance, function () {
      if (appearance_identity_drifted()) {
        out.appearance_error = 'appearance_identity_mismatch';
        fail('appearance_identity_mismatch');
        return;
      }
      out.appearance_error = 'appearance_no_change';
      fail('appearance_no_change');
      return;
    });
  }
  function cancelAppearance() {
    phase_seq += 1;               // retire the previous poll
    out.appearance_changed = true;
    out.appearance_cancel_clicked = true;
    appearance_action = 'appearance_cancel';   // its OWN record/token
    optionsBtn.click();                   // closing the panel CANCELS
    finish();
    waitFor(function () {
      // Both overlays restored AND a fresh COMPLETED snapshot of this phase
      // still matching the post-seek identity with the pause preserved.
      return appearance_restored_both() && appearance_snapshot_ok();
    }, 5000, verifyAppearanceIdentity, function () {
      if (appearance_identity_drifted()) {
        out.appearance_error = 'appearance_identity_mismatch';
        fail('appearance_identity_mismatch');
        return;
      }
      out.appearance_error = 'appearance_no_restore';
      fail('appearance_no_restore');
      return;
    });
  }
  // The appearance phase is TWO DISTINCT phases with their own records and
  // their own snapshot tokens: `appearance_preview` (while the panel is open
  // and the preview is applied) and `appearance_cancel` (after the cancel
  // restores both overlays). A stale PREVIEW record can therefore never pass
  // the CANCEL: the cancel needs a response that completed AFTER it.
  var appearance_action = 'appearance_preview';
  function current_appearance_phase() { return appearance_action; }
  function appearance_preview_ok() {
    // A COMPLETED snapshot of the PREVIEW phase with the post-seek identity
    // intact on all three fields: a pending translation identity retries, a
    // drift is a real mismatch, and the manual pause must be preserved. The
    // read is (re)started here, so the check never trusts a historical flag.
    readSnapshot('appearance_preview');
    var record = phase_snapshots.appearance_preview;
    if (!record || !record.complete) { return false; }
    if (record.pending_translation) { return false; }
    return record.identity_matches_postseek && record.paused;
  }
  function appearance_snapshot_ok() {
    readSnapshot(current_appearance_phase());
    var record = phase_snapshots.appearance_cancel;
    if (!record || !record.complete) { return false; }
    if (record.pending_translation) { return false; }
    return record.identity_matches_postseek && record.paused;
  }
  function appearance_identity_drifted() {
    // A completed, non-pending snapshot of the CURRENT appearance phase that no
    // longer matches: a REAL drift. Either the preview or the cancel record is
    // checked, whichever phase is in force.
    var record = phase_snapshots[current_appearance_phase()];
    return !!record && record.complete && !record.pending_translation &&
           !record.identity_matches_postseek;
  }
  function verifyAppearanceIdentity() {
    phase_seq += 1;               // retire the previous poll
    out.appearance_restored = true;
    // The poll already proved it on a COMPLETED snapshot of this phase; the
    // verifier only latches. No earlier phase's flag is ever read here.
    if (!appearance_snapshot_ok()) {
      out.appearance_error = 'appearance_identity_mismatch';
      fail('appearance_identity_mismatch');
      return;
    }
    out.appearance_identity_ok = true;
    finish();
    startTranslationStopPhase();
  }
  function computedFontSize(element) {
    // The COMPUTED font size in px: an inline style can be overridden by the
    // host CSS (including !important), so the inline value is NOT proof. A
    // missing/NaN/non-positive size is a refusal, never a silent pass.
    if (!element || typeof window.getComputedStyle !== 'function') {
      return null;
    }
    var raw = window.getComputedStyle(element).fontSize;
    if (typeof raw !== 'string' || !/^[0-9]+(\.[0-9]+)?px$/.test(raw.trim())) {
      return null;
    }
    var px = parseFloat(raw);
    return (isFinite(px) && px > 0) ? px : null;
  }
  function fontChanged(before, after) {
    return (before !== null && after !== null && before !== after);
  }
  function appearance_changed_both() {
    var now = {caption: computedFontSize(caption),
               translated: computedFontSize(translated)};
    if (now.caption === null || now.translated === null) { return false; }
    return fontChanged(appearance_before.caption, now.caption) &&
           fontChanged(appearance_before.translated, now.translated);
  }
  function appearance_restored_both() {
    var now = {caption: computedFontSize(caption),
               translated: computedFontSize(translated)};
    if (now.caption === null || now.translated === null) { return false; }
    return now.caption === appearance_before.caption &&
           now.translated === appearance_before.translated;
  }
  // A TRANSLATION-ONLY stop through the EXISTING button: ASR keeps running,
  // the original caption stays non-empty, the translation section is disabled
  // and its DOM empty, and the identity plus the manual pause are unchanged.
  function translation_stop_snapshot_ok() {
    // A COMPLETED snapshot of the translation-stop phase, on the SHIPPED wire
    // contract: ASR stays ENABLED, the translation section is DISABLED and its
    // identity is NULL (stop_translation() resets it), the ROOT ASR identity
    // and the trusted control identity BOTH still equal the captured post-seek
    // one, and the manual pause is preserved. The cleared translation identity
    // is therefore never required to match.
    var record = phase_snapshots.translation_stop;
    if (!record || !record.complete) { return false; }
    return record.asr_enabled && record.translation_disabled &&
           record.translation_identity_null &&
           record.asr_control_matches_postseek && record.paused;
  }
  function startTranslationStopPhase() {
    phase_seq += 1;               // retire the previous poll
    if (!usable(translationBtn)) {
      out.translation_restart_error = 'translation_stop_failed';
      fail('translation_stop_failed');
      return;
    }
    out.translation_stop_clicked = true;
    translationBtn.click();
    finish();
    waitFor(function () {
      readSnapshot('translation_stop');
      return translation_stop_snapshot_ok() &&
             textOf(caption).length > 0 &&
             textOf(translated).length === 0;
    }, 8000, verifyTranslationStopIdentity, function () {
      out.translation_restart_error = 'translation_stop_failed';
      fail('translation_stop_failed');
      return;
    });
  }
  function verifyTranslationStopIdentity() {
    phase_seq += 1;               // retire the previous poll
    // Latch the stop facts from THIS phase's completed snapshot only.
    var record = phase_snapshots.translation_stop;
    out.translation_stop_analysis_enabled = record.asr_enabled === true;
    out.translation_stop_translation_disabled =
        record.translation_disabled === true;
    // A translation-only stop must never move the ASR/control identity: both
    // must still equal the captured post-seek one, the disabled translation
    // identity must be NULL (the shipped reset), and the manual pause
    // preserved. The cleared translation identity is never required to match.
    if (!record.asr_control_matches_postseek ||
        !record.translation_identity_null || video.paused !== true) {
      out.translation_restart_error = 'translation_stop_failed';
      fail('translation_stop_failed');
      return;
    }
    out.translation_stopped = true;
    finish();
    startTranslationRestartPhase();
  }
  // A single translation RESTART through the EXISTING button, awaiting a fresh
  // original AND translated DOM with the SAME strict four-field identity. No
  // ASR restart is ever performed: the ASR button is never clicked here.
  function restart_snapshot_ok() {
    // A COMPLETED snapshot of the RESTART phase: both sections enabled, ALL
    // THREE identities equal to the captured post-seek one (a pending
    // translation identity retries rather than passing), pause preserved. The
    // old DOM is never accepted: the stop phase already required it empty.
    var record = phase_snapshots.restart;
    if (!record || !record.complete) { return false; }
    if (record.pending_translation) { return false; }
    return record.asr_enabled && record.translation_enabled &&
           record.identity_matches_postseek && record.paused;
  }
  function startTranslationRestartPhase() {
    phase_seq += 1;               // retire the previous poll
    if (!usable(translationBtn)) {
      out.translation_restart_error = 'translation_restart_failed';
      fail('translation_restart_failed');
      return;
    }
    out.translation_restart_clicked = true;
    translationBtn.click();
    finish();
    waitFor(function () {
      if (textOf(translated).length > 0) { readSnapshot('restart'); }
      return restart_snapshot_ok() &&
             textOf(caption).length > 0 &&
             textOf(translated).length > 0;
    }, 12000, finishTranslationRestartPhase, function () {
      out.translation_restart_error = 'translation_restart_failed';
      fail('translation_restart_failed');
      return;
    });
  }
  function finishTranslationRestartPhase() {
    phase_seq += 1;               // retire the previous poll
    out.translation_restarted = true;
    finish();
    // The audio-isolation phase runs BEFORE the existing ASR stop, while both
    // sections are still live and both captions non-empty. It is bounded,
    // uses ONLY the shipped controls, restores everything it touched, and
    // never persists anything.
    startAudioIsolationPhase();
  }
  // AUDIO ISOLATION: prove the optional native-inference smoke never needs
  // sound. The ACTUAL muted boolean is captured from the element and in every
  // mutation the element is PAUSED strictly FIRST, so no audible audio can be
  // produced whichever way the browser starts; the original muted state and
  // level are restored BEFORE any resume, so the future EOF resume keeps the
  // element's own original behaviour (no audible A/V-sync claim is made).
  //
  // The SHIPPED controls are used exclusively: `#volume-slider` (a real range
  // input: the value is set on the control and a genuine `input` event is
  // dispatched, exactly like a user drag) and `#mute-btn` (a real click). No
  // property of the element is ever assigned directly by this probe.
  //
  // The SMOKE probe never mutes and never claims to: this phase captures the
  // element's OWN boolean instead of assuming one, so an unmuted baseline (the
  // common native case) passes exactly like a muted one.
  //
  // EVERY mutation gets its OWN completed snapshot record (audio_base,
  // audio_volume, audio_mute, audio_restore_mute, audio_restore): each
  // requires a FRESH read issued AFTER the action, all three identities
  // matching the captured post-seek one, the actual pause preserved, BOTH
  // sections enabled and both overlays non-empty. An earlier phase's flags
  // never qualify.
  //
  // The level proof is an IMMUTABLE capture taken after the volume change:
  // `audio.volume` AND the slider's own value must both equal it after EACH
  // mute click, so a mute implementation that moves either side (or only one
  // of them) fails instead of self-comparing moving values. The baseline pause
  // is STRICT before every action: an element that is not already paused is a
  // rejection, never repaired by the transport and then claimed preserved.
  function audio_snapshot_ok(phase) {
    // The read is (re)issued HERE, so the check never trusts a historical
    // flag: a phase whose own snapshot has not completed yet keeps polling.
    readSnapshot(phase);
    var record = phase_snapshots[phase];
    if (!record || !record.complete) { return false; }
    if (record.pending_translation) { return false; }
    return record.identity_matches_postseek && record.paused === true &&
           record.asr_enabled === true && record.translation_enabled === true &&
           textOf(caption).length > 0 && textOf(translated).length > 0;
  }
  function audio_identity_drifted(phase) {
    var record = phase_snapshots[phase];
    return !!record && record.complete && !record.pending_translation &&
           !record.identity_matches_postseek;
  }
  function reject_audio(code, phase) {
    out.audio_error = code;
    if (phase && audio_identity_drifted(phase)) {
      out.audio_error = 'audio_identity_mismatch';
    }
    out.error = out.audio_error;
    fail(out.audio_error);
  }
  function startAudioIsolationPhase() {
    phase_seq += 1;               // retire the previous poll
    volumeSlider = document.getElementById('volume-slider');
    muteBtn = document.getElementById('mute-btn');
    if (!usable(volumeSlider) || !usable(muteBtn)) {
      reject_audio('audio_no_ui');
      return;
    }
    // The element's OWN muted boolean: an unmuted baseline is the common
    // native case and passes exactly like a muted one. A NON-BOOLEAN value is
    // the only rejection here, and it is a type guard, never a value policy.
    if (typeof video.muted !== 'boolean') {
      reject_audio('audio_muted_not_boolean');
      return;
    }
    // The baseline is captured FROM THE ELEMENT, never assumed.
    audio_baseline = {
      volume: video.volume,
      muted: video.muted,
      slider: parseFloat(volumeSlider.value)
    };
    if (!isFinite(audio_baseline.volume) || !isFinite(audio_baseline.slider) ||
        volumeSlider.value === '' || volumeSlider.value === null ||
        volumeSlider.value === undefined) {
      reject_audio('audio_no_ui');
      return;
    }
    if (video.paused !== true) { reject_audio('audio_pause_failed'); return; }
    waitFor(function () { return audio_snapshot_ok('audio_base'); }, 6000,
            changeAudioVolume, function () {
              if (audio_identity_drifted('audio_base')) {
                reject_audio('audio_identity_mismatch', 'audio_base');
                return;
              }
              reject_audio('audio_base_snapshot_failed', 'audio_base');
            });
  }
  function audioTargetValue(control, wanted) {
    var min = parseFloat(control.min);
    var max = parseFloat(control.max);
    var step = parseFloat(control.step);
    if (!isFinite(min) || !isFinite(max) || !isFinite(step) || step <= 0) {
      return null;
    }
    // The contract's 25, snapped onto the control's OWN step grid.
    var snapped = Math.round((wanted - min) / step) * step + min;
    if (snapped < min) { snapped = min; }
    if (snapped > max) { snapped = max; }
    if (Math.abs(snapped - parseFloat(control.value)) < 1e-9) {
      snapped = parseFloat(control.value) + step;      // a real change
      if (snapped > max) { snapped = parseFloat(control.value) - step; }
    }
    if (snapped < min || snapped > max) { return null; }
    return snapped;
  }
  function changeAudioVolume() {
    phase_seq += 1;               // retire the previous poll
    var target = audioTargetValue(volumeSlider, 25);
    if (target === null) { reject_audio('audio_no_ui'); return; }
    volumeSlider.value = String(target);
    if (typeof volumeSlider.dispatchEvent === 'function' &&
        typeof window.Event === 'function') {
      volumeSlider.dispatchEvent(new window.Event('input', {bubbles: true}));
    }
    finish();
    waitFor(function () {
      // The element really moved to the control's percentage, and the control
      // shows it: an unfinished UI never passes.
      return video.paused === true &&
             Math.abs(video.volume - (target / 100)) < 1e-6 &&
             Math.abs(parseFloat(volumeSlider.value) - target) < 1e-9 &&
             audio_snapshot_ok('audio_volume');
    }, 4000, verifyAudioVolume, function () {
      reject_audio('audio_volume_unfinished', 'audio_volume');
    });
  }
  function verifyAudioVolume() {
    phase_seq += 1;               // retire the previous poll
    out.audio_slider_changed = true;
    // The IMMUTABLE level target, captured from the element and the control
    // exactly as they now stand: both sides, not one moving value.
    audio_target = {volume: video.volume, slider: parseFloat(volumeSlider.value)};
    if (!isFinite(audio_target.volume) || !isFinite(audio_target.slider)) {
      reject_audio('audio_volume_unfinished', 'audio_volume');
      return;
    }
    finish();
    toggleAudioMute();
  }
  function toggleAudioMute() {
    phase_seq += 1;               // retire the previous poll
    if (video.paused !== true) { reject_audio('audio_pause_failed'); return; }
    out.audio_mute_clicked = true;
    // FIRST click: the element's OWN opposite state. No direct assignment.
    muteBtn.click();
    finish();
    waitFor(function () {
      // The element followed the control to the opposite of the captured
      // boolean, the button mirrors the truth, and the CAPTURED level survives
      // on BOTH the element and the control.
      return video.paused === true &&
             video.muted === !audio_baseline.muted &&
             muteBtn.getAttribute('aria-pressed') ===
                 String(!audio_baseline.muted) &&
             Math.abs(video.volume - audio_target.volume) < 1e-6 &&
             Math.abs(parseFloat(volumeSlider.value) -
                      audio_target.slider) < 1e-9 &&
             audio_snapshot_ok('audio_mute');
    }, 4000, verifyAudioMute, function () {
      reject_audio('audio_mute_unfinished', 'audio_mute');
    });
  }
  function verifyAudioMute() {
    phase_seq += 1;               // retire the previous poll
    // Toggled in EITHER direction is the claim: never "unmuted".
    out.audio_mute_toggled = true;
    finish();
    restoreAudioMute();
  }
  function restoreAudioMute() {
    phase_seq += 1;               // retire the previous poll
    if (video.paused !== true) { reject_audio('audio_pause_failed'); return; }
    out.audio_restore_mute_clicked = true;
    // SECOND click: back to the element's own captured boolean.
    muteBtn.click();
    finish();
    waitFor(function () {
      // The capture is restored, the CAPTURED level survives on both sides,
      // and the RE-MUTE has its OWN fresh completed snapshot.
      return video.paused === true &&
             video.muted === audio_baseline.muted &&
             muteBtn.getAttribute('aria-pressed') ===
                 String(audio_baseline.muted) &&
             Math.abs(video.volume - audio_target.volume) < 1e-6 &&
             Math.abs(parseFloat(volumeSlider.value) -
                      audio_target.slider) < 1e-9 &&
             audio_snapshot_ok('audio_restore_mute');
    }, 4000, finishAudioLevel, function () {
      reject_audio('audio_restore_mute_failed', 'audio_restore_mute');
    });
  }
  function finishAudioLevel() {
    phase_seq += 1;               // retire the previous poll
    // The level survived BOTH mute mutations: only now is it "retained".
    out.audio_level_retained = true;
    out.audio_identity_pause_ok = true;
    finish();
    restoreAudioVolume();
  }
  function restoreAudioVolume() {
    phase_seq += 1;               // retire the previous poll
    if (video.paused !== true) { reject_audio('audio_pause_failed'); return; }
    out.audio_restore_level_clicked = true;
    volumeSlider.value = String(audio_baseline.slider);
    if (typeof volumeSlider.dispatchEvent === 'function' &&
        typeof window.Event === 'function') {
      volumeSlider.dispatchEvent(new window.Event('input', {bubbles: true}));
    }
    finish();
    waitFor(function () {
      // The baseline level is back on the element AND the control, the muted
      // state stays the captured one, and the restore has its OWN snapshot.
      return video.paused === true &&
             Math.abs(video.volume - audio_baseline.volume) < 1e-6 &&
             Math.abs(parseFloat(volumeSlider.value) -
                      audio_baseline.slider) < 1e-9 &&
             video.muted === audio_baseline.muted &&
             audio_snapshot_ok('audio_restore');
    }, 4000, finishAudioIsolationPhase, function () {
      reject_audio('audio_restore_level_failed', 'audio_restore');
    });
  }
  function finishAudioIsolationPhase() {
    phase_seq += 1;               // retire the previous poll
    out.audio_restored = true;
    finish();
    // The EOF recovery runs AFTER the audio phase, so the shipped session is
    // still live when the media really ends.
    startEofPhase();
  }
  // A bounded EOF recovery, entirely inside the same window: the EXISTING
  // slider seeks to max(duration - 2, 0) (34 s for the 36 s fixture), the
  // EXISTING transport resumes the element if it is manually paused, and the
  // REAL HTML media end is observed (`video.ended`) together with the pause
  // and the position. The same-origin snapshot is then read from the existing
  // API, and only a CONTROLLER EOF flag plus a FRESH identity (canonical,
  // agreeing, and CHANGED from the captured post-seek one - every seek is a
  // new session) is accepted - HTML end alone is never claimed as proof.
  function startEofPhase() {
    phase_seq += 1;               // retire the previous poll
    out.eof_seek_clicked = true;
    var duration = (typeof video.duration === 'number' &&
                    isFinite(video.duration)) ? video.duration : 0;
    if (duration <= 0 || !seekTo(Math.max(duration - 2, 0))) {
      out.eof_error = 'eof_seek_failed';
      fail('eof_seek_failed');
      return;
    }
    if (video.paused && usable(transport)) {
      transport.click();                        // the EXISTING transport
      finish();
    }
    finish();
    waitFor(function () {
      readSnapshot('eof');
      var record = phase_snapshots.eof;
      // The facts are collected FIRST, on every response and independently of
      // every gate, and they stay on the report when the phase fails: the
      // code always names the clause that was actually unmet.
      if (record && record.complete) {
        out.eof_html_ended = record.html_ended;
        out.eof_after_end_snapshot = record.ended_at_read;
        out.eof_asr_control_match = record.asr_control_agree;
        out.eof_translation_identity_null = record.translation_identity_null;
        out.eof_tid_agrees_with_asr = record.tid_agrees_with_asr;
        out.eof_tid_matches_24_prior = record.tid_matches_prior;
        out.eof_controller_eof = record.analysis_eof;
        out.eof_sections_enabled = record.sections_enabled;
      }
      var ended = (video.ended === true && video.paused === true &&
                   video.currentTime >= video.duration - 1.0);
      if (!ended) { return false; }
      if (!record || !record.complete) { return false; }
      // A NULL translation identity is NOT a mismatch here: the silent end
      // publishes no job, so the pending state retries instead of failing.
      // A read issued BEFORE the real end is stale, whatever its payload:
      // the EOF needs a response taken while the element had really ended.
      if (record.ended_at_read !== true) { return false; }
      // The SHIPPED snapshot carries the analysis EOF flag and the fresh
      // identity; BOTH are required, and neither is inferred from the DOM.
      if (record.analysis_eof !== true) { return false; }
      // ASR and translation stay CONFIGURED at EOF: the media ended, the
      // session did not. A host that tears either down is rejected, and the
      // failure code names the first unmet clause of the record itself.
      if (!record.asr_enabled || !record.translation_enabled) { return false; }
      // EVERY seek moves the Rust identity, so the EOF snapshot must carry a
      // FRESH ASR/control generation: all four fields canonical, the two
      // agreeing with each other, and CHANGED from the captured post-seek
      // one (a replay of it is a different session's fact).
      if (!record.asr_control_agree ||
          !identityChanged(postseek_identity, record.asr)) { return false; }
      // The SHIPPED silence contract: the translation section fans out ONLY
      // non-empty cue batches, and a new session resets its identity, so a
      // NULL translation identity at the silent end is the CORRECT "no
      // result" state. A PUBLISHED one must be canonical and match the
      // CURRENT ASR/control identity, which rejects the stale 24 s one.
      if (!record.translation_identity_null) {
        if (!canonicalIdentity(record.tid) ||
            !identityEqual(record.tid, record.asr) ||
            !identityEqual(record.tid, record.control)) { return false; }
      }
      out.eof_reached = true;
      out.eof_overlays_cleared = (textOf(caption).length === 0 &&
                                  textOf(translated).length === 0);
      out.eof_controller_eof = true;
      return out.eof_overlays_cleared && record.paused;
    }, 8000, verifyEofIdentity, function () {
      if (video.ended === true) {
        // The HTML media really ended but the CONTRACT did not: name the
        // first unmet fact, never a generic failure.
        var ended_record = phase_snapshots.eof;
        var sessions_live = !!ended_record &&
                             ended_record.asr_enabled === true &&
                             ended_record.translation_enabled === true;
        // The same identity contract as the predicate: a canonical, agreeing
        // and FRESH identity, not a replay of the post-seek one.
        var fresh_ok = !!ended_record &&
                       ended_record.asr_control_agree === true &&
                       identityChanged(postseek_identity, ended_record.asr) &&
                       (ended_record.translation_identity_null === true ||
                        identityEqual(ended_record.tid, ended_record.asr));
        out.eof_error = (!ended_record || !ended_record.analysis_eof ||
                         !sessions_live || !fresh_ok)
                        ? 'eof_identity_mismatch'
                        : (!out.eof_overlays_cleared ? 'eof_overlays_stale'
                           : 'eof_identity_mismatch');
        fail(out.eof_error);
        return;
      }
      out.eof_error = 'eof_not_reached';
      fail('eof_not_reached');
      return;
    });
  }
  function verifyEofIdentity() {
    // The EOF identity is captured here: the recovery must produce a FRESH
    // one, so it is compared against THIS snapshot, never against an earlier
    // phase.
    var record = phase_snapshots.eof;
    // The reference is the ROOT ASR identity (== the trusted control one):
    // the translation identity can legitimately be NULL at the silent end.
    eof_identity = {media: record.asr.media, epoch: record.asr.epoch,
                    revision: record.asr.revision,
                    generation: record.asr.generation};
    out.eof_identity_ok = true;
    finish();
    startRecoveryPhase();
  }
  // A bounded paused recovery: the EXISTING slider goes back to 12 s while the
  // element stays paused, both old overlays must clear, and then BOTH a fresh
  // original and a fresh translated caption must appear with a fresh
  // four-field identity matching ASR/control/translation AND differing from
  // the EOF one. The ASR session is NEVER restarted here.
  function startRecoveryPhase() {
    phase_seq += 1;               // retire the previous poll
    out.recovery_seek_clicked = true;
    if (!seekTo(12)) {
      out.recovery_error = 'recovery_seek_failed';
      fail('recovery_seek_failed');
      return;
    }
    finish();
    waitFor(function () {
      readSnapshot('recovery');
      // BOTH old overlays must clear BEFORE the fresh captions, and the clear
      // is LATCHED from the DOM itself - never from a snapshot that may still
      // be in flight, so a late response can never hide the clear.
      if (textOf(caption).length === 0 && textOf(translated).length === 0) {
        out.recovery_cleared = true;
      }
      out.recovery_paused = (video.paused === true);
      var record = phase_snapshots.recovery;
      if (!record || !record.complete) { return false; }
      if (record.pending_translation) { return false; }
      // The recovery never restarts ASR: both sections stay configured, and
      // the same identity contract as the EOF applies.
      if (!record.asr_enabled || !record.translation_enabled) { return false; }
      if (!out.recovery_cleared) { return false; }
      var agree = false;
      if (canonicalIdentity(record.tid) && canonicalIdentity(record.asr) &&
          canonicalIdentity(record.control) &&
          identityEqual(record.tid, record.asr) &&
          identityEqual(record.asr, record.control)) {
        agree = true;
      }
      var fresh = (agree && eof_identity !== null &&
                   identityChanged(eof_identity, record.tid));
      out.recovery_captions = (textOf(caption).length > 0 &&
                               textOf(translated).length > 0);
      out.recovery_identity_ok = fresh;
      // The paused element must sit AT the recovered position: the EXISTING
      // slider is the only authority for it.
      var at12 = video.currentTime >= (12 - 1.0) &&
                 video.currentTime <= (12 + 1.0);
      return out.recovery_captions && fresh && out.recovery_paused && at12;
    }, 8000, verifyRecovery, function () {
      if (!out.recovery_cleared || !out.recovery_captions) {
        out.recovery_error = 'recovery_no_captions';
        fail('recovery_no_captions');
        return;
      }
      if (!out.recovery_paused) {
        out.recovery_error = 'recovery_not_paused';
        fail('recovery_not_paused');
        return;
      }
      out.recovery_error = 'recovery_identity_mismatch';
      fail('recovery_identity_mismatch');
      return;
    });
  }
  function verifyRecovery() {
    finish();
    finishStopPhase();            // the existing, final ASR stop
  }

  function finishStopPhase() {
    phase_seq += 1;               // retire the previous poll
    // An INDEPENDENT ASR stop on the EXISTING button. The correct contract is
    // the shipped one: the ASR Start control REMAINS AVAILABLE after a stop
    // (the app re-offers it), so this must NOT demand that it disappear.
    if (usable(asrBtn)) {
      out.asr_stop_clicked = true;
      asrBtn.click();
      finish();
    }
    waitFor(function () {
      // The same-origin snapshot is the authority: analysis disabled, the
      // translation section disabled, and the manual pause preserved. Both
      // DOM overlays must be empty.
      readSnapshot('stop');
      return out.stop_analysis_disabled === true &&
             out.stop_translation_disabled === true &&
             !usable(translationBtn) &&
             textOf(caption).length === 0 &&
             textOf(translated).length === 0 &&
             video.paused === true;
    }, 10000, afterStop, function () { fail('asr_stop_timeout'); });
  }
  function afterStop() {
    phase_seq += 1;               // retire the previous poll
    out.asr_stopped = true;
    out.overlays_cleared = true;
    finish();
  }
  ensurePlaying(startASR);
  // ONE bounded timer (40 s) inside the 45 s window: a short code, always,
  // and no further read is started once it has fired.
  setTimeout(function () {
    if (done) { return; }
    done = true;
    if (!out.error) {
      if (!out.asr_clicked) { out.error = 'asr_not_available'; }
      else if (!out.asr_ready) { out.error = 'asr_not_available'; }
      else if (out.transport_stop_error) { out.error = out.transport_stop_error; }
      else if (!out.caption_original) { out.error = 'caption_timeout'; }
      else if (!out.paused_for_translation) { out.error = 'pause_timeout'; }
      else if (!out.translated_ready) {
        out.error = out.identity_ok ? 'translated_timeout'
                                    : 'identity_mismatch';
      } else if (out.seek_error) { out.error = out.seek_error; }
      else if (!out.seek_translated) { out.error = 'seek_no_result'; }
      else if (out.eof_error) { out.error = out.eof_error; }
      else if (!out.eof_reached) { out.error = 'eof_not_reached'; }
      else if (out.recovery_error) { out.error = out.recovery_error; }
      else if (!out.recovery_identity_ok) {
        out.error = 'recovery_identity_mismatch';
      }
      else if (!out.overlays_cleared) { out.error = 'asr_stop_timeout'; }
    }
    finish();
  }, 40000);
})();
"""
# The FIXED inference sampler: it reads ONLY the private inference probe var,
# exactly like the media sampler, and never caller JavaScript.
INFERENCE_READ = ("JSON.stringify(window.__tihuluInferenceProbe || null)")

# The FIXED whole-file pre-pass probe: a constant, never arbitrary caller
# JavaScript, and only reachable through `--smoke-fullfile` (which requires
# `--smoke-inference`). It drives the SHIPPED UI through its own existing
# controls - `#fullfile-btn` (the EXPLICIT pre-pass Start/Cancel control),
# the EXISTING `#stop-btn` (the transport Stop transaction) and the EXISTING
# `#play-pause-btn` - and the SHIPPED `#fullfile-status`, `#playback-status`
# and `#caption-overlay` surfaces. It realizes the frozen legacy order:
# the user-controlled whole-file pre-pass runs BEFORE playback; the transport
# Stop confirms its cancellation and its reap; an explicit restart then lets
# the REAL CPU pass complete; the completed queue is proven FULL and
# MONOTONIC on the actual host response; and only THEN does playback start.
# It writes ONLY booleans, ONE bounded count and short static codes: never a
# caption, a cue text, an identity VALUE, a model identifier, a path or a
# response body.
FULLFILE_PROBE = r"""
(function () {
  var out = {no_auto:false, clicked:false, analysis_seen:false,
             transport_stop_clicked:false, cancelled:false, reaped:false,
             stopped_at_origin:false, restarted:false, ready:false,
             cpu_real:false, cues_full:false, cue_count:0,
             timestamps_monotonic:false, playback_enabled:false,
             error:null};
  function finish() { window.__tihuluFullfileProbe = out; }
  finish();                                  // the fixed object exists FIRST
  var done = false;                          // nothing runs after the deadline
  var POLL_MS = 500;                         // bounded poll, never a busy loop
  var MAX_CUES = 4096;                       // the host's own bounded queue
  var IDENTITY_KEYS = ['media', 'epoch', 'revision', 'generation'];
  var fetch_inflight = false;                // exactly ONE request, ever
  var phase_seq = 0;                         // retires superseded wait loops
  var record = {complete:false, enabled:null, status:null, cancelled:null,
                identity:null, coverage:null, cues:[], eof:null};
  var fullfileBtn = document.getElementById('fullfile-btn');
  var stopBtn = document.getElementById('stop-btn');
  var transport = document.getElementById('play-pause-btn');
  var playbackStatus = document.getElementById('playback-status');
  var caption = document.getElementById('caption-overlay');
  var video = document.getElementById('video-player');
  if (!video || !fullfileBtn || !stopBtn || !transport) {
    out.error = 'missing_elements'; finish(); return;
  }
  function usable(el) { return !!(el && !el.hidden && !el.disabled); }
  function textOf(el) {
    return (el && el.textContent) ? String(el.textContent) : '';
  }
  function canonicalIdentity(value) {
    // All four fields, each a canonical u64 decimal compared as TEXT: a
    // missing object, a primitive, a bool, an empty value, a float or a
    // non-decimal string is NOT a canonical identity.
    if (!value || typeof value !== 'object') { return false; }
    for (var i = 0; i < IDENTITY_KEYS.length; i++) {
      var field = value[IDENTITY_KEYS[i]];
      if (typeof field !== 'string' || !/^[0-9]{1,20}$/.test(field)) {
        return false;
      }
      if (field.length === 20 && field > '18446744073709551615') {
        return false;
      }
    }
    return true;
  }
  // The ONLY same-origin read: a fixed path, a fixed header, and ONLY the
  // booleans/bound counts derived from it are ever stored - never a value, a
  // cue text, a path or a response body.
  function readSnapshot() {
    if (fetch_inflight || done) { return; }        // one in flight, ever
    fetch_inflight = true;
    fetch('/api/analysis/fullfile', {method: 'GET', cache: 'no-store',
          headers: {'X-Tihulu-Client': '1'}})
      .then(function (response) { return response.json(); })
      .then(function (data) {
        if (done) { return; }
        record.complete = !!(data && data.ok === true);
        record.enabled = (data && data.enabled === true);
        record.status = (data && typeof data.status === 'string')
                        ? data.status : null;
        record.cancelled = (data && data.cancelled === true);
        record.identity = data ? data.identity : null;
        record.coverage = data ? data.coverage : null;
        record.cues = (data && Array.isArray(data.cues))
                      ? data.cues.slice(0, MAX_CUES) : [];
        record.eof = (data && data.eof === true);
        finish();
      })
      .catch(function () { finish(); })   // a transport failure stays pending
      .then(function () { fetch_inflight = false; });
  }
  // ONE bounded poll per step: it always ends, and never runs after the
  // module-level deadline has written its verdict.
  function waitFor(predicate, cap_ms, onOk, onFail) {
    var waited = 0;
    var seq = phase_seq;                      // this poll belongs to one step
    function tick() {
      if (done || seq !== phase_seq) { return; }
      if (predicate()) { onOk(); return; }
      waited += POLL_MS;
      if (waited >= cap_ms) { onFail(); return; }
      setTimeout(tick, POLL_MS);
    }
    tick();
  }
  function fail(code) { out.error = code; done = true; finish(); }
  function cuesMonotonic(cues) {
    // REAL timestamps only: every interval positive, every start at or after
    // the previous end, in arrival order. A gapped or reordered queue fails.
    var previousEnd = null;
    for (var i = 0; i < cues.length; i++) {
      var cue = cues[i];
      if (!cue || typeof cue !== 'object') { return false; }
      var start = Number(cue.start_ms);
      var end = Number(cue.end_ms);
      if (!isFinite(start) || !isFinite(end) || start >= end) { return false; }
      if (previousEnd !== null && start < previousEnd) { return false; }
      previousEnd = end;
    }
    return true;
  }
  function stepNoAuto() {
    // BEFORE any click the separate full-file snapshot must report NO pass:
    // nothing in the shipped UI ever started one implicitly.
    waitFor(function () {
      readSnapshot();
      return record.complete;
    }, 10000, function () {
      out.no_auto = (record.enabled === false &&
                     (record.status === 'idle' ||
                      record.status === 'unavailable'));
      if (!out.no_auto) { fail('fullfile_auto_started'); return; }
      stepStart();
    }, function () { fail('fullfile_no_snapshot'); });
  }
  function stepStart() {
    phase_seq += 1;               // retire the previous poll
    if (!usable(fullfileBtn)) { fail('fullfile_not_offered'); return; }
    if (textOf(fullfileBtn).trim() !== 'Full-file SRT') {
      fail('fullfile_label'); return;
    }
    out.clicked = true;
    fullfileBtn.click();          // the EXPLICIT user start, once
    finish();
    waitFor(function () {
      readSnapshot();
      return record.complete && record.enabled === true &&
             record.status === 'analyzing';
    }, 90000, stepTransportStop, function () {
      if (record.status === 'error') { fail('fullfile_start_rejected'); }
      else if (record.status === 'cancelled') { fail('fullfile_cancelled_again'); }
      else { fail('fullfile_not_analyzing'); }
    });
  }
  function stepTransportStop() {
    // The user-facing TRANSPORT STOP, on the LIVE pre-pass: the existing
    // transaction must cancel AND reap the pass in one step. Nothing here
    // pokes the element: the click goes through the EXISTING #stop-btn, and
    // the app's own handler performs the pause, the rewind and the cancel.
    phase_seq += 1;               // retire the previous poll
    out.analysis_seen = true;     // the CPU pass really started analysing
    if (!usable(stopBtn)) { fail('fullfile_stop_missing'); return; }
    out.transport_stop_clicked = true;
    stopBtn.click();
    finish();
    waitFor(function () {
      readSnapshot();
      if (record.cancelled === true || record.status === 'cancelled' ||
          (record.status === 'idle' && record.enabled === false)) {
        out.cancelled = true;
      }
      out.stopped_at_origin = (video.paused === true &&
          typeof video.currentTime === 'number' &&
          isFinite(video.currentTime) && Math.abs(video.currentTime) < 0.5);
      if (out.cancelled && usable(fullfileBtn) &&
          textOf(fullfileBtn).trim() === 'Full-file SRT') {
        out.reaped = true;
      }
      return out.cancelled && out.stopped_at_origin && out.reaped &&
             textOf(playbackStatus).trim() === 'Stopped';
    }, 20000, stepRestart, function () {
      if (!out.cancelled) { fail('fullfile_cancel_failed'); }
      else if (!out.stopped_at_origin) { fail('fullfile_stop_not_at_origin'); }
      else if (textOf(playbackStatus).trim() !== 'Stopped') {
        fail('fullfile_stop_status');
      } else { fail('fullfile_not_reaped'); }
    });
  }
  function stepRestart() {
    // An EXPLICIT restart: the same control, the same bounded wait, and only
    // the HOST's own completed snapshot may claim the pass finished.
    phase_seq += 1;               // retire the previous poll
    if (!usable(fullfileBtn)) { fail('fullfile_not_offered'); return; }
    out.restarted = true;
    fullfileBtn.click();
    finish();
    waitFor(function () {
      readSnapshot();
      return record.complete && record.enabled === false &&
             record.status === 'ready' && record.eof === true;
    }, 180000, verifyComplete, function () {
      if (record.status === 'error') { fail('fullfile_failed'); }
      else if (record.status === 'cancelled') { fail('fullfile_cancelled_again'); }
      else { fail('fullfile_ready_timeout'); }
    });
  }
  function verifyComplete() {
    phase_seq += 1;               // retire the previous poll
    out.ready = true;
    // The REAL host pass owns a canonical four-field identity: the CPU ASR
    // result is the host's own, never a client-side construction.
    out.cpu_real = canonicalIdentity(record.identity);
    if (!out.cpu_real) { fail('fullfile_identity_invalid'); return; }
    out.cue_count = record.cues.length;
    var duration = (typeof video.duration === 'number' &&
                    isFinite(video.duration)) ? video.duration : 0;
    var endMs = NaN;
    if (record.coverage && typeof record.coverage.end_ms === 'string') {
      endMs = Number(record.coverage.end_ms);
    }
    out.cues_full = (out.cue_count > 0 && isFinite(endMs) && duration > 0 &&
                     endMs >= (duration - 2) * 1000);
    if (!out.cues_full) {
      fail(out.cue_count === 0 ? 'fullfile_no_cues'
                               : 'fullfile_coverage_short');
      return;
    }
    out.timestamps_monotonic = cuesMonotonic(record.cues);
    if (!out.timestamps_monotonic) {
      fail('fullfile_timestamps_unordered'); return;
    }
    // THEN playback is enabled: the complete SRT exists, so the file may
    // play with it. The EXISTING transport is the only path, and the element
    // is paused again afterwards for the native run that follows.
    if (video.paused !== true) { finish(); return; }
    if (!usable(transport)) { fail('fullfile_transport_unavailable'); return; }
    transport.click();
    finish();
    waitFor(function () { return video.paused === false; }, 8000,
            function () {
              out.playback_enabled = true;
              finish();
              transport.click();
              waitFor(function () { return video.paused === true; }, 8000,
                      function () { finish(); }, function () { finish(); });
            }, function () { fail('fullfile_playback_blocked'); });
  }
  stepNoAuto();
  // ONE bounded timer (235 s) inside the pre-pass window: a short code,
  // always, and no further read is started once it has fired.
  setTimeout(function () {
    if (done) { return; }
    done = true;
    if (!out.error) {
      if (!out.no_auto) { out.error = 'fullfile_auto_started'; }
      else if (!out.clicked) { out.error = 'fullfile_not_offered'; }
      else if (!out.analysis_seen) { out.error = 'fullfile_not_analyzing'; }
      else if (!out.cancelled) { out.error = 'fullfile_cancel_failed'; }
      else if (!out.reaped) { out.error = 'fullfile_not_reaped'; }
      else if (!out.restarted) { out.error = 'fullfile_start_rejected'; }
      else if (!out.ready) { out.error = 'fullfile_ready_timeout'; }
      else if (!out.cpu_real) { out.error = 'fullfile_identity_invalid'; }
      else if (!out.cues_full) { out.error = 'fullfile_no_cues'; }
      else if (!out.timestamps_monotonic) {
        out.error = 'fullfile_timestamps_unordered';
      }
      else if (!out.playback_enabled) { out.error = 'fullfile_playback_blocked'; }
    }
    finish();
  }, 310000);
})();
"""
# The FIXED whole-file sampler: it reads ONLY the private full-file probe var,
# exactly like the other samplers, and never caller JavaScript.
FULLFILE_READ = ("JSON.stringify(window.__tihuluFullfileProbe || null)")

# The FIXED SRT-export acceptance probe: a constant, never arbitrary caller
# JavaScript, and only reachable through `--smoke-export` (which requires
# `--smoke-fullfile`, i.e. a real completed pre-pass whose cue queue is
# non-empty). It runs AFTER the pre-pass reports READY and drives the SHIPPED
# UI through its own EXISTING controls only - `#export-srt-btn` and the MKV
# remux opt-in `#export-mkv-remux` when (and only when) the shipped surface
# offers it. It installs exactly ONE bounded recorder around the export's own
# primitives (document.createElement for 'a', URL.createObjectURL,
# URL.revokeObjectURL, Blob, fetch, XMLHttpRequest, showSaveFilePicker), reads
# back a bounded fact set, and REMOVES every wrapper again. Nothing is
# injected, nothing is evaluated, no cue text, no blob byte, no path and no
# reason text is ever stored: the published object carries booleans and ONE
# bounded count only.
EXPORT_PROBE = r"""
(function () {
  var out = {button_offered:false, clicked:false, anchor_created:false,
             href_blob:false, filename_bounded:false, url_created:false,
             url_revoked:false, blob_bounded:false, cue_count:0,
             cues_monotonic:false, no_file_written:false,
             remux_offered:false, remux_default_off:false,
             remux_on_disabled:false, remux_reason_present:false,
             error:null};
  function finish() { window.__tihuluExportProbe = out; }
  finish();                                  // the fixed object exists FIRST
  var done = false;                          // nothing runs after the deadline
  var POLL_MS = 250;                         // bounded poll, never a busy loop
  var MAX_BYTES = 16777216;                  // the client's own queue ceiling
  var MAX_HREF = 512;                        // a bounded href read
  var MAX_FILENAME = 64;                     // a bounded download name
  var MAX_CUES = 4096;                       // the shipped client bound
  var MAX_REASON = 200;                      // a bounded honest reason
  var phase_seq = 0;                         // retires superseded wait loops
  var btn = document.getElementById('export-srt-btn');
  var status = document.getElementById('export-srt-status');
  var remux = document.getElementById('export-mkv-remux');
  var recorder = null;                       // the ONE bounded recorder
  // The shipped control is added ASYNCHRONOUSLY (the same bridge-client
  // discovery the smoke probe waits for), so nothing is refused early: the
  // bounded wait below is the only judge of "offered".
  function usable(el) { return !!(el && !el.hidden && !el.disabled); }
  function textOf(el) {
    return (el && el.textContent) ? String(el.textContent) : '';
  }
  function reasonText(el) {
    // The HONEST reason is only ever measured: a bounded non-empty value from
    // the control's own attributes, or the shipped status line beside it. The
    // text itself is never stored and never reported.
    if (!el) { return ''; }
    if (typeof el.getAttribute === 'function') {
      var keys = ['title', 'aria-description', 'aria-label'];
      for (var i = 0; i < keys.length; i++) {
        var value = el.getAttribute(keys[i]);
        if (typeof value === 'string' && value.trim() !== '') {
          return value.slice(0, MAX_REASON);
        }
      }
    }
    if (el === remux) { return textOf(status).trim().slice(0, MAX_REASON); }
    return '';
  }
  function parseSrt(text) {
    // A bounded SRT read: at most MAX_CUES blocks, and ONLY order facts are
    // kept. A cue text is never stored, never compared, never reported.
    var blocks = String(text).replace(/\r\n?/g, '\n').split('\n\n');
    var count = 0;
    var previousEnd = -1;
    var unordered = false;
    var arrow = false;
    for (var i = 0; i < blocks.length && count <= MAX_CUES; i++) {
      var lines = blocks[i].split('\n');
      while (lines.length && lines[0].trim() === '') { lines.shift(); }
      if (!lines.length) { continue; }
      var timing = /^(\d{2,}):(\d{2}):(\d{2})[,.](\d{1,3}) --> (\d{2,}):(\d{2}):(\d{2})[,.](\d{1,3})$/
                   .exec((lines[1] || '').trim());
      if (!/^[0-9]+$/.test(lines[0].trim()) || !timing) { continue; }
      var start = (+timing[1]) * 3600000 + (+timing[2]) * 60000 +
                  (+timing[3]) * 1000 + (+timing[4]);
      var end = (+timing[5]) * 3600000 + (+timing[6]) * 60000 +
                (+timing[7]) * 1000 + (+timing[8]);
      for (var t = 2; t < lines.length; t++) {
        // The serializer escapes an embedded arrow, so ONLY the timing line
        // may carry one: a cue text that forges block structure is a defect.
        if (lines[t].indexOf('-->') >= 0) { arrow = true; }
      }
      if (!(start < end)) { continue; }       // a malformed block exports none
      if (previousEnd >= 0 && start < previousEnd) { unordered = true; }
      previousEnd = end;
      count += 1;
    }
    return {count: count, monotonic: (count > 0 && !unordered),
            arrow: arrow};
  }
  function installRecorder() {
    // ONE bounded recorder set: every wrapper DELEGATES to the real one, so
    // the shipped export runs exactly as it always does. Removed again by
    // teardown(), and never installed twice.
    var record = {anchors: 0, anchor: null, anchorClicks: 0, urls: [],
                  revoked: [], blob: null, blobText: null, fetches: 0,
                  wires: 0, savers: 0};
    record.restore = function () {
      document.createElement = record.realCreate;
      if (record.realCreateURL) { URL.createObjectURL = record.realCreateURL; }
      if (record.realRevokeURL) { URL.revokeObjectURL = record.realRevokeURL; }
      if (record.realBlob) { window.Blob = record.realBlob; }
      if (record.realFetch) { window.fetch = record.realFetch; }
      if (record.realXhr) { window.XMLHttpRequest = record.realXhr; }
      if (record.realSaver) { window.showSaveFilePicker = record.realSaver; }
    };
    record.realCreate = document.createElement;
    document.createElement = function (tag) {
      var el = record.realCreate.apply(document, arguments);
      if (String(tag).toLowerCase() === 'a') {
        record.anchors += 1;
        if (record.anchor === null) { record.anchor = el; }
        var realClick = el.click;
        el.click = function () {
          record.anchorClicks += 1;
          return realClick.apply(el, arguments);
        };
      }
      return el;
    };
    record.realCreateURL = (typeof URL !== 'undefined' &&
                            typeof URL.createObjectURL === 'function')
                           ? URL.createObjectURL : null;
    record.realRevokeURL = (typeof URL !== 'undefined' &&
                            typeof URL.revokeObjectURL === 'function')
                           ? URL.revokeObjectURL : null;
    if (record.realCreateURL) {
      URL.createObjectURL = function (blob) {
        var url = record.realCreateURL.call(URL, blob);
        if (typeof url === 'string') { record.urls.push(url); }
        return url;
      };
    }
    if (record.realRevokeURL) {
      URL.revokeObjectURL = function (url) {
        if (typeof url === 'string') { record.revoked.push(url); }
        return record.realRevokeURL.call(URL, url);
      };
    }
    record.realBlob = (typeof window.Blob === 'function') ? window.Blob : null;
    if (record.realBlob) {
      var RealBlob = record.realBlob;
      var WrappedBlob = function (parts, options) {
        var blob = new RealBlob(parts, options);
        if (record.blob === null) {
          record.blob = blob;
          // The exported bytes are inspected ONLY within the blob's own size
          // bound, and only to count blocks and check their order.
          if (parts && parts.length === 1 && typeof parts[0] === 'string' &&
              parts[0].length <= MAX_BYTES) {
            record.blobText = parts[0];
          }
        }
        return blob;
      };
      WrappedBlob.prototype = RealBlob.prototype;
      window.Blob = WrappedBlob;
    }
    record.realFetch = (typeof window.fetch === 'function') ? window.fetch
                                                            : null;
    if (record.realFetch) {
      window.fetch = function () {
        record.fetches += 1;
        return record.realFetch.apply(window, arguments);
      };
    }
    record.realXhr = (typeof window.XMLHttpRequest === 'function')
                     ? window.XMLHttpRequest : null;
    if (record.realXhr) {
      var RealXhr = record.realXhr;
      var WrappedXhr = function () {
        record.wires += 1;
        return new RealXhr();
      };
      WrappedXhr.prototype = RealXhr.prototype;
      window.XMLHttpRequest = WrappedXhr;
    }
    record.realSaver = (typeof window.showSaveFilePicker === 'function')
                       ? window.showSaveFilePicker : null;
    if (record.realSaver) {
      window.showSaveFilePicker = function () {
        record.savers += 1;
        return record.realSaver.apply(window, arguments);
      };
    }
    return record;
  }
  function teardown() {
    // No wrapper survives the verdict: the page keeps its own primitives.
    if (recorder !== null) { recorder.restore(); recorder = null; }
  }
  function waitFor(predicate, cap_ms, onOk, onFail) {
    var waited = 0;
    var seq = phase_seq;                      // this poll belongs to one step
    function tick() {
      if (done || seq !== phase_seq) { return; }
      if (predicate()) { onOk(); return; }
      waited += POLL_MS;
      if (waited >= cap_ms) { onFail(); return; }
      setTimeout(tick, POLL_MS);
    }
    tick();
  }
  function fail(code) { out.error = code; done = true; teardown(); finish(); }
  function stepOffer() {
    // The shipped control appears only when configured media AND a READY,
    // non-empty pre-pass exist: it is never merely enabled early.
    waitFor(function () {
      var found = document.getElementById('export-srt-btn');
      if (found) { btn = found; }
      if (usable(btn)) { out.button_offered = true; }
      return out.button_offered;
    }, 8000, stepRemux, function () { fail('export_not_offered'); });
  }
  function stepRemux() {
    phase_seq += 1;               // retire the previous poll
    var found = document.getElementById('export-mkv-remux');
    if (found) { remux = found; }
    if (!remux) {
      // The option is NOT offered by the shipped surface, and the report says
      // so plainly: no silent remux, no fabricated route. A page that DOES
      // offer it is held to the full contract below.
      out.remux_offered = false;
      finish();
      stepClick();
      return;
    }
    out.remux_offered = true;
    out.remux_default_off = (remux.checked === false);
    if (!out.remux_default_off) { fail('export_remux_default_on'); return; }
    // The owner's EXPLICIT opt-in: the probe turns it ON and demands the
    // honest refusal - disabled, with a bounded non-empty reason, never
    // silent, because there is NO server route for a container remux.
    remux.checked = true;
    if (typeof remux.dispatchEvent === 'function' &&
        typeof window.Event === 'function') {
      remux.dispatchEvent(new window.Event('change', {bubbles: true}));
    }
    finish();
    waitFor(function () {
      out.remux_on_disabled = (remux.disabled === true ||
          (typeof remux.getAttribute === 'function' &&
           remux.getAttribute('aria-disabled') === 'true'));
      out.remux_reason_present = (reasonText(remux) !== '');
      return out.remux_on_disabled && out.remux_reason_present;
    }, 8000, stepRestoreRemux, function () {
      if (!out.remux_on_disabled) { fail('export_remux_not_disabled'); return; }
      fail('export_remux_silent');
    });
  }
  function stepRestoreRemux() {
    phase_seq += 1;               // retire the previous poll
    // Restore exactly what the probe touched: the opt-in goes back OFF. No
    // route is ever requested and nothing is persisted.
    remux.checked = false;
    if (typeof remux.dispatchEvent === 'function' &&
        typeof window.Event === 'function') {
      remux.dispatchEvent(new window.Event('change', {bubbles: true}));
    }
    finish();
    stepClick();
  }
  function stepClick() {
    phase_seq += 1;               // retire the previous poll
    recorder = installRecorder();
    out.clicked = true;
    btn.click();                  // the EXPLICIT owner export, once
    finish();
    waitFor(function () { return recorder.anchor !== null; }, 8000,
            function () { verify(recorder); },
            function () { fail('export_no_anchor'); });
  }
  function verify(record) {
    phase_seq += 1;               // retire the previous poll
    out.anchor_created = (record.anchors === 1);
    if (!out.anchor_created) { fail('export_no_anchor'); return; }
    var anchor = record.anchor;
    var href = (anchor && typeof anchor.href === 'string') ? anchor.href : '';
    out.href_blob = (href.indexOf('blob:') === 0 &&
                     href.length > 5 && href.length <= MAX_HREF);
    if (!out.href_blob) { fail('export_href_not_blob'); return; }
    var name = (anchor && typeof anchor.download === 'string')
               ? anchor.download : '';
    out.filename_bounded = (name.length > 0 && name.length <= MAX_FILENAME &&
                            name.indexOf('/') < 0 && name.indexOf('\\') < 0 &&
                            name.indexOf('..') < 0);
    if (!out.filename_bounded) { fail('export_filename_unbounded'); return; }
    out.url_created = (record.urls.length === 1);
    if (!out.url_created) { fail('export_url_not_created'); return; }
    out.url_revoked = (record.revoked.length === 1 &&
                       record.revoked[0] === record.urls[0]);
    if (!out.url_revoked) { fail('export_url_not_revoked'); return; }
    var blob = record.blob;
    var size = (blob && typeof blob.size === 'number') ? blob.size : NaN;
    var type = (blob && typeof blob.type === 'string') ? blob.type : '';
    out.blob_bounded = (blob !== null && isFinite(size) && size > 0 &&
                        size <= MAX_BYTES && type.length > 0 &&
                        type.length <= 64 && type.indexOf('text/') === 0 &&
                        record.blobText !== null);
    if (!out.blob_bounded) { fail('export_blob_unbounded'); return; }
    var parsed = parseSrt(record.blobText);
    out.cue_count = parsed.count;
    out.cues_monotonic = parsed.monotonic;
    if (parsed.arrow) { fail('export_cue_arrow'); return; }
    if (out.cue_count === 0) { fail('export_no_cues'); return; }
    if (!out.cues_monotonic) { fail('export_cues_unordered'); return; }
    // The export wrote NO local path of its own, requested NO save picker and
    // sent NO request: the in-memory blob anchor is its whole effect. The
    // destination the OWNER later confirms in the browser dialog is outside a
    // headless probe's observation, and that limit is stated, never papered
    // over.
    out.no_file_written = (record.fetches === 0 && record.wires === 0 &&
                           record.savers === 0);
    if (!out.no_file_written) { fail('export_networked'); return; }
    done = true;
    teardown();
    finish();
  }
  stepOffer();
  // ONE bounded timer (26 s) inside the export window: a short code, always,
  // and no further read is started once it has fired.
  setTimeout(function () {
    if (done) { return; }
    done = true;
    if (!out.error) {
      if (!out.button_offered) { out.error = 'export_not_offered'; }
      else if (!out.anchor_created) { out.error = 'export_no_anchor'; }
      else if (!out.href_blob) { out.error = 'export_href_not_blob'; }
      else if (!out.filename_bounded) {
        out.error = 'export_filename_unbounded';
      }
      else if (!out.url_created) { out.error = 'export_url_not_created'; }
      else if (!out.url_revoked) { out.error = 'export_url_not_revoked'; }
      else if (!out.blob_bounded) { out.error = 'export_blob_unbounded'; }
      else if (out.cue_count === 0) { out.error = 'export_no_cues'; }
      else if (!out.cues_monotonic) { out.error = 'export_cues_unordered'; }
      else if (!out.no_file_written) { out.error = 'export_networked'; }
      else if (out.remux_offered && !out.remux_default_off) {
        out.error = 'export_remux_default_on';
      }
      else if (out.remux_offered && !out.remux_on_disabled) {
        out.error = 'export_remux_not_disabled';
      }
      else if (out.remux_offered && !out.remux_reason_present) {
        out.error = 'export_remux_silent';
      }
      else { out.error = 'export_timeout'; }
    }
    teardown();
    finish();
  }, 26000);
})();
"""
# The FIXED export sampler: it reads ONLY the private export probe var,
# exactly like the other samplers, and never caller JavaScript.
EXPORT_READ = ("JSON.stringify(window.__tihuluExportProbe || null)")


def _initial_export_report() -> Dict[str, Any]:
    """The nested SRT-export acceptance report, with its own fixed key set.

    Every fact starts unproven, so a probe that never reaches a step can never
    look complete, and the success gate can never pass on a default.
    """
    report: Dict[str, Any] = {key: False for key in EXPORT_REPORT_KEYS}
    report["cue_count"] = 0
    report["error"] = None
    return report


def _apply_export(target: Dict[str, Any], raw) -> None:
    """Apply the FIXED SRT-export probe result, and nothing else.

    Booleans, ONE bounded count (0..4096) and an allowlisted short code. A cue
    text, a blob byte, a download path, an honest-reason text, a model
    identifier, a URL or a response body can never reach the report.
    """
    if not raw:
        return
    try:
        probe = json.loads(raw)
    except ValueError:
        return
    if not isinstance(probe, dict):
        return
    for key in EXPORT_REPORT_KEYS:
        if key in ("error", "cue_count"):
            continue
        target[key] = probe.get(key) is True
    target["cue_count"] = _bounded_int(probe.get("cue_count"), 0, 4096)
    error = probe.get("error")
    target["error"] = error if error in EXPORT_ERRORS else None


def _bounded_int(value: Any, low: int, high: int) -> int:
    """A NUMERIC probe field only: no bool, no float, no string, no object."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    number = int(value)
    if number != value or not low <= number <= high:
        return 0
    return number


def _fail(code: str) -> int:
    print(json.dumps({"ok": False, "error": code}))
    return 2


def _owned_temp_root() -> str:
    if os.path.isdir(PREFERRED_TEMP_ROOT) and os.access(PREFERRED_TEMP_ROOT,
                                                         os.W_OK):
        return tempfile.mkdtemp(prefix="tihulu-qt-spike-",
                                dir=PREFERRED_TEMP_ROOT)
    return tempfile.mkdtemp(prefix="tihulu-qt-spike-")


def _load_acceptance():
    """Import the hardened owned-lifecycle helper (no implementation copy)."""
    import importlib.util
    name = "tihulu_acceptance"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, str(ACCEPTANCE_PATH))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qt-spike",
        description="Linux-only Qt WebEngine feasibility spike (not a shell).")
    parser.add_argument("--python", required=True,
                        help="interpreter that runs the shipped host server")
    parser.add_argument("--bridge", required=True,
                        help="explicit local tihulu-playback-bridge binary")
    parser.add_argument("--media", required=True,
                        help="operator-generated local fixture media file")
    parser.add_argument("--smoke", action="store_true",
                        help="run the fixed internal media probe after load")
    parser.add_argument("--inference-config", metavar="PATH", default=None,
                        help="optional explicit JSON file (<= 16 KiB, strict "
                             "keys) describing the host's optional native "
                             "analysis/translation CLI flags; no default, no "
                             "discovery, no model download")
    parser.add_argument("--smoke-inference", action="store_true",
                        help="run the fixed native ASR + Argos translation "
                             "probe after the media probe (requires "
                             "--inference-config and --smoke; bounded 45 s)")
    parser.add_argument("--smoke-fullfile", action="store_true",
                        help="run the fixed whole-file captions pre-pass "
                             "probe BETWEEN the media probe and the native "
                             "phase (requires --smoke-inference; bounded "
                             "240 s): the explicit user-controlled pass, its "
                             "transport-stop cancellation and reap, the real "
                             "CPU completion with full monotonic cues, then "
                             "playback enabled")
    parser.add_argument("--smoke-export", action="store_true",
                        help="run the fixed SRT-export acceptance probe "
                             "AFTER the whole-file pre-pass reports READY "
                             "(requires --smoke-fullfile; bounded 40 s): the "
                             "explicit owner export through the EXISTING "
                             "#export-srt-btn, its in-memory blob anchor, the "
                             "bounded .srt download name, the object-URL "
                             "revoke, and the MKV remux opt-in contract")
    parser.add_argument("--duration-s", type=float, default=DEFAULT_DURATION_S,
                        help="bounded window lifetime (default 15, max 30; "
                             "max 45 with --smoke-inference)")
    parser.add_argument("--metrics-fd", type=int, default=None, metavar="N",
                        help="optional inherited POSIX PIPE descriptor for "
                             "one-line JSON timing facts (>=3, FIFO only); "
                             "absent means nothing is emitted")
    return parser


class _DuplicateKey(ValueError):
    """A repeated JSON key is refused, never silently last-wins."""


def _no_duplicate_keys(pairs):
    seen = set()
    for key, _value in pairs:
        if key in seen:
            raise _DuplicateKey(key)
        seen.add(key)
    return dict(pairs)


def load_inference_config(path: str) -> Tuple[Optional[Dict[str, str]], Optional[str]]:
    """Read and STRICTLY validate the optional inference JSON file.

    Fail-closed: a wrong key, a wrong type, a missing model, a non-executable
    interpreter or a dangling path is a short code. Only local file METADATA is
    inspected (stat + permission bit): no model, package or caption content is
    ever read, listed or hashed, and no path ever appears in a code or a log.
    """
    if not isinstance(path, str) or not path or len(path) > INFERENCE_CONFIG_MAX_PATH:
        return None, "bad_inference_config_path"
    try:
        info = os.stat(path)
    except OSError:
        return None, "inference_unreadable"
    import stat as stat_module
    if not stat_module.S_ISREG(info.st_mode):
        return None, "inference_unreadable"
    if info.st_size > INFERENCE_CONFIG_MAX_BYTES:
        return None, "inference_too_large"
    try:
        with open(path, "rb") as handle:
            payload = handle.read(INFERENCE_CONFIG_MAX_BYTES + 1)
    except OSError:
        return None, "inference_unreadable"
    if len(payload) > INFERENCE_CONFIG_MAX_BYTES:
        return None, "inference_too_large"
    try:
        raw = payload.decode("utf-8")
    except UnicodeDecodeError:
        return None, "inference_not_json"
    try:
        data = json.loads(raw,
                          object_pairs_hook=_no_duplicate_keys)
    except _DuplicateKey:
        return None, "inference_duplicate_key"
    except ValueError:
        return None, "inference_not_json"
    if not isinstance(data, dict):
        return None, "inference_not_object"
    if set(data) - INFERENCE_CONFIG_KEYS:
        return None, "inference_unknown_key"
    if not set(data) & set(INFERENCE_ANALYSIS_KEYS):
        # An analysis section is mandatory: translation consumes ASR cues.
        return None, "inference_no_analysis"

    def _text(key: str) -> Optional[str]:
        value = data.get(key)
        if not isinstance(value, str) or not value:
            return "inference_not_text"
        if len(value) > INFERENCE_CONFIG_MAX_PATH or "://" in value:
            return "inference_path"
        if "\x00" in value:
            return "inference_path"
        return None

    for key in INFERENCE_CONFIG_KEYS:
        if key in data:
            error = _text(key)
            if error:
                return None, error
    if "backend" not in data:
        return None, "inference_no_backend"
    backend = data["backend"]
    if backend not in INFERENCE_BACKENDS:
        return None, "inference_backend"
    if "device" not in data:
        return None, "inference_no_device"
    device = data["device"]
    if device not in INFERENCE_DEVICES:
        return None, "inference_device"
    if "model" not in data:
        return None, "inference_no_model"
    model = data["model"]
    try:
        if backend == "whisper-cpp":
            if not os.path.isfile(model) or not os.access(model, os.R_OK):
                return None, "inference_model"
        elif not os.path.isdir(model):
            return None, "inference_model"
    except OSError:
        return None, "inference_model"
    # Interpreters and native CLIs must be existing, executable regular files.
    if backend == "whisper-cpp" and "whisper_cli" not in data:
        # The native CLI cannot be discovered or derived: it is explicit.
        return None, "inference_no_whisper_cli"
    for key in ("python", "whisper_cli", "ffmpeg", "translation_python"):
        if key not in data:
            continue
        value = data[key]
        try:
            if not os.path.isfile(value):
                return None, "inference_executable"
            if os.name == "posix" and not os.access(value, os.X_OK):
                return None, "inference_executable"
        except OSError:
            return None, "inference_executable"
    if "package_dir" in data and not os.path.isdir(data["package_dir"]):
        return None, "inference_package"
    for key in ("source", "target"):
        if key in data and not re.fullmatch(INFERENCE_LANGUAGE, data[key]):
            return None, "inference_language"
    if {"source", "target"} <= set(data) and data["source"] == data["target"]:
        # A no-op pair is refused even though the host would reject it later.
        return None, "inference_language"
    supplied = [key for key in INFERENCE_TRANSLATION_KEYS if key in data]
    if supplied and len(supplied) != len(INFERENCE_TRANSLATION_KEYS):
        return None, "inference_translation"
    return {key: data[key] for key in INFERENCE_CONFIG_KEYS if key in data}, None


def build_inference_flags(config: Optional[Dict[str, str]]) -> List[str]:
    """The config keys as the EXISTING host flags, in a fixed order.

    Only `INFERENCE_FLAG_MAP` names are ever emitted: no port, bridge, media
    or arbitrary argv element can be produced here.
    """
    if not config:
        return []
    flags: List[str] = []
    for key in ("model", "backend", "python", "whisper_cli", "ffmpeg",
                "device", "translation_python", "package_dir",
                "source", "target"):
        if key in config:
            flags.append(INFERENCE_FLAG_MAP[key])
            flags.append(config[key])
    return flags


def validate_args(args: argparse.Namespace) -> Optional[str]:
    # The optional metrics descriptor is validated by SHAPE only: the FIFO and
    # non-blocking checks happen in open_metrics_sink, still before Qt.
    fd = getattr(args, "metrics_fd", None)
    if fd is not None:
        if isinstance(fd, bool) or not isinstance(fd, int) or fd < METRICS_FD_MIN:
            return "metrics_bad_fd"
    if not isinstance(args.python, str) or not args.python:
        return "bad_python"
    if not os.path.isfile(args.python):
        return "bad_python"
    if not isinstance(args.bridge, str) or not args.bridge:
        return "bad_bridge"
    if not os.path.isfile(args.bridge):
        return "bad_bridge"
    if os.name == "posix" and not os.access(args.bridge, os.X_OK):
        return "bad_bridge"          # the spike is Linux-only: it must exec
    if not isinstance(args.media, str) or not args.media:
        return "bad_media"
    if len(args.media) > 1024 or "://" in args.media:
        return "bad_media"
    if not os.path.isfile(args.media):
        return "bad_media"
    # The optional inference configuration is validated BEFORE anything else
    # runs: an invalid file is a short code, never a partial host launch.
    inference = None
    if args.inference_config:
        inference, error = load_inference_config(args.inference_config)
        if error:
            return error
    if args.smoke_inference:
        # Fail-closed: the native path needs its explicit configuration, the
        # media probe that precedes it, and the translation section that the
        # code is meant to prove.
        if not inference:
            return "inference_config_required"
        if not args.smoke:
            return "inference_needs_smoke"
        if not {"translation_python", "package_dir", "source",
                "target"} <= set(inference):
            return "inference_no_translation"
    if args.smoke_fullfile:
        # The whole-file pre-pass rides on the explicit native path: it needs
        # the same operator configuration, and it never relaxes any of it.
        if not args.smoke_inference:
            return "fullfile_needs_inference"
    if args.smoke_export:
        # Fail-closed: the export acceptance drives the control that a READY
        # pre-pass makes visible, so it can never run without that phase.
        if not args.smoke_fullfile:
            return "export_needs_fullfile"
    cap = INFERENCE_BUDGET_S if args.smoke_inference else MAX_DURATION_S
    if not 0.0 < float(args.duration_s) <= cap:
        return "bad_duration"
    # Immutable afterwards: the validated config travels with the namespace.
    args.inference = inference
    return None


def check_inherited_env() -> Optional[str]:
    """Refuse inherited unsafe engine flags - never honor, never bypass."""
    for key in UNSAFE_ENV:
        if os.environ.get(key):
            return "unsafe_engine_env"
    return None


def build_server_command(args: argparse.Namespace) -> List[str]:
    """The shipped host, port 0, and ONLY the operator's explicit flags.

    The baseline is unchanged (`--bridge`, `--port 0`, `--media`). An optional
    `--inference-config` contributes EXISTING analysis/translation flags only,
    through the fixed `INFERENCE_FLAG_MAP`: no port, bridge, media, script or
    arbitrary argv element can ever be produced here.
    """
    command = [args.python, str(SERVER_SCRIPT), "--bridge", args.bridge,
               "--port", "0", "--media", args.media]
    command.extend(build_inference_flags(getattr(args, "inference", None)))
    return command


class _OwnedProfile:
    """Owned ephemeral HOME/XDG roots, installed before any Qt import."""

    def __init__(self) -> None:
        self.root = _owned_temp_root()
        self.saved: Dict[str, Optional[str]] = {}

    def __enter__(self) -> "_OwnedProfile":
        for key in PROFILE_ENV:
            self.saved[key] = os.environ.get(key)
        for sub in ("data", "config", "cache", "profile", "storage"):
            os.makedirs(os.path.join(self.root, sub), exist_ok=True)
        os.environ["HOME"] = self.root
        os.environ["XDG_DATA_HOME"] = os.path.join(self.root, "data")
        os.environ["XDG_CONFIG_HOME"] = os.path.join(self.root, "config")
        os.environ["XDG_CACHE_HOME"] = os.path.join(self.root, "cache")
        # Refuse (never silently drop) an inherited sandbox-disable flag, and
        # never add one: web security and the sandbox stay enabled.
        for key in UNSAFE_ENV:
            os.environ.pop(key, None)
        return self

    def __exit__(self, *_exc) -> None:
        for key, value in self.saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        shutil.rmtree(self.root, ignore_errors=True)


@contextlib.contextmanager
def _devnull_fds():
    """Sink fd 1/2 for the whole Qt section (C++ prints), restore after."""
    saved: List[int] = []
    devnull = None
    try:
        for fd in (1, 2):
            try:
                saved.append(os.dup(fd))
            except OSError:
                saved.append(-1)
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, 1)
        os.dup2(devnull, 2)
        yield
    finally:
        try:
            sys.stdout.flush()
        except (OSError, ValueError):
            pass
        try:
            sys.stderr.flush()
        except (OSError, ValueError):
            pass
        for fd, saved_fd in zip((1, 2), saved):
            if saved_fd is not None and saved_fd >= 0:
                try:
                    os.dup2(saved_fd, fd)
                except OSError:
                    pass
                try:
                    os.close(saved_fd)
                except OSError:
                    pass
        if devnull is not None:
            try:
                os.close(devnull)
            except OSError:
                pass


class _MetricsSink:
    """One-line JSON facts on an INHERITED POSIX pipe, and nothing else.

    The descriptor belongs to the harness that passed it: this sink never
    closes it, never reads it, and never writes anything except the fixed
    event lines. Every write is bounded and non-blocking, so a full or broken
    pipe can only DROP a metric - it can never hang the run, and a dropped
    metric is reported as a short code instead of being silently swallowed.
    """

    def __init__(self, fd: int, t0: float) -> None:
        self._fd = fd
        self._t0 = t0
        self._sent: List[str] = []
        self.dropped = False

    def emit(self, event: str) -> None:
        """Emit ONE event at most once, on the one monotonic clock."""
        if event not in METRICS_EVENTS or event in self._sent:
            return
        self._sent.append(event)
        elapsed = time.monotonic() - self._t0
        if not math.isfinite(elapsed) or elapsed < 0.0:
            self.dropped = True
            return
        # The clock is MONOTONIC SECONDS (time.monotonic), while the field is
        # MILLISECONDS: the value is converted, never relabelled.
        elapsed_ms = round(elapsed * 1000.0, 3)
        if not math.isfinite(elapsed_ms) or elapsed_ms < 0.0:
            self.dropped = True
            return
        line = json.dumps({"event": event, "elapsed_ms": elapsed_ms},
                          separators=(",", ":")) + "\n"
        try:
            payload = line.encode("ascii")
        except UnicodeEncodeError:
            self.dropped = True
            return
        if len(payload) > METRICS_MAX_LINE_BYTES:
            self.dropped = True
            return
        try:
            written = os.write(self._fd, payload)
        except BlockingIOError:
            # A full pipe DROPS the metric; it never blocks the run.
            self.dropped = True
            return
        except OSError:
            # A broken pipe DROPS the metric; it never raises.
            self.dropped = True
            return
        # A SHORT write is a drop too: the line is atomic by size (<=PIPE_BUF),
        # but a partial write would corrupt the protocol for the reader.
        if not isinstance(written, int) or written != len(payload):
            self.dropped = True


def open_metrics_sink(fd: Any, t0: float
                      ) -> Tuple[Optional[_MetricsSink], Optional[str]]:
    """Validate an inherited metrics descriptor and return a bounded sink.

    Fail-closed and generic: a non-integer, a too-small, a non-FIFO or a
    non-POSIX descriptor is ONE short code, reported before any Qt import and
    before any host spawn. The descriptor is never closed here.
    """
    import stat as stat_module
    if os.name != "posix":
        return None, "metrics_unsupported"
    if isinstance(fd, bool) or not isinstance(fd, int):
        return None, "metrics_bad_fd"
    if fd < METRICS_FD_MIN:
        return None, "metrics_bad_fd"
    try:
        mode = os.fstat(fd).st_mode
    except OSError:
        return None, "metrics_bad_fd"
    if not stat_module.S_ISFIFO(mode):
        return None, "metrics_bad_fd"
    try:
        os.set_blocking(fd, False)
    except OSError:
        return None, "metrics_bad_fd"
    return _MetricsSink(fd, t0), None


def _qt_test_import():
    """Lazy QtTest import, ONLY for a permitted synthetic smoke gesture.

    A missing module is the short code `qt_test_unavailable` - never an
    install, never a fallback - and this never creates a QApplication.
    """
    try:
        from PySide6 import QtTest
    except ImportError:
        return None
    return QtTest


def _gesture_point(raw, view) -> Optional[Tuple[int, int]]:
    """The gesture target centre, or None: finite, integral, INSIDE the view.

    Anything else - a non-numeric value, a NaN, a float, a missing element, a
    negative point or a point outside the owned widget - is REFUSED, so a
    click is never delivered to an unknown target or to another window.
    """
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    point: List[int] = []
    for key in ("x", "y"):
        value = data.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if not math.isfinite(value) or int(value) != value:
            return None
        point.append(int(value))
    try:
        width = int(view.width())
        height = int(view.height())
    except (AttributeError, TypeError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    if not 0 <= point[0] < width or not 0 <= point[1] < height:
        return None
    return (point[0], point[1])


def _qt_import():
    """Lazy Qt import. Returns ((modules), error_code).

    Five modules are returned because `QWebEngineView` is a QWidget and
    therefore needs `QtWidgets.QApplication`; returning only QtGui would make
    every caller fail with a NameError.
    """
    try:
        from PySide6 import (QtCore, QtGui, QtWebEngineCore,
                             QtWebEngineWidgets, QtWidgets)
    except ImportError:
        return None, "qt_unavailable"
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        # Wayland capability is not probed: a missing DISPLAY is a plain HOLD.
        return None, "display_unavailable"
    return (QtCore, QtGui, QtWebEngineCore, QtWebEngineWidgets,
            QtWidgets), None


def parse_origin(url: str) -> Optional[Tuple[str, str, int]]:
    """Exact http loopback origin: (scheme, host, port), bounds validated."""
    from urllib.parse import urlsplit
    if not isinstance(url, str) or "@" in url or "?" in url or "#" in url:
        return None
    parts = urlsplit(url)
    if parts.scheme != "http" or parts.hostname != "127.0.0.1":
        return None
    if parts.username or parts.password or parts.query or parts.fragment:
        return None
    if parts.path not in ("", "/"):
        return None
    try:
        port = parts.port
    except ValueError:
        return None
    if port is None or not 1 <= int(port) <= 65535:
        return None
    return (parts.scheme, parts.hostname, int(port))


def origin_string(origin: Tuple[str, str, int]) -> str:
    return f"{origin[0]}://{origin[1]}:{origin[2]}"


def run_spike(args: argparse.Namespace, acceptance,
               metrics: Optional["_MetricsSink"] = None) -> int:
    """Own the host, own the window, own the profile; report fixed JSON."""
    unsafe = check_inherited_env()
    if unsafe:
        print(json.dumps({"ok": False, "error": unsafe}))
        return 3
    # The owned environment exists BEFORE any Qt import happens.
    with _OwnedProfile() as profile:
        qt, qt_error = _qt_import()
        if qt is None:
            # No host is spawned when Qt or the display is missing.
            print(json.dumps({"ok": False, "error": qt_error}))
            return 3
        (QtCore, QtGui, QtWebEngineCore, QtWebEngineWidgets,
         QtWidgets) = qt
        # The QApplication is constructed BEFORE the host spawn: a native Qt
        # plugin failure cannot leak an owned host process.
        try:
            app = QtWidgets.QApplication(sys.argv[:1])
        except Exception:
            print(json.dumps({"ok": False, "error": "qt_app_failed"}))
            return 3
        QtCore.qInstallMessageHandler(lambda *_a: None)   # logs: DEVNULL
        if metrics is not None:
            # The view is constructible: the engine reached its first gate.
            metrics.emit("qt_ready")

        process = None
        start_kwargs = {}
        # An explicit inference run may take longer to bind: the analysis
        # controller does its own bounded polling, and the startup bound is
        # stated honestly, never silently extended. The baseline keeps the
        # helper's own default.
        if getattr(args, "smoke_inference", False):
            start_kwargs["deadline_s"] = INFERENCE_STARTUP_S
        try:
            process, url = acceptance.start_server(
                build_server_command(args), **start_kwargs)
        except Exception:
            print(json.dumps({"ok": False, "error": "host_start_failed"}))
            return 3
        try:
            origin = parse_origin(url)
            if origin is None:
                print(json.dumps({"ok": False, "error": "host_url_invalid"}))
                return 3
            report = _run_window(QtCore, QtWebEngineCore,
                                 QtWebEngineWidgets, app, args,
                                 origin, profile.root, metrics=metrics)
        except Exception:
            # A generic Qt/Python failure is a short code; the finally below
            # always performs the owned cleanup.
            acceptance.stop_server(process)
            print(json.dumps({"ok": False, "error": "qt_runtime_failed"}))
            return 3
        finally:
            # Always stop the owned host exactly once here (idempotent).
            acceptance.stop_server(process)
        # The reaped-proof is read AFTER the stop that just happened: the
        # flag can only be true when the process really exited and its
        # pipes are closed, never assumed.
        report["closed_owned_host"] = _host_is_reaped(process)
        if metrics is not None:
            # Emitted AFTER the owned host has really stopped: it is a fact
            # about the child's own teardown, never a wall-clock timestamp.
            metrics.emit("closed")
            if metrics.dropped:
                report["metrics_error"] = "metrics_dropped"
        ok = _required(report, inference=bool(getattr(args, "smoke_inference", False)),
               fullfile=bool(getattr(args, "smoke_fullfile", False)))
        if not ok:
            report["ok"] = False
        print(json.dumps(report))
        return 0 if ok else 5


def _host_is_reaped(process) -> bool:
    """The owned host really exited: poll() proves it, never a flag."""
    if process.poll() is None:
        return False
    for stream in (process.stdin, process.stdout, process.stderr):
        try:
            if stream is not None and not stream.closed:
                return False
        except (OSError, AttributeError):
            return False
    return True


def _required(report: Dict[str, Any], inference: bool = False,
              fullfile: bool = False, export: bool = False) -> bool:
    """Success requires every proven fact; an unproven denial is a HOLD.

    An EXPLICIT `--smoke-inference` run additionally requires the fixed native
    path to have really completed: ASR ready, a first translated result with a
    matching 4-field identity, a real seek through the app's own control, the
    SHIPPED appearance preview changing BOTH overlays and CANCEL restoring them
    with the identity and manual pause unchanged, a translation-only stop (ASR
    still enabled, original caption non-empty, translation disabled/empty,
    identity unchanged), a single translation RESTART awaiting a fresh DOM with
    the SAME identity, then both sections disabled and both overlays cleared,
    the user-facing TRANSPORT STOP really stopping playback AND cancelling the
    AI caption job in one transaction (paused, rewound to the origin, status
    Stopped, overlays cleared, ASR re-offered, analysis idle), all with no
    short error code anywhere. The baseline gate is untouched.

    An EXPLICIT `--smoke-fullfile` run additionally requires the frozen legacy
    whole-file pre-pass contract on the nested `fullfile` report: NO pass
    existed before the click (nothing starts implicitly), the explicit start
    really observed the CPU pass analysing, the EXISTING transport Stop
    cancelled AND reaped it (rewound to the origin, status Stopped, the
    control re-offered), an explicit restart then completed on the host
    (ready, EOF, a canonical four-field identity from the real pass, a cue
    queue that covers the whole file with monotonic real timestamps), and
    only then was playback really enabled - all with no short error code.

    An EXPLICIT `--smoke-export` run additionally requires the SRT-export
    acceptance contract on the nested `export` report: the EXISTING
    `#export-srt-btn` was really offered (visible, not disabled) after the
    READY pre-pass, ONE explicit click produced exactly ONE download anchor
    whose href is a `blob:` URL and whose download name is a bounded `.srt`
    name, the ONE created object URL was revoked again, the exported Blob is a
    bounded text blob with a bounded, monotonic cue queue, and the export
    wrote no path of its own and sent no request. The MKV remux opt-in is
    OPT-IN ONLY: absent means absent (stated, never fabricated), and offered
    means OFF by default with an honest refusal - disabled, with a bounded
    non-empty reason, never silent - once an owner turns it ON, because there
    is no server route for a container remux.
    """
    base = (report["loaded"] and report["play"] and report["seek"]
            and report["paused"] and report["closed_owned_host"]
            and report["navigation_denied"] and report["network_denied"])
    if not inference:
        return bool(base)
    native = bool(base and report["asr_ready"] and report["translated_ready"]
                and report["identity_ok"] and report["overlays_cleared"]
                and report["asr_stopped"]
                and report["stop_analysis_disabled"]
                and report["stop_translation_disabled"]
                and report["seek_clicked"] and report["seek_cleared"]
                and report["seek_translated"]
                and report["seek_identity_ok"]
                and report["seek_error"] is None
                and report["eof_error"] is None
                and report["recovery_error"] is None
                # the appearance preview + cancel, on the shipped controls
                and report["appearance_open_clicked"]
                and report["appearance_changed"]
                and report["appearance_cancel_clicked"]
                and report["appearance_restored"]
                and report["appearance_identity_ok"]
                and report["appearance_error"] is None
                # the bounded audio-isolation phase, on the shipped controls
                and report["audio_slider_changed"]
                and report["audio_mute_toggled"]
                and report["audio_level_retained"]
                and report["audio_restored"]
                and report["audio_identity_pause_ok"]
                and report["audio_error"] is None
                # the user-facing TRANSPORT STOP: playback stopped, rewound,
                # status Stopped, overlays cleared, ASR re-offered, analysis
                # idle - one transaction, no new intents
                and report["transport_stop_clicked"]
                and report["transport_stopped"]
                and report["transport_stopped_at_origin"]
                and report["transport_status_stopped"]
                and report["transport_overlays_cleared"]
                and report["transport_asr_restart_ready"]
                and report["transport_analysis_idle"]
                and report["transport_stop_error"] is None
                # the translation-only stop and the single restart
                and report["translation_stop_clicked"]
                and report["translation_stopped"]
                and report["eof_seek_clicked"] and report["eof_reached"]
                and report["eof_overlays_cleared"]
                and report["eof_identity_ok"]
                and report["eof_controller_eof"]
                and report["recovery_seek_clicked"]
                and report["recovery_cleared"]
                and report["recovery_captions"]
                and report["recovery_identity_ok"]
                and report["recovery_paused"]
                and report["translation_stop_analysis_enabled"]
                and report["translation_stop_translation_disabled"]
                and report["translation_restart_clicked"]
                and report["translation_restarted"]
                and report["translation_restart_error"] is None
                and report["inference_error"] is None)
    if not fullfile:
        return native
    # The whole-file pre-pass contract, on the nested report object.
    fullfile_report = report.get("fullfile")
    if not isinstance(fullfile_report, dict):
        return False
    prepass = bool(native
                   and fullfile_report.get("no_auto") is True
                   and fullfile_report.get("clicked") is True
                   and fullfile_report.get("analysis_seen") is True
                   and fullfile_report.get("transport_stop_clicked") is True
                   and fullfile_report.get("cancelled") is True
                   and fullfile_report.get("reaped") is True
                   and fullfile_report.get("stopped_at_origin") is True
                   and fullfile_report.get("restarted") is True
                   and fullfile_report.get("ready") is True
                   and fullfile_report.get("cpu_real") is True
                   and fullfile_report.get("cues_full") is True
                   and fullfile_report.get("cue_count", 0) > 0
                   and fullfile_report.get("timestamps_monotonic") is True
                   and fullfile_report.get("playback_enabled") is True
                   and fullfile_report.get("error") is None)
    if not export:
        return prepass
    # The SRT-export acceptance contract, on its own nested report object.
    export_report = report.get("export")
    if not isinstance(export_report, dict):
        return False
    # The MKV remux opt-in: absent is a stated fact, offered is a contract.
    remux_offered = export_report.get("remux_offered") is True
    remux_ok = not remux_offered or (
        export_report.get("remux_default_off") is True
        and export_report.get("remux_on_disabled") is True
        and export_report.get("remux_reason_present") is True)
    return bool(prepass
                and export_report.get("button_offered") is True
                and export_report.get("clicked") is True
                and export_report.get("anchor_created") is True
                and export_report.get("href_blob") is True
                and export_report.get("filename_bounded") is True
                and export_report.get("url_created") is True
                and export_report.get("url_revoked") is True
                and export_report.get("blob_bounded") is True
                and export_report.get("cue_count", 0) > 0
                and export_report.get("cues_monotonic") is True
                and export_report.get("no_file_written") is True
                and export_report.get("error") is None
                and remux_ok)


def _apply_inference(target: Dict[str, Any], raw) -> None:
    """Apply the FIXED inference probe result, and nothing else.

    Booleans, a bounded field count (0..4) and an allowlisted short code. A
    caption, a cue, an identity VALUE, a model identifier, a path or a response
    body can never reach the report.
    """
    if not raw:
        return
    try:
        probe = json.loads(raw)
    except ValueError:
        return
    if not isinstance(probe, dict):
        return
    for key in ("asr_clicked", "asr_ready", "caption_original",
                "paused_for_translation", "translation_clicked",
                "translated_cleared", "translated_ready", "identity_ok",
                "asr_stop_clicked", "asr_stopped", "overlays_cleared",
                "stop_analysis_disabled", "stop_translation_disabled",
                "seek_clicked", "seek_cleared", "seek_translated",
                "seek_identity_ok", "appearance_open_clicked",
                "appearance_changed", "appearance_cancel_clicked",
                "appearance_restored", "appearance_identity_ok",
                "translation_stop_clicked", "translation_stopped",
                "translation_stop_analysis_enabled",
                "translation_stop_translation_disabled",
                "translation_restart_clicked", "translation_restarted",
                "eof_seek_clicked", "eof_reached", "eof_overlays_cleared",
                "eof_identity_ok", "eof_controller_eof",
                "recovery_seek_clicked", "recovery_cleared",
                "recovery_captions", "recovery_identity_ok",
                "recovery_paused", "eof_html_ended",
                "eof_after_end_snapshot", "eof_asr_control_match",
                "eof_translation_identity_null",
                "eof_tid_agrees_with_asr",
                "eof_tid_matches_24_prior",
                "eof_sections_enabled",
                "audio_slider_changed", "audio_mute_toggled",
                "audio_level_retained", "audio_restored",
                "audio_identity_pause_ok", "audio_mute_clicked",
                "audio_restore_mute_clicked", "audio_restore_level_clicked"):
        target[key] = probe.get(key) is True
    # The user-facing TRANSPORT STOP: one transaction that stopped playback
    # AND cancelled the AI caption job, proven by the snapshot and the DOM.
    for key in ("transport_stop_clicked", "transport_stopped",
                "transport_stopped_at_origin", "transport_status_stopped",
                "transport_overlays_cleared", "transport_asr_restart_ready",
                "transport_analysis_idle"):
        target[key] = probe.get(key) is True
    target["identity_fields"] = _bounded_int(probe.get("identity_fields"), 0, 4)
    for key in ("inference_error", "seek_error", "appearance_error",
                "translation_restart_error", "eof_error",
                "recovery_error", "audio_error", "transport_stop_error"):
        # The FIXED probe writes its short code under `error`; the seek step
        # writes its own under `seek_error`.
        code = probe.get(key)
        if key == "inference_error" and code is None:
            code = probe.get("error")
        target[key] = code if code in INFERENCE_ERRORS else None


def _initial_fullfile_report() -> Dict[str, Any]:
    """The nested whole-file pre-pass report, with its own fixed key set.

    Every fact starts unproven, so a probe that never reaches a step can
    never look complete, and the success gate can never pass on a default.
    """
    report: Dict[str, Any] = {key: False for key in FULLFILE_REPORT_KEYS}
    report["cue_count"] = 0
    report["error"] = None
    return report


def _apply_fullfile(target: Dict[str, Any], raw) -> None:
    """Apply the FIXED whole-file pre-pass result, and nothing else.

    Booleans, ONE bounded count (0..4096) and an allowlisted short code. A
    caption, a cue text, an identity VALUE, a model identifier, a path or a
    response body can never reach the report.
    """
    if not raw:
        return
    try:
        probe = json.loads(raw)
    except ValueError:
        return
    if not isinstance(probe, dict):
        return
    for key in FULLFILE_REPORT_KEYS:
        if key in ("error", "cue_count"):
            continue
        target[key] = probe.get(key) is True
    target["cue_count"] = _bounded_int(probe.get("cue_count"), 0, 4096)
    error = probe.get("error")
    target["error"] = error if error in FULLFILE_ERRORS else None


def _run_window(QtCore, QtWebEngineCore, QtWebEngineWidgets, app, args,
                origin, profile_root,
                metrics: Optional["_MetricsSink"] = None
                ) -> Dict[str, Any]:
    """One window, one duration. SEPARATE navigation and network counters."""
    _scheme, host, port = origin
    report: Dict[str, Any] = {
        "loaded": False, "wall_seconds": 0.0, "media_duration": 0.0,
        "play": False, "seek": False, "paused": False,
        "button_ready": False, "clicked": False, "media_ready": False,
        "probe_error": None, "playing": False, "play_blocked": False,
        "media_error_code": 0, "media_network_state": 0,
        "media_ready_state": 0, "media_source_set": False,
        "backend_probe_status": 0, "backend_media_open": False,
        "window_error": False, "promise_rejection": False,
        "gesture_sent": False, "gesture_error": None,
        "asr_clicked": False, "asr_ready": False,
        "caption_original": False, "paused_for_translation": False,
        "translation_clicked": False, "translated_cleared": False,
        "translated_ready": False, "identity_ok": False,
        "identity_fields": 0, "asr_stop_clicked": False,
        "asr_stopped": False, "overlays_cleared": False,
        "stop_analysis_disabled": False,
        "stop_translation_disabled": False,
        "seek_clicked": False, "seek_cleared": False,
        "seek_translated": False, "seek_identity_ok": False,
        "seek_error": None, "appearance_open_clicked": False,
        "appearance_changed": False, "appearance_cancel_clicked": False,
        "appearance_restored": False, "appearance_identity_ok": False,
        "appearance_error": None, "translation_stop_clicked": False,
        "translation_stopped": False,
        "translation_stop_analysis_enabled": False,
        "translation_stop_translation_disabled": False,
        "translation_restart_clicked": False,
        "translation_restarted": False, "translation_restart_error": None,
        "audio_slider_changed": False, "audio_mute_toggled": False,
        "audio_level_retained": False, "audio_restored": False,
        "audio_identity_pause_ok": False, "audio_mute_clicked": False,
        "audio_restore_mute_clicked": False,
        "audio_restore_level_clicked": False, "audio_error": None,
        "transport_stop_clicked": False, "transport_stopped": False,
        "transport_stopped_at_origin": False,
        "transport_status_stopped": False,
        "transport_overlays_cleared": False,
        "transport_asr_restart_ready": False,
        "transport_analysis_idle": False, "transport_stop_error": None,
        "eof_seek_clicked": False, "eof_reached": False,
        "eof_overlays_cleared": False, "eof_identity_ok": False,
        "eof_controller_eof": False, "eof_error": None,
        "recovery_seek_clicked": False, "recovery_cleared": False,
        "recovery_captions": False, "recovery_identity_ok": False,
        "recovery_paused": False, "recovery_error": None,
        "eof_html_ended": False, "eof_after_end_snapshot": False,
        "eof_asr_control_match": False,
        "eof_translation_identity_null": False,
        "eof_tid_agrees_with_asr": False,
        "eof_tid_matches_24_prior": False,
        "eof_sections_enabled": False,
        "inference_error": None,
        "navigation_denied": False, "network_denied": False,
        "metrics_error": None, "closed_owned_host": False,
    }
    state = {"nav": 0, "net": 0}

    # The OPTIONAL whole-file pre-pass phase carries ONE nested report with
    # its own fixed key set. The flat report above stays EXACTLY as frozen,
    # so an earlier client and the frozen contract see the same top-level
    # keys with or without this phase.
    if bool(getattr(args, "smoke_fullfile", False)):
        report["fullfile"] = _initial_fullfile_report()

    # The OPTIONAL SRT-export acceptance phase carries ONE more nested report
    # with its own fixed key set. The flat report above stays EXACTLY as
    # frozen, so an earlier client and the frozen contract see the same
    # top-level keys with or without this phase.
    if bool(getattr(args, "smoke_export", False)):
        report["export"] = _initial_export_report()

    class OriginInterceptor(
            QtWebEngineCore.QWebEngineUrlRequestInterceptor):
        """Deny every non-exact-origin request BEFORE the wire."""

        def interceptRequest(self, info):
            url = info.requestUrl()
            if (url.scheme() != "http" or url.host() != host
                    or url.port() != port):
                state["net"] += 1
                info.block(True)

    class SpikePage(QtWebEngineCore.QWebEnginePage):
        """Real page subclass: navigation, new windows, popups, permissions.

        No `certificateError` override is installed: in Qt 6 it is a signal,
        not a virtual, so the engine default (deny) already applies.
        """

        def acceptNavigationRequest(self, url, nav_type, is_main_frame):
            if (url.scheme() != "http" or url.host() != host
                    or url.port() != port):
                state["nav"] += 1
                return False
            return True

        def createWindow(self, _mode):
            return None

    qt_profile = None
    page = None
    view = None
    sampler = None
    deadline = None
    try:
        with _devnull_fds():
            # Qt object order: profile, page, view; all kept alive by these
            # explicit references until the bounded deletion below.
            qt_profile = QtWebEngineCore.QWebEngineProfile("tihulu-spike", app)
            qt_profile.setPersistentCookiesPolicy(
                QtWebEngineCore.QWebEngineProfile.NoPersistentCookies)
            qt_profile.setHttpCacheType(
                QtWebEngineCore.QWebEngineProfile.MemoryHttpCache)
            # Cache and storage live INSIDE the owned profile root only.
            qt_profile.setCachePath(os.path.join(profile_root, "profile"))
            qt_profile.setPersistentStoragePath(
                os.path.join(profile_root, "storage"))
            interceptor = OriginInterceptor()
            qt_profile.setUrlRequestInterceptor(interceptor)
            page = SpikePage(qt_profile, app)
            qt_profile.downloadRequested.connect(
                lambda request: request.cancel()
                if hasattr(request, "cancel") else None)
            page.featurePermissionRequested.connect(
                lambda frame, feature: page.setFeaturePermission(
                    frame, feature,
                    QtWebEngineCore.QWebEnginePage.PermissionDeniedByUser))
            view = QtWebEngineWidgets.QWebEngineView()
            view.setPage(page)
            view.setWindowTitle(TITLE)
            view.resize(1280, 800)
            view.show()

            # Phase machine, one-way and explicit: the initial allowed-origin
            # load latches `loaded` and starts the fixed media probe once; the
            # OPTIONAL native inference phase runs only after real media
            # play/seek/paused and only with --smoke-inference; the denial
            # probes run only after the phase that precedes them has really
            # finished. A REJECTED probe navigation (loadFinished False) is
            # never mistaken for a failed initial page load.
            phase = {"name": "loading"}
            finished = {"closed": False}
            inference_requested = bool(getattr(args, "smoke_inference", False))
            # The whole-file pre-pass runs BETWEEN the media probe and the
            # native phase, and only when explicitly requested: the frozen
            # legacy order (the user-controlled pass completes BEFORE
            # playback).
            fullfile_requested = bool(getattr(args, "smoke_fullfile", False))
            # The SRT-export acceptance phase runs BETWEEN the whole-file
            # pre-pass and the native phase, and only when explicitly
            # requested: it proves the EXISTING owner export over the cues the
            # completed pre-pass already shipped.
            export_requested = bool(getattr(args, "smoke_export", False))
            # One permitted synthetic gesture per run, delivered ONLY inside
            # the owned widget, ONLY after the browser refused a programmatic
            # play(). No autoplay, sandbox, CSP or permission setting changes.
            gesture = {"sent": False}

            def on_load_finished(ok: bool) -> None:
                # Latched ONCE: a later REJECTED probe navigation (or the
                # refused app-side download) also emits loadFinished False and
                # must never overwrite the initial load result.
                if phase["name"] != "loading" or not ok:
                    return
                report["loaded"] = True
                if metrics is not None:
                    # The FIRST successful allowed-origin load.
                    metrics.emit("window_loaded")
                if args.smoke:
                    phase["name"] = "smoke"
                    page.runJavaScript(SMOKE_PROBE)
                else:
                    phase["name"] = "probes"
                    run_probes_once()

            def run_probes_once():
                if phase["name"] != "probes":
                    return
                phase["name"] = "probes-done"
                page.runJavaScript(NAV_PROBE)      # top-window, refused
                page.download(QtCore.QUrl(DOWNLOAD_PROBE_URL),
                              os.path.join(profile_root, "probe.part"))

            def advance_on_probe():
                # Media really played/seeked/paused: ONE transition - into the
                # optional whole-file pre-pass phase when it was explicitly
                # requested, otherwise into the native inference phase, else
                # straight to the one-shot denial probes.
                if (phase["name"] == "smoke" and report["play"]
                        and report["seek"] and report["paused"]):
                    if fullfile_requested:
                        phase["name"] = "fullfile"
                        page.runJavaScript(FULLFILE_PROBE)   # started once
                        return
                    if inference_requested:
                        phase["name"] = "inference"
                        page.runJavaScript(INFERENCE_PROBE)   # started once
                        return
                    phase["name"] = "probes"
                    run_probes_once()

            def advance_on_fullfile():
                # The whole-file pre-pass is terminal only on the REAL
                # completion facts plus the playback proof, or on any short
                # error code: the denial probes (and every later phase) never
                # run before it is over.
                if phase["name"] != "fullfile":
                    return
                fullfile = report.get("fullfile") or {}
                finished_prepass = (fullfile.get("ready") is True
                                    and fullfile.get("playback_enabled") is True)
                if not (finished_prepass or fullfile.get("error")):
                    return
                if fullfile.get("error") is None and export_requested:
                    # The export acceptance rides on a COMPLETED pass: a
                    # failed pre-pass already establishes the run's failure,
                    # so the export phase is never attempted on nothing.
                    phase["name"] = "export"
                    page.runJavaScript(EXPORT_PROBE)   # started once
                    return
                if inference_requested:
                    phase["name"] = "inference"
                    page.runJavaScript(INFERENCE_PROBE)   # started once
                    return
                phase["name"] = "probes"
                run_probes_once()

            def advance_on_export():
                # The export acceptance is terminal on the completed download
                # facts with no short code, or on any short code: the native
                # phase and the denial probes never run before it is over.
                if phase["name"] != "export":
                    return
                export = report.get("export") or {}
                # Terminal on the COMPLETED download facts with no short code,
                # or on any short code: the run never stalls behind it.
                finished_export = (export.get("error") is not None
                                   or (export.get("clicked") is True
                                       and export.get("url_revoked") is True))
                if not finished_export:
                    return
                if inference_requested:
                    phase["name"] = "inference"
                    page.runJavaScript(INFERENCE_PROBE)   # started once
                    return
                phase["name"] = "probes"
                run_probes_once()

            def advance_on_inference():
                # The native path is terminal only on a REAL translated result
                # plus a cleared ASR stop, or on any short error code.
                if phase["name"] != "inference":
                    return
                finished_native = (report["translated_ready"]
                                   and report["overlays_cleared"]
                                   and report["asr_stopped"])
                if not (finished_native or report["inference_error"]):
                    return
                phase["name"] = "probes"
                run_probes_once()

            def on_probe_sample(raw) -> None:
                # Applies the fixed probe result, THEN advances the phase.
                if finished["closed"]:
                    return
                _apply_probe(report, raw)
                if metrics is not None and report["media_ready"]:
                    # The FIRST baseline probe with real media metadata.
                    metrics.emit("media_ready")
                maybe_send_gesture()
                advance_on_probe()

            def on_inference_sample(raw) -> None:
                # Applies the fixed inference result, THEN advances: the
                # denial probes never run before the native phase is over.
                if finished["closed"]:
                    return
                _apply_inference(report, raw)
                advance_on_inference()

            def on_fullfile_sample(raw) -> None:
                # Applies the fixed whole-file pre-pass result, THEN advances:
                # the denial probes never run before the pre-pass is over.
                if finished["closed"]:
                    return
                fullfile = report.get("fullfile")
                if fullfile is None:
                    # The phase can only exist with its own report object.
                    return
                _apply_fullfile(fullfile, raw)
                advance_on_fullfile()

            def on_export_sample(raw) -> None:
                # Applies the fixed SRT-export acceptance result, THEN
                # advances: the later phases never run before it is over.
                if finished["closed"]:
                    return
                export = report.get("export")
                if export is None:
                    # The phase can only exist with its own report object.
                    return
                _apply_export(export, raw)
                advance_on_export()

            def maybe_send_gesture() -> None:
                # A synthetic Qt widget gesture, gated three ways: --smoke
                # only, a CAUGHT play_not_allowed only, and ONCE per run. It
                # clicks the centre of the existing play-pause control inside
                # the owned view - never the OS, a global shortcut or another
                # window - and it changes no engine setting whatsoever.
                if gesture["sent"] or not args.smoke:
                    return
                if report["probe_error"] not in GESTURE_TRIGGER_CODES:
                    return
                gesture["sent"] = True
                page.runJavaScript(GESTURE_RECT_PROBE, on_gesture_rect)

            def on_gesture_rect(raw) -> None:
                # The shipped point answer is validated BEFORE anything is
                # delivered: an invalid or off-widget centre refuses the
                # gesture instead of guessing a target.
                point = _gesture_point(raw, view)
                if point is None:
                    report["gesture_error"] = "gesture_point_invalid"
                    return
                qt_test = _qt_test_import()
                if qt_test is None:
                    report["gesture_error"] = "qt_test_unavailable"
                    return
                target = view.focusProxy() or view
                try:
                    qt_test.QTest.mouseClick(
                        target, QtCore.Qt.MouseButton.LeftButton,
                        stateKey=QtCore.Qt.KeyboardModifier.NoModifier,
                        pos=QtCore.QPoint(point[0], point[1]))
                except Exception:
                    report["gesture_error"] = "gesture_failed"
                    return
                report["gesture_sent"] = True

            def sample(_tick=None):
                # Bounded sampling of the private probe window vars only: the
                # scripts are the module constants PROBE_READ/INFERENCE_READ/
                # FULLFILE_READ/EXPORT_READ, never caller JavaScript.
                if finished["closed"] or phase["name"] == "probes-done":
                    return
                if phase["name"] == "fullfile":
                    page.runJavaScript(FULLFILE_READ, on_fullfile_sample)
                    return
                if phase["name"] == "export":
                    page.runJavaScript(EXPORT_READ, on_export_sample)
                    return
                if phase["name"] == "inference":
                    page.runJavaScript(INFERENCE_READ, on_inference_sample)
                    return
                page.runJavaScript(PROBE_READ, on_probe_sample)

            def close(_tick=None):
                # The bounded deadline: stop first, then close, then quit, and
                # never fire a timer callback again.
                finished["closed"] = True
                if sampler is not None:
                    sampler.stop()
                if deadline is not None:
                    deadline.stop()
                view.close()
                app.quit()

            sampler = QtCore.QTimer()
            sampler.setInterval(POLL_INTERVAL_MS)
            sampler.timeout.connect(sample)
            deadline = QtCore.QTimer()
            deadline.setSingleShot(True)
            deadline.timeout.connect(close)
            bound_s = min(float(args.duration_s),
                          INFERENCE_BUDGET_S if inference_requested
                          else MAX_DURATION_S)
            if args.smoke and not inference_requested:
                # The baseline smoke budget; an EXPLICIT inference run keeps
                # its own longer, still bounded 45 s window.
                bound_s = min(bound_s, SMOKE_BUDGET_S)
            if fullfile_requested:
                # An EXPLICIT whole-file pre-pass run keeps its own longer,
                # still bounded window: the media budget, the pre-pass budget
                # and the native budget, summed and never shared.
                bound_s = (SMOKE_BUDGET_S + FULLFILE_BUDGET_S
                           + INFERENCE_BUDGET_S)
                if export_requested:
                    # ...plus the export acceptance budget, also never shared.
                    bound_s += EXPORT_BUDGET_S
            elif inference_requested:
                bound_s = INFERENCE_BUDGET_S
            deadline.start(int(round(bound_s * 1000)))
            sampler.start(POLL_INTERVAL_MS)

            page.loadFinished.connect(on_load_finished)
            page.load(QtCore.QUrl(origin_string(origin)))

            started = time.monotonic()
            app.exec()
            close()                       # idempotent: no busy loop remains
            report["wall_seconds"] = round(time.monotonic() - started, 3)
            report["navigation_denied"] = state["nav"] > 0
            report["network_denied"] = state["net"] > 0
    finally:
        # Bounded Qt deletion in the safe order: timers first, so no callback
        # can fire after a delete, then page, view, profile. All references
        # stay alive until the deletion is actually dispatched.
        try:
            if sampler is not None:
                sampler.stop()
            if deadline is not None:
                deadline.stop()
            for target in (page, view, qt_profile):
                if target is not None:
                    target.deleteLater()
            app.sendPostedEvents(None, QtCore.QEvent.Type.DeferredDelete)
            app.processEvents()
        except Exception:
            pass
    return report


def _apply_probe(target: Dict[str, Any], raw) -> None:
    """Apply the FIXED probe result, nothing else: no injected field passes.

    Only the fixed keys are read. `probe_error` only ever carries a short STATIC
    code from `PROBE_ERRORS`, and the media/backend fields are NUMBERS or
    BOOLEANS: a raw exception string, a URL, a private path or a response body
    can never reach the report.
    """
    if not raw:
        return
    try:
        probe = json.loads(raw)
    except ValueError:
        return
    if not isinstance(probe, dict):
        return
    target["play"] = probe.get("play") is True
    target["seek"] = probe.get("seeked") is True
    target["paused"] = probe.get("paused") is True
    target["media_duration"] = float(probe.get("duration") or 0.0)
    target["button_ready"] = probe.get("button_ready") is True
    target["clicked"] = probe.get("clicked") is True
    target["media_ready"] = probe.get("media_ready") is True
    target["media_error_code"] = _bounded_int(probe.get("media_error_code"),
                                              0, 4)
    target["media_network_state"] = _bounded_int(
        probe.get("media_network_state"), 0, 3)
    target["media_ready_state"] = _bounded_int(probe.get("media_ready_state"),
                                               0, 4)
    target["media_source_set"] = probe.get("media_source_set") is True
    target["backend_probe_status"] = _bounded_int(
        probe.get("backend_probe_status"), 0, 599)
    target["backend_media_open"] = probe.get("backend_media_open") is True
    target["playing"] = probe.get("playing") is True
    target["play_blocked"] = probe.get("play_blocked") is True
    target["window_error"] = probe.get("window_error") is True
    target["promise_rejection"] = probe.get("promise_rejection") is True
    error = probe.get("error")
    target["probe_error"] = error if error in PROBE_ERRORS else None


def main(argv: Optional[List[str]] = None) -> int:
    # The ONE monotonic origin for every timing fact is captured at entry.
    started = time.monotonic()
    args = build_parser().parse_args(argv)
    # validate_args runs BEFORE any Qt import, any host spawn and any profile
    # change: a refused configuration never reaches the engine.
    error = validate_args(args)
    if error:
        return _fail(error)
    # The metrics descriptor is validated (and made non-blocking) HERE, while
    # nothing has been imported yet and nothing has been spawned: a refused
    # descriptor is a short code, never a partial run. Absent means nothing.
    metrics = None
    if getattr(args, "metrics_fd", None) is not None:
        metrics, metrics_error = open_metrics_sink(args.metrics_fd, started)
        if metrics_error:
            return _fail(metrics_error)
    unsafe = check_inherited_env()
    if unsafe:
        return _fail(unsafe)
    acceptance = _load_acceptance()
    return run_spike(args, acceptance, metrics=metrics)


if __name__ == "__main__":  # pragma: no cover - runtime entry point
    raise SystemExit(main())
