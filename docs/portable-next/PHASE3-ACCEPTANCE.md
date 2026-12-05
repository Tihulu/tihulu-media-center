# Phase 3: shared media identity and supervised analysis

Status: development in progress after successful phase-two platform CI.
No release, installation or production-settings migration authorized by this
document.

## Purpose

The browser picker cannot grant an ASR process a native path. Explicit
operator-selected development media can bridge this gap without an arbitrary
filesystem-path HTTP API. A separate bounded process supervisor can establish
worker identity/cancellation rules before any real model is selected.

## Independent ownership

- Nemotron: optional loopback host media handle and UI integration.
- Step 5: isolated `portable/session/` worker supervisor and CLI harness.
- Coordinator: contracts, integration tests, CI and evidence checkpoints.

## Acceptance gates

1. Default host mode serves no local media. Only an explicit CLI-selected
   regular file is available under an opaque handle, not its path/basename.
2. Streaming is bounded and supports correct single-range responses without
   loading the full file. Invalid ranges, foreign origins and unknown tokens
   fail closed. No CORS or network listening beyond IPv4 loopback.
3. Browser player and native-analysis adapter use the same opaque media ID.
   Source replacement/reopen still receives fresh controller/session counters.
4. Optional configured-media UI is truthful: media availability does not mean
   recognition is running. Normal browser-file mode remains available.
5. Worker supervision validates request correlation, complete session identity,
   actual decoded interval and bounded cue output before allowing Rust ACKs.
6. Cancel/seek/Stop/Apply cannot authorize stale output. Timeout/crash/malformed
   output reaps only owned processes; no unbounded response or request queue.
7. Tests use generated files and explicitly fake worker fixtures. Actual Rust
   state/ACK integration must use the built executable, not a replica.
8. Real model inference remains a separate gate requiring an explicitly chosen
   already-existing runtime/model; no directory scanning, implicit import of
   owner settings or downloads to make a test pass.
9. Run individual JS syntax checks, all UI suites, host/session tests and
   existing Rust gates. Cancellation is failure. Windows/macOS claims require
   actual platform jobs, not portable-looking source.

## Performance honesty

Process-per-generation cancellation is a correctness-first initial boundary,
not a performance optimization: restarting a worker may reload a model.
Measure cold loading, warm inference and cancellation separately before
choosing reuse/pooling. Do not hide model-load costs inside a seek benchmark,
run multiple simultaneous copies to mask latency, or infer application speedup
from the sub-millisecond Rust stdio baseline.

## Still outside this checkpoint

Native desktop packaging, general codec availability, real-model quality and
translation, production migration, hardware backends, signed distribution and
full accessibility acceptance remain separate gates. Preserve v0.2.4.
