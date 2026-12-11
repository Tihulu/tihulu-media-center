# tihulu-playback-core

Portable playback core for the TIHULU Media Center **portable next** prototype
(`0.3.0-alpha.1`). Pure Rust `std` library: no external crates, no OS paths, no
shell, no GUI, no network, no hardware, no clocks and no threads.

**This crate is not wired to any existing application.** It is the reviewed
state/protocol layer that a future adapter (player shell, analysis service,
caption renderer) must map onto the real system. No legacy code is switched to
Rust by this crate, and nothing here performs inference, decoding or IPC.

## API at a glance

| Module | Responsibility |
| --- | --- |
| `time` | `MediaMs` (media-timeline milliseconds), `PositionEpoch`, `ProcessingRevision`, `AnalysisGeneration`, opaque `MediaId` |
| `hold` | `HoldController`: `PlaybackState` (`Idle`/`Playing`/`UserPaused`/`AnalysisHeld`) driven by `Intent`s, answered with allocation-free `Outcome`s |
| `cue` | `CueQueue<Payload: CuePayload>`: bounded, ordered caption scheduling with explicit overflow/invalid-input outcomes, stamped with the full `CueIdentity` session identity |

Adapter loop: translate player/service events into `Intent`s
(`OpenMedia`, `StartPlayback`, `UserPause`, `UserResume`,
`PositionUpdate`, `Seek`, `StartAnalysis`, `AckCoverage`, `StopAnalysis`,
`StopMedia`, `ApplyProcessingRevision`, `ApplyAppearance`), apply them to the
controller and the cue queue, and act on `Outcome` flags
(`pause_requested`, `resume_requested`, `analysis_invalidated`,
`cues_invalidated`).

## Behavioral mapping from the legacy application

Verified legacy invariants (see `docs/PLAYBACK_CLOCK_LOCAL_20261128.md`,
`tests/test_file_caption_clock.py`, the compiled native hold regression and
`kaffeine_next/caption_timing.py`) and where they live now:

| Legacy behavior | Portable core |
| --- | --- |
| `MediaWidget::poll` freezes while `tihuluFileCaptionHoldEnabled && !tihuluBufferSessionDone_` | `StartAnalysis`/`Seek` arm a hold and request `pause_requested` |
| Release requires `buffer_ready && analyzed_start_ms <= position && analyzed_end_ms > position` with the player's own `getPosition()` | `Intent::AckCoverage` accepted only when the **controller's own playhead** satisfies `start <= playhead < end` (half-open, `MediaMs::covered_by`) |
| `file_epoch`/`file_path` must match, else `clearCaption()` | `AckCoverage` media/epoch/revision/**generation** must equal the current session, else `AckRejection::StaleIdentity` + `cues_invalidated` |
| New `buffer_generation` resets `tihuluBufferSessionDone_` | new `StartAnalysis`/`Seek`/`ApplyProcessingRevision` mark the session unsatisfied again; a monotonic `AnalysisGeneration` additionally rejects every older worker's result, including after same-media reopen, Stop/Start, repeated Start and revision rollback |
| No timeout resume after a configured duration | no time intent exists; only coverage, Stop AI, Stop or a new seek can change a hold |
| User pause preserved across release | release only resumes from `AnalysisHeld`; `UserPaused` survives every ACK |
| `tihuluSetFileCaptionHold(false)` (Stop AI) releases an owned pause | `Intent::StopAnalysis` resumes only from `AnalysisHeld` |
| Position discontinuity (seek) increments `tihuluFileEpoch` | `Intent::Seek(playhead)` advances the epoch and invalidates cues; adapters own discontinuity detection |
| `CaptionConfig.revision` gates cue display | `CueQueue` cues carry the full session identity (media, epoch, revision, analysis generation); `poll` under the current identity purges every other cue, so restarts that keep the epoch cannot replay old or late cues |
| `CueQueue` bounded to 36, keeps earliest cues, ordered by due | `CueQueue` capacity-bounded, stable due order, explicit `AddOutcome::Overflow { dropped }` |
| `retime()` shifts pending cues on offset/appearance change | `CueQueue::retime` shifts due/expires, drops nothing, keeps a readable slot |
| File cues anchored to media capture start, never host uptime | `MediaMs` is media-timeline only; no host clock is read anywhere |
| Appearance edits apply without invalidating ASR | `Intent::ApplyAppearance` is a deliberate no-op in the core |

### Worker trust boundaries and terminal exhaustion

* The player clock moves **only** through `Intent::Seek` (discontinuity)
  and `Intent::PositionUpdate` (normal progress, never advances the epoch).
  `AckCoverage` carries no position claim and cannot move or rewind the
  playhead; coverage is always evaluated against the controller's own value.
* `AnalysisGeneration` is monotonic and never reset: every session restart
  (open, start, stop, media stop, processing Apply — including same-value or
  rolled-back revisions) advances it, so results of an older worker are
  stale by construction.
* If a `u64` epoch or generation counter is exhausted, the controller enters
  a deterministic fail-closed terminal state (`counters_exhausted()`):
  analysis is disabled permanently, no acknowledgement is accepted, and an
  *owned* analysis pause is released exactly like Stop AI. A user pause is
  never resumed in that path. Counters are never wrapped or reset.

### Processing Apply while playing

`ApplyProcessingRevision` restarts analysis exactly like a seek or a
`StartAnalysis`: a currently playing, analysis-enabled session is frozen
again (`pause_requested`) so the new ASR result is awaited, an already-held
session keeps its freeze without a duplicate pause request, and a user pause
is never disturbed.

### Deliberate deviations (documented, not hidden)

1. **Freeze timing on seek.** Legacy re-froze on the next buffer-status poll;
   this core freezes immediately inside `Seek` so adapters need no timer.
   Observable result is identical ("a seek re-arms the pause").
2. **Cue release granularity.** Legacy `FileCueQueue.poll` discarded *all*
   simultaneously-due cues and returned the last (`due[-1]`). This core
   returns the earliest due cue and removes only it, so a slow adapter poll
   cannot erase unread captions. Adapters wanting legacy catch-up suppression
   drain with `poll` until `None`.
3. **Duplicate suppression** (legacy case-folded phrase dedup with a bounded
   recent map) is **not** ported: the payload is opaque here. Adapters filter
   duplicates before `add`.
4. **Cue timing heuristics** (`cue_window`, readable pacing, word-timestamp
   anchoring) are not ported; the core schedules whatever `due_ms` /
   `expires_ms` the adapter computes. Mapping those rules is adapter work.
5. **Caption rendering, OSD, SRT export, IPC and native hold plumbing** are
   out of scope by design.

## Limitations and pending integration

- Not wired to any player, service or UI; no IPC, IPC sockets, settings,
  models or recordings are touched.
- No inference, decoding, hardware, filesystem or network access — synthetic
  fixtures only. No performance or accuracy claims are made; nothing here was
  benchmarked.
- `MediaId` is an opaque `u64`: adapters must derive it stably from their own
  file/stream/service identity. The core never interprets paths.
- Memory is bounded by two explicit limits: cue count and the total payload
  byte budget (`CueQueue::new(capacity, max_total_bytes)`, payloads measured
  via the `CuePayload` trait). A bounded cue count alone would not bound
  memory: one caption payload could be arbitrarily large. Payloads larger
  than the whole budget are rejected (`PayloadTooLarge`), and exceeding the
  budget rejects the incoming cue (`ByteBudgetExceeded`) without evicting
  already-queued speech. Owned containers (`String`, `Vec<u8>`) are measured
  by **capacity**, not length; borrowed slices (`&str`, `&[u8]`) report
  length and are approximate; allocator overhead (block headers, alignment,
  the allocation itself) is outside the budget in all cases.
- Adapter boundary contract: the queue enforces the session identity on
  *poll*; adapters must also revalidate `CueIdentity` at their render
  boundary, since the core cannot police what is displayed between polls.
- Adapters own discontinuity detection (seek vs. normal advance) and must call
  `Intent::Seek`; the core never samples a clock.
- Epoch and generation counters are `u64` and never reset; at exhaustion the
  controller enters the fail-closed terminal state described above instead of
  reusing stale numbers.
- Windows/macOS acceptance, real-model ASR quality, seek/Stop behavior with
  real latency and desktop-shell integration remain unverified owner gates.

## Building and testing

```
cargo test --offline                 # 49 unit tests + 1 doctest
cargo fmt --check
cargo clippy --offline --all-targets -- -D warnings
```

Tests include: identity (media/epoch/revision/generation) rejection, coverage
evaluated against the controller playhead (worker claims cannot release),
exact half-open coverage endpoints, seek forward/backward, manual pause during
analysis, repeated/stale ACK, stop/restart/cancel semantics, same-file reopen /
stop-start / repeated StartAnalysis / revision rollback freshness regressions,
fail-closed counter exhaustion (owned-pause release, never a user pause),
appearance independence, Apply-while-playing freeze (hold re-arm, user-pause
preservation, no pause spam), queue capacity/order/stale filtering/retiming,
full cue-session identity (old queued, late-arriving and cross-source cues),
payload byte budget including capacity-measured owned payloads, counter
overflow, and two deterministic fixed-seed sequence stress runs (20,000 steps)
that assert the invariants at every step and must replay identically.
