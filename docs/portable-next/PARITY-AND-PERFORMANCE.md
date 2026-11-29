# Portable Next: parity and performance gates

This is a migration ledger, not a completed-feature claim. v0.2.4 remains the
usable owner-accepted application while the new components are developed.

| Capability | Preserved implementation | Portable Next gate |
|---|---|---|
| Local video/audio playback | Existing libVLC/Kaffeine player | New desktop media adapter, codec matrix, transport/seek tests |
| Analysis pause / media-clock captions | Existing native + Python implementation | Pure Rust contracts, then adapter integration and real-model GUI tests |
| Manual pause and cancellation | Existing accepted implementation | Explicit user intent vs owned hold; late results after stop/seek rejected |
| Live Appearance | Existing caption window | Separate cosmetic state; no implicit processing Apply |
| Whisper/translation | Optional installed local runtimes | Asynchronous adapter, explicit backend selection, resource/error tests; no automatic downloads |
| SRT/lyrics/karaoke/speakers | Existing Python/file tools | Explicit feature-by-feature preservation and portable data/API tests |
| DVB-T2 / Teletext | Existing Linux tuner/backend | Linux adapter first; Windows/macOS support NOT assumed |
| FM/DAB+ | Existing optional receiver services | Optional platform adapters and physical acceptance; NOT inferred from Rust builds |
| Recording / timeshift | Existing implementation/settings | Dedicated adapter/data-loss tests; no owner recording used for development |
| Settings / model paths | Existing owner-managed settings | Migration/export proposal only; never silently import or modify |
| Desktop UI | Existing working application | Prototype first; shell/native video integration and accessibility checks remain |
| Windows / Apple Silicon application | No acceptance established | Native platform CI and later signed-package/runtime tests, separately |

## Measurement principles

- Port hot logic only when behavior is independently specified. Do not preserve
  known unsafe timing behavior merely to match old code structure.
- A Rust-library microbenchmark does not measure desktop startup, media decoder
  cost, model loading, GPU contention or translation quality.
- Record cold vs warm results separately. No universal latency or percentage
  speedup is claimed from an owner's one-machine test.
- Keep scheduling and UI work bounded; show overload explicitly. Do not solve
  latency by unbounded prefetch, silent model changes or replaying old speech.
- Do not load models, enumerate physical tuners, scan all model directories, or
  spawn language-catalog processes just to draw the initial screen.
- Coalesce cosmetic updates, avoid unnecessary render/IPC work, and keep heavy
  operations off the UI thread. Test cancellation at each async boundary.

## CI scope and architecture

`media-portable-next.yml` checks the Rust library and UI contracts, without
models or tuners, on Linux x64, Windows x64 and macOS ARM64.

The `macos-15` ARM64 label was selected from GitHub's hosted-runner reference:
https://docs.github.com/en/actions/reference/runners/github-hosted-runners
(read 2026-11-29). The job also checks the actual Node architecture and prints
the Rust target. A runner label alone is not acceptance evidence.

These jobs do NOT prove native media-codec support, UI runtime behavior on every
platform, desktop packaging, accessibility certification, device parity or
application performance. Results remain UNKNOWN until those jobs run.
