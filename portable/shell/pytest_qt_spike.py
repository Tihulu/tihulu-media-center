#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for the OPTIONAL whole-file captions pre-pass spike phase.

NOT runtime tests. Pure unit tests only, hermetic by construction:
* the FIXED constants, the nested report contract, the strict application of
  a probe payload and the success gate are exercised directly;
* the SHIPPED `_run_window` phase machine is executed against the stub Qt
  surface of `test_qt_spike.py` (imported, never copied) with ONE page
  subclass that answers the FIXED whole-file sampler: no QApplication, no
  window, no host, no model, no home directory, no display, no network;
* the SHIPPED `FULLFILE_PROBE` JavaScript is EXECUTED verbatim in ONE node
  process per scenario against a fake DOM with a virtual clock and a
  scripted pass state machine, exactly like the shipped media/native probes
  are exercised in `test_qt_spike.py`. A Qt failure fails the test: nothing
  here is skipped to make a phase look green.

The runtime spike (the REAL Qt run over the shipped Linux fixture with the
operator's explicit inference config) is run by the coordinator; this module
never claims a runtime fact.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SHELL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SHELL_DIR))

import qt_spike  # noqa: E402
import test_qt_spike as spike_tests  # noqa: E402  (the shipped stub surface)

TEST_ORIGIN = spike_tests.TEST_ORIGIN
PROBE_RESULT = spike_tests.PROBE_RESULT
NATIVE_READY_RESULT = spike_tests.NATIVE_READY_RESULT

# The FIXED whole-file pre-pass sampler answer for a complete run: every
# fact proven, ONE bounded count, no error - exactly the shape the shipped
# probe publishes.
FULLFILE_READY_RESULT = json.dumps({
    "no_auto": True, "clicked": True, "analysis_seen": True,
    "transport_stop_clicked": True, "cancelled": True, "reaped": True,
    "stopped_at_origin": True, "restarted": True, "ready": True,
    "cpu_real": True, "cues_full": True, "cue_count": 12,
    "timestamps_monotonic": True, "playback_enabled": True, "error": None})
FULLFILE_ERROR_RESULT = json.dumps({
    "no_auto": True, "clicked": True, "analysis_seen": True,
    "transport_stop_clicked": True, "cancelled": False, "reaped": False,
    "stopped_at_origin": True, "restarted": False, "ready": False,
    "cpu_real": False, "cues_full": False, "cue_count": 0,
    "timestamps_monotonic": False, "playback_enabled": False,
    "error": "fullfile_ready_timeout"})


class _FullFileStubPage(spike_tests._StubPage):
    """The shipped stub page, plus the FIXED whole-file sampler answers.

    Only the two whole-file constants are added: every other script keeps
    the shipped stub behaviour, so an unrequested phase can never be
    simulated into existence here.
    """

    def runJavaScript(self, script, callback=None):
        if script == qt_spike.FULLFILE_PROBE:
            # The FIXED pre-pass probe: started ONCE by the shipped phase
            # machine and only when the flag asked for it.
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


class FullFilePhaseTests(unittest.TestCase):
    """Execute the SHIPPED `_run_window` phase machine with the stubs.

    The order is one-way and explicit: media probe -> whole-file pre-pass ->
    native inference -> one-shot denial probes, and the pre-pass exists only
    with its own explicit flag. No Qt, host, model, home or network.
    """

    def _bridge_for(self, media_samples, fullfile_samples, native_samples):
        bridge = spike_tests._StubBridge()
        bridge.probe_samples = [None] + list(media_samples)
        bridge.fullfile_samples = [None] + list(fullfile_samples)
        bridge.inference_samples = [None] + list(native_samples)
        bridge.fullfile_started = False
        bridge.fullfile_reads = 0
        return bridge

    def _run(self, bridge, **kwargs):
        import types
        profile = spike_tests._StubProfile(bridge)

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
            QWebEnginePage=_FullFileStubPage,
            QWebEngineUrlRequestInterceptor=_InterceptorBase,
        )
        view = spike_tests._StubView(bridge)
        fake_widgets = types.SimpleNamespace(QWebEngineView=lambda: view)
        app = spike_tests._StubApp(bridge)
        args = spike_tests.make_args(smoke=True, smoke_inference=True,
                                     **kwargs)
        root = tempfile.mkdtemp()
        try:
            with patch.object(qt_spike, "_qt_test_import",
                              return_value=None):
                return qt_spike._run_window(spike_tests._fake_core(bridge),
                                            fake_webengine, fake_widgets, app,
                                            args, TEST_ORIGIN, root)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_the_prepass_runs_between_media_and_the_native_phase(self):
        bridge = self._bridge_for([PROBE_RESULT],
                                  [FULLFILE_READY_RESULT],
                                  [NATIVE_READY_RESULT, NATIVE_READY_RESULT])
        report = self._run(bridge, smoke_fullfile=True)
        order = bridge.order
        self.assertIn("fullfile", order)
        self.assertEqual(order.count("fullfile"), 1,
                         "the pre-pass probe was started exactly once")
        self.assertLess(order.index("fullfile"), order.index("inference"),
                        "the pre-pass runs BEFORE the native phase")
        self.assertLess(order.index("fullfile"), order.index("nav-probe"),
                        "the denial probes never run before it is over")
        # The flat report stays exactly as frozen; the pre-pass facts ride in
        # ONE nested object with its own fixed key set.
        self.assertEqual(set(report), set(qt_spike.REPORT_KEYS) | {"fullfile"})
        self.assertEqual(set(report["fullfile"]),
                         set(qt_spike.FULLFILE_REPORT_KEYS))
        self.assertTrue(report["fullfile"]["ready"])
        self.assertEqual(report["fullfile"]["cue_count"], 12)
        self.assertIsNone(report["fullfile"]["error"])
        # The existing native facts still hold beside the new phase.
        self.assertTrue(report["asr_ready"] and report["translated_ready"])
        self.assertTrue(report["navigation_denied"] and report["network_denied"])
        self.assertIn(qt_spike.FULLFILE_READ, bridge.sampled_scripts)

    def test_no_prepass_phase_without_the_explicit_flag(self):
        bridge = self._bridge_for([PROBE_RESULT], [FULLFILE_READY_RESULT],
                                  [NATIVE_READY_RESULT])
        report = self._run(bridge)
        self.assertNotIn("fullfile", bridge.order)
        self.assertFalse(bridge.fullfile_started)
        self.assertNotIn("fullfile", report)
        self.assertEqual(set(report), set(qt_spike.REPORT_KEYS))
        self.assertTrue(report["asr_ready"] and report["translated_ready"])

    def test_a_short_prepass_error_still_reaches_the_native_phase(self):
        bridge = self._bridge_for([PROBE_RESULT], [FULLFILE_ERROR_RESULT],
                                  [NATIVE_READY_RESULT])
        report = self._run(bridge, smoke_fullfile=True)
        self.assertEqual(bridge.order.count("fullfile"), 1)
        self.assertEqual(report["fullfile"]["error"],
                         "fullfile_ready_timeout")
        self.assertFalse(report["fullfile"]["ready"])
        # A failed pre-pass phase never blocks the native phase or the
        # denial probes: the run continues, and the report keeps the code.
        self.assertLess(bridge.order.index("fullfile"),
                        bridge.order.index("inference"))
        self.assertIn("nav-probe", bridge.order)
        self.assertTrue(report["navigation_denied"])

    def test_the_deadline_sums_only_the_explicit_budgets(self):
        bridge = self._bridge_for([PROBE_RESULT], [FULLFILE_READY_RESULT],
                                  [NATIVE_READY_RESULT])
        self._run(bridge, smoke_fullfile=True)
        _sampler, deadline = bridge.classify()
        expected = int(round((qt_spike.SMOKE_BUDGET_S
                             + qt_spike.FULLFILE_BUDGET_S
                             + qt_spike.INFERENCE_BUDGET_S) * 1000))
        self.assertEqual(deadline.interval, expected)
        self.assertTrue(deadline.single_shot)
        # The baseline (no flag) keeps its own bound untouched.
        baseline = spike_tests._StubBridge()
        baseline.probe_samples = [None, PROBE_RESULT]
        baseline.inference_samples = [None, NATIVE_READY_RESULT]
        spike_tests._run_window_with_stubs(baseline, smoke_inference=True)
        _s, baseline_deadline = baseline.classify()
        self.assertEqual(baseline_deadline.interval,
                         int(round(qt_spike.INFERENCE_BUDGET_S * 1000)))


class FullFileReportContractTests(unittest.TestCase):
    """The nested report contract, without any Qt, node or browser."""

    def test_the_nested_key_set_is_fixed_and_starts_unproven(self):
        report = qt_spike._initial_fullfile_report()
        self.assertEqual(set(report), set(qt_spike.FULLFILE_REPORT_KEYS))
        for key, value in report.items():
            if key == "cue_count":
                self.assertEqual(value, 0)
            elif key == "error":
                self.assertIsNone(value)
            else:
                self.assertIs(value, False,
                              "an unproven fact can never start true")

    def test_apply_fullfile_applies_only_fixed_facts(self):
        target = qt_spike._initial_fullfile_report()
        qt_spike._apply_fullfile(target, FULLFILE_READY_RESULT)
        for key in qt_spike.FULLFILE_REPORT_KEYS:
            if key in ("error", "cue_count"):
                continue
            self.assertIs(target[key], True, key)
        self.assertEqual(target["cue_count"], 12)

    def test_apply_fullfile_bounds_every_field(self):
        target = qt_spike._initial_fullfile_report()
        hostiles = (
            '{"no_auto":"yes","clicked":1,"cue_count":"many",'
            ' "error":"a raw /private/model/path never passes"}',
            '{"no_auto":true,"cue_count":99999,"error":"fullfile_failed",'
            ' "unknown_fact":true}',
            '{"no_auto":{"nested":true},"ready":[],"error":42}',
        )
        for payload in hostiles:
            qt_spike._apply_fullfile(target, payload)
        # Nothing hostile survived: booleans stayed False, the count bounded.
        self.assertIs(target["no_auto"], False)
        self.assertIs(target["ready"], False)
        self.assertEqual(target["cue_count"], 0)
        self.assertIsNone(target["error"])
        # A payload that is not JSON, or not an object, changes nothing.
        for broken in ("", "not json", "[]", "42", "null"):
            qt_spike._apply_fullfile(target, broken)

    def test_the_gate_demands_every_nested_fact(self):
        complete = {
            "loaded": True, "play": True, "seek": True, "paused": True,
            "closed_owned_host": True, "navigation_denied": True,
            "network_denied": True, "asr_ready": True,
            "translated_ready": True, "identity_ok": True,
            "overlays_cleared": True, "asr_stopped": True,
            "inference_error": None, "stop_analysis_disabled": True,
            "stop_translation_disabled": True, "seek_clicked": True,
            "seek_cleared": True, "seek_translated": True,
            "seek_identity_ok": True, "seek_error": None,
            "appearance_open_clicked": True, "appearance_changed": True,
            "appearance_cancel_clicked": True, "appearance_restored": True,
            "appearance_identity_ok": True, "appearance_error": None,
            "audio_slider_changed": True, "audio_mute_toggled": True,
            "audio_level_retained": True, "audio_restored": True,
            "audio_identity_pause_ok": True, "audio_error": None,
            "transport_stop_clicked": True, "transport_stopped": True,
            "transport_stopped_at_origin": True,
            "transport_status_stopped": True,
            "transport_overlays_cleared": True,
            "transport_asr_restart_ready": True, "transport_analysis_idle": True,
            "transport_stop_error": None, "translation_stop_clicked": True,
            "translation_stopped": True,
            "translation_stop_analysis_enabled": True,
            "translation_stop_translation_disabled": True,
            "translation_restart_clicked": True, "translation_restarted": True,
            "translation_restart_error": None, "eof_seek_clicked": True,
            "eof_reached": True, "eof_overlays_cleared": True,
            "eof_identity_ok": True, "eof_controller_eof": True,
            "eof_error": None, "eof_html_ended": True,
            "eof_after_end_snapshot": True, "eof_asr_control_match": True,
            "eof_translation_identity_null": True, "eof_sections_enabled": True,
            "recovery_seek_clicked": True, "recovery_cleared": True,
            "recovery_captions": True, "recovery_identity_ok": True,
            "recovery_paused": True, "recovery_error": None}
        fullfile = qt_spike._initial_fullfile_report()
        for key in fullfile:
            if key not in ("error", "cue_count"):
                fullfile[key] = True
        fullfile["cue_count"] = 12
        report = dict(complete, fullfile=fullfile)
        self.assertTrue(qt_spike._required(report, inference=True,
                                           fullfile=True))
        # Without the explicit flag the nested report is simply not required:
        # the native gate alone decides, exactly as before.
        self.assertTrue(qt_spike._required(report, inference=True))
        # Without the native phase the baseline gate decides, exactly as it
        # always did: the pre-pass facts never move the baseline.
        self.assertEqual(qt_spike._required(report, fullfile=True),
                         qt_spike._required(report))
        for key in qt_spike.FULLFILE_REPORT_KEYS:
            if key in ("error", "cue_count"):
                continue
            self.assertFalse(
                qt_spike._required(dict(report, fullfile=dict(
                    fullfile, **{key: False})), inference=True, fullfile=True),
                key)
        for error in ("fullfile_failed", None):
            variant = dict(report, fullfile=dict(fullfile, error=error))
            self.assertEqual(qt_spike._required(variant, inference=True,
                                                fullfile=True),
                             error is None, error)
        self.assertFalse(qt_spike._required(
            dict(report, fullfile=dict(fullfile, cue_count=0)),
            inference=True, fullfile=True))

    def test_the_baseline_gate_is_untouched(self):
        baseline = {key: True for key in
                    ("loaded", "play", "seek", "paused", "closed_owned_host",
                     "navigation_denied", "network_denied")}
        self.assertTrue(qt_spike._required(baseline))
        self.assertTrue(qt_spike._required(baseline, fullfile=False))
        self.assertFalse(qt_spike._required(dict(baseline, play=False)))


class FullFileArgvTests(unittest.TestCase):
    """The explicit flag and its fail-closed requirement."""

    def _args(self, **overrides):
        return spike_tests.make_args(**overrides)

    def test_the_flag_requires_the_explicit_native_path(self):
        valid = {"model": "m", "backend": "whisper-cpp", "device": "cpu",
                 "translation_python": "p", "package_dir": "d",
                 "source": "en", "target": "tr"}
        args = self._args(smoke=True, smoke_inference=True)
        args.smoke_fullfile = True
        args.inference_config = "operator-config.json"
        with patch.object(qt_spike, "load_inference_config",
                          return_value=(valid, None)):
            self.assertIsNone(qt_spike.validate_args(args))
            args.smoke_inference = False
            args.inference_config = None
            self.assertEqual(qt_spike.validate_args(args),
                             "fullfile_needs_inference")

    def test_the_flag_is_absent_by_default(self):
        args = spike_tests.make_args()
        self.assertFalse(getattr(args, "smoke_fullfile", False))


class FullFileProbeConstantTests(unittest.TestCase):
    """The FIXED probe constant: a constant, bounded, code-only."""

    def test_the_probe_is_a_fixed_constant_with_the_shipped_controls(self):
        source = qt_spike.FULLFILE_PROBE
        for anchor in ("document.getElementById('fullfile-btn')",
                       "document.getElementById('stop-btn')",
                       "document.getElementById('play-pause-btn')",
                       "'/api/analysis/fullfile'",
                       "fullfileBtn.click()",
                       "stopBtn.click()",
                       "'Full-file SRT'",
                       "'Stopped'"):
            self.assertIn(anchor, source)
        # No arbitrary code execution, no storage, no console, no timers
        # other than the bounded waits.
        for forbidden in ("eval(", "Function(", "localStorage",
                          "sessionStorage", "XMLHttpRequest", "import("):
            self.assertNotIn(forbidden, source)
        # Exactly ONE request site, to the one fixed path.
        self.assertEqual(source.count("fetch("), 1)
        self.assertEqual(source.count("'/api/analysis/fullfile'"), 1)

    def test_the_probe_never_reads_a_cue_text_or_an_identity_value(self):
        source = qt_spike.FULLFILE_PROBE
        self.assertNotIn("cue.text", source)
        self.assertNotIn("identity.media", source)
        # The published object carries booleans and ONE bounded count only.
        self.assertIn("cue_count", source)

    def test_the_page_deadline_matches_the_python_budgets(self):
        source = qt_spike.FULLFILE_PROBE
        for bound in (qt_spike.FULLFILE_SNAPSHOT_TIMEOUT_MS,
                      qt_spike.FULLFILE_ANALYZE_TIMEOUT_MS,
                      qt_spike.FULLFILE_STOP_TIMEOUT_MS,
                      qt_spike.FULLFILE_READY_TIMEOUT_MS,
                      qt_spike.FULLFILE_PLAYBACK_TIMEOUT_MS,
                      qt_spike.FULLFILE_PROBE_TIMEOUT_MS):
            self.assertIn(str(bound), source,
                          f"{bound} must appear in the FIXED probe")
        # The steps run sequentially, so the page deadline covers the sum of
        # every step cap plus a small margin - never a partial walk.
        steps = (qt_spike.FULLFILE_SNAPSHOT_TIMEOUT_MS
                 + qt_spike.FULLFILE_ANALYZE_TIMEOUT_MS
                 + qt_spike.FULLFILE_STOP_TIMEOUT_MS
                 + qt_spike.FULLFILE_READY_TIMEOUT_MS
                 + qt_spike.FULLFILE_PLAYBACK_TIMEOUT_MS)
        self.assertGreaterEqual(qt_spike.FULLFILE_PROBE_TIMEOUT_MS, steps)
        self.assertLessEqual(qt_spike.FULLFILE_PROBE_TIMEOUT_MS,
                             steps + 10000)
        # The window budget covers the page deadline: the window can never
        # close before the probe has written its own verdict.
        self.assertGreaterEqual(qt_spike.FULLFILE_BUDGET_S * 1000,
                                qt_spike.FULLFILE_PROBE_TIMEOUT_MS + 5000)
        # Every reported code is allowlisted, and the list has no duplicates.
        self.assertEqual(len(set(qt_spike.FULLFILE_ERRORS)),
                         len(qt_spike.FULLFILE_ERRORS))
        for code in qt_spike.FULLFILE_ERRORS:
            self.assertRegex(code, r"^[a-z][a-z0-9_]{0,39}$")


# --- the FIXED whole-file probe, EXECUTED verbatim in a fake DOM -----------
#
# The fake world mirrors only what the shipped probe touches: the three
# shipped controls, the two status surfaces, the video element's paused /
# currentTime / duration, and ONE same-origin endpoint whose answers follow
# the scripted pass state machine. The virtual clock makes the bounded waits
# finish without real time: every step advances by the probe's own POLL_MS.
_JS_WORLD = r"""
var __clock = 0;
var __timers = [];
function setTimeout(fn, ms) {
  __timers.push({at: __clock + ms, fn: fn});
  return __timers.length;
}
function clearTimeout(id) {
  if (id && __timers[id - 1]) { __timers[id - 1] = null; }
}
function __advance(ms) {
  __clock += ms;
  var due = __timers.filter(function (t) { return t && t.at <= __clock; });
  for (var i = 0; i < due.length; i++) {
    var index = __timers.indexOf(due[i]);
    if (index >= 0) { __timers[index] = null; }
    due[i].fn();
  }
}
var __state = {
  pass: 'idle',                 // idle | analyzing | ready | error | cancelled
  polls: 0, startPosts: 0, stopPosts: 0, gets: 0, posts: 0,
  inFlight: 0, maxInFlight: 0,
  calls: []
};
function __snapshot() {
  var analyzing = __state.pass === 'analyzing';
  var ready = __state.pass === 'ready';
  var cancelled = __state.pass === 'cancelled';
  var body = {
    ok: true,
    enabled: analyzing,
    status: __state.pass,
    error: __state.pass === 'error' ? 'worker_spawn_failed' : null,
    identity: __OPTIONS__.identityBad ? {media: '1', epoch: '2'} : {
      media: '18446744073709551615', epoch: '7',
      revision: '3', generation: '2'},
    coverage: {start_ms: '0',
               end_ms: String(__OPTIONS__.shortCoverage ? 5000 : 36000)},
    cues: [],
    eof: ready, cancelled: cancelled
  };
  if (ready) {
    var count = __OPTIONS__.noCues ? 0 : 9;
    var cues = [];
    for (var i = 0; i < count; i++) {
      var start = __OPTIONS__.unorderedCues && i === 3 ? 1000 : i * 3000;
      cues.push({start_ms: String(start), end_ms: String(start + 2400),
                 text: 'never read by the probe'});
    }
    body.cues = cues;
    if (__OPTIONS__.shortCoverage) { body.cues = cues.slice(0, 1); }
  }
  return body;
}
function fetch(url, init) {
  init = init || {};
  var headers = (init && init.headers) || {};
  __state.calls.push({method: init.method || 'GET', path: url,
                      header: headers['X-Tihulu-Client'],
                      body: init.body || null});
  __state.posts += (init.method === 'POST') ? 1 : 0;
  if (init.method === 'POST') {
    var command = JSON.parse(init.body || '{}').command;
    if (command === 'fullfile_start') {
      __state.startPosts += 1;
      if (__OPTIONS__.startRejected) {
        __state.pass = 'error';
      } else {
        __state.pass = 'analyzing';
        __state.polls = 0;
      }
    } else if (command === 'fullfile_stop') {
      __state.stopPosts += 1;
      if (!__OPTIONS__.cancelIgnored) { __state.pass = 'cancelled'; }
    }
    return Promise.resolve({ok: true, status: 200,
      json: function () { return Promise.resolve(__snapshot()); }});
  }
  __state.gets += 1;
  __state.inFlight += 1;
  __state.maxInFlight = Math.max(__state.maxInFlight, __state.inFlight);
  var body = __snapshot();
  // A restart completes after the scripted number of complete polls.
  if (__state.pass === 'analyzing' && __state.startPosts >= 2) {
    __state.polls += 1;
    if (__state.polls >= __OPTIONS__.readyAfterPolls) {
      __state.pass = 'ready';
      body = __snapshot();
    }
  }
  return Promise.resolve({ok: true, status: 200,
    json: function () {
      return Promise.resolve(body).then(function (value) {
        __state.inFlight -= 1;
        return value;
      });
    }});
}
var video = {paused: true, currentTime: 12, duration: 36, ended: false};
function __stopButtonHandler() {
  // The EXISTING transport Stop transaction, as the shipped app performs it:
  // pause, rewind, the Stopped status, and the bounded full-file cancel
  // through its OWN POST - the control is re-offered when that lands.
  video.paused = true;
  video.currentTime = 0;
  if (!__OPTIONS__.stopStatusStuck) {
    elements['playback-status'].textContent = 'Stopped';
  }
  if (__state.pass === 'analyzing') {
    fetch('/api/analysis', {method: 'POST',
      headers: {'X-Tihulu-Client': '1',
                'Content-Type': 'application/json'},
      body: JSON.stringify({command: 'fullfile_stop'})})
      .then(function (response) { return response.json(); })
      .then(function () {
        if (__OPTIONS__.cancelIgnored) { return; }
        __state.pass = 'cancelled';
        if (!__OPTIONS__.cancelKeepsLabel) {
          elements['fullfile-btn'].textContent = 'Full-file SRT';
        }
      });
  }
}
var elements = {
  'video-player': video,
  'fullfile-btn': {
    hidden: !!__OPTIONS__.buttonHidden,
    disabled: !!__OPTIONS__.buttonDisabled,
    textContent: __OPTIONS__.passRunningAtStart ? 'Cancel' : 'Full-file SRT',
    click: function () {
      if (this.textContent === 'Cancel') {
        __state.pass = __OPTIONS__.cancelIgnored ? 'analyzing' : 'cancelled';
        if (!__OPTIONS__.cancelKeepsLabel) {
          this.textContent = 'Full-file SRT';
        }
        return;
      }
      fetch('/api/analysis', {method: 'POST',
        headers: {'X-Tihulu-Client': '1',
                  'Content-Type': 'application/json'},
        body: JSON.stringify({command: 'fullfile_start'})});
      this.textContent = 'Cancel';
    }
  },
  'stop-btn': {hidden: !!__OPTIONS__.stopMissing, disabled: false,
               textContent: 'Stop', click: __stopButtonHandler},
  'play-pause-btn': {
    hidden: false, disabled: false, textContent: 'Play',
    click: function () {
      if (video.paused) {
        if (__OPTIONS__.playBlocked) { return; }   // the browser refused it
        video.paused = false;
        elements['playback-status'].textContent = 'Playing';
      } else {
        video.paused = true;
        elements['playback-status'].textContent = 'Paused';
      }
    }
  },
  'playback-status': {hidden: false, disabled: false, textContent: 'Paused'},
  'caption-overlay': {hidden: false, disabled: false, textContent: ''},
  'fullfile-status': {hidden: false, disabled: false, textContent: ''}
};
var document = {
  getElementById: function (id) {
    return Object.prototype.hasOwnProperty.call(elements, id)
           ? elements[id] : null;
  }
};
var window = {};
// The shipped probe keeps ONE outstanding request at most through its own
// `fetch_inflight` guard; the world records the transport-side concurrency as
// an observation (never an assertion target, because the probe's own chain
// settles one microtask later than its request).
if (__OPTIONS__.passRunningAtStart) {
  // The AUTO regression: a pass exists before any user click.
  __state.pass = 'analyzing';
}
function __flush() {
  var turns = 0;
  return (async function () {
    for (var i = 0; i < 64; i++) { await Promise.resolve(); }
  })();
}
function __allFacts(probe) {
  return probe && probe.error === null && probe.no_auto && probe.clicked &&
         probe.analysis_seen && probe.transport_stop_clicked &&
         probe.cancelled && probe.reaped && probe.stopped_at_origin &&
         probe.restarted && probe.ready && probe.cpu_real && probe.cues_full &&
         probe.cue_count > 0 && probe.timestamps_monotonic &&
         probe.playback_enabled;
}
async function runFullFileProbe(options) {
  eval(__PROBE__);
  var steps = 0;
  while (steps < 700) {                 // bounded: 700 * 500 ms virtual
    await __flush();
    var probe = window.__tihuluFullfileProbe;
    if (probe && (probe.error !== null || __allFacts(probe))) { break; }
    __advance(500);
    steps += 1;
  }
  await __flush();
  return {final: window.__tihuluFullfileProbe || null,
          state: {gets: __state.gets, posts: __state.posts,
                  startPosts: __state.startPosts,
                  stopPosts: __state.stopPosts,
                  maxInFlight: __state.maxInFlight},
          calls: __state.calls, ticks: steps};
}
"""


class FullFileProbeJavaScriptTests(unittest.TestCase):
    """EXECUTE the SHIPPED `FULLFILE_PROBE` in the fake DOM.

    The regressions are real, not textual: the frozen legacy ORDER (no pass
    before the click, the transport Stop cancelling and reaping it, an
    explicit restart completing on the real host response, then playback),
    the bounded Cancel, the NO-AUTO contract, the strict cue facts and the
    code-only report. One node process per scenario.
    """

    SCENARIOS = {
        "full_prepass_run": {},
        "no_auto_violation": {"passRunningAtStart": True},
        "cancel_ignored": {"cancelIgnored": True},
        "cancel_keeps_label": {"cancelKeepsLabel": True},
        "stop_status_stuck": {"stopStatusStuck": True},
        "button_hidden": {"buttonHidden": True},
        "button_disabled": {"buttonDisabled": True},
        "stop_missing": {"stopMissing": True},
        "start_rejected": {"startRejected": True},
        "ready_timeout": {"readyAfterPolls": 100000},
        "no_cues": {"noCues": True},
        "short_coverage": {"shortCoverage": True},
        "unordered_cues": {"unorderedCues": True},
        "identity_bad": {"identityBad": True},
        "play_blocked": {"playBlocked": True},
    }

    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        if cls.node is None:
            raise unittest.SkipTest("node is unavailable: JS execution skipped")

    def _run(self, name, **overrides):
        options = dict(self.SCENARIOS[name])
        options.setdefault("readyAfterPolls", 4)
        options.update(overrides)
        world = _JS_WORLD.replace("__OPTIONS__", json.dumps(options))
        harness = world.replace("__PROBE__", json.dumps(qt_spike.FULLFILE_PROBE))
        harness += ("(async () => { const r = await runFullFileProbe(%s); "
                    "console.log('RESULTS ' + JSON.stringify(r)); })()"
                    ".catch((error) => { "
                    "console.log('ERR ' + String(error)); "
                    "process.exit(1); });" % json.dumps(options))
        root = tempfile.mkdtemp(prefix="tihulu-qt-spike-fullfile-")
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

    def test_a_full_prepass_run_completes_in_the_frozen_order(self):
        result = self._run("full_prepass_run")
        probe = result["final"]
        for key in qt_spike.FULLFILE_REPORT_KEYS:
            if key in ("error", "cue_count"):
                continue
            self.assertIs(probe[key], True, key)
        self.assertIsNone(probe["error"])
        self.assertGreater(probe["cue_count"], 0)
        # One explicit start, one explicit stop, one explicit restart.
        self.assertEqual(result["state"]["startPosts"], 2)
        self.assertEqual(result["state"]["stopPosts"], 1)
        # The reads went to the separate route with the client header only,
        # and the two POST bodies are exactly the documented commands.
        posts = [call for call in result["calls"] if call["method"] == "POST"]
        self.assertEqual([call["body"] for call in posts],
                         ['{"command":"fullfile_start"}',
                          '{"command":"fullfile_stop"}',
                          '{"command":"fullfile_start"}'])
        for call in result["calls"]:
            self.assertEqual(call["path"],
                             "/api/analysis" if call["method"] == "POST"
                             else "/api/analysis/fullfile")
            self.assertEqual(call["header"], "1")

    def test_nothing_starts_a_pass_implicitly(self):
        result = self._run("no_auto_violation")
        probe = result["final"]
        self.assertIs(probe["no_auto"], False)
        self.assertEqual(probe["error"], "fullfile_auto_started")
        self.assertIs(probe["clicked"], False)
        self.assertEqual(result["state"]["startPosts"], 0,
                         "the probe itself posts nothing when the pass exists")

    def test_a_cancel_the_host_ignores_is_a_short_code(self):
        result = self._run("cancel_ignored")
        probe = result["final"]
        self.assertIs(probe["cancelled"], False)
        self.assertEqual(probe["error"], "fullfile_cancel_failed")

    def test_a_cancel_without_the_reaped_control_is_rejected(self):
        result = self._run("cancel_keeps_label")
        probe = result["final"]
        self.assertIs(probe["cancelled"], True)
        self.assertIs(probe["reaped"], False)
        self.assertEqual(probe["error"], "fullfile_not_reaped")

    def test_the_transport_stop_must_really_read_Stopped(self):
        result = self._run("stop_status_stuck")
        probe = result["final"]
        self.assertEqual(probe["error"], "fullfile_stop_status")

    def test_a_hidden_or_disabled_control_is_never_clicked(self):
        for scenario in ("button_hidden", "button_disabled"):
            result = self._run(scenario)
            probe = result["final"]
            self.assertEqual(probe["error"], "fullfile_not_offered", scenario)
            self.assertEqual(result["state"]["startPosts"], 0, scenario)
        # A missing transport Stop is its own short code, AFTER the explicit
        # start really happened: the phase never hides behind a generic one.
        result = self._run("stop_missing")
        self.assertEqual(result["final"]["error"], "fullfile_stop_missing")
        self.assertEqual(result["state"]["startPosts"], 1)

    def test_a_host_refused_start_is_a_short_code(self):
        result = self._run("start_rejected")
        probe = result["final"]
        self.assertEqual(probe["error"], "fullfile_start_rejected")

    def test_an_unfinished_pass_is_a_timeout_code(self):
        result = self._run("ready_timeout")
        probe = result["final"]
        self.assertEqual(probe["error"], "fullfile_ready_timeout")
        self.assertIs(probe["ready"], False)

    def test_an_empty_or_short_queue_is_never_a_complete_pass(self):
        empty = self._run("no_cues")["final"]
        self.assertEqual(empty["error"], "fullfile_no_cues")
        short = self._run("short_coverage")["final"]
        self.assertEqual(short["error"], "fullfile_coverage_short")

    def test_unordered_real_timestamps_are_rejected(self):
        result = self._run("unordered_cues")
        probe = result["final"]
        self.assertIs(probe["ready"], True)
        self.assertIs(probe["timestamps_monotonic"], False)
        self.assertEqual(probe["error"], "fullfile_timestamps_unordered")

    def test_a_non_canonical_identity_is_rejected(self):
        result = self._run("identity_bad")
        probe = result["final"]
        self.assertIs(probe["cpu_real"], False)
        self.assertEqual(probe["error"], "fullfile_identity_invalid")

    def test_playback_must_really_start_after_the_complete_pass(self):
        result = self._run("play_blocked")
        probe = result["final"]
        self.assertIs(probe["ready"], True)
        self.assertIs(probe["cues_full"], True)
        self.assertIs(probe["playback_enabled"], False)
        self.assertEqual(probe["error"], "fullfile_playback_blocked")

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
                                  [None] + list(qt_spike.FULLFILE_ERRORS),
                                  f"{name}:{key}")
                else:
                    self.assertIsInstance(value, bool, f"{name}:{key}")
            body = json.dumps(probe)
            for forbidden in ("18446744073709551615", "/home/", "model",
                              "never read by the probe"):
                self.assertNotIn(forbidden, body, name)


def load_tests(loader, tests, pattern):
    """Expose every test to BOTH the unittest and the pytest collectors."""
    return unittest.TestSuite([
        loader.loadTestsFromTestCase(FullFilePhaseTests),
        loader.loadTestsFromTestCase(FullFileReportContractTests),
        loader.loadTestsFromTestCase(FullFileArgvTests),
        loader.loadTestsFromTestCase(FullFileProbeConstantTests),
        loader.loadTestsFromTestCase(FullFileProbeJavaScriptTests),
    ])


if __name__ == "__main__":  # pragma: no cover - direct unittest invocation
    unittest.main(verbosity=2)