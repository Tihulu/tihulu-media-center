## `tv-web-tv-rs` in Rust

![tv-web-tv-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `tv_web_tv.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 564 / 564 |
| Speedup, call included | 2.2x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 564 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `region_allowed` | 29 | 95 ns | 187 ns | 2.0x slower |
| `catalog_path` | 17 | 182 ns | 241 ns | 1.3x slower |
| `catalog_url` | 15 | 159 ns | 247 ns | 1.5x slower |
| `download_acceptable` | 178 | 58 ns | 183 ns | 3.1x slower |
| `parse_playlist` | 20 | 507.6 µs | 981.3 µs | 1.9x slower |
| `catalog_status` | 14 | 211 ns | 577 ns | 2.7x slower |
| `play_url_decision` | 22 | 342 ns | 817 ns | 2.4x slower |
| `filter_hidden` | 94 | 63 ns | 270 ns | 4.3x slower |
| `toggle_favorite` | 175 | 227 ns | 359 ns | 1.6x slower |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
