#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional real offline Faster-Whisper ASR worker for Portable Next.

Standard library only, except that Faster-Whisper (and its NumPy dependency)
is imported lazily *only* when this CLI is started explicitly. Nothing here
reads settings, HOME, Qt, receiver services or production models; every input
comes from explicit command-line flags, and every request carries its own
session identity.

Protocol (one JSON object per line on stdin, one JSON response per line on
stdout):

    request  {"request_id": "decimal u32 string",
              "identity": {"media": u64 str, "epoch": u64 str,
                           "revision": u64 str, "generation": u64 str},
              "position_ms": decimal string,
              "window_ms": int 2000..20000,
              "source": "auto" | short language code}
    response {"ok": bool, "request_id": ..., "identity": ...,
              "analyzed_start_ms": str, "analyzed_end_ms": str,
              "cues": [{"start_ms": str, "end_ms": str, "text": str}],
              "eof": bool, "error": short code | null}

The worker never trusts an ACK against the player: it reports the interval it
actually decoded. The host Rust controller gates hold release.

Cancellation: one worker process per analysis generation. The host terminates
its own worker to cancel; stdin cannot cancel an in-flight inference.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave

SAMPLE_RATE = 16000                      # Mono s16le PCM, Whisper's rate
WINDOW_MS_MIN = 2_000
WINDOW_MS_MAX = 20_000
POSITION_MS_MAX = 6 * 3600 * 1000        # 0..6 hours
MAX_LINE_BYTES = 4096                    # Input cap, checked before buffering
DECODE_TIMEOUT_S = 40.0                  # Hard ceiling per decode
DECODE_OUTPUT_LIMIT = 640 * 1024         # Bounded decode output (640 KiB)
DECODE_STDERR_LIMIT = 4096               # stderr is drained, never echoed
DECODE_EXIT_WAIT_S = 10.0                # Bounded wait after pipe EOF
MAX_COUNTER_DIGITS = 20                  # Length guard before any int parse
U64_MAX = 2 ** 64 - 1
MAX_CUES = 64                            # Bounded cue count per response
MAX_CUE_TEXT_BYTES = 400                 # Bounded text per cue
DECIMALS = re.compile(r"[0-9]+")
LANGUAGE = re.compile(r"[a-z]{2,3}")
DEVICES = ("cpu", "cuda")
CPU_COMPUTE_TYPE = "int8"                # Fixed config; no GPU probing
CUDA_COMPUTE_TYPE = "float16"
READ_CHUNK = 65536


class WorkerError(Exception):
    """A graceful, code-only failure (never carries a raw path)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class WorkerStop(Exception):
    """Raised when an oversized line terminates the worker explicitly."""


class DecoderError(WorkerError):
    pass


class BackendError(WorkerError):
    pass


class BackendUnavailable(BackendError):
    def __init__(self) -> None:
        super().__init__("no_backend")


# --------------------------------------------------------------------------
# Strict validation helpers (reject before any expensive work)
# --------------------------------------------------------------------------

def decimal_str(value: object) -> bool:
    """A JSON string of ASCII digits only (no sign, spaces, or other text)."""
    return isinstance(value, str) and DECIMALS.fullmatch(value) is not None


def u64_str(value: object) -> bool:
    """Digit-only string within u64 range; length is checked before parsing."""
    return (isinstance(value, str) and 1 <= len(value) <= MAX_COUNTER_DIGITS
            and DECIMALS.fullmatch(value) is not None and int(value) <= U64_MAX)


def u32_str(value: object) -> bool:
    """Digit-only string within u32 range; length is checked before parsing."""
    return (isinstance(value, str) and 1 <= len(value) <= 10
            and DECIMALS.fullmatch(value) is not None
            and int(value) <= 2 ** 32 - 1)


def position_str(value: object) -> bool:
    """Digit-only media position within the 6-hour bound, length-guarded."""
    return (isinstance(value, str) and 1 <= len(value) <= MAX_COUNTER_DIGITS
            and DECIMALS.fullmatch(value) is not None
            and int(value) <= POSITION_MS_MAX)


def valid_source(value: object) -> bool:
    return value == "auto" or (
        isinstance(value, str) and LANGUAGE.fullmatch(value) is not None
    )


def validate_media_file(path: str | None) -> str | None:
    """Strict local media validation; URLs, stdin and directories are rejected."""
    if not isinstance(path, str) or not path or len(path) > 1024:
        return "bad_media"
    if "://" in path or path in ("-", "/dev/stdin", "/dev/stdout", "/dev/stderr"):
        return "bad_media"
    if not os.path.isfile(path) or not os.access(path, os.R_OK):
        return "bad_media"
    return None


def validate_executable(path: str | None) -> str | None:
    """Validate an explicit local decoder executable."""
    if not isinstance(path, str) or not path or len(path) > 1024:
        return "bad_decoder"
    if "://" in path:
        return "bad_decoder"
    if not os.path.isfile(path) or not os.access(path, os.X_OK):
        return "bad_decoder"
    return None


def validate_model_dir(path: str | None) -> str | None:
    if not isinstance(path, str) or not path or len(path) > 1024:
        return "bad_model"
    if "://" in path:
        return "bad_model"
    if not os.path.isdir(path):
        return "bad_model"
    return None


def validate_device(device: str | None) -> str | None:
    return None if device in DEVICES else "bad_device"


# --------------------------------------------------------------------------
# Decoder: explicit ffmpeg, bounded output, owned process cleanup
# --------------------------------------------------------------------------

class FfmpegDecoder:
    """Decode one ``[position, position+window)`` slice to in-RAM PCM.

    Cross-platform by design: two bounded reader *threads* (stdout, stderr)
    plus a deadline in the owner thread. No selector/pipe registration is
    attempted, so a platform that cannot register a pipe leaks nothing — the
    spawned child is always reaped on every exit path. On normal pipe EOF the
    child is given a bounded moment to report its exit status before any
    kill is considered, so a successfully finishing ffmpeg is never killed
    into a spurious ``decoder_failed``.
    """

    def __init__(self, media: str, ffmpeg: str, timeout_s: float = DECODE_TIMEOUT_S,
                 output_limit: int = DECODE_OUTPUT_LIMIT,
                 exit_wait_s: float = DECODE_EXIT_WAIT_S) -> None:
        self.media = media
        self.ffmpeg = ffmpeg
        self.timeout_s = timeout_s
        self.output_limit = output_limit
        self.exit_wait_s = exit_wait_s

    def decode(self, position_ms: int, window_ms: int) -> bytes:
        start = position_ms / 1000.0
        duration = window_ms / 1000.0
        argv = [
            # Offline by flag: a local playlist must not silently fetch HTTP.
            self.ffmpeg, "-nostdin", "-v", "error",
            "-protocol_whitelist", "file,pipe",
            "-ss", f"{start:.3f}", "-t", f"{duration:.3f}",
            "-i", self.media,
            "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1",
        ]
        try:
            process = subprocess.Popen(
                argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, close_fds=True,
            )
        except OSError as exc:
            raise DecoderError("decoder_failed") from exc
        chunks: list[bytes] = []
        overflow = threading.Event()

        def pump(pipe, sink: list[bytes] | None) -> None:
            """Read one pipe to EOF, bounding its total size."""
            total = 0
            fileno = pipe.fileno()
            while True:
                try:
                    data = os.read(fileno, READ_CHUNK)
                except OSError:
                    break
                if not data:
                    break
                total += len(data)
                if sink is None:
                    if total > DECODE_STDERR_LIMIT:
                        total = DECODE_STDERR_LIMIT  # keep draining, stop counting
                    continue
                if total > self.output_limit:
                    overflow.set()
                    break
                sink.append(data)

        out_thread = threading.Thread(
            target=pump, args=(process.stdout, chunks), daemon=True)
        err_thread = threading.Thread(
            target=pump, args=(process.stderr, None), daemon=True)
        try:
            out_thread.start()
            err_thread.start()
            deadline = time.monotonic() + self.timeout_s
            while out_thread.is_alive() or err_thread.is_alive():
                if overflow.is_set():
                    raise DecoderError("decoder_output")
                if time.monotonic() >= deadline:
                    raise DecoderError("decoder_timeout")
                out_thread.join(0.02)
                err_thread.join(0.02)
            if overflow.is_set():
                raise DecoderError("decoder_output")
            # Pipe EOF: give a finishing child a bounded window to report its
            # exit status. Only a child that stays silent past it is killed.
            try:
                returncode = process.wait(
                    timeout=min(self.exit_wait_s, max(0.0, deadline - time.monotonic()))
                )
            except subprocess.TimeoutExpired:
                self._reap(process)
                raise DecoderError("decoder_timeout") from None
            if returncode:
                raise DecoderError("decoder_failed")
            return b"".join(chunks)
        except DecoderError:
            self._reap(process)
            raise
        except Exception:
            self._reap(process)
            raise DecoderError("decoder_failed") from None
        finally:
            for pipe in (process.stdout, process.stderr):
                if pipe is not None:
                    try:
                        pipe.close()
                    except OSError:
                        pass
            for thread in (out_thread, err_thread):
                if thread.ident is not None:
                    thread.join(0.1)  # bounded, including partial thread-start failure

    @staticmethod
    def _reap(process: subprocess.Popen) -> None:
        """Owned cleanup on every failure path: kill, reap, close pipes."""
        if process.poll() is None:
            process.kill()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:  # pragma: no cover - defensive
            process.kill()
            process.wait()
        for pipe in (process.stdout, process.stderr):
            if pipe is not None:
                try:
                    pipe.close()
                except OSError:
                    pass


# --------------------------------------------------------------------------
# Backend: real Faster-Whisper (lazily imported) or an injected stub
# --------------------------------------------------------------------------

class FasterWhisperBackend:
    """Real offline Faster-Whisper on an explicit existing local model."""

    def __init__(self, model: str, device: str) -> None:
        try:
            from faster_whisper import WhisperModel  # lazy: worker CLI only
        except Exception as exc:  # ImportError or a broken install
            raise BackendUnavailable() from exc
        compute_type = CPU_COMPUTE_TYPE if device == "cpu" else CUDA_COMPUTE_TYPE
        try:
            self._model = WhisperModel(
                model, device=device, compute_type=compute_type,
                local_files_only=True,
            )
        except Exception as exc:
            raise BackendError("model_error") from exc

    def transcribe(self, wav_path: str, language: str | None):
        """Yield ``(start_s, end_s, text)`` relative to the decoded window."""
        segments, _info = self._model.transcribe(
            wav_path, language=language, beam_size=3, vad_filter=True,
        )
        for segment in segments:  # lazily decoded; iterate to completion
            yield float(segment.start), float(segment.end), str(segment.text)


class StubBackend:
    """Test-only backend: clearly stubbed, never used in production."""

    def __init__(self, segments=(), error: str | None = None) -> None:
        self._segments = list(segments)
        self._error = error
        self.calls: list[tuple[str, str | None]] = []

    def transcribe(self, wav_path: str, language: str | None):
        self.calls.append((wav_path, language))
        if self._error:
            raise RuntimeError(self._error)
        return list(self._segments)


def load_backend(model: str, device: str):  # pragma: no cover - real path
    """Load the real backend; imports Faster-Whisper only at worker start."""
    return FasterWhisperBackend(model, device)


def resolve_decoder(ffmpeg: str | None) -> str:
    """Explicit local executable, or the validated PATH default name."""
    if ffmpeg is None:
        found = shutil.which("ffmpeg")
        if found is None:
            raise DecoderError("no_decoder")
        return found
    error = validate_executable(ffmpeg)
    if error:
        raise DecoderError(error)
    return ffmpeg


# --------------------------------------------------------------------------
# Response construction
# --------------------------------------------------------------------------

def _identity_echo(identity: dict) -> dict:
    return {key: identity[key] for key in ("media", "epoch", "revision", "generation")}


def error_response(code: str, request_id: str | None = None,
                   identity: dict | None = None) -> dict:
    return {
        "ok": False,
        "request_id": request_id,
        "identity": identity,
        "analyzed_start_ms": "0",
        "analyzed_end_ms": "0",
        "cues": [],
        "eof": False,
        "error": code,
    }


def cue_response(request_id: str, identity: dict, position_ms: int,
                 decoded_pcm: bytes, window_ms: int, segments) -> dict:
    """Map backend segments onto absolute media time; reject bad timestamps."""
    decoded_frames = len(decoded_pcm) // 2
    decoded_seconds = decoded_frames / SAMPLE_RATE
    tolerance_s = 0.001  # segment rounding may sit one sample past the audio
    cues: list[dict] = []
    for segment in segments:
        if len(cues) >= MAX_CUES:
            break  # bounded; the remainder is dropped, never unbounded
        try:
            start_s, end_s, text = segment
            start_s = float(start_s)
            end_s = float(end_s)
        except (TypeError, ValueError) as exc:
            raise BackendError("bad_timestamps") from exc
        if not (math.isfinite(start_s) and math.isfinite(end_s)):
            raise BackendError("bad_timestamps")
        if start_s < 0.0 or end_s < start_s or end_s > decoded_seconds + tolerance_s:
            raise BackendError("bad_timestamps")
        start_ms = position_ms + int(round(start_s * 1000))
        end_ms = position_ms + int(round(end_s * 1000))
        if end_ms <= start_ms:
            raise BackendError("bad_timestamps")
        if not isinstance(text, str):
            raise BackendError("bad_text")
        text = text.strip()
        if not text:
            continue  # silence/empty segment: no cue, not an error
        encoded = text.encode("utf-8")[:MAX_CUE_TEXT_BYTES]
        cues.append({
            "start_ms": str(start_ms),
            "end_ms": str(end_ms),
            "text": encoded.decode("utf-8", "ignore"),
        })
    decoded_ms = int(round(decoded_seconds * 1000))
    return {
        "ok": True,
        "request_id": request_id,
        "identity": _identity_echo(identity),
        "analyzed_start_ms": str(position_ms),
        "analyzed_end_ms": str(position_ms + decoded_ms),
        "cues": cues,
        "eof": decoded_ms < window_ms,
        "error": None,
    }


# --------------------------------------------------------------------------
# Worker
# --------------------------------------------------------------------------

class Worker:
    """One worker process serves one explicit media file for its lifetime."""

    def __init__(self, backend, decoder: FfmpegDecoder) -> None:
        self.backend = backend
        self.decoder = decoder

    def handle_line(self, line: str) -> dict:
        try:
            payload = json.loads(line)
        except (ValueError, TypeError):
            return error_response("bad_json")
        if not isinstance(payload, dict):
            return error_response("bad_request")
        if set(payload) != {
                "request_id", "identity", "position_ms", "window_ms", "source"}:
            return error_response("bad_request")
        request_id = payload["request_id"]
        if not u32_str(request_id):
            return error_response("bad_request")
        identity_in = payload["identity"]
        if not isinstance(identity_in, dict) or set(identity_in) != {
                "media", "epoch", "revision", "generation"}:
            return error_response("bad_identity", request_id)
        for key in ("media", "epoch", "revision", "generation"):
            if not u64_str(identity_in[key]):
                return error_response("bad_identity", request_id)
        position = payload["position_ms"]
        if not position_str(position):
            return error_response("bad_position", request_id)
        position_ms = int(position)
        window = payload["window_ms"]
        if type(window) is not int or not WINDOW_MS_MIN <= window <= WINDOW_MS_MAX:
            return error_response("bad_window", request_id)
        source = payload["source"]
        if not valid_source(source):
            return error_response("bad_source", request_id)
        # Identity is copied only after every check above passed.
        identity = _identity_echo(identity_in)
        # Decode only now: malformed requests never reach ffmpeg or the model.
        try:
            pcm = self.decoder.decode(position_ms, window)
        except DecoderError as exc:
            return error_response(exc.code, request_id, identity)
        if not pcm:
            return cue_response(request_id, identity, position_ms, b"", window, ())
        try:
            with tempfile.TemporaryDirectory(prefix="tihulu-asr-") as tmp:
                wav_path = os.path.join(tmp, "window.wav")
                _write_wav(pcm, wav_path)
                segments = list(self.backend.transcribe(
                    wav_path, None if source == "auto" else source))
        except WorkerError as exc:
            return error_response(exc.code, request_id, identity)
        except Exception:
            return error_response("backend_error", request_id, identity)
        try:
            return cue_response(request_id, identity, position_ms, pcm, window, segments)
        except WorkerError as exc:
            return error_response(exc.code, request_id, identity)

    def serve(self, stream_in, stream_out) -> None:
        """Read bounded lines, answer one JSON line each, stop on oversize."""
        while True:
            # Read one byte more than the cap plus room for the newline, so a
            # line of exactly MAX_LINE_BYTES content bytes is still accepted
            # and anything larger is provably truncated here.
            raw = stream_in.readline(MAX_LINE_BYTES + 2)
            if not raw:
                return  # EOF exits cleanly
            if raw.endswith(b"\n"):
                content = raw[:-1]
            else:
                content = raw  # final line without a trailing newline
            if len(content) > MAX_LINE_BYTES:
                # Reject explicitly and stop; leftovers are never drained.
                raise WorkerStop(self._respond(
                    stream_out, error_response("bad_line")))
            self._respond(stream_out, self.handle_line(_decode(content)))

    def _respond(self, stream_out, response: dict) -> None:
        stream_out.write(json.dumps(response) + "\n")
        stream_out.flush()


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return "\ufffd"  # guaranteed json.loads failure -> bad_json


def _write_wav(pcm: bytes, path: str) -> None:
    with wave.open(path, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(SAMPLE_RATE)
        handle.writeframes(pcm)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def startup_error(code: str) -> int:
    sys.stdout.write(json.dumps(error_response(code)) + "\n")
    sys.stdout.flush()
    return 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tihulu-asr-worker",
        description="Explicit offline Faster-Whisper window worker "
                    "(stdin/stdout JSON lines).",
    )
    parser.add_argument("--media", required=True,
                        help="explicit local media file to analyze")
    parser.add_argument("--model", required=True,
                        help="explicit existing local model directory")
    parser.add_argument("--device", default="cpu", choices=list(DEVICES),
                        help="cpu (default, int8) or cuda (explicit)")
    parser.add_argument("--ffmpeg", default=None,
                        help="explicit local ffmpeg executable (default: PATH lookup)")
    args = parser.parse_args(argv)

    error = validate_media_file(args.media)
    if error:
        return startup_error(error)
    error = validate_model_dir(args.model)
    if error:
        return startup_error(error)
    error = validate_device(args.device)
    if error:
        return startup_error(error)
    try:
        ffmpeg = resolve_decoder(args.ffmpeg)
    except DecoderError as exc:
        return startup_error(exc.code)
    try:
        backend = load_backend(args.model, args.device)  # lazy import here
    except WorkerError as exc:
        return startup_error(exc.code)

    worker = Worker(backend, FfmpegDecoder(args.media, ffmpeg))
    try:
        worker.serve(sys.stdin.buffer, sys.stdout)
    except WorkerStop:
        return 2  # oversized line terminated the worker explicitly
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
