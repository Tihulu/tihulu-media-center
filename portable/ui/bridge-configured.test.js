/**
 * Functional tests for host-configured media (rework checkpoint 2026-11-29).
 *
 * The old implementation set the session token to the RELATIVE server URL
 * ('/media/<token>') while the video element reports currentSrc as an
 * ABSOLUTE URL, so every play/pause/seek event was filtered out as stale.
 * These tests drive the client against a host-shaped mock and assert the
 * actual wire commands, the absolute same-origin token, the shared opaque
 * id, and that old sources cannot affect a new session.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import {
  BridgeClient, COMMANDS, RESERVED_MEDIA_ID, MEDIA_URL_PATTERN,
  normalizeMediaUrl, validateMediaDescriptor, generateMediaId
} from './bridge-client.js';

const ORIGIN = 'http://127.0.0.1:18764';
const MEDIA_TOKEN = 'A' + 'b'.repeat(31); // opaque, url-safe length
const MEDIA_URL = `/media/${MEDIA_TOKEN}`;

function stubWindow() {
  globalThis.window = { location: { href: `${ORIGIN}/index.html` } };
}

function createHost(descriptor) {
  const commands = [];
  let requestId = 0;
  const fetchImpl = async (url, o = {}) => {
    if (o.method === 'GET' && url === '/api/media') {
      return { ok: true, status: 200, json: () => Promise.resolve(descriptor) };
    }
    requestId += 1;
    const body = JSON.parse(o.body);
    commands.push(body);
    const state = body.command === 'open' ? 'idle' : body.command === 'pause'
      ? 'user_paused' : 'playing';
    return {
      ok: true, status: 200,
      json: () => Promise.resolve({
        ok: true, request_id: String(requestId), state,
        media: body.command === 'open' ? body.args[0] : null,
        epoch: '1', revision: '0', generation: '2', playhead_ms: '0',
        exhausted: false,
        actions: { pause: false, resume: false, cancel_analysis: false, clear_cues: false }
      })
    };
  };
  fetchImpl.commands = () => commands;
  return fetchImpl;
}

const availableDescriptor = () => ({
  available: true, url: MEDIA_URL,
  media_id: RESERVED_MEDIA_ID, label: 'Configured local media'
});

const wait = (ms = 10) => new Promise((r) => setTimeout(r, ms));

describe('Bridge configured media discovery', () => {
  test('valid descriptor is accepted and normalized same-origin', async () => {
    stubWindow();
    const bridge = new BridgeClient(createHost(availableDescriptor()));
    const availability = [];
    bridge.subscribe(status => availability.push(status.configuredAvailable));
    const fetched = await bridge.fetchConfiguredMedia();
    assert.strictEqual(fetched.available, true);
    const configured = bridge.getConfiguredMedia();
    assert.strictEqual(configured.mediaUrl, `${ORIGIN}${MEDIA_URL}`);
    assert.strictEqual(configured.mediaId, RESERVED_MEDIA_ID);
    assert.strictEqual(bridge.getStatus().configuredAvailable, true);
    assert.strictEqual(availability.at(-1), true);
    await bridge.stop();
  });

  test('absent descriptor disables configured media', async () => {
    stubWindow();
    const bridge = new BridgeClient(createHost({ available: false }));
    const fetched = await bridge.fetchConfiguredMedia();
    assert.strictEqual(fetched.available, false);
    assert.strictEqual(bridge.getConfiguredMedia().available, false);
    await bridge.stop();
  });

  test('malformed descriptors fail closed', () => {
    assert.throws(() => validateMediaDescriptor({ available: true, url: '/api/x', media_id: '1', label: 'x' }));
    assert.throws(() => validateMediaDescriptor({ ok: true, available: true, url: '/media/short', media_id: '1', label: 'x' }));
    assert.throws(() => validateMediaDescriptor({ ok: true, available: true, url: MEDIA_URL, media_id: 'notanumber', label: 'x' }));
    assert.throws(() => validateMediaDescriptor({ ok: true, available: true, url: MEDIA_URL, media_id: String(1n << 64n), label: 'x' }));
    assert.throws(() => validateMediaDescriptor({ ok: true, available: true, url: MEDIA_URL, media_id: RESERVED_MEDIA_ID, label: 5 }));
    assert.deepStrictEqual(validateMediaDescriptor({ ok: true, available: false }), { available: false });
    assert.ok(MEDIA_URL_PATTERN.test(MEDIA_URL));
  });

  test('foreign or non-relative media URLs are rejected', () => {
    stubWindow();
    assert.throws(() => normalizeMediaUrl('http://evil.example/media/x' + 'b'.repeat(31)), /same-origin/);
    assert.throws(() => normalizeMediaUrl('data:text/plain,hi'), /same-origin/);
    assert.strictEqual(normalizeMediaUrl(MEDIA_URL), `${ORIGIN}${MEDIA_URL}`);
  });
});

describe('Bridge configured media lifecycle', () => {
  test('open sends the server opaque id and tracks the absolute URL', async () => {
    stubWindow();
    const host = createHost(availableDescriptor());
    const bridge = new BridgeClient(host);
    await bridge.fetchConfiguredMedia();
    await bridge.openConfiguredMedia();
    assert.deepStrictEqual(host.commands(), [{ command: 'open', args: [RESERVED_MEDIA_ID] }]);
    assert.strictEqual(bridge.getStatus().mediaId, RESERVED_MEDIA_ID);
    assert.strictEqual(bridge.getStatus().srcToken, `${ORIGIN}${MEDIA_URL}`);
    assert.strictEqual(bridge.getStatus().mediaMode, 'configured');
    assert.strictEqual(bridge.isConfiguredMedia(), true);
    await bridge.stop();
  });

  test('absolute token events dispatch; the old relative token is stale', async () => {
    stubWindow();
    const host = createHost(availableDescriptor());
    const bridge = new BridgeClient(host);
    await bridge.fetchConfiguredMedia();
    await bridge.openConfiguredMedia();
    host.commands().length = 0;
    // The element reports currentSrc as the absolute URL.
    bridge.handleVideoPlay(`${ORIGIN}${MEDIA_URL}`);
    await wait();
    assert.deepStrictEqual(host.commands(), [{ command: 'play', args: [] }]);
    // The old relative path can never affect the new session.
    bridge.handleVideoPause(MEDIA_URL);
    bridge.handleVideoSeeked(MEDIA_URL, 5000);
    await wait();
    assert.deepStrictEqual(host.commands(), [{ command: 'play', args: [] }]);
    // The absolute URL seeks once with the real target.
    bridge.handleVideoSeeked(`${ORIGIN}${MEDIA_URL}`, 12000);
    await wait();
    assert.deepStrictEqual(host.commands().slice(1), [{ command: 'seek', args: ['12000'] }]);
    await bridge.stop();
  });

  test('switching to a browser file invalidates configured media state', async () => {
    stubWindow();
    const host = createHost(availableDescriptor());
    const bridge = new BridgeClient(host);
    await bridge.fetchConfiguredMedia();
    await bridge.openConfiguredMedia();
    await bridge.open({ name: 'a.mp4' }, 'blob:http-127-0-0-1-18764/abc');
    assert.strictEqual(bridge.getStatus().mediaMode, 'file');
    assert.strictEqual(bridge.isConfiguredMedia(), false);
    host.commands().length = 0;
    // The configured media URL no longer affects the new session.
    bridge.handleVideoPlay(`${ORIGIN}${MEDIA_URL}`);
    bridge.handleVideoSeeked(`${ORIGIN}${MEDIA_URL}`, 100);
    await wait();
    assert.deepStrictEqual(host.commands(), []);
    await bridge.stop();
  });

  test('browser-file ids never reach the reserved identity', () => {
    for (let i = 0; i < 50; i += 1) {
      const id = generateMediaId();
      assert.notStrictEqual(id, RESERVED_MEDIA_ID);
      assert.ok(BigInt(id) < 18446744073709551615n);
    }
  });
});
