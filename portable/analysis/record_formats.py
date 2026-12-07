#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline recording-format decision contracts (candidate for the frozen
``record.formats`` row: the MP3 and fragmented-MP4 recording outputs written
by the textcenter live-recording surfaces).

**THE ANCHOR IS REAL: the frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` carries the recording-format
implementation itself** — two sibling modules that own every output-format
decision of the local live-recording surfaces:

* ``source/installed-package/textcenter/live_fm.py`` (blob
  ``971158c59267f68cb4a90871fe78d6360acf740d``, 303 lines, class ``LiveFM``,
  module function ``encode_argv`` at line 39) — the continuous local FM radio
  stream that is *optionally recorded* as MP3. Its own docstring is the
  contract: ``Continuous user-controlled local FM radio stream, optionally
  recorded.``;
* ``source/installed-package/textcenter/live_tv.py`` (blob
  ``adaf7252852d63c590a8585001c6fe53d969bd9c``, 307 lines, class ``LiveTV``,
  module function ``tv_ffmpeg_argv`` at line 87) — the continuous local TV
  relay from a pre-assigned MPEG-TS endpoint that records fragmented
  H264/AAC MP4, and imports the same ``MAX_RECORD_BYTES`` recording cap from
  ``live_fm`` (its line 28: ``from .live_fm import MAX_RECORD_BYTES,
  SESSION_TIMEOUT``).

The registry row's baseline anchor names ``UNIFIED_RECORDING.md``, which is
documentation only; the reason it carries — ``no recording-format source`` —
is falsified by these two blobs, exactly as CP124 falsified the
``record.unified`` row. Nothing is duplicated from CP124: the unified
recorder's matroska container, its ``aac`` audio codec, its ``160k`` audio
bitrate, its ``TIHULU-`` prefix and its ``yyyyMMdd-HHmmsszzz`` timestamp stay
in ``portable/analysis/record_unified.py``; the surface ported here is the
SEPARATE recording-format surface of the textcenter live recorders.

Their pure decision halves are ported here decision for decision, guard order
for guard order and string for string:

* the two frozen FFmpeg argument lists — the radio ``encode_argv`` (s16le
  32 kHz mono input, ``-vn``, ``-codec:a libmp3lame``, ``-b:a 96k``, ``-f
  mp3``) and the TV ``tv_ffmpeg_argv`` (``-map 0:v:0``/``-map 0:a:0?``,
  ``-c:v libx264`` ``-preset ultrafast`` ``-tune zerolatency`` ``-crf 29``
  ``-pix_fmt yuv420p`` ``-threads 2``, ``-c:a aac`` ``-b:a 96k`` ``-ar
  44100``, ``-movflags frag_keyframe+empty_moov+default_base_moof``, ``-f
  mp4``) plus its optional PCM speech tap;
* the recording-name decisions — ``%Y%m%dT%H%M%SZ`` + ``-FM-`` + frequency +
  ``-`` + the first ten session characters + ``.mp3`` and
  ``%Y%m%dT%H%M%SZ`` + ``-TV-`` + channel id + ``-`` + the first ten session
  characters + ``.mp4``, both conditional on ``record`` exactly as the frozen
  conditional expression binds, and both opened with the exclusive ``xb``
  mode so a recording can never overwrite an existing file;
* the recording-size-cap decision — ``MAX_RECORD_BYTES`` 1 GiB, the
  ``recorded_bytes + len(chunk) <= MAX_RECORD_BYTES`` write gate, and the two
  distinct frozen sentences written when the cap closes the file ("Recording
  size limit reached; live play continues" for FM, "TV recording reached 1
  GiB; playback continues" for TV);
* the listing decisions — the frozen ``glob`` patterns, the reverse sort, the
  ``[:100]`` cap applied BEFORE the zero-size entries are dropped, and the
  per-entry ``{"name": ..., "bytes": ...}`` shape;
* the recording-open guards — the traversal, length (120), extension and
  marker checks of both ``recording`` methods, in their frozen order;
* the encoder-availability gates and refusals, the Boolean recording-flag
  guard and its refusal, the TV upstream-lease refusal, the frozen ``state``
  format values (``audio/mpeg`` and ``video/mp4``) and the frozen backend
  label.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported half is an exact
  transcription of the frozen modules: identical argument lists, identical
  caps, identical arithmetic, identical guard order and identical sentences.
  The frozen ``recordings`` sort/slice-then-filter order (a zero-size entry
  still consumes one of the 100 slots before it is dropped) and the frozen
  sub-order difference between the two name guards (live_fm checks the
  extension first, live_tv checks the length first) are reproduced, not
  tidied up.
* **Nothing is invented.** The two argument lists are the frozen lists: no
  extra filter, no second audio track, no bitrate cap other than the frozen
  ``96k``, no container other than the frozen ``mp3``/``mp4``. The ported
  ``recordings`` glob is the frozen pattern, matched with the standard
  library only because no archive directory is read here.
* **The process halves stay in the frozen textcenter modules.**
  ``subprocess.Popen``, ``os.killpg``, ``fcntl.flock``, the HTTP server, the
  heartbeat watchdog, the speech pipeline and the transcript store are IO
  and are NEVER executed here: no FFmpeg is started, no pipe is opened, no
  tuner is touched, no lock is taken, no archive is written and no browser
  is served.
* **Synthetic input only.** A URL is a plain string, an archive entry is a
  plain mapping, a recording name is a plain string, a refusal is a plain
  sentence and a moment is a ``datetime`` supplied by the caller: no
  subprocess, no socket, no device, no network, no HOME and no clock read.
* **Standard library only** (``from __future__ import annotations``,
  ``datetime`` and ``fnmatch``) — and no import of the protected snapshot at
  runtime: the frozen blobs are a TEST reference, never a runtime
  dependency.

Deliberate exclusions and boundaries:

* the frozen ``validate_local_tv_url`` / ``load_channels`` gates that
  ``tv_ffmpeg_argv`` calls first are the tv.tune surface and stay in
  ``portable/analysis/tv_tune.py``; the ported ``tv_encode_argv`` takes the
  URL as a plain string and never validates, resolves or executes it;
* the DVB tuner lease, the SDR receiver conflicts, the cooperative lock, the
  transcript store, the speech pipeline and the browser heartbeat are
  session/OS halves of other rows and are not re-implemented here; the
  upstream-lease refusal is quoted because it gates the recording start
  itself;
* the CP124 ``record.unified`` row (Kaffeine's shared recorder), the CP119
  ``record.ai.subtitles`` row and the ``record.library`` row are separate
  rows and are not duplicated here.
"""
from __future__ import annotations

import datetime
import fnmatch

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"

# ---------------------------------------------------------------------------
# Frozen reference: the anchors themselves
# ---------------------------------------------------------------------------

FROZEN_LIVE_FM_PATH = "source/installed-package/textcenter/live_fm.py"
FROZEN_LIVE_FM_BLOB = "971158c59267f68cb4a90871fe78d6360acf740d"
FROZEN_LIVE_TV_PATH = "source/installed-package/textcenter/live_tv.py"
FROZEN_LIVE_TV_BLOB = "adaf7252852d63c590a8585001c6fe53d969bd9c"

# The two frozen module docstrings, quoted verbatim with their markers.
LIVE_FM_DOCSTRING = '''Continuous user-controlled local FM radio stream, optionally recorded.

This connects REAL rtl_fm PCM to ffmpeg MP3; the browser consumes an HTTP
audio/mpeg stream. No synthetic audio or Internet stations. One receiver,
one listener, explicit start/stop. Readsb/dump1090 and other known SDR
owners are protected by conservative checks and a cooperative lock.
A browser heartbeat is required; leaving the page stops capture.
'''

LIVE_TV_DOCSTRING = '''Explicit continuous local TV relay from a PRE-ASSIGNED MPEG-TS endpoint.

No TV tuner access. No dvbv5-zap, tune/release operation or auto-service scan.
A trusted local TV/Radio Center must provide a pre-authorized dedicated
MPEG-TS stream on loopback. Channels are from a fixed local config file,
never user-submitted URLs. ffmpeg converts to fragmented H264/AAC MP4 for
browser playback, optional local recording and optional PCM speech tap.

An incoming HTTP stream might have *its own* tuning side effects, so the
operator MUST authorize its upstream tuner lease independently. No protected
TV/Flight Radar service may be preempted.
'''

# The frozen medium labels. The frozen surface has two separate classes; the
# port names them after their own frozen name markers.
MEDIUM_FM = "fm"
MEDIUM_TV = "tv"

# ---------------------------------------------------------------------------
# Frozen constants
# ---------------------------------------------------------------------------

# The frozen recording size cap (live_fm.py line 30, quoted verbatim with
# its comment): 1 GiB, after which the recording file is closed and the live
# playback continues. live_tv.py imports this very name from live_fm.
MAX_RECORD_BYTES = 1073741824
MAX_RECORD_BYTES_NOTE = ("1 GiB, recording stops, never fills storage")

# The frozen destination-open mode, quoted verbatim from both ``start``
# methods: exclusive creation, so a recording never overwrites an existing
# file (live_fm.py line 138, live_tv.py line 162).
RECORDING_OPEN_MODE = "xb"

# The frozen archive permissions, quoted verbatim (live_fm.py lines 133-134,
# live_tv.py lines 159-160).
ARCHIVE_MODE = 0o700

# The frozen recording-name shape: the UTC timestamp, the medium marker, the
# subject (frequency / channel id), the session prefix and the extension.
RECORDING_TIMESTAMP_FORMAT = "%Y%m%dT%H%M%SZ"
SESSION_PREFIX_LENGTH = 10
FM_NAME_MARKER = "-FM-"
TV_NAME_MARKER = "-TV-"
FM_EXTENSION = ".mp3"
TV_EXTENSION = ".mp4"
FM_NAME_GLOB = "*-FM-*.mp3"
TV_NAME_GLOB = "*-TV-*.mp4"

# The frozen listing and name caps.
MAX_LISTED_RECORDINGS = 100
MAX_RECORDING_NAME_LENGTH = 120

# The frozen stream read sizes that the recording write decision accounts
# (live_fm.py lines 192 and 271, live_tv.py lines 212 and 279).
FM_STREAM_READ = 8192
TV_STREAM_READ = 16384
TV_PCM_READ = 32768

# The frozen output formats and labels, quoted verbatim from both frozen
# ``state`` mappings (live_fm.py lines 149-150, live_tv.py line 189).
FM_MIME_FORMAT = "audio/mpeg"
TV_MIME_FORMAT = "video/mp4"
FM_BACKEND_LABEL = "rtl_fm \u2192 ffmpeg libmp3lame"

# The frozen radio encoder decision (live_fm.py lines 39-43, quoted
# verbatim): s16le 32 kHz mono PCM in, video disabled, audio transcoded to
# libmp3lame at 96k, mp3 out.
FM_INPUT_FORMAT = "s16le"
FM_SAMPLE_RATE = "32000"
FM_CHANNELS = "1"
FM_INPUT_PIPE = "pipe:0"
FM_OUTPUT_PIPE = "pipe:1"
FM_AUDIO_CODEC = "libmp3lame"
FM_AUDIO_BITRATE = "96k"
FM_CONTAINER = "mp3"
FM_FFMPEG_ARGS = ["-hide_banner", "-loglevel", "error",
                  "-f", FM_INPUT_FORMAT, "-ar", FM_SAMPLE_RATE,
                  "-ac", FM_CHANNELS, "-i", FM_INPUT_PIPE,
                  "-vn", "-codec:a", FM_AUDIO_CODEC, "-b:a",
                  FM_AUDIO_BITRATE,
                  "-f", FM_CONTAINER, FM_OUTPUT_PIPE]

# The frozen TV relay/recording decision (live_tv.py lines 89-96, quoted
# verbatim): the first video and the optional first audio stream, video
# transcoded to libx264 at crf 29 for low latency, audio transcoded to aac
# at 96k, fragmented mp4 out.
TV_VIDEO_CODEC = "libx264"
TV_VIDEO_PRESET = "ultrafast"
TV_VIDEO_TUNE = "zerolatency"
TV_CRF = "29"
TV_PIX_FMT = "yuv420p"
TV_THREADS = "2"
TV_AUDIO_CODEC = "aac"
TV_AUDIO_BITRATE = "96k"
TV_AUDIO_RATE = "44100"
TV_MOVFLAGS = "frag_keyframe+empty_moov+default_base_moof"
TV_CONTAINER = "mp4"
TV_OUTPUT_PIPE = "pipe:1"
TV_FFMPEG_HEAD_ARGS = ["-hide_banner", "-loglevel", "error", "-nostdin"]
TV_FFMPEG_TAIL_ARGS = ["-map", "0:v:0", "-map", "0:a:0?",
                       "-c:v", TV_VIDEO_CODEC, "-preset", TV_VIDEO_PRESET,
                       "-tune", TV_VIDEO_TUNE,
                       "-crf", TV_CRF, "-pix_fmt", TV_PIX_FMT,
                       "-threads", TV_THREADS,
                       "-c:a", TV_AUDIO_CODEC, "-b:a", TV_AUDIO_BITRATE,
                       "-ar", TV_AUDIO_RATE,
                       "-movflags", TV_MOVFLAGS,
                       "-f", TV_CONTAINER, TV_OUTPUT_PIPE]

# The frozen optional PCM speech tap (live_tv.py lines 97-99, quoted
# verbatim): a second mono 16-bit 32 kHz PCM pipe, appended only when a pipe
# descriptor is supplied.
PCM_FORMAT = "s16le"
PCM_SAMPLE_RATE = "32000"
PCM_CHANNELS = "1"
TV_PCM_TAP_ARGS = ["-map", "0:a:0", "-vn", "-ac", PCM_CHANNELS,
                   "-ar", PCM_SAMPLE_RATE, "-f", PCM_FORMAT]

# The frozen sentences, quoted verbatim.
FM_SIZE_LIMIT_NOTE = ("Recording size limit reached; live play continues")
TV_SIZE_LIMIT_NOTE = "TV recording reached 1 GiB; playback continues"
FM_FFMPEG_MISSING_REFUSAL = "ffmpeg missing; cannot encode browser MP3"
TV_FFMPEG_MISSING_REFUSAL = "ffmpeg missing"
RTLSDR_MISSING_REFUSAL = "rtl_fm missing"
FM_FLAGS_REFUSAL = "Record/subtitles flags must be Boolean"
TV_FLAGS_REFUSAL = "TV flags must be Boolean"
TV_TUNER_LEASE_REFUSAL = ("User must confirm dedicated upstream TV tuner "
                          "lease")

# ---------------------------------------------------------------------------
# Frozen encoder decisions (quoted, never executed)
# ---------------------------------------------------------------------------

def fm_encode_argv(binary):
    """The frozen ``encode_argv`` decision, verbatim.

    The radio recorder transcodes the receiver's own 32 kHz mono PCM to MP3
    with ``-vn``: no video track is ever invented for an audio recording.
    """
    return [binary] + list(FM_FFMPEG_ARGS)


def tv_pcm_tap_argv(pcm_fd):
    """The frozen PCM speech-tap decision, verbatim.

    The tap exists only when a pipe descriptor is supplied; otherwise the
    recording keeps exactly the frozen output streams.
    """
    if pcm_fd is None:
        return []
    return list(TV_PCM_TAP_ARGS) + ["pipe:%s" % (pcm_fd,)]


def tv_encode_argv(binary, url, pcm_fd=None):
    """The frozen ``tv_ffmpeg_argv`` decision, verbatim.

    The frozen function starts with ``validate_local_tv_url(url)`` (a
    tv.tune row guard already ported in ``portable/analysis/tv_tune.py``);
    that half is quoted, not re-implemented — this port takes the URL as a
    plain string and builds the frozen argument list around it. The optional
    PCM tap is appended last, exactly as the frozen ``args +=`` does.
    """
    args = [binary] + list(TV_FFMPEG_HEAD_ARGS) + ["-i", url]
    args += list(TV_FFMPEG_TAIL_ARGS)
    args += tv_pcm_tap_argv(pcm_fd)
    return args


# ---------------------------------------------------------------------------
# Frozen recording-name decisions
# ---------------------------------------------------------------------------

def fm_recording_name(record, frequency_hz, session, moment):
    """The frozen ``start`` recording-name decision, verbatim
    (live_fm.py line 136).

    The frozen line reads ``name=now.strftime("%Y%m%dT%H%M%SZ")+"-FM-"+
    str(hz)+"-"+session[:10]+".mp3" if record else None``; the conditional
    expression binds to the WHOLE concatenation (a conditional expression is
    lower precedence than ``+``), so no recording means no name at all. The
    frequency is stringified exactly as the frozen ``str(hz)`` does.
    """
    return (moment.strftime(RECORDING_TIMESTAMP_FORMAT) + FM_NAME_MARKER
            + str(frequency_hz) + "-"
            + session[:SESSION_PREFIX_LENGTH] + FM_EXTENSION
            if record else None)


def tv_recording_name(record, channel_id, session, moment):
    """The frozen ``start`` recording-name decision, verbatim
    (live_tv.py line 158).

    Same frozen shape and the same conditional precedence, with the frozen
    channel identifier used as-is (the frozen line concatenates
    ``channel_id`` directly) and the TV extension.
    """
    return (moment.strftime(RECORDING_TIMESTAMP_FORMAT) + TV_NAME_MARKER
            + channel_id + "-" + session[:SESSION_PREFIX_LENGTH]
            + TV_EXTENSION
            if record else None)


def session_prefix(session):
    """The frozen session prefix, verbatim (the first ten characters)."""
    return session[:SESSION_PREFIX_LENGTH]


# ---------------------------------------------------------------------------
# Frozen recording start gates
# ---------------------------------------------------------------------------

def fm_record_flags_allowed(record, subtitles):
    """The frozen Boolean recording-flag guard, verbatim (live_fm.py lines
    113-114).

    ``type(x) is not bool`` rejects truthy stand-ins (1, "yes", None) before
    any recording decision is taken; the frozen refusal is returned as a
    plain sentence and ``None`` means the flags are accepted.
    """
    if type(record) is not bool or type(subtitles) is not bool:
        return FM_FLAGS_REFUSAL
    return None


def tv_record_flags_allowed(record, subtitles, upstream_authorized):
    """The frozen Boolean flag guard, verbatim (live_tv.py lines 142-143).

    The frozen check covers three flags in one expression, including the
    upstream-authorization flag, and is reproduced as a single guard.
    """
    if (type(record) is not bool or type(subtitles) is not bool
            or type(upstream_authorized) is not bool):
        return TV_FLAGS_REFUSAL
    return None


def tv_tuner_lease_refusal(upstream_authorized):
    """The frozen upstream-lease gate, verbatim (live_tv.py lines 144-145).

    A TV recording never starts before the operator confirmed the dedicated
    upstream tuner lease; the frozen sentence is the refusal.
    """
    if not upstream_authorized:
        return TV_TUNER_LEASE_REFUSAL
    return None


def fm_encoder_refusal(rtl_fm_present, ffmpeg_present):
    """The frozen encoder-availability gates, verbatim (live_fm.py lines
    76-79, in the frozen order).

    The frozen ``availability`` also carries the platform/device, the
    already-active and the SDR-conflict gates; those belong to the radio
    session rows and are not re-implemented here. Only the two tool gates
    that decide whether the recording can be encoded at all are ported.
    """
    if not rtl_fm_present:
        return RTLSDR_MISSING_REFUSAL
    if not ffmpeg_present:
        return FM_FFMPEG_MISSING_REFUSAL
    return None


def tv_encoder_refusal(ffmpeg_present):
    """The frozen encoder-availability gate, verbatim (live_tv.py lines
    133-135).

    The frozen sentence is the bare ``ffmpeg missing``; the channel and
    already-active gates of the same frozen method belong to the tv.tune and
    session rows and are not re-implemented here.
    """
    if not ffmpeg_present:
        return TV_FFMPEG_MISSING_REFUSAL
    return None


# ---------------------------------------------------------------------------
# Frozen size-cap and write decisions
# ---------------------------------------------------------------------------

def recording_size_ok(recorded_bytes, chunk_length):
    """The frozen write gate, verbatim (live_fm.py line 276, live_tv.py line
    283): ``recorded_bytes + len(chunk) <= MAX_RECORD_BYTES``.

    The comparison is inclusive, so a chunk that lands exactly on the cap is
    still written.
    """
    return recorded_bytes + chunk_length <= MAX_RECORD_BYTES


def _record_write(recorded_bytes, chunk_length, limit_note):
    """The frozen ``stream`` recording decision, shared by both media.

    Under the cap the chunk is written and the byte count grows by exactly
    ``len(chunk)``; at or over the cap the frozen code closes the file, drops
    the recorder reference, clears the recording flag and records the frozen
    sentence — the live playback itself is never stopped by the cap.
    """
    if recording_size_ok(recorded_bytes, chunk_length):
        return {"write": True, "close": False,
                "recorded_bytes": recorded_bytes + chunk_length,
                "recording": True, "error": None}
    return {"write": False, "close": True,
            "recorded_bytes": recorded_bytes,
            "recording": False, "error": limit_note}


def fm_record_write(recorded_bytes, chunk_length):
    """The frozen FM recording write decision, verbatim, with the frozen FM
    sentence."""
    return _record_write(recorded_bytes, chunk_length, FM_SIZE_LIMIT_NOTE)


def tv_record_write(recorded_bytes, chunk_length):
    """The frozen TV recording write decision, verbatim, with the frozen TV
    sentence (the only textual difference between the two frozen halves)."""
    return _record_write(recorded_bytes, chunk_length, TV_SIZE_LIMIT_NOTE)


# ---------------------------------------------------------------------------
# Frozen listing and name-guard decisions
# ---------------------------------------------------------------------------

def _recordings_listed(entries, glob_pattern):
    """The frozen ``recordings`` decision, verbatim for both media.

    The frozen code sorts the whole glob result in reverse order, applies
    the ``[:100]`` cap to THAT list, and only then drops the zero-size and
    non-file entries — so an empty file still consumes one of the 100 slots.
    The caller supplies plain ``{"name": ..., "bytes": ...}`` mappings; the
    frozen glob is matched with ``fnmatch`` because no archive directory is
    read here, and the sort key is the entry name (the frozen sort is over
    paths inside one shared archive directory).
    """
    matched = sorted((entry for entry in entries or []
                      if fnmatch.fnmatchcase(entry.get("name") or "",
                                             glob_pattern)),
                     key=lambda entry: entry.get("name") or "",
                     reverse=True)[:MAX_LISTED_RECORDINGS]
    return [{"name": entry.get("name"), "bytes": entry.get("bytes")}
            for entry in matched
            if entry.get("bytes") and entry.get("bytes") > 0]


def fm_recordings_listed(entries):
    """The frozen ``LiveFM.recordings`` listing decision, verbatim."""
    return _recordings_listed(entries, FM_NAME_GLOB)


def tv_recordings_listed(entries, archive_exists=True):
    """The frozen ``LiveTV.recordings`` listing decision, verbatim.

    The frozen method first returns an empty list when the archive
    directory does not exist (line 296); the directory IO itself stays in the
    frozen module.
    """
    if not archive_exists:
        return []
    return _recordings_listed(entries, TV_NAME_GLOB)


def fm_recording_allowed(name):
    """The frozen ``LiveFM.recording`` name guard, verbatim (lines 297-303).

    The frozen order is: the type and the traversal check (``/``, ``\\`` and
    ``..``) first, then the extension, then the name marker, then the
    120-character length. The final ``is_file``/``st_size>0`` check is the
    IO half and stays in the frozen module.
    """
    if not isinstance(name, str) or "/" in name or "\\" in name or ".." in name:
        return False
    if (not name.endswith(FM_EXTENSION) or FM_NAME_MARKER not in name
            or len(name) > MAX_RECORDING_NAME_LENGTH):
        return False
    return True


def tv_recording_allowed(name):
    """The frozen ``LiveTV.recording`` name guard, verbatim (lines 301-307).

    The traversal and type guard is identical, but the frozen second check
    orders its terms differently — length first, then the extension, then
    the name marker. The boolean result is the same; the frozen order is
    reproduced here as written.
    """
    if not isinstance(name, str) or "/" in name or "\\" in name or ".." in name:
        return False
    if (len(name) > MAX_RECORDING_NAME_LENGTH
            or not name.endswith(TV_EXTENSION) or TV_NAME_MARKER not in name):
        return False
    return True


# ---------------------------------------------------------------------------
# Frozen presentation decisions
# ---------------------------------------------------------------------------

def medium_format(kind):
    """The frozen ``state`` ``format`` value, verbatim.

    ``audio/mpeg`` for the radio recording and ``video/mp4`` for the TV
    recording; an unknown medium is never guessed into a format.
    """
    if kind == MEDIUM_FM:
        return FM_MIME_FORMAT
    if kind == MEDIUM_TV:
        return TV_MIME_FORMAT
    return None


def medium_backend(kind):
    """The frozen ``state`` ``backend`` label, verbatim (FM only).

    The frozen TV state carries no backend label, so an unknown medium is
    never given one here.
    """
    if kind == MEDIUM_FM:
        return FM_BACKEND_LABEL
    return None


def recording_name_guard(kind, name):
    """The frozen medium-appropriate name guard, verbatim in both orders."""
    if kind == MEDIUM_FM:
        return fm_recording_allowed(name)
    if kind == MEDIUM_TV:
        return tv_recording_allowed(name)
    return False


def recording_write(kind, recorded_bytes, chunk_length):
    """The frozen medium-appropriate recording write decision."""
    if kind == MEDIUM_FM:
        return fm_record_write(recorded_bytes, chunk_length)
    if kind == MEDIUM_TV:
        return tv_record_write(recorded_bytes, chunk_length)
    return None


def recording_name(kind, record, subject, session, moment):
    """The frozen medium-appropriate recording-name decision."""
    if kind == MEDIUM_FM:
        return fm_recording_name(record, subject, session, moment)
    if kind == MEDIUM_TV:
        return tv_recording_name(record, subject, session, moment)
    return None


def utc_moment(year, month, day, hour, minute, second):
    """A caller-supplied UTC moment for the naming decisions.

    The frozen code calls ``datetime.now(timezone.utc)`` inside ``start``;
    this port never reads a clock and never touches HOME, so the caller
    supplies the moment (a test-owned fixed value in the offline suite).
    """
    return datetime.datetime(year, month, day, hour, minute, second,
                             tzinfo=datetime.timezone.utc)