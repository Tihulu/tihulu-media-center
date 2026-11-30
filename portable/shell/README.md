# Portable Next — Linux Qt WebEngine feasibility spike

**Status: Linux generated-WAV feasibility PASS; production/runtime parity HOLD.** This directory is a bounded feasibility
experiment only. It is NOT a shell selection, NOT parity, NOT packaging, and
it makes no codec or inference claim. The native shell (Nemotron) is assessed
separately and is not compared here.

Actual Linux runs first rejected programmatic playback with NotAllowedError.
A later bounded run used one synthetic Qt click inside the owned window,
confirming generated-WAV load/play/seek/pause, navigation/network denial and
host cleanup without changing security/autoplay settings. See CP40 in
`docs/portable-next/CHECKPOINTS.md`. Native inference, broader codecs,
Windows/macOS runtime, packaging and final shell selection remain HOLD.

## Why

Tauri 2 was rejected for now (no local cache, WebKitGTK 4.1 absent, no CLI).
System PySide6 + QtWebEngineWidgets/Core import successfully on this Linux
machine, so the only open question is whether the SHIPPED `portable/ui` runs
inside a Qt WebEngine view against the SHIPPED `portable/host/server.py`.

## What it does

* `qt_spike.py` launches the shipped host with only `--bridge`, `--port 0`
  and `--media` — no ASR, no translation, no models — through the hardened
  owned lifecycle in `portable/acceptance/acceptance.py` (imported, never
  copied).
* An owned ephemeral `HOME`/XDG/QWebEngine profile is installed BEFORE the
  PySide6 import and restored on exit; no owner profile or cache is touched.
* The view loads the ACTUAL returned `http://127.0.0.1:<port>` origin. The
  existing `X-Tihulu-Client: 1` HTTP gates are preserved exactly; there is no
  custom-scheme origin hack.
* Denied: remote/`file:`/custom-scheme navigation, new windows, popups,
  downloads, and permission requests (camera/microphone/...). Web security
  and certificate checks stay ON; `QTWEBENGINE_DISABLE_SANDBOX` is never set
  and no other sandbox-disable flag exists in this code.
* Bounded lifetime (`min(--duration-s, 30 s)`, and `min(..., 12 s)` with
  `--smoke`) closes the window: a periodic 250 ms timer samples the FIXED
  private probe var `window.__tihuluSpikeProbe` (never caller JavaScript) and
  a single single-shot timer closes the window, stops the timers and quits.
  The host is then stopped through the hardened helper (SIGINT, bounded grace,
  kill) so its own teardown reaps the bridge and any owned worker. No owner
  process is signalled.
* Phase order is one-way and latched: the initial allowed-origin load latches
  `loaded` and starts the fixed smoke probe once; only after that probe
  REALLY reports play + seek + paused do the two denial probes run once. A
  rejected probe navigation (or the refused app-side download) also emits
  `loadFinished False`, and can never overwrite the latched result.
* stdout is a short sanitized status or the fixed JSON report only
  (`loaded`, `wall_seconds`, `media_duration`, `play`, `seek`, `paused`,
  `navigation_denied`, `network_denied`, `closed_owned_host`). Qt logs go to
  DEVNULL.
* Missing Qt or a missing display returns a clear HOLD exit code — never a
  fallback, never an install.
* `--smoke` runs one FIXED internal JavaScript probe (wait for
  `open-configured-btn` to exist AND become enabled — the shipped UI enables it
  asynchronously — then click once, await `loadedmetadata`, mute+play, brief
  seek, pause). It is a constant; no arbitrary JavaScript input is accepted.
* The probe publishes its fixed object FIRST, binds `loadedmetadata`/`seeked`
  and the `error` listener BEFORE any click, and waits through a
  `MutationObserver` plus ONE bounded timer (<= 8 s): never an early click,
  never a busy loop. At the deadline the numeric media states are refreshed
  before the final object, the observers are disconnected, and no click can
  happen afterwards. Renderer console output stays suppressed at the
  file-descriptor level, so no `javaScriptConsoleMessage` override is installed
  and no raw console text is kept anywhere.
* A media failure is classified, never guessed: no click at all is
  `button_not_ready`; a click with no `loadedmetadata` is `media_not_ready`;
  metadata without the seek is `probe_timeout`. Alongside it the report
  carries NUMERIC states only — `media_error_code` (0..4),
  `media_network_state` (0..3), `media_ready_state` (0..4),
  `media_source_set`, `backend_probe_status` and `backend_media_open` — plus
  `window_error` / `promise_rejection` booleans. A rejected `play()` promise
  is classified from an ALLOWLISTED `DOMException.name` only:
  `NotAllowedError` -> `play_not_allowed`, `NotSupportedError` ->
  `play_not_supported`, `AbortError` -> `play_aborted`, everything else ->
  `play_rejected`. The full fixed code set is (`missing_elements`,
  `button_not_ready`, `media_not_ready`, `probe_timeout`,
  `play_not_allowed`, `play_not_supported`, `play_aborted`,
  `play_rejected`, `play_unavailable`). No exception is ever coerced to text:
  a message, a stack and a raw name never reach the report, which is
  classification only - never proof of an autoplay policy, a codec or a cause.
* A blocked play has ONE permitted retry path: when the browser refuses a
  programmatic `play()` with a caught `play_not_allowed`, ONE synthetic Qt
  widget gesture is delivered inside the OWNED view - `QtTest.QTest.mouseClick`
  on the view's focus proxy at the centre of the EXISTING `#play-pause-btn`,
  computed by the fixed constant `GESTURE_RECT_PROBE` (two finite numbers, no
  selector). It is bounded: `--smoke` only, one click per run, only a finite
  integral point inside the owned widget (`gesture_point_invalid` otherwise),
  and a missing `PySide6.QtTest` is the short code `qt_test_unavailable` -
  never an install. No autoplay, sandbox, CSP, permission or any engine
  setting changes, no unsafe env, no OS or global input; the 12 s deadline is
  unchanged. `gesture_sent` records synthetic Qt input (NOT a human gesture),
  so the browser-trusted path can only be accepted at actual runtime. The
  probe also binds a `'playing'` listener BEFORE the configured-media click:
  a block is cleared ONLY by a REAL `'playing'` event, and the event and the
  promise path can never both seek.
* One same-origin diagnostic GET `/api/state` with `X-Tihulu-Client: 1`
  separates a click/HTTP failure from a codec one: only the HTTP status number
  and whether the host reports `media !== null` are recorded. The HTML/JS
  sources of those endpoints are `hidden` (never merely disabled), so the probe
  waits for the button to exist AND be usable through a `MutationObserver`,
  re-querying `open-configured-btn` when it is added later. No retry, no
  download, no new wire traffic beyond that one request.
* The success gate is unchanged: `loaded` + `play` + `seek` + `paused` +
  `closed_owned_host` + BOTH navigation and network denial, otherwise HOLD
  exit 5. The outer 12 s budget, the denial probes and every security rule are
  untouched.

## Verified API surface (PySide6 6.9.2, public docs/metadata only)

The shipped-call surface was checked attribute-by-attribute without creating
a QApplication: `QtWidgets.QApplication` (the view is a QWidget),
`QtCore.qInstallMessageHandler`, `QtCore.QStandardPaths`,
`QtWebEngineCore.QWebEnginePage`, `QWebEngineProfile`,
`QWebEngineUrlRequestInterceptor` (in `QtWebEngineCore`, not `QtCore`),
`QWebEngineProfile.setUrlRequestInterceptor/downloadRequested/NoPersistentCookies/
MemoryHttpCache/setCachePath/setPersistentStoragePath`,
`QWebEnginePage.PermissionDeniedByUser/setFeaturePermission`,
`QtWebEngineWidgets.QWebEngineView`, `QWebEngineUrlRequestInfo.block`,
`QWebEngineDownloadRequest.cancel`. Nothing is guessed: no unsupported API
call exists in `qt_spike.py`.

## Safety rules enforced
## Runtime-proof contract (no unproven claims)

* `navigation_denied` and `network_denied` are counted by TWO SEPARATE
  hooks and both are required for a zero exit: a top-window remote navigation
  (never dialled) is refused by the page's `acceptNavigationRequest`, and an
  app-side `page.download()` to a non-routable public host is refused by the
  profile interceptor BEFORE the wire. The host's CSP already blocks the
  renderer's own fetch, so a fetch probe alone can NOT prove the interceptor;
  if either denial is not observed the run exits non-zero (HOLD) instead of
  claiming success. CSP and web security are never relaxed.
* The `QApplication` is constructed before the host spawn, so a native Qt
  plugin failure cannot leak an owned host; every Qt/Python failure is a
  short code with the owned cleanup always running.
* `page`, `view` and `profile` are deleted in that order via bounded
  `deleteLater()` + `sendPostedEvents(DeferredDelete)`, with all references
  alive until the deletion is dispatched. The profile cache/storage live
  inside the owned temp root only.



* Environment isolation happens BEFORE any Qt import; inherited
  `QTWEBENGINE_CHROMIUM_FLAGS` / `QTWEBENGINE_DISABLE_SANDBOX` are REFUSED
  with a short code, never honored or bypassed; no flag is ever added.
* The host is spawned only after Qt imports cleanly and is always stopped in
  a `finally`; Qt objects are kept alive by explicit references.
* A real `QWebEngineUrlRequestInterceptor` blocks every non-exact-origin
  request (including subresources) before the wire; a `QWebEnginePage`
  subclass denies navigation, new windows and popups; downloads and
  permission requests are denied; certificate errors keep the engine default.
* The success gate requires loaded + play + seek + paused + host closed +
  BOTH navigation and network denial proven (the fixed `example.invalid` probe
  is blocked by the interceptor, never dialled).
* Logs are sunk at the file-descriptor level across the whole Qt section and
  restored before the JSON report.

## Runtime (coordinator only)

```
python3 -B portable/shell/qt_spike.py \
    --python <python> --bridge <bridge-binary> --media <generated-fixture> [--smoke]
```

## Tests (unit, not runtime)

```
python3 -B -m unittest discover -s portable/shell -p "test_*.py" -v
```

Unit tests mock Qt and the subprocess lifecycle only; no window, host, model,
home, display or network is touched. 69 unit tests pass (`0` failures, `0`
ResourceWarnings). Beyond the argv/env/profile/origin/command/report-contract
tests, 12 composition tests execute the SHIPPED `_run_window` against stub Qt
signals/timers with a scripted bounded event loop (real origin load, single
smoke probe, periodic sampler, async media completion BEFORE the denial
probes, both separate denial counters, single-shot deadline, permission denial,
page/view/profile deletion order), 14 tests really EXECUTE the shipped
`SMOKE_PROBE` JavaScript with Node in a fake DOM with a virtual clock (button
un-hidden only after registration, already-usable, never-usable, added late, a
media `error`, metadata without seek, usable only after the deadline, one
isolated process per `play()` rejection name, a REAL `'playing'` event after a
block, and a block the deadline must not overwrite), and 8 tests exercise the
SyntheticGestureTests permitted gesture gate on the same stub surface (exactly
one owned-widget click with its exact Qt enums and point, no repeat, every
invalid geometry refused, `qt_test_unavailable` HOLD, a promise rejection
alone never becoming play truth, no gesture without `--smoke`, none when play
was not blocked, and no engine setting touched). These are unit tests: they do
NOT run a Qt window, so no runtime window fact is claimed. The play codes are
classification only, never proof of an autoplay policy or a codec.
