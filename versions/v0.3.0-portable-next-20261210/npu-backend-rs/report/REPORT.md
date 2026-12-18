## `npu-backend-rs` in Rust

![npu-backend-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `npu_backend.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 1874 / 1874 |
| Speedup, call included | 2.0x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 1874 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `parse_architecture` | 424 | 230 ns | 164 ns | 1.4x |
| `readiness` | 235 | 378 ns | 902 ns | 2.4x slower |
| `environment` | 19 | 949 ns | 459 ns | 2.1x |
| `validate_language` | 22 | 435 ns | 364 ns | 1.2x |
| `choose_backend` | 435 | 256 ns | 3.0 µs | 12x slower |
| `hardware_issue` | 242 | 171 ns | 849 ns | 5.0x slower |
| `profile_backend` | 46 | 214 ns | 536 ns | 2.5x slower |
| `npu_engine_name` | 17 | 74 ns | 216 ns | 2.9x slower |
| `npu_device_summary` | 206 | 424 ns | 1.7 µs | 4.0x slower |
| `requested_backend_choice` | 228 | 634 ns | 660 ns | 1.0x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `NpuAsrRequest` | `npu_backend.py:389` | class: public attribute 'language', public attribute 'model', public attribute 'npu_notice', public attribute 'profile', public attribute 'requested_backend', public attribute 'selected', public attribute 'settings' |
| `NpuBackendPlan` | `npu_backend.py:512` | class: public attribute 'issue', public attribute 'readiness', public attribute 'settings' |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
