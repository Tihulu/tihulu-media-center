#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Bounded, non-intrusive startup/memory companion for the SHIPPED Qt spike.

Runs the EXISTING shipped spike command (`--python --bridge --media --smoke`,
plus the wired `--metrics-fd N` hook): no inference, no asset, no model, no
arbitrary exec, no script selection, and PUBLIC NUMBERS ONLY (the child's own
streams go to DEVNULL; no path, argv, log, id or caption text is emitted).

Timing basis, stated and never inferred:
  - `child_main_to_event_ms` — the child's own `elapsed_ms`, relative to its
    main-entry `time.monotonic()` t0: accurate, no offset is needed.
  - `launch_to_event_receipt_ms` — parent monotonic from immediately BEFORE the
    spawn: an UPPER BOUND containing the spawn and the pipe IPC delay.
  - the spawn-to-child-main offset is NOT measurable here, so NO
    `spawn_to_window_loaded` number is produced or claimed.
  - a child `elapsed_ms` that EXCEEDS its own parent-side receipt by more than
    the clock-rounding epsilon is refused (a seconds/ms unit confusion can
    never masquerade as a slow startup).

The parent watchdog is bounded at 30 s and is NOT the child's budget: the
spike keeps its own 12 s baseline smoke window, and this harness only holds
the outer ceiling. Sampled RSS is a SUM over the verified owned tree — which
includes owned descendants in their OWN new sessions (the owned host is
spawned into one) — and shared pages are double-counted: it is NOT PSS.

Sampling reads /proc for the owned tree only: a process joins when BOTH its
PPID (its discoverer) and its (pid, starttime) identity verify, so neither an
unrelated process nor a recycled pid is ever read, counted or signalled, and
only bounded `stat`/`statm`/`task/*/children` reads happen — never argv,
environ, cmdline or maps. The descendant walk enumerates the KERNEL's own
thread list (`/proc/<pid>/task/<tid>/children`, main thread included): a child
of ANY thread still carries the PROCESS pid as its PPID in `stat`, so
ownership is re-verified against the process, never against the creating
thread, and no global /proc scan ever happens. Provenance is explicit: a
thread/children read that fails for a process that is STILL ALIVE is
`sampling_complete=false` with a short code (`children_unavailable`,
`task_tree_unavailable`, `task_tree_truncated`), never a silent root-only
undercount; a process that simply EXITED mid-read is a normal short-lived
observation and is never a HOLD. Missing milestones are NEVER inferred: the
measurement HOLDS with `incomplete_milestones`; a truncated owned tree or a
zero-sample run also HOLDS rather than claiming a whole-tree peak. The root
identity is pinned SYNCHRONOUSLY immediately after the spawn (an unreaped
child pid cannot be recycled), and when the root has exited normally the
already-pinned tree is re-checked so an owned cross-session survivor is
cleaned instead of leaked. Documented UNRECOVERABLE limitation: a descendant
that was never observed before the parent dies (root death, or this parent
dying first) is unpinned and cannot be cleaned; no subreaper or any other
global change is made to chase it.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import select
import signal
import stat
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

PORTABLE_DIR = Path(__file__).resolve().parents[1]
SPIKE_SCRIPT = PORTABLE_DIR / "shell" / "qt_spike.py"

METRICS_FLAG = "--metrics-fd"
METRICS_EVENTS = ("qt_ready", "window_loaded", "media_ready", "closed")
LINE_BYTES_MAX = 256               # one child os.write is capped at 256 bytes
FRAME_BYTES_MAX = 4096             # parent read frame
TOTAL_BYTES_MAX = 16 * 1024        # whole event-stream bound
LINES_MAX = 64                     # defensive raw-line cap (the protocol is 4)
TIMING_MS_MAX = 10 * 60 * 1000.0   # a value past this is bogus, not a timing
CLOCK_EPSILON_MS = 50.0            # child vs parent clock-rounding allowance

# The parent watchdog ceiling. It is NOT the child's own budget.
TIMEOUT_S_MAX = 30.0
TIMEOUT_S = TIMEOUT_S_MAX
CHILD_BASELINE_S = 12.0            # the shipped spike keeps its own 12 s smoke

# Sampling bounds: <= 20 Hz, <= 64 processes, owned tree only.
SAMPLE_HZ_MAX = 20.0
PROC_CAP_MAX = 64
SAMPLE_INTERVAL_S = 1.0 / SAMPLE_HZ_MAX
EXIT_DRAIN_S = 0.2                 # post-exit grace before EOF is assumed
PROC_READ_MAX = 64 * 1024          # bounded stat read
TASK_CAP_MAX = 128                 # bounded per-process thread list
TID_NAME_MAX = 10                  # a decimal TID is at most 10 digits
CHILDREN_READ_MAX = 4096           # bounded one-thread children read
STATM_READ_MAX = 128 * 1024        # bounded statm read
SMAPS_ROLLUP_MAX = 16 * 1024       # bounded smaps_rollup read (PSS is optional)
PSS_KB_MAX = 1024 * 1024 * 1024    # 1 TiB in kB: anything past it is bogus
PSS_HZ_MAX = 5.0                   # PSS is the EXPENSIVE read: <= 5 Hz
PSS_INTERVAL_S = 1.0 / PSS_HZ_MAX
REAP_WAIT_S = 5.0
TERM_GRACE_S = 1.0
SAMPLE_RATE = 16000
GENERATED_WAV_S = 2.0
PAGE_SIZE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
# O_NOFOLLOW: never follow a symlinked final component when reading /proc.
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)


class MeasureError(Exception):
    """Short, code-only failure; never carries a path, message or log text."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _fail(code: str) -> int:
    print(json.dumps({"ok": False, "error": code}, separators=(",", ":")))
    return 2


def _reject_duplicate_keys(pairs: List[Tuple[str, object]]) -> Dict:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate JSON key")
    return dict(pairs)


class MetricsParser:
    """One-shot, bounded parser for the inherited metrics pipe.

    Frame-safe (a line may arrive split across reads), strict UTF-8, exact
    keys, duplicate JSON keys rejected, unknown or repeated events rejected,
    the four events must arrive in lifecycle order, and stamps must be
    non-decreasing, so a broken or hostile child cannot expand the parse. A
    stream missing any of the four events stays incomplete: nothing is
    ever inferred.
    """

    def __init__(self) -> None:
        self._pending = bytearray()
        self._total = 0
        self._lines = 0
        self._expected = 0
        self.elapsed: Dict[str, float] = {}
        self.receipt: Dict[str, float] = {}
        self._previous: Optional[float] = None

    def feed_frame(self, chunk: bytes, now: float) -> None:
        if not isinstance(chunk, (bytes, bytearray)):
            raise MeasureError("metrics_not_bytes")
        self._total += len(chunk)
        if self._total > TOTAL_BYTES_MAX:
            raise MeasureError("metrics_too_large")
        self._pending += chunk
        while True:
            split = self._pending.find(b"\n")
            if split < 0:
                if len(self._pending) > LINE_BYTES_MAX:
                    raise MeasureError("metrics_line_too_large")
                return
            raw = bytes(self._pending[:split])
            del self._pending[:split + 1]
            self._lines += 1
            if self._lines > LINES_MAX:
                raise MeasureError("metrics_too_many")
            self._parse_line(raw, now)

    def _parse_line(self, raw: bytes, now: float) -> None:
        if not raw or len(raw) > LINE_BYTES_MAX:
            raise MeasureError("metrics_bad_line")
        try:
            record = json.loads(raw.decode("utf-8"),
                                object_pairs_hook=_reject_duplicate_keys)
        except (UnicodeDecodeError, ValueError):
            raise MeasureError("metrics_bad_json") from None
        if not isinstance(record, dict) or set(record) != {"event", "elapsed_ms"}:
            raise MeasureError("metrics_bad_keys")
        event = record["event"]
        if not isinstance(event, str) or event not in METRICS_EVENTS:
            raise MeasureError("metrics_unknown_event")
        if self._expected >= len(METRICS_EVENTS):
            raise MeasureError("metrics_extra_event")
        if event != METRICS_EVENTS[self._expected]:
            raise MeasureError("metrics_out_of_order")
        value = record["elapsed_ms"]
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(float(value))
                or not 0.0 <= float(value) <= TIMING_MS_MAX):
            raise MeasureError("metrics_bad_elapsed")
        if self._previous is not None and float(value) < self._previous:
            raise MeasureError("metrics_decreasing_stamps")
        self._previous = float(value)
        self._expected += 1
        self.elapsed[event] = float(value)
        self.receipt[event] = now

    def finish(self) -> None:
        if self._pending:
            raise MeasureError("metrics_truncated_line")

    def missing(self) -> Tuple[str, ...]:
        return METRICS_EVENTS[self._expected:]


def _bounded_read(path: str, limit: int) -> Optional[bytes]:
    """A bounded single-file read; None when unreadable or oversized."""
    try:
        with open(path, "rb") as handle:
            return handle.read(limit + 1)
    except OSError:
        return None


def _bounded_regular_read(path: str, limit: int) -> Tuple[str, Optional[bytes]]:
    """A bounded read of a REAL regular file only (O_NOFOLLOW + fstat REG).

    Returns ("ok", bytes) | ("unavailable", None) | ("bad", None): a symlink,
    a directory or any non-regular kernel object is never read.
    """
    try:
        fd = os.open(path, os.O_RDONLY | _O_NOFOLLOW)
    except FileNotFoundError:
        return "unavailable", None
    except OSError:
        return "unavailable", None
    try:
        try:
            info = os.fstat(fd)
        except OSError:
            return "unavailable", None
        if not stat.S_ISREG(info.st_mode):
            return "bad", None
        try:
            data = os.read(fd, limit + 1)
        except OSError:
            return "unavailable", None
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    if data is None or len(data) > limit:
        return "bad", None
    return "ok", data


def parse_smaps_rollup(raw: bytes) -> Tuple[int, int]:
    """Pss / Private_Clean / Private_Dirty in kB from smaps_rollup ONLY.

    Just three numeric fields are understood; no raw line, address, mapping or
    other kernel metadata is ever stored or returned. Fail-closed on anything
    unexpected: a negative, non-numeric, wrong-unit, duplicated, oversized or
    missing `Pss:` (the two private fields are optional) refuses the value.
    """
    found: Dict[str, int] = {}
    for line in raw.splitlines():
        parts = line.split(b":", 1)
        if len(parts) != 2:
            continue
        key = parts[0].strip()
        if key not in (b"Pss", b"Private_Clean", b"Private_Dirty"):
            continue                            # anything else is ignored
        if key in found:
            raise ValueError("duplicate")
        tail = parts[1].strip().split()
        if len(tail) != 2 or tail[1] != b"kB":
            raise ValueError("unit")
        try:
            value = int(tail[0])
        except ValueError:
            raise ValueError("number") from None
        if value < 0 or value > PSS_KB_MAX:
            raise ValueError("range")
        found[key] = value
    if b"Pss" not in found:
        raise ValueError("missing")
    return found[b"Pss"], found.get(b"Private_Clean", 0) + found.get(b"Private_Dirty", 0)


def process_pss_kib(pid: int, *, proc_root: str = "/proc"
                    ) -> Tuple[str, Optional[int]]:
    """(status, Pss KiB) for ONE verified pid: bounded smaps_rollup only.

    Never /proc/maps, never full smaps, never cmdline/environ, and never an
    unverified pid. "unavailable" (permission, missing) is explicit and is NOT
    a zero; "bad" is a refused content shape.
    """
    status, raw = _bounded_regular_read(
        os.path.join(proc_root, str(pid), "smaps_rollup"), SMAPS_ROLLUP_MAX)
    if status != "ok" or raw is None:
        return status, None
    try:
        pss, _private = parse_smaps_rollup(raw)
    except ValueError:
        return "bad", None
    return "ok", pss


def _proc_identity(pid: int, proc_root: str) -> Optional[Tuple[int, int, int]]:
    """(ppid, pgrp, starttime) from /proc/<pid>/stat ONLY — never cmdline/env."""
    raw = _bounded_read(os.path.join(proc_root, str(pid), "stat"), PROC_READ_MAX)
    if raw is None or len(raw) > PROC_READ_MAX:
        return None
    end = raw.rfind(b")")
    fields = raw[end + 2:].split() if end >= 0 else []
    if len(fields) < 20:
        return None
    try:
        return int(fields[1]), int(fields[2]), int(fields[19])   # ppid, pgrp, starttime
    except ValueError:
        return None


def process_rss_kib(pid: int, *, proc_root: str = "/proc") -> Optional[int]:
    """Resident size from /proc/<pid>/statm only (no other /proc file)."""
    raw = _bounded_read(os.path.join(proc_root, str(pid), "statm"), STATM_READ_MAX)
    if raw is None or len(raw) > STATM_READ_MAX:
        return None
    fields = raw.split()
    try:
        return int(fields[1]) * PAGE_SIZE // 1024
    except (IndexError, ValueError):
        return None


def _thread_ids(pid: int, proc_root: str) -> Tuple[str, List[int]]:
    """The KERNEL's own thread list for one verified pid.

    ("ok", tids) | ("exited", []) | ("task_unavailable", [])
    | ("task_truncated", []). The entries of `/proc/<pid>/task` are the
    canonical TIDs of THAT process only: no global /proc scan, and a
    non-numeric entry is never followed. A pid that is already gone is
    "exited" (a normal short-lived observation, never a failure); a LIVE
    process whose task directory cannot be read is "task_unavailable"
    (fail closed); more than TASK_CAP_MAX threads is "task_truncated".
    """
    task_dir = os.path.join(proc_root, str(pid), "task")
    try:
        entries = os.listdir(task_dir)
    except OSError:
        if _proc_identity(pid, proc_root) is None:
            return "exited", []            # gone: nothing to walk
        return "task_unavailable", []       # live but unreadable: fail closed
    tids: List[int] = []
    for name in entries:
        if len(name) > TID_NAME_MAX:
            continue                        # not a thread id
        try:
            tid = int(name)
        except ValueError:
            continue                        # not a thread id: never followed
        if tid <= 0:
            continue
        tids.append(tid)
        if len(tids) > TASK_CAP_MAX:
            return "task_truncated", []
    return "ok", sorted(set(tids))


def _thread_children(pid: int, proc_root: str) -> Tuple[str, List[int]]:
    """The children of EVERY thread of one verified pid, unioned.

    ("ok", kids) | ("exited", []) | ("unavailable", [])
    | ("task_unavailable", []) | ("task_truncated", []). A process forked by a
    NON-main thread still reports the PROCESS pid as its PPID in
    `/proc/<child>/stat`, so the caller re-verifies ownership against the
    process itself. A thread that exited while we read is skipped quietly
    (its task directory is simply gone); a LIVE process whose children file
    cannot be read is never an empty list — it is "unavailable".
    """
    status, tids = _thread_ids(pid, proc_root)
    if status != "ok":
        return status, []
    kids: List[int] = []
    for tid in tids:
        path = os.path.join(proc_root, str(pid), "task", str(tid), "children")
        raw = _bounded_read(path, CHILDREN_READ_MAX)
        if raw is None or len(raw) > CHILDREN_READ_MAX:
            tid_dir = os.path.join(proc_root, str(pid), "task", str(tid))
            if not os.path.isdir(tid_dir):
                continue                    # this THREAD exited: normal
            if _proc_identity(pid, proc_root) is None:
                return "exited", []        # the whole process is gone
            return "unavailable", []       # live, unreadable: fail closed
        for token in raw.split():
            try:
                kids.append(int(token))
            except ValueError:
                continue
    return "ok", sorted(set(kids))


def _owned_tree_pids(root_pid: int, proc_root: str,
                     pinned: Dict[int, Tuple[int, int, int]]
                     ) -> Tuple[List[int], Dict[int, Tuple[int, int, int]],
                                 object]:
    """Walk the OWNED tree from the root by verified PPID + (pid, starttime).

    A process is owned when its PPID equals its discoverer AND its starttime
    matches the pinned identity for that pid (a recycled pid never matches).
    PGID is deliberately NOT a requirement: the owned host runs in its own new
    session, and Qt/Rust/ASR descendants of it must still be counted. An
    unrelated process is never read, never counted and never signalled.

    The third element is the provenance status: False (the walk was complete,
    nothing is under-reported) or a short code — `owned_tree_truncated`
    (process cap), `task_tree_truncated` (thread cap), `children_unavailable`
    or `task_tree_unavailable` (a LIVE verified process whose thread/children
    data cannot be read). An exited process is NEVER a status: short-lived
    children are normal and must not turn a normal run into a HOLD.
    """
    root = _proc_identity(root_pid, proc_root)
    if root is None:
        return [], pinned, False
    known = pinned.get(root_pid)
    if known is not None and known[2] != root[2]:
        return [], pinned, False           # the root pid was REUSED: fail closed
    pinned[root_pid] = root                # the root is pinned, so its GROUP
    verified = {root_pid: root}           # can be signalled and revalidated
    queue = [root_pid]
    status = False
    while queue:
        parent = queue.pop(0)
        child_status, children = _thread_children(parent, proc_root)
        if child_status == "unavailable":
            status = "children_unavailable"     # live, unreadable: HOLD
        elif child_status == "task_unavailable":
            status = "task_tree_unavailable"    # live, no task dir: HOLD
        elif child_status == "task_truncated":
            status = "task_tree_truncated"      # thread cap: HOLD
        # "exited" and "ok" carry no status: an exited tree is normal.
        for child in children:
            if child in verified or len(verified) >= PROC_CAP_MAX:
                status = "owned_tree_truncated"
                continue
            identity = _proc_identity(child, proc_root)
            if identity is None or identity[0] != parent:
                continue                        # not our child: never read it
            known = pinned.get(child)
            if known is not None and known[2] != identity[2]:
                continue                        # PID reuse: a different process
            pinned[child] = identity
            verified[child] = identity
            queue.append(child)
    return sorted(verified), pinned, status


class OwnedTree:
    """The verified owned tree: sampling, ownership records, bounded cleanup.

    Records (pid -> identity) are pinned with starttime so cleanup can
    revalidate before signalling, and a session leader (pid == pgid) is
    signalled as a GROUP, never individually-by-guess.
    """

    def __init__(self, root_pid: int, *, proc_root: str = "/proc") -> None:
        self.root_pid = root_pid
        self.proc_root = proc_root
        self.pinned: Dict[int, Tuple[int, int, int]] = {}
        self.truncated = False

    def sample(self) -> Tuple[List[int], object]:
        """The verified owned pids right now, and the provenance status.

        The status is False (complete) or a short code from `_owned_tree_pids`
        (truncation or a live-but-unreadable tree); the first code seen is
        latched. A short-lived EXITED tree is not a status.
        """
        pids, self.pinned, status = _owned_tree_pids(
            self.root_pid, self.proc_root, self.pinned)
        self.truncated = self.truncated or status
        return pids, self.truncated

    def rss_kib(self) -> Tuple[int, int, bool]:
        """(summed RSS KiB, live processes, truncated). Summed RSS double-
        counts shared pages and INCLUDES cross-session owned descendants."""
        pids, truncated = self.sample()
        rss = sum(process_rss_kib(pid, proc_root=self.proc_root) or 0
                  for pid in pids)
        return rss, len(pids), truncated

    def _still_owned(self, pid: int) -> Optional[Tuple[int, int, int]]:
        """Revalidate a recorded pid by starttime before any signal."""
        identity = _proc_identity(pid, self.proc_root)
        if identity is None:
            return None
        known = self.pinned.get(pid)
        if known is None or known[2] != identity[2]:
            return None                         # reused or unknown: never signal
        return identity

    def pss_sample(self) -> Dict[str, object]:
        """ONE PSS sample of the verified owned tree at the caller's cadence.

        The pinned starttime is checked BEFORE and AFTER every memory read, so
        a value read from a pid that exited or was reused in between is never
        used. Only a FULLY complete read set sums (a partial total is never
        claimed as the tree's PSS): "unavailable" (permission, missing, a
        symlinked or non-regular file) stays explicit and never becomes 0.
        """
        pids, _ = self.sample()
        total = ok = unavailable = bad = skipped = 0
        complete = True
        for pid in pids:
            before = self._still_owned(pid)
            if before is None:
                skipped += 1                     # gone or reused: not a reading
                complete = False
                continue
            status, pss = process_pss_kib(pid, proc_root=self.proc_root)
            after = self._still_owned(pid)
            if after is None or after != before:
                skipped += 1                     # changed under us: never use it
                complete = False
                continue
            if status == "ok" and pss is not None:
                total += pss
                ok += 1
            elif status == "unavailable":
                unavailable += 1
                complete = False
            else:
                bad += 1
                complete = False
        return {"complete": complete and ok > 0, "pss_kib": total if complete else None,
                "ok": ok, "unavailable": unavailable, "bad": bad,
                "skipped": skipped, "verified": len(pids)}

    def _groups(self) -> List[int]:
        """Verified GROUP leaders: pid == pgid (identity[1]), revalidated.

        A process whose PPID merely equals its PGID is NOT a leader: its group
        is owned by someone else and must never be killpg'd by us.
        """
        groups = []
        for pid in sorted(self.pinned):
            identity = self._still_owned(pid)
            if identity is not None and identity[1] == pid:
                groups.append(pid)
        return groups

    def terminate(self, process: subprocess.Popen) -> None:
        """Bounded owned cleanup: TERM the verified groups, then KILL, then any
        remaining verified process individually. Only verified identities are
        ever signalled; unrelated processes are never touched.

        A final bounded sample is taken IMMEDIATELY before any signal so a
        cross-session survivor is known; a failed sample keeps the already
        pinned set and NEVER aborts the cleanup. The verified GROUP leaders are
        revalidated ONCE (pid == pgid) before the signal loop.
        """
        try:
            self.sample()                         # bounded final refresh
        except Exception:
            pass                                  # keep the known owned set
        groups = self._groups()                   # revalidated once
        for sig in (signal.SIGTERM, signal.SIGKILL):
            for group in groups:
                try:
                    os.killpg(group, sig)
                except OSError:
                    pass
            try:
                process.wait(timeout=TERM_GRACE_S)
            except subprocess.TimeoutExpired:
                continue
            break
        else:                                    # pragma: no cover - defensive
            try:
                process.kill()
            except OSError:
                pass
        for pid in sorted(self.pinned):
            if self._still_owned(pid) is None:
                continue
            try:
                os.kill(pid, signal.SIGKILL)
            except OSError:
                pass
        try:
            process.wait(timeout=REAP_WAIT_S)
        except subprocess.TimeoutExpired:        # pragma: no cover - defensive
            pass


def owned_descendants(root_pid: int, *, proc_root: str = "/proc",
                      max_processes: int = PROC_CAP_MAX) -> List[int]:
    """The verified owned pids in one pass (convenience, unpinned)."""
    pids, _, _ = _owned_tree_pids(root_pid, proc_root, {})
    return pids[:max_processes]


def metric_samples(root_pid: int, *, proc_root: str = "/proc"
                   ) -> Tuple[int, int, bool]:
    """ONE sample of the verified owned tree: (summed RSS KiB, live, truncated)."""
    tree = OwnedTree(root_pid, proc_root=proc_root)
    return tree.rss_kib()


def build_child_command(*, python: str, bridge: str, media: str,
                        metrics_fd: int) -> List[str]:
    """The FIXED shipped spike command; no arbitrary exec or script choice.

    `-B` keeps the run from leaving untracked `__pycache__` in the repo.
    """
    return [python, "-B", "-u", str(SPIKE_SCRIPT),
            "--python", python, "--bridge", bridge, "--media", media,
            "--smoke", METRICS_FLAG, str(metrics_fd)]


def generate_baseline_wav(path: str, seconds: float = GENERATED_WAV_S) -> None:
    """A generated 16 kHz mono s16 WAV: no asset, no model, no inference."""
    with open(path, "xb") as handle, wave.open(handle, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(SAMPLE_RATE)
        writer.writeframes(b"\x00\x01" * int(seconds * SAMPLE_RATE))


def run_measurement(build_command: Callable[[int], List[str]], *,
                    timeout_s: float = TIMEOUT_S,
                    proc_root: str = "/proc",
                    pss: bool = False) -> Dict[str, object]:
    """Spawn the owned child with the inherited metrics pipe, sample the
    verified owned tree inline (RSS <= 20 Hz, optional PSS <= 5 Hz), parse the
    bounded event stream and clean the whole owned tree up on EVERY exit path.

    `build_command(metrics_fd)` must build a FIXED command; the harness only
    appends the inherited pipe number. The child's own stdout/stderr go to
    DEVNULL (never echoed, never blocking). Missing milestones stay incomplete
    (never inferred); a timeout cleans the verified tree (groups and
    individuals) and is reported honestly, never as a timing. The walk's
    provenance is explicit in `sampling_complete`: a capped or live-but-
    unreadable tree HOLDS with its own code instead of a root-only number,
    and after a NORMAL root exit the pinned tree is re-checked so an owned
    cross-session survivor is cleaned instead of leaked.

    Optional PSS (`pss=True`) is a DIFFERENT, cheaper-fidelity number than
    summed RSS: it is read at <= 5 Hz from smaps_rollup only, so peak_rss_kib
    and peak_pss_kib are values at DIFFERENT instants over a changing tree.
    They are never summed, never subtracted and never quoted as a ratio.
    """
    if (isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float))
            or not math.isfinite(float(timeout_s))
            or not 0.0 < float(timeout_s) <= TIMEOUT_S_MAX):
        raise MeasureError("bad_timeout")
    try:
        read_fd, write_fd = os.pipe()
    except OSError as exc:
        raise MeasureError("pipe_failed") from exc
    os.set_blocking(read_fd, False)

    # Anything that fails BEFORE the spawn still closes both pipe ends.
    try:
        argv = build_command(write_fd)
    except Exception as exc:
        os.close(read_fd)
        os.close(write_fd)
        raise MeasureError("child_command_failed") from exc
    launched = time.monotonic()                      # BEFORE the spawn (bound)
    try:
        process = subprocess.Popen(
            argv, pass_fds=(write_fd,), close_fds=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as exc:
        os.close(read_fd)
        os.close(write_fd)
        raise MeasureError("child_spawn_failed") from exc

    # The root identity is pinned SYNCHRONOUSLY, immediately after the spawn and
    # BEFORE anything else: an unreaped child pid cannot be recycled, so the
    # pin is exact even if the child exits before the first loop sample.
    tree = OwnedTree(process.pid, proc_root=proc_root)
    try:
        tree.sample()
    except Exception:                                # pragma: no cover - defensive
        pass                                         # the loop re-pins anyway

    try:
        try:
            os.close(write_fd)                       # the parent holds no writer
            write_fd = -1
        except OSError:                              # pragma: no cover - defensive
            write_fd = -1
        parser = MetricsParser()
        watchdog = False
        parse_error: Optional[str] = None
        idle = 0
        deadline = launched + float(timeout_s)
        # Both cadences take their FIRST sample on the first loop iteration (the
        # initial state is a real sample), then respect their own interval.
        sampled_at = launched - SAMPLE_INTERVAL_S
        sampled_pss_at = launched - PSS_INTERVAL_S
        peak_rss, peak_procs, samples, truncated = 0, 0, 0, False
        peak_pss = 0
        pss_samples = pss_complete = pss_unavailable = pss_bad = pss_skipped = 0
        while True:
            now = time.monotonic()
            remaining = deadline - now
            if remaining <= 0:
                watchdog = True
                break
            if now - sampled_at >= SAMPLE_INTERVAL_S:     # <= 20 Hz, owned only
                sampled_at = now
                rss, live, _walk_status = tree.rss_kib()
                if live:
                    samples += 1
                    peak_rss = max(peak_rss, rss)
                    peak_procs = max(peak_procs, live)
            if pss and now - sampled_pss_at >= PSS_INTERVAL_S:   # <= 5 Hz
                sampled_pss_at = now
                outcome = tree.pss_sample()
                pss_samples += 1
                pss_complete += 1 if outcome["complete"] else 0
                pss_unavailable += int(outcome["unavailable"])
                pss_bad += int(outcome["bad"])
                pss_skipped += int(outcome["skipped"])
                if outcome["complete"] and outcome["pss_kib"] is not None:
                    peak_pss = max(peak_pss, int(outcome["pss_kib"]))
            waited_from = time.monotonic()
            try:
                ready, _, _ = select.select([read_fd], [], [],
                                            min(SAMPLE_INTERVAL_S, remaining))
            except OSError:                          # pragma: no cover - defensive
                break
            if not ready:
                if process.poll() is not None:
                    # The REAL elapsed wait, never a fixed cadence assumption:
                    # near the deadline the select may wait much less than one
                    # sample interval and the drain must not end early.
                    idle += max(0.0, time.monotonic() - waited_from)
                    if idle >= EXIT_DRAIN_S:
                        break
                continue
            try:
                chunk = os.read(read_fd, FRAME_BYTES_MAX)
            except BlockingIOError:
                continue
            except OSError:
                break
            if not chunk:
                break                                # EOF: the child closed it
            try:
                parser.feed_frame(chunk, time.monotonic())
            except MeasureError as error:
                parse_error = error.code
                break
    except BaseException:
        # Bounded owned cleanup on EVERY exit path (KeyboardInterrupt too),
        # and the original failure is never swallowed or replaced.
        tree.terminate(process)
        try:
            os.close(read_fd)
        except OSError:
            pass
        raise

    if watchdog or process.poll() is None:
        tree.terminate(process)
    try:
        process.wait(timeout=REAP_WAIT_S)
    except subprocess.TimeoutExpired:                # pragma: no cover - defensive
        tree.terminate(process)
    # The root exited NORMALLY: a verified pinned descendant that is still
    # alive (the owned host pattern: a new-session survivor) is now a leak.
    # Re-check the pinned records and clean the survivor through the same
    # bounded, revalidated cleanup. A descendant never observed before this
    # point is unpinned and unrecoverable - a documented limitation.
    survivors = [pid for pid in sorted(tree.pinned)
                 if tree._still_owned(pid) is not None]
    if survivors:
        tree.terminate(process)
    returncode = process.poll()
    if parse_error is None:
        try:
            parser.finish()                         # no truncated trailing line
        except MeasureError as error:
            parse_error = error.code
    try:
        os.close(read_fd)
    except OSError:                                  # pragma: no cover - defensive
        pass

    report: Dict[str, object] = {
        "hook": METRICS_FLAG.lstrip("-"),
        "watchdog_fired": watchdog,
        "child_returncode": returncode,
        "rss": {"peak_rss_kib": peak_rss, "peak_processes": peak_procs,
                "samples": samples},
        "tree_truncated": bool(tree.truncated),
        "tree_status": tree.truncated if tree.truncated else "complete",
        "sampling_complete": tree.truncated is False,
        "sample_rates_hz": {"rss": SAMPLE_HZ_MAX, "pss": PSS_HZ_MAX},
        "pss": {"requested": pss, "available": pss_complete > 0,
                "peak_pss_kib": peak_pss if pss_complete else None,
                "samples": pss_samples, "complete_samples": pss_complete,
                "unavailable_reads": pss_unavailable, "bad_reads": pss_bad,
                "skipped_reads": pss_skipped,
                "basis": "smaps_rollup Pss only, <= 5 Hz, verified owned pids; "
                         "a different instant from peak_rss and never summed, "
                         "subtracted or quoted as a ratio with it"},
        "rss_basis": "summed RSS of the verified owned tree at <= 20 Hz; "
                     "shared pages are double-counted, so it is NOT PSS and "
                     "NOT comparable to peak_pss across different instants",
        "launch_to_event_receipt_ms": {
            name: round((parser.receipt[name] - launched) * 1000.0, 3)
            for name in METRICS_EVENTS if name in parser.receipt},
        "child_main_to_event_ms": {
            name: round(parser.elapsed[name], 3)
            for name in METRICS_EVENTS if name in parser.elapsed},
    }
    if parse_error is not None:
        report.update(ok=False, error=parse_error)
    elif samples == 0:
        report.update(ok=False, error="rss_samples_missing",
                      milestones_complete=False)
    else:
        missing = parser.missing()
        report["milestones_complete"] = not missing
        if missing:
            report.update(ok=False, error="incomplete_milestones",
                          missing=list(missing))
        elif tree.truncated:
            # Explicit provenance: a capped walk or a live-but-unreadable tree
            # is reported with its OWN code, never a silent root-only number.
            report.update(ok=False, error=tree.truncated)
        elif returncode != 0:
            report.update(ok=False, error="child_exit_nonzero")
        else:
            # A child claim larger than its own parent-side receipt is a unit
            # or clock lie, never a slow startup.
            for name, child_ms in parser.elapsed.items():
                parent_ms = (parser.receipt[name] - launched) * 1000.0
                if child_ms > parent_ms + CLOCK_EPSILON_MS:
                    report.update(ok=False, error="metrics_elapsed_exceeds_parent")
                    break
            else:
                report["ok"] = True
    return report


def _existing_file(path: object) -> bool:
    """True when `path` is NOT an existing regular file (a symlinked
    interpreter is fine). No private-path discovery is ever performed."""
    if not isinstance(path, str) or not path or len(path) > 1024:
        return True
    try:
        return not Path(path).is_file()
    except OSError:
        return True


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tihulu-measure-shell",
        description="Bounded startup/memory companion for the SHIPPED Qt "
                    "spike; public numbers only, no inference.")
    parser.add_argument("--python", required=True, help="explicit local python")
    parser.add_argument("--bridge", required=True,
                        help="existing playback bridge executable")
    parser.add_argument("--media", default=None,
                        help="existing WAV; a generated one is used otherwise")
    parser.add_argument("--output", required=True,
                        help="report artifact path, must NOT exist")
    parser.add_argument("--timeout-s", type=float, default=TIMEOUT_S,
                        dest="timeout_s",
                        help=f"parent watchdog ceiling in seconds "
                             f"(default {TIMEOUT_S}, max {TIMEOUT_S_MAX}); the "
                             f"spike keeps its own {CHILD_BASELINE_S} s smoke "
                             f"window")
    parser.add_argument("--pss", action="store_true", dest="pss",
                        help="optionally sample PSS from smaps_rollup "
                             "(<= 5 Hz); unavailable stays explicit and never "
                             "invalidates the RSS baseline")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if _existing_file(args.python):
        return _fail("bad_python")
    if _existing_file(args.bridge):
        return _fail("bad_bridge")
    timeout_s = float(args.timeout_s)
    if not math.isfinite(timeout_s) or not 0.0 < timeout_s <= TIMEOUT_S_MAX:
        return _fail("bad_timeout")
    if args.media is not None and _existing_file(args.media):
        return _fail("bad_media")
    # The exclusive descriptor is kept for the WHOLE measurement: one report
    # is written through it and then it is closed. A failed run keeps its
    # partial artifact as evidence and is never deleted.
    try:
        handle = open(args.output, "xb")            # exclusive: never overwrite
    except FileExistsError:
        return _fail("output_exists")
    except OSError:
        return _fail("bad_output")
    workdir: Optional[tempfile.TemporaryDirectory] = None
    try:
        media = args.media
        if media is None:
            workdir = tempfile.TemporaryDirectory(
                prefix="tihulu-measure-shell-")
            media = os.path.join(workdir.name, "generated.wav")
            try:
                generate_baseline_wav(media)
            except OSError:
                return _fail("wav_generate_failed")
        try:
            report = run_measurement(lambda fd: build_child_command(
                python=args.python, bridge=args.bridge, media=media,
                metrics_fd=fd), timeout_s=timeout_s, pss=args.pss)
        except MeasureError as error:
            return _fail(error.code)
        payload = json.dumps(report, separators=(",", ":"), allow_nan=False)
        try:
            handle.write(payload.encode("utf-8") + b"\n")
            handle.close()
        except OSError:
            return _fail("report_write_failed")     # the partial is kept
        print(payload)
        return 0 if report.get("ok") else 5
    finally:
        if not handle.closed:
            try:
                handle.close()
            except OSError:
                pass
        if workdir is not None:
            workdir.cleanup()                       # only our own, exact, file


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())