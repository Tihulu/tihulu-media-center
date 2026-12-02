/**
 * Full-file Pre-pass Wiring Tests — TIHULU Portable UI
 *
 * STATIC WIRING GUARDS, NOT BROWSER ACCEPTANCE. They read the shipped
 * `index.html`, `app.js` and `analysis-client.js` sources and assert the
 * composition the frozen legacy full-file pre-pass contract requires:
 *   - the control is EXPLICIT: it exists in the DOM hidden+disabled, is
 *     un-hidden only by the existing configured-media gating pattern, and
 *     `fullfileStart()` is reachable from exactly ONE place (the click
 *     handler) - never from init, discover, polling or any transport event;
 *   - the ORDER is wired: start (fullfile_start) precedes the bounded
 *     polling loop, and Cancel (fullfile_stop) stops polling first;
 *   - the transport Stop also cancels a running pre-pass, exactly like the
 *     windowed stop does (the legacy "Stop cancels the AI job" contract);
 *   - the completed cue queue renders ONLY after the host reports the pass
 *     ready, and only for configured media - never while it analyses;
 *   - the frozen windowed /api/analysis contract is untouched: the separate
 *     route, the separate key set and the separate command bodies.
 *
 * A passing wiring test proves the wiring, never a runtime pass; the runtime
 * proof is the coordinator's Qt run on the shipped fixture.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const HERE = dirname(fileURLToPath(import.meta.url));
const htmlSource = readFileSync(join(HERE, 'index.html'), 'utf8');
const appSource = readFileSync(join(HERE, 'app.js'), 'utf8');
const clientSource = readFileSync(join(HERE, 'analysis-client.js'), 'utf8');

/**
 * Remove comments so a wiring assertion never matches prose. A string-aware
 * walk is required: the shipped app.js contains the literal
 * `'audio/*,video/*'` accept filter, and a naive `/*...*` regex would treat
 * its `/*` as a comment and swallow every assertion target below it.
 */
function stripComments(source) {
  let out = '';
  let index = 0;
  const length = source.length;
  while (index < length) {
    const char = source[index];
    const next = source[index + 1];
    if (char === '/' && next === '*') {
      index += 2;
      while (index < length
             && !(source[index] === '*' && source[index + 1] === '/')) {
        index += 1;
      }
      index += 2;                       // the closing marker, when present
      out += ' ';
      continue;
    }
    if (char === '/' && next === '/') {
      while (index < length && source[index] !== '\n') {
        index += 1;
      }
      continue;
    }
    if (char === '"' || char === "'" || char === '`') {
      const quote = char;
      out += char;
      index += 1;
      while (index < length) {
        if (source[index] === '\\') {   // an escape never closes the literal
          out += source[index] + (source[index + 1] || '');
          index += 2;
          continue;
        }
        out += source[index];
        if (source[index] === quote) {
          index += 1;
          break;
        }
        index += 1;
      }
      continue;
    }
    out += char;
    index += 1;
  }
  return out;
}

const html = stripComments(htmlSource);
const app = stripComments(appSource);
const client = stripComments(clientSource);

/** Extract a balanced brace block starting at an anchor string. */
function balancedBlock(source, anchor) {
  const index = source.indexOf(anchor);
  assert.notEqual(index, -1, `source must contain ${anchor}`);
  const open = source.indexOf('{', index);
  let depth = 0;
  for (let i = open; i < source.length; i += 1) {
    if (source[i] === '{') depth += 1;
    if (source[i] === '}') {
      depth -= 1;
      if (depth === 0) return source.slice(open, i + 1);
    }
  }
  assert.fail(`unbalanced block at ${anchor}`);
}

describe('index.html full-file pre-pass control', () => {
  test('the explicit control exists, hidden and disabled by default', () => {
    assert.match(html,
      /<button id="fullfile-btn" class="secondary-btn" aria-label="Start full-file captions pre-pass" hidden disabled>/);
    assert.match(html, /<span id="fullfile-status" class="fullfile-status" hidden><\/span>/);
  });

  test('it sits between the windowed ASR control and the translation control', () => {
    const asrAt = html.indexOf('id="asr-btn"');
    const fullAt = html.indexOf('id="fullfile-btn"');
    const translationAt = html.indexOf('id="translation-btn"');
    assert.ok(asrAt < fullAt && fullAt < translationAt,
      'the pre-pass control follows the ASR control, before translation');
  });
});

describe('app.js full-file pre-pass wiring', () => {
  test('the control is bound exactly once to its own toggle', () => {
    assert.match(app, /elements\.fullfileBtn\.addEventListener\('click', toggleFullFile\)/);
    assert.equal((app.match(/toggleFullFile\b/g) || []).length >= 2, true);
    // Exactly ONE click binding exists for it.
    assert.equal(
      (app.match(/elements\.fullfileBtn\.addEventListener/g) || []).length, 1);
  });

  test('the pre-pass is EXPLICIT: fullfileStart has exactly one call site', () => {
    const callSites = app.match(/analysis\.fullfileStart\(\)/g) || [];
    assert.equal(callSites.length, 1,
      'the pass starts only from the explicit toggle handler');
    const toggle = balancedBlock(app, 'async function toggleFullFile(');
    assert.match(toggle, /analysis\.fullfileStart\(\)/);
    // No transport, media, seek, discovery or lifecycle event may start it.
    for (const forbidden of [
      'function onVideoPlay(', 'function onVideoSeeked(',
      'function handleLoadedMetadata(', 'function initAnalysis(',
      'function handleConfiguredMediaSelect(', 'function onFullFileStatusChange('
    ]) {
      const block = app.indexOf(forbidden) === -1 ? null
        : balancedBlock(app, forbidden);
      if (block) {
        assert.doesNotMatch(block, /fullfileStart\(\)/,
          `${forbidden} must never start the pre-pass implicitly`);
      }
    }
  });

  test('the start keeps the configured-media gate of the windowed session', () => {
    const toggle = balancedBlock(app, 'async function toggleFullFile(');
    // The explicit Start path leaves the same way the windowed one does.
    assert.match(toggle, /configuredAvailable/);
    assert.match(toggle, /mediaMode !== 'configured'/);
  });

  test('Cancel posts fullfile_stop and the windowed stop stays untouched', () => {
    const toggle = balancedBlock(app, 'async function toggleFullFile(');
    assert.match(toggle, /analysis\.fullfileStop\(\)/,
      'the running control is the bounded Cancel');
    // The frozen windowed stop path is unchanged: start/stop only.
    const windowedStop = balancedBlock(client, 'async stop() {');
    assert.match(windowedStop, /this\.command\('stop'\)/,
      'the existing windowed stop is preserved');
    assert.doesNotMatch(windowedStop, /fullfile/,
      'the windowed stop never touches the pre-pass session');
  });

  test('the transport Stop also cancels a running pre-pass (legacy contract)', () => {
    const stop = balancedBlock(app, 'async function stopPlayback(');
    assert.match(stop, /analysis\.stop\(\)/,
      'the existing windowed stop is preserved');
    assert.match(stop, /fullfileState\.status === 'analyzing'/,
      'a running pre-pass is cancelled by the same Stop transaction');
    assert.match(stop, /analysis\.fullfileStop\(\)/);
  });

  test('a source change invalidates the pre-pass session', () => {
    const change = balancedBlock(app, 'async function stopAnalysisForSourceChange(');
    assert.match(change, /analysis\.fullfileInvalidate\(\)/,
      'a browser blob is never a full-file source');
  });

  test('the completed queue renders only when the pass is ready', () => {
    const overlay = balancedBlock(app, 'if (elements.captionOverlay) {');
    assert.match(overlay, /fullfileState\.status === 'ready'/,
      'cues render only after the HOST reported a complete pass');
    assert.match(overlay, /mediaMode === 'configured'/,
      'never for a browser blob');
    assert.match(overlay, /activeCueText\(activeCues, currentTimeMs\)/,
      'the completed queue goes through the SAME pure half-open adapter');
    // While the pass analyses, its partial queue is NOT rendered.
    assert.doesNotMatch(overlay, /fullfileCues\)\s*,\s*currentTimeMs/);
    assert.doesNotMatch(overlay, /fullfileState\.status === 'analyzing'\)\s*\*/);
  });
});

describe('analysis-client.js full-file contract separation', () => {
  test('the separate route constant is exported with its own path', () => {
    assert.match(client, /const API_FULLFILE_PATH = '\/api\/analysis\/fullfile'/);
    assert.match(client, /export\s*{[^}]*API_FULLFILE_PATH/m);
    assert.match(client, /export\s*{[^}]*FULLFILE_STATUS/m);
  });

  test('the full-file commands are their own strict bodies', () => {
    // Exactly one guard each, and the windowed command() path is unmoved.
    assert.equal((client.match(/cmd !== 'fullfile_start'/g) || []).length, 1);
    assert.equal((client.match(/cmd !== 'fullfile_stop'/g) || []).length, 1);
    const windowed = balancedBlock(client, 'async command(cmd) {');
    assert.match(windowed, /cmd !== 'start' && cmd !== 'stop'/,
      'the frozen windowed command table is untouched');
    assert.match(windowed, /JSON\.stringify\(\{ command: cmd \}\)/);
    const fullfileCommand = balancedBlock(client, 'async fullfileCommand(cmd, applyResponse = true, stopIntent = null) {');
    assert.match(fullfileCommand, /JSON\.stringify\(\{ command: cmd \}\)/);
  });

  test('the frozen windowed key set carries no full-file key', () => {
    const keys = client.match(/const VALID_ROOT_KEYS = \[[^\]]*\]/)[0];
    for (const forbidden of ['fullfile', 'cancelled']) {
      assert.doesNotMatch(keys, new RegExp(forbidden),
        'the windowed snapshot key set stays exactly as frozen');
    }
    assert.match(client, /const FULLFILE_ROOT_KEYS = \[/);
    assert.match(client, /'available', 'enabled', 'status', 'error',\s*'identity', 'coverage', 'cues', 'eof',[\s\S]*?'cancelled'\]/);
  });

  test('the full-file polling is bounded exactly like the windowed one', () => {
    const poll = balancedBlock(client, 'async _fullfilePollOnce() {');
    assert.match(poll, /this\._fullfileInflightController/, 'one in flight at most');
    assert.match(poll, /FETCH_TIMEOUT_MS/, 'each read is bounded');
    assert.match(poll, /this\._fullfileStopPolling\(\)/, 'a terminal stops the loop');
    const cancel = balancedBlock(client, 'async fullfileStop() {');
    assert.match(cancel, /this\._fullfileStopPolling\(\)/,
      'Cancel stops polling FIRST, so a slow POST cannot resurrect it');
    const stopPolling = balancedBlock(client, '_fullfileStopPolling() {');
    assert.match(stopPolling, /this\._fullfileInflightController\.abort\(\)/,
      'teardown aborts the in-flight fetch');
  });

  test('discover observes only: it is a GET with no command body', () => {
    const discover = balancedBlock(client, 'async fullfileDiscover() {');
    assert.match(discover, /API_FULLFILE_PATH/);
    assert.match(discover, /method: 'GET'/);
    assert.doesNotMatch(discover, /fullfileStart|fullfile_stop/);
  });
});