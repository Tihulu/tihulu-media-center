/**
 * DOM Contract Tests — TIHULU Portable UI
 * Offline tests verifying HTML structure and state-to-DOM mapping logic.
 * Run with: node --test dom-contract.test.js
 * No browser, no external dependencies.
 */

import { test, describe } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const uiDir = __dirname;
const html = readFileSync(join(uiDir, 'index.html'), 'utf-8');
const css = readFileSync(join(uiDir, 'styles.css'), 'utf-8');
const systemFontCss = readFileSync(join(uiDir, 'system-font.css'), 'utf-8');
const stateJs = readFileSync(join(uiDir, 'state.js'), 'utf-8');
const appJs = readFileSync(join(uiDir, 'app.js'), 'utf-8');

describe('DOM Contract Tests', () => {
  describe('index.html structure', () => {
    test('has required root elements', () => {
      assert.match(html, /<header class="app-header"/);
      assert.match(html, /<main class="app-main"/);
      assert.match(html, /<footer class="app-footer"/);
    });

    test('has Media/TV/Radio navigation buttons with correct ARIA', () => {
      assert.match(html, /<button class="nav-btn" data-mode="media" aria-pressed="true" aria-controls="media-panel">/);
      assert.match(html, /<button class="nav-btn" data-mode="tv" aria-pressed="false" aria-controls="tv-panel" disabled>/);
      assert.match(html, /<button class="nav-btn" data-mode="radio" aria-pressed="false" aria-controls="radio-panel" disabled>/);
    });

    test('has Open File primary action button', () => {
      assert.match(html, /<button id="open-file-btn" class="primary-btn" aria-label="Open media file">/);
    });

    test('has video element with playsinline', () => {
      assert.match(html, /<video id="video-player" class="video-element" playsinline aria-label="Media playback">/);
    });

    test('has empty state with keyboard hint', () => {
      assert.match(html, /<div id="empty-state" class="empty-state" aria-live="polite">/);
      assert.match(html, /<kbd>Open File<\/kbd>/);
    });

    test('has error state with retry button', () => {
      assert.match(html, /<div id="error-state" class="error-state" aria-live="assertive" hidden>/);
      assert.match(html, /<button class="secondary-btn" id="retry-btn">Try Another File<\/button>/);
    });

    test('has transport controls with proper ARIA', () => {
      assert.match(html, /<div class="transport-controls" role="group" aria-label="Playback controls">/);
      assert.match(html, /<button id="rewind-btn" class="transport-btn" aria-label="Rewind 10 seconds" disabled>/);
      assert.match(html, /<button id="play-pause-btn" class="transport-btn primary-transport" aria-label="Play" disabled>/);
      assert.match(html, /<button id="forward-btn" class="transport-btn" aria-label="Forward 10 seconds" disabled>/);
      assert.match(html, /<input type="range" id="seek-slider" class="seek-slider" min="0" max="100" value="0" step="0.1" aria-label="Seek position" disabled>/);
    });

    test('has Stop transport button between play-pause and forward', () => {
      // The user-facing Stop control (media TRANSPORT STOP): the exact shipped
      // contract, asserted against the comment-stripped markup so a commented
      // -out button can never satisfy it.
      const stripped = html.replace(/<!--[\s\S]*?-->/g, '');
      assert.match(stripped, /<button id="stop-btn" class="transport-btn" aria-label="Stop" disabled>/);
      // PLACEMENT: after #play-pause-btn, before #forward-btn.
      const at = stripped.indexOf('id="stop-btn"');
      const playAt = stripped.indexOf('id="play-pause-btn"');
      const forwardAt = stripped.indexOf('id="forward-btn"');
      assert.ok(playAt < at, 'Stop must follow Play/Pause');
      assert.ok(at < forwardAt, 'Stop must precede Forward');
    });

    test('has caption controls with toggle and track selector', () => {
      assert.match(html, /<input type="checkbox" id="caption-enabled" disabled>/);
      assert.match(html, /<select id="caption-track" disabled aria-label="Caption track">/);
      assert.match(html, /<option value="">No captions available<\/option>/);
    });

    test('has caption options panel with DEMO/PREVIEW badge', () => {
      assert.match(html, /<span class="demo-badge">DEMO \/ PREVIEW<\/span>/);
      assert.match(html, /Preview only — does not affect processing settings/);
      assert.match(html, /<input type="range" id="caption-size" min="50" max="200" value="100" step="10"/);
      assert.match(html, /<input type="color" id="caption-color" value="#ffffff"/);
      assert.match(html, /<select id="caption-backing"/);
      assert.match(html, /<option value="none">None<\/option>/);
      assert.match(html, /<option value="shadow">Text shadow<\/option>/);
      assert.match(html, /<option value="box">Semi-transparent box<\/option>/);
      assert.match(html, /<select id="caption-position"/);
      assert.match(html, /<option value="bottom">Bottom<\/option>/);
      assert.match(html, /<option value="top">Top<\/option>/);
      assert.match(html, /<option value="center">Center<\/option>/);
      // Reading comfort (CP79): the same panel pattern, inside the same
      // appearance fieldset — the size SCALE extends the shipped size slider.
      assert.match(html, /<select id="caption-size-scale"/);
      assert.match(html, /<option value="50">Small<\/option>/);
      assert.match(html, /<option value="200">Extra large<\/option>/);
      assert.match(html, /<select id="caption-weight"/);
      assert.match(html, /<option value="bold">Bold<\/option>/);
      assert.match(html, /<input type="range" id="caption-max-width" min="40" max="100" value="100" step="5"/);
      assert.match(html, /<output id="caption-max-width-value" for="caption-max-width">100%<\/output>/);
      assert.match(html, /<select id="caption-line-spacing"/);
      assert.match(html, /<option value="relaxed">Relaxed<\/option>/);
      assert.match(html, /<p class="preview-text">Sample caption text<\/p>/);
    });

    test('has status bar with playback, analysis, buffering, backend', () => {
      assert.match(html, /<span id="playback-status" class="status-item">/);
      assert.match(html, /<span id="analysis-status" class="status-item analysis-status">Analysis: unsupported \(backend not connected\)<\/span>/);
      assert.match(html, /<span id="buffering-status" class="status-item buffering-status" hidden>/);
      assert.match(html, /<span id="backend-status" class="status-item backend-status">/);
    });

    test('has TV and Radio panels with honest unavailable notices', () => {
      assert.match(html, /TV backend \(DVB\/SDR\) is not implemented in this prototype/);
      assert.match(html, /Radio backend \(FM\/DAB\+\) is not implemented in this prototype/);
      assert.match(html, /platform-specific hardware integration and is not available in the browser-based UX prototype/);
    });

    test('has disabled accessible element-local audio controls', () => {
      assert.match(html, /id="volume-slider" min="0" max="100" step="1" value="100" aria-label="Volume" disabled/);
      assert.match(html, /id="mute-btn"[^>]*aria-pressed="false" disabled/);
      assert.match(html, /<label for="volume-slider">Volume<\/label>/);
      assert.match(appJs, /audioControls\.setEnabled\(enabled\)/);
    });

    test('has footer with honest status notice', () => {
      // ASR and offline translation are opt-in, not universally available.
      // The unimplemented native/device backends remain explicitly labelled.
      assert.match(html, /Optional configured-media ASR and offline translation require explicitly configured workers/);
      assert.match(html, /TV, Radio and native codecs: not implemented in this prototype/);
      assert.doesNotMatch(html, /translation, TV, Radio and native codecs: not implemented/);
    });

    test('loads ES modules and stylesheets', () => {
      assert.match(html, /<link rel="stylesheet" href="system-font.css">/);
      assert.match(html, /<link rel="stylesheet" href="styles.css">/);
      assert.match(html, /<script type="module" src="app.js"><\/script>/);
    });
  });

  describe('system-font.css', () => {
    test('defines system font stack', () => {
      assert.match(systemFontCss, /--font-system: system-ui/);
      assert.match(systemFontCss, /-apple-system/);
      assert.match(systemFontCss, /BlinkMacSystemFont/);
      assert.match(systemFontCss, /'Segoe UI'/);
    });

    test('defines monospace font stack', () => {
      assert.match(systemFontCss, /--font-mono: ui-monospace/);
      assert.match(systemFontCss, /SFMono-Regular/);
      assert.match(systemFontCss, /'SF Mono'/);
      assert.match(systemFontCss, /Menlo/);
      assert.match(systemFontCss, /Consolas/);
    });

    test('respects prefers-reduced-motion', () => {
      assert.match(systemFontCss, /@media \(prefers-reduced-motion: reduce\)/);
      assert.match(systemFontCss, /animation-duration: 0.01ms !important/);
      assert.match(systemFontCss, /transition-duration: 0.01ms !important/);
    });

    test('styles kbd elements', () => {
      assert.match(systemFontCss, /kbd \{/);
      assert.match(systemFontCss, /background:/);
      assert.match(systemFontCss, /border-radius:/);
      assert.match(systemFontCss, /padding:/);
    });
  });

  describe('styles.css responsive layout', () => {
    test('defines CSS custom properties for theming', () => {
      assert.match(css, /--bg-primary:/);
      assert.match(css, /--accent:/);
      assert.match(css, /--focus-ring:/);
      assert.match(css, /--radius-/);
      assert.match(css, /--space-/);
    });

    test('has dark mode support via prefers-color-scheme', () => {
      assert.match(css, /@media \(prefers-color-scheme: dark\)/);
    });

    test('styles content-panel with :not([hidden])', () => {
      assert.match(css, /\.content-panel:not\(\[hidden\]\) \{/);
      assert.match(css, /display: block;/);
    });

    test('styles video container with aspect-ratio', () => {
      assert.match(css, /\.video-container \{/);
      assert.match(css, /aspect-ratio: 16 \/ 9;/);
    });

    test('styles transport controls with flex layout', () => {
      assert.match(css, /\.transport-controls \{/);
      assert.match(css, /display: flex;/);
      assert.match(css, /gap:/);
    });

    test('styles seek slider with accent-color', () => {
      assert.match(css, /\.seek-slider \{/);
      assert.match(css, /accent-color: var\(--accent\)/);
    });

    test('styles caption toggle with custom checkbox', () => {
      assert.match(css, /\.toggle-label input\[type="checkbox"\] \{/);
      assert.match(css, /appearance: none;/);
      assert.match(css, /::after/);
    });

    test('styles status items with indicator dots', () => {
      assert.match(css, /\.status-item::before \{/);
      assert.match(css, /width: 8px;/);
      assert.match(css, /height: 8px;/);
      assert.match(css, /border-radius: 50%;/);
    });

    test('has buffering status pulse animation', () => {
      assert.match(css, /\.buffering-status::before \{/);
      assert.match(css, /animation: pulse/);
      assert.match(css, /@keyframes pulse/);
    });

    test('responsive breakpoint at 768px', () => {
      assert.match(css, /@media \(max-width: 768px\)/);
    });
  });

  describe('state.js exports', () => {
    test('exports PlaybackState constants', () => {
      assert.match(stateJs, /export const PlaybackState = \{/);
      assert.match(stateJs, /STOPPED: 'stopped'/);
      assert.match(stateJs, /PLAYING: 'playing'/);
      assert.match(stateJs, /PAUSED: 'paused'/);
      assert.match(stateJs, /ERROR: 'error'/);
      assert.match(stateJs, /EMPTY: 'empty'/);
    });

    test('exports AnalysisState constants', () => {
      assert.match(stateJs, /export const AnalysisState = \{/);
      assert.match(stateJs, /IDLE: 'idle'/);
      assert.match(stateJs, /ANALYZING: 'analyzing'/);
      assert.match(stateJs, /HOLD: 'hold'/);
      assert.match(stateJs, /UNSUPPORTED: 'unsupported'/);
    });

    test('exports MediaMode constants', () => {
      assert.match(stateJs, /export const MediaMode = \{/);
      assert.match(stateJs, /MEDIA: 'media'/);
      assert.match(stateJs, /TV: 'tv'/);
      assert.match(stateJs, /RADIO: 'radio'/);
    });

    test('exports CaptionBacking and CaptionPosition', () => {
      assert.match(stateJs, /export const CaptionBacking = \{/);
      assert.match(stateJs, /NONE: 'none'/);
      assert.match(stateJs, /SHADOW: 'shadow'/);
      assert.match(stateJs, /BOX: 'box'/);
      assert.match(stateJs, /export const CaptionPosition = \{/);
      assert.match(stateJs, /BOTTOM: 'bottom'/);
      assert.match(stateJs, /TOP: 'top'/);
      assert.match(stateJs, /CENTER: 'center'/);
    });

    test('exports core state functions', () => {
      const functions = [
        'getState', 'subscribe', 'setMode', 'setPlaybackState', 'setAnalysisState',
        'loadMedia', 'unloadMedia', 'updateMediaTime', 'setMediaPaused',
        'setMediaEnded', 'setMediaError', 'setCaptionEnabled', 'setCaptionTrack',
        'setCaptionTracks', 'updatePendingCaptionAppearance', 'applyCaptionAppearance',
        'resetCaptionAppearance', 'toggleCaptionOptions', 'setCaptionOptionsOpen',
        'setReducedMotion', 'resetState', 'formatTime', 'parseTime', 'clampTime',
        'getSeekPercentage', 'getTimeFromPercentage'
      ];
      for (const fn of functions) {
        assert.match(stateJs, new RegExp(`export function ${fn}`));
      }
    });

    test('loadMedia validates File-like object and revokes old blob URL', () => {
      assert.match(stateJs, /if \(!file \|\| typeof file !== 'object'/);
      assert.match(stateJs, /URL\.revokeObjectURL\(oldBlobUrl\)/);
      assert.match(stateJs, /URL\.createObjectURL\(file\)/);
    });

    test('unloadMedia revokes blob URL', () => {
      assert.match(stateJs, /const oldBlobUrl = state\.media\.blobUrl;/);
      assert.match(stateJs, /URL\.revokeObjectURL\(oldBlobUrl\)/);
    });

    test('formatTime handles edge cases', () => {
      assert.match(stateJs, /if \(!isFinite\(seconds\) \|\| seconds < 0\) \{/);
      assert.match(stateJs, /return '0:00';/);
    });

    test('parseTime validates string input', () => {
      assert.match(stateJs, /if \(typeof timeString !== 'string'\) return 0;/);
    });

    test('getSeekPercentage and getTimeFromPercentage handle zero duration', () => {
      assert.match(stateJs, /if \(!duration \|\| duration <= 0\) return 0;/);
    });

    test('getState returns deep clone', () => {
      assert.match(stateJs, /return JSON\.parse\(JSON\.stringify\(obj\)\)/);
    });

    test('subscribe returns unsubscribe function', () => {
      assert.match(stateJs, /listeners\.add\(listener\)/);
      assert.match(stateJs, /return \(\) => listeners\.delete\(listener\)/);
    });
  });

  describe('app.js DOM binding', () => {
    test('creates hidden file input dynamically', () => {
      assert.match(appJs, /input\.type = 'file';/);
      assert.match(appJs, /input\.accept = 'video\/\*,audio\/\*';/);
      assert.match(appJs, /input\.style\.display = 'none';/);
    });

    test('binds video events without fake ASR analysis', () => {
      assert.match(appJs, /elements\.videoPlayer\.addEventListener\('waiting', \(\) => setMediaBuffering\(true\)\);/);
      assert.match(appJs, /elements\.videoPlayer\.addEventListener\('canplay', \(\) => setMediaBuffering\(false\)\);/);
      // Should NOT have waiting -> ANALYZING or canplay -> IDLE
      assert.doesNotMatch(appJs, /setAnalysisState\(AnalysisState\.ANALYZING\)/);
      assert.doesNotMatch(appJs, /setAnalysisState\(AnalysisState\.IDLE\)/);
    });

    test('seek slider always uses 0-100 percentage', () => {
      assert.match(appJs, /elements\.seekSlider\.max = 100;/);
      assert.match(appJs, /elements\.seekSlider\.step = 0\.1;/);
      assert.match(appJs, /getSeekPercentage\(state\.media\.currentTime, state\.media\.duration\)/);
      assert.doesNotMatch(appJs, /elements\.seekSlider\.max = state\.media\.duration/);
    });

    test('play/pause icon logic correct', () => {
      assert.match(appJs, /elements\.playIcon\.hidden = isPlaying;/);
      assert.match(appJs, /elements\.pauseIcon\.hidden = !isPlaying;/);
    });

    test('caption track options updated safely without innerHTML', () => {
      assert.match(appJs, /function updateCaptionTrackOptions\(tracks\) \{/);
      assert.match(appJs, /select\.innerHTML = '';/);
      assert.match(appJs, /document\.createElement\('option'\)/);
      assert.match(appJs, /option\.textContent =/);
      assert.match(appJs, /select\.appendChild\(option\)/);
      assert.doesNotMatch(appJs, /elements\.captionTrack\.innerHTML =/);
    });

    test('panel hidden attribute uses boolean semantics', () => {
      assert.match(appJs, /panel\.hidden = !isActive;/);
    });

    test('has media buffering status separate from analysis', () => {
      assert.match(appJs, /function setMediaBuffering\(buffering\) \{/);
      // ai.languages: the buffering note is written through the language
      // catalog (the shipped English value of status.buffering is the same
      // "Buffering…" string the HTML shipped).
      assert.match(appJs, /statusEl\.textContent = translate\('status\.buffering', currentLanguage\(\)\);/);
      assert.match(appJs, /statusEl\.hidden = false;/);
      assert.match(appJs, /statusEl\.hidden = true;/);
    });

    test('keyboard shortcuts for Space, arrows, M, C', () => {
      assert.match(appJs, /case 'Space':/);
      assert.match(appJs, /case 'ArrowLeft':/);
      assert.match(appJs, /case 'ArrowRight':/);
      assert.match(appJs, /case 'KeyM':/);
      assert.match(appJs, /case 'KeyC':/);
      assert.match(appJs, /e\.preventDefault\(\);/);
    });

    test('detects reduced motion preference', () => {
      assert.match(appJs, /matchMedia\(['"]\(prefers-reduced-motion: reduce\)['"]\)/);
      assert.match(appJs, /setReducedMotion\(mediaQuery\.matches\)/);
    });

    test('cleanup revokes blob URL on unload', () => {
      assert.match(appJs, /function cleanup\(\) \{/);
      assert.match(appJs, /URL\.revokeObjectURL\(state\.media\.blobUrl\)/);
    });

    test('uses formatTime from state module', () => {
      assert.match(appJs, /elements\.currentTimeEl\.textContent = formatTime\(state\.media\.currentTime\)/);
      assert.match(appJs, /elements\.durationEl\.textContent = formatTime\(state\.media\.duration\)/);
    });

    test('seek slider uses pointer events for drag (mouse/touch/pen)', () => {
      assert.match(appJs, /addEventListener\('pointerdown', onSeekPointerDown\)/);
      assert.match(appJs, /addEventListener\('pointerup', onSeekPointerUp\)/);
      assert.match(appJs, /addEventListener\('pointercancel', onSeekPointerCancel\)/);
      assert.match(appJs, /addEventListener\('pointerleave', onSeekPointerCancel\)/);
    });

    test('seek slider input for live preview, change for commit, keydown for Enter', () => {
      assert.match(appJs, /addEventListener\('input', onSeekInput\)/);
      assert.match(appJs, /addEventListener\('change', onSeekChange\)/);
      assert.match(appJs, /addEventListener\('keydown', onSeekKeydown\)/);
    });

    test('onSeekPointerDown sets seekDragging true', () => {
      assert.match(appJs, /function onSeekPointerDown\(\) \{/);
      assert.match(appJs, /seekDragging = true;/);
    });

    test('onSeekPointerUp commits seek and resets dragging', () => {
      assert.match(appJs, /function onSeekPointerUp\(\) \{/);
      assert.match(appJs, /if \(!seekDragging\) return;/);
      assert.match(appJs, /seekDragging = false;/);
      assert.match(appJs, /commitSeek\(\);/);
    });

    test('onSeekPointerCancel resets dragging and restores slider', () => {
      assert.match(appJs, /function onSeekPointerCancel\(\) \{/);
      assert.match(appJs, /if \(!seekDragging\) return;/);
      assert.match(appJs, /seekDragging = false;/);
      assert.match(appJs, /elements\.seekSlider\.value = getSeekPercentage/);
    });

    test('onSeekInput updates preview only when dragging', () => {
      assert.match(appJs, /function onSeekInput\(e\) \{/);
      assert.match(appJs, /if \(!seekDragging\) return;/);
      assert.match(appJs, /elements\.currentTimeEl\.textContent = formatTime\(time\)/);
    });

    test('onSeekChange commits only when not dragging (keyboard/touch release)', () => {
      assert.match(appJs, /function onSeekChange\(e\) \{/);
      assert.match(appJs, /if \(seekDragging\) return;/);
      assert.match(appJs, /commitSeek\(\);/);
    });

    test('onSeekKeydown commits on Enter', () => {
      assert.match(appJs, /function onSeekKeydown\(e\) \{/);
      assert.match(appJs, /if \(e\.key === 'Enter'\) \{/);
      assert.match(appJs, /e\.preventDefault\(\);/);
      assert.match(appJs, /commitSeek\(\);/);
    });

    test('commitSeek calculates time from percentage and seeks video', () => {
      assert.match(appJs, /function commitSeek\(\) \{/);
      assert.match(appJs, /parseFloat\(elements\.seekSlider\.value\)/);
      assert.match(appJs, /getTimeFromPercentage\(percentage, duration\)/);
      assert.match(appJs, /elements\.videoPlayer\.currentTime = time;/);
      assert.match(appJs, /seekDragging = false;/);
    });

    test('Stop button is bound to a real stopPlayback transaction', () => {
      // The user-facing Stop control (media TRANSPORT STOP). The SHIPPED
      // handler is asserted by contract, never a monkey-patched copy.
      assert.match(appJs, /stopBtn: document\.getElementById\('stop-btn'\)/);
      assert.match(appJs, /elements\.stopBtn\.addEventListener\('click', stopPlayback\)/);
      assert.match(appJs, /async function stopPlayback\(\) \{/);
      // ORDER 1: the explicit user pause intent is captured BEFORE the pause,
      // so a user Stop survives a later analysis release.
      assert.match(appJs,
        /async function stopPlayback\(\) \{[\s\S]*?holdController\.userPauseIntent\(\);[\s\S]*?elements\.videoPlayer\.pause\(\);/);
      // ORDER 2: the rewind to the origin, then the STOPPED state.
      assert.match(appJs,
        /elements\.videoPlayer\.pause\(\);\s*\n\s*elements\.videoPlayer\.currentTime = 0;\s*\n\s*setMediaStopped\(\);/);
      // ORDER 3: the AI caption job is cancelled ONLY when it runs, through the
      // existing analysis stop that clears the cues and reaps the session.
      assert.match(appJs, /if \(analysis && analysis\.getState\(\)\.enabled\) \{/);
      assert.match(appJs, /await analysis\.stop\(\);/);
      // The media stays LOADED: no element teardown and no state unload.
      assert.doesNotMatch(appJs, /async function stopPlayback\(\) \{[\s\S]*?unloadMedia\(\)/);
      assert.doesNotMatch(appJs, /async function stopPlayback\(\) \{[\s\S]*?videoPlayer\.removeAttribute\('src'\)/);
      // The element's ASYNCHRONOUS pause event confirms the Stop: it routes to
      // the STOPPED state, never clobbering it with PAUSED, and the next real
      // play ends the transaction.
      assert.match(appJs, /let userStopping = false;/);
      assert.match(appJs,
        /function onVideoPause\(\) \{[\s\S]*?if \(userStopping\) \{[\s\S]*?setMediaStopped\(\);/);
      assert.match(appJs, /function onVideoPlay\(\) \{\s*\n\s*userStopping = false;/);
      // No new transport, no bridge intent and no server change.
      assert.doesNotMatch(appJs, /postMessage|WebSocket|fetch\(/);
      // The Stop control is enabled by the EXISTING transport gate: only when
      // media is loaded.
      assert.match(appJs, /elements\.stopBtn\.disabled = !enabled;/);
      assert.match(appJs, /import \{\s*[\s\S]*?setMediaStopped/);
    });

    test('togglePlayPause shows accessible error on play failure', () => {
      assert.match(appJs, /async function togglePlayPause\(\) \{/);
      assert.match(appJs, /await elements\.videoPlayer\.play\(\);/);
      assert.match(appJs, /catch \(err\) \{/);
      assert.match(appJs, /err\.name === 'NotAllowedError'/);
      // ai.languages: the two shipped user-facing play errors are read from
      // the language catalog (error.blocked / error.aborted) instead of
      // being inlined here.
      assert.match(appJs, /translate\('error\.blocked', lang\)/);
      assert.match(appJs, /err\.name === 'AbortError'/);
      assert.match(appJs, /translate\('error\.aborted', lang\)/);
      assert.match(appJs, /setMediaError\(msg\)/);
      assert.doesNotMatch(appJs, /\.catch\(\(\) => \{\}\)$/m);
    });

    test('isInteractiveTarget detects interactive elements', () => {
      assert.match(appJs, /function isInteractiveTarget\(target\) \{/);
      assert.match(appJs, /\['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON', 'A'\]\.includes\(tag\)/);
      assert.match(appJs, /target\.isContentEditable/);
      assert.match(appJs, /target\.closest\(['"]\[role="button"\], \[role="slider"\], \[role="menuitem"\], \[role="tab"\]['"]\)/);
    });

    test('handleKeydown skips when focus on interactive target', () => {
      assert.match(appJs, /if \(isInteractiveTarget\(e\.target\)\) return;/);
    });

    test('handleKeydown skips when no media or error state', () => {
      assert.match(appJs, /const state = getState\(\);/);
      assert.match(appJs, /const hasMedia = state\.media\.blobUrl !== null;/);
      assert.match(appJs, /const hasError = state\.playback === PlaybackState\.ERROR;/);
      assert.match(appJs, /if \(!hasMedia \|\| hasError\) return;/);
    });

    test('caption track select is enabled only when real tracks exist', () => {
      // The track selector used to be ALWAYS disabled. It now lists the
      // element's real textTracks and an owner-loaded subtitle file, stays
      // disabled while no media/track exists (empty fallback), and the file
      // picker follows the same loaded-media gate as the transport.
      assert.match(appJs,
        /elements\.captionTrack\.disabled = !hasMedia \|\| hasError \|\| state\.captions\.tracks\.length === 0;/);
      assert.match(appJs, /elements\.captionFileBtn\.disabled = !enabled;/);
      // Generated ASR/translated captions need Appearance without an external
      // subtitle track. The former always-disabled assertion is obsolete.
      assert.match(appJs, /elements\.captionOptionsBtn\.disabled = !enabled;/);
    });

    test('initial analysis status shows unsupported (backend not connected)', () => {
      assert.match(html, /Analysis: unsupported \(backend not connected\)/);
    });
  });

  describe('Cross-file consistency', () => {
    test('HTML and CSS use same class names for panels', () => {
      // content-panel in HTML
      assert.match(html, /class="content-panel"/);
      // content-panel in CSS
      assert.match(css, /\.content-panel \{/);
      // content-panel:not([hidden]) in CSS
      assert.match(css, /\.content-panel:not\(\[hidden\]\) \{/);
    });

    test('HTML and JS use same element IDs', () => {
      const ids = [
        'media-panel', 'tv-panel', 'radio-panel',
        'open-file-btn', 'video-player', 'empty-state', 'error-state', 'retry-btn',
        'rewind-btn', 'play-pause-btn', 'stop-btn', 'forward-btn', 'current-time', 'duration', 'seek-slider',
        'caption-enabled', 'caption-track', 'caption-file-btn', 'caption-file-status',
        'audio-track',
        'caption-options-btn', 'caption-options-panel',
        'external-subtitle-overlay',
        'export-srt-btn', 'export-srt-status',
        'caption-size', 'caption-size-value', 'caption-color', 'caption-backing', 'caption-position',
        'caption-size-scale', 'caption-weight', 'caption-max-width', 'caption-max-width-value', 'caption-line-spacing',
        'playback-status', 'analysis-status', 'buffering-status', 'backend-status'
      ];
      for (const id of ids) {
        assert.match(html, new RegExp(`id="${id}"`));
        assert.match(appJs, new RegExp(`getElementById\\('${id}'\\)`));
      }
    });

    test('state.js and app.js share AnalysisState constants', () => {
      assert.match(stateJs, /export const AnalysisState/);
      assert.match(appJs, /from '\.\/state\.js'/);
      assert.match(appJs, /AnalysisState/);
    });

    test('state.js and app.js share PlaybackState constants', () => {
      assert.match(stateJs, /export const PlaybackState/);
      assert.match(appJs, /from '\.\/state\.js'/);
      assert.match(appJs, /PlaybackState/);
    });
  });
});
