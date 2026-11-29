## v0.2.4-playback-20261128 — Playback Seek & Buffering Checkpoint

> **Owner-accepted v4.** Playback seek and buffering work well. This is a scoped checkpoint, not a full release.

### What is this?

A scoped Playback checkpoint: seek buffering, caption timing, live SRT, file caption status, and E2E playback seek test. Does NOT replace v0.2.3-appimage (latest stable).

### Evidence

- **89 tests PASS** locally (`QT_QPA_PLATFORM=offscreen`, pytest, 4 test files)
- **Native E2E PASS** — `tests/owner_round3/playback_seek_e2e.py` with real player
- **Owner approval** — v4 playback works very well, approved for publication
- **CI**: https://github.com/Tihulu/tihulu-media-center/actions/runs/46199904821

### Artifacts

| Asset | SHA256 |
|---|---|
| `current.AppDir.tar` | `91f2314f610689918ee14af8a938ed5f564db57bd5043bf229f1d2034cc11591` |
| `install.sh` | `04d280fec64839042d465739c33320580f3ab4645b5fac240c31eb37edcf94d4` |
| `tihulu-media-source-v0.2.4-playback-20261128.tar.gz` | `b75ea4d7db6db66121927cfd33def5d78fd41e2c40bbb6bcbcaade75e71da5d6` |

**Verify:** `sha256sum -c SHA256SUMS`

### Dependencies

Host runtime: Qt5 / KF5 / VLC / Python 3 / FFmpeg. Not a universal standalone installer.

### Source (Corresponding, source and included license notices)

- **Tag:** `v0.2.4-playback-20261128` at commit `c12128a2a534e2ef8c3fda4cadcc5e431d9ad583`
- **Upstream:** KDE Kaffeine `e7ea15b86dafed3b20b151cbcb080578ab8e2d5c` (v2.0.19)
- **Patch script:** `source/installed-package/kaffeine_next/patch_upstream.py`
- **Source archive:** `tihulu-media-source-v0.2.4-playback-20261128.tar.gz` (~9.6 MB, no .git metadata)
  - `verification-upstream/` — 358 files fully patched KDE Kaffeine source
  - `tihulu-media-center-source-c12128a/` — 579 git project source files
  - `LICENSE`, `NOTICE`, `LICENSES/`, `SOURCE-BUILD-INSTRUCTIONS.md`
- **Build instructions:** included in source archive and supplied separately as `SOURCE-BUILD-INSTRUCTIONS.md`. Build into a new directory; no installed application is replaced.

### Scope

This release is a scoped Playback checkpoint. It does NOT replace v0.2.3-appimage (latest stable release). General device acceptance remains limited.

### Source metadata correction (2026-11-29)

The release-asset manifest and checksums supersede historical metadata embedded in the immutable tag. The source archive contains no `.git` metadata; all 358 patched native source files were byte-compared with the accepted binary build tree. The 579 tagged project files are preserved verbatim. Old source-build instructions were replaced with isolated build/package commands and correct dependencies; no legal certification is claimed. The accepted binary and tag are unchanged. `SHA256SUMS` covers all other current release assets and intentionally excludes itself.
