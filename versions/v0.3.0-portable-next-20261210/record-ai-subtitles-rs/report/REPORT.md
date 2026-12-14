## `record-ai-subtitles-rs` in Rust

![record-ai-subtitles-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `record_ai_subtitles.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 908 / 908 |
| Speedup, call included | 2.0x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 908 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `effective_max_seconds` | 24 | 163 ns | 228 ns | 1.4x slower |
| `within_time_budget` | 25 | 152 ns | 232 ns | 1.5x slower |
| `time_limit_reached` | 24 | 157 ns | 232 ns | 1.5x slower |
| `window_duration` | 23 | 165 ns | 231 ns | 1.4x slower |
| `window_accepted` | 23 | 162 ns | 233 ns | 1.4x slower |
| `segment_end` | 25 | 144 ns | 258 ns | 1.8x slower |
| `seconds_processed` | 22 | 164 ns | 240 ns | 1.5x slower |
| `decode_audio_command` | 42 | 203 ns | 775 ns | 3.8x slower |
| `language_validated` | 24 | 43 ns | 108 ns | 2.5x slower |
| `target_language_validated` | 25 | 45 ns | 104 ns | 2.3x slower |
| `medium_allowed` | 23 | 57 ns | 111 ns | 1.9x slower |
| `filename_allowed` | 24 | 53 ns | 90 ns | 1.7x slower |
| `input_size_allowed` | 23 | 172 ns | 224 ns | 1.3x slower |
| `recording_usable` | 26 | 48 ns | 106 ns | 2.2x slower |
| `start_gate` | 26 | 466 ns | 1.1 µs | 2.4x slower |
| `transcript_accepted` | 24 | 56 ns | 92 ns | 1.6x slower |
| `translation_target` | 24 | 45 ns | 113 ns | 2.5x slower |
| `saved_recording_source_id` | 21 | 163 ns | 250 ns | 1.5x slower |
| `translation_error_note` | 22 | 90 ns | 237 ns | 2.6x slower |
| `final_job_status` | 31 | 71 ns | 343 ns | 4.8x slower |
| `initial_state` | 1 | 236 ns | 1.3 µs | 5.7x slower |
| `running_state` | 102 | 166 ns | 1.8 µs | 11x slower |
| `caption_session_allowed` | 24 | 140 ns | 97 ns | 1.4x |
| `caption_medium_allowed` | 22 | 53 ns | 120 ns | 2.3x slower |
| `caption_language_allowed` | 29 | 52 ns | 123 ns | 2.4x slower |
| `caption_timing_allowed` | 27 | 82 ns | 106 ns | 1.3x slower |
| `caption_guard` | 16 | 635 ns | 479 ns | 1.3x |
| `later_translation_refusal` | 24 | 45 ns | 108 ns | 2.4x slower |
| `translation_engine_label` | 28 | 213 ns | 292 ns | 1.4x slower |
| `export_format_allowed` | 23 | 49 ns | 114 ns | 2.3x slower |
| `subtitle_clock` | 27 | 409 ns | 504 ns | 1.2x slower |
| `cue_separator` | 22 | 49 ns | 115 ns | 2.3x slower |
| `subtitle_content` | 12 | 169 ns | 1.0 µs | 6.0x slower |
| `subtitle_line_text` | 22 | 491 ns | 243 ns | 2.0x |
| `subtitle_export` | 28 | 1.0 µs | 2.0 µs | 2.0x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `lookup_recording` | `record_ai_subtitles.py:460` | calls its parameter 'radio_recording': a callable |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
