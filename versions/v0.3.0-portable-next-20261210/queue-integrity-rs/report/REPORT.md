## `queue-integrity-rs` in Rust

![queue-integrity-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `queue_integrity.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 499 / 499 |
| Speedup, call included | 24x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 499 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `accepted_whisper_segments` | 439 | 344 ns | 3.9 µs | 11x slower |
| `strip_test_page_artifact` | 60 | 164 ns | 8.4 µs | 51x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `CaptionPacketGuard` | `queue_integrity.py:75` | class: public attribute 'cc', public attribute 'last_payload' |
| `TransportContinuityMeter` | `queue_integrity.py:142` | class: public attribute 'continuity_gaps', public attribute 'discontinuity_signals', public attribute 'duplicated_payload_packets', public attribute 'invalid_packets', public attribute 'last_payload_cc', public attribute 'packets' |
| `CaptionQueueIntegrity` | `queue_integrity.py:330` | class: public attribute 'guard', public attribute 'meter', public attribute 'overflow_events', public attribute 'refused_datagrams' |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
