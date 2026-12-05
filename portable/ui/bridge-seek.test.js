/**
 * Regression tests for the real-browser findings (rework checkpoint 2026-11-29):
 *   1. Native seeks must produce exactly one epoch-advancing discontinuity
 *      (the old handleVideoSeeked was a no-op, so the Rust epoch and the
 *      playhead never followed the element).
 *   2. Normal position events must never look like a seek.
 *   3. While a discontinuity is outstanding, position coalescing stays
 *      bounded to a single sample and resumes afterwards.
 *   4. The play event maps to initial play vs resume from the tracked
 *      backend state (the core only accepts StartPlayback from idle).
 * Commands are asserted on the actual wire body against a stateful host.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { BridgeClient, COMMANDS, playIntentFor, pauseIntentFor } from './bridge-client.js';

/** Host-shaped stub: honours abort, echoes host request ids, engine states. */
function createHost() {
  const commands = [];
  let requestId = 0;
  const fetchImpl = async (url, o = {}) => {
    let command = null;
    if (o.body) command = JSON.parse(o.body).command;
    commands.push(command);
    requestId += 1;
    const nextState = () => {
      if (command === 'open') return 'idle';
      if (command === 'play' || command === 'resume') return 'playing';
      if (command === 'pause') return 'user_paused';
      return 'idle';
    };
    return {
      ok: true,
      status: 200,
      json: () => Promise.resolve({
        ok: true, request_id: String(requestId), state: nextState(),
        media: null, epoch: '1', revision: '0', generation: '2',
        playhead_ms: '0', exhausted: false,
        actions: { pause: false, resume: false, cancel_analysis: false, clear_cues: false }
      })
    };
  };
  fetchImpl.commands = () => commands;
  fetchImpl.hostRequestId = () => requestId;
  return fetchImpl;
}

describe('Bridge seek regression (native element discontinuities)', () => {
  test('seeking/seeked produce exactly one seek with the committed target', async () => {
    const host = createHost();
    const bridge = new BridgeClient(host);
    await bridge.open({ name: 'a.mp4' }, 'blob:a');
    host.commands().length = 0;
    bridge.handleVideoSeeking('blob:a');
    bridge.handleVideoSeeked('blob:a', 10000);
    await new Promise((r) => setTimeout(r, 10));
    assert.deepStrictEqual(host.commands(), ['seek']);
    await bridge.stop();
  });

  test('a seek burst behind an in-flight seek coalesces to one more command', async () => {
    // Two seeked events are two real discontinuities, but the burst arrives
    // while the first is still in flight: the extra queued item must carry
    // only the latest target, never one command per event.
    const host = createHost();
    const bridge = new BridgeClient(host);
    await bridge.open({ name: 'a.mp4' }, 'blob:a');
    host.commands().length = 0;
    bridge.handleVideoSeeked('blob:a', 10000); // starts in flight
    bridge.handleVideoSeeked('blob:a', 20000); // queued behind it
    bridge.handleVideoSeeked('blob:a', 30000); // replaces the queued target
    const queued = () => bridge._commandQueue.filter((i) => i.command === 'seek')[0];
    assert.deepStrictEqual(queued().args, ['30000']);
    await new Promise((r) => setTimeout(r, 30));
    assert.deepStrictEqual(host.commands(), ['seek', 'seek']);
    await bridge.stop();
  });

  test('queued seek args stay current until it starts (coalescing window)', async () => {
    const host = createHost();
    const bridge = new BridgeClient(host);
    await bridge.open({ name: 'a.mp4' }, 'blob:a');
    bridge.handleVideoSeeked('blob:a', 1000);
    bridge.handleVideoSeeked('blob:a', 2000);
    bridge.handleVideoSeeked('blob:a', 2500);
    const queued = () => bridge._commandQueue.filter((i) => i.command === 'seek')[0];
    // exactly one queued discontinuity, carrying the newest target
    assert.strictEqual(bridge._commandQueue.filter((i) => i.command === 'seek').length, 1);
    assert.deepStrictEqual(queued().args, ['2500']);
    await new Promise((r) => setTimeout(r, 30));
    await bridge.stop();
  });

  test('normal position updates never enqueue a seek', async () => {
    const host = createHost();
    const bridge = new BridgeClient(host);
    await bridge.open({ name: 'a.mp4' }, 'blob:a');
    host.commands().length = 0;
    bridge.handleVideoTimeUpdate(1000, 'blob:a');
    bridge.handleVideoTimeUpdate(1100, 'blob:a');
    await new Promise((r) => setTimeout(r, 80));
    assert.deepStrictEqual(host.commands(), ['position']);
    await bridge.stop();
  });

  test('position samples during a seek collapse to one bounded slot, then resume', async () => {
    const host = createHost();
    const bridge = new BridgeClient(host);
    await bridge.open({ name: 'a.mp4' }, 'blob:a');
    host.commands().length = 0;
    bridge.handleVideoSeeking('blob:a');
    bridge.handleVideoTimeUpdate(3000, 'blob:a');
    bridge.handleVideoTimeUpdate(3500, 'blob:a');
    assert.strictEqual(bridge._positionSample.position, '3500');
    bridge.handleVideoSeeked('blob:a', 10000);
    await new Promise((r) => setTimeout(r, 120));
    // The discontinuity goes first; the single sampled position follows.
    assert.deepStrictEqual(host.commands().slice(0, 2), ['seek', 'position']);
    await bridge.stop();
  });

  test('stale srcToken seeks are dropped', async () => {
    const host = createHost();
    const bridge = new BridgeClient(host);
    await bridge.open({ name: 'a.mp4' }, 'blob:a');
    host.commands().length = 0;
    bridge.handleVideoSeeked('blob:old', 10000);
    await new Promise((r) => setTimeout(r, 20));
    assert.deepStrictEqual(host.commands(), []);
    await bridge.stop();
  });
});

describe('Bridge play/resume mapping regression', () => {
  test('pure helper mapping', () => {
    assert.strictEqual(playIntentFor(null), 'play');
    assert.strictEqual(playIntentFor('idle'), 'play');
    assert.strictEqual(playIntentFor('playing'), null);
    assert.strictEqual(playIntentFor('user_paused'), 'resume');
    assert.strictEqual(playIntentFor('analysis_held'), 'resume');
    assert.strictEqual(pauseIntentFor('playing'), 'pause');
    assert.strictEqual(pauseIntentFor('analysis_held'), 'pause');
    assert.strictEqual(pauseIntentFor('user_paused'), null);
    assert.strictEqual(pauseIntentFor('idle'), null);
    assert.strictEqual(pauseIntentFor(null), null);
  });

  test('initial play after open sends play; replay sends resume (real wire)', async () => {
    const host = createHost();
    const bridge = new BridgeClient(host);
    await bridge.open({ name: 'a.mp4' }, 'blob:a');
    host.commands().length = 0;
    bridge.handleVideoPlay('blob:a');
    assert.strictEqual(bridge._backendState, 'idle');
    await new Promise((r) => setTimeout(r, 10));
    assert.deepStrictEqual(host.commands(), ['play']);
    assert.strictEqual(bridge._backendState, 'playing');
    bridge.handleVideoPause('blob:a');
    await new Promise((r) => setTimeout(r, 10));
    assert.deepStrictEqual(host.commands(), ['play', 'pause']);
    bridge.handleVideoPlay('blob:a'); // Rust is user_paused: must resume
    await new Promise((r) => setTimeout(r, 10));
    assert.deepStrictEqual(host.commands(), ['play', 'pause', 'resume']);
    assert.strictEqual(bridge._backendState, 'playing');
    bridge.handleVideoPlay('blob:a'); // already playing: no redundant command
    await new Promise((r) => setTimeout(r, 10));
    assert.deepStrictEqual(host.commands(), ['play', 'pause', 'resume']);
    await bridge.stop();
  });
});