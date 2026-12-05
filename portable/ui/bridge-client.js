/**
 * Bridge Client — TIHULU Portable UI
 * Same-origin HTTP bridge to the loopback Rust backend (portable/host/server.py).
 * No dependencies, testable with stub fetch.
 *
 * HTTP contract (READ-ONLY; owned by the Rust/host reviewers):
 *   POST /api/command  body: {"command", "args"}   -> one JSON response line
 *   GET  /api/state                                      -> one JSON response line
 *   Host must be 127.0.0.1:<port>; requests carry X-Tihulu-Client: 1.
 *
 * Host-supported commands only: open, play, pause, resume, position, seek,
 * appearance, stop, state. Analysis-hold/wire commands (start_analysis,
 * stop_analysis, apply, ack) are NOT part of the host surface: ASR is not
 * implemented in this prototype and nothing here may fake it.
 *
 * Design contract:
 *   - One fetch at a time; commands are serialized through a bounded queue
 *     (MAX_QUEUE_SIZE) that rejects explicitly when it overflows.
 *   - Position updates are coalesced: at most one pending update for the
 *     current srcToken; intermediate samples are dropped, never queued.
 *   - stop() invalidates old work synchronously (queue rejection), aborts
 *     every owned in-flight fetch and awaits its settlement, then enqueues
 *     one ordered `stop` command that serializes after earlier work.
 *   - Every promise settles: no queue entry survives a stop, and an aborted
 *     or failed request rejects its own caller only.
 *   - Response validation: ok must be a boolean; request_id, when present,
 *     must be a decimal string (the host assigns it, a GET /api/state also
 *     consumes one, so it is never confused with a local counter); u64/i64
 *     counters are decimal strings; actions members are booleans.
 */

const BRIDGE_HEADER = 'X-Tihulu-Client';
const BRIDGE_HEADER_VALUE = '1';
const API_STATE_PATH = '/api/state';
const API_COMMAND_PATH = '/api/command';
const API_MEDIA_PATH = '/api/media';

const COMMANDS = {
  OPEN: 'open',
  PLAY: 'play',
  PAUSE: 'pause',
  RESUME: 'resume',
  POSITION: 'position',
  SEEK: 'seek',
  APPEARANCE: 'appearance',
  STOP: 'stop',
  STATE: 'state'
};

const BACKEND_STATES = {
  IDLE: 'idle',
  PLAYING: 'playing',
  USER_PAUSED: 'user_paused',
  ANALYSIS_HELD: 'analysis_held'
};

const MAX_QUEUE_SIZE = 32;
const POSITION_COALESCE_MS = 50;
const FETCH_TIMEOUT_MS = 5000;

const U64_MAX = (1n << 64n) - 1n;
const I64_MAX = (1n << 63n) - 1n;
const DECIMAL = /^[0-9]+$/;

// Fixed reserved opaque media id for host-configured media (u64::MAX).
// The browser-file counter is prevented from ever producing it, so a
// configured session and a file session can never share an identity.
const RESERVED_MEDIA_ID = '18446744073709551615';
const RESERVED_MEDIA_BIGINT = 18446744073709551615n;
const MEDIA_MAX = (1n << 64n) - 1n;
const MEDIA_URL_PATTERN = /^\/media\/[A-Za-z0-9_-]{16,}$/;

let mediaIdCounter = 0n;
function generateMediaId() {
  const next = mediaIdCounter + 1n;
  if (next >= RESERVED_MEDIA_BIGINT) {
    // Never reach the reserved identity: fail closed instead.
    throw new Error('Media id counter exhausted before reserved id');
  }
  mediaIdCounter = next;
  return next.toString();
}

function validatePositionMs(ms) {
  if (typeof ms !== 'number' || !Number.isFinite(ms) || !Number.isInteger(ms) || ms < 0 || ms > Number.MAX_SAFE_INTEGER) {
    throw new Error('Invalid position: must be finite non-negative safe integer');
  }
  return String(ms);
}

/**
 * Initial-play vs resume mapping for the native player's 'play' event.
 * The Rust core only accepts StartPlayback from idle; a playback that was
 * user-paused must be resumed explicitly. Pure function so the mapping is
 * unit-tested without a host. Returns null when no command is needed.
 */
function playIntentFor(backendState) {
  if (backendState === null || backendState === undefined || backendState === BACKEND_STATES.IDLE) {
    return COMMANDS.PLAY;
  }
  if (backendState === BACKEND_STATES.PLAYING) return null;
  return COMMANDS.RESUME; // user_paused or analysis_held: resume, never re-start
}

/** Pause mapping for the native player's 'pause' event (same pattern). */
function pauseIntentFor(backendState) {
  if (backendState === BACKEND_STATES.PLAYING ||
      backendState === BACKEND_STATES.ANALYSIS_HELD) {
    return COMMANDS.PAUSE;
  }
  return null;
}

/** Decimal-string check that also rejects JS-precision loss (007, 1e3, …). */
function isDecimalString(value) {
  if (typeof value !== 'string' || !DECIMAL.test(value)) return false;
  return BigInt(value).toString() === value;
}

/** Bounded u64 counters (media, epoch, revision, generation). */
function isU64String(value) {
  return isDecimalString(value) && BigInt(value) <= U64_MAX;
}

/** Bounded i64 non-negative counters (playhead_ms). */
function isI64String(value) {
  return isDecimalString(value) && BigInt(value) <= I64_MAX;
}

function isBackendState(value) {
  return typeof value === 'string' &&
    Object.values(BACKEND_STATES).includes(value);
}

/** Validate one backend JSON response against the fixed bridge schema. */
function validateResponse(data) {
  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    throw new Error('invalid_response');
  }
  if (typeof data.ok !== 'boolean') {
    throw new Error('invalid_response');
  }
  if (data.ok === true) {
    if (data.request_id !== undefined && !isDecimalString(data.request_id)) {
      throw new Error('invalid_response');
    }
    if (data.error !== undefined && data.error !== null && typeof data.error !== 'string') {
      throw new Error('invalid_response');
    }
    if (data.state !== undefined && !isBackendState(data.state)) {
      throw new Error('invalid_response');
    }
    if (data.media !== undefined && data.media !== null && !isU64String(data.media)) {
      throw new Error('invalid_response');
    }
    if (data.epoch !== undefined && !isU64String(data.epoch)) {
      throw new Error('invalid_response');
    }
    if (data.revision !== undefined && !isU64String(data.revision)) {
      throw new Error('invalid_response');
    }
    if (data.generation !== undefined && !isU64String(data.generation)) {
      throw new Error('invalid_response');
    }
    if (data.playhead_ms !== undefined && !isI64String(data.playhead_ms)) {
      throw new Error('invalid_response');
    }
    if (data.exhausted !== undefined && typeof data.exhausted !== 'boolean') {
      throw new Error('invalid_response');
    }
    if (data.actions !== undefined) {
      const actions = data.actions;
      if (actions === null || typeof actions !== 'object' || Array.isArray(actions)) {
        throw new Error('invalid_response');
      }
      for (const key of ['pause', 'resume', 'cancel_analysis', 'clear_cues']) {
        if (actions[key] !== undefined && typeof actions[key] !== 'boolean') {
          throw new Error('invalid_response');
        }
      }
    }
  }
  return data;
}

/** Extract the short server error code for status reporting. */
function errorCodeOf(data) {
  if (data && typeof data === 'object' && typeof data.error === 'string' && data.error) {
    return data.error;
  }
  return null;
}

  /** Validate a /api/media descriptor against the host schema. */
function validateMediaDescriptor(data) {
  if (!data || typeof data !== 'object' || Array.isArray(data) ||
      ('ok' in data && data.ok !== true)) {
    throw new Error('invalid_media_descriptor');
  }
  if (data.available === false) {
    return { available: false };
  }
  if (typeof data.url !== 'string' || !MEDIA_URL_PATTERN.test(data.url)) {
    throw new Error('invalid_media_descriptor');
  }
  if (typeof data.media_id !== 'string' || !isDecimalString(data.media_id) ||
      BigInt(data.media_id) > MEDIA_MAX) {
    throw new Error('invalid_media_descriptor');
  }
  if (typeof data.label !== 'string') {
    throw new Error('invalid_media_descriptor');
  }
  return { available: true, url: data.url, media_id: data.media_id, label: data.label };
}

/** Resolve a server media URL strictly same-origin, as an absolute URL. */
function normalizeMediaUrl(url) {
  const base = typeof window !== 'undefined' && window.location ? window.location.href : null;
  if (!base) throw new Error('No window origin to resolve media URL');
  const absolute = new URL(url, base);
  if (absolute.origin !== new URL(base).origin) {
    throw new Error('Media URL is not same-origin');
  }
  return absolute.href;
}

class BridgeClient {
  constructor(fetchImpl) {
    this._fetch = fetchImpl || (typeof window !== 'undefined' ? window.fetch.bind(window) : fetch);
    this._commandQueue = [];
    this._processing = false;
    this._connected = false;
    this._lastError = null;
    this._listeners = new Set();
    this._pendingPosition = null;
    this._positionTimer = null;
    this._mediaId = null;
    this._srcToken = null;
    this._awaitingCommandIds = new Map();
    this._requestId = 0;
    this._sessionGeneration = 0;
    this._inflight = new Map();
    this._stopPromise = null;
    // Backend playback state, taken from successful responses only; it maps
    // the player's play event to play-vs-resume. Never the UI's namespace.
    this._backendState = null;
    // Locally captured host correlation token (request_id of the last
    // successful response). Host-owned, client-comparable; it is NOT the
    // host's analysis generation and is not confused with any local counter.
    this._lastHostRequestId = null;
    // Seek coalescing: at most one queued discontinuity, and while a seek
    // is outstanding position samples collapse into one bounded slot.
    this._seekQueued = null;
    this._seekOutstanding = false;
    this._positionSample = null;
    // Configured media (from /api/media discovery)
    this._configuredMedia = { available: false };
    this._isConfiguredMedia = false;
  }

  _notify() {
    for (const listener of this._listeners) {
      try {
        listener(this.getStatus());
      } catch (e) {
        console.error('Bridge listener error:', e);
      }
    }
  }

  getStatus() {
    return {
      connected: this._connected,
      error: this._lastError,
      mediaId: this._mediaId,
      srcToken: this._srcToken,
      configuredAvailable: this._configuredMedia?.available === true,
      mediaMode: this._mediaId === null
        ? null
        : (this._isConfiguredMedia ? 'configured' : 'file')
    };
  }

  subscribe(listener) {
    this._listeners.add(listener);
    try {
      listener(this.getStatus());
    } catch (e) {
      console.error('Bridge listener error:', e);
    }
    return () => this._listeners.delete(listener);
  }

  /** One fetch with an owned AbortController and a bounded timeout. */
  _fetchWithTimeout(url, options, timeoutMs = FETCH_TIMEOUT_MS) {
    const controller = new AbortController();
    const entry = { controller };
    entry.promise = (async () => {
      const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
      try {
        return await this._fetch(url, { ...options, signal: controller.signal });
      } finally {
        clearTimeout(timeoutId);
      }
    })();
    this._inflight.set(controller, entry);
    return entry.promise.finally(() => this._inflight.delete(controller));
  }

  async _postCommand(command, args, requestId) {
    const wire = JSON.stringify({ command, args });
    try {
      const response = await this._fetchWithTimeout(API_COMMAND_PATH, {
        method: 'POST',
        headers: {
          [BRIDGE_HEADER]: BRIDGE_HEADER_VALUE,
          'Content-Type': 'application/json'
        },
        body: wire
      });
      const data = await response.json();
      validateResponse(data);
      if (!response.ok || data.ok !== true) {
        throw new Error(errorCodeOf(data) || `HTTP ${response.status}`);
      }
      // Correlation is structural: each request is awaited together with
      // its own response over the serialized queue, so responses cannot be
      // mixed up. The host owns request_id and assigns it from its own
      // counter (a GET /api/state also consumes one), so it is validated
      // as a decimal string but never compared to a local counter.
      if (data.request_id !== undefined && !isDecimalString(data.request_id)) {
        throw new Error('invalid_response');
      }
      if (data.state !== undefined) this._backendState = data.state;
      if (data.request_id !== undefined) this._lastHostRequestId = data.request_id;
      return { requestId, hostRequestId: data.request_id, data };
    } catch (err) {
      if (err && err.name === 'AbortError') {
        throw new Error('Bridge request timeout');
      }
      throw new Error(`Bridge command failed: ${err.message}`);
    }
  }

  async _getState() {
    try {
      const response = await this._fetchWithTimeout(API_STATE_PATH, {
        method: 'GET',
        headers: { [BRIDGE_HEADER]: BRIDGE_HEADER_VALUE }
      });
      const data = await response.json();
      validateResponse(data);
      if (!response.ok || data.ok !== true) {
        throw new Error(errorCodeOf(data) || `HTTP ${response.status}`);
      }
      return data;
    } catch (err) {
      if (err && err.name === 'AbortError') {
        throw new Error('Bridge request timeout');
      }
      throw new Error(`Bridge state failed: ${err.message}`);
    }
  }

  _enqueueCommand(command, args, onItem) {
    if (this._commandQueue.length >= MAX_QUEUE_SIZE) {
      return Promise.reject(new Error('Command queue full'));
    }
    return new Promise((resolve, reject) => {
      const item = {
        command,
        args,
        requestId: String(++this._requestId),
        resolve,
        reject,
        settled: false,
        phase: 'queued'
      };
      this._commandQueue.push(item);
      // Synchronous registration happens before _drain() can shift, so
      // callers can track their item even when it starts in flight.
      if (onItem) onItem(item);
      void this._drain();
    });
  }

  async _drain() {
    if (this._processing) return;
    this._processing = true;
    try {
      while (this._commandQueue.length > 0) {
        const item = this._commandQueue.shift();
        if (item.settled) continue;
        item.phase = 'inflight';
        if (this._seekQueued === item) this._seekQueued = null;
        this._awaitingCommandIds.set(item.requestId, item.command);
        const isSeek = item.command === COMMANDS.SEEK;
        try {
          const result = await this._postCommand(item.command, item.args, item.requestId);
          if (item.settled) continue;
          item.settled = true;
          this._awaitingCommandIds.delete(item.requestId);
          this._connected = true;
          this._lastError = null;
          this._notify();
          item.resolve(result);
        } catch (err) {
          this._awaitingCommandIds.delete(item.requestId);
          if (item.settled) continue;
          item.settled = true;
          this._connected = false;
          const code = err.message.replace(/^Bridge command failed: /, '');
          this._lastError = code;
          this._notify();
          item.reject(err);
        } finally {
          if (isSeek) this._endSeekIfDone(item);
        }
      }
    } finally {
      this._processing = false;
    }
  }

  _coalescePosition(ms, srcToken) {
    if (srcToken !== this._srcToken) return;
    // While a seek is outstanding, position samples are bounded to a single
    // slot (the seek itself supplies the discontinuity; stale samples must
    // not be flushed against the pre-seek position).
    if (this._seekOutstanding) {
      this._positionSample = { position: validatePositionMs(ms), srcToken };
      return;
    }
    this._pendingPosition = { position: validatePositionMs(ms), srcToken };
    if (this._positionTimer) return;
    this._positionTimer = setTimeout(() => {
      this._positionTimer = null;
      if (this._pendingPosition && this._pendingPosition.srcToken === this._srcToken) {
        const pos = this._pendingPosition.position;
        this._pendingPosition = null;
        this._enqueueCommand(COMMANDS.POSITION, [pos]).catch(() => {});
      }
    }, POSITION_COALESCE_MS);
  }

  /** A discontinuity started (scrub/prepare). Position flushing pauses. */
  handleVideoSeeking(srcToken) {
    if (srcToken !== this._srcToken) return;
    this._seekOutstanding = true;
    this._pendingPosition = null;
  }

  /** Committed seek: exactly one discontinuity per seek, coalescing bursts. */
  handleVideoSeeked(srcToken, positionMs) {
    if (srcToken !== this._srcToken) return;
    this._enqueueSeek(validatePositionMs(positionMs));
  }

  _enqueueSeek(pos) {
    if (this._seekQueued && this._seekQueued.phase === 'queued') {
      // Coalesce: a newer target replaces the queued one, so a scrub burst
      // produces exactly one epoch-advancing discontinuity on the wire.
      this._seekQueued.args = [pos];
      return;
    }
    this._enqueueCommand(COMMANDS.SEEK, [pos], (item) => {
      this._seekQueued = item;
      this._seekOutstanding = true;
    }).catch(() => {});
  }

  /** Ends seek suppression once no discontinuity remains queued or in
   *  flight, then flushes the single bounded position sample, if any. */
  _endSeekIfDone(item) {
    if (item.command !== COMMANDS.SEEK) return;
    if (this._seekQueued) return; // another discontinuity still pending
    if (!this._seekOutstanding) return;
    this._seekOutstanding = false;
    const sample = this._positionSample;
    this._positionSample = null;
    if (sample && sample.srcToken === this._srcToken) {
      this._coalescePosition(Number(sample.position), sample.srcToken);
    }
  }

  /** Fetch configured media status from host (one bounded fetch, no spam). */
async fetchConfiguredMedia() {
  try {
    const response = await this._fetchWithTimeout(API_MEDIA_PATH, {
      method: 'GET',
      headers: { [BRIDGE_HEADER]: BRIDGE_HEADER_VALUE }
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(errorCodeOf(data) || `HTTP ${response.status}`);
    }
    this._configuredMedia = validateMediaDescriptor(data);
    this._notify();
    return this._configuredMedia;
  } catch (err) {
    this._configuredMedia = { available: false };
    this._notify();
    return { available: false };
  }
}

/** Public configured-media view for the UI (never the private field). */
getConfiguredMedia() {
  if (!this._configuredMedia || this._configuredMedia.available !== true) {
    return { available: false };
  }
  return {
    available: true,
    mediaUrl: normalizeMediaUrl(this._configuredMedia.url),
    mediaId: this._configuredMedia.media_id,
    label: this._configuredMedia.label
  };
}

isConfiguredMedia() {
  return this._isConfiguredMedia === true;
}

/** Open browser-selected file (File + blob URL). */
async open(file, blobUrl) {
  await this.stop();
  this._mediaId = generateMediaId();
  this._srcToken = blobUrl;
  this._sessionGeneration += 1;
  this._isConfiguredMedia = false;
  try {
    return await this._enqueueCommand(COMMANDS.OPEN, [this._mediaId]);
  } catch (err) {
    this._mediaId = null;
    this._srcToken = null;
    this._notify();
    throw err;
  }
}

/** Open host-configured media using the server media URL + opaque id.

 * The session token is the ABSOLUTE same-origin media URL, because the
 * video element reports currentSrc as an absolute URL; the controller
 * session uses the very same opaque media id the host assigned.
 */
async openConfiguredMedia() {
  const configured = this.getConfiguredMedia();
  if (!configured.available) {
    throw new Error('No configured media available');
  }
  await this.stop();
  this._mediaId = configured.mediaId;
  this._srcToken = configured.mediaUrl;
  this._sessionGeneration += 1;
  this._isConfiguredMedia = true;
  try {
    return await this._enqueueCommand(COMMANDS.OPEN, [this._mediaId]);
  } catch (err) {
    this._mediaId = null;
    this._srcToken = null;
    this._isConfiguredMedia = false;
    this._notify();
    throw err;
  }
}

  async play() {
    if (!this._mediaId) throw new Error('No media loaded');
    return this._enqueueCommand(COMMANDS.PLAY, []);
  }

  async pause() {
    if (!this._mediaId) throw new Error('No media loaded');
    return this._enqueueCommand(COMMANDS.PAUSE, []);
  }

  async resume() {
    if (!this._mediaId) throw new Error('No media loaded');
    return this._enqueueCommand(COMMANDS.RESUME, []);
  }

  async seek(ms) {
    if (!this._mediaId) throw new Error('No media loaded');
    const pos = validatePositionMs(ms);
    return this._enqueueCommand(COMMANDS.SEEK, [pos]);
  }

  /** Cosmetic preview change: the host takes no arguments for appearance. */
  async appearance(settings) {
    if (!this._mediaId) throw new Error('No media loaded');
    return this._enqueueCommand(COMMANDS.APPEARANCE, []);
  }

  /** Idempotent stop: concurrent callers share one settled promise. */
  stop() {
    if (this._stopPromise) return this._stopPromise;
    // Local-first assignment: _runStop() can finish synchronously (no
    // media), so the reset must happen after the assignment, never inside
    // the function body.
    const promise = this._runStop().finally(() => {
      if (this._stopPromise === promise) this._stopPromise = null;
    });
    this._stopPromise = promise;
    return promise;
  }

  async _runStop() {
    {
      // 1. Local invalidation: coalesced positions and queued old work.
      if (this._positionTimer) {
        clearTimeout(this._positionTimer);
        this._positionTimer = null;
      }
      this._pendingPosition = null;
      this._seekQueued = null;
      this._seekOutstanding = false;
      this._positionSample = null;
      const hadMedia = this._mediaId !== null;
      for (const item of this._commandQueue) {
        if (!item.settled) {
          item.settled = true;
          item.reject(new Error('Bridge stopped'));
        }
      }
      this._commandQueue.length = 0;
      // 2. Abort every owned in-flight fetch, then await its settlement.
      //    Cooperative transports settle on abort; the per-request timeout
      //    bounds the rest, so this can never hang the queue forever.
      for (const entry of this._inflight.values()) {
        entry.controller.abort();
      }
      const settlements = [...this._inflight.values()].map((entry) => entry.promise);
      if (settlements.length > 0) {
        await Promise.allSettled(settlements);
      }
      // 3. Ordered stop through the serialized queue; failure is tolerated
      //    so local teardown stays deterministic.
      if (hadMedia) {
        try {
          await this._enqueueCommand(COMMANDS.STOP, []);
        } catch (e) {
        }
      }
      this._awaitingCommandIds.clear();
      this._mediaId = null;
      this._srcToken = null;
      this._connected = false;
      this._lastError = null;
      this._notify();
      return true;
    }
  }

  handleVideoTimeUpdate(currentTimeMs, srcToken) {
    if (srcToken !== this._srcToken) return;
    this._coalescePosition(currentTimeMs, srcToken);
  }

  handleVideoPlay(srcToken) {
    if (srcToken !== this._srcToken) return;
    const intent = playIntentFor(this._backendState);
    if (intent === null) return; // already playing: no redundant command
    this._enqueueCommand(intent, []).catch(() => {});
  }

  handleVideoPause(srcToken) {
    if (srcToken !== this._srcToken) return;
    const intent = pauseIntentFor(this._backendState);
    if (intent === null) return; // already paused/idle: no redundant command
    this._enqueueCommand(intent, []).catch(() => {});
  }

  /** Compatibility shim for pushed responses (unused by the request path,
   *  which correlates each response inline). Staleness uses only locally
   *  captured host tokens: a response whose request_id is not the one last
   *  captured is ignored. Host analysis generations and UI-local counters
   *  are never compared with each other. */
  handleBridgeResponse(response) {
    const rid = response && response.request_id;
    if (rid !== undefined && rid !== null && this._awaitingCommandIds.has(rid)) {
      this._awaitingCommandIds.delete(rid);
    }
    if (!response || response.ok !== true) {
      this._connected = false;
      this._lastError = errorCodeOf(response) || 'bridge_error';
      this._notify();
      return;
    }
    if (rid !== undefined && rid !== null && this._lastHostRequestId !== null &&
        rid !== this._lastHostRequestId) {
      return; // stale session response: must not reconnect the client
    }
    if (response.state !== undefined) this._backendState = response.state;
    this._connected = true;
    this._lastError = null;
    this._notify();
  }

  async pollState() {
    try {
      const state = await this._getState();
      this._connected = true;
      this._lastError = null;
      this._notify();
      return state;
    } catch (err) {
      this._connected = false;
      this._lastError = err.message.replace(/^Bridge state failed: /, '');
      this._notify();
      throw err;
    }
  }
}

export {
  BridgeClient, COMMANDS, BACKEND_STATES, validatePositionMs, generateMediaId,
  MAX_QUEUE_SIZE, playIntentFor, pauseIntentFor, RESERVED_MEDIA_ID,
  MEDIA_URL_PATTERN, normalizeMediaUrl, validateMediaDescriptor
};
