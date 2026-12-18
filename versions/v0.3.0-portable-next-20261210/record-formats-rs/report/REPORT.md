## `record-formats-rs` in Rust

![record-formats-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `record_formats.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 2255 / 2255 |
| Speedup, call included | 4.3x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 2255 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `fm_encode_argv` | 13 | 112 ns | 1.4 µs | 13x slower |
| `tv_pcm_tap_argv` | 14 | 241 ns | 904 ns | 3.7x slower |
| `tv_encode_argv` | 213 | 371 ns | 3.6 µs | 9.8x slower |
| `fm_recording_name` | 222 | 191 ns | 827 ns | 4.3x slower |
| `tv_recording_name` | 218 | 213 ns | 839 ns | 3.9x slower |
| `session_prefix` | 13 | 147 ns | 2.1 µs | 14x slower |
| `fm_record_flags_allowed` | 92 | 49 ns | 280 ns | 5.7x slower |
| `tv_record_flags_allowed` | 214 | 52 ns | 327 ns | 6.4x slower |
| `tv_tuner_lease_refusal` | 14 | 45 ns | 207 ns | 4.6x slower |
| `fm_encoder_refusal` | 91 | 49 ns | 275 ns | 5.7x slower |
| `tv_encoder_refusal` | 14 | 42 ns | 211 ns | 5.0x slower |
| `recording_size_ok` | 98 | 225 ns | 519 ns | 2.3x slower |
| `fm_record_write` | 90 | 343 ns | 658 ns | 1.9x slower |
| `tv_record_write` | 89 | 354 ns | 680 ns | 1.9x slower |
| `fm_recordings_listed` | 14 | 3.6 µs | 13.2 µs | 3.6x slower |
| `tv_recordings_listed` | 41 | 427 ns | 473 ns | 1.1x slower |
| `fm_recording_allowed` | 18 | 65 ns | 191 ns | 2.9x slower |
| `tv_recording_allowed` | 17 | 64 ns | 197 ns | 3.1x slower |
| `medium_format` | 13 | 66 ns | 231 ns | 3.5x slower |
| `medium_backend` | 13 | 49 ns | 219 ns | 4.5x slower |
| `recording_name_guard` | 89 | 57 ns | 273 ns | 4.8x slower |
| `recording_write` | 211 | 66 ns | 364 ns | 5.5x slower |
| `recording_name` | 220 | 84 ns | 861 ns | 10x slower |
| `utc_moment` | 224 | 364 ns | 947 ns | 2.6x slower |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
