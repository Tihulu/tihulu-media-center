# Portable Next — Feature Preservation Gate

A small, deterministic, fail-closed **structural** gate for the Portable Next
migration contract. It answers exactly two questions and nothing else:

1. **Is the preservation registry well-formed and referentially honest?**
   (`--check`)
2. **Is the migration ready to be called feature-preserving?**
   (`--require-ready`)

**A structural PASS is not runtime parity.** Nothing here executes a feature,
measures a runtime, or accepts a device. `--check` exits 0 on a valid registry
even while every candidate feature is `MISSING`; that is the honest current
state, not a green light.

## Usage

```bash
python portable/preservation/guard.py --check           # exit 0 = structurally valid
python portable/preservation/guard.py --require-ready   # exit 0 = ready, 3 = HOLD
```

Exit codes: `0` pass · `2` structural/reference error · `3` HOLD (not ready).
Both flags together or neither is a usage error. Stdout is one sanitized JSON
line (counts, IDs, statuses, blocker reasons only — never an absolute path, a
private value, raw git output or a worker log). Repo root is fixed by markers
(`portable/core/Cargo.toml`, `portable/host/server.py`); the registry is the
fixed public path `docs/portable-next/feature-preservation.json`; no arbitrary
include, no path scanning, no network, no installs.

## Registry contract

- `schema` is pinned; `baseline_ref` / `accepted_ref` are the two
  coordinator-approved refs only (frozen source baseline `7821769…`, protected
  release `c12128a…`). Any other ref, a relative or `..` path, an absolute
  path, a newline, or a `.git` component is refused.
- Baseline anchors are validated offline with a bounded
  `git cat-file -e <ref>:<path>` lookup per anchor; a bogus path blocks.
- `baseline_identity_verified` and `runtime_parity_verified` must be `false`.
  They exist so nobody can silently flip them: the guard rejects anything else,
  which keeps the overall verdict at HOLD until an owner review is recorded.
- Feature IDs are a **locked constant** in `guard.py`, compared exactly against
  the baseline document's stable ID set. A feature cannot be dropped from both
  the document and the registry to turn the gate green without a reviewable
  change to the guard code itself.
- Baseline status: `SOURCE` / `DOC_ONLY` / `UNRESOLVED` / `UNKNOWN`. A row with
  no resolvable source anchor keeps `anchors: []` and a short reason — an
  honest HOLD, never an invented path or a fabricated line number.
- Candidate status: `PRESERVED` / `PARTIAL` / `UNVERIFIED` / `MISSING`.
  `PRESERVED` additionally requires (mechanically) a non-empty entrypoint, a
  non-empty evidence list, and a verified data fixture. Presence of an evidence
  file is never read as runtime acceptance.
- Registry bound: 128 KiB, strict UTF-8, duplicate JSON keys rejected,
  non-finite numbers rejected, strict key sets and types.

## Readiness rule (frozen schema)

In THIS schema both global claims must be exactly `false`, and that is a HOLD
reason, never a verification. `--require-ready` therefore always reports
`baseline_identity_unverified` + `runtime_parity_unverified` in addition to any
per-feature blocker, and **can never exit 0 in the initial schema**. A future
verified state requires a deliberate schema evolution (a new guard version and
an owner-review record), not a flag flip: setting either flag to `true` is a
structural error (exit 2), so self-attestation cannot smuggle readiness.

Ready additionally requires every required feature `PRESERVED` with a
non-empty entrypoint, non-empty public evidence and a verified data fixture.
One counterfeit `PRESERVED` row cannot green a blocked matrix; deleting a row
cannot either — both are structural failures.

Plus the registry's ID set is compared against **both** the locked constant and
the baseline document's own table, so dropping a feature from the document alone
is also detected.

## Path and reference rules

- Every registry path must be `/`-separated, POSIX-ASCII segments
  (`[A-Za-z0-9._-]+`): no drive letters, no `:`, no control/NUL/space, no `.`,
  `..` or `.git`.
- Baseline anchors must live under `source/` and resolve to a **blob** at an
  approved ref (`git cat-file -t`, DEVNULL stderr, 2 s per probe, ≤8 anchors per
  feature, ≤128 overall, 15 s total deadline). A TREE, a missing path, a
  timeout or an OSError is a generic failure code, never a traceback and never
  raw git output. A cited anchor `line` is **syntax-only metadata**: the guard
  does not prove the line's content, only that the blob exists.
- Candidate entrypoints must be **existing regular files** under `portable/`
  (lstat `S_ISREG`, no symlink following); evidence must be an existing regular
  file under `docs/portable-next/evidence/` or a `portable/` test source. Only
  metadata (lstat) is ever checked — file contents are never read, and presence
  is never read as runtime acceptance.
- The registry itself is read only after every parent component is verified to
  be a real directory inside the verified root, then bounded (128 KiB, actual
  `size+1` bytes), `O_NOFOLLOW` + `O_BINARY`, lstat→open→fstat **device+inode
  comparison** so a swapped file is refused before a single byte is read, and
  repo containment enforced in production. A symlink (final or parent), a
  directory, an absent, oversized or swapped file fails closed before parsing.
- The report only ever emits LOCKED baseline IDs and allowlisted statuses, and
  carries no counts/ids at all when the matrix has any schema error, so a
  malformed or private id/status can never be echoed.

## Tests

```bash
python -m unittest discover -s portable/preservation -p "test_guard.py" -v
```

Real temporary registry copies (never the repo file, never a Git write) plus
the real shipped CLI cover: the 59-feature registry; a forged all-`PRESERVED`
registry that still HOLDs on the frozen global flags; self-attested `true`
flags rejected structurally; a missing data fixture; deleting a feature; a
feature removed from the baseline DOCUMENT (caught by the cross-check); the
DOC ID set vs the locked constant; counterfeit flags; unknown statuses;
repeated IDs; unsupported refs and unsafe paths (drive, colon, `..`, space);
duplicate JSON keys; non-finite values; truncation, empty, oversized and
symlinked registries; candidate/evidence existence and symlink refusal; real
`git cat-file -t` integrity (blob vs TREE) and the mocked bounded lookup; and
the real CLI exits for `--check`, `--require-ready` and the no-mode case.