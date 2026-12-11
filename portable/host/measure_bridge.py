"""Synthetic process/protocol baseline, NOT application or inference performance."""

import argparse
import json
import statistics
import time

from server import Bridge


def measure(executable, requests=200):
    start = time.perf_counter_ns()
    bridge = Bridge([executable])
    try:
        first = bridge.command({"command": "state"})
        if not first["ok"]:
            raise RuntimeError("Initial bridge state failed")
        startup_ms = (time.perf_counter_ns() - start) / 1_000_000
        bridge.command({"command": "open", "args": ["1"]})
        timings = []
        for index in range(requests):
            start = time.perf_counter_ns()
            result = bridge.command({"command": "position", "args": [str(index * 100)]})
            timings.append((time.perf_counter_ns() - start) / 1_000_000)
            if not result["ok"] or result["playhead_ms"] != str(index * 100):
                raise RuntimeError("Bridge position mismatch")
        ordered = sorted(timings)
        return {
            "scope": "Python-to-Rust stdio process/protocol only; synthetic positions",
            "build_profile": "caller supplied; not inferred",
            "requests": requests,
            "spawn_and_first_state_ms": round(startup_ms, 3),
            "position_round_trip_p50_ms": round(statistics.median(ordered), 3),
            "position_round_trip_p95_ms": round(ordered[(95 * len(ordered) - 1) // 100], 3),
            "not_measured": ["HTTP", "browser", "media decoding", "ASR", "memory", "old-version baseline"],
            "application_speedup_claimed": False,
        }
    finally:
        bridge.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge", required=True)
    parser.add_argument("--requests", type=int, default=200)
    args = parser.parse_args()
    if not 1 <= args.requests <= 10_000:
        parser.error("requests must be in 1..10000")
    print(json.dumps(measure(args.bridge, args.requests), indent=2))
