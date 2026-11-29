# ASR adapter investigation — next integration gate

Status: investigated source, **not implemented**. No inference/model startup,
owner media access or production-settings import performed.

## Source evidence

- `source/installed-package/tv_center/file_live_captions.py:serve` accepts
  newline JSON `{revision, position}` and emits window cues/status plus revision.
  It reads `AISettings` and configures the environment before serving.
- `tests/test_file_caption_clock.py` exercises the actual `CaptionTap` feeder
  with generated media, isolated runtime state and a deliberately stubbed model.
  This is not evidence of real inference in Portable Next.
- Additional Step 5 analysis identified the existing `CaptionTap` file feeder,
  shared media-AI backend selection and native position-state JSON as possible
  reuse points. Its full mapping is research, not a verified portable adapter.

## Decision: do not wire a pathname into the browser API

The current browser file picker supplies a `File`/blob URL, not an authorized
native filesystem path. The loopback host deliberately receives neither file
contents nor filenames. Writing legacy position JSON alone cannot make these
two media identities equivalent and does not connect recognition.

Therefore do not:

- accept arbitrary filesystem paths through `/api/command`;
- scan owner directories or infer a path from a basename;
- silently load `AISettings`, production models or receiver services;
- advertise ASR as connected merely because the Rust state bridge works;
- reuse Linux runtime sockets/Qt as proof of Windows/macOS support.

## Candidate integration paths

1. **Isolated development harness first:** operator explicitly selects generated
   test media and an already-approved local runtime/model on the command line.
   Map an opaque media handle to that one file within the host, keep separate
   settings/runtime storage and guard the subprocess output with the full
   Rust session identity. No arbitrary-path HTTP API or model downloads.
2. **Desktop-shell adapter later:** a native open-file dialog establishes an
   authorized handle usable by both player and analysis adapter. Choose the
   shell/media backend only after codec/platform, packaging and startup-cost
   checks; the browser prototype is not already that shell.

Prefer (1) as the smallest independent real-inference acceptance gate, then
carry the same handle/session contract into (2). Legacy worker output must be
validated and associated with the request's captured full identity; its revision
alone is insufficient to authorize a Rust hold release.

## Required tests before enabling recognition

- No owner-settings reads or implicit runtime/model downloads.
- Generated media only; real decode and real inference explicitly distinguished
  from stubbed unit tests.
- Seek/reopen/Stop/Apply during inference: stale ACKs/cues cannot release holds.
- Player-clock coverage, user-pause preservation and worker failure recovery.
- Worker output size/time limits; safe stderr handling; close owned processes.
- Browser/media-handle consistency and native path access authorization.
- Optional dependencies and each actual operating system tested separately.
