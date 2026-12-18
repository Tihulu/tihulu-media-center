/**
 * Audio Track Tests — TIHULU Portable UI (media.audio.track)
 *
 * The browser port of the frozen legacy audio-channel picker
 * (kaffeine_next/captions_overlay.py:1593-1608 "Whisper source audio
 * channel" QComboBox + subtitle_tracks.py BroadcastAudioTrack
 * descriptors): a select list fed by the video element's REAL audioTracks
 * API, one selection that ENABLES the picked track and DISABLES the others
 * through that same shipped API, and the source-change guard that retires
 * the previous source's list. No backend, no bridge, no Qt, no quality
 * change, no autoplay, no fetch.
 *
 * A browser without the audioTracks API (or a source exposing no audio
 * track) keeps the selector HIDDEN and disabled — the honest empty state,
 * exactly like the shipped caption selector's fallback. Volume/mute (CP62,
 * media-audio.js) are a separate control and stay untouched.
 *
 * Pure registry contracts run against the SHIPPED state.js module; the DOM
 * wiring is asserted against the shipped app.js/index.html sources
 * (comments stripped), exactly like the external-subtitle and full-file
 * wiring guards. No behavior is duplicated or monkey-patched here.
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
  unloadMedia,
  setAudioTracks,
  setAudioTrack,
  MAX_AUDIO_TRACKS,
  MAX_AUDIO_TRACK_LABEL_CHARS
} from './state.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const appSource = readFileSync(join(HERE, 'app.js'), 'utf8');
const htmlSource = readFileSync(join(HERE, 'index.html'), 'utf8');
const mediaAudioSource = readFileSync(join(HERE, 'media-audio.js'), 'utf8');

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

// The elements a real browser exposes on its AudioTrackList.
const elementTracks = [
  { id: 'element:0', label: 'English (AC3)', language: 'en' },
  { id: 'element:1', label: 'Turkce', language: 'tr' },
  { id: 'element:2', label: '', language: 'de' }
];

describe('audio track registry — the element\'s real tracks only', () => {
  beforeEach(() => {
    resetState();
    mockBlobUrls.clear();
  });

  test('a published list selects the FIRST track (the element default)', () => {
    setAudioTracks(elementTracks);
    const audio = getState().audio;
    assert.equal(audio.tracks.length, 3);
    assert.equal(audio.activeTrack.id, 'element:0');   // the element's own default
    assert.equal(audio.activeTrack.label, 'English (AC3)');
    assert.equal(audio.activeTrack.language, 'en');
    assert.equal(audio.tracks[2].label, 'Audio 3');   // an empty label is stated
  });

  test('a republished list keeps a surviving selection', () => {
    setAudioTracks(elementTracks);
    setAudioTrack('element:1');
    assert.equal(getState().audio.activeTrack.id, 'element:1');
    setAudioTracks(elementTracks);                    // same source, republished
    assert.equal(getState().audio.activeTrack.id, 'element:1');
  });

  test('every entry is bounded, JSON-safe metadata of the current source', () => {
    setAudioTracks(elementTracks);
    const stored = getState().audio;
    assert.deepEqual(stored.tracks[0], {
      id: 'element:0', label: 'English (AC3)', language: 'en', source: 'element'
    });
    // State is deep-cloned for readers: a caller can never reach the live list.
    stored.tracks.push({ id: 'element:9' });
    assert.equal(getState().audio.tracks.length, 3);
  });

  test('an unknown id selects NOTHING rather than inventing a selection', () => {
    setAudioTracks(elementTracks);
    setAudioTrack('element:7');                       // not in the current list
    assert.equal(getState().audio.activeTrack, null);
    setAudioTrack('');                               // the empty fallback option
    assert.equal(getState().audio.activeTrack, null);
    setAudioTrack(null);                             // a fabricated selection
    assert.equal(getState().audio.activeTrack, null);
  });

  test('bounds the track count at MAX_AUDIO_TRACKS (first entries, capped)', () => {
    const many = [];
    for (let i = 0; i < MAX_AUDIO_TRACKS + 8; i++) {
      many.push({ id: `element:${i}`, label: `T${i}` });
    }
    setAudioTracks(many);
    const audio = getState().audio;
    assert.equal(audio.tracks.length, MAX_AUDIO_TRACKS);          // the cap, never more
    assert.equal(audio.tracks[MAX_AUDIO_TRACKS - 1].label, `T${MAX_AUDIO_TRACKS - 1}`);
  });

  test('bounds a track label at MAX_AUDIO_TRACK_LABEL_CHARS', () => {
    setAudioTracks([{ id: 'element:0', label: 'x'.repeat(MAX_AUDIO_TRACK_LABEL_CHARS + 5000) }]);
    const stored = getState().audio.tracks[0];
    assert.equal(stored.label.length, MAX_AUDIO_TRACK_LABEL_CHARS);
  });

  test('a malformed entry is dropped, never repaired into a fake track', () => {
    setAudioTracks([
      null,                                         // not an object
      { label: 'no id' },                            // missing the element id
      { id: 'element:0' },                           // label-less is stated
      { id: 'element:1', label: '  ' },              // blank label is replaced
      'element:2'                                    // not an object
    ]);
    const audio = getState().audio;
    assert.equal(audio.tracks.length, 2);
    assert.equal(audio.tracks[0].label, 'Audio 1');
    assert.equal(audio.tracks[1].label, 'Audio 2');
    assert.equal(audio.activeTrack.id, 'element:0');
  });

  test('a non-array publish keeps the honest empty state', () => {
    setAudioTracks(null);
    assert.deepEqual(getState().audio, { tracks: [], activeTrack: null });
    setAudioTracks({ length: 2 });
    assert.deepEqual(getState().audio, { tracks: [], activeTrack: null });
  });

  test('single-track media selects that track (one enabled track is enough)', () => {
    setAudioTracks([{ id: 'element:0', label: 'English (AC3)', language: 'en' }]);
    const audio = getState().audio;
    assert.equal(audio.tracks.length, 1);
    assert.equal(audio.activeTrack.id, 'element:0');
  });
});

describe('audio track selection — current source only (stale-select guard)', () => {
  beforeEach(() => {
    resetState();
    mockBlobUrls.clear();
  });

  test('STALE SELECT: a new File source retires the list and its selection', () => {
    loadMediaPaused(new MockFile('movie.mp4'));
    setAudioTracks(elementTracks);
    setAudioTrack('element:1');
    assert.equal(getState().audio.tracks.length, 3);
    // A DIFFERENT source loads: its tracks and the selection are gone.
    loadMediaPaused(new MockFile('other.mp4'));
    assert.deepEqual(getState().audio, { tracks: [], activeTrack: null });
  });

  test('STALE SELECT: a configured (host-served) source retires it too', () => {
    setAudioTracks(elementTracks);
    setAudioTrack('element:2');
    setExternalMediaSourcePaused('https://127.0.0.1:1/media.mp4');
    assert.deepEqual(getState().audio, { tracks: [], activeTrack: null });
  });

  test('unloadMedia retires the list without touching the transport', () => {
    loadMediaPaused(new MockFile('movie.mp4'));
    setAudioTracks(elementTracks);
    setAudioTrack('element:1');
    unloadMedia();
    assert.deepEqual(getState().audio, { tracks: [], activeTrack: null });
    assert.equal(getState().playback, 'empty');       // the queue is not the transport
  });
});

describe('app.js / index.html wiring (shipped sources)', () => {
  const app = stripComments(appSource);

  // The audio-track block: from the collector to the option builder. Every
  // "no X" assertion below runs on the COMMENT-STRIPPED source so prose can
  // never satisfy a guard.
  const audioBlock = app.slice(
    app.indexOf('function collectAudioTracks('),
    app.indexOf('function updateAudioTrackOptions(')
  );

  test('index.html ships the audio selector exactly once, hidden and disabled by default', () => {
    const matches = htmlSource.match(/id="audio-track"/g) || [];
    assert.equal(matches.length, 1, 'index.html must contain exactly one id="audio-track"');
    assert.match(htmlSource, /<select id="audio-track" aria-label="Audio track" hidden disabled>/);
    assert.match(htmlSource, /<option value="">No audio tracks<\/option>/);
  });

  test('app.js binds exactly that element', () => {
    assert.match(appSource, /audioTrack: document\.getElementById\('audio-track'\)/);
    assert.match(appSource, /elements\.audioTrack\.addEventListener\('change', handleAudioTrackChange\);/);
  });

  test('the track list comes from the video element audioTracks API', () => {
    assert.match(appSource, /function collectAudioTracks\(\) \{/);
    assert.match(appSource, /elements\.videoPlayer \? elements\.videoPlayer\.audioTracks : null/);
    // No API (or no list) means no fabricated track: the empty collect.
    assert.match(app, /if \(!list \|\| typeof list\.length !== 'number'\) return tracks;/);
    assert.match(appSource, /audioTracks\.addEventListener\('addtrack', refreshAudioTracks\);/);
    assert.match(appSource, /audioTracks\.addEventListener\('removetrack', refreshAudioTracks\);/);
    // The refresh publishes ONLY the current element's own list.
    assert.match(app, /function refreshAudioTracks\(\) \{\s*setAudioTracks\(collectAudioTracks\(\)\);\s*\}/);
    assert.match(appSource, /refreshAudioTracks\(\);\s*\}/);   // called on loadedmetadata
  });

  test('the collect and the apply are BOUNDED at MAX_AUDIO_TRACKS', () => {
    // Import-line contract: CRLF-tolerant so a Windows checkout (git autocrlf)
    // tests the same shipped source as Linux/macOS.
    assert.match(appSource, /\r?\n\s+MAX_AUDIO_TRACKS,\r?\n/);  // imported from state.js
    assert.equal((app.match(/MAX_AUDIO_TRACKS/g) || []).length, 3);
    // collect loop bound
    assert.match(app, /for \(let i = 0; i < list\.length && i < MAX_AUDIO_TRACKS; i\+\+\) \{/);
    // apply loop bound
    assert.match(app, /for \(let i = 0; i < list\.length && i < MAX_AUDIO_TRACKS; i\+\+\) \{/);
  });

  test('the selection enables the picked track and disables the others via the shipped API', () => {
    assert.match(appSource, /function applyAudioTrackSelection\(trackId\) \{/);
    assert.match(appSource, /function handleAudioTrackChange\(e\) \{/);
    assert.match(app, /if \(!collectAudioTracks\(\)\.some\(t => t\.id === trackId\)\) return;/);
    // The shipped per-track enabled API: exactly one track enabled per list.
    assert.match(app, /track\.enabled = `element:\$\{i\}` === trackId;/);
    assert.equal((app.match(/track\.enabled =/g) || []).length, 1);
    // A refused setter must not leave the UI claiming a change that did not
    // happen: the shipped catch block states it (raw source: the guard strips
    // comments so prose can never satisfy a wiring assertion).
    assert.match(appSource, /\} catch \{\s*\/\/ Unsupported platform setter/);
    // The state records the selection BEFORE the element follows.
    assert.match(app, /setAudioTrack\(trackId\);\s*applyAudioTrackSelection\(trackId\);/);
  });

  test('the selector stays hidden until the REAL API has real tracks (empty = hidden)', () => {
    assert.match(app, /const audioApi = Boolean\(elements\.videoPlayer && elements\.videoPlayer\.audioTracks\);/);
    assert.match(app, /elements\.audioTrack\.hidden = !audioApi \|\| audioTracks\.length === 0;/);
    // The published count feeds the visibility: a no-API environment never
    // shows a selector (collectAudioTracks() returned [] for it).
    assert.match(appSource, /setAudioTracks\(collectAudioTracks\(\)\)/);
  });

  test('single-track media is stated and DISABLED; live only with 2+ tracks', () => {
    assert.match(app,
      /elements\.audioTrack\.disabled = !hasMedia \|\| hasError \|\| audioTracks\.length < 2;/);
    assert.match(app, /elements\.audioTrack\.value = state\.audio\.activeTrack\?\.id \|\| '';/);
  });

  test('the select rebuilds on track IDENTITY, never a stale count guard', () => {
    assert.match(appSource, /function updateAudioTrackOptions\(tracks\) \{/);
    assert.match(appSource, /const signature = tracks\.map\(t => t\.id\)\.join\('\\u0000'\);/);
    assert.match(appSource, /if \(signature === lastAudioTrackSignature\) return;/);
    assert.doesNotMatch(appSource, /lastAudioTrackCount/);
    // The empty fallback stays: no real tracks means the stated empty option.
    // ai.languages: the honest empty option is written through the language
    // catalog (the shipped English value of audio.track.empty is the same
    // "No audio tracks" string the HTML shipped).
    assert.match(appSource, /option\.textContent = translate\('audio\.track\.empty', currentLanguage\(\)\);/);
  });

  test('the audio path NEVER plays, never fetches, never changes quality', () => {
    assert.ok(audioBlock.length > 0, 'the audio-track block must exist');
    assert.doesNotMatch(audioBlock, /\.play\(\)|autoplay/);
    assert.doesNotMatch(audioBlock, /fetch\(|WebSocket|postMessage|XMLHttpRequest/);
    assert.doesNotMatch(audioBlock, /playbackRate/);          // NO quality change
    // Volume and mute (CP62) are never written by the selector.
    assert.doesNotMatch(audioBlock, /\.volume|\.muted|volumeSlider|muteBtn|setEnabled/);
  });

  test('the EXISTING volume/mute control (CP62) stays intact and unconflicted', () => {
    // The shipped module is unchanged and still the single volume/mute owner:
    // it knows nothing about audioTracks and imports nothing.
    assert.match(mediaAudioSource, /export function createMediaAudioControls\(media, slider, muteButton\)/);
    assert.doesNotMatch(mediaAudioSource, /audioTracks/);
    assert.doesNotMatch(mediaAudioSource, /^\s*import\s/m);
    // app.js still creates it exactly once and destroys it on cleanup.
    assert.equal((app.match(/createMediaAudioControls\(/g) || []).length, 1);
    assert.match(appSource, /audioControls = createMediaAudioControls\(/);
    assert.match(appSource, /if \(audioControls\) audioControls\.destroy\(\);/);
    assert.match(appSource, /if \(audioControls\) audioControls\.setEnabled\(enabled\);/);
    // The transport enable gate (CP62/CP70) is unchanged by the new selector.
    assert.match(appSource, /if \(!hasMedia \|\| hasError\) enableTransportControls\(false\);/);
  });

  test('the ASR / translation / playlist / Stop ownership is UNCHANGED', () => {
    // The generated caption surfaces still key off their own state only.
    assert.match(app, /const activeCues = asrState\.enabled === true/);
    assert.match(app, /translatedCueText\(t\.cues \|\| \[\], currentTimeMs\)/);
    assert.match(app, /fullFileCuesActive/);
    // The user Stop and the visible playlist keep their shipped ownership.
    assert.match(appSource, /async function stopPlayback\(\)/);
    assert.match(appSource, /function updatePlaylistItems\(playlist\)/);
    // The audio-track block itself never touches them.
    for (const pattern of [/asr/i, /translation/i, /playlist/i, /stopPlayback/, /toggleASR/]) {
      assert.doesNotMatch(audioBlock, pattern);
    }
  });

  test('app.js adds NO fetch/upload and NO second play call site', () => {
    assert.doesNotMatch(appSource, /fetch\(|XMLHttpRequest/);
    // videoPlayer.play() remains exactly one call site (the transport toggle).
    assert.equal((appSource.match(/videoPlayer\.play\(/g) || []).length, 1);
  });
});