/**
 * Analysis Adapter Tests — TIHULU Portable UI
 *
 * Direct unit tests for the pure decision helpers the DOM handlers call
 * (no DOM, no fetch, no clocks): full Rust identity comparison, the
 * half-open media-clock cue rule, and the analysis hold protocol.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import {
  sameIdentity,
  activeCueText,
  decideAnalysisControl,
  isStaleAnalysisResponse,
  AnalysisHoldController,
  IDENTITY_KEYS
} from './analysis-adapter.js';

function identity(overrides = {}) {
  return {
    media: '18446744073709551615',
    epoch: '7',
    revision: '3',
    generation: '2',
    ...overrides
  };
}

describe('sameIdentity', () => {
  test('equal full identities match', () => {
    assert.equal(sameIdentity(identity(), identity()), true);
  });

  test('every identity field is compared, not a UI counter', () => {
    for (const key of IDENTITY_KEYS) {
      const drifted = identity({ [key]: String(Number(identity()[key]) + 1) });
      assert.equal(sameIdentity(identity(), drifted), false, key);
    }
  });

  test('null and malformed identities never match a real one', () => {
    assert.equal(sameIdentity(null, identity()), false);
    assert.equal(sameIdentity(identity(), null), false);
    assert.equal(sameIdentity(null, null), true);
    assert.equal(sameIdentity('media,epoch,revision,generation', identity()), false);
  });
});

describe('activeCueText', () => {
  const cues = [
    { start_ms: '1000', end_ms: '2000', text: 'first' },
    { start_ms: '2500', end_ms: '3000', text: 'second' }
  ];

  test('half-open interval: start inclusive, end exclusive', () => {
    assert.equal(activeCueText(cues, 999), null);
    assert.equal(activeCueText(cues, 1000), 'first');
    assert.equal(activeCueText(cues, 1500), 'first');
    assert.equal(activeCueText(cues, 1999), 'first');
    assert.equal(activeCueText(cues, 2000), null);
  });

  test('the second cue starts only at its own start', () => {
    assert.equal(activeCueText(cues, 2001), null);
    assert.equal(activeCueText(cues, 2500), 'second');
  });

  test('overlapping cues are joined in cue order', () => {
    const overlapping = [
      { start_ms: '1000', end_ms: '4000', text: 'a' },
      { start_ms: '2000', end_ms: '3000', text: 'b' }
    ];
    assert.equal(activeCueText(overlapping, 2500), 'a\nb');
  });

  test('stale and malformed entries are ignored, not replayed', () => {
    const mixed = [
      { start_ms: '5000', end_ms: '6000', text: 'stale window' },
      null,
      { start_ms: 'x', end_ms: 'y', text: 'garbage' },
      { start_ms: '1000', end_ms: '2000', text: 'live' }
    ];
    assert.equal(activeCueText(mixed, 1500), 'live');
    assert.equal(activeCueText(undefined, 1500), null);
    assert.equal(activeCueText('not-an-array', 1500), null);
  });
});

describe('decideAnalysisControl', () => {
  const base = {
    actions: {},
    ownedPause: false,
    userPaused: false,
    paused: false,
    srcToken: 'blob:session-1',
    responseSrcToken: 'blob:session-1'
  };

  test('analysis pause applies while playing with intact source', () => {
    const decision = decideAnalysisControl({
      ...base,
      actions: { pause: true }
    });
    assert.equal(decision.pause, true);
  });

  test('an analysis pause is never applied over a user pause', () => {
    const decision = decideAnalysisControl({
      ...base,
      actions: { pause: true },
      userPaused: true
    });
    assert.equal(decision.pause, false);
  });

  test('an analysis pause is not re-applied when already paused', () => {
    const decision = decideAnalysisControl({
      ...base,
      actions: { pause: true },
      paused: true
    });
    assert.equal(decision.pause, false);
  });

  test('a replaced source blocks the analysis pause', () => {
    const decision = decideAnalysisControl({
      ...base,
      actions: { pause: true },
      srcToken: 'blob:session-2'
    });
    assert.equal(decision.pause, false);
  });

  test('resume releases only an analysis-owned pause', () => {
    const decision = decideAnalysisControl({
      ...base,
      actions: { resume: true },
      ownedPause: true
    });
    assert.equal(decision.resume, true);

    const unowned = decideAnalysisControl({
      ...base,
      actions: { resume: true },
      ownedPause: false
    });
    assert.equal(unowned.resume, false);
  });

  test('a user pause AFTER the analysis pause blocks resume', () => {
    // The user paused while the analysis hold was already applied: that is
    // newer intent and must survive the analysis release.
    const decision = decideAnalysisControl({
      ...base,
      actions: { resume: true },
      ownedPause: true,
      userPaused: true,
      paused: true
    });
    assert.equal(decision.resume, false);
  });

  test('a replaced source blocks resume', () => {
    const decision = decideAnalysisControl({
      ...base,
      actions: { resume: true },
      ownedPause: true,
      srcToken: 'blob:session-2'
    });
    assert.equal(decision.resume, false);
  });

  test('cancel_analysis and clear_cues pass through', () => {
    const decision = decideAnalysisControl({
      ...base,
      actions: { cancel_analysis: true, clear_cues: true }
    });
    assert.equal(decision.cancelAnalysis, true);
    assert.equal(decision.clearCues, true);
    assert.equal(decision.pause, false);
    assert.equal(decision.resume, false);
  });

  test('missing or malformed actions decide nothing', () => {
    for (const actions of [undefined, null, 'pause', 42]) {
      const decision = decideAnalysisControl({ ...base, actions });
      assert.deepEqual(decision, {
        pause: false,
        resume: false,
        clearCues: false,
        cancelAnalysis: false
      });
    }
  });
});

/**
 * A media element stand-in with REAL asynchronous event semantics: browsers
 * fire 'pause'/'play' as tasks AFTER pause()/play() returns, which is exactly
 * the correlation the hold controller must survive. Events are dispatched on
 * a microtask (deterministic, no arbitrary timers).
 */
function createMedia() {
  const listeners = new Map();
  return {
    paused: false,
    playCalls: 0,
    pauseCalls: 0,
    addEventListener(type, handler) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(handler);
    },
    removeEventListener(type, handler) {
      listeners.get(type)?.delete(handler);
    },
    emit(type) {
      for (const handler of [...(listeners.get(type) || [])]) handler();
    },
    play() {
      this.playCalls += 1;
      this.paused = false;
      queueMicrotask(() => this.emit('play'));
      return Promise.resolve();
    },
    pause() {
      this.pauseCalls += 1;
      this.paused = true;
      queueMicrotask(() => this.emit('pause'));
    }
  };
}

function createBridge() {
  return {
    pauseCommands: 0,
    playCommands: 0,
    handleVideoPause() { this.pauseCommands += 1; },
    handleVideoPlay() { this.playCommands += 1; }
  };
}

async function settle(turns = 8) {
  for (let index = 0; index < turns; index += 1) {
    await Promise.resolve();
  }
}

describe('decideAnalysisControl from the actual Rust state', () => {
  const base = {
    ownedPause: false,
    userPaused: false,
    paused: false,
    srcToken: 'blob:session-1',
    responseSrcToken: 'blob:session-1'
  };

  test('a plain GET state snapshot with all actions false still pauses when Rust holds', () => {
    const decision = decideAnalysisControl({
      ...base,
      control: {
        state: 'analysis_held',
        actions: { pause: false, resume: false, cancel_analysis: false, clear_cues: false }
      }
    });
    assert.equal(decision.pause, true);
  });

  test('a state-only ACK snapshot (actions false, state playing) resumes an owned pause', () => {
    const decision = decideAnalysisControl({
      ...base,
      ownedPause: true,
      paused: true,
      control: {
        state: 'playing',
        actions: { pause: false, resume: false, cancel_analysis: false, clear_cues: false }
      }
    });
    assert.equal(decision.resume, true);
  });

  test('a Rust user_paused state blocks the analysis resume', () => {
    const decision = decideAnalysisControl({
      ...base,
      ownedPause: true,
      paused: true,
      control: { state: 'user_paused', actions: {} }
    });
    assert.equal(decision.resume, false);
  });

  test('cancel_analysis is informational: it never releases the owned pause itself', () => {
    const decision = decideAnalysisControl({
      ...base,
      ownedPause: true,
      paused: true,
      control: { state: 'analysis_held', actions: { cancel_analysis: true } }
    });
    assert.equal(decision.cancelAnalysis, true);
    assert.equal(decision.resume, false, 'ownership survives until the Rust release');
  });

  test('an idle/absent state decides nothing on its own', () => {
    for (const control of [{ state: 'idle', actions: {} }, null, {}]) {
      const decision = decideAnalysisControl({ ...base, control });
      assert.equal(decision.pause, false);
      assert.equal(decision.resume, false);
    }
  });
});

describe('AnalysisHoldController with asynchronous media events', () => {
  function setup(mediaOptions = {}) {
    const media = createMedia();
    if (mediaOptions.paused) media.paused = true;
    const bridge = createBridge();
    const cleared = { count: 0 };
    const controller = new AnalysisHoldController({
      media,
      bridge,
      videoSource: () => 'blob:session-1',
      onCuesCleared: () => { cleared.count += 1; }
    });
    controller.attach();
    return { media, bridge, controller, cleared };
  }

  test('an owned pause is NOT a user pause and sends no bridge PAUSE', async () => {
    const { media, bridge, controller } = setup();
    controller.applyControl(
      { state: 'analysis_held', actions: {} },
      { srcToken: 'blob:session-1' });
    assert.equal(media.pauseCalls, 1);
    assert.equal(media.paused, true);
    await settle();
    // The asynchronous 'pause' event must not steal the Rust hold.
    assert.equal(controller.userPaused, false,
      'an analysis pause must never be recorded as a user pause');
    assert.equal(bridge.pauseCommands, 0,
      'an owned pause must not send a bridge PAUSE');
    assert.equal(controller.ownedPause, true);
    controller.detach();
  });

  test('a genuine user pause event still reaches the bridge', async () => {
    const { media, bridge, controller } = setup();
    // No analysis hold in progress: the element pauses for the user.
    controller.handleMediaPause();
    await settle();
    assert.equal(controller.userPaused, true);
    assert.equal(bridge.pauseCommands, 1);
    controller.detach();
  });

  test('an explicit user pause intent preempts a pending owned pause', async () => {
    const { media, bridge, controller } = setup();
    // Start an owned pause, but the user intent lands before the event.
    controller.applyControl(
      { state: 'analysis_held', actions: {} },
      { srcToken: 'blob:session-1' });
    controller.userPauseIntent();
    await settle();
    assert.equal(controller.userPaused, true, 'the newer explicit intent is kept');
    assert.equal(controller.ownedPause, false);
    controller.detach();
  });

  test('the state-only ACK snapshot resumes an owned pause without a bridge command', async () => {
    const { media, bridge, controller } = setup();
    // The hold pauses a PLAYING element; its asynchronous event is consumed.
    controller.applyControl(
      { state: 'analysis_held', actions: {} },
      { srcToken: 'blob:session-1' });
    await settle();
    assert.equal(controller.ownedPause, true);
    assert.equal(media.paused, true);
    // Rust released the hold: the next snapshot reports playing, no actions.
    controller.applyControl(
      { state: 'playing', actions: {} },
      { srcToken: 'blob:session-1' });
    assert.equal(media.playCalls, 1);
    await settle();
    assert.equal(controller.ownedPause, false);
    assert.equal(bridge.playCommands, 0,
      'the analysis release is already known to Rust');
    assert.equal(media.paused, false);
    controller.detach();
  });

  test('an explicit user pause during an owned hold blocks the later resume', async () => {
    const { media, bridge, controller } = setup();
    controller.applyControl(
      { state: 'analysis_held', actions: {} },
      { srcToken: 'blob:session-1' });
    await settle();
    assert.equal(controller.ownedPause, true);
    assert.equal(media.paused, true);
    // The user explicitly keeps the pause (newer intent).
    controller.userPauseIntent();
    // Rust later reports playing: the resume must not override the user.
    controller.applyControl(
      { state: 'playing', actions: {} },
      { srcToken: 'blob:session-1' });
    assert.equal(media.playCalls, 0, 'a newer user pause blocks the resume');
    assert.equal(media.paused, true);
    controller.detach();
  });

  test('an unrelated source token blocks both pause and resume', async () => {
    const { media, controller } = setup();
    controller.applyControl(
      { state: 'analysis_held', actions: {} },
      { srcToken: 'blob:other-session' });
    assert.equal(media.pauseCalls, 0);
    await settle();

    const second = setup();
    second.controller.applyControl(
      { state: 'analysis_held', actions: {} },
      { srcToken: 'blob:session-1' });
    await settle();
    second.controller.applyControl(
      { state: 'playing', actions: {} },
      { srcToken: 'blob:other-session' });
    assert.equal(second.media.playCalls, 0, 'a replaced source blocks the resume');
    second.controller.detach();
    controller.detach();
  });

  test('clear_cues clears the caption overlay', () => {
    const { controller, cleared } = setup();
    controller.applyControl(
      { state: 'analysis_held', actions: { clear_cues: true } },
      { srcToken: 'blob:session-1' });
    assert.equal(cleared.count, 1);
    controller.detach();
  });

  test('cancel_analysis reports but keeps the ownership until the release', async () => {
    const { media, controller } = setup();
    controller.applyControl(
      { state: 'analysis_held', actions: {} },
      { srcToken: 'blob:session-1' });
    await settle();
    assert.equal(controller.ownedPause, true);
    controller.applyControl(
      { state: 'analysis_held', actions: { cancel_analysis: true } },
      { srcToken: 'blob:session-1' });
    assert.equal(controller.ownedPause, true,
      'Stop AI alone must not orphan the owned pause');
    assert.equal(media.paused, true);
    controller.detach();
  });
});

describe('isStaleAnalysisResponse', () => {
  test('a response invalidated by a local discontinuity is stale', () => {
    assert.equal(isStaleAnalysisResponse({
      responseToken: 7,
      invalidatedThroughToken: 7
    }), true);
    assert.equal(isStaleAnalysisResponse({
      responseToken: 3,
      invalidatedThroughToken: 7
    }), true);
  });

  test('a response issued after the discontinuity may publish', () => {
    assert.equal(isStaleAnalysisResponse({
      responseToken: 8,
      invalidatedThroughToken: 7
    }), false);
  });

  test('without invalidation the token alone never blocks', () => {
    assert.equal(isStaleAnalysisResponse({ responseToken: 2, invalidatedThroughToken: null }), false);
    assert.equal(isStaleAnalysisResponse({ responseToken: null, invalidatedThroughToken: 7 }), false);
  });

  test('a response for different media than the bridge reports is stale', () => {
    assert.equal(isStaleAnalysisResponse({
      responseMediaId: '42',
      currentMediaId: '43'
    }), true);
    assert.equal(isStaleAnalysisResponse({
      responseMediaId: '42',
      currentMediaId: '42'
    }), false);
    assert.equal(isStaleAnalysisResponse({
      responseMediaId: '42',
      currentMediaId: null
    }), false);
  });
});

describe('AnalysisHoldController terminal release (releaseOwnedPause)', () => {
  function setupHeld() {
    const media = createMedia();
    const bridge = createBridge();
    const controller = new AnalysisHoldController({
      media,
      bridge,
      videoSource: () => 'blob:session-1',
      onCuesCleared: () => {}
    });
    controller.attach();
    // Establish a real owned hold on a playing element.
    controller.applyControl(
      { state: 'analysis_held', actions: {} },
      { srcToken: 'blob:session-1' });
    return { media, bridge, controller };
  }

  test('a terminal error releases ONLY the owned pause', async () => {
    const { media, bridge, controller } = setupHeld();
    await settle();
    assert.equal(controller.ownedPause, true);
    const released = controller.releaseOwnedPause({ srcToken: 'blob:session-1' });
    assert.equal(released, true);
    assert.equal(media.playCalls, 1, 'the owned pause is resumed');
    assert.equal(bridge.playCommands, 0, 'Rust already released the hold');
    await settle();
    assert.equal(media.paused, false);
    assert.equal(controller.ownedPause, false);
    controller.detach();
  });

  test('a newer user pause survives the terminal cleanup', async () => {
    const { media, controller } = setupHeld();
    await settle();
    controller.userPauseIntent();
    const released = controller.releaseOwnedPause({ srcToken: 'blob:session-1' });
    assert.equal(released, false, 'a user pause is never released');
    assert.equal(media.playCalls, 0);
    assert.equal(media.paused, true, 'the element stays paused as the user asked');
    controller.detach();
  });

  test('a replaced source blocks the terminal release', async () => {
    const { media, controller } = setupHeld();
    await settle();
    const released = controller.releaseOwnedPause({ srcToken: 'blob:other-session' });
    assert.equal(released, false, 'a replaced source blocks the release');
    assert.equal(media.playCalls, 0);
    controller.detach();
  });

  test('nothing is released when no analysis pause is owned', async () => {
    const media = createMedia();
    const controller = new AnalysisHoldController({
      media, bridge: createBridge(), videoSource: () => 'blob:session-1', onCuesCleared: () => {}
    });
    controller.attach();
    const released = controller.releaseOwnedPause({ srcToken: 'blob:session-1' });
    assert.equal(released, false);
    assert.equal(media.playCalls, 0);
    controller.detach();
  });
});
