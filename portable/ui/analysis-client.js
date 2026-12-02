/**
 * Analysis Client — TIHULU Portable UI
 * Same-origin HTTP client for the optional ASR analysis endpoint.
 * No dependencies, testable with stub fetch that honors AbortSignal.
 *
 * HTTP contract (READ-ONLY; owned by the Rust/host reviewers):
 *   GET  /api/analysis  requires X-Tihulu-Client: 1
 *   POST /api/analysis  body exactly {"command":"start"} or {"command":"stop"}
 *     or {"command":"translation_start"} or {"command":"translation_stop"},
 *     requires X-Tihulu-Client: 1, JSON content type, exact same Origin.
 *   No arbitrary arguments or paths.
 *   Successful response schema:
 *   {
 *     "ok": true,
 *     "available": true,
 *     "enabled": false,
 *     "status": "idle",
 *     "error": null,
 *     "identity": null,
 *     "coverage": null,
 *     "cues": [],
 *     "eof": false,
 *     "control": null,
 *     "translation": null | {
 *       "configured": true,
 *       "enabled": true,
 *       "status": "idle|analyzing|ready|error",
 *       "error": null,
 *       "source": "en",
 *       "target": "de",
 *       "identity": {...},
 *       "cues": [{"cue_id":"u64","start_ms":"i64","end_ms":"i64","text":"string"}]
 *     }
 *   }
 *   status is one of "unavailable|idle|analyzing|ready|error"
 *   identity is {media,epoch,revision,generation}, each a decimal u64 string
 *   coverage is {start_ms,end_ms} in decimal media milliseconds
 *   cues are bounded {start_ms,end_ms,text} from the current identity only
 *   control is the actual current Rust bridge response schema
 *   translation.cues: max 64, each text <= 400 bytes UTF-8, cue_id u64 string
 *
 * The WHOLE-FILE pre-pass (the frozen legacy user-controlled full-file SRT
 * semantics) is a SEPARATE bounded route and key set; the frozen windowed
 * contract above is unchanged:
 *   GET  /api/analysis/fullfile  requires X-Tihulu-Client: 1
 *   POST /api/analysis  body exactly {"command":"fullfile_start"} or
 *     {"command":"fullfile_stop"} (same origin/type/bounds as above).
 *   Successful response schema (a separate stable key set):
 *   {
 *     "ok": true,
 *     "available": true,          // OPTIONAL: present only on an unconfigured host
 *     "enabled": false,
 *     "status": "idle",           // unavailable|idle|analyzing|ready|error|cancelled
 *     "error": null,
 *     "identity": null,
 *     "coverage": null,           // {"start_ms","end_ms"} decimal media ms
 *     "cues": [],                 // bounded, {start_ms,end_ms,text}, media ms
 *     "eof": false,
 *     "cancelled": false
 *   }
 *   A pass is started ONLY by the explicit fullfile_start action: nothing on
 *   this client ever posts it implicitly, and the pre-pass never arms, ACKs
 *   or releases anything. Its polling follows the SAME bounded contract as
 *   the windowed session (one outstanding fetch, 250-500 ms interval, abort
 *   on teardown, terminal states stop the loop).
 *
 * Polling contract (README/PHASE4-ASR-CONTRACT.md):
 *   - at most ONE outstanding fetch; a slower poll is skipped, never queued;
 *   - the interval stays inside [MIN_POLL_INTERVAL_MS, MAX_POLL_INTERVAL_MS];
 *   - teardown or a terminal state stops polling and ABORTS the in-flight
 *     fetch (the caller's signal is honored, never replaced);
 *   - begin/stop/reopen cancellation all settle; no promise escapes destroy().
 */

import { sameIdentity } from './analysis-adapter.js';

const ANALYSIS_HEADER = 'X-Tihulu-Client';
const ANALYSIS_HEADER_VALUE = '1';
const API_ANALYSIS_PATH = '/api/analysis';
// The SEPARATE whole-file pre-pass route: a different path and a different
// key set, so the frozen windowed snapshot contract stays untouched.
const API_FULLFILE_PATH = '/api/analysis/fullfile';

const ANALYSIS_STATUS = {
  UNAVAILABLE: 'unavailable',
  IDLE: 'idle',
  ANALYZING: 'analyzing',
  READY: 'ready',
  ERROR: 'error'
};

// The whole-file pre-pass statuses: the same analyzing/ready/error shape plus
// the explicit cancellation state, and idle when no pass exists. The host
// never publishes any other value.
const FULLFILE_STATUS = {
  UNAVAILABLE: 'unavailable',
  IDLE: 'idle',
  ANALYZING: 'analyzing',
  READY: 'ready',
  ERROR: 'error',
  CANCELLED: 'cancelled'
};

const MIN_POLL_INTERVAL_MS = 250;
const MAX_POLL_INTERVAL_MS = 500;
const FETCH_TIMEOUT_MS = 5000;
const MAX_CUES = 64;
// The host caps its accumulated whole-file cue queue at 4096 and refuses an
// overflow instead of truncating it; the client keeps the same bound so the
// queue it renders is exactly the host's complete one.
const MAX_FULLFILE_CUES = 4096;

const DECIMAL = /^[0-9]+$/;

// Fixed safe error code allowlist: ONLY these exact codes may appear in UI.
// Includes host short codes, fixed internal codes, and finite validator codes.
const FULLFILE_ERROR_CODES = new Set([
  'analysis_unavailable',
  'media_not_configured',
  'request_timeout',
  'network_error',
  'unknown_error',
  'invalid_fullfile_response',
  'invalid_analysis_response',
  'invalid_translation_response',
  'invalid_cue',
  'invalid_identity',
  'invalid_coverage',
  'invalid_control',
  'invalid_translation_cue',
  'invalid_translation_cues',
  'invalid_cue_text'
]);

// Map raw error messages to canonical safe codes.
// Raw messages (paths, stack traces, private details) are NEVER published.
// ONLY explicit allowlist codes pass through; network -> network_error; else unknown_error.
function sanitizeFullFileError(raw) {
  const msg = String(raw || 'unknown_error');
  const lower = msg.toLowerCase();
  // Network/transport failures -> 'network_error'
  if (lower.includes('fetch') || lower.includes('network') || lower.includes('connection') ||
      lower.includes('econn') || lower.includes('etimedout') || lower.includes('eai_again') ||
      lower.includes('failed to fetch') || lower.includes('typeerror')) {
    return 'network_error';
  }
  // Explicit allowlist only
  if (FULLFILE_ERROR_CODES.has(msg)) {
    return msg;
  }
  return 'unknown_error';
}

function isHostShortCode(code) {
  return code === 'analysis_unavailable' || code === 'media_not_configured';
}

function isDecimalString(value) {
  if (typeof value !== 'string' || !DECIMAL.test(value)) return false;
  return BigInt(value).toString() === value;
}

function isU64String(value) {
  return isDecimalString(value) && BigInt(value) <= ((1n << 64n) - 1n);
}

function isI64String(value) {
  return isDecimalString(value) && BigInt(value) <= ((1n << 63n) - 1n);
}

const IDENTITY_KEYS = ['media', 'epoch', 'revision', 'generation'];
const TRANSLATION_CUE_KEYS = ['cue_id', 'start_ms', 'end_ms', 'text'];

function validateIdentity(identity) {
  if (identity === null || identity === undefined) return true;
  if (typeof identity !== 'object' || Array.isArray(identity)) return false;
  const keys = Object.keys(identity);
  if (keys.length !== IDENTITY_KEYS.length) return false;
  if (!IDENTITY_KEYS.every(k => keys.includes(k))) return false;
  return IDENTITY_KEYS.every((key) => isU64String(identity[key]));
}

const MAX_POSITION_MS = 6 * 3600 * 1000; // 6 hours

function validateTranslationCue(cue) {
  if (!cue || typeof cue !== 'object' || Array.isArray(cue)) return false;
  const keys = Object.keys(cue);
  if (keys.length !== TRANSLATION_CUE_KEYS.length) return false;
  if (!TRANSLATION_CUE_KEYS.every(k => keys.includes(k))) return false;
  const start = Number(cue.start_ms);
  const end = Number(cue.end_ms);
  if (!Number.isFinite(start) || !Number.isFinite(end)) return false;
  if (start >= end) return false; // inverted or zero interval rejected
  if (start < 0 || end > MAX_POSITION_MS) return false; // 6-hour bound
  // Check for lone surrogates in text
  if (typeof cue.text === 'string' && /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/.test(cue.text)) {
    return false;
  }
  // Check text byte length ≤ 400 bytes UTF-8
  if (typeof cue.text === 'string' && new TextEncoder().encode(cue.text).byteLength > 400) {
    return false;
  }
  return isU64String(cue.cue_id) && isI64String(cue.start_ms) && isI64String(cue.end_ms) && typeof cue.text === 'string';
}

function validateTranslationCues(cues) {
  if (!Array.isArray(cues)) return false;
  if (cues.length > MAX_CUES) return false;
  // Check for duplicate cue_ids
  const ids = new Set();
  for (const cue of cues) {
    if (!cue || typeof cue !== 'object' || Array.isArray(cue)) return false;
    if (ids.has(cue.cue_id)) return false;
    ids.add(cue.cue_id);
  }
  return cues.every(validateTranslationCue);
}

const VALID_TRANSLATION_KEYS = ['configured', 'enabled', 'status', 'error', 'source', 'target', 'identity', 'cues'];

function validateTranslation(translation) {
  if (translation === null || translation === undefined) return true;
  if (typeof translation !== 'object' || Array.isArray(translation)) return false;
  // Reject unknown translation keys
  const tKeys = Object.keys(translation);
  if (!tKeys.every(k => VALID_TRANSLATION_KEYS.includes(k))) return false;
  if (typeof translation.configured !== 'boolean') return false;
  if (!translation.configured) return true; // unconfigured: only configured:false allowed
  if (typeof translation.enabled !== 'boolean') return false;
  if (typeof translation.status !== 'string' || !['idle', 'analyzing', 'ready', 'error'].includes(translation.status)) return false;
  if (translation.error !== null && translation.error !== undefined && typeof translation.error !== 'string') return false;
  if (typeof translation.source !== 'string' || !/^[a-z]{2,3}$/.test(translation.source)) return false;
  if (typeof translation.target !== 'string' || !/^[a-z]{2,3}$/.test(translation.target)) return false;
  if (translation.source === translation.target) return false;
  if (!validateIdentity(translation.identity)) return false;
  if (!validateTranslationCues(translation.cues || [])) return false;
  // Coherence: if identity is null/undefined but cues exist, that's incoherent (cues need an identity)
  if (translation.identity === null || translation.identity === undefined) {
    if (translation.cues && translation.cues.length > 0) return false;
  }
  // Coherent state: if disabled/error, no identity/cues allowed
  if (translation.enabled === false || translation.status === 'error' || translation.status === 'unavailable') {
    if (translation.identity !== null) return false;
    if (translation.cues && translation.cues.length > 0) return false;
  }
  return true;
}

function validateCoverage(coverage) {
  if (coverage === null || coverage === undefined) return true;
  if (!coverage || typeof coverage !== 'object' || Array.isArray(coverage)) return false;
  return isI64String(coverage.start_ms) && isI64String(coverage.end_ms);
}

function validateCue(cue) {
  if (!cue || typeof cue !== 'object' || Array.isArray(cue)) return false;
  return isI64String(cue.start_ms) && isI64String(cue.end_ms) && typeof cue.text === 'string';
}

function validateCues(cues) {
  if (!Array.isArray(cues)) return false;
  if (cues.length > MAX_CUES) return false;
  return cues.every(validateCue);
}

function validateControl(control) {
  if (control === null || control === undefined) return true;
  if (!control || typeof control !== 'object' || Array.isArray(control)) return false;
  // Control follows the Rust bridge response schema; the shape itself is
  // validated by bridge-client. Here it must only be an object.
  return true;
}

const VALID_ROOT_KEYS = ['ok', 'available', 'enabled', 'status', 'error', 'identity', 'coverage', 'cues', 'eof', 'control', 'translation'];

function validateAnalysisResponse(data) {
  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    throw new Error('invalid_analysis_response');
  }
  // Reject unknown root keys
  const rootKeys = Object.keys(data);
  if (!rootKeys.every(k => VALID_ROOT_KEYS.includes(k))) {
    throw new Error('invalid_analysis_response');
  }
  if (typeof data.ok !== 'boolean') {
    throw new Error('invalid_analysis_response');
  }
  if (data.ok === true) {
    if (typeof data.available !== 'boolean') {
      throw new Error('invalid_analysis_response');
    }
    if (typeof data.enabled !== 'boolean') {
      throw new Error('invalid_analysis_response');
    }
    if (typeof data.status !== 'string' || !Object.values(ANALYSIS_STATUS).includes(data.status)) {
      throw new Error('invalid_analysis_response');
    }
    if (data.error !== undefined && data.error !== null && typeof data.error !== 'string') {
      throw new Error('invalid_analysis_response');
    }
    if (!validateIdentity(data.identity)) {
      throw new Error('invalid_analysis_response');
    }
    if (!validateCoverage(data.coverage)) {
      throw new Error('invalid_analysis_response');
    }
    if (!validateCues(data.cues)) {
      throw new Error('invalid_analysis_response');
    }
    if (!validateControl(data.control)) {
      throw new Error('invalid_analysis_response');
    }
    if (typeof data.eof !== 'boolean') {
      throw new Error('invalid_analysis_response');
    }
    if (!validateTranslation(data.translation)) {
      throw new Error('invalid_analysis_response');
    }
  }
  return data;
}

// -- whole-file pre-pass response validation (a separate key set) -----------

const FULLFILE_CUE_KEYS = ['start_ms', 'end_ms', 'text'];
// `available` is OPTIONAL: an unconfigured host publishes it, a configured
// one omits it (its controller snapshot is the documented six-key object).
const FULLFILE_ROOT_KEYS = ['ok', 'available', 'enabled', 'status', 'error',
                            'identity', 'coverage', 'cues', 'eof',
                            'cancelled'];

function validateFullFileCue(cue) {
  if (!cue || typeof cue !== 'object' || Array.isArray(cue)) return false;
  const keys = Object.keys(cue);
  if (keys.length !== FULLFILE_CUE_KEYS.length) return false;
  if (!FULLFILE_CUE_KEYS.every(k => keys.includes(k))) return false;
  if (!isI64String(cue.start_ms) || !isI64String(cue.end_ms)) return false;
  // An inverted or zero-length interval never reaches the host, so the
  // client refuses it exactly like the windowed translation cues.
  const start = Number(cue.start_ms);
  const end = Number(cue.end_ms);
  if (!Number.isFinite(start) || !Number.isFinite(end)) return false;
  if (start >= end) return false;
  return typeof cue.text === 'string';
}

function validateFullFileCues(cues) {
  if (!Array.isArray(cues)) return false;
  if (cues.length > MAX_FULLFILE_CUES) return false;
  return cues.every(validateFullFileCue);
}

function validateFullFileResponse(data) {
  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
    throw new Error('invalid_fullfile_response');
  }
  // Reject unknown root keys: the frozen key set carries nothing else.
  const rootKeys = Object.keys(data);
  if (!rootKeys.every(k => FULLFILE_ROOT_KEYS.includes(k))) {
    throw new Error('invalid_fullfile_response');
  }
  if (typeof data.ok !== 'boolean') {
    throw new Error('invalid_fullfile_response');
  }
  if (data.ok === true) {
    if (data.available !== undefined && typeof data.available !== 'boolean') {
      throw new Error('invalid_fullfile_response');
    }
    if (typeof data.enabled !== 'boolean') {
      throw new Error('invalid_fullfile_response');
    }
    if (typeof data.status !== 'string'
        || !Object.values(FULLFILE_STATUS).includes(data.status)) {
      throw new Error('invalid_fullfile_response');
    }
    if (data.error !== undefined && data.error !== null
        && typeof data.error !== 'string') {
      throw new Error('invalid_fullfile_response');
    }
    if (!validateIdentity(data.identity)) {
      throw new Error('invalid_fullfile_response');
    }
    if (!validateCoverage(data.coverage)) {
      throw new Error('invalid_fullfile_response');
    }
    if (!validateFullFileCues(data.cues)) {
      throw new Error('invalid_fullfile_response');
    }
    if (typeof data.eof !== 'boolean') {
      throw new Error('invalid_fullfile_response');
    }
    if (typeof data.cancelled !== 'boolean') {
      throw new Error('invalid_fullfile_response');
    }
  }
  return data;
}

function errorCodeOf(data) {
  if (data && typeof data === 'object' && typeof data.error === 'string' && data.error) {
    return data.error;
  }
  return null;
}

class AnalysisClient {
  constructor(fetchImpl) {
    this._fetch = fetchImpl || (typeof window !== 'undefined' ? window.fetch.bind(window) : fetch);
    this._enabled = false;
    this._pollTimer = null;
    this._polling = false;
    this._inflightController = null;
    this._lastIdentity = null;
    this._lastCoverage = null;
    this._lastCues = [];
    this._lastEof = false;
    this._lastControl = null;
    this._lastError = null;
    this._available = false;
    this._status = ANALYSIS_STATUS.UNAVAILABLE;
    this._listeners = new Set();
    this._pollIntervalMs = MIN_POLL_INTERVAL_MS;
    this._destroyed = false;
    // Every request carries a monotonic token captured when it STARTS, so a
    // consumer can invalidate a response that was in flight across a local
    // discontinuity (seek/reopen) and reject it on completion.
    this._requestSeq = 0;
    this._lastRequestToken = null;
    this._inflightToken = null;
    // The SEPARATE whole-file pre-pass session: its own bounded state, its
    // own polling loop and its own monotonic request tokens. Nothing here
    // can publish into the windowed session above, and no failure, terminal
    // or teardown in one of them ever touches the other.
    this._fullfileAvailable = false;
    this._fullfileEnabled = false;
    this._fullfileStatus = FULLFILE_STATUS.UNAVAILABLE;
    this._fullfileError = null;
    this._fullfileIdentity = null;
    this._fullfileCoverage = null;
    this._fullfileCues = [];
    this._fullfileEof = false;
    this._fullfileCancelled = false;
    this._fullfilePollTimer = null;
    this._fullfilePolling = false;
    this._fullfileInflightController = null;
    this._fullfileRequestSeq = 0;
    this._fullfileInflightToken = null;
    // Separate stop intent token: tracks the last explicit stop intent.
    // Fire-and-forget stop errors only surface if this intent is still current.
    this._fullfileStopIntent = null;
    this._fullfileListeners = new Set();
  }

  _notifyFullFile() {
    if (this._destroyed) return;
    for (const listener of this._fullfileListeners) {
      try {
        listener(this.getFullFileState());
      } catch (e) {
        console.error('Full-file listener error:', e);
      }
    }
  }

  getFullFileState() {
    return {
      available: this._fullfileAvailable,
      enabled: this._fullfileEnabled,
      status: this._fullfileStatus,
      error: this._fullfileError,
      identity: this._fullfileIdentity,
      coverage: this._fullfileCoverage,
      cues: this._fullfileCues,
      eof: this._fullfileEof,
      cancelled: this._fullfileCancelled
    };
  }

  subscribeFullFile(listener) {
    this._fullfileListeners.add(listener);
    try {
      listener(this.getFullFileState());
    } catch (e) {
      console.error('Full-file listener error:', e);
    }
    return () => this._fullfileListeners.delete(listener);
  }

  /** Apply one bounded full-file snapshot: the wholesale replacement of the
   *  pass-owned cue queue IS the stale guard (a superseded pass's cues can
   *  never survive into a new one). */
  _applyFullFileResponse(data) {
    this._fullfileAvailable = data.available !== false;
    this._fullfileEnabled = data.enabled === true;
    this._fullfileStatus = data.status;
    this._fullfileError = data.error;
    this._fullfileIdentity = data.identity;
    this._fullfileCoverage = data.coverage;
    this._fullfileCues = (data.cues || []).slice(-MAX_FULLFILE_CUES);
    this._fullfileEof = data.eof === true;
    this._fullfileCancelled = data.cancelled === true;
  }

  _notify() {
    if (this._destroyed) return;
    for (const listener of this._listeners) {
      try {
        listener(this.getState());
      } catch (e) {
        console.error('Analysis listener error:', e);
      }
    }
  }

  getState() {
    return {
      available: this._available,
      enabled: this._enabled,
      status: this._status,
      error: this._lastError,
      identity: this._lastIdentity,
      coverage: this._lastCoverage,
      cues: this._lastCues,
      eof: this._lastEof,
      control: this._lastControl,
      translation: this._lastTranslation,
      requestToken: this._lastRequestToken,
      inflightToken: this._inflightToken,
      fullfile: this.getFullFileState()
    };
  }

  /** Start one request: stamp it with a fresh token and record it in flight. */
  _beginRequest() {
    this._requestSeq += 1;
    this._inflightToken = this._requestSeq;
    return this._inflightToken;
  }

  /** Complete one request: its token is no longer in flight. */
  _endRequest(token) {
    this._lastRequestToken = token;
    if (this._inflightToken === token) {
      this._inflightToken = null;
    }
  }

  subscribe(listener) {
    this._listeners.add(listener);
    try {
      listener(this.getState());
    } catch (e) {
      console.error('Analysis listener error:', e);
    }
    return () => this._listeners.delete(listener);
  }

  /**
   * Bounded fetch. `externalSignal` (the poll/teardown controller) is
   * HONORED alongside the internal timeout: aborting either side aborts the
   * request. The caller's signal is never silently replaced.
   */
  async _fetchWithTimeout(url, options, timeoutMs = FETCH_TIMEOUT_MS, externalSignal = null) {
    const controller = new AbortController();
    const onExternalAbort = () => controller.abort();
    if (externalSignal) {
      if (externalSignal.aborted) {
        // Nothing to start: reject immediately with an AbortError.
        const err = new Error('Aborted');
        err.name = 'AbortError';
        throw err;
      }
      externalSignal.addEventListener('abort', onExternalAbort, { once: true });
    }
    const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
    try {
      return await this._fetch(url, { ...options, signal: controller.signal });
    } finally {
      clearTimeout(timeoutId);
      if (externalSignal) {
        externalSignal.removeEventListener('abort', onExternalAbort);
      }
    }
  }

  _applyResponse(data) {
    // A host response carries the cues of the identity it reports, so the
    // wholesale replacement below IS the stale-phrase guard: phrases from a
    // previous identity (after seek/Stop/source change) can never survive
    // into the new session. `sameIdentity` remains exported for the UI to
    // correlate its own sessions.
    this._available = data.available === true;
    this._enabled = data.enabled === true;
    this._status = data.status;
    this._lastError = data.error;
    this._lastIdentity = data.identity;
    this._lastCoverage = data.coverage;
    this._lastCues = (data.cues || []).slice(-MAX_CUES);
    this._lastEof = data.eof === true;
    this._lastControl = data.control;
    this._lastTranslation = data.translation || null;
  }

  /** Initial GET /api/analysis to discover availability. */
  async discover() {
    if (this._destroyed) {
      throw new Error('Analysis client destroyed');
    }
    const token = this._beginRequest();
    try {
      const response = await this._fetchWithTimeout(API_ANALYSIS_PATH, {
        method: 'GET',
        headers: { [ANALYSIS_HEADER]: ANALYSIS_HEADER_VALUE }
      });
      const data = await response.json();
      validateAnalysisResponse(data);
      if (!response.ok || data.ok !== true) {
        throw new Error(errorCodeOf(data) || `HTTP ${response.status}`);
      }
      this._applyResponse(data);
      this._endRequest(token);
      this._notify();
      return this.getState();
    } catch (err) {
      if (err && err.name === 'AbortError') {
        throw new Error('Analysis request timeout');
      }
      this._available = false;
      this._enabled = false;
      this._status = ANALYSIS_STATUS.UNAVAILABLE;
      this._lastError = err.message;
      this._notify();
      throw new Error(`Analysis discover failed: ${err.message}`);
    }
  }

  /** POST /api/analysis with {"command":"start"|"stop"}. */
  async command(cmd) {
    if (cmd !== 'start' && cmd !== 'stop') {
      throw new Error('Invalid command: must be "start" or "stop"');
    }
    if (this._destroyed) {
      throw new Error('Analysis client destroyed');
    }
    const token = this._beginRequest();
    try {
      const response = await this._fetchWithTimeout(API_ANALYSIS_PATH, {
        method: 'POST',
        headers: {
          [ANALYSIS_HEADER]: ANALYSIS_HEADER_VALUE,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({ command: cmd })
      });
      const data = await response.json();
      validateAnalysisResponse(data);
      if (!response.ok || data.ok !== true) {
        throw new Error(errorCodeOf(data) || `HTTP ${response.status}`);
      }
      this._applyResponse(data);
      this._endRequest(token);
      this._notify();
      return this.getState();
    } catch (err) {
      if (err && err.name === 'AbortError') {
        throw new Error('Analysis request timeout');
      }
      this._lastError = err.message;
      this._notify();
      throw new Error(`Analysis command failed: ${err.message}`);
    }
  }

  /** Start analysis (enables polling). */
  async start() {
    await this.command('start');
    if (this._enabled) {
      this._startPolling();
    }
  }

  /** Stop analysis: polling stops first so a slow POST cannot resurrect it. */
  async stop() {
    this._stopPolling();
    await this.command('stop');
  }

  // -- whole-file pre-pass (explicit start/stop only) -----------------------

  /** Initial GET /api/analysis/fullfile: availability only; never polls. */
  async fullfileDiscover() {
    if (this._destroyed) {
      throw new Error('Analysis client destroyed');
    }
    this._retireStopIntent();
    this._fullfileRequestSeq += 1;
    const token = this._fullfileRequestSeq;
    this._fullfileInflightToken = token;
    try {
      const response = await this._fetchWithTimeout(API_FULLFILE_PATH, {
        method: 'GET',
        headers: { [ANALYSIS_HEADER]: ANALYSIS_HEADER_VALUE }
      });
      const data = await response.json();
      // Check HTTP/ok first: error responses (409) have minimal schema {ok:false,error:"code"}
      if (!response.ok || data.ok !== true) {
        const code = errorCodeOf(data) || `HTTP ${response.status}`;
        throw new Error(code);
      }
      // Success path: validate full schema
      validateFullFileResponse(data);
      // Stale guard: only apply if this request is still the current one
      if (this._destroyed || this._fullfileInflightToken !== token) {
        return this.getFullFileState();
      }
      this._applyFullFileResponse(data);
      this._fullfileInflightToken = null;
      this._notifyFullFile();
      return this.getFullFileState();
    } catch (err) {
      // Guard: only mutate if this request is still current and not destroyed
      if (this._destroyed || this._fullfileInflightToken !== token) {
        throw err;
      }
      if (err && err.name === 'AbortError') {
        // Timeout: set error state and notify BEFORE throwing
        this._fullfileError = 'request_timeout';
        this._fullfileStatus = FULLFILE_STATUS.ERROR;
        this._fullfileInflightToken = null;
        this._notifyFullFile();
        throw new Error('Full-file request timeout');
      }
      // Sanitize to fixed safe error codes (never raw exception/path)
      const code = sanitizeFullFileError(err.message);
      this._fullfileError = code;
      this._fullfileStatus = isHostShortCode(code)
        ? FULLFILE_STATUS.UNAVAILABLE
        : FULLFILE_STATUS.ERROR;
      this._fullfileAvailable = false;
      this._fullfileEnabled = false;
      this._fullfileInflightToken = null;
      this._notifyFullFile();
      throw new Error(`Full-file discover failed: ${code}`);
    } finally {
      // Only clear our own token
      if (this._fullfileInflightToken === token) {
        this._fullfileInflightToken = null;
      }
    }
  }

  /** POST /api/analysis with {"command":"fullfile_start"|"fullfile_stop"}.
   *  If applyResponse is false (for fire-and-forget stop), the host response
   *  is acknowledged but NOT applied - local clear is the source of truth.
   *  Fire-and-forget errors only surface if the provided stopIntent is still current.
   *  @param {string} cmd - 'fullfile_start' or 'fullfile_stop'
   *  @param {boolean} applyResponse - if false, don't apply success response
   *  @param {number|null} stopIntent - the stop intent token to check for errors */
  async fullfileCommand(cmd, applyResponse = true, stopIntent = null) {
    if (cmd !== 'fullfile_start' && cmd !== 'fullfile_stop') {
      throw new Error('Invalid full-file command');
    }
    if (this._destroyed) {
      throw new Error('Analysis client destroyed');
    }
    this._fullfileRequestSeq += 1;
    const token = this._fullfileRequestSeq;
    this._fullfileInflightToken = token;
    try {
      const response = await this._fetchWithTimeout(API_ANALYSIS_PATH, {
        method: 'POST',
        headers: {
          [ANALYSIS_HEADER]: ANALYSIS_HEADER_VALUE,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({ command: cmd })
      });
      const data = await response.json();
      // Check HTTP/ok first: error responses (409) have minimal schema {ok:false,error:"code"}
      if (!response.ok || data.ok !== true) {
        const code = errorCodeOf(data) || `HTTP ${response.status}`;
        throw new Error(code);
      }
      // Success path: validate full schema
      validateFullFileResponse(data);
      // Stale guard: only apply if this request is still the current one
      if (this._destroyed || this._fullfileInflightToken !== token) {
        return this.getFullFileState();
      }
      if (applyResponse) {
        this._applyFullFileResponse(data);
      }
      this._fullfileInflightToken = null;
      this._notifyFullFile();
      return this.getFullFileState();
    } catch (err) {
      // Guard: only mutate if this request is still current and not destroyed
      if (this._destroyed || this._fullfileInflightToken !== token) {
        throw err;
      }
      if (err && err.name === 'AbortError') {
        // Timeout: set error state and notify BEFORE throwing
        if (applyResponse) {
          this._fullfileError = 'request_timeout';
          this._fullfileStatus = FULLFILE_STATUS.ERROR;
          this._notifyFullFile();
        } else if (stopIntent !== null && this._fullfileStopIntent === stopIntent) {
          // Local cleanup does not prove that the host cancelled its worker.
          this._fullfileError = 'request_timeout';
          this._fullfileStatus = FULLFILE_STATUS.ERROR;
          this._notifyFullFile();
        }
        this._fullfileInflightToken = null;
        throw new Error('Full-file request timeout');
      }
      // Sanitize to fixed safe error codes (never raw exception/path)
      const code = sanitizeFullFileError(err.message);
      // Apply error state if applyResponse=true, OR if fire-and-forget with current intent
      if (applyResponse || (stopIntent !== null && this._fullfileStopIntent === stopIntent)) {
        this._fullfileError = code;
        // Fire-and-forget stop failures (including host 409 rejection) MUST set ERROR
        // so UI renders error; IDLE+error is not visible.
        // Host short codes are treated as ERROR in fire-and-forget stop context.
        this._fullfileStatus = applyResponse && isHostShortCode(code)
          ? FULLFILE_STATUS.UNAVAILABLE
          : FULLFILE_STATUS.ERROR;
        this._notifyFullFile();
      }
      this._fullfileInflightToken = null;
      throw new Error(`Full-file command failed: ${code}`);
    } finally {
      // Only clear our own token
      if (this._fullfileInflightToken === token) {
        this._fullfileInflightToken = null;
      }
    }
  }

  /** Explicit Start of the whole-file pre-pass; polling starts only after
   *  the host really accepted it (enabled). Never called implicitly. */
  async fullfileStart() {
    this._retireStopIntent();
    await this.fullfileCommand('fullfile_start');
    if (this._fullfileEnabled) {
      this._fullfileStartPolling();
    }
  }

  /** Bounded Cancel: polling stops FIRST (and aborts its in-flight fetch),
   *  so a slow stop POST can never resurrect the loop.
   *  Fire-and-forget the POST: immediate local clear, async host reap.
   *  Host response is NOT applied (applyResponse=false) - local clear is source of truth.
   *  BUT: if stop POST fails and no newer intent has arrived, surface safe fixed ERROR
   *  (not UNAVAILABLE) so UI renders it; IDLE+error is not visible.
   *  Returns a promise that resolves IMMEDIATELY after local clear (fire-and-forget).
   *  POST failure is caught and handled in background; never thrown to caller. */
  async fullfileStop() {
    this._fullfileStopPolling();
    // Local clear first (increments sequence to invalidate pending GETs)
    this.fullfileLocalClear();
    // Record this stop intent - fire-and-forget errors only surface if still current.
    const stopIntent = this._fullfileRequestSeq + 1;
    this._fullfileStopIntent = stopIntent;
    // Fire-and-forget: start POST but don't await; handle failure in background
    this.fullfileCommand('fullfile_stop', false, stopIntent).catch(() => {});
    // Return immediately after local clear - fire-and-forget
    return Promise.resolve();
  }

  /** Retire stop intent: called by new start/discover/invalidate so old stop failures don't overwrite. */
  _retireStopIntent() {
    this._fullfileStopIntent = null;
  }

  /** Bounded polling of the separate full-file route: one outstanding fetch,
   *  250-500 ms interval, terminal states stop the loop, teardown aborts. */
  _fullfileStartPolling() {
    if (this._fullfilePolling || this._destroyed) return;
    this._fullfilePolling = true;
    this._fullfileSchedulePoll();
  }

  _fullfileStopPolling() {
    this._fullfilePolling = false;
    if (this._fullfilePollTimer) {
      clearTimeout(this._fullfilePollTimer);
      this._fullfilePollTimer = null;
    }
    if (this._fullfileInflightController) {
      this._fullfileInflightController.abort();
      this._fullfileInflightController = null;
    }
  }

  _fullfileSchedulePoll() {
    if (!this._fullfilePolling) return;
    this._fullfilePollTimer = setTimeout(() => {
      this._fullfilePollTimer = null;
      this._fullfilePollOnce();
    }, this._pollIntervalMs);
  }

  async _fullfilePollOnce() {
    if (!this._fullfilePolling || this._destroyed) return;
    if (this._fullfileInflightController) {
      // One outstanding fetch at most: skip this tick, never queue a second.
      this._fullfileSchedulePoll();
      return;
    }
    this._fullfileInflightController = new AbortController();
    this._fullfileRequestSeq += 1;
    const token = this._fullfileRequestSeq;
    this._fullfileInflightToken = token;
    try {
      const response = await this._fetchWithTimeout(API_FULLFILE_PATH, {
        method: 'GET',
        headers: { [ANALYSIS_HEADER]: ANALYSIS_HEADER_VALUE }
      }, FETCH_TIMEOUT_MS, this._fullfileInflightController.signal);
      const data = await response.json();
      // Stale guard: only apply if this request is still the current one
      if (this._destroyed || this._fullfileInflightToken !== token) {
        return;
      }
      validateFullFileResponse(data);
      if (!response.ok || data.ok !== true) {
        throw new Error(errorCodeOf(data) || `HTTP ${response.status}`);
      }
      this._applyFullFileResponse(data);
      this._fullfileInflightToken = null;
      this._notifyFullFile();
      // Terminal or not running: a finished (ready/error/cancelled), an
      // unavailable or a never-enabled pass must not keep a GET cadence.
      if (this._fullfileEnabled !== true
          || this._fullfileStatus === FULLFILE_STATUS.ERROR
          || this._fullfileStatus === FULLFILE_STATUS.UNAVAILABLE
          || this._fullfileStatus === FULLFILE_STATUS.CANCELLED
          || this._fullfileStatus === FULLFILE_STATUS.READY) {
        this._fullfileStopPolling();
        return;
      }
    } catch (err) {
      if (err && err.name === 'AbortError') {
        // Aborted by teardown or the Cancel: never reschedule from here.
      } else {
        // Stale guard: only apply error if this request is still current
        if (this._destroyed || this._fullfileInflightToken !== token) {
          return;
        }
        // Sanitize to fixed safe error codes (never raw exception/path)
        this._fullfileError = sanitizeFullFileError(err.message);
        this._fullfileStatus = FULLFILE_STATUS.ERROR;
        this._notifyFullFile();
        this._fullfileStopPolling();
        return;
      }
    } finally {
      if (this._fullfileInflightToken === token) {
        this._fullfileInflightToken = null;
      }
      this._fullfileInflightController = null;
    }
    if (this._fullfilePolling) {
      this._fullfileSchedulePoll();
    }
  }

  /** Invalidate the whole-file session on a SOURCE CHANGE: polling stops,
   *  the in-flight fetch aborts and the state returns to the documented idle
   *  default. The host's availability is CLEARED because a browser blob is
   *  never a full-file source; the control hides until configured media returns. */
  fullfileInvalidate() {
    this._fullfileStopPolling();
    this._retireStopIntent();
    // Invalidate all pending requests by advancing the sequence
    this._fullfileRequestSeq += 1;
    this._fullfileInflightToken = null;
    // Source change: new source (browser blob) is never a full-file source.
    // Clear available so control hides; it will reappear on next configured media.
    this._fullfileAvailable = false;
    this._fullfileEnabled = false;
    this._fullfileStatus = FULLFILE_STATUS.IDLE;
    this._fullfileError = null;
    this._fullfileIdentity = null;
    this._fullfileCoverage = null;
    this._fullfileCues = [];
    this._fullfileEof = false;
    this._fullfileCancelled = false;
    this._notifyFullFile();
  }

  /** Local clear for transport Stop: clears cues/state but PRESERVES available.
   *  The host endpoint still exists; control shows "Full-file SRT" ready to start.
   *  Does NOT await host POST; immediate local clear for responsive UI.
   *  Advances sequence to invalidate any pending GETs. */
  fullfileLocalClear() {
    this._fullfileStopPolling();
    // Invalidate pending GETs by advancing sequence
    this._fullfileRequestSeq += 1;
    this._fullfileInflightToken = null;
    // Preserve _fullfileAvailable: host endpoint still exists.
    this._fullfileEnabled = false;
    this._fullfileStatus = FULLFILE_STATUS.IDLE;
    this._fullfileError = null;
    this._fullfileIdentity = null;
    this._fullfileCoverage = null;
    this._fullfileCues = [];
    this._fullfileEof = false;
    this._fullfileCancelled = false;
    this._notifyFullFile();
  }

  /** Start translation (POST /api/analysis {"command":"translation_start"}). */
  async translationStart() {
    if (this._destroyed) {
      throw new Error('Analysis client destroyed');
    }
    const token = this._beginRequest();
    try {
      const response = await this._fetchWithTimeout(API_ANALYSIS_PATH, {
        method: 'POST',
        headers: {
          [ANALYSIS_HEADER]: ANALYSIS_HEADER_VALUE,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({ command: 'translation_start' })
      });
      const data = await response.json();
      validateAnalysisResponse(data);
      if (!response.ok || data.ok !== true) {
        throw new Error(errorCodeOf(data) || `HTTP ${response.status}`);
      }
      this._applyResponse(data);
      this._endRequest(token);
      this._notify();
      return this.getState();
    } catch (err) {
      if (err && err.name === 'AbortError') {
        throw new Error('Analysis request timeout');
      }
      this._lastError = err.message;
      this._notify();
      throw new Error(`Translation start failed: ${err.message}`);
    }
  }

  /** Stop translation (POST /api/analysis {"command":"translation_stop"}). */
  async translationStop() {
    if (this._destroyed) {
      throw new Error('Analysis client destroyed');
    }
    const token = this._beginRequest();
    try {
      const response = await this._fetchWithTimeout(API_ANALYSIS_PATH, {
        method: 'POST',
        headers: {
          [ANALYSIS_HEADER]: ANALYSIS_HEADER_VALUE,
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({ command: 'translation_stop' })
      });
      const data = await response.json();
      validateAnalysisResponse(data);
      if (!response.ok || data.ok !== true) {
        throw new Error(errorCodeOf(data) || `HTTP ${response.status}`);
      }
      this._applyResponse(data);
      this._endRequest(token);
      this._notify();
      return this.getState();
    } catch (err) {
      if (err && err.name === 'AbortError') {
        throw new Error('Analysis request timeout');
      }
      this._lastError = err.message;
      this._notify();
      throw new Error(`Translation stop failed: ${err.message}`);
    }
  }

  /** Bounded polling: one outstanding fetch, 250-500ms interval, stops on teardown/failure. */
  _startPolling() {
    if (this._polling || this._destroyed) return;
    this._polling = true;
    this._schedulePoll();
  }

  _stopPolling() {
    this._polling = false;
    if (this._pollTimer) {
      clearTimeout(this._pollTimer);
      this._pollTimer = null;
    }
    if (this._inflightController) {
      this._inflightController.abort();
      this._inflightController = null;
    }
  }

  _schedulePoll() {
    if (!this._polling) return;
    const interval = this._pollIntervalMs;
    this._pollTimer = setTimeout(() => {
      this._pollTimer = null;
      this._pollOnce();
    }, interval);
  }

  async _pollOnce() {
    if (!this._polling || this._destroyed) return;
    if (this._inflightController) {
      // One outstanding fetch at most: skip this tick, never queue a second.
      this._schedulePoll();
      return;
    }
    this._inflightController = new AbortController();
    const token = this._beginRequest();
    try {
      const response = await this._fetchWithTimeout(API_ANALYSIS_PATH, {
        method: 'GET',
        headers: { [ANALYSIS_HEADER]: ANALYSIS_HEADER_VALUE }
      }, FETCH_TIMEOUT_MS, this._inflightController.signal);
      const data = await response.json();
      validateAnalysisResponse(data);
      if (!response.ok || data.ok !== true) {
        throw new Error(errorCodeOf(data) || `HTTP ${response.status}`);
      }
      this._applyResponse(data);
      this._endRequest(token);
      this._notify();
      // Poll only while analysis is actually enabled: a backend Stop (or a
      // host that never enabled it) must not keep a 250ms GET cadence alive.
      // Terminal statuses stop polling too.
      if (this._enabled !== true
          || this._status === ANALYSIS_STATUS.ERROR
          || this._status === ANALYSIS_STATUS.UNAVAILABLE) {
        this._stopPolling();
        return;
      }
    } catch (err) {
      if (err && err.name === 'AbortError') {
        // Aborted by teardown or timeout: silent, polling already decided
        // by the caller; never reschedule from here.
      } else {
        this._lastError = err.message;
        this._status = ANALYSIS_STATUS.ERROR;
        this._notify();
        this._stopPolling();
        return;
      }
    } finally {
      if (this._inflightToken === token) {
        this._inflightToken = null;
      }
      this._inflightController = null;
    }
    if (this._polling) {
      this._schedulePoll();
    }
  }

  /** Update poll interval within bounds (for testing). */
  setPollInterval(ms) {
    this._pollIntervalMs = Math.max(MIN_POLL_INTERVAL_MS, Math.min(MAX_POLL_INTERVAL_MS, ms));
  }

  /** Teardown: stop polling, abort inflight, drop listeners. */
  destroy() {
    this._stopPolling();
    this._fullfileStopPolling();
    this._destroyed = true;
    this._listeners.clear();
    this._fullfileListeners.clear();
  }
}

// -- AI provisioning READINESS panel (ai.provision) -------------------------
//
// The offline AI companion is provisioned OUTSIDE this UI (a whisper-cpp binary
// with its model, or the faster-whisper model dir, plus the Argos package dir;
// the legacy wording is "Install the TIHULU offline AI companion first."). The
// host NEVER publishes native paths, model names or logs, so this panel can
// only report what the EXISTING endpoints publish: the ASR runtime present vs
// absent, and Argos translation ready vs unconfigured — always through the
// fixed short codes below. It never guesses WHICH companion component is
// missing, and it never claims a readiness the host did not report.
//
// Existing host endpoints ONLY (no new server route):
//   GET /api/analysis           AnalysisClient.discover()
//   GET /api/analysis/fullfile  AnalysisClient.fullfileDiscover()
// Both are issued ONLY by the explicit recheck action: the panel itself never
// polls, never downloads a model, never autoplays and issues no other request.

const READINESS_STATE = {
  PRESENT: 'present',       // the host reports the ASR runtime reachable
  ABSENT: 'absent',         // the host reports the companion NOT provisioned
  READY: 'ready',           // Argos pairs are configured
  UNCONFIGURED: 'unconfigured',
  ERROR: 'error',
  UNKNOWN: 'unknown'        // the host did not speak — never read as absent
};

/**
 * Fixed honest reason codes. The host short codes are the SAME allowlist codes
 * the endpoints already publish; the rest describe why a check cannot speak
 * for the host. Raw messages, paths, model names and logs never reach here.
 */
const READINESS_REASON = {
  NOT_CHECKED: 'not_checked',
  COMPANION_ABSENT: 'analysis_unavailable',
  MEDIA_NOT_CONFIGURED: 'media_not_configured',
  TRANSLATION_UNCONFIGURED: 'translation_not_configured',
  REQUEST_TIMEOUT: 'request_timeout',
  NETWORK_ERROR: 'network_error',
  UNKNOWN_ERROR: 'unknown_error'
};

/** Reasons that say "this check did not observe the host", never "absent". */
const READINESS_TRANSPORT_REASONS = new Set([
  READINESS_REASON.REQUEST_TIMEOUT,
  READINESS_REASON.NETWORK_ERROR,
  READINESS_REASON.UNKNOWN_ERROR
]);

const READINESS_ROOT_KEYS = ['whisper', 'argos', 'asr', 'recheck'];

function readinessReasonFromErrorMessage(raw) {
  const text = String(raw || '');
  if (text.toLowerCase().includes('timeout')) {
    return READINESS_REASON.REQUEST_TIMEOUT;
  }
  if (FULLFILE_ERROR_CODES.has(text)) {
    return text;
  }
  // The shipped client wraps a host code as "<action> failed: <code>": the
  // documented code is accepted ONLY as its own token inside the message.
  for (const code of FULLFILE_ERROR_CODES) {
    if (text.includes(code)) {
      return code;
    }
  }
  const sanitized = sanitizeFullFileError(text);
  return sanitized === READINESS_REASON.NETWORK_ERROR ? sanitized : READINESS_REASON.UNKNOWN_ERROR;
}

/**
 * Is this windowed state an actual OBSERVATION of the host? The client's
 * never-used initial snapshot (unavailable, no error, no completed request)
 * looks identical to a host answer without a code, but claiming anything from
 * it would be fabrication: the panel stays at not_checked until the client
 * reports either a completed request or an observed failure.
 */
function isObservedWindowedState(state) {
  if (!state || typeof state !== 'object') return false;
  if (state.requestToken !== null && state.requestToken !== undefined) return true;
  return typeof state.error === 'string' && state.error.length > 0;
}

/**
 * whisper row: the ASR runtime (whisper-cpp binary + model, or the
 * faster-whisper model dir) as the host reports it. A transport failure or an
 * unmapped failure reports UNKNOWN: the panel did not observe the host, so it
 * must not claim the companion is absent.
 */
function assessWhisper(analysis) {
  if (!analysis) {
    return { state: READINESS_STATE.UNKNOWN, reason: READINESS_REASON.NOT_CHECKED };
  }
  const unavailable = analysis.available !== true || analysis.status === ANALYSIS_STATUS.UNAVAILABLE;
  if (!unavailable) {
    return { state: READINESS_STATE.PRESENT, reason: null };
  }
  const code = typeof analysis.error === 'string' && analysis.error
    ? readinessReasonFromErrorMessage(analysis.error)
    : READINESS_REASON.UNKNOWN_ERROR;
  if (code === READINESS_REASON.COMPANION_ABSENT) {
    return { state: READINESS_STATE.ABSENT, reason: code };
  }
  // media_not_configured says the MEDIA is missing, not the companion; a
  // transport/unknown failure says the check did not observe the host. Both
  // stay UNKNOWN with the honest short code as the reason.
  return { state: READINESS_STATE.UNKNOWN, reason: code };
}

/** argos row: the translation half of the companion. */
function assessArgos(analysis) {
  if (!analysis) {
    return { state: READINESS_STATE.UNKNOWN, reason: READINESS_REASON.NOT_CHECKED };
  }
  const translation = analysis.translation;
  // The host contract: "translation is null if unconfigured", and the key is
  // optional on earlier hosts — both mean no Argos pair is configured here.
  if (!translation || typeof translation !== 'object' || translation.configured !== true) {
    return { state: READINESS_STATE.UNCONFIGURED, reason: READINESS_REASON.TRANSLATION_UNCONFIGURED };
  }
  if (translation.status === 'error') {
    const code = typeof translation.error === 'string' && translation.error
      ? readinessReasonFromErrorMessage(translation.error)
      : READINESS_REASON.UNKNOWN_ERROR;
    return { state: READINESS_STATE.ERROR, reason: code };
  }
  return { state: READINESS_STATE.READY, reason: null };
}

/**
 * Pure readiness assessment from one bounded pair of host snapshots (the
 * windowed GET /api/analysis state and the SEPARATE whole-file discovery
 * state), with no fetch, no clock and no DOM of its own. The windowed
 * snapshot is authoritative when it exists; the whole-file snapshot may only
 * corroborate the ASR route while the windowed GET has not answered yet.
 *
 * Returns the frozen-key panel state:
 *   whisper: { state, reason }  — whisper-cpp binary/model present vs absent
 *   argos:   { state, reason }  — Argos translation ready vs unconfigured
 *   asr:     { startAllowed, startDisabledReason }  — the honest Start gate
 *   recheck: { inFlight, checkedAt, failedReason }  — explicit recheck facts
 */
export function assessReadiness(input) {
  const source = input && typeof input === 'object' && !Array.isArray(input) ? input : {};
  const {
    analysis = null,
    fullfile = null,
    recheckInFlight = false,
    checkedAt = null,
    lastRecheckError = null
  } = source;
  let whisper = assessWhisper(analysis);
  if (!analysis && fullfile && fullfile.available === true) {
    // The separate whole-file discovery pattern of the shipped client did
    // answer: the same host serves the ASR route even though the windowed
    // GET never did.
    whisper = { state: READINESS_STATE.PRESENT, reason: null };
  }
  const argos = assessArgos(analysis);
  return {
    whisper,
    argos,
    asr: {
      // Start stays disabled until the host reports the runtime present, and
      // the disabled reason is always the honest short code of WHY. A runtime
      // error is not a provisioning verdict: an explicit Start may retry it.
      startAllowed: whisper.state === READINESS_STATE.PRESENT,
      startDisabledReason: whisper.state === READINESS_STATE.PRESENT ? null : whisper.reason
    },
    recheck: {
      inFlight: recheckInFlight === true,
      checkedAt: checkedAt === undefined ? null : checkedAt,
      failedReason: lastRecheckError || null
    }
  };
}

/**
 * The AI provisioning readiness panel bound to ONE existing AnalysisClient.
 * It adds NO polling of its own: it passively tracks the client's already
 * bounded windowed/full-file publications, and the ONLY requests it ever
 * issues are the two existing endpoint GETs of an explicit `recheck()`.
 */
export class ReadinessPanel {
  constructor(analysis) {
    if (!analysis || typeof analysis.subscribe !== 'function'
        || typeof analysis.discover !== 'function') {
      throw new Error('ReadinessPanel requires an AnalysisClient-like object');
    }
    this._analysis = analysis;
    this._analysisSnapshot = null;
    this._fullfileSnapshot = null;
    this._recheckInFlight = false;
    this._checkedAt = null;
    this._lastRecheckError = null;
    this._listeners = new Set();
    this._destroyed = false;
    this._unsubscribeAnalysis = analysis.subscribe((state) => {
      if (isObservedWindowedState(state)) {
        this._analysisSnapshot = state;
        this._notify();
      }
    });
    if (typeof analysis.subscribeFullFile === 'function') {
      this._unsubscribeFullFile = analysis.subscribeFullFile((state) => {
        this._fullfileSnapshot = state;
        this._notify();
      });
    } else {
      this._unsubscribeFullFile = null;
    }
  }

  /** Current panel state: a frozen-key object, safe to render directly. */
  getState() {
    return assessReadiness({
      analysis: this._analysisSnapshot,
      fullfile: this._fullfileSnapshot,
      recheckInFlight: this._recheckInFlight,
      checkedAt: this._checkedAt,
      lastRecheckError: this._lastRecheckError
    });
  }

  subscribe(listener) {
    this._listeners.add(listener);
    try {
      listener(this.getState());
    } catch (e) {
      console.error('Readiness listener error:', e);
    }
    return () => this._listeners.delete(listener);
  }

  /**
   * Explicit recheck: ONE bounded GET of each existing endpoint (the windowed
   * snapshot first, then the separate whole-file discovery), honoring the
   * client's own request contract. Only one recheck is ever outstanding: a
   * second call while the first is in flight changes nothing and issues no
   * fetch. Never throws — the panel records WHY a check could not speak.
   */
  async recheck() {
    if (this._destroyed || this._recheckInFlight) {
      return this.getState();
    }
    this._recheckInFlight = true;
    this._notify();
    let failed = null;
    try {
      await this._analysis.discover();
      if (typeof this._analysis.fullfileDiscover === 'function') {
        await this._analysis.fullfileDiscover();
      }
    } catch (err) {
      // The client also publishes its own failure state through its
      // subscribers; the panel keeps the last published snapshot here and
      // records WHY the explicit recheck could not speak for the host.
      failed = readinessReasonFromErrorMessage(err && err.message ? err.message : String(err));
    } finally {
      this._recheckInFlight = false;
      // A failed recheck NEVER refreshes the checked-at stamp: the previous
      // observation is what the panel is still showing.
      this._checkedAt = failed ? this._checkedAt : Date.now();
      this._lastRecheckError = failed;
      this._notify();
    }
    return this.getState();
  }

  _notify() {
    if (this._destroyed) return;
    for (const listener of this._listeners) {
      try {
        listener(this.getState());
      } catch (e) {
        console.error('Readiness listener error:', e);
      }
    }
  }

  destroy() {
    if (this._unsubscribeAnalysis) {
      this._unsubscribeAnalysis();
      this._unsubscribeAnalysis = null;
    }
    if (this._unsubscribeFullFile) {
      this._unsubscribeFullFile();
      this._unsubscribeFullFile = null;
    }
    this._destroyed = true;
    this._listeners.clear();
  }
}

export {
  AnalysisClient,
  ANALYSIS_STATUS,
  FULLFILE_STATUS,
  READINESS_STATE,
  READINESS_REASON,
  READINESS_ROOT_KEYS,
  READINESS_TRANSPORT_REASONS,
  validateAnalysisResponse,
  validateFullFileResponse,
  sameIdentity,
  MIN_POLL_INTERVAL_MS,
  MAX_POLL_INTERVAL_MS,
  MAX_CUES,
  MAX_FULLFILE_CUES,
  API_FULLFILE_PATH
};
