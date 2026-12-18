## `tv-scan-rs` in Rust

![tv-scan-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `tv_scan.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 1591 / 1591 |
| Speedup, call included | 4.0x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 1591 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `dvb_menu_actions` | 2 | 166 ns | 957 ns | 5.8x slower |
| `channels_menu_label` | 2 | 72 ns | 91 ns | 1.3x slower |
| `full_scan_request_decision` | 92 | 49 ns | 276 ns | 5.6x slower |
| `full_scan_confirmed` | 22 | 44 ns | 174 ns | 4.0x slower |
| `full_scan_request_needs_confirmation` | 14 | 45 ns | 201 ns | 4.5x slower |
| `full_scan_plan` | 217 | 136 ns | 1.1 µs | 8.2x slower |
| `release_settle_delay_ms` | 2 | 72 ns | 82 ns | 1.1x slower |
| `scan_dialog_open_decision` | 15 | 65 ns | 234 ns | 3.6x slower |
| `scan_dialog_window_contract` | 2 | 103 ns | 333 ns | 3.2x slower |
| `is_scanning` | 16 | 43 ns | 186 ns | 4.3x slower |
| `scan_owner_refusal` | 216 | 77 ns | 543 ns | 7.1x slower |
| `scan_dialog_teardown_steps` | 92 | 83 ns | 529 ns | 6.4x slower |
| `status_tick_allowed` | 14 | 44 ns | 201 ns | 4.6x slower |
| `found_channel_allowed` | 14 | 45 ns | 202 ns | 4.5x slower |
| `scan_finish_allowed` | 14 | 44 ns | 202 ns | 4.6x slower |
| `dialog_accepted_steps` | 14 | 55 ns | 396 ns | 7.2x slower |
| `default_scan_source_index` | 222 | 290 ns | 662 ns | 2.3x slower |
| `auto_t2_normal_applies` | 217 | 61 ns | 343 ns | 5.6x slower |
| `sql_free_key_fixed` | 404 | 188 ns | 341 ns | 1.8x slower |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
