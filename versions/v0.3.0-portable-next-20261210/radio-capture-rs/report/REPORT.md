## `radio-capture-rs` in Rust

![radio-capture-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `radio_capture.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 1722 / 1722 |
| Speedup, call included | 4.3x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 1722 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `validate_capture_budget` | 227 | 155 ns | 365 ns | 2.3x slower |
| `window_seconds` | 31 | 48 ns | 83 ns | 1.7x slower |
| `fresh_bytes` | 91 | 188 ns | 552 ns | 2.9x slower |
| `carry_bytes` | 13 | 153 ns | 399 ns | 2.6x slower |
| `is_short_read` | 95 | 233 ns | 527 ns | 2.3x slower |
| `reader_stops` | 216 | 173 ns | 509 ns | 2.9x slower |
| `compose_window` | 215 | 250 ns | 9.3 µs | 37x slower |
| `window_item` | 211 | 53 ns | 654 ns | 12x slower |
| `bounded_admission` | 231 | 266 ns | 2.1 µs | 7.8x slower |
| `window_limit_reached` | 178 | 180 ns | 330 ns | 1.8x slower |
| `next_returns_none` | 214 | 49 ns | 344 ns | 7.1x slower |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
