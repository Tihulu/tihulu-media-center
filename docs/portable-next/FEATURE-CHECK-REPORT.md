# Feature check — 2026-12-01

**All 59 listed legacy feature groups were audited. Replacement remains HOLD.**
This is a candidate source/existing-evidence audit, not a claim that every
feature ran on real media, every platform or physical hardware.

The accepted application, its installation and user data remain untouched.
Missing candidate functionality does **not** mean it was removed from the
accepted application. Frozen source variants are not a proven installed-binary
match, and this inventory is not proof of exhaustive legacy-menu coverage.

## Result

| Candidate state | Feature groups |
|---|---:|
| PARTIAL | 10 |
| MISSING | 45 |
| UNVERIFIED | 4 |
| PRESERVED | 0 |

No data-fixture migration is marked verified. The readiness command exits
**3 / HOLD**, with **120 blockers**. A structural CI pass cannot authorize
installation, replacement, merge or release.

## Paired-agent coverage

| Report | Assigned scope | Rows | Partial / Missing / Unverified |
|---|---|---:|---|
| [Part 1](evidence/feature-audit-20261201-part1.json) | Media, transport, captions and subtitle tracks | 15 | 6 / 7 / 2 |
| [Part 2](evidence/feature-audit-20261201-part2.json) | ASR, translation and profiles | 15 | 4 / 10 / 1 |
| [Part 3](evidence/feature-audit-20261201-part3.json) | AI management, radio and TV discovery | 15 | 0 / 14 / 1 |
| [Part 4](evidence/feature-audit-20261201-part4.json) | TV extras, recording, remote access and installation | 14 | 0 / 14 / 0 |

Coordinator validation: exact 59-ID coverage, zero duplicates, zero unresolved
listed file references, matching report schemas and zero disagreements with
the current registry. Reports cite structural tests as such, never as hardware
or functional acceptance for missing features.

## Important conclusions

- Existing generated-file Linux Qt evidence covers bounded playback, CPU ASR,
  Argos translation, seek/EOF recovery, Appearance preview/cancel, isolated
  translation Stop/restart and volume/mute isolation. It is not complete
  legacy-workflow or Windows/macOS native acceptance.
- The Faster-Whisper CUDA device path exists in source. Its earlier MISSING
  classification was corrected to UNVERIFIED. No GPU model was loaded or
  GPU/VRAM release test performed; the native Whisper.cpp adapter is CPU-only.
- Major gaps remain: TV/radio adapters, EPG/teletext/timeshift, recording,
  playlists/streams, audio/subtitle track selection, full-file transcription,
  broader AI/translation management, persisted settings and installation.
- There is no media transport-bar Stop button yet. ASR Stop is a different
  operation; backend stop support does not establish a user-facing control.
- Several apparent “new IDs” were already subworkflows of existing groups:
  volume/mute under transport, preview/cancel under Appearance, EOF recovery
  under seek/ASR and configured-file opening under media. No locked baseline
  IDs were removed, silently added or promoted to PRESERVED.

## Verification and boundaries

Independent local gate: **21 stages PASS in 60.68 seconds**. Earlier in this
audit, the separate **185 shell-contract** and **73 measurement-contract**
tests passed without ResourceWarnings. These are not new native-device tests.

The four audits inspect code head `b122637`; this checkpoint changes audit
documents and the GPU classification, not runtime implementation. One
Nemotron request hit HTTP 429 and succeeded after one bounded retry with the
same approved model; no missing report was counted as complete.

No model download, owner-settings import, recording access, installation,
physical scan or tuner/SDR service operation occurred. Antennas being connected
was not treated as hardware acceptance or permission to alter services.

Next work must close the recorded functional gaps and prove fixture-backed
data preservation. Missing runtime evidence and UNKNOWN data mappings stay
blocking, regardless of green development tests.
