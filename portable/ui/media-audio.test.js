import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createMediaAudioControls } from './media-audio.js';

class Control extends EventTarget {
  constructor() {
    super();
    this.value = '';
    this.disabled = false;
    this.attributes = {};
  }
  setAttribute(key, value) { this.attributes[key] = value; }
}

function fixture(level = 0.6, muted = false) {
  const media = new EventTarget();
  let actualVolume = level;
  let actualMuted = muted;
  let writes = 0;
  Object.defineProperties(media, {
    volume: {
      get: () => actualVolume,
      set(value) {
        writes++;
        actualVolume = value;
        media.dispatchEvent(new Event('volumechange'));
      }
    },
    muted: {
      get: () => actualMuted,
      set(value) {
        writes++;
        actualMuted = value;
        media.dispatchEvent(new Event('volumechange'));
      }
    },
    paused: { value: true },
    currentTime: { value: 24 }
  });
  const slider = new Control();
  const button = new Control();
  const controls = createMediaAudioControls(media, slider, button);
  return {
    media, slider, button, controls, writes: () => writes,
    input(value) {
      slider.value = value;
      slider.dispatchEvent(new Event('input'));
    },
    click() { button.dispatchEvent(new Event('click')); }
  };
}

test('initialization reads audio defaults without changing them', () => {
  const f = fixture(0.6, true);
  assert.equal(f.writes(), 0);
  assert.equal(f.slider.value, '60');
  assert.equal(f.button.attributes['aria-pressed'], 'true');
  assert.equal(f.button.textContent, 'Unmute');
  assert.equal(f.slider.disabled, true);
  f.controls.destroy();
});

test('enabled slider changes only actual media volume', () => {
  const f = fixture();
  f.controls.setEnabled(true);
  f.input('25');
  assert.equal(f.media.volume, 0.25);
  assert.equal(f.media.muted, false);
  assert.equal(f.media.paused, true);
  assert.equal(f.media.currentTime, 24);
  assert.equal(f.slider.attributes['aria-valuetext'], '25%');
  f.controls.destroy();
});

test('finite decimal inputs retain their audio precision', () => {
  const f = fixture();
  f.controls.setEnabled(true);
  f.input('25.5');
  assert.equal(f.media.volume, 0.255);
  f.controls.destroy();
});

test('finite range overflow clamps to valid element volume', () => {
  const f = fixture();
  f.controls.setEnabled(true);
  f.input('-1');
  assert.equal(f.media.volume, 0);
  f.input('101');
  assert.equal(f.media.volume, 1);
  f.controls.destroy();
});

for (const value of ['', ' ', 'NaN', 'Infinity', '-Infinity', '0x10', '1e2', '25px']) {
  test(`invalid audio input ${JSON.stringify(value)} leaves volume unchanged`, () => {
    const f = fixture();
    f.controls.setEnabled(true);
    f.input(value);
    assert.equal(f.writes(), 0);
    assert.equal(f.media.volume, 0.6);
    assert.equal(f.slider.value, '60');
    f.controls.destroy();
  });
}

test('mute and unmute preserve the original level and pause', () => {
  const f = fixture(0.25);
  f.controls.setEnabled(true);
  f.click();
  assert.equal(f.media.muted, true);
  assert.equal(f.button.attributes['aria-pressed'], 'true');
  assert.equal(f.media.volume, 0.25);
  f.click();
  assert.equal(f.media.muted, false);
  assert.equal(f.media.volume, 0.25);
  assert.equal(f.media.paused, true);
  f.controls.destroy();
});

test('zero volume is distinct from explicit mute', () => {
  const f = fixture(0);
  f.controls.setEnabled(true);
  assert.equal(f.button.attributes['aria-pressed'], 'false');
  assert.match(f.button.attributes['aria-label'], /volume is zero/);
  f.click();
  f.click();
  assert.equal(f.media.volume, 0);
  assert.equal(f.media.muted, false);
  f.controls.destroy();
});

test('external volumechange synchronizes controls without rewriting audio', () => {
  const f = fixture();
  f.controls.setEnabled(true);
  f.media.volume = 0.4;
  f.media.muted = true;
  assert.equal(f.writes(), 2);
  assert.equal(f.slider.value, '40');
  assert.equal(f.button.attributes['aria-pressed'], 'true');
  f.controls.destroy();
});

test('disabled controls ignore synthetic commands and retain audio on re-enable', () => {
  const f = fixture();
  f.input('25');
  f.click();
  assert.equal(f.writes(), 0);
  f.controls.setEnabled(true);
  f.controls.setEnabled(false);
  f.controls.setEnabled(true);
  assert.equal(f.writes(), 0);
  assert.equal(f.media.volume, 0.6);
  f.controls.destroy();
});

test('destroy removes handlers and prevents later re-enabling', () => {
  const f = fixture();
  f.controls.setEnabled(true);
  f.controls.destroy();
  f.controls.destroy();
  f.controls.setEnabled(true);
  f.input('25');
  f.click();
  assert.equal(f.writes(), 0);
  f.media.volume = 0.4;
  assert.equal(f.slider.value, '25'); // no remaining sync listener
  assert.equal(f.slider.disabled, true);
});

test('missing controls do not break existing playback initialization', () => {
  const controls = createMediaAudioControls(null, null, null);
  controls.setEnabled(true);
  controls.destroy();
});

test('audio module has no processing, persistence or network dependency', () => {
  const source = readFileSync(new URL('./media-audio.js', import.meta.url), 'utf8');
  assert.doesNotMatch(source, /^\s*import\s/m);
  assert.doesNotMatch(source, /\b(fetch|localStorage|sessionStorage|setTimeout|setInterval)\b/);
  const app = readFileSync(new URL('./app.js', import.meta.url), 'utf8');
  assert.match(app, /case 'KeyM':\s*e\.preventDefault\(\);\s*toggleCaptionOptions\(\);/);
  assert.match(app, /if \(audioControls\) audioControls\.destroy\(\);/);
});

test('unsupported setters leave controls synchronized with the actual element', () => {
  const media = new EventTarget();
  Object.defineProperties(media, {
    volume: { get: () => 0.6, set() { throw new Error('unsupported'); } },
    muted: { get: () => false, set() { throw new Error('unsupported'); } }
  });
  const slider = new Control();
  const button = new Control();
  const controls = createMediaAudioControls(media, slider, button);
  controls.setEnabled(true);
  slider.value = '25';
  assert.doesNotThrow(() => slider.dispatchEvent(new Event('input')));
  assert.equal(slider.value, '60');
  assert.doesNotThrow(() => button.dispatchEvent(new Event('click')));
  assert.equal(button.attributes['aria-pressed'], 'false');
  controls.destroy();
});

test('app wiring disables controls on error/empty and before either source replacement', () => {
  // Source wiring only, not a claim of browser MediaError acceptance.
  const app = readFileSync(new URL('./app.js', import.meta.url), 'utf8');
  assert.match(app, /if \(!hasMedia \|\| hasError\) enableTransportControls\(false\);/);
  const file = app.slice(app.indexOf('async function handleFileSelect('),
    app.indexOf('function invalidatePendingAnalysisResponse('));
  const configured = app.slice(app.indexOf('async function handleConfiguredMediaSelect('),
    app.indexOf('function handleLoadedMetadata('));
  for (const handler of [file, configured]) {
    assert.ok(handler.indexOf('enableTransportControls(false)') <
      handler.indexOf('await stopAnalysisForSourceChange()'));
    assert.ok(handler.includes('enableTransportControls(false)'));
  }
});
