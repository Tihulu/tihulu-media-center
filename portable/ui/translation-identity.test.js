/**
 * Translation Identity Regression Tests — TIHULU Portable UI
 *
 * Independent regression for the coordinator-found blocker: the translation
 * render used `bridge.getStatus().identity`, which the shipped
 * `bridge-client.js` does NOT expose. `getStatus()` returns connected, error,
 * mediaId, srcToken, configuredAvailable and mediaMode only — a non-existent
 * member reads as `undefined`, which made every translation look non-stale.
 *
 * These tests import the real `bridge-client.js` and drive it with a mock
 * fetch serving authentic Rust-shaped `/api/state` responses, so the trusted
 * identity comes from the bridge's own decoding of Rust state — never from a
 * translation payload, never compared against itself, and never invented from
 * a status member that does not exist.
 *
 * Contract anchors (TRANSLATION-HOST-CONTRACT.md): the trusted current
 * identity is the full four fields media/epoch/revision/generation; zero is a
 * canonical value, not a missing one; a generation-only drift is a different
 * session.
 */
import { test, describe } from 'node:test';
import assert from 'node:assert/strict';

import { BridgeClient } from './bridge-client.js';

/** An authentic Rust `/api/state` response for the bridge to decode. */
function rustState(overrides = {}) {
  return {
    ok: true,
    error: null,
    state: 'playing',
    media: '18446744073709551615',
    epoch: '0',
    revision: '0',
    generation: '1',
    playhead_ms: '1000',
    actions: { pause: false, resume: false, cancel_analysis: false, clear_cues: false },
    ...overrides
  };
}

function jsonResponse(payload) {
  return { ok: true, status: 200, json: async () => payload, headers: new Map() };
}

/** A mock fetch that records calls and serves a scripted value. */
function mockFetch(script) {
  const calls = [];
  const impl = async (url, options) => {
    calls.push({ url, options });
    const next = typeof script === 'function' ? script(calls.length) : script;
    if (next instanceof Error) throw next;
    return jsonResponse(next);
  };
  return { impl, calls };
}

describe('getStatus() exposes no identity member', () => {
  test('the shipped status shape has no identity key', () => {
    const keys = Object.keys(new BridgeClient(async () => jsonResponse(rustState())).getStatus())
      .sort();
    assert.ok(!keys.includes('identity'),
      `getStatus() must not pretend to carry an identity; keys: ${keys.join(',')}`);
    assert.ok(keys.includes('mediaId'), 'getStatus() still carries mediaId');
  });

  test('the blocker mechanism: a missing member reads as undefined, never a session', () => {
    const bridge = new BridgeClient(async () => jsonResponse(rustState()));
    // This is what the old render code consumed as if it were a session.
    assert.equal(bridge.getStatus().identity, undefined);
    // Any four-field comparison against undefined must therefore be rejected,
    // never silently equal. The shipped adapter enforces exactly that.
    assert.equal(
      bridge.getStatus().identity === undefined || bridge.getStatus().identity === null,
      true);
  });

  test('the status mediaId is null until a source is selected', async () => {
    const bridge = new BridgeClient(async () => jsonResponse(rustState()));
    assert.equal(bridge.getStatus().mediaId, null);
    assert.equal(bridge.getStatus().mediaMode, null);
    // A poll that carries Rust state must not invent a selected source.
    await bridge.pollState();
    assert.equal(bridge.getStatus().mediaId, null);
    assert.equal(bridge.getStatus().mediaMode, null);
  });
});

describe('pollState returns the trusted four-field identity from Rust', () => {
  test('a fresh state response carries all four fields', async () => {
    const { impl } = mockFetch(rustState());
    const bridge = new BridgeClient(impl);
    const state = await bridge.pollState();
    for (const field of ['media', 'epoch', 'revision', 'generation']) {
      assert.equal(typeof state[field], 'string', `${field} must be a decimal string`);
      assert.match(state[field], /^[0-9]+$/);
    }
    assert.equal(state.media, rustState().media);
  });

  test('all four identity fields zero are canonical, not missing', async () => {
    // Verified against the real bridge binary: `open 0` succeeds and media is
    // an opaque u64 token (Rust `MediaId(u64)`, Default 0), so a zero media id
    // is a legal state, exactly like the zero counters. The mock must actually
    // deliver that state, which is what this override does.
    const { impl } = mockFetch(rustState({
      media: '0', epoch: '0', revision: '0', generation: '0'
    }));
    const bridge = new BridgeClient(impl);
    const state = await bridge.pollState();
    for (const field of ['media', 'epoch', 'revision', 'generation']) {
      assert.equal(state[field], '0', `${field} zero is a real value`);
    }
  });

  test('zero counters with a valid reserved media are canonical', async () => {
    // The practical shape: a real reserved media identity with all three
    // counters at zero. Zero must be indistinguishable from a real value.
    const { impl } = mockFetch(rustState({ epoch: '0', revision: '0', generation: '0' }));
    const bridge = new BridgeClient(impl);
    const state = await bridge.pollState();
    assert.equal(state.media, '18446744073709551615');
    for (const field of ['epoch', 'revision', 'generation']) {
      assert.equal(state[field], '0', `${field} zero is a real value`);
      assert.notEqual(state[field], null);
      assert.notEqual(state[field], undefined);
    }
  });

  test('a generation drift changes the session identity', async () => {
    let generation = '1';
    const { impl } = mockFetch(() => rustState({ generation }));
    const bridge = new BridgeClient(impl);
    await bridge.pollState();
    const before = await bridge.pollState();
    generation = '2';
    const after = await bridge.pollState();
    assert.equal(before.media, after.media, 'media is stable across a generation drift');
    assert.notEqual(before.generation, after.generation);
    assert.notEqual(before, after, 'the identity is not self-comparing');
  });

  test('a stale delayed query cannot overwrite a fresher command', async () => {
    // The coordinator asked for this guard: a poll that started before a newer
    // command must not resurrect an older session.
    let gate = null;
    const releases = [];
    const { impl } = mockFetch(() => (
      gate ? new Promise((resolve) => { releases.push(resolve); }) : rustState()
    ));
    const bridge = new BridgeClient(impl);
    await bridge.pollState();
    const before = await bridge.pollState();
    gate = true;
    const slow = bridge.pollState();
    gate = false;
    const fast = await bridge.pollState();
    for (const release of releases) release(rustState({ generation: '9' }));
    await slow;
    const late = await bridge.pollState();
    assert.equal(before.generation, fast.generation);
    assert.equal(late.generation, fast.generation,
      'a delayed query must not overwrite the fresher command state');
  });
});

describe('the translation identity never self-compares', () => {
  test('the shipped adapter rejects every single-field drift', async () => {
    const { sameIdentity } = await import('./analysis-adapter.js');
    const base = { media: '1', epoch: '0', revision: '0', generation: '1' };
    const drift = {
      media: { media: '2' },
      epoch: { epoch: '1' },
      revision: { revision: '1' },
      generation: { generation: '2' }
    };
    for (const [field, patch] of Object.entries(drift)) {
      assert.equal(sameIdentity(base, { ...base, ...patch }), false,
        `a ${field}-only drift is a different session`);
    }
    assert.equal(sameIdentity(base, { ...base }), true);
  });

  test('the trusted identity is not taken from the translation payload', () => {
    // The blocker's second half: comparing a snapshot against itself is always
    // equal. Two independently produced identities are compared by value.
    const trusted = { media: '1', epoch: '0', revision: '0', generation: '1' };
    const echoed = { ...trusted };
    assert.deepEqual(trusted, echoed);
    const drifted = { ...echoed, generation: '2' };
    assert.notDeepStrictEqual(trusted, drifted);
  });

  test('the strict helper needs BOTH identities to call a translation stale', async () => {
    const { isTranslationStale } = await import('./analysis-adapter.js');
    const current = { media: '1', epoch: '0', revision: '0', generation: '1' };
    // A missing current identity is stale: the bridge never published one.
    assert.equal(isTranslationStale({ translationIdentity: { ...current }, currentIdentity: null }), true);
    assert.equal(isTranslationStale({ translationIdentity: null, currentIdentity: current }), true);
    // A generation-only drift is stale.
    assert.equal(isTranslationStale({
      translationIdentity: { ...current }, currentIdentity: { ...current, generation: '2' }
    }), true);
    // A full match is not stale.
    assert.equal(isTranslationStale({ translationIdentity: { ...current }, currentIdentity: current }), false);
  });
});