/**
 * Hardware inventory tests (tv.hardware.panel) — TIHULU Portable UI
 * Browser-less: node:test + node:assert only. No DOM, no network, no clock,
 * no file is ever opened or probed, no hardware service is started.
 * Run with: node --test hardware-panel.test.js
 *
 * Exercises the SHIPPED sources (imported or read, never a copy) and asserts
 * the honesty contract of the ONE read-only hardware panel:
 *   - LIVE rows come only from the shipped readiness publications; absent
 *     hardware (tuner / receiver / accelerator) is a FIXED statement, never
 *     a fabricated detection;
 *   - detected hardware is never presented as a running backend;
 *   - the panel issues NO request of its own: no fetch, no route, no timer,
 *     no polling — the readiness re-check is the only refresh;
 *   - the neighbouring readiness / settings / caption paths are UNCHANGED.
 * Source reads are newline-normalised so a Windows (CRLF) checkout tests the
 * same shipped source as Linux/macOS.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));

/** Read a shipped source with CRLF normalised to LF (checkout tolerance). */
function readSource(name) {
  return readFileSync(join(__dirname, name), 'utf8').replace(/\r\n/g, '\n');
}

const appSource = readSource('app.js');
const htmlSource = readSource('index.html');
const stateSource = readSource('state.js');
const clientSource = readSource('analysis-client.js');

/** Remove comments so wiring assertions never match prose. */
function stripComments(source) {
  return source.replace(/\/\*[\s\S]*?\*\//g, ' ').replace(/(^|\s)\/\/[^\n]*/g, '$1');
}
const app = stripComments(appSource);
const html = htmlSource.replace(/<!--[\s\S]*?-->/g, '');

/** The hardware block of the shipped app: from its banner to the readiness
 *  re-check helper that follows it. */
const hardwareBlock = app.slice(
  app.indexOf('function hardwareLiveRows('),
  app.indexOf('function aiSettingsSnapshots(')
);

describe('the catalog — every panel string ships in all three languages', () => {
  for (const language of ['en', 'tr', 'de']) {
    test(`the ${language} catalog carries every hardware key`, () => {
      const block = new RegExp(
        `\\n  ${language}: \\{([\\s\\S]*?)\\n  \\},?`).exec(stateSource);
      assert.ok(block, `the ${language} catalog block must exist`);
      for (const key of ['hardware.panel.aria', 'hardware.heading',
        'hardware.rows.aria', 'hardware.notice', 'hardware.empty',
        'hardware.whisper', 'hardware.argos', 'hardware.tuner',
        'hardware.tuner.state', 'hardware.radio', 'hardware.radio.state',
        'hardware.accelerator', 'hardware.accelerator.state']) {
        assert.match(block[1], new RegExp(`'${key.replace('.', '\\.')}':\\s*'`),
          `${language} must define ${key}`);
      }
    });
  }
});

describe('index.html — the shipped panel (comments stripped)', () => {
  test('the panel and its parts ship exactly once', () => {
    for (const id of ['hardware-panel', 'hardware-heading', 'hardware-rows',
      'hardware-notice']) {
      assert.equal((html.match(new RegExp(`id="${id}"`, 'g')) || []).length, 1,
        `exactly one id="${id}"`);
      assert.match(appSource, new RegExp(`getElementById\\('${id}'\\)`));
    }
  });

  test('the rows list ships hidden and empty (no fabricated row)', () => {
    assert.match(html,
      /<ul class="playlist-items" id="hardware-rows" aria-label="Hardware rows" hidden><\/ul>/);
  });

  test('the panel claims no autoplay, no network and no tuner', () => {
    const panel = html.slice(html.indexOf('id="hardware-panel"'),
      html.indexOf('id="codec-report"'));
    assert.doesNotMatch(panel, /autoplay|src=|fetch|http/);
  });
});

describe('app.js wiring (shipped source, comments stripped)', () => {
  test('the block exists and is non-trivial', () => {
    assert.ok(hardwareBlock.length > 0, 'the hardware block must exist');
  });

  test('the fixed rows are bounded catalog reads, never a fabricated list', () => {
    // Exactly three fixed rows, each with its OWN static catalog read: no
    // row is ever composed from runtime data, so no detection is invented.
    assert.match(app,
      /\{ name: translate\('hardware\.tuner', lang\), state: translate\('hardware\.tuner\.state', lang\) \}/);
    assert.match(app,
      /\{ name: translate\('hardware\.radio', lang\), state: translate\('hardware\.radio\.state', lang\) \}/);
    assert.match(app,
      /\{ name: translate\('hardware\.accelerator', lang\), state: translate\('hardware\.accelerator\.state', lang\) \}/);
    assert.equal((app.match(/hardware\.(tuner|radio|accelerator)/g) || []).length, 6);
  });

  test('the live rows ride the SHIPPED readiness state and labels', () => {
    assert.match(app,
      /name: translate\('hardware\.whisper', lang\), value: readinessWhisperLabel\(readinessState\.whisper\)/);
    assert.match(app,
      /name: translate\('hardware\.argos', lang\), value: readinessArgosLabel\(readinessState\.argos\)/);
    // The panel renders from the readiness publication, never its own ask.
    assert.match(app,
      /function onReadinessChange\(state\) \{\s*readinessState = state;\s*renderReadiness\(\);\s*renderHardware\(\);/);
  });

  test('the renderer is DOM-safe: textContent only, hidden only after data', () => {
    assert.match(app, /function renderHardware\(\) \{/);
    assert.match(app, /list\.textContent = '';/);
    assert.match(app, /document\.createElement\('li'\)/);
    assert.doesNotMatch(hardwareBlock, /innerHTML/);
    // The honest empty state exists and is catalog-backed.
    assert.match(app, /translate\('hardware\.empty', lang\)/);
    assert.match(app, /stateLabel\.textContent = row\.state;/);
  });

  test('the panel NEVER asks the host, plays, fetches or polls', () => {
    for (const pattern of [/fetch\(/, /XMLHttpRequest/, /WebSocket/,
      /setInterval|setTimeout|requestAnimationFrame/, /\.play\(/, /\.load\(/,
      /createElement\('video'\)/, /transcode|remux/i, /postMessage/]) {
      assert.doesNotMatch(hardwareBlock, pattern,
        `the panel must never ${pattern}`);
    }
    // No second play call site anywhere, and no new client method: the
    // shipped client keeps its own surface.
    assert.equal((appSource.match(/videoPlayer\.play\(/g) || []).length, 1);
    assert.doesNotMatch(hardwareBlock, /new AnalysisClient|discover\(|fullfileDiscover/);
  });

  test('the client module gains no method for this panel', () => {
    assert.doesNotMatch(clientSource, /hardware/i,
      'the shipped client carries no hardware-specific method');
  });
});

describe('the neighbours stay UNCHANGED', () => {
  test('the readiness rows and their re-check ship exactly once', () => {
    for (const id of ['readiness-whisper-row', 'readiness-argos-row',
      'readiness-recheck-btn', 'readiness-status']) {
      assert.equal((html.match(new RegExp(`id="${id}"`, 'g')) || []).length, 1,
        `exactly one id="${id}"`);
    }
    assert.match(appSource,
      /readinessPanel = new ReadinessPanel\(analysis\);/);
    assert.match(appSource,
      /await readinessPanel\.recheck\(\);/);
  });

  test('the caption / ASR / playlist anchors keep their shipped form', () => {
    for (const pattern of [
      /async function stopPlayback\(\)/,
      /function updatePlaylistItems\(playlist\)/,
      /function collectCodecCapabilities\(\)/,
      /function updateCodecReport\(codecs\)/
    ]) {
      assert.match(app, pattern);
    }
  });
});
