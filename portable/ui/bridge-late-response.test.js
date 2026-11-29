/**
 * Bridge Client Late Response Handling Tests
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

describe('Bridge Client - Late Response Handling', () => {
  test('handleBridgeResponse processes ok response', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test');
    const mediaId = bridge.getStatus().mediaId;
    bridge.handleBridgeResponse({ ok: true, request_id: '1', state: 'playing', media: mediaId, epoch: '1', revision: '1', generation: 1, playhead_ms: '0', exhausted: false, actions: { pause: false, resume: false, cancel_analysis: false, clear_cues: false } });
    assert.strictEqual(bridge.getStatus().connected, true);
  });

  // Migrated (rework checkpoint, 2026-11-29): the old assertion compared the
  // host's analysis generation with a UI-local session counter — two
  // different namespaces. The equivalent assertion now uses the only valid
  // staleness signal: a response whose host request_id is not the locally
  // captured one must not reconnect the client.
  test('handleBridgeResponse ignores stale response token', async () => {
    const fetchImpl = createStubFetch(new Map([
      ['POST /api/command', { ok: true, status: 200, json: { ok: true, request_id: '7', state: 'idle' } }]
    ]));
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test');
    bridge._connected = false; bridge._notify();
    bridge.handleBridgeResponse({ ok: true, request_id: '999', state: 'playing', epoch: '1', revision: '1', generation: '2', playhead_ms: '0', exhausted: false, actions: { pause: false, resume: false, cancel_analysis: false, clear_cues: false } });
    assert.strictEqual(bridge.getStatus().connected, false);
    // A response carrying the captured token reconnects (equivalent of the
    // old "current generation processes" direction).
    bridge.handleBridgeResponse({ ok: true, request_id: '7', state: 'playing' });
    assert.strictEqual(bridge.getStatus().connected, true);
  });

  test('handleBridgeResponse processes error response', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    bridge.handleBridgeResponse({ ok: false, request_id: '1', error: 'invalid_media_id' });
    assert.strictEqual(bridge.getStatus().connected, false); assert.match(bridge.getStatus().error, /invalid_media_id/);
  });
});