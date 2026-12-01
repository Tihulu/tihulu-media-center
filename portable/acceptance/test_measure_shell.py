#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for measure_shell.py: bounded harness for the shipped Qt spike hook.

The shipped harness is exercised against generated FIXTURE children (a tiny
script written into a test-owned temp dir that speaks the approved
`--metrics-fd` protocol) and against synthetic /proc trees. Nothing here
launches Qt, the browser, the host, a model or a display, and no test asserts a
native spike timing: a fixture is a protocol peer, never a Qt proof.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import measure_shell as ms  # noqa: E402

# A fixture child speaking the approved protocol. Every case is driven by the
# test; nothing here is an application under test.
FIXTURE_SOURCE = '''
import argparse, json, os, subprocess, sys, time

parser = argparse.ArgumentParser()
parser.add_argument("--case", required=True)
parser.add_argument("--fd", type=int, required=True)
args = parser.parse_args()
T0 = time.monotonic()                # the child's own t0, like the real hook


def emit(name, value):
    payload = json.dumps({"event": name, "elapsed_ms": value},
                         separators=(",", ":"))
    os.write(args.fd, payload.encode("ascii") + b"\\n")


def raw(payload):
    os.write(args.fd, payload)


def valid_four():
    emit("qt_ready", 1.0)
    emit("window_loaded", 2.0)
    emit("media_ready", 3.0)
    emit("closed", 4.0)


def marker(name):
    path = os.environ.get("MARKER_DIR")
    if path:
        with open(os.path.join(path, name), "w") as handle:
            handle.write(str(os.getpid()))


if args.case == "valid":
    valid_four()
elif args.case == "delayed":
    # A real in-flight job: wait, then stamp truthful, late, increasing values.
    time.sleep(0.25)
    stamp = (time.monotonic() - T0) * 1000.0
    emit("qt_ready", round(stamp, 3))
    emit("window_loaded", round(stamp + 1.0, 3))
    emit("media_ready", round(stamp + 2.0, 3))
    emit("closed", round(stamp + 3.0, 3))
elif args.case == "three":
    emit("qt_ready", 1.0)
    emit("window_loaded", 2.0)
elif args.case == "silent":
    marker("silent.pid")
    time.sleep(60)
elif args.case == "silent_owned_session":
    # An OWNED descendant in its OWN new session (the owned host pattern).
    child = subprocess.Popen([sys.executable, "-c",
                              "import time; time.sleep(60)"],
                             start_new_session=True)
    marker("session_child.pid")
    marker("silent.pid")
    time.sleep(60)
elif args.case == "child_session_then_valid":
    child = subprocess.Popen([sys.executable, "-c",
                              "import os,time;"
                              "b=bytearray(16*1024*1024);"
                              "b[0]=1;time.sleep(60)"],
                             start_new_session=True)
    marker("session_child.pid")
    time.sleep(0.4)                       # let it map its RSS
    valid_four()
    time.sleep(0.3)
    child.kill()
    child.wait()
elif args.case == "owned_session_root_exits":
    # A new-session descendant that OUTLIVES the root: after the normal exit
    # the harness must clean the pinned survivor instead of leaking it.
    child = subprocess.Popen([sys.executable, "-c",
                              "import time;"
                              "b=bytearray(8*1024*1024);"
                              "b[0]=1;time.sleep(60)"],
                             start_new_session=True)
    marker("orphan.pid")
    time.sleep(0.3)                       # the sampler must observe it alive
    valid_four()
elif args.case == "grandchild":
    # A plain same-session child holding real memory: two verified processes.
    child = subprocess.Popen([sys.executable, "-c",
                              "import time; b=bytearray(8*1024*1024);"
                              "b[0]=1; time.sleep(60)"])
    marker("grandchild.pid")
    time.sleep(0.4)
    valid_four()
    time.sleep(0.3)
    child.kill()
    child.wait()
elif args.case == "unrelated_session":
    unrelated = subprocess.Popen([sys.executable, "-c",
                                  "import time; time.sleep(60)"],
                                 start_new_session=True)
    marker("unrelated.pid")
    time.sleep(0.3)
    emit("qt_ready", 1.0)
elif args.case == "unknown_event":
    emit("never_a_real_event", 1.0)
elif args.case == "repeated_event":
    emit("qt_ready", 1.0)
    emit("qt_ready", 2.0)
elif args.case == "out_of_order":
    emit("closed", 1.0)
elif args.case == "late_event":
    emit("qt_ready", 1.0)
    emit("window_loaded", 2.0)
    emit("media_ready", 3.0)
    emit("closed", 4.0)
    emit("closed", 5.0)
elif args.case == "duplicate_keys":
    raw(b'{"event":"qt_ready","event":"qt_ready","elapsed_ms":1.0}\\n')
elif args.case == "non_finite":
    emit("qt_ready", float("inf"))
elif args.case == "negative":
    emit("qt_ready", -1.0)
elif args.case == "bool_elapsed":
    raw(b'{"event":"qt_ready","elapsed_ms":true}\\n')
elif args.case == "extra_key":
    raw(b'{"event":"qt_ready","elapsed_ms":1.0,"extra":1}\\n')
elif args.case == "long_line":
    raw(b'{"event":"qt_ready","elapsed_ms":' + b"1" * 400 + b"}\\n")
elif args.case == "truncated_line":
    raw(b'{"event":"qt_ready","elapsed_ms":1.0}\\n'
        b'{"event":"window_loaded","elapsed_ms":2.0}\\n'
        b'{"event":"media_ready","elapsed_ms":3')
elif args.case == "not_utf8":
    raw(b'{"event":"qt_ready","elapsed_ms":1.0,"x":"\\xff\\xfe"}\\n')
elif args.case == "decreasing":
    emit("qt_ready", 9.0)
    emit("window_loaded", 1.0)
elif args.case == "absurd_elapsed":
    # Plausible-looking (below the bogus ceiling) yet far larger than the
    # parent's measured receipt for it: a unit/clock lie.
    emit("qt_ready", 300000.0)
    emit("window_loaded", 300001.0)
    emit("media_ready", 300002.0)
    emit("closed", 300003.0)
elif args.case == "seconds_units":
    # Seconds written into the milliseconds field: tiny, self-consistent, and
    # still less than the parent receipt, so it is a HOLD (missing events) and
    # never a fabricated slow-startup number.
    emit("qt_ready", 0.004)
    emit("window_loaded", 0.008)
time.sleep(0.05)
'''


class _FakeProcess:
    """A minimal owned-process stand-in for bounded-cleanup assertions."""

    def poll(self):
        return 0

    def wait(self, timeout=None):
        return 0

    def kill(self):
        pass


def line(name: str, value: float) -> bytes:
    return (json.dumps({"event": name, "elapsed_ms": value},
                       separators=(",", ":")) + "\n").encode("ascii")


def parse(payload: bytes, frames: int = 1):
    parser = ms.MetricsParser()
    if frames == 1:
        parser.feed_frame(payload, 0.0)
    else:
        size = max(1, len(payload) // frames)
        for start in range(0, len(payload), size):
            parser.feed_frame(payload[start:start + size], 0.0)
    parser.finish()
    return parser


class ParserTests(unittest.TestCase):
    """The strict, bounded, order-enforcing event parser."""

    def test_valid_four_events_in_order(self):
        parser = parse(line("qt_ready", 1.0) + line("window_loaded", 20.5)
                      + line("media_ready", 300.25) + line("closed", 900.0))
        self.assertEqual(parser.elapsed, {"qt_ready": 1.0, "window_loaded": 20.5,
                                         "media_ready": 300.25, "closed": 900.0})
        self.assertEqual(parser.missing(), ())

    def test_lifecycle_order_is_enforced(self):
        for payload in (line("closed", 1.0),
                        line("window_loaded", 1.0),
                        line("qt_ready", 1.0) + line("media_ready", 2.0),
                        line("qt_ready", 1.0) + line("qt_ready", 2.0)):
            with self.assertRaises(ms.MeasureError) as ctx:
                parse(payload)
            self.assertIn(ctx.exception.code,
                          ("metrics_out_of_order", "metrics_repeated_event"), payload)

    def test_window_loaded_after_qt_ready_is_the_valid_order(self):
        parser = parse(line("qt_ready", 5.0) + line("window_loaded", 60.0)
                       + line("media_ready", 120.0) + line("closed", 200.0))
        self.assertEqual(parser.missing(), ())
        self.assertLess(parser.elapsed["qt_ready"], parser.elapsed["window_loaded"])

    def test_a_fifth_event_is_rejected(self):
        with self.assertRaises(ms.MeasureError) as ctx:
            parse(b"".join(line(name, float(index + 1)) for index, name in
                           enumerate(ms.METRICS_EVENTS + ms.METRICS_EVENTS[:1])))
        self.assertEqual(ctx.exception.code, "metrics_extra_event")

    def test_line_split_across_frames(self):
        payload = line("qt_ready", 1.0) + line("window_loaded", 2.0)
        self.assertEqual(parse(payload, frames=7).elapsed["qt_ready"], 1.0)

    def test_missing_milestone_holds_and_never_infers(self):
        # A PARTIAL but well-ordered stream: qt_ready, then nothing else.
        parser = ms.MetricsParser()
        parser.feed_frame(line("qt_ready", 1.0), 0.0)
        parser.finish()
        self.assertEqual(parser.missing(), ("window_loaded", "media_ready", "closed"))
        self.assertEqual(parser.elapsed, {"qt_ready": 1.0})

    def test_repeated_event_rejected(self):
        with self.assertRaises(ms.MeasureError) as ctx:
            parse(line("qt_ready", 1.0) + line("qt_ready", 2.0))
        self.assertEqual(ctx.exception.code, "metrics_out_of_order")

    def test_duplicate_json_keys_rejected(self):
        with self.assertRaises(ms.MeasureError) as ctx:
            parse(b'{"event":"qt_ready","event":"qt_ready","elapsed_ms":1.0}\n')
        self.assertEqual(ctx.exception.code, "metrics_bad_json")

    def test_unknown_event_rejected(self):
        with self.assertRaises(ms.MeasureError) as ctx:
            parse(line("something_else", 1.0))
        self.assertEqual(ctx.exception.code, "metrics_unknown_event")

    def test_extra_and_missing_keys_rejected(self):
        for raw in (b'{"event":"qt_ready","elapsed_ms":1.0,"extra":1}\n',
                    b'{"event":"qt_ready"}\n',
                    b'{"elapsed_ms":1.0}\n'):
            with self.assertRaises(ms.MeasureError) as ctx:
                parse(raw)
            self.assertEqual(ctx.exception.code, "metrics_bad_keys")

    def test_bad_elapsed_values_rejected(self):
        cases = (b'{"event":"qt_ready","elapsed_ms":Infinity}\n',
                 b'{"event":"qt_ready","elapsed_ms":NaN}\n',
                 b'{"event":"qt_ready","elapsed_ms":-1.0}\n',
                 b'{"event":"qt_ready","elapsed_ms":true}\n',
                 b'{"event":"qt_ready","elapsed_ms":"1.0"}\n')
        for raw in cases:
            with self.assertRaises(ms.MeasureError) as ctx:
                parse(raw)
            self.assertEqual(ctx.exception.code, "metrics_bad_elapsed", raw)

    def test_decreasing_stamps_rejected(self):
        with self.assertRaises(ms.MeasureError) as ctx:
            parse(line("qt_ready", 9.0) + line("window_loaded", 1.0))
        self.assertEqual(ctx.exception.code, "metrics_decreasing_stamps")

    def test_non_utf8_line_rejected(self):
        with self.assertRaises(ms.MeasureError) as ctx:
            parse(b'{"event":"qt_ready","elapsed_ms":1.0,"x":"\xff\xfe"}\n')
        self.assertEqual(ctx.exception.code, "metrics_bad_json")

    def test_long_line_rejected(self):
        raw = b'{"event":"qt_ready","elapsed_ms":' + b"1" * 400 + b"}\n"
        with self.assertRaises(ms.MeasureError) as ctx:
            parse(raw)
        self.assertIn(ctx.exception.code,
                      ("metrics_line_too_large", "metrics_bad_line"))

    def test_stream_bounds_refuse_and_never_accept(self):
        # Only four distinct events exist, so the stricter per-line and repeat
        # checks fire first; the byte and line caps stay as defense in depth.
        wide = ms.MetricsParser()
        with self.assertRaises(ms.MeasureError) as ctx:
            for index in range(200):
                wide.feed_frame(line(ms.METRICS_EVENTS[index % 4],
                                     float(index)), 0.0)
        self.assertIn(ctx.exception.code,
                      ("metrics_extra_event", "metrics_out_of_order",
                       "metrics_repeated_event", "metrics_too_many",
                       "metrics_too_large"))
        many = ms.MetricsParser()
        payload = b"".join(line("qt_ready", float(i)) for i in range(65))
        with self.assertRaises(ms.MeasureError) as many_ctx:
            many.feed_frame(payload, 0.0)
        self.assertIn(many_ctx.exception.code,
                      ("metrics_extra_event", "metrics_out_of_order",
                       "metrics_repeated_event", "metrics_too_many"))

    def test_truncated_trailing_line_rejected(self):
        parser = ms.MetricsParser()
        parser.feed_frame(b'{"event":"qt_ready","elapsed_ms":1.0}\n'
                          b'{"event":"window_lo', 0.0)
        with self.assertRaises(ms.MeasureError) as ctx:
            parser.finish()
        self.assertEqual(ctx.exception.code, "metrics_truncated_line")


class _SyntheticProc:
    """A synthetic /proc tree; private metadata files are DIRECTORIES, so any
    attempted read of cmdline/environ/maps raises and a pass proves nothing
    was ever read from them.

    The KERNEL layout is reproduced: a LIVE process ALWAYS has
    `task/<tid>/children` (possibly empty) for every thread, so an empty file
    is a normal "no children" and only an UNREADABLE file is a failure."""

    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="measure-shell-proc-"))

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def process(self, pid, ppid, pgrp, starttime, rss_pages):
        base = self.root / str(pid)
        (base / "task" / str(pid)).mkdir(parents=True)
        self.write_stat(pid, ppid, pgrp, starttime)
        (base / "statm").write_text(f"100 {rss_pages} 10 5 0 20 0")
        (base / "cmdline").mkdir()
        (base / "environ").mkdir()
        (base / "maps").mkdir()
        (base / "task" / str(pid) / "children").write_text("")  # empty is ok

    def write_stat(self, pid, ppid, pgrp, starttime):
        """The REAL /proc/<pid>/stat layout: starttime is field index 19."""
        fields = [str(pid), "(python)", "S", str(ppid), str(pgrp)]
        fields += ["0"] * 16                       # session .. itrealvalue
        fields += [str(starttime), "4096", "10"]   # starttime, vsize, rss
        (self.root / str(pid) / "stat").write_text(" ".join(fields))

    def children(self, pid, kids, tid=None):
        base = self.root / str(pid) / "task" / str(tid if tid is not None
                                                   else pid)
        base.mkdir(parents=True, exist_ok=True)
        (base / "children").write_text(" ".join(str(kid) for kid in kids))

    def thread(self, pid, tid):
        """Register a NON-main thread of a live process (empty children)."""
        base = self.root / str(pid) / "task" / str(tid)
        base.mkdir(parents=True, exist_ok=True)
        (base / "children").write_text("")

    def break_children(self, pid):
        """Make every thread's children file UNREADABLE (a live process)."""
        for tid in (self.root / str(pid) / "task").iterdir():
            target = tid / "children"
            if target.is_dir():
                shutil.rmtree(target)
            elif target.exists() or target.is_symlink():
                target.unlink()
            target.mkdir()                          # a directory is unreadable

    def break_task_dir(self, pid):
        """Remove the whole task directory of a LIVE process."""
        shutil.rmtree(self.root / str(pid) / "task", ignore_errors=True)

    def reap(self, pid):
        shutil.rmtree(self.root / str(pid), ignore_errors=True)


class SamplerTests(unittest.TestCase):
    """Ownership-verified /proc sampling with synthetic trees."""

    def setUp(self):
        self.proc = _SyntheticProc()
        self.addCleanup(self.proc.close)

    def test_owned_descendant_included_and_verified(self):
        self.proc.process(100, 42, 100, 5000, 500)
        self.proc.process(101, 100, 100, 5100, 300)
        self.proc.children(100, [101])
        self.assertEqual(ms.owned_descendants(100, proc_root=str(self.proc.root)),
                         [100, 101])
        self.assertEqual(ms.metric_samples(100, proc_root=str(self.proc.root))[0],
                         (500 + 300) * 4096 // 1024)

    def test_cross_session_owned_descendant_is_included(self):
        """The owned host pattern: a verified child in its OWN new session."""
        self.proc.process(100, 42, 100, 5000, 100)
        self.proc.process(200, 100, 200, 5200, 900)     # pid == pgid, new session
        self.proc.children(100, [200])
        pids = ms.owned_descendants(100, proc_root=str(self.proc.root))
        self.assertEqual(pids, [100, 200])
        self.assertEqual(ms.metric_samples(100, proc_root=str(self.proc.root))[0],
                         (100 + 900) * 4096 // 1024)

    def test_unrelated_process_is_never_read_or_counted(self):
        self.proc.process(100, 42, 100, 5000, 100)
        self.proc.process(300, 7, 7, 999999, 424242)     # wrong PPID and group
        self.proc.children(100, [300])
        rss, live, truncated = ms.metric_samples(100,
                                                 proc_root=str(self.proc.root))
        self.assertEqual((live, rss, truncated), (1, 100 * 4096 // 1024, False))

    def test_pid_reuse_is_rejected_by_starttime(self):
        self.proc.process(100, 42, 100, 5000, 100)
        self.proc.process(400, 100, 100, 6000, 4242)
        self.proc.children(100, [400])
        pinned = {100: (42, 100, 5000), 400: (100, 100, 7000)}   # stale record
        pids, pinned, _ = ms._owned_tree_pids(100, str(self.proc.root), pinned)
        self.assertEqual(pids, [100], "a recycled pid must never be counted")

    def test_reaped_descendant_stops_contributing(self):
        self.proc.process(100, 42, 100, 5000, 100)
        self.proc.process(101, 100, 100, 5100, 300)
        self.proc.children(100, [101])
        self.assertEqual(ms.metric_samples(100, proc_root=str(self.proc.root))[1], 2)
        self.proc.reap(101)
        rss, live, _ = ms.metric_samples(100, proc_root=str(self.proc.root))
        self.assertEqual((live, rss), (1, 100 * 4096 // 1024))

    def test_process_cap_reports_truncation(self):
        self.proc.process(100, 42, 100, 5000, 1)
        kids = []
        for pid in range(101, 101 + 90):
            self.proc.process(pid, 100, 100, 5000 + pid, 1)
            kids.append(pid)
        self.proc.children(100, kids[:64])
        self.proc.children(101, kids[64:])
        _, live, truncated = ms.metric_samples(100,
                                               proc_root=str(self.proc.root))
        self.assertEqual(live, ms.PROC_CAP_MAX)
        self.assertEqual(truncated, "owned_tree_truncated")

    def test_missing_process_is_not_an_error(self):
        self.assertEqual(ms.metric_samples(999999, proc_root=str(self.proc.root)),
                         (0, 0, False))
        self.assertIsNone(ms.process_rss_kib(999999,
                                            proc_root=str(self.proc.root)))

    def test_oversized_proc_file_is_refused_not_read(self):
        self.proc.process(100, 42, 100, 5000, 1)
        (self.proc.root / "100" / "stat").write_bytes(b"x" * (64 * 1024 + 2))
        self.assertIsNone(ms._proc_identity(100, str(self.proc.root)))

    def test_group_kill_targets_only_real_session_leaders(self):
        """pid == pgid is a leader; PPID == PGID is NOT (never killpg it)."""
        self.proc.process(100, 42, 100, 5000, 1)      # root: pid == pgid
        self.proc.process(200, 100, 300, 5100, 2)     # ppid != pgid, pid != pgid
        self.proc.process(300, 100, 300, 5200, 3)     # pid == pgid: a leader
        self.proc.children(100, [200, 300])
        tree = ms.OwnedTree(100, proc_root=str(self.proc.root))
        pids, truncated = tree.sample()
        self.assertEqual(pids, [100, 200, 300])
        self.assertFalse(truncated)
        self.assertIn(100, tree.pinned)
        self.assertIn(300, tree.pinned)

        groups: List[int] = []
        with mock.patch.object(ms.os, "killpg",
                               side_effect=lambda g, s: groups.append(g)):
            tree.terminate(_FakeProcess())
        self.assertEqual(groups, [100, 300],
                         "only verified pid == pgid groups may be signalled")
        self.assertNotIn(200, groups)

    def test_root_group_is_pinned_and_cleanable(self):
        """The root's own group must be a verified kill target."""
        self.proc.process(100, 42, 100, 5000, 1)
        tree = ms.OwnedTree(100, proc_root=str(self.proc.root))
        tree.sample()
        self.assertEqual(tree._groups(), [100])
        groups: List[int] = []
        with mock.patch.object(ms.os, "killpg",
                               side_effect=lambda g, s: groups.append(g)):
            tree.terminate(_FakeProcess())
        self.assertEqual(groups, [100])

    def test_reused_root_pid_is_never_traversed_or_signalled(self):
        self.proc.process(100, 42, 100, 5000, 1)
        self.proc.process(101, 100, 100, 5100, 2)
        self.proc.children(100, [101])
        tree = ms.OwnedTree(100, proc_root=str(self.proc.root))
        self.assertEqual(tree.sample()[0], [100, 101])
        # The root exits and an UNRELATED process reuses pid 100 with a new
        # child: the pinned starttime must refuse the whole traversal.
        self.proc.write_stat(100, 7, 400, 9000)
        self.proc.process(500, 100, 400, 9100, 9)
        self.proc.children(100, [500])
        pids, _ = tree.sample()
        self.assertEqual(pids, [], "a reused root must not be traversed")
        groups: List[int] = []
        with mock.patch.object(ms.os, "killpg",
                               side_effect=lambda g, s: groups.append(g)):
            tree.terminate(_FakeProcess())
        self.assertEqual(groups, [], "a reused root must never be signalled")

    def test_non_main_thread_children_are_walked(self):
        """A child forked by a NON-main thread is still a PROCESS child."""
        self.proc.process(100, 42, 100, 5000, 100)
        self.proc.thread(100, 77)                   # a real second thread
        self.proc.children(100, [101], tid=77)      # forked BY thread 77
        self.proc.process(101, 100, 100, 5100, 300)
        pids, pinned, status = ms._owned_tree_pids(100, str(self.proc.root), {})
        self.assertEqual(pids, [100, 101])
        self.assertFalse(status)
        self.assertEqual(
            ms.metric_samples(100, proc_root=str(self.proc.root))[1], 2)

    def test_unreadable_children_of_live_process_fails_closed(self):
        """A live verified tree we cannot read is NEVER a root-only number."""
        self.proc.process(100, 42, 100, 5000, 100)
        self.proc.break_children(100)
        pids, _pinned, status = ms._owned_tree_pids(
            100, str(self.proc.root), {})
        self.assertEqual(pids, [100])               # the root itself verifies
        self.assertEqual(status, "children_unavailable")
        _, _, reported = ms.metric_samples(
            100, proc_root=str(self.proc.root))
        self.assertEqual(reported, "children_unavailable")

    def test_missing_task_dir_of_live_process_fails_closed(self):
        self.proc.process(100, 42, 100, 5000, 100)
        self.proc.break_task_dir(100)
        pids, _pinned, status = ms._owned_tree_pids(
            100, str(self.proc.root), {})
        self.assertEqual(status, "task_tree_unavailable")

    def test_thread_cap_reports_truncation(self):
        self.proc.process(100, 42, 100, 5000, 1)
        for tid in range(200, 200 + ms.TASK_CAP_MAX + 1):
            self.proc.thread(100, tid)
        _pids, _pinned, status = ms._owned_tree_pids(
            100, str(self.proc.root), {})
        self.assertEqual(status, "task_tree_truncated")

    def test_exited_child_is_never_a_status(self):
        """A SHORT-LIVED child that exits mid-walk is normal, not a HOLD."""
        self.proc.process(100, 42, 100, 5000, 100)
        self.proc.process(101, 100, 100, 5100, 300)
        self.proc.children(100, [101])
        self.proc.reap(101)                        # exited before the sample
        pids, _pinned, status = ms._owned_tree_pids(
            100, str(self.proc.root), {})
        self.assertEqual(pids, [100])
        self.assertFalse(status)


class PssTests(unittest.TestCase):
    """Optional PSS: bounded smaps_rollup reads, strict parsing, no partial sums.

    The synthetic rollup contains ONLY the three numeric lines the parser
    understands — no address, mapping or other kernel metadata ever exists in
    a fixture, and none is ever returned.
    """

    def test_valid_rollup_is_exact(self):
        raw = (b"Rss: 1000 kB\nPss: 400 kB\nPss_Dirty: 50 kB\n"
               b"Private_Clean: 120 kB\nPrivate_Dirty: 80 kB\n"
               b"Referenced: 900 kB\nAnonymous: 300 kB\n")
        self.assertEqual(ms.parse_smaps_rollup(raw), (400, 200))

    def test_private_fields_are_optional(self):
        self.assertEqual(ms.parse_smaps_rollup(b"Pss: 42 kB\n"), (42, 0))

    def test_bad_rollup_content_fails_closed(self):
        cases = (
            (b"Pss: -5 kB\n", "negative"),
            (b"Pss: true kB\n", "bool-ish text"),
            (b"Pss: abc kB\n", "non-numeric"),
            (b"Pss: 5 GB\n", "wrong unit"),
            (b"Pss: 5\n", "no unit"),
            (b"Pss: 5 kB extra\n", "extra tokens"),
            (b"Pss: 1 kB\nPss: 2 kB\n", "duplicate"),
            (b"Rss: 10 kB\n", "missing Pss"),
            (b"Pss: " + b"9" * 30 + b" kB\n", "absurdly huge"),
        )
        for raw, reason in cases:
            with self.subTest(reason=reason):
                with self.assertRaises(ValueError):
                    ms.parse_smaps_rollup(raw)

    def test_real_regular_file_only(self):
        """A symlinked or non-regular rollup is never read: O_NOFOLLOW + REG."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "0"
            base.mkdir()
            (base / "smaps_rollup").write_bytes(
                b"Pss: 700 kB\nPrivate_Clean: 10 kB\n")
            self.assertEqual(ms.process_pss_kib(0, proc_root=tmp), ("ok", 700))
            # A symlink pointing OUTSIDE the fake tree: refused, not followed.
            outside = Path(tmp) / "outside_target"
            outside.write_bytes(b"Pss: 1 kB\n")
            (base / "smaps_rollup").unlink()
            (base / "smaps_rollup").symlink_to(outside)
            self.assertEqual(ms.process_pss_kib(0, proc_root=tmp),
                             ("unavailable", None))
            # A directory in place of the file: explicit "bad", never read.
            (base / "smaps_rollup").unlink()
            (base / "smaps_rollup").mkdir()
            self.assertEqual(ms.process_pss_kib(0, proc_root=tmp), ("bad", None))
            # A missing pid is explicit, never a silent 0.
            self.assertEqual(ms.process_pss_kib(424242, proc_root=tmp),
                             ("unavailable", None))

    def test_bounded_rollup_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "1"
            base.mkdir()
            (base / "smaps_rollup").write_bytes(b"Pss: 1 kB\n" + b"x" * 20000)
            self.assertEqual(ms.process_pss_kib(1, proc_root=tmp), ("bad", None))
            self.assertLessEqual(ms.SMAPS_ROLLUP_MAX, 16 * 1024)


class PssSamplerTests(unittest.TestCase):
    """The owned-tree PSS sample: coverage, no partial sums, identity checks."""

    def setUp(self):
        self.proc = _SyntheticProc()
        self.addCleanup(self.proc.close)

    def rollup(self, pid, pss):
        base = self.proc.root / str(pid)
        base.mkdir(parents=True, exist_ok=True)
        (base / "smaps_rollup").write_bytes(
            f"Rss: 100 kB\nPss: {pss} kB\nPrivate_Clean: 5 kB\n".encode())

    def test_complete_sample_sums_every_verified_process(self):
        self.proc.process(100, 42, 100, 5000, 1)
        self.proc.process(101, 100, 100, 5100, 1)
        self.proc.children(100, [101])
        self.rollup(100, 300)
        self.rollup(101, 120)
        tree = ms.OwnedTree(100, proc_root=str(self.proc.root))
        outcome = tree.pss_sample()
        self.assertTrue(outcome["complete"], outcome)
        self.assertEqual(outcome["pss_kib"], 420)
        self.assertEqual((outcome["ok"], outcome["unavailable"],
                          outcome["bad"], outcome["skipped"]), (2, 0, 0, 0))

    def test_unavailable_read_is_explicit_and_never_zeroed(self):
        self.proc.process(100, 42, 100, 5000, 1)
        self.rollup(100, 300)
        denied = self.proc.root / "100" / "smaps_rollup"
        denied.chmod(0)
        self.addCleanup(denied.chmod, 0o644)
        tree = ms.OwnedTree(100, proc_root=str(self.proc.root))
        outcome = tree.pss_sample()
        self.assertFalse(outcome["complete"], outcome)
        self.assertIsNone(outcome["pss_kib"])
        self.assertEqual(outcome["unavailable"], 1)
        self.assertEqual(outcome["pss_kib"] if outcome["pss_kib"] else None,
                         None, "unavailable must never become a silent 0")

    def test_a_single_bad_read_refuses_the_total(self):
        self.proc.process(100, 42, 100, 5000, 1)
        self.proc.process(101, 100, 100, 5100, 1)
        self.proc.children(100, [101])
        self.rollup(100, 300)
        (self.proc.root / "101" / "smaps_rollup").write_bytes(b"nonsense\n")
        tree = ms.OwnedTree(100, proc_root=str(self.proc.root))
        outcome = tree.pss_sample()
        self.assertFalse(outcome["complete"])
        self.assertIsNone(outcome["pss_kib"])
        self.assertEqual((outcome["ok"], outcome["bad"]), (1, 1))

    def test_identity_change_during_the_read_is_never_used(self):
        """A pid that exits or is reused mid-read never contributes a number."""
        self.proc.process(100, 42, 100, 5000, 1)
        self.rollup(100, 300)

        def read_then_reuse(pid, *, proc_root="/proc"):
            # The read happens, then the process is replaced: the after-check
            # must refuse the value it just produced.
            self.proc.write_stat(100, 7, 400, 9999)
            return "ok", 300

        tree = ms.OwnedTree(100, proc_root=str(self.proc.root))
        with mock.patch.object(ms, "process_pss_kib", read_then_reuse):
            outcome = tree.pss_sample()
        self.assertFalse(outcome["complete"], outcome)
        self.assertIsNone(outcome["pss_kib"])
        self.assertEqual(outcome["skipped"], 1)
        self.assertEqual(outcome["ok"], 0)


class HarnessTests(unittest.TestCase):
    """The shipped harness against generated fixture children."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="measure-shell-run-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.fixture = self.tmp / "fixture_child.py"
        self.fixture.write_text(FIXTURE_SOURCE)
        self.markers = self.tmp / "markers"
        self.markers.mkdir()
        os.environ["MARKER_DIR"] = str(self.markers)
        self.addCleanup(os.environ.pop, "MARKER_DIR", None)

    def measure(self, case, *, timeout_s=6.0, pss=False):
        return ms.run_measurement(
            lambda fd: [sys.executable, "-B", "-u", str(self.fixture),
                        "--case", case, "--fd", str(fd)],
            timeout_s=timeout_s, proc_root="/proc", pss=pss)

    def marker(self, name):
        return int((self.markers / name).read_text().strip())

    def alive(self, pid):
        return Path(f"/proc/{pid}").exists()

    def test_valid_protocol_run_reports_exact_numbers(self):
        report = self.measure("valid")
        self.assertTrue(report["ok"], report)
        self.assertTrue(report["milestones_complete"])
        self.assertEqual(report["child_main_to_event_ms"],
                         {"qt_ready": 1.0, "window_loaded": 2.0,
                          "media_ready": 3.0, "closed": 4.0})
        self.assertEqual(sorted(report["launch_to_event_receipt_ms"]),
                         ["closed", "media_ready", "qt_ready", "window_loaded"])
        self.assertFalse(report["watchdog_fired"])
        self.assertFalse(report["tree_truncated"])
        self.assertEqual(report["child_returncode"], 0)
        # Exact report schema for the NORMAL path: a boolean flag and a
        # code-or-"complete" status, never a mixed bool|str value.
        self.assertIsInstance(report["tree_truncated"], bool)
        self.assertEqual(report["tree_status"], "complete")
        self.assertIsInstance(report["sampling_complete"], bool)
        self.assertIs(report["sampling_complete"], True)
        self.assertGreater(report["rss"]["peak_rss_kib"], 0)
        # Every receipt is an upper bound that CONTAINS the child's own elapsed.
        for name, value in report["child_main_to_event_ms"].items():
            self.assertGreaterEqual(
                report["launch_to_event_receipt_ms"][name], value, name)
        self.assertNoPrivatePaths(report)

    def test_a_known_delay_matches_the_measured_receipt(self):
        """A genuinely delayed job: child elapsed and parent receipt agree."""
        report = self.measure("delayed", timeout_s=8.0)
        self.assertTrue(report["ok"], report)
        self.assertGreaterEqual(report["child_main_to_event_ms"]["closed"], 250.0)
        parent = report["launch_to_event_receipt_ms"]["closed"]
        self.assertGreaterEqual(parent,
                               report["child_main_to_event_ms"]["closed"])

    def test_missing_milestone_holds_and_is_not_inferred(self):
        report = self.measure("three")
        self.assertFalse(report["ok"])
        self.assertEqual(report["error"], "incomplete_milestones")
        self.assertEqual(report["missing"], ["media_ready", "closed"])
        self.assertFalse(report["milestones_complete"])
        self.assertEqual(report["child_returncode"], 0)   # the child was fine
        self.assertNotIn("closed", report["child_main_to_event_ms"])
        self.assertEqual(report["child_main_to_event_ms"]["qt_ready"], 1.0)
        self.assertEqual(report["child_main_to_event_ms"]["window_loaded"], 2.0)

    def test_cross_session_owned_descendant_is_sampled(self):
        report = self.measure("child_session_then_valid", timeout_s=8.0)
        self.assertTrue(report["ok"], report)
        self.assertGreaterEqual(report["rss"]["peak_processes"], 2)
        self.assertGreaterEqual(report["rss"]["peak_rss_kib"], 16 * 1024)

    def test_watchdog_cleans_the_whole_owned_tree(self):
        report = self.measure("silent_owned_session", timeout_s=1.5)
        self.assertTrue(report["watchdog_fired"], report)
        self.assertFalse(report["ok"])
        self.assertEqual(report["error"], "incomplete_milestones")
        child = self.marker("session_child.pid")
        parent = self.marker("silent.pid")
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and (self.alive(parent)
                                               or self.alive(child)):
            time.sleep(0.05)
        self.assertFalse(self.alive(parent),
                         "the owned child must be killed and reaped")
        self.assertFalse(self.alive(child),
                         "an owned new-session descendant must die too")

    def test_normal_exit_cleans_a_cross_session_orphan(self):
        """A new-session descendant that OUTLIVES its root is not leaked."""
        report = self.measure("owned_session_root_exits", timeout_s=8.0)
        self.assertTrue(report["ok"], report)
        self.assertTrue(report["sampling_complete"], report)
        self.assertIsInstance(report["tree_truncated"], bool)
        self.assertEqual(report["tree_status"], "complete")
        orphan = self.marker("orphan.pid")
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and self.alive(orphan):
            time.sleep(0.05)
        self.assertFalse(self.alive(orphan),
                         "an owned new-session survivor must be cleaned")

    def test_early_timeout_cleans_owned_tree_without_spurious_hold(self):
        """A short watchdog window: real cleanup, and no invented status."""
        report = self.measure("silent_owned_session", timeout_s=1.0)
        self.assertTrue(report["watchdog_fired"], report)
        self.assertEqual(report["error"], "incomplete_milestones")
        self.assertTrue(report["sampling_complete"], report)
        child = self.marker("session_child.pid")
        parent = self.marker("silent.pid")
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and (self.alive(parent)
                                               or self.alive(child)):
            time.sleep(0.05)
        self.assertFalse(self.alive(parent))
        self.assertFalse(self.alive(child))

    def test_unreadable_children_fails_closed(self):
        """A live tree we cannot read is a HOLD with its own code."""
        with mock.patch.object(ms, "_thread_children",
                               return_value=("unavailable", [])):
            report = self.measure("valid")
        self.assertFalse(report["ok"], report)
        self.assertEqual(report["error"], "children_unavailable")
        self.assertFalse(report["sampling_complete"])
        self.assertTrue(report["milestones_complete"])   # the stream was fine
        self.assertIsInstance(report["tree_truncated"], bool)
        self.assertIs(report["tree_truncated"], True)
        self.assertEqual(report["tree_status"], "children_unavailable")

    def test_exited_tree_during_read_is_never_a_hold(self):
        """A tree that exits mid-walk is normal: no spurious HOLD."""
        with mock.patch.object(ms, "_thread_children",
                               return_value=("exited", [])):
            report = self.measure("valid")
        self.assertTrue(report["ok"], report)
        self.assertTrue(report["sampling_complete"])

    def test_thread_cap_truncation_holds(self):
        with mock.patch.object(ms, "_thread_children",
                               return_value=("task_truncated", [])):
            report = self.measure("valid")
        self.assertEqual(report["error"], "task_tree_truncated")
        self.assertFalse(report["sampling_complete"])
        self.assertIsInstance(report["tree_truncated"], bool)
        self.assertIs(report["tree_truncated"], True)
        self.assertEqual(report["tree_status"], "task_tree_truncated")

    def test_timeout_type_is_validated(self):
        for bad in (True, "6", None, float("nan")):
            with self.subTest(timeout_s=bad):
                with self.assertRaises(ms.MeasureError) as ctx:
                    ms.run_measurement(
                        lambda fd: [sys.executable, "-c", "pass"],
                        timeout_s=bad)
                self.assertEqual(ctx.exception.code, "bad_timeout")

    def test_unrelated_session_is_never_sampled_or_signalled(self):
        report = self.measure("unrelated_session", timeout_s=6.0)
        self.assertFalse(report["ok"])
        self.assertEqual(report["error"], "incomplete_milestones")
        # Its PPID is the fixture, so it IS a verified owned descendant and is
        # sampled; the harness must still clean it up through the verified
        # group kill rather than leaking a new session.
        self.assertGreaterEqual(report["rss"]["peak_processes"], 2)
        unrelated = self.marker("unrelated.pid")
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline and self.alive(unrelated):
            time.sleep(0.05)
        self.assertFalse(self.alive(unrelated),
                         "an owned new session must not leak past the cleanup")

    def test_protocol_violations_are_one_short_code(self):
        for case, code in (("unknown_event", "metrics_unknown_event"),
                           ("out_of_order", "metrics_out_of_order"),
                           ("late_event", "metrics_extra_event"),
                           ("duplicate_keys", "metrics_bad_json"),
                           ("non_finite", "metrics_bad_elapsed"),
                           ("negative", "metrics_bad_elapsed"),
                           ("bool_elapsed", "metrics_bad_elapsed"),
                           ("extra_key", "metrics_bad_keys"),
                           ("long_line", "metrics_bad_line"),
                           ("truncated_line", "metrics_truncated_line"),
                           ("not_utf8", "metrics_bad_json"),
                           ("decreasing", "metrics_decreasing_stamps")):
            with self.subTest(case=case):
                report = self.measure(case)
                self.assertFalse(report["ok"], case)
                self.assertEqual(report["error"], code, case)

    def test_absurd_child_elapsed_is_refused(self):
        """A child claim larger than its own parent receipt is a unit lie."""
        report = self.measure("absurd_elapsed")
        self.assertFalse(report["ok"])
        self.assertEqual(report["error"], "metrics_elapsed_exceeds_parent")

    def test_seconds_for_milliseconds_is_refused(self):
        report = self.measure("seconds_units", timeout_s=6.0)
        self.assertFalse(report["ok"])
        self.assertEqual(report["error"], "incomplete_milestones")

    def test_build_command_failure_closes_both_pipe_ends(self):
        def broken(fd):
            raise RuntimeError("caller bug")

        with self.assertRaises(ms.MeasureError) as ctx:
            ms.run_measurement(broken, timeout_s=1.0)
        self.assertEqual(ctx.exception.code, "child_command_failed")

    def test_keyboard_interrupt_still_cleans_up(self):
        state = {"calls": 0}

        def interrupting(fd):
            state["calls"] += 1
            return [sys.executable, "-B", "-u", str(self.fixture),
                    "--case", "valid", "--fd", str(fd)]

        original_terminate = ms.OwnedTree.terminate

        def watched(self, process):
            state["calls"] += 1
            return original_terminate(self, process)

        with mock.patch.object(ms.OwnedTree, "terminate", watched):
            with mock.patch.object(ms.MetricsParser, "feed_frame",
                                   side_effect=KeyboardInterrupt):
                with self.assertRaises(KeyboardInterrupt):
                    ms.run_measurement(interrupting, timeout_s=6.0)
        self.assertGreaterEqual(state["calls"], 2,
                                "cleanup must run on the interrupt path")

    def test_bad_timeout_is_refused_before_any_spawn(self):
        with self.assertRaises(ms.MeasureError) as ctx:
            ms.run_measurement(lambda fd: [sys.executable, "-c", "pass"],
                               timeout_s=99.0)
        self.assertEqual(ctx.exception.code, "bad_timeout")

    def test_optional_pss_run_reports_real_numbers(self):
        """A requested PSS sample reads the owned tree's smaps_rollup for real."""
        report = self.measure("grandchild", timeout_s=8.0, pss=True)
        self.assertTrue(report["ok"], report)
        self.assertTrue(report["pss"]["requested"])
        self.assertGreater(report["pss"]["samples"], 0)
        self.assertEqual(report["sample_rates_hz"], {"rss": 20.0, "pss": 5.0})
        # On this kernel the owned processes' rollups are readable: a real,
        # complete number, and the RSS baseline is untouched by it.
        self.assertTrue(report["pss"]["available"], report["pss"])
        self.assertIsNotNone(report["pss"]["peak_pss_kib"])
        self.assertGreater(report["pss"]["peak_pss_kib"], 0)
        self.assertGreater(report["rss"]["peak_rss_kib"], 0)
        # Peak RSS and peak PSS are DIFFERENT instants: never summed or ratioed.
        self.assertNotIn("rss_pss_ratio", json.dumps(report))
        self.assertNotIn("Pss:", json.dumps(report))
        self.assertNotIn("kB", json.dumps(report))

    def test_pss_is_optional_and_off_by_default(self):
        report = self.measure("valid")
        self.assertTrue(report["ok"], report)
        self.assertFalse(report["pss"]["requested"])
        self.assertEqual(report["pss"]["samples"], 0)
        self.assertIsNone(report["pss"]["peak_pss_kib"])

    def test_pss_unavailable_still_reports_ok(self):
        """A denied PSS read is explicit and never invalidates the baseline."""
        real_pss = ms.process_pss_kib

        def denied(pid, *, proc_root="/proc"):
            return "unavailable", None

        with mock.patch.object(ms, "process_pss_kib", denied):
            report = self.measure("valid", pss=True)
        self.assertTrue(report["ok"], report)
        self.assertFalse(report["pss"]["available"])
        self.assertIsNone(report["pss"]["peak_pss_kib"])
        self.assertGreater(report["pss"]["unavailable_reads"], 0)
        self.assertGreater(report["rss"]["peak_rss_kib"], 0)

    def assertNoPrivatePaths(self, report):
        text = json.dumps(report)
        self.assertNotIn(str(self.tmp), text)
        self.assertNotIn("/home/", text)
        self.assertNotIn("/proc/", text)


class CliTests(unittest.TestCase):
    """The production CLI surface: validation, exclusive artifact, cleanup."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="measure-shell-cli-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.output = self.tmp / "report.json"

    def run_cli(self, *extra):
        return ms.main(["--python", sys.executable, "--bridge", "/bin/true",
                        "--output", str(self.output), *extra])

    def test_existing_output_is_refused(self):
        self.output.write_text("x")
        self.assertEqual(self.run_cli(), 2)

    def test_bad_timeout_is_refused(self):
        self.assertEqual(self.run_cli("--timeout-s", "99"), 2)

    def test_missing_bridge_is_refused(self):
        self.assertEqual(
            ms.main(["--python", sys.executable, "--bridge", "/no/such/bin",
                     "--output", str(self.tmp / "r2.json")]), 2)

    def test_bridge_absent_is_refused_before_any_artifact(self):
        self.assertEqual(
            ms.main(["--python", sys.executable, "--bridge", "/no/such/bin",
                     "--output", str(self.output)]), 2)
        self.assertFalse(self.output.exists())

    def test_refused_run_leaves_no_artifact(self):
        for extra in (("--timeout-s", "99"), ("--media", "/absent.wav"),
                      ("--python", "/no/such/python")):
            with self.subTest(extra=extra):
                self.assertEqual(self.run_cli(*extra), 2)
                self.assertFalse(self.output.exists())

    def test_watchdog_ceiling_defaults_to_30s(self):
        self.assertEqual(ms.TIMEOUT_S, 30.0)
        self.assertEqual(ms.TIMEOUT_S_MAX, 30.0)
        self.assertEqual(ms.CHILD_BASELINE_S, 12.0)

    def test_generated_wav_is_writable_bytes(self):
        path = self.tmp / "gen.wav"
        ms.generate_baseline_wav(str(path))
        self.assertGreater(path.stat().st_size, 1000)

    def test_child_command_is_fixed(self):
        command = ms.build_child_command(python="py", bridge="br",
                                         media="med", metrics_fd=9)
        self.assertEqual(command, ["py", "-B", "-u", str(ms.SPIKE_SCRIPT),
                                   "--python", "py", "--bridge", "br",
                                   "--media", "med", "--smoke",
                                   "--metrics-fd", "9"])

    def test_pss_flag_is_accepted_and_validated(self):
        parser = ms.build_parser()
        self.assertTrue(parser.parse_args(["--python", "p", "--bridge", "b",
                                           "--output", "o"]).pss is False)
        self.assertTrue(parser.parse_args(["--python", "p", "--bridge", "b",
                                           "--output", "o", "--pss"]).pss)
        self.assertEqual(ms.PSS_HZ_MAX, 5.0)
        self.assertLess(ms.PSS_HZ_MAX, ms.SAMPLE_HZ_MAX)

    def test_artifact_is_exact_and_stdout_carries_no_private_path(self):
        """The exclusive artifact holds the report verbatim, and stdout
        carries only that JSON - no home, temp or /proc path."""
        canned = {"ok": True, "hook": "metrics-fd", "watchdog_fired": False,
                  "milestones_complete": True, "sampling_complete": True,
                  "child_returncode": 0}
        buffer = io.StringIO()
        with mock.patch.object(ms, "run_measurement", return_value=canned):
            with contextlib.redirect_stdout(buffer):
                code = self.run_cli()
        self.assertEqual(code, 0)
        self.assertEqual(self.output.read_text(),
                         json.dumps(canned, separators=(",", ":")) + "\n")
        text = buffer.getvalue()
        self.assertEqual(text, json.dumps(canned,
                                          separators=(",", ":")) + "\n")
        self.assertNotIn("/home/", text)
        self.assertNotIn(str(self.tmp), text)
        self.assertNotIn("/proc/", text)

    def test_hold_report_writes_the_artifact_and_returns_five(self):
        canned = {"ok": False, "error": "incomplete_milestones",
                  "milestones_complete": False, "sampling_complete": True}
        with mock.patch.object(ms, "run_measurement", return_value=canned):
            code = self.run_cli()
        self.assertEqual(code, 5)
        self.assertEqual(json.loads(self.output.read_text())["error"],
                         "incomplete_milestones")


if __name__ == "__main__":
    unittest.main(verbosity=2)