/**
 * Playlist Queue Tests — TIHULU Portable UI
 *
 * The playback.playlist feature: a visible queue with add/remove/clear and
 * exact-bounds next/previous, where NOTHING in the queue ever starts playback
 * (the frozen legacy contract, acceptance_fixes.py:116-118 — appended sources
 * queue with autoplay=false — and patch_upstream.py:135-144 — the playlist
 * must not start playback before the pre-pass; play routes every source).
 *
 * Three layers, all against the SHIPPED files:
 *   1. state.js — the pure queue API (real module import, no monkey-patching).
 *   2. index.html — the visible playlist panel markup (DOM contract).
 *   3. app.js — static wiring guards: the queue can never call play(); the
 *      one and only play() call site stays the explicit transport toggle.
 *
 * Run with: node --test playlist.test.js
 */

import { test, describe, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

import {
  getState,
  subscribe,
  addToPlaylist,
  setPlaylistCurrent,
  removeFromPlaylist,
  clearPlaylist,
  nextPlaylistItem,
  previousPlaylistItem,
  loadMediaPaused,
  setMediaEnded,
  setExternalMediaSourcePaused,
  resetState,
  PlaybackState
} from './state.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const htmlSource = readFileSync(join(HERE, 'index.html'), 'utf8');
const appSource = readFileSync(join(HERE, 'app.js'), 'utf8');
const stateSource = readFileSync(join(HERE, 'state.js'), 'utf8');

// Node has no blob-URL store: the SAME environment mock the shipped
// state.test.js uses, so the real loadMediaPaused implementation can run.
const realCreateObjectURL = globalThis.URL.createObjectURL;
const realRevokeObjectURL = globalThis.URL.revokeObjectURL;
const mockBlobUrls = new Set();
globalThis.URL.createObjectURL = () => `blob:mock/${mockBlobUrls.size}`;
globalThis.URL.revokeObjectURL = (url) => mockBlobUrls.delete(url);

/** Comment-stripped app.js so wiring assertions never match prose. */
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

describe('Playlist state — add', () => {
  beforeEach(() => {
    resetState();
  });

  test('appends entries with ids and keeps them JSON-safe', () => {
    const added = addToPlaylist([
      { name: 'a.mp4', type: 'video/mp4' },
      { name: 'b.mp3', type: 'audio/mpeg' }
    ]);
    assert.equal(added.length, 2);
    assert.deepEqual(getState().playlist.items.map((i) => i.name),
      ['a.mp4', 'b.mp3']);
    // The state snapshot stays JSON-serializable (deep clone must not throw).
    assert.deepEqual(JSON.parse(JSON.stringify(getState().playlist)),
      getState().playlist);
  });

  test('the first append into an empty queue selects the item, nothing plays', () => {
    addToPlaylist([{ name: 'a.mp4', type: 'video/mp4' }]);
    const state = getState();
    assert.equal(state.playlist.current, 0);
    // Selection is NOT playback: the playback state is untouched.
    assert.equal(state.playback, PlaybackState.EMPTY);
    assert.equal(state.media.paused, true);
  });

  test('a later append NEVER steals the current selection', () => {
    addToPlaylist([{ name: 'a.mp4', type: 'video/mp4' }]);
    addToPlaylist([{ name: 'b.mp4', type: 'video/mp4' }]);
    assert.equal(getState().playlist.current, 0);
    assert.equal(getState().playlist.items.length, 2);
  });

  test('appending never changes the playback state (no autoplay)', () => {
    addToPlaylist([{ name: 'a.mp4', type: 'video/mp4' }]);
    const before = getState().playback;
    addToPlaylist([{ name: 'b.mp4', type: 'video/mp4' }]);
    assert.equal(getState().playback, before);
  });

  test('rejects entries without a name and non-array input', () => {
    assert.throws(() => addToPlaylist('a.mp4'), /array/i);
    assert.throws(() => addToPlaylist([{ type: 'video/mp4' }]), /name/);
    assert.throws(() => addToPlaylist([null]), /name/);
  });

  test('notifies subscribers exactly once per append', () => {
    let calls = 0;
    const off = subscribe(() => { calls += 1; });
    addToPlaylist([{ name: 'a.mp4', type: 'video/mp4' }]);
    assert.equal(calls, 1);
    off();
  });
});

describe('Playlist state — exact bounds and removal', () => {
  beforeEach(() => {
    resetState();
    addToPlaylist([
      { name: 'a.mp4', type: 'video/mp4' },
      { name: 'b.mp4', type: 'video/mp4' },
      { name: 'c.mp4', type: 'video/mp4' }
    ]);
  });

  test('setPlaylistCurrent enforces exact bounds', () => {
    setPlaylistCurrent(2);
    assert.equal(getState().playlist.current, 2);
    assert.throws(() => setPlaylistCurrent(3), /out of bounds/);
    assert.throws(() => setPlaylistCurrent(-1), /out of bounds/);
    assert.throws(() => setPlaylistCurrent(1.5), /out of bounds/);
    assert.equal(getState().playlist.current, 2, 'a rejected step never moves');
  });

  test('removing an item before current shifts the selection', () => {
    setPlaylistCurrent(2);
    removeFromPlaylist(0);
    assert.deepEqual(getState().playlist.items.map((i) => i.name), ['b.mp4', 'c.mp4']);
    assert.equal(getState().playlist.current, 1);
  });

  test('removing the CURRENT item never auto-advances', () => {
    setPlaylistCurrent(1);
    removeFromPlaylist(1);
    assert.equal(getState().playlist.current, -1,
      'the queue must not silently advance to the shifted item');
    assert.equal(getState().playlist.items.length, 2);
  });

  test('removing an item after current keeps the selection', () => {
    setPlaylistCurrent(0);
    removeFromPlaylist(2);
    assert.equal(getState().playlist.current, 0);
    assert.equal(getState().playlist.items.length, 2);
  });

  test('removal enforces exact bounds and never throws state away', () => {
    assert.throws(() => removeFromPlaylist(3), /out of bounds/);
    assert.throws(() => removeFromPlaylist(-1), /out of bounds/);
    assert.equal(getState().playlist.items.length, 3);
  });

  test('clear empties the queue and the selection, playback untouched', () => {
    setPlaylistCurrent(1);
    clearPlaylist();
    const state = getState();
    assert.deepEqual(state.playlist.items, []);
    assert.equal(state.playlist.current, -1);
    assert.equal(state.playback, PlaybackState.EMPTY,
      'clearing the queue is not a transport action');
  });

  test('next/previous walk exactly between the bounds, never wrap', () => {
    setPlaylistCurrent(0);
    assert.equal(nextPlaylistItem(), 1);
    assert.equal(nextPlaylistItem(), 2);
    assert.equal(nextPlaylistItem(), null, 'no wrap past the last item');
    assert.equal(getState().playlist.current, 2);
    assert.equal(previousPlaylistItem(), 1);
    assert.equal(previousPlaylistItem(), 0);
    assert.equal(previousPlaylistItem(), null, 'no wrap before the first item');
    assert.equal(getState().playlist.current, 0);
  });

  test('next/previous without a selection or on an empty queue return null', () => {
    clearPlaylist();
    assert.equal(nextPlaylistItem(), null);
    assert.equal(previousPlaylistItem(), null);
    addToPlaylist([{ name: 'x.mp4', type: 'video/mp4' }]);
    assert.equal(getState().playlist.current, 0, 'fresh append is selected');
    assert.equal(previousPlaylistItem(), null, 'nothing before the first');
    assert.equal(nextPlaylistItem(), null, 'nothing after the single item');
  });

  test('queue operations never touch the playback state', () => {
    setPlaylistCurrent(2);
    const before = getState().playback;
    nextPlaylistItem();
    previousPlaylistItem();
    removeFromPlaylist(0);
    clearPlaylist();
    assert.equal(getState().playback, before);
  });
});

describe('Playlist state — paused loading (no autoplay)', () => {
  beforeEach(() => {
    resetState();
  });

  test('loadMediaPaused reports PAUSED and a paused element state', () => {
    const file = { name: 'a.mp4', type: 'video/mp4' };
    loadMediaPaused(file);
    const state = getState();
    assert.equal(state.playback, PlaybackState.PAUSED);
    assert.equal(state.media.paused, true);
    assert.equal(state.media.src, 'a.mp4');
    assert.match(state.media.blobUrl, /^blob:/);
  });

  test('loadMediaPaused rejects unsupported and malformed files', () => {
    assert.throws(() => loadMediaPaused({ name: 'a.xyz', type: 'application/xyz' }),
      /Unsupported media format/);
    assert.throws(() => loadMediaPaused(null), /Expected File object/);
  });

  test('the shipped state module has no autoplay queue path', () => {
    // Every queue function must appear without any playback-state mutation:
    // none of them may set PLAYING.
    for (const fn of ['addToPlaylist', 'setPlaylistCurrent', 'removeFromPlaylist',
      'clearPlaylist', 'nextPlaylistItem', 'previousPlaylistItem']) {
      const block = balancedBlock(stateSource, `export function ${fn}(`);
      assert.doesNotMatch(block, /PlaybackState\.PLAYING/,
        `${fn} must never start playback`);
    }
    // The shared loader claims PLAYING only for the legacy autoplay flag; the
    // playlist path passes autoplay: false and reports PAUSED.
    const internal = balancedBlock(stateSource, 'function loadMediaInternal(');
    assert.match(internal,
      /autoplay \? PlaybackState\.PLAYING : PlaybackState\.PAUSED/);
    assert.match(internal, /paused: !autoplay/);
    const paused = balancedBlock(stateSource, 'export function loadMediaPaused(');
    assert.match(paused, /autoplay: false/);
  });
});

describe('Playlist DOM contract — index.html', () => {
  test('the visible playlist panel exists with the queue and controls', () => {
    assert.match(htmlSource, /<div class="playlist-panel" role="region" aria-label="Playlist">/);
    assert.match(htmlSource, /<ol id="playlist-items" class="playlist-items" aria-label="Queued media"><\/ol>/);
    assert.match(htmlSource, /<button id="playlist-previous-btn" class="secondary-btn" aria-label="Previous playlist item" disabled>/);
    assert.match(htmlSource, /<button id="playlist-next-btn" class="secondary-btn" aria-label="Next playlist item" disabled>/);
    assert.match(htmlSource, /<button id="playlist-clear-btn" class="secondary-btn" aria-label="Clear playlist" disabled>/);
  });

  test('the panel sits inside the media panel, after the audio controls', () => {
    const mediaAt = htmlSource.indexOf('id="media-panel"');
    const audioAt = htmlSource.indexOf('class="audio-controls"');
    const playlistAt = htmlSource.indexOf('class="playlist-panel"');
    assert.ok(mediaAt !== -1 && audioAt !== -1 && playlistAt !== -1);
    assert.ok(mediaAt < audioAt && audioAt < playlistAt,
      'the playlist panel follows the transport/audio controls in the media panel');
    assert.ok(playlistAt < htmlSource.indexOf('id="caption-options-panel"'),
      'the playlist panel precedes the caption options panel');
  });

  test('the panel documents the no-autoplay legacy contract', () => {
    assert.match(htmlSource, /acceptance_fixes\.py:116-118/);
    assert.match(htmlSource, /NEVER start playback|NEVER started/);
  });
});

describe('Playlist wiring guards — app.js', () => {
  test('Open File APPENDS to the queue (legacy append, not replace)', () => {
    const handler = balancedBlock(app, 'async function handleFileSelect(');
    assert.match(handler, /addToPlaylist\(/,
      'Open File appends to the playlist');
    assert.match(handler, /loadFileIntoPlayerPaused\(/,
      'the opened file loads through the shared PAUSED path');
    assert.doesNotMatch(handler, /loadMedia\(/,
      'the opened file never claims a running playback');
    assert.doesNotMatch(handler, /\.play\(\)/,
      'Open File never calls play()');
    // The shared loader itself: loadMediaPaused, never play().
    const loader = balancedBlock(app, 'async function loadFileIntoPlayerPaused(');
    assert.match(loader, /loadMediaPaused\(/);
    assert.doesNotMatch(loader, /\.play\(\)/);
  });

  test('selection loads paused through the shared paused path', () => {
    const click = balancedBlock(app, 'function handlePlaylistItemClick(');
    assert.match(click, /loadPlaylistEntry\(/);
    const stepNext = balancedBlock(app, 'function stepPlaylistNext(');
    const stepPrev = balancedBlock(app, 'function stepPlaylistPrevious(');
    for (const block of [click, stepNext, stepPrev]) {
      assert.doesNotMatch(block, /\.play\(\)/,
        'queue selection must never call play()');
    }
    const load = balancedBlock(app, 'async function loadPlaylistEntry(');
    assert.match(load, /setPlaylistCurrent\(/);
    assert.match(load, /loadFileIntoPlayerPaused\(/);
    assert.doesNotMatch(load, /\.play\(\)/);
  });

  test('the stale guard prunes a queue row whose File is gone, loading nothing', () => {
    const load = balancedBlock(app, 'async function loadPlaylistEntry(');
    assert.match(load, /removeFromPlaylist\(index\)/,
      'a stale row is pruned');
    assert.match(load, /return;\s*\n\s*\}\s*\n\s*setPlaylistCurrent/,
      'a stale row returns BEFORE any selection or load');
  });

  test('next/previous respect exact bounds in the wiring too', () => {
    for (const anchor of ['function stepPlaylistNext(',
      'function stepPlaylistPrevious(']) {
      const block = balancedBlock(app, anchor);
      assert.match(block, /=== null\)\s*return/,
        `${anchor} does nothing at the bound`);
    }
  });

  test('clear drops the queue without unloading or stopping media', () => {
    const clear = balancedBlock(app, 'function handlePlaylistClear(');
    assert.match(clear, /clearPlaylist\(\)/);
    assert.doesNotMatch(clear, /unloadMedia|stopPlayback|\.pause\(\)/,
      'clearing the queue is not a transport action');
  });

  test('the ONE and ONLY play() call site is the explicit transport toggle', () => {
    const callSites = app.match(/videoPlayer\.play\(\)/g) || [];
    assert.equal(callSites.length, 1,
      'no queue path may add a play() call site');
    const toggle = balancedBlock(app, 'async function togglePlayPause(');
    assert.match(toggle, /videoPlayer\.play\(\)/,
      'the single call site is the user transport toggle');
  });

  test('queue events are bound exactly once each', () => {
    assert.equal((app.match(/elements\.playlistNextBtn\.addEventListener/g) || []).length, 1);
    assert.equal((app.match(/elements\.playlistPreviousBtn\.addEventListener/g) || []).length, 1);
    assert.equal((app.match(/elements\.playlistClearBtn\.addEventListener/g) || []).length, 1);
    assert.equal((app.match(/elements\.playlistItems\.addEventListener/g) || []).length, 1);
  });

  test('the playlist mirrors from the state in render, with exact-bounds buttons', () => {
    const renderFn = balancedBlock(app, 'function render(state) {');
    assert.match(renderFn, /updatePlaylistItems\(state\.playlist\)/);
    const mirror = balancedBlock(app, 'function updatePlaylistItems(playlist) {');
    assert.match(mirror, /current \+ 1 < items\.length/,
      'Next is enabled only while a next item exists');
    assert.match(mirror, /current > 0/,
      'Previous is enabled only while a previous item exists');
    assert.match(mirror, /items\.length === 0/,
      'Clear is enabled only while the queue is non-empty');
  });

  test('media end does not auto-advance the queue (no autoplay ever)', () => {
    // The frozen 'ended' handler stays a bare state call: the queue is never
    // advanced implicitly.
    const ended = app.match(/addEventListener\('ended'[^;]*;/);
    assert.ok(ended);
    assert.doesNotMatch(ended[0], /playlist|nextPlaylistItem|stepPlaylistNext/i,
      'ended must never step the queue');
  });
});

describe('Playlist audit guards — no PLAYING without a real play', () => {
  beforeEach(() => {
    resetState();
  });

  test('the configured-media path loads PAUSED and drops the stale browser queue', () => {
    const configured = balancedBlock(app, 'async function handleConfiguredMediaSelect(');
    assert.match(configured, /setExternalMediaSourcePaused\(/,
      'configured media loads through the PAUSED external loader');
    assert.doesNotMatch(configured, /setExternalMediaSource\(/,
      'the configured path never claims PLAYING before a real play');
    // The configured session is NOT a queue item: the browser playlist and
    // its selection are stale the moment a configured source loads.
    assert.match(configured, /playlistFiles\.clear\(\)/);
    assert.match(configured, /clearPlaylist\(\)/);
  });

  test('a configured (host-served) URL reports PAUSED and a paused element', () => {
    setExternalMediaSourcePaused('http://127.0.0.1:18764/media/opaque-token');
    const state = getState();
    assert.equal(state.playback, PlaybackState.PAUSED);
    assert.equal(state.media.paused, true);
    assert.equal(state.media.currentTime, 0);
  });

  test('every load path resets media.ended (a new load is never still ended)', () => {
    setMediaEnded(true);
    assert.equal(getState().media.ended, true);
    loadMediaPaused({ name: 'a.mp4', type: 'video/mp4' });
    let state = getState();
    assert.equal(state.media.ended, false);
    assert.equal(state.playback, PlaybackState.PAUSED);
    setMediaEnded(true);
    setExternalMediaSourcePaused('http://127.0.0.1:18764/media/opaque-token');
    state = getState();
    assert.equal(state.media.ended, false);
    assert.equal(state.media.paused, true);
  });

  test('Open File appends WITHOUT moving the queue selection', () => {
    const handler = balancedBlock(app, 'async function handleFileSelect(');
    assert.doesNotMatch(handler, /setPlaylistCurrent\(/,
      'opening a file never moves the playlist current selection');
  });

  test('a superseded load abandons at its await boundary (reentrancy/src-token guard)', () => {
    const loader = balancedBlock(app, 'async function loadFileIntoPlayerPaused(');
    assert.match(loader, /const loadToken = \+\+sourceLoadToken;/);
    assert.match(loader, /loadToken !== sourceLoadToken\)\s*return/,
      'a superseded load returns BEFORE touching the element or the state');
    const configured = balancedBlock(app, 'async function handleConfiguredMediaSelect(');
    assert.match(configured, /\+\+sourceLoadToken/);
    assert.match(configured, /loadToken !== sourceLoadToken\)\s*return/);
  });

  test('a load retires a pending user Stop (userStopping reset on load)', () => {
    // onVideoPlay keeps its reset (a real play ends the Stop transaction)...
    assert.match(appSource, /function onVideoPlay\(\) \{\s*\n\s*userStopping = false;/);
    // ...and every load path resets it too: the replaced element's
    // asynchronous 'pause' must not route to STOPPED after a fresh load.
    const loader = balancedBlock(app, 'async function loadFileIntoPlayerPaused(');
    assert.match(loader, /userStopping = false;/);
    const configured = balancedBlock(app, 'async function handleConfiguredMediaSelect(');
    assert.match(configured, /userStopping = false;/);
  });
});
