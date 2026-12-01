#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Deterministic source-only bundle for Portable Next (VERIFY gate only).

Builds a reproducible tar.gz with EXACTLY the 33 reviewed files in ALLOWLIST —
one of them, portable/acceptance/acceptance.py, is the runtime helper imported
by portable/shell/qt_spike.py, so the count is 33 TOTAL (not 33 + 1) — plus one
additional member SOURCE-MANIFEST.json (34 members per archive). No recursive
collection, no extension denylist, no Git tracking claim.

Determinism: POSIX paths, uid/gid 0, mtime 0, gzip mtime 0, empty filename,
content-derived modes (shebang => 755, else 644), 33 sources sorted by POSIX
path then the manifest last, so repeat builds are byte-identical. The manifest
is {"scope": "source-only", "files": [{"path","sha256","size","mode"}, ...]}
sorted by relative path, hashed from the very same already-bounded bytes — no
self hash, no timestamp, no absolute path — and is returned on stdout as
"files". Hashes cover the EXACT raw bytes: O_BINARY (mandatory where it
exists, i.e. Windows) keeps reads and writes byte-exact, so CRLF sources are
hashed and archived as CRLF and never EOL-normalized. Exclusions, security
limits, fsync stance and the absence of any runnable/binary/installer or
license-completeness claim are documented in README.md; bundled bytes are data
and are never executed. The output path is strict by design: the final
component and every existing ancestor must be a real directory, so a
canonical parent is required (macOS /var -> /private/var aliasing is the
typical trap) rather than silently following a symlinked alias.
"""

from __future__ import annotations

import argparse
import errno
import gzip
import hashlib
import io
import json
import os
import stat
import sys
import tarfile
import zlib
from pathlib import Path
from typing import Dict, List, Optional, Tuple

# ──────────────────────────────────────────────────────────────────────────────
# EXACT allowlist — no glob, no rglob, no discovery
# ──────────────────────────────────────────────────────────────────────────────

ALLOWLIST: Tuple[str, ...] = (
    "LICENSE", "portable/acceptance/acceptance.py",
    "portable/analysis/worker.py", "portable/bridge/Cargo.lock",
    "portable/bridge/Cargo.toml", "portable/bridge/src/lib.rs",
    "portable/bridge/src/main.rs", "portable/core/Cargo.lock",
    "portable/core/Cargo.toml", "portable/core/src/cue.rs",
    "portable/core/src/hold.rs", "portable/core/src/lib.rs",
    "portable/core/src/time.rs", "portable/host/analysis.py",
    "portable/host/server.py", "portable/host/translation_controller.py",
    "portable/session/__init__.py", "portable/session/cli.py",
    "portable/session/supervisor.py", "portable/shell/qt_spike.py",
    "portable/translation/__init__.py", "portable/translation/backend.py",
    "portable/translation/supervisor.py", "portable/translation/worker.py",
    "portable/ui/analysis-adapter.js", "portable/ui/analysis-client.js",
    "portable/ui/app.js", "portable/ui/bridge-client.js",
    "portable/ui/index.html", "portable/ui/media-audio.js", "portable/ui/state.js",
    "portable/ui/styles.css", "portable/ui/system-font.css",
)

MANDATORY_ROOT_MARKERS = (
    "portable/host/server.py",
    "portable/core/Cargo.toml",
    "portable/bridge/Cargo.toml",
)

# Per-file read bound (2 MiB): MAX_FILE_BYTES + 1 actual bytes are read.
MAX_FILE_BYTES = 2 * 1024 * 1024
# Total archive write bound (32 MiB) — enforced for dry-run AND real build.
MAX_TOTAL_BYTES = 32 * 1024 * 1024
READ_CHUNK = 64 * 1024

MODE_SOURCE = 0o644
MODE_EXECUTABLE = 0o755
OUTPUT_MODE = 0o644

MANIFEST_MEMBER = "SOURCE-MANIFEST.json"
BUNDLE_SCOPE = "source-only"

# Verification bounds for an UNTRUSTED archive (see verify_bundle).
MANIFEST_MAX_BYTES = 64 * 1024
# Tar stream overhead for the exact member count: 512-byte header per member,
# the two zero end blocks and the 10240-byte stream record padding.
VERIFY_TAR_OVERHEAD = (len(ALLOWLIST) + 1) * 512 + 1024 + 10240
# Bounded decompression target: sources + manifest + tar overhead (~33 MiB).
VERIFY_MAX_DECOMPRESSED = MAX_TOTAL_BYTES + MANIFEST_MAX_BYTES + VERIFY_TAR_OVERHEAD
# Compressed input must be a regular file no larger than this (gzip of our own
# tar never exceeds the decompressed size by more than this margin).
VERIFY_MAX_COMPRESSED = VERIFY_MAX_DECOMPRESSED + MANIFEST_MAX_BYTES

# Platform flags for exact byte IO:
#   O_NOFOLLOW — never follow the final open() component (POSIX; absent on
#                Windows, where the fstat dev/ino identity check covers it).
#   O_BINARY  — required on Windows, where os.open defaults to TEXT mode and
#                would translate CRLF <-> LF on read AND write. Sources are
#                hashed as EXACT raw bytes, never EOL-normalized, and the
#                archive stream is written byte-exact, so this is mandatory
#                wherever it exists (it is 0/absent on POSIX: no-op there).
_O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_O_BINARY = getattr(os, "O_BINARY", 0)


class BundleError(Exception):
    """Short, code-only failure; never carries raw paths."""
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _absolute_no_resolve(path: Path) -> Path:
    """Absolute + lexically normalized path WITHOUT following symlinks."""
    return Path(os.path.abspath(os.fspath(path)))


def _lstat(path: Path, code: str = "missing_file") -> os.stat_result:
    """lstat (never follows the final component)."""
    try:
        return os.lstat(path)
    except OSError as e:
        raise BundleError(code) from e


def _reject_symlink_components(path: Path, root: Path) -> os.stat_result:
    """lstat the final component and every component below root; any symlink
    (final or parent) is rejected before anything is opened. Returns the final
    component's stat as the identity anchor for the read."""
    final_st: Optional[os.stat_result] = None
    current = path
    while True:
        st = _lstat(current)
        if stat.S_ISLNK(st.st_mode):
            raise BundleError("symlink_rejected")
        if final_st is None:
            final_st = st
        if current == root:
            break
        if current.parent == current:
            raise BundleError("path_escape")  # root was never reached
        current = current.parent
    assert final_st is not None
    return final_st


def _read_bounded(path: Path, max_bytes: int, lstat_st: os.stat_result) -> bytes:
    """One os.open (O_NOFOLLOW + O_BINARY), fstat identity check, bounded read.

    O_NOFOLLOW (where available) refuses a final-component symlink swap after
    the lstat; without it the fstat dev/ino comparison fails closed BEFORE any
    byte is read, so outside bytes can never enter the bundle. O_BINARY keeps
    the read byte-exact on Windows (no CRLF/LF translation). Directory
    component races are out of scope (no openat traversal, see README).
    """
    try:
        fd = os.open(path, os.O_RDONLY | _O_NOFOLLOW | _O_BINARY)
    except OSError as e:
        if e.errno == errno.ELOOP:
            raise BundleError("symlink_rejected") from e
        raise BundleError("read_failed") from e
    try:
        try:
            st = os.fstat(fd)
        except OSError as e:
            raise BundleError("read_failed") from e
        if not stat.S_ISREG(st.st_mode):
            raise BundleError("not_regular_file")
        if (st.st_dev, st.st_ino) != (lstat_st.st_dev, lstat_st.st_ino):
            raise BundleError("symlink_rejected")
        chunks: List[bytes] = []
        remaining = max_bytes + 1
        while remaining > 0:
            try:
                chunk = os.read(fd, min(remaining, READ_CHUNK))
            except OSError as e:
                raise BundleError("read_failed") from e
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
    finally:
        try:
            os.close(fd)
        except OSError:
            pass  # read-only fd: close failure carries no data risk
    data = b"".join(chunks)
    if len(data) > max_bytes:
        raise BundleError("file_too_large")
    return data


def _has_shebang(content: bytes) -> bool:
    """Check shebang from already-read content prefix (no second read)."""
    return content.startswith(b"#!")


def _compute_hash(data: bytes) -> str:
    """SHA256 of exact bytes passed to archive."""
    return hashlib.sha256(data).hexdigest()


def _file_mode_from_content(content: bytes) -> int:
    """Mode from content prefix (shebang => executable)."""
    return MODE_EXECUTABLE if _has_shebang(content) else MODE_SOURCE


def _collect_and_verify(repo_root: Path) -> List[Tuple[str, bytes]]:
    """Verify every allowlist file exists, is regular, has no symlinked
    component, and reads within bounds. Returns (rel_path, bytes) sorted by
    rel_path. Same code path for dry-run and real build."""
    root = _absolute_no_resolve(repo_root)
    root_st = _lstat(root, "bad_repo_root")
    if not stat.S_ISDIR(root_st.st_mode):
        raise BundleError("bad_repo_root")
    portable_st = _lstat(root / "portable", "bad_repo_root")
    if not stat.S_ISDIR(portable_st.st_mode):
        raise BundleError("bad_repo_root")

    entries: List[Tuple[str, bytes]] = []
    total = 0
    for rel in ALLOWLIST:
        raw = root / rel
        # Symlink rejection (self + parents) BEFORE any open or resolve.
        final_st = _reject_symlink_components(raw, root)
        if not stat.S_ISREG(final_st.st_mode):
            raise BundleError("not_regular_file")
        try:
            raw.relative_to(root)
        except ValueError:
            raise BundleError("path_escape") from None

        content = _read_bounded(raw, MAX_FILE_BYTES, final_st)
        total += len(content)
        if total > MAX_TOTAL_BYTES:
            raise BundleError("archive_too_large")
        entries.append((rel, content))

    for marker in MANDATORY_ROOT_MARKERS:
        if not any(rel == marker for rel, _ in entries):
            raise BundleError("missing_marker")

    entries.sort(key=lambda e: e[0])
    return entries


def _manifest_bytes(entries: List[Tuple[str, bytes]]) -> bytes:
    """Canonical manifest bytes from the already-bounded bytes (no re-read):
    scope + one entry per file with path/sha256/size/mode, sorted by path, no
    self hash, no timestamp, no absolute path."""
    payload = {"scope": BUNDLE_SCOPE, "files": [
        {"path": rel, "sha256": _compute_hash(content), "size": len(content),
         "mode": _file_mode_from_content(content)}
        for rel, content in entries]}
    return (json.dumps(payload, sort_keys=True, indent=2) + "\n").encode("utf-8")


def _write_archive(out_fd: int, entries: List[Tuple[str, bytes]],
                   manifest_bytes: bytes) -> None:
    """Nested with-blocks: fdopen -> GzipFile -> tarfile.

    Every close runs and every close error propagates (nothing is swallowed).
    GzipFile.close() does NOT close an external fileobj, so the raw fdopen
    stream is closed by its own with-block; a failure anywhere leaves the
    partial output on disk as evidence (the caller never deletes it).
    """
    def add(tar: tarfile.TarFile, name: str, content: bytes) -> None:
        ti = tarfile.TarInfo(name=name)
        ti.size = len(content)
        ti.mtime = 0
        ti.mode = _file_mode_from_content(content)
        ti.uid = ti.gid = 0
        ti.uname = ti.gname = ""
        ti.type = tarfile.REGTYPE
        tar.addfile(ti, io.BytesIO(content))

    with os.fdopen(out_fd, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", mtime=0, compresslevel=9,
                           fileobj=raw) as gz:
            with tarfile.open(mode="w|", fileobj=gz,
                              format=tarfile.GNU_FORMAT) as tar:
                tar.encoding = "utf-8"
                for rel, content in entries:
                    add(tar, rel, content)
                add(tar, MANIFEST_MEMBER, manifest_bytes)


def _create_archive(output_path: Path, entries: List[Tuple[str, bytes]],
                    manifest_bytes: bytes) -> None:
    """Exclusive-create the deterministic archive (atomic O_EXCL, no rename)."""
    try:
        out_fd = os.open(output_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL
                         | _O_BINARY, OUTPUT_MODE)
    except FileExistsError:
        raise BundleError("output_exists") from None
    except OSError as e:
        raise BundleError("output_failed") from e
    try:
        _write_archive(out_fd, entries, manifest_bytes)
    except BundleError:
        raise
    except Exception as e:
        # Write or close failure (injected or real): one generic code, never a
        # traceback, and the partial output is preserved as evidence.
        raise BundleError("archive_failed") from e


def _validate_output(output_path: Path) -> Path:
    """Reject a symlinked output (final component OR any existing ancestor)
    BEFORE resolving, then return the absolute path for O_EXCL creation.
    resolve() would follow a dangling symlink and place the archive outside
    the requested location, so symlinks are rejected via lstat instead."""
    path = _absolute_no_resolve(output_path)
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        st = None  # absent is fine; O_EXCL decides
    except OSError as e:
        raise BundleError("output_failed") from e
    if st is not None:
        if stat.S_ISLNK(st.st_mode):
            raise BundleError("symlink_rejected")
        raise BundleError("output_exists")

    parent = path.parent
    while True:
        pst = _lstat(parent, "output_parent_missing")
        if stat.S_ISLNK(pst.st_mode):
            raise BundleError("symlink_rejected")
        if not stat.S_ISDIR(pst.st_mode):
            raise BundleError("output_parent_missing")
        if parent.parent == parent:
            break
        parent = parent.parent
    return path


def _result(entries: List[Tuple[str, bytes]], dry_run: bool,
            archive: Optional[str] = None) -> Dict:
    """Report carries only the relative manifest, a basename and the scope."""
    base: Dict = {"scope": BUNDLE_SCOPE, "dry_run": dry_run,
                  "total_files": len(entries),
                  "total_bytes": sum(len(c) for _, c in entries),
                  "files": {rel: _compute_hash(c) for rel, c in entries}}
    if archive is not None:
        base["archive"] = archive          # basename only, never absolute
        base["manifest"] = MANIFEST_MEMBER
    return base


def create_bundle(repo_root: Path, output_path: Path,
                  dry_run: bool = False) -> Dict:
    """Main entry point: create source bundle or dry-run list.

    Dry-run touches nothing on disk (no output parent creation, no archive, no
    output-path validation). Real builds fail closed on any write/close error
    and keep the partial output as evidence.
    """
    entries = _collect_and_verify(repo_root)
    if dry_run:
        return _result(entries, dry_run=True)
    out = _validate_output(output_path)
    _create_archive(out, entries, _manifest_bytes(entries))
    return _result(entries, dry_run=False, archive=out.name)


def _read_bounded_gzip(path: Path, max_bytes: int) -> bytes:
    """Decompress at most max_bytes + 1 bytes of the gzip stream at `path`.

    The path must be a regular file (a symlink or FIFO is refused) no larger
    than VERIFY_MAX_COMPRESSED, and the container must be deterministic
    (no FNAME flag, gzip mtime 0). Returning a bounded buffer lets the tar
    layer be parsed without any unbounded allocation: a compression bomb
    fails as archive_too_large instead of exhausting memory.
    """
    try:
        st = os.lstat(path)
    except OSError as e:
        raise BundleError("archive_unreadable") from e
    if not stat.S_ISREG(st.st_mode) or st.st_size > VERIFY_MAX_COMPRESSED:
        raise BundleError("archive_unreadable")

    chunks: List[bytes] = []
    remaining = max_bytes + 1
    try:
        with open(path, "rb") as raw:
            header = raw.read(10)
            if len(header) != 10 or header[0] != 0x1F or header[1] != 0x8B \
                    or header[2] != 8 or header[3] != 0 \
                    or int.from_bytes(header[4:8], "little") != 0:
                raise BundleError("archive_unreadable")  # not gzip / not deterministic
            raw.seek(0)
            with gzip.GzipFile(fileobj=raw) as gz:
                while remaining > 0:
                    chunk = gz.read(min(remaining, READ_CHUNK))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    remaining -= len(chunk)
    except (OSError, EOFError, ValueError, zlib.error) as e:
        raise BundleError("archive_unreadable") from e
    data = b"".join(chunks)
    if len(data) > max_bytes:
        raise BundleError("archive_too_large")
    return data


def _reject_duplicate_json_keys(pairs: List[Tuple[str, object]]) -> Dict:
    """object_pairs_hook: a duplicate JSON key is a hard failure."""
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise ValueError("duplicate JSON key")
    return dict(pairs)


def _strict_manifest(manifest_bytes: bytes, contents: Dict[str, bytes]) -> None:
    """Strictly validate the embedded manifest against the member bytes.

    Root keys must be exactly {scope, files}; each entry exactly {path, sha256,
    size, mode}; sha256 must be a string, size/mode real ints (bool rejected)
    agreeing with the data; duplicate JSON keys are rejected. Structural,
    type and unknown-key failures raise manifest_invalid; value disagreements
    raise the specific manifest_*_mismatch codes.
    """
    try:
        payload = json.loads(manifest_bytes.decode("utf-8"),
                             object_pairs_hook=_reject_duplicate_json_keys)
    except (UnicodeDecodeError, ValueError) as e:
        raise BundleError("manifest_invalid") from e
    if not isinstance(payload, dict) or set(payload) != {"scope", "files"}:
        raise BundleError("manifest_invalid")
    if payload["scope"] != BUNDLE_SCOPE:
        raise BundleError("manifest_invalid")
    files = payload["files"]
    if not isinstance(files, list) or not all(isinstance(f, dict) for f in files):
        raise BundleError("manifest_invalid")

    expected_paths = sorted(ALLOWLIST)
    if [f.get("path") for f in files] != expected_paths:
        raise BundleError("manifest_invalid")
    for entry in files:
        if set(entry) != {"path", "sha256", "size", "mode"}:
            raise BundleError("manifest_invalid")
        content = contents[entry["path"]]
        expected_mode = _file_mode_from_content(content)
        if not isinstance(entry["sha256"], str):
            raise BundleError("manifest_invalid")
        for key in ("size", "mode"):
            if isinstance(entry[key], bool) or not isinstance(entry[key], int):
                raise BundleError("manifest_invalid")
        if entry["sha256"] != _compute_hash(content):
            raise BundleError("manifest_hash_mismatch")
        if entry["size"] != len(content):
            raise BundleError("manifest_size_mismatch")
        if entry["mode"] != expected_mode:
            raise BundleError("manifest_mode_mismatch")


def verify_bundle(archive_path: Path) -> Dict:
    """Bounded verification of an existing bundle.

    Order of operations is safety-critical: the compressed size is bounded,
    decompression is capped (VERIFY_MAX_DECOMPRESSED + 1 bytes read), and tar
    members are iterated lazily (never getmembers) up to EXACTLY
    len(ALLOWLIST) + 1 entries. For each entry the EXPECTED name, regular-file
    type, absence of pax/special records, normalized metadata and the declared
    size are checked BEFORE any content is extracted, so duplicates, extras,
    directories, symlinks, hardlinks and oversized announcements are rejected
    without reading their data. Each extraction reads declared_size + 1 bytes
    only, sources accumulate against MAX_TOTAL_BYTES, and the manifest is
    bounded by MANIFEST_MAX_BYTES and parsed strictly.

    Bounds are guarantees only within these caps; anything beyond them (or a
    hostile environment outside the archive file itself) is out of scope.
    """
    path = _absolute_no_resolve(archive_path)
    data = _read_bounded_gzip(path, VERIFY_MAX_DECOMPRESSED)

    expected = sorted(ALLOWLIST) + [MANIFEST_MEMBER]
    contents: Dict[str, bytes] = {}
    source_total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as tar:
            for index, member in enumerate(tar):
                if index >= len(expected):
                    raise BundleError("member_mismatch")   # extra member
                name = member.name
                if name != expected[index]:
                    raise BundleError("member_mismatch")   # dup / unknown / order
                if not member.isfile() or member.pax_headers:
                    raise BundleError("member_mismatch")   # dir/symlink/hardlink/special
                if member.uid or member.gid or member.mtime != 0 \
                        or member.uname or member.gname:
                    raise BundleError("metadata_mismatch")
                is_manifest = name == MANIFEST_MEMBER
                cap = MANIFEST_MAX_BYTES if is_manifest else MAX_FILE_BYTES
                if member.size > cap:
                    raise BundleError("manifest_invalid" if is_manifest
                                      else "file_too_large")
                if not is_manifest:
                    source_total += member.size
                    if source_total > MAX_TOTAL_BYTES:
                        raise BundleError("archive_too_large")
                stream = tar.extractfile(member)
                if stream is None:
                    raise BundleError("member_mismatch")
                try:
                    content = stream.read(member.size + 1)
                except (OSError, EOFError) as e:
                    raise BundleError("archive_unreadable") from e
                finally:
                    stream.close()
                if len(content) != member.size:
                    raise BundleError("member_mismatch")
                if (member.mode & 0o777) != (MODE_SOURCE if is_manifest
                                             else _file_mode_from_content(content)):
                    raise BundleError("manifest_mode_mismatch")
                contents[name] = content
    except BundleError:
        raise
    except (tarfile.TarError, EOFError, OSError, ValueError) as e:
        raise BundleError("archive_unreadable") from e

    if set(contents) != set(expected):
        raise BundleError("member_mismatch")   # too few members
    if MANIFEST_MEMBER not in contents:
        # Defensive: the order check above already rejects a missing manifest;
        # this keeps the semantic code (never a KeyError) if that ever changes.
        raise BundleError("manifest_missing")
    _strict_manifest(contents[MANIFEST_MEMBER], contents)

    return {"scope": BUNDLE_SCOPE, "archive": path.name,
            "manifest": MANIFEST_MEMBER, "total_files": len(ALLOWLIST),
            "total_members": len(expected), "total_bytes": source_total,
            "verified": True}


# ──────────────────────────────────────────────────────────────────────────────
# CLI — codes only, no traceback, no absolute input paths in output
# ──────────────────────────────────────────────────────────────────────────────

def _default_repo_root() -> Path:
    """Fixed default root: exactly parents[2] of the shipped file, verified."""
    here = Path(__file__).resolve()
    root = here.parents[2]
    if (root / "portable" / "package" / "source_bundle.py").resolve() != here:
        raise BundleError("bad_repo_root")
    return root


def _fail(code: str) -> int:
    print(json.dumps({"ok": False, "error": code}), flush=True)
    return 2


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="source-bundle",
        description="Deterministic source-only bundle for Portable Next (VERIFY gate).")
    parser.add_argument("--repo-root", type=Path, default=None,
                        help="repo root (default: verified parents[2] of this file)")
    parser.add_argument("--output", type=Path, default=None,
                        help="output tar.gz path (must not exist)")
    parser.add_argument("--dry-run", action="store_true",
                        help="list relative files and hashes only, no archive")
    parser.add_argument("--verify", type=Path, default=None,
                        help="verify an existing bundle and exit (no build)")
    args = parser.parse_args(argv)
    if args.verify is None and args.output is None:
        parser.error("--output is required unless --verify is used")

    try:
        if args.verify is not None:
            print(json.dumps({"ok": True, **verify_bundle(args.verify)}), flush=True)
            return 0
        repo_root = args.repo_root if args.repo_root is not None else _default_repo_root()
        result = create_bundle(repo_root, args.output, args.dry_run)
    except BundleError as e:
        return _fail(e.code)
    except Exception:
        return _fail("internal_error")

    print(json.dumps({"ok": True, **result}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
