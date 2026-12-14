## `remote-gpu-rs` in Rust

![remote-gpu-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `remote_gpu.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 2006 / 2006 |
| Speedup, call included | 3.7x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 2006 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `validate_endpoint` | 220 | 1.7 µs | 812 ns | 2.1x |
| `request_route` | 105 | 269 ns | 459 ns | 1.7x slower |
| `request_headers` | 13 | 209 ns | 503 ns | 2.4x slower |
| `request_body` | 15 | 987 ns | 1.8 µs | 1.8x slower |
| `request_plan` | 210 | 311 ns | 585 ns | 1.9x slower |
| `transport_statements` | 2 | 83 ns | 236 ns | 2.8x slower |
| `classify_response` | 181 | 334 ns | 2.1 µs | 6.3x slower |
| `health_report` | 14 | 212 ns | 507 ns | 2.4x slower |
| `validate_pcm` | 18 | 172 ns | 4.2 ms | 24556x slower |
| `validate_source_language` | 14 | 161 ns | 372 ns | 2.3x slower |
| `transcribe_payload` | 91 | 221 ns | 485 ns | 2.2x slower |
| `parse_transcription` | 98 | 708 ns | 6.1 µs | 8.6x slower |
| `validate_token` | 18 | 265 ns | 417 ns | 1.6x slower |
| `require_private_token_file` | 230 | 363 ns | 994 ns | 2.7x slower |
| `token_presence` | 2 | 108 ns | 380 ns | 3.5x slower |
| `authorize` | 93 | 231 ns | 481 ns | 2.1x slower |
| `worker_error_payload` | 16 | 262 ns | 997 ns | 3.8x slower |
| `worker_request_status` | 265 | 542 ns | 1.8 µs | 3.2x slower |
| `worker_health_payload` | 13 | 71 ns | 452 ns | 6.4x slower |
| `worker_result_payload` | 14 | 264 ns | 758 ns | 2.9x slower |
| `worker_defaults` | 2 | 96 ns | 272 ns | 2.8x slower |
| `validate_worker_port` | 29 | 153 ns | 221 ns | 1.4x slower |
| `require_worker_tls_files` | 88 | 203 ns | 478 ns | 2.4x slower |
| `require_worker_token` | 14 | 90 ns | 333 ns | 3.7x slower |
| `requested_backend_choice` | 225 | 637 ns | 679 ns | 1.1x slower |
| `validate_remote_settings` | 16 | 230 ns | 1.3 µs | 5.4x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `test_connection` | `remote_gpu.py:304` | returns nothing: the recording only compares return values, so a port that does nothing would pass |
| `transcribe` | `remote_gpu.py:389` | returns nothing: the recording only compares return values, so a port that does nothing would pass |
| `save_token` | `remote_gpu.py:454` | returns nothing: the recording only compares return values, so a port that does nothing would pass |
| `read_token` | `remote_gpu.py:467` | returns nothing: the recording only compares return values, so a port that does nothing would pass |
| `delete_token` | `remote_gpu.py:479` | returns nothing: the recording only compares return values, so a port that does nothing would pass |
| `WorkerSlots` | `remote_gpu.py:495` | class: '@property' method 'taken' |
| `RemoteAsrRequest` | `remote_gpu.py:726` | class: public attribute 'endpoint', public attribute 'language', public attribute 'settings' |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
