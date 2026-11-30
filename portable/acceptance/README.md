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