#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""TEST-ONLY synthetic translation worker fixture.

This is **not** a product and never runs in production: the parent supervisor
always builds the real `portable/translation/worker.py` command line. Tests
inject this fixture's command through the single documented unittest patch
factory (`unittest.mock.patch("translation.supervisor.build_worker_command")`);
the production path has no stub flag and never substitutes a backend.

Why a fixture exists at all: the parent supervisor is a long-lived process
owner, so exercising reuse, staleness, protocol rejection, cancellation and
bounded cleanup needs a deterministic child with controlled misbehaviour.

Scenarios:
* ``echo``     — answer every request with one translation per cue, in the
                 exact request order and with the request's own cue_ids.
* ``gate``     — answer only after ``--gate`` appears, so a test can change the
                 live identity while the request is genuinely in flight.
* ``stalled``  — never answer (deadline and cancellation).
* ``spam``     — flood stderr continuously (bounded drain pressure).
* ``noise``    — emit stdout noise lines around the real response.
* ``blocked``  — exit without reading stdin (a blocked writer).
* ``crash``    — exit non-zero immediately.
* ``graceful`` — the first request answers with the real worker's 4-key
                 ``ok:false`` error and every later request answers normally,
                 proving a genuine error does not kill the session.
* ``hang``    — never reads stdin at all and never answers: the parent's pipe
                 really fills, which is the only way to prove a blocked write.
* ``null_id_second`` — answers the first request normally, then answers with a
                 null-identifier four-key error: after a real answer that form
                 is a protocol violation, not a startup refusal.

The optional ``--marker PATH`` appends one JSON event per lifecycle step. Only
the process id and the request counter are recorded; no path, package name or
model content is ever written there.
"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import time

MAX_LINE = 65536
SCENARIOS = ("echo", "gate", "stalled", "spam", "noise", "blocked", "crash",
             "graceful", "hang", "null_id_second")


def _emit(marker, event, **fields):
    if not marker:
        return
    try:
        with open(marker, "a", encoding="utf-8") as handle:
            handle.write(json.dumps({"event": event, "pid": os.getpid(),
                                     **fields}, sort_keys=True) + "\n")
            handle.flush()
    except OSError:
        pass


def _success(request):
    """One translation per cue, request order, request cue_ids, source text."""
    return {
        "ok": True,
        "request_id": request["request_id"],
        "identity": request["identity"],
        "translations": [{"cue_id": cue["cue_id"],
                          "text": "de:" + cue["text"]}
                         for cue in request["cues"]],
        "error": None,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(prog="worker-fixture")
    parser.add_argument("--scenario", required=True, choices=list(SCENARIOS))
    parser.add_argument("--marker", default=None)
    parser.add_argument("--gate", default=None)
    parser.add_argument("--requests", type=int, default=64,
                        help="stop after this many requests (0 = unlimited)")
    # The full production worker flag set is accepted and ignored.
    parser.add_argument("--package-dir", dest="package_dir", default=None)
    parser.add_argument("--source", default=None)
    parser.add_argument("--target", default=None)
    args = parser.parse_args(argv)

    exited = threading.Event()

    def record_exit(*_unused):
        if not exited.is_set():
            exited.set()
            _emit(args.marker, "exit")
        sys.exit(0)

    try:
        signal.signal(signal.SIGTERM, record_exit)
    except (ValueError, OSError):            # pragma: no cover
        pass

    _emit(args.marker, "start", scenario=args.scenario)
    if args.scenario == "hang":
        # Deliberately never reads stdin: the kernel pipe buffer saturates and
        # the parent's write must be observably blocked.
        while True:
            time.sleep(0.05)
    if args.scenario == "crash":
        return 3
    if args.scenario == "blocked":
        # Exit without ever reading stdin: the parent's write must not hang.
        _emit(args.marker, "exit")
        return 0
    if args.scenario == "spam":
        stop = threading.Event()

        def flood():
            while not stop.is_set():
                try:
                    sys.stderr.write("fixture spam " * 512)
                    sys.stderr.flush()
                except (OSError, ValueError):
                    return

        spammer = threading.Thread(target=flood, daemon=True)
        spammer.start()
    served = 0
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
            served += 1
            _emit(args.marker, "request", served=served,
                  position=0 if request is None else request.get("request_id"))
            if args.scenario == "stalled":
                # Wait for stdin closure (the parent's cancel). There is no
                # fixed cap: the parent's deadline or cancel kills this child,
                # so an idle wait here must never look like an EOF timeout.
                while True:
                    time.sleep(0.02)
                    try:
                        if sys.stdin.buffer.raw.closed:
                            _emit(args.marker, "cancelled")
                            return 0
                    except (AttributeError, OSError):
                        _emit(args.marker, "cancelled")
                        return 0
            if args.scenario == "gate" and args.gate:
                _emit(args.marker, "waiting")
                deadline = time.monotonic() + 30.0
                while not os.path.exists(args.gate):
                    if time.monotonic() >= deadline:
                        break
                    time.sleep(0.02)
            if (args.scenario == "null_id_second" and served == 2
                    and request is not None):
                # A null-identifier error AFTER a genuine answer: the startup
                # exemption must not apply, so this is a protocol violation.
                sys.stdout.write(json.dumps({
                    "ok": False, "request_id": None, "identity": None,
                    "error": "bad_language"}) + "\n")
                sys.stdout.flush()
                continue
            if (args.scenario in ("graceful", "hang") and args.gate
                    and not os.path.exists(args.gate) and request is not None):
                _emit(args.marker, "waiting")
                deadline = time.monotonic() + 30.0
                while not os.path.exists(args.gate):
                    if time.monotonic() >= deadline:
                        break
                    time.sleep(0.02)
            if (args.scenario == "graceful" and served == 1
                    and request is not None):
                # The exact shape the real worker emits: ok false, four keys,
                # no translations array, and the session survives it.
                sys.stdout.write(json.dumps({
                    "ok": False, "request_id": request["request_id"],
                    "identity": request["identity"],
                    "error": "translate_failed"}) + "\n")
                sys.stdout.flush()
                continue
            if request is None:
                sys.stdout.write(json.dumps({
                    "ok": False, "request_id": None, "identity": None,
                    "error": "bad_json"}) + "\n")
                sys.stdout.flush()
                continue
            if args.scenario == "noise":
                sys.stdout.write("not-json noise line\n")
                sys.stdout.flush()
            sys.stdout.write(json.dumps(_success(request)) + "\n")
            sys.stdout.flush()
            if args.scenario == "noise":
                sys.stdout.write("{\"ok\": true, \"noise\": true}\n")
                sys.stdout.flush()
            if args.requests and served >= args.requests:
                _emit(args.marker, "exit")
                return 0
    finally:
        if args.scenario == "spam":
            stop.set()
        record_exit()


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())