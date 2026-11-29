# Proposed player/analysis bridge contract

Status: **DESIGN / NOT IMPLEMENTED**. Neither the browser prototype nor the
existing application currently invokes the portable Rust core.

## Ownership

- The native player adapter owns the actual media clock. Analysis responses
  must never supply a replacement player position.
- The Rust controller owns analysis-hold decisions and freshness tokens.
- The analysis adapter owns worker lifetime and cancellation. Cancellation is
  best effort; every result still requires freshness validation.
- The UI owns pending settings and Appearance previews. Processing Apply is an
  explicit command; changing Appearance must not send Apply or restart workers.

## Boundary rules

1. Select/open media explicitly. Do not scan owner directories, auto-import
   production settings, initialize tuners or load models on initial UI render.
2. Identify a session using opaque media identity, position epoch, processing
   revision and analysis generation. Never infer freshness from a file path,
   elapsed time or successful cancellation alone.
3. Treat seeks as discontinuities, not ordinary clock updates. Reject late
   clock events from a replaced player instance before reaching the controller.
4. Before checking ACK coverage, sample the current native player position and
   deliver that position to the controller. Only matching-session coverage
   `[start, end)` containing this position can release an analysis-owned pause.
5. Validate captions at ingress and dequeue, including after service restart
   and same-value Apply. A queue clear alone cannot prevent late stale inserts.
6. Respect user-owned pause. Do not convert an ordinary player pause event
   caused by an analysis command into a new user pause; correlate adapter
   actions and actual player events explicitly.
7. Apply pause/resume requests once, handle native failures visibly and avoid
   command/event feedback loops. A failed pause must not be reported as an
   established analysis hold.
8. Keep UI transport status, inference status and media buffering separate.
   Unsupported/missing backends remain explicit, never simulated progress.
9. Keep messages bounded before deserialization, reject invalid time ranges,
   and check payload limits before allocating large buffers. A queue budget
   does not bound decoder, IPC or inference memory.
10. If a JavaScript/JSON boundary is chosen, serialize `u64` identity counters
    as validated decimal strings; JS numbers cannot represent every `u64`.
    A binary bridge or another representation requires its own schema tests.
11. Stop/reopen/disconnect invalidates outstanding work and releases resources.
    Counter exhaustion must surface as an error, never wrap into a valid old
    identity. Recovery requires an explicitly fresh controller/session.

## Required integration tests

- Real player position versus forged/stale ACK position.
- Seek before, during and after inference; repeated seek and source replacement.
- User pause during analysis, native pause failure and delayed pause events.
- Stop/restart worker, same-file reopen and same-value processing Apply.
- Old captions arriving after queue clear; overload and malformed IPC.
- Appearance edits with pending processing settings.
- Worker crash, unavailable codec, denied media access and desktop teardown.
- Native Linux, Windows and Apple Silicon runtime tests, independently of
  library CI and static prototype tests.

Do not wire the new controller into the owner-accepted installation until an
isolated player adapter passes these gates. Desktop-shell/framework choice,
model runtime packaging and native codec/device availability remain open.
