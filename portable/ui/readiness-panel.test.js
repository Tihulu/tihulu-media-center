/**
 * Readiness Panel Tests — TIHULU Portable UI
 *
 * Functional tests for the SHIPPED ai.provision readiness surface against the
 * SHIPPED AnalysisClient: the pure `assessReadiness` decision layer, and the
 * stateful `ReadinessPanel` driven by stub hosts that honor AbortSignal like a
 * real fetch. Bounds proven here:
 *   - constructing/subscribing issues NO request (no network, no autoplay);
 *   - a recheck is the ONLY request path: exactly one GET of each existing
 *     endpoint (windowed /api/analysis, then the whole-file discovery route),
 *     never a POST, never a second route;
 *   - one recheck outstanding at a time; a failed check keeps the last
 *     published snapshot and records WHY without inventing an "absent";
 *   - missing (never answered) and stale (superseded) snapshots report
 *     unknown/not_checked instead of guessing the companion's state;
 *   - ASR Start stays disabled until the host reports present, with the honest
 *     short code as the disabled reason.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  AnalysisClient,
  assessReadiness,
  ReadinessPanel,
  READINESS_STATE,
  READINESS_REASON,
  READINESS_ROOT_KEYS,
  MAX_CUES
} from './analysis-client.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const html = readFileSync(join(__dirname, 'index.html'), 'utf-8');
const app = readFileSync(join(__dirname, 'app.js'), 'utf-8');

const FULLFILE_PATH = '/api/analysis/fullfile';
const WINDOWED_PATH = '/api/analysis';

/** A configured host answering the windowed GET, translation unconfigured. */
const AVAILABLE = {
  ok: true,
  available: true,
  enabled: false,
  status: 'idle',
  error: null,
  identity: null,
  coverage: null,
  cues: [],
  eof: false,
  control: null,
  translation: null
};

/** The separate whole-file discovery snapshot of a configured host. */
const FULLFILE_OK = {
  ok: true,
  enabled: false,
  status: 'idle',
  error: null,
  identity: null,
  coverage: null,
  cues: [],
  eof: false,
  cancelled: false
};

function jsonResponse(body, status = 200) {
  return {
    ok: status < 400,
    status,
    json: () => Promise.resolve(body)
  };
}

/**
 * Purpose-built stub host. Modes:
 *   ok      — the windowed and whole-file GETs answer the given payloads;
 *   hang    — GETs never settle until the passed signal aborts, honoring it
 *             exactly like a real fetch;
 *   reject  — every GET fails with a TypeError (a real transport failure).
 */
function createHost(options = {}) {
  const calls = [];
  let mode = options.mode || 'ok';
  const windowed = options.windowed || AVAILABLE;
  const fullfile = options.fullfile || FULLFILE_OK;
  const fetchImpl = (url, init = {}) => {
    const entry = {
      url,
      method: init.method || 'GET',
      headers: { ...(init.headers || {}) },
      body: init.body || null,
      aborted: false
    };
    calls.push(entry);
    if (init.signal) {
      init.signal.addEventListener('abort', () => { entry.aborted = true; }, { once: true });
    }
    if (mode === 'reject') {
      return Promise.reject(new TypeError('Failed to fetch'));
    }
    if (mode === 'hang') {
      return new Promise((resolve, reject) => {
        if (init.signal) {
          init.signal.addEventListener('abort', () => {
            const err = new Error('Aborted');
            err.name = 'AbortError';
            reject(err);
          }, { once: true });
        }
      });
    }
    if (entry.url === FULLFILE_PATH) {
      return Promise.resolve(jsonResponse(fullfile));
    }
    return Promise.resolve(jsonResponse(windowed));
  };
  return {
    fetchImpl,
    calls,
    setMode(next) { mode = next; }
  };
}

/** Deferred host: each call settles only when the test says so. */
function createDeferredHost() {
  const calls = [];
  const fetchImpl = (url, init = {}) => new Promise((resolve, reject) => {
    const entry = {
      url,
      method: init.method || 'GET',
      headers: { ...(init.headers || {}) },
      aborted: false,
      respond(body, status = 200) { resolve(jsonResponse(body, status)); },
      fail(err) { reject(err); }
    };
    calls.push(entry);
    if (init.signal) {
      init.signal.addEventListener('abort', () => {
        entry.aborted = true;
        const err = new Error('Aborted');
        err.name = 'AbortError';
        reject(err);
      }, { once: true });
    }
  });
  return { fetchImpl, calls };
}

/** Settle every pending microtask with no real time passing. */
async function flush(turns = 32) {
  for (let index = 0; index < turns; index += 1) {
    await Promise.resolve();
  }
}

function panelWithHost(options) {
  const host = createHost(options);
  const analysis = new AnalysisClient(host.fetchImpl);
  const panel = new ReadinessPanel(analysis);
  return { host, analysis, panel };
}

// ---------------------------------------------------------------------------

describe('assessReadiness — pure decision layer', () => {
  test('the panel state carries exactly the frozen root keys', () => {
    const state = assessReadiness({});
    assert.deepEqual(Object.keys(state), READINESS_ROOT_KEYS);
  });

  test('a missing windowed snapshot reports unknown instead of guessing', () => {
    const state = assessReadiness({});
    assert.equal(state.whisper.state, READINESS_STATE.UNKNOWN);
    assert.equal(state.whisper.reason, READINESS_REASON.NOT_CHECKED);
    assert.equal(state.argos.state, READINESS_STATE.UNKNOWN);
    assert.equal(state.argos.reason, READINESS_REASON.NOT_CHECKED);
    assert.equal(state.asr.startAllowed, false);
    assert.equal(state.asr.startDisabledReason, READINESS_REASON.NOT_CHECKED);
    assert.equal(state.recheck.inFlight, false);
    assert.equal(state.recheck.checkedAt, null);
    assert.equal(state.recheck.failedReason, null);
  });

  test('a present host enables ASR start with no disabled reason', () => {
    const state = assessReadiness({ analysis: AVAILABLE });
    assert.equal(state.whisper.state, READINESS_STATE.PRESENT);
    assert.equal(state.whisper.reason, null);
    assert.equal(state.asr.startAllowed, true);
    assert.equal(state.asr.startDisabledReason, null);
  });

  test('analysis_unavailable reports the companion absent with its short code', () => {
    const state = assessReadiness({
      analysis: {
        available: false,
        status: 'unavailable',
        error: 'analysis_unavailable',
        translation: null
      }
    });
    assert.equal(state.whisper.state, READINESS_STATE.ABSENT);
    assert.equal(state.whisper.reason, READINESS_REASON.COMPANION_ABSENT);
    assert.equal(state.asr.startAllowed, false);
    assert.equal(state.asr.startDisabledReason, READINESS_REASON.COMPANION_ABSENT);
  });

  test('media_not_configured stays unknown — missing media is not a missing companion', () => {
    const state = assessReadiness({
      analysis: {
        available: false,
        status: 'unavailable',
        error: 'media_not_configured',
        translation: null
      }
    });
    assert.equal(state.whisper.state, READINESS_STATE.UNKNOWN);
    assert.equal(state.whisper.reason, READINESS_REASON.MEDIA_NOT_CONFIGURED);
    assert.equal(state.asr.startAllowed, false);
    assert.equal(state.asr.startDisabledReason, READINESS_REASON.MEDIA_NOT_CONFIGURED);
  });

  test('an unavailable host without a code never becomes absent', () => {
    const state = assessReadiness({
      analysis: { available: false, status: 'unavailable', error: null, translation: null }
    });
    assert.equal(state.whisper.state, READINESS_STATE.UNKNOWN);
    assert.equal(state.whisper.reason, READINESS_REASON.UNKNOWN_ERROR);
  });

  test('a transport/timeout failure message maps to the fixed safe codes', () => {
    const timeout = assessReadiness({
      analysis: {
        available: false,
        status: 'unavailable',
        error: 'Analysis discover failed: Analysis request timeout',
        translation: null
      }
    });
    assert.equal(timeout.whisper.reason, READINESS_REASON.REQUEST_TIMEOUT);
    const network = assessReadiness({
      analysis: {
        available: false,
        status: 'unavailable',
        error: 'Analysis discover failed: Failed to fetch',
        translation: null
      }
    });
    assert.equal(network.whisper.reason, READINESS_REASON.NETWORK_ERROR);
    const invented = assessReadiness({
      analysis: {
        available: false,
        status: 'unavailable',
        error: '/home/owner/private/model/path leaked',
        translation: null
      }
    });
    assert.equal(invented.whisper.reason, READINESS_REASON.UNKNOWN_ERROR);
  });

  test('a runtime error on a present host keeps start available for the explicit retry', () => {
    const state = assessReadiness({
      analysis: {
        available: true,
        status: 'error',
        error: 'worker_failed',
        translation: null
      }
    });
    assert.equal(state.whisper.state, READINESS_STATE.PRESENT);
    assert.equal(state.asr.startAllowed, true);
  });

  test('configured translation reports Argos ready', () => {
    const state = assessReadiness({
      analysis: {
        ...AVAILABLE,
        translation: {
          configured: true,
          enabled: false,
          status: 'idle',
          error: null,
          source: 'en',
          target: 'de',
          identity: null,
          cues: []
        }
      }
    });
    assert.equal(state.argos.state, READINESS_STATE.READY);
    assert.equal(state.argos.reason, null);
  });

  test('configured:false translation reports unconfigured with its short code', () => {
    const state = assessReadiness({
      analysis: {
        ...AVAILABLE,
        translation: { configured: false }
      }
    });
    assert.equal(state.argos.state, READINESS_STATE.UNCONFIGURED);
    assert.equal(state.argos.reason, READINESS_REASON.TRANSLATION_UNCONFIGURED);
  });

  test('a null translation (and a host omitting the key) reports unconfigured', () => {
    const nulled = assessReadiness({ analysis: { ...AVAILABLE, translation: null } });
    assert.equal(nulled.argos.state, READINESS_STATE.UNCONFIGURED);
    assert.equal(nulled.argos.reason, READINESS_REASON.TRANSLATION_UNCONFIGURED);
    const omitted = assessReadiness({ analysis: { ...AVAILABLE, translation: undefined } });
    assert.equal(omitted.argos.state, READINESS_STATE.UNCONFIGURED);
    assert.equal(omitted.argos.reason, READINESS_REASON.TRANSLATION_UNCONFIGURED);
  });

  test('a translation error reports error with a fixed safe reason, never raw text', () => {
    const state = assessReadiness({
      analysis: {
        ...AVAILABLE,
        translation: {
          configured: true,
          enabled: true,
          status: 'error',
          error: 'queue_full',
          source: 'en',
          target: 'de',
          identity: null,
          cues: []
        }
      }
    });
    assert.equal(state.argos.state, READINESS_STATE.ERROR);
    assert.equal(state.argos.reason, READINESS_REASON.UNKNOWN_ERROR);
  });

  test('a missing windowed snapshot can be corroborated ONLY by a positive whole-file answer', () => {
    const present = assessReadiness({ fullfile: { available: true } });
    assert.equal(present.whisper.state, READINESS_STATE.PRESENT);
    assert.equal(present.whisper.reason, null);
    const negative = assessReadiness({ fullfile: { available: false } });
    assert.equal(negative.whisper.state, READINESS_STATE.UNKNOWN);
    assert.equal(negative.whisper.reason, READINESS_REASON.NOT_CHECKED);
  });

  test('the windowed snapshot wins over a whole-file corroboration', () => {
    const state = assessReadiness({
      analysis: {
        available: false,
        status: 'unavailable',
        error: 'analysis_unavailable',
        translation: null
      },
      fullfile: { available: true }
    });
    assert.equal(state.whisper.state, READINESS_STATE.ABSENT);
  });

  test('recheck facts pass through untouched', () => {
    const state = assessReadiness({
      analysis: AVAILABLE,
      recheckInFlight: true,
      checkedAt: 1700000000000,
      lastRecheckError: 'request_timeout'
    });
    assert.equal(state.recheck.inFlight, true);
    assert.equal(state.recheck.checkedAt, 1700000000000);
    assert.equal(state.recheck.failedReason, READINESS_REASON.REQUEST_TIMEOUT);
  });

  test('a non-object argument never throws and falls back to not_checked', () => {
    for (const bad of [null, undefined, 'nope', 42]) {
      const state = assessReadiness(bad);
      assert.equal(state.whisper.reason, READINESS_REASON.NOT_CHECKED);
      assert.equal(state.asr.startAllowed, false);
    }
  });
});

// ---------------------------------------------------------------------------

describe('ReadinessPanel — shipped AnalysisClient wiring', () => {
  test('constructing and subscribing issues no request at all', async () => {
    const { host, panel } = panelWithHost({});
    const seen = [];
    const unsubscribe = panel.subscribe((state) => seen.push(state));
    assert.equal(host.calls.length, 0);
    assert.equal(seen.length, 1);
    assert.equal(seen[0].whisper.reason, READINESS_REASON.NOT_CHECKED);
    unsubscribe();
  });

  test('the constructor rejects an AnalysisClient-less object', () => {
    assert.throws(() => new ReadinessPanel({}), /AnalysisClient/);
    assert.throws(() => new ReadinessPanel(null), /AnalysisClient/);
  });

  test('an explicit recheck GETs the two existing endpoints with the client header', async () => {
    const { host, panel } = panelWithHost({});
    const state = await panel.recheck();
    assert.equal(host.calls.length, 2);
    assert.equal(host.calls[0].url, WINDOWED_PATH);
    assert.equal(host.calls[0].method, 'GET');
    assert.equal(host.calls[0].headers['X-Tihulu-Client'], '1');
    assert.equal(host.calls[1].url, FULLFILE_PATH);
    assert.equal(host.calls[1].method, 'GET');
    for (const call of host.calls) {
      assert.ok(call.url === WINDOWED_PATH || call.url === FULLFILE_PATH);
      assert.equal(call.method, 'GET');
    }
    assert.equal(state.whisper.state, READINESS_STATE.PRESENT);
    assert.equal(state.argos.state, READINESS_STATE.UNCONFIGURED);
    assert.equal(state.recheck.inFlight, false);
    assert.equal(typeof state.recheck.checkedAt, 'number');
    assert.equal(state.recheck.failedReason, null);
  });

  test('the panel creates no cadence: time passing after a recheck adds no fetch', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const { host, panel } = panelWithHost({});
    await panel.recheck();
    assert.equal(host.calls.length, 2);
    t.mock.timers.tick(10_000);
    await flush();
    assert.equal(host.calls.length, 2);
  });

  test('a configured host reports Argos ready through the shipped client', async () => {
    const { panel } = panelWithHost({
      windowed: {
        ...AVAILABLE,
        translation: {
          configured: true,
          enabled: false,
          status: 'idle',
          error: null,
          source: 'en',
          target: 'de',
          identity: null,
          cues: []
        }
      }
    });
    const state = await panel.recheck();
    assert.equal(state.whisper.state, READINESS_STATE.PRESENT);
    assert.equal(state.argos.state, READINESS_STATE.READY);
  });

  test('one recheck is ever outstanding: a second click issues no fetch', async () => {
    const host = createDeferredHost();
    const analysis = new AnalysisClient(host.fetchImpl);
    const panel = new ReadinessPanel(analysis);
    const first = panel.recheck();
    assert.equal(host.calls.length, 1);
    assert.equal(panel.getState().recheck.inFlight, true);
    const second = panel.recheck();
    assert.equal(host.calls.length, 1);
    host.calls[0].respond(AVAILABLE);
    await flush();
    assert.equal(host.calls.length, 2);
    const third = panel.recheck();
    assert.equal(host.calls.length, 2);
    host.calls[1].respond(FULLFILE_OK);
    await Promise.all([first, second, third]);
    const state = panel.getState();
    assert.equal(state.whisper.state, READINESS_STATE.PRESENT);
    assert.equal(state.recheck.inFlight, false);
  });

  test('the host can flip to absent while a recheck is still in flight', async () => {
    const host = createDeferredHost();
    const analysis = new AnalysisClient(host.fetchImpl);
    const panel = new ReadinessPanel(analysis);
    const first = panel.recheck();
    host.calls[0].respond(AVAILABLE);
    await flush();
    host.calls[1].respond(FULLFILE_OK);
    await first;
    assert.equal(panel.getState().whisper.state, READINESS_STATE.PRESENT);

    const second = panel.recheck();
    assert.equal(host.calls.length, 3);
    // The host answers the in-flight recheck with the companion-absent code.
    host.calls[2].respond({ ok: false, error: 'analysis_unavailable' }, 409);
    await flush();
    assert.equal(panel.getState().whisper.state, READINESS_STATE.ABSENT);
    assert.equal(panel.getState().asr.startAllowed, false);
    assert.equal(host.calls.length, 3);
    await second;
    assert.equal(panel.getState().recheck.failedReason, READINESS_REASON.COMPANION_ABSENT);
  });

  test('media_not_configured through the client disables start without claiming absent', async () => {
    const host = createDeferredHost();
    const analysis = new AnalysisClient(host.fetchImpl);
    const panel = new ReadinessPanel(analysis);
    const recheck = panel.recheck();
    host.calls[0].respond({ ok: false, error: 'media_not_configured' }, 409);
    await recheck;
    const state = panel.getState();
    assert.equal(state.whisper.state, READINESS_STATE.UNKNOWN);
    assert.equal(state.whisper.reason, READINESS_REASON.MEDIA_NOT_CONFIGURED);
    assert.equal(state.asr.startAllowed, false);
    assert.equal(state.asr.startDisabledReason, READINESS_REASON.MEDIA_NOT_CONFIGURED);
    assert.equal(host.calls.length, 1);
  });

  test('a network failure publishes a safe code and a later recheck recovers', async () => {
    const { host, panel } = panelWithHost({ mode: 'reject' });
    const failed = await panel.recheck();
    assert.equal(host.calls.length, 1);
    assert.equal(failed.whisper.state, READINESS_STATE.UNKNOWN);
    assert.equal(failed.whisper.reason, READINESS_REASON.NETWORK_ERROR);
    assert.equal(failed.asr.startAllowed, false);
    assert.equal(failed.asr.startDisabledReason, READINESS_REASON.NETWORK_ERROR);
    assert.equal(failed.recheck.failedReason, READINESS_REASON.NETWORK_ERROR);
    assert.equal(failed.recheck.checkedAt, null);

    host.setMode('ok');
    const recovered = await panel.recheck();
    assert.equal(recovered.whisper.state, READINESS_STATE.PRESENT);
    assert.equal(recovered.recheck.failedReason, null);
    assert.equal(typeof recovered.recheck.checkedAt, 'number');
  });

  test('a timeout keeps the last snapshot, aborts the fetch and records the reason', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createDeferredHost();
    const analysis = new AnalysisClient(host.fetchImpl);
    const panel = new ReadinessPanel(analysis);
    const first = panel.recheck();
    host.calls[0].respond(AVAILABLE);
    await flush();
    host.calls[1].respond(FULLFILE_OK);
    await first;
    const checkedAt = panel.getState().recheck.checkedAt;
    assert.equal(typeof checkedAt, 'number');

    const second = panel.recheck();
    assert.equal(host.calls.length, 3);
    t.mock.timers.tick(6000);
    await flush();
    const state = await second;
    assert.equal(host.calls[2].aborted, true);
    // The last published snapshot is still what the panel shows: the check
    // never observed the host, so nothing is fabricated from the timeout.
    assert.equal(state.whisper.state, READINESS_STATE.PRESENT);
    assert.equal(state.recheck.failedReason, READINESS_REASON.REQUEST_TIMEOUT);
    assert.equal(state.recheck.checkedAt, checkedAt);
  });

  test('a destroyed panel stops tracking the client and issues no request', async () => {
    const { host, panel } = panelWithHost({});
    await panel.recheck();
    const callsBefore = host.calls.length;
    panel.destroy();
    const state = await panel.recheck();
    assert.equal(host.calls.length, callsBefore);
    assert.equal(state.whisper.state, READINESS_STATE.PRESENT);
  });

  test('a passive full-file publication updates the panel without any polling', async () => {
    const host = createDeferredHost();
    const analysis = new AnalysisClient(host.fetchImpl);
    const panel = new ReadinessPanel(analysis);
    const seen = [];
    panel.subscribe((state) => seen.push(state));
    const discover = analysis.fullfileDiscover();
    host.calls[0].respond(FULLFILE_OK);
    await discover;
    // The whole-file route answered while the windowed GET never did.
    assert.equal(panel.getState().whisper.state, READINESS_STATE.PRESENT);
    assert.equal(seen.length, 2);
  });

  test('validated host payloads drive the panel; MAX_CUES re-export untouched', async () => {
    const { panel } = panelWithHost({
      windowed: { ...AVAILABLE, cues: [{ start_ms: '0', end_ms: '1000', text: 'ok' }] }
    });
    const state = await panel.recheck();
    assert.equal(state.whisper.state, READINESS_STATE.PRESENT);
    assert.equal(MAX_CUES, 64);
  });
});

// ---------------------------------------------------------------------------

describe('app.js / index.html wiring (shipped sources)', () => {
  test('index.html ships the readiness panel elements exactly once', () => {
    const stripped = html.replace(/<!--[\s\S]*?-->/g, '');
    for (const id of ['ai-readiness-panel', 'readiness-whisper-row', 'readiness-argos-row',
                      'readiness-recheck-btn', 'readiness-status']) {
      const matches = stripped.match(new RegExp(`id="${id}"`, 'g')) || [];
      assert.equal(matches.length, 1, `index.html must contain exactly one id="${id}"`);
    }
    // The panel sits inside the caption controls region, before the captions
    // fieldset it gates.
    assert.ok(stripped.indexOf('id="ai-readiness-panel"')
      < stripped.indexOf('id="caption-enabled"'));
  });

  test('app.js binds the re-check button once and constructs the panel once', () => {
    const binds = app.match(/elements\.readinessRecheckBtn\.addEventListener\('click', recheckReadiness\)/g) || [];
    assert.equal(binds.length, 1);
    const constructions = app.match(/new ReadinessPanel\(analysis\)/g) || [];
    assert.equal(constructions.length, 1);
    assert.match(app, /readinessPanel\.subscribe\(onReadinessChange\)/);
    assert.match(app, /await readinessPanel\.recheck\(\)/);
  });

  test('the readiness wiring adds no play(), fetch() or download call and no catalog dependency', () => {
    // Appended guard sources contain only the readiness additions of app.js:
    // the three new handler/render declarations between the init analysis
    // block and the bindEvents call.
    const start = app.indexOf('function onReadinessChange(state)');
    const end = app.indexOf('async function recheckReadiness()');
    assert.ok(start !== -1 && end !== -1);
    const wiring = app.slice(start, end + 200);
    assert.ok(!/\.play\(\)/.test(wiring), 'the readiness wiring never plays media');
    assert.ok(!/\bfetch\s*\(/.test(wiring), 'the readiness wiring never fetches directly');
    assert.ok(!/download|createObjectURL/.test(wiring), 'the readiness wiring never downloads');
    // Labels are English literals (state.js language catalog is outside this
    // session's scope): no translate() dependency was introduced.
    assert.ok(!/translate\(/.test(wiring));
  });

  test('the caption start gate honors the readiness reason without new fetches', () => {
    assert.match(app, /readinessState\.asr\.startAllowed === false/);
    assert.match(app, /readinessReasonText\(readinessState\.asr\.startDisabledReason\)/);
  });
});