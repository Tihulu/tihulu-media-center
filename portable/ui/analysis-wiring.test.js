/**
 * Analysis Wiring Tests — TIHULU Portable UI
 *
 * Static wiring guards for the SHIPPED app.js composition. The pure hold
 * controller is covered (with a mock bridge) in analysis-adapter.test.js;
 * what these tests add is the regression that a real browser exposed: app.js
 * used to construct the controller with `bridge: null` and never rebind it,
 * so a user play/pause event reached no bridge and Rust stayed idle while
 * the element played. The runtime proof is the coordinator's browser run;
 * this file makes the wiring failure impossible to reintroduce silently.
 *
 * The checks read the shipped sources (no behavior is duplicated here) and
 * assert the exact composition, not mere identifier existence.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const HERE = dirname(fileURLToPath(import.meta.url));
const appSource = readFileSync(join(HERE, 'app.js'), 'utf8');
const clientSource = readFileSync(join(HERE, 'analysis-client.js'), 'utf8');

/** Remove comments so wiring assertions never match prose. */
function stripComments(source) {
  return source.replace(/\/\*[\s\S]*?\*\//g, ' ').replace(/(^|\s)\/\/[^\n]*/g, '$1');
}

function extractConstruction(source, className) {
  const index = source.indexOf(`new ${className}(`);
  assert.notEqual(index, -1, `app.js must construct ${className}`);
  const open = source.indexOf('{', index);
  const close = source.indexOf('}', open);
  return stripComments(source.slice(open, close + 1));
}

describe('app.js analysis hold wiring', () => {
  test('hiding an obsolete caption also clears its DOM text', () => {
    assert.match(appSource,
      /captionOverlay\.hidden = true;[\s\S]*?captionOverlay\.textContent = ''/);
  });
  test('the hold controller is bound to the REAL bridge, never null', () => {
    const construction = extractConstruction(appSource, 'AnalysisHoldController');
    // The property must exist, and its value must be the bridge identifier
    // (either `bridge: bridge` or the shorthand `bridge,`).
    const explicit = construction.match(/bridge\s*:\s*([A-Za-z_$][\w$]*)/);
    const shorthand = /(^|[,{\s])bridge\s*(,|})/.test(construction);
    assert.ok(explicit || shorthand,
      'the controller construction must pass the live bridge');
    if (explicit) {
      assert.equal(explicit[1], 'bridge',
        'the controller must receive the live bridge client (was bridge: null)');
    }
    assert.doesNotMatch(construction, /bridge\s*:\s*null/);
  });

  test('initBridge rebinds the bridge onto the hold controller', () => {
    assert.match(appSource, /holdController\.setBridge\(bridge\)/,
      'a bridge (re)created after init must reach the controller');
    assert.match(appSource, /setBridge\(bridge\)/);
  });

  test('native media events reach the attached controller exactly once', () => {
    // A live-browser regression exposed that attach() plus manual forwarding
    // consumed the owned-pause token twice, falsely sending a user pause.
    const source = stripComments(appSource);
    assert.equal((source.match(/holdController\.attach\(\)/g) || []).length, 1);
    assert.doesNotMatch(source, /holdController\.handleMedia(?:Play|Pause)\(\)/);
    assert.match(appSource, /holdController\.userPlayIntent\(\)/);
    assert.match(appSource, /holdController\.userPauseIntent\(\)/);
  });

  test('a seek invalidates in-flight analysis responses and clears the overlay', () => {
    assert.match(appSource, /function onVideoSeeking\(\)[\s\S]*?invalidatePendingAnalysisResponse\(\)/,
      'seeking must invalidate pending analysis responses');
    assert.match(appSource, /function invalidatePendingAnalysisResponse\(\)[\s\S]*?setASRState\(\{ cues: \[\] \}\)/,
      'the overlay clears on the discontinuity itself');
  });

  test('the hold is applied through the shipped controller with the response token', () => {
    assert.match(appSource, /holdController\.applyControl\(control, \{ srcToken: analysisResponseSrcToken \}\)/);
    assert.match(appSource, /isStaleAnalysisResponse\(\{[\s\S]*?invalidatedThroughToken/,
      'the app must gate responses on the discontinuity token');
  });
});

describe('analysis-client polling guard', () => {
  test('polling stops when analysis is disabled, not only on error', () => {
    // The regression: a backend Stop left enabled=false/status=idle and the
    // 250ms GET cadence continued (~100 unneeded requests observed).
    assert.match(clientSource, /this\._enabled !== true/,
      'the poll loop must check the enabled flag');
    const pollOnce = clientSource.slice(clientSource.indexOf('async _pollOnce'));
    const guard = pollOnce.slice(0, pollOnce.indexOf('_stopPolling()'));
    assert.match(guard, /this\._enabled !== true/);
    assert.match(guard, /ANALYSIS_STATUS\.ERROR/);
    assert.match(guard, /ANALYSIS_STATUS\.UNAVAILABLE/);
  });

  test('every request carries a monotonic token captured at start', () => {
    assert.match(clientSource, /_beginRequest\(\)/);
    assert.match(clientSource, /inflightToken/);
    assert.match(clientSource, /requestToken/);
  });
});
