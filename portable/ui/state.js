/**
 * State Management Module — TIHULU Portable UI
 * Pure state logic, no DOM dependencies.
 * Testable with node:test.
 */

export const PlaybackState = {
  STOPPED: 'stopped',
  PLAYING: 'playing',
  PAUSED: 'paused',
  ERROR: 'error',
  EMPTY: 'empty'
};

export const AnalysisState = {
  IDLE: 'idle',
  ANALYZING: 'analyzing',
  HOLD: 'hold',
  UNSUPPORTED: 'unsupported',
  UNAVAILABLE: 'unavailable',
  READY: 'ready',
  ERROR: 'error'
};

export const MediaMode = {
  MEDIA: 'media',
  TV: 'tv',
  RADIO: 'radio'
};

export const CaptionBacking = {
  NONE: 'none',
  SHADOW: 'shadow',
  BOX: 'box'
};

export const CaptionPosition = {
  BOTTOM: 'bottom',
  TOP: 'top',
  CENTER: 'center'
};

const defaultCaptionAppearance = {
  size: 100,
  color: '#ffffff',
  backing: CaptionBacking.NONE,
  position: CaptionPosition.BOTTOM
};

const defaultState = {
  mode: MediaMode.MEDIA,
  playback: PlaybackState.EMPTY,
  analysis: AnalysisState.UNAVAILABLE,
  media: {
    src: null,
    blobUrl: null,
    duration: 0,
    currentTime: 0,
    paused: true,
    ended: false,
    error: null
  },
  captions: {
    enabled: false,
    tracks: [],
    activeTrack: null,
    appearance: { ...defaultCaptionAppearance }
  },
  pendingCaptionAppearance: { ...defaultCaptionAppearance },
  ui: {
    captionOptionsOpen: false,
    reducedMotion: false
  },
  asr: {
    available: false,
    enabled: false,
    status: 'unavailable',
    error: null,
    identity: null,
    coverage: null,
    cues: [],
    eof: false,
    control: null
  },
  translation: {
    configured: false,
    enabled: false,
    status: 'idle',
    error: null,
    source: null,
    target: null,
    identity: null,
    cues: []
  },
  // The visible playlist queue (frozen legacy acceptance_fixes.py:116-118
  // semantics): appended sources queue in the playlist and NEVER start
  // playback implicitly. Only JSON-serializable METADATA lives here; the
  // player keeps the actual File/blob objects (getState deep-clones).
  playlist: {
    items: [],   // [{ id, name, type }]
    current: -1  // index into items; -1 = no selected item
  }
};

let state = { ...defaultState };
const listeners = new Set();

function notify() {
  for (const listener of listeners) {
    try {
      listener(state);
    } catch (e) {
      console.error('State listener error:', e);
    }
  }
}

function deepClone(obj) {
  return JSON.parse(JSON.stringify(obj));
}

export function getState() {
  return deepClone(state);
}

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function setMode(mode) {
  if (!Object.values(MediaMode).includes(mode)) {
    throw new Error(`Invalid mode: ${mode}`);
  }
  if (mode !== MediaMode.MEDIA) {
    throw new Error(`Mode ${mode} not implemented in this prototype`);
  }
  state = { ...state, mode };
  notify();
}

export function setPlaybackState(playback) {
  if (!Object.values(PlaybackState).includes(playback)) {
    throw new Error(`Invalid playback state: ${playback}`);
  }
  state = { ...state, playback };
  notify();
}

export function setAnalysisState(analysis) {
  if (!Object.values(AnalysisState).includes(analysis)) {
    throw new Error(`Invalid analysis state: ${analysis}`);
  }
  state = { ...state, analysis };
  notify();
}

function loadMediaInternal(file, options) {
  const autoplay = Boolean(options && options.autoplay);
  if (!file || typeof file !== 'object' || typeof file.name !== 'string' || typeof file.type !== 'string') {
    throw new Error('Expected File object');
  }
  if (!isBrowserSupportedMedia(file)) {
    throw new Error('Unsupported media format');
  }

  const oldBlobUrl = state.media.blobUrl;
  if (oldBlobUrl) {
    URL.revokeObjectURL(oldBlobUrl);
  }

  const blobUrl = URL.createObjectURL(file);
  state = {
    ...state,
    // The queued/playlisted open path never claims a running playback:
    // the frozen legacy playlist contract loads the source PAUSED and the
    // transport Play (an explicit user action) starts it. autoplay=true is
    // only the historical direct-load API kept for the frozen tests.
    playback: autoplay ? PlaybackState.PLAYING : PlaybackState.PAUSED,
    media: {
      ...state.media,
      src: file.name,
      blobUrl,
      duration: 0,
      currentTime: 0,
      paused: !autoplay,
      ended: false,
      error: null
    }
  };
  notify();
}

export function loadMedia(file) {
  loadMediaInternal(file, { autoplay: true });
}

/**
 * Load a source WITHOUT starting playback: the state reports PAUSED and the
 * element-level play is left to an explicit user action (NO autoplay ever —
 * the frozen legacy playlist semantics, acceptance_fixes.py:116-118 and
 * patch_upstream.py:135-144). A new load also resets media.ended.
 */
export function loadMediaPaused(file) {
  loadMediaInternal(file, { autoplay: false });
}

function setExternalMediaSourceInternal(url, options) {
  const autoplay = Boolean(options && options.autoplay);
  if (typeof url !== 'string' || !url) {
    throw new Error('Expected media URL');
  }
  const oldBlobUrl = state.media.blobUrl;
  if (oldBlobUrl && oldBlobUrl.startsWith('blob:')) {
    URL.revokeObjectURL(oldBlobUrl);
  }
  state = {
    ...state,
    playback: autoplay ? PlaybackState.PLAYING : PlaybackState.PAUSED,
    media: {
      ...state.media,
      src: url,
      blobUrl: url,
      duration: 0,
      currentTime: 0,
      paused: !autoplay,
      ended: false,
      error: null
    }
  };
  notify();
}

export function setExternalMediaSource(url) {
  // Historical direct-load API: claims PLAYING. Kept only for the frozen
  // state contract — the shipped configured-media path uses the PAUSED
  // loader below (NO autoplay ever).
  setExternalMediaSourceInternal(url, { autoplay: true });
}

/**
 * Load a configured (host-served) media URL WITHOUT starting playback: the
 * same no-autoplay contract as loadMediaPaused. The element only load()s,
 * the state reports PAUSED, and the transport Play is the single explicit
 * user action that starts sound. A new load also resets media.ended.
 */
export function setExternalMediaSourcePaused(url) {
  setExternalMediaSourceInternal(url, { autoplay: false });
}

export function unloadMedia() {
  const oldBlobUrl = state.media.blobUrl;
  if (oldBlobUrl) {
    URL.revokeObjectURL(oldBlobUrl);
  }
  state = {
    ...state,
    playback: PlaybackState.EMPTY,
    media: {
      ...defaultState.media
    },
    captions: {
      ...defaultState.captions,
      appearance: { ...state.captions.appearance }
    }
  };
  notify();
}

export function updateMediaTime(currentTime, duration) {
  const clampedTime = Math.max(0, Math.min(currentTime, duration || 0));
  state = {
    ...state,
    media: {
      ...state.media,
      currentTime: clampedTime,
      duration: duration || state.media.duration
    }
  };
  notify();
}

export function setMediaPaused(paused) {
  state = {
    ...state,
    media: {
      ...state.media,
      paused
    },
    playback: paused ? PlaybackState.PAUSED : PlaybackState.PLAYING
  };
  notify();
}

// A user Stop: the media stays loaded and the element is unchanged (the app
// pauses and rewinds it), but the state machine reports a clean stop.
export function setMediaStopped() {
  state = {
    ...state,
    playback: PlaybackState.STOPPED,
    media: {
      ...state.media,
      paused: true,
      currentTime: 0,
      ended: false
    }
  };
  notify();
}

export function setMediaEnded(ended) {
  state = {
    ...state,
    media: {
      ...state.media,
      ended
    },
    playback: ended ? PlaybackState.STOPPED : state.playback
  };
  notify();
}

export function setMediaError(error) {
  state = {
    ...state,
    playback: PlaybackState.ERROR,
    media: {
      ...state.media,
      error
    }
  };
  notify();
}

// ---------------------------------------------------------------------------
// Playlist queue (frozen legacy: sources queue in the playlist, playback is
// NEVER started by queue operations — only an explicit user play does).
// Items carry JSON-safe metadata only ({ id, name, type }); exact bounds are
// enforced and no operation wraps around.
// ---------------------------------------------------------------------------

let nextPlaylistId = 1;

function assertPlaylistEntry(entry) {
  if (!entry || typeof entry !== 'object'
      || typeof entry.name !== 'string' || entry.name.length === 0) {
    throw new Error('Expected playlist entry with a name');
  }
  if (entry.type !== undefined && typeof entry.type !== 'string') {
    throw new Error('Playlist entry type must be a string');
  }
}

/**
 * Append entries to the queue. Returns the added metadata items. Appending
 * NEVER changes the playback state and NEVER auto-selects a new current item
 * while one is already selected: only the first append into an empty queue
 * (nothing selected yet) makes that item current, and even then nothing plays.
 */
export function addToPlaylist(entries) {
  if (!Array.isArray(entries)) {
    throw new Error('Expected an array of playlist entries');
  }
  entries.forEach(assertPlaylistEntry);
  const added = entries.map((entry) => ({
    id: `pl-${nextPlaylistId += 1}`,
    name: entry.name,
    type: entry.type || ''
  }));
  if (added.length === 0) {
    return added;
  }
  const firstIndex = state.playlist.items.length;
  state = {
    ...state,
    playlist: {
      items: [...state.playlist.items, ...added],
      current: state.playlist.current === -1 ? firstIndex : state.playlist.current
    }
  };
  notify();
  return added;
}

/**
 * Select the queue item at `index` (exact bounds; no wrap-around). Selecting
 * is NOT playback: the playback state is never touched here — loading the
 * item and pressing Play are separate explicit actions.
 */
export function setPlaylistCurrent(index) {
  if (!Number.isInteger(index) || index < 0 || index >= state.playlist.items.length) {
    throw new Error(`Playlist index out of bounds: ${index}`);
  }
  state = {
    ...state,
    playlist: {
      ...state.playlist,
      current: index
    }
  };
  notify();
}

/**
 * Remove the item at `index` (exact bounds). The queue never silently
 * auto-advances: removing the CURRENT item clears the selection (the loaded
 * media itself is untouched — unloading is a separate user action), removing
 * an earlier item shifts the current index, removing a later one leaves it.
 */
export function removeFromPlaylist(index) {
  if (!Number.isInteger(index) || index < 0 || index >= state.playlist.items.length) {
    throw new Error(`Playlist index out of bounds: ${index}`);
  }
  const items = state.playlist.items.slice();
  items.splice(index, 1);
  let current = state.playlist.current;
  if (index === current) {
    current = -1;                      // no auto-advance to the shifted item
  } else if (index < current) {
    current -= 1;
  }
  state = {
    ...state,
    playlist: {
      items,
      current
    }
  };
  notify();
}

/**
 * Drop every queued item and the selection. The loaded media is NOT unloaded
 * by this (the queue is not the transport); playback state is untouched.
 */
export function clearPlaylist() {
  state = {
    ...state,
    playlist: {
      items: [],
      current: -1
    }
  };
  notify();
}

/** Exact-bounds step forward. Returns the new index, or null when there is
 * no next item (empty queue, no selection or already at the last item) —
 * it never wraps and never changes the playback state. */
export function nextPlaylistItem() {
  const { items, current } = state.playlist;
  if (current === -1 || current + 1 >= items.length) {
    return null;
  }
  setPlaylistCurrent(current + 1);
  return current + 1;
}

/** Exact-bounds step backward. Returns the new index, or null when there is
 * no previous item — it never wraps and never changes the playback state. */
export function previousPlaylistItem() {
  const { current } = state.playlist;
  if (current === -1 || current - 1 < 0) {
    return null;
  }
  setPlaylistCurrent(current - 1);
  return current - 1;
}

export function setCaptionEnabled(enabled) {
  state = {
    ...state,
    captions: {
      ...state.captions,
      enabled
    }
  };
  notify();
}

export function setCaptionTrack(trackId) {
  const track = state.captions.tracks.find(t => t.id === trackId) || null;
  state = {
    ...state,
    captions: {
      ...state.captions,
      activeTrack: track
    }
  };
  notify();
}

export function setCaptionTracks(tracks) {
  state = {
    ...state,
    captions: {
      ...state.captions,
      tracks: tracks || [],
      activeTrack: tracks && tracks.length > 0 ? tracks[0] : null
    }
  };
  notify();
}

export function updatePendingCaptionAppearance(appearance) {
  state = {
    ...state,
    pendingCaptionAppearance: {
      ...state.pendingCaptionAppearance,
      ...appearance
    }
  };
  notify();
}

export function applyCaptionAppearance() {
  state = {
    ...state,
    captions: {
      ...state.captions,
      appearance: { ...state.pendingCaptionAppearance }
    }
  };
  notify();
}

export function resetCaptionAppearance() {
  state = {
    ...state,
    pendingCaptionAppearance: { ...state.captions.appearance }
  };
  notify();
}

export function toggleCaptionOptions() {
  state = {
    ...state,
    ui: {
      ...state.ui,
      captionOptionsOpen: !state.ui.captionOptionsOpen
    }
  };
  notify();
}

export function setCaptionOptionsOpen(open) {
  state = {
    ...state,
    ui: {
      ...state.ui,
      captionOptionsOpen: open
    }
  };
  notify();
}

export function setReducedMotion(reduced) {
  state = {
    ...state,
    ui: {
      ...state.ui,
      reducedMotion: reduced
    }
  };
  notify();
}

export function setASRState(asr) {
  state = {
    ...state,
    asr: {
      ...state.asr,
      ...asr
    }
  };
  notify();
}

export function setTranslationState(translation) {
  state = {
    ...state,
    translation: {
      ...state.translation,
      ...translation
    }
  };
  notify();
}

export function resetState() {
  if (state.media.blobUrl) {
    URL.revokeObjectURL(state.media.blobUrl);
  }
  state = { ...defaultState };
  notify();
}

function isBrowserSupportedMedia(file) {
  const supportedTypes = [
    'video/mp4',
    'video/webm',
    'video/ogg',
    'video/quicktime',
    'video/x-matroska',
    'audio/mpeg',
    'audio/mp4',
    'audio/webm',
    'audio/ogg',
    'audio/wav',
    'audio/flac',
    'audio/aac'
  ];

  if (supportedTypes.includes(file.type)) {
    return true;
  }

  const videoExtensions = ['.mp4', '.webm', '.ogv', '.mov', '.mkv', '.m4v'];
  const audioExtensions = ['.mp3', '.m4a', '.webm', '.ogg', '.wav', '.flac', '.aac'];
  const allExtensions = [...videoExtensions, ...audioExtensions];

  const ext = file.name.toLowerCase().substring(file.name.lastIndexOf('.'));
  return allExtensions.includes(ext);
}

export function formatTime(seconds) {
  if (!isFinite(seconds) || seconds < 0) {
    return '0:00';
  }
  const hrs = Math.floor(seconds / 3600);
  const mins = Math.floor((seconds % 3600) / 60);
  const secs = Math.floor(seconds % 60);
  if (hrs > 0) {
    return `${hrs}:${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
  }
  return `${mins}:${secs.toString().padStart(2, '0')}`;
}

export function parseTime(timeString) {
  if (typeof timeString !== 'string') return 0;
  const parts = timeString.split(':').map(Number);
  if (parts.some(isNaN)) return 0;
  if (parts.length === 3) {
    return parts[0] * 3600 + parts[1] * 60 + parts[2];
  }
  if (parts.length === 2) {
    return parts[0] * 60 + parts[1];
  }
  return 0;
}

export function clampTime(time, min, max) {
  return Math.max(min, Math.min(max, time));
}

export function getSeekPercentage(currentTime, duration) {
  if (!duration || duration <= 0) return 0;
  return (currentTime / duration) * 100;
}

export function getTimeFromPercentage(percentage, duration) {
  if (!duration || duration <= 0) return 0;
  return (percentage / 100) * duration;
}