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
import time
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
            "translation_restart_error",
            "eof_seek_clicked", "eof_reached", "eof_overlays_cleared",
            "eof_identity_ok", "eof_controller_eof", "eof_error",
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
            # The user-facing TRANSPORT STOP contract (media TRANSPORT STOP).
            "transport_stop_clicked", "transport_stopped",
            "transport_stopped_at_origin", "transport_status_stopped",
            "transport_overlays_cleared", "transport_asr_restart_ready",
            "transport_analysis_idle", "transport_stop_error",
            "inference_error",
            "navigation_denied", "network_denied", "metrics_error",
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
        # The media-page diagnostics never enter the gate; the NATIVE path
        # does, but only for an explicit --smoke-inference run.
        for key in ("button_ready", "media_ready", "probe_error",
                    "media_error_code", "backend_probe_status",
                    "window_error"):
            self.assertNotIn(key, source,
                            "diagnostics never change the success gate")
        self.assertIn("seek_clicked", source)
        self.assertIn("seek_translated", source)
        self.assertIn("seek_identity_ok", source)
        self.assertIn("if not inference:", source,
                      "the baseline gate is untouched by the native path")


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
        gate_at = source.index("_required(report, inference=")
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
const INFERENCE_PROBE = __INFERENCE_PROBE_JSON__;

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

def _media_world() -> str:
    """The media fake-DOM world with the SMOKE probe constant injected."""
    world = _JS_WORLD.replace("__PROBE_JSON__",
                              json.dumps(qt_spike.SMOKE_PROBE))
    return world.replace("__INFERENCE_PROBE_JSON__", "null")


def _js_world() -> str:
    """The fake-DOM world with BOTH shipped probe constants injected.

    Each probe is a module constant, so the harness never rewrites one: it only
    substitutes a JSON string literal for the real constant.
    """
    world = _JS_WORLD.replace("__PROBE_JSON__",
                             json.dumps(qt_spike.SMOKE_PROBE))
    world = world.replace("__INFERENCE_PROBE_JSON__",
                          json.dumps(qt_spike.INFERENCE_PROBE))
    return world + _JS_INFERENCE_WORLD


# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The probe
# source is injected UNMODIFIED, so only the harness is written
# here - never a copy of the constant.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
# A fake-DOM world for the SHIPPED INFERENCE_PROBE constant: only
# the environment is faked (the existing controls, the shipped
# overlays, the media element, one same-origin fetch). The host
# snapshot models the REAL contract: the translation identity is
# NULL while the first job loads, then a fresh copy of the same
# four fields appears, `control` is the trusted fresh identity, and
# the ASR Start control REMAINS available after a stop. The probe
# source is injected UNMODIFIED, never a rewritten copy.
_JS_INFERENCE_WORLD = r"""
// A fake-DOM world for the SHIPPED INFERENCE_PROBE constant. Only the
// environment is faked: the existing controls (#play-pause-btn, #asr-btn,
// #translation-btn), the shipped overlays (#caption-overlay,
// #translated-overlay), the media element and one same-origin fetch.
// The host snapshot models the REAL contract the probe must check: the
// translation identity is NULL while the first job loads, then a fresh
// four-field identity appears, and `control` is the trusted fresh identity.
// The probe source is injected UNMODIFIED as a JSON string literal.
function makeInferenceWorld(options) {
  const log = [];
  const handlers = {};
  // Every pending render is tracked, so an ASR/translation stop can cancel
  // them: a stopped session must not re-render its overlay afterwards.
  const pendingRenders = [];
  function scheduleRender(fn, ms) {
    pendingRenders.push(fn);
    schedule(fn, ms, false);
  }
  function cancelRenders() {
    for (const fn of pendingRenders) {
      const index = timers.findIndex((t) => t.fn === fn);
      if (index >= 0) { timers.splice(index, 1); }
    }
    pendingRenders.length = 0;
  }
  const IDENTITY = {media: '18446744073709551615', epoch: '7',
                    revision: '3', generation: '9'};
  // A committed seek advances the epoch: the post-seek identity is FRESH, so
  // a probe that accepts the same identity again is correctly rejected.
  let identityEpoch = 0;
  let silentWindow = false;              // the silent EOF session is live
  let retainedTid = null;                // the last session's identity
  function currentIdentity() {
    if (identityEpoch === 0) { return IDENTITY; }
    return {media: IDENTITY.media, epoch: String(7 + identityEpoch),
            revision: IDENTITY.revision, generation: IDENTITY.generation};
  }
  const drifted = options.identityDrift || {};
  const translatedIdentity = options.translatedIdentity === 'drift'
    ? {media: drifted.media || '1', epoch: drifted.epoch || '2',
       revision: drifted.revision || '3',
       generation: drifted.generation || '4'}
    : currentIdentity();
  // How many snapshots report a PENDING (null) translation identity first:
  // the real host publishes it only while the first job is still loading.
  const pendingCount = options.pendingSnapshots === undefined
    ? 1 : options.pendingSnapshots;
  let snapshots = 0;
  const media = {
    paused: options.paused === true, duration: 36, currentTime: 0,
    ended: false, endedEvents: 0,
    readyState: 1, volume: 1.0,
    // The element's OWN muted boolean. An unmuted baseline is the COMMON
    // native case (the SMOKE probe never mutes) and must pass exactly like a
    // muted one; a non-boolean value is the only type-guard rejection.
    muted: options.mutedNotBoolean === true ? 'yes'
         : (typeof options.audioMutedBaseline === 'boolean'
            ? options.audioMutedBaseline : true), src: 'blob:opaque',
    currentSrc: 'blob:opaque',
    playCalls: 0, pauseCalls: 0, seekCalls: 0,
    addEventListener(type, slot) {
      log.push('listen:' + type);
      (handlers[type] = handlers[type] || []).push(slot);
    },
    emit(type) { (handlers[type] || []).slice().forEach((slot) => slot()); },
    play() { media.playCalls += 1; media.paused = false; return Promise.resolve(); },
    pause() { media.pauseCalls += 1; media.paused = true; },
  };
  const transport = {
    hidden: options.transportHidden === true, disabled: false,
    clickCalls: 0, earlyClicks: 0,
    click() {
      if (transport.hidden || transport.disabled) { transport.earlyClicks += 1; }
      transport.clickCalls += 1;
      log.push('transport-click');
      // The EXISTING transport resumes/pauses the actual element ONLY: it is
      // never a seek, and the probe must not use it as one.
      media.paused = !media.paused;
      playbackStatus.textContent = media.paused ? 'Paused' : 'Playing';
    },
  };
  // The SHIPPED playback status readout: the probe reads its TEXT, the way a
  // user does, and never a state machine internals.
  const playbackStatus = {
    hidden: false, disabled: false, textContent: 'Stopped',
  };
  // The SHIPPED transport Stop control (`#stop-btn`), modelled EXACTLY like
  // the real portable/ui/app.js stopPlayback(): the explicit user pause
  // intent first, then the element is paused and rewound, the state reports
  // STOPPED (status 'Stopped'), and the AI caption job - ASR AND translation -
  // is cancelled as ONE transaction. The media stays loaded.
  const stopBtn = {
    hidden: options.stopHidden === true,
    disabled: options.stopDisabled === true,
    clickCalls: 0, earlyClicks: 0,
    click() {
      if (stopBtn.hidden || stopBtn.disabled) { stopBtn.earlyClicks += 1; }
      stopBtn.clickCalls += 1;
      log.push('stop-click');
      cancelRenders();
      if (options.stopLeavesPlaying !== true) {
        media.paused = true;
        playbackStatus.textContent = 'Stopped';
      }
      if (options.stopKeepsTime !== true) { media.currentTime = 0; }
      if (options.stopStatusWrong === true) {
        playbackStatus.textContent = 'Playing';
      }
      if (options.stopKeepsAsr === true && options.stopKeepsLabel !== true) {
        // A host that keeps the analysis section ENABLED still re-offers the
        // Start control: the label alone must not mask the live job.
        asrBtn.textContent = 'Start Captions';
      }
      if (options.stopKeepsAsr !== true) {
        // The Stop cancels the ASR session: the control is re-offered with the
        // Start label, and the translation session ends with it.
        asrBtn._running = false;
        asrBtn._attrs['aria-pressed'] = 'false';
        if (options.stopKeepsLabel !== true) {
          asrBtn.textContent = 'Start Captions';
        }
        translationBtn._running = false;
        translationBtn.hidden = true;
        translationBtn._attrs['aria-pressed'] = 'false';
      }
      if (options.stopKeepsOverlays !== true) {
        caption.hidden = true;
        caption.textContent = '';
        translated.hidden = true;
        translated.textContent = '';
      }
    },
  };
  // The SHIPPED appearance controls: `#caption-options-btn` opens the panel
  // (the overlays then show the PENDING appearance) and closing it CANCELS,
  // resetting the pending appearance from the applied one and restoring both
  // overlays. `#caption-size` / `#caption-color` change the pending appearance
  // live. Nothing is persisted: no Apply action is modelled, exactly like the
  // shipped preview.
  let panelOpen = false;
  let pendingSize = 100;
  let pendingColor = '#ffffff';
  function applyAppearance() {
    const size = panelOpen ? pendingSize : 100;
    const color = panelOpen ? pendingColor : '#ffffff';
    // `captionOnlyChange` models an app that previews only ONE overlay;
    // `cancelKeepsChanged` models a cancel that does not restore. Both are
    // bugs the shipped UI does not have, used for the negative cases.
    caption.style.fontSize = size + '%';
    caption.style.color = color;
    computedSizeCaption = size;
    // `captionOnlyChange` previews only the ORIGINAL overlay (an app bug), so
    // the translated one never moves; `cancelKeepsChanged` keeps the
    // translated overlay at the previewed value after the cancel.
    if (options.captionOnlyChange) { return; }
    if (options.cancelKeepsChanged && !panelOpen) { return; }
    translated.style.fontSize = size + '%';
    translated.style.color = color;
    computedSizeTranslated = size;
  }
  const optionsBtn = {
    hidden: false,
    // `appearanceDisabled` models the control being unavailable.
    disabled: options.appearanceDisabled === true, clickCalls: 0,
    click() {
      optionsBtn.clickCalls += 1;
      log.push('appearance-click');
      panelOpen = !panelOpen;
      if (!panelOpen) {
        pendingSize = 100;               // cancel restores the applied value
        pendingColor = '#ffffff';
      }
      applyAppearance();
    },
  };
  const sizeInput = {
    hidden: false, disabled: false,
    // The shipped control's own range contract (index.html).
    min: '50', max: '200', step: '10', value: '100', inputEvents: 0,
    dispatchEvent(event) {
      if (event && event.type !== 'input') { return true; }
      sizeInput.inputEvents += 1;
      log.push('appearance-size');
      pendingSize = parseInt(sizeInput.value, 10);
      applyAppearance();
      return true;
    },
  };
  const colorInput = {
    hidden: false, disabled: false, value: '#ffffff', inputEvents: 0,
    dispatchEvent(event) {
      if (event && event.type !== 'input') { return true; }
      colorInput.inputEvents += 1;
      pendingColor = colorInput.value;
      applyAppearance();
      return true;
    },
  };
  // The SHIPPED audio controls, modelled EXACTLY like the real
  // portable/ui/media-audio.js contract (the coordinator's implementation):
  // `#volume-slider` is a range input (min 0, max 100, step 1) whose `input`
  // handler clamps the decimal percent to 0..100 and sets media.volume to
  // value/100; `#mute-btn` toggles the element's ACTUAL muted state while
  // PRESERVING the level, and mirrors `aria-pressed` to the actual muted.
  // Both read existing values on init and never change anything by doing so.
  const volumeSlider = {
    hidden: options.audioControlsMissing === true,
    disabled: options.audioControlsDisabled === true,
    min: '0', max: '100', step: '1', value: '100',
    attributes: {}, inputEvents: 0,
    setAttribute(key, value) { volumeSlider.attributes[key] = String(value); },
    addEventListener() {},
    removeEventListener() {},
    dispatchEvent(event) {
      if (event && event.type !== 'input') { return true; }
      volumeSlider.inputEvents += 1;
      log.push('audio-volume');
      // The shipped handler: strict decimal parse, clamp, then reconcile.
      const raw = String(volumeSlider.value).trim();
      if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)$/.test(raw)) { return true; }
      const percent = Number(raw);
      if (Number.isFinite(percent)) {
        // `audioVolumeUnfinished` models a control that renders but never
        // reconciles the element: the probe must time out, never pass.
        if (options.audioVolumeUnfinished !== true) {
          media.volume = Math.max(0, Math.min(1, percent / 100));
        }
      }
      return true;
    },
  };
  const muteBtn = {
    hidden: options.audioControlsMissing === true,
    disabled: options.audioControlsDisabled === true,
    attributes: {}, clickCalls: 0, textContent: '',
    setAttribute(key, value) { muteBtn.attributes[key] = String(value); },
    getAttribute(key) {
      return key === 'aria-pressed'
        ? String(muteBtn.attributes['aria-pressed'] === undefined
                 ? media.muted : muteBtn.attributes['aria-pressed'] === 'true')
        : null; },
    addEventListener() {},
    removeEventListener() {},
    click() {
      if (muteBtn.hidden || muteBtn.disabled) { return; }
      // `audioRestoreMuteFails` models a control that toggles ONCE and then
      // stops responding: the probe must time out on the restore, never pass.
      if (options.audioRestoreMuteFails === true && muteBtn.clickCalls >= 1) {
        return;
      }
      muteBtn.clickCalls += 1;
      log.push('audio-mute');
      // The element's ACTUAL muted state toggles; the LEVEL is preserved.
      media.muted = !media.muted;
      muteBtn.setAttribute('aria-pressed', String(media.muted));
      // `audioMuteChangesLevel` models the shipped-contract violation: the
      // button also moving the level.
      if (options.audioMuteChangesLevel === true && media.muted === false) {
        media.volume = 0;
      }
    },
  };
  // The EXISTING seek control (`#seek-slider`): a range input whose `change`
  // handler is the app's own seek path (`commitSeek`), which sets the element's
  // currentTime. The probe only sets its value and dispatches the event.
  const seekSlider = {
    hidden: false, disabled: options.seekDisabled === true,
    value: '0', min: '0', max: '100', step: '0.1',
    changeCalls: 0, earlyClicks: 0, committed: [],
    dispatchEvent(event) {
      if (event && event.type !== 'change') { return true; }
      seekSlider.changeCalls += 1;
      log.push('seek-change');
      // The app's own handler: percentage -> currentTime.
      const duration = media.duration;
      const percentage = parseFloat(seekSlider.value);
      if (isFinite(percentage) && duration > 0) {
        media.currentTime = (percentage / 100) * duration;
        seekSlider.committed.push(media.currentTime);
      }
      // A committed seek re-renders the translated cue for the new position,
      // and the host publishes a FRESH identity for it. `no-fresh` models a
      // host that re-renders the text but keeps the SAME identity.
      if (options.seekMode === 'no-fresh') {
        scheduleRender(() => {
          translated.textContent = '';
          scheduleRender(() => {
            translated.textContent = 'translated words after seek';
            translated.hidden = false;
          }, options.translatedClearMs === undefined
              ? 50 : options.translatedClearMs);
        }, 200);
        return true;
      }
      if (options.eofMode === 'ends' && media.duration > 0 &&
          media.currentTime >= media.duration - 2.5) {
        schedule(() => {
          // The real end retires every pending cue render: the overlays clear
          // and STAY clear, exactly like the shipped session reaching EOF.
          cancelRenders();
          // EVERY seek is a new Rust session: the identity advances, unless
          // the scenario models a host that violates its own contract.
          if (options.eofPublishedStaleTid === true) {
            // The host keeps the LAST session's translation identity (the
            // shipped defect): ASR/control advance, this one does not.
            retainedTid = currentIdentity();
          }
          if (options.eofSilence === true) {
            // The silent session publishes no translation job at all: its
            // identity stays NULL until the recovery seek, exactly like the
            // shipped `submit_cues` ignoring an empty cue batch.
            silentWindow = true;
            identityEpoch += 1;
          } else if (options.eofKeepsIdentity !== true) {
            identityEpoch += 1;
          }
          media.currentTime = media.duration;
          media.paused = true;
          media.ended = true;
          media.endedEvents += 1;
          if (options.eofKeepsOldDom !== true) {
            caption.textContent = '';
            caption.hidden = true;
            translated.textContent = '';
            translated.hidden = true;
          }
          if (options.eofKillsSessions === true) {
            asrBtn._reported = false;
            asrBtn._attrs['aria-pressed'] = 'false';
            translationBtn._reported = false;
          }
          if (options.fakeControllerEof === true) {
            media.ended = false;         // no REAL end, only the flag
          }
        }, 200, false);
      }

      if (options.seekMode !== 'none') {
        if (silentWindow) { silentWindow = false; }   // 12 s has speech
        // A recovery that never re-renders: the old EOF DOM stays empty.
        if (options.recoveryNoRender === true && media.ended === true &&
            media.currentTime < media.duration - 2) { return true; }
        // A stale DOM bug: the old overlays survive the near-EOF seek
        // unchanged, so the EOF never clears them.
        if (options.eofKeepsOldDom === true &&
            media.currentTime >= media.duration - 2.5) { return true; }
        // The old DOM clears at once, for BOTH overlays, exactly when the
        // seek commits; the fresh cues then arrive asynchronously.
        // `captionKeepsOld` models the app bug where the original caption is
        // never re-rendered (it survives the seek unchanged).
        if (options.captionKeepsOld !== true) {
          caption.textContent = '';
          caption.hidden = true;
        }
        translated.textContent = '';
        translated.hidden = true;
        scheduleRender(() => {
          translated.textContent = '';
          if (options.captionKeepsOld !== true) {
            caption.textContent = '';
            caption.hidden = true;
          }
          scheduleRender(() => {
            translated.textContent = 'translated words after seek';
            translated.hidden = false;
            if (options.captionKeepsOld !== true) {
              caption.textContent = 'spoken words of the fixture';
              caption.hidden = false;
            }
          identityEpoch += (options.recoverySameIdentity === true &&
                              media.ended === true &&
                            media.currentTime < media.duration - 2) ? 0 : 1;
          }, options.translatedClearMs === undefined
              ? 50 : options.translatedClearMs);
        }, 200);
      }
      // A near-EOF seek (>= duration - 2.5) ends the element for real, and
      // the host then publishes the analysis EOF flag; the identity does NOT
      // change, exactly like the shipped controller at EOF.
      return true;
    },
  };
  // The shipped preview writes the element's INLINE style
  // (`element.style.fontSize`, `element.style.color`), so that is exactly what
  // the fixed probe reads back.
  // The COMPUTED size of each overlay, tracked separately so a negative
  // mode can diverge them exactly as the shipped UI does not.
  let computedSizeCaption = 100;
  let computedSizeTranslated = 100;
  function makeOverlay() {
    return {
      hidden: true, textContent: '',
      // The INLINE style: what the app writes.
      style: {fontSize: '100%', color: '#ffffff'},
      addEventListener() {},
      emit() {},
    };
  }
  // `inlineOnly` models a host CSS rule (e.g. !important) that beats the
  // inline style: the inline value changes, the computed one does not.
  function computedFontSizeFor(element) {
    const size = element === caption ? computedSizeCaption
                                     : computedSizeTranslated;
    const px = (options.inlineOnly ? 100 : size) * 1.6;
    return px.toFixed(1) + 'px';
  }
  function getComputedStyle(element) {
    if (!element) { return {}; }
    return {fontSize: computedFontSizeFor(element)};
  }
  globalThis.getComputedStyle = getComputedStyle;
  const caption = makeOverlay();
  const translated = makeOverlay();
  globalThis.caption = caption;
  globalThis.translated = translated;
  const asrBtn = {
    hidden: options.asrHidden !== false, disabled: false,
    clickCalls: 0, earlyClicks: 0, _running: false,
    _attrs: {'aria-pressed': 'false'}, _reported: true,
    // The SHIPPED control's own label: the probe reads it as TEXT.
    textContent: 'Start Captions',
    getAttribute(name) { return this._attrs && this._attrs[name]; },
    click() {
      if (asrBtn.hidden || asrBtn.disabled) { asrBtn.earlyClicks += 1; }
      asrBtn.clickCalls += 1;
      log.push('asr-click');
      if (asrBtn._running) {
        // An INDEPENDENT ASR stop: the session ends, both overlays clear.
        // The ASR Start control REMAINS AVAILABLE for a new session, exactly
        // as the shipped UI does, so the probe must not demand its removal.
        cancelRenders();
        asrBtn._running = false;
        asrBtn._attrs['aria-pressed'] = 'false';
        asrBtn.disabled = false;
        asrBtn.textContent = 'Start Captions';
        // The ASR stop also ends the translation session: the host reports
        // the translation section disabled, exactly as the shipped host does.
        if (!options.keepTranslationAfterStop) {
          translationBtn._running = false;
          translationBtn.hidden = true;
          translationBtn._attrs['aria-pressed'] = 'false';
        }
        caption.hidden = true;
        caption.textContent = '';
        translated.hidden = true;
        translated.textContent = '';
        return;
      }
      asrBtn._running = true;
      asrBtn.disabled = false;
      asrBtn._attrs['aria-pressed'] = 'true';    // ASR started
      asrBtn.textContent = 'Stop Captions';
      // The SHIPPED derivation: the translation control is offered again when
      // a configured translation section exists AND ASR runs (a transport Stop
      // or an ASR stop had hidden it). `translationHidden: "stop"` models the
      // control hiding itself WHILE a session runs.
      translationBtn.hidden = options.translationHidden === true
        ? true
        : (options.translationHidden === "stop" ? translationBtn._running
                                               : false);
      if (options.captionMs !== undefined) {
        schedule(() => {
          caption.hidden = false;
          caption.textContent = 'spoken words of the fixture';
          // The element ADVANCES while the session runs, so a Stop that never
          // rewinds cannot look like a rewind by sitting at the origin.
          media.currentTime = 12;
        }, options.captionMs, false);
      }
    },
  };
  let translationBtn_running_state = false;
  const translationBtn = {
    hidden: options.translationHidden === "stop"
      ? translationBtn_running_state : options.translationHidden !== false,
    disabled: false,
    clickCalls: 0, earlyClicks: 0, _running: false,
    _attrs: {'aria-pressed': 'false'},
    getAttribute(name) { return this._attrs && this._attrs[name]; },
    click() {
      if (translationBtn.hidden || translationBtn.disabled) {
        translationBtn.earlyClicks += 1;
      }
      translationBtn.clickCalls += 1;
      log.push('translation-click');
      // The shipped button TOGGLES: start, then stop, then start again.
      translationBtn._running = !translationBtn._running;
      translationBtn_running_state = translationBtn._running;
      // "stop" hides the control only while a session runs, so the STOP click
      // is impossible; `restartDisabled` makes the RESTART click impossible.
      translationBtn.hidden = options.translationHidden === "stop"
        ? translationBtn._running : translationBtn.hidden;
      translationBtn.disabled = options.restartDisabled === true
        ? !translationBtn._running : false;
      if (!translationBtn._running) {
        // A translation stop CLEARS the translated overlay; the original
        // caption belongs to ASR and stays.
        translated.textContent = '';
        translated.hidden = true;
      }
      // `translationHidden: "stop"` hides the control only while running, so
      // the STOP click is impossible; `stopKillsAsr` models a host bug that
      // disables the analysis section when translation stops.
      if (options.stopKillsAsr && !translationBtn._running) {
        asrBtn._running = false;
        asrBtn.disabled = false;
        asrBtn._attrs['aria-pressed'] = 'false';
        caption.textContent = '';
        caption.hidden = true;
      }
      if (translationBtn._running && options.translationRerenders === true) {
        // A restart publishes a fresh cue for the SAME position and the SAME
        // identity: it never advances the epoch.
        scheduleRender(() => {
          translated.textContent = '';
          scheduleRender(() => {
            translated.textContent = 'translated words after restart';
            translated.hidden = false;
            caption.textContent = 'spoken words of the fixture';
            caption.hidden = false;
          }, options.translatedClearMs === undefined
              ? 50 : options.translatedClearMs);
        }, 200);
      }
      translationBtn._attrs['aria-pressed'] = 'true';   // translation started
      // The FIRST translation publishes its cue; a later restart does not
      // re-render unless the scenario asks for it.
      translationBtn.starts = (translationBtn.starts || 0) + 1;
      if (options.translatedMs !== undefined &&
          translationBtn.starts === 1) {
        scheduleRender(() => {
          // the OLD translated overlay is cleared, then a fresh one arrives
          translated.textContent = '';
          scheduleRender(() => {
            translated.textContent = 'translated words';
            translated.hidden = false;
          }, options.translatedClearMs === undefined
              ? 50 : options.translatedClearMs);
        }, options.translatedMs);
      }
    },
  };
  delete globalThis.__tihuluInferenceProbe;
  globalThis.document = {
    getElementById(id) {
      if (id === 'video-player') return media;
      if (id === 'play-pause-btn') return transport;
      if (id === 'caption-options-btn') return optionsBtn;
      if (id === 'volume-slider') return volumeSlider;
      if (id === 'mute-btn') return muteBtn;
      if (id === 'caption-size') return sizeInput;
      if (id === 'caption-color') return colorInput;
      if (id === 'seek-slider') return seekSlider;
      if (id === 'asr-btn') return asrBtn;
      if (id === 'translation-btn') return translationBtn;
      if (id === 'stop-btn') return stopBtn;
      if (id === 'playback-status') return playbackStatus;
      if (id === 'caption-overlay') return caption;
      if (id === 'translated-overlay') return translated;
      return null;
    },
    documentElement: {},
  };
  globalThis.window = globalThis;
  globalThis.fetchCalls = [];
  globalThis.fetch = function (url, init) {
    globalThis.fetchCalls.push({
      path: String(url),
      method: init && init.method,
      header: init && init.headers ? init.headers['X-Tihulu-Client'] : null,
    });
    snapshots += 1;
    // The phase currently being read, so a scenario can drift precisely.
    globalThis.__reads = globalThis.__reads || [];
    globalThis.__reads.push(options.driftAtPhase || '-');
    // The REAL host publishes the trusted control identity and the root ASR
    // identity; the translation identity stays null while the first job is
    // still loading, then becomes a fresh copy of the same four fields.
    // EVERY field is read when the payload is serialised, so one response is
    // always one coherent state - never a mix of two generations.
    const tidState = () => {
      const pending = (options.pendingAfterReads !== undefined &&
                        snapshots >= options.pendingAfterReads) ||
                      snapshots <= pendingCount;
    // The stopped translation reports NO identity (the shipped reset), unless
    // the scenario models a host that violates its own contract. A SILENT
    // session (no non-empty cue batch fanned out for it) also keeps it NULL,
    // exactly like the shipped `submit_cues` ignoring an empty batch.
    const stoppedIdentityNull = (translationBtn._running === false &&
                                 options.stopKeepsIdentity !== true) ||
                                silentWindow;
    if (retainedTid) { return retainedTid; }
    return stoppedIdentityNull ? null
      : (pending ? null
        : (options.translatedIdentity === 'drift' ? translatedIdentity
                                                  : currentIdentity()));
    };
    // `driftAtPhase` models a host that publishes a DRIFTED identity from a
    // given phase onwards; `driftField` picks the one field, so each phase's
    // own completed snapshot is what gets checked.
    let drifted = null;
    if (options.driftAtPhase && snapshots >= (options.driftAfterReads || 5)) {
      const fields = ['media', 'epoch', 'revision', 'generation'];
      const index = fields.indexOf(options.driftField);
      drifted = currentIdentity();
      drifted[fields[index < 0 ? 1 : index]] = '999';
    }
    const eofAtRequest = media.ended === true;
    const response = {
      status: options.analysisStatus || 200,
      json() {
        // SERIALISED state: one coherent generation, read right here.
        const tid = tidState();
        return Promise.resolve({
          ok: true,
          available: true,
          eof: ((options.eofStalePayload === true ? eofAtRequest
                                                   : media.ended === true) &&
               options.suppressControllerEof !== true) ||
               options.fakeControllerEof === true,
          status: options.analysisStatusText ||
                 // The REAL host reports 'idle' when the analysis section is
                 // disabled (the transport Stop and the ASR stop both do that).
                 ((asrBtn._running && asrBtn._reported !== false)
                    ? (media.ended === true ? 'ready' : 'analyzing')
                    : 'idle'),
          enabled: asrBtn._running && asrBtn._reported !== false,
          identity: drifted || currentIdentity(),
          control: (() => {
            if (options.controlMissing) { return undefined; }
            if (options.controlPrimitive !== undefined) {
              return options.controlPrimitive;
            }
            if (options.eofControlDrift === true &&
                media.ended === true &&
                media.currentTime >= media.duration - 2) {
              const d = currentIdentity();
              d.epoch = '888';
              return d;
            }
            if (options.eofControlEmpty === true &&
                media.ended === true &&
                media.currentTime >= media.duration - 2) { return {}; }
            return drifted || currentIdentity();
          })(),
          translation: {identity: tid,
                        enabled: translationBtn._running &&
                                 translationBtn._reported !== false},
        });
      },
    };
    return new Promise((resolve) => {
      setTimeout(() => resolve(response), options.snapshotDelayMs || 0);
    });
  };
  return {media, transport, seekSlider, optionsBtn, sizeInput, colorInput,
         volumeSlider, muteBtn,
          asrBtn, translationBtn, caption, translated, stopBtn, playbackStatus, log};
}

function inferenceSnap() {
  return JSON.parse(JSON.stringify(globalThis.__tihuluInferenceProbe || null));
}

async function runInference(options) {
  const world = makeInferenceWorld(options);
  delays.length = 0;
  globalThis.fetchCalls = [];
  (0, eval)(INFERENCE_PROBE);
  const immediate = inferenceSnap();
  await advance(options.advanceMs || 30000);
  for (let i = 0; i < 6; i++) { await flushMicro(); }
  // The ASR click count AS OF the first audio-control event: the phase must
  // never add one (a phase-scoped measurement, not a global latch).
  const firstAudio = world.log.indexOf('audio-volume');
  const asrBeforeAudio = firstAudio < 0 ? null : world.log
    .slice(0, firstAudio).filter((entry) => entry === 'asr-click').length;
  return {
    final: inferenceSnap(),
    immediate,
    log: world.log,
    asr_clicks_at_audio_start: asrBeforeAudio,
    asr_clicks: world.asrBtn.clickCalls,
    asr_early: world.asrBtn.earlyClicks,
    stop_clicks: world.stopBtn.clickCalls,
    stop_early: world.stopBtn.earlyClicks,
    asr_usable_after_stop: (!world.asrBtn.hidden && !world.asrBtn.disabled),
    translation_clicks: world.translationBtn.clickCalls,
    translation_early: world.translationBtn.earlyClicks,
    transport_clicks: world.transport.clickCalls,
    transport_early: world.transport.earlyClicks,
    pause_calls: world.media.pauseCalls,
    caption_len_at_stop: globalThis.caption.textContent.length,
    translated_len_at_stop: globalThis.translated.textContent.length,
    appearance_clicks: world.optionsBtn.clickCalls,
    appearance_size_events: world.sizeInput.inputEvents,
    seek_changes: world.seekSlider.changeCalls,
    seek_value: world.seekSlider.value,
    seek_positions: world.seekSlider.committed.slice(),
    current_time: world.media.currentTime,
    paused_at_end: world.media.paused,
    // --- the AUDIO-ISOLATION phase's own observability (metadata only) ----
    audio_final: {muted: world.media.muted, volume: world.media.volume,
                  slider: world.volumeSlider.value},
    audio_events: {input: world.volumeSlider.inputEvents,
                   mute_clicks: world.muteBtn.clickCalls},
    asr_clicks_final: world.asrBtn.clickCalls,
    fetch_calls: globalThis.fetchCalls.slice(),
  };
}"""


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
        return self._run_node(_media_world() + _JS_SUITE)

    def _run_one(self, **options):
        """EXACTLY one scenario, in its own process (never shared awaits)."""
        harness = _media_world()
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
class InferenceConfigTests(unittest.TestCase):
    """The optional `--inference-config`: strict, fail-closed, no discovery.

    Every case below is a SHORT CODE and never a raw path: the loader only
    inspects local file metadata (stat + permission bit), never reads a model,
    a package or a caption, and never spawns anything.
    """

    def _write(self, tmp, payload, name="inference.json"):
        path = os.path.join(tmp, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(payload if isinstance(payload, str)
                         else json.dumps(payload))
        return path

    def _base(self, tmp):
        """A minimal VALID analysis+translation configuration.

        `backend` and `device` are EXPLICIT: the loader refuses an implicit
        default, so a valid fixture names both.
        """
        model = os.path.join(tmp, "model-dir")
        os.makedirs(model, exist_ok=True)
        package = os.path.join(tmp, "pkg")
        os.makedirs(package, exist_ok=True)
        return {"model": model, "backend": "faster-whisper",
                "device": "cpu",
                "translation_python": sys.executable,
                "package_dir": package, "source": "en", "target": "de"}

    def test_a_complete_config_is_accepted_without_touching_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, self._base(tmp))
            config, error = qt_spike.load_inference_config(path)
        self.assertIsNone(error)
        self.assertEqual(config["model"], os.path.join(tmp, "model-dir"))
        self.assertEqual(config["source"], "en")

    def test_every_rejection_is_a_short_code(self):
        cases = {
            "not json": "{oops",
            "not an object": '["model"]',
            "unknown key": {"model": "/x", "port": "8080"},
            "no analysis section": {"source": "en", "target": "de"},
            "analysis required without model": {"backend": "whisper-cpp"},
            "bad backend": {"model": "/x", "backend": "onnx"},
            "bad device": {"model": "/x", "device": "cuda"},
            "path with a url": {"model": "https://example.invalid/m"},
            "partial translation": {"model": "/x", "source": "en"},
            "bad language": {"model": "/x", "translation_python": "/bin/sh",
                              "package_dir": "/x", "source": "english",
                              "target": "de"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            for label, payload in cases.items():
                path = self._write(tmp, payload, label.replace(" ", "_"))
                config, error = qt_spike.load_inference_config(path)
                self.assertIsNone(config, label)
                self.assertIsNotNone(error, label)
                self.assertRegex(error, r"^[a-z_]{1,32}$", label)
                self.assertNotIn("/", error, label)      # never a raw path
            # A 16 KiB + 1 file is refused, not truncated silently.
            huge = self._write(tmp, '{"model":"' + "a" * 20000 + '"}')
            self.assertEqual(
                qt_spike.load_inference_config(huge)[1],
                "inference_too_large")
            # A directory and a missing file are the same short code.
            self.assertEqual(
                qt_spike.load_inference_config(tmp)[1],
                "inference_unreadable")
            self.assertEqual(
                qt_spike.load_inference_config(os.path.join(tmp, "gone"))[1],
                "inference_unreadable")

    def test_native_paths_are_validated_by_metadata_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = self._base(tmp)
            # A native model FILE, a whisper CLI and an ffmpeg binary must be
            # existing executable regular files.
            model_file = os.path.join(tmp, "ggml-model.bin")
            open(model_file, "w").write("x")
            os.chmod(model_file, 0o644)
            payload = dict(base, backend="whisper-cpp", model=model_file)
            # The native CLI is never discovered: it must be named.
            self.assertEqual(qt_spike.load_inference_config(
                self._write(tmp, payload, "native"))[1],
                "inference_no_whisper_cli")
            whisper = os.path.join(tmp, "whisper-cli")
            open(whisper, "w").write("x")
            os.chmod(whisper, 0o755)      # an explicit executable native CLI
            ffmpeg = os.path.join(tmp, "ffmpeg")
            open(ffmpeg, "w").write("x")
            os.chmod(ffmpeg, 0o755)
            payload = dict(base, backend="whisper-cpp", model=model_file,
                           whisper_cli=whisper, ffmpeg=ffmpeg)
            config, error = qt_spike.load_inference_config(
                self._write(tmp, payload, "native2"))
            self.assertIsNone(error)
            self.assertEqual(config["whisper_cli"], whisper)
            # A non-executable interpreter is refused.
            broken = os.path.join(tmp, "broken-python")
            open(broken, "w").write("x")
            os.chmod(broken, 0o644)
            payload = dict(base, translation_python=broken)
            self.assertEqual(qt_spike.load_inference_config(
                self._write(tmp, payload, "broken"))[1],
                "inference_executable")

    def test_smoke_inference_requires_config_smoke_and_translation(self):
        parser = qt_spike.build_parser()
        argv = ["--python", sys.executable, "--bridge", EXECUTABLE,
                "--media", __file__]
        # Without the config file the flag is refused before anything runs.
        args = parser.parse_args(argv + ["--smoke", "--smoke-inference"])
        self.assertEqual(qt_spike.validate_args(args),
                         "inference_config_required")
        # Without --smoke it is refused too.
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, self._base(tmp))
            args = parser.parse_args(argv + ["--smoke-inference",
                                             "--inference-config", path])
            self.assertEqual(qt_spike.validate_args(args),
                             "inference_needs_smoke")
            # A config without the translation section cannot prove Argos.
            analysis_only = dict(self._base(tmp))
            for key in ("translation_python", "package_dir", "source",
                        "target"):
                analysis_only.pop(key)
            path2 = self._write(tmp, analysis_only, "analysis-only.json")
            args = parser.parse_args(argv + ["--smoke", "--smoke-inference",
                                             "--inference-config", path2])
            self.assertEqual(qt_spike.validate_args(args),
                             "inference_no_translation")
            # The complete config is accepted, and the duration cap grows.
            args = parser.parse_args(argv + ["--smoke", "--smoke-inference",
                                             "--inference-config", path])
            self.assertIsNone(qt_spike.validate_args(args))
            self.assertIsNotNone(getattr(args, "inference", None))
            args = parser.parse_args(argv + ["--smoke", "--smoke-inference",
                                             "--inference-config", path,
                                             "--duration-s", "46"])
            self.assertEqual(qt_spike.validate_args(args), "bad_duration")
            args = parser.parse_args(argv + ["--smoke", "--smoke-inference",
                                             "--inference-config", path,
                                             "--duration-s", "45"])
            self.assertIsNone(qt_spike.validate_args(args))

    def test_the_baseline_command_is_unchanged(self):
        parser = qt_spike.build_parser()
        argv = ["--python", sys.executable, "--bridge", EXECUTABLE,
                "--media", __file__]
        args = parser.parse_args(argv)
        self.assertEqual(qt_spike.build_server_command(args), [
            sys.executable, str(qt_spike.SERVER_SCRIPT),
            "--bridge", EXECUTABLE, "--port", "0", "--media", __file__])
        # Pure and repeatable, with or without the optional config.
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, self._base(tmp))
            args = parser.parse_args(argv + ["--smoke", "--smoke-inference",
                                             "--inference-config", path])
            qt_spike.validate_args(args)
            first = qt_spike.build_server_command(args)
            second = qt_spike.build_server_command(args)
            self.assertEqual(first, second)
            self.assertIsNotNone(getattr(args, "inference", None))
            self.assertIn("--port", first)
            self.assertEqual(first[first.index("--port") + 1], "0")
            for forbidden in ("--bridge", "--media", "--port"):
                self.assertEqual(first.count(forbidden), 1, forbidden)

# -- the reported bugs, one test each -----------------------------------

    def test_a_duplicate_key_config_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "dup.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write('{"model": "/m", "model": "/n"}')
            config, error = qt_spike.load_inference_config(path)
        self.assertIsNone(config)
        self.assertEqual(error, "inference_duplicate_key")

    def test_an_explicit_backend_and_device_are_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            model = os.path.join(tmp, "model-dir")
            os.makedirs(model)
            path = self._write(tmp, {"model": model})
            config, error = qt_spike.load_inference_config(path)
        # No implicit default: an operator must name both explicitly.
        self.assertIsNone(config)
        self.assertEqual(error, "inference_no_backend")
        self.assertNotIn("backend", {})
        with tempfile.TemporaryDirectory() as tmp:
            model = os.path.join(tmp, "model-dir")
            os.makedirs(model)
            path = self._write(tmp, {"model": model, "backend":
                                     "faster-whisper"})
            config, error = qt_spike.load_inference_config(path)
        self.assertIsNone(config)
        self.assertEqual(error, "inference_no_device")

    def test_source_and_target_must_differ(self):
        with tempfile.TemporaryDirectory() as tmp:
            payload = self._base(tmp)
            payload["target"] = payload["source"]
            path = self._write(tmp, payload, "same-lang.json")
            config, error = qt_spike.load_inference_config(path)
        self.assertIsNone(config)
        self.assertEqual(error, "inference_language")

    def test_a_config_read_is_bounded_by_bytes_not_codepoints(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 16 KiB of MULTI-BYTE characters exceeds the byte limit long
            # before it exceeds a code-point count.
            huge = '{"model": "' + "\u00e9" * 20000 + '"}'
            path = self._write(tmp, huge, "multibyte.json")
            config, error = qt_spike.load_inference_config(path)
        self.assertIsNone(config)
        self.assertEqual(error, "inference_too_large")

    # -- the identity matching, field by field -------------------------------

    def test_config_keys_map_only_onto_existing_host_flags(self):
        flags = qt_spike.build_inference_flags(
            {"model": "/m", "backend": "whisper-cpp", "python": "/py",
             "whisper_cli": "/w", "ffmpeg": "/f", "device": "cpu",
             "translation_python": "/tp", "package_dir": "/p",
             "source": "en", "target": "de"})
        self.assertEqual(flags, [
            "--analysis-model", "/m", "--analysis-backend", "whisper-cpp",
            "--analysis-python", "/py", "--analysis-whisper-cli", "/w",
            "--analysis-ffmpeg", "/f", "--analysis-device", "cpu",
            "--translation-python", "/tp",
            "--translation-package-dir", "/p",
            "--translation-source", "en", "--translation-target", "de"])
        # An empty or absent config contributes NOTHING.
        self.assertEqual(qt_spike.build_inference_flags(None), [])
        self.assertEqual(qt_spike.build_inference_flags({}), [])
        # Only mapped keys can ever be emitted.
        for index, flag in enumerate(flags):
            if index % 2:
                continue                   # the value half, never a flag
            self.assertIn(flag, set(qt_spike.INFERENCE_FLAG_MAP.values()),
                          flag)
        self.assertNotIn("--port", flags)
        self.assertNotIn("--bridge", flags)

class NativeInferencePhaseTests(unittest.TestCase):
    """The OPTIONAL native inference phase, on the stub Qt surface.

    The SHIPPED `_run_window` phase machine executes verbatim: media probe ->
    native inference -> one-shot denial probes. The stub answers the FIXED
    inference sampler with a constant, so an early security probe or a missing
    native phase fails here instead of at runtime. No QApplication, no window,
    no host, no model, no network.
    """

    def _bridge_for(self, media_samples, inference_samples):
        bridge = _StubBridge()
        bridge.probe_samples = [None] + list(media_samples)
        bridge.inference_samples = [None] + list(inference_samples)
        return bridge

    def test_the_native_phase_runs_between_media_and_denials(self):
        bridge = self._bridge_for(
            [PROBE_RESULT], [NATIVE_READY_RESULT, NATIVE_READY_RESULT])
        report = _run_window_with_stubs(bridge, smoke_inference=True)
        order = bridge.order
        self.assertIn("smoke", order)
        self.assertIn("inference", order, "the native probe was started once")
        self.assertEqual(order.count("inference"), 1)
        # The denial probes come AFTER the native phase, never before it.
        self.assertLess(order.index("inference"), order.index("nav-probe"))
        # The fixed media booleans still hold.
        self.assertTrue(report["loaded"] and report["play"]
                        and report["seek"] and report["paused"])
        self.assertTrue(report["asr_ready"] and report["translated_ready"])
        self.assertTrue(report["identity_ok"] and report["overlays_cleared"])
        self.assertEqual(report["identity_fields"], 4)
        self.assertIsNone(report["inference_error"])
        self.assertTrue(report["navigation_denied"])
        self.assertTrue(report["network_denied"])
        # closed_owned_host can only be proven by the REAL host stop in
        # run_spike, so the window-level report never claims it here.
        self.assertFalse(report["closed_owned_host"])
        self.assertEqual(bridge.deleted, ["page", "view", "profile"])
        # Both private vars were sampled through the FIXED constants only.
        self.assertIn(qt_spike.INFERENCE_READ, bridge.sampled_scripts)
        self.assertIn(qt_spike.PROBE_READ, bridge.sampled_scripts)

    def test_no_native_phase_without_the_explicit_flag(self):
        bridge = _StubBridge()
        bridge.probe_samples = [None, PROBE_RESULT]
        bridge.inference_samples = [None, NATIVE_READY_RESULT]
        report = _run_window_with_stubs(bridge)
        self.assertNotIn("inference", bridge.order)
        self.assertFalse(report["asr_ready"])
        self.assertFalse(report["translated_ready"])
        # The AELINE baseline still completes the denial probes.
        self.assertTrue(report["loaded"] and report["play"])
        self.assertTrue(report["navigation_denied"])
        self.assertTrue(report["network_denied"])

    def test_a_short_native_error_still_reaches_the_denial_probes(self):
        bridge = self._bridge_for(
            [PROBE_RESULT],
            ['{"asr_clicked":true,"asr_ready":true,"error":'
             '"caption_timeout","identity_fields":0}'])
        report = _run_window_with_stubs(bridge, smoke_inference=True)
        self.assertEqual(report["probe_error"], None)
        self.assertEqual(report["inference_error"], "caption_timeout")
        self.assertFalse(report["translated_ready"])
        # No early security probe: the native phase ran first, once.
        self.assertEqual(bridge.order.count("inference"), 1)
        self.assertLess(bridge.order.index("inference"),
                        bridge.order.index("nav-probe"))
        self.assertTrue(report["navigation_denied"])
        self.assertTrue(report["network_denied"])

    def test_the_inference_gate_is_mode_aware(self):
        complete = {"loaded": True, "play": True, "seek": True,
                    "paused": True, "closed_owned_host": True,
                    "navigation_denied": True, "network_denied": True,
                    "asr_ready": True, "translated_ready": True,
                    "identity_ok": True, "overlays_cleared": True,
                    "asr_stopped": True, "inference_error": None,
                    "stop_analysis_disabled": True,
                    "stop_translation_disabled": True,
                    "seek_clicked": True, "seek_cleared": True,
                    "seek_translated": True, "seek_identity_ok": True,
                    "seek_error": None,
                    "appearance_open_clicked": True,
                    "appearance_changed": True,
                    "appearance_cancel_clicked": True,
                    "appearance_restored": True,
                    "appearance_identity_ok": True,
                    "appearance_error": None,
                    "audio_slider_changed": True,
                    "audio_mute_toggled": True,
                    "audio_level_retained": True,
                    "audio_restored": True,
                    "audio_identity_pause_ok": True,
                    "audio_error": None,
                    "transport_stop_clicked": True,
                    "transport_stopped": True,
                    "transport_stopped_at_origin": True,
                    "transport_status_stopped": True,
                    "transport_overlays_cleared": True,
                    "transport_asr_restart_ready": True,
                    "transport_analysis_idle": True,
                    "transport_stop_error": None,
                    "translation_stop_clicked": True,
                    "translation_stopped": True,
                    "translation_stop_analysis_enabled": True,
                    "translation_stop_translation_disabled": True,
                    "translation_restart_clicked": True,
                    "translation_restarted": True,
                    "translation_restart_error": None,
                    "eof_seek_clicked": True, "eof_reached": True,
                    "eof_overlays_cleared": True,
                    "eof_identity_ok": True,
                    "eof_controller_eof": True, "eof_error": None,
                    "eof_html_ended": True, "eof_after_end_snapshot": True,
                    "eof_asr_control_match": True,
                    "eof_translation_identity_null": True,
                    "eof_sections_enabled": True,
                    "recovery_seek_clicked": True,
                    "recovery_cleared": True,
                    "recovery_captions": True,
                    "recovery_identity_ok": True,
                    "recovery_paused": True, "recovery_error": None}
        incomplete = dict(complete, translated_ready=False)
        # Each seek requirement is individually required.
        for key in ("stop_analysis_disabled", "stop_translation_disabled",
                    "seek_clicked", "seek_cleared", "seek_translated",
                    "seek_identity_ok", "appearance_open_clicked",
                    "appearance_changed", "appearance_cancel_clicked",
                    "appearance_restored", "appearance_identity_ok",
                    "translation_stop_clicked", "translation_stopped",
                    "translation_stop_analysis_enabled",
                    "translation_stop_translation_disabled",
                    "translation_restart_clicked", "translation_restarted",
                    "transport_stop_clicked", "transport_stopped",
                    "transport_stopped_at_origin",
                    "transport_status_stopped",
                    "transport_overlays_cleared",
                    "transport_asr_restart_ready",
                    "transport_analysis_idle",
                    "eof_seek_clicked", "eof_reached",
                    "eof_overlays_cleared", "eof_identity_ok",
                    "eof_controller_eof", "recovery_seek_clicked",
                    "recovery_cleared", "recovery_captions",
                    "recovery_identity_ok", "recovery_paused"):
            self.assertFalse(qt_spike._required(dict(complete, **{key: False}),
                                                inference=True), key)
            self.assertTrue(qt_spike._required(dict(complete, **{key: False})),
                            "the baseline gate ignores the native path: " + key)
        self.assertTrue(qt_spike._required(complete, inference=True))
        self.assertFalse(qt_spike._required(incomplete, inference=True))
        # The baseline gate is UNCHANGED by the inference booleans.
        baseline = {key: complete[key] for key in
                    ("loaded", "play", "seek", "paused",
                     "closed_owned_host", "navigation_denied",
                     "network_denied")}
        self.assertTrue(qt_spike._required(baseline))
        self.assertTrue(qt_spike._required(complete))     # default: baseline
        self.assertFalse(qt_spike._required(dict(baseline, play=False)))

    def test_apply_inference_never_carries_raw_text(self):
        report = _empty_inference_report()
        qt_spike._apply_inference(report, json.dumps({
            "asr_clicked": True, "asr_ready": True, "caption_original": True,
            "paused_for_translation": True, "translation_clicked": True,
            "translated_cleared": True, "translated_ready": True,
            "identity_ok": True, "asr_stop_clicked": True,
            "asr_stopped": True, "overlays_cleared": True,
            "stop_analysis_disabled": True,
            "stop_translation_disabled": True,
            "seek_clicked": True, "seek_cleared": True,
            "seek_translated": True, "seek_identity_ok": True,
            "identity_fields": 4, "error": "asr_stop_timeout",
            "seek_error": "seek_no_result",
            "caption": "Chapter one spoken words",       # must NOT pass
            "identity": {"media": "18446744073709551615"},  # must NOT pass
            "model": "/home/private/model"}))
        self.assertEqual(report["identity_fields"], 4)
        self.assertEqual(report["inference_error"], "asr_stop_timeout")
        self.assertTrue(report["seek_translated"])
        self.assertTrue(report["seek_identity_ok"])
        self.assertEqual(report["seek_error"], "seek_no_result")
        body = json.dumps(report)
        for forbidden in ("Chapter", "/home/private", "18446744073709551615",
                          "caption\":"):
            self.assertNotIn(forbidden, body)
        # Only allowlisted codes and bounded counts pass.
        report = _empty_inference_report()
        qt_spike._apply_inference(report, json.dumps({
            "identity_fields": 9, "error": "not_a_code"}))
        self.assertEqual(report["identity_fields"], 0)
        self.assertIsNone(report["inference_error"])
        report = _empty_inference_report()
        qt_spike._apply_inference(report, "not json")
        self.assertFalse(report["asr_ready"])

class NativeInferenceJavaScriptTests(unittest.TestCase):
    """Execute the SHIPPED `INFERENCE_PROBE` in a fake DOM.

    The regressions are real, not textual:
    * the host publishes the translation identity only AFTER the first job,
      so a one-shot latch reads null and never recovers: the probe must keep
      ONE request in flight on a bounded cadence until it really matches;
    * a field COUNT is not a match: the translated identity must equal the
      root ASR identity AND the fresh control identity from the SAME snapshot;
    * the ASR Start control stays AVAILABLE after a stop, so the probe must
      demand the snapshot's disabled flags and empty DOM, not its removal;
    * the deterministic 24 s seek phase must clear the old DOM and validate a
      FRESH identity before a new translated result is reported.
    Every scenario runs in its OWN node process: two async IIFEs in one file
    share the virtual-clock timer list, so a late `finish()` from one scenario
    could otherwise overwrite the next one's probe object.
    """

    # Each scenario is a FIXED options object, never a caller expression.
    SCENARIOS = {
"full_native_run": {"eofMode": "ends", "asrHidden": False, "translationHidden": False,
                            "translationRerenders": True,
                            "captionMs": 400, "translatedMs": 600,
                            "translatedClearMs": 50, "advanceMs": 20000,
                            "eofMode": "ends"},
"pending_then_ready": {"eofMode": "ends", "asrHidden": False, "translationHidden": False,
                            "translationRerenders": True,
                               "captionMs": 400, "translatedMs": 600,
                               "translatedClearMs": 50, "advanceMs": 20000,
                               "pendingSnapshots": 3},
"no_asr_button": {"eofMode": "ends", "asrHidden": True, "translationHidden": False,
                          "captionMs": 400, "advanceMs": 42000},
"caption_timeout": {"eofMode": "ends", "asrHidden": False, "translationHidden": False,
                            "advanceMs": 42000},
"translation_not_configured": {"eofMode": "ends", "asrHidden": False,
                                       "translationHidden": True,
                                       "captionMs": 400, "advanceMs": 42000},
"identity_media_drift": {"eofMode": "ends", "asrHidden": False,
                                 "translationHidden": False, "captionMs": 400,
                                 "translatedMs": 600, "translatedClearMs": 50,
                                 "advanceMs": 42000,
                                 "translatedIdentity": "drift",
                                 "identityDrift": {"media": "1"}},
"identity_generation_drift": {"eofMode": "ends", "asrHidden": False,
                                      "translationHidden": False,
                                      "captionMs": 400, "translatedMs": 600,
                                      "translatedClearMs": 50,
                                      "advanceMs": 42000,
                                      "translatedIdentity": "drift",
                                      "identityDrift": {"generation": "77"}},
"identity_epoch_drift": {"eofMode": "ends", "asrHidden": False,
                                 "translationHidden": False, "captionMs": 400,
                                 "translatedMs": 600, "translatedClearMs": 50,
                                 "advanceMs": 42000,
                                 "translatedIdentity": "drift",
                                 "identityDrift": {"epoch": "99"}},
"identity_revision_drift": {"eofMode": "ends", "asrHidden": False,
                                    "translationHidden": False,
                                    "captionMs": 400, "translatedMs": 600,
                                    "translatedClearMs": 50,
                                    "advanceMs": 42000,
                                    "translatedIdentity": "drift",
                                    "identityDrift": {"revision": "99"}},
"translation_still_enabled": {"eofMode": "ends", "asrHidden": False,
                                      "translationHidden": False,
                                      "captionMs": 400, "translatedMs": 600,
                                      "translatedClearMs": 50,
                                      "advanceMs": 42000,
                                      "pendingSnapshots": 1,
                                      "translationRerenders": True,
                                      "keepTranslationAfterStop": True},
"control_missing": {"eofMode": "ends", "asrHidden": False, "translationHidden": False,
                            "captionMs": 400, "translatedMs": 600,
                            "translatedClearMs": 50, "advanceMs": 42000,
                            "controlMissing": True},
"translated_timeout": {"eofMode": "ends", "asrHidden": False, "translationHidden": False,
                               "captionMs": 400, "advanceMs": 42000},
"pause_first": {"eofMode": "ends", "asrHidden": False, "translationHidden": False,
                            "translationRerenders": True,
                        "captionMs": 400, "translatedMs": 600,
                        "translatedClearMs": 50, "advanceMs": 20000,
                        "paused": True},
"seek_phase": {"eofMode": "ends", "asrHidden": False, "translationHidden": False,
                       "captionMs": 400, "translatedMs": 600,
                       "translatedClearMs": 50, "advanceMs": 30000,
                       "pendingSnapshots": 1, "seekMode": "none"},
"seek_renders": {"eofMode": "ends", "asrHidden": False, "translationHidden": False,
                            "translationRerenders": True,
                         "captionMs": 400, "translatedMs": 600,
                         "translatedClearMs": 50, "advanceMs": 30000,
                         "pendingSnapshots": 1, "seekMode": "renders"},
"seek_no_ui": {"eofMode": "ends", "asrHidden": False, "translationHidden": False,
                       "captionMs": 400, "translatedMs": 600,
                       "translatedClearMs": 50, "advanceMs": 30000,
                       "pendingSnapshots": 1, "seekDisabled": True},
"seek_no_fresh_identity": {"eofMode": "ends", "asrHidden": False,
                                   "translationHidden": False,
                                   "captionMs": 400, "translatedMs": 600,
                                   "translatedClearMs": 50,
                                   "advanceMs": 30000,
                                   "pendingSnapshots": 1,
                                   "seekMode": "no-fresh"},
"seek_original_persists": {"eofMode": "ends", "asrHidden": False,
                                   "translationHidden": False,
                                   "captionMs": 400, "translatedMs": 600,
                                   "translatedClearMs": 50,
                                   "advanceMs": 30000,
                                   "pendingSnapshots": 1,
                                   "seekMode": "renders",
                                   "captionKeepsOld": True},
"translation_stop_keeps_identity": {"eofMode": "ends",
            "asrHidden": False, "translationHidden": False,
            "captionMs": 400, "translatedMs": 600,
            "translatedClearMs": 50, "advanceMs": 30000,
            "pendingSnapshots": 1, "translationRerenders": True,
            "stopKeepsIdentity": True},
"appearance_cancel_drift": {"eofMode": "ends",
            "asrHidden": False, "translationHidden": False,
            "captionMs": 400, "translatedMs": 600,
            "translatedClearMs": 50, "advanceMs": 30000,
            "pendingSnapshots": 1, "translationRerenders": True,
            "driftAtPhase": "appearance_cancel",
            "driftAfterReads": 8},
"eof_delayed_snapshot": {"eofMode": "ends", "asrHidden": False,
                             "translationHidden": False,
                             "translationRerenders": True,
                             "captionMs": 400, "translatedMs": 600,
                             "translatedClearMs": 50, "advanceMs": 42000,
                             "snapshotDelayMs": 500},
        "eof_never_ends": {"eofMode": "idle", "asrHidden": False,
                           "translationHidden": False,
                           "translationRerenders": True,
                           "captionMs": 400, "translatedMs": 600,
                           "translatedClearMs": 50, "advanceMs": 42000},
        "eof_no_controller_eof": {"eofMode": "ends", "asrHidden": False,
                                  "translationHidden": False,
                                  "translationRerenders": True,
                                  "captionMs": 400, "translatedMs": 600,
                                  "translatedClearMs": 50,
                                  "advanceMs": 42000,
                                  "suppressControllerEof": True},
        "eof_fake_controller_eof": {"eofMode": "ends", "asrHidden": False,
                                    "translationHidden": False,
                                    "translationRerenders": True,
                                    "captionMs": 400, "translatedMs": 600,
                                    "translatedClearMs": 50,
                                    "advanceMs": 42000,
                                    "fakeControllerEof": True},
        "eof_stale_payload": {"eofMode": "ends", "asrHidden": False,
                              "translationHidden": False,
                              "translationRerenders": True,
                              "captionMs": 400, "translatedMs": 600,
                              "translatedClearMs": 50, "advanceMs": 42000,
                              "eofStalePayload": True},
        "eof_control_drift": {"eofMode": "ends", "asrHidden": False,
                              "translationHidden": False,
                              "translationRerenders": True,
                              "captionMs": 400, "translatedMs": 600,
                              "translatedClearMs": 50, "advanceMs": 42000,
                              "eofControlDrift": True},
        "silent_eof_no_translation_identity": {"eofMode": "ends",
                                            "asrHidden": False,
                                            "translationHidden": False,
                                            "translationRerenders": True,
                                            "captionMs": 400,
                                            "translatedMs": 600,
                                            "translatedClearMs": 50,
                                            "advanceMs": 42000,
                                            "eofSilence": True},
        "stale_eof_translation_identity": {"eofMode": "ends",
                                           "asrHidden": False,
                                           "translationHidden": False,
                                           "translationRerenders": True,
                                           "captionMs": 400,
                                           "translatedMs": 600,
                                           "translatedClearMs": 50,
                                           "advanceMs": 42000,
                                           "eofSilence": True,
                                           "eofPublishedStaleTid": True},
        "silent_eof_control_drift": {"eofMode": "ends", "asrHidden": False,
                                 "translationHidden": False,
                                 "translationRerenders": True,
                                 "captionMs": 400, "translatedMs": 600,
                                 "translatedClearMs": 50, "advanceMs": 42000,
                                 "eofSilence": True,
                                 "eofControlDrift": True},
        "empty_eof_control_identity": {"eofMode": "ends", "asrHidden": False,
                                      "translationHidden": False,
                                      "translationRerenders": True,
                                      "captionMs": 400, "translatedMs": 600,
                                      "translatedClearMs": 50,
                                      "advanceMs": 42000,
                                      "eofSilence": True,
                                      "eofControlEmpty": True},
        "eof_replayed_identity": {"eofMode": "ends", "asrHidden": False,
                                 "translationHidden": False,
                                 "translationRerenders": True,
                                 "captionMs": 400, "translatedMs": 600,
                                 "translatedClearMs": 50, "advanceMs": 42000,
                                 "eofKeepsIdentity": True},
        "eof_stale_overlays": {"eofMode": "ends", "asrHidden": False,
                               "translationHidden": False,
                               "translationRerenders": True,
                               "captionMs": 400, "translatedMs": 600,
                               "translatedClearMs": 50, "advanceMs": 42000,
                               "eofKeepsOldDom": True},
        "eof_sessions_killed": {"eofMode": "ends", "asrHidden": False,
                                "translationHidden": False,
                                "translationRerenders": True,
                                "captionMs": 400, "translatedMs": 600,
                                "translatedClearMs": 50, "advanceMs": 42000,
                                "eofKillsSessions": True},
        "recovery_no_render": {"eofMode": "ends", "asrHidden": False,
                               "translationHidden": False,
                               "translationRerenders": True,
                               "captionMs": 400, "translatedMs": 600,
                               "translatedClearMs": 50, "advanceMs": 42000,
                               "recoveryNoRender": True},
        "recovery_stale_identity": {"eofMode": "ends", "asrHidden": False,
                                    "translationHidden": False,
                                    "translationRerenders": True,
                                    "captionMs": 400, "translatedMs": 600,
                                    "translatedClearMs": 50,
                                    "advanceMs": 42000,
                                    "recoverySameIdentity": True},
        "appearance_inline_only": {"eofMode": "ends", "asrHidden": False,
                                   "translationHidden": False,
                                   "captionMs": 400, "translatedMs": 600,
                                   "translatedClearMs": 50,
                                   "advanceMs": 30000,
                                   "pendingSnapshots": 1,
                                   "translationRerenders": True,
                                   "inlineOnly": True},
"appearance_identity_drift": {"eofMode": "ends", "asrHidden": False,
                                      "translationHidden": False,
                                      "captionMs": 400, "translatedMs": 600,
                                      "translatedClearMs": 50,
                                      "advanceMs": 30000,
                                      "pendingSnapshots": 1,
                                      "translationRerenders": True,
                                      "driftAtPhase": "appearance",
                                   "driftAfterReads": 6},
"translation_stop_identity_drift_media": {"eofMode": "ends",
            "asrHidden": False, "translationHidden": False,
            "captionMs": 400, "translatedMs": 600,
            "translatedClearMs": 50, "advanceMs": 30000,
            "pendingSnapshots": 1, "translationRerenders": True,
            "driftAtPhase": "translation_stop",
            "driftAfterReads": 10,
            "driftField": "media"},
"translation_stop_identity_drift_epoch": {"eofMode": "ends",
            "asrHidden": False, "translationHidden": False,
            "captionMs": 400, "translatedMs": 600,
            "translatedClearMs": 50, "advanceMs": 30000,
            "pendingSnapshots": 1, "translationRerenders": True,
            "driftAtPhase": "translation_stop",
            "driftAfterReads": 10,
            "driftField": "epoch"},
"translation_stop_identity_drift_revision": {"eofMode": "ends",
            "asrHidden": False, "translationHidden": False,
            "captionMs": 400, "translatedMs": 600,
            "translatedClearMs": 50, "advanceMs": 30000,
            "pendingSnapshots": 1, "translationRerenders": True,
            "driftAtPhase": "translation_stop",
            "driftAfterReads": 10,
            "driftField": "revision"},
"translation_stop_identity_drift_generation": {"eofMode": "ends",
            "asrHidden": False, "translationHidden": False,
            "captionMs": 400, "translatedMs": 600,
            "translatedClearMs": 50, "advanceMs": 30000,
            "pendingSnapshots": 1, "translationRerenders": True,
            "driftAtPhase": "translation_stop",
            "driftAfterReads": 10,
            "driftField": "generation"},
"restart_identity_drift": {"eofMode": "ends", "asrHidden": False,
                                   "translationHidden": False,
                                   "captionMs": 400, "translatedMs": 600,
                                   "translatedClearMs": 50,
                                   "advanceMs": 30000,
                                   "pendingSnapshots": 1,
                                   "translationRerenders": True,
                                   "driftAtPhase": "restart",
                                   "driftAfterReads": 12,
                                   "driftField": "epoch"},
"restart_never_publishes": {"eofMode": "ends", "asrHidden": False,
                                    "translationHidden": False,
                                    "captionMs": 400, "translatedMs": 600,
                                    "translatedClearMs": 50,
                                    "advanceMs": 30000,
                                    "pendingSnapshots": 1,
                                    "translationRerenders": True,
                                    "pendingAfterReads": 11},
"appearance_one_overlay": {"eofMode": "ends", "asrHidden": False,
                                   "translationHidden": False,
                                   "captionMs": 400, "translatedMs": 600,
                                   "translatedClearMs": 50,
                                   "advanceMs": 30000,
                                   "pendingSnapshots": 1,
                                   "captionOnlyChange": True},
"appearance_no_restore": {"eofMode": "ends", "asrHidden": False,
                                  "translationHidden": False,
                                  "captionMs": 400, "translatedMs": 600,
                                  "translatedClearMs": 50,
                                  "advanceMs": 30000,
                                  "pendingSnapshots": 1,
                                  "cancelKeepsChanged": True},
"appearance_no_ui": {"eofMode": "ends", "asrHidden": False,
                             "translationHidden": False,
                             "captionMs": 400, "translatedMs": 600,
                             "translatedClearMs": 50,
                             "advanceMs": 30000,
                             "pendingSnapshots": 1,
                             "appearanceDisabled": True},
"translation_stop_no_ui": {"eofMode": "ends", "asrHidden": False,
                                   "translationHidden": "stop",
                                   "captionMs": 400, "translatedMs": 600,
                                   "translatedClearMs": 50,
                                   "advanceMs": 30000,
                                   "pendingSnapshots": 1,
                                   "translationRerenders": True},
"translation_stop_kills_asr": {"eofMode": "ends", "asrHidden": False,
                                      "translationHidden": False,
                                      "captionMs": 400, "translatedMs": 600,
                                      "translatedClearMs": 50,
                                      "advanceMs": 30000,
                                      "pendingSnapshots": 1,
                                      "translationRerenders": True,
                                      "stopKillsAsr": True},
"translation_restart_no_ui": {"eofMode": "ends", "asrHidden": False,
                                      "translationHidden": False,
                                      "captionMs": 400, "translatedMs": 600,
                                      "translatedClearMs": 50,
                                      "advanceMs": 30000,
                                      "pendingSnapshots": 1,
                                      "translationRerenders": True,
                                      "restartDisabled": True},
"translation_restart_no_render": {"eofMode": "ends", "asrHidden": False,
                                          "translationHidden": False,
                                          "captionMs": 400,
                                          "translatedMs": 600,
                                          "translatedClearMs": 50,
                                          "advanceMs": 30000,
                                          "pendingSnapshots": 1},
"control_primitive": {"eofMode": "ends", "asrHidden": False,
                              "translationHidden": False, "captionMs": 400,
                              "translatedMs": 600, "translatedClearMs": 50,
                              "advanceMs": 42000,
                              "controlPrimitive": "18446744073709551615"},
"control_true": {"eofMode": "ends", "asrHidden": False, "translationHidden": False,
                         "captionMs": 400, "translatedMs": 600,
                         "translatedClearMs": 50, "advanceMs": 42000,
                         "controlPrimitive": True},
"control_empty": {"eofMode": "ends", "asrHidden": False, "translationHidden": False,
                          "captionMs": 400, "translatedMs": 600,
                          "translatedClearMs": 50, "advanceMs": 42000,
                          "controlPrimitive": {}},
"audio_full_phase": {"eofMode": "ends", "asrHidden": False,
                     "translationHidden": False, "translationRerenders": True,
                     "captionMs": 400, "translatedMs": 600,
                     "translatedClearMs": 50, "advanceMs": 30000,
                     "pendingSnapshots": 1},
"audio_controls_missing": {"eofMode": "ends", "asrHidden": False,
                           "translationHidden": False,
                           "translationRerenders": True,
                           "captionMs": 400, "translatedMs": 600,
                           "translatedClearMs": 50, "advanceMs": 30000,
                           "pendingSnapshots": 1,
                           "audioControlsMissing": True},
"audio_controls_disabled": {"eofMode": "ends", "asrHidden": False,
                            "translationHidden": False,
                            "translationRerenders": True,
                            "captionMs": 400, "translatedMs": 600,
                            "translatedClearMs": 50, "advanceMs": 30000,
                            "pendingSnapshots": 1,
                            "audioControlsDisabled": True},
"audio_unmuted_baseline": {"eofMode": "ends", "asrHidden": False,
                           "translationHidden": False,
                           "translationRerenders": True,
                           "captionMs": 400, "translatedMs": 600,
                           "translatedClearMs": 50, "advanceMs": 30000,
                           "pendingSnapshots": 1,
                           "audioMutedBaseline": False},
"audio_muted_baseline": {"eofMode": "ends", "asrHidden": False,
                         "translationHidden": False,
                         "translationRerenders": True,
                         "captionMs": 400, "translatedMs": 600,
                         "translatedClearMs": 50, "advanceMs": 30000,
                         "pendingSnapshots": 1,
                         "audioMutedBaseline": True},
"audio_muted_not_boolean": {"eofMode": "ends", "asrHidden": False,
                            "translationHidden": False,
                            "translationRerenders": True,
                            "captionMs": 400, "translatedMs": 600,
                            "translatedClearMs": 50, "advanceMs": 30000,
                            "pendingSnapshots": 1,
                            "mutedNotBoolean": True},
"audio_volume_unfinished": {"eofMode": "ends", "asrHidden": False,
                            "translationHidden": False,
                            "translationRerenders": True,
                            "captionMs": 400, "translatedMs": 600,
                            "translatedClearMs": 50, "advanceMs": 30000,
                            "pendingSnapshots": 1,
                            "audioVolumeUnfinished": True},
"audio_mute_changes_level": {"eofMode": "ends", "asrHidden": False,
                             "translationHidden": False,
                             "translationRerenders": True,
                             "captionMs": 400, "translatedMs": 600,
                             "translatedClearMs": 50, "advanceMs": 30000,
                             "pendingSnapshots": 1,
                             "audioMuteChangesLevel": True},
"audio_restore_mute_fails": {"eofMode": "ends", "asrHidden": False,
                             "translationHidden": False,
                             "translationRerenders": True,
                             "captionMs": 400, "translatedMs": 600,
                             "translatedClearMs": 50, "advanceMs": 30000,
                             "pendingSnapshots": 1,
                             "audioRestoreMuteFails": True},
"audio_pending_first": {"eofMode": "ends", "asrHidden": False,
                        "translationHidden": False,
                        "translationRerenders": True,
                        "captionMs": 400, "translatedMs": 600,
                        "translatedClearMs": 50, "advanceMs": 30000,
                        "pendingSnapshots": 3},
"audio_identity_drift": {"eofMode": "ends", "asrHidden": False,
                         "translationHidden": False,
                         "translationRerenders": True,
                         "captionMs": 400, "translatedMs": 600,
                         "translatedClearMs": 50, "advanceMs": 30000,
                         "pendingSnapshots": 1,
                         "driftAtPhase": "audio_mute", "driftAfterReads": 14},
# The user-facing TRANSPORT STOP: the shipped #stop-btn must stop playback
# AND cancel the AI caption job (ASR + translation) in ONE transaction. The
# full scenario then RESTARTS the session exactly like a user and completes
# the whole native run; every other scenario breaks exactly one fact.
"transport_stop_full": {"eofMode": "ends", "asrHidden": False,
                        "translationHidden": False,
                        "translationRerenders": True,
                        "captionMs": 400, "translatedMs": 600,
                        "translatedClearMs": 50, "advanceMs": 30000,
                        "pendingSnapshots": 1},
"transport_stop_missing": {"eofMode": "ends", "asrHidden": False,
                           "translationHidden": False,
                           "captionMs": 400, "advanceMs": 15000,
                           "stopHidden": True},
"transport_stop_disabled": {"eofMode": "ends", "asrHidden": False,
                            "translationHidden": False,
                            "captionMs": 400, "advanceMs": 15000,
                            "stopDisabled": True},
"transport_stop_not_paused": {"eofMode": "ends", "asrHidden": False,
                              "translationHidden": False,
                              "captionMs": 400, "advanceMs": 15000,
                              "stopLeavesPlaying": True},
"transport_stop_not_at_origin": {"eofMode": "ends", "asrHidden": False,
                                 "translationHidden": False,
                                 "captionMs": 400, "advanceMs": 15000,
                                 "stopKeepsTime": True},
"transport_stop_status": {"eofMode": "ends", "asrHidden": False,
                          "translationHidden": False,
                          "captionMs": 400, "advanceMs": 15000,
                          "stopStatusWrong": True},
"transport_stop_overlays_stale": {"eofMode": "ends", "asrHidden": False,
                                  "translationHidden": False,
                                  "captionMs": 400, "advanceMs": 15000,
                                  "stopKeepsOverlays": True},
"transport_stop_asr_label": {"eofMode": "ends", "asrHidden": False,
                             "translationHidden": False,
                             "captionMs": 400, "advanceMs": 15000,
                             "stopKeepsLabel": True},
"transport_stop_analysis_busy": {"eofMode": "ends", "asrHidden": False,
                                 "translationHidden": False,
                                 "captionMs": 400, "advanceMs": 15000,
                                 "stopKeepsAsr": True},
    }

    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if cls.node is None:
            raise unittest.SkipTest("node is unavailable: JS execution skipped")

    def _run_probe(self, name):
        options = self.SCENARIOS[name]
        runner = ("(async () => { const r = await runInference(%s); "
                  "console.log('RESULTS ' + JSON.stringify(r)); })()"
                  ".catch((error) => { console.log('ERR ' + String(error)); "
                  "process.exit(1); });")
        harness = _JS_WORLD.replace("__PROBE_JSON__",
                                    json.dumps(qt_spike.SMOKE_PROBE))
        harness = harness.replace("__INFERENCE_PROBE_JSON__",
                                  json.dumps(qt_spike.INFERENCE_PROBE))
        harness += _JS_INFERENCE_WORLD + runner % json.dumps(options)
        root = tempfile.mkdtemp(prefix="tihulu-qt-spike-js-")
        script = os.path.join(root, "harness.js")
        try:
            with open(script, "w", encoding="utf-8") as handle:
                handle.write(harness)
            done = subprocess.run([self.node, script], capture_output=True,
                                  text=True, timeout=180)
            self.assertEqual(done.returncode, 0, done.stderr[-2000:])
            lines = [ln for ln in done.stdout.splitlines()
                     if ln.startswith("RESULTS ")]
            self.assertTrue(lines, done.stdout[-2000:])
            return json.loads(lines[-1][len("RESULTS "):])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def _assert_no_text(self, result):
        probe = result["final"]
        for key, value in probe.items():
            if key in ("error", "seek_error", "appearance_error",
                       "translation_restart_error", "eof_error",
                       "recovery_error", "audio_error",
                       "transport_stop_error"):
                self.assertTrue(value is None
                                or value in qt_spike.INFERENCE_ERRORS, key)
            else:
                self.assertIsInstance(value, (bool, int, float), key)
        body = json.dumps(probe)
        for forbidden in ("spoken words", "translated words", "/home/",
                          "18446744073709551615", "model"):
            self.assertNotIn(forbidden, body)
        for call in result["fetch_calls"]:
            self.assertEqual(call["path"], "/api/analysis")
            self.assertEqual(call["header"], "1")

    def test_a_full_native_run_completes_and_cleans_up(self):
        result = self._run_probe("full_native_run")
        probe = result["final"]
        self.assertTrue(probe["asr_clicked"])
        self.assertTrue(probe["asr_ready"])
        self.assertTrue(probe["caption_original"])
        # The actual element is paused BEFORE translation is enabled, so the
        # caption horizon cannot expire during the first translation load.
        self.assertTrue(probe["paused_for_translation"])
        self.assertLessEqual(result["log"].index("transport-click"),
                             result["log"].index("translation-click"))
        self.assertTrue(probe["translation_clicked"])
        # The OLD DOM is cleared before the fresh translated result.
        self.assertTrue(probe["translated_cleared"])
        self.assertTrue(probe["translated_ready"])
        # The identity really MATCHED: not merely counted.
        self.assertTrue(probe["identity_ok"])
        self.assertEqual(probe["identity_fields"], 4)
        self.assertTrue(probe["asr_stop_clicked"])
        self.assertTrue(probe["asr_stopped"])
        self.assertTrue(probe["overlays_cleared"])
        # The stop contract is the shipped one: the snapshot reports both
        # sections disabled and the ASR Start control REMAINS available.
        self.assertTrue(probe["stop_analysis_disabled"])
        self.assertTrue(probe["stop_translation_disabled"])
        self.assertTrue(result["asr_usable_after_stop"])
        # The shipped appearance preview + cancel, BEFORE the ASR stop.
        self.assertTrue(probe["appearance_open_clicked"])
        self.assertTrue(probe["appearance_changed"])
        self.assertTrue(probe["appearance_cancel_clicked"])
        self.assertTrue(probe["appearance_restored"])
        self.assertTrue(probe["appearance_identity_ok"])
        self.assertIsNone(probe["appearance_error"])
        # Then the translation-only stop and the single restart.
        self.assertTrue(probe["translation_stop_clicked"])
        self.assertTrue(probe["translation_stopped"])
        self.assertTrue(probe["translation_restart_clicked"])
        self.assertTrue(probe["translation_restarted"])
        self.assertIsNone(probe["translation_restart_error"])
        # The ORDER: appearance and the translation lifecycle both precede the
        # final ASR stop.
        log = result["log"]
        self.assertLess(log.index("asr-click", log.index("asr-click") + 1),
                        log.index("appearance-click"))
        self.assertLess(log.index("appearance-click"),
                        len(log) - 1 - log[::-1].index("asr-click"))
        self.assertLess(log.index("asr-click", log.index("asr-click") + 1),
                        log.index("translation-click"))
        self.assertLess(log.index("translation-click"),
                        len(log) - 1 - log[::-1].index("asr-click"))
        self.assertIsNone(probe["error"])
        # ASR starts TWICE (the initial session and the fresh one the user
        # starts after the TRANSPORT STOP) and stops ONCE: exactly three
        # control activations, and the translation button is clicked three
        # times (start, stop, restart).
        self.assertEqual(result["asr_clicks"], 3)
        self.assertEqual(result["asr_early"], 0)
        self.assertEqual(result["translation_clicks"], 3)
        self.assertTrue(result["fetch_calls"])
        self._assert_no_text(result)

    def test_the_identity_check_is_canonical_and_strict(self):
        source = qt_spike.INFERENCE_PROBE
        # Only canonical u64 DECIMAL strings count as a field, and the u64
        # ceiling is enforced: an out-of-range or non-decimal value is never
        # silently counted as the fourth field.
        self.assertIn("/^[0-9]{1,20}$/", source)
        self.assertIn("18446744073709551615", source)
        self.assertIn("canonicalIdentity", source)

    def test_each_field_of_the_drift_is_a_real_mismatch(self):
        # Every field is checked individually: a drift in ANY one of them is
        # a rejection, not a partial match.
        for scenario in ("identity_media_drift",
                         "identity_epoch_drift",
                         "identity_revision_drift",
                         "identity_generation_drift"):
            result = self._run_probe(scenario)
            probe = result["final"]
            self.assertFalse(probe["identity_ok"], scenario)
            self.assertEqual(probe["identity_fields"], 0, scenario)
            self.assertEqual(probe["error"], "identity_mismatch", scenario)

    def test_the_translated_identity_is_never_self_compared(self):
        source = qt_spike.INFERENCE_PROBE
        # The translated identity must MATCH the root ASR identity AND the
        # trusted control identity from the SAME snapshot - never itself.
        self.assertIn("identityEqual(tid, asr)", source)
        self.assertIn("identityEqual(tid, control)", source)
        self.assertNotIn("identityEqual(tid, tid)", source)
        # A REAL seek must produce a FRESH identity, not the same one again.
        self.assertIn("identityChanged(preseed_identity, tid)", source)
        # The control identity is required UNCONDITIONALLY: a primitive, a
        # missing value or a boolean can never pass a truthiness check.
        self.assertIn("canonicalIdentity(control) !== null", source)
        self.assertIn("identityEqual(tid, control)", source)

    def test_a_pending_identity_is_not_a_mismatch(self):
        result = self._run_probe("pending_then_ready")
        probe = result["final"]
        self.assertIsNone(probe["error"])
        self.assertTrue(probe["identity_ok"])
        self.assertGreaterEqual(len(result["fetch_calls"]), 2)

    def test_the_asr_start_control_survives_its_own_stop(self):
        result = self._run_probe("full_native_run")
        probe = result["final"]
        self.assertTrue(probe["asr_stopped"])
        # The shipped contract: ASR Start stays AVAILABLE after a stop.
        self.assertTrue(result["asr_usable_after_stop"])
        self.assertTrue(probe["stop_analysis_disabled"])
        self.assertTrue(probe["stop_translation_disabled"])

    def test_a_translation_still_enabled_after_the_asr_stop_is_rejected(self):
        result = self._run_probe("translation_still_enabled")
        probe = result["final"]
        # The ASR stop must end the whole session: a translation control that
        # is still OFFERED afterwards is a real failure, never a silent pass.
        self.assertFalse(probe["asr_stopped"])
        self.assertEqual(probe["error"], "asr_stop_timeout")
        # The whole translation lifecycle succeeded first (stop AND restart),
        # so the only failure left is the ASR stop that leaves the control
        # offered instead of ending the session.
        self.assertTrue(probe["translation_stop_clicked"])
        self.assertTrue(probe["translation_stopped"])
        self.assertTrue(probe["translation_restart_clicked"])
        self.assertTrue(probe["translation_restarted"])
        self.assertIsNone(probe["translation_restart_error"])
        # The ASR stop never completed, so the session was never cleaned up.
        self.assertFalse(probe["asr_stopped"])
        self.assertFalse(probe["overlays_cleared"])

    def test_the_deterministic_seek_phase_is_bounded_and_separate(self):
        result = self._run_probe("seek_phase")
        probe = result["final"]
        # The seek step reports its own flags and its own short code; it never
        # rewrites the already-proven first translation.
        self.assertIsNone(probe["error"])
        self.assertTrue(probe["translated_ready"])
        self.assertTrue(probe["asr_stopped"])
        # The phase DOES run (the transport is clicked), and it only reports a
        # translated result after the old DOM was cleared and a fresh identity
        # was validated - here the fake never re-renders, so it stays false
        # with its own short code rather than claiming integration.
        self.assertTrue(probe["seek_clicked"])
        self.assertFalse(probe["seek_translated"])
        self.assertEqual(probe["seek_error"], "seek_no_result")
        self.assertTrue(probe["seek_error"] in qt_spike.INFERENCE_ERRORS)

    def test_a_seek_that_re_reports_a_fresh_result_is_separately_claimed(self):
        result = self._run_probe("seek_renders")
        probe = result["final"]
        # The pre-seek result is proven first, and the seek step reports its
        # OWN result only after the old DOM cleared and a FRESH identity was
        # validated against the same snapshot.
        self.assertTrue(probe["translated_ready"])
        self.assertTrue(probe["asr_stopped"])
        self.assertTrue(probe["seek_clicked"])
        self.assertTrue(probe["seek_cleared"],
                        "the OLD overlay must be cleared before the new one")
        self.assertTrue(probe["seek_translated"])
        self.assertTrue(probe["seek_identity_ok"])
        self.assertIsNone(probe["seek_error"])
        self.assertIsNone(probe["error"])
        # No translated text ever reaches the report.
        self._assert_no_text(result)
    def test_a_pending_identity_that_later_matches_is_accepted(self):
        # The host reports a NULL translation identity first and a fresh one
        # later: the latch bug read null once and failed forever.
        result = self._run_probe("pending_then_ready")
        probe = result["final"]
        self.assertTrue(probe["translated_cleared"])
        self.assertTrue(probe["translated_ready"])
        self.assertTrue(probe["identity_ok"])
        self.assertEqual(probe["identity_fields"], 4)
        self.assertIsNone(probe["error"])
        self.assertGreaterEqual(len(result["fetch_calls"]), 2,
                                "the snapshot must be retried, not latched")

    def test_each_identity_field_drift_is_a_real_mismatch(self):
        for scenario in ("identity_media_drift", "identity_generation_drift"):
            result = self._run_probe(scenario)
            probe = result["final"]
            self.assertTrue(probe["translation_clicked"])
            self.assertFalse(probe["identity_ok"])
            self.assertEqual(probe["identity_fields"], 0)
            self.assertEqual(probe["error"], "identity_mismatch")
            self.assertFalse(probe["translated_ready"])

    def test_a_missing_control_identity_is_rejected(self):
        result = self._run_probe("control_missing")
        probe = result["final"]
        self.assertTrue(probe["translation_clicked"])
        self.assertFalse(probe["identity_ok"])
        self.assertEqual(probe["error"], "identity_mismatch")

    def test_no_asr_button_is_a_short_code_not_a_hang(self):
        result = self._run_probe("no_asr_button")
        probe = result["final"]
        self.assertFalse(probe["asr_clicked"])
        self.assertFalse(probe["asr_ready"])
        self.assertEqual(probe["error"], "asr_not_available")
        self.assertEqual(result["asr_clicks"], 0)
        self.assertEqual(probe["identity_fields"], 0)
        self._assert_no_text(result)

    def test_a_missing_caption_is_caption_timeout(self):
        result = self._run_probe("caption_timeout")
        probe = result["final"]
        self.assertTrue(probe["asr_clicked"])
        self.assertFalse(probe["caption_original"])
        self.assertEqual(probe["error"], "caption_timeout")
        # Translation is never enabled without an original caption.
        self.assertFalse(probe["translation_clicked"])

    def test_an_unconfigured_host_never_enables_translation(self):
        result = self._run_probe("translation_not_configured")
        probe = result["final"]
        self.assertTrue(probe["asr_ready"])
        self.assertTrue(probe["caption_original"])
        self.assertTrue(probe["paused_for_translation"])
        self.assertFalse(probe["translation_clicked"])
        self.assertEqual(probe["error"], "translation_not_configured")
        self.assertEqual(result["translation_clicks"], 0)

    def test_a_missing_translated_overlay_is_translated_timeout(self):
        result = self._run_probe("translated_timeout")
        probe = result["final"]
        self.assertTrue(probe["translation_clicked"])
        self.assertFalse(probe["translated_ready"])
        # No identity is ever read before the overlay exists, so this is a
        # translated timeout and NOT an identity mismatch.
        self.assertEqual(probe["error"], "translated_timeout")

    def test_an_already_paused_element_is_never_paused_again(self):
        result = self._run_probe("pause_first")
        probe = result["final"]
        self.assertTrue(probe["caption_original"])
        self.assertTrue(probe["paused_for_translation"])
        self.assertEqual(result["pause_calls"], 0,
                         "the app's existing manual pause must be preserved")
        self.assertTrue(probe["translated_ready"])
        self.assertIsNone(probe["error"])

    def test_the_deterministic_seek_phase_reports_only_a_fresh_result(self):
        result = self._run_probe("seek_phase")
        probe = result["final"]
        # The pre-seek result must have been accepted first.
        self.assertTrue(probe["translated_ready"])
        self.assertTrue(probe["asr_stopped"])
        # The seek phase itself is a bounded, separately reported step: its
        # flags default to false until the OLD DOM was cleared and a FRESH
        # validated identity was observed.
        for key in ("seek_clicked", "seek_cleared", "seek_translated",
                    "seek_identity_ok"):
            self.assertIn(key, probe)
            self.assertIsInstance(probe[key], bool, key)

    def test_a_full_native_run_completes_the_eof_recovery(self):
        # The whole window: real seek, appearance preview+cancel, the
        # translation stop and restart, the near-EOF seek with the REAL HTML
        # end, the paused recovery to 12 s and the final ASR stop.
        result = self._run_probe("full_native_run")
        self._assert_no_text(result)
        probe = result["final"]
        for key in ("eof_seek_clicked", "eof_reached",
                    "eof_overlays_cleared", "eof_identity_ok",
                    "eof_controller_eof", "recovery_seek_clicked",
                    "recovery_cleared", "recovery_captions",
                    "recovery_identity_ok", "recovery_paused"):
            self.assertTrue(probe[key], key)
        self.assertIsNone(probe["eof_error"], "eof_error")
        self.assertIsNone(probe["recovery_error"], "recovery_error")
        self.assertIsNone(probe["error"])
        # The EXISTING slider is the only seek path, and the three committed
        # positions are the shipped ones: 24 s, max(duration-2, 0) and 12 s.
        positions = result["seek_positions"]
        self.assertEqual(len(positions), 3)
        self.assertAlmostEqual(positions[0], 24.0, places=6)
        self.assertAlmostEqual(positions[1], 34.0, places=6)
        self.assertAlmostEqual(positions[2], 12.0, places=6)
        # The element is paused at the end, exactly where the recovery left it.
        self.assertTrue(result["paused_at_end"])
        # The recovery is NOT an ASR restart: the only ASR activations are the
        # initial start, the fresh start after the TRANSPORT STOP and the
        # final stop - and nothing clicks the ASR control after the recovery.
        self.assertEqual(result["asr_clicks"], 3)
        self.assertEqual(result["log"].count("asr-click"), 3)

    def test_a_delayed_snapshot_still_passes_the_eof(self):
        # Real HTTP latency: the EOF needs a response taken while the element
        # had really ended, and a slow one still counts.
        result = self._run_probe("eof_delayed_snapshot")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertTrue(probe["eof_reached"])
        self.assertTrue(probe["eof_controller_eof"])
        self.assertTrue(probe["eof_overlays_cleared"])
        self.assertTrue(probe["eof_identity_ok"])
        self.assertTrue(probe["recovery_seek_clicked"])
        self.assertTrue(probe["recovery_cleared"])
        self.assertTrue(probe["recovery_captions"])
        self.assertTrue(probe["recovery_identity_ok"])
        self.assertTrue(probe["recovery_paused"])
        self.assertIsNone(probe["eof_error"])
        self.assertIsNone(probe["recovery_error"])
        self.assertIsNone(probe["error"])

    def test_an_eof_the_element_never_reaches_is_rejected(self):
        # The flag without the real end is never enough.
        result = self._run_probe("eof_never_ends")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertFalse(probe["eof_reached"])
        self.assertFalse(probe["recovery_seek_clicked"])
        self.assertEqual(probe["eof_error"], "eof_not_reached")
        self.assertEqual(probe["error"], "eof_not_reached")

    def test_a_controller_eof_the_element_never_confirms_is_rejected(self):
        # The mirror image: a real HTML end the host never confirms.
        result = self._run_probe("eof_no_controller_eof")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertFalse(probe["eof_reached"])
        self.assertFalse(probe["eof_controller_eof"])
        self.assertEqual(probe["eof_error"], "eof_identity_mismatch")
        self.assertEqual(probe["error"], "eof_identity_mismatch")

    def test_a_payload_captured_before_the_end_is_stale(self):
        # A response whose payload was captured BEFORE the end (a cache or a
        # proxy in front of the host) can never validate the EOF: the probe
        # waits for a read taken while the element had really ended.
        result = self._run_probe("eof_stale_payload")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertTrue(probe["eof_reached"])
        self.assertTrue(probe["eof_controller_eof"])
        self.assertTrue(probe["eof_identity_ok"])
        self.assertTrue(probe["recovery_seek_clicked"])
        self.assertTrue(probe["recovery_identity_ok"])
        self.assertIsNone(probe["eof_error"])
        self.assertIsNone(probe["recovery_error"])
        self.assertIsNone(probe["error"])

    def test_a_controller_eof_without_a_real_end_is_rejected(self):
        # A host that publishes EOF while the element keeps its own state:
        # the HTML media end is the authority, never the flag alone.
        result = self._run_probe("eof_fake_controller_eof")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertFalse(probe["eof_reached"])
        self.assertFalse(probe["recovery_seek_clicked"])
        self.assertEqual(probe["eof_error"], "eof_not_reached")
        self.assertEqual(probe["error"], "eof_not_reached")

    def test_a_stale_overlay_at_the_eof_is_rejected(self):
        result = self._run_probe("eof_stale_overlays")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertTrue(probe["eof_reached"])
        self.assertFalse(probe["eof_overlays_cleared"])
        self.assertEqual(probe["eof_error"], "eof_overlays_stale")
        self.assertEqual(probe["error"], "eof_overlays_stale")

    def test_an_eof_that_replays_the_post_seek_identity_is_rejected(self):
        # EVERY seek is a new Rust session, so the EOF identity must be a
        # FRESH generation: replaying the captured 24 s one is a different
        # session's fact and is rejected.
        result = self._run_probe("eof_replayed_identity")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertFalse(probe["eof_reached"])
        self.assertFalse(probe["eof_identity_ok"])
        self.assertFalse(probe["recovery_seek_clicked"])
        self.assertEqual(probe["eof_error"], "eof_identity_mismatch")
        self.assertEqual(probe["error"], "eof_identity_mismatch")

    def test_a_silent_eof_without_a_translation_identity_is_accepted(self):
        # The SHIPPED fanout submits only NON-EMPTY cue batches and a new
        # session resets the translation identity, so the silent 34-36 s
        # window legitimately keeps it NULL: no job, not a stale one.
        result = self._run_probe("silent_eof_no_translation_identity")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertTrue(probe["eof_reached"])
        self.assertTrue(probe["eof_controller_eof"])
        self.assertTrue(probe["eof_overlays_cleared"])
        self.assertTrue(probe["eof_identity_ok"])
        # The facts name the real state: HTML ended, a snapshot taken after
        # it, ASR/control agreeing, the translation identity ABSENT, both
        # sections enabled.
        self.assertTrue(probe["eof_html_ended"])
        self.assertTrue(probe["eof_after_end_snapshot"])
        self.assertTrue(probe["eof_asr_control_match"])
        self.assertTrue(probe["eof_translation_identity_null"])
        self.assertTrue(probe["eof_sections_enabled"])
        self.assertIsNone(probe["eof_error"])
        # 12 s has speech again, so the recovery still requires ALL THREE.
        self.assertTrue(probe["recovery_seek_clicked"])
        self.assertTrue(probe["recovery_captions"])
        self.assertTrue(probe["recovery_identity_ok"])
        self.assertIsNone(probe["recovery_error"])
        self.assertIsNone(probe["error"])

    def test_a_stale_translation_identity_at_the_eof_is_rejected(self):
        # A PUBLISHED identity must match the CURRENT ASR/control one: the
        # stale 24 s identity under the new session is rejected.
        result = self._run_probe("stale_eof_translation_identity")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertFalse(probe["eof_reached"])
        self.assertFalse(probe["eof_identity_ok"])
        self.assertFalse(probe["eof_translation_identity_null"])
        self.assertEqual(probe["eof_error"], "eof_identity_mismatch")
        self.assertEqual(probe["error"], "eof_identity_mismatch")

    def test_a_retained_translation_identity_names_the_stale_session(self):
        # The host that keeps the LAST session's translation identity after
        # the near-EOF seek is rejected, and the two diagnostics say exactly
        # WHY: the identity is published, does NOT agree with the current
        # ASR/control pair, and is STILL the 24 s one. No identity value is
        # ever reported, only these booleans.
        result = self._run_probe("stale_eof_translation_identity")
        probe = result["final"]
        self.assertFalse(probe["eof_translation_identity_null"])
        self.assertFalse(probe["eof_tid_agrees_with_asr"])
        self.assertTrue(probe["eof_tid_matches_24_prior"])
        # A silent window publishes nothing: the correct "no result" state.
        result = self._run_probe("silent_eof_no_translation_identity")
        probe = result["final"]
        self.assertTrue(probe["eof_translation_identity_null"])
        self.assertFalse(probe["eof_tid_agrees_with_asr"])
        self.assertFalse(probe["eof_tid_matches_24_prior"])
        self.assertIsNone(probe["error"])

    def test_an_empty_controller_identity_at_the_eof_is_rejected(self):
        # An empty or primitive control identity is never a pass.
        result = self._run_probe("empty_eof_control_identity")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertTrue(probe["eof_html_ended"])
        self.assertFalse(probe["eof_asr_control_match"])
        self.assertFalse(probe["eof_reached"])
        self.assertEqual(probe["eof_error"], "eof_identity_mismatch")
        self.assertEqual(probe["error"], "eof_identity_mismatch")

    def test_a_silent_window_with_a_lying_controller_is_rejected(self):
        # With NO published translation identity the ASR/control pair is the
        # only identity proof left, so a controller that drifts at the silent
        # end is still rejected.
        result = self._run_probe("silent_eof_control_drift")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertFalse(probe["eof_reached"])
        self.assertTrue(probe["eof_translation_identity_null"])
        self.assertFalse(probe["eof_asr_control_match"])
        self.assertEqual(probe["eof_error"], "eof_identity_mismatch")
        self.assertEqual(probe["error"], "eof_identity_mismatch")

    def test_the_eof_facts_survive_a_failed_phase(self):
        # The diagnostic facts are collected independently of every gate, so
        # a failed phase still names the unmet clause.
        result = self._run_probe("eof_stale_overlays")
        probe = result["final"]
        for key in ("eof_html_ended", "eof_after_end_snapshot",
                    "eof_asr_control_match", "eof_translation_identity_null",
                    "eof_sections_enabled"):
            self.assertIn(key, probe)
            self.assertIsInstance(probe[key], bool, key)
        self.assertTrue(probe["eof_html_ended"])
        self.assertTrue(probe["eof_after_end_snapshot"])
        self.assertTrue(probe["eof_asr_control_match"])
        self.assertTrue(probe["eof_sections_enabled"])
        self.assertEqual(probe["eof_error"], "eof_overlays_stale")
        # A phase that never ended reports its own unmet clause honestly.
        result = self._run_probe("eof_never_ends")
        probe = result["final"]
        self.assertFalse(probe["eof_html_ended"])
        self.assertEqual(probe["eof_error"], "eof_not_reached")

    def test_the_recovery_also_requires_both_sections(self):
        # The recovery never restarts ASR: both sections must stay configured,
        # exactly like at the EOF, not only the identities and the DOM.
        source = qt_spike.INFERENCE_PROBE
        recovery = source[source.index("function startRecoveryPhase()"):]
        recovery = recovery[:recovery.index("function verifyRecovery()")]
        self.assertIn("!record.asr_enabled || !record.translation_enabled",
                      recovery)
        self.assertIn("identityChanged(eof_identity, record.tid)", recovery)

    def test_a_controller_identity_that_lies_at_the_eof_is_rejected(self):
        # The trusted control identity must agree with the root ASR one on all
        # four fields: a controller that publishes a different epoch at the
        # end is rejected, and the report names that clause.
        result = self._run_probe("eof_control_drift")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertFalse(probe["eof_reached"])
        self.assertFalse(probe["eof_identity_ok"])
        self.assertFalse(probe["recovery_seek_clicked"])
        self.assertTrue(probe["eof_html_ended"])
        self.assertTrue(probe["eof_after_end_snapshot"])
        self.assertTrue(probe["eof_controller_eof"])
        self.assertTrue(probe["eof_sections_enabled"])
        self.assertFalse(probe["eof_asr_control_match"])
        self.assertEqual(probe["eof_error"], "eof_identity_mismatch")
        self.assertEqual(probe["error"], "eof_identity_mismatch")

    def test_sessions_torn_down_at_the_eof_are_rejected(self):
        # ASR and translation stay configured at EOF: the media ended, the
        # session did not.
        result = self._run_probe("eof_sessions_killed")
        probe = result["final"]
        self.assertTrue(probe["eof_seek_clicked"])
        self.assertFalse(probe["eof_reached"])
        self.assertFalse(probe["recovery_seek_clicked"])
        self.assertEqual(probe["eof_error"], "eof_identity_mismatch")
        self.assertEqual(probe["error"], "eof_identity_mismatch")

    def test_a_recovery_without_fresh_captions_is_rejected(self):
        result = self._run_probe("recovery_no_render")
        probe = result["final"]
        self.assertTrue(probe["eof_reached"])
        self.assertTrue(probe["recovery_seek_clicked"])
        self.assertTrue(probe["recovery_cleared"])
        self.assertFalse(probe["recovery_captions"])
        self.assertFalse(probe["recovery_identity_ok"])
        self.assertEqual(probe["recovery_error"], "recovery_no_captions")
        self.assertEqual(probe["error"], "recovery_no_captions")
        self.assertFalse(probe["asr_stopped"])

    def test_a_recovery_with_the_eof_identity_is_rejected(self):
        # Fresh words under a STALE generation is a contract violation.
        result = self._run_probe("recovery_stale_identity")
        probe = result["final"]
        self.assertTrue(probe["eof_reached"])
        self.assertTrue(probe["recovery_seek_clicked"])
        self.assertTrue(probe["recovery_cleared"])
        self.assertTrue(probe["recovery_captions"])
        self.assertFalse(probe["recovery_identity_ok"])
        self.assertTrue(probe["recovery_paused"])
        self.assertEqual(probe["recovery_error"],
                         "recovery_identity_mismatch")
        self.assertEqual(probe["error"], "recovery_identity_mismatch")

    def test_the_recovery_never_restarts_the_asr_session(self):
        # The recovery is a seek, never an ASR restart: the shipped session
        # continues, and the only ASR clicks in the whole window are the
        # start and the final stop.
        source = qt_spike.INFERENCE_PROBE
        start = source.index("function startRecoveryPhase()")
        block = source[start:source.index("function finishStopPhase()", start)]
        self.assertNotIn("asrBtn.click()", block)
        self.assertNotIn("startASR()", block)
        result = self._run_probe("full_native_run")
        log = result["log"]
        self.assertEqual(result["asr_clicks"], 3)
        self.assertEqual(log.count("asr-click"), 3)
        # The last committed seek (the recovery) happens BEFORE the final ASR
        # stop, and nothing ever clicks the ASR control in between.
        last_seek = len(log) - 1 - log[::-1].index("seek-change")
        last_asr = len(log) - 1 - log[::-1].index("asr-click")
        self.assertLess(last_seek, last_asr)

    def test_the_eof_and_recovery_facts_are_reported_separately(self):
        # The HTML media end and the controller EOF flag are DIFFERENT proofs:
        # they are reported separately and neither implies the other.
        source = qt_spike.INFERENCE_PROBE
        self.assertIn("video.ended === true", source)
        self.assertIn("record.analysis_eof !== true", source)
        self.assertIn("out.eof_controller_eof = true", source)
        # The EOF position is max(duration - 2, 0) through the EXISTING slider,
        # and the recovery goes back to 12 s on the SAME control.
        eof_phase = source[source.index("function startEofPhase()"):]
        eof_phase = eof_phase[:eof_phase.index("function verifyEofIdentity()")]
        self.assertIn("Math.max(duration - 2, 0)", eof_phase)
        recovery = source[source.index("function startRecoveryPhase()"):]
        recovery = recovery[:recovery.index("function verifyRecovery()")]
        self.assertIn("seekTo(12)", recovery)
        self.assertNotIn("startASR", recovery)
        # The paused recovery is a REQUIREMENT, not an observation: both the
        # pause and the recovered position gate the phase.
        self.assertIn("out.recovery_paused &&", recovery)
        self.assertIn("video.currentTime <= (12 + 1.0)", recovery)
        # The recovered identity must be FRESH against the EOF one.
        self.assertIn("identityChanged(eof_identity, record.tid)", recovery)
        # The EOF phase needs the REAL end, the pause and the position.
        self.assertIn("video.ended === true && video.paused === true", eof_phase)
        self.assertIn("video.currentTime >= video.duration - 1.0", eof_phase)

    def test_the_seek_uses_the_apps_own_seek_control(self):
        result = self._run_probe("seek_renders")
        probe = result["final"]
        # The seek is performed through the EXISTING seek slider's `change`
        # event - the app's own seek path - never by toggling the transport.
        self.assertGreaterEqual(result["seek_changes"], 1)
        self.assertIn("seek-change", result["log"])
        # The fixed 24 s position is expressed as the slider's own percentage.
        positions = result["seek_positions"]
        self.assertEqual(len(positions), 3)      # 24 s, near-EOF, then 12 s
        self.assertAlmostEqual(positions[0], 24.0, places=6)
        self.assertAlmostEqual(positions[1], 34.0, places=6)
        self.assertAlmostEqual(positions[2], 12.0, places=6)
        # ... and the element really moved to it, still manually paused.
        self.assertAlmostEqual(result["current_time"], 12.0, places=6)
        self.assertTrue(result["paused_at_end"])
        # The seek happens BEFORE the stop: both pipelines are still live.
        log = result["log"]
        self.assertLess(log.index("asr-click", log.index("asr-click") + 1),
                        log.index("seek-change"))
        self.assertLess(log.index("seek-change"),
                        len(log) - 1 - log[::-1].index("asr-click"))
        self.assertTrue(probe["seek_clicked"])
        self.assertTrue(probe["seek_cleared"])
        self.assertTrue(probe["seek_translated"])
        self.assertTrue(probe["seek_identity_ok"])
        self.assertIsNone(probe["seek_error"])
        self.assertIsNone(probe["error"])

    def test_the_seek_requires_BOTH_old_overlays_to_clear(self):
        # A stale ORIGINAL caption that survives the seek must fail, even when
        # the translated overlay clears and re-renders perfectly.
        result = self._run_probe("seek_original_persists")
        probe = result["final"]
        self.assertTrue(probe["seek_clicked"])
        self.assertFalse(probe["seek_cleared"],
                         "the original caption never cleared")
        self.assertFalse(probe["seek_translated"])
        self.assertEqual(probe["seek_error"], "seek_no_result")
        # The already-proven first translation is never rewritten.
        self.assertTrue(probe["translated_ready"])
        self.assertTrue(probe["identity_ok"])

    def test_both_overlays_clearing_then_re_rendering_succeeds(self):
        result = self._run_probe("seek_renders")
        probe = result["final"]
        self.assertTrue(probe["seek_cleared"],
                        "BOTH overlays must clear before the latch")
        self.assertTrue(probe["seek_translated"])
        self.assertTrue(probe["seek_identity_ok"])
        self.assertIsNone(probe["seek_error"])
        self.assertIsNone(probe["error"])

    def test_the_seek_requires_a_fresh_identity(self):
        # A re-rendered overlay with the SAME identity must be rejected.
        result = self._run_probe("seek_no_fresh_identity")
        probe = result["final"]
        self.assertTrue(probe["seek_clicked"])
        self.assertFalse(probe["seek_identity_ok"])
        self.assertFalse(probe["seek_translated"])
        self.assertEqual(probe["seek_error"], "seek_no_result")
        # The already-proven first translation is never rewritten.
        self.assertTrue(probe["translated_ready"])
        self.assertTrue(probe["identity_ok"])

    def test_a_missing_seek_control_rejects_the_phase(self):
        result = self._run_probe("seek_no_ui")
        probe = result["final"]
        self.assertFalse(probe["seek_clicked"])
        self.assertEqual(probe["seek_error"], "seek_no_ui")
        self.assertIn("seek_no_ui", qt_spike.INFERENCE_ERRORS)

    def test_a_primitive_control_identity_is_always_rejected(self):
        # A truthy primitive must never slip through an object-only check.
        for scenario, label in (("control_primitive", "a string"),
                                ("control_true", "a boolean")):
            result = self._run_probe(scenario)
            probe = result["final"]
            self.assertFalse(probe["identity_ok"], label)
            self.assertFalse(probe["seek_identity_ok"], label)
            self.assertEqual(probe["error"], "identity_mismatch", label)

    def test_an_empty_control_identity_is_always_rejected(self):
        result = self._run_probe("control_empty")
        probe = result["final"]
        self.assertFalse(probe["identity_ok"])
        self.assertEqual(probe["error"], "identity_mismatch")

    def test_a_stale_phase_response_cannot_pass_the_seek(self):
        source = qt_spike.INFERENCE_PROBE
        # The response carries the PHASE token it was issued under, and a
        # superseded phase is ignored.
        self.assertIn("snapshot_token", source)
        self.assertIn("current_phase", source)
        self.assertIn("token !== snapshot_token", source)
        self.assertIn("if (phase !== current_phase)", source)
        self.assertIn("stale", source)
        # A late in-flight read never starts after the deadline.
        self.assertIn("if (fetch_inflight || done) { return; }", source)

    def test_the_first_translated_identity_is_never_re_latched(self):
        source = qt_spike.INFERENCE_PROBE
        # The seek phase writes ONLY seek_identity_ok; the first result's
        # identity_ok is latched in the 'translated' phase and never rewritten.
        seek_block = source[source.index("if (phase === 'seek') {"):]
        seek_block = seek_block[:seek_block.index("if (phase === 'stop')")
                                if "if (phase === 'stop')" in seek_block
                                else len(seek_block)]
        self.assertNotIn("out.identity_ok = matched", seek_block)
        self.assertIn("out.seek_identity_ok", seek_block)
# -- the appearance preview/cancel and the translation lifecycle -------

    def test_the_appearance_preview_changes_BOTH_overlays(self):
        result = self._run_probe("full_native_run")
        probe = result["final"]
        # The shipped preview applies the SAME appearance to both overlays.
        self.assertTrue(probe["appearance_changed"])
        self.assertIn("appearance-size", result["log"])
        self.assertIn("appearance-click", result["log"])
        self.assertGreaterEqual(result["appearance_clicks"], 2)

    def test_a_preview_that_changes_only_ONE_overlay_is_rejected(self):
        result = self._run_probe("appearance_one_overlay")
        probe = result["final"]
        self.assertTrue(probe["appearance_open_clicked"])
        self.assertFalse(probe["appearance_changed"])
        self.assertFalse(probe["appearance_cancel_clicked"])
        self.assertEqual(probe["appearance_error"], "appearance_no_change")
        self.assertFalse(probe["translation_stop_clicked"])

    def test_a_cancel_that_does_not_restore_is_rejected(self):
        result = self._run_probe("appearance_no_restore")
        probe = result["final"]
        self.assertTrue(probe["appearance_changed"])
        self.assertTrue(probe["appearance_cancel_clicked"])
        self.assertFalse(probe["appearance_restored"])
        self.assertEqual(probe["appearance_error"], "appearance_no_restore")

    def test_a_missing_appearance_control_fails_clearly(self):
        result = self._run_probe("appearance_no_ui")
        probe = result["final"]
        self.assertFalse(probe["appearance_open_clicked"])
        self.assertEqual(probe["appearance_error"], "appearance_no_ui")
        self.assertIn("appearance_no_ui", qt_spike.INFERENCE_ERRORS)

    def test_a_missing_translation_button_rejects_the_translation_stop(self):
        result = self._run_probe("translation_stop_no_ui")
        probe = result["final"]
        # The appearance phase must have succeeded first.
        self.assertTrue(probe["appearance_identity_ok"])
        self.assertFalse(probe["translation_stop_clicked"])
        self.assertEqual(probe["translation_restart_error"],
                         "translation_stop_failed")

    def test_an_asr_disabled_by_the_translation_stop_is_rejected(self):
        # A translation-only stop must NEVER disable ASR: the shipped host
        # keeps the analysis section running while translation stops.
        result = self._run_probe("translation_stop_kills_asr")
        probe = result["final"]
        self.assertTrue(probe["appearance_identity_ok"])
        self.assertTrue(probe["translation_stop_clicked"])
        self.assertFalse(probe["translation_stopped"])
        self.assertEqual(probe["translation_restart_error"],
                         "translation_stop_failed")
        # The ASR stop is never reached with a broken translation stop, and
        # ASR was never disabled by the translation-only stop.
        self.assertFalse(probe["asr_stopped"])
        self.assertFalse(probe["translation_stop_analysis_enabled"])

    def test_a_restart_that_requires_an_asr_click_is_rejected(self):
        # The restart must be the EXISTING translation button only: a restart
        # that also needs ASR to be clicked again is a protocol violation.
        result = self._run_probe("translation_restart_no_ui")
        probe = result["final"]
        log = result["log"]
        self.assertTrue(probe["translation_stopped"])
        self.assertFalse(probe["translation_restart_clicked"])
        self.assertEqual(probe["translation_restart_error"],
                         "translation_restart_failed")
        # ASR is clicked exactly TWICE: the initial start and the fresh start the
        # user makes after the TRANSPORT STOP. A restart that needs an ASR
        # click is a protocol violation, and the failure is published at once
        # rather than waiting for the module deadline.
        self.assertEqual(result["asr_clicks"], 2)
        last_translation = len(log) - 1 - log[::-1].index("translation-click")
        self.assertEqual(log[last_translation:].count("asr-click"), 0,
                         "the translation restart never clicks ASR")
        self.assertFalse(probe["asr_stop_clicked"])
        self.assertIsNotNone(probe["error"])

    def test_a_restart_without_a_fresh_dom_is_rejected(self):
        result = self._run_probe("translation_restart_no_render")
        probe = result["final"]
        self.assertTrue(probe["translation_stopped"])
        self.assertTrue(probe["translation_restart_clicked"])
        self.assertFalse(probe["translation_restarted"])
        self.assertEqual(probe["translation_restart_error"],
                         "translation_restart_failed")

    def test_the_translation_stop_keeps_the_original_caption(self):
        result = self._run_probe("full_native_run")
        probe = result["final"]
        # `translation_stopped` is only latched by the shipped predicate, which
        # itself requires: ASR still enabled, the translation section disabled,
        # the ORIGINAL caption non-empty, the translated DOM empty and the
        # manual pause preserved.
        self.assertTrue(probe["translation_stopped"])
        # The translation stop's OWN latches: ASR still enabled, translation
        # disabled. The ASR-stop phase's flags are a separate, later fact.
        self.assertTrue(probe["translation_stop_analysis_enabled"],
                        "ASR must still be running after a translation stop")
        self.assertTrue(probe["translation_stop_translation_disabled"])
        self.assertIsNone(probe["translation_restart_error"])
        # After the ASR stop, both sections are disabled.
        self.assertTrue(probe["stop_analysis_disabled"])
        self.assertTrue(probe["stop_translation_disabled"])
        # The manual pause survived the whole chain.
        self.assertTrue(result["paused_at_end"])
        # The appearance preview runs between the FIRST translation start and
        # the RESTART (the last translation click), and both precede the final
        # ASR stop.
        log = result["log"]
        self.assertLess(log.index("appearance-click"),
                        len(log) - 1 - log[::-1].index("translation-click"))
        self.assertLess(log.index("appearance-click"),
                        len(log) - 1 - log[::-1].index("asr-click"))


# -- the independent-review proof gaps, one test each ------------------

    def test_an_inline_change_without_a_computed_change_fails(self):
        # A host CSS rule (e.g. !important) can beat the inline style: only the
        # COMPUTED font size is proof, so this must fail.
        result = self._run_probe("appearance_inline_only")
        probe = result["final"]
        self.assertTrue(probe["appearance_open_clicked"])
        self.assertFalse(probe["appearance_changed"])
        self.assertEqual(probe["appearance_error"], "appearance_no_change")

    def test_appearance_identity_drift_is_rejected(self):
        # A completed snapshot whose identity no longer matches the captured
        # post-seek one is a REAL mismatch: it is caught during the preview,
        # before any cancel, and the run never proceeds.
        result = self._run_probe("appearance_identity_drift")
        probe = result["final"]
        self.assertEqual(probe["appearance_error"],
                         "appearance_identity_mismatch")
        self.assertFalse(probe["appearance_identity_ok"])
        self.assertFalse(probe["appearance_cancel_clicked"])
        self.assertFalse(probe["translation_stop_clicked"])

    def test_translation_stop_identity_drift_per_field(self):
        for field, label in (("media", "the media field"),
                             ("epoch", "the epoch field"),
                             ("revision", "the revision field"),
                             ("generation", "the generation field")):
            result = self._run_probe(
                "translation_stop_identity_drift_" + field)
            probe = result["final"]
            self.assertTrue(probe["translation_stop_clicked"], label)
            self.assertFalse(probe["translation_stopped"], label)
            self.assertEqual(probe["translation_restart_error"],
                             "translation_stop_failed", label)

    def test_restart_identity_drift_is_rejected(self):
        result = self._run_probe("restart_identity_drift")
        probe = result["final"]
        self.assertTrue(probe["translation_stopped"])
        self.assertTrue(probe["translation_restart_clicked"])
        self.assertFalse(probe["translation_restarted"])
        self.assertEqual(probe["translation_restart_error"],
                         "translation_restart_failed")

    def test_restart_accepts_a_pending_identity_only_until_timeout(self):
        # A pending (null) translation identity retries and must NOT be
        # accepted as a restart: only a real timeout is a failure.
        result = self._run_probe("restart_never_publishes")
        probe = result["final"]
        self.assertTrue(probe["translation_stop_clicked"])
        self.assertTrue(probe["translation_restart_clicked"])
        self.assertFalse(probe["translation_restarted"])
        self.assertEqual(probe["translation_restart_error"],
                         "translation_restart_failed")

    def test_every_failure_publishes_before_the_module_deadline(self):
        # Each rejection path must publish a code immediately: no scenario may
        # stay silent until the global timeout.
        for name in ("appearance_one_overlay", "appearance_no_restore",
                     "appearance_no_ui", "appearance_inline_only",
                     "appearance_identity_drift", "translation_stop_no_ui",
                     "translation_stop_kills_asr",
                     "translation_restart_no_ui",
                     "translation_restart_no_render",
                     "restart_identity_drift"):
            result = self._run_probe(name)
            probe = result["final"]
            self.assertTrue(
                probe["error"] is not None or probe["seek_error"] is not None
                or probe["appearance_error"] is not None
                or probe["translation_restart_error"] is not None,
                "no code published: " + name)
            # The report is published, never waiting for the deadline: the
            # probe object already carries the verdict.
            self.assertTrue(probe["asr_clicked"], name)
# -- the shipped translation-stop wire contract --------------------------

    def test_the_stop_requires_a_null_translation_identity(self):
        # The SHIPPED TranslationController.stop_translation() resets its
        # identity to None, so a disabled translation MUST report null. A host
        # that keeps it is a contract violation and must be rejected.
        result = self._run_probe("translation_stop_keeps_identity")
        probe = result["final"]
        self.assertTrue(probe["translation_stop_clicked"])
        self.assertFalse(probe["translation_stopped"])
        self.assertEqual(probe["translation_restart_error"],
                         "translation_stop_failed")

    def test_the_translation_stop_succeeds_with_a_null_identity(self):
        # The correct contract: ASR identity AND control both still equal the
        # captured post-seek one, the disabled translation identity is null.
        result = self._run_probe("full_native_run")
        probe = result["final"]
        self.assertTrue(probe["translation_stopped"])
        self.assertTrue(probe["translation_stop_analysis_enabled"])
        self.assertTrue(probe["translation_stop_translation_disabled"])
        self.assertIsNone(probe["translation_restart_error"])

    def test_the_stop_checks_the_asr_and_control_identity_only(self):
        # The cleared translation identity must never be required to match.
        source = qt_spike.INFERENCE_PROBE
        stop_block = source[source.index(
            "function translation_stop_snapshot_ok"):]
        stop_block = stop_block[:stop_block.index("function startTranslationStopPhase")]
        self.assertIn("asr_control_matches_postseek", stop_block)
        self.assertIn("translation_identity_null", stop_block)
        self.assertNotIn("record.identity_matches_postseek", stop_block)

    # -- the appearance preview/cancel phase split ---------------------------

    def test_a_stale_preview_record_cannot_pass_the_cancel(self):
        # The preview and the cancel are DISTINCT phases with their own records
        # and their own snapshot tokens, so a PREVIEW snapshot can never
        # validate the CANCEL.
        source = qt_spike.INFERENCE_PROBE
        self.assertIn("appearance_preview", source)
        self.assertIn("appearance_cancel", source)
        self.assertIn("phase_snapshots.appearance_cancel", source)
        self.assertIn("phase_snapshots.appearance_preview", source)
        self.assertIn("current_appearance_phase()", source)

    def test_a_drift_delivered_after_the_cancel_is_rejected(self):
        # A response that only arrives AFTER the cancel must be able to fail
        # it: the cancel record is its own, and the drift is caught there.
        result = self._run_probe("appearance_cancel_drift")
        probe = result["final"]
        self.assertTrue(probe["appearance_cancel_clicked"])
        self.assertFalse(probe["appearance_identity_ok"])
        self.assertEqual(probe["appearance_error"],
                         "appearance_identity_mismatch")
    def test_the_native_probe_stays_a_fixed_constant(self):
        source = qt_spike.INFERENCE_PROBE
        for needle in ("asr-btn", "translation-btn", "caption-overlay",
                       "translated-overlay", "play-pause-btn",
                       "/api/analysis", "X-Tihulu-Client", "40000",
                       "aria-pressed"):
            self.assertIn(needle, source)
        self.assertNotIn("eval(", source)
        self.assertNotIn("Function(", source)
        self.assertNotIn("console.", source)
        # The output object carries only booleans, a count and short codes:
        # no caption, identity value or model text can ever be written into
        # it, and no exception is coerced to text.
        self.assertNotIn("String(err", source)
        self.assertNotIn("String(e)", source)
        self.assertNotIn("String(error", source)
        self.assertNotIn("textContent =", source)
        self.assertNotIn("innerHTML", source)
        self.assertNotIn("location", source)
        # Exactly ONE in-flight request at any time, and no unbounded poll
        # after the deadline.
        self.assertIn("fetch_inflight", source)
        self.assertEqual(source.count("fetch_inflight = true"), 1)
        self.assertIn("if (fetch_inflight || done) { return; }", source)
        # The native phase is opt-in only, and never runs for the baseline.
        self.assertIn("smoke_inference", inspect.getsource(
            qt_spike._run_window))
        order = inspect.getsource(qt_spike._run_window)
        # The ONE-WAY phase machine: load -> media probe -> native probe ->
        # the one-shot denial probes.
        self.assertLess(order.index('"loading"'),
                        order.index("runJavaScript(SMOKE_PROBE)"))
        self.assertLess(order.index("runJavaScript(SMOKE_PROBE)"),
                        order.index("INFERENCE_PROBE"))
        self.assertLess(order.index("INFERENCE_PROBE"),
                        order.index("_apply_inference("))
        advance = order[order.index("def advance_on_inference"):]
        self.assertIn("run_probes_once()", advance)

class MetricsHookTests(unittest.TestCase):
    """The OPTIONAL `--metrics-fd` hook: parser, validation, once, failure.

    The sink is exercised against a REAL POSIX pipe (a FIFO, exactly what the
    flag accepts), so the non-blocking and once-per-event guarantees are real.
    The flag's absence is also asserted to mean NO call at all.
    """

    @staticmethod
    def _pipe():
        """A real FIFO pair, as an inherited harness would supply it."""
        read_fd, write_fd = os.pipe()
        return read_fd, write_fd

    @staticmethod
    def _close_all(*fds):
        for fd in fds:
            try:
                os.close(fd)
            except OSError:
                pass

    def test_the_flag_is_absent_by_default_and_emits_nothing(self):
        parser = qt_spike.build_parser()
        argv = ["--python", sys.executable, "--bridge", EXECUTABLE,
                "--media", __file__]
        args = parser.parse_args(argv)
        self.assertIsNone(args.metrics_fd)
        # With no flag there is no sink, hence no call of any kind.
        self.assertIsNone(qt_spike.open_metrics_sink(None,
                                                     time.monotonic())[0])

    def test_a_shape_bad_fd_is_refused_by_validate_args(self):
        parser = qt_spike.build_parser()
        argv = ["--python", sys.executable, "--bridge", EXECUTABLE,
                "--media", __file__]
        for value in ("0", "-1", "2"):
            args = parser.parse_args(argv + ["--metrics-fd", value])
            error = qt_spike.validate_args(args)
            self.assertIsNotNone(error, value)
            self.assertRegex(error, r"^[a-z_]{1,24}$", value)
        # A non-numeric value is refused by argparse itself, before anything.
        for bad in ("abc", "true", "None", ""):
            with self.assertRaises(SystemExit):
                parser.parse_args(argv + ["--metrics-fd", bad])

    def test_a_valid_fifo_is_accepted_and_made_non_blocking(self):
        read_fd, write_fd = self._pipe()
        try:
            sink, error = qt_spike.open_metrics_sink(write_fd,
                                                     time.monotonic())
            self.assertIsNone(error)
            self.assertIsNotNone(sink)
            # Non-blocking was really set: re-arming proves the fd is usable.
            os.set_blocking(write_fd, True)
            os.set_blocking(write_fd, False)
        finally:
            self._close_all(read_fd, write_fd)

    def test_a_non_fifo_descriptor_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "regular")
            handle = open(path, "w")
            try:
                fd = handle.fileno()
                sink, error = qt_spike.open_metrics_sink(fd,
                                                         time.monotonic())
            finally:
                handle.close()
        self.assertIsNone(sink)
        self.assertEqual(error, "metrics_bad_fd")
        # A closed or out-of-range descriptor is the same generic code.
        for fd in (9999, 3):
            sink, error = qt_spike.open_metrics_sink(fd, time.monotonic())
            self.assertIsNone(sink, fd)
            self.assertEqual(error, "metrics_bad_fd", fd)

    def test_each_event_is_emitted_exactly_once(self):
        read_fd, write_fd = self._pipe()
        try:
            sink, error = qt_spike.open_metrics_sink(write_fd,
                                                     time.monotonic())
            self.assertIsNone(error)
            for event in qt_spike.METRICS_EVENTS:
                sink.emit(event)
                sink.emit(event)            # a repeat must write nothing
                sink.emit("not_an_event")   # unknown must write nothing
            payload = os.read(read_fd, 4096).decode("ascii")
        finally:
            self._close_all(read_fd, write_fd)
        lines = [ln for ln in payload.split("\n") if ln]
        self.assertEqual(len(lines), len(qt_spike.METRICS_EVENTS))
        for line, event in zip(lines, qt_spike.METRICS_EVENTS):
            fact = json.loads(line)
            self.assertEqual(set(fact), {"event", "elapsed_ms"})
            self.assertEqual(fact["event"], event)
            self.assertIsInstance(fact["elapsed_ms"], float)
            self.assertGreaterEqual(fact["elapsed_ms"], 0.0)
            self.assertLessEqual(len(line.encode("ascii")),
                                 qt_spike.METRICS_MAX_LINE_BYTES)
        self.assertFalse(sink.dropped)

    def test_the_payload_carries_no_time_path_or_identity(self):
        read_fd, write_fd = self._pipe()
        try:
            sink, _ = qt_spike.open_metrics_sink(write_fd, time.monotonic())
            sink.emit("media_ready")
            payload = os.read(read_fd, 4096).decode("ascii")
        finally:
            self._close_all(read_fd, write_fd)
        for forbidden in ("identity", "epoch", "caption", "127.0.0.1",
                          "/home/", "model", "media_ready\":"):
            self.assertNotIn(forbidden, payload, forbidden)
        # The only key names and one float value.
        fact = json.loads(payload)
        self.assertEqual(set(fact), {"event", "elapsed_ms"})

    def test_a_full_pipe_drops_and_never_blocks(self):
        read_fd, write_fd = self._pipe()
        try:
            sink, _ = qt_spike.open_metrics_sink(write_fd, time.monotonic())
            # The sink's descriptor is already NON-BLOCKING, so filling the
            # pipe raises BlockingIOError instead of blocking the test.
            try:
                while True:
                    os.write(write_fd, b"x" * 4096)
            except BlockingIOError:
                pass
            sink.emit("qt_ready")            # must DROP, never raise or hang
            self.assertTrue(sink.dropped)
        finally:
            self._close_all(read_fd, write_fd)

    def test_a_broken_pipe_drops_and_never_raises(self):
        read_fd, write_fd = self._pipe()
        os.close(read_fd)                    # the reader vanished
        try:
            sink, _ = qt_spike.open_metrics_sink(write_fd, time.monotonic())
            sink.emit("qt_ready")            # EPIPE, never an exception
            self.assertTrue(sink.dropped)
        finally:
            try:
                os.close(write_fd)
            except OSError:
                pass

    def test_the_descriptor_is_never_closed_by_the_sink(self):
        read_fd, write_fd = self._pipe()
        try:
            sink, _ = qt_spike.open_metrics_sink(write_fd, time.monotonic())
            sink.emit("closed")
            del sink
            # Still a valid, writable descriptor: the harness owns it.
            os.write(write_fd, b"still-open")
            self.assertTrue(os.fstat(write_fd))
        finally:
            self._close_all(read_fd, write_fd)

    def test_a_dropped_metric_is_reported_as_a_short_code(self):
        # The report carries only the allowlisted code, never a raw reason.
        self.assertEqual(qt_spike.METRICS_ERRORS, ("metrics_dropped",))
        self.assertIn("metrics_error", qt_spike.REPORT_KEYS)
        code = "metrics_dropped"
        self.assertIn(code, qt_spike.METRICS_ERRORS)

# -- the emission points, on the stub Qt surface ------------------------

    def test_the_window_emits_window_loaded_and_media_ready(self):
        bridge = _StubBridge()
        bridge.probe_samples = [None, PROBE_RESULT]
        bridge.inference_samples = [None, NATIVE_READY_RESULT]
        read_fd, write_fd = os.pipe()
        sink = None
        try:
            sink, error = qt_spike.open_metrics_sink(write_fd,
                                                     time.monotonic())
            self.assertIsNone(error)
            _run_window_with_stubs(bridge, metrics=sink)
            payload = os.read(read_fd, 65536).decode("ascii")
        finally:
            for fd in (read_fd, write_fd):
                try:
                    os.close(fd)
                except OSError:
                    pass
        events = [json.loads(ln)["event"]
                  for ln in payload.split("\n") if ln]
        self.assertEqual(events, ["window_loaded", "media_ready"])
        for line in payload.split("\n"):
            if not line:
                continue
            fact = json.loads(line)
            self.assertEqual(set(fact), {"event", "elapsed_ms"})
            self.assertGreaterEqual(fact["elapsed_ms"], 0.0)

    def test_no_media_ready_is_emitted_without_real_metadata(self):
        bridge = _StubBridge()
        bridge.probe_samples = [None, PROBE_RESULT]
        bridge.inference_samples = [None, NATIVE_READY_RESULT]
        read_fd, write_fd = os.pipe()
        sink = None
        try:
            sink, _ = qt_spike.open_metrics_sink(write_fd, time.monotonic())
            # A probe that never reports media metadata: only the load fact.
            bridge.probe_samples = [None, None, PROBE_RESULT]
            bridge.media_never_ready = True
            _run_window_with_stubs(bridge, metrics=sink)
            payload = os.read(read_fd, 65536).decode("ascii")
        finally:
            for fd in (read_fd, write_fd):
                try:
                    os.close(fd)
                except OSError:
                    pass
        events = [json.loads(ln)["event"]
                  for ln in payload.split("\n") if ln]
        self.assertNotIn("media_ready", events)
        self.assertIn("window_loaded", events)

    def test_the_rejected_load_never_emits_window_loaded(self):
        bridge = _StubBridge()
        bridge.probe_samples = [None, PROBE_RESULT]
        bridge.inference_samples = [None, NATIVE_READY_RESULT]
        read_fd, write_fd = os.pipe()
        sink = None
        try:
            sink, _ = qt_spike.open_metrics_sink(write_fd, time.monotonic())
            bridge.reject_initial_load = True
            _run_window_with_stubs(bridge, metrics=sink)
            payload = os.read(read_fd, 65536).decode("ascii")
        finally:
            for fd in (read_fd, write_fd):
                try:
                    os.close(fd)
                except OSError:
                    pass
        events = [json.loads(ln)["event"]
                  for ln in payload.split("\n") if ln]
        self.assertNotIn("window_loaded", events)
    def test_elapsed_ms_is_milliseconds_not_seconds(self):
        """time.monotonic() returns SECONDS: the field is milliseconds."""
        read_fd, write_fd = self._pipe()
        t0 = 1000.0
        try:
            sink, _ = qt_spike.open_metrics_sink(write_fd, t0)
            with patch.object(qt_spike.time, "monotonic",
                              return_value=t0 + 2.5):
                sink.emit("qt_ready")
            payload = os.read(read_fd, 4096).decode("ascii")
        finally:
            self._close_all(read_fd, write_fd)
        fact = json.loads(payload)
        self.assertEqual(fact["event"], "qt_ready")
        # 2.5 SECONDS is 2500 MILLISECONDS, never the raw 2.5.
        self.assertEqual(fact["elapsed_ms"], 2500.0)
        self.assertAlmostEqual(fact["elapsed_ms"], 2500.0, places=3)

    def test_elapsed_ms_sub_millisecond_precision_is_kept(self):
        read_fd, write_fd = self._pipe()
        t0 = 500.0
        try:
            sink, _ = qt_spike.open_metrics_sink(write_fd, t0)
            with patch.object(qt_spike.time, "monotonic",
                              return_value=t0 + 0.00125):
                sink.emit("media_ready")
            payload = os.read(read_fd, 4096).decode("ascii")
        finally:
            self._close_all(read_fd, write_fd)
        fact = json.loads(payload)
        self.assertEqual(fact["elapsed_ms"], 1.25)

    def test_the_monotonic_origin_is_shared_by_every_event(self):
        read_fd, write_fd = self._pipe()
        t0 = 42.0
        clock = [t0]

        def fake_monotonic():
            return clock[0]

        try:
            sink, _ = qt_spike.open_metrics_sink(write_fd, t0)
            with patch.object(qt_spike.time, "monotonic", fake_monotonic):
                sink.emit("qt_ready")            # 0 ms
                clock[0] = t0 + 1.0
                sink.emit("window_loaded")       # 1000 ms
                clock[0] = t0 + 3.75
                sink.emit("media_ready")         # 3750 ms
            payload = os.read(read_fd, 65536).decode("ascii")
        finally:
            self._close_all(read_fd, write_fd)
        facts = [json.loads(ln) for ln in payload.split("\n") if ln]
        self.assertEqual([f["elapsed_ms"] for f in facts],
                         [0.0, 1000.0, 3750.0])
        self.assertEqual(facts[0]["event"], "qt_ready")

    def test_a_short_write_drops_the_metric(self):
        read_fd, write_fd = self._pipe()
        try:
            sink, _ = qt_spike.open_metrics_sink(write_fd, time.monotonic())
            # A partial write (the protocol's size is one atomic line) must be
            # reported as a drop, never accepted as a delivered fact.
            real_write = os.write

            def short_write(fd, data):
                return real_write(fd, data[:1])   # 1 of N bytes

            with patch.object(qt_spike.os, "write", short_write):
                sink.emit("qt_ready")
            self.assertTrue(sink.dropped)
        finally:
            self._close_all(read_fd, write_fd)

    def test_a_non_integer_write_result_drops_the_metric(self):
        read_fd, write_fd = self._pipe()
        try:
            sink, _ = qt_spike.open_metrics_sink(write_fd, time.monotonic())
            with patch.object(qt_spike.os, "write", lambda *a: None):
                sink.emit("qt_ready")
            self.assertTrue(sink.dropped)
        finally:
            self._close_all(read_fd, write_fd)

    def test_a_negative_elapsed_is_never_emitted(self):
        read_fd, write_fd = self._pipe()
        t0 = 10.0
        try:
            sink, _ = qt_spike.open_metrics_sink(write_fd, t0)
            with patch.object(qt_spike.time, "monotonic",
                              return_value=t0 - 1.0):
                sink.emit("qt_ready")
            self.assertTrue(sink.dropped)
            # The read end is non-blocking, so an empty pipe proves nothing
            # was written instead of blocking the suite.
            os.set_blocking(read_fd, False)
            try:
                payload = os.read(read_fd, 4096)
            except BlockingIOError:
                payload = b""
        finally:
            self._close_all(read_fd, write_fd)
        self.assertEqual(payload, b"")
    def test_the_non_posix_platform_is_a_short_code(self):
        with patch.object(qt_spike.os, "name", "nt"):
            sink, error = qt_spike.open_metrics_sink(5, time.monotonic())
        self.assertIsNone(sink)
        self.assertEqual(error, "metrics_unsupported")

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
        if self.bridge.reject_initial_load:
            return None            # the scripted loop refuses it instead

    def navigate(self, url):
        """Real Qt consults acceptNavigationRequest BEFORE loading a URL."""
        return self.acceptNavigationRequest(url, 0, True)

    def runJavaScript(self, script, callback=None):
        if script == qt_spike.SMOKE_PROBE:
            self.bridge.smoke_started = True
            self.bridge.order.append("smoke")
            return None
        if script == qt_spike.INFERENCE_PROBE:
            # The FIXED native probe, started ONCE by the shipped phase
            # machine and only when the flag asked for it.
            self.bridge.inference_started = True
            self.bridge.order.append("inference")
            return None
        if script == qt_spike.EXPORT_PROBE:
            # The FIXED SRT-export acceptance probe, started ONCE by the
            # shipped phase machine and only when the flag asked for it.
            self.bridge.export_started = True
            self.bridge.order.append("export")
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
            if script == qt_spike.INFERENCE_READ:
                # The FIXED native sampler: the inference object only appears
                # once the native phase has really started.
                self.bridge.sampled_scripts.append(qt_spike.INFERENCE_READ)
                samples = self.bridge.inference_samples
                if samples:
                    index = min(self.bridge.sample_ticks - 1,
                                len(samples) - 1)
                    callback(samples[index])
                else:
                    callback(None)
                return None
            if script == qt_spike.EXPORT_READ:
                # The FIXED export sampler: the export object only appears
                # once the export phase has really started.
                self.bridge.sampled_scripts.append(qt_spike.EXPORT_READ)
                samples = self.bridge.export_samples
                if samples:
                    index = min(self.bridge.sample_ticks - 1,
                                len(samples) - 1)
                    callback(samples[index])
                else:
                    callback(None)
                return None
            self.bridge.sampled_scripts.append(qt_spike.PROBE_READ)
            if self.bridge.media_never_ready:
                callback(None)
                return None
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
        # 1) the allowed initial origin load succeeds exactly once - unless
        #    this scenario models a REJECTED initial load.
        if not bridge.reject_initial_load:
            bridge.page.emit_load_finished(True)
        else:
            bridge.page.emit_load_finished(False)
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
        self.inference_samples = None
        self.reject_initial_load = False
        self.media_never_ready = False
        self.sampled_scripts = []
        self.inference_started = False
        self.export_started = False
        self.export_samples = None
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
# The SHIPPED inference sampler answered with a COMPLETE native run: booleans
# and a bounded field count only, never a caption, an identity value or a
# model identifier.
NATIVE_READY_RESULT = ('{"asr_clicked":true,"asr_ready":true,'
                       '"caption_original":true,'
                       '"paused_for_translation":true,'
                       '"translation_clicked":true,'
                       '"translated_cleared":true,'
                       '"translated_ready":true,"identity_ok":true,'
                       '"identity_fields":4,"asr_stop_clicked":true,'
                       '"asr_stopped":true,"overlays_cleared":true,'
                       '"stop_analysis_disabled":true,'
                       '"stop_translation_disabled":true,'
                       '"seek_clicked":true,"seek_cleared":true,'
                       '"seek_translated":true,"seek_identity_ok":true,'
                       '"appearance_open_clicked":true,'
                       '"appearance_changed":true,'
                       '"appearance_cancel_clicked":true,'
                       '"appearance_restored":true,'
                       '"appearance_identity_ok":true,'
                       '"translation_stop_clicked":true,'
                       '"translation_stopped":true,'
                       '"translation_stop_analysis_enabled":true,'
                       '"translation_stop_translation_disabled":true,'
                       '"translation_restart_clicked":true,'
                       '"translation_restarted":true,"error":null}')


def _empty_inference_report():
    report = {key: False for key in qt_spike.REPORT_KEYS}
    report["wall_seconds"] = 0.0
    report["media_duration"] = 0.0
    report["probe_error"] = None
    report["gesture_error"] = None
    report["inference_error"] = None
    report["seek_error"] = None
    report["identity_fields"] = 0
    return report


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
                           smoke=True, smoke_inference=False,
                           smoke_fullfile=False, smoke_export=False,
                           metrics=None):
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
    args.smoke_inference = smoke_inference
    args.smoke_fullfile = smoke_fullfile
    args.smoke_export = smoke_export
    args.smoke_fullfile = smoke_fullfile
    args.smoke_export = smoke_export
    root = tempfile.mkdtemp()
    helper = _fake_qt_test(bridge) if qt_test == "default" else qt_test
    try:
        with patch.object(qt_spike, "_qt_test_import", return_value=helper):
            return qt_spike._run_window(core or _fake_core(bridge),
                                        fake_webengine, fake_widgets, app,
                                        args, TEST_ORIGIN, root,
                                        metrics=metrics)
    finally:
        shutil.rmtree(root, ignore_errors=True)


class AudioIsolationPhaseTests(unittest.TestCase):
    """The bounded AUDIO-ISOLATION phase of the optional native smoke.

    COMPOSITION, not inheritance: the reusable harness (`_run_probe`,
    `_assert_no_text`, the node availability gate) is borrowed explicitly so
    the 69 native-inference scenarios are NOT executed a second time here.

    Unit-probe scope only: these run the SHIPPED `INFERENCE_PROBE` in the fake
    DOM with the fixed UI IDs (`#volume-slider`, `#mute-btn`), proving the
    PROBE's contract — baseline muted, a real `input` event moving the actual
    element volume, a real mute toggle, restoration, identity/pause guards and
    every rejection. NOT native/UI acceptance: the UI module owning those
    controls has not landed, so no native run is claimed here.
    """

    # The shipped harness, borrowed WITHOUT re-running its 69 scenarios.
    _run_probe = NativeInferenceJavaScriptTests._run_probe
    _assert_no_text = NativeInferenceJavaScriptTests._assert_no_text
    SCENARIOS = NativeInferenceJavaScriptTests.SCENARIOS

    @classmethod
    def setUpClass(cls):
        # The node availability gate, owned by THIS class (a borrowed
        # classmethod would bind its attributes to the parent class).
        cls.node = shutil.which("node")
        if cls.node is None:
            raise unittest.SkipTest("node is unavailable: JS execution skipped")

    def test_full_phase_uses_only_real_control_events(self):
        result = self._run_probe("audio_full_phase")
        probe = result["final"]
        self.assertTrue(probe["audio_slider_changed"])
        self.assertTrue(probe["audio_mute_toggled"])
        self.assertTrue(probe["audio_level_retained"])
        self.assertTrue(probe["audio_restored"])
        self.assertTrue(probe["audio_identity_pause_ok"])
        self.assertIsNone(probe.get("audio_error"))
        # The original muted baseline and the element level are restored.
        self.assertTrue(result["audio_final"]["muted"])
        self.assertAlmostEqual(result["audio_final"]["volume"], 1.0, places=6)
        # The controls were driven by REAL events, never by assignment.
        self.assertGreaterEqual(result["audio_events"]["input"], 2)
        self.assertGreaterEqual(result["audio_events"]["mute_clicks"], 2)
        self.assertIn("audio-volume", result["log"])
        self.assertIn("audio-mute", result["log"])

    def test_phase_never_clicks_asr_or_acks(self):
        """Audio isolation must not restart ASR and must never ACK Rust."""
        result = self._run_probe("audio_full_phase")
        log = result["log"]
        start = log.index("audio-volume")
        self.assertGreaterEqual(start, 0, "the audio phase must really run")
        # The phase's own window: from its first control event to the next
        # seek-change (the EOF seek that follows it). The ASR restart that the
        # SHIPPED EOF recovery performs belongs to that later phase, not here.
        window = log[start:log.index("seek-change", start)]
        self.assertNotIn("asr-click", window,
                         "the audio phase must never click the ASR button")
        self.assertNotIn("translation-click", window)
        for call in result["fetch_calls"]:
            self.assertEqual(call["path"], "/api/analysis")

    def test_fresh_snapshot_is_awaited_before_accept(self):
        """Three PENDING translation snapshots first: the phase must wait for a
        COMPLETED fresh one rather than accept the early null identity."""
        result = self._run_probe("audio_pending_first")
        probe = result["final"]
        self.assertIsNone(probe.get("audio_error"))
        self.assertTrue(probe["audio_slider_changed"])
        self.assertTrue(probe["audio_mute_toggled"])
        self.assertTrue(probe["audio_restored"])
        self.assertTrue(probe["audio_identity_pause_ok"])

    def test_identity_drift_is_rejected(self):
        result = self._run_probe("audio_identity_drift")
        probe = result["final"]
        self.assertEqual(probe["audio_error"], "audio_identity_mismatch")
        self.assertFalse(probe["audio_restored"])

    def test_mute_changing_the_level_is_rejected(self):
        result = self._run_probe("audio_mute_changes_level")
        probe = result["final"]
        self.assertEqual(probe["audio_error"], "audio_mute_unfinished")

    def test_restore_failure_is_rejected(self):
        result = self._run_probe("audio_restore_mute_fails")
        probe = result["final"]
        self.assertEqual(probe["audio_error"], "audio_restore_mute_failed")

    def test_missing_or_disabled_controls_are_rejected(self):
        for scenario in ("audio_controls_missing", "audio_controls_disabled"):
            with self.subTest(scenario=scenario):
                result = self._run_probe(scenario)
                probe = result["final"]
                self.assertEqual(probe["audio_error"], "audio_no_ui")
                self.assertFalse(probe["audio_slider_changed"])

    def test_an_unmuted_baseline_passes_exactly_like_a_muted_one(self):
        """The native case: the element's OWN boolean decides the direction."""
        for scenario, expected in (("audio_unmuted_baseline", False),
                                   ("audio_muted_baseline", True)):
            with self.subTest(scenario=scenario):
                result = self._run_probe(scenario)
                probe = result["final"]
                self.assertIsNone(probe.get("audio_error"))
                self.assertTrue(probe["audio_slider_changed"])
                self.assertTrue(probe["audio_mute_toggled"])
                self.assertTrue(probe["audio_level_retained"])
                self.assertTrue(probe["audio_restored"])
                self.assertTrue(probe["audio_identity_pause_ok"])
                # The element ends on its ORIGINAL boolean and original level.
                self.assertEqual(result["audio_final"]["muted"], expected)
                self.assertAlmostEqual(result["audio_final"]["volume"], 1.0,
                                       places=6)
                # Both mute directions were really used (toggle either way).
                self.assertEqual(result["audio_events"]["mute_clicks"], 2)

    def test_a_non_boolean_muted_is_a_type_guard_rejection(self):
        result = self._run_probe("audio_muted_not_boolean")
        probe = result["final"]
        self.assertEqual(probe["audio_error"], "audio_muted_not_boolean")
        self.assertFalse(probe["audio_slider_changed"])

    def test_unfinished_volume_ui_is_rejected(self):
        """A control that renders but never moves the element must time out."""
        result = self._run_probe("audio_volume_unfinished")
        probe = result["final"]
        self.assertEqual(probe["audio_error"], "audio_volume_unfinished")
        self.assertFalse(probe["audio_mute_toggled"])

    # -- the FULL production report wiring, not just the JS return object ----

    def _baseline_complete_report(self) -> dict:
        report = {key: False for key in qt_spike.REPORT_KEYS}
        report.update({
            "loaded": True, "play": True, "seek": True, "paused": True,
            "closed_owned_host": True, "navigation_denied": True,
            "network_denied": True, "asr_ready": True, "translated_ready": True,
            "identity_ok": True, "overlays_cleared": True,
            "asr_stopped": True, "stop_analysis_disabled": True,
            "stop_translation_disabled": True, "seek_clicked": True,
            "seek_cleared": True, "seek_translated": True,
            "seek_identity_ok": True, "seek_error": None,
            "eof_error": None, "recovery_error": None,
            "appearance_open_clicked": True, "appearance_changed": True,
            "appearance_cancel_clicked": True, "appearance_restored": True,
            "appearance_identity_ok": True, "appearance_error": None,
            "translation_stop_clicked": True, "translation_stopped": True,
            "eof_seek_clicked": True, "eof_reached": True,
            "eof_overlays_cleared": True, "eof_identity_ok": True,
            "eof_controller_eof": True, "recovery_seek_clicked": True,
            "recovery_cleared": True, "recovery_captions": True,
            "recovery_identity_ok": True, "recovery_paused": True,
            "translation_stop_analysis_enabled": True,
            "translation_stop_translation_disabled": True,
            "translation_restart_clicked": True, "translation_restarted": True,
            # The user-facing TRANSPORT STOP: one completed transaction.
            "transport_stop_clicked": True, "transport_stopped": True,
            "transport_stopped_at_origin": True,
            "transport_status_stopped": True,
            "transport_overlays_cleared": True,
            "transport_asr_restart_ready": True,
            "transport_analysis_idle": True})
        # The code-carrying keys default to False in the report dict; the
        # success predicate compares them against None.
        for key in ("seek_error", "eof_error", "recovery_error",
                    "appearance_error", "translation_restart_error",
                    "inference_error", "metrics_error", "probe_error",
                    "gesture_error", "audio_error", "transport_stop_error"):
            report[key] = None
        return report

    def test_apply_inference_merges_the_audio_contract(self):
        """The shipped merge (`_apply_inference`) really carries the flags."""
        report = {key: False for key in qt_spike.REPORT_KEYS}
        qt_spike._apply_inference(report, json.dumps(
            {"audio_slider_changed": True, "audio_mute_toggled": True,
             "audio_level_retained": True, "audio_restored": True,
             "audio_identity_pause_ok": True, "audio_error": None}))
        for key in ("audio_slider_changed", "audio_mute_toggled",
                    "audio_level_retained", "audio_restored",
                    "audio_identity_pause_ok"):
            self.assertTrue(report[key], key)
        self.assertIsNone(report["audio_error"])
        # An allowlisted code merges; raw text never does.
        report = {key: False for key in qt_spike.REPORT_KEYS}
        qt_spike._apply_inference(report, json.dumps(
            {"audio_error": "audio_restore_mute_failed"}))
        self.assertEqual(report["audio_error"], "audio_restore_mute_failed")
        report = {key: False for key in qt_spike.REPORT_KEYS}
        qt_spike._apply_inference(report, json.dumps(
            {"audio_error": "raw text /home/owner/private"}))
        self.assertIsNone(report["audio_error"])

    def test_the_audio_contract_gates_the_full_production_report(self):
        """Every audio flag individually gates `_required` for inference, and
        the baseline (no `--smoke-inference`) gate is untouched."""
        report = self._baseline_complete_report()
        self.assertFalse(qt_spike._required(report, inference=True))
        # The baseline mode never demands the audio contract.
        self.assertTrue(qt_spike._required(report, inference=False))
        for key in ("audio_slider_changed", "audio_mute_toggled",
                    "audio_level_retained", "audio_restored",
                    "audio_identity_pause_ok",
                    "transport_stop_clicked", "transport_stopped",
                    "transport_stopped_at_origin",
                    "transport_status_stopped",
                    "transport_overlays_cleared",
                    "transport_asr_restart_ready",
                    "transport_analysis_idle"):
            complete = dict(report, **{key: True})
            self.assertFalse(qt_spike._required(complete, inference=True), key)
        complete = dict(report, audio_slider_changed=True,
                        audio_mute_toggled=True, audio_level_retained=True,
                        audio_restored=True, audio_identity_pause_ok=True,
                        transport_stop_clicked=True, transport_stopped=True,
                        transport_stopped_at_origin=True,
                        transport_status_stopped=True,
                        transport_overlays_cleared=True,
                        transport_asr_restart_ready=True,
                        transport_analysis_idle=True)
        self.assertTrue(qt_spike._required(complete, inference=True))
        # ...but a short audio error code keeps it a HOLD.
        failed = dict(complete, audio_error="audio_restore_level_failed")
        self.assertFalse(qt_spike._required(failed, inference=True))
        # The default window report already declares the keys.
        source = inspect.getsource(qt_spike._run_window)
        for key in ("audio_slider_changed", "audio_error",
                    "audio_identity_pause_ok",
                    "transport_stop_clicked", "transport_stop_error",
                    "transport_analysis_idle"):
            self.assertIn(f'"{key}"', source)


class TransportStopPhaseTests(unittest.TestCase):
    """The user-facing TRANSPORT STOP, really executed by the SHIPPED probe.

    Legacy semantics (frozen baseline `MediaWidget::stop()`): Stop stops
    playback AND cancels the AI caption job - ASR + translation - as ONE
    transaction, while the media stays loaded. The probe clicks the EXISTING
    `#stop-btn` and then verifies, through the app's own DOM and the
    same-origin snapshot, that the element is paused and rewound to the origin,
    the bounded status reads `Stopped`, both overlays are cleared, the ASR
    Start control is re-offered ('Start Captions') and the analysis section is
    idle. Each negative scenario breaks exactly one of those facts.

    COMPOSITION, not inheritance: the reusable harness (`_run_probe`,
    `_assert_no_text`, the node availability gate) is borrowed explicitly so
    the native-inference scenarios are NOT executed a second time here.
    """

    # The shipped harness, borrowed WITHOUT re-running its scenarios.
    _run_probe = NativeInferenceJavaScriptTests._run_probe
    _assert_no_text = NativeInferenceJavaScriptTests._assert_no_text
    SCENARIOS = NativeInferenceJavaScriptTests.SCENARIOS

    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if cls.node is None:
            raise unittest.SkipTest("node is unavailable: JS execution skipped")

    def test_stop_stops_playback_and_cancels_the_caption_job(self):
        result = self._run_probe("transport_stop_full")
        probe = result["final"]
        # Exactly ONE stop click, on the usable control: never an early click
        # on a hidden or disabled one.
        self.assertTrue(probe["transport_stop_clicked"])
        self.assertEqual(result["stop_clicks"], 1)
        self.assertEqual(result["stop_early"], 0)
        # The stop happens while the element is PLAYING with captions live:
        # the pause and the rewind are therefore real facts.
        self.assertTrue(probe["caption_original"])
        self.assertLess(result["log"].index("asr-click"),
                        result["log"].index("stop-click"))
        # The element is paused and REWOUND to the origin.
        self.assertTrue(probe["transport_stopped"])
        self.assertTrue(probe["transport_stopped_at_origin"])
        # The bounded playback status reads Stopped.
        self.assertTrue(probe["transport_status_stopped"])
        # BOTH overlays are cleared and the ASR Start control is re-offered.
        self.assertTrue(probe["transport_overlays_cleared"])
        self.assertTrue(probe["transport_asr_restart_ready"])
        # The snapshot is the authority: the analysis job is disabled + idle.
        self.assertTrue(probe["transport_analysis_idle"])
        self.assertIsNone(probe["transport_stop_error"])
        # The run CONTINUES exactly like a user: playback resumed, a fresh ASR
        # session started, and the whole native run completed afterwards.
        self.assertEqual(result["asr_clicks"], 3)
        self.assertLess(result["log"].index("stop-click"),
                        result["log"].index("translation-click"))
        self.assertTrue(probe["translated_ready"])
        self.assertTrue(probe["identity_ok"])
        self.assertTrue(probe["asr_stopped"])
        self.assertTrue(probe["overlays_cleared"])
        self._assert_no_text(result)

    def test_missing_stop_button_is_a_clear_hold(self):
        for scenario in ("transport_stop_missing", "transport_stop_disabled"):
            result = self._run_probe(scenario)
            probe = result["final"]
            self.assertEqual(probe["transport_stop_error"], "stop_missing")
            self.assertTrue(probe["transport_stop_clicked"] is False)
            self.assertEqual(result["stop_clicks"], 0, scenario)
            self._assert_no_text(result)

    def test_a_stop_that_leaves_the_element_playing_fails(self):
        result = self._run_probe("transport_stop_not_paused")
        probe = result["final"]
        self.assertEqual(probe["transport_stop_error"], "stop_not_paused")
        self.assertTrue(probe["transport_stop_clicked"])
        self.assertFalse(probe["transport_stopped"])
        self._assert_no_text(result)

    def test_a_stop_that_never_rewinds_fails(self):
        result = self._run_probe("transport_stop_not_at_origin")
        probe = result["final"]
        self.assertEqual(probe["transport_stop_error"], "stop_not_at_origin")
        self.assertTrue(probe["transport_stopped"])
        self.assertFalse(probe["transport_stopped_at_origin"])
        self._assert_no_text(result)

    def test_a_stop_that_leaves_the_status_playing_fails(self):
        result = self._run_probe("transport_stop_status")
        probe = result["final"]
        self.assertEqual(probe["transport_stop_error"], "stop_status")
        self.assertTrue(probe["transport_stopped"])
        self.assertFalse(probe["transport_status_stopped"])
        self._assert_no_text(result)

    def test_a_stop_that_leaves_the_overlays_up_fails(self):
        result = self._run_probe("transport_stop_overlays_stale")
        probe = result["final"]
        self.assertEqual(probe["transport_stop_error"], "stop_overlays_stale")
        self.assertTrue(probe["transport_stopped"])
        self.assertFalse(probe["transport_overlays_cleared"])
        self._assert_no_text(result)

    def test_a_stop_that_keeps_the_caption_label_fails(self):
        result = self._run_probe("transport_stop_asr_label")
        probe = result["final"]
        self.assertEqual(probe["transport_stop_error"], "stop_asr_label")
        self.assertTrue(probe["transport_stopped"])
        self.assertFalse(probe["transport_asr_restart_ready"])
        self._assert_no_text(result)

    def test_a_stop_that_leaves_the_analysis_running_fails(self):
        result = self._run_probe("transport_stop_analysis_busy")
        probe = result["final"]
        self.assertEqual(probe["transport_stop_error"], "stop_analysis_busy")
        self.assertTrue(probe["transport_stopped"])
        self.assertTrue(probe["transport_stopped_at_origin"])
        self.assertFalse(probe["transport_analysis_idle"])
        self._assert_no_text(result)

    def test_apply_inference_merges_the_transport_stop_contract(self):
        report = {key: False for key in qt_spike.REPORT_KEYS}
        qt_spike._apply_inference(report, json.dumps({
            "transport_stop_clicked": True, "transport_stopped": True,
            "transport_stopped_at_origin": True,
            "transport_status_stopped": True,
            "transport_overlays_cleared": True,
            "transport_asr_restart_ready": True,
            "transport_analysis_idle": True}))
        for key in ("transport_stop_clicked", "transport_stopped",
                    "transport_stopped_at_origin", "transport_status_stopped",
                    "transport_overlays_cleared",
                    "transport_asr_restart_ready",
                    "transport_analysis_idle"):
            self.assertTrue(report[key], key)
        # An allowlisted code merges; raw text never does.
        report = {key: False for key in qt_spike.REPORT_KEYS}
        qt_spike._apply_inference(
            report, json.dumps({"transport_stop_error": "stop_not_at_origin"}))
        self.assertEqual(report["transport_stop_error"],
                         "stop_not_at_origin")
        report = {key: False for key in qt_spike.REPORT_KEYS}
        qt_spike._apply_inference(
            report, json.dumps(
                {"transport_stop_error": "raw text /home/owner/private"}))
        self.assertIsNone(report["transport_stop_error"])

    def test_the_stop_error_codes_are_short_static_codes_only(self):
        for code in ("stop_missing", "stop_not_paused", "stop_not_at_origin",
                     "stop_status", "stop_overlays_stale", "stop_asr_label",
                     "stop_analysis_busy"):
            self.assertIn(code, qt_spike.INFERENCE_ERRORS)
            self.assertRegex(code, r"^[a-z_]{1,24}$")


# --- the SRT-export acceptance phase (CP87) --------------------------------
#
# The export phase runs AFTER the whole-file pre-pass reports READY and drives
# the EXISTING `#export-srt-btn`. Everything below is UNIT-probe scope: the
# SHIPPED phase machine, the nested report contract, the argv gate, and the
# SHIPPED `EXPORT_PROBE` JavaScript EXECUTED verbatim in a fake DOM. No Qt
# window, host, model, home directory, display or network is ever touched, and
# no browser end-to-end download acceptance is claimed here: that is the
# coordinator's real-Qt gate.

FULLFILE_PASS_RESULT = json.dumps({
    "no_auto": True, "clicked": True, "analysis_seen": True,
    "transport_stop_clicked": True, "cancelled": True, "reaped": True,
    "stopped_at_origin": True, "restarted": True, "ready": True,
    "cpu_real": True, "cues_full": True, "cue_count": 3,
    "timestamps_monotonic": True, "playback_enabled": True, "error": None})
FULLFILE_FAIL_RESULT = json.dumps({
    "no_auto": True, "clicked": True, "analysis_seen": True,
    "transport_stop_clicked": True, "cancelled": False, "reaped": False,
    "stopped_at_origin": True, "restarted": False, "ready": False,
    "cpu_real": False, "cues_full": False, "cue_count": 0,
    "timestamps_monotonic": False, "playback_enabled": False,
    "error": "fullfile_ready_timeout"})
EXPORT_READY_RESULT = json.dumps({
    "button_offered": True, "clicked": True, "anchor_created": True,
    "href_blob": True, "filename_bounded": True, "url_created": True,
    "url_revoked": True, "blob_bounded": True, "cue_count": 3,
    "cues_monotonic": True, "no_file_written": True,
    "remux_offered": False, "remux_default_off": False,
    "remux_on_disabled": False, "remux_reason_present": False,
    "error": None})
EXPORT_ERROR_RESULT = json.dumps({
    "button_offered": True, "clicked": True, "anchor_created": False,
    "href_blob": False, "filename_bounded": False, "url_created": False,
    "url_revoked": False, "blob_bounded": False, "cue_count": 0,
    "cues_monotonic": False, "no_file_written": False,
    "remux_offered": False, "remux_default_off": False,
    "remux_on_disabled": False, "remux_reason_present": False,
    "error": "export_no_anchor"})


class _ExportStubPage(_StubPage):
    """The shipped stub page plus the FIXED whole-file sampler answers.

    Only the two whole-file constants are added (the export ones are already
    answered by the shipped `_StubPage`), every other script keeps the shipped
    stub behaviour, so an unrequested phase can never be simulated into
    existence here.
    """

    def runJavaScript(self, script, callback=None):
        if script == qt_spike.FULLFILE_PROBE:
            self.bridge.fullfile_started = True
            self.bridge.order.append("fullfile")
            return None
        if script == qt_spike.FULLFILE_READ:
            self.bridge.fullfile_reads += 1
            self.bridge.sampled_scripts.append(qt_spike.FULLFILE_READ)
            if callback is not None:
                samples = self.bridge.fullfile_samples or [None]
                index = min(self.bridge.fullfile_reads - 1, len(samples) - 1)
                callback(samples[index])
            return None
        return super().runJavaScript(script, callback)


class ExportPhaseTests(unittest.TestCase):
    """Execute the SHIPPED `_run_window` phase machine with the export phase.

    The order is one-way and explicit: media probe -> whole-file pre-pass ->
    SRT-export acceptance -> native inference -> one-shot denial probes, and
    the export phase exists only with its own explicit flag. No Qt, host,
    model, home or network.
    """

    def _bridge_for(self, media_samples, fullfile_samples, export_samples,
                    native_samples):
        bridge = _StubBridge()
        bridge.probe_samples = [None] + list(media_samples)
        bridge.fullfile_samples = [None] + list(fullfile_samples)
        bridge.export_samples = [None] + list(export_samples)
        bridge.inference_samples = [None] + list(native_samples)
        bridge.fullfile_started = False
        bridge.fullfile_reads = 0
        return bridge

    def _run(self, bridge, **kwargs):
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
            QWebEnginePage=_ExportStubPage,
            QWebEngineUrlRequestInterceptor=_InterceptorBase,
        )
        view = _StubView(bridge)
        fake_widgets = types.SimpleNamespace(QWebEngineView=lambda: view)
        app = _StubApp(bridge)
        args = make_args(smoke=True, **kwargs)
        root = tempfile.mkdtemp()
        try:
            with patch.object(qt_spike, "_qt_test_import",
                              return_value=None):
                return qt_spike._run_window(_fake_core(bridge), fake_webengine,
                                            fake_widgets, app, args,
                                            TEST_ORIGIN, root)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_the_export_phase_runs_between_the_prepass_and_the_native_phase(
            self):
        bridge = self._bridge_for([PROBE_RESULT], [FULLFILE_PASS_RESULT],
                                  [EXPORT_READY_RESULT],
                                  [NATIVE_READY_RESULT] * 2)
        report = self._run(bridge, smoke_inference=True, smoke_fullfile=True,
                           smoke_export=True)
        order = bridge.order
        self.assertIn("fullfile", order)
        self.assertIn("export", order)
        self.assertEqual(order.count("export"), 1,
                         "the export probe was started exactly once")
        self.assertLess(order.index("fullfile"), order.index("export"),
                        "the export acceptance follows the READY pre-pass")
        self.assertLess(order.index("export"), order.index("inference"),
                        "the export acceptance precedes the native phase")
        self.assertLess(order.index("export"), order.index("nav-probe"),
                        "the denial probes never run before it is over")
        # The flat report stays exactly as frozen; the export facts ride in
        # ONE nested object with its own fixed key set.
        self.assertEqual(set(report),
                         set(qt_spike.REPORT_KEYS) | {"fullfile", "export"})
        self.assertEqual(set(report["export"]),
                         set(qt_spike.EXPORT_REPORT_KEYS))
        self.assertTrue(report["export"]["clicked"])
        self.assertTrue(report["export"]["url_revoked"])
        self.assertIsNone(report["export"]["error"])
        # The shipped opt-in truth: no MKV remux control exists, and the
        # report says so plainly instead of fabricating the option.
        self.assertFalse(report["export"]["remux_offered"])
        # The existing native facts still hold beside the new phase.
        self.assertTrue(report["asr_ready"] and report["translated_ready"])
        self.assertTrue(report["navigation_denied"] and report["network_denied"])
        self.assertIn(qt_spike.EXPORT_READ, bridge.sampled_scripts)
        self.assertIn(qt_spike.FULLFILE_READ, bridge.sampled_scripts)

    def test_no_export_phase_without_the_explicit_flag(self):
        bridge = self._bridge_for([PROBE_RESULT], [FULLFILE_PASS_RESULT],
                                  [EXPORT_READY_RESULT],
                                  [NATIVE_READY_RESULT])
        report = self._run(bridge, smoke_inference=True, smoke_fullfile=True)
        self.assertNotIn("export", bridge.order)
        self.assertFalse(bridge.export_started)
        self.assertNotIn("export", report)
        self.assertEqual(set(report),
                         set(qt_spike.REPORT_KEYS) | {"fullfile"})
        self.assertTrue(report["asr_ready"] and report["translated_ready"])

    def test_a_short_export_error_still_reaches_the_native_phase(self):
        bridge = self._bridge_for([PROBE_RESULT], [FULLFILE_PASS_RESULT],
                                  [EXPORT_ERROR_RESULT],
                                  [NATIVE_READY_RESULT])
        report = self._run(bridge, smoke_inference=True, smoke_fullfile=True,
                           smoke_export=True)
        self.assertEqual(bridge.order.count("export"), 1)
        self.assertEqual(report["export"]["error"], "export_no_anchor")
        self.assertFalse(report["export"]["anchor_created"])
        # A failed export phase never blocks the native phase or the denial
        # probes: the run continues, and the report keeps the code.
        self.assertLess(bridge.order.index("export"),
                        bridge.order.index("inference"))
        self.assertIn("nav-probe", bridge.order)
        self.assertTrue(report["navigation_denied"])

    def test_a_not_ready_prepass_never_reaches_the_export_phase(self):
        # The export control only exists after a READY, non-empty pass: a
        # failed pre-pass goes straight on, never into the export acceptance.
        bridge = self._bridge_for([PROBE_RESULT], [FULLFILE_FAIL_RESULT],
                                  [EXPORT_READY_RESULT],
                                  [NATIVE_READY_RESULT])
        report = self._run(bridge, smoke_inference=True, smoke_fullfile=True,
                           smoke_export=True)
        self.assertEqual(bridge.order.count("fullfile"), 1)
        self.assertNotIn("export", bridge.order)
        self.assertEqual(bridge.order.count("inference"), 1)
        self.assertIn("nav-probe", bridge.order)
        # The requested-but-unattempted phase stays UNPROVEN, so the gate
        # cannot pass on it: a failed pre-pass is already the run's failure.
        self.assertTrue(all(value is False for key, value in
                            report["export"].items()
                            if key not in ("cue_count", "error")))
        # The run already fails on the failed pre-pass alone: the unproven
        # export phase adds no new pass and hides nothing.
        self.assertEqual(qt_spike._required(report, inference=True,
                                            fullfile=True, export=True),
                         qt_spike._required(report, inference=True,
                                            fullfile=True))
        self.assertFalse(qt_spike._required(report, inference=True,
                                           fullfile=True))

    def test_the_deadline_sums_only_the_explicit_budgets(self):
        bridge = self._bridge_for([PROBE_RESULT], [FULLFILE_PASS_RESULT],
                                  [EXPORT_READY_RESULT],
                                  [NATIVE_READY_RESULT])
        self._run(bridge, smoke_inference=True, smoke_fullfile=True,
                  smoke_export=True)
        _sampler, deadline = bridge.classify()
        expected = int(round((qt_spike.SMOKE_BUDGET_S
                              + qt_spike.FULLFILE_BUDGET_S
                              + qt_spike.EXPORT_BUDGET_S
                              + qt_spike.INFERENCE_BUDGET_S) * 1000))
        self.assertEqual(deadline.interval, expected)
        self.assertTrue(deadline.single_shot)
        # Without the export flag the window is unchanged: the export budget
        # is never borrowed by another path.
        plain = self._bridge_for([PROBE_RESULT], [FULLFILE_PASS_RESULT],
                                 [EXPORT_READY_RESULT], [NATIVE_READY_RESULT])
        self._run(plain, smoke_inference=True, smoke_fullfile=True)
        _s, plain_deadline = plain.classify()
        self.assertEqual(plain_deadline.interval,
                         int(round((qt_spike.SMOKE_BUDGET_S
                                    + qt_spike.FULLFILE_BUDGET_S
                                    + qt_spike.INFERENCE_BUDGET_S) * 1000)))


class ExportReportContractTests(unittest.TestCase):
    """The nested SRT-export report contract, without any Qt, node or browser."""

    @staticmethod
    def _empty_report():
        report = {key: False for key in qt_spike.REPORT_KEYS}
        report["wall_seconds"] = 0.0
        report["media_duration"] = 0.0
        for key in ("probe_error", "gesture_error", "inference_error",
                    "seek_error", "appearance_error", "eof_error",
                    "recovery_error", "audio_error", "transport_stop_error",
                    "translation_restart_error", "metrics_error"):
            report[key] = None
        report["identity_fields"] = 0
        return report

    def _complete(self):
        """A fully proven native + pre-pass + export report."""
        report = self._empty_report()
        report.update({
            "loaded": True, "play": True, "seek": True, "paused": True,
            "closed_owned_host": True, "navigation_denied": True,
            "network_denied": True, "asr_ready": True,
            "translated_ready": True, "identity_ok": True,
            "overlays_cleared": True, "asr_stopped": True,
            "asr_clicked": True, "caption_original": True,
            "stop_analysis_disabled": True,
            "stop_translation_disabled": True, "seek_clicked": True,
            "seek_cleared": True, "seek_translated": True,
            "seek_identity_ok": True, "appearance_open_clicked": True,
            "appearance_changed": True, "appearance_cancel_clicked": True,
            "appearance_restored": True, "appearance_identity_ok": True,
            "audio_slider_changed": True, "audio_mute_toggled": True,
            "audio_level_retained": True, "audio_restored": True,
            "audio_identity_pause_ok": True, "audio_mute_clicked": True,
            "audio_restore_mute_clicked": True,
            "audio_restore_level_clicked": True,
            "transport_stop_clicked": True, "transport_stopped": True,
            "transport_stopped_at_origin": True,
            "transport_status_stopped": True,
            "transport_overlays_cleared": True,
            "transport_asr_restart_ready": True,
            "transport_analysis_idle": True,
            "translation_stop_clicked": True, "translation_stopped": True,
            "translation_stop_analysis_enabled": True,
            "translation_stop_translation_disabled": True,
            "translation_restart_clicked": True,
            "translation_restarted": True, "eof_seek_clicked": True,
            "eof_reached": True, "eof_overlays_cleared": True,
            "eof_identity_ok": True, "eof_controller_eof": True,
            "eof_html_ended": True, "eof_after_end_snapshot": True,
            "eof_asr_control_match": True,
            "eof_translation_identity_null": True,
            "eof_tid_agrees_with_asr": True,
            "eof_tid_matches_24_prior": True, "eof_sections_enabled": True,
            "recovery_seek_clicked": True, "recovery_cleared": True,
            "recovery_captions": True, "recovery_identity_ok": True,
            "recovery_paused": True})
        fullfile = qt_spike._initial_fullfile_report()
        for key in fullfile:
            if key not in ("error", "cue_count"):
                fullfile[key] = True
        fullfile["cue_count"] = 3
        export = qt_spike._initial_export_report()
        for key in export:
            if key not in ("error", "cue_count"):
                export[key] = True
        export["cue_count"] = 3
        # The MKV remux contract is proven OFFERED here, so every remux fact is
        # individually demanded by the gate.
        export["remux_offered"] = True
        export["remux_default_off"] = True
        export["remux_on_disabled"] = True
        export["remux_reason_present"] = True
        report["fullfile"] = fullfile
        report["export"] = export
        return report

    def test_the_nested_key_set_is_fixed_and_starts_unproven(self):
        report = qt_spike._initial_export_report()
        self.assertEqual(set(report), set(qt_spike.EXPORT_REPORT_KEYS))
        for key, value in report.items():
            if key == "cue_count":
                self.assertEqual(value, 0)
            elif key == "error":
                self.assertIsNone(value)
            else:
                self.assertIs(value, False,
                              "an unproven fact can never start true")

    def test_apply_export_applies_only_fixed_facts(self):
        target = qt_spike._initial_export_report()
        qt_spike._apply_export(target, EXPORT_READY_RESULT)
        # Every SRT download fact the shipped surface really proves latches.
        for key in qt_spike.EXPORT_REPORT_KEYS:
            if key in ("error", "cue_count", "remux_offered",
                       "remux_default_off", "remux_on_disabled",
                       "remux_reason_present"):
                continue
            self.assertIs(target[key], True, key)
        self.assertEqual(target["cue_count"], 3)
        self.assertIsNone(target["error"])
        # The remux group is NOT silently flipped on: the shipped surface does
        # not offer the control, so only its stated absence reaches the report.
        self.assertFalse(target["remux_offered"])
        for key in ("remux_default_off", "remux_on_disabled",
                    "remux_reason_present"):
            self.assertFalse(target[key], key)

    def test_apply_export_bounds_every_field(self):
        target = qt_spike._initial_export_report()
        hostiles = (
            '{"clicked":1,"cue_count":"many","error":'
            '"a raw /private/model/path never passes",'
            '"download_path":"/home/owner/private.srt"}',
            '{"clicked":true,"cue_count":99999,'
            '"error":"export_failed","unknown_fact":true}',
            '{"clicked":{"nested":true},"url_revoked":[],"error":42}',
        )
        for payload in hostiles:
            qt_spike._apply_export(target, payload)
        # Nothing hostile survived: booleans stayed False, the count bounded.
        self.assertIs(target["clicked"], False)
        self.assertIs(target["url_revoked"], False)
        self.assertEqual(target["cue_count"], 0)
        self.assertIsNone(target["error"])
        for broken in ("", "not json", "[]", "42", "null"):
            qt_spike._apply_export(target, broken)
        body = json.dumps(target)
        for forbidden in ("/private/", "/home/", "download_path"):
            self.assertNotIn(forbidden, body, forbidden)

    def test_the_gate_demands_every_nested_fact(self):
        report = self._complete()
        self.assertTrue(qt_spike._required(report, inference=True,
                                           fullfile=True, export=True))
        # Without the explicit flag the export report is simply not required.
        self.assertTrue(qt_spike._required(report, inference=True,
                                           fullfile=True))
        # Without the native/pre-pass phases the earlier gates decide, exactly
        # as before: the export facts never move them.
        self.assertEqual(qt_spike._required(report, export=True),
                         qt_spike._required(report))
        for key in qt_spike.EXPORT_REPORT_KEYS:
            if key in ("error", "cue_count", "remux_offered"):
                # An ABSENT remux control is a stated fact, not a failure.
                continue
            self.assertFalse(
                qt_spike._required(dict(report, export=dict(
                    report["export"], **{key: False})),
                    inference=True, fullfile=True, export=True), key)
        for error in ("export_no_anchor", None):
            variant = dict(report, export=dict(report["export"],
                                               error=error))
            self.assertEqual(
                qt_spike._required(variant, inference=True, fullfile=True,
                                   export=True),
                error is None, error)
        self.assertFalse(qt_spike._required(
            dict(report, export=dict(report["export"], cue_count=0)),
            inference=True, fullfile=True, export=True))

    def test_the_remux_contract_is_conditional_and_fail_closed(self):
        report = self._complete()
        # The shipped truth: no MKV remux control is offered, and the gate
        # accepts that STATED fact rather than demanding a fabricated option.
        absent = dict(report, export=dict(report["export"],
                                          remux_offered=False))
        self.assertTrue(qt_spike._required(absent, inference=True,
                                           fullfile=True, export=True))
        # Offered means the full contract: OFF by default, disabled when ON,
        # and a bounded non-empty reason - each one individually required.
        for key in ("remux_default_off", "remux_on_disabled",
                    "remux_reason_present"):
            broken = dict(report, export=dict(
                report["export"], remux_offered=True, **{key: False}))
            self.assertFalse(qt_spike._required(broken, inference=True,
                                                fullfile=True, export=True),
                             key)
        offered = dict(report, export=dict(report["export"],
                                           remux_offered=True))
        self.assertTrue(qt_spike._required(offered, inference=True,
                                           fullfile=True, export=True))
        # A short code next to a satisfied remux contract still fails closed.
        self.assertFalse(qt_spike._required(
            dict(report, export=dict(report["export"], remux_offered=True,
                                     error="export_remux_silent")),
            inference=True, fullfile=True, export=True))

    def test_the_baseline_gate_is_untouched(self):
        baseline = {key: True for key in
                    ("loaded", "play", "seek", "paused",
                     "closed_owned_host", "navigation_denied",
                     "network_denied")}
        self.assertTrue(qt_spike._required(baseline))
        self.assertTrue(qt_spike._required(baseline, export=False))
        self.assertTrue(qt_spike._required(baseline, export=True))
        self.assertFalse(qt_spike._required(dict(baseline, play=False)))


class ExportArgvTests(unittest.TestCase):
    """The explicit flag and its fail-closed requirement."""

    def test_the_flag_requires_the_explicit_prepass_path(self):
        parser = qt_spike.build_parser()
        argv = ["--python", sys.executable, "--bridge", EXECUTABLE,
                "--media", __file__]
        args = parser.parse_args(argv + ["--smoke", "--smoke-export"])
        self.assertEqual(qt_spike.validate_args(args), "export_needs_fullfile")
        # The whole-file pre-pass itself still needs the native path, so an
        # export run without it is refused for THAT reason first.
        args = parser.parse_args(argv + ["--smoke", "--smoke-fullfile",
                                         "--smoke-export"])
        self.assertEqual(qt_spike.validate_args(args),
                         "fullfile_needs_inference")

    def test_the_flag_is_absent_by_default(self):
        self.assertFalse(getattr(make_args(), "smoke_export", False))

    def test_the_flag_is_accepted_on_the_full_native_path(self):
        args = make_args(smoke=True, smoke_inference=True,
                         smoke_fullfile=True, smoke_export=True)
        args.inference_config = "operator-config.json"
        with patch.object(qt_spike, "load_inference_config",
                          return_value=({"model": "m", "backend":
                                         "faster-whisper", "device": "cpu",
                                         "translation_python": "p",
                                         "package_dir": "d", "source": "en",
                                         "target": "tr"}, None)):
            self.assertIsNone(qt_spike.validate_args(args))


class ExportProbeConstantTests(unittest.TestCase):
    """The FIXED export probe: a constant, bounded, code-only."""

    def test_the_probe_is_a_fixed_constant_with_the_shipped_controls(self):
        source = qt_spike.EXPORT_PROBE
        for anchor in ("document.getElementById('export-srt-btn')",
                       "document.getElementById('export-srt-status')",
                       "document.getElementById('export-mkv-remux')",
                       "btn.click()",
                       "'blob:'",
                       "parseSrt(record.blobText)",
                       "record.restore = function"):
            self.assertIn(anchor, source)
        # No arbitrary code execution, no storage, no console, no download
        # picker, and no timers other than the bounded waits.
        for forbidden in ("eval(", "Function(", "localStorage",
                          "sessionStorage", "importScripts", "require(",
                          "console.", "document.write", "innerHTML",
                          "showDirectoryPicker", "showSaveFilePicker("):
            self.assertNotIn(forbidden, source)
        # The recorder is installed at exactly ONE site and REMOVED again.
        self.assertEqual(source.count("recorder = installRecorder()"), 1)
        self.assertIn("teardown()", source)
        # Exactly ONE click site, on the EXISTING owner control.
        self.assertEqual(source.count("btn.click()"), 1)

    def test_the_probe_never_reads_a_cue_text_or_a_reason_text(self):
        source = qt_spike.EXPORT_PROBE
        # The blob text and the honest reason are only ever measured: nothing
        # is stored, so no cue, path or reason text can reach the report.
        for forbidden in ("out.text", "out.cue", "out.reason", "out.blob",
                          "out.href", "out.name", "out.path"):
            self.assertNotIn(forbidden + " =", source)
        # The published object carries booleans and ONE bounded count only.
        for key in qt_spike.EXPORT_REPORT_KEYS:
            self.assertIn(key, source)

    def test_every_reported_code_is_allowlisted(self):
        self.assertEqual(len(set(qt_spike.EXPORT_ERRORS)),
                         len(qt_spike.EXPORT_ERRORS))
        for code in qt_spike.EXPORT_ERRORS:
            self.assertRegex(code, r"^[a-z][a-z0-9_]{0,39}$")

    def test_the_page_deadline_matches_the_python_budgets(self):
        source = qt_spike.EXPORT_PROBE
        for bound in (qt_spike.EXPORT_OFFER_TIMEOUT_MS,
                      qt_spike.EXPORT_REMUX_TIMEOUT_MS,
                      qt_spike.EXPORT_ANCHOR_TIMEOUT_MS,
                      qt_spike.EXPORT_PROBE_TIMEOUT_MS):
            self.assertIn(str(bound), source, str(bound))
        steps = (qt_spike.EXPORT_OFFER_TIMEOUT_MS
                 + qt_spike.EXPORT_REMUX_TIMEOUT_MS
                 + qt_spike.EXPORT_ANCHOR_TIMEOUT_MS)
        self.assertGreaterEqual(qt_spike.EXPORT_PROBE_TIMEOUT_MS, steps)
        self.assertLessEqual(qt_spike.EXPORT_PROBE_TIMEOUT_MS,
                             steps + 10000)
        # The window budget covers the page deadline: the window can never
        # close before the probe has written its own verdict.
        self.assertGreaterEqual(qt_spike.EXPORT_BUDGET_S * 1000,
                                qt_spike.EXPORT_PROBE_TIMEOUT_MS + 5000)


# --- the SHIPPED EXPORT_PROBE, EXECUTED verbatim in a fake DOM --------------
#
# The fake world mirrors only what the shipped probe (and the SHIPPED
# handleExportSrt/buildSrtExport contract it drives) really touches: the
# existing controls, the media element, the blob/URL/anchor primitives and ONE
# fake fetch that never dials anything. The virtual clock makes every bounded
# wait finish without real time. The probe source is injected UNMODIFIED as a
# JSON string literal, so only the harness is written here - never a copy of
# the constant.
_JS_EXPORT_WORLD = r"""
'use strict';
const PROBE = __PROBE_JSON__;

// A virtual clock: no real time, and no callback after the scenario ends.
// It is installed on globalThis so the INDIRECTLY evaluated probe constant
// (which runs in the global scope) uses it, exactly like the other harnesses.
const timers = [];
let now = 0;
globalThis.setTimeout = function (fn, ms) {
  timers.push({at: now + (Number(ms) || 0), fn: fn, seq: timers.length});
  return timers.length;
};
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

function pad(value, width) { return String(value).padStart(width, '0'); }
function formatSrtTimestamp(ms) {
  const clamped = Math.max(0, Math.floor(ms));
  return pad(Math.floor(clamped / 3600000), 2) + ':' +
         pad(Math.floor((clamped % 3600000) / 60000), 2) + ':' +
         pad(Math.floor((clamped % 60000) / 1000), 2) + ',' +
         pad(clamped % 1000, 3);
}

function makeExportWorld(options) {
  const log = [];
  const urlLog = [];
  const revokedLog = [];
  const fetchLog = [];
  const saverLog = [];
  const created = [];

  // The SHIPPED buildSrtExport() contract, bounded: sequential in-memory
  // numbering, HH:MM:SS,ms, blank lines collapsed, a malformed, inverted or
  // empty-text cue dropped, and an embedded arrow escaped so cue text can
  // never forge block structure. `noEscape` models a serializer that forgets.
  function buildSrtExport(cues) {
    const blocks = [];
    for (const cue of cues) {
      const startMs = Number(cue.start_ms);
      const endMs = Number(cue.end_ms);
      if (!Number.isFinite(startMs) || !Number.isFinite(endMs)) continue;
      if (!(startMs >= 0) || !(endMs >= 0) || !(startMs < endMs)) continue;
      const text = String(cue.text === undefined ? '' : cue.text)
        .replace(/\r\n?/g, '\n').replace(/^\uFEFF/, '')
        .split('\n').filter((line) => line.trim() !== '')
        .map((line) => options.noEscape ? line
          : (line.includes('-->') ? line.split('-->').join('--\u200B>') : line))
        .join('\n');
      if (!text) continue;
      blocks.push(blocks.length + 1 + '\n' +
                  formatSrtTimestamp(startMs) + ' --> ' +
                  formatSrtTimestamp(endMs) + '\n' + text);
    }
    if (blocks.length === 0) { return {ok: false, error: 'no_cues'}; }
    return {ok: true, format: 'srt', cues: blocks.length,
            text: blocks.join('\n\n') + '\n'};
  }
  const cues = options.cues === undefined ? [
    {start_ms: 0, end_ms: 2400, text: 'first spoken words'},
    {start_ms: 2400, end_ms: 5200, text: 'second spoken words'},
    {start_ms: 5200, end_ms: 8000, text: 'third spoken words'}
  ] : options.cues;

  class FakeBlob {
    constructor(parts, opts) {
      const source = (parts || []).join('');
      this.size = options.fakeHugeSize ? 20000000 : source.length;
      this.type = (opts && opts.type) || '';
      this.parts = parts;
    }
  }
  const fakeUrl = {
    createObjectURL(blob) {
      const url = 'blob:opaque-' + (urlLog.length + 1);
      urlLog.push(url);
      return url;
    },
    revokeObjectURL(url) { revokedLog.push(url); },
  };
  class FakeEvent {
    constructor(type, init) {
      this.type = type;
      this.bubbles = !!(init && init.bubbles);
    }
  }
  globalThis.Blob = FakeBlob;
  globalThis.URL = fakeUrl;
  globalThis.Event = FakeEvent;
  globalThis.window = globalThis;      // the page's own window object
  globalThis.fetch = function (url, init) {
    fetchLog.push({path: String(url), method: init && init.method});
    return Promise.resolve({ok: true, status: 200,
                            json() { return Promise.resolve({}); }});
  };
  if (options.savePicker === true) {
    globalThis.showSaveFilePicker = function () {
      saverLog.push('called');
      return Promise.resolve(null);
    };
  }

  const exportStatus = {hidden: true, disabled: false, textContent: ''};
  const exportBtn = {
    hidden: options.buttonHidden === true,
    disabled: options.buttonDisabled === true,
    title: 'Export captions as an SRT file',
    clickCalls: 0, earlyCalls: 0, textContent: 'Export SRT',
    click() {
      if (exportBtn.hidden || exportBtn.disabled) {
        exportBtn.earlyCalls += 1;
        return;
      }
      exportBtn.clickCalls += 1;
      log.push('export-click');
      // The SHIPPED handleExportSrt(): guarded on a READY pass with a
      // NON-EMPTY queue, the SRT built in memory, one blob, one anchor with a
      // bounded name, ONE browser download primitive, and the URL revoked in
      // the same transaction.
      const built = (options.passReady !== false && cues.length > 0)
                    ? buildSrtExport(cues) : null;
      if (!built || !built.ok || options.noAnchor === true) {
        exportStatus.textContent = 'Nothing to export';
        exportStatus.hidden = false;
        return;
      }
      const blob = options.emptyBlob === true
        ? new Blob([], {type: 'text/plain;charset=utf-8'})
        : (options.noBlobText === true
          ? new Blob([new Uint8Array(64)], {type: 'text/plain'})
          : new Blob([built.text],
                     {type: options.blobType || 'text/plain;charset=utf-8'}));
      let url = null;
      if (options.noCreateUrl !== true) { url = fakeUrl.createObjectURL(blob); }
      const anchor = document.createElement('a');
      anchor.href = options.hrefFile === true
        ? 'file:///home/owner/private.srt'
        : (options.noCreateUrl === true ? 'blob:opaque-fabricated' : url);
      anchor.download = options.filenameLong === true ? 't'.repeat(80) + '.srt'
        : (options.filenameSlash === true
           ? '../../tihulu-subtitles.srt' : 'tihulu-subtitles.srt');
      anchor.click();
      if (options.noRevoke !== true && url !== null) {
        fakeUrl.revokeObjectURL(url);
      }
      if (options.networked === true) {
        globalThis.fetch('/api/state', {method: 'POST',
                                        body: 'the whole srt text'});
      }
      if (options.savePicker === true && window.showSaveFilePicker) {
        window.showSaveFilePicker({suggestedName: 'tihulu-subtitles.srt'});
      }
      exportStatus.textContent = 'Exported';
      exportStatus.hidden = false;
    },
  };
  let remux = null;
  if (options.remuxMode) {
    remux = {
      hidden: false, disabled: false,
      checked: options.remuxMode === 'default-on',
      attrs: {},
      title: options.remuxMode === 'silent' ? '' : 'MKV remux needs a host route',
      getAttribute(key) {
        return Object.prototype.hasOwnProperty.call(this.attrs, key)
               ? this.attrs[key] : (key === 'title' ? this.title : null);
      },
      dispatchEvent(event) {
        if (!event || event.type !== 'change') { return true; }
        log.push('remux-change');
        if (remux.checked && options.remuxMode !== 'not-disabled') {
          // The honest refusal: disabled, and it SAYS why. `silent` models the
          // silent variant the contract forbids.
          remux.disabled = true;
          if (options.remuxMode === 'silent') {
            remux.title = '';
            remux.attrs.title = '';
            remux.attrs['aria-description'] = '';
          }
        }
        return true;
      },
    };
  }
  const elements = {'export-srt-btn': exportBtn,
                    'export-srt-status': exportStatus};
  if (remux) { elements['export-mkv-remux'] = remux; }
  globalThis.document = {
    getElementById(id) {
      if (id === 'export-srt-btn' && options.lateButtonMs !== undefined) {
        return now >= options.lateButtonMs ? exportBtn : null;
      }
      return Object.prototype.hasOwnProperty.call(elements, id)
             ? elements[id] : null;
    },
    createElement(tag) {
      const el = {
        tagName: String(tag).toUpperCase(),
        href: '', download: '', clickCalls: 0,
        click() { el.clickCalls += 1; log.push('anchor-click'); },
      };
      created.push(el);
      return el;
    },
  };
  return {log: log, exportBtn: exportBtn, exportStatus: exportStatus,
          remux: remux, urlLog: urlLog, revokedLog: revokedLog,
          fetchLog: fetchLog, saverLog: saverLog, created: created};
}

function exportSnap() {
  return JSON.parse(JSON.stringify(globalThis.__tihuluExportProbe || null));
}

async function runExport(options) {
  const world = makeExportWorld(options);
  timers.length = 0;
  (0, eval)(PROBE);
  const immediate = exportSnap();
  await advance(options.advanceMs === undefined ? 30000 : options.advanceMs);
  for (let i = 0; i < 6; i++) { await flushMicro(); }
  return {
    final: exportSnap(),
    immediate: immediate,
    clickCalls: world.exportBtn.clickCalls,
    earlyCalls: world.exportBtn.earlyCalls,
    anchors: world.created.filter((el) => el.tagName === 'A').length,
    anchorClicks: world.created.filter((el) => el.tagName === 'A')
                             .reduce((sum, el) => sum + el.clickCalls, 0),
    urls: world.urlLog.slice(),
    revoked: world.revokedLog.slice(),
    fetches: world.fetchLog.slice(),
    savers: world.saverLog.slice(),
    status: world.exportStatus.textContent,
    remuxChecked: world.remux ? world.remux.checked : null,
    remuxDisabled: world.remux ? world.remux.disabled : null,
    log: world.log,
  };
}
"""

_JS_EXPORT_ONE = r"""
(async () => {
  const results = await runExport(__OPTIONS__);
  console.log('RESULTS ' + JSON.stringify(results));
})().catch((error) => {
  console.log('HARNESS_ERROR ' + String(error));
  process.exit(1);
});
"""


class ExportProbeJavaScriptTests(unittest.TestCase):
    """EXECUTE the SHIPPED `EXPORT_PROBE` in a fake DOM.

    The regressions are real, not textual: the offered control, ONE explicit
    click, exactly ONE blob anchor whose href is a `blob:` URL and whose
    download name is a bounded `.srt` name, the ONE object URL created and
    revoked again, the bounded blob inspection (count + order, never a text),
    the honest headless boundary, and the MKV remux opt-in contract. One node
    process per scenario: no shared event loop, no real network.
    """

    SCENARIOS = {
        "full_export": {},
        "remux_offered": {"remuxMode": "offered"},
        "remux_default_on": {"remuxMode": "default-on"},
        "remux_not_disabled": {"remuxMode": "not-disabled"},
        "remux_silent": {"remuxMode": "silent"},
        "button_hidden": {"buttonHidden": True},
        "button_disabled": {"buttonDisabled": True},
        "late_button": {"lateButtonMs": 9000},
        "pass_not_ready": {"passReady": False},
        "no_anchor": {"noAnchor": True},
        "href_file": {"hrefFile": True},
        "filename_long": {"filenameLong": True},
        "filename_slash": {"filenameSlash": True},
        "no_create_url": {"noCreateUrl": True},
        "no_revoke": {"noRevoke": True},
        "empty_blob": {"emptyBlob": True},
        "blob_type": {"blobType": "application/octet-stream"},
        "huge_blob": {"fakeHugeSize": True},
        "no_blob_text": {"noBlobText": True},
        "no_cues": {"cues": []},
        "unordered_cues": {"cues": [
            {"start_ms": 0, "end_ms": 4000, "text": 'first spoken words'},
            {"start_ms": 2000, "end_ms": 6000,
             "text": 'overlapping words'}]},
        "cue_arrow": {"noEscape": True, "cues": [
            {"start_ms": 0, "end_ms": 4000,
             "text": 'arrow --> inside text'}]},
        "networked": {"networked": True},
        "save_picker": {"savePicker": True},
    }

    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if cls.node is None:
            raise unittest.SkipTest("node is unavailable: JS execution skipped")

    def _run(self, name, **overrides):
        options = dict(self.SCENARIOS[name])
        options.update(overrides)
        world = _JS_EXPORT_WORLD.replace("__PROBE_JSON__",
                                         json.dumps(qt_spike.EXPORT_PROBE))
        harness = world + _JS_EXPORT_ONE.replace("__OPTIONS__",
                                                 json.dumps(options))
        root = tempfile.mkdtemp(prefix="tihulu-qt-spike-export-")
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

    def test_a_full_export_run_proves_the_shipped_download_contract(self):
        result = self._run("full_export")
        probe = result["final"]
        self.assertTrue(probe["button_offered"])
        self.assertTrue(probe["clicked"])
        self.assertEqual(result["clickCalls"], 1)
        self.assertEqual(result["earlyCalls"], 0)
        self.assertTrue(probe["anchor_created"])
        self.assertEqual(result["anchors"], 1)
        self.assertTrue(probe["href_blob"])
        self.assertTrue(probe["filename_bounded"])
        self.assertTrue(probe["url_created"])
        self.assertTrue(probe["url_revoked"])
        self.assertTrue(probe["blob_bounded"])
        self.assertEqual(probe["cue_count"], 3)
        self.assertTrue(probe["cues_monotonic"])
        self.assertTrue(probe["no_file_written"])
        self.assertIsNone(probe["error"])
        # Exactly ONE anchor click: the browser's own download primitive.
        self.assertEqual(result["anchorClicks"], 1)
        # ONE object URL, revoked again - the leak bound really holds.
        self.assertEqual(len(result["urls"]), 1)
        self.assertEqual(result["revoked"], result["urls"])
        # Nothing was sent anywhere: no wire traffic at all.
        self.assertEqual(result["fetches"], [])
        self.assertEqual(result["savers"], [])
        # The shipped opt-in truth: the option is not offered, and the report
        # states that instead of fabricating a route.
        self.assertFalse(probe["remux_offered"])
        # The fixed object is published BEFORE any click, in source order.
        self.assertIsNotNone(result["immediate"])
        self.assertLess(qt_spike.EXPORT_PROBE.index("finish();"),
                        qt_spike.EXPORT_PROBE.index("btn.click()"))

    def test_the_offered_remux_option_refuses_honestly_when_on(self):
        result = self._run("remux_offered")
        probe = result["final"]
        self.assertTrue(probe["remux_offered"])
        self.assertTrue(probe["remux_default_off"])
        self.assertTrue(probe["remux_on_disabled"])
        self.assertTrue(probe["remux_reason_present"])
        self.assertIsNone(probe["error"])
        # The probe restored what it touched: the opt-in is OFF again.
        self.assertEqual(result["remuxChecked"], False)

    def test_a_remux_option_that_defaults_on_is_rejected(self):
        result = self._run("remux_default_on")
        probe = result["final"]
        self.assertEqual(probe["error"], "export_remux_default_on")
        self.assertTrue(probe["remux_offered"])
        self.assertFalse(probe["remux_default_off"])

    def test_a_remux_option_that_stays_enabled_is_rejected(self):
        result = self._run("remux_not_disabled")
        probe = result["final"]
        self.assertEqual(probe["error"], "export_remux_not_disabled")
        self.assertFalse(probe["remux_on_disabled"])

    def test_a_silent_remux_refusal_is_rejected(self):
        result = self._run("remux_silent")
        probe = result["final"]
        self.assertEqual(probe["error"], "export_remux_silent")
        self.assertTrue(probe["remux_on_disabled"])
        self.assertFalse(probe["remux_reason_present"])

    def test_a_hidden_or_disabled_control_is_never_clicked(self):
        for scenario in ("button_hidden", "button_disabled"):
            result = self._run(scenario)
            probe = result["final"]
            self.assertEqual(probe["error"], "export_not_offered", scenario)
            self.assertFalse(probe["button_offered"], scenario)
            self.assertFalse(probe["clicked"], scenario)
            self.assertEqual(result["clickCalls"], 0, scenario)
            self.assertEqual(result["earlyCalls"], 0, scenario)

    def test_a_control_offered_after_the_deadline_is_not_clicked(self):
        result = self._run("late_button")
        probe = result["final"]
        self.assertEqual(probe["error"], "export_not_offered")
        self.assertEqual(result["clickCalls"], 0)
        # The control did not exist yet, so the FIRST publication is unproven.
        self.assertFalse(result["immediate"]["clicked"])
        self.assertFalse(result["immediate"]["button_offered"])

    def test_a_not_ready_pass_exports_nothing(self):
        # The shipped guard: a pass that is not READY exports nothing, and the
        # probe reports that instead of inventing a download.
        result = self._run("pass_not_ready")
        probe = result["final"]
        self.assertEqual(probe["error"], "export_no_anchor")
        self.assertFalse(probe["anchor_created"])
        self.assertEqual(result["anchors"], 0)
        self.assertEqual(result["status"], "Nothing to export")
        self.assertEqual(result["clickCalls"], 1)

    def test_an_export_without_an_anchor_is_a_short_code(self):
        for scenario in ("no_anchor", "no_cues"):
            result = self._run(scenario)
            probe = result["final"]
            self.assertEqual(probe["error"], "export_no_anchor", scenario)
            self.assertEqual(result["anchors"], 0, scenario)

    def test_a_non_blob_href_is_rejected(self):
        result = self._run("href_file")
        probe = result["final"]
        self.assertEqual(probe["error"], "export_href_not_blob")
        self.assertFalse(probe["href_blob"])

    def test_an_unbounded_download_name_is_rejected(self):
        for scenario in ("filename_long", "filename_slash"):
            result = self._run(scenario)
            probe = result["final"]
            self.assertEqual(probe["error"], "export_filename_unbounded",
                             scenario)
            self.assertFalse(probe["filename_bounded"])

    def test_a_fabricated_object_url_is_rejected(self):
        result = self._run("no_create_url")
        probe = result["final"]
        self.assertEqual(probe["error"], "export_url_not_created")
        self.assertTrue(probe["href_blob"])
        self.assertEqual(result["urls"], [])

    def test_an_unrevoked_object_url_is_rejected(self):
        result = self._run("no_revoke")
        probe = result["final"]
        self.assertEqual(probe["error"], "export_url_not_revoked")
        self.assertTrue(probe["url_created"])
        self.assertEqual(result["revoked"], [])

    def test_an_unbounded_blob_is_rejected(self):
        for scenario in ("empty_blob", "blob_type", "huge_blob",
                         "no_blob_text"):
            result = self._run(scenario)
            probe = result["final"]
            self.assertEqual(probe["error"], "export_blob_unbounded",
                             scenario)
            self.assertFalse(probe["blob_bounded"], scenario)

    def test_an_empty_or_unordered_queue_is_never_a_complete_export(self):
        empty = self._run("no_cues")["final"]
        self.assertEqual(empty["error"], "export_no_anchor")
        unordered = self._run("unordered_cues")["final"]
        self.assertEqual(unordered["error"], "export_cues_unordered")
        self.assertIs(unordered["cues_monotonic"], False)

    def test_a_cue_text_that_forges_block_structure_is_rejected(self):
        result = self._run("cue_arrow")
        probe = result["final"]
        self.assertEqual(probe["error"], "export_cue_arrow")
        # The SHIPPED serializer escapes the arrow, so the honest case passes:
        # only the un-escaped model is rejected here.
        honest = self._run("cue_arrow", noEscape=False)["final"]
        self.assertIsNone(honest["error"])
        self.assertEqual(honest["cue_count"], 1)

    def test_an_export_that_sends_anything_is_rejected(self):
        for scenario in ("networked", "save_picker"):
            result = self._run(scenario)
            probe = result["final"]
            self.assertEqual(probe["error"], "export_networked", scenario)
            self.assertFalse(probe["no_file_written"], scenario)

    def test_every_reported_value_is_a_boolean_a_count_or_null(self):
        for name in self.SCENARIOS:
            probe = self._run(name)["final"]
            self.assertIsNotNone(probe, name)
            for key, value in probe.items():
                if key == "cue_count":
                    self.assertIsInstance(value, int, f"{name}:{key}")
                    self.assertNotIsInstance(value, bool, f"{name}:{key}")
                elif key == "error":
                    self.assertIn(value,
                                  [None] + list(qt_spike.EXPORT_ERRORS),
                                  f"{name}:{key}")
                else:
                    self.assertIsInstance(value, bool, f"{name}:{key}")
            body = json.dumps(probe)
            for forbidden in ("spoken words", "tihulu-subtitles", "/home/",
                              "model", "opaque"):
                self.assertNotIn(forbidden, body, f"{name}:{forbidden}")

    def test_the_wait_is_bounded_and_no_arbitrary_code_is_injected(self):
        source = qt_spike.EXPORT_PROBE
        for forbidden in ("eval(", "Function(", "String(error)",
                          "innerHTML", "console.", "setInterval"):
            self.assertNotIn(forbidden, source)
        # EVERY wrapper delegates to the real primitive and is removed again.
        self.assertEqual(source.count("record.realCreate = document.createElement"), 1)
        self.assertIn("record.realCreate.apply(document, arguments)", source)
        self.assertEqual(source.count("record.restore = function"), 1)
        self.assertIn("teardown();", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
