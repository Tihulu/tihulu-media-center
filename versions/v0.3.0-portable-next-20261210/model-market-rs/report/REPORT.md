## `model-market-rs` in Rust

![model-market-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `model_market.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 3280 / 3280 |
| Speedup, call included | 1.5x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 3280 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `model_filename` | 21 | 142 ns | 437 ns | 3.1x slower |
| `entry_refusal` | 90 | 173 ns | 207 ns | 1.2x slower |
| `model_file_path` | 176 | 824 ns | 1.1 µs | 1.4x slower |
| `manifest_accepted` | 216 | 105 ns | 147 ns | 1.4x slower |
| `verified_manifest_entry` | 191 | 183 ns | 618 ns | 3.4x slower |
| `verified_manifest_catalog` | 15 | 185 ns | 431 ns | 2.3x slower |
| `refresh_metadata` | 13 | 256 ns | 386 ns | 1.5x slower |
| `refresh_outcome` | 15 | 86 ns | 105 ns | 1.2x slower |
| `add_local_guard_chain` | 220 | 216 ns | 214 ns | 1.0x |
| `copy_size_refusal` | 90 | 233 ns | 282 ns | 1.2x slower |
| `digest_refusal` | 90 | 49 ns | 81 ns | 1.6x slower |
| `download_entry_refusal` | 91 | 179 ns | 228 ns | 1.3x slower |
| `download_installed_refusal` | 14 | 46 ns | 66 ns | 1.5x slower |
| `download_guard_chain` | 213 | 231 ns | 229 ns | 1.0x |
| `download_redirect_refusal` | 16 | 232 ns | 356 ns | 1.5x slower |
| `expected_download_length` | 179 | 242 ns | 267 ns | 1.1x slower |
| `download_size_refusal` | 91 | 237 ns | 255 ns | 1.1x slower |
| `remove_symlink_refusal` | 14 | 45 ns | 63 ns | 1.4x slower |
| `remove_guard_chain` | 214 | 217 ns | 213 ns | 1.0x |
| `capability_report` | 217 | 89 ns | 193 ns | 2.2x slower |
| `parse_remote_catalog` | 354 | 2.1 µs | 6.7 µs | 3.2x slower |
| `remote_index_host_refusal` | 14 | 245 ns | 380 ns | 1.5x slower |
| `remote_index_length_refusal` | 14 | 261 ns | 297 ns | 1.1x slower |
| `remote_index_size_refusal` | 13 | 225 ns | 249 ns | 1.1x slower |
| `argos_pair_refusal` | 94 | 62 ns | 125 ns | 2.0x slower |
| `argos_lookup_refusal` | 14 | 44 ns | 58 ns | 1.3x slower |
| `argos_pair_label` | 89 | 247 ns | 256 ns | 1.0x slower |
| `argos_available_entries` | 82 | 316 ns | 389 ns | 1.2x slower |
| `argos_installed_entries` | 86 | 313 ns | 391 ns | 1.3x slower |
| `argos_single_package_refusal` | 28 | 50 ns | 80 ns | 1.6x slower |
| `argos_home_refusal` | 92 | 1.1 µs | 1.5 µs | 1.4x slower |
| `argos_remove_guard_chain` | 214 | 209 ns | 263 ns | 1.3x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `installed_models` | `model_market.py:262` | calls its parameter 'installed': a callable |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
