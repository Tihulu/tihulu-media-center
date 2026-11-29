# Portable Next checkpoints

## CP0 — isolated plan, 2026-11-29

- Created `feat/portable-next` from verified GitHub main
  `f4e2c3be7d57775dbbb75058b02feac23b6dcad6`.
- Existing Playback worktree and untracked `workspace/` preserved.
- Rust/Cargo and Node/npm are available; no toolchain installation performed.
- Public Step 5 Preview and Nemotron 3 Ultra 550B model IDs verified available.
- No app/model/tuner launched, settings changed, release moved or merge made.
- Next: independently implement `portable/core/` and `portable/ui/`; verify
  results, add CI and record measured evidence.
- HOLD: all Portable Next implementation, desktop integration and platform
  runtime acceptance are not yet established.

## CP0.1 — preservation gate and platform CI definition, 2026-11-29

- Existing preservation suite independently rerun in the isolated worktree:
  115 tests passed in 34.07 seconds. This is not new-platform runtime evidence.
- Added `media-portable-next.yml` for Linux x64, Windows x64 and macOS ARM64
  library/UI contracts. Workflow execution is still UNKNOWN; no CI pass claimed.
- Added `PARITY-AND-PERFORMANCE.md` separating existing functionality from
  portable implementation, integration, performance and physical-device gates.
- UI agent unit/contracts initially passed 101 tests independently, but actual
  browser inspection exposed CSS visibility and input defects. Corrections are
  in progress; the test count does not establish UI acceptance.
- Rust implementation is delegated to Step 5 Preview; independent acceptance
  is pending. Neither agent's unverified implementation is part of this
  documentation/CI checkpoint.
- No installation, model download, hardware access, merge, tag or publication.
