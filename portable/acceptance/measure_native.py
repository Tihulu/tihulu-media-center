#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Opt-in native CPU MICROBENCHMARK for the explicit whisper.cpp backend.

Not acceptance, not an HTTP API, not a test: an operator-run measurement of one
shipped decode+CLI path per window. Every input is an explicit existing local
path; nothing is scanned, discovered or defaulted, and the tool performs no
automatic asset discovery and never emits private content. `--output-dir` must
be a dedicated empty (or new) non-symlink directory; nothing present is ever
overwritten or deleted and every generated artifact is preserved as evidence.
Output is numeric JSON only: per-window timings and byte counts, plus the
CLI-reported load/total time when whisper.cpp prints them. Raw stderr, paths,
model names and caption text are never emitted. Microbenchmark numbers for ONE
window path, NOT whole-application speedup."""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import wave
from pathlib import Path

PORTABLE_DIR = Path(__file__).resolve().parents[1]
if str(PORTABLE_DIR) not in sys.path:
    sys.path.insert(0, str(PORTABLE_DIR))
from analysis.worker import (  # noqa: E402
    DecoderError, FfmpegDecoder, WorkerError, validate_media_file,
    validate_model_file, validate_whisper_cli,
)

WINDOW_MS_MIN, WINDOW_MS_MAX = 2_000, 20_000
POSITION_MS_MAX = 6 * 3600 * 1000
MAX_POSITIONS = 3
NATIVE_TIMEOUT_S = 120.0                # hard ceiling per CLI child
JSON_OUTPUT_LIMIT = 1024 * 1024         # strict CLI JSON output bound
STDERR_RING_LIMIT = 32 * 1024           # bounded drained stderr ring
SAMPLE_RATE, NATIVE_EXIT_WAIT_S = 16000, 10.0
TIMING_MAX_MS = NATIVE_TIMEOUT_S * 1000.0   # a reported value past this is bogus
LANGUAGE = re.compile(r"[a-z]{2,3}\Z")
TIMING_LINE = re.compile(
    r"^whisper_print_timings:\s*(?:load time|total time)\s*=\s*"
    r"([0-9]+(?:\.[0-9]+)?)\s*ms\Z")

class MeasureError(Exception):
    """Short, code-only failure; never carries a path, message or log text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code

def _fail(code: str) -> int:
    print(json.dumps({"ok": False, "error": code}, separators=(",", ":")))
    return 2

def parse_timings(text: str) -> tuple[float | None, float | None]:
    """`load time`/`total time` from narrowly recognized lines only.

    Anything else is ignored, never stored and never echoed. A value that is
    non-finite, negative or past the hard ceiling is not a usable timing and is
    reported as unknown instead of poisoning the JSON.
    """
    found: dict[str, float] = {}
    for line in text.splitlines():
        match = TIMING_LINE.match(line.strip())
        if match is None:
            continue
        value = float(match.group(1))
        if not math.isfinite(value) or not 0.0 <= value <= TIMING_MAX_MS:
            continue
        found["load" if "load time" in line else "total"] = value
    return found.get("load"), found.get("total")

def validate_output_dir(path: str | None) -> str | None:
    """Dedicated directory: empty when it exists, created when it does not."""
    if not isinstance(path, str) or not path or len(path) > 1024 or "://" in path:
        return "bad_output_dir"
    try:
        target = Path(path)
        if target.is_symlink():
            return "bad_output_dir"           # never follow a symlinked target
        if target.is_dir():
            return "output_dir_not_empty" if any(target.iterdir()) else None
        target.mkdir(parents=True)             # new, dedicated, nothing deleted
    except OSError:
        return "bad_output_dir"
    return None

def _drain_ring(pipe, limit: int, sink: list) -> None:
    """Drain one pipe fully, keeping at most the last `limit` bytes."""
    while True:
        try:
            data = os.read(pipe.fileno(), 8192)
        except (OSError, ValueError):
            return
        if not data:
            return
        sink.append(data)
        while sum(map(len, sink)) > limit:
            sink.pop(0)

def _reap(process: subprocess.Popen) -> None:
    """Bounded owned cleanup on every exit path: kill, reap, close the pipes."""
    for _attempt in range(2):                # bounded twice, never unbounded
        if process.poll() is None:
            process.kill()
        try:
            process.wait(timeout=NATIVE_EXIT_WAIT_S)
            break
        except subprocess.TimeoutExpired:    # pragma: no cover - defensive
            continue
    for pipe in (process.stdout, process.stderr):
        try:
            pipe.close()                     # None pipes raise AttributeError
        except (OSError, AttributeError):
            pass

def _write_wav(pcm: bytes, path: str) -> None:
    """Exclusive WAV write (xb): the shipped 16 kHz mono s16le layout."""
    with open(path, "xb") as handle, wave.open(handle, "wb") as writer:
        writer.setnchannels(1); writer.setsampwidth(2)
        writer.setframerate(SAMPLE_RATE); writer.writeframes(pcm)

def _artifact(output_dir: str, position_ms: int, ordinal: int, suffix: str) -> str:
    """A never-overwriting artifact path under the dedicated output dir."""
    path = os.path.join(output_dir, f"window-{position_ms}-{ordinal}{suffix}")
    if os.path.lexists(path):
        raise MeasureError("output_exists")
    return path

def run_cli(cli: str, model: str, wav_path: str, base: str,
            language: str | None):
    """One owned bounded CLI request; returns metrics, never any log text.

    `cli_wall_ms` spans from immediately BEFORE the spawn through the child's
    exit and the stderr drain, so process startup is inside it too.
    """
    argv = [cli, "-m", model, "-f", wav_path, "-oj", "-of", base, "-ng"]
    if language is not None:
        argv += ["-l", language]
    stderr_parts: list[bytes] = []
    started = time.monotonic()               # BEFORE the spawn: it is included
    try:
        process = subprocess.Popen(
            argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, close_fds=True)
    except OSError as exc:
        raise MeasureError("whisper_spawn_failed") from exc
    reader = threading.Thread(target=_drain_ring, daemon=True,
                              args=(process.stderr, STDERR_RING_LIMIT,
                                    stderr_parts))
    try:
        reader.start()
        deadline = started + NATIVE_TIMEOUT_S
        while reader.is_alive():
            if time.monotonic() >= deadline:
                raise MeasureError("whisper_timeout")
            reader.join(0.02)
        try:
            returncode = process.wait(timeout=max(
                0.0, min(NATIVE_EXIT_WAIT_S, deadline - time.monotonic())))
        except subprocess.TimeoutExpired:
            raise MeasureError("whisper_timeout") from None
        wall_ms = (time.monotonic() - started) * 1000.0
    finally:
        # Kill/reap/close FIRST (bounded), then join the reader, which the pipe
        # close releases: a lingering reader cannot block the exit path.
        _reap(process)
        if reader.ident is not None:
            reader.join(timeout=NATIVE_EXIT_WAIT_S)
    json_path = base + ".json"
    has_output, json_bytes = os.path.isfile(json_path), 0
    if has_output:
        json_bytes = os.path.getsize(json_path)
        if json_bytes > JSON_OUTPUT_LIMIT:
            raise MeasureError("whisper_output_too_large")
    load_ms, total_ms = parse_timings(b"".join(stderr_parts).decode("utf-8",
                                                                   "ignore"))
    return returncode, wall_ms, load_ms, total_ms, json_bytes, has_output

def measure_window(decoder, cli: str, model: str, position_ms: int,
                   window_ms: int, language: str | None,
                   output_dir: str, ordinal: int) -> dict:
    """Measure one window; an empty or exact-zero decode skips the CLI entirely."""
    started = time.monotonic()
    try:
        pcm = decoder.decode(position_ms, window_ms)
    except (WorkerError, OSError):            # never echo a decoder message
        raise MeasureError("decode_failed") from None
    decode_ms = (time.monotonic() - started) * 1000.0
    # Same skip rule as the shipped worker: nothing decoded, or an exact
    # digital zero across the whole window, never reaches the CLI.
    empty_decode = not pcm
    zero_pcm = bool(pcm) and not any(pcm)
    skipped = empty_decode or zero_pcm
    result = {"position_ms": position_ms, "decode_ms": round(decode_ms, 3),
              "decoded_ms": (len(pcm) // 2) * 1000 // SAMPLE_RATE,
              "empty_decode": empty_decode, "zero_pcm": zero_pcm,
              "wav_write_ms": 0.0, "cli_wall_ms": None, "cli_skipped":
              skipped, "model_load_ms": None, "cli_total_ms": None,
              "cli_timing_zero": False, "cli_returncode": None,
              "cli_json_bytes": 0}
    if skipped:
        return result                        # nothing to analyze, no CLI run
    wav_path = _artifact(output_dir, position_ms, ordinal, ".wav")
    base = _artifact(output_dir, position_ms, ordinal, "")
    started = time.monotonic()
    try:
        _write_wav(pcm, wav_path)
    except OSError:
        raise MeasureError("wav_write_failed") from None
    result["wav_write_ms"] = round((time.monotonic() - started) * 1000.0, 3)
    (returncode, wall_ms, load_ms, total_ms, json_bytes,
     has_output) = run_cli(cli, model, wav_path, base, language)
    if returncode != 0:
        raise MeasureError("whisper_failed")
    if not has_output:
        raise MeasureError("whisper_no_output")   # silence proves nothing
    result.update(cli_wall_ms=round(wall_ms, 3), model_load_ms=load_ms,
                  cli_total_ms=total_ms, cli_returncode=returncode,
                  cli_json_bytes=json_bytes)
    # A zero or silent report is not evidence of inference speed.
    result["cli_timing_zero"] = wall_ms <= 0.0 or total_ms == 0.0
    return result

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tihulu-measure-native",
        description="Opt-in native CPU microbenchmark of one shipped window "
                    "path; not acceptance, not an HTTP API.")
    parser.add_argument("--ffmpeg", required=True, help="explicit local ffmpeg")
    parser.add_argument("--whisper-cli", required=True, dest="whisper_cli",
                        help="explicit local whisper.cpp CLI executable")
    parser.add_argument("--model", required=True, help="existing model FILE")
    parser.add_argument("--media", required=True, help="existing media file")
    parser.add_argument("--output-dir", required=True, dest="output_dir",
                        help="dedicated empty/new artifact dir")
    parser.add_argument("--positions", default="0,12000,24000",
                        help="at most 3 media ms positions")
    parser.add_argument("--window-ms", type=int, default=5000, dest="window_ms",
                        help="one window, 2000..20000 ms")
    parser.add_argument("--language", default="en", help="explicit CLI language")
    return parser

def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    tokens = [tok.strip() for tok in str(args.positions).split(",")]
    if (not all(tok.isascii() and tok.isdigit() for tok in tokens)
            or not 1 <= len(tokens) <= MAX_POSITIONS
            or any(int(tok) > POSITION_MS_MAX for tok in tokens)):
        return _fail("bad_positions")
    positions = [int(tok) for tok in tokens]
    if type(args.window_ms) is not int or not WINDOW_MS_MIN <= args.window_ms <= WINDOW_MS_MAX:
        return _fail("bad_window")
    # An explicit CLI language only: no auto-detection, no default swap.
    if args.language != "auto" and LANGUAGE.fullmatch(args.language) is None:
        return _fail("bad_language")
    language = None if args.language == "auto" else args.language
    for code in (validate_media_file(args.media), validate_model_file(args.model),
                 validate_output_dir(args.output_dir),
                 validate_whisper_cli(args.whisper_cli)):
        if code:
            return _fail(code)
    if not os.path.isfile(args.ffmpeg) or not os.access(args.ffmpeg, os.X_OK):
        return _fail("bad_decoder")
    decoder = FfmpegDecoder(args.media, args.ffmpeg)
    try:
        windows = [measure_window(decoder, args.whisper_cli, args.model,
                                  position, args.window_ms, language,
                                  args.output_dir, ordinal)
                   for ordinal, position in enumerate(positions)]
    except MeasureError as error:
        return _fail(error.code)             # short code only: never a path
    try:
        payload = json.dumps({
            "ok": True, "window_ms": args.window_ms,
            "position_count": len(windows),
            "skipped_windows": sum(w["cli_skipped"] for w in windows),
            "zero_timing_windows": sum(w["cli_timing_zero"] for w in windows),
            "empty_decode_windows": sum(w["empty_decode"] for w in windows),
            "zero_pcm_windows": sum(w["zero_pcm"] for w in windows),
            "max_decode_ms": max(w["decode_ms"] for w in windows),
            "max_cli_wall_ms": max((w["cli_wall_ms"] or 0.0) for w in windows),
            "windows": windows,
        }, separators=(",", ":"), allow_nan=False)
    except ValueError:                       # pragma: no cover - defensive
        return _fail("metrics_not_serializable")
    print(payload)
    return 0

if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())