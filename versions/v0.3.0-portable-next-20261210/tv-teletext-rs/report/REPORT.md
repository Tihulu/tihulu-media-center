## `tv-teletext-rs` in Rust

![tv-teletext-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `tv_teletext.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 1333 / 1333 |
| Speedup, call included | 3.7x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 1333 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `language_code` | 61 | 241 ns | 3.9 µs | 16x slower |
| `speech_tokens` | 322 | 2.6 µs | 17.6 µs | 6.7x slower |
| `spoken_language_code` | 32 | 229 ns | 4.8 µs | 21x slower |
| `compare_text` | 594 | 1.2 µs | 17.6 µs | 14x slower |
| `mpeg_crc32` | 188 | 16.9 µs | 456 ns | 37x |
| `teletext_page_allowed` | 26 | 65 ns | 165 ns | 2.6x slower |
| `teletext_stream_index` | 110 | 256 ns | 964 ns | 3.8x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `TeletextAudit` | `tv_teletext.py:373` | class: public attribute 'maximum', public attribute 'probe_interval', public attribute 'required_conflicts', public attribute 'required_recoveries' |
| `TeletextTrack` | `tv_teletext.py:554` | class: '@property' method 'display', '@property' method 'language_hint', decorated with '@dataclass', public class attribute 'hearing_impaired', public class attribute 'language', public class attribute 'page', public class attribute 'pid' |
| `BroadcastAudioTrack` | `tv_teletext.py:578` | class: decorated with '@dataclass', public class attribute 'language', public class attribute 'pid', public class attribute 'visual_impaired' |
| `TeletextSubtitleDiscovery` | `tv_teletext.py:616` | class: public attribute 'audio_tracks', public attribute 'pmt_pid', public attribute 'service_id', public attribute 'tracks' |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
