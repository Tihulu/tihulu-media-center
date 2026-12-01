# Portable Next — isolated development plan

## Protected baseline

- Base: merged main `f4e2c3be7d57775dbbb75058b02feac23b6dcad6`.
- Branch: `feat/portable-next`, separate worktree.
- Preserve published `v0.2.4-playback-20261128`, all existing releases, installed
  applications, settings, models, recordings and receiver services.
- Owner authorized development of a faster, simpler, Rust-based portable next
  version and the use of Step 5 Preview / Nemotron 550B subagents.
- Development authorization is not automatic approval to install, merge,
  replace the working version, download models, or publish a new release.

## Target and honest scope

Working version: **0.3.0-alpha.1 (Portable Next)**, not a replacement release.

Start with platform-neutral, testable components rather than rewriting every
backend at once. Rust cannot by itself remove inference latency or guarantee
codec/device compatibility.

Owner clarification (2026-11-30): a full Rust rewrite is **not a goal**.
Keep working Python/JavaScript/native components where appropriate. Any
additional Rust migration needs a measured bottleneck and a demonstrated
benefit; removing redundant work or fixing asynchronous behavior may be the
better optimization. Native Whisper.cpp integration reuses C++ inference,
not a claimed Rust inference port.

Owner clarification (2026-12-01): **feature preservation is mandatory**.
The prototype's smaller scope is not permission to remove existing workflows.
Performance work must not silently disable, hide or deprecate baseline
features. Preserve working adapters rather than force a full rewrite.

Before any replacement proposal:

- Maintain a source-linked baseline feature inventory and map every feature to
  its actual candidate entry point, persisted-data requirements and evidence.
- Record missing or unverified features explicitly; a disabled navigation
  placeholder, source-only implementation or unit test is not runtime parity.
- Require relevant native/device acceptance for each migrated workflow,
  separately on supported platforms. Do not infer native codecs/devices from
  generated-WAV or cross-platform contract tests.
- Preserve channels, settings, model selections, recordings and installation
  coexistence. Migration and rollback need isolated fixture verification;
  passing tests never authorize access to owner production data.
- Missing baseline features block replacement readiness. Do not reduce the
  inventory, remove tests or relabel an existing feature as unsupported merely
  to make the gate green.

Routine isolated development and approved paired-agent reviews continue
autonomously. Installation/replacement, destructive data changes, expanded
private/cloud access, merge and release remain separate authorization
boundaries; do not infer them from the instruction to avoid routine questions.

1. **Portable Rust core:** typed media time, source epochs, processing revisions,
   explicit user-pause vs analysis-hold state, current-position acknowledgement,
   bounded cue scheduling and cancellation intents. No hardware, models or GUI.
2. **UX prototype:** dependency-free local media/caption interface with clear
   Media / TV / Radio navigation, separately scoped caption and Appearance
   controls, readable status, keyboard accessibility and truthful capability
   labels. Prototype/demonstration features must be explicitly labelled.
3. **Bridge and measured integration:** connect Rust to a desktop shell only
   after the protocol/state machine and UI interaction contracts are reviewed.
   The existing Python/C++ application is not silently switched to Rust.
4. **Platform adapters:** Windows and Apple Silicon macOS are separate build
   and runtime acceptance gates. Browser video, native libVLC and DVB/SDR are
   not interchangeable capabilities. Linux-only hardware backends remain
   explicitly platform-specific until a real alternative is implemented.
5. **Performance gates:** measure startup/UI responsiveness, queue/memory bounds,
   seek cancellation and steady-state work. Report actual baselines and
   environment, not unsupported percentage speedups.

## Initial acceptance gates

- Rust core tests pass offline, including stale source/revision rejection,
  half-open coverage endpoints, manual pause preservation, stop/restart and
  bounded queue behavior. Cosmetic changes do not restart inference.
- UI tests pass without external services; no telemetry, remote assets, model
  download, private-file import or simulated inference presented as real.
- Linux/Windows/macOS CI records actual build/test results and architecture.
  Do not infer full application compatibility from a portable library test.
- Synthetic fixtures only. No owner recordings or production settings.
- Existing application regression suite remains a separate preservation gate.
- Proposed changes stay in a Draft PR; no automatic merge or publication.

## Work allocation and token budget

- Step 5 Preview: bounded Rust-core implementation and tests.
- Nemotron 550B: independent UX prototype and interaction tests.
- Coordinator: requirements, architecture decisions, integration, independent
  verification and checkpoint commits. No duplicate full-source reviews.
- Each agent owns separate paths, avoids private files/host diagnostics, does
  not modify Git refs/index, and returns a short evidence-based report.
- Use narrow reads and short reports; no repeated full-history handoffs.

## Checkpoints

Commit each verifiable milestone with tests and explicit remaining limitations.
Keep short resumable state in `CHECKPOINTS.md`. A checkpoint is not a release,
hardware acceptance, broad security certification or owner approval.
