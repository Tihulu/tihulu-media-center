#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``asr.speakers.sound`` candidate surface.

Synthetic input ONLY: no audio file, no model weights, no download, no RF
hardware, no tuner, no socket, no Qt, no subprocess, no installation and no
owner data is read, started or required. Embeddings, windows, events, scores,
transcripts and PCM byte lengths are plain in-process values.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the bounded voice clustering and turn shaping,
   the frozen PCM gates and refusals, the tap decode and window scan, the
   measured-score classifiers, the display-only sound decoration, the
   two-source acceptance rule and the composition order.
2. **Parity tests** — the SAME synthetic input is fed to the SHIPPED candidate
   (``portable/analysis/speakers_sound.py``) and to the FROZEN baseline blobs
   (``7821769…``, read read-only through a bounded ``git cat-file`` and
   imported from test-owned temp files): ``free_speakers.VoiceClusters`` /
   ``cluster_windows``, ``sound_event_captions.sound_prefix`` /
   ``decorate_caption`` / ``decorate_result``, ``audio_classifiers
   .classify_event_scores`` / ``voice_prediction`` and
   ``overlap_separation.accept_two_transcripts`` must agree exactly, and every
   refusal message the candidate transcribes is quoted verbatim from its
   frozen blob.
3. **Honesty tests** — nothing is invented: an empty clip yields no event, an
   unknown voice is never coerced into a centroid, a silent or rejected result
   never triggers diarization, a perceived voice category is never turned
   into a demographic fact, the original ASR text is never rewritten, and the
   candidate module imports the standard library only with no runtime
   dependency on the protected snapshot.

The frozen blobs are the parity reference, never a runtime dependency of the
candidate: the candidate module imports the standard library only.
"""
from __future__ import annotations

import ast
import importlib.util
import random
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_speakers_sound.py, so the worktree root
# is exactly one directory above this one. It is VERIFIED against git below:
# the frozen blobs must come from THIS worktree's object store, never from a
# parent repository a wrong path could silently resolve to.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import speakers_sound as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_BLOBS = {
    "free_speakers": "source/installed-package/tv_center/free_speakers.py",
    "sound_event_captions":
        "source/installed-package/tv_center/sound_event_captions.py",
    "audio_classifiers": "source/installed-package/tv_center/audio_classifiers.py",
    "overlap_separation":
        "source/installed-package/tv_center/overlap_separation.py",
    "speaker_market": "source/installed-package/tv_center/speaker_market.py",
    "captions": "source/installed-package/tv_center/captions.py",
}
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Verbatim lines of the frozen anchors, quoted so a silent drift of the
# candidate cannot hide behind the parity comparison. Every line below must
# appear byte-for-byte in its frozen blob.
FROZEN_LINES = {
    "free_speakers": (
        # the frozen PCM gate and worker refusal (free_speakers.py)
        'raise ValueError("Invalid mono PCM broadcast audio")',
        '"No token-free speaker model installed. Open Model Market → "',
        '"Speaker separation → Install public Resemblyzer.")',
        # the frozen window scan inside _serve (free_speakers.py)
        "if float(np.sqrt(np.mean(segment**2))) < .016:",
        "if len(segment)<int(.8*sampling_rate):",
        "win=int(window_seconds*sampling_rate)",
        "step=int(step_seconds*sampling_rate)",
        "for start in range(0,max(1,len(wave)-win+1),step):",
        "if len(windows)>=18:",
        'channel=str(item.get("channel") or "")[:80]',
        "if not 32000 <= len(pcm) <= MAX_AUDIO_BYTES or len(pcm)%2:",
        # the frozen centroid contracts (free_speakers.py VoiceClusters)
        "def __init__(self, threshold=0.76, maximum=4):",
        "if len(vec) != 256 or not all(isfinite(v) for v in vec):",
        "if magnitude < 1e-6:",
        "averaged = [u*min(count,8)+v",
        "return None   # unknown voice; never coerce into wrong identity",
        # the frozen turn shaping (free_speakers.py cluster_windows)
        "for start,end,vector in windows[:18]:",
        "first = max(0.0,middle-0.4)",
        "last = min(max_seconds,middle+0.4)",
        "first-result[-1][\"end\"] <= 0.15):",
        "return result[:30]",
        '"note":"Approximate unsupervised labels; no demographic inference"',
    ),
    "sound_event_captions": (
        "def sound_prefix(events, language: str = \"en\") -> str:",
        "for row in events[:5]:",
        "not .80 <= confidence <= 1.0 or",
        'row.get("source") != "AST AudioSet" or kind in names):',
        "if len(names) == 2:",
        "return prefix + (\"\\n\" + text if text else \"\")",
        'raise ValueError("Expected caption result object")',
        'output["sound_event_only"]=not bool(str(result.get("original") or "").strip())',
        'output["sound_labels_source"]="AST AudioSet · approximate clip"',
    ),
    "audio_classifiers": (
        "for item in pairs[:60]:",
        "if kind and score>=0.80:",
        "sorted(outputs.items(),key=lambda item:-item[1])[:2]]",
        'if (score < (0.95 if kind=="child" else 0.88) or',
        "score-ranked[1] < 0.25):",
        "not 0<=age_score<=1 or age_score>=0.18)):",
        'raise ValueError("Expected 32kHz mono s16le audio")',
        'raise RuntimeError("Optional "+kind+" model not installed")',
    ),
    "overlap_separation": (
        "and 0<=w[\"start\"]<=w[\"end\"]<=60]",
        "float(valid[-1][\"end\"])-float(valid[0][\"start\"])<0.18 or",
        "text[:900].strip(),",
        '"words":valid[:180],',
        "norm(cleaned[1][\"original\"])).ratio()>0.68:",
        "return None  # too little evidence: two standalone ASR tokens",
        "if min(a_end,b_end)-max(a_start,b_start)<0.2:",
        'raise ValueError("Expected bounded s16le mono 32-kHz PCM")',
        'raise RuntimeError("SepFormer model absent: install it explicitly")',
    ),
    "speaker_market": (
        'raise RuntimeError("Opt-in pyannote Community-1 not installed in Model Market")',
    ),
    "captions": (
        'raise ValueError("Unknown offline speaker provider")',
        '"Voice clusters are provisional; no reliable age/gender "',
        '"identification or persistent real-person identity.")',
        'diagnostics["speaker_error"] = str(exc)[:180]',
        '"Experimental 2-voice separation unavailable; kept "',
        '"original mixed audio: "+str(exc)[:130])',
        '"Separation produced no TWO distinct, source-timed "',
        '"transcripts; kept original mixed audio")',
        '"Two independent Whisper tracks; provisional A/B "',
    ),
}


def _git_toplevel(cwd: Path):
    """The verified git toplevel of `cwd`, or None when git cannot answer."""
    try:
        probe = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                               cwd=str(cwd), stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or not probe.stdout:
        return None
    try:
        return Path(probe.stdout.decode("utf-8", "replace").strip())
    except ValueError:
        return None


GIT_ROOT = _git_toplevel(HERE)
ROOT_VERIFIED = GIT_ROOT is not None and GIT_ROOT == WORKTREE


def _frozen_source(path: str):
    """Bounded, read-only frozen-blob read (blob only, never a tree)."""
    try:
        probe = subprocess.run(
            ["git", "cat-file", "blob", f"{FROZEN_REF}:{path}"],
            cwd=str(WORKTREE), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or probe.stdout is None:
        return None
    if len(probe.stdout) > BLOB_MAX_BYTES:
        return None
    return probe.stdout


def _load_frozen(name: str, blob: bytes):
    """Import one frozen single-file module from a test-owned temp file."""
    with tempfile.TemporaryDirectory(prefix="tihulu-frozen-") as temp:
        path = Path(temp) / f"{name}.py"
        path.write_bytes(blob)
        spec = importlib.util.spec_from_file_location(f"_frozen_{name}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


def _load_frozen_baseline():
    """Load the frozen blobs from the VERIFIED worktree only."""
    if not ROOT_VERIFIED:
        return None
    # `captions.py` is the frozen CALLER of the optional speaker path: it
    # imports the Text Center runtime, which is not a portable surface and is
    # NOT installed here. Its verbatim quotes are still asserted below, but
    # the module itself is never imported.
    loadable = {name: path for name, path in FROZEN_BLOBS.items()
                if name != "captions"}
    try:
        modules = {name: _load_frozen(name, _frozen_source(path))
                   for name, path in loadable.items()}
    except (OSError, ValueError, ImportError, SyntaxError):
        return None
    if any(module is None for module in modules.values()):
        return None
    try:
        texts = {name: _frozen_source(path).decode("utf-8", "replace")
                 for name, path in FROZEN_BLOBS.items()}
    except (OSError, ValueError):
        return None
    if any(text is None for text in texts.values()):
        return None
    return {"modules": modules, "texts": texts}


FROZEN = _load_frozen_baseline()
FROZEN_READY = FROZEN is not None


def skip_unless_frozen(func):
    """Mark a parity test as skipped when the frozen blobs are unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blobs unreadable from this worktree"
                               )(func)


# ---------------------------------------------------------------------------
# Synthetic helpers (plain in-process values, no audio and no model).
# ---------------------------------------------------------------------------
def embedding(seed, dims=candidate.EMBEDDING_DIMS):
    """One deterministic synthetic 256-D embedding."""
    rng = random.Random(seed)
    return [rng.uniform(-1.0, 1.0) for _ in range(dims)]


def near(vector, seed, delta=0.05):
    """A synthetic embedding close to `vector` (above the frozen threshold)."""
    rng = random.Random(seed)
    return [value + rng.uniform(-delta, delta)
            for value in vector] or list(vector)


def unit(dims, index):
    """A deterministic orthonormal basis vector of the frozen width."""
    return [1.0 if position == index else 0.0
            for position in range(dims)]


def pcm(length):
    """A synthetic mono s16le payload of exactly `length` BYTES."""
    return bytes((index * 7) % 251 for index in range(length))


def tone(length, amplitude=0.5, cycles=4):
    """A synthetic 16-kHz waveform louder than the frozen RMS floor."""
    return [amplitude * (((index * cycles) % length) / max(1, length / 2) - 1)
            for index in range(length)]


def window(start, length, seed, rate=candidate.EMBEDDING_RATE):
    """One synthetic (start, end, embedding) triple in the frozen shape."""
    return (start / rate, (start + length) / rate, embedding(seed))


def words(specs):
    """One synthetic word-timing list from (text, start, end) triples."""
    return [{"text": text, "start": start, "end": end}
            for text, start, end in specs]


def two_voices():
    """Two synthetic, distinct, actually overlapping ASR transcripts."""
    return (
        {"text": "Birinci kanalda hava durumu tahmini verildi",
         "language": "tr",
         "words": words((
             ("Birinci", 1.0, 1.4), ("kanalda", 1.4, 1.9),
             ("hava", 1.9, 2.3), ("durumu", 2.3, 2.8),
             ("tahmini", 2.8, 3.2), ("verildi", 3.2, 3.6)))},
        {"text": "Spor haberlerinde transfer son dakika gelismeleri",
         "language": "tr",
         "words": words((
             ("Spor", 2.2, 2.6), ("haberlerinde", 2.6, 3.1),
             ("transfer", 3.1, 3.5), ("son", 3.5, 3.8),
             ("dakika", 3.8, 4.2), ("gelismeleri", 4.2, 4.6)))},
    )


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class VoiceClustersContractTests(unittest.TestCase):
    """The frozen bounded-centroid contract on synthetic embeddings."""

    def test_a_silent_embedding_is_not_a_voice(self):
        tracker = candidate.VoiceClusters()
        self.assertIsNone(tracker.assign([0.0] * candidate.EMBEDDING_DIMS))
        self.assertEqual(tracker.centroids, [])

    def test_a_wrong_width_or_non_finite_embedding_is_refused(self):
        tracker = candidate.VoiceClusters()
        self.assertIsNone(tracker.assign([1.0] * 128))
        self.assertIsNone(tracker.assign([float("nan")] * candidate.EMBEDDING_DIMS))
        self.assertIsNone(tracker.assign(["x"] * candidate.EMBEDDING_DIMS))
        self.assertEqual(tracker.centroids, [])

    def test_the_first_embedding_becomes_the_first_centroid(self):
        tracker = candidate.VoiceClusters()
        vector = unit(candidate.EMBEDDING_DIMS, 0)
        self.assertEqual(tracker.assign(vector, "channel"), 0)
        self.assertEqual(tracker.counts, [1])
        self.assertEqual(tracker.centroids[0], tuple(vector))

    def test_a_close_embedding_updates_the_same_centroid(self):
        tracker = candidate.VoiceClusters()
        first = unit(candidate.EMBEDDING_DIMS, 3)
        tracker.assign(first, "channel")
        tracker.assign(near(first, 99), "channel")
        self.assertEqual(tracker.counts, [2])
        self.assertEqual(len(tracker.centroids), 1)

    def test_a_distinct_embedding_opens_a_new_centroid(self):
        tracker = candidate.VoiceClusters()
        tracker.assign(unit(candidate.EMBEDDING_DIMS, 0), "channel")
        self.assertEqual(tracker.assign(unit(candidate.EMBEDDING_DIMS, 5),
                                        "channel"), 1)
        self.assertEqual(tracker.counts, [1, 1])

    def test_a_fifth_voice_is_never_coerced_into_a_wrong_identity(self):
        tracker = candidate.VoiceClusters()
        for index in range(candidate.CLUSTER_MAXIMUM):
            tracker.assign(unit(candidate.EMBEDDING_DIMS, index * 7), "chan")
        self.assertEqual(len(tracker.centroids), candidate.CLUSTER_MAXIMUM)
        self.assertIsNone(tracker.assign(unit(candidate.EMBEDDING_DIMS, 200),
                                         "chan"))

    def test_a_centroid_stops_drifting_after_the_frozen_average_cap(self):
        tracker = candidate.VoiceClusters()
        first = unit(candidate.EMBEDDING_DIMS, 1)
        tracker.assign(first, "chan")
        for step in range(candidate.CLUSTER_AVERAGE_CAP + 4):
            tracker.assign(near(first, step, delta=0.02), "chan")
        self.assertEqual(tracker.counts, [candidate.CLUSTER_AVERAGE_CAP + 5])
        # The cap is applied inside the frozen average, so the centroid is
        # still the normalized running average and never a drift to infinity.
        self.assertAlmostEqual(sum(value * value for value in
                                   tracker.centroids[0]), 1.0, places=6)

    def test_a_channel_change_resets_the_tracker(self):
        tracker = candidate.VoiceClusters()
        tracker.assign(unit(candidate.EMBEDDING_DIMS, 0), "one")
        tracker.assign(unit(candidate.EMBEDDING_DIMS, 0), "two")
        self.assertEqual(tracker.channel, "two")
        self.assertEqual(len(tracker.centroids), 1)
        self.assertEqual(tracker.counts, [1])


class ClusterWindowsContractTests(unittest.TestCase):
    """The frozen estimated-turn shaping on synthetic windows."""

    def test_one_window_becomes_one_estimated_turn(self):
        tracker = candidate.VoiceClusters()
        vector = unit(candidate.EMBEDDING_DIMS, 0)
        turns = candidate.cluster_windows(
            [(0.0, 1.6, vector)], tracker, "chan", 10.0)
        self.assertEqual(turns, [{"start": 0.4, "end": 1.2,
                                  "id": "SPEAKER_00"}])

    def test_an_out_of_bounds_window_is_skipped(self):
        tracker = candidate.VoiceClusters()
        vector = unit(candidate.EMBEDDING_DIMS, 0)
        self.assertEqual(candidate.cluster_windows(
            [(5.0, 5.0, vector)], tracker, "chan", 10.0), [])
        self.assertEqual(candidate.cluster_windows(
            [(5.0, 40.0, vector)], tracker, "chan", 10.0), [])
        self.assertEqual(candidate.cluster_windows(
            [("0", 1.0, vector)], tracker, "chan", 10.0), [])

    def test_consecutive_turns_of_one_voice_merge(self):
        tracker = candidate.VoiceClusters()
        vector = unit(candidate.EMBEDDING_DIMS, 0)
        # Two 1.6-s embeddings 0.8 s apart read as one 0.8-s turn each with a
        # 0.0-s gap, which is inside the frozen 0.15-s merge allowance.
        turns = candidate.cluster_windows(
            [(0.0, 1.6, vector), (0.8, 2.4, vector)],
            tracker, "chan", 20.0)
        self.assertEqual(len(turns), 1)
        self.assertEqual(turns[0]["id"], "SPEAKER_00")
        self.assertAlmostEqual(turns[0]["start"], 0.4)
        self.assertAlmostEqual(turns[0]["end"], 2.0)

    def test_a_turn_gap_beyond_the_allowance_starts_a_new_turn(self):
        tracker = candidate.VoiceClusters()
        vector = unit(candidate.EMBEDDING_DIMS, 0)
        # A 1.2-s read of the second window leaves a 0.2-s gap: beyond the
        # frozen 0.15-s merge allowance, so the same voice starts a new turn.
        turns = candidate.cluster_windows(
            [(0.0, 1.6, vector), (1.0, 2.6, vector)],
            tracker, "chan", 20.0)
        self.assertEqual(len(turns), 2)
        self.assertAlmostEqual(turns[1]["start"], 1.4)

    def test_a_distant_turn_of_the_same_voice_is_a_new_turn(self):
        tracker = candidate.VoiceClusters()
        vector = unit(candidate.EMBEDDING_DIMS, 0)
        turns = candidate.cluster_windows(
            [(0.0, 1.6, vector), (30.0, 31.6, vector)],
            tracker, "chan", 40.0)
        self.assertEqual(len(turns), 2)
        self.assertAlmostEqual(turns[1]["start"], 30.4)

    def test_the_window_and_turn_caps_are_the_frozen_ones(self):
        tracker = candidate.VoiceClusters()
        vectors = [unit(candidate.EMBEDDING_DIMS, index)
                   for index in range(candidate.EMBEDDING_DIMS)]
        windows = [(index * 5.0, index * 5.0 + 1.6,
                    vectors[index % len(vectors)])
                   for index in range(40)]
        turns = candidate.cluster_windows(windows, tracker, "chan", 500.0)
        self.assertLessEqual(len(turns), candidate.CLUSTER_TURN_LIMIT)
        self.assertLessEqual(len(tracker.centroids), candidate.CLUSTER_MAXIMUM)


class TapDecodeContractTests(unittest.TestCase):
    """The frozen ffmpeg-tap decode and window scan, without any model."""

    def test_an_odd_channel_count_fails_closed(self):
        self.assertEqual(candidate.decode_mono_wave(b"\x01\x02\x03"), [])
        self.assertEqual(candidate.decode_mono_wave(b"\x01\x02"), [])
        self.assertEqual(candidate.decode_mono_wave(b""), [])
        self.assertEqual(candidate.decode_mono_wave(None), [])

    def test_the_tap_is_pair_averaged_into_the_encoder_stream(self):
        payload = struct.pack("<4h", 1000, 3000, -2000, 4000)
        wave = candidate.decode_mono_wave(payload)
        self.assertEqual(len(wave), 2)
        self.assertAlmostEqual(wave[0], (1000 + 3000) * 0.5 / 32768.0)
        self.assertAlmostEqual(wave[1], (-2000 + 4000) * 0.5 / 32768.0)

    def test_the_reported_duration_uses_integer_division(self):
        # 32000 bytes -> 16000 tap samples -> 8000 encoder samples -> 0.5 s.
        self.assertEqual(candidate._clip_seconds(32000), 0.5)
        self.assertEqual(candidate._clip_seconds(32001), 0.5)
        self.assertEqual(candidate._clip_seconds(0), 0.0)

    def test_a_quiet_window_is_skipped_by_the_energy_gate(self):
        self.assertFalse(candidate.vad_ok([0.001] * 100))
        self.assertTrue(candidate.vad_ok([0.5] * 100))

    def test_an_unreadable_segment_reads_as_silence(self):
        self.assertEqual(candidate.rms([]), 0.0)
        self.assertEqual(candidate.rms([None, 1.0]), 0.0)
        self.assertEqual(candidate.rms("loud"), 0.0)

    def test_a_window_shorter_than_the_frozen_floor_is_dropped(self):
        # A 10 000-sample clip cannot fill one 1.6-s window, and its only
        # candidate segment (10 000 samples) is below the frozen 0.8-s floor.
        wave = tone(10_000)
        self.assertEqual(candidate.scan_voice_windows(wave), [])

    def test_a_quiet_clip_yields_no_window_at_all(self):
        wave = [0.0] * (candidate.EMBEDDING_WINDOW * 2)
        self.assertEqual(candidate.scan_voice_windows(wave), [])

    def test_a_loud_clip_yields_bounded_overlapping_windows(self):
        wave = tone(candidate.EMBEDDING_WINDOW * 12)
        windows = candidate.scan_voice_windows(wave)
        self.assertTrue(windows)
        self.assertLessEqual(len(windows), candidate.CLUSTER_WINDOW_LIMIT)
        for index, (start, end, segment) in enumerate(windows):
            self.assertLess(start, end)
            self.assertEqual(len(segment), candidate.EMBEDDING_WINDOW)
            if index:
                self.assertAlmostEqual(
                    start - windows[index - 1][0],
                    candidate.EMBEDDING_STEP / candidate.EMBEDDING_RATE)

    def test_the_window_end_never_exceeds_the_clip_duration(self):
        wave = tone(candidate.EMBEDDING_WINDOW + candidate.EMBEDDING_STEP)
        for _start, end, _segment in candidate.scan_voice_windows(wave):
            self.assertLessEqual(end, len(wave) / candidate.EMBEDDING_RATE)


class FrozenGateContractTests(unittest.TestCase):
    """Every transcribed refusal of the frozen workers, verbatim."""

    def test_the_speaker_pcm_gate_refuses_odd_pcm(self):
        with self.assertRaises(ValueError) as caught:
            candidate.speaker_pcm_gate(pcm(candidate.MIN_PCM_BYTES + 1))
        self.assertEqual(str(caught.exception), candidate.BAD_SPEAKER_PCM)

    def test_the_speaker_pcm_gate_refuses_a_short_pcm(self):
        self.assertFalse(candidate.speaker_pcm_ok(pcm(32000 - 2)))
        with self.assertRaises(ValueError):
            candidate.speaker_pcm_gate(pcm(32000 - 2))

    def test_the_speaker_pcm_gate_refuses_an_oversized_pcm(self):
        self.assertFalse(candidate.speaker_pcm_ok(
            pcm(candidate.MAX_PCM_BYTES + 2)))

    def test_the_speaker_pcm_gate_accepts_a_bounded_even_pcm(self):
        payload = pcm(candidate.MIN_PCM_BYTES)
        self.assertTrue(candidate.speaker_pcm_ok(payload))
        self.assertIs(candidate.speaker_pcm_gate(payload), payload)

    def test_the_separation_and_acoustic_gates_keep_their_own_messages(self):
        with self.assertRaises(ValueError) as separation:
            candidate.separation_pcm_gate(b"\x00")
        self.assertEqual(str(separation.exception),
                         candidate.BAD_SEPARATION_PCM)
        with self.assertRaises(ValueError) as acoustic:
            candidate.acoustic_pcm_gate(b"\x00")
        self.assertEqual(str(acoustic.exception), candidate.BAD_ACOUSTIC_PCM)

    def test_the_absent_workers_refuse_with_the_frozen_messages(self):
        for call in (candidate.diarize_clip,
                     candidate.diarize_with_pyannote,
                     candidate.detect_voice_type):
            with self.assertRaises(RuntimeError) as caught:
                call(pcm(candidate.MIN_PCM_BYTES))
            self.assertTrue(str(caught.exception))
        with self.assertRaises(RuntimeError) as sound:
            candidate.detect_sound_events(pcm(candidate.MIN_PCM_BYTES))
        self.assertEqual(str(sound.exception), candidate.NO_SOUND_MODEL)
        with self.assertRaises(RuntimeError) as separator:
            candidate.separate_tracks(pcm(candidate.MIN_PCM_BYTES))
        self.assertEqual(str(separator.exception),
                         candidate.NO_SEPARATOR_MODEL)

    def test_the_absent_workers_refuse_before_they_see_the_pcm(self):
        # The frozen workers check the installed model first, so the refusal
        # is identical for an empty payload.
        with self.assertRaises(RuntimeError) as caught:
            candidate.diarize_clip(b"")
        self.assertEqual(str(caught.exception), candidate.NO_SPEAKER_MODEL)
        with self.assertRaises(RuntimeError) as pyannote:
            candidate.diarize_with_pyannote(b"")
        self.assertEqual(str(pyannote.exception), candidate.PYANNOTE_ABSENT)

    def test_an_unknown_acoustic_kind_or_provider_is_refused(self):
        with self.assertRaises(ValueError) as kind:
            candidate.acoustic_model_dir("telepathy", "/tmp")
        self.assertEqual(str(kind.exception), candidate.UNKNOWN_ACOUSTIC_KIND)
        with self.assertRaises(ValueError) as provider:
            candidate.speaker_provider("telepathy")
        self.assertEqual(str(provider.exception),
                         candidate.UNKNOWN_SPEAKER_PROVIDER)

    def test_the_acoustic_model_folders_are_the_frozen_ones(self):
        root = Path("/tmp/tihulu-model-root")
        self.assertEqual(candidate.acoustic_model_dir("sound", root),
                         root / "sound-events")
        self.assertEqual(candidate.acoustic_model_dir("voice", root),
                         root / "voice-types")
        # The frozen AudioLabels.model_dir builds Path(root or ROOT), so a
        # missing root falls back to the frozen HOME subtree, never refused.
        default = (Path.home() / ".local/share/tihulu-tv-center/" /
                   "audio-label-classifiers")
        self.assertEqual(candidate.acoustic_model_dir("sound", None),
                         default / "sound-events")
        self.assertEqual(candidate.acoustic_model_dir("voice", None),
                         default / "voice-types")


class MeasuredScoreContractTests(unittest.TestCase):
    """Only ACTUAL measured classifier scores become labels."""

    def test_a_non_list_yields_nothing(self):
        self.assertEqual(candidate.classify_event_scores(None), [])
        self.assertEqual(candidate.classify_event_scores("music"), [])

    def test_a_low_score_or_unknown_label_stays_hidden(self):
        self.assertEqual(candidate.classify_event_scores(
            [{"label": "music", "confidence": 0.79}]), [])
        self.assertEqual(candidate.classify_event_scores(
            [{"label": "speech", "confidence": 0.99}]), [])

    def test_a_wrong_source_or_out_of_range_score_stays_hidden(self):
        # A score outside the unit interval is never a measurement.
        self.assertEqual(candidate.classify_event_scores(
            [{"label": "music", "confidence": 1.7}]), [])
        # A tag is only shown when the detector that produced it is named.
        self.assertEqual(candidate.sound_prefix(
            [{"type": "music", "confidence": 0.9,
              "source": "vendor cloud"}], "en"), "")

    def test_a_measured_high_score_maps_to_the_frozen_label(self):
        self.assertEqual(candidate.classify_event_scores(
            [{"label": "Musical Instrument", "confidence": 0.83}]),
            [{"type": "music", "confidence": 0.83,
              "source": candidate.SOUND_SOURCE}])

    def test_at_most_two_tags_are_reported_in_score_order(self):
        scores = [{"label": "laughter", "confidence": 0.91},
                  {"label": "music", "confidence": 0.95},
                  {"label": "Applause", "confidence": 0.88}]
        mapped = candidate.classify_event_scores(scores)
        self.assertEqual([row["type"] for row in mapped], ["music",
                                                           "laughter"])
        self.assertEqual(len(mapped), candidate.SOUND_MAX_TAGS)

    def test_a_repeated_kind_keeps_its_maximum_score(self):
        mapped = candidate.classify_event_scores(
            [{"label": "hum", "confidence": 0.81},
             {"label": "Humming", "confidence": 0.86}])
        self.assertEqual(mapped, [{"type": "hum", "confidence": 0.86,
                                   "source": candidate.SOUND_SOURCE}])

    def test_at_most_the_frozen_number_of_rows_is_read(self):
        # Every one of the first 60 rows is a musical event; the loud
        # laughter rows beyond the frozen row limit are never read.
        rows = ([{"label": "music", "confidence": 0.9}] *
                candidate.EVENT_SCORE_LIMIT +
                [{"label": "laughter", "confidence": 0.99}])
        self.assertEqual([row["type"] for row in
                          candidate.classify_event_scores(rows)],
                         ["music"])

    def test_a_doubtful_voice_category_is_omitted(self):
        self.assertIsNone(candidate.voice_prediction([0.5, 0.3, 0.2]))
        self.assertIsNone(candidate.voice_prediction([0.9, 0.88, 0.1]))
        self.assertIsNone(candidate.voice_prediction([1.2, 0.0, 0.0]))
        self.assertIsNone(candidate.voice_prediction("child"))

    def test_a_child_label_needs_the_frozen_evidence(self):
        self.assertIsNotNone(candidate.voice_prediction([0.96, 0.03, 0.01]))
        self.assertIsNone(candidate.voice_prediction([0.96, 0.03, 0.01],
                                                     age_score=0.4))

    def test_an_adult_label_may_pass_with_a_clear_margin(self):
        found = candidate.voice_prediction([0.05, 0.93, 0.02])
        self.assertEqual(found["voice_type"], "female")
        self.assertEqual(found["voice_type_source"],
                         candidate.VOICE_SOURCE)


class DisplayDecorationContractTests(unittest.TestCase):
    """Sound tags are a display decoration, never the speech itself."""

    def test_a_non_list_of_events_yields_no_prefix(self):
        self.assertEqual(candidate.sound_prefix(None), "")
        self.assertEqual(candidate.sound_prefix({"type": "music"}), "")

    def test_an_unattributed_event_stays_hidden(self):
        self.assertEqual(candidate.sound_prefix(
            [{"type": "music", "confidence": 0.9}], "en"), "")

    def test_an_attributed_event_becomes_one_prefix_tag(self):
        self.assertEqual(candidate.sound_prefix(
            [{"type": "music", "confidence": 0.9,
              "source": candidate.SOUND_SOURCE}], "en"), "[Music]")

    def test_a_tag_is_never_the_first_spoken_word(self):
        decorated = candidate.decorate_caption(
            "Gerçek konuşma metni",
            [{"type": "laughter", "confidence": 0.95,
              "source": candidate.SOUND_SOURCE}], "tr")
        self.assertEqual(decorated, "[Gülme]\nGerçek konuşma metni")

    def test_without_a_tag_the_text_is_returned_unchanged(self):
        self.assertEqual(candidate.decorate_caption("Metin", [], "tr"),
                         "Metin")
        self.assertEqual(candidate.decorate_caption(42, [], "tr"), "")

    def test_decoration_never_rewrites_the_recognized_result(self):
        result = {"original": "Orijinal metin", "translations": {"de": "x"},
                  "words": [{"text": "Orijinal"}],
                  "sound_events": [{"type": "music", "confidence": 0.99,
                                    "source": candidate.SOUND_SOURCE}],
                  "source_language": "tr"}
        decorated = candidate.decorate_result(result, True)
        self.assertEqual(decorated["original"], "Orijinal metin")
        self.assertEqual(decorated["translations"], {"de": "x"})
        self.assertEqual(decorated["words"], result["words"])
        self.assertIn("sound_event_lines", decorated)
        self.assertEqual(decorated["sound_labels_source"],
                         candidate.SOUND_LABELS_SOURCE)
        self.assertFalse(decorated["sound_event_only"])

    def test_a_disabled_decoration_changes_nothing(self):
        result = {"original": "Metin",
                  "sound_events": [{"type": "music", "confidence": 0.99,
                                    "source": candidate.SOUND_SOURCE}]}
        self.assertEqual(candidate.decorate_result(result, False), result)

    def test_a_silent_result_is_marked_as_sound_only(self):
        decorated = candidate.decorate_result(
            {"original": "", "sound_events": [
                {"type": "applause", "confidence": 0.9,
                 "source": candidate.SOUND_SOURCE}],
             "source_language": "en"}, True)
        self.assertTrue(decorated["sound_event_only"])

    def test_a_non_object_result_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.decorate_result("text", True)
        self.assertEqual(str(caught.exception), candidate.BAD_RESULT_OBJECT)


class TwoSourceContractTests(unittest.TestCase):
    """A second line requires two ACTUALLY distinct, source-timed outputs."""

    def test_a_non_pair_yields_nothing(self):
        self.assertIsNone(candidate.accept_two_transcripts([]))
        self.assertIsNone(candidate.accept_two_transcripts([{}, {}, {}]))
        self.assertIsNone(candidate.accept_two_transcripts(("a", "b")))

    def test_two_distinct_overlapping_transcripts_are_accepted(self):
        voices = candidate.accept_two_transcripts(two_voices())
        self.assertEqual(len(voices), 2)
        self.assertEqual([voice["speaker_index"] for voice in voices],
                         [1, 2])
        self.assertEqual(voices[0]["source_language"], "tr")
        for voice in voices:
            self.assertEqual(voice["translations"], {})
            self.assertIn("provisional", voice["speaker_label"])

    def test_the_accepted_lines_are_ordered_by_their_first_word(self):
        voices = candidate.accept_two_transcripts(two_voices())
        self.assertLessEqual(voices[0]["first_word_s"],
                             voices[1]["first_word_s"])

    def test_a_near_identical_pair_is_leakage(self):
        pair = two_voices()
        pair[1]["text"] = pair[0]["text"]
        self.assertIsNone(candidate.accept_two_transcripts(pair))

    def test_non_overlapping_sources_are_ordinary_diarization(self):
        pair = two_voices()
        for word in pair[1]["words"]:
            word["start"] += 30.0
            word["end"] += 30.0
        self.assertIsNone(candidate.accept_two_transcripts(pair))

    def test_a_stray_single_token_is_not_a_second_voice(self):
        pair = two_voices()
        pair[1]["words"] = [{"text": "evet", "start": 2.4, "end": 2.45}]
        self.assertIsNone(candidate.accept_two_transcripts(pair))

    def test_two_standalone_tokens_are_too_little_evidence(self):
        pair = ({"text": "Evet", "language": "tr",
                 "words": [{"text": "Evet", "start": 1.0, "end": 1.3}]},
                {"text": "Hayir", "language": "tr",
                 "words": [{"text": "Hayir", "start": 1.1, "end": 1.4}]})
        self.assertIsNone(candidate.accept_two_transcripts(pair))

    def test_a_missing_language_or_timing_refuses_the_pair(self):
        pair = two_voices()
        del pair[1]["language"]
        self.assertIsNone(candidate.accept_two_transcripts(pair))
        # No word with a readable end time leaves no valid word at all.
        pair = two_voices()
        for word in pair[1]["words"]:
            word.pop("end")
        self.assertIsNone(candidate.accept_two_transcripts(pair))


class CompositionContractTests(unittest.TestCase):
    """The frozen order: real text first, then the optional decorations."""

    def test_a_silent_result_never_triggers_diarization(self):
        surface = candidate.SpeakerSoundSurface(speaker_enabled=True)
        answer = surface.annotate(transcript="")
        self.assertIsNone(answer["speaker_turns"])
        self.assertEqual(answer["diagnostics"], {})
        self.assertEqual(answer["text"], "")

    def test_a_real_text_runs_the_frozen_provider_dispatch(self):
        surface = candidate.SpeakerSoundSurface(speaker_enabled=True,
                                                channel="12:101")
        answer = surface.annotate(transcript="Merhaba dunya")
        self.assertIsNone(answer["speaker_turns"])
        self.assertEqual(answer["diagnostics"]["speaker_error"],
                         candidate.NO_SPEAKER_MODEL)
        self.assertEqual(answer["text"], "Merhaba dunya")

    def test_caller_supplied_turns_are_reported_provisionally(self):
        turns = [{"start": 0.4, "end": 1.2, "id": "SPEAKER_00"}]
        surface = candidate.SpeakerSoundSurface(speaker_enabled=True)
        answer = surface.annotate(transcript="Merhaba dunya", turns=turns)
        self.assertEqual(answer["speaker_turns"], turns)
        self.assertEqual(answer["diagnostics"]["speaker_turns"], turns)
        self.assertEqual(answer["diagnostics"]["speaker_engine"],
                         "resemblyzer")
        self.assertEqual(answer["diagnostics"]["speaker_note"],
                         candidate.PROVISIONAL_VOICE_NOTE)

    def test_the_pyannote_provider_keeps_its_own_refusal(self):
        surface = candidate.SpeakerSoundSurface(speaker_enabled=True,
                                                provider="pyannote")
        answer = surface.annotate(transcript="Merhaba dunya")
        self.assertEqual(answer["diagnostics"]["speaker_error"],
                         candidate.PYANNOTE_ABSENT)

    def test_an_unknown_provider_is_reported_in_diagnostics(self):
        surface = candidate.SpeakerSoundSurface(speaker_enabled=True,
                                                provider="telepathy")
        answer = surface.annotate(transcript="Merhaba dunya")
        self.assertEqual(answer["diagnostics"]["speaker_error"],
                         candidate.UNKNOWN_SPEAKER_PROVIDER)

    def test_sound_lines_are_attached_after_the_speech(self):
        surface = candidate.SpeakerSoundSurface(show_sound_events=True)
        answer = surface.annotate(
            transcript="Gerçek konuşma",
            events=[{"type": "music", "confidence": 0.92,
                     "source": candidate.SOUND_SOURCE}],
            language="tr")
        self.assertEqual(answer["sound_event_lines"]["original"], "[Müzik]")
        self.assertEqual(answer["text"], "Gerçek konuşma")

    def test_the_voice_category_is_skipped_on_the_two_source_path(self):
        surface = candidate.SpeakerSoundSurface(show_voice_types=True,
                                                overlap_separation=True)
        answer = surface.annotate(transcript="Merhaba dunya",
                                  probabilities=[0.96, 0.03, 0.01])
        self.assertIsNone(answer["voice_type"])
        surface = candidate.SpeakerSoundSurface(show_voice_types=True)
        answer = surface.annotate(transcript="Merhaba dunya",
                                  probabilities=[0.96, 0.03, 0.01])
        self.assertIsNotNone(answer["voice_type"])

    def test_the_channel_name_is_truncated_to_the_frozen_limit(self):
        surface = candidate.SpeakerSoundSurface(channel="c" * 200)
        self.assertEqual(len(surface.channel), candidate.CHANNEL_TEXT_LIMIT)

    def test_the_clip_duration_relation_is_the_frozen_one(self):
        surface = candidate.SpeakerSoundSurface()
        self.assertEqual(surface.clip_seconds(pcm(64000)), 1.0)
        self.assertEqual(surface.clip_seconds(b"x"), 0.0)

    def test_the_experimental_separation_always_refuses_offline(self):
        surface = candidate.SpeakerSoundSurface()
        note = surface.separate_overlap(pcm(candidate.MIN_PCM_BYTES))
        self.assertEqual(note, candidate.OVERLAP_UNAVAILABLE +
                         candidate.NO_SEPARATOR_MODEL[:130])
        diagnostics = {}
        surface.separate_overlap(pcm(candidate.MIN_PCM_BYTES), diagnostics)
        self.assertIn("overlap_note", diagnostics)

    def test_the_overlap_decision_records_the_frozen_keys(self):
        surface = candidate.SpeakerSoundSurface()
        diagnostics = {}
        voices = surface.overlap_lines(two_voices(), diagnostics)
        self.assertEqual(len(voices), 2)
        self.assertEqual(diagnostics["overlap_model"],
                         candidate.OVERLAP_MODEL)
        self.assertEqual(diagnostics["overlap_note"],
                         candidate.OVERLAP_NOTE)
        diagnostics = {}
        self.assertIsNone(surface.overlap_lines(
            (two_voices()[0], two_voices()[0]), diagnostics))
        self.assertEqual(diagnostics["overlap_note"],
                         candidate.NO_OVERLAP_NOTE)


# ---------------------------------------------------------------------------
# 2. Parity tests: the same synthetic input to frozen blob and candidate.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenClusteringParityTests(unittest.TestCase):
    """free_speakers.VoiceClusters / cluster_windows, decision for decision."""

    def test_a_long_assignment_sequence_matches_the_frozen_tracker(self):
        for frozen_tracker, candidate_tracker in (
                (FROZEN["modules"]["free_speakers"].VoiceClusters(),
                 candidate.VoiceClusters()),):
            pass
        frozen_tracker = FROZEN["modules"]["free_speakers"].VoiceClusters()
        candidate_tracker = candidate.VoiceClusters()
        rng = random.Random(4242)
        vectors = [[rng.uniform(-1.0, 1.0)
                    for _ in range(candidate.EMBEDDING_DIMS)]
                   for _ in range(40)]
        for index, vector in enumerate(vectors):
            channel = "news" if index % 7 else "sport"
            self.assertEqual(frozen_tracker.assign(vector, channel),
                             candidate_tracker.assign(vector, channel))
        self.assertEqual(frozen_tracker.counts, candidate_tracker.counts)
        self.assertEqual(frozen_tracker.channel, candidate_tracker.channel)
        self.assertEqual(len(frozen_tracker.centroids),
                         len(candidate_tracker.centroids))
        for frozen_center, candidate_center in zip(
                frozen_tracker.centroids, candidate_tracker.centroids):
            self.assertEqual(len(candidate_center),
                             len(frozen_center))

    def test_the_average_cap_behaves_identically_over_repeats(self):
        frozen_tracker = FROZEN["modules"]["free_speakers"].VoiceClusters()
        candidate_tracker = candidate.VoiceClusters()
        first = unit(candidate.EMBEDDING_DIMS, 9)
        for step in range(20):
            vector = near(first, step, delta=0.03)
            self.assertEqual(frozen_tracker.assign(vector, "chan"),
                             candidate_tracker.assign(vector, "chan"))
        self.assertEqual(frozen_tracker.counts, candidate_tracker.counts)
        for frozen_center, candidate_center in zip(
                frozen_tracker.centroids, candidate_tracker.centroids):
            for left, right in zip(frozen_center, candidate_center):
                self.assertAlmostEqual(left, right, places=12)

    def test_the_ceiling_returns_the_same_unknown_voice(self):
        frozen_tracker = FROZEN["modules"]["free_speakers"].VoiceClusters()
        candidate_tracker = candidate.VoiceClusters()
        for index in range(candidate.CLUSTER_MAXIMUM + 1):
            vector = unit(candidate.EMBEDDING_DIMS, index * 31)
            self.assertEqual(frozen_tracker.assign(vector, "chan"),
                             candidate_tracker.assign(vector, "chan"))

    def test_the_turn_shaping_matches_on_a_mixed_window_set(self):
        frozen_tracker = FROZEN["modules"]["free_speakers"].VoiceClusters()
        candidate_tracker = candidate.VoiceClusters()
        windows = []
        for index in range(25):
            vector = unit(candidate.EMBEDDING_DIMS, index % 5)
            windows.append((index * 2.0, index * 2.0 + 1.6, vector))
        frozen_turns = FROZEN["modules"]["free_speakers"].cluster_windows(
            windows, frozen_tracker, "chan", 90.0)
        candidate_turns = candidate.cluster_windows(
            windows, candidate_tracker, "chan", 90.0)
        self.assertEqual(candidate_turns, frozen_turns)


@skip_unless_frozen
class FrozenMeasuredScoreParityTests(unittest.TestCase):
    """audio_classifiers.classify_event_scores / voice_prediction."""

    def test_the_same_score_rows_yield_the_same_labels(self):
        rng = random.Random(7)
        labels = list(candidate.EVENT_LABEL_MAP) + ["speech", "", "Music"]
        for _ in range(60):
            rows = [{"label": rng.choice(labels),
                     "confidence": round(rng.random(), 4)}
                    for _ in range(rng.randint(0, 12))]
            rows += [{"label": "music", "confidence": 0.9,
                      "source": candidate.SOUND_SOURCE}]
            self.assertEqual(
                candidate.classify_event_scores(rows),
                FROZEN["modules"]["audio_classifiers"].classify_event_scores(
                    rows), rows)

    def test_the_same_probabilities_yield_the_same_category(self):
        rng = random.Random(11)
        for _ in range(120):
            probabilities = [round(rng.random(), 3) for _ in range(3)]
            age = rng.choice([None, 0.05, 0.4])
            self.assertEqual(
                candidate.voice_prediction(probabilities, age_score=age),
                FROZEN["modules"]["audio_classifiers"].voice_prediction(
                    probabilities, age_score=age))

    def test_the_anchored_model_dictionaries_match(self):
        frozen = FROZEN["modules"]["audio_classifiers"]
        self.assertEqual(candidate.ACOUSTIC_MODELS, frozen.WEIGHTS)
        self.assertEqual(candidate.EVENT_NAMES, frozen.EVENT_NAMES)


@skip_unless_frozen
class FrozenDecorationParityTests(unittest.TestCase):
    """sound_event_captions.sound_prefix / decorate_caption / decorate_result."""

    def test_the_same_events_yield_the_same_prefix(self):
        rng = random.Random(13)
        kinds = sorted(candidate.VALID_SOUND_EVENTS) + ["speech", "music"]
        languages = ["en", "de", "tr", "fr", "xx", ""]
        for _ in range(80):
            events = [{"type": rng.choice(kinds),
                       "confidence": round(rng.random(), 3)}
                      for _ in range(rng.randint(0, 7))]
            language = rng.choice(languages)
            self.assertEqual(
                candidate.sound_prefix(events, language),
                FROZEN["modules"]["sound_event_captions"].sound_prefix(
                    events, language), (events, language))

    def test_the_same_result_yields_the_same_decoration(self):
        rng = random.Random(17)
        frozen = FROZEN["modules"]["sound_event_captions"]
        for _ in range(40):
            result = {"original": rng.choice(["", "Metin", "  "]),
                      "sound_events": [
                          {"type": rng.choice(sorted(
                              candidate.VALID_SOUND_EVENTS)),
                           "confidence": round(rng.random(), 3)}
                          for _ in range(rng.randint(0, 5))],
                      "source_language": rng.choice(["en", "tr", "de"]),
                      "target_languages": rng.choice([[], ["de"], ["tr"]]),
                      "translations": rng.choice([{}, {"de": "x"}])}
            for enabled in (True, False):
                self.assertEqual(candidate.decorate_result(
                    dict(result), enabled),
                    frozen.decorate_result(dict(result), enabled), result)

    def test_the_same_text_yields_the_same_caption(self):
        frozen = FROZEN["modules"]["sound_event_captions"]
        events = [{"type": "laughter", "confidence": 0.93,
                   "source": candidate.SOUND_SOURCE}]
        for text in ("Konuşma", "", "T E S T"):
            for language in ("tr", "en"):
                self.assertEqual(candidate.decorate_caption(text, events,
                                                            language),
                                 frozen.decorate_caption(text, events,
                                                         language))

    def test_the_label_dictionaries_match(self):
        frozen = FROZEN["modules"]["sound_event_captions"]
        self.assertEqual(candidate.SOUND_LABELS, frozen.LABELS)
        self.assertEqual(candidate.VALID_SOUND_EVENTS, frozen.VALID)


@skip_unless_frozen
class FrozenTwoSourceParityTests(unittest.TestCase):
    """overlap_separation.accept_two_transcripts, input for input."""

    def test_the_same_pairs_yield_the_same_decision(self):
        frozen = FROZEN["modules"]["overlap_separation"]
        rng = random.Random(19)
        base = two_voices()
        variants = []
        for shift in (0.0, 30.0):
            pair = []
            for item in base:
                clone = {"text": item["text"], "language": item["language"],
                         "words": [dict(word) for word in item["words"]]}
                for word in clone["words"]:
                    word["start"] += shift
                    word["end"] += shift
                pair.append(clone)
            variants.append(pair)
        variants.append((base[0], dict(base[0], text=base[0]["text"])))
        leakage = [dict(base[0]), dict(base[0])]
        for word in leakage[1]["words"]:
            word["start"] += 1.0
            word["end"] += 1.0
        variants.append(tuple(leakage))
        for _ in range(30):
            pair = []
            for item in base:
                clone = {"text": item["text"], "language": item["language"],
                         "words": [
                             {"text": word["text"],
                              "start": round(word["start"] +
                                             rng.uniform(-0.5, 0.5), 3),
                              "end": round(word["end"] +
                                           rng.uniform(-0.5, 0.5), 3)}
                             for word in item["words"]]}
                pair.append(clone)
            variants.append(tuple(pair))
        for pair in variants:
            self.assertEqual(candidate.accept_two_transcripts(pair),
                             frozen.accept_two_transcripts(pair))


@skip_unless_frozen
class FrozenRefusalParityTests(unittest.TestCase):
    """Every transcribed refusal message, quoted verbatim from its blob."""

    def test_the_quoted_lines_exist_in_their_frozen_blobs(self):
        for name, lines in FROZEN_LINES.items():
            text = FROZEN["texts"][name]
            for line in lines:
                self.assertIn(line, text, f"{name}: {line!r}")

    def test_the_candidate_refusals_equal_the_frozen_messages(self):
        self.assertEqual(candidate.NO_SPEAKER_MODEL,
                         "No token-free speaker model installed. "
                         "Open Model Market → Speaker separation → "
                         "Install public Resemblyzer.")
        self.assertEqual(candidate.BAD_SPEAKER_PCM,
                         "Invalid mono PCM broadcast audio")
        self.assertEqual(candidate.PYANNOTE_ABSENT,
                         "Opt-in pyannote Community-1 not installed "
                         "in Model Market")
        self.assertEqual(candidate.BAD_SEPARATION_PCM,
                        "Expected bounded s16le mono 32-kHz PCM")
        self.assertEqual(candidate.NO_SEPARATOR_MODEL,
                         "SepFormer model absent: install it explicitly")
        self.assertEqual(candidate.BAD_ACOUSTIC_PCM,
                         "Expected 32kHz mono s16le audio")
        self.assertEqual(candidate.NO_SOUND_MODEL,
                         "Optional sound model not installed")
        self.assertEqual(candidate.NO_VOICE_MODEL,
                         "Optional voice model not installed")
        self.assertEqual(candidate.UNKNOWN_ACOUSTIC_KIND,
                         "Unknown acoustic model")
        self.assertEqual(candidate.UNKNOWN_SPEAKER_PROVIDER,
                         "Unknown offline speaker provider")
        self.assertEqual(candidate.BAD_RESULT_OBJECT,
                         "Expected caption result object")
        self.assertEqual(candidate.PROVISIONAL_VOICE_NOTE,
                         "Voice clusters are provisional; no reliable "
                         "age/gender identification or persistent "
                         "real-person identity.")

    def test_the_frozen_constants_equal_the_candidate_constants(self):
        frozen = FROZEN["modules"]["free_speakers"]
        self.assertEqual(candidate.MIN_PCM_BYTES, 32000)
        self.assertEqual(candidate.MAX_PCM_BYTES, frozen.MAX_AUDIO_BYTES)
        self.assertEqual(candidate.CLUSTER_THRESHOLD, 0.76)
        self.assertEqual(candidate.CLUSTER_MAXIMUM, 4)
        self.assertEqual(candidate.CLUSTER_AVERAGE_CAP, 8)
        self.assertEqual(candidate.MAGNITUDE_FLOOR, 1e-6)
        self.assertEqual(candidate.CENTROID_FLOOR, 1e-9)
        self.assertEqual(candidate.VAD_RMS_FLOOR, 0.016)
        self.assertEqual(candidate.CLUSTER_WINDOW_LIMIT, 18)
        self.assertEqual(candidate.CLUSTER_TURN_LIMIT, 30)
        self.assertEqual(candidate.TURN_MERGE_GAP, 0.15)
        self.assertEqual(candidate.CHANNEL_TEXT_LIMIT, 80)
        self.assertEqual(candidate.EMBEDDING_WINDOW, int(1.6 * 16000))
        self.assertEqual(candidate.EMBEDDING_STEP, int(0.8 * 16000))
        self.assertEqual(candidate.MIN_SEGMENT_SAMPLES, int(0.8 * 16000))
        self.assertEqual(candidate.SOUND_MIN_CONFIDENCE, 0.80)
        self.assertEqual(candidate.EVENT_SCORE_LIMIT, 60)
        self.assertEqual(candidate.TWO_VOICE_MIN_DURATION, 0.18)
        self.assertEqual(candidate.TWO_VOICE_SIMILARITY_LIMIT, 0.68)
        self.assertEqual(candidate.TWO_VOICE_OVERLAP_SECONDS, 0.2)
        self.assertEqual(candidate.TWO_VOICE_WORD_CEILING, 60)
        self.assertEqual(candidate.TWO_VOICE_WORD_LIMIT, 180)
        self.assertEqual(candidate.TWO_VOICE_TEXT_LIMIT, 900)


# ---------------------------------------------------------------------------
# 3. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is invented, coerced or silently degraded."""

    def test_the_candidate_imports_the_standard_library_only(self):
        allowed = {"__future__", "struct", "difflib", "math", "pathlib"}
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0]
                                for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertTrue(imported <= allowed, imported - allowed)

    def test_the_candidate_never_depends_on_the_protected_snapshot(self):
        source = Path(candidate.__file__).read_text(encoding="utf-8")
        # Executable statements only: prose that says "no subprocess is
        # started" is an honesty statement, not a dependency.
        lines = source.splitlines()
        code = "\n".join(line for line in lines
                         if not line.lstrip().startswith("#")
                         and "no subprocess" not in line
                         and "subprocess," not in line)
        for marker in ("installed-package", "git cat-file", "importlib",
                       "os.system", "urllib", "requests", "subprocess"):
            self.assertNotIn(marker, code, marker)
        # The frozen blob is a TEST reference only: the candidate file itself
        # lives in the portable analysis package, never in the snapshot.
        self.assertNotIn("source/installed-package",
                         candidate.__file__.replace("\\", "/"))

    def test_no_runtime_process_or_network_object_exists_in_the_module(self):
        for name in dir(candidate):
            self.assertFalse(name.startswith("subprocess"), name)

    def test_an_empty_clip_yields_no_sound_event(self):
        self.assertEqual(candidate.classify_event_scores([]), [])
        self.assertEqual(candidate.sound_prefix([], "en"), "")
        # An empty payload never even reaches a model: the frozen PCM gate
        # refuses it with its own message.
        with self.assertRaises(ValueError) as caught:
            candidate.detect_sound_events(b"")
        self.assertEqual(str(caught.exception), candidate.BAD_ACOUSTIC_PCM)
        # A bounded payload reaches the frozen refusal: no model is started
        # and no event is fabricated.
        with self.assertRaises(RuntimeError) as sound:
            candidate.detect_sound_events(pcm(candidate.MIN_PCM_BYTES))
        self.assertEqual(str(sound.exception), candidate.NO_SOUND_MODEL)

    def test_an_unknown_voice_is_never_merged_into_a_centroid(self):
        tracker = candidate.VoiceClusters()
        for index in range(candidate.CLUSTER_MAXIMUM):
            tracker.assign(unit(candidate.EMBEDDING_DIMS, index * 5), "chan")
        strangers = unit(candidate.EMBEDDING_DIMS, 199)
        self.assertIsNone(tracker.assign(strangers, "chan"))
        self.assertEqual(len(tracker.centroids),
                         candidate.CLUSTER_MAXIMUM)
        for centroid in tracker.centroids:
            self.assertNotEqual(centroid, tuple(strangers))

    def test_a_silent_result_is_marked_sound_only_but_never_rewritten(self):
        decorated = candidate.decorate_result(
            {"original": "   ", "sound_events": [
                {"type": "noise", "confidence": 0.99,
                 "source": candidate.SOUND_SOURCE}],
             "source_language": "en"}, True)
        self.assertTrue(decorated["sound_event_only"])
        self.assertEqual(decorated["original"], "   ")

    def test_the_estimated_turns_are_never_word_level_boundaries(self):
        turns = candidate.cluster_windows(
            [(0.0, 1.6, unit(candidate.EMBEDDING_DIMS, 0))],
            candidate.VoiceClusters(), "chan", 10.0)
        self.assertAlmostEqual(turns[0]["end"] - turns[0]["start"], 0.8)
        self.assertIn("SPEAKER_", turns[0]["id"])

    def test_the_composition_never_fabricates_a_speaker(self):
        surface = candidate.SpeakerSoundSurface(speaker_enabled=True)
        answer = surface.annotate(transcript="Merhaba")
        self.assertIsNone(answer["speaker_turns"])
        self.assertNotIn("speaker_turns", answer["diagnostics"])


if __name__ == "__main__":
    unittest.main()