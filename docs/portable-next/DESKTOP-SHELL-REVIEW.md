# Desktop-shell review disposition

Status: **no shell selected or installed**. Tauri v2 and Qt6/QML remain spike
candidates. Existing HTML UI reuse favors evaluating Tauri, not assuming its
media backend has parity with the owner-accepted player.

## Independently checked corrections

An additional Nemotron advisory recommended Tauri, but included unsupported
implementation/performance estimates and an incorrect file-dialog claim.
Those portions are not accepted as architectural evidence.

- Tauri's official dialog documentation explicitly states that Linux, Windows
  and macOS file-dialog APIs return filesystem paths. This is different from
  the browser File/blob picker. A Rust-side dialog/handle boundary can keep
  the selected native path out of renderer messages; do not assume the normal
  JavaScript dialog API automatically hides paths.
- Qt documents FFmpeg as its default desktop media backend, but explicitly
  warns that codec/format support is not identical across platforms and that
  hardware/backend behavior needs target-platform testing. Bundling Qt is
  not proof of universal MKV/HEVC playback.
- No measured RAM, cold-start, IPC-latency, implementation line count, delivery
  estimate or licensing-price evidence was supplied. Do not reuse the
  advisory's numeric estimates as requirements, measurements or commitments.
- WebView playback, a decoder sidecar and native video presentation are
  different problems. Linking FFmpeg does not make unsupported browser codecs
  work, nor prove GPU presentation, audio synchronization or accessibility.

## Proposed bounded spike — not implementation approval

Evaluate one isolated native open-dialog -> opaque handle -> actual player
path first, preserving the existing HTML UI where feasible. Record the native
decoder/presentation choice explicitly; if the browser cannot decode the
generated fixture, show that limitation rather than silently transcoding.

Measure cold startup and resource use in the actual spike. Test play/pause/
resume, forward/backward seek epochs, no path disclosure, teardown, keyboard
navigation and unsupported-format errors. Native Windows x64, macOS ARM64 and
Linux execution remain separate gates; CI for the Rust library is insufficient.

Keep packaging/signing, codec redistribution, dependency licenses and existing
GPL obligations as explicit review items. No legal-compliance certification or
automatic signing/notarization success is claimed.

## Official references independently read on 2026-11-29

- https://v2.tauri.app/plugin/dialog/
- https://doc.qt.io/qt-6/qtmultimedia-index.html

Current work remains the shared-media handle and supervised-analysis checkpoint,
not a premature Tauri/Qt migration or a hybrid dual-shell architecture.
