/**
 * External Subtitle Track Tests — TIHULU Portable UI
 *
 * The browser port of the frozen legacy subtitle picker
 * (acceptance_fixes.py:126-141 + mediawidget subtitleBox): an EXISTING
 * caption-track select list fed by the video element's REAL textTracks API,
 * an owner-picked .srt/.vtt file parsed into BOUNDED cues, and the
 * stale-select guard that retires a track when the source changes. No
 * backend, no bridge, no Qt, no download, no autoplay.
 *
 * Pure parse and state contracts run against the SHIPPED state.js module;
 * the DOM wiring is asserted against the shipped app.js/index.html sources
 * (comments stripped), exactly like the analysis and full-file wiring
 * guards. No behavior is duplicated or monkey-patched here.
 */

import { test, describe, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

import {
  getState,
  resetState,
  loadMediaPaused,
  setExternalMediaSourcePaused,
  setCaptionTracks,
  setCaptionTrack,
  setExternalCaptionTrack,
  clearExternalCaptionTracks,
  parseSubtitleFile,
  MAX_SUBTITLE_FILE_BYTES,
  MAX_SUBTITLE_CUES,
  MAX_SUBTITLE_CUE_TEXT_CHARS
} from './state.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const appSource = readFileSync(join(HERE, 'app.js'), 'utf8');
const htmlSource = readFileSync(join(HERE, 'index.html'), 'utf8');

/** Remove comments so wiring assertions never match prose. */
function stripComments(source) {
  return source.replace(/\/\*[\s\S]*?\*\//g, ' ').replace(/(^|\s)\/\/[^\n]*/g, '$1');
}

// Mock File + URL for the state loaders, the pattern state.test.js uses.
class MockFile {
  constructor(name, type = 'video/mp4', size = 1000) {
    this.name = name;
    this.type = type;
    this.size = size;
  }
}

const mockBlobUrls = new Map();
global.URL = {
  createObjectURL: (file) => {
    const url = `blob:mock/${file.name}`;
    mockBlobUrls.set(url, file);
    return url;
  },
  revokeObjectURL: (url) => {
    mockBlobUrls.delete(url);
  }
};

const SRT = [
  '1',
  '00:00:01,000 --> 00:00:02,000',
  'Hello',
  '',
  '2',
  '00:01:02,500 --> 00:01:04,500',
  'Line A',
  'Line B',
  ''
].join('\n');

describe('parseSubtitleFile — bounded .srt/.vtt parsing', () => {
  test('parses SRT blocks into media-ms cues with sequential ids', () => {
    const result = parseSubtitleFile({ name: 'a.srt', size: SRT.length, text: SRT });
    assert.equal(result.ok, true);
    assert.equal(result.format, 'srt');
    assert.equal(result.cues.length, 2);
    assert.deepEqual(result.cues[0], { cue_id: '1', start_ms: 1000, end_ms: 2000, text: 'Hello' });
    assert.deepEqual(result.cues[1], { cue_id: '2', start_ms: 62500, end_ms: 64500, text: 'Line A\nLine B' });
  });

  test('tolerates BOM and CRLF line endings', () => {
    const result = parseSubtitleFile({ name: 'a.srt', size: 1, text: '\uFEFF1\r\n00:00:01,000 --> 00:00:02,000\r\nHello\r\n' });
    assert.equal(result.ok, true);
    assert.equal(result.cues.length, 1);
    assert.equal(result.cues[0].text, 'Hello');
  });

  test('parses WebVTT header, cue settings, tags and the MM:SS form', () => {
    const vtt = 'WEBVTT\n\nNOTE a comment\n\n1\n00:00:01.000 --> 00:00:02.000 line:90% align:middle\nHello <b>bold</b>\n\n2\n01:05.500 --> 01:06.250\nshort\n';
    const result = parseSubtitleFile({ name: 'a.vtt', size: 1, text: vtt });
    assert.equal(result.ok, true);
    assert.equal(result.format, 'vtt');
    assert.equal(result.cues.length, 2);
    assert.equal(result.cues[0].start_ms, 1000);
    assert.equal(result.cues[0].text, 'Hello bold');      // tags stripped
    assert.equal(result.cues[1].start_ms, 65500);         // MM:SS.mmm short form
    assert.equal(result.cues[1].end_ms, 66250);
  });

  test('a malformed timestamp or reversed interval drops only that cue', () => {
    const srt = '1\nnot a time --> other\nx\n\n2\n00:00:05,000 --> 00:00:02,000\nreversed\n\n3\n00:00:06,000 --> 00:00:07,000\nkept\n';
    const result = parseSubtitleFile({ name: 'a.srt', size: 1, text: srt });
    assert.equal(result.ok, true);
    assert.equal(result.cues.length, 1);
    assert.equal(result.cues[0].text, 'kept');
  });

  test('an INVALID SRT (no parseable cue) yields no track', () => {
    assert.deepEqual(
      parseSubtitleFile({ name: 'a.srt', size: 1, text: 'garbage\nno timings here\n' }),
      { ok: false, error: 'no_cues' });
    assert.deepEqual(
      parseSubtitleFile({ name: 'a.srt', size: 1, text: '   \n\n' }),
      { ok: false, error: 'empty_file' });
  });

  test('rejects a non-.srt/.vtt name before any parse', () => {
    assert.deepEqual(
      parseSubtitleFile({ name: 'a.txt', size: 1, text: SRT }),
      { ok: false, error: 'unsupported_format' });
    assert.equal(parseSubtitleFile({ name: 'a.SRT', size: 1, text: SRT }).ok, true);
  });

  test('refuses an oversized owner file BEFORE reading it', () => {
    assert.deepEqual(
      parseSubtitleFile({ name: 'a.srt', size: MAX_SUBTITLE_FILE_BYTES + 1, text: SRT }),
      { ok: false, error: 'file_too_large' });
  });

  test('bounds the cue count at MAX_SUBTITLE_CUES', () => {
    let big = '';
    for (let i = 0; i < MAX_SUBTITLE_CUES + 1; i++) {
      const mm = String(Math.floor(i / 60) % 60).padStart(2, '0');
      const ss = String(i % 60).padStart(2, '0');
      big += `${i}\n00:${mm}:${ss},000 --> 00:${mm}:${ss},500\nc${i}\n\n`;
    }
    const result = parseSubtitleFile({ name: 'big.srt', size: 1, text: big });
    assert.equal(result.ok, true);
    assert.equal(result.cues.length, MAX_SUBTITLE_CUES);       // the cap, never more
    assert.equal(result.cues[0].text, 'c0');
    assert.equal(result.cues[result.cues.length - 1].text, `c${MAX_SUBTITLE_CUES - 1}`);
  });

  test('bounds each cue text at MAX_SUBTITLE_CUE_TEXT_CHARS', () => {
    const srt = `1\n00:00:01,000 --> 00:00:02,000\n${'x'.repeat(MAX_SUBTITLE_CUE_TEXT_CHARS + 1000)}\n`;
    const result = parseSubtitleFile({ name: 'a.srt', size: 1, text: srt });
    assert.equal(result.cues[0].text.length, MAX_SUBTITLE_CUE_TEXT_CHARS);
  });
});

describe('caption track registry', () => {
  beforeEach(() => {
    resetState();
    mockBlobUrls.clear();
  });

  test('a published list keeps a surviving selection, else selects the LAST track', () => {
    setCaptionTracks([{ id: 'element:0', source: 'element' }, { id: 'element:1', source: 'element' }]);
    assert.equal(getState().captions.activeTrack.id, 'element:1');   // legacy last-track parity
    setCaptionTrack('element:0');
    setCaptionTracks([{ id: 'element:0', source: 'element' }, { id: 'element:1', source: 'element' }]);
    assert.equal(getState().captions.activeTrack.id, 'element:0');   // survives a republish
    setCaptionTracks([]);
    assert.equal(getState().captions.activeTrack, null);
  });

  test('the owner-loaded file track is appended last and selected at once', () => {
    setCaptionTracks([{ id: 'element:0', label: 'English', source: 'element' }]);
    const entry = setExternalCaptionTrack({
      label: 'movie.srt', source: 'file',
      cues: [{ cue_id: '1', start_ms: 1000, end_ms: 2000, text: 'Hello' }]
    });
    const tracks = getState().captions.tracks;
    assert.equal(tracks.length, 2);
    assert.equal(tracks[1].id, entry.id);
    assert.equal(tracks[1].source, 'file');
    assert.equal(tracks[1].cues.length, 1);
    assert.equal(getState().captions.activeTrack.id, entry.id);    // explicit user pick wins
  });

  test('a second file replaces the first file track, element tracks survive', () => {
    setCaptionTracks([{ id: 'element:0', source: 'element' }]);
    const first = setExternalCaptionTrack({ label: 'a.srt', source: 'file', cues: [] });
    const second = setExternalCaptionTrack({ label: 'b.srt', source: 'file', cues: [] });
    const tracks = getState().captions.tracks;
    assert.equal(tracks.length, 2);
    assert.equal(tracks[1].id, second.id);
    assert.notEqual(second.id, first.id);
    assert.equal(tracks[0].id, 'element:0');
  });

  test('rejects a track that is not an owner file track', () => {
    assert.throws(() => setExternalCaptionTrack({ label: 'x', cues: [] }), /external subtitle track/);
    assert.throws(() => setExternalCaptionTrack({ label: 'x', source: 'element' }), /external subtitle track/);
  });

  test('clearExternalCaptionTracks keeps the element tracks only', () => {
    setCaptionTracks([{ id: 'element:0', source: 'element' }]);
    setExternalCaptionTrack({ label: 'a.srt', source: 'file', cues: [] });
    clearExternalCaptionTracks();
    const tracks = getState().captions.tracks;
    assert.equal(tracks.length, 1);
    assert.equal(tracks[0].id, 'element:0');
    assert.equal(getState().captions.activeTrack.id, 'element:0');
  });

  test('STALE SELECT: a new File source retires the loaded track and its cues', () => {
    loadMediaPaused(new MockFile('movie.mp4'));
    setCaptionTracks([{ id: 'element:0', source: 'element' }]);
    setExternalCaptionTrack({
      label: 'movie.srt', source: 'file',
      cues: [{ cue_id: '1', start_ms: 1000, end_ms: 2000, text: 'Hello' }]
    });
    assert.equal(getState().captions.tracks.length, 2);
    // A DIFFERENT source loads: the previously selected track is gone.
    loadMediaPaused(new MockFile('other.mp4'));
    assert.deepEqual(getState().captions.tracks, []);
    assert.equal(getState().captions.activeTrack, null);
  });

  test('STALE SELECT: a configured (host-served) source retires it too', () => {
    setExternalCaptionTrack({ label: 'movie.srt', source: 'file', cues: [] });
    setExternalMediaSourcePaused('https://127.0.0.1:1/media.mp4');
    assert.deepEqual(getState().captions.tracks, []);
    assert.equal(getState().captions.activeTrack, null);
  });

  test('a source change keeps the caption appearance preference', () => {
    setExternalCaptionTrack({ label: 'a.srt', source: 'file', cues: [] });
    loadMediaPaused(new MockFile('movie.mp4'));
    assert.equal(getState().captions.appearance.size, 100);
    assert.equal(getState().captions.enabled, false);
  });
});

describe('app.js / index.html wiring (shipped sources)', () => {
  const app = stripComments(appSource);

  test('index.html ships the caption-file button and the external overlay once', () => {
    for (const id of ['caption-file-btn', 'caption-file-status', 'external-subtitle-overlay']) {
      const matches = htmlSource.match(new RegExp(`id="${id}"`, 'g')) || [];
      assert.equal(matches.length, 1, `index.html must contain exactly one id="${id}"`);
    }
    assert.match(htmlSource, /<button id="caption-file-btn" class="secondary-btn" aria-label="Load subtitle file" disabled>/);
    assert.match(htmlSource, /<div id="external-subtitle-overlay" class="caption-overlay"/);
  });

  test('app.js binds exactly those elements', () => {
    for (const id of ['caption-file-btn', 'caption-file-status', 'external-subtitle-overlay']) {
      assert.match(appSource, new RegExp(`getElementById\\('${id}'\\)`));
    }
  });

  test('the subtitle picker is a browser File input, OWNER FILE ONLY', () => {
    assert.match(appSource, /function createSubtitleFileInput\(\) \{/);
    assert.match(appSource, /input\.type = 'file';/);
    assert.match(appSource, /input\.accept = '\.srt,\.vtt';/);
    assert.match(appSource, /reader\.readAsText\(file\);/);
    // NO download, NO fetch, NO upload, NO websocket anywhere in the wiring.
    assert.doesNotMatch(appSource, /fetch\(|WebSocket|postMessage/);
    assert.doesNotMatch(appSource, /XMLHttpRequest/);
  });

  test('the picker click opens the input and the change reads the file', () => {
    assert.match(appSource,
      /elements\.captionFileBtn\.addEventListener\('click', \(\) => elements\.subtitleFileInput\.click\(\)\);/);
    assert.match(appSource,
      /elements\.subtitleFileInput\.addEventListener\('change', handleSubtitleFileSelect\);/);
    assert.match(appSource, /async function handleSubtitleFileSelect\(e\) \{/);
  });

  test('the read is bounded BEFORE it starts and a stale read is abandoned', () => {
    assert.match(appSource,
      /if \(typeof file\.size === 'number' && file\.size > MAX_SUBTITLE_FILE_BYTES\) \{/);
    // Stale-select guard: a source load that supersedes the read abandons it.
    assert.match(appSource,
      /async function handleSubtitleFileSelect\(e\) \{[\s\S]*?const loadToken = sourceLoadToken;[\s\S]*?if \(loadToken !== sourceLoadToken\) return;/);
    // A refused or failed file never registers a track.
    assert.match(appSource, /const parsed = parseSubtitleFile\(\{ name: file\.name, size: file\.size, text \}\);/);
    assert.match(appSource, /if \(!parsed\.ok\) \{/);
    // The registered entry is a FILE-source track (the state registry rejects
    // anything else): an end-to-end smoke of the shipped wiring proved this
    // exact call once threw without the source marker.
    assert.match(appSource, /setExternalCaptionTrack\(\{ label: file\.name, source: 'file', cues: parsed\.cues \}\);/);
  });

  test('the track list comes from the video element textTracks API', () => {
    assert.match(appSource, /function collectElementTracks\(\) \{/);
    assert.match(appSource, /elements\.videoPlayer\.textTracks/);
    assert.match(appSource, /textTracks\.addEventListener\('addtrack', refreshCaptionTracks\)/);
    assert.match(appSource, /textTracks\.addEventListener\('removetrack', refreshCaptionTracks\)/);
  });

  test('the select rebuilds on track IDENTITY, never a stale count guard', () => {
    assert.match(appSource, /function updateCaptionTrackOptions\(tracks\) \{/);
    assert.match(appSource, /const signature = tracks\.map\(t => t\.id\)\.join\('\\u0000'\);/);
    assert.match(appSource, /if \(signature === lastTrackSignature\) return;/);
    assert.doesNotMatch(appSource, /lastTrackCount/);
    // The empty fallback stays: no tracks means the disabled placeholder.
    // ai.languages: the honest empty option is written through the language
    // catalog (the shipped English value of caption.track.empty is the same
    // "No captions available" string the HTML shipped).
    assert.match(appSource, /option\.textContent = translate\('caption\.track\.empty', currentLanguage\(\)\);/);
  });

  test('the external overlay is a SEPARATE surface from ASR/translation', () => {
    // Rendered from its own block, gated by the loaded source, the caption
    // master switch and the active FILE track — never by the ASR state.
    assert.match(appSource,
      /if \(elements\.externalSubtitleOverlay\) \{[\s\S]*?active\.source === 'file'[\s\S]*?activeCueText\(externalCues, currentTimeMs\)/);
    assert.match(appSource,
      /const text = hasMedia && !hasError && state\.captions\.enabled && externalCues\.length > 0/);
    // Hidden means cleared, same obsolete-phrase rule as the generated overlays.
    assert.match(appSource,
      /externalSubtitleOverlay\.hidden = true;[\s\S]*?externalSubtitleOverlay\.textContent = ''/);
    // Appearance is the one user setting for every caption surface.
    assert.match(appSource,
      /applyAppearanceToElement\(externalOverlay, usePending \? pending : applied\);/);
    // The generated ASR/translation overlay blocks are untouched by this file
    // chunk: their rendering still keys off the analysis state only.
    assert.match(appSource, /const activeCues = asrState\.enabled === true/);
  });

  test('the subtitle path NEVER plays media (no autoplay)', () => {
    const handler = appSource.slice(
      appSource.indexOf('async function handleSubtitleFileSelect'),
      appSource.indexOf('function readOwnerFileText'));
    assert.ok(handler.length > 0, 'handleSubtitleFileSelect must exist');
    assert.doesNotMatch(handler, /\.play\(\)/);
    assert.doesNotMatch(handler, /autoplay/);
  });
});