# Portable Next — Source Bundle (VERIFY Gate)

Deterministic source-only packaging for the Portable Next runtime. This is a
**verification gate only**: no binary package, installer, AppImage, wheel, deb,
rpm or release is produced or authorized by this tooling, and the produced
archive is **not a runnable program** — bundled bytes are data and are never
executed by this tool.

The archive and its embedded manifest are the evidence for the PACKAGING-GATES.md
VERIFY gate 1 (Manifest + no-home).

## What Is Included — 33 files total (the helper is one of the 33, not +1)

Fixed allowlist, relative to the repo root, containing **exactly 33 files**:

- `LICENSE` — root license notice
- `portable/acceptance/acceptance.py` — the ONE runtime helper: `portable/shell/qt_spike.py`
  dynamically imports it (`_load_acceptance()`), so it ships despite the
  `acceptance/` exclusion. It is counted **inside** the 33 — the total is 33,
  not 33 + 1.
- `portable/analysis/worker.py`
- `portable/bridge/Cargo.lock`, `Cargo.toml`, `src/lib.rs`, `src/main.rs`
- `portable/core/Cargo.lock`, `Cargo.toml`, `src/{cue,hold,lib,time}.rs`
- `portable/host/analysis.py`, `server.py`, `translation_controller.py`
- `portable/session/{__init__.py,cli.py,supervisor.py}`
- `portable/shell/qt_spike.py`
- `portable/translation/{__init__.py,backend.py,supervisor.py,worker.py}`
- `portable/ui/{analysis-adapter.js,analysis-client.js,app.js,bridge-client.js,
   index.html,media-audio.js,state.js,styles.css,system-font.css}`

A built archive therefore holds **34 members**: the 33 sources above plus
`SOURCE-MANIFEST.json`. There is no discovery, no glob, no rglob and no Git
tracking claim; membership is only ever the fixed allowlist.

## What Is Excluded (never included, by design and not by scanning)

- `tests/`, `fixtures/`, `acceptance/` — except the single runtime helper above
- `__pycache__/`, `.pytest_cache/`, `target/`, `node_modules/`, `.git/`, `temp/`,
  `helpers/`
- `models/`, `media/`, `private/`, `assets/`, `installed-package/`
- `README.md`, `package.json`, `.gitignore`, `worker_fixture.py`, `measure_bridge.py`
- Any symlink, as final component or as any parent component, of any allowlisted
  path or of the output path
- Files over 2 MiB (per-file read bound) or a total over 32 MiB (write bound)

## Archive Properties (Deterministic)

- POSIX paths (`/`, no backslashes), `uid=0`, `gid=0`, `mtime=0`, empty
  `uname`/`gname`, GNU tar format, UTF-8
- gzip `mtime=0` with an empty filename ⇒ identical bytes on repeat builds
- Content-derived member modes: `0o755` when the bytes start with `#!`, else `0o644`
- Member order: the 33 sources sorted by POSIX path, then the manifest last
- Repeat builds to different output names are byte-identical across processes

## Manifest — inside the archive and on stdout

`SOURCE-MANIFEST.json` is an **additional archive member** (the last one), not
only an external dict. It is computed from the very same already-bounded bytes
that were written, so it always matches the archive:

```json
{
  "scope": "source-only",
  "files": [
    {"mode": 420, "path": "LICENSE", "sha256": "…", "size": 1762},
    {"mode": 493, "path": "portable/acceptance/acceptance.py", "sha256": "…", "size": 17317}
  ]
}
```

- entries sorted by relative `path`; no self hash for the manifest itself, no
  timestamp, no absolute path, no dependency data
- canonical bytes (`sort_keys`, `indent=2`, trailing newline) so the member is
  itself byte-reproducible
- the same map is printed on stdout as `"files": {"relative/path": "sha256"}`

## Usage

```bash
# Dry-run: list files and hashes only (no archive, no output path touched)
python -m portable.package.source_bundle \
    --repo-root /path/to/portable-next \
    --output /tmp/bundle.tar.gz \
    --dry-run

# Create archive (output must NOT exist — exclusive create)
python -m portable.package.source_bundle \
    --repo-root /path/to/portable-next \
    --output /tmp/bundle.tar.gz

# Verify an existing bundle (members, order, metadata, manifest)
python -m portable.package.source_bundle --verify /tmp/bundle.tar.gz
```

`--repo-root` may be omitted: the default is exactly `parents[2]` of the shipped
file and is verified at startup (a wrong location fails with `bad_repo_root`).

Output (stdout, JSON — codes only, never a traceback, never an absolute input
path; the archive is reported by basename and the manifest by relative member
name):

```json
{
  "ok": true,
  "scope": "source-only",
  "files": {"portable/host/server.py": "a1b2c3…", "…": "…"},
  "total_files": 33,
  "total_bytes": 593151,
  "archive": "bundle.tar.gz",
  "manifest": "SOURCE-MANIFEST.json",
  "dry_run": false
}
```

Error output:

```json
{"ok": false, "error": "output_exists"}
```

### Error codes

| code | meaning |
| --- | --- |
| `bad_repo_root` | `--repo-root` missing, not a dir, not this project, or symlinked |
| `missing_file` | an allowlisted path is absent |
| `not_regular_file` | an allowlisted path is not a regular file |
| `symlink_rejected` | symlink as input component or output component/parent |
| `path_escape` | containment violation (defense in depth) |
| `read_failed` | I/O error while reading a source file |
| `file_too_large` | a source file exceeds the 2 MiB read bound |
| `archive_too_large` | total would exceed the 32 MiB bound (dry-run and real) |
| `output_exists` | output path already exists (exclusive create) |
| `output_parent_missing` | output parent missing or not a directory |
| `output_failed` | output path could not be opened |
| `archive_failed` | archive write or close failure (see "Failure handling") |
| `archive_unreadable` | `--verify` target unreadable, not gzip, not deterministic, or truncated |
| `manifest_missing` / `manifest_invalid` | manifest member absent, wrong structure/keys/types |
| `manifest_hash_mismatch` / `manifest_size_mismatch` / `manifest_mode_mismatch` | manifest disagrees with the archive |
| `member_mismatch` / `member_order` / `metadata_mismatch` | member set, order or tar metadata invalid |
| `internal_error` | unexpected exception (fallback, still no traceback) |

## Failure Handling

- The output stream is built as nested `with` blocks: `os.fdopen` →
  `gzip.GzipFile` → `tarfile`. `GzipFile.close()` does not close an external
  `fileobj`, so the raw descriptor is closed by its own block; **every close
  runs and every close error propagates**. Nothing is swallowed in a `finally`.
- Any write or close error maps to the single generic code `archive_failed`
  (OSError included); the CLI prints the code and exits 2 — never a traceback,
  never an absolute input path.
- A failed build **keeps the partial output file** as failure evidence; it is
  never deleted. Success is only reported when every stream closed cleanly.
- Nothing is fsynced: durability and crash-safety are deliberately not claimed.

## Input and Output Path Safety

- Source reads use a single `os.open` with `O_NOFOLLOW` (where available),
  an `fstat` regular-file check and a dev/ino identity comparison against the
  lstat taken before the open. A final-component symlink swap after the check
  therefore fails closed **before any byte is read**, also on platforms without
  `O_NOFOLLOW`. Documented limit: this is not a fully adversarial
  directory-race guarantee — there is no `openat` traversal — so the verified
  repo root and every component below it is the trust boundary.
- The output path is checked with `lstat` **before** it is resolved: a dangling
  symlink, or any symlinked parent, is rejected instead of being followed, so
  no file is created outside the requested location. `resolve()` is never used
  on the output. Creation stays atomic via `O_WRONLY|O_CREAT|O_EXCL`; an
  existing file is refused and left byte-identical (`output_exists`).
- Dry-run performs **no** output-path validation and creates nothing: a
  non-existent parent or a dangling output symlink does not fail the dry-run.
- Bounds are identical in dry-run and real builds: each source is read to
  `MAX_FILE_BYTES + 1` bytes (so an exact-bound file is accepted and one byte
  more is rejected), and the running total is capped at 32 MiB.
- **Byte-exact by design**: reads and writes use `O_BINARY` wherever the OS
  provides it (mandatory on Windows, where `os.open` defaults to text mode).
  Hashes always cover the raw bytes — a CRLF source is hashed and archived as
  CRLF, never EOL-normalized. Determinism is claimed only for identical input
  bytes, never across checkouts that normalize line endings differently.

## Output Parent Policy (strict, by design)

`--output` must live under a **canonical, existing parent directory**: the
final component *and every existing ancestor* must be a real directory, never
a symlink, so a symlinked alias can never silently redirect the archive
outside the requested location. This is intentional and is **not** weakened
for convenience.

Practical consequence: on macOS, `tempfile`/`$TMPDIR` paths start with
`/var/folders/...` while `/var` is a symlink to `/private/var`, so such a path
is refused with `symlink_rejected`. Callers (and this tool's own tests)
canonicalize their temporary root first — `Path(tempfile.mkdtemp()).resolve()`
— and then use that real path. Arbitrary dangling output symlinks and
symlinked output parents remain rejected in every case.

## Verification (bounded — treat the archive as untrusted input)

`--verify` treats the archive as hostile input and bounds every step:

1. **Compressed input bound** — the path must be a regular file (a symlink or
   FIFO is refused) no larger than `VERIFY_MAX_COMPRESSED`, and the gzip
   container must be deterministic: no `FNAME` flag and gzip `mtime == 0`
   (a rebuilt container with a different mtime is refused, because
   verification also claims that determinism metadata).
2. **Decompression cap** — at most `VERIFY_MAX_DECOMPRESSED + 1` bytes
   (32 MiB sources + 64 KiB manifest + tar overhead ≈ 33 MiB) are read into a
   bounded buffer, so a compression bomb fails as `archive_too_large` instead
   of exhausting memory.
3. **Lazy member iteration** — tar entries are iterated one at a time (never
   `getmembers()`) and at most exactly `len(ALLOWLIST) + 1` (34) entries.
4. **Check before extraction** — for each entry the *expected* name in exact
   order, regular-file type (directory/symlink/hardlink/FIFO/device refused),
   absence of pax/special records, normalized `uid`/`gid`/`mtime`/`uname`/
   `gname` and the declared size are verified **before** any content is
   extracted. Duplicates, extras and oversized announcements are therefore
   rejected with no data read at all.
5. **Bounded extraction** — each member is read to `declared_size + 1` bytes
   only; a short or long read is rejected. Sources accumulate against
   `MAX_TOTAL_BYTES`, the manifest against `MANIFEST_MAX_BYTES` (64 KiB).
6. **Strict manifest** — root keys exactly `{scope, files}`, entry keys exactly
   `{path, sha256, size, mode}`, `sha256` a 64-hex string, `size`/`mode` real
   ints (bool rejected) agreeing with the bytes, duplicate JSON keys rejected.

What is **not** guaranteed: anything beyond those caps, archives split or
concatenated outside the format, a hostile filesystem around the archive file
(symlinked paths are refused, but a racing directory is out of scope), and
Gzip/zlib-level edge cases outside the caps above. Verification proves member
set, order, metadata, manifest agreement and container determinism — it does
not re-audit the sources themselves.

```bash
# 1. Verify the built archive (bounded, see above)
python -m portable.package.source_bundle --verify bundle.tar.gz

# 2. Independent listing (33 sources + SOURCE-MANIFEST.json, nothing else)
tar -tzf bundle.tar.gz | sort

# 3. Determinism: two runs, different names, identical bytes
python -m portable.package.source_bundle --repo-root … --output a.tar.gz
python -m portable.package.source_bundle --repo-root … --output b.tar.gz
cmp a.tar.gz b.tar.gz
```

## Testing

```bash
python -m portable.package.test_source_bundle      # 42 tests
python -W error::ResourceWarning -m unittest discover \
    -s portable/package -p "test_source_bundle.py"
```

Coverage: dry-run listing and bounds; two-run byte identity; archive metadata
and member order; embedded manifest exactness (independently recomputed bytes,
no self hash / timestamp / absolute path); manifest-vs-archive agreement;
exclusive create and existing file preserved; dangling and parent-symlink
outputs rejected before any creation; parent-symlink input rejection; injected
write and close errors mapping to `archive_failed` with the partial output
kept and no ResourceWarning; a final-component symlink race simulated through
`unittest.mock` on `os.open`/`os.read` (with and without `O_NOFOLLOW`) proving
no outside byte is read; exact per-file bound (2 MiB accepted, +1 rejected);
total bound in dry-run and real runs; CLI hygiene (no traceback, no absolute
paths); the verified default root; allowlist integrity (33 entries, no absolute
or `..` paths); CRLF sources hashed and archived as exact raw CRLF (no EOL
normalization, proven against the LF-normalized hash); read/write `open()`
flags pinned to `O_RDONLY|O_NOFOLLOW|O_BINARY` and
`O_WRONLY|O_CREAT|O_EXCL|O_BINARY`; a Linux-runnable reproduction of the macOS
`/var -> /private/var` temp alias showing the strict refusal through the alias
and success from the canonicalized test-owned root; the fixture is written as
explicit bytes (never `write_text`) so expectations never depend on platform
newline translation. Untrusted-archive verification: real compression bomb refused
by the decompression cap (patched small bound), a lying oversized tar size
field refused without extraction, directory/symlink/hardlink/pax/duplicate
members refused, corrupt and truncated gzip refused, non-deterministic gzip
mtime and `FNAME` containers refused, uid/gid/mtime/uname/gname and manifest
mode normalization enforced on every member, and manifest rejection for
unknown root/entry keys, wrong types (including bool), duplicate JSON keys,
wrong scope and tampered hashes.

Tests use `tempfile` fixtures only. No archive is published, no network or
model bytes are read, and nothing outside the tests' own temporary directories
is written.

## License Scope

The `LICENSE` file at the repo root is a **preliminary license scope notice**,
not a blanket grant. It documents KDE Kaffeine (GPL upstream component),
TIHULU's explicitly SPDX-marked GPL-2.0-or-later modifications, and separately
licensed optional AI model downloads (e.g. CC-BY-NC-4.0).
**PUBLIC RELEASE, MERGE, INSTALLER PUBLICATION AND COMMERCIAL REDISTRIBUTION:
HOLD.**

The bundle carries this notice verbatim and the manifest is a source inventory
only. No GPL corresponding-source completeness is verified by this tooling, and
no parity with an installed or binary package is proven.

## Integration with PACKAGING-GATES.md

This tool satisfies **VERIFY Gate 1**: "Manifest + no-home — archive manifest
lists only §3 files; no `$HOME`/XDG/settings capture; no network or model bytes
in the archive (size + hash gates)." The manifest is inside the archive and
also returned on stdout, so a reviewer can check the archive against a gate
without trusting the producing process.

## No Claims

- This is NOT a binary package, AppImage, wheel, deb, rpm, or installer
- The archive is NOT runnable; nothing in it is executed by this tooling
- This does NOT verify GPL corresponding-source completeness
- This does NOT prove Portable Next installed/binary package parity
- This does NOT authorize release, merge, or distribution
- All public releases remain **HOLD** per PACKAGING-GATES.md §5
