## `fm-rds-rs` in Rust

![fm-rds-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `fm_rds.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 2920 / 2920 |
| Speedup, call included | 1.5x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 2920 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `station_label` | 257 | 162 ns | 303 ns | 1.9x slower |
| `event_title` | 100 | 46 ns | 85 ns | 1.8x slower |
| `validate_request` | 388 | 205 ns | 260 ns | 1.3x slower |
| `validate_rds2_option` | 21 | 142 ns | 146 ns | 1.0x slower |
| `availability` | 212 | 219 ns | 240 ns | 1.1x slower |
| `start_gate` | 244 | 256 ns | 440 ns | 1.7x slower |
| `build_commands` | 316 | 174 ns | 338 ns | 1.9x slower |
| `decode_rds_group` | 741 | 1.7 µs | 3.1 µs | 1.8x slower |
| `rds2_image_group` | 64 | 108 ns | 192 ns | 1.8x slower |
| `rds2_image_plan` | 247 | 159 ns | 289 ns | 1.8x slower |
| `record_fingerprint` | 28 | 133 ns | 178 ns | 1.3x slower |
| `record_admitted` | 232 | 241 ns | 262 ns | 1.1x slower |
| `json_line_accepted` | 70 | 80 ns | 159 ns | 2.0x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `CaptureRefusal` | `fm_rds.py:291` | class: inherits from RuntimeError |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
