# FEATURE PRESERVATION BASELINE — source-linked inventory (migration contract)

**Status: inventory only (59 legacy rows; classes D=48 S=10 U=1).** This document freezes WHAT must be preserved during the
Portable Next migration. It is not a feature claim, not an implementation plan and
not a runtime-acceptance record. No feature may be deleted, deprecated, renamed
away or "passed by removing its test": the only allowed migration outcome per row
is *preserved*, *deferred with an owner decision* or *UNKNOWN with evidence*.

## 1. Provenance (verified in this worktree)

| Item | Value | How verified |
|---|---|---|
| Working location | an isolated `feat/portable-next` worktree of this repository; the filesystem path is deliberately NOT recorded (private machine detail) | `git rev-parse --show-toplevel`, `--abbrev-ref HEAD` and `HEAD` executed by the tool, never an invented path |
| Branch / HEAD | `feat/portable-next` @ `d5955df3ddb0994009652f89b689aabb585e8813` | `git rev-parse HEAD` |
| **Frozen source-only baseline** | `stable-first-local-2026-11-12` @ `7821769eb7aed576dd426ec18ffce3696d93a00d` | `git show --stat 7821769` |
| **Protected release ref** | `c12128a2a534e2ef8c3fda4cadcc5e431d9ad583` | `git cat-file -t` = commit; files read with `git show`, never checked out |
| Owner runtime kept out of scope | the accepted on-device application and its v0.2.4 playback line remain untouched; nothing in this file is an acceptance record for them | owner instruction |

Provenance rules:

1. **The baseline is FROZEN SOURCE ONLY.** `7821769` preserves source variants
   that its own README calls "separate variants, not a proven single coherent
   build". It is NOT an authoritative match for the installed binary, and
   nothing here asserts binary/source parity. Variant and file counts are
   deliberately NOT quoted here: they change with the ref and are not load
   bearing for preservation.
2. **Literal SHA-qualified anchors are checked references.** Full
   `7821769:source/installed-package/...` paths were resolved with
   `git cat-file -e <sha>:<path>`. Additional abbreviated filenames and prose
   document names are contextual leads, not independently resolved evidence.
   A line or symbol reference documents WHERE code is, never runtime acceptance.
   A document-only row remains a capability claim, not source implementation.
3. **Installed identity is out of scope.** Reported package/binary hash values
   are machine details and are not reproduced in this document.

## 2. Evidence classes

| Class | Meaning |
|---|---|
| **D** | documented legacy capability CLAIM: the frozen source, README or a planning document *claims* this behaviour existed. A claim is not runtime acceptance. |
| **S** | source implementation: the frozen source implements it; still no runtime acceptance. |
| **P** | Portable Next prototype/plan only — kept in §8, never in this baseline table. |
| **U** | UNKNOWN: no source evidence, or the evidence is ambiguous. Blocks readiness. |

There are **ZERO accepted-runtime rows** in this inventory. The baseline's own
documents mark live TV/DAB, Whisper/CUDA/Radio-AI and shutdown release as
**HOLD**, so their text records requirements, not owner or device acceptance.
Legacy rows are **D**, **S** or unresolved **U**; no row may be upgraded to
"accepted" without a specific runtime gate, an artifact and a date per row.

## 3. Inventory — user-facing feature groups (59)

Anchor style: a full repository-root path at the frozen baseline SHA, with the line
and the symbol. Only the literal SHA-qualified paths carry the resolution
claim; abbreviated contextual leads do not.

| ID | Workflow (user-visible) | Baseline anchor | Class | Data-preservation concern | Native/device acceptance needed |
|---|---|---|---|---|---|
| `media.open.local` | Open File picks a local video/audio file; local-file mode must keep working (the candidate's opaque-handle serving is tracked separately in §8, not here) | `7821769:source/installed-package/kaffeine_next/native_media_panel.h:36` `TihuluMediaPanel`; `tv_center/media_ai.py:35` `validate_local_media` | S | never silently import owner settings; chosen path must not leak to a renderer | real files, per-OS; large/corrupt file handling |
| `playback.transport` | play / pause / stop and rewind / fast-forward on the local transport bar | `7821769:source/installed-package/kaffeine_next/native_media_panel.h:36` | S | none (no persisted state) | real media clock; autoplay policy unchanged |
| `playback.seek` | scrub/seek with position readout and manual pause | `7821769:source/installed-package/kaffeine_next/native_media_panel.h:36` | S | seek must not re-authorize stale ASR results | EOF, seek during analysis, late-response rejection |
| `playback.playlist` | playlist / queue items, Next-Previous | `7821769:source/installed-package/kaffeine_next/UNIFIED_RECORDING.md` "Playlist item / Current MediaSource URL" | D | saved playlists and per-item state must survive | multi-item playback handoff |
| `playback.internet` | Internet TV/IPTV and Internet radio playback (user-requested catalogs) | `7821769:source/installed-package/kaffeine_next/README.md` "Web TV / Internet channels"; `kaffeine_next/native_web_tv_dialog.h:32` `TihuluWebTvDialog`; `tv_center/streaming.py:38` | S | favorites lists are user data | network policy unchanged; no DRM bypass |
| `playback.surface` | VLC surface embedded / separate window, optional mpv | baseline `README.md` "Video surface", `versions/` v0.2.4 notes | D | window geometry/surface preference is a setting | X11/Wayland behaviour |
| `media.audio.track` | audio elementary-stream / language + audio-description preference | `7821769:source/installed-package/kaffeine_next/track_preferences.py:25` `recommended_track`; `kaffeine_next/README.md` "Choose a real TV audio channel" | S | per-channel audio preference is persisted | real multi-audio broadcasts |
| `media.codecs` | the codec matrix the owner relies on (MKV/HEVC/audio formats) | `docs/portable-next/NATIVE-SHELL-ASSESSMENT.md` ("codec behaviour unverified in either shell candidate") | U | none | per-OS representative media tests; no HEVC/MKV assumption |

### 3.2 Captions, appearance and reading aids

| ID | Workflow | Baseline anchor | Class | Data-preservation concern | Acceptance needed |
|---|---|---|---|---|---|
| `captions.source.modes` | Teletext-only / Whisper-only / Teletext→Whisper fallback / manual page / off | `7821769:source/installed-package/kaffeine_next/captions_overlay.py:39` `CaptionTap`, `teletext_match.py:46` `compare_text`, `caption_control.py:50` `start`; docs `FEATURE_PARITY_ACCEPTANCE.md` | D | reading mode + source mode are QSettings | real service with missing/mismatched Teletext |
| `captions.appearance` | caption size / colour / position, Light-Dark panels | `7821769:source/installed-package/kaffeine_next/caption_timing.py:52` `CaptionConfig`, `captions_overlay.py:3572` overlay | S | appearance is user data; preview must never persist | high-contrast/small-width rendering |
| `captions.reading.comfort` | comfort reading mode, stable hold, speech priority | `7821769:source/installed-package/kaffeine_next/caption_timing.py:52` `CaptionConfig:90 validate`; `docs/FEATURE_PARITY_ACCEPTANCE.md` | D | comfort default ON is a saved preference | real display pacing under load |
| `captions.language.targets` | source language (auto/editable) + up to 3 translation targets | `7821769:source/installed-package/kaffeine_next/caption_timing.py:47` `_label_language`; `kaffeine_next/README.md` "up to three simultaneous translation targets" | D | language choice is persisted per session/channel | Whisper + translator availability truthfulness |
| `captions.latency` | caption offset and A/V buffer recommendation (0–60 s) | `7821769:source/installed-package/tv_center/performance_lab.py:22` `recommend`; `kaffeine_next/README.md` "audio+video delay 0 to 20 seconds" | D | requested-vs-applied must stay honest | measured vs requested on a real stream |
| `subtitles.track.select` | broadcaster subtitle channel picker (real language/PID/page) | `7821769:source/installed-package/kaffeine_next/subtitle_tracks.py:21` `TeletextTrack`; `kaffeine_next/README.md` "Broadcast subtitle channel" | D | selected PID/page is persisted | real PAT/PMT tables |
| `subtitles.srt.export` | SRT sidecar and `-subtitled.mkv` selectable track, original untouched | `7821769:source/installed-package/kaffeine_next/live_srt.py:32` `LiveSRTRecorder`; `kaffeine_next/UNIFIED_RECORDING.md` | D | existing outputs must never be overwritten | real remux; sidecar reopen |

### 3.3 ASR and full-file transcription

| ID | Workflow | Baseline anchor | Class | Data-preservation concern | Acceptance needed |
|---|---|---|---|---|---|
| `asr.live.whisper` | live six-second overlapping windows with bounded FIFO queue | `7821769:source/installed-package/kaffeine_next/continuous_captions.py:16` `CapturedClip:27` `BufferedCaptionQueue`; `kaffeine_next/README.md` | D | queue depth/overflow is telemetry, not settings | sustained live feed; queue overflow honesty |
| `asr.fullfile` | whole-file transcription with real progress | `7821769:source/installed-package/tv_center/media_ai.py:35` `validate_local_media:44` `media_metadata`; `textcenter/transcripts.py:27` `installed_translation_pairs` | D | generated files must not overwrite originals | real long files; VRAM-bounded batches |
| `asr.queue.integrity` | captured-clip integrity, TS continuity, no invented words | `7821769:source/installed-package/kaffeine_next/ts_capture_integrity.py:11` `CaptionPacketGuard`, `transport_health.py:11` `TransportContinuityMeter`, `tv_center/asr_quality.py:19` `accepted_whisper_segments` | D | none | real DVB TS discontinuities |
| `asr.word.cues` | word-level cues, speaker labels and Qwen forced alignment | `7821769:source/installed-package/kaffeine_next/word_cues.py:27` `word_groups:53` `speaker_at:147` `enqueue_word_cues` | D | SRT output is user data | models with/without word timestamps |
| `asr.speakers.sound` | free speaker diarization and sound-event labels | `7821769:source/installed-package/tv_center/free_speakers.py:29` `FreeSpeakerMarket`, `sound_event_captions.py:23` `sound_prefix`, `overlap_separation.py:36` | S | optional models stay owner-managed | real overlap audio |
| `asr.singing` | singing/music-vocal transcription and VAD variants | `7821769:source/installed-package/tv_center/speech_focus.py:22` `ffmpeg_audio_filter:33` `whisper_vad_settings`; `radio_karaoke_router.py:53` `MusicSpeechRouter` | S | mode choice is persisted | real music recordings |
| `asr.backend.gpu` | CUDA Faster-Whisper / GPU selection and readiness reporting | `7821769:source/installed-package/tv_center/cuda_faster_whisper.py:29` `FasterWhisperCUDA`; `kaffeine_next/README.md` (two GPU install paths) | D | models live on owner-chosen external SSD | real GPU inference, no silent CPU downgrade |
| `asr.backend.cpu` | whisper.cpp/GGML CPU path with the same contract | `7821769:source/installed-package/tv_center/whisper_engine.py:23` `WhisperRuntime`; `textcenter/speech.py:57` `_whisper_model` | D | same model paths | real CPU inference |
| `asr.backend.npu` | Pi 5 Hailo NPU readiness (never assumed) | `7821769:source/installed-package/tv_center/pi_hailo.py:33` `model_files_ready:49` `runtime_available` | S | none | physical Pi 5 device |
| `asr.remote.gpu` | remote GPU ASR endpoint with a private token | `7821769:source/installed-package/tv_center/remote_gpu.py:24` `validate_endpoint:53` `save_token`, `remote_gpu_server.py:27` `RemoteASRHandler` | S | token file is private data; must not be copied into the repo | real remote host |
| `asr.channel.handoff` | a new TV generation invalidates pending clips and captions | `7821769:source/installed-package/kaffeine_next/tv_tune_state.py:17` `read_native_tune`, `mpegts.py:11` `current_program_identity`; `TV_CAPTION_CHANNEL_TRANSITIONS.md` | D | none | real channel switch timing |
| `asr.captions.stop` | Stop really stops recognition and releases workers | `7821769:source/installed-package/kaffeine_next/caption_control.py:16` `CaptionServiceControl`; `7821769:source/installed-package/kaffeine_next/README.md` "Stop & Exit" | D | none | VRAM actually released |

### 3.4 Translation

| ID | Workflow | Baseline anchor | Class | Data-preservation concern | Acceptance needed |
|---|---|---|---|---|---|
| `translation.engines` | Argos (offline), NLLB, DeepL, with explicit failover | `7821769:source/installed-package/tv_center/translation_service.py:57` `NLLBService`, `argos_generation.py:23` `generation`, `translation_madlad.py:20` `MadladMarket`, `translation_failover.py:24` `TranslationFailover`, `deepl_api.py:67` `translate_deepl` | D | installed packs are user data; API key is private data | real per-pair inference; DeepL key handling |
| `translation.market` | translation model market: install/remove, installed-pair catalog | `7821769:source/installed-package/tv_center/translation_market.py:59` `TranslationModelMarket`, `online_models.py:59` `search_official_models`, `argos_market_bridge.py:19` `run` | D | installed set must survive migration | real install/remove cycles |

### 3.5 AI management, languages, models

| ID | Workflow | Baseline anchor | Class | Data-preservation concern | Acceptance needed |
|---|---|---|---|---|---|
| `ai.profiles` | AI profiles pi5 / pi5_hat2 / normal / performance / experimental | `7821769:source/installed-package/tv_center/ai_profiles.py:13` `PROFILES:90` `component_estimate` | D | profile is a plan, never a virtual install | real inventory, explicit apply only |
| `ai.model.market` | model market: Tiny/Small, CUDA+CPU GGML, external SSD storage, user-managed | `7821769:source/installed-package/tv_center/model_market.py:37` `ModelLibrary:63` `refresh_online`; `speaker_market.py:26` | D | model location is owner data; never auto-download | real install/remove, disk space honesty |
| `ai.settings` | AI settings channels (per-user, not repo) | `7821769:source/installed-package/tv_center/ai_settings.py:18` `AISettings:30` `update`, `settings_ui.py:7` `open_ai_settings:36` `Manager` | D | settings migration must never silently import | export/import only with explicit owner action |
| `ai.diagnostics` | pipeline measurement, `ai-check`, benchmark with consent | `7821769:source/installed-package/tv_center/ai_diagnostics.py:11` `inspect`, `performance_lab.py:67` `diagnose_live`, `diagnostics` docs | D | none | local-sample benchmark only, no network |
| `ai.languages` | EN/TR/DE UI and installed-language catalog, 100 Whisper source codes | `7821769:source/installed-package/tv_center/installed_languages.py:25` `catalog`, `language_codes.py:41` `language_code`; `README.md` | D | UI language is a setting | real missing-pack behaviour |
| `ai.provision` | starter AI provisioning after install; failure must not uninstall TV | `7821769:source/installed-package/tv_center/ai_provision.py:26` `translate_ready:62` `StarterAI`; `kaffeine_next/install.sh:45` | D | none | install-failure path |

### 3.6 Radio (FM / AM / LW / DAB+ / Internet)

| ID | Workflow | Baseline anchor | Class | Data-preservation concern | Acceptance needed |
|---|---|---|---|---|---|
| `radio.dab` | DAB+ service selection, favourites, library, SNR, DLS, slideshow | `7821769:source/installed-package/textcenter/dab_bridge.py:1` (read-only welle bridge), `kaffeine_next/install_welle.sh:19`; `RADIO_UX_SYNC_REVIEW.md` | D | station library is user data | real RTL-SDR + welle-cli, physical reception |
| `radio.fm.am.lw` | analogue dial, frequency, volume/mute, PCM VU | `7821769:source/installed-package/tv_center/radio_capture.py:16` `BoundedRadioCapture`; `textcenter/fm_audio.py:37` `audio_argv`, `fm_survey.py:66` | D | favourites separate from DAB | real SDR decode |
| `radio.rds.dls` | RDS group decoding and DLS song metadata | `7821769:source/installed-package/textcenter/fm_rds.py:49` `build_commands:60` `decode_rds_group`; `tv_center/radio_dls_metadata.py:39` `SongHint` | D | none | real RDS |
| `radio.rf.lab` | RF Lab: FFT, spectrum, constellation, waterfall, multiview | `7821769:source/installed-package/tv_center/radio_ai.py:81` `decode_radio_live`; `RADIO_UX_SYNC_REVIEW.md` (native Qt, not prototype) | D | decoder options are settings | real spectrum rendering |
| `radio.lyrics.karaoke` | TXT/LRC lyrics, LyricSync, karaoke word anchors | `7821769:source/installed-package/tv_center/lyrics_sync.py:30` `LyricCue:38` `parse_lrc`, `radio_karaoke_router.py:53` | D | local `.lrc` beside a file must keep resolving | real DAB/recording lyrics |
| `radio.language` | speech-language lock and translation status for radio | `7821769:source/installed-package/tv_center/radio_language.py:20` `RadioLanguageLock:34` `observe`, `radio_translation_status.py:9` | D | none | real language switch |
| `radio.buffer` | per-station buffer/offset, 0–60 000 ms, auto recommendation | `RADIO_UX_SYNC_REVIEW.md`; `tv_center/performance_lab.py:22` | D | requested vs applied must stay separate | real audio restart behaviour |

### 3.7 TV (DVB-T2) — every row needs a physical device

| ID | Workflow | Baseline anchor | Class | Data-preservation concern | Acceptance needed |
|---|---|---|---|---|---|
| `tv.tune` | native Kaffeine DVB-T2 tuning owns the frontend; no second tuner open | `7821769:source/installed-package/kaffeine_next/README.md` "Feature architecture → Real TV"; `patch_upstream.py:41` `transform`; `TV_CAPTION_CHANNEL_TRANSITIONS.md` | D | the user's channel database must not be rewritten | real frontend, exclusivity |
| `tv.scan` | native antenna scan (targeted source + full scan) | `7821769:source/installed-package/kaffeine_next/README.md` "native Kaffeine antenna scan" (`DvbManager::getTransponders`) | D | scan results replace nothing silently | real scan, filters, saved services |
| `tv.epg` | EPG browse / record from EPG | `7821769:source/installed-package/kaffeine_next/README.md` "EPG"; Kaffeine native UI | D | none | real EIT |
| `tv.teletext` | Teletext pages, including Libre `\\h` normalization | `7821769:source/installed-package/kaffeine_next/captions_overlay.py:39`, `teletext_match.py:69` `TeletextAudit`; `README.md` | D | none | real page 100–899 |
| `tv.timeshift` | timeshift / DVR buffer behaviour | `7821769:source/installed-package/kaffeine_next/README.md` "DVR/timeshift" | D | timeshift files are user data | real timeshift recovery |
| `tv.web.tv` | Web TV / Internet channels dialog and country M3U catalog | `7821769:source/installed-package/kaffeine_next/native_web_tv_dialog.h:32` | D | favourites are user data | real catalog request only on demand |
| `tv.hardware.panel` | Hardware tab and read-only tuner diagnostics (`kaffeine-doctor`) | `7821769:source/installed-package/kaffeine_next/native_hardware_tab.h:42` `TihuluHardwareTab:45`; `HARDWARE_PANEL.md`; `tv_center/hardware_status.py:47` `inspect`; `textcenter/dvb_hardware.py:21` | D | never kills processes or resets USB | real `/dev/dvb`, permissions |

### 3.8 Recording

| ID | Workflow | Baseline anchor | Class | Data-preservation concern | Acceptance needed |
|---|---|---|---|---|---|
| `record.unified` | one REC transport button across file/playlist/stream/radio/DAB/DVB | `7821769:source/installed-package/kaffeine_next/native_unified_recorder.h:47` `TihuluUnifiedRecorder:59` `● REC`; `UNIFIED_RECORDING.md` | D | destination folder default and re-open path are settings | every source class in the documented table |
| `record.formats` | MKV / `.m2t` / `.mka` / black-canvas radio recording | `7821769:source/installed-package/kaffeine_next/UNIFIED_RECORDING.md`; v0.2.4 `versions/` notes | D | output naming must not overwrite | real ffmpeg finalize with `q` |
| `record.ai.subtitles` | post-record subtitle generation, selectable MKV track | `7821769:source/installed-package/kaffeine_next/UNIFIED_RECORDING.md`; `live_srt.py:32` | D | original recording must stay intact if AI fails | real inference after save |
| `record.library` | Recordings library + import, sidecar auto-select | `7821769:source/installed-package/kaffeine_next/UNIFIED_RECORDING.md` "Recordings" | D | imported media is never copied/overwritten | real import and re-open |

### 3.9 Remote, mobile, installation

| ID | Workflow | Baseline anchor | Class | Data-preservation concern | Acceptance needed |
|---|---|---|---|---|---|
| `remote.hub` | paired remote media hub with PIN, HLS on host | `7821769:source/installed-package/tv_center/remote_hub.py:47` `RemoteHub`, `streaming.py:38` `HLSStreamer`, `web_control.py:19` `WebCommandQueue`, `bridge.py:14` `TVBridge`; `REMOTE_MEDIA_HUB.md` | D | pairing PIN is runtime data | HLS encode and control round trip on a real file |
| `remote.mobile` | phone/tablet client from the same Wi-Fi with PIN | `7821769:source/installed-package/kaffeine_next/mobile.py:14` `KaffeineMobile:49` `owner_tune_changed`; `REMOTE_MEDIA_HUB.md` | D | never streams DVB/DRM/disc | real device on LAN |
| `settings.channels` | channel/favorites/ordering preferences | `7821769:source/installed-package/tv_center/channel_prefs.py:29` `ChannelPreferences`, `channels_ui.py:9` `edit_channels` | D | channel DB is user data; no silent rewrite | real editor round trip |
| `install.oneline` | one-line installer, builds and patches pinned Kaffeine; distro package metadata and notices | `7821769:source/installed-package/kaffeine_next/README.md`; `kaffeine_next/install.sh`; `tv_center/install.sh:45` | D | none | clean Pop!_OS/Ubuntu repeat install |
| `install.preservation` | original Kaffeine and its channel DB stay untouched; settings backup advised | `7821769:source/installed-package/kaffeine_next/README.md` "The original system Kaffeine executable and personal channel database are preserved" | D | shared QSettings risk is documented, not solved | concurrent-instance check |
| `install.rollback` | each version pins its own installer tag for rollback | `versions/` table; `README.md` | D | older tags must remain installable | repeat install/uninstall |

## 4. Data-preservation summary (what must never be lost silently)

- **Settings channels**: KDE QSettings (`kaffeine` shared keys) and the per-user
  `TIHULU/...` settings groups
  (`7821769:source/installed-package/tv_center/ai_settings.py:18`), the caption,
  appearance, language and reading-mode keys
  (`7821769:source/installed-package/kaffeine_next/caption_timing.py:52`), the
  channel preferences
  (`7821769:source/installed-package/tv_center/channel_prefs.py:29`) and the
  recording destination
  (`7821769:source/installed-package/kaffeine_next/UNIFIED_RECORDING.md` line 50).
- **Recordings and generated sidecars**: `~/Videos/TIHULU Recordings` default,
  `<name>.srt`, `<name>-subtitled.mkv` (never overwritten), imported media.
- **Models**: owner-managed Whisper/Argos/NLLB/Qwen/speaker weights, optionally
  on an external SSD
  (`7821769:source/installed-package/tv_center/model_market.py:37`). No downloads,
  no bundling and no auto-selection during migration.
- **Private data**: the remote-GPU token
  (`7821769:source/installed-package/tv_center/remote_gpu.py:53`) and any DeepL
  key (`7821769:source/installed-package/tv_center/deepl_api.py:25`) stay outside
  the public repository.
- **Exact settings key lists are UNKNOWN.** No owner-authorized local export is
  assumed and none is requested here: this inventory is derived from source and
  fixtures only. Building the key inventory is itself a task, not an answer.
- **Migration rule**: preserve channels, recordings, model paths and settings
  first, add the new runtime second, and keep a rollback that does not delete
  the accepted application or its installation.

## 5. "Document-ready" criteria for this baseline

A row counts as **done** only when ALL FOUR exist:

1. a **baseline counterpart** — a legacy source row (D or S above) naming the
   capability, not a candidate-only row;
2. a **candidate entry** — a shipped Portable Next implementation link;
3. **real acceptance evidence** for that candidate entry (a specific gate, an
   artifact and a date). A blanket statement about the legacy product is NOT
   acceptance for the candidate;
4. a **data fixture migration** proving the settings, channel, recording and
   model data it touches moves without loss (§4).

**UNKNOWN, MISSING or unverified BLOCKS replacement readiness.** There is no
automatic pass and no silent deferral: the owner's standing instruction is **no
feature loss**, so nothing may be deferred without a NEW explicit owner decision
for that specific row. A complete source inventory is NOT feature
completeness, and no row may pass the feature-preservation gate while any one of
the four items above is absent.

## 6. Explicit non-claims

- No release, install, update, startup, memory or performance parity is claimed
  here or implied by any count in this file.
- No binary/hash parity with the owner's compiled installation is claimed;
  `manifest.json` values are *reported*, not verified.
- Every row here is a **legacy inventory** statement (class D/S or unresolved U). No row
  describes, endorses or measures Portable Next.
- FM/DAB+/teletext/EPG/timeshift/recording rows exist because the frozen source
  documents them; none of them has a Portable Next runtime today, which is the
  gap this inventory exists to track.

## 7. Unknowns (do not fill by assumption)

- `media.codecs`: the codec matrix the owner depends on is not enumerated in any
  tracked source; needs a per-OS media matrix.
- Per-user QSettings keys for the radio buffer/language and the recording
  destination are only partly named in the baseline docs; the exact key list is
  UNKNOWN and is to be reconstructed from source and fixtures, not from an
  owner export.
- Whether the three baseline variants (`kaffeine_next` / `tv_center` /
  `textcenter`) resolve to one coherent installed build: the baseline README
  states they are "separate variants, not a proven single coherent build".
- No DVB-T2, FM, DAB+, teletext, EPG, timeshift or recording implementation
  exists in the Portable Next runtime at HEAD: every such row is a legacy
  baseline claim (class D) with an EMPTY migration target and therefore BLOCKS
  readiness until a device-capable plan is approved.

## 8. Candidate rows kept OUT of this baseline inventory

`translation.browser.next` is a Portable Next capability, not a legacy baseline
row: the Qt checkpoint records a native-browser translation *runtime*
acceptance for the candidate, which is not evidence about the legacy product.
Its host contract and UI control are tracked in the candidate ledger
(`docs/portable-next/TRANSLATION-HOST-CONTRACT.md`).

## 9. Stable ID set (parseable, coordinator handoff)

`media.open.local`, `playback.transport`, `playback.seek`, `playback.playlist`, `playback.internet`, `playback.surface`, `media.audio.track`, `media.codecs`, `captions.source.modes`, `captions.appearance`, `captions.reading.comfort`, `captions.language.targets`, `captions.latency`, `subtitles.track.select`, `subtitles.srt.export`, `asr.live.whisper`, `asr.fullfile`, `asr.queue.integrity`, `asr.word.cues`, `asr.speakers.sound`, `asr.singing`, `asr.backend.gpu`, `asr.backend.cpu`, `asr.backend.npu`, `asr.remote.gpu`, `asr.channel.handoff`, `asr.captions.stop`, `translation.engines`, `translation.market`, `ai.profiles`, `ai.model.market`, `ai.settings`, `ai.diagnostics`, `ai.languages`, `ai.provision`, `radio.dab`, `radio.fm.am.lw`, `radio.rds.dls`, `radio.rf.lab`, `radio.lyrics.karaoke`, `radio.language`, `radio.buffer`, `tv.tune`, `tv.scan`, `tv.epg`, `tv.teletext`, `tv.timeshift`, `tv.web.tv`, `tv.hardware.panel`, `record.unified`, `record.formats`, `record.ai.subtitles`, `record.library`, `remote.hub`, `remote.mobile`, `settings.channels`, `install.oneline`, `install.preservation`, `install.rollback`
