/**
 * Surface Mode Tests — TIHULU Portable UI (playback.surface, CP84)
 *
 * The legacy row (VLC surface embedded / separate window, optional mpv) is
 * UNRESOLVED in the frozen registry: a doc-only claim without a resolved
 * source anchor. This candidate therefore ships ONLY what it can prove — a
 * SESSION-ONLY layout choice over the EXISTING panels in ONE window:
 *
 *   1. three bounded modes (normal / theater / split), each ONE CSS layout
 *      class on the shipped media panel — the same <video> element, the same
 *      caption overlays, the same controls;
 *   2. the selection persists for the session only (in-memory state; no file,
 *      no storage API, no HOME path) and survives any media operation;
 *   3. the controls are real, never-disabled buttons with stated aria-labels
 *      (mouse/pointer or Tab + Enter); NO keyboard shortcut is claimed;
 *   4. NO new window, popup, iframe or browser fullscreen request exists —
 *      the owner never consented to a fullscreen request;
 *   5. switching a mode NEVER disturbs playback: the pure state setter
 *      writes the ui key alone, and the DOM path touches one class list and
 *      three aria-pressed attributes — the media element is unreferenced.
 *
 * Pure state contracts run against the SHIPPED state.js module; the wiring is
 * asserted against the shipped app.js / index.html / styles.css sources
 * (comments stripped), exactly like the sibling modules. No behavior is
 * duplicated or monkey-patched here. No browser is driven and no network is
 * opened.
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
  loadMedia,
  setMediaPaused,
  setMediaStopped,
  setExternalMediaSourcePaused,
  unloadMedia,
  setUiLanguage,
  setSurfaceMode,
  surfaceModeClass,
  SurfaceMode,
  SURFACE_MODES,
  PlaybackState,
  UI_LANGUAGE_CODES,
  translate
} from './state.js';

const HERE = dirname(fileURLToPath(import.meta.url));
const appSource = readFileSync(join(HERE, 'app.js'), 'utf8');
const htmlSource = readFileSync(join(HERE, 'index.html'), 'utf8');
const cssSource = readFileSync(join(HERE, 'styles.css'), 'utf8');
const stateSource = readFileSync(join(HERE, 'state.js'), 'utf8');

/** Remove comments so wiring assertions never match prose. */
function stripComments(source) {
  return source.replace(/\/\*[\s\S]*?\*\//g, ' ').replace(/(^|\s)\/\/[^\n]*/g, '$1');
}

const appStripped = stripComments(appSource);
const stateStripped = stripComments(stateSource);

/** The body of a shipped function, comments stripped, up to the next
 *  top-level declaration. Wiring guards read the REAL handler. */
function functionBody(source, name) {
  const start = source.indexOf(`function ${name}(`);
  assert.ok(start >= 0, `${name} must exist in the shipped source`);
  const next = source.indexOf('\nfunction ', start + 1);
  return source.slice(start, next === -1 ? undefined : next);
}

// A real File for the shipped loaders (node builds the blob URL from it).
function fakeFile(name = 'sample.mp4', type = 'video/mp4') {
  return new File(['fixture-bits'], name, { type });
}

beforeEach(() => {
  resetState();
});

describe('bounded mode set (state contract)', () => {
  test('the shipped default layout is NORMAL, byte-identical to the first session', () => {
    assert.equal(getState().ui.surfaceMode, SurfaceMode.NORMAL);
  });

  test('the mode list is frozen to exactly the three shipped modes', () => {
    assert.deepEqual([...SURFACE_MODES], ['normal', 'theater', 'split']);
    assert.ok(Object.isFrozen(SURFACE_MODES));
  });

  test('accepts exactly the three shipped modes', () => {
    for (const mode of SURFACE_MODES) {
      assert.equal(setSurfaceMode(mode), true, `${mode} must be accepted`);
      assert.equal(getState().ui.surfaceMode, mode);
    }
  });

  test('refuses anything else and keeps the current mode', () => {
    setSurfaceMode(SurfaceMode.THEATER);
    for (const bad of ['THEATER', 'fullscreen', 'window', '', null, undefined, 7, {}, []]) {
      assert.equal(setSurfaceMode(bad), false, `must refuse ${JSON.stringify(bad)}`);
      assert.equal(getState().ui.surfaceMode, SurfaceMode.THEATER, 'a refusal changes nothing');
    }
  });

  test('the layout class maps each mode and falls back to the shipped default', () => {
    assert.equal(surfaceModeClass(SurfaceMode.NORMAL), 'surface-mode-normal');
    assert.equal(surfaceModeClass(SurfaceMode.THEATER), 'surface-mode-theater');
    assert.equal(surfaceModeClass(SurfaceMode.SPLIT), 'surface-mode-split');
    for (const bad of ['nope', '', null, undefined, 7]) {
      assert.equal(surfaceModeClass(bad), 'surface-mode-normal', 'an unknown mode never leaves the panel classless');
    }
  });

  test('the selection is SESSION-ONLY: resetState returns to NORMAL', () => {
    setSurfaceMode(SurfaceMode.SPLIT);
    resetState();
    assert.equal(getState().ui.surfaceMode, SurfaceMode.NORMAL);
  });

  test('no storage surface exists for the selection (session memory only)', () => {
    for (const [name, source] of [['state.js', stateSource], ['app.js', appSource]]) {
      assert.doesNotMatch(source, /localStorage/, `${name} must not use localStorage`);
      assert.doesNotMatch(source, /sessionStorage/, `${name} must not use sessionStorage`);
      assert.doesNotMatch(source, /indexedDB/, `${name} must not use indexedDB`);
      assert.doesNotMatch(source, /document\.cookie/, `${name} must not write cookies`);
    }
  });
});

describe('a mode switch never disrupts playback (state contract)', () => {
  test('the pure setter writes the ui key alone: media/playback/captions/queues untouched', () => {
    setExternalMediaSourcePaused('https://example.com/live.mpd');
    loadMediaPaused(fakeFile());
    setMediaPaused(false);                       // PLAYING
    const before = getState();
    assert.equal(before.playback, PlaybackState.PLAYING);
    assert.equal(before.media.paused, false);

    assert.equal(setSurfaceMode(SurfaceMode.THEATER), true);
    const after = getState();

    // The media element's OWN state surface: byte-identical.
    assert.deepEqual(after.media, before.media);
    assert.equal(after.playback, before.playback);
    assert.equal(after.media.paused, false, 'the paused state is preserved, never re-evaluated');
    assert.equal(after.media.blobUrl, before.media.blobUrl, 'the loaded source is never reloaded');
    assert.equal(after.media.currentTime, before.media.currentTime);
    assert.equal(after.media.duration, before.media.duration);
    assert.equal(after.media.ended, false);
    // Everything else the surface does not own stays exactly as it was.
    assert.deepEqual(after.captions, before.captions);
    assert.deepEqual(after.playlist, before.playlist);
    assert.deepEqual(after.internet, before.internet);
    assert.deepEqual(after.audio, before.audio);
    assert.equal(after.ui.language, before.ui.language);
    assert.equal(after.mode, before.mode);
    assert.equal(after.ui.surfaceMode, SurfaceMode.THEATER, 'the ONLY change is the layout key');
  });

  test('switching during a STOPPED or ERROR state changes no playback state either', () => {
    loadMediaPaused(fakeFile());
    setMediaStopped();
    const stopped = getState();
    setSurfaceMode(SurfaceMode.SPLIT);
    assert.equal(getState().playback, PlaybackState.STOPPED);
    assert.deepEqual(getState().media, stopped.media);

    loadMedia(fakeFile());
    const playing = getState();
    assert.equal(playing.playback, PlaybackState.PLAYING);
    setSurfaceMode(SurfaceMode.NORMAL);
    assert.equal(getState().playback, PlaybackState.PLAYING);
    assert.deepEqual(getState().media, playing.media);
  });

  test('the layout selection survives a media source load and an unload (it is UI state, not source state)', () => {
    setSurfaceMode(SurfaceMode.THEATER);
    loadMediaPaused(fakeFile());
    assert.equal(getState().ui.surfaceMode, SurfaceMode.THEATER);
    setExternalMediaSourcePaused('https://example.com/other.mpd');
    assert.equal(getState().ui.surfaceMode, SurfaceMode.THEATER);
    unloadMedia();
    assert.equal(getState().ui.surfaceMode, SurfaceMode.THEATER);
    assert.equal(getState().playback, PlaybackState.EMPTY, 'unload still owns the playback state, not the mode');
  });

  test('the live element state (paused flag) is never rewritten by a mode switch', () => {
    // The shipped setter writes the ui key alone: no media, playback,
    // caption, ASR or translation function is reachable from it.
    const setter = functionBody(stateStripped, 'setSurfaceMode');
    assert.match(setter, /ui: \{[\s\S]*?surfaceMode/);
    for (const forbidden of ['setMediaPaused', 'setMediaStopped', 'setMediaEnded', 'setMediaError',
      'loadMedia', 'setExternalMediaSource', 'unloadMedia', 'setPlaybackState', 'setCaption']) {
      assert.doesNotMatch(setter, new RegExp(forbidden),
        `the setter must not reach ${forbidden}`);
    }
  });
});

describe('index.html — one window, three real buttons, stated labels', () => {
  const strippedHtml = htmlSource.replace(/<!--[\s\S]*?-->/g, '');

  test('the surface group ships exactly once with exactly the three bounded buttons', () => {
    const groups = strippedHtml.match(/class="surface-controls"/g) || [];
    assert.equal(groups.length, 1, 'exactly one surface-controls group');
    const block = /<div class="surface-controls"[\s\S]*?<\/div>/.exec(strippedHtml);
    assert.ok(block, 'the surface group must exist');
    const buttons = [...block[0].matchAll(/<button[^>]*>/g)].map((m) => m[0]);
    assert.equal(buttons.length, 3, 'exactly the three shipped modes are offered');
    assert.deepEqual([...block[0].matchAll(/data-surface-mode="([^"]+)"/g)].map((m) => m[1]),
      ['normal', 'theater', 'split']);
    for (const button of buttons) {
      assert.match(button, /type="button"/, 'every control is a real button');
      assert.match(button, /aria-pressed="(true|false)"/, 'every control states its pressed state');
      assert.doesNotMatch(button, /disabled/, 'a mode switch must stay reachable, also during playback');
      assert.match(button, /aria-label="[^"]+"/, 'every control carries a stated aria-label');
    }
  });

  test('the group and the notice ship honest, translated labels in ALL THREE languages', () => {
    for (const code of UI_LANGUAGE_CODES) {
      assert.ok(translate('surface.panel.aria', code).trim().length > 0);
      for (const mode of SURFACE_MODES) {
        assert.ok(translate(`surface.mode.${mode}`, code).trim().length > 0, `${code}:${mode}`);
        assert.ok(translate(`surface.mode.${mode}.aria`, code).trim().length > 0, `${code}:${mode}.aria`);
      }
      assert.ok(translate('surface.notice', code).trim().length > 0, 'the honest notice is translated too');
    }
    // The shipped HTML text is the ENGLISH catalog value (the same contract
    // every other panel follows), so the labels are not hard-coded prose.
    for (const mode of SURFACE_MODES) {
      assert.ok(strippedHtml.includes(`>${translate(`surface.mode.${mode}`, 'en')}<`),
        `the ${mode} button ships the English catalog label`);
    }
  });

  test('no new surface is created: exactly ONE video element, no iframe, no second player', () => {
    assert.equal((strippedHtml.match(/<video\b/g) || []).length, 1, 'one media element only');
    assert.doesNotMatch(strippedHtml, /<iframe\b/, 'no iframe is shipped');
    assert.equal((strippedHtml.match(/id="video-player"/g) || []).length, 1);
    assert.equal((appStripped.match(/getElementById\('video-player'\)/g) || []).length, 1);
  });

  test('the three caption overlays stay the shipped elements (captions ride the SAME video surface)', () => {
    for (const id of ['caption-overlay', 'translated-overlay', 'external-subtitle-overlay']) {
      assert.equal((strippedHtml.match(new RegExp(`id="${id}"`, 'g')) || []).length, 1, `${id} stays unique`);
    }
  });

  test('no browser fullscreen request or popup API is shipped anywhere', () => {
    // Comments are prose, never code: the negative check reads the
    // comment-stripped sources, exactly like the wiring guards.
    const stripped = {
      'app.js': appStripped,
      'state.js': stateStripped,
      'index.html': htmlSource.replace(/<!--[\s\S]*?-->/g, ''),
      'styles.css': cssSource.replace(/\/\*[\s\S]*?\*\//g, '')
    };
    for (const [name, source] of Object.entries(stripped)) {
      assert.doesNotMatch(source, /requestFullscreen|fullscreenEnabled|exitFullscreen|:fullscreen/,
        `${name} must not request fullscreen (no owner consent)`);
      assert.doesNotMatch(source, /window\.open\s*\(|showModalDialog|createPopup\s*\(|openPopup|\.popup\b/i,
        `${name} must not open a window or a popup`);
      assert.doesNotMatch(source, /document\.write|createElement\('iframe'\)/,
        `${name} must not create a second surface`);
    }
  });
});

describe('app.js wiring — layout class only, never the media element', () => {
  test('the group is bound once and the click is delegated to the bounded button value', () => {
    assert.match(appStripped,
      /elements\.surfaceControls\.addEventListener\('click', handleSurfaceModeClick\)/);
    const handler = functionBody(appStripped, 'handleSurfaceModeClick');
    assert.match(handler, /e\.target\.closest\('button\[data-surface-mode\]'\)/);
    assert.match(handler, /handleSurfaceModeChange\(button\.dataset\.surfaceMode\)/);
    assert.doesNotMatch(handler, /videoPlayer/, 'the click path never references the media element');
  });

  test('the change handler calls the pure state setter and nothing else', () => {
    const handler = functionBody(appStripped, 'handleSurfaceModeChange');
    assert.match(handler, /setSurfaceMode\(mode\);/);
    for (const forbidden of ['videoPlayer', 'play(', 'pause(', '.load(', '.src', 'fullscreen',
      'window.open', 'enableTransportControls', 'stopAnalysisFor']) {
      assert.doesNotMatch(handler, new RegExp(forbidden.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')),
        `the mode path must not touch ${forbidden}`);
    }
  });

  test('exactly one surface-mode class is applied to the EXISTING media panel', () => {
    const apply = functionBody(appStripped, 'applySurfaceMode');
    assert.match(apply, /elements\.mediaPanel/, 'the class lands on the shipped panel, never a new node');
    assert.match(apply, /panel\.classList\.toggle\(surfaceModeClass\(value\), value === effective\)/);
    assert.match(apply, /panel\.classList\.toggle/);
    assert.doesNotMatch(apply, /videoPlayer|createElement|appendChild|innerHTML/,
      'the DOM path creates nothing and moves nothing');
    // The pressed state is stated on every real button, never a stale value.
    assert.match(apply, /button\.setAttribute\('aria-pressed', String\(value === effective\)\)/);
  });

  test('render() applies the state-owned mode (the DOM mirrors, it never decides)', () => {
    assert.match(appStripped, /applySurfaceMode\(state\.ui\.surfaceMode\);/);
  });

  test('NO keyboard shortcut is claimed for the surface (the shipped keydown handler is unchanged)', () => {
    const keydown = functionBody(appStripped, 'handleKeydown');
    assert.doesNotMatch(keydown, /surface/i, 'no surface key binding exists');
    for (const code of ['Space', 'ArrowLeft', 'ArrowRight', 'KeyM', 'KeyC']) {
      assert.ok(keydown.includes(`case '${code}'`), `the shipped ${code} shortcut stays`);
    }
  });

  test('every shipped label is read from the catalog and re-applied on a language change', () => {
    for (const key of ['surface.panel.aria', 'surface.mode.normal', 'surface.mode.normal.aria',
      'surface.mode.theater', 'surface.mode.theater.aria', 'surface.mode.split',
      'surface.mode.split.aria', 'surface.notice']) {
      assert.match(appSource, new RegExp(`'${key.replace(/\./g, '\\.')}'`),
        `${key} must be a catalog read in the shipped app.js`);
    }
    assert.match(appSource, /function applyStaticLabels\(\) \{/);
  });

  test('the shipped imports stay consistent (bounded setter + class map are imported)', () => {
    assert.match(appSource, /\n\s*setSurfaceMode,/);
    assert.match(appSource, /\n\s*SURFACE_MODES,/);
    assert.match(appSource, /\n\s*surfaceModeClass,/);
  });
});

describe('styles.css — three CSS layout classes, no new-window semantics', () => {
  test('the three mode classes are defined on the media panel layout', () => {
    assert.match(cssSource, /\.surface-mode-theater > \.video-container \{/);
    assert.match(cssSource, /\.surface-mode-split \{/);
    assert.match(cssSource, /\.surface-mode-split > \.video-container \{/);
    assert.match(cssSource, /\.surface-mode-split > \.caption-controls \{/);
    // The pressed button states exist so the choice is visible, not implied.
    assert.match(cssSource, /\.surface-btn\[aria-pressed="true"\]/);
  });

  test('no mode creates a new surface: no fixed full-viewport window box, no new stacking context over the app', () => {
    assert.doesNotMatch(cssSource, /position:\s*fixed/, 'a fixed box would mint a second surface');
    assert.doesNotMatch(cssSource, /::backdrop|:fullscreen/, 'no browser fullscreen styling is shipped');
  });

  test('the split layout stays responsive inside the same window', () => {
    assert.match(cssSource, /@media \(max-width: 768px\) \{[\s\S]*?\.surface-mode-split > \.video-container/);
  });
});