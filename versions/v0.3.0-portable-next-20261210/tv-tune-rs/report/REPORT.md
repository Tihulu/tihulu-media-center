## `tv-tune-rs` in Rust

![tv-tune-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `tv_tune.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 3341 / 3341 |
| Speedup, call included | 3.7x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 3341 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `scan_source_list` | 95 | 154 ns | 462 ns | 3.0x slower |
| `is_targeted_scan_source` | 18 | 47 ns | 187 ns | 4.0x slower |
| `t2_transponder_properties` | 15 | 275 ns | 697 ns | 2.5x slower |
| `targeted_transponders` | 2 | 452 ns | 4.8 µs | 11x slower |
| `connected_frontend_count` | 15 | 230 ns | 505 ns | 2.2x slower |
| `usable_source_names` | 16 | 224 ns | 662 ns | 3.0x slower |
| `source_matches_connected` | 94 | 220 ns | 359 ns | 1.6x slower |
| `reacquire_retry_delay_ms` | 15 | 258 ns | 364 ns | 1.4x slower |
| `retry_still_valid` | 215 | 49 ns | 324 ns | 6.6x slower |
| `tune_reacquire_decision` | 217 | 276 ns | 603 ns | 2.2x slower |
| `frontend_refusal_branch` | 220 | 55 ns | 318 ns | 5.8x slower |
| `frontend_refusal_message` | 215 | 231 ns | 935 ns | 4.0x slower |
| `retune_pending_note` | 90 | 526 ns | 561 ns | 1.1x slower |
| `unusable_frontend_note` | 219 | 536 ns | 971 ns | 1.8x slower |
| `socket_owner_pid` | 24 | 177 ns | 4.8 µs | 27x slower |
| `marker_name_for_socket` | 112 | 1.0 µs | 2.4 µs | 2.3x slower |
| `marker_read_allowed` | 239 | 177 ns | 623 ns | 3.5x slower |
| `tune_marker_identity` | 226 | 490 ns | 28.7 µs | 58x slower |
| `observe_owner_marker` | 427 | 2.0 µs | 22.8 µs | 12x slower |
| `local_tv_url_allowed` | 201 | 1.7 µs | 516 ns | 3.2x |
| `channel_entries_allowed` | 130 | 3.3 µs | 12.1 µs | 3.7x slower |
| `tv_relay_availability` | 213 | 83 ns | 617 ns | 7.4x slower |
| `requires_boolean_flags` | 214 | 177 ns | 651 ns | 3.7x slower |
| `require_upstream_lease` | 14 | 96 ns | 534 ns | 5.6x slower |
| `selected_relay_channel` | 95 | 271 ns | 647 ns | 2.4x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `render_placeholders` | `tv_tune.py:875` | takes '*args' |
| `render_diagnostic` | `tv_tune.py:891` | takes '*args' |
| `UpstreamLeaseRefused` | `tv_tune.py:834` | class: inherits from RuntimeError |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
