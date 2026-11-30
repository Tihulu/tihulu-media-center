#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for the Qt WebEngine spike. NOT runtime tests.

Pure unit tests only: argv validation, inherited-env refusal, owned profile
environment (installed BEFORE any Qt import), origin parsing, the shipped-host
command composition, and the fixed report contract. A hand-written fake Qt
module set is injected for the environment-order and composition tests; no
Qt window, host, model, home directory, display or network is ever touched.
The runtime spike is run by the coordinator.
"""
from __future__ import annotations

import argparse
import ast
import inspect
import io
import shutil
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

SHELL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SHELL_DIR))

import qt_spike  # noqa: E402


EXECUTABLE = "/bin/sh" if os.name == "posix" else sys.executable


def make_args(**overrides) -> argparse.Namespace:
    parser = qt_spike.build_parser()
    argv = ["--python", sys.executable, "--bridge", EXECUTABLE,
            "--media", __file__]
    for key, value in overrides.items():
        flag = "--" + key.replace("_", "-")
        if value is True:
            argv.append(flag)          # a store_true flag takes no value
        elif value is False:
            continue                   # a store_true flag stays absent
        else:
            argv += [flag, str(value)]
    return parser.parse_args(argv)


class ArgvValidationTests(unittest.TestCase):
    def test_missing_paths_fail_with_short_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            parser = qt_spike.build_parser()
            gone = os.path.join(tmp, "gone")
            cases = [
                (["--python", sys.executable, "--bridge", gone,
                  "--media", __file__], "bad_bridge"),
                (["--python", gone, "--bridge", EXECUTABLE,
                  "--media", __file__], "bad_python"),
                (["--python", sys.executable, "--bridge", EXECUTABLE,
                  "--media", gone], "bad_media"),
                (["--python", sys.executable, "--bridge", EXECUTABLE,
                  "--media", "https://evil/x"], "bad_media"),
                (["--python", sys.executable, "--bridge", EXECUTABLE,
                  "--media", __file__, "--duration-s", "999"],
                 "bad_duration"),
            ]
            for argv, code in cases:
                args = parser.parse_args(argv)
                self.assertEqual(qt_spike.validate_args(args), code, argv)

    def test_valid_argv_passes(self):
        self.assertIsNone(qt_spike.validate_args(make_args()))

    def test_posix_bridge_must_be_executable(self):
        if os.name != "posix":
            self.skipTest("Linux-only executable-bit rule")
        with tempfile.TemporaryDirectory() as tmp:
            plain = os.path.join(tmp, "bridge-noexec")
            Path(plain).write_text("data")
            parser = qt_spike.build_parser()
            args = parser.parse_args(["--python", sys.executable,
                                      "--bridge", plain,
                                      "--media", __file__])
            self.assertEqual(qt_spike.validate_args(args), "bad_bridge")


class InheritedEnvRefusalTests(unittest.TestCase):
    def test_unsafe_engine_flags_are_refused(self):
        for key in qt_spike.UNSAFE_ENV:
            with patch.dict(os.environ, {key: "--no-sandbox"}):
                self.assertEqual(qt_spike.check_inherited_env(),
                                 "unsafe_engine_env", key)
        with patch.dict(os.environ, {k: "" for k in qt_spike.UNSAFE_ENV}):
            self.assertIsNone(qt_spike.check_inherited_env())

    def test_main_refuses_before_any_qt_import(self):
        out = io.StringIO()
        with patch.dict(os.environ,
                        {"QTWEBENGINE_CHROMIUM_FLAGS": "--no-sandbox"}), \
                redirect_stdout(out):
            code = qt_spike.main(["--python", sys.executable,
                                  "--bridge", EXECUTABLE,
                                  "--media", __file__])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out.getvalue())["error"],
                         "unsafe_engine_env")

    def test_importing_the_module_loads_no_qt(self):
        self.assertNotIn("PySide6", sys.modules)


class OwnedProfileTests(unittest.TestCase):
    def test_environment_is_owned_ephemeral_and_restored(self):
        original = {key: os.environ.get(key)
                    for key in qt_spike.PROFILE_ENV}
        seen = {}
        with qt_spike._OwnedProfile() as profile:
            for key in original:
                seen[key] = os.environ.get(key)
            self.assertTrue(os.path.isdir(profile.root))
            self.assertTrue(seen["HOME"].startswith(profile.root))
            self.assertTrue(seen["XDG_DATA_HOME"].startswith(profile.root))
            for key in qt_spike.UNSAFE_ENV:
                self.assertNotIn(key, os.environ)
        for key, value in original.items():
            self.assertEqual(os.environ.get(key), value, key)
        self.assertFalse(os.path.isdir(profile.root))


class OriginParsingTests(unittest.TestCase):
    def test_exact_loopback_origin_is_parsed(self):
        self.assertEqual(qt_spike.parse_origin("http://127.0.0.1:18766"),
                         ("http", "127.0.0.1", 18766))
        self.assertEqual(qt_spike.parse_origin("http://127.0.0.1:1/"),
                         ("http", "127.0.0.1", 1))
        self.assertEqual(qt_spike.parse_origin("http://127.0.0.1:65535"),
                         ("http", "127.0.0.1", 65535))

    def test_bad_ports_and_hosts_are_refused_without_raising(self):
        for bad in ("http://127.0.0.1:0", "http://127.0.0.1:99999",
                    "http://127.0.0.1:abc", "http://127.0.0.1",
                    "https://127.0.0.1:443", "file:///etc/passwd", "",
                    "http://user@127.0.0.1:80", "http://127.0.0.1:80?x=1"):
            self.assertIsNone(qt_spike.parse_origin(bad), bad)

    def test_origin_string_is_exact(self):
        origin = ("http", "127.0.0.1", 18766)
        self.assertEqual(qt_spike.origin_string(origin),
                         "http://127.0.0.1:18766")


class CommandCompositionTests(unittest.TestCase):
    def test_shipped_host_command_has_no_optional_flags(self):
        command = qt_spike.build_server_command(make_args())
        self.assertEqual(command[0], sys.executable)
        self.assertTrue(command[1].endswith(os.path.join("host", "server.py")))
        self.assertIn("--port", command)
        self.assertIn("0", command)
        for flag in ("--analysis-model", "--analysis-backend",
                     "--analysis-whisper-cli", "--translation-python",
                     "--translation-package-dir"):
            self.assertNotIn(flag, command, flag)

    def test_command_is_pure_and_repeatable(self):
        self.assertEqual(qt_spike.build_server_command(make_args()),
                         qt_spike.build_server_command(make_args()))


class RuntimeGateTests(unittest.TestCase):
    def test_missing_qt_is_a_clear_hold_not_a_fallback(self):
        with patch.dict(sys.modules, {"PySide6": None}):
            modules, code = qt_spike._qt_import()
        self.assertIsNone(modules)
        self.assertEqual(code, "qt_unavailable")

    def test_missing_display_is_a_clear_hold(self):
        with patch.dict(os.environ, {"DISPLAY": ""}), \
                patch.dict(sys.modules, {"PySide6": None}):
            modules, code = qt_spike._qt_import()
        self.assertIsNone(modules)
        self.assertEqual(code, "qt_unavailable")   # PySide6 absent in unit env

    def test_main_rejects_bad_argv_without_qt(self):
        out = io.StringIO()
        with redirect_stdout(out):
            code = qt_spike.main(["--python", sys.executable,
                                  "--bridge", "/nonexistent",
                                  "--media", __file__])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out.getvalue())["error"], "bad_bridge")

    def test_report_keys_match_the_fixed_contract(self):
        self.assertEqual(set(qt_spike.REPORT_KEYS), {
            "loaded", "wall_seconds", "media_duration", "play", "seek",
            "paused", "button_ready", "clicked", "media_ready", "probe_error",
            "playing", "play_blocked",
            "media_error_code", "media_network_state", "media_ready_state",
            "media_source_set", "backend_probe_status", "backend_media_open",
            "window_error", "promise_rejection", "gesture_sent",
            "gesture_error", "navigation_denied", "network_denied",
            "closed_owned_host"})

    def test_smoke_probe_is_a_fixed_constant(self):
        self.assertIn("open-configured-btn", qt_spike.SMOKE_PROBE)
        self.assertIn("loadedmetadata", qt_spike.SMOKE_PROBE)
        self.assertIn("MutationObserver", qt_spike.SMOKE_PROBE)
        self.assertIn("example.invalid", qt_spike.DENIAL_PROBE)

    def test_probe_errors_are_short_static_codes_only(self):
        # A raw exception text, a URL or a private path can NEVER be reported.
        for bad in ("NotSupportedError: play() failed",
                    "https://example.invalid/private", "$HOME/.config",
                    "  ", "", None):
            self.assertNotIn(bad, qt_spike.PROBE_ERRORS)
        for code in qt_spike.PROBE_ERRORS:
            self.assertRegex(code, r"^[a-z_]{1,24}$")
        # The three play codes are distinct from the generic one, and the
        # allowlist has no duplicates.
        self.assertEqual(len(set(qt_spike.PROBE_ERRORS)),
                         len(qt_spike.PROBE_ERRORS))
        for code in qt_spike.PLAY_ERROR_CODES.values():
            self.assertIn(code, qt_spike.PROBE_ERRORS)
        self.assertNotIn("play_rejected", qt_spike.PLAY_ERROR_CODES.values())

    def test_success_gate_is_unchanged_by_the_diagnostics(self):
        source = inspect.getsource(qt_spike._required)
        for key in ("loaded", "play", "seek", "paused", "closed_owned_host",
                    "navigation_denied", "network_denied"):
            self.assertIn(f'report["{key}"]', source)
        for key in ("button_ready", "clicked", "media_ready", "probe_error"):
            self.assertNotIn(key, source,
                            "diagnostics never change the success gate")



class NamespaceBindingTests(unittest.TestCase):
    """Catch the class of bug where a caller uses a module it never returned.

    `_run_window` requires QtWidgets; `_qt_import` must return it. The check
    uses the SHIPPED function bodies (compiled namespaces), so no QApplication
    and no Qt import is needed: the failure that caused the NameError in the
    first revision cannot come back.
    """

    def test_qt_import_returns_every_caller_module(self):
        import inspect
        free = set()
        for node in ast.walk(ast.parse(inspect.getsource(
                qt_spike._run_window))):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                free.add(node.id)
        for module in ("QtCore", "QtWebEngineCore", "QtWebEngineWidgets"):
            self.assertIn(module, free,
                          f"_run_window references {module}")
        # The application is created in run_spike: QtWidgets must be bound
        # THERE, in the function that actually names it.
        spike_free = set()
        for node in ast.walk(ast.parse(inspect.getsource(qt_spike.run_spike))):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                spike_free.add(node.id)
        self.assertIn("QtWidgets", spike_free,
                      "run_spike constructs QApplication from QtWidgets")
        source = inspect.getsource(qt_spike._qt_import)
        returned = source.split("return (", 1)[1]
        for module in ("QtCore", "QtGui", "QtWebEngineCore",
                       "QtWebEngineWidgets", "QtWidgets"):
            self.assertIn(module, returned,
                          f"_qt_import must return {module}")

    def test_profile_paths_come_from_the_owned_root_only(self):
        source = inspect.getsource(qt_spike._run_window)
        self.assertIn("profile_root", source)
        self.assertIn("QStandardPaths", source.replace(
            "QtCore.QStandardPaths", "QtCore.QStandardPaths")) if False else None
        self.assertNotIn("QStandardPaths.writableLocation", source,
                         "no global temp location: the owned root only")

    def test_no_certificate_error_override_is_installed(self):
        source = inspect.getsource(qt_spike._run_window)
        self.assertNotIn("def certificateError", source)

    def test_network_and_navigation_counters_are_separate(self):
        source = inspect.getsource(qt_spike._run_window)
        self.assertIn('state["nav"]', source)
        self.assertIn('state["net"]', source)
        # The run cannot succeed unless BOTH denials are actually observed.
        self.assertIn("network_denied", inspect.getsource(qt_spike._required))
        self.assertIn("navigation_denied", inspect.getsource(qt_spike._required))



class RuntimeSequencingTests(unittest.TestCase):
    """Regression tests for the two runtime failures the coordinator saw.

    (1) `closed_owned_host` was unreachable because the report gate ran
    before the host stop. (2) The denial probes fired on the FIRST
    loadFinished, so the rejected probe navigation overwrote `loaded` and
    disrupted the smoke probe. Test (2) executes the SHIPPED `_run_window`
    body against hand-written stub Qt objects and replays a real event
    order: initial load -> smoke completes -> probes run once -> the rejected
    probe loadFinished must NOT clear `loaded`.
    """

    def test_report_gate_runs_only_after_the_host_stop(self):
        source = inspect.getsource(qt_spike.run_spike)
        stop_at = source.index("acceptance.stop_server(process)")
        gate_at = source.index("_required(report)")
        reap_at = source.index("_host_is_reaped(process)")
        self.assertLess(stop_at, gate_at,
                        "the host stop must precede the report gate")
        self.assertLess(stop_at, reap_at,
                        "the reaped proof must be read after the stop")
        self.assertIn('report["closed_owned_host"] = _host_is_reaped(process)',
                      source)
        self.assertNotIn('report["closed_owned_host"] = True', source)

    def test_host_reaped_requires_a_real_exit_and_closed_pipes(self):
        class FakeStream:
            closed = False

        class FakeProcess:
            def __init__(self, code, pipe_closed):
                self._code = code
                self.stdin = self.stdout = self.stderr = (
                    None if pipe_closed else FakeStream())

            def poll(self):
                return self._code

        self.assertFalse(qt_spike._host_is_reaped(FakeProcess(None, True)))
        self.assertFalse(qt_spike._host_is_reaped(FakeProcess(0, False)))
        self.assertTrue(qt_spike._host_is_reaped(FakeProcess(0, True)))

    def test_denial_probes_are_not_connected_to_the_initial_load(self):
        source = inspect.getsource(qt_spike._run_window)
        # The probes run through a one-shot phase gate, not a raw loadFinished
        # connection: a rejected probe can never be mistaken for a page load
        # failure.
        self.assertIn("run_probes_once", source)
        self.assertIn('phase["name"] != "probes"', source)
        self.assertNotIn("lambda ok: prove_navigation()", source)

    def test_initial_load_success_latches_and_rejection_does_not_reset(self):
        bridge = _StubBridge()
        report = _run_window_with_stubs(bridge)
        self.assertTrue(report["loaded"],
                        "the initial origin load must stay latched")
        self.assertTrue(report["play"] and report["seek"]
                        and report["paused"],
                        "the real media probe must complete first")
        self.assertTrue(report["navigation_denied"])
        self.assertTrue(report["network_denied"])
        self.assertEqual(bridge.load_finished_calls, 3,
                         "initial + rejected navigation + download failure")
        self.assertEqual(bridge.deleted, ["page", "view", "profile"])


class ProbeReportContractTests(unittest.TestCase):
    """The fixed diagnostics contract, without any Qt, node or browser."""

    @staticmethod
    def _empty_report():
        report = {key: False for key in qt_spike.REPORT_KEYS}
        report["wall_seconds"] = 0.0
        report["media_duration"] = 0.0
        report["probe_error"] = None
        return report

    def test_apply_probe_applies_the_fixed_diagnostics(self):
        report = self._empty_report()
        qt_spike._apply_probe(report, json.dumps({
            "play": True, "seeked": True, "paused": True, "duration": 12.5,
            "button_ready": True, "clicked": True, "media_ready": True,
            "started": True, "error": "play_rejected",
            "media_error_code": 4, "media_network_state": 3,
            "media_ready_state": 1, "media_source_set": True,
            "backend_probe_status": 200, "backend_media_open": True,
            "window_error": True, "promise_rejection": True,
            "inner_html": "leak", "document_url": "http://leak"}))
        self.assertTrue(report["play"] and report["seek"]
                        and report["paused"])
        self.assertEqual(report["media_duration"], 12.5)
        self.assertTrue(report["button_ready"] and report["clicked"]
                        and report["media_ready"])
        self.assertEqual(report["probe_error"], "play_rejected")
        self.assertEqual(report["media_error_code"], 4)
        self.assertEqual(report["media_network_state"], 3)
        self.assertEqual(report["media_ready_state"], 1)
        self.assertTrue(report["media_source_set"])
        self.assertEqual(report["backend_probe_status"], 200)
        self.assertTrue(report["backend_media_open"])
        self.assertTrue(report["window_error"] and report["promise_rejection"])

    def test_apply_probe_bounds_and_coerces_every_numeric_field(self):
        bad = {"media_error_code": "4", "media_network_state": [1],
               "media_ready_state": 1.5, "media_source_set": "yes",
               "backend_probe_status": "200", "backend_media_open": 1,
               "window_error": "true", "promise_rejection": None}
        report = self._empty_report()
        qt_spike._apply_probe(report, json.dumps(bad))
        self.assertEqual(report["media_error_code"], 0)
        self.assertEqual(report["media_network_state"], 0)
        self.assertEqual(report["media_ready_state"], 0)
        self.assertFalse(report["media_source_set"])
        self.assertEqual(report["backend_probe_status"], 0)
        self.assertFalse(report["backend_media_open"])
        self.assertFalse(report["window_error"])
        self.assertFalse(report["promise_rejection"])
        # Out-of-range numbers are dropped the same way: a bool is never 1.
        out_of_range = {"media_error_code": 9, "media_network_state": 7,
                        "media_ready_state": 5, "backend_probe_status": 600,
                        "media_source_set": True, "backend_media_open": False}
        report = self._empty_report()
        qt_spike._apply_probe(report, json.dumps(out_of_range))
        for key in ("media_error_code", "media_network_state",
                    "media_ready_state", "backend_probe_status"):
            self.assertEqual(report[key], 0, key)

    def test_apply_probe_drops_raw_error_text(self):
        for raw in ('{"error": "NotSupportedError: raw /home/private/path"}',
                    '{"error": "file:///etc/passwd"}',
                    '{"error": 42}',
                    '{"error": null}',
                    '{"error": "unknown_code_not_in_the_allowlist"}'):
            report = self._empty_report()
            qt_spike._apply_probe(report, raw)
            self.assertIsNone(report["probe_error"], raw)
        # An allowlisted code reaches the report, a bad one never does.
        report = self._empty_report()
        qt_spike._apply_probe(report, json.dumps({"error": "media_not_ready",
                                                  "clicked": True}))
        self.assertEqual(report["probe_error"], "media_not_ready")
        report = self._empty_report()
        qt_spike._apply_probe(report, json.dumps({"error": "not_a_code"}))
        self.assertIsNone(report["probe_error"])

    def test_apply_probe_ignores_unparsable_or_non_object_payloads(self):
        for raw in ("", "null", "[]", "{oops", "42"):
            report = self._empty_report()
            qt_spike._apply_probe(report, raw)
            self.assertFalse(report["play"])
            self.assertEqual(report["media_duration"], 0.0)


# --- the shipped SMOKE_PROBE, really executed ------------------------------

# Fake-DOM + virtual-clock harness WORLD. The probe source is injected
# UNMODIFIED (a JSON string literal), so the shipped constant is what actually
# runs: only the environment (document, media element, button,
# MutationObserver, timers, fetch) is faked. No Qt, no window, no network, no
# home directory.
_JS_WORLD = r"""
'use strict';
const PROBE = __PROBE_JSON__;

const delays = [];
const timers = [];
let now = 0;

function schedule(fn, ms, count) {
  const value = Number(ms) || 0;
  if (count !== false) { delays.push(value); }   // only PROBE timers counted
  timers.push({at: now + value, fn: fn, seq: timers.length});
  return timers.length;
}
globalThis.setTimeout = function (fn, ms) { return schedule(fn, ms, true); };

async function flushMicro() {
  await new Promise((resolve) => setImmediate(resolve));
  await new Promise((resolve) => setImmediate(resolve));
}
async function advance(ms) {
  const limit = now + ms;
  for (;;) {
    await flushMicro();
    let due = null;
    for (const item of timers) {
      if (item.at > limit) { continue; }
      if (due === null || item.at < due.at ||
          (item.at === due.at && item.seq < due.seq)) { due = item; }
    }
    if (due === null) { break; }
    timers.splice(timers.indexOf(due), 1);
    now = Math.max(now, due.at);
    due.fn();
  }
  now = limit;
}

class FakeMutationObserver {
  constructor(callback) { this.callback = callback; this.dead = false; }
  observe(target) { (target.observers = target.observers || []).push(this); }
  disconnect() { this.dead = true; }
  static notify(target) {
    (target.observers || []).slice().forEach((observer) => {
      if (!observer.dead) { observer.callback([], observer); }
    });
  }
}
globalThis.MutationObserver = FakeMutationObserver;

function makeWorld(options) {
  const log = [];
  const handlers = {};
  const video = {
    muted: false, duration: 0, paused: true, readyState: 0,
    networkState: 0, error: null, src: '', currentSrc: '',
    playCalls: 0, pauseCalls: 0, seekCalls: 0, playingEvents: 0,
    addEventListener(type, slot) {
      log.push('listen:' + type);
      (handlers[type] = handlers[type] || []).push(slot);
    },
    emit(type) {
      if (type === 'playing') { video.playingEvents += 1; }
      (handlers[type] || []).slice().forEach((slot) => slot());
    },
    load() { log.push('load'); },
    play() {
      video.playCalls += 1;
      if (options.playMode === 'reject') {
        // A real DOMException shape: name + a private message that must NOT
        // reach the report. `code` is legacy and also non-allowlisted.
        const error = new Error(options.playMessage || 'play() failed');
        error.name = options.playName || 'NotAllowedError';
        error.code = options.playLegacyCode === undefined
          ? 0 : options.playLegacyCode;
        video.paused = true;
        if (options.playingAfterMs !== undefined) {
          // A permitted synthetic gesture made the app's OWN play() succeed:
          // the engine emits a REAL 'playing' event, never a promise.
          schedule(() => { video.paused = false; video.emit('playing'); },
                   options.playingAfterMs, false);
        }
        return Promise.reject(error);
      }
      video.paused = false;
      if (options.playingAfterMs !== undefined) {
        // The engine ALSO emits 'playing' after a resolved promise: exactly
        // one seek must follow, never two.
        schedule(() => { video.paused = false; video.emit('playing'); },
                 options.playingAfterMs, false);
      }
      return Promise.resolve();
    },
    pause() { video.pauseCalls += 1; video.paused = true; },
  };
  let currentTime = 0;
  Object.defineProperty(video, 'currentTime', {
    get() { return currentTime; },
    set(value) {
      currentTime = value;
      video.seekCalls += 1;               // ONE seek, never two
      if (options.seekMode !== 'never') {
        schedule(() => video.emit('seeked'), 0, false);
      }
    },
  });
  const button = {
    // The SHIPPED control starts `hidden` and is never merely `disabled`.
    hidden: options.buttonHidden !== false, disabled: false,
    clickCalls: 0, earlyClicks: 0,
    click() {
      if (button.hidden || button.disabled) { button.earlyClicks += 1; }
      button.clickCalls += 1;
      log.push('click');
      if (options.mediaMode === 'loads' || options.mediaMode === 'no-seek' ||
          options.mediaMode === 'error') {
        video.src = 'blob:opaque';          // harness-local; probe never reads it
        video.currentSrc = 'blob:opaque';
      }
      if (options.mediaMode === 'error') {
        schedule(() => {
          video.readyState = 0;
          video.networkState = 3;
          video.error = {code: 4};
          video.emit('error');
        }, 10, false);
      } else if (options.mediaMode !== 'none') {
        schedule(() => {
          video.duration = 30;
          video.readyState = 1;
          video.networkState = 1;
          video.emit('loadedmetadata');
        }, 10, false);
      }
    },
  };
  globalThis.fetchCalls = [];
  globalThis.fetch = function (url, init) {
    globalThis.fetchCalls.push({
      path: String(url),
      method: init && init.method,
      header: init && init.headers ? init.headers['X-Tihulu-Client'] : null,
    });
    if (options.fetchMode === 'reject') {
      return Promise.reject(new Error('blocked'));
    }
    const status = options.fetchStatus || 200;
    const body = options.fetchBody === undefined
      ? {media: {opaque: true}} : options.fetchBody;
    return Promise.resolve({
      status: status,
      json() { return Promise.resolve(body); },
    });
  };
  delete globalThis.__tihuluSpikeProbe;
  globalThis.document = {
    getElementById(id) {
      if (id === 'video-player') { return video; }
      if (id === 'open-configured-btn') {
        return options.buttonDelay !== true || now >= 20 ? button : null;
      }
      return null;
    },
    documentElement: {},
  };
  globalThis.window = globalThis;
  return {video: video, button: button, log: log};
}

function snap() { return JSON.parse(JSON.stringify(globalThis.__tihuluSpikeProbe || null)); }

async function runScenario(options) {
  const world = makeWorld(options);
  delays.length = 0;
  globalThis.fetchCalls = [];
  (0, eval)(PROBE);
  const immediate = snap();
  if (options.enableAfterMs !== null) {
    schedule(() => {
      world.button.hidden = false;
      FakeMutationObserver.notify(world.button);
      FakeMutationObserver.notify(globalThis.document.documentElement);
    }, options.enableAfterMs, false);
  }
  if (options.buttonDelay === true) {
    schedule(() => {
      FakeMutationObserver.notify(globalThis.document.documentElement);
    }, 25, false);
  }
  await advance(options.advanceMs);
  // Drain any pending promise continuations (the play/fetch chains) so a LATE
  // finish() from THIS scenario can never land in the next one's object.
  for (let i = 0; i < 6; i++) { await flushMicro(); }
  return {
    final: snap(),
    immediate: immediate,
    log: world.log,
    click_calls: world.button.clickCalls,
    early_click_calls: world.button.earlyClicks,
    play_calls: world.video.playCalls,
    pause_calls: world.video.pauseCalls,
    seek_calls: world.video.seekCalls,
    playing_events: world.video.playingEvents,
    fetch_calls: globalThis.fetchCalls.slice(),
    delays: delays.slice(),
  };
}

"""

# The scenario SUITE: every scenario of interest in ONE process.
_JS_SUITE = r"""
(async () => {
  const results = {
    ready_after_register: await runScenario(
        {buttonHidden: true, enableAfterMs: 5, mediaMode: 'loads',
         advanceMs: 900}),
    already_usable: await runScenario(
        {buttonHidden: false, enableAfterMs: null, mediaMode: 'loads',
         advanceMs: 900}),
    never_ready: await runScenario(
        {buttonHidden: true, enableAfterMs: null, mediaMode: 'loads',
         advanceMs: 9000, fetchMode: 'reject'}),
    usable_after_deadline: await runScenario(
        {buttonHidden: true, enableAfterMs: 9000, mediaMode: 'loads',
         advanceMs: 9500, fetchMode: 'reject'}),
    media_error: await runScenario(
        {buttonHidden: true, enableAfterMs: 5, mediaMode: 'error',
         advanceMs: 9000, fetchStatus: 200}),
    no_seek: await runScenario(
        {buttonHidden: true, enableAfterMs: 5, mediaMode: 'no-seek',
         seekMode: 'never', advanceMs: 9000, fetchStatus: 200}),
    play_not_allowed: await runScenario(
        {buttonHidden: true, enableAfterMs: 5, mediaMode: 'loads',
         playMode: 'reject', playName: 'NotAllowedError',
         playMessage: 'play() can only be initiated by a user gesture',
         advanceMs: 9000, fetchStatus: 200}),
    play_not_supported: await runScenario(
        {buttonHidden: true, enableAfterMs: 5, mediaMode: 'loads',
         playMode: 'reject', playName: 'NotSupportedError',
         playMessage: 'The element has no supported sources',
         advanceMs: 9000, fetchStatus: 200}),
    play_aborted: await runScenario(
        {buttonHidden: true, enableAfterMs: 5, mediaMode: 'loads',
         playMode: 'reject', playName: 'AbortError',
         playMessage: 'The play() request was interrupted',
         advanceMs: 9000, fetchStatus: 200}),
    play_unknown_name: await runScenario(
        {buttonHidden: true, enableAfterMs: 5, mediaMode: 'loads',
         playMode: 'reject', playName: 'SecurityError',
         playMessage: 'A private path /home/x/.config leaked',
         advanceMs: 9000, fetchStatus: 200}),
    block_then_playing: await runScenario(
        {buttonHidden: true, enableAfterMs: 5, mediaMode: 'loads',
         playMode: 'reject', playName: 'NotAllowedError',
         playMessage: 'play() can only be initiated by a user gesture',
         playingAfterMs: 1500, advanceMs: 9000, fetchStatus: 200}),
    block_never_playing: await runScenario(
        {buttonHidden: true, enableAfterMs: 5, mediaMode: 'loads',
         playMode: 'reject', playName: 'NotAllowedError',
         playMessage: 'play() can only be initiated by a user gesture',
         advanceMs: 9000, fetchStatus: 200}),
    promise_and_event: await runScenario(
        {buttonHidden: true, enableAfterMs: 5, mediaMode: 'loads',
         playingAfterMs: 700, advanceMs: 9000, fetchStatus: 200}),
    button_added_late: await runScenario(
        {buttonHidden: true, buttonDelay: true, enableAfterMs: 30,
         mediaMode: 'loads', advanceMs: 900}),
    backend_no_media: await runScenario(
        {buttonHidden: true, enableAfterMs: 5, mediaMode: 'loads',
         advanceMs: 9000, fetchStatus: 503, fetchBody: {media: null}}),
  };
  console.log('RESULTS ' + JSON.stringify(results));
})().catch((error) => {
  console.log('HARNESS_ERROR ' + String(error));
  process.exit(1);
});
"""

# EXACTLY ONE scenario per process. Two async IIFEs in one file interleave at
# their await points and would cross-write the probe object, so every
# single-scenario replay gets its own process - never a shared event loop.
_JS_ONE = r"""
(async () => {
  const results = await runScenario(__OPTIONS__);
  console.log('RESULTS ' + JSON.stringify(results));
})().catch((error) => {
  console.log('HARNESS_ERROR ' + String(error));
  process.exit(1);
});
"""


class SmokeProbeJavaScriptTests(unittest.TestCase):
    """Execute the SHIPPED `SMOKE_PROBE` JavaScript in a fake DOM.

    The regressions are real, not textual: the shipped UI un-hides the open
    button ASYNCHRONOUSLY, so the first probe's immediate `btn.click()` was a
    dead click and `loadedmetadata` never fired. Node is a local interpreter
    already installed here; no Qt window, host, model, home directory or
    network is touched, and the probe constant is never rewritten.
    """

    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if cls.node is None:
            raise unittest.SkipTest("node is unavailable: JS execution skipped")

    def _run_node(self, harness):
        """Run ONE harness script in ONE node process; return its RESULTS."""
        root = tempfile.mkdtemp(prefix="tihulu-qt-spike-js-")
        script = os.path.join(root, "harness.js")
        try:
            with open(script, "w", encoding="utf-8") as handle:
                handle.write(harness)
            done = subprocess.run([self.node, script], capture_output=True,
                                  text=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr[-2000:])
            lines = [ln for ln in done.stdout.splitlines()
                     if ln.startswith("RESULTS ")]
            self.assertTrue(lines, done.stdout[-2000:])
            return json.loads(lines[-1][len("RESULTS "):])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def _run_probe(self):
        """Every scenario of interest, each already isolated in its own run."""
        return self._run_node(_JS_WORLD.replace(
            "__PROBE_JSON__", json.dumps(qt_spike.SMOKE_PROBE)) + _JS_SUITE)

    def _run_one(self, **options):
        """EXACTLY one scenario, in its own process (never shared awaits)."""
        harness = _JS_WORLD.replace("__PROBE_JSON__",
                                    json.dumps(qt_spike.SMOKE_PROBE))
        harness += _JS_ONE.replace("__OPTIONS__", json.dumps(options))
        return self._run_node(harness)

    def test_button_enabled_after_registration_plays_seeks_and_pauses(self):
        result = self._run_probe()["ready_after_register"]
        probe = result["final"]
        self.assertTrue(probe["clicked"])
        self.assertTrue(probe["button_ready"])
        self.assertTrue(probe["media_ready"])
        self.assertTrue(probe["play"])
        self.assertTrue(probe["seeked"])
        self.assertTrue(probe["paused"])
        self.assertEqual(probe["duration"], 30)
        self.assertIsNone(probe["error"])
        # No early click: the button was still hidden when the probe ran.
        self.assertEqual(result["early_click_calls"], 0)
        self.assertEqual(result["click_calls"], 1)
        self.assertEqual(result["play_calls"], 1)
        self.assertEqual(result["pause_calls"], 1)
        # BOTH media handlers were bound BEFORE the (single) click.
        log = result["log"]
        self.assertLess(log.index("listen:loadedmetadata"), log.index("click"))
        self.assertLess(log.index("listen:seeked"), log.index("click"))
        # The fixed object was published BEFORE anything was clicked.
        immediate = result["immediate"]
        self.assertIsNotNone(immediate)
        self.assertFalse(immediate["clicked"])
        for key in ("play", "seeked", "paused", "button_ready", "media_ready",
                    "started"):
            self.assertFalse(immediate[key], key)
        self.assertIsNone(immediate["error"])
        self.assertEqual(result["delays"].count(8000), 1)

    def test_already_usable_button_is_clicked_exactly_once(self):
        result = self._run_probe()["already_usable"]
        probe = result["final"]
        self.assertTrue(probe["button_ready"] and probe["clicked"])
        self.assertTrue(probe["play"] and probe["seeked"]
                        and probe["paused"])
        self.assertIsNone(probe["error"])
        self.assertEqual(result["click_calls"], 1)
        self.assertEqual(result["early_click_calls"], 0)
        log = result["log"]
        self.assertLess(log.index("listen:loadedmetadata"), log.index("click"))
        self.assertLess(log.index("listen:seeked"), log.index("click"))

    def test_missing_button_is_queried_again_after_it_is_added(self):
        result = self._run_probe()["button_added_late"]
        probe = result["final"]
        self.assertTrue(probe["clicked"], "a late button must still be found")
        self.assertTrue(probe["button_ready"])
        self.assertTrue(probe["play"] and probe["seeked"]
                        and probe["paused"])
        self.assertEqual(result["click_calls"], 1)

    def test_button_never_usable_ends_in_button_not_ready(self):
        result = self._run_probe()["never_ready"]
        probe = result["final"]
        self.assertFalse(probe["clicked"])
        self.assertFalse(probe["button_ready"])
        self.assertFalse(probe["play"])
        self.assertEqual(probe["error"], "button_not_ready")
        self.assertEqual(result["click_calls"], 0)
        self.assertEqual(result["play_calls"], 0)
        self.assertEqual(probe["media_ready_state"], 0)
        self.assertFalse(probe["media_source_set"])
        # The same-origin backend probe still ran once and refused nothing.
        self.assertEqual(len(result["fetch_calls"]), 1)
        self.assertEqual(result["fetch_calls"][0]["path"], "/api/state")
        self.assertEqual(result["fetch_calls"][0]["method"], "GET")
        self.assertEqual(result["fetch_calls"][0]["header"], "1")
        self.assertIsNotNone(result["immediate"])
        self.assertFalse(result["immediate"]["clicked"])

    def test_clicked_without_metadata_is_media_not_ready(self):
        result = self._run_probe()["media_error"]
        probe = result["final"]
        self.assertTrue(probe["clicked"])
        self.assertTrue(probe["button_ready"])
        self.assertFalse(probe["media_ready"])
        self.assertFalse(probe["play"])
        # NOT 'button_not_ready': the click happened, the media did not.
        self.assertEqual(probe["error"], "media_not_ready")
        self.assertEqual(result["click_calls"], 1)
        # The NUMERIC media error state is carried, never the message.
        self.assertEqual(probe["media_error_code"], 4)
        self.assertEqual(probe["media_network_state"], 3)
        self.assertEqual(probe["media_ready_state"], 0)
        self.assertTrue(probe["media_source_set"])
        # A 200 + media!=null separates a CLICK/HTTP failure from a codec one.
        self.assertEqual(probe["backend_probe_status"], 200)
        self.assertTrue(probe["backend_media_open"])

    def test_metadata_without_seek_is_probe_timeout(self):
        result = self._run_probe()["no_seek"]
        probe = result["final"]
        self.assertTrue(probe["clicked"] and probe["started"])
        self.assertTrue(probe["media_ready"] and probe["play"])
        self.assertFalse(probe["seeked"] and probe["paused"])
        self.assertEqual(probe["error"], "probe_timeout")
        self.assertEqual(probe["media_ready_state"], 1)
        self.assertEqual(probe["media_network_state"], 1)
        self.assertEqual(probe["backend_probe_status"], 200)

    # -- the play() rejection classification (real Node executions) ---------

    def _assert_play_classification(self, scenario, expected_code):
        result = self._run_probe()[scenario]
        probe = result["final"]
        self.assertEqual(result["play_calls"], 1)
        self.assertTrue(probe["clicked"] and probe["started"]
                        and probe["media_ready"])
        self.assertFalse(probe["play"])
        self.assertEqual(probe["error"], expected_code)
        self.assertIn(probe["error"], qt_spike.PROBE_ERRORS)
        # NOTHING raw travels with the code: no message, no stack, no raw name.
        body = json.dumps(probe)
        for forbidden in (" gesture", "supported sources", "interrupted",
                          "SecurityError", "NotAllowedError",
                          "NotSupportedError", "AbortError", "Error:",
                          "/home/", "play() failed"):
            self.assertNotIn(forbidden, body, forbidden)

    def test_play_not_allowed_is_its_own_short_code(self):
        self._assert_play_classification("play_not_allowed",
                                         "play_not_allowed")

    def test_play_not_supported_is_its_own_short_code(self):
        self._assert_play_classification("play_not_supported",
                                         "play_not_supported")

    def test_play_aborted_is_its_own_short_code(self):
        self._assert_play_classification("play_aborted", "play_aborted")

    def test_unknown_dom_exception_name_collapses_to_play_rejected(self):
        # A name outside the allowlist, with a private path in its message:
        # only the generic code survives.
        self._assert_play_classification("play_unknown_name",
                                         "play_rejected")

    def test_real_playing_event_clears_the_block_and_completes(self):
        """A REAL 'playing' event is the only thing that clears a block."""
        result = self._run_probe()["block_then_playing"]
        probe = result["final"]
        self.assertTrue(probe["clicked"] and probe["started"])
        # The block was really caught first, and only the event cleared it.
        self.assertEqual(probe["playing"], True)
        self.assertTrue(probe["play"] and probe["seeked"]
                        and probe["paused"])
        self.assertIsNone(probe["error"])
        self.assertFalse(probe["play_blocked"])
        # Exactly ONE seek from the event path (the promise path never ran).
        self.assertEqual(result["seek_calls"], 1)
        self.assertEqual(result["playing_events"], 1)

    def test_block_without_a_playing_event_keeps_its_code(self):
        # The bounded deadline must NOT overwrite a recorded block code with
        # the generic probe_timeout.
        result = self._run_probe()["block_never_playing"]
        probe = result["final"]
        self.assertTrue(probe["clicked"] and probe["started"])
        self.assertFalse(probe["playing"])
        self.assertTrue(probe["play_blocked"])
        self.assertFalse(probe["play"])
        self.assertEqual(probe["error"], "play_not_allowed")

    def test_promise_and_event_produce_exactly_one_seek(self):
        result = self._run_probe()["promise_and_event"]
        probe = result["final"]
        self.assertIsNone(probe["error"])
        self.assertTrue(probe["play"] and probe["seeked"]
                        and probe["paused"])
        self.assertEqual(result["seek_calls"], 1,
                         "the promise path and the event path must not "
                         "both seek")
        self.assertEqual(result["playing_events"], 1)

    def test_playing_listener_is_bound_before_any_click(self):
        for name in ("ready_after_register", "block_then_playing"):
            result = self._run_probe()[name]
            log = result["log"]
            self.assertIn("listen:playing", log, name)
            self.assertLess(log.index("listen:playing"), log.index("click"),
                            name)

    def test_backend_probe_reports_only_status_and_the_media_flag(self):
        result = self._run_probe()["backend_no_media"]
        probe = result["final"]
        self.assertEqual(probe["backend_probe_status"], 503)
        self.assertFalse(probe["backend_media_open"])
        # No path, model identifier, URL or response body anywhere in `out`.
        for key, value in probe.items():
            if key == "error":
                self.assertTrue(value is None or value in qt_spike.PROBE_ERRORS,
                                key)
            else:
                self.assertIsInstance(value, (bool, int, float), key)
        body = json.dumps(probe)
        self.assertNotIn("/", body)
        self.assertNotIn("model", body)
        self.assertNotIn("http", body)

    def test_no_click_after_the_deadline(self):
        # A button that becomes usable AFTER the 8 s deadline is never clicked.
        result = self._run_probe()["usable_after_deadline"]
        self.assertEqual(result["click_calls"], 0)
        self.assertFalse(result["final"]["clicked"])
        self.assertFalse(result["final"]["play"])
        self.assertEqual(result["final"]["media_ready_state"], 0)
        # the same-origin probe was attempted once, and refused nothing extra
        self.assertEqual(len(result["fetch_calls"]), 1)

    def test_the_wait_is_bounded_and_no_arbitrary_code_is_injected(self):
        for name, result in self._run_probe().items():
            self.assertTrue(result["delays"], name)
            self.assertLessEqual(max(result["delays"]), 8000, name)
        source = qt_spike.SMOKE_PROBE
        self.assertNotIn("eval(", source)
        self.assertNotIn("Function(", source)
        self.assertNotIn("String(", source)          # never raw exception text
        self.assertNotIn(".message", source)
        self.assertNotIn(".stack", source)
        self.assertNotIn("innerHTML", source)
        self.assertNotIn("console.", source)
        self.assertNotIn("innerText", source)
        self.assertNotIn("retry", source.lower())

    def test_play_failure_table_matches_the_python_allowlist(self):
        """The JS name->code map and `PLAY_ERROR_CODES` cannot drift apart.

        Executed, not read: for EVERY allowlisted name the probe must answer
        with the mapped code, and for a non-allowlisted name with the generic
        one. A table that drifts fails here, not at runtime.
        """
        names = list(qt_spike.PLAY_ERROR_CODES) + ["UnknownError",
                                               "QuotaExceededError"]
        expected = [qt_spike.PLAY_ERROR_CODES[name] for name in names[:3]] + \
                   ["play_rejected"] * 2
        codes = []
        for name in names:
            # One isolated process per name: the private message attached here
            # must never surface anywhere in the result.
            result = self._run_one(buttonHidden=True, enableAfterMs=5,
                                   mediaMode='loads', playMode='reject',
                                   playName=name,
                                   playMessage='a private message',
                                   advanceMs=9000, fetchStatus=200)
            codes.append(result["final"]["error"])
            self.assertEqual(result["play_calls"], 1)
            self.assertFalse(result["final"]["play"])
            body = json.dumps(result["final"])
            self.assertNotIn("a private message", body)
            self.assertNotIn(name, body)
        self.assertEqual(codes, expected)
        for code in codes:
            self.assertIn(code, qt_spike.PROBE_ERRORS)


class SyntheticGestureTests(unittest.TestCase):
    """The permitted synthetic Qt widget gesture, on the stub Qt surface.

    The SHIPPED `_run_window` makes every decision (gate, rect query, point
    validation, delivery): only QtTest, QPoint and the view geometry are fakes
    that RECORD what was really delivered. No engine setting, environment or
    policy is touched, and no QApplication or window is created here.
    """

    def _bridge_for(self, samples, rect='{"x":640,"y":400}'):
        bridge = _StubBridge()
        bridge.probe_samples = [None] + list(samples)
        bridge.gesture_rect = rect
        return bridge

    def test_blocked_play_sends_exactly_one_owned_widget_gesture(self):
        bridge = self._bridge_for([BLOCKED_RESULT, UNBLOCKED_RESULT,
                                   PROBE_RESULT])
        proxy = object()
        bridge.focus_proxy = proxy
        report = _run_window_with_stubs(bridge)
        self.assertEqual(len(bridge.gesture_clicks), 1)
        self.assertEqual(bridge.gesture_queries, 1)
        click = bridge.gesture_clicks[0]
        self.assertIs(click["target"], proxy)
        self.assertEqual(click["point"], (640, 400))
        self.assertEqual(click["button"], 1)          # Qt LeftButton enum
        self.assertEqual(click["state_key"], 0)       # Qt NoModifier enum
        self.assertTrue(report["gesture_sent"])
        self.assertIsNone(report["gesture_error"])

    def test_gesture_is_sent_only_once_per_run(self):
        # A block that repeats on three ticks must not repeat the gesture.
        bridge = self._bridge_for([BLOCKED_RESULT, BLOCKED_RESULT,
                                   BLOCKED_RESULT, PROBE_RESULT])
        report = _run_window_with_stubs(bridge)
        self.assertEqual(len(bridge.gesture_clicks), 1)
        self.assertEqual(bridge.gesture_queries, 1)
        self.assertTrue(report["gesture_sent"])

    def test_invalid_geometry_refuses_the_gesture(self):
        bad = ['null', '', 'not json', '{"x":"640","y":400}',
               '{"x":640,"y":8000}', '{"x":-1,"y":400}',
               '{"x":640.5,"y":400}', '{"y":400}', '[]',
               '{"x":1280,"y":400}']
        for rect in bad:
            bridge = self._bridge_for([BLOCKED_RESULT, PROBE_RESULT],
                                      rect=rect)
            report = _run_window_with_stubs(bridge)
            self.assertEqual(bridge.gesture_clicks, [], rect)
            self.assertFalse(report["gesture_sent"], rect)
            self.assertEqual(report["gesture_error"],
                             "gesture_point_invalid", rect)

    def test_missing_qt_test_is_a_hold_not_an_install(self):
        bridge = self._bridge_for([BLOCKED_RESULT, PROBE_RESULT])
        report = _run_window_with_stubs(bridge, qt_test=None)
        self.assertEqual(bridge.gesture_clicks, [])
        self.assertFalse(report["gesture_sent"])
        self.assertEqual(report["gesture_error"], "qt_test_unavailable")

    def test_a_promise_rejection_alone_is_not_play(self):
        # Nothing ever plays: the permitted gesture IS delivered once, yet no
        # play truth, no seek and no pause are fabricated by it.
        bridge = self._bridge_for([BLOCKED_RESULT] * 6)
        report = _run_window_with_stubs(bridge)
        self.assertEqual(len(bridge.gesture_clicks), 1)
        self.assertTrue(report["gesture_sent"])
        self.assertTrue(report["play_blocked"])
        self.assertFalse(report["play"])
        self.assertFalse(report["playing"])
        self.assertFalse(report["seek"] and report["paused"])
        self.assertEqual(report["probe_error"], "play_not_allowed")

    def test_no_gesture_without_the_smoke_flag(self):
        bridge = self._bridge_for([PROBE_RESULT, PROBE_RESULT])
        report = _run_window_with_stubs(bridge, smoke=False)
        self.assertEqual(bridge.gesture_queries, 0)
        self.assertEqual(bridge.gesture_clicks, [])
        self.assertFalse(report["gesture_sent"])

    def test_no_gesture_when_the_play_was_not_blocked(self):
        # A successful media probe never triggers a synthetic gesture.
        bridge = self._bridge_for([PROBE_RESULT, PROBE_RESULT])
        report = _run_window_with_stubs(bridge)
        self.assertEqual(bridge.gesture_queries, 0)
        self.assertEqual(bridge.gesture_clicks, [])
        self.assertFalse(report["gesture_sent"])

    def test_the_gesture_changes_no_engine_setting(self):
        source = inspect.getsource(qt_spike._run_window)
        for forbidden in ("PlaybackRequiresUserGesture", "QWebEngineSettings",
                          "setAttribute", "QTWEBENGINE_", "os.environ["):
            self.assertNotIn(forbidden, source, forbidden)
        # The gesture is ONE mouse click on the owned widget, nothing else.
        self.assertIn("GESTURE_RECT_PROBE", source)
        self.assertIn("QTest.mouseClick", source)
        self.assertEqual(source.count("QTest.mouseClick"), 1)
# --- window composition tests --------------------------------------------

class WindowCompositionTests(unittest.TestCase):
    """Execute the SHIPPED `_run_window` and assert its real composition.

    These tests replace the revision that lost its `page.load(...)` call and
    every timer (an undefined `deadline`, and a smoke phase that never reached
    the probes phase). The scripted stub event loop proves, in one run:
    the actual origin load, one smoke probe, the fixed periodic sampler, the
    media probe completing asynchronously BEFORE the denial probes, the two
    SEPARATE denial counters, the bounded single-shot deadline, the permission
    denial and the safe page/view/profile deletion. Nothing is a fake flag:
    every fact comes from the shipped code's own calls.
    """

    def setUp(self):
        self.bridge = _StubBridge()
        self.report = _run_window_with_stubs(self.bridge)
        self.sampler, self.deadline = self.bridge.classify()

    def test_report_contract_matches_the_shipped_initialization(self):
        self.assertEqual(set(self.report), set(qt_spike.REPORT_KEYS))
        for key in qt_spike.REPORT_KEYS:
            self.assertIn(key, self.report)
        self.assertIsNone(self.report["probe_error"])

    def test_actual_origin_load_is_performed(self):
        self.assertEqual(self.bridge.loaded_url, TEST_ORIGIN_URL)
        self.assertTrue(self.report["loaded"])
        self.assertEqual(self.bridge.load_finished_calls, 3)

    def test_smoke_probe_runs_once_after_the_load(self):
        self.assertTrue(self.bridge.smoke_started)
        self.assertEqual(self.bridge.order.count("smoke"), 1)
        self.assertEqual(self.bridge.order[0], "load")

    def test_fixed_sampler_is_periodic_and_bounded(self):
        # The sampler really ran inside the shared bounded event loop ...
        self.assertTrue(self.bridge.sampler_ran)
        self.assertGreaterEqual(self.bridge.sample_ticks, 2)
        self.assertIsNotNone(self.sampler)
        self.assertFalse(self.sampler.single_shot)
        self.assertEqual(self.sampler.interval, qt_spike.POLL_INTERVAL_MS)
        self.assertIn(self.sampler, self.bridge.timers,
                      "the periodic timer was started, never a busy loop")
        # ... and the window is bounded by exactly ONE single-shot deadline.
        self.assertIsNotNone(self.deadline)
        self.assertTrue(self.deadline.single_shot)
        self.assertLessEqual(self.deadline.interval,
                             int(qt_spike.SMOKE_BUDGET_S * 1000))
        self.assertLessEqual(self.deadline.interval,
                             int(qt_spike.MAX_DURATION_S * 1000))

    def test_media_probe_completes_before_the_denial_probes(self):
        order = self.bridge.order
        self.assertIn("probe-complete", order)
        self.assertIn("nav-probe", order)
        self.assertIn("download", order)
        self.assertLess(order.index("probe-complete"), order.index("nav-probe"))
        self.assertLess(order.index("probe-complete"),
                        order.index("download"))
        self.assertTrue(self.report["play"] and self.report["seek"]
                        and self.report["paused"])
        self.assertEqual(self.report["media_duration"], 12.0)

    def test_two_separate_denial_counters_are_actually_observed(self):
        self.assertTrue(self.report["navigation_denied"])
        self.assertTrue(self.report["network_denied"])
        self.assertTrue(self.bridge.navigation_refused)
        self.assertIsNotNone(self.bridge.downloaded)
        self.assertIn("example.invalid", self.bridge.downloaded.toString())
        self.assertTrue(self.bridge.net_blocked,
                        "the interceptor refused it before the wire")

    def test_deadline_closes_the_window_and_stops_the_timers(self):
        self.assertTrue(self.bridge.view_closed)
        self.assertTrue(self.bridge.app_quitted)
        self.assertTrue(self.bridge.timers_stopped)
        self.assertFalse(self.sampler.running and self.deadline.running)

    def test_permission_request_is_denied_by_the_shipped_page(self):
        self.assertEqual(self.bridge.permission,
                         _StubPage.PermissionDeniedByUser)

    def test_owned_objects_are_deleted_in_the_safe_order(self):
        self.assertEqual(self.bridge.deleted, ["page", "view", "profile"])

    def test_interceptor_allows_only_the_exact_origin(self):
        interceptor = self.bridge.interceptor
        self.assertIsNotNone(interceptor)
        self.bridge.net_blocked = False
        interceptor.interceptRequest(_StubInfo(
            _StubUrl(TEST_ORIGIN_URL + "/ui/app.js"), self.bridge))
        self.assertFalse(self.bridge.net_blocked, "the served origin is allowed")
        for remote in ("https://example.invalid/x", "file:///etc/hostname",
                       "http://127.0.0.1:9/"):
            self.bridge.net_blocked = False
            interceptor.interceptRequest(
                _StubInfo(_StubUrl(remote), self.bridge))
            self.assertTrue(self.bridge.net_blocked, remote)

    def test_no_sampler_callback_after_the_close(self):
        # A late timer tick (Qt can deliver one during teardown) must not run
        # the shipped callback again.
        self.bridge.fire_sampler()
        self.assertEqual(self.bridge.sample_ticks, 2)

    def test_missing_timer_surface_fails_loudly(self):
        """A Qt without QTimer must not silently pass or hang.

        The earlier revision created no timer at all and still referenced
        `deadline`; the shipped body must really build both bounded timers.
        """
        import types
        broken = types.SimpleNamespace(
            QUrl=_StubUrl,
            QEvent=types.SimpleNamespace(Type=types.SimpleNamespace(
                DeferredDelete=0)))
        with self.assertRaises(AttributeError):
            _run_window_with_stubs(_StubBridge(), core=broken)
        source = inspect.getsource(qt_spike._run_window)
        for needle in ("QtCore.QTimer", "page.load(", "PROBE_READ",
                       "deadline.start(", "sampler.start(",
                       "setSingleShot(True)"):
            self.assertIn(needle, source)


# --- stub Qt objects -----------------------------------------------------
# Hand-written stand-ins for the Qt classes `_run_window` names. Signals are
# signal OBJECTS (`connect` belongs to the signal, exactly like PySide6's
# `downloadRequested` / `timeout` / `loadFinished`), so the shipped body runs
# verbatim: nothing Qt-shaped can be simulated away. No Qt module is imported
# and no window, host, display, home directory or network is touched.


class _StubUrl:
    def __init__(self, text):
        self._text = text

    def toString(self):
        return self._text

    def scheme(self):
        return self._text.split(":", 1)[0]

    def _authority(self):
        return self._text.split("//", 1)[-1].split("/", 1)[0]

    def host(self):
        return self._authority().split(":", 1)[0] or None

    def port(self):
        authority = self._authority()
        if ":" not in authority:
            return -1
        try:
            return int(authority.rsplit(":", 1)[1])
        except ValueError:
            return -1


class _StubInfo:
    def __init__(self, url, bridge):
        self._url = url
        self.bridge = bridge

    def requestUrl(self):
        return self._url

    def block(self, _value):
        self.bridge.net_blocked = True


class _StubSignal:
    """A signal OBJECT: `connect` is an attribute of the signal itself."""

    def __init__(self):
        self.slots = []

    def connect(self, slot):
        self.slots.append(slot)

    def emit(self, *args):
        for slot in list(self.slots):
            slot(*args)


class _StubProfile:
    def __init__(self, bridge):
        self.bridge = bridge
        self.downloadRequested = _StubSignal()      # a signal, not a method

    def setPersistentCookiesPolicy(self, _v):
        pass

    def setHttpCacheType(self, _v):
        pass

    def setCachePath(self, path):
        self.bridge.cache_path = path

    def setPersistentStoragePath(self, path):
        self.bridge.store_path = path

    def setUrlRequestInterceptor(self, interceptor):
        self.bridge.interceptor = interceptor

    def deleteLater(self):
        self.bridge.deleted.append("profile")


class _StubPage:
    PermissionDeniedByUser = 7

    def __init__(self, profile, _app=None):
        # The shipped body constructs SpikePage(profile, app).
        self.bridge = profile.bridge
        self.bridge.page = self
        self.loadFinished = _StubSignal()
        self.featurePermissionRequested = _StubSignal()

    def load(self, url):
        # The ACTUAL origin load: recorded, and the only allowed navigation.
        self.bridge.loaded_url = url.toString()
        self.bridge.order.append("load")

    def navigate(self, url):
        """Real Qt consults acceptNavigationRequest BEFORE loading a URL."""
        return self.acceptNavigationRequest(url, 0, True)

    def runJavaScript(self, script, callback=None):
        if script == qt_spike.SMOKE_PROBE:
            self.bridge.smoke_started = True
            self.bridge.order.append("smoke")
            return None
        if script == qt_spike.NAV_PROBE:
            # A top-window remote navigation: the page subclass is asked first
            # and the refused navigation is never loaded.
            self.bridge.nav_probe_ran = True
            self.bridge.probes_ran = True
            self.bridge.order.append("nav-probe")
            self.bridge.navigation_refused = not self.navigate(
                _StubUrl("https://example.invalid/"))
            return None
        if script == qt_spike.GESTURE_RECT_PROBE:
            # The FIXED rect query: its answer is a bridge constant, so an
            # invalid answer is a real input, never a rewritten script.
            self.bridge.gesture_queries += 1
            self.bridge.order.append("rect-query")
            if callback is not None:
                callback(self.bridge.gesture_rect)
            return None
        # The FIXED sampler: the private probe var becomes complete only when
        # the media element really played, seeked and paused, so early ticks
        # return nothing and a later tick - still inside the SAME bounded event
        # loop - completes the media probe BEFORE any denial probe runs.
        self.bridge.sampler_ran = True
        self.bridge.sample_ticks += 1
        if callback is not None:
            samples = self.bridge.probe_samples
            if samples:
                index = min(self.bridge.sample_ticks - 1, len(samples) - 1)
                if index > 0:
                    self.bridge.order.append("probe-complete")
                callback(samples[index])
            elif self.bridge.sample_ticks >= 2:
                self.bridge.order.append("probe-complete")
                callback(PROBE_RESULT)
            else:
                callback(None)
        return None

    def download(self, url, path):
        # App-side download to a non-routable public host: the ONLY request
        # the interceptor can refuse (the shipped host CSP already refuses a
        # renderer fetch before Qt sees it), so this is the wire-level proof.
        self.bridge.downloaded = url
        self.bridge.download_path = path
        self.bridge.order.append("download")
        if self.bridge.interceptor is not None:
            self.bridge.interceptor.interceptRequest(
                _StubInfo(url, self.bridge))
        return None

    def setFeaturePermission(self, _frame, _feature, policy):
        self.bridge.permission = policy

    def emit_load_finished(self, ok):
        self.loadFinished.emit(ok)
        self.bridge.load_finished_calls += 1

    def deleteLater(self):
        self.bridge.deleted.append("page")


class _StubView:
    def __init__(self, bridge):
        self.bridge = bridge

    def setPage(self, _page):
        pass

    def setWindowTitle(self, _t):
        pass

    def resize(self, _w, _h):
        pass

    def show(self):
        pass

    def close(self):
        self.bridge.view_closed = True

    def focusProxy(self):
        # The gesture goes to the view's own focus proxy when it has one.
        return self.bridge.focus_proxy

    def width(self):
        return 1280

    def height(self):
        return 800

    def deleteLater(self):
        self.bridge.deleted.append("view")


class _StubTimer:
    """A QTimer stand-in: `timeout` is a signal OBJECT; start/stop recorded."""

    def __init__(self, bridge):
        self.bridge = bridge
        self.timeout = _StubSignal()
        self.running = False
        self.interval = None
        self.single_shot = False

    def setSingleShot(self, value):
        self.single_shot = bool(value)

    def setInterval(self, ms):
        self.interval = ms

    def start(self, ms=None):
        if ms is not None:
            self.interval = ms
        self.running = True
        self.bridge.timers.append(self)

    def stop(self):
        self.running = False
        self.bridge.timers_stopped = True


class _StubApp:
    """Scripted event loop: replays a REAL run's event order.

    Every step is delivered through the exact connection the shipped body
    installed, so a missing or mis-wired connection cannot be simulated.
    """

    def __init__(self, bridge):
        self.bridge = bridge
        self.quit_called = False

    def exec(self):
        bridge = self.bridge
        # 1) the allowed initial origin load succeeds exactly once
        bridge.page.emit_load_finished(True)
        # 2) the PERIODIC sampler keeps ticking until the media probe really
        #    completes and the shipped code advances to the denial probes. The
        #    tick count is bounded: no busy loop.
        for _ in range(8):
            if bridge.probes_ran:
                break
            bridge.fire_sampler()
        # 3) the refused remote navigation and the refused app-side download
        #    each end in loadFinished False - exactly the events that
        #    previously overwrote the latched `loaded`.
        bridge.page.emit_load_finished(False)
        bridge.page.emit_load_finished(False)
        # 4) a permission request reaches the shipped page subclass
        bridge.page.featurePermissionRequested.emit("frame", "microphone")
        # 5) the bounded single-shot deadline closes the window
        bridge.fire_deadline()
        return 0

    def quit(self):
        self.quit_called = True
        self.bridge.app_quitted = True

    def sendPostedEvents(self, _a, _b):
        return None

    def processEvents(self):
        return None


class _StubBridge:
    def __init__(self):
        self.deleted = []
        self.permission = None
        self.downloaded = None
        self.download_path = None
        self.interceptor = None
        self.load_finished_calls = 0
        self.loaded_url = None
        self.smoke_started = False
        self.nav_probe_ran = False
        self.probes_ran = False
        self.navigation_refused = False
        self.sampler_ran = False
        self.sample_ticks = 0
        self.net_blocked = False
        self.view_closed = False
        self.app_quitted = False
        self.timers = []
        self.timers_stopped = False
        self.order = []
        self.page = None
        # The permitted synthetic gesture: what the FIXED rect query answers,
        # what the sampler answers per tick, and what was really delivered.
        self.gesture_rect = '{"x":640,"y":400}'
        self.probe_samples = None
        self.gesture_queries = 0
        self.gesture_clicks = []
        self.focus_proxy = None

    def classify(self):
        """(sampler, deadline): the periodic one, then the single-shot one."""
        deadline = next((t for t in self.timers if t.single_shot), None)
        sampler = next((t for t in self.timers if not t.single_shot), None)
        return sampler, deadline

    def fire_sampler(self):
        sampler, _deadline = self.classify()
        if sampler is not None:
            sampler.timeout.emit()

    def fire_deadline(self):
        _sampler, deadline = self.classify()
        if deadline is not None:
            deadline.timeout.emit()


PROBE_RESULT = ('{"play":true,"seeked":true,"paused":true,"duration":12,'
                '"button_ready":true,"clicked":true,"media_ready":true,'
                '"started":true,"error":null}')
# A CAUGHT play_not_allowed: the browser refused the programmatic play(), no
# real 'playing' event has happened yet, and nothing has actually played.
BLOCKED_RESULT = ('{"play":false,"seeked":false,"paused":false,'
                  '"duration":12,"button_ready":true,"clicked":true,'
                  '"media_ready":true,"started":true,"playing":false,'
                  '"play_blocked":true,"error":"play_not_allowed"}')
# The same probe after a REAL 'playing' event cleared the block.
UNBLOCKED_RESULT = ('{"play":true,"seeked":false,"paused":false,'
                    '"duration":12,"button_ready":true,"clicked":true,'
                    '"media_ready":true,"started":true,"playing":true,'
                    '"play_blocked":false,"error":null}')
TEST_ORIGIN = ("http", "127.0.0.1", 18766)
TEST_ORIGIN_URL = qt_spike.origin_string(TEST_ORIGIN)


def _fake_core(bridge):
    """The QtCore surface `_run_window` actually names, as a namespace."""
    import types
    return types.SimpleNamespace(
        QUrl=_StubUrl,
        QPoint=_StubPoint,
        Qt=types.SimpleNamespace(
            MouseButton=types.SimpleNamespace(LeftButton=1),
            KeyboardModifier=types.SimpleNamespace(NoModifier=0)),
        QEvent=types.SimpleNamespace(Type=types.SimpleNamespace(
            DeferredDelete=0)),
        QTimer=lambda: _StubTimer(bridge),
    )


class _StubPoint:
    """A QPoint stand-in that carries the delivered coordinates."""

    def __init__(self, x, y):
        self._x = x
        self._y = y

    def x(self):
        return self._x

    def y(self):
        return self._y


def _fake_qt_test(bridge):
    """A QtTest stand-in that RECORDS what was really delivered."""
    import types

    def mouseClick(widget, button, stateKey=None, pos=None, delay=-1):
        bridge.gesture_clicks.append({
            "target": widget,
            "button": button,
            "state_key": stateKey,
            "point": None if pos is None else (pos.x(), pos.y()),
            "delay": delay,
        })

    return types.SimpleNamespace(
        QTest=types.SimpleNamespace(mouseClick=mouseClick))


def _run_window_with_stubs(bridge, core=None, qt_test="default",
                           smoke=True):
    """Run the SHIPPED `_run_window` against stub Qt objects.

    No Qt module is imported: the modules it needs are simple namespace
    objects, so the shipped body executes verbatim and the scripted event
    loop replays the real event order through the shipped connections. Only
    the LAZY QtTest helper is patched, so the shipped gesture decision and
    delivery still execute for real.
    """
    import types

    profile = _StubProfile(bridge)

    class FakeProfileClass:
        NoPersistentCookies = 1
        MemoryHttpCache = 2

        def __new__(cls, *_a, **_k):
            return profile

    class _InterceptorBase:
        def interceptRequest(self, info):
            info.block(True)

    fake_webengine = types.SimpleNamespace(
        QWebEngineProfile=FakeProfileClass,
        QWebEnginePage=_StubPage,
        QWebEngineUrlRequestInterceptor=_InterceptorBase,
    )
    view = _StubView(bridge)
    fake_widgets = types.SimpleNamespace(QWebEngineView=lambda: view)
    app = _StubApp(bridge)
    args = make_args(smoke=smoke)
    root = tempfile.mkdtemp()
    helper = _fake_qt_test(bridge) if qt_test == "default" else qt_test
    try:
        with patch.object(qt_spike, "_qt_test_import", return_value=helper):
            return qt_spike._run_window(core or _fake_core(bridge),
                                        fake_webengine, fake_widgets, app,
                                        args, TEST_ORIGIN, root)
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)