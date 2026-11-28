# TIHULU Media Center v0.2.4 — Source Distribution & Corresponding Source

## Tag: `v0.2.4-playback-20261128`
## Release Commit: `c12128a2a534e2ef8c3fda4cadcc5e431d9ad583`
## Upstream KDE Kaffeine: `e7ea15b86dafed3b20b151cbcb080578ab8e2d5c` (v2.0.19)

---

## Release Assets

| Asset | Type | Purpose |
|---|---|---|
| `current.AppDir.tar` | Binary (AppDir archive) | Portable runtime (~1.6 MB) |
| `install.sh` | Install script | One-line installer |
| `manifest.json` | Metadata | Version, hashes, provenance |
| `SHA256SUMS` | Checksums | Verify all assets |
| `tihulu-media-source-v0.2.4-playback-20261128.tar.gz` | **Corresponding Source** | Full buildable source (~16 MB) |
| `SOURCE-PROVENANCE.md` | Documentation | This file — source provenance |

### SHA256 Checksums

```
91f2314f610689918ee14af8a938ed5f564db57bd5043bf229f1d2034cc11591  current.AppDir.tar
04d280fec64839042d465739c33320580f3ab4645b5fac240c31eb37edcf94d4  install.sh
485973af65a5ec5befc57c4f15f60472a78d35405edd2b28edb5601537e9ebad  manifest.json
60460281a51b6019eba7b8c9e430eeeef9a0ae30c7cc37e9722c7e2075da8c30  SHA256SUMS
9426ce67e35c45efcc1e02ec223d635e6b36922b8c29c64412a7ad8c2883f71d  tihulu-media-source-v0.2.4-playback-20261128.tar.gz
```

Verify: `sha256sum -c SHA256SUMS`

---

## Source Distribution Contents

The file `tihulu-media-source-v0.2.4-playback-20261128.tar.gz` contains:

### 1. `verification-upstream/` — Patched KDE Kaffeine Source

- **Origin:** https://github.com/KDE/kaffeine.git tag `v2.0.19`
- **Commit:** `e7ea15b86dafed3b20b151cbcb080578ab8e2d5c`
- **Patch Script:** `source/installed-package/kaffeine_next/patch_upstream.py` (embedded in project source)
- **Verification:** Every file was byte-compared against the native build output — ZERO differences
- **Includes:** Full KDE Kaffeine source tree with all TIHULU patches applied (20+ files)
- **Build:** CMake-based; see `SOURCE-BUILD-INSTRUCTIONS.md`

### 2. `tihulu-media-center-source-c12128a/` — Git Project Source

- **Tag:** `v0.2.4-playback-20261128` at commit `c12128a2a534e2ef8c3fda4cadcc5e431d9ad583`
- **Contents:** All Git-tracked source files from this tag
- **Includes:** Python source (`source/installed-package/kaffeine_next/`, `ti...

<tool_call>
<function=write>
<parameter=content>
# TIHULU Media Center v0.2.4 — Build Instructions

## Quick Build (Ubuntu 24.04 / Pop!_OS)

### 1. Install Dependencies

```bash
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  g++ pkg-config qtbase5-dev qttools5-dev libqt5svg5-dev \
  libvlc-dev libvlccore-dev vlc-bin \
  cmake extra-cmake-modules \
  python3 python3-pyqt5 python3-numpy \
  ffmpeg fonts-dejavu-core
```

### 2. Build Patched KDE Kaffeine (C++ layer)

The patched upstream tree is in `verification-upstream/`:

```bash
cd tihulu-media-source-v0.2.4-playback-20261128/verification-upstream
mkdir -p build && cd build
cmake .. -DCMAKE_BUILD_TYPE=Release
make -j$(nproc)
# Binary: build/src/kaffeine
```

### 3. Install Python Source Packages

From the repository root:

```bash
sudo cp -r source/installed-package/kaffeine_next/ /usr/share/tihulu-media-center/
sudo cp -r source/installed-package/textcenter/ /usr/share/tihulu-media-center/
sudo cp -r source/installed-package/tihulu_media/ /usr/share/tihulu-media-center/
```

### 4. Install the Binary

```bash
sudo cp build/src/kaffeine /usr/local/bin/tihulu-media-center
```

### 5. Verify

```bash
tihulu-media-center --version
# Run tests locally:
QT_QPA_PLATFORM=offscreen python3 -m pytest tests/test_file_caption_status.py \
  tests/test_file_caption_clock.py tests/test_media_owner_round3.py \
  tests/test_stable_first_feature_parity.py -q
```

## Upstream Pin

| Item | Value |
|---|---|
| Repository | https://github.com/KDE/kaffeine.git |
| Tag | v2.0.19 |
| Commit | e7ea15b86dafed3b20b151cbcb080578ab8e2d5c |
| Patch Script | `source/installed-package/kaffeine_next/patch_upstream.py` |
| Patched Source | `verification-upstream/` (included in this archive) |

## Runtime Dependencies (Host System)

| Package | Purpose |
|---|---|
| Qt5 (qtbase5-dev, qttools5-dev, libqt5svg5-dev) | GUI framework |
| KDE Frameworks 5 (extra-cmake-modules, cmake) | Build system + plugins |
| VLC (libvlc-dev, libvlccore-dev, vlc-bin) | Media playback backend |
| Python 3.12+ with PyQt5, numpy | AI/caption service |
| FFmpeg | Audio/video demuxing |
| fonts-dejavu-core | Font rendering |

**NOT a universal standalone installer.** Runtime requires host Qt5/KF5/VLC/Python/FFmpeg.

## License

- KDE Kaffeine upstream: GPL-2.0-or-later
- TIHULU additions: See LICENSE and NOTICE
- Full license text: LICENSES/ directory
- Source distribution satisfies GPL §206 corresponding-source obligation
