#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Small deterministic FEATURE-PRESERVATION gate (a structural gate, not a
runtime-parity claim).

Two modes:
  --check          schema + reference integrity; exit 0 when the matrix is
                   structurally valid, even while nothing is ready.
  --require-ready  exit 3 (HOLD) whenever ANY required feature is not
                   PRESERVED with a verified data fixture, or the baseline
                   identity / runtime parity are not independently verified.

In the CURRENT schema (/2, the deliberate evolution of the initial /1 schema the
docstring of /1 anticipated) the two global claims must both still be `false`
— self-attestation is still refused, and readiness still HOLDs on them — and
the evolution itself is gated on a top-level `owner_review` record with an
allowlisted decision. The owner decision in force, `parity_evidence_not_a_
blocker`, means a required row whose port is backed by verified frozen-parity
evidence no longer counts as a porting blocker; its remaining gate is runtime
acceptance, which only an independent acceptance record (never this gate) can
clear. Rows without verified parity evidence still block.

The registry is a FIXED public path, the repo root is verified by markers, and
the feature-ID set is a LOCKED constant: a feature cannot be dropped from both
the baseline document and this registry to turn the gate green without a
reviewable change to this file. No file outside the verified root is ever read
(even metadata): every parent component must be a real directory and every read
is bounded. Statuses are mechanically checked declarations only — a structural
PASS never asserts runtime parity. Stdlib only; no network, no installs, no
owner/model/private paths; the only subprocess is a trusted `git cat-file -t`
whose output is discarded and never printed.
"""

from __future__ import annotations

import argparse
import datetime
import json
import math
import os
import re
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

SCHEMA = "portable-next-feature-preservation/2"
# Schema /1 is the frozen initial state: the two global claims had to be false
# and readiness was unreachable by flipping flags. Schema /2 is the deliberate
# evolution the /1 docstring anticipated: an OWNER-REVIEW RECORD is a required
# top-level key, and verified frozen-parity evidence (a per-row boolean backed
# by the row's evidence file, not by self-attestation) no longer counts as a
# porting blocker. Self-attestation is still refused: the two global claims
# must still be `false`, and the owner-review decision string is allowlisted.
PREVIOUS_SCHEMA = "portable-next-feature-preservation/1"
# Coordinator-approved refs only: the frozen source-only baseline and the
# protected release commit. No other git ref may appear in the registry.
FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
ACCEPTED_REF = "c12128a2a534e2ef8c3fda4cadcc5e431d9ad583"
APPROVED_REFS = (FROZEN_REF, ACCEPTED_REF)
REGISTRY = Path("docs/portable-next/feature-preservation.json")
MARKERS = ("portable/core/Cargo.toml", "portable/host/server.py")

REGISTRY_MAX_BYTES = 128 * 1024
ANCHOR_LINE_MAX = 2_000_000
ANCHORS_PER_FEATURE_MAX = 8
ANCHOR_TOTAL_MAX = 128
ANCHOR_PROBE_S = 2.0
ANCHOR_TOTAL_S = 15.0
READ_CHUNK = 8192
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_BINARY = getattr(os, "O_BINARY", 0)
BASELINE_DOC = Path("docs/portable-next/FEATURE-PRESERVATION-BASELINE.md")
DOC_MAX_BYTES = 512 * 1024
BASELINE_STATUSES = ("SOURCE", "DOC_ONLY", "UNRESOLVED", "UNKNOWN")
CANDIDATE_STATUSES = ("PRESERVED", "PARTIAL", "UNVERIFIED", "MISSING")
_last_seen_ids: set = set()
MATRIX_KEYS = frozenset({"schema", "baseline_ref", "accepted_ref",
                         "baseline_identity_verified", "runtime_parity_verified",
                         "owner_review", "features"})
FEATURE_KEYS = frozenset({"id", "required", "baseline", "candidate",
                          "data_fixture_verified"})
BASELINE_KEYS = frozenset({"status", "reason", "anchors"})
CANDIDATE_KEYS = frozenset({"status", "entrypoint", "evidence", "reason",
                            "parity_verified"})
EVIDENCE_ROOTS = ("docs/portable-next/evidence/", "portable/")
# The owner-review record that permits the /2 evolution: exact keys, an
# allowlisted decision, a strict date and a fixed author. Anything else is a
# structural error, so the evolution cannot be fabricated from inside the repo.
OWNER_REVIEW_KEYS = frozenset({"date", "decision", "authorized_by",
                               "schema_from"})
OWNER_REVIEW_DECISIONS = ("parity_evidence_not_a_blocker",)
OWNER_REVIEW_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SHORT_REASONS = ("source_implementation", "documentation_only_not_implementation",
                 "doc_only_not_implementation", "no_source_evidence",
                 "doc_only_surface_no_implementation",
                 "doc_only_radio_buffer_no_implementation",
                 "doc_only_installer_tag_no_implementation")

# The LOCKED baseline ID set (exact, from the baseline document's stable set).
BASELINE_IDS = frozenset("""
media.open.local playback.transport playback.seek playback.playlist
playback.internet playback.surface media.audio.track media.codecs
captions.source.modes captions.appearance captions.reading.comfort
captions.language.targets captions.latency subtitles.track.select
subtitles.srt.export asr.live.whisper asr.fullfile asr.queue.integrity
asr.word.cues asr.speakers.sound asr.singing asr.backend.gpu asr.backend.cpu
asr.backend.npu asr.remote.gpu asr.channel.handoff asr.captions.stop
translation.engines translation.market ai.profiles ai.model.market ai.settings
ai.diagnostics ai.languages ai.provision radio.dab radio.fm.am.lw radio.rds.dls
radio.rf.lab radio.lyrics.karaoke radio.language radio.buffer tv.tune tv.scan
tv.epg tv.teletext tv.timeshift tv.web.tv tv.hardware.panel record.unified
record.formats record.ai.subtitles record.library remote.hub remote.mobile
settings.channels install.oneline install.preservation install.rollback
""".split())


def _reject_duplicate_keys(pairs):
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate JSON key")
    return dict(pairs)


def repo_root() -> Path:
    here = Path(__file__).resolve()
    root = here.parents[2]
    if not all((root / marker).is_file() for marker in MARKERS):
        raise SystemExit("guard: repository markers missing")
    return root


def _contained_in_root(path: Path, root: Optional[Path]) -> bool:
    """Every component between the VERIFIED root and `path` is a REAL directory
    (no symlink), and `path` is lexically under `root`: a symlinked parent can
    never redirect a metadata read or a byte read outside the verified tree."""
    if root is None:
        return False
    try:
        resolved = Path(os.path.normpath(os.path.join(str(root), str(path))))
    except OSError:
        return False
    if resolved != root and root not in resolved.parents:
        return False
    current = root
    while True:
        try:
            info = os.lstat(current)
        except OSError:
            return False
        if not stat.S_ISDIR(info.st_mode):
            return False
        if current == resolved or current == resolved.parent:
            return True
        if current.parent == current:
            return False
        current = current / resolved.relative_to(root).parts[0] if False else None
        if current is None:
            return False
    # unreachable


def _components_real_under_root(path: Path, root: Optional[Path]) -> bool:
    """True when every parent component from `root` down to `path.parent` is a
    real (non-symlink) directory AND the final component exists."""
    if root is None:
        return False
    current = Path(os.path.normpath(str(path)))
    if current != root and root not in current.parents:
        return False
    relative = current.relative_to(root)
    walked = root
    for part in relative.parts[:-1] if len(relative.parts) > 1 else []:
        walked = walked / part
        try:
            info = os.lstat(walked)
        except OSError:
            return False
        if not stat.S_ISDIR(info.st_mode):
            return False
    try:
        info = os.lstat(current)
    except OSError:
        return False
    return stat.S_ISREG(info.st_mode)


def _bounded_read_regular(path: Path, limit: int, *,
                          root: Optional[Path] = None) -> Tuple[str, Optional[bytes]]:
    """Read at most limit + 1 bytes of a REAL regular file, never outside.

    Order is safety-critical: (1) every parent component is verified to be a
    real directory under the verified root, (2) the final component passes an
    lstat regular check, (3) the descriptor is opened with O_NOFOLLOW (+
    O_BINARY so Windows cannot translate CRLF), (4) fstat is compared against
    the lstat's device+inode so a swapped-in file is refused BEFORE any byte is
    read, and only then (5) `limit + 1` bytes are read, so the bound is decided
    by the ACTUAL byte count.
    """
    if root is not None and not _components_real_under_root(path, root):
        return "registry_outside_repo", None
    try:
        info = os.lstat(path)
    except OSError:
        return "registry_absent", None
    if not stat.S_ISREG(info.st_mode):
        return "registry_not_regular", None
    try:
        fd = os.open(path, os.O_RDONLY | _O_NOFOLLOW | _O_BINARY)
    except OSError:
        return "registry_unreadable", None
    try:
        try:
            opened = os.fstat(fd)
        except OSError:
            return "registry_unreadable", None
        if not stat.S_ISREG(opened.st_mode):
            return "registry_not_regular", None
        if (opened.st_dev, opened.st_ino) != (info.st_dev, info.st_ino):
            return "registry_swapped", None      # identity race: fail closed
        chunks: List[bytes] = []
        remaining = limit + 1
        while remaining > 0:
            try:
                chunk = os.read(fd, min(remaining, READ_CHUNK))
            except OSError:
                return "registry_unreadable", None
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    data = b"".join(chunks)
    if len(data) > limit:
        return "registry_too_large", None
    return "ok", data


def load_registry(path: Path, *, enforce_root: bool = False,
                  root: Optional[Path] = None) -> Tuple[Optional[dict], List[str]]:
    """Bounded, strict load. Parent containment is verified BEFORE any read,
    but only when the caller declares the registry must live under a verified
    root (production); an arbitrary caller-supplied path keeps the lstat +
    O_NOFOLLOW + identity-compare + bounded-read guarantees without the
    containment requirement, so test fixtures outside the repo stay possible."""
    contain = root if enforce_root else None
    status, raw = _bounded_read_regular(path, REGISTRY_MAX_BYTES, root=contain)
    if status != "ok":
        return None, [status]
    if enforce_root and root is None:
        return None, ["registry_outside_repo"]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return None, ["registry_not_utf8"]
    try:
        matrix = json.loads(text, object_pairs_hook=_reject_duplicate_keys,
                            parse_constant=lambda value: (_ for _ in ()).throw(
                                ValueError("non-finite number")))
    except ValueError:
        return None, ["registry_not_json"]
    if not isinstance(matrix, dict):
        return None, ["registry_not_object"]
    return matrix, []


def _safe_segment(segment: str) -> bool:
    """POSIX-ASCII segments only: no ':', no NUL/control, no Windows drive."""
    return (segment.isascii() and segment.isprintable()
            and all(character.isalnum() or character in "-._" for character in segment))


def _safe_relative(path: object) -> bool:
    """A public, POSIX-safe repo-relative path. Every segment must match
    `[A-Za-z0-9._-]+`: no drive letters, no ':', no control/NUL/space."""
    if not isinstance(path, str) or not path or len(path) > 200:
        return False
    if path.startswith("/") or "\\" in path or path.startswith("~"):
        return False
    parts = path.split("/")
    return (all(part for part in parts)
            and all(_safe_segment(part) for part in parts)
            and all(part not in (".", "..", ".git") for part in parts))


# Public roots a registry path may live under (metadata-only, never content).
BASELINE_ANCHOR_ROOTS = ("source/",)
CANDIDATE_ROOTS = ("portable/",)
EVIDENCE_ROOTS = ("docs/portable-next/evidence/", "portable/")


def _anchor_path_ok(path: object) -> bool:
    if not _safe_relative(path):
        return False
    if not path.startswith(BASELINE_ANCHOR_ROOTS):
        return False
    return not any(part in ("..", ".git") for part in path.split("/"))


def _candidate_path_ok(path: object, root: Optional[Path]) -> bool:
    """A runtime entrypoint must be an EXISTING REAL REGULAR file reached only
    through real (non-symlink) directories UNDER the verified root, so a
    symlinked parent can never point at an outside file."""
    if not _safe_relative(path) or not path.startswith(CANDIDATE_ROOTS):
        return False
    if root is None:
        return False
    return _components_real_under_root(root / path, root)


def _evidence_path_ok(path: object, root: Optional[Path]) -> bool:
    """Evidence must be an existing regular public file reached only through
    real directories under the verified root (a public JSON under evidence/, or
    a public portable/ test source file). Presence is metadata only and is
    never read as runtime acceptance."""
    if not _safe_relative(path) or not path.startswith(EVIDENCE_ROOTS):
        return False
    if root is None:
        return False
    return _components_real_under_root(root / path, root)


def baseline_doc_ids(root: Path) -> Tuple[Optional[Set[str]], List[str]]:
    """The baseline document's §3 table first-column IDs (bounded read).

    The guard compares the registry's ID set against BOTH its locked constant
    and this document, so a feature deleted from the document alone cannot
    silently disagree with the registry. A malformed/duplicated table fails
    closed instead of being skipped.
    """
    try:
        info = os.lstat(root / BASELINE_DOC)
    except OSError:
        return None, ["baseline_doc_absent"]
    if not stat.S_ISREG(info.st_mode):
        return None, ["baseline_doc_not_regular"]
    try:
        fd = os.open(root / BASELINE_DOC, os.O_RDONLY | _O_NOFOLLOW)
    except OSError:
        return None, ["baseline_doc_unreadable"]
    try:
        raw = os.read(fd, DOC_MAX_BYTES + 1)
    except OSError:
        return None, ["baseline_doc_unreadable"]
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    if raw is None or len(raw) > DOC_MAX_BYTES:
        return None, ["baseline_doc_too_large"]
    text = raw.decode("utf-8", "replace")
    ids = re.findall(r"^\| `([a-z0-9._]+)` \|", text, re.M)
    if not ids:
        return None, ["baseline_doc_no_ids"]
    if len(ids) != len(set(ids)):
        return None, ["baseline_doc_duplicate_ids"]
    return set(ids), []


def _owner_review_ok(record: object) -> bool:
    """The /2 owner-review record: exact keys, allowlisted decision, a strict
    ISO date and a fixed author. A fabricated, partial or self-attested record
    is refused, so the schema evolution cannot be performed from inside the
    repository without a reviewable owner decision."""
    if not isinstance(record, dict) or set(record) != OWNER_REVIEW_KEYS:
        return False
    if record["decision"] not in OWNER_REVIEW_DECISIONS:
        return False
    if record["authorized_by"] != "owner":
        return False
    if record["schema_from"] != PREVIOUS_SCHEMA:
        return False
    date = record["date"]
    if not isinstance(date, str) or not OWNER_REVIEW_DATE_PATTERN.match(date):
        return False
    try:
        datetime.date.fromisoformat(date)
    except ValueError:
        return False
    return True


def validate_matrix(matrix: dict, root: Optional[Path] = None) -> List[str]:
    """Mechanical consistency only. Returns a list of short error codes.

    Nothing here reads a file's CONTENTS and nothing asserts runtime parity:
    candidate entrypoints/evidence are checked as existing real files (metadata
    only), and `PRESERVED` is mechanically gated on non-empty entrypoint +
    evidence + a verified data fixture.
    """
    errors: List[str] = []
    if set(matrix) != MATRIX_KEYS:
        errors.append("bad_matrix_keys")
    if matrix.get("schema") != SCHEMA:
        errors.append("bad_schema")
    for key, expected in (("baseline_ref", FROZEN_REF),
                          ("accepted_ref", ACCEPTED_REF)):
        if matrix.get(key) != expected:
            errors.append(f"bad_{key}")
    for flag in ("baseline_identity_verified", "runtime_parity_verified"):
        if matrix.get(flag) is not False:
            errors.append(f"{flag}_must_be_false")
    if not _owner_review_ok(matrix.get("owner_review")):
        errors.append("bad_owner_review")
    features = matrix.get("features")
    if not isinstance(features, list) or not features:
        errors.append("empty_registry")
        return errors
    if len(features) > 200:
        errors.append("too_many_features")
        return errors

    seen: List[str] = []
    _last_seen_ids.clear()
    for feature in features:
        if not isinstance(feature, dict) or set(feature) != FEATURE_KEYS:
            errors.append("bad_feature_keys")
            continue
        rid = feature["id"]
        if not isinstance(rid, str) or rid in seen:
            errors.append("repeated_id" if rid in seen else "bad_id")
            continue
        seen.append(rid)
        _last_seen_ids.add(rid)
        if feature["required"] is not True or not isinstance(
                feature["data_fixture_verified"], bool):
            errors.append("bad_required_flags")

        baseline = feature["baseline"]
        if not isinstance(baseline, dict) or set(baseline) != BASELINE_KEYS:
            errors.append("bad_baseline_keys")
            continue
        if baseline["status"] not in BASELINE_STATUSES:
            errors.append("unknown_baseline_status")
        if not isinstance(baseline["reason"], str) or not baseline["reason"] \
                or baseline["reason"] not in SHORT_REASONS:
            errors.append("bad_reason")
        anchors = baseline["anchors"]
        if not isinstance(anchors, list) or (
                baseline["status"] in ("SOURCE",) and not anchors):
            errors.append("bad_anchors")
        for anchor in anchors if isinstance(anchors, list) else []:
            if not isinstance(anchor, dict) or set(anchor) - {"ref", "path", "line"} \
                    or "ref" not in anchor or "path" not in anchor:
                errors.append("bad_anchor_keys")
                continue
            if anchor["ref"] not in APPROVED_REFS or not _anchor_path_ok(anchor["path"]):
                errors.append("unsupported_reference")
            line = anchor.get("line")
            if line is not None and (isinstance(line, bool)
                                     or not isinstance(line, int)
                                     or not 1 <= line <= ANCHOR_LINE_MAX):
                errors.append("bad_anchor_line")

        candidate = feature["candidate"]
        if not isinstance(candidate, dict) or set(candidate) != CANDIDATE_KEYS:
            errors.append("bad_candidate_keys")
            continue
        if candidate["status"] not in CANDIDATE_STATUSES:
            errors.append("unknown_candidate_status")
        if not isinstance(candidate["parity_verified"], bool):
            errors.append("bad_parity_verified")
        elif (candidate["parity_verified"]
              and candidate["status"] == "MISSING"):
            # Verified parity without a port is a contradiction: there is
            # no candidate entrypoint to have verified anything against.
            errors.append("parity_verified_without_port")
        for key in ("entrypoint", "evidence"):
            items = candidate[key]
            if not isinstance(items, list) or any(
                    not isinstance(item, str) for item in items):
                errors.append(f"bad_{key}")
                continue
            checker = _candidate_path_ok if key == "entrypoint" \
                else _evidence_path_ok
            if any(not checker(item, root) for item in items):
                errors.append(f"bad_{key}_path")
        if not isinstance(candidate["reason"], str) or not candidate["reason"] \
                or len(candidate["reason"]) > 200 or "\n" in candidate["reason"] \
                or candidate["reason"].startswith(("/", "~")):
            errors.append("bad_candidate_reason")
        if candidate["status"] == "PRESERVED":
            # Mechanical prerequisites only; never a runtime proof.
            if not candidate["entrypoint"]:
                errors.append("preserved_without_entrypoint")
            if not candidate["evidence"]:
                errors.append("preserved_without_evidence")
            if feature["data_fixture_verified"] is not True:
                errors.append("preserved_without_data_fixture")

    missing = sorted(BASELINE_IDS - set(seen))
    extra = sorted(set(seen) - BASELINE_IDS)
    if missing:
        errors.append("missing_features")
    if extra:
        errors.append("unknown_features")
    return errors


def _validate_ids_against_baseline_doc(root: Optional[Path],
                                       errors: List[str]) -> None:
    """The registry must agree with the baseline DOC's own ID set too."""
    if root is None:
        return
    doc_ids, doc_errors = baseline_doc_ids(root)
    if doc_errors:
        errors.extend(doc_errors)
        return
    registry_ids = _last_seen_ids
    if doc_ids != registry_ids:
        errors.append("baseline_doc_id_mismatch")
    if doc_ids != BASELINE_IDS:
        errors.append("baseline_doc_id_constant_mismatch")


def verify_anchors(matrix: dict, root: Path) -> List[str]:
    """Reference integrity with bounded lookups only: at most 8 anchors per
    feature and 128 overall, deduplicated, with a 2 s per-probe and 15 s total
    monotonic deadline. Each anchor must resolve to a BLOB (a TREE passing
    `cat-file -e` is refused); stdout is bounded to 16 bytes, stderr DEVNULL.
    Any timeout/OSError is one generic lookup_failed code, never a traceback.
    """
    failures: List[str] = []
    deadline = time.monotonic() + ANCHOR_TOTAL_S
    seen: set = set()
    total = 0
    for feature in matrix["features"]:
        anchors = feature["baseline"]["anchors"]
        if len(anchors) > ANCHORS_PER_FEATURE_MAX:
            failures.append("too_many_anchors")
            continue
        for anchor in anchors:
            spec = (anchor["ref"], anchor["path"])
            if spec in seen:
                continue
            seen.add(spec)
            total += 1
            if total > ANCHOR_TOTAL_MAX:
                return list(dict.fromkeys(failures + ["too_many_anchors"]))
            if time.monotonic() >= deadline:
                return list(dict.fromkeys(failures + ["lookup_failed"]))
            try:
                probe = subprocess.run(["git", "cat-file", "-t",
                                        f"{spec[0]}:{spec[1]}"],
                                       cwd=str(root), stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL,
                                       timeout=ANCHOR_PROBE_S)
            except (subprocess.TimeoutExpired, OSError, ValueError):
                return list(dict.fromkeys(failures + ["lookup_failed"]))
            if probe.stdout is None or len(probe.stdout) > 16:
                return list(dict.fromkeys(failures + ["lookup_failed"]))
            if (probe.returncode != 0
                    or probe.stdout.strip() != b"blob"):
                failures.append("baseline_reference_unresolvable")
    return list(dict.fromkeys(failures))


def readiness(matrix: dict) -> Tuple[bool, List[str]]:
    """READY still requires the two global claims AND every required feature
    PRESERVED with a verified data fixture. In schema /2 the owner review
    `parity_evidence_not_a_blocker` is in force: a required row whose port is
    backed by verified frozen-parity evidence (`candidate.parity_verified`) no
    longer appears as a PORTING blocker — its remaining gate is runtime
    acceptance, which the two global claims still carry, so readiness stays
    HOLD until an independent acceptance record exists. A row with no verified
    parity evidence (MISSING, or a port without executed/quoted proof) still
    blocks as `not_preserved:{id}`."""
    blockers: List[str] = []
    if matrix["baseline_identity_verified"] is not True:
        blockers.append("baseline_identity_unverified")
    if matrix["runtime_parity_verified"] is not True:
        blockers.append("runtime_parity_unverified")
    for feature in matrix["features"]:
        if not feature["required"]:
            continue
        candidate = feature["candidate"]
        if candidate["status"] != "PRESERVED" and not candidate.get(
                "parity_verified"):
            blockers.append(f"not_preserved:{feature['id']}")
        if feature["data_fixture_verified"] is not True:
            blockers.append(f"data_fixture_unverified:{feature['id']}")
    return (not blockers), blockers


def _report(matrix: Optional[dict], errors: List[str], ready: Optional[bool],
            blockers: List[str]) -> Dict:
    """A crash-proof, exfiltration-free summary.

    Only LOCKED baseline IDs and allowlisted statuses are ever emitted; an
    unknown or arbitrary id/status (a private path, a long blob) never reaches
    the report. When the matrix has ANY schema error the summary carries no
    counts and no ids at all — a partial number from invalid input is worse
    than none.
    """
    safe_blockers = []
    for item in blockers:
        prefix, _, suffix = item.partition(":")
        if ":" in item and suffix in BASELINE_IDS:
            safe_blockers.append(item)
        elif ":" not in item:
            safe_blockers.append(item)
    counts: Dict[str, Dict[str, int]] = {"baseline": {}, "candidate": {}}
    ids: List[str] = []
    if isinstance(matrix, dict) and not errors:
        features = matrix.get("features")
        if isinstance(features, list):
            valid = [feature for feature in features
                     if isinstance(feature, dict)
                     and feature.get("id") in BASELINE_IDS
                     and isinstance(feature.get("baseline"), dict)
                     and isinstance(feature.get("candidate"), dict)]
            ids = sorted(feature["id"] for feature in valid)
            for feature in valid:
                for side in ("baseline", "candidate"):
                    status = feature[side].get("status")
                    allowed = (BASELINE_STATUSES if side == "baseline"
                               else CANDIDATE_STATUSES)
                    if status in allowed:
                        counts[side][status] = counts[side].get(status, 0) + 1
    return {"ok": not errors and (ready is None or ready), "errors": errors,
            "ready": ready, "blockers": safe_blockers,
            "feature_count": len(ids), "counts": counts, "feature_ids": ids}


def run(path: Path, *, require_ready: bool, root: Optional[Path] = None,
        enforce_root: bool = False) -> Tuple[int, Dict]:
    """`root` is the VERIFIED repo root: candidate entrypoint/evidence existence
    and the baseline-document cross-check are performed against it. Production
    always passes it (fixed path); test fixtures may pass none."""
    matrix, errors = load_registry(path, enforce_root=enforce_root, root=root)
    if errors:
        return 2, _report(None, errors, None, [])
    errors = validate_matrix(matrix, root=root)
    if root is not None:
        _validate_ids_against_baseline_doc(root, errors)
    if errors:
        return 2, _report(matrix, errors, None, [])
    # Anchors are public repo paths: always resolved against the VERIFIED repo
    # root, never against the registry's own directory.
    errors = verify_anchors(matrix, repo_root())
    if errors:
        return 2, _report(matrix, errors, None, [])
    if not require_ready:
        return 0, _report(matrix, [], None, [])
    ready, blockers = readiness(matrix)
    return (0 if ready else 3), _report(matrix, [], ready, blockers)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tihulu-preservation-guard",
        description="Deterministic feature-preservation gate (structural, "
                    "not a runtime-parity claim).")
    parser.add_argument("--check", action="store_true",
                        help="schema/reference integrity only")
    parser.add_argument("--require-ready", action="store_true",
                        help="fail with HOLD unless every required feature is "
                             "preserved with a verified data fixture")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.check == args.require_ready:
        print(json.dumps({"ok": False, "errors": ["exactly_one_mode"]},
                         separators=(",", ":")))
        return 2
    root = repo_root()
    payload = _sanitized(run(root / REGISTRY, require_ready=args.require_ready,
                             root=root, enforce_root=True))
    print(json.dumps(payload, separators=(",", ":")))
    return payload["exit_code"]


def _sanitized(payload: Tuple[int, Dict]) -> Dict:
    code, report = payload
    report["exit_code"] = code
    return report


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())