#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Bounded analysis-session supervisor and Rust bridge client for Portable Next.

Library only (no daemon, no HTTP, no GUI, no clocks of its own): the host or
the thin CLI composes one [`Supervisor`] (one owned analysis worker process)
with one [`BridgeClient`] (one owned Rust `tihulu-playback-bridge` process).

Guarantees enforced here, matching the reviewed
`docs/portable-next/BRIDGE-CONTRACT.md` and the worker contract:

* one outstanding request per worker; requests bounded at 4096 bytes and
  responses at 64 KiB **before** any unbounded buffering;
* identity (`media`/`epoch`/`revision`/`generation`, u64 decimal strings with
  length guards) is validated on the way out and the response identity must
  match exactly — a stale response can never ACK or replay;
* correlation `request_id` is a u32 decimal string and must be echoed;
* worker deadlines are separate from the 2 s bridge timeout and configurable
  (`startup_deadline_s` bounds the first request, which also pays for model
  load; `inference_deadline_s` bounds every later request); both are capped
  at 120 s and exceeding either fails terminally;
* every failure path terminates and reaps **only** the owned child; stdout
  and stderr are drained by bounded, daemonised, portable threads;
* EOF, oversized lines, invalid UTF-8 and invalid JSON fail closed;
* the one known optional response extension is a native boundary retry hint:
  ``retry_window_ms`` is accepted only next to ``ok:false`` and
  ``native_context_required``, as a strict int inside 2000..20000 and strictly
  above the request's own window, and is surfaced on `SessionError` without
  cancelling the worker (graceful, never an ACK, never a result).
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time

MAX_REQUEST_BYTES = 4096
MAX_RESPONSE_BYTES = 64 * 1024
MAX_DEADLINE_S = 120.0
BRIDGE_TIMEOUT_S = 2.0          # Host/Rust bridge is local; model load is not.
MAX_COUNTER_DIGITS = 20
U64_MAX = 2 ** 64 - 1
U32_MAX = 2 ** 32 - 1
WINDOW_MS_MIN = 2_000
WINDOW_MS_MAX = 20_000
POSITION_MS_MAX = 6 * 3600 * 1000
MAX_CUES = 64
MAX_CUE_TEXT_BYTES = 400
MAX_STDERR_BYTES = 4096
STARTUP_GRACE_S = 0.25                   # Bounded spawn-failure detection window
DECIMALS = re.compile(r"[0-9]+")
LANGUAGE = re.compile(r"[a-z]{2,3}")
DEVICES = ("cpu", "cuda")
IDENTITY_KEYS = ("media", "epoch", "revision", "generation")
RESPONSE_KEYS = {
    "ok", "request_id", "identity", "analyzed_start_ms", "analyzed_end_ms",
    "cues", "eof", "error",
}
RETRY_WINDOW_KEY = "retry_window_ms"       # the one known optional extension
NATIVE_CONTEXT_CODE = "native_context_required"
BRIDGE_ARITY = {
    "open": 1, "play": 0, "pause": 0, "resume": 0, "position": 1, "seek": 1,
    "start_analysis": 0, "stop_analysis": 0, "apply": 1, "appearance": 0,
    "stop": 0, "state": 0, "ack": 6,
}


class SessionError(Exception):
    """Short, code-only failure; never carries raw paths.

    ``retry_window_ms`` is the worker's bounded native-boundary retry hint and
    defaults to ``None`` for every pre-existing failure (backward compatible).
    """

    def __init__(self, code: str, retry_window_ms: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.retry_window_ms = retry_window_ms


def decimal_str(value: object) -> bool:
    return isinstance(value, str) and DECIMALS.fullmatch(value) is not None


def u64_str(value: object) -> bool:
    return (isinstance(value, str) and 1 <= len(value) <= MAX_COUNTER_DIGITS
            and DECIMALS.fullmatch(value) is not None and int(value) <= U64_MAX)


def u32_str(value: object) -> bool:
    return (isinstance(value, str) and 1 <= len(value) <= 10
            and DECIMALS.fullmatch(value) is not None
            and int(value) <= U32_MAX)


def position_str(value: object) -> bool:
    return (isinstance(value, str) and 1 <= len(value) <= MAX_COUNTER_DIGITS
            and DECIMALS.fullmatch(value) is not None
            and int(value) <= POSITION_MS_MAX)


def valid_source(value: object) -> bool:
    return value == "auto" or (
        isinstance(value, str) and LANGUAGE.fullmatch(value) is not None)


def valid_identity(identity: object) -> bool:
    return (isinstance(identity, dict) and set(identity) == set(IDENTITY_KEYS)
            and all(u64_str(identity[key]) for key in IDENTITY_KEYS))


def valid_window(value: object) -> bool:
    return type(value) is int and WINDOW_MS_MIN <= value <= WINDOW_MS_MAX


def validate_media_file(path: str | None) -> str | None:
    """Strict local media validation (URLs, stdin and dirs rejected)."""
    if not isinstance(path, str) or not path or len(path) > 1024:
        return "bad_media"
    if "://" in path or path in ("-", "/dev/stdin", "/dev/stdout", "/dev/stderr"):
        return "bad_media"
    if not os.path.isfile(path) or not os.access(path, os.R_OK):
        return "bad_media"
    return None


def validate_dir(path: str | None) -> str | None:
    if not isinstance(path, str) or not path or len(path) > 1024:
        return "bad_model"
    if "://" in path:
        return "bad_model"
    if not os.path.isdir(path):
        return "bad_model"
    return None


def validate_deadline(value: float) -> str | None:
    if type(value) not in (int, float) or isinstance(value, bool):
        return "bad_deadline"
    if not 0.0 < float(value) <= MAX_DEADLINE_S:
        return "bad_deadline"
    return None


def validate_request_line(text: str) -> str | None:
    """One request line must fit the cap before anything is written."""
    if len(text.encode("utf-8")) > MAX_REQUEST_BYTES:
        return "request_too_long"
    return None


# --------------------------------------------------------------------------
# Rust bridge client (documented line protocol, bounded and serialized)
# --------------------------------------------------------------------------

class BridgeClient:
    """One owned `tihulu-playback-bridge` process with serialized requests.

    `portable/host/server.py`'s Bridge class was evaluated for reuse, but its
    command table deliberately excludes the analysis intents (`ack`,
    `start_analysis`, `stop_analysis`, `apply`), so this client implements the
    same documented protocol with the full command set. No HTTP server is
    started by either path.
    """

    def __init__(self, executable: str, timeout: float = BRIDGE_TIMEOUT_S) -> None:
        self.timeout = timeout
        self.lock = threading.Lock()
        self.responses: queue.Queue = queue.Queue(maxsize=2)
        self.sequence = 0
        self.closed = False
        try:
            self.process = subprocess.Popen(
                [executable], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, close_fds=True,
            )
        except OSError as exc:
            raise SessionError("bridge_spawn_failed") from exc
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self) -> None:
        try:
            while True:
                line = self.process.stdout.readline(MAX_RESPONSE_BYTES + 1)
                if not line:
                    self.responses.put_nowait(SessionError("bridge_closed"))
                    return
                if len(line) > MAX_RESPONSE_BYTES or not line.endswith(b"\n"):
                    self.responses.put_nowait(SessionError("bridge_invalid"))
                    return
                self.responses.put_nowait(line)
        except (OSError, ValueError, queue.Full):
            return
        finally:
            # Ensure stdout is closed when the reader thread exits
            if self.process.stdout is not None:
                try:
                    self.process.stdout.close()
                except OSError:
                    pass

    def command(self, command: str, args: list[str] | None = None) -> dict:
        args = list(args or [])
        if command not in BRIDGE_ARITY or len(args) != BRIDGE_ARITY[command]:
            raise SessionError("bridge_bad_command")
        for arg in args:
            if (not isinstance(arg, str) or not arg.isascii()
                    or not DECIMALS.fullmatch(arg) or len(arg) > MAX_COUNTER_DIGITS):
                raise SessionError("bridge_bad_argument")
            if int(arg) > U64_MAX:
                raise SessionError("bridge_out_of_range")
        with self.lock:
            if self.closed:
                raise SessionError("bridge_closed")
            next_id = self.sequence + 1
            if next_id > U32_MAX:
                self.close()
                raise SessionError("bridge_counter_exhausted")
            self.sequence = next_id
            wire = ("\t".join([str(next_id), command, *args]) + "\n").encode("ascii")
            try:
                self.process.stdin.write(wire)
                self.process.stdin.flush()
                response = self.responses.get(timeout=self.timeout)
                if isinstance(response, SessionError):
                    raise response
                result = json.loads(response.decode("utf-8"))
                if (not isinstance(result, dict)
                        or result.get("request_id") != str(next_id)
                        or not isinstance(result.get("ok"), bool)):
                    raise SessionError("bridge_invalid")
                return result
            except (OSError, UnicodeDecodeError, ValueError, queue.Empty,
                    SessionError) as error:
                self.close()
                if isinstance(error, SessionError):
                    raise
                raise SessionError("bridge_unavailable") from None

    def state(self) -> dict:
        return self.command("state")

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        # Terminate the exact owned child before closing a buffered pipe that
        # its reader may hold. No Unix-only process-group operations.
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=2)
        else:
            self.process.wait()
        self.reader.join(timeout=1)
        for stream in (self.process.stdin, self.process.stdout, self.process.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass


# --------------------------------------------------------------------------
# Analysis worker supervisor
# --------------------------------------------------------------------------


class WorkerResult:
    """A validated worker response plus the coverage decision."""

    def __init__(self, response: dict, covered: bool) -> None:
        self.response = response
        self.covered = covered

    @property
    def analyzed_start_ms(self) -> int:
        return int(self.response["analyzed_start_ms"])

    @property
    def analyzed_end_ms(self) -> int:
        return int(self.response["analyzed_end_ms"])

    @property
    def cues(self) -> list:
        return self.response["cues"]


class Supervisor:
    """Owns one analysis worker process; one outstanding request at a time."""

    def __init__(self, command: list[str], *,
                 startup_deadline_s: float = 60.0,
                 inference_deadline_s: float = 60.0,
                 position_provider=None) -> None:
        if not isinstance(command, list) or not command or not all(
                isinstance(part, str) for part in command):
            raise SessionError("bad_command")
        for deadline in (startup_deadline_s, inference_deadline_s):
            if validate_deadline(deadline):
                raise SessionError("bad_deadline")
        self.command = list(command)
        self.startup_deadline_s = float(startup_deadline_s)
        self.inference_deadline_s = float(inference_deadline_s)
        self.position_provider = position_provider
        self.sequence = 0
        self.terminal: str | None = None
        self._requests_started = 0
        self.started = False
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()        # one outstanding request
        self._lifecycle = threading.RLock()  # start/cancel serialization
        self._responses: queue.Queue = queue.Queue(maxsize=2)
        self._reader: threading.Thread | None = None
        self._stderr: threading.Thread | None = None

    # -- lifecycle ---------------------------------------------------------

    @property
    def worker(self) -> subprocess.Popen | None:
        """The owned child process (None when not started)."""
        return self._process

    def __enter__(self) -> "Supervisor":
        self.start()
        return self

    def __exit__(self, *_exc) -> None:
        self.cancel()

    def start(self) -> None:
        """Spawn the owned worker; detect immediate child death early.

        The production worker prints a single JSON error line and exits when
        its CLI arguments are invalid or its dependency is missing, so a
        short liveness window catches that with the real error code instead
        of the first request. A healthy child may still be loading its model:
        that time is covered by the first request's startup deadline.
        """
        if self.terminal:
            raise SessionError(self.terminal)
        if self.started:
            return
        with self._lifecycle:
            if self.terminal:
                raise SessionError(self.terminal)
            if self.started:
                return
            try:
                self._process = subprocess.Popen(
                    self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, close_fds=True,
                )
            except OSError as exc:
                raise SessionError("worker_spawn_failed") from exc
            self._stderr = threading.Thread(target=self._drain_stderr, daemon=True)
            self._stderr.start()
            # A short bounded grace catches immediate child death (invalid
            # CLI, missing dependency). A healthy child that is still loading
            # its model stays alive and is declared started at once; that
            # time is covered by the first request's startup deadline.
            deadline = time.monotonic() + min(self.startup_deadline_s, STARTUP_GRACE_S)
            while True:
                process = self._process
                if process is None or self.terminal:
                    # Cancelled concurrently: surface the cancel code, never
                    # a misleading startup failure.
                    raise SessionError(self.terminal or "worker_cancelled")
                code = process.poll()
                if code is not None:
                    line = process.stdout.readline(MAX_RESPONSE_BYTES + 1)
                    self._reap()
                    raise SessionError(self._startup_code(line))
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.01)
            self._reader = threading.Thread(target=self._read_stdout, daemon=True)
            self._reader.start()
            self.started = True

    def _startup_code(self, line: bytes) -> str:
        try:
            payload = json.loads(line.decode("utf-8"))
            code = payload.get("error") if isinstance(payload, dict) else None
            if isinstance(code, str) and code:
                return code
        except (UnicodeDecodeError, ValueError):
            pass
        return "worker_startup_failed"

    def cancel(self, code: str = "worker_cancelled") -> None:
        """Terminate and reap the owned worker; nothing else is touched."""
        # Wake any blocked request first, then mark terminal before reaping,
        # so a concurrent start()/request() observes the cancel code.
        self.responses_put(SessionError(code))
        if not self.terminal:
            self.terminal = code
        with self._lifecycle:
            if self._process is not None:
                self._reap()
        self.started = False
        self._drain_queue()

    def _reap(self) -> None:
        process = self._process
        if process is None:
            return
        # Terminate the process first if still running
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                # Ensure we wait for the process to fully exit after kill
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:  # pragma: no cover - defensive
                    process.wait(timeout=10)
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                try:
                    stream.close()
                except OSError:
                    pass
        for thread in (self._reader, self._stderr):
            if thread is not None and thread.ident is not None:
                thread.join(timeout=2.0)
        self._reader = None
        self._stderr = None
        self._process = None

    def _drain_queue(self) -> None:
        while True:
            try:
                self._responses.get_nowait()
            except queue.Empty:
                return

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
            if total > MAX_STDERR_BYTES:
                total = MAX_STDERR_BYTES  # keep draining, stop counting

    def _read_stdout(self) -> None:
        process = self._process
        if process is None or process.stdout is None:
            return
        try:
            while True:
                line = process.stdout.readline(MAX_RESPONSE_BYTES + 1)
                if not line:
                    self.responses_put(SessionError("worker_closed"))
                    return
                if len(line) > MAX_RESPONSE_BYTES or not line.endswith(b"\n"):
                    self.responses_put(SessionError("worker_oversized"))
                    return
                self.responses_put(line)
        except (OSError, ValueError):
            self.responses_put(SessionError("worker_closed"))
        finally:
            # Ensure stdout is closed when the reader thread exits
            if process.stdout is not None:
                try:
                    process.stdout.close()
                except OSError:
                    pass

    def responses_put(self, item) -> None:
        try:
            self._responses.put_nowait(item)
        except queue.Full:  # pragma: no cover - defensive
            pass

    # ----------------------------------------------------------------------
    # Requests
    # ----------------------------------------------------------------------

    def next_request_id(self) -> str:
        self.sequence += 1
        if self.sequence > U32_MAX:
            self.cancel("worker_counter_exhausted")
            raise SessionError("worker_counter_exhausted")
        return str(self.sequence)

    def request(self, *, identity: dict, position_ms: int | None = None,
                window_ms: int, source: str = "auto",
                request_id: str | None = None) -> WorkerResult:
        """Run exactly one window request against the owned worker.

        ``position_ms`` may be omitted when a ``position_provider`` was
        configured: the current harness position is refreshed from it at
        request time. Neither supplied is rejected before any spawn.
        """
        if not self._lock.acquire(blocking=False):
            raise SessionError("worker_busy")  # one outstanding request
        try:
            if self.terminal:
                raise SessionError(self.terminal)
            if request_id is None:
                request_id = self.next_request_id()
            if not u32_str(request_id):
                raise SessionError("bad_request_id")
            if not valid_identity(identity):
                raise SessionError("bad_identity")
            if position_ms is None:
                if self.position_provider is None:
                    raise SessionError("bad_position")
                position_ms = self.position_provider()
            if type(position_ms) is not int or not 0 <= position_ms <= POSITION_MS_MAX:
                raise SessionError("bad_position")
            if not valid_window(window_ms):
                raise SessionError("bad_window")
            if not valid_source(source):
                raise SessionError("bad_source")
            payload = {
                "request_id": request_id,
                "identity": {key: identity[key] for key in IDENTITY_KEYS},
                "position_ms": str(position_ms),
                "window_ms": window_ms,
                "source": source,
            }
            wire = json.dumps(payload) + "\n"
            if validate_request_line(wire):
                raise SessionError("request_too_long")
            if not self.started:
                self.start()
            # The first request also pays for the worker's model load.
            deadline_s = (self.startup_deadline_s if self._requests_started == 0
                           else self.inference_deadline_s)
            try:
                self._process.stdin.write(wire.encode("utf-8"))
                self._process.stdin.flush()
                self._requests_started += 1
            except (OSError, ValueError) as exc:
                self.cancel("worker_broken")
                raise SessionError("worker_broken") from exc
            response = self._await_response(deadline_s)
            if self.position_provider is not None:
                position_ms = self.position_provider()
                if type(position_ms) is not int or not 0 <= position_ms <= POSITION_MS_MAX:
                    self.cancel("bad_position")
                    raise SessionError("bad_position")
            return self._validate_response(response, request_id, identity,
                                           position_ms, window_ms)
        finally:
            self._lock.release()

    def _await_response(self, deadline_s: float) -> dict:
        try:
            item = self._responses.get(timeout=deadline_s)
        except queue.Empty:
            self.cancel("worker_timeout")
            raise SessionError("worker_timeout") from None
        if isinstance(item, SessionError):
            self.cancel(item.code)
            raise SessionError(item.code)
        try:
            response = json.loads(item.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self.cancel("worker_protocol")
            raise SessionError("worker_protocol") from None
        if not isinstance(response, dict):
            self.cancel("worker_protocol")
            raise SessionError("worker_protocol") from None
        return response

    def _validate_response(self, response: dict, request_id: str,
                           identity: dict, position_ms: int,
                           window_ms: int) -> WorkerResult:
        """Prevalidate the whole response; stale output can never ACK."""

        def fail(code: str) -> SessionError:
            self.cancel(code)
            return SessionError(code)

        if set(response) not in (RESPONSE_KEYS,
                                 RESPONSE_KEYS | {RETRY_WINDOW_KEY}):
            raise fail("worker_protocol")   # unknown fields still fail closed
        if RETRY_WINDOW_KEY in response and response.get("ok") is not False:
            raise fail("worker_protocol")   # a hint never rides on a result
        if response["request_id"] != request_id:
            raise fail("stale_response")  # wrong correlation
        if response["identity"] != {key: identity[key] for key in IDENTITY_KEYS}:
            raise fail("stale_response")  # any identity field may not drift
        if not isinstance(response["ok"], bool):
            raise fail("worker_protocol")
        if not response["ok"]:
            # A graceful per-request error is a valid response, not a
            # protocol violation: surface the worker's short code.
            if not isinstance(response["error"], str) or not response["error"]:
                raise fail("worker_protocol")
            retry = None
            if RETRY_WINDOW_KEY in response:
                # The one known optional extension: a native boundary retry
                # hint, valid only for its exact code, a strict int (never
                # bool), inside the window range and strictly above this
                # request's own window. Anything else fails closed.
                if response["error"] != NATIVE_CONTEXT_CODE:
                    raise fail("worker_protocol")
                retry = response[RETRY_WINDOW_KEY]
                if (type(retry) is not int
                        or not WINDOW_MS_MIN <= retry <= WINDOW_MS_MAX
                        or retry <= window_ms):
                    raise fail("worker_protocol")
            if retry is not None:
                # Graceful: the owned worker keeps running (no cancel), and
                # nothing is ACKed, cued or claimed. The host may re-request
                # with the hinted window.
                raise SessionError(response["error"], retry_window_ms=retry)
            raise SessionError(response["error"])
        if not (position_str(response["analyzed_start_ms"])
                and position_str(response["analyzed_end_ms"])):
            raise fail("worker_protocol")
        start_ms = int(response["analyzed_start_ms"])
        end_ms = int(response["analyzed_end_ms"])
        if end_ms < start_ms or end_ms - start_ms > window_ms:
            # The decoded interval can never exceed the requested window.
            raise fail("worker_protocol")
        if (type(response["eof"]) is not bool or
                response["eof"] != (end_ms - start_ms < window_ms)):
            raise fail("worker_protocol")  # EOF must be the real decoded length
        cues = response["cues"]
        if not isinstance(cues, list) or len(cues) > MAX_CUES:
            raise fail("worker_protocol")
        for cue in cues:
            if not isinstance(cue, dict) or set(cue) != {"start_ms", "end_ms", "text"}:
                raise fail("worker_protocol")
            if not (position_str(cue["start_ms"]) and position_str(cue["end_ms"])):
                raise fail("worker_protocol")
            cue_start, cue_end = int(cue["start_ms"]), int(cue["end_ms"])
            if (cue_start < 0 or cue_end <= cue_start or cue_start < start_ms
                    or cue_end > end_ms):
                raise fail("worker_protocol")
            if (not isinstance(cue["text"], str)
                    or len(cue["text"].encode("utf-8")) > MAX_CUE_TEXT_BYTES):
                raise fail("worker_protocol")
        covered = start_ms <= position_ms < end_ms
        return WorkerResult(response, covered)


# --------------------------------------------------------------------------
# Command construction and CLI
# --------------------------------------------------------------------------

def repo_worker_path() -> str:
    """Path of the real `portable/analysis/worker.py` (never a stub)."""
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "analysis", "worker.py")


def build_worker_command(args: argparse.Namespace) -> list[str]:
    """The production worker command; the CLI never injects a stub backend."""
    command = [args.python, repo_worker_path(), "--media", args.media,
               "--model", args.model, "--device", args.device]
    if args.ffmpeg:
        command += ["--ffmpeg", args.ffmpeg]
    return command


def error_line(code: str) -> str:
    return json.dumps({"ok": False, "error": code})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tihulu-session",
        description="One explicit analysis window: Rust bridge state + owned "
                    "worker process (no model scan, no playback, no GUI).",
    )
    parser.add_argument("--media", required=True,
                        help="explicit local media file")
    parser.add_argument("--model", required=True,
                        help="explicit existing local model directory")
    parser.add_argument("--bridge", required=True,
                        help="path to the tihulu-playback-bridge binary")
    parser.add_argument("--python", default=sys.executable,
                        help="interpreter for the worker (default: current)")
    parser.add_argument("--ffmpeg", default=None,
                        help="explicit local ffmpeg executable (optional)")
    parser.add_argument("--device", default="cpu", choices=list(DEVICES))
    parser.add_argument("--media-handle", default=None,
                        help="opaque u64 handle to open on the bridge (optional)")
    parser.add_argument("--position", required=True, type=int,
                        help="explicit media position in ms (synthetic harness "
                             "clock; NOT a real player claim)")
    parser.add_argument("--window", required=True, type=int,
                        help="analysis window in ms (2000..20000)")
    parser.add_argument("--source", default="auto")
    parser.add_argument("--request-id", default=None)
    parser.add_argument("--startup-deadline", type=float, default=60.0)
    parser.add_argument("--inference-deadline", type=float, default=60.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if validate_media_file(args.media):
        print(error_line("bad_media"))
        return 2
    if validate_dir(args.model):
        print(error_line("bad_model"))
        return 2
    if args.device not in DEVICES:
        print(error_line("bad_device"))
        return 2
    if args.ffmpeg and not (os.path.isfile(args.ffmpeg) and os.access(args.ffmpeg, os.X_OK)):
        print(error_line("bad_decoder"))
        return 2
    if validate_deadline(args.startup_deadline) or validate_deadline(args.inference_deadline):
        print(error_line("bad_deadline"))
        return 2
    if not (0 <= args.position <= POSITION_MS_MAX):
        print(error_line("bad_position"))
        return 2
    if not valid_window(args.window) or not valid_source(args.source):
        print(error_line("bad_window"))
        return 2
    if args.media_handle is not None and not u64_str(args.media_handle):
        print(error_line("bad_media_handle"))
        return 2
    if not os.path.isfile(args.bridge):
        print(error_line("bridge_missing"))
        return 2

    # Default media handle to U64_MAX (reserved) unless provided
    media_handle = args.media_handle if args.media_handle is not None else str(U64_MAX)

    bridge = None
    supervisor = None
    try:
        bridge = BridgeClient(args.bridge)
        # Always open the explicit reserved u64 handle.
        bridge.command("open", [media_handle])
        # Explicit harness playback intent; this is not real media playback.
        bridge.command("play")
        # The synthetic harness clock: an explicit CLI position delivered to
        # the controller BEFORE the hold is armed. This is NOT a real player
        # position claim; it only moves the controller's own playhead so the
        # later coverage gate uses the value the harness declared.
        position_ms = args.position
        bridge.command("position", [str(position_ms)])
        # Arm analysis hold: start_analysis advances the generation.
        arm = bridge.command("start_analysis")
        # Capture CURRENT full identity AFTER arm (generation has advanced).
        state = bridge.state()
        if not state.get("ok") or state.get("media") is None:
            print(error_line("bridge_no_media"))
            return 2
        identity = {key: state[key] for key in IDENTITY_KEYS}
        worker_command = build_worker_command(args)
        supervisor = Supervisor(
            worker_command, startup_deadline_s=args.startup_deadline,
            inference_deadline_s=args.inference_deadline)
        result = supervisor.request(
            identity=identity, position_ms=position_ms,
            window_ms=args.window, source=args.source, request_id=args.request_id)
        # Re-read the controller state: a seek/reopen/Apply during inference
        # invalidates this response and must never release the hold.
        fresh = bridge.state()
        still_current = all(
            fresh.get(key) == identity[key] for key in IDENTITY_KEYS)
        ack_result = None
        gated = "not_covered"
        if still_current:
            if result.covered:
                ack_result = bridge.command(
                    "ack",
                    [identity["media"], identity["epoch"], identity["revision"],
                     identity["generation"], str(result.analyzed_start_ms),
                     str(result.analyzed_end_ms)])
                if ack_result.get("ok"):
                    gated = "released" if ack_result.get("actions", {}).get("resume") else "accepted"
                else:
                    # ACK ok=false must not be claimed accepted
                    gated = "ack_rejected"
            else:
                # Position not covered by analysis window
                gated = "not_covered"
        else:
            # Bridge state changed during inference (seek/reopen/apply)
            gated = "stale_state"
        summary = {
            "ok": True,
            "identity": identity,
            "analyzed_start_ms": result.response["analyzed_start_ms"],
            "analyzed_end_ms": result.response["analyzed_end_ms"],
            "covered": result.covered,
            "ack_gate": gated,
            "cue_count": len(result.cues),
            "cues": result.cues,
            "eof": result.response["eof"],
            "hold_armed": bool(arm.get("actions", {}).get("pause")),
            "ack": ack_result,
        }
        print(json.dumps(summary))
        return 0
    except SessionError as error:
        print(error_line(error.code))
        return 2
    finally:
        if supervisor is not None:
            supervisor.cancel()
        if bridge is not None:
            bridge.close()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
