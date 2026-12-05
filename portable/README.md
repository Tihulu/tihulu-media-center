# Portable Next development checkpoint

The owner-accepted v0.2.4 application is preserved separately. This directory
contains a new isolated library/prototype, not a replacement desktop release.

## Components

- `core/`: dependency-free Rust timing, analysis-hold and bounded cue contracts.
- `bridge/`: actual owned Rust process exposing core state through bounded stdio.
- `host/`: Python-standard-library loopback HTTP bridge; no owner media upload.
- `ui/`: browser media prototype with optional local Rust state integration.
- `analysis/`: isolated optional ASR worker; real inference and host wiring
  remain unverified.
- `session/`: bounded worker supervisor and explicit one-window CLI harness;
  actual Rust ACK tests use synthetic worker output, not real inference.

Real inference, native media integration, desktop packaging and application
performance/feature parity are separate unfinished gates. No automatic model
downloads or production-settings migration are provided.

## One-command isolated verification

With Rust/Cargo, Node 22+ and Python 3 already available:

```sh
python3 portable/check.py --lint
```

Use `python` on Windows if needed. The script anchors paths to this checkout,
runs locked/offline Rust tests, checks **each** JavaScript runtime module, runs
UI tests, builds the real Rust binary and requires real host-to-Rust tests.
Missing tools, failed/cancelled Node tests, timeouts or a missing required
binary fail the gate. Emitted resource-leak warnings also fail, even if a
test process exits zero. No dependencies are installed and no models/tuners or
installed applications are started.

Only synthetic subprocess/loopback tests run; short JSON evidence is printed.
These checks do not constitute a real-media/ASR or cross-platform desktop
acceptance certificate.

## Launch

See [`host/README.md`](host/README.md) for optional local bridge hosting and
[`ui/README.md`](ui/README.md) for browser-only mode. Recognition remains
unavailable until an explicitly authorized media/runtime adapter is implemented.
