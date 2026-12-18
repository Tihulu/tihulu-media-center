#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline ASR singing / dialogue-variant conditioning contracts (candidate
for ``asr.singing``: opt-in singing or dialogue ASR input, no separation).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's opt-in spoken-dialogue focus. It reproduces the observable
behaviour of the frozen anchor, decision for decision and string for string,
on caller-supplied SYNTHETIC flags only:

* ``tv_center/speech_focus.py`` (``7821769…``, line 22)
  ``ffmpeg_audio_filter`` — the reversible ASR-input-only conditioning
  fragment: a dialogue-band filter is spliced into the private ASR PCM
  decode ONLY when the caller asked for dialogue priority and did NOT ask
  for music transcription. A caller attempting both gets the existing
  singing behaviour rather than silent model changes, and a non-boolean
  preference is refused instead of being coerced;
* ``tv_center/speech_focus.py`` (``7821769…``, line 33)
  ``whisper_vad_settings`` — the bounded Silero VAD sensitivity choice for
  dialogue mixed with music: music transcription disables the VAD filter
  outright (singing is not dialogue), dialogue priority tightens every
  threshold, and the untouched default profile is returned otherwise. The
  three profiles are the complete bounded choice set.

``ASRDecodeVariant`` composes the two contracts exactly as the frozen
callers splice them into their own commands:

* the frozen CUDA worker (``cuda_faster_whisper.py``, ``7821769…``, line
  370 area) derives ``dialogue_priority = bool(request.get(
  "speech_priority")) and not bool(request.get("music_mode"))`` from the
  caller's JSON request and feeds it to ``whisper_vad_settings``;
* the frozen CPU path (``captions.py``, ``7821769…``, line 223 area)
  splices ``ffmpeg_audio_filter`` into the ffmpeg argv of the private ASR
  decode and records the conditioning note in its diagnostics dict.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Both functions are exact ports
  of the frozen anchor: identical filter string, identical guard clauses,
  identical ValueError, identical VAD profiles, identical caller-side
  derivations. The offline suite proves this by running the frozen blob
  and this module on the SAME synthetic input and comparing outputs.
* **Synthetic input only.** No audio, PCM file, ffmpeg process, Whisper
  model, GPU, Qt, HOME, network, installation or owner data is read,
  started or required: the flags are plain caller-supplied booleans (or a
  caller-supplied request-like object/dict of them) and the ffmpeg fragment
  is returned for the caller's own command line.
* **Nothing is invented, downloaded or separated.** The conditioning string
  is the frozen constant using ffmpeg's common built-in filters only; no
  second model, download or tuner is ever required, and — like the frozen
  anchor — this surface cannot guarantee speech/music separation: both can
  occupy the same frequencies. The returned note says so.
* **Bounded.** ``whisper_vad_settings`` has exactly three frozen profiles
  and ``DIALOGUE_FILTER`` is one frozen string; neither is a tunable.
* **Standard library only**, no imports outside it, and no import of the
  protected snapshot at runtime: the frozen blob is a TEST reference, never
  a runtime dependency.

This is an offline contract surface. It is NOT the live DVB/Whisper ASR
pipeline, NOT an ASR accuracy claim and NOT a music separation claim: real
broadcast audio, real Whisper VAD behaviour and real singing transcripts
remain separate owner-authorized acceptance gates.
"""
from __future__ import annotations

# Frozen dialogue-band conditioning for mixed dialogue + soundtrack
# (speech_focus.py, 7821769…, line 14). Moderate speech-band conditioning
# using ffmpeg's common built-in filters only: no special Python/GPU
# package, no tempo-changing or noncausal temporal enhancement, so the
# captured clip's approximate timebase is preserved for subtitle
# scheduling. It is a CONSTANT, not a tunable.
DIALOGUE_FILTER = (
    "highpass=f=140,"
    "lowpass=f=5200,"
    "equalizer=f=2000:width_type=h:width=1300:g=2.5,"
    "acompressor=threshold=0.10:ratio=2:attack=15:release=125"
)

# The frozen CPU-path diagnostics note (captions.py, 7821769…): the
# conditioning is ASR-input-only and is explicitly NOT music/source
# separation. Repeated here verbatim so the offline surface can reproduce
# the caller's diagnostics dict without importing the frozen caller.
CONDITIONING_NOTE = ("Gentle dialogue-band ASR conditioning; TV audio "
                     "unchanged. This is not music/source separation.")


def ffmpeg_audio_filter(*, speech_priority=False, music_transcription=False):
    """Return the optional audio-filter argv fragment for private ASR PCM.

    Exact offline port of the frozen ``ffmpeg_audio_filter``
    (speech_focus.py, ``7821769…``, line 22): an empty tuple (no ``-af``
    argument at all) unless the caller asked for dialogue priority AND did
    not ask for music transcription. Both preferences must be real booleans;
    anything else is refused with the frozen ValueError instead of being
    truthiness-coerced into a silent behaviour change.
    """
    if type(speech_priority) is not bool or type(music_transcription) is not bool:
        raise ValueError("Speech focus and singing preferences must be booleans")
    # Singing mode and dialogue mode are different. A caller attempting both
    # gets the existing singing behavior rather than silent model changes.
    if not speech_priority or music_transcription:
        return ()
    return ("-af", DIALOGUE_FILTER)


def whisper_vad_settings(*, speech_priority=False, music_transcription=False):
    """Return the bounded Silero VAD sensitivity choice for dialogue+music.

    Exact offline port of the frozen ``whisper_vad_settings``
    (speech_focus.py, ``7821769…``, line 33): music transcription disables
    the VAD filter outright (``vad_parameters`` is ``None``, not a relaxed
    threshold), dialogue priority tightens every duration and the speech
    probability threshold, and the untouched default profile is returned
    otherwise. Unlike the ffmpeg fragment, this port does NOT re-validate
    the flags: the frozen function does not, and its truthiness behaviour
    is part of the preserved contract.
    """
    if music_transcription:
        return {"vad_filter": False, "vad_parameters": None}
    if speech_priority:
        return {"vad_filter": True,
                "vad_parameters": {
                    "threshold": 0.35,
                    "min_speech_duration_ms": 230,
                    "min_silence_duration_ms": 450,
                    "speech_pad_ms": 200}}
    return {"vad_filter": True,
            "vad_parameters": {
                "threshold": 0.52,
                "min_speech_duration_ms": 350,
                "min_silence_duration_ms": 450,
                "speech_pad_ms": 180}}


def _request_flag(request, name):
    """One caller-supplied flag lookup, or ``None`` when it is absent.

    The frozen CUDA worker reads its flags from a JSON-decoded request dict
    (``request.get(name)``); a caller-supplied object exposing the same
    names as attributes is the identical lookup on synthetic input. A
    missing flag is ``None`` for both shapes, exactly like the frozen
    ``request.get`` call, and is coerced by the caller-side ``bool()``.
    """
    getter = getattr(request, "get", None)
    if callable(getter):
        return getter(name)
    return getattr(request, name, None)


class ASRDecodeVariant:
    """Offline mirror of the frozen caller-side singing/dialogue derivation.

    One instance describes ONE ASR decode request, driven by a
    caller-supplied synthetic request (a mapping with ``get`` or an object
    with the frozen flag names as attributes)::

        {"speech_priority": True, "music_mode": False}

    The two frozen call wirings are reproduced exactly and never mixed up:

    * ``vad_settings()`` is the frozen CUDA splice: the request's own
      ``music_mode`` flag and the DERIVED ``dialogue_priority``
      (``bool(speech_priority) and not bool(music_mode)``) are what the
      frozen worker passes to ``whisper_vad_settings`` — a caller that
      asked for both priority and music gets the disabled singing VAD,
      never a silent model change;
    * ``cpu_audio_filter()`` is the frozen CPU splice: the request's own
      ``speech_priority`` and ``music_transcription`` booleans go straight
      to ``ffmpeg_audio_filter`` (the caller builds its kwargs from the
      frozen flags, so both-True still yields no filter — the singing
      behaviour wins, as the frozen comment requires);
    * ``diagnostics()`` is the frozen CPU-path diagnostics pair:
      ``speech_priority`` records whether a fragment is spliced at all and
      ``speech_priority_note`` carries the frozen "not music/source
      separation" note only when it is.

    Nothing here starts ffmpeg, loads a model or touches audio: the
    fragment and the settings are returned for the caller to splice into
    its own command, and the request object is never modified.
    """

    def __init__(self, request):
        self.request = request

    def music_transcription(self):
        """The request's singing preference as the frozen caller coerces it."""
        return bool(_request_flag(self.request, "music_mode"))

    def dialogue_priority(self):
        """The frozen CUDA derivation: priority and never music together."""
        return (bool(_request_flag(self.request, "speech_priority"))
                and not self.music_transcription())

    def vad_settings(self):
        """The frozen CUDA splice into ``model.transcribe(**vad)``."""
        return whisper_vad_settings(
            speech_priority=self.dialogue_priority(),
            music_transcription=self.music_transcription())

    def cpu_audio_filter(self):
        """The frozen CPU splice into the private ffmpeg PCM decode argv."""
        return ffmpeg_audio_filter(
            speech_priority=bool(
                _request_flag(self.request, "speech_priority")),
            music_transcription=self.music_transcription())

    def diagnostics(self):
        """The frozen CPU-path diagnostics keys, note included."""
        fragment = self.cpu_audio_filter()
        return {"speech_priority": bool(fragment),
                "speech_priority_note": (CONDITIONING_NOTE if fragment
                                         else None)}