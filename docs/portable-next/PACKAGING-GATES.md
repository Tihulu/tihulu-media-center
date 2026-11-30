# Packaging Gates — Portable Next (bounded VERIFY plan, NOT a build)

**Status**: design/verification plan. No install, build, download, model or
release is authorized by this document. Author: independent read-only audit of
tracked sources at `ceee713` (branch `feat/portable-next`).

## 1. What the EXISTING green workflows actually build (not Portable Next)

| Workflow | What it really packages | Relevance here |
|---|---|---|
| `media-appimage-portable.yml` | `packaging/appimage/build-appimage.sh` copies `source/installed-package` (kaffeine_next/tv_center/textcenter) into an AppDir, glues libs, emits `AppRun` + `.desktop`, then a single-file AppImage | Linux media app only. **No portable UI/host/session/translation/Argos code.** |
| `media-stable-first.yml` (`native-disposable-build`) | CMake/Qt/KF5 native Kaffeine-derived build in an ephemeral HOME; `dpkg-deb --extract` reconstructs a standalone layout | Stable native disposable. **No Portable Next artifacts.** |
| `media-portable-next.yml` | Tests only: `python -B -m unittest discover -s portable -p test_check.py`, `python -B portable/check.py` on ubuntu-24.04 / windows-2022 / macos-15 (arm64 enforced) | **No packaging job exists.** |
| `media-gpl-source-delivery-27.yml`, `media-safe-distribution-packaging-24.yml`, `media-distribution-compliance-23.yml` | Source/license/distribution gates for the media app | Precedent patterns only. |

The inspected `packaging/appimage/build-appimage.sh`
hard-requires `source/installed-package` and never mentions `portable/`.
Claiming a Portable Next package from those workflows would be false.

## 2. Native shell (Nemotron) — separate track

The native wrapper assessment is owned separately; this document does not
compare or duplicate it.

## 3. Minimal Portable Next runtime inventory (per platform)

- **UI**: `portable/ui/{index.html,app.js,state.js,bridge-client.js,analysis-client.js,analysis-adapter.js,styles.css,system-font.css}` (node ≥20 syntax gate).
- **Python host**: `portable/host/server.py` + `analysis.py`/`media.py`/`translation_controller.py`; workers `portable/analysis/worker.py`, `portable/session/supervisor.py` + `session/cli.py`, `portable/translation/worker.py` + `translation/backend.py`/`supervisor.py`. A final manifest must include all transitive local imports, not just this inventory.
- **Rust**: `portable/bridge` and its local `portable/core` dependency (`cargo build --offline --locked`, `check.py:bridge-build`).
- **Optional native deps (owner-configured, never auto-installed)**: ffmpeg binary; whisper.cpp CLI + GGML model **or** faster-whisper + model dir; Argos package dir (`ctranslate2` + tokenizer model + `model/`).
- **Models are OWNER-EXTERNAL**: never bundled, downloaded, scanned or path-logged.
- Existing license/source-delivery tooling is precedent only; complete notices, redistribution rights and binary-to-corresponding-source proof for a new Portable Next bundle are **unknown** (not a legal claim).

## 4. Bounded deterministic VERIFY gates (no install)

1. **Manifest + no-home**: archive manifest lists only §3 files; no `$HOME`/XDG/settings capture; no network or model bytes in the archive (size + hash gates).
2. **Entry composition smoke (per OS)**: `python -B portable/host/server.py --help`, `portable/session/cli.py --help`, `portable/translation/worker.py --help` exit 0 dependency-free; `--bridge <missing>` fails before bind with a short code.
3. **Bad config before bind**: partial `--translation-*`/`--analysis-*` → exit 2, short code, no socket (extends `test_translation.ShippedHostCliConfigTests`).
4. **Synthetic playback cross-platform**: generated WAV + real Rust bridge + fixture workers, suite green (already: `portable/check.py` gates + 140 host tests).
5. **Bounded shutdown + owned-pid proof**: SIGINT (POSIX) / bounded terminate (Windows) exits; owned bridge/worker children reaped (EOF/Popen poll), no ResourceWarnings.
6. **Windows/macOS specifics (verify-only)**: executable launch semantics, Windows DLL search/sidecars, macOS dylib rpaths, arch (arm64 enforced on macOS by the workflow), no unintended native-library leakage into the UI dir.
7. **Rollback/no-overwrite**: package step must never touch the stable v0.2.4 install or snapshots; artifact name distinct.

## 5. HOLD

Local generated-input real ASR/Argos browser acceptance passed separately;
Windows/macOS inference, broader real-media and codec/audible-device parity,
full desktop packaging and any release/merge remain HOLD until their own gates pass.
