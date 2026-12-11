# Phase 4: optional real worker connection

Status: implementation target, not completed recognition acceptance.

## Host configuration and access

Keep default hosting media/analysis-disabled. Optional CLI arguments select
existing local assets only: `--media`, `--analysis-model`, `--analysis-python`,
`--analysis-device cpu|cuda`, `--analysis-ffmpeg`. No scans, downloads, owner
settings imports or inference during startup. A worker starts only on an
explicit authenticated same-origin Start action. No model/path HTTP API.

Optional native-runtime extension: `--analysis-backend whisper-cpp` plus an
explicit `--analysis-whisper-cli` selects a local executable and GGML model
file. Default `faster-whisper` still requires its own model directory.
No backend/model fallback is automatic, and neither selection proves inference
acceptance. Native worker options are `--backend` and `--whisper-cli`.

Analysis is available only for the configured media's reserved u64 handle.
Selecting a browser blob invalidates/stops analysis instead of claiming the
backend can read that file.

## Agreed HTTP contract

Use existing Host/Origin/custom-header rules and bounded JSON bodies.

- `GET /api/analysis` requires `X-Tihulu-Client: 1`.
- `POST /api/analysis`, body exactly `{"command":"start"}` or
  `{"command":"stop"}`, requires the custom header, JSON content type and
  exact same Origin. No arbitrary arguments or paths.
- Successful responses:

```json
{
  "ok": true,
  "available": true,
  "enabled": false,
  "status": "idle",
  "error": null,
  "identity": null,
  "coverage": null,
  "cues": [],
  "eof": false,
  "control": null
}
```

`status` is one of `unavailable|idle|analyzing|ready|error`.
`identity` contains decimal-string `media,epoch,revision,generation`.
`coverage` is `{start_ms,end_ms}` in decimal media milliseconds.
`cues` are bounded `{start_ms,end_ms,text}` from the current identity only.
`control` is the actual current Rust bridge response schema, not a simulated
player clock. Unsupported/error requests use the existing short-code error
format and appropriate HTTP status. Never expose native paths/model names/logs.

## Required state behavior

- Capture identity after arming analysis. Only the actual Rust/player position
  and matching full identity authorize ACK coverage and cue delivery.
- One owned inference process/request at a time. Normal adjacent windows may
  reuse its loaded model; seek/reopen/Stop invalidates old work before restart.
- Keep prefetch bounded (at most two windows ahead), cue history bounded and
  EOF explicit. Do not analyze an entire paused file in the background.
- HTTP must remain responsive to position, seek and Stop during inference.
  Do not perform model work synchronously in a request handler.
- Worker failure releases only an analysis-owned pause; a user pause survives.
  Stale/cancelled results cannot publish or release a hold.
- UI polls only while enabled, at a bounded cadence, and stops on teardown or
  terminal failure. No elapsed-time release or fictitious recognition progress.
- Apply Rust analysis holds to the media element with command/event correlation;
  an analysis pause must not become a user pause. Resume only an owned pause,
  and never override newer user intent or a replaced source.
- Caption display follows the media clock and full session identity; no stale
  phrase replay. Appearance remains live and independent of processing state.

## Acceptance

Generated media and explicit synthetic worker fixtures are unit/integration
tests, not real ASR. Require real Rust state in hold/ACK tests. Preserve all
existing gates, process/pipe cleanup and private-file protections.

Real inference uses an explicitly selected existing runtime/model and generated
speech only, without downloads. It remains HOLD until actually run. Full desktop
packaging, translation and codec/device parity remain separate gates.
