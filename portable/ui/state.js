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
  // The loaded source's audio tracks (media.audio.track), read from the video
  // element's REAL audioTracks API — nothing is fabricated. A source that
  // exposes no audioTracks (or a browser without the API) keeps this empty,
  // which is the honest "no selector" state.
  audio: {
    tracks: [],
    activeTrack: null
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
    },
    // A new source RETIRES the old source's track list and selection: a track
    // (an owner-loaded subtitle file above all) can never stay selected
    // across a source change — the stale-select guard. Appearance is a user
    // preference and survives, exactly like unloadMedia keeps it.
    captions: {
      ...defaultState.captions,
      appearance: { ...state.captions.appearance }
    },
    // Same stale-select guard for the audio-track list: the PREVIOUS source's
    // audio tracks and its selection never follow a new source; the new
    // element publishes its own real list (usually empty for a blob file).
    audio: { ...defaultState.audio }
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
    },
    // Same stale-select guard as loadMediaInternal: the previous source's
    // tracks (a loaded subtitle file included) never follow a new source,
    // and neither do the previous source's audio tracks.
    captions: {
      ...defaultState.captions,
      appearance: { ...state.captions.appearance }
    },
    audio: { ...defaultState.audio }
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
    },
    audio: { ...defaultState.audio }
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
  const list = Array.isArray(tracks) ? tracks.slice() : [];
  // Frozen legacy parity (acceptance_fixes.py:231 + mediawidget subtitleBox):
  // a published list KEEPS the current selection when it survives the
  // publish, and otherwise the LAST track is selected — OUR appended track
  // (the legacy generated SRT, here the owner-loaded subtitle file) wins,
  // exactly like subtitleBox->setCurrentIndex(subtitleBox->count()-1) when
  // count>1 and currentIndex()==0. An empty list selects nothing.
  const current = state.captions.activeTrack;
  const survives = current && list.some(t => t.id === current.id) ? current.id : null;
  const selectedId = survives || (list.length > 0 ? list[list.length - 1].id : null);
  state = {
    ...state,
    captions: {
      ...state.captions,
      tracks: list,
      activeTrack: list.find(t => t.id === selectedId) || null
    }
  };
  notify();
}

// ---------------------------------------------------------------------------
// Audio tracks (media.audio.track) — the video element's REAL audioTracks API
//
// The frozen legacy audio picker (kaffeine_next/captions_overlay.py:1593-1608
// "Whisper source audio channel" QComboBox + subtitle_tracks.py
// BroadcastAudioTrack descriptors) selects ONE broadcaster audio elementary
// stream for the running analysis; the browser port has no PAT/PMT route, so
// the list here comes from the SHIPPED HTMLMediaElement audioTracks API and
// the selection ENABLES that one track and disables the others through the
// same shipped API. Nothing is fabricated, no source is ever analyzed here
// and no setting is persisted (the legacy settings persistence is out of
// scope): a source that exposes no audioTracks keeps the list empty.
// ---------------------------------------------------------------------------

/** Track-list bound: a browser audioTracks list is small; a longer one is
 * truncated to its FIRST entries (never appended, never unbounded). */
export const MAX_AUDIO_TRACKS = 32;
/** Per-track label bound: a longer label is truncated, never unbounded. */
export const MAX_AUDIO_TRACK_LABEL_CHARS = 200;

/** Sanitize ONE published audio-track entry. Everything is metadata that
 * belongs to the CURRENT element only; a malformed entry is DROPPED (never
 * repaired into a fake track) and the label is bounded. An entry the element
 * itself could not label gets the SAME stated fallback the collector uses
 * (the element's own 1-based index), so a direct publish and a collected
 * list never disagree. */
function normalizeAudioTrack(track) {
  if (!track || typeof track !== 'object') return null;
  if (typeof track.id !== 'string' || !track.id) return null;
  const label = typeof track.label === 'string' && track.label.trim()
    ? track.label.slice(0, MAX_AUDIO_TRACK_LABEL_CHARS)
    : (() => {
      const index = /^element:(\d+)$/.exec(track.id);
      return index ? `Audio ${Number(index[1]) + 1}` : `Audio ${track.id}`;
    })();
  const language = typeof track.language === 'string'
    ? track.language.slice(0, 32)
    : '';
  return {
    id: track.id,
    label,
    language,
    source: 'element'
  };
}

/**
 * Publish the element's real audio-track list. The list is BOUNDED
 * (MAX_AUDIO_TRACKS first entries, malformed entries dropped). A surviving
 * selection is KEPT; otherwise the FIRST track is selected — the element's
 * own default: exactly one audio track stays enabled per the audioTracks
 * API, and that is the one the element already plays. An empty list (no
 * audioTracks API, or a source with no selectable audio) selects nothing,
 * which is the honest "no selector" state.
 */
export function setAudioTracks(tracks) {
  const list = Array.isArray(tracks)
    ? tracks.map(normalizeAudioTrack).filter(t => t !== null).slice(0, MAX_AUDIO_TRACKS)
    : [];
  const current = state.audio.activeTrack;
  const survives = current && list.some(t => t.id === current.id) ? current.id : null;
  const selectedId = survives || (list.length > 0 ? list[0].id : null);
  state = {
    ...state,
    audio: {
      tracks: list,
      activeTrack: list.find(t => t.id === selectedId) || null
    }
  };
  notify();
}

/**
 * Select ONE audio track of the CURRENT source by its published id. An id
 * that is not in the current list (a stale option from a previous source, a
 * fabricated id) selects NOTHING rather than inventing a selection.
 */
export function setAudioTrack(trackId) {
  const list = state.audio.tracks;
  const selected = typeof trackId === 'string' && trackId
    ? list.find(t => t.id === trackId) || null
    : null;
  state = {
    ...state,
    audio: {
      ...state.audio,
      activeTrack: selected
    }
  };
  notify();
}

// ---------------------------------------------------------------------------
// External subtitle tracks (browser File input — owner file only)
//
// The frozen legacy picker (acceptance_fixes.py:126-141 + patch_upstream.py):
// MediaWidget::play(url, subtitleUrl) opens an external subtitle next to the
// media, subtitleBox lists selectable tracks, and OUR appended SRT track is
// selected while broadcaster tracks stay selectable. The browser port has no
// backend route for a local file (a browser blob is NEVER the analysis
// source), so the owner's own .srt/.vtt file is parsed HERE — boundedly — into
// cues and rendered by the UI itself. Nothing is downloaded: the File comes
// from the owner's own picker and is read with FileReader.
// ---------------------------------------------------------------------------

/** Read bound for an owner-picked subtitle file: a larger file is refused
 * BEFORE any read. */
export const MAX_SUBTITLE_FILE_BYTES = 4 * 1024 * 1024;
/** Cue cap: the host's whole-file queue bound (analysis-client.js:108). A
 * longer file parses only its first MAX_SUBTITLE_CUES cues. */
export const MAX_SUBTITLE_CUES = 4096;
/** Per-cue text bound: a longer cue text is truncated, never unbounded. */
export const MAX_SUBTITLE_CUE_TEXT_CHARS = 4000;

/** Parse ONE subtitle timestamp (SRT `,` or WebVTT `.` fraction, 1-3 digits
 * read as a decimal fraction: `.5` is 500 ms). Returns media milliseconds, or
 * null when the token is malformed. */
function parseSubtitleTimestamp(raw) {
  if (typeof raw !== 'string') return null;
  const match = raw.trim().match(/^(\d+):(\d{1,2})(?::(\d{1,2}))?[.,](\d{1,3})$/);
  if (!match) return null;
  const withHours = match[3] !== undefined;
  const hours = withHours ? Number(match[1]) : 0;
  const minutes = Number(withHours ? match[2] : match[1]);
  const seconds = Number(withHours ? match[3] : match[2]);
  const fraction = Number(match[4].padEnd(3, '0'));
  if (![hours, minutes, seconds, fraction].every(Number.isFinite)) return null;
  if (minutes > 59 || seconds > 59) return null;
  const total = ((hours * 60 + minutes) * 60 + seconds) * 1000 + fraction;
  return Number.isFinite(total) && total >= 0 ? total : null;
}

/** Parse an owner-picked subtitle file into BOUNDED cues. Pure: no DOM, no
 * network, no FileReader. Returns { ok, format, cues } or { ok:false, error }
 * — a malformed or empty file never produces a track. */
export function parseSubtitleFile(file) {
  if (!file || typeof file !== 'object') return { ok: false, error: 'no_file' };
  const name = typeof file.name === 'string' ? file.name.toLowerCase() : '';
  const format = name.endsWith('.vtt') ? 'vtt' : (name.endsWith('.srt') ? 'srt' : null);
  if (!format) return { ok: false, error: 'unsupported_format' };
  if (typeof file.size === 'number' && Number.isFinite(file.size)
      && file.size > MAX_SUBTITLE_FILE_BYTES) {
    return { ok: false, error: 'file_too_large' };
  }
  const text = typeof file.text === 'string' ? file.text : '';
  const normalized = text.replace(/^\uFEFF/, '').replace(/\r\n?/g, '\n');
  if (!normalized.trim()) return { ok: false, error: 'empty_file' };

  const cues = [];
  for (const block of normalized.split(/\n{2,}/)) {
    const lines = block.split('\n');
    if (lines.every(line => line.trim() === '')) continue;
    const arrow = lines.findIndex(line => line.includes('-->'));
    if (arrow === -1) {
      // WebVTT header, comments, style and region blocks carry no cues; an
      // SRT index-only fragment carries none either.
      continue;
    }
    const timing = lines[arrow].split('-->');
    if (timing.length < 2) continue;
    const start = parseSubtitleTimestamp(timing[0].trim());
    // WebVTT cue settings follow the end timestamp; the first token is time.
    const end = parseSubtitleTimestamp(timing[1].trim().split(/\s+/)[0]);
    if (start === null || end === null || end <= start) continue;  // bounded: dropped
    const cueText = lines.slice(arrow + 1).join('\n')
      .replace(/<[^>]*>/g, '').trim();
    if (!cueText) continue;
    cues.push({
      cue_id: String(cues.length + 1),
      start_ms: start,
      end_ms: end,
      text: cueText.length > MAX_SUBTITLE_CUE_TEXT_CHARS
        ? cueText.slice(0, MAX_SUBTITLE_CUE_TEXT_CHARS)
        : cueText
    });
    if (cues.length >= MAX_SUBTITLE_CUES) break;   // the parse bound
  }
  if (cues.length === 0) return { ok: false, error: 'no_cues' };
  return { ok: true, format, cues };
}

// Generation counter for file-track ids: deterministic, never clock-based.
let externalTrackSeq = 0;

/** Register the ONE owner-loaded subtitle file track: it is appended after
 * the element's own tracks (OURS is appended last, legacy subtitleBox parity)
 * and selected at once — an explicit user action. Returns the stored entry. */
export function setExternalCaptionTrack(track) {
  if (!track || typeof track !== 'object' || track.source !== 'file'
      || !Array.isArray(track.cues)) {
    throw new Error('Expected an external subtitle track with bounded cues');
  }
  const elementTracks = state.captions.tracks.filter(t => t.source !== 'file');
  const label = typeof track.label === 'string' && track.label.trim()
    ? track.label.slice(0, 200)
    : 'External subtitles';
  const entry = {
    id: `file:${++externalTrackSeq}`,
    label,
    kind: 'subtitles',
    language: '',
    source: 'file',
    cues: track.cues
  };
  setCaptionTracks([...elementTracks, entry]);
  setCaptionTrack(entry.id);
  return { ...entry, cues: entry.cues.slice() };
}

/** Drop the owner-loaded file track, keeping the element's own tracks. */
export function clearExternalCaptionTracks() {
  const list = state.captions.tracks.filter(t => t.source !== 'file');
  if (list.length === state.captions.tracks.length) return;
  setCaptionTracks(list);
}

// ---------------------------------------------------------------------------
// SRT export (subtitles.srt.export) — IN-MEMORY DOCUMENT ONLY
//
// The frozen legacy export (captions_overlay.py: "Save SRT as…" → the
// owner-chosen QFileDialog destination, "SRT only" = the .srt bytes beside
// the media) has no browser filesystem route. The portable port builds the
// SAME SRT bytes HERE, in memory, from the cues the whole-file pre-pass has
// already SHIPPED ({start_ms,end_ms,text}, decimal i64 strings per the
// analysis-client.js full-file contract) and hands them to the OWNER-chosen
// browser download. NOTHING is ever written by the app: no path, no sidecar,
// no autosave. The windowed live ASR queue is NEVER an export source.
// ---------------------------------------------------------------------------

/** Format media milliseconds as an SRT timestamp `HH:MM:SS,ms`. Hours are
 * never truncated (a source longer than 99 h keeps every digit); a non-
 * numeric, non-finite or negative input returns null so the caller drops
 * the cue instead of inventing a time. */
export function formatSrtTimestamp(value) {
  const ms = typeof value === 'string' ? Number(value) : value;
  if (typeof ms !== 'number' || !Number.isFinite(ms) || ms < 0) return null;
  const rounded = Math.floor(ms);
  const hours = Math.floor(rounded / 3600000);
  const minutes = Math.floor((rounded % 3600000) / 60000);
  const seconds = Math.floor((rounded % 60000) / 1000);
  const fraction = rounded % 1000;
  const pad = (n, width) => String(n).padStart(width, '0');
  return `${pad(hours, 2)}:${pad(minutes, 2)}:${pad(seconds, 2)},${pad(fraction, 3)}`;
}

/** Neutralize the two ways cue text could forge block structure in the
 * exported file: an EMPTY line would terminate the cue block early, and an
 * arrow line could be re-read as the timing line by a tolerant parser.
 * Both are escaped without changing the spoken content: a blank line
 * collapses (the block stays ONE cue) and an arrow keeps its text with a
 * zero-width break between the dashes. */
function escapeSrtCueLine(line) {
  return line.includes('-->') ? line.split('-->').join('--\u200B>') : line;
}

/** Serialize the SHIPPED cue snapshot into SRT text, IN MEMORY. Pure: no
 * DOM, no Blob, no download, no FileReader. The numbering is sequential and
 * in-memory (1..N over the EMITTED cues — the host cue_id is never echoed);
 * times are HH:MM:SS,ms; zero cues are invented, repaired or bounded away —
 * a malformed, inverted or empty-text cue is dropped exactly like the
 * parser drops one. Returns { ok, format, cues, text } or { ok:false, error }
 * ('no_cues' when nothing exportable remains). */
export function buildSrtExport(cues) {
  if (!Array.isArray(cues)) return { ok: false, error: 'no_cues' };
  const blocks = [];
  for (const cue of cues) {
    if (!cue || typeof cue !== 'object') continue;
    const startMs = typeof cue.start_ms === 'string' ? Number(cue.start_ms) : cue.start_ms;
    const endMs = typeof cue.end_ms === 'string' ? Number(cue.end_ms) : cue.end_ms;
    if (typeof startMs !== 'number' || typeof endMs !== 'number') continue;
    if (!Number.isFinite(startMs) || !Number.isFinite(endMs)) continue;
    if (!(startMs >= 0) || !(endMs >= 0)) continue;
    if (!(startMs < endMs)) continue;                 // inverted/zero-length: dropped
    const raw = typeof cue.text === 'string' ? cue.text : '';
    const text = raw.replace(/\r\n?/g, '\n').replace(/^\uFEFF/, '')
      .split('\n')
      .filter(line => line.trim() !== '')              // a blank line ends a block
      .map(escapeSrtCueLine)
      .join('\n');
    if (!text) continue;                              // an empty-text cue exports nothing
    const start = formatSrtTimestamp(startMs);
    const end = formatSrtTimestamp(endMs);
    if (start === null || end === null) continue;     // defensive; the guards above bound it
    blocks.push(`${blocks.length + 1}\n${start} --> ${end}\n${text}`);
  }
  if (blocks.length === 0) return { ok: false, error: 'no_cues' };
  return { ok: true, format: 'srt', cues: blocks.length, text: blocks.join('\n\n') + '\n' };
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
  externalTrackSeq = 0;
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