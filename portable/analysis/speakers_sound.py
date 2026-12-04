#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline speaker-diarization and sound-event contracts (candidate for
``asr.speakers.sound``: free speaker diarization and sound-event labels).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's optional, owner-controlled speaker / acoustic-label path. It
reproduces the observable behaviour of the frozen anchors, decision for
decision and byte for byte, on SYNTHETIC input only:

* ``tv_center/free_speakers.py`` (``7821769…``, line 29 ``FreeSpeakerMarket``;
  line 26 ``MAX_AUDIO_BYTES``) — ``VoiceClusters`` and ``cluster_windows``:
  bounded running voice centroids with a conservative cosine threshold and a
  hard speaker ceiling, converted into *estimated* non-overlapping turns. An
  unknown voice is NEVER coerced into a wrong identity, and the result stays
  provisional: it does not infer age, gender or persistent real-person
  identity;
* ``tv_center/free_speakers.py`` (``7821769…``, ``_serve``) —
  ``decode_mono_wave`` / ``scan_voice_windows``: the frozen window scan that
  feeds those centroids. The 32-kHz ffmpeg tap is pair-averaged into the
  encoder's own 16-kHz stream, 1.6-s windows are read every 0.8 s, a window
  shorter than 0.8 s is dropped, and a window whose RMS is below 0.016 is
  skipped — music and silence are NEVER labeled with a fake speaker ID;
* ``tv_center/sound_event_captions.py`` (``7821769…``, line 23
  ``sound_prefix``) — ``sound_prefix`` / ``decorate_caption`` /
  ``decorate_result``: sound-event tags are a DISPLAY decoration attached
  after, and never instead of, genuine recognized speech. Only
  detector-backed, high-confidence, source-attributed events are shown, and
  no transcript, translation or word position is ever rewritten;
* ``tv_center/audio_classifiers.py`` (``7821769…``) —
  ``classify_event_scores`` and ``voice_prediction``: only ACTUAL measured
  classifier scores become labels. With doubt the label is omitted, and a
  perceived voice category is never turned into a demographic fact;
* ``tv_center/overlap_separation.py`` (``7821769…``, line 36
  ``OverlapSeparation``) — ``accept_two_transcripts``: a second subtitle line
  requires two ACTUALLY distinct, source-timed ASR outputs. Leakage, repeated
  tokens, near-identical transcripts and non-overlapping sources all fail
  closed instead of fabricating a second speaker;
* ``tv_center/speaker_market.py`` (``7821769…``,
  ``diarize_with_pyannote``) — the second accepted provider of the frozen
  ``_speaker_details`` dispatch keeps its OWN gated pyannote refusal, so the
  two providers are never conflated into one "speaker model" behaviour.

``SpeakerSoundSurface`` composes those contracts in the frozen order of
``tv_center/captions.py`` (``_speaker_details``) and
``kaffeine_next/captions_overlay.py:803`` (``decorate_result``): real ASR text
first — a silent or rejected result never triggers diarization — then the
optional bounded speaker clustering of the decoded clip, then the optional
display-only acoustic lines, and finally the experimental two-source decision
with its own mixed-audio note. Every refusal of the frozen workers (no verified
model installed, invalid PCM, unknown acoustic kind, unknown provider) is
preserved verbatim.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported function is an exact
  transcription of the frozen anchor: identical label dictionaries, identical
  thresholds, identical rounding, identical caps and identical refusal
  messages. The offline suite proves it by running the frozen blobs and this
  module on the SAME synthetic input and comparing outputs.
* **Synthetic input only.** No model, download, network, RF hardware, tuner,
  socket, Qt, subprocess, installation or owner data is read, started or
  required. Embeddings, windows, events, scores, transcripts and PCM byte
  lengths are plain caller-supplied values.
* **Nothing is invented or repaired.** A sound tag is never fabricated from an
  empty clip, a voice category is never fabricated from pitch, an unknown
  voice is never merged into the nearest centroid, and a rejected second line
  keeps the original mixed-source transcript.
* **Bounded.** Windows (18), turns (30), speakers (4), tags (2), events (5),
  scores (60) and words (180) are frozen caps, not tunables.
* **Standard library only**, no imports outside it, and no import of the
  protected snapshot at runtime: the frozen blobs are a TEST reference, never
  a runtime dependency.

This is an offline contract surface. It is NOT the live caption pipeline, NOT
a diarization-accuracy claim and NOT an acoustic-classification claim: real
Resemblyzer / SepFormer / AST weights, real overlapping broadcast audio and
real CUDA latency remain separate owner-authorized acceptance gates (HOLD).
"""
from __future__ import annotations

import struct
from difflib import SequenceMatcher
from math import isfinite, sqrt
from pathlib import Path

# ---------------------------------------------------------------------------
# Frozen constants (verified equal to the anchors by the offline suite).
# ---------------------------------------------------------------------------
# free_speakers.py:26 MAX_AUDIO_BYTES, overlap_separation.py:32 MAX_PCM and
# audio_classifiers.py:31 MAX_AUDIO all carry the same frozen live-TV bound.
MAX_PCM_BYTES = 4_000_000
MIN_PCM_BYTES = 32000          # the shared minimum decoded mono clip size
EMBEDDING_DIMS = 256           # Resemblyzer embedding width
SAMPLE_RATE = 32000            # the ffmpeg tap's signed mono 16-bit rate
# The frozen _serve assigns the tap rate to a local `sample_rate` and then
# never uses it: the pair-average halves it, and every windowing decision is
# expressed in the encoder's OWN rate, `resemblyzer.hparams.sampling_rate`
# (16000 Hz -- free_speakers.py:327 builds 32 000 samples of a 180-Hz test
# tone, i.e. exactly 2 s at that rate). The tap rate is preserved above for
# the caller; the embedding rate is what all the frozen divisions use.
EMBEDDING_RATE = 16000
WINDOW_SECONDS = 1.6           # one embedding window (free_speakers _serve)
WINDOW_STEP_SECONDS = 0.8      # consecutive windows are 50% overlapping
EMBEDDING_WINDOW = int(WINDOW_SECONDS * EMBEDDING_RATE)      # 25 600 samples
EMBEDDING_STEP = int(WINDOW_STEP_SECONDS * EMBEDDING_RATE)   # 12 800 samples
MIN_SEGMENT_SAMPLES = int(WINDOW_STEP_SECONDS * EMBEDDING_RATE)  # 0.8-s floor
VAD_RMS_FLOOR = 0.016          # a quieter window carries no speaker label

# Bounded running voice clustering (free_speakers.py VoiceClusters).
CLUSTER_THRESHOLD = 0.76       # conservative cosine similarity
CLUSTER_MAXIMUM = 4            # hard ceiling: beyond it an unknown voice is None
CLUSTER_AVERAGE_CAP = 8        # a centroid stops drifting after 8 samples
MAGNITUDE_FLOOR = 1e-6         # a silent/empty embedding is not a voice
CENTROID_FLOOR = 1e-9          # never divides by zero on a collapsed average

# Estimated turn shaping (free_speakers.py cluster_windows).
CLUSTER_WINDOW_LIMIT = 18       # at most 18 windows are ever clustered
CLUSTER_TURN_LIMIT = 30         # at most 30 turns are ever reported
ESTIMATED_HALF_SPAN = 0.4       # a 1.6-s embedding reads as a 0.8-s turn
TURN_MERGE_GAP = 0.15          # consecutive turns of one voice merge
CHANNEL_TEXT_LIMIT = 80         # the channel name sent to the worker

# Display-only sound-event labels (sound_event_captions.py).
SOUND_SOURCE = "AST AudioSet"          # the only accepted event source
SOUND_MIN_CONFIDENCE = 0.80            # a low-score event stays hidden
SOUND_MAX_TAGS = 2                     # at most two prefixes per caption
SOUND_EVENT_LIMIT = 5                  # at most five events are inspected
SOUND_LABELS_SOURCE = "AST AudioSet \u00b7 approximate clip"

SOUND_LABELS = {
    "en": {"music": "Music", "hum": "Humming", "applause": "Applause",
           "laughter": "Laughter", "noise": "Noise"},
    "de": {"music": "Musik", "hum": "Summen", "applause": "Applaus",
           "laughter": "Lachen", "noise": "Ger\u00e4usch"},
    "tr": {"music": "M\u00fczik", "hum": "M\u0131r\u0131ldanma",
           "applause": "Alk\u0131\u015f", "laughter": "G\u00fclme",
           "noise": "G\u00fcr\u00fclt\u00fc"},
    "fr": {"music": "Musique", "hum": "Fredonnement",
           "applause": "Applaudissements", "laughter": "Rires",
           "noise": "Bruit"},
}
VALID_SOUND_EVENTS = frozenset(SOUND_LABELS["en"])

# Measured AudioSet score mapping (audio_classifiers.py).
EVENT_LABEL_MAP = {
    "music": "music",
    "musical instrument": "music",
    "humming": "hum",
    "hum": "hum",
    "applause": "applause",
    "clapping": "applause",
    "laughter": "laughter",
    "laughing": "laughter",
    "white noise": "noise",
    "noise": "noise",
}
EVENT_SCORE_LIMIT = 60          # at most 60 raw classifier rows are read
EVENT_NAMES = ("music", "hum", "applause", "laughter", "noise")
ACOUSTIC_MODELS = {
    "sound": ("MIT/ast-finetuned-audioset-10-10-0.4593", "f826b80"),
    "voice": ("audeering/wav2vec2-large-robust-6-ft-age-gender", "a681b72"),
}

# Perceived voice category (audio_classifiers.py voice_prediction).
VOICE_TYPES = ("child", "female", "male")
CHILD_CONFIDENCE = 0.95         # a child label needs unusual evidence
OTHER_CONFIDENCE = 0.88
VOICE_MARGIN = 0.25             # the top two must be clearly separated
CHILD_AGE_LIMIT = 0.18          # the model's own adult boundary estimate
VOICE_SOURCE = "audEERING 6-layer (perceived voice, noncommercial)"

# Two-source acceptance (overlap_separation.py accept_two_transcripts).
TWO_VOICE_MIN_DURATION = 0.18   # real word timing, not a stray token
TWO_VOICE_SIMILARITY_LIMIT = 0.68   # near-identical transcripts are leakage
TWO_VOICE_OVERLAP_SECONDS = 0.2  # the sources must actually overlap in time
TWO_VOICE_WORD_CEILING = 60      # a word position is bounded to one clip
TWO_VOICE_WORD_LIMIT = 180       # at most 180 words are carried per voice
TWO_VOICE_TEXT_LIMIT = 900       # at most 900 characters per voice

# Frozen refusal messages, transcribed verbatim from the anchor files. They
# are the observable contract of the frozen workers: nothing is started, and
# nothing is guessed, when the optional models are absent.
NO_SPEAKER_MODEL = (
    "No token-free speaker model installed. Open Model Market \u2192 "
    "Speaker separation \u2192 Install public Resemblyzer.")
BAD_SPEAKER_PCM = "Invalid mono PCM broadcast audio"
NO_SEPARATOR_MODEL = "SepFormer model absent: install it explicitly"
BAD_SEPARATION_PCM = "Expected bounded s16le mono 32-kHz PCM"
NO_SOUND_MODEL = "Optional sound model not installed"
NO_VOICE_MODEL = "Optional voice model not installed"
BAD_ACOUSTIC_PCM = "Expected 32kHz mono s16le audio"
UNKNOWN_ACOUSTIC_KIND = "Unknown acoustic model"
UNKNOWN_SPEAKER_PROVIDER = "Unknown offline speaker provider"
BAD_RESULT_OBJECT = "Expected caption result object"
PROVISIONAL_VOICE_NOTE = (
    "Voice clusters are provisional; no reliable age/gender "
    "identification or persistent real-person identity.")
OVERLAP_MODEL = "SpeechBrain SepFormer-wsj02mix"
OVERLAP_NOTE = ("Two independent Whisper tracks; provisional A/B "
                "per clip, not verified speaker identity")
NO_OVERLAP_NOTE = ("Separation produced no TWO distinct, source-timed "
                   "transcripts; kept original mixed audio")
# The second provider the frozen _speaker_details accepts (speaker_market.py,
# 7821769…): an owner-installed, gated pyannote runtime, so offline it
# refuses with its own message before any PCM is inspected.
PYANNOTE_ABSENT = ("Opt-in pyannote Community-1 not installed in Model Market")
# The frozen except branch of the experimental-separation block, followed by
# str(exc)[:130] (captions.py, 7821769…).
OVERLAP_UNAVAILABLE = ("Experimental 2-voice separation unavailable; kept "
                       "original mixed audio: ")


def _clip_seconds(pcm_bytes: int) -> float:
    """The frozen ``_serve`` length relation: PCM bytes -> mono seconds.

    ``free_speakers._serve`` reads the payload as signed 16-bit samples
    (``len(pcm) // 2``) and then averages each pair into ONE encoder sample
    (``len(data) // 2``), so the reported duration is
    ``((len(pcm) // 2) // 2) / 16000`` — the encoder's own 16-kHz rate, not
    the 32-kHz ffmpeg tap rate. Integer division is preserved exactly: no
    rounding up, and no invented duration for a short clip.
    """
    return ((pcm_bytes // 2) // 2) / EMBEDDING_RATE


def decode_mono_wave(pcm):
    """The frozen ``_serve`` tap decode, without NumPy.

    ``np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.`` followed
    by ``(data[0::2] + data[1::2]) * 0.5``: the tap's mono 32-kHz stream is
    averaged in sample pairs into the encoder's single 16-kHz stream. The
    result is exactly the frozen waveform up to the frozen worker's float32
    rounding (this port accumulates in float64, a difference below one
    float32 ulp that the 0.016 RMS floor makes immaterial except for a
    contrived input sitting within 1e-7 of that floor).

    An ODD channel count cannot be broadcast by NumPy and the frozen worker
    therefore fails closed with an error response. This port fails closed
    the same way — no samples, hence no windows and no speaker labels —
    instead of inventing half a window.
    """
    if not isinstance(pcm, (bytes, bytearray, memoryview)):
        return []
    pcm = bytes(pcm)
    if len(pcm) < 4 or len(pcm) % 4:
        return []   # odd channel count: the frozen worker refuses it too
    samples = struct.unpack("<%dh" % (len(pcm) // 2), pcm)
    return [((left + right) * 0.5) / 32768.0
            for left, right in zip(samples[0::2], samples[1::2])]


def rms(segment) -> float:
    """The frozen VAD energy measure of ONE window.

    ``float(np.sqrt(np.mean(segment**2)))``. A non-numeric or non-finite
    sample is not a measurable signal, so it reads as silence (0.0) and the
    window is skipped: nothing is guessed about an unreadable clip.
    """
    if not isinstance(segment, (list, tuple)) or not segment:
        return 0.0
    total = 0.0
    for value in segment:
        if not isinstance(value, (int, float)) or not isfinite(value):
            return 0.0
        total += value * value
    return sqrt(total / len(segment))


def vad_ok(segment) -> bool:
    """The frozen ``_serve`` speech-energy gate.

    ``if float(np.sqrt(np.mean(segment**2))) < .016: continue`` — a window
    quieter than the frozen floor is never handed to the encoder, so music
    and silence can never receive a speaker ID.
    """
    return rms(segment) >= VAD_RMS_FLOOR


def scan_voice_windows(wave, seconds=None):
    """The frozen ``_serve`` window enumeration, minus the neural encoder.

    Returns ``[(start_s, end_s, segment)]`` for every window that passes the
    frozen 0.8-s minimum-length gate and the frozen 0.016 RMS gate, in the
    frozen order and under the frozen 18-window ceiling. The third element
    is the raw window the frozen worker would pass to
    ``encoder.embed_utterance``: this surface never computes an embedding, so
    a caller supplies it (synthetic in the offline suite) and feeds
    ``cluster_windows`` the resulting ``(start, end, 256-D vector)`` triples.
    """
    if not isinstance(wave, (list, tuple)):
        return []
    if seconds is None:
        seconds = len(wave) / EMBEDDING_RATE
    windows = []
    for start in range(0, max(1, len(wave) - EMBEDDING_WINDOW + 1),
                       EMBEDDING_STEP):
        segment = wave[start:start + EMBEDDING_WINDOW]
        if len(segment) < MIN_SEGMENT_SAMPLES:
            continue
        if not vad_ok(segment):
            continue
        windows.append((start / EMBEDDING_RATE,
                        min(seconds, (start + len(segment)) / EMBEDDING_RATE),
                        segment))
        if len(windows) >= CLUSTER_WINDOW_LIMIT:
            break
    return windows


# ---------------------------------------------------------------------------
# Voice clustering (exact port of free_speakers.VoiceClusters).
# ---------------------------------------------------------------------------
class VoiceClusters:
    """Bounded, per-channel running speaker centroids for short TV clips.

    Cosine similarity threshold is conservative, but still empirical. Never
    create confident labels based on the mere number of voices requested.
    """

    def __init__(self, threshold=CLUSTER_THRESHOLD, maximum=CLUSTER_MAXIMUM):
        self.threshold = threshold
        self.maximum = maximum
        self.centroids = []
        self.counts = []
        self.channel = None

    def reset(self, channel=None):
        self.centroids.clear()
        self.counts.clear()
        self.channel = channel

    def assign(self, embedding, channel=None):
        if channel != self.channel:
            self.reset(channel)
        try:
            vec = tuple(float(value) for value in embedding)
        except (TypeError, ValueError):
            return None
        if len(vec) != EMBEDDING_DIMS or not all(isfinite(v) for v in vec):
            return None
        magnitude = sqrt(sum(v * v for v in vec))
        if magnitude < MAGNITUDE_FLOOR:
            return None
        vec = tuple(v / magnitude for v in vec)
        if not self.centroids:
            self.centroids.append(vec)
            self.counts.append(1)
            return 0
        similarities = [
            sum(v * u for v, u in zip(vec, center))
            for center in self.centroids]
        best = max(range(len(similarities)),
                   key=lambda i: similarities[i])
        if similarities[best] < self.threshold:
            if len(self.centroids) >= self.maximum:
                return None   # unknown voice; never coerce into wrong identity
            self.centroids.append(vec)
            self.counts.append(1)
            return len(self.centroids) - 1
        count = self.counts[best]
        averaged = [u * min(count, CLUSTER_AVERAGE_CAP) + v
                    for u, v in zip(self.centroids[best], vec)]
        length = sqrt(sum(v * v for v in averaged))
        self.centroids[best] = tuple(v / max(length, CENTROID_FLOOR)
                                     for v in averaged)
        self.counts[best] = count + 1
        return best


def cluster_windows(windows, tracker, channel, max_seconds):
    """Convert (start,end,256D embedding) windows into non-overlap labels."""
    result = []
    for start, end, vector in windows[:CLUSTER_WINDOW_LIMIT]:
        if (not isinstance(start, (int, float)) or
                not isinstance(end, (int, float)) or
                not 0 <= start < end <= max_seconds + .01):
            continue
        index = tracker.assign(vector, channel)
        if index is None:
            continue
        # Consecutive overlapping 1.6-s embeddings are read as 0.8-s
        # *estimated* windows. This is NOT a word-level speech boundary.
        middle = (start + end) / 2
        first = max(0.0, middle - ESTIMATED_HALF_SPAN)
        last = min(max_seconds, middle + ESTIMATED_HALF_SPAN)
        if result and result[-1]["id"] == f"SPEAKER_{index:02d}" and (
                first - result[-1]["end"] <= TURN_MERGE_GAP):
            result[-1]["end"] = round(last, 3)
        else:
            result.append({"start": round(first, 3), "end": round(last, 3),
                           "id": f"SPEAKER_{index:02d}"})
    return result[:CLUSTER_TURN_LIMIT]


# ---------------------------------------------------------------------------
# Frozen worker gates (transcribed, never started).
# ---------------------------------------------------------------------------
def speaker_pcm_ok(pcm) -> bool:
    """The frozen live-caption audio gate of ``free_speakers``/``audio``."""
    return (isinstance(pcm, bytes)
            and MIN_PCM_BYTES <= len(pcm) <= MAX_PCM_BYTES
            and not len(pcm) % 2)


def speaker_pcm_gate(pcm):
    """Return ``pcm`` or raise the frozen ``free_speakers`` refusal.

    The frozen ``_FreeWorker.diarize`` raises this ValueError for a payload
    that is not bounded mono 32-kHz s16le PCM, before any model runs.
    """
    if not speaker_pcm_ok(pcm):
        raise ValueError(BAD_SPEAKER_PCM)
    return pcm


def separation_pcm_gate(pcm):
    """Return ``pcm`` or raise the frozen ``overlap_separation`` refusal."""
    if (not isinstance(pcm, bytes)
            or not MIN_PCM_BYTES <= len(pcm) <= MAX_PCM_BYTES
            or len(pcm) % 2):
        raise ValueError(BAD_SEPARATION_PCM)
    return pcm


def acoustic_pcm_gate(pcm):
    """Return ``pcm`` or raise the frozen ``audio_classifiers`` refusal."""
    if (not isinstance(pcm, bytes)
            or not MIN_PCM_BYTES <= len(pcm) <= MAX_PCM_BYTES
            or len(pcm) % 2):
        raise ValueError(BAD_ACOUSTIC_PCM)
    return pcm


def acoustic_model_dir(kind, root):
    """The frozen ``AudioLabels.model_dir`` folder decision (pure).

    The frozen method builds ``Path(root or ROOT).expanduser() / folder``;
    ``expanduser`` is preserved so the returned folder is the frozen one.
    The decision is pure: no directory is created, read or listed here.
    """
    if kind not in ACOUSTIC_MODELS:
        raise ValueError(UNKNOWN_ACOUSTIC_KIND)
    # The frozen AudioLabels keeps its own default root, so a missing root
    # falls back to it exactly as the frozen ``Path(root or ROOT)`` does.
    root = root or (Path.home() / ".local/share/tihulu-tv-center/" /
                    "audio-label-classifiers")
    return Path(root).expanduser() / ("sound-events" if kind == "sound"
                                      else "voice-types")


def speaker_provider(provider) -> str:
    """The frozen ``_speaker_details`` provider decision."""
    if provider not in ("resemblyzer", "pyannote"):
        raise ValueError(UNKNOWN_SPEAKER_PROVIDER)
    return provider


def diarize_with_pyannote(pcm):
    """Offline mirror of the frozen ``speaker_market.diarize_pcm``.

    The pyannote route is the second provider the frozen ``_speaker_details``
    accepts. Its runtime is a gated, owner-installed Hugging Face model, so
    offline it refuses with its own message for EVERY payload: the frozen
    worker checks ``status()["installed"]`` before it looks at the PCM, and
    no token, download or inference happens here either.
    """
    raise RuntimeError(PYANNOTE_ABSENT)


def diarize_clip(pcm, channel=None):
    """Offline mirror of the frozen ``free_speakers.diarize_pcm``.

    Without a verified, owner-installed voice model the frozen worker refuses
    with this message; nothing is downloaded, started or guessed here either.
    The same refusal is returned for every payload, exactly as the frozen
    worker cannot reach its own PCM check without an installed model.
    """
    raise RuntimeError(NO_SPEAKER_MODEL)


def detect_sound_events(pcm):
    """Offline mirror of the frozen ``audio_classifiers.detect_sound_events``.

    Invalid PCM raises the frozen gate message; otherwise the frozen worker
    refuses because its optional model is not installed. No event is ever
    fabricated from an empty or silent clip.
    """
    acoustic_pcm_gate(pcm)
    raise RuntimeError(NO_SOUND_MODEL)


def detect_voice_type(pcm):
    """Offline mirror of the frozen ``audio_classifiers.detect_voice_type``."""
    acoustic_pcm_gate(pcm)
    raise RuntimeError(NO_VOICE_MODEL)


def separate_tracks(pcm):
    """Offline mirror of the frozen ``overlap_separation.separate_pcm``."""
    separation_pcm_gate(pcm)
    raise RuntimeError(NO_SEPARATOR_MODEL)


# ---------------------------------------------------------------------------
# Measured-score contracts (exact ports).
# ---------------------------------------------------------------------------
def classify_event_scores(pairs):
    """Map ACTUAL AudioSet classifier scores, never pitch or silence guesses."""
    outputs = {}
    if not isinstance(pairs, list):
        return []
    for item in pairs[:EVENT_SCORE_LIMIT]:
        if not isinstance(item, dict):
            continue
        raw = str(item.get("label", "")).casefold().strip()
        score = item.get("confidence")
        if not isinstance(score, (int, float)) or not 0.0 <= score <= 1.0:
            continue
        kind = EVENT_LABEL_MAP.get(raw)
        if kind and score >= SOUND_MIN_CONFIDENCE:
            outputs[kind] = max(score, outputs.get(kind, 0.0))
    return [{"type": key, "confidence": score, "source": SOUND_SOURCE}
            for key, score in sorted(outputs.items(),
                                     key=lambda item: -item[1])[:SOUND_MAX_TAGS]]


def voice_prediction(probabilities, age_score=None):
    """Conservative perceived acoustic type, never verified age or gender.

    A short adult/female narration clip can be mistaken for a child. A child
    label needs unusually strong evidence and must not contradict the same
    model's independent approximate age estimate. With doubt, show no label.
    """
    if (not isinstance(probabilities, list) or len(probabilities) != 3 or
            any(not isinstance(v, (float, int)) or v < 0 or v > 1
                for v in probabilities)):
        return None
    ranked = sorted((float(v) for v in probabilities), reverse=True)
    score = ranked[0]
    kind = VOICE_TYPES[probabilities.index(max(probabilities))]
    if (score < (CHILD_CONFIDENCE if kind == "child" else OTHER_CONFIDENCE) or
            score - ranked[1] < VOICE_MARGIN):
        return None
    if (kind == "child" and age_score is not None and
            (not isinstance(age_score, (float, int)) or
             not 0 <= age_score <= 1 or age_score >= CHILD_AGE_LIMIT)):
        # 0.18 is roughly the model's adult-boundary estimate, not a
        # scientific age determination. Reject contradictions only.
        return None
    return {"voice_type": kind, "voice_type_confidence": score,
            "voice_type_source": VOICE_SOURCE}


# ---------------------------------------------------------------------------
# Display-only decoration (exact ports of sound_event_captions.py).
# ---------------------------------------------------------------------------
def sound_prefix(events, language: str = "en") -> str:
    if not isinstance(events, list):
        return ""
    dictionary = SOUND_LABELS.get(str(language or "en").lower(),
                                  SOUND_LABELS["en"])
    names = []
    for row in events[:SOUND_EVENT_LIMIT]:
        if not isinstance(row, dict):
            continue
        kind, confidence = row.get("type"), row.get("confidence")
        if (kind not in VALID_SOUND_EVENTS or
                type(confidence) not in (float, int) or
                not SOUND_MIN_CONFIDENCE <= confidence <= 1.0 or
                row.get("source") != SOUND_SOURCE or kind in names):
            continue
        names.append(kind)
        if len(names) == SOUND_MAX_TAGS:
            break
    return " ".join("[" + dictionary[kind] + "]" for kind in names)


def decorate_caption(text: str, events, language: str) -> str:
    """Never replace, truncate, translate or remove genuine recognized words."""
    if not isinstance(text, str):
        return ""
    prefix = sound_prefix(events, language)
    if not prefix:
        return text
    # This helper is used by native Radio as a display-only text:
    # the acoustic tag is a separate row, never the first spoken word.
    return prefix + ("\n" + text if text else "")


def decorate_result(result: dict, enabled: bool) -> dict:
    """Attach optional display-only acoustic lines, NEVER rewrite speech.

    Whisper original, translated text, source and measured word positions
    remain byte-for-byte unchanged. In particular an acoustic event alone
    must not masquerade as an ASR transcript or be submitted for translation.
    """
    if not isinstance(result, dict):
        raise ValueError(BAD_RESULT_OBJECT)
    output = dict(result)
    if not enabled:
        return output
    events = result.get("sound_events") or []
    if not events:
        return output
    source_language = result.get("source_language") or "en"
    labels = {"original": sound_prefix(events, source_language),
              "translations": {
                  lang: sound_prefix(events, lang)
                  for lang in (result.get("target_languages") or
                               tuple((result.get("translations") or
                                      {}).keys()))
                  if sound_prefix(events, lang)}}
    if not labels["original"] and not labels["translations"]:
        return output
    output["sound_event_lines"] = labels
    output["sound_event_only"] = not bool(
        str(result.get("original") or "").strip())
    output["sound_labels_source"] = SOUND_LABELS_SOURCE
    # Do not modify original, translations, translated, source, words,
    # or word_timing_source. Native render places labels on another line.
    return output


# ---------------------------------------------------------------------------
# Two-source acceptance (exact port of overlap_separation.py).
# ---------------------------------------------------------------------------
def accept_two_transcripts(results):
    """Require ACTUALLY distinct, source-timed ASR outputs before 2-line UI.

    The separator emits two tracks even on a *single* voice; leakage and
    ASR hallucinations must not become a fabricated second speaker.
    """
    if not isinstance(results, (tuple, list)) or len(results) != 2:
        return None
    cleaned = []
    for i, item in enumerate(results):
        if not isinstance(item, dict):
            return None
        text = item.get("text")
        words = item.get("words")
        if (not isinstance(text, str) or not text.strip() or
                not isinstance(words, list)):
            return None
        valid = [w for w in words if isinstance(w, dict)
                 and isinstance(w.get("text"), str)
                 and isinstance(w.get("start"), (int, float))
                 and isinstance(w.get("end"), (int, float))
                 and 0 <= w["start"] <= w["end"] <= TWO_VOICE_WORD_CEILING]
        # One-word interruptions such as "Merhaba!" can be genuine when
        # the OTHER channel has a longer independent phrase. Require real
        # word timing, sufficient duration and distinct transcripts below.
        if (not valid or
                (len(valid) == 1 and len(valid[0]["text"].strip()) < 3) or
                float(valid[-1]["end"]) - float(valid[0]["start"])
                < TWO_VOICE_MIN_DURATION or
                not isinstance(item.get("language"), str)):
            return None
        cleaned.append({"speaker_index": i + 1,
                        "speaker_label": f"[Voice {i + 1} \u00b7 provisional]",
                        "original": text[:TWO_VOICE_TEXT_LIMIT].strip(),
                        "source_language": item["language"],
                        "words": valid[:TWO_VOICE_WORD_LIMIT],
                        "translations": {},
                        "first_word_s": float(valid[0]["start"])})
    norm = lambda t: " ".join(t.casefold().split())
    if SequenceMatcher(None, norm(cleaned[0]["original"]),
                       norm(cleaned[1]["original"])).ratio() > \
            TWO_VOICE_SIMILARITY_LIMIT:
        return None
    if all(len(part["words"]) == 1 for part in cleaned):
        return None  # too little evidence: two standalone ASR tokens
    a_start, a_end = (cleaned[0]["words"][0]["start"],
                      cleaned[0]["words"][-1]["end"])
    b_start, b_end = (cleaned[1]["words"][0]["start"],
                      cleaned[1]["words"][-1]["end"])
    if min(a_end, b_end) - max(a_start, b_start) < TWO_VOICE_OVERLAP_SECONDS:
        # Sources do not actually overlap in time. Ordinary speaker
        # diarization, NOT two-source simultaneous captions, handles them.
        return None
    cleaned.sort(key=lambda item: (item["first_word_s"], item["speaker_index"]))
    return cleaned


# ---------------------------------------------------------------------------
# Composition: the frozen optional speaker/sound decoration order.
# ---------------------------------------------------------------------------
class SpeakerSoundSurface:
    """Bounded offline mirror of the frozen optional speaker/sound path.

    Frozen order (``tv_center/captions.py`` ``_speaker_details`` and
    ``kaffeine_next/captions_overlay.py:803`` ``decorate_result``):

    1. real ASR text first — a silent or rejected result never triggers
       diarization;
    2. optional speaker clustering of the decoded clip. Offline the frozen
       worker REFUSES (no verified model installed); that refusal is what is
       reported, exactly as the frozen ``_speaker_details`` records it in
       ``diagnostics["speaker_error"]``. Turns are only ever carried when a
       caller supplies them (``turns=``), i.e. when a verified model actually
       ran elsewhere;
    3. optional display-only sound-event lines attached AFTER the speech text,
       never instead of it;
    4. the perceived-voice category is skipped on the experimental two-source
       path (``show_voice_types and not overlap_separation``).

    Diagnostics keys are the frozen ones, so an owner sees the same
    provisional/absent reporting either way. No model, subprocess, network,
    tuner or owner file is started or read anywhere in this class.
    """

    def __init__(self, *, channel="", speaker_enabled=False,
                 show_sound_events=False, show_voice_types=False,
                 overlap_separation=False, provider="resemblyzer"):
        self.speaker_enabled = speaker_enabled
        self.show_sound_events = show_sound_events
        self.show_voice_types = show_voice_types
        self.overlap_separation = overlap_separation
        self.channel = str(channel or "")[:CHANNEL_TEXT_LIMIT]
        # The frozen _speaker_details validates the provider INSIDE its try
        # block, so an unknown provider is reported in diagnostics rather
        # than raised at construction. The raw value is kept for that.
        self.provider = provider

    def clip_seconds(self, pcm) -> float:
        """The frozen ``_serve`` duration of a decoded mono clip."""
        if not isinstance(pcm, (bytes, bytearray)):
            return 0.0
        return _clip_seconds(len(pcm))

    def turn_labels(self, windows, pcm_bytes):
        """The frozen ``cluster_windows`` decision under the frozen caps.

        This is the clustering CONTRACT harness, not a model: the windows are
        caller-supplied ``(start, end, 256-D embedding)`` evidence (synthetic
        here), no embedding is ever computed and no audio is read. It exists
        so the ported contract can be exercised end to end offline.
        """
        return cluster_windows(windows, VoiceClusters(), self.channel,
                               _clip_seconds(pcm_bytes))

    def sound_lines(self, result):
        """Attach the optional display-only acoustic lines (frozen gate)."""
        return decorate_result(result, self.show_sound_events)

    def diarize(self, pcm=b"", turns=None):
        """The frozen ``_speaker_details`` provider dispatch, offline.

        ``provider == "resemblyzer"`` refuses with the free_speakers message,
        ``provider == "pyannote"`` refuses with the speaker_market message,
        and anything else raises the frozen unknown-provider ValueError. The
        payload is irrelevant for both refusals: the frozen workers check the
        installed model before they look at the PCM. ``turns`` lets a caller
        report the turns a verified model produced on its own machine.
        """
        if self.provider == "resemblyzer":
            return turns if turns is not None else diarize_clip(pcm)
        if self.provider == "pyannote":
            return turns if turns is not None else diarize_with_pyannote(pcm)
        raise ValueError(UNKNOWN_SPEAKER_PROVIDER)

    def overlap_lines(self, recognized, diagnostics=None):
        """The frozen experimental two-source decision (``voices``/notes).

        Frozen order (``captions.py``, ``7821769…``): separate ONE clip,
        recognize each track with an INDEPENDENT ASR call, then accept a
        second caption line only when ``accept_two_transcripts`` sees two
        distinct, source-timed transcripts. ``recognized`` is therefore a
        pair of caller-supplied transcripts (the separation and the two ASR
        calls are not portable surfaces); on acceptance the frozen diagnostics
        keys are recorded, and on rejection the mixed-audio note is. Nothing
        is separated and no speaker is fabricated.
        """
        if diagnostics is None:
            diagnostics = {}
        voices = accept_two_transcripts(recognized)
        if voices:
            diagnostics["overlap_lines"] = voices
            diagnostics["overlap_model"] = OVERLAP_MODEL
            diagnostics["overlap_note"] = OVERLAP_NOTE
        else:
            diagnostics["overlap_note"] = NO_OVERLAP_NOTE
        return voices

    def separate_overlap(self, pcm, diagnostics=None):
        """The frozen experimental-separation refusal note, verbatim.

        ``captions.py`` wraps the whole two-source block in a try/except and
        records ``"Experimental 2-voice separation unavailable; kept original
        mixed audio: " + str(exc)[:130]`` when the SepFormer worker refuses.
        Offline it always refuses, so that is the note an owner sees. No
        clip is separated and no second track is invented here.
        """
        if diagnostics is None:
            diagnostics = {}
        try:
            separate_tracks(pcm)
        except (RuntimeError, ValueError, OSError, TimeoutError) as exc:
            diagnostics["overlap_note"] = (OVERLAP_UNAVAILABLE +
                                           str(exc)[:130])
        return diagnostics.get("overlap_note")

    def annotate(self, *, transcript, turns=None, events=(), probabilities=None,
                 age_score=None, language="en", diagnostics=None):
        """Annotate ONE synthetic caption decision, in the frozen order.

        Returns ``{"text": transcript, "speaker_turns": [...],
        "sound_event_lines": {...} | None, "voice_type": {...} | None,
        "diagnostics": {...}}``. No audio, model, network or owner file is
        touched: every input is caller-supplied.
        """
        if diagnostics is None:
            diagnostics = {}
        answer = {"text": transcript, "speaker_turns": None,
                  "sound_event_lines": None, "voice_type": None,
                  "diagnostics": diagnostics}
        # (1) ASR text exists. A silent or rejected result never triggers
        # diarization, and it never claims a speaker identity either.
        if not transcript:
            return answer
        if self.speaker_enabled:
            try:
                # Offline the frozen worker refuses; the caller may still
                # report turns a verified model produced on its own machine.
                turns = self.diarize(b"", turns)
                diagnostics["speaker_turns"] = turns
                diagnostics["speaker_engine"] = self.provider
                diagnostics["speaker_note"] = PROVISIONAL_VOICE_NOTE
                answer["speaker_turns"] = turns
            except (ImportError, RuntimeError, OSError, ValueError,
                    TimeoutError) as exc:
                diagnostics["speaker_error"] = str(exc)[:180]
        # (2) Optional display-only sound-event lines, attached after speech.
        result = {"original": transcript, "sound_events": list(events),
                 "source_language": language or "en",
                 "target_languages": []}
        decorated = self.sound_lines(result)
        if "sound_event_lines" in decorated:
            answer["sound_event_lines"] = decorated["sound_event_lines"]
        # (3) The perceived-voice category is independent of ASR and is
        # skipped on the experimental two-source path. The frozen worker
        # refuses offline, so a caller supplies the measured probabilities the
        # real model returned and the SAME conservative decision applies.
        if self.show_voice_types and not self.overlap_separation:
            category = voice_prediction(probabilities, age_score=age_score)
            if category:
                diagnostics["voice_type_candidate"] = category
                answer["voice_type"] = category
        return answer