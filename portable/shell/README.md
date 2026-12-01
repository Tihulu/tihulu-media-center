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

## Optional native ASR + Argos smoke (opt-in only)

`--inference-config PATH` names ONE small explicit JSON file (<= 16 KiB,
strict keys) whose keys map onto EXISTING host flags and nothing else:

```json
{
  "model": "/abs/path/to/model-dir",
  "backend": "faster-whisper",
  "python": "/abs/python",
  "whisper_cli": "/abs/whisper-cli",
  "ffmpeg": "/abs/ffmpeg",
  "device": "cpu",
  "translation_python": "/abs/python",
  "package_dir": "/abs/argos-package",
  "source": "en",
  "target": "de"
}
```

* Analysis keys: `python`, `model`, `backend`, `whisper_cli`, `ffmpeg`,
  `device`. Translation keys: `translation_python`, `package_dir`, `source`,
  `target` — ALL FOUR or NONE. Any other key, a URL-shaped value, a missing
  model, a non-executable interpreter/CLI, a partial translation section, a
  DUPLICATE key, `source == target`, or a missing explicit
  `backend`/`device` is a SHORT CODE before Qt is imported and before the
  host is spawned. There is no implicit default for either of them.
* No arbitrary host argv, executable, script or port override is possible:
  `INFERENCE_FLAG_MAP` is the only source of emitted flags, and the baseline
  `--python --bridge --media --port 0` is unchanged.
* Only local file METADATA is inspected (stat + permission bit), and the file
  is read BYTE-bounded at 16 KiB (a multi-byte payload cannot slip past a
  code-point count). No model, package or caption content is read, listed or
  hashed; nothing is scanned, discovered or downloaded; and no path, model
  identifier or response body is ever printed.
* `device` is `cpu` only initially; `backend` is `faster-whisper` or
  `whisper-cpp` (the native backend requires its explicit `whisper_cli`).
* `--smoke-inference` additionally requires `--inference-config`, `--smoke`
  and a complete translation section, and owns one bounded 45 s window (the
  baseline keeps 12 s). The host-startup bound is stated honestly (40 s) for
  that path only.

The fixed native phase drives the SHIPPED UI through its own existing
controls: it starts ASR once on `#asr-btn`, waits for a non-empty original
`#caption-overlay` while the clock is valid, PAUSES the actual element through
the existing transport (so the caption horizon cannot expire during the first
~3.6 s translation load, preserving the app's own manual pause), enables
translation on `#translation-btn` only when the host is configured, and then
requires a CLEARED overlay plus a FRESH four-field identity
(`media/epoch/revision/generation`, each a CANONICAL u64 decimal, zero
allowed) from the same-origin `GET /api/analysis` with `X-Tihulu-Client: 1`
before the translated result is accepted. The identity is MATCHED, not merely
counted: the translated identity must equal the root ASR identity AND the
fresh trusted control identity from the SAME validated snapshot, and a
translation identity is never self-compared. A pending/unset translation
identity (the normal state while the first job loads) is retried on a bounded
cadence with exactly ONE request in flight - it is not a mismatch until a real
drift is observed, and the read stops at the deadline.

An independent ASR stop follows, and the correct contract is the shipped one:
the snapshot must report analysis disabled AND the translation section
disabled, both DOM overlays must be empty, and the manual pause preserved -
while the ASR Start control REMAINS AVAILABLE afterwards (the app re-offers
it). A still-enabled translation section after the stop is a real failure.

A REAL seek is then performed through the app's OWN seek control - the
probe sets the existing `#seek-slider`'s value to the fixed 24 s position and
dispatches a real `change` event, whose handler (`commitSeek`) sets the
element's `currentTime`. The probe never toggles the transport for a seek,
never pokes `currentTime` itself and never sends a private Rust intent. It
runs BEFORE the ASR stop, while both pipelines are live and the element is
manually paused, and it requires: the OLD overlays cleared again, a FRESH
validated four-field identity that DIFFERS from the captured pre-seek one and
matches ASR + translation + control, the element's `currentTime` at the sought
position, and BOTH old overlays (the original caption AND the translated one)
cleared again with a fresh translated result and the original caption rendered
at the new position, and the manual pause preserved. The seek flags are
exported
separately (`seek_clicked`, `seek_cleared`, `seek_translated`,
`seek_identity_ok`, `seek_error`) and are REQUIRED for a successful
`--smoke-inference` run. A still-enabled translation section after the stop is
a real failure. A permitted synthetic Qt gesture (one click, owned widget) is
still available for the programmatic `play()` block, exactly as before.

Then, still BEFORE the ASR stop, the SHIPPED appearance preview is exercised
through `#caption-options-btn` (which opens the panel so both overlays show the
PENDING appearance) and `#caption-size` (a valid OTHER value computed from the
control's own min/max/step and dispatched as a real `input` event). Both
`#caption-overlay` and `#translated-overlay` COMPUTED font sizes
(`window.getComputedStyle`, in px) must change - an inline style that the host
CSS could override is not proof. Closing the panel CANCELS, and both computed
font sizes must return to the exact captured baseline. No Apply is ever taken,
so the identity and the manual pause are unchanged; that is verified on a FRESH
completed snapshot of the appearance phase - which is TWO DISTINCT phases, with
their own records and their own snapshot tokens (`appearance_preview` and
`appearance_cancel`), so a stale preview snapshot can never pass the cancel.
The translated identity, the root ASR identity and the trusted control identity
must ALL still equal the post-seek identity (a pending null translation
identity retries; a drift in any one field is
`appearance_identity_mismatch`).

Then a TRANSLATION-ONLY stop through the existing `#translation-btn`: ASR stays
enabled, the original `#caption-overlay` stays non-empty, the translation
section is disabled and its DOM empty, and the manual pause preserved. On the
SHIPPED wire contract the disabled translation identity is NULL
(`stop_translation()` resets it), so only the ROOT ASR identity and the trusted
control identity are required to still equal the post-seek one; a non-null
disabled identity is a contract violation and is rejected. Then a single translation
RESTART through the same button, awaiting a fresh original AND translated DOM
with the same strict four-field identity - and only then the existing ASR stop,
which must also leave the translation control no longer offered.

Inside the SAME window, BEFORE that final ASR stop, a bounded EOF recovery is
then exercised through the EXISTING controls only: the same seek slider moves
to `max(duration - 2, 0)` (34 s for the 36 s fixture), the EXISTING transport
resumes the element if it is manually paused, and the REAL HTML media end is
observed (`video.ended`) together with the pause and the position. The
same-origin snapshot is then read from the existing `/api/analysis` endpoint
with the fixed headers, and the CONTROLLER EOF flag (`eof`) plus a FRESH
four-field identity are required. Every seek is a NEW Rust session, so the
reference is not the post-seek identity any more: ASR and the trusted
controller must each be canonical, AGREE with each other on all four fields,
and the identity must DIFFER from the captured 24 s post-seek one - a replay
of it, or a controller that publishes a different field, is a different
session's fact. The SHIPPED silence contract applies to the translation side:
`submit_cues` ignores an EMPTY batch and a new session resets the identity,
and the fixture's last speech is at 24 s, so the 34-36 s window legitimately
publishes NO translation identity - no job, not a stale one. A NULL
translation identity at the EOF is therefore the CORRECT state; a PUBLISHED
one must be canonical and match the CURRENT ASR/control identity, which
rejects the stale 24 s one. An HTML end alone is never claimed as proof, and
the controller EOF flag and the HTML media end are reported SEPARATELY
(`eof_controller_eof`, `eof_reached`). ASR and translation stay configured at
the EOF (the media ended, the session did not), and BOTH old overlays must be
cleared - no stale transcript log, no old cue. A read ISSUED before the real
end can never validate it, whatever its payload says when it lands: the
marker is captured when the request is issued, and the EOF needs one taken
while the element had really ended. The EOF gate reports its own independent,
sanitised facts on EVERY response, before any gate and even when the phase
fails (`eof_html_ended`, `eof_after_end_snapshot`,
`eof_asr_control_match`, `eof_translation_identity_null`,
`eof_tid_agrees_with_asr`, `eof_tid_matches_24_prior`,
`eof_sections_enabled`), so a failure always names the unmet clause. The last
two exist because a host can legitimately publish NOTHING for the silent end,
but a host that RETAINS the previous session's translation identity (fresh
ASR/control, stale fanout) must be told apart from the correct state: the
report then shows `eof_translation_identity_null` FALSE,
`eof_tid_agrees_with_asr` FALSE and `eof_tid_matches_24_prior` TRUE - the
previous session's identity is still there - with no identity value reported.

The slider then goes back to 12 s while the element STAYS paused, and BOTH old
overlays must clear BEFORE both a fresh original and a fresh translated
caption appear with a FRESH four-field identity that matches ASR, control and
translation AND differs from the captured near-EOF ASR one (12 s has speech
again, so all THREE identities must be published there). This recovery is a
seek, never an ASR restart: the shipped session continues, nothing clicks the
ASR start control and BOTH sections stay configured, so the only ASR clicks in
the whole window are the start and the final stop. The manual pause is
preserved, and only then the existing ASR stop
runs, leaving both sections disabled with both overlays empty. The EOF facts
are exported separately (`eof_seek_clicked`, `eof_reached`,
`eof_overlays_cleared`, `eof_identity_ok`, `eof_controller_eof`, `eof_error`,
`recovery_seek_clicked`, `recovery_cleared`, `recovery_captions`,
`recovery_identity_ok`, `recovery_paused`, `recovery_error`) and are REQUIRED
for a successful `--smoke-inference` run. The 45 s window and the internal 40 s
deadline are unchanged, as are the two new phase bounds (8 s each).

The report carries booleans (`asr_clicked`, `asr_ready`, `caption_original`,
`paused_for_translation`, `translation_clicked`, `translated_cleared`,
`translated_ready`, `identity_ok`, `asr_stop_clicked`, `asr_stopped`,
`overlays_cleared`, `stop_analysis_disabled`, `stop_translation_disabled`,
`seek_clicked`, `seek_cleared`, `seek_translated`,
`seek_identity_ok`, `eof_seek_clicked`, `eof_reached`,
`eof_overlays_cleared`, `eof_identity_ok`, `eof_controller_eof`,
`eof_html_ended`, `eof_after_end_snapshot`, `eof_asr_control_match`,
`eof_translation_identity_null`, `eof_sections_enabled`,
`recovery_seek_clicked`, `recovery_cleared`, `recovery_captions`,
`recovery_identity_ok`, `recovery_paused`), a
bounded `identity_fields` count (0..4) and short static codes
(`inference_error` / `seek_error`: `missing_elements`, `transport_unavailable`,
`play_blocked`, `asr_not_available`, `caption_timeout`, `pause_timeout`,
`translation_not_configured`, `identity_mismatch`, `translated_timeout`,
`asr_stop_timeout`, `seek_no_result`, `seek_no_ui`, `eof_seek_failed`,
`eof_not_reached`, `eof_identity_mismatch`, `eof_overlays_stale`,
`recovery_seek_failed`, `recovery_not_paused`, `recovery_no_captions`,
`recovery_identity_mismatch`) — never a
caption, a cue, an identity value, a model identifier, a path or a response
body. A non-empty caption is NOT proof of accuracy: this fixture only proves
the native path ran, and only the actual runtime can accept it.

## OPTIONAL timing hook (`--metrics-fd`)

For an external measurement agent, `--metrics-fd N` accepts ONE inherited
POSIX **pipe** descriptor (strict `int >= 3`, validated as a FIFO via
`fstat`/`S_ISFIFO` and set non-blocking). Absent means nothing is emitted at
all. Each event is written at most once, as one newline-terminated compact
JSON line of at most 256 bytes:

```json
{"event":"qt_ready","elapsed_ms":0.069}
```

`event` is one of `qt_ready` (after the `QApplication` is constructed),
`window_loaded` (first successful allowed-origin load), `media_ready` (first
baseline probe with real media metadata) and `closed` (AFTER the owned host
has really stopped). `elapsed_ms` is a finite `>= 0` float from ONE
`time.monotonic()` origin captured at process entry. No wall-clock timestamp,
path, identity, caption or log text is ever emitted, the descriptor is never
read or closed by this process, and every write is bounded and non-blocking:
a full or broken pipe can only DROP a metric (reported as the short code
`metrics_dropped`), never hang the run. A refused descriptor is a generic
short code before any Qt import and before any host spawn.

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

The OPTIONAL native phase is a separate, explicit invocation - the operator
supplies the config file (and the model it names) to the coordinator; nothing
is discovered here:

```
python3 -B portable/shell/qt_spike.py \
    --python <python> --bridge <bridge-binary> --media <generated-fixture> \
    --smoke --inference-config <operator-json> --smoke-inference
```

The OPTIONAL native phase is a separate, explicit invocation - the operator
supplies the config file (and the model it names) to the coordinator; nothing
is discovered here:

```
python3 -B portable/shell/qt_spike.py \
    --python <python> --bridge <bridge-binary> --media <generated-fixture> \
    --smoke --inference-config <operator-json> --smoke-inference
```

## Tests (unit, not runtime)

```
python3 -B -m unittest discover -s portable/shell -p "test_*.py" -v
```

Unit tests mock Qt and the subprocess lifecycle only; no window, host, model,
home, display or network is touched. 173 unit tests pass (`0` failures, `0`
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
was not blocked, and no engine setting touched), 10 tests guard the optional
`--inference-config` (every rejection is a short code, duplicate keys,
byte-bounded reads, explicit `backend`/`device`, distinct languages, native
paths validated by metadata only, `--smoke-inference` requirements, the
unchanged baseline command, and that only `INFERENCE_FLAG_MAP` flags can ever
be emitted), 5 tests execute the SHIPPED `_run_window` phase machine with the
native phase (its position between the media probe and the denial probes, its
absence without the explicit flag, a short native error still reaching the
denials, the mode-aware gate, and that no caption, identity value or path
passes), and 69 tests really EXECUTE the shipped `INFERENCE_PROBE` in a fake
DOM - one node process per scenario. They cover the reported regressions
directly: a pending identity that later MATCHES is accepted (the one-shot
latch bug), a drift in EACH of the four fields is rejected, a missing control
identity is rejected, a translation still enabled after the ASR stop is
rejected, the ASR Start control survives its own stop, the canonical u64
check is strict, the identity is never self-compared, and the deterministic
seek phase reports its own separate flags/code with the old DOM cleared and a
fresh identity validated. The seek tests additionally prove the seek uses the
app's OWN slider `change` event (never the transport) and moves the element to
the fixed 24 s position, that it happens BEFORE the ASR stop, that an
UNCHANGED identity is rejected even with fresh text, that a missing seek
control is rejected, that a primitive or empty control identity is always
rejected, and that a stale phase's HTTP response cannot pass the seek. The
last review gap is closed by two direct cases: an original caption that
SURVIVES the seek while the translated overlay clears must fail, while both
overlays clearing and re-rendering must succeed.
These are unit tests: they do NOT run a Qt window, so no runtime window fact is
claimed. The play and inference codes are classification only, never proof of
an autoplay policy, a codec, accuracy or a cause, and a non-empty caption is
NOT an accuracy claim.

## Audio isolation phase (optional `--smoke-inference`)

After the translation restart and BEFORE the existing ASR stop / EOF recovery,
the optional native smoke runs a bounded AUDIO-ISOLATION phase through the
SHIPPED UI controls only: `#volume-slider` (a real `input` event at 25 %,
observed on the actual element) and `#mute-btn` (two real clicks, each toggling
the element's ACTUAL `muted` boolean in one direction and back, with
`aria-pressed` mirroring the truth), then restores the original level and
muted state. The phase captures the element's OWN baseline boolean (an unmuted
baseline is the common native case and passes exactly like a muted one) and
requires the element PAUSED strictly before every action, so no audible audio
can be produced either way; the original muted state and level are restored
before any resume, so the later EOF resume keeps the element's own original
behaviour. No audible A/V-synchronisation is claimed or measured. The SMOKE
probe never mutes and this phase does not assume that it does. Nothing is
assigned directly on the element, nothing is persisted, no ASR click is made
and no Rust ACK is ever issued. Reported facts: `audio_slider_changed`,
`audio_mute_toggled` (either direction), `audio_level_retained`,
`audio_restored`, `audio_identity_pause_ok` plus the short `audio_error` code
(`audio_no_ui`, `audio_muted_not_boolean`, `audio_pause_failed`,
`audio_base_snapshot_failed`, `audio_volume_unfinished`, `audio_mute_unfinished`,
`audio_restore_mute_failed`, `audio_restore_level_failed`,
`audio_identity_mismatch`). A missing, disabled or unfinished control is a
rejection, never a skip; every mutation needs its own completed snapshot (all
three identities matching the captured post-seek one, pause preserved, both
sections enabled, both overlays non-empty) before the step is accepted, and
the captured level must survive on BOTH the element and the control.
