/**
 * Bridge Client Media Lifecycle Tests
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

describe('Bridge Client - Media Lifecycle', () => {
  test('open generates mediaId and sends open command', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    const blobUrl = 'blob:test';
    await bridge.open({ name: 'test.mp4' }, blobUrl);
    const status = bridge.getStatus();
    assert.ok(status.mediaId); assert.strictEqual(status.srcToken, blobUrl);
    const log = fetchImpl.getCallLog();
    assert.strictEqual(log.length, 1);
    assert.strictEqual(log[0].options.body, JSON.stringify({ command: 'open', args: [status.mediaId] }));
  });

  test('open calls stop and awaits it', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test1.mp4' }, 'blob:test1');
    const id1 = bridge.getStatus().mediaId; fetchImpl.clearCallLog();
    await bridge.open({ name: 'test2.mp4' }, 'blob:test2');
    const log = fetchImpl.getCallLog();
    const stopCall = log.find(c => JSON.parse(c.options.body).command === 'stop');
    assert.ok(stopCall); assert.strictEqual(JSON.parse(stopCall.options.body).args.length, 0);
  });

  test('stop clears mediaId and srcToken', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test');
    await bridge.stop();
    const status = bridge.getStatus();
    assert.strictEqual(status.mediaId, null); assert.strictEqual(status.srcToken, null); assert.strictEqual(status.connected, false);
  });

  test('stop sends stop command with empty args', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test'); fetchImpl.clearCallLog();
    await bridge.stop();
    const log = fetchImpl.getCallLog();
    const stopCall = log.find(c => JSON.parse(c.options.body).command === 'stop');
    assert.ok(stopCall); assert.strictEqual(JSON.parse(stopCall.options.body).args.length, 0);
  });

  test('stop settles pending promises', async () => {
    // Mock-repair note (client rework checkpoint, 2026-11-29): the original
    // stub never resolved and ignored the abort signal, so it could not
    // settle and deadlocked stop(). A fetch-shaped mock must honor the
    // signal it is given; this one now rejects on abort like a real fetch.
    let resolveFetch;
    const fetchImpl = async (url, options) => {
      const body = options ? JSON.parse(options.body) : null;
      // Mock-repair note (client rework checkpoint, 2026-11-29): the
      // original stub also hung the open command, so bridge.open() never
      // returned and the test could not reach its stop scenario. The real
      // host answers open immediately; only play/pause are held back.
      if (body && (body.command === 'stop' || body.command === 'open')) {
        return { ok: true, json: () => Promise.resolve({ ok: true }) };
      }
      return new Promise((resolve, reject) => {
        resolveFetch = resolve;
        if (options && options.signal) {
          if (options.signal.aborted) { const err = new Error('Aborted'); err.name = 'AbortError'; reject(err); return; }
          options.signal.addEventListener('abort', () => { const err = new Error('Aborted'); err.name = 'AbortError'; reject(err); }, { once: true });
        }
      });
    };
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test');
    const p1 = bridge._enqueueCommand(COMMANDS.PLAY, []);
    const p2 = bridge._enqueueCommand(COMMANDS.PAUSE, []);
    await bridge.stop();
    let rejected1 = false, rejected2 = false;
    try { await p1; } catch { rejected1 = true; }
    try { await p2; } catch { rejected2 = true; }
    assert.ok(rejected1); assert.ok(rejected2); assert.strictEqual(bridge._commandQueue.length, 0);
  });

  test('play/pause/resume require media loaded', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await assert.rejects(bridge.play(), /No media loaded/);
    await assert.rejects(bridge.pause(), /No media loaded/);
    await assert.rejects(bridge.resume(), /No media loaded/);
  });

  test('seek validates position and sends seek command', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test'); fetchImpl.clearCallLog();
    await bridge.seek(5000);
    const log = fetchImpl.getCallLog();
    assert.strictEqual(log.length, 1);
    assert.strictEqual(log[0].options.body, JSON.stringify({ command: 'seek', args: ['5000'] }));
  });

  test('seek rejects invalid position', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test');
    await assert.rejects(bridge.seek(-1), /Invalid position/);
    await assert.rejects(bridge.seek(1.5), /Invalid position/);
  });

  test('appearance sends empty args (cosmetic preview only)', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test.mp4' }, 'blob:test'); fetchImpl.clearCallLog();
    await bridge.appearance({ size: 150, color: '#ff0000', backing: 'box', position: 'top' });
    const log = fetchImpl.getCallLog();
    assert.strictEqual(log.length, 1);
    const body = JSON.parse(log[0].options.body);
    assert.strictEqual(body.command, 'appearance'); assert.deepStrictEqual(body.args, []);
  });

  test('subsequent open increments mediaId', async () => {
    const fetchImpl = createStubFetch();
    const bridge = makeBridge(fetchImpl);
    await bridge.open({ name: 'test1.mp4' }, 'blob:test1');
    const id1 = bridge.getStatus().mediaId; await bridge.stop();
    await bridge.open({ name: 'test2.mp4' }, 'blob:test2');
    const id2 = bridge.getStatus().mediaId;
    assert.notStrictEqual(id1, id2); assert.strictEqual(BigInt(id2), BigInt(id1) + 1n);
  });
});