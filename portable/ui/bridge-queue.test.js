/**
 * Bridge Client Command Queue Tests
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { BridgeClient, COMMANDS, MAX_QUEUE_SIZE } from './bridge-client.js';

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

describe('Bridge Client - Command Queue', () => {
  test('enqueues and processes commands sequentially', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    fetchImpl.clearCallLog();
    const p1 = bridge._enqueueCommand(COMMANDS.PLAY, []);
    const p2 = bridge._enqueueCommand(COMMANDS.PAUSE, []);
    const p3 = bridge._enqueueCommand(COMMANDS.STOP, []);
    await Promise.all([p1, p2, p3]);
    const log = fetchImpl.getCallLog();
    assert.strictEqual(log.length, 3);
    assert.strictEqual(log[0].options.body, JSON.stringify({ command: 'play', args: [] }));
    assert.strictEqual(log[1].options.body, JSON.stringify({ command: 'pause', args: [] }));
    assert.strictEqual(log[2].options.body, JSON.stringify({ command: 'stop', args: [] }));
  });

  test('handles command failure and marks disconnected', async () => {
    const fetchImpl = createStubFetch(new Map([['POST /api/command', { ok: false, status: 500, json: { ok: false, error: 'backend_unavailable' } }]]));
    const bridge = makeBridge(fetchImpl);
    let errorCaught = false;
    try { await bridge._enqueueCommand(COMMANDS.PLAY, []); } catch (e) { errorCaught = true; assert.match(e.message, /Bridge command failed/); }
    assert.ok(errorCaught);
    const status = bridge.getStatus();
    assert.strictEqual(status.connected, false);
    assert.match(status.error, /backend_unavailable/);
  });

  test('treats HTTP 200 with ok:false as failure', async () => {
    const fetchImpl = createStubFetch(new Map([['POST /api/command', { ok: true, status: 200, json: { ok: false, error: 'invalid_media_id' } }]]));
    const bridge = makeBridge(fetchImpl);
    let errorCaught = false;
    try { await bridge._enqueueCommand(COMMANDS.PLAY, []); } catch (e) { errorCaught = true; assert.match(e.message, /invalid_media_id/); }
    assert.ok(errorCaught);
    assert.strictEqual(bridge.getStatus().connected, false);
  });

  test('enforces MAX_QUEUE_SIZE limit', () => {
    const testBridge = new BridgeClient(async () => ({ ok: true, json: () => Promise.resolve({ ok: true }) }));
    testBridge._commandQueue.length = MAX_QUEUE_SIZE;
    return assert.rejects(testBridge._enqueueCommand(COMMANDS.PLAY, []), /Command queue full/);
  });

  test('coalesces position updates internally', () => {
    const testBridge = new BridgeClient(async () => ({ ok: true, json: () => Promise.resolve({ ok: true }) }));
    testBridge._mediaId = '1'; testBridge._srcToken = 'blob:test'; testBridge._pendingPosition = null;
    testBridge.handleVideoTimeUpdate(1000, 'blob:test'); assert.strictEqual(testBridge._pendingPosition?.position, '1000');
    testBridge.handleVideoTimeUpdate(1050, 'blob:test'); assert.strictEqual(testBridge._pendingPosition?.position, '1050');
    testBridge.handleVideoTimeUpdate(1100, 'blob:test'); assert.strictEqual(testBridge._pendingPosition?.position, '1100');
  });

  test('ignores position updates for stale srcToken internally', () => {
    const testBridge = new BridgeClient(async () => ({ ok: true, json: () => Promise.resolve({ ok: true }) }));
    testBridge._mediaId = '1'; testBridge._srcToken = 'blob:test'; testBridge._pendingPosition = null;
    testBridge.handleVideoTimeUpdate(1000, 'blob:old'); assert.strictEqual(testBridge._pendingPosition, null);
    testBridge.handleVideoTimeUpdate(1050, 'blob:new'); assert.strictEqual(testBridge._pendingPosition, null);
  });

  // Migrated (rework checkpoint, 2026-11-29): the pause event now maps to a
  // command from the tracked backend state (playing -> pause), so the test
  // states that state; the wire assertions are unchanged.
  // Migrated (rework checkpoint, 2026-11-29): mapped through backend state,
  // the play event while idle takes the initial-play slot in flight and the
  // later pause (backend now playing) queues behind it — same assertions.
  test('handleVideoPlay/Pause fire enqueue with catch', () => {
    const testBridge = new BridgeClient(async () => ({ ok: true, json: () => Promise.resolve({ ok: true }) }));
    testBridge._mediaId = '1'; testBridge._srcToken = 'blob:test'; testBridge._commandQueue = []; testBridge._processing = false;
    testBridge._backendState = 'idle';
    testBridge.handleVideoPlay('blob:test');
    testBridge._backendState = 'playing';
    testBridge.handleVideoPause('blob:test');
    assert.strictEqual(testBridge._commandQueue.length, 1);
    assert.strictEqual(testBridge._commandQueue[0].command, 'pause');
    assert.doesNotThrow(() => testBridge.handleVideoPlay('blob:test'));
    assert.doesNotThrow(() => testBridge.handleVideoPause('blob:test'));
  });
});