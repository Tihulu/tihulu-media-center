// SPDX-License-Identifier: GPL-2.0-or-later
//! Explicit playback state and the analysis-hold protocol.
//!
//! This is the portable port of the production native hold logic
//! (`MediaWidget::poll` and `MediaWidget::tihuluSetFileCaptionHold` in the
//! Kaffeine-derived application). The invariants preserved here are:
//!
//! 1. **Identity gating.** An analysis result is only trusted when its media
//!    identity, position epoch, processing revision *and* analysis
//!    generation all match the current session. Any mismatch rejects it and
//!    clears captions (legacy `clearCaption()` on `!fileClockMatches`).
//! 2. **Half-open coverage against the controller's own playhead.** Only an
//!    acknowledgement covering `start <= playhead < end` of the *current*
//!    playhead may release a hold (legacy
//!    `analyzed_start_ms <= position && analyzed_end_ms > position` with
//!    `position = getPosition()`). A worker-reported position is never used:
//!    the player clock only moves through [`Intent::Seek`] (discontinuity)
//!    and [`Intent::PositionUpdate`] (normal progress).
//! 3. **Monotonic freshness.** The analysis generation advances on every
//!    session restart (start, stop, open, processing Apply) and is never
//!    reset, not even on same-media reopen, so results of an older worker
//!    can never satisfy a fresh hold.
//! 4. **No timeout release.** Elapsed time never releases a hold by itself;
//!    the legacy "configured seconds elapsed" resume was removed on purpose.
//!    There is deliberately no clock or timer intent in this API.
//! 5. **User pause is sacred.** Resuming after release only happens when the
//!    pause was applied by the analysis hold (`AnalysisHeld`). A user pause
//!    or a user resume during analysis is never undone by the core.
//! 6. **Stop AI releases an owned hold.** Cancelling analysis (or stopping
//!    media) releases the application-owned pause instead of leaving
//!    playback stuck, but still never unpauses a user pause.
//! 7. **Seek re-arms.** Every discontinuity advances the position epoch,
//!    marks the session incomplete again and invalidates pending analysis
//!    and cues.
//! 8. **Appearance is separate.** Cosmetic changes do not change the
//!    processing revision and never invalidate analysis; processing Apply
//!    does invalidate it.
//! 9. **Fail-closed exhaustion.** If a `u64` epoch or generation counter is
//!    exhausted, analysis is terminated deterministically: the owned pause
//!    is released (like Stop AI) and no stale result is ever accepted.
//!    Counters are never wrapped or reset to reuse old numbers.

use crate::cue::CueIdentity;
use crate::time::{AnalysisGeneration, MediaId, MediaMs, PositionEpoch, ProcessingRevision};

/// Explicit playback state. Exactly one of these is always current.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub enum PlaybackState {
    /// No media is open, or media is stopped.
    #[default]
    Idle,
    /// Playing, no analysis hold applied.
    Playing,
    /// The user paused. Analysis may be pending; the core will never resume.
    UserPaused,
    /// Paused by the analysis hold: the core asked the adapter to pause and
    /// the pause is still owned by the analysis session.
    AnalysisHeld,
}

impl PlaybackState {
    /// Whether an adapter pause is currently applied on behalf of analysis.
    pub fn is_analysis_held(self) -> bool {
        matches!(self, PlaybackState::AnalysisHeld)
    }

    /// Whether the user explicitly paused.
    pub fn is_user_paused(self) -> bool {
        matches!(self, PlaybackState::UserPaused)
    }
}

/// One current-position acknowledgement from an analysis backend.
///
/// The interval `start..end` is checked against the **controller's own
/// playhead** (advanced by [`Intent::PositionUpdate`] / [`Intent::Seek`]),
/// never against a position claimed by the worker: a forged or stale worker
/// position cannot move the player clock or release a hold by itself.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct AckCoverage {
    /// Opaque media identity the result belongs to.
    pub media: MediaId,
    /// Position epoch of the analyzed source mapping.
    pub epoch: PositionEpoch,
    /// Processing revision the result was produced with.
    pub revision: ProcessingRevision,
    /// Monotonic generation of the analysis session that produced it.
    pub generation: AnalysisGeneration,
    /// Start of the analyzed interval (inclusive), media timeline.
    pub start: MediaMs,
    /// End of the analyzed interval (exclusive), media timeline.
    pub end: MediaMs,
}

/// Why an acknowledgement was refused.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AckRejection {
    /// Media identity, epoch, revision or generation did not match the
    /// current session: a stale or foreign result.
    StaleIdentity,
    /// The interval is unusable (`end < start`).
    InvalidInterval,
    /// No analysis hold is armed or the session is already satisfied: a
    /// repeated or duplicate acknowledgement must not change anything.
    NoPendingHold,
    /// The interval does not cover the controller's current playhead
    /// (`start <= playhead < end`).
    NotCovering,
}

/// Result of feeding an acknowledgement to the controller.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AckOutcome {
    /// Accepted; a hold may have been released (see [`Outcome`]).
    Accepted,
    /// Refused, with the reason.
    Rejected(AckRejection),
}

/// Requests an adapter must act on. Allocation-free: each is a plain flag,
/// so no intent can ever allocate unboundedly.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct Outcome {
    /// State after the intent was applied.
    pub state: PlaybackState,
    /// Adapter should pause playback (the analysis hold was applied).
    pub pause_requested: bool,
    /// Adapter should resume playback (the analysis hold was released).
    pub resume_requested: bool,
    /// Pending analysis results are obsolete; cancel in-flight work.
    pub analysis_invalidated: bool,
    /// Displayed and queued captions belong to an invalidated session;
    /// clear them (legacy `clearCaption()`), they must not be replayed.
    pub cues_invalidated: bool,
}

impl Outcome {
    /// Whether the outcome asks the adapter to do anything.
    pub fn requests_action(&self) -> bool {
        self.pause_requested
            || self.resume_requested
            || self.analysis_invalidated
            || self.cues_invalidated
    }
}

/// Intent from the user, the player or an analysis backend.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Intent {
    /// Open (or replace) the current media. Fresh epoch and generation.
    OpenMedia(MediaId),
    /// Start/resume playback of the open media.
    StartPlayback,
    /// The user pressed pause.
    UserPause,
    /// The user pressed play (from `UserPaused` or during an analysis hold).
    UserResume,
    /// Ordinary playhead progress (normal playback advance).
    ///
    /// This deliberately does **not** advance the position epoch: normal
    /// progress is not a discontinuity. Discontinuities must use
    /// [`Intent::Seek`] so stale results are invalidated.
    PositionUpdate(MediaMs),
    /// A position discontinuity was detected (seek, backward jump, forward
    /// jump beyond elapsed). Carries the new media-timeline playhead.
    ///
    /// Adapters own discontinuity detection: the core never samples clocks.
    Seek(MediaMs),
    /// Arm an analysis hold for the current media/epoch/revision.
    StartAnalysis,
    /// Current-position acknowledgement from the analysis backend.
    AckCoverage(AckCoverage),
    /// Stop AI / analysis cancelled / caption service stopped.
    StopAnalysis,
    /// Media stopped by the player.
    StopMedia,
    /// A processing option was applied (ASR model, dialogue focus, speaker
    /// processing). Invalidates pending analysis and cues, even when the
    /// revision number is unchanged or rolled back.
    ApplyProcessingRevision(ProcessingRevision),
    /// A cosmetic appearance change was applied (position, size, colours,
    /// caption offset). Never invalidates analysis.
    ApplyAppearance,
}

/// Internal record of an armed analysis hold.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct HoldRecord {
    media: MediaId,
    epoch: PositionEpoch,
    revision: ProcessingRevision,
    generation: AnalysisGeneration,
    /// `true` while the core owns an applied adapter pause.
    applied: bool,
}

/// Portable playback hold controller.
///
/// The controller owns no clock, thread, path or OS resource: it is a pure
/// state machine advanced by [`Intent`]s and answered with [`Outcome`]s.
#[derive(Clone, Debug)]
pub struct HoldController {
    media: Option<MediaId>,
    epoch: PositionEpoch,
    revision: ProcessingRevision,
    generation: AnalysisGeneration,
    state: PlaybackState,
    hold: Option<HoldRecord>,
    /// Legacy `tihuluBufferSessionDone_`: analysis satisfied for this session.
    session_done: bool,
    /// Legacy `tihuluFileCaptionHoldEnabled`: analysis wanted at all.
    analysis_enabled: bool,
    playhead: MediaMs,
    /// Terminal fail-closed state after counter exhaustion: analysis can
    /// never be armed again and no acknowledgement is ever accepted.
    exhausted: bool,
}

impl Default for HoldController {
    fn default() -> Self {
        HoldController {
            media: None,
            epoch: PositionEpoch::FIRST,
            revision: ProcessingRevision::INITIAL,
            generation: AnalysisGeneration::INITIAL,
            state: PlaybackState::Idle,
            hold: None,
            session_done: false,
            analysis_enabled: false,
            playhead: MediaMs::ZERO,
            exhausted: false,
        }
    }
}

impl HoldController {
    /// Fresh controller: no media, nothing armed.
    pub fn new() -> Self {
        Self::default()
    }

    /// Current state.
    pub fn state(&self) -> PlaybackState {
        self.state
    }

    /// Open media identity, if any.
    pub fn media(&self) -> Option<MediaId> {
        self.media
    }

    /// Current position epoch.
    pub fn epoch(&self) -> PositionEpoch {
        self.epoch
    }

    /// Current processing revision.
    pub fn revision(&self) -> ProcessingRevision {
        self.revision
    }

    /// Current analysis generation.
    pub fn generation(&self) -> AnalysisGeneration {
        self.generation
    }

    /// Last known playhead (moved only by seeks and position updates).
    pub fn playhead(&self) -> MediaMs {
        self.playhead
    }

    /// Whether an analysis session currently owns or wants a pause.
    pub fn analysis_armed(&self) -> bool {
        self.analysis_enabled && self.hold.is_some() && !self.exhausted
    }

    /// Whether the current analysis session is already satisfied.
    pub fn session_satisfied(&self) -> bool {
        self.session_done
    }

    /// Full session identity for cue scheduling, or `None` without media.
    ///
    /// Adapters stamp queued cues with this and poll the [`CueQueue`] with
    /// it, so a restart (generation) or a source change (media) purges old
    /// cues even when epoch and revision are unchanged.
    pub fn cue_identity(&self) -> Option<CueIdentity> {
        self.media.map(|media| CueIdentity {
            media,
            epoch: self.epoch,
            revision: self.revision,
            generation: self.generation,
        })
    }

    /// Whether a `u64` counter was exhausted and analysis is terminally
    /// disabled (fail-closed). Adapters must surface this as a hard stop.
    pub fn counters_exhausted(&self) -> bool {
        self.exhausted
    }

    /// Apply one intent and return the resulting state plus adapter requests.
    pub fn apply(&mut self, intent: Intent) -> Outcome {
        let mut outcome = Outcome {
            state: self.state,
            ..Outcome::default()
        };
        match intent {
            Intent::OpenMedia(media) => self.open_media(media, &mut outcome),
            Intent::StartPlayback => self.start_playback(),
            Intent::UserPause => self.user_pause(),
            Intent::UserResume => self.user_resume(),
            Intent::PositionUpdate(playhead) => self.playhead = playhead,
            Intent::Seek(playhead) => self.seek(playhead, &mut outcome),
            Intent::StartAnalysis => self.start_analysis(&mut outcome),
            Intent::AckCoverage(ack) => {
                if self.ack_coverage(ack) == AckOutcome::Accepted {
                    // The player clock is NOT taken from the worker: it only
                    // moved through Intent::Seek / Intent::PositionUpdate.
                    self.release_hold(&mut outcome);
                }
            }
            Intent::StopAnalysis => self.stop_analysis(&mut outcome),
            Intent::StopMedia => self.stop_media(&mut outcome),
            Intent::ApplyProcessingRevision(revision) => {
                self.apply_revision(revision, &mut outcome)
            }
            // Cosmetic appearance changes are intentionally a no-op in the
            // core: ASR is not invalidated and no state changes.
            Intent::ApplyAppearance => {}
        }
        outcome.state = self.state;
        outcome
    }

    /// Advance the analysis generation, or fail closed when exhausted.
    fn advance_generation(&mut self) -> bool {
        match self.generation.next() {
            Some(generation) => {
                self.generation = generation;
                true
            }
            None => false,
        }
    }

    /// Terminal fail-closed stop: analysis is disabled forever, the owned
    /// pause is released deterministically (never a user pause), and no
    /// acknowledgement can ever be accepted again.
    fn fail_closed(&mut self, outcome: &mut Outcome) {
        self.exhausted = true;
        self.analysis_enabled = false;
        self.session_done = false;
        self.hold = None;
        if self.state == PlaybackState::AnalysisHeld {
            self.state = PlaybackState::Playing;
            outcome.resume_requested = true;
        }
        self.invalidate(outcome);
    }

    fn open_media(&mut self, media: MediaId, outcome: &mut Outcome) {
        self.media = Some(media);
        self.state = PlaybackState::Idle;
        self.analysis_enabled = false;
        self.session_done = false;
        self.playhead = MediaMs::ZERO;
        self.hold = None;
        // A reopened media (even the same identity) never reuses epoch or
        // generation numbers: old acknowledgements stay stale forever.
        let Some(epoch) = self.epoch.next() else {
            self.fail_closed(outcome);
            return;
        };
        self.epoch = epoch;
        if !self.advance_generation() {
            self.fail_closed(outcome);
            return;
        }
        self.invalidate(outcome);
    }

    fn start_playback(&mut self) {
        if !self.exhausted && self.state == PlaybackState::Idle && self.media.is_some() {
            self.state = PlaybackState::Playing;
        }
        // Starting playback of an analysis-held session would break the
        // "analysis owns the pause" contract; only a user resume exists.
    }

    fn user_pause(&mut self) {
        match self.state {
            PlaybackState::Playing => self.state = PlaybackState::UserPaused,
            // The user takes over the pause; the hold stays armed but no
            // longer owns the pause, so a later release cannot resume.
            PlaybackState::AnalysisHeld => {
                if let Some(hold) = self.hold.as_mut() {
                    hold.applied = false;
                }
                self.state = PlaybackState::UserPaused;
            }
            PlaybackState::Idle | PlaybackState::UserPaused => {}
        }
    }

    fn user_resume(&mut self) {
        match self.state {
            PlaybackState::UserPaused => self.state = PlaybackState::Playing,
            // Resuming during an analysis hold: the analysis is still owed,
            // the hold stays armed but the pause is no longer owned by it.
            PlaybackState::AnalysisHeld => {
                if let Some(hold) = self.hold.as_mut() {
                    hold.applied = false;
                }
                self.state = PlaybackState::Playing;
            }
            PlaybackState::Idle | PlaybackState::Playing => {}
        }
    }

    fn seek(&mut self, playhead: MediaMs, outcome: &mut Outcome) {
        let Some(media) = self.media else {
            return; // no source: nothing to invalidate
        };
        if self.exhausted {
            self.invalidate(outcome);
            return;
        }
        self.playhead = playhead;
        self.session_done = false;
        let Some(epoch) = self.epoch.next() else {
            self.fail_closed(outcome);
            return;
        };
        self.epoch = epoch;
        if self.analysis_enabled {
            // A hold that already owns the pause stays applied: the freeze
            // simply continues for the new position.
            let already_held = self.state == PlaybackState::AnalysisHeld;
            self.hold = Some(HoldRecord {
                media,
                epoch,
                revision: self.revision,
                generation: self.generation,
                applied: self.state == PlaybackState::Playing || already_held,
            });
            if self.state == PlaybackState::Playing {
                self.state = PlaybackState::AnalysisHeld;
                outcome.pause_requested = true;
            }
        } else {
            self.hold = None;
        }
        self.invalidate(outcome);
    }

    fn start_analysis(&mut self, outcome: &mut Outcome) {
        if self.media.is_none() || self.exhausted {
            // No media, or terminally exhausted: analysis is not armed
            // (legacy ignored it without media).
            self.invalidate(outcome);
            return;
        }
        // A restart always advances the generation, so results of any
        // previous worker (or a previous StartAnalysis) are stale.
        if !self.advance_generation() {
            self.fail_closed(outcome);
            return;
        }
        self.analysis_enabled = true;
        self.session_done = false;
        // Restarting analysis always invalidates previous in-flight results.
        self.invalidate(outcome);
        let already_held = self.state == PlaybackState::AnalysisHeld;
        let applied = self.state == PlaybackState::Playing || already_held;
        self.hold = Some(HoldRecord {
            media: self.media.unwrap_or_default(),
            epoch: self.epoch,
            revision: self.revision,
            generation: self.generation,
            applied,
        });
        if self.state == PlaybackState::Playing {
            self.state = PlaybackState::AnalysisHeld;
            outcome.pause_requested = true;
        }
        // User-paused or idle: the hold is armed but must not unpause or
        // pause anything on its own.
    }

    /// Validate an acknowledgement against the current session.
    fn ack_coverage(&self, ack: AckCoverage) -> AckOutcome {
        let Some(hold) = self.hold else {
            return AckOutcome::Rejected(AckRejection::NoPendingHold);
        };
        if self.session_done {
            // Repeated or duplicate acknowledgement: never resume twice.
            return AckOutcome::Rejected(AckRejection::NoPendingHold);
        }
        if ack.media != self.media.unwrap_or_default()
            || ack.epoch != hold.epoch
            || ack.revision != hold.revision
            || ack.generation != hold.generation
        {
            return AckOutcome::Rejected(AckRejection::StaleIdentity);
        }
        if ack.end < ack.start {
            return AckOutcome::Rejected(AckRejection::InvalidInterval);
        }
        // Coverage is evaluated against the controller's own playhead; a
        // worker-claimed position is never trusted to release a hold.
        if self.playhead.covered_by(ack.start, ack.end) {
            AckOutcome::Accepted
        } else {
            AckOutcome::Rejected(AckRejection::NotCovering)
        }
    }

    /// Release an approved analysis hold, honouring user-pause ownership.
    fn release_hold(&mut self, outcome: &mut Outcome) {
        self.session_done = true;
        self.hold = None;
        // Only a pause applied by the analysis hold may be resumed here.
        if self.state == PlaybackState::AnalysisHeld {
            self.state = PlaybackState::Playing;
            outcome.resume_requested = true;
        }
    }

    fn stop_analysis(&mut self, outcome: &mut Outcome) {
        if self.exhausted {
            self.invalidate(outcome);
            return;
        }
        // Stopping advances the generation: any in-flight worker result is
        // stale even before the next StartAnalysis.
        if !self.advance_generation() {
            self.fail_closed(outcome);
            return;
        }
        self.analysis_enabled = false;
        self.session_done = false;
        self.hold = None;
        // Stop AI releases the application-owned pause; a user pause is kept.
        if self.state == PlaybackState::AnalysisHeld {
            self.state = PlaybackState::Playing;
            outcome.resume_requested = true;
        }
        self.invalidate(outcome);
    }

    fn stop_media(&mut self, outcome: &mut Outcome) {
        if self.exhausted {
            self.state = PlaybackState::Idle;
            self.invalidate(outcome);
            return;
        }
        if !self.advance_generation() {
            self.state = PlaybackState::Idle;
            self.fail_closed(outcome);
            return;
        }
        self.analysis_enabled = false;
        self.session_done = false;
        self.hold = None;
        self.state = PlaybackState::Idle;
        self.invalidate(outcome);
    }

    fn apply_revision(&mut self, revision: ProcessingRevision, outcome: &mut Outcome) {
        self.revision = revision;
        self.session_done = false;
        if self.exhausted {
            self.invalidate(outcome);
            return;
        }
        // Any Apply restarts analysis, including same-value or rolled-back
        // revisions: the generation advances and old results are discarded.
        if !self.advance_generation() {
            self.fail_closed(outcome);
            return;
        }
        if self.analysis_enabled && self.media.is_some() {
            // Applying processing options restarts analysis: exactly like a
            // seek or a StartAnalysis, a currently playing session is frozen
            // again for the new revision, an already-held session keeps its
            // freeze without a duplicate pause request, and a user pause is
            // preserved.
            let already_held = self.state.is_analysis_held();
            let applied = self.state == PlaybackState::Playing || already_held;
            self.hold = Some(HoldRecord {
                media: self.media.unwrap_or_default(),
                epoch: self.epoch,
                revision,
                generation: self.generation,
                applied,
            });
            if self.state == PlaybackState::Playing {
                self.state = PlaybackState::AnalysisHeld;
                outcome.pause_requested = true;
            }
        } else {
            self.hold = None;
        }
        self.invalidate(outcome);
    }

    fn invalidate(&self, outcome: &mut Outcome) {
        outcome.analysis_invalidated = true;
        outcome.cues_invalidated = true;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const MEDIA: MediaId = MediaId::from_opaque(0xA11CE);

    fn playing_with_analysis() -> HoldController {
        let mut c = HoldController::new();
        c.apply(Intent::OpenMedia(MEDIA));
        c.apply(Intent::StartPlayback);
        c
    }

    fn ack(
        epoch: PositionEpoch,
        revision: ProcessingRevision,
        generation: AnalysisGeneration,
        start: i64,
        end: i64,
    ) -> AckCoverage {
        AckCoverage {
            media: MEDIA,
            epoch,
            revision,
            generation,
            start: MediaMs(start),
            end: MediaMs(end),
        }
    }

    /// Acknowledgement stamped with the controller's current identity.
    fn current_ack(c: &HoldController, start: i64, end: i64) -> AckCoverage {
        ack(c.epoch(), c.revision(), c.generation(), start, end)
    }

    fn arm(c: &mut HoldController) -> Outcome {
        c.apply(Intent::StartAnalysis)
    }

    #[test]
    fn open_and_start_reaches_playing() {
        let mut c = HoldController::new();
        assert_eq!(c.apply(Intent::OpenMedia(MEDIA)).state, PlaybackState::Idle);
        c.apply(Intent::StartPlayback);
        assert_eq!(c.state(), PlaybackState::Playing);
    }

    #[test]
    fn analysis_hold_freezes_and_releases_on_exact_coverage() {
        let mut c = playing_with_analysis();
        let first = arm(&mut c);
        assert_eq!(first.state, PlaybackState::AnalysisHeld);
        assert!(first.pause_requested);

        c.apply(Intent::PositionUpdate(MediaMs(9_000)));
        let out = c.apply(Intent::AckCoverage(current_ack(&c, 9_000, 14_000)));
        assert_eq!(out.state, PlaybackState::Playing);
        assert!(
            out.resume_requested,
            "coverage at the inclusive start releases"
        );
        assert!(c.session_satisfied());
        assert_eq!(c.playhead(), MediaMs(9_000));
    }

    #[test]
    fn coverage_endpoints_are_exact_and_half_open() {
        // Covered at the inclusive start.
        let mut c = playing_with_analysis();
        arm(&mut c);
        c.apply(Intent::PositionUpdate(MediaMs(1_000)));
        let out = c.apply(Intent::AckCoverage(current_ack(&c, 1_000, 2_000)));
        assert_eq!(out.state, PlaybackState::Playing);
        assert!(out.resume_requested);
        // Covered just below the exclusive end.
        let mut c = playing_with_analysis();
        arm(&mut c);
        c.apply(Intent::PositionUpdate(MediaMs(1_999)));
        assert!(
            c.apply(Intent::AckCoverage(current_ack(&c, 1_000, 2_000)))
                .resume_requested
        );
        // The exclusive end itself is NOT coverage.
        let mut c = playing_with_analysis();
        arm(&mut c);
        c.apply(Intent::PositionUpdate(MediaMs(2_000)));
        let out = c.apply(Intent::AckCoverage(current_ack(&c, 1_000, 2_000)));
        assert_eq!(out.state, PlaybackState::AnalysisHeld);
        assert!(!out.resume_requested);
        // Before the start is NOT coverage either.
        c.apply(Intent::PositionUpdate(MediaMs(999)));
        let out = c.apply(Intent::AckCoverage(current_ack(&c, 1_000, 2_000)));
        assert_eq!(out.state, PlaybackState::AnalysisHeld);
        assert!(!out.resume_requested);
    }

    #[test]
    fn coverage_uses_controller_playhead_not_worker_claim() {
        // The playhead advanced well past the offered interval; a worker
        // claiming coverage of 0..100 must not release the hold.
        let mut c = playing_with_analysis();
        arm(&mut c);
        c.apply(Intent::Seek(MediaMs(18_000)));
        assert_eq!(c.playhead(), MediaMs(18_000));
        let out = c.apply(Intent::AckCoverage(ack(
            c.epoch(),
            ProcessingRevision::INITIAL,
            c.generation(),
            0,
            100,
        )));
        assert_eq!(out.state, PlaybackState::AnalysisHeld);
        assert!(
            !out.resume_requested,
            "out-of-range analysis cannot release"
        );
        // The worker clock also cannot rewind the player: playhead is mine.
        assert_eq!(c.playhead(), MediaMs(18_000));
        // The genuinely covering interval for the current position releases.
        let out = c.apply(Intent::AckCoverage(current_ack(&c, 18_000, 24_000)));
        assert!(out.resume_requested);
    }

    #[test]
    fn position_update_does_not_invalidate_or_advance_epoch() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        let (epoch, generation, revision) = (c.epoch(), c.generation(), c.revision());
        let out = c.apply(Intent::PositionUpdate(MediaMs(4_242)));
        assert!(!out.requests_action(), "normal progress changes nothing");
        assert_eq!(c.epoch(), epoch);
        assert_eq!(c.generation(), generation);
        assert_eq!(c.revision(), revision);
        assert_eq!(c.playhead(), MediaMs(4_242));
        // ... and the pending ACK for the reported position still releases.
        assert!(
            c.apply(Intent::AckCoverage(current_ack(&c, 4_000, 5_000)))
                .resume_requested
        );
    }

    #[test]
    fn stale_identity_media_epoch_revision_and_generation_is_rejected() {
        // Wrong opaque media identity (path identity stays adapter-side).
        let mut c = playing_with_analysis();
        arm(&mut c);
        let mut bad = current_ack(&c, 0, 10);
        bad.media = MediaId::from_opaque(0xDEAD);
        assert!(!c.apply(Intent::AckCoverage(bad)).resume_requested);

        // Old epoch after a seek.
        let epoch_after_seek = c.apply(Intent::Seek(MediaMs(50_000))).state;
        assert_eq!(epoch_after_seek, PlaybackState::AnalysisHeld);
        assert!(c
            .apply(Intent::AckCoverage(ack(
                PositionEpoch(0),
                ProcessingRevision::INITIAL,
                c.generation(),
                50_000,
                56_000,
            )))
            .state
            .is_analysis_held());

        // Old revision after a processing Apply.
        c.apply(Intent::ApplyProcessingRevision(ProcessingRevision(1)));
        let out = c.apply(Intent::AckCoverage(ack(
            c.epoch(),
            ProcessingRevision(0),
            c.generation(),
            50_000,
            56_000,
        )));
        assert!(out.state.is_analysis_held(), "pre-Apply revision is stale");
        // A rollback to an earlier revision value is equally a restart:
        // the pre-rollback generation is rejected, the current one accepted.
        let pre_rollback = current_ack(&c, 50_000, 56_000);
        c.apply(Intent::ApplyProcessingRevision(ProcessingRevision(0)));
        let out = c.apply(Intent::AckCoverage(pre_rollback));
        assert!(
            !out.resume_requested,
            "pre-rollback generation stays rejected"
        );
        let out = c.apply(Intent::AckCoverage(current_ack(&c, 50_000, 56_000)));
        assert!(out.resume_requested, "post-rollback generation accepts");
    }

    #[test]
    fn seek_forward_and_backward_rearm_and_clear_cues() {
        for target in [MediaMs(30_000), MediaMs(5_000)] {
            // Seek while already frozen: the freeze continues for the new
            // position, no second pause is requested.
            let mut c = playing_with_analysis();
            arm(&mut c);
            let out = c.apply(Intent::Seek(target));
            assert_eq!(out.state, PlaybackState::AnalysisHeld);
            assert!(
                !out.pause_requested,
                "an existing freeze is not re-requested"
            );
            assert!(out.cues_invalidated, "stale captions are cleared on seek");
            assert_eq!(c.playhead(), target);
            let out = c.apply(Intent::AckCoverage(current_ack(
                &c,
                target.get(),
                target.get() + 6_000,
            )));
            assert_eq!(out.state, PlaybackState::Playing);
            assert!(out.resume_requested);

            // Seek while playing with analysis enabled (user had resumed):
            // the pause is re-armed immediately for the new position.
            let mut c = playing_with_analysis();
            arm(&mut c);
            c.apply(Intent::UserResume);
            let out = c.apply(Intent::Seek(target));
            assert!(out.pause_requested, "seek re-arms the pause");
            assert_eq!(out.state, PlaybackState::AnalysisHeld);
            let out = c.apply(Intent::AckCoverage(current_ack(
                &c,
                target.get(),
                target.get() + 6_000,
            )));
            assert_eq!(out.state, PlaybackState::Playing);
        }
    }

    #[test]
    fn manual_pause_during_analysis_never_resumes() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        // User pauses on top of the analysis hold.
        c.apply(Intent::UserPause);
        assert_eq!(c.state(), PlaybackState::UserPaused);
        // A valid coverage ACK is accepted but must NOT resume playback.
        let out = c.apply(Intent::AckCoverage(current_ack(&c, 9_000, 14_000)));
        assert_eq!(out.state, PlaybackState::UserPaused);
        assert!(!out.resume_requested, "user pause is never undone by ACK");
        // Only an explicit user resume restarts playback.
        assert_eq!(c.apply(Intent::UserResume).state, PlaybackState::Playing);
    }

    #[test]
    fn user_resume_during_analysis_keeps_hold_owed_without_resume_spam() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        c.apply(Intent::UserResume);
        assert_eq!(c.state(), PlaybackState::Playing);
        let out = c.apply(Intent::AckCoverage(current_ack(&c, 9_000, 14_000)));
        assert!(!out.resume_requested, "no duplicate resume request");
        assert_eq!(out.state, PlaybackState::Playing);
    }

    #[test]
    fn repeated_and_stale_ack_never_resumes_twice() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        c.apply(Intent::PositionUpdate(MediaMs(9_000)));
        let ok = current_ack(&c, 9_000, 14_000);
        assert!(c.apply(Intent::AckCoverage(ok)).resume_requested);
        // The same ACK again: the session is already satisfied.
        let out = c.apply(Intent::AckCoverage(ok));
        assert!(!out.resume_requested);
        assert_eq!(out.state, PlaybackState::Playing);
        // An ACK with nothing armed at all.
        let mut idle = HoldController::new();
        idle.apply(Intent::OpenMedia(MEDIA));
        let out = idle.apply(Intent::AckCoverage(ok));
        assert_eq!(out.state, PlaybackState::Idle);
        assert!(!out.resume_requested);
    }

    #[test]
    fn repeated_no_op_ticks_never_release() {
        // There is no intent that releases a hold because time passed; the
        // closest legal "tick" (an appearance change) must not resume.
        let mut c = playing_with_analysis();
        arm(&mut c);
        for _ in 0..1_000 {
            let out = c.apply(Intent::ApplyAppearance);
            assert!(!out.resume_requested);
            assert_eq!(c.state(), PlaybackState::AnalysisHeld);
        }
    }

    #[test]
    fn stop_analysis_releases_owned_hold_only() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        let out = c.apply(Intent::StopAnalysis);
        assert_eq!(out.state, PlaybackState::Playing);
        assert!(out.resume_requested, "Stop AI releases the owned pause");
        assert!(out.analysis_invalidated);
        // Stop with a user pause keeps the pause.
        let mut c = playing_with_analysis();
        arm(&mut c);
        c.apply(Intent::UserPause);
        let out = c.apply(Intent::StopAnalysis);
        assert_eq!(out.state, PlaybackState::UserPaused);
        assert!(!out.resume_requested);
    }

    #[test]
    fn stop_and_restart_media_semantics() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        let stale_ack = current_ack(&c, 0, 10);
        let out = c.apply(Intent::StopMedia);
        assert_eq!(out.state, PlaybackState::Idle);
        assert!(out.analysis_invalidated && out.cues_invalidated);
        // Restart: play again, analysis must be re-armed explicitly, and the
        // previous worker's ACK is stale forever.
        c.apply(Intent::StartPlayback);
        assert_eq!(c.state(), PlaybackState::Playing);
        assert!(!c.analysis_armed());
        arm(&mut c);
        assert!(!c.apply(Intent::AckCoverage(stale_ack)).resume_requested);
        assert!(
            c.apply(Intent::AckCoverage(current_ack(&c, 0, 10)))
                .resume_requested
        );
    }

    #[test]
    fn appearance_changes_are_independent_of_asr() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        let out = c.apply(Intent::ApplyAppearance);
        assert_eq!(out.state, PlaybackState::AnalysisHeld);
        assert!(!out.analysis_invalidated);
        assert!(!out.cues_invalidated);
        // ... and the pending ACK still releases afterwards.
        c.apply(Intent::PositionUpdate(MediaMs(9_000)));
        let out = c.apply(Intent::AckCoverage(current_ack(&c, 9_000, 14_000)));
        assert!(out.resume_requested);
    }

    #[test]
    fn invalid_interval_is_rejected_not_panicking() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        c.apply(Intent::PositionUpdate(MediaMs(9_000)));
        let out = c.apply(Intent::AckCoverage(current_ack(&c, 14_000, 9_000)));
        assert_eq!(out.state, PlaybackState::AnalysisHeld);
        assert!(!out.resume_requested);
    }

    // ---- generation / freshness regressions (coordinator review) ----

    #[test]
    fn same_file_reopen_rejects_old_worker_results() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        let stale_ack = current_ack(&c, 0, 10);
        let stale_generation = c.generation();
        // Reopen the very same media identity.
        c.apply(Intent::OpenMedia(MEDIA));
        assert_ne!(
            c.generation(),
            stale_generation,
            "generation is never reset"
        );
        c.apply(Intent::StartPlayback);
        arm(&mut c);
        assert!(!c.apply(Intent::AckCoverage(stale_ack)).resume_requested);
        assert!(
            c.apply(Intent::AckCoverage(current_ack(&c, 0, 10)))
                .resume_requested
        );
    }

    #[test]
    fn stop_then_start_analysis_rejects_old_worker_results() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        let stale_ack = current_ack(&c, 0, 10);
        c.apply(Intent::StopAnalysis);
        arm(&mut c);
        assert!(!c.apply(Intent::AckCoverage(stale_ack)).resume_requested);
        assert!(
            c.apply(Intent::AckCoverage(current_ack(&c, 0, 10)))
                .resume_requested
        );
    }

    #[test]
    fn repeated_start_analysis_rejects_old_worker_results() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        let stale_ack = current_ack(&c, 0, 10);
        // A second StartAnalysis restarts the session.
        arm(&mut c);
        assert!(!c.apply(Intent::AckCoverage(stale_ack)).resume_requested);
        assert!(
            c.apply(Intent::AckCoverage(current_ack(&c, 0, 10)))
                .resume_requested
        );
    }

    #[test]
    fn stop_restart_media_with_old_ack_rejects() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        let stale_ack = current_ack(&c, 0, 10);
        c.apply(Intent::StopMedia);
        c.apply(Intent::StartPlayback);
        // Even without StartAnalysis, nothing can be released by the old ACK.
        assert!(!c.apply(Intent::AckCoverage(stale_ack)).resume_requested);
        arm(&mut c);
        assert!(!c.apply(Intent::AckCoverage(stale_ack)).resume_requested);
        assert!(
            c.apply(Intent::AckCoverage(current_ack(&c, 0, 10)))
                .resume_requested
        );
    }

    #[test]
    fn same_and_rolled_back_revision_restarts_analysis() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        let revision = c.revision();
        let stale_ack = current_ack(&c, 0, 10);
        // Applying the SAME revision value still restarts the session.
        c.apply(Intent::ApplyProcessingRevision(revision));
        assert!(!c.apply(Intent::AckCoverage(stale_ack)).resume_requested);
        assert!(
            c.apply(Intent::AckCoverage(current_ack(&c, 0, 10)))
                .resume_requested
        );
        // Rollback to an earlier revision value still restarts analysis.
        arm(&mut c);
        let pre_rollback = current_ack(&c, 0, 10);
        c.apply(Intent::ApplyProcessingRevision(ProcessingRevision(0)));
        assert!(!c.apply(Intent::AckCoverage(pre_rollback)).resume_requested);
        assert!(
            c.apply(Intent::AckCoverage(current_ack(&c, 0, 10)))
                .resume_requested
        );
    }

    // ---- generation / freshness regressions (coordinator review) ----

    #[test]
    fn apply_while_playing_freezes_again_for_new_revision() {
        // Playing with analysis still armed (user had resumed): a processing
        // Apply must freeze playback again so the new ASR is awaited.
        let mut c = playing_with_analysis();
        arm(&mut c);
        c.apply(Intent::UserResume);
        assert_eq!(c.state(), PlaybackState::Playing);
        let out = c.apply(Intent::ApplyProcessingRevision(ProcessingRevision(1)));
        assert!(out.pause_requested, "new ASR must be held");
        assert_eq!(out.state, PlaybackState::AnalysisHeld);
        c.apply(Intent::PositionUpdate(MediaMs(5_000)));
        assert!(
            c.apply(Intent::AckCoverage(current_ack(&c, 4_000, 6_000)))
                .resume_requested
        );
    }

    #[test]
    fn apply_preserves_user_pause_and_does_not_spam_pause() {
        // User pause is preserved: no freeze is requested for them.
        let mut c = playing_with_analysis();
        arm(&mut c);
        c.apply(Intent::UserPause);
        let out = c.apply(Intent::ApplyProcessingRevision(ProcessingRevision(1)));
        assert!(!out.pause_requested);
        assert_eq!(out.state, PlaybackState::UserPaused);
        // Already held: no duplicate pause request.
        let mut c = playing_with_analysis();
        arm(&mut c);
        let out = c.apply(Intent::ApplyProcessingRevision(ProcessingRevision(1)));
        assert!(!out.pause_requested, "no pause spam when already held");
        assert_eq!(out.state, PlaybackState::AnalysisHeld);
        c.apply(Intent::PositionUpdate(MediaMs(5_000)));
        assert!(
            c.apply(Intent::AckCoverage(current_ack(&c, 4_000, 6_000)))
                .resume_requested
        );
    }

    #[test]
    fn cue_identity_tracks_session_freshness() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        let before = c.cue_identity().expect("media open");
        // A restart advances the generation inside the cue identity.
        c.apply(Intent::StopAnalysis);
        arm(&mut c);
        let after = c.cue_identity().expect("media open");
        assert_eq!(before.media, after.media);
        assert_eq!(before.epoch, after.epoch, "epoch unchanged by restart");
        assert_eq!(before.revision, after.revision);
        assert_ne!(before.generation, after.generation);
    }

    // ---- fail-closed counter exhaustion ----

    #[test]
    fn epoch_exhaustion_releases_owned_pause_and_fails_closed() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        // Module-internal test: drive the epoch to exhaustion directly
        // (public intents alone would need 2^64 seeks).
        c.epoch = PositionEpoch(u64::MAX);
        let out = c.apply(Intent::Seek(MediaMs(1_000)));
        assert!(
            out.resume_requested,
            "owned pause is released deterministically"
        );
        assert_eq!(out.state, PlaybackState::Playing);
        assert!(c.counters_exhausted());
        assert!(!c.analysis_armed());
        assert!(!c.session_satisfied());
        // No acknowledgement and no re-arm can ever succeed afterwards.
        let out = c.apply(Intent::AckCoverage(current_ack(&c, 0, 2_000)));
        assert!(!out.resume_requested);
        assert!(!c.apply(Intent::StartAnalysis).pause_requested);
        assert_eq!(c.state(), PlaybackState::Playing);
    }

    #[test]
    fn exhaustion_never_resumes_a_user_pause() {
        let mut c = playing_with_analysis();
        c.apply(Intent::UserPause);
        arm(&mut c); // armed while user-paused: pause is not owned
        c.epoch = PositionEpoch(u64::MAX);
        let out = c.apply(Intent::Seek(MediaMs(1_000)));
        assert!(!out.resume_requested, "user pause is never auto-resumed");
        assert_eq!(out.state, PlaybackState::UserPaused);
        assert!(c.counters_exhausted());
        // State stays consistent: no orphan AnalysisHeld without a hold.
        assert!(!c.analysis_armed());
    }

    #[test]
    fn generation_exhaustion_fails_closed_without_stranding() {
        let mut c = playing_with_analysis();
        arm(&mut c);
        c.generation = AnalysisGeneration(u64::MAX);
        let out = c.apply(Intent::StartAnalysis);
        assert!(c.counters_exhausted());
        assert_eq!(out.state, PlaybackState::Playing);
        assert!(out.resume_requested, "owned pause released, not stranded");
        assert!(!c.analysis_armed());
    }
}
