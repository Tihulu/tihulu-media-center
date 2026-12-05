#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""TEST-ONLY synthetic analysis worker fixture.

This is **not** a product and never runs in production: the session CLI always
uses the real `portable/analysis/worker.py`. It implements the worker wire
protocol with deterministic scenarios so the supervisor's functional tests
can exercise success, staleness, protocol violations, runtime failure and
timeouts without any model, media, ffmpeg or inference.

Scenarios are selected with ``--scenario``; an unknown scenario is refused.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

MAX_LINE = 4096
WINDOW_MS_MAX = 20_000          # worker contract upper bound, mirrored here
SCENARIOS = (
    "ok", "short_eof", "shifted", "wrong_correlation", "wrong_identity",
    "error_response", "bad_json", "invalid_utf8", "oversized",
    "runtime_error", "timeout", "bad_cues",
    "native_context_hint", "hint_wrong_code", "hint_on_ok", "hint_bool",
    "hint_below_window", "hint_above_max", "hint_unknown_field",
    "hint_wrong_identity", "hint_wrong_correlation",
)


def _hint_response(request: dict, identity: dict,
                   retry_window_ms: int) -> dict:
    """A graceful native boundary hint: no cues, no coverage claim."""
    return {
        "ok": False,
        "request_id": request["request_id"],
        "identity": identity,
        "analyzed_start_ms": "0",
        "analyzed_end_ms": "0",
        "cues": [],
        "eof": False,
        "error": "native_context_required",
        "retry_window_ms": retry_window_ms,
    }


def _decimal(value: int) -> str:
    return str(value)


def _response(request: dict, *, decoded_ms: int, cues, request_id: str | None = None,
              identity: dict | None = None,
              start_override: int | None = None) -> dict:
    position_ms = int(request["position_ms"])
    window_ms = int(request["window_ms"])
    identity = identity if identity is not None else request["identity"]
    analyzed_start = position_ms if start_override is None else start_override
    return {
        "ok": True,
        "request_id": request_id if request_id is not None else request["request_id"],
        "identity": identity,
        "analyzed_start_ms": _decimal(analyzed_start),
        "analyzed_end_ms": _decimal(analyzed_start + decoded_ms),
        "cues": cues,
        "eof": decoded_ms < window_ms,
        "error": None,
    }


def _ok_cues(position_ms: int) -> list[dict]:
    # Window-relative 2.5..4.0 s mapped onto absolute media time.
    return [{
        "start_ms": _decimal(position_ms + 2500),
        "end_ms": _decimal(position_ms + 4000),
        "text": "fixture speech",
    }]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="worker-fixture")
    parser.add_argument("--scenario", required=True, choices=list(SCENARIOS))
    args = parser.parse_args(argv)

    line = sys.stdin.buffer.readline(MAX_LINE + 1)
    try:
        request = json.loads(line.decode("utf-8"))
        if not isinstance(request, dict):
            raise ValueError("request must be an object")
    except (UnicodeDecodeError, ValueError):
        request = None

    if args.scenario == "timeout":
        # Check for stdin closure (supervisor cancel) while sleeping
        for _ in range(300):  # 30 seconds in 0.1s increments
            time.sleep(0.1)
            # Check if stdin is closed (supervisor cancelled)
            try:
                if sys.stdin.buffer.raw.closed:
                    return 0
            except (AttributeError, OSError):
                return 0
        return 0
    if args.scenario == "runtime_error":
        sys.stderr.write("fixture backend failure\n")
        sys.stderr.flush()
        return 3
    if args.scenario == "oversized":
        sys.stdout.buffer.write(b"x" * (64 * 1024 + 16) + b"\n")
        sys.stdout.buffer.flush()
        return 0
    if args.scenario == "invalid_utf8":
        sys.stdout.buffer.write(b"\xff\xfe\xff\xfe\n")
        sys.stdout.buffer.flush()
        return 0
    if args.scenario == "bad_json":
        sys.stdout.write("not json at all\n")
        sys.stdout.flush()
        return 0
    if request is None:
        # A request that cannot be parsed is itself a protocol violation.
        sys.stdout.write("not json at all\n")
        sys.stdout.flush()
        return 0

    position_ms = int(request["position_ms"])
    window_ms = int(request["window_ms"])
    identity = request["identity"]

    if args.scenario == "wrong_correlation":
        payload = _response(request, decoded_ms=window_ms,
                            cues=_ok_cues(position_ms), request_id="999999")
    elif args.scenario == "wrong_identity":
        drifted = dict(identity, epoch=str(int(identity["epoch"]) + 1))
        payload = _response(request, decoded_ms=window_ms,
                            cues=_ok_cues(position_ms), identity=drifted)
    elif args.scenario == "error_response":
        payload = {
            "ok": False,
            "request_id": request["request_id"],
            "identity": identity,
            "analyzed_start_ms": "0",
            "analyzed_end_ms": "0",
            "cues": [],
            "eof": False,
            "error": "decoder_failed",
        }
    elif args.scenario == "short_eof":
        decoded = window_ms // 2
        payload = _response(request, decoded_ms=decoded, cues=[{
            "start_ms": _decimal(position_ms + 500),
            "end_ms": _decimal(position_ms + 900),
            "text": "tail speech",
        }])
    elif args.scenario == "shifted":
        # A seek happened during inference: the worker reports an interval
        # that no longer contains the requested position.
        decoded = window_ms // 2
        analyzed_start = max(0, position_ms - 5000)
        payload = _response(
            request, decoded_ms=decoded,
            cues=[{
                "start_ms": _decimal(analyzed_start + 500),
                "end_ms": _decimal(analyzed_start + 900),
                "text": "earlier speech",
            }],
            start_override=analyzed_start)
    elif args.scenario == "bad_cues":
        payload = _response(request, decoded_ms=window_ms, cues=[{
            "start_ms": _decimal(position_ms + 500),
            "end_ms": _decimal(position_ms + window_ms + 5_000),  # beyond decoded
            "text": "impossible cue",
        }])
    else:  # "ok"
        payload = _response(request, decoded_ms=window_ms,
                            cues=_ok_cues(position_ms))

    if args.scenario == "native_context_hint":
        payload = _hint_response(request, identity, window_ms + 1000)
    elif args.scenario == "hint_wrong_code":
        payload = _hint_response(request, identity, window_ms + 1000)
        payload["error"] = "decoder_failed"
    elif args.scenario == "hint_on_ok":
        payload = _response(request, decoded_ms=window_ms,
                            cues=_ok_cues(position_ms))
        payload["retry_window_ms"] = window_ms + 1000
    elif args.scenario == "hint_bool":
        payload = _hint_response(request, identity, window_ms + 1000)
        payload["retry_window_ms"] = True
    elif args.scenario == "hint_below_window":
        payload = _hint_response(request, identity, window_ms)
    elif args.scenario == "hint_above_max":
        payload = _hint_response(request, identity, WINDOW_MS_MAX + 1000)
    elif args.scenario == "hint_unknown_field":
        payload = _hint_response(request, identity, window_ms + 1000)
        payload["unexpected"] = 1
    elif args.scenario == "hint_wrong_identity":
        # A well-formed graceful hint must never outrank correlation: a
        # drifted identity keeps it a stale, terminal response.
        payload = _hint_response(request, dict(
            identity, epoch=str(int(identity["epoch"]) + 1)), window_ms + 1000)
    elif args.scenario == "hint_wrong_correlation":
        payload = _hint_response(request, identity, window_ms + 1000)
        payload["request_id"] = "999999"

    sys.stdout.write(json.dumps(payload) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())