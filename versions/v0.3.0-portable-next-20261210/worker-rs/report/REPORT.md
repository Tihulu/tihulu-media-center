## `worker-rs` in Rust

![worker-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `worker.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 3628 / 3628 |
| Speedup, call included | 2.2x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 3628 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `bounded_ms` | 50 | 77 ns | 132 ns | 1.7x slower |
| `decimal_str` | 30 | 79 ns | 143 ns | 1.8x slower |
| `u64_str` | 46 | 130 ns | 135 ns | 1.0x slower |
| `u32_str` | 27 | 105 ns | 147 ns | 1.4x slower |
| `position_str` | 30 | 118 ns | 144 ns | 1.2x slower |
| `valid_source` | 32 | 91 ns | 147 ns | 1.6x slower |
| `parse_identity_argument` | 45 | 369 ns | 233 ns | 1.6x |
| `validate_media_file` | 247 | 671 ns | 1.1 µs | 1.6x slower |
| `validate_executable` | 228 | 675 ns | 1.1 µs | 1.6x slower |
| `validate_model_dir` | 227 | 672 ns | 1.1 µs | 1.6x slower |
| `validate_device` | 225 | 45 ns | 133 ns | 3.0x slower |
| `validate_backend` | 219 | 43 ns | 133 ns | 3.1x slower |
| `validate_whisper_cli` | 220 | 683 ns | 1.1 µs | 1.6x slower |
| `validate_model_file` | 221 | 701 ns | 1.1 µs | 1.5x slower |
| `whisper_entry` | 47 | 500 ns | 1.3 µs | 2.5x slower |
| `is_non_speech_marker` | 250 | 63 ns | 110 ns | 1.7x slower |
| `whisper_word` | 28 | 502 ns | 1.4 µs | 2.8x slower |
| `whisper_words` | 28 | 14.5 µs | 73.2 µs | 5.1x slower |
| `resolve_decoder` | 223 | 1.1 µs | 2.1 µs | 2.0x slower |
| `error_response` | 302 | 344 ns | 1.6 µs | 4.7x slower |
| `bounded_text` | 268 | 164 ns | 197 ns | 1.2x slower |
| `cue_response` | 393 | 2.2 µs | 394.8 µs | 184x slower |
| `startup_error` | 242 | 1.8 µs | 2.9 µs | 1.5x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `elapsed_ms` | `worker.py:146` | reads time.monotonic(), which record --pin-clock does not pin, so its recorded value cannot be reproduced |
| `latency_fields` | `worker.py:177` | publishes the clock-read total_ms, so a measured response cannot be reproduced |
| `with_latency` | `worker.py:193` | attaches the clock-read latency fields, so a measured response cannot be reproduced |
| `load_backend` | `worker.py:880` | builds a live Faster-Whisper model object that cannot cross the bridge |
| `validate_segment_shape` | `worker.py:1003` | returns nothing: the recording only compares return values, so a port that does nothing would pass |
| `main` | `worker.py:1462` | a command-line entry point: it stays in Python, and 'app front-door' takes the command line over when the whole app moves |
| `WorkerError` | `worker.py:207` | class: inherits from Exception, public attribute 'code' |
| `WorkerStop` | `worker.py:215` | class: inherits from Exception |
| `ChildCancelled` | `worker.py:219` | class: inherits from Exception |
| `DecoderError` | `worker.py:252` | class: inherits from WorkerError |
| `BackendError` | `worker.py:256` | class: inherits from WorkerError |
| `AudioWindowExceeded` | `worker.py:260` | class: inherits from BackendError |
| `BackendUnavailable` | `worker.py:264` | class: inherits from BackendError |
| `FfmpegDecoder` | `worker.py:481` | class: public attribute 'exit_wait_s', public attribute 'ffmpeg', public attribute 'media', public attribute 'output_limit', public attribute 'stop', public attribute 'timeout_s' |
| `FasterWhisperBackend` | `worker.py:629` | class: async or generator method 'transcribe' |
| `StubBackend` | `worker.py:655` | class: public attribute 'calls' |
| `WhisperCppBackend` | `worker.py:692` | class: async or generator method 'transcribe', public attribute 'cli', public attribute 'exit_wait_s', public attribute 'model', public attribute 'output_limit', public attribute 'stop', public attribute 'timeout_s', public attribute 'word_times' |
| `Worker` | `worker.py:1098` | class: public attribute 'backend', public attribute 'decoder', public attribute 'latency', public attribute 'word_times' |
| `FullFileSession` | `worker.py:1271` | class: '@property' method 'language', public attribute 'backend', public attribute 'chunk_ms', public attribute 'decoder', public attribute 'identity', public attribute 'latency', public attribute 'max_chunks', public attribute 'source', public attribute 'stop', public attribute 'word_times' |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
