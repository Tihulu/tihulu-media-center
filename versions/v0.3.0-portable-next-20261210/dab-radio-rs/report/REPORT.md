## `dab-radio-rs` in Rust

![dab-radio-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `dab_radio.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 1126 / 1126 |
| Speedup, call included | 2.9x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 1126 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `clean_text` | 234 | 380 ns | 7.8 µs | 20x slower |
| `decoder_label` | 237 | 457 ns | 9.2 µs | 20x slower |
| `safe_sid` | 83 | 104 ns | 138 ns | 1.3x slower |
| `decoder_timestamp` | 38 | 132 ns | 102 ns | 1.3x |
| `mot_slide_accepted` | 17 | 81 ns | 313 ns | 3.8x slower |
| `channel_label` | 14 | 278 ns | 462 ns | 1.7x slower |
| `normalized_channel` | 28 | 216 ns | 278 ns | 1.3x slower |
| `service_source_id` | 141 | 371 ns | 442 ns | 1.2x slower |
| `local_endpoint_allowed` | 28 | 231 ns | 276 ns | 1.2x slower |
| `local_endpoint_refusal` | 28 | 258 ns | 262 ns | 1.0x slower |
| `parse_mux` | 229 | 4.5 µs | 32.9 µs | 7.3x slower |
| `archive_plan` | 49 | 814 ns | 7.2 µs | 8.8x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `utc_now` | `dab_radio.py:197` | takes nothing and reads the clock or randomness ('datetime.now'): one recorded case is one moment |
| `DABError` | `dab_radio.py:185` | class: inherits from RuntimeError |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
