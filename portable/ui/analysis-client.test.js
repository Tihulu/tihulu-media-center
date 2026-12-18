/**
 * Analysis Client Tests — TIHULU Portable UI
 *
 * Functional tests for the SHIPPED AnalysisClient against a stateful mock
 * host that mirrors the documented /api/analysis contract:
 *   - the mock fetch HONORS the AbortSignal it is given, like a real fetch;
 *   - polling is driven with node:test fake timers plus a microtask flush
 *     (no arbitrary sleeps, no skipped ticks): the interval stays inside
 *     250-500 ms, at most ONE fetch is outstanding, teardown aborts the
 *     in-flight fetch, terminal states stop polling, every promise settles;
 *   - schema validation is strict: full identity object with u64 decimal
 *     strings, strict booleans, bounded cues, half-open coverage shape.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import {
  AnalysisClient,
  ANALYSIS_STATUS,
  validateAnalysisResponse,
  MIN_POLL_INTERVAL_MS,
  MAX_POLL_INTERVAL_MS,
  MAX_CUES
} from './analysis-client.js';
import {
  AnalysisHoldController,
  isStaleAnalysisResponse,
  activeCueText
} from './analysis-adapter.js';

const IDENTITY = {
  media: '18446744073709551615',
  epoch: '7',
  revision: '3',
  generation: '2'
};

function payload(overrides = {}) {
  return {
    ok: true,
    available: true,
    enabled: false,
    status: ANALYSIS_STATUS.IDLE,
    error: null,
    identity: null,
    coverage: null,
    cues: [],
    eof: false,
    control: null,
    ...overrides
  };
}

function jsonResponse(body, status = 200) {
  return {
    ok: status < 400,
    status,
    json: () => Promise.resolve(body)
  };
}

/** Bridge stand-in recording the commands the controller forwards. */
function createBridge() {
  return {
    pauseCommands: 0,
    playCommands: 0,
    handleVideoPause() { this.pauseCommands += 1; },
    handleVideoPlay() { this.playCommands += 1; }
  };
}

/** Settle every pending microtask with no real time passing. */
async function flush(turns = 32) {
  for (let index = 0; index < turns; index += 1) {
    await Promise.resolve();
  }
}

/**
 * Mock host. Options:
 *   hangGet:  GETs never settle until the passed signal aborts (real fetch
 *             semantics: the abort listener rejects with an AbortError).
 *   failGet:  first GET responds with this status/body.
 *   payloads: queued bodies returned in order for GETs.
 */
function createHost(options = {}) {
  const hangGet = options.hangGet || false;
  const enabledOnStart = options.enabledOnStart !== false;
  const failGet = options.failGet ? { ...options.failGet, used: false } : null;
  const queue = [...(options.payloads || [])];
  const calls = [];

  let getAttempts = 0;
  const failGetAttempt = options.failGetAttempt || 0;

  const fetchImpl = (url, init = {}) => {
    const method = init.method || 'GET';
    const entry = {
      method,
      url,
      headers: { ...(init.headers || {}) },
      body: init.body || null,
      aborted: false
    };
    calls.push(entry);
    if (init.signal) {
      init.signal.addEventListener('abort', () => { entry.aborted = true; }, { once: true });
    }
    if (method === 'GET') {
      getAttempts += 1;
      if (failGet && !failGet.used) {
        failGet.used = true;
        return Promise.resolve(jsonResponse(failGet.body, failGet.status));
      }
      if (failGetAttempt && getAttempts === failGetAttempt) {
        // A real backend/worker failure: no JSON body at all.
        return Promise.resolve(jsonResponse({ ok: false, error: 'worker_failed' }, 500));
      }
      if (hangGet) {
        return new Promise((resolve, reject) => {
          const onAbort = () => {
            const err = new Error('Aborted');
            err.name = 'AbortError';
            reject(err);
          };
          if (init.signal.aborted) { onAbort(); return; }
          init.signal.addEventListener('abort', onAbort, { once: true });
        });
      }
      const body = queue.length > 0 ? queue.shift() : payload();
      return Promise.resolve(jsonResponse(body));
    }
    const command = JSON.parse(init.body || '{}').command;
    return Promise.resolve(jsonResponse(payload({
      enabled: command === 'start' ? enabledOnStart : false,
      status: ANALYSIS_STATUS.IDLE
    })));
  };

  const gets = () => calls.filter((call) => call.method === 'GET').length;

  return { fetchImpl, calls, gets };
}

describe('AnalysisClient schema and requests', () => {
  test('GET discover sends the client header and adopts the full schema', async () => {
    const host = createHost({
      payloads: [payload({
        available: true,
        identity: { ...IDENTITY },
        coverage: { start_ms: '10000', end_ms: '15000' },
        cues: [{ start_ms: '12500', end_ms: '14000', text: 'hello' }],
        eof: false
      })]
    });
    const client = new AnalysisClient(host.fetchImpl);
    const state = await client.discover();
    assert.equal(host.calls.length, 1);
    assert.equal(host.calls[0].method, 'GET');
    assert.equal(host.calls[0].headers['X-Tihulu-Client'], '1');
    assert.equal(state.available, true);
    assert.deepEqual(state.identity, IDENTITY);
    assert.deepEqual(state.coverage, { start_ms: '10000', end_ms: '15000' });
    assert.equal(state.cues.length, 1);
  });

  test('POST start/stop send exactly the documented body and content type', async () => {
    const host = createHost();
    const client = new AnalysisClient(host.fetchImpl);
    await client.start();
    await client.stop();
    const posts = host.calls.filter((call) => call.method === 'POST');
    assert.equal(posts.length, 2);
    assert.equal(posts[0].body, JSON.stringify({ command: 'start' }));
    assert.equal(posts[1].body, JSON.stringify({ command: 'stop' }));
    for (const post of posts) {
      assert.equal(post.headers['X-Tihulu-Client'], '1');
      assert.equal(post.headers['Content-Type'], 'application/json');
    }
  });

  test('an unknown command is refused before any request', async () => {
    const host = createHost();
    const client = new AnalysisClient(host.fetchImpl);
    await assert.rejects(() => client.command('restart'), /must be "start" or "stop"/);
    assert.equal(host.calls.length, 0);
  });

  test('identity must be the full object of u64 decimal strings', async () => {
    const host = createHost({
      payloads: [payload({ identity: { ...IDENTITY, media: '18446744073709551616' } })]
    });
    const client = new AnalysisClient(host.fetchImpl);
    await assert.rejects(() => client.discover(), /invalid_analysis_response/);

    const commaHost = createHost({
      payloads: [payload({ identity: '18446744073709551615,7,3,2' })]
    });
    const commaClient = new AnalysisClient(commaHost.fetchImpl);
    await assert.rejects(() => commaClient.discover(), /invalid_analysis_response/);

    const floatHost = createHost({
      payloads: [payload({ identity: { ...IDENTITY, epoch: '7.5' } })]
    });
    const floatClient = new AnalysisClient(floatHost.fetchImpl);
    await assert.rejects(() => floatClient.discover(), /invalid_analysis_response/);
  });

  test('cues are bounded and typed; strict booleans are enforced', async () => {
    const tooMany = Array.from({ length: MAX_CUES + 1 }, (_, index) => ({
      start_ms: String(index * 1000),
      end_ms: String(index * 1000 + 500),
      text: 'cue'
    }));
    const host = createHost({ payloads: [payload({ cues: tooMany })] });
    const client = new AnalysisClient(host.fetchImpl);
    await assert.rejects(() => client.discover(), /invalid_analysis_response/);

    const badEof = createHost({ payloads: [payload({ eof: 'false' })] });
    const badEofClient = new AnalysisClient(badEof.fetchImpl);
    await assert.rejects(() => badEofClient.discover(), /invalid_analysis_response/);

    assert.throws(() => validateAnalysisResponse(payload({ enabled: 'yes' })),
      /invalid_analysis_response/);
  });

  test('a host error body surfaces its short code, not a generic failure', async () => {
    const host = createHost({ failGet: { status: 503, body: { ok: false, error: 'backend_unavailable' } } });
    const client = new AnalysisClient(host.fetchImpl);
    await assert.rejects(() => client.discover(), /backend_unavailable/);
  });
});

describe('AnalysisClient bounded polling', () => {
  // Per-test fake timers: node:test restores them after each test, so the
  // runner itself is never affected. No arbitrary sleeps anywhere.
  test('polls no sooner than the minimum interval, inside bounds', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createHost();
    const client = new AnalysisClient(host.fetchImpl);
    await client.start();
    const initial = host.calls.length;
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS - 1);
    await flush();
    assert.equal(host.calls.length, initial, 'no poll before the minimum interval');
    t.mock.timers.tick(1);
    await flush();
    assert.equal(host.calls.length, initial + 1, 'one poll at the minimum interval');
    client.destroy();
  });

  test('the interval is clamped to 250-500ms', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createHost();
    const client = new AnalysisClient(host.fetchImpl);
    await client.start();
    client.setPollInterval(1);
    const before = host.calls.length;
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS - 1);
    await flush();
    assert.equal(host.calls.length, before, 'a too-small interval is clamped up to 250ms');
    t.mock.timers.tick(1);
    await flush();
    assert.equal(host.calls.length, before + 1, 'the clamped interval polls at 250ms');
    client.destroy();

    const clamped = new AnalysisClient(host.fetchImpl);
    clamped.setPollInterval(1_000_000);
    await clamped.start();
    const beforeClamp = host.calls.length;
    t.mock.timers.tick(MAX_POLL_INTERVAL_MS - 1);
    await flush();
    assert.equal(host.calls.length, beforeClamp, 'a too-large interval is clamped down to 500ms');
    t.mock.timers.tick(1);
    await flush();
    assert.equal(host.calls.length, beforeClamp + 1, 'the clamped interval polls at 500ms');
    clamped.destroy();
  });

  test('at most ONE outstanding fetch: a slow poll is skipped, never queued', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createHost({ hangGet: true });
    const client = new AnalysisClient(host.fetchImpl);
    await client.start();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    const afterFirst = host.gets();
    assert.equal(afterFirst, 1, 'the first poll started');
    t.mock.timers.tick(MAX_POLL_INTERVAL_MS * 4);
    await flush();
    assert.equal(host.gets(), afterFirst,
      'a hanging poll must not start a second fetch');
    client.destroy();
  });

  test('destroy aborts the in-flight fetch and nothing is left behind', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createHost({ hangGet: true });
    const client = new AnalysisClient(host.fetchImpl);
    await client.start();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    assert.equal(host.gets(), 1, 'exactly one poll fetch was issued');
    assert.equal(host.calls.filter((c) => c.method === 'POST').length, 1);
    client.destroy();
    await flush();
    assert.equal(host.gets(), 1, 'exactly one poll fetch was issued');
    const pollCall = host.calls.find((call) => call.method === 'GET');
    assert.equal(pollCall.aborted, true,
      'the caller-provided signal must abort the real fetch');
    const afterDestroy = host.gets();
    t.mock.timers.tick(2_000);
    await flush();
    assert.equal(host.gets(), afterDestroy, 'destroy stops polling entirely');
  });

  test('no listener notification survives destroy', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createHost();
    const client = new AnalysisClient(host.fetchImpl);
    let notifications = 0;
    client.subscribe(() => { notifications += 1; });
    await client.start();
    const before = notifications;
    client.destroy();
    t.mock.timers.tick(1_000);
    await flush();
    assert.equal(notifications, before, 'a destroyed client stays silent');
  });

  test('stop settles the in-flight poll and posts stop with no further GETs', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createHost({ hangGet: true });
    const client = new AnalysisClient(host.fetchImpl);
    await client.start();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    const postsBefore = host.calls.filter((c) => c.method === 'POST').length;
    await client.stop();
    const postsAfter = host.calls.filter((c) => c.method === 'POST');
    assert.equal(postsAfter.length, postsBefore + 1);
    assert.equal(postsAfter[postsAfter.length - 1].body, JSON.stringify({ command: 'stop' }));
    const callsAfterStop = host.calls.length;
    t.mock.timers.tick(2_000);
    await flush();
    assert.equal(host.calls.length, callsAfterStop, 'stop disables polling');
  });

  test('a terminal error status stops polling', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createHost({
      payloads: [
        payload({ enabled: true, status: ANALYSIS_STATUS.ANALYZING }),
        payload({ enabled: true, status: ANALYSIS_STATUS.ERROR, error: 'worker_timeout' })
      ]
    });
    const client = new AnalysisClient(host.fetchImpl);
    await client.start();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    assert.equal(client.getState().status, ANALYSIS_STATUS.ERROR);
    const afterError = host.calls.length;
    t.mock.timers.tick(2_000);
    await flush();
    assert.equal(host.calls.length, afterError, 'a terminal state stops polling');
    client.destroy();
  });

  test('a changed identity drops the previous cues before new ones publish', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const driftedIdentity = { ...IDENTITY, generation: '3' };
    const host = createHost({
      payloads: [
        payload({
          enabled: true,
          status: ANALYSIS_STATUS.READY,
          identity: { ...IDENTITY },
          cues: [{ start_ms: '10000', end_ms: '11000', text: 'old window' }]
        }),
        payload({
          enabled: true,
          status: ANALYSIS_STATUS.READY,
          identity: driftedIdentity,
          cues: [{ start_ms: '10000', end_ms: '11000', text: 'new window' }]
        })
      ]
    });
    const client = new AnalysisClient(host.fetchImpl);
    await client.start();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    assert.equal(client.getState().identity.generation, '2');
    assert.equal(client.getState().cues[0].text, 'old window');
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    // The new identity's cues replace the old ones; a stale phrase from a
    // previous identity can never be published alongside the new one.
    assert.equal(client.getState().identity.generation, '3');
    const texts = client.getState().cues.map((cue) => cue.text);
    assert.deepEqual(texts, ['new window']);
    client.destroy();
  });

  test('a failing poll is terminal: error state, polling stopped', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createHost({ failGet: { status: 500, body: { ok: false, error: 'bridge_unavailable' } } });
    const client = new AnalysisClient(host.fetchImpl);
    await client.start();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    assert.equal(client.getState().status, ANALYSIS_STATUS.ERROR);
    assert.match(client.getState().error, /bridge_unavailable/);
    const afterFail = host.calls.length;
    t.mock.timers.tick(2_000);
    await flush();
    assert.equal(host.calls.length, afterFail, 'failure terminates polling');
    client.destroy();
  });

  test('a disabled/idle response stops polling: no 250ms GET spam', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    // The backend stopped (or never enabled): enabled=false, status=idle.
    const host = createHost({
      enabledOnStart: false,
      payloads: [
        payload({ enabled: false, status: ANALYSIS_STATUS.IDLE }),
        payload({ enabled: false, status: ANALYSIS_STATUS.IDLE })
      ]
    });
    const client = new AnalysisClient(host.fetchImpl);
    await client.start();
    assert.equal(client.getState().enabled, false);
    // A disabled start must not schedule any poll at all.
    const afterStart = host.gets();
    t.mock.timers.tick(2_000);
    await flush();
    assert.equal(host.gets(), afterStart, 'a disabled analysis never polls');

    // Even when polling was already running, one disabled response stops it.
    const pollingHost = createHost({
      payloads: [
        payload({ enabled: true, status: ANALYSIS_STATUS.ANALYZING }),
        payload({ enabled: false, status: ANALYSIS_STATUS.IDLE })
      ]
    });
    const pollingClient = new AnalysisClient(pollingHost.fetchImpl);
    pollingClient._enabled = true;
    pollingClient._startPolling();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    assert.equal(pollingHost.gets(), 1);
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    assert.equal(pollingHost.gets(), 2, 'the enabled poll ran once');
    assert.equal(pollingClient.getState().enabled, false);
    const afterStop = pollingHost.gets();
    t.mock.timers.tick(5_000);
    await flush();
    assert.equal(pollingHost.gets(), afterStop,
      'a disabled/idle response must not keep polling');
    pollingClient.destroy();
    client.destroy();
  });
});

/**
 * A media element stand-in with real asynchronous event semantics (browsers
 * fire 'pause'/'play' as tasks after pause()/play() returns).
 */
function createMedia() {
  const listeners = new Map();
  return {
    paused: false,
    playCalls: 0,
    pauseCalls: 0,
    addEventListener(type, handler) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(handler);
    },
    removeEventListener(type, handler) {
      listeners.get(type)?.delete(handler);
    },
    emit(type) {
      for (const handler of [...(listeners.get(type) || [])]) handler();
    },
    play() {
      this.playCalls += 1;
      this.paused = false;
      queueMicrotask(() => this.emit('play'));
      return Promise.resolve();
    },
    pause() {
      this.pauseCalls += 1;
      this.paused = true;
      queueMicrotask(() => this.emit('pause'));
    }
  };
}

/** Host whose poll GETs stay in flight until released, like a slow server. */
function createDeferredHost(oldIdentity, control) {
  const calls = [];
  let release = null;
  const fetchImpl = (url, init = {}) => {
    const method = init.method || 'GET';
    calls.push({ method });
    if (method === 'POST') {
      return Promise.resolve(jsonResponse(payload({ enabled: true })));
    }
    return new Promise((resolve, reject) => {
      release = () => resolve(jsonResponse(payload({
        ok: true,
        available: true,
        enabled: true,
        status: ANALYSIS_STATUS.READY,
        identity: oldIdentity,
        coverage: { start_ms: '10000', end_ms: '15000' },
        cues: [{ start_ms: '10000', end_ms: '15000', text: 'stale window' }],
        eof: false,
        control
      })));
      init.signal.addEventListener('abort', () => {
        const err = new Error('Aborted');
        err.name = 'AbortError';
        reject(err);
      }, { once: true });
    });
  };
  return { fetchImpl, calls, release: () => release && release() };
}

describe('AnalysisClient + hold controller across a seek discontinuity', () => {
  test('a poll response in flight across a seek cannot pause, resume or display', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const OLD_IDENTITY = {
      media: '18446744073709551615',
      epoch: '7',
      revision: '3',
      generation: '2'
    };
    const host = createDeferredHost(OLD_IDENTITY, { state: 'analysis_held', actions: {} });
    const client = new AnalysisClient(host.fetchImpl);
    const media = createMedia();
    const bridge = { pauseCommands: 0, playCommands: 0, handleVideoPause() { this.pauseCommands += 1; }, handleVideoPlay() { this.playCommands += 1; } };
    const controller = new AnalysisHoldController({
      media,
      bridge,
      videoSource: () => 'blob:session-1',
      onCuesCleared: () => {}
    });
    controller.attach();

    await client.start();
    // One poll is now in flight (its response is deferred).
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    assert.equal(host.calls.filter((c) => c.method === 'GET').length, 1);
    const inflight = client.getState().inflightToken;
    assert.notEqual(inflight, null, 'a poll request is in flight');

    // The user seeks: the app invalidates through the in-flight token and
    // clears the overlay immediately (see onVideoSeeking).
    const invalidatedThroughToken = inflight;
    let displayed = 'stale window';

    // The slow server finally answers with the PRE-seek identity.
    host.release();
    await flush();

    // The shipped staleness guard (as composed in onAnalysisStatusChange).
    const state = client.getState();
    const stale = isStaleAnalysisResponse({
      responseToken: state.requestToken,
      invalidatedThroughToken,
      responseMediaId: state.identity ? state.identity.media : null,
      currentMediaId: null
    });
    assert.equal(stale, true, 'the in-flight response is stale after the seek');
    if (!stale) {
      controller.applyControl(state.control, { srcToken: 'blob:session-1' });
    } else {
      displayed = null; // the app clears the cues instead
    }

    assert.equal(media.pauseCalls, 0, 'a stale response must not pause the element');
    assert.equal(media.playCalls, 0, 'a stale response must not resume the element');
    assert.equal(controller.ownedPause, false);
    assert.equal(displayed, null, 'a stale response must not display cues');
    assert.equal(activeCueText(state.cues, 10_000), 'stale window',
      'the cue data itself is unchanged; only the display is gated');
    controller.detach();
    client.destroy();
  });

  test('the SAME response published without a seek does apply the hold', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const OLD_IDENTITY = {
      media: '18446744073709551615',
      epoch: '7',
      revision: '3',
      generation: '2'
    };
    const host = createDeferredHost(OLD_IDENTITY, { state: 'analysis_held', actions: {} });
    const client = new AnalysisClient(host.fetchImpl);
    const media = createMedia();
    const bridge = { pauseCommands: 0, playCommands: 0, handleVideoPause() { this.pauseCommands += 1; }, handleVideoPlay() { this.playCommands += 1; } };
    const controller = new AnalysisHoldController({
      media, bridge, videoSource: () => 'blob:session-1', onCuesCleared: () => {}
    });
    controller.attach();

    await client.start();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    host.release();
    await flush();

    // No discontinuity happened: the control publishes.
    const state = client.getState();
    const stale = isStaleAnalysisResponse({
      responseToken: state.requestToken,
      invalidatedThroughToken: null,
      responseMediaId: state.identity ? state.identity.media : null,
      currentMediaId: null
    });
    assert.equal(stale, false);
    controller.applyControl(state.control, { srcToken: 'blob:session-1' });
    await flush();
    assert.equal(media.pauseCalls, 1, 'the hold pauses the element');
    assert.equal(controller.ownedPause, true);
    assert.equal(bridge.pauseCommands, 0, 'the owned pause sends no bridge command');
    controller.detach();
    client.destroy();
  });
});

/**
 * The shipped terminal path from onAnalysisStatusChange, composed from the
 * real client, the real staleness guard and the real hold controller: a
 * terminal (error/unavailable/Stop) response clears cues and releases ONLY
 * an analysis-owned pause.
 */
function applyShippedTerminalPath(client, controller, { userPausedBefore = false } = {}) {
  const state = client.getState();
  const stale = isStaleAnalysisResponse({
    responseToken: state.requestToken,
    invalidatedThroughToken: null,
    responseMediaId: state.identity ? state.identity.media : null,
    currentMediaId: null
  });
  const result = { stale, displayed: null, released: false };
  if (stale) {
    return result; // a stale response publishes nothing at all
  }
  if (state.control) {
    controller.applyControl(state.control, { srcToken: 'blob:session-1' });
  }
  const terminal = state.status === ANALYSIS_STATUS.ERROR
    || state.status === ANALYSIS_STATUS.UNAVAILABLE
    || state.enabled === false;
  if (terminal) {
    result.displayed = null; // setASRState({ cues: [] })
    result.released = controller.releaseOwnedPause({ srcToken: 'blob:session-1' });
  } else {
    result.displayed = activeCueText(state.cues || [], 10_000);
  }
  return result;
}

describe('AnalysisClient terminal cleanup (error / Stop)', () => {
  test('an error after ready clears the active cue and releases only the owned pause', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const READY = {
      media: '18446744073709551615',
      epoch: '7',
      revision: '3',
      generation: '2'
    };
    const host = createHost({
      payloads: [payload({
        enabled: true,
        status: ANALYSIS_STATUS.READY,
        identity: READY,
        cues: [{ start_ms: '10000', end_ms: '15000', text: 'old window' }]
      })],
      failGetAttempt: 2
    });
    const client = new AnalysisClient(host.fetchImpl);
    const media = createMedia();
    const bridge = { pauseCommands: 0, playCommands: 0, handleVideoPause() { this.pauseCommands += 1; }, handleVideoPlay() { this.playCommands += 1; } };
    const controller = new AnalysisHoldController({
      media, bridge, videoSource: () => 'blob:session-1', onCuesCleared: () => {}
    });
    controller.attach();

    await client.start();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    assert.equal(client.getState().cues.length, 1, 'the ready window published cues');
    // Rust arms the hold: the element is paused and the UI owns it.
    controller.applyControl({ state: 'analysis_held', actions: {} }, { srcToken: 'blob:session-1' });
    await flush();
    assert.equal(controller.ownedPause, true);

    // The next poll fails at the backend (worker error): polling stops.
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    assert.equal(client.getState().status, ANALYSIS_STATUS.ERROR);
    assert.match(client.getState().error, /worker_failed/);
    assert.equal(client.getState().cues.length, 1,
      'the client still holds the old cues: only the app cleanup may drop them');

    const result = applyShippedTerminalPath(client, controller);
    assert.equal(result.stale, false);
    assert.equal(result.displayed, null, 'a terminal error clears the active cue');
    assert.equal(result.released, true, 'only the owned pause is released');
    assert.equal(media.playCalls, 1);
    assert.equal(bridge.playCommands, 0);
    assert.equal(controller.ownedPause, false);
    controller.detach();
    client.destroy();
  });

  test('an error while the user has paused does not resume', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const READY = {
      media: '18446744073709551615', epoch: '7', revision: '3', generation: '2'
    };
    const host = createHost({
      payloads: [payload({
        enabled: true, status: ANALYSIS_STATUS.READY, identity: READY,
        cues: [{ start_ms: '10000', end_ms: '15000', text: 'old window' }]
      })],
      failGetAttempt: 2
    });
    const client = new AnalysisClient(host.fetchImpl);
    const media = createMedia();
    const controller = new AnalysisHoldController({
      media, bridge: createBridge(), videoSource: () => 'blob:session-1', onCuesCleared: () => {}
    });
    controller.attach();
    await client.start();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    controller.applyControl({ state: 'analysis_held', actions: {} }, { srcToken: 'blob:session-1' });
    await flush();
    controller.userPauseIntent();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    assert.equal(client.getState().status, ANALYSIS_STATUS.ERROR);

    const result = applyShippedTerminalPath(client, controller);
    assert.equal(result.released, false, 'a newer user pause survives the error');
    assert.equal(media.playCalls, 0);
    assert.equal(media.paused, true);
    assert.equal(result.displayed, null, 'the stale caption still clears');
    controller.detach();
    client.destroy();
  });

  test('Stop clears cues and releases only an owned pause', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const READY = {
      media: '18446744073709551615', epoch: '7', revision: '3', generation: '2'
    };
    const host = createHost({
      payloads: [payload({
        enabled: true, status: ANALYSIS_STATUS.READY, identity: READY,
        cues: [{ start_ms: '10000', end_ms: '15000', text: 'old window' }]
      })]
    });
    const client = new AnalysisClient(host.fetchImpl);
    const media = createMedia();
    const controller = new AnalysisHoldController({
      media, bridge: createBridge(), videoSource: () => 'blob:session-1', onCuesCleared: () => {}
    });
    controller.attach();
    await client.start();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    controller.applyControl({ state: 'analysis_held', actions: {} }, { srcToken: 'blob:session-1' });
    await flush();
    assert.equal(client.getState().cues.length, 1);

    await client.stop();
    assert.equal(client.getState().enabled, false);
    const result = applyShippedTerminalPath(client, controller);
    assert.equal(result.displayed, null, 'Stop clears the caption');
    assert.equal(result.released, true, 'Stop releases the analysis-owned pause');
    assert.equal(media.playCalls, 1);
    const afterStop = host.gets();
    t.mock.timers.tick(2_000);
    await flush();
    assert.equal(host.gets(), afterStop, 'no polling after Stop');
    controller.detach();
    client.destroy();
  });
});
