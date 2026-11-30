# Portable Next analysis session (bounded supervisor + thin CLI)

Owns the **runtime wiring** between the reviewed Rust state bridge
(`portable/bridge`) and the real ASR worker (`portable/analysis/worker.py`):
a bounded process [`Supervisor`](supervisor.py) plus a thin CLI driver
([`cli.py`](cli.py)). Standard library only; no models, no inference, no
playback, no GUI, no network, no settings/HOME reads.

**Real Faster-Whisper inference remains HOLD / unverified.** No model was
selected for this checkpoint, so every test uses a clearly stubbed, test-only
worker fixture (`worker_fixture.py`); the production CLI never stubs a
backend. No performance or accuracy claim is made.

## What the supervisor guarantees

* One owned worker process, **one outstanding request**; requests capped at
  4096 bytes and responses at 64 KiB **before** unbounded buffering.
* Identity (`media`/`epoch`/`revision`/`generation`, u64 decimal strings with
  length guards) is validated outbound, and every response identity must
  match exactly — a stale response can never ACK or replay. Correlation
  `request_id` is a u32 decimal string and must be echoed.
* Window limits follow the worker contract (2000..20000 ms, position
  0..6 hours); cues are validated (time order, non-negative, within the
  decoded interval, text bytes, count).
* **Separate deadlines:** `startup_deadline_s` bounds the first request
  (which also pays for model load) and `inference_deadline_s` bounds every
  later request; both are capped at 120 s and exceeding either fails
  terminally. The Rust bridge keeps its own 2 s local timeout.
* Every failure path terminates and reaps **only** the owned child
  (`Popen` terminate/kill/wait; no `os.kill`), with bounded daemon reader
  threads for stdout/stderr. EOF, oversized lines, invalid UTF-8 and invalid
  JSON fail closed. A graceful worker error response (`ok:false`) is surfaced
  as its short code without killing the session.
* **Native boundary retry hint (one known optional field).** A response may
  carry `retry_window_ms` **only** next to `ok:false` and
  `error:"native_context_required"`, as a strict int (never bool) inside
  2000..20000 and strictly above that request's own `window_ms`. Any other
  placement (a success response, a different error code, bool/float/string,
  out of range, not above the window, unknown extra fields) fails closed and
  reaps the child. A valid hint is graceful: the worker is **not** cancelled,
  nothing is ACKed, cued or claimed, and `SessionError.retry_window_ms`
  (default `None`, backward compatible) lets the host re-request with the
  hinted window. No HTTP schema change.
* ACK gating: the supervisor reports `covered` when the worker's **actual
  decoded** interval `[analyzed_start, analyzed_end)` contains the position
   supplied by the current position provider after inference, or the explicit
   harness request position when no provider exists. A short file never ACKs
   the full requested range. The Rust clock/identity must still be checked.

## CLI

```
python3 portable/session/cli.py \
    --media /explicit/local/file --model /explicit/existing/local/model-dir \
    --bridge /path/to/tihulu-playback-bridge \
    [--python INTERPRETER] [--ffmpeg /explicit/local/ffmpeg] \
    --device cpu --position 10000 --window 5000 [--source auto]
```

The driver: validates explicit arguments (no scans, no defaults), opens the
bridge media handle when `--media-handle` is given, sends `play` (an explicit
harness playback intent — this is **not** real playback), captures the
identity from current Rust state, arms analysis, refreshes the position from
the explicit CLI `--position` (synthetic harness clock only), runs one
supervisor request, re-reads the bridge state (a seek/reopen/Apply during
inference invalidates the result), and gates the bridge `ack` only on
fresh-and-covered. One JSON summary is printed; every owned process is
reaped before exit.

## Testing

```
python3 -m unittest discover -s portable/session -p "test_*.py" -v
```

48 tests: valid request mapping, short/shifted EOF coverage, wrong
correlation and wrong identity (stale + terminal), oversized/invalid-UTF-8/
invalid-JSON responses, cue-bound violations, crashed worker, graceful error
responses (including the native boundary retry hint: exposed window,
request-relative bound, default-`None` backward compatibility, and every
invalid placement failing closed and reaping), deadline exceeded, cancel in
flight (owned worker only — the
bridge stays alive), one-outstanding-request, request guards before spawn,
deadline bounds, portable fake-worker fixtures (owned Python children via a
`Popen` wrapper — no `/bin/sh`, no `os.kill`), CLI validation (never stubs
the backend), real Rust bridge integration (skipped unless the binary is
built; `TIHULU_REQUIRE_BRIDGE=1` fails when missing), and a source-hygiene
check that no session module imports models or the analysis worker.

CLI integration tests invoke the real harness and Rust executable, injecting
only the synthetic worker in test code. They cover default/explicit handles,
identity capture after arming, accepted/released/rejected ACKs, stale identity
and uncovered positions. The production CLI has no synthetic-backend option.

## Limitations / pending integration

* Not wired into any host or UI: a future host composes `Supervisor` +
  `BridgeClient` directly (library API, not a daemon).
* The `portable/host/server.py` `Bridge` class was evaluated but its command
  table deliberately excludes the analysis intents (`ack`,
  `start_analysis`, `stop_analysis`, `apply`), so `BridgeClient` here
  implements the same documented protocol with the full command set. No HTTP
  server is started by either path.
* `portable/ui` and `portable/host` remain owned elsewhere; this package
  touches only itself.
* Real decode/inference through the production worker, Windows/macOS
  parity, and multi-window sessions are untested here.
