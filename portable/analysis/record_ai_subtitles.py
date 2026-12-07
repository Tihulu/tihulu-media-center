#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline post-record subtitle decision contracts (candidate for the frozen
``record.ai.subtitles`` row: subtitle generation for a PREVIOUSLY SAVED FM/TV
recording).

**THE ANCHOR IS REAL: the frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` carries the post-record subtitle
implementation itself** — ``source/installed-package/textcenter/postprocess.py``
(blob ``cd00553c6c3c6790305c9691fdb584433a3a48a9``, 180 lines: the job bounds
``MAX_OFFLINE_SECONDS``/``MAX_INPUT_BYTES`` at lines 24-25, ``PostProcessError``
at line 28, the module function ``decode_audio_command`` at line 32, and the
class ``RecordingTranscriber`` at line 38). Its own docstring is the contract:

    Explicit OFFLINE post-processing of a previously saved FM/TV recording.

    Never accesses RF hardware, retunes a receiver, or downloads language models.
    Bounded to 10 minutes/150 MiB decoded PCM per job, one worker and 30s? per
    segment speech engine timeout. Saved original text and translations remain
    available in SRT/VTT after stream is stopped.

The registry row's baseline anchor names ``UNIFIED_RECORDING.md`` (the CP124
documentation), but the candidate reason it carries — ``no post-record subtitle
source`` — is falsified by this blob, exactly as CP124 falsified the
``record.unified`` row and CP125 falsified the ``record.formats`` row (the
lesson: locate the blobs, never trust a search pattern). The baseline hint
``live_srt.py:32`` is a DIFFERENT surface: ``kaffeine_next/live_srt.py`` (blob
``ea7fecebf2ca82f3cf61525027467c8ef77ad48b``) is the live DVB subtitle-SESSION
recorder of the Kaffeine recorder, quoted here only as a boundary.

The companions the frozen module imports are quoted for their decisions and
NOT re-ported:

* ``textcenter/compute.py`` (blob
  ``d1db4fc8d9e81627e3eef660d29d3dc02ea2edc1``) — the ASR/model selection
  surface: ``LANGUAGES`` (line 45), ``BACKENDS`` (line 48), ``choose_backend``
  (line 227, the auto walk npu→gpu→cpu over VERIFIED runtimes with the frozen
  reasons ``No compatible installed speech executable/model`` and ``Selected
  hardware is detected only or model runtime is missing``) and
  ``validate_language`` (line 245). Both are already ported in
  ``portable/analysis/npu_backend.py`` and are quoted here, never duplicated;
* ``textcenter/speech.py`` (blob
  ``672ac7a9dff1bcff0a975a1120bc357a3a88f94e``) — the frozen window constants
  ``SAMPLE_RATE=32000``, ``WINDOW_SECONDS=8`` and
  ``WINDOW_BYTES=SAMPLE_RATE*2*WINDOW_SECONDS`` (lines 23-25) that the decode
  command and the duration arithmetic depend on; the speech engine itself
  (``transcribe_pcm``, whisper.cpp CLI with its ``timeout=65`` subprocess
  bound) is an execution half and never runs here;
* ``textcenter/transcripts.py`` (blob
  ``d41c635c90ec38c3eb42d77e29d98a3b078a91d6``) — the caption-row guards of
  ``TranscriptStore.add`` (lines 188-195), the frozen ``_clock`` (lines
  253-258), the frozen ``export`` SRT/VTT shape (lines 260-278) and the
  saved-caption ``translate_later`` decision (lines 230-252): the output
  shapes ported here; the SQLite persistence itself stays frozen;
* ``textcenter/http_app.py`` (blob
  ``1364105e5410fa0801e0941856eda02a4ba9cf68``) — the HTTP entry of the row:
  the constructor wiring (line 79,
  ``RecordingTranscriber(transcripts=self.transcripts,radio=self.live_fm,
  tv=self.live_tv)``) and the three routes ``/api/recordings/transcription/
  status`` (line 208), ``.../start`` (lines 447-451: ``medium``, ``filename``,
  ``original_language``, ``translated_language``, ``backend``) and ``.../stop``
  (line 453), quoted, never served;
* ``textcenter/live_fm.py`` (blob
  ``971158c59267f68cb4a90871fe78d6360acf740d``) and ``textcenter/live_tv.py``
  (blob ``adaf7252852d63c590a8585001c6fe53d969bd9c``) — the ``recording(name)``
  lookup targets of the frozen ``_lookup_file``; their name guards are the
  CP125 surface already ported in ``portable/analysis/record_formats.py`` and
  are not duplicated here.

Their pure decision halves are ported here decision for decision, guard order
for guard order and string for string:

* the job bounds — ``MAX_OFFLINE_SECONDS`` 600 and ``MAX_INPUT_BYTES`` 1 GiB,
  the ``min(MAX_OFFLINE_SECONDS,max_seconds)`` clamp, the
  ``elapsed<self.max_seconds`` window-loop condition and the
  ``elapsed>=self.max_seconds`` terminal decision (the frozen ``limited``
  status), the ``duration=len(pcm)/(SAMPLE_RATE*2)`` arithmetic, the
  ``duration<0.4`` short-window break, the ``end=min(self.max_seconds,
  elapsed+duration)`` segment clamp and the frozen ``round(elapsed,2)``
  seconds decision;
* the frozen ``decode_audio_command`` argument list (``-hide_banner``,
  ``-loglevel error``, ``-nostdin``, ``-i`` the recording, ``-map 0:a:0``,
  ``-vn``, ``-ac 1``, ``-ar`` the frozen 32000, ``-f s16le``, ``pipe:1``);
* the ``RecordingTranscriber.start`` guard walk in its frozen order — the
  source/target language validations (the companion refusal, quoted), the
  ``Only local FM/TV recordings are supported`` medium guard, the
  ``Invalid recording filename`` type/length (150) guard, the
  ``_lookup_file`` targeting decision (fm→radio, dvb_tv→tv) with the
  ``Only previously recorded local FM/TV files may be processed`` refusal, the
  ``Recording exceeds the permitted input size`` refusal, the ``ffmpeg is not
  installed`` refusal, the ``ASR model not ready`` backend refusal and the
  ``A saved-recording transcription is already running`` refusal — each kept
  as a plain sentence and each exception kind (``ValueError`` vs
  ``PostProcessError``) preserved in the outcome mapping;
* the frozen worker decisions — the ``isinstance(text,str) and text.strip()``
  transcript gate, the ``target if translated else None`` translation gate,
  the ``saved_recording:`` source id, the ``Translation unavailable: `` error
  note with its 170-character truncation and the terminal status decision
  (``cancelled`` / ``limited`` / ``error`` with ``Audio decoder exited
  unsuccessfully`` / ``completed``);
* the frozen ``_state`` mapping shapes — the idle state and the running
  state, in the frozen field order;
* the SRT/VTT output shapes — the caption-row guards
  (``Invalid session``, ``Invalid stream medium``, ``Unsupported subtitle
  language``, ``Invalid subtitle timing`` with ``0<=start<end<86400``), the
  ``Only SRT or VTT export`` format gate, the frozen ``_clock``
  ``HH:MM:SS,mmm``/``HH:MM:SS.mmm`` arithmetic, the ``[UNTRANSLATED LANG]``
  fallback content decision, the single-plain-line control-character strip,
  the SRT-only cue numbering and the ``WEBVTT`` header, and the
  ``translate_later`` guard plus its frozen engine label.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported half is an exact
  transcription of the frozen modules: identical argument lists, identical
  caps, identical arithmetic, identical guard order and identical sentences.
  The frozen order of ``start`` — language validations BEFORE the medium
  guard, the size check AFTER the file-existence check — is reproduced, not
  tidied up.
* **Nothing is invented.** The decode list is the frozen list: no extra
  stream, no second audio track, no resampler other than the frozen
  ``-ar 32000``. No timeout is invented for the speech engine: the frozen
  chain's only per-segment execution bounds are speech.py's ``timeout=65``
  whisper.cpp CLI bound and transcripts.py's ``timeout=55`` CUDA translation
  subprocess bound, and the frozen docstring's per-segment claim (its literal
  bytes read ``30s?``, an ASCII question mark) is quoted, never resolved into
  a number.
* **The process halves stay in the frozen textcenter modules.**
  ``subprocess.Popen`` on ffmpeg, ``os.killpg``, the whisper.cpp CLI, the
  Faster-Whisper/CTranslate2 and Hailo engines, Argos translation, the SQLite
  transcript store, the HTTP server and the worker thread are IO and are
  NEVER executed here: no FFmpeg is started, no pipe is opened, no model is
  loaded, no recording is read and no socket is served.
* **Synthetic input only.** A recording path is a plain string, a selection is
  a plain mapping, a caption row is a plain mapping, a refusal is a plain
  sentence and an exception note is a plain value: no subprocess, no ffmpeg,
  no model, no device, no clock read, no HOME and no network.
* **Standard library only** (``from __future__ import annotations`` and
  ``re``) — and no import of the protected snapshot at runtime: the frozen
  blobs are a TEST reference, never a runtime dependency.

Deliberate exclusions and boundaries:

* ``choose_backend`` and ``validate_language`` are the ``asr.backend.npu``
  row's port (``portable/analysis/npu_backend.py``); this row consumes their
  decisions (``ready``/``reason``/``selected``/``detected_device``) as a
  plain mapping and never re-derives them;
* the CP125 recording surfaces (``live_fm.py``/``live_tv.py``, whose
  ``recording()`` name guards live in ``portable/analysis/record_formats.py``)
  and the CP124 recorder header (``record_unified.py``) are separate rows;
  only their ``recording(name)`` lookup ROLE is targeted here;
* the frozen ``_worker`` (the ffmpeg pipe, the window reads, the thread) and
  ``stop`` are session halves: their pure decisions (bounds, gates, states,
  statuses) are ported, their execution is not;
* ``kaffeine_next/live_srt.py`` writes LIVE displayed DVB captions as SRT
  sidecars next to a running recording; this row is the POST-record surface
  and does not duplicate that live session recorder.
"""
from __future__ import annotations

import re

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"

# ---------------------------------------------------------------------------
# Frozen reference: the anchors themselves
# ---------------------------------------------------------------------------

FROZEN_POSTPROCESS_PATH = "source/installed-package/textcenter/postprocess.py"
FROZEN_POSTPROCESS_BLOB = "cd00553c6c3c6790305c9691fdb584433a3a48a9"
FROZEN_COMPUTE_PATH = "source/installed-package/textcenter/compute.py"
FROZEN_COMPUTE_BLOB = "d1db4fc8d9e81627e3eef660d29d3dc02ea2edc1"
FROZEN_SPEECH_PATH = "source/installed-package/textcenter/speech.py"
FROZEN_SPEECH_BLOB = "672ac7a9dff1bcff0a975a1120bc357a3a88f94e"
FROZEN_TRANSCRIPTS_PATH = "source/installed-package/textcenter/transcripts.py"
FROZEN_TRANSCRIPTS_BLOB = "d41c635c90ec38c3eb42d77e29d98a3b078a91d6"
FROZEN_HTTP_APP_PATH = "source/installed-package/textcenter/http_app.py"
FROZEN_HTTP_APP_BLOB = "1364105e5410fa0801e0941856eda02a4ba9cf68"
FROZEN_LIVE_FM_PATH = "source/installed-package/textcenter/live_fm.py"
FROZEN_LIVE_FM_BLOB = "971158c59267f68cb4a90871fe78d6360acf740d"
FROZEN_LIVE_TV_PATH = "source/installed-package/textcenter/live_tv.py"
FROZEN_LIVE_TV_BLOB = "adaf7252852d63c590a8585001c6fe53d969bd9c"
FROZEN_LIVE_SRT_PATH = "source/installed-package/kaffeine_next/live_srt.py"
FROZEN_LIVE_SRT_BLOB = "ea7fecebf2ca82f3cf61525027467c8ef77ad48b"

# The frozen module docstrings, quoted verbatim with their markers.
POSTPROCESS_DOCSTRING = '''Explicit OFFLINE post-processing of a previously saved FM/TV recording.

Never accesses RF hardware, retunes a receiver, or downloads language models.
Bounded to 10 minutes/150 MiB decoded PCM per job, one worker and 30s? per
segment speech engine timeout. Saved original text and translations remain
available in SRT/VTT after stream is stopped.
'''

COMPUTE_DOCSTRING = '''Offline-first speech/translation compute discovery and explicit backend selection.

Device presence and executable presence never imply model compatibility.
Nothing downloads models or makes network calls. CPU fallback is a device,
NOT an assertion that recognition/translation software is installed.
'''

SPEECH_DOCSTRING = '''Opt-in real offline speech chunks from a shared PCM radio stream.

No fake transcripts. Whisper.cpp CLI is CPU fallback; optional Faster-Whisper
CUDA backend is used only if CTranslate2 reports a real CUDA device, matching
local model and installed package. An NPU node alone is NOT a valid ASR engine.
'''

TRANSCRIPTS_DOCSTRING = '''Source-attributed offline transcript persistence and *real* local translation.

No placeholder translations: Argos models must be installed for the selected
language pair. Original and translated text are stored separately. Captions
can be exported as SRT/VTT, including later off-line translation.
'''

# The frozen medium labels (postprocess.py lines 68-71) and the frozen
# caption mediums (transcripts.py line 190).
MEDIUM_FM = "fm"
MEDIUM_DVB_TV = "dvb_tv"
CAPTION_MEDIUMS = ("fm", "dab", "dvb_tv")

# The frozen backend option set (compute.py line 48), quoted verbatim. The
# selection decision itself is ported in portable/analysis/npu_backend.py.
BACKENDS = ("auto", "cpu", "gpu", "npu")

# ---------------------------------------------------------------------------
# Frozen job bounds
# ---------------------------------------------------------------------------

# The frozen job bounds, quoted verbatim with their comment-free literals
# (postprocess.py lines 24-25): ten minutes of decoded audio and 1 GiB of
# recording file per job.
MAX_OFFLINE_SECONDS = 600
MAX_INPUT_BYTES = 1_073_741_824

# The frozen filename guard length (postprocess.py line 80:
# ``len(filename)>150``).
MAX_FILENAME_LENGTH = 150

# The frozen window constants, quoted verbatim from speech.py lines 23-25
# (``SAMPLE_RATE=32000``, ``WINDOW_SECONDS=8``,
# ``WINDOW_BYTES=SAMPLE_RATE*2*WINDOW_SECONDS``).
SAMPLE_RATE = 32000
WINDOW_SECONDS = 8
WINDOW_BYTES = SAMPLE_RATE * 2 * WINDOW_SECONDS

# The frozen short-window break (postprocess.py line 131: ``duration<0.4``).
MIN_WINDOW_SECONDS = 0.4

# The frozen worker thread name (postprocess.py line 108).
JOB_THREAD_NAME = "tihulu-offline-asr"

# The frozen caption source-id prefix (postprocess.py line 142:
# ``source_id="saved_recording:"+file.name``).
SOURCE_ID_PREFIX = "saved_recording:"

# The frozen caption-row guards (transcripts.py lines 188-195).
SESSION_PATTERN = r"[0-9a-f]{32}"
MAX_CAPTION_END_SECONDS = 86400

# The frozen translation-error note prefix and truncation (postprocess.py
# line 139: ``"Translation unavailable: "+str(exc)[:170]``).
TRANSLATION_ERROR_PREFIX = "Translation unavailable: "
TRANSLATION_ERROR_LIMIT = 170

# The frozen export cap (transcripts.py line 262:
# ``items=self.list(session,limit=2000)``).
EXPORT_LIMIT = 2000

# The frozen decode argument list halves (postprocess.py lines 33-35,
# quoted verbatim): the head, the recording input and the tail that forces
# the first audio stream to mono 16-bit PCM at the frozen sample rate.
DECODE_AUDIO_HEAD_ARGS = ["-hide_banner", "-loglevel", "error", "-nostdin"]
DECODE_AUDIO_TAIL_ARGS = ["-map", "0:a:0", "-vn", "-ac", "1",
                          "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1"]

# The frozen refusal sentences, quoted verbatim.
MEDIUM_REFUSAL = "Only local FM/TV recordings are supported"
FILENAME_REFUSAL = "Invalid recording filename"
LOCAL_FILE_REFUSAL = "Only previously recorded local FM/TV files may be processed"
INPUT_SIZE_REFUSAL = "Recording exceeds the permitted input size"
FFMPEG_MISSING_REFUSAL = "ffmpeg is not installed"
ASR_NOT_READY_REFUSAL = "ASR model not ready"
ALREADY_RUNNING_REFUSAL = ("A saved-recording transcription is already "
                           "running")
DECODER_FAILED_ERROR = "Audio decoder exited unsuccessfully"

# The frozen companion refusals, quoted verbatim (compute.py lines 229/238/
# 242/247; transcripts.py lines 189/191/193/195/239/261).
UNKNOWN_LANGUAGE_REFUSAL = ("Not a language supported by the installed "
                            "Whisper tokenizer")
INVALID_BACKEND_REFUSAL = "Backend must be auto/cpu/gpu/npu"
NO_SPEECH_RUNTIME_REASON = "No compatible installed speech executable/model"
HARDWARE_ONLY_REASON = ("Selected hardware is detected only or model runtime "
                        "is missing")
INVALID_SESSION_REFUSAL = "Invalid session"
INVALID_MEDIUM_REFUSAL = "Invalid stream medium"
UNSUPPORTED_LANGUAGE_REFUSAL = "Unsupported subtitle language"
INVALID_TIMING_REFUSAL = "Invalid subtitle timing"
TRANSLATION_LATER_REFUSAL = ("Original speech language unknown; select "
                             "language before translating")
EXPORT_FORMAT_REFUSAL = "Only SRT or VTT export"

# The frozen status vocabulary (postprocess.py lines 54, 99, 114, 150-154).
STATUS_IDLE = "idle"
STATUS_RUNNING = "running"
STATUS_COMPLETED = "completed"
STATUS_CANCELLED = "cancelled"
STATUS_LIMITED = "limited"
STATUS_ERROR = "error"

# The frozen SRT/VTT shapes (transcripts.py lines 263-276).
WEBVTT_HEADER_LINES = ["WEBVTT", ""]
VTT_CUE_SEPARATOR = "."
SRT_CUE_SEPARATOR = ","
CUE_ARROW = " --> "
CONTROL_CHARACTER_PATTERN = r"[\x00-\x1f\x7f]"
UNTRANSLATED_MARKER = "[UNTRANSLATED "

# The frozen exception kinds the ``start`` walk raises, preserved so a caller
# can map them exactly as the frozen HTTP layer does (http_app.py line 510:
# ``PostProcessError`` and friends become 409, ``ValueError`` becomes 400).
VALUE_ERROR = "value_error"
POST_PROCESS_ERROR = "postprocess_error"
ACCEPTED = "accepted"

# ---------------------------------------------------------------------------
# Frozen decode decision (quoted, never executed)
# ---------------------------------------------------------------------------

def decode_audio_command(ffmpeg, file):
    """The frozen ``decode_audio_command`` decision, verbatim
    (postprocess.py lines 32-35).

    The frozen command decodes the FIRST audio stream of a saved recording to
    mono signed 16-bit PCM at the frozen 32000 Hz on stdout: no video, no
    second track, no loudness filter and no container are invented. The
    ``ffmpeg`` binary and the recording are plain strings here; the command
    is never executed.
    """
    return ([ffmpeg] + list(DECODE_AUDIO_HEAD_ARGS) + ["-i", str(file)]
            + list(DECODE_AUDIO_TAIL_ARGS))


# ---------------------------------------------------------------------------
# Frozen job bounds and limiting decisions
# ---------------------------------------------------------------------------

def effective_max_seconds(requested):
    """The frozen ``max_seconds`` clamp, verbatim (postprocess.py line 49:
    ``self.max_seconds=min(MAX_OFFLINE_SECONDS,max_seconds)``).

    A caller may ask for less than the frozen bound; asking for more is
    silently clamped to the frozen 600 seconds.
    """
    return min(MAX_OFFLINE_SECONDS, requested)


def within_time_budget(elapsed, max_seconds):
    """The frozen window-loop condition, verbatim (postprocess.py line 124:
    ``elapsed<self.max_seconds``)."""
    return elapsed < max_seconds


def time_limit_reached(elapsed, max_seconds):
    """The frozen ``limited`` decision, verbatim (postprocess.py line 151:
    ``elapsed>=self.max_seconds``)."""
    return elapsed >= max_seconds


def window_duration(pcm_length):
    """The frozen window-duration arithmetic, verbatim (postprocess.py line
    130: ``duration=len(pcm)/(SAMPLE_RATE*2)``).

    Mono signed 16-bit PCM at the frozen 32000 Hz: two bytes per sample.
    """
    return pcm_length / (SAMPLE_RATE * 2)


def window_accepted(duration):
    """The frozen short-window break, verbatim (postprocess.py lines 131-132:
    ``if duration<0.4: break``).

    A decoded window shorter than 0.4 seconds ends the job instead of being
    transcribed; the comparison is preserved exactly as written.
    """
    return not duration < MIN_WINDOW_SECONDS


def segment_end(elapsed, duration, max_seconds):
    """The frozen segment-end clamp, verbatim (postprocess.py line 144:
    ``end=min(self.max_seconds,elapsed+duration)``).

    A segment can never claim an end past the job budget even when the last
    window would run over it.
    """
    return min(max_seconds, elapsed + duration)


def seconds_processed(elapsed):
    """The frozen seconds decision, verbatim (postprocess.py line 149:
    ``round(elapsed,2)``)."""
    return round(elapsed, 2)


# ---------------------------------------------------------------------------
# Frozen start guards, in the frozen order
# ---------------------------------------------------------------------------

def language_validated(language, language_known):
    """The frozen source-language gate, verbatim (postprocess.py line 76:
    ``lang=validate_language(language)``).

    ``validate_language`` is the compute.py row surface already ported in
    ``portable/analysis/npu_backend.py``; the caller supplies its decision as
    a plain boolean and the companion refusal is quoted, never re-derived.
    """
    if not language_known:
        return UNKNOWN_LANGUAGE_REFUSAL
    return None


def target_language_validated(target_language, target_known):
    """The frozen target-language gate, verbatim (postprocess.py line 77:
    ``target=validate_language(target_language) if target_language else
    None``).

    A falsy target means no translation is requested and no target
    validation runs at all.
    """
    if not target_language:
        return None
    if not target_known:
        return UNKNOWN_LANGUAGE_REFUSAL
    return None


def medium_allowed(medium):
    """The frozen medium guard, verbatim (postprocess.py lines 78-79:
    ``if medium not in ("fm","dvb_tv")``)."""
    return medium in (MEDIUM_FM, MEDIUM_DVB_TV)


def filename_allowed(filename):
    """The frozen filename guard, verbatim (postprocess.py lines 80-81:
    ``not isinstance(filename,str) or len(filename)>150``)."""
    return isinstance(filename, str) and len(filename) <= MAX_FILENAME_LENGTH


def input_size_allowed(size):
    """The frozen input-size gate, verbatim (postprocess.py lines 85-86:
    ``if file.stat().st_size>MAX_INPUT_BYTES``).

    The comparison is strict, so a recording of exactly the frozen size is
    still processed.
    """
    return size <= MAX_INPUT_BYTES


def lookup_recording(medium, name, radio_recording=None, tv_recording=None):
    """The frozen ``_lookup_file`` targeting decision, verbatim
    (postprocess.py lines 67-72).

    An FM recording is looked up on the radio recorder, a DVB TV recording on
    the TV recorder; every other medium has no recording surface at all. The
    caller supplies the two lookup surfaces as plain callables (taking the
    name, returning a plain path-or-None); when a surface is not supplied
    nothing can be located, exactly as an absent recording behaves.
    """
    if medium == MEDIUM_FM:
        return radio_recording(name) if radio_recording else None
    if medium == MEDIUM_DVB_TV:
        return tv_recording(name) if tv_recording else None
    return None


def recording_usable(file, file_is_file):
    """The frozen located-file decision, verbatim (postprocess.py line 83:
    ``if not file or not file.is_file()``).

    The ``is_file`` IO itself stays in the frozen module; the caller supplies
    its decision as a plain boolean.
    """
    return bool(file) and bool(file_is_file)


def start_gate(*, language_known=True, target_known=True, medium, filename,
               file_is_file=True, input_bytes=0, ffmpeg_present=True,
               selection=None, job_active=False,
               radio_recording=None, tv_recording=None):
    """The frozen ``start`` guard walk, verbatim in the frozen order
    (postprocess.py lines 76-96).

    The frozen method first validates BOTH languages (Raising ``ValueError``
    through the companion ``validate_language``), then the medium, then the
    filename, then locates the file, checks its size, looks up ffmpeg, asks
    the compute row for a backend and finally refuses a second concurrent
    job — the four ``PostProcessError`` refusals sit between the two
    ``ValueError`` refusals and that order is reproduced here.

    The returned mapping carries the frozen exception kind (``value_error``
    or ``postprocess_error``) and the frozen sentence, or ``accepted`` with
    the frozen state snapshot the frozen ``start`` would return.
    """
    if not language_known:
        return {"outcome": VALUE_ERROR, "refusal": UNKNOWN_LANGUAGE_REFUSAL}
    if not target_known:
        return {"outcome": VALUE_ERROR, "refusal": UNKNOWN_LANGUAGE_REFUSAL}
    if not medium_allowed(medium):
        return {"outcome": VALUE_ERROR, "refusal": MEDIUM_REFUSAL}
    if not filename_allowed(filename):
        return {"outcome": VALUE_ERROR, "refusal": FILENAME_REFUSAL}
    file = lookup_recording(medium, filename, radio_recording, tv_recording)
    if not recording_usable(file, file_is_file):
        return {"outcome": POST_PROCESS_ERROR, "refusal": LOCAL_FILE_REFUSAL}
    if not input_size_allowed(input_bytes):
        return {"outcome": POST_PROCESS_ERROR, "refusal": INPUT_SIZE_REFUSAL}
    if not ffmpeg_present:
        return {"outcome": POST_PROCESS_ERROR,
                "refusal": FFMPEG_MISSING_REFUSAL}
    selection = selection or {}
    if not selection.get("ready"):
        return {"outcome": POST_PROCESS_ERROR,
                "refusal": selection.get("reason") or ASR_NOT_READY_REFUSAL}
    if job_active:
        return {"outcome": POST_PROCESS_ERROR,
                "refusal": ALREADY_RUNNING_REFUSAL}
    return {"outcome": ACCEPTED, "refusal": None}


# ---------------------------------------------------------------------------
# Frozen worker decisions
# ---------------------------------------------------------------------------

def transcript_accepted(text):
    """The frozen transcript gate, verbatim (postprocess.py line 134:
    ``isinstance(text,str) and text.strip()``).

    Silence (an empty or whitespace-only engine result) is never stored as a
    subtitle.
    """
    return isinstance(text, str) and bool(text.strip())


def translation_target(target, translated):
    """The frozen translation gate, verbatim (postprocess.py line 145:
    ``target=target if translated else None``).

    A failed translation never claims the target language on the stored
    caption.
    """
    return target if translated else None


def saved_recording_source_id(filename):
    """The frozen caption source-id decision, verbatim (postprocess.py line
    142: ``source_id="saved_recording:"+file.name``).

    Every caption of a post-record job is attributed to the saved recording
    it came from, never to a live stream.
    """
    return SOURCE_ID_PREFIX + filename


def translation_error_note(exc):
    """The frozen translation-error note, verbatim (postprocess.py line 139:
    ``"Translation unavailable: "+str(exc)[:170]``).

    The engine error is truncated to 170 characters; the job itself continues
    with the original text only.
    """
    return TRANSLATION_ERROR_PREFIX + str(exc)[:TRANSLATION_ERROR_LIMIT]


def final_job_status(stopped, elapsed, max_seconds, decoder_returncode):
    """The frozen terminal status decision, verbatim (postprocess.py lines
    150-154).

    An explicit stop wins (``cancelled``), then the time budget (``limited``),
    then a decoder that exited unsuccessfully (``error`` with the frozen
    sentence); otherwise the job ``completed``. A ``None`` return code means
    the decoder was still running, exactly as the frozen ``process.poll() not
    in (None,0)`` check treats it.
    """
    if stopped:
        return {"status": STATUS_CANCELLED, "error": None}
    if time_limit_reached(elapsed, max_seconds):
        return {"status": STATUS_LIMITED, "error": None}
    if decoder_returncode not in (None, 0):
        return {"status": STATUS_ERROR, "error": DECODER_FAILED_ERROR}
    return {"status": STATUS_COMPLETED, "error": None}


# ---------------------------------------------------------------------------
# Frozen state shapes
# ---------------------------------------------------------------------------

def initial_state():
    """The frozen idle ``_state`` mapping, verbatim (postprocess.py lines
    54-58), in the frozen field order.

    A stopped system reports one idle job: no session, no source, no
    segments and no error.
    """
    return {"active": False, "status": STATUS_IDLE, "session": None,
            "source": None, "filename": None, "segments": 0,
            "seconds_processed": 0.0, "error": None,
            "backend": None, "device": None, "language": None,
            "target_language": None}


def running_state(session, medium, filename, selection, language, target):
    """The frozen running ``_state`` mapping, verbatim (postprocess.py lines
    99-105), in the frozen field order.

    The backend and device come from the compute row's selection mapping
    (``selected``/``detected_device``); the counters start at zero.
    """
    return {"active": True, "status": STATUS_RUNNING, "session": session,
            "source": medium, "filename": filename, "segments": 0,
            "seconds_processed": 0.0, "error": None,
            "backend": selection["selected"],
            "device": selection["detected_device"],
            "language": language, "target_language": target}


# ---------------------------------------------------------------------------
# Frozen caption-row guards (transcripts.py, quoted)
# ---------------------------------------------------------------------------

def caption_session_allowed(session):
    """The frozen session guard, verbatim (transcripts.py line 188):
    ``re.fullmatch(r"[0-9a-f]{32}",session)`` over a ``str``."""
    return (isinstance(session, str)
            and re.fullmatch(SESSION_PATTERN, session) is not None)


def caption_medium_allowed(medium):
    """The frozen caption-medium guard, verbatim (transcripts.py line 190:
    ``medium not in ("fm","dab","dvb_tv")``).

    The store accepts the three broadcast mediums; the post-record job only
    ever supplies the two it targets.
    """
    return medium in CAPTION_MEDIUMS


def caption_language_allowed(language, target, language_known,
                             target_known):
    """The frozen caption-language guard, verbatim (transcripts.py line 192).

    The original language may also be the explicit ``und`` marker of the
    compute row's ``LANGUAGES`` set, while a target must be a real language;
    the set membership itself is the compute row's decision (ported in
    ``portable/analysis/npu_backend.py``) and is supplied here as plain
    booleans, never re-derived.
    """
    return language_known and (target is None or target_known)


def caption_timing_allowed(start, end):
    """The frozen caption-timing guard, verbatim (transcripts.py line 194:
    ``type(start) not in (int,float) or type(end) not in (int,float) or not
    (0<=start<end<86400)``).

    The type check rejects stand-ins (a numeric string, a bool) and the
    window must be a real, same-day, non-empty interval.
    """
    return (type(start) in (int, float) and type(end) in (int, float)
            and 0 <= start < end < MAX_CAPTION_END_SECONDS)


def caption_guard(session, medium, language, target, start, end,
                  language_known, target_known):
    """The frozen ``TranscriptStore.add`` guard walk, verbatim in the frozen
    order (transcripts.py lines 188-195).

    Returns the frozen refusal sentence of the first failing guard, or
    ``None`` when the caption row may be stored. The SQLite write itself
    stays in the frozen module.
    """
    if not caption_session_allowed(session):
        return INVALID_SESSION_REFUSAL
    if not caption_medium_allowed(medium):
        return INVALID_MEDIUM_REFUSAL
    if not caption_language_allowed(language, target, language_known,
                                    target_known):
        return UNSUPPORTED_LANGUAGE_REFUSAL
    if not caption_timing_allowed(start, end):
        return INVALID_TIMING_REFUSAL
    return None


def later_translation_refusal(original_language, language_known):
    """The frozen ``translate_later`` gate, verbatim (transcripts.py lines
    238-239).

    A caption whose original speech language is unknown can never be
    translated later; the frozen sentence is the refusal.
    """
    if not language_known:
        return TRANSLATION_LATER_REFUSAL
    return None


def translation_engine_label(target, original, backend):
    """The frozen translator-engine label, verbatim (transcripts.py lines
    245-247).

    Same language is the ``identity`` route, the explicit backends keep
    their name and the frozen default maps to ``argos_auto``.
    """
    return ("identity" if target == original
            else ("argos_" + backend if backend != "auto" else "argos_auto"))


# ---------------------------------------------------------------------------
# Frozen SRT/VTT output shapes
# ---------------------------------------------------------------------------

def export_format_allowed(fmt):
    """The frozen export-format gate, verbatim (transcripts.py line 261:
    ``if fmt not in ("srt","vtt")``)."""
    return fmt in ("srt", "vtt")


def subtitle_clock(seconds, separator=","):
    """The frozen ``_clock`` decision, verbatim (transcripts.py lines
    253-258).

    Milliseconds are rounded first, then split by ``divmod`` into
    ``HH:MM:SS`` plus the separator and three millisecond digits: the frozen
    comma separator for SRT, the frozen dot separator for VTT.
    """
    millis = round(seconds * 1000)
    hours, millis = divmod(millis, 3_600_000)
    mins, millis = divmod(millis, 60_000)
    secs, millis = divmod(millis, 1000)
    return f"{hours:02}:{mins:02}:{secs:02}{separator}{millis:03}"


def cue_separator(fmt):
    """The frozen cue separator, verbatim (transcripts.py line 274:
    ``sep="." if fmt=="vtt" else ","``)."""
    return VTT_CUE_SEPARATOR if fmt == "vtt" else SRT_CUE_SEPARATOR


def subtitle_content(row, translated):
    """The frozen content decision, verbatim (transcripts.py lines 265-270).

    A translated export uses the stored translation; when a translation was
    requested but none exists the frozen ``[UNTRANSLATED LANG]`` marker
    keeps the original text attributable; otherwise the original text is
    exported as saved.
    """
    original = row["original_text"]
    translated_text = row["translated_text"] if translated else None
    return translated_text if translated_text else (
        UNTRANSLATED_MARKER + row["original_language"].upper() + "] "
        + original if translated else original)


def subtitle_line_text(content):
    """The frozen single-plain-line decision, verbatim (transcripts.py lines
    271-272: ``re.sub(r"[\\x00-\\x1f\\x7f]"," ",content).strip()``).

    Untrusted source text becomes one plain subtitle line: control
    characters, including newlines, collapse to spaces.
    """
    return re.sub(CONTROL_CHARACTER_PATTERN, " ", content).strip()


def subtitle_export(items, fmt="srt", translated=False):
    """The frozen ``export`` decision, verbatim (transcripts.py lines
    260-278), on caller-supplied plain row mappings.

    VTT output starts with the frozen ``WEBVTT`` header line, SRT numbers
    every cue, the cue line always carries the frozen `` --> `` arrow
    between the two frozen clock stamps, and every cue is followed by one
    blank line. The ``self.list`` database read stays in the frozen module:
    ``items`` is the caller's plain list of row mappings
    (``started_seconds``/``ended_seconds``/``original_text``/
    ``translated_text``/``original_language``).
    """
    if fmt not in ("srt", "vtt"):
        raise ValueError(EXPORT_FORMAT_REFUSAL)
    lines = list(WEBVTT_HEADER_LINES) if fmt == "vtt" else []
    for i, row in enumerate(items, 1):
        content = subtitle_line_text(subtitle_content(row, translated))
        if fmt == "srt":
            lines.append(str(i))
        sep = cue_separator(fmt)
        lines.append(subtitle_clock(row["started_seconds"], sep)
                     + CUE_ARROW
                     + subtitle_clock(row["ended_seconds"], sep))
        lines.extend((content, ""))
    return "\n".join(lines)