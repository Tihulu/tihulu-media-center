# Portable Next ASR worker (optional Faster-Whisper / whisper.cpp)

Optional, **real** offline ASR window worker for Portable Next, following the
reviewed boundary rules in `docs/portable-next/ASR-ADAPTER-DECISION.md`
(candidate path 1: explicit operator-selected media and model on the command
line, opaque session identity in the protocol). Two backends share one
protocol: Faster-Whisper (default) and an explicit local whisper.cpp CLI.

**Standard library only**, except Faster-Whisper/NumPy which are imported
lazily *only when this CLI starts* — importing the module never imports them.
Nothing here reads AISettings, Qt, HOME, receiver services, default model
paths or production settings; nothing downloads anything
(`local_files_only=True`), no network, no GPU probing, no subagents.

**Real model inference status: HOLD / unverified.** No model was selected for
this checkpoint (model availability was not inventoried), so the test suite
never performs inference; it injects a clearly stubbed backend and decodes
locally generated synthetic PCM through real ffmpeg when available. Both real
backends are therefore **unverified** here. No accuracy, latency or hardware
claim is made.

## Running

```
python3 portable/analysis/worker.py \
    --media /explicit/local/file.mkv \
    --model /explicit/existing/local/model-dir \
    --device cpu            # default, fixed compute_type=int8
    --ffmpeg /explicit/local/ffmpeg   # optional; default: validated PATH ffmpeg
```

The explicit whisper.cpp alternative (CPU only, `--model` is a regular GGML
model file, `--whisper-cli` is then required):

```
python3 portable/analysis/worker.py \
    --media /explicit/local/file.mkv \
    --backend whisper-cpp \
    --whisper-cli /explicit/local/whisper-cli \
    --model /explicit/existing/local/ggml-model.bin
```

The backend is selected explicitly and only: `--backend faster-whisper`
(default) or `--backend whisper-cpp`; `--whisper-cli` is ignored on the
default path. Nothing is auto-selected, no environment variable is read and no
PATH lookup is done for the native CLI — a wrong or missing selection is a
startup error, never a silent fallback.

The worker loads the model once, then serves newline-delimited JSON on stdin
and answers one JSON object per line on stdout. EOF exits cleanly (status 0).
For the default Faster-Whisper backend `--device cuda` is explicit-only
(float16, no GPU detection probe); for `--backend whisper-cpp` it is rejected
explicitly (`bad_device`), because the native CLI is invoked with `-ng` (CPU
only). A missing dependency, model directory/file, decoder, whisper CLI or
unreadable media file is reported as a single JSON error line on stdout and
exit status 2; no raw path or stderr content is ever written to stdout.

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
`bad_source`, `bad_media`, `bad_model` (faster-whisper model directory, or a
whisper.cpp model that is not an existing readable regular file), `bad_device`
(unknown device, or `--device cuda` with the CPU-only whisper.cpp backend),
`bad_backend` (unknown `--backend`), `bad_decoder`, `bad_whisper_cli` (missing
or invalid explicit `--whisper-cli`), `no_decoder`, `decoder_failed`,
`decoder_timeout` (hard 40 s ceiling), `decoder_output` (>640 KiB decode
output, bounded read), `decoder_terminated`, `no_backend` (Faster-Whisper
unavailable), `model_error`, `backend_error`, `whisper_failed` (whisper.cpp
spawn failure or nonzero exit), `whisper_timeout` (hard 120 s ceiling),
`whisper_output` (missing, larger than 1 MiB, unparsable or structurally wrong
JSON, or more than 1024 transcription entries), `native_context_required`
(graceful native boundary hint: `ok:false` plus the optional
`retry_window_ms`), `bad_timestamps` (backend
timestamps outside the decoded window, inverted, non-finite or zero-length,
or offsets that are not strict pinned-shape u64 integers), `bad_text`.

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

## Native whisper.cpp backend (CPU only, explicit)

`--backend whisper-cpp` requires `--whisper-cli /explicit/local/whisper-cli`
(an existing local executable, never a URL, never a PATH lookup, never
auto-selected) and `--model /explicit/local/ggml-model.bin` — a regular file,
not a directory. There is no fallback, no environment detection and no
implicit device switch: `--device cuda` is rejected with `bad_device` instead
of silently running something else, because native initial support is CPU
only.

Each request runs the same bounded, cross-platform process pattern as the
decode: two bounded reader *threads* (stdout and stderr drained and discarded,
never echoed, never `capture_output`), a hard 120 s deadline in the owner
thread, and terminate → kill → wait → close on every failure path, plus the
backend's own temporary output directory, which is removed on every exit path.
No Unix process groups, no global registries, no raw paths in any error.

The CLI is invoked as a list (never a shell string):

```
<whisper-cli> -m MODEL -f WAV -oj -of OWNED_TEMP_BASE -ng [-l LANG]
```

`-ng` forces CPU. A language is passed only for an explicit non-`auto` source.

`-oj` writes JSON to `OWNED_TEMP_BASE.json`, which is bounded to 1 MiB
**before** it is loaded and strictly parsed. The pinned shape is:

```json
{"transcription": [{"offsets": {"from": 0, "to": 2780}, "text": " hallo"}]}
```

top-level informational keys (`systeminfo`, `model`, `params`, `result`) may
also be present. Offsets are milliseconds and are used exactly as reported —
converted to the seconds tuples the worker's existing window validation
checks, never invented, never clamped. A missing/wrong-typed offset
(`bad_timestamps`), a non-string `text` (`bad_text`), a missing, oversized,
unparsable or structurally wrong file and more than 1024 entries
(`whisper_output`) are short-code errors, and no raw path is ever written.
Faster-Whisper is never imported on this path; the lazy default-backend import
is untouched. **Real native inference on an owner-selected CLI/model is a
separate owner-authorized gate (HOLD); this backend is untested here.**

A real optional `timestamps` (display strings) / `tokens` metadata key inside a
transcription entry is accepted as bounded metadata; the numeric `offsets`
remain the only timing source and stay strictly validated.

## The non-speech marker is padding, not text

A measured cause from real CLI output: an all-speech-free window reports
`{"offsets": {"from": 0, "to": 9000}, "text": " [BLANK_AUDIO]"}` — padding
whose window can exceed the decoded length. `[BLANK_AUDIO]`, whitespace
trimmed and matched **exactly**, is filtered after `whisper_entry`'s strict
shape/u64/order validation and before the worker's cue window validation: no
cue and no timestamp error, nothing clamped or invented, and the reported
coverage/EOF stay worker-controlled. The marker is not a regex, not a prefix
and not a generic text drop: identical offsets with ordinary speech text still
fail `bad_timestamps`, and invalid marker entries (negative, inverted, bool,
float, string, oversized or unshaped offsets) are still rejected.

## A cut final word is a graceful retry hint, not a cue

A second measured cause from real CPU runs: with a requested 5000 ms window
whose decoded audio is exactly 5000 ms, the CLI can still report one ordinary
speech segment ending at 6000 ms (the chunk cut the final word and the native
prediction pads past the audio; `-d 5000` and `-ml 1 -sow` probes reproduced
it). The cue is **not** emitted, no time is clamped or invented, and nothing is
dropped: the worker answers `ok:false` with
`error:"native_context_required"` plus the one known optional response field
`retry_window_ms` — a strict int in 2000..20000, strictly above the requested
window, and the smallest window that covers the reported offsets. The
response keeps the full validated identity/correlation and claims no coverage
(`analyzed_*` stay `"0"`, `cues` empty). The host may re-request with that
window against the same worker, which then honestly decodes and validates the
wider audio. **Native-only**, and only when the decode ran to the full window
with well-formed integer speech offsets: a short EOF, needed context above
20 s, a zero-length segment, marker padding, and every non-native
(malformed, negative, inverted, bool/float/string, oversized) offset keeps the
terminal `bad_timestamps` this contract always required — this extension moves
one specific native expectation from terminal rejection to a bounded retry,
it does not relax timing validation.

## Exact digital zero is skipped before inference

A measured optimization on the generated-silence path only. When a decoded
window is non-empty and **exactly every sample is digital zero**, the worker
skips inference entirely and reports the real decoded coverage with no cues.

Proven cause: real CPU runs on the all-zero windows decoded between chapters
hallucinate text whose offsets then fail the worker's window validation
(`bad_timestamps`). The guard is exact equality to zero across the whole
buffer — never an amplitude threshold, never a VAD heuristic, never a
quiet-speech drop — so a single nonzero sample or amplitude-1 content still
transcribes unchanged. `analyzed_end_ms` and `eof` stay the actual decoded
values: a fully decoded window never claims EOF, and a short tail still does.

## Testing

```
python3 -m unittest discover -s portable/analysis -p "test_*.py" -v
```

104 tests across four files (`test_worker.py` 42, `test_worker_edges.py` 1,
`test_worker_native.py` 60, `test_native_schema.py` 1): strict validation
(media/URL/stdin/dirs, decoder, model, device, backend, whisper CLI, native
model file), protocol schema and error matrix, counter length guards and
identity precision (u64/u32 max round trip), absolute cue mapping,
EOF/short-file, empty-audio and pipe-EOF-with-delayed-exit boundaries, invalid
timestamp rejection, cue/text bounds, `bad_line` termination at the cap,
missing-dependency rejection without any download, model rejection before the
lazy import, owned temp cleanup on backend failure, real ffmpeg decode of
synthetic PCM (skipped when ffmpeg is unavailable), and portable
fake-decoder fixtures.

The executable-bit contract is pinned without platform skips or pretends:
the real POSIX denial is asserted where the platform itself denies it, a
narrowly scoped `os.access(..., X_OK) = False` simulation proves the
fail-closed constructor on existence-only platforms (Windows), and a
regression pins that constructor validation is path-only there (a
non-executable file is accepted and its genuine exec failure fails closed at
runtime as `whisper_failed`); no portable-executable format check is claimed.

Startup validation never assumes an ambient environment: the fixture
provides its own explicit local decoder executable alongside the fake native
CLI, so the native-backend startup tests (including the proof that the real
`WhisperCppBackend` object is constructed and Faster-Whisper is never
imported) pass on CI images with no `ffmpeg` on `PATH` and no `HOME`
assumptions. The real-decode tests stay honestly skipped when no `ffmpeg`
exists (`shutil.which` gate); they are never labeled as passing and no
dependency is installed.

The fake decoder and fake native CLI are **portable by construction**:
`worker.subprocess.Popen` is patched to capture the real argv and spawn an
owned *Python* child (`sys.executable -u -c <script>`) with the backend's own
pipe kwargs — no `/bin/sh`, `printf` or `sleep` binaries, and child ownership
is proven via `Popen.poll()`/`wait()` (never `os.kill`, which is unsafe on
Windows). Output limit, hard timeout, stderr/nonzero exit,
EOF-then-delayed-exit, silent-after-EOF timeout, argv/protocol-whitelist
inspection and reader-thread cleanup all run through the decoder fixture. The
native fixture additionally has that owned child write the pinned whisper.cpp
JSON to the captured `-of` base (mirrored to a witness file), so the exact
argv, the 1 MiB/1024-entry bounds, malformed/missing/oversize output, the
120 s deadline, terminate→kill→wait reaping, temp cleanup, the strict u64
offset schema and the never-imported Faster-Whisper boundary all run against
real files and a real process. **Verified on Linux only; no claim that these
fixtures were executed on Windows or macOS.**

## Limitations / pending integration

- Not wired to the Rust bridge or any host: the host must spawn one worker
  per analysis generation and terminate its own process to cancel.
- Real Faster-Whisper inference on an owner-selected model is a separate
  owner-authorized gate (HOLD); this worker's real path is untested here.
- Real whisper.cpp inference on an owner-selected CLI and GGML model is a
  separate owner-authorized gate (HOLD); the native path is untested here.
- Windows/macOS decode/runtime parity, CUDA devices and Word-level timing are
  untested; CPU int8 is a fixed configuration, not a tuned one.
- The native backend is CPU only, an explicit owner choice, and never
  auto-selected; no CLI/model discovery is performed anywhere.
- The cue queue stays in the Rust core; this worker only reports cues.