// SPDX-License-Identifier: GPL-2.0-or-later
//! # tihulu-playback-core
//!
//! Platform-neutral playback state, analysis-hold protocol and bounded cue
//! scheduling for the portable next version of the TIHULU Media Center.
//!
//! **Scope.** Pure `std` library: no OS paths, no shell, no GUI, no network,
//! no hardware, no clocks and no external crate dependencies. It contains no
//! media decoding, no inference and no IPC. This crate is **not wired to
//! any existing application**; adapters must map it onto their player, their
//! analysis service and their caption renderer.
//!
//! **What it ports.** The verified behavioural invariants of the production
//! native caption-hold logic and the caption timing queues, so that the
//! portable version cannot silently lose them:
//!
//! * typed media milliseconds vs position epochs vs processing revisions
//!   vs analysis generations ([`time`]), so wall clocks and media positions
//!   are never mixed again;
//! * explicit [`PlaybackState::Idle`], [`PlaybackState::Playing`],
//!   [`PlaybackState::UserPaused`] and [`PlaybackState::AnalysisHeld`] with
//!   pause/resume/cancel intents ([`hold`]);
//! * hold release only on a current-identity, half-open coverage
//!   acknowledgement (`start <= playhead < end`) evaluated against the
//!   controller's own playhead; worker-reported positions are never trusted;
//! * monotonic analysis generation on every session restart, so late results
//!   of an older worker can never satisfy a fresh hold;
//! * no timeout resume; user pause is never accidentally undone;
//! * seek and processing changes invalidate stale results and cues;
//!   appearance changes never invalidate analysis;
//! * a bounded [`cue::CueQueue`] bounded in both cue count and total payload
//!   bytes, with explicit overflow and invalid input outcomes and no stale
//!   replay.
//!
//! Behavioural mapping and known limitations: see `README.md` next to this
//! crate's `Cargo.toml`.
//!
//! ```
//! use tihulu_playback_core::hold::{AckCoverage, HoldController, Intent, PlaybackState};
//! use tihulu_playback_core::time::{MediaId, MediaMs};
//!
//! let mut core = HoldController::new();
//! let media = MediaId::from_opaque(1);
//! core.apply(Intent::OpenMedia(media));
//! core.apply(Intent::StartPlayback);
//! core.apply(Intent::StartAnalysis);
//! assert_eq!(core.state(), PlaybackState::AnalysisHeld);
//!
//! // The player advances the media playhead; the worker only reports which
//! // interval it has analyzed (9000..14000 here, covering the new position).
//! core.apply(Intent::PositionUpdate(MediaMs(9_000)));
//! let out = core.apply(Intent::AckCoverage(AckCoverage {
//!     media,
//!     epoch: core.epoch(),
//!     revision: core.revision(),
//!     generation: core.generation(),
//!     start: MediaMs(9_000),
//!     end: MediaMs(14_000),
//! }));
//! assert_eq!(out.state, PlaybackState::Playing);
//! assert!(out.resume_requested);
//! ```

pub mod cue;
pub mod hold;
pub mod time;

pub use cue::{AddOutcome, Cue, CueError, CuePayload, CueQueue};
pub use hold::{
    AckCoverage, AckOutcome, AckRejection, HoldController, Intent, Outcome, PlaybackState,
};
pub use time::{AnalysisGeneration, MediaId, MediaMs, PositionEpoch, ProcessingRevision};

#[cfg(test)]
mod integration {
    //! Deterministic end-to-end sequence stress over both components with a
    //! fixed-seed linear congruential generator: no dependencies, no clocks,
    //! no threads. The same seed must always produce the same outcome, and
    //! the invariants above must hold at every single step.

    use crate::cue::{AddOutcome, CueIdentity, CueQueue};
    use crate::hold::{AckCoverage, HoldController, Intent, Outcome, PlaybackState};
    use crate::time::{AnalysisGeneration, MediaId, MediaMs, PositionEpoch, ProcessingRevision};

    struct Lcg(u64);

    impl Lcg {
        fn next_u64(&mut self) -> u64 {
            // Numerical Recipes constants; deterministic on every platform.
            self.0 = self
                .0
                .wrapping_mul(6_364_136_223_846_793_005)
                .wrapping_add(1_442_695_040_888_963_407);
            self.0
        }

        fn below(&mut self, bound: u64) -> u64 {
            self.next_u64() % bound
        }
    }

    struct Harness {
        core: HoldController,
        cues: CueQueue<u64>,
        rng: Lcg,
        now: MediaMs,
        accepted_acks: u64,
        rejected_acks: u64,
        released_cues: u64,
        step: u64,
    }

    impl Harness {
        fn new(seed: u64) -> Self {
            Harness {
                core: HoldController::new(),
                cues: CueQueue::new(6, 4096).expect("capacity"),
                rng: Lcg(seed),
                now: MediaMs::ZERO,
                accepted_acks: 0,
                rejected_acks: 0,
                released_cues: 0,
                step: 0,
            }
        }

        fn step(&mut self) {
            self.step += 1;
            self.now = MediaMs((self.step * 37 % 20_000) as i64);
            let choice = self.rng.below(14);
            let intent = match choice {
                0 => Intent::OpenMedia(MediaId::from_opaque(1 + self.rng.below(3))),
                1 => Intent::StartPlayback,
                2 => Intent::UserPause,
                3 => Intent::UserResume,
                4 => Intent::Seek(MediaMs((self.rng.below(1_000) * 1_000) as i64)),
                10 => Intent::PositionUpdate(MediaMs((self.rng.below(1_000) * 1_000) as i64)),
                5 => Intent::StartAnalysis,
                6 => {
                    let ack = AckCoverage {
                        // Mostly current identity, sometimes stale on purpose.
                        media: if self.rng.below(4) == 0 {
                            MediaId::from_opaque(99)
                        } else {
                            self.core.media().unwrap_or(MediaId::from_opaque(1))
                        },
                        epoch: if self.rng.below(4) == 0 {
                            PositionEpoch(self.rng.below(4))
                        } else {
                            self.core.epoch()
                        },
                        revision: if self.rng.below(4) == 0 {
                            ProcessingRevision(self.rng.below(5))
                        } else {
                            self.core.revision()
                        },
                        generation: if self.rng.below(3) == 0 {
                            // Stale generation from an older session.
                            AnalysisGeneration(self.rng.below(4))
                        } else {
                            self.core.generation()
                        },
                        start: MediaMs((self.rng.below(900) * 1_000) as i64),
                        end: MediaMs((self.rng.below(900) * 1_000 + 1_000) as i64),
                    };
                    Intent::AckCoverage(ack)
                }
                7 => Intent::StopAnalysis,
                8 => Intent::StopMedia,
                9 => Intent::ApplyProcessingRevision(ProcessingRevision(self.rng.below(5))),
                11 | 12 => {
                    // Also exercise the cue queue directly on these steps.
                    let due = MediaMs((self.rng.below(1_000) * 1_000) as i64);
                    let identity = self.identity();
                    let outcome = self.cues.add(self.step, due, due, identity);
                    assert_ne!(
                        outcome,
                        AddOutcome::InvalidTiming,
                        "due == expires is valid"
                    );
                    Intent::ApplyAppearance
                }
                _ => {
                    if matches!(self.core.state(), PlaybackState::Playing) {
                        Intent::StartAnalysis
                    } else {
                        Intent::ApplyAppearance
                    }
                }
            };
            let previous = self.core.state();
            let was_armed = self.core.analysis_armed();
            let was_satisfied = self.core.session_satisfied();
            let out: Outcome = self.core.apply(intent);
            self.check_invariants(previous, out, intent, was_armed, was_satisfied);
            // The adapter drains at most one cue per step here, under the
            // session identity the controller currently reports.
            let identity = self.identity();
            if let Some(cue) = self.cues.poll(self.now, identity) {
                assert!(cue.due_ms <= self.now, "released cue must be due");
                assert!(cue.expires_ms > self.now, "released cue must be unexpired");
                self.released_cues += 1;
            }
        }

        /// Cue identity from the controller, or a neutral identity while no
        /// media is open (its cues can only be stale and get purged).
        fn identity(&self) -> CueIdentity {
            self.core.cue_identity().unwrap_or(CueIdentity {
                media: MediaId::from_opaque(0),
                epoch: self.core.epoch(),
                revision: self.core.revision(),
                generation: self.core.generation(),
            })
        }

        #[allow(clippy::too_many_arguments)]
        fn check_invariants(
            &mut self,
            previous: PlaybackState,
            out: Outcome,
            intent: Intent,
            was_armed: bool,
            was_satisfied: bool,
        ) {
            // Hold ownership: a held state always has an armed hold and an
            // unsatisfied session.
            if out.state.is_analysis_held() {
                assert!(self.core.analysis_armed());
                assert!(!self.core.session_satisfied());
            }
            // Pause is only ever requested when entering the held state.
            if out.pause_requested {
                assert_eq!(out.state, PlaybackState::AnalysisHeld);
                assert!(!previous.is_analysis_held());
            }
            // Resume is only ever requested when leaving the held state.
            if out.resume_requested {
                assert!(previous.is_analysis_held());
                assert_eq!(out.state, PlaybackState::Playing);
            }
            // The core never unpauses a user pause on its own.
            if previous.is_user_paused()
                && !out.resume_requested
                && !matches!(
                    intent,
                    Intent::UserResume | Intent::StopMedia | Intent::OpenMedia(_)
                )
            {
                assert!(
                    out.state.is_user_paused(),
                    "user pause must survive: {intent:?}"
                );
            }
            // Cues stay bounded in count and payload bytes at every step.
            assert!(self.cues.len() <= self.cues.capacity());
            assert!(self.cues.payload_bytes_used() <= self.cues.payload_budget());
            // A session can only become satisfied through an accepted
            // acknowledgement (release), so that is the accept counter.
            if matches!(intent, Intent::AckCoverage(_)) {
                if was_armed && !was_satisfied && self.core.session_satisfied() {
                    self.accepted_acks += 1;
                } else {
                    self.rejected_acks += 1;
                }
            }
        }
    }

    #[test]
    fn deterministic_sequence_stress_keeps_invariants() {
        const SEED: u64 = 0x5EED_2026_1129;
        const STEPS: u64 = 20_000;

        let run = |seed: u64| {
            let mut h = Harness::new(seed);
            for _ in 0..STEPS {
                h.step();
            }
            (
                h.core.state(),
                h.core.epoch(),
                h.core.generation(),
                h.core.counters_exhausted(),
                h.accepted_acks,
                h.rejected_acks,
                h.released_cues,
                h.cues.len(),
                h.step,
            )
        };

        let first = run(SEED);
        let second = run(SEED);
        assert_eq!(first, second, "the same seed must replay identically");
        // Some work must actually have happened in the sequence.
        assert!(first.5 > 0, "stale acks must occur in the stress mix");
        assert!(first.4 + first.5 > 0, "acks must have been exercised");
    }

    #[test]
    fn cue_payload_stress_never_exceeds_bounds_or_replays() {
        let mut cues: CueQueue<u64> = CueQueue::new(6, 4096).expect("capacity");
        let mut rng = Lcg(0xC0FFEE);
        let mut seen: Vec<u64> = Vec::new();
        let identity = CueIdentity {
            media: MediaId::from_opaque(1),
            epoch: PositionEpoch::FIRST,
            revision: ProcessingRevision::INITIAL,
            generation: AnalysisGeneration::INITIAL,
        };
        for step in 1..=20_000u64 {
            let due = MediaMs((rng.below(20_000) * 10) as i64);
            match cues.add(step, due, due.saturating_add_ms(5_000), identity) {
                AddOutcome::Queued | AddOutcome::Overflow { .. } => {}
                AddOutcome::InvalidTiming => panic!("valid timing"),
                AddOutcome::PayloadTooLarge | AddOutcome::ByteBudgetExceeded => {
                    panic!("u64 payload must fit the stress budget")
                }
            }
            assert!(cues.len() <= cues.capacity());
            assert!(cues.payload_bytes_used() <= cues.payload_budget());
            let now = MediaMs((rng.below(20_000) * 10) as i64);
            if let Some(cue) = cues.poll(now, identity) {
                assert!(!seen.contains(&cue.payload), "a cue is never replayed");
                seen.push(cue.payload);
            }
        }
        assert!(
            !seen.is_empty(),
            "cues must be releasable in the stress mix"
        );
    }
}
