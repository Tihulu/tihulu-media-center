/**
 * Main Application — TIHULU Portable UI
 * Connects state module to DOM, optional Rust backend via bridge.
 */

import {
  getState,
  subscribe,
  setMode,
  setPlaybackState,
  setAnalysisState,
  loadMedia,
  unloadMedia,
  updateMediaTime,
  setMediaPaused,
  setMediaEnded,
  setMediaError,
  setCaptionEnabled,
  setExternalMediaSource,
  setCaptionTrack,
  setCaptionTracks,
  updatePendingCaptionAppearance,
  applyCaptionAppearance as applyCaptionAppearanceState,
  resetCaptionAppearance,
  toggleCaptionOptions,
  setCaptionOptionsOpen,
  setReducedMotion,
  formatTime,
  getSeekPercentage,
  getTimeFromPercentage,
  PlaybackState,
  AnalysisState,
  MediaMode
} from './state.js';

import { BridgeClient } from './bridge-client.js';

// DOM Elements
const elements = {
  // Navigation
  navBtns: document.querySelectorAll('.nav-btn'),
  mediaPanel: document.getElementById('media-panel'),
  tvPanel: document.getElementById('tv-panel'),
  radioPanel: document.getElementById('radio-panel'),

  // File opening
  openFileBtn: document.getElementById('open-file-btn'),
  fileInput: null,

  // Video
  videoPlayer: document.getElementById('video-player'),
  emptyState: document.getElementById('empty-state'),
  errorState: document.getElementById('error-state'),
  errorMessage: document.querySelector('.error-message'),
  retryBtn: document.getElementById('retry-btn'),

  // Transport
  rewindBtn: document.getElementById('rewind-btn'),
  playPauseBtn: document.getElementById('play-pause-btn'),
  playIcon: document.getElementById('play-icon'),
  pauseIcon: document.getElementById('pause-icon'),
  forwardBtn: document.getElementById('forward-btn'),
  currentTimeEl: document.getElementById('current-time'),
  durationEl: document.getElementById('duration'),
  seekSlider: document.getElementById('seek-slider'),

  // Captions
  captionEnabled: document.getElementById('caption-enabled'),
  captionTrack: document.getElementById('caption-track'),
  captionOptionsBtn: document.getElementById('caption-options-btn'),
  captionOptionsPanel: document.getElementById('caption-options-panel'),

  // Caption Appearance
  captionSize: document.getElementById('caption-size'),
  captionSizeValue: document.getElementById('caption-size-value'),
  captionColor: document.getElementById('caption-color'),
  captionBacking: document.getElementById('caption-backing'),
  captionPosition: document.getElementById('caption-position'),
  previewText: document.querySelector('.preview-text'),

  // Status
  playbackStatus: document.getElementById('playback-status'),
  analysisStatus: document.getElementById('analysis-status'),
  backendStatus: document.getElementById('backend-status'),
  bufferingStatus: document.getElementById('buffering-status'),
  // Configured media
  openConfiguredBtn: document.getElementById('open-configured-btn')
};

// Bridge client (optional)
let bridge = null;
let bridgeConnected = false;
let userPaused = false;
let lastKnownPlaybackState = PlaybackState.EMPTY;

// Internal state
let seekDragging = false;
let lastTrackCount = 0;

function init() {
  createFileInput();
  initBridge();
  bindEvents();
  subscribe(render);
  detectReducedMotion();
  render(getState());
}

function initBridge() {
  try {
    bridge = new BridgeClient();
    bridge.subscribe(onBridgeStatusChange);
    // Attempt initial connection check and discover configured media
    bridge.pollState().catch(() => {});
    bridge.fetchConfiguredMedia().catch(() => {});
  } catch (e) {
    bridge = null;
  }
}

function onBridgeStatusChange(status) {
  bridgeConnected = status.connected;
  render(getState());
}

function createFileInput() {
  const input = document.createElement('input');
  input.type = 'file';
  input.id = 'file-input';
  input.accept = 'video/*,audio/*';
  input.style.display = 'none';
  document.body.appendChild(input);
  elements.fileInput = input;
}

function bindEvents() {
  // Navigation
  elements.navBtns.forEach(btn => {
    btn.addEventListener('click', () => handleModeChange(btn.dataset.mode));
  });

  // File opening
  elements.openFileBtn.addEventListener('click', () => elements.fileInput.click());
  elements.fileInput.addEventListener('change', handleFileSelect);
  elements.retryBtn.addEventListener('click', () => elements.fileInput.click());
  elements.openConfiguredBtn.addEventListener('click', handleConfiguredMediaSelect);

  // Video
  elements.videoPlayer.addEventListener('loadedmetadata', handleLoadedMetadata);
  elements.videoPlayer.addEventListener('timeupdate', handleTimeUpdate);
  elements.videoPlayer.addEventListener('play', onVideoPlay);
  elements.videoPlayer.addEventListener('pause', onVideoPause);
  elements.videoPlayer.addEventListener('ended', () => setMediaEnded(true));
  elements.videoPlayer.addEventListener('error', handleVideoError);
  elements.videoPlayer.addEventListener('waiting', () => setMediaBuffering(true));
  elements.videoPlayer.addEventListener('canplay', () => setMediaBuffering(false));
  elements.videoPlayer.addEventListener('seeking', onVideoSeeking);
  elements.videoPlayer.addEventListener('seeked', onVideoSeeked);

  // Transport
  elements.rewindBtn.addEventListener('click', () => seekRelative(-10));
  elements.playPauseBtn.addEventListener('click', togglePlayPause);
  elements.forwardBtn.addEventListener('click', () => seekRelative(10));

  // Seek slider — pointer events for mouse/touch/pen, keyboard via change
  elements.seekSlider.addEventListener('pointerdown', onSeekPointerDown);
  elements.seekSlider.addEventListener('pointerup', onSeekPointerUp);
  elements.seekSlider.addEventListener('pointercancel', onSeekPointerCancel);
  elements.seekSlider.addEventListener('pointerleave', onSeekPointerCancel);
  elements.seekSlider.addEventListener('input', onSeekInput);
  elements.seekSlider.addEventListener('change', onSeekChange);
  elements.seekSlider.addEventListener('keydown', onSeekKeydown);

  // Captions
  elements.captionEnabled.addEventListener('change', (e) => setCaptionEnabled(e.target.checked));
  elements.captionTrack.addEventListener('change', (e) => setCaptionTrack(e.target.value));
  elements.captionOptionsBtn.addEventListener('click', toggleCaptionOptions);

  // Caption Appearance
  elements.captionSize.addEventListener('input', (e) => {
    const value = parseInt(e.target.value, 10);
    elements.captionSizeValue.textContent = `${value}%`;
    updatePendingCaptionAppearance({ size: value });
    updateCaptionPreview();
  });
  elements.captionColor.addEventListener('input', (e) => {
    updatePendingCaptionAppearance({ color: e.target.value });
    updateCaptionPreview();
  });
  elements.captionBacking.addEventListener('change', (e) => {
    updatePendingCaptionAppearance({ backing: e.target.value });
    updateCaptionPreview();
  });
  elements.captionPosition.addEventListener('change', (e) => {
    updatePendingCaptionAppearance({ position: e.target.value });
    updateCaptionPreview();
  });

  // Keyboard shortcuts
  document.addEventListener('keydown', handleKeydown);

  // Window events
  window.addEventListener('beforeunload', cleanup);
}

function handleModeChange(mode) {
  try {
    setMode(mode);
  } catch (e) {
    alert(e.message);
  }
}

async function handleFileSelect(e) {
  const file = e.target.files[0];
  if (!file) return;

  try {
    loadMedia(file);
    const blobUrl = getState().media.blobUrl;
    elements.videoPlayer.src = blobUrl;
    elements.videoPlayer.load();

    if (bridge) {
      await bridge.open(file, blobUrl);
    }
  } catch (err) {
    setMediaError(err.message);
  }
  e.target.value = '';
}

async function handleConfiguredMediaSelect() {
  if (!bridge) return;
  try {
    // Same opaque id as the native adapter would use; the absolute
    // same-origin URL becomes the video source and the session token.
    await bridge.openConfiguredMedia();
    const configured = bridge.getConfiguredMedia();
    setExternalMediaSource(configured.mediaUrl);
    elements.videoPlayer.src = configured.mediaUrl;
    elements.videoPlayer.load();
  } catch (err) {
    setMediaError(err.message);
  }
}

function handleLoadedMetadata() {
  const duration = elements.videoPlayer.duration;
  updateMediaTime(0, duration);
  elements.durationEl.textContent = formatTime(duration);
  elements.seekSlider.max = 100;
  elements.seekSlider.step = 0.1;
  enableTransportControls(true);
  setCaptionTracks([]);
}

function handleTimeUpdate() {
  if (seekDragging) return;
  const currentTime = elements.videoPlayer.currentTime;
  const duration = elements.videoPlayer.duration;
  updateMediaTime(currentTime, duration);
  elements.currentTimeEl.textContent = formatTime(currentTime);
  elements.seekSlider.value = getSeekPercentage(currentTime, duration);

  // Notify bridge of position (coalesced); normal progress never seeks.
  if (bridge) {
    bridge.handleVideoTimeUpdate(Math.floor(currentTime * 1000), videoSource());
  }
}

function handleVideoError() {
  const error = elements.videoPlayer.error;
  let message = 'Playback error';
  if (error) {
    switch (error.code) {
      case MediaError.MEDIA_ERR_ABORTED:
        message = 'Playback aborted';
        break;
      case MediaError.MEDIA_ERR_NETWORK:
        message = 'Network error';
        break;
      case MediaError.MEDIA_ERR_DECODE:
        message = 'Decoding error — format may not be supported';
        break;
      case MediaError.MEDIA_ERR_SRC_NOT_SUPPORTED:
        message = 'Format not supported by browser';
        break;
    }
  }
  setMediaError(message);
  setMediaBuffering(false);
  userPaused = false;
}

/**
 * Session token straight from the media element's current source, so late
 * events from a replaced element cannot carry the new session's blob URL.
 */
function videoSource() {
  const player = elements.videoPlayer;
  return (player && (player.currentSrc || player.src)) || null;
}

function onVideoPlay() {
  userPaused = false;
  setMediaPaused(false);
  // The play event is the sole authority: the bridge maps it to an initial
  // play or a resume from the backend state, so togglePlayPause does not
  // send a duplicate command.
  if (bridge) {
    bridge.handleVideoPlay(videoSource());
  }
}

function onVideoPause() {
  // Only mark as user pause if not caused by bridge command
  if (!userPaused) {
    userPaused = true;
  }
  setMediaPaused(true);
  if (bridge) {
    bridge.handleVideoPause(videoSource());
  }
}

function onVideoSeeking() {
  // A discontinuity is starting (scrub, keyboard or native control): the
  // bridge pauses position flushing so stale samples cannot be sent.
  if (bridge) {
    bridge.handleVideoSeeking(videoSource());
  }
}

function onVideoSeeked() {
  // Committed discontinuity: one seek per event with the element's real
  // target, from keyboard and slider alike (both only set currentTime).
  if (bridge) {
    bridge.handleVideoSeeked(videoSource(), Math.floor(elements.videoPlayer.currentTime * 1000));
  }
}

async function togglePlayPause() {
  if (elements.videoPlayer.paused) {
    try {
      // The resulting 'play' event syncs the bridge (initial play vs
      // resume); no command is sent from here to avoid duplicates.
      await elements.videoPlayer.play();
    } catch (err) {
      const msg = err.name === 'NotAllowedError'
        ? 'Playback blocked by browser (user gesture required)'
        : err.name === 'AbortError'
        ? 'Playback aborted'
        : `Playback failed: ${err.message}`;
      setMediaError(msg);
    }
  } else {
    userPaused = true;
    elements.videoPlayer.pause();
    // The resulting 'pause' event syncs the bridge.
  }
}

function seekRelative(seconds) {
  const newTime = elements.videoPlayer.currentTime + seconds;
  elements.videoPlayer.currentTime = Math.max(0, Math.min(newTime, elements.videoPlayer.duration || 0));
}

// Seek slider handlers
function onSeekPointerDown() {
  seekDragging = true;
}

function onSeekPointerUp() {
  if (!seekDragging) return;
  seekDragging = false;
  commitSeek();
}

function onSeekPointerCancel() {
  if (!seekDragging) return;
  seekDragging = false;
  const state = getState();
  elements.seekSlider.value = getSeekPercentage(state.media.currentTime, state.media.duration);
  elements.currentTimeEl.textContent = formatTime(state.media.currentTime);
}

function onSeekInput(e) {
  if (!seekDragging) return;
  const percentage = parseFloat(e.target.value);
  const duration = elements.videoPlayer.duration;
  const time = getTimeFromPercentage(percentage, duration);
  elements.currentTimeEl.textContent = formatTime(time);
}

function onSeekChange(e) {
  if (seekDragging) return;
  commitSeek();
}

function onSeekKeydown(e) {
  if (e.key === 'Enter') {
    e.preventDefault();
    commitSeek();
  }
}

function commitSeek() {
  const percentage = parseFloat(elements.seekSlider.value);
  const duration = elements.videoPlayer.duration;
  const time = getTimeFromPercentage(percentage, duration);
  elements.videoPlayer.currentTime = time;
  seekDragging = false;
  // The element's seeked event carries the discontinuity to the bridge, so
  // keyboard-relative and slider seeks share exactly one code path.
}

function enableTransportControls(enabled) {
  elements.rewindBtn.disabled = !enabled;
  elements.playPauseBtn.disabled = !enabled;
  elements.forwardBtn.disabled = !enabled;
  elements.seekSlider.disabled = !enabled;
  elements.captionEnabled.disabled = !enabled;
  elements.captionTrack.disabled = true;
  elements.captionOptionsBtn.disabled = true;
}

function setMediaBuffering(buffering) {
  const statusEl = elements.bufferingStatus;
  if (!statusEl) return;
  if (buffering) {
    statusEl.textContent = 'Buffering…';
    statusEl.hidden = false;
  } else {
    statusEl.hidden = true;
  }
}

function updateCaptionPreview() {
  const appearance = getState().pendingCaptionAppearance;
  const preview = elements.previewText;
  if (!preview) return;

  preview.style.fontSize = `${appearance.size}%`;
  preview.style.color = appearance.color;

  switch (appearance.backing) {
    case 'shadow':
      preview.style.textShadow = '0 0 4px #000, 0 0 8px #000';
      preview.style.background = 'transparent';
      break;
    case 'box':
      preview.style.textShadow = 'none';
      preview.style.background = 'rgba(0, 0, 0, 0.7)';
      preview.style.padding = '0.25em 0.5em';
      preview.style.borderRadius = '4px';
      preview.style.display = 'inline-block';
      break;
    default:
      preview.style.textShadow = 'none';
      preview.style.background = 'transparent';
      preview.style.padding = '0';
  }

  const container = document.querySelector('.demo-caption-preview');
  if (container) {
    switch (appearance.position) {
      case 'top':
        container.style.alignItems = 'flex-start';
        break;
      case 'center':
        container.style.alignItems = 'center';
        break;
      default:
        container.style.alignItems = 'flex-end';
    }
  }
}

async function applyCaptionAppearanceAndSync() {
  applyCaptionAppearanceState();
  if (bridge && bridgeConnected) {
    const appearance = getState().pendingCaptionAppearance;
    try {
      await bridge.appearance({
        size: appearance.size,
        color: appearance.color,
        backing: appearance.backing,
        position: appearance.position
      });
    } catch (e) {
    }
  }
}

function isInteractiveTarget(target) {
  if (!target) return false;
  const tag = target.tagName;
  if (['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON', 'A'].includes(tag)) return true;
  if (target.isContentEditable) return true;
  if (target.closest('[role="button"], [role="slider"], [role="menuitem"], [role="tab"]')) return true;
  return false;
}

function handleKeydown(e) {
  if (isInteractiveTarget(e.target)) return;

  const state = getState();
  const hasMedia = state.media.blobUrl !== null;
  const hasError = state.playback === PlaybackState.ERROR;
  if (!hasMedia || hasError) return;

  switch (e.code) {
    case 'Space':
      e.preventDefault();
      togglePlayPause();
      break;
    case 'ArrowLeft':
      e.preventDefault();
      seekRelative(-10);
      break;
    case 'ArrowRight':
      e.preventDefault();
      seekRelative(10);
      break;
    case 'KeyM':
      e.preventDefault();
      toggleCaptionOptions();
      break;
    case 'KeyC':
      e.preventDefault();
      elements.captionEnabled.focus();
      elements.captionEnabled.checked = !elements.captionEnabled.checked;
      setCaptionEnabled(elements.captionEnabled.checked);
      break;
  }
}

function detectReducedMotion() {
  const mediaQuery = window.matchMedia('(prefers-reduced-motion: reduce)');
  setReducedMotion(mediaQuery.matches);
  mediaQuery.addEventListener('change', (e) => setReducedMotion(e.matches));
}

function cleanup() {
  const state = getState();
  if (state.media.blobUrl) {
    URL.revokeObjectURL(state.media.blobUrl);
  }
  if (bridge) {
    bridge.stop();
  }
}

function updateCaptionTrackOptions(tracks) {
  const select = elements.captionTrack;
  const currentValue = select.value;

  if (tracks.length === lastTrackCount) return;
  lastTrackCount = tracks.length;

  select.innerHTML = '';

  if (tracks.length > 0) {
    tracks.forEach(t => {
      const option = document.createElement('option');
      option.value = t.id;
      option.textContent = t.label || t.id;
      select.appendChild(option);
    });
    if (currentValue && tracks.some(t => t.id === currentValue)) {
      select.value = currentValue;
    }
  } else {
    const option = document.createElement('option');
    option.value = '';
    option.textContent = 'No captions available';
    select.appendChild(option);
  }
}

function render(state) {
  // Navigation
  elements.navBtns.forEach(btn => {
    const isActive = btn.dataset.mode === state.mode;
    btn.setAttribute('aria-pressed', isActive);
    const panelId = btn.getAttribute('aria-controls');
    const panel = document.getElementById(panelId);
    if (panel) {
      panel.hidden = !isActive;
    }
  });

  // Video / Empty / Error states
  const hasMedia = state.media.blobUrl !== null;
  const hasError = state.playback === PlaybackState.ERROR;

  elements.emptyState.hidden = hasMedia || hasError;
  elements.errorState.hidden = !hasError;
  elements.videoPlayer.hidden = !hasMedia || hasError;

  if (hasError) {
    elements.errorMessage.textContent = state.media.error || 'Unknown error';
  }

  // Configured media button visibility
  const hasConfiguredMedia = bridge && bridge.getStatus().configuredAvailable;
  elements.openConfiguredBtn.hidden = !hasConfiguredMedia;

  // Transport buttons
  const isPlaying = state.playback === PlaybackState.PLAYING;
  elements.playIcon.hidden = isPlaying;
  elements.pauseIcon.hidden = !isPlaying;
  elements.playPauseBtn.setAttribute('aria-label', isPlaying ? 'Pause' : 'Play');

  // Time display
  elements.currentTimeEl.textContent = formatTime(state.media.currentTime);
  elements.durationEl.textContent = formatTime(state.media.duration);
  if (!seekDragging) {
    elements.seekSlider.value = getSeekPercentage(state.media.currentTime, state.media.duration);
    elements.seekSlider.max = 100;
  }

  // Caption controls
  elements.captionEnabled.checked = state.captions.enabled;
  elements.captionTrack.value = state.captions.activeTrack?.id || '';

  updateCaptionTrackOptions(state.captions.tracks);

  // Caption options panel
  elements.captionOptionsPanel.hidden = !state.ui.captionOptionsOpen;
  elements.captionOptionsBtn.setAttribute('aria-expanded', state.ui.captionOptionsOpen);

  // Caption appearance preview
  elements.captionSize.value = state.pendingCaptionAppearance.size;
  elements.captionSizeValue.textContent = `${state.pendingCaptionAppearance.size}%`;
  elements.captionColor.value = state.pendingCaptionAppearance.color;
  elements.captionBacking.value = state.pendingCaptionAppearance.backing;
  elements.captionPosition.value = state.pendingCaptionAppearance.position;
  updateCaptionPreview();

  // Status bar
  elements.playbackStatus.textContent = state.playback.charAt(0).toUpperCase() + state.playback.slice(1);
  elements.playbackStatus.className = 'status-item ' + state.playback;

  elements.analysisStatus.hidden = state.analysis === AnalysisState.IDLE;
  if (state.analysis !== AnalysisState.IDLE) {
    elements.analysisStatus.textContent = `Analysis: ${state.analysis}`;
    elements.analysisStatus.className = 'status-item analysis-status ' +
      (state.analysis === AnalysisState.ANALYZING ? 'active' : '');
  }

  // Backend status with bridge connection. Availability of configured media
  // is honest: it never claims recognition is running.
  if (bridge) {
    if (bridgeConnected) {
      if (bridge.getStatus().mediaMode === 'configured') {
        elements.backendStatus.textContent = 'Rust core connected; media:configured; ASR:not implemented';
      } else if (bridge.getStatus().configuredAvailable) {
        elements.backendStatus.textContent = 'Rust core connected; media:browser; ASR:not implemented';
      } else {
        elements.backendStatus.textContent = 'Rust core connected; media:browser; ASR:not implemented';
      }
    } else {
      elements.backendStatus.textContent = 'Backend: browser (native formats only) — Rust core not connected';
    }
  } else {
    elements.backendStatus.textContent = 'Backend: browser (native formats only)';
  }

  lastKnownPlaybackState = state.playback;
}

// Initialize
init();