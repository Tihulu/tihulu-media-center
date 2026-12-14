## `radio-buffer-rs` in Rust

![radio-buffer-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `radio_buffer.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 1709 / 1709 |
| Speedup, call included | 1.8x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 1709 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `clamp_buffer_ms` | 31 | 153 ns | 208 ns | 1.4x slower |
| `selected_buffer_ms` | 44 | 326 ns | 3.1 µs | 9.4x slower |
| `requested_playback_buffer_ms` | 94 | 200 ns | 356 ns | 1.8x slower |
| `stored_buffer_preference` | 110 | 246 ns | 394 ns | 1.6x slower |
| `initial_spinbox_value` | 116 | 308 ns | 384 ns | 1.2x slower |
| `slider_step_for_buffer` | 22 | 200 ns | 278 ns | 1.4x slower |
| `buffer_ms_for_slider_step` | 14 | 242 ns | 374 ns | 1.5x slower |
| `display_value_for_buffer` | 50 | 284 ns | 407 ns | 1.4x slower |
| `render_status` | 94 | 267 ns | 483 ns | 1.8x slower |
| `buffer_persistence` | 92 | 403 ns | 605 ns | 1.5x slower |
| `is_valid_playing_sid` | 23 | 160 ns | 162 ns | 1.0x slower |
| `apply_radio_buffer_decision` | 232 | 360 ns | 812 ns | 2.3x slower |
| `rolling_lag_samples` | 15 | 156 ns | 417 ns | 2.7x slower |
| `p80_lag_sample` | 18 | 415 ns | 386 ns | 1.1x |
| `recommended_buffer_ms` | 92 | 331 ns | 491 ns | 1.5x slower |
| `recommendation_above_ceiling` | 91 | 331 ns | 483 ns | 1.5x slower |
| `auto_adjusts_now` | 230 | 149 ns | 423 ns | 2.8x slower |
| `advisory_difference_noticed` | 91 | 313 ns | 473 ns | 1.5x slower |
| `validate_host_audio_cache` | 36 | 142 ns | 339 ns | 2.4x slower |
| `validate_benchmark_buffer` | 30 | 112 ns | 198 ns | 1.8x slower |
| `end_to_end_latency_s` | 91 | 240 ns | 526 ns | 2.2x slower |
| `suggested_buffer_ms` | 93 | 311 ns | 482 ns | 1.5x slower |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
