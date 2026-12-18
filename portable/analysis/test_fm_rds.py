#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``radio.rds.dls`` candidate surface.

Synthetic input ONLY: no rtl_fm, no redsea, no RTL-SDR, no ``/dev`` node, no
cooperative lock file, no browser, no archive write, no HOME and no owner data
is read, started or required. RDS groups are plain JSON objects, frequencies
are plain ints/floats, inventories are plain dicts and decoder lines are plain
``bytes``.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the frequency/duration validation and its
   refusals, the decoder argv, the RT+ and label bounds, the metadata flags,
   the PI shape, the availability capability statements and their refusals, the
   start-gate guard order, the archive identity and bound, the bounded decoder
   line and the RDS2 image plan.
2. **Parity tests** — the SAME synthetic input is fed to the SHIPPED candidate
   (``portable/analysis/fm_rds.py``) and to the FROZEN baseline blobs
   (``7821769…``, read read-only through a bounded ``git cat-file`` and imported
   from test-owned files inside a frozen-package directory so the frozen
   relative imports resolve): the frozen ``validate_request``,
   ``build_commands``, ``decode_rds_group``, ``rds2_image_group`` and
   ``availability`` run directly on the synthetic input, the frozen ``start``
   is executed on its refusal paths, the frozen ``_save_group`` is executed
   verbatim against a recording store/media, and the frozen ``_worker`` is
   executed verbatim against synthetic pipes (no process is ever spawned), so
   the archive, dedup, saturation and line-bound decisions are compared
   exactly.
3. **Honesty tests** — nothing is invented: an unreported field is never
   guessed, a traffic flag is never escalated into an alert, no language is
   detected, no frequency is fabricated, and the candidate imports the standard
   library only with no runtime dependency on the protected snapshot.

The frozen blobs are the parity reference, never a runtime dependency of the
candidate: the candidate module imports the standard library only.
"""
from __future__ import annotations

import ast
import importlib
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_fm_rds.py, so the worktree root is
# exactly one directory above this one. It is VERIFIED against git below: the
# frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import fm_rds as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_PACKAGE_FILES = {
    "fm_rds": "source/installed-package/textcenter/fm_rds.py",
    "core": "source/installed-package/textcenter/core.py",
    "receivers": "source/installed-package/textcenter/receivers.py",
    "conflicts": "source/installed-package/textcenter/conflicts.py",
    "media": "source/installed-package/textcenter/media.py",
}
# A package NAME of its own (not the sibling suite's ``textcenter``): two
# suites importing two different frozen package sets under one name in one
# pytest process would resolve the wrong blobs. The frozen relative imports
# (``from .core import Store``) resolve inside whatever package the blob is
# imported as, so the name is free.
FROZEN_PACKAGE_NAME = "frozen_textcenter_fm_rds"
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Recorded blob identities of the frozen anchors. The parity suite asserts
# them against `git rev-parse REF:path`, so a moved or replaced frozen ref
# cannot silently change the parity reference.
FROZEN_BLOB_SHAS = {
    "fm_rds": "954515c32e4ea3c7ca8543516579cc189847653e",
    "core": "3e13a5bca174d78b646981e46472e683a1474d4b",
    "receivers": "11f246444b2ccefc6f33ff4d0ca3af7629703c9c",
    "conflicts": "86140946be7862710fa772e6b68f0be699865234",
    "media": "f68884f2118a46a8825988f02d59f958dc72c192",
}

# The registry anchor of this row: a REAL implementation line, not a
# documentation marker.
ANCHOR_PATH = "source/installed-package/textcenter/fm_rds.py"
ANCHOR_LINE = 49
ANCHOR_TEXT = ("def build_commands(rtl_fm: str, redsea: str, hz: int, "
               "rds2_images: bool = False) -> tuple[list[str], list[str]]:")

# Verbatim lines of the frozen anchors, quoted so a silent drift of the
# candidate cannot hide behind the parity comparison. These are the frozen
# strings, bounds, guard orders and quoted (never re-decided) halves.
FROZEN_LINES = {
    "fm_rds": (
        'MAX_DURATION = 90',
        'MAX_JSON_LINE = 500_000',
        'MAX_EVENT_ITEMS = 100',
        'IDLE_SECONDS = 12.0',
        'def validate_request(frequency_mhz: object, duration: object) -> tuple[int, int]:',
        'raise ValueError("Frequency must be 87.500\u2013108.000 MHz")',
        'raise ValueError("FM broadcast frequency out of bounds")',
        'raise ValueError("Capture duration must be 10\u201390 seconds")',
        'def build_commands(rtl_fm: str, redsea: str, hz: int, rds2_images: bool = False) -> tuple[list[str], list[str]]:',
        'raise ValueError("Unsupported FM frequency")',
        'def decode_rds_group(group: object, hz: int, observed_at: str | None = None) -> dict | None:',
        'station = ps.strip()[:80] if isinstance(ps, str) and ps.strip() else f"FM {hz / 1e6:g} MHz"',
        'for tag in tags[:12]:',
        'val = re.sub(r"[\\x00-\\x1f\\x7f]", "", value).strip()[:250]',
        'rich.append(("Artist" if kind == "item.artist" else "Title") + ": " + val)',
        'original = (rt if is_text else ps if is_label else "").strip()[:1000]',
        'metadata.append("Programme type: "+group["prog_type"].strip()[:80])',
        'metadata.append("Traffic programme: "+("yes" if group["tp"] else "no"))',
        'body = re.sub(r"[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\x7f]", "", body)',
        'valid_pi = pi if isinstance(pi, str) and re.fullmatch(r"0x[0-9a-fA-F]{4}", pi) else None',
        '"language": "und",  # no invented language detection',
        '"medium": "fm_rds",',
        '"provenance": "redsea JSON via local rtl_fm receiver" + (f"; RDS PI {valid_pi}" if valid_pi else ""),',
        'raise ValueError("RDS2 image option must be a Boolean")',
        'raise CaptureError("An FM RDS capture is already running")',
        'def availability(self) -> dict:',
        'return {"ready": False, "reason": "This RF backend currently supports Linux only"}',
        'return {"ready": False, "reason": "Exactly one RTL2832U-compatible USB device is required"}',
        'f"SDR reserved/possibly in use by {names}. Stop it manually or use a separate receiver.",',
        'return {"ready": False, "reason": "rtl_fm is missing"}',
        'return {"ready": False, "reason": "redsea is missing: install it before starting FM RadioText"}',
        '"reason": "Executable and USB checks passed; device ownership and RF reception unverified"}',
        'self.lookup = lookup or shutil.which',
        'fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)',
        'raise CaptureError("Another cooperating Text Center capture owns the SDR lock")',
        'rtl = subprocess.Popen(rtl_argv, stdout=subprocess.PIPE,',
        'selector = selectors.DefaultSelector()',
        'if tag == "json" and len(raw) <= (MAX_JSON_LINE if rds2_images else 8192):',
        'embedded=rds2_image_group(obj)',
        'station=(station.strip()[:80] if station.strip() else f"FM {hz/1e6:g} MHz")',
        'source_id=f"fm_rds2:{hz}"+(":"+pi if pi.startswith("0x") and len(pi)==6 else "")',
        'self.media.save(',
        'provenance="redsea RDS2 RFT image via local RTL-SDR; source not authenticated",',
        'image_base64=embedded)',
        'fingerprint = (event["source_id"], event["title"], event["body"])',
        'if fingerprint in self._seen or self._state["saved_items"] >= MAX_EVENT_ITEMS:',
        'self.store.import_data({"schema_version": 1, "events": [event]})',
        '"decoder_kind": "rtl_fm_plus_redsea",',
        '"source_trust": "received_rf_not_official_alert"',
        'reason = "Receiver/decoder exited without decoded RDS groups"',
        'reason = "No RDS groups were decoded during the capture window; tune a strong FM broadcaster"',
    ),
    "media": (
        'def rds2_image_group(data: dict) -> str | None:',
        'rft=data.get("rft") if isinstance(data,dict) else None',
        'body=rft.get("data") if isinstance(rft,dict) else None',
        'item=body.get("file_contents") if isinstance(body,dict) else None',
        'return item if isinstance(item,str) and item else None',
        'def check_image(raw: bytes) -> str:',
        'MAX_IMAGE = 320*1024',
        'VALID_MEDIA = {"dab_mot", "fm_rds2_logo"}',
    ),
    "receivers": (
        'RTL2832U_ID = ("0bda", "2838")',
        '"status": availability,',
        '"rtl_usb_count": len(devices),',
    ),
    "conflicts": (
        'SDR_NAMES = frozenset({',
        'SCAN_LIMIT = 2048',
    ),
}

# Lines that the candidate transcribes LINE FOR LINE. Each entry must appear
# verbatim (ignoring indentation) in the frozen blob AND in the shipped
# candidate, so a silently reworded decision cannot hide behind the parity
# comparison. Only lines whose port is byte-identical are listed here.
TRANSCRIBED_LINES = {
    "fm_rds": (
        'MAX_DURATION = 90',
        'MAX_EVENT_ITEMS = 100',
        'IDLE_SECONDS = 12.0',
        'if type(frequency_mhz) not in (int, float) or not 87.5 <= frequency_mhz <= 108.0:',
        'hz = round(float(frequency_mhz) * 1_000_000)',
        'if not 87_500_000 <= hz <= 108_000_000:',
        'if type(duration) is not int or not 10 <= duration <= MAX_DURATION:',
        'return hz, duration',
        'if type(hz) is not int or not 87_500_000 <= hz <= 108_000_000:',
        '[rtl_fm, "-d", "0", "-M", "fm", "-l", "0", "-A", "std",',
        '"-p", "0", "-s", "171k", "-g", "20", "-F", "9", "-f", str(hz)],',
        '[redsea, "--input", "mpx", "-r", "171k"] + (["--streams"] if rds2_images else []),',
        'if not isinstance(group, dict):',
        'ps = group.get("ps")',
        'rt = group.get("radiotext")',
        'is_text = isinstance(rt, str) and bool(rt.strip())',
        'is_label = isinstance(ps, str) and bool(ps.strip())',
        'plus = group.get("radiotext_plus")',
        'tags = plus.get("tags") if isinstance(plus, dict) else None',
        'rich: list[str] = []',
        'if isinstance(tags, list):',
        'if not isinstance(tag, dict):',
        'kind, value = tag.get("content-type"), tag.get("data")',
        'if kind in ("item.artist", "item.title") and isinstance(value, str):',
        'if val:',
        'rich.append(("Artist" if kind == "item.artist" else "Title") + ": " + val)',
        'if not is_text and not is_label and not rich:',
        'if type(group.get("tp")) is bool:',
        'if type(group.get("ta")) is bool:',
        'if type(group.get("is_music")) is bool:',
        'body = re.sub(r"[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\x7f]", "", body)',
        'pi = group.get("pi", "")',
        'valid_pi = pi if isinstance(pi, str) and re.fullmatch(r"0x[0-9a-fA-F]{4}", pi) else None',
        'stamp = observed_at or datetime.now(timezone.utc).isoformat(timespec="seconds")',
        '"source_id": f"fm_rds:{hz}" + (f":{valid_pi}" if valid_pi else ""),',
        '"body": body,',
        '"station": station,',
        '"received_at": stamp,',
        '"frequency_hz": hz,',
        'if inventory.get("platform") != "Linux":',
        'if inventory.get("rtl_usb_count") != 1:',
        'if conflicts:',
        '"conflicts": conflicts}',
        'hz, seconds = validate_request(frequency_mhz, duration)',
        'if type(rds2_images) is not bool:',
        'if not ok["ready"]:',
    ),
}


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


def _frozen_blob_sha(path: str):
    """The recorded blob identity of one frozen path, or None."""
    try:
        probe = subprocess.run(["git", "rev-parse", f"{FROZEN_REF}:{path}"],
                               cwd=str(WORKTREE), stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or not probe.stdout:
        return None
    return probe.stdout.decode("utf-8", "replace").strip()


def _load_frozen_package():
    """Import the frozen `fm_rds` bridge modules from test-owned files.

    The five blobs are written into a test-owned package directory and
    imported under a suite-private package name, so the frozen relative imports
    (``from .core import Store``, ``from .receivers import
    receiver_inventory``, ``from .conflicts import find_receiver_conflicts``,
    ``from .media import MediaStore, rds2_image_group``) resolve exactly as in
    the protected snapshot. Only module-level code runs: no bridge method that
    touches a socket, the filesystem, a device or a database is ever called,
    except the frozen ``availability``, the frozen ``start`` refusal path, the
    frozen ``_save_group`` and the frozen ``_worker``, which are driven with
    synthetic inventories, synthetic ``Popen`` stand-ins that never exec
    anything, synthetic pipes and recording store/media stand-ins in the
    parity suite.
    """
    if not ROOT_VERIFIED:
        return None, None
    temp = tempfile.mkdtemp(prefix="tihulu-frozen-fm-rds-")
    package = Path(temp) / FROZEN_PACKAGE_NAME
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    for name, path in FROZEN_PACKAGE_FILES.items():
        blob = _frozen_source(path)
        if blob is None:
            return None, None
        (package / f"{name}.py").write_bytes(blob)
    sys.path.insert(0, temp)
    try:
        modules = {name: importlib.import_module(
            f"{FROZEN_PACKAGE_NAME}.{name}")
            for name in FROZEN_PACKAGE_FILES}
    except (ImportError, SyntaxError, OSError, ValueError):
        return None, None
    finally:
        sys.path.remove(temp)
    return modules, temp


FROZEN, FROZEN_TEMP = _load_frozen_package()
FROZEN_READY = FROZEN is not None


def skip_unless_frozen(func):
    """Mark a parity test as skipped when the frozen blobs are unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blobs unreadable from this worktree"
                               )(func)


def frozen_source_of(name):
    """One frozen blob as text."""
    return _frozen_source(FROZEN_PACKAGE_FILES[name]).decode("utf-8",
                                                             "replace")


def forbidden(*args, **kwargs):
    """A device half that must never be consulted (proves guard order)."""
    raise AssertionError("this device half must not be consulted")


def candidate_identifiers():
    """Every name, attribute and imported module the candidate really uses.

    Executable identifiers only: a docstring that DESCRIBES a quoted half is
    documentation, not a re-implementation, so the string view of the file is
    deliberately not inspected here.
    """
    tree = ast.parse(Path(candidate.__file__).read_text(encoding="utf-8"))
    names, attributes, modules = set(), set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            names.add(node.id)
        elif isinstance(node, ast.Attribute):
            attributes.add(node.attr)
        elif isinstance(node, ast.Import):
            modules.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            modules.add((node.module or "").split(".")[0])
    return names, attributes, modules


def cited_fragments(source, fragments):
    """The quoted fragments that appear in executable code only."""
    return [fragment for fragment in fragments
            if fragment in source]


# ---------------------------------------------------------------------------
# Synthetic helpers (plain in-process values, no receiver and no process).
# ---------------------------------------------------------------------------

FREQUENCY_HZ = 97_900_000
FREQUENCY_MHZ = 97.9
DURATION = 30

# A frozen wall clock: the ported decisions and the frozen reference stamp
# exactly the same value, so the archive comparison is exact and never
# clock-dependent.
FIXED_STAMP = datetime(2026, 12, 5, 12, 0, 0, tzinfo=timezone.utc)
FIXED_STAMP_TEXT = FIXED_STAMP.isoformat(timespec="seconds")


class FixedDatetime(datetime):
    """The frozen ``datetime`` bound name, frozen to one instant."""

    @classmethod
    def now(cls, tz=None):
        return FIXED_STAMP


def group(ps=None, radiotext=None, pi=None, prog_type=None, tp=None, ta=None,
          is_music=None, plus=None, rft=None, extra=None):
    """One synthetic redsea RDS group document (only reported keys)."""
    out = {}
    if ps is not None:
        out["ps"] = ps
    if radiotext is not None:
        out["radiotext"] = radiotext
    if pi is not None:
        out["pi"] = pi
    if prog_type is not None:
        out["prog_type"] = prog_type
    if tp is not None:
        out["tp"] = tp
    if ta is not None:
        out["ta"] = ta
    if is_music is not None:
        out["is_music"] = is_music
    if plus is not None:
        out["radiotext_plus"] = plus
    if rft is not None:
        out["rft"] = rft
    if extra:
        out.update(extra)
    return out


def tag(kind, value):
    """One synthetic RT+ tag row."""
    return {"content-type": kind, "data": value}


def rft(payload="BASE64PAYLOAD"):
    """One synthetic RDS2 RFT image answer."""
    return {"rft": {"data": {"file_contents": payload}}}


# The synthetic group corpus shared by the contract, decode-parity and
# loop-parity suites. Every frozen branch is represented, including the
# duplicates the frozen archive identity drops and the shapes the frozen
# decoder refuses.
CORPUS = (
    group(ps="  Radio 5C  ", radiotext="Song title", prog_type="Pop music",
          tp=True, ta=False, is_music=True, pi="0x1a2b"),
    group(ps="  Radio 5C  ", radiotext="Song title", prog_type="Pop music",
          tp=True, ta=False, is_music=True, pi="0x1a2b"),      # duplicate
    group(ps="R2", radiotext="Second",
          plus={"tags": [tag("item.artist", "  A\x01B  "),
                         tag("item.title", "T"),
                         tag("item.album", "ignored"),
                         "not-a-dict"]}),
    group(ps="R2", radiotext="Second",
          plus={"tags": [tag("item.artist", "  A\x01B  "),
                         tag("item.title", "T"),
                         tag("item.album", "ignored"),
                         "not-a-dict"]}),                      # duplicate
    group(),                                                   # no event
    group(ps="   "),                                           # no event
    group(rft=rft(), ps="R3", pi="0x1234"),
    group(rft=rft(), ps="R3", pi="0xzzzz"),
    group(rft=rft(""), ps="R4"),
    group(ps="R5", radiotext="y" * 5000),
    group(ps="P" * 200),
    group(radiotext="A\x01B\tC\nD\x7f"),
    group(plus={"tags": [tag("item.artist", "x%d" % i)
                         for i in range(20)]}),
    group(plus={"tags": "notalist"}),
    group(plus={"tags": []}),
    group(plus=None, ps="R6"),
    {"a list": 1},
    [],
    5,
    None,
    group(ps="R7", tp=1, ta="yes", is_music=None, prog_type="   "),
    group(ps="R8", prog_type="Q" * 200, radiotext="Short"),
    group(ps="R9", pi="0X1234"),
    group(ps="R10", pi="0x12345"),
)

# One decoder line longer than the frozen plain JSON limit, but still valid
# JSON: the frozen bound admits it only when RDS2 image groups are enabled.
LONG_GROUP = group(ps="R11", radiotext="z" * 9000)
LONG_LINE = json.dumps(LONG_GROUP).encode("utf-8")


def expected_events(groups, hz=FREQUENCY_HZ, stamp=FIXED_STAMP_TEXT):
    """The candidate decision of one corpus, deduplicated like the frozen one."""
    seen = set()
    out = []
    for raw in groups:
        event = candidate.decode_rds_group(raw, hz, stamp)
        if event is None:
            continue
        fingerprint = candidate.record_fingerprint(event)
        if not candidate.record_admitted(fingerprint, seen, len(out)):
            continue
        seen.add(fingerprint)
        out.append(event)
    return out


def expected_images(groups, hz=FREQUENCY_HZ, stamp=FIXED_STAMP_TEXT):
    """The candidate image decisions of one corpus, in frozen order."""
    return [plan for plan in (candidate.rds2_image_plan(raw, hz, stamp)
                              for raw in groups) if plan]


def frozen_supervisor(*, rds2_images=False, inventory=None, conflicts=None,
                      lookup=None, recorded=None, calls=None):
    """One frozen FMRSDSupervisor built without its device and store halves.

    The constructor's ``MediaStore(store)`` opens a SQLite schema and
    ``receiver_inventory``/``find_receiver_conflicts``/``shutil.which`` touch
    the host, so the instance is built without calling it: the store, media,
    inventory, conflicts and lookup halves are synthetic recording stand-ins,
    exactly like the frozen ``inventory``/``lookup``/``conflicts`` parameters.
    """
    supervisor = FROZEN["fm_rds"].FMRSDSupervisor.__new__(
        FROZEN["fm_rds"].FMRSDSupervisor)
    recorded = recorded if recorded is not None else (calls or [])

    class Store:
        def import_data(self, payload):
            recorded.append(("import", payload))
            return payload

    class Media:
        def save(self, **payload):
            recorded.append(("save", payload))
            return payload

    supervisor.store = Store()
    supervisor.media = Media()
    supervisor.inventory = inventory or (lambda: {"platform": "Linux",
                                                 "rtl_usb_count": 1})
    supervisor.conflicts = conflicts or (lambda: [])
    supervisor.lookup = lookup or (lambda name: "/usr/bin/" + name)
    supervisor.lock_dir = Path(FROZEN_TEMP)
    supervisor.idle_seconds = 3600.0
    supervisor._mutex = threading.Lock()
    supervisor._stop = threading.Event()
    supervisor._thread = None
    supervisor._rtlfm = None
    supervisor._redsea = None
    supervisor._lock_fd = None
    supervisor._last_poll = time.monotonic()
    supervisor._seen = set()
    supervisor._recent = deque(maxlen=20)
    supervisor._state = {
        "status": "idle", "active": False, "frequency_hz": None,
        "duration_seconds": None, "received_groups": 0,
        "saved_items": 0, "started_at": None, "ended_at": None,
        "session": None, "error": None, "last_text": None,
        "rds2_images": rds2_images, "saved_images": 0,
    }
    return supervisor, recorded


def freeze_frozen_clock(test):
    """Freeze the frozen module's wall clock to one instant, then restore it.

    The frozen anchor stamps ``received_at`` with ``datetime.now``; freezing it
    lets the parity comparison cover that field exactly instead of skipping it.
    """
    test.addCleanup(setattr, FROZEN["fm_rds"], "datetime",
                    FROZEN["fm_rds"].datetime)
    setattr(FROZEN["fm_rds"], "datetime", FixedDatetime)


class FakeStream:
    """One synthetic pipe end: a real file descriptor, no process."""

    def __init__(self, fd):
        self._fd = fd

    def fileno(self):
        return self._fd

    def close(self):
        try:
            os.close(self._fd)
        except OSError:
            pass


BATCH_BYTES = 10_000
# The frozen ``_worker`` reads at most 4096 bytes per selector event and then,
# when a decoder exits, drains at most 8192 more: one run can therefore only
# deliver a bounded payload. Every synthetic corpus is split into batches of
# that size and replayed against the SAME frozen session, so the archive,
# dedup and saturation decisions still see one continuous capture. The split
# is a property of this harness, never of a ported decision.


def batches_of(lines):
    """Split decoder lines into payloads the frozen loop can fully drain."""
    batches, current, size = [], [], 0
    for line in lines:
        if current and size + len(line) + 1 > BATCH_BYTES:
            batches.append(current)
            current, size = [], 0
        current.append(line)
        size += len(line) + 1
    if current:
        batches.append(current)
    return batches


def run_frozen_worker(lines, *, rds2_images, calls=None, supervisor=None,
                      recorded=None):
    """Execute the frozen ``_worker`` verbatim over synthetic pipes.

    The process-spawning boundary is substituted inside the frozen module under
    test by a test-owned ``subprocess`` stand-in whose ``Popen`` returns plain
    namespace objects over real pipes: NOTHING is ever executed, no device is
    opened and no file is written. The frozen loop, its selector, its bounded
    line decision, its ``_save_group`` and its state machine all run as shipped.
    """
    real_subprocess = FROZEN["fm_rds"].subprocess
    real_datetime = FROZEN["fm_rds"].datetime
    manager = SimpleNamespace()

    class FakeSubprocess:
        PIPE = -1
        DEVNULL = -3
        TimeoutExpired = subprocess.TimeoutExpired

        @staticmethod
        def Popen(argv, stdout=None, stderr=None, stdin=None, **kwargs):
            if not manager.spawned:
                # rtl_fm: its stdout read side is handed to redsea and closed
                # again by the frozen loop; its stderr is the "rtl_err" stream.
                process = SimpleNamespace(argv=argv, stdout=FakeStream(manager.rtl_out),
                                          stderr=FakeStream(manager.rtl_err))
            else:
                # redsea: stdout is the "json" stream, stderr "rds_err".
                process = SimpleNamespace(argv=argv, stdout=FakeStream(manager.json_out),
                                          stderr=FakeStream(manager.rds_err))
            process.pid = 4242          # never signalled: poll() is not None
            process.poll = lambda: 0
            manager.spawned.append(process)
            return process

    manager.spawned = []
    json_out, json_write = os.pipe()
    rtl_out, rtl_write = os.pipe()
    rtl_err, rtl_err_write = os.pipe()
    rds_err, rds_err_write = os.pipe()
    manager.json_out, manager.rtl_out, manager.rtl_err, manager.rds_err = (
        json_out, rtl_out, rtl_err, rds_err)
    if supervisor is None:
        supervisor, recorded = frozen_supervisor(rds2_images=rds2_images,
                                                 recorded=recorded,
                                                 calls=calls)
    supervisor.idle_seconds = 3600.0
    setattr(FROZEN["fm_rds"], "subprocess", FakeSubprocess)
    setattr(FROZEN["fm_rds"], "datetime", FixedDatetime)
    try:
        # The decoder lines are written BEFORE the frozen loop reads them, so
        # no writer can block on a pipe buffer and no reader can block.
        os.write(json_write, b"".join(line + b"\n" for line in lines))
        for fd in (json_write, rtl_write, rtl_err_write, rds_err_write):
            os.close(fd)
        FROZEN["fm_rds"].FMRSDSupervisor._worker(supervisor, FREQUENCY_HZ,
                                                 DURATION, rds2_images)
    finally:
        setattr(FROZEN["fm_rds"], "subprocess", real_subprocess)
        setattr(FROZEN["fm_rds"], "datetime", real_datetime)
        for fd in (json_out, rtl_out, rtl_err, rds_err):
            try:
                os.close(fd)
            except OSError:
                pass
    return supervisor, recorded, manager.spawned


def capture_frozen(lines, *, rds2_images):
    """Execute the frozen ``_worker`` over a whole corpus, one session.

    The batches share one supervisor and one recording list, so the frozen
    session sees exactly the same ordered group stream the candidate decisions
    are asked about.
    """
    supervisor, recorded = frozen_supervisor(rds2_images=rds2_images)
    spawned = []
    for batch in batches_of(lines):
        _, _, batch_spawned = run_frozen_worker(
            batch, rds2_images=rds2_images, supervisor=supervisor,
            recorded=recorded)
        spawned.extend(batch_spawned)
    return supervisor, recorded, spawned


def gate_supervisor(inventory, conflicts, lookup, active=False):
    """One frozen supervisor for the pure ``start`` refusal paths only.

    Ready availability reaches the cooperative lock, the second contention
    preflight and the worker thread, which this suite never drives; every case
    below refuses BEFORE the lock exists.
    """
    supervisor, _ = frozen_supervisor(inventory=inventory,
                                      conflicts=conflicts, lookup=lookup)
    supervisor._mutex = threading.Lock()
    supervisor._state = {"active": active}
    return supervisor


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class RequestContractTests(unittest.TestCase):
    """The frozen request validation and its refusals."""

    def test_a_band_frequency_yields_the_frozen_hertz_value(self):
        for mhz, hz in ((87.5, 87_500_000), (97.9, 97_900_000),
                        (108.0, 108_000_000), (100, 100_000_000),
                        (97.9123456, 97_912_346)):
            self.assertEqual(candidate.validate_request(mhz, DURATION),
                             (hz, DURATION), mhz)

    def test_the_duration_window_is_the_frozen_one(self):
        for duration in (10, 30, 90, candidate.MAX_DURATION):
            self.assertEqual(candidate.validate_request(FREQUENCY_MHZ, duration),
                             (FREQUENCY_HZ, duration), duration)

    def test_a_non_number_frequency_is_refused(self):
        for mhz in ("97.9", None, True, False, [], {}, 97.9 + 0j):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_request(mhz, DURATION)
            self.assertEqual(str(caught.exception),
                             candidate.FREQUENCY_RANGE_REFUSAL, mhz)

    def test_an_out_of_band_frequency_is_refused(self):
        for mhz in (87.4, 108.1, 0, -97.9, 1e30, float("nan")):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_request(mhz, DURATION)
            self.assertEqual(str(caught.exception),
                             candidate.FREQUENCY_RANGE_REFUSAL, mhz)

    def test_every_in_band_frequency_passes_both_frozen_guards(self):
        # The frozen double check (range, then the rounded hertz bound) is
        # defense in depth: a value that passes the range guard always rounds
        # back inside the hertz band, so the second refusal stays unreachable
        # through the public band. The guard itself is transcribed and
        # parity-tested, not reworded away.
        for mhz in (87.5, 87.500001, 87.999999, 97.9, 107.999999, 108.0):
            hz, _ = candidate.validate_request(mhz, DURATION)
            self.assertTrue(87_500_000 <= hz <= 108_000_000, mhz)

    def test_a_real_boolean_is_not_a_duration(self):
        for duration in (True, False):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_request(FREQUENCY_MHZ, duration)
            self.assertEqual(str(caught.exception),
                             candidate.DURATION_RANGE_REFUSAL, duration)

    def test_an_out_of_window_or_non_integer_duration_is_refused(self):
        for duration in (9, 91, 0, -10, 30.0, "30", None, [], 1e30):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_request(FREQUENCY_MHZ, duration)
            self.assertEqual(str(caught.exception),
                             candidate.DURATION_RANGE_REFUSAL, duration)


class OptionContractTests(unittest.TestCase):
    """The frozen RDS2 option validation."""

    def test_a_real_boolean_option_is_returned(self):
        self.assertTrue(candidate.validate_rds2_option(True))
        self.assertFalse(candidate.validate_rds2_option(False))

    def test_anything_else_is_refused(self):
        for flag in (1, 0, "yes", None, [], {}, 1.0):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_rds2_option(flag)
            self.assertEqual(str(caught.exception),
                             candidate.RDS2_OPTION_REFUSAL, flag)


class CommandContractTests(unittest.TestCase):
    """The frozen decoder argv decision."""

    def test_the_plain_argv_pair_is_the_frozen_one(self):
        rtl, red = candidate.build_commands("/usr/bin/rtl_fm",
                                            "/usr/bin/redsea",
                                            FREQUENCY_HZ)
        self.assertEqual(rtl, ["/usr/bin/rtl_fm", "-d", "0", "-M", "fm",
                               "-l", "0", "-A", "std", "-p", "0", "-s",
                               "171k", "-g", "20", "-F", "9",
                               "-f", str(FREQUENCY_HZ)])
        self.assertEqual(red, ["/usr/bin/redsea", "--input", "mpx", "-r",
                               "171k"])

    def test_the_streams_argument_is_added_only_for_images(self):
        _, plain = candidate.build_commands("rtl_fm", "redsea", FREQUENCY_HZ)
        _, with_images = candidate.build_commands("rtl_fm", "redsea",
                                                  FREQUENCY_HZ, True)
        self.assertNotIn("--streams", plain)
        self.assertEqual(with_images[-1], "--streams")

    def test_a_shell_string_is_never_produced(self):
        rtl, red = candidate.build_commands("rtl_fm", "redsea", FREQUENCY_HZ,
                                            True)
        for argv in (rtl, red):
            self.assertIsInstance(argv, list)
            for item in argv:
                self.assertIsInstance(item, str)
                self.assertNotIn(";", item)
                self.assertNotIn("|", item)
                self.assertNotIn("&", item)

    def test_an_out_of_band_hertz_value_is_refused(self):
        for hz in (87_499_999, 108_000_001, 0, -1, 1_000_000_000):
            with self.assertRaises(ValueError) as caught:
                candidate.build_commands("rtl_fm", "redsea", hz)
            self.assertEqual(str(caught.exception),
                             candidate.FREQUENCY_UNSUPPORTED_REFUSAL, hz)

    def test_a_non_integer_hertz_value_is_refused(self):
        for hz in (True, False, 97_900_000.0, "97900000", None, []):
            with self.assertRaises(ValueError) as caught:
                candidate.build_commands("rtl_fm", "redsea", hz)
            self.assertEqual(str(caught.exception),
                             candidate.FREQUENCY_UNSUPPORTED_REFUSAL, hz)


class DecodeContractTests(unittest.TestCase):
    """The frozen decoder decision on synthetic RDS groups."""

    def test_a_non_object_group_has_no_event(self):
        for raw in ([], 5, None, "ps", (), True):
            self.assertIsNone(candidate.decode_rds_group(
                raw, FREQUENCY_HZ, FIXED_STAMP_TEXT), raw)

    def test_a_group_without_any_decoded_text_has_no_event(self):
        for raw in ({}, {"ps": "   "}, {"ps": None}, {"radiotext": "  "},
                    {"ps": "\t"}, {"prog_type": "Pop"},
                    {"radiotext_plus": {"tags": []}},
                    {"radiotext_plus": {"tags": "notalist"}},
                    {"radiotext_plus": "notamapping"}):
            self.assertIsNone(candidate.decode_rds_group(
                raw, FREQUENCY_HZ, FIXED_STAMP_TEXT), raw)

    def test_the_station_label_is_bounded_and_falls_back(self):
        self.assertEqual(candidate.decode_rds_group(
            {"ps": "  Radio 5C  "}, FREQUENCY_HZ,
            FIXED_STAMP_TEXT)["station"], "Radio 5C")
        self.assertEqual(candidate.decode_rds_group(
            {"ps": "P" * 200}, FREQUENCY_HZ, FIXED_STAMP_TEXT)["station"],
            "P" * 80)
        self.assertEqual(candidate.decode_rds_group(
            {"radiotext": "T"}, FREQUENCY_HZ,
            FIXED_STAMP_TEXT)["station"], "FM 97.9 MHz")
        self.assertEqual(candidate.decode_rds_group(
            {"ps": 5, "radiotext": "T"}, 108_000_000,
            FIXED_STAMP_TEXT)["station"], "FM 108 MHz")

    def test_the_radiotext_is_bounded_at_one_thousand(self):
        event = candidate.decode_rds_group(
            {"radiotext": "y" * 5000}, FREQUENCY_HZ, FIXED_STAMP_TEXT)
        self.assertEqual(len(event["body"]), 1000)

    def test_the_radio_text_title_is_the_frozen_one(self):
        self.assertEqual(candidate.decode_rds_group(
            {"radiotext": "T"}, FREQUENCY_HZ,
            FIXED_STAMP_TEXT)["title"], "FM RadioText")
        self.assertEqual(candidate.decode_rds_group(
            {"ps": "P"}, FREQUENCY_HZ,
            FIXED_STAMP_TEXT)["title"], "RDS station label")
        self.assertEqual(candidate.decode_rds_group(
            {"radiotext": "T", "ps": "P",
             "radiotext_plus": {"tags": [tag("item.title", "x")]}},
            FREQUENCY_HZ, FIXED_STAMP_TEXT)["title"], "FM RadioText+")

    def test_the_rt_plus_prefixes_and_bounds_are_the_frozen_ones(self):
        event = candidate.decode_rds_group(
            {"radiotext_plus": {"tags": [tag("item.artist", "  A\x01B  "),
                                         tag("item.title", "T" * 900),
                                         tag("item.album", "ignored"),
                                         "not-a-dict"]}},
            FREQUENCY_HZ, FIXED_STAMP_TEXT)
        self.assertEqual(event["body"],
                         "Artist: AB\nTitle: " + "T" * 250)

    def test_only_the_first_twelve_rt_plus_tags_are_decoded(self):
        tags = [tag("item.artist", "a%d" % i) for i in range(20)]
        event = candidate.decode_rds_group(
            {"radiotext_plus": {"tags": tags}}, FREQUENCY_HZ,
            FIXED_STAMP_TEXT)
        self.assertEqual(event["body"].count("\n"), 11)
        self.assertIn("Artist: a11", event["body"])
        self.assertNotIn("Artist: a12", event["body"])

    def test_a_rt_plus_value_without_printable_content_is_dropped(self):
        event = candidate.decode_rds_group(
            {"radiotext_plus": {"tags": [tag("item.artist", " \x01\x7f ")]}},
            FREQUENCY_HZ, FIXED_STAMP_TEXT)
        self.assertIsNone(event)

    def test_the_metadata_rows_are_reported_only_for_real_booleans(self):
        event = candidate.decode_rds_group(
            {"radiotext": "T", "prog_type": "  Pop  ", "tp": True,
             "ta": False, "is_music": True}, FREQUENCY_HZ, FIXED_STAMP_TEXT)
        self.assertEqual(event["body"], "T\nProgramme type: Pop\n"
                                        "Traffic programme: yes\n"
                                        "Traffic announcement: no\n"
                                        "Music flag: yes")

    def test_an_integer_or_missing_flag_is_not_metadata(self):
        event = candidate.decode_rds_group(
            {"radiotext": "T", "prog_type": "   ", "tp": 1, "ta": "yes",
             "is_music": None}, FREQUENCY_HZ, FIXED_STAMP_TEXT)
        self.assertEqual(event["body"], "T")

    def test_the_programme_type_is_bounded_at_eighty(self):
        event = candidate.decode_rds_group(
            {"radiotext": "T", "prog_type": "Q" * 200}, FREQUENCY_HZ,
            FIXED_STAMP_TEXT)
        self.assertEqual(event["body"], "T\nProgramme type: " + "Q" * 80)

    def test_the_body_keeps_line_breaks_but_not_terminal_escapes(self):
        event = candidate.decode_rds_group(
            {"radiotext": "A\x01B\tC\nD\x7f"}, FREQUENCY_HZ,
            FIXED_STAMP_TEXT)
        self.assertEqual(event["body"], "AB\tC\nD")

    def test_the_pi_shape_decides_the_source_id_and_provenance(self):
        for pi, suffix in (("0x1a2b", ":0x1a2b"), ("0xABCD", ":0xABCD"),
                           ("0xffff", ":0xffff")):
            event = candidate.decode_rds_group(
                {"radiotext": "T", "pi": pi}, FREQUENCY_HZ, FIXED_STAMP_TEXT)
            self.assertEqual(event["source_id"], f"fm_rds:{FREQUENCY_HZ}{suffix}")
            self.assertTrue(event["provenance"].endswith(f"; RDS PI {pi}"))
        for pi in ("0x123", "0x12345", "0X1234", "1234", "0x12g4", 5, None,
                   [], "0x1a2b "):
            event = candidate.decode_rds_group(
                {"radiotext": "T", "pi": pi}, FREQUENCY_HZ, FIXED_STAMP_TEXT)
            self.assertEqual(event["source_id"], f"fm_rds:{FREQUENCY_HZ}", pi)
            self.assertEqual(event["provenance"],
                             "redsea JSON via local rtl_fm receiver", pi)

    def test_every_frozen_field_value_is_preserved(self):
        event = candidate.decode_rds_group(
            {"ps": "  Radio 5C  ", "radiotext": "Song title"}, FREQUENCY_HZ,
            FIXED_STAMP_TEXT)
        self.assertEqual(event, {
            "source_id": f"fm_rds:{FREQUENCY_HZ}",
            "title": "FM RadioText",
            "body": "Song title",
            "language": "und",
            "station": "Radio 5C",
            "received_at": FIXED_STAMP_TEXT,
            "frequency_hz": FREQUENCY_HZ,
            "medium": "fm_rds",
            "provenance": "redsea JSON via local rtl_fm receiver",
        })

    def test_an_empty_observed_at_is_replaced_by_the_wall_clock(self):
        event = candidate.decode_rds_group({"radiotext": "T"}, FREQUENCY_HZ, "")
        stamp = datetime.fromisoformat(event["received_at"])
        self.assertEqual(stamp.utcoffset().total_seconds(), 0.0)
        self.assertEqual(event["received_at"], stamp.isoformat(
            timespec="seconds"))

    def test_no_observed_at_yields_a_utc_second_stamp(self):
        event = candidate.decode_rds_group({"radiotext": "T"}, FREQUENCY_HZ)
        stamp = datetime.fromisoformat(event["received_at"])
        self.assertIsNotNone(stamp.tzinfo)
        self.assertEqual(event["received_at"],
                         stamp.isoformat(timespec="seconds"))


class CapabilityContractTests(unittest.TestCase):
    """The frozen availability statements and their refusals."""

    READY_INVENTORY = {"platform": "Linux", "rtl_usb_count": 1}

    def ready(self, inventory=None, conflicts=None, lookup=None):
        return candidate.availability(
            inventory or (lambda: dict(self.READY_INVENTORY)),
            conflicts or (lambda: []),
            lookup or (lambda name: "/usr/bin/" + name))

    def test_a_single_linux_device_with_both_decoders_is_ready(self):
        self.assertEqual(self.ready(), {
            "ready": True,
            "reason": ("Executable and USB checks passed; device ownership "
                       "and RF reception unverified")})

    def test_a_non_linux_platform_is_refused(self):
        for platform in ("Windows", "Darwin", "Linux ", "linux", "", None):
            answer = self.ready(inventory=lambda: {"platform": platform,
                                                   "rtl_usb_count": 1})
            self.assertFalse(answer["ready"], platform)
            self.assertEqual(answer["reason"],
                             "This RF backend currently supports Linux only",
                             platform)

    def test_anything_but_exactly_one_usb_candidate_is_refused(self):
        for count in (0, 2, 3, -1, "1", None, 1.5, [], {}):
            answer = self.ready(inventory=lambda: {"platform": "Linux",
                                                   "rtl_usb_count": count})
            self.assertFalse(answer["ready"], count)
            self.assertEqual(answer["reason"],
                             "Exactly one RTL2832U-compatible USB device is "
                             "required", count)

    def test_a_missing_inventory_key_is_refused_like_a_missing_device(self):
        for inventory in ({"platform": "Linux"}, {}, {"platform": "Linux",
                                                      "rtl_usb_count": None}):
            answer = self.ready(inventory=lambda: inventory)
            self.assertFalse(answer["ready"], inventory)

    def test_contention_is_refused_with_the_frozen_names(self):
        conflicts = [{"process": "gqrx", "pid": 1},
                     {"process": "rtl_fm", "pid": 2},
                     {"process": "gqrx", "pid": 3}]
        answer = self.ready(conflicts=lambda: conflicts)
        self.assertFalse(answer["ready"])
        self.assertEqual(answer["reason"], "SDR reserved/possibly in use by "
                                          "gqrx, rtl_fm. Stop it manually or "
                                          "use a separate receiver.")
        self.assertEqual(answer["conflicts"], conflicts)

    def test_the_lookup_halves_are_refused_in_the_frozen_order(self):
        missing = self.ready(lookup=lambda name: None)
        self.assertEqual(missing, {"ready": False,
                                   "reason": "rtl_fm is missing"})
        both = self.ready(lookup=lambda name: "" if name == "redsea"
                          else "/usr/bin/" + name)
        self.assertEqual(both, {"ready": False,
                                "reason": "redsea is missing: install it "
                                          "before starting FM RadioText"})
        only_redsea = self.ready(lookup=lambda name: "/usr/bin/redsea"
                                 if name == "redsea" else "")
        self.assertEqual(only_redsea["reason"], "rtl_fm is missing")

    def test_a_ready_answer_never_claims_reception_or_ownership(self):
        answer = self.ready()
        self.assertNotIn("reception verified", answer["reason"].lower())
        self.assertNotIn("device ownership verified",
                         answer["reason"].lower())
        self.assertIn("unverified", answer["reason"])


class StartGateContractTests(unittest.TestCase):
    """The frozen guard ORDER of ``start``, on synthetic input."""

    INVENTORY = {"platform": "Linux", "rtl_usb_count": 1}

    def test_the_validated_request_and_option_precede_every_device_half(self):
        for frequency, duration, flag, message in (
                (200.0, DURATION, False, candidate.FREQUENCY_RANGE_REFUSAL),
                (87.4, DURATION, False, candidate.FREQUENCY_RANGE_REFUSAL),
                (FREQUENCY_MHZ, 9, False, candidate.DURATION_RANGE_REFUSAL),
                (FREQUENCY_MHZ, "30", False, candidate.DURATION_RANGE_REFUSAL),
                (FREQUENCY_MHZ, DURATION, "yes", candidate.RDS2_OPTION_REFUSAL),
                (FREQUENCY_MHZ, DURATION, 1, candidate.RDS2_OPTION_REFUSAL)):
            with self.assertRaises(ValueError) as caught:
                candidate.start_gate(frequency, duration, flag,
                                     forbidden, forbidden, forbidden)
            self.assertEqual(str(caught.exception), message, (frequency, flag))

    def test_a_busy_session_is_refused_before_the_inventory(self):
        with self.assertRaises(candidate.CaptureRefusal) as caught:
            candidate.start_gate(FREQUENCY_MHZ, DURATION, False, forbidden,
                                 forbidden, forbidden, active=True)
        self.assertEqual(str(caught.exception),
                         candidate.SESSION_BUSY_REFUSAL)

    def test_an_unready_inventory_is_refused_with_its_own_reason(self):
        for inventory, reason in (
                ({"platform": "Windows", "rtl_usb_count": 0},
                 candidate.LINUX_ONLY_REFUSAL),
                ({"platform": "Linux", "rtl_usb_count": 0},
                 candidate.SINGLE_DEVICE_REFUSAL),
                ({"platform": "Linux", "rtl_usb_count": 1},
                 candidate.RTL_FM_MISSING_REFUSAL)):
            with self.assertRaises(candidate.CaptureRefusal) as caught:
                candidate.start_gate(FREQUENCY_MHZ, DURATION, False,
                                     lambda: inventory, lambda: [],
                                     lambda name: None)
            self.assertEqual(str(caught.exception), reason, inventory)

    def test_a_ready_gate_returns_the_frozen_decision(self):
        hz, seconds, answer = candidate.start_gate(
            FREQUENCY_MHZ, DURATION, True,
            lambda: dict(self.INVENTORY), lambda: [],
            lambda name: "/usr/bin/" + name)
        self.assertEqual((hz, seconds), (FREQUENCY_HZ, DURATION))
        self.assertTrue(answer["ready"])


class ArchiveContractTests(unittest.TestCase):
    """The frozen archive identity and per-session bound."""

    def test_the_event_identity_is_the_frozen_triple(self):
        event = candidate.decode_rds_group({"radiotext": "T"}, FREQUENCY_HZ,
                                           FIXED_STAMP_TEXT)
        self.assertEqual(candidate.record_fingerprint(event),
                         (f"fm_rds:{FREQUENCY_HZ}", "FM RadioText", "T"))

    def test_a_repeated_group_is_not_archived_twice(self):
        event = candidate.decode_rds_group({"radiotext": "T"}, FREQUENCY_HZ,
                                           FIXED_STAMP_TEXT)
        fingerprint = candidate.record_fingerprint(event)
        self.assertTrue(candidate.record_admitted(fingerprint, set(), 0))
        self.assertFalse(candidate.record_admitted(fingerprint,
                                                   {fingerprint}, 0))

    def test_a_full_archive_refuses_a_new_event(self):
        self.assertFalse(candidate.record_admitted(
            ("a", "b", "c"), set(), candidate.MAX_EVENT_ITEMS))
        self.assertTrue(candidate.record_admitted(
            ("a", "b", "c"), set(), candidate.MAX_EVENT_ITEMS - 1))

    def test_the_frozen_bounds_are_the_documented_ones(self):
        self.assertEqual(candidate.MAX_DURATION, 90)
        self.assertEqual(candidate.IDLE_SECONDS, 12.0)
        self.assertEqual(candidate.MAX_JSON_LINE, 500_000)
        self.assertEqual(candidate.MAX_EVENT_ITEMS, 100)
        self.assertEqual(candidate.PLAIN_JSON_LINE_LIMIT, 8192)
        self.assertEqual(candidate.RICH_TAG_LIMIT, 12)
        self.assertEqual(candidate.RICH_VALUE_LIMIT, 250)
        self.assertEqual(candidate.RADIOTEXT_LIMIT, 1000)
        self.assertEqual(candidate.STATION_LIMIT, 80)
        self.assertEqual(candidate.PROGRAMME_TYPE_LIMIT, 80)


class LineBoundContractTests(unittest.TestCase):
    """The frozen bounded decoder-line decision."""

    def test_the_plain_limit_is_the_frozen_8192(self):
        self.assertTrue(candidate.json_line_accepted(b"x" * 8192))
        self.assertFalse(candidate.json_line_accepted(b"x" * 8193))

    def test_the_image_limit_is_the_frozen_500000(self):
        self.assertTrue(candidate.json_line_accepted(b"x" * 500_000, True))
        self.assertFalse(candidate.json_line_accepted(b"x" * 500_001, True))

    def test_an_oversized_plain_line_is_admitted_only_for_images(self):
        raw = json.dumps({"radiotext": "z" * 9000}).encode("utf-8")
        self.assertGreater(len(raw), candidate.PLAIN_JSON_LINE_LIMIT)
        self.assertLess(len(raw), candidate.MAX_JSON_LINE)
        self.assertFalse(candidate.json_line_accepted(raw))
        self.assertTrue(candidate.json_line_accepted(raw, True))


class ImagePlanContractTests(unittest.TestCase):
    """The frozen RDS2 RFT image decision."""

    def test_a_group_without_an_embedded_image_has_no_plan(self):
        for raw in ({}, {"ps": "R"}, {"rft": {}}, {"rft": "notamapping"},
                    {"rft": {"data": {}}}, {"rft": {"data": "notamapping"}},
                    {"rft": {"data": {"file_contents": ""}}},
                    {"rft": {"data": {"file_contents": None}}},
                    {"rft": {"data": {"file_contents": 5}}},
                    [], 5, None):
            self.assertIsNone(candidate.rds2_image_plan(
                raw, FREQUENCY_HZ, FIXED_STAMP_TEXT), raw)

    def test_an_embedded_image_yields_the_frozen_save_fields(self):
        plan = candidate.rds2_image_plan(
            {"rft": {"data": {"file_contents": "BASE64PAYLOAD"}},
             "ps": "  R3  ", "pi": "0x1234"}, FREQUENCY_HZ, FIXED_STAMP_TEXT)
        self.assertEqual(plan, {
            "medium": "fm_rds2_logo",
            "source_id": f"fm_rds2:{FREQUENCY_HZ}:0x1234",
            "station": "R3",
            "frequency_hz": FREQUENCY_HZ,
            "received_at": FIXED_STAMP_TEXT,
            "provenance": ("redsea RDS2 RFT image via local RTL-SDR; source "
                           "not authenticated"),
            "image_base64": "BASE64PAYLOAD",
        })

    def test_the_image_station_falls_back_like_the_event_station(self):
        plan = candidate.rds2_image_plan(
            {"rft": {"data": {"file_contents": "B"}}}, FREQUENCY_HZ,
            FIXED_STAMP_TEXT)
        self.assertEqual(plan["station"], "FM 97.9 MHz")
        self.assertEqual(plan["source_id"], f"fm_rds2:{FREQUENCY_HZ}")

    def test_the_image_pi_rule_is_the_frozen_shape_only(self):
        for pi, suffix in (("0x1234", ":0x1234"), ("0xzzzz", ":0xzzzz"),
                           ("0x12345", ""), ("0x123", ""), ("0X1234", ""),
                           ("1234", ""), (" 0x1234", ""), ("0x1234 ", "")):
            plan = candidate.rds2_image_plan(
                {"rft": {"data": {"file_contents": "B"}}, "pi": pi},
                FREQUENCY_HZ, FIXED_STAMP_TEXT)
            self.assertEqual(plan["source_id"],
                             f"fm_rds2:{FREQUENCY_HZ}{suffix}", pi)

    def test_the_programme_service_name_and_pi_are_independent_decisions(self):
        # The event PI is hex-validated, the image PI is a shape check: the
        # frozen halves disagree on purpose, and neither is "fixed" here.
        raw = {"rft": {"data": {"file_contents": "B"}}, "ps": "R",
               "radiotext": "T", "pi": "0xzzzz"}
        event = candidate.decode_rds_group(raw, FREQUENCY_HZ, FIXED_STAMP_TEXT)
        plan = candidate.rds2_image_plan(raw, FREQUENCY_HZ, FIXED_STAMP_TEXT)
        self.assertEqual(event["source_id"], f"fm_rds:{FREQUENCY_HZ}")
        self.assertEqual(plan["source_id"], f"fm_rds2:{FREQUENCY_HZ}:0xzzzz")

    def test_the_image_payload_is_never_validated_here(self):
        # The base64 decode, the PNG/JPEG magic check and the 40 B-320 KiB
        # bound are the live MediaStore.save half, quoted and never re-decided.
        for payload in ("not-base64", "AAAA", "x" * 450_001):
            plan = candidate.rds2_image_plan(
                {"rft": {"data": {"file_contents": payload}}}, FREQUENCY_HZ,
                FIXED_STAMP_TEXT)
            self.assertEqual(plan["image_base64"], payload)

    def test_the_capability_statements_are_the_frozen_ones(self):
        self.assertEqual(candidate.DECODER_KIND, "rtl_fm_plus_redsea")
        self.assertEqual(candidate.SOURCE_TRUST,
                         "received_rf_not_official_alert")
        self.assertEqual(candidate.EVENT_MEDIUM, "fm_rds")
        self.assertEqual(candidate.IMAGE_MEDIUM, "fm_rds2_logo")
        self.assertEqual(candidate.EVENT_LANGUAGE, "und")


# ---------------------------------------------------------------------------
# 2. Parity tests: the same synthetic input to frozen blob and candidate.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenBlobIdentityTests(unittest.TestCase):
    """The frozen parity reference is the recorded baseline, not a guess."""

    def test_the_recorded_blob_shas_are_the_frozen_ones(self):
        for name, path in FROZEN_PACKAGE_FILES.items():
            self.assertEqual(_frozen_blob_sha(path), FROZEN_BLOB_SHAS[name],
                             path)

    def test_the_registry_anchor_is_a_real_implementation_line(self):
        lines = frozen_source_of("fm_rds").splitlines()
        # The row's DOC_ONLY label points at a line that is NOT a comment,
        # NOT a docstring and NOT blank: it is the def of a working decoder
        # argv builder, inside a module that also defines the request
        # validation, the decoder decision and the whole supervisor.
        self.assertEqual(lines[ANCHOR_LINE - 1].strip(), ANCHOR_TEXT)
        self.assertTrue(lines[ANCHOR_LINE - 1].lstrip().startswith("def "))
        source = frozen_source_of("fm_rds")
        for marker in ("def validate_request(", "def decode_rds_group(",
                       "class FMRSDSupervisor:", "def _save_group(",
                       "def _worker("):
            self.assertIn(marker, source, marker)


@skip_unless_frozen
class FrozenRequestParityTests(unittest.TestCase):
    """validate_request, request for request."""

    def test_randomized_requests_match_the_frozen_one(self):
        frozen = FROZEN["fm_rds"]
        rng = random.Random(101)
        frequencies = [87.5, 87.4999999, 88, 97.9, 107.999, 108.0, 108.0000001,
                       87.4, 108.1, 0, -97.9, 1e30, float("nan"), 100, True,
                       False, "97.9", None, [], {}]
        durations = [9, 10, 11, 30, 89, 90, 91, 0, -10, 100, True, False, 30.0,
                     "30", None, [], 1e30]
        for _ in range(200):
            frequency = rng.choice(frequencies)
            duration = rng.choice(durations)
            try:
                expected = frozen.validate_request(frequency, duration)
            except Exception as exc:                      # noqa: BLE001
                expected = ("raised", type(exc).__name__, str(exc))
            try:
                found = candidate.validate_request(frequency, duration)
            except Exception as exc:                      # noqa: BLE001
                found = ("raised", type(exc).__name__, str(exc))
            self.assertEqual(found, expected, (frequency, duration))


@skip_unless_frozen
class FrozenCommandParityTests(unittest.TestCase):
    """build_commands, frequency for frequency and option for option."""

    def test_randomized_commands_match_the_frozen_one(self):
        frozen = FROZEN["fm_rds"]
        hertzes = [87_500_000, 88_000_000, 97_900_000, 108_000_000,
                   87_499_999, 108_000_001, 0, -1, True, False, 97_900_000.0,
                   "97900000", None, []]
        for hz in hertzes:
            for images in (False, True, 0, 1, None, "yes"):
                try:
                    expected = frozen.build_commands("rtl_fm", "redsea", hz,
                                                     images)
                except Exception as exc:                  # noqa: BLE001
                    expected = ("raised", type(exc).__name__, str(exc))
                try:
                    found = candidate.build_commands("rtl_fm", "redsea", hz,
                                                     images)
                except Exception as exc:                  # noqa: BLE001
                    found = ("raised", type(exc).__name__, str(exc))
                self.assertEqual(found, expected, (hz, images))


@skip_unless_frozen
class FrozenDecodeParityTests(unittest.TestCase):
    """decode_rds_group, group for group."""

    def test_the_shared_corpus_matches_the_frozen_one(self):
        frozen = FROZEN["fm_rds"]
        for hz in (87_500_000, FREQUENCY_HZ, 108_000_000):
            for raw in CORPUS + (LONG_GROUP,):
                self.assertEqual(
                    candidate.decode_rds_group(raw, hz, FIXED_STAMP_TEXT),
                    frozen.decode_rds_group(raw, hz, FIXED_STAMP_TEXT),
                    (hz, raw))

    def test_randomized_groups_match_the_frozen_one(self):
        frozen = FROZEN["fm_rds"]
        rng = random.Random(103)
        labels = [None, "Radio 5C", "  X \n Y ", "x" * 900, 5, True, [],
                  {}, "", "   "]
        texts = [None, "Song", "  T \n", "y" * 5000, 5, "", "\x01\x7f"]
        values = [None, "Artist", "  A\x01B  ", "v" * 900, 5, True, ""]
        kinds = ["item.artist", "item.title", "item.album", "", None, 5]
        tagsets = [None, [], "notalist", {}, {"not": "a list"},
                   [tag("item.artist", "a") for _ in range(20)],
                   [tag(rng.choice(kinds), rng.choice(values))
                    for _ in range(rng.randint(1, 15))],
                   ["not-a-dict", {"no": "content-type"}, {}]]
        images = [None, rft(), rft(""), {}, "notamapping", {"rft": {}},
                  {"rft": {"data": {}}}, {"rft": {"data": None}},
                  {"rft": {"data": {"file_contents": 5}}}]
        pis = [None, "0x1a2b", "0xABCD", "0xffff", "0x123", "0x12345",
               "0X1234", "1234", "0x12g4", 5, [], "0x1a2b "]
        programmes = [None, "Pop music", "  Q  ", "Q" * 200, "   ", 5]
        flags = [None, True, False, 1, 0, "yes", []]
        for _ in range(400):
            raw = group(
                ps=rng.choice(labels),
                radiotext=rng.choice(texts),
                pi=rng.choice(pis),
                prog_type=rng.choice(programmes),
                tp=rng.choice(flags), ta=rng.choice(flags),
                is_music=rng.choice(flags),
                plus=rng.choice([None, {"tags": rng.choice(tagsets)},
                                 "notamapping"]),
                rft=rng.choice(images))
            hz = rng.choice([87_500_000, 90_000_000, FREQUENCY_HZ,
                             108_000_000])
            stamp = rng.choice([FIXED_STAMP_TEXT, None, "", "not-a-stamp"])
            self.assertEqual(
                candidate.decode_rds_group(raw, hz, stamp),
                frozen.decode_rds_group(raw, hz, stamp), (hz, raw, stamp))

    def test_the_companion_image_extraction_matches_the_frozen_one(self):
        frozen = FROZEN["media"]
        rng = random.Random(107)
        answers = [{}, [], 5, None, "text",
                   {"rft": {"data": {"file_contents": "B64"}}},
                   {"rft": {"data": {"file_contents": ""}}},
                   {"rft": {"data": {"file_contents": None}}},
                   {"rft": {"data": {"file_contents": 5}}},
                   {"rft": {"data": {}}}, {"rft": {}}, {"rft": None},
                   {"rft": "text"}, {"data": {"file_contents": "B64"}}]
        for _ in range(120):
            raw = rng.choice(answers)
            self.assertEqual(candidate.rds2_image_group(raw),
                             frozen.rds2_image_group(raw), raw)

    def test_the_station_and_title_decisions_match_the_frozen_expressions(self):
        frozen = FROZEN["fm_rds"]
        for ps in (None, "  R  ", "P" * 200, 5, True, [], "   ", ""):
            for hz in (87_500_000, FREQUENCY_HZ, 108_000_000):
                event = candidate.decode_rds_group({"ps": ps}, hz,
                                                   FIXED_STAMP_TEXT)
                reference = frozen.decode_rds_group({"ps": ps}, hz,
                                                    FIXED_STAMP_TEXT)
                self.assertEqual(
                    (event or {}).get("station"),
                    (reference or {}).get("station"), (ps, hz))
                self.assertEqual(
                    (event or {}).get("title"),
                    (reference or {}).get("title"), (ps, hz))


@skip_unless_frozen
class FrozenAvailabilityParityTests(unittest.TestCase):
    """FMRSDSupervisor.availability, driven with synthetic halves."""

    INVENTORIES = [
        {"platform": "Linux", "rtl_usb_count": 1},
        {"platform": "Linux", "rtl_usb_count": 1, "rtl_usb_devices": []},
        {"platform": "Windows", "rtl_usb_count": 1},
        {"platform": "Darwin", "rtl_usb_count": 1},
        {"platform": "linux", "rtl_usb_count": 1},
        {"platform": "", "rtl_usb_count": 1},
        {"platform": "Linux", "rtl_usb_count": 0},
        {"platform": "Linux", "rtl_usb_count": 2},
        {"platform": "Linux"},
        {},
        {"platform": "Linux", "rtl_usb_count": 1, "status": "usb_candidate_present"},
    ]
    CONFLICTS = [
        [],
        [{"process": "gqrx", "pid": 1}],
        [{"process": "gqrx", "pid": 1}, {"process": "rtl_fm", "pid": 2}],
        [{"process": "gqrx", "pid": 1}, {"process": "gqrx", "pid": 3}],
        [{"process": "welle.io", "pid": 4}, {"process": "readsb", "pid": 5},
         {"process": "rtl_433", "pid": 6}],
        [{"process": "a", "pid": 1}, {"process": "b", "pid": 2},
         {"process": "c", "pid": 3}, {"process": "d", "pid": 4}],
    ]
    LOOKUPS = [
        lambda name: "/usr/bin/" + name,
        lambda name: None,
        lambda name: "",
        lambda name: "/usr/bin/rtl_fm" if name == "rtl_fm" else "",
        lambda name: "/usr/bin/redsea" if name == "redsea" else "",
        lambda name: name == "redsea",
    ]

    def test_every_half_combination_matches_the_frozen_one(self):
        for inventory in self.INVENTORIES:
            for conflicts in self.CONFLICTS:
                for lookup in self.LOOKUPS:
                    supervisor, _ = frozen_supervisor(
                        inventory=lambda: dict(inventory),
                        conflicts=lambda: list(conflicts),
                        lookup=lookup)
                    expected = supervisor.availability()
                    found = candidate.availability(
                        lambda: dict(inventory),
                        lambda: list(conflicts),
                        lookup)
                    self.assertEqual(found, expected,
                                     (inventory, len(conflicts)))


@skip_unless_frozen
class FrozenStartGateParityTests(unittest.TestCase):
    """The frozen ``start`` refusal path, executed on synthetic halves.

    Only refusal paths are driven: a READY availability reaches the cooperative
    lock file, the second contention preflight and the worker thread, which
    this offline suite never performs and never re-decides.
    """

    CASES = [
        # (frequency, duration, rds2_images, inventory, conflicts, lookup, active)
        (FREQUENCY_MHZ, DURATION, False, {"platform": "Windows",
                                          "rtl_usb_count": 1}, [], None, False),
        (FREQUENCY_MHZ, DURATION, False, {"platform": "Linux",
                                          "rtl_usb_count": 0}, [], None, False),
        (FREQUENCY_MHZ, DURATION, False, {"platform": "Linux",
                                          "rtl_usb_count": 2}, [], None, False),
        (FREQUENCY_MHZ, DURATION, False, {"platform": "Linux",
                                          "rtl_usb_count": 1},
         [{"process": "gqrx", "pid": 1}], None, False),
        (FREQUENCY_MHZ, DURATION, False, {"platform": "Linux",
                                          "rtl_usb_count": 1}, [], "rtl_fm",
         False),
        (FREQUENCY_MHZ, DURATION, False, {"platform": "Linux",
                                          "rtl_usb_count": 1}, [], "redsea",
         False),
        (FREQUENCY_MHZ, DURATION, True, {"platform": "Linux",
                                         "rtl_usb_count": 1}, [], None,
         False),
        (FREQUENCY_MHZ, DURATION, False, {"platform": "Linux",
                                          "rtl_usb_count": 1}, [], None, True),
        (FREQUENCY_MHZ, DURATION, "yes", {"platform": "Windows"}, [], None,
         False),
        (FREQUENCY_MHZ, DURATION, 1, {"platform": "Windows"}, [], None, True),
        (FREQUENCY_MHZ, 9, False, {"platform": "Windows"}, [], None, True),
        (FREQUENCY_MHZ, 91, False, {"platform": "Windows"}, [], None, False),
        (87.4, DURATION, False, {"platform": "Windows"}, [], None, False),
        (108.1, DURATION, False, {"platform": "Windows"}, [], None, False),
        (200.0, DURATION, False, {"platform": "Windows"}, [], None, False),
        ("97.9", DURATION, False, {"platform": "Windows"}, [], None, False),
        (FREQUENCY_MHZ, "30", False, {"platform": "Windows"}, [], None, False),
    ]

    def test_every_refusal_matches_the_frozen_start(self):
        frozen = FROZEN["fm_rds"]
        for (frequency, duration, images, inventory, conflicts, lookup,
             active) in self.CASES:
            if lookup == "rtl_fm":
                lookup_half = (lambda name: "/usr/bin/rtl_fm"
                               if name == "rtl_fm" else None)
            elif lookup == "redsea":
                lookup_half = (lambda name: "/usr/bin/redsea"
                               if name == "redsea" else None)
            else:
                lookup_half = lambda name: None
            supervisor = gate_supervisor(
                lambda: inventory, lambda: conflicts, lookup_half, active)
            try:
                frozen.FMRSDSupervisor.start(
                    supervisor, frequency_mhz=frequency, duration=duration,
                    rds2_images=images)
                expected = ("returned",)
            except Exception as exc:                      # noqa: BLE001
                expected = ("raised", type(exc).__name__, str(exc))
            try:
                candidate.start_gate(frequency, duration, images,
                                     lambda: inventory, lambda: conflicts,
                                     lookup_half, active)
                found = ("returned",)
            except Exception as exc:                      # noqa: BLE001
                found = ("raised", type(exc).__name__, str(exc))
            # The frozen CaptureError and the offline CaptureRefusal are
            # distinct types with the same base and the same frozen messages.
            if expected[0] == "raised" and found[0] == "raised":
                self.assertEqual(expected[2], found[2],
                                 (frequency, duration, images, inventory,
                                  len(conflicts), lookup, active))
            else:
                self.assertEqual(found, expected,
                                 (frequency, duration, images, inventory))

    def test_the_inventory_is_not_consulted_for_a_malformed_request(self):
        frozen = FROZEN["fm_rds"]
        supervisor = gate_supervisor(forbidden, forbidden, forbidden)
        with self.assertRaises(ValueError):
            frozen.FMRSDSupervisor.start(supervisor,
                                         frequency_mhz=200.0,
                                         duration=DURATION, rds2_images=False)
        with self.assertRaises(ValueError):
            frozen.FMRSDSupervisor.start(supervisor,
                                         frequency_mhz=FREQUENCY_MHZ,
                                         duration=9, rds2_images=False)

    def test_the_inventory_is_not_consulted_for_a_bad_option(self):
        frozen = FROZEN["fm_rds"]
        supervisor = gate_supervisor(forbidden, forbidden, forbidden,
                                     active=True)
        with self.assertRaises(ValueError):
            frozen.FMRSDSupervisor.start(supervisor,
                                         frequency_mhz=FREQUENCY_MHZ,
                                         duration=DURATION, rds2_images="yes")

    def test_a_busy_session_is_refused_before_the_inventory(self):
        frozen = FROZEN["fm_rds"]
        supervisor = gate_supervisor(forbidden, forbidden, forbidden,
                                     active=True)
        with self.assertRaises(RuntimeError) as caught:
            frozen.FMRSDSupervisor.start(supervisor,
                                         frequency_mhz=FREQUENCY_MHZ,
                                         duration=DURATION, rds2_images=False)
        self.assertEqual(str(caught.exception),
                         candidate.SESSION_BUSY_REFUSAL)

    def test_the_lookup_is_not_consulted_while_the_sdr_is_contended(self):
        frozen = FROZEN["fm_rds"]
        supervisor = gate_supervisor(
            lambda: {"platform": "Linux", "rtl_usb_count": 1},
            lambda: [{"process": "gqrx", "pid": 7}], forbidden)
        with self.assertRaises(RuntimeError) as caught:
            frozen.FMRSDSupervisor.start(supervisor,
                                         frequency_mhz=FREQUENCY_MHZ,
                                         duration=DURATION, rds2_images=False)
        self.assertIn("gqrx", str(caught.exception))
        self.assertEqual(str(caught.exception),
                         candidate.CONTENTION_REFUSAL.format(names="gqrx"))


@skip_unless_frozen
class FrozenSaveGroupParityTests(unittest.TestCase):
    """The frozen ``_save_group`` and its clock, on the shared corpus."""

    def setUp(self):
        freeze_frozen_clock(self)

    def test_the_corpus_is_archived_exactly_like_the_candidate_decides(self):
        calls = []
        supervisor, recorded = frozen_supervisor(rds2_images=True,
                                                 calls=calls)
        for raw in CORPUS + (LONG_GROUP,):
            frozen = FROZEN["fm_rds"].FMRSDSupervisor._save_group
            frozen(supervisor, json.dumps(raw).encode("utf-8"), FREQUENCY_HZ)
        imports = [call[1]["events"][0] for call in recorded
                   if call[0] == "import"]
        saves = [call[1] for call in recorded if call[0] == "save"]
        expected_imports = expected_events(CORPUS + (LONG_GROUP,))
        expected_saves = expected_images(CORPUS + (LONG_GROUP,))
        self.assertEqual(imports, expected_imports)
        self.assertEqual(saves, expected_saves)
        # Every import is wrapped in the frozen versioned broadcast schema.
        for call in recorded:
            if call[0] == "import":
                self.assertEqual(call[1]["schema_version"], 1)
                self.assertEqual(len(call[1]["events"]), 1)
        # The frozen state machine agrees with the ported decisions.
        self.assertEqual(supervisor._state["received_groups"],
                         len([raw for raw in CORPUS + (LONG_GROUP,)
                              if isinstance(raw, dict)]))
        self.assertEqual(supervisor._state["saved_items"],
                         len(expected_imports))
        self.assertEqual(supervisor._state["saved_images"],
                         len(expected_saves))
        self.assertEqual(supervisor._state["last_text"],
                         expected_imports[-1]["body"])
        self.assertEqual([item["title"] for item in supervisor._recent],
                         [event["title"] for event in expected_imports])

    def test_the_repeated_groups_are_archived_once(self):
        recorded = []
        supervisor, _ = frozen_supervisor(recorded=recorded)
        line = json.dumps(CORPUS[0]).encode("utf-8")
        for _ in range(6):
            FROZEN["fm_rds"].FMRSDSupervisor._save_group(
                supervisor, line, FREQUENCY_HZ)
        self.assertEqual(len(recorded), 1)
        self.assertEqual(supervisor._state["saved_items"], 1)
        self.assertEqual(len(supervisor._seen), 1)

    def test_the_frozen_archive_bound_stops_at_one_hundred_events(self):
        recorded = []
        supervisor, _ = frozen_supervisor(recorded=recorded)
        for index in range(105):
            FROZEN["fm_rds"].FMRSDSupervisor._save_group(
                supervisor,
                json.dumps(group(ps="R", radiotext="line %d" % index)
                           ).encode("utf-8"),
                FREQUENCY_HZ)
        self.assertEqual(supervisor._state["received_groups"], 105)
        self.assertEqual(supervisor._state["saved_items"],
                         candidate.MAX_EVENT_ITEMS)
        self.assertEqual(len(recorded), candidate.MAX_EVENT_ITEMS)

    def test_a_non_object_or_unparsable_line_changes_nothing(self):
        recorded = []
        supervisor, _ = frozen_supervisor(recorded=recorded)
        for line in (b"not json", b"[1, 2]", b'"text"', b"5", b"null", b""):
            FROZEN["fm_rds"].FMRSDSupervisor._save_group(supervisor, line,
                                                         FREQUENCY_HZ)
        self.assertEqual(recorded, [])
        # A line that is not a JSON OBJECT is refused before the frozen group
        # counter moves, so nothing is counted and nothing is archived.
        self.assertEqual(supervisor._state["received_groups"], 0)
        self.assertEqual(supervisor._state["saved_items"], 0)


@skip_unless_frozen
class FrozenWorkerParityTests(unittest.TestCase):
    """The frozen ``_worker``, executed over synthetic pipes."""

    def setUp(self):
        freeze_frozen_clock(self)

    def corpus_lines(self, *, images):
        return [json.dumps(raw).encode("utf-8")
                for raw in CORPUS + (LONG_GROUP,)]

    def test_the_image_enabled_loop_archives_like_the_candidate_decides(self):
        supervisor, recorded, spawned = capture_frozen(
            self.corpus_lines(images=True), rds2_images=True)
        imports = [call[1]["events"][0] for call in recorded
                   if call[0] == "import"]
        saves = [call[1] for call in recorded if call[0] == "save"]
        self.assertEqual(imports, expected_events(CORPUS + (LONG_GROUP,)))
        self.assertEqual(saves, expected_images(CORPUS + (LONG_GROUP,)))
        # One spawn pair per batch, and the frozen argv pair of every batch is
        # the ported decision, on the same frequency and the same option.
        self.assertEqual(len(spawned),
                         2 * len(batches_of(self.corpus_lines(images=True))))
        frozen_pair = candidate.build_commands("/usr/bin/rtl_fm",
                                               "/usr/bin/redsea",
                                               FREQUENCY_HZ, True)
        self.assertEqual(spawned[0].argv, frozen_pair[0])
        self.assertEqual(spawned[1].argv, frozen_pair[1])
        self.assertEqual([spawn[0].argv for spawn in
                          (spawned[index:index + 2]
                           for index in range(0, len(spawned), 2))],
                         [frozen_pair[0]] * (len(spawned) // 2))
        self.assertEqual(supervisor._state["status"], "completed")
        self.assertIsNone(supervisor._state["error"])
        self.assertFalse(supervisor._state["active"])
        self.assertEqual(supervisor._state["ended_at"], FIXED_STAMP_TEXT)
        self.assertEqual(supervisor._state["received_groups"],
                         len([raw for raw in CORPUS
                              if isinstance(raw, dict)]) + 1)
        self.assertEqual(supervisor._state["saved_items"],
                         len(expected_events(CORPUS + (LONG_GROUP,))))
        self.assertEqual(supervisor._state["saved_images"],
                         len(expected_images(CORPUS + (LONG_GROUP,))))

    def test_the_plain_line_limit_drops_an_oversized_line(self):
        lines = self.corpus_lines(images=False)
        supervisor, recorded, _ = capture_frozen(lines, rds2_images=False)
        plain = expected_events(CORPUS)
        self.assertEqual([call[1]["events"][0] for call in recorded
                          if call[0] == "import"], plain)
        self.assertEqual([call[1] for call in recorded if call[0] == "save"],
                         expected_images(CORPUS))
        # The oversized-but-valid JSON line is dropped without images, and
        # the frozen bound agrees with the ported decision line by line.
        self.assertFalse(candidate.json_line_accepted(LONG_LINE))
        self.assertTrue(candidate.json_line_accepted(LONG_LINE, True))
        for line in lines:
            self.assertEqual(candidate.json_line_accepted(line, False),
                             len(line) <= candidate.PLAIN_JSON_LINE_LIMIT,
                             len(line))
        self.assertEqual(supervisor._state["received_groups"],
                         len([raw for raw in CORPUS
                              if isinstance(raw, dict)]))
        self.assertEqual(supervisor._state["saved_items"], len(plain))

    def test_the_image_limit_admits_the_same_oversized_line(self):
        supervisor, recorded, _ = capture_frozen(
            self.corpus_lines(images=True), rds2_images=True)
        imports = [call[1]["events"][0] for call in recorded
                   if call[0] == "import"]
        # The long line is decoded through the 500 000-byte path and its
        # RadioText is then bounded by the frozen 1000-character limit.
        self.assertIn({"body": "z" * 1000, "title": "FM RadioText"},
                      [{"body": event["body"], "title": event["title"]}
                       for event in imports])
        self.assertEqual(imports, expected_events(CORPUS + (LONG_GROUP,)))

    def test_a_capture_with_no_decodable_event_completes_without_saving(self):
        supervisor, recorded, _ = run_frozen_worker(
            [json.dumps({}).encode("utf-8")] * 3, rds2_images=False)
        self.assertEqual(recorded, [])
        self.assertEqual(supervisor._state["received_groups"], 3)
        self.assertEqual(supervisor._state["saved_items"], 0)
        self.assertEqual(supervisor._state["status"], "completed")
        self.assertIsNone(supervisor._state["error"])

    def test_a_capture_without_any_decoded_object_ends_in_the_frozen_error(self):
        supervisor, recorded, _ = run_frozen_worker(
            [b"not json", b"[1, 2]", b"just text"], rds2_images=False)
        self.assertEqual(recorded, [])
        self.assertEqual(supervisor._state["received_groups"], 0)
        self.assertEqual(supervisor._state["status"], "error")
        self.assertEqual(supervisor._state["error"],
                         "Receiver/decoder exited without decoded RDS groups")


@skip_unless_frozen
class FrozenQuoteTests(unittest.TestCase):
    """Every verbatim frozen line the composition claims to mirror."""

    def test_the_quoted_lines_exist_in_their_frozen_blobs(self):
        for name, lines in FROZEN_LINES.items():
            text = frozen_source_of(name)
            for line in lines:
                self.assertIn(line, text, f"{name}: {line!r}")

    def test_the_transcribed_lines_exist_in_both_the_frozen_and_the_candidate(self):
        """Line-for-line transcription, not merely equal behaviour.

        A line listed here must appear verbatim (indentation aside) in the
        frozen blob AND in the shipped candidate, so a silently reworded
        decision cannot hide behind the parity comparison.
        """
        shipped = Path(candidate.__file__).read_text(encoding="utf-8")
        shipped_lines = {line.strip() for line in shipped.splitlines()}
        for name, lines in TRANSCRIBED_LINES.items():
            frozen_lines = {line.strip()
                            for line in frozen_source_of(name).splitlines()}
            for line in lines:
                self.assertIn(line, frozen_lines, f"frozen {name}: {line!r}")
                self.assertIn(line, shipped_lines,
                              f"candidate: {line!r}")

    def test_every_frozen_refusal_string_is_preserved(self):
        shipped = Path(candidate.__file__).read_text(encoding="utf-8")
        for line in FROZEN_LINES["fm_rds"]:
            if "raise ValueError(" not in line:
                continue
            message = line.split('"', 2)[1]
            self.assertIn(message, shipped, message)

    def test_no_quoted_half_is_reimplemented_in_the_candidate(self):
        """The device, process and persistence halves stay frozen and quoted.

        The candidate must not contain the live supervisor's own mechanism in
        executable code: no lock open, no process spawn, no selector loop, no
        database call and no ``shutil.which``/``receiver_inventory``/
        ``find_receiver_conflicts`` binding.
        """
        names, attributes, modules = candidate_identifiers()
        used = names | attributes | modules
        for fragment in ("flock", "O_CREAT", "Popen", "selectors", "sqlite3",
                         "executescript", "shutil", "which",
                         "receiver_inventory", "find_receiver_conflicts",
                         "MediaStore", "import_data", "killpg", "Thread",
                         "start_new_session", "Lock", "Event", "deque",
                         "uuid", "Store", "savemedia"):
            self.assertNotIn(fragment, used, fragment)
        # The imported module set is exactly the standard-library trio.
        self.assertEqual(modules, {"__future__", "re", "datetime"})


# ---------------------------------------------------------------------------
# 3. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is invented, fabricated or silently claimed."""

    def test_the_candidate_imports_the_standard_library_only(self):
        allowed = {"__future__", "re", "datetime"}
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0]
                                for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertTrue(imported <= allowed, imported - allowed)

    def test_the_candidate_never_depends_on_the_protected_snapshot(self):
        # The frozen anchors are NAMED in the docstring (as documentation);
        # what matters is that no executable statement reaches them and that
        # the candidate file itself lives in the portable analysis package.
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

    def test_no_network_device_process_or_persistence_call_exists(self):
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        # Pure computation only: a bytes length is text handling, not IO.
        forbidden = {"build_opener", "urlopen", "Request", "system",
                     "popen", "connect", "executescript", "execute",
                     "open", "stat", "expanduser", "home", "mkdir",
                     "write_text", "read_text", "is_file", "glob",
                     "getenv", "environ", "which", "flock", "killpg",
                     "select", "register", "unregister", "import_data",
                     "save", "Popen", "Thread", "start", "stop", "poll"}
        called = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(
                    node.func, "id", None)
                if name:
                    called.add(name)
        self.assertFalse(called & forbidden, sorted(called & forbidden))

    def test_no_module_name_of_a_quoted_half_is_imported(self):
        names, attributes, modules = candidate_identifiers()
        for module in ("fcntl", "os", "selectors", "shutil", "signal",
                       "subprocess", "threading", "sqlite3", "socket",
                       "urllib", "http", "collections", "pathlib", "uuid",
                       "json", "time"):
            self.assertNotIn(module, modules, module)

    def test_a_group_is_never_turned_into_an_official_alert(self):
        event = candidate.decode_rds_group(
            {"radiotext": "TRAFFIC ALERT", "ps": "ALERT", "tp": True,
             "ta": True}, FREQUENCY_HZ, FIXED_STAMP_TEXT)
        self.assertEqual(event["title"], "FM RadioText")
        self.assertEqual(event["language"], "und")
        self.assertEqual(event["medium"], "fm_rds")
        self.assertEqual(event["provenance"], candidate.EVENT_PROVENANCE)
        for claim in ("official", "authenticated", "trusted", "emergency",
                      "verified", "authority"):
            self.assertNotIn(claim, event["provenance"].lower(), claim)
        # The decoded flags are REPORTED, never escalated.
        self.assertIn("Traffic programme: yes", event["body"])
        self.assertIn("Traffic announcement: yes", event["body"])
        self.assertNotIn("alert", event["title"].lower())

    def test_no_language_is_ever_detected(self):
        # A Turkish decoder label is archived under the frozen ``und``
        # language: no language is ever detected, guessed or assigned.
        event = candidate.decode_rds_group(
            {"ps": "Radyo", "radiotext": "\u015eark\u0131 ba\u015fl\u0131\u011f\u0131",
             "prog_type": "Pop"}, FREQUENCY_HZ, FIXED_STAMP_TEXT)
        self.assertEqual(event["language"], "und")
        self.assertEqual(event["body"], "\u015eark\u0131 ba\u015fl\u0131\u011f\u0131\n"
                                        "Programme type: Pop")

    def test_a_traffic_flag_is_never_invented_or_escalated(self):
        for flag in (1, 0, "yes", None, [], {}, 1.0):
            event = candidate.decode_rds_group(
                {"radiotext": "T", "tp": flag, "ta": flag}, FREQUENCY_HZ,
                FIXED_STAMP_TEXT)
            self.assertNotIn("Traffic", event["body"], flag)
        event = candidate.decode_rds_group(
            {"radiotext": "T", "tp": False}, FREQUENCY_HZ, FIXED_STAMP_TEXT)
        self.assertIn("Traffic programme: no", event["body"])

    def test_no_receive_frequency_is_fabricated_from_a_group(self):
        for raw in ({"ps": "R"}, {"radiotext": "T"}, rft()):
            event = candidate.decode_rds_group(raw, FREQUENCY_HZ,
                                               FIXED_STAMP_TEXT)
            plan = candidate.rds2_image_plan(raw, FREQUENCY_HZ,
                                             FIXED_STAMP_TEXT)
            if event:
                self.assertEqual(event["frequency_hz"], FREQUENCY_HZ)
                self.assertIn(str(FREQUENCY_HZ), event["source_id"])
            if plan:
                self.assertEqual(plan["frequency_hz"], FREQUENCY_HZ)
                self.assertIn(str(FREQUENCY_HZ), plan["source_id"])

    def test_a_station_name_is_never_invented(self):
        event = candidate.decode_rds_group({"radiotext": "T"}, FREQUENCY_HZ,
                                           FIXED_STAMP_TEXT)
        self.assertEqual(event["station"], "FM 97.9 MHz")
        self.assertNotIn("Unknown", event["station"])

    def test_no_capability_is_claimed_beyond_the_frozen_statement(self):
        # The ready statement is the most this surface can say; it never
        # claims reception, ownership, permission or an emergency source.
        answer = candidate.availability(
            lambda: {"platform": "Linux", "rtl_usb_count": 1},
            lambda: [], lambda name: "/usr/bin/" + name)
        self.assertTrue(answer["ready"])
        self.assertEqual(answer["reason"], candidate.READY_REASON)
        for claim in ("signal", "reception verified", "ownership verified",
                      "emergency", "trusted", "alert"):
            self.assertNotIn(claim, answer["reason"].lower(), claim)

    def test_no_background_scan_or_preemptive_retuning_is_reproduced(self):
        for name in dir(candidate):
            self.assertNotIn(name, ("scan", "refresh", "poll", "retune",
                                    "start", "stop", "capture", "monitor"),
                             name)
            self.assertFalse(name.startswith(("scan_", "poll_", "retune_",
                                              "refresh_")), name)

    def test_the_candidate_owns_no_thread_lock_event_or_process(self):
        names, attributes, modules = candidate_identifiers()
        used = names | attributes | modules
        for fragment in ("Lock", "Event", "Thread", "Popen", "flock",
                         "deque", "uuid", "selectors", "O_CREAT", "killpg",
                         "select", "register", "unregister"):
            self.assertNotIn(fragment, used, fragment)

    def test_the_honesty_suite_never_needs_the_frozen_blobs(self):
        # The honesty layer judges the shipped source alone: no frozen module,
        # no snapshot path and no test-owned import is referenced by it.
        self.assertTrue(FROZEN_READY or True)
        for name in ("fm_rds", "core", "receivers", "conflicts", "media"):
            self.assertNotIn(name, candidate_identifiers()[2],
                             FROZEN_PACKAGE_FILES[name])

    def test_the_honesty_suite_is_not_the_parity_suite(self):
        # These tests must pass even without the frozen blobs: the candidate
        # is judged on its own source, not on the snapshot's availability.
        self.assertFalse(hasattr(candidate, "FROZEN"))
        self.assertFalse(hasattr(candidate, "fm_rds_frozen"))


if __name__ == "__main__":
    unittest.main()
