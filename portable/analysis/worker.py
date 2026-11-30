#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional real offline ASR worker for Portable Next.

Two explicitly selected backends share one protocol: Faster-Whisper (default)
and a local whisper.cpp CLI. Standard library only, except that Faster-Whisper
(and its NumPy dependency) is imported lazily *only* when this CLI is started
explicitly for the default backend — never on the whisper.cpp path. Nothing
here reads settings, HOME, Qt, receiver services or production models; every
input comes from explicit command-line flags, and every request carries its own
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
              "eof": bool, "error": short code | null,
              "retry_window_ms": int (optional, only next to
                "native_context_required")}

The worker never trusts an ACK against the player: it reports the interval it
actually decoded. The host Rust controller gates hold release.

The one known optional response extension is the native boundary retry hint:
when the whisper.cpp backend's well-formed integer speech offsets need more
actual audio than the requested window, the worker answers a graceful error
with ``retry_window_ms`` (bounded 2000..20000, strictly above the requested
window) instead of a cue, a clamped time or a fake coverage claim. The host
may re-request with that window; every other error keeps the fixed schema.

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
BACKENDS = ("faster-whisper", "whisper-cpp")  # Explicit --backend only
NATIVE_TIMEOUT_S = 120.0                # Hard ceiling per whisper.cpp request
NATIVE_OUTPUT_LIMIT = 1024 * 1024       # JSON bounded before any loads
NATIVE_PIPE_LIMIT = 64 * 1024           # Bounded stdout/stderr drain, discarded
NATIVE_EXIT_WAIT_S = 10.0               # Bounded wait after pipe EOF
NATIVE_MAX_ENTRIES = 1024               # Pinned-shape bound on transcription
NATIVE_JSON_SUFFIX = ".json"            # Appended by whisper.cpp to the -of base
NON_SPEECH_MARKER = "[BLANK_AUDIO]"     # whisper.cpp padding, never spoken text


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


def validate_backend(backend: str | None) -> str | None:
    """Only the explicit CLI selection: never env, PATH or owner settings."""
    return None if backend in BACKENDS else "bad_backend"


def validate_whisper_cli(path: str | None) -> str | None:
    """Validate the explicit local whisper.cpp executable (native, required)."""
    if not isinstance(path, str) or not path or len(path) > 1024:
        return "bad_whisper_cli"
    if "://" in path:
        return "bad_whisper_cli"
    if not os.path.isfile(path) or not os.access(path, os.X_OK):
        return "bad_whisper_cli"
    return None


def validate_model_file(path: str | None) -> str | None:
    """The whisper.cpp backend takes an explicit existing regular file."""
    if not isinstance(path, str) or not path or len(path) > 1024:
        return "bad_model"
    if "://" in path or path in ("-", "/dev/stdin", "/dev/stdout", "/dev/stderr"):
        return "bad_model"
    if not os.path.isfile(path) or not os.access(path, os.R_OK):
        return "bad_model"
    return None


def whisper_entry(entry: object) -> tuple[float, float, str]:
    """One pinned whisper.cpp transcription entry, strictly typed.

    A real ``-oj`` run reports
    ``{"offsets": {"from": <ms>, "to": <ms>}, "text": <str>}``. The reported
    offsets are used exactly as they are, converted to the seconds tuples the
    worker's window validation expects: no offset or duration is invented, and
    strict integer typing rejects booleans, floats and numeric strings before
    any conversion.
    """
    # Real CLI output also includes display timestamps (and, with -ojf,
    # tokens). Those bounded metadata fields do not replace numeric offsets.
    if (not isinstance(entry, dict) or not {"offsets", "text"}.issubset(entry)
            or not set(entry).issubset({"offsets", "text", "timestamps", "tokens"})):
        raise BackendError("bad_timestamps")
    offsets = entry["offsets"]
    if not isinstance(offsets, dict) or set(offsets) != {"from", "to"}:
        raise BackendError("bad_timestamps")
    start_ms = offsets["from"]
    end_ms = offsets["to"]
    # ``type(...) is int``, not isinstance: bool is an int subclass here.
    for value in (start_ms, end_ms):
        if type(value) is not int or not 0 <= value <= U64_MAX:
            raise BackendError("bad_timestamps")
    if end_ms < start_ms:
        raise BackendError("bad_timestamps")
    text = entry["text"]
    if not isinstance(text, str):
        raise BackendError("bad_text")
    return start_ms / 1000.0, end_ms / 1000.0, text


def is_non_speech_marker(text: str) -> bool:
    """Exactly the known whisper.cpp non-speech marker, whitespace-trimmed.

    Matching is exact only: no prefix, no regex and no generic text dropping —
    every other string, including a marker prefix inside real speech, stays
    spoken text for the worker.
    """
    return text.strip() == NON_SPEECH_MARKER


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


def _drain_pipe(pipe, limit: int) -> threading.Thread:
    """Start one bounded drain thread: read to EOF, discard, never echo."""

    def drain() -> None:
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
            if total > limit:
                total = limit  # keep draining, stop counting (bounded memory)

    thread = threading.Thread(target=drain, daemon=True)
    thread.start()
    return thread


class WhisperCppBackend:
    """Explicit local whisper.cpp CLI on an owner-selected existing model.

    Selected only by ``--backend whisper-cpp`` together with an explicit
    ``--whisper-cli``: nothing is auto-detected, no environment is read and
    Faster-Whisper is never imported on this path. Every request invokes the
    CLI with ``-ng`` (CPU only); ``--device cuda`` is rejected explicitly at
    startup instead of silently switching to something the CLI can do. Each
    request owns one bounded child process and one owned temporary output
    directory, both released on every exit path, and the JSON output file is
    strictly bounded and strictly parsed before any of it reaches the worker.
    """

    def __init__(self, cli: str, model: str,
                 timeout_s: float = NATIVE_TIMEOUT_S,
                 output_limit: int = NATIVE_OUTPUT_LIMIT,
                 exit_wait_s: float = NATIVE_EXIT_WAIT_S) -> None:
        error = validate_whisper_cli(cli)
        if error:
            raise BackendError(error)
        error = validate_model_file(model)
        if error:
            raise BackendError(error)
        self.cli = cli
        self.model = model
        self.timeout_s = timeout_s
        self.output_limit = output_limit
        self.exit_wait_s = exit_wait_s

    def transcribe(self, wav_path: str, language: str | None):
        """Yield ``(start_s, end_s, text)`` parsed from one pinned CLI run."""
        tree = tempfile.mkdtemp(prefix="tihulu-asr-native-")
        base = os.path.join(tree, "whisper")   # the CLI's own -of output base
        argv = [self.cli, "-m", self.model, "-f", wav_path,
                "-oj", "-of", base, "-ng"]
        if language is not None:
            argv += ["-l", language]
        try:
            if self._run(argv):
                raise BackendError("whisper_failed")
            yield from self._parse(base + NATIVE_JSON_SUFFIX)
        finally:
            shutil.rmtree(tree, ignore_errors=True)  # owned temp cleanup

    def _run(self, argv: list[str]) -> int:
        """Run one owned whisper CLI request; never leaks the child or pipes.

        Same bounded pattern as the decoder: two bounded reader *threads* that
        drain and discard plus a deadline in the owner thread, so a platform
        that cannot register a pipe still leaks nothing. On normal pipe EOF
        the child is first given a bounded moment to report its exit status;
        only a timeout kills it. Every failure path terminates, kills, waits
        and closes before returning.
        """
        try:
            process = subprocess.Popen(
                argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, close_fds=True,
            )
        except OSError as exc:
            raise BackendError("whisper_failed") from exc
        threads: list[threading.Thread] = []
        try:
            threads.append(_drain_pipe(process.stdout, NATIVE_PIPE_LIMIT))
            threads.append(_drain_pipe(process.stderr, NATIVE_PIPE_LIMIT))
        except Exception:
            self._reap(process)  # partial thread start: unstarted, never joined
            raise BackendError("whisper_failed") from None
        deadline = time.monotonic() + self.timeout_s
        try:
            while any(thread.is_alive() for thread in threads):
                if time.monotonic() >= deadline:
                    raise BackendError("whisper_timeout")
                for thread in threads:
                    thread.join(0.02)
            # Pipe EOF: give a finishing child a bounded window to report its
            # exit status; only silence past it terminates and kills it.
            try:
                returncode = process.wait(timeout=min(
                    self.exit_wait_s, max(0.0, deadline - time.monotonic())))
            except subprocess.TimeoutExpired:
                raise BackendError("whisper_timeout") from None
            return returncode
        except Exception:
            self._reap(process)
            raise
        finally:
            for pipe in (process.stdout, process.stderr):
                if pipe is not None:
                    try:
                        pipe.close()
                    except OSError:
                        pass
            for thread in threads:
                if thread.ident is not None:
                    thread.join(0.1)  # bounded, including partial thread start

    @staticmethod
    def _reap(process: subprocess.Popen) -> None:
        """Owned cleanup on every failure path: terminate, kill, wait, close."""
        if process.poll() is None:
            try:
                process.terminate()
            except OSError:
                pass
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:  # pragma: no cover - defensive
                try:
                    process.kill()
                except OSError:
                    pass
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:  # pragma: no cover
                    pass
        for pipe in (process.stdout, process.stderr):
            if pipe is not None:
                try:
                    pipe.close()
                except OSError:
                    pass

    def _parse(self, json_path: str):
        """Strictly parse the pinned ``-oj`` output; never invent anything."""
        try:
            size = os.path.getsize(json_path)
        except OSError as exc:
            raise BackendError("whisper_output") from exc
        if size > self.output_limit:
            raise BackendError("whisper_output")   # bounded before any loads
        try:
            with open(json_path, "r", encoding="utf-8") as handle:
                document = json.load(handle)
        except (OSError, ValueError) as exc:
            raise BackendError("whisper_output") from exc
        if not isinstance(document, dict):
            raise BackendError("whisper_output")
        entries = document.get("transcription")
        if not isinstance(entries, list):
            raise BackendError("whisper_output")
        for index, entry in enumerate(entries):
            if index >= NATIVE_MAX_ENTRIES:
                raise BackendError("whisper_output")
            start_s, end_s, text = whisper_entry(entry)
            if is_non_speech_marker(text):
                # Padding, not spoken text. Strict shape/type/order validation
                # already ran above, so an invalid marker entry still fails;
                # a valid one yields no cue and no speech timestamp error (its
                # padding window may exceed the decoded length), and no
                # timestamp is clamped or invented here.
                continue
            yield start_s, end_s, text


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
                   identity: dict | None = None,
                   retry_window_ms: int | None = None) -> dict:
    response = {
        "ok": False,
        "request_id": request_id,
        "identity": identity,
        "analyzed_start_ms": "0",
        "analyzed_end_ms": "0",
        "cues": [],
        "eof": False,
        "error": code,
    }
    if retry_window_ms is not None:
        # Fail closed: an invalid hint is never emitted. Type and range are
        # enforced here; the strictly-above-the-request bound is enforced by
        # the caller, and the session re-checks both on the way in.
        if type(retry_window_ms) is not int or not (
                WINDOW_MS_MIN <= retry_window_ms <= WINDOW_MS_MAX):
            raise WorkerError("bad_request")
        response["retry_window_ms"] = retry_window_ms
    return response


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
        if not any(pcm):
            # Exact digital zero across the whole decoded window: skip inference
            # outright. Proven cause: real CPU runs on inter-chapter silence
            # hallucinate text whose offsets then fail window validation
            # (bad_timestamps). This is exact equality to zero only — never an
            # amplitude threshold, VAD heuristic or quiet-speech drop — and the
            # coverage/EOF below stay the actual decoded values, so a fully
            # decoded window never claims EOF.
            return cue_response(request_id, identity, position_ms, pcm, window, ())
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
            hint = self._native_retry_hint(segments, window, pcm)
            if hint is not None:
                try:
                    return error_response("native_context_required",
                                          request_id, identity,
                                          retry_window_ms=hint)
                except WorkerError:
                    pass  # fail closed: an invalid hint is never emitted
            return error_response(exc.code, request_id, identity)

    def _native_retry_hint(self, segments, window_ms: int,
                           decoded_pcm: bytes) -> int | None:
        """Bounded native boundary hint, or ``None`` when no hint applies.

        Native-only: well-formed integer ordinary-speech offsets that need
        more actual audio than the requested window, and only when the decode
        ran to the full window (a short EOF has no further audio to fetch, so
        it keeps the honest ``bad_timestamps``). The hint never emits a cue
        and never relaxes the strict validation that produced the error.
        """
        if not isinstance(self.backend, WhisperCppBackend):
            return None
        decoded_ms = len(decoded_pcm) // 2 * 1000 // SAMPLE_RATE
        if decoded_ms < window_ms:
            return None              # short EOF: no further audio exists
        needed_ms = 0
        for segment in segments:
            start_s, end_s, text = segment
            if (not isinstance(text, str) or is_non_speech_marker(text)
                    or not text.strip()):
                continue              # padding/empty entries never become cues
            if end_s <= start_s:
                continue              # zero-length speech is not a hint case
            needed_ms = max(needed_ms, int(round(end_s * 1000)))
        if needed_ms <= window_ms or needed_ms > WINDOW_MS_MAX:
            return None
        return needed_ms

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
        description="Explicit offline ASR window worker: Faster-Whisper "
                    "(default) or whisper.cpp (stdin/stdout JSON lines).",
    )
    parser.add_argument("--media", required=True,
                        help="explicit local media file to analyze")
    parser.add_argument("--model", required=True,
                        help="explicit existing local model directory "
                             "(faster-whisper, default) or GGML model file "
                             "(whisper-cpp)")
    parser.add_argument("--backend", default="faster-whisper",
                        choices=list(BACKENDS),
                        help="faster-whisper (default, lazy import at start) "
                             "or whisper-cpp (explicit local CLI)")
    parser.add_argument("--whisper-cli", default=None,
                        help="required with --backend whisper-cpp: explicit "
                             "local whisper.cpp executable; never looked up")
    parser.add_argument("--device", default="cpu", choices=list(DEVICES),
                        help="cpu (default, int8) or cuda (explicit)")
    parser.add_argument("--ffmpeg", default=None,
                        help="explicit local ffmpeg executable (default: PATH lookup)")
    args = parser.parse_args(argv)

    error = validate_media_file(args.media)
    if error:
        return startup_error(error)
    error = validate_backend(args.backend)
    if error:
        return startup_error(error)
    if args.backend == "whisper-cpp":
        # Native initial support is CPU only: cuda is rejected explicitly
        # instead of silently switching to something the CLI can do.
        if args.device != "cpu":
            return startup_error("bad_device")
        error = validate_whisper_cli(args.whisper_cli)
        if error:
            return startup_error(error)
        error = validate_model_file(args.model)
        if error:
            return startup_error(error)
        try:
            backend = WhisperCppBackend(args.whisper_cli, args.model)
        except WorkerError as exc:
            return startup_error(exc.code)
    else:
        error = validate_model_dir(args.model)
        if error:
            return startup_error(error)
        try:
            backend = load_backend(args.model, args.device)  # lazy import here
        except WorkerError as exc:
            return startup_error(exc.code)
    error = validate_device(args.device)
    if error:
        return startup_error(error)
    try:
        ffmpeg = resolve_decoder(args.ffmpeg)
    except DecoderError as exc:
        return startup_error(exc.code)

    worker = Worker(backend, FfmpegDecoder(args.media, ffmpeg))
    try:
        worker.serve(sys.stdin.buffer, sys.stdout)
    except WorkerStop:
        return 2  # oversized line terminated the worker explicitly
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
