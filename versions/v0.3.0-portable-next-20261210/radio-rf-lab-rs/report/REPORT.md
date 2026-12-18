## `radio-rf-lab-rs` in Rust

![radio-rf-lab-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `radio_rf_lab.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 3468 / 3468 |
| Speedup, call included | 1.6x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 3468 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `survey_band` | 225 | 155 ns | 151 ns | 1.0x |
| `survey_bands` | 2 | 115 ns | 154 ns | 1.3x slower |
| `survey_bounds` | 213 | 216 ns | 159 ns | 1.4x |
| `survey_range` | 212 | 209 ns | 170 ns | 1.2x |
| `direct_sampling_required` | 218 | 207 ns | 155 ns | 1.3x |
| `build_survey_command` | 245 | 194 ns | 272 ns | 1.4x slower |
| `candidate_cap` | 21 | 51 ns | 244 ns | 4.8x slower |
| `peak_is_candidate` | 311 | 208 ns | 242 ns | 1.2x slower |
| `parse_power_csv` | 352 | 1.2 µs | 1.5 µs | 1.2x slower |
| `conflict_names` | 16 | 248 ns | 415 ns | 1.7x slower |
| `survey_available_reason` | 212 | 207 ns | 167 ns | 1.2x |
| `survey_availability` | 299 | 360 ns | 799 ns | 2.2x slower |
| `survey_idle_state` | 2 | 190 ns | 1.1 µs | 5.7x slower |
| `survey_running_note` | 213 | 211 ns | 161 ns | 1.3x |
| `survey_running_state` | 254 | 271 ns | 1.4 µs | 5.2x slower |
| `survey_snapshot` | 11 | 305 ns | 612 ns | 2.0x slower |
| `survey_stop_state` | 11 | 219 ns | 453 ns | 2.1x slower |
| `survey_finalize_state` | 201 | 307 ns | 740 ns | 2.4x slower |
| `survey_start_refusal` | 90 | 117 ns | 147 ns | 1.3x slower |
| `survey_preflight_refusal` | 108 | 101 ns | 243 ns | 2.4x slower |
| `survey_binary_refusal` | 14 | 46 ns | 63 ns | 1.4x slower |
| `survey_read_budget` | 2 | 80 ns | 80 ns | 1.0x slower |
| `survey_output_refusal` | 19 | 49 ns | 69 ns | 1.4x slower |
| `survey_stop_reason` | 14 | 47 ns | 62 ns | 1.3x slower |
| `survey_deadline_reached` | 203 | 46 ns | 117 ns | 2.6x slower |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
