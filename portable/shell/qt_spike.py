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
to the one-shot denial probes; a single-shot deadline then closes the window
and stops the timer. No busy loop and no callback after a delete. Renderer
console output is suppressed at the FILE-DESCRIPTOR level, so no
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
               "gesture_error", "navigation_denied", "network_denied",
               "closed_owned_host")
UNSAFE_ENV = ("QTWEBENGINE_CHROMIUM_FLAGS", "QTWEBENGINE_DISABLE_SANDBOX")
PROFILE_ENV = ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME")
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
    parser.add_argument("--duration-s", type=float, default=DEFAULT_DURATION_S,
                        help="bounded window lifetime (default 15, max 30)")
    return parser


def validate_args(args: argparse.Namespace) -> Optional[str]:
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
    if not 0.0 < float(args.duration_s) <= MAX_DURATION_S:
        return "bad_duration"
    return None


def check_inherited_env() -> Optional[str]:
    """Refuse inherited unsafe engine flags - never honor, never bypass."""
    for key in UNSAFE_ENV:
        if os.environ.get(key):
            return "unsafe_engine_env"
    return None


def build_server_command(args: argparse.Namespace) -> List[str]:
    """The shipped host, port 0, and NOTHING optional: no ASR/translation."""
    return [args.python, str(SERVER_SCRIPT), "--bridge", args.bridge,
            "--port", "0", "--media", args.media]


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


def run_spike(args: argparse.Namespace, acceptance) -> int:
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

        process = None
        try:
            process, url = acceptance.start_server(
                build_server_command(args))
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
                                 origin, profile.root)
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
        ok = _required(report)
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


def _required(report: Dict[str, Any]) -> bool:
    """Success requires every proven fact; an unproven denial is a HOLD."""
    return (report["loaded"] and report["play"] and report["seek"]
            and report["paused"] and report["closed_owned_host"]
            and report["navigation_denied"] and report["network_denied"])


def _run_window(QtCore, QtWebEngineCore, QtWebEngineWidgets, app, args,
                origin, profile_root) -> Dict[str, Any]:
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
        "navigation_denied": False, "network_denied": False,
        "closed_owned_host": False,
    }
    state = {"nav": 0, "net": 0}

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

            # Phase machine: the initial allowed-origin load latches `loaded`
            # and starts the smoke probe exactly once; the denial probes run
            # only after the media probe has really completed, and a
            # REJECTED probe navigation (loadFinished False) must never be
            # mistaken for a failed initial page load.
            phase = {"name": "loading"}
            finished = {"closed": False}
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
                # Media really played/seeked/paused: ONE transition to the
                # denial probes (run_probes_once itself is one-shot).
                if (phase["name"] == "smoke" and report["play"]
                        and report["seek"] and report["paused"]):
                    phase["name"] = "probes"
                    run_probes_once()

            def on_probe_sample(raw) -> None:
                # Applies the fixed probe result, THEN advances the phase.
                if finished["closed"]:
                    return
                _apply_probe(report, raw)
                maybe_send_gesture()
                advance_on_probe()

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
                # Bounded sampling of the private probe window var only: the
                # script is the module constant PROBE_READ.
                if finished["closed"] or phase["name"] == "probes-done":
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
            bound_s = min(float(args.duration_s), MAX_DURATION_S)
            if args.smoke:
                bound_s = min(bound_s, SMOKE_BUDGET_S)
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
    args = build_parser().parse_args(argv)
    error = validate_args(args)
    if error:
        return _fail(error)
    unsafe = check_inherited_env()
    if unsafe:
        return _fail(unsafe)
    acceptance = _load_acceptance()
    return run_spike(args, acceptance)


if __name__ == "__main__":  # pragma: no cover - runtime entry point
    raise SystemExit(main())
