# tihulu-playback-bridge

Stdin/stdout line-protocol bridge to `tihulu-playback-core` (path dependency
`../core`), implementing the reviewed `docs/portable-next/BRIDGE-CONTRACT.md`
boundary rules. Pure Rust `std`, no external crates, no threads, no clocks, no
filesystem, no shell, no network — the process only reads stdin and writes
stdout/stderr.

**This is an integration prototype, not a wired application.** It performs no
ASR, no decoding, no caption rendering, no media playback and no file access.
It carries host commands to the core state machine and reports the resulting
state plus adapter actions; a real host player/adapter must supply the actual
media clock, worker lifetime and rendering.

## Running

```
cargo run --offline --manifest-path portable/bridge/Cargo.toml
```

Type one request per line on stdin; one JSON response line per request is
written to stdout. EOF exits cleanly (status 0). stderr carries only fixed
short status strings (for example `bridge: stdin read failed`) — never
request data.

## Request format

Tab-separated, exact arity:

```
<request_id>\t<command>\t<arg>...
```

| Command | Args | Meaning |
| --- | --- | --- |
| `open` | 1 opaque `u64` media id | open/replace media (fresh epoch and generation) |
| `play` | 0 | start playback of open media |
| `pause` | 0 | user pause |
| `resume` | 0 | user resume |
| `position` | 1 non-negative `i64` media ms | ordinary playhead progress (never advances the epoch) |
| `seek` | 1 non-negative `i64` media ms | discontinuity: re-arms analysis, invalidates cues |
| `start_analysis` | 0 | arm analysis hold |
| `stop_analysis` | 0 | stop AI: releases an owned pause only |
| `apply` | 1 `u64` revision | processing Apply: restarts analysis |
| `appearance` | 0 | cosmetic change: never invalidates analysis |
| `stop` | 0 | stop media |
| `state` | 0 | snapshot query, no state change |
| `ack` | 6: `media epoch revision generation start end` | coverage acknowledgement |

The `ack` command takes six arguments, so its line has eight tab-separated
fields in total. All numbers are strict decimal: no sign, no whitespace, no
hex, no overflow. `request_id` is a decimal `u32` used for correlation only
and is echoed verbatim.

## Response format

One line, fixed key order:

```json
{"ok":false,"request_id":"7","error":"stale_ack","state":"analysis_held","media":"7","epoch":"1","revision":"0","generation":"2","playhead_ms":"18000","exhausted":false,"actions":{"pause":false,"resume":false,"cancel_analysis":false,"clear_cues":true}}
```

* All integer values are JSON **decimal strings** so `u64`/`u32` precision
  survives a JavaScript/JSON boundary.
* `error` codes: `bad_request`, `unknown_command`, `invalid_utf8`,
  `invalid_position`, `line_too_long`, `not_pending`, `stale_ack`,
  `invalid_interval`, `not_covering`.
* `actions` tells the host what to do: `pause`, `resume`,
  `cancel_analysis` (drop in-flight worker results), `clear_cues`
  (drop displayed/queued captions of the invalidated session).
* Responses always carry the full snapshot, even for rejected requests, so
  the host can resynchronize after any error.

## Guarantees

* Input lines are capped at **4096 bytes before buffering**; an overlong line
  is rejected with `line_too_long` and drained to the next newline — no
  unbounded allocation is possible from input. Invalid UTF-8 is rejected per
  request without aborting the process.
* `ack` is **prevalidated** against the controller's public state before the
  intent is applied, because the core `apply` reports only the resulting
  snapshot: pending hold -> identity (media/epoch/revision/generation) ->
  interval validity -> coverage of the controller's own playhead. An
  acknowledgement the core would ignore is reported as
  `not_pending`/`stale_ack`/`invalid_interval`/`not_covering`, never as
  accepted. A worker-supplied position is never used to move the playhead.
* No request text is echoed; only validated decimal tokens and fixed state
  tokens are serialized (JSON escaping is manual).

## Limitations / pending integration

* No real media, inference, captions or IPC: every "analysis" acknowledgement
  is supplied by the host. No performance, latency or accuracy claim is made.
* The host player owns the media clock and must detect discontinuities;
  `position` is ordinary progress, `seek` is a discontinuity.
* Counter exhaustion (`u64`) surfaces as `exhausted: true`; the core then
  refuses new analysis permanently. Recovery is a fresh process.
* Cue scheduling (`CueQueue`) stays in the core and is not exposed on this
  line protocol yet; a host queues and polls cues through the library API.
* Not wired to any application; no installation, release or owner-media
  access is implied.

## Building and testing

```
cargo test --offline            # unit + binary integration tests
cargo fmt --check
cargo clippy --offline --locked --all-targets -- -D warnings
```

Integration tests spawn the real binary via `CARGO_BIN_EXE_` and cover valid
sequences, malformed input, the 4096-byte line cap and drain, old-generation
ACK rejection, seek coverage, manual pause during analysis, Stop AI release,
appearance independence and duplicate ACK.