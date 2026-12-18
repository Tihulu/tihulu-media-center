## `lyrics-sync-rs` in Rust

![lyrics-sync-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `lyrics_sync.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 1658 / 1658 |
| Speedup, call included | 5.3x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 1658 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `parse_lrc` | 449 | 2.1 µs | 4.6 µs | 2.2x slower |
| `cue_at` | 190 | 216 ns | 436 ns | 2.0x slower |
| `aligned_karaoke_word_anchors` | 434 | 1.5 µs | 30.7 µs | 20x slower |
| `metadata_key` | 42 | 1.2 µs | 17.4 µs | 14x slower |
| `matches_record` | 216 | 804 ns | 14.6 µs | 18x slower |
| `clean_plain` | 18 | 200 ns | 428 ns | 2.1x slower |
| `lyric_tokens` | 81 | 1.8 µs | 15.3 µs | 8.5x slower |
| `srt_timestamp` | 20 | 460 ns | 2.4 µs | 5.2x slower |
| `srt_cue_blocks` | 208 | 320 ns | 509 ns | 1.6x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `LrcCue` | `lyrics_sync.py:194` | class: public attribute 'end', public attribute 'language', public attribute 'provenance', public attribute 'start', public attribute 'text', special method '__eq__', special method '__hash__', special method '__repr__' |
| `LiveLyricMatcher` | `lyrics_sync.py:466` | class: public attribute 'last_match_at_chunk', public attribute 'last_match_index', public attribute 'last_match_text', public attribute 'lines', public attribute 'mode', public attribute 'position', public attribute 'previous_text', public attribute 'seen_chunks', public attribute 'threshold', public attribute 'unmatched_chunks' |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
