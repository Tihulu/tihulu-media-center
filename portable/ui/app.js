/**
 * Main Application — TIHULU Portable UI
 * Connects state module to DOM.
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
  setCaptionTrack,
  setCaptionTracks,
  updatePendingCaptionAppearance,
  applyCaptionAppearance,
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

// DOM Elements
const elements = {
  // Navigation
  navBtns: document.querySelectorAll('.nav-btn'),
  mediaPanel: document.getElementById('media-panel'),
  tvPanel: document.getElementById('tv-panel'),
  radioPanel: document.getElementById('radio-panel'),

  // File opening
  openFileBtn: document.getElementById('open-file-btn'),
  fileInput: null, // created dynamically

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
  bufferingStatus: document.getElementById('buffering-status')
};

// Internal state
let seekDragging = false;
let lastTrackCount = 0;

function init() {
  createFileInput();
  bindEvents();
  subscribe(render);
  detectReducedMotion();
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

  // Video
  elements.videoPlayer.addEventListener('loadedmetadata', handleLoadedMetadata);
  elements.videoPlayer.addEventListener('timeupdate', handleTimeUpdate);
  elements.videoPlayer.addEventListener('play', () => setMediaPaused(false));
  elements.videoPlayer.addEventListener('pause', () => setMediaPaused(true));
  elements.videoPlayer.addEventListener('ended', () => setMediaEnded(true));
  elements.videoPlayer.addEventListener('error', handleVideoError);
  elements.videoPlayer.addEventListener('waiting', () => setMediaBuffering(true));
  elements.videoPlayer.addEventListener('canplay', () => setMediaBuffering(false));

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

function handleFileSelect(e) {
  const file = e.target.files[0];
  if (!file) return;

  try {
    loadMedia(file);
    elements.videoPlayer.src = getState().media.blobUrl;
    elements.videoPlayer.load();
  } catch (err) {
    setMediaError(err.message);
  }
  e.target.value = '';
}

function handleLoadedMetadata() {
  const duration = elements.videoPlayer.duration;
  updateMediaTime(0, duration);
  elements.durationEl.textContent = formatTime(duration);
  // Seek slider always 0-100 percentage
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
}

async function togglePlayPause() {
  if (elements.videoPlayer.paused) {
    try {
      await elements.videoPlayer.play();
    } catch (err) {
      // Show accessible truthful playback error
      const msg = err.name === 'NotAllowedError'
        ? 'Playback blocked by browser (user gesture required)'
        : err.name === 'AbortError'
        ? 'Playback aborted'
        : `Playback failed: ${err.message}`;
      setMediaError(msg);
    }
  } else {
    elements.videoPlayer.pause();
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
  // Reset slider to actual position without seeking
  const state = getState();
  elements.seekSlider.value = getSeekPercentage(state.media.currentTime, state.media.duration);
  elements.currentTimeEl.textContent = formatTime(state.media.currentTime);
}

function onSeekInput(e) {
  // Live preview during drag (mouse/touch/pen)
  if (!seekDragging) return;
  const percentage = parseFloat(e.target.value);
  const duration = elements.videoPlayer.duration;
  const time = getTimeFromPercentage(percentage, duration);
  elements.currentTimeEl.textContent = formatTime(time);
}

function onSeekChange(e) {
  // Commit on keyboard/touch release (change fires after input on pointerup, or on Enter/blur)
  if (seekDragging) return; // pointerup handles commit
  commitSeek();
}

function onSeekKeydown(e) {
  // Arrow keys on slider: preview via input, commit on Enter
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
}

function enableTransportControls(enabled) {
  elements.rewindBtn.disabled = !enabled;
  elements.playPauseBtn.disabled = !enabled;
  elements.forwardBtn.disabled = !enabled;
  elements.seekSlider.disabled = !enabled;
  elements.captionEnabled.disabled = !enabled;
  // Caption track/options stay DISABLED — ASR not implemented, no tracks available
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

function isInteractiveTarget(target) {
  if (!target) return false;
  const tag = target.tagName;
  if (['INPUT', 'SELECT', 'TEXTAREA', 'BUTTON', 'A'].includes(tag)) return true;
  if (target.isContentEditable) return true;
  if (target.closest('[role="button"], [role="slider"], [role="menuitem"], [role="tab"]')) return true;
  return false;
}

function handleKeydown(e) {
  // Skip if focus is on any interactive element
  if (isInteractiveTarget(e.target)) return;

  // Skip global shortcuts when no media loaded or error state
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
}

function updateCaptionTrackOptions(tracks) {
  const select = elements.captionTrack;
  const currentValue = select.value;

  // Only rebuild if track count changed
  if (tracks.length === lastTrackCount) return;
  lastTrackCount = tracks.length;

  // Clear existing options
  select.innerHTML = '';

  if (tracks.length > 0) {
    tracks.forEach(t => {
      const option = document.createElement('option');
      option.value = t.id;
      option.textContent = t.label || t.id;
      select.appendChild(option);
    });
    // Restore selection if valid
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

  // Transport buttons
  const isPlaying = state.playback === PlaybackState.PLAYING;
  // Play icon visible when PAUSED, pause icon visible when PLAYING
  elements.playIcon.hidden = isPlaying;
  elements.pauseIcon.hidden = !isPlaying;
  elements.playPauseBtn.setAttribute('aria-label', isPlaying ? 'Pause' : 'Play');

  // Time display
  elements.currentTimeEl.textContent = formatTime(state.media.currentTime);
  elements.durationEl.textContent = formatTime(state.media.duration);
  if (!seekDragging) {
    elements.seekSlider.value = getSeekPercentage(state.media.currentTime, state.media.duration);
    // Seek slider max always 100 (percentage)
    elements.seekSlider.max = 100;
  }

  // Caption controls
  elements.captionEnabled.checked = state.captions.enabled;
  elements.captionTrack.value = state.captions.activeTrack?.id || '';

  // Caption tracks - safe DOM update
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

  // Analysis status - only for actual analysis (ASR), not buffering
  elements.analysisStatus.hidden = state.analysis === AnalysisState.IDLE;
  if (state.analysis !== AnalysisState.IDLE) {
    elements.analysisStatus.textContent = `Analysis: ${state.analysis}`;
    elements.analysisStatus.className = 'status-item analysis-status ' +
      (state.analysis === AnalysisState.ANALYZING ? 'active' : '');
  }

  elements.backendStatus.textContent = 'Backend: browser (native formats only)';
}

// Initialize
init();