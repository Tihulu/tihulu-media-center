# Portable Next checkpoints

## CP0 — isolated plan, 2026-11-29

- Created `feat/portable-next` from verified GitHub main
  `f4e2c3be7d57775dbbb75058b02feac23b6dcad6`.
- Existing Playback worktree and untracked `workspace/` preserved.
- Rust/Cargo and Node/npm are available; no toolchain installation performed.
- Public Step 5 Preview and Nemotron 3 Ultra 550B model IDs verified available.
- No app/model/tuner launched, settings changed, release moved or merge made.
- Next: independently implement `portable/core/` and `portable/ui/`; verify
  results, add CI and record measured evidence.
- HOLD: all Portable Next implementation, desktop integration and platform
  runtime acceptance are not yet established.

## CP0.1 — preservation gate and platform CI definition, 2026-11-29

- Existing preservation suite independently rerun in the isolated worktree:
  115 tests passed in 34.07 seconds. This is not new-platform runtime evidence.
- Added `media-portable-next.yml` for Linux x64, Windows x64 and macOS ARM64
  library/UI contracts. Workflow execution is still UNKNOWN; no CI pass claimed.
- Added `PARITY-AND-PERFORMANCE.md` separating existing functionality from
  portable implementation, integration, performance and physical-device gates.
- UI agent unit/contracts initially passed 101 tests independently, but actual
  browser inspection exposed CSS visibility and input defects. Corrections are
  in progress; the test count does not establish UI acceptance.
- Rust implementation is delegated to Step 5 Preview; independent acceptance
  is pending. Neither agent's unverified implementation is part of this
  documentation/CI checkpoint.
- No installation, model download, hardware access, merge, tag or publication.

## CP1 — static UI prototype, 2026-11-29

- Nemotron implemented dependency-free `portable/ui/`; coordinator independently
  ran `node --test`: 116 tests passed, zero failures. These include state tests
  and static DOM contracts, not 116 end-to-end browser interactions.
- `node --check state.js` and `node --check app.js` passed independently.
- Actual Chromium reload verified the initial Media panel is visible, no
  `[hidden]` element has a visible computed display, and the analysis label
  truthfully says ASR is unsupported. Earlier visibility failures are preserved
  in CP0.1 rather than reclassified as successful.
- Changes include safe caption-option DOM creation, percentage seek bounds,
  boolean hidden styling, guarded keyboard shortcuts, distinct buffering status,
  and explicit demo/prototype capability labels.
- HOLD: selected-file playback, full keyboard/pointer interaction coverage,
  accessibility audit, native desktop bridge, Rust integration and platform
  runtime acceptance. Static handler-pattern tests do not prove those behaviors.
- No owner file was selected and no model, tuner or installed app was started.

## CP1.1 — synthetic browser input check, 2026-11-29

- Coordinator generated a 20-second silent PCM WAV entirely in the browser,
  supplied it to the prototype file input and awaited real `loadedmetadata`.
  No owner file, network media, model or tuner was used; audio stayed muted
  and playback was not started.
- Chromium reported duration 20 seconds. Setting the seek range to 50 and
  dispatching its `change` event set the real media element to 10 seconds;
  the range maximum remained 100.
- The empty caption-track picker remained disabled and no `[hidden]` element
  had a visible computed display after loading the synthetic media.
- Reloaded the prototype after the check to release the temporary media.
- This validates one synthetic media-loading/change-handler path, not actual
  pointer/keyboard gestures, audible playback, codecs generally or native
  desktop-platform integration.
- Rust's initial 30 tests passed independently, but review found ACK playhead
  trust and restarted-session freshness gaps. Step 5 is correcting them;
  the Rust implementation is not yet an accepted checkpoint.

## CP2 — independently checked portable Rust library, 2026-11-29

- Step 5 implemented the dependency-free core and corrected review findings:
  player-owned position validation, monotonic analysis generation, full cue
  identity, owned-pause preservation, Apply re-arming and payload-capacity bounds.
- Coordinator additionally fixed integer-overflow edges in byte-budget addition
  and `i64::MIN` retiming, with two focused regression tests.
- Independent `cargo test --offline --locked --manifest-path
  portable/core/Cargo.toml --quiet`: 49 unit tests and one doctest passed.
- Independent locked/offline Clippy with `-D warnings` passed. Rustfmt initially
  requested wrapping of the coordinator's budget fix; formatting was applied.
- Queue budgets do not include allocator/container overhead; custom payload
  accounting remains an adapter contract. No total-process memory bound claimed.
- Added proposed `BRIDGE-CONTRACT.md`, explicitly not implemented.
- HOLD: actual native player/ASR/UI bridge, performance baseline and improvement,
  platform CI execution, desktop packaging and Windows/macOS runtime acceptance.
- Existing application and production settings remain untouched; this library
  is a development checkpoint, not a new owner-installed release.

## CP3 — three-platform contract CI passed, 2026-11-29

- Tested commit: `2a624909d0a0068cf077ee00138addda60d34987`.
- Draft PR: https://github.com/Tihulu/tihulu-media-center/pull/29
- Successful run: https://github.com/Tihulu/tihulu-media-center/actions/runs/46255901972
- Linux x64, Windows x64 and Apple Silicon jobs all completed successfully:
  Rust core tests and UI state/static contracts passed on all three.
- macOS job passed its explicit ARM64 architecture check.
- Linux additionally passed rustfmt and Clippy; these checks were intentionally
  skipped on the other two platforms, not separately verified there.
- Non-blocking warning: checkout/setup-node v4 use deprecated Node 20 action
  metadata and were forced onto Node 24. Action-version maintenance remains.
- This does not establish native desktop application, codec, real-model,
  device or performance acceptance. No merge, installation or release made.

## CP4 — bounded localhost host, 2026-11-29

- Added Python-standard-library loopback development host with exact Host /
  POST Origin validation, custom API header, static asset allowlist, request
  limits, owned-worker lifecycle and bounded response deadlines.
- Independent host/process tests: 20 passed. Synthetic subprocesses only;
  HTTP-to-real-Rust tests are written but not yet run at this checkpoint.
- Additional Nemotron review suggested crash, unsolicited-output and traversal
  tests; those were implemented and passed.
- Its claimed P0 framing flaw was not reproduced: output >8192 bytes or lacking
  a final newline is already rejected. The proposed P0 reader-stall issue is
  bounded by the two-second deadline and terminal worker shutdown; it does not
  establish a critical exploit in the trusted-worker loopback threat model.
- GET state permits absent Origin only with the required custom header and no
  CORS; POST requires exact Origin. This is intentional, not authentication
  against another process running as the same OS user.
- Added a narrow synthetic stdio timing utility; no measurement or application
  speedup claimed yet. Real bridge and UI integration are still in progress.
- Host is not installed or started for persistent use; accepted app untouched.

## CP5 — real host/Rust protocol integration, 2026-11-29

- Independently built the real `portable/bridge` executable offline and locked.
  Its six unit and nine process-integration tests passed; fmt and Clippy passed.
- Required real binary for host tests: 24 tests passed, including four actual
  HTTP -> host -> Rust core cases, not a mock bridge. Covered open/play/seek/
  pause/resume/stop, same-source reopen freshness, Appearance and large IDs.
- Synthetic debug-build stdio baseline, 200 position commands: spawn plus first
  state 0.513 ms; round-trip p50 0.057 ms, p95 0.072 ms. This excludes HTTP,
  browser, decoder, inference, memory and old-version comparison; no application
  speedup or universal latency claim.
- ASR research recorded in `ASR-ADAPTER-DECISION.md`. Browser blobs do not grant
  a native path; no arbitrary-path API or production-settings import added.
- UI integration remains unaccepted: independent syntax validation found a
  duplicate declaration despite passing static/client tests; protocol/lifecycle
  problems were returned to Nemotron for correction. New CI syntax checks and
  the unfinished UI are not included in this bridge checkpoint.
- No installation, receiver/model startup, merge or new release.

## CP6 — economical repeatable verification entry point, 2026-11-29

- Added `python3 portable/check.py --lint` as a bounded, fail-fast local gate
  for Rust core/bridge tests, individual JS syntax checks, UI tests, actual
  bridge build and required HTTP-to-Rust tests. No installation or inference.
- Its four isolated runner tests passed, including fail-fast failure/timeout,
  separate module checking and required-real-binary environment propagation.
- The complete entry point is not yet accepted: Nemotron is fixing cancelled
  UI lifecycle tests. Cancellation is a failed gate, not a framework exemption.
- Step 5 is independently auditing committed bridge protocol boundaries.
- Only runner/docs are part of this checkpoint; unfinished UI/CI edits remain
  outside it. Accepted application and user data remain unchanged.

### Independent bridge audit follow-up

- Additional Step 5 reviewer reported no verified P0/P1 findings in committed
  bridge/host scope at `6429b02`; independently reran 15 Rust bridge and 24
  host/integration tests and probed framing/UTF-8/range/resynchronization cases.
- Review cross-checked ACK prevalidation against the controller's actual
  playhead and session freshness rules. This is scoped code review, not
  application-wide security or runtime acceptance.
- Its note that HTTP omits analysis-enable/ACK/Apply commands is an intentional
  boundary, not a missing feature to expose now: no ASR adapter is connected.
  These commands must not be enabled merely to make the API look complete.

## CP7 — isolated optional analysis worker, 2026-11-29

- Added `portable/analysis/` with explicit CLI-selected local media/model,
  lazy optional Faster-Whisper import and full session identity in requests.
- Step 5 replaced selector-dependent decode with bounded reader threads,
  restricted ffmpeg protocols to file/pipe, and fixed EOF/child-exit races.
- Coordinator additionally guarded partial thread-start cleanup and bounded
  normal EOF waiting by the remaining decode deadline.
- Independent analysis suite: 43 tests passed, including the coordinator's
  thread-start failure regression. Real ffmpeg synthetic decoding ran where
  available; model inference was stubbed. No model was selected or downloaded.
- Verification runner now includes every UI suite and analysis tests; its
  five self-tests passed. Full integration gate is still blocked by UI repair.
- HOLD: actual Faster-Whisper inference, host/worker wiring, word-level timing,
  CUDA and Windows/macOS runtime parity. No recognition-ready claim.
- UI repair transferred from Nemotron to an independent Step 5 session after
  one failure and 30 cancellations; those results remain failures, not passes.
- Existing stable version, settings, models and receivers remain unchanged.

## CP8 — actual browser-to-Rust media-state check, 2026-11-29

- Step 5 repaired unresolved lifecycle promises and migrated duplicated tests
  while retaining equivalent assertions; no timeout/skip-based acceptance.
- Independent full `python3 -B portable/check.py --lint` passed. Independent
  `node --test` discovery: 171 passed, zero failed, zero cancelled.
- Actual Chromium / loopback host / real Rust process used generated 20-second
  silent PCM, muted throughout. No owner file or model used.
- The first browser run exposed Rust remaining user-paused after actual resume
  and native seek failing to advance epoch, despite passing mock tests.
  Step 5 corrected event mapping; these failures are not reclassified as passes.
- Coordinator corrected a further missing successful-command notification and
  added its subscriber regression: connection status previously remained stale.
- Final actual browser result: playing -> user_paused -> playing; native seek
  to 10000 ms and slider seek to 5000 ms each advanced the Rust epoch exactly
  once. Backend label remained connected and no hidden element was displayed.
- Test media released by navigation; owned test host shut down gracefully,
  with background completion confirming exit. No persistent monitoring started.
- HOLD: actual ASR/translation, native desktop packaging, broad codec/device
  parity, audible A/V sync and application speedup. Phase-two platform CI is
  pending; analysis subprocess fixtures are being made Windows-portable.

## CP9 — expanded platform gates ready, 2026-11-29

- Decoder failure fixtures now spawn owned Python children rather than POSIX
  shell scripts and use process handles rather than `os.kill(pid, 0)`.
- Independent analysis suite rerun: 43 passed. This local run is Linux evidence,
  not a Windows/macOS execution claim.
- Expanded platform workflow checks each JS module independently, actual Rust
  bridge tests/build, required real HTTP-to-Rust tests, verification-runner
  tests and isolated worker contracts. No real model inference in these gates.
- Workflow/fixture checkpoint is ready for three-platform CI; results pending.

## CP10 — expanded three-platform CI successful, 2026-11-29

- Tested commit: `72d2e5c86ae32675e421ee0edcaf2890079921f3`.
- Expanded PR workflow: https://github.com/Tihulu/tihulu-media-center/actions/runs/46265030455
- Linux x64, Windows x64 and Apple Silicon jobs all succeeded, including the
  real Rust bridge/host tests and isolated analysis-worker contracts.
- Preservation/build workflows also succeeded: packaging/headless smoke
  `46265030338` and native disposable/source checks `46265030365`.
- `gh pr checks 29 --json name,state,link` confirmed all 12 reported checks
  successful (includes duplicate push/PR jobs).
- The watch command ended on a GitHub GraphQL HTTP 504; this was a monitoring
  error, not a CI failure. Final check status was independently re-read.
- ASR inference, native desktop packaging and full application/device/runtime
  acceptance remain HOLD. No merge, installation or release performed.

## CP11 — phase-three isolated integration plan, 2026-11-29

- Added `PHASE3-ACCEPTANCE.md` for explicit shared media handles and bounded
  analysis supervision. Implementation is delegated on non-overlapping paths.
- Nemotron owns optional host/UI media-handle integration; Step 5 owns
  `portable/session/`. Another Nemotron performs bounded desktop-shell research.
- No selected model, actual inference, media-path HTTP API, installation,
  download or production-settings access authorized by this plan.
- Draft workflow changes will avoid duplicate push/PR portable jobs and
  docs-only portable runs, while retaining PR and manual execution. These
  changes remain outside this documentation-only checkpoint until verified.
- HOLD: all phase-three implementation and actual runtime acceptance.

## CP12 — configured media handle and real-browser check, 2026-11-29

- Owner explicitly approved switching the rate-limited media-repair agent from
  Step 5 to Nemotron 550B. No automatic model failover was assumed.
- Repaired explicit CLI-selected media serving: retained regular-file handle,
  opaque token, reserved u64 identity, bounded streaming, GET/HEAD/range and
  same-origin/CORP checks. No arbitrary-path HTTP API or model access.
- Coordinator added binary seek/read fallback for Windows without `os.pread`,
  with an independent positional-read regression; replacement tests account
  for Windows denying replacement of an opened file.
- Independent host suite: 39 passed. Independent JS syntax checks and all
  UI suites: 181 passed, zero failures/cancellations.
- Actual Chromium loaded a generated 20-second WAV via the configured-media
  button (not a browser blob), using the same reserved ID in real Rust.
  Playing -> user_paused -> playing and native seek to 10000 ms passed;
  seek advanced the epoch exactly once.
- Actual HEAD returned length 320044 and CORP same-origin; range 0-9 returned
  206, exactly 10 bytes and `bytes 0-9/320044`. No path disclosed in descriptor.
- Browser inspection caught missing discovery notifications; coordinator fixed
  them and tested the descriptor contract with/without an optional `ok` field.
  Initial fixture failures were corrected, not ignored.
- Browser test page unloaded, owned host shutdown requested, generated test WAV
  and its empty directory removed. No owner file used.
- HOLD: actual Windows/macOS execution of this new path, session supervisor
  acceptance, host-to-real-ASR wiring, model inference and desktop packaging.

## CP13 — supervised synthetic analysis and resource gate, 2026-11-30

- Added `portable/session/`: bounded process supervisor, explicit worker CLI
  wiring, validated full response identity/correlation/cue bounds and actual
  Rust hold/ACK integration tests using an explicitly synthetic worker.
- Independent tests initially passed while emitting ResourceWarnings.
  Nemotron's cleanup attempt did not resolve them and added Unix-only group
  signaling. Coordinator traced the remaining leak to the unclosed worker in
  the position-provider test, added process/pipe assertions, and replaced
  group signaling with exact owned-process terminate/kill/wait.
- Coordinator also fixed a concurrent-start recheck, first-request deadline
  accounting independent of caller IDs, Windows bridge executable discovery,
  boolean EOF validation and post-inference position-provider refresh.
- Independent session suite: 29 passed. Full local `portable/check.py --lint`
  passed, with leak warnings enabled and treated as gate failures. Six runner
  self-tests passed, including warning-with-zero-exit rejection.
- Removed duplicate portable push/PR jobs and docs-only triggers; retained PR
  plus manual execution. CI now uses the same complete verification runner.
- HOLD: actual phase-three Windows/macOS execution, selected-model inference,
  host/UI-to-analysis wiring, native desktop packaging and release acceptance.
- No production model/settings, installation, receiver, merge or release touched.

## CP14 — Apple Silicon timeout retained as failure, 2026-11-30

- Run `46326633833` on `bfda7bc`: Linux and Windows succeeded; Apple Silicon
  failed at the 120-second `host-real-rust-tests` stage. Packaging/source/native
  preservation checks succeeded. This is not three-platform acceptance.
- Previous quiet timeout reporting omitted the stalled test. Added verbose
  Python suite execution, a 45-second diagnostic traceback and bounded partial
  output preservation; the 120-second stage limit is unchanged.
- Replaced the media test harness's unbounded startup `readline()` with a
  five-second bounded startup wait and owned-process/reader cleanup.
- Full local lint/test gate and six runner tests passed. The macOS root cause
  is still unverified; this checkpoint improves diagnosis rather than claiming
  the platform failure is fixed.
- No macOS skip, timeout increase, production install or release.

### CP14 diagnostic follow-up

- Run `46327165266` kept Linux/Windows green, but Apple Silicon still failed.
  Its bounded output identified 13 configured-media child startup failures
  (39 host tests ran in 108.040 seconds), rather than a proven range/teardown bug.
- Added child-process startup traceback capture with bounded stderr draining;
  normal production hosting is unchanged. The parent now preserves up to
  40 failure lines. No startup/stage timeout was increased.
- Independent 39-test local host suite passed without resource warnings.
- macOS root cause and acceptance remain HOLD pending diagnostic CI.

## CP15 — confirmed reverse-DNS startup block, 2026-11-30

- Child traceback from Apple Silicon run `46327619754` proved the main thread
  blocked in `socket.getfqdn`, called by `HTTPServer.server_bind` during CLI
  host construction. It did not establish the advisory's pipe-teardown theory.
- Added `LoopbackHTTPServer`: use the normal TCP socket bind without reverse
  lookup, assign numeric server metadata, and reject non-127.0.0.1 addresses.
  Production host and in-process HTTP tests now use this same class.
- Two regressions require successful startup when `socket.getfqdn` raises
  and reject wildcard binding. Existing test/timeout limits are unchanged.
- Full local `portable/check.py --lint` passed, including the expanded host
  suite. Actual Apple Silicon validation is pending the next platform run.
- No skip, model startup, installation, merge or release.

## CP16 — phase-three platform gates green, 2026-11-30

- Commit `235075d` passed expanded platform run `46328071237`:
  Linux x64 36 s, Windows x64 48 s, Apple Silicon 42 s.
- The confirmed reverse-DNS startup fix therefore passed actual macOS CI;
  prior failed runs remain documented above.
- Packaging/headless smoke (`46328071271`, `46328066036`) and native disposable/
  source checks (`46328071235`) also succeeded. Draft PR #29 remains unmerged.
- Scope: core/bridge, shared-media host/UI contracts, synthetic worker/session
  supervision and resource checks. This is not real ASR, complete desktop
  packaging, codec/device parity or application-performance acceptance.
- No owner settings/models, installation, merge, tag or release changed.

## CP17 — real-worker integration contract, 2026-11-30

- Added `PHASE4-ASR-CONTRACT.md` defining opt-in host configuration, strict
  analysis endpoints, bounded continuous windows and UI hold/cue ownership.
- Separate agents own host wiring, caption UI and session CLI corrections.
  The CLI's pre-arm identity capture/default unopened handle were found during
  source review; passing lower-level tests did not establish CLI acceptance.
- A local-only helper is checking literal previous runtime references for
  availability, not scanning settings, opening weights or running inference.
- Verification runner now syntax-checks every discovered non-test JS module;
  its six isolated self-tests passed. New integration remains unaccepted.
- No implicit model selection/download, working-version replacement or release.

## CP18 — actual CLI hold-gating regressions, 2026-11-30

- After Nemotron rate limiting, one announced attempt on the other approved
  model, Step 5 Preview, completed the session CLI repair.
- CLI now opens its default reserved media handle, sends the explicit harness
  position, arms analysis and only then captures full identity. Stale,
  uncovered and rejected ACK outcomes are no longer mislabeled as accepted.
- Eight new real CLI/Rust integration cases use a worker injected only by test
  code. Independent suite: 37 passed, zero captured ResourceWarnings.
- No actual recognition/model access occurred. Host and caption-UI integration
  remain separate in-progress work; this is not real-ASR acceptance.

## CP19 — backend scope violation contained, 2026-11-30

- Native-backend agent edited an older source worktree instead of its assigned
  `portable/analysis/` scope, including unauthorized backend auto-selection.
  That implementation and its reported test results were not accepted.
- Coordinator backed up six affected source/test files, removed only confirmed
  agent-added hunks, and quarantined the two agent-created files. The four
  affected tracked files were verified to match that repository's versions;
  unrelated untracked owner work and Git refs/index remained untouched.
- Installed v0.2.4, its accepted archive and owner settings/models were not
  changed. Recovery backups remain private and are not release assets.
- Added `portable/AGENTS.md` requiring absolute-worktree/branch verification,
  assigned-path-only edits and evidence-based test reporting.
- A separate Step 5 task now owns only the isolated native worker adapter.
  Actual inference and phase-four acceptance remain HOLD.

## CP20 — caption UI async-control unit checkpoint, 2026-11-30

- Step 5 corrected asynchronous owned-pause correlation, state-derived
  analysis control and request-time source/discontinuity invalidation.
- Independent syntax checks covered all five non-test JavaScript modules.
  Independent Node discovery: 231 passed, zero failed/cancelled/skipped.
- Added task-ordered media-event stand-ins and stale-in-flight response tests;
  these are functional unit tests, not real-browser/real-ASR acceptance.
- Appearance now targets the live caption overlay separately from processing.
- HOLD: actual host endpoint compatibility, real native-worker inference,
  browser hold/ACK behavior and phase-four platform CI. Other agents still own
  those separate paths; they are not included in this UI checkpoint.
- No installation, production-model access, merge or release.

## CP21 — real native CPU inference on generated speech, 2026-11-30

- Isolated Step 5 implementation added explicit `whisper-cpp` worker selection,
  existing-executable/model-file validation, bounded native JSON/process
  handling and tests. No auto-selection, environment detection or downloads.
- Independent analysis suite: 80 passed. First real inference failed because
  the parser rejected legitimate CLI display-timestamp metadata. Coordinator
  added its regression and accepts known optional metadata while preserving
  strict numeric offsets, bounds and rejection of unknown fields.
- Actual existing CPU runtime/model processed generated speech at media
  positions 0, 12000 and 24000 ms. Each 8000 ms window covered its request and
  recognized the expected red/green/blue keyword. Worker round trips were
  3.280, 3.230 and 2.867 seconds on this one environment.
- These timings include the current native per-request process/model path.
  They are not application-speedup, warm-cache or old-version comparisons.
- Input was synthesized locally with the existing FFmpeg flite filter; no
  owner recordings/settings were read or modified. Asset manifests and raw
  local evidence remain private. Initial failures remain preserved locally.
- Owner clarified that full Rust migration is not the objective; PLAN now
  requires measured benefit for further ports. Native inference reuses C++.
- HOLD: actual host/UI recognition holds, seek/stale-result acceptance, native
  translation integration and phase-four cross-platform/runtime acceptance.

## CP22 — actual UI/host/native recognition seek acceptance, 2026-11-30

- Host async controller added with optional explicit configuration, bounded
  concurrency/prefetch and the same owned Rust bridge. Full local gate passed.
- Real browser exposed a null bridge binding, duplicate media-event forwarding
  and a host string identity versus UI object contract mismatch. Corrections
  were tested; an actual host response now passes the shipped JS validator.
- Continuous probing exposed unnecessary native inference on exact-zero PCM.
  Worker now skips only digital zero, not amplitude-threshold/VAD detection;
  nonzero quiet samples still run inference. Strict timestamp guards remain.
- Three actual generated-speech cases passed through the UI, host, Rust and
  native CPU worker: red at 0 s, green seek at 12 s, blue seek at 24 s.
  Analysis-owned pause/resume worked; native user pause survived blue analysis
  and Stop. Stop cleared text and produced no further analysis fetches during
  the bounded 700 ms observation.
- A previous clear-text check inspected retained hidden DOM text, not proven
  visible replay. It was not counted as visible stale output; hidden text is
  now explicitly cleared and the final browser test checks both.
- Sanitized generated-input evidence: `evidence/real-asr-seek-20261130.json`.
- HOLD: continuous EOF acceptance (running separately), final phase-four CI,
  translation integration, native packaging and broad runtime/device parity.

### CP22 follow-up: continuous failure retained

- Full local gate passed before the continuous run. Independent final UI
  discovery: 247 passed, zero failures/cancellations/skips.
- Continuous playback did not reach EOF: it stopped on `bad_timestamps` near
  27.226 s. Do not extrapolate the passing seek cases to continuous acceptance.
- Native CLI inspection of generated input proved a `[BLANK_AUDIO]` annotation
  with offsets 0..9000 ms for a 5000 ms clip at position 27000 ms. A real speech
  window at 25000 ms had valid 0..1860 ms offsets; exact-zero input at 30000 ms
  independently demonstrated native hallucination text, supporting the skip.
- Separate worker correction targets only that known non-speech annotation;
  malformed/ordinary speech timestamps must remain rejected.
- Source review also found per-window re-arming rather than actual prefetch.
  A separate host task now targets bounded adjacent-window prefetch without
  unnecessary pause/generation churn. No new Rust migration is proposed.
- Test host shut down cleanly. These corrections and continuous EOF remain
  pending; the passing seek/Stop evidence is preserved separately.

## CP23 — exact silence and native annotation acceptance, 2026-11-30

- Worker skips inference only for nonempty exact-zero PCM, preserving actual
  decoded coverage/EOF. Very quiet nonzero samples remain eligible for ASR.
- Native parser drops only the exact trimmed `[BLANK_AUDIO]` annotation after
  strict entry validation. It does not clamp ordinary speech offsets or
  manufacture a display interval.
- Independent analysis suite: 94 passed, zero captured ResourceWarnings.
- Real CPU worker reran the previously failing 27000 ms / 5000 ms generated
  speech-tail case: covered=true, zero cues, no error, 2.349 s round trip.
  Empty output is the expected non-speech annotation behavior, not a speech
  keyword accuracy claim.
- Raw synthetic local evidence retained privately. No downloads, owner-default
  changes or general application-speedup claim.
- HOLD: continuous EOF and normal-window prefetch acceptance, remaining host
  integration tests and phase-four platform CI.

## CP24 — real continuous native CPU acceptance, 2026-11-30

- Independently reran analysis (103 tests) and session (46 tests): all passed,
  zero skips and zero captured ResourceWarnings.
- Native speech offsets extending beyond a full decoded window now produce
  a private validated context hint, never a cue or invented coverage. The host
  may retry the same position/identity with genuinely longer decoded audio,
  capped at two retries, 20 seconds and the fresh-clock prefetch horizon.
- Actual generated 36-second speech played through the UI, host, real Rust
  bridge and native CPU worker to EOF. Red, green and blue captions appeared;
  no analysis errors or intermediate pauses after the initial analysis hold.
  Actual coverage ended at 36000 ms, EOF true, status ready.
- A private pass-through diagnostic wrapper observed the real worker. It did
  not replace inference, modify native results or serve fixture responses.
- Sanitized evidence: `evidence/real-asr-continuous-20261130.json`.
- Full local gate was separately attempted and FAILED its existing host stage
  time budget. This passing runtime test does not override that failure.
  Test teardown/provisional retry fixtures are being reviewed without raising
  the timeout or counting mocked peer tests as integration acceptance.
- HOLD: final host/local/platform gates, seek acceptance after the latest
  protocol changes, translation, native packaging and audible A/V parity.
  No installation, release, model download or accepted-release change.

### CP24 follow-up — post-EOF seek remains HOLD

- After the passing continuous run, paused backward seek from EOF to 24 s
  cleared the caption but did not display blue within 12 seconds. Rust remained
  user_paused, the host reported no error, and Stop cleared the overlay.
- This is a failed post-EOF acceptance case, not a passing seek result.
  EOF/re-arm versus UI polling lifecycle is under investigation; no root cause
  is claimed yet. Earlier pre-EOF seek evidence is not substituted for it.

## CP25 — integrated retry and post-EOF controller gates, 2026-11-30

- Independent complete `python3 -B portable/check.py --lint`: all 16 stages
  PASS in 34.23 seconds, including shipped host/session integration.
- Host retry tests now use actual worker stdio, the shipped Supervisor and
  real Rust. Provisional Supervisor peer shims and schema-dependent skips were
  removed. Mismatched identity/request IDs on context hints are covered by two
  additional session regressions.
- Test teardown previously joined a running HTTP server before shutting it
  down because cleanup registration executed LIFO. Ordered shutdown/join/close
  removes that repeated wait. The shorter server poll interval is test-only;
  no production deadline or verification timeout was raised.
- Host EOF handling now checks changed identity before the finished-session
  early return. Synthetic-worker/real-Rust regressions cover post-EOF backward
  seek, paused seek and fresh-worker ownership.
- Independent UI review was corrected: EOF does not disable host analysis,
  so UI polling continues. No speculative UI auto-restart patch was applied.
- Latest real-model rerun could not start: the earlier generated fixture and
  launch script under `/tmp/opencode/portable-real-asr-mnvx8sny/` were absent.
  Its local raw evidence is therefore unavailable in this environment; the
  sanitized committed evidence remains. No deletion cause is claimed.
- HOLD: real-model post-EOF seek verification of this correction, final
  platform CI, translation, packaging and audible/device parity.
  Earlier CP24 runtime success does not prove the latest post-EOF fix.

### CP25 platform CI — failures retained

- Pushed checkpoint `a88b9e108055056f94846bd9f365dc9b18b3f681`.
- Platform run: https://github.com/Tihulu/tihulu-media-center/actions/runs/46366209816
  FAILED on Linux, Windows and Apple Silicon; local PASS is not substituted.
- Linux: two native startup tests expected exit 0 but observed 2; six analysis
  tests skipped. Ambient decoder availability is being investigated, not
  treated as proven root cause.
- Windows: two worker cleanup assertions depended on a fixture exit marker;
  shifted-result identity assertion also failed. Apple Silicon failed the same
  shifted-result assertion. Owned-process reaping and deterministic observation
  require review; no platform skips or relaxed invariants are authorized.
- Separate preservation/native build run passed:
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46366209793 .
  AppDir/headless smoke runs 46366202665 and 46366209778 also passed.
- These packaging/static checks do not prove portable runtime/device parity.

## CP26 — platform failure corrections, 2026-11-30

- Native construction tests now supply an explicit benign decoder fixture;
  backend construction no longer depends on ambient FFmpeg availability.
  Independent PATH-empty run: 103 tests, no failures, six explicitly skipped
  real-decoder tests. No dependency installation or production change.
- Windows cleanup assertions now capture the actual owned worker process and
  verify exit, closed pipes and released supervisor ownership rather than
  depending on a Python finally marker surviving forced termination.
- An initially proposed generation-only exemption was rejected in review:
  it could accept obsolete in-flight results. It was never pushed.
  Full four-field identity checks remain mandatory for results and retries.
- EOF may adopt only a fresh identity after its own successful release, with
  unchanged media/epoch/revision and exactly one generation increment.
  Later generation changes still reconcile. Three real-Rust/stdio regressions
  cover in-flight generation drift, stable own EOF release and subsequent drift.
- Independent full local lint gate after the corrections: 16 stages PASS,
  36.88 seconds. This is not Windows/macOS execution evidence.
- HOLD: replacement platform CI and real-model post-EOF seek acceptance.

### CP26 replacement CI and Windows test follow-up

- At `56ed5b4`, Linux and Apple Silicon passed platform run
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46372561626 .
  Windows host tests passed, but analysis failed one constructor permission
  assertion: Windows executable-access checks do not imply POSIX mode bits.
- Corrected only the test contract. Real missing-file/directory/model checks
  remain; a narrowly scoped permission-denial test proves rejection without
  assuming POSIX semantics. A separate regression distinguishes constructor
  path validation from actual execution, which must still fail closed.
- Independent complete local lint gate after this test-only change: 16 stages
  PASS, 36.26 seconds. Windows execution still requires replacement CI.
- Six decoder-dependent tests are explicitly skipped on CI without FFmpeg;
  platform PASS must not be described as real native-model inference.

## CP27 — three-platform contracts PASS, 2026-11-30

- Verified run head `dddcb0c7c18e22218216cce17bf00615c486c2ca`.
- Linux x64, Windows x64 and Apple Silicon contract gates all PASS:
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46373432512 .
- Preservation source/native disposable build also PASS (46373433685);
  AppDir/headless smoke PASS (46373425573 and 46373432511).
- This supersedes the failed platform-gate status, not the retained failure
  evidence. It does not establish Windows/macOS real inference, native desktop
  packaging, device parity or audible A/V sync.
- HOLD: real-model post-EOF seek acceptance, translation integration and
  native-shell/package work. Draft PR remains unmerged; v0.2.4 unchanged.

## CP28 — real post-EOF caption recovery PASS, 2026-11-30

- Durable opt-in helper added under `portable/acceptance/`. Independent helper
  tests: 19 PASS, including real owned-child shutdown. Unit mocks are not
  counted as native inference evidence; helper tests are separate from CI.
- Reconstructed generated 36-second input without downloads or owner-default
  changes. Existing small-model copies were byte-identical. An existing CLI
  was explicitly selected for this fresh run; it is not asserted identical to
  the earlier runtime whose temporary metadata was lost. Paths remain local.
- Actual application code `dddcb0c` played red/green/blue captions through EOF:
  enabled true, ready, EOF true, no error, coverage 190..36000 ms and no
  intermediate pauses after the initial analysis hold.
- Then paused seeks from EOF to 24 s (blue), 0 s (red), 12 s (green) all PASS:
  old text cleared, correct fresh caption, Rust user_paused, no error.
  Stop preserved user pause and cleared/hidden the caption overlay.
- Sanitized evidence: `evidence/real-asr-post-eof-20261130.json`.
- Browser reset to blank; graceful shutdown requested only for the exactly
  identified owned acceptance helper. Generated evidence retained.
- HOLD: translation integration, selective performance measurements, native
  desktop packaging, audible/device parity and Windows/macOS real inference.
  No installation, merge or release performed.

## CP29 — initial native CPU timing attribution, 2026-11-30

- Opt-in microbenchmark ran three actual 5000 ms generated-speech windows with
  the explicitly selected existing native CPU CLI/model. No silent/empty input,
  no mocked inference and no downloads; all native exit codes zero.
- Decode: 25.502..31.221 ms; WAV write: 0.102..0.129 ms;
  native CLI wall including spawn: 1512.289..1594.990 ms.
- CLI-reported model load: 103.73..125.63 ms, approximately 7..8% of CLI wall.
  CLI-reported totals: 1477.41..1560.93 ms. These are native reports, not an
  independent model-initialization profiler.
- Python worker reuse does not imply loaded native-model reuse: native CLI is
  invoked per non-silent window. Nevertheless these samples do not justify a
  new Rust port or persistent service solely to remove model reload time.
- Sanitized numeric evidence: `evidence/native-microbenchmark-20261130.json`.
- No caption-accuracy, cold-cache, whole-application speedup, v0.2.4 comparison
  or Windows/macOS performance claim. Further optimization requires matching
  workload and startup/seek measurements.
- Independent acceptance/helper suite after measurement fixes: 44 tests PASS.
  Separate real generated silence window at 6000 ms decoded 5000 ms in
  32.115 ms; nonempty exact-zero PCM skipped CLI with null native timings,
  no native return code and no generated JSON. No silence speedup inferred.

## CP30 — standalone translation contracts; real startup failure retained

- Optional standalone Python worker/supervisor added, not connected to the
  host/UI. No Rust, ASR hold/ACK, installed package or owner-default changes.
- Worker validates bounded cue text, exact configured language pair, canonical
  four-field identities (including valid zeros), strict JSON and atomic output.
  Dependency imports run with isolated temporary HOME/XDG settings; tests
  verify dependency output suppression and cleanup without production bypasses.
- Parent uses owned stdio, a shared request deadline, cancellation event,
  exact correlation and fresh identity checks. Tests include actual saturated
  owned-pipe cancellation, but use a fixture worker and a labelled identity
  provider rather than real Argos or Rust.
- Independent local gate: 17 stages PASS, 47.43 seconds.
- Privately located one existing Argos runtime and one explicit en-to-tr
  extracted package. First real supervisor probe FAILED with worker_closed
  after 0.067 s. Source inspection found script invocation versus relative
  import mismatch; actual shipped-CLI regressions are now required.
- HOLD: real Argos success, platform translation tests and host/UI integration.
  Do not treat these synthetic passes as translation acceptance.

## CP31 — real standalone offline translation PASS, 2026-11-30

- Fixed script-versus-package import launch mismatch and added genuine shipped
  CLI tests. Parent now distinguishes allowlisted null-correlation startup
  refusals from stale responses; no text can publish from a startup error.
- Existing Argos 1.11.0 exposes ChunkType.NONE but does not implement its
  PackageTranslation constructor branch. The selected adapter explicitly uses
  Package plus CTranslate2 CPU/int8 and apply_packaged_translation with a local
  no-SBD splitter. No default package scan, fallback, extra model or upgrade.
- Independent complete local lint gate: 17 stages PASS, 47.73 seconds.
  Translation tests include fixtures and failure-path isolation; those are
  distinct from the following actual local-package inference.
- Real shipped supervisor/worker translated two generated sentences en-to-tr:
  "This is the red chapter." -> "Bu kırmızı bölüm." (3.633 s);
  "The green garden is quiet." -> "Yeşil bahçe sessiz." (0.013 s).
  Same owned worker confirmed; cue IDs, intervals and zero-valued revision
  preserved. Parent called owned cancellation after the probe.
- Sanitized evidence: `evidence/real-translation-20261130.json`.
- No translation-quality improvement, application speedup or real Rust identity
  provider claimed. Existing model/runtime paths remain private.
- HOLD: translation platform CI, ASR-to-translation host/UI wiring, seek/Stop
  integration acceptance, native packaging and audible/device parity.

### CP31 platform run — partial PASS, retained timing failure

- Run https://github.com/Tihulu/tihulu-media-center/actions/runs/46392657420
  at `6909243`: Linux and Windows PASS.
- Apple Silicon failed the ASR host crash test while obtaining the owned
  worker handle (`the controller never owned a worker`). The quickly crashing
  fixture can exit and be reaped before the polling helper observes it.
  A deterministic fixture barrier is being added; cleanup assertions remain.
- This is a failed overall platform gate, not complete cross-platform PASS.
  The macOS translation stage was not reached; no macOS translation claim.

### CP31 crash-test barrier correction

- Added a test-only crash_gate fixture. It stays alive behind a barrier until
  the test captures its actual owned Popen and verifies the armed PID; the test
  then releases a real os._exit(3), without finally/atexit cleanup markers.
- Assertions still require reaped process, closed pipes, released controller
  ownership, analysis hold released and shared Rust bridge alive.
- Independent targeted regression PASS in 0.120 s, no ResourceWarnings.
  Agent additionally reports 20 repeats and the 103-test host suite passing;
  those reports do not replace a new macOS CI result.

## CP32 — standalone translation platform gates PASS

- Verified head `a50a3d228512012b01460627aeb8a33bc4cb24d3`:
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46393651315 .
  Linux, Windows and Apple Silicon all PASS, including the new standalone
  translation contracts and deterministic ASR crash-cleanup regression.
- Preservation source/native disposable build (46393651314) and AppDir smoke
  runs (46393640181, 46393651283) also PASS.
- These are isolated model-free platform gates. Only the separate local Argos
  probe establishes real translation; no Windows/macOS model inference claim.
- Host/UI translation integration is in progress separately and is not covered
  by this checkpoint or accepted as complete. Draft release remains HOLD.

## CP33 — host/UI translation integration failures retained

- Added optional host controller, translated overlay and strict client schema;
  standalone worker/Rust/installed application remain separate.
- Review caught and corrected missing HTML wiring, incomplete identity guards,
  stale-flag clearing, duplicate exports and a host module name collision.
  The controller is named translation_controller.py to avoid shadowing the
  translation package; no importlib alias cache remains.
- Expanded independent local lint gate PASS: 17 stages, 53.69 seconds.
  Real configured CLI nevertheless failed: argparse supplied package_dir as
  Path to a string-only validator. Conversion and seven actual CLI startup
  regressions were added; partial/invalid configurations remain fail-closed.
- The next real browser run recognized the original red chapter but translation
  remained analyzing, enabled, error=null, with no translator child.
  Cause: shipped server started analysis before attaching translation, while
  attach did not start its controller thread. This runtime failure is not
  overridden by the passing controller fixtures.
- Explicit ASR Stop sent; browser reset to blank; exactly identified owned
  combined test host shut down cleanly. No owner services touched.
- HOLD: corrected attachment lifecycle, real translated-browser acceptance,
  integration platform CI and packaging/device parity.

### CP33 real integration follow-up — partial PASS, two failures retained

- Corrected late attachment now starts the idle translation thread without
  enabling translation or loading models. Actual red ASR/translation reached
  the browser after coordinator replaced a Node-only Buffer.byteLength call
  with browser TextEncoder and added Buffer-absent/null-cue regressions.
- Repeated paused red/green/blue seeks PASS: original and translated stale DOM
  cleared immediately, current translated keywords displayed, Rust user pause
  preserved. One earlier green wait did not complete; later instrumented blue
  and a full repeated red/green/blue run passed. No unsupported root cause is
  assigned to that earlier observation.
- Translation-only Stop PASS: translation disabled/cleared, original caption
  unchanged and ASR enabled, manual pause preserved.
- Continuous 36-second EOF PASS for both original and translated chapters, no
  reported ASR/translation errors. Brief pause/resume observed at
  29.937/30.017 s; this is not described as pause-free playback.
- Paused post-EOF seeks to 24 s and 0 s PASS with fresh translated captions.
- FAIL: live size input left both overlay computed fonts at 16 px.
- FAIL: ASR Stop cleared both overlays but backend translation.enabled stayed
  true. Terminal propagation is being repaired; not counted as full cleanup.
- Retained sanitized partial report:
  `evidence/translation-integration-initial-20261130.json`.
- Explicit translation Stop sent afterward; exactly owned test host shut down.
  Appearance, ASR terminal cleanup and integration CI remain HOLD.

## CP34 — real Appearance and terminal cleanup repair cases PASS

- Fixed ASR terminal propagation: explicit Stop/error/source close disable the
  translator and clear identity/cues; seek invalidation remains different and
  preserves the explicitly enabled translation pipeline.
- Actual browser verified original red + Turkish caption, then opened the
  enabled Appearance panel: both fonts changed 16 -> 24 px live, and restored
  to 16 px when closing without Apply. Rust identity and manual pause unchanged;
  processing Apply was never clicked and no model restart was requested.
- An intermediate attempt could not open Appearance because the options button
  was permanently disabled. Coordinator enabled it for loaded media regardless
  of external subtitle tracks, adding a regression. The old DOM test requiring
  permanent disablement was updated explicitly to this new requirement; the
  subtitle-track selector remains disabled.
- Actual ASR Stop then returned both enabled flags false, translation identity
  null, cue count zero, both overlays hidden/empty, manual pause preserved.
- Sanitized repair evidence:
  `evidence/translation-integration-repairs-20261130.json`.
- Final local gate still FAILED due to ResourceWarning in a new CLI test:
  captured pipes were not closed after waiting/removing its Popen. All 140
  assertions passed, but resource warnings are failures, not ignored noise.
  Bounded pipe cleanup and genuine CLI startup tests are being repaired.
- Exactly owned acceptance host shut down cleanly. HOLD: clean final local
  gate, integration platform CI, native packaging and audible/device parity.

## CP35 — integrated local gate PASS

- Independent final `python3 -B portable/check.py --lint`: 17 stages PASS,
  56.19 seconds, with ResourceWarning detection still enabled.
- New CLI test cleanup now always waits/reaps, closes captured pipes and joins
  the owned URL-reader thread. URL reads are deadline-bounded; POSIX SIGINT is
  distinguished from Windows termination without claiming Python finally there.
- Includes original ASR preservation contracts, 327 UI tests and 140 host tests,
  plus standalone analysis/session/translation and Rust gates.
- Real inference/browser evidence and its retained failures remain separate:
  no claim that the original partial report passed Appearance or ASR Stop.
  The later explicit repair report covers those two actual browser cases.
- HOLD: three-platform CI for this integration, native packaging, audible/device
  parity and broader real-media coverage. No installation, merge or release.

## CP36 — translated-caption integration platform gates PASS

- Verified head `e21e8108ad4f7a4118cd062556c0a9c90bc3e9a8`:
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46408754843 .
  Linux x64, Windows x64 and Apple Silicon core/UI/host/translation contract
  gates all PASS, with resource-warning detection enabled.
- Preservation source/native disposable build (46408754673) and AppDir/headless
  smoke (46408747756, 46408754819) also PASS.
- This supersedes the integration CI HOLD, not the retained earlier failures.
  Real native-ASR/Argos browser evidence remains the separate generated-input
  local acceptance documented in CP33..CP34, not a CI inference claim.
- Native desktop packaging, audible A/V sync, devices/codecs and broader media
  acceptance remain HOLD. One brief continuous-playback hold was observed;
  no pause-free, translation-quality or v0.2.4 speedup claim.
- Draft PR #29 remains unmerged. Accepted v0.2.4, models, settings, recordings
  and installed application remain unchanged.

## CP37 — native packaging boundary and shell prerequisites

- Existing AppDir/native preservation workflows do not package Portable Next;
  the three-platform Portable Next workflow currently verifies tests only.
  Packaging gates and transitive-runtime inventory are documented separately.
- Initial shell assessment wrongly treated Chromium acceptance as Tauri Linux
  proof, conflated QtWebEngine with QtMultimedia codecs and proposed bundled
  models. Coordinator replaced those claims with explicit UNKNOWN/HOLD and
  retained owner-external model requirements; neither shell has runtime proof.
- Read-only prerequisite probe: WebKitGTK 4.1 and cached Tauri 2 sources/CLI
  unavailable. No dependency download attempted. GTK 3.24.41 metadata present;
  existing PySide6 QtWebEngine imports succeeded with isolated XDG settings.
- A source-only Linux QtWebEngine feasibility spike is assigned using the
  existing dependencies and generated media, no ASR/Argos/model loading.
  It is not a final cross-platform-shell selection or a package/install.
- HOLD: actual native-window smoke, navigation/permission and shutdown proofs,
  packaging, broader codecs/device parity and audible synchronization.

### CP37 first native-window smoke — FAIL retained

- Independent shell unit suite: 21 PASS. Actual Linux QtWebEngine window was
  run against the shipped host and real Rust bridge with generated WAV only.
- Smoke returned exit 5: media load/play/seek/pause unconfirmed; navigation
  and network denial counters true. closed_owned_host remained false in the
  report, which was evaluated before cleanup rather than after verified reap.
- Source review found denial probes ran immediately on page load, before the
  asynchronous media probe completed, and a rejected navigation overwrote the
  earlier load state. Probe order and reporting are being corrected.
- An outer bounded watchdog used a fresh process group; only that owned test
  group was signalled during final cleanup. No owner process was targeted.
- Sanitized failed evidence: `evidence/qt-shell-initial-20261130.json`.
  No native media, inference, packaging or final-shell acceptance claim.

### CP37 second native smoke — UI load/cleanup PASS, media HOLD

- Fresh scoped agent repaired missing load/timer composition and added tests
  that actually execute the shipped window setup against fake Qt signals.
- Independent 36-unit-test gate PASS. Actual Qt run confirmed UI load and
  owned-host reap, but no media play/seek/pause; exit 5 remains a failure.
- Fixed probe currently clicks the configured-media button immediately, before
  asynchronous discovery may enable it. Bounded readiness waiting and short
  diagnostics are being added; this is a source-level hypothesis, not yet a
  verified explanation of the actual media failure.
- Evidence: `evidence/qt-shell-second-20261130.json`. Neither security denial
  nor native media acceptance is claimed from this second run.

## CP38 — bounded Qt feasibility outcome: HOLD

- Independent shell unit suite: 52 PASS, zero ResourceWarnings. Includes real
  Node execution of the fixed probe against fake DOM/clock and fake-Qt
  composition tests; these do not count as native acceptance.
- Final actual Linux QtWebEngine run loaded the shipped UI, discovered the
  visible configured-media button, opened generated WAV metadata (36 s,
  readyState=4, media_error_code=0), and verified owned-host cleanup.
- Programmatic media play was rejected; play/seek/pause remain false and exit
  5 is HOLD. No exception name was captured, so autoplay-policy versus another
  play failure is UNKNOWN, not an established codec failure.
- Denial probes intentionally follow successful media completion and were not
  reached in this run. Earlier denial counters do not establish a complete
  successful window path.
- Evidence: `evidence/qt-shell-diagnostic-20261130.json`. One intermediate
  private report also retained button-clicked without metadata; it prompted
  readiness and short-code diagnostics, not a success claim.
- No sandbox/autoplay/security flag was relaxed, no codec/dependency/model was
  downloaded, and no application was installed or released. Outer watchdog
  cleaned only the dedicated test process group.
- Next native-specific gate: distinguish play rejection reason and test an
  actual permitted user-gesture path without weakening browser security.
  Tauri, final wrapper selection, packaging and audible/device parity stay HOLD.

## CP39 — post-spike application CI remains PASS

- Verified head `67b5018688037c8d738a3aab6952388a802d7167`:
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46459630065 .
  Linux, Windows and Apple Silicon application contract gates all PASS.
- Preservation native build (46459630026) and AppDir smoke runs
  (46459615832, 46459630063) also PASS; they do not package Portable Next.
- The 52 shell unit tests were run separately on Linux, not by this application
  workflow. Green CI does not supersede the native-window runtime HOLD.
- ASR/translation browser acceptance remains intact; native programmatic play,
  the complete denial sequence, packaging and release remain HOLD.

## CP40 — Linux QtWebEngine generated-WAV feasibility PASS

- Independent shell unit suite: 69 PASS, zero ResourceWarnings. New real Node
  probe tests classify only allowlisted exception names, with no raw messages.
- Actual programmatic play reported NotAllowedError (play_not_allowed). No
  policy was weakened. The smoke sent one synthetic Qt click to the existing
  Play control within the owned window; an actual playing event followed.
- Actual native window then confirmed 36-second generated-WAV metadata, play,
  seek and pause, separate navigation/network denials, and post-stop host reap:
  exit 0. Synthetic input is not described as a human-gesture acceptance test.
- Evidence: `evidence/qt-shell-gesture-20261130.json`. Earlier failed reports
  remain retained; this supersedes only the bounded Linux media-smoke HOLD.
- No ASR/Argos/model loading in this shell test. The separate backend probe is
  a request-time diagnostic, not final Rust/media synchronization proof.
  wall_seconds includes a deliberate smoke timer, not startup performance.
- HOLD: native inference integration, native Rust/media-clock acceptance,
  audible/codecs/devices, Windows/macOS runtime, final shell selection,
  deterministic packages and release. Existing application checkpoint remains
  green; v0.2.4 and all owner assets/defaults unchanged.
- Independent application lint gate after the isolated spike updates: all 17
  stages PASS in 56.34 seconds. The 69 shell unit tests remain a separately
  executed Linux gate, not a claim that CI created native windows.

## CP41 — source-only archive verification PASS

- Added a strict 32-source-file allowlist, including the shell's one dynamic
  acceptance lifecycle dependency. No recursive source-directory scan or
  arbitrary untracked/private-file inclusion.
- Bounded single reads feed both hashes and archive data; symlink checks and
  checked descriptors fail closed. Output creation is exclusive. Close/write
  errors propagate; partial failures are retained, never silently overwritten.
- Embedded SOURCE-MANIFEST.json is the 33rd member. Verification bounds
  compressed/decompressed bytes, member count/type/size/metadata and strict
  manifest content before member reads. No filesystem extraction by verifier.
- Independent package unit gate: 60 PASS, no ResourceWarnings. Actual dry-run
  used the shipped CLI root and created no output.
- Two actual source archives were byte-identical; both manifests verified.
  Extracted host/session/translation/shell --help succeeded dependency-free,
  and the extracted Rust bridge built offline with locked manifests.
- Evidence: `evidence/source-archive-20261130.json`. This was a working-tree
  snapshot while native inference smoke work continued; its hash is not
  asserted to represent a later committed revision.
- Archives remain private disposable verification artifacts, not published.
  No runnable dependency bundle, installer, complete GPL corresponding source,
  licensing completeness or Windows/macOS binary packaging claim.
- Source-archive contracts added to the fail-closed verification runner.
  Independent full local lint gate: 18 stages PASS in 57.26 seconds.
  Cross-platform execution of this new stage remains a separate CI gate.

## CP42 — new packaging CI failures and native inference probe HOLD

- At `c5ef67d`, run
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46525961308
  passed Linux, failed Windows and Apple Silicon in the new source-archive
  stage. Earlier application stages remained green; overall CI is not PASS.
- Windows: embedded-manifest test hash mismatch. Apple Silicon: multiple
  archive-create fixtures returned exit 2. Fixture newline bytes and
  canonical temporary-directory paths are under investigation, not yet
  asserted as proven platform root causes. No protection or test was skipped.
- First actual opt-in native ASR/Argos smoke displayed original ASR captions
  and preserved pause, but translated/identity acceptance failed with
  identity_mismatch. Probe review found a single premature identity sample
  before translation identity was assigned, presence-only identity checks and
  a Stop predicate contradicting the still-available ASR Start button.
- Probe repairs are separate from application changes. Native inference remains
  HOLD until fresh four-field equality, translated display, seek invalidation
  and Stop cleanup are actually observed. No failed probe is counted as PASS.

## CP43 — native inference partial acceptance, seek still HOLD

- Independent shell gate: 103 tests PASS, no ResourceWarnings. Actual Linux
  QtWebEngine generated-fixture run displayed original and translated captions,
  matched all four snapshot identity fields and preserved manual pause through
  ASR Stop. Both pipelines disabled, both overlays cleared, navigation/network
  denied, and the owned host reaped.
- Process exit 0 is NOT full acceptance: independent source review found its
  purported post-stop seek merely toggled transport after both pipelines were
  disabled. Seek flags were neither reported nor required for success.
- A real seek-before-Stop gate is required: position change through shipped
  controls, both old overlays cleared, changed identity matching the fresh
  ASR/translation/control snapshot, fresh translated display and pause retained.
  Probe validation must also reject non-object control identities.
- Evidence: `evidence/qt-inference-partial-20261130.json`. The 45.072-second
  duration includes the fixed smoke timer and is not startup performance.
- Native seek, EOF, Appearance, translation-only Stop, audible synchronization
  and Windows/macOS native inference remain unverified. v0.2.4 untouched.

## CP44 — archive portability repairs, replacement CI pending

- Added O_BINARY where available to checked-descriptor source reads and
  exclusive archive writes. Windows text-mode descriptor translation must not
  change CRLF source bytes or the hashes covering those bytes.
- Fixtures now write explicit bytes. A CRLF regression checks both the exact
  archived bytes and their manifest hash; read/write flag tests retain
  O_NOFOLLOW where available and O_EXCL.
- Test-owned temporary roots are canonicalized to avoid the macOS
  /var-to-/private/var alias. A reproduced alias test confirms production still
  rejects symlinked output ancestors and accepts the canonical test path.
- Independent package gate: 64 tests PASS, no ResourceWarnings. Independent
  full local lint gate: 18 stages PASS in 57.23 seconds.
- These are locally verified repairs, not replacement Windows/macOS CI
  acceptance. Determinism means identical input bytes; differently normalized
  platform checkouts are not asserted to yield identical archives.

## CP45 — Windows/Linux replacement CI PASS; macOS host failure

- At `9e4ae0b`, application run
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46528876841
  passed Windows and Linux, including the new archive contracts.
- Apple Silicon failed earlier, in host-real-rust-tests: 140 tests ran with
  one failure in test_eof_then_back_seek_starts_a_fresh_job. Its fresh-cue
  assertion observed an empty cue list.
- The fail-closed runner did NOT reach the macOS source-archive stage.
  macOS archive acceptance therefore remains UNKNOWN, not FAIL or PASS on
  this revision. Overall three-platform application CI remains HOLD.
- Existing preservation AppDir/headless and native-disposable-build jobs
  passed. These package the older application and are not Portable Next
  installer or native inference acceptance evidence.
- EOF/back-seek publication timing and fixture assertions are being
  investigated separately from the native shell probe. No test was skipped
  and no deadline was increased to conceal this failure.

## CP46 — bounded native ASR/translation seek and Stop PASS

- Independent shipped shell gate: 112 tests PASS, no ResourceWarnings.
  Final predicate rejects a surviving original caption even if translated
  text clears; both overlays must clear together and both render again.
- Actual Linux QtWebEngine generated-fixture run passed with explicitly
  configured existing CPU ASR and offline English-to-Turkish translation.
  No inference defaults, downloads or installed application were changed.
- Original and translated captions appeared. All four initial identity
  fields matched ASR/translation/control in the same snapshot.
- Before Stop, the existing seek slider changed playback to 24 seconds
  (within the probe's one-second tolerance). Both old overlays cleared
  together, both rendered again and the changed identity matched the fresh
  ASR/translation/control snapshot. Manual pause was retained at acceptance.
- ASR Stop disabled both pipelines and cleared both overlays while retaining
  pause. Navigation/network denial and owned-host teardown also passed.
- Independent full local lint gate: 18 stages PASS in 57.18 seconds.
- Evidence: `evidence/qt-inference-seek-20261130.json`. The 45.257-second
  wall duration includes the fixed smoke timer, not a startup measurement.
- This supersedes CP43's seek HOLD only for this bounded Linux fixture gate.
  Native EOF, Appearance, translation-only Stop, audible synchronization and
  Windows/macOS native inference remain unverified. Snapshot identities and
  observed HTML media position do not prove complete Rust/media-clock sync.
- macOS application CI remains separately blocked by CP45's host EOF test;
  no Portable Next installer, binary package, merge or release was produced.

## CP47 — EOF/back-seek test publication race repaired

- At `01e586d`, run
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46531080826
  again passed Windows/Linux and failed the same Apple Silicon EOF/back-seek
  assertion. macOS archive contracts were not reached.
- The test previously treated a changed translation identity as completed
  work. The shipped controller records that identity before asynchronous
  translation publishes its cues; an empty intermediate snapshot is valid.
- Test-only repair waits for a new identity AND its published cues, rejects
  terminal translation errors and retains the existing eight-second bound.
  Published text and identity assertions remain required. Production
  controller, worker, supervisor and timing defaults are unchanged.
- Two regressions exercise the shipped controller with the existing gated
  worker fixture: identity-before-publication and terminal worker failure.
  Only the documented worker-command factory selects the fixture; controller
  behavior is not replaced.
- Independent verification: full local lint gate, 18 stages PASS in 57.52
  seconds. Five targeted runs of both regressions plus the real-Rust
  EOF/back-seek test passed: 15 test executions, no ResourceWarnings.
- Actual Apple Silicon acceptance still requires fresh CI. No local
  reproduction or passing test is substituted for that platform gate.

## CP48 — three-platform application CI restored (recorded 2026-12-01)

- Independently verified run metadata for
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46533042982:
  head `f1abc80f13198a46800c10b44ce2ec3f3bdacd42`, conclusion success.
- Windows x64, Linux x64 and Apple Silicon application contract jobs all
  passed, including the repaired EOF/back-seek test and source-archive stage.
  macOS archive-contract CI acceptance is now PASS, superseding CP45/CP47's
  not-reached status. Previous failures remain recorded above.
- The PR check watcher also completed successfully for preservation
  AppDir/headless, syntax/source guards and native-disposable-build jobs.
  Those builds remain distinct from Portable Next binary packaging.
- Native Linux inference/seek evidence remains the separately executed CP46
  gate; CI did not open native windows or run owner-selected model inference.
- This checkpoint records the tested code revision, not a claim that a later
  documentation-only commit has itself completed CI.
- Remaining gates: native EOF/Appearance/translation-only Stop, complete
  Rust/media-clock synchronization, startup/memory performance, Windows/macOS
  native inference and a real Portable Next dependency/package/installer.
  No installer, merge, installation or release; accepted v0.2.4 unchanged.

## CP49 — measured native baseline, no optimization claim (2026-12-01)

- Added optional one-shot numeric timing pipe events to the Qt spike and a
  separate Linux measurement companion. The default shell path emits nothing.
  Review caught seconds mislabeled as milliseconds; conversion and regression
  tests now require 2.5 seconds to emit 2500 milliseconds.
- Parent watchdog is separate from the child's fixed smoke timer. Sampling
  includes owned descendants across process sessions; start-time identity
  checks protect cleanup against PID reuse. Review corrected the process-group
  leader comparison before real measurements were accepted.
- Independent measurement gate: 60 tests PASS, no ResourceWarnings.
  Three actual generated-WAV, no-inference runs completed successfully with
  all four milestones, no watchdog and no truncated process tree.
- Media-ready from child main: 487.769–527.723 ms; parent receipt:
  509.896–551.584 ms. These are local repeated runs, not cold-cache results.
- Seven owned processes peaked at summed RSS 774836–776204 KiB.
  Optional complete-sample PSS peaked at 485412–486046 KiB, with 57/60/60
  complete samples and 2/3/3 unavailable reads. RSS/PSS peaks are independent
  instants, not a basis for subtraction or ratios.
- Evidence: `evidence/native-shell-performance-20261201.json`. Approximate
  12-second teardown still includes the fixed smoke timer, not startup work.
- No baseline comparison to v0.2.4, no inference-memory claim, no demonstrated
  Rust-port benefit and no speedup claimed. Native Appearance/translation-only
  Stop acceptance continues separately.

## CP50 — native Appearance and translation-only Stop PASS (2026-12-01)

- Independent shipped shell unit gate: 152 tests PASS, no ResourceWarnings.
  Final actual QtWebEngine run passed the original captions, translation,
  real seek, changed identity, manual pause and final ASR Stop gates.
- Appearance opened through existing controls. Both computed font sizes
  changed in preview and returned to their captured baseline on cancel,
  without processing Apply. Separate completed preview/cancel snapshots
  required all identities to match the post-seek identity and pause retained.
- Translation-only Stop kept ASR enabled and the original caption visible,
  disabled translation and cleared its overlay. The disabled translation
  identity correctly became null while ASR/control identities remained
  unchanged. Translation restarted once without restarting ASR and produced
  a translated overlay validated against its own completed snapshot.
- Final ASR Stop disabled both pipelines and cleared both overlays while
  preserving pause. Navigation/network denial and owned-host teardown passed.
- Independent full local lint gate: 18 stages PASS in 57.38 seconds.
  Measurement tests and real performance runs remain the separate CP49 gate.
- Evidence: `evidence/qt-appearance-translation-stop-20261201.json`.
  The 44.984-second duration includes the fixed smoke timer.
- Review rejected earlier false proof based on inline styles and stale
  identity flags; negative regressions now require computed styles, separate
  phase responses and the shipped null-identity Stop contract. The earlier
  process exit 0 was not treated as final acceptance.
- Native EOF recovery, complete Rust/media-clock synchronization, audible A/V
  synchronization and Windows/macOS native acceptance remain open. No
  accepted-release speedup, installer, merge, installation or release claim.

## CP51 — native instrumentation checkpoint CI PASS (2026-12-01)

- Independently verified run metadata for
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46550030236:
  head `7f882074dff629e66ef13ce1e17fc1e9cefb38ea`, conclusion success;
  Windows x64, Linux x64 and Apple Silicon application jobs all passed.
- All PR checks completed successfully, including preservation AppDir/headless
  and native-disposable-build jobs. Those remain older-application builds.
- CP49 performance measurements and CP50 native-window inference acceptance
  are separately executed Linux gates, not native windows or model inference
  in CI. The 60 measurement tests and 152 shell tests are not silently counted
  as application CI stages.
- Native EOF/recovery is the next bounded fixture gate. Complete clock
  synchronization, audible A/V sync, Windows/macOS native runtime and actual
  Portable Next installation/packaging remain open.

## CP52 — native EOF probe failures retained (2026-12-01)

- Added a near-end seek, actual HTML ended/controller EOF observation and
  planned back-seek recovery to the opt-in native probe. Native application
  host/worker behavior remains unchanged.
- Independent 165- and 167-test shell gates passed, but both actual native
  runs exited 5 with eof_identity_mismatch. Neither reached recovery.
  Their 44.907/44.765-second durations include the fixed smoke timer.
- First probe incorrectly expected the 24-second identity to survive a new
  near-end seek. The revised predicate then required translation identity even
  for the silent terminal window; this is under contract review because no
  new ASR cues may mean no translation job or identity exists.
- Published translated results must still match all four fields. Any permitted
  absent terminal translation identity must be restricted to cleared overlays,
  genuine controller/HTML EOF and a fresh matching ASR/control identity.
- Evidence: `evidence/qt-eof-attempts-20261201.json`. Owned-host cleanup
  passed both failures. Native EOF/recovery acceptance remains HOLD.
- Third independent shell gate: 172 tests PASS, but actual native run still
  exited 5 after 44.571 seconds. New diagnostics confirmed real HTML ended,
  a snapshot issued after end, controller EOF, matching ASR/control and both
  sections enabled. Translation identity was non-null and did not satisfy
  the current identity gate; recovery was correctly withheld.
- Source review found missing translation invalidation in the pump-boundary
  identity-change path and no invalidation when EOF adopts its own released
  generation. Production regressions and minimal host repair are now assigned;
  no acceptance predicate is relaxed to hide a stale published identity.

## CP53 — producer invalidation repaired; native EOF recovery PASS

- Two production defects were pinned with real-Rust fixture regressions:
  the pump-boundary identity-change path dropped ASR work without invalidating
  translation, and verified owned EOF release adopted the new generation
  while retaining the old translated snapshot.
- Minimal `portable/host/analysis.py` repair invalidates translation on those
  transitions, outside the analysis lock. Translation remains enabled; no
  translation-owned Rust ACK or manual-pause override was introduced.
- Independent full local lint gate: 18 stages PASS in 58.76 seconds, including
  the new host regressions. Independent shell gate: 173 tests PASS, no
  ResourceWarnings.
- Actual native Qt fixture now passes the complete prior seek/Appearance/
  translation-only Stop/restart sequence, near-end seek, genuine HTML end and
  controller EOF, followed by a paused seek back to 12 seconds.
- At EOF, fresh ASR/control identities match and the silent translation
  identity is null; neither old translated identity nor overlays survive.
  Recovery displays both captions with a new four-field identity matching
  ASR/translation/control, without restarting ASR. Final Stop disables both
  pipelines, clears overlays and preserves pause; owned-host cleanup passes.
- Evidence: `evidence/qt-eof-recovery-20261201.json`. The 44.687-second
  duration includes the fixed smoke timer. Earlier failed probes remain in
  CP52 and its evidence. This supersedes EOF/recovery HOLD only for this
  bounded Linux generated fixture.
- Complete Rust/media-clock synchronization, audible A/V synchronization and
  Windows/macOS native runtime remain separate open gates.

## CP54 — independent measurement audit findings (repair in progress)

- Step 5 Preview independently identified incomplete process-tree coverage
  when children metadata is unreadable or descendants are spawned by a
  non-main thread. Treat unreadable coverage as unknown, not an empty tree.
- Additional repairs are assigned for bounded per-thread discovery, explicit
  incomplete-coverage HOLD, real elapsed drain timing and final owned-tree
  sampling before watchdog cleanup.
- CP49 remains the recorded observation from its specific runs; it is not
  proof of complete coverage on every kernel/thread-spawn pattern. No new
  optimized-memory or speedup claim is based on those limitations.

## CP55 — Windows diagnostic-time crash; overall CI HOLD

- At `964c0b2`, application run
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46568088811
  passed Linux and Apple Silicon. Windows host-real-rust-tests exited
  3221225477 (0xC0000005) after 45.135 seconds, without a unittest assertion
  failure in the retained tail.
- The process emitted the suite-wide 45-second faulthandler diagnostic during
  an owned-worker reap; that test then printed ok and the next test began
  before process termination. This is not sufficient evidence of a host
  deadlock or a confirmed Python runtime bug.
- The diagnostic timer is currently armed once for the whole discovered suite,
  even though it is intended to identify hung tests. Per-test diagnostic
  scoping at the same 45-second bound is under review; no skipped tests or
  blind timeout increase is authorized.
- Preservation jobs passed; native EOF/recovery remains the separately
  verified CP53 Linux gate. Overall three-platform application CI is HOLD
  until the Windows result is repaired and rerun.

## CP56 — independent measurement repairs and corrected baseline PASS

- Step 5 Preview implemented bounded discovery across each owned process's
  thread children lists. Nemotron 550B independently reviewed the repair.
  Live unreadable metadata and process/thread caps now HOLD instead of
  silently counting only a partial tree. Report coverage fields have stable
  boolean/code types.
- Cleanup pins the root immediately, takes a final bounded sample and
  revalidates owned group leaders. Drain time uses actual monotonic elapsed.
  Descendants never observed before root/parent death remain an explicit
  limitation; no global scan, subreaper or owner-process signalling is added.
- Independent measurement gate: 73 tests PASS, no ResourceWarnings.
  Three actual generated-WAV/no-inference runs completed with all milestones,
  sampling_complete true, tree_status complete, no cap hit and no watchdog.
- Corrected discovery sees eight owned processes, not the original seven.
  CP49's lower seven-process memory totals are historical undercounts and
  superseded as the current complete-tree baseline.
- Child-main-to-media-ready: 454.458–468.971 ms; parent receipt:
  472.973–489.361 ms. Peak summed RSS: 840692–842876 KiB. Independent
  complete-sample PSS peaks: 509275–511085 KiB (55/56/56 complete samples,
  one unavailable read per run, no malformed reads).
- Evidence: `evidence/native-shell-audited-performance-20261201.json`.
  Independent full local lint gate: 18 stages PASS in 58.67 seconds.
  Neither timing variation nor corrected memory coverage is a speedup claim.
- Windows diagnostic repair still requires its independent review and fresh
  CI; this measurement gate is Linux-only and separate from native inference.

## CP57 — reviewed per-test diagnostic repair; Windows rerun required

- Nemotron 550B moved the unchanged 45-second faulthandler diagnostic from
  whole-suite lifetime to each unittest start/stop pair. Subtests do not
  re-arm; stop/failure/interruption cleanup cancels the timer.
- Independent coordinator verification: 13 `portable/test_check.py` tests
  PASS under the workflow's exact unittest discovery command. Six new cases
  cover timer order, failure/interruption, aggregate fake time, subtests,
  invalid roots and ResourceWarning detection.
- Step 5 Preview independently exercised stdlib setup/teardown/cleanup errors,
  SystemExit, KeyboardInterrupt, skips, expected failures and discovery
  errors: no lost result or observed timer leak. New tests are workflow-wired.
- The diagnostic still fires for an individual test reaching 45 seconds; no
  test skip or diagnostic-bound increase was introduced. Discovery/class
  setup before a test has no per-test timer, an explicit narrow limitation.
- Windows 0xC0000005 remains unexplained. Eliminating a spurious suite-wide
  dump is justified independently but does not prove that crash fixed.
  Fresh three-platform CI must establish the next checkpoint.

## CP58 — paired-review checkpoint three-platform CI PASS (2026-12-01)

- Independently verified application run metadata:
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46570285691,
  head `bfedaf0c88d15b3d3d1861776f6f3fd47ff2c06c`, conclusion success.
  Windows x64, Linux x64 and Apple Silicon jobs all passed.
- All PR checks completed successfully, including preservation AppDir/headless
  and native-disposable-build jobs. Those remain older-application builds,
  not Portable Next installers.
- The Windows crash did not recur in this replacement run; its original
  cause remains unproven. Per-test diagnostic scoping retains the same
  45-second bound and its workflow-wired regressions passed.
- Separately executed Linux gates remain: 173 native-shell unit tests;
  actual ASR/translation seek, Appearance, isolated Stop/restart and EOF
  recovery acceptance; 73 measurement tests plus the corrected eight-process
  baseline in CP56. None is silently represented as native-window CI.
- Nemotron 550B and Step 5 Preview paired implementation/independent reviews
  were coordinator-verified. No active implementation agents or CI watcher
  remain at this checkpoint.
- No performance speedup over v0.2.4 is claimed. Remaining gates include
  complete Rust/media-clock synchronization, audible A/V synchronization,
  Windows/macOS native runtime and actual Portable Next dependency/package/
  installer verification. No merge, installation or release; v0.2.4 unchanged.
- This records the tested code head; a later documentation-only commit is
  not itself asserted to have completed this CI run.

## CP59 — no-feature-loss inventory and explicit replacement HOLD

- Owner made preservation of existing features mandatory and authorized
  routine autonomous paired Step 5 Preview/Nemotron 550B work. This does not
  authorize production-data access, destructive operations, installation,
  merge or release. `PLAN.md` now states that missing/UNKNOWN features block
  replacement and performance is not permission to remove workflows.
- Added source-linked baseline inventory and independent candidate audit.
  Coordinator verified 59 unique legacy IDs and 44 literal SHA-qualified
  baseline references with zero unresolved literal paths.
- Review corrected invalid source prefixes, a private/incorrect worktree path,
  unsupported runtime-acceptance classifications, Node-test/browser conflation
  and a candidate-only row mixed into the baseline. The frozen variants remain
  source-only, not an installed-binary identity. Abbreviated document leads
  are not presented as independently resolved source anchors.
- Baseline classes: 48 documented claims, 10 source implementations, one
  UNKNOWN. There are no blanket accepted-runtime rows. Candidate comparison
  explicitly retains missing TV/radio/recording/EPG/playlists/tracks/full-file
  transcription/settings workflows instead of deleting them from scope.
- Corrected a stale UI footer that called offline translation unimplemented.
  It now says optional ASR/translation require explicitly configured workers;
  TV/Radio/native codecs remain honestly unimplemented. 69 DOM tests PASS.

## CP60 — executable feature-preservation structural guard PASS

- Added a strict 59-ID registry and fail-closed guard. Deleting a feature from
  the registry or baseline table, unknown keys/IDs/statuses, unsupported source
  refs, malformed evidence paths and absent public files fail structural checks.
- Read-only public reference lookups are bounded and permit only the pinned
  frozen/accepted commits. Registry reads are size-bounded, binary, checked for
  regular-file identity and confined before content reads; unsafe components
  are rejected. Invalid reports emit no arbitrary IDs or status strings.
- Review corrected a false-readiness path: unverified global claims are now
  blockers. The initial schema forbids self-attested verification, so changing
  status flags cannot authorize replacement; future verification needs a
  separately reviewed schema evolution.
- Independent guard unit gate: 28 tests PASS, no ResourceWarnings. Actual
  shipped CLI against repository refs: --check exits 0; --require-ready exits
  3, ready false, with 120 blockers. Candidate rows: 10 PARTIAL, 3 UNVERIFIED,
  46 MISSING, zero PRESERVED; all data-fixture declarations remain unverified.
- Added guard contracts and registry integrity to the fail-closed runner.
  Independent local lint gate: 20 stages PASS in 59.11 seconds. Its report
  explicitly says replacement readiness was not evaluated: structural CI
  success is not feature parity. CI fetches only the two pinned public refs
  needed by offline reference checks; model/installation behavior is unchanged.
- Evidence: `evidence/feature-preservation-guard-20261201.json`.
  Independent Step 5 review and fresh three-platform CI remain separate gates.
  No feature/data migration, hardware test, installation, merge or release.

## CP61 — preservation integrity three-platform CI PASS

- Independently verified run metadata for
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46581264268:
  head `6d7ff9e3530db68ebf078577fb5aaddb6b348ef8`, conclusion success;
  Windows, Linux and Apple Silicon application contract jobs passed.
- All preservation/source/native-disposable-build PR checks also passed.
  The new feature-registry integrity and guard contracts actually ran in
  application CI using the two pinned public Git source refs.
- --require-ready remains exit 3/HOLD with 120 blockers. This CI result proves
  neither complete feature preservation nor data migration or installation.
- The next bounded candidate gap is local media volume/mute controls, with
  separate UI implementation and native isolation verification. Existing
  keyboard assignments, caption/translation paths, pause ownership and source
  identity must not change. No baseline row is promoted to PRESERVED.

## CP62 — element-local audio controls and native isolation PASS

- Added accessible volume range and mute/unmute controls, backed only by the
  existing HTML media element. Initial values are read, never overwritten;
  mute preserves level, native volumechange synchronizes UI, and cleanup
  removes listeners. No bridge intent, model, persistence or new shortcut.
  Existing KeyM caption-options behavior remains unchanged.
- Coordinator implemented the actual UI after rejecting an unverifiable agent
  handoff; its claimed files/test counts were retracted and never accepted.
  Independent Step 5 review then identified missing disable-on-error/source
  replacement wiring; this was repaired and regression-tested.
- Host serves exactly the new runtime asset under its existing static allowlist;
  a real HTTP test verifies MIME/security headers and denies its test source.
  No arbitrary static directory or file access was enabled.
- Independent UI gate: 349 PASS, no failures/cancellations/skips. Shell gate:
  185 PASS, no ResourceWarnings. Duplicate inherited test execution in an
  earlier agent suite was removed; existing 173 cases remain, plus 12 audio
  cases. Tests require complete audio report wiring and reject stale identity,
  moving volume/slider baselines and missing restoration.
- First actual native audio run failed with audio_baseline_not_muted.
  Review found the probe had invented a muted baseline. It now captures either
  actual boolean, toggles it only while paused and restores it; no application
  default, autoplay policy, sandbox or gesture rules changed.
- Final actual Linux Qt run passed volume change, two mute clicks preserving
  the captured level, restoration, current matching identities, both pipelines
  enabled, captions visible and manual pause retained at each audio action.
  Prior seek/Appearance/translation Stop/restart and subsequent EOF/recovery/
  final ASR Stop gates also passed; owned-host teardown succeeded.
- Evidence: `evidence/native-media-audio-20261201.json`; final 45.293-second
  duration includes the fixed smoke timer. No audible-output/A/V-sync,
  Windows/macOS native runtime or persistent-setting migration claim.
- Transport remains PARTIAL. All 59 baseline IDs, zero PRESERVED declarations,
  false data-fixture/verification claims and replacement HOLD remain intact.

## CP63 — audio dependency included in source verification

- Added media-audio.js to the exact source allowlist and independent fixture
  inventory: 33 source files plus the embedded manifest, 34 archive members.
  A missing-audio-dependency regression fails before creating output.
- Independent archive gate: 65 tests PASS. Two actual private source archives
  were byte-identical; both verified, with exact audio-module bytes included.
  Hash/size are recorded in CP62's evidence; no archive was published.
- Independent full local lint gate: 21 stages PASS in 59.45 seconds.
  Separate native-window acceptance is not silently included in application CI.
- These are source-only artifacts, not runtime dependency bundles, complete
  corresponding-source delivery, installers or releases. Fresh three-platform
  CI remains the next verification gate.

## CP64 — audio checkpoint CI: Windows EOF test race, overall HOLD

- At `8473bff`, application run
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46587582933
  passed Linux and Apple Silicon. Windows host-real-rust-tests ran 145 tests
  in 38.550 seconds with one failure: EOF/back-seek test line 779 captured
  a transient null analysis identity.
- Source review found the preceding request-marker wait can match an earlier
  request already in the file; it does not prove a new near-EOF session has
  armed or published decoded EOF coverage.
- A test-only repair is assigned: keep the existing eight-second bound, await
  the fresh near-EOF session/control identity and EOF observation, then retain
  the full post-back-seek publication assertions. No assertion, feature,
  production behavior or timeout is removed to hide the failure.
- Preservation build/source jobs passed. The CP62 native Linux audio isolation
  result remains separately verified; overall cross-platform CI stays HOLD
  until the repaired test runs on Windows.

## CP65 — fresh EOF session wait repaired, replacement CI pending

- Replaced the EOF regression's historical-marker wait with a bounded live
  snapshot predicate: new non-null identity, all four fields equal the current
  control, decoded EOF flag and coverage past the near-end seek position.
  Transient null identity is pending, not immediate test failure.
- The test now deliberately uses the shipped `eof` fixture. Review confirmed
  `windows` always answers a full window and cannot satisfy an EOF predicate.
  This is protocol-fixture coverage, not an actual decoder/HTML-ended claim;
  real native EOF remains the separately verified CP62 gate.
- Deterministic helper regressions cover stale/null snapshots, wrong control,
  missing EOF, insufficient coverage and terminal errors. The test reuses the
  shipped u64 validator instead of a permissive Unicode digit check.
- Review caught and repaired an incorrect nested identity lookup and a
  wall-clock-fraction-dependent test stub before handoff acceptance.
- Independent full local lint gate: 21 stages PASS in 60.64 seconds.
  Five runs of five helper tests plus the real-Rust EOF/back-seek regression:
  30 executions PASS, no ResourceWarnings. Original post-back-seek fresh
  translation identity/text assertions remain required.
- Only test code changed; production host/UI/workers, eight-second wait bound
  and feature inventory statuses are unchanged. Windows acceptance still
  requires fresh CI; local repeated success is not a substitute.

## CP66 — audio/preservation checkpoint three-platform CI PASS

- Independently verified run metadata:
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46591199776,
  head `e5e0f00ca6b82a17df17a8cd74c46c41cf4e186a`, conclusion success.
  Windows x64, Linux x64 and Apple Silicon application jobs passed, including
  150 host tests, audio UI contracts and the feature-preservation guard.
- All preservation/source/native-disposable-build PR checks also passed.
  These builds remain distinct from a Portable Next installer.
- CP62 actual Linux native audio/ASR/translation/seek/Appearance/EOF recovery
  acceptance is a separate gate; no native windows or real models ran in CI.
- All 59 locked feature IDs remain required. Transport remains PARTIAL,
  no row is PRESERVED, no data-fixture declaration was promoted, and replacement
  readiness remains HOLD. Green CI never authorizes replacing the accepted app.
- No active implementation agents or CI watcher remain at this checkpoint.
  Working installation, settings, channels, models and recordings are untouched.
  Antennas were reported connected, but no new tuner/SDR service, scan or
  hardware acceptance was performed or inferred from that fact.
- Remaining work includes the other recorded feature gaps, fixture-backed
  data preservation, complete Rust/media-clock synchronization, audible A/V
  synchronization, Windows/macOS native runtime and actual dependency/package/
  installer verification. No merge, installation or release.
- This records the tested code head, not CI acceptance of a later
  documentation-only checkpoint commit.

## CP67 — all 59 listed features independently audited; replacement HOLD

- Owner requested autonomous paired Step 5 Preview/Nemotron 550B audit of all
  features while minimizing coordinator tokens. Two pairs inspected disjoint
  scopes: 15 media/caption, 15 ASR/translation/profile, 15 AI/radio/TV discovery
  and 14 recording/remote/install groups.
- All four reports were coordinator-validated: exact 59-ID coverage, zero
  duplicates, zero unresolved listed file references, matching schemas and
  no remaining status disagreement with the registry. Source audits are not
  runtime checks of missing features or proof of exhaustive legacy coverage.
- Review corrected misplaced runtime claims, an omitted bounded-measurement
  citation, ASR-auto versus translation-pair wording, and subworkflows wrongly
  described as absent from grouped IDs. No baseline IDs were changed.
- A substantive classification correction: explicit Faster-Whisper CUDA
  support exists in worker source. asr.backend.gpu is now UNVERIFIED rather
  than MISSING; no GPU execution, new dependency or model access occurred.
- Current candidate ledger: 10 PARTIAL, 45 MISSING, four UNVERIFIED, zero
  PRESERVED. All data-fixture declarations remain unverified. Actual readiness
  command exits 3/HOLD with 120 blockers; the accepted application is untouched.
- Independent local lint gate: 21 stages PASS in 60.68 seconds. Separate
  185 shell and 73 measurement contract tests passed earlier in this audit,
  without ResourceWarnings. No new native/hardware acceptance is inferred.
- One Nemotron HTTP 429 received one bounded same-model retry; all reports
  eventually arrived and were validated, never filled in by assumption.
- Report: `FEATURE-CHECK-REPORT.md`; per-feature artifacts:
  `evidence/feature-audit-20261201-part{1,2,3,4}.json`; aggregate:
  `evidence/feature-audit-summary-20261201.json`.
- No runtime implementation, installation, owner data, receiver service,
  model or recording was changed. Fresh CI remains separate from this local
  evidence; no replacement, merge or release is authorized.

## CP68 — audit checkpoint CI: Windows rejected-route connection error

- At `fc3a171`, application run
  https://github.com/Tihulu/tihulu-media-center/actions/runs/46616530013
  passed Linux and Apple Silicon. Windows host tests ran 150 cases in 40.284
  seconds with one error: test_unknown_api_paths_still_404 received
  ConnectionAbortedError/WinError 10053 while awaiting the POST
  /api/analysis/extra response. EOF regressions passed.
- This checkpoint changed audit metadata, not runtime behavior. The failure
  therefore exposes an existing intermittent transport/test issue, not proof
  that the audit changed HTTP semantics. Overall application CI is HOLD.
- Source review found unknown POST routes close after writing 404 without
  consuming a valid small request body. TCP close with unread bytes is a
  plausible cause, not yet a confirmed native Windows diagnosis.
- Nemotron 550B implementation and independent Step 5 review are assigned.
  Any drain must have strict framing/byte limits and a total deadline;
  unsupported or slow bodies must not create unbounded work.
- No retry is treated as 404, no test is skipped, and no assertion/deadline is
  weakened to conceal the error. Preservation build/source jobs passed.
- The 59-row audit and replacement HOLD remain valid; no installed
  application, owner data or receiver service was modified.

## CP69 — bounded unknown-route body discard locally verified

- Unknown authenticated POST routes now discard only a single ASCII,
  known-length body up to the existing 256-byte cap before returning 404.
  Any Transfer-Encoding, duplicate Content-Length, invalid/long length or
  unsupported body remains undrained; no malformed-input transport guarantee
  or general HTTP-hardening claim is made.
- Buffered read1 performs at most one raw read per iteration. A monotonic total
  deadline and remaining socket timeout bound the entire discard to at most
  the existing three seconds; the original timeout is restored in finally.
  Discarded bytes never reach command/analysis dispatch.
- Review rejected earlier tests that used a filling read, duplicated payloads,
  unrelated barrier connections or invalid Host headers bypassing the path.
  Final regressions use real HTTPMessage framing and one connection with a
  server-side drain barrier. The trickle test uses a smaller 0.25-second
  fixture budget and observes completion before its 64-byte body can arrive.
- Owned test servers shut down, close and join in order; unexpected handler
  errors fail tests instead of being silently masked.
- Independent full local lint gate: 21 stages PASS in 61.42 seconds.
  Three targeted runs of 17 HTTP/unknown-route tests passed: 51 executions,
  no ResourceWarnings. An initial coordinator invocation used unsupported
  root-level module names and failed import; it was corrected and not counted
  as application failure or a passing test.
- Evidence: `evidence/http-rejected-body-20261201.json`. Windows 10053 remains
  causally unproven; fresh Windows CI and final independent review are
  separate gates. Existing Host/Origin checks and valid API handlers are
  unchanged. GET/auth-rejected/oversized-body cases remain outside this repair.
- No feature test was removed, no timeout increased and no connection reset
  was treated as successful 404 for a valid small request. Replacement
  readiness remains HOLD; installed application and owner data untouched.
- Final independent Step 5 review verified the shipped read1/deadline/framing,
  same-connection barrier and ordered cleanup. It ran 27 server tests plus
  the real-Rust unknown-route regression successfully. A prose ambiguity about
  integer conversion was narrowed to long digit strings; small out-of-range
  lengths are safely converted then rejected. Platform CI is still required.

## CP70 — kullanıcıya açık taşıma (transport) Stop düğmesi; Qt doğrulaması PASS

- Eski Kaffeine `MediaWidget::stop()` sözleşmesi birebir taşındı: Stop tek
  işlemde hem oynatmayı durdurur hem de yapay zeka altyazı işini (ASR +
  çeviri) iptal eder; medya yükli kalır, element yalnızca duraklatılıp başa
  sarılır. Açık kullanıcı duraklama niyeti (`userPauseIntent`) ASIL önce
  yazılır, böylece Stop, sonradan gelen analiz bırakma olayına karşı korunur.
- `portable/ui/index.html` içinde `#stop-btn` (aria-label "Stop", başlangıçta
  disabled) play-pause ile forward arasına yerleştirildi; etkinleştirme yalnızca
  medya yüklüyken var (mevcut transport kapısı). `portable/ui/state.js` içine
  `setMediaStopped()` eklendi (paused true, currentTime 0, playback STOPPED,
  ended false; medya src/blobUrl korunur). `portable/ui/app.js` içinde
  `stopPlayback()`: userPauseIntent -> pause -> currentTime 0 ->
  setMediaStopped -> etkinse `analysis.stop()`. Elementin GECİKİKİLİ 'pause'
  olayının STOPPED durumu PAUSED'a çevirmemesi için `userStopping` bayrağı
  eklendi; gerçek 'play' olayı bu işlemi kapatır. Geri sarma ayrıksallığı
  köprü ve analize YALNIZCA mevcut seeking/seeked olaylarıyla ulaşır; yeni
  intent, sunucu, köprü veya Rust değişikliği yoktur.
- Qt spike'e GERÇEK bir transport-stop aşaması eklendi: ASR çalışırken mevcut
  `#stop-btn` tıklanır; duraklatma, başa sarılma, sınırlı durum metni
  'Stopped', her iki katmanın temizlenmesi, ASR etiketinin 'Start Captions'
  olması ve same-origin snapshot'un analysis disabled+idle demisi doğrulanır.
  Aşama tamamlanınca kullanıcı gibi oynatma sürdürülür ve ASR yeniden başlatılır
  ; tam native akış (seek, EOF kurtarma, Appearance, translation stop/restart,
  ses yalıtımı) bozulmadan tamamlanır. Yeni rapor anahtarları ve yedi kısa hata
  kodu eklendi; inference kapısı bu sözleşmeyi şart koşar.
- Birim testleri: `portable/ui` 352 test PASS (349 taban + 3 yeni: HTML
  sözleşmesi yorum-soyulmuş biçimde ve yerleşim sırasıyla, app.js bağlama
  sıralamaları, state `setMediaStopped` davranışı); `portable/shell`
  195 test PASS (185 taban + 10 yeni transport-stop senaryosu/olumsuz
  senaryolar). Hiçbir mevcut iddia zayıflatılmadı, deadline artırılmadı,
  test atlanmadı. `portable/acceptance` taki `test_measure_shell` PSS testi
  tam suite koşusunda bir kez zamanlama kaynaklı başarısız oldu, tek başına
  PASS; kapsam dışıdır ve raporlanır.
- GERÇEK Qt kanıtı: mevcut Linux Qt fixture (36 s, operatörün inference
  ayarı ve repo'daki mevcut bridge ikilisi; sanal ekran yalnızca sabit
  1280x800 pencerenin sığdığı alanı sağladı) üzerinde `--smoke
  --smoke-inference` çalıştı ve exit 0 döndü: `evidence/
  transport-stop-20261202.json`. Tüm transport-stop gerçekleri true, tüm
  mevcut native aşamalar bozulmadan true, inference_error null. Yapay zeka
  modeli indirilmedi, kurulum yapılmadı, donanım çalıştırılmadı; yerel kabul
  ve yayın HOLD kalmaya devam eder.
- Kapsam dışı not: eş zamanlı çalışan oturum `portable/analysis/worker.py`
  içinde büyük bir değişiklik bıraktı (299 satır); bu dosya bu görevin kapsamı
  dışındadır, dokunulmadı ve koordinatöre bildirildi.

## CP71 — tam dosya altyazı ön geçişi (asr.fullfile) sunucu/worker tarafı; kullanıcı arayüzü ve gerçek çıkarım bekliyor

- Eski Kaffeine sözleşmesi kaynak 7821769'da: `patch_upstream.py:129-145` —
  yerel dosyada KULLANICI istemeli tam dosya ön geçişi; tam SRT oluşmadan
  oynatma başlamaz, tamamlanınca aynı `MediaWidget` SRT ile açar.
  `native_media_panel.h:428` yerel dosyada `--file` modlu çevrimdışı altyazıyı
  doğrular. Aday daha önce YALNIZCA pencere modu (20 s dekod + sınırlı yeniden
  deneme) vardı.
- Uygulandı: `portable/analysis/worker.py` `--full --filepath --identity` modu
  (açık kullanıcı tetiklemesi; CUDA `bad_device` ile reddedilir; aynı açık CPU
  backend'leri; 20 s akış parçaları; `MAX_FULL_CHUNKS` aşımı `too_long`; sabit
  şema; SIGTERM sahip iptali, ffmpeg/whisper çocuklarını hasat eder) ve
  `portable/host/analysis.py` `FullFilePass` + `start_fullfile` /
  `stop_fullfile` / `fullfile_snapshot` (parça başına doğrulama, dört alanlı
  tazelik reddi, kesintisiz 4096 sınırlı cue, iptal her zaman hasat).
  `portable/host/server.py`: `fullfile_start`/`fullfile_stop` (POST, sıkı gövde,
  yinelenen Content-Length reddedilir) ve same-origin `GET
  /api/analysis/fullfile`; bilinmeyen rotalar 404, drain korumaları değişmedi.
- Testler gerçek alt süreçlerle koştu: analysis 136/136 (104 taban + 32), host
  175/175 (156 taban + 19), session 48, check 14. Mevcut pencere modu DAVRANIŞ
  olarak aynı kaldı (`test_windowed_command_is_byte_identical` ile korunur).
- Bağımsız inceleme (Step 5 Preview eşi) kabul etti: sıra garantileri, sınırlar,
  iptal-hasat, tazelik reddi ve sunucu sözleşmeleri doğrulandı; "i" maddesi
  eşzamanlı CP70 doküman değişikliklerini kapsam dışı saymıştır — bu bir kapsam
  ihlali değil, koordinatör ayırmasıdır.
- Koordinatör kapıları: 21 aşamalı yerel lint PASS 63.42 s; koruma guard `--check`
  exit 0 ve `--require-ready` exit 3 (HOLD, 120 engel). Kayıt defterindeki
  `asr.fullfile` satırı düzeltildi: uygulama VAR ama arayüz tetiği, gerçek çıkarım
  ve veri fixture kanıtı yok; durum MISSING kalır, blocker sayısı değişmez.
- SINIRLAR: gerçek model çıkarımı yalnızca test-fixture modunda doğrulandı; CPU
  gerçek Qt/evinference kanıtı UI bağlanınca ayrıca üretilecek. Tam dosya modu
  yalnızca açık kullanıcı eylemiyle çalışır; otomatik tetik yoktur, model indirilmez,
  donanım çalıştırılmaz. Kurulum/merge/release HOLD.

## CP72 — tam dosya altyazı ön geçişi (asr.fullfile) kullanıcı arayüzü + gerçek CPU Qt kanıtı

- Eski Kaffeine sözleşmesi kaynak 7821769'da: `patch_upstream.py:129-145` — yerel
  dosyada KULLANICI istemeli tam dosya ön geçişi; tam SRT oluşmadan oynatma
  başlamaz, tamamlanınca aynı `MediaWidget` SRT ile açar.
  `acceptance_fixes.py:126-176` aynı sırayı merkezi medya olaylarıyla doğrular
  (stopRequested/sourceOpened/fileOpenRequested/subtitleOpened). CP71'in konduğu
  sunucu/worker tarafı (`--full` worker modu, `FullFilePass`, `fullfile_start` /
  `fullfile_stop` / `GET /api/analysis/fullfile`) salt okunur referans olarak
  kullanıldı; hiçbir dosyası değiştirilmedi.
- UI (yalnızca atanan kapsam): `portable/ui/index.html` içine `#fullfile-btn` ve
  `#fullfile-status` eklendi (başlangıçta hidden+disabled; yerel yapılandırılmış
  medya VE ayrı uç nokta olmadan görünmez — mevcut asr-btn kapı kalıbı).
  `portable/ui/analysis-client.js` ayrı rota (`/api/analysis/fullfile`), ayrı
  komutlar (`fullfile_start`/`fullfile_stop`), ayrı katı sözlük doğrulayıcısı
  (4096 sınırlı kuyruk, kanonik u64 kimlik, i64 ms alanları, ters/boş aralık reddi)
  ve DONMUŞ pencere modu sözleşmesine dokunulmadan ayrı bir sınırlı yoklama döngüsü
  (tek istek, 250-500 ms, terminalde durur, yıkımda keser). `portable/ui/app.js`:
  `toggleFullFile()` yalnızca açık tıklama ile `fullfileStart()` çağırır (yapılandırılmış
  medya kapısı aynı); çalışırken aynı kontrol Cancel olur ve `fullfileStop()` yoklamayı
  ÖNCE durdurup uçuştaki isteği keser; transport Stop çalışan geçişi de iptal eder
  (eski "Stop tüm AI işini iptal eder" sözleşmesi); kaynak değişikliği turumu
  geçersiz kılar (tarayıcı blob'u asla tam dosya kaynağı değil); tamamlanmış kuyruk
  YALNIZCA durumu ready iken ve yapılandırılmış medyada mevcut saf `activeCueText`
  adaptörüyle altyazı katmanına akar. Otomatik tetik YOK: keşif ve yoklama hiçbir
  komut POST etmez.
- Qt spike: `portable/shell/qt_spike.py` içine açık `--smoke-fullfile` bayrağı
  (`--smoke-inference` şart) ve medya probe'u ile native aşama arasında SABİT bir ön
  geçiş aşaması eklendi: (1) herhangi bir tıklama öncesi ayrı anlık görüntünün hiç
  geçiş olmadığını doğrular (no_auto); (2) var olan `#stop-btn` ile transport Stop'u
  geçişyi iptal+hasat eder (paused, başa sarılmış, durum 'Stopped', kontrol yeniden
  sunulmuş); (3) açık yeniden başlatma; (4) GERÇEK CPU geçişinin ready+eof+kanonik
  dört alanlı kimlik+tam kapsama (uyç sonu >= duration-2 s)+kesintisiz gerçek zaman
  etiketleriyle tamamlanması; (5) SONRA oynatmanın gerçekten başlatılması. Gerçekler
  TEK iç içe rapor nesnesinde (`fullfile`) taşınır; düz REPORT_KEYS ve başarı kapısı
  donmuş kalır, var olan 195 unittest testi DOKUNULMADI ve yeşil. Pencere bütçesi
  yalnızca açık istekte 12+320+45 s olarak toplanır; sayfa içi son tarih her adım
  sınırının toplamıdır (310 s), yani en kötü durum yürüyüşü bile kesilemez.
- Testler: `portable/ui` 385 test PASS (352 taban + 19 yeni fullfile-client +
  14 yeni fullfile-wiring; gerçek durumlu mock host, sahte saat, sınırlı iptal,
  otomatik tetik yokluğu, sıra). `portable/shell` 195 test PASS (mevcut takım,
  değişiklik yok) + yeni `portable/shell/pytest_qt_spike.py` 27 test PASS (unittest
  ve pytest ile aynı sonuç): faz sırası, iç içe sözleşme, kapı, argv ve FIXED
  FULLFILE_PROBE'un sahte DOM'da başlatılarak GERÇEKÇEN çalıştırılması (tam koşu,
  otomatik tetik ihlali, yok sayılan iptal, hasatsız kontrol, sticky durum, gizli
  kapalı/devre dışı kontrol, reddedilen başlatma, zaman aşımı, boş/kısa kuyruk,
  sırasız zaman etiketleri, kanonik olmayan kimlik, engellenen oynatma, yalnızca
  Boolean/sayaç/kod raporu). 21 aşamalı yerel lint PASS 63.58 s; koruma guard
  `--check` exit 0 ve `--require-ready` exit 3 (HOLD).
- GERÇEK Qt kanıtı: mevcut Linux Qt fixture (36 s, operatörün inference ayarı ve
  repo'daki mevcut bridge ikilisi; Xvfb 1600x1000; o an üretilen fixture) üzerinde
  `--smoke --smoke-inference --smoke-fullfile` çalıştı ve exit 0 döndü:
  `evidence/fullfile-prepass-20261202.json`. Tüm ön geçiş gerçekleri true
  (no_auto, clicked, analysis_seen, transport_stop_clicked, cancelled, reaped,
  stopped_at_origin, restarted, ready, cpu_real, cues_full, cue_count=3,
  timestamps_monotonic, playback_enabled, error null); mevcut native aşamalar
  bozulmadan true; `closed_owned_host` true; navigation/network reddi proven.
- Kayıt defteri: `asr.fullfile` satırı üretilen kanıtla güncellendi (PARTIAL,
  kanıt yolları eklendi). KOORDINATÖR DÜZELTMESİ: uygulayıcı oturum aynı
  satırda `data_fixture_verified` alanını da true yapmıştı; bu, veri geçişi
  fixture'ı doğrulanmadan bildirimi çeviren politika dışı bir değişiklikti ve
  koordinatör tarafından false'a geri alındı. Hiçbir veri fixture'ı bu turda
  doğrulanmadı; blocker sayısı 120 olarak korunur ve `--require-ready` exit 3
  (HOLD) devam eder. MISSING'den PARTIAL'e geçiş HOLD'u kaldırmaz.
- SINIRLAR: gerçek model çıkarımı yalnızca test-fixture modunda doğrulandı; tam dosya
  modu yalnızca açık kullanıcı eylemiyle çalışır, otomatik tetik yoktur. `#fullfile-status`
  için ayrı CSS kuralı eklenmedi (mevcut `.status-item` miras alır; styles.css kapsam
  dışı). SRT dışa aktarımı/dosyaya yazma bu aşamada yapılmaz (altyazı katmanı ve
  kuyruk yeterli). Model indirilmedi, kurulum yapılmadı, donanım çalıştırılmadı,
  loopback dışı trafik yok. Kurulum/merge/release HOLD.

## CP73 — full-file UI lifecycle corrections; local contract gates pass

- Follow-up to CP72: transport Stop clears completed full-file cues immediately
  without hiding the configured-media capability or waiting for the host POST.
  Current-intent host, network and timeout failures remain visible; clearing
  local state is not evidence that the worker was reaped.
- Error responses are checked before the success schema; published errors use
  finite safe codes. Request ownership rejects obsolete success/error results,
  and source invalidation clears local full-file state.
- Review rejected arbitrary `invalid_` error pass-through, invisible errors in
  IDLE state, premature asynchronous assertions, and a later attempt to hide
  Stop timeouts to make tests pass. Coordinator restored visible timeout errors
  and a deferred-POST test proving immediate cleanup followed by error display.
- Coordinator verification: 50 targeted client/wiring tests and all 402 UI tests
  passed with zero failures, cancellations or skips and normal process exit.
  The 21-stage lint gate passed in 63.11 seconds.
- Two earlier owned Node test runners were still alive after more than twenty
  minutes. Coordinator sent SIGTERM only after confirming exact PID, command
  and working directory. They were not reported as naturally completed tests.
- No new Qt/native inference or hardware acceptance is claimed. The prior
  configured-media render gate remains; no four-field bridge-identity extension
  is claimed. No registry status or data-fixture declaration changed.
- Evidence: `evidence/fullfile-lifecycle-20261202.json`. Final independent review
  and CI remain separate gates; replacement, installation, merge and release HOLD.
- Final Step 5 review accepted the frozen lifecycle patch and independently
  reproduced 36 client plus 14 wiring tests, exit zero. Its minor note about
  stop-intent retirement was checked against source: both fullfileDiscover
  and fullfileInvalidate already call `_retireStopIntent()`. No additional
  change or unproven runtime claim was inferred from that note.

## CP74 — görünür oynatma kuyruğu (playback.playlist) WIP tamamlandı; 6 denetim bulgusu düzeltildi

- KAPSAM: yalnızca `portable/ui/{index.html, state.js, app.js, playlist.test.js}` + bu üç belge
  (CHECKPOINTS CP74, evidence JSON, feature-preservation.json satırı).
  KOORDİNATÖR DÜZELTMESİ: bağımsız inceleme, bu bölümün "index.html DEĞİŞMEDİ" iddiasının
  yanlış olduğunu buldu — dosya aslında +15 satır (görünür kuyruk paneli) değişiyor. Ayrıca
  panel için styles.css kuralı yoktu; koordinatör `.playlist-panel/.playlist-item` stillerini
  ekledi (ayrı stil değişikliği, kod sözleşmesi değişmedi).
  git commit/push yok, merge/kurulum/donanim yok, loopback dışı trafik yok, alt ajan yok.
- TIKANMIŞ UYGULAYICI: WIP (321 satır) tıkanmıştı; yazar boşta kanıtı alındı (stat mtime,
  5 s pencerede dört dosya da kararlı → boşta). DİKKAT kaydı: `playlist.test.js` bu oturum
  sırasında dışarıdan yeniden yazıldı (mtime 1796218291 → 1796219060, boyut arttı); yeni
  sözleşme olduğu gibi benimsendi ve implementasyon ona hizalandı. Oturum sonunda ikinci boşta
  kontrolü 6 s boyunca kararlı geçti.
- TEST SAYIMLARI (browser-less sözleşme/durum testleri, yalnızca node:test + node:assert):
  taban `node --test *.test.js` = 432 test / 430 geçti / 2 başarısız / 0 iptal / 0 atlama;
  final = 438 test / 438 geçti / 0 başarısız / 0 iptal / 0 atlama (6 yeni denetim testi).
  `node --check` state.js, app.js ve playlist.test.js için AYRI AYRI çalıştırıldı: OK.
  İki önceden var olan node ExperimentalWarning satırı (MockTimers API, diğer suitler):
  korundu; ResourceWarning yok, süreç normal çıkışta.
- DÜZELTİLEN 2 BAŞARISIZ TEST: (1) "the shipped state module has no autoplay queue path" —
  `loadMediaInternal` imzası ayrıştırılmadan yazıldı (`options` + `const autoplay = ...`),
  böylece süslü parantez bloğu donmuş üçlüyü (`autoplay ? PLAYING : PAUSED`, `paused: !autoplay`)
  taşıyor; `loadMediaPaused` `{ autoplay: false }` geçiriyor. (2) "Open File APPENDS to the queue" —
  Open File tek paylaşılan duraklatılmış yükleyici `loadFileIntoPlayerPaused` üzerinden yükleniyor
  ve kuyruk seçimini TAŞIMIYOR.
- DENETİM BULGULARI (6/6 kapatıldı): (a) loadPlaylistEntry yeniden-giriş/src-token koruması:
  `sourceLoadToken` kuşağı; supersede edilen yüklemeler await sınırında geri dönüp elemanı,
  durumu veya bridge oturumunu dokunmuyor. (b) "PLAYING iddiası": yapılandırılmış medya artık
  yeni `setExternalMediaSourcePaused` ile PAUSED/paused=true yükleniyor; miraslı
  `setExternalMediaSource` PLAYING iddiasını YALNIZCA donmuş state.test.js sözleşmesi için
  korur ve app.js onu artık içe aktarmıyor. (c) Open File kuyruk current'unu taşımıyor.
  (d) Yapılandırılmış medya açılışı eski kuyruğu (`playlistFiles` + `clearPlaylist`) siliyor.
  (e) media.ended her yeni yüklemede sıfırlanıyor (iki yol için testle kanıtlandı).
  (f) userStopping yüklemede sıfırlanıyor (onVideoPlay'daki gerçek oynatma sıfırlaması korunuyor).
- OTOMATİK OYNATMA YOK: hiçbir yol `play()` çağrısı eklemiyor; `videoPlayer.play()` tek çağrı
  noktası (açık kullanıcı eylemi olan transport düğmesi) — sevkıyat guard'ı bu durumu doğruluyor.
- KAYIT: `playback.playlist` satırı MISSING → PARTIAL (kanıt:
  `evidence/playlist-queue-20261202.json`). Veri fixture doğrulanmadı; blocker sayısı,
  kayıt defteri diğer satırları ve HOLD korunuyor. Kalan boşluklar: kalıcı kuyruk dosyası/dizin,
  sürükle-yeniden-sıralama, karışık/tekrar modları, Qt penceresinde kuyruk kabulü yok.
- Son bağımsız inceleme ve CI ayrı kapılar; kurulum/merge/release HOLD devam ediyor.

## CP75 — caption-track selector + sahip dosya altyazısı (subtitles.track.select) WIP → PARTIAL

- KAPSAM: yalnızca `portable/ui/{index.html, app.js, state.js, dom-contract.test.js,
  external-subtitle.test.js}` + bu üç belge (CHECKPOINTS CP75, evidence JSON,
  feature-preservation.json satırı). media-audio.js, styles.css, bridge/host/installer,
  server/bridge/host/rust kodu, registry diğer satırları DEĞİŞMEDİ.
  Donmuş referans: 7821769 `acceptance_fixes.py:126-141` (play(url, subtitleUrl),
  subtitleOpened, backend->setExternalSubtitle) ve mediawidget subtitleBox
  (acceptance_fixes.py:231: count>1 ve currentIndex==0 ise SON parça seçilir —
  "bizim" üretilen SRT önce, yayıncı parçaları seçilebilir kalır).
- BROWSER SINIRI: tarayıcı blob'u ASLA analiz kaynağı değildir; donmuş subtitleOpened
  backend rotasının browser karşılığı yoktur. Bu yüzden sahibin kendi .srt/.vtt dosyası
  yerel FileReader ile okunur, SINIRLI cue'lara ayrıştırılır ve arayüzün kendi overlay'i
  çizer. İndirme, fetch, WebSocket, postMessage, XMLHttpRequest YOK.
- UYGULAMA: (1) mevcut `#caption-track` select'i ARTIK etkin — gerçek parçalar video
  elemanının textTracks API'sinden okunur (addtrack/removetrack dinlenir), parça yoksa
  devre dışı "No captions available" fallback; seçim kuralı donmuş eşleşme: hayatta kalan
  seçim korunur, yoksa SON parça seçilir. (2) `#caption-file-btn` → gizli File input
  (.srt/.vtt) → sınır kontrolü (4 MiB) → readAsText → ayrıştırma → kayıt+seçim; status
  mesajı. Sınırlar: 4 MiB dosya, 4096 cue, cue başına 4000 karakter; hatalı zaman
  etiketi/ters aralık sadece o cue'yu düşürür, geçersiz dosya parça üretmez. (3)
  AYRICA dış overlay (`#external-subtitle-overlay`): üretilen ASR/çeviri overlay'leri
  BYTE AYNI ve bu parçayı hiç okumaz; dış cue'lar yalnızca yüklenmiş kaynak + caption
  anahtarı + etkin FILE parçası ile çizilir. (4) STALE-SELECT: iki kaynak yükleyici
  (loadMediaInternal, setExternalMediaSourceInternal) parça listesi ve seçimi sıfırlar;
  ayrıca okuma sırasında kaynak değişirse (sourceLoadToken) okuma terkedilir.
- OTOMATİK OYNATMA YOK: subtitle yolu `play()` çağırmaz (guard testi); tek play() çağrı
  noktası transport düğmesi kalıyor.
- TEST SAYIMLARI (browser-less, yalnızca node:test + node:assert): taban
  `node --test *.test.js` = 438/438; final = 464 test / 464 geçti / 0 başarısız /
  0 iptal / 0 atlama / 0 todo (26 yeni test, 3 suite). `node --check` state.js, app.js,
  media-audio.js, external-subtitle.test.js, dom-contract.test.js, state.test.js,
  playlist.test.js, analysis-adapter.js, analysis-client.js, bridge-client.js için
  AYRI AYRI çalıştırıldı: hepsi OK. ResourceWarning yok, süreç normal çıkışta.
- DOM-CONTRACT GÜNCELLEMESİ: eski "captionTrack ALWAYS disabled" iddiası (artık obsolete)
  gönderilen ifadeyle değiştirildi: `!hasMedia || hasError || tracks.length === 0`;
  yeni id'ler "HTML and JS use same element IDs" listesine eklendi.
- UÇTAN UCA Duman (repo dışı scratch, /tmp/opencode/subtitle-wiring-smoke.mjs): GÖNDERİLEN
  app.js bir sahte DOM üzerinde sürüldü (dosya aç → loadedmetadata → element textTracks →
  .srt seç → çizim → ikinci kaynak). SONUÇ: SMOKE OK. Bu duman gerçek bir hatayı yakaladı:
  handleSubtitleFileSelect ilk yazımda `source:'file'` göndermiyordu ve gönderilen registry
  reddediyordu; düzeltildi ve wiring koruma testiyle kilitlendi (statik regex testleri bunu
  görmemişti).
- KAYIT: `subtitles.track.select` satırı MISSING → PARTIAL (kanıt:
  `evidence/subtitle-track-select-20261202.json`). Koruma guard'ı `--check` ile ok:true;
  aday PARTIAL 12→13, MISSING 43→42; data fixture doğrulanmadı, blocker sayısı ve HOLD
  korunuyor. Kalan boşluklar: yayıncı PAT/PMT PID ve Teletext sayfa seçimi (donmuş özelliğin
  yarısı hâlâ MISSING), Qt/native kabulü yok, çok parçalı dosyada parça bazlı açma/kapama yok.
- Son bağımsız inceleme ve CI ayrı kapılar; kurulum/merge/release HOLD devam ediyor.

## CP76 — subtitles.srt.export: açık sahip eylemi, bellekte SRT, tarayıcı indirmesi, 2026-12-02

- KAPSAM: yalnızca `portable/ui/{state.js,app.js,index.html,*.test.js}` + bu checkpoint + kanıt JSON'su.
  Başka doküman, sunucu/köprü/Rust/Qt/kayıt defteri dosyası YOK; git commit/push YOK.
- DONMUŞ REFERANS: `captions_overlay.py` "Save SRT as…" → sahibin seçtiği QFileDialog hedefi,
  "SRT only" = .srt baytları; dışa aktarma, cue'lar VAR olduğunda açılır. Tarayıcı bir yerel
  dosyanın yanına sidecar yazamaz; bu yüzden aynı belge şekli BELLEKTE üretilir ve tarayıcının
  kendi indirmesine verilir (nesne URL'si + anchor download) — konumu SAHİP seçer.
- UYGULAMA: (1) `#export-srt-btn` + `#export-srt-status`: açık tek eylem, başlangıçta hidden+disabled;
  yalnızca yapılandırılmış medya VE tam dosya ön geçişi `ready` olduğunda görünür, cue kuyruğu
  boşsa devre dışı (bayat durum notu geçiş bitince silinir). (2) `buildSrtExport()`: YALNIZCA
  gönderilmiş tam dosya cue'larından (i64 metin ms kabul edilir), bellekte 1..N numaralandırma,
  `HH:MM:SS,ms` zamanları; boş satırlar birleştirilir, gömülü `-->` kaçırılır — cue metni blok
  yapısı asla taklit edemez; hatalı/ters/boş metin cue'ları düşürülür, hiçbir cue uydurulmaz.
  (3) `handleExportSrt()`: Blob → createObjectURL → `download='tihulu-subtitles.srt'` → click →
  finally'de revokeObjectURL; YOL YAZILMAZ, sidecar YOK, otokayıt YOK, fetch/autoplay YOK;
  hazır değilse/boşsa asla dışa aktarmaz. Sınır: serileştirici kendi sınırını eklemez — kuyruk
  istemcide (MAX_FULLFILE_CUES=4096) zaten sınırlıdır; 5000 cue'lu gerçek test yalnızca
  serileştiricinin kendi sınır beklentisi olmadan çalıştığını gösterir, kuyruk sınırını
  doğrulayan ayrı sözleşme testidir.
- TEST SAYIMLARI (browser-less): taban `node --test *.test.js` = 464/464; final = 484 test /
  94 suite / 484 geçti / 0 başarısız / 0 iptal / 0 atlama / 0 todo (20 yeni test, 4 suite,
  süre ~0.38 sn). `node --check` state.js, app.js, srt-export.test.js, dom-contract.test.js için
  AYRI AYRI çalıştırıldı: hepsi OK. ResourceWarning yok, süreç normal çıkışta.
- YENİ SINIR TESTLERİNİN YAKALADIĞI HATALAR: milisaniye alanı 2 haneli sıfır dolgusuyla
  yazılıyordu (',00') — tam metin ve round-trip testleri yakaladı, düzeltildi; app.js içinde
  `buildSrtExport` import'u eksikti — wiring koruması yakaladı, düzeltildi.
- EŞZAMANLI DÜZENLEME UYARISI: bu oturum sırasında paralel bir yazıcı AYNI iş akışındaki
  `portable/ui/state.js` ve `portable/ui/index.html` dosyalarına alternatif bir iskele
  (`srt-export-btn`/`srt-copy-btn`) yazdı; o yazıcı kendi işini geri aldı. Final ağaç TEK
  uygulama (`export-srt-btn`) + testler içeriyor; çakışma silinerek değil, burada açıklanarak
  çözüldü. Sahibi onaylamadan başka hiçbir tarafın işi silinmedi.
- DOM-CONTRACT: yeni id'ler "HTML and JS use same element IDs" listesine eklendi.
- UÇTAN UCA Duman: YOK (tarayıcı indirme kabulü, Qt/native kabulü bekleniyor).
- Son bağımsız inceleme ve CI ayrı kapılar; kurulum/merge/release HOLD devam ediyor.

## CP77 — ses parçası seçici (media.audio.track) MISSING → PARTIAL

- KAPSAM: yalnızca `portable/ui/{index.html,app.js,state.js,dom-contract.test.js,
  audio-track.test.js}` + bu checkpoint + kanıt JSON'su + kayıt defterinin TEK
  `media.audio.track` satırı. media-audio.js (CP62 volume/mute), styles.css,
  bridge/host/Rust/Qt, sunucu/köprü/kayıt defterinin diğer satırları DEĞİŞMEDİ;
  git commit/push YOK.
- DONMUŞ REFERANS: `captions_overlay.py:1593-1608` "Whisper source audio channel"
  QComboBox (Otomatik + yayıncı ses PID'leri), `subtitle_tracks.py`
  BroadcastAudioTrack tanımlayıcıları ve `track_preferences.py` (yalnızca açık
  etiketli, tek anlamlı parça seçilir; belirsizlik elle bırakılır). Tarayıcının
  PAT/PMT rotası yok; bu yüzden gerçek parça listesi video elemanının GÖNDERİLEN
  `audioTracks` API'sinden okunur.
- UYGULAMA: (1) `#audio-track` select'i `hidden disabled` başlar; ancak eleman
  GERÇEK `audioTracks` API'sini sunar VE yüklenmiş kaynak gerçek parçalar
  yayınlıyorsa görünür — API yok/parça yok = gizli (dürüst boş durum).
  (2) Seçim gönderilen API ile parçayı `enabled` yapar, LİSTEDİKİ DİĞER
  parçaları devre dışı bırakır; reddeden setter yakalanır, arayüz olmayan
  değişikliği iddia etmez. (3) Tek parçalı kaynak OK: parça listede durur ama
  seçici DEVRE DIŞI (seçilecek bir şey yok; elemanın kendi etkin parçası
  çalmaya devam eder). (4) STALE-SELECT: üç kaynak yükleyici (loadMediaInternal,
  setExternalMediaSourceInternal, unloadMedia) parça listesi ve seçimi sıfırlar;
  liste her zaman GÜNCEL elemandan okunur — oturum/önceki kaynak sızıntısı yok.
  (5) CP62 volume/mute korunur: media-audio.js değişmedi, yeni seçici volume,
  muted, playbackRate yazmaz (test + duman doğruladı).
- SEÇİM KURALI: yayın korunan seçimi, yoksa ELEMANIN kendi varsayılanı olan İLK
  parçayı seçer; boş liste hiçbir şey seçmez; tanınmayan id (bayal bir seçenek)
  hiçbir şey seçmez. Sınırlar: MAX_AUDIO_TRACKS=32 parça, etiket 200 karakter,
  dil 32 karakter; hatalı girdi düşürülür, uydurma parça YOK.
- TEST SAYIMLARI (browser-less, yalnızca node:test + node:assert): taban
  `node --test *.test.js` = 484/484; final = 508 test / 97 suite / 508 geçti /
  0 başarısız / 0 iptal / 0 atlama / 0 todo (24 yeni test, 3 suite). `node --check`
  state.js, app.js, media-audio.js, audio-track.test.js, dom-contract.test.js
  için AYRI AYRI çalıştırıldı: hepsi OK. ResourceWarning yok; iki
  ExperimentalWarning (MockTimers) önceden var olan fullfile testlerindendir.
- UÇTAN UCA Duman (repo dışı scratch, /tmp/opencode/audio-track-smoke.mjs):
  GÖNDERİLEN app.js sahte DOM üzerinde sürüldü (açık dosya yüklemesi PAUSED →
  loadedmetadata ile 3 gerçek parça → seçim yalnızca seçilen parçayı enabled
  yapıyor → volume/mute çalışmaya devam ediyor → tek parça devre dışı+belirtili
  → API'sız gizli → ikinci kaynak listeyi yeniliyor). SONUÇ: SMOKE OK
  (45 doğrulama, 0 play(), 0 ağ). Duman iki tutarsızlık yakaladı: (a) seçicinin
  kaynak yüklenmeden devre dışı kalması DOĞRU dürüst kuraldı (arahç sıralaması
  düzeltildi, uygulama değil); (b) etiketsiz parçada state.js 'Audio element:2'
  yazıyordu, app.js 'Audio 3' — state.js normalleştirildi ve testlerle kilitlendi.
- KAYIT: `media.audio.track` satırı MISSING → PARTIAL (kanıt:
  `evidence/audio-track-select-20261202.json`). Koruma guard'ı `--check` ile
  ok:true; aday PARTIAL 13→14, MISSING 42→41; data fixture doğrulanmadı,
  blocker sayısı ve HOLD korunuyor. Kalan boşluklar: yayıncı PAT/PMT PID ve
  analiz kaynak kanalı seçimi, Qt/native kabulü, ayarlar kalıcılığı YOK.
- Son bağımsız inceleme ve CI ayrı kapılar; kurulum/merge/release HOLD devam ediyor.

## CP78 — arayüz dili kataloğu (ai.languages) MISSING → PARTIAL

- KAPSAM: yalnızca `portable/ui/{index.html,app.js,state.js,*.test.js}` + bu
  checkpoint + kanıt JSON'su + kayıt defterinin TEK `ai.languages` satırı.
  media-audio.js (CP62 volume/mute), styles.css, bridge/host/Rust/Qt,
  diğer kayıt satırları DEĞİŞMEDİ; git commit/push YOK.
- DONMUŞ REFERANS: `installed_languages.py:25` yüklü dil KATALOĞU ve
  `language_codes.py:41` `language_code` araması (temel satır DOC_ONLY).
  Tarayıcıda yüklü dil paketi yok; bu yüzden taşıma KATALOĞ TARAMASI değil,
  SINIRLI (en/tr/de) ve TAM (her görünür etiketin üç dilde tamamı) bir
  KATALOGdur. Kısmi harita YOK, uydurma/yarım çeviri YOK: eksik anahtar
  İngilizce gönderilmiş etikete düşer (dürüst "yalnızca İngilizce", testle
  kilitli), bilinmeyen anahtar kendisi olarak görünür.
- UYGULAMA: (1) `state.js`: `LANGUAGE_STRINGS {en,tr,de}` tam harita
  (statik + dinamik etiketler, durum ve hata metinleri, `{placeholder}`
  jetonlu bileşik metinler), `translate` / `translateWithParams`,
  `setUiLanguage` YALNIZCA dondurulmuş `UI_LANGUAGE_CODES` üç kodunu kabul
  eder (diğer her kod hiçbir şey değiştirmez, false döner);
  `defaultState.ui.language='en'`; seçim OTURUM-İÇİ (bellek durumu; dosya,
  storage API, HOME yolu YOK). Ses parçası "Audio N" yedek etiketi ve kip
  hataları da aynı katalogdan okunur. (2) `app.js`: `#language-select`
  (üç sınırlı seçenek, her zaman görünür, başlık eylemlerine EKLENDİ) →
  `handleLanguageChange` → `setUiLanguage` + `applyLanguage` + `render`;
  `applyLanguage` dürüst geçerli dili beyan eder (`documentElement.lang` +
  `document.title`) ve `STATIC_LABELS` / `STATIC_OPTION_LABELS` tablolarıyla
  HER statik etiketi katalogdan yeniden uygular; boş durum ipucu `<kbd>`
  vurgulu düğme adıyla BİR DİKİŞİLİR (her dilde geçerli düğme etiketi).
  Dinamik etiketlerin tamamı (oynatma durumu, analiz/ASR/tam dosya/çeviri
  durumları, arka uç durumu, taşıma aria, parça seçenekleri, altyazı dosyası
  mesajları, oynatma hataları, dışa aktarma notları) `translate` /
  `translateWithParams` çağrısıdır. Mute/unmute metni CP62 media-audio.js'in
  kendi yazımına ait olduğu için o modüle DOKUNULMADI; uygulama o düğmenin
  katalog etiketlerini (volumechange + render sonu) yeniden uygular.
  (3) `index.html`: üç seçenekli seçici eklendi; HER gönderilmiş etiket
  bayt bayt aynı kaldı.
- GÖRÜNÜRLÜK / OTOMATİK ALGILAMA: dil uygulamak hiçbir denetimi gizlemez,
  kaldırmaz, devre dışı bırakmaz veya yeniden oluşturmaz (görünürlük
  koruyucu); seçici her zaman görünür. OTOMATİK ALGILAMA YOK:
  `navigator.language` / `navigator.languages` hiç okunmaz (test zorlamalı).
- TEST SAYIMLARI (browser-less, yalnızca node:test + node:assert): taban
  `node --test *.test.js` = 508/508; final = 538 test / 105 suite / 538
  geçti / 0 başarısız / 0 iptal / 0 atlama / 0 todo (30 yeni test, 8 suite).
  `node --check` state.js, app.js, language-catalog.test.js,
  dom-contract.test.js, audio-track.test.js, external-subtitle.test.js,
  srt-export.test.js için AYRI AYRI çalıştırıldı: hepsi OK. ResourceWarning
  yok; tek uyarılar önceden var olan fullfile MockTimers
  ExperimentalWarning'leridir. Katalog testleri: üç dilde AYNI anahtar
  kümesi, boş/çevirisiz değer YOK, tr/de değerleri İngilizceden farklı
  (belgeli kend-adı/token istisnaları dışında), her `translate` çağrısının
  anahtarı katalogda, her katalog anahtı gönderilmiş kodda KULLANILIYOR,
  index.html'in HER görünür etiketi İngilizce katalog değeri (rakam/saat
  istisnaları belgeli), oturum-İçi (storage yok), otomatik algılama yok,
  fetch/autoplay yok.
- GÜNCELLENEN KABLO TESTLERİ: dört önceden var olan app.js kablo
  iddiası aynı sözleşmeyi koruyarak katalog çağrılarına çevirildi
  ('Buffering…', error.blocked/error.aborted, 'No audio tracks',
  'No captions available', dışa aktarma durum metinleri).
- UÇTAN UCA Duman (repo dışı scratch, /tmp/opencode/language-catalog-smoke.mjs):
  GÖNDERİLİN app.js sahte DOM üzerinde sürüldü: İngilizce açılış (bayt
  bayt aynı etiketler) → Türkçe seçimi (başlık, html lang, gezinme, mute,
  seçenek etiketleri, footer, durumlar, aria'lar, yeniden dikiklenmiş `<kbd>`
  ipucu) → Deutsch → GÖNDERİLMEYEN kod 'fr' REDDEDİLDİ (hiçbir etiket
  değişmedi, seçici geri snaplandı) → İngilizce'ye dönüş bayt bayt aynı.
  SONUÇ: SMOKE OK, 0 play(), 0 ağ (fetch/WebSocket sayan stub).
- KAYIT: `ai.languages` satırı MISSING → PARTIAL (kanıt:
  `evidence/ai-languages-catalog-20261202.json`). Koruma guard'ı `--check`
  ile ok:true; aday PARTIAL 14→15, MISSING 41→40; data fixture
  doğrulanmadı, blocker sayısı ve HOLD korunuyor. Kalan boşluklar: yalnızca
  üç dil (paket kataloğu/indirme YOK), seçim oturum-İçi (kalıcılık ve ayar
  yüzeyi YOK), otomatik algılama yok, Qt/native kabulü bekleniyor.
- Son bağımsız inceleme ve CI ayrı kapılar; kurulum/merge/release HOLD
  devam ediyor.

## CP79 — okuma konforu denetimleri (captions.reading.comfort) MISSING → PARTIAL, 2026-12-02

- KAPSAM: yalnızca `portable/ui/{index.html,app.js,state.js,dom-contract.test.js,
  reading-comfort.test.js}` + bu checkpoint + kanıt JSON'su + kayıt defterinin TEK
  `captions.reading.comfort` satırı. styles.css, media-audio.js, bridge/host/Rust/Qt,
  diğer kayıt satırları DEĞİŞMEDİ; git commit/push YOK.
- DONMUŞ REFERANS: `caption_timing.py:52` `CaptionConfig` `readable_pacing`
  ("comfort reading mode", DOC_ONLY temel satır), `captions_overlay.py:1665`
  "Comfort reading · stable phrases" onay kutusu ve `native_radio_tab.h:664-690`
  "Reading:" ön ayar + "Text:" boyut döndürme kutusu. Tarayıcı portunda altyazı
  ZAMANLAMA motoru ve kayıtlı tercih yok; bu yüzden port, mirasın TİPOGRAFİK
  yarısını (boyut ölçeği, kalınlık, azami genişlik, satır aralığı) uygular —
  ritim/tutma (flash-free hold, konuşma önceliği) arka uç tutma mekanizmasında
  kalır ve bu satırda İDDİA EDİLMEZ.
- UYGULAMA: (1) MEVCUT görünüm panelinin İÇİNDE, aynı satır kalıbıyla: FONT
  BOYUTU kaydırıcısı (bayt bayt aynı) `#caption-size-scale` ile genişletildi —
  adlı ölçek basamakları (50/100/150/200) AYNI sınırlı `size` anahtarını yazar,
  basamaklar arası bir boyut seçiciyi dürüst biçimde seçilmemiş bırakır.
  (2) Yeni konfor seçenekleri `#caption-weight` (normal|bold),
  `#caption-max-width` (40–100 aralık + değer çıktısı) ve `#caption-line-spacing`
  (normal|relaxed|loose). (3) `state.js`: dondurulmuş seçenek listeleri ve
  sınırlar; `weight/maxWidth/lineSpacing` bekleyen ve uygulanan anlık görünümde
  varsayılanlar hiç satır içi CSS üretmez (gönderilmiş render değişmez);
  `updatePendingCaptionAppearance` HER anahtarı sınırlar (liste dışı enum
  düşürülür, sayı kırpılır, NaN/bilinmeyen anahtar düşürülür);
  `captionComfortStyleValues` ön izleme hesabının saf yarısı. (4) Panel açıkken
  katmanlar BEKLEYEN, kapalıyken UYGULANAN anlık görünümü gösterir; paneli
  kapatmak İPTAL'dir (bekleyen uygulanandan sıfırlanır, ön izleme yeniden
  hesaplanır) — gönderilmiş CP50 anlamı. (5) app.js her konfor etiketini en/tr/de
  kataloğundan okur (STATIC_LABELS/STATIC_OPTION_LABELS).
- SINIR TESTLERİNİN YAKALADIĞI HATALAR: yok — sınırlandırma, iptal ve kimlik
  bağımsızlığı sözleşmeleri ilk yazıdan doğrulandı; uçtan uca duman da aynı
  sonucu verdi (14 kontrol, 0 play(), 0 ağ).
- TEST SAYIMLARI (browser-less, yalnızca node:test + node:assert): taban
  `node --test *.test.js` = 538/538; final = 581 test / 113 suite / 581 geçti /
  0 başarısız / 0 iptal / 0 atlama / 0 todo (43 yeni test, 8 suite, süre ~0.4 sn).
  `node --check` state.js, app.js, reading-comfort.test.js, dom-contract.test.js,
  language-catalog.test.js için AYRI AYRI çalıştırıldı: hepsi OK. ResourceWarning
  yok; tek uyarılar CP78'de kayıtlı önceden var olan fullfile MockTimers
  ExperimentalWarning'leridir.
- UÇTAN UCA Duman (repo dışı scratch, /tmp/opencode/reading-comfort-smoke.mjs):
  GÖNDERİLEN app.js sahte DOM üzerinde sürüldü: panel açılışı → kalın yazı (700)
  → %60 azami genişlik (+ değer etiketi) → gevşek satır aralığı (1.5) → 150
  boyut ölçeği (%150) ön izleme hesabı → panel kapatma İPTALİ her anahtarı geri
  alıp gönderilmiş render'ı geri yükledi → bilinmeyen 'heavy' değeri düşürüldü.
  SONUÇ: SMOKE OK.
- KAYIT: `captions.reading.comfort` satırı MISSING → PARTIAL (kanıt:
  `evidence/reading-comfort-20261202.json`). Koruma guard'ı `--check` ile
  ok:true; aday PARTIAL 15→16, MISSING 40→39; data fixture doğrulanmadı,
  blocker sayısı ve HOLD korunuyor. Kalan boşluklar: yalnızca tipografik yarı
  (ritim/tutma YOK), kalıcılık YOK (oturum-İçi), Qt/native kabulü bekleniyor.
- Son bağımsız inceleme ve CI ayrı kapılar; kurulum/merge/release HOLD devam ediyor.

## CP80 — internet kaynağı listesi (playback.internet) MISSING → PARTIAL, 2026-12-02

- KAPSAM: yalnızca `portable/ui/{index.html,app.js,state.js,internet-source.test.js}`
  + bu checkpoint + kanıt JSON'ı + kayıt defterinin TEK `playback.internet`
  satırı. `media-audio.js`, `styles.css`, bridge/host/Rust/Qt/shell, diğer
  belgeler ve diğer kayıt satırları DEĞİŞMEDİ; git commit/push YOK.
- DONMUŞ REFERANS: `FEATURE-PRESERVATION-BASELINE.md` §3.1 `playback.internet`
  satırı ve `kaffeine_next/native_web_tv_dialog.h` `TihuluWebTvDialog` —
  satır 72-91 "Or paste an HTTP(S) TV / HLS / MPEG-TS stream URL" alanı ve
  `playUrl()` (satır 179-186): geçersiz URL, boş sunucu ve http/https dışı
  şema reddi. Tarayıcı portu MİRASIN KATALOG İNDİRMESİNİ
  (`discover()`, iptv-org M3U) getirmez: bu prototip üçüncü taraf ağ isteği
  yapmaz, bu yüzden bir internet kaynağı HER ZAMAN sahibin yazdığı URL'dir.
- UYGULAMA: (1) `state.js` SAF sanitizatör: YALNIZCA http/https (javascript:,
  data:, file:, blob:, ws:, ftp: önce reddedilir), kimlik bilgisi YOK
  (kullanıcı bilgisi "temizlenmez", reddedilir), sınırlar — en fazla 2048
  karakter URL, 253 karakter sunucu, 1024 karakter yol+sorgu, bağlantı
  noktası 1-65535; özel/geri dönüş/link-local/CGNAT/çok noktaya yayın/rezerve
  IPv4 ve IPv6 (fc00::/7 ve IPv4 eşlemli özel adresler dahil) ile
  localhost/.local/.lan/.internal adları reddedilir; WHATWG ayrıştırıcının
  SESSİZCE düşürdüğü aralık dışı bağlantı noktası yazılan yetkiden de okunur.
  (2) OLUŞTURULMUŞ OTURUM listesi: en çok `MAX_INTERNET_SOURCES` 8 kayıt
  (en eski düşer), aynı URL yeniden eklenirse kopyalanmaz — bellekte, dosya /
  depolama API'si / HOME yolu YOK, `resetState()` boşaltır.
  (3) `index.html`: görünür panel — etiket + URL girdisi + "Add Internet
  Source" düğmesi + oturum listesi + dürüst durum satırı + sınırlama notu
  (yeni CSS sınıfı yok, styles.css DEĞİŞMEDİ). (4) `app.js`: satır tıklaması
  satılanı PAYLAŞILMIŞ duraklatılmış yükleyiciyle yeniden yükler veya
  oturumdan kaldırır; `updateInternetSources()` listeyi durumdan yansıtır ve
  yüklenen satır `state.media.src`'den TÜRETİLİR (hiçbir satır bayatı bir
  "geçerli" iddiası taşıyamaz).
- MEVCUT BORU HATTI: yükleme `setExternalMediaSourcePaused()` + element
  `src`/`load()` ile yapılır — yapılandırılmış medyanın kullandığı AYNI
  yol; `play()` ÇAĞRISI YOK, otomatik oynatma YOK (app.js'de tek play()
  çağrısı taşıma anahtarıdır).
- DEĞİŞMEYEN TÜMLEŞME: ASR/çeviri `stopAnalysisForSourceChange()`,
  `invalidatePending*` sadece ÇAĞRILIR; ses düzeyi/kilitleme CP62 modülü
  (`media-audio.js`) bayt bayta aynı; kullanıcı Duraklat (Stop) işlemi ve
  kaynak geçişi belirteci korunur.
- SINIR TESTLERİNİN YAKALADIĞI HATALAR: `privateIPv6Verdict` kısmi yazılmış
  fc00::/7 grubunu ("fd12:3456::1") genel sayıyordu (artık ilk 16 bit
  maskelenir); aralık dışı bağlantı noktası WHATWG ayrıştırıcı tarafından
  sessizce düşürülüyordu (artık `bad_port`); IPv4 eşlemli IPv6 kısa formu
  ("::ffff:a00:1") dörtlüsünü karakter konumundan çözüyordu (artık 32 bit
  değerden). Önceki oturumun iki kablo guard'ı da yorumu kod sanıyor, dilimi
  durum çağrısından önce kesiyordu; ikisi de gönderilmiş işleyicinin tamamını
  (yorumlar sıkıştırılmış) denetler.
- TEST SAYIMLARI (browser-less, yalnızca node:test + node:assert): taban
  `node --test *.test.js` = 581 test / 113 suite / 578 geçti / 3 başarısız
  (aynı özelliğin tr/de katalog satırları yarım kalmıştı); final =
  629 test / 120 suite / 629 geçti / 0 başarısız / 0 iptal / 0 atlama /
  0 todo (~0.4 sn). Yeni modül `node --test internet-source.test.js` =
  48 test / 7 suite / 48 geçti. ResourceWarning yok; tek uyarılar CP78'de
  kayıtlı önceden var olan fullfile MockTimers ExperimentalWarning'leridir.
- KAYIT: `playback.internet` satırı MISSING → PARTIAL (kanıt:
  `evidence/internet-source-20261202.json`, test
  `portable/ui/internet-source.test.js`). Koruma guard'ı `--check` ile
  ok:true; aday PARTIAL 16→17, MISSING 39→38; blocker sayısı ve HOLD korunuyor.
  Kalan boşluklar: istasyon kataloğu indirmesi YOK, kalıcı favori listesi YOK,
  gerçek akış oynatımı ve Qt/native kabulü YOK — satır PRESERVED değil PARTIAL.
- Son bağımsız inceleme ve CI ayrı kapılar; kurulum/merge/release HOLD devam ediyor.

## CP82 — çevrimdışı AI eş yolculuku HAZIRLIK paneli (ai.provision) READINESS, 2026-12-02

- KAPSAM: yalnızca `portable/ui/{index.html,app.js,analysis-client.js,readiness-panel.test.js}`
  + bu checkpoint + kanıt JSON'ı. `state.js` (dil kataloğu), `styles.css`,
  `media-audio.js`, `bridge-client.js`, bridge/host/Rust/Qt/shell, registry
  (`feature-preservation.json`) ve diğer belgeler DEĞİŞMEDİ; git commit/push YOK.
- MEVCUT UÇ BİLGILAR (yeni sunucu rotası YOK): panel yalnızca sevk edilen
  istemcinin `GET /api/analysis` (`AnalysisClient.discover`) ve ayrı tam dosya
  keşif deseni `GET /api/analysis/fullfile` (`AnalysisClient.fullfileDiscover`)
  uçlarını kullanır. Tek istek yolu, açık "Re-check" eylemidir: panel kendi
  kendine yoklama YAPMAZ, model indirmez, oynatma başlatmaz.
- DONMUŞ REFERANS: `patch_upstream.py:608` "Install the TIHULU offline AI
  companion first." (eş yolculuk uygulamanın DISINDA sağlanır) ve
  `native_media_panel.h:428` (dosya modu çevrimdışı altyazı penceresi);
  `PACKAGING-GATES.md:30` isteğe bağlı yerel bağımlılıklar — whisper.cpp CLI +
  GGML model veya faster-whisper + model dizini; Argos paket dizini.
- UYGULAMA: (1) `analysis-client.js` içinde saf karar katmanı
  `assessReadiness` + durumlu `ReadinessPanel`: donmuş anahtar kümesi
  `{whisper, argos, asr, recheck}` — whisper-cpp çalışma zamanı
  present/absent/unknown, Argos ready/unconfigured/error/unknown, ASR start
  YALNIZCA host "present" bildirdiğinde açık; kapalı nedeni her zaman dürüst
  kısa koddur (`analysis_unavailable`, `media_not_configured`,
  `request_timeout`, `network_error`, `unknown_error`, `not_checked`,
  `translation_not_configured`). (2) `index.html`: caption-controls içinde
  readiness paneli (satırlar + Re-check + durum satırı + sevk edilen sınırlama
  notu; yeni CSS sınıfı YOK, styles.css DEĞİŞMEDİ). (3) `app.js`: panel AYNI
  istemciye bağlı; re-check tek bağlantı; `asr-btn` start kapısı readiness
  nedeniyle de devre dışı kalır (neden title + panel satırı); yeni
  fetch/play/download çağrısı YOK.
- DÜRÜST SINIR: host asla yol/model adı/log yayınlamadığı için ikili ve model
  ayrımı UYDURULMAZ — bildirilen tek gerçeklik, çalışma zamanının
  present/absent durumudur. İletim/timeout/atasız hata = `unknown`
  (`absent` DEĞİL); `media_not_configured` medya eksikliğidir, eş yolculuk
  eksikliği DEĞİL; istemcinin henüz gözlem yapmadığı başlangıç anlık görüntüsü
  (tamamlanmış istek belirteci yok) `not_checked` okunur. Diller sevk edilen
  dilden alınır: dil kataloğu (state.js) bu oturumun kapsamı dışıdır — i18n
  sonraki adım olarak kayıtlıdır.
- KAYIT: `ai.provision` MISSING KALIYOR (başlangıç sağlama kaynağı yok; guard
  `--check` ok:true, aday PARTIAL 17 / MISSING 38). Bu panel SAĞLAMA yapmaz,
  yalnızca mevcut ucun bildirdiği durumu dürüst gösterir.
- TEST SAYIMLARI (yalnızca node:test + node:assert): yeni modül
  `node --test readiness-panel.test.js` = 33 test / 3 suite / 33 geçti. Tam
  `node --test *.test.js` = 666 test / 123 suite / 666 geçti / 0 başarısız /
  0 iptal (taban: eş zamanlı oturumun internet-source commit'lerinden
  (5049efe, 25c6b75) sonra 633/120/633; oturum başında onların WIP'inde 1
  geçici hata gözlemlendi, commit düzeltti). `node --check` her modül için
  AYRI çalıştı: analysis-client.js OK, app.js OK, readiness-panel.test.js OK.
  ResourceWarning yok; tek uyarılar CP78'de kayıtlı fullfile MockTimers
  ExperimentalWarning'leridir. Koruma guard'ı `python3 -B
  portable/preservation/guard.py --check` → ok:true (değişiklik yok).
- Son bağımsız inceleme ve CI ayrı kapılar; kurulum/merge/release HOLD devam ediyor.

## CP83 — veri koruma fixture’ları doğrulandı; kapanan 12 veri engeli şema evrimi bekliyor

- 17 PARTIAL satır için sentetik fixture eşlemesi + gerçek unittest harness
  üretildi (`portable/preservation/data_fixtures/`, `test_data_fixtures.py`):
  her fixture donmuş 7821769 kaynağındaki kalıcı yüzeyi `git cat-file` ile
  yeniden çözümler, aday iddiasını gönderilmiş kaynak üzerinde grep ile
  doğrular ve sentetik coexistence/rollback oynatması kaydeder. Sahip verisi,
  HOME yolu veya özel anahtar HIÇBIR fixture’da yer almaz.
- Harness kendini onaylamaz: TÜM çapalar gerçekten donmuş ref’e bakılır,
  olumsuz kanıtlar donmuş ağaçtan yeniden türetilir. BAĞIMSIZ DENETİM
  (Step 5 Preview) 12 kanıtlı + 5 false satırın hepsini onayladı; tek düşük
  bulgu (eski `.wip` taslaklar) koordinatörce temizlendi.
- ÖNEMLİ BULGU: koordinatör 12 satırın `data_fixture_verified` alanını
  fixture + denetim kanıtıyla TRUE yapmayı denediği durumda KİLİTLİ guard
  testi (`test_require_ready_holds_with_sanitized_reasons`) “her satır
  doğrulanmamış kalmalı” değerini zorunlu kılarak kırıldı: mevcut şemada
  veri engelleri BAYRAK ÇEVİRİLEREK kapatılamaz. Bu, guard dokümanındaki
  “readiness yalnızca bilinçli şema evrimiyle” kuralının kanıtıdır.
  Koordinatör çeviriyi GERI ALDI; kanıtlar saklandı.
- Sonuç: 12 veri koruma yüzeyi fixture + bağımsız denetimle DOĞRULANDI
  (media.open.local, playback.transport, playback.seek, playback.playlist,
  playback.internet, captions.source.modes, captions.appearance,
  captions.reading.comfort, captions.language.targets, asr.live.whisper,
  asr.fullfile, asr.captions.stop); fakat engel sayısı 120 olarak KORUNUYOR.
  5 satır (media.audio.track, subtitles.track.select, ai.languages,
  translation.engines, asr.backend.cpu) kanıt olmadan false kaldı.
- SAHİP KARARI GEREKLİ: bu 12 satırın engelini düşürmek için koruma
  şemasında “doğrulanmış veri fixture’ı taşıyan satır artık engel sayılmaz”
  evrimi + guard testinin aynı evrimle güncellenmesi gerekir. Bu bir şema
  değişikliğidir, koordinatör yetkisi değildir; kanıtlar ve fixture’lar bu
  inceleme için hazırdır (`portable/preservation/data_fixtures/`).
- Testler: koruma suite 40 PASS, 21 aşamalı kapı PASS. `--require-ready`
  exit 3 / 120 engel değişmedi. Kurulum/merge/release HOLD; sahip verisi ve
  kurulu uygulama değişmedi.

## CP84 — oturum içi yüzey modları (playback.surface) MISSING → PARTIAL, 2026-12-02

- KAPSAM: yalnızca `portable/ui/{index.html,app.js,state.js,styles.css}` +
  yeni `portable/ui/surface-mode.test.js` + bu checkpoint +
  `evidence/surface-mode-20261202.json` + kayıt defterinin TEK
  `playback.surface` satırı. `media-audio.js`, `system-font.css`, diğer tüm
  testler, bridge/host/Rust/Qt/shell, koruma fixture'ları ve diğer tüm
  belgeler DEĞİŞMEDİ; git commit/push YOK.
- DÜRÜST BAŞLANGIÇ: `playback.surface` satırının mirası registry'de
  UNRESOLVED kalıyor (neden `doc_only_surface_no_implementation`, köprü
  listesi boş) — gömülü/ayrı pencere VLC yüzeyi, pencere geometrisi
  tercihi ve mpv seçeneği DOĞRULANMAMIŞ eski iddialardır; bu oturumda hiçbir
  donmuş kaynak köprüsü çözülmedi ve varsayılmadı. Aday YALNIZCA ispatlayabileceğini
  uygular: mevcut panellerin üzerinde OTURUM İÇİ bir yerleşim seçimi.
- UYGULAMA: (1) `state.js` — saf ve sınırlı: `SurfaceMode`
  {normal,theater,split}, donmuş `SURFACE_MODES`, `surfaceModeClass()`
  (bilinmeyen değer gönderilmiş normal sınıfına düşer; panel asla sınıfsız
  veya çok sınıflı kalmaz), `ui.surfaceMode` ve `setSurfaceMode()` — yalnızca
  üç gönderilmiş modu kabul eder, diğer her değerde mevcut seçimi korur ve
  SADECE ui anahtarını yazar: medya, kaynak, oynatma/analiz/çeviri durumları,
  altyazılar ve kuyruklar bu güncellemenin dışında; `resetState()` normal
  düzene döner (yalnızca oturum). (2) `index.html` — mevcut medya panelinde,
  taşıma çubuğunun hemen ardına BİR grup: üç gerçek `<button type="button">`
  (data-surface-mode), katalog metni + belirtilmiş aria-label + aria-pressed
  ve bir sınırlama notu; yeni pencere, açılır pencere, iframe veya ikinci
  video elementi YOK, üç altyazı kaplaması aynen gönderilmiş elemanlar
  olarak kalır. (3) `styles.css` — YALNIZCA mevcut panel üzerinde CSS
  yerleşim sınıfları: `.surface-mode-theater` (video yüzeyi aynı pencere
  içinde min-height 55vh'a büyür, altyazı kaplamaları onunla ölçeklenir),
  `.surface-mode-split` (iki kolonlu grid: gönderilmiş video kabı, gönderilmiş
  altyazı denetimlerinin yanında; diğer her çocuk tam genişlikte altta akar —
  taşıma çubuğu, ses satırı, kuyruklar ve durum çubuğu sırasını korur),
  768px geri düşüşü; `.surface-mode-normal` KASITLI olarak kural taşımaz.
  (4) `app.js` — tek yetkilendirilmiş tıklama `setSurfaceMode()`'u çağırır,
  `render()` `applySurfaceMode()` ile mevcut `mediaPanel` üzerinde TAM OLARAK
  bir yüzey modu sınıfı ve üç aria-pressed uygular; yol hiçbir video
  elemanına, play/pause/load/src'ye, taşıma veya analiz çağrısına dokunmaz.
- ERİŞİLEBİLİRLİK: klavye kısayolu BAĞLANMADI (gönderilmiş `handleKeydown`
  beş vakasına dokunulmadı); denetimler gerçek, hiçbir zaman disabled olmayan
  düğmelerdir — fare/parmakla veya Tab + Enter ile; her düğmenin üç dilde
  katalog aria-label'i vardır ve basılı durum her zaman görünür.
- TAM EKRAN ONAMI YOK: sahip onayı olmadığı için `requestFullscreen` /
  `exitFullscreen` / `fullscreenEnabled` ve `window.open` / popup API'si
  app.js, state.js, index.html ve styles.css'te YOK (yorumları sıkıştırılmış
  kaynaklarla doğrulanır); sinema modu tam ekran DEĞİL, aynı pencerede daha
  büyük yüzeydir ve bu sınır notla dürüstçe yazılır.
- OYNATMA KESİNTİSİ: mod değişimi medya elemanına hiç dokunmaz — testler
  PLAYING / PAUSED / STOPPED ve yükleme/boşaltma durumlarında medya +
  oynatma + altyazı + kuyruk durumunun derin eşitliğini doğrular; DOM yolu
  yalnızca bir sınıf listesi ve üç aria-pressed yazar.
- TEST SAYIMLARI (yalnızca node:test + node:assert): taban
  `node --test *.test.js` = 666 test / 123 suite / 666 geçti; final =
  692 test / 128 suite / 692 geçti / 0 başarısız / 0 iptal / 0 atlama /
  0 todo (~0.4 sn). Yeni modül `node --test surface-mode.test.js` =
  26 test / 5 suite / 26 geçti. `node --check` state.js, app.js ve
  surface-mode.test.js için AYRI çalıştı: OK. ResourceWarning yok.
  Tarayıcı SÜRÜLMEDİ: üç yerleşim ekranda render edilmedi; sözleşme
  testleriydi.
- KAYIT: `playback.surface` satırı MISSING → PARTIAL (kanıt:
  `evidence/surface-mode-20261202.json`, test
  `portable/ui/surface-mode.test.js`). Koruma guard'ı `--check` ok:true;
  aday PARTIAL 17→18, MISSING 38→37; engel sayısı ve HOLD korunuyor.
  `data_fixture_verified` FALSE kalır ve miras UNRESOLVED kalır.
- DÜRÜST UYARI (koordinatöre): koruma fixture harness'ının
  "her PARTIAL satırı bir fixture taşısın" beklentisi bu terfiyeyle
  40 PAS → 39 PASS / 1 FAIL olur: `playback.surface` için fixture
  ÜRETİLEMEZ, çünkü miras satırının çözümlenebilir kalıcı yüzeyi YOK
  (UNRESOLVED) — bir fixture donmuş 7821769 kaynağından `git cat-file` ile
  bir kalıcı yüzey çözümlemeyi gerektirir. Fixture eklemek bu oturumun
  kapsamı dışındadır (portable/preservation/**) ve önce bir sahip kararı /
  şema evrimi ister (CP83); guard `--check` ok:true ve testler geçiyor.
- Son bağımsız inceleme ve CI ayrı kapılar; kurulum/merge/release HOLD devam ediyor.

## CP85 — kelime bazlı zamanlama (asr.word.cues) ekleyici eklenti, 2026-12-02

- KAPSAM: yalnızca `portable/analysis/{worker.py,test_worker.py,test_worker_native.py}`
  + `portable/host/{analysis.py,test_analysis.py}` + bu checkpoint +
  `docs/portable-next/evidence/word-cues-20261202.json` + kayıt defterinin TEK
  `asr.word.cues` satırı. `portable/ui/**`, `portable/session/**`,
  `portable/host/{server.py,worker_fixture.py,translation_controller.py}` ve
  diğer tüm testler, bridge/Rust/Qt/shell/installer, koruma modülü ve diğer tüm
  belgeler DEĞİŞMEDİ; git commit/push YOK.
- DÜRÜST BAŞLANGIÇ: `asr.word.cues` satırı registry'de MISSING kalıyordu
  (sebep `no word-level cue/alignment source`) — kelime bazlı zamanlama üreten
  gerçek bir kaynak yoktu. Bu oturum o KAYNAĞI ve onun sıkı sınırlarını ekler;
  hiçbir yerde zaman tahmin edilmez, kırpılmaz veya ara boşluğa yayılmaz.
- UYGULAMA — worker ekleyici kelime listesi: `--word-times` AÇIK ve yalnızca
  açık seçimli seçenektir; verildiğinde her cue, aynı mutlak medya saatine
  oturtulmuş, sıkı doğrulanmış ve sınırlı bir `words[]` listesi daha taşır
  (`{"start_ms","end_ms","text"}`). Kelime yalnızca CLI'nin KENDİ bildirdiği
  token offsetlerinden okunur; `MAX_WORDS` 256 ve `MAX_WORDS_PER_SEGMENT` 64
  ile sınırlıdır, metin `MAX_CUE_TEXT_BYTES` sınırını, zaman da kendi
  segmentinin sınırları içinde kalmayı zorunlu tutar. Bir kelime süresizse
  (CLI'nin kendi `[_BEG_]` / `[_TT_...]` özel tokenları), boş metinliyse veya
  tam olarak bilinen `[BLANK_AUDIO]` işaretçisiyse kelime DEĞİLDİR ve hiçbir
  zaman uydurma zaman taşımaz. Ters/beklenmeyen tip, segment dışı offset veya
  yeniden sıralanmış kelime listesi TÜM isteği mevcut `bad_timestamps` /
  `bad_text` kodlarıyla kapatır: kelime listesi ASLA düzeltilmez, kırpılmaz
  veya yeniden sıralanmaz.
- UYGULAMA — cue alanları DEĞİŞİKSİZ: `--word-times` olmadan HER yanıt
  öncekiyle bayt bayt aynı şekli korur (14 testle belgelendi: ek bir üst düzey
  anahtar YOK, bir segmentin 3 alanı değişmez); mevcut 136 analiz testinin
  tamamı baştan geçti, regresyon sıfır.
- UYGULAMA — native whisper-cpp CPU modu: `--word-times` verildiğinde CLI'a
  `-oj` yerine `-ojf` verilir; `tokens` eksikse `bad_timestamps` döner; indirme
  YAPILMAZ, model dosyası açık ve yerel kalır. Varsayılan backend için
  `bad_word_times`, native CUDA için `bad_device` ile açıkça reddedilir —
  sessiz geçiş YOK. `whisper_word` / `whisper_words` aynı `whisper_entry`
  sıkılığını taşır: `{"offsets","text","timestamps","id","p","t_dtw"}` sabit
  anahtar kümesi, `offsets` tam olarak `{from,to}`, `type(...) is int` tip
  denetimi, boolean/float/string reddi ve `from <= to` düzeni.
- UYGULAMA — host yayını AYNI var olan yoklama rotası üzerinden: host
  `AnalysisConfig.word_times` (varsayılan False) +
  `validate_analysis_config` (yalnızca native + CPU, aksi halde
  `bad_word_times` / `bad_device`) + `build_worker_command(..., word_times=)`
  `--word-times` BAYRAĞINI yalnızca açık TAM DOSYA native CPU komut satırına
  ekler — pencere komut satırı kelime zamanlaması ayarlı olsa BİLE MİRAS bayt
  bayta korunur (`test_windowed_command_is_byte_identical` ile korunur),
  çünkü donmuş pencere oturum protokolü bilinmeyen bir yanıt alanını kapalı
  reddeder. `FullFilePass` yalnızca cue içinde `words` kabul eder; üst düzey
  `RESPONSE_KEYS` sabittir. Tam dosyada `--word-times` için satır sınırı
  LF dahil 788316 bayttır; varsayılan sınır 65536 bayttır. Host tarafında
  `valid_word` / `valid_words` (sayı-string `start_ms`/`end_ms`, `end_ms >
  start_ms`, 400 bayt metin sınırı, kendi cue'ının içinde kalma kuralı ve
  raporun sırasının korunması) ve `FULLFILE_MAX_WORDS` 32768 sınırı, taşma
  `too_many_words` ile kapanır — sessiz kırpma YOK. Tam dosya anlık görüntüsü eklentisel `words`
  sayacı taşır; pencere anlık görüntüsü anahtar kümesi (`STATUS_KEYS`)
  DEĞİŞMEDİ ve YENİ sunucu komutu YOK.
- DEĞİŞMEYEN: pencere yanıt şeması (`portable/session/supervisor.py`
  `RESPONSE_KEYS` = 8 anahtar + tek opsiyonel `retry_window_ms`) değişmedi; bu
  yüzden pencere iş parçacığı bu ek yapının bir üst düzey anahtarını veya
  cue düzeyindeki kelime alanını KABUL ETMİYOR — davranışsal sonuç olarak
  kelime yayını yalnızca TAM DOSYA ön geçişinde (host'un kendi okuyucusu
  üzerinden) ve sadece açık konfigürasyonla yaşar. Bayal kimlik kuralları
  (`_accept` kimlik eşleşmesi, dört alanlı TAZE Rust kimlik karşılaştırması)
  DOKUNULMADI; UI, sunucu, bridge ve mevcut cue alanlarında hiçbir değişiklik
  yok.
- TEST SAYIMLARI (yalnızca gerçek token + gerçek alt süreç + tmp üretimi, model
  indirilmadı, sahip modeli kullanılmadı): `python3 -B -m unittest discover -s
  portable/analysis -p "test_*.py"` taban 136 PASS → final 164 PASS /
  0 FAIL / 0 atlama / 0 iptal (~3.9 s). Yeni: `test_worker.py`
  `WordLevelExtensionTests` 14 test (cue alanları değişmiyor, mutlak saat,
  segment sınırı, ters/kötü tip, bağımsız kelimeler, kırpma, sayı sınırları,
  sessizlik); `test_worker_native.py` `NativeWordTimeFlagTests` +
  `NativeWordTests` 13 test (tam JSON için `-ojf`, normal JSON için `-oj`,
  açık açılış reddi, gerçek alt süreç token çıktısı). Native ayrıştırıcıdan
  dönen segment bayraksız tam 3, kelime zamanlamasıyla 3 veya 4 alan taşır;
  geçersiz uzunluk yeniden deneme veya cue üretmeden `bad_timestamps` döndürür.
  `python3 -B -m unittest
  discover -s portable/host -p "test_analysis.py"` taban 75 PASS → final
  87 PASS; yeni 12 test: kelime ve satır sınırları, yapı ve sıralama denetimi,
  komut satırı/konfigürasyon ve kelimelerin
  `/api/analysis/fullfile` üzerinden yayınlanması (gerçek Rust bridge, gerçek
  loopback HTTP, child-process fixture), bayat kimlikte kelimenin
  yayınlanmaması ve `--word-times` olmadan kelime yayınının olmaması.
  Tüm `portable/host` modülleri toplam 187 PASS; `portable/session` 48 PASS;
  `portable/check.py` passed:true; koruma guard'ı
  `python3 -B portable/preservation/guard.py --check` → ok:true (PARTIAL 18 / MISSING 37, değişmedi).
  ResourceWarning yok; normal süreç çıkışı.
- KAYIT: `asr.word.cues` satırı MISSING KALIR ve satırdaki TEK değişiklik
  aday giriş/kanıt ve neden alanlarıdır (kaynak: `portable/analysis/worker.py`,
  `portable/host/analysis.py`; kanıt: `evidence/word-cues-20261202.json`,
  `portable/analysis/test_worker.py`, `portable/analysis/test_worker_native.py`,
  `portable/host/test_analysis.py`; neden: kaynak uyarlandı ve test edildi,
  durum kilitli fixture harness'ı yüzünden MISSING). PARTIAL'a terfi
  DENENDİ ve reddedildi: `portable/preservation/test_data_fixtures.py`
  (`test_one_fixture_per_partial_row_and_no_orphans`) her PARTIAL satır için
  tam olarak bir veri fixture'ı zorunlu tutar; fixture üretimi
  `portable/preservation/**` kapsamı dışındadır ve CP83'e göre sahip kararı /
  şema evrimi ister (kelime düzeyi yüzey, zamanları üreten bir model
  bileşenidir). Terfi geri alındı, `guard.py --check` ok:true ve
  `portable/check.py` passed:true — regresyon sıfır. `data_fixture_verified`
  FALSE kalır, blocker sayısı ve HOLD korunuyor.
- DÜRÜST SINIR: (1) gerçek whisper.cpp çıkarımı bu oturumda ÇALIŞTIRILMADI —
  native testlerin CLI'si sentetik bir gerçek
  alt süreçtir ve sabitlenmiş `-ojf` biçimini yazar. Doğruluk, gecikme ve kelime
  hizalaması kalitesi İDDİA EDİLMEZ. (2) Yerel `whisper-cli --help`, `-ojf` / `--output-json-full`
  yazımını doğruladı. `examples/cli/cli.cpp` (4979e04) bu kipte token zamanlarını
  etkinleştirir. Model ile kabul koşusu ayrı bir kapıdır. (3) pencere iş parçacığının oturum protokolü
  (`portable/session/supervisor.py`) bu oturumun kapsamı dışındadır; ek yapı
  oraya taşınmadı. (4) kelime gruplama / karaoke hızlandırma, konuşmacı
  etiketleri ve Qwen hizalama YOKTUR — donmuş miras daha geniş bir yüzeydir.
  `asr.word.cues` satırı MISSING; bağımsız inceleme ve CI ayrı kapılar kalıyor.
- Son bağımsız inceleme ve CI ayrı kapılar; kurulum/merge/release HOLD devam ediyor.

## CP86 — salt okunur AI ayarlar yüzeyi (ai.settings) MISSING → PARTIAL, 2026-12-03

- KAPSAM: yalnızca `portable/ui/{index.html,app.js,state.js,ai-settings.test.js}`
  + bu checkpoint + `docs/portable-next/evidence/ai-settings-20261203.json`.
  `portable/host/**` (sunucu, rota, CLI bayrakları), bridge, Rust, Qt, shell,
  installer, koruma modülü, `portable/preservation/**` ve `portable/ui/` altındaki
  diğer TÜM dosyalar (styles.css, README.md, diğer testler) DEĞİŞMEDİ; git
  commit/push YOK, model indirilmedi, donmuş `source/**` okundu ama
  değiştirilmedi.
- DÜRÜST BAŞLANGIÇ: `ai.settings` satırı registry'de MISSING kalıyordu (sebep
  `no settings surface; CLI flags only`) — tarayıcıda hiç ayar yüzeyi yoktu.
  Donmuş miras (`source/installed-package/tv_center/ai_settings.py:18`,
  `settings_ui.py:7 open_ai_settings`) GİZLİ, kullanıcıya ait bir ayar dosyasıdır:
  `asr_enabled`, `translation_enabled`, `backend`, `model_path`, `model_dir`,
  `translation_model`, `active_profile`, `remote_gpu_url`, Hailo yolları ve
  `pi_cpu_threads` (1–4). Bunların hiçbiri bu iş paketinde taşınmadı:
  tarayıcıda HOME, ayar dosyası ve işçi bayrağı yoktur ve sunucu yalnızca CLI
  bayraklarını açar.
- UYGULAMA — TEK salt okunur panel, ÜÇ bölüm, EKLENTİ (hazırlık panelinden
  sonra, altyazı denetimlerinden önce): (1) ETKİN yapılandırma — VAR OLAN
  keşif/anlık görüntü uç noktalarının ZATEN yayımladığı değerler, yedi satır:
  ASR altyazıları etkin, ASR çalışma zamanı kullanılabilir, ASR durumu, çeviri
  yapılandırıldı, çeviri çifti, çeviri durumu, tam dosya ön geçişi yayımlandı.
  Her satır kendi kaynağını taşır: `GET /api/analysis` (pencere) veya
  `GET /api/analysis/fullfile` (ayrı tam dosya keşfi) — YENİ rota, POST, form,
  parola, belirteç veya yol alanı YOK. (2) DEĞİŞTİRME alanı — yalnızca VAR
  OLAN arayüz tercihleri, her biri sahip denetimiyle birlikte: arayüz dili
  (CP78, üst bilgi Dil seçici), altyazı görünümü ve okuma konforu (CP50/CP79,
  Altyazı Seçenekleri paneli), ses düzeyi ve sessiz (CP62, ses denetimleri),
  oturum oynatma kuyruğu (CP74, Oynatma listesi paneli); açıkça "oturuma özgü,
  analiz/çeviri yapılandırmasını hiçbir zaman değiştirmez". (3) KİLİTLER —
  gizli miras ayarları (kanallar ve istasyon listeleri; modeller, eşlik
  yolları ve kimlik bilgileri) ve sunucu analiz aygıtı/işçi bayrakları
  "kilitli — bu yüzeyde kullanılamaz" / "yalnızca sunucu CLI bayrakları — hiçbir
  uç nokta bunları yayımlamaz" olarak yazılır; hiçbir satır bir DEĞER göstermez.
- DÜRÜSTLÜK KURALLARI (state.js saf türetme `deriveAiSettings`): bir satır
  yalnızca uç noktası GERÇEKTEN yanıtladığında değer gösterir; gözlem yoksa
  `not_checked` yazılır ve "disabled" asla tahmin edilmez. Ulaşım hatası (zaman
  aşımı, ağ, bilinmeyen) bir GÖZLEM DEĞİLDİR: yalnızca tamamlanmış istek
  belirteci veya sunucunun kendi kısa kodu (`analysis_unavailable`,
  `media_not_configured`, `translation_not_configured`) gözlem sayılır — bu kural
  hazırlık panelinin kendi kuralıdır. Konuk hata iletisi, yol, model adı ve
  günlük hiçbir satıra SIZMAZ: durum satırları yalnızca gönderilen istemcinin
  doğruladığı sabit belirteçleri yankılar
  (`unavailable`/`idle`/`analyzing`/`ready`/`error`); eşleşmeyen belirteç
  `unknown` olur. Çeviri çifti yalnızca doğrulanmış iki dil kodundan kurulur
  (`EN → DE`), aksi halde `no pair configured`. Tam dosya satırı yalnızca OLUMLU
  yayımı bildirir (gönderilen istemci tam dosya durumunda istek belirteci
  yayımlamaz, bu yüzden "rota yok" ile "henüz sorulmadı" ayırt edilemez;
  hazırlık panelinin ihtiyatlı kuralı aynen uygulanır).
- DAVRANIŞ: app.js saf bir RENDERER'dır — satırlar donuk betimleyicilerden BİR
  kez kurulur, yalnızca metin yeniden uygulanır; hiç istek, dinleyici, form,
  depolama veya rota eklenmez. Yenileme YALNIZCA var olan altyazı hazırlık
  re-check'i üzerinden gelir (aynı iki uç noktanın aynı istemciye yapılan
  GET'leri). Panel eklemcidir: hiçbir gönderilen denetim gizlenmez, taşınmaz,
  devre dışı bırakılmaz veya yeniden oluşturulmaz; statik etiketler CP78
  kataloğundan (en/tr/de) okunur ve dil değişiminde yeniden uygulanır.
- TEST SAYIMLARI (yalnızca `node --test`, node:test + node:assert; DOM, ağ,
  saat, depolama yok): `node --test *.test.js` taban 692 PASS / 128 suite /
  0 FAIL / 0 iptal / 0 atlama (HEAD'deki üç dosyanın kopyasında doğrulandı) →
  final 723 PASS / 135 suite / 0 FAIL / 0 iptal / 0 atlama. YENİ dosya
  `portable/ui/ai-settings.test.js` 31 test / 7 suite: satır kümesi ve alan
  kümesi donuk ve sınırlı, değer sözlüğü sınırlı, betiklenmemiş belirteç
  yankılanmaz, düşmanca hata iletisi hiçbir satır metnine sızmaz, gözlem yokken
  her satır `not_checked`, ulaşım hatası gözlem sayılmaz, kaynak etiketleri
  yalnızca iki VAR OLAN uç nokta, değiştirme alanı yalnızca dört VAR OLAN arayüz
  tercihi, kilit listesinde kanal/model/kimlik bilgisi ve hiçbir değer alanı
  yok, app.js kaynak sözleşmesi (satır betimleyicileri, `renderSettings` her
  render'da, yeni dinleyici/istek/rota YOK) ve state.js bölümünün saf olması
  (fetch/DOM/saat/depolama yok). Ayrıca kataloğün `settings.*` anahtarları
  en/tr/de'de tam ve gerçek çeviri (ölü anahtar ve eksik anahtar yok).
  ResourceWarning YOK; tek uyarı önceden kayıtlı MockTimers
  deneysel uyarısıdır.
- KAYIT: `ai.settings` satırı bu oturumda DEĞİŞTİRİLMEDİ ve MISSING KALIR:
  (a) `docs/portable-next/feature-preservation.json` paylaşılan registry
  dosyasıdır ve eşleşmiş çalışma oturumu onu bu oturum başlangıcında
  düzenlemekteydi (yazımı bu oturum süresinde `1c666e8` "docs(portable): record
  word-level cue sources in the preservation registry" olarak konumlandı;
  HEAD 098f97a → 1c666e8), bu yüzden çakışan bir yazım yapılmadı; (b) bir
  satırı PARTIAL'a terf ettirmek `portable/preservation/**` içinde satır başına
  tam olarak bir veri fixture'ı ister (`test_one_fixture_per_partial_row_and_no_orphans`),
  ki bu modül bu oturumun kapsamı dışındadır. Aday giriş/kanıt ve neden alanları
  bu checkpoint ve `evidence/ai-settings-20261203.json` içinde kayıtlıdır.
  `python3 -B portable/preservation/guard.py --check` → ok:true (aday PARTIAL 18 /
  UNVERIFIED 4 / MISSING 37, değişmedi) ve `portable/check.py` passed:true —
  regresyon sıfır, blocker sayısı ve HOLD korunuyor.
- DÜRÜST SINIR: (1) bu yüzey OKUNUR, yazmaz — hiçbir ayar değiştirilemez ve
  hiçbir gizli ayar (model yolu, model dizini, etkin profil, uzak GPU URL'si,
  Hailo yolları, CPU iş parçacığı sayısı, kanallar, kimlik bilgileri) burada
  GÖRÜNMEZ; hepsi kilitli olarak yazılır. (2) Sunucu CPU aygıtı
  (`--analysis-device`) ve işçi bayrakları yalnızca CLI'dadır; hiçbir uç nokta
  onları yayımlamadığı için bir "iş çekirdeği/aygıt" satırı UYDURULMADI.
  (3) Gerçek model ile alım koşusu ayrı bir kapıdır: bu oturumda gerçek whisper
  çıkarımı, model indirme veya etkin ayar dosyası OKUNMADI. (4) Tam dosya satırı
  "yayımlanmadı" değerini "henüz sorulmadı" ile karıştırmadan gösterir (yukarıdaki
  kural). (5) `styles.css` kapsam dışı olduğu için panel mevcut sınıfları
  yeniden kullanır; bağımsız inceleme ve CI ayrı kapılar kalıyor.
- Son bağımsız inceleme ve CI ayrı kapılar; kurulum/merge/release HOLD devam ediyor.

## CP87 — subtitles.srt.export tarayıcı/SPIKE kabul kapısı + MKV remux seçeneği sözleşmesi, 2026-12-03

- KAPSAM: yalnızca `portable/shell/{qt_spike.py,test_qt_spike.py}` + bu
  checkpoint + `docs/portable-next/evidence/srt-export-browser-20261203.json`.
  `portable/ui/**`, `portable/host/**`, bridge, Rust, installer, koruma modülü,
  `portable/preservation/**` ve registry dosyası (`docs/portable-next/feature-preservation.json`)
  DEĞİŞMEDİ; git commit/push YOK, model indirilmedi, donmuş `source/**` okundu
  ama değiştirilmedi.
- DÜRÜST BAŞLANGIÇ: `subtitles.srt.export` satırı registry'de MISSING kalıyordu
  (sebep `no SRT sidecar or MKV remux source`, temel DOC_ONLY). CP76 dışa
  aktarma EYLEMİNİ gönderdi (bellekte SRT + `#export-srt-btn` + `tihulu-subtitles.srt`
  + `revokeObjectURL`), ama iki boşluk açıkça bekliyordu: TARAYICIDAN uçtan uca
  indirme kabulü ve MKV remux seçeneği. Bu oturum yalnızca ilk boşluğun KAPISINI
  kurar; ikinci boşluk hâlâ açıktır ve aşağıda ne olduğu yazılıdır.
- UYGULAMA — yeni OPT-IN faz `--smoke-export` (FT-1): `--smoke-fullfile`
  ZORUNLUDUR (`export_needs_fullfile`), o da `--smoke-inference` + gerçek
  inference config ister; bayrak yoksa hiçbir şey çalışmaz. Sıra tek yönlü:
  medya probe'u → tam dosya ön geçişi (READY + playback_enabled) → SRT dışa
  aktarma kabulü → yerel inference → tek seferlik ret probları. BAŞARISIZ ön
  geçiş dışa aktarma fazını DENEMEZ: koşulun hatası zaten koşunun hatasıdır ve
  rapor `export` nesnesini ispatlanmamış bırakır (kapı sessizce geçemez).
- `EXPORT_PROBE` (FIXED sabit, asla çağıran JavaScript'i değil): VAR OLAN
  `#export-srt-btn`'a bir kez tıklar ve TEK sınırlı bir kaydediciyi (document.createElement
  'a', URL.createObjectURL/revokeObjectURL, Blob, fetch, XMLHttpRequest,
  showSaveFilePicker) KURAR, HER SARICI gerçek ilkèles DELEGE eder ve kaydedici
  karardan sonra KALDIRILIR. Doğrulananlar: tam olarak BİR indirme anchor'u,
  `blob:` ile başlayan sınırlı href, sınırlı (≤64, yol ayracı ve `..` yok)
  `.srt` adı, tam olarak BİR nesne URL'si ve aynı URL'nün TEKRAR iptal edilmesi,
  sınırlı metin blob'u, ve SRT'nin SINIRLI incelenmesi (blok sayısı + zaman
  sırası, asla metin). Kısa kodlar: `export_not_offered`, `export_no_anchor`,
  `export_href_not_blob`, `export_filename_unbounded`, `export_url_not_created`,
  `export_url_not_revoked`, `export_blob_unbounded`, `export_no_cues`,
  `export_cues_unordered`, `export_cue_arrow`, `export_networked`,
  `export_remux_default_on`, `export_remux_not_disabled`, `export_remux_silent`,
  `export_timeout`.
- DÜRÜST SINIR (headless): dışa aktarma hiçbir yerel yol YAZMAZ, hiçbir kaydetme
  seçici istemez ve hiçbir istek GÖNDERMEZ (`no_file_written` = bu olumsu
  kanıtlar). SAHİBİN tarayıcı iletişiminde onaylayacağı/ya da yeniden
  adlandıracağı hedef, başsız bir probe'un gözlemi DIŞINDADIR — bu sınır
  yazılır, üstü örtülmedi.
- MKV REMUX SEÇENEĞİ (FT-4): donmuş temel MKV remux'ı alternatif SRT kaynağı
  olarak adlandırır ve bunun için hiçbir SUNUCU ROTASI yoktur. Bu yüzden kontrol
  bir OPT-IN'dir: varsayılan KAPALI, sahibi açtığında DURMUŞ olmalı ve sınırlı,
  dolu bir gerekçe (aria/title/status) göstermelidir — sessiz ASLA. Probe tam bu
  sözleşmeyi dayatır (`export_remux_default_on`, `export_remux_not_disabled`,
  `export_remux_silent`). GÖNDERİLEN yüzeyde kontrol YOK: bu bir hata DEĞİL, bir
  DURUM olarak raporlanır (`remux_offered: false`) — doğrulanmamış bir rota
  uydurulmaz, seçenek sessizce "var gibi" davranmaz. Seçenek sunulduğu anda kapı
  üç gerçeğin hepsini ister.
- TEST SAYIMLARI (yalnızca birim, `python3 -B -m pytest portable/shell`, gerçek
  Qt/host/model/YOK): taban 195/195 → final 232/232 (37 yeni, 0 başarısız,
  0 iptal, 0 atlama). Yeni suite'ler: ExportPhaseTests 5 (FT-1 sırası, nested
  rapor, başarısız ön geçişte deneme yok, bütçe toplamı), ExportReportContractTests
  6 (FT-3 fail-closed + remux koşullu sözleşmesi), ExportArgvTests 3,
  ExportProbeConstantTests 4, ExportProbeJavaScriptTests 19 (FT-2: GERÇEK node
  süreçlerinde EXPORT_PROBE birebir çalıştırılır — 24 senaryo, sahte DOM ve
  sanal saat, hiç gerçek ağ yok). `node --check` YOK: probe Python sabitidir ve
  test süitinde gerçek node ile ÇALIŞTIRILIR. `python3 -B portable/preservation/guard.py --check`
  → ok:true (aday PARTIAL 18 / UNVERIFIED 4 / MISSING 37, DEĞİŞMEDİ).
- KAYIT DEĞİŞTİRİLMEDİ: `subtitles.srt.export` MISSING kalır. (a) paylaşılan
  registry dosyasıdır ve satırı PARTIAL'a terf ettirmek `portable/preservation/**`
  altında satır başına tam olarak bir data fixture ister (`test_one_fixture_per_partial_row_and_no_orphans`),
  ki bu modül bu oturumun kapsamı dışındadır; (b) tarayıcı uçtan uca İNDİRME
  kabulü gerçek Qt koşusuyla doğrulanmadı (aşağıya bakın). Aday giriş, kanıt,
  sınırlar ve kalan boşluk bu checkpoint ve evidence JSON'unda kayıtlıdır.
- QT KABULÜ: PENDING. `--smoke-export` Zinciri `--smoke-inference` + gerçek
  inference config + tam dosya ön geçişi gerektirir; bu oturum model/CIHAZ
  kullanmadı (sahip onayı yok), dolayısıyla hiçbir gerçek Qt koşusu yapılmadı ve
  hiçbir Qt PASS iddia edilmez. Koordinatörün çalıştıracağı kapı (sahip config
  ile): `python3 -B portable/shell/qt_spike.py --python <python> --bridge <tihulu-playback-bridge>
  --media <fixture> --smoke --smoke-inference --inference-config <config.json>
  --smoke-fullfile --smoke-export`.
- Son bağımsız inceleme ve CI ayrı kapılar; kurulum/merge/release HOLD devam ediyor.

## CP88 — adlandırılmış AI yapılandırma profilleri (ai.profiles) sunucu tarafı

- Donmuş tabanda AI profilleri DOC_ONLY'dir (uygulama yok); aday tarafında
  profil YÜZEYİ mevcut doğrulanmış alanlarla sınırlı olarak eklendi.
- Uygulama notu: ilgili iki ajan oturumu (Nemotron 550B) sağlayıcı hız
  sınırına (HTTP 429) takıldı; host WIP'i (doğrulayıcılar + profil deposu)
  koordinatör tarafından incelenip TAMAMLANDI (rota + testler + belge).
  Bu koordinatör tamamlaması şeffaf biçimde kayda geçti.
- Sözleşme: profil payload'ı TAM olarak gönderilmiş `AnalysisConfig` alan
  kümesidir (ikinci şema yok); `validate_profile` gönderilmiş
  `validate_analysis_config` çağrısına devreder — profil, eşdeğer doğrudan
  yapılandırma kabul edilirse kabul edilir. Kimlik medyayı yeniden
  yönlendiremez (`bad_media`), GPU/NPU seçimi reddedilir (`bad_device`),
  ad sınırlı (`bad_profile_name`, başta/sonda ayırıcı yok), en fazla 8
  profil (`too_many_profiles`), varsayılan profil silinemez
  (`default_profile`).
- Profil SEÇİMİ hiçbir şeyi başlatmaz/devredmez: gelecek spawn'ları
  etkiler, canlı oturum kimliği ve kuyrukları değişmez; varsayılana dönüş
  host yapılandırmasını değer değer geri yükler (testle kanıtlandı).
- Taşıma: `POST /api/analysis/profiles` (kendi 2048 bayt gövde sınırı;
  çerçeveleme disiplini AYNI) + `GET /api/analysis/profiles` (yalnız ad
  listesi ve etkin seçim — payload/model/yol asla dönmez). Payload 256
  baytlık analiz komut gövdesine sığmadığı için AYNI uç noktaya
  zorlanmadı; küresel sınır yükseltilmedi.
- Testler: 6 yeni NamedProfileTests (gerçek bridge + gerçek HTTP + fixture):
  create/select/default round-trip, payload'nin HTTP'ye dönmemesi,
  update/delete sınırları, 8 profil + kötü ad/başka medya/GPU/fazla anahtar
  reddi, katı gövde şekli, bilinmeyen alt yol 404. Host süiti 193/193,
  21 aşamalı kapı PASS, guard exit 3 / 120 engel değişmedi.
- Kayıt defteri: `ai.profiles` satırı hâlâ MISSING — PARTIAL'e geçiş için
  kilitli fixture harness'i (PARTIAL başına bir fixture) aynı CP83 kuralı
  gerektirir; bu tur yalnızca sunucu tarafı + HTTP kabulü kanıtlandı.
  Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP89 — ölçülebilir altyazı gecikmesi (captions.latency): isteğe bağlı, sınırlı, sahip proseslerinde

- Donmuş tabandaki `performance_lab.py` bir YEREL dosyada açık kıyaslama
  yapar, engel önerisi üretir ve mevcut tamponu ASLA düşürmez. Aday taraf
  bu turda ÖLÇÜM altyapısını ekledi; kıyaslama/tampon önerisi ayrı bir
  kapsamdır (kayıtta belirtildi).
- Uygulama notu: ilgili ajan oturumları sağlayıcı hız sınırına (HTTP 429 /
  kota) takıldı; hayatta kalan worker+host WIP'i koordinatör tarafından
  incelenip TAMAMLANDI (eksik testler, iki gerçek boşluk: ekstra anahtar
  kabulü ve boş ölçüm bölümünde None) — bu şeffaf biçimde kayda geçti.
- Sözleşme: `--latency` açık seçimli (her iki backend, her iki mod; indirme
  yok). HER yanıta/parça satırına üç eklemeli alan gelir: `decode_ms`,
  `infer_ms`, `total_ms` — hepsi bu sahip prosesinde `time.monotonic` ile
  ÖLÇÜLEN tam milisaniye süreleri, u32 ondalık dizgileri; hiçbiri duvar
  saati, toplamı veya tahmini değildir. Hiç çalışmayan aşama gerçek "0"
  rapor eder. Bayrak olmadan yanıtlar donmuş şemayla BAYT BAYT aynıdır.
- Host: `valid_latency_fields` yanıt anahtar kümesini donmuş veya
  donmuş+üçlü olarak zorunlu kılar (kısmi/hatalı/taşan/komşu anahtar =
  `worker_protocol`, onarım yok); tam-dosya anlık görüntüsüne eklemeli
  `latency` bölümü eklendi (worker'ın kendi üçlüsü + host'un yayın
  gecikmesi `publish_ms` + bounded örnek sayısı). Pencere modu ASLA istemez:
  donmuş pencere yanıt şeması bilinmeyen alanı kapalı reddeder.
- Eksik bulgular kapatıldı: (1) doğrulayıcı ekstra komşu anahtarı
  geçiriyordu — artık tam küme zorunlu; (2) boş ölçüm bölümü `None`
  dönüyordu — artık `{}`. Testler: worker 88 (6 yeni), host 99 (6 yeni),
  21 aşamalı kapı PASS, guard exit 3 / 120 engel değişmedi.
- Kayıt defteri: `captions.latency` satırı bu turda UNVERIFIED olarak
  KORUNDU — PARTIAL'e geçiş CP83 kuralı gereği fixture gerektirir; ölçüm
  altyapısı kanıtlandı, tampon önerisi/donanım kabulü hayır.
  Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP90 — salt-okunur AI hazırlık raporu (ai.diagnostics)

- Donmuş tabandaki `ai_diagnostics.py` "şu an TV kullanıcısı için ASR
  donanım/model hazırlığı" raporudur; açıkça RF erişimi, model indirme,
  ağırlık yükleme veya çıkarım YAPMAZ ve ALGILANAN donanımı çalışan bir
  backend olarak SUNMAZ. Aday taraf aynı sözleşmeyi taşır.
- Uygulama notu: ilgili ajan oturumu raporu kesilmiş biçimde bitti; WIP
  koordinatörce incelenip tamamlandı (rota + kontrolör + gerçek HTTP
  testleri) — şeffaf kayıt.
- Sözleşme: `GET /api/analysis/diagnostics` (mevcut origin kapısı; komşu
  yollar 404). Rapor sabit bir politika cümlesi + ETKİN yapılandırma +
  DÜRÜST varlık bilgisi içerir: `backend_requested`, `device_requested`,
  `asr_enabled`, `analysis_status`, `model_present`, `detected_devices: []`.
  Algılanan donanım ASLA çalışan backend olarak rapor edilmez; model içeriği
  okunmaz/hashlenmez; özel yol ASLA dönmez (testle kanıtlandı). Erişilemeyen
  model yokluğu (`False`) ile erişilemeyen yanıt (`None`) ayrıdır.
- Testler: 4 yeni gerçek HTTP testi (bounded anahtar kümesi, politika,
  özel yol sızıntısı yok, gerçek model varlığı + donanım iddiası yok,
  yanlış köken/eksik başlık reddi, komşu yol 404). Host 103/103, server
  33/33, 21 aşamalı kapı PASS, guard exit 3 / 120 engel değişmedi.
- Kayıt defteri: `ai.diagnostics` satırı bu turda UNVERIFIED olarak
  KORUNDU — CP83 kuralı gereği fixture gerektirir; kurulum/merge/release
  HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP91 — browser format estimates (`media.codecs`)

The shipped player queries its media element once at startup for each of four
fixed MIME/codec combinations. The panel qualifies “can” as probable and
distinguishes a reported negative from an unavailable estimate. Switching UI
language reuses the answers. No file is opened or played by this panel.

The full Node UI suite passed (725/725), including two new capability tests.
These exercise the query contract, not decoding. Only generated WAV playback
had prior evidence. Baseline remains UNKNOWN (`no_source_evidence`); registry
candidate remains UNVERIFIED under the CP83 fixture rule.
Evidence: `evidence/format-capabilities-20261203.json`.

## CP92 — dürüst codec/biçim yetenek raporu (media.codecs): canPlayType üç durumu, kesinlik yok

- Donmuş tabandaki `media.codecs` satırı "sahibin güvendiği codec matrisi"
  (MKV/HEVC/audio biçimleri) ister; baseline UNKNOWN, aday öncesinde
  "no codec matrix; only a generated WAV was exercised".
- KAPSAM: yalnızca `portable/ui/{state.js,app.js,index.html}` + yeni
  `portable/ui/media-codecs.test.js` + bu checkpoint + kanıt JSON'u +
  kayıt defterinin TEK `media.codecs` satırı. ASR/çeviri, altyazı,
  görünüm, oynatma listesi ve ses/sessiz (CP62/CP77) yolları
  DEĞİŞMEDİ; `media-audio.js` bu turda ELLE SÜRÜLMEDİ.
- SÖZLEŞME: FİXED ve SINIRLI bir kap/kodek çifti listesi (13 çift: MP4/H.264,
  MP4/HEVC, WebM/VP9+VP8, MKV, QuickTime, Ogg/Theora, MP4/AAC, MP3, WAV,
  FLAC, Ogg/Vorbis, WebM/Opus) YALNIZCA gönderilen `<video>` öğesinin kendi
  `canPlayType` yanıtına sorulur: 'probably' → can, 'maybe' → maybe, '' →
  cannot. API yok / hata atan setter / spesifikasyon dışı yanıt → UNKNOWN — hiçbir
  durum kesinlik veya oynatma garantisine çevrilmez. Dosya ASLA
  açılmaz/yoklanmaz/dönüştürülmez (remux yok); öğe başlangıçta BİR kez
  sorulur, tekrar sorma yalnızca açık Recheck ile olur (zamanlayıcı/kaynak
  olayı tetiklemez). Rapor KAYNAĞDAN BAĞIMSIZDIR: kaynak değişimi onu
  silmez; durum dili JSON-güvenli ve sınırlıdır (satır/yanıt üst sınırları).
- ARAYÜZ: `#codec-report` paneli — satır listesi gizli/boş başlar, her satır
  `textContent` ile kurulur (innerHTML yok), her etiket gönderilen en/tr/de
  kataloğundan okunur; hiç yanıt yoksa dürüst boş satır yazılır.
- Testler: yeni gerçek suite `media-codecs.test.js` 30 test (0 fail / 0 skip):
  canPlayTypeToSupport üç durum + spesifikasyon dışı yanıt UNKNOWN, donmuş
  sınırlı suite, probe dizgileri, setCodecReport sınır/sağlama/derin klon/tam
  tur, app.js kaynak sözleşmesi (tek canPlayType çağrı, try/catch, fetch/oynatma/
  transcode YOK), index.html panel sözleşmesi, komşu yolların dokunulmazlığı.
  Tüm UI suite: 723 → 755 PASS (0 fail, 0 cancelled, 0 skipped);
  `node --check` her modül için ayrı OK; koruma suite 40/40 PASS.
- EŞ ZAMANLI ÇALIŞMA (şeffaf not): AYNI worktree'ta paralel bir oturum
  aynı `media.codecs` özelliği için CP91'alt başka bir yüzey gönderdi
  (`media-audio.js` içinde `formatCapabilityReport` — 4 sorgu,
  can/maybe/cannot/unavailable + `format.*` katalog + `<details>` panel +
  `format-capabilities.test.js` + `format-capabilities-20261203.json`).
  O çalışma SİLİNMEDİ ve değiştirilmedi; bu CP92 yüzeyi koordinatörün
  bana atadığı uygulamanın tamamıdır. İki yüzey birlikte duruyor ve 755/755 geçiyor;
  TEK bir yüzeyde birleştirme KOORDİNATÖRE aittir (bu kayıtta ve kanıt
  JSON'ında şeffaf biçimde duruyor).
- Kayıt defteri: `media.codecs` aday satırında entrypoint + evidence alanları
  bu turda DOLDURULDU (iki yüzeyin kanıtları birlikte); statü UNVERIFIED
  olarak KORUNDU — PARTIAL CP83 kuralı gereği `portable/preservation/
  data_fixtures/` altında tam olarak bir fixture ister (bu turun kapsamı
  dışında) ve gerçek tarayıcı kabulı da yapılmadı. guard `--check` ok:true,
  koruma suite 40/40 PASS, 18 PARTIAL / 4 UNVERIFIED / 37 MISSING değişmedi.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP93 — media.codecs TEK yüzey birleşimi (koordinatör)

- DURUM: CP91 (4 sorguluk `formatCapabilityReport` helper'ı — `media-audio.js`
  içinde — + `<details>` panel + `format.*` katalog + 2 test) ve CP92 (durum
  kayıtlı 13 çiftli canPlayType raporu + `#codec-report` paneli + 30 test)
  aynı özelliğe ait İKİ yüzey olarak yan yana duruyordu; ikisi de 755/755
  süitede geçiyordu. Koordinatör ataması: TEK yüzey.
- KARAR: CP92 yüzeyi tutuldu — sahibin codec matrisine uyan 13 çift, state.js
  kaydı (satır/yanıt üst sınırları, sağlama, derin klon), kaynaktan bağımsız
  rapor, açık Recheck, dürüst dört durum (can/maybe/cannot/unknown).
  CP91 yüzeyi GERİ ÇEKİLDİ: helper + 4 sorgu, `<details>` panel, `format.*`
  kataloğu (en/tr/de), app.js kablosu (import/element/STATIC_LABELS/applyLanguage/
  init) ve `format-capabilities.test.js` kaldırıldı; `media-audio.js` CP91
  öncesi haline döndü — ses denetimleri (CP62/CP77) ETKİLENMEDİ.
- CSS BOŞLUĞU KAPANDI (CP91 incelemesinin bulgusu): `codec-row*` ve
  `codec-can/maybe/cannot/unknown` sınıfları gönderilen styles.css'ye eklendi
  (açık + koyu tema); rapor satırları tıklanabilir GÖRÜNMÜYOR (cursor/hover
  nötrelendi, liste numaralandırması kaldırıldı).
- KAPSAM DIŞI: hiçbir dosya açılmaz/yoklanmaz/dönüştürülmez; kurulum/merge/
  release/donanım/HOME verisi dokunulmadı; registry bayrakları çevrilmedi.
- Test sonuçları (koordinatör, `ead5597`): tam UI süiti 753/753 PASS
  (755 − CP91'in 2 testi), `node --check` her UI modülü OK, koruma suite
  40/40 PASS, guard `--check` ok:true exit 0 / `--require-ready` exit 3
  (120 engel), `portable/check.py` tüm aşamalar PASS.
- Kayıt defteri: `media.codecs` reason alanı CP93 birleşimini yansıtıyor;
  statü UNVERIFIED KORUNDU (CP83 fixture kuralı). CP91 kanıt JSON'u TARİH
  olarak duruyor (silinmedi); satırın evidence listesinden silinen test
  dosyası çıkarıldı.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP94 — Windows CI: CRLF'e duyarlı kaynak sözleşmesi onarımı (audio-track)

- BULGU: CP93 push'undan sonra Windows x64 CI kırmızı (Linux/macOS yeşil):
  `ui-tests` 752/753 — `audio-track.test.js` "the collect and the apply are
  BOUNDED at MAX_AUDIO_TRACKS" iddiası düştü. Yerelde CRLF simülasyonuyla
  (worktree'e dokunmadan /tmp kopyada) aynı tek hata üretildi.
- KÖK NEDEN: depoda `.gitattributes` yok; Windows checkout (git autocrlf)
  kaynakları CRLF'a çevirir. Testin `/\n\s+MAX_AUDIO_TRACKS,\n/` deseni
  virgülden hemen sonra `\n` arıyor; CRLF'de orada `\r\n` bulunuyor.
  Bu CP77 (7b66140) çalışmasından gelen latent hata — CP93 değişikliği değil.
- ONARIM: desen CRLF-tolerant yapıldı (`\r?\n\s+MAX_AUDIO_TRACKS,\r?\n`).
  Tüm test dosyaları tarandı: diğer tüm desenler (`\s*\n\s*` veya `\n`
  alt-dizge arayanlar) CRLF'de de uyuşuyor; tekil kırık nokta buydu.
- DOĞRULAMA: CRLF simülasyonu 753/753 PASS, gerçek süit (LF) 753/753 PASS.
  registry/guard/check.py kapsamı bu commit ile değişmedi (yalnız test
  dayanıklılığı); HOLD/120 engel/kurulu uygulama ve sahip verisi korunuyor.

## CP95 — Windows CI: host full-file test bekleme sabrı (worktree kapsamı notu)

- BULGU: CP94 (CRLF) ile Windows ui-tests geçildikten sonra check.py
  (fail-fast) bir sonraki aşamada düştü: `host-real-rust-tests` — 203 test,
  2 hata: `test_word_response_line_accepts_256_full_length_words`
  "fullfile status ready not reached". Bu hata daha önce ui-tests arkasında
  GİZLİYDİ (CP93 push'una kadar Windows hiç bu aşamaya ulaşmıyordu).
- KÖK NEDEN: test GERÇEK Rust worker'ı 256 tam uzunlukta kelimeyle (~100 KB
  yanıt satırı) çalıştırır; varsayılan 8 sn bekleme Linux üzerinde ayarlı,
  Windows'ta süreç/pipe daha yavaş. Protokol hatası DEĞİL (aşırsız/eskimiş
  satır yine "error" ile kapalı başarısız oluyor) — yalnızca zaman aşımı.
- ONARIM: yalnız bu iddianın bekleme süresi 30 sn'ye çıkarıldı (aynı dosyada
  önseli var: satır 2181 timeout=30.0). Ürün/worker zaman aşıımları DEĞİŞMEDİ.
- DOĞRULAMA: test yerelde OK; host suite 150 test OK; `check.py` tüm aşamalar
  PASS. UI süiti, guard (exit 3 / 120 engel), koruma suite etkilenmedi.
- Not: worktree yolu `/home/horseman/tihulu apps open code/media stable first/
  media-acceptance-fixes/worktrees/portable-next`; shell aracının `workdir`
  parametresi kesintili iletildiğinden komutlar `cd A || cd B` fallback'iyle
  koşuldu. Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi
  değişmedi.

## CP96 — Windows CI: scripted worker LF emission (CP95 düzeltmesi)

- CP95 DÜZELTMESİ: CP95'teki teşhis "yavaş süreç/timeout" Yanlış'tı;
  30 sn bekleme yamaması geri alındı. CI günlüğü asıl hatayı gösterdi:
  `status: error, error: worker_oversized` — ANINDA reddi, zaman aşımı değil.
- KÖK NEDEN: testin betik worker'ı (FULLFILE_CHILD) satırları metin modunda
  `sys.stdout.write(... + "\n")` ile yazıyor. Windows metin modu pipe'da
  `\n` -> `\r\n` çevirir; host'un kanonik form kontrolü
  (`json.dumps(response) + "\n"` ile bayt bayt eşitlik) CRLF satırını
  reddedip `worker_oversized` üretiyor. Protokol pini LF'dir (analysis.py
  "Pinned json.dumps + LF") — ihlal eden TEST WORKER'ıydı, ürün değil.
- ONARIM (test kapsamı): FULLFILE_CHILD artık satırları BAYT düzeyinde
  yazıyor (`sys.stdout.buffer.write((payload + "\n").encode("ascii"))`) —
  3 yazım noktası tek `emit()` altında. padding modu (newlinesiz, kasıtlı)
  değişmedi. Host/worker zaman aşıımları ve protokol pini DEĞİŞMEDİ.
- DOĞRULAMA: test OK (iki alt senaryo); host suite 150 OK; child çıktısı
  doğrudan denetlendi: 115.454 bayt, hiç CR yok, her satır kanonik
  `json.dumps + LF`; `check.py` tüm aşamalar PASS. UI/guard/koruma suite
  etkilenmedi; guard exit 3 / 120 engel, HOLD korunuyor.

## CP97 — kayıt defteri doğruluk turu: üç MISSING satırı UNVERIFIED (aday yüzeyler ZATEN gönderilmiş), 2026-12-04

- KAPSAM: yalnızca `docs/portable-next/feature-preservation.json` (üç satır),
  bu checkpoint ve üç YENİ kanıt JSON'u
  (`docs/portable-next/evidence/{srt-export,ai-profiles,ai-settings}-cp97-20261204.json`).
  `portable/**` altında HİÇBİR dosya değişmedi: kod yok, test yok, fixture yok;
  bu bir doğruluk turudur, yeni yüzey değildir.
- BULGU: üç satırda aday `entrypoint`/`evidence` boş ve statü MISSING idi
  ("no SRT sidecar or MKV remux source" / "no AI-profile source" /
  "no settings surface; CLI flags only"), oysa yüzeyler ve onları çalıştıran
  testler ZATEN gönderilmişti:
  * `subtitles.srt.export` — `portable/ui/state.js` içinde `buildSrtExport`
    (saf, bellekte SRT serileştirici), `portable/ui/app.js` içinde
    `handleExportSrt` + click kablosu, `portable/ui/index.html` içinde
    `#export-srt-btn`/`#export-srt-status`; test
    `portable/ui/srt-export.test.js` (20 test). Ayrıntı: YALNIZCA gönderilmiş
    tam dosya altyazı anlık görüntüsü serileştirilir — hiçbir cue uydurulmaz,
    onarılmaz veya getirilmez; bozuk/ters/sıfır uzunluklu/boş metinli cue
    DÜŞÜRÜLÜR (onarılmaz), numaralandırma bellekte 1..N'dir ve host `cue_id`
    asla yansıtılmaz; zamanlar cue'un kendi `start_ms`/`end_ms` değerlerinden
    gelir; blok sahteciliği kaçırılamaz (metindeki boş satır ve gömülü `-->`
    kaçırılır, gönderilmiş parser aynı cue'ları geri okur); serileştirici
    KENDİ BİR sınır EKLEMEZ (5000 cue'luk sınır testi) — anlık görüntü zaten
    `analysis-client.js` sınırında gelir; ön geçiş READY değilse veya kuyruk
    boşsa dışa aktarma ÇALIŞMAZ; uygulama hiçbir yol seçmez, sidecar yazmaz,
    remux teklif etmez — tarayıcı indirme dışındaki her şey kapalıdır.
  * `ai.profiles` — 287b6d8 ile gönderilen SUNUCU tarafı yüzey:
    `portable/host/analysis.py` (PROFILE_KEY_SET/PROFILE_NAME/MAX_PROFILES,
    `validate_profile_name`/`validate_profile`, `profile_snapshot`/`_create`/
    `_update`/`_delete`/`_select`) ve `portable/host/server.py`
    (`/api/analysis/profiles` GET+POST, `MAX_PROFILE_BODY_BYTES` 2048, origin
    korumalı); test `portable/host/test_analysis.py::NamedProfileTests`
    (6 test; `test_analysis.py` tamamı 103, `portable/host` 203). Yüzey
    HOST-ONLY'dur: `portable/ui` altında hiçbir profil dosyası/demeti yoktur
    (`analysis-client.js` profil rotası da tanımaz) — bu kayıtta açıkça
    yazılır, UI paritesi İDDİA EDİLMEZ.
  * `ai.settings` — CP86 ile gönderilen SALT OKUNUR panel:
    `portable/ui/index.html` (`#ai-settings-panel` ve sabit alt kimlikleri),
    `portable/ui/state.js` (`deriveAiSettings` + donmuş satır/alan/değer
    sözlüğü/değişim/kilit kümeleri), `portable/ui/app.js`
    (`renderSettingsRows(deriveAiSettings(aiSettingsSnapshots()))` kablosu)
    ve var olan iki uç noktayı okuyan gönderilmiş
    `portable/ui/analysis-client.js`; test `portable/ui/ai-settings.test.js`
    (31 test). Panel YENİ rota, POST, form, parola, belirteç veya yol alanı
    eklemez; satır yalnızca uç noktası GERÇEKTEN yanıtladığında değer gösterir,
    aksi halde `not_checked`; özel miras anahtarları ve sunucu aygıt/işçi
    bayrakları "kilitli" olarak yazılır, hiçbiri değer göstermez.
- KAYIT DEĞİŞİKLİĞİ (tam olarak üç satır): her üç satırda aday `entrypoint`
  ve `evidence` GERÇEK gönderilmiş dosyalarla dolduruldu, `reason` yeniden
  yazıldı (200 karakter sınırı, satırsonu yok; biri tam sınırda 200) ve statü
  MISSING → UNVERIFIED yapıldı. `data_fixture_verified` üç satırda da false
  KALDI; PARTIAL/PRESERVED terfi YAPILMADI; `baseline_identity_verified` ve
  `runtime_parity_verified` false KALDI.
- CP83 BEKLEYİŞ NOTU: sahibin "doğrulanmış fixture'lar artık engel saymasın"
  şeması geliştirme kararı HÂLÂ BEKLEMEDE; bu nedenle bu tur YALNIZCA
  MISSING → UNVERIFIED yapar. PARTIAL için `portable/preservation/**` altında
  satır başına tam olarak bir veri fixture'ı ve gerçek (sahip/tarayıcı veya
  Qt) kabulü gerekir; bu turda hiçbir fixture EKLENMEDİ.
- DOĞRULAMA (hepsi bu worktree'ta, baş HEAD `c19aa8c`):
  `node --check` her UI modülü için AYRI AYRI OK (tek komutla değil, dosya
  dosya); `node --test portable/ui/*.test.js` → 753 test / 141 suite, 753 pass,
  0 fail, 0 cancelled, 0 skipped, 0 todo (411.7 ms);
  `node --test portable/ui/srt-export.test.js` → 20 test, 20 pass, 0 fail
  (51.7 ms); `node --test portable/ui/ai-settings.test.js` → 31 test, 31 pass,
  0 fail (46.45 ms);
  `python3 -B -m pytest portable/host/test_analysis.py::NamedProfileTests -q`
  → 6 passed (0.19 s); `python3 -B -m pytest portable/host -q` → 203 passed
  (37.30 s); `python3 -B -m pytest portable/preservation -q` → 40 passed;
  `python3 -B portable/check.py` → `passed: true` (tüm aşamalar exit 0);
  guard `--check` → ok:true, exit 0 (18 PARTIAL / 7 UNVERIFIED / 34 MISSING);
  guard `--require-ready` → exit 3, 120 engel — engel listesi değişim öncesi
  ile BİREBİR AYNI (üç satır hem önce hem sonra `not_preserved` +
  `data_fixture_unverified` engelini üretiyordu, statü UNDVERIFIED olunca
  değişmedi).
- NE YAPILMADI: hiçbir kod/test/fixture/style dosyası değişmedi; hiçbir bayrak
  çevrilmedi; hiçbir satır PARTIAL veya PRESERVED yapılmadı; engel sayısı
  120'de kaldı; kurulum, merge, release, donanım, HOME/sahip verisi ve ayar
  değişikliği YOK. Commit ve push koordinatör talimatıyla bu değişikliği
  içeren TEK commit (İngilizce mesaj) ile `feat/portable-next`'e yapılır;
  commit SHA ve 3 platformlu CI sonucu ayrıca rapor edilir.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP98 — ikinci kayıt defteri doğruluk turu: asr.word.cues UNVERIFIED + captions.latency satırı gerçek yüzeyle dolduruldu, 2026-12-04

- KAPSAM: yalnızca `docs/portable-next/feature-preservation.json` (tam olarak iki
  satır), bu checkpoint ve iki YENİ kanıt JSON'u
  (`docs/portable-next/evidence/{word-cues,captions-latency}-cp98-20261204.json`).
  `portable/**` altında HİÇBİR dosya değişmedi: kod yok, test yok, fixture yok,
  stil dosyası yok; bu bir doğruluk turudur, yeni yüzey değildir.
- BULGU 1 — `asr.word.cues`: satır MISSING idi (CP85 gerekçesi: "locked fixture
  harness needs one data fixture per PARTIAL row"), oysa yüzey ZATEN
  gönderilmişti ve test ediliyordu. Gönderilmiş kaynak: CP85 yüzeyi
  `portable/analysis/worker.py` (açık `--word-times` bayrağı, varsayılan KAPALI;
  `_segment_words` sıkı doğrulayıcı; cue ile AYNI mutlak medya saatinde cue
  başına sınırlı `words[]` listesi ve kelime başına `start_ms`/`end_ms`/`text`
  üçlüsü; `MAX_WORDS` 256 / `MAX_WORDS_PER_SEGMENT` 64 / `MAX_WORD_TEXT_BYTES`
  400) ve `portable/host/analysis.py` (`valid_word`/`valid_words` host tarafı
  doğrulaması, `validate_analysis_config(word_times=)` yalnızca yerel CPU
  (`bad_word_times`/`bad_device`), yalnızca tam dosya komut satırına
  `--word-times`, `FULLFILE_MAX_WORDS` 32768 ve `too_many_words` kapanış kodu;
  pencere yolunun donmuş şeması değişmedi). Testler: `portable/analysis/
  test_worker.py` (WordLevel 14), `portable/analysis/test_worker_native.py`
  (-k Word: 14), `portable/host/test_analysis.py` (-k word: 12).
- BULGU 2 — `captions.latency`: satır statüsü UNVERIFIED ama aday
  `entrypoint`/`evidence` BOŞ ve gerekçe "no caption offset or buffer
  recommendation source" idi. Oysa commit 243244c ("opt-in bounded caption
  latency measurement on the whole-file route") ölçüm altyapısını ZATEN
  göndermişti: `portable/analysis/worker.py` (açık `--latency` bayrağı, her
  yanıt ve tam dosya chunk satırına `decode_ms`/`infer_ms`/`total_ms`; monoton
  milisaniye, u32 ondalık dize, duvar saati/asla toplam/tahmin YOK; hiç
  çalışmayan aşama gerçek `"0"`; bayrak yokken donmuş şekiller bayt bayt aynı)
  ve `portable/host/analysis.py` (`valid_latency_fields` sıkı doğrulama —
  kısmi/yanlış tipte/uzun/komşu anahtar `worker_protocol` ile KAPANIR;
  yalnızca tam dosya komut satırına `--latency`; anlık görüntüye ek
  `latency` bölümü: işçi üçlüsü + host'un kendi sınırlı `publish_ms`; boşta
  ölçüm boş nesne, `None` değil; pencere yolu asla istemez). Testler:
  `portable/analysis/test_worker.py` (`LatencyCliTests` + `LatencyMeasurementTests`
  birlikte 7), `portable/host/test_analysis.py`
  (`LatencyMeasurementHostTests` 6). Miras yüzeyin tampon ÖNERİ kısmı
  (performance_lab `recommend()`) port edilMEDİ — bu açıkça yazılır.
- KAYIT DEĞİŞİKLİĞİ (tam olarak iki satır):
  * `asr.word.cues` — statü MISSING → UNVERIFIED; gerekçe yeniden yazıldı (186
    karakter, satırsonu yok, sonu "UNVERIFIED under the CP83 fixture rule");
    kanıt listesine `docs/portable-next/evidence/word-cues-cp98-20261204.json`
    EKLENDİ (mevcut dört kanıt korundu).
  * `captions.latency` — statü UNVERIFIED DEĞİŞMEDİ; aday `entrypoint` GERÇEK
    gönderilmiş dosyalarla dolduruldu (`portable/analysis/worker.py`,
    `portable/host/analysis.py`); `evidence` gönderilmiş test dosyaları + bir
    yeni kanıt JSON'u ile dolduruldu; gerekçe gerçek yüzeyi anlatacak şekilde
    yeniden yazıldı (175 karakter, satırsonu yok).
  * Her iki satırda `data_fixture_verified` false KALDI; PARTIAL/PRESERVED
    terfi YAPILMADI; `baseline_identity_verified` ve `runtime_parity_verified`
    false KALDI.
- CP83 BEKLEYİŞ NOTU: sahibin "doğrulanmış fixture'lar artık engel saymasın"
  şeması geliştirme kararı HÂLÂ BEKLEMEDE; bu tur YALNIZCA satır doğruluğu
  (MISSING → UNVERIFIED ve boş aday alanlarının doldurulması) yapar. PARTIAL için
  `portable/preservation/**` altında satır başına tam olarak bir veri
  fixture'ı ve gerçek (sahip/tarayıcı veya Qt) kabulü gerekir; bu turda hiçbir
  fixture EKLENMEDİ.
- DOĞRULAMA (hepsi bu worktree'de, baş HEAD `073b874`):
  `node --check` her UI modülü için AYRI AYRI OK (tek komutla değil, dosya
  dosya); `node --test portable/ui/*.test.js` → 753 test / 141 suite, 753 pass,
  0 fail, 0 cancelled, 0 skipped, 0 todo (419.84 ms);
  `python3 -B portable/check.py` → `passed: true` (tüm aşamalar exit 0);
  guard `--check` → ok:true, exit 0 (18 PARTIAL / 8 UNVERIFIED / 33 MISSING);
  guard `--require-ready` → exit 3, 120 engel — engel listesi değişiklik
  ÖNCESİ ile BİREBİR AYNI (120 == 120, `not_preserved:asr.word.cues` +
  `data_fixture_unverified:asr.word.cues` ve `not_preserved:captions.latency` +
  `data_fixture_unverified:captions.latency` korundu);
  `python3 -B -m pytest portable/preservation -q` → 40 passed (0.82 s);
  `python3 -B -m unittest discover -s portable/analysis -p "test_*.py"` →
  172 test, 172 pass, 0 fail (3.976 s);
  `python3 -B -m unittest portable.analysis.test_worker -k WordLevel` → 14
  pass, 0 fail; `python3 -B -m unittest portable.analysis.test_worker_native
  -k Word` → 14 pass, 0 fail;
  `python3 -B -m unittest discover -s portable/host -p "test_analysis.py"` →
  103 test, 103 pass, 0 fail (24.054 s);
  `python3 -B -m unittest portable.host.test_analysis -k word` → 12 pass,
  0 fail; `portable.analysis.test_worker.LatencyCliTests` +
  `LatencyMeasurementTests` → 7 pass, 0 fail;
  `portable.host.test_analysis.LatencyMeasurementHostTests` → 6 pass, 0 fail.
- NE YAPILMADI: hiçbir kod/test/fixture/stil dosyası değişmedi; hiçbir bayrak
  çevrilmedi; hiçbir satır PARTIAL veya PRESERVED yapılmadı; engel sayısı
  120'de kaldı; kurulum, merge, release, donanım, HOME/sahip verisi ve ayar
  değişikliği YOK. Commit ve push koordinatör talimatıyla bu değişikliği
  içeren TEK commit (İngilizce mesaj) ile `feat/portable-next`'e yapılır;
  commit SHA ve 3 platformlu CI sonucu ayrıca rapor edilir.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP99 — üçüncü kayıt defteri doğruluk turu: ai.provision UNVERIFIED + ai.diagnostics satırı gerçek yüzeyle dolduruldu, 2026-12-04

- KAPSAM: yalnızca `docs/portable-next/feature-preservation.json` (tam olarak iki
  satır), bu checkpoint ve iki YENİ kanıt JSON'u
  (`docs/portable-next/evidence/{ai-provision,ai-diagnostics}-cp99-20261204.json`).
  `portable/**` altında HİÇBİR dosya değişmedi: kod yok, test yok, fixture yok,
  stil dosyası yok; bu bir doğruluk turudur, yeni yüzey değildir.
- BULGU 1 — `ai.provision`: satır MISSING idi, aday `entrypoint`/`evidence` BOŞ ve
  gerekçe "no starter-provisioning source" idi. Oysa gönderilmiş arayüz,
  `ai.provision`'a eşlenen bir offline-AI eşlikçisi HAZIRLIK (readiness)
  panelini ZATEN taşıyor: `portable/ui/index.html`
  (`#ai-readiness-panel` — whisper ve Argos satırları, açık Yeniden-kontrol
  düğmesi, dürüst durum satırı, gönderilmiş kısıtlama notu),
  `portable/ui/analysis-client.js` (`ReadinessPanel` sınıfı + `assessReadiness`
  saf karar katmanı, mevcut tek `AnalysisClient` üzerinde; sabit kısa kodlarla
  present/absent/ready/unconfigured/error/unknown; hiç kullanılmamış başlangıç
  anlık görüntüsü asla gözlem sayılmaz; taşıma/timeout hataları asla "absent"
  demez) ve `portable/ui/app.js` (panel AYNI istemciye bağlanır, yalnızca
  readiness satırları yeniden çizilir, ASR başlat kapısı dürüst gerekçeyi
  taşır). Panel YALNIZCA YAYINLAR: mevcut host uç noktalarının bildirdiği
  whisper-cpp çalışma-zamanı + model ve Argos yapılandırmasını raporlar;
  hiçbir şey kurmaz, indirmez, hazırlamaz. Testler:
  `portable/ui/readiness-panel.test.js` (33) ve
  `portable/ui/analysis-client.test.js` (21).
- BULGU 2 — `ai.diagnostics`: satır statüsü UNVERIFIED ama aday
  `entrypoint`/`evidence` BOŞ ve gerekçe "only a bounded shell measurement
  harness exists" idi. Oysa tam yolu gönderilmiş salt-okunur bir uç nokta var:
  `portable/host/server.py` (origin-gated `GET /api/analysis/diagnostics`; komşu
  yollar 404) ve `portable/host/analysis.py`
  (`AnalysisController.analysis_diagnostics()` — donmuş anahtar kümesi
  ok/policy/asr_enabled/analysis_status/backend_requested/device_requested/
  detected_devices/model_present; RF erişimi, indirme, model içeriği okuma ve
  çıkarım YOK; `detected_devices` HER ZAMAN boş, algılanan donanım asla
  çalışan backend olarak sunulmaz; `_model_present` yalnızca var/yokunulabilir
  okunabilirliğini raporlar, `None` = yanıtlanmadı, asla `False`-çalışıyor
  anlamına gelmez). Testler: `portable/host/test_analysis.py`
  (`ReadinessDiagnosticsTests`: 4).
- KAYIT DEĞİŞİKLİĞİ (tam olarak iki satır):
  * `ai.provision` — statü MISSING → UNVERIFIED; aday `entrypoint` gerçek
    gönderilmiş dosyalarla dolduruldu (`portable/ui/index.html`,
    `portable/ui/analysis-client.js`, `portable/ui/app.js`); `evidence`
    gönderilmiş test dosyaları + iki kanıt JSON'u ile dolduruldu; gerekçe
    yeniden yazıldı (174 karakter, satırsonu yok, sonu "UNVERIFIED under the
    CP83 fixture rule").
  * `ai.diagnostics` — statü UNVERIFIED DEĞİŞMEDİ; aday `entrypoint` gerçek
    gönderilmiş dosyalarla dolduruldu (`portable/host/server.py`,
    `portable/host/analysis.py`); `evidence` gönderilmiş test dosyası + iki
    kanıt JSON'u ile dolduruldu; gerekçe gerçek uç noktasını anlatacak şekilde
    yeniden yazıldı (167 karakter, satırsonu yok).
  * Her iki satırda `data_fixture_verified` false KALDI; PARTIAL/PRESERVED
    terfi YAPILMADI; `baseline_identity_verified` ve `runtime_parity_verified`
    false KALDI. Yüzeyler YALNIZCA okur/raporlar; provisioning, donanım
    algılama veya çalışan backend iddiası YAPILMADI.
- CP83 BEKLEYİŞ NOTU: sahibin "doğrulanmış fixture'lar artık engel saymasın"
  şeması geliştirme kararı HÂLÂ BEKLEMEDE; bu tur YALNIZCA satır doğruluğu
  (MISSING → UNVERIFIED ve boş aday alanlarının doldurulması) yapar. PARTIAL için
  `portable/preservation/**` altında satır başına tam olarak bir veri
  fixture'ı ve gerçek (sahip/tarayıcı veya Qt) kabulü gerekir; bu turda hiçbir
  fixture EKLENMEDİ.
- DOĞRULAMA (hepsi bu worktree'de, baş HEAD `e1570f0`):
  `node --check` her UI modülü için AYRI AYRI OK; `node --test
  portable/ui/readiness-panel.test.js` → 33 test / 3 suite, 33 pass, 0 fail;
  `node --test portable/ui/analysis-client.test.js` → 21 test / 4 suite, 21
  pass, 0 fail; `node --test portable/ui/*.test.js` → 753 test / 141 suite,
  753 pass, 0 fail, 0 cancelled, 0 skipped, 0 todo (399.27 ms);
  `python3 -B portable/check.py` → `passed: true`;
  guard `--check` → ok:true, exit 0 (18 PARTIAL / 8 UNVERIFIED / 33 MISSING);
  guard `--require-ready` → exit 3, 120 engel (değişiklik ÖNCESİ ile aynı);
  `python3 -B -m pytest portable/preservation -q` → 40 passed (0.79 s);
  `python3 -B -m unittest portable.host.test_analysis.ReadinessDiagnosticsTests
  -v` → 4 test, 4 pass, 0 fail (0.091 s);
  `python3 -B -m unittest discover -s portable/host -p "test_analysis.py"` →
  103 test, 103 pass, 0 fail (24.027 s).
- NE YAPILMADI: hiçbir kod/test/fixture/stil dosyası değişmedi; hiçbir bayrak
  çevrilmedi; hiçbir satır PARTIAL veya PRESERVED yapılmadı; engel sayısı
  120'de kaldı; kurulum, merge, release, donanım, HOME/sahip verisi ve ayar
  değişikliği YOK. Commit ve push koordinatör talimatıyla bu değişikliği
  içeren TEK commit (İngilizce mesaj) ile `feat/portable-next`'e yapılır;
  commit SHA ve 3 platformlu CI sonucu ayrıca rapor edilir.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP100 — tv.hardware.panel: dürüst donanım envanteri (tek yüzey, iki oturum birleşimi)

- ÖZELLİK: donmuş tabandaki donanım sekmesi (`native_hardware_tab.h`) için
  tarayıcıda DÜRÜST tek yüzey: mevcut uç noktaların ZATEN yayınladıklarını
  yansıyan salt-okunur panel. Canlı iki satır (whisper-cpp çalışma zamanı,
  Argos çevirisi) gönderilen readiness etiketlerinden okunur; tuner/radyo/
  hızlandırıcı satırları SABİT beyandır ("bu prototipte uygulanmadı" /
  "burada algılanmadı") — algılama ASLA uydurulmaz, algılanan donanım hiçbir
  zaman çalışan backend olarak sunulmaz. Panel kendi isteğini YAPMAZ: hazırlık
  yayını render'ı sürükler, yenileme yalnızca hazırlık yüzeyinin açık
  Re-check'idir; zamanlayıcı/yoklama yok. `analysis-client.js` DEĞİŞMEDİ.
- İKİ OTURUM ÇAKIŞMASI (şeffaf kayıt): aynı özellik için koordinatör ve bir
  eş ajanı AYNI worktree'ta paralel çalıştı (biri registry tabanlı
  `HARDWARE_ROWS` tasarımı, biri hazırlık-yansıması tasarımı). Ajan durduğunda
  kendi çalışmasını hiç test etmeden raporladı; koordinatör TEK yüzeyde
  birleştirdi: tam kablolu ve kapılardan geçen yüzey (bu kayıt) tutuldu,
  diğer oturumun state.js bölümü ve gölgeleyen katalog girişleri kaldırıldı
  (kendi önerisi de buydu); onun kurtarılabilir çalışması
  `/tmp/opencode/cp100-forensics/` altında duruyor. Hiçbir iş sessizce
  atılmadı. Bu, CP91/CP92/CP93 çift-yüzey dersinin uygulanmasıdır.
- Testler: yeni `hardware-panel.test.js` 14 test (katalog paritesi en/tr/de,
  panel sözleşmesi, sabit satır sınırı, canlı satır kaynak sözleşmesi, DOM
  güvenliği, fetch/oynatma/zamanlayıcı YOK, müşteri dokunulmaz, komşular
  değişmedi). Tam UI suite: 753 → 767 PASS (0 fail). CRLF simülasyonu
  (Windows checkout biçimi): 767/767. `check.py` passed:true; koruma suite
  40/40; guard `--check` ok:true, `--require-ready` exit 3 / 120 engel.
  `language-catalog.test.js`ye tek satır eklendi: 'hardware.heading' Almanca
  gerçek eşanlamlı (Hardware) — gönderilen COGNATE_IN_DE istisna listesi
  kullanıldı (tr gerçek çeviri: Donanım).
- Kayıt defteri: `tv.hardware.panel` satırı UNVERIFIED (entrypoint + evidence
  dolduruldu, reason 167 karakter); `data_fixture_verified` ve global
  bayraklar false KALDI; PARTIAL/PRESERVED terfi yok; fixture eklenmedi.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP101 — asr.queue.integrity: çevrimdışı kuyruk bütünlüğü (üç sözleşme taşındı)

- Amaç: `asr.queue.integrity` için "no TS integrity/continuity source"
  gerekçesini karşılayan GERÇEK bir çevrimdışı aday yüzeyi. Eş çift:
  yazan Step5 Preview, inceleyen Nemotron 550B; ajanlar koordinatör
  talimatıyla commit/push, registry ve donanım dışında kaldı.
- Taşınan üç donmuş sözleşme (`7821769…` birebir doğrulandı):
  `CaptionPacketGuard` (yan kopya paket süzgeci), `TransportContinuityMeter`
  (salt-okunur süreklilik ölçer) ve `accepted_whisper_segments` +
  `strip_test_page_artifact` (çözme-sonrası kapı). Ek olarak
  `CaptionQueueIntegrity` bu ikisini donmuş okurun sınırlı alım döngüsünde
  birleştirir: ölç, süz, biriktir, ağır hasarlı klibi TAMAMEN at
  (critical_gaps>=3 / invalid>=12). Donmuş sabitler captions_overlay.py
  okuyucusundan: 300 paket, 24 MiB tampon, klibi keserken guard SIFIRLANMAZ.
- Testler: yeni 59 test — sözleşme, PARİTE (aynı sentetik akış donmuş blob ve
  aday modüle beslenip keepte edilen bayt, sayaçlar, snapshot'lar, kabul
  edilen nesnelerin kimliği ve ret nedenleri birebir) ve dürüstlük testleri.
  Analiz suite 172 → 231 OK; host 203 OK; UI 767/767; `check.py` passed;
  guard `--check` ok. Paritenin boş olmadığı 3 kasıtlı mutasyonla kanıtlandı.
- Sağlıklı sınır (Nemotron raporu): bu bir ÇEVRİMDIŞI sözleşme yüzeyidir;
  gerçek DVB-T2 TS, gerçek Whisper davranışı ve gerçek yayın sesi ayrı
  sahip-yetkili kabul kapılarıdır (HOLD). Hiçbir donanım, model, kurulum,
  registry bayrağı, HOME verisi, merge/release veya git işlemi yapılmadı.
- Kayıt defteri: `asr.queue.integrity` satırı UNVERIFIED (entrypoint +
  evidence, gerekçe); `data_fixture_verified` ve global bayraklar false KALDI;
  PARTIAL/PRESERVED terfisi yok; fixture eklenmedi. Ağırlıklı ilerleme
  11,75/59 = %19,92. Kurulum/merge/release HOLD; kurulu uygulama ve sahip
  verisi değişmedi.

## CP102 — asr.singing: diyalog-odaklı ASR koşulu (çevrimdışı, eş çift)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (donmuş sözleşme
  önce raporlandı, yazım sonrası inceleme koordinatör doğrulamasına
  bırakıldı). Yazıcı ajan hiçbir git işlemi yapmadı; koordinatör tüm
  kapıları yeniden koştuktan sonra commit etti.
- Yüzey: `portable/analysis/singing.py` — donmuş `speech_focus.py`
  (`7821769…`, satır 22/33) sözleşmelerinin birebir portu: `DIALOGUE_FILTER`
  sabit dizgesi, `ffmpeg_audio_filter` (yalnızca diyalog önceliği ve
  müzik-transkripsiyon YOKsa argv parçası; boolean olmayan tercih donmuş
  ValueError ile reddedilir) ve üç sınırlı VAD profili. `ASRDecodeVariant`
  donmuş çağrıcı bağlantılarını birebir tekrar eder (CUDA türevi
  cuda_faster_whisper.py satır 371; CPU argv splice + diagnostics çifti
  captions.py satır 225/230-231).
- Dürüstlük: koşul NOT music/source separation notu korunur; hiçbir ses,
  ffmpeg süreci, model veya GPU başlatılmaz; stdlib dışı ithalat yok;
  donmuş blob yalnızca test referansıdır.
- Testler: 38 yeni test (sözleşme, donmuş-parite: 4 kombinasyon matrisi,
  169 komboluk boolean-dışı parite, 200 rastgele istek, hata-reddi, çapa
  doğrulama; dürüstlük). Yazıcının ilk koşusunda 2 testin (donmuş çağrıcı
  alıntısı ve kompozisyon dürüstlük sınırı) başarısız olduğu koordinatör
  tarafından doğrulandı; yazıcı düzeltti, koordinatör yeşil koşumu onayladı.
  Analiz suite 231 → 269 OK; host 203 OK; UI 767/767; `check.py` passed;
  guard `--check` ok.
- Kayıt defteri: `asr.singing` UNVERIFIED (entrypoint + evidence);
  `data_fixture_verified` ve global bayraklar false; PARTIAL terfisi yok.
  Ağırlıklı ilerleme 12/59 = %20,34. HOLD: gerçek Silero VAD davranışı,
  ffmpeg'in parçayı kabulü ve gerçek şarkı transkriptleri.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP103 — asr.speakers.sound: konuşmacı/ses olayı sözleşmeleri (eş çift + koordinatör testi)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (donmuş sözleşmeler
  `free_speakers.py`, `sound_event_captions.py`, `audio_classifiers.py`,
  `overlap_separation.py`, `speaker_market.py`, `captions.py` çıkarıldı).
  Üç ardışık yazar oturumu ve iki inceleyici oturumu model tarafından
  kesildi ("stream ended without finish_reason" / "model not available");
  koordinatör, ajanların kendi dosyalarına DOKUNMADAN yalnızca test
  dosyasını CP101/CP102 deseniyle yazdı. Uygulama yine de yazıcı ajanın
  dosyasıdır ve koordinatör onu yalnızca donmuş uyumu doğrulayarak düzeltti
  (aşağıya bakın).
- Yüzey: `portable/analysis/speakers_sound.py` — VoiceClusters (0.76 / 4
  hoparlör, 256-D, 1e-6 büyüklük eşiği, `u*min(count,8)+v` ağırlık ortalaması,
  bilinmeyen ses için None), cluster_windows (18 pencere / 30 tur, 0.4-s yay,
  0.15-s birleşim), PCM kapıları ve donmuş ret mesajları, ölçülebilir puan
  eşlemleri (classify_event_scores / voice_prediction), yalnız gösterim
  amaçlı ses etiketi süslemesi ve iki-kaynak kabul kuralı.
  `SpeakerSoundSurface` donmuş sırayla birleştirir: gerçek ASR metni önce,
  sonra isteğe bağlı konuşmacı kümelenmesi, sonra gösterim etiketleri.
- KOORDİNATÖR DÜZELTMELERİ (testin kanıtladığı sapmalar, uyumsuzluk
  yaratmadan düzeltildi): (1) `acoustic_model_dir` artık eksik kök için
  donmuş `Path(root or ROOT)` davranışını birebir uygular; (2) dürüstlük
  testi yalnızca YÜRÜTÜLEBİLİR ifadelere bakar, böylece docstring'in
  "subprocess başlatılmaz" cümlesi bağımlılık sanılmaz.
- Testler: 93 test (sözleşme + donmuş-parite + dürüstlük). Parite aynı
  sentetik girdiyi donmuş blob ve aday modüle besler: VoiceClusters /
  cluster_windows (rastgele ve sınır vektörler), classify_event_scores /
  voice_prediction (rastgele satırlar/olasılıklar), sound_prefix /
  decorate_result (rastgele olaylar, diller), accept_two_transcripts
  (kaydırılmış, sızan ve rastgele çiftler). `captions.py` İTHAL EDİLMEZ
  (Text Center çalışma zamanı kurulu değil) ama alıntıları bayt düzeyinde
  doğrulanır. Analiz suite 269 → 362 OK; host 203 OK; UI 767/767;
  `check.py` passed; guard `--check` ok.
- Kayıt defteri: `asr.speakers.sound` UNVERIFIED (entrypoint + evidence);
  `data_fixture_verified` ve global bayraklar false; PARTIAL terfisi yok.
  Ağırlıklı ilerleme 12,5/59 = %21,19. HOLD: gerçek model ağırlıkları,
  gerçek diyarizasyon doğruluğu, demografik çıkarım ve donanım.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP104 — asr.backend.npu: Hailo-10H hazırlık ve backend seçimi (eş çift + koordinatör testi)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (başlatma
  denemeleri "model not available" ile başarısız oldu; donmuş sözleşmeler
  koordinatör tarafından doğrulandı). Yazıcı ajanın akışı yine kesildi
  ("stream ended without finish_reason"), ancak 549 satırlık uygulama
  TAMAMLANMIŞTI; koordinatör ajanın dosyasına uygulama düzeyinde
  DOKUNMADAN yalnızca test dosyasını CP101-103 deseniyle yazdı.
- Yüzey: `portable/analysis/npu_backend.py` — `pi_hailo.parse_architecture`
  (HAILO-10H/8L/8/10 kimliği asla karıştırılmaz), `readiness` sıralı ret
  tablosu (Pi 5 değil / düğüm yok / firmware doğrulanmadı / çalışma zamanı
  yok / varlıklar yok / ve "gerçek çıkarım testi gerekli" beyanı),
  `environment` açik model-yolu eşlemesi, `compute.LANGUAGES` /
  `choose_backend` / `validate_language` (auto YALNIZCA doğrulanmış çalışma
  zamanlarını seçer), `ai_profiles.hardware_issue` ve terfi kuralı
  (yalnızca pi5_hat2 + gerçekten incelenen varlıklar). `NpuAsrRequest` donmuş
  çağrıcı bağlantısını birebir tekrar eder (istek doğrulama, NPU Auto dil
  modu kuralı, Pi CPU geri düşüşü ve ret), `NpuBackendPlan` hazırlık +
  donanım kapısı + terfiyi donmuş `selection_patch` sırasında birleştirir.
- KASITLI ÇEVRIMDIŞI FARKLAR (docstring'de belgelendi, donmuş varsayılanlar
  gerçek prob olduğu için): `hardware`/`runtime` ZORUNLU çağrıcı kararıdır
  (atlanırsa TypeError, cihaz durumu uydurulmaz); incelenmemiş varlık kümesi
  donmuş "varlıkları kur" retine düşer; `~` değeri sahibin HOME'una
  genişletilmez; `require_cpu_model` yalnızca EKSİZ modeli reddeder (dosya
  stat'i taşınmadı); `remote` yalnızca demetle doğrulanıp reddedilir.
- Testler: 82 test (sözleşme + donmuş parite + dürüstlük). Parite aynı
  sentetik girdiyi donmuş blob ve adaya besler: 200 rastgele prob satırı,
  tüm hazırlık kapı matrisi, 120 rastgele profil x seçim, kesin LANGUAGES /
  BACKENDS demetleri, 150 rastgele donanım durumu, donmuş terfi ifadesi ve
  mutlak yollar. `captions.py` ithal edilmez (Text Center çalışma zamanı ve
  göreli ithalat) ama alıntıları bayt düzeyinde doğrulanır. Analiz suite
  362 → 444 OK; host 203 OK; UI 767/767; `check.py` passed; guard ok.
- KOORDİNATÖR TEST DÜZELTMELERİ (uygulama bozulmadan): hazırlık paritesinde
  donmuş dosya kapısı sentetik yollarla daima aynı ret verdiği için aday
  `model_files=False` ile sürülür; bir aktivasyon testi doğrulanmamış
  firmwarenin önce donanım kapısını düşürdüğünü ( promotion'a hiç
  ulaşılmadığını) doğrular; dürüstlük testi yalnızca yürütülebilir ifadeleri
  inceler.
- Kayıt defteri: `asr.backend.npu` UNVERIFIED (entrypoint + evidence);
  `data_fixture_verified` ve global bayraklar false; PARTIAL terfisi yok.
  Ağırlıklı ilerleme 12,75/59 = %21,61. HOLD: gerçek AI HAT+ 2 cihazı,
  gerçek HEF/NPY modelleri ve gerçek gecikme ölçümü.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP105 — asr.remote.gpu: uzak GPU işçi sözleşmeleri (eş çift + koordinatör testi)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (başlatma "model
  not available" ile başarısız; donmuş sözleşmeler koordinatörce
  doğrulandı). Yazıcı ajanın akışı yine kesildi, ancak 795 satırlık
  uygulama TAMAMLANMIŞTI; koordinatör uygulamaya DOKUNMADAN yalnızca test
  dosyasını CP101-104 deseniyle yazdı.
- Yüzey: `portable/analysis/remote_gpu.py` — `validate_endpoint` (yalnızca
  https, kimlik bilgisi/sorgu/parça yok, yalnızca donmuş yollar, yazdırılabilir
  ASCII, port aralığı, kanonik adres), istek biçimi (POST/GET yönlendirme,
  donmuş başlıklar, sıkıştırılmış ASCII gövde, 25 sn zaman aşımı), yanıt
  sınıflandırma (HTTP durumu, 60 000 bayt sınırı, nesne kontrolü), PCM/dil
  kapıları ve transkript ayrıştırma, jeton biçimi ve özel dosya kuralları,
  `Bearer` karşılaştırması, 2 yuvalı işçi sınırı, işçi istek tablosu
  (401/404/413/429/422) ve sonuç-anahtarı seçimi, başlangıç kapıları
  (port/TLS/jeton), çağrıcı bağlantısı (etkinleştirme kapısı, geri düşüş
  kararı, uzak tanılar) ve ayar kapısı.
- GÜVENLİK DÜZEYİ: hiçbir HTTPS isteği yapılmaz ve hiçbir soket açılmaz;
  jeton dosyası okunmaz/yazılmaz/silinmez/uyydurulmaz; PCM asla süreçten
  çıkmaz; işçi yanıtı yalnızca donmuş anahtarları seçer (sistem yolu, günlük
  veya model üst verisi sızmaz); geri düşüş yalnızca sahibin açık
  `remote_gpu_fallback` ayarıyladır. AST denetimi modülde stat/opener/
  soket/okuma/yazma/ortam çağrısı olmadığını kanıtlar.
- Testler: 83 test (sözleşme + donmuş parite + dürüstlük). Parite aynı
  sentetik girdiyi donmuş blob ve adaya besler: 300 durumlu rastgele URL
  matrisi (şema, konak, port, yol, kimlik bilgisi, ASCII dışı) donmuş
  `validate_endpoint` ile BİREBİR (hatanın metni dahil); donmuş endpoint/
  yanıt/işçi dizeleri ve çağrıcı/ayar satırları alıntı olarak doğrulanır.
  `remote_gpu_server.py` ithal edilmez (paket göreli ithalat) ve
  `captions.py` ithal edilmez (Text Center çalışma zamanı). Analiz suite
  444 → 527 OK; host 203 OK; UI 767/767; `check.py` passed; guard ok.
- Kayıt defteri: `asr.remote.gpu` UNVERIFIED (entrypoint + evidence);
  `data_fixture_verified` ve global bayraklar false; PARTIAL terfisi yok.
  Ağırlıklı ilerleme 12,75/59 = %21,61. HOLD: gerçek GPU sunucusu, gerçek TLS
  sertifikası, gerçek özel jeton ve gerçek gecikme ölçümü.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP106 — asr.channel.handoff: sahip akış gözlemi → ASR geçersizleştirme (eş çift)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (başlatma "model
  not available"). Kayıt defterindeki DOC_ONLY etiketi yANLIŞTI: donmuş
  çapa `tv_tune_state.py` (blob 8fd1280…, 1779 B) GERÇEK bir uygulamadır
  (`read_native_tune`, satır 17). Tablo satırının temel statüsü koordinatör
  kararıyla DOKUNULMADI (şema-evrimi sahibin kararıdır); yalnızca aday
  satırı güncellendi.
- Yüzey: `portable/analysis/channel_handoff.py` — `owner_marker_filename`
  (özel `tihulu-dvb-<PID>.sock` adı kardeş işaret dosyasını belirler; göreli
  veya yabancı ad ASLA tahmin edilmez), `parse_tune_marker` (üç tamsayı,
  epoch>=1, SID/TSID<=65535, SID=0 yalnızca TSID=0 ile), `observe_owner_tune`
  (donmuş `poll_owner_tune`: yeni üçlü epoch'u bir arttırır, kabul edilen
  program kimliğini düşürür ve donmuş `native_tv_tune` olayını yayar — PAT
  gelmese bile bekleyen her klip geçersizlenir), `ts_identity_allowed` (SID
  VE TSID eşleşmeli; eski multipleks verisi atılır), `observe_program`
  (PAT kanıtı program değişiminde epoch TAM OLARAK bir kez artar, donmuş
  uyarıyla), `result_is_current` / `native_tv_tune_status` (yayım epoch
  kapısı ve donmuş durum dizileri).
- Parite: donmuş `read_native_tune` çağrıyla-oluşturulmuş işaret dosyaları
  üzerinde /tmp/opencode altında GERÇEKTEN çalıştırıldı (26 durumlu yük
  matrisi, ad varyantları, TypeError biçimleri); donmuş `poll_owner_tune`
  yöntemi blob'dan AST ile birebir çıkarılıp aynı sentetik diziler üzerinde
  çalıştırıldı; donmuş kapı ve PAT ifadeleri blob'un KENDİ kaynak metninden
  değerlendirildi; 46 donmuş satır iki blob'a karşı alıntı doğrulandı.
  UYARI: donmuş `captions_overlay.py` blob'u (2fb624c…) çalışma ağacı
  kopyasından (50b337d…) SAPTMIŞ; tüm parite donmuş blob'u okur — belgelenen
  taban budur.
- Şeffaf iterasyon kaydı: yazıcı kendi test beklentilerini donmuş davranışa
  göre düzeltti; koordinatörün bağımsız koşumları sırayla 30/45 ve 35/45
  geçtiğini gördü, yazıcının son raporu 47 geçti ve koordinatör bunu
  bağımsız olarak yeniden doğruladı. Analiz suite 527 → 574 OK; host 203 OK;
  UI 767/767; `check.py` passed; guard ok.
- Kayıt defteri: `asr.channel.handoff` UNVERIFIED (entrypoint + evidence);
  tablo temel statüsü değişmedi; `data_fixture_verified` ve global bayraklar
  false; PARTIAL terfisi yok. Ağırlıklı ilerleme 13/59 = %22,03. HOLD:
  fiziksel kanal değişimi, canlı DVB tuner, kopyalanan TS akışı ve elde
  edilen transkript doğruluğu.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP107 — translation.market: NLLB çeviri modeli marketi (eş çift + koordinatör testi)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (başlatma "model
  not available"). Kayıt defterindeki DOC_ONLY etiketi YINE yanlıştı:
  donmuş çapa `tv_center/translation_market.py` (blob 3476f1bb…) GERÇEK
  bir uygulamadır (`TranslationModelMarket`, satır 59) ve yardımcı
  `language_codes.py` (blob d58cea3…). Temel statü koordinatör kararıyla
  DOKUNULMADI (şema-evrimi sahibin kararıdır); yalnızca aday satırı
  güncellendi.
- Yüzey: `portable/analysis/translation_market.py` — dil doğrulama (takma
  ad tablosu, `nllb=True` kaçış kapısı, `zz` yer tutucu reddi), `nllb_code` /
  `nllb_token_id` (sözlük ve dönüştürme yolları, unk/None/negatif reddi),
  üç gerçekli "kurulu" VE'si ve durum raporu, kurulum koruma zinciri
  (kök-uid → depolama → iç-içe yol → sembolik bağ, DONMU SIRADA), her ret ve
  başarı dizesi donmu kırpma sınırıyla (500/600/360/300/3000), kendilik
  testi sınıflandırması (sinyal, son önekli satır, çıkış kodu, geçersiz
  sonuç), indirme doğrulama sırası (dosya sırası, 200 MB taban, paylaşımlı
  gömme takma adları ve biçim tabanı) ve kaldırma koruma zinciri.
- KOORDİNATÖR DÜZELTMESİ: `selftest_failure` artık donmu 600 baytlık gerekçe
  sınırını kullanır (kurulum retinin 360'lık sınırı KARIŞTIRILMAMIŞTIR); test
  bu sapmayı yakaladı, uygulamada yalnızca bu bağlanma düzeltildi, hiçbir
  karar değişmedi. Ayrıca donmu "truthy ready" kuralı testle doğrulandı
  (sıkılaştırılmadı).
- Parite: iki donmuş blob test-e-mülk `tv_center` paket dizinine yazılıp
  `tv_center.<ad>` olarak İTHAL EDİLDİ (donmu göreli ithalat gerçekten
  çözülür); language_code üzerinde 200+ durumlu rastgele matris (her iki
  `nllb` bayrağıyla), translation_language, kesin tablolar,
  `nllb_token_id` üzerinde 60 rastgele sözlük yeteneği ve tam dönüştürme
  jeton matrisi; kurulum/kaldırma/indirme koruma SIRALARI donmu kaynak
  konumlarına karşı doğrulandı; 43 donmu satır alıntı olarak kanıtlandı.
- Testler: 75 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  574 → 649 OK; host 203 OK; UI 767/767; `check.py` passed; guard ok.
  Ağırlıklı ilerleme 13,25/59 = %22,46. HOLD: gerçek kurulum/kaldırma
  döngüsü, gerçek ağırlıklar, çıkarım gecikmesi ve çeviri doğruluğu.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP108 — ai.model.market: sahip tetiklemeli model marketi (eş çift + koordinatör testi)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (başlatma "model
  not available"). Kayıt defterindeki DOC_ONLY etiketi ÜÇÜNCÜ kez yanlıştı:
  donmuş çapa `tv_center/model_market.py` (blob 1b190c3b…, `ModelLibrary`
  satır 37) ve yardımcı `online_models.py` (blob 0cbce3cf…) GERÇEK
  uygulamalardır. Temel statü koordinatör kararıyla DOKUNULMADI (şema-evrimi
  sahibin kararıdır); yalnızca aday satırı güncellendi.
- Yüzey: `portable/analysis/model_market.py` — küratörlü katalog (iki donmu
  satır) ve `ggml-{key}.bin` kuralı, manifest koruma ve doğrulanmış-giriş
  koşulu (allow-list, kanonik dosya/URL, 64 hex SHA, `type(...) is int`
  boyut aralığı), yenileme meta verisi süzgeci, `_path`/`download`/`remove`/
  `add_local` koruma zincirleri DONMU SIRADA, akış boyut sınırları ve özet
  karşılaştırması, yönlendirme ve Content-Length kararları, capability biçimi,
  uzak liste doğrulayıcı (600 giriş, ggml yolu, LFS SHA, boyut aralığı,
  türetilmiş alanlar) ve Argos kararları (üç dil, çift doğrulama, etiketsiz
  paket reddi, tek-paket koruması, HOME sınırı).
- KASITLI AYRIŞTIRILMIŞ DÖRT DONMU RET/ SINIR korunmuştur (birleştirilmemiş):
  `_path` giriş reddi ≠ `download` giriş reddi; kopya sınırı ≠ indirme sınırı;
  iki uzak indeks sınırı; manifest üst sınırı (4_200_000_000) ≠ uzak liste
  sınırı (4_100_000_000).
- Parite: iki donmuş blob test-e-mülk `tv_center` paketine yazılıp `tv_center
  .<ad>` olarak İTHAL EDİLDİ (donmu göreli ithalat çözülür); donmu
  doğrulanmış-giriş koşulu ve iki Argos süzgeci blob'ların KENDİ kaynak
  metninden AST ile çıkarılıp YÜRÜTÜLDÜ (tek belgeli değiştirme: canlı
  paket yineleyicisi çağrıya-verilen listeyle değiştirildi). parse_remote_
  catalog 120 rastgele liste üzerinde BİREBİR (hatanın metni dahil); 150
  rastgele manifest girişi; 2×80 rastgele Argos paket kümesi; 44 donmu satır
  alıntı doğrulandı.
- Testler: 65 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  649 → 714 OK; host 203 OK; UI 767/767; `check.py` passed; guard ok.
  Ağırlıklı ilerleme 13,5/59 = %22,88. HOLD: gerçek ekleme/indirme/kaldırma
  döngüleri, gerçek ağırlıklar, disk alanı doğruluğu ve çıkarım/çeviri
  doğruluğu.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP109 — radio.dab: salt-okunur DAB köprüsü (eş çift + koordinatör testi)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (başlatma "model
  not available"). Kayıt defterindeki DOC_ONLY etiketi DÖRDÜNCÜ kez yanlıştı:
  donmuş çapa `textcenter/dab_bridge.py` (blob fa4aeb2…) GERÇEK bir
  uygulamadır (zaten ÇALIŞAN bir welle-cli alıcısına salt-okunur köprü).
  Temel statü koordinatör kararıyla DOKUNULMADI; yalnızca aday satırı
  güncellendi.
- Yüzey: `portable/analysis/dab_radio.py` — etiket seçim sırası
  (utf8label → utf8_label → label → text → shortlabel, özyinelemeli) ve
  boşluk sıkıştırma, güvenli sid biçimi (`0x[0-9a-fA-F]{4,8}`), gerçek
  kodlayıcı zamanı (1_500_000_000–4_100_000_000; uptime saati veya bool
  ASLA kabul edilmez), kanal hazır örüntüsü (blok 5-9 veya 10-13, büyük
  A-F harfi), yerel uç nokta izin listesi (/channel, /mux.json,
  /slide/<güvenli sid>), mux JSON retleri ve türetilmiş satırlar, arşiv
  planı (DLS olayı: dolu etiket VE gerçek zaman; MOT slaydı: gerçek mot
  zamanı; en çok 48 hizmet) ve donmu bağımsız sabitler.
- KOORDİNATÖR DÜZELTMESİ: kanal örüntüsü bir BİÇİM testidir — "9E" gibi
  örüntüye uyan ama hazır olmayan bir kanal ADINI korur ve yalnızca
  frekansı olmaz; ilk varsayım (UNKNOWN) donmu davranışa karşı
  düzeltildi, test donmu kod yazıldığı gibi doğrular.
- Parite: üç donmuş blob test-e-mülk `textcenter` paketine yazılıp ithal
  edildi (donmu göreli ithalat çözülür); donmu `parse_mux`, `_label`,
  `_safe_sid`, `_real_timestamp` 120/80 rastgele sentetik girdiler üzerinde
  BİREBİY çalıştırıldı (ret mesajları karsılaştırılır; donmu ve aday
  DABError sınıfları farklı tiplerdir) ve donmu `DABReader.refresh`
  sentetik fetcher'lar ve kayıt store/medya stand-in'i üzerinde HARİCEN
  yürütüldü (kısa slaydın atlandığı dahil).
- Testler: 50 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  714 → 764 OK; host 203 OK; UI 767/767; `check.py` passed; guard ok.
  Ağırlıklı ilerleme 13,75/59 = %23,31. HOLD: gerçek welle-cli alıcısı,
  fiziksel DAB yayını ve arşivlenen kütüphane içeriği.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP110 — radio.rds.dls: FM RDS yakalama sözleşmeleri (eş çift)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (başlatma "model
  not available"). Kayıt defterindeki DOC_ONLY etiketi BEŞİNCİ kez yanlıştı:
  donmuş çapa `textcenter/fm_rds.py` GERÇEK bir uygulamadır (rtl_fm →
  redsea JSON'a açık, sınırlı, yalnızca alma amaçlı RDS yakalama). Temel
  statü koordinatör kararıyla DOKUNULMADI; yalnızca aday satırı güncellendi.
- Yüzey: `portable/analysis/fm_rds.py` — istek doğrulama (87,5–108,0 MHz ve
  10–90 sn, donmu hata iletileri), rtl_fm/redsea komut inşası (171k mux,
  kabuk metne yorumlama YOK), RDS grup çözme (istasyon etiketi, RadioText,
  RT+ etiketleri 12 sınırı ve 250 karakter, metadata bayrakları, PI biçimi,
  provenance; uydurma dil/bülten/sanatçı YOK), tekrar düşürme ve sınırlı
  satır kararı, kooperatif kilit ve alıcı çatışması yarıları çağrıya-verilen
  durum olarak, RDS2 görüntü grubu yolu.
- Şeffaf iterasyon kaydı: yazıcı kendi test dosyasını halka açık düzeltti;
  koordinatörün bağımsız koşumları sırayla 20, 10, 3 ve 0 hata gördü; son
  yeşil durum koordinatör tarafından bağımsız olarak yeniden doğrulandı.
- Testler: 96 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  764 → 860 OK; host 203 OK; UI 767/767; `check.py` passed; guard ok.
  Ağırlıklı ilerleme 14/59 = %23,73. HOLD: gerçek rtl_fm/redsea yakalaması,
  gerçek yayın sesi ve arşivlenen kütüphane içeriği.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP111 — radio.fm.am.lw: sınırlı radyo ses boşaltma okuyucusu (eş çift + koordinatör testi)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (başlatma "model
  not available"). Kayıt defterindeki DOC_ONLY etiketi ALTINCI kez yanlıştı:
  donmuş çapa `tv_center/radio_capture.py` (blob 3721df41…, satır 16 =
  `class BoundedRadioCapture:`) GERÇEK bir uygulamadır. Temel statü
  koordinatör kararıyla DOKUNULMADI; yalnızca aday satırı güncellendi.
- Yüzey: `portable/analysis/radio_capture.py` — bütçe koruması (kuyruk 2–16
  VE pozitif örnekleme hızı, kısa devre SIRASIyla, donmu ret iletisi),
  kurucu varsayılanları (32000/0/4), pencere uzunluğu (ilk 6 sn, sonraki
  5 sn) ve bayt sayısı, bir saniyelik örtüşme taşıması, kısa okuma EOF
  kararı, kuyruk öğesi üçlüsü, sınırlı kabul (dolu yerine gelince EN ESKI
  pencere atılır — asla en yenisi değil — ve her atma sayılır), üretim
  sınırı (max_windows) ve `next` EOF kararı (durdurulmuş VEYA okuyucu
  bitti VE kuyruk boşaldı; boş AMA canlı kuyruk ASLA sessizlik/EOF
  sayılmaz).
- KOORDİNATÖR TEST DÜZELTMELERİ (uygulama bozulmadan): sentetik akış
  betiği "her okuma için bir yanıt" biçiminde yeniden yazıldı (donmu okuyucu
  pencere başına TEK okuma yapar, bayt akışı değil); okuma sayısı beklentisi
  son EOF sondamasını içerecek şekilde düzeltildi; dürüstlük denetimi
  "çağrı/ad" düzeyine indirildi (docstring'deki "retune/scan" SÖZCÜKLERİ
  uygulama değil vaattir); 6 saniyelik ilk pencere testi beklentisi
  düzeltildi.
- Parite: donmuş blob test-e-mülk geçici dosyaya yazılıp ithal edildi ve
  donmu `BoundedRadioCapture` sentetik okuma betikleri üzerinde HARİCEN
  yürütüldü (frozen `_read` döngüsü süreç içinde): üretilen pencereler,
  kaydedilen okuma boyutları, captured/dropped sayaçları, teslim sırası ve
  `next`/`stop` davranışı aday kararlarıyla BİREBİR karşılaştırıldı; 27
  donmu satır alıntı doğrulandı.
- Testler: 43 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  860 → 903 OK; host 203 OK; UI 767/767; `check.py` passed; guard ok.
  Ağırlıklı ilerleme 14,25/59 = %24,15. HOLD: gerçek ffmpeg borusu, alıcı
  süreci ve arşivlenen kütüphane içeriği.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP112 — radio.lyrics.karaoke: söz eşzamanlama (eş çift + koordinatör uygulama/test)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (başlatma "model
  not available"). Yazıcı ajanın akışı yine kesildi ve hiçbir dosya
  yazmadı; koordinatör CP101-CP111 deseniyle HEM uygulamayı HEM testi
  yazdı. Kayıt defterindeki DOC_ONLY etiketi YEDİNCİ kez yanlıştı: donmuş
  çapa `tv_center/lyrics_sync.py` GERÇEK bir uygulamadır (666 satır).
  Temel statü koordinatör kararıyla DOKUNULMADI; yalnızca aday satırı
  güncellendi.
- Yüzey: `portable/analysis/lyrics_sync.py` — LRC kararı (boyut sınırı,
  etiket düzeni, saniye tabanı, çoklu damga, işaret satırı reddi, satır ve
  damga sınırları, ipucu sayısı ve her ipucu sınırı: alt 0,1 sn, üst 12 sn,
  ardıl 5 sn, süre kırpıcı), mevcut ipucu kararı, karaoke kelime çapası
  kararı (girdi biçimi, NFKD katlama, jeton sınırları, eşleşme bloğu kanıt
  tabanı 2, kapsam tabanı %40, farklı ses tabanı, SIKI ARTAN dönem
  filtresi ve Qt'nin beklediği UTF-16 kod birimi ofsetleri), paylaşılan
  normalizasyon belirleyicileri, SRT zaman damgası ve blok düzeni, ve
  muhafazakâr ileri-yönlü söz eşleştirici (eşik/kip doğrulaması, katalog
  sınırları, ilk kazanım penceresi, ileri pencere 8, belirgin kelime ve
  kısa-refren kuralları, güven formülü, tekrar koruması, yeniden kazanım
  belirsizlik reddi).
- KOORDİNATÖR TEST DÜZELTMELERİ (uygulama bozulmadan): ipucu ardıl kırpma
  beklentisi, dakika alanının 1-3 hane sınırı (36001.00 damga DEĞİLDİR),
  "Merhaba" 7 UTF-16 birimi, donmu blok numaralandırması (ipucu indeksi),
  jeton katlamasının str gerektirmesi donmu gibi doğrulandı.
- Parite: donmuş blob test-e-mülk geçici dosyaya yazılıp ithal edildi
  (dataclass dekoratörü için sys.modules kaydı) ve saf fonksiyonları aynı
  sentetik girdi üzerinde BİREBİY çalıştırıldı: parse_lrc/cue_at 200
  rastgele belge, karaoke çapası 200 rastgele girdi, LiveLyricMatcher
  makinesi iki kip ve üç eşikte rastgele parça dizileri, paylaşılan
  belirleyiciler, yeniden kazanım ve SRT zaman damgaları.
- Testler: 52 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  903 → 955 OK; host 203 OK; UI 767/767; `check.py` passed; guard ok.
  Ağırlıklı ilerleme 14,5/59 = %24,58. HOLD: gerçek sağlayıcılar, gerçek
  ses, gerçek tanıma ve gerçek karaoke görünümü.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP113 — radio.language: radyo dil kilidi (eş çift)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (başlatma "model
  not available"). Kayıt defterindeki DOC_ONLY etiketi SEKİZİNCİ kez
  yanlıştı: donmuş çapa `tv_center/radio_language.py` (blob 86c6e2ca…,
  satır 20 `class RadioLanguageLock`) GERÇEK bir uygulamadır. Temel statü
  koordinatör kararıyla DOKUNULMADI; yalnızca aday satırı güncellendi.
- Yüzey: `portable/analysis/radio_language.py` — `observe` kararının tamamı
  birebir: etiket doğrulaması, `und`/`auto` reddi, küçük harfe indirme,
  `float` zorlama (üç hata kipi + aralık reddi), güvenilir algılama yoksa
  aday sıfırlama, aynı dil onayı, aday-tur sayımı, >=0.92 güçlü ilk kilit,
  iki eşleşen pencere onayı ve bekleyen/korunan geri düşmeler; yedi donmu
  gerekçe dizesi ve `RadioLanguageDecision` değeri donmu alan sırasıyla.
- ŞEFFAF BOŞLUK (saklanmadi, testle duyuruldu): donmu etiket doğrulaması
  2-3 harfli şekil testidir; bu yüzden TAM iki veya üç harfli bir DAB DLS
  jetonu ("dab", "pop") dil kodundan AYIRT EDİLEMEZ — çapanın KENDİ
  kuralının sonucudur. Kural bayt düzeyinde korundu, sıkılaştırılmadı;
  gerçek hattada DLS'i dışarıda tutan şey çağrıcıdır ve o da alıntı
  olarak doğrulanmıştır.
- Parite: donmuş blob test-e-mülk geçici dosyadan ithal edilip aynı
  sentetik diziler her iki makineye sürülür; her karar alan-alan
  karşılaştırılır (etiket, güven zorlaması, kilit/değiştirme kararları her
  iki yönde ve tam iç durum). Yazıcı dört kasıtlı mutasyonla testin
  yük-taşıyıcı olduğunu kanıtladı (her biri 6-8 düşme, parite düşmeleri
  dahil); geri yüklemede 43 geçti.
- Testler: 43 test. Analiz suite 955 → 998 OK; host 203 OK; UI 767/767;
  `check.py` passed; guard ok. Ağırlıklı ilerleme 14,75/59 = %25,00.
  HOLD: gerçek alıcı, gerçek yayın meta verisi ve canlı çeviri durumu.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP114 — radio.buffer: istasyon başına tampon kararı (eş çift)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (başlatma "model
  not available"). TABAN UNRESOLVED ve çapa YOKTU; donmu ağaçta aramayla
  GERÇEK uygulama bulundu (dokuzuncu kez etiket yanlış): `native_radio_
  tab.h` (blob f9c8f705…, DAB ek tampon denetimleri, 379 KB), `radio_ai.py`
  satır 105-107 ve 774-786, `performance_lab.py` satır 242-243 ve 49-53,
  `RADIO_UX_SYNC_REVIEW.md`. Temel statü koordinatör kararıyla DOKUNULMADI
  (şema kararı sahibin); yalnızca aday satırı güncellendi.
- Yüzey: `portable/analysis/radio_buffer.py` — 0-60000 ms sınırı ve 500 ms
  adımı, 0-120 kaydırıcı dönüşümü ve eski 12000 ms geri düşüşü, opt-in
  kapısı, tercih zinciri, kalıcılık yükü, uygulama kararı
  (değişmedi/yeniden-aç/reddedildi/ertelendi) ve SID koruması
  (`^(?:0x)?[A-Fa-f0-9]{1,8}$`), danışman tahmin (8 örneklik gecikme
  penceresi, p80 indeksi, 500 ms yuvarlama formülü, 4 örnek alt sınırı,
  30 sn bekleme, 1500 ms delta), iki doğrulama koruması, asla-azaltma
  kuralı ve yetenek sabitleri.
- Parite: donmu `radio_ai` koruma blokları ve `performance_lab` "Invalid
  buffer" koruması blob'lardan SATIR DÜZEYİNDE çıkarılıp ÇALIŞTIRILIR
  (çalışan kod donmu kodun kendisidir); donmu `performance_lab.recommend`
  ithal edilip aynı sentetik ölçümler üzerinde çalıştırılır (minimum
  buffer ve not karşılaştırılır). Qt yarıları Python'da çalışamaz;
  paritesi blob'larda HARFİ SATIR varlığı + alıntılanan qBound/C++
  bölme ifadelerinin aritmetik referansı olarak yapılır ve bu testte
  AÇIKÇA belirtilir.
- Testler: 58 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  998 → 1056 OK; host 203 OK; UI 767/767; `check.py` passed; guard ok.
  Ağırlıklı ilerleme 15/59 = %25,42. HOLD: Qt yeniden-aç etkisi, canlı
  oynatıcı önbelleklemesi ve gerçek alıcı ölçümü.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP115 — tv.tune: DVB-T2 ayarlama kararları (eş çift + koordinatör uygulama/test)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (başlatma "model
  not available"). Yazıcı 869 satırlık uygulamayı bitirdi, sonra akışı
  kesildi ve test dosyasını yazamadı; koordinatör CP101-CP114 deseniyle
  testi kendisi yazdı. Kayıt çapası README (prose) idi; donmu ağaçta
  GERÇEK uygulama bulundu (onuncu kez etiket yanlış):
  `patch_upstream.py` (blob e5de236e…, native DVB-T2 ayarlama),
  `tv_tune_state.py` (blob 8fd1280…, salt-gözlem işaret okuyucu) ve
  `live_tv.py` (blob adaf7252…, ikinci tuner açmayan röle). Temel statü
  koordinatör kararıyla DOKUNULMADI (şema kararı sahibin).
- Yüzey: `portable/analysis/tv_tune.py` — hedefli tarama kaynağı ve
  prepend kararı, üç fiziksel olarak algılanan multipleks (538/586/626 MHz,
  Bandwidth8MHz + tüm Auto özellikler + PLP 0), bağlı ön-uc envanteri,
  sınırlı yeniden-kazanım (2 deneme, attempt*400 ms bekleme, epoch
  geçerlilik koruması), dört ret dalı ve donmu cümleleri, iki tanı notu
  (%1/%2 ve %s/%d yer tutucu sırasıyla), salt-gözlem sahip işaret kapısı,
  loopback röle URL koruması, operatör yapılandırmalı kanal kararı, röle
  uygunluk kararı, kira kapısı ve kanal seçimi.
- Parite: donmu `read_native_tune` çağrıyla-oluşturulan işaret dosyaları
  üzerinde (200 rastgele işaret + koruma durumları), donmu
  `validate_local_tv_url`/`load_channels` 200 rastgele URL ve 120 rastgele
  kanal yükü üzerinde BİREBİY çalıştırıldı; `live_tv` göreli ithalat
  kullandığından tüm donmu `textcenter` paketi + `tv_center/
  language_codes.py` test-e-mülk paket dizinine yazılıp oradan çalıştırıldı.
  Qt/C++ yarıları Python'da çalışamaz: paritesi blob'da HARFİ SATIR varlığı
  + donmu koruma SIRASININ konumsal doğrulanmasıdır (testte açıkça
  belirtilir).
- KOORDİNATÖR TEST DÜZELTMELERİ (uygulama bozulmadan): donmu tekrar
  kuralının İLK girdiyi tuttuğu, URL ayrıştırıcının 65535 üstü portu
  kendi hatasıyla reddettiği, donmu tanı notu sözcükleri ve alıntı sırası
  dilimleri donmu davranışa göre düzeltildi; kayıt gerekçesi 200 karakter
  sınırına indirildi (guard `bad_candidate_reason`).
- Testler: 76 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  1056 → 1132 OK; host 203 OK; UI 767/767; `check.py` passed; guard ok.
  Ağırlıklı ilerleme 15,25/59 = %25,85. HOLD: gerçek ön-uc edinimi,
  gerçek frekans taraması ve RF kilidi.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP116 — tv.scan: yerel anten taraması kararları (eş çift)

- Eş çift: yazan Step5 Preview, inceleyen Nemotron 550B (CP115 sınır
  denetimini tamamladı). Kayıt çapası README (prose) idi; donmu ağaçta
  GERÇEK uygulama bulundu (on birinci kez etiket yanlış):
  `patch_upstream.py` (blob e5de236e…) satır 1758-1894 ve 1935-2010 (yerel
  tarayıcı, diyalog korumaları, `AUTO-T2-Normal` varsayılanı,
  `fix_sql_free_key`). Temel statü koordinatör kararıyla DOKUNULMADI.
- Yüzey: `portable/analysis/tv_scan.py` — tam tarama dal sırası ve onay
  kapısı + plan (sürdür/onayla/reddet/dur-ve-tara/aç, 750 ms bekleme), tek
  sahipli modeless diyalog sözleşmesi ve yıkım sırası, tarama-sürüyor
  bayrağı, üç tarayıcı reddi (cümle/başlık/işaretiyle birebir), kuyruklu
  geri-çağrı korumaları, `AUTO-T2-Normal` varsayılan kuralı ve donmu
  `fix_sql_free_key` transkripsiyonu.
- KAPSAM SINIRI (inceleyici raporuyla): CP115'in kapsadığı hedefli kaynak
  ve multipleks tablosu (1721-1757) AÇIKÇA tekrarlanmadı; emekli
  `w_scan_cpp`/`dvbv5-scan` yolu (`scanner.py`, `scan_ui.py`) donmu
  yamanın 1719-1720 satırlarında yasaklandığı için KASITLI olarak
  HARİÇ tutuldu.
- Parite: donmu `patch_upstream` kendi blob'undan ithal edilip
  `fix_sql_free_key` sentetik upstream'ler üzerinde (8 sabit + 200
  rastgele, yanıtlar VE hata iletileri) BİREBİY çalıştırıldı; 64 C++ satırı,
  17 C++ yorumu, 6 Python yorumu ve yetenek cümleleri sha1-doğrulanmış
  blob'larında HARFİ varlığı; 13 konumsal koruma sırası denetimi;
  `singleShot(750`, `setCurrentIndex(1)` ve `(sourceIndex + 1)` için
  aritmetik referans.
- Testler: 89 test. Analiz suite 1132 → 1221 OK; host 203 OK; UI 767/767;
  `check.py` passed; guard ok. Ağırlıklı ilerleme 15,5/59 = %26,27.
  HOLD: gerçek anten, gerçek tarama ve elde edilen kanal veritabanı.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP117 — tv.teletext: DVB Teletext karar yüzeyi (eş çift, koordinatör yazımı)

- Eş çift: yazan Step5 Preview uygulama dosyasını yazdı (944 satır) ve akışı
  sonlandı; yerine başlatılan ikinci Step5 Preview ajanı yalnızca 28 baytlık
  "placeholder" test dosyası bırakıp yine akışını kaybetti. KOORDİNATÖR
  DÜZELTMESİ: test dosyasını koordinatör yazdı (CP101-CP116 deseni: sözleşme +
  donmu parite + dürüstlük) ve her beklentiyi donmu davranışa göre doğruladı.
  İnceleyen Nemotron 550B modeli tüm tur boyunca ulaşılamadı (`not available`);
  gizli atlama yok: koordinatör kendi doğrulamasını kanıt dosyasına yazdı.
- Kayıt çapası `captions_overlay.py` satır 39 (DOC_ONLY prose) idi; donmu
  ağaçta GERÇEK uygulama bulundu (on ikinci kez etiket yanlıştı):
  `kaffeine_next/teletext_match.py` (blob f70b6a6f…) ve
  `kaffeine_next/subtitle_tracks.py` + `tv_center/language_codes.py` ve
  `tv_center/captions.py` (aynı ref 7821769…). Temel statü koordinatör
  kararıyla DOKUNULMADI (şema kararı sahibin).
- Yüzey: `portable/analysis/tv_teletext.py` — sayfa kapısı (`'subtitle'`
  seçici veya 100-899 arası gerçek `int`; bool/float/rakam-dize asla), akış
  seçimi (aynı servisin `dvb_teletext` akışı, seçili PID, asla geri
  düşüş yok), yayın-laflı PAT/PMT betimleyici keşfi (yalnız tip 2 veya 5
  sayfaları; CRC ve uzunluk korumalı; haber sayfası asla konuşma diye
  sunulmaz), transkribe MPEG-2 CRC-32 ve sınırlı histeretik Teletext-konuşan-
  ses denetimi (dört durum, ret cümleleri ve gerekçeleriyle).
- KOORDİNATÖR DÜRÜSTLÜK DÜZELTMELERİ (uygulama bozulmadan): üç yetenek notu
  (`ONE_INTERFACE_NOTE`, `TELETEXT_DESCRIPTOR_NOTE`, `CAPTION_SOCKET_NOTE`)
  "harfi satır" iddiasına rağmen blob'da birebir yoktu; notların kendisi
  düzeltildi (Markdown vurgu işaretleri ve C++ `//` yorum işaretleri
  korundu), test HARFİ içermeyi doğrulıyor. Ayrıca `PAGE_REVERTS_NOTE`'ün
  `patch_upstream.py`'de değil yalnız geçiş belgesinde bulunduğu testle
  sabitlendi.
- Parite: donmu Python çapaları sınırlı `git cat-file` ile test-e-mülk geçici
  dosyalara yazılıp GERÇEK paket adlarıyla ithal edildi (`kaffeine_next.
  teletext_match`, `kaffeine_next.subtitle_tracks`, `tv_center.
  language_codes`); tüm-suite süreci paylaşımında başka bir test dosyasının
  kaydettigi paket `__path__` genişletilerek değiştirilmedi. `compare_text`
  (6 sabit + 200 rastgele dil/sentinel durumu), `_tokens` (200),
  `_normalize_spoken_lang` (150), `language_code` (sabit + takas + ret),
  `TeletextAudit` (5 senaryo zinciri + 40 rastgele klip/gözlem/eksik/sıfırlama
  dizisi; her adımda karar, durum, gerekçe, `prefer_asr`, çakışma, gecikme,
  deneme, klip, toparlanma ve `needs_probe` kıyaslanır),
  `TeletextSubtitleDiscovery` (sentetik PAT/PMT: tek program, multipleks reti,
  betimleyici tip 2/3/5, pencere sınırları, CRC bozulması, tampon tavanı, ses
  betimleyicileri ve 60 rastgele tablo) ve `mpeg_crc32` (120 rastgele +
  0x0376e6e7 denetim değeri) BİREBİY çalıştırıldı; fark: sıfır.
  `tv_center/captions.py` ithal edilemez (ffprobe + `textcenter.compute`):
  sayfa kapısı ve `_sub_stream` HARFİ alıntı + konumsal koruma sırasıyla
  doğrulandı (test docstring'inde açıkça belirtilir).
- KAPSAM SINIRI: CP106'nn sahip-işaret okuyucu çapası (`captions_overlay.py`
  39) tekrarlanmadı ve yeniden test edilmedi; bu yüzeyin marker okuyucusu
  TANIMLAMADIĞI testle sabitlendi. `captions.py`'nin ffmpeg/libzvbi çözüm
  yarısı ve `choose_audio_stream` gerçek kayıt okuduğu için HARİÇ.
- Testler: 66 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  1221 → 1287 OK (20 skipped); host 203 OK; `check.py` passed (UI 767 ve
  köprü derlemesi dahil); guard ok. Ağırlıklı ilerleme 15,75/59 = %26,69
  (UNVERIFIED 26→27, MISSING 15→14). HOLD: gerçek yayın kaydı, gerçek
  çözücü ve duyulabilir/video PTS kanıtı.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP118 — tv.epg: OLUMSAL BULGU (eş çift, koordinatör yazımı)

- Eş çift: yazan Step5 Preview modülü yazdı (585 satır) ve bulguyu
  raporladı; akışı rapor metnini iletmeden sonlandı. KOORDİNATÖR
  DÜZELTMESİ: test dosyasını koordinatör yazdı (CP101-CP117 deseni) ve
  bir düzeltme daha yaptı: `dvbtab.h` yama alıntılarındaki iki sabit gerçek
  sekme/yeni-satır taşıyordu, donmu blob ise bunları PYTHON KAÇIŞI
  (`\\t`, `\\n`) olarak yazıyor — sabitler harfi satır düzeltildi, test
  blob'da birebir varlığı doğruluyor. İnceleyen Nemotron 550B modeli yine
  ulaşılamadı (`not available`); gizli atlama yok, koordinatör kendi
  doğrulamasını kanıt dosyasına yazdı.
- OLUMSAL BULGU (doğrulandı): donmu ağaçta GERÇEK EPG uygulaması YOK.
  `git ls-tree -r` 460 blob listeledi; hiçbir yol adı epg/guide/eit/
  programme/schedule ile eşleşmiyor; `dvbepg`/`EitSection`/`table_id 0x4e`/
  `event_id`/`epgEvent` araması yalnız `patch_upstream.py` dizgi
  literallerini döndürüyor; `src/dvb/dvbepg.cpp` yamanın `PATHS`'inde
  (satır 20 ve 2024) geçiyor ama ağaçta blob değil (`cat-file -e` ile
  reddedildi). Kayıt satırının `MISSING` / "no EPG source" gerekçesi
  DOĞRU; bu yüzey bunu saklamıyor.
- Yüzey: `portable/analysis/tv_epg.py` — donmu ağacın EPG hakkında
  taşıdığı İKİ gerçek saf karar yarısı: dört küresel EPG tür/category
  tablosu (`contentStr`, `nibble1Str`, `braNibble1Str`, `braNibble2Str`),
  `const` niteleme kuralı, bildirim arama metni, iki ret cümlesi, tembel
  işlev-yerel statik dönüşümü ve çağrı-yeri dönüşümü (KDE çeviri alan adı
  yapılandırılmadan önce çalışan statik tür çevirilerinin düzeltmesi);
  DAB+ EPG yetenek satırı ve tarama hazırlık satırı (`textcenter/
  capabilities.py`, `scan_catalog.py` — donmu ağaçtaki TEK EPG katalog
  durumu); alıntılanan `dvbtab.h` C++ yama sabitleri; ve README/tv_center
  README/patch_upstream yetenek cümleleri.
- Parite: donmu EPG yama BLOĞU `patch_upstream.py` içinde kendi
  `epg = "src/dvb/dvbepg.cpp"` ve `files[epg] = source_epg` satır
  çapaları arasında HARFİEN çıkarılıp o metinden çalıştırıldı: bir sabit
  ve 40 rastgele durumda (karışık tablo sırası, rastgele değer gövdeleri)
  dönüşen kaynak adayla BAYT BAYT kıyaslandı; her ret iletisi (tablo
  eksikliği, son tablonun sonlandırıcısızlığı) birebir eşleşti. Donmu
  `textcenter` paketi (capabilities, scan_catalog, fm_survey + conflicts/
  receivers/core ithalat zinciri) kendi blob'larından test-e-mülk geçici
  dosyalara yazılıp ithal edildi; `dab_epg` yetenek satırı ve tarama satırı
  anahtar-anahtar kıyaslandı, gerekçesiz availability üzerinde KeyError
  davranışı dahil; 12 C++/kaçış sabiti ve yetenek cümleleri
  sha1-doğrulanmış blob'larında HARFİ; doğrulanan blob kimlikleri ağaçtan
  yeniden çözüldü.
- KAPSAM SINIRI: EIT ayrıştırıcısı, olay modeli, now/next seçimi, program
  penceresi, geçmiş olay süzgeci ve EPG'den kayıt kararı KASITLI olarak
  yok (donmu ağaçta da yok); tür dizgi gövdeleri uydurulmadı. CP117
  teletext yüzeyi, CP115/CP116 tune/scan yüzeyleri tekrarlanmadı; paylaşılan
  tek cümle (Kaffeine EPG'ye sahip) testle kaydedildi.
- Kayıt: `tv.epg` aday satırı UNVERIFIED'a TERFİ EDİLMEDİ — özelliğin
  kendisinin (EPG gözat / EPG'den kayıt) donmu ağaçta da burada da
  uygulaması yok; olumsal bulgu kaydedildi, statü `MISSING` kaldı (ağırlık
  0). Temel satırı `DOC_ONLY` olarak DOKUNULMADI.
- Testler: 42 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  1287 → 1329 OK (20 skipped); host 203 OK; `check.py` passed (UI 767 ve
  köprü derlemesi dahil); guard ok. Ağırlıklı ilerleme 15,75/59 = %26,69
  (değişmedi). HOLD: gerçek EIT kanıtı ve gerçek alıcı.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP119 — tv.timeshift: timeshift koruma kararları (eş çift, koordinatör yazımı)

- Eş çift: yazan Step5 Preview ajanı akışını `OpenAI Chat stream ended
  without finish_reason` ile hiç dosya yazmadan kaybetti. KOORDİNATÖR
  DEVİR: donmu ağacı koordinatör taradı, modülü ve testi koordinatör yazdı
  (CP101-CP118 deseni). İnceleyen Nemotron 550B modeli yine ulaşılamadı;
  gizli atlama yok, doğrulama koordinatörün kanıt dosyasına yazıldı.
- OLUMSAL BULGU (özellik için, doğrulandı): donmu ağaçta timeshift
  denetleyicisi, oynatım kaydedicisi veya kayıt zamanlayıcısı YOK —
  `git ls-tree -r` çıktısında `dvbepg.cpp`/`dvbrecorder.cpp`/`timeshift`
  eşleşen yol yok; README "Kaffeine timeshift is already a separate
  playback mode and is not double-buffered" cümlesini harfi satır
  taşıyor. Ağaçtaki TEK kaydedici blob (`captions_overlay.py`'nin canlı SRT
  altyazı kaydedicisi) kayıt satırlarına ait ve KASITLI olarak port
  edilmedi. KOORDİNATÖR DÜRÜSTLÜK DÜZELTMESİ: modül önce "ağaçta hiç
  kaydedici yok" diyordu; SRT kaydedici gerçekten var — cümle "timeshift
  denetleyicisi/kaydedicisi yok" olarak daraltıldı.
- Yüzey: `portable/analysis/tv_timeshift.py` — donmu ağacın taşıdığı iki
  gerçek koruma kararı: (1) `caption_timing.py`'nin
  `effective_cue_config` kararı (64 MiB FIFO'nun yüksek-bitrate servis,
  timeshift veya toparlanma nedeniyle küçüldüğü durumda Kaffeine'in GERÇEKTEN
  uyguladığı gecikme; eski isteğe ait durum reddedilir, tamsayı olmayan
  veya pencere dışı gecikme reddedilir, yalnız onaylanmış tazе ölçüm
  hedefi değiştirir) ve donmu `CaptionConfig` şekli; (2) `patch_upstream.py`
  satır 1084-1099'daki timeshift FIFO sıfırlaması (parça Kaffeine'in kendi
  timeshift dosyasına yazılmadan önce gecikmeli FIFO, bayt sayısı, serbest
  bırakma yaşı ve zaman damgası temizlenir, bildirici kapatılır: ikinci
  gecikmeli FIFO asla zincirlenmez); sınırlı gecikme sunum cümleleri ve
  dal sırası; README/caption_timing yetenek cümleleri.
- KOORDİNATÖR DÜRÜSTLÜK DÜZELTMESİ 2: C++ dal alıntılarındaki iki sabit
  donmu bloğun KARIŞIK kaçış metnini (gerçek yeni-satır içinde literal
  backslash-t sekmeleri) taşımıyordu; blob'da HARFİ birebir varlık için
  sabitler düzeltildi (test doğruluyor).
- Parite: donmu `kaffeine_next/caption_timing.py` sınırlı `git cat-file`
  ile (ithalatı için `tv_center/language_codes.py` ile) test-e-mülk geçici
  dosyalara yazılıp GERÇEK paket adıyla ithal edildi; donmu
  `CaptionConfig` varsayılanları alan-alan ve donmu `effective_cue_config`
  9 sabit + 200 rastgele sentetik (yapılandırma, yerel durum) çifti üzerinde
  BİREBİY çalıştırıldı (eski istek, tamsayı olmayan/pencere dışı gecikme,
  onay/tazelik kombinasyonları, bozuk ölçüler dahil); fark: sıfır. Donmu
  `patch_upstream.py` dalları ve koruma yorumu sha1-doğrulanmış blob'da
  HARFİ; aranan dal, ikame dalından ÖNCE (konumsal); overlay cümleleri
  HARFİ; doğrulanan blob kimlikleri ağaçtan yeniden çözüldü; olumsal bulgu
  `ls-tree -r` + `cat-file -e` ile doğrulandı.
- Kayıt: `tv.timeshift` aday satırı UNVERIFIED'a TERFİ EDİLMEDİ — özelliğin
  kendisi (DVR/timeshift) donmu ağaçta da burada da uygulanmamış; port
  edilen yarılar yerel sahipliğin etrafındaki koruma kararlarıdır, statü
  `MISSING` kaldı (ağırlık 0). Temel satırı `DOC_ONLY` olarak DOKUNULMADI.
- Testler: 29 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  1329 → 1358 OK (20 skipped); host 203 OK; `check.py` passed (UI 767 ve
  köprü derlemesi dahil); guard ok. Ağırlıklı ilerleme 15,75/59 = %26,69
  (değişmedi). HOLD: gerçek kayıt/timeshift kanıtı ve gerçek alıcı.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP120 — tv.web.tv: internet TV katalog kararları (eş çift, koordinatör yazımı)

- Eş çift: yazan Step5 Preview ajanı akışını `OpenAI Chat stream ended
  without finish_reason` ile hiç dosya yazmadan kaybetti. KOORDİNATÖR
  DEVİR: koordinatör donmu ağacı taradı ve GERÇEK uygulamayı buldu (on
  dördüncü desen notu, bu kez kayıtın kendi çapası GERÇEK uygulamaydı):
  `kaffeine_next/native_web_tv_dialog.h` (blob d447e016…, 200 satır,
  `TihuluWebTvDialog`; `patch_upstream.py` satır 594 ve 2094-2097'in ağaca
  yamaladığı dosya). Modülü ve testi koordinatör yazdı. İnceleyen Nemotron
  550B modeli yine ulaşılamadı; gizli atlama yok.
- Yüzey: `portable/analysis/tv_web_tv.py` — ülke kodu kapısı (trim +
  lower + `^[a-z]{2}$`, `WW` dünya kapsamı, reddi cümlesiyle), yedi donmu
  ülke kodu ve sistem yerel ön-seçimi, katalog yolu/URL kararları
  (`/iptv/index.m3u` / `/iptv/countries/<region>.m3u`,
  `https://iptv-org.github.io` üzerinde), indirme kapısı (ağ hatası yok ve
  en çok 12 MiB, aksi hâlide `Catalog failed: %1`), M3U kararları
  (`#EXTM3U` başlık kapısı ve reddi, `#EXTINF:` ad çıkarımı = son virgül
  bölümü, trim, 130 karakter tavanı; yorum/boş satır atlama; URL kapısı =
  geçerli + dolu host + yalnız http/https; ad yoksa host yedeği; 4000
  kayıt tavanı), listeleme durumu cümlesi, oynatma kararı ve reddi,
  trim'li büyük/küçük harf duyarsız süzgeç ve sık-kullanılanlar anahtarı.
- Parite: C++ çalıştırılamaz (Qt/ağ yok) — donmu kararlar sha1-doğrulanmış
  blob'da HARFİ satır varlığı + `discover()`/`playUrl()` gövdesinde KONUMSAL
  koruma sırası (bölge kapısı → yol → istek → boyut kapısı → başlık kapısı →
  kayıt tavanı; URL doğrulama → red cümlesi → `player_->play` → `close`) +
  boyut/kayıt tavanları için aritmetik referans ile doğrulandı; sınırlama
  modül ve test docstring'lerinde açıkça yazıldı. Tek belgeli ikame:
  donmu `QUrl`/`QUrl::fromUserInput` kontrolleri stdlib `urlparse` ile
  port edildi ve port edilmiş http/https kapısının donmu kapıyla BİREBİR
  yanıt verdiği test edildi.
- KOORDİNATÖR DÜZELTMELERİ: modülde kalan tek bir ifadesel artık
  (`if False else` yapısı) temizlendi; iki test beklentisi donmu metne göre
  düzeltildi (`startsWith("#EXTM3U")` düz metin olarak yazılmış; diyalog
  girişi iki C++ dizi literali parçası olarak ayrı ayrı doğrulanıyor).
- Kayıt: `tv.web.tv` aday satırı UNVERIFIED (önceden MISSING): donmu ağaçta
  GERÇEK uygulama var ve saf kararları port edildi. Temel satır etiketi
  sahibin şema kararına bırakılarak DOKUNULMADI.
- Testler: 31 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  1358 → 1389 OK (20 skipped); host 203 OK; `check.py` passed (UI 767 ve
  köprü derlemesi dahil); guard ok. Ağırlıklı ilerleme 16/59 = %27,12
  (PARTIAL 18, UNVERIFIED 28, MISSING 13). HOLD: gerçek katalog indirimi,
  gerçek akış ve libVLC oynatma kanıtı.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP121 — remote.hub: eşli uzak merkez kapıları (eş çift, koordinatör yazımı)

- Eş çift: yazan Step5 Preview ajanı akışını `OpenAI Chat stream ended
  without finish_reason` ile hiç dosya yazmadan kaybetti. KOORDİNATÖR
  DEVİR: koordinatör donmu çapayı kendisi okudu (on beşinci desen notu,
  bu kez kayıtın kendi çapası GERÇEK Python uygulamasıdır):
  `tv_center/remote_hub.py` (blob 4b3636d6…, 571 satır, `RemoteHub` +
  `create_handler` + `main`; ithalatda `tv_center/web/hub.html` okunur).
  Modülü ve testi koordinatör yazdı. İnceleyen Nemotron 550B modeli yine
  ulaşılamadı; gizli atlama yok.
- Yüzey: `portable/analysis/remote_hub.py` — kurucu kapıları (dizin kök,
  yerel PID 1-999999999, welle portu 1024-65535), katalog kapısı (en çok
  500 kayıt, gerçek dosya, sembolik bağlantı yok, yalnız medya/resim
  uzantısı, gerçekten paylaşılan kök altında), DAB servis girdi kapısı
  (`(?:0x)?[A-Fa-f0-9]{1,8}` sid, `/mp3/[A-Fa-f0-9x]+` akış, 90 karakter
  ad tavanı, 100 servis tavanı), onaylı resim kapısı ve katı içerik
  koklaması (PNG/JPEG/WEBP sihri, 8 MiB), DAB slayt kapısı (canlı mux,
  3 MiB, yalnız PNG/JPEG), eşleme kapıları (600 saniyede beş hata 429,
  yanlış PIN 403 sabit-zamanlı kıyaslama, 8 saatlik oturum ve HttpOnly
  SameSite=Strict çerezi), oturum kapısı, istek kapıları (0 < gövde <
  2500, Origin-Host eşleşmesi, bozuk JSON, nesne olmayan yük), HLS rota
  kapısı (`stream.m3u8` veya `seg_\d{6}\.ts`, 8 MiB parça), oynatma-başlat
  kapıları ve kontrol kapıları (MPRIS eylem haritası, 90 karakter
  yazdırılabilir TV kanalı, tamsayı 0-100 ses), bağlantı kapıları ve
  doğrulanmış-lirik kapısı (0.74 güven eşiği).
- Parite: donmu modül bir PYTHON modülü olduğu için sınırlı
  `git cat-file` ile (ithalatda okunan web varlığıyla birlikte) test-e-mülk
  geçici pakete yazılıp GERÇEK paket adıyla ithal edildi; donmu
  `RemoteHub` kurucu/`start`/`control` kapıları sentetik girişle
  GERÇEKTEN ÇALIŞTIRILIP her ret cümlesi adayla BİREBİR kıyaslandı (eksik
  kökün donmu `FileNotFoundError`'ı dahil); donmu `create_handler`
  oturum kararı beş çerez şekliyle başlık-yalnız sahte nesne üzerinden
  sürüldü; donmu `main` port/bağlantı reddi `SystemExit` + yakalanan
  stderr ile kıyaslandı; donmu uzantı kümeleri ve 8 saatlik ömür aynen
  karşılaştırıldı; 13 donmu regex/aritmetik literali, 29 ret cümlesi ve
  çerez nitelikleri sha1-doğrulanmış blob'da HARFİ.
- KOORDİNATÖR DÜZELTMELERİ (kendi testleri yakaladı, commit öncesi):
  katalog kapısı ilk halinde donmu katalogın KABUL ETTİği resimleri
  reddediyordu (düzeltildi); başlat-kapısı testi sözlükte tuple anahtar
  kullanıyordu (düzeltildi); eşzamanlı-not ve başlangıç-notu cümleleri
  donmu metnin KOMŞU dizi parçaları olduğu için parça-parça
  doğrulandığı gibi düzeltildi.
- Kayıt: `remote.hub` aday satırı UNVERIFIED (önceden MISSING): donmu
  ağaçta GERÇEK uygulama var ve kapıları port edildi. Temel satır etiketi
  sahibin şema kararına bırakılarak DOKUNULMADI. Kayıt gerekçesi guard
  `bad_candidate_reason` (200 karakter) sınırına indirildi.
- Testler: 30 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  1389 → 1419 OK (20 skipped); host 203 OK; `check.py` passed (UI 767 ve
  köprü derlemesi dahil); guard ok. Ağırlıklı ilerleme 16,25/59 = %27,54
  (PARTIAL 18, UNVERIFIED 29, MISSING 12). HOLD: gerçek eşli telefon,
  gerçek HLS akışı ve MPRIS/welle bütünleşmeleri.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP122 — remote.mobile: PIN eşli telefon kararları (eş çift, koordinatör yazımı)

- Eş çift: yazan Step5 Preview ajanı akışını `OpenAI Chat stream ended
  without finish_reason` ile hiç dosya yazmadan kaybetti. KOORDİNATÖR
  DEVİR: koordinatör donmu çapayı kendisi okudu (on altıncı desen notu, bu
  kez kayıtın kendi çapası GERÇEK Python uygulamasıdır):
  `kaffeine_next/mobile.py` (blob 82cf5bf9…, 289 satır, `KaffeineMobile`)
  ve donmu yardımcıları (`mpegts.py`, `tv_center/lan.py`,
  `tv_center/streaming.py`, `tv_center/remote_controls.py`). Modülü ve
  testi koordinatör yazdı. İnceleyen Nemotron 550B modeli yine ulaşılamadı;
  gizli atlama yok.
- Yüzey: `portable/analysis/remote_mobile.py` — servis değişimi kararı
  (yeni program kimliği telefon HLS'ini durdurur, eski servis asla
  aktarılmaz; iki bildirim cümlesi), 8 saniyelik canlılık/akış ve 12
  saniyelik boşta kalma kararları, snapshot yanıtları (kaynak/kanal
  etiketleri, iki mobil kaynak ve gerekçeleri, akış feragatnamesi,
  masaüstü yetenek/ayar yanıtları, desteklenen diller, sabit
  `pi5_hardware_verified` yanlışı), altyazı yayınlama kararları (eşleme
  reddi, 1200 karakter, dilimle-sonra-süz altı çeviri kuralı ve 8/1200
  tavanları, kaynak/dil tavanları, durduruldu/kanal-değişti geçmiş
  sıfırlaması, istek+primed arabellek doğrulaması, 24 kayıt ve 90 saniye
  sınırları), uzak komut kapıları (girdi, hedef, video boolean, dört
  masaüstü altyazı kapısı ve ekli-olmayan RuntimeError, izin listesindeki
  yerel oynatıcı aktarımı ve bilinmeyen eylem RuntimeError), video
  etkinleştirme kapıları ve docstring cümleleri.
- Parite: donmu modül bir PYTHON modülü olduğu için sınırlı
  `git cat-file` ile (yardımcılarıyla birlikte) test-e-mülk geçici pakete
  yazılıp GERÇEK paket adıyla ithal edildi; donmu `KaffeineMobile`
  GERÇEKTEN örneklenip sentetik altyazı/ayar/komutlarla sürüldü: snapshot
  alan-alan (epoch damgası geçirilerek), `set_caption` yanıtları alan-alan
  (bayat durumda doğrulama yok, durduruldu'da geçmiş temizliği),
  `remote_command`/kontrol kapılarındaki HER ret cümlesi birebir,
  `enable_video` kapıları aynı cümlelerle; donmu `receive` sentetik tek
  programlı PAT datagramı ve sahte akışcıyla sürülerek servis değişimi
  (dur-ve-aktarma), bildirim cümlesi karşılaştırıldı; 20 ret cümlesi, 11
  donmu eşik ve docstring cümleleri sha1-doğrulanmış blob'da HARFİ (sarılmış
  cümle normalizasyonla, parçalı cümle parçalarıyla).
- KOORDİNATÖR TEST DÜZELTMELERİ (kendi koşuları yakaladı, commit öncesi):
  altı çeviri beklentisi donmu dilimle-sonra-süz sırasını yanlış okudu;
  geçmiş sayısı iki ekleme kuralını yanlış okudu; masaüstü değer kapıları
  ekli mobil OLMADAN çalıştırılıyordu; sarmalanmış docstring cümlesi
  normalizasyon gerektirdi; ayrışıklık denetimi adları karşılaştırıyordu
  (hub sabiti aynı adı FARKLI cümleyle taşıyor) — ad VE değer olarak
  düzeltildi.
- Kayıt: `remote.mobile` aday satırı UNVERIFIED (önceden MISSING): donmu
  ağaçta GERÇEK uygulama var ve kapıları port edildi. Temel satır etiketi
  sahibin şema kararına bırakılarak DOKUNULMADI.
- Testler: 32 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  1419 → 1451 OK (20 skipped); host 203 OK; `check.py` passed (UI 767 ve
  köprü derlemesi dahil); guard ok. Ağırlıklı ilerleme 16,5/59 = %27,97
  (PARTIAL 18, UNVERIFIED 30, MISSING 11). HOLD: gerçek eşli telefon,
  gerçek HLS akışı ve MPRIS/welle bütünleşmeleri.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP123 — settings.channels: kanal tercih kararları (eş çift, yazan tamamladı)

- Eş çift: yazan Step5 Preview ajanı BU SEFER tamamladı (683 satır) ve
  raporunu verdi: modül, alıntıların makine doğrulaması ve `import OK` +
  `py_compile OK`. Test dosyasını koordinatör yazdı (CP101-CP122 deseni).
  İnceleyen Nemotron 550B modeli yine ulaşılamadı; gizli atlama yok.
- Kayıt çapası `tv_center/channel_prefs.py` (blob 8bb2b3a8…, 95 satır) ve
  BU SEFER çapa GERÇEK uygulamadır (on yedinci desen notu): donmu ağaçta
  ayrıca aynı blob kimlikli İKİZ kopya
  (`source/worktrees/tihulu-media-fix-1108/tv_center/channel_prefs.py`) ve
  onun donmu tur-testi (`tests/test_tv_satellite_ai.py`, blob e16ec937…)
  var; ikiz test 26. satırda profil anahtarını ve 75-90 satırlarda
  yeniden-tarama koruma turunu doğruluyor. Yardımcılar: `channels_ui.py`
  (7adfb93a…), `satellite.py` (43303bc5…), `desktop.py` (e868052f…) ve
  `web_desktop.py` (0d4a7c89…). Temel satır etiketi sahibin şema kararına
  bırakılarak DOKUNULMADI.
- Yüzey: `portable/analysis/channel_prefs.py` — profil anahtarı kapıları
  (ülke, ortam, uydu üyelik; iki ret cümlesi), kanal kimlik anahtarı ve
  servis tipi; yükleme doğrulaması (2 MB aşım, tam sürüm-1/profil-eşleme,
  göç yok, varsayılan durum); satır yapı (initialized bayrağı, ilk inceleme
  hepsini içerir, dizin+10000 varsayılan sıra, yeni servis bayrağı, sıra +
  casefold isim sıralaması); editör süzgeç kararı (yedi kip) ve sayaç
  cümlesi; kalıcılık/birleştirme (5000 satır, anahtar, katı boolean
  kapıları, saklanan giriş/profil şekilleri, işlevsel birleştirme); eylem
  kararları (sık-kullanılan/icerik anahtarlama, yukarı-aşağı takas ve
  sınır, KeyError/ValueError retleri); çağırıcı kapıları (editör sessiz
  no-op, toplu içerme, uzak `channel_update` kapısı, ana liste
  görünürlüğü içerik→arama→süzgeç, editör açılış koruması, kaydetme
  sonucu ve kabul kararı) ve tarama koruma sorusu.
- Parite: donmu modül bir PYTHON modülü; sınırlı `git cat-file` ile
  (yardımcılarıyla) test-e-mülk geçici pakete yazılıp GERÇEK paket adıyla
  ithal edildi. Donmu `ChannelPreferences` test-e-mülk GEÇICI tercih
  dosyasıyla GERÇEKTEN örneklendi: kurucu retleri, `rows` yapısı
  (kanal nesnesi dışındaki tüm alanlar birebir), `save_rows` kalıcılığı
  (geçici dosyaya GERÇEK atomik yazım ve yeniden okuma), `update` uçtan
  uca kararlar (KeyError/ValueError, 5000/anahtar/katı-boolean retleri,
  ilk inceleme-hepsini-içer turu, başlatma sonrası yeni servisin dışında
  kalması) adayla BİREBİY karşılaştırıldı; 11 ret cümlesi, editör
  sabitleri ve yetenek cümleleri sha1-doğrulanmış blob'larında HARFİ
  (README cümleleri donmu yeni-satırları normalizasyonla); doğrulanan blob
  kimlikleri ağaçtan yeniden çözüldü; ikiz tur-testi blobu kaydedildi.
- KOORDİNATÖR TEST DÜZELTMELERİ (modülde hata yok, beklentiler donmu
  davranışa göre düzeltildi): altı çeviri dilimle-sonra-süz sırası; iki
  ekleme kuralı; masaüstü değer kapılarının ekli GUI sonrası çalışması;
  sarmalanmış docstring cümlesi; ad VE değer karşılaştırmalı ayrışıklık
  denetimi; `MAIN_LIST_DOCSTRING`/`EDITOR_NO_CHANNELS_SENTENCE`/
  `SCAN_PRESERVATION_NOTE` cümlelerinin `desktop.py`'de yaşadığı; donmu
  sayacın şablon değil f-string olduğu; görünürlük satırlarının frekans
  sorgusu için kanal nesnesi gerektirdiği.
- Kayıt: `settings.channels` aday satırı UNVERIFIED (önceden MISSING):
  donmu ağaçta GERÇEK uygulama var ve kararlar port edildi. Temel satır
  etiketi sahibin şema kararına bırakılarak DOKUNULMADI.
- Testler: 38 test (sözleşme + donmu parite + dürüstlük). Analiz suite
  1451 → 1489 OK (20 skipped); host 203 OK; `check.py` passed (UI 767 ve
  köprü derlemesi dahil); guard ok. Ağırlıklı ilerleme 16,75/59 = %28,39
  (PARTIAL 18, UNVERIFIED 31, MISSING 10). HOLD: gerçek editör turu,
  gerçek tarama dosyası ve sahip tercih dosyası.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP124 — record.unified: birleşik kayıt kararları (eş çift, akış kesildi, koordinatör yazımı)

- Eş çift: yazan Step5 Preview ajanının akışı bu turda yine kesildi
  (`OpenAI Chat stream ended without finish_reason`); koordinatör CP101-CP123
  desenini sürdürdü ve modülü (442 satır) ve testleri kendisi tamamladı.
  İnceleyen Nemotron 550B modeli yine ulaşılamadı; gizli atlama yok.
- Kayıt çapası `kaffeine_next/native_unified_recorder.h`
  (blob 36b84f94…, 483 satır, `class TihuluUnifiedRecorder`) ve BU SEFER
  çapa GERÇEK uygulamadır (on sekizinci desen notu): donmu ağaçta
  `patch_upstream.py` (e5de236e…) bu başlığı gerçekten upstream Kaffeine
  ağacına yamalıyor; yardımcılar `README.md` (33f9224d…) ve
  `UNIFIED_RECORDING.md` (0148a549…). Temel satır etiketi sahibin şema
  kararına bırakılarak DOKUNULMADI.
- Yüzey: `portable/analysis/record_unified.py` — desteklenen giriş ve canlı
  DVB kararları; başlatma koruma sırası (meşgul, kaydedilebilir bir şey
  yok, klasör, DVB etkin, FFmpeg yok, hedef var, FFmpeg başlatılamadı);
  durdurma kararı (DVB anahtarı mı, FFmpeg `q\n` sonlandırma mı —
  4000/850 ms açılması), yıkıcı sırası (`q\n`, 2200 ms, terminate, 600 ms,
  sonra AI/mux öldürmeleri) ve kaynak-değişti sonlandırması; yakalama
  bitişi (sıfır-dışı çıkış raporu, 8192 bayt alt sınır, kitaplığa ekleme,
  isteğe bağlı altyazı kapısı ve temiz-çıkış koşulu); AI bitişi (arıza
  koruma cümlesi, SRT varlığı, MKV-hedef-var reti) ve mux bitişi (hazır mı,
  arızada korundu mu); kitaplık kararı (sıfır boyut atlanır, tekilleştirme,
  başa ekleme, 500 yol sınırı); klasör kararı (kayıtlı klasör, Movies yeri,
  HOME son çaresi, `/TIHULU Recordings` eki) ve donmu sabitler (8192 bayt,
  500 yol, `TIHULU-` öneki, `yyyyMMdd-HHmmsszzz`, matroska, 160k, `en,de,tr`).
- Parite: donmu blob bir C++ başlık olduğu için burada ÇALISTIRILAMAZ
  (Qt, FFmpeg ve DVB aygıtı yok): her alıntı sabit ve cümle için
  sha1-doğrulanmı blob'da HARFİ satır varlığı, donmu başlatma/yıkıcı/bitiş
  işleyicilerinde KONUMSAL koruma sırası denetimleri ve tavan/zamanlayıcı
  aritmetik referansıyla doğrulandı; sınırlama test docstring'inde açık
  yazıldı. Sahiplik cümlesi `patch_upstream.py`'de DEĞİL, donmu README'nin
  "Real TV" maddesinde yaşıyor (satır 79) ve sarmalanmış düz metin
  normalizasyonla eşleştirildi — KOORDİNATÖR TEST DÜZELTMESİ (modülde hata
  yok, sadece cümlenin doğru evi).
- Kayıt: `record.unified` aday satırı UNVERIFIED (önceden MISSING): donmu
  ağaçta GERÇEK uygulama var ve kararlar port edildi. Temel satır etiketi
  sahibin şema kararına bırakılarak DOKUNULMADI.
- Testler: 32 test (sözleşme + donmu parite + dürüstlük); `-W
  error::ResourceWarning` altında da 32/32. Analiz suite 1489 → 1521 OK
  (20 skipped); host 203 OK; `check.py` passed (UI 767 ve köprü derlemesi
  dahil); guard ok. Ağırlıklı ilerleme 17,0/59 = %28,81
  (PARTIAL 18, UNVERIFIED 32, MISSING 9). HOLD: gerçek kaynak üzerinde
  gerçek kayıt, gerçek FFmpeg süreci ve sahip kayıt klasörü.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.
- KAYIT: `evidence/record-unified-cp124-20261207.json` (denetim CP165: bu bölüm kanıt dosyasını adlandırmıyordu).
## CP125 — record.formats: textcenter kayıt biçimi kararları (eş çift, yazan tamamladı)

- Eş çift: yazan Step5 Preview ajanı bu turda TAMAMLADI ve raporunu verdi
  (592 satır, 37 alıntı makine doğrulanmış). İkinci üye modeli yine
  ulaşılamadı;inde yerine koordinatör her iki blob'u bağımsız okudu.
- ÖNEMLİ DÜZELTME: kayıt gerekçesi "no recording-format source" YANLIÞÇIKTI.
  Donmu ağaçta GERÇK uygulama var (on dokuzuncu desen notu):
  `source/installed-package/textcenter/live_fm.py` (blob 971158c5…, 303
  satır, `encode_argv` 39-43) ve `live_tv.py` (blob adaf7252…, 307 satır,
  `tv_ffmpeg_argv` 87-100); TV modülü tavanı FM modülünden ithal eder
  (satır 28). Kayıt çapası olan `UNIFIED_RECORDING.md` yalnız belgedir.
  DERS: anahtar kelime araması yanlış negatife yol açtı (CP124'ün
  matroska sözcükleriyle arandı, oysa buradaki kodlayıcılar libmp3lame ve
  libx264); gerekçe yalnızca blob bulunarak doğrulanır.
- Yüzey: `portable/analysis/record_formats.py` — iki FFmpeg argüman listesi
  (FM: s16le 32 kHz mono PCM, `-vn`, libmp3lame 96k, mp3; TV: libx264
  ultrafast/zerolatency/crf 29/yuv420p/threads 2 + aac 96k 44100,
  fragmented mp4) ve isteğe bağlı ikinci çıkı PCM konuşma tap'ı; kayıt adı
  kararları (`%Y%m%dT%H%M%SZ` + `-FM-`/`-TV-` + frekans/kanal + ilk on
  oturum karakteri + uzantı; koşullu ifadenin TÜM birleşime bağlanması ve
  `xb` ayrıcalıklı açılış); Boolean bayrak kapıları (FM iki, TV üç) ve
  upstream tuner lease kapısı; kodlayıcı yokluk retleri donmu sırada
  (rtl_fm önce); kapsayıcı 1 GiB yazma kapısı ve canlı oynatmayı hiç
  durdurmaya iki farklı tavan cümlesi; listeleme kararları (donmu glob'lar,
  ters sıralama, sıfır boyut düşürmeden ÖNCE 100 sınırı, TV arşiv kapısı,
  `{name, bytes}` şekli) ve farklı donmu sıradaki iki ad koruması (FM
  uzantı-işaret-uzunluk, TV uzunluk-uzantı-işaret); donmu state değerleri
  (`audio/mpeg`, `video/mp4`, `rtl_fm → ffmpeg libmp3lame` etiketi).
- Parite: donmu blob'lar PYTHON modülleri; sınırlı `git cat-file` ile
  dilimleri test-e-mülk GERÇEKTEN çalıştırıldı: donmu `encode_argv`
  (39-43) ve `tv_ffmpeg_argv` (87-100, tv.tune satırının URL kapısı
  `local_tv_url_allowed` ile ikame, donmu loopback kapısını geçen bir URL),
  donmu ad satırları (136/158, girintisi soyulup koşullu True/False ile)
  ve donmu yazma kapısı KOŞUL ifadesi (tavana yakın/ tamam/üzerinde sentetik
  durumla, tavan blob'un kendi 30. satırından) adayla BİREBİR karşılaştırıldı;
  her alıntı sabit, docstring, ret ve tavan cümlesi sha1-doğrulanmış
  blob'larda HARFİ; blob kimlikleri ağaçtan yeniden çözüldü. Sınırlama:
  donmu IO yarıları (pipe, mutex, arşiv, HTTP) alıntı, çalıştırılmadı.
- KOORDİNATÖR TEST DÜZELTMELERİ (modülde hata yok, beklentiler donmu
  davranışa göre düzeltildi): dilimlere `return` satırı dâhil edilmeli
  (39-43 / 87-100); girintili ad satırları soyulmalı; TV argv testi donmu
  loopback kapısını geçen URL kullanmalı (`/stream/das-erste`); yazma kapısı
  ifadesi sentetik state ve blob'dan gelen `MAX_RECORD_BYTES` ister; TV
  state'in alıntılı `"backend"` anahtarı YOK (çeviri kwarg'ı değil);
  dürüstlük denetimleri ham metin değil AST (docstring meşru şekilde donmu
  yolları ve CP124 sınırını adlandırır).
- Kayıt: `record.formats` aday satırı UNVERIFIED (önceden MISSING): donmu
  ağaçta GERÇEK uygulama var ve kararlar port edildi. Temel satır etiketi
  sahibin şema kararına bırakılarak DOKUNULMADI.
- Testler: 45 test (sözleşme + donmu parite + dürüstlük); `-W
  error::ResourceWarning` altında da 45/45. Analiz suite 1521 → 1566 OK
  (20 skipped); host 203 OK; `check.py` passed; guard ok. Ağırlıklı
  ilerleme 17,25/59 = %29,24 (PARTIAL 18, UNVERIFIED 33, MISSING 8). HOLD:
  gerçek kaynak üzerinde gerçek kayıt, gerçek FFmpeg ve gerçek arşiv.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.
- KAYIT: `evidence/record-formats-cp125-20261207.json` (denetim CP165).
## CP126 — radio.rf.lab: RF spektrum tarama kararları (eş çift, ikinci üye bu tur çalıştı)

- Eş çift: yazan Step5 Preview ajanı bu turda TAMAMLADI (649 satır).
  İkinci üye modeli (Nemotron 550B) BU TUR GERÇEKTEN çalıştı ve modülden
  önce bağımsız inceleme yaptı: gerçek çapayı kendisi yeniden buldu,
  donmu satırları yeniden türetti ve kaydın temel çapasının yanlış modülü
  gösterdiğini bildirdi (temel etiket sahibin şema kararına bırakılarak
  DOKUNULMADI; bulgu kanıt kaydına yazıldı).
- Kayıt gerekçesi "no RF lab source" YANLIÞÇIKTI (yirminci desen notu):
  donmu ağaçta GERÇEK uygulama var —
  `source/installed-package/textcenter/fm_survey.py` (blob f63ee2cb…, 340
  satır; `survey_band` 56, `build_survey_command` 66, `parse_power_csv` 77,
  `FMSurveySupervisor` 147, `availability` 170-188). Kaydın temel çapası
  `tv_center/radio_ai.py:81` ise `decode_radio_live` canlı-çözümle CLI
  imzasıdır; uygulama değildir.
- Yüzey: `portable/analysis/radio_rf_lab.py` — yedi sabit, kullanıcı
  tarafından düzenlenemeyen tarama ön-ayarı ve desteklenmeyen bant reti;
  donmu sınırlar (256 000 bayt, 18 saniye, 87,5/108 MHz); sabit
  izin-listeli `rtl_power` komutu (`-d 0`, `-f <range>`, `-i 2s`, tek
  atışlık `-1`, HF profilleri için koşullu `-D` ve osmocom notu);
  `parse_power_csv` (yük sınırı reti, satır/kutu korumaları — 8 alan, 1
  kHz..1 MHz adım, sonlu, süpürme başına 1000 kutu — yinelenen kutu
  birleştirme, medyan + max(8.0, 3×MAD) eşiği, asimetrik yerel maksimum
  kuralı `>= prev` ve `> following`, medyan-üzeri sıralama ve
  `min(limit, 24)` aday sınırı); hazır olma kapıları donmu sırada
  (Linux, tek RTL2832U, RDS yakalaması etkin, SDR/USB çakışma reti
  birleştirilmiş süreç adlarıyla, rtl_power yok) ve hazır gerekçesi;
  gözetmen durum kararları (idle, running — oturum ve an çağıran
  tarafından verilir — `spectrum_candidate_not_station` etiketli
  snapshot, stop, finalize); başlatma/ön-uçuş/ikili-kayboldu/çıkış-
  taşması/kullanıcı-durdurma/azami-süre kararları ve her donmu ret
  cümlesi harfiyen.
- Parite: donmu blob bir PYTHON modülü; üst-düzey göreli ithalatları
  burada yüklenemez, bu yüzden SAF karar dilimleri sınırlı `git cat-file`
  ile test-e-mülk GERÇEKTEN çalıştırıldı: donmu sabitler ve
  `SURVEY_BANDS`, donmu `survey_band`/`build_survey_command`/
  `parse_power_csv` tanımları, donmu `availability` gövdesi (işbirlikçi
  stub'larıyla), donmu başlatma kapı gövdesi (ret denetimlerini geçen bir
  eşik gözcüsüyle), idle/running durum değişmezleri ve snapshot ifadesi
  adayla BİREBİR karşılaştırıldı (her bant, 4×4 hazır olma matrisi ve
  sınırlı/sınırsız sentetik CSV'ler); her alıntı sabit, docstring, ret ve
  not sha1-doğrulanmış blob'larda HARFİ (bitişik string literal'lar
  birleştirici normalizasyonla). Sınırlama: donmu işçi döngüsü (iş parçacığı,
  rtl_power süreci, kilit, heartbeat) alıntı, ÇALISTIRILMADI.
- KOORDİNATÖR TEST DÜZELTMELERİ (modülde hata yok, beklentiler donmu
  davranışa göre düzeltildi): dilim sınırları (availability 171-188;
  başlatma kapıları 212-219 — bir satır kayması dilimin sonuna çıplak
  `try:` sürüklemişti); exec edilen gövdelere yeniden girintileme;
  availability stub'ına rds işbirlikçisi; running durum değişmezine band
  adı ve sahte uuid/datetime (oturum ve an değerleri karşılaştırmaya
  dâhil değil); snapshot ifadesi stub self ile; plato yükünün medyan+MAD
  eşiğinin ÜZERİNDE olması; donmu çakışma ve hazır cümlelerinin f-string
  ve birleştirme olduğu; çıkış-hatası cümlesinin bitişik literal'lar
  olması; komut uzunluğunun 8 + isteğe bağlı bir `-D`; dürüstlük
  denetimlerinin ham metin değil AST olması.
- Kayıt: `radio.rf.lab` aday satırı UNVERIFIED (önceden MISSING): donmu
  ağaçta GERÇEK uygulama var ve kararlar port edildi. Temel satır etiketi
  sahibin şema kararına bırakılarak DOKUNULMADI.
- Testler: 54 test (sözleşme + donmu parite + dürüstlük); `-W
  error::ResourceWarning` altında da 54/54. Analiz suite 1566 → 1620 OK
  (20 skipped); host 203 OK; `check.py` passed; guard ok. Ağırlıklı
  ilerleme 17,5/59 = %29,66 (PARTIAL 18, UNVERIFIED 34, MISSING 7). HOLD:
  gerçek alıcıya karşı gerçek rtl_power taraması, gerçek çakışma
  tarayıcısı ve gerçek kilit.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.
- KAYIT: `evidence/radio-rf-lab-cp126-20261207.json` (denetim CP165).
## CP127 — record.ai.subtitles: kayıt sonrası altyazı kararları (eş çift, ikinci üye çalıştı)

- Eş çift: yazan Step5 Preview ajanı bu turda TAMAMLADI (796 satır).
  İkinci üye (Nemotron 550B) modülden önce bağımsız inceleme yaptı ve
  donmu satırları yeniden türetti; bulguları koordinatör tarafından
  blob'a karşı doğrulandı.
- Kayıt gerekçesi "no post-record subtitle source" YANLIÞÇIKTI (yirmi
  birinci desen notu): donmu ağaçta GERÇEK uygulama var —
  `source/installed-package/textcenter/postprocess.py` (blob cd00553c…,
  180 satır; `MAX_OFFLINE_SECONDS`/`MAX_INPUT_BYTES` 24-25,
  `decode_audio_command` 32, `RecordingTranscriber` 38) — "explicit
  OFFLINE post-processing of a previously saved FM/TV recording".
  Yardımcılar: `compute.py` (d1db4fc8…), `speech.py` (672ac7a9…),
  `transcripts.py` (d41c635c…), `http_app.py` (1364105e…).
  `kaffeine_next/live_srt.py` ayri bir yüzeydir (CANLI DVB altyazı oturumu),
  yalnız sınır olarak alıntılandı.
- Yüzey: `portable/analysis/record_ai_subtitles.py` — iş sınırları (600
  saniye, 1 GiB, `min(600,max_seconds)` kenetlemesi, `elapsed<max`
  döngüsü ve `elapsed>=max` limited kararı, `len(pcm)/(32000*2)` pencere
  aritmetiği, `duration<0.4` kısa pencere kesme, `end=min(max,
  elapsed+duration)` segment kenetlemesi, `round(elapsed,2)`); donmu
  `decode_audio_command` argüman listesi; `start` koruma yürüyüşü donmu
  sırada (iki dil doğrulaması, fm/dvb_tv ortamı, 150 karakter dosya adı,
  `_lookup_file` hedefleme, is_file, boyut, ffmpeg, hesaplama satırı hazır
  olma gerekçesiyle, tek işçi) ve her donmu hata türü korundu
  (ValueError'ler PostProcessError'lardan önce); işçi kararları
  (isinstance-strip transkript kapısı, hedef-varsa-çevrildi kapısı,
  `saved_recording:` kaynak kimliği, 170 karakterle kesilen "Translation
  unavailable: " notu, cancelled/limited/error/completed terminal
  durumları); idle/running durum şekilleri donmu alan sırasıyla; başlık
  satırı korumaları (32 hex oturum, fm/dab/dvb_tv, dil üyeliği,
  `0<=start<end<86400`); `translate_later` kapısı ve donmu motor
  etiketleri; SRT/VTT çıktı şekilleri (biçim kapısı, divmod saati, WEBVTT
  başlığı, `[UNTRANSLATED LANG]` işareti, denetim karakteri soyulması,
  SRT numaralandırma, 2000 satır sınırı).
- Parite: donmu blob'lar PYTHON modülleri; göreli ithalatları yüklenemez,
  bu yüzden SAF karar dilimleri sınırlı `git cat-file` ile test-e-mülk
  GERÇEKTEN çalıştırıldı: donmu sınırlar ve `decode_audio_command`,
  donmu `_clock`, donmu `export` gövdesi (stub self'in list()'i sentetik
  satırları döndürür, `_clock` blob'dan çalıştırılan donmu fonksiyonun
  kendisidir) ve donmu döngü/sınır ifadeleri adayla BİREBİR karşılaştırıldı
  (srt ve vtt, çevrili ve çevrilmemiş); her alıntı sabit, docstring, ret
  ve not sha1-doğrulanmış blob'larda HARFİ; `start` koruma SIRASI
  blob'un içinde konumsal olarak doğrulandı (ValueError/PostProcessError
  ayrımıyla). Sınırlama: donmu çalışma yarıları (ffmpeg pipe, whisper
  CLI, Argos, SQLite, HTTP, iş parçacığı) alıntı, ÇALISTIRILMADI; donmu
  docstring'in "30s?" yazısı (donmu baytlarda ASCII soru işareti) alıntı,
  hiçbir zaman bir sayıya çözülmedi.
- KOORDİNATÖR TEST DÜZELTMELERİ (modülde hata yok, beklentiler donmu
  davranışa göre düzeltildi): export dilimi kendi `def` satırını
  içermemeli (261-278); export exec'üne `re` bağlanmalı; stub'ın `_clock`'ı
  blob'dan çalıştırılan donmu fonksiyon olmalı; donmu dosya adi koruması
  boşluk kontrolü YAPMAZ (boş metin 150 içinde bir metindir, geçer);
  donmu denetim karakteri soyulması her karakteri KENDİ boşluğuyla
  değiştirir (çift boşluk kalır); SRT çıktı çeviriyi yalnız translated=True
  ile gösterir; döngü/sınır satırları `elapsed<self.max_seconds` biçiminde;
  anahtar kelime çakışmalarında birleştirme dict deseni gerekir.
- Kayıt: `record.ai.subtitles` aday satırı UNVERIFIED (önceden MISSING):
  donmu ağaçta GERÇEK uygulama var ve kararlar port edildi. Temel satır
  etiketi sahibin şema kararına bırakılarak DOKUNULMADI.
- Testler: 62 test (sözleşme + donmu parite + dürüstlük); `-W
  error::ResourceWarning` altında da 62/62. Analiz suite 1620 → 1682 OK
  (20 skipped); host 203 OK; `check.py` passed; guard ok. Ağırlıklı
  ilerleme 17,75/59 = %30,08 (PARTIAL 18, UNVERIFIED 35, MISSING 6). HOLD:
  gerçek kayıtlı dosyada gerçek transkripsiyon, gerçek ffmpeg/whisper
  zinciri ve gerçek transkript deposu.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.
- KAYIT: `evidence/record-ai-subtitles-cp127-20261207.json` (denetim CP165).
## CP128 — record.library: OLUMSUZ BULGU (ayrı kaynak yok; CP124+CP125 yüzeyi)

- Olumsuz bulgu turu (CP118/CP119 deseni): koordinatör kapsamlı konum
  araması yaptı ve kayıt kitaplığı için AYRRI bir donmu uygulama
  bulunmadığını BLOB KONUMUYLA doğruladı (anahtar kelime aramasıyla değil —
  CP125 dersi).
- Bulgu: kayıt kitaplığının her kararı iki daha önce port edilen yüzeyde
  çoktan korunmuş: Kaffeine birleşik kaydedicinin Recordings iletişim
  kutusu (`native_unified_recorder.h`: kitaplık düğmesi/etiketleri 66-73,
  `openLibrary` 401, `addToLibrary` 378-387 — sıfır boyut atlama,
  tekilleştirme, başa ekleme, 500 yol sınırı) CP124'te; textcenter canlı
  kaydedicilerin arşiv listelemesi (`live_fm.py` 289-295,
  `live_tv.py` 295-299 ve arşiv kapısı) CP125'te. Kaydın temel çapası
  `UNIFIED_RECORDING.md` yalnız belgedir.
- Arama kanıtı: dosya adı taraması (yalnız live_srt.py/subtitle_tracks.py),
  `openLibrary`/`class*Library` içerik taraması (yalnız CP124 yüzeyi ve
  `model_market.py`'nin ModelLibrary'sı — o ai.model.market satırıdır,
  kayıt kitaplığı DEĞİL), http_app.py "LIBRARY" yetenek satırının metin
  kitaplığı (makaleler/yer imleri) olduğu ve kaydedicilerin aynı arşivi
  paylaştığı.
- Kayıt: `record.library` aday satırı MISSING kalır (bu turda hiçbir şey
  port edilmedi, ağırlıklı kredi alınmadı); gerekçe olumsuz bulgu olarak
  güncellendi ve kanıt dosyası bağlandı. Ağırlıklı ilerleme değişmedi:
  17,75/59 = %30,08 (PARTIAL 18, UNVERIFIED 35, MISSING 6).
- Kapılar değişmedi: analiz 1682 OK (20 skipped); host 203 OK; `check.py`
  passed; guard ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.
- KAYIT: `evidence/record-library-cp128-20261207.json` (denetim CP165).
## CP129 — install.oneline: tek satır kurulum kararları (eş çift, SAHİP ONAYLI çevrimdışı port)

- Eş çift: yazan Step5 Preview ajanı bu turda TAMAMLADI (1049 satır).
  İkinci üye (Nemotron 550B) modülden önce bağımsız inceleme yaptı ve on
  bir karar yarısını satır çapalarıyla yayınladı; bulguları koordinatör
  blob'a karşı doğruladı.
- YENİ TEMEL KURAL: bu satır SAHİBİN AÇIK ONAYIYLA bir ÇEVRİMDIŞI karar
  yüzeyi portu olarak yapıldı (tek seferlik onay, kalıcı onay yok):
  hiçbir kurulum/merge/release İŞLEMİ yapılmadı, yapılmayacak; port
  yalnızca karar ve cümleleri taşır.
- Kayıt gerekçesi "source archive only; no installer" YANLIÞÇIKTI (yirmi
  ikinci desen notu): donmu ağaçta GERÇEK uygulama var —
  `source/installed-package/kaffeine_next/install.sh` (blob 7eb12290…, 283
  satır; satır 3: "Install TIHULU's Kaffeine-based TV application
  alongside system Kaffeine.").
- Yüzey: `portable/analysis/install_oneline.py` — platform koruması
  (çekirdek adı + os-release varlığı) ve dağıtım kapısı (` $ID $ID_LIKE `
  dolgulu case konusu, dört donmu aile işareti); root/kullanıcı reti;
  argüman kapısı (üç bayrak, KULLANIM çıkışı 2 — dosyadaki tek exit-2);
  bağımlılık planı (31 paket, `-y --no-install-recommends`, isteğe bağlı
  analog ikili); hedef dizin/izin planları (mode 755 yardımcılar, mode 755
  başlatıcı ve semlink, `test -x` tuzağı); es-yaşam kararları (üç terimli
  migration koruması `cp -n` ile, kaffeinerc kopya koruması, korunan
  sistem-Kaffeine bannerları); yapı ortamı kararı (`env -i`, dört
  Conda/Qt işareti); versiyon/tag sabitleri (branch pin + override,
  upstream SHA, SQL düzeltme kapısı, her zaman zorunlu sidecar yeniden
  kurulum, worktree temizlik); yapı hatası kararları (başlatıcı
  geri tutulur); özel logo kararları (düzgün dosya, PNG imzası, 4 MiB,
  korunan portre); başlatıcı kararları (xcb, NVIDIA-farkında VLC profili,
  YALNIZCA ilk argümanla eşleşen case ve shift, autoplay opt-in, temiz
  ortam); AI baseline ve DAB kararları; dokuz kapanış cümlesi
  (`$HOME`/`$APPROOT` delikleri metin olarak).
- KOORDİNATÖR MODÜL DÜZELTMESİ (bu turdaki TEK gerçek aday hatası):
  donmu `case "${1:-}"` YALNIZCA ilk argümanla eşleşir (`*)` dalı yok);
  port tüm argv'yi tarıyordu. `launcher_argument_decisions` ilk-argüman
  semantiğine ve shift'e göre düzeltildi. Ayrıca koordinatör kendi test
  beklentilerini düzeltti: exit-1 bazen echo'nun SONRAKİ satırında (iki
  satır penceresi), boş case konusu " $ID $ID_LIKE " üç boşluk.
- Sıra satırı notları: install.preservation'ın gerçek uygulaması BU
  blob'un içinde (bannerlar 29-30, migration 56-63, rc kopya 65-68) —
  burada port edildi, satırın kendisi yeniden yapılmadı; install.rollback
  adlı `versions/` tablosu donmu ref'te YOK (kök ağaçta yalnız belge ve
  source/), bu yüzden bu dosyadaki tag/rollback yakın kararları burada
  port edildi ve satır çözümsüz kalıyor.
- Kayıt: `install.oneline` aday satırı UNVERIFIED (önceden MISSING): donmu
  ağaçta GERÇEK uygulama var ve kararlar port edildi. Temel satır etiketi
  sahibin şema kararına bırakılarak DOKUNULMADI.
- Testler: 53 test (sözleşme + donmu parite + dürüstlük); `-W
  error::ResourceWarning` altında da 53/53. Analiz suite 1682 → 1735 OK
  (20 skipped); host 203 OK; `check.py` passed; guard ok. Ağırlıklı
  ilerleme 18,0/59 = %30,51 (PARTIAL 18, UNVERIFIED 36, MISSING 5). HOLD:
  gerçek makinede gerçek kurulum (apt/dpkg/cmake zinciri ve gerçek
  sistem-Kaffeine es-yaşamı).
- Kurulum/merge/release HOLD; kurulu uygulama, kurulum artefaktı ve sahip
  verisi değişmedi.
- KAYIT: `evidence/install-oneline-cp129-20261207.json` (denetim CP165).
## CP130 — install.preservation: ÇAPRAZ REFERANS (gerçek uygulama CP129'da)

- Olumsuz bulgu turu (CP128 deseni): koordinatör konum aramasını
  yaptı ve satırın AYRII bir es-yaşam uygulaması olmadığını BLOB
  KONUMUYLA doğruladı.
- Bulgu: kaydın temel çapası `kaffeine_next/README.md` satır 32
  ("system Kaffeine executable and personal channel database are
  preserved") yalnız belgedir (DOC_ONLY). Gerçek uygulama CP129'UN KENDİ
  çapası olan `install.sh`'nin içindedir: korunan sistem-Kaffeine
  bannerları (29-30), üç terimli legacy migration koruması ve
  `cp -n` ile sınırlı kopya (56-63), kaffeinerc kopya koruması (65-68).
  Bu es-yaşam kararları CP129'da (`install_oneline.py`) HARFİYEN port
  edildi ve 53 testin koruması altında.
- Kayıt: `install.preservation` aday satırı MISSING kalır (bu turda bu
  satır için hiçbir şey port edilmedi, ağırlıklı alınmadı); gerekçe
  çapraz referans olarak güncellendi ve kanıt bağlandı. Ağırlıklı
  ilerleme değişmedi: 18,0/59 = %30,51 (PARTIAL 18, UNVERIFIED 36,
  MISSING 5).
- Kapılar değişmedi: analiz 1735 OK (20 skipped); host 203 OK;
  `check.py` passed; guard ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.
- KAYIT: `evidence/install-preservation-cp130-20261207.json` (denetim CP165).
## CP131 — install.rollback: OLUMSUZ BULGU (adlı `versions/` tablosu donmu ref'te YOK)

- Olumsuz bulgu turu: koordinatör konum aramasını yaptı ve satırın adını
  andığı `versions/` tablosunun donmu ağaçta VAR OLMADIĞINI doğruladı:
  kök ağaç yalnız `.gitignore`, `README.md`, `READY_FOR_REVIEW.txt`,
  `SECURITY-REVIEW.txt`, `manifest.json` ve `source/`; yinelemeli listelemede
  `versions/` altında SIFIR yol; rollback uygulaması hiçbir yerde yok.
- Bulgu: satirin gerçek tag/rollback yakın yüzeyleri CP129'UN çapası
  `install.sh`'nin içindedir — branch pin + override (106-108), upstream
  SHA pin ve reti (115-120), her zaman zorunlu sidecar yeniden kurulum
  (198-201) ve korumalı worktree temizliği (98-101) — hepsi CP129'da
  HARFİYEN port edildi ve 53 testin koruması altında.
- Kayıt: `install.rollback` aday satırı MISSING kalır (bu satır için hiçbir
  şey port edilmedi); gerekçe olumsuz bulgu olarak güncellendi (205 → 138
  karakter, guard sınırı) ve kanıt bağlandı. Ağırlıklı ilerleme
  değişmedi: 18,0/59 = %30,51 (PARTIAL 18, UNVERIFIED 36, MISSING 5).
- ÖNEMLİ: kalan MISSING satırlarının tamamı (tv.epg, tv.timeshift,
  record.library, install.rollback) olumsuz bulgu/çapraz referansla
  kayıtlıdır; yeni port için izinli hedef KALMAMIŞTIR.
- Kapılar değişmedi: analiz 1735 OK (20 skipped); host 203 OK;
  `check.py` passed; guard ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## OTONOM DÖNGÜ DURDURULDU (sahip kararı, 2026-12-08)

- Sahip "otomasyonu durdur" talimatı verdi; koordinatör otonom döngüyü
  kapattı: çalışan ajan YOK, yeni çift BAŞLATILMADI, bekleyen iş YOK.
- Son durum: ağaç temiz, HEAD = uzak = b3f66fa; 59/59 satır çözüldü
  (18 PARTIAL + 36 UNVERIFIED + 5 olumsuz bulgu/çapraz referans);
  ağırlıklı ilerleme %30,51 (18,0/59); tüm kapılar yeşil
  (analiz 1735 OK/20 skip, host 203 OK, check.py passed, guard ok).
- YENİDEN BAŞLATMA KOŞULLARI (açık sahip talimatı olmadan başlamayacak):
  1. registry şema kararı (doğrulanmış fixture'ların engel sayılmaması ve
     gerçek-uygulama kanıtlanmış temel satır etiketleri),
  2. kabul kapısı yetkisi (gerçek donanım/kayıt/FFmpeg/rtl_power kurulumu
     ile UNVERIFIED satırların terfisi),
  3. veya yeni bir hedef/row tanımı.
- Bu kayıt döngünün durduğunu ve nedenini kalıcı olarak belgeye alır;
  CP124-CP131 kanıtları `docs/portable-next/evidence/` altındadır.
- KAYIT: `evidence/install-rollback-cp131-20261207.json` (denetim CP165).
## CP132 — ŞEMA /2 EVRİMİ: sahip onaylı, doğrulanmış parite kanıtı artık engel değil

- SAHİP KARARI (owner authorization, 2026-12-09): "doğrulanmış parite
  kanıtları engel sayılmasın" — registry şeması /1'den /2'ye KASITLI
  evrimle geçti; guard'ın kendi /1 docstring'inin öngördüğü yol
  ("deliberate future schema evolution with an owner-review record")
  kullanıldı.
- Ne değişti:
  1. `feature-preservation.json`: `schema` = portable-next-feature-
     preservation/2; yeni ZORUNLU üst düzey anahtar `owner_review`
     (date 2026-12-09, decision parity_evidence_not_a_blocker,
     authorized_by owner, schema_from .../1) — sahte/eksik/kendi kendine
     atılmış kayıt yapısal hatadır (bad_owner_review).
  2. Her satırın `candidate` alanına `parity_verified` (bool) eklendi:
     true = o satırın portunun donmu kaynağa bağlılığı KANITLI
     (donmu kod gerçekten çalıştırılmış/byte-exact/verbatim kanıt) —
     mekanik olarak kanıt dosyasındaki parite-yöntemi dilinden
     belirlendi, 19 satır true; MISSING satırlar false; ayrıca
     parity_verified=true + MISSING ilişkisi reddedilir
     (parity_verified_without_port).
  3. `readiness()` politikası: parite-doğrulanmış satırlar artık
     `not_preserved` ENGELİ sayılmaz (sahip kararı); kalan kapıları
     ÇALIŞMA ZAMANI kabulüdür ve bu iki küresel bayrakta kaldığı için
     `--require-ready` HÂLÂ exit 3 (HOLD). HİÇBİR BAYRAK ÇEVRİLMEDİ:
     baseline_identity_verified ve runtime_parity_verified ikisi de
     false; kendi kendine atama hâlâ yapısal hata.
- Ölçüm değişmedi (PARTIAL=0,5 / UNVERIFIED=0,25 -> %30,51, 18,0/59);
  değişen ENGEL MUHAŞEBESİ: eski 117 portlama/kabul engeli yerine
  doğru döküm — 40 not_preserved + 59 data_fixture + 2 küresel = 101,
  ve 19 parite-doğrulanmış satır yalnızca çalışma zamanı kabul kapısında
  bekliyor (sahte bir "verified" etiketi DEĞİL).
- Kapılar: preservation 48 OK; analiz 1735 OK (20 skip); host 203 OK;
  `check.py` passed; `-W error::ResourceWarning` altında preservation+
  analiz 1763 geçti / 20 skip, sıfır uyarı. Guard `--check` ok,
  `--require-ready` exit 3 (doğru HOLD).
- Testler: /2 kuralları için yeni sınıf (SchemaTwoEvolutionTests):
  eksik/sahte/kısmi owner_review reddi, takvim doğrulaması, parity_verified
  tip/çelişki kontrolleri, bayrak kaldırılınca engelin geri dönmesi;
  eski politikayı kodlayan test yeni politikaya göre güncellendi.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.
- KAYIT: `docs/portable-next/feature-preservation.json` içindeki `owner_review` bloğu — bu karar kanıtının kendisidir (ayrı dosya yok; denetim CP165).
## CP133 — GERÇEK KABUL ÇALIŞMASI (sahip yetkisi, seçenek B): donmu kod GERÇEKTEN çalıştırıldı

- SAHİP YETKİSİ (2026-12-09, seçenek B): tek seferlik gerçek kabul
  çalışması yetkisi verildi. Koordinatör donmu textcenter modüllerini
  sınırlı `git cat-file` ile test-e-mülk geçici pakete
  (/tmp/opencode/cp133_frozen_textcenter, çalışma sonrası silindi)
  yazıp GERÇEK makinede çalıştırdı; her donmu==port karşılaştırması
  script içinde assert edildi.
- GERÇEK ORTAM: Linux; Nooelec NESDR SMArt v5 (RTL2838, 0bda:2838, USB
  1-1.2.2), rtl_usb_count=1, dvb_frontends=2; rtl_power/rtl_fm/redsea/
  welle-cli/ffmpeg/whisper-cli/nvidia-smi mevcut; çakışan SDR sahibi YOK
  (frozen find_receiver_conflicts -> []); ffmpeg 6.1.1.
- GERÇEK HAZIR OLMA: frozen availability("fm") ->
  {"ready": true, "reason": "Manual single-shot FM broadcast / RDS
  energy survey available; transmissions cannot be identified by power"};
  ported survey_availability AYNI gerçek girdilerle BİREBİR aynı dict.
- GERÇEK TARAMA: frozen build_survey_command("rtl_power","fm")
  (portla assert edildi) ile tek atışlık gerçek tarama
  (rc=0, 18 sn/256001 bayt sınırında). frozen parse_power_csv ve ported
  parse_power_csv AYNI gerçek yük üzerinde BİREBİR: iki gerçek aday —
  98.671 MHz (+10.3 dB) ve 105.878 MHz (+10.2 dB), ikisi de
  "unidentified_rf_energy" (istasyon adı/DVB/RDS iddiası YOK).
- GERÇEK FFMPEG: frozen decode_audio_command (== ported) sentetik 3 sn
  WAV üzerinde çalıştı -> 192000 bayt PCM = tam 3.0 sn (ported pencere
  aritmetiği GERÇEK baytta doğrulandı); frozen encode_argv (== ported
  fm_encode_argv) aynı PCM üzerinde çalıştı -> 36765 bayt GERÇEK MP3
  (ID3 magic).
- SINIRLAR (sahte iddia YOK): rtl_fm RDS/DAB çözme, istasyon çözümleme,
  TV relay (operatör MPEG-TS uç noktası gerekir), Whisper/Argos transkripsiyon
  (model varlıkları sahip provizyonu) ve Kaffeine cmake/dpkg kurulumu
  çalıştırılmadı; hiçbir yayın hizmeti, sinyal veya alıcı sahipliği
  iddia edilmedi.
- KAYIT: `evidence/real-acceptance-cp133-20261209.json`. Registry
  DEĞİŞMEDİ: iki küresel bayrak hâlâ false (CP132), data_fixture_verified
  hâlâ false, PRESERVED mekanik olarak doğrulanmış fixture istediği için
  satırlar UNVERIFIED kalır; ağırlıklı ölçüm %30,51 (18,0/59) değişmedi.
- Kapılar: analiz 1735 OK (20 skip); host 203 OK; preservation 48 OK;
  `check.py` passed; guard --check ok, --require-ready exit 3 (HOLD).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP134 — GERÇEK DONANIM KABUL TURU (sahip yetkisi, seçenek B): frozen compute GERÇEKTEN çalıştırıldı

- SAHİP YETKİSİ (2026-12-09, seçenek B devamı): donmu textcenter
  compute modülü sınırlı `git cat-file` ile test-e-mülk geçici pakete
  (/tmp/opencode/cp134_frozen, çalışma sonrası silindi) yazılıp GERÇEK
  makinede çalıştırıldı; her donmu==port karşılaştırması script içinde
  assert edildi.
- GERÇEK DONANIM: NVIDIA GeForce RTX 5080 (gerçek nvidia-smi sondası
  ile ALGILANDI, runtime_ready=false — "model/backend CUDA uyumluluğu
  doğrulanmadı"); NPU YOK (/dev/hailo*, OpenVINO cihazı yok); CPU
  x86_64; whisper.cpp CLI sürücüsü mevcut ama model YAPILANDIRILMADI
  (ready_cpu=false — donmu kural: model önceden kurulmuş olmalı).
- GERÇEK OTO SEÇİM: frozen choose_backend(profile,"auto") =
  {"selected":"cpu","ready":false,"detected_device":"x86_64",
  "reason":"No compatible installed speech executable/model"} ve ported
  AYNI profil üzerinde BİREBİR aynı dict — yani donmu politika
  ("auto DOĞRULANMIŞ çalışma zamanını seçer, NPU/GPU'nun keyfisiz modelleri
  çalıştırabileceğini asla varsaymaz") GERÇEK RTX 5080'i olan bir
  makinede gerçekten çalıştırıldı ve cihazı "hazır" İLAN ETMEDİ.
- GERÇEK AÇIK SEÇİMLER: cpu/gpu/npin üçünde de frozen==ported;
  gpu seçimi gerçek cihaz adını ("NVIDIA GeForce RTX 5080") doğru
  bildirdi ve "Selected hardware is detected only or model runtime is
  missing" gerekçesini verdi; npu "No NPU detected" bildirdi.
- GERÇEK RETLER: choose_backend(...,"tpu") ve ("") -> "Backend must be
  auto/cpu/gpu/npu"; validate_language("xx") -> "Not a language
  supported by the installed Whisper tokenizer"; frozen==ported.
- SINIRLAR (sahte iddia YOK): Whisper çIKARIMI yok (model yok), Argos
  çEVİRİSİ yok (kurulu dil çifti yok), GPU CUDA hazırlığı iddiası yok,
  model indirme/ağ/kurulum yok.
- KAYIT: `evidence/real-hardware-cp134-20261209.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): satırlar UNVERIFIED kalır, iki küresel
  bayrak false, ağırlıklı ölçüm %30,51 (18,0/59) değişmedi.
- Kapılar: analiz 1735 OK (20 skip); host 203 OK; preservation 48 OK;
  `check.py` passed; guard --check ok, --require-ready exit 3 (HOLD).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP135 — GERÇEK ÖN-AYAR KABUL TURU (sahip yetkisi, seçenek B): yedi bant gerçek donanımda

- SAHİP YETKİSİ (2026-12-09, seçenek B devamı): donmu fm_survey modülü
  test-e-mülk geçici pakete yazılıp GERÇEK NESDR SMArt v5 (RTL2838)
  üzerinde YEDİ bant ön-ayarının TAMAMI için çalıştırıldı.
- Gerçek sonuçlar (hepsi rc=0, tek atışlık, sınırlı):
  fm 87.5M:108M:125k — 8 süpürme, 256 kutu, 3 aday; dab
  174M:240M:250k — 24 süpürme, 384 kutu, 1 aday; aprs 144M:146M:12k —
  1 süpürme, 256 kutu, 1 aday; drm 1M:22M:50k (-D) — 8 süpürme,
  519 kutu, 0 aday; rtty 2M:18M:25k (-D) — 6 süpürme, 768 kutu,
  18 aday; navtex 450k:560k:2k (-D) — 1 süpürme, 64 kutu, 1 aday;
  weatherfax 2M:18M:25k (-D) — 6 süpürme, 768 kutu, 24 aday.
- DOĞRULANANLAR (script içinde assert edildi): yedi bant için frozen
  survey_band == ported ön-ayar; frozen build_survey_command == ported
  komut (HF bantlarda -D GERÇEKTEN eklendi, diğerlerinde GERÇEKTEN yok);
  gerçek rtl_power her donmu aralığı kabul etti; frozen
  parse_power_csv == ported ayrıştırma AYNI gerçek yük üzerinde (süpürme,
  kutu, taban, eşik, adaylar ve dürüstlük notu birebir).
- DÜRÜSTLÜK: tüm adaylar unidentified_rf_energy; istasyon adı, DVB/RDS/
  DAB/NAVTEX/APRS çözümü veya sinyal iddiası YOK. Gerçek aday sayıları
  çalışmalar arasında değişir (RF gerçektir) — iddia edilen şey donmu==port
  eşitliğidir, sabit bir sonuç değil.
- KAYIT: `evidence/real-presets-cp135-20261209.json`. Registry DEĞİŞMEDİ
  (CP133 politikası): satır UNVERIFIED kalır, bayraklar false, ağırlıklı
  ölçüm %30,51 (18,0/59).
- Kapılar: analiz 1735 OK (20 skip); host 203 OK; preservation 48 OK;
  `check.py` passed; guard --check ok, --require-ready exit 3 (HOLD).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP136 — RUST PİLOTU TAMAMLANDI (record.ai.subtitles): 21/21 kapı yeşil, 908/908 birebir

- SAHİP TALİMATI ("devam et artik beni bekleme", 2026-12-09): CP127'nin
  Rust pisti (rust-anything 5.2.0, pyo3, toolchain 1.97) izole
  worktree'de bitirildi. Kurulum/merge/release/HOME/kanal/kayıt/model
  dokunulmadı; registry bayrağı çevrilmedi.
- GERÇEK SONUÇ: `rust-anything build` + `diff` 908/908 vaka BİREBİR;
  `rust-anything gate` TÜM kapılardan geçti (exit 0): fmt, clippy,
  cargo test, unsafe, lockfile, advisories, ported, size (914 satır
  Rust / 586 satır Python), literals (2 tanesi recorded-literal ile
  muaflıkta), runtime, spawns, tests, error cases, panics (3 INFALLIBLE),
  build, recording (908 kasa değişmemiş), coverage (235 satırın 218'i,
  %92), api (38 ihracat), behavior 908/908, held-out 1001 taze + 199
  bozulmuş girdi — hepsi orijinalle aynı.
- BU TURDA DÜZELTİLEN PYTHON SEMANTİĞİ (portta bastırma YOK, hepsi
  hesaplanır): karşılaştırma kuralları (sayı<sayı, str<str, liste
  eleman-eleman; diğer her çift operatöre özgü TypeError), subscript
  kuralları (dict anahtar/KeyError; str ve list için yorumlayıcının
  kendi mesajları; 'not subscriptable'), yineleme kuralları (dict
  anahtarlar, str karakterler, boş olan hiçbir şey üretmez — bu yüzden
  subtitle_export({}) boş string), Python `and` karar veren operandı
  döndürür (caption_language_allowed), özel float kodlaması
  ({"$num": NaN/Infinity/-Infinity/-0}) her semantiğe çözülüp geri
  kodlanır, açık None ile eksik argüman AYRİ tutulur (fmt/separator/
  start_gate bayrakları elle (*args, **kwargs) bağlaması; None fmt donmu
  ValueError'unu üretir, None separator "None" olarak basalır),
  lookup_recording taraf-bazlı (çağrılabilir olmayan yüzey için '' object
  is not callable'), start_gate'un `selection or {}` ve .get okumaları,
  final_job_status üyeliği (0/0.0/False hepsi tamamlanır), segment_end
  min()/add kuralları, satır okumaları subscript ile (eksik anahtar
  KeyError) ve marker zincirlemesinin donmu sırası.
- SINIRLAR (sahte iddia YOK): Whisper çIKARIMI, Argos çEVİRİSİ, ffmpeg
  kullanımı, donanım, ağ ve KURULUM yok — pist yalnızca karar yarısının
  birebir hesaplandığını kanıtlar; kurulu uygulama hakkında hiçbir şey
  iddia etmez. Krate program başlatmaz, kütüphane yüklemez, kendi
  dışından dosya dahil etmez (gate runtime/spawns kontrolleri).
- KAYIT: `evidence/rust-pilot-cp136-20261209.json`. Registry DEĞİŞMEDİ
  (CP133 politikası): record.ai.subtitles CP127 satırını korur (PARTIAL /
  parity_verified), iki küresel bayrak false, data_fixture_verified
  false; ağırlıklı ölçüm %30,51 (18,0/59) değişmedi.
- Kapılar: pytest portable/analysis + portable/host -> 1918 passed,
  20 skipped; guard --check ok (exit 0); guard --require-ready exit 3
  (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.
- NOT (denetim CP165): bu pilotun kapısı aracın ERKEN sürümünde 21/21 olarak
  koşuldu; sonraki 26 pilot 20/20. İki yerde de aynı sayı yazılı — kapsama
  farkı değil, araç sürümü farkı; olumsuz biçimde de gizlenmedi.
## CP137 — İKİNCİ RUST PİLOTU (tv.epg): 20/20 kapı yeşil, 351/351 birebir, mesajlar dahil

- SAHİP TALİMATI ("devam et artik beni bekleme", 2026-12-09, CP136
  devamı): bayt-birebir Rust kanıtı bir sonraki donmu karar yarısına,
  tv.epg yüzeyine uzatıldı. Kurulum/merge/release/HOME/kanal/kayıt/
  donanım/anten dokunulmadı; registry bayrağı çevrilmedi.
- GERÇEK SONUÇ: `tv_epg.py`'nın yedi ihracatının Rust portu
  (`portable/analysis/rust/tv-epg-rs`) rust-anything kapılardan TAMAMEN
  geçti (exit 0): 351/351 kayıt birebir VE `--messages` ile hata
  METİNLERİ de birebir; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (443 satır Rust / 409 satır Python), literals
  (1 tanesi recorded-literal ile muaflıkta), runtime, spawns, tests,
  error cases (hataya çalışan üç fonksiyonun üçünde de kayıtlı hatalı
  vaka var), panics, build, recording, coverage (133 satırın 129'u,
  %96 — kalan hiç alınmayan DVB dalı ve modül sabitleri), api, behavior.
- BU TURDA DÜZELTİLEN PYTHON SEMANTİĞİ (portta bastırma YOK): donmu
  küme üyeliği ADMI önce hashler — list/dict "unhashable type" hatası
  verir, hashlenebilir ama str olmayan değerler reddin cümlesinin
  birleşimine ("can only concatenate str (not \"int\") to str") düşer;
  `epg_table_declaration` sözlük okuması niteleyici kararından ÖNCE
  çalışır (bilinmeyen ad KeyError, hashlenemez TypeError); donmu reason
  birleşiminde çağıranın değeri SOLDA olur (list için "can only
  concatenate list (not \"str\") to list", int için "unsupported operand
  type(s) for +: 'int' and 'str'"); özel float kodlaması truthiness,
  str() ve hata yazımlarına çözülür (NaN adı hashlenebilir bir float
  olduğu için "float" yazımlı birleşim reddine düşer); Python str.find/
  dilimleme KOD NOKTALARINDA çalışır; donmu .get okumaları truthy
  olmayan eşleme için AttributeError, eksik reason için KeyError üretir
  ve dict update donmu anahtar sırasını korur.
- SINIRLAR (sahte iddia YOK): EIT/EPG yakalama, DVB ön ucu, welle-cli,
  survey, donanım, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN karar
  yarısının birebir hesaplandığını kanıtlar. tv.epg satırı CP118
  gerekçesiyle (donmu ağaçta hiç EPG uygulaması yok) MISSING kalır;
  bu pilot eksik yerli uygulamayı bir iddia OLUŞTURMAZ.
- KAYIT: `evidence/rust-pilot-tv-epg-cp137-20261209.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): satır MISSING kalır, iki küresel bayrak
  false, data_fixture_verified false; ağırlıklı ölçüm %30,51 (18,0/59).
- Kapılar: pytest portable/analysis + portable/host -> 1918 passed,
  20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP138 — ÜÇÜNCÜ RUST PİLOTU (tv.timeshift): 20/20 kapı yeşil, 722/722 birebir, %100 coverage

- SAHİP TALİMATI ("devam et artik beni bekleme otomize git",
  2026-12-09, CP137 devamı): bayt-birebir Rust kanıtı tv.timeshift
  yüzeyine uzatıldı. Kurulum/merge/release/HOME/kanal/kayıt/donanım/
  anten dokunulmadı; registry bayrağı çevrilmedi.
- GERÇEK SONUÇ: `tv_timeshift.py`'nın dört ihracatının Rust portu
  (`portable/analysis/rust/tv-timeshift-rs`) rust-anything kapılardan
  TAMAMEN geçti (exit 0): 722/722 kayıt birebir VE `--messages` ile hata
  metinleri de birebir; coverage 93/93 satır (%100); held-out 57 taze +
  50 bozulmuş girdi özgün; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (292 satır Rust / 242 satır Python), literals
  (2 tanesi recorded-literal ile muaflıkta — kaydedicinin kendi
  sonlu-olmayan float kodlaması), runtime, spawns, tests, error cases,
  panics, build, recording, api.
- KAYIT YÖNTEMİ: biriminin KENDİ testleri ile kayıt
  (`record --messages --from-tests -- python3 -m unittest
  test_tv_timeshift`), üzerine üretilen girdiler — 722 vaka.
- BU TURDA DÜZELTİLEN PYTHON SEMANTİĞİ (portta bastırma YOK): donmu
  yapılandırma nesnesi köprünün `{"$object": ad, "attrs": {...}}`
  şeklinde geçer — port playback_delay_ms'yi buradan okur, erken dönüş
  yollarında AYNEN yankılar ve donmu `replace(config,
  playback_delay_ms=...)` için alan sırasını koruyarak yeniden kurar;
  yabancı bir nesne için AttributeError kendi tür adıyla yükselir;
  `type(x) is int` KESİN'dir (bool, float ve özel float'lar int değil;
  JSON'a sığmayan Python int'i `$int` işaretçisiyle gelir ve yine
  int'tir); donmu `!=` ve `0 <= x <= playback_delay_ms` pencereleri
  Python == / <= ile karşılaştırır (karşılaştırılamayan çiftte
  yorumlayıcının TypeError'u iki operand adıyla); `and` donmu sırada
  kısa devre yapar (primed, int kontrolü, pencere, release_fresh);
  sınırlı gecikme karşılaştırması yorumlayıcının >= kurallarını, bölme
  GERÇEK bölmeyi (operand TypeError'u ve sığmayan int için OverflowError)
  ve '{:.1f}' bir ondalık ile yorumlayıcının küçük harfli nan/inf
  yazımlarını kullanır.
- SINIRLAR (sahte iddia YOK): timeshift dosyası, DVB ön ucu, oynatıcı,
  FIFO, donanım, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN karar
  yarısının birebir hesaplandığını kanıtlar. tv.timeshift satırı CP119
  gerekçesiyle (donmu ağaçta timeshift denetleyicisi/kaydedicisi yok)
  MISSING kalır.
- KAYIT: `evidence/rust-pilot-tv-timeshift-cp138-20261209.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): satır MISSING kalır, iki küresel bayrak
  false, data_fixture_verified false; ağırlıklı ölçüm %30,51 (18,0/59).
- Kapılar: pytest portable/analysis + portable/host -> 1918 passed,
  20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP139 — DÖRDÜNCÜ RUST PİLOTU (asr.singing): 20/20 kapı yeşil, 341/341 birebir

- SAHİP TALİMATI ("devam et artik beni bekleme otomize git",
  2026-12-10, CP138 devamı): bayt-birebir Rust kanıtı asr.singing
  yüzeyine uzatıldı. Kurulum/merge/release/HOME/kanal/kayıt/donanım/
  anten dokunulmadı; registry bayrağı çevrilmedi.
- GERÇEK SONUÇ: `singing.py`'nin iki ihracatının Rust portu
  (`portable/analysis/rust/singing-rs`) rust-anything kapılardan TAMAMEN
  geçti (exit 0): 341/341 kayıt birebir VE `--messages` ile hata
  metinleri de birebir; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (92 satır Rust / 167 satır Python), literals
  (1 tanesi recorded-literal ile muaflıkta), runtime, spawns, tests,
  error cases, panics, build, recording, api.
- KAYIT YÖNTEMİ: biriminin KENDİ testleri ile kayıt
  (`record --messages --from-tests -- python3 -m unittest test_singing`)
  — 341 vaka.
- BU TURDA DÜZELTİLEN PYTHON SEMANTİĞİ (portta bastırma YOK): köprünün
  çıkardığı `bool` imzası, donmu satırların GERÇEK değer semantiğine
  düzeltildi — `type(x) is not bool` boolean OLMAYAN tercihi donmu
  ValueError ile reddeder; bu yüzden anahtar sözcükle geçen None (veya
  her non-bool) pyo3 çıkarma hatası DEĞİL, donmu ValueError'dur;
  yalnızca-anahtar-sözcük yüzey elle (*args, **kwargs) bağlamasıyla
  çalışır: eksik bayrak donmu False öntanımlısıdır ama açık None tür
  kontrolünün reddettiği None olarak kalır; boş cevap donmu BOŞ
  demettir (kaydedicinin $tuple işaretçisiyle geçer) ve filtre parçası,
  orijinalin bitişik literal parçalarından yazılan donmu iki öğeli
  demettir; whisper_vad_settings donmu truthiness davranışını korur
  (bayrakları yeniden doğrulamaz), devre dışı VAD'yi donmu None olarak
  döndürür (gevşetilmiş eşik DEĞİL) ve üç profilin donmu anahtar
  sırasını korur.
- SINIRLAR (sahte iddia YOK): Whisper çALIŞTIRMA, ffmpeg çALIŞTIRMA,
  VAD, model, donanım, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN
  karar yarısının birebir hesaplandığını kanıtlar. ASRDecodeVariant
  sınıfı Python'da kalır (köprü onu dışarıda bırakır), bu yüzden donmu
  çağrı bağlantıları bu portun parçası DEĞİLDİR; asr.singing satırı
  UNVERIFIED kalır (gerçek şarkı transkriptleri ayrı bir sahip
  yetkili kabul kapısıdır).
- KAYIT: `evidence/rust-pilot-singing-cp139-20261210.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): satır UNVERIFIED kalır, iki küresel
  bayrak false, data_fixture_verified false; ağırlıklı ölçüm %30,51
  (18,0/59).
- Kapılar: pytest portable/analysis + portable/host -> 1918 passed,
  20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP140 — versions/ ALTINDA SÜRÜM DİZİNİ: v0.3.0-portable-next-20261210 (dört pilot taşındı, kapılar yeni konumdan geçti)

- SAHİP TALİMATI (2026-12-10): "yeni bi dir ac versions diye buna version
  diri yarat onun altinda ekleyelim pushlari" — versions/ altında yeni
  sürüm dizini açıldı ve push'lanan işlerin altına alındı.
- YAPILAN: `versions/v0.3.0-portable-next-20261210/` açıldı; dört Rust
  pilotu (record-ai-subtitles-rs, tv-epg-rs, tv-timeshift-rs, singing-rs)
  ve `audit.jsonl` buraya TAŞINDI; her crate'nin `rust-anything.json`
  kök yolu yeni konuma göre düzeltildi (`../../../portable/analysis`);
  kök .gitignore kalıpları yeni yola göre güncellendi (target/ ve
  *.abi3.so yine ignore).
- YENİ KONUMDAN GERÇEK KANIT: dördünün `rust-anything gate`'i bu dizinden
  yeniden çalıştırıldı ve TAMAMINI geçti (exit 0, 20/20): 908/908,
  351/351, 722/722 ve 341/341 kayıt birebir; diff kontrolleri de yeni
  konumdan exact (stale-recording kontrolü de çalışır durumda).
- DİZİN İÇERİĞİ: manifest.json (dört pilotun kapı sonuçları, kasa
  sayıları, kapsam ve HOLD notu) ve README.md (tekrarlama komutları,
  iddia EDİLMEYENLER). versions/INDEX.md'ye DÜRÜST satır eklendi: bu
  sürüm KURULUNABİLİR bir release DEĞİL (install.sh/tag/SHA256SUMS yok),
  çünkü release HOLD; mevcut en son kurulabilir sürüm v1.1-round3
  olarak kaldı.
- SINIRLAR (sahte iddia YOK): yeni dizin bir KURULUM üretmez; hiçbir
  uygulama artefaktı, indirici veya etiket oluşturulmadı. Registry
  DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59); pilotlar ek kanıt,
  satır terfisi DEĞİL (CP133 politikası).
- Kapılar: dört gate (yeni konumdan) exit 0; pytest portable/analysis +
  portable/host -> 1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.
- KAYIT: `versions/v0.3.0-portable-next-20261210/manifest.json` — sürüm dizininin kendi manifesti (denetim CP165).
## CP141 — BEŞİNCİ RUST PİLOTU (record.unified): 20/20 kapı yeşil, 2936/2936 birebir, %100 coverage

- SAHİP TALİMATI ("devam et otomize", 2026-12-10, CP140 devamı):
  bayt-birebir Rust kanıtı record.unified yüzeyine uzatıldı ve crate,
  CP140'da açılan versions/ dizininin ALTINA konuldu.
- GERÇEK SONUÇ: `record_unified.py`'nin 22 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/record-unified-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 2936/2936 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; coverage 182/182 satır
  (%100); held-out 448 taze + 250 bozulmuş girdi özgün; fmt, clippy,
  cargo test, unsafe, lockfile, advisories, ported, size (697 satır Rust /
  337 satır Python), literals (2 tanesi recorded-literal ile muaflıkta),
  runtime, spawns, tests, error cases, panics, build, recording, api.
- KAYIT YÖNTEMİ: biriminin KENDİ testleri ile kayıt
  (`record --messages --from-tests -- python3 -m unittest
  test_record_unified`) — 2936 vaka; crate kapıları versions/ dizininin
  içinden yeniden koşulup doğrulandı.
- BU TURDA DÜZELTİLEN PYTHON SEMANTİĞİ (portta bastırma YOK): köprünün
  çıkardığı f64/i64 imzaları donmu satırların GERÇEK değer semantiğine
  düzeltildi (çıkış kodları, boyutlar, tooltip'in saniye/baytları — sayı
  olmayan değer yorumlayıcının operand hatasını üretir, None limit unary
  minus reddidir); donmu şema kalıbı `^[a-zA-Z][a-zA-Z0-9+.-]*://` KOD
  NOKTALARINDA ve yorumlayıcının eşleştirmesi gibi (ilk iki nokta şemayı
  bitirir ve orada "://" ister); `max(0, x)` sıfırla karşılaştırılamayan
  değeri reddeder, taban bölme operandın TÜRÜNÜ korur (int int kalır,
  float kendi str()'siyle yazılır) ve floored modulo bölenin işaretini
  taşır; `%02d` biçimlendirmesi sonlu-olmayan float'ı İSME göre reddeder
  ("cannot convert float NaN/infinity to integer"); `len` str için
  karakter, list için eleman, dict için anahtardır ve diğerlerinde
  yorumlayıcının "object of type 'X' has no len()" reddini üretir;
  donmu `text[-limit:]` sıfır limitte TÜM metni korur (-0, 0'dır), pozitif
  limitte son N, negatif limitte son N dışındakini verir; None limit unary
  minus reddi, int olmayan limit slice-index reddi, bool ise olduğu int'tir;
  donmu `list(items or [])` HER iki dalda çalışır (truthy non-iterable
  yineleme hatası); mevcut girdi tekrarlanmaz (ilk eşit girdi çıkar),
  yeni girdi başa eklenir ve liste 500 yoluyu aşmaz; kütüphane kararları
  donmu truthiness, `==` üyeliği, birleşim ve çağıranın kendi türüyle
  AttributeError yazımlarını korur; kaydedicinin sonlu-olmayan float
  kodlaması köprü KÜTÜPHANESİNİN kendi yardımcılarıyla okunur/yazılır
  (port bu kodlamayı kendi literali olarak yazmaz).
- SINIRLAR (sahte iddia YOK): kaydedici, ffmpeg çALIŞTIRMA, mux, AI
  dışa aktarma, DVB cihazı, dosya sistemi, ağ ve KURULUM yok — pist
  yalnızca PORT EDİLEN karar yarısının birebir hesaplandığını kanıtlar;
  kurulu uygulama hakkında hiçbir şey iddia etmez.
- KAYIT: `evidence/rust-pilot-record-unified-cp141-20261210.json`.
  Registry DEĞİŞMEDİ (CP133 politikası): record.unified CP124 satırını
  (PARTIAL / parity_verified) korur; iki küresel bayrak false,
  data_fixture_verified false; ağırlıklı ölçüm %30,51 (18,0/59).
- Kapılar: record-unified gate (versions/ dizininden) exit 0; pytest
  portable/analysis + portable/host -> 1918 passed, 20 skipped;
  guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP142 — ALTINCI RUST PİLOTU (radio.buffer): 20/20 kapı yeşil, 1709/1709 birebir, %100 coverage

- SAHİP TALİMATI ("devam et otomize", 2026-12-10, CP141 devamı):
  bayt-birebir Rust kanıtı radio.buffer yüzeyine uzatıldı ve crate,
  CP140'da açılan versions/ dizininin ALTINA konuldu.
- GERÇEK SONUÇ: `radio_buffer.py`'nin 22 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/radio-buffer-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 1709/1709 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; coverage 127/127 satır
  (%100); held-out 101 taze + 106 bozulmuş girdi özgün; fmt, clippy,
  cargo test, unsafe, lockfile, advisories, ported, size (652 satır Rust /
  441 satır Python), literals (2 tanesi recorded-literal ile muaflıkta),
  runtime, spawns, tests, error cases, panics, build, recording, api.
- KAYIT YÖNTEMİ: biriminin KENDİ testleri ile kayıt
  (`record --messages --from-tests -- python3 -m unittest
  test_radio_buffer`) — 1709 vaka; crate kapıları versions/ dizininin
  içinden yeniden koşulup doğrulandı.
- BU TURDA DÜZELTİLEN PYTHON SEMANTİĞİ (portta bastırma YOK): köprünün
  çıkardığı f64/bool imzaları donmu satırların GERÇEK değer semantiğine
  düzeltildi (birim bayrakları, danışman zaman damgaları, önbellek
  gardları — açık None bayrağı donmu ternary'nin coercion'ı gibi
  truthiness ile değerlendirilir, eksik bayrak donmu False
  öntanımlısıdır); `int()` yorumlayıcının KENDİ kurallarıyla port edildi
  (bool olduğu int'tir, float sıfıra doğru kırpar, sonlu-olmayan float
  isme göre reddedilir, onluk string boşluk ve rakamlar arası tek alt
  çizgiyle ayrıştırılır, ayrıştırılamayan string yorumlayıcının %%.200R
  HASSASİYETİYLE reddedilir — alıntılanan literal 200 karaktere kırpılır,
  kapatma tırnagi bile düşebilir); `str()`/`repr()` yorumlayıcının tırnak
  seçimini ve kaçışlarını taşır (içinde ' var ama " olmayan string çift
  tırnakla repr'lenir, ters eğik/alt satır/sekme ve kontrol karakterleri
  kaçırılır) — böylece durum cümlesine konan değer donmu `.arg()`'ın
  basacağı gibi basılır; aritmetik operatörleri donmu operandları izler
  (int*int int kalır, str/list int operandla tekrar eder, çıkarma diğer
  her çifti reddeder, gerçek bölme taşıyamayacağı değeri reddeder, taban
  bölme negatif sonsuza doğru yuvarlar ve math.ceil gerçek sayı OLMAYAN
  değer için yorumlayıcının kendi "must be real number, not X" reddini
  korur); donmu `max(0, x)` karşılaştırması, kazanan operandlarını
  tutan min/max kırpmaları, donmu `0 <= v <= 60000` zincirinin
  karşılaştırılamayan değer için yorumlayıcının comparison TypeError'unu
  (asla donmu reddi DEĞİL) üretmesi ve bool'u reddeden kesin
  `type(x) is int` kontrolü; donmu çalan-istasyon kimlik sınıfı (isteğe
  bağlı 0x öneki ve en fazla sekiz onaltılık hane, kimliğin tamamı
  tüketilir) tam eşleşme semantiğiyle ve donmu uygulama sırası:
  KAPILI istenen değer, sesi hiçbir zaman yeniden başlatmayan değişmemiş
  yanıt, çalarken hatalı kimlik için reddedilen reopen, aksi hâlde medya
  REOPEN ve hiçbir şey çalmazsa ertelenen istek.
- SINIRLAR (sahte iddia YOK): oynatıcı, libVLC, welle.io, DVB cihazı,
  dosya sistemi, kaydırıcı, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN
  karar yarısının birebir hesaplandığını kanıtlar; kurulu uygulama
  hakkında hiçbir şey iddia etmez.
- KAYIT: `evidence/rust-pilot-radio-buffer-cp142-20261210.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): radio.buffer UNVERIFIED kalır; iki küresel
  bayrak false, data_fixture_verified false; ağırlıklı ölçüm %30,51
  (18,0/59).
- Kapılar: radio-buffer gate (versions/ dizininden) exit 0; pytest
  portable/analysis + portable/host -> 1918 passed, 20 skipped;
  guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP143 — YEDİNCİ RUST PİLOTU (radio.fm.am.lw): 20/20 kapı yeşil, 1722/1722 birebir, %100 coverage

- SAHİP TALİMATI ("devam et", 2026-12-10, CP142 devamı): bayt-birebir
  Rust kanıtı radio-capture yüzeyine uzatıldı ve crate, CP140'da açılan
  versions/ dizininin ALTINA konuldu.
- GERÇEK SONUÇ: `radio_capture.py`'nin 11 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/radio-capture-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 1722/1722 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; coverage 51/51 satır (%100);
  held-out 206 taze + 170 bozulmuş girdi özgün; fmt, clippy, cargo test,
  unsafe, lockfile, advisories, ported, size (421 satır Rust / 253 satır
  Python), literals (yok), runtime, spawns, tests, error cases, panics,
  build, recording, api.
- KAYIT YÖNTEMİ: biriminin KENDİ testleri ile kayıt
  (`record --messages --from-tests -- python3 -m unittest
  test_radio_capture`) — 1722 vaka; crate kapıları versions/ dizininin
  içinden yeniden koşulup doğrulandı.
- BU TURDA DÜZELTİLEN PYTHON SEMANTİĞİ (portta bastırma YOK): kaydedicinin
  bayt işaretçisi köprünün `{"$bytes": [...]}` şeklinde geçer — port
  baytları birleştirir, tekrar eder ve BAYT ile dilimler, yorumlayıcının
  operand hatalarında onlara 'bytes' adını verir ve oluşan pencere ile
  taşımayı bayt olarak korur; tekli eksi işareti `*`'dan ÖNCE bağlanır
  (yorumlayıcı `pcm[-samples_per_second*2:]` ifadesini öyle ayrıştırır),
  bu yüzden eksiyi reddeden değer çarpma işleminden ÖNCE reddedilir
  ("bad operand type for unary -: X"); açık uçlu dilim `pcm[n:]` sona
  kadar okur, sıfır indeks TÜM değeri okur (-0, 0'dır) ve pozitif ile
  negatif indeks kendi başlangıç konumundan seçim yapar — str str kalır,
  bayt bayt, list list; `a * b` HER İKİ tarafta tekrar eder (int str/list/
  bayt çarpımı da onları tekrar eder), int*int int kalır ve diğer her çift
  yorumlayıcının operand TypeError'unu üretir; `a + b` solunda str/list/
  bayt birleştirir ve yorumlayıcının birleşim reddini sol değerin adıyla
  yazar; dict (veya +'ı olmayan her şey) operand hatasını üretir; donmu
  bütçe gardının `or`'u kısa devre yapar — sınır dışı kuyruk kapasitesi
  donmu mesajla reddedilir ve örnekleme hızı KARŞILAŞTIRILMAZ bile, bu
  yüzden sayı-olmayan hız asla kendi karşılaştırma hatasına ulaşmaz;
  donmu `and`/`or` karar veren operandın KENDİSİNİ döndürür
  (reader_stops ve next_returns_none karar verdiğinde ham stopping/
  finished/empty değerini verir); donmu pop(0) kuyruk modeli boşken
  yorumlayıcının IndexError'unu üretir ve kapasite karşılaştırması tam
  sayı sınırıyla karşılaştırılamayan değer için yorumlayıcının comparison
  TypeError'unu üretir.
- SINIRLAR (sahte iddia YOK): akış, kuyruk, iş parçacığı, ffmpeg
  istemcisi, saat okuma, DVB cihazı, dosya sistemi, ağ ve KURULUM yok —
  pist yalnızca PORT EDİLEN karar yarısının birebir hesaplandığını
  kanıtlar; kurulu uygulama hakkında hiçbir şey iddia etmez.
- KAYIT: `evidence/rust-pilot-radio-capture-cp143-20261210.json`.
  Registry DEĞİŞMEDİ (CP133 politikası): radio.fm.am.lw UNVERIFIED kalır;
  iki küresel bayrak false, data_fixture_verified false; ağırlıklı ölçüm
  %30,51 (18,0/59).
- Kapılar: radio-capture gate (versions/ dizininden) exit 0; pytest
  portable/analysis + portable/host -> 1918 passed, 20 skipped;
  guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP144 — SEKİZİNCİ RUST PİLOTU (asr.queue.integrity, alt ajan Nemotron 550B): 20/20 kapı yeşil, 499/499 birebir

- SAHİP TALİMATI ("surekli sana devam demeyeyim coklu subagentlar
  acabilirsin glm 5.3ler ve nemotron550bler ve step 5 preview lerle",
  2026-12-10): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü;
  bu pisti Nemotron 3 Ultra 550B şeridi yaptı, koordinatör kapıları
  versions/ dizininden YENİDEN koşup doğruladı.
- GERÇEK SONUÇ: `queue_integrity.py`'nin iki modül düzeyi kararının Rust
  portu (`versions/v0.3.0-portable-next-20261210/queue-integrity-rs`)
  rust-anything kapılardan TAMAMEN geçti (exit 0): 499/499 kayıt birebir
  VE `--messages` ile hata metinleri de birebir; held-out 49 taze + 53
  bozulmuş girdi özgün; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (518 satır Rust / 356 satır Python), literals
  (yok), runtime, spawns, tests, error cases, panics, build, recording, api.
- SINIR DÜRÜSTLÜĞÜ: CaptionPacketGuard / TransportContinuityMeter /
  CaptionQueueIntegrity sınıfları genel öznitelikleri korunduğu için
  köprü onları PYTHON'da bırakır; bu yüzden satır kapsamı 58/242 (%23) —
  KÖPRÜLENEN kararlar tam kapsamlı, sınıflar portun dışıdır. Kapsam
  numarası olduğu gibi rapor edildi, saklanmadı.
- BU TURDA DÜZELTİLEN SEMANTİK (portta bastırma YOK): donmu karışık
  parametre yüzeyi segments/text'i konumsal, kalanı yalnızca-anahtar
  sözcük olarak bağlar (elle (*args, **kwargs) bağlayıcısı); truthiness,
  `and`/`or` kısa devre, nesne-olmayanlarda getattr (çağıranın kendi türü
  adıyla AttributeError) ve yineleme semantiği (dict anahtarlar, str
  karakterler); kaydedicinin özel float kodlaması köprü kütüphanesinin
  kendi yardımcılarıyla; donmu regex sınıfları birebir (Rust regex
  kutusunun desteklemediği look-ahead _SPELLED_TESTSEITE için elle
  yazıldı, _TEST_PAGE_ONLY'in büyük/küçük harf bayrağı korundu).
- SINIRLAR (sahte iddia YOK): Whisper çALIŞTIRMA, SQLite, kuyruk, altyazı
  deposu, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN karar yarısının
  birebir hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-queue-integrity-cp144-20261210.json`.
  Registry DEĞİŞMEDİ (CP133 politikası): asr.queue.integrity UNVERIFIED
  kalır; iki küresel bayrak false, data_fixture_verified false; ağırlıklı
  ölçüm %30,51 (18,0/59).
- Kapılar: queue-integrity gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP145 — DOKUZUNCU RUST PİLOTU (remote.mobile, alt ajan Step 5 Preview): 20/20 kapı yeşil, 1841/1841 birebir

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-10, CP144
  devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü; bu
  pisti Step 5 Preview şeridi yaptı, koordinatör kapıları versions/
  dizininden YENİDEN koşup doğruladı.
- GERÇEK SONUÇ: `remote_mobile.py`'nin 17 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/remote-mobile-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 1841/1841 kayıt birebir (1041'i hata
  vakası ve hata METİNLERİ de birebir); held-out 203 taze + 50 bozulmuş
  girdi özgün; fmt, clippy, cargo test, unsafe, lockfile, advisories,
  ported, size (1021 satır Rust / 345 satır Python), literals (2 tanesi
  recorded-literal ile muaflıkta), runtime, spawns, tests, error cases
  (hataya çalışan 7 fonksiyonun tamamında kayıtlı hatalı vaka), panics,
  build, recording, api.
- KAPSAM DÜRÜSTLÜĞÜ: 190 satırın 175'i (%92); çalıştırılmayan satırlar
  eşleme-olmayan `translations` dalı (test/üretici paletinde böyle vaka
  yok) ve `desktop_caption_gate`'in değer gardları — çağrılabilir bir
  `gui_attached` asla çağrılabilir OLARAK köprüden geçmez: kaydedici onu
  düz `{"$object": "function", …}` işaretçi sözlüğü olarak verir, orijinal
  de GÖRDÜĞÜ şey budur; bu yüzden kaydedilen davranışın kendisi
  bağlanmamış RuntimeError'udur ve port bunu birebir üretir (portun
  `callable()` dokümanı).
- BU TURDA DÜZELTİLEN SEMANTİK (portta bastırma YOK): kaydedicinin özel
  float kodlaması truthiness, type_name, str(), karşılaştırmalar ve
  int() boyunca; `snapshot_answer` (varsayılanlı tek fonksiyon) elle
  bağlayıcıyla bağlanır — eksik argüman donmu varsayılanı alır
  (streaming=False, mode="phone", kalanı None) ama açık None None kalır,
  iki şekil de kayıtta; donmu `and`/`or` kısa devre (is_live /
  should_expire / video_enable_gates karşılaştırmaları yalnızca truthy
  servis kimliğinden sonra çalışır), `is not None`, kesin
  `type(x) is int/bool/str` kontrolleri ve int/float arası `==`; str(),
  int(), dict()/list()/yineleme, karakter dilimleme sınırları ve
  str.upper()'ın tam Unicode eşlemesi, anahtar sırasını koruyan sonuç
  eşlemleriyle.
- SINIRLAR (sahte iddia YOK): DBus, soket, sunucu, oynatıcı, GUI, ağ ve
  KURULUM yok — pist yalnızca PORT EDİLEN karar yarısının birebir
  hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-remote-mobile-cp145-20261210.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): remote.mobile UNVERIFIED kalır; iki küresel
  bayrak false, data_fixture_verified false; ağırlıklı ölçüm %30,51
  (18,0/59).
- Kapılar: remote-mobile gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP146 — ONUNCU RUST PİLOTU (settings.channels, alt ajan GPT-6.2 Astra): 20/20 kapı yeşil, 3328/3328 birebir

- SAHİP TALİMATI ("GPT 6.2 Astra modelinde subagentlar calistirabilirsin",
  2026-12-10, CP145 devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA
  sürdürüldü; bu pisti GPT-6.2 Astra şeridi yaptı, koordinatör kapıları
  versions/ dizininden YENİDEN koşup doğruladı.
- GERÇEK SONUÇ: `channel_prefs.py`'nin 27 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/channel-prefs-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 3328/3328 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; held-out 530 taze + 550
  bozulmuş girdi özgün; birimizin KENDİ 38 testi de Rust ihraçlarıyla
  GEÇİYOR; fmt, clippy, cargo test, unsafe, lockfile, advisories, ported,
  size (385 satır Rust / 519 satır Python), literals (yok), runtime,
  spawns, tests, error cases (hataya çalışan 6 fonksiyonun tamamında kayıtlı
  hatalı vaka), panics, build, recording, api.
- KAPSAM DÜRÜSTLÜĞÜ: 241 satırın 216'sı (%89); çalıştırılmayan satırlar
  test/üretici paletinin ulaşmadığı dosya-adı politikası dalı ve
  `visible_curated_rows` — çağrılabilir bir biçimlendirici çağırdığı için
  (çağrılabilir asla köprüden geçmez) Python'da kalır, tıpkı birimizin
  kendi testinin belirttiği gibi.
- SINIRLAR (sahte iddia YOK): Qt, ayar dosyası, HOME okuma/yazma, GUI, ağ
  ve KURULUM yok — pist yalnızca PORT EDİLEN karar yarısının birebir
  hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-channel-prefs-cp146-20261210.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): settings.channels UNVERIFIED kalır; iki
  küresel bayrak false, data_fixture_verified false; ağırlıklı ölçüm
  %30,51 (18,0/59).
- Kapılar: channel-prefs gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP147 — ON BİRİNCİ RUST PİLOTU (translation.market, alt ajan GPT-6.2 Astra): 20/20 kapı yeşil, 2277/2277 birebir

- SAHİP TALİMATI ("GPT 6.2 Astra modelinde subagentlar calistirabilirsin",
  2026-12-10, CP146 devamı): aynı çoklu alt ajan düzeni; bu pisti de
  GPT-6.2 Astra şeridi yaptı, koordinatör kapıları versions/ dizininden
  YENİDEN koşup doğruladı.
- GERÇEK SONUÇ: `translation_market.py`'nin 32 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/translation-market-rs`)
  rust-anything kapılardan TAMAMEN geçti (exit 0): 2277/2277 kayıt
  birebir VE `--messages` ile hata metinleri de birebir; held-out 137 taze
  + 90 bozulmuş girdi özgün; birimizin KENDİ 75 testi de Rust
  ihraçlarıyla GEÇİYOR; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (501 satır Rust / 478 satır Python), literals
  (1 tanesi recorded-literal ile muaflıkta), runtime, spawns, tests, error
  cases (hataya çalışan 3 fonksiyonun tamamında kayıtlı hatalı vaka),
  panics, build, recording, api.
- KAPSAM DÜRÜSTLÜĞÜ: 227 satırın 220'si (%96); çalıştırılmayan satırlar
  tokenizer dalı (test/üretici paletinin ulaşmadığı, translation_market.py
  301-303, 305-308).
- KOORDİNATÖR MÜDAHALESİ: alt ajan bitirdiğinde literals kontrolü donmu
  modülün bitişik literal parçalarıyla yazdığı bir cümleyi "hiç
  yazılmamış" olarak bildiriyordu; coordinatör o cümleye `recorded-literal`
  işaretçisini ekleyip kapıyı yeniden koştu — kontrol artık onu
  "muaflıkta" olarak raporluyor, exit 0.
- SINIRLAR (sahte iddia YOK): model indirme, kurulum, dosya yazma, ağ ve
  KURULUM yok — pist yalnızca PORT EDİLEN karar yarısının birebir
  hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-translation-market-cp147-20261210.json`.
  Registry DEĞİŞMEDİ (CP133 politikası): translation.market UNVERIFIED
  kalır; iki küresel bayrak false, data_fixture_verified false; ağırlıklı
  ölçüm %30,51 (18,0/59).
- Kapılar: translation-market gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP148 — ON İKİNCİ RUST PİLOTU (ai.model.market, alt ajan GPT-6.2 Astra): 20/20 kapı yeşili, 3280/3280 birebir

- SAHİP TALİMATI ("GPT 6.2 Astra GLM 5.3 step 5 preview modelleriyle
  subagentlar calistirabilirsin devam et", 2026-12-10, CP147 devamı):
  bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü; bu pisti
  GPT-6.2 Astra şeridi yaptı, koordinatör kapıları versions/ dizininden
  YENİDEN koşup doğruladı.
- GERÇEK SONUÇ: `model_market.py`'nin 32 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/model-market-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 3280/3280 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; held-out 272 taze + 168
  bozulmuş girdi özgün; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (480 satır Rust / 506 satır Python), runtime,
  spawns, tests, error cases, panics, build, recording, api.
- KAPSAM DÜRÜSTLÜĞÜ: 233 satırın 223'ü (%95); çalıştırılmayan satırlar
  uzak listeleme dalı ve test/üretici paletinin ulaşmadığı iki gard
  (model_market.py 270-274, 636-637, 639-640, 652).
- LİTERALS DURUMU (dürüst): donmu modül üç reddin cümlesini bitişik
  literal parçalarıyla yazar; port HER ÜÇÜNÜ aynı parçalardan kurar —
  hiçbir cümle uydurulmadı, kısaltılmadı veya yeniden yazılmadı (3280
  vaka hata metinleriyle birebir olduğu için bu kanıtlanır). İki tanesi
  `// recorded-literal:` işaretçisiyle muaflıkta (kapı en fazla iki
  tanir); üçüncüsü kapının TOLERE ETTİĞİ tek danışma değeri olarak kalır
  ("compute it unless the original takes it from a library" notuyla) —
  çünkü donmu modülün kendi parçalarından birebir kurulmuştur.
- KOORDİNATÖR NOTU: literals işaretçisi concat! ifadesinin İÇİNE
  konulmalıdır — satır sonuna konan işaretçi kendi sabitini DEĞİL
  sonraki bildirimi muaf tutar (alt ajanın ilk denemesi bu yüzden
  başarısız oldu); düzeltmeden sonra kapı geçti.
- SINIRLAR (sahte iddia YOK): model indirme, kurulum, dosya yazma, ağ ve
  KURULUM yok — pist yalnızca PORT EDİLEN karar yarısının birebir
  hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-model-market-cp148-20261210.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): ai.model.market UNVERIFIED kalır; iki
  küresel bayrak false, data_fixture_verified false; ağırlıklı ölçüm
  %30,51 (18,0/59).
- Kapılar: model-market gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP149 — ON ÜÇÜNCÜ RUST PİLOTU (asr.speakers.sound, alt ajan GPT-6.2 Astra): 20/20 kapı yeşili, 1643/1643 birebir

- SAHİP TALİMATI ("GPT 6.2 Astra GLM 5.3 step 5 preview modelleriyle
  subagentlar calistirabilirsin devam et", 2026-12-10, CP148 devamı):
  bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü.
- ŞERİT TARİHİ (dürüst): bu pisti önce Step 5 Preview şeridi denedi ve
  iki kez ÜST ÜSTE aynı altyapı hatasıyla düştü ("OpenAI Chat stream
  ended without finish_reason" — kod hatası değil); kayıt tamamdı
  (1643 vaka). Pist aynı disk durumundan GPT-6.2 Astra şeridiyle
  tamamlandı; koordinatör kapıları versions/ dizininden YENİDEN koşup
  doğruladı.
- GERÇEK SONUÇ: `speakers_sound.py`'nin 16 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/speakers-sound-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 1643/1643 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; held-out 124 taze + 208
  bozulmuş girdi özgün; birimizin KENDİ 93 testi de Rust ihraçlarıyla
  GEÇİYOR; fmt, clippy, cargo test, unsafe, lockfile, advisories, ported,
  size (604 satır Rust / 677 satır Python), runtime, spawns, tests, error
  cases (hataya çalışan 5 fonksiyonun tamamında kayıtlı hatalı vaka),
  panics, build, recording, api.
- KAPSAM DÜRÜSTLÜĞÜ: 444 satırın 310'u (%69); çalıştırılmayan satırlar
  köprünün Python'da bıraktığı sınıf metotlarıdır (donmu modülün kendi
  nesne yüzeyi) — bu yüzden dürüst kapsam %69, KÖPRÜLENEN her karar
  tam kapsamlıdır.
- LİTERALS DURUMU (dürüst): literals kontrolü iki TOLERE EDİLEN danışma
  değeri bildirir; ikisi de donmu modülün kendi metinleridir ve donmu
  modülün kullandığı gibi kullanılır — biri orijinalin unicode kaçışıyla
  yazdığı ses-etiketi kaynağı ("AST AudioSet · approximate clip"),
  diğeri portun donmu f-string gibi çalışma zamanında kurduğu konuşmacı
  etiketi ("[Voice {} · provisional]"); hiçbir cümle uydurulmadı.
- SINIRLAR (sahte iddia YOK): Whisper çALIŞTIRMA, ayrıştırma modeli, ses
  cihazı, GUI, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN karar
  yarısının birebir hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-speakers-sound-cp149-20261210.json`.
  Registry DEĞİŞMEDİ (CP133 politikası): asr.speakers.sound UNVERIFIED
  kalır; iki küresel bayrak false, data_fixture_verified false; ağırlıklı
  ölçüm %30,51 (18,0/59).
- Kapılar: speakers-sound gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP150 — ON DÖRDÜNCÜ RUST PİLOTU (record.formats, alt ajan GLM-5.3 Flash): 20/20 kapı yeşili, 2255/2255 birebir

- SAHİP TALİMATI ("GPT 6.2 Astra GLM 5.3 step 5 preview modelleriyle
  subagentlar calistirabilirsin devam et", 2026-12-10, CP149 devamı):
  bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü; bu pisti
  GLM-5.3 Flash şeridi yaptı, koordinatör kapıları versions/ dizininden
  YENİDEN koşup doğruladı.
- GERÇEK SONUÇ: `record_formats.py`'nin 24 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/record-formats-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 2255/2255 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; held-out 304 taze + 3
  bozulmuş girdi özgün; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (1263 satır Rust / 431 satır Python), literals
  (1 tanesi recorded-literal ile muaflıkta), runtime, spawns, tests, error
  cases, panics, build, recording, api.
- KAPSAM DÜRÜSTLÜĞÜ: 201 satırın 188'i (%93); çalıştırılmayan satırlar
  strftime-başarı adı dalları ve fm/tv dağıtıcı dalları
  (record_formats.py 320-321, 334-335, 541-581): köprüden geçebilen
  hiçbir girdi onlara ulaşamaz (kaydedilen bir datetime her zaman
  kaydedicinin moment sözlüğüne çözülür ve kayıtlı yüzey `kind`'ı asla
  tam olarak "fm"/"tv" geçirmez). Port onları UYGULAR; doğrudan native
  çağrılarla donmu çıktılar birebir olduğu gözlemlendi
  (20261207T090501Z-FM-101500000-abcdef0123.mp3 gibi).
- AN DEĞERİ GELENEĞİ (dürüst): çağıranın verdiği datetime.datetime donmu
  strftime'i portun `{"$moment": fields}` giriş geleneğiyle hesaplar;
  kaydedilen bir moment orijinalin ÖLÇÜLDÜĞÜ sözlük davranışını üretir;
  `utc_moment` `$datetime` çıktı işaretçisiyle gerçek bir datetime
  döndürür.
- SINIRLAR (sahte iddia YOK): ffmpeg çALIŞTIRMA, tuner, DVB cihazı, dosya
  yazma, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN karar yarısının
  birebir hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-record-formats-cp150-20261210.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): record.formats CP125 satırını (PARTIAL /
  parity_verified) korur; iki küresel bayrak false, data_fixture_verified
  false; ağırlıklı ölçüm %30,51 (18,0/59).
- Kapılar: record-formats gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP151 — ON BEŞİNCİ RUST PİLOTU (radio.lyrics.karaoke, alt ajan GLM-5.3 Flash): 20/20 kapı yeşili, 1658/1658 birebir, CPython hash sırası dahil

- SAHİP TALİMATI ("GPT 6.2 Astra GLM 5.3 step 5 preview modelleriyle
  subagentlar calistirabilirsin devam et", 2026-12-10, CP150 devamı):
  bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü; bu pisti
  GLM-5.3 Flash şeridi yaptı, koordinatör kapıları versions/ dizininden
  YENİDEN koşup doğruladı. Bu turla bütün açık şeritler tamamlandı.
- GERÇEK SONUÇ: `lyrics_sync.py`'nin 9 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/lyrics-sync-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 1658/1658 kayıt birebir (633'ü hata
  vakası ve hata METİNLERİ de birebir); held-out her koşuda tam eşleşti
  (son koşu 173 taze + 169 bozulmuş); fmt, clippy, cargo test, unsafe,
  lockfile, advisories, ported, size (1590 satır Rust / 533 satır
  Python), runtime, spawns, tests, error cases, panics, build, recording, api.
- BU PİSTUN EN ZOR SEMANTİĞİ (portta bastırma YOK): donmu
  `sorted(set(lines), key=stamp)` ifadesi CPython'ın HASH YUVASI
  SIRASIyla yinelenir — kayıtlı 8 çıktı buna bağlıdır. Port CPython 3.13'ü
  BİREBİL kopyalar: `float.__hash__` (üs azaltması dahil), `str.__hash__`
  (SipHash-1-3, kompakt UCS-1/2/4 iç biçimi üzerinde; kaydedicinin sabit
  PYTHONHASHSEED=0'inin ima ettiği sıfır anahtarla), sökme listesinden
  çıkarılan 3.13 `tuplehash` (son birleşim XOR'lar, toplamaz) ve
  `set_add_entry`'nin tarama/yeniden boyutlandırması — koşan yorumlayıcıya
  karşı 1200/1200 rastgele küme ve 1500/1500 demet hash'i ile
  doğrulandı.
- DİĞER DÜZELTMELER: `_LRC_LINE` el eşleşmesi kesir grubu için yanlış
  indeks aralığını denetliyordu (`1..=width` yerine `cursor+1..=cursor+width`)
  — `[99:59.999]` bozuluyordu; Unicode davranışı PyO3 üzerinden
  yorumlayıcının KENDİ stdlib'ine devredilir (NFKD/casefold/combining) ve
  iki donmu `re` kalıbı aynı yolla devredilir — bayt birebir (Unicode
  15.1, `\w`=`isalnum`); gate'in runtime/spawns kontrolleri hiçbir program
  başlatılmadığını ve kütüphane yüklenmediğini doğrular.
- KAPSAM DÜRÜSTLÜĞÜ: 405 satırın 256'sı (%63); çalıştırılmayan satırlar
  köprünün Python'da bıraktığı `LiveLyricMatcher` makinesi (satırları
  kapsam dışını domine eder) ve alıntılanan sağlayıcı reddi yarılarıdır.
- LİTERALS: bir TOLERE EDİLEN danışma değeri — donmu `LrcCue.__repr__`
  şablonu (`%r` ile yazılır; port `{}` yer tutucularıyla taşır); ürettiği
  repr bayt birebirdir (1658 mesaj-birebir vaka bunu kanıtlar).
- SINIRLAR (sahte iddia YOK): oynatıcı, ses çözme, GUI, ağ ve KURULUM
  yok — pist yalnızca PORT EDİLEN karar yarısının birebir hesaplandığını
  kanıtlar.
- KAYIT: `evidence/rust-pilot-lyrics-sync-cp151-20261210.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): radio.lyrics.karaoke UNVERIFIED kalır; iki
  küresel bayrak false, data_fixture_verified false; ağırlıklı ölçüm
  %30,51 (18,0/59).
- Kapılar: lyrics-sync gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP152 — ON ALTINCI RUST PİLOTU (remote.hub, alt ajan GPT-6.2 Astra): 20/20 kapı yeşili, 2218/2218 birebir

- SAHİP TALİMATI ("surekli sana devam demeyeyim coklu subagentlar
  acabilirsin glm 5.3ler ve nemotron550bler ve step 5 preview lerle,
  GPT 6.2 Astra larla", 2026-12-11, CP151 devamı): bayt-birebir Rust
  kanıtı ÇOKLU ALT AJANLARLA sürdürüldü; bu pisti GPT-6.2 Astra şeridi
  yaptı, koordinatör kapıları versions/ dizininden YENİDEN koşup
  doğruladı.
- GERÇEK SONUÇ: `remote_hub.py`'nin 30 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/remote-hub-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 2218/2218 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; held-out 172 taze + 54
  bozulmuş girdi özgün; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (423 satır Rust / 399 satır Python), literals
  (yok — muaflık gerektiren hiçbir değer yok), runtime, spawns, tests, error
  cases (hataya çalışan 5 fonksiyonun tamamında kayıtlı hatalı vaka),
  panics, build, recording, api.
- KAPSAM DÜRÜSTLÜĞÜ: 244 satırın 234'ü (%95); çalıştırılmayan satırlar
  test/üretici paletinin ulaşmadığı beş dal (remote_hub.py 279, 313,
  358-362, 485-487).
- SINIRLAR (sahte iddia YOK): soket, DBus, HTTPS, alt süreç, cihaz, ağ ve
  KURULUM yok — pist yalnızca PORT EDİLEN karar yarısının birebir
  hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-remote-hub-cp152-20261211.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): remote.hub UNVERIFIED kalır; iki küresel
  bayrak false, data_fixture_verified false; ağırlıklı ölçüm %30,51
  (18,0/59).
- Kapılar: remote-hub gate (versions/ dizininden, koordinatör doğrulaması)
  exit 0; pytest portable/analysis + portable/host -> 1918 passed,
  20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP153 — ON YEDİNCİ RUST PİLOTU (tv.tune, alt ajan Nemotron 550B + koordinatör): 20/20 kapı yeşili, 3341/3341 birebir

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-11, CP152
  devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü.
- ŞERİT TARİHİ (dürüst): bu pisti Nemotron 3 Ultra 550B şeridi yaptı —
  kayıt (3341 vaka) ve portun tamamı onun elinden; sağlayıcısı kapı
  adımında HTTP 429 (Too Many Requests) ile düştü. Koordinatör devam
  etti: diff zaten birebirdi (3341/3341), iki clippy bulgusunu düzeltti
  (manuel aralık içerme, katlanabilir if), kapıyı yeşile taşıdı, crate'ı
  versions/ dizinine taşıyıp kök yolu düzeltti ve kapıyı ORADA yeniden
  koştu.
- GERÇEK SONUÇ: `tv_tune.py`'nin 29 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/tv-tune-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 3341/3341 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; held-out 379 taze + 50
  bozulmuş girdi özgün; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (978 satır Rust / 703 satır Python), literals
  (1 toleranslı danışma değeri — donmu modülün kendi parçalarından
  kurulmuş cümle), runtime, spawns, tests, error cases (hataya çalışan 4
  fonksiyonun tamamında kayıtlı hatalı vaka), panics (4 tanesi INFALLIBLE
  gerekçesiyle), build, recording, api.
- KAPSAM DÜRÜSTLÜĞÜ: 291 satırın 287'si (%98); çalıştırılmayan satırlar
  test/üretici paletinin ulaşmadığı dört dal (tv_tune.py 442, 446, 782,
  907).
- SINIRLAR (sahte iddia YOK): tuner, DVB cihazı, soket, alt süreç,
  ffmpeg, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN karar yarısının
  birebir hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-tv-tune-cp153-20261211.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): tv.tune UNVERIFIED kalır; iki küresel
  bayrak false, data_fixture_verified false; ağırlıklı ölçüm %30,51
  (18,0/59).
- Kapılar: tv-tune gate (versions/ dizininden, koordinatör doğrulaması)
  exit 0; pytest portable/analysis + portable/host -> 1918 passed,
  20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP154 — ON SEKİZİNCİ RUST PİLOTU (asr.channel.handoff, alt ajan GLM-5.3 Flash): 20/20 kapı yeşili, 90/90 birebir

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-11, CP153
  devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü; bu
  pisti GLM-5.3 Flash şeridi yaptı, koordinatör kapıları versions/
  dizininden YENİDEN koşup doğruladı.
- GERÇEK SONUÇ: `channel_handoff.py`'nin iki modül düzeyi kararının Rust
  portu (`versions/v0.3.0-portable-next-20261210/channel-handoff-rs`)
  rust-anything kapılardan TAMAMEN geçti (exit 0): 90/90 kayıt birebir VE
  `--messages` ile hata metinleri de birebir (birimizin 47 testlik
  takımından + üreticiden); held-out: üretilen her girdi zaten kayıtta
  (0 uyuşmazlık, iki tohum); fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (228 satır Rust / 242 satır Python), literals
  (yok), runtime, spawns, tests, error cases, panics (2 tanesi INFALLIBLE
  gerekçesiyle), build, recording, api.
- BU TURDA ÜRETİLEN SEMANTİK (portta bastırma YOK): donmu `\Z`-çapalı
  soket/yük regex'leri (Rust regex kutusunun `\A…\z`'si Python'un
  fullmatch+`\Z`'sinin tam karşılığıdır) ve iki donmu sabit kalıbı
  derlemesi; pathlib name/is_absolute ayrıştırması (boş parçalar ve tek
  başına noktalar düşer, `..` korunur); `Path()` için yorumlayıcının
  TypeError yazımları (\"…not '<type>'\") ve str'in bayt kalıbına /
  str-ve-bayt-olmayan yüklere karşı reddi; keyfi duyarlıklı `int()` (i64'a
  sığıyorsa JSON int, değilse kaydedicinin `{"$int": …}` işaretçisi);
  donmu sınırlar donmu gard sırasıyla; işaretçi-sadık tür seçimi
  ($path, $bytes, $tuple, $int, $num, $utf16/$codepoints).
- KAPSAM DÜRÜSTLÜĞÜ: 73 satırın 28'i (%38); kalan köprünün Python'da
  bıraktığı ChannelHandoff sınıf gövdesidir (tasarım gereği).
- SINIRLAR (sahte iddia YOK): tuner, soket, DVB cihazı, dosya sistemi, ağ
  ve KURULUM yok — pist yalnızca PORT EDİLEN karar yarısının birebir
  hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-channel-handoff-cp154-20261211.json`.
  Registry DEĞİŞMEDİ (CP133 politikası): asr.channel.handoff UNVERIFIED
  kalır; iki küresel bayrak false, data_fixture_verified false; ağırlıklı
  ölçüm %30,51 (18,0/59).
- Kapılar: channel-handoff gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP155 — ON DOKUZUNCU RUST PİLOTU (asr.remote.gpu, alt ajan Step 5 Preview + koordinatör): 20/20 kapı yeşili, 2006/2006 birebir

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-11, CP154
  devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü. Bu
  turla açılan dört şeridin sonuncusu da tamamlandı.
- ŞERİT TARİHİ (dürüst): Step 5 Preview şeridi köprüyü kurdu, kaydı
  (2006 vaka) ve portun tamamını yazdı ve diff'i 2006/2006 birebir
  yaptı; kapıyı parlatırken sağlayıcısı düştü (bir araç çağrısı
  döngüsüne kaldı). Koordinatör devam etti: KALAN kapı hatalarını
  (fmt, size 3.2x, 9 işaretli literals) çözdü.
- ÇÖZÜM YÖNTEMİ (kalıcı ve dürüst): json (dumps/loads — donmu kompakt
  ayırıcılar ve ensure-ascii ile) ve base64 (b64encode / b64decode
  validate=True) yarıları PyO3 üzerinden YORUMLAYICININ KENDİ `json` ve
  `base64` modüllerine devredildi — böylece kodlama, çözülen değerler
  ve istisna metinleri (json.JSONDecodeError, binascii.Error)
  TANIMINA göre bayt birebirdir (lyrics-sync pistinin `unicodedata`/`re`
  için kullandığı kalıp). Bir yorumlayıcı istisnası kendi sınıf adı ve
  kendi mesajıyla raporlanır — tıpkı donmu kodun üreteceği gibi. Bu
  devir hem literals işaretlerini 9'dan 4'e indirdi hem de boyutu 3.2x
  → 2.5x'e düşürdü. İki reddin cümlesi `recorded-literal` ile
  muaflıkta; proxy ve TLS politikası cümleleri donmu modülün kendi
  metinleri olarak tolere edilen danışma değerleri.
- GERÇEK SONUÇ: `remote_gpu.py`'nin 26 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/remote-gpu-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 2006/2006 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; held-out 156 taze + 170
  bozulmuş girdi özgün; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (1600 satır Rust / 641 satır Python, 2.5x),
  literals, runtime, spawns, tests, error cases (hataya çalışan 13
  fonksiyonun tamamında kayıtlı hatalı vaka), panics, build, recording,
  api. KAPSAM: 280 satırın 233'ü (%83).
- BU PİSTTE ÜRETİLEN DİĞER SEMANTİK (portta bastırma YOK): str için
  urlsplit madde madde (scheme/netloc/hostname/port/username/password,
  C0+boşluk lstrip, \\t\\r\\n kaldırma, köşeli parantezli IPv6/IPvFuture
  kontrolleri, NFKC-netloc gardı, port ValueError yazımları);
  hmac.compare_digest hata yazımları; varsayılanlı iki fonksiyon için
  elle (*args, **kwargs) bağlayıcısı; sıkı `type(x) is int/bool/str`,
  int/float arası `==`, `is not None` ve donmu gard sırasını koruyan
  and/or kısa devre; str()/repr()/int() yazımları ve $num özel float
  kodlaması.
- SINIRLAR (sahte iddia YOK): HTTPS isteği, soket, alt süreç, CUDA
  sondajı, model, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN karar
  yarısının birebir hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-remote-gpu-cp155-20261211.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): asr.remote.gpu UNVERIFIED kalır; iki
  küresel bayrak false, data_fixture_verified false; ağırlıklı ölçüm
  %30,51 (18,0/59).
- Kapılar: remote-gpu gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP156 — YİRMİNCİ RUST PİLOTU (radio.rf.lab, alt ajan GPT-6.2 Astra): 20/20 kapı yeşili, 3468/3468 birebir

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-11, CP155
  devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü; bu
  pisti GPT-6.2 Astra şeridi yaptı, koordinatör kapıları versions/
  dizininden YENİDEN koşup doğruladı.
- GERÇEK SONUÇ: `radio_rf_lab.py`'nin 25 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/radio-rf-lab-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 3468/3468 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; held-out 402 taze + 617
  bozulmuş girdi özgün; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (448 satır Rust / 485 satır Python), literals
  (2 toleranslı danışma değeri — donmu modülün kendi dürüstlük
  cümleleri), runtime, spawns, tests, error cases (hataya çalışan iki
  fonksiyonun tamamında kayıtlı hatalı vaka), panics, build, recording,
  api.
- KAPSAM DÜRÜSTLÜĞÜ: 242 satırın 239'u (%98); çalıştırılmayan satırlar
  test/üretici paletinin ulaşmadığı üç dal (radio_rf_lab.py 379-380,
  384).
- BAĞLAM (dürüst): bu pist, CP126 ve CP135'in GERÇEK makine kabul
  turlarının yanına BAYT-BİREBİRLİK kanıtını ekler — yani donmu survey
  kararlarının Rust portu da aynı şekilde hesaplar. Gerçek RF hâlâ ayrı
  bir sahip yetkili kabul kapısıdır ve hiçbir istasyon adı/RF iddiası
  yapılmaz.
- SINIRLAR (sahte iddia YOK): rtl_power çALIŞTIRMA, tuner, SDR cihazı,
  alt süreç, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN karar
  yarısının birebir hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-radio-rf-lab-cp156-20261211.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): radio.rf.lab UNVERIFIED kalır; iki
  küresel bayrak false, data_fixture_verified false; ağırlıklı ölçüm
  %30,51 (18,0/59).
- Kapılar: radio-rf-lab gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP157 — YİRMİ BİRİNCİ RUST PİLOTU (asr.backend.npu, alt ajan Nemotron 550B + koordinatör): 20/20 kapı yeşili, 1874/1874 birebir

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-11, CP156
  devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü.
- ŞERİT TARİHİ (dürüst): Nemotron 3 Ultra 550B şeridi köprüyü kurdu,
  kaydı (1874 vaka) ve portu yazdı; kapıyı geçiremedi ve şerit
  limitlerle döndü. Koordinatör teşhisi koydu ve üç gerçek kusuru
  düzeltti:
  1. `npu_device_summary` donmu SIRAYı izlemiyordu — donmu
     `sorted(hailo_devices)[:5]` ifadesi İLK çalışmalı; port intel_npu
     türünü önce denetliyordu. Çözüm: `sorted` ve `", ".join(npus)`
     PyO3 üzerinden YORUMLAYICININ kendi fonksiyonlarına devredildi —
     böylece yinelenemeyen değer ve karışık karşılaştırma hataları
     birebir donmu hata metinlerini üretir.
  2. Köprünün `hailo_devices` öntanımlısı Null'du; donmu öntanımlı BOŞ
     DEMETTİR (scaffold bunları karıştırıyordu — `sorted(None)`
     reddeder, `sorted(())` boş liste verir). Hazırlık bayrakları da
     pyo3 bool'u yerine truthiness değeri olarak geçer.
  3. Donmu mimari regex'i büyük/küçük harf DUYARLIydı (re.I düşürülmüş)
     — "device architecture: hailo_10h" ve çok satırlı probe yanlış
     ayrıştırılıyordu.
  4. Donmu modülün bitişik literal parçalarla yazdığı cümleler portta
     TEK literal olarak yazılıyordu; literals kontrolü bunları işaretliyor
     çünkü birleştiklerinde kayıtlı değeri üretiyorlar. Çözüm: parçalar
     ADLI SABİTLERE konuldu ve çalışma zamanında birleştirildi — port
     artık hiçbir kayıtlı cümleyi tek literal olarak yazmıyor.
- GERÇEK SONUÇ: `npu_backend.py`'nin 10 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/npu-backend-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 1874/1874 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; held-out 137 taze + 154
  bozulmuş girdi özgün; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (694 satır Rust / 456 satır Python), literals
  (hiçbir kayıtlı değer yazılmamış; 2 tanesi muaflıkta), runtime,
  spawns, tests, error cases (hataya çalışan 5 fonksiyonun tamamında
  kayıtlı hatalı vaka), panics (1 tanesi INFALLIBLE gerekçesiyle),
  build, recording, api.
- KAPSAM DÜRÜSTLÜĞÜ: 208 satırın 141'i (%67); çalıştırılmayan satırlar
  köprünün Python'da bıraktığı sınıf gövdeleri (NpuAsrRequest,
  NpuBackendPlan) ve test/üretici paletinin ulaşmadığı korumalı dallar.
- SINIRLAR (sahte iddia YOK): hailo sondajı, OpenVINO, model, dosya
  sistemi, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN karar
  yarısının birebir hesaplandığını kanıtlar; donanım kanıtı CP134
  turları olarak kalır.
- KAYIT: `evidence/rust-pilot-npu-backend-cp157-20261211.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): asr.backend.npu UNVERIFIED kalır; iki
  küresel bayrak false, data_fixture_verified false; ağırlıklı ölçüm
  %30,51 (18,0/59).
- Kapılar: npu-backend gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP158 — YİRMİ İKİNCİ RUST PİLOTU (tv.teletext, alt ajan Step 5 Preview + koordinatör): 20/20 kapı yeşili, 1333/1333 birebir

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-11, CP157
  devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü.
- ŞERİT TARİHİ (dürüst): Step 5 Preview şeridi köprüyü kurdu, kaydı
  (1333 vaka) ve portu yazdı; sağlayıcısı HTTP 429 ile düştü ve 420
  vakada hâlâ uyuşmazlık vardı. Koordinatör tek bir gerçek kusur
  buldu ve düzeltti: `speech_tokens` için kurulan devredilmiş
  `re.findall(…)[:MAX_SPEECH_TOKENS` ifadesi KAPATMA PARANTEZİ
  eksiktiği için her jeton çağrısı "SyntaxError: '[' was never closed"
  üretiyordu (322 vaka ve onu çağıran 98 compare_text vakası).
  Parantez geri konulunca diff 1333/1333 birebir oldu.
- GERÇEK SONUÇ: `tv_teletext.py`'nin 7 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/tv-teletext-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 1333/1333 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; held-out 50 taze + 0
  bozulmuş girdi özgün; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (569 satır Rust / 755 satır Python), literals
  (yok), runtime, spawns, tests, error cases, panics, build, recording, api.
- DEVREDİLEN stdlib YARILARI (dürüst): donmu NFKC normalizasyonu,
  case-fold ve `[^\W_]+` Unicode sözcük sınıfı PyO3 üzerinden
  yorumlayıcının KENDİ `unicodedata`/`re` modüllerine devredilir —
  bayt birebir (lyrics-sync pisti kalıbı); gate'in runtime/spawns
  kontrolleri program başlatma/kütüphane yükleme olmadığını doğrular.
- KAPSAM DÜRÜSTLÜĞÜ: 501 satırın 207'si (%41); çalıştırılmayan
  satırlar köprünün Python'da bıraktığı sınıf gövdeleri ve
  test/üretici paletinin ulaşmadığı korumalı dallar.
- SINIRLAR (sahte iddia YOK): libzvbi, ffmpeg, DVB cihazı, MPEG-TS
  akışı, soket, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN karar
  yarısının birebir hesaplandığını kanıtlar; gerçek teletext çözümü
  ayrı bir sahip yetkili kabul kapısıdır.
- KAYIT: `evidence/rust-pilot-tv-teletext-cp158-20261211.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): tv.teletext UNVERIFIED kalır; iki
  küresel bayrak false, data_fixture_verified false; ağırlıklı ölçüm
  %30,51 (18,0/59).
- Kapılar: tv-teletext gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP159 — YİRMİ ÜÇÜNCÜ RUST PİLOTU (tv.scan, alt ajan GLM-5.3 Flash): 20/20 kapı yeşili, 1591/1591 birebir — bu turun dördüncü şeridi de tamamlandı

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-11, CP158
  devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü; bu
  pisti GLM-5.3 Flash şeridi yaptı, koordinatör kapıları versions/
  dizininden YENİDEN koşup doğruladı. Bu turun (radio.rf.lab, tv.scan,
  npu_backend, tv.teletext) dördüncü ve son şeridi de böylece bitti.
- GERÇEK SONUÇ: `tv_scan.py`'nin 19 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/tv-scan-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 1591/1591 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; coverage 158/158 satır
  (%100); held-out 189 taze + 100 bozulmuş girdi özgün; fmt, clippy,
  cargo test, unsafe, lockfile, advisories, ported, size (752 satır
  Rust / 510 satır Python), literals (yok), runtime, spawns, tests, error
  cases, panics, build, recording, api.
- DÜRÜST NOTLAR: (1) kapının hata-yolu dedektörü
  `scan_dialog_open_decision`'nin docstring'ındaki "raise" kelimesine
  takılıyor (tv_scan.py 530) — orijinalin ASLA çalıştıramadığı bir hata
  yolu; şerit bunu fonksiyonun beklenmeyen anahtar sözcük argümanındaki
  GERÇEK TypeError'ını kaydederek çözdü ve port onu pyo3 bağlamasıyla
  bayt birebir üretir (bastırma yok, known-diffs kaydı yok). (2) Üç
  donmu reddin cümlesi orijinalde bitişik literal parçalarla yazılmış;
  port her parçayı aynen kendi sabiti olarak tutup çalışma zamanında
  birleştirir — tıpkı donmu derlemenin yaptığı gibi. (3) Audit kaydı
  şeridin üç başarısız kapı yinelemesini de dürüstçe gösterir.
- SINIRLAR (sahte iddia YOK): tarayıcı, Qt, w_scan_cpp/dvbv5-scan alt
  süreci, DVB cihazı, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN
  karar yarısının birebir hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-tv-scan-cp159-20261211.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): tv.scan UNVERIFIED kalır; iki küresel
  bayrak false, data_fixture_verified false; ağırlıklı ölçüm %30,51
  (18,0/59).
- Kapılar: tv-scan gate (versions/ dizininden, koordinatör doğrulaması)
  exit 0; pytest portable/analysis + portable/host -> 1918 passed,
  20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP160 — YİRMİ DÖRDÜNCÜ RUST PİLOTU (radio.rds.dls, alt ajan GPT-6.2 Astra): 20/20 kapı yeşili, 2920/2920 birebir

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-11, CP159
  devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü; bu
  pisti GPT-6.2 Astra şeridi yaptı, koordinatör kapıları versions/
  dizininden YENİDEN koşup doğruladı.
- GERÇEK SONUÇ: `fm_rds.py`'nin 13 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/fm-rds-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 2920/2920 kayıt birebir VE
  `--messages` ile hata metinleri de birebir (düşen vaka yok); held-out
  262 taze + 228 bozulmuş girdi özgün; birimizin KENDİ 96 testi de Rust
  ihraçlarıyla GEÇİYOR; fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (360 satır Rust / 414 satır Python), literals
  (yok), runtime, spawns, tests, error cases, panics, build, recording, api.
- SAAT SABİTLEME (dürüst): donmu modül saat okuyor (çağıran-veya-şimdi
  damgası); kayıt `--pin` ile sabitlendi, port kayıtlı damgayı sabit
  yardımcıdan üretir ve SAAT UYDURMAZ; held-out her koşuda yeniden
  çizildiği hâlde eşleşiyor.
- KAPSAM DÜRÜSTLÜĞÜ: 165 satırın 145'i (%87); çalıştırılmayan satırlar
  test/üretici paletinin ulaşmadığı beş dal (fm_rds.py 231, 274-288,
  332-334, 488); `CaptureRefusal` sınıfı köprüde Python'da kalıyor.
- SINIRLAR (sahte iddia YOK): RDS çözme, tuner, SDR cihazı, soket, ağ ve
  KURULUM yok — pist yalnızca PORT EDİLEN karar yarısının birebir
  hesaplandığını kanıtlar; gerçek RDS alımı ayrı bir sahip yetkili kabul
  kapısıdır.
- KAYIT: `evidence/rust-pilot-fm-rds-cp160-20261211.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): radio.rds.dls UNVERIFIED kalır; iki
  küresel bayrak false, data_fixture_verified false; ağırlıklı ölçüm
  %30,51 (18,0/59).
- Kapılar: fm-rds gate (versions/ dizininden, koordinatör doğrulaması)
  exit 0; pytest portable/analysis + portable/host -> 1918 passed,
  20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP161 — YİRMİ BEŞİNCİ RUST PİLOTU (radio.dab, alt ajan Nemotron 550B): 20/20 kapı yeşili, 1126/1126 birebir

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-11, CP160
  devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü; bu
  pisti Nemotron 3 Ultra 550B şeridi yaptı, koordinatör kapıları
  versions/ dizininden YENİDEN koşup doğruladı.
- GERÇEK SONUÇ: `dab_radio.py`'nin 12 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/dab-radio-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 1126/1126 kayıt birebir VE
  `--messages` ile hata metinleri de birebir (262'si hata vakası);
  held-out 82 bozulmuş girdi özgün (taze çizilecek yeni girdi kalmadı —
  kayıt zaten kapsıyor); fmt, clippy, cargo test, unsafe, lockfile,
  advisories, ported, size (907 satır Rust / 340 satır Python), literals,
  runtime, spawns, tests, error cases, panics, build, recording, api.
- SAAT SABİTLEME (dürüst): donmu `utc_now` saat okur; kayıt `--pin` ile
  sabitlendi ve port kayıtlı damgayı sabit yardımcıdan üretir; DABError
  sınıfı köprüde Python'da kalır (gölge ihracat).
- KAPSAM DÜRÜSTLÜĞÜ: 156 satırın 153'ü (%98); çalıştırılmayan satırlar
  test/üretici paletinin ulaşmadığı iki dal (dab_radio.py 258-259, 365).
- LİTERALS: iki TOLERANSLI danışma değeri — donmu DAB kanal
  frekansları; modülün kendi `DAB_HZ = {"5C": 178_352_000,
  "11D": 222_064_000}` sabitinden altyazılarıyla BİREBİR alıntılanmıştır
  (uyydurma yok); bir değer `recorded-literal` ile muaflıkta. Panics
  kontrolünde 12 pozisyon `// INFALLIBLE:` gerekçesiyle (orijinalin de
  imkânsız saydığı durumlar).
- SINIRLAR (sahte iddia YOK): DAB çözme, welle-cli, tuner, soket, ağ ve
  KURULUM yok — pist yalnızca PORT EDİLEN karar yarısının birebir
  hesaplandığını kanıtlar; gerçek DAB alımı ayrı bir sahip yetkili kabul
  kapısıdır.
- KAYIT: `evidence/rust-pilot-dab-radio-cp161-20261211.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): radio.dab UNVERIFIED kalır; iki küresel
  bayrak false, data_fixture_verified false; ağırlıklı ölçüm %30,51
  (18,0/59).
- Kapılar: dab-radio gate (versions/ dizininden, koordinatör doğrulaması)
  exit 0; pytest portable/analysis + portable/host -> 1918 passed,
  20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP162 — YİRMİ ALTINCI RUST PİLOTU (tv.web.tv, alt ajan GLM-5.3 Flash + koordinatör): 20/20 kapı yeşili, 564/564 birebir

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-11, CP161
  devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü.
- ŞERİT TARİHİ (dürüst): GLM-5.3 Flash şeridi köprüyü kurdu, kaydı (564
  vaka) ve portu yazdı — diff'i zaten 564/564 birebir yapmıştı;
  sağlayıcısı kapıyı parlatırken HTTP 429 ile düştü. Koordinatör dört
  mekanik bulguyu düzeltti (kullanılmayan Map importu, FROZEN_REF için
  allow(dead_code), `('a'..='z')` → `is_ascii_lowercase`, elle dilim →
  `strip_prefix`), fmt koştu, crate'ı versions/ dizinine taşıyıp kök
  yolu düzeltti ve kapıyı ORADA yeniden koştu.
- GERÇEK SONUÇ: `tv_web_tv.py`'nin 11 ihracatının Rust portu
  (`versions/v0.3.0-portable-next-20261210/tv-web-tv-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 564/564 kayıt birebir VE
  `--messages` ile hata metinleri de birebir; held-out 100 bozulmuş
  girdi özgün (kayıt dışında taze girdi kalmadı); fmt, clippy, cargo
  test, unsafe, lockfile, advisories, ported, size (701 satır Rust /
  236 satır Python), literals (yok), runtime, spawns, tests, error cases,
  panics, build, recording, api. COVERAGE 107/107 satır (%100).
- SINIRLAR (sahte iddia YOK): HTTP isteği, $HOME yazma, alt süreç, ağ ve
  KURULUM yok — pist yalnızca PORT EDİLEN karar yarısının birebir
  hesaplandığını kanıtlar.
- KAYIT: `evidence/rust-pilot-tv-web-tv-cp162-20261211.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): tv.web.tv UNVERIFIED kalır; iki küresel
  bayrak false, data_fixture_verified false; ağırlıklı ölçüm %30,51
  (18,0/59).
- Kapılar: tv-web-tv gate (versions/ dizininden, koordinatör
  doğrulaması) exit 0; pytest portable/analysis + portable/host ->
  1918 passed, 20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP163 — YİRMİ YEDİNCİ RUST PİLOTU (asr.live.whisper + asr.word.cues, alt ajan Step 5 Preview): 20/20 kapı yeşili, 3628/3628 birebir

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-11, CP162
  devamı): bayt-birebir Rust kanıtı ÇOKLU ALT AJANLARLA sürdürüldü; bu
  pist en büyük kalan birimdi (canlı ASR işçisi) ve Step 5 Preview
  şeridi yaptı, koordinatör kapıları versions/ dizininden YENİDEN koşup
  doğruladı.
- GERÇEK SONUÇ: `worker.py`'nin 27 modül fonksiyonundan 23'ünün Rust
  portu (`versions/v0.3.0-portable-next-20261210/worker-rs`) rust-anything
  kapılardan TAMAMEN geçti (exit 0): 3628/3628 kayıt birebir VE
  `--messages` ile hata metinleri de birebir (864'ü hata vakası; üretilen
  3628, düşen 0); held-out 274 taze + 660 bozulmuş girdi özgün; fmt,
  clippy, cargo test, unsafe, lockfile, advisories, ported, size (1022
  satır Rust / 1358 satır Python), literals (yok), runtime, spawns, tests,
  error cases, panics, build, recording, api. Kayıt tam test keşfi +
  438 elle yazılmış girdi (gerçek okunabilir dosya, çalıştırılabilir,
  dizin, sabit whisper.cpp girdisi, geçerli kimlik, yeniden-deneme
  penceresi sınırları; üreticinin ulaşmadığı hata yolları: ofset şekli,
  hatalı metin tipleri, surrogate/400-bayt sınırı, MAX_CUES/MAX_WORDS,
  kendi cueliğinin dışındaki sözcük, bool-float ofsetleri, demet-liste
  jetonları).
- PYTHON'DA KALAN DÖRT FONKSİYON (dürüst, gerekçeli): `elapsed_ms`,
  `latency_fields`, `with_latency` — `time.monotonic()` okuyorlar ve
  `record --pin` bunu sabitlemiyor (sadece time.time/time_ns/datetime/
  random sabitlenir); şerit aynı girdinin iki koşuda iki farklı değer
  kaydolduğunu ÖLÇTÜ (34613183 ve 36100495) — hiçbir port kayıtlı bir
  değeri üretemez, held-out doğal olarak kararsız olurdu;
  `load_backend` — kararı tembel import, başarıda köprünün taşıyamayacağı
  canlı bir WhisperModel nesnesi döndürüyor.
- PORTTA DÜZELTİLEN DOKUS GERÇEK UYUŞMAZLIKLAR (9 adet, iki diff turunda):
  bayt/dizi işaretçileri için len(), sözcük düzeyi arity (3,4), tokens'un
  demet değil LİSTE olması, str + int'ın kendi birleşim yazımı, sonlu
  olmayan sözcük zamanlamaları, cueliğinin dışına yuvarlanan bir sözcük,
  sabitlenmiş ofset şekli.
- PORTTA DOKÜMANTE SINIRLAR: i128 ötesinde bir int i128::MAX'ta durur
  (64 bit ötesi tamsayılar {"$int": digits} ile geçer; karşılaştırılan
  her sınır bundan çok küçük); int-float sıralaması f64 üzerinden gider;
  dize olmayan anahtarlı bir sözlük ($dict) bir dize aramasını, yorumlayıcının
  olmayan anahtarda yaptığı gibi KeyError ile yanıtlar.
- KAPSAM DÜRÜSTLÜĞÜ: 1039 satırın 403'ü (%38); kapsanmayan her satır
  alıntılanan canlı Python yarısıdır (sınıflar, CLI, alt süreç/iş
  parçacığı/pipe makinesi, docstring'ler), iki istisna: worker.py 890
  (resolve_decoder'ın no_decoder'ı — ffmpeg kurulu) ve 968-969
  (_segment_words'un float() çevresindeki savunmacı except — değer zaten
  int/float tiplemeli).
- SINIRLAR (sahte iddia YOK): Whisper çALIŞTIRMA, model yükleme, ffmpeg,
  alt süreç, pipe, ağ ve KURULUM yok — pist yalnızca PORT EDİLEN karar
  yarısının birebir hesaplandığını kanıtlar; gerçek transkripsiyon ayrı
  bir sahip yetkili kabul kapısıdır.
- KAYIT: `evidence/rust-pilot-worker-cp163-20261211.json`. Registry
  DEĞİŞMEDİ (CP133 politikası): asr.live.whisper ve asr.word.cues
  UNVERIFIED kalır; iki küresel bayrak false, data_fixture_verified
  false; ağırlıklı ölçüm %30,51 (18,0/59).
- Kapılar: worker gate (versions/ dizininden, koordinatör doğrulaması)
  exit 0; pytest portable/analysis + portable/host -> 1918 passed,
  20 skipped; guard --check ok.
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP164 — PORT LİNİNİN DOĞRULAMASI (dört alt ajan: selftest + harita + 27 rapor kartı)

- SAHİP TALİMATI ("...coklu subagentlar acabilirsin...", 2026-12-14, CP163
  devamı): köprülenebilir birimler tükenince (27/29; kalan ikisi
  sınıf-only radio_language.py ve sahip kurallarının ayırdığı
  install_oneline.py) dört şerit lincin KENDİ doğruluğunu ve
  belgelenmesini yaptı.
- SELFTEST (GPT-6.2 Astra): `rust-anything selftest --strict --lang python`
  — ekilen 16 bozuk porttan 15'i YAKALANDI (boş port, hep atan, yanlış hata
  tipi, kayıtlı sonuçların düz ve recorded-literal işaretli sabit
  kopyalanması, süreci sonlandıran, orijinale açılan — düz ve SPAWNS
  işaretli —, cases.jsonl'ı include_str! ile dahil eden, yalnızca kayıt
  dışında farklı, hatalı vakaları ve metadata'yı silen — düz, cases.jsonl
  içinden ve legacy_recording işaretli —, known-diffs ekleyen, float
  toleransını 0.9 yükselten); DOĞRU port geçti; strict mod 1 ile çıktı.
- TEK AÇIK NOKTA (aracın kendi belgelemesi, SAKLANMADI): ekilen "fazla
  çıktı basan port" YAKALANMADI — bir birimin diff'i, portun kendisine
  verilen stdout'a yazdığı metni karşılaştırır (orijinal de bastırdiğinde),
  gerçek standart çıktıya println! ile basılanı değil. Bu hattın hiçbir
  pilotu bir şey basmıyor; boşluk burada kayıtlı.
- PORTHARİTASI (GLM-5.3 Flash): `rust/PORT_MAP.md` (`map --check` exit 0)
  — portable/analysis'in 29 biriminden 27'si 1:1 Rust portuyla eşleşmiş,
  eksik yok; toplam 49.629 kayıtlı vaka; her birimde son diff N/N; hiçbir
  `changed_upstream` yok (orijinalin hiçbiri kaydından sonra
  değişmemiş). Koordinatör haritadaki 27 MAKİNE yolunu depo-göreli yolla
  değiştirdi (bu commit'teki tek el düzenlemesi).
- RAPOR KARTLARI (Nemotron 550B: ilk 14; Step 5 Preview: son 13): 27/27
  birim kart aldı (REPORT.md + card.svg, çağrı dahil bench, --min-ms 50,
  bu makine: Ryzen 7 9800X3D, 16 çekirdek); her birimde tam karşılaştırma
  ve %0.0 fallback; hepsi "off" (hiçbir pilot bir yerde AÇIK değil).
- HIZ DÜRÜSTLÜĞÜ: çağrı dahil hız çoğunlukla 1'in ALTINDA (küçük karar
  fonksiyonlarında pyo3 marşallasma baskın): channel-handoff 1.3x hızlı,
  diğerleri 1.2x–24x yavaş (queue-integrity 24x, lyrics-sync 5.3x,
  record-formats 4.9x); tek tek fonksiyonlar kazanıyor (mpeg_crc32 37x,
  local_tv_url_allowed 3.2x, rms 2.5x). Bu hattın iddiası BAYT BİREBİRLİK,
  hız değil — kartlar bunu olduğu gibi söylüyor.
- ARAÇ ZİNCİRİ NOTU (dürüst): araç cargo'yu MINİMAL ortamla
  (CARGO_TARGET_DIR, HOME, PATH) çalıştırır ve RUSTUP_TOOLCHAIN'i
  çocuktan SÖKER; crate'lerin rust-version'ı 1.97 istediğinden kapı/rapor
  koşuları zaman zaman MSRV kontrolüne (1.96) düşer ve yeniden
  denemede toparlanır; rapor şeridi son worker kartının rustc 1.97.1 ile
  derlendiğini doğruladı. Sık yapılan `RUSTUP_TOOTCHAIN` yazım hatası
  rustup tarafından sessizce yok sayılır (ilk başarısız denemelerin
  nedeni buydu).
- SINIRLAR (sahte iddia YOK): selftest DENETÇİYİ sınar, portları değil;
  portların kanıtı her birimizin kendi kapısıdır (exit 0, 20/20,
  versions/ dizininden yeniden koşulmuş). Hız iddiası yok; hiçbir pilot
  açılmadı; bu kartlardan kurulum/merge/release çıkmaz.
- KAYIT: `evidence/port-line-verification-cp164-20261214.json`. Registry
  DEĞİŞMEDİ: iki küresel bayrak false, ağırlıklı ölçüm %30,51 (18,0/59).
- Kapılar: pytest portable/analysis + portable/host -> 1918 passed,
  20 skipped (değişmedi); guard --check ok (exit 0), --require-ready
  exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP165 — TAZE GİRDİ PARİTESİ (27 pilot fuzz), OBLIGATIONS ENVANTERİ ve KORUMA İDDİA DENETİMİ

- SAHİP TALİMATI (CP164 devamı, 2026-12-14): beş paralel şerit kanıtı
  kayıtlı vakaların ÖTESİNE taşıdı — hiçbir köprülenebilir birim kalmadığı
  için (27/29; kalan ikisi kapalı) tur, lincin kendi doğruluğunu
  sınamaya ve iddialarını denetlemeye gitti.
- FUZZ (GLM-5.3 Flash: ilk 9; Step 5 Preview: 10-18; Nemotron 550B:
  19-27): `rust-anything fuzz --json`, tohumlar 4101-4309, tek raunt,
  --keep YOK, `versions/v0.3.0-portable-next-20261210/` içinden:
  TOPLAM 22.739 TAZE VAKA (6.075 + 10.901 + 5.763), SIFIR SAPMA — hiçbir
  tazed girdi portun dönüş değerini veya attığı hatayı orijinalinden
  ayıran çıkmadı. Koordinatör üç sürprizli sayıyı farklı tohumla
  yeniden koşup doğruladı (channel-handoff 0, tv-epg 2/2, dab-radio 2/2).
- İNCE KAPSAM (dürüst sınır, YENİ KANIT sayılmadı): dört crate taze
  kapsam ekleyemedi: channel-handoff-rs 0 taze vaka (ihraçları
  tiplesiz; üreteç yalnızca kanonik 90 corpusunu üretir, kaydın
  tamamı bu zaten — tohumdan bağımsız), singing-rs 0 (alfabe 341
  kayıtlı vakada tükenmiş), tv-web-tv-rs 0 (taranacak fonksiyon yok,
  564 vakası testlerden), tv-epg-rs 2 ve dab-radio-rs 1-2 taze vaka.
  Bu dörtlünün paritesi kayıtlı vakalara ve kapılara dayanır, taze
  girdilere değil.
- OBLIGATIONS (GPT-6.2 Astra, `--json` iki kez, exit 0, hiçbir yazım
  yok): portable/analysis'te 2.240 yükümlülük. export 2.001 (TAM denen
  tek aile), error-path 220 (aracın kendi tanımı gereği kısmi: yalnızca
  açık failure cümleleri), flag 12 kısmi, env 7 kısmi, command 0 ve
  route 0 BİLİNMEYEN (numaralandırılmadı — yokluk kanıtı değil).
  Araç numaralandıramadığı yerleri sözlü veriyor: worker.py:634 ve
  speakers_sound.py:448.
- EVIDENCE TUZAGI (dürüst): `--evidence` koşusu 2.240 yükümlülüğü
  hepsini "kapsanmamış" çıkardı — crate'leri aradığı ALT KLASÖRDE
  bulamadı (onlar versions/ dizininde). Bu sıfır bir ARTEFAKT, kapsama
  kararı değil. Elle eşleştirmede 27 pilotun 463 birim-nitelikli
  ihracatı haritayla BİREBİR uyuşuyor; eksik yok. Port dışında 1.538
  ihracat var (çoğunlukla Python'da kasten bırakılan modül sabitleri ve
  sınıf metotları; 184'i iki kapalı modülde), 34 açık raise cümlesi
  kayıtlı hata vakasıyla SONUÇ olarak eşleşti (tümevarım dalga
  kapsamı iddia edilmiyor).
- DENETİM (GLM-5.3 Flash): ağırlıklı ölçüm BİREBİR yeniden türetildi
  (59 satır, 18 PARTIAL / 36 UNVERIFIED / 5 MISSING -> 18,0/59 = %30,51);
  registry beklenen gibi (iki küresel bayrak false, 59 fixture'ın 0'ı
  true, 19 parity satırı — hepsi UNVERIFIED, CP133 politikası; parity'yi
  1.0 saymak %54,66 verirdi, hiçbir iddia bunu kullanmıyor); 117 kanıt
  dosyasının hepsi ayrıştırılabilir, 83'ü şema alanlarını taşıyor ve
  CP124-CP164'ün adlandırdığı HER dosya tam uyumlu; üç kapı canlı
  koşuldu: pytest 1918 passed / 20 skipped (exit 0), guard --check
  exit 0, --require-ready exit 3 (HOLD değişmedi).
- İKİ YAPIRSAL BOŞLUK BULUNDU, BİRİ KAPATILDI: (1) 41 bölümden 10'u
  (CP124-CP132, CP140) kanıt dosyasını ADLANDIRMIYORDU — bu girişle
  her birine tam işaretçi eklendi (CP132'nin kanıtı registry'nin
  owner_review bloğu, CP140'ın kanıtı sürüm dizininin manifest.json'u);
  (2) eski 34 kanıt dosyasında (çoğunlukla 2026-11-30..12-03 dönemi,
  yardımcı raporlar) şema alanları eksik — uydurma değerle
  retro-fitlemek yerine olduğu gibi bırakıldı. CP136'nın kapısı erken
  araç sürümünde 21/21 idi (sonraki 26 pilot 20/20): iki yerde de aynı
  yazıldığı için yeniden yazılmadı, not düşüldü.
- KAYIT: `evidence/fresh-input-parity-cp165-20261214.json`. Registry
  DEĞİŞMEDİ: iki küresel bayrak false, ağırlıklı ölçüm %30,51 (18,0/59).
  Taze girdi paritesi satır terfisi DEĞİL (CP133).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP166 — GERÇEK PARİTE HATALARI BULUNDU VE DÜZELDİ (boş-konteyner truthiness + marker çözmelemesi, dalga 1)

- SAHİP TALİMATI (CP165 devamı): ince kapsamı kapatmak için yazılan ÖZEL
  ÜRETECLER gerçek hatalar buldu — kanıt zinciri işe yarıyor.
- HATA AİLESİ 1 (truthiness): portlar kaydedicinin BOŞ konteyner
  marker'larını ({"$bytes": []}, {"$tuple": []}, {"$set": []}) doğru
  sayıyordu; Python bool() yanlış diyor. 14 sapma (singing 11, tv-web-tv
  3). Hiçbir kayıt boş olanı içermediği için bütün kapılar geçmişti.
  19 crate'de `recorder_container_empty` ile düzeltildi (record-formats
  ve translation-market kendi kollarıyla).
- HATA AİLESİ 2 (marker çözmelemesi): boş-konteyner süpürmesi
  (gen_empty.py, tohumlar 47xx) 9 crate'de 156 sapma buldu — tek kök
  neden: marker'lar ham JSON objesi olarak porta geliyor, portlar onu
  düz dict sayıyordu. Hata mesajları 'dict' diyordu Python 'set'/'bytes'/
  'tuple' dediğinde (tv-timeshift 58, tv-epg 51, tv-tune 15); sonuçlar
  marker anahtarı taşıyordu (record-unified 11); sınır bir bool olmayan
  word_times'i Python'ın kendi kontrolünden ÖNCE reddediyordu (worker 10);
  bir kaynak `in`'in kendisinden önce reddediliyordu (tv-scan 7);
  JSONDecodeError'a ValueError ön eki ekleniyordu (remote-gpu 1);
  bytes birleştirme hatasının metni farklıydı (record-formats 3).
- ONARIM: singing, tv-web-tv, worker, tv-timeshift, tv-scan koordinatör
  tarafından; tv-epg, record-formats, tv-tune, record-unified, remote-gpu
  iki GPT-6.2 Astra şeridi tarafından. tv-web-tv iki geçişte tamamlandı
  (hash'lenemeyen url'un küme literali + Python'ın int-in-bytes üyeliği).
- DOĞRULAMA (hepsi koordinatör tekrar koştu): kapı 20/20 exit 0 (kayıtlı
  vakaların tamamı eşleşiyor: record-unified 2936/2936, tv-tune 3341/3341,
  worker 3628/3628, tv-epg 351/351); corpus tohumunun tekrar oynatması
  200/200 sıfır sapma; düz üreteçle taze tohumlarda da sıfır sapma
  (worker 1947, record-unified 1796, tv-tune 1533).
- radio_language (sınıf-only) SCRATCH sınavında kesin kapandı: analyze
  `bridgeable: 0` diyor, bridge "every export must stay in Python" diyerek
  reddediyor (özel metotlar + public attribute'lar), record'un sınıf
  metodu kavramı yok. Karar artık kanıtlı.
- AÇIK KALAN (saklanmadan): kalan 16 crate'in süpürmesi iki şeritte
  sürüyor (GLM-5.3: channel-handoff, channel-prefs, dab-radio, fm-rds,
  lyrics-sync, model-market; Step 5: npu-backend, queue-integrity,
  radio-buffer, radio-capture, radio-rf-lab, record-ai-subtitles).
  channel-handoff'ın sıfır-taze-vaka boşluğu bu turda da kapanamadı
  (tiplesiz ihraçlar; üreteç kaydın kanonik corpusunu üretiyor). Bu
  nedenle "kayıtların ötesinde bayt birebirllik" iddiası şimdilik YALNIZCA
  süpürülmüş 17 crate için doğrulanmıştır.
- KAYIT: `evidence/marker-decoding-cp166-20261215.json`. Registry
  DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59), iki küresel bayrak false.
- Kapılar: pytest 1918 passed / 20 skipped (değişmedi); guard --check
  exit 0; --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP167 — MARKER ÇÖZMELEMESİ DALGA 2 (19.397 sapma, 5 pilot; panikler ve bağlama katmanı truthiness'i dahil)

- SAHİP TALİMATI (CP166 devamı): boş-konteyner süpürmesi sonraki altı
  pilota geçti ve bulgular tür olarak daha ağirdi: yanlış dal, çıktıya
  sızan marker anahtarları, 720 PANİK ve pyo3 BAĞLAMA katmanının kendi
  truthiness'i.
- SONUÇ (Step 5 Preview şeridi + yazdığı salt-okunur replica
  /tmp/opencode/verify-round/sweep.py): 160.140 marker varyantından
  19.397 sapma — queue-integrity 8.924, npu-backend 3.458,
  radio-capture 2.752, radio-buffer 2.688, record-ai-subtitles 1.575;
  radio-rf-lab TEMİZ (56.160 varyant, canlı Python objeleriyle çalıştığı
  için tasarım gereği bağışık). Boş ve dolu marker aynı oranda sapıyor:
  tetikleyen KONTEYNERİN TİPİ, doluluğu değil.
- AİLE A (marker çözmelemesi, CP166'nın derin hali): $set kendi
  anahtarıyla iter ediliyordu; marker anahtarları biçimlendirilmiş metne,
  dönüş değerine ve ffmpeg argv'sine sızıyordu (render_status,
  rolling_lag_samples, bounded_admission, decode_audio_command,
  subtitle_clock); gerçek bir set hash'lenebilirken marker dict
  "unhashable" sanılıyordu; Python repr'ları (set(), (1,), b'hi')
  hiç üretilmiyordu.
- AİLE B (PANİKLER, npu-backend): lib.rs'teki `as_str().unwrap()` bir
  tuple/set marker'ını PanicException'a çeviriyordu (orijinal donmu
  ValueError'ını atıyor) — 720 vaka. worker-rs kalıbına geçildi: bağlama
  değeri olduğu gibi alıyor.
- AİLE C (BAĞLAMA KATMANI TRUTHINESS'i): pyo3'nun tipli `bool` çıkarımı
  bool olmayan marker'ı sınırda reddediyordu (queue-integrity:
  music_mode/speech_priority/broadcaster); `as_bool().unwrap_or(false)`
  truthy marker'ı sessizce false okuyordu (npu: profile_backend,
  npu_engine_name); bir port.rs yeri `!= json!(true)` ile karşılaştırıyordu
  (record-ai-subtitles: caption_guard). Hepsi artık portun kendi
  truthy'i ile karar veriyor.
- ONARIM: queue-integrity, radio-buffer, radio-capture (GPT-6.2 Astra
  şeritleri — ilk Nemotron ataması iki kez sağlayıcı taşıma hatasıyla
  düştü, Astra'ya taşındı); npu-backend (Step 5 Preview);
  record-ai-subtitles (koordinatör: py_iter/py_str/py_add/
  py_round_input_error/py_index/subtitle_line_text marker-faithful Python
  semantiği kazandı — tip başına concat reddi ve tuple-vs-set subscript
  mesajları dahil).
- DOĞRULAMA (hepsi koordinatör tekrar koştu): kapı 20/20 exit 0 ve kayıtlı
  vakaların tamamı eşleşiyor (queue-integrity 499/499, radio-buffer
  1709/1709, radio-capture 1722/1722, record-ai-subtitles 908/908,
  npu-backend 1874/1874); TAM havuz tekrar oynatması sıfır sapma
  (17.292 + 27.816 + 22.824 + 16.260 + 19.788 = 103.980 varyant); düz
  üreteçle taze tohumlarda da temiz (npu 548, record-ai-subtitles 2.763).
  npu şeridi kendi derin probasını da koştu (989.545 + 1.750 karşılaştırma)
  ve havuzun ötesinde bir hata daha buldu (readiness'in nodes/arch'i donmu
  reddiden ÖNCE hesaplanıyordu) — düzeltildi. Replica araca karşı
  doğrulandı (queue-integrity 4712: replica 95/105 = araç 95/105).
- KAPSAM DURUMU: 27 pilotun 21'i süpürüldü ve temiz/düzeltildi doğrulandı;
  kalan altısı (channel-handoff, channel-prefs, dab-radio, fm-rds,
  lyrics-sync, model-market) GLM şeridinin süpürmesinde. channel-handoff'ın
  sıfır-taze-vaka boşluğu hâlâ açık (tiplesiz ihraçlar). "Kayıtların
  ötesinde bayt birebirllik" iddiası 21 crate için DOĞRULANMIŞ, kalan
  altısı için sürüyor.
- KAYIT: `evidence/marker-decoding-cp167-20261215.json`. Registry
  DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59), iki küresel bayrak false.
- Kapılar: pytest 1918 passed / 20 skipped (değişmedi); guard --check
  exit 0; --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP168 — SÜPÜRME TAMAMLANDI: 27/27 pilot temiz (dalga 3: dab-radio + lyrics-sync onarımı)

- SAHİP TALİMATI (CP167 devamı): son altı pilotin süpürmesi envanteri
  kapattı — channel-handoff, channel-prefs, fm-rds, model-market TEMİZ
  (23/200/200/200 taze vaka, sıfır sapma); dab-radio (20 sapma, 6 sınıf)
  ve lyrics-sync (18 sapma, 5 sınıf) onarıldı.
- ÜÇ DALGADA BULUNAN TOPLAM: 14 + 156 + 19.397 + 38 = 19.605 sapma —
  kayıtların ötesinde taze girdilerle bulunan her biri düzeltildi veya
  belgelendi.
- DAB-RADIO (Step 5 Preview): clean_text(value, limit: i64) ve
  archive_plan(mux, include_images: bool) sınırlarında pyo3 çıkarımı
  çözülmüş konteyner reddediyordu (her iki parametre artık Bound<PyAny>
  + port_value; dilim kuralları ve truthiness gövdede); py_str/py_repr
  marker çözmiyordu; type_name "dict" diyordu; regex bytes'i yanlış
  mesajla reddediyordu; marker subscript KeyError dönüyordu. Şerit kendi
  derin probalarıyla bulduğu ek sapmaları da çözdü (dict dilimi
  KeyError, str-only concat, frequency_hz'de truthiness-vs-is-None, len()
  karakter sayımı, json.loads reddi, fullmatch anchoring) ve 17 kullanılmayan
  iskelet yardımcısını sildi (1119 -> 870 satır).
- LYRICS-SYNC (GPT-6.2 Astra): py_str $bytes'i ham bırakıyor ve boş $set'i
  {} yazıyordu — bu BİR KARARI SESSİZCE ÇEVİRİYORDU (matches_record
  anahtarları findall ile katlıyor: "{}" -> "" ama "set()" -> "set"),
  yani bir vakada Python False dediğinde port True diyordu; dict_get tuple
  marker'ını eşleme sayıyordu; cue_at/srt_cue_blocks marker'ın kendi
  anahtarını iter ediyordu; type_name float() reddinde "dict" diyordu.
  İkinci tohum üç sapma daha buldu (bayt değerli duration, tuple timestamp),
  hepsi düzeltildi.
- DOĞRULAMA (koordinatör tekrar koştu): iki crate'de kapı 20/20 exit 0 ve
  kayıtlı vakaların tamamı eşleşiyor (dab-radio 1126/1126, lyrics-sync
  1658/1658); corpus tohumlarının tekrar oynatması sıfır sapma (4703/4951,
  4705/4961); üçüncü taze tohumlar da temiz (4964, 4963); düz üreteç taze
  tohumda temiz (2/2, 622/622).
- BELGELENEN SINIR (gizlenmedi): yalnız-surogat str'leri Rust String'inde
  taşınamaz; port U+FFFD koyar (referans crate record-ai-subtitles de aynı).
  Hiçbir kayıtlı vaka, yerleşik üreteç ve zorunlu süpürme bu değerlere
  ulaşamaz; yalnızca dab-radio şeridinin kendi derine probe'u görür
  (2.604 vaka, tamamı bu sınıf).
- HAT DURUMU: 27/27 pilot süpürüldü VE temiz — her crate kapısı 20/20
  (kayıtlı vakaların tamamı eşleşir), taze girdi süpürmeleri sıfır sapma,
  düz üreteç taze tohumlarda temiz. İki sınır dürüstçe açık:
  channel-handoff'in sıfır taze-vaka kapsamı (tiplesiz ihraçlar) ve
  yalnız-surogat yerine koyması.
- KAYIT: `evidence/marker-decoding-cp168-20261216.json`. Registry
  DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59), iki küresel bayrak false.
- Kapılar: pytest 1918 passed / 20 skipped (değişmedi); guard --check
  exit 0; --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP169 — KAPANIŞ DOĞRULAMASI: 27/27 pilot kapısı 20/20, 49.629 kayıtlı vaka eşleşti

- SAHİP TALİMATI (CP168 devamı): üç onarım dalgası commit'lendikten sonra
  dört paralel şerit 27 pilotun KAPISINI versions/ dizininden taze koştu.
- SONUÇ: HER crate exit 0, tam 20 pass, FAIL yok; her kayıtlı vaka
  bayt-birebir eşleşiyor; her kayıt "record wrote it unchanged, 0 dropped";
  held-out (taze + pertürbe) girdiler de eşleşiyor. Kayıtlı vaka sayıları
  49.629'a toplandı — port haritasındaki toplamla BİREBİR aynı.
- ŞERİT TABLOSU: GLM-5.3 (channel-handoff 90/90, channel-prefs 3328/3328,
  dab-radio 1126/1126, fm-rds 2920/2920, lyrics-sync 1658/1658,
  model-market 3280/3280, npu-backend 1874/1874); Step 5
  (queue-integrity 499/499, radio-buffer 1709/1709, radio-capture
  1722/1722, radio-rf-lab 3468/3468, record-ai-subtitles 908/908,
  record-formats 2255/2255, record-unified 2936/2936); Nemotron 550B
  (remote-gpu 2006/2006, remote-hub 2218/2218, remote-mobile 1841/1841,
  singing 341/341, speakers-sound 1643/1643, translation-market
  2277/2277, tv-epg 351/351); GPT-6.2 Astra (tv-scan 1591/1591,
  tv-teletext 1333/1333, tv-timeshift 722/722, tv-tune 3341/3341,
  tv-web-tv 564/564, worker 3628/3628).
- HİJYEN (radio-rf-lab): kapanış süpürmesi iki kayıtlı modül sabitinin
  porta yazıldığını işaretledi (orijinalin kendi sabitleri,
  radio_rf_lab.py:247 ve :259). Koordinatör her ikisini hattın tanıdığı
  satır sonu `// recorded-literal:` marker'ıyla işaretledi; kontrol artık
  "no recorded values written into the port; 2 values exempted" diyor.
  Kapı 20/20, behavior 3468/3468 (koordinatör yeniden koştu).
- ARİTMETİK NOTU (dürüst): GLM şeridinin özet satırı "13.276" yazdı, kendi
  crate sayıları 14.276'ya toplanıyor; koordinatör dört şeridi yeniden
  topladı (11.179 + 13.497 + 10.677 + 14.276 = 49.629) ve port haritasıyla
  eşleştiğini doğruladı — crate bazındaki sayılar geçerli, yalnızca şeridin
  özet satırı kaydı.
- KAMPANYA DURUMU (tek tablo): 14 truthiness sapması (özel üreteçler) +
  156 + 19.397 + 38 marker sapması (üç süpürme dalgası) = 19.605 sapma —
  kayıtların ötesindeki girdilerle bulunan her biri düzeltildi ve kapıyla
  doğrulandı; ek olarak bir belgelenen çözümsüz sınıf (yalnız-surogat
  yerine koyması) ve bir belgelenen kapsam boşluğu (channel-handoff'in
  sıfır taze girdisi). 27/27 pilot: kapı 20/20 + marker süpürmeleri sıfır
  sapma + düz üreteç taze tohumda + (koşulan yerlerde) tam havuz tekrar
  oynatması.
- KAYIT: `evidence/port-line-cp169-20261216.json`. Registry DEĞİŞMEDİ:
  ağırlıklı ölçüm %30,51 (18,0/59), iki küresel bayrak false.
- Kapılar: pytest 1918 passed / 20 skipped; guard --check exit 0;
  --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP170 — DERİN YER DEĞİŞTİRME SINAMASI: 27/27 pilot temiz (2.154.612 karşılaştırma)

- SAHİP TALİMATI (CP169 devamı): kapıların ötesinde yeni bir doğrulama
  katmanı eklendi — kayıtlı her vakanın her İÇ İÇE yoluna her marker'ı
  yerleştiren derin probe (/tmp/opencode/verify-round/deep_probe.py).
- YÖNTEM: kayıtlı vaka + her argümanın her iç yolunda marker yerleştirme
  (boş ve birkaç dolu), iki tarafa KOPYA ile çağrı, değer/hata metni/stdout
  karşılaştırması. worker-rs ile doğrulandı, sonra 27 pilotun tamamı
  --max 200000 ile koşuldu: 2.154.612 KARŞILAŞTIRMA, HER crate'de sıfır
  sapma.
- BULUNAN VE DÜZELTENLER (~1.600 sapma, 10 crate): pyo3 sınırlarında
  erken red (worker, tv-tune, record-unified); bytes'ta VAR OLAN Python
  metotları için uydurma AttributeError (record-unified, record-ai-subtitles,
  worker); **-mapping anahtar kelime hatalarının birebir çoğaltımı (tv-tune:
  "got an unexpected keyword argument" / "missing 5 required keyword-only
  arguments" donmu imza sırasıyla); dict üzerinde slice anahtarının
  KeyError'u (remote-gpu: KeyError: slice(None, 17, None)); dict.update'un
  uzunluk ValueError'u (remote-mobile); hash'lenemeyen olay tipinin
  varsayılana düşmesi (speakers-sound); tip başına concat reddi
  (record-unified); regex'in bytes reddi metni (record-formats);
  marker-farkında py_get (tv-tune); marker-şekilli dict'i erken çözen
  pyconv girdi katmanı (remote-hub, lyrics-sync).
- ONARANLAR: koordinatör (worker, record-ai-subtitles, remote-gpu slice
  KeyError, remote-mobile dict-update), GPT-6.2 Astra (record-unified,
  remote-gpu, record-formats), Nemotron 550B (speakers-sound,
  remote-mobile), Step 5 Preview (tv-tune), GLM-5.3 Flash (lyrics-sync,
  remote-hub).
- PROBE'NİN İKİ KENDİ HATASI (yanlış sapma üretti, düzeltildi, belgelendi):
  (1) iki taraf AYNI değiştirilebilir argümanlarla çağrılıyordu — orijinal
  yerinde değiştirince (channel-prefs'in toggle/swap'ı) port çoktan
  değişmiş durumda çalışıyordu; 178 HAYALET sapma. Kopya ile birlikte
  channel-prefs 135.637/135.637 temiz. (2) decoders $float/$path'i ve
  enc şeffaf objeleri kaydedicinin KURALIYLA ({"$repr": sınıf adı,
  "text": str(v)}) karşılaştırmıyordu — lyrics-sync'in 174 sarmalayıcı
  satırı bu konvansiyon boşluğuydu; 26 satır daha orijinalin
  PYTHONHASHSEED bağımlı eşit-zaman sırasıydı (farklı tohumlarla
  kanıtlandı). İki crate bu bulgularla ROSSE çıktı, onarılmadı.
- DOĞRULAMA (koordinatör hepsini tekrar koştu): kapı 20/20 exit 0 ve kayıtlı
  vakaların tamamı eşleşiyor (worker 3628/3628, record-unified 2936/2936,
  speakers-sound 1643/1643, remote-mobile 1841/1841, remote-gpu
  2006/2006, record-formats 2255/2255, tv-tune 3341/3341, lyrics-sync
  1658/1658, remote-hub 2218/2218, record-ai-subtitles 908/908); derin
  probe 200.000 bütçede sıfır sapma; düz üreteç taze tohumda temiz.
- AÇIK SINIRLAR (üçü de dürüstçe yazıldı): channel-handoff'in sıfır taze
  kapsamı; yalnız-surogat str'lerde U+FFFD yerine koyması; tv-tune'un
  üretilmiş pyo3 katmanındaki 17 argüman bağlama reddi (çoğul/tekil,
  "-only" yokluğu) — yalnızca doğrudan yanlış aritide çağrılarla
  erişilebilir, onarımı refresh tarafından ezilir ve boyut oranını aşar.
- KAYIT: `evidence/deep-substitution-cp170-20261216.json`. Registry
  DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59), iki küresel bayrak false.
- Kapılar: pytest 1918 passed / 20 skipped; guard --check exit 0;
  --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP171 — ONARIM SONRASI KAPANIŞ KAPILARI: 27/27 pilot 20/20, 49.629 kayıtlı vaka (tekrar)

- SAHİP TALİMATI (CP170 devamı): derin probe dalgası commit'lendikten sonra dört
  paralel şerit 27 pilotun KAPISINI tekrar koştu — onarımların hiçbir
  kaydı oynatmamış olduğunu kanıtlamak için.
- SONUÇ: HER crate exit 0, tam 20 pass, FAIL yok; her kayıtlı vaka
  bayt-birebir eşleşiyor. Şeritlerin kayıtlı vaka sayıları 49.629'a
  toplandı — port haritasındaki toplamla BİREBİR, yani hiçbir kayıt
  oynamamış.
- ŞERİT TABLOSU: GLM-5.3 (channel-handoff 90/90, channel-prefs 3328/3328,
  dab-radio 1126/1126, fm-rds 2920/2920, lyrics-sync 1658/1658,
  model-market 3280/3280, npu-backend 1874/1874 = 14.276); Step 5
  (queue-integrity 499/499, radio-buffer 1709/1709, radio-capture
  1722/1722, radio-rf-lab 3468/3468, record-ai-subtitles 908/908,
  record-formats 2255/2255, record-unified 2936/2936 = 13.497);
  Nemotron 550B (remote-gpu 2006/2006, remote-hub 2218/2218,
  remote-mobile 1841/1841, singing 341/341, speakers-sound 1643/1643,
  translation-market 2277/2277, tv-epg 351/351 = 10.677); GPT-6.2 Astra
  (tv-scan 1591/1591, tv-teletext 1333/1333, tv-timeshift 722/722,
  tv-tune 3341/3341, tv-web-tv 564/564, worker 3628/3628 = 11.179).
- HAT DURUMU (tam): 27/27 kapı 20/20 (CP169 ve şimdi CP171, onarımlardan
  sonra); kapılar + düz süpürmeler + düz fuzz + tam havuz tekrar
  oynatmaları + 2.154.612 karşılaştırmalık derin probe — hepsi temiz.
- ÖZET BELGESİ: `docs/portable-next/PILOT-LINE-SUMMARY.md` yazıldı
  (sahip için konsolide kayıt): hattın ne olduğu (27 Rust pilotu, KURULABİLİR
  release DEĞİL), yedi doğrulama katmanı ve durumları, kampanyanın bulup
  düzelttiği (~21.000 sapma, dört dalga), yanlış sapma üreten iki probe
  hatası ve ross çıkan iki crate, doğrulanMAYAN dört sınır (tam çalışma
  zamanı paritesi/HOLD, channel-handoff'in sıfır taze kapsamı,
  yalnız-surogat yerine koyması, tv-tune'un 17 pyo3 bağlama reddi),
  değişmeyen registry konumu (%30,51) ve kanıtların yeri.
- KAYIT: `evidence/post-repair-gates-cp171-20261216.json`. Registry
  DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59), iki küresel bayrak false.
- Kapılar: pytest 1918 passed / 20 skipped; guard --check exit 0;
  --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP172 — SON KAPSAM BOŞLUĞU KAPANDI: channel-handoff artık taze girdiyle doğrulanıyor

- SAHİP TALİMATI (CP171 devamı): pilot hattının son açık sınırı —
  channel-handoff-rs'nin SIFIR taze-girdi kapsamı — elle yazılmış bir
  girdi üreteciyle kapatıldı (kayıttan türetmek yerine EL İLE tasarlamak).
- NEDEN BOŞTU: iki ihracatı tiplesiz; kayıttan türetilen her üreteç
  (yerleşik ve özel) yalnızca kaydın kendi 90 vakalık kanonik tip
  corpusunu üretiyordu — kayıtlı kanıt vardı, TAZE kanıt yoktu.
- ÇÖZÜM (/tmp/opencode/gen_ch_hand.py): owner_marker_filename için GERÇEK
  socket yolu yazımları — mutlak/bağıl dizinler, özel
  tihulu-dvb-<PID>.sock adı sınır PID'lerle (0, 1, 65535, 65536,
  4294967295, 4294967296, aşırı uzun, baştaki sıfır, boş), yabancı ve
  harf-varyantlı adlar, path.name'i boşaltan son ayırıcılar, gömülü NUL
  baytı, unicode adlar, çok derin yollar; parse_tune_marker için GERÇEK
  üç-integer yükleri — donmu sınırlar (epoch < 1, service/multiplex >
  65535, sıfır-servis-ile-sıfır-olmayan-mux reddi, Idle/Stop 0 0 biçimi),
  boşluk/satır sonu varyantları, tam genişlik rakamlar, çok büyük ve
  negatif tamsayılar, yanlış aritiler ve str olmayan ham değerler.
- SONUÇ: dört tohum (6001-6004) x 200 vaka = 800 TAZE KARŞILAŞTIRMA,
  hepsi bayt-birebir, sıfır sapma, kept=0 (hiçbir kayda bir şey eklenmedi).
- HAT DURUMU: 27/27 pilotun artık TAZE GİRDİ kanıtı var — kapı 20/20
  (49.629 kayıtlı vaka) + kap süpürmeleri + 2.154.612 karşılaştırmalık
  derin probe + bu elle-yazılmış kapsam. Açık sınırlar ikiye indi:
  yalnız-surogat yerine koyması ve tv-tune'un 17 pyo3 bağlama reddi.
- ÖZET BELGESİ güncellendi: `docs/portable-next/PILOT-LINE-SUMMARY.md`
  sınır bölümü kapatmayı kaydediyor.
- KAYIT: `evidence/channel-handoff-coverage-cp172-20261216.json`.
  Registry DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59).
- Kapılar: pytest 1918 passed / 20 skipped; guard --check exit 0;
  --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP173 — SON SAPMA SINIFI KAPANDI: tv-tune'un 17+2 argüman bağlama reddi

- SAHİP TALİMATI (CP172 devamı): pilot hattının bilinen SON sapma sınıfı —
  tv-tune-rs'nin üretilmiş pyo3 katmanındaki argüman bağlama reddi — ölçüldü
  ve iki geçişte kapatıldı.
- AİLE (17): "takes 1 positional ARGUMENTS" (Python tekil yazıyor; on
  fonksiyon), "missing N required keyword ARGUMENTS" (Python
  "keyword-ONLY arguments"; marker_read_allowed, beş prob), pyo3'nun
  "takes no arguments"/"takes no keyword arguments" (Python "takes 0
  positional arguments but N were given"/"got an unexpected keyword
  argument"; targeted_transonders, iki prob). Hepsi yalnızca doğrudan
  yanlış aritide/anahtarla çağrılarla erişilebilir — kapılar, kayıtlar ve
  üretilen girdiler asla ulaşamıyor.
- GEÇİŞ 1 (GPT-6.2 Astra): on iki etkilenen pyfunction, crate'teki elle
  yazılmış bind_args kalıbına çevrildi (üç fonksiyon zaten kullanıyordu);
  boyut kontrolü 1114 satır/703 Python satırı (1.6x) ile GEÇTİ — geri almaya
  gerek kalmadı.
- GEÇİŞ 2 (koordinatör): genişletilmiş prob (ihraç başına SEKİZ çağrı
  biçimi) ikisi daha derin vaka buldu — ikisi de Python'ın GERÇEK
  önceliğinden: (1) yorumlayıcı anahtar kelimeleri ÖNCE bağlar ve herhangi
  bir konumsal kapasite mesajından ÖNCE bilinmeyen adı/çoklu değeri bildirir;
  (2) keyword-only argümanlar da verildiğinde kapasite mesajı parantezli
  kuyruk taşır — "takes 0 positional arguments but 1 positional argument
  (and 1 keyword-only argument) were given" — ve konumsal bir argüman ASLA
  keyword-only slot'una düşmez. bind_args Python'ın sırasına yeniden
  yazıldı.
- DOĞRULAMA (koordinatör): sekiz-biçim bağlama probu 25 ihraç üzerinde SIFIR
  sapma; kapı 20/20 exit 0 (boyut 1.6x, behavior 3341/3341); derin probe
  159.977/159.977 sıfır sapma; düz üreteç 5101 tohumunda 1550/1550.
- HAT DURUMU: pilot hattının BİLİNEN her sapma sınıfı kapandı — 27/27 kapı
  20/20 (49.629 kayıtlı vaka, onarımlardan önce ve sonra), kap süpürmeleri,
  2.154.612 karşılaştırmalık derin probe, düz fuzz, channel-handoff'in 800
  elle-yazılmı taze vakası ve şimdi argüman bağlama yazımları. Kalan tek
  belgelenen sınır: yalnız-surogat str'lerde U+FFFD yerine koyması (Rust
  String taşıyamıyor).
- ÖZET BELGESİ güncellenmeli: sınır listesinden tv-tune'un 17 reddi
  çıkarıldı (bir sonraki commit).
- KAYIT: `evidence/binding-refusals-cp173-20261216.json`. Registry
  DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59), iki küresel bayrak false.
- Kapılar: pytest 1918 passed / 20 skipped; guard --check exit 0;
  --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP174 — ÖZET BELGESİ GÜNCELLENDİ: açık teknik sınır BİR (yalnız-surogat)

- SAHİP TALİMATI (CP173 devamı): CP173'te tv-tune'un argüman bağlama reddi
  kapandığı için sahip özetindeki sınır listesi güncellendi.
- GÜNCEL DURUM: 27/27 pilotun BİLİNEN her sapma sınıfı kapalı — kapı 20/20
  (49.629 kayıtlı vaka; onarımlardan önce ve sonra), kap süpürmeleri,
  2.154.612 karşılaştırmalık derin probe, düz fuzz, channel-handoff'in 800
  elle-yazılmı taze vakası ve argüman bağlama yazımları (sekiz-biçim probu).
- AÇIK TEKNİN SINIR TEK: yalnız-surogat str'lerde U+FFFD yerine koyması
  (Rust String taşıyamıyor; kayıtlı vaka, yerleşik üreteç ve zorunlu
  süpürmelerle erişilemez, yalnızca ad-hoc prob ulaşır). Politika sınırı
  ayrı: tam çalışma zamanı paritesi/HOLD.
- ÖZET: `docs/portable-next/PILOT-LINE-SUMMARY.md` — doğrulama katmanları
  tablosuna argüman bağlama satırı eklendi; sınır listesinde tv-tune ve
  channel-handoff kapatıldı olarak işaretlendi.
- Registry DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59), iki küresel bayrak
  false. Kapılar: pytest 1918 passed / 20 skipped; guard --check exit 0;
  --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP175 — YALNIZ-SUROGAT SINIRI ÖLÇÜLDÜ: 17/27 crate; hattek açık teknik sınır bu

- SAHİP TALİMATI (CP174 devamı): bilinen son sapma sınıfı kapandıktan sonra
  kampanya, son belgelenen sınırı — yalniz-surogat yerine koyması — not
  olarak bırakmak yerine ÖLÇTÜ.
- YÖNTEM: derin probe'nin sürat varyanti (/tmp/opencode/verify-round/
  sur_probe.py — her kayıtlı vakanın her iç yoluna yalniz-surogat marker'ı)
  27 pilotun tamaminda --max 60000 ile koşuldu.
- ÖLÇÜM: 27'den 17 crate'si sapıyor (her biri 200 satır sınırinda — alt
  sınır): dab-radio, lyrics-sync, npu-backend, radio-buffer, radio-capture,
  record-ai-subtitles, record-formats, record-unified, remote-gpu,
  remote-mobile, tv-epg, tv-scan, tv-teletext, tv-timeshift, tv-tune,
  tv-web-tv, worker. On crate TEMİZ: channel-handoff, channel-prefs, fm-rds,
  model-market, queue-integrity, radio-rf-lab, remote-hub, singing,
  speakers-sound, translation-market.
- KARAKTER: iki davranış, tek mimari neden (Rust String yalniz-surogat
  taşıyamaz): (a) port U+FFFD koyup devam eder — ÇIKTI farklı olur
  (dab-radio clean_text '\ud800' yerine '\ufffd'; tv-tune scan_source_list;
  record-formats argv); (b) portun str yardımcıları marker'ı farklı mesaj
  veya hata türüyle reddeder (npu-backend UnicodeEncodeError; record-unified
  "expected string or bytes-like object"; worker/radio-buffer subscript ve
  operand mesajları).
- ERİŞİLEBİLİRLİK: bu girdiler hattın koştuğu HIÇBİR doğrulama katmanıyla
  üretilemez — 49.629 kayıtlı vakanın hiçbirinde yok; yerleşik üreteç
  üretemez; kap süpürmeleri ve derin probe onları kasten dışlıyor; yalnızca
  sürat probu ulaşır. Üretimde pilotlar hiçbir yerde AÇIK değil.
- NEDEN ŞİMDİ ONARILMADI: sadik gösterim, her crate'nin pyconv ve str
  yardımcıları boyunca kod noktası koruyan bir dizgi türü ister (surogatlı
  str'yi codepoints marker'i olarak taşı, her karşılaştırma ve biçimde
  koru, geri ver) — 17 crate'de büyük bir mimari değişiklik, bu yüzeyin
  hiçbir çağrganının üretemediği bir girdi sınıfı için. Sınır ÖLÇÜLÜP
  karakterize edilerek belgelendi; istenirse ayrı bir kampanya.
- ÖZET BELGESİ güncellendi: sınir 3 artık ölçülmüş sayıları taşıyor ve
  hattek açık teknik sınır olarak yazılı.
- KAYIT: `evidence/surrogate-boundary-cp175-20261216.json`. Registry
  DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59), iki küresel bayrak false.
- Kapılar: pytest 1918 passed / 20 skipped; guard --check exit 0;
  --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP176 — SET-İÇİ PROBE: sıfır sapma; bu mimariyle erişilen her açı tükendi

- SAHİP TALİMATI (CP175 devamı): son sınır ölçüldükten sonra, derin probe'nin
  KARARLI olarak atladığı tek açı — set değerli argümanların İÇİNE marker
  yerleştirme (küme elemanlarının kararlı yolu yok) — kontrol edildi.
- YÖNTEM: kayıtlı vakaların set taşıyanlarında (49.626 vakanın tamamında
  yalnızca 34 set marker'ı geçiyor) elemanlara ve iç yollara marker
  yerleştirme, iki tarafa kopya ile çağrı, karşılaştırma. Python'da hiç
  var olamayacak (hash'lenemez) değişimler geçersiz sayılıp atlandı.
- SONUÇ: SIFIR sapma — 27 pilotun tamaminda. Bu, derin probe'nun atladığı
  son yer değiştirme açısını kapattı.
- HAT DURUMU (tam): 27/27 kapı 20/20 (49.629 kayıtlı vaka; onarımlardan önce
  ve sonra), kap süpürmeleri, 2.154.612 karşılaştırmalık derin probe, düz
  üreteç taze tohumda, channel-handoff'in 800 elle-yazılmı taze vakası,
  argüman bağlama yazımları ve şimdi set-içi marker'lar — hepsi temiz.
  Tek açık teknik sınır: ölçülmüş yalniz-surogat yerine koyması (CP175).
- KAYIT: `evidence/set-interior-probe-cp176-20261216.json`. Registry
  DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59), iki küresel bayrak false.
- Kapılar: pytest 1918 passed / 20 skipped; guard --check exit 0;
  --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP177 — SON TEKNİK SINIR KAPANDI: yalnız-surogat str'lerde tam uyum (17 crate onarıldı)

- SAHİP TALİMATI ("hepsini sirayla otomize yap") devamı: CP175'te ÖLÇÜLEN
  son açık teknik sınır — yalniz-surogat yerine koyması — tüm hatta
  onarıldı ve tam ölçekte doğrulandı.
- SINIR (CP175 ölçümü): Python'da yalniz-surogat taşıyan bir str, porta
  kaydedicinin marker'ları ({"$utf16": ...}/{"$codepoints": ...}) olarak
  geçer; Rust String bunu taşıyamaz. 27 crate'nin 17'si bu girdilerde
  sapıyordu (U+FFFD koyma, karakteri düşürme, Python'ın hiç söylemediği
  hata mesajı, farklı dala girme). Hiçbir kayıtlı vaka bu değerleri
  içermiyor; yerleşik üreteç üretemiyor; süpürmeler dışlıyor — yalnızca
  surogat probu ulaşıyor.
- ONARIM (crate başına aynı desen): str predikati marker'ları kabul eder
  (py_iter bir str marker'ını TEK KARAKTERLİ str değerleri olarak üretir,
  surogat karakterler marker olarak); tüm str operasyonları (eşitlik/sıra,
  len, strip, dilim, split, concat, repeat, startswith, fnmatch, dict(),
  int()/float() reddi) KOD NOKTASI üzerinde çalışır; değer sonuçları
  marker'ı taşır (str_value/str_replace/concat_suffix Value döndürür);
  mesaj yollarında İKİ yazım vardır — key_error'ın literal_eval ile okuduğu
  düz \uXXXX repr kaçışı ve lib.rs sınırının gerçek karaktere çevirdiği
  \u{XXXX} sentineli.
- SINIR MAKİNESİNİN ÜÇ DÜZELTMESİ (dürüst): dedektör 8 baytlık pencereyle
  (\u{XXXX}) eşleşmeli; fallback YALNIZCA iki kaçış karakterini itmeli
  (tüm ön eki iki kez itmek mesajı katladı); ayrıştırma sentinel nerede
  durursa dursun tam dört hex + '}' okumali (geri kalanın sonuna
  strip_suffix yapmak sonda karakter varken sentineli gizliyor).
- KİMLER YAPTI: GLM-5.3 Flash (dab-radio, lyrics-sync, radio-buffer,
  radio-capture), Step 5 Preview (record-formats, record-unified,
  remote-gpu, remote-mobile), GPT-6.2 Astra (npu-backend,
  record-ai-subtitles, tv-tune, tv-web-tv, worker), koordinatör (tv-epg,
  tv-scan, tv-timeshift, tv-teletext + prob tasarımı + tüm yeniden
  doğrulama). On crate zaten doğruydu, dokunulmadı.
- DOĞRULAMA (tam ölçek, koordinatör): surogat yer değiştirme probu 27/27
  crate'de SIFIR sapma — TOPLAM 1.050.562 KARŞILAŞTIRMA; derin probe
  27/27 temiz; kapanış kapı süpürmesi 27/27 exit 0, 20 pass, FAIL yok,
  49.629 kayıtlı vakanın tamamı eşleşiyor (port haritasıyla aynı toplam).
- ARAÇ NOTU: birçok birim için yerleşik üreteç vaka üretmiyor; surogat
  şeritleri kayıtlı vakalardan türetilen üreteçle doğruladı — her koşuda
  kept: 0, hiçbir kayda bir şey eklenmedi.
- HAT DURUMU: ölçülebilen HER teknik sınır kapandı — kapılar (49.629 kayıtlı
  vaka, onarımlardan önce ve sonra), kap süpürmeleri, 2.154.612
  karşılaştırmalık derin probe, düz fuzz, channel-handoff'in 800
  elle-yazılmı taze vakası, argüman bağlama yazımları ve şimdi surogat
  girdileri. Tek açık sınir POLİTİKA sınırı: pilotlar hiçbir yerde AÇIK
  değil; tam çalışma zamanı paritesi, herkese açık sürüm, kurulum, merge
  ve platform kabulü HOLD.
- ÖZET BELGESİ güncellendi: `docs/portable-next/PILOT-LINE-SUMMARY.md`
  sınir bölümü kapanışı kaydediyor.
- KAYIT: `evidence/surrogate-fidelity-cp177-20261217.json`. Registry
  DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59), iki küresel bayrak false.
- Kapılar: pytest 1918 passed / 20 skipped; guard --check exit 0;
  --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP178 — DONANIM FİXTURE KAMPANYASI: hazır, test edilmiş, DENENDİ — negatif bulgu (burada DVB-T sinyali yok)

- SAHİP ONAYI ("onay", 2026-12-17): registry'de hareket edebilecek tek iki
  satır tv.epg ve tv.timeshift (ikisi de MISSING, baseline DOC_ONLY;
  adaylar yeşil: tv-epg-rs 351/351, tv-timeshift-rs 722/722); ikisi de
  gerçek EIT/kayıt kanıtı istiyor. Kampanya hazırlandı ve tamamen denendi.
- ARAÇLAR (hazır ve test edilmiş): DVBv5 tarama dosyası üreteci (UHF
  474-858 MHz, 8 MHz) ve EIT çıkarıcı (PID 0x0012, EN 300 468: olay id,
  MJD+BCD başlangıç, süre, running status, içerik tanımlayıcısının tür
  nibble'ları) — SENTETİK bir transport akışında uçtan uca doğrulandı
  (olay 1001, tür nibble'ı 6 tam çözüldü). Çıkarıcı yalnızca yapıyı
  verir (id, zaman, tür kodu), yani fixture registry kurallarına uygun
  kalır.
- DENEME (onaylı): adapter0 = Realtek RTL2832 (DVB-T): UHF bandının
  tamamı (474-626 MHz 20 kanal + 634-858 MHz 29 kanal, QPSK/8K) — HİÇBİR
  frekansta servis kilidi yok. adapter1 = Silicon Labs Si2168: sekiz
  frekansta gürültü tabanı (-62 dBm), servis kilidi yok.
- NEGATİF BULGU: bu konumda DVB-T sinyali YOK — menzilde mux yok veya
  tuner'lara anten bağlı değil. Kampanyanın kalan adımları (EIT çıkarma,
  aday-pilot karşılaştırması, timeshift ölçümleri, fixture ve registry
  teklifi) hazır; eksik olan yalnızca kilitli sinyal.
- GEREKEN: menzildeki bir DVB-T muxine (veya anten takılı bir konuma)
  taşınmak. Sonraki yol hazır: dvbv5-scan ile mux kilidi ve
  channels.conf, dvbv5-zap -o ile beş dakikalık EIT'li TS kaydı,
  epg_extract.py ile gerçek olaylar, gerçek tür nibble'ları üzerinde
  aday+pilot bayt-birebir kıyas, on dakikalık kayıt ile timeshift
  parametreleri, ardından fixture + kanıt + CP133 kuralıyla registry
  teklifi.
- KONUM: satırlar MISSING kalır, ağırlıklı ölçüm %30,51 (18,0/59).
  Negatif bir yakalama denemesi bu satırlar için KANIT DEĞİLDİR ve
  öyle kaydedilmedi.
- KAYIT: `evidence/hardware-capture-cp178-20261217.json`. Registry
  DEĞİŞMEDİ: ağırlıklı ölçüm %30,51 (18,0/59), iki küresel bayrak false.
- Kapılar: pytest 1918 passed / 20 skipped; guard --check exit 0;
  --require-ready exit 3 (HOLD değişmedi).
- Kurulum/merge/release HOLD; kurulu uygulama ve sahip verisi değişmedi.

## CP179 — EXTENDED TUNER RECONNAISSANCE: 122 frekans denenmiş, 0 kilit (antene fiziksel göz gerekli)

- SAHİP TALİMATI ("antenleri kontrol etsene bağlı olmalılar"): CP178'den
  sonra taramalar iki tuner'da genişletildi. Sonuç: Si2168, geniş bantlı RF
  alıyor (-53/-55 dBm — anten BAĞLI), ama hiçbir DVB-T/T2 mux kilidi yok.
- DENENENLER: RTL2832'de QPSK 8MHz (49), QAM64 8MHz (49), QAM64 7MHz (6)
  frekans; Si2168'de DVBT QPSK (8) ve DVBT2 (10) frekans — TOPLAM 122
  frekans, 0 servis.
- ÇIKARIM: anten bağlı ve RF alıyor; ya bölgede DVB-T/T2 yayını yok, ya
  mux denenmeyen parametrelerde, ya da anten başka vericiye dönük. Bunlar
  fiziksel göz/ayar gerektirir — otomasyon burada bitiyor.
- HAZIR OLAN: kilid an çözülürse kampanya tek akşamda biter (tarama →
  EIT'li TS kaydı → epg_extract → aday/pilot kıyası → fixture + registry
  teklifi); araçlar test edilmiş durumda (CP178).
- KONUM: satırlar MISSING, ölçüm %30,51 (18,0/59) değişmedi. Kapılar:
  pytest 1918 passed / 20 skipped; guard --check exit 0; --require-ready
  exit 3 (HOLD değişmedi). Kurulum/merge/release HOLD.

## CP180 — KAFFEINE'NİN TARAMA TABLOSUNDA TR BÖLÜMÜ YOK: bölgesel DVB-T kapsaması olmadığı doğrulandı

- SAHİP TALİMATI ("antenleri kontrol etsene bağlı olmalılar") devamı:
  RF spektrum profili ile anten test edildi — ANTEN BAĞLI ve RF alıyor
  (742-858 MHz'de LTE bant 20 girişimi dahil güçlü pikler); ama demodülatör
  üç güçlü kanalda (762/794/538 MHz) kilitlemedi.
- KÖK NEDEN İHTİMALİ doğrulandı: kurulu Kaffeine'in scanfile.dvb'sinde
  1079 dvb-t bölümü var ve **tr- (Türkiye) bölümü YOK** — ülkede ulusal
  DVB-T yayını yok (analog kapatıldı, DVB-T ulusal olarak başlatılmadı).
- SONUÇ: tv.epg/tv.timeshift satırlarının istediği "gerçek EIT/kayıt
  kanıtı" bu konumda YAPILAMAZ — fiziksel önkoşul karşılanamıyor.
  Kampanyanın araçları ve yöntemi hazır; DVB-T kapsaması olan bir konum
  (veya uydu/alternatif kaynak) gerekir. Bu, satırların kalıcı nedeni
  olarak registry'de dürüstçe belgelenmelidir (sahip kararıyla).
- Konum ve ölçüm değişmedi: satırlar MISSING, ölçüm %30,51 (18,0/59).
  Kapılar: pytest 1918 passed / 20 skipped; guard --check exit 0;
  --require-ready exit 3 (HOLD değişmedi). Kurulum/merge/release HOLD.
