/**
 * Analysis Client — TIHULU Portable UI
 * Same-origin HTTP client for the optional ASR analysis endpoint.
 * No dependencies, testable with stub fetch that honors AbortSignal.
 *
 * HTTP contract (READ-ONLY; owned by the Rust/host reviewers):
 *   GET  /api/analysis  requires X-Tihulu-Client: 1
 *   POST /api/analysis  body exactly {"command":"start"} or {"command":"stop"},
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
 *     "control": null
 *   }
 *   status is one of "unavailable|idle|analyzing|ready|error"
 *   identity is {media,epoch,revision,generation}, each a decimal u64 string
 *   coverage is {start_ms,end_ms} in decimal media milliseconds
 *   cues are bounded {start_ms,end_ms,text} from the current identity only
 *   control is the actual current Rust bridge response schema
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

const ANALYSIS_STATUS = {
  UNAVAILABLE: 'unavailable',
  IDLE: 'idle',
  ANALYZING: 'analyzing',
  READY: 'ready',
  ERROR: 'error'
};

const MIN_POLL_INTERVAL_MS = 250;
const MAX_POLL_INTERVAL_MS = 500;
const FETCH_TIMEOUT_MS = 5000;
const MAX_CUES = 64;

const DECIMAL = /^[0-9]+$/;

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

function validateIdentity(identity) {
  if (identity === null || identity === undefined) return true;
  if (typeof identity !== 'object' || Array.isArray(identity)) return false;
  return IDENTITY_KEYS.every((key) => isU64String(identity[key]));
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

function validateAnalysisResponse(data) {
  if (data === null || typeof data !== 'object' || Array.isArray(data)) {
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
      requestToken: this._lastRequestToken,
      inflightToken: this._inflightToken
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
    this._destroyed = true;
    this._listeners.clear();
  }
}

export {
  AnalysisClient,
  ANALYSIS_STATUS,
  validateAnalysisResponse,
  sameIdentity,
  MIN_POLL_INTERVAL_MS,
  MAX_POLL_INTERVAL_MS,
  MAX_CUES
};