/**
 * Bridge Client Concurrent Operations Tests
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

describe('Bridge Client - Concurrent Operations', () => {
  test('reopen after stop creates new mediaId', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test1.mp4' }, 'blob:test1'); const id1 = bridge.getStatus().mediaId; await bridge.stop();
    await bridge.open({ name: 'test2.mp4' }, 'blob:test2'); const id2 = bridge.getStatus().mediaId;
    assert.notStrictEqual(id1, id2); assert.strictEqual(BigInt(id2), BigInt(id1) + 1n);
  });

  test('seek during playback sends seek command', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test'); fetchImpl.clearCallLog();
    await bridge.seek(3000);
    const log = fetchImpl.getCallLog(); assert.strictEqual(log.length, 1); assert.strictEqual(log[0].options.body, JSON.stringify({ command: 'seek', args: ['3000'] }));
  });

  test('stop clears awaiting command map', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test'); await bridge.play(); await bridge.stop();
    assert.strictEqual(bridge._awaitingCommandIds.size, 0);
  });
});