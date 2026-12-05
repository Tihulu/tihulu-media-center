/**
 * Functional Adapter Tests — TIHULU Portable UI bridge client
 *
 * These exercise the client against a single stateful mock host that
 * mirrors the real portable/host/server.py contract (request_ids assigned
 * and echoed by the host from its own counter, GET /api/state also
 * consuming one, full response schema). They prove the shipped client
 * implementation, not a replica: the retired duplicated bridge.test.js
 * monkey-patched BridgeClient.stop with a copy of the client's own logic,
 * so its assertions never ran against the shipped code. Its per-concern
 * assertions live in the bridge-*.test.js files and bridge-cleanup.test.js.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { BridgeClient, MAX_QUEUE_SIZE } from './bridge-client.js';

/**
 * Stateful mock host. Options:
 *   hang: Set of commands whose POST never settles until aborted
 *         (honors the abort signal, like a real fetch).
 *   failWith: { status, payload } returned for the first matching command.
 *   startRequestId: host counter offset (tests divergence from 1).
 */
function createHost(options = {}) {
  const hang = options.hang || new Set();
  const calls = [];
  let requestId = options.startRequestId || 0;
  let failOnce = options.failWith ? true : false;

  const fetchImpl = async (url, o = {}) => {
    const method = o.method || 'GET';
    const headers = { ...(o.headers || {}) };
    let command = null;
    if (o.body) command = JSON.parse(o.body).command;
    const entry = { method, url, headers, command, body: o.body || null, id: null };
    calls.push(entry);
    const respond = (status, payload) => {
      requestId += 1;
      entry.id = String(requestId);
      return {
        ok: status < 400,
        status,
        json: () => Promise.resolve({ request_id: String(requestId), ...payload })
      };
    };
    if (failOnce && (command === options.failWith.command || method === 'GET')) {
      failOnce = false;
      return respond(503, { ok: false, error: 'backend_unavailable' });
    }
    if (command !== null && hang.has(command)) {
      return new Promise((resolve, reject) => {
        if (o.signal.aborted) { const err = new Error('Aborted'); err.name = 'AbortError'; reject(err); return; }
        o.signal.addEventListener('abort', () => {
          const err = new Error('Aborted'); err.name = 'AbortError'; reject(err);
        }, { once: true });
      });
    }
    const state = command === 'open' ? 'idle' : (command === 'stop' ? 'idle' : 'playing');
    return respond(200, {
      ok: true,
      state,
      media: null,
      epoch: '1',
      revision: '0',
      generation: state === 'idle' ? '0' : '2',
      playhead_ms: '0',
      exhausted: false,
      actions: { pause: false, resume: false, cancel_analysis: false, clear_cues: false }
    });
  };
  fetchImpl.calls = () => calls;
  fetchImpl.hostRequestId = () => requestId;
  return fetchImpl;
}

const okPayload = (command, requestId) => ({
  ok: true,
  request_id: String(requestId),
  state: command === 'open' ? 'idle' : 'playing',
  media: null,
  epoch: '1',
  revision: '0',
  generation: '2',
  playhead_ms: '0',
  exhausted: false,
  actions: { pause: false, resume: false, cancel_analysis: false, clear_cues: false }
});

describe('Bridge adapter against a host-shaped mock', () => {
  test('actual POST payloads for open/stop/appearance', async () => {
    const host = createHost();
    const bridge = new BridgeClient(host);
    await bridge.open({ name: 'a.mp4' }, 'blob:a');
    const mediaId = bridge.getStatus().mediaId;
    await bridge.appearance({ size: 150, color: '#ff0000' });
    await bridge.stop();
    const posted = host.calls().filter((c) => c.method === 'POST');
    assert.deepStrictEqual(posted.map((c) => c.command), ['open', 'appearance', 'stop']);
    for (const call of posted) {
      assert.strictEqual(call.url, '/api/command');
      assert.strictEqual(call.headers['X-Tihulu-Client'], '1');
      assert.strictEqual(call.headers['Content-Type'], 'application/json');
    }
    assert.deepStrictEqual(JSON.parse(posted[0].body), { command: 'open', args: [mediaId] });
    assert.deepStrictEqual(JSON.parse(posted[1].body), { command: 'appearance', args: [] });
    assert.deepStrictEqual(JSON.parse(posted[2].body), { command: 'stop', args: [] });
  });

  test('host request ids are echoed, not confused with local counters', async () => {
    const host = createHost({ startRequestId: 41 });
    const bridge = new BridgeClient(host);
    const opened = await bridge.open({ name: 'a.mp4' }, 'blob:a');
    // The host owns request_id; a diverging counter must not fail requests.
    assert.strictEqual(opened.data.request_id, '42');
    const played = await bridge.play();
    assert.strictEqual(played.data.request_id, '43');
    assert.strictEqual(played.requestId, '2'); // local correlation id, POST #2
    await bridge.stop();
  });

  test('serialized stop during in-flight request: aborted work, then ordered stop', async () => {
    const host = createHost({ hang: new Set(['play']) });
    const bridge = new BridgeClient(host);
    await bridge.open({ name: 'a.mp4' }, 'blob:a');
    const playPromise = bridge.play();
    let settleState = 'pending';
    playPromise.then(() => { settleState = 'resolved'; }, () => { settleState = 'rejected'; });
    await Promise.resolve();
    await bridge.stop();
    assert.strictEqual(settleState, 'rejected', 'owned in-flight play must settle');
    const posted = host.calls().filter((c) => c.method === 'POST');
    assert.deepStrictEqual(posted.map((c) => c.command), ['open', 'play', 'stop']);
    // The stop POST only happened after the aborted play had settled, so
    // the queue never overlapped two requests.
    assert.strictEqual(posted[2].id, '2');
    assert.strictEqual(bridge.getStatus().mediaId, null);
    await assert.rejects(bridge.play(), /No media loaded/);
  });

  test('reopen yields the latest media identity and response', async () => {
    const host = createHost();
    const bridge = new BridgeClient(host);
    const first = await bridge.open({ name: 'a.mp4' }, 'blob:a');
    assert.strictEqual(first.data.request_id, '1');
    await bridge.stop();
    const firstMedia = bridge.getStatus().mediaId;
    const second = await bridge.open({ name: 'b.mp4' }, 'blob:b');
    assert.strictEqual(second.data.request_id, '3');
    assert.ok(bridge.getStatus().mediaId);
    assert.notStrictEqual(bridge.getStatus().mediaId, firstMedia);
    assert.strictEqual(bridge.getStatus().srcToken, 'blob:b');
    const posted = host.calls().filter((c) => c.method === 'POST');
    assert.deepStrictEqual(posted.map((c) => c.command), ['open', 'stop', 'open']);
    assert.deepStrictEqual(JSON.parse(posted[2].body),
      { command: 'open', args: [bridge.getStatus().mediaId] });
    await bridge.stop();
  });

  test('queue pressure: one in flight, MAX_QUEUE_SIZE pending, next rejected, all settle', async () => {
    const host = createHost({ hang: new Set(['play']) });
    const bridge = new BridgeClient(host);
    await bridge.open({ name: 'a.mp4' }, 'blob:a');
    const inflight = bridge._enqueueCommand('play', []);
    const queued = [];
    for (let i = 0; i < MAX_QUEUE_SIZE; i += 1) queued.push(bridge._enqueueCommand('pause', []));
    const overflow = bridge._enqueueCommand('resume', []);
    await assert.rejects(overflow, /Command queue full/);
    const tracked = [inflight, ...queued].map((p) => p.then(() => 'ok', () => 'err'));
    await bridge.stop();
    // Everything settles: the aborted in-flight request and every stale
    // queued request, with no unhandled rejection.
    assert.deepStrictEqual(await Promise.all(tracked),
      Array(MAX_QUEUE_SIZE + 1).fill('err'));
    assert.strictEqual(bridge._commandQueue.length, 0);
  });

  test('position updates coalesce to one latest pending request', async () => {
    const host = createHost();
    const bridge = new BridgeClient(host);
    await bridge.open({ name: 'a.mp4' }, 'blob:a');
    host.calls().length = 0;
    bridge.handleVideoTimeUpdate(1000, 'blob:a');
    bridge.handleVideoTimeUpdate(1500, 'blob:a');
    bridge.handleVideoTimeUpdate(1800, 'blob:a');
    bridge.handleVideoTimeUpdate(2000, 'blob:stale');
    assert.strictEqual(bridge._pendingPosition.position, '1800');
    await new Promise((resolve) => setTimeout(resolve, 80));
    const positions = host.calls().filter((c) => c.command === 'position');
    assert.strictEqual(positions.length, 1, 'coalesced to one fetch');
    await bridge.stop();
  });

  test('error recovery: server failure rejects, later success reconnects', async () => {
    const host = createHost({ failWith: { command: 'open' } });
    const bridge = new BridgeClient(host);
    await assert.rejects(bridge.open({ name: 'a.mp4' }, 'blob:a'), /Bridge command failed: backend_unavailable/);
    assert.strictEqual(bridge.getStatus().connected, false);
    assert.strictEqual(bridge.getStatus().mediaId, null);
    await bridge.open({ name: 'a.mp4' }, 'blob:a');
    assert.strictEqual(bridge.getStatus().connected, true);
    assert.ok(bridge.getStatus().mediaId);
    await bridge.stop();
  });

  test('schema and precision validation rejects malformed responses', async () => {
    const badEpoch = createHost();
    const epochBridge = new BridgeClient(async (url, o) => {
      if (o.method === 'GET') return { ok: true, json: () => okPayload('state', 9) };
      const body = JSON.parse(o.body);
      const payload = okPayload(body.command, 9);
      payload.epoch = 1; // number instead of u64 decimal string
      return { ok: true, json: () => Promise.resolve(payload) };
    });
    void badEpoch;
    await assert.rejects(epochBridge.open({ name: 'a.mp4' }, 'blob:a'), /invalid_response/);

    const mismatchBridge = new BridgeClient((url, o) => {
      if (o.method === 'GET') return { ok: true, json: () => okPayload('state', 9) };
      const body = JSON.parse(o.body);
      const payload = okPayload(body.command, 9);
      payload.request_id = '007'; // not canonical decimal
      return { ok: true, json: () => Promise.resolve(payload) };
    });
    await assert.rejects(mismatchBridge.open({ name: 'a.mp4' }, 'blob:a'), /invalid_response/);
  });
});