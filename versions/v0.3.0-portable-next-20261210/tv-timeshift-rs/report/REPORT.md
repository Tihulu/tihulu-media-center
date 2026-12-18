## `tv-timeshift-rs` in Rust

![tv-timeshift-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `tv_timeshift.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 722 / 722 |
| Speedup, call included | 3.1x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 722 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `effective_cue_config` | 289 | 912 ns | 4.9 µs | 5.4x slower |
| `timeshift_write_fifo_reset` | 2 | 104 ns | 605 ns | 5.8x slower |
| `capped_tooltip` | 218 | 322 ns | 405 ns | 1.3x slower |
| `capped_status_suffix` | 213 | 253 ns | 584 ns | 2.3x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `CaptionConfig` | `tv_timeshift.py:122` | class: decorated with '@dataclass', public class attribute 'audio_language', public class attribute 'audio_pid', public class attribute 'automatic_sync', public class attribute 'background_color', public class attribute 'break_speaker_lines', public class attribute 'font_px', public class attribute 'live_priority', public class attribute 'mode', public class attribute 'music_transcription', public class attribute 'offset_ms', public class attribute 'on_video', public class attribute 'opacity', public class attribute 'page', public class attribute 'playback_delay_ms', public class attribute 'position', public class attribute 'readable_pacing', public class attribute 'render_mode', public class attribute 'revision', public class attribute 'separate_overlapping_voices', public class attribute 'show_original', public class attribute 'show_sound_events', public class attribute 'show_speaker_numbers', public class attribute 'show_translation', public class attribute 'show_voice_types', public class attribute 'source', public class attribute 'speaker_aliases', public class attribute 'speaker_enabled', public class attribute 'speaker_provider', public class attribute 'speech_priority', public class attribute 'spoken_auto', public class attribute 'target_languages', public class attribute 'target', public class attribute 'teletext_language', public class attribute 'teletext_pid', public class attribute 'text_color', public class attribute 'text_opacity' |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
