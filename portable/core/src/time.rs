// SPDX-License-Identifier: GPL-2.0-or-later
//! Typed integer media time and identity tokens.
//!
//! Three deliberately distinct integer types prevent the legacy class of bug
//! where a host wall clock, a media position and a configuration generation
//! were compared as plain numbers:
//!
//! * [`MediaMs`] — milliseconds on the **media timeline** of the current
//!   source. Never a wall clock, never a monotonic host uptime (legacy mixed
//!   `QDateTime::currentMSecsSinceEpoch()` uptime with libVLC media positions in
//!   cue scheduling).
//! * [`PositionEpoch`] — generation of the current source/position mapping.
//!   Every discontinuity (open, seek, backward jump) advances it, so results
//!   published for an older epoch are stale by construction.
//! * [`ProcessingRevision`] — generation of the applied processing options
//!   (ASR model, dialogue focus, speaker processing). Cosmetic appearance
//!   changes never touch it, so they cannot invalidate analysis.
//! * [`MediaId`] — **opaque** portable media identity token. Adapters map
//!   their own file/stream identity onto this token; this crate never sees a
//!   filesystem path, URL or device name and makes no OS assumptions.

use core::fmt;

/// Milliseconds on the media timeline. Always non-negative.
///
/// All arithmetic is checked or saturating: overflow is a caller decision,
/// never a silent wraparound.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct MediaMs(pub i64);

impl MediaMs {
    /// Smallest representable media time.
    pub const ZERO: MediaMs = MediaMs(0);
    /// Largest representable media time.
    pub const MAX: MediaMs = MediaMs(i64::MAX);

    /// Construct from a raw media-timeline millisecond value.
    ///
    /// Returns `None` for negative values: a media position is never negative.
    pub fn new(ms: i64) -> Option<Self> {
        if ms < 0 {
            None
        } else {
            Some(Self(ms))
        }
    }

    /// Raw millisecond value.
    pub fn get(self) -> i64 {
        self.0
    }

    /// Add a signed delta with saturation instead of wraparound.
    ///
    /// Used for display retiming (appearance offset changes), where clamping
    /// is the honest behaviour: the cue keeps a readable slot.
    pub fn saturating_add_ms(self, delta_ms: i64) -> Self {
        Self(self.0.saturating_add(delta_ms).max(0))
    }

    /// Add a signed delta, returning `None` on overflow/underflow.
    pub fn checked_add_ms(self, delta_ms: i64) -> Option<Self> {
        self.0
            .checked_add(delta_ms)
            .and_then(|ms| if ms < 0 { None } else { Some(Self(ms)) })
    }

    /// Whether `self` lies in the half-open coverage interval `[start, end)`.
    ///
    /// Half-open endpoints are the portable-core contract: coverage of
    /// `start..end` releases a hold at `start` but never at `end`.
    pub fn covered_by(self, start: MediaMs, end: MediaMs) -> bool {
        (start.get()..end.get()).contains(&self.get())
    }
}

impl fmt::Display for MediaMs {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}ms", self.0)
    }
}

/// Generation of the current source/position mapping.
///
/// Advanced by [`PositionEpoch::next`]; adapters must treat a stalled
/// (overflowed) epoch as "invalidated", never as reusable.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct PositionEpoch(pub u64);

impl PositionEpoch {
    /// First epoch of a freshly opened media.
    pub const FIRST: PositionEpoch = PositionEpoch(0);

    /// Raw value.
    pub fn get(self) -> u64 {
        self.0
    }

    /// Advance the epoch by one.
    ///
    /// Returns `None` only after `u64::MAX` acknowledgements of discontinuity,
    /// which is treated as permanent invalidation by the hold controller
    /// rather than a silent reuse of an old epoch number.
    pub fn next(self) -> Option<Self> {
        self.0.checked_add(1).map(Self)
    }
}

impl fmt::Display for PositionEpoch {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "epoch {}", self.0)
    }
}

/// Generation of the applied processing options (ASR/processing choices).
///
/// Changes only when the user presses Apply on a processing option; cosmetic
/// appearance edits never change it.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct ProcessingRevision(pub u64);

impl ProcessingRevision {
    /// Revision before any processing options were applied.
    pub const INITIAL: ProcessingRevision = ProcessingRevision(0);

    /// Raw value.
    pub fn get(self) -> u64 {
        self.0
    }

    /// Advance the revision by one; `None` at `u64::MAX` (permanent
    /// invalidation, documented in the crate README).
    pub fn next(self) -> Option<Self> {
        self.0.checked_add(1).map(Self)
    }
}

impl fmt::Display for ProcessingRevision {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "revision {}", self.0)
    }
}

/// Monotonic analysis-session generation.
///
/// Advanced on every session restart (start, stop, open, processing Apply)
/// and **never reset**, not even when the same media is reopened. An
/// acknowledgement must carry the generation of the session it belongs to;
/// anything older is stale by construction, so a late result from a previous
/// worker can never satisfy a fresh hold.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct AnalysisGeneration(pub u64);

impl AnalysisGeneration {
    /// Generation before any analysis session was started.
    pub const INITIAL: AnalysisGeneration = AnalysisGeneration(0);

    /// Raw value.
    pub fn get(self) -> u64 {
        self.0
    }

    /// Advance the generation by one; `None` at `u64::MAX` (permanent,
    /// fail-closed invalidation, documented in the crate README).
    pub fn next(self) -> Option<Self> {
        self.0.checked_add(1).map(Self)
    }
}

impl fmt::Display for AnalysisGeneration {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "generation {}", self.0)
    }
}

/// Opaque portable media identity token.
///
/// Adapters derive this from whatever identifies their current item (a stable
/// hash of a file URL, a DVB service triple, a stream URL). The core only
/// compares tokens for equality; it never interprets, parses or stores paths.
#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct MediaId(pub u64);

impl MediaId {
    /// Build an opaque token from an adapter-chosen `u64` handle.
    pub const fn from_opaque(handle: u64) -> Self {
        Self(handle)
    }

    /// Raw opaque handle, for adapter-side bookkeeping only.
    pub fn get(self) -> u64 {
        self.0
    }
}

impl fmt::Display for MediaId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "media #{}", self.0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn media_ms_rejects_negative_and_clamps_overflow() {
        assert_eq!(MediaMs::new(-1), None);
        assert_eq!(MediaMs::new(0), Some(MediaMs::ZERO));
        assert_eq!(
            MediaMs::MAX.checked_add_ms(1),
            None,
            "overflow must be visible, not wrapped"
        );
        assert_eq!(MediaMs::MAX.saturating_add_ms(1), MediaMs::MAX);
        assert_eq!(
            MediaMs::new(5).unwrap().saturating_add_ms(-100),
            MediaMs::ZERO
        );
        assert_eq!(MediaMs::new(5).unwrap().checked_add_ms(1), Some(MediaMs(6)));
        assert_eq!(MediaMs::new(1).unwrap().checked_add_ms(-2), None);
    }

    #[test]
    fn coverage_endpoints_are_half_open() {
        let (start, end) = (MediaMs(100), MediaMs(200));
        assert!(!MediaMs(99).covered_by(start, end));
        assert!(MediaMs(100).covered_by(start, end), "start is covered");
        assert!(MediaMs(199).covered_by(start, end));
        assert!(!MediaMs(200).covered_by(start, end), "end is NOT covered");
        assert!(!MediaMs(201).covered_by(start, end));
    }

    #[test]
    fn counters_are_typed_and_overflow_deliberately() {
        assert_eq!(PositionEpoch::FIRST.next(), Some(PositionEpoch(1)));
        assert_eq!(PositionEpoch(u64::MAX).next(), None);
        assert_eq!(
            ProcessingRevision::INITIAL.next(),
            Some(ProcessingRevision(1))
        );
        assert_eq!(ProcessingRevision(u64::MAX).next(), None);
        assert_eq!(
            AnalysisGeneration::INITIAL.next(),
            Some(AnalysisGeneration(1))
        );
        assert_eq!(AnalysisGeneration(u64::MAX).next(), None);
        // Distinct newtypes cannot be silently compared across kinds; only
        // the raw values are equal here, never the typed numbers.
        assert_eq!(PositionEpoch(1).get(), ProcessingRevision(1).get());
    }
}
