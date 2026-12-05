# Native Shell Assessment — provisional, not runtime evidence

## Evidence boundary

Tauri has not been built or tested for Portable Next. Existing real ASR/Argos
Linux acceptance used the OpenCode Chromium browser. A later, separate Linux
PySide6 QtWebEngine generated-WAV feasibility smoke passed (CP40), without
inference. Neither proves WebKitGTK compatibility, native inference, startup/
memory performance or broad codec behavior. Windows/macOS runtime is unverified.

## Two candidates

| Candidate | Potential fit | Unverified costs/risks |
|---|---|---|
| Tauri 2, system webview | Reuse the HTTP-served UI and small existing Rust bridge; evaluate a narrow lifecycle wrapper | OS webview media differences, Linux WebKitGTK/runtime dependencies, Python distribution, capabilities/navigation configuration |
| PySide6 QtWebEngine | Reuse the HTTP-served UI with a Python lifecycle wrapper | QtWebEngine/Chromium distribution size, Python/Qt dependencies, codec build flags and redistribution obligations |

QtWebEngine HTML video is not QtMultimedia/QMediaPlayer. QtMultimedia's backend
support cannot establish this UI's codec support. Both candidates require
actual representative media tests on each target OS. No HEVC/MKV guarantee.

## Required architecture

- Load the explicit loopback host URL, keeping its actual HTTP origin and
  existing client/origin checks. Custom-scheme loading would require a separate
  security design; it is not automatically equivalent.
- Do not grant remote pages privileged IPC. Tauri 2 uses capability/permission
  configuration, not a claimed v1 allowlist. Navigation, new windows and remote
  requests must be constrained and tested explicitly in either candidate.
- Native file selection, if added, passes the chosen path only to the host for
  retained-handle serving. Renderer path secrecy is a design requirement, not
  an inherent QFileDialog/Tauri guarantee.
- Window close must explicitly signal, wait and reap the owned host/bridge and
  worker tree with bounded escalation. Framework lifecycle events, atexit or
  killing a sidecar alone do not prove descendant cleanup.
- Models remain owner-external and explicitly configured. No model discovery,
  downloads, bundling or redistribution is authorized. Python/native-runtime
  redistribution and complete third-party notices need independent review.

## Bounded next gate

Tauri 2 is a **provisional spike candidate**, not a selected implementation.
First inspect available build/runtime prerequisites without installing anything.
If already available, an isolated Linux synthetic-media window may measure
load, pause/seek, navigation denial and owned-process shutdown. Measure cold
startup and memory before comparing it with QtWebEngine. Windows/macOS proofs
are separate. Missing prerequisites mean HOLD, not automatic downloads.

Existing 1.51–1.59 s CLI timings measure native inference, not either wrapper;
they justify neither wrapper performance claims nor another Rust migration.

## Public references

- Tauri 2 capabilities: https://v2.tauri.app/security/capabilities/
- QtWebEngine features/codec build conditions:
  https://doc.qt.io/qt-6/qtwebengine-features.html

These current documentation pages are not a pinned dependency/runtime version
or packaging/license-completeness proof. No install, release or stable
application change has been performed.

## Read-only local prerequisite check

- WebKitGTK 4.1 pkg-config metadata absent; no cached Tauri 2 sources or Tauri
  CLI found. Tauri spike is HOLD without downloading prerequisites.
- GTK 3.24.41 metadata exists. Existing PySide6 QtWebEngineWidgets/Core imported
  successfully under isolated XDG directories; no window was created.
- Therefore a **Linux-only QtWebEngine feasibility spike** may use existing
  dependencies first. This is not a final shell choice and does not establish
  media compatibility, packaging, memory use, startup speed or Windows/macOS
  parity. No models/inference are needed for the initial synthetic-media spike.

That spike subsequently passed its bounded generated-WAV load/play/seek/pause,
denial and host-reap checks with one synthetic Qt input event (CP40). This
does not select QtWebEngine as the final shell or relax the remaining gates.
