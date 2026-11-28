# Local Playback caption correction — 2026-11-28

Base: `fix/playback-buffer-clock-local`, `5e2761f6468b6d33230ee79873628d327b72f412`.
Changes in this checkpoint are local and uncommitted. No merge, installation,
release, tag, hardware access, or owner-media inference was performed.

## Correction to previous acceptance claims

Earlier synthetic IPC writers did not exercise the caption window, the shared
audio decoder, or the native-to-Python STOP protocol. Their success did not
establish working local-file subtitles or restart behavior.

## Source defects addressed

- Native panel and player stop hooks used a stream socket against the Python
  AF_UNIX datagram listener. Both now send datagrams; a compiled test of the
  actual panel send block reaches the real Python listener.
- The file feeder sent headerless PCM to a shared decoder that probes media
  containers. It now wraps the PCM in WAV with the actual sample format.
- File windows lacked `program_epoch`; the real decoder discarded their
  results as belonging to another program. The feeder now supplies it.
- File positions and monotonic uptime were mixed in cue scheduling, optional
  load shedding, latency telemetry and SRT. File cues now follow media time;
  absolute file SRT positions survive backward seeks.
- Paused prefetch was unbounded and playing windows could overlap repeatedly.
  Prefetch is now limited, windows advance contiguously, and forward/backward
  seeks invalidate queued and in-flight generations. Applied configuration
  revisions restart prefetch instead of leaving only obsolete cached audio.
- File mode does not inherit broadcast PID/SID selection or await DVB buffer
  acknowledgements. File buffer readiness is published independently of cue
  display (including decoded silent intervals).
- Removed injected `--spu-filter=marq`, which the owner's libVLC log explicitly
  rejected. The old test asserting that unsupported option was corrected.

## Evidence

`QT_QPA_PLATFORM=offscreen /usr/bin/python3 -m pytest
 tests/test_file_caption_clock.py tests/test_media_owner_round3.py
 tests/test_stable_first_feature_parity.py -q`: **74 passed**.

New tests include real FFmpeg extraction, real shared decoder probe/audio
selection with only recognition stubbed, bounded paused prefetch, both seek
directions, media-clock cue/SRT behavior, compiled native datagram delivery,
and the full Qt caption window's own IPC publication and STOP cleanup. The
full-window test found the missing epoch and configuration-revision defects;
it does not write synthetic caption JSON or bypass the service event loop.
The same full-window test passed using packaged preview Python modules.

A newly built native binary and current Python modules are packaged under
`playback-clock-v2/AppDir/AppRun`. The four caption/control/SRT Python files
were byte-compared against current source. Existing installation and older
`playback-full-window` preview were not replaced in this checkpoint.

## HOLD / remaining acceptance

Actual Whisper/translation inference and quality on owner media, native
seek/Stop/restart behavior with real model latency, decoder clock errors,
Appearance rendering, and RAM/VRAM cleanup under active inference remain
unverified. The native initial buffer still has its existing timeout; these
tests do not establish that every seek triggers a new native hold. No CI run
is claimed for these local changes. The documentation handoff branch was not
present in local refs; its historical state was not reconstructed here.

## Later owner-feedback checkpoint: seek hold and Appearance (2026-11-28)

The owner resolved the TV issue independently; DVB scanning/configuration is
outside this continuation. The owner still reported playback ASR options,
Appearance and stale captions after seeks. The earlier timeout/seek HOLD above
is superseded only within the explicitly tested scope below.

### Changes

- The native player publishes atomic, JSON-escaped file position state with a
  player timeline epoch. Position discontinuities invalidate old acknowledgements.
- Local-file output includes file path, player epoch, analysis generation and
  the analyzed interval. Native resume requires all of them to cover the current
  playhead. A seek re-arms the pause; a configured time limit alone no longer
  resumes video before analysis is ready. An already user-paused video is not
  automatically unpaused.
- Stop AI can release an application-owned analysis pause; missing/stopped
  caption services also release it instead of leaving playback stuck forever.
- Appearance-only edits apply immediately and do not apply pending Whisper
  choices. File Appearance uses separate settings from TV. Native file text
  size follows the actual requested size instead of the compact TV size cap.
- Processing-option changes such as dialogue focus and speaker processing
  invalidate prefetched file windows when Apply is pressed.
- Removed automatic injection of marq into the wrong `--sub-filter` category.
  The libVLC marquee API enables its sub-source directly. Both text-only and
  PNG-backed native compositing were observed with the synthetic local fixture.

### Evidence and limits

- Acceptance, parity and file-clock suites: **75 passed**.
- Full caption-window test changes Appearance without Apply, verifies pending
  dialogue focus is NOT applied by that cosmetic edit, presses Apply, and
  verifies the speech-processing choice reaches the decoder call.
- Production native hold block is compiled and executed in a separate C++
  regression: no timeout resume, stale epoch rejected, wrong interval rejected,
  current interval accepted, user pause preserved.
- `tests/owner_round3/playback_seek_e2e.py` ran against the final packaged
  `playback-seek-v3/AppDir` binary AND packaged Python modules under Xvfb and
  a private D-Bus session. A bubblewrap private `/dev` exposes no DVB devices;
  HOME/settings/media are synthetic and isolated.
- The real native player paused and resumed at 12300 ms, paused again after
  forward seek to 30000 ms and backward seek to 5000 ms, and required matching
  epoch/interval acknowledgements. Tests allow 150 ms position-report jitter.
- Live Appearance changes (top position, requested 34 px, 70% backing) reached
  IPC and the native renderer. Synthetic screenshots were inspected.
- Stopping the real caption service during a new analysis pause released the
  owned pause. The complete final packaged E2E run passed.

ASR in these GUI/E2E runs is an explicitly delayed stub, not owner-model
inference. Real Whisper accuracy, each selected model/provider, translation
quality, word-level alignment on owner media, and device/VRAM acceptance remain
HOLD. No claim of lip-sync accuracy or complete Whisper-settings acceptance.
No installation, TV configuration change, merge, push, tag, release or CI result
is claimed. Changes remain local on top of the base commit noted above.

## Owner-approved follow-up polish (2026-11-28)

Owner reported the seek preview working and requested improvements. No merge,
release, installation replacement, or TV work was inferred from that request.

- Added file-only readiness messages: waiting for playhead, current-position
  analysis, measured analyzed-through time/lookahead, stopped, and actionable
  errors. No fabricated completion percentage, ETA, RF claim, or silence claim.
- File errors retain a concise extraction/recognition reason and suggest checking
  Whisper settings/AI Caption Refresh or Stop AI to cancel the analysis pause.
  A prefetch-end error does not hide valid analyzed current-position coverage.
- On-video and caption-rectangle visibility now apply live, independently of
  pending processing settings, and persist in the separate file Appearance store.
- TV health messages and the misleading request to resume BEFORE file analysis
  are no longer used for local playback.

Acceptance/parity/file clock/status suites: **89 passed**. The full-window
regression additionally toggles on-video output without Apply and verifies
pending dialogue-focus settings remain unapplied until Apply is pressed.
The full-window test also passed against packaged v4 Python modules.

`playback-polish-v4/AppDir/AppRun` reuses the already-built v3 native binary;
only Python status/Appearance logic changed in this checkpoint. Final packaged
native E2E again passed middle start, live native Appearance, both seek directions,
and service stop during analysis, with only ASR stubbed and no DVB devices exposed.
No traceback or failed-marq-filter message was found in that isolated test log.
The working v3 preview was preserved. Real-model/translation acceptance limits
from the prior checkpoint still apply. No new CI or release result is claimed.
