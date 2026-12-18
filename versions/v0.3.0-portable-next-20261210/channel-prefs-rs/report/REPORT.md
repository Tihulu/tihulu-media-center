## `channel-prefs-rs` in Rust

![channel-prefs-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `channel_prefs.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 3328 / 3328 |
| Speedup, call included | 1.3x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 3328 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `profile_key` | 265 | 158 ns | 268 ns | 1.7x slower |
| `current_profile_key` | 254 | 218 ns | 300 ns | 1.4x slower |
| `channel_key` | 19 | 285 ns | 370 ns | 1.3x slower |
| `service_type` | 17 | 51 ns | 297 ns | 5.8x slower |
| `preferences_oversized` | 16 | 177 ns | 199 ns | 1.1x slower |
| `preferences_version_ok` | 18 | 67 ns | 133 ns | 2.0x slower |
| `empty_preferences` | 2 | 104 ns | 152 ns | 1.5x slower |
| `default_preferences_file` | 2 | 77 ns | 83 ns | 1.1x slower |
| `load_preferences` | 110 | 281 ns | 358 ns | 1.3x slower |
| `default_included` | 14 | 42 ns | 58 ns | 1.4x slower |
| `default_order` | 16 | 172 ns | 202 ns | 1.2x slower |
| `new_after_scan` | 226 | 137 ns | 160 ns | 1.2x slower |
| `preference_rows` | 225 | 449 ns | 682 ns | 1.5x slower |
| `row_counter_sentence` | 13 | 506 ns | 301 ns | 1.7x |
| `row_matches_filter` | 221 | 97 ns | 182 ns | 1.9x slower |
| `saved_entries` | 23 | 41.4 µs | 54.7 µs | 1.3x slower |
| `saved_profile` | 220 | 294 ns | 304 ns | 1.0x slower |
| `save_preferences` | 223 | 544 ns | 587 ns | 1.1x slower |
| `neighbor_index` | 237 | 74 ns | 104 ns | 1.4x slower |
| `update_rows` | 246 | 409 ns | 303 ns | 1.3x |
| `channel_update` | 256 | 475 ns | 282 ns | 1.7x |
| `editor_toggle` | 215 | 368 ns | 218 ns | 1.7x |
| `bulk_inclusion` | 222 | 128 ns | 179 ns | 1.4x slower |
| `remote_channel_action_gate` | 223 | 163 ns | 178 ns | 1.1x slower |
| `channel_manager_opens` | 15 | 45 ns | 59 ns | 1.3x slower |
| `editor_save_outcome` | 16 | 164 ns | 288 ns | 1.8x slower |
| `editor_accepted` | 14 | 48 ns | 68 ns | 1.4x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `visible_curated_rows` | `channel_prefs.py:630` | calls its parameter 'frequency_text': a callable |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
