## `remote-hub-rs` in Rust

![remote-hub-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `remote_hub.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 2218 / 2218 |
| Speedup, call included | 3.4x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 2218 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `native_pid_allowed` | 19 | 55 ns | 167 ns | 3.1x slower |
| `welle_port_allowed` | 18 | 55 ns | 189 ns | 3.4x slower |
| `hub_port_allowed` | 14 | 51 ns | 197 ns | 3.9x slower |
| `bind_allowed` | 45 | 59 ns | 262 ns | 4.4x slower |
| `catalog_entry_allowed` | 213 | 341 ns | 1.3 µs | 3.9x slower |
| `catalog_kind` | 14 | 270 ns | 1.2 µs | 4.3x slower |
| `dab_sid_allowed` | 116 | 127 ns | 106 ns | 1.2x |
| `dab_stream_allowed` | 117 | 110 ns | 104 ns | 1.1x |
| `dab_entry` | 120 | 386 ns | 785 ns | 2.0x slower |
| `dab_services` | 15 | 3.0 µs | 7.7 µs | 2.6x slower |
| `sniff_image` | 16 | 249 ns | 966 ns | 3.9x slower |
| `image_gate` | 209 | 195 ns | 1.0 µs | 5.3x slower |
| `slide_size_ok` | 14 | 212 ns | 725 ns | 3.4x slower |
| `segment_size_ok` | 14 | 207 ns | 722 ns | 3.5x slower |
| `recent_failures` | 175 | 236 ns | 720 ns | 3.1x slower |
| `pairing_allowed` | 91 | 305 ns | 816 ns | 2.7x slower |
| `pin_matches` | 92 | 86 ns | 388 ns | 4.5x slower |
| `session_live` | 92 | 70 ns | 316 ns | 4.5x slower |
| `session_expiry` | 13 | 201 ns | 758 ns | 3.8x slower |
| `post_body_allowed` | 18 | 188 ns | 610 ns | 3.2x slower |
| `origin_allowed` | 92 | 426 ns | 817 ns | 1.9x slower |
| `payload_object` | 14 | 124 ns | 670 ns | 5.4x slower |
| `hls_name_allowed` | 18 | 271 ns | 1.1 µs | 4.2x slower |
| `hls_mime` | 14 | 243 ns | 898 ns | 3.7x slower |
| `playback_target_allowed` | 15 | 54 ns | 196 ns | 3.6x slower |
| `source_kind_allowed` | 15 | 52 ns | 196 ns | 3.8x slower |
| `start_gate` | 223 | 231 ns | 744 ns | 3.2x slower |
| `control_gate` | 218 | 192 ns | 1.1 µs | 5.7x slower |
| `lyric_translations_ok` | 93 | 67 ns | 334 ns | 5.0x slower |
| `caption_content_kind` | 91 | 75 ns | 363 ns | 4.8x slower |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
