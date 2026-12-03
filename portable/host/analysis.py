#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional bounded analysis wiring for the Portable Next loopback host.

This module connects three owned pieces behind one explicit, authenticated,
same-origin HTTP action:

* the host's **one existing owned Rust bridge instance** (``Bridge.internal``)
  — arming, acknowledgement and release are gated by the same Rust state the
  public command endpoint already uses; no second bridge process, no separate
  Rust state;
* the reviewed ``portable/session`` ``Supervisor`` — one owned inference worker
  process, one outstanding request, separate startup/inference deadlines and
  fail-closed cleanup of only that child;
* the real ``portable/analysis/worker.py`` CLI, built by
  ``build_worker_command`` from explicit local assets only (no scan, no
  download, no model content read, no autostart).

Guarantees enforced here:

* the analysis hold is armed **once** per generation — at Start, and again
  only when the analyzed coverage actually underruns the Rust clock, or after
  a seek/reopen/Apply supersedes it. Identity is captured **after** arming,
  and a fresh actual Rust state is read before any cue publication or ACK, so
  a stale or superseded worker result can never publish cues or release a
  hold;
* the initial hold is released only by the ACK for the interval that contains
  the current Rust clock, and only once: the Rust core marks the session
  satisfied and refuses any further ACK for that generation;
* after that first satisfaction the controller keeps the **same** identity and
  generation for normal adjacent windows: it requests from a coverage cursor,
  reuses the one owned worker, merges cues into the bounded 64-cue list and
  never re-arms and never ACKs while it holds no pause of its own. A future
  window therefore cannot release, pause or resurrect anything;
* contiguous analyzed coverage is the union of the windows the worker really
  decoded (its actual ``analyzed_start_ms``/``analyzed_end_ms``), never the
  requested window length, so a short/EOF decode reports the truth;
* prefetch is bounded at two windows past the Rust clock, so a paused or
  frozen file is never analyzed to its end in the background;
* expired cues are purged against the clock while future cues stay available
  until they are due; EOF stops further decoding but keeps the state and
  already-delivered future cues valid;
* a coverage underrun arms a fresh generation, which invalidates the old
  pending work and cues; seek/open/Stop cancel only the owned worker and
  release only an analysis-owned pause (a user pause always survives);
* no elapsed-time release exists: nothing here resumes because time passed.

The explicit whole-file pre-pass (``start_fullfile``/``stop_fullfile``) is a
SEPARATE bounded session that realizes the frozen legacy full-file SRT
semantics before playback: one owned worker in ``--full`` mode streams
bounded chunk lines, cues accumulate monotonically under a fixed cap, every
chunk is stale-rejected against a fresh actual Rust identity with the same
rules as above, and Stop/shutdown always reaps the child and proves its
reader thread dead. It never arms, ACKs or releases a Rust hold, never runs
implicitly and never changes the windowed behaviour above.

The additive latency-measurement extension rides that whole-file route: the
host spawns its worker with the explicit ``--latency`` flag, so every chunk
line carries the worker's own bounded ``decode_ms``/``infer_ms``/``total_ms``
durations measured on the absolute monotonic clock inside the worker process.
The host records them BESIDE its own bounded ``publish_ms`` — the elapsed
time of verifying that chunk against a FRESH actual Rust state and publishing
it, measured on the absolute monotonic clock inside this host process. The two
are recorded separately and never summed, averaged or extrapolated: there is
no end-to-end number, no wall clock and no screen, player or buffer claim
anywhere. A terminal failure, an overflow or a stale chunk publishes nothing,
including latency. The frozen windowed snapshot key set (validated by the
shipped JavaScript consumer) and the frozen windowed session protocol stay
untouched, so this measurement has exactly one observable surface: the
bounded ``latency`` object of the whole-file snapshot.

The controller owns no HTTP endpoint: ``portable/host/server.py`` publishes
its bounded snapshot. Failures are short codes; no path, model name, backend,
log or worker output is ever surfaced.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Optional

PORTABLE_DIR = Path(__file__).resolve().parents[1]
if str(PORTABLE_DIR) not in sys.path:
    sys.path.insert(0, str(PORTABLE_DIR))

from session.supervisor import (  # noqa: E402
    IDENTITY_KEYS, MAX_CUES, MAX_CUE_TEXT_BYTES, MAX_RESPONSE_BYTES,
    RESPONSE_KEYS, WINDOW_MS_MAX, WINDOW_MS_MIN, SessionError, Supervisor,
    position_str, u32_str, validate_media_file,
)

DEFAULT_WINDOW_MS = 5000                    # one analysis window, media ms
BASE_WINDOW_MS = DEFAULT_WINDOW_MS          # the configured base window
MAX_WINDOWS_AHEAD = 2                       # bounded prefetch, windows
MAX_RETRIES_PER_POSITION = 2                # bounded retries, per position
RETRYABLE_ERRORS = ("native_context_required",)   # only recoverable code
DEVICES = ("cpu", "cuda")                   # host CLI choices only
BACKENDS = ("faster-whisper", "whisper-cpp")
# Both are explicit worker implementations; native CPU inference has a
# separate generated-speech acceptance record. No automatic fallback.
IMPLEMENTED_BACKENDS = BACKENDS
DEFAULT_STARTUP_DEADLINE_S = 120.0          # first request also pays model load
DEFAULT_INFERENCE_DEADLINE_S = 60.0
ACTIVE_POLL_S = 0.2                         # bounded cadence while enabled
IDLE_POLL_S = 1.0                           # bounded cadence while idle
SHUTDOWN_TIMEOUT_S = 15.0
STATUS_UNAVAILABLE = "unavailable"
STATUS_IDLE = "idle"
STATUS_ANALYZING = "analyzing"
STATUS_READY = "ready"
STATUS_ERROR = "error"
SHORT_CODE = re.compile(r"[a-z][a-z0-9_]{0,39}")
# Whole-file pre-pass (the legacy full-file SRT semantics, bounded): one
# explicitly started pass owns one worker process and one bounded reader
# thread, accumulates monotonic cues under a fixed cap, and reaps its child
# on EVERY exit path, including cancellation and shutdown.
FULLFILE_MAX_CUES = 4096                    # bounded accumulated cue queue
FULLFILE_MAX_WORDS = 32768                  # bounded accumulated word queue
FULLFILE_TOO_MANY_WORDS_CODE = "too_many_words"
FULLFILE_RESPONSE_BYTES = MAX_RESPONSE_BYTES   # one bounded chunk line
FULLFILE_REAP_WAIT_S = 2.0                  # bounded terminate -> kill wait
FULLFILE_KILL_WAIT_S = 10.0                 # bounded wait after the kill
FULLFILE_THREAD_JOIN_S = 5.0                # bounded reader-thread join
FULLFILE_STATUS_IDLE = "idle"
FULLFILE_STATUS_ANALYZING = "analyzing"
FULLFILE_STATUS_READY = "ready"
FULLFILE_STATUS_ERROR = "error"
FULLFILE_STATUS_CANCELLED = "cancelled"
FULLFILE_STOPPED_CODE = "fullfile_cancelled"
# The additive word-level extension (worker ``--word-times``): bounded, per
# segment, native whisper-cpp CPU mode only. It never replaces the cue and
# never changes the windowed snapshot shape.
MAX_WORD_TEXT_BYTES = 400                 # same bounded text as a cue
MAX_WORDS = 256                             # bounded words per worker response
MAX_WORDS_PER_SEGMENT = 64
# Pinned json.dumps + LF: 294 envelope bytes (four 20-digit identity
# values, four request digits, eight position digits). Empty-text objects
# cost 71 bytes/cue with words:[] and 58/word. A control byte can expand
# to six ASCII bytes. Each ", " separates two items in the same list.
_FULL_WORD_LISTS = (MAX_WORDS + MAX_WORDS_PER_SEGMENT - 1) // MAX_WORDS_PER_SEGMENT
FULLFILE_WORD_RESPONSE_BYTES = (
    294 + MAX_CUES * (71 + 6 * MAX_CUE_TEXT_BYTES) + 2 * (MAX_CUES - 1)
    + MAX_WORDS * (58 + 6 * MAX_WORD_TEXT_BYTES) + 2 * (MAX_WORDS - _FULL_WORD_LISTS)
)
WORD_KEYS = {"start_ms", "end_ms", "text"}
CUE_KEYS = {"start_ms", "end_ms", "text"}
CUE_KEYS_WORDS = CUE_KEYS | {"words"}       # the additive word-level shape
# The additive latency-measurement extension (worker ``--latency``): the
# worker's OWN bounded per-chunk durations, accepted beside the frozen
# response schema, plus the host's own bounded publish duration. All of them
# are monotonic millisecond durations measured inside an owned process and
# published as u32 decimal strings — never a wall clock, never a sum.
LATENCY_KEYS = ("decode_ms", "infer_ms", "total_ms")
LATENCY_KEY_SET = frozenset(LATENCY_KEYS)
LATENCY_RESPONSE_KEYS = RESPONSE_KEYS | LATENCY_KEY_SET

# The READ-ONLY readiness report (the frozen legacy ai_diagnostics contract):
# a fixed policy sentence, the effective configuration and honest presence,
# never a detected-hardware claim.
DIAGNOSTICS_POLICY = ("Read-only: no RF access, downloads, model inference "
                      "or playback change.")
DIAGNOSTICS_DETECTED_NONE = []
DIAGNOSTICS_KEYS = frozenset({
    "ok", "policy", "asr_enabled", "analysis_status", "backend_requested",
    "device_requested", "detected_devices", "model_present"})
PUBLISH_LATENCY_KEY = "publish_ms"
U32_MAX = 2 ** 32 - 1


def elapsed_ms(started: float) -> int:
    """Whole monotonic milliseconds since an absolute clock reading.

    The same rule as the worker: a monotonic clock inside THIS owned process,
    bounded into the u32 range the snapshot publishes, never a wall clock and
    never a media position.
    """
    value = int(round((time.monotonic() - started) * 1000))
    if value <= 0:
        return 0
    if value > U32_MAX:
        return U32_MAX
    return value


def valid_latency_fields(response: dict) -> bool:
    """The optional latency triple, strictly bounded or absent.

    Present only as the COMPLETE frozen triple, every value a plain u32
    decimal string. A partial, negative, over-long or mistyped field fails
    closed exactly like any other protocol violation: a latency reading is
    never repaired, rounded into range or dropped silently.
    """
    keys = set(response)
    # The measurement rides the OWNED whole-file line, whose key set is the
    # frozen response set (absent) or that set plus the COMPLETE triple: a
    # partial triple or any other neighbour key fails closed here, exactly
    # like every other protocol shape in this host.
    if keys not in (RESPONSE_KEYS, LATENCY_RESPONSE_KEYS):
        return False
    if LATENCY_KEY_SET <= keys:
        return all(u32_str(response[key]) for key in LATENCY_KEYS)
    return True


from translation_controller import TranslationController


class AnalysisConfigError(Exception):
    """Short, code-only configuration failure; never carries a raw path."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def worker_path() -> str:
    """Path of the real production worker CLI (never a stub, never a fixture)."""
    return str(PORTABLE_DIR / "analysis" / "worker.py")


def validate_analysis_config(*, media, model, device="cpu", ffmpeg=None,
                             whisper_cli=None, python=None,
                             window_ms=DEFAULT_WINDOW_MS,
                             backend="faster-whisper",
                             word_times=False) -> str | None:
    """Strict validation of the optional analysis config, before any spawn.

    Only local existence is checked. No model content is read, hashed or
    listed, no directory is scanned and no network is touched; the returned
    code never contains a path. HTTP never performs this job.
    """
    if backend not in BACKENDS:
        return "bad_backend"
    if validate_media_file(media):
        return "bad_media"
    if type(window_ms) is not int or not WINDOW_MS_MIN <= window_ms <= WINDOW_MS_MAX:
        return "bad_window"
    if device not in DEVICES:
        return "bad_device"
    if backend == "whisper-cpp" and device != "cpu":
        return "bad_device"
    if python is not None and (not isinstance(python, str) or not python
                               or len(python) > 1024 or "\x00" in python):
        return "bad_python"
    if not isinstance(model, str) or not model or len(model) > 1024 or "://" in model:
        return "bad_model"
    # The native backend consumes a model FILE, the Python backend a model DIR.
    if backend == "whisper-cpp":
        if not os.path.isfile(model) or not os.access(model, os.R_OK):
            return "bad_model"
    elif not os.path.isdir(model):
        return "bad_model"
    if ffmpeg is not None:
        if (not isinstance(ffmpeg, str) or len(ffmpeg) > 1024 or "://" in ffmpeg
                or not os.path.isfile(ffmpeg) or not os.access(ffmpeg, os.X_OK)):
            return "bad_decoder"
    if backend == "whisper-cpp":
        if (not isinstance(whisper_cli, str) or not whisper_cli
                or len(whisper_cli) > 1024 or "://" in whisper_cli
                or not os.path.isfile(whisper_cli)
                or not os.access(whisper_cli, os.X_OK)):
            return "bad_whisper_cli"
    if backend not in IMPLEMENTED_BACKENDS:
        # Never start a worker for an unimplemented backend.
        return "backend_unsupported"
    if word_times and backend != "whisper-cpp":
        # The additive word-level extension is native-only: the default
        # backend is never silently asked for word timing it cannot produce.
        return "bad_word_times"
    if word_times and device != "cpu":
        # Native CPU mode only, exactly like the backend itself.
        return "bad_device"
    return None


def build_worker_command(config, *, full: bool = False,
                         identity: dict | None = None,
                         word_times: bool | None = None,
                          latency: bool = False) -> list[str]:
    """The production worker command line.

    This is also the documented test injection point: tests substitute a
    synthetic fixture command through ``unittest.mock.patch`` on this module
    global only. The production path never stubs a backend, and the native
    extension point passes the worker flags ``--backend whisper-cpp`` and
    ``--whisper-cli <explicit path>`` exactly as specified by the worker
    agent's implementation.

    ``full=True`` builds the explicit whole-file pre-pass command (``--full
    --filepath`` plus the host-captured ``--identity``); the default windowed
    command line is byte-for-byte the previous one. The whole-file pass is
    never selected implicitly: only the explicit full-file Start builds it.

    ``word_times`` (default: the configured value) appends the worker's
    explicit ``--word-times`` flag for the native CPU backend, which turns on
    the additive word-level extension. Without it the line is unchanged.

    The additive extension rides ONLY the explicit whole-file command. The
    windowed command line is byte-for-byte the previous one: the windowed
    request protocol (`portable/session/supervisor.py`'s frozen response
    schema) fails closed on an unknown response field, so asking a windowed
    worker for word-level timing would fail the whole session instead of
    extending it.

    ``latency`` (default False) appends the worker's explicit ``--latency``
    flag, which turns on the bounded per-response latency measurement. The
    SAME frozen-schema reason keeps it off the windowed command line: the
    windowed protocol rejects an unknown response field, so the host asks for
    the measurement only on the whole-file route it parses itself.
    """
    if word_times is None:
        word_times = getattr(config, "word_times", False)
    if full:
        if (not isinstance(identity, dict)
                or set(identity) != set(IDENTITY_KEYS)):
            raise AnalysisConfigError("bad_identity")
        command = [config.python or sys.executable, worker_path(),
                   "--model", config.model, "--device", config.device,
                   "--full", "--filepath", config.media,
                   "--identity", ",".join(identity[key]
                                          for key in IDENTITY_KEYS)]
    else:
        command = [config.python or sys.executable, worker_path(),
                   "--media", config.media, "--model", config.model,
                   "--device", config.device]
    if config.ffmpeg:
        command += ["--ffmpeg", config.ffmpeg]
    if config.backend == "whisper-cpp":
        command += ["--backend", "whisper-cpp", "--whisper-cli", config.whisper_cli]
    if (full and word_times and config.backend == "whisper-cpp"
            and config.device == "cpu"):
        # The additive word-level extension is native CPU mode only, and it is
        # added only when explicitly configured: an ordinary host command line
        # stays byte-for-byte what it was.
        command += ["--word-times"]
    if full and latency:
        # The additive latency measurement: bounded per-chunk duration fields
        # on the whole-file route the host itself parses. The windowed command
        # line never carries it, because the frozen windowed session protocol
        # fails closed on an unknown response field.
        command += ["--latency"]
    return command


class AnalysisConfig:
    """Validated optional analysis configuration (no model content is read)."""

    __slots__ = ("media", "model", "device", "ffmpeg", "whisper_cli", "python",
                 "window_ms", "backend", "word_times")

    def __init__(self, *, media, model, device="cpu", ffmpeg=None,
                 whisper_cli=None, python=None, window_ms=DEFAULT_WINDOW_MS,
                 backend="faster-whisper", word_times=False) -> None:
        self.media = media
        self.model = model
        self.device = device
        self.ffmpeg = ffmpeg
        self.whisper_cli = whisper_cli
        self.python = python
        self.window_ms = int(window_ms)
        self.backend = backend
        # The native-only additive word-level extension (see
        # ``validate_analysis_config``): False by default, so an ordinary
        # host builds exactly the previous command line.
        self.word_times = bool(word_times)


def valid_text_size(text, limit: int) -> bool:
    if not isinstance(text, str) or len(text) > limit:
        return False
    try:
        return len(text.encode("utf-8")) <= limit
    except UnicodeEncodeError:
        return False


# --------------------------------------------------------------------------
# Named AI configuration profiles — the EXISTING CPU analysis slot only
# --------------------------------------------------------------------------

# ONE profile definition: the strict key set is EXACTLY the existing
# validated analysis-configuration field list (``AnalysisConfig``), in its
# own order. There is no second schema, no new key, no new file format and
# no private settings path anywhere: a profile is a plain in-memory plan
# whose every field the shipped validator already decides.
PROFILE_KEYS = AnalysisConfig.__slots__
PROFILE_KEY_SET = frozenset(PROFILE_KEYS)
DEFAULT_PROFILE_NAME = "default"
# Bounded names: lowercase, starting with a digit or letter, at most 32
# characters (no path separator, no whitespace, no dotfile).
# A name starts and ends with an alphanumeric character; separators are
# allowed only BETWEEN them, so a trailing dot or dash is refused too.
PROFILE_NAME = re.compile(r"[a-z0-9](?:[a-z0-9_.-]{0,30}[a-z0-9])?")
MAX_PROFILES = 8                         # bounded stored profiles (excl. default)


def validate_profile_name(name: object) -> str | None:
    """One bounded profile name, or a short code; never a raw echo."""
    if not isinstance(name, str) or PROFILE_NAME.fullmatch(name) is None:
        return "bad_profile_name"
    return None


def validate_profile(profile: object, *, media: str | None) -> str | None:
    """Strict keys, then the SHIPPED validator — unchanged, no second opinion.

    A profile is a plan for the host's EXISTING configured media slot on
    CPU: it may never re-point the session identity (media stays the
    host-configured file) and it never selects a GPU/NPU slot. Every other
    decision — model existence and readability, backend, window, decoder,
    native CLI, interpreter, the native word-times rules — is delegated to
    ``validate_analysis_config`` with exactly the same arguments, so a
    profile is accepted precisely when the equivalent direct configuration
    would be, and it fails with the same short code.
    """
    if not isinstance(profile, dict) or set(profile) != PROFILE_KEY_SET:
        return "bad_profile"
    if not isinstance(media, str) or profile["media"] != media:
        # Identity owns the configured media: a profile for another file is
        # refused here instead of silently re-pointing a live session.
        return "bad_media"
    if profile["device"] != "cpu":
        # Existing CPU slots only: a GPU/NPU selection is refused explicitly
        # instead of being accepted and later switched by anything else.
        return "bad_device"
    return validate_analysis_config(**profile)


def valid_word(word, *, start_ms=None, end_ms=None) -> bool:
    """One strictly bounded word-level item on the absolute media clock.

    The additive extension beside the frozen cue contract: a word is a tiny
    cue with the SAME strictness (decimal ``start_ms``/``end_ms`` strings,
    ``end_ms > start_ms``, real ``text`` bounded to the cue text limit) plus
    one word-level rule — it lies inside the cue it belongs to. Nothing is
    invented, clamped, reordered or interpolated here: an invalid item simply
    fails its own bounded validation exactly like an invalid cue.
    """
    if not isinstance(word, dict) or set(word) != WORD_KEYS:
        return False
    if not (position_str(word["start_ms"]) and position_str(word["end_ms"])):
        return False
    word_start, word_end = int(word["start_ms"]), int(word["end_ms"])
    if word_end <= word_start:
        return False
    if start_ms is not None and word_start < start_ms:
        return False
    if end_ms is not None and word_end > end_ms:
        return False
    return (valid_text_size(word["text"], MAX_WORD_TEXT_BYTES)
            and bool(word["text"].strip()))


def valid_words(words, *, start_ms=None, end_ms=None) -> bool:
    """A bounded, non-overlapping word list, or nothing at all.

    Ordering and non-overlap are checked on the absolute media clock, so a
    reordered or overlapping word list is refused instead of silently
    reordered. The absence of word-level data is not an error: an empty list
    is simply no word-level extension.
    """
    if not isinstance(words, list) or len(words) > MAX_WORDS_PER_SEGMENT:
        return False
    previous = None
    for word in words:
        if not valid_word(word, start_ms=start_ms, end_ms=end_ms):
            return False
        if previous is not None and int(word["start_ms"]) < previous:
            return False
        previous = int(word["end_ms"])
    return True


def _short_code(error: BaseException) -> str:
    """Map any owned failure to its short code; never leak a message."""
    code = getattr(error, "code", None)
    if code is None and getattr(error, "args", None):
        code = error.args[0]
    if isinstance(code, str) and SHORT_CODE.fullmatch(code):
        return code
    return "analysis_failed"


def _safe_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def retry_plan(*, code, hint, window_ms, position, clock, base_window_ms,
               retries_used):
    """Bounded private retry decision for the only recoverable worker error.

    Returns ``(window_ms, None)`` for an accepted retry, or ``(None, reason)``
    with a short code. Pure and fail-closed: an unvalidated hint, a spent
    budget or a window that would end past the prefetch horizon never retries
    and never silently falls back to another size.
    """
    if code not in RETRYABLE_ERRORS:
        return None, (code if isinstance(code, str) and code else "worker_error")
    if retries_used >= MAX_RETRIES_PER_POSITION:
        return None, "retry_exhausted"
    if type(hint) is not int or isinstance(hint, bool):
        return None, "bad_retry_window"      # no hint yet, or not a strict int
    if not window_ms < hint <= WINDOW_MS_MAX:
        return None, "bad_retry_window"      # must be a strictly larger window
    horizon = clock + MAX_WINDOWS_AHEAD * base_window_ms
    if position + hint > horizon:
        return None, "retry_out_of_bounds"  # would break the prefetch bound
    return hint, None


def _word_count(cues) -> int:
    """The bounded word-level item count of the published cue list."""
    total = 0
    for cue in cues:
        if isinstance(cue, dict):
            words = cue.get("words")
            if isinstance(words, list):
                total += len(words)
    return total


class FullFilePass:
    """One explicitly started whole-file offline pass over configured media.

    This is the bounded host-side realization of the frozen legacy semantics
    (a user-controlled FULL-FILE pre-pass BEFORE playback that produces
    complete, time-coded cues). One pass owns exactly one worker process
    (the real ``portable/analysis/worker.py --full``) and exactly one bounded
    reader thread:

    * **streaming, bounded**: the worker emits one fixed-schema response line
      per bounded chunk; every line is strictly validated with the SAME
      validators as the windowed supervisor (schema keys, u32 request id,
      exact identity echo, real analyzed bounds, bounded cue count/text) and
      then dropped, so the host accumulates only the bounded cue queue;
    * **monotonic accumulation**: cues are appended in media-time order, the
      coverage end only ever moves forward, and a non-monotonic or gapped
      chunk is refused (``out_of_order``) instead of silently reordered;
    * **stale rejection, unchanged**: every chunk is checked against a FRESH
      actual Rust state, with the same full four-field identity comparison as
      the windowed path — a superseded session (seek/open/Apply) can never
      publish a cue, and a bridge read failure fails the pass closed;
    * **latency measurement, additive**: when the spawned worker carries the
      explicit ``--latency`` flag, every chunk line additionally carries its
      own bounded ``decode_ms``/``infer_ms``/``total_ms`` durations (strictly
      validated as a complete u32 triple beside the frozen schema). The host
      records them next to its own bounded ``publish_ms`` — the elapsed fresh
      Rust state read plus publication of that chunk — in the snapshot's
      additive ``latency`` object: measured separately, never summed, and
      dropped by every terminal transition exactly like the cues;
    * **cancel always reaps**: ``stop`` terminates, kills and closes the owned
      child on every exit path and joins the reader thread bounded, so the
      thread is provably dead afterwards;
    * **no auto-trigger**: the pass exists only between an explicit Start and
      its Stop/completion, and it never arms, ACKs or releases a Rust hold:
      the pre-pass runs BEFORE playback and only reads bridge state.
    """

    def __init__(self, command, *, identity, state_provider,
                 word_times: bool = False,
                 max_cues: int = FULLFILE_MAX_CUES,
                 max_response_bytes: int = FULLFILE_RESPONSE_BYTES) -> None:
        if (not isinstance(command, list) or not command
                or not all(isinstance(part, str) for part in command)):
            raise AnalysisConfigError("bad_command")
        if not isinstance(identity, dict) or set(identity) != set(IDENTITY_KEYS):
            raise AnalysisConfigError("bad_identity")
        if not callable(state_provider):
            raise AnalysisConfigError("bad_config")
        self.command = list(command)
        self._condition = threading.Condition(threading.RLock())
        self._identity = dict(identity)
        self._state_provider = state_provider
        self._word_times = word_times
        self._max_cues = max_cues
        self._max_response_bytes = max_response_bytes
        self._enabled = True
        self._status = FULLFILE_STATUS_ANALYZING
        self._error = None
        self._coverage = None            # {"start_ms","end_ms"} union
        self._covered_end = None         # monotonic analyzed end, ms
        self._cues: list[dict] = []      # monotonic, bounded queue
        self._word_count = 0             # bounded additive word queue
        # The additive latency measurement: the last published chunk's own
        # worker-measured durations beside the host's own publish duration,
        # plus the count of measured chunks. None until the first measured
        # chunk, and reset on every terminal transition.
        self._latency: dict | None = None
        self._measured_chunks = 0
        self._eof = False
        self._cancelled = False
        self._terminal = False           # ready/error/cancelled: final
        self._process: subprocess.Popen | None = None
        self._reader: threading.Thread | None = None
        self._stderr: threading.Thread | None = None

    # -- lifecycle ---------------------------------------------------------

    @property
    def running(self) -> bool:
        with self._condition:
            return self._enabled and not self._terminal

    @property
    def worker(self):
        """The owned child process handle (None when not started)."""
        return self._process

    @property
    def reader_thread(self):
        return self._reader

    def start(self) -> None:
        """Spawn the owned worker and its bounded reader thread."""
        try:
            self._process = subprocess.Popen(
                self.command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, close_fds=True,
            )
        except OSError:
            # A spawn failure is a terminal, code-only state; never a retry.
            self._fail("worker_spawn_failed")
            return
        self._stderr = threading.Thread(target=self._drain_stderr, daemon=True)
        self._stderr.start()
        self._reader = threading.Thread(target=self._reader_loop,
                                        name="tihulu-analysis-fullfile",
                                        daemon=True)
        self._reader.start()

    def stop(self, code: str = FULLFILE_STOPPED_CODE) -> dict:
        """Cancel the pass: ALWAYS reap the child and prove the thread dead.

        Called from HTTP handlers and shutdown, never from the reader thread
        itself (which never joins). The reap happens outside the pass
        condition, so no lock is ever held while a child is waited on.
        """
        with self._condition:
            first_stop = not self._terminal
            if first_stop:
                self._enabled = False
                self._cancelled = True
                self._status = FULLFILE_STATUS_CANCELLED
                self._terminal = True
                self._condition.notify_all()
        self._reap()
        reader = self._reader
        current = threading.current_thread()
        if reader is not None and reader is not current:
            reader.join(timeout=FULLFILE_THREAD_JOIN_S)
            if reader.is_alive():      # pragma: no cover - defensive
                # A reader still blocked after the child died: closing the
                # pipe it reads must end it, and the join stays bounded.
                self._close_pipes()
                reader.join(timeout=FULLFILE_THREAD_JOIN_S)
        if self._stderr is not None and self._stderr is not current:
            self._stderr.join(timeout=FULLFILE_THREAD_JOIN_S)
        return self.snapshot()

    def snapshot(self) -> dict:
        with self._condition:
            return {
                "ok": True,
                "enabled": self._enabled,
                "status": self._status,
                "error": self._error,
                "identity": dict(self._identity) if self._identity else None,
                "coverage": dict(self._coverage) if self._coverage else None,
                "cues": [dict(cue) for cue in self._cues],
                "eof": self._eof,
                "cancelled": self._cancelled,
                "words": _word_count(self._cues),
                "latency": dict(self._latency) if self._latency else None,
            }

    # -- owned child -------------------------------------------------------

    def _reap(self) -> None:
        """Terminate, kill, wait and close the owned child; never join here."""
        process = self._process
        if process is None:
            return
        if process.poll() is None:
            try:
                process.terminate()
            except OSError:              # pragma: no cover - defensive
                pass
            try:
                process.wait(timeout=FULLFILE_REAP_WAIT_S)
            except subprocess.TimeoutExpired:
                try:
                    process.kill()
                except OSError:          # pragma: no cover - defensive
                    pass
                try:
                    process.wait(timeout=FULLFILE_KILL_WAIT_S)
                except subprocess.TimeoutExpired:  # pragma: no cover
                    pass
        self._close_pipes()

    def _close_pipes(self) -> None:
        process = self._process
        if process is None:
            return
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:          # pragma: no cover - defensive
                    pass

    def _drain_stderr(self) -> None:
        process = self._process
        if process is None or process.stderr is None:
            return
        total = 0
        while True:
            try:
                data = os.read(process.stderr.fileno(), 8192)
            except (OSError, ValueError):
                return
            if not data:
                return
            total += len(data)
            if total > 4096:
                total = 4096              # keep draining, stop counting

    # -- bounded reader ----------------------------------------------------

    def _reader_loop(self) -> None:
        process = self._process
        if process is None or process.stdout is None:   # pragma: no cover
            return
        try:
            while True:
                line = process.stdout.readline(self._max_response_bytes + 1)
                if not line:
                    break                 # EOF: the worker is finished
                if (len(line) > self._max_response_bytes
                        or not line.endswith(b"\n")):
                    self._fail("worker_oversized")
                    return
                try:
                    response = json.loads(line.decode("utf-8"))
                    if (len(line) > FULLFILE_RESPONSE_BYTES
                            and line != (json.dumps(response) + "\n").encode("ascii")):
                        self._fail("worker_oversized")
                        return
                except (UnicodeDecodeError, ValueError, RecursionError):
                    self._fail("worker_protocol")
                    return
                if not self._accept(response):
                    return                # _accept failed the pass closed
        except (OSError, ValueError):
            self._fail("worker_closed")
            return
        with self._condition:
            terminal, eof = self._terminal, self._eof
        if terminal:
            return                        # already ready/error/cancelled
        if eof:
            self._complete()
        else:
            # The worker exited without reporting the end of the file: the
            # pass is incomplete and never claims a complete result.
            self._fail("worker_closed")

    def _accept(self, response) -> bool:
        """Validate one chunk line; publish or fail closed. Never partial."""
        if not isinstance(response, dict) or set(response) not in (
                RESPONSE_KEYS, LATENCY_RESPONSE_KEYS):
            self._fail("worker_protocol")
            return False
        if not valid_latency_fields(response):
            # A partial, negative, over-long or mistyped latency field is a
            # protocol violation: the reading is never repaired or dropped.
            self._fail("worker_protocol")
            return False
        # The host's own bounded publish duration starts at the fresh Rust
        # state read that authorizes this chunk, on the absolute monotonic
        # clock inside THIS process.
        publish_started = time.monotonic()
        if type(response["ok"]) is not bool:
            self._fail("worker_protocol")
            return False
        if not response["ok"]:
            # One terminal code-only worker failure (bad CLI, bad media,
            # decoder/backend failure): surfaced exactly as reported.
            code = response["error"]
            if not isinstance(code, str) or not SHORT_CODE.fullmatch(code):
                self._fail("worker_protocol")
            else:
                self._fail(code)
            return False
        if not u32_str(response["request_id"]):
            self._fail("worker_protocol")
            return False
        if response["identity"] != self._identity:
            # The echoed identity drifted: a stale or foreign response is
            # rejected exactly like the windowed path rejects one.
            self._fail("stale_response")
            return False
        start, end = response["analyzed_start_ms"], response["analyzed_end_ms"]
        if not (position_str(start) and position_str(end)):
            self._fail("worker_protocol")
            return False
        start_ms, end_ms = int(start), int(end)
        with self._condition:
            covered_end = self._covered_end
        if covered_end is not None and start_ms != covered_end:
            # A streaming pass is exactly contiguous: a replayed, overlapping
            # or gapped chunk would silently reorder or omit media time.
            self._fail("out_of_order")
            return False
        if end_ms < start_ms or (response["eof"] is False and end_ms <= start_ms):
            self._fail("out_of_order")
            return False
        # Stale rejection against a FRESH actual Rust state: a bridge read
        # failure fails closed instead of authorizing a stale chunk.
        fresh = self._state_provider()
        if fresh is None:
            self._fail("bridge_invalid")
            return False
        if fresh != self._identity:
            self._fail("stale_response")
            return False
        cues = response["cues"]
        if not isinstance(cues, list) or len(cues) > MAX_CUES:
            self._fail("worker_protocol")
            return False
        validated = []
        words_added = 0
        previous_word_end = start_ms
        for cue in cues:
            # The additive word-level extension rides ONLY on a cue whose
            # frozen three fields validate exactly as before: a cue with an
            # unexpected field is still a protocol violation.
            if not isinstance(cue, dict) or set(cue) not in (
                    CUE_KEYS, CUE_KEYS_WORDS):
                self._fail("worker_protocol")
                return False
            if not (position_str(cue["start_ms"])
                    and position_str(cue["end_ms"])):
                self._fail("worker_protocol")
                return False
            cue_start, cue_end = int(cue["start_ms"]), int(cue["end_ms"])
            if (cue_start < start_ms or cue_end > end_ms
                    or cue_end <= cue_start):
                self._fail("worker_protocol")
                return False
            if not valid_text_size(cue["text"], MAX_CUE_TEXT_BYTES):
                self._fail("worker_protocol")
                return False
            entry = {"start_ms": cue["start_ms"],
                     "end_ms": cue["end_ms"],
                     "text": cue["text"]}
            if "words" in cue:
                if not self._word_times:
                    self._fail("worker_protocol")
                    return False
                # Strictly bounded word-level timing inside this cue: it is
                # validated with the same strictness as the cue itself and
                # never reordered, clamped or invented.
                if not valid_words(cue["words"], start_ms=max(cue_start, previous_word_end),
                                   end_ms=cue_end):
                    self._fail("worker_protocol")
                    return False
                if cue["words"]:
                    previous_word_end = int(cue["words"][-1]["end_ms"])
                words_added += len(cue["words"])
                if words_added > MAX_WORDS:
                    self._fail("worker_protocol")
                    return False
                entry["words"] = list(cue["words"])
            validated.append(entry)
        if type(response["eof"]) is not bool:
            self._fail("worker_protocol")
            return False
        # The worker's own bounded latency readings, when this chunk carried
        # the complete additive triple (an older worker reports none, and the
        # host then records no measurement at all instead of inventing one).
        latency = ({key: response[key] for key in LATENCY_KEYS}
                   if LATENCY_KEY_SET <= set(response) else None)
        terminal_here = False
        with self._condition:
            if self._terminal:
                return False             # cancelled meanwhile: never publish
            self._cues.extend(validated)
            self._word_count += words_added
            if len(self._cues) > self._max_cues:
                # Overflow is refused, never silently truncated: a partial
                # queue must never look like a complete pass.
                self._error = "too_many_cues"
                self._status = FULLFILE_STATUS_ERROR
                self._enabled = False
                self._terminal = True
                self._cues = []
                self._word_count = 0
                self._latency = None
                self._measured_chunks = 0
                self._coverage = None
                self._covered_end = None
                self._eof = False
                self._condition.notify_all()
                terminal_here = True
            elif self._word_count > FULLFILE_MAX_WORDS:
                # The additive word queue is bounded exactly like the cue
                # queue: an overflow is refused, never truncated.
                self._error = FULLFILE_TOO_MANY_WORDS_CODE
                self._status = FULLFILE_STATUS_ERROR
                self._enabled = False
                self._terminal = True
                self._cues = []
                self._word_count = 0
                self._latency = None
                self._measured_chunks = 0
                self._coverage = None
                self._covered_end = None
                self._eof = False
                self._condition.notify_all()
                terminal_here = True
            else:
                self._covered_end = (end_ms if covered_end is None
                                     else max(covered_end, end_ms))
                self._coverage = {"start_ms": "0",
                                  "end_ms": str(self._covered_end)}
                self._eof = bool(response["eof"])
                if latency is not None:
                    # The worker's own readings, published exactly as
                    # reported, beside the host's own publish duration: two
                    # separately measured fields, never summed or averaged.
                    self._measured_chunks += 1
                    self._latency = {
                        "decode_ms": latency["decode_ms"],
                        "infer_ms": latency["infer_ms"],
                        "total_ms": latency["total_ms"],
                        PUBLISH_LATENCY_KEY: str(elapsed_ms(publish_started)),
                        "chunks": self._measured_chunks,
                    }
                self._condition.notify_all()
                if self._eof:
                    self._status = FULLFILE_STATUS_READY
                    self._enabled = False
                    self._terminal = True
                    self._condition.notify_all()
                    terminal_here = True
        if terminal_here:
            # The pass ended on this chunk: reap the owned child OUTSIDE the
            # pass condition, so a concurrent snapshot is never blocked by a
            # bounded process wait. A live pass keeps its worker.
            self._reap()
        return True

    # -- terminal transitions ----------------------------------------------

    def _fail(self, code: str) -> None:
        with self._condition:
            if self._terminal:
                return
            self._enabled = False
            self._error = code
            self._status = FULLFILE_STATUS_ERROR
            self._terminal = True
            # A terminal failure invalidates the session exactly like the
            # windowed path drops its work: stale or unverifiable cues must
            # never stay published.
            self._cues = []
            self._word_count = 0
            self._latency = None
            self._measured_chunks = 0
            self._coverage = None
            self._covered_end = None
            self._eof = False
            self._condition.notify_all()
        self._reap()

    def _complete(self) -> None:
        with self._condition:
            if self._terminal:
                return
            self._eof = True
            self._enabled = False
            self._status = FULLFILE_STATUS_READY
            self._terminal = True
            self._condition.notify_all()
        self._reap()


class AnalysisController:
    """Bounded asynchronous analysis controller for one host-owned bridge.

    One dedicated daemon thread runs one event loop and one pump task; HTTP
    handlers only publish bounded snapshots and post signals, so media
    streaming, playback and inference never block a request handler.
    """

    def __init__(self, *, bridge, media, config, poll_s=ACTIVE_POLL_S,
                 idle_poll_s=IDLE_POLL_S,
                 startup_deadline_s=DEFAULT_STARTUP_DEADLINE_S,
                 inference_deadline_s=DEFAULT_INFERENCE_DEADLINE_S,
                 translation: Optional[TranslationController] = None) -> None:
        if config is None:
            raise AnalysisConfigError("bad_config")
        # The optional translation controller: never enabled implicitly and
        # never a Rust intent sender. Unconfigured hosts keep the previous
        # snapshot shape exactly.
        self._translation = translation
        self._bridge = bridge
        self._media = media
        self._config = config
        self._window_ms = int(config.window_ms)
        # Named profiles of the EXISTING configurable fields: bounded,
        # in-memory only (no new file format). The default profile is the
        # host-configured config itself; it is never stored, mutated or
        # deleted, and selecting it restores that exact configuration.
        self._base_config = config
        self._profiles: dict[str, dict] = {}
        self._active_profile = DEFAULT_PROFILE_NAME
        self._poll_s = max(0.02, float(poll_s))
        self._idle_poll_s = max(0.02, float(idle_poll_s))
        self._startup_deadline_s = float(startup_deadline_s)
        self._inference_deadline_s = float(inference_deadline_s)
        self._media_id = media.media_id() if media is not None else None
        # Published snapshot state (bounded, guarded).
        self._condition = threading.Condition(threading.RLock())
        self._enabled = False
        self._status = STATUS_IDLE
        self._error = None
        self._identity = None            # captured AFTER arming
        self._coverage = None            # {"start_ms","end_ms"} union, current id
        self._covered_start = None       # contiguous analyzed window start, ms
        self._covered_end = None         # contiguous analyzed window end, ms
        self._cues: list[dict] = []      # current identity only, bounded
        self._eof = False
        self._control = None             # last actual Rust bridge response
        self._playhead = 0               # actual Rust state, not a worker claim
        self._armed = False              # an analysis-owned hold is applied
        self._released = False           # the initial ACK already released
        self._finished = False           # EOF reached: nothing left to decode
        self._eof_release = False        # the recorded own-release identity
        self._pending_stop = False
        # Bounded private retry state (native context growth).
        self._pending_position = None    # position of the window in flight
        self._pending_window = None      # its actual window size
        self._retries_used = 0           # retries spent at this position
        self._supervisor = None
        # The optional whole-file pre-pass: a SEPARATE explicitly started
        # session that never shares the windowed hold, worker or pump.
        self._fullfile: Optional[FullFilePass] = None
        # Asynchronous machinery.
        self._loop = None
        self._thread = None
        self._ready = threading.Event()
        self._wake = None
        self._quit = None

    # -- lifecycle ---------------------------------------------------------

    def start(self) -> None:
        """Start the bounded loop; spawns no worker and loads no model."""
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._loop_thread,
                                        name="tihulu-analysis", daemon=True)
        self._thread.start()
        self._ready.wait(timeout=5.0)     # bounded: the loop is running
        if self._translation is not None:
            self._translation.start()     # bounded only: no worker, no enable

    def shutdown(self, timeout: float = SHUTDOWN_TIMEOUT_S) -> None:
        """Stop the controller, then its owned worker; the bridge survives.

        The translation controller (and its owned worker) is stopped FIRST,
        outside the analysis condition: no thread is ever joined while a
        foreign lock is held.
        """
        # The whole-file pre-pass is stopped first as well: its owned child is
        # reaped and its reader thread joined bounded, outside every lock.
        self.stop_fullfile()
        translation = self._translation
        if translation is not None:
            translation.shutdown(timeout=timeout)
        loop = self._loop
        if loop is None or self._thread is None or not self._thread.is_alive():
            self._release_owned()
            return
        # Drop the owned worker first so an in-flight request unwinds.
        self._cancel_owned("host_shutdown")
        try:
            future = asyncio.run_coroutine_threadsafe(self._shutdown_async(), loop)
            future.result(timeout=timeout)
        except Exception:                # bounded: never wait forever here
            pass
        if self._thread is not None:
            self._thread.join(timeout=timeout)
        self._loop = None
        self._release_owned()

    async def _shutdown_async(self) -> None:
        if self._quit is not None:
            self._quit.set()

    def _loop_thread(self) -> None:
        loop = asyncio.new_event_loop()
        self._loop = loop
        try:
            asyncio.set_event_loop(loop)
            loop.run_until_complete(self._serve())
        finally:
            asyncio.set_event_loop(None)
            try:
                loop.close()
            except RuntimeError:         # pragma: no cover - defensive
                pass

    async def _serve(self) -> None:
        self._wake = asyncio.Event()
        self._quit = asyncio.Event()
        pump = asyncio.create_task(self._pump_loop(), name="tihulu-analysis-pump")
        self._ready.set()
        try:
            await self._quit.wait()
        finally:
            pump.cancel()
            try:
                await pump
            except (asyncio.CancelledError, Exception):
                pass
            self._release_owned()

    # -- HTTP actions ------------------------------------------------------

    def start_analysis(self) -> dict:
        """Explicit Start: enable analysis; arming happens in the pump."""
        with self._condition:
            self._enabled = True
            self._released = False
            self._finished = False
            self._eof_release = False
            self._retries_used = 0
            self._error = None
            if self._status in (STATUS_IDLE, STATUS_UNAVAILABLE, STATUS_ERROR):
                self._status = STATUS_ANALYZING
            self._condition.notify_all()
            payload = self._snapshot_locked()
        self._wake_now()
        return payload

    def stop_analysis(self) -> dict:
        """Explicit Stop: drop owned work and release only the owned hold.

        The request handler only *signals*: the bounded pump performs the
        bridge release and the owned-worker reap, so no inference, bridge
        round trip or process join ever blocks a request handler.
        """
        with self._condition:
            had_work = self._enabled
            self._enabled = False
            if had_work:
                self._pending_stop = True
            self._condition.notify_all()
        # Prompt translation teardown even when the pump is inside a long
        # ASR request: bounded, never joins, never under the ASR condition.
        self._stop_translation_for_asr()
        self._wake_now()
        return self.snapshot()

    # -- whole-file pre-pass (explicit Start/Stop only) ---------------------

    def start_fullfile(self) -> dict:
        """Explicit Start of the whole-file pre-pass; never implicit.

        The frozen legacy semantics are a user-controlled FULL-FILE offline
        pre-pass BEFORE playback that produces complete, time-coded cues for
        the whole file. The host side is a separate bounded session: it
        binds the CURRENT actual Rust identity (a fresh state read, exactly
        like the windowed identity rules), spawns the real worker in
        whole-file mode and streams its bounded chunk lines. Nothing is
        armed, ACKed or released here — the pre-pass runs before playback
        and only reads bridge state.
        """
        with self._condition:
            current = self._fullfile
            if current is not None and current.running:
                raise AnalysisConfigError("fullfile_running")
        # The configured-media gate reads the CURRENT actual Rust state.
        fresh = self._bridge_state()
        identity = self._identity_of(fresh)
        if (identity is None or self._media_id is None
                or identity["media"] != str(self._media_id)):
            raise AnalysisConfigError("media_not_configured")
        command = build_worker_command(self._config, full=True,
                                       identity=identity, latency=True)
        line_limit = (FULLFILE_WORD_RESPONSE_BYTES if self._config.word_times
                      else FULLFILE_RESPONSE_BYTES)
        fullfile = FullFilePass(command, identity=identity,
                                word_times=self._config.word_times,
                                state_provider=self.fresh_identity,
                                max_response_bytes=line_limit)
        with self._condition:
            current = self._fullfile
            if current is not None and current.running:
                raise AnalysisConfigError("fullfile_running")
            self._fullfile = fullfile
        fullfile.start()      # spawns no model load: the child does that
        return fullfile.snapshot()

    def stop_fullfile(self) -> dict:
        """Explicit Stop of the whole-file pre-pass: cancel always reaps.

        The reap and the bounded reader-thread join happen outside every
        controller lock, so a request handler never waits on a child while
        another thread publishes a snapshot.
        """
        with self._condition:
            fullfile = self._fullfile
        if fullfile is not None:
            fullfile.stop()
        return self.fullfile_snapshot()

    def analysis_diagnostics(self) -> dict:
        """The bounded READ-ONLY readiness report.

        Exactly the frozen legacy contract: the answer to "is ASR usable on
        this machine right now", never a hardware claim. Detected devices are
        NOT probed and never reported as working: the candidate detects
        nothing at all, so the report states the effective configuration and
        the presence of the ALREADY-validated model, and it refuses to
        represent a GPU/NPU selection as a working backend. No RF access, no
        download, no model content read, no inference, no settings write.
        """
        with self._condition:
            snapshot = self._snapshot_locked()
        return {
            "ok": True,
            "policy": DIAGNOSTICS_POLICY,
            "asr_enabled": snapshot.get("enabled") is True,
            "analysis_status": snapshot.get("status"),
            "backend_requested": self._config.backend,
            "device_requested": self._config.device,
            "detected_devices": DIAGNOSTICS_DETECTED_NONE,
            "model_present": self._model_present(),
        }

    def _model_present(self) -> bool:
        """Existence and readability of the already-validated local model.

        No content is read, hashed or executed. A transport-level failure to
        answer reports ``None`` (not probed), never ``False`` (absent): a
        missing answer is not an absent backend.
        """
        try:
            path = Path(self._config.model)
            return path.is_file() and os.access(path, os.R_OK)
        except OSError:
            return None

    def fullfile_snapshot(self) -> dict:
        """The bounded whole-file snapshot; a separate, stable key set."""
        with self._condition:
            fullfile = self._fullfile
        if fullfile is None:
            return {
                "ok": True,
                "enabled": False,
                "status": FULLFILE_STATUS_IDLE,
                "error": None,
                "identity": None,
                "coverage": None,
                "cues": [],
                "eof": False,
                "cancelled": False,
                "words": 0,
                "latency": {},
            }
        return fullfile.snapshot()

    # -- named configuration profiles (explicit CRUD) -----------------------

    def profile_snapshot(self) -> dict:
        """The bounded profile surface: names and the active selection only.

        No model path, model name, backend token, decoder/CLI path or
        interpreter is ever surfaced here — exactly like the analysis
        snapshot below — so a profile's payload travels in and never back
        out. The always-available default profile is listed like any other.
        """
        with self._condition:
            names = sorted(self._profiles) + [DEFAULT_PROFILE_NAME]
            active = self._active_profile
        return {
            "ok": True,
            "active": active,
            "default": DEFAULT_PROFILE_NAME,
            "max": MAX_PROFILES,
            "profiles": [{"name": name, "active": name == active}
                         for name in names],
        }

    def profile_create(self, name, profile) -> dict:
        """Create ONE named profile; the payload is validated before storage."""
        error = self._profile_writable(name)
        if error:
            raise AnalysisConfigError(error)
        error = validate_profile(profile, media=self._base_config.media)
        if error:
            raise AnalysisConfigError(error)
        with self._condition:
            if name in self._profiles:
                raise AnalysisConfigError("profile_exists")
            if len(self._profiles) >= MAX_PROFILES:
                raise AnalysisConfigError("too_many_profiles")
            self._profiles[name] = self._profile_copy(profile)
        return self.profile_snapshot()

    def profile_update(self, name, profile) -> dict:
        """Replace ONE existing profile; the default is never overwritten."""
        error = self._profile_writable(name)
        if error:
            raise AnalysisConfigError(error)
        error = validate_profile(profile, media=self._base_config.media)
        if error:
            raise AnalysisConfigError(error)
        with self._condition:
            if name not in self._profiles:
                raise AnalysisConfigError("profile_unknown")
            self._profiles[name] = self._profile_copy(profile)
        return self.profile_snapshot()

    def profile_delete(self, name) -> dict:
        """Delete ONE stored profile; the default and the active one stay."""
        error = validate_profile_name(name)
        if error:
            raise AnalysisConfigError(error)
        with self._condition:
            if name == DEFAULT_PROFILE_NAME:
                raise AnalysisConfigError("default_profile")
            if name not in self._profiles:
                raise AnalysisConfigError("profile_unknown")
            if name == self._active_profile:
                # Deleting the ACTIVE profile would silently change the
                # configuration: the default is selected explicitly instead.
                raise AnalysisConfigError("profile_active")
            del self._profiles[name]
        return self.profile_snapshot()

    def profile_select(self, name) -> dict:
        """Apply ONE stored profile to the CPU slot for FUTURE spawns only.

        Selecting never starts, stops, arms, ACKs or releases anything: an
        in-flight worker keeps the command line it was spawned with, the
        session identity is untouched (a profile may not re-point media) and
        the published cues/coverage stay owned by that unchanged identity.
        The next explicit Start — windowed or whole-file — spawns the worker
        from the selected profile. Selecting the default profile restores the
        host-configured configuration byte for byte.
        """
        error = validate_profile_name(name)
        if error:
            raise AnalysisConfigError(error)
        with self._condition:
            stored = self._profiles.get(name)
        if name != DEFAULT_PROFILE_NAME:
            if stored is None:
                raise AnalysisConfigError("profile_unknown")
            # Re-validated with the SHIPPED validator at selection time: a
            # profile whose model, decoder or native CLI disappeared after
            # it was stored is refused, never spawn-failed later.
            error = validate_profile(stored, media=self._base_config.media)
            if error:
                raise AnalysisConfigError(error)
        with self._condition:
            self._config = (AnalysisConfig(**stored) if stored is not None
                            else self._base_profile_config())
            self._window_ms = int(self._config.window_ms)
            self._active_profile = name
        return self.profile_snapshot()

    def _base_profile_config(self) -> AnalysisConfig:
        """A FRESH config object carrying the exact host-configured values."""
        base = self._base_config
        return AnalysisConfig(**{key: getattr(base, key)
                                 for key in PROFILE_KEYS})

    @staticmethod
    def _profile_copy(profile: dict) -> dict:
        """A bounded defensive copy of a validated profile payload."""
        return {key: profile[key] for key in PROFILE_KEYS}

    @staticmethod
    def _profile_writable(name) -> str | None:
        """Create/Update target: a bounded name that is never the default."""
        error = validate_profile_name(name)
        if error:
            return error
        if name == DEFAULT_PROFILE_NAME:
            return "default_profile"
        return None

    def snapshot(self) -> dict:
        with self._condition:
            return self._snapshot_locked()

    def _snapshot_locked(self) -> dict:
        snapshot = {
            "ok": True,
            "available": True,
            "enabled": self._enabled,
            "status": self._status,
            "error": self._error,
            "identity": self._identity_snapshot(),
            "coverage": dict(self._coverage) if self._coverage else None,
            "cues": [dict(cue) for cue in self._cues],
            "eof": self._eof,
            "control": dict(self._control) if self._control else None,
        }
        if self._translation is not None:
            # Configured hosts always carry the full object; the HTTP layer
            # reports null when no controller exists at all.
            snapshot["translation"] = self._translation.snapshot()
        return snapshot

    def _identity_snapshot(self) -> dict | None:
        identity = self._identity
        if not identity:
            return None
        return {key: identity[key] for key in IDENTITY_KEYS}

    # -- bridge access (one owned bridge instance gates everything) --------

    def _bridge_state(self) -> dict:
        return self._bridge.command({"command": "state", "args": []})

    def _bridge_internal(self, command: str, args=()) -> dict:
        """Private same-process adapter for analysis intents."""
        return self._bridge.internal(command, args)

    def _publish_control(self, control: dict) -> None:
        with self._condition:
            self._control = dict(control)
            self._playhead = _safe_int(control.get("playhead_ms"), self._playhead)
            self._condition.notify_all()

    @staticmethod
    def _identity_of(control: dict) -> dict | None:
        identity = {}
        for key in IDENTITY_KEYS:
            value = control.get(key)
            if not isinstance(value, str) or not value.isdecimal():
                return None
            identity[key] = value
        return identity

    def _position_of(self, control: dict) -> int:
        return _safe_int(control.get("playhead_ms"), self._playhead)

    def _current_position(self) -> int:
        """The actual Rust playhead from the last bounded state poll."""
        with self._condition:
            return self._playhead

    # -- owned worker ------------------------------------------------------

    def _spawn_worker(self):
        """Spawn one owned worker for the current config; reuse its model."""
        command = build_worker_command(self._config)
        supervisor = Supervisor(
            command, startup_deadline_s=self._startup_deadline_s,
            inference_deadline_s=self._inference_deadline_s,
            position_provider=self._current_position)
        with self._condition:
            self._supervisor = supervisor
        return supervisor

    def _cancel_owned(self, code: str) -> None:
        """Terminate and reap only the owned worker; nothing else is touched."""
        with self._condition:
            supervisor = self._supervisor
            self._supervisor = None
        if supervisor is not None:
            supervisor.cancel(code)

    def _release_owned(self) -> None:
        self._cancel_owned("host_shutdown")
        if self._armed:
            self._bridge_stop_analysis()
        with self._condition:
            self._armed = False

    def _bridge_stop_analysis(self):
        """Release the owned pause; return the post-release control or None.

        A bridge failure, a refused stop or a failed re-read returns None so a
        caller never adopts an identity it could not verify. The `stop_analysis`
        intent itself advances the Rust generation counter, so the returned
        control is the ONLY source for a verified post-release identity.
        """
        control = None
        try:
            response = self._bridge_internal("stop_analysis")
            if response.get("ok"):
                control = self._bridge_state()
                self._publish_control(control)
        except Exception:
            control = None
        with self._condition:
            self._armed = False
        return control

    # -- bounded pump ------------------------------------------------------

    def _wake_now(self) -> None:
        loop = self._loop
        if loop is None:
            return
        try:
            loop.call_soon_threadsafe(self._set_wake)
        except RuntimeError:             # loop is closing
            pass

    def _set_wake(self) -> None:
        event = self._wake
        if event is not None:
            event.set()

    async def _pace(self) -> None:
        with self._condition:
            interval = self._poll_s if self._enabled else self._idle_poll_s
            event = self._wake
        if event is None:                # pragma: no cover - defensive
            return
        try:
            await asyncio.wait_for(event.wait(), timeout=interval)
        except TimeoutError:
            pass
        finally:
            event.clear()

    async def _pump_loop(self) -> None:
        while True:
            try:
                await self._cycle()
            except asyncio.CancelledError:
                raise
            except Exception as error:   # bounded: never spin on a failure
                self._fail(_short_code(error))
            await self._pace()

    async def _cycle(self) -> None:
        control = self._bridge_state()
        self._publish_control(control)
        if control.get("exhausted"):
            self._fail("exhausted")
            return
        media = control.get("media")
        if media is None or media != self._media_id:
            # No configured media open: idle, or a different (blob) source.
            # A closed/replaced source leaves nothing to translate.
            self._stop_translation_for_asr()
            self._drop_work()
            with self._condition:
                self._identity = None
                self._armed = False
                self._enabled = False
                self._status = STATUS_UNAVAILABLE if media is not None else STATUS_IDLE
                self._condition.notify_all()
            return
        if control.get("state") == "idle":
            # Media was stopped: analysis cannot continue on its own, and a
            # stopped source leaves nothing to translate either.
            self._stop_translation_for_asr()
            self._drop_work()
            with self._condition:
                self._identity = None
                self._armed = False
                self._enabled = False
                self._status = STATUS_IDLE
                self._condition.notify_all()
            return
        if not self._enabled:
            if self._pending_stop or self._armed:
                self._finish_stop()
            return
        identity = self._identity_of(control)
        if identity is None:
            self._fail("bridge_invalid")
            return
        # Full four-field identity guard. The ONLY exception is a finished EOF
        # session that adopted the exact identity its own verified
        # stop_analysis reported: that identity is already current, so nothing
        # to reconcile. Every other difference — a generation-only one
        # included — means a newer session replaced ours.
        if self._identity is not None and identity != self._identity:
            self._drop_work()
            # A superseded session invalidates translation work too, exactly
            # like _reconcile_new_session does: stale source cues must never
            # reach the translator or the overlay. Without this, a NEW session
            # that produces no cue yet (a silent seek, the pump idle at a
            # session boundary, a near-EOF window with nothing to decode)
            # would keep the PREVIOUS session's translation identity and cues
            # in the host snapshot forever. Explicit translation stays
            # enabled: this is an invalidation, never a Stop. Called outside
            # the analysis lock, so the bounded worker cancel can never
            # deadlock against the translation thread.
            self._invalidate_translation()
            with self._condition:
                self._identity = None
                self._armed = False
                self._released = False
                self._finished = False
                self._eof_release = False
                self._retries_used = 0
                self._condition.notify_all()
            return
        position = self._position_of(control)
        self._purge_expired(position)
        if self._finished:
            # EOF was reached and no newer session superseded it: nothing left
            # to decode, the state and the cues already delivered stay valid
            # until they expire.
            self._set_status(STATUS_READY)
            return
        if self._eof and (self._covered_end is None
                         or position >= self._covered_end):
            # The analyzed coverage reached the end of the media and playback
            # moved on: nothing more can be decoded, so the analysis session
            # is complete. The owned pause is released (never a user pause)
            # and the delivered cues stay valid.
            self._finish_at_eof()
            return
        # Arm only once per generation: at Start, after a superseding change,
        # or when the analyzed coverage actually underruns the Rust clock.
        if not self._armed and (self._covered_end is None
                                or position >= self._covered_end):
            self._arm(control)
            return
        cursor = self._cursor(position)
        if not self._within_prefetch_bound(position, cursor):
            self._set_status(STATUS_READY if self._covered(position)
                             else STATUS_ANALYZING)
            return
        if self._eof:
            # Real EOF: no further decode, but the state and the cues that are
            # already delivered stay valid until they expire.
            self._set_status(STATUS_READY if self._covered(position)
                             else STATUS_ANALYZING)
            return
        try:
            self._run_window(cursor)
        except Exception as error:
            if not self._enabled:
                self._finish_stop()
            else:
                self._fail(_short_code(error))

    def _run_window(self, position: int) -> None:
        """Run one window, applying the bounded native-context retry.

        The only accepted retry is a larger real window at the SAME position
        and the SAME identity, capped at two per position and never ending
        past the prefetch horizon. The loaded worker and the current hold are
        preserved; nothing is re-armed and nothing falls back silently.

        Every decision is made from a **fresh** Rust state read: a bridge
        failure fails the session closed instead of authorizing a retry from
        a retained clock, and a superseded identity (seek/open/stop) drops the
        old work instead of issuing another request under the old identity.
        """
        with self._condition:
            original_identity = (dict(self._identity)
                                 if self._identity else None)
        window_ms = self._window_ms
        for _attempt in range(MAX_RETRIES_PER_POSITION + 1):
            with self._condition:
                self._pending_position = position
                self._pending_window = window_ms
            try:
                result = self._request_window(position, window_ms)
            except Exception as error:
                if not self._enabled:
                    self._finish_stop()
                    return
                try:
                    control = self._fresh_control()
                except Exception as clock_error:
                    # Fail closed: never authorize a retry from a stale clock.
                    self._fail(_short_code(clock_error))
                    return
                window, reason = retry_plan(
                    code=_short_code(error),
                    hint=getattr(error, "retry_window_ms", None),
                    window_ms=window_ms, position=position,
                    clock=self._position_of(control),
                    base_window_ms=self._window_ms,
                    retries_used=self._retries_used)
                if window is None:
                    self._fail(reason)
                    return
                if not self._same_session(control, original_identity):
                    # A seek/open/stop superseded the request mid-recovery:
                    # drop the old work and reconcile for the new source.
                    self._reconcile_new_session()
                    return
                with self._condition:
                    self._retries_used += 1
                window_ms = window
                continue
            with self._condition:
                self._retries_used = 0        # the budget resets on success
            self._publish_and_settle(result)
            return

    def _fresh_control(self) -> dict:
        """One fresh actual Rust state; a bridge failure is terminal."""
        control = self._bridge_state()
        self._publish_control(control)
        return control

    def _same_session(self, control: dict, identity: dict | None) -> bool:
        """The fresh Rust identity still matches the identity we asked for."""
        if identity is None:
            return False
        with self._condition:
            enabled = self._enabled
        if not enabled:
            return False
        return self._identity_of(control) == identity

    def _reconcile_new_session(self) -> None:
        """A superseded request: drop it; the host stays alive for the new one.

        Same reconciliation as a result that arrives after a seek: no cue
        delivery, no ACK, the owned worker reaped, and the next cycle arms
        the fresh generation. This is not a terminal failure.
        """
        self._drop_work()
        # A superseded session invalidates translation work as well: stale
        # source cues must never reach the translator or the overlay.
        self._invalidate_translation()
        with self._condition:
            self._identity = None
            self._armed = False
            self._released = False
            self._finished = False
            self._retries_used = 0
            self._status = STATUS_ANALYZING
            self._condition.notify_all()

    def _arm(self, control: dict) -> None:
        """Arm the hold and capture the identity only AFTER arming."""
        armed = self._bridge_internal("start_analysis")
        if not armed.get("ok"):
            # The bridge refused to arm: never invent an identity.
            raise SessionError(str(armed.get("error") or "bridge_invalid"))
        # The arm response is an action carrier, not a state: re-read the
        # actual Rust state so `control` never reports a retained pause.
        fresh = self._bridge_state()
        self._publish_control(fresh)
        with self._condition:
            self._identity = self._identity_of(fresh)
            self._armed = True
            self._released = False
            self._finished = False
            self._eof_release = False
            self._retries_used = 0
            # A new generation invalidates the previous cues and coverage.
            self._cues = []
            self._coverage = None
            self._covered_start = None
            self._covered_end = None
            self._eof = False
            self._error = None
            self._status = STATUS_ANALYZING
            self._condition.notify_all()

    def _request_window(self, position: int, window_ms: int):
        """Run exactly one window request, reusing the loaded worker.

        The request position is the coverage cursor, not a worker claim: the
        worker decodes what it is asked for and reports the interval it really
        decoded. A worker that was invalidated (seek/open/Stop/terminal) is
        replaced; a live one keeps its loaded model for adjacent windows.
        """
        supervisor = self._supervisor
        if supervisor is None or supervisor.terminal is not None:
            self._cancel_owned("worker_superseded")
            supervisor = self._spawn_worker()
        with self._condition:
            identity = dict(self._identity)
        return supervisor.request(identity=identity, position_ms=position,
                                  window_ms=window_ms, source="auto")

    def _publish_and_settle(self, result) -> None:
        """Publish cues, extend coverage, and release only a covering hold."""
        fresh = self._bridge_state()
        self._publish_control(fresh)
        # Exact four-field match, always: an in-flight result may never
        # publish or ACK for a superseded session, and a generation-only
        # drift is a superseding session, not an owned release. EOF completion
        # happens in _cycle, never inside this path.
        if self._identity_of(fresh) is None or self._identity_of(fresh) != self._identity:
            # A seek/open/apply happened during inference: no cue delivery and
            # no ACK; the owned worker is reaped as well. The host stays
            # alive: the next cycle arms the fresh generation.
            self._invalidate_translation()
            self._reconcile_new_session()
            return
        start = result.analyzed_start_ms
        end = result.analyzed_end_ms
        playhead = self._position_of(fresh)
        self._merge_coverage(start, end)
        self._merge_cues(result.cues)
        self._eof = bool(result.response["eof"])
        # Validated current-identity publication: every published batch is
        # eligible for translation, including normal prefetch windows. There
        # is NO additional ACK requirement, and the submit never blocks the
        # analysis thread.
        self._fanout_translation(result)
        covers = start <= playhead < end
        if self._armed and covers:
            # The only path that releases: the interval contains the current
            # Rust clock and this generation has not been satisfied yet.
            ack = self._bridge_ack(start, end)
            if ack is not None and ack.get("ok"):
                with self._condition:
                    self._armed = False
                    self._released = True
                    self._status = STATUS_READY
                    self._condition.notify_all()
                return
            with self._condition:
                self._status = STATUS_ANALYZING
                self._condition.notify_all()
            return
        # No owned hold (normal prefetch), or the hold is still owed for a
        # different interval: never re-arm, never ACK, never release.
        self._set_status(STATUS_READY if self._covered(playhead)
                         else STATUS_ANALYZING)

    def fresh_identity(self) -> Optional[Dict[str, str]]:
        """The CURRENT four-field Rust identity, straight from the bridge.

        Never takes the analysis condition lock, so the translation thread
        can call it while its own work is in flight.
        """
        try:
            control = self._bridge_state()
        except Exception:
            return None
        return self._identity_of(control)

    def fresh_playhead(self) -> Optional[int]:
        """The CURRENT actual Rust playhead in ms (never a fabricated clock).

        Reads the same owned bridge state as fresh_identity and is never
        called while a controller lock is held.
        """
        try:
            control = self._bridge_state()
        except Exception:
            return None
        return self._position_of(control)

    def attach_translation(self, controller) -> None:
        """Attach the optional translation controller (host wiring only).

        Robust to the composition order: the shipped host starts the
        analysis loop FIRST and attaches the translation controller
        afterwards, so an attachment onto a RUNNING controller must start
        the translation thread itself. Starting is idempotent and spawns
        nothing: no worker, no model, no enable until an explicit Start.
        """
        self._translation = controller
        if self._thread is not None and self._thread.is_alive():
            controller.start()

    def _fanout_current_translation(self) -> None:
        """Fan out the currently published ASR batch, if it is still fresh."""
        translation = self._translation
        if translation is None:
            return
        with self._condition:
            identity = dict(self._identity) if self._identity else None
            cues = [dict(cue) for cue in self._cues]
        if identity is None or not cues:
            return
        fresh = self.fresh_identity()
        if fresh is None or fresh != identity:
            return
        translation.submit_cues(identity=identity, cues=cues)

    def _fanout_translation(self, result) -> None:
        """Hand the freshly published batch to the translation controller."""
        translation = self._translation
        if translation is None or not result.cues:
            return
        with self._condition:
            identity = dict(self._identity) if self._identity else None
            cues = [dict(cue) for cue in result.cues]
        if identity is None or not cues:
            return
        translation.submit_cues(identity=identity, cues=cues)

    def start_translation(self) -> dict:
        """Explicit translation Start: ASR must be enabled on configured
        media, and the ASR Start never enabled it implicitly."""
        translation = self._translation
        if translation is None:
            raise AnalysisConfigError("translation_unavailable")
        with self._condition:
            if not self._enabled:
                raise AnalysisConfigError("analysis_not_enabled")
        # The configured-media gate reads the CURRENT Rust state.
        fresh = self._bridge_state()
        identity = self._identity_of(fresh)
        if identity is None or self._media_id is None:
            raise AnalysisConfigError("media_not_configured")
        if identity["media"] != str(self._media_id):
            raise AnalysisConfigError("media_not_configured")
        payload = translation.start_translation()
        # Start with already-ready ASR cues: fan the CURRENT valid batch out
        # immediately (fresh identity check) instead of waiting for the next
        # publication, which may never come on a paused playhead.
        self._fanout_current_translation()
        return payload

    def stop_translation(self) -> dict:
        """Explicit translation Stop: translation-only teardown."""
        translation = self._translation
        if translation is None:
            raise AnalysisConfigError("translation_unavailable")
        return translation.stop_translation()

    def _stop_translation_for_asr(self) -> None:
        """ASR Stop / error / source close also disables the translator.

        Distinct from a seek/discontinuity invalidation (which preserves the
        explicit translation enabled state and cancels only the old
        session's work): here translation is DISABLED, its owned worker is
        cancelled and its cues/identity are cleared, because there is no
        longer any ASR feed to translate. ASR Start never re-enables it.

        Bounded and outside every lock: the supervisor's cancel never blocks
        and the translation thread unwinds on its own, so this pump path (or
        an HTTP handler) never joins a thread while a lock is held.
        """
        if self._translation is not None:
            self._translation.stop_translation()

    def _invalidate_translation(self) -> None:
        """ASR stop/error/source drift discards translation work too."""
        if self._translation is not None:
            self._translation.on_session_change()

    def _bridge_ack(self, start: int, end: int):
        """ACK the actual decoded interval with the captured identity."""
        with self._condition:
            identity = dict(self._identity)
        if identity is None:
            return None
        ack = self._bridge_internal("ack", [
            identity["media"], identity["epoch"], identity["revision"],
            identity["generation"], str(start), str(end)])
        # Action carrier: re-read the actual state so a one-off resume never
        # stays published as if the bridge were still asking for it.
        self._publish_control(self._bridge_state())
        return ack

    def _covered(self, position: int) -> bool:
        with self._condition:
            start, end = self._covered_start, self._covered_end
        if start is None or end is None:
            return False
        return start <= position < end

    def _cursor(self, position: int) -> int:
        """Where the next window must start: the contiguous coverage end."""
        with self._condition:
            covered_end = self._covered_end
        if covered_end is not None and covered_end > position:
            return covered_end
        return position

    def _purge_expired(self, position: int) -> None:
        """Drop cues the clock already passed; keep future cues until due."""
        with self._condition:
            kept = [cue for cue in self._cues
                    if _safe_int(cue.get("end_ms"), 0) > position]
            if len(kept) != len(self._cues):
                self._cues = kept
                self._condition.notify_all()

    def _merge_coverage(self, start: int, end: int) -> None:
        """Union the actually decoded windows into contiguous coverage."""
        with self._condition:
            if self._covered_start is None or start > self._covered_end:
                # A gap: the earlier union no longer describes this identity.
                self._covered_start = start
                self._covered_end = end
                self._cues = []
            else:
                self._covered_start = min(self._covered_start, start)
                self._covered_end = max(self._covered_end, end)
            self._coverage = {"start_ms": str(self._covered_start),
                              "end_ms": str(self._covered_end)}
            self._condition.notify_all()

    def _merge_cues(self, cues) -> None:
        """Append cues from one window, bounded and identity-scoped."""
        with self._condition:
            self._cues = (self._cues + [dict(cue) for cue in cues])[-MAX_CUES:]
            self._condition.notify_all()

    def _within_prefetch_bound(self, position: int, cursor: int) -> bool:
        """Analyze at most two windows past the actual Rust clock.

        The bound is applied to where the *next* window would end, so a paused
        or frozen file is never analyzed to its end in the background.
        """
        horizon = position + MAX_WINDOWS_AHEAD * self._window_ms
        return cursor + self._window_ms <= horizon

    def _set_status(self, status: str) -> None:
        with self._condition:
            self._status = status
            self._condition.notify_all()

    def _finish_at_eof(self) -> None:
        """EOF completion: stop decoding, release only the owned pause.

        The only accepted exemption to the full four-field identity guard is
        recorded here: the EXACT identity the Rust bridge reports immediately
        after OUR OWN `stop_analysis` succeeded. It is captured from a fresh
        state read and adopted only when media/epoch/revision still match the
        identity we armed with and the generation advanced, which is precisely
        what that intent does. Anything else leaves the identity untouched, so
        any other generation-only drift still reconciles.
        """
        self._cancel_owned("analysis_eof")
        control = self._bridge_stop_analysis() if self._armed else None
        adopted = False
        with self._condition:
            previous = dict(self._identity) if self._identity else None
            self._armed = False
            self._released = True
            self._finished = True
            self._error = None
            if control is not None and previous is not None:
                released = self._identity_of(control)
                if (released is not None
                        and all(released[key] == previous[key]
                                for key in ("media", "epoch", "revision"))
                        and int(released["generation"]) == int(previous["generation"]) + 1):
                    # Verified own release: adopt this exact identity.
                    self._identity = released
                    self._eof_release = True
                    adopted = True
            # Cues and coverage stay published: they remain valid media-time
            # data for the UI to render until the clock passes them.
            self._status = STATUS_READY
            self._condition.notify_all()
        # A verified own release advanced the generation, so the translator's
        # identity is definitively from a session that no longer exists. The
        # stale translation work is invalidated here — outside the analysis
        # lock, bounded, and WITHOUT disabling translation and without any
        # manual pause override — so a terminal EOF never leaves a stale
        # translated snapshot (and no Rust ACK is ever issued by translation).
        if adopted:
            self._invalidate_translation()

    # -- failure and stop transitions --------------------------------------

    def _drop_work(self) -> None:
        """Invalidate cues, results and the owned worker."""
        self._cancel_owned("worker_invalidated")
        with self._condition:
            self._cues = []
            self._coverage = None
            self._covered_start = None
            self._covered_end = None
            self._eof = False
            self._released = False
            self._finished = False
            self._eof_release = False
            self._retries_used = 0
            self._condition.notify_all()

    def _finish_stop(self) -> None:
        """Stop transition: release only the analysis-owned hold."""
        self._stop_translation_for_asr()
        self._cancel_owned("analysis_stopped")
        if self._armed:
            self._bridge_stop_analysis()
        self._drop_work()
        with self._condition:
            self._identity = None
            self._armed = False
            self._enabled = False
            self._error = None
            self._status = STATUS_IDLE
            self._pending_stop = False
            self._condition.notify_all()

    def _fail(self, code: str) -> None:
        """Terminal failure: Stop AI releases the owned hold, never a user pause."""
        self._stop_translation_for_asr()
        self._cancel_owned(code)
        if self._armed:
            self._bridge_stop_analysis()
        self._drop_work()
        with self._condition:
            self._identity = None
            self._armed = False
            self._enabled = False
            self._error = code
            self._status = STATUS_ERROR
            self._pending_stop = False
            self._condition.notify_all()
