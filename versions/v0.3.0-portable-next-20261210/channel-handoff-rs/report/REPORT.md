## `channel-handoff-rs` in Rust

![channel-handoff-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `channel_handoff.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 90 / 90 |
| Speedup, call included | 1.3x (geometric mean) |
| Fallback to the original | 0.0% (0 of 90 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `owner_marker_filename` | 38 | 1.2 µs | 485 ns | 2.6x |
| `parse_tune_marker` | 52 | 301 ns | 445 ns | 1.5x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `ChannelHandoff` | `channel_handoff.py:149` | class: public attribute 'native_tune_state', public attribute 'program_epoch', public attribute 'program_id' |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
