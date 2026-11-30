# Loopback development host

Status: development bridge, **not a packaged desktop application**. Python 3
standard library only. Serves the UI and forwards a restricted command set to
one owned Rust process. No ASR, models, uploads, telemetry or production settings.

From the repository root:

```sh
cargo build --offline --locked --manifest-path portable/bridge/Cargo.toml
python3 portable/host/server.py --bridge portable/bridge/target/debug/tihulu-playback-bridge
```

Optional explicit media (development only, no uploads):

```sh
python3 portable/host/server.py --bridge ... --media /explicit/regular/file.wav
```

## Optional real translation wiring (default disabled)

All four arguments are required if any is supplied (no defaults, no
auto-discovery), validated before the socket binds:

```
--translation-python INTERPRETER --translation-package-dir /explicit/dir \
    --translation-source en --translation-target de
```

* `translation.py` owns a separate controller thread and ONE
  `TranslationSupervisor` (one owned worker); at most one in-flight plus one
  coalesced pending batch, bounded to 64 cues and the 64 KiB wire cap.
* Host-assigned stable per-identity decimal `cue_id`s from a bounded u64
  counter (overflow fails closed as `queue_full`), deduplicated by
  interval/text within the identity with a purged 64-horizon map.
* Every newly published ASR batch - including normal prefetch windows with
  no ACK - is eligible; a fresh four-field Rust identity is checked before
  submit AND before publication, so stale work never publishes.
* No Rust hold/ACK/pause/resume intent is ever sent; no audio is decoded.
* `POST /api/analysis` gains only `translation_start` / `translation_stop`
  under the existing gates (never `/api/command`). Translation Start
  requires enabled ASR on configured media; ASR Start never enables
  translation; ASR Stop/error/source drift cancels owned translation work
  and clears it; a translation error clears ONLY translation.
* The `translation` snapshot key is optional (compatibility with earlier
  hosts): a configured host always reports the full object
  (`{configured,enabled,status,error,source,target,identity,cues}`), an
  unconfigured host omits it.
* Composition: `attach_translation` starts the translation thread whether the
  analysis loop is already running (the shipped `server.py:main` order is
  start-then-attach) or not; starting is idempotent and spawns nothing, so
  no translation child or Argos import exists before an explicit Start.
* Teardown order: the analysis controller stops the translation controller
  (and its owned worker) FIRST, outside the analysis condition lock.

Correctness guarantees added after integration review:

* an **activation serial** is captured with every submitted batch and bumped
  by start/stop/invalidate, so an in-flight batch from a superseded
  activation (including a same-identity Stop/Start race) can never publish;
* publication requires `batch identity == response identity == fresh Rust
  identity == stored identity` AND the current activation AND enabled;
* a session change cancels the owned worker **promptly and outside every
  lock** (the supervisor's cancel never blocks), so a seek does not wait out
  an inference deadline;
* published cues are **merged** and expired by the ACTUAL Rust playhead
  (an explicit position provider), never replaced by a future prefetch
  batch, and the cue-id horizon is expired by playhead - an unexpired
  overflow fails closed as `queue_full` instead of being silently evicted;
* a cue already queued, in flight or published is never re-translated;
* shutdown cancels the owned worker FIRST, then joins bounded, and only
  drops the thread reference once it is provably dead;
* `identity_unavailable` fails closed (no infinite background retries) and
  `stale_response` recovers only through an explicit new-session fanout.

See `docs/portable-next/TRANSLATION-HOST-CONTRACT.md`. Implementation:
`translation_controller.py` (the name deliberately differs from the
`portable/translation` package: a host file called `translation.py` would
shadow the package whenever `portable/host` precedes `portable/` on
`sys.path`, which is exactly what the shipped runner and the host CLI do);
tests: `test_translation.py` (actual HTTP + real Rust +
stdio fixture workers injected through the documented
`translation.supervisor.build_worker_command` patch factory).

## Optional real analysis wiring (default disabled)

An optional ASR backend can be configured with explicit existing local assets
only. Nothing is scanned, downloaded, loaded or echoed over HTTP, and analysis
is disabled unless the flags below are given:

```sh
python3 portable/host/server.py --bridge ... \
    --media /explicit/regular/file.wav \
    --analysis-model /explicit/existing/local/model-dir \
    [--analysis-python INTERPRETER] [--analysis-device cpu] \
    [--analysis-ffmpeg /explicit/local/ffmpeg]
```

* `--analysis-backend faster-whisper|whisper-cpp` selects the backend. The
  native backend requires a model **file** and `--analysis-whisper-cli`
  (an explicit local executable) instead of a model directory. Native execution
  is CPU-only; requesting CUDA is rejected rather than silently switched.
  No backend is chosen automatically and no runtime/model is downloaded.
* Configuration is validated before any process is spawned; rejection exits 2
  with a short code and never prints a path or model name.
* A worker starts only on an authenticated same-origin Start action:

  ```
  GET  /api/analysis                     (X-Tihulu-Client: 1)
  POST /api/analysis  {"command":"start"} | {"command":"stop"}
  ```

  Same-origin custom header, JSON content type and exact Origin rules as
  `/api/command`; the body is bounded at 256 bytes and accepts exactly one
  `command` key. There is no path, argument, model or backend API.
* The public command table is unchanged: `start_analysis`, `stop_analysis`,
  `apply` and `ack` remain unreachable from `/api/command`. Analysis intents
  travel through a private adapter on the **same** owned Rust process
  (`Bridge.internal`), so one Rust state gates playback, arming, and ACK.
* `portable/host/analysis.py` runs the bounded controller: one owned worker
  process, one outstanding request, identity captured **after** arming,
  fresh-state checks before any publication or ACK, and no elapsed-time
  release. Worker failure, Stop AI and shutdown release only an
  analysis-owned pause; a user pause always survives.
* The hold is armed **once per generation**: at Start, when the analyzed
  coverage actually underruns the Rust clock, or after a seek/reopen/Apply
  supersedes it. After that first satisfaction the controller keeps the
  **same identity and generation** for normal adjacent windows: it requests
  from a coverage cursor, reuses the loaded worker, merges cues into the
  bounded 64-cue list, purges cues the clock already passed and keeps future
  cues until they are due. Prefetch never re-arms and never ACKs while it
  holds no pause, so a future window cannot release, pause or revive anything.
* Prefetch is bounded at two windows past the Rust clock, so a paused or
  frozen file is never analyzed to its end. Coverage is the union of the
  windows the worker really decoded (its actual reported bounds), not the
  requested window length, so a short or EOF decode reports the truth; EOF
  stops further decoding while keeping the state and already-delivered cues. A seek backwards (or any discontinuity) after EOF
  supersedes that state: a NEW generation is armed and the worker is asked
  again from the new clock, and a manual pause is never undone by it.
* The only accepted worker retry is the private, validated
  `native_context_required` hint (an optional `retry_window_ms` attribute on
  the session error, owned by the session agent): a strict int strictly
  larger than the current window and at most 20000 ms, at the **same**
  position and identity, capped at two retries per position and never ending
  past the prefetch horizon. Anything else fails explicitly
  (`bad_retry_window`, `retry_exhausted`, `retry_out_of_bounds`). The loaded
  worker and the current hold are preserved; only actual decoded coverage is
  published or ACKed, and the budget resets on success or identity reset.
  Every retry decision reads a **fresh** Rust state: a bridge failure fails
  the session closed (never a retry authorized from a retained clock), and a
  superseded identity (seek/open/stop during recovery) drops the old work and
  reconciles for the new source instead of issuing another request under the
  old identity. Every retry test runs through the real stdio protocol, the
  real session Supervisor and the real Rust bridge: no `patch.object` on the
  shipped implementation remains, and there are no skips.

## Identity guard (exact four fields, one recorded exemption)

Staleness is judged on the **full** `media`/`epoch`/`revision`/`generation`
tuple, everywhere: before publication, before any ACK, and inside retry
decisions. A generation-only difference is a superseding session, never an
owned release — accepting it would let an arbitrary external `start_analysis`
publish and release someone else's work.

The single exemption is narrow and explicitly recorded. `stop_analysis` (Stop
AI, EOF completion) advances the Rust generation counter as a side effect, so
`_finish_at_eof` re-reads a fresh state after its own stop succeeds and adopts
**only** that exact identity, and only when `media`/`epoch`/`revision` still
match what was armed and the generation strictly advanced. The exemption is
cleared on Start, arm, Stop, reconcile, failure and any drift, so a second
generation-only change after EOF reconciles instead of being ignored. When EOF
completion finds the hold already released by an ACK, no `stop_analysis` is
sent at all and the identity is simply unchanged.

Test-only scheduling (production unchanged): the host test modules run their
server loops with an explicit short `poll_interval`, and the server thread
join is registered as the first cleanup so `shutdown()` actually precedes
`join()`. A reversed order made every test wait out its full join timeout
(~2 s each), which is what pushed the suite past the 120 s stage limit.

Real Faster-Whisper inference on an owner-selected model remains a separate
owner-authorized gate (HOLD): no model was selected here and nothing in this
repository performs inference. The host tests inject a clearly stubbed
TEST-ONLY fixture worker through `unittest.mock.patch` on
`analysis.build_worker_command`; the production CLI has no stub flag.

Only one explicitly selected regular file is served, under an opaque
`/media/<token>` handle with the fixed reserved media id
`18446744073709551615`. URLs, stdin, devices and directories are rejected
before opening (short code, no raw path). The descriptor is `/api/media`
(custom header required); video requests are authorized by exact loopback
Host, the unguessable token and origin policy only, never a custom header.
Single byte ranges only (no multipart), 64 KiB bounded streaming from a
retained read-only descriptor; CORP `same-origin` on all media responses; no
CORS. A large full-file stream still occupies the single-threaded host.

On Windows use `python` and the `.exe` executable suffix. Open the printed
`http://127.0.0.1:PORT` address. The host binds only IPv4 loopback, with an
ephemeral port by default. Stop with Ctrl+C; it terminates only its own worker.
It never launches the installed Media Center or imports existing settings.

The browser still decodes selected media locally; filenames and file bytes
are not sent to the host. This stage connects player state to real Rust logic,
not inference. Standalone static hosting remains a browser-only fallback.

## Tests

```sh
python3 -m unittest discover -s portable/host -p 'test_*.py' -v
```

HTTP/security tests use synthetic loopback requests. Worker lifecycle tests use
an owned synthetic Python subprocess; they do not prove the real Rust binary
protocol. End-to-end acceptance with the built Rust binary is a separate gate.

After building the real bridge, tests in `test_rust_integration.py` exercise
the actual HTTP -> host -> Rust -> core path. Set `TIHULU_REQUIRE_BRIDGE=1`
to fail rather than skip if that executable is missing (required in CI).

Optional narrow timing baseline:

```sh
python3 portable/host/measure_bridge.py --bridge portable/bridge/target/debug/tihulu-playback-bridge
```

This measures only owned-process startup and synthetic stdio round trips.
It is not an application startup/seek/ASR benchmark or an old-version comparison.

## Boundary controls and limits

- Exact loopback Host validation; no CORS; custom client header and exact Origin
  required for POST. GET state requires the custom header. No authentication
  guarantee against another process already running as the same OS user.
- Numeric loopback binding bypasses `HTTPServer`'s reverse-DNS lookup; startup
  must not wait for a hostname resolver. Non-loopback bind addresses are rejected.
- Concurrency is bounded: at most 8 clients at a time, a bounded listen
  backlog (16) and no executor queue. A long media stream or a long inference
  never starves the API: requests beyond the bound are refused, not queued.
- Static asset allowlist; no directory listings, arbitrary file paths, uploads,
  external command execution, model management or ASR-enable API.
- HTTP body <=2048 bytes, bridge output <=8192 bytes, serialized requests and
  two-second worker response deadline. Failure permanently closes that worker
  to prevent late-response/request miscorrelation.
- Token strings preserve 64-bit IDs. Numeric commands are range/arity checked.
- Single-request HTTP server deliberately limits concurrency; not production
  hosting. No TLS; do not proxy or expose it beyond loopback.
- No request-body/path logging. This is not a general security certification.
- The executable supplied with `--bridge` is trusted code selected by the
  operator, not an untrusted upload. Do not point it at arbitrary programs.
- The CSP allows inline style changes for live Appearance but forbids remote
  assets, remote connections, embedding and plugins.
