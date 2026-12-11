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

Whole-file mode (``--full --filepath FILE --identity media,epoch,revision,
generation``) is a SEPARATE, explicitly user-triggered CLI mode with no stdin
protocol: it streams the ENTIRE existing local file once, before playback, in
bounded chunks, writing one fixed-schema response line per chunk to stdout with
real decoded coverage and real absolute cue timestamps. The worker accumulates
nothing: each line is flushed and dropped, so total memory stays bounded by one
chunk, and the pass stops on the first short (EOF) chunk, on the bounded chunk
cap, on the first graceful error, or on cancellation (SIGTERM). It never
re-arms, never retries, never auto-starts and never touches the network.

The worker never trusts an ACK against the player: it reports the interval it
actually decoded. The host Rust controller gates hold release.

The one known optional response extension is the native boundary retry hint:
when the whisper.cpp backend's well-formed integer speech offsets need more
actual audio than the requested window, the worker answers a graceful error
with ``retry_window_ms`` (bounded 2000..20000, strictly above the requested
window) instead of a cue, a clamped time or a fake coverage claim. The host
may re-request with that window; every other error keeps the fixed schema.

The second optional extension is *word-level timing* (``--word-times``,
native whisper-cpp CPU mode only, never a download and never the default
backend): the CLI's own per-segment tokens become a bounded, strictly
validated ``words`` list inside each cue, on the same absolute media clock as
that cue. It is purely additive — the cue's ``start_ms``/``end_ms``/``text``
keep their exact previous meaning, and an ordinary run without the flag emits
the frozen response shape above byte for byte. A word never invents or clamps
timing: it lies inside its own segment, it never overlaps an earlier word of
that segment, and anything malformed fails the whole request closed with the
existing ``bad_timestamps``/``bad_text`` codes instead of being repaired.

The third optional extension is *latency measurement* (``--latency``, valid
for BOTH backends, BOTH modes and BOTH devices, never a download and never
the default): every response of the windowed protocol and every chunk line of
the whole-file pass additionally carries three additive fields —
``decode_ms``/``infer_ms``/``total_ms``, decimal strings bounded to the u32
range. They are DURATIONS in whole milliseconds measured inside THIS owned
process against the absolute monotonic clock (``time.monotonic``), never a
wall clock and never a media position: ``decode_ms`` is the bounded decode,
``infer_ms`` the bounded inference, ``total_ms`` the whole handling of that
one response. Nothing is estimated, averaged, extrapolated or invented, and
no value is ever clamped upward into a claim: a response that ran no decode
reports a real ``decode_ms`` of ``"0"``. An ordinary run without the flag
emits the frozen response shape above byte for byte, and the flag never
changes the whisper.cpp argv, the cue mapping or any other field.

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
import signal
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
# Word-level timing is an ADDITIVE, explicitly selected extension of the
# existing cue: one bounded ``words`` list per segment, bounded both per
# segment and across the whole response. It appears only when the worker
# starts with the explicit ``--word-times`` flag, so every response of an
# ordinary run keeps the exact frozen shape above.
MAX_WORDS = 256                          # Bounded word count per response
MAX_WORDS_PER_SEGMENT = 64               # Bounded word count per segment
WORD_KEYS = {"start_ms", "end_ms", "text"}   # one word-level cue item
DECIMALS = re.compile(r"[0-9]+")
LANGUAGE = re.compile(r"[a-z]{2,3}")
DEVICES = ("cpu", "cuda")
IDENTITY_KEYS = ("media", "epoch", "revision", "generation")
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
# Whole-file mode: one bounded chunk fits the decoder output limit exactly
# (20 s of 16 kHz s16le is 640_000 bytes < 640 KiB), the chunk cap keeps a
# never-EOF decode bounded, and the whole pass is CPU only by explicit flag.
FULLFILE_CHUNK_MS = WINDOW_MS_MAX
MAX_FULL_CHUNKS = POSITION_MS_MAX // FULLFILE_CHUNK_MS + 1
CANCELLED_CODE = "cancelled"             # Owner cancellation: never a failure
U32_MAX = 2 ** 32 - 1
# The additive latency-measurement extension (the explicit ``--latency`` CLI
# flag, default OFF): three bounded DURATION fields per response, measured
# inside this owned process on the absolute monotonic clock, never a wall
# clock and never a media position. They are additive top-level keys, so an
# ordinary run keeps the frozen response shape byte for byte.
LATENCY_KEYS = ("decode_ms", "infer_ms", "total_ms")
LATENCY_KEY_SET = frozenset(LATENCY_KEYS)


def elapsed_ms(started: float) -> int:
    """Whole monotonic milliseconds since an absolute clock reading.

    The reading itself is ``time.monotonic()`` taken by the owner of the work,
    so the duration is measured inside ONE owned process and never against a
    wall clock. The result is bounded into the u32 range: a duration that
    would exceed it saturates at ``U32_MAX`` instead of wrapping or growing
    without bound.
    """
    value = int(round((time.monotonic() - started) * 1000))
    if value <= 0:
        return 0
    if value > U32_MAX:
        return U32_MAX
    return value


def bounded_ms(value: int) -> int:
    """One already-measured duration, bounded into the u32 range.

    A negative reading is impossible on a monotonic clock and an over-long one
    saturates at ``U32_MAX``: the published field is always a plain u32 decimal
    string, never a wrapped, negative or unbounded number.
    """
    if value <= 0:
        return 0
    if value > U32_MAX:
        return U32_MAX
    return int(value)


def latency_fields(decode_ms: int, infer_ms: int, started: float) -> dict:
    """The three bounded latency fields of ONE response, as decimal strings.

    ``decode_ms``/``infer_ms`` are the measured decode and inference durations
    (a real ``"0"`` when that stage never ran) and ``total_ms`` the elapsed
    handling of the whole response on the same absolute clock. Every value is
    bounded into the u32 range before it is emitted, so the published shape is
    fixed regardless of how long the work actually took.
    """
    return {
        "decode_ms": str(bounded_ms(decode_ms)),
        "infer_ms": str(bounded_ms(infer_ms)),
        "total_ms": str(elapsed_ms(started)),
    }


def with_latency(response: dict, measure: dict | None, started: float) -> dict:
    """Attach the bounded latency fields when explicitly enabled.

    ``measure`` carries this response's own ``decode_ms``/``infer_ms`` readings
    and is ``None`` on an ordinary run, which returns the response untouched —
    so the frozen shape is preserved byte for byte without the flag.
    """
    if measure is None:
        return response
    response.update(latency_fields(measure["decode_ms"], measure["infer_ms"],
                                   started))
    return response


class WorkerError(Exception):
    """A graceful, code-only failure (never carries a raw path)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class WorkerStop(Exception):
    """Raised when an oversized line terminates the worker explicitly."""


class ChildCancelled(Exception):
    """Owner cancellation, observed while waiting for a child's exit status.

    Raised by the shared bounded exit wait after both pipes already reached
    EOF: a child that closed its pipes and then lingers must be reaped by the
    cancellation, never by the bounded exit window. Each caller maps it to
    its own short-code error type.
    """


def _wait_child_exit(process: subprocess.Popen, *, timeout_s: float,
                     deadline: float, stopped=None) -> int:
    """Wait for an exited child in bounded slices, cancellation-aware.

    Polling in slices (instead of one unbounded ``wait``) keeps the owner's
    cancellation observable after pipe EOF and inside the bounded exit
    window. Raises ``ChildCancelled`` on cancellation and
    ``subprocess.TimeoutExpired`` at the window; both are mapped by the
    caller, and both leave the child to the caller's owned reap.
    """
    window_end = time.monotonic() + max(0.0, timeout_s)
    hard_end = min(window_end, deadline)
    while True:
        code = process.poll()
        if code is not None:
            return code
        if stopped is not None and stopped():
            raise ChildCancelled()
        if time.monotonic() >= hard_end:
            raise subprocess.TimeoutExpired(process.args, timeout_s)
        time.sleep(0.02)


class DecoderError(WorkerError):
    pass


class BackendError(WorkerError):
    pass


class AudioWindowExceeded(BackendError):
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


def parse_identity_argument(value: object) -> dict | None:
    """Exactly four comma-separated u64 decimal strings, or ``None``.

    The whole-file mode receives the host-captured session identity on the
    command line and echoes it unchanged on every chunk response, using the
    same ``u64_str`` length guard as the windowed identity validation. A
    missing, short, long, non-digit or out-of-range part never produces an
    identity.
    """
    if not isinstance(value, str):
        return None
    parts = value.split(",")
    if len(parts) != len(IDENTITY_KEYS):
        return None
    identity = {}
    for key, part in zip(IDENTITY_KEYS, parts):
        if not u64_str(part):
            return None
        identity[key] = part
    return identity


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


# The real whisper.cpp token shape (``--output-json-full``) adds the CLI's own
# display metadata (``id``, ``p``, ``t_dtw``) to the pinned numeric offsets.
# Those metadata fields never replace or widen the numeric timing source.
TOKEN_FIELDS = {"offsets", "text", "timestamps", "id", "p", "t_dtw"}


def whisper_word(token: object) -> tuple[float, float, str]:
    """One pinned whisper.cpp token entry, strictly typed.

    A word-level ``--output-json-full`` run reports
    ``{"offsets": {"from": <ms>, "to": <ms>}, "text": <str>, ...}`` per token,
    exactly like a segment entry. The reported offsets are used exactly as
    they are, converted to the seconds tuples the worker's window validation
    expects: no offset or duration is invented, and strict integer typing
    rejects booleans, floats and numeric strings before any conversion. A
    boolean is not an int here, and a token without the pinned offsets shape
    is rejected instead of guessed at.
    """
    if not isinstance(token, dict) or not {"offsets", "text"}.issubset(token):
        raise BackendError("bad_timestamps")
    if not set(token).issubset(TOKEN_FIELDS):
        raise BackendError("bad_timestamps")
    offsets = token["offsets"]
    if not isinstance(offsets, dict) or set(offsets) != {"from", "to"}:
        raise BackendError("bad_timestamps")
    start_ms = offsets["from"]
    end_ms = offsets["to"]
    for value in (start_ms, end_ms):
        if type(value) is not int or not 0 <= value <= U64_MAX:
            raise BackendError("bad_timestamps")
    if end_ms < start_ms:
        raise BackendError("bad_timestamps")
    text = token["text"]
    if not isinstance(text, str):
        raise BackendError("bad_text")
    return start_ms / 1000.0, end_ms / 1000.0, text


def whisper_words(entry: dict) -> tuple:
    """Require a bounded token list for each full-JSON segment."""
    tokens = entry.get("tokens")
    if not isinstance(tokens, list) or len(tokens) > NATIVE_MAX_ENTRIES:
        raise BackendError("bad_timestamps")
    return tuple(whisper_word(token) for token in tokens)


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
                 exit_wait_s: float = DECODE_EXIT_WAIT_S,
                 stop: threading.Event | None = None) -> None:
        self.media = media
        self.ffmpeg = ffmpeg
        self.timeout_s = timeout_s
        self.output_limit = output_limit
        self.exit_wait_s = exit_wait_s
        # Optional owner cancellation: when set, an in-flight child is reaped
        # and the decode fails with the CANCELLED_CODE instead of a timeout.
        self.stop = stop

    def _stopped(self) -> bool:
        return self.stop is not None and self.stop.is_set()

    def decode(self, position_ms: int, window_ms: int) -> bytes:
        if self._stopped():
            raise DecoderError(CANCELLED_CODE)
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
                if self._stopped():
                    # Owner cancellation: the child is reaped by the handler
                    # below (except DecoderError), never left running.
                    raise DecoderError(CANCELLED_CODE)
                if time.monotonic() >= deadline:
                    raise DecoderError("decoder_timeout")
                out_thread.join(0.02)
                err_thread.join(0.02)
            if overflow.is_set():
                raise DecoderError("decoder_output")
            # Pipe EOF: give a finishing child a bounded window to report its
            # exit status. Only a child that stays silent past it is killed,
            # and an owner cancellation reaps it even after the pipes closed.
            try:
                returncode = _wait_child_exit(
                    process, timeout_s=self.exit_wait_s, deadline=deadline,
                    stopped=self._stopped)
            except subprocess.TimeoutExpired:
                self._reap(process)
                raise DecoderError("decoder_timeout") from None
            except ChildCancelled:
                self._reap(process)
                raise DecoderError(CANCELLED_CODE) from None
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
                 exit_wait_s: float = NATIVE_EXIT_WAIT_S,
                 word_times: bool = False,
                 stop: threading.Event | None = None) -> None:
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
        # Explicit word-level timing: the CLI is asked for full JSON and
        # its own per-segment tokens become the ONLY source of word-level
        # cues. Nothing is aligned, interpolated or invented anywhere.
        self.word_times = bool(word_times)
        # Optional owner cancellation: an in-flight CLI child is terminated
        # and reaped exactly like any other failure path.
        self.stop = stop

    def _stopped(self) -> bool:
        return self.stop is not None and self.stop.is_set()

    def transcribe(self, wav_path: str, language: str | None):
        """Yield pinned segments from one owned CLI run.

        Yields ``(start_s, end_s, text)``; when word-level timing is explicitly
        selected each segment additionally carries its own validated word
        tokens ``(word_start_s, word_end_s, word_text)``.
        """
        tree = tempfile.mkdtemp(prefix="tihulu-asr-native-")
        base = os.path.join(tree, "whisper")   # the CLI's own -of output base
        argv = [self.cli, "-m", self.model, "-f", wav_path,
                "-ojf" if self.word_times else "-oj", "-of", base, "-ng"]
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
        if self._stopped():
            raise BackendError(CANCELLED_CODE)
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
                if self._stopped():
                    # Owner cancellation: the child is reaped by the handler
                    # below (except Exception -> _reap), never left running.
                    raise BackendError(CANCELLED_CODE)
                if time.monotonic() >= deadline:
                    raise BackendError("whisper_timeout")
                for thread in threads:
                    thread.join(0.02)
            # Pipe EOF: give a finishing child a bounded window to report its
            # exit status; only silence past it terminates and kills it, and
            # an owner cancellation reaps it even after the pipes closed.
            try:
                returncode = _wait_child_exit(
                    process, timeout_s=self.exit_wait_s, deadline=deadline,
                    stopped=self._stopped)
            except subprocess.TimeoutExpired:
                self._reap(process)
                raise BackendError("whisper_timeout") from None
            except ChildCancelled:
                self._reap(process)
                raise BackendError(CANCELLED_CODE) from None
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
        """Strictly parse the selected JSON output; never invent anything."""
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
            words = whisper_words(entry) if self.word_times else ()
            if is_non_speech_marker(text):
                # Padding, not spoken text. Strict shape/type/order validation
                # already ran above, so an invalid marker entry still fails;
                # a valid one yields no cue and no speech timestamp error (its
                # padding window may exceed the decoded length), and no
                # timestamp is clamped or invented here.
                continue
            if words:
                yield start_s, end_s, text, words
            else:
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
    return {key: identity[key] for key in IDENTITY_KEYS}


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


def bounded_text(text: str) -> str:
    try:
        encoded = text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise BackendError("bad_text") from exc
    return encoded[:MAX_CUE_TEXT_BYTES].decode("utf-8", "ignore")


def _segment_words(raw_words, position_ms: int, start_s: float, end_s: float,
                   start_ms: int, end_ms: int, words_total: int,
                   previous_end_ms: int | None) -> list[dict]:
    """The bounded word-level items of ONE segment, strictly validated.

    This is the additive extension beside the frozen cue contract: it reads
    only the CLI's own reported token offsets, maps them onto the same
    absolute media clock as the cue, and refuses — never repairs — anything
    else. A token that carries no duration (the CLI's own special tokens such
    as ``[_BEG_]``), no text after trimming, or exactly the whisper.cpp
    non-speech marker is not a word and yields none; every other token must be
    strictly typed, inside its own segment and non-overlapping, or the whole
    request fails closed with the existing cue error codes.
    """
    words: list[dict] = []
    for word in raw_words:
        if (len(words) >= MAX_WORDS_PER_SEGMENT
                or words_total + len(words) >= MAX_WORDS):
            break  # bounded; the remainder is dropped, never unbounded
        # One word is exactly one typed triple, like a segment: strict int or
        # float typing (so a bool, None or numeric string is refused before
        # any conversion) and a real text field.
        if (not isinstance(word, (list, tuple)) or len(word) != 3):
            raise BackendError("bad_timestamps")
        if (type(word[0]) not in (int, float)
                or type(word[1]) not in (int, float)):
            raise BackendError("bad_timestamps")
        try:
            word_start_s = float(word[0])
            word_end_s = float(word[1])
        except (TypeError, ValueError) as exc:
            raise BackendError("bad_timestamps") from exc
        word_text = word[2]
        if not (math.isfinite(word_start_s) and math.isfinite(word_end_s)):
            raise BackendError("bad_timestamps")
        if word_start_s < 0.0 or word_end_s < word_start_s:
            raise BackendError("bad_timestamps")
        # The reported offsets are never clamped into the segment window: a
        # token outside its own segment is a malformed word-level report.
        if (word_start_s < start_s - 0.001 or word_end_s > end_s + 0.001):
            raise BackendError("bad_timestamps")
        word_start_ms = position_ms + int(round(word_start_s * 1000))
        word_end_ms = position_ms + int(round(word_end_s * 1000))
        if not isinstance(word_text, str):
            raise BackendError("bad_text")
        word_text = word_text.strip()
        output_text = bounded_text(word_text)
        if word_end_ms <= word_start_ms:
            # No duration: not a word. Nothing is invented for it.
            continue
        if word_start_ms < start_ms or word_end_ms > end_ms:
            raise BackendError("bad_timestamps")
        if not word_text or is_non_speech_marker(word_text):
            continue  # no text, or the CLI's padding: not a word
        if previous_end_ms is not None and word_start_ms < previous_end_ms:
            raise BackendError("bad_timestamps")
        previous_end_ms = word_end_ms
        words.append({
            "start_ms": str(word_start_ms),
            "end_ms": str(word_end_ms),
            "text": output_text,
        })
    return words


def validate_segment_shape(segment, word_times: bool) -> None:
    allowed_lengths = (3, 4) if word_times else (3,)
    if not isinstance(segment, (tuple, list)) or len(segment) not in allowed_lengths:
        raise BackendError("bad_timestamps")


def cue_response(request_id: str, identity: dict, position_ms: int,
                 decoded_pcm: bytes, window_ms: int, segments, *,
                 word_times: bool = False) -> dict:
    """Map backend segments onto absolute media time; reject bad timestamps.

    ``word_times`` is the explicit, additive word-level extension: when it is
    set each cue additionally carries a strictly bounded ``words`` list read
    from the CLI's own per-segment token offsets, on the same absolute media
    clock as the cue it belongs to. The cue's ``start_ms``/``end_ms``/``text``
    fields keep their exact previous meaning, and every word keeps the same
    strictness as the cue: it lies inside that cue, it never overlaps a
    previously reported word of the same response, it carries real text and it
    is bounded (per segment and across the response). A malformed word never
    invents, clamps or reorders timing: the whole request fails closed with
    the existing ``bad_timestamps``/``bad_text`` codes.
    """
    decoded_frames = len(decoded_pcm) // 2
    decoded_seconds = decoded_frames / SAMPLE_RATE
    tolerance_s = 0.001  # segment rounding may sit one sample past the audio
    cues: list[dict] = []
    words_total = 0
    previous_word_end_ms = None
    exceeds_audio = False
    for segment in segments:
        if len(cues) >= MAX_CUES:
            break  # bounded; the remainder is dropped, never unbounded
        validate_segment_shape(segment, word_times)
        try:
            start_s = float(segment[0])
            end_s = float(segment[1])
        except (TypeError, ValueError, IndexError, KeyError) as exc:
            raise BackendError("bad_timestamps") from exc
        # The word tokens are the optional fourth element of a word-level
        # segment; an ordinary 3-tuple segment simply carries none.
        if word_times:
            raw_words = segment[3] if len(segment) > 3 else ()
            if not isinstance(raw_words, (list, tuple)):
                raise BackendError("bad_timestamps")
        if not (math.isfinite(start_s) and math.isfinite(end_s)):
            raise BackendError("bad_timestamps")
        if start_s < 0.0 or end_s < start_s:
            raise BackendError("bad_timestamps")
        if end_s > decoded_seconds + tolerance_s:
            if end_s > WINDOW_MS_MAX / 1000:
                raise BackendError("bad_timestamps")
            # Validate the cue and its words before considering a larger window.
            exceeds_audio = True
        start_ms = position_ms + int(round(start_s * 1000))
        end_ms = position_ms + int(round(end_s * 1000))
        if end_ms <= start_ms:
            raise BackendError("bad_timestamps")
        text = segment[2]
        if not isinstance(text, str):
            raise BackendError("bad_text")
        text = text.strip()
        if not text:
            continue  # silence/empty segment: no cue, not an error
        cue = {
            "start_ms": str(start_ms),
            "end_ms": str(end_ms),
            "text": bounded_text(text),
        }
        if word_times:
            cue["words"] = _segment_words(raw_words, position_ms, start_s,
                                          end_s, start_ms, end_ms,
                                          words_total, previous_word_end_ms)
            if cue["words"]:
                previous_word_end_ms = int(cue["words"][-1]["end_ms"])
            words_total += len(cue["words"])
        cues.append(cue)
    if exceeds_audio:
        raise AudioWindowExceeded("bad_timestamps")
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

    def __init__(self, backend, decoder: FfmpegDecoder,
                 word_times: bool = False,
                 latency: bool = False) -> None:
        self.backend = backend
        self.decoder = decoder
        # The explicit additive word-level extension: it is set only by the
        # ``--word-times`` CLI flag, and an ordinary worker keeps the frozen
        # response shape byte for byte.
        self.word_times = bool(word_times)
        # The explicit additive latency-measurement extension: it is set only
        # by the ``--latency`` CLI flag. It measures what really happened and
        # never changes any other field of the response.
        self.latency = bool(latency)

    def handle_line(self, line: str) -> dict:
        """Answer one request line, stamped with latency fields when enabled.

        With ``--latency`` every response — a result and every graceful error
        alike — carries the three bounded duration fields measured on the
        absolute monotonic clock inside THIS process. Without the flag the
        response is the frozen shape byte for byte.
        """
        if not self.latency:
            return self._handle(line, None)
        started = time.monotonic()
        measure = {"decode_ms": 0, "infer_ms": 0}
        response = self._handle(line, measure)
        return with_latency(response, measure, started)

    def _handle(self, line: str, measure: dict | None) -> dict:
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
            if measure is None:
                pcm = self.decoder.decode(position_ms, window)
            else:
                decode_started = time.monotonic()
                pcm = self.decoder.decode(position_ms, window)
                measure["decode_ms"] = elapsed_ms(decode_started)
        except DecoderError as exc:
            return error_response(exc.code, request_id, identity)
        if not pcm:
            return cue_response(request_id, identity, position_ms, b"", window,
                                (), word_times=self.word_times)
        if not any(pcm):
            # Exact digital zero across the whole decoded window: skip inference
            # outright. Proven cause: real CPU runs on inter-chapter silence
            # hallucinate text whose offsets then fail window validation
            # (bad_timestamps). This is exact equality to zero only — never an
            # amplitude threshold, VAD heuristic or quiet-speech drop — and the
            # coverage/EOF below stay the actual decoded values, so a fully
            # decoded window never claims EOF.
            return cue_response(request_id, identity, position_ms, pcm, window,
                                (), word_times=self.word_times)
        try:
            with tempfile.TemporaryDirectory(prefix="tihulu-asr-") as tmp:
                wav_path = os.path.join(tmp, "window.wav")
                _write_wav(pcm, wav_path)
                if measure is None:
                    segments = list(self.backend.transcribe(
                        wav_path, None if source == "auto" else source))
                else:
                    infer_started = time.monotonic()
                    segments = list(self.backend.transcribe(
                        wav_path, None if source == "auto" else source))
                    measure["infer_ms"] = elapsed_ms(infer_started)
                if isinstance(self.backend, WhisperCppBackend):
                    for segment in segments:
                        validate_segment_shape(segment, self.word_times)
        except WorkerError as exc:
            return error_response(exc.code, request_id, identity)
        except Exception:
            return error_response("backend_error", request_id, identity)
        try:
            return cue_response(request_id, identity, position_ms, pcm, window,
                                segments, word_times=self.word_times)
        except WorkerError as exc:
            hint = (self._native_retry_hint(segments, window, pcm)
                    if isinstance(exc, AudioWindowExceeded) else None)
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
            start_s, end_s, text = segment[0], segment[1], segment[2]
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


class FullFileSession:
    """One explicit whole-file offline pass over an EXISTING local file.

    The frozen legacy semantics are a user-controlled full-file pre-pass
    BEFORE playback that produces complete, time-coded cues for the whole
    file. This is the bounded streaming equivalent: the same explicit
    backends, the same fixed response schema and the same strict cue mapping
    as the windowed worker, run once over the entire file.

    Bounds enforced here:

    * streaming, never load-all: one bounded chunk (20 s, which fits the
      decoder output limit exactly) is decoded, transcribed and emitted at a
      time; the session accumulates nothing, so total memory is bounded by one
      chunk and its bounded cue list;
    * real timestamps only: every cue and every ``analyzed_start_ms``/
      ``analyzed_end_ms`` comes from the actual decode and the actual backend
      offsets (``cue_response``), never from the requested chunk size;
    * bounded total progress: at most ``MAX_FULL_CHUNKS`` chunks (the 6-hour
      schema horizon), then the graceful ``too_long`` error;
    * one terminal error per pass: the first decoder/backend/cue error is
      emitted as one fixed-schema error line and the pass stops; there is no
      retry, no fallback and no silent partial result;
    * cancellation: an owner-set ``stop`` event unwinds the pass between
      chunks and, through the decoder and backend, reaps the in-flight child;
      a cancelled pass exits without emitting anything.

    With the explicit ``--latency`` flag every emitted chunk line additionally
    carries the three bounded additive duration fields (``decode_ms`` /
    ``infer_ms`` / ``total_ms``), measured on the absolute monotonic clock
    inside this process — a fixed-shape measurement, never a timing claim
    about the file, the player or the screen. Without the flag the streamed
    lines keep the frozen schema byte for byte.

    The session never reads settings, HOME, Qt, receiver services or the
    network, and it is only ever constructed by the explicit ``--full`` CLI.
    """

    def __init__(self, backend, decoder, *, identity: dict, source: str = "auto",
                 chunk_ms: int = FULLFILE_CHUNK_MS,
                 max_chunks: int = MAX_FULL_CHUNKS,
                 word_times: bool = False,
                 latency: bool = False,
                 stop: threading.Event | None = None) -> None:
        self.backend = backend
        self.decoder = decoder
        self.identity = identity
        self.source = source
        self.chunk_ms = chunk_ms
        self.max_chunks = max_chunks
        # The explicit additive word-level extension (see Worker.word_times).
        self.word_times = bool(word_times)
        # The explicit additive latency-measurement extension: set only by the
        # ``--latency`` CLI flag, it stamps every emitted chunk line with the
        # same three bounded duration fields, measured on the absolute
        # monotonic clock inside THIS process.
        self.latency = bool(latency)
        self.stop = stop

    @property
    def language(self) -> str | None:
        return None if self.source == "auto" else self.source

    def _stopped(self) -> bool:
        return self.stop is not None and self.stop.is_set()

    def _emit(self, stream_out, response: dict) -> None:
        stream_out.write(json.dumps(response) + "\n")
        stream_out.flush()

    def run(self, stream_out) -> None:
        """Stream the whole file: one fixed-schema line per bounded chunk."""
        cursor_ms = 0
        request_id = "0"
        for _index in range(self.max_chunks):
            if self._stopped():
                return                       # owner cancellation: silent exit
            request_id = str(_index + 1)
            # Latency measurement, when explicitly enabled: one bounded
            # decode/infer reading per chunk plus the total elapsed handling
            # of that chunk on the same absolute monotonic clock.
            measure = ({"decode_ms": 0, "infer_ms": 0}
                       if self.latency else None)
            chunk_started = time.monotonic() if self.latency else 0.0
            try:
                if measure is None:
                    pcm = self.decoder.decode(cursor_ms, self.chunk_ms)
                else:
                    decode_started = time.monotonic()
                    pcm = self.decoder.decode(cursor_ms, self.chunk_ms)
                    measure["decode_ms"] = elapsed_ms(decode_started)
            except DecoderError as exc:
                if exc.code == CANCELLED_CODE and self._stopped():
                    return
                self._emit(stream_out, with_latency(
                    error_response(exc.code, request_id, self.identity),
                    measure, chunk_started))
                return
            if not pcm:
                # The file is exhausted at the cursor: honest empty coverage.
                self._emit(stream_out, with_latency(
                    cue_response(request_id, self.identity, cursor_ms, b"",
                                 self.chunk_ms, (),
                                 word_times=self.word_times),
                    measure, chunk_started))
                return
            if not any(pcm):
                # Exact digital silence across the whole chunk: no inference,
                # the real decoded coverage and EOF stay honest.
                response = cue_response(request_id, self.identity, cursor_ms,
                                        pcm, self.chunk_ms, (),
                                        word_times=self.word_times)
                self._emit(stream_out, with_latency(response, measure,
                                                    chunk_started))
            else:
                try:
                    with tempfile.TemporaryDirectory(prefix="tihulu-asr-full-") as tmp:
                        wav_path = os.path.join(tmp, "chunk.wav")
                        _write_wav(pcm, wav_path)
                        if measure is None:
                            segments = list(self.backend.transcribe(
                                wav_path, self.language))
                        else:
                            infer_started = time.monotonic()
                            segments = list(self.backend.transcribe(
                                wav_path, self.language))
                            measure["infer_ms"] = elapsed_ms(infer_started)
                except WorkerError as exc:
                    if exc.code == CANCELLED_CODE and self._stopped():
                        return
                    self._emit(stream_out, with_latency(
                        error_response(exc.code, request_id, self.identity),
                        measure, chunk_started))
                    return
                except Exception:
                    self._emit(stream_out, with_latency(
                        error_response("backend_error", request_id,
                                       self.identity),
                        measure, chunk_started))
                    return
                try:
                    response = cue_response(request_id, self.identity,
                                            cursor_ms, pcm, self.chunk_ms,
                                            segments,
                                            word_times=self.word_times)
                except WorkerError as exc:
                    # No retry and no hint in whole-file mode: the chunk is
                    # already the maximum window, so the first error is final.
                    self._emit(stream_out, with_latency(
                        error_response(exc.code, request_id, self.identity),
                        measure, chunk_started))
                    return
                self._emit(stream_out, with_latency(response, measure,
                                                    chunk_started))
            if response["eof"]:
                return                       # the last chunk: pass complete
            cursor_ms += self.chunk_ms
        # The bounded chunk cap was reached without a real EOF: fail closed
        # instead of claiming a complete pass. The terminal line itself ran no
        # decode and no inference, so its latency readings are a real zero.
        self._emit(stream_out, with_latency(
            error_response("too_long", request_id, self.identity),
            {"decode_ms": 0, "infer_ms": 0} if self.latency else None,
            time.monotonic() if self.latency else 0.0))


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
        description="Explicit offline ASR worker: bounded window requests "
                    "(default) or one explicit whole-file pass (--full). "
                    "Faster-Whisper (default) or whisper.cpp, CPU only in "
                    "whole-file mode; nothing is ever downloaded.",
    )
    parser.add_argument("--media", default=None,
                        help="explicit local media file to analyze (window "
                             "mode; not used with --full)")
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
    parser.add_argument("--full", action="store_true",
                        help="explicit user-triggered whole-file pass: "
                             "requires --filepath and --identity, CPU only, "
                             "one fixed-schema response line per bounded "
                             "chunk on stdout; never implicit")
    parser.add_argument("--filepath", default=None,
                        help="required with --full: the explicit existing "
                             "local file to analyze in full")
    parser.add_argument("--identity", default=None,
                        help="required with --full: the host-captured session "
                             "identity as media,epoch,revision,generation "
                             "(four u64 decimal strings)")
    parser.add_argument("--word-times", dest="word_times",
                        action="store_true",
                        help="explicit word-level timing (native whisper-cpp, "
                             "CPU only, no download): the CLI is asked for "
                             "full JSON (-ojf) and each cue additionally carries "
                             "the bounded additive words[] read from its own "
                             "token offsets; an ordinary run is unchanged")
    parser.add_argument("--latency", dest="latency",
                        action="store_true",
                        help="explicit latency measurement (both backends, "
                             "both modes, no download): every response gains "
                             "the bounded additive decode_ms/infer_ms/total_ms "
                             "durations measured on the absolute monotonic "
                             "clock inside this process; an ordinary run is "
                             "unchanged and no other field, argv or cue "
                             "changes")
    parser.add_argument("--source", default="auto",
                        help="whole-file pass language (default: auto)")
    args = parser.parse_args(argv)

    if args.word_times and args.backend != "whisper-cpp":
        # The word-level extension is native-only: the default backend is
        # never silently switched to it and never claims word timing it
        # cannot produce.
        return startup_error("bad_word_times")

    if args.full:
        return _main_full_file(args)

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
            backend = WhisperCppBackend(args.whisper_cli, args.model,
                                        word_times=args.word_times)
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

    worker = Worker(backend, FfmpegDecoder(args.media, ffmpeg),
                    word_times=args.word_times, latency=args.latency)
    try:
        worker.serve(sys.stdin.buffer, sys.stdout)
    except WorkerStop:
        return 2  # oversized line terminated the worker explicitly
    return 0


def _startup_backend(args, *, stop: threading.Event | None = None):
    """Build the explicitly selected backend for one whole-file pass.

    The SAME explicit selection as the windowed mode: ``--backend
    whisper-cpp`` requires the explicit CLI and GGML model file, the default
    lazily imports Faster-Whisper on an explicit existing model directory.
    No auto-detection, no fallback, no download and no PATH model lookup.
    """
    if args.backend == "whisper-cpp":
        if args.device != "cpu":
            raise WorkerError("bad_device")
        error = validate_whisper_cli(args.whisper_cli)
        if error:
            raise WorkerError(error)
        error = validate_model_file(args.model)
        if error:
            raise WorkerError(error)
        return WhisperCppBackend(args.whisper_cli, args.model,
                                  word_times=args.word_times, stop=stop)
    error = validate_model_dir(args.model)
    if error:
        raise WorkerError(error)
    return load_backend(args.model, args.device)  # lazy import here


def _install_full_file_cancel(stop: threading.Event) -> None:
    """Turn a host SIGTERM into an owner cancellation, never a hard kill.

    The handler only sets the event: the in-flight decoder or backend child
    notices it in its own bounded wait loop, is reaped on that path, and the
    session then unwinds its owned temporary tree. Installing a handler is
    only possible on the main thread; anywhere else the event stays settable
    by the session itself.
    """

    def handler(_signum, _frame) -> None:
        stop.set()

    try:
        signal.signal(signal.SIGTERM, handler)
    except (ValueError, OSError):            # pragma: no cover - non-main thread
        pass


def _main_full_file(args) -> int:
    """Explicit whole-file pass: stream one bounded chunk line at a time."""
    if args.media is not None:
        # One explicit selection only: the whole-file mode never falls back
        # to the windowed --media input.
        return startup_error("bad_filepath")
    if not args.filepath:
        return startup_error("bad_filepath")
    identity = parse_identity_argument(args.identity)
    if identity is None:
        return startup_error("bad_identity")
    if args.device != "cpu":
        # The whole-file pre-pass is CPU only by contract; cuda is rejected
        # explicitly instead of silently switching to something else.
        return startup_error("bad_device")
    if not valid_source(args.source):
        return startup_error("bad_source")
    error = validate_media_file(args.filepath)
    if error:
        return startup_error(error)
    stop = threading.Event()
    try:
        backend = _startup_backend(args, stop=stop)
    except WorkerError as exc:
        return startup_error(exc.code)
    try:
        ffmpeg = resolve_decoder(args.ffmpeg)
    except DecoderError as exc:
        return startup_error(exc.code)
    _install_full_file_cancel(stop)
    session = FullFileSession(backend,
                              FfmpegDecoder(args.filepath, ffmpeg, stop=stop),
                              identity=identity, source=args.source,
                              word_times=args.word_times,
                              latency=args.latency, stop=stop)
    session.run(sys.stdout)
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
