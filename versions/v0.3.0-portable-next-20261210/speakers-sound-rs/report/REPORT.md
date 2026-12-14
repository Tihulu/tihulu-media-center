## `speakers-sound-rs` in Rust

![speakers-sound-rs report card](card.svg)

| | |
| --- | --- |
| Unit | `speakers_sound.py` (Python) |
| Comparison | exact |
| Recorded cases matched | 1643 / 1643 |
| Speedup, call included | 1.2x slower (geometric mean) |
| Fallback to the original | 0.0% (0 of 1643 recorded cases) |
| Switched on | off |
| End state | not chosen |

| Function | Cases | Original per call | Rust per call | Speedup |
| --- | ---: | ---: | ---: | ---: |
| `decode_mono_wave` | 17 | 147 ns | 113 ns | 1.3x |
| `rms` | 26 | 501.3 µs | 202.0 µs | 2.5x |
| `vad_ok` | 23 | 379.6 µs | 229.8 µs | 1.7x |
| `scan_voice_windows` | 106 | 225.3 µs | 294.0 µs | 1.3x slower |
| `cluster_windows` | 230 | 252 ns | 591 ns | 2.3x slower |
| `speaker_pcm_ok` | 16 | 64 ns | 55 ns | 1.2x |
| `speaker_pcm_gate` | 15 | 189 ns | 249 ns | 1.3x slower |
| `separation_pcm_gate` | 14 | 166 ns | 271 ns | 1.6x slower |
| `acoustic_pcm_gate` | 15 | 175 ns | 251 ns | 1.4x slower |
| `speaker_provider` | 13 | 172 ns | 389 ns | 2.3x slower |
| `classify_event_scores` | 80 | 1.5 µs | 3.4 µs | 2.3x slower |
| `voice_prediction` | 326 | 304 ns | 263 ns | 1.2x |
| `sound_prefix` | 355 | 343 ns | 714 ns | 2.1x slower |
| `decorate_caption` | 247 | 207 ns | 316 ns | 1.5x slower |
| `decorate_result` | 104 | 559 ns | 726 ns | 1.3x slower |
| `accept_two_transcripts` | 56 | 32.0 µs | 32.7 µs | 1.0x slower |

### Kept in Python

| Export | Where | Reason |
| --- | --- | --- |
| `acoustic_model_dir` | `speakers_sound.py:435` | reads the environment ('Path.home'): the recording would hold this machine's value |
| `diarize_with_pyannote` | `speakers_sound.py:459` | returns nothing: the recording only compares return values, so a port that does nothing would pass |
| `diarize_clip` | `speakers_sound.py:471` | returns nothing: the recording only compares return values, so a port that does nothing would pass |
| `detect_sound_events` | `speakers_sound.py:482` | returns nothing: the recording only compares return values, so a port that does nothing would pass |
| `detect_voice_type` | `speakers_sound.py:493` | returns nothing: the recording only compares return values, so a port that does nothing would pass |
| `separate_tracks` | `speakers_sound.py:499` | returns nothing: the recording only compares return values, so a port that does nothing would pass |
| `VoiceClusters` | `speakers_sound.py:314` | class: public attribute 'centroids', public attribute 'channel', public attribute 'counts', public attribute 'maximum', public attribute 'threshold' |
| `SpeakerSoundSurface` | `speakers_sound.py:688` | class: public attribute 'channel', public attribute 'overlap_separation', public attribute 'provider', public attribute 'show_sound_events', public attribute 'show_voice_types', public attribute 'speaker_enabled' |

Measured with `rust-anything report` on AMD Ryzen 7 9800X3D 8-Core Processor, 16 cores, Linux: `diff` replays every recorded case, `bench` times them on both sides as callers call them. Reproduce: `rust-anything diff` and `rust-anything bench` in the crate folder.
