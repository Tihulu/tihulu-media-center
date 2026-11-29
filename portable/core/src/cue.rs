// SPDX-License-Identifier: GPL-2.0-or-later
//! Bounded, ordered caption cue queue on the media timeline.
//!
//! Portable port of the production `CueQueue` / `FileCueQueue`
//! (`kaffeine_next/caption_timing.py`). The preserved invariants:
//!
//! * **Ordered.** Cues are kept in `due` order and always released
//!   earliest-due first; a busy poll can never jump to the newest phrase and
//!   discard earlier readable speech (legacy "never latest-due jump").
//! * **Bounded, honestly.** Two independent bounds are enforced and both are
//!   explicit: a maximum cue *count* (legacy `items[:maximum]`) and a
//!   maximum total payload *byte* budget via [`CuePayload`]. A bounded cue
//!   count alone would NOT bound memory, because one caption payload could
//!   be arbitrarily large. Exceeding either bound is reported, never silent.
//! * **Full session identity.** Every cue is stamped with the complete
//!   session identity ([`CueIdentity`]: media, position epoch, processing
//!   revision and analysis generation). Epoch/revision alone are NOT enough:
//!   a restart (`StopAnalysis`/`StartAnalysis`/processing Apply) advances
//!   the generation without touching the epoch, so an old queued or
//!   late-arriving cue would otherwise be replayed. Polls under a different
//!   identity purge those cues.
//! * **Stale filtering.** Polling with the current identity drops every cue
//!   of another identity, so processing changes, restarts, seeks and source
//!   changes cannot replay obsolete captions.
//! * **No replay.** A cue is removed when it is released; the same position
//!   can never show it twice. Expired cues (`expires <= now`) are purged:
//!   expiry is a display deadline, not an ASR deadline.
//! * **Explicit invalid input.** Invalid capacity, invalid byte budget,
//!   inverted timing (`expires < due`), oversized payloads and out-of-range
//!   offset retiming are reported as errors/outcomes instead of being
//!   silently accepted or panicking.
//!
//! Deliberate deviation, documented in the crate README: the legacy
//! `FileCueQueue.poll` additionally discarded *all* simultaneously-due cues
//! (`due[-1]`). This core releases only the earliest due cue, so a slow
//! adapter poll cannot erase unread captions; adapters wanting the legacy
//! catch-up suppression drain with `poll` until it returns `None`.
//!
//! Boundary note: the queue enforces identity on *poll*. Adapters must also
//! validate the identity at their render boundary (documented contract): the
//! core cannot police what an adapter displays between polls.

use crate::time::{AnalysisGeneration, MediaId, MediaMs, PositionEpoch, ProcessingRevision};

/// Largest absolute offset accepted by [`CueQueue::retime`] (legacy: 20 s).
pub const MAX_RETIME_OFFSET_MS: i64 = 20_000;

/// Minimum readable slot kept by [`CueQueue::retime`] (legacy: 600 ms).
const MIN_READABLE_MS: i64 = 600;

/// Complete identity of an analysis session a cue belongs to.
///
/// All four fields must match the current session for a cue to be
/// displayable. The generation distinguishes restarts that keep the same
/// epoch (stop/start analysis, processing Apply); the media distinguishes
/// sources even when epoch/revision/generation numbers coincide.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct CueIdentity {
    /// Opaque media identity.
    pub media: MediaId,
    /// Position epoch.
    pub epoch: PositionEpoch,
    /// Processing revision.
    pub revision: ProcessingRevision,
    /// Monotonic analysis generation.
    pub generation: AnalysisGeneration,
}

/// A caption payload whose size the queue can measure.
///
/// The core cannot know the memory footprint of an arbitrary adapter type,
/// so adapters implement this for their payload (or reuse the provided
/// implementations). Owned containers (`String`, `Vec<u8>`) report their
/// **capacity**, so a hugely over-allocated but short payload cannot bypass
/// the byte budget. Numeric types report `size_of`. Borrowed slices
/// (`&str`, `&[u8]`) report their length and are approximate: the owner may
/// hold additional capacity outside this measurement. Allocator overhead
/// (block headers, alignment slack, the allocation itself) is outside the
/// budget in all cases.
pub trait CuePayload {
    /// Approximate retained size of this payload in bytes.
    fn payload_bytes(&self) -> usize;
}

impl CuePayload for u8 {
    fn payload_bytes(&self) -> usize {
        core::mem::size_of::<u8>()
    }
}

impl CuePayload for u64 {
    fn payload_bytes(&self) -> usize {
        core::mem::size_of::<u64>()
    }
}

impl CuePayload for usize {
    fn payload_bytes(&self) -> usize {
        core::mem::size_of::<usize>()
    }
}

impl CuePayload for () {
    fn payload_bytes(&self) -> usize {
        0
    }
}

impl CuePayload for &str {
    fn payload_bytes(&self) -> usize {
        // Borrowed: exact for the slice itself, approximate for the owner.
        str::len(self)
    }
}

impl CuePayload for String {
    fn payload_bytes(&self) -> usize {
        // Capacity, not length: a short string must not hide a huge
        // allocation from the budget.
        self.capacity()
    }
}

impl CuePayload for &[u8] {
    fn payload_bytes(&self) -> usize {
        <[u8]>::len(self)
    }
}

impl CuePayload for Vec<u8> {
    fn payload_bytes(&self) -> usize {
        self.capacity()
    }
}

/// Errors reported for invalid input. The queue state is never left broken.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CueError {
    /// Capacity must be at least 1 (legacy: `maximum < 1` was invalid).
    InvalidCapacity,
    /// The total payload byte budget must be at least 1.
    InvalidByteBudget,
    /// `|delta_ms|` exceeds [`MAX_RETIME_OFFSET_MS`].
    InvalidOffset,
}

impl core::fmt::Display for CueError {
    fn fmt(&self, f: &mut core::fmt::Formatter<'_>) -> core::fmt::Result {
        match self {
            CueError::InvalidCapacity => write!(f, "cue queue capacity must be at least 1"),
            CueError::InvalidByteBudget => {
                write!(f, "cue queue payload byte budget must be at least 1")
            }
            CueError::InvalidOffset => {
                write!(f, "retime offset exceeds +/-{} ms", MAX_RETIME_OFFSET_MS)
            }
        }
    }
}

/// What happened to one [`CueQueue::add`] call.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AddOutcome {
    /// Queued within both bounds.
    Queued,
    /// Capacity exceeded: the earliest-due cues were kept and
    /// `dropped` newest-due cues (possibly including the incoming one)
    /// were discarded. Never silent.
    Overflow {
        /// Number of cues discarded, always >= 1.
        dropped: usize,
    },
    /// The cue was rejected as invalid (`expires < due`).
    InvalidTiming,
    /// The payload alone exceeds the whole byte budget.
    PayloadTooLarge,
    /// Accepting the cue would exceed the total payload byte budget; the
    /// incoming cue is rejected and already-queued cues are kept untouched.
    ByteBudgetExceeded,
}

/// One scheduled caption.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Cue<Payload> {
    /// Adapter-supplied caption payload (text, translation lines, ids...).
    pub payload: Payload,
    /// Media-timeline time at which the cue becomes displayable.
    pub due_ms: MediaMs,
    /// Media-timeline display deadline (exclusive).
    pub expires_ms: MediaMs,
    /// Session identity the cue was produced under.
    pub identity: CueIdentity,
}

/// Bounded, ordered caption queue. `Payload` must report its byte size.
#[derive(Clone, Debug)]
pub struct CueQueue<Payload: CuePayload> {
    capacity: usize,
    max_total_bytes: usize,
    total_payload_bytes: usize,
    items: Vec<Cue<Payload>>,
}

impl<Payload: CuePayload> CueQueue<Payload> {
    /// Create a queue with at least one cue slot and at least one byte of
    /// payload budget (legacy default count was 36 items).
    pub fn new(capacity: usize, max_total_bytes: usize) -> Result<Self, CueError> {
        if capacity < 1 {
            return Err(CueError::InvalidCapacity);
        }
        if max_total_bytes < 1 {
            return Err(CueError::InvalidByteBudget);
        }
        Ok(CueQueue {
            capacity,
            max_total_bytes,
            total_payload_bytes: 0,
            items: Vec::with_capacity(capacity),
        })
    }

    /// Configured maximum number of retained cues.
    pub fn capacity(&self) -> usize {
        self.capacity
    }

    /// Configured maximum total payload bytes.
    pub fn payload_budget(&self) -> usize {
        self.max_total_bytes
    }

    /// Payload bytes currently retained (always <= budget).
    pub fn payload_bytes_used(&self) -> usize {
        self.total_payload_bytes
    }

    /// Current number of retained cues (always <= capacity).
    pub fn len(&self) -> usize {
        self.items.len()
    }

    /// Whether the queue holds no cues.
    pub fn is_empty(&self) -> bool {
        self.items.is_empty()
    }

    /// Drop every cue (seek, processing Apply, stop).
    pub fn clear(&mut self) {
        self.items.clear();
        self.total_payload_bytes = 0;
    }

    /// Schedule one cue under `identity`. See [`AddOutcome`] for overflow
    /// and invalid input.
    pub fn add(
        &mut self,
        payload: Payload,
        due_ms: MediaMs,
        expires_ms: MediaMs,
        identity: CueIdentity,
    ) -> AddOutcome {
        if expires_ms < due_ms {
            return AddOutcome::InvalidTiming;
        }
        let bytes = payload.payload_bytes();
        if bytes > self.max_total_bytes {
            return AddOutcome::PayloadTooLarge;
        }
        if bytes
            > self
                .max_total_bytes
                .saturating_sub(self.total_payload_bytes)
        {
            // Already-queued speech is never evicted to fit a newcomer.
            return AddOutcome::ByteBudgetExceeded;
        }
        self.total_payload_bytes += bytes;
        self.items.push(Cue {
            payload,
            due_ms,
            expires_ms,
            identity,
        });
        // Stable sort keeps insertion order for identical due times.
        self.items.sort_by_key(|cue| cue.due_ms);
        if self.items.len() > self.capacity {
            // Keep the *earliest* chronological cues; drop the newest-due
            // ones, never the earlier readable speech.
            let dropped = self.items.len() - self.capacity;
            while self.items.len() > self.capacity {
                if let Some(removed) = self.items.pop() {
                    self.total_payload_bytes = self
                        .total_payload_bytes
                        .saturating_sub(removed.payload.payload_bytes());
                }
            }
            AddOutcome::Overflow { dropped }
        } else {
            AddOutcome::Queued
        }
    }

    /// Release the earliest due cue for `now`, if any.
    ///
    /// Cues of a different identity (media, epoch, revision **or**
    /// generation), and cues whose display deadline has passed
    /// (`expires_ms <= now`), are purged first. At most one cue is released
    /// per call and it is removed from the queue.
    pub fn poll(&mut self, now: MediaMs, identity: CueIdentity) -> Option<Cue<Payload>> {
        let mut index = 0;
        while index < self.items.len() {
            let cue = &self.items[index];
            if cue.identity != identity || cue.expires_ms <= now {
                let removed = self.items.remove(index);
                self.total_payload_bytes = self
                    .total_payload_bytes
                    .saturating_sub(removed.payload.payload_bytes());
            } else {
                index += 1;
            }
        }
        let position = self.items.iter().position(|cue| cue.due_ms <= now)?;
        let released = self.items.remove(position);
        self.total_payload_bytes = self
            .total_payload_bytes
            .saturating_sub(released.payload.payload_bytes());
        Some(released)
    }

    /// Shift pending display deadlines without re-running analysis.
    ///
    /// Appearance/offset changes move *when* decoded speech is shown, never
    /// *whether* it exists: no cue is dropped, and each keeps a minimum
    /// readable slot. Returns the number of retimed cues.
    pub fn retime(&mut self, delta_ms: i64) -> Result<usize, CueError> {
        if !(-MAX_RETIME_OFFSET_MS..=MAX_RETIME_OFFSET_MS).contains(&delta_ms) {
            return Err(CueError::InvalidOffset);
        }
        let mut count = 0usize;
        for cue in &mut self.items {
            cue.due_ms = cue.due_ms.saturating_add_ms(delta_ms);
            let shifted = cue.expires_ms.saturating_add_ms(delta_ms);
            cue.expires_ms = if shifted > cue.due_ms.saturating_add_ms(MIN_READABLE_MS) {
                shifted
            } else {
                cue.due_ms.saturating_add_ms(MIN_READABLE_MS)
            };
            count += 1;
        }
        Ok(count)
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn extreme_offset_is_rejected_without_overflow() {
        let mut queue = super::CueQueue::<u8>::new(1, 1).unwrap();
        assert_eq!(queue.retime(i64::MIN), Err(super::CueError::InvalidOffset));
    }

    #[test]
    fn byte_accounting_rejects_overflow_without_allocating_payloads() {
        struct ReportedBytes(usize);
        impl super::CuePayload for ReportedBytes {
            fn payload_bytes(&self) -> usize {
                self.0
            }
        }
        let mut queue = super::CueQueue::new(2, usize::MAX).unwrap();
        let start = crate::MediaMs::ZERO;
        let end = start.saturating_add_ms(1000);
        assert_eq!(
            queue.add(ReportedBytes(usize::MAX), start, end, current()),
            super::AddOutcome::Queued
        );
        assert_eq!(
            queue.add(ReportedBytes(1), start, end, current()),
            super::AddOutcome::ByteBudgetExceeded
        );
    }

    use super::*;

    fn queue(capacity: usize, bytes: usize) -> CueQueue<&'static str> {
        CueQueue::new(capacity, bytes).expect("valid queue")
    }

    fn identity(media: u64, epoch: u64, revision: u64, generation: u64) -> CueIdentity {
        CueIdentity {
            media: MediaId::from_opaque(media),
            epoch: PositionEpoch(epoch),
            revision: ProcessingRevision(revision),
            generation: AnalysisGeneration(generation),
        }
    }

    /// The session most tests operate in.
    fn current() -> CueIdentity {
        identity(1, 0, 0, 1)
    }

    /// Same epoch/revision/media, older session: what a stop/start or a
    /// processing Apply produces.
    fn older_generation() -> CueIdentity {
        CueIdentity {
            generation: AnalysisGeneration(0),
            ..current()
        }
    }

    fn older_epoch() -> CueIdentity {
        CueIdentity {
            epoch: PositionEpoch(7),
            ..current()
        }
    }

    fn other_revision() -> CueIdentity {
        CueIdentity {
            revision: ProcessingRevision(1),
            ..current()
        }
    }

    fn other_media() -> CueIdentity {
        CueIdentity {
            media: MediaId::from_opaque(2),
            ..current()
        }
    }

    #[test]
    fn invalid_capacity_and_budget_are_rejected() {
        assert_eq!(
            CueQueue::<u8>::new(0, 64).err(),
            Some(CueError::InvalidCapacity)
        );
        assert_eq!(
            CueQueue::<u8>::new(1, 0).err(),
            Some(CueError::InvalidByteBudget)
        );
        assert!(CueQueue::<u8>::new(1, 1).is_ok());
    }

    #[test]
    fn queue_is_ordered_by_due_not_by_insertion() {
        let mut q = queue(8, 64);
        assert_eq!(
            q.add("late", MediaMs(500), MediaMs(7_000), current()),
            AddOutcome::Queued
        );
        assert_eq!(
            q.add("early", MediaMs(100), MediaMs(4_000), current()),
            AddOutcome::Queued
        );
        assert_eq!(
            q.add("middle", MediaMs(300), MediaMs(5_000), current()),
            AddOutcome::Queued
        );
        assert_eq!(
            q.poll(MediaMs(200), current()).map(|c| c.payload),
            Some("early")
        );
        assert_eq!(
            q.poll(MediaMs(400), current()).map(|c| c.payload),
            Some("middle")
        );
        assert_eq!(
            q.poll(MediaMs(600), current()).map(|c| c.payload),
            Some("late")
        );
        assert!(q.is_empty());
    }

    #[test]
    fn overflow_keeps_earliest_and_reports_drops() {
        let mut q: CueQueue<usize> = CueQueue::new(3, 64).expect("valid queue");
        for (i, due) in [500i64, 400, 300, 200, 100].into_iter().enumerate() {
            let outcome = q.add(i, MediaMs(due), MediaMs(due + 1_000), current());
            match outcome {
                AddOutcome::Overflow { dropped } => assert!(dropped >= 1),
                AddOutcome::Queued => assert_eq!(q.len(), i + 1),
                other => panic!("unexpected outcome: {other:?}"),
            }
        }
        assert_eq!(q.len(), 3, "capacity is hard-bounded");
        assert!(q.payload_bytes_used() <= q.payload_budget());
        for due in [100i64, 200, 300] {
            let cue = q
                .poll(MediaMs(due), current())
                .expect("earliest cue retained");
            assert_eq!(cue.due_ms, MediaMs(due));
        }
        assert!(q.is_empty(), "the newest-due cues were the dropped ones");
    }

    #[test]
    fn poll_releases_at_due_and_never_replays() {
        let mut q = queue(4, 64);
        q.add("only", MediaMs(100), MediaMs(400), current());
        assert!(q.poll(MediaMs(99), current()).is_none());
        assert_eq!(
            q.poll(MediaMs(100), current()).map(|c| c.payload),
            Some("only")
        );
        // Removed on release: the same position cannot show it again.
        assert!(q.poll(MediaMs(100), current()).is_none());
        assert!(q.poll(MediaMs(399), current()).is_none());
    }

    #[test]
    fn expiry_is_exclusive_and_display_only() {
        let mut q = queue(4, 64);
        q.add("gone", MediaMs(100), MediaMs(200), current());
        q.add("kept", MediaMs(300), MediaMs(900), current());
        // At expires exactly the cue is gone; the still-due cue is unaffected.
        assert_eq!(
            q.poll(MediaMs(300), current()).map(|c| c.payload),
            Some("kept")
        );
        assert!(q.is_empty());
        let mut q = queue(4, 64);
        q.add("unread", MediaMs(100), MediaMs(500), current());
        assert_eq!(
            q.poll(MediaMs(499), current()).map(|c| c.payload),
            Some("unread")
        );
    }

    #[test]
    fn stale_epoch_and_revision_are_filtered() {
        let mut q = queue(8, 64);
        q.add("old-epoch", MediaMs(100), MediaMs(1_000), older_epoch());
        q.add("old-rev", MediaMs(100), MediaMs(1_000), other_revision());
        q.add("current", MediaMs(200), MediaMs(1_000), current());
        // Polling under the current identity purges both stale cues.
        assert_eq!(
            q.poll(MediaMs(300), current()).map(|c| c.payload),
            Some("current")
        );
        assert!(q.is_empty(), "stale cues are purged, not replayed");
    }

    #[test]
    fn old_queued_cue_is_dropped_after_session_restart() {
        // StopAnalysis/StartAnalysis (or a processing Apply) advances the
        // generation WITHOUT touching the epoch: an old queued cue must not
        // be replayed under the new session.
        let mut q = queue(8, 64);
        q.add(
            "old-queued",
            MediaMs(100),
            MediaMs(1_000),
            older_generation(),
        );
        assert!(q.poll(MediaMs(500), current()).is_none());
        assert!(q.is_empty(), "pre-restart cue is purged, not replayed");
    }

    #[test]
    fn late_arriving_cue_after_restart_is_not_shown() {
        // A worker finishes after the restart and its cue is queued with the
        // stale identity it was produced under: it must never display.
        let mut q = queue(8, 64);
        q.add("late", MediaMs(100), MediaMs(1_000), older_generation());
        assert!(q.poll(MediaMs(500), current()).is_none());
        // The genuinely current cue still works.
        q.add("fresh", MediaMs(200), MediaMs(1_000), current());
        assert_eq!(
            q.poll(MediaMs(500), current()).map(|c| c.payload),
            Some("fresh")
        );
    }

    #[test]
    fn cross_source_cue_is_filtered_even_with_matching_counters() {
        // Epoch/revision/generation coincide across sources; only the media
        // identity separates them.
        let mut q = queue(8, 64);
        q.add("other-source", MediaMs(100), MediaMs(1_000), other_media());
        assert!(q.poll(MediaMs(500), current()).is_none());
        assert!(q.is_empty());
    }

    #[test]
    fn invalid_timing_is_rejected() {
        let mut q = queue(4, 64);
        assert_eq!(
            q.add("bad", MediaMs(500), MediaMs(100), current()),
            AddOutcome::InvalidTiming
        );
        assert!(q.is_empty());
        // A zero-length display slot (expires == due) is valid.
        assert_eq!(
            q.add("empty", MediaMs(500), MediaMs(500), current()),
            AddOutcome::Queued
        );
    }

    #[test]
    fn payload_byte_budget_is_enforced_explicitly() {
        // Budget of 10 bytes: a single oversized payload is rejected whole.
        let mut q: CueQueue<&str> = CueQueue::new(4, 10).expect("valid queue");
        assert_eq!(
            q.add("0123456789X", MediaMs(1), MediaMs(2), current()),
            AddOutcome::PayloadTooLarge
        );
        // Existing cues are never evicted to fit a newcomer: the incoming
        // cue is rejected with an explicit outcome instead.
        assert_eq!(
            q.add("0123456789", MediaMs(1), MediaMs(2), current()),
            AddOutcome::Queued
        );
        assert_eq!(
            q.add("more", MediaMs(3), MediaMs(4), current()),
            AddOutcome::ByteBudgetExceeded
        );
        assert_eq!(q.len(), 1);
        assert_eq!(q.payload_bytes_used(), 10);
        // After the queued cue is released, budget is available again.
        assert!(q.poll(MediaMs(1), current()).is_some());
        assert_eq!(q.payload_bytes_used(), 0);
        assert_eq!(
            q.add("more", MediaMs(3), MediaMs(4), current()),
            AddOutcome::Queued
        );
        assert_eq!(q.payload_bytes_used(), 4);
    }

    #[test]
    fn over_allocated_owned_payload_is_measured_by_capacity() {
        // String::len / Vec::len would report ~0 here; capacity does not lie.
        let mut q: CueQueue<String> = CueQueue::new(4, 16).expect("valid queue");
        let short_but_huge = String::with_capacity(1_000);
        assert!(short_but_huge.len() < 16, "test precondition: short length");
        assert_eq!(
            q.add(short_but_huge, MediaMs(1), MediaMs(2), current()),
            AddOutcome::PayloadTooLarge,
            "capacity must be measured, not length"
        );
        let mut byte_queue: CueQueue<Vec<u8>> = CueQueue::new(4, 16).expect("valid queue");
        let huge_vec: Vec<u8> = Vec::with_capacity(64);
        assert_eq!(
            byte_queue.add(huge_vec, MediaMs(1), MediaMs(2), current()),
            AddOutcome::PayloadTooLarge
        );
        // A fitting payload is accepted and accounted by capacity.
        assert_eq!(
            q.add(String::from("ok"), MediaMs(1), MediaMs(2), current()),
            AddOutcome::Queued
        );
        assert_eq!(q.payload_bytes_used(), 2);
        assert_eq!(q.len(), 1);
    }

    #[test]
    fn purging_stale_cues_frees_payload_budget() {
        let mut q: CueQueue<&str> = CueQueue::new(4, 16).expect("valid queue");
        q.add("stale", MediaMs(1), MediaMs(2), older_generation());
        assert_eq!(q.payload_bytes_used(), 5);
        q.add("current", MediaMs(1), MediaMs(9), current());
        assert_eq!(q.payload_bytes_used(), 5 + 7);
        // The stale cue is purged on poll and its bytes freed.
        assert_eq!(
            q.poll(MediaMs(5), current()).map(|c| c.payload),
            Some("current")
        );
        assert_eq!(q.payload_bytes_used(), 0);
    }

    #[test]
    fn retime_shifts_display_without_dropping_cues() {
        let mut q = queue(4, 64);
        q.add("a", MediaMs(1_000), MediaMs(2_000), current());
        q.add("b", MediaMs(2_000), MediaMs(5_000), current());
        assert_eq!(q.retime(500), Ok(2));
        assert!(q.poll(MediaMs(1_499), current()).is_none());
        assert_eq!(
            q.poll(MediaMs(1_500), current()).map(|c| c.payload),
            Some("a")
        );
        assert_eq!(q.retime(-1_000), Ok(1));
        assert_eq!(
            q.poll(MediaMs(1_500), current()).map(|c| c.payload),
            Some("b")
        );
        assert_eq!(
            q.retime(MAX_RETIME_OFFSET_MS + 1),
            Err(CueError::InvalidOffset)
        );
        assert_eq!(
            q.retime(-MAX_RETIME_OFFSET_MS - 1),
            Err(CueError::InvalidOffset)
        );
    }

    #[test]
    fn retime_keeps_minimum_readable_slot() {
        let mut q = queue(2, 64);
        q.add("short", MediaMs(0), MediaMs(100), current());
        assert_eq!(q.retime(-100), Ok(1));
        let cue = q.poll(MediaMs(0), current()).expect("cue kept");
        assert_eq!(cue.due_ms, MediaMs::ZERO);
        assert!(cue.expires_ms >= cue.due_ms.saturating_add_ms(MIN_READABLE_MS));
    }

    #[test]
    fn clear_drops_everything() {
        let mut q = queue(4, 64);
        q.add("a", MediaMs(1), MediaMs(2), current());
        q.clear();
        assert!(q.poll(MediaMs(1_000), current()).is_none());
        assert_eq!(q.payload_bytes_used(), 0);
    }
}
