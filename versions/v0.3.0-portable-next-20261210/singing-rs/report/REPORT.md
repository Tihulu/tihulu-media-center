## `singing-rs` in Rust

![singing-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `singing.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 341 / 341 |
| Speedup, call included | 3.9x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 341 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `ffmpeg_audio_filter` | 178 | 203 ns | 575 ns | 2.8x slower |
| `whisper_vad_settings` | 163 | 159 ns | 861 ns | 5.4x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `ASRDecodeVariant` | `singing.py:150` | class: public attribute 'request' |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
