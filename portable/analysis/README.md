# Portable Next ASR worker (optional Faster-Whisper)

Optional, **real** offline Faster-Whisper window worker for Portable Next,
following the reviewed boundary rules in
`docs/portable-next/ASR-ADAPTER-DECISION.md` (candidate path 1: explicit
operator-selected media and model on the command line, opaque session identity
in the protocol).

**Standard library only**, except Faster-Whisper/NumPy which are imported
lazily *only when this CLI starts* — importing the module never imports them.
Nothing here reads AISettings, Qt, HOME, receiver services, default model
paths or production settings; nothing downloads anything
(`local_files_only=True`), no network, no GPU probing, no subagents.

**Real model inference status: HOLD / unverified.** No model was selected for
this checkpoint (model availability was not inventoried), so the test suite
never performs inference; it injects a clearly stubbed backend and decodes
locally generated synthetic PCM through real ffmpeg when available. The real
Faster-Whisper path is **unverified** here. No accuracy, latency or hardware
claim is made.

## Running

```
python3 portable/analysis/worker.py \
    --media /explicit/local/file.mkv \
    --model /explicit/existing/local/model-dir \
    --device cpu            # default, fixed compute_type=int8
    --ffmpeg /explicit/local/ffmpeg   # optional; default: validated PATH ffmpeg
```

The worker loads the model once, then serves newline-delimited JSON on stdin
and answers one JSON object per line on stdout. EOF exits cleanly (status 0).
`--device cuda` is explicit-only (float16, no GPU detection probe). A missing
dependency, model directory, decoder or unreadable media file is reported as a
single JSON error line on stdout and exit status 2; no raw path or stderr
content is ever written to stdout.

## Protocol

Request (one JSON object per line, at most 4096 bytes — see below):

```json
{"request_id": "4294967295",
 "identity": {"media": "18446744073709551615", "epoch": "1",
              "revision": "0", "generation": "2"},
 "position_ms": "10000", "window_ms": 5000, "source": "auto"}
```

Response:

```json
{"ok": true, "request_id": "4294967295", "identity": {...},
 "analyzed_start_ms": "10000", "analyzed_end_ms": "15000",
 "cues": [{"start_ms": "12500", "end_ms": "14000", "text": "hallo"}],
 "eof": false, "error": null}
```

* All numbers are decimal **strings** (`u64`/`u32` precision survives JSON).
* `position_ms`: 0..6 hours; `window_ms`: int 2000..20000 (JSON int only, no
  booleans/floats); `source`: `"auto"` or a 2-3 letter lowercase code.
* Identity is echoed **only after full validation**; error responses before
  validation carry `identity: null`.
* The worker reports the interval it actually decoded. `eof` is the actual
  decoded PCM length (a short file never ACKs the full requested window), and
  segment timestamps are window-relative in the backend, mapped to absolute
  media time here. The worker does **not** trust any ACK against the player;
  the host Rust controller gates hold release.
* Bounds: at most 64 cues per response, 400 UTF-8 bytes per cue; extra
  segments are dropped (earliest kept). Never unbounded output.

## Error codes (short, never raw paths)

`bad_line` (oversized input line; the worker then terminates explicitly),
`bad_json`, `bad_request`, `bad_identity`, `bad_position`, `bad_window`,
`bad_source`, `bad_media`, `bad_model`, `bad_device`, `bad_decoder`,
`no_decoder`, `decoder_failed`, `decoder_timeout` (hard 40 s ceiling),
`decoder_output` (>640 KiB decode output, bounded read), `decoder_terminated`,
`no_backend` (Faster-Whisper unavailable), `model_error`, `backend_error`,
`bad_timestamps` (backend timestamps outside the decoded window, inverted,
  non-finite or zero-length), `bad_text`.

Malformed requests are rejected before ffmpeg or the model runs.

## Bounded, owned decode

Decode uses an explicit local ffmpeg (never URLs, never stdin as input) with
`-nostdin` and `-protocol_whitelist file,pipe` **before** `-i`, so a local
playlist cannot silently fetch HTTP despite the offline claim. It reads only
the request's `[position, position+window)` slice of the CLI-selected media
file into in-RAM 16 kHz mono s16le PCM, wrapped into an owned temporary WAV
for the backend. Reading is **cross-platform by design**: two bounded reader
*threads* (stdout bounded at 640 KiB, stderr drained and discarded) plus a
deadline in the owner thread — no selector/pipe registration is attempted, so
a platform that cannot register a pipe leaks nothing. On normal pipe EOF the
child is first given a bounded moment to report its exit status; only a
timeout, an output-limit breach or a nonzero exit kills and reaps it. The
child is reaped on every failure path. Requests over 4096 bytes are rejected
before allocation and terminate the worker explicitly; the host owns process
cancellation per analysis generation (terminate the worker and restart),
because stdin cannot cancel an in-flight inference.

## Testing

```
python3 -m unittest discover -s portable/analysis -p "test_*.py" -v
```

43 tests (this file plus `test_worker_edges.py`): strict validation
(media/URL/stdin/dirs, decoder, model, device), protocol schema and error
matrix, counter length guards and identity precision (u64/u32 max round
trip), absolute cue mapping, EOF/short-file, empty-audio and
pipe-EOF-with-delayed-exit boundaries, invalid timestamp rejection, cue/text
bounds, `bad_line` termination at the cap, missing-dependency rejection
without any download, model rejection before the lazy import, owned temp
cleanup on backend failure, real ffmpeg decode of synthetic PCM (skipped when
ffmpeg is unavailable), and portable fake-decoder fixtures.

The fake decoder is **portable by construction**: `worker.subprocess.Popen`
is patched to capture the ffmpeg argv and spawn an owned *Python* child
(`sys.executable -u -c <script>`) with the decoder's own pipe kwargs — no
`/bin/sh`, `printf` or `sleep` binaries, and child ownership is proven via
`Popen.poll()`/`wait()` (never `os.kill`, which is unsafe on Windows). Output
limit, hard timeout, stderr/nonzero exit, EOF-then-delayed-exit,
silent-after-EOF timeout, argv/protocol-whitelist inspection and
reader-thread cleanup all run through this fixture. **Verified on Linux only;
no claim that these fixtures were executed on Windows or macOS.**

## Limitations / pending integration

- Not wired to the Rust bridge or any host: the host must spawn one worker
  per analysis generation and terminate its own process to cancel.
- Real Faster-Whisper inference on an owner-selected model is a separate
  owner-authorized gate (HOLD); this worker's real path is untested here.
- Windows/macOS decode/runtime parity, CUDA devices and Word-level timing are
  untested; CPU int8 is a fixed configuration, not a tuned one.
- The cue queue stays in the Rust core; this worker only reports cues.