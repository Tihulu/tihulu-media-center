## `record-unified-rs` in Rust

![record-unified-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `record_unified.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 2936 / 2936 |
| Speedup, call included | 4.9x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 2936 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `is_local_file` | 22 | 316 ns | 251 ns | 1.3x |
| `supported_input` | 98 | 355 ns | 391 ns | 1.1x slower |
| `live_tv` | 15 | 44 ns | 188 ns | 4.3x slower |
| `start_busy` | 215 | 56 ns | 330 ns | 5.9x slower |
| `nothing_recordable` | 215 | 58 ns | 329 ns | 5.7x slower |
| `folder_usable` | 93 | 170 ns | 390 ns | 2.3x slower |
| `capture_kind` | 14 | 44 ns | 224 ns | 5.1x slower |
| `destination_ok` | 92 | 49 ns | 238 ns | 4.8x slower |
| `stop_decision` | 216 | 82 ns | 635 ns | 7.7x slower |
| `destructor_order` | 14 | 108 ns | 809 ns | 7.5x slower |
| `source_changed` | 218 | 48 ns | 418 ns | 8.7x slower |
| `capture_finished` | 231 | 74 ns | 979 ns | 13x slower |
| `captions_gate` | 215 | 58 ns | 341 ns | 5.9x slower |
| `ai_finished` | 225 | 85 ns | 1.0 µs | 12x slower |
| `mux_finished` | 219 | 84 ns | 762 ns | 9.0x slower |
| `library_add` | 215 | 181 ns | 975 ns | 5.4x slower |
| `library_cap` | 14 | 93 ns | 3.4 µs | 36x slower |
| `recordings_folder` | 215 | 117 ns | 471 ns | 4.0x slower |
| `button_label` | 14 | 46 ns | 262 ns | 5.7x slower |
| `tooltip` | 224 | 602 ns | 1.0 µs | 1.7x slower |
| `error_tail` | 136 | 57 ns | 285 ns | 5.0x slower |
| `targets_allowed` | 16 | 198 ns | 317 ns | 1.6x slower |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
