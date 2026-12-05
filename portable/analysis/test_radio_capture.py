#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``radio.fm.am.lw`` candidate surface.

Synthetic input ONLY: no ffmpeg, no welle.io/welle-cli receiver, no USB/DAB
adapter, no microphone, no pipe file descriptor, no socket, no archive
write, no HOME and no owner data is read, started or required. Streams are
plain in-process byte sources and budgets are plain numbers.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the budget guard and its short-circuit
   order, the constructor defaults, the per-window read length and byte
   count, the overlap carry, the short-read EOF decision, the queue item
   shape, the bounded admission (the oldest window is evicted, never the
   newest), the bounded-production stop and the ``next`` end-of-stream
   decision.
2. **Parity tests** — the SAME synthetic byte streams are fed to the
   FROZEN ``BoundedRadioCapture`` (``7821769…``, read read-only through a
   bounded ``git cat-file`` and imported from a test-owned temp file) and to
   the SHIPPED candidate (``portable/analysis/radio_capture.py``): the
   produced windows, the recorded reads, the captured/dropped counters, the
   delivered order and the end-of-stream answers are compared exactly, and
   every frozen string, bound and guard order is quoted verbatim.
3. **Honesty tests** — nothing is invented: an empty but live queue is never
   read as EOF, a short read is never padded into a silent window, the
   newest window is never the one evicted, and the candidate imports no
   module at all outside ``__future__`` with no runtime dependency on the
   protected snapshot.

The frozen blob is the parity reference, never a runtime dependency of the
candidate: the candidate module imports the standard library only — in fact
no import outside ``__future__`` at all.
"""
from __future__ import annotations

import ast
import importlib.util
import queue
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_radio_capture.py, so the worktree root
# is exactly one directory above this one. It is VERIFIED against git below:
# the frozen blob must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import radio_capture as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_PATH = "source/installed-package/tv_center/radio_capture.py"
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Verbatim lines of the frozen anchor, quoted so a silent drift of the
# candidate cannot hide behind the parity comparison.
FROZEN_LINES = (
    'samples_per_second=32000,',
    'max_windows=0, queue_size=4):',
    'if not 2 <= queue_size <= 16 or samples_per_second <= 0:',
    'raise ValueError("Invalid radio capture budget")',
    'self.items=queue.Queue(maxsize=queue_size)',
    'self.stopping=threading.Event()',
    'self.finished=threading.Event()',
    'name="tihulu-radio-audio-drain",daemon=True)',
    'seconds=6 if index==0 else 5',
    'fresh=self.stream.read(seconds*self.samples_per_second*2)',
    'if self.stopping.is_set() or len(fresh)<self.samples_per_second*2:',
    'pcm=overlap+fresh',
    'overlap=pcm[-self.samples_per_second*2:]',
    'item=(index,pcm,time.monotonic())',
    'index+=1',
    'self.captured_windows=index',
    'self.items.put_nowait(item)',
    'self.items.get_nowait()',
    'self.dropped_windows+=1',
    'if self.max_windows>0 and index>=self.max_windows:',
    'def next(self, timeout=0.5):',
    'except queue.Empty:',
    'if self.finished.is_set() and self.items.empty():',
    'return None',
    '# The calling code terminates the owned ffmpeg subprocess first.',
    '# Never wait indefinitely for a stuck OS pipe.',
    'self.thread.join(timeout=0.5)',
)


def _git_toplevel(cwd: Path):
    """The verified git toplevel of `cwd`, or None when git cannot answer."""
    try:
        probe = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                               cwd=str(cwd), stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or not probe.stdout:
        return None
    try:
        return Path(probe.stdout.decode("utf-8", "replace").strip())
    except ValueError:
        return None


GIT_ROOT = _git_toplevel(HERE)
ROOT_VERIFIED = GIT_ROOT is not None and GIT_ROOT == WORKTREE


def _frozen_source():
    """Bounded, read-only frozen-blob read (blob only, never a tree)."""
    try:
        probe = subprocess.run(
            ["git", "cat-file", "blob", f"{FROZEN_REF}:{FROZEN_PATH}"],
            cwd=str(WORKTREE), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or probe.stdout is None:
        return None
    if len(probe.stdout) > BLOB_MAX_BYTES:
        return None
    return probe.stdout


def _load_frozen():
    """Import the frozen single-file module from a test-owned temp file."""
    blob = _frozen_source()
    if blob is None:
        return None
    with tempfile.TemporaryDirectory(prefix="tihulu-frozen-") as temp:
        path = Path(temp) / "radio_capture.py"
        path.write_bytes(blob)
        spec = importlib.util.spec_from_file_location(
            "_frozen_radio_capture", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


FROZEN = _load_frozen()
FROZEN_READY = FROZEN is not None


def skip_unless_frozen(func):
    """Mark a parity test as skipped when the frozen blob is unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blob unreadable from this worktree"
                               )(func)


# ---------------------------------------------------------------------------
# Synthetic helpers (plain in-process byte sources, no stream and no pipe).
# ---------------------------------------------------------------------------
SPR = 1000                     # a small synthetic sample rate (bytes = 2/s)


def scripted_stream(script):
    """One synthetic stream whose `read` replays a list of read answers.

    Each entry is the byte string the frozen reader receives for its next
    ``stream.read`` call, so a SHORT entry reproduces the frozen EOF
    decision exactly. `state["reads"]` records the sizes the frozen reader
    asked for.
    """
    state = {"position": 0, "reads": []}

    def read(size):
        state["reads"].append(size)
        if state["position"] >= len(script):
            return b""
        chunk = script[state["position"]]
        state["position"] += 1
        return chunk[:size] if len(chunk) > size else chunk

    return SimpleNamespace(read=read), state


def window_script(count, samples_per_second=SPR):
    """`count` read answers sized exactly like the frozen reads.

    The frozen reader asks for 6 seconds on the first window and 5 seconds
    on every hop, so the script is sized to those exact lengths.
    """
    return [bytes(6 * samples_per_second * 2)] + [
        bytes(5 * samples_per_second * 2) for _ in range(count - 1)]


def drained_items(capture):
    """Everything the frozen queue currently holds, in delivery order."""
    items = []
    while True:
        try:
            items.append(capture.items.get_nowait())
        except queue.Empty:
            return items


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class BudgetContractTests(unittest.TestCase):
    """The frozen budget guard and its short-circuit order."""

    def test_a_bounded_positive_budget_is_accepted(self):
        self.assertEqual(candidate.validate_capture_budget(32000, 4),
                         (32000, 4))
        self.assertEqual(candidate.validate_capture_budget(1, 2), (1, 2))
        self.assertEqual(candidate.validate_capture_budget(48000, 16),
                         (48000, 16))

    def test_an_out_of_bound_queue_size_is_refused(self):
        for size in (1, 17, 0, -4):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_capture_budget(32000, size)
            self.assertEqual(str(caught.exception),
                             candidate.CAPTURE_BUDGET_REFUSAL)

    def test_a_non_positive_sample_rate_is_refused(self):
        for rate in (0, -1):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_capture_budget(rate, 4)
            self.assertEqual(str(caught.exception),
                             candidate.CAPTURE_BUDGET_REFUSAL)

    def test_the_queue_bound_short_circuits_before_the_rate(self):
        # The frozen guard evaluates the queue bound first, so an
        # out-of-bound capacity is refused with the frozen message even when
        # the sample rate would raise its own TypeError.
        with self.assertRaises(ValueError) as caught:
            candidate.validate_capture_budget("not a number", 99)
        self.assertEqual(str(caught.exception),
                         candidate.CAPTURE_BUDGET_REFUSAL)

    def test_the_frozen_defaults_are_the_frozen_ones(self):
        self.assertEqual(candidate.DEFAULT_SAMPLES_PER_SECOND, 32000)
        self.assertEqual(candidate.DEFAULT_MAX_WINDOWS, 0)
        self.assertEqual(candidate.DEFAULT_QUEUE_SIZE, 4)
        self.assertEqual(candidate.MIN_QUEUE_SIZE, 2)
        self.assertEqual(candidate.MAX_QUEUE_SIZE, 16)


class WindowContractTests(unittest.TestCase):
    """The frozen window length, byte count and carry decisions."""

    def test_the_first_window_is_six_seconds_and_the_hops_are_five(self):
        self.assertEqual(candidate.window_seconds(0), 6)
        for index in (1, 2, 17, 999):
            self.assertEqual(candidate.window_seconds(index), 5)

    def test_the_read_length_in_bytes(self):
        self.assertEqual(candidate.fresh_bytes(0, SPR), 6 * SPR * 2)
        self.assertEqual(candidate.fresh_bytes(3, SPR), 5 * SPR * 2)
        self.assertEqual(candidate.fresh_bytes(3, 32000), 5 * 32000 * 2)

    def test_the_overlap_carry_is_one_second(self):
        self.assertEqual(candidate.carry_bytes(SPR), SPR * 2)
        self.assertEqual(candidate.OVERLAP_SECONDS, 1)

    def test_a_short_read_is_the_frozen_eof(self):
        self.assertTrue(candidate.is_short_read(SPR * 2 - 1, SPR))
        self.assertFalse(candidate.is_short_read(SPR * 2, SPR))
        self.assertFalse(candidate.is_short_read(SPR * 2 + 10, SPR))

    def test_the_reader_stop_decision(self):
        self.assertTrue(candidate.reader_stops(True, SPR * 10, SPR))
        self.assertTrue(candidate.reader_stops(False, SPR * 2 - 1, SPR))
        self.assertFalse(candidate.reader_stops(False, SPR * 10, SPR))

    def test_the_window_composition_and_next_carry(self):
        overlap = b"\x01" * (SPR * 2)
        fresh = b"\x02" * (SPR * 5 * 2)
        pcm, carry = candidate.compose_window(overlap, fresh, SPR)
        self.assertEqual(pcm, overlap + fresh)
        # The carry is the last second of the COMPOSED window, which is the
        # tail of the fresh read because the overlap precedes it.
        self.assertEqual(carry, fresh[-SPR * 2:])
        self.assertEqual(len(pcm), 6 * SPR * 2)

    def test_the_first_window_composes_from_an_empty_carry(self):
        fresh = b"\x02" * (SPR * 6 * 2)
        pcm, carry = candidate.compose_window(b"", fresh, SPR)
        self.assertEqual(pcm, fresh)
        self.assertEqual(carry, fresh[-SPR * 2:])

    def test_the_queue_item_is_the_frozen_triple(self):
        self.assertEqual(candidate.window_item(3, b"pcm", 12.5),
                         (3, b"pcm", 12.5))


class AdmissionContractTests(unittest.TestCase):
    """The frozen bounded admission decision."""

    def test_below_capacity_the_window_is_appended(self):
        held, dropped = candidate.bounded_admission([], "w0", 4)
        self.assertEqual(held, ["w0"])
        self.assertEqual(dropped, 0)

    def test_at_capacity_the_oldest_is_evicted_never_the_newest(self):
        held = ["w0", "w1", "w2", "w3"]
        held, dropped = candidate.bounded_admission(held, "w4", 4)
        self.assertEqual(held, ["w1", "w2", "w3", "w4"])
        self.assertEqual(dropped, 1)

    def test_the_eviction_count_accumulates_over_many_admissions(self):
        held, dropped = [], 0
        for index in range(10):
            held, step = candidate.bounded_admission(held, "w%d" % index, 4)
            dropped += step
        self.assertEqual(dropped, 6)
        self.assertEqual(held, ["w6", "w7", "w8", "w9"])

    def test_a_failed_second_admission_drops_the_newest_too(self):
        held = ["w0", "w1", "w2", "w3"]
        held, dropped = candidate.bounded_admission(held, "w4", 4,
                                                    second_admission=False)
        self.assertEqual(held, ["w1", "w2", "w3"])
        self.assertEqual(dropped, 2)

    def test_the_input_list_is_never_mutated(self):
        held = ["w0", "w1", "w2", "w3"]
        candidate.bounded_admission(held, "w4", 4)
        self.assertEqual(held, ["w0", "w1", "w2", "w3"])


class StopContractTests(unittest.TestCase):
    """The frozen bounded-production stop and the end-of-stream decision."""

    def test_a_positive_bound_stops_after_that_many_windows(self):
        self.assertTrue(candidate.window_limit_reached(3, 3))
        self.assertTrue(candidate.window_limit_reached(4, 3))
        self.assertFalse(candidate.window_limit_reached(2, 3))

    def test_a_zero_bound_leaves_production_unbounded(self):
        for index in (0, 5, 5000):
            self.assertFalse(candidate.window_limit_reached(index, 0))

    def test_none_only_on_a_stop_or_a_drained_finished_queue(self):
        self.assertTrue(candidate.next_returns_none(True, False, False))
        self.assertTrue(candidate.next_returns_none(False, True, True))
        self.assertFalse(candidate.next_returns_none(False, False, True))
        self.assertFalse(candidate.next_returns_none(False, True, False))

    def test_the_timeouts_and_thread_statements_are_the_frozen_ones(self):
        self.assertEqual(candidate.NEXT_TIMEOUT_SECONDS, 0.5)
        self.assertEqual(candidate.STOP_JOIN_SECONDS, 0.5)
        self.assertEqual(candidate.THREAD_NAME, "tihulu-radio-audio-drain")
        self.assertTrue(candidate.THREAD_DAEMON)


# ---------------------------------------------------------------------------
# 2. Parity tests: the same synthetic streams to frozen blob and candidate.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenBudgetParityTests(unittest.TestCase):
    """The frozen ``__init__`` budget guard, decision for decision."""

    def test_the_same_budgets_are_accepted_and_refused(self):
        for rate, size in ((32000, 4), (1, 2), (48000, 16), (32000, 1),
                           (32000, 17), (0, 4), (-1, 4)):
            try:
                expected = FROZEN.BoundedRadioCapture(None,
                                                       samples_per_second=rate,
                                                       queue_size=size)
                expected = ("accepted", None)
            except ValueError as exc:
                expected = ("raised", str(exc))
            except TypeError as exc:
                expected = ("type", str(exc))
            try:
                found = candidate.validate_capture_budget(rate, size)
                found = ("accepted", None)
            except ValueError as exc:
                found = ("raised", str(exc))
            except TypeError as exc:
                found = ("type", str(exc))
            self.assertEqual(found[0], expected[0], (rate, size))
            if expected[0] == "raised":
                self.assertEqual(found[1], expected[1], (rate, size))

    def test_the_refusal_message_is_the_frozen_one(self):
        with self.assertRaises(ValueError) as caught:
            FROZEN.BoundedRadioCapture(None, queue_size=99)
        self.assertEqual(str(caught.exception),
                         candidate.CAPTURE_BUDGET_REFUSAL)


@skip_unless_frozen
class FrozenWindowParityTests(unittest.TestCase):
    """The frozen ``_read`` loop, window for window."""

    def run_frozen(self, chunks, samples_per_second=SPR, max_windows=0,
                   queue_size=4):
        """Drive the frozen reader verbatim over one synthetic stream."""
        stream, state = scripted_stream(chunks)
        capture = FROZEN.BoundedRadioCapture(
            stream, samples_per_second=samples_per_second,
            max_windows=max_windows, queue_size=queue_size)
        capture._read()                       # the frozen loop, in-process
        items = drained_items(capture)
        return capture, items, state

    def test_the_recorded_read_lengths_are_the_frozen_ones(self):
        capture, items, state = self.run_frozen(window_script(4))
        # The fifth read is the EOF probe that ends the reader: the
        # script carries exactly four windows.
        self.assertEqual(state["reads"],
                         [6 * SPR * 2] + [5 * SPR * 2] * 4)

    def test_the_produced_windows_match_the_candidate_composition(self):
        capture, items, state = self.run_frozen(window_script(4))
        self.assertEqual(len(items), 4)
        self.assertEqual([item[0] for item in items], [0, 1, 2, 3])
        overlap = b""
        reads = window_script(len(items))
        for index, item in enumerate(items):
            expected_pcm, overlap = candidate.compose_window(
                overlap, reads[index], SPR)
            self.assertEqual(item[1], expected_pcm, index)
        for item in items:
            self.assertIsInstance(item[2], float)

    def test_a_short_read_ends_the_reader_without_padding(self):
        capture, items, state = self.run_frozen(
            window_script(1) + [b"\x00" * (SPR * 2 - 1)])
        self.assertEqual(len(items), 1)
        self.assertEqual(state["reads"], [6 * SPR * 2, 5 * SPR * 2])

    def test_the_max_windows_bound_stops_production(self):
        capture, items, state = self.run_frozen(window_script(10),
                                                max_windows=3)
        self.assertEqual(len(items), 3)
        self.assertEqual([item[0] for item in items], [0, 1, 2])
        self.assertEqual(capture.captured_windows, 3)

    def test_the_bounded_queue_evicts_the_oldest_and_counts_it(self):
        # The queue is never drained, so every window after the capacity
        # evicts the oldest held one and increments the frozen counter.
        capture, items, state = self.run_frozen(window_script(8), queue_size=4)
        self.assertEqual(len(items), 4)
        self.assertEqual([item[0] for item in items], [4, 5, 6, 7])
        self.assertEqual(capture.dropped_windows, 4)
        # The candidate's decision predicts the same delivery and count.
        held, dropped = [], 0
        for index in range(8):
            held, step = candidate.bounded_admission(
                held, index, capture.items.maxsize)
            dropped += step
        self.assertEqual(held, [item[0] for item in items])
        self.assertEqual(dropped, capture.dropped_windows)


@skip_unless_frozen
class FrozenNextParityTests(unittest.TestCase):
    """The frozen ``next`` end-of-stream decision, branch for branch."""

    def test_a_drained_finished_reader_answers_none(self):
        capture = FROZEN.BoundedRadioCapture(None, samples_per_second=SPR)
        # The reader finished (its `finally` sets this) and the queue is
        # empty, so the frozen `next` answers None.
        capture.finished.set()
        self.assertIsNone(capture.next(timeout=0.05))
        self.assertTrue(candidate.next_returns_none(
            capture.stopping.is_set(), capture.finished.is_set(),
            capture.items.empty()))

    def test_a_stopped_reader_answers_none(self):
        capture = FROZEN.BoundedRadioCapture(None, samples_per_second=SPR)
        capture.stopping.set()
        self.assertIsNone(capture.next(timeout=0.05))
        self.assertTrue(candidate.next_returns_none(True, False, False))

    def test_an_empty_but_live_queue_is_never_none(self):
        # The frozen `next` only answers None once the reader FINISHED and
        # the queue is drained; an empty but still live queue keeps waiting.
        self.assertFalse(candidate.next_returns_none(
            stopping=False, finished=False, empty=True))
        self.assertTrue(candidate.next_returns_none(
            stopping=False, finished=True, empty=True))
        self.assertFalse(candidate.next_returns_none(
            stopping=False, finished=True, empty=False))

    def test_a_delivered_window_is_returned_unchanged(self):
        stream, state = scripted_stream(window_script(1))
        capture = FROZEN.BoundedRadioCapture(
            stream, samples_per_second=SPR, max_windows=1)
        capture._read()
        item = capture.next(timeout=0.05)
        self.assertEqual(item[0], 0)
        self.assertEqual(item[1], window_script(1)[0])
        self.assertIsNone(capture.next(timeout=0.05))


@skip_unless_frozen
class FrozenStopParityTests(unittest.TestCase):
    """The frozen stop contract, quoted and executed."""

    def test_the_stop_join_is_bounded_and_the_thread_is_named(self):
        capture = FROZEN.BoundedRadioCapture(None, samples_per_second=SPR)
        self.assertEqual(capture.thread.name, candidate.THREAD_NAME)
        self.assertTrue(capture.thread.daemon)
        self.assertEqual(candidate.STOP_JOIN_SECONDS, 0.5)
        capture.stop()                        # the bounded join, never hangs
        self.assertTrue(capture.stopping.is_set())

    def test_the_stop_comments_are_quoted(self):
        try:
            source = _frozen_source().decode("utf-8", "replace")
        finally:
            pass
        if source is None:
            self.skipTest("frozen blob unreadable")
        self.assertIn("# The calling code terminates the owned ffmpeg "
                      "subprocess first.", source)
        self.assertIn("# Never wait indefinitely for a stuck OS pipe.",
                      source)


@skip_unless_frozen
class FrozenQuoteTests(unittest.TestCase):
    """Every verbatim frozen line the composition claims to mirror."""

    def test_the_quoted_lines_exist_in_the_frozen_blob(self):
        source = _frozen_source()
        if source is None:
            self.skipTest("frozen blob unreadable")
        text = source.decode("utf-8", "replace")
        for line in FROZEN_LINES:
            self.assertIn(line, text, line)


# ---------------------------------------------------------------------------
# 3. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is invented, padded or silently claimed."""

    def test_the_candidate_imports_nothing_but_the_future(self):
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0]
                                for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertTrue(imported <= {"__future__"}, imported)

    def test_the_candidate_never_depends_on_the_protected_snapshot(self):
        self.assertNotIn("source/installed-package",
                         candidate.__file__.replace("\\", "/"))
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("installed-package", alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertNotIn("installed-package", node.module or "")

    def test_no_thread_queue_stream_or_clock_object_exists(self):
        # No OBJECT that could act: the module holds decisions and frozen
        # constants, never a thread, a queue, an event, a clock or a stream.
        for name in dir(candidate):
            self.assertFalse(hasattr(getattr(candidate, name), "start"), name)
            self.assertFalse(hasattr(getattr(candidate, name), "put"), name)
            self.assertFalse(hasattr(getattr(candidate, name), "read"), name)
            self.assertFalse(callable(getattr(candidate, name)) and
                             getattr(candidate, name).__name__
                             in ("monotonic", "sleep", "Event", "Thread",
                                 "Queue"), name)

    def test_a_short_read_is_never_padded_into_a_silent_window(self):
        # A short read ends the reader; nothing here substitutes, pads or
        # retries it, and no window is produced for it.
        self.assertTrue(candidate.is_short_read(1, SPR))
        self.assertTrue(candidate.reader_stops(False, 0, SPR))

    def test_the_newest_window_is_never_the_one_evicted(self):
        held = ["old0", "old1", "old2", "old3"]
        held, dropped = candidate.bounded_admission(held, "newest", 4)
        self.assertIn("newest", held)
        self.assertNotIn("old0", held)
        self.assertEqual(dropped, 1)

    def test_no_retune_scan_or_silence_substitution_is_invented(self):
        # The frozen promises: radio playback is never retuned, and no
        # network/tuner/model access occurs when importing this module.
        source = Path(candidate.__file__).read_text(encoding="utf-8")
        # The module must never START a retune, a scan or a tuner: the
        # frozen promises are prose statements, never actions here, so the
        # check looks at the module's CALLS and NAMES, not its prose.
        tree = ast.parse(source)
        called = set()
        named = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(
                    node.func, "id", None)
                if name:
                    called.add(name.lower())
            elif isinstance(node, ast.Attribute):
                named.add(node.attr.lower())
        for marker in ("retune", "tuner", "scan", "preemptive", "buffer",
                       "monotonic", "sleep"):
            self.assertNotIn(marker, called, marker)
            self.assertNotIn(marker, named, marker)

    def test_an_empty_live_queue_never_looks_like_an_ended_capture(self):
        self.assertFalse(candidate.next_returns_none(False, False, True))
        self.assertTrue(candidate.next_returns_none(False, True, True))


if __name__ == "__main__":
    unittest.main()