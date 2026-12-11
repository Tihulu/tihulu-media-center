/**
 * SRT Export Tests — TIHULU Portable UI
 *
 * The browser port of the frozen legacy owner-chosen "Save SRT as…"
 * (captions_overlay.py file_job_export "SRT only"): ONE explicit action that
 * serializes the cues this UI already SHIPS — the completed whole-file
 * pre-pass queue ({start_ms,end_ms,text}, decimal i64 strings per the
 * analysis-client.js full-file contract) — into an SRT document held in
 * memory and handed to the browser's own download. No path is written, no
 * sidecar, no autosave, no fetch, no autoplay, and nothing exports while the
 * pre-pass is not ready or its queue is empty.
 *
 * Pure serializer contracts run against the SHIPPED state.js module; the DOM
 * wiring is asserted against the shipped app.js/index.html sources (comments
 * stripped), exactly like the analysis/full-file/external-subtitle wiring
 * guards. No behavior is duplicated or monkey-patched here.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import {
  formatSrtTimestamp,
  buildSrtExport,
  parseSubtitleFile
} from './state.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const appSource = readFileSync(join(HERE, 'app.js'), 'utf8');
const htmlSource = readFileSync(join(HERE, 'index.html'), 'utf8');

/**
 * String-aware comment removal: the shipped app.js contains literal accept
 * filters and filename strings, so a naive block/line regex would swallow
 * every assertion target below it (same walker as fullfile-wiring.test.js).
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
      index += 2;
      out += ' ';
      continue;
    }
    if (char === '/' && next === '/') {
      while (index < length && source[index] !== '\n') index += 1;
      continue;
    }
    if (char === '"' || char === "'" || char === '`') {
      const quote = char;
      out += char;
      index += 1;
      while (index < length) {
        if (source[index] === '\\') {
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

const app = stripComments(appSource);
const html = stripComments(htmlSource);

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

/** The whole-file pre-pass queue shape: decimal i64 STRING media-ms. */
const FULLFILE_CUES = [
  { start_ms: '1000', end_ms: '2000', text: 'Hello' },
  { start_ms: '60500', end_ms: '62750', text: 'Line A\nLine B' },
  { start_ms: '3661001', end_ms: '3662500', text: 'Later' }
];

describe('formatSrtTimestamp — HH:MM:SS,ms, never truncated', () => {
  test('formats the SRT clock with zero-padded fields', () => {
    assert.equal(formatSrtTimestamp(0), '00:00:00,000');
    assert.equal(formatSrtTimestamp(1000), '00:00:01,000');
    assert.equal(formatSrtTimestamp(60500), '00:01:00,500');
    assert.equal(formatSrtTimestamp(3661001), '01:01:01,001');
  });

  test('accepts the host i64 STRING form and fractional ms', () => {
    assert.equal(formatSrtTimestamp('1500'), '00:00:01,500');
    assert.equal(formatSrtTimestamp('0'), '00:00:00,000');
    assert.equal(formatSrtTimestamp(12.9), '00:00:00,012');
  });

  test('hours keep every digit — a >99 h source is never truncated', () => {
    assert.equal(formatSrtTimestamp(360000000), '100:00:00,000');
  });

  test('a non-numeric, non-finite or negative input returns null', () => {
    for (const bad of [NaN, -1, '-5', 'abc', null, undefined, Infinity, -Infinity, {}]) {
      assert.equal(formatSrtTimestamp(bad), null, `must refuse ${String(bad)}`);
    }
  });
});

describe('buildSrtExport — in-memory serialization of SHIPPED cues only', () => {
  test('serializes the whole-file queue with sequential in-memory numbering', () => {
    const built = buildSrtExport(FULLFILE_CUES);
    assert.equal(built.ok, true);
    assert.equal(built.format, 'srt');
    assert.equal(built.cues, 3);
    assert.equal(built.text,
      '1\n00:00:01,000 --> 00:00:02,000\nHello\n\n'
      + '2\n00:01:00,500 --> 00:01:02,750\nLine A\nLine B\n\n'
      + '3\n01:01:01,001 --> 01:01:02,500\nLater\n');
  });

  test('numbering is in-memory 1..N — the host cue_id is never echoed', () => {
    const built = buildSrtExport([
      { cue_id: '999', start_ms: '1000', end_ms: '2000', text: 'One' },
      { cue_id: '12345', start_ms: 3000, end_ms: 4000, text: 'Two' }
    ]);
    assert.equal(built.cues, 2);
    assert.match(built.text, /^1\n/);
    assert.doesNotMatch(built.text, /999|12345/);
    // Numeric media-ms (the parsed owner-file shape) is accepted too.
    assert.equal(built.text.includes('00:00:03,000 --> 00:00:04,000'), true);
  });

  test('a malformed, inverted or empty-text cue is DROPPED, never repaired', () => {
    const built = buildSrtExport([
      { start_ms: 'not-a-time', end_ms: '2000', text: 'dropped' },
      { start_ms: '5000', end_ms: '2000', text: 'inverted' },
      { start_ms: '5000', end_ms: '5000', text: 'zero length' },
      { start_ms: '-500', end_ms: '100', text: 'negative' },
      { start_ms: '6000', end_ms: '7000', text: '   ' },
      null,
      'not-a-cue',
      { start_ms: '8000', end_ms: '9000', text: 'Kept' }
    ]);
    assert.equal(built.ok, true);
    assert.equal(built.cues, 1);                       // numbering stays contiguous
    assert.equal(built.text, '1\n00:00:08,000 --> 00:00:09,000\nKept\n');
  });

  test('ESCAPING: cue text can never forge block structure', () => {
    const built = buildSrtExport([
      { start_ms: '1000', end_ms: '2000',
        text: 'before\n\n00:00:09,000 --> 00:00:10,000\nafter' },
      { start_ms: '3000', end_ms: '4000',
        text: 'arrow --> kept, one cue' }
    ]);
    assert.equal(built.ok, true);
    assert.equal(built.cues, 2);
    // A blank line inside cue text never splits its block, and an embedded
    // arrow never reads as a timing line: exactly ONE arrow per cue remains
    // (the real timing line), and the tail text survives inside its cue.
    const arrowCount = (built.text.match(/-->/g) || []).length;
    assert.equal(arrowCount, 2, 'exactly the two real timing separators');
    assert.equal(built.text.includes('a forged arrow --\u200B> kept'), false);
    const reparsed = parseSubtitleFile({ name: 'x.srt', size: 1, text: built.text });
    assert.equal(reparsed.ok, true);
    assert.equal(reparsed.cues.length, 2, 'a forged block never appears');
    assert.equal(reparsed.cues[0].text.includes('after'), true);
    assert.equal(reparsed.cues[1].text.includes('arrow'), true);
  });

  test('UNICODE: non-BMP, CJK, combining marks and RTL survive VERBATIM', () => {
    const text = 'ğüşİ αβγ 😀 中文 \u0301 \u05D0\u05D1';
    const built = buildSrtExport([
      { start_ms: '1000', end_ms: '2000', text }
    ]);
    assert.equal(built.ok, true);
    assert.equal(built.cues, 1);
    const reparsed = parseSubtitleFile({ name: 'x.srt', size: 1, text: built.text });
    assert.equal(reparsed.cues.length, 1);
    assert.equal(reparsed.cues[0].text, text);         // byte-exact, no transliteration
  });

  test('EMPTY GUARD: nothing exportable yields an honest refusal', () => {
    assert.deepEqual(buildSrtExport([]), { ok: false, error: 'no_cues' });
    assert.deepEqual(buildSrtExport('not-an-array'), { ok: false, error: 'no_cues' });
    assert.deepEqual(buildSrtExport(null), { ok: false, error: 'no_cues' });
    assert.deepEqual(buildSrtExport([
      { start_ms: 'x', end_ms: 'y', text: 'all dropped' },
      { start_ms: '1', end_ms: '2', text: '' }
    ]), { ok: false, error: 'no_cues' });
  });

  test('round-trip: the shipped parser re-reads exactly the shipped cues', () => {
    const built = buildSrtExport(FULLFILE_CUES);
    const reparsed = parseSubtitleFile({ name: 'x.srt', size: 1, text: built.text });
    assert.equal(reparsed.ok, true);
    assert.equal(reparsed.cues.length, FULLFILE_CUES.length);
    for (let i = 0; i < FULLFILE_CUES.length; i += 1) {
      assert.equal(reparsed.cues[i].start_ms, Number(FULLFILE_CUES[i].start_ms));
      assert.equal(reparsed.cues[i].end_ms, Number(FULLFILE_CUES[i].end_ms));
      assert.equal(reparsed.cues[i].text, FULLFILE_CUES[i].text);
      assert.equal(reparsed.cues[i].cue_id, String(i + 1));   // in-memory numbering
    }
  });

  test('BOUND: the serializer adds no bound of its own — the snapshot arrives bounded', () => {
    // analysis-client.js already caps the whole-file queue at MAX_FULLFILE_CUES;
    // the export emits exactly what it is SHOWN, inventing nothing.
    const cues = [];
    for (let i = 0; i < 5000; i += 1) {
      cues.push({ start_ms: String(i * 1000), end_ms: String(i * 1000 + 500), text: `c${i}` });
    }
    const built = buildSrtExport(cues);
    assert.equal(built.ok, true);
    assert.equal(built.cues, 5000);
  });
});

describe('index.html export control', () => {
  test('ships the control and its status span once, hidden and disabled', () => {
    assert.equal((htmlSource.match(/id="export-srt-btn"/g) || []).length, 1);
    assert.equal((htmlSource.match(/id="export-srt-status"/g) || []).length, 1);
    assert.match(html,
      /<button id="export-srt-btn" class="secondary-btn" aria-label="Export captions as an SRT file" hidden disabled>/);
    assert.match(html, /<span id="export-srt-status" class="asr-status" hidden><\/span>/);
  });

  test('it sits between the whole-file pre-pass control and translation', () => {
    const asrAt = html.indexOf('id="fullfile-btn"');
    const exportAt = html.indexOf('id="export-srt-btn"');
    const translationAt = html.indexOf('id="translation-btn"');
    assert.ok(asrAt < exportAt && exportAt < translationAt,
      'the export follows the pre-pass it exports, before translation');
  });
});

describe('app.js export wiring (shipped source)', () => {
  test('the elements are bound and the click has exactly ONE handler', () => {
    assert.match(appSource, /getElementById\('export-srt-btn'\)/);
    assert.match(appSource, /getElementById\('export-srt-status'\)/);
    assert.match(appSource, /import \{[^}]*buildSrtExport[^}]*\} from '\.\/state\.js'/);
    assert.match(app,
      /elements\.exportSrtBtn\.addEventListener\('click', handleExportSrt\)/);
    assert.equal(
      (app.match(/elements\.exportSrtBtn\.addEventListener/g) || []).length, 1);
  });

  test('the render gate: visible only when the pass is READY, enabled only with cues', () => {
    const render = app.slice(
      app.indexOf('if (elements.exportSrtBtn) {'));
    assert.ok(render.length > 0, 'the export render block must exist');
    assert.match(render, /ff\.status === 'ready'/);
    assert.match(render, /configuredAvailable/);
    assert.match(render, /elements\.exportSrtBtn\.hidden = !passReady;/);
    assert.match(render, /elements\.exportSrtBtn\.disabled = !exportable;/);
    assert.match(render, /const exportable = passReady && fullfileCues\.length > 0;/);
  });

  test('the handler NEVER exports when not ready or empty', () => {
    const handler = balancedBlock(app, 'function handleExportSrt() {');
    // Bounded guard first: not ready / empty queue / nothing serializable.
    assert.match(handler, /fullfileState\.status !== 'ready'/);
    assert.match(handler, /fullfileCues\.length === 0/);
    assert.match(handler, /if \(!built\.ok\) \{/);
    assert.match(handler, /buildSrtExport\(fullfileCues\)/);
    // The ONLY cue source is the shipped whole-file snapshot — never the
    // windowed live queue and never any background source.
    assert.doesNotMatch(handler, /state\.asr\.cues/);
    // No media, no autoplay, no timers started, no navigation.
    assert.doesNotMatch(handler, /\.play\(\)/);
    assert.doesNotMatch(handler, /autoplay/);
    assert.doesNotMatch(handler, /location\s*=/);
  });

  test('the download is an object URL + anchor download, revoked at once', () => {
    const handler = balancedBlock(app, 'function handleExportSrt() {');
    assert.match(handler, /new Blob\(\[built\.text\]/);
    assert.match(handler, /URL\.createObjectURL\(blob\)/);
    assert.match(handler, /anchor\.download = 'tihulu-subtitles\.srt'/);
    assert.match(handler, /anchor\.click\(\)/);
    assert.match(handler, /URL\.revokeObjectURL\(url\)/);
    // No path is ever chosen by the app: no filesystem/picker surface.
    assert.doesNotMatch(handler, /showSaveFilePicker|showOpenFilePicker/);
  });

  test('the honest status text is written for both outcomes', () => {
    // ai.languages: the status texts are read from the language catalog
    // (export.empty / export.done / export.failed); their shipped English
    // values are the same strings the source used to inline.
    assert.match(app, /setExportSrtStatus\(translate\('export\.empty', currentLanguage\(\)\)\)/);
    assert.match(app, /setExportSrtStatus\(translateWithParams\('export\.done', currentLanguage\(\), \{/);
    assert.match(app, /setExportSrtStatus\(translate\('export\.failed', currentLanguage\(\)\)\)/);
    // The stale export note never outlives the pass it came from.
    assert.match(app, /if \(elements\.exportSrtStatus && !passReady/);
  });

  test('the whole shipped app.js keeps the no-transfer guarantees', () => {
    // The external-subtitle wiring guard established this for the subtitle
    // path; the export adds no exception: no fetch, socket, postMessage,
    // XHR, and no native file picker anywhere.
    assert.doesNotMatch(app, /fetch\(/);
    assert.doesNotMatch(app, /WebSocket/);
    assert.doesNotMatch(app, /postMessage/);
    assert.doesNotMatch(app, /XMLHttpRequest/);
    assert.doesNotMatch(app, /showSaveFilePicker|showOpenFilePicker/);
  });
});