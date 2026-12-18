## `tv-epg-rs` in Rust

![tv-epg-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `tv_epg.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 351 / 351 |
| Speedup, call included | 2.6x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 351 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `epg_table_qualifier` | 25 | 300 ns | 359 ns | 1.2x slower |
| `epg_table_declaration` | 24 | 305 ns | 1.2 µs | 4.1x slower |
| `epg_genre_table_rewrite` | 26 | 1.6 µs | 2.5 µs | 1.6x slower |
| `epg_genre_call_rewrite` | 97 | 330 ns | 486 ns | 1.5x slower |
| `epg_capability_row` | 29 | 337 ns | 1.3 µs | 3.8x slower |
| `epg_scan_row` | 28 | 552 ns | 2.5 µs | 4.5x slower |
| `epg_readiness` | 122 | 694 ns | 2.8 µs | 4.1x slower |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
