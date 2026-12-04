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

// ---------------------------------------------------------------------------
// Playback surface modes (playback.surface, CP84)
//
// The legacy row asks for a VLC surface embedded / separate window with an
// optional mpv backend. The frozen registry keeps that baseline UNRESOLVED
// (doc-only claim, no resolved source anchor), so this candidate implements
// ONLY what it can prove: a SESSION-ONLY LAYOUT choice over the EXISTING
// panels. Every mode is a CSS class on the shipped media panel — the same
// video element, the same caption overlays, the same controls, ONE window.
// A mode NEVER opens a window, never creates a popup, never requests browser
// fullscreen and never touches the media element or the playback state.
// ---------------------------------------------------------------------------

export const SurfaceMode = {
  NORMAL: 'normal',
  THEATER: 'theater',
  SPLIT: 'split'
};

/** The frozen, bounded mode list. An unknown value is never accepted: the
 *  layout can not grow a half-supported mode by accident. */
export const SURFACE_MODES = Object.freeze([
  SurfaceMode.NORMAL,
  SurfaceMode.THEATER,
  SurfaceMode.SPLIT
]);

/** The layout class each mode applies to the EXISTING media panel. A mode
 *  outside the bounded list resolves to the shipped default layout, so a
 *  stale value can never leave the panel classless or multi-classed. */
export function surfaceModeClass(mode) {
  return SURFACE_MODES.includes(mode)
    ? `surface-mode-${mode}`
    : `surface-mode-${SurfaceMode.NORMAL}`;
}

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

/** The frozen shipped option lists of the appearance panel (the frozen
 * backing/position values the sanitizer below validates against). */
export const CAPTION_BACKINGS = Object.freeze([CaptionBacking.NONE, CaptionBacking.SHADOW, CaptionBacking.BOX]);
export const CAPTION_POSITIONS = Object.freeze([CaptionPosition.BOTTOM, CaptionPosition.TOP, CaptionPosition.CENTER]);

/** Reading comfort (captions.reading.comfort, CP79): the comfort options of
 * the caption appearance panel. They are BOUNDED HERE, in the pure state
 * module — the legacy native path keeps comfort as a saved QSettings
 * preference, while the browser port has no storage surface, so the option
 * set is frozen: an unknown value is never accepted and a numeric option
 * never leaves its range. Session-only: appearance lives in this in-memory
 * state alone, exactly like the shipped size/colour/backing/position keys. */

/** Text weight: regular or bold. Nothing else is offered. */
export const CaptionWeight = {
  NORMAL: 'normal',
  BOLD: 'bold'
};
export const CAPTION_WEIGHTS = Object.freeze([CaptionWeight.NORMAL, CaptionWeight.BOLD]);

/** Line spacing: three bounded options mapping to CSS line-height values. */
export const CaptionLineSpacing = {
  NORMAL: 'normal',
  RELAXED: 'relaxed',
  LOOSE: 'loose'
};
export const CAPTION_LINE_SPACINGS = Object.freeze([
  CaptionLineSpacing.NORMAL,
  CaptionLineSpacing.RELAXED,
  CaptionLineSpacing.LOOSE
]);
/** 'normal' resolves to the EMPTY string: it removes the inline property, so
 * the shipped rendering (inherited line height) is unchanged until the owner
 * explicitly opts into a wider spacing. */
export const CAPTION_LINE_SPACING_VALUES = Object.freeze({
  [CaptionLineSpacing.NORMAL]: '',
  [CaptionLineSpacing.RELAXED]: '1.5',
  [CaptionLineSpacing.LOOSE]: '2'
});

/** The FONT SIZE control bounds (the shipped slider scale, extended here so
 * the pure state module owns the same bounds the HTML ships). */
export const CAPTION_MIN_SIZE = 50;
export const CAPTION_MAX_SIZE = 200;

/** The bounded size SCALE options: named steps on the shipped font-size
 * scale. Every step is a legal position of the shipped slider. */
export const CAPTION_SIZE_SCALE_STEPS = Object.freeze([50, 100, 150, 200]);

/** Maximum text width bounds: percent of the caption surface. 100 is the
 * unconstrained shipped value. */
export const CAPTION_MIN_MAX_WIDTH = 40;
export const CAPTION_MAX_MAX_WIDTH = 100;

// The BOUNDED UI language catalog (ai.languages): exactly three shipped
// languages. The full string map lives at the bottom of this module
// (LANGUAGE_STRINGS); every visible label of the shipped UI exists in ALL
// THREE languages. The catalog constants are declared HERE, before
// defaultState, because the default UI language is part of that state.
export const UiLanguage = {
  EN: 'en',
  TR: 'tr',
  DE: 'de'
};

/** The frozen, bounded code list. An unknown code is never accepted: a
 * selector can not grow a half-supported language by accident. */
export const UI_LANGUAGE_CODES = Object.freeze([UiLanguage.EN, UiLanguage.TR, UiLanguage.DE]);

const defaultCaptionAppearance = {
  size: 100,
  color: '#ffffff',
  backing: CaptionBacking.NONE,
  position: CaptionPosition.BOTTOM,
  // Reading comfort (CP79): the defaults keep the shipped rendering
  // byte-identical — regular weight, unconstrained width and the inherited
  // line height all resolve to no inline CSS at all.
  weight: CaptionWeight.NORMAL,
  maxWidth: CAPTION_MAX_MAX_WIDTH,
  lineSpacing: CaptionLineSpacing.NORMAL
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
  // The codec/container capability report (media.codecs): the SHIPPED video
  // element's OWN canPlayType answers over the fixed bounded probe suite,
  // published here only. An empty list is the honest "no probe has run (or
  // the element could not answer at all)" state — never a fabricated matrix.
  codecs: {
    rows: []
  },
  pendingCaptionAppearance: { ...defaultCaptionAppearance },
  ui: {
    captionOptionsOpen: false,
    reducedMotion: false,
    // The UI language (ai.languages). SESSION-ONLY: it lives in this
    // in-memory state alone — no file, no storage API, no HOME path. The
    // default is English, the shipped label language; there is NO
    // browser-language autodetection (see LANGUAGE section below).
    language: UiLanguage.EN,
    // The playback surface layout (playback.surface). SESSION-ONLY, like the
    // language: the shipped default layout is the first-session state, and
    // resetState() returns to it. It is a LAYOUT choice only — it is never
    // read by any media, transport, caption, ASR or translation code.
    surfaceMode: SurfaceMode.NORMAL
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
  },
  // The Internet (IPTV / Web TV / Internet-radio) sources the owner added in
  // THIS session (playback.internet): a bounded, in-memory list of sanitized
  // http(s) URLs. SESSION-ONLY — no file, no storage API, no HOME path; a new
  // session (resetState) starts empty. It is NOT source state: loading or
  // unloading media never drops it, and adding an entry never touches the
  // media, the playback state or the transport (NO autoplay).
  internet: {
    seq: 0,        // session entry counter (stable entry ids)
    sources: []    // [{ id, scheme, host, path, url }], newest last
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
    throw new Error(translateWithParams('error.mode.invalid', state.ui.language, { mode }));
  }
  if (mode !== MediaMode.MEDIA) {
    throw new Error(translateWithParams('error.mode.unimplemented', state.ui.language, { mode }));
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

// ---------------------------------------------------------------------------
// Internet sources (playback.internet — IPTV / Web TV / Internet-radio)
//
// The frozen baseline opens these through "Television → Web TV / Internet
// channels..." (TROUBLESHOOTING_2026-11-08.md:19): an EXPLICIT menu action, a
// user-requested catalog download (iptv-org M3U) and playback through the
// application's own libVLC engine. The browser port keeps the explicit user
// action and the application's own engine — the EXISTING <video> element
// pipeline, the same one the configured (host-served) media uses — and the
// typed/pasted URL part, while the catalog download stays out: fetching a
// third-party list is a network request this prototype never performs (no
// fetch, no catalog request surface), so an Internet source is ALWAYS an
// owner-typed URL, never something resolved from a remote list.
//
// The sanitizer is PURE: no DOM, no network, no element. It accepts an
// http(s) PUBLIC host only, refuses credentials in the URL, refuses
// private/loopback/local-network hosts, and bounds every length. Every
// denial is an honest code (never a silent failure), and nothing is recorded
// on a denial.
// ---------------------------------------------------------------------------

/** The session-only list bound: at most this many entries; adding beyond it
 * drops the OLDEST entry (bounded memory, never silent growth). */
export const MAX_INTERNET_SOURCES = 8;

/** Length bounds (RFC 1034 host maximum plus a generous stream path). */
export const MAX_INTERNET_URL_CHARS = 2048;
export const MAX_INTERNET_HOST_CHARS = 253;
export const MAX_INTERNET_PATH_CHARS = 1024;

/** The accepted schemes: an IPTV/Web TV/Internet-radio stream URL only —
 * javascript:, data:, file:, blob: and every other scheme are refused. */
export const INTERNET_URL_SCHEMES = Object.freeze(['http', 'https']);

/** Honest denial codes of sanitizeInternetUrl / addInternetSource. The UI
 * maps every one of them to a stated message; none is silent. */
export const InternetUrlError = Object.freeze({
  NOT_A_STRING: 'not_a_string',
  EMPTY: 'empty',
  INVALID_URL: 'invalid_url',
  URL_TOO_LONG: 'url_too_long',
  BAD_SCHEME: 'bad_scheme',
  CREDENTIALS: 'credentials',
  NO_HOST: 'no_host',
  BAD_HOST: 'bad_host',
  HOST_TOO_LONG: 'host_too_long',
  PRIVATE_HOST: 'private_host',
  BAD_PORT: 'bad_port',
  PATH_TOO_LONG: 'path_too_long'
});

/** Denial code -> catalog key. Every code the sanitizer can return has a
 * STATED message here, so a refusal can never be silent in the UI. The
 * rows are read through the shipped label tables, so a code added without a
 * message fails the catalog coverage test instead of failing silently. */
export const INTERNET_ERROR_LABEL_KEYS = Object.freeze({
  [InternetUrlError.NOT_A_STRING]: 'internet.error.not_a_string',
  [InternetUrlError.EMPTY]: 'internet.error.empty',
  [InternetUrlError.INVALID_URL]: 'internet.error.invalid_url',
  [InternetUrlError.URL_TOO_LONG]: 'internet.error.url_too_long',
  [InternetUrlError.BAD_SCHEME]: 'internet.error.bad_scheme',
  [InternetUrlError.CREDENTIALS]: 'internet.error.credentials',
  [InternetUrlError.NO_HOST]: 'internet.error.no_host',
  [InternetUrlError.BAD_HOST]: 'internet.error.bad_host',
  [InternetUrlError.HOST_TOO_LONG]: 'internet.error.host_too_long',
  [InternetUrlError.PRIVATE_HOST]: 'internet.error.private_host',
  [InternetUrlError.BAD_PORT]: 'internet.error.bad_port',
  [InternetUrlError.PATH_TOO_LONG]: 'internet.error.path_too_long'
});

/** Private, loopback, link-local, CGNAT, benchmarking and reserved IPv4
 * ranges. `null` means "not an IPv4 literal at all" (a DNS name); `false`
 * means a public IPv4 address. */
function privateIPv4Verdict(host) {
  const parts = host.split('.');
  if (parts.length !== 4) return null;
  const octets = [];
  for (const part of parts) {
    if (!/^\d{1,3}$/.test(part)) return null;
    const value = Number(part);
    if (value > 255) return null;
    octets.push(value);
  }
  const [a, b, c] = octets;
  if (a === 0) return true;                                  // "this network"
  if (a === 10) return true;                                 // RFC1918
  if (a === 100 && b >= 64 && b <= 127) return true;         // CGNAT 100.64/10
  if (a === 127) return true;                                // loopback
  if (a === 169 && b === 254) return true;                   // link-local
  if (a === 172 && b >= 16 && b <= 31) return true;          // RFC1918
  if (a === 192 && b === 168) return true;                   // RFC1918
  if (a === 192 && b === 0 && (c === 0 || c === 2)) return true;  // IETF + TEST-NET-1
  if (a === 198 && (b === 18 || b === 19)) return true;      // benchmarking
  if (a === 198 && b === 51 && c === 100) return true;       // TEST-NET-2
  if (a === 203 && b === 0 && c === 113) return true;        // TEST-NET-3
  if (a >= 224) return true;                                 // multicast/reserved
  return false;
}

/** Expand a validated bracketed IPv6 literal into its 8 hexadecimal groups
 * (each a 16-bit value). The URL parser has already refused anything malformed
 * and has normalized an IPv4 tail into its two hexadecimal groups, so this only
 * expands the "::" compression. Every group is compared as a VALUE, so a
 * partially written group is classified by the address it really denotes:
 * "fd" is the group 0x00fd, which is NOT fc00::/7 — the prefix test must run
 * on the expanded 16-bit group, never on the typed digits. Returns null for a
 * literal that cannot be expanded (never a public host). */
function expandIPv6Groups(inner) {
  const lower = inner.toLowerCase();
  if (!/^[0-9a-f:.]+$/.test(lower)) return null;
  const halves = lower.split('::');
  if (halves.length > 2) return null;
  const head = halves[0] ? halves[0].split(':') : [];
  const tail = halves.length === 2 && halves[1] ? halves[1].split(':') : [];
  if (head.length + tail.length > 8) return null;
  const groups = [...head, ...Array.from({ length: 8 - head.length - tail.length },
    () => '0'), ...tail];
  if (groups.length !== 8) return null;
  const values = [];
  for (const group of groups) {
    if (!/^[0-9a-f]{1,4}$/.test(group)) return null;
    values.push(parseInt(group, 16));
  }
  return values;
}

/** Private IPv6 ranges (bounded well-known prefixes; the bracketed literal is
 * already parsed and normalized by URL, including an IPv4 tail written in
 * dotted or hexadecimal form). Unspecified, loopback, link-local, site-local,
 * unique-local, multicast and any address that EMBEDS an IPv4 the sanitizer
 * refuses (IPv4-mapped, IPv4-compatible and the well-known NAT64 prefix) are
 * refused — a private address can never arrive in disguise. */
function privateIPv6Verdict(inner) {
  const groups = expandIPv6Groups(inner);
  if (!groups) return true;                                    // unparseable literal
  // An embedded IPv4 tail decides: ::ffff:0:0/96 (IPv4-mapped), ::/96
  // (IPv4-compatible, deprecated) and 64:ff9b::/96 (the well-known NAT64
  // prefix) all carry the last 32 bits verbatim, so the IPv4 verdict is the
  // only honest answer — a mapped "127.0.0.1" is a loopback host.
  const zeroHead = groups.slice(0, 5).every((group) => group === 0);
  const nat64 = groups[0] === 0x0064 && groups[1] === 0xff9b
    && groups.slice(2, 6).every((group) => group === 0);
  if ((groups.slice(0, 6).every((group) => group === 0))       // ::/96 (+ :: and ::1)
    || (zeroHead && groups[5] === 0xffff)                      // ::ffff:0:0/96 mapped
    || nat64) {
    const high = groups[6];
    const low = groups[7];
    const embedded = [(high >> 8) & 0xff, high & 0xff, (low >> 8) & 0xff, low & 0xff];
    return privateIPv4Verdict(embedded.join('.')) === true;
  }
  if ((groups[0] & 0xfe00) === 0xfc00) return true;            // fc00::/7 unique-local
  if ((groups[0] & 0xff00) === 0xff00) return true;            // ff00::/8 multicast
  if ((groups[0] & 0xffc0) === 0xfe80) return true;            // fe80::/10 link-local
  if ((groups[0] & 0xffc0) === 0xfec0) return true;            // fec0::/10 site-local
  return false;
}

/** A public DNS host: at least two labels, bounded label characters, no
 * all-numeric TLD, and no single-label/local name. One trailing FQDN root
 * dot is accepted. Returns an error code or `null` for a public name. */
function publicHostVerdict(host) {
  const lower = host.endsWith('.') ? host.slice(0, -1) : host;
  if (!lower || lower.length > MAX_INTERNET_HOST_CHARS) {
    return InternetUrlError.HOST_TOO_LONG;
  }
  if (lower === 'localhost' || lower.endsWith('.localhost')
    || lower.endsWith('.local') || lower.endsWith('.localdomain')
    || lower.endsWith('.home') || lower.endsWith('.lan')
    || lower.endsWith('.internal') || lower.endsWith('.intranet')) {
    return InternetUrlError.PRIVATE_HOST;
  }
  const labels = lower.split('.');
  if (labels.length < 2) return InternetUrlError.BAD_HOST;    // a public host carries a TLD
  for (const label of labels) {
    if (!/^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/.test(label)) {
      return InternetUrlError.BAD_HOST;
    }
  }
  if (/^\d+$/.test(labels[labels.length - 1])) {
    return InternetUrlError.BAD_HOST;                        // an all-numeric TLD is not public
  }
  return null;
}

/**
 * Sanitize an owner-typed Internet source URL. PURE: no DOM, no network, no
 * element, no storage. Returns `{ ok: true, url, scheme, host, hostname,
 * path }` with the URL normalized (scheme/host lowercased, fragment dropped)
 * or `{ ok: false, error }` with an honest denial code. NOTHING is recorded
 * here — addInternetSource is the list entry point.
 */
export function sanitizeInternetUrl(rawInput) {
  if (typeof rawInput !== 'string') {
    return { ok: false, error: InternetUrlError.NOT_A_STRING };
  }
  if (rawInput.length > MAX_INTERNET_URL_CHARS) {
    return { ok: false, error: InternetUrlError.URL_TOO_LONG };
  }
  const trimmed = rawInput.trim();
  if (!trimmed) {
    return { ok: false, error: InternetUrlError.EMPTY };
  }
  // Control characters are stripped by browsers while parsing; refusing them
  // keeps the recorded entry byte-identical to what the owner typed.
  if (/[\u0000-\u001f\u007f]/.test(trimmed)) {
    return { ok: false, error: InternetUrlError.INVALID_URL };
  }
  // SCHEME, read from the typed text BEFORE the parser runs: a non-http(s)
  // scheme (javascript:, data:, file:, blob:, ws:, ...) is refused first, and
  // an input with NO scheme at all stays here to fail in the parser below.
  const rawScheme = /^([a-z][a-z0-9+.-]*):/i.exec(trimmed);
  if (rawScheme && !INTERNET_URL_SCHEMES.includes(rawScheme[1].toLowerCase())) {
    return { ok: false, error: InternetUrlError.BAD_SCHEME };
  }
  // PORT is read from the PARSED authority only. The WHATWG parser REFUSES a
  // non-numeric or greater-than-65535 port (new URL() throws a TypeError), so
  // such input is an INVALID_URL — there is no port to silently normalize away.
  // A port the parser KEEPS must be dialable (1-65535); port 0 parses but is
  // never a connectable port, so it is refused with bad_port.
  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch (err) {
    return { ok: false, error: InternetUrlError.INVALID_URL };
  }
  const scheme = parsed.protocol.slice(0, -1).toLowerCase();   // drop the ':'
  if (!INTERNET_URL_SCHEMES.includes(scheme)) {
    return { ok: false, error: InternetUrlError.BAD_SCHEME };
  }
  // NO credentials in the URL: a URL that would open a browser prompt (or
  // carry a token in userinfo) is refused outright, never "cleaned".
  if (parsed.username || parsed.password) {
    return { ok: false, error: InternetUrlError.CREDENTIALS };
  }
  const hostname = parsed.hostname;
  if (!hostname) {
    return { ok: false, error: InternetUrlError.NO_HOST };
  }
  // Host classification: an IPv4 literal, an IPv6 literal or a public name.
  // Private, loopback and local-network hosts are refused — an Internet
  // source is a PUBLIC address, never a probe of the owner's own network.
  if (hostname.startsWith('[')) {
    const inner = hostname.slice(1, -1);
    if (!inner.includes(':')) {
      return { ok: false, error: InternetUrlError.BAD_HOST };
    }
    if (privateIPv6Verdict(inner)) {
      return { ok: false, error: InternetUrlError.PRIVATE_HOST };
    }
  } else if (/^[0-9.]+$/.test(hostname)) {
    const verdict = privateIPv4Verdict(hostname);
    if (verdict === null) {
      return { ok: false, error: InternetUrlError.BAD_HOST };
    }
    if (verdict) {
      return { ok: false, error: InternetUrlError.PRIVATE_HOST };
    }
  } else {
    const verdict = publicHostVerdict(hostname);
    if (verdict) {
      return { ok: false, error: verdict };
    }
  }
  if (parsed.port) {
    if (!/^\d{1,5}$/.test(parsed.port)
      || Number(parsed.port) < 1 || Number(parsed.port) > 65535) {
      return { ok: false, error: InternetUrlError.BAD_PORT };
    }
  }
  const pathAndQuery = `${parsed.pathname}${parsed.search}`;
  if (pathAndQuery.length > MAX_INTERNET_PATH_CHARS) {
    return { ok: false, error: InternetUrlError.PATH_TOO_LONG };
  }
  // Normalization: one trailing FQDN root dot is dropped, the fragment never
  // reaches the server so it is dropped too, and scheme/host are lowercased
  // by the URL parser — the recorded URL is what the element will load.
  const bareHost = hostname.endsWith('.') && !hostname.startsWith('[')
    ? hostname.slice(0, -1)
    : hostname;
  const port = parsed.port ? `:${parsed.port}` : '';
  return {
    ok: true,
    url: `${scheme}://${bareHost}${port}${pathAndQuery}`,
    scheme,
    host: `${bareHost}${port}`,
    hostname: bareHost,
    path: parsed.pathname
  };
}

/**
 * Record a sanitized Internet source in the SESSION-ONLY bounded list and
 * return the entry. Pure state: the media, the playback state and the
 * transport are untouched here — the caller (app.js) performs the load through
 * the existing pipeline. A re-added URL REPLACES its entry instead of growing
 * a duplicate. A denial returns `{ ok: false, error }` and records NOTHING.
 */
export function addInternetSource(rawInput) {
  const checked = sanitizeInternetUrl(rawInput);
  if (!checked.ok) return checked;
  const kept = state.internet.sources.filter(source => source.url !== checked.url);
  const entry = {
    id: `internet:${state.internet.seq + 1}`,
    scheme: checked.scheme,
    host: checked.host,
    path: checked.path,
    url: checked.url
  };
  const sources = [...kept, entry].slice(-MAX_INTERNET_SOURCES);   // oldest dropped
  state = {
    ...state,
    internet: { ...state.internet, seq: state.internet.seq + 1, sources }
  };
  notify();
  return { ok: true, url: checked.url, entry, count: sources.length };
}

/**
 * Drop one session source (exact bounds: an unknown id removes nothing). The
 * LOADED MEDIA IS NOT UNLOADED — unloading stays a separate explicit user
 * action, exactly like the playlist queue.
 */
export function removeInternetSource(id) {
  if (typeof id !== 'string' || !state.internet.sources.some((source) => source.id === id)) {
    return false;
  }
  const sources = state.internet.sources.filter((source) => source.id !== id);
  state = {
    ...state,
    internet: { ...state.internet, sources }
  };
  notify();
  return true;
}

/** Drop every session source. The loaded media is NOT unloaded by this (the
 * list is not the transport), exactly like clearPlaylist. */
export function clearInternetSources() {
  if (state.internet.sources.length === 0) {
    return false;
  }
  state = {
    ...state,
    internet: { ...state.internet, sources: [] }
  };
  notify();
  return true;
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
      const n = index ? Number(index[1]) + 1 : track.id;
      return translateWithParams('audio.track.fallback', state.ui.language, { n });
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
// Media codec / container capabilities (media.codecs) — the HONEST tri-state
//
// The frozen baseline asks for the codec matrix the owner relies on
// (MKV/HEVC/audio formats). The browser candidate NEVER opens a file, NEVER
// probes a file, NEVER transcodes and NEVER guesses: the ONLY source of
// truth is the SHIPPED HTMLMediaElement's own canPlayType() answer for a
// FIXED, BOUNDED list of well-known container/codec pairs. canPlayType is
// advisory by specification ("" / "maybe" / "probably"), so the report keeps
// that three-valued answer AS-IS — plus an explicit "unknown" for an
// environment (or element) that cannot answer at all, so no platform ever
// produces a claimed certainty and no launch is ever guaranteed here.
// ---------------------------------------------------------------------------

/** The bounded probe suite: the fixed set of well-known container/codec
 * pairs the owner's matrix names (MP4/H.264, MP4/HEVC, WebM/VP8+VP9, MKV,
 * QuickTime, Ogg/Theora, AAC, MP3, WAV, FLAC, Ogg/Vorbis, WebM/Opus). The
 * list NEVER grows at runtime: a new pair is a reviewed change HERE, never
 * a caller's input. */
export const CODEC_PROBE_SUITE = Object.freeze([
  Object.freeze({ id: 'video/mp4+h264', media: 'video/mp4', codecs: 'avc1.42E01E' }),
  Object.freeze({ id: 'video/mp4+hevc', media: 'video/mp4', codecs: 'hvc1.1.6.L93.B0' }),
  Object.freeze({ id: 'video/webm+vp9', media: 'video/webm', codecs: 'vp9' }),
  Object.freeze({ id: 'video/webm+vp8', media: 'video/webm', codecs: 'vp8' }),
  Object.freeze({ id: 'video/x-matroska', media: 'video/x-matroska', codecs: '' }),
  Object.freeze({ id: 'video/quicktime', media: 'video/quicktime', codecs: '' }),
  Object.freeze({ id: 'video/ogg+theora', media: 'video/ogg', codecs: 'theora' }),
  Object.freeze({ id: 'audio/mp4+aac', media: 'audio/mp4', codecs: 'mp4a.40.2' }),
  Object.freeze({ id: 'audio/mpeg', media: 'audio/mpeg', codecs: '' }),
  Object.freeze({ id: 'audio/wav', media: 'audio/wav', codecs: '' }),
  Object.freeze({ id: 'audio/flac', media: 'audio/flac', codecs: '' }),
  Object.freeze({ id: 'audio/ogg+vorbis', media: 'audio/ogg', codecs: 'vorbis' }),
  Object.freeze({ id: 'audio/webm+opus', media: 'audio/webm', codecs: 'opus' })
]);

/** Report-row bound: a longer published list is truncated to its FIRST
 * entries, never unbounded. */
export const MAX_CODEC_REPORT_ROWS = 24;
/** Raw canPlayType answer bound: the specification's own three strings are
 * short; a longer answer is refused rather than stored. */
export const MAX_CODEC_ANSWER_CHARS = 16;

/** The honest tri-state (+ the explicit no-answer). NOTHING here maps an
 * answer to a LAUNCH guarantee: canPlayType stays advisory by contract. */
export const CODEC_SUPPORT = Object.freeze({
  CAN: 'can',
  MAYBE: 'maybe',
  CANNOT: 'cannot',
  UNKNOWN: 'unknown'
});

/**
 * Map ONE canPlayType answer to the honest report state. The specification
 * answers exactly "" (no), "maybe" or "probably": "probably" is reported as
 * `can` and "maybe" as `maybe` — but a value the specification does not
 * define (null, undefined, a non-string, any other string, any other casing,
 * a padded string) is `unknown`: the report never upgrades a non-answer.
 */
export function canPlayTypeToSupport(answer) {
  if (answer === '') return CODEC_SUPPORT.CANNOT;
  if (answer === 'maybe') return CODEC_SUPPORT.MAYBE;
  if (answer === 'probably') return CODEC_SUPPORT.CAN;
  return CODEC_SUPPORT.UNKNOWN;
}

/** The exact probe string for one suite entry: `media`, plus the codecs
 * parameter when the pair names codecs — that is the ONLY string ever passed
 * to the shipped element. A missing or malformed entry returns null so the
 * caller can skip it instead of inventing a media type. */
export function codecProbeTarget(entry) {
  if (!entry || typeof entry !== 'object') return null;
  const media = typeof entry.media === 'string' ? entry.media : '';
  const codecs = typeof entry.codecs === 'string' ? entry.codecs : '';
  if (!/^[a-z]+\/[a-z0-9.+-]+$/i.test(media)) return null;
  return codecs ? `${media}; codecs="${codecs}"` : media;
}

/** Sanitize ONE published report row. A malformed row is DROPPED (never
 * repaired): the row must name a REAL suite entry, carry the element's own
 * answer within the bound and map to one of the four honest states. An
 * answer the element refused to give (a thrown setter) is reported UNKNOWN
 * with the empty answer — never re-mapped into "cannot". */
function normalizeCodecRow(row) {
  if (!row || typeof row !== 'object') return null;
  const entry = CODEC_PROBE_SUITE.find(e => e.id === row.id);
  if (!entry) return null;
  // A row the element answered: the literal, bounded answer is KEPT and the
  // honest state follows it. A row the element did NOT answer (absent, non-
  // string or oversized answer) is UNKNOWN — never re-mapped into "cannot".
  const answered = typeof row.answer === 'string' && row.answer.length <= MAX_CODEC_ANSWER_CHARS;
  const answer = answered ? row.answer : '';
  const support = Object.values(CODEC_SUPPORT).includes(row.support)
    ? row.support
    : (answered ? canPlayTypeToSupport(answer) : CODEC_SUPPORT.UNKNOWN);
  return { id: entry.id, media: entry.media, codecs: entry.codecs, answer, support };
}

/**
 * Publish the element's own answers for the CURRENT browser. BOUNDED
 * (MAX_CODEC_REPORT_ROWS first rows), sanitized per row, JSON-safe: state
 * readers get a deep clone, so a caller can never reach the live list. An
 * empty/absent list is the honest "no probe ran" state — never a fabricated
 * matrix. This slice is SOURCE-INDEPENDENT (the element's own capability,
 * not the loaded file): a source change never retires it.
 */
export function setCodecReport(rows) {
  const list = Array.isArray(rows)
    ? rows.map(normalizeCodecRow).filter(r => r !== null).slice(0, MAX_CODEC_REPORT_ROWS)
    : [];
  state = {
    ...state,
    codecs: { rows: list }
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

/** Bound ONE appearance change before it reaches the pending snapshot: an
 * enum option outside its frozen list is DROPPED (the previous value stays),
 * a numeric option is clamped into its published range and a non-finite
 * number is dropped. An unknown key is dropped as well — the pending
 * snapshot can never grow a fabricated comfort option. */
function sanitizeCaptionAppearance(appearance) {
  if (!appearance || typeof appearance !== 'object') return {};
  const changes = {};
  if (typeof appearance.size === 'number' && Number.isFinite(appearance.size)) {
    changes.size = Math.min(CAPTION_MAX_SIZE, Math.max(CAPTION_MIN_SIZE, Math.round(appearance.size)));
  }
  if (typeof appearance.color === 'string' && appearance.color) {
    changes.color = appearance.color;
  }
  if (CAPTION_BACKINGS.includes(appearance.backing)) {
    changes.backing = appearance.backing;
  }
  if (CAPTION_POSITIONS.includes(appearance.position)) {
    changes.position = appearance.position;
  }
  if (CAPTION_WEIGHTS.includes(appearance.weight)) {
    changes.weight = appearance.weight;
  }
  if (typeof appearance.maxWidth === 'number' && Number.isFinite(appearance.maxWidth)) {
    changes.maxWidth = Math.min(
      CAPTION_MAX_MAX_WIDTH,
      Math.max(CAPTION_MIN_MAX_WIDTH, Math.round(appearance.maxWidth))
    );
  }
  if (CAPTION_LINE_SPACINGS.includes(appearance.lineSpacing)) {
    changes.lineSpacing = appearance.lineSpacing;
  }
  return changes;
}

export function updatePendingCaptionAppearance(appearance) {
  state = {
    ...state,
    pendingCaptionAppearance: {
      ...state.pendingCaptionAppearance,
      ...sanitizeCaptionAppearance(appearance)
    }
  };
  notify();
}

/** The bounded CSS values the reading-comfort options resolve to (the pure
 * half of the preview compute): the DEFAULT options resolve to the EMPTY
 * string, which removes the inline property, so the shipped rendering is
 * byte-identical until the owner opts in. No DOM, no fetch, no persistence. */
export function captionComfortStyleValues(appearance) {
  const source = appearance && typeof appearance === 'object' ? appearance : {};
  const weight = CAPTION_WEIGHTS.includes(source.weight) ? source.weight : CaptionWeight.NORMAL;
  const spacing = CAPTION_LINE_SPACINGS.includes(source.lineSpacing)
    ? source.lineSpacing
    : CaptionLineSpacing.NORMAL;
  const maxWidth = typeof source.maxWidth === 'number' && Number.isFinite(source.maxWidth)
    ? Math.min(CAPTION_MAX_MAX_WIDTH, Math.max(CAPTION_MIN_MAX_WIDTH, Math.round(source.maxWidth)))
    : CAPTION_MAX_MAX_WIDTH;
  return {
    fontWeight: weight === CaptionWeight.BOLD ? '700' : '',
    maxWidth: maxWidth >= CAPTION_MAX_MAX_WIDTH ? '' : `${maxWidth}%`,
    lineHeight: CAPTION_LINE_SPACING_VALUES[spacing]
  };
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

/**
 * Select the playback surface layout (playback.surface). PURE and BOUNDED:
 * it accepts exactly the three shipped modes and returns false for anything
 * else, leaving the current choice untouched. The media element, the source,
 * the playback/analysis/translation states and every panel are NOT part of
 * this update — switching a layout can never reload, pause or restart
 * playback, because this function writes the UI key and nothing else.
 */
export function setSurfaceMode(mode) {
  if (!SURFACE_MODES.includes(mode)) {
    return false;
  }
  if (state.ui.surfaceMode === mode) {
    return true;
  }
  state = {
    ...state,
    ui: {
      ...state.ui,
      surfaceMode: mode
    }
  };
  notify();
  return true;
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

// ---------------------------------------------------------------------------
// AI SETTINGS SURFACE (ai.settings) — READ-ONLY, ENDPOINT-BACKED
//
// The frozen legacy feature (ai_settings.py / settings_ui.py:open_ai_settings)
// is a per-user PRIVATE settings file: ASR/translation toggles, backend,
// model_path, model_dir, translation_model, active_profile, remote GPU URL,
// Hailo paths and pi_cpu_threads. The browser port ships NONE of that: a
// browser has no HOME, no settings file and no worker flags, and the host
// server in this worktree exposes ONLY its CLI flags. So this surface is a
// READ-ONLY MIRROR of what the EXISTING host endpoints already publish, and
// every private key stays explicitly LOCKED.
//
// Existing host endpoints ONLY (no new server route):
//   GET /api/analysis           AnalysisClient.getState()      (windowed)
//   GET /api/analysis/fullfile  AnalysisClient.getFullFileState()
// Both are issued by the SHIPPED client (its own discover / fullfileDiscover,
// its own explicit re-check). This module and the app wiring NEVER fetch,
// never poll, never store and never write a value: there is no form here.
//
// Honesty rules enforced by the derivation below:
//   - a row shows a value ONLY when its endpoint actually ANSWERED; with no
//     observation the value is not_checked (never a guessed "disabled");
//   - a host error message, path, model name or log NEVER reaches a row: the
//     status rows echo ONLY the fixed tokens the shipped client validates;
//   - a row that the host does not publish (there is no endpoint for the
//     legacy private keys) is NOT invented: it is listed as locked instead.
// ---------------------------------------------------------------------------

/** The two EXISTING endpoints this surface may read, with the method that
 * reads them. Frozen: adding a source would mean adding a route. */
export const AI_SETTINGS_SOURCES = Object.freeze({
  windowed: 'GET /api/analysis',
  fullfile: 'GET /api/analysis/fullfile'
});

/** Every source a row may claim. */
export const AI_SETTINGS_SOURCE_VALUES = Object.freeze([
  AI_SETTINGS_SOURCES.windowed,
  AI_SETTINGS_SOURCES.fullfile
]);

/** The row set, in display order: [rowKey, catalogLabelKey].
 * rowKeys carry NO dot (they are identifiers, not catalog keys). */
export const AI_SETTINGS_ROWS = Object.freeze([
  ['asrEnabled', 'settings.row.asrEnabled'],
  ['asrAvailable', 'settings.row.asrAvailable'],
  ['asrStatus', 'settings.row.asrStatus'],
  ['translationConfigured', 'settings.row.translationConfigured'],
  ['translationPair', 'settings.row.translationPair'],
  ['translationStatus', 'settings.row.translationStatus'],
  ['fullfileAvailable', 'settings.row.fullfileAvailable']
]);

/** The exact field set of one derived row: a row can never grow a field. */
export const AI_SETTINGS_ROW_FIELDS = Object.freeze([
  'key', 'labelKey', 'source', 'value', 'statusToken', 'pair'
]);

/** The bounded value vocabulary. Every rendered value is one of these tokens
 * (mapped to a catalog label), an allowlisted host status token, or a pair
 * built from two validated language codes — nothing else can reach a row. */
export const AI_SETTINGS_VALUE = Object.freeze({
  NOT_CHECKED: 'not_checked',
  UNKNOWN: 'unknown',
  ENABLED: 'enabled',
  DISABLED: 'disabled',
  AVAILABLE: 'available',
  UNAVAILABLE: 'unavailable',
  CONFIGURED: 'configured',
  UNCONFIGURED: 'unconfigured',
  NOT_PUBLISHED: 'not_published',
  NO_PAIR: 'no_pair'
});

/** [valueToken, catalogLabelKey] — the shipped vocabulary of row values. */
export const AI_SETTINGS_VALUE_KEYS = Object.freeze([
  ['not_checked', 'settings.value.notChecked'],
  ['unknown', 'settings.value.unknown'],
  ['enabled', 'settings.value.enabled'],
  ['disabled', 'settings.value.disabled'],
  ['available', 'settings.value.available'],
  ['unavailable', 'settings.value.unavailable'],
  ['configured', 'settings.value.configured'],
  ['unconfigured', 'settings.value.unconfigured'],
  ['not_published', 'settings.value.notPublished'],
  ['no_pair', 'settings.value.noPair']
]);

/** The host status tokens the SHIPPED client validates for the windowed
 * route (ANALYSIS_STATUS). An unmapped token is never echoed. */
export const AI_SETTINGS_STATUS_TOKENS = Object.freeze([
  'unavailable', 'idle', 'analyzing', 'ready', 'error'
]);

/** The host status tokens the SHIPPED client validates for a configured
 * translation (idle / analyzing / ready / error). */
export const AI_SETTINGS_TRANSLATION_TOKENS = Object.freeze([
  'idle', 'analyzing', 'ready', 'error'
]);

/** A rendered pair: two validated language codes, upper-cased exactly like
 * the shipped translation button label ("EN → DE"). */
export const AI_SETTINGS_PAIR_PATTERN = /^[A-Z]{2,3} → [A-Z]{2,3}$/;

/** The language-code shape the host contract validates for a pair. */
const LANGUAGE_CODE_PATTERN = /^[a-z]{2,3}$/;

/** The ONLY mutable settings on this surface: existing UI preferences, each
 * with the SHIPPED control that owns it. [key, catalogLabelKey,
 * catalogLocationKey] — no row is added here without a real control. */
export const AI_SETTINGS_CHANGE_SURFACE = Object.freeze([
  ['language', 'settings.change.language', 'settings.change.language.location'],
  ['appearance', 'settings.change.appearance', 'settings.change.appearance.location'],
  ['volume', 'settings.change.volume', 'settings.change.volume.location'],
  ['playlist', 'settings.change.playlist', 'settings.change.playlist.location']
]);

/** The PRIVATE legacy settings: no endpoint publishes them and none can be
 * changed here. [key, catalogLabelKey, catalogReasonKey] — channels, models
 * and credentials stay locked, and the host device/worker flags are stated as
 * CLI-only instead of being faked as an observed value. */
export const AI_SETTINGS_LOCKED = Object.freeze([
  ['channels', 'settings.locked.channels', 'settings.locked.reason'],
  ['models', 'settings.locked.models', 'settings.locked.reason'],
  ['device', 'settings.locked.device', 'settings.locked.deviceReason']
]);

/** The catalog label key of one value token. An unmapped token degrades to
 * the honest unknown label, never to an empty string. */
export function aiSettingsValueKey(value) {
  for (const [token, key] of AI_SETTINGS_VALUE_KEYS) {
    if (token === value) return key;
  }
  return 'settings.value.unknown';
}

/** The host short codes the shipped endpoints may publish as a reason. A
 * transport failure (timeout, network, unknown) is NOT in this list: it says
 * the host could not be spoken to, never what the host is configured for. */
const AI_SETTINGS_HOST_SHORT_CODES = Object.freeze([
  'analysis_unavailable', 'media_not_configured', 'translation_not_configured'
]);

/** Did the windowed endpoint actually ANSWER? The shipped client's initial
 * snapshot (available:false, enabled:false, status:'unavailable', no error,
 * no completed request) is indistinguishable from a host "no", so claiming a
 * value from it would be fabrication. This is the same observation rule the
 * shipped readiness panel uses: a completed request token, or an observed
 * failure that carries a HOST short code. */
function isObservedAnalysisSnapshot(analysis) {
  if (!analysis || typeof analysis !== 'object') return false;
  if (analysis.requestToken !== null && analysis.requestToken !== undefined) return true;
  if (typeof analysis.error !== 'string' || !analysis.error) return false;
  return AI_SETTINGS_HOST_SHORT_CODES.some((code) => analysis.error.includes(code));
}

/** A bounded host token, or null when the host published something else. */
function boundedToken(value, allowlist) {
  return typeof value === 'string' && allowlist.includes(value) ? value : null;
}

/** A bounded pair from two validated language codes, or null. */
function boundedPair(source, target) {
  if (typeof source !== 'string' || typeof target !== 'string') return null;
  if (!LANGUAGE_CODE_PATTERN.test(source) || !LANGUAGE_CODE_PATTERN.test(target)) return null;
  if (source === target) return null;
  return `${source.toUpperCase()} → ${target.toUpperCase()}`;
}

/** One row from the bounded field set. */
function settingsRow(key, labelKey, source, fields) {
  const row = {
    key,
    labelKey,
    source,
    value: AI_SETTINGS_VALUE.UNKNOWN,
    statusToken: null,
    pair: null
  };
  const allowed = fields && typeof fields === 'object' ? fields : {};
  if (allowed.statusToken !== undefined) row.statusToken = allowed.statusToken;
  if (allowed.pair !== undefined) row.pair = allowed.pair;
  if (allowed.value !== undefined && allowed.value !== null) row.value = allowed.value;
  return Object.freeze(row);
}

/**
 * PURE derivation of the read-only settings view from ONE bounded pair of
 * EXISTING host snapshots. No fetch, no clock, no DOM, no storage: the
 * caller (app.js) hands over what the shipped client already published.
 *
 * Input  { analysis, fullfile } — AnalysisClient.getState() and
 *        AnalysisClient.getFullFileState(), either may be null/absent.
 * Output { observed, sources, rows } where rows is a frozen array of frozen
 *        rows in AI_SETTINGS_ROWS order.
 */
export function deriveAiSettings(snapshot) {
  const input = snapshot && typeof snapshot === 'object' && !Array.isArray(snapshot)
    ? snapshot : {};
  const analysis = input.analysis && typeof input.analysis === 'object'
    && !Array.isArray(input.analysis) ? input.analysis : null;
  const fullfile = input.fullfile && typeof input.fullfile === 'object'
    && !Array.isArray(input.fullfile) ? input.fullfile : null;
  const observed = isObservedAnalysisSnapshot(analysis);
  const translation = observed && analysis.translation
    && typeof analysis.translation === 'object' && !Array.isArray(analysis.translation)
    ? analysis.translation : null;
  const translationConfigured = !!translation && translation.configured === true;
  // A pair exists ONLY from two validated host language codes; a configured
  // translation whose pair the host did not publish honestly degrades to the
  // fixed no-pair value instead of showing a half-built pair.
  const translationPair = observed && translationConfigured
    ? boundedPair(translation.source, translation.target)
    : null;

  const byKey = {
    asrEnabled: settingsRow('asrEnabled', 'settings.row.asrEnabled',
      AI_SETTINGS_SOURCES.windowed, {
        value: observed
          ? (analysis.enabled === true ? AI_SETTINGS_VALUE.ENABLED : AI_SETTINGS_VALUE.DISABLED)
          : AI_SETTINGS_VALUE.NOT_CHECKED
      }),
    asrAvailable: settingsRow('asrAvailable', 'settings.row.asrAvailable',
      AI_SETTINGS_SOURCES.windowed, {
        value: observed
          ? (analysis.available === true ? AI_SETTINGS_VALUE.AVAILABLE : AI_SETTINGS_VALUE.UNAVAILABLE)
          : AI_SETTINGS_VALUE.NOT_CHECKED
      }),
    asrStatus: settingsRow('asrStatus', 'settings.row.asrStatus',
      AI_SETTINGS_SOURCES.windowed, observed
        ? { statusToken: boundedToken(analysis.status, AI_SETTINGS_STATUS_TOKENS) }
        : { value: AI_SETTINGS_VALUE.NOT_CHECKED }),
    translationConfigured: settingsRow('translationConfigured',
      'settings.row.translationConfigured', AI_SETTINGS_SOURCES.windowed, {
        value: observed
          ? (translationConfigured ? AI_SETTINGS_VALUE.CONFIGURED : AI_SETTINGS_VALUE.UNCONFIGURED)
          : AI_SETTINGS_VALUE.NOT_CHECKED
      }),
    translationPair: settingsRow('translationPair', 'settings.row.translationPair',
      AI_SETTINGS_SOURCES.windowed, translationPair
        ? { pair: translationPair }
        : { value: observed ? AI_SETTINGS_VALUE.NO_PAIR : AI_SETTINGS_VALUE.NOT_CHECKED }),
    translationStatus: settingsRow('translationStatus', 'settings.row.translationStatus',
      AI_SETTINGS_SOURCES.windowed, observed && translationConfigured
        ? { statusToken: boundedToken(translation.status, AI_SETTINGS_TRANSLATION_TOKENS) }
        : {
            value: observed
              ? AI_SETTINGS_VALUE.UNCONFIGURED
              : AI_SETTINGS_VALUE.NOT_CHECKED
          }),
    // The shipped whole-file state publishes no request token, so the client
    // cannot separate "the host published no whole-file route" from "it has
    // not been asked yet"; the same conservative rule the readiness panel
    // uses applies — only a positive publication is reported.
    fullfileAvailable: settingsRow('fullfileAvailable', 'settings.row.fullfileAvailable',
      AI_SETTINGS_SOURCES.fullfile, fullfile && fullfile.available === true
        ? { value: AI_SETTINGS_VALUE.AVAILABLE }
        : { value: AI_SETTINGS_VALUE.NOT_PUBLISHED })
  };

  return Object.freeze({
    observed,
    sources: AI_SETTINGS_SOURCES,
    rows: Object.freeze(AI_SETTINGS_ROWS.map(([key, labelKey]) => {
      const row = byKey[key];
      return row && row.key === key ? row : settingsRow(key, labelKey,
        AI_SETTINGS_SOURCES.windowed, { value: AI_SETTINGS_VALUE.UNKNOWN });
    }))
  });
}

// ---------------------------------------------------------------------------
// UI LANGUAGE CATALOG (ai.languages) — BOUNDED en/tr/de, FULL STRING MAP
//
// The frozen legacy feature (installed_languages.py / language_codes.py) is an
// installed-language CATALOG that drives the UI language. The browser port has
// no installed packs, so the catalog here is BOUNDED and FULL instead: the
// three shipped languages en/tr/de, and EVERY visible label of the shipped UI
// in ALL THREE maps. There is no partial map and no fake fallback: a missing
// entry degrades to the English shipped label (honest English-only, stated in
// the tests), never to an invented or half-translated string.
//
// NO AUTODETECTION: the browser's language list is never read here. The initial
// language is 'en' (the shipped label language) and it changes ONLY through
// an explicit owner selection (setUiLanguage), which is SESSION-ONLY: the
// choice lives in this module's in-memory state, never in a file, a storage
// API or a HOME path.
// ---------------------------------------------------------------------------

/** The shipped label maps. Keys are stable identifiers; values are the exact
 * strings the UI ships in that language. `{placeholder}` tokens are replaced
 * by translateWithParams. */
const LANGUAGE_STRINGS = {
  en: {
    'doc.title': 'TIHULU Portable — Media Player Prototype',
    
    'nav.aria': 'Primary navigation',
    'nav.media': 'Media',
    'nav.tv': 'TV',
    'nav.radio': 'Radio',
    'action.openFile': 'Open File',
    'action.openFile.aria': 'Open media file',
    'action.openConfigured': 'Open Configured Media',
    'action.openConfigured.aria': 'Open configured media',
    'internet.panel.aria': 'Internet source controls',
    'internet.label': 'Internet source (IPTV / Web TV / Internet radio)',
    'internet.url.aria': 'Internet media URL (http or https)',
    'internet.url.placeholder': 'Paste an http or https stream URL',
    'internet.add': 'Add Internet Source',
    'internet.add.aria': 'Load the typed Internet source (http/https) through the media player',
    'internet.status.loaded': 'Internet source loaded paused: {host} — session source {n} of {max} (press Play)',
    'internet.error.not_a_string': 'The Internet source must be typed as text',
    'internet.error.empty': 'Type an http or https URL first',
    'internet.error.invalid_url': 'That is not a valid URL',
    'internet.error.url_too_long': 'That URL is too long (max 2048 characters)',
    'internet.error.bad_scheme': 'Only http and https URLs are allowed (no javascript:, data: or file:)',
    'internet.error.credentials': 'A URL with a username or password is refused',
    'internet.error.no_host': 'That URL has no host',
    'internet.error.bad_host': 'That URL host is not a usable public name',
    'internet.error.host_too_long': 'That host is too long (max 253 characters)',
    'internet.error.private_host': 'Private, loopback and local-network hosts are refused',
    'internet.error.bad_port': 'That URL port is outside 1-65535',
    'internet.error.path_too_long': 'That URL path is too long (max 1024 characters)',
    'internet.error.refused': 'That Internet source was refused',
    'internet.list.aria': 'Session Internet sources',
    'internet.list.empty': 'No Internet source in this session yet',
    'internet.remove.aria': 'Remove this Internet source from the session list',
    'internet.notice': 'Session-only: an added source is never stored, and no station catalog is downloaded; loading never starts playback.',
    'surface.panel.aria': 'Surface mode',
    'surface.mode.normal': 'Normal',
    'surface.mode.normal.aria': 'Normal layout',
    'surface.mode.theater': 'Theater',
    'surface.mode.theater.aria': 'Theater layout (larger video surface)',
    'surface.mode.split': 'Split',
    'surface.mode.split.aria': 'Split layout (video beside the caption controls)',
    'surface.notice': 'Session-only: one window — no new window, no popup and no browser fullscreen request; changing the mode never restarts playback.',
    'language.label': 'Language',
    'language.option.en': 'English',
    'language.option.tr': 'Türkçe',
    'language.option.de': 'Deutsch',
    'region.media': 'Media playback',
    'video.aria': 'Video player',
    'empty.title': 'No media loaded',
    'empty.hint.pre': 'Select ',
    'empty.hint.post': ' to choose a local media file',
    'error.retry': 'Try Another File',
    'transport.aria': 'Playback controls',
    'transport.rewind.aria': 'Rewind 10 seconds',
    'transport.play.aria': 'Play',
    'transport.pause.aria': 'Pause',
    'transport.stop.aria': 'Stop',
    'transport.forward.aria': 'Forward 10 seconds',
    'transport.time.aria': 'Media time',
    'transport.seek.aria': 'Seek position',
    'audio.aria': 'Audio controls',
    'audio.mute': 'Mute',
    'audio.mute.aria': 'Mute audio',
    'audio.mute.aria.zero': 'Mute audio (volume is zero)',
    'audio.unmute': 'Unmute',
    'audio.unmute.aria': 'Unmute audio',
    'audio.volume': 'Volume',
    'audio.track.aria': 'Audio track',
    'audio.track.empty': 'No audio tracks',
    'audio.track.fallback': 'Audio {n}',
    'playlist.aria': 'Playlist',
    'playlist.title': 'Playlist',
    'playlist.previous': 'Previous',
    'playlist.previous.aria': 'Previous playlist item',
    'playlist.next': 'Next',
    'playlist.next.aria': 'Next playlist item',
    'playlist.clear': 'Clear',
    'playlist.clear.aria': 'Clear playlist',
    'playlist.items.aria': 'Queued media',
    'caption.aria': 'Caption controls',
    'caption.legend': 'Captions',
    'caption.toggle': 'Show captions',
    'caption.track.aria': 'Caption track',
    'caption.track.empty': 'No captions available',
    'caption.load': 'Load Subtitles',
    'caption.load.aria': 'Load subtitle file',
    'caption.options': 'Caption Options',
    'caption.track.fallback': 'Track {n}',
    'asr.start': 'Start Captions',
    'asr.start.aria': 'Start captions analysis',
    'asr.stop': 'Stop Captions',
    'fullfile.start': 'Full-file SRT',
    'fullfile.start.aria': 'Start full-file captions pre-pass',
    'fullfile.cancel': 'Cancel',
    'export.label': 'Export SRT',
    'export.aria': 'Export captions as an SRT file',
    'export.empty': 'No captions to export',
    'export.failed': 'Export failed',
    'export.done': 'Exported {count} captions as .srt',
    'export.title.ready': 'Download the whole-file captions as .srt',
    'translation.start': 'Start Translation',
    'translation.aria': 'Start translation',
    'translation.btn.start': 'Start {pair}',
    'translation.btn.stop': 'Stop {pair}',
    'status.aria': 'Playback status',
    'status.buffering': 'Buffering…',
    'status.backend.browser': 'Backend: browser (native formats only)',
    'status.backend.disconnected': 'Backend: browser (native formats only) — Rust core not connected',
    'status.backend.connected': 'Rust core connected; media:{mode}; {asr}',
    'status.asr.short.unavailable': 'ASR:unavailable',
    'status.asr.short.enabled': 'ASR:enabled',
    'status.asr.short.available': 'ASR:available',
    'status.asr.short.checking': 'ASR:checking…',
    'status.analysis.initial': 'Analysis: unsupported (backend not connected)',
    'status.analysis.unsupported': 'Analysis: unsupported',
    'status.analysis.unavailable': 'Analysis: unavailable',
    'status.analysis.analyzing': 'Analysis: analyzing',
    'status.analysis.hold': 'Analysis: hold',
    'status.analysis.ready': 'Analysis: ready',
    'status.analysis.error': 'Analysis: error',
    'status.asr.ready': 'ASR: Ready',
    'status.asr.analyzing': 'ASR: Analyzing…',
    'status.asr.unavailable': 'ASR: Unavailable',
    'status.asr.error': 'ASR: Error: {error}',
    'status.asr.other': 'ASR: {status}',
    'status.unknown': 'Unknown',
    'status.fullfile.ready': 'Full-file: Ready',
    'status.fullfile.analyzing': 'Full-file: Analyzing…',
    'status.fullfile.cancelled': 'Full-file: Cancelled',
    'status.fullfile.error': 'Full-file: Error: {error}',
    'status.fullfile.other': 'Full-file: {status}',
    'status.translation.idle': 'Translation ({pair}): Ready',
    'status.translation.analyzing': 'Translation ({pair}): Translating…',
    'status.translation.error': 'Translation ({pair}): Error: {error}',
    'status.translation.other': 'Translation ({pair}): {status}',
    'playback.stopped': 'Stopped',
    'playback.playing': 'Playing',
    'playback.paused': 'Paused',
    'playback.error': 'Error',
    'playback.empty': 'Empty',
    'error.unknown': 'Unknown error',
    'error.playback': 'Playback error',
    'error.aborted': 'Playback aborted',
    'error.network': 'Network error',
    'error.decode': 'Decoding error — format may not be supported',
    'error.unsupported': 'Format not supported by browser',
    'error.blocked': 'Playback blocked by browser (user gesture required)',
    'error.failed': 'Playback failed: {message}',
    'error.mode.invalid': 'Invalid mode: {mode}',
    'error.mode.unimplemented': 'Mode {mode} not implemented in this prototype',
    'subtitle.tooLarge': 'Subtitle file too large (max 4 MB)',
    'subtitle.reading': 'Reading {name}…',
    'subtitle.readFailed': 'Subtitle file could not be read',
    'subtitle.loaded': '{name}: {count} cues loaded',
    'subtitle.loadFailed': 'Subtitle file could not be loaded',
    'subtitle.unsupported': 'Only .srt and .vtt files are supported',
    'subtitle.empty': 'Subtitle file is empty',
    'subtitle.noCues': 'No valid subtitle cues found',
    'options.aria': 'Caption appearance options',
    'options.legend': 'Appearance',
    'options.badge': 'DEMO / PREVIEW',
    'options.notice': 'Preview only — does not affect processing settings',
    'options.size': 'Size',
    'options.color': 'Color',
    'options.backing': 'Backing',
    'options.position': 'Position',
    'options.backing.none': 'None',
    'options.backing.shadow': 'Text shadow',
    'options.backing.box': 'Semi-transparent box',
    'options.position.bottom': 'Bottom',
    'options.position.top': 'Top',
    'options.position.center': 'Center',
    'options.preview': 'Sample caption text',
    'options.size.aria': 'Caption font size percentage',
    'options.color.aria': 'Caption text color',
    'options.backing.aria': 'Caption background style',
    'options.position.aria': 'Caption vertical position',
    'options.preview.aria': 'Caption style preview',
    'options.sizeScale': 'Text size scale',
    'options.sizeScale.aria': 'Caption text size scale',
    'options.sizeScale.small': 'Small',
    'options.sizeScale.default': 'Default',
    'options.sizeScale.large': 'Large',
    'options.sizeScale.xlarge': 'Extra large',
    'options.weight': 'Weight',
    'options.weight.aria': 'Caption text weight',
    'options.weight.normal': 'Regular',
    'options.weight.bold': 'Bold',
    'options.maxWidth': 'Max width',
    'options.maxWidth.aria': 'Caption maximum text width percentage',
    'options.lineSpacing': 'Line spacing',
    'options.lineSpacing.aria': 'Caption line spacing',
    'options.lineSpacing.normal': 'Standard',
    'options.lineSpacing.relaxed': 'Relaxed',
    'options.lineSpacing.loose': 'Loose',
    'tv.title': 'TV Mode',
    'tv.notice': 'TV backend (DVB/SDR) is not implemented in this prototype.',
    'radio.title': 'Radio Mode',
    'radio.notice': 'Radio backend (FM/DAB+) is not implemented in this prototype.',
    'device.limitation': 'This capability requires platform-specific hardware integration and is not available in the browser-based UX prototype.',
    'footer.version': 'TIHULU Portable — UX Prototype v0.3.0-alpha.1',
    'footer.notice': 'Optional configured-media ASR and offline translation require explicitly configured workers — TV, Radio and native codecs: not implemented in this prototype',
    'settings.panel.aria': 'Settings (read-only)',
    'settings.title': 'Settings — read-only view',
    'settings.readonly.badge': 'READ ONLY',
    'settings.section.effective': 'Effective analysis and translation configuration',
    'settings.section.changes': 'Change surface — UI preferences only',
    'settings.section.locked': 'Not available on this surface (locked)',
    'settings.rows.aria': 'Effective configuration rows',
    'settings.change.rows.aria': 'Mutable UI preference rows',
    'settings.locked.rows.aria': 'Locked setting rows',
    'settings.notice': 'Read-only: every value above is read from the existing host endpoints through the same client as the caption readiness panel. This panel issues no request of its own, adds no route and stores nothing.',
    // The codec capability report (media.codecs): the answers come ONLY from
    // the shipped media element's own canPlayType over a fixed bounded list.
    'codecs.panel.aria': 'Format support report',
    'codecs.heading': 'Format support',
    'codecs.rows.aria': 'Format support rows',
    'codecs.note': 'Answers come from this browser\'s own media element (canPlayType) over a fixed, bounded list of well-known container/codec pairs: can is a probably answer, maybe is a maybe answer and cannot is an empty answer. They are advisory — no file is opened, probed or converted here, and playback is never guaranteed.',
    'codecs.empty': 'No media element is available to answer the format query.',
    'codecs.can': 'can',
    'codecs.maybe': 'maybe',
    'codecs.cannot': 'cannot',
    'codecs.unknown': 'not answered',
    'codecs.recheck': 'Recheck',
    'codecs.recheck.aria': 'Recheck the format support answers',
    // The hardware inventory report (tv.hardware.panel): live rows come from
    // the EXISTING readiness publications; absent hardware is a FIXED honest
    // statement, never a fabricated detection.
    'hardware.panel.aria': 'Hardware inventory',
    'hardware.heading': 'Hardware',
    'hardware.rows.aria': 'Hardware rows',
    'hardware.notice': 'Every live row is read from the existing local host endpoints; no tuner, receiver or accelerator is detected here, detected hardware is never used as a backend, and nothing on this panel starts, installs or configures anything.',
    'hardware.empty': 'Not checked yet — the hardware view fills from the readiness re-check.',
    'hardware.whisper': 'whisper-cpp runtime',
    'hardware.argos': 'Argos translation',
    'hardware.tuner': 'TV tuner (DVB-T2)',
    'hardware.tuner.state': 'not implemented in this prototype',
    'hardware.radio': 'Radio receiver (DAB/FM)',
    'hardware.radio.state': 'not implemented in this prototype',
    'hardware.accelerator': 'Accelerator (GPU/NPU)',
    'hardware.accelerator.state': 'none detected here',
    'settings.row.asrEnabled': 'ASR captions enabled',
    'settings.row.asrAvailable': 'ASR runtime available',
    'settings.row.asrStatus': 'ASR status',
    'settings.row.translationConfigured': 'Translation configured',
    'settings.row.translationPair': 'Translation pair',
    'settings.row.translationStatus': 'Translation status',
    'settings.row.fullfileAvailable': 'Whole-file pre-pass published',
    'settings.value.notChecked': 'not checked yet',
    'settings.value.unknown': 'unknown — not observed',
    'settings.value.enabled': 'enabled',
    'settings.value.disabled': 'disabled',
    'settings.value.available': 'available',
    'settings.value.unavailable': 'unavailable',
    'settings.value.configured': 'configured',
    'settings.value.unconfigured': 'unconfigured',
    'settings.value.notPublished': 'not published (not observed)',
    'settings.value.noPair': 'no pair configured',
    'settings.value.rawStatus': '{status} (host token)',
    'settings.change.language': 'Interface language',
    'settings.change.language.location': 'existing control — header Language selector',
    'settings.change.appearance': 'Caption appearance and reading comfort',
    'settings.change.appearance.location': 'existing control — Caption Options panel',
    'settings.change.volume': 'Volume and mute',
    'settings.change.volume.location': 'existing control — audio controls',
    'settings.change.playlist': 'Playlist queue (session)',
    'settings.change.playlist.location': 'existing control — Playlist panel',
    'settings.change.notice': 'These are the only mutable settings on this surface: UI preferences, session-only. They never change the analysis or translation configuration above.',
    'settings.locked.channels': 'Channels and station lists',
    'settings.locked.models': 'Models, companion paths and credentials',
    'settings.locked.device': 'Host analysis device and worker flags',
    'settings.locked.reason': 'locked — not available on this surface',
    'settings.locked.deviceReason': 'host CLI flags only — no endpoint publishes them',
    'settings.locked.notice': 'This surface has no password, token or path field, and it adds no route.',
    // The hardware readiness surface (tv.hardware.panel): a read-only mirror
    // of what the EXISTING host endpoints publish about hardware/backend
    // readiness. No detection, no inference, no RF access, no download.
  },
  tr: {
    'doc.title': 'TIHULU Portable — Medya Oynatıcı Prototipi',
    
    'nav.aria': 'Birincil gezinme',
    'nav.media': 'Medya',
    'nav.tv': 'TV',
    'nav.radio': 'Radyo',
    'action.openFile': 'Dosya Aç',
    'action.openFile.aria': 'Medya dosyası aç',
    'action.openConfigured': 'Yapılandırılmış Medyayı Aç',
    'action.openConfigured.aria': 'Yapılandırılmış medyayı aç',
    'internet.panel.aria': 'İnternet kaynağı denetimleri',
    'internet.label': 'İnternet kaynağı (IPTV / Web TV / İnternet radyosu)',
    'internet.url.aria': 'İnternet medya URL\'si (http veya https)',
    'internet.url.placeholder': 'Bir http veya https akış URL\'si yapıştırın',
    'internet.add': 'İnternet Kaynağı Ekle',
    'internet.add.aria': 'Yazılan internet kaynağını (http/https) medya oynatıcıya yükle',
    'internet.status.loaded': 'İnternet kaynağı duraklatılmış yüklendi: {host} — oturum kaynağı {n}/{max} (Oynat\'a basın)',
    'internet.error.not_a_string': 'İnternet kaynağı metin olarak yazılmalıdır',
    'internet.error.empty': 'Önce bir http veya https URL\'si yazın',
    'internet.error.invalid_url': 'Bu geçerli bir URL değil',
    'internet.error.url_too_long': 'Bu URL çok uzun (en fazla 2048 karakter)',
    'internet.error.bad_scheme': 'Yalnızca http ve https URL\'lerine izin verilir (javascript:, data: veya file: değil)',
    'internet.error.credentials': 'Kullanıcı adı veya parola içeren URL reddedilir',
    'internet.error.no_host': 'Bu URL\'nin sunucusu yok',
    'internet.error.bad_host': 'Bu URL sunucusu kullanılabilir bir genel ad değil',
    'internet.error.host_too_long': 'Bu sunucu adı çok uzun (en fazla 253 karakter)',
    'internet.error.private_host': 'Özel, geri dönüş ve yerel ağ sunucuları reddedilir',
    'internet.error.bad_port': 'Bu URL bağlantı noktası 1-65535 aralığının dışında',
    'internet.error.path_too_long': 'Bu URL yolu çok uzun (en fazla 1024 karakter)',
    'internet.error.refused': 'Bu internet kaynağı reddedildi',
    'internet.list.aria': 'Oturum internet kaynakları',
    'internet.list.empty': 'Bu oturumda henüz internet kaynağı yok',
    'internet.remove.aria': 'Bu internet kaynağını oturum listesinden kaldır',
    'internet.notice': 'Yalnızca oturum: eklenen kaynak asla saklanmaz ve hiçbir istasyon kataloğu indirilmez; yükleme oynatmayı asla başlatmaz.',
    'surface.panel.aria': 'Yüzey modu',
    'surface.mode.normal': 'Standart',
    'surface.mode.normal.aria': 'Standart yerleşim',
    'surface.mode.theater': 'Sinema',
    'surface.mode.theater.aria': 'Sinema yerleşimi (daha büyük video yüzeyi)',
    'surface.mode.split': 'Bölünmüş',
    'surface.mode.split.aria': 'Bölünmüş yerleşim (video, altyazı denetimlerinin yanında)',
    'surface.notice': 'Yalnızca oturum: tek pencere — yeni pencere, açılır pencere veya tarayıcı tam ekran isteği yok; modu değiştirmek oynatmayı hiçbir zaman yeniden başlatmaz.',
    'language.label': 'Dil',
    'language.option.en': 'English',
    'language.option.tr': 'Türkçe',
    'language.option.de': 'Deutsch',
    'region.media': 'Medya oynatma',
    'video.aria': 'Video oynatıcı',
    'empty.title': 'Yüklenen medya yok',
    'empty.hint.pre': 'Yerel bir medya dosyası seçmek için ',
    'empty.hint.post': ' düğmesine tıklayın',
    'error.retry': 'Başka Bir Dosya Dene',
    'transport.aria': 'Oynatma denetimleri',
    'transport.rewind.aria': '10 saniye geri sar',
    'transport.play.aria': 'Oynat',
    'transport.pause.aria': 'Duraklat',
    'transport.stop.aria': 'Durdur',
    'transport.forward.aria': '10 saniye ileri sar',
    'transport.time.aria': 'Medya zamanı',
    'transport.seek.aria': 'Konum bul',
    'audio.aria': 'Ses denetimleri',
    'audio.mute': 'Sesi Kapat',
    'audio.mute.aria': 'Sesi kapat',
    'audio.mute.aria.zero': 'Sesi kapat (ses seviyesi sıfır)',
    'audio.unmute': 'Sesi Aç',
    'audio.unmute.aria': 'Sesi aç',
    'audio.volume': 'Ses',
    'audio.track.aria': 'Ses parçası',
    'audio.track.empty': 'Ses parçası yok',
    'audio.track.fallback': 'Ses {n}',
    'playlist.aria': 'Oynatma listesi',
    'playlist.title': 'Oynatma Listesi',
    'playlist.previous': 'Önceki',
    'playlist.previous.aria': 'Önceki liste öğesi',
    'playlist.next': 'Sonraki',
    'playlist.next.aria': 'Sonraki liste öğesi',
    'playlist.clear': 'Temizle',
    'playlist.clear.aria': 'Listeyi temizle',
    'playlist.items.aria': 'Kuyruğa alınan medya',
    'caption.aria': 'Altyazı denetimleri',
    'caption.legend': 'Altyazılar',
    'caption.toggle': 'Altyazıları göster',
    'caption.track.aria': 'Altyazı parçası',
    'caption.track.empty': 'Kullanılabilir altyazı yok',
    'caption.load': 'Altyazı Yükle',
    'caption.load.aria': 'Altyazı dosyası yükle',
    'caption.options': 'Altyazı Seçenekleri',
    'caption.track.fallback': 'Parça {n}',
    'asr.start': 'Altyazıları Başlat',
    'asr.start.aria': 'Altyazı analizini başlat',
    'asr.stop': 'Altyazıları Durdur',
    'fullfile.start': 'Tam Dosya SRT',
    'fullfile.start.aria': 'Tam dosya altyazı ön geçişini başlat',
    'fullfile.cancel': 'İptal',
    'export.label': 'SRT Dışa Aktar',
    'export.aria': 'Altyazıları SRT dosyası olarak dışa aktar',
    'export.empty': 'Dışa aktarılacak altyazı yok',
    'export.failed': 'Dışa aktarma başarısız',
    'export.done': '{count} altyazı .srt olarak dışa aktarıldı',
    'export.title.ready': 'Tam dosya altyazılarını .srt olarak indir',
    'translation.start': 'Çeviriyi Başlat',
    'translation.aria': 'Çeviriyi başlat',
    'translation.btn.start': '{pair} çevirisini başlat',
    'translation.btn.stop': '{pair} çevirisini durdur',
    'status.aria': 'Oynatma durumu',
    'status.buffering': 'Arabelleğe alınıyor…',
    'status.backend.browser': 'Arka uç: tarayıcı (yalnızca yerel biçimler)',
    'status.backend.disconnected': 'Arka uç: tarayıcı (yalnızca yerel biçimler) — Rust çekirdeği bağlı değil',
    'status.backend.connected': 'Rust çekirdeği bağlı; media:{mode}; {asr}',
    'status.asr.short.unavailable': 'ASR:unavailable',
    'status.asr.short.enabled': 'ASR:enabled',
    'status.asr.short.available': 'ASR:available',
    'status.asr.short.checking': 'ASR:checking…',
    'status.analysis.initial': 'Analiz: desteklenmiyor (arka uç bağlı değil)',
    'status.analysis.unsupported': 'Analiz: desteklenmiyor',
    'status.analysis.unavailable': 'Analiz: kullanılamıyor',
    'status.analysis.analyzing': 'Analiz: çözümleniyor',
    'status.analysis.hold': 'Analiz: bekletiliyor',
    'status.analysis.ready': 'Analiz: hazır',
    'status.analysis.error': 'Analiz: hata',
    'status.asr.ready': 'ASR: Hazır',
    'status.asr.analyzing': 'ASR: Çözümleniyor…',
    'status.asr.unavailable': 'ASR: Kullanılamıyor',
    'status.asr.error': 'ASR: Hata: {error}',
    'status.asr.other': 'ASR: {status}',
    'status.unknown': 'Bilinmeyen',
    'status.fullfile.ready': 'Tam dosya: Hazır',
    'status.fullfile.analyzing': 'Tam dosya: Çözümleniyor…',
    'status.fullfile.cancelled': 'Tam dosya: İptal edildi',
    'status.fullfile.error': 'Tam dosya: Hata: {error}',
    'status.fullfile.other': 'Tam dosya: {status}',
    'status.translation.idle': 'Çeviri ({pair}): Hazır',
    'status.translation.analyzing': 'Çeviri ({pair}): Çevriliyor…',
    'status.translation.error': 'Çeviri ({pair}): Hata: {error}',
    'status.translation.other': 'Çeviri ({pair}): {status}',
    'playback.stopped': 'Durduruldu',
    'playback.playing': 'Oynatılıyor',
    'playback.paused': 'Duraklatıldı',
    'playback.error': 'Hata',
    'playback.empty': 'Boş',
    'error.unknown': 'Bilinmeyen hata',
    'error.playback': 'Oynatma hatası',
    'error.aborted': 'Oynatma iptal edildi',
    'error.network': 'Ağ hatası',
    'error.decode': 'Kod çözme hatası — biçim desteklenmiyor olabilir',
    'error.unsupported': 'Biçim tarayıcı tarafından desteklenmiyor',
    'error.blocked': 'Oynatma tarayıcı tarafından engellendi (kullanıcı eylemi gerekli)',
    'error.failed': 'Oynatma başarısız: {message}',
    'error.mode.invalid': 'Geçersiz kip: {mode}',
    'error.mode.unimplemented': '{mode} kipi bu prototipte uygulanmadı',
    'subtitle.tooLarge': 'Altyazı dosyası çok büyük (en fazla 4 MB)',
    'subtitle.reading': '{name} okunuyor…',
    'subtitle.readFailed': 'Altyazı dosyası okunamadı',
    'subtitle.loaded': '{name}: {count} altyazı cue\'u yüklendi',
    'subtitle.loadFailed': 'Altyazı dosyası yüklenemedi',
    'subtitle.unsupported': 'Yalnızca .srt ve .vtt dosyaları desteklenir',
    'subtitle.empty': 'Altyazı dosyası boş',
    'subtitle.noCues': 'Geçerli altyazı cue\'u bulunamadı',
    'options.aria': 'Altyazı görünüm seçenekleri',
    'options.legend': 'Görünüm',
    'options.badge': 'DEMO / ÖNİZLEME',
    'options.notice': 'Yalnızca ön izleme — işleme ayarlarını etkilemez',
    'options.size': 'Boyut',
    'options.color': 'Renk',
    'options.backing': 'Zemin',
    'options.position': 'Konum',
    'options.backing.none': 'Yok',
    'options.backing.shadow': 'Metin gölgesi',
    'options.backing.box': 'Yarı saydam kutu',
    'options.position.bottom': 'Alt',
    'options.position.top': 'Üst',
    'options.position.center': 'Orta',
    'options.preview': 'Örnek altyazı metni',
    'options.size.aria': 'Altyazı yazı boyutu yüzdesi',
    'options.color.aria': 'Altyazı metin rengi',
    'options.backing.aria': 'Altyazı arka plan stili',
    'options.position.aria': 'Altyazı dikey konumu',
    'options.preview.aria': 'Altyazı stili ön izlemesi',
    'options.sizeScale': 'Metin boyut ölçeği',
    'options.sizeScale.aria': 'Altyazı metin boyut ölçeği',
    'options.sizeScale.small': 'Küçük',
    'options.sizeScale.default': 'Varsayılan',
    'options.sizeScale.large': 'Büyük',
    'options.sizeScale.xlarge': 'Çok büyük',
    'options.weight': 'Kalınlık',
    'options.weight.aria': 'Altyazı metin kalınlığı',
    'options.weight.normal': 'Düz',
    'options.weight.bold': 'Kalın',
    'options.maxWidth': 'Maksimum genişlik',
    'options.maxWidth.aria': 'Altyazı metin maksimum genişlik yüzdesi',
    'options.lineSpacing': 'Satır aralığı',
    'options.lineSpacing.aria': 'Altyazı satır aralığı',
    'options.lineSpacing.normal': 'Normal',
    'options.lineSpacing.relaxed': 'Rahat',
    'options.lineSpacing.loose': 'Gevşek',
    'tv.title': 'TV Kipi',
    'tv.notice': 'TV arka ucu (DVB/SDR) bu prototipte uygulanmadı.',
    'radio.title': 'Radyo Kipi',
    'radio.notice': 'Radyo arka ucu (FM/DAB+) bu prototipte uygulanmadı.',
    'device.limitation': 'Bu yetenek platforma özgü donanım tümleştirmesi gerektirir ve tarayıcı tabanlı UX prototipinde kullanılamaz.',
    'footer.version': 'TIHULU Portable — UX Prototipi v0.3.0-alpha.1',
    'footer.notice': 'İsteğe bağlı yapılandırılmış medya ASR ve çevrimdışı çeviri, açıkça yapılandırılmış çalışanlar gerektirir — TV, Radyo ve yerel codec\'ler: bu prototipte uygulanmadı',
    'settings.panel.aria': 'Ayarlar (salt okunur)',
    'settings.title': 'Ayarlar — salt okunur görünüm',
    'settings.readonly.badge': 'SALT OKUNUR',
    'settings.section.effective': 'Geçerli analiz ve çeviri yapılandırması',
    'settings.section.changes': 'Değiştirme alanı — yalnızca arayüz tercihleri',
    'settings.section.locked': 'Bu yüzeyde kullanılamaz (kilitli)',
    'settings.rows.aria': 'Geçerli yapılandırma satırları',
    'settings.change.rows.aria': 'Değiştirilebilir arayüz tercihi satırları',
    'settings.locked.rows.aria': 'Kilitli ayar satırları',
    'settings.notice': 'Salt okunur: yukarıdaki her değer, altyazı hazırlık paneliyle AYNI istemci üzerinden var olan sunucu uç noktalarından okunur. Bu panel kendi başına hiçbir istek yapmaz, hiçbir yol eklemez ve hiçbir şey saklamaz.',
    'codecs.panel.aria': 'Biçim desteği raporu',
    'codecs.heading': 'Biçim desteği',
    'codecs.rows.aria': 'Biçim desteği satırları',
    'codecs.note': 'Yanıtlar sabit ve sınırlı bir kap/kodek çifti listesi için bu tarayıcının kendi medya öğesinden (canPlayType) gelir: can bir probably yanıtı, maybe bir maybe yanıtı, cannot boş bir yanıttır. Bunlar yalnızca bilgilendirmedir — burada hiçbir dosya açılmaz, yoklanmaz veya dönüştürülmez ve oynatma asla garanti edilmez.',
    'codecs.empty': 'Biçim sorgusunu yanıtlayacak bir medya öğesi yok.',
    'codecs.can': 'oynatabilir',
    'codecs.maybe': 'belki',
    'codecs.cannot': 'oynatamaz',
    'codecs.unknown': 'yanıtlanmadı',
    'codecs.recheck': 'Yeniden kontrol',
    'codecs.recheck.aria': 'Biçim desteği yanıtlarını yeniden kontrol et',
    'hardware.panel.aria': 'Donanım envanteri',
    'hardware.heading': 'Donanım',
    'hardware.rows.aria': 'Donanım satırları',
    'hardware.notice': 'Canlı her satır, var olan yerel sunucu uç noktalarından okunur; burada hiçbir tuner, alıcı veya hızlandırıcı algılanmaz, algılanan donanım hiçbir zaman backend olarak kullanılmaz ve bu panel hiçbir şeyi başlatmaz, kurmaz veya yapılandırmaz.',
    'hardware.empty': 'Henüz kontrol edilmedi — donanım görünümü hazırlık yeniden kontrolünden dolar.',
    'hardware.whisper': 'whisper-cpp çalışma zamanı',
    'hardware.argos': 'Argos çevirisi',
    'hardware.tuner': 'TV tuner kartı (DVB-T2)',
    'hardware.tuner.state': 'bu prototipte uygulanmadı',
    'hardware.radio': 'Radyo alıcısı (DAB/FM)',
    'hardware.radio.state': 'bu prototipte uygulanmadı',
    'hardware.accelerator': 'Hızlandırıcı (GPU/NPU)',
    'hardware.accelerator.state': 'burada algılanmadı',
    'settings.row.asrEnabled': 'ASR altyazıları etkin',
    'settings.row.asrAvailable': 'ASR çalışma zamanı kullanılabilir',
    'settings.row.asrStatus': 'ASR durumu',
    'settings.row.translationConfigured': 'Çeviri yapılandırıldı',
    'settings.row.translationPair': 'Çeviri çifti',
    'settings.row.translationStatus': 'Çeviri durumu',
    'settings.row.fullfileAvailable': 'Tam dosya ön geçişi yayımlandı',
    'settings.value.notChecked': 'henüz denetlenmedi',
    'settings.value.unknown': 'bilinmiyor — gözlemlenmedi',
    'settings.value.enabled': 'etkin',
    'settings.value.disabled': 'devre dışı',
    'settings.value.available': 'kullanılabilir',
    'settings.value.unavailable': 'kullanılamaz',
    'settings.value.configured': 'yapılandırıldı',
    'settings.value.unconfigured': 'yapılandırılmadı',
    'settings.value.notPublished': 'yayımlanmadı (gözlemlenmedi)',
    'settings.value.noPair': 'yapılandırılmış çift yok',
    'settings.value.rawStatus': '{status} (sunucu belirteci)',
    'settings.change.language': 'Arayüz dili',
    'settings.change.language.location': 'var olan denetim — üst bilgi Dil seçici',
    'settings.change.appearance': 'Altyazı görünümü ve okuma konforu',
    'settings.change.appearance.location': 'var olan denetim — Altyazı Seçenekleri paneli',
    'settings.change.volume': 'Ses düzeyi ve sessiz',
    'settings.change.volume.location': 'var olan denetim — ses denetimleri',
    'settings.change.playlist': 'Oynatma kuyruğu (oturum)',
    'settings.change.playlist.location': 'var olan denetim — Oynatma listesi paneli',
    'settings.change.notice': 'Bu yüzeydeki tek değiştirilebilir ayarlar bunlardır: yalnızca arayüz tercihleri, oturuma özgüdür. Yukarıdaki analiz veya çeviri yapılandırmasını hiçbir zaman değiştirmez.',
    'settings.locked.channels': 'Kanallar ve istasyon listeleri',
    'settings.locked.models': 'Modeller, eşlik yolları ve kimlik bilgileri',
    'settings.locked.device': 'Sunucu analiz aygıtı ve çalışan bayrakları',
    'settings.locked.reason': 'kilitli — bu yüzeyde kullanılamaz',
    'settings.locked.deviceReason': 'yalnızca sunucu CLI bayrakları — hiçbir uç nokta bunları yayımlamaz',
    'settings.locked.notice': 'Bu yüzeyde parola, belirteç veya yol alanı yoktur ve hiçbir yol eklenmez.',
    // Donanım hazırlığı yüzeyi (tv.hardware.panel): mevcut uç noktaların
    // yayınladıklarının salt-okunur aynası. Algılama, çıkarım, RF erişimi ve
    // indirme YOK.
  },
  de: {
    'doc.title': 'TIHULU Portable — Mediaplayer-Prototyp',
    
    'nav.aria': 'Primäre Navigation',
    'nav.media': 'Medien',
    'nav.tv': 'TV',
    'nav.radio': 'Radio',
    'action.openFile': 'Datei öffnen',
    'action.openFile.aria': 'Mediendatei öffnen',
    'action.openConfigured': 'Konfigurierte Medien öffnen',
    'action.openConfigured.aria': 'Konfigurierte Medien öffnen',
    'internet.panel.aria': 'Internetquelle-Bedienelemente',
    'internet.label': 'Internetquelle (IPTV / Web-TV / Internetradio)',
    'internet.url.aria': 'Internet-Medien-URL (http oder https)',
    'internet.url.placeholder': 'Eine http- oder https-Stream-URL einfügen',
    'internet.add': 'Internetquelle hinzufügen',
    'internet.add.aria': 'Die eingegebene Internetquelle (http/https) in den Medienplayer laden',
    'internet.status.loaded': 'Internetquelle pausiert geladen: {host} — Sitzungsquelle {n} von {max} (Wiedergabe drücken)',
    'internet.error.not_a_string': 'Die Internetquelle muss als Text eingegeben werden',
    'internet.error.empty': 'Zuerst eine http- oder https-URL eingeben',
    'internet.error.invalid_url': 'Das ist keine gültige URL',
    'internet.error.url_too_long': 'Diese URL ist zu lang (maximal 2048 Zeichen)',
    'internet.error.bad_scheme': 'Nur http- und https-URLs sind erlaubt (kein javascript:, data: oder file:)',
    'internet.error.credentials': 'Eine URL mit Benutzername oder Passwort wird abgelehnt',
    'internet.error.no_host': 'Diese URL hat keinen Host',
    'internet.error.bad_host': 'Der Host dieser URL ist kein verwendbarer öffentlicher Name',
    'internet.error.host_too_long': 'Dieser Host ist zu lang (maximal 253 Zeichen)',
    'internet.error.private_host': 'Private, Loopback- und lokale Netzwerk-Hosts werden abgelehnt',
    'internet.error.bad_port': 'Der Port dieser URL liegt außerhalb von 1-65535',
    'internet.error.path_too_long': 'Der Pfad dieser URL ist zu lang (maximal 1024 Zeichen)',
    'internet.error.refused': 'Diese Internetquelle wurde abgelehnt',
    'internet.list.aria': 'Sitzungs-Internetquellen',
    'internet.list.empty': 'In dieser Sitzung noch keine Internetquelle',
    'internet.remove.aria': 'Diese Internetquelle aus der Sitzungsliste entfernen',
    'internet.notice': 'Nur Sitzung: eine hinzugefügte Quelle wird nie gespeichert und kein Senderkatalog wird heruntergeladen; Laden startet nie die Wiedergabe.',
    'surface.panel.aria': 'Oberflächenmodus',
    'surface.mode.normal': 'Standard',
    'surface.mode.normal.aria': 'Standard-Layout',
    'surface.mode.theater': 'Kino',
    'surface.mode.theater.aria': 'Kino-Layout (größere Videofläche)',
    'surface.mode.split': 'Geteilt',
    'surface.mode.split.aria': 'Geteiltes Layout (Video neben den Untertiteln)',
    'surface.notice': 'Nur diese Sitzung: ein Fenster — kein neues Fenster, kein Popup und keine Vollbild-Anfrage; ein Moduswechsel startet die Wiedergabe nie neu.',
    'language.label': 'Sprache',
    'language.option.en': 'English',
    'language.option.tr': 'Türkçe',
    'language.option.de': 'Deutsch',
    'region.media': 'Medienwiedergabe',
    'video.aria': 'Videoplayer',
    'empty.title': 'Keine Medien geladen',
    'empty.hint.pre': 'Wählen Sie ',
    'empty.hint.post': ', um eine lokale Mediendatei auszuwählen',
    'error.retry': 'Andere Datei versuchen',
    'transport.aria': 'Wiedergabesteuerung',
    'transport.rewind.aria': '10 Sekunden zurückspulen',
    'transport.play.aria': 'Wiedergabe',
    'transport.pause.aria': 'Pausieren',
    'transport.stop.aria': 'Stopp',
    'transport.forward.aria': '10 Sekunden vorspulen',
    'transport.time.aria': 'Medienzeit',
    'transport.seek.aria': 'Wiedergabeposition',
    'audio.aria': 'Audiosteuerung',
    'audio.mute': 'Stumm',
    'audio.mute.aria': 'Ton stumm schalten',
    'audio.mute.aria.zero': 'Ton stumm schalten (Lautstärke ist null)',
    'audio.unmute': 'Stummschaltung aufheben',
    'audio.unmute.aria': 'Stummschaltung aufheben',
    'audio.volume': 'Lautstärke',
    'audio.track.aria': 'Tonspur',
    'audio.track.empty': 'Keine Tonspuren',
    'audio.track.fallback': 'Ton {n}',
    'playlist.aria': 'Wiedergabeliste',
    'playlist.title': 'Wiedergabeliste',
    'playlist.previous': 'Zurück',
    'playlist.previous.aria': 'Vorheriger Wiedergabelisteneintrag',
    'playlist.next': 'Weiter',
    'playlist.next.aria': 'Nächster Wiedergabelisteneintrag',
    'playlist.clear': 'Leeren',
    'playlist.clear.aria': 'Wiedergabeliste leeren',
    'playlist.items.aria': 'Eingereihte Medien',
    'caption.aria': 'Untertitelsteuerung',
    'caption.legend': 'Untertitel',
    'caption.toggle': 'Untertitel anzeigen',
    'caption.track.aria': 'Untertitelspur',
    'caption.track.empty': 'Keine Untertitel verfügbar',
    'caption.load': 'Untertitel laden',
    'caption.load.aria': 'Untertiteldatei laden',
    'caption.options': 'Untertiteloptionen',
    'caption.track.fallback': 'Spur {n}',
    'asr.start': 'Untertitel starten',
    'asr.start.aria': 'Untertitelanalyse starten',
    'asr.stop': 'Untertitel stoppen',
    'fullfile.start': 'Gesamtdatei-SRT',
    'fullfile.start.aria': 'Gesamtdatei-Untertitel-Vorabdurchlauf starten',
    'fullfile.cancel': 'Abbrechen',
    'export.label': 'SRT exportieren',
    'export.aria': 'Untertitel als SRT-Datei exportieren',
    'export.empty': 'Keine Untertitel zum Export',
    'export.failed': 'Export fehlgeschlagen',
    'export.done': '{count} Untertitel als .srt exportiert',
    'export.title.ready': 'Gesamtdatei-Untertitel als .srt herunterladen',
    'translation.start': 'Übersetzung starten',
    'translation.aria': 'Übersetzung starten',
    'translation.btn.start': '{pair} übersetzen',
    'translation.btn.stop': '{pair} stoppen',
    'status.aria': 'Wiedergabestatus',
    'status.buffering': 'Wird gepuffert…',
    'status.backend.browser': 'Backend: Browser (nur native Formate)',
    'status.backend.disconnected': 'Backend: Browser (nur native Formate) — Rust-Kern nicht verbunden',
    'status.backend.connected': 'Rust-Kern verbunden; media:{mode}; {asr}',
    'status.asr.short.unavailable': 'ASR:unavailable',
    'status.asr.short.enabled': 'ASR:enabled',
    'status.asr.short.available': 'ASR:available',
    'status.asr.short.checking': 'ASR:checking…',
    'status.analysis.initial': 'Analyse: nicht unterstützt (Backend nicht verbunden)',
    'status.analysis.unsupported': 'Analyse: nicht unterstützt',
    'status.analysis.unavailable': 'Analyse: nicht verfügbar',
    'status.analysis.analyzing': 'Analyse: läuft',
    'status.analysis.hold': 'Analyse: angehalten',
    'status.analysis.ready': 'Analyse: bereit',
    'status.analysis.error': 'Analyse: Fehler',
    'status.asr.ready': 'ASR: Bereit',
    'status.asr.analyzing': 'ASR: Läuft…',
    'status.asr.unavailable': 'ASR: Nicht verfügbar',
    'status.asr.error': 'ASR: Fehler: {error}',
    'status.asr.other': 'ASR: {status}',
    'status.unknown': 'Unbekannt',
    'status.fullfile.ready': 'Gesamtdatei: Bereit',
    'status.fullfile.analyzing': 'Gesamtdatei: Läuft…',
    'status.fullfile.cancelled': 'Gesamtdatei: Abgebrochen',
    'status.fullfile.error': 'Gesamtdatei: Fehler: {error}',
    'status.fullfile.other': 'Gesamtdatei: {status}',
    'status.translation.idle': 'Übersetzung ({pair}): Bereit',
    'status.translation.analyzing': 'Übersetzung ({pair}): Übersetzen…',
    'status.translation.error': 'Übersetzung ({pair}): Fehler: {error}',
    'status.translation.other': 'Übersetzung ({pair}): {status}',
    'playback.stopped': 'Gestoppt',
    'playback.playing': 'Wiedergabe',
    'playback.paused': 'Pausiert',
    'playback.error': 'Fehler',
    'playback.empty': 'Leer',
    'error.unknown': 'Unbekannter Fehler',
    'error.playback': 'Wiedergabefehler',
    'error.aborted': 'Wiedergabe abgebrochen',
    'error.network': 'Netzwerkfehler',
    'error.decode': 'Dekodierfehler — Format wird möglicherweise nicht unterstützt',
    'error.unsupported': 'Format wird vom Browser nicht unterstützt',
    'error.blocked': 'Wiedergabe vom Browser blockiert (Benutzeraktion erforderlich)',
    'error.failed': 'Wiedergabe fehlgeschlagen: {message}',
    'error.mode.invalid': 'Ungültiger Modus: {mode}',
    'error.mode.unimplemented': 'Modus {mode} ist in diesem Prototyp nicht implementiert',
    'subtitle.tooLarge': 'Untertiteldatei zu groß (maximal 4 MB)',
    'subtitle.reading': '{name} wird gelesen…',
    'subtitle.readFailed': 'Untertiteldatei konnte nicht gelesen werden',
    'subtitle.loaded': '{name}: {count} Cues geladen',
    'subtitle.loadFailed': 'Untertiteldatei konnte nicht geladen werden',
    'subtitle.unsupported': 'Es werden nur .srt- und .vtt-Dateien unterstützt',
    'subtitle.empty': 'Untertiteldatei ist leer',
    'subtitle.noCues': 'Keine gültigen Untertitel-Cues gefunden',
    'options.aria': 'Optionen zur Untertiteldarstellung',
    'options.legend': 'Darstellung',
    'options.badge': 'DEMO / VORSCHAU',
    'options.notice': 'Nur Vorschau — wirkt sich nicht auf die Verarbeitungseinstellungen aus',
    'options.size': 'Größe',
    'options.color': 'Farbe',
    'options.backing': 'Hintergrund',
    'options.position': 'Position',
    'options.backing.none': 'Keiner',
    'options.backing.shadow': 'Textschatten',
    'options.backing.box': 'Halbtransparente Box',
    'options.position.bottom': 'Unten',
    'options.position.top': 'Oben',
    'options.position.center': 'Mitte',
    'options.preview': 'Beispieltext für Untertitel',
    'options.size.aria': 'Prozentsatz der Untertitelschriftgröße',
    'options.color.aria': 'Untertiteltextfarbe',
    'options.backing.aria': 'Stil des Untertitelhintergrunds',
    'options.position.aria': 'Vertikale Position der Untertitel',
    'options.preview.aria': 'Vorschau des Untertitelstils',
    'options.sizeScale': 'Textgrößenstufe',
    'options.sizeScale.aria': 'Textgrößenstufe der Untertitel',
    'options.sizeScale.small': 'Klein',
    'options.sizeScale.default': 'Standard',
    'options.sizeScale.large': 'Groß',
    'options.sizeScale.xlarge': 'Extra groß',
    'options.weight': 'Schriftschnitt',
    'options.weight.aria': 'Schriftschnitt des Untertiteltextes',
    'options.weight.normal': 'Normal',
    'options.weight.bold': 'Fett',
    'options.maxWidth': 'Maximalbreite',
    'options.maxWidth.aria': 'Prozentsatz der maximalen Untertiteltextbreite',
    'options.lineSpacing': 'Zeilenabstand',
    'options.lineSpacing.aria': 'Zeilenabstand der Untertitel',
    'options.lineSpacing.normal': 'Normal',
    'options.lineSpacing.relaxed': 'Entspannt',
    'options.lineSpacing.loose': 'Weit',
    'tv.title': 'TV-Modus',
    'tv.notice': 'TV-Backend (DVB/SDR) ist in diesem Prototyp nicht implementiert.',
    'radio.title': 'Radiomodus',
    'radio.notice': 'Radio-Backend (FM/DAB+) ist in diesem Prototyp nicht implementiert.',
    'device.limitation': 'Diese Fähigkeit erfordert eine plattformspezifische Hardware-Integration und ist im browserbasierten UX-Prototyp nicht verfügbar.',
    'footer.version': 'TIHULU Portable — UX-Prototyp v0.3.0-alpha.1',
    'footer.notice': 'Optionale ASR und Offline-Übersetzung für konfigurierte Medien erfordern explizit konfigurierte Worker — TV, Radio und native Codecs: in diesem Prototyp nicht implementiert',
    'settings.panel.aria': 'Einstellungen (nur lesend)',
    'settings.title': 'Einstellungen — nur lesende Ansicht',
    'settings.readonly.badge': 'NUR LESEND',
    'settings.section.effective': 'Wirksame Analyse- und Übersetzungskonfiguration',
    'settings.section.changes': 'Änderungsfläche — nur Oberflächen-Einstellungen',
    'settings.section.locked': 'Auf dieser Fläche nicht verfügbar (gesperrt)',
    'settings.rows.aria': 'Zeilen der wirksamen Konfiguration',
    'settings.change.rows.aria': 'Zeilen der änderbaren Oberflächen-Einstellungen',
    'settings.locked.rows.aria': 'Zeilen der gesperrten Einstellungen',
    'settings.notice': 'Nur lesend: jeder Wert oben wird über denselben Client wie das Untertitel-Bereitschaftsfeld von den vorhandenen Host-Endpunkten gelesen. Dieses Feld stellt selbst keine Anfrage, fügt keine Route hinzu und speichert nichts.',
    'codecs.panel.aria': 'Formatunterstützungsbericht',
    'codecs.heading': 'Formatunterstützung',
    'codecs.rows.aria': 'Zeilen der Formatunterstützung',
    'codecs.note': 'Die Antworten stammen vom Media-Element dieses Browsers (canPlayType) über eine feste, begrenzte Liste bekannter Container/Codec-Paare: can ist eine probably-Antwort, maybe eine maybe-Antwort, cannot eine leere Antwort. Sie sind hinweisend — hier wird keine Datei geöffnet, geprüft oder konvertiert, und Wiedergabe wird nie zugesichert.',
    'codecs.empty': 'Es ist kein Medienelement verfügbar, um die Formatanfrage zu beantworten.',
    'codecs.can': 'kann',
    'codecs.maybe': 'vielleicht',
    'codecs.cannot': 'kann nicht',
    'codecs.unknown': 'unbeantwortet',
    'codecs.recheck': 'Erneut prüfen',
    'codecs.recheck.aria': 'Formatunterstützungs-Antworten erneut prüfen',
    'hardware.panel.aria': 'Hardware-Inventar',
    'hardware.heading': 'Hardware',
    'hardware.rows.aria': 'Hardware-Zeilen',
    'hardware.notice': 'Jede Live-Zeile wird von den vorhandenen lokalen Host-Endpunkten gelesen; hier werden kein Tuner, kein Empfänger und kein Beschleuniger erkannt, erkannte Hardware wird nie als Backend verwendet, und dieses Feld startet, installiert oder konfiguriert nichts.',
    'hardware.empty': 'Noch nicht geprüft — die Hardware-Ansicht füllt sich bei der Bereitschafts-Erneutprüfung.',
    'hardware.whisper': 'whisper-cpp-Laufzeit',
    'hardware.argos': 'Argos-Übersetzung',
    'hardware.tuner': 'TV-Tuner (DVB-T2)',
    'hardware.tuner.state': 'in diesem Prototyp nicht umgesetzt',
    'hardware.radio': 'Radio-Empfänger (DAB/FM)',
    'hardware.radio.state': 'in diesem Prototyp nicht umgesetzt',
    'hardware.accelerator': 'Beschleuniger (GPU/NPU)',
    'hardware.accelerator.state': 'hier nicht erkannt',
    'settings.row.asrEnabled': 'ASR-Untertitel aktiviert',
    'settings.row.asrAvailable': 'ASR-Laufzeit verfügbar',
    'settings.row.asrStatus': 'ASR-Status',
    'settings.row.translationConfigured': 'Übersetzung konfiguriert',
    'settings.row.translationPair': 'Übersetzungspaar',
    'settings.row.translationStatus': 'Übersetzungsstatus',
    'settings.row.fullfileAvailable': 'Gesamtdatei-Vorlauf veröffentlicht',
    'settings.value.notChecked': 'noch nicht geprüft',
    'settings.value.unknown': 'unbekannt — nicht beobachtet',
    'settings.value.enabled': 'aktiviert',
    'settings.value.disabled': 'deaktiviert',
    'settings.value.available': 'verfügbar',
    'settings.value.unavailable': 'nicht verfügbar',
    'settings.value.configured': 'konfiguriert',
    'settings.value.unconfigured': 'nicht konfiguriert',
    'settings.value.notPublished': 'nicht veröffentlicht (nicht beobachtet)',
    'settings.value.noPair': 'kein Paar konfiguriert',
    'settings.value.rawStatus': '{status} (Host-Token)',
    'settings.change.language': 'Oberflächensprache',
    'settings.change.language.location': 'vorhandenes Bedienelement — Sprachauswahl in der Kopfzeile',
    'settings.change.appearance': 'Untertitel-Darstellung und Lesekomfort',
    'settings.change.appearance.location': 'vorhandenes Bedienelement — Feld Untertitel-Optionen',
    'settings.change.volume': 'Lautstärke und Stummschaltung',
    'settings.change.volume.location': 'vorhandenes Bedienelement — Audio-Bedienelemente',
    'settings.change.playlist': 'Wiedergabeliste (Sitzung)',
    'settings.change.playlist.location': 'vorhandenes Bedienelement — Feld Wiedergabeliste',
    'settings.change.notice': 'Das sind die einzigen änderbaren Einstellungen dieser Fläche: Oberflächen-Einstellungen, nur für die Sitzung. Sie ändern nie die Analyse- oder Übersetzungskonfiguration oben.',
    'settings.locked.channels': 'Kanäle und Senderlisten',
    'settings.locked.models': 'Modelle, Begleiter-Pfade und Zugangsdaten',
    'settings.locked.device': 'Host-Analysegerät und Worker-Schalter',
    'settings.locked.reason': 'gesperrt — auf dieser Fläche nicht verfügbar',
    'settings.locked.deviceReason': 'nur Host-CLI-Schalter — kein Endpunkt veröffentlicht sie',
    'settings.locked.notice': 'Diese Fläche hat kein Passwort-, Token- oder Pfadfeld und fügt keine Route hinzu.',
    // Die Hardware-Bereitschaftsfläche (tv.hardware.panel): ein nur lesender
    // Spiegel dessen, was die vorhandenen Endpunkte bereits veröffentlichen.
    // Keine Erkennung, keine Inferenz, kein RF-Zugriff, kein Download.
  }
};

/** Read one catalog entry. Resolution order, all honest:
 *  1. the requested language's own entry (a shipped, complete map);
 *  2. the English shipped label (stated English-only fallback — a MISSING
 *     entry is never replaced by an invented or half-translated string);
 *  3. the key itself (a completely unknown key is visible as a key rather
 *     than silently rendered as empty).
 * An empty/whitespace entry counts as MISSING: an untranslated blank is
 * never a label. */
export function translate(key, language) {
  const lang = UI_LANGUAGE_CODES.includes(language) ? language : UiLanguage.EN;
  const strings = LANGUAGE_STRINGS[lang] || LANGUAGE_STRINGS[UiLanguage.EN];
  const own = Object.prototype.hasOwnProperty.call(strings, key) ? strings[key] : null;
  if (typeof own === 'string' && own.trim()) return own;
  const canonical = LANGUAGE_STRINGS[UiLanguage.EN][key];
  return typeof canonical === 'string' && canonical ? canonical : key;
}

/** translate() with `{placeholder}` substitution. A placeholder with no value
 * stays in place (never blanked): the caller sees the unresolved token
 * instead of a silently truncated label. */
export function translateWithParams(key, language, params) {
  const text = translate(key, language);
  if (!params || typeof params !== 'object') return text;
  return text.replace(/\{(\w+)\}/g, (match, name) => (
    Object.prototype.hasOwnProperty.call(params, name) ? String(params[name]) : match
  ));
}

/** Select the UI language. BOUNDED: only the three shipped codes are
 * accepted, an unknown code changes NOTHING (the current language stays)
 * and returns false. The choice is SESSION-ONLY (in-memory state): no file,
 * no storage API, no HOME path is written anywhere. */
export function setUiLanguage(language) {
  if (!UI_LANGUAGE_CODES.includes(language)) return false;
  state = {
    ...state,
    ui: {
      ...state.ui,
      language
    }
  };
  notify();
  return true;
}
