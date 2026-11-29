/**
 * Bridge Client Connection Status Tests
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { BridgeClient, COMMANDS } from './bridge-client.js';

function createStubFetch(responses = new Map()) {
  let callLog = [];
  const fetchImpl = async (url, options = {}) => {
    callLog.push({ url, options });
    const key = `${options.method || 'GET'} ${url}`;
    // Mock-repair note (client rework checkpoint, 2026-11-29): the stub
    // mixed two response conventions (json as object vs json as function),
    // so the default branch handed back the function itself. Normalized to
    // one shape: json is always an object payload, resolved below.
    const response = responses.get(key) || { ok: true, status: 200, json: { ok: true } };
    const payload = typeof response.json === 'function' ? response.json() : Promise.resolve(response.json || { ok: true });
    const signal = options.signal;
    if (signal) {
      if (signal.aborted) { const err = new Error('Aborted'); err.name = 'AbortError'; throw err; }
      return new Promise((resolve, reject) => { const onAbort = () => { const err = new Error('Aborted'); err.name = 'AbortError'; reject(err); }; signal.addEventListener('abort', onAbort, { once: true }); queueMicrotask(() => { signal.removeEventListener('abort', onAbort); resolve({ ok: response.ok, status: response.status || 200, json: () => payload }); }); });
    }
    return { ok: response.ok, status: response.status || 200, json: () => payload };
  };
  fetchImpl.getCallLog = () => callLog;
  fetchImpl.clearCallLog = () => { callLog = []; };
  return fetchImpl;
}

function makeBridge(fetchImpl) {
  // Mock-repair note (client rework checkpoint, 2026-11-29): earlier
  // revisions monkey-patched BridgeClient.stop with a copy of the client's
  // own teardown logic. That duplicated implementation hid the real stop()
  // and asserted against a replica, not the shipped code. The client now
  // owns stop() itself; these tests exercise that implementation directly.
  return new BridgeClient(fetchImpl);
}

describe('Bridge Client - Connection Status', () => {
  test('successful open notifies subscribers after stop disconnects the prior session', async () => {
    const bridge = makeBridge(createStubFetch());
    const statuses = [];
    bridge.subscribe(status => statuses.push(status.connected));
    await bridge.open({ name: 'synthetic.wav' }, 'blob:synthetic');
    assert.equal(statuses.at(-1), true);
    await bridge.stop();
  });

  test('subscribes to status changes', () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    const statuses = []; const unsubscribe = bridge.subscribe(s => statuses.push(s));
    assert.strictEqual(statuses.length, 1); assert.strictEqual(statuses[0].connected, false);
    unsubscribe(); assert.strictEqual(typeof unsubscribe, 'function'); bridge._notify(); assert.strictEqual(statuses.length, 1);
  });

  test('pollState updates connection status on success', async () => {
    // Mock-repair note (client rework checkpoint, 2026-11-29): the u64
    // counter "generation" was a raw number; the live host emits every u64
    // counter as a decimal string, so the stub now mirrors the real schema.
    const fetchImpl = createStubFetch(new Map([['GET /api/state', { ok: true, json: { ok: true, state: 'playing', media: '1', epoch: '1', revision: '1', generation: '0', playhead_ms: '0', exhausted: false, actions: {} } }]]));
    const bridge = makeBridge(fetchImpl); await bridge.open({ name: 'test.mp4' }, 'blob:test');
    await bridge.pollState(); assert.strictEqual(bridge.getStatus().connected, true);
  });

  test('pollState marks disconnected on failure', async () => {
    const fetchImpl = createStubFetch(new Map([['GET /api/state', { ok: false, status: 503, json: { ok: false, error: 'unavailable' } }]]));
    const bridge = makeBridge(fetchImpl);
    try { await bridge.pollState(); } catch (e) {}
    assert.strictEqual(bridge.getStatus().connected, false);
  });

  test('pollState treats HTTP 200 ok:false as disconnected', async () => {
    const fetchImpl = createStubFetch(new Map([['GET /api/state', { ok: true, status: 200, json: { ok: false, error: 'backend_error' } }]]));
    const bridge = makeBridge(fetchImpl);
    try { await bridge.pollState(); } catch (e) {}
    assert.strictEqual(bridge.getStatus().connected, false);
  });
});
