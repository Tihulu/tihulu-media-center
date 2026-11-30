/**
 * Translation Wiring Tests — TIHULU Portable UI
 *
 * STATIC WIRING GUARDS, NOT BROWSER ACCEPTANCE. These read the shipped
 * `app.js`, `index.html` and `analysis-client.js` sources and assert the
 * composition the contract requires. They deliberately do not duplicate
 * behaviour: a passing wiring test proves the wiring, never a runtime pass.
 * The runtime proof is the coordinator's browser run.
 *
 * Contract anchors (TRANSLATION-HOST-CONTRACT.md):
 *   - translation Start must POST `translation_start` on /api/analysis and
 *     must not touch the bridge or ASR start/stop;
 *   - Stop AI clears both ASR and translation; a Translation Stop clears only
 *     the translation cues;
 *   - the translated overlay must clear on a discontinuity (seek invalidates
 *     the in-flight token and empties the DOM), and the stale flag must be
 *     cleared again once a fresh response for the new identity arrives;
 *   - full four-field staleness, not media-only;
 *   - the Stop control must stay available while translation is analyzing.
 */
import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const HERE = dirname(fileURLToPath(import.meta.url));
const appSource = readFileSync(join(HERE, 'app.js'), 'utf8');
const htmlSource = readFileSync(join(HERE, 'index.html'), 'utf8');
const clientSource = readFileSync(join(HERE, 'analysis-client.js'), 'utf8');

/** Remove comments so a wiring assertion never matches prose. */
function stripComments(source) {
  return source.replace(/\/\*[\s\S]*?\*\//g, ' ').replace(/(^|\s)\/\/[^\n]*/g, '$1');
}

const app = stripComments(appSource);
const client = stripComments(clientSource);

/** Extract a balanced brace block starting at an anchor string. */
function balancedBlock(source, anchor) {
  const index = source.indexOf(anchor);
  assert.notEqual(index, -1, `app.js must contain ${anchor}`);
  const open = source.indexOf('{', index);
  let depth = 0;
  for (let i = open; i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}') {
      depth -= 1;
      if (depth === 0) return source.slice(open, i + 1);
    }
  }
  assert.fail(`unbalanced block for ${anchor}`);
}

function bodyOf(source, signature) {
  const index = source.indexOf(signature);
  assert.notEqual(index, -1, `app.js must define ${signature.trim()}`);
  const open = source.indexOf('{', index);
  let depth = 0;
  for (let i = open; i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}') {
      depth -= 1;
      if (depth === 0) return source.slice(open, i + 1);
    }
  }
  assert.fail(`unbalanced body for ${signature.trim()}`);
}

describe('start/stop go through /api/analysis, never the bridge', () => {
  test('translationStart posts translation_start', () => {
    const block = bodyOf(client, 'async translationStart()');
    assert.match(block, /API_ANALYSIS_PATH/);
    assert.match(block, /command:\s*'translation_start'/);
  });

  test('translationStop posts translation_stop', () => {
    const block = bodyOf(client, 'async translationStop()');
    assert.match(block, /API_ANALYSIS_PATH/);
    assert.match(block, /command:\s*'translation_stop'/);
  });

  test('neither translation command reaches a bridge command surface', () => {
    assert.equal(app.includes('/api/command'), false,
      'app.js must not call the bridge command endpoint for translation');
    for (const name of ('translationStart', 'translationStop')) {
      assert.doesNotMatch(app, new RegExp(`bridge\\.[a-z]+\\([^)]*\\)[^\\n]*\\b${name}\\b`));
    }
  });

  test('the translation button never starts ASR or toggles playback', () => {
    const toggle = bodyOf(app, 'async function toggleTranslation()');
    assert.doesNotMatch(toggle, /analysis\.start\(/, 'translation start must not call ASR start');
    assert.doesNotMatch(toggle, /analysis\.stop\(/, 'translation stop must not call ASR stop');
    assert.doesNotMatch(toggle, /bridge\.(play|pause|resume|seek|open)\(/);
    assert.doesNotMatch(toggle, /\back\b/);
    // It reaches the translation controller only.
    assert.match(toggle, /analysis\.translationStart\(\)|analysis\.translationStop\(\)/);
  });

  test('an enabled ASR session is required before translation starts', () => {
    const toggle = bodyOf(app, 'async function toggleTranslation()');
    assert.match(toggle, /asrState\.enabled/);
  });
});

describe('stop scopes: ASR stop clears both, translation stop clears only translation', () => {
  test('a source-change stop clears both pipelines', () => {
    const block = bodyOf(app, 'async function stopAnalysisForSourceChange()');
    assert.match(block, /invalidatePendingAnalysisResponse\(\)/);
    assert.match(block, /invalidatePendingTranslationResponse\(\)/);
  });

  test('the translation-only stop path never disables ASR', () => {
    const toggle = bodyOf(app, 'async function toggleTranslation()');
    assert.doesNotMatch(toggle, /analysis\.stop\(/);
    assert.doesNotMatch(toggle, /holdController/);
  });

  test('invalidation empties the translation cues, not only the flag', () => {
    const block = bodyOf(app, 'function invalidatePendingTranslationResponse()');
    assert.match(block, /setTranslationState\(\s*\{\s*cues:\s*\[\]\s*\}/);
  });
});

describe('staleness must use the full four-field identity', () => {
  test('the render decides staleness with the full four-field identity', () => {
    // The real render body (not a comment-sliced string, which would make the
    // assertion vacuous): the translation branch of the ASR listener.
    const render = bodyOf(app, 'function onAnalysisStatusChange(');
    // Two legitimate shapes, both strict:
    //   1. a direct sameIdentity() call, or
    //   2. isTranslationStale() carrying BOTH the response identity and the
    //      trusted current identity (the adapter then compares all four).
    const direct = /sameIdentity\(/.test(render);
    const helper = /isTranslationStale\(\s*\{[^}]*translationIdentity:[^}]*currentIdentity:/s
      .test(render);
    assert.ok(direct || helper,
      'render must compare the full four-field identity, directly or through '
      + 'the strict isTranslationStale helper with both identities');
    // Media-only comparison is never sufficient — but the assertion must be
    // scoped to the TRANSLATION branch: the ASR branch legitimately uses
    // responseMediaId for its own (separate) staleness decision.
    const branch = balancedBlock(app, 'if (asrState.translation)');
    assert.doesNotMatch(branch, /responseMediaId/,
      'a media-only staleness check cannot see a generation drift');
  });

  test('the trusted current identity comes from the ASR control, never bridge.getStatus()', () => {
    // Regression (coordinator-found blocker): app.js used to read a non-existent
    // bridge.getStatus().identity. The identity must be derived from the
    // validated Rust control snapshot instead.
    assert.doesNotMatch(app, /getStatus\(\)\.identity/,
      'bridge.getStatus() exposes no identity; a translation must never trust one');
    assert.match(app, /currentFullIdentity/);
    const capture = bodyOf(app, 'function onAnalysisStatusChange(');
    assert.match(capture, /asrState\.control\.media/,
      'the trusted identity must come from the Rust control snapshot');
    for (const field of ['epoch', 'revision', 'generation']) {
      assert.match(capture, new RegExp(`asrState\\.control\\.${field}`),
        `the trusted identity must include the full ${field} field`);
    }
  });

  test('the stale flag is cleared when a fresh identity arrives', () => {
    const render = bodyOf(app, 'function onAnalysisStatusChange(');
    assert.match(render, /translationStale\s*=\s*false/,
      'a stale flag that is only ever set leaves translation hidden forever');
  });

  test('the adapter exposes a full four-field comparison', async () => {
    const { sameIdentity } = await import('./analysis-adapter.js');
    assert.equal(sameIdentity({ media: '1', epoch: '0', revision: '0', generation: '1' },
      { media: '1', epoch: '0', revision: '0', generation: '2' }), false);
  });
});

describe('seek invalidation hides the overlay immediately', () => {
  test('the discontinuity itself empties the translation DOM', () => {
    const block = bodyOf(app, 'function invalidatePendingTranslationResponse()');
    assert.match(block, /translationStale = true/);
    assert.match(block, /setTranslationState\(/);
    assert.match(block, /cues: \[\]/);
  });

  test('the translated overlay is hidden and emptied, not just hidden', () => {
    assert.match(app, /translatedOverlay\.hidden = true/);
    assert.match(app, /translatedOverlay\.textContent = ''/);
  });
});

describe('Stop control availability', () => {
  test('the Stop control stays enabled while translation is analyzing', () => {
    const render = bodyOf(app, 'function render(');
    assert.doesNotMatch(render, /translationBtn\.disabled\s*=\s*t\.status === 'analyzing'/,
      'Stop must remain reachable while analyzing: a disabled Stop strands an '
      + 'analyzing translation with no way to cancel it');
    assert.doesNotMatch(render, /translationBtn\.disabled\s*=\s*[^\n]*analyzing/);
  });
});

describe('index.html exposes the three translation elements', () => {
  const ids = ['translation-btn', 'translation-status', 'translated-overlay'];

  test('every referenced id exists exactly once', () => {
    for (const id of ids) {
      const matches = htmlSource.match(new RegExp(`id="${id}"`, 'g')) || [];
      assert.equal(matches.length, 1, `index.html must contain exactly one id="${id}"`);
    }
  });

  test('app.js binds exactly those elements', () => {
    for (const id of ids) {
      assert.match(app, new RegExp(`getElementById\\('${id}'\\)`));
    }
  });
});