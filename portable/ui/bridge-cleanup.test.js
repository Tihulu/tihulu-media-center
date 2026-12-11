/**
 * Bridge Client Server Failure & Cleanup Tests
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

describe('Bridge Client - Server Failure & Cleanup', () => {
  test('stop clears command queue', async () => {
    // Mock-repair note (client rework checkpoint, 2026-11-29): the original
    // test fired enqueue calls without consumers, so their stop-time
    // rejections surfaced as unhandledRejection after the test body ended.
    // The equivalent settlement is now asserted instead of discarded.
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test');
    const settled = [
      bridge._enqueueCommand(COMMANDS.PLAY, []).then(() => 'resolved', () => 'rejected'),
      bridge._enqueueCommand(COMMANDS.PAUSE, []).then(() => 'resolved', () => 'rejected')
    ];
    await bridge.stop();
    assert.strictEqual(bridge._commandQueue.length, 0);
    assert.deepStrictEqual(await Promise.all(settled), ['rejected', 'rejected']);
  });

  test('reopen after stop works', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test1.mp4' }, 'blob:test1'); await bridge.stop(); await bridge.open({ name: 'test2.mp4' }, 'blob:test2');
    assert.ok(bridge.getStatus().mediaId);
  });

  test('after stop, new commands work', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test1.mp4' }, 'blob:test1'); await bridge.stop(); await bridge.open({ name: 'test2.mp4' }, 'blob:test2'); await bridge.play();
    const log = fetchImpl.getCallLog(); const playCalls = log.filter(c => JSON.parse(c.options.body).command === 'play'); assert.strictEqual(playCalls.length, 1);
  });

  // Migrated from the retired duplicated mega-suite bridge.test.js
  // (same assertions, repaired mocks — see notes below).

  test('stop during in-flight request settles gracefully', async () => {
    // Mock-repair note: the original stub held the play response forever
    // and ignored the abort signal, so nothing could settle. A fetch-shaped
    // mock must honor the signal it is given; this one rejects on abort.
    let inflightResolve;
    const fetchImpl = async (url, options) => {
      const body = options ? JSON.parse(options.body) : null;
      if (body && body.command === 'play') {
        return new Promise((resolve, reject) => {
          inflightResolve = resolve;
          if (options.signal.aborted) { const err = new Error('Aborted'); err.name = 'AbortError'; reject(err); return; }
          options.signal.addEventListener('abort', () => { const err = new Error('Aborted'); err.name = 'AbortError'; reject(err); }, { once: true });
        });
      }
      return { ok: true, json: () => Promise.resolve({ ok: true }) };
    };
    const bridge = makeBridge(fetchImpl); await bridge.open({ name: 'test.mp4' }, 'blob:test');
    const playPromise = bridge.play();
    await Promise.resolve(); await bridge.stop();
    inflightResolve({ ok: true, json: () => Promise.resolve({ ok: true }) }); await playPromise.catch(() => {});
    assert.strictEqual(bridge._commandQueue.length, 0); assert.strictEqual(bridge.getStatus().connected, false);
  });

  test('reopen after server failure works', async () => {
    // Mock-repair note: the original stub hardcoded request_id '1' for
    // every open response, which cannot satisfy response correlation. The
    // repaired mock counts responses like the real host does.
    let mockRequestId = 0;
    let failOnce = true;
    const okResponse = () => ({ ok: true, status: 200, json: () => Promise.resolve({ ok: true, request_id: String(++mockRequestId), state: 'idle' }) });
    const fetchImpl = async (url, options) => {
      const body = options ? JSON.parse(options.body) : null;
      if (body && body.command === 'open') {
        if (failOnce) { failOnce = false; mockRequestId += 1; return { ok: true, status: 500, json: () => Promise.resolve({ ok: false, error: 'server_error', request_id: String(mockRequestId) }) }; }
        return okResponse();
      }
      return { ok: true, status: 200, json: () => Promise.resolve({ ok: true, request_id: String(++mockRequestId) }) };
    };
    const bridge = makeBridge(fetchImpl);
    await assert.rejects(bridge.open({ name: 'test.mp4' }, 'blob:test'), /server_error/);
    assert.strictEqual(bridge.getStatus().connected, false);
    await bridge.open({ name: 'test2.mp4' }, 'blob:test2'); assert.ok(bridge.getStatus().mediaId);
    assert.strictEqual(bridge.getStatus().connected, true);
  });
});