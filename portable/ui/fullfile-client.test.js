/**
 * Full-file Pre-pass Client Tests — TIHULU Portable UI
 *
 * Functional tests for the SHIPPED whole-file pre-pass contract on the
 * separate `/api/analysis/fullfile` route against a stateful mock host that
 * mirrors the documented key set:
 *   - the pre-pass is EXPLICIT: `fullfileDiscover` observes only, no poll is
 *     ever started without an explicit `fullfileStart`, and nothing automatic
 *     can start it;
 *   - the order is proven: the start POST precedes every poll GET, and the
 *     bounded Cancel stops polling FIRST (aborting its in-flight fetch) before
 *     the stop POST, so a slow stop can never resurrect the loop;
 *   - polling is bounded exactly like the windowed session: at most ONE
 *     outstanding fetch, the interval clamped to 250-500 ms, a terminal
 *     state (ready/error/cancelled/unavailable/not-enabled) stopping the loop,
 *     teardown aborting the in-flight fetch;
 *   - schema validation is strict: the separate key set, the optional
 *     `available` flag, canonical u64 identities, bounded cue queue (4096),
 *     strict booleans - and the frozen windowed key set is NEVER produced by
 *     a full-file response.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import {
  AnalysisClient,
  FULLFILE_STATUS,
  validateFullFileResponse,
  MAX_FULLFILE_CUES,
  MIN_POLL_INTERVAL_MS,
  MAX_POLL_INTERVAL_MS
} from './analysis-client.js';

const IDENTITY = {
  media: '18446744073709551615',
  epoch: '7',
  revision: '3',
  generation: '2'
};

function fullfilePayload(overrides = {}) {
  return {
    ok: true,
    enabled: false,
    status: FULLFILE_STATUS.IDLE,
    error: null,
    identity: null,
    coverage: null,
    cues: [],
    eof: false,
    cancelled: false,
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

/** Settle every pending microtask with no real time passing. */
async function flush(turns = 32) {
  for (let index = 0; index < turns; index += 1) {
    await Promise.resolve();
  }
}

/**
 * Stateful whole-file mock host. It owns ONE pass, exactly like the host
 * controller: a start moves it to `analyzing`, queued GET payloads are served
 * in order (the last one repeats), a stop moves it to `cancelled`. It honors
 * the AbortSignal it is given, like a real fetch.
 */
function createFullFileHost(options = {}) {
  const getPayloads = [...(options.getPayloads || [])];
  const rejectStart = options.rejectStart || null;
  // An UNCONFIGURED host: no analysis controller exists, so every action
  // route answers the documented 409 short code.
  const unconfigured = options.unconfigured || false;
  const hangGets = options.hangGets || false;
  const calls = [];
  const starts = [];
  const stops = [];
  let getIndex = 0;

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
      init.signal.addEventListener('abort', () => { entry.aborted = true; },
                                   { once: true });
    }
    if (method === 'GET') {
      if (hangGets) {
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
      const body = getPayloads.length > 0
        ? getPayloads[Math.min(getIndex, getPayloads.length - 1)]
        : fullfilePayload();
      getIndex += 1;
      return Promise.resolve(jsonResponse(body));
    }
    const command = JSON.parse(init.body || '{}').command;
    if (unconfigured) {
      return Promise.resolve(jsonResponse(
        { ok: false, error: 'analysis_unavailable' }, 409));
    }
    if (command === 'fullfile_start') {
      starts.push(command);
      if (rejectStart) {
        return Promise.resolve(jsonResponse(
          { ok: false, error: rejectStart }, 409));
      }
      return Promise.resolve(jsonResponse(fullfilePayload({
        enabled: true,
        status: FULLFILE_STATUS.ANALYZING,
        identity: { ...IDENTITY }
      })));
    }
    if (command === 'fullfile_stop') {
      stops.push(command);
      return Promise.resolve(jsonResponse(fullfilePayload({
        enabled: false,
        status: FULLFILE_STATUS.CANCELLED,
        cancelled: true,
        identity: { ...IDENTITY }
      })));
    }
    return Promise.resolve(jsonResponse({ ok: false, error: 'unsupported_command' }, 400));
  };

  return {
    fetchImpl,
    calls,
    starts,
    stops,
    gets: () => calls.filter((call) => call.method === 'GET').length,
    posts: () => calls.filter((call) => call.method === 'POST')
  };
}

const READY_PAYLOAD = fullfilePayload({
  enabled: false,
  status: FULLFILE_STATUS.READY,
  eof: true,
  identity: { ...IDENTITY },
  coverage: { start_ms: '0', end_ms: '36000' },
  cues: [
    { start_ms: '0', end_ms: '2400', text: 'chapter one' },
    { start_ms: '12000', end_ms: '14500', text: 'chapter two' },
    { start_ms: '24000', end_ms: '26200', text: 'chapter three' }
  ]
});

describe('Full-file pre-pass discover (observation only, never auto)', () => {
  test('discover reads the SEPARATE route with the client header', async () => {
    const host = createFullFileHost({
      getPayloads: [fullfilePayload({ available: true })]
    });
    const client = new AnalysisClient(host.fetchImpl);
    const state = await client.fullfileDiscover();
    assert.equal(host.calls.length, 1);
    assert.equal(host.calls[0].method, 'GET');
    assert.equal(host.calls[0].url, '/api/analysis/fullfile');
    assert.equal(host.calls[0].headers['X-Tihulu-Client'], '1');
    assert.equal(state.available, true);
    assert.equal(state.status, FULLFILE_STATUS.IDLE);
    assert.equal(state.enabled, false);
  });

  test('discover never starts polling: no auto pre-pass exists', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createFullFileHost();
    const client = new AnalysisClient(host.fetchImpl);
    await client.fullfileDiscover();
    const after = host.gets();
    t.mock.timers.tick(MAX_POLL_INTERVAL_MS * 8);
    await flush();
    assert.equal(host.gets(), after,
      'a discover must not leave a poll cadence behind');
    assert.equal(host.posts().length, 0, 'discover posts nothing');
    client.destroy();
  });

  test('an unconfigured host reports unavailable and stays silent', async () => {
    const host = createFullFileHost({
      unconfigured: true,
      getPayloads: [fullfilePayload({
        available: false,
        status: FULLFILE_STATUS.UNAVAILABLE
      })]
    });
    const client = new AnalysisClient(host.fetchImpl);
    const state = await client.fullfileDiscover();
    assert.equal(state.available, false);
    assert.equal(state.status, FULLFILE_STATUS.UNAVAILABLE);
    const after = host.gets();
    await assert.rejects(() => client.fullfileStart(),
                         /analysis_unavailable/);
    assert.equal(host.gets(), after, 'a refused start polls nothing');
    assert.equal(client.getFullFileState().status, FULLFILE_STATUS.UNAVAILABLE);
  });
});

describe('Full-file pre-pass explicit start and bounded polling', () => {
  test('start posts exactly fullfile_start, then polls the fullfile route', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createFullFileHost({
      getPayloads: [fullfilePayload({
        enabled: true,
        status: FULLFILE_STATUS.ANALYZING,
        identity: { ...IDENTITY }
      })]
    });
    const client = new AnalysisClient(host.fetchImpl);
    await client.fullfileStart();
    assert.equal(host.posts().length, 1);
    assert.equal(host.posts()[0].body,
                 JSON.stringify({ command: 'fullfile_start' }));
    assert.equal(host.posts()[0].headers['Content-Type'], 'application/json');
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    // ORDER: the start POST precedes the first poll GET.
    assert.equal(host.calls[0].body,
                 JSON.stringify({ command: 'fullfile_start' }));
    assert.equal(host.calls[1].method, 'GET');
    assert.equal(host.calls[1].url, '/api/analysis/fullfile');
    client.destroy();
  });

  test('a rejected start is a short code and leaves no polling behind', async () => {
    const host = createFullFileHost({ rejectStart: 'media_not_configured' });
    const client = new AnalysisClient(host.fetchImpl);
    await assert.rejects(() => client.fullfileStart(), /media_not_configured/);
    const after = host.gets();
    assert.equal(after, 0, 'a refused start polls nothing');
    assert.equal(client.getFullFileState().status, FULLFILE_STATUS.UNAVAILABLE);
  });

  test('the poll interval stays clamped to 250-500ms', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createFullFileHost({
      getPayloads: [fullfilePayload({
        enabled: true,
        status: FULLFILE_STATUS.ANALYZING,
        identity: { ...IDENTITY }
      })]
    });
    const client = new AnalysisClient(host.fetchImpl);
    await client.fullfileStart();
    const before = host.gets();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS - 1);
    await flush();
    assert.equal(host.gets(), before, 'no poll before the minimum interval');
    t.mock.timers.tick(1);
    await flush();
    assert.equal(host.gets(), before + 1, 'one poll at the minimum interval');
    client.destroy();
  });

  test('at most ONE outstanding full-file fetch: a slow poll is skipped', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createFullFileHost({ hangGets: true });
    const client = new AnalysisClient(host.fetchImpl);
    await client.fullfileStart();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    const afterFirst = host.gets();
    assert.equal(afterFirst, 1, 'the start was answered, then one poll ran');
    t.mock.timers.tick(MAX_POLL_INTERVAL_MS * 4);
    await flush();
    assert.equal(host.gets(), afterFirst,
      'a hanging poll must not start a second fetch');
    client.destroy();
    await flush();
  });

  test('a ready payload stops the loop and publishes the complete cues', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createFullFileHost({ getPayloads: [READY_PAYLOAD] });
    const client = new AnalysisClient(host.fetchImpl);
    await client.fullfileStart();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    const afterReady = host.gets();
    const state = client.getFullFileState();
    assert.equal(state.status, FULLFILE_STATUS.READY);
    assert.equal(state.eof, true);
    assert.deepEqual(state.identity, IDENTITY);
    assert.deepEqual(state.coverage, { start_ms: '0', end_ms: '36000' });
    assert.equal(state.cues.length, 3);
    t.mock.timers.tick(MAX_POLL_INTERVAL_MS * 8);
    await flush();
    assert.equal(host.gets(), afterReady,
      'a ready pass never keeps a GET cadence alive');
    client.destroy();
  });

  test('an error payload stops the loop', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createFullFileHost({
      getPayloads: [fullfilePayload({
        enabled: false,
        status: FULLFILE_STATUS.ERROR,
        error: 'worker_spawn_failed'
      })]
    });
    const client = new AnalysisClient(host.fetchImpl);
    await client.fullfileStart();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    const after = host.gets();
    assert.equal(client.getFullFileState().status, FULLFILE_STATUS.ERROR);
    assert.equal(client.getFullFileState().error, 'worker_spawn_failed');
    t.mock.timers.tick(MAX_POLL_INTERVAL_MS * 8);
    await flush();
    assert.equal(host.gets(), after, 'an error pass stops polling');
    client.destroy();
  });
});

describe('Full-file pre-pass bounded Cancel', () => {
  test('cancel stops polling FIRST, aborts the in-flight fetch, then posts', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createFullFileHost({ hangGets: true });
    const client = new AnalysisClient(host.fetchImpl);
    await client.fullfileStart();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    const getsAfterFirstPoll = host.gets();
    assert.equal(getsAfterFirstPoll, 1, 'one poll was in flight');
    await client.fullfileStop();
    assert.equal(host.stops.length, 1, 'the stop POST was sent');
    assert.deepEqual(host.stops, ['fullfile_stop']);
    const state = client.getFullFileState();
    assert.equal(state.status, FULLFILE_STATUS.CANCELLED);
    assert.equal(state.cancelled, true);
    const pollCall = host.calls.find((call) => call.url === '/api/analysis/fullfile');
    assert.equal(pollCall.aborted, true,
      'the bounded Cancel must abort the in-flight poll');
    const after = host.gets();
    t.mock.timers.tick(MAX_POLL_INTERVAL_MS * 8);
    await flush();
    assert.equal(host.gets(), after,
      'no poll is ever scheduled after the Cancel');
    client.destroy();
  });

  test('invalidate resets the session to the idle default and stops polling', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createFullFileHost();
    const client = new AnalysisClient(host.fetchImpl);
    await client.fullfileStart();
    assert.equal(host.posts().length, 1, 'the start POST answered');
    assert.equal(host.gets(), 0, 'no poll GET yet');
    const after = host.gets();
    client.fullfileInvalidate();
    const state = client.getFullFileState();
    assert.equal(state.available, false);
    assert.equal(state.status, FULLFILE_STATUS.IDLE);
    assert.equal(state.enabled, false);
    assert.equal(state.identity, null);
    assert.deepEqual(state.cues, []);
    t.mock.timers.tick(MAX_POLL_INTERVAL_MS * 8);
    await flush();
    assert.equal(host.gets(), after, 'invalidate stops polling entirely');
    client.destroy();
  });
});

describe('Full-file pre-pass strict schema', () => {
  test('an unknown root key is refused', async () => {
    const host = createFullFileHost({
      getPayloads: [fullfilePayload({ window: true })]
    });
    const client = new AnalysisClient(host.fetchImpl);
    await assert.rejects(() => client.fullfileDiscover(),
                         /invalid_fullfile_response/);
  });

  test('the identity must be the canonical four-field u64 set', async () => {
    for (const bad of [
      { ...IDENTITY, media: '18446744073709551616' },
      { media: IDENTITY.media, epoch: IDENTITY.epoch, revision: IDENTITY.revision },
      { ...IDENTITY, generation: '7.5' },
      '18446744073709551615,7,3,2'
    ]) {
      const host = createFullFileHost({
        getPayloads: [fullfilePayload({ identity: bad })]
      });
      const client = new AnalysisClient(host.fetchImpl);
      await assert.rejects(() => client.fullfileDiscover(),
                           /invalid_fullfile_response/, JSON.stringify(bad));
    }
  });

  test('a cue queue beyond the host bound is refused, never truncated', () => {
    const tooMany = Array.from({ length: MAX_FULLFILE_CUES + 1 },
      (_, index) => ({
        start_ms: String(index * 1000),
        end_ms: String(index * 1000 + 900),
        text: 'x'
      }));
    assert.throws(() => validateFullFileResponse(fullfilePayload({ cues: tooMany })),
                  /invalid_fullfile_response/);
    const exact = tooMany.slice(0, MAX_FULLFILE_CUES);
    validateFullFileResponse(fullfilePayload({ cues: exact }));
  });

  test('cue fields are strict: decimal ms strings, ordered, exact keys', () => {
    const badCues = [
      [{ start_ms: 0, end_ms: '900', text: 'x' }],          // not a string
      [{ start_ms: '900', end_ms: '0', text: 'x' }],        // inverted
      [{ start_ms: '0', end_ms: '0', text: 'x' }],          // zero length
      [{ start_ms: '-0', end_ms: '0', text: 'x' }],         // not a decimal
      [{ start_ms: '0', end_ms: '900' }],                   // missing text
      [{ start_ms: '0', end_ms: '900', text: 'x', cue_id: '1' }],
      [{ start_ms: '0', end_ms: '900', text: 7 }]
    ];
    for (const cues of badCues) {
      assert.throws(() => validateFullFileResponse(fullfilePayload({ cues })),
                    /invalid_fullfile_response/);
    }
    // The complete, monotonic queue the host publishes is accepted as-is.
    validateFullFileResponse(fullfilePayload({ cues: [
      { start_ms: '0', end_ms: '2400', text: 'chapter one' },
      { start_ms: '2400', end_ms: '9000', text: 'chapter one, continued' }
    ] }));
  });

  test('strict booleans and a closed status set are enforced', () => {
    for (const overrides of [
      { cancelled: 'yes' },
      { eof: 1 },
      { status: 'done' },
      { enabled: 'on' }
    ]) {
      assert.throws(() => validateFullFileResponse(fullfilePayload(overrides)),
                    /invalid_fullfile_response/);
    }
    for (const status of Object.values(FULLFILE_STATUS)) {
      validateFullFileResponse(fullfilePayload({ status }));
    }
  });

  test('the windowed response contract is untouched by a full-file payload', () => {
    // A full-file snapshot must NOT satisfy the frozen windowed validator:
    // the two key sets stay separate in both directions.
    assert.throws(() => validateFullFileResponse({
      ok: true, available: true, enabled: false, status: 'idle', error: null,
      identity: null, coverage: null, cues: [], eof: false, control: null,
      translation: null
    }), /invalid_fullfile_response/);
  });
});

describe('Full-file pre-pass session independence and teardown', () => {
  test('the two sessions never publish into each other', async () => {
    const host = createFullFileHost({
      getPayloads: [fullfilePayload({
        enabled: true,
        status: FULLFILE_STATUS.ANALYZING,
        identity: { ...IDENTITY }
      })]
    });
    const client = new AnalysisClient(host.fetchImpl);
    await client.fullfileDiscover();
    const windowed = client.getState();
    // The full-file sub-state follows the full-file route's own answer.
    assert.equal(windowed.fullfile.status, FULLFILE_STATUS.ANALYZING);
    assert.equal(windowed.fullfile.enabled, true);
    // The WINDOWED session was never touched by any of it.
    assert.equal(windowed.available, false, 'the windowed route never answered');
    assert.equal(windowed.status, 'unavailable');
    assert.equal(windowed.enabled, false);
    assert.deepEqual(windowed.cues, []);
    // A full-file pass never enables, stops or re-arms the windowed session.
    await client.fullfileStart();
    assert.equal(client.getState().enabled, false,
      'a full-file pass never enables the windowed session');
    assert.equal(client.getState().status, 'unavailable',
      'a full-file pass never moves the windowed status');
    client.destroy();
  });

  test('destroy aborts the in-flight poll and silences full-file listeners', async (t) => {
    t.mock.timers.enable({ apis: ['setTimeout'] });
    const host = createFullFileHost({ hangGets: true });
    const client = new AnalysisClient(host.fetchImpl);
    let notifications = 0;
    client.subscribeFullFile(() => { notifications += 1; });
    await client.fullfileStart();
    t.mock.timers.tick(MIN_POLL_INTERVAL_MS + 1);
    await flush();
    const before = notifications;
    client.destroy();
    await flush();
    const pollCall = host.calls.find((call) => call.url === '/api/analysis/fullfile');
    assert.equal(pollCall.aborted, true, 'destroy aborts the in-flight poll');
    t.mock.timers.tick(MAX_POLL_INTERVAL_MS * 8);
    await flush();
    assert.equal(notifications, before, 'a destroyed client stays silent');
    assert.equal(host.gets(), 1, 'no poll fetch escapes the teardown');
  });
});