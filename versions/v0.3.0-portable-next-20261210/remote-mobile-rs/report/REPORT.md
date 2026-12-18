## `remote-mobile-rs` in Rust

![remote-mobile-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `remote_mobile.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 1841 / 1841 |
| Speedup, call included | 3.8x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 1841 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `service_change_decision` | 92 | 91 ns | 576 ns | 6.3x slower |
| `is_live` | 98 | 148 ns | 368 ns | 2.5x slower |
| `is_streaming` | 221 | 183 ns | 522 ns | 2.8x slower |
| `should_expire` | 93 | 203 ns | 465 ns | 2.3x slower |
| `mobile_source` | 215 | 101 ns | 821 ns | 8.1x slower |
| `snapshot_answer` | 221 | 672 ns | 3.2 µs | 4.7x slower |
| `caption_event` | 93 | 358 ns | 751 ns | 2.1x slower |
| `history_resets` | 15 | 53 ns | 227 ns | 4.3x slower |
| `host_buffer_verified` | 96 | 63 ns | 275 ns | 4.4x slower |
| `history_keeps` | 90 | 200 ns | 1.1 µs | 5.7x slower |
| `caption_history_bounded` | 14 | 143 ns | 1.5 µs | 11x slower |
| `remote_command_gate` | 94 | 163 ns | 487 ns | 3.0x slower |
| `desktop_caption_gate` | 220 | 171 ns | 627 ns | 3.7x slower |
| `command_class` | 27 | 141 ns | 439 ns | 3.1x slower |
| `player_target_gate` | 19 | 157 ns | 414 ns | 2.6x slower |
| `video_enabled_gate` | 18 | 144 ns | 380 ns | 2.6x slower |
| `video_enable_gates` | 215 | 208 ns | 642 ns | 3.1x slower |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
