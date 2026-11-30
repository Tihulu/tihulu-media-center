#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""TEST-ONLY synthetic multi-window analysis worker fixture.

This is **not** a product and never runs in production: the host's
`--analysis-model` path always spawns the real
`portable/analysis/worker.py`. Tests inject this fixture's command through the
single documented unittest patch factory
(`unittest.mock.patch("analysis.build_worker_command")`); the production CLI
has no stub flag and never substitutes a backend.

Why this fixture exists next to `portable/session/worker_fixture.py`: the host
controller keeps ONE worker across several adjacent windows, so a one-shot
fixture cannot exercise reuse, re-arm or bounded prefetch. It implements the
same wire protocol as the real worker (one JSON request line in, one JSON
response line out) and tolerates the full production worker flag set.

Scenarios:

* ``windows``   — every request is answered with the full requested window.
* ``eof``       — the first request decodes 3000 ms of the requested window
                  (the actual decoded interval is shorter than the request).
* ``slow``      — each response is delayed by ``--delay`` seconds.
* ``stalled``   — never answers; used to prove HTTP stays responsive.
* ``broken``    — exits immediately (owned-worker crash).
* ``break_after`` — answers ``--count`` requests, then exits.
* ``drift``     — answers with a superseded identity (a stale response).
* ``shifted``   — answers with an interval that does not cover the position.
* ``error_context`` / ``error_decoder`` — graceful code-only worker failure.
* ``error_context_once`` — the first request fails, later ones answer.
* ``context_with_hint`` — the first request asks for a larger real window
  (``retry_window_ms``), every later request answers normally.
* ``context_hint_always`` — every request asks for a larger window.
* ``context_hint_big`` — every request asks for the maximum window.
* ``context_hint_twice`` — requests 3 and 5 ask, the others answer (a
  prefetch-cursor retry would exceed the prefetch horizon by construction).
* ``crash_gate`` — waits for the ``--gate`` file, then exits through
                 ``os._exit`` (no ``finally``/``atexit``/marker): a genuine
                 non-graceful child death.
* ``context_hint_gate`` — asks only once a ``--gate`` file appears, so a test
  can perform a real seek or a real bridge teardown while the request is
  genuinely in flight on the real owned worker.

The optional ``--marker PATH`` appends one JSON event per lifecycle step so a
test can observe which worker served which window. Only the current process id
and a media position are recorded; no path, model or media content is read or
written beside that opt-in marker.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import time

MAX_LINE = 4096
SCENARIOS = ("windows", "eof", "slow", "stalled", "broken", "break_after",
             "drift", "shifted", "error_context", "error_decoder",
             "error_context_once", "context_with_hint", "context_hint_always",
             "context_hint_big", "context_hint_twice", "context_hint_gate",
             "crash_gate")
IDENTITY_KEYS = ("media", "epoch", "revision", "generation")


def _emit(marker, event, **fields):
    """Append one bounded event line when a marker file was requested."""
    if not marker:
        return
    try:
        with open(marker, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"event": event, "pid": os.getpid(),
                                     **fields}, sort_keys=True) + "\n")
            handle.flush()
    except OSError:                     # the marker is a test aid, not a log
        pass


def _response(request, *, decoded_ms, cues, identity=None,
              start_override=None) -> dict:
    position_ms = int(request["position_ms"])
    window_ms = int(request["window_ms"])
    identity = request["identity"] if identity is None else identity
    start = position_ms if start_override is None else start_override
    return {
        "ok": True,
        "request_id": request["request_id"],
        "identity": identity,
        "analyzed_start_ms": str(start),
        "analyzed_end_ms": str(start + decoded_ms),
        "cues": cues,
        "eof": decoded_ms < window_ms,
        "error": None,
    }


def _cues(position_ms, decoded_ms, served):
    """Deterministic cues; the text carries the worker pid and its position."""
    text = f"fixture pid {served} at {position_ms}"
    return [{
        "start_ms": str(position_ms + min(1_500, max(0, decoded_ms - 1_000))),
        "end_ms": str(position_ms + min(2_500, max(1_000, decoded_ms - 1))),
        "text": text,
    }]


def _context_error(request, hint):
    """The graceful retryable failure with its bounded window hint."""
    return {
        "ok": False,
        "request_id": request["request_id"],
        "identity": request["identity"],
        "analyzed_start_ms": "0",
        "analyzed_end_ms": "0",
        "cues": [],
        "eof": False,
        "error": "native_context_required",
        "retry_window_ms": hint,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="worker-fixture")
    parser.add_argument("--scenario", required=True, choices=list(SCENARIOS))
    parser.add_argument("--marker", default=None)
    parser.add_argument("--delay", type=float, default=0.0)
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--gate", default=None,
                        help="wait for this file before answering (TEST aid)")
    # The full production worker flag set is accepted and ignored.
    parser.add_argument("--media", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--ffmpeg", default=None)
    parser.add_argument("--backend", default="faster-whisper")
    parser.add_argument("--whisper-cli", dest="whisper_cli", default=None)
    args = parser.parse_args(argv)

    served = 0
    exited = threading.Event()

    def _record_exit(*_unused):
        if not exited.is_set():
            exited.set()
            _emit(args.marker, "exit")
        sys.exit(0)

    try:
        signal.signal(signal.SIGTERM, _record_exit)
    except (ValueError, OSError):       # pragma: no cover - non-main thread
        pass

    _emit(args.marker, "start", scenario=args.scenario)
    if args.scenario == "crash_gate":
        # Barrier: prove this owned process is alive BEFORE anything crashes.
        _emit(args.marker, "armed", pid=os.getpid())
        while not os.path.exists(args.gate):
            time.sleep(0.01)
        # A genuine non-graceful death: no finally, no atexit, no marker.
        os._exit(3)
    if args.scenario == "broken":
        return 3

    try:
        while True:
            line = sys.stdin.buffer.readline(MAX_LINE + 1)
            if not line:
                _emit(args.marker, "stdin_eof")
                return 0
            try:
                request = json.loads(line.decode("utf-8"))
                if not isinstance(request, dict):
                    raise ValueError
            except (UnicodeDecodeError, ValueError):
                request = None
            if request is None:
                sys.stdout.write(json.dumps({
                    "ok": False, "request_id": None, "identity": None,
                    "analyzed_start_ms": "0", "analyzed_end_ms": "0",
                    "cues": [], "eof": False, "error": "bad_json"}) + "\n")
                sys.stdout.flush()
                continue
            served += 1
            _emit(args.marker, "request", position=request["position_ms"],
                  served=served)
            if args.scenario == "stalled":
                # Check for stdin closure (host cancellation) while waiting.
                for _ in range(300):
                    time.sleep(0.05)
                    try:
                        if sys.stdin.buffer.raw.closed:
                            _emit(args.marker, "cancelled")
                            return 0
                    except (AttributeError, OSError):
                        _emit(args.marker, "cancelled")
                        return 0
                return 0
            if args.scenario == "break_after" and served > args.count:
                _emit(args.marker, "exit")
                return 3
            if args.scenario == "slow" and args.delay > 0:
                time.sleep(args.delay)
            position_ms = int(request["position_ms"])
            window_ms = int(request["window_ms"])
            if args.scenario == "drift":
                drifted = dict(request["identity"],
                               generation=str(int(request["identity"]["generation"])
                                              + 1))
                payload = _response(request, decoded_ms=window_ms,
                                    cues=_cues(position_ms, window_ms, served),
                                    identity=drifted)
            elif args.scenario == "shifted":
                start = max(0, position_ms - 5_000)
                payload = _response(
                    request, decoded_ms=window_ms // 2,
                    cues=_cues(start, window_ms // 2, served),
                    start_override=start)
            elif args.scenario == "eof" and served == 1:
                payload = _response(request, decoded_ms=3_000,
                                    cues=_cues(position_ms, 3_000, served))
            elif args.scenario == "context_hint_twice" and served in (3, 5):
                # Errors twice in one session: after each success the host's
                # retry budget must have been reset.
                payload = _context_error(request, window_ms + 1000)
            elif args.scenario in ("context_hint_always",
                                   "context_hint_big"):
                # A worker whose every request asks for a larger context; the
                # host's bounded retry budget and horizon must refuse it.
                hint = (window_ms + 1000 if args.scenario ==
                        "context_hint_always" else 20000)
                payload = _context_error(request, hint)
            elif args.scenario == "context_hint_gate" and served == 1:
                # The hint is not emitted until the gate file appears, so a
                # test can perform a real seek or a real bridge teardown while
                # the request is genuinely in flight on the real worker. Like
                # the real backend, later requests answer normally.
                if args.gate:
                    _emit(args.marker, "waiting")
                    deadline = time.monotonic() + 30.0
                    while not os.path.exists(args.gate):
                        if time.monotonic() >= deadline:
                            break
                        time.sleep(0.02)
                payload = _context_error(request, 6000)
            elif args.scenario == "context_with_hint" and served == 1:
                # The documented private retry contract: the optional window
                # hint next to the short code, valid only once for its exact
                # code and only above the current window. Every later request
                # in this session answers normally, exactly like the real
                # native backend after it grows its context.
                payload = _context_error(request, 6000)
            elif args.scenario in ("error_context", "error_context_once"):
                # A graceful, code-only worker failure: the host must never
                # retry it without a validated window hint.
                if (args.scenario == "error_context_once" and served > 1):
                    payload = _response(request, decoded_ms=window_ms,
                                        cues=_cues(position_ms, window_ms,
                                                   served))
                else:
                    payload = {
                        "ok": False,
                        "request_id": request["request_id"],
                        "identity": request["identity"],
                        "analyzed_start_ms": "0",
                        "analyzed_end_ms": "0",
                        "cues": [],
                        "eof": False,
                        "error": "native_context_required",
                    }
            elif args.scenario == "error_decoder":
                payload = {
                    "ok": False,
                    "request_id": request["request_id"],
                    "identity": request["identity"],
                    "analyzed_start_ms": "0",
                    "analyzed_end_ms": "0",
                    "cues": [],
                    "eof": False,
                    "error": "decoder_failed",
                }
            else:
                payload = _response(request, decoded_ms=window_ms,
                                    cues=_cues(position_ms, window_ms, served))
            sys.stdout.write(json.dumps(payload) + "\n")
            sys.stdout.flush()
    finally:
        _record_exit()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())