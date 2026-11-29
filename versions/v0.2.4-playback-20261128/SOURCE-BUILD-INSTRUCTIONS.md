# v0.2.4-playback-20261128: corresponding source and isolated build

Release source commit: `c12128a2a534e2ef8c3fda4cadcc5e431d9ad583` (immutable tag `v0.2.4-playback-20261128`).
Upstream: KDE Kaffeine `e7ea15b86dafed3b20b151cbcb080578ab8e2d5c` (2.0.19).

## Contents

- `verification-upstream/`: all 358 files of the fully patched native source tree,
  byte-compared with the tree used for the accepted binary; no `.git` metadata.
- `tihulu-media-center-source-c12128a/`: all 579 Git-tracked files from the tag,
  including Python sources, patch/build scripts, licenses and tests. Its version
  metadata is historical; the release-asset manifest supersedes that old manifest.
- Root LICENSE and NOTICE: copied verbatim from the tagged project. Upstream
  COPYING and additional notices remain in their original source locations.

No model weights, owner recordings/settings, private Git logs or build caches
were added. This archive is source code, not an installer or model bundle.

## Build dependencies (Ubuntu 24.04 / compatible Qt5/KF5 systems)

The following command installs system build packages; review it before use.
It was NOT run on the owner's machine as part of this publication cleanup.

```sh
sudo apt-get update
sudo apt-get install -y --no-install-recommends \
  build-essential git cmake ninja-build pkg-config extra-cmake-modules \
  qtbase5-dev libqt5x11extras5-dev libkf5coreaddons-dev libkf5dbusaddons-dev \
  libkf5i18n-dev libkf5kio-dev libkf5solid-dev libkf5widgetsaddons-dev \
  libkf5windowsystem-dev libkf5xmlgui-dev libvlc-dev libx11-dev libxss-dev \
  libdvbv5-dev libudev-dev libqt5sql5-sqlite vlc python3 python3-pyqt5 \
  python3-pytest python3-numpy ffmpeg fonts-dejavu-core
```

## Build without replacing any installed application

Extract this archive into a new directory, then enter its `v0.2.4-playback-20261128` directory.
The included native tree is ALREADY PATCHED: do not run patch_upstream.py on it.
Use system Qt rather than an unrelated Conda Qt environment.

```sh
export PATH=/usr/bin:/bin
unset CMAKE_PREFIX_PATH LD_LIBRARY_PATH QT_PLUGIN_PATH QT_QPA_PLATFORM_PLUGIN_PATH
cmake -S verification-upstream -B build -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF \
  -DQt5_DIR=/usr/lib/x86_64-linux-gnu/cmake/Qt5
cmake --build build --parallel 2
mkdir -p output
bash tihulu-media-center-source-c12128a/packaging/appimage/build-appimage.sh \
  --binary "$PWD/build/src/kaffeine" --output "$PWD/output/tihulu-playback.AppImage"
```

Without appimagetool this produces an AppDir tar archive instead of an AppImage.
With appimagetool available, that optional tool may fetch an AppImage runtime.
The source/package build does not install AI models or replace an installation.
The accepted published AppDir uses host Qt5/KF5/VLC/Python/FFmpeg libraries;
it is not a universal self-contained binary. Exact rebuilt binary hashes are
not promised across differing compilers, dependency versions or build paths.

## Regression tests (no model or tuner required)

```sh
cd tihulu-media-center-source-c12128a
QT_QPA_PLATFORM=offscreen /usr/bin/python3 -m pytest \
  tests/test_file_caption_status.py tests/test_file_caption_clock.py \
  tests/test_media_owner_round3.py tests/test_stable_first_feature_parity.py -q
```

Recorded release evidence: 89 tests PASS, CI run 46199904821 at the release
commit. Native GUI/E2E inference used a delayed ASR stub, not real-model quality
acceptance. General hardware/model/translation acceptance remains limited.
Use the separately supplied SHA256SUMS to verify release assets. Checksums are
not embedded here, avoiding circular source-archive/self-checksum references.

## License

See the complete LICENSE, NOTICE, upstream COPYING and source-specific notices.
This distribution supplies source alongside the binary; it does not assert a
legal certification or invent additional license sections.
