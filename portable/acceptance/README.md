# Portable Next manual real-CPU acceptance (native whisper.cpp)

A durable, standard-library-only CLI helper for **manual** owner acceptance of
the explicit native (`whisper-cpp`) backend in a real browser. It is **not** a
test and not a stub: it generates its own fixture, runs the **shipped** host
server (`../host/server.py`) as an owned subprocess on the native backend with
CPU, and prints one bounded loopback URL.

**Nothing is automatic.** There is no asset discovery, no scan, no download, no
default model, no environment detection and no fallback: every input is an
explicit existing local path, and the helper never reads models, HOME or any
private asset. Nothing is ever overwritten: chapter texts and metadata are
created with exclusive `"x"` mode, ffmpeg runs with `-n` and `cwd` set to the
output directory, and a failed run **keeps its generated evidence** (no
automatic delete, no broad delete ever). Generic error codes are the only
failure output — no raw path, argument or log is printed.

**Ownership and cleanup.** The host server is the only process spawned besides
a short bounded flite probe and the fixture generation; `Ctrl-C` (or any exit)
sends it **SIGINT first and waits a bounded 10 s grace**, then terminates, then
kills, and always reaps it, closes its pipes and joins the helper's own bounded
reader thread. Nothing else is signalled. A symlinked `--output-dir` is
rejected outright.

**Path-filter grammar limitation.** ffmpeg's `flite=textfile=...` filter string
is not a shell and has no robust escaping for `:`, brackets, quotes or
backslashes. This helper therefore never puts an absolute path into a filter
graph: it runs with `cwd=<output-dir>` and passes only fixed, ASCII,
separator-free relative names (`chapter-0-red.txt`, `fixture.wav`). If you
adapt the helper, keep that property instead of adding escaping.

## Usage

```
python3 portable/acceptance/acceptance.py \
    --ffmpeg /explicit/local/ffmpeg \
    --whisper-cli /explicit/local/whisper-cli \
    --model /explicit/local/ggml-model.bin \
    --bridge /explicit/local/tihulu-playback-bridge \
    --output-dir /explicit/new-or-dedicated-empty-dir \
    [--port 0]
```

`--output-dir` must be a new directory or an **existing dedicated empty** one;
anything else fails closed. `--port` is required and must be an actual bound
loopback port (1..65535, never 0), so the printed URL is always a real
address. The fixture is generated with your own ffmpeg through the `flite`
lavfi filter (three English chapters at 0/12000/24000 ms, speech then silence,
16 kHz mono s16le WAV, one bounded ffmpeg run plus a 0.2 s flite probe); a
build without `flite` fails clearly with `flite_unavailable` — never a network
fallback.

The helper prints `acceptance: fixture ready ...` and then exactly one line:
the validated `http://127.0.0.1:<port>` URL, which it never prints before the
server bound it and reported it. It then waits.

## Manual browser workflow (not an automated pass)

1. Open the printed URL in a browser and authenticate the same-origin Start
   action so the host arms the analysis hold and spawns the worker.
2. Let playback run continuously and watch cues appear; the fixture's
   chapters are `red` / `green` / `blue` at 0/12/24 s.
3. At the end of the file press pause: an explicit EOF is reported with the
   real decoded coverage.
4. Seek to 24 s, then 0 s, then 12 s and Start again: each seek invalidates
   the previous analysis and restarts cleanly.
5. Press Stop: the worker is terminated and the hold is released.

Expected artifacts in `--output-dir` after generation: `fixture.wav`,
`fixture.json` (sanitized relative names plus the expected chapter words; never
an absolute path) and three `chapter-*.txt` inputs.

## Limitations

- **Real CPU acceptance is not automated and no pass is claimed.** The unit
  tests cover argument validation, path rules, ownership/cleanup and command
  construction with **mocked subprocesses only** — no model, no CLI, no ffmpeg
  run, no inference, no HOME or private path. Wiring this suite into CI is a
  separate coordinator decision.
- Only CPU is wired (`--analysis-device cpu`); the native backend rejects CUDA
  explicitly, and this helper never switches devices silently.
- Verified on Linux only; no Windows/macOS claim.
- Word-level timing, accuracy and latency are not measured here.

## Tests

```
python3 -m unittest discover -s portable/acceptance -p "test_*.py" -v
```


## Optional native microbenchmark (`measure_native.py`)

A separate, **opt-in** helper for measuring one shipped decode+CLI path per
window. It is **not** acceptance, **not** an HTTP API and **not** wired into
any host, server or CI gate: it is a small operator-run probe the coordinator
can use to decide whether a portable Rust port is worth building.

```
python3 portable/acceptance/measure_native.py \
    --ffmpeg /explicit/local/ffmpeg \
    --whisper-cli /explicit/local/whisper-cli \
    --model /explicit/existing/local/model.bin \
    --media /explicit/local/generated.wav \
    --output-dir /explicit/empty-or-new/dir \
    [--positions 0,12000,24000] [--window-ms 5000] [--language en]
```

Every flag is explicit and required. There is no autodiscovery, no scan, no
download, no default model and no device switch. `--output-dir` must be a
dedicated empty directory (or new); a non-empty one is refused with
`output_dir_not_empty` and **nothing present is ever overwritten or deleted**.
At most three positions are measured and the window is bounded 2000..20000 ms.

**Privacy.** Nothing reads HOME, recordings, settings or any private asset, and
no owner material may be used as input. Never point `--output-dir` at a cloud
synced or shared location: generated artifacts are retained on disk by design.

Output is one line of **numeric JSON**: per-window `decode_ms`,
`wav_write_ms`, `cli_wall_ms`, `decoded_ms`, `empty_decode`, `zero_pcm`,
`cli_skipped`, `cli_returncode` and `cli_json_bytes`, plus CLI-reported
`model_load_ms`/`cli_total_ms` parsed only from narrowly recognized
`whisper_print_timings:` lines. Raw stderr, paths, model names and caption text
are never emitted; captions are never parsed and accuracy is never claimed.

A window whose decode is **empty**, or whose decoded PCM is an **exact digital
zero** across the whole window, is skipped before any WAV is written and before
the CLI is spawned — the same rule the shipped worker applies. Such a window
reports `cli_skipped: true` with `cli_wall_ms`, `model_load_ms` and
`cli_total_ms` set to `null`, so a skipped window never claims an inference
speed. Non-zero amplitude audio is always measured.

**Attribution.** `decode_ms` measures the shipped `FfmpegDecoder`;
`cli_wall_ms` is the whole owned whisper.cpp child (spawn + weights load +
inference + JSON write), so it attributes *microbenchmark overhead*, not a
loaded-model reuse comparison. `model_load_ms` is what the CLI reports, not
proof of application speedup. A `cli_timing_zero` window reports a zero or a
silent CLI honestly instead of claiming an inference speed.

The CLI child is bounded at 120 s with an owned reap on every exit path; its
stderr is drained as a bounded 32 KiB ring and its JSON output is bounded at
1 MiB. Failures print a short code only.

```
python3 -m unittest discover -s portable/acceptance -p "test_measure_native.py" -v
```

14 unit tests: timing recognition (including hostile lines and an exact zero),
output-directory rules, exact CLI argv and child stdio, numeric-only metrics,
zero-PCM/zero-timing reporting, failure codes, the JSON size bound, and
argument guards. Mocked subprocesses only — no model, no CLI, no ffmpeg, no
  inference.

## Optional Linux native-shell measurements (`measure_shell.py`)

Runs the shipped Qt spike with a generated WAV, no ASR/translation/models.
Existing local Python, Qt and Rust bridge are required; nothing is installed.

```sh
python3 -B portable/acceptance/measure_shell.py \
  --python /explicit/local/python \
  --bridge /explicit/local/tihulu-playback-bridge \
  --output /explicit/new-report.json --pss
```

The report path is created exclusively and retained, including partial failure
evidence. The child keeps its 12-second smoke timer; the parent watchdog is
30 seconds. Missing milestones, bad pipe data, truncated process trees or
failed child runs are HOLD, never inferred startup measurements.

`child_main_to_event_ms` measures Qt-ready, first page load, media-ready and
owned teardown from the child's monotonic main-entry clock. The parent's
`launch_to_event_receipt_ms` additionally includes spawn and pipe delivery.
The approximately 12-second close time includes the deliberate smoke timer
and is **not startup performance**.

RSS sampling covers the verified owned descendant tree, including separate
host sessions, at up to 20 Hz. Summed RSS double-counts shared pages.
Discovery reads every owned process's task children lists, bounded to 128
threads per process and 64 processes. Live but unreadable metadata or a cap
hit makes the measurement HOLD rather than silently reporting a partial tree.
Optional `--pss` reads bounded `smaps_rollup` numeric fields at up to 5 Hz,
rechecking process start identity before and after each read. Only complete
samples produce PSS totals; unavailable reads are reported explicitly.
RSS and PSS peaks occur at potentially different times and are not subtracted
or ratioed. Neither is a measurement of model/inference memory.

The helper reads no process arguments, environment or full memory maps.
PID/start-time checks constrain sampling and watchdog cleanup to owned
processes. No global process scan or owner-process signalling is permitted.
These are separate Linux tests, **not native-window application CI**:

```sh
python3 -B -W error::ResourceWarning -m unittest portable.acceptance.test_measure_shell
```

Three actual generated-WAV measurements are recorded in
`docs/portable-next/evidence/native-shell-performance-20261201.json`.
Those original runs undercounted a non-main-thread descendant. The corrected
eight-process baseline is in
`docs/portable-next/evidence/native-shell-audited-performance-20261201.json`;
use it rather than the earlier seven-process memory totals.
Descendants never observed before their parent/root dies cannot be recovered
by this sampler; no subreaper or global process-management change is made.
No accepted-release speedup, final shell choice or installer readiness follows
from this baseline.
