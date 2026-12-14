## `translation-market-rs` in Rust

![translation-market-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `translation_market.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 2277 / 2277 |
| Speedup, call included | 1.9x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 2277 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `language_code` | 383 | 317 ns | 337 ns | 1.1x slower |
| `translation_language` | 19 | 245 ns | 199 ns | 1.2x |
| `nllb_code` | 93 | 322 ns | 259 ns | 1.2x |
| `nllb_token_id` | 156 | 493 ns | 542 ns | 1.1x slower |
| `installed_state` | 217 | 51 ns | 341 ns | 6.7x slower |
| `model_status` | 91 | 113 ns | 1.1 µs | 9.5x slower |
| `bounded_prefix` | 92 | 185 ns | 247 ns | 1.3x slower |
| `bounded_suffix` | 91 | 195 ns | 231 ns | 1.2x slower |
| `install_root_refusal` | 27 | 48 ns | 88 ns | 1.8x slower |
| `install_storage_refusal` | 92 | 48 ns | 271 ns | 5.7x slower |
| `install_nested_refusal` | 14 | 44 ns | 206 ns | 4.7x slower |
| `install_symlink_refusal` | 14 | 45 ns | 211 ns | 4.7x slower |
| `install_refusal` | 227 | 265 ns | 1.1 µs | 4.1x slower |
| `dependency_refusal` | 13 | 265 ns | 299 ns | 1.1x slower |
| `download_refusal` | 13 | 258 ns | 301 ns | 1.2x slower |
| `install_files_refusal` | 14 | 52 ns | 224 ns | 4.3x slower |
| `install_selftest_refusal` | 15 | 229 ns | 412 ns | 1.8x slower |
| `install_success` | 14 | 216 ns | 340 ns | 1.6x slower |
| `selftest_preflight_refusal` | 92 | 48 ns | 264 ns | 5.5x slower |
| `selftest_failure_reason` | 177 | 300 ns | 418 ns | 1.4x slower |
| `selftest_failure` | 89 | 402 ns | 514 ns | 1.3x slower |
| `selftest_outcome` | 20 | 80 ns | 179 ns | 2.2x slower |
| `selftest_exception_reason` | 13 | 184 ns | 233 ns | 1.3x slower |
| `download_missing_file` | 16 | 127 ns | 159 ns | 1.3x slower |
| `checkpoint_size_refusal` | 14 | 206 ns | 240 ns | 1.2x slower |
| `missing_model_file_refusal` | 13 | 211 ns | 246 ns | 1.2x slower |
| `missing_shared_embedding_refusal` | 2 | 75 ns | 99 ns | 1.3x slower |
| `shared_embedding_key` | 15 | 172 ns | 245 ns | 1.4x slower |
| `shared_embedding_shape_refusal` | 16 | 108 ns | 135 ns | 1.3x slower |
| `ready_marker_text` | 2 | 93 ns | 124 ns | 1.3x slower |
| `remove_refusal` | 221 | 55 ns | 458 ns | 8.3x slower |
| `remove_success` | 2 | 73 ns | 91 ns | 1.2x slower |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
