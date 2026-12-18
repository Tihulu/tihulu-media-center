# Feature Preservation — Candidate Audit (independent inventory)

Status: **audit only**. No feature is added, removed, preserved-by-claim or
migrated by this document. It records what the Portable Next candidate source
**actually** exposes today, and what evidence exists for each row.

Written independently of any other baseline-inventory file; no other document
was modified or depended upon. Read-only against the working tree at verified
head `d5955df` (post-CP58); no Git write, network, model, HOME/private asset,
subagent, build, install or release.

## Evidence states (scope-bound; no PASS without its scope)

| State | Meaning |
| --- | --- |
| `SOURCE_PRESENT` | Code exists in the candidate source; nothing else proven |
| `CONTRACT_TESTED` | A test asserts the behavior; CI scope only where stated |
| `BROWSER_ACCEPTED` | Observed in an actual browser runtime; Node DOM/source contract tests alone do not qualify |
| `QT_NATIVE_LINUX_ACCEPTED` | Accepted inside an actual Qt native window on Linux (the `portable/shell/qt_spike.py` spike) |
| `NATIVE_LINUX_ACCEPTED` | Accepted on Linux against the real Rust bridge / real worker runtime |
| `DEVICE_ACCEPTED` | Accepted on candidate device hardware — **none exists for the candidate** |
| `UNVERIFIED` | Claimed by code but never exercised end-to-end |
| `MISSING` | Source proves it is not wired (or not present at all) |

Verified heads: three-platform application contract CI `bfedaf0` (run
46570285691, CP58). Native Linux gates are separately executed: 173 shell unit
tests, real ASR/Argos acceptance (CP53), CP46/CP50 Qt-window runs. No
Windows/macOS native runtime yet. The candidate archive is source-only (CP41);
no installer exists.

## Candidate exposure — what the candidate actually is

Not the legacy application. The candidate is: a static HTML/JS UI
(`portable/ui/`), a loopback Python host (`portable/host/server.py`,
`portable/host/analysis.py`, `portable/host/translation_controller.py`), a
stdio JSON Rust bridge (`portable/bridge/src/lib.rs`), a shared Rust core
(`portable/core/src/`), an optional ASR worker (`portable/analysis/worker.py`),
an optional translation worker (`portable/translation/`), a session library
(`portable/session/supervisor.py`), and a **time-limited feasibility spike
shell** (`portable/shell/qt_spike.py`, 45 s smoke budget) — explicitly not a
production UI (CP38). Tauri is rejected for now (no local cache, WebKitGTK
absent) per `portable/shell/README.md`. The host is loopback-only, with no
model, media upload or production settings.

## Feature groups (candidate source only)

| Group | Candidate feature | File / symbol | Evidence | Actual CP / test |
| --- | --- | --- | --- | --- |
| Media | Open a browser-local file; play/pause/seek (±10 s, slider, keyboard) | `portable/ui/app.js:createFileInput`, `onSeekChange`; `portable/bridge/src/lib.rs` `seek`/`position`/`state` | `CONTRACT_TESTED`; the cited Node tests alone do not prove browser acceptance | CP8/CP12 source/contract work; `portable/ui/bridge-seek.test.js`, `portable/ui/dom-contract.test.js`; configured-media Qt acceptance is the separate row below |
| Media | Open **configured** media by ID (explicit path, no scanner) | `portable/host/server.py` `open`/descriptor branches | `CONTRACT_TESTED` + `QT_NATIVE_LINUX_ACCEPTED` | `portable/host/test_media.py` (real loopback HTTP, generated files only); CP40/CP46/CP50/CP53 Qt smoke opens configured media |
| Media | Element-local volume slider and mute/unmute | `portable/ui/media-audio.js:createMediaAudioControls`; `portable/ui/app.js` lifecycle wiring | `CONTRACT_TESTED` + bounded `QT_NATIVE_LINUX_ACCEPTED`; not audible-output or settings-migration acceptance | CP62; `portable/ui/media-audio.test.js`, `portable/ui/dom-contract.test.js`, `evidence/native-media-audio-20261201.json`; no bridge/processing intents or persistent settings |
| Media | Full-screen file browse, playlist, fullscreen/PiP/speed | none | `MISSING` (single-file picker only; no symbol) | — |
| Captions | ASR overlay cues from an optional local worker | `portable/host/analysis.py:_publish_and_settle`; `portable/analysis/worker.py` | `NATIVE_LINUX_ACCEPTED` | CP21/CP22/CP24; `portable/host/test_analysis.py`, `portable/host/test_rust_integration.py` |
| ASR GPU | Explicit Faster-Whisper CUDA device path | `portable/analysis/worker.py:FasterWhisperBackend`, `DEVICES`, CLI `--device` | `SOURCE_PRESENT` / `UNVERIFIED`; device-argument tests are not GPU inference | `portable/analysis/test_worker.py:test_device_is_explicit`; no GPU/VRAM/native GPU acceptance; Whisper.cpp native adapter and Qt inference spike remain CPU-only |
| Captions | EOF/idle/silence, bounded retry, post-EOF back-seek identity | `portable/host/analysis.py:_finish_at_eof`, `retry_plan` | `CONTRACT_TESTED` + `NATIVE_LINUX_ACCEPTED` | CP25/CP28/CP53; `portable/host/test_analysis.py` |
| Captions | External subtitle tracks (SRT), track selection | `portable/ui/index.html` `#caption-track` (line 76) | `UNVERIFIED` / `MISSING` for any import: the select is populated by nothing; `portable/ui/app.js:709` documents the absent external-track dependency | — |
| Translation | Optional offline translation worker, text-only, ASR-fed | `portable/host/translation_controller.py`, `portable/translation/{worker,supervisor,backend}.py` | `NATIVE_LINUX_ACCEPTED` | CP31/CP46/CP53; `portable/host/test_translation.py`, `portable/translation/test_*.py` |
| Translation identity | Rust-**derived** four-field identity, validated read-only | `portable/host/translation_controller.py:_canonical_identity` | `CONTRACT_TESTED` + `NATIVE_LINUX_ACCEPTED` | CP33/CP36/CP53 — **no Rust ACK is ever issued by translation** |
| Appearance | Size/colour/backing/position of the caption overlay | `portable/ui/app.js:applyAppearanceToElement`, `renderAppearancePreview`; `portable/bridge/src/lib.rs` `appearance` intent | `SOURCE_PRESENT` / `CONTRACT_TESTED`; bounded `QT_NATIVE_LINUX_ACCEPTED` only for font-size preview/cancel and identity/pause preservation | CP50/CP62; `portable/shell/test_qt_spike.py`; colour/backing/position do not inherit font-size runtime acceptance |
| Appearance ownership | Cosmetic, independent of translation; never invalidates analysis | `portable/bridge/src/lib.rs:32` intent table; `portable/core/src/hold.rs:328` records it as a no-op for holds | `SOURCE_PRESENT` (documented in bridge/core) | — |
| Rust core | Media clock/hold/cue expiry, four-field session identity | `portable/core/src/{lib,time,hold,cue}.rs` | `CONTRACT_TESTED` (unit) — end-to-end clock sync is still a gate | `portable/bridge`/`core` unit tests |
| Shell | Qt WebEngine feasibility probe with owned host, Appearance, Stop/restart | `portable/shell/qt_spike.py` | `QT_NATIVE_LINUX_ACCEPTED`, time-limited only | CP40/CP46/CP50/CP53; `portable/shell/test_qt_spike.py` |
| TV (DVB/SDR) | Tuner, channels, scan, recording | `portable/ui/index.html` `#tv-panel` (136) disabled; text states not implemented | `MISSING` | — |
| Radio (FM/DAB+) | Tuner, presets, RDS | `portable/ui/index.html` `#radio-panel` (144) disabled | `MISSING` | — |
| EPG / teletext | Programme guide, teletext | none | `MISSING` (no symbol anywhere) | — |
| Recording | Record, schedule record, timeshift | none | `MISSING` | — |
| Playlists | Queue/next/previous | none | `MISSING` | — |
| Codecs/audio | Codec/audio-track selection, passthrough, PGS subtitle import | none | `MISSING` (bridge command set is fixed: open/play/pause/resume/position/seek/start_analysis/stop_analysis/apply/appearance/stop/state/ack). PGS import is a future parser, out of scope here | — |
| Full file ops | Rename/delete/move media, full file browser | none | `MISSING` — and **not recommended as a first task**: no destructive file surface is requested or authorized by this audit | — |
| Full-file transcription | Whole-file transcription jobs, progress and transcript export | none | `MISSING` as a product workflow; bounded playback-window ASR is not full-file transcription | — |
| Profiles | Per-profile settings | none | `MISSING` | — |
| Settings / i18n | Settings UI, UI language, RTL | `portable/host/server.py` only parses `--translation-source/--target` | `MISSING` as a product settings surface | — |
| Keyboard | Media-panel shortcuts | `portable/ui/app.js:815 handleKeydown` | `SOURCE_PRESENT` (JS unit only) | `portable/ui/dom-contract.test.js` |

## Baseline counterpart (honest gap statement)

The baseline is the Tihulu Media Center accepted tag, with earlier
**physical DVB-T2 device acceptance** that this audit does not erase.
The baseline's exact source-backed workflows and acceptance levels are
deliberately left `UNKNOWN` here pending the independent Step 5 baseline
inventory. Categories such as radio, EPG, recording, playlists, audio tracks,
file management, profiles and settings/i18n are comparison questions, not
assertions that each exists or passed runtime acceptance in the accepted tag.
No candidate row is filled in from the baseline's history.
Candidate rows marked `MISSING` are proven absent from the candidate source —
that is a candidate gap statement, not evidence about the baseline.

## Risks

- The candidate Qt shell is a **time-limited probe**, not a product runtime:
  it is not a UI candidate and must not be scheduled with production
  expectations; this is an evidence-boundary issue, not a feature-loss risk.
- Bridge and session supervisors own process lifecycle; any rework must keep
  the bounded cancel/reap semantics proven by the native Linux runs (CP53).
- Appearance is owned by the UI renderer with a bridge intent. Any rework
  must preserve the tested independence of cosmetic preview/cancel from
  processing Apply, analysis holds and manual pause.

## Suggested next three bounded tasks (source-based, non-destructive)

1. **Read-only external subtitle track integration** into the existing overlay
   pipeline: `portable/ui/app.js:709` already documents the missing
   external-track dependency and the host already merges an ordered, expiring
   horizon — parse a local SRT/VTT into that cue path (no destructive action,
   no new subsystem).
2. **Legacy-adapter parity preservation / playlist continuity**: a read-only
   media queue (next/previous within opened files) reusing the existing
   single-file path and state machine. Deliberately **not** rename/delete/move:
   no destructive file surface is added without a separate authorization.
3. **Settings fixture migration, non-destructive**: persist the already
   accepted appearance configuration (CP50) in a small explicit settings file
   reusing the all-or-none, code-only-error validation style of the translation
   config. No browsing, no defaults, no network.

## Bottom line

Portable Next is **not feature-complete** and must not be presented as a
replacement for the accepted application. It is a bounded, verified candidate
for a local-file caption/translation experience with an optional native shell
probe. Real-browser and native-Linux bounded acceptance already exist (CP53,
CP46/CP50 Qt-window runs, CP40 media smoke); what remains open is broader
native feature parity — TV/radio/EPG/recording/codecs/file ops — audible/visual
A/V synchronization, Windows/macOS native runtime, and packaging. No overall
parity percentage is stated: the categories are disjoint, so a single number
would be fabricated. No merge, release or install is authorized.
