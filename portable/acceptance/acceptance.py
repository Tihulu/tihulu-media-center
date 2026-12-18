#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Manual real-CPU acceptance helper for the Portable Next native backend.

NOT a test and NOT a stub: this standard-library CLI generates a 36 s
red/green/blue chapter fixture with the operator's own ffmpeg (flite), runs the
shipped host server (portable/host/server.py, explicit native whisper.cpp
backend, CPU) as an owned subprocess and prints one validated loopback URL for
a manual browser session. It discovers, defaults and loads nothing: every input
is an explicit existing local path, nothing is overwritten, a failed run keeps
its generated evidence, and nothing but a generic code is printed — no raw
path, argument or log ever leaks. Unit tests mock subprocesses; real acceptance
stays a manual owner step documented in README.md.
"""
from __future__ import annotations
import argparse
import json
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import wave

SAMPLE_RATE = 16000                 # the worker's rate; mono s16le WAV
SEGMENT_MS = 12_000                 # one chapter segment: speech, then silence
TOTAL_MS = 36_000                   # three chapters at 0 / 12000 / 24000 ms
CHAPTERS = (
    (0, "red", "Chapter one. This is the red chapter of the generated fixture."),
    (12_000, "green", "Chapter two. This is the green chapter of the fixture."),
    (24_000, "blue", "Chapter three. This is the blue chapter of the fixture."),
)
FIXTURE_NAME, METADATA_NAME = "fixture.wav", "fixture.json"
CHAPTER_PREFIX = "chapter-"
EXPECTED_FRAMES = SAMPLE_RATE * TOTAL_MS // 1000
FRAME_TOLERANCE = SAMPLE_RATE // 100        # 10 ms, never a wide duration window
MAX_URL_BYTES, STDERR_LIMIT, READ_CHUNK = 256, 4096, 65536
GENERATION_TIMEOUT_S = 180.0                # Bounded ffmpeg run
SERVER_STARTUP_S, SHUTDOWN_GRACE_S = 30.0, 10.0   # Bounded startup / SIGINT grace
SHUTDOWN_WAIT_S, IO_JOIN_S = 10.0, 2.0      # Bounded child waits / thread join
PORT_MIN, PORT_MAX = 1, 65535               # An actual bound port, never 0
URL_PATTERN = re.compile(r"http://127\.0\.0\.1:[0-9]{1,5}\Z")
CHAPTER_COUNT = len(CHAPTERS)

class AcceptanceError(Exception):
    """A graceful, code-only failure (never carries a raw path)."""
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code

def _local_file(path: object) -> bool:
    """An explicit existing local regular file; never a URL or a PATH name."""
    return (isinstance(path, str) and 0 < len(path) <= 1024
            and "://" not in path and os.path.isfile(path))

def validate_executable(path: str | None, code: str) -> str | None:
    return None if _local_file(path) and os.access(path, os.X_OK) else code

def validate_model_file(path: str | None) -> str | None:
    """A regular file (a directory is the faster-whisper shape, not native)."""
    return None if _local_file(path) and os.access(path, os.R_OK) else "bad_model"

def prepare_output_dir(path: str) -> str | None:
    """A new directory, or an existing dedicated empty one; never overwrite.

    A symlinked output directory is rejected outright: ownership of a run must
    not leak through a link the operator did not intend.
    """
    if (not isinstance(path, str) or not 0 < len(path) <= 1024 or "://" in path
            or os.path.islink(path)
            or path in ("-", "/dev/stdin", "/dev/stdout", "/dev/stderr")):
        return "bad_output_dir"
    if os.path.isdir(path):
        return "output_not_empty" if os.listdir(path) else None
    if os.path.exists(path):
        return "bad_output_dir"
    try:
        os.mkdir(path)
    except OSError:
        return "bad_output_dir"
    return None

def chapter_texts(output_dir: str) -> list[tuple[str, str]]:
    """(text path, expected word) per chapter — owned generated files only."""
    return [(os.path.join(output_dir, f"{CHAPTER_PREFIX}{i}-{word}.txt"), word)
            for i, (_start, word, _text) in enumerate(CHAPTERS)]

def _relative(path: str, base: str) -> str:
    """A filter-safe relative path: no separator or escaping problem ever."""
    return os.path.relpath(path, base).replace(os.sep, "/")

def generation_commands(ffmpeg: str, output_dir: str) -> list[list[str]]:
    """One bounded ffmpeg run: three flite chapters, each padded to 12 s of
    audio (speech then silence), concatenated into the 36 s fixture. All paths
    are relative to the run's cwd (`output_dir`), so no absolute path ever
    enters the filter graph, and `-n` makes ffmpeg refuse to overwrite."""
    seconds = f"{SEGMENT_MS / 1000:.3f}"
    argv = [ffmpeg, "-nostdin", "-n", "-v", "error"]
    for text_path, _word in chapter_texts(output_dir):
        argv += ["-f", "lavfi",
                 "-i", f"flite=textfile={_relative(text_path, output_dir)}:voice=slt"]
    pads = ";".join(f"[{i}:a]apad=whole_dur={seconds}[a{i}]"
                    for i in range(CHAPTER_COUNT))
    parts = "".join(f"[a{i}]" for i in range(CHAPTER_COUNT))
    argv += ["-filter_complex",
             f"{pads};{parts}concat=n={CHAPTER_COUNT}:v=0:a=1[out]",
             "-map", "[out]", "-ar", str(SAMPLE_RATE), "-ac", "1", FIXTURE_NAME]
    return [argv]

def _drain_bounded(pipe, limit: int) -> bytes:
    """Read one pipe to EOF, keep the first `limit` bytes, keep draining."""
    chunks: list[bytes] = []
    total = 0
    fileno = pipe.fileno()
    while True:
        try:
            data = os.read(fileno, READ_CHUNK)
        except OSError:
            break
        if not data:
            break
        if total < limit:
            chunks.append(data[:limit - total])
            total += len(data)
    return b"".join(chunks)

def _reap_child(process: subprocess.Popen) -> None:
    """Bounded owned cleanup for a generation child: terminate, kill, wait."""
    if process.poll() is None:
        try: process.terminate()
        except OSError: pass
        try: process.wait(timeout=SHUTDOWN_WAIT_S)
        except subprocess.TimeoutExpired:
            try: process.kill()
            except OSError: pass
            try: process.wait(timeout=SHUTDOWN_WAIT_S)
            except subprocess.TimeoutExpired: pass
    for stream in (process.stdin, process.stdout, process.stderr):
        try: stream.close()
        except (OSError, AttributeError): pass

def _run_bounded(command: list[str], cwd: str,
                 keep_stderr: bool = False) -> tuple[int | None, bytes]:
    """One bounded ffmpeg run: stdout to DEVNULL, stderr either DEVNULL or
    drained by a bounded thread — nothing unbounded is ever buffered."""
    try:
        process = subprocess.Popen(
            command, cwd=cwd, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE if keep_stderr else subprocess.DEVNULL,
            close_fds=True)
    except OSError:
        return None, b""
    stderr: list[bytes] = []
    thread = None
    if keep_stderr and process.stderr is not None:
        thread = threading.Thread(
            target=lambda: stderr.append(
                _drain_bounded(process.stderr, STDERR_LIMIT)), daemon=True)
        thread.start()
    try:
        returncode = process.wait(timeout=GENERATION_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        _reap_child(process)
        return None, b""
    finally:
        if process.stderr is not None:
            try: process.stderr.close()
            except OSError: pass
        if thread is not None:
            thread.join(timeout=IO_JOIN_S)
    return returncode, (stderr[0] if stderr else b"")

def probe_flite(ffmpeg: str, output_dir: str) -> str | None:
    """One tiny bounded flite run: a missing filter fails clearly, and no
    network or fallback is ever attempted."""
    text_path = chapter_texts(output_dir)[0][0]
    returncode, stderr = _run_bounded(
        [ffmpeg, "-nostdin", "-n", "-v", "error", "-f", "lavfi", "-t", "0.2",
         "-i", f"flite=textfile={_relative(text_path, output_dir)}:voice=slt",
         "-f", "null", "-"], output_dir, keep_stderr=True)
    if returncode is None:
        return "generation_failed"
    if returncode != 0:
        return ("flite_unavailable" if b"flite" in stderr.lower()
                else "generation_failed")
    return None

def generate_fixture(ffmpeg: str, output_dir: str) -> str | None:
    """Write chapter texts exclusively, probe flite, generate; a code or None.

    Writes never overwrite (`"x"`, ffmpeg `-n`) and a failed run keeps its
    generated evidence: nothing is deleted automatically.
    """
    try:
        for (text_path, _word), (_s, _w, text) in zip(
                chapter_texts(output_dir), CHAPTERS):
            with open(text_path, "x", encoding="utf-8") as handle:
                handle.write(text)
    except OSError:
        return "generation_failed"
    code = probe_flite(ffmpeg, output_dir)
    if code:
        return code
    returncode, _stderr = _run_bounded(
        generation_commands(ffmpeg, output_dir)[0], output_dir)
    if returncode is None or returncode != 0:
        return "generation_failed"
    return verify_fixture(os.path.join(output_dir, FIXTURE_NAME))

def verify_fixture(path: str) -> str | None:
    """Bounded post-generation check: reject the header first, then read only
    the exact 36 s of frames (a 39 s or mis-shaped file never loads)."""
    try:
        with wave.open(path, "rb") as handle:
            if (handle.getsampwidth() != 2 or handle.getnchannels() != 1
                    or handle.getframerate() != SAMPLE_RATE):
                return "generation_failed"
            if abs(handle.getnframes() - EXPECTED_FRAMES) > FRAME_TOLERANCE:
                return "generation_failed"
            pcm = handle.readframes(EXPECTED_FRAMES)
    except (OSError, EOFError, wave.Error):
        return "generation_failed"
    return "fixture_silent" if not pcm or not any(pcm) else None

def fixture_metadata() -> dict:
    """Sanitized metadata: relative names plus the expected chapter words."""
    return {
        "fixture": FIXTURE_NAME, "duration_ms": TOTAL_MS,
        "sample_rate": SAMPLE_RATE,
        "expected_words": [word for _start, word, _text in CHAPTERS],
        "chapters": [{"index": i, "start_ms": start, "end_ms": start + SEGMENT_MS,
                      "expected_word": word, "text_file": os.path.basename(text)}
                     for i, ((start, word, _text), (text, _word))
                     in enumerate(zip(CHAPTERS, chapter_texts(".")))],
    }

def write_metadata(output_dir: str) -> str | None:
    """Write the sanitized fixture metadata next to the fixture itself."""
    try:
        with open(os.path.join(output_dir, METADATA_NAME), "x",
                  encoding="utf-8") as handle:
            json.dump(fixture_metadata(), handle, indent=2, sort_keys=True)
            handle.write("\n")
    except OSError:
        return "generation_failed"
    return None

def server_command(bridge: str, server: str, media: str, whisper_cli: str,
                   model: str, ffmpeg: str, port: int) -> list[str]:
    """The shipped host server: explicit native whisper.cpp backend on CPU."""
    return [sys.executable, server, "--bridge", bridge, "--port", str(port),
            "--media", media, "--analysis-model", model,
            "--analysis-backend", "whisper-cpp",
            "--analysis-whisper-cli", whisper_cli,
            "--analysis-device", "cpu", "--analysis-ffmpeg", ffmpeg]

def _child_io(process: subprocess.Popen, lines: queue.Queue) -> None:
    """One strictly-ASCII URL line out; stderr then drained. Never echoed."""
    try:
        raw = process.stdout.readline(MAX_URL_BYTES)
        lines.put(raw.decode("ascii").strip() if raw else "")
    except (OSError, ValueError, UnicodeDecodeError):
        lines.put("")
    try:
        while process.stderr.readline(STDERR_LIMIT + 1):
            pass
    except (OSError, ValueError):
        return

def start_server(command: list[str],
                 deadline_s: float = SERVER_STARTUP_S):
    """Spawn the owned server; return it with its one validated URL.

    The URL is returned, not printed here: the caller prints it exactly once,
    and only after it matched the strict loopback pattern.
    """
    try:
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, close_fds=True)
    except OSError as exc:
        raise AcceptanceError("server_spawn_failed") from exc
    lines: queue.Queue = queue.Queue(maxsize=2)
    thread = threading.Thread(target=_child_io, args=(process, lines),
                              daemon=True)
    thread.start()
    process._tihulu_io = thread          # bounded join on every cleanup path
    try:
        url = lines.get(timeout=deadline_s)
    except queue.Empty:
        stop_server(process)
        raise AcceptanceError("server_startup_failed") from None
    if not isinstance(url, str) or not URL_PATTERN.match(url):
        stop_server(process)
        raise AcceptanceError("server_startup_failed")
    return process, url

def stop_server(process: subprocess.Popen) -> None:
    """Owned cleanup: SIGINT, a bounded grace, then terminate, then kill, and
    always a final reap with the pipes closed and the owned thread joined."""
    if process.poll() is None:
        sigint = getattr(signal, "SIGINT", None)
        if sigint is not None:
            try: process.send_signal(sigint)
            except OSError: pass
        try:
            process.wait(timeout=SHUTDOWN_GRACE_S)
        except subprocess.TimeoutExpired:
            if process.poll() is None:
                try: process.terminate()
                except OSError: pass
                try: process.wait(timeout=SHUTDOWN_WAIT_S)
                except subprocess.TimeoutExpired:
                    if process.poll() is None:
                        try: process.kill()
                        except OSError: pass
                        try: process.wait(timeout=SHUTDOWN_WAIT_S)
                        except subprocess.TimeoutExpired: pass
    try:                                   # a final reap, whatever happened
        process.wait(timeout=1)
    except (subprocess.TimeoutExpired, OSError):
        pass
    for stream in (process.stdin, process.stdout, process.stderr):
        try: stream.close()
        except (OSError, AttributeError): pass
    io_thread = getattr(process, "_tihulu_io", None)
    if io_thread is not None and io_thread.ident is not None:
        io_thread.join(timeout=IO_JOIN_S)

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tihulu-acceptance",
        description="Manual real-CPU acceptance helper: generate an explicit "
                    "fixture, run the shipped host server with the native "
                    "whisper.cpp backend, print one loopback URL.")
    parser.add_argument("--ffmpeg", required=True, help="explicit existing local ffmpeg")
    parser.add_argument("--whisper-cli", required=True, help="explicit local whisper.cpp CLI")
    parser.add_argument("--model", required=True, help="explicit existing local GGML model file")
    parser.add_argument("--bridge", required=True, help="explicit local tihulu-playback-bridge")
    parser.add_argument("--output-dir", required=True, help="new dir or an existing dedicated empty one")
    parser.add_argument("--port", type=int, required=True,
                        help="actual loopback port, %d..%d (never 0)" % (PORT_MIN, PORT_MAX))
    return parser

def _reject(code: str) -> int:
    print(f"acceptance: {code}", file=sys.stderr)
    return 2

def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not PORT_MIN <= args.port <= PORT_MAX:
        return _reject("bad_port")
    for code in (validate_executable(args.ffmpeg, "bad_ffmpeg"),
                 validate_executable(args.whisper_cli, "bad_whisper_cli"),
                 validate_model_file(args.model),
                 validate_executable(args.bridge, "bad_bridge")):
        if code:
            return _reject(code)
    code = prepare_output_dir(args.output_dir)
    if code:
        return _reject(code)
    server = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "host", "server.py")
    if not os.path.isfile(server):
        return _reject("bad_server")
    try:
        for step in (lambda: generate_fixture(args.ffmpeg, args.output_dir),
                     lambda: write_metadata(args.output_dir)):
            code = step()
            if code:
                raise AcceptanceError(code)
        process, url = start_server(server_command(
            args.bridge, server, os.path.join(args.output_dir, FIXTURE_NAME),
            args.whisper_cli, args.model, args.ffmpeg, args.port))
    except AcceptanceError as error:
        return _reject(error.code)
    print(f"acceptance: fixture ready ({CHAPTER_COUNT} chapters, {TOTAL_MS} ms)")
    print(url)                            # the one and only printed URL
    try:
        process.wait()
    except KeyboardInterrupt:
        pass
    finally:
        stop_server(process)
    print("acceptance: session ended")
    return 0

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())