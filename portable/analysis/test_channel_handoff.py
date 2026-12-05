#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``asr.channel.handoff`` candidate surface.

Synthetic input ONLY: no tuner, no /dev/dvb, no socket, no
``$XDG_RUNTIME_DIR`` read, no MPEG-TS stream, no Whisper model, no GPU, no
Qt, no HOME, no network, no installation and no owner data is read, started
or required. Every marker, observation, identity and epoch is a plain local
bytes/tuple/int built in-process; the only bytes written to disk are the
synthetic owner-marker files a test-owned temporary directory holds so the
FROZEN reader can be executed on them.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of each preserved
   contract (the socket-name to marker-file decision, the marker payload
   decision with its frozen bounds, the owner-tune handoff transition, the
   native SID+TSID gate for copied TS, the PAT service-change trigger, the
   publication-time epoch gate and the frozen GUI status lines).
2. **Parity tests** — the SAME synthetic input is fed to the SHIPPED
   candidate (``portable/analysis/channel_handoff.py``) and to the FROZEN
   baseline blobs (``7821769…``, read read-only through a bounded
   ``git cat-file`` and imported from a test-owned temp file): the real
   frozen ``read_native_tune`` reads caller-built marker files, the frozen
   ``poll_owner_tune`` method is extracted verbatim from its blob and
   executed against the same synthetic marker sequences, and the frozen
   gate/PAT-trigger expressions are evaluated from the blob's own source
   text. Every observable outcome must match exactly.
3. **Honesty tests** — nothing is invented, no tuner or socket is required,
   the candidate imports the standard library only, the frozen blobs are a
   TEST reference and never a runtime dependency, and the offline surface
   claims no channel-switch, retuning or transcript-accuracy result.

The frozen blobs are the parity reference, never a runtime dependency of
the candidate.
"""
from __future__ import annotations

import ast
import importlib.util
import os
import queue
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_channel_handoff.py, so the worktree
# root is exactly one directory above this one. It is VERIFIED against git
# below: the frozen blobs must come from THIS worktree's object store, never
# from a parent repository a wrong path could silently resolve to.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import channel_handoff as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
BLOB_SHAS = {
    "source/installed-package/kaffeine_next/tv_tune_state.py":
        "8fd1280803d1c55ce554a15a8864ae7f7ffe7321",
    "source/installed-package/kaffeine_next/captions_overlay.py":
        "2fb624c963703bc63d90d0b23b306dc9864a9fec",
}
FROZEN_BLOBS = {
    "tv_tune_state": "source/installed-package/kaffeine_next/tv_tune_state.py",
    "captions_overlay": "source/installed-package/kaffeine_next/captions_overlay.py",
}
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# The frozen private contracts, quoted from tv_tune_state.py at the frozen
# ref (each line is verified verbatim against the captured blob).
FROZEN_TUNE_QUOTES = (
    '_SOCKET = re.compile(r"tihulu-dvb-([0-9]{1,10})\\.sock\\Z")',
    '_TUNE = re.compile(rb"([0-9]{1,19}) ([0-9]{1,5}) '
    '([0-9]{1,5})\\n?\\Z")',
    'candidate = path.with_name(f"tihulu-tv-tune-{match.group(1)}.txt")',
    'epoch, service, multiplex = (int(v) for v in found.groups())',
    'if (epoch < 1 or service > 65535 or multiplex > 65535 or',
    '(service == 0 and multiplex != 0)):',
    'if not match or not path.is_absolute():',
    'st.st_uid != os.getuid() or st.st_size > 80',
    'raw = stream.read(81)',
)

# The frozen handoff method, quoted from captions_overlay.py at the frozen
# ref; the poll method itself is executed verbatim (see below).
FROZEN_HANDOFF_QUOTES = (
    'observed = read_native_tune(self.path)',
    'if observed is None or observed == self.native_tune_state:',
    'return False',
    'self.native_tune_state = observed',
    'self.program_epoch += 1',
    'self.program_id = None',
    'self.events.put_nowait(("native_tv_tune", {',
    '"owner_epoch": observed[0],',
    '"service_id": observed[1],',
    '"transport_stream_id": observed[2],',
    '"program_epoch": self.program_epoch}))',
    'except queue.Full:',
    '"Native TV tune observed; UI will resynchronize."',
    '"Paired phone stream reset failed: "+str(exc)[:120]',
)

# The frozen native SID+TSID gate (_reader), quoted line for line. The
# wrapper line makes the remaining continue conditions apply only when an
# owner marker is present; the expected line derives the owner-selected
# (SID, TSID) pair from that marker.
FROZEN_GATE_QUOTES = (
    'identity = current_program_identity(data)',
    'if self.native_tune_state is not None:',
    'expected = self.native_tune_state[1:]',
    'if expected[0] == 0:',
    'continue  # Kaffeine stopped TV; never reuse old TS.',
    'if self.program_id is None and identity != expected:',
    'continue  # Await PAT for the NEW owner-selected service.',
    'if identity is not None and identity != expected:',
    'continue  # Stale old service or recycled SID/multiplex.',
    '# any packets. Old multiplex data can remain in a Unix socket',
)

# The frozen PAT trigger (_reader), quoted line for line.
FROZEN_PAT_QUOTES = (
    'observed_program = identity[0] if identity is not None else None',
    'if observed_program and observed_program != self.program_id:',
    'if self.program_id is not None:',
    'self.program_epoch += 1',
    'self._note_warning(',
    '"TV service changed; cleared previous-channel ASR queue.")',
    'self.program_id = observed_program',
)

# The frozen publication-time epoch gate and the GUI application of a
# native_tv_tune event, quoted line for line.
FROZEN_EPOCH_QUOTES = (
    'if options.get("program_epoch") != self.program_epoch:',
    "return  # old channel's caption must never appear on new TV",
    'if data.get("program_epoch") == tap.program_epoch:',
    '# A previous queued event must never reset a newer tune.',
    '"Kaffeine TV: new SID %s / TSID %s · tune %s" % (',
    '"Kaffeine TV stopped/retuning · old caption source '
    'cleared"',
)

# The frozen warning string the candidate exposes, quoted verbatim.
SERVICE_CHANGED_WARNING = ("TV service changed; cleared previous-channel "
                           "ASR queue.")

# The frozen file-level IO gates run on a POSIX uid/stat; the frozen reader
# is executed for real only there (Linux verified; never labelled otherwise).
POSIX = sys.platform != "win32"

# Test-owned temporary root, honouring the approved /tmp/opencode location.
TEMP_ROOT = Path("/tmp/opencode") if Path("/tmp/opencode").is_dir() else None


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


def _frozen_source(path: str):
    """Bounded, read-only frozen-blob read (blob only, never a tree)."""
    if not ROOT_VERIFIED:
        return None
    try:
        probe = subprocess.run(
            ["git", "cat-file", "blob", f"{FROZEN_REF}:{path}"],
            cwd=str(WORKTREE), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or probe.stdout is None:
        return None
    if len(probe.stdout) > BLOB_MAX_BYTES:
        return None
    return probe.stdout


def _load_frozen(name: str, blob: bytes):
    """Import one frozen single-file module from a test-owned temp file."""
    with tempfile.TemporaryDirectory(prefix="tihulu-frozen-",
                                     dir=TEMP_ROOT) as temp:
        path = Path(temp) / f"{name}.py"
        path.write_bytes(blob)
        spec = importlib.util.spec_from_file_location(f"_frozen_{name}",
                                                     path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


def _method_source(text: str, class_name: str, method_name: str):
    """The verbatim source of one frozen class method, dedented."""
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if (isinstance(item, ast.FunctionDef)
                        and item.name == method_name):
                    segment = ast.get_source_segment(text, item)
                    if segment is None:
                        return None
                    return textwrap.dedent(segment)
    return None


def _load_frozen_baseline():
    """Load the frozen blobs from the VERIFIED worktree only."""
    if not ROOT_VERIFIED:
        return None
    tune_blob = _frozen_source(FROZEN_BLOBS["tv_tune_state"])
    overlay_blob = _frozen_source(FROZEN_BLOBS["captions_overlay"])
    if tune_blob is None or overlay_blob is None:
        return None
    try:
        module = _load_frozen("tv_tune_state", tune_blob)
        overlay_text = overlay_blob.decode("utf-8", "replace")
        poll_method = _method_source(overlay_text, "CaptionTap",
                                     "poll_owner_tune")
    except (OSError, ValueError, ImportError, SyntaxError):
        return None
    if poll_method is None:
        return None
    return {"tv_tune_state": module, "overlay_text": overlay_text,
            "poll_method": poll_method}


FROZEN = _load_frozen_baseline()
FROZEN_READY = FROZEN is not None


def frozen_read_native_tune(socket_path):
    """The frozen marker reader, executed on a caller-built marker file."""
    return FROZEN["tv_tune_state"].read_native_tune(socket_path)


def frozen_poll_owner_tune():
    """The frozen ``poll_owner_tune``, compiled verbatim from its blob."""
    namespace = {"read_native_tune": frozen_read_native_tune,
                 "queue": queue}
    exec(compile(FROZEN["poll_method"], "<frozen poll_owner_tune>",
                 "exec"), namespace)
    return namespace["poll_owner_tune"]


class _Clearable:
    """A frozen container whose clear() calls are witnessed."""

    def __init__(self):
        self.cleared = 0

    def clear(self):
        self.cleared += 1


class _Resettable:
    """A frozen collaborator whose reset() calls are witnessed."""

    def __init__(self):
        self.resets = 0

    def reset(self):
        self.resets += 1


class _EventSink:
    """The frozen events queue, collecting or refusing on demand."""

    def __init__(self, refuse=False):
        self.items = []
        self.refuse = refuse

    def put_nowait(self, item):
        if self.refuse:
            raise queue.Full
        self.items.append(item)


class _FrozenTapState:
    """The minimal frozen ``self`` the poll method touches, plus witnesses.

    Only the attributes ``poll_owner_tune`` itself reads or writes are
    provided; the queue/discovery/guard resets are witnessed to prove the
    frozen transition ran, and ``_note_warning`` records the frozen strings.
    """

    def __init__(self, socket_path, refuse_events=False,
                 tune_changed=None):
        self.path = str(socket_path)
        self.native_tune_state = None
        self.program_epoch = 0
        self.program_id = None
        self.work_queue = _Clearable()
        self.subtitle_discovery = _Clearable()
        self.packet_guard = _Resettable()
        self.transport_health = _Resettable()
        self.previous_original = ""
        self.previous_revision = -1
        self.owner_tune_changed = tune_changed
        self.events = _EventSink(refuse=refuse_events)
        self.warnings = []

    def _note_warning(self, message):
        self.warnings.append(message)


class _MarkerSession:
    """One synthetic owner session: a temp dir holding the marker file.

    The frozen reader locates the marker as a sibling of the socket path, so
    the session root holds ``tihulu-tv-tune-4242.txt`` next to any synthetic
    ``tihulu-dvb-4242.sock`` variant placed in the same directory.
    """

    MARKER_NAME = "tihulu-tv-tune-4242.txt"
    SOCKET_NAME = "tihulu-dvb-4242.sock"

    def __init__(self, payload=b"11 101 55\n"):
        if not hasattr(os, "getuid"):
            raise unittest.SkipTest("marker uid gate needs a POSIX uid")
        self._temp = tempfile.TemporaryDirectory(prefix="tihulu-marker-",
                                                 dir=TEMP_ROOT)
        self.root = Path(self._temp.name)
        self.write(payload)
        self.socket_path = self.root / self.SOCKET_NAME

    def marker_path(self):
        return self.root / self.MARKER_NAME

    def write(self, payload: bytes):
        self.marker_path().write_bytes(payload)

    def remove_marker(self):
        self.marker_path().unlink()

    def close(self):
        self._temp.cleanup()


def marker_session(payload=b"11 101 55\n"):
    """One synthetic owner-marker session for file-level frozen parity."""
    return _MarkerSession(payload)


# The frozen gate expressions, verbatim substrings of the quoted lines
# above, evaluated from the blob's own source text (never re-typed logic):
# the wrapper decides whether the marker gate applies at all, the expected
# line derives the owner-selected pair, and the continue tests are the three
# frozen rejection conditions.
FROZEN_GATE_WRAPPER = "self.native_tune_state is not None"
FROZEN_GATE_EXPECTED = "expected = self.native_tune_state[1:]"
FROZEN_GATE_REJECT_TESTS = (
    "expected[0] == 0",
    "self.program_id is None and identity != expected",
    "identity is not None and identity != expected",
)
# The frozen PAT-trigger expressions, likewise evaluated verbatim.
FROZEN_PAT_OBSERVED = ("observed_program = "
                       "identity[0] if identity is not None else None")
FROZEN_PAT_TRIGGER = ("observed_program and "
                      "observed_program != self.program_id")
FROZEN_PAT_FIRST = "self.program_id is not None"


def frozen_gate_allowed(native_tune_state, program_id, identity):
    """The frozen native SID+TSID gate, evaluated from its own expressions.

    Returns True when the frozen reader would accept a copied-TS identity,
    False when any frozen continue condition fires. No native marker (an
    older Kaffeine host) keeps PAT discovery allowed, exactly like the
    frozen wrapper.
    """
    namespace = {"self": SimpleNamespace(
        native_tune_state=native_tune_state, program_id=program_id),
        "identity": identity}
    if not eval(FROZEN_GATE_WRAPPER, namespace):  # noqa: S307
        return True
    exec(FROZEN_GATE_EXPECTED, namespace)  # noqa: S307
    for condition in FROZEN_GATE_REJECT_TESTS:
        if eval(condition, namespace):  # noqa: S307
            return False
    return True


def frozen_program_step(state, identity):
    """The frozen PAT trigger, evaluated from its own expressions."""
    namespace = {"self": state, "identity": identity}
    exec(FROZEN_PAT_OBSERVED, namespace)  # noqa: S307
    changed = False
    if eval(FROZEN_PAT_TRIGGER, namespace):  # noqa: S307
        if eval(FROZEN_PAT_FIRST, namespace):  # noqa: S307
            state.program_epoch += 1
            changed = True
        state.program_id = namespace["observed_program"]
    return changed


# A synthetic marker payload matrix. Everything the frozen reader can decide
# on is covered: the three integer bounds, the Idle/Stop marker, the format
# guard and a generous set of malformed shapes.
MARKER_PAYLOADS = (
    b"1749 4097 8193\n",
    b"1749 4097 8193",
    b"1749 4097 8193\r\n",
    b"1 65535 65535\n",
    b"1 7 0\n",
    b"1 0 0\n",
    b"007 00005 00005\n",
    b"9999999999999999999 65535 65535\n",
    b"0 5 5\n",
    b"1 65536 5\n",
    b"1 5 65536\n",
    b"1 0 7\n",
    b"99999999999999999999 5 5\n",
    b"1  5 5\n",
    b" 1 5 5\n",
    b"1 5 5 \n",
    b"1 5 5\n\n",
    b"1 5 5 9\n",
    b"1 5 5\x00\n",
    b"1 -5 5\n",
    b"+1 5 5\n",
    b"1 5 5" + b"x" * 200,
    b"",
    b"abc",
    b"1 5",
    b"1 5 5\n1749 4097 8193\n",
)

# Synthetic final socket-name variants. The absolute ones are resolved
# inside a session directory so the frozen reader's sibling-marker lookup
# can actually decide; the relative and non-string shapes must be refused
# by the path contract before any file is touched.
SOCKET_NAME_VARIANTS = (
    "tihulu-dvb-4242.sock",
    "tihulu-dvb-0.sock",
    "tihulu-dvb-9999999999.sock",
    "tihulu-dvb-99999999999.sock",
    "tihulu-dvb-.sock",
    "TIHULU-DVB-4242.SOCK",
    "tihulu-dvb-4242.sockets",
    "tihulu-dvb-4242.sock.bak",
    "tihulu-tv-tune-4242.txt",
    "",
)
SOCKET_RELATIVE_VARIANTS = (
    "tihulu-dvb-4242.sock",
    "./tihulu-dvb-4242.sock",
    "run/user/4242/tihulu-dvb-4242.sock",
)
SOCKET_BOGUS_VARIANTS = (None, 4242, b"tihulu-dvb-4242.sock")


class MarkerPayloadContractTests(unittest.TestCase):
    """The frozen marker payload decision, on synthetic bytes."""

    def test_a_well_formed_marker_parses_into_the_frozen_triple(self):
        self.assertEqual(candidate.parse_tune_marker(b"1749 4097 8193\n"),
                         (1749, 4097, 8193))
        self.assertEqual(candidate.parse_tune_marker(b"1749 4097 8193"),
                         (1749, 4097, 8193))

    def test_the_bounds_are_the_frozen_ones(self):
        self.assertEqual(candidate.parse_tune_marker(b"1 65535 65535\n"),
                         (1, 65535, 65535))
        self.assertEqual(candidate.parse_tune_marker(b"1 0 0\n"),
                         (1, 0, 0))
        self.assertIsNone(candidate.parse_tune_marker(b"0 5 5\n"))
        self.assertIsNone(candidate.parse_tune_marker(b"1 65536 5\n"))
        self.assertIsNone(candidate.parse_tune_marker(b"1 5 65536\n"))

    def test_a_zero_service_is_valid_only_with_a_zero_multiplex(self):
        # The Idle/Stop marker the owner writes when TV stops is a real
        # observation this surface carries onward, not a parse failure.
        self.assertEqual(candidate.parse_tune_marker(b"12 0 0\n"), (12, 0, 0))
        self.assertIsNone(candidate.parse_tune_marker(b"12 0 8193\n"))

    def test_anything_but_exactly_three_bounded_integers_is_refused(self):
        for payload in (b"", b"abc", b"1 5", b"1 5 5 9", b"1  5 5",
                        b" 1 5 5", b"1 5 5 \n", b"1 5 5\n\n",
                        b"1 -5 5", b"+1 5 5", b"1 5 5\r\n", b"1 5 5\x00\n",
                        b"1 5 5" + b"x" * 200,
                        b"1 5 5\n1749 4097 8193\n",
                        b"99999999999999999999 5 5\n"):
            with self.subTest(payload=payload):
                self.assertIsNone(candidate.parse_tune_marker(payload))

    def test_leading_zero_ints_are_coerced_like_the_frozen_reader(self):
        self.assertEqual(candidate.parse_tune_marker(b"007 00005 00005\n"),
                         (7, 5, 5))

    def test_a_non_bytes_payload_is_refused_with_the_frozen_type_error(self):
        for payload in ("1 5 5", None, 1, ("1", "5", "5")):
            with self.subTest(payload=repr(payload)):
                with self.assertRaises(TypeError):
                    candidate.parse_tune_marker(payload)


class MarkerFilenameContractTests(unittest.TestCase):
    """The frozen socket-name to marker-file decision, on synthetic paths."""

    def test_a_matching_absolute_socket_decides_the_sibling_marker(self):
        self.assertEqual(
            candidate.owner_marker_filename(
                "/run/user/4242/tihulu-dvb-4242.sock"),
            "tihulu-tv-tune-4242.txt")
        self.assertEqual(
            candidate.owner_marker_filename("/run/user/tihulu-dvb-0.sock"),
            "tihulu-tv-tune-0.txt")

    def test_a_relative_or_foreign_name_is_ignored_never_guessed(self):
        for path in SOCKET_RELATIVE_VARIANTS + (
                "/run/user/TIHULU-DVB-4242.SOCK",
                "/run/user/tihulu-dvb-.sock",
                "/run/user/tihulu-dvb-99999999999.sock",
                "/run/user/tv-tune-4242.txt", "",
                "/run/user/tihulu-dvb-4242.sock.bak"):
            with self.subTest(path=path):
                self.assertIsNone(candidate.owner_marker_filename(path))

    def test_the_ten_digit_pid_is_inside_the_frozen_bound(self):
        self.assertEqual(
            candidate.owner_marker_filename("/x/tihulu-dvb-9999999999.sock"),
            "tihulu-tv-tune-9999999999.txt")
        self.assertIsNone(
            candidate.owner_marker_filename("/x/tihulu-dvb-99999999999.sock"))

    def test_a_non_string_path_is_refused_with_the_frozen_type_error(self):
        for path in SOCKET_BOGUS_VARIANTS:
            with self.subTest(path=repr(path)):
                with self.assertRaises(TypeError):
                    candidate.owner_marker_filename(path)


class HandoffContractTests(unittest.TestCase):
    """The frozen handoff transitions, on synthetic observations."""

    def handoff(self):
        return candidate.ChannelHandoff()

    def test_a_session_starts_unhandoffed(self):
        handoff = self.handoff()
        self.assertEqual(handoff.program_epoch, 0)
        self.assertIsNone(handoff.native_tune_state)
        self.assertIsNone(handoff.program_id)

    def test_no_marker_is_no_handoff(self):
        handoff = self.handoff()
        decision = handoff.observe_owner_tune(None)
        self.assertFalse(decision["changed"])
        self.assertIsNone(decision["event"])
        self.assertEqual(handoff.program_epoch, 0)
        self.assertIsNone(handoff.native_tune_state)

    def test_the_same_observation_twice_is_not_a_second_handoff(self):
        handoff = self.handoff()
        first = handoff.observe_owner_tune((11, 101, 55))
        self.assertTrue(first["changed"])
        again = handoff.observe_owner_tune((11, 101, 55))
        self.assertFalse(again["changed"])
        self.assertEqual(handoff.program_epoch, 1)

    def test_a_new_generation_is_one_handoff_with_the_frozen_event(self):
        handoff = self.handoff()
        decision = handoff.observe_owner_tune((11, 101, 55))
        self.assertTrue(decision["changed"])
        self.assertEqual(decision["program_epoch"], 1)
        self.assertEqual(decision["event"], ("native_tv_tune", {
            "owner_epoch": 11,
            "service_id": 101,
            "transport_stream_id": 55,
            "program_epoch": 1}))
        # The accepted program id is dropped: the next PAT must re-prove.
        self.assertIsNone(handoff.program_id)

    def test_a_changed_service_or_multiplex_is_a_handoff_too(self):
        handoff = self.handoff()
        handoff.observe_owner_tune((11, 101, 55))
        for marker in ((11, 102, 55), (11, 101, 56), (12, 101, 55)):
            with self.subTest(marker=marker):
                decision = handoff.observe_owner_tune(marker)
                self.assertTrue(decision["changed"])
                self.assertEqual(decision["event"][1]["program_epoch"],
                                 handoff.program_epoch)
        self.assertEqual(handoff.program_epoch, 4)

    def test_the_idle_stop_marker_is_a_real_observation(self):
        handoff = self.handoff()
        handoff.observe_owner_tune((11, 101, 55))
        stopped = handoff.observe_owner_tune((12, 0, 0))
        self.assertTrue(stopped["changed"])
        self.assertEqual(stopped["event"][1]["service_id"], 0)
        self.assertEqual(stopped["event"][1]["transport_stream_id"], 0)

    def test_a_newer_generation_always_rejects_the_older_results(self):
        handoff = self.handoff()
        handoff.observe_owner_tune((11, 101, 55))
        self.assertTrue(handoff.result_is_current(1))
        self.assertFalse(handoff.result_is_current(0))
        handoff.observe_owner_tune((12, 102, 56))
        self.assertTrue(handoff.result_is_current(2))
        self.assertFalse(handoff.result_is_current(1))

    def test_the_status_lines_are_the_frozen_strings(self):
        handoff = self.handoff()
        decision = handoff.observe_owner_tune((11, 101, 55))
        self.assertEqual(
            handoff.native_tv_tune_status(decision["event"][1]),
            "Kaffeine TV: new SID 101 / TSID 55 · tune 11")
        stopped = handoff.observe_owner_tune((12, 0, 0))
        self.assertEqual(
            handoff.native_tv_tune_status(stopped["event"][1]),
            "Kaffeine TV stopped/retuning · old caption source cleared")

    def test_a_previous_queued_event_never_resets_a_newer_tune(self):
        handoff = self.handoff()
        first = handoff.observe_owner_tune((11, 101, 55))
        handoff.observe_owner_tune((12, 102, 56))
        self.assertIsNone(handoff.native_tv_tune_status(first["event"][1]))

    def test_the_pat_trigger_bumps_once_per_changed_service(self):
        handoff = self.handoff()
        first = handoff.observe_program((101, 55))
        self.assertFalse(first["changed"])
        self.assertIsNone(first["warning"])
        self.assertEqual(handoff.program_id, 101)
        same = handoff.observe_program((101, 55))
        self.assertFalse(same["changed"])
        self.assertEqual(handoff.program_epoch, 0)
        moved = handoff.observe_program((102, 55))
        self.assertTrue(moved["changed"])
        self.assertEqual(moved["warning"], SERVICE_CHANGED_WARNING)
        self.assertEqual(handoff.program_epoch, 1)
        missing = handoff.observe_program(None)
        self.assertFalse(missing["changed"])
        self.assertEqual(handoff.program_epoch, 1)

    def test_without_a_marker_the_copied_ts_stays_allowed(self):
        handoff = self.handoff()
        self.assertTrue(handoff.ts_identity_allowed(None))
        self.assertTrue(handoff.ts_identity_allowed((101, 55)))

    def test_the_copied_ts_must_match_the_new_service_and_multiplex(self):
        handoff = self.handoff()
        handoff.observe_owner_tune((11, 101, 55))
        # No program accepted yet: only the PAT of the NEW service is awaited.
        self.assertFalse(handoff.ts_identity_allowed((4097, 55)))
        self.assertFalse(handoff.ts_identity_allowed(None))
        self.assertTrue(handoff.ts_identity_allowed((101, 55)))
        handoff.observe_program((101, 55))
        # Accepted: the identity must stay the owner-selected pair; a stale
        # old service or a recycled multiplex is discarded.
        self.assertTrue(handoff.ts_identity_allowed((101, 55)))
        self.assertTrue(handoff.ts_identity_allowed(None))
        self.assertFalse(handoff.ts_identity_allowed((4097, 55)))
        self.assertFalse(handoff.ts_identity_allowed((101, 56)))

    def test_a_stopped_tv_never_reuses_old_ts(self):
        handoff = self.handoff()
        handoff.observe_owner_tune((11, 0, 0))
        handoff.program_id = 101
        self.assertFalse(handoff.ts_identity_allowed((101, 55)))
        self.assertFalse(handoff.ts_identity_allowed(None))

    def test_the_observations_and_events_are_never_shared(self):
        handoff = self.handoff()
        marker = (11, 101, 55)
        snapshot = tuple(marker)
        first = handoff.observe_owner_tune(marker)
        second = handoff.observe_owner_tune((12, 102, 56))
        self.assertEqual(marker, snapshot)
        self.assertIsNot(first["event"], second["event"])
        first["event"][1]["service_id"] = "tampered"
        self.assertEqual(handoff.native_tv_tune_status(second["event"][1]),
                         "Kaffeine TV: new SID 102 / TSID 56 · tune 12")


@unittest.skipUnless(FROZEN_READY, "frozen baseline blobs unavailable")
class FrozenBaselineParityTests(unittest.TestCase):
    """The candidate must behave EXACTLY like the frozen baseline.

    The same synthetic markers, socket paths and observation sequences run
    through the shipped candidate and through the frozen blobs imported from
    ``7821769…``: the real frozen ``read_native_tune`` reads caller-built
    marker files, the frozen ``poll_owner_tune`` method is executed verbatim
    from its blob, and the frozen gate/PAT-trigger expressions are evaluated
    from the blob's own source text. This is the mechanical form of "inspect
    baseline and preserve behaviour".
    """

    def setUp(self):
        if GIT_ROOT is None:
            raise unittest.SkipTest("git toplevel unavailable")
        if not ROOT_VERIFIED:
            self.fail(f"frozen blobs must come from {WORKTREE}, "
                      f"git reports toplevel {GIT_ROOT}")

    @property
    def frozen(self):
        return FROZEN["tv_tune_state"]

    def frozen_text(self):
        return FROZEN["overlay_text"]

    def test_the_frozen_anchor_paths_resolve_at_the_frozen_ref(self):
        for anchor in FROZEN_BLOBS.values():
            with self.subTest(anchor=anchor):
                listed = subprocess.run(
                    ["git", "ls-tree", FROZEN_REF, anchor],
                    cwd=str(WORKTREE), stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
                self.assertEqual(listed.returncode, 0)
                self.assertEqual(listed.stdout.decode(
                    "utf-8", "replace").split()[2], BLOB_SHAS[anchor])

    def test_the_registry_anchor_is_unchanged_in_this_worktree(self):
        # The registry anchor (tv_tune_state.py) is byte-identical to the
        # frozen blob in THIS worktree. captions_overlay.py is not: the
        # worktree copy is a later development state, so the parity
        # reference is the frozen blob read through git cat-file, never the
        # worktree file, and no equality is claimed for it.
        anchor = FROZEN_BLOBS["tv_tune_state"]
        worktree = WORKTREE / anchor
        self.assertTrue(worktree.is_file(), f"{anchor} missing")
        hashed = subprocess.run(
            ["git", "hash-object", str(worktree)],
            cwd=str(WORKTREE), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
        self.assertEqual(hashed.returncode, 0)
        self.assertEqual(hashed.stdout.decode("utf-8", "replace").strip(),
                         BLOB_SHAS[anchor])
        later = WORKTREE / FROZEN_BLOBS["captions_overlay"]
        self.assertTrue(later.is_file())
        drifted = subprocess.run(
            ["git", "hash-object", str(later)],
            cwd=str(WORKTREE), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
        self.assertNotEqual(drifted.stdout.decode(
            "utf-8", "replace").strip(),
            BLOB_SHAS[FROZEN_BLOBS["captions_overlay"]])

    def test_the_frozen_contracts_are_quoted_from_the_frozen_blobs(self):
        tune_blob = _frozen_source(FROZEN_BLOBS["tv_tune_state"])
        self.assertIsNotNone(tune_blob)
        tune_text = tune_blob.decode("utf-8", "replace")
        overlay_text = self.frozen_text()
        for quote in FROZEN_TUNE_QUOTES:
            with self.subTest(quote=quote):
                self.assertIn(quote, tune_text)
        for quote in (FROZEN_HANDOFF_QUOTES + FROZEN_GATE_QUOTES
                      + FROZEN_PAT_QUOTES + FROZEN_EPOCH_QUOTES):
            with self.subTest(quote=quote):
                self.assertIn(quote, overlay_text)

    def test_the_frozen_regexes_are_ported_unchanged(self):
        # The ported private contracts are the frozen regex OBJECTS, not a
        # re-typed approximation: the patterns must match byte for byte.
        self.assertEqual(candidate._SOCKET.pattern,
                         self.frozen._SOCKET.pattern)
        self.assertEqual(candidate._SOCKET.flags,
                         self.frozen._SOCKET.flags)
        self.assertEqual(candidate._TUNE.pattern,
                         self.frozen._TUNE.pattern)
        self.assertEqual(candidate._TUNE.flags, self.frozen._TUNE.flags)

    def test_the_complete_frozen_reader_surface_is_decomposed(self):
        public = ({name for name in dir(self.frozen)
                   if not name.startswith("_")}
                  - {"annotations", "re", "os", "Path"})
        # The frozen reader is one function; this surface ports both of its
        # pure halves, so neither half can silently disappear.
        self.assertEqual(public, {"read_native_tune"})
        self.assertTrue(callable(candidate.owner_marker_filename))
        self.assertTrue(callable(candidate.parse_tune_marker))

    @unittest.skipUnless(POSIX, "frozen marker IO gates need a POSIX uid")
    def test_the_marker_payload_matrix_is_reproduced_exactly(self):
        session = marker_session()
        try:
            for payload in MARKER_PAYLOADS:
                with self.subTest(payload=payload):
                    session.write(payload)
                    self.assertEqual(
                        candidate.parse_tune_marker(payload),
                        frozen_read_native_tune(session.socket_path))
        finally:
            session.close()

    @unittest.skipUnless(POSIX, "frozen marker IO gates need a POSIX uid")
    def test_the_socket_name_contract_is_reproduced_exactly(self):
        session = marker_session(b"11 101 55\n")
        try:
            for name in SOCKET_NAME_VARIANTS:
                with self.subTest(name=name):
                    path = session.root / name
                    predicted = candidate.owner_marker_filename(path)
                    frozen_result = frozen_read_native_tune(path)
                    if predicted is None:
                        # No name match: the frozen reader cannot locate the
                        # owned marker and returns None whatever the
                        # sibling file holds.
                        self.assertIsNone(frozen_result)
                    else:
                        # The frozen reader looks up exactly the sibling
                        # marker this surface predicted: present -> the
                        # frozen triple; a PID whose marker this session
                        # never wrote -> None.
                        marker = session.root / predicted
                        self.assertEqual(predicted,
                                         f"tihulu-tv-tune-{name[len('tihulu-dvb-'):-len('.sock')]}.txt")
                        if marker.is_file():
                            self.assertEqual(frozen_result, (11, 101, 55))
                            self.assertEqual(
                                frozen_result,
                                candidate.parse_tune_marker(
                                    b"11 101 55\n"))
                        else:
                            self.assertIsNone(frozen_result)
            for path in SOCKET_RELATIVE_VARIANTS:
                with self.subTest(path=path):
                    self.assertIsNone(
                        candidate.owner_marker_filename(path))
                    self.assertIsNone(
                        frozen_read_native_tune(path))
            for path in SOCKET_BOGUS_VARIANTS:
                with self.subTest(path=repr(path)):
                    with self.assertRaises(TypeError):
                        candidate.owner_marker_filename(path)
                    with self.assertRaises(TypeError):
                        frozen_read_native_tune(path)
        finally:
            session.close()

    @unittest.skipUnless(POSIX, "frozen marker IO gates need a POSIX uid")
    def test_the_marker_file_gates_are_the_frozen_io_guards(self):
        # The file-level guards run BEFORE the payload decision: this
        # offline surface deliberately does not decide them, so the frozen
        # function is executed to prove they exist and behave as quoted.
        session = marker_session(b"11 101 55\n")
        try:
            session.write(b"11 101 55\n" + b"x" * 90)
            self.assertIsNone(frozen_read_native_tune(session.socket_path))
            session.write(b"11 101 55\n")
            self.assertEqual(frozen_read_native_tune(session.socket_path),
                             (11, 101, 55))
            session.remove_marker()
            session.marker_path().symlink_to(session.root / "nowhere.txt")
            self.assertIsNone(frozen_read_native_tune(session.socket_path))
            session.remove_marker()
            # A foreign file the owner never published stays unreadable:
            # the marker name belongs to the socket's own PID.
            (session.root / "tihulu-tv-tune-1.txt").write_bytes(
                b"99 909 909\n")
            self.assertIsNone(frozen_read_native_tune(
                session.root / "tihulu-dvb-4242.sock"))
        finally:
            session.close()

    @unittest.skipUnless(POSIX, "frozen marker IO gates need a POSIX uid")
    def test_the_owner_tune_handoff_is_reproduced_exactly(self):
        sequences = (
            (b"11 101 55\n", b"11 101 55\n", b"12 102 56\n",
             b"0 0 0\n", b"0 0 0\n"),
            (b"1 0 0\n", b"2 101 55\n"),
            (b"1749 4097 8193\n",),
            (None, b"11 101 55\n", None),
        )
        poll = frozen_poll_owner_tune()
        for sequence in sequences:
            with self.subTest(sequence=sequence):
                session = marker_session(b"11 101 55\n")
                try:
                    frozen_self = _FrozenTapState(session.socket_path)
                    handoff = candidate.ChannelHandoff()
                    expected_events = []
                    expected_clears = 0
                    expected_resets = 0
                    for step, payload in enumerate(sequence):
                        if payload is None:
                            session.remove_marker()
                            observed = None
                        else:
                            session.write(payload)
                            observed = frozen_read_native_tune(
                                session.socket_path)
                        frozen_changed = poll(frozen_self)
                        decision = handoff.observe_owner_tune(observed)
                        with self.subTest(step=step):
                            self.assertEqual(frozen_changed,
                                             decision["changed"])
                            self.assertEqual(frozen_self.program_epoch,
                                             handoff.program_epoch)
                            self.assertEqual(frozen_self.native_tune_state,
                                             handoff.native_tune_state)
                            self.assertEqual(frozen_self.program_id,
                                             handoff.program_id)
                            if frozen_changed:
                                expected_events.append(decision["event"])
                                expected_clears += 1
                                expected_resets += 1
                                # The frozen transition really cleared every
                                # previous-channel container, not only the
                                # counters this surface reports.
                                self.assertEqual(frozen_self.work_queue
                                                 .cleared, expected_clears)
                                self.assertEqual(frozen_self
                                                 .subtitle_discovery
                                                 .cleared, expected_clears)
                                self.assertEqual(frozen_self.packet_guard
                                                 .resets, expected_resets)
                                self.assertEqual(frozen_self
                                                 .transport_health.resets,
                                                 expected_resets)
                                self.assertEqual(frozen_self.events.items,
                                                 expected_events)
                            else:
                                self.assertIsNone(decision["event"])
                                self.assertEqual(frozen_self.events.items,
                                                 expected_events)
                finally:
                    session.close()

    @unittest.skipUnless(POSIX, "frozen marker IO gates need a POSIX uid")
    def test_the_frozen_queue_full_and_phone_warnings_are_preserved(self):
        # The live-sink warnings are frozen strings this surface documents
        # instead of re-implementing; the frozen poll is executed to prove
        # what the sink actually receives.
        poll = frozen_poll_owner_tune()
        session = marker_session(b"11 101 55\n")
        try:
            full = _FrozenTapState(session.socket_path, refuse_events=True)
            self.assertTrue(poll(full))
            self.assertEqual(full.warnings, [
                "Native TV tune observed; UI will resynchronize."])
            self.assertEqual(full.events.items, [])

            def phone_failure(observed):
                raise OSError("phone stream unavailable")

            phone = _FrozenTapState(session.socket_path,
                                    tune_changed=phone_failure)
            self.assertTrue(poll(phone))
            self.assertEqual(len(phone.warnings), 1)
            self.assertTrue(phone.warnings[0].startswith(
                "Paired phone stream reset failed: "))
            self.assertEqual(phone.events.items, [
                ("native_tv_tune", {"owner_epoch": 11, "service_id": 101,
                                    "transport_stream_id": 55,
                                    "program_epoch": 1})])
        finally:
            session.close()

    def test_the_native_sid_tsid_gate_is_reproduced_exactly(self):
        states = (
            (None, None),
            ((11, 101, 55), None),
            ((11, 101, 55), 101),
            ((11, 101, 55), 102),
            ((12, 0, 0), None),
            ((12, 0, 0), 101),
        )
        identities = (None, (101, 55), (4097, 55), (101, 56), (4097, 56))
        for native_tune_state, program_id in states:
            for identity in identities:
                with self.subTest(state=(native_tune_state, program_id),
                                  identity=identity):
                    expected = frozen_gate_allowed(native_tune_state,
                                                   program_id, identity)
                    handoff = candidate.ChannelHandoff()
                    handoff.native_tune_state = native_tune_state
                    handoff.program_id = program_id
                    self.assertEqual(
                        handoff.ts_identity_allowed(identity), expected)

    def test_the_pat_service_change_is_reproduced_exactly(self):
        starts = (None, 101, 4097)
        identities = (None, (101, 55), (102, 55), (0, 55))
        for program_id in starts:
            for identity in identities:
                with self.subTest(program_id=program_id,
                                  identity=identity):
                    frozen_state = SimpleNamespace(program_epoch=0,
                                                   program_id=program_id)
                    expected = frozen_program_step(frozen_state, identity)
                    handoff = candidate.ChannelHandoff()
                    handoff.program_id = program_id
                    decision = handoff.observe_program(identity)
                    self.assertEqual(decision["changed"], expected)
                    self.assertEqual(handoff.program_epoch,
                                     frozen_state.program_epoch)
                    self.assertEqual(handoff.program_id,
                                     frozen_state.program_id)

    def test_the_publication_epoch_gate_is_reproduced_exactly(self):
        overlay_text = self.frozen_text()
        options_line = ('if options.get("program_epoch") != '
                        'self.program_epoch:')
        self.assertGreaterEqual(overlay_text.count(options_line), 2)
        self.assertIn('if data.get("program_epoch") == '
                      'tap.program_epoch:', overlay_text)
        epochs = (0, 1, 2, None, 7)
        for epoch in epochs:
            for current in (0, 1, 2):
                with self.subTest(epoch=epoch, current=current):
                    # The frozen gate: options.get("program_epoch") !=
                    # self.program_epoch rejects the result.
                    handoff = candidate.ChannelHandoff()
                    handoff.program_epoch = current
                    self.assertEqual(
                        handoff.result_is_current(epoch), epoch == current)

    def test_the_native_tune_status_lines_are_reproduced_exactly(self):
        overlay_text = self.frozen_text()
        self.assertIn('"Kaffeine TV: new SID %s / TSID %s · tune %s" % (',
                      overlay_text)
        self.assertIn('"Kaffeine TV stopped/retuning · old caption source '
                      'cleared"', overlay_text)
        events = (
            (2, 11, 101, 55),
            (2, 12, 0, 0),
            (1, 11, 101, 55),
            (3, 13, 4097, 8193),
        )
        for program_epoch, owner_epoch, service, multiplex in events:
            with self.subTest(event=(program_epoch, owner_epoch, service,
                                     multiplex)):
                event = {"owner_epoch": owner_epoch,
                         "service_id": service,
                         "transport_stream_id": multiplex,
                         "program_epoch": program_epoch}
                handoff = candidate.ChannelHandoff()
                handoff.program_epoch = 2
                handoff.native_tune_state = (owner_epoch, service, multiplex)
                if event.get("program_epoch") != handoff.program_epoch:
                    expected = None
                elif event["service_id"]:
                    expected = ("Kaffeine TV: new SID %s / TSID %s · "
                                "tune %s" % (event["service_id"],
                                             event["transport_stream_id"],
                                             event["owner_epoch"]))
                else:
                    expected = ("Kaffeine TV stopped/retuning · old "
                                "caption source cleared")
                self.assertEqual(handoff.native_tv_tune_status(event),
                                 expected)


class HonestyTests(unittest.TestCase):
    """Nothing is invented, tuned, read or claimed beyond the frozen logic."""

    def source(self):
        return (HERE / "channel_handoff.py").read_text(encoding="utf-8")

    def test_the_module_imports_only_the_standard_library(self):
        tree = ast.parse(self.source())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0]
                                for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertEqual(imported, {"__future__", "re", "pathlib"})
        self.assertLessEqual(imported,
                             set(sys.stdlib_module_names) | {"__future__"})

    def test_the_module_never_reads_files_or_starts_processes(self):
        tree = ast.parse(self.source())
        # Bare builtin calls can compile code or open files (no re.compile:
        # building a regex object is a pure stdlib construction).
        bare_forbidden = {"open", "eval", "exec", "compile", "__import__"}
        # Attribute calls reach the process, socket and filesystem IO.
        attr_forbidden = {"system", "popen", "urlopen", "check_output",
                          "run", "check_call", "recv", "send", "connect",
                          "bind", "listen", "listdir", "scandir", "stat",
                          "lstat", "getuid", "environ", "getenv", "Popen",
                          "fork", "chmod", "chown", "symlink", "rename",
                          "remove"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    self.assertNotIn(node.func.id, bare_forbidden)
                else:
                    name = getattr(node.func, "attr", None)
                    self.assertNotIn(name, attr_forbidden)

    def test_no_snapshot_or_hardware_dependency_survives(self):
        # Not an import-level claim: the module must not NAME any frozen
        # snapshot, repository, tuner device or runtime directory in code.
        tree = ast.parse(self.source())
        code_names = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = ([alias.name for alias in node.names]
                         if isinstance(node, ast.Import)
                         else [node.module])
                code_names.update(name for name in names if name)
            elif isinstance(node, ast.Attribute):
                code_names.add(node.attr)
            elif isinstance(node, ast.Name):
                code_names.add(node.id)
        for claim in ("subprocess", "git", "cat", "blob", "dvb", "tuner",
                      "XDG", "socket", "fork", "spawn", "http", "urllib",
                      "request", "download", "os"):
            with self.subTest(claim=claim):
                self.assertNotIn(claim, code_names)

    def test_the_candidate_adds_only_the_documented_surface(self):
        public = ({name for name in dir(candidate)
                   if not name.startswith("_")}
                  - {"annotations", "re", "Path"})
        self.assertEqual(public, {"SERVICE_CHANGED_WARNING",
                                  "owner_marker_filename",
                                  "parse_tune_marker",
                                  "ChannelHandoff"})
        handoff = candidate.ChannelHandoff()
        for name in ("observe_owner_tune", "ts_identity_allowed",
                     "observe_program", "result_is_current",
                     "native_tv_tune_status"):
            with self.subTest(method=name):
                self.assertTrue(callable(getattr(handoff, name)))

    def test_the_warning_constant_is_the_frozen_one(self):
        self.assertEqual(candidate.SERVICE_CHANGED_WARNING,
                         SERVICE_CHANGED_WARNING)
        self.assertIn("cleared previous-channel ASR queue",
                      candidate.SERVICE_CHANGED_WARNING)

    def test_the_decidable_payload_is_bounded_by_the_frozen_regex(self):
        # The frozen file-size bound (80 bytes) is an IO gate this surface
        # documents and never re-decides; the decision itself is bounded by
        # the frozen regex, which cannot match more than 32 bytes.
        self.assertIn("80-byte", self.source())
        self.assertIn("size bound", self.source())
        self.assertIsNone(candidate.parse_tune_marker(
            b"1 5 5 " + b"x" * 200))
        with self.assertRaises(TypeError):
            candidate.parse_tune_marker(None)

    def test_the_surface_claims_no_channel_switch_or_timing_result(self):
        source = self.source()
        # The honesty boundary is stated, not implied.
        self.assertIn("NOT a channel-switch claim", source)
        self.assertIn("remain separate owner-authorized acceptance gates",
                      source)
        self.assertIn("marker READING is an IO gate", source)
        self.assertIn("SID=0 only together with TSID=0", source)

    def test_each_handoff_reports_fresh_decisions(self):
        handoff = candidate.ChannelHandoff()
        first = handoff.observe_owner_tune((11, 101, 55))
        first["changed"] = "tampered"
        first["program_epoch"] = 99
        second = handoff.observe_owner_tune((12, 102, 56))
        self.assertEqual(second, {"changed": True,
                                  "program_epoch": 2,
                                  "event": ("native_tv_tune", {
                                      "owner_epoch": 12,
                                      "service_id": 102,
                                      "transport_stream_id": 56,
                                      "program_epoch": 2})})

    def test_no_second_generation_counter_or_tuner_is_invented(self):
        # Exactly one epoch counter (the frozen program_epoch) exists; no
        # tune request, no extra tuner and no subtitle-UI fallback. Code
        # identifiers only: the docstrings legitimately reuse the frozen
        # vocabulary (e.g. "tune generation") for the owner's marker.
        tree = ast.parse(self.source())
        code_names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                code_names.add(node.id)
            elif isinstance(node, ast.Attribute):
                code_names.add(node.attr)
        for claim in ("generation", "tune_now", "switch_channel",
                      "subtitle_ui", "open_tuner", "second_epoch"):
            with self.subTest(claim=claim):
                self.assertNotIn(claim, code_names)
        increments = [node for node in ast.walk(tree)
                      if isinstance(node, ast.AugAssign)
                      and isinstance(node.target, ast.Attribute)
                      and node.target.attr == "program_epoch"
                      and isinstance(node.op, ast.Add)]
        self.assertEqual(len(increments), 2)


if __name__ == "__main__":
    unittest.main()
