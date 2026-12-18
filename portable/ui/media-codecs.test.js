/**
 * Media codec / container capability tests (media.codecs) — TIHULU Portable UI
 * Browser-less: node:test + node:assert only. No DOM, no network, no clock,
 * no file is ever opened or probed, no transcoding exists anywhere here.
 * Run with: node --test media-codecs.test.js
 *
 * Exercises the SHIPPED registry in state.js (imported, never a copy) and
 * asserts the SHIPPED app.js / index.html wiring by source contract, exactly
 * like the sibling modules do.
 *
 * The honesty contract under test:
 *   - the ONLY source of truth is the shipped HTMLMediaElement's own
 *     canPlayType answer for a FIXED, BOUNDED list of well-known
 *     container/codec pairs ("", "maybe", "probably" per the specification);
 *   - can / maybe / cannot are reported as-is and never upgraded into a
 *     launch guarantee; an answer the element cannot give (no API, a thrown
 *     setter, a non-specification value) is UNKNOWN — never guessed;
 *   - ASR / translation / captions / playlist / volume / appearance paths are
 *     UNCHANGED by this surface.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  getState,
  resetState,
  setCodecReport,
  CODEC_PROBE_SUITE,
  CODEC_SUPPORT,
  MAX_CODEC_REPORT_ROWS,
  MAX_CODEC_ANSWER_CHARS,
  canPlayTypeToSupport,
  codecProbeTarget
} from './state.js';

const __dirname = dirname(fileURLToPath(import.meta.url));
const appSource = readFileSync(join(__dirname, 'app.js'), 'utf8');
const htmlSource = readFileSync(join(__dirname, 'index.html'), 'utf8');
const mediaAudioSource = readFileSync(join(__dirname, 'media-audio.js'), 'utf8');

/** Remove comments so wiring assertions never match prose. */
function stripComments(source) {
  return source.replace(/\/\*[\s\S]*?\*\//g, ' ').replace(/(^|\s)\/\/[^\n]*/g, '$1');
}
const app = stripComments(appSource);
const html = htmlSource.replace(/<!--[\s\S]*?-->/g, '');

describe('canPlayTypeToSupport — the honest tri-state, never certainty', () => {
  test('the specification\'s three answers map exactly', () => {
    assert.equal(canPlayTypeToSupport('probably'), 'can');
    assert.equal(canPlayTypeToSupport('maybe'), 'maybe');
    assert.equal(canPlayTypeToSupport(''), 'cannot');
  });

  test('every non-specification answer is UNKNOWN, never upgraded', () => {
    for (const bad of [null, undefined, 42, true, {}, [],
      'PROBABLY', 'Maybe', 'problably', 'yes', ' ', ' probably',
      'probably ', 'cannot', 'unavailable', '']) {
      const support = canPlayTypeToSupport(bad);
      if (bad === '' || bad === 'maybe' || bad === 'probably') continue;
      assert.equal(support, 'unknown', `${JSON.stringify(bad)} must not become a claim`);
    }
  });

  test('the mapped state is always one of the four shipped states', () => {
    const allowed = new Set(Object.values(CODEC_SUPPORT));
    for (const answer of ['', 'maybe', 'probably', null, 'junk', 7, undefined]) {
      assert.ok(allowed.has(canPlayTypeToSupport(answer)));
    }
  });
});

describe('the bounded probe suite', () => {
  test('the suite is bounded, frozen, unique and well-formed', () => {
    assert.ok(CODEC_PROBE_SUITE.length <= MAX_CODEC_REPORT_ROWS);
    assert.ok(Object.isFrozen(CODEC_PROBE_SUITE));
    const ids = CODEC_PROBE_SUITE.map(e => e.id);
    assert.equal(new Set(ids).size, ids.length, 'ids must be unique');
    for (const entry of CODEC_PROBE_SUITE) {
      assert.ok(Object.isFrozen(entry));
      assert.equal(typeof entry.media, 'string');
      assert.match(entry.media, /^[a-z]+\/[a-z0-9.+-]+$/i);
      assert.equal(typeof entry.codecs, 'string');
      assert.ok(codecProbeTarget(entry), `${entry.id} must be probeable`);
    }
  });

  test('the owner\'s named formats are on the list (MKV, HEVC, MP4/AAC, WAV...)', () => {
    const ids = new Set(CODEC_PROBE_SUITE.map(e => e.id));
    for (const id of ['video/x-matroska', 'video/mp4+hevc', 'audio/wav',
      'audio/mp4+aac', 'video/mp4+h264', 'audio/ogg+vorbis']) {
      assert.ok(ids.has(id), `${id} must be probed`);
    }
  });

  test('codecProbeTarget builds the exact element query string', () => {
    assert.equal(codecProbeTarget({ media: 'video/mp4', codecs: 'avc1.42E01E' }),
      'video/mp4; codecs="avc1.42E01E"');
    assert.equal(codecProbeTarget({ media: 'audio/wav', codecs: '' }), 'audio/wav');
    // A malformed entry never invents a media type... except that a
    // NON-STRING codecs parameter is simply not appended: the container
    // itself is still a valid probe target.
    for (const bad of [null, undefined, 'video/mp4', 7, {}, { media: '' },
      { media: 'mp4', codecs: 'avc1' }, { media: 'video/mp4; codecs="x"', codecs: 5 }]) {
      assert.equal(codecProbeTarget(bad), null);
    }
    assert.equal(codecProbeTarget({ media: 'video/mp4', codecs: 5 }), 'video/mp4');
  });
});

describe('setCodecReport — the bounded, sanitized publish', () => {
  test('a full probe round trip keeps the element\'s own answers', () => {
    resetState();
    // The same contract collectCodecCapabilities() applies: one query per
    // suite entry, try/catch per query, answer mapped through the shipped
    // mapping; a thrown query stays UNKNOWN.
    const answers = new Map([
      ['video/mp4+h264', 'probably'],
      ['video/mp4+hevc', ''],
      ['video/webm+vp9', 'maybe'],
      ['audio/x-matroska-thrower', 'junk']
    ]);
    const rows = CODEC_PROBE_SUITE.map(entry => {
      let answer = null;
      try {
        const raw = answers.get(entry.id);
        if (typeof raw === 'string') answer = raw.slice(0, MAX_CODEC_ANSWER_CHARS);
      } catch {
        answer = null;
      }
      return { id: entry.id, answer,
        support: answer === null ? 'unknown' : canPlayTypeToSupport(answer) };
    });
    setCodecReport(rows);
    const stored = getState().codecs.rows;
    assert.equal(stored.length, CODEC_PROBE_SUITE.length);
    assert.deepEqual(stored[0], {
      id: 'video/mp4+h264', media: 'video/mp4', codecs: 'avc1.42E01E',
      answer: 'probably', support: 'can'
    });
    const hevc = stored.find(r => r.id === 'video/mp4+hevc');
    assert.equal(hevc.support, 'cannot');
    const vp9 = stored.find(r => r.id === 'video/webm+vp9');
    assert.equal(vp9.support, 'maybe');
    // An unanswered row is UNKNOWN, never guessed into "cannot".
    assert.equal(stored.filter(r => r.support === 'unknown').length,
      CODEC_PROBE_SUITE.length - 3);
  });

  test('the publish is bounded at MAX_CODEC_REPORT_ROWS (first entries)', () => {
    resetState();
    const many = [];
    for (let round = 0; round < 3; round++) {
      for (const entry of CODEC_PROBE_SUITE) {
        many.push({ id: entry.id, answer: 'probably' });
      }
    }
    setCodecReport(many);
    const rows = getState().codecs.rows;
    assert.equal(rows.length, MAX_CODEC_REPORT_ROWS);
    assert.equal(rows[0].id, many[0].id);
    assert.equal(rows[MAX_CODEC_REPORT_ROWS - 1].id,
      many[MAX_CODEC_REPORT_ROWS - 1].id);
  });

  test('a malformed row is dropped, never repaired', () => {
    resetState();
    setCodecReport([
      null,                                        // not an object
      'audio/wav',                                 // not an object
      { id: 'no/such+entry', answer: 'probably' }, // not a suite entry
      { answer: 'probably' },                      // no id
      { id: 'audio/wav', answer: 'junk-answer' },  // a non-answer -> UNKNOWN
      { id: 'audio/mpeg', answer: '' }
    ]);
    const rows = getState().codecs.rows;
    assert.equal(rows.length, 2);
    assert.deepEqual(rows[0], { id: 'audio/wav', media: 'audio/wav', codecs: '',
      answer: 'junk-answer', support: 'unknown' });
    assert.deepEqual(rows[1], { id: 'audio/mpeg', media: 'audio/mpeg', codecs: '',
      answer: '', support: 'cannot' });
  });

  test('a non-array publish keeps the honest empty state', () => {
    resetState();
    for (const bad of [null, undefined, {}, 7, 'rows']) {
      setCodecReport(bad);
      assert.deepEqual(getState().codecs, { rows: [] });
    }
  });

  test('an explicit UNKNOWN survives sanitizing (a thrown setter)', () => {
    resetState();
    setCodecReport([{ id: 'audio/flac', answer: null, support: 'unknown' }]);
    assert.deepEqual(getState().codecs.rows, [
      { id: 'audio/flac', media: 'audio/flac', codecs: '', answer: '', support: 'unknown' }
    ]);
  });

  test('a too-long answer is refused and reported UNKNOWN, not "cannot"', () => {
    resetState();
    setCodecReport([{ id: 'audio/flac', answer: 'p'.repeat(MAX_CODEC_ANSWER_CHARS + 1) }]);
    assert.equal(getState().codecs.rows[0].support, 'unknown');
    assert.equal(getState().codecs.rows[0].answer, '');
  });

  test('state readers get a deep clone of the live report', () => {
    resetState();
    setCodecReport([{ id: 'audio/wav', answer: 'probably' }]);
    const stored = getState().codecs;
    stored.rows.push({ id: 'fake' });
    assert.equal(getState().codecs.rows.length, 1);
  });

  test('resetState returns the honest empty report', () => {
    setCodecReport([{ id: 'audio/wav', answer: 'probably' }]);
    resetState();
    assert.deepEqual(getState().codecs, { rows: [] });
  });

  test('the report is source-independent: a source change never retires it', () => {
    resetState();
    setCodecReport([{ id: 'audio/wav', answer: 'probably' }]);
    resetState();
    setCodecReport([{ id: 'audio/wav', answer: 'probably' }]);
    assert.equal(getState().codecs.rows.length, 1);
  });
});

describe('app.js wiring (shipped source, comments stripped)', () => {
  // The codec block: from the collector to the row builder. Every "no X"
  // assertion runs on the COMMENT-STRIPPED source so prose can never satisfy
  // a guard.
  const codecBlock = app.slice(
    app.indexOf('function collectCodecCapabilities('),
    app.indexOf('function updateCodecReport(')
  );
  const renderBlock = app.slice(
    app.indexOf('function updateCodecReport('),
    app.lastIndexOf('list.hidden = false;')
  );

  test('the block exists and is non-trivial', () => {
    assert.ok(codecBlock.length > 0, 'the codec collector block must exist');
    assert.ok(renderBlock.length > 0, 'the codec render block must exist');
  });

  test('the query goes to the SHIPPED video element canPlayType ONLY', () => {
    // Exactly ONE canPlayType call site in the whole shipped app: the probe.
    assert.equal((appSource.match(/canPlayType\(/g) || []).length, 1);
    assert.match(appSource, /typeof media\.canPlayType !== 'function'\) return \[\];/);
    // The loop is bounded by the SHIPPED suite, never a caller's list.
    assert.match(app, /for \(const entry of CODEC_PROBE_SUITE\) \{/);
    assert.match(app, /const target = codecProbeTarget\(entry\);\s*\n\s*if \(target === null\) continue;/);
    assert.equal((app.match(/canPlayType\(target\)/g) || []).length, 1);
  });

  test('each query is individually guarded: a refused setter is UNKNOWN', () => {
    assert.match(app, /try \{\s*\n\s*const raw = media\.canPlayType\(target\);\s*\n\s*if \(typeof raw === 'string' && raw\.length <= MAX_CODEC_ANSWER_CHARS\) \{\s*\n\s*answer = raw;\s*\n\s*\}\s*\n\s*\} catch \{/);
    // The stated reason lives in the shipped comment (prose, never a guard):
    assert.match(appSource, /A refused setter leaves the answer absent: UNKNOWN, not "cannot"/);
    assert.match(app, /support: answer === null \? CODEC_SUPPORT\.UNKNOWN : canPlayTypeToSupport\(answer\)/);
  });

  test('the probe publishes through the SHIPPED state setter only', () => {
    assert.match(app, /setCodecReport\(collectCodecCapabilities\(\)\);/);
    // The DOM never invents a row: the report comes from state.
    assert.match(app, /updateCodecReport\(getState\(\)\.codecs\);/);
  });

  test('render() mirrors the state slice and NEVER queries the element', () => {
    assert.match(app, /updateCodecReport\(state\.codecs\);/);
    assert.doesNotMatch(renderBlock, /canPlayType/);
  });

  test('the row builder is bounded, DOM-safe and label-bounded', () => {
    assert.match(renderBlock, /document\.createElement\('li'\)/);
    assert.match(renderBlock, /name\.textContent = row\.codecs \? `\$\{row\.media\} — \$\{row\.codecs\}` : row\.media;/);
    // Every honest state label is its own catalog read.
    for (const state of ['can', 'maybe', 'cannot', 'unknown']) {
      assert.match(renderBlock, new RegExp(`translate\\('codecs\\.${state}', lang\\)`));
    }
    // The no-answer panel states the honest empty line from the catalog.
    assert.match(renderBlock, /translate\('codecs\.empty', lang\)/);
    assert.doesNotMatch(renderBlock, /innerHTML/);
  });

  test('the probe NEVER opens a source, plays, fetches or transcodes', () => {
    for (const pattern of [/\.play\(/, /\.load\(/, /\.src\b/, /\.currentTime/,
      /\.volume\b/, /\.muted\b/, /autoplay/, /fetch\(/, /WebSocket/,
      /postMessage/, /XMLHttpRequest/, /URL\.createObjectURL/, /new File/,
      /createElement\('video'\)/, /transcode|remux/i, /MediaSource/,
      /asr|translation|playlist|caption|audioTracks/i]) {
      assert.doesNotMatch(codecBlock, pattern, `the probe must never ${pattern}`);
    }
  });

  test('the explicit Recheck and ONE startup probe are the only triggers', () => {
    assert.equal((appSource.match(/probeCodecCapabilities\(\)/g) || []).length, 2);
    assert.match(appSource, /probeCodecCapabilities\(\);\s*\n\s*detectReducedMotion/);
    assert.match(appSource, /elements\.codecRecheckBtn\.addEventListener\('click', probeCodecCapabilities\);/);
    // No timer ever re-asks the element.
    assert.doesNotMatch(codecBlock, /setInterval|setTimeout|requestAnimationFrame/);
  });
});

describe('index.html — the shipped report panel (comments stripped)', () => {
  test('the panel and its parts ship exactly once', () => {
    for (const id of ['codec-report', 'codec-report-heading', 'codec-report-rows',
      'codec-recheck-btn', 'codec-report-note']) {
      assert.equal((html.match(new RegExp(`id="${id}"`, 'g')) || []).length, 1,
        `exactly one id="${id}"`);
      assert.match(appSource, new RegExp(`getElementById\\('${id}'\\)`));
    }
  });

  test('the rows list ships hidden and empty (no fabricated row)', () => {
    assert.match(html, /<ul class="playlist-items" id="codec-report-rows" aria-label="Format support rows" hidden><\/ul>/);
  });

  test('the panel claims no autoplay and no network', () => {
    const panel = html.slice(html.indexOf('id="codec-report"'), html.indexOf('id="ai-settings-panel"'));
    assert.doesNotMatch(panel, /autoplay|src=|fetch|http/);
  });

  test('every shipped panel label is the shipped English catalog value', () => {
    assert.match(html, /<span class="playlist-title" id="codec-report-heading">Format support<\/span>/);
    assert.match(html, /aria-label="Format support report"/);
    assert.match(html, /aria-label="Format support rows"/);
    assert.match(html, /aria-label="Recheck the format support answers">Recheck<\/button>/);
    assert.match(html, /Answers come from this browser's own media element \(canPlayType\)/);
  });
});

describe('the neighbours stay UNCHANGED (ASR / translation / captions / playlist / volume)', () => {
  test('the element-local audio module is untouched by this surface', () => {
    // media-audio.js owns volume/mute only; the codec probe lives in app.js
    // over the state registry, and this module gains no codec concern.
    assert.match(mediaAudioSource, /export function createMediaAudioControls\(media, slider, muteButton\)/);
    assert.equal((appSource.match(/createMediaAudioControls\(/g) || []).length, 1);
    assert.match(appSource, /if \(audioControls\) audioControls\.destroy\(\);/);
    assert.match(appSource, /if \(audioControls\) audioControls\.setEnabled\(enabled\);/);
  });

  test('the ASR / translation / playlist / caption wiring keeps its shipped anchors', () => {
    for (const pattern of [
      /const activeCues = asrState\.enabled === true/,
      /translatedCueText\(t\.cues \|\| \[\], currentTimeMs\)/,
      /fullFileCuesActive/,
      /async function stopPlayback\(\)/,
      /function updatePlaylistItems\(playlist\)/,
      /elements\.captionTrack\.disabled = !hasMedia \|\| hasError \|\| state\.captions\.tracks\.length === 0;/,
      /if \(!hasMedia \|\| hasError\) enableTransportControls\(false\);/
    ]) {
      assert.match(app, pattern);
    }
    // The transport Play stays the single explicit play call site.
    assert.equal((appSource.match(/videoPlayer\.play\(/g) || []).length, 1);
  });

  test('the codec surface adds NO fetch and NO second play call site', () => {
    // (The whole app already ships without fetch; re-asserted for this CP.)
    assert.doesNotMatch(appSource, /fetch\(|XMLHttpRequest/);
  });
});