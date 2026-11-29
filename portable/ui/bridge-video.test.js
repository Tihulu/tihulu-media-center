/**
 * Bridge Client Video Event Correlation Tests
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

describe('Bridge Client - Video Event Correlation', () => {
  test('handleVideoPlay sends play command', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test'); fetchImpl.clearCallLog();
    bridge.handleVideoPlay('blob:test'); await Promise.resolve();
    const log = fetchImpl.getCallLog(); assert.strictEqual(log.length, 1); assert.strictEqual(log[0].options.body, JSON.stringify({ command: 'play', args: [] }));
  });

  // Migrated (rework checkpoint, 2026-11-29): the pause event maps through
  // the tracked backend state; set it to playing before pausing.
  test('handleVideoPause sends pause command', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test'); bridge._backendState = 'playing'; fetchImpl.clearCallLog();
    bridge.handleVideoPause('blob:test'); await Promise.resolve();
    const log = fetchImpl.getCallLog(); assert.strictEqual(log.length, 1); assert.strictEqual(log[0].options.body, JSON.stringify({ command: 'pause', args: [] }));
  });

  test('ignores video events for stale srcToken', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test'); fetchImpl.clearCallLog();
    bridge.handleVideoPlay('blob:old'); bridge.handleVideoPause('blob:old'); await Promise.resolve();
    const log = fetchImpl.getCallLog(); assert.strictEqual(log.length, 0);
  });
});