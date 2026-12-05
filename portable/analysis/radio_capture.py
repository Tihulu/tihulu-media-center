#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline bounded radio audio-drain capture contracts (candidate for the
frozen ``radio.fm.am.lw`` row: the bounded reader that keeps a slow ASR/
translation step from backpressuring the receiver's own playback client).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's analogue-radio speech capture. The registry row carries the label
DOC_ONLY, but the anchor is a REAL implementation, so its pure decision
contracts are ported here, decision for decision, bound for bound, guard
order for guard order and string for string, on caller-supplied SYNTHETIC
input only:

* ``source/installed-package/tv_center/radio_capture.py`` (frozen ref
  ``7821769eb7aed576dd426ec18ffce3696d93a00d``, blob
  ``3721df419a15a9a2aeb856b05d46b7634aa665d4``, registry anchor line 16 —
  which is the ``class BoundedRadioCapture:`` line of a working bounded
  reader, not a documentation marker) — the bounded, receive-only audio
  window drain behind the radio AI worker:
  * the ``__init__`` budget guard (lines 19–20) — the queue-size bound, the
    positive-sample-rate guard, their short-circuit order and the frozen
    ``ValueError`` refusal message, ported verbatim as
    ``validate_capture_budget``;
  * the frozen constructor defaults (lines 17–18: ``samples_per_second``
    32000, ``max_windows`` 0, ``queue_size`` 4), ported as
    ``DEFAULT_SAMPLES_PER_SECOND``/``DEFAULT_MAX_WINDOWS``/
    ``DEFAULT_QUEUE_SIZE``;
  * the per-window read length decision (line 41: ``seconds=6 if index==0
    else 5``) — the first window is 6 seconds and every following hop is 5
    seconds, ported as ``window_seconds``, with ``FIRST_WINDOW_SECONDS``
    and ``HOP_SECONDS`` as the named bounds and ``fresh_bytes`` as the
    16-bit byte count of one read (line 42);
  * the reader stop decision (line 43: a stopped capture, or a read shorter
    than one second of 16-bit audio, ends the reader) — ported as
    ``reader_stops`` with the EOF threshold as ``is_short_read``;
  * the overlap carry (lines 45–46) — every window is composed from the one
    second of audio the previous window ended with, ported verbatim as
    ``compose_window``/``carry_bytes`` (the consumer confirms the hop with
    ``"window_hop_seconds":5`` and
    ``"audio_overlap_seconds":1 if capture_index else 0``;
    ``tv_center/radio_ai.py``, blob
    ``3a66a85401f1c5db08cd9fc83387c9aaf1664085``, lines 800–801);
  * the queue item shape (line 47: ``(index, pcm, time.monotonic())``) —
    the absolute hop, the composed PCM and the capture stamp, ported as
    ``window_item``;
  * the bounded admission decision (lines 50–61) — a window below the
    capacity is admitted as the newest entry, at capacity the OLDEST held
    window is evicted (never the newest), every eviction is counted, and a
    failed second admission counts a second loss, ported as
    ``bounded_admission`` (the explicit drop reporting the frozen module
    docstring promises reaches the runtime JSON as
    ``"ai_audio_windows_dropped":capture.dropped_windows``;
    ``radio_ai.py`` lines 608 and 791);
  * the bounded-production stop (line 62: ``max_windows>0 and
    index>=max_windows`` — at most ``max_windows`` windows, unbounded when
    the bound is 0), ported as ``window_limit_reached``;
  * the ``next`` end-of-stream decision (lines 72–78) — ``None`` exactly
    when the capture is stopped, or when the reader has finished AND the
    queue is drained, so an empty but still live queue is NEVER interpreted
    as silence or EOF, ported as ``next_returns_none``;
  * the bounded stop (line 85: ``self.thread.join(timeout=0.5)``) and the
    frozen ``next`` timeout default (line 67: ``timeout=0.5``), ported as
    ``STOP_JOIN_SECONDS`` and ``NEXT_TIMEOUT_SECONDS``. The frozen stop
    comments are quoted verbatim because they are the stop contract:
    ``The calling code terminates the owned ffmpeg subprocess first`` and
    ``Never wait indefinitely for a stuck OS pipe`` (lines 82–83);
  * the frozen capability statements — the reader thread's name
    ``"tihulu-radio-audio-drain"`` and its daemon flag (lines 29–30), the
    docstring promises that ``radio playback is never retuned`` (lines 5–6)
    and that ``No network/tuner/model access occurs when importing this
    module`` (line 7), ported as ``THREAD_NAME``/``THREAD_DAEMON`` and
    quoted in this docstring.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported decision is an exact
  transcription of the frozen anchor: identical bounds, identical guard
  order, identical refusal string, identical result shape. The offline suite
  proves it by running the frozen ``BoundedRadioCapture`` on the SAME
  synthetic byte streams and comparing the produced windows, the recorded
  reads, the captured/dropped counters, the delivered order and the
  end-of-stream answers exactly, and by quoting every frozen string, bound
  and guard order from the blob's own source text.
* **Synthetic input only.** No ffmpeg, no welle.io/welle-cli receiver, no
  USB/DAB adapter, no microphone, no pipe file descriptor, no socket, no
  archive write, no HOME and no owner data is read, started or required:
  streams are plain in-process byte sources and budgets are plain numbers.
* **The reader, process and device halves stay in the live worker.** The
  reader ``threading.Thread`` and its daemon flag, the ``queue.Queue`` with
  its ``Full``/``Empty`` exceptions, the ``threading.Event`` stop/finish
  flags, the ``stream.read`` call on the PRIVATE ffmpeg HTTP client and the
  ``time.monotonic`` stamp are the quoted mechanism: this surface decides
  the budget, the window lengths, the overlap carry, the eviction, the
  production bound and the end-of-stream branch, and never starts a thread,
  drains a pipe, evicts a real queue item or reads a clock. The parity suite
  drives the frozen machine verbatim on synthetic streams instead of
  re-implementing it.
* **Nothing is invented.** The 2–16 queue bound, the 32000/0/4 defaults,
  the 6-second first window and 5-second hop, the one-second overlap carry,
  the two-bytes-per-sample reads, the 0.5-second next/stop timeouts, the
  thread name and the refusal string are the frozen constants. No tuner
  retune, no background scan, no preemptive buffering, no silence
  substitution, no fabricated window and no invented capture budget is added
  here, exactly like the frozen anchor.
* **Standard library only** — in fact no import outside ``__future__`` at
  all — and no import of the protected snapshot at runtime: the frozen blob
  is a TEST reference, never a runtime dependency.

This is an offline contract surface. It is NOT the live radio capture
reader, NOT a reception, decoder or tuning claim and NOT an ASR result: the
actual ffmpeg pipe, the receiver process and the archived library contents
remain separate owner-authorized acceptance gates. Captured audio stays
private and local, and radio playback is never retuned by this surface,
exactly as the frozen anchor requires.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Frozen constants (radio_capture.py, 7821769…, module and class level)
# ---------------------------------------------------------------------------

# The frozen queue-size bound (line 19): a capture budget is only a real
# budget inside this window.
MIN_QUEUE_SIZE = 2
MAX_QUEUE_SIZE = 16

# The frozen constructor defaults (lines 17–18). A ``max_windows`` of 0 means
# the frozen reader produces windows until its stream ends.
DEFAULT_SAMPLES_PER_SECOND = 32000
DEFAULT_MAX_WINDOWS = 0
DEFAULT_QUEUE_SIZE = 4

# The frozen per-window read lengths (line 41): the first window is six
# seconds of fresh audio, every later hop reads five seconds and is
# composed with the one second the previous window ended with (line 46).
FIRST_WINDOW_SECONDS = 6
HOP_SECONDS = 5
OVERLAP_SECONDS = 1

# The frozen ``next`` timeout default (line 67) and the frozen bounded stop
# join (line 85): the frozen stop never waits indefinitely for a stuck OS
# pipe, and the frozen ``next`` never polls without a bound.
NEXT_TIMEOUT_SECONDS = 0.5
STOP_JOIN_SECONDS = 0.5

# The frozen reader capability statements (lines 29–30): the drain thread's
# name and its daemon flag, so a stuck read can never keep a process alive.
THREAD_NAME = "tihulu-radio-audio-drain"
THREAD_DAEMON = True

# The frozen budget refusal (line 20). The pure validation half raises this
# ValueError; the thread, queue and stream halves around it stay quoted in
# the live worker.
CAPTURE_BUDGET_REFUSAL = "Invalid radio capture budget"


# ---------------------------------------------------------------------------
# Frozen budget validation (the __init__ guard)
# ---------------------------------------------------------------------------

def validate_capture_budget(samples_per_second, queue_size):
    """The frozen ``__init__`` budget guard, verbatim (lines 19–20).

    Decides everything that can be decided about a requested capture budget
    before any stream, queue or thread exists: the queue capacity must sit
    inside the frozen 2–16 window and the sample rate must be positive. The
    queue bound is evaluated FIRST and short-circuits, so an out-of-bound
    capacity is refused with the frozen message even when the sample rate
    would raise its own ``TypeError`` — the frozen guard order, preserved.

    Anything the frozen budget guard accepts is handed back unchanged: the
    quoted worker binds it to its own ``queue.Queue(maxsize=queue_size)``,
    which this surface never constructs.
    """
    if not 2 <= queue_size <= 16 or samples_per_second <= 0:
        raise ValueError(CAPTURE_BUDGET_REFUSAL)
    return samples_per_second, queue_size


# ---------------------------------------------------------------------------
# Frozen window length and read decisions (the _read loop)
# ---------------------------------------------------------------------------

def window_seconds(index):
    """The frozen per-window read length decision, verbatim (line 41).

    The first window of a capture reads six seconds of fresh audio; every
    following hop reads five seconds. The decision is a pure function of the
    absolute window index, so a dropped or late window never changes the
    length of the windows after it.
    """
    seconds=6 if index==0 else 5
    return seconds


def fresh_bytes(index, samples_per_second):
    """The frozen read length in bytes, verbatim (line 42).

    One read is the window length times the sample rate times two bytes per
    16-bit sample, so the first read asks for six seconds of audio and every
    later read for a five-second hop. The real ``stream.read`` call on the
    PRIVATE ffmpeg client is the quoted I/O half; this decides only how many
    bytes the frozen reader asks for.
    """
    return window_seconds(index)*samples_per_second*2


def carry_bytes(samples_per_second):
    """The frozen overlap carry length in bytes, verbatim (line 46).

    Exactly one second of 16-bit audio is carried from one window into the
    next, so consecutive windows share a one-second overlap instead of
    losing speech at the hop boundary.
    """
    return samples_per_second*2


def is_short_read(length, samples_per_second):
    """The frozen EOF decision of one read, verbatim (line 43).

    A read shorter than one second of 16-bit audio ends the reader: a live
    stream that cannot deliver at least a second of audio is treated as
    ended, never padded, never retried and never turned into a silent
    window.
    """
    return length<samples_per_second*2


def reader_stops(stopping, length, samples_per_second):
    """The frozen reader stop decision, verbatim (line 43).

    The frozen loop breaks when the capture is stopping OR when the read
    came back short, so an external stop always ends the reader even while a
    full-length window is still being delivered.
    """
    return stopping or is_short_read(length, samples_per_second)


def compose_window(overlap, fresh, samples_per_second):
    """The frozen window composition, verbatim (lines 45–46).

    A window is the carried overlap followed by the fresh read, and the next
    carry is the last second of the composed window — the one-second hop
    overlap the consumer reports as ``"audio_overlap_seconds"``. The first
    window composes from an empty carry, exactly like the frozen
    ``overlap=b""`` (line 37).

    Returns the frozen pair ``(pcm, next_overlap)``; no window is ever
    padded, truncated or filtered here, and the bytes themselves are opaque
    to this surface.
    """
    pcm=overlap+fresh
    overlap=pcm[-samples_per_second*2:]
    return pcm, overlap


def window_item(index, pcm, captured_at):
    """The frozen queue item shape, verbatim (line 47).

    One captured window is the frozen triple ``(index, pcm, captured_at)``:
    the absolute hop (never a relative or renumbered one), the composed PCM
    and the capture stamp. ``captured_at`` is the caller-supplied stamp; the
    frozen value is ``time.monotonic()``, which is the quoted clock half —
    this surface never reads a clock and never fabricates a stamp.
    """
    item=(index,pcm,captured_at)
    return item


def bounded_admission(held, item, capacity, second_admission=True):
    """The frozen bounded admission decision, verbatim (lines 50–61).

    Decides what happens to one produced window when the frozen bounded
    queue is asked to admit it:

    1. below the capacity the window is appended as the newest entry and no
       loss is counted;
    2. at capacity the OLDEST held window is evicted — never the newest —
       the eviction is counted, and the new window takes its place, so a
       slow consumer always keeps the most recent audio;
    3. the frozen second admission attempt is transcribed with an explicit
       outcome: when it fails too, the loss is counted and the NEWEST window
       is dropped. The frozen single reader never reaches that branch (it is
       a multi-producer race guard), which is why the reachable path is the
       only one the parity suite compares window-for-window.

    ``held`` is the ordered model of the frozen queue contents; the real
    ``queue.Queue``, its mutex and its ``Full``/``Empty`` exceptions are the
    quoted mechanism, executed verbatim in the parity suite. The returned
    pair is ``(held_after, dropped_windows)`` — the same explicit drop count
    the frozen reader reports through ``capture.dropped_windows``.
    """
    held=list(held)
    if len(held) < capacity:
        held.append(item)
        return held, 0
    # At capacity the OLDEST window is evicted, never the newest.
    held.pop(0)
    dropped_windows=1
    if second_admission:
        held.append(item)
    else:
        # The frozen second attempt failed too: the newest window is lost
        # and counted (lines 58–61), after the eviction already happened.
        dropped_windows+=1
    return held, dropped_windows


def window_limit_reached(index, max_windows):
    """The frozen bounded-production stop, verbatim (line 62).

    A capture with a positive ``max_windows`` stops after that many produced
    windows; a bound of 0 leaves production unbounded until the stream ends.
    The bound counts PRODUCED windows, including ones a later eviction
    drops, exactly like the frozen reader.
    """
    return max_windows>0 and index>=max_windows


def next_returns_none(stopping, finished, empty):
    """The frozen ``next`` end-of-stream decision, verbatim (lines 72–78).

    ``next`` answers ``None`` exactly when the capture is stopped, or when
    the reader has finished AND the queue is drained. An empty but still
    live queue is NOT interpreted as silence or EOF: while the reader lives,
    every attempt keeps waiting for the quoted queue to hand over the next
    window instead of returning a fabricated one, so a slow capture never
    looks like an ended one.

    ``stopping`` and ``finished`` are the frozen event states and ``empty``
    is the quoted queue's emptiness; the real queue, its timeout and the
    reader thread stay quoted and are executed in the parity suite.
    """
    return stopping or (finished and empty)