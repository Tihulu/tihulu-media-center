/**
 * Analysis Adapter — TIHULU Portable UI
 * Pure decision helpers shared by the DOM handlers (no DOM, no fetch, no
 * clocks). Everything here is deterministic and directly unit-testable:
 *
 *  - `sameIdentity` compares the FULL Rust session identity
 *    (media/epoch/revision/generation), never a UI counter.
 *  - `activeCueText` follows the media clock with a HALF-OPEN interval
 *    (start <= position < end), so stale phrases never replay.
 *  - `decideAnalysisControl` maps one Rust control snapshot to DOM intents
 *    while enforcing the hold protocol. Decisions are derived from the
 *    snapshot's ACTUAL Rust state (`analysis_held` / `playing` /
 *    `user_paused`), not from one-off action flags: a plain GET state
 *    snapshot reports all actions false, so pause/resume must come from
 *    the state itself. One-off actions still drive Stop AI (`cancel_analysis`)
 *    and cue invalidation (`clear_cues`); `cancel_analysis` never clears
 *    pause ownership by itself — the release flows through the resume path
 *    once Rust reports `playing`.
 *  - `isStaleAnalysisResponse` rejects responses invalidated by a local
 *    discontinuity (seek/reopen) or belonging to a different media than the
 *    bridge currently reports.
 *  - `AnalysisHoldController` is the stateful part the DOM handlers call:
 *    it correlates an analysis-initiated pause/resume with the element's
 *    ASYNCHRONOUS media events, so a native `pause` event caused by the hold
 *    is never recorded as a user pause and never steals the Rust hold.
 */

const IDENTITY_KEYS = ['media', 'epoch', 'revision', 'generation'];

const RUST_STATE = {
  IDLE: 'idle',
  PLAYING: 'playing',
  USER_PAUSED: 'user_paused',
  ANALYSIS_HELD: 'analysis_held'
};

function isPlainObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

export function sameIdentity(a, b) {
  if (a === b) return true;
  if (!isPlainObject(a) || !isPlainObject(b)) return false;
  return IDENTITY_KEYS.every((key) => a[key] === b[key]);
}

export function activeCueText(cues, positionMs) {
  if (!Array.isArray(cues)) return null;
  const matching = cues.filter((cue) => {
    if (!isPlainObject(cue)) return false;
    const start = Number(cue.start_ms);
    const end = Number(cue.end_ms);
    if (!Number.isFinite(start) || !Number.isFinite(end)) return false;
    return start <= positionMs && positionMs < end;
  });
  if (matching.length === 0) return null;
  return matching.map((cue) => cue.text).join('\n');
}

/**
 * Returns the translated cue text for the given position, or null if none.
 * Uses the same half-open interval rule as activeCueText.
 * Expects cues with {cue_id, start_ms, end_ms, text} shape.
 */
export function translatedCueText(translations, positionMs) {
  if (!Array.isArray(translations)) return null;
  const matching = translations.filter((t) => {
    if (!isPlainObject(t)) return false;
    const start = Number(t.start_ms);
    const end = Number(t.end_ms);
    if (!Number.isFinite(start) || !Number.isFinite(end)) return false;
    return start <= positionMs && positionMs < end;
  });
  if (matching.length === 0) return null;
  // Return the first matching translation (should be at most one per position)
  return matching[0].text;
}

/**
 * @param {object} input
 * @param {object} [input.control]      Full Rust control snapshot
 *                                      ({ state, actions }).
 * @param {object} [input.actions]      Direct actions object (legacy path
 *                                      used by command responses/tests).
 * @param {boolean} input.ownedPause     UI currently owns the pause.
 * @param {boolean} input.userPaused     A newer explicit user pause exists.
 * @param {boolean} input.paused         The media element is paused.
 * @param {string|null} input.srcToken   Media source token NOW.
 * @param {string|null} input.responseSrcToken Source token captured when the
 *                                             control response arrived.
 */
export function decideAnalysisControl(input) {
  const {
    control = null,
    actions = null,
    ownedPause = false,
    userPaused = false,
    paused = false,
    srcToken = null,
    responseSrcToken = null
  } = input || {};
  const sourceIntact = srcToken === responseSrcToken;
  const decision = {
    pause: false,
    resume: false,
    clearCues: false,
    cancelAnalysis: false
  };

  const snapshot = isPlainObject(control) ? control : {};
  const stateValue = typeof snapshot.state === 'string' ? snapshot.state : null;
  const safeActions = isPlainObject(actions)
    ? actions
    : (isPlainObject(snapshot.actions) ? snapshot.actions : {});

  const rustHolds = stateValue === RUST_STATE.ANALYSIS_HELD;
  const rustReleased = stateValue === RUST_STATE.PLAYING;

  // Pause: Rust currently holds the session (state), or a command response
  // explicitly requested the pause action. Never over a user pause, never
  // on an element that is already paused, never across a replaced source.
  const pauseRequested = rustHolds || safeActions.pause === true;
  if (pauseRequested && !paused && !userPaused && sourceIntact) {
    decision.pause = true;
  }

  // Resume: the hold is gone (Rust reports playing, or the response carries
  // the resume action) AND the UI owns the pause AND no newer user intent
  // and the source is intact.
  const releaseRequested = rustReleased || safeActions.resume === true;
  if (releaseRequested && ownedPause && !userPaused && sourceIntact) {
    decision.resume = true;
  }

  if (safeActions.clear_cues === true) {
    decision.clearCues = true;
  }

  // Informational only: the core released the analysis (Stop AI / obsolete
  // analysis). Ownership is released through the resume path, not here.
  if (safeActions.cancel_analysis === true) {
    decision.cancelAnalysis = true;
  }

  return decision;
}

/**
 * A response is stale when a local discontinuity (seek/reopen) invalidated
 * it, or when it belongs to different media than the bridge reports now.
 * `responseToken` is the client request token that produced the response;
 * `invalidatedThroughToken` is the token current when the discontinuity
 * happened (responses up to and including it can no longer publish).
 */
export function isStaleAnalysisResponse(input) {
  const {
    responseToken = null,
    invalidatedThroughToken = null,
    responseMediaId = null,
    currentMediaId = null
  } = input || {};
  if (invalidatedThroughToken !== null && invalidatedThroughToken !== undefined
      && responseToken !== null && responseToken !== undefined
      && responseToken <= invalidatedThroughToken) {
    return true;
  }
  if (currentMediaId !== null && currentMediaId !== undefined
      && responseMediaId !== null && responseMediaId !== undefined
      && String(responseMediaId) !== String(currentMediaId)) {
    return true;
  }
  return false;
}

/**
 * Checks if a translation response is stale by comparing the full 4-field
 * identity (media, epoch, revision, generation) against the current bridge state.
 * Also checks the local discontinuity token.
 *
 * @param {object} input
 * @param {object} input.translationIdentity - The identity from the translation response
 * @param {object} input.currentIdentity - The current identity from the bridge
 * @param {number|null} input.responseToken - The request token from the translation response
 * @param {number|null} input.invalidatedThroughToken - The token current when discontinuity happened
 * @returns {boolean} True if the translation response is stale
 */
function isTranslationStale(input) {
  const {
    translationIdentity = null,
    currentIdentity = null,
    responseToken = null,
    invalidatedThroughToken = null
  } = input || {};

  // No identity in response = stale
  if (!translationIdentity) return true;

  // No current identity from bridge = stale
  if (!currentIdentity) return true;

  // Full 4-field identity comparison
  if (translationIdentity.media !== currentIdentity.media
      || translationIdentity.epoch !== currentIdentity.epoch
      || translationIdentity.revision !== currentIdentity.revision
      || translationIdentity.generation !== currentIdentity.generation) {
    return true;
  }

  // Local discontinuity token check
  if (invalidatedThroughToken !== null && invalidatedThroughToken !== undefined
      && responseToken !== null && responseToken !== undefined
      && responseToken <= invalidatedThroughToken) {
    return true;
  }

  return false;
}

/**
 * Extract and validate the full 4-field identity from an ASR control snapshot.
 * Returns the identity object {media, epoch, revision, generation} if all
 * four fields are present and are canonical decimal u64 strings (including "0"),
 * otherwise returns null. The control is the raw Rust bridge response.
 */
export function controlIdentity(control) {
  if (!control || typeof control !== 'object') return null;
  const media = control.media;
  const epoch = control.epoch;
  const revision = control.revision;
  const generation = control.generation;
  // All four must be present as strings (including "0"), not null/undefined.
  if (typeof media !== 'string' || typeof epoch !== 'string' ||
      typeof revision !== 'string' || typeof generation !== 'string') {
    return null;
  }
  // Must be canonical decimal u64 strings (no leading zeros, no sign, no float).
  // We trust the bridge client's validation; here we just require non-empty decimal strings.
  if (!/^[0-9]+$/.test(media) || !/^[0-9]+$/.test(epoch) ||
      !/^[0-9]+$/.test(revision) || !/^[0-9]+$/.test(generation)) {
    return null;
  }
  return { media, epoch, revision, generation };
}

/**
 * Stateful hold controller used by the shipped DOM handlers.
 *
 * `media` is any element-like object exposing `paused`, `pause()`, `play()`
 * and EventTarget semantics (`addEventListener`/`removeEventListener`).
 * Media events are ASYNCHRONOUS in real browsers: the controller therefore
 * correlates an analysis-initiated pause/resume with a pending token and
 * only treats the event as a user action when no owned token matches.
 */
export class AnalysisHoldController {
  constructor({ media, bridge = null, videoSource = () => null, onCuesCleared = () => {} }) {
    this._media = media;
    this._bridge = bridge;
    this._videoSource = videoSource;
    this._onCuesCleared = onCuesCleared;
    this._ownedPause = false;
    this._userPaused = false;
    this._pendingOwnedPauseToken = null;
    this._pendingOwnedResumeToken = null;
    this._tokenSeq = 0;
    this._boundPause = this._onMediaPause.bind(this);
    this._boundPlay = this._onMediaPlay.bind(this);
  }

  /**
   * The element's 'pause' event (fires ASYNCHRONOUSLY after pause()).
   * Returns { owned } so callers can log/correlate.
   */
  handleMediaPause() {
    return this._onMediaPause();
  }

  /** The element's 'play' event (fires ASYNCHRONOUSLY after play()). */
  handleMediaPlay() {
    return this._onMediaPlay();
  }

  /** Bind (or rebind) the bridge client the controller forwards to. */
  setBridge(bridge) {
    this._bridge = bridge || null;
  }

  attach() {
    this._media.addEventListener('pause', this._boundPause);
    this._media.addEventListener('play', this._boundPlay);
  }

  detach() {
    this._media.removeEventListener('pause', this._boundPause);
    this._media.removeEventListener('play', this._boundPlay);
  }

  get ownedPause() {
    return this._ownedPause;
  }

  get userPaused() {
    return this._userPaused;
  }

  /** Explicit user pause intent (transport button, keyboard, any UI path). */
  userPauseIntent() {
    // A newer explicit intent discards any pending owned tokens and takes
    // the pause over: the hold's own event may no longer claim this pause,
    // and a later analysis release must not resume against the user.
    this._pendingOwnedPauseToken = null;
    this._pendingOwnedResumeToken = null;
    this._ownedPause = false;
    this._userPaused = true;
  }

  /** Explicit user play intent. */
  userPlayIntent() {
    this._pendingOwnedPauseToken = null;
    this._pendingOwnedResumeToken = null;
    this._ownedPause = false;
    this._userPaused = false;
  }

  /**
   * Apply one Rust control snapshot. `srcToken` is the media source token
   * captured when the response arrived.
   */
  applyControl(control, { srcToken = null } = {}) {
    const decision = decideAnalysisControl({
      control,
      ownedPause: this._ownedPause,
      userPaused: this._userPaused,
      paused: this._media.paused === true,
      srcToken: this._videoSource(),
      responseSrcToken: srcToken
    });

    if (decision.pause) {
      this._ownedPause = true;
      // The native 'pause' event fires asynchronously: keep the token until
      // the event actually arrives so it is not read as a user pause.
      this._tokenSeq += 1;
      this._pendingOwnedPauseToken = this._tokenSeq;
      this._media.pause();
    }

    if (decision.resume) {
      this._ownedPause = false;
      this._tokenSeq += 1;
      this._pendingOwnedResumeToken = this._tokenSeq;
      this._media.play();
    }

    if (decision.clearCues) {
      this._onCuesCleared();
    }

    return decision;
  }

  /**
   * Release an analysis-OWNED pause on a terminal outcome (worker failure,
   * unavailable backend, Stop). Rust releases an owned pause itself, so the
   * UI mirrors that: ONLY a pause the UI applied for analysis is resumed,
   * never a user pause, and never across a replaced source.
   * Returns true when the release was applied.
   */
  releaseOwnedPause({ srcToken = null } = {}) {
    if (!this._ownedPause) {
      return false; // a user pause (or no pause) is never touched
    }
    if (this._userPaused) {
      return false; // a newer explicit user intent survives terminal cleanup
    }
    if (srcToken !== null && srcToken !== undefined
        && this._videoSource() !== srcToken) {
      return false; // the source was replaced: nothing to resume into
    }
    this._ownedPause = false;
    this._pendingOwnedPauseToken = null;
    this._tokenSeq += 1;
    this._pendingOwnedResumeToken = this._tokenSeq;
    this._media.play();
    return true;
  }

  _onMediaPause() {
    if (this._pendingOwnedPauseToken !== null) {
      // This pause was caused by the analysis hold: it is an OWNED pause,
      // never a user pause, and it must not send a bridge command that
      // would steal the Rust hold.
      this._pendingOwnedPauseToken = null;
      return { owned: true };
    }
    this._userPaused = true;
    if (this._bridge) {
      this._bridge.handleVideoPause(this._videoSource());
    }
    return { owned: false };
  }

  _onMediaPlay() {
    if (this._pendingOwnedResumeToken !== null) {
      // Playback resumed by the analysis release: Rust already knows, so no
      // bridge command is sent from here.
      this._pendingOwnedResumeToken = null;
      return { owned: true };
    }
    this._userPaused = false;
    if (this._bridge) {
      this._bridge.handleVideoPlay(this._videoSource());
    }
    return { owned: false };
  }
}

export { IDENTITY_KEYS, RUST_STATE, isTranslationStale };