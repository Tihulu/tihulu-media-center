# v0.3.0-portable-next-20261210 — portable-next Rust pilot checkpoints

**This is NOT an installable release.** The `versions/` convention publishes
installable versions with their own one-line installer; this directory
deliberately carries no `install.sh`, no tag and no app artifact sums,
because **public releases, install, merge and platform acceptance remain
HOLD** (see `docs/portable-next/feature-preservation.json` and the
checkpoints in `docs/portable-next/CHECKPOINTS.md`, CP136–CP139).

What it holds instead: every frozen decision half that now has a
**byte-identical Rust port**, with its recording, its diff result and its
gate result, so the parity evidence is versioned and replayable from this
directory:

| Pilot | Unit (frozen decision half) | Cases | Behavior | Gate |
|---|---|---|---|---|
| `record-ai-subtitles-rs` | `portable/analysis/record_ai_subtitles.py` (38 exports) | 908 | 908/908 match | passed, 20/20 |
| `tv-epg-rs` | `portable/analysis/tv_epg.py` (7 exports) | 351 | 351/351 match | passed, 20/20 |
| `tv-timeshift-rs` | `portable/analysis/tv_timeshift.py` (4 exports) | 722 | 722/722 match | passed, 20/20 |
| `singing-rs` | `portable/analysis/singing.py` (2 exports) | 341 | 341/341 match | passed, 20/20 |

Each gate compares the Rust port against the ORIGINAL Python decision half
function by function, error messages included (`record --messages`), on the
recorded cases and on freshly drawn held-out inputs; the recordings
(`cases.jsonl`) and the test-derived inputs (`test-inputs.jsonl`) are
committed with every crate.

Replay from this directory:

```
RUSTUP_TOOLCHAIN=1.97 rust-anything gate record-ai-subtitles-rs
RUSTUP_TOOLCHAIN=1.97 rust-anything gate tv-epg-rs
RUSTUP_TOOLCHAIN=1.97 rust-anything gate tv-timeshift-rs
RUSTUP_TOOLCHAIN=1.97 rust-anything gate singing-rs
```

The audit trail of every gate result is `audit.jsonl` in this directory
(the entries record the crates' former location, `rust/<crate>`, before
this version directory was opened).

What is NOT claimed: no Whisper, Argos, ffmpeg, EPG capture, timeshift file,
DVB frontend, hardware, network or install ran for these ports — they prove
that the ported decision halves compute identically, nothing about the
installed application. The feature registry is deliberately unchanged: a
byte-identical Rust port is additional proof, never a row promotion (CP133
policy); the weighted feature metric stays at 30.51% (18.0/59).