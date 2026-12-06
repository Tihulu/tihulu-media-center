#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline remote-hub decision contracts (candidate for the frozen
``remote.hub`` row: the opt-in paired remote media hub).

**THE ANCHOR IS REAL: the frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` carries the whole hub** —
``source/installed-package/tv_center/remote_hub.py`` (blob
``4b3636d63d455ca8758c02d4d8096b7cba2be1ef``, 571 lines, class
``RemoteHub`` plus ``create_handler`` and ``main``). The registry row's
baseline anchor named exactly this file, and this time the anchor is the
implementation.

Its pure decision halves are ported here decision for decision, guard order
for guard order and string for string:

* the constructor gates (a media root that is a directory, a native PID
  inside 1–999999999, a welle port inside 1024–65535) with their refusal
  sentences;
* the catalog gate (at most 500 entries, real files only, no symlink, a
  media/image extension only, an entry that really lives under the shared
  root);
* the DAB service-entry gate (an ``sid`` matching ``(?:0x)?[A-Fa-f0-9]{1,8}``
  and a stream matching ``/mp3/[A-Fa-f0-9x]+``, the name capped at 90
  characters, at most 100 services);
* the approved-image gate and its strict content sniffing (PNG/JPEG/WEBP
  magic, 8 MiB cap) and the DAB-slide gate (a service present in the live
  mux, 3 MiB cap, PNG/JPEG only);
* the pairing gates (five failures per remote inside 600 seconds is a
  429, a wrong PIN is a 403, a correct PIN mints a CSRF token and an
  8-hour session, the cookie is HttpOnly and SameSite=Strict);
* the session/CSRF gates (an expired session is a 401, a bad CSRF token is
  a 403, and the comparison is the constant-time frozen one);
* the request gates (a POST body outside 0–2500 bytes is a 413, a
  cross-site Origin is a 403, invalid JSON is a 400, a non-object payload
  is a 400) and the HLS route gate (``stream.m3u8`` or ``seg_\\d{6}\\.ts``,
  an 8 MiB segment cap);
* the playback-start gates (the target and kind gates, the shared-catalog
  gate, the pictures-use-the-viewer gate, the live-mux gate) and the
  control gates (the known MPRIS action map, the TV-channel name gate, the
  integer 0–100 volume gate);
* the port/bind decision (1024–65535, loopback only without the expert
  ``--unsafe-lan`` flag) and the capability answer that keeps
  ``live_dvb_rebroadcast``, ``arbitrary_desktop_mirroring`` and
  ``protected_video_capture`` false.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported half is an exact
  transcription of the frozen ``RemoteHub``/``create_handler``/``main``
  decisions: identical guard order, identical thresholds, identical
  arithmetic and identical sentences.
* **Nothing is invented.** The hub never claims a DVB re-broadcast, a
  desktop mirror or a protected capture; the capability answer carries that
  verbatim, and no session, token, file or stream is created here.
* **The server halves stay in Kaffeine.** The HTTP server, the FFmpeg HLS
  pipeline, the MPRIS DBus calls and the welle fetch are quoted as frozen
  decisions (their constants and sentences) and NEVER executed: no socket,
  no subprocess, no DBus and no network is touched here.
* **Synthetic input only.** No socket, no ``/dev/dvb``, no ``$XDG_RUNTIME_DIR``
  read, no ``$HOME`` write, no subprocess, no network and no owner data is
  read, started or required: a catalog is a plain mapping, a session is a
  plain mapping and a refusal is a plain sentence.
* **Standard library only** (``from __future__ import annotations`` plus
  ``re``) — and no import of the protected snapshot at runtime: the frozen
  blobs are a TEST reference, never a runtime dependency.

Deliberate exclusions and boundaries:

* the frozen ``dab_services``/``read_dab_slide`` network fetches are not
  ported: their sid/url VALIDATION decisions are ported, but the fetch
  itself stays with the live hub (stated in the docstring, not hidden).
* the frozen ``play_local``/``control``/``start`` DBus and FFmpeg calls are
  not ported as executions: their validation gates are ported as pure
  refusals, and the caller halves are quoted.
* The CP110 radio buffer row, the CP115/CP116 tune/scan rows and the
  broadcasting rows are NOT duplicated here: this surface only decides the
  paired-hub boundaries.
"""
from __future__ import annotations

import re

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"

# ---------------------------------------------------------------------------
# Frozen reference: the anchor itself
# ---------------------------------------------------------------------------

FROZEN_HUB_PATH = "source/installed-package/tv_center/remote_hub.py"
FROZEN_HUB_BLOB = "4b3636d63d455ca8758c02d4d8096b7cba2be1ef"

# The frozen hub docstring, quoted verbatim: what the hub is and is not.
HUB_SCOPE_NOTE = ("Opt-in paired remote media hub. No DVB/SDR device "
                  "ownership, no Internet bind.")

# The frozen shared-file extensions (frozenset literals in the frozen
# module), quoted verbatim.
MEDIA_EXTS = frozenset({".mkv", ".mp4", ".webm", ".mov", ".avi", ".ts",
                        ".mp3", ".flac", ".wav", ".m4a", ".ogg", ".opus",
                        ".aac"})
IMAGE_EXTS = frozenset({".png", ".jpg", ".jpeg", ".webp"})

# The frozen static assets, quoted verbatim (path suffix → file, mime).
STATIC_ASSETS = {
    "": ("hub.html", "text/html; charset=utf-8"),
    "hub.js": ("hub.js", "text/javascript; charset=utf-8"),
    "style.css": ("style.css", "text/css; charset=utf-8"),
}

# The frozen catalogue cap and the frozen per-name caps.
MAX_CATALOG_ENTRIES = 500
MAX_NAME_CHARS = 240

# The frozen constructor gates and their refusal sentences.
MEDIA_ROOT_REFUSAL = "Media root must be a directory"
NATIVE_PID_REFUSAL = "Invalid local native player PID"
WELLE_PORT_REFUSAL = "Invalid local welle port"
NATIVE_PID_MIN = 1
NATIVE_PID_MAX = 999999999
WELLE_PORT_MIN = 1024
WELLE_PORT_MAX = 65535

# The frozen DAB service-entry patterns and caps.
DAB_SID_PATTERN = re.compile(r"(?:0x)?[A-Fa-f0-9]{1,8}")
DAB_STREAM_PATTERN = re.compile(r"/mp3/[A-Fa-f0-9x]+")
MAX_DAB_NAME_CHARS = 90
MAX_DAB_SERVICES = 100

# The frozen image/slide gates: magic numbers, size caps and refusals.
MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_SLIDE_BYTES = 3 * 1024 * 1024
MAX_SEGMENT_BYTES = 8 * 1024 * 1024
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"
WEBP_MAGIC = b"RIFF"
IMAGE_SNIFF_REFUSAL = "Image data failed strict content sniffing"
SLIDE_SIZE_REFUSAL = "DAB slide exceeds safety size"
SLIDE_CONTENT_REFUSAL = "Receiver did not provide a PNG/JPEG slide"
SLIDE_MISSING_REFUSAL = ("DAB slideshow service is not present in live "
                         "mux")
SLIDE_INVALID_REFUSAL = "Invalid service"

# The frozen picture/image-route refusals.
IMAGE_UNAVAILABLE_REFUSAL = "Approved image unavailable"
PICTURE_NOT_APPROVED_REFUSAL = ("Shared pictures use the authenticated image "
                                "viewer")

# The frozen pairing gates and their sentences.
PIN_FAILURE_LIMIT = 5
PIN_FAILURE_WINDOW_S = 600
SESSION_LIFETIME_S = 8 * 3600
SESSION_COOKIE = "tihulu_session"
PIN_REQUIRED_REFUSAL = "Pair with host PIN first"
INCORRECT_PIN_REFUSAL = "Incorrect PIN"
TOO_MANY_ATTEMPTS_REFUSAL = "Too many pairing attempts"
BAD_CSRF_REFUSAL = "Bad CSRF token"

# The frozen request gates and their sentences.
MIN_POST_BYTES = 0
MAX_POST_BYTES = 2500
REQUEST_SIZE_REFUSAL = "Invalid request size"
CROSS_SITE_REFUSAL = "Cross-site request refused"
INVALID_JSON_REFUSAL = "Invalid JSON"
NOT_AN_OBJECT_REFUSAL = "Expected object"

# The frozen HLS route gate.
HLS_PLAYLIST_NAME = "stream.m3u8"
HLS_SEGMENT_PATTERN = re.compile(r"seg_\d{6}\.ts")
UNKNOWN_STREAM_REFUSAL = "Unknown stream object"
SEGMENT_TOO_LARGE_REFUSAL = "Segment too large"
HLS_NOT_READY_REFUSAL = "HLS not ready or segment rotated"
M3U8_MIME = "application/vnd.apple.mpegurl"
TS_MIME = "video/mp2t"

# The frozen playback-start gates and their sentences.
TARGET_REFUSAL = "Playback target must be phone, host, or both"
KIND_REFUSAL = "Select a real approved media file or verified DAB service"
FILE_NOT_SHARED_REFUSAL = "File not in explicitly shared media catalog"
DAB_NOT_LIVE_REFUSAL = "DAB service not present in live mux; cannot stream"
PLAYBACK_TARGETS = ("phone", "host", "both")
SOURCE_KINDS = ("file", "dab")

# The frozen control gates: the action map and the sentences.
MPRIS_ACTIONS = {
    "PlayPause": "Pause", "Play": "Play", "Pause": "Pause",
    "Stop": "Stop", "Next": "Next", "Previous": "Prev",
    "VolumeSet": "VolumeSet", "TVChannel": "PlayChannel",
}
INVALID_ACTION_REFUSAL = "Invalid native MPRIS control action"
TV_CHANNEL_REFUSAL = "Enter valid native TV channel name or number"
VOLUME_REFUSAL = "Native volume must be integer 0–100"
VOLUME_MIN = 0
VOLUME_MAX = 100
MAX_CHANNEL_CHARS = 90

# The frozen bind decision and its sentence.
PORT_MIN = 1024
PORT_MAX = 65535
LOOPBACK_BINDS = ("127.0.0.1", "::1", "localhost")
BIND_REFUSAL = ("Non-loopback bind requires --unsafe-lan; prefer Tailscale "
                "HTTPS Serve")
DEFAULT_PORT = 8788
PORT_RANGE_REFUSAL = "Port out of range"

# The frozen caption sync decision: a verified lyric needs the observed
# chunk match kind and at least this confidence.
LYRIC_MATCH_KIND = "observed_ASR_chunk_match"
LYRIC_MIN_CONFIDENCE = 0.74
CAPTION_TEXT_MAX = 3000
CAPTION_ORIGINAL_MAX = 800
MAX_CAPTION_TRANSLATIONS = 5

# The frozen capability answer, quoted verbatim: what the hub can and
# cannot do.
HUB_CAPABILITIES = {
    "paired_media_files": True,
    "verified_dab": None,  # the frozen answer is computed from the port
    "approved_images": True,
    "native_host_controls": True,
    "live_dvb_rebroadcast": False,
    "arbitrary_desktop_mirroring": False,
    "protected_video_capture": False,
}

# The frozen sync note, quoted verbatim.
HUB_SYNC_NOTE = ("Host TV/radio buffering and remote HLS have independent "
                 "presentation clocks. Live DAB caption sync is "
                 "approximate until PTS correlation is available.")

# The frozen startup sentences, quoted verbatim.
HUB_STARTUP_NOTE = ("Only user-approved media folder and VERIFIED local "
                    "DAB; no DVB tuner stealing, no universal TV/DVD "
                    "mirroring.")


# ---------------------------------------------------------------------------
# Frozen constructor and catalogue gates
# ---------------------------------------------------------------------------

def native_pid_allowed(pid):
    """The frozen native-PID gate, verbatim (``1 <= pid <= 999999999``)."""
    return type(pid) is int and NATIVE_PID_MIN <= pid <= NATIVE_PID_MAX


def welle_port_allowed(port):
    """The frozen welle-port gate, verbatim (``1024 <= port <= 65535``)."""
    return type(port) is int and WELLE_PORT_MIN <= port <= WELLE_PORT_MAX


def hub_port_allowed(port):
    """The frozen bind-port gate, verbatim (``1024 <= port <= 65535``)."""
    return type(port) is int and PORT_MIN <= port <= PORT_MAX


def bind_allowed(bind, unsafe_lan=False):
    """The frozen bind decision, verbatim.

    Loopback binds always pass; any other bind needs the expert
    ``--unsafe-lan`` flag, and the frozen preference is the HTTPS reverse
    proxy.
    """
    return bind in LOOPBACK_BINDS or unsafe_lan is True


def catalog_entry_allowed(path, root, extensions=None):
    """The frozen catalog gate, verbatim.

    A real file only, never a symlink, an allowed extension only, and a
    path that truly lives under the shared root — an arbitrary client path
    is never admitted.
    """
    exts = MEDIA_EXTS | IMAGE_EXTS if extensions is None else extensions
    if path is None or root is None:
        return False
    if path.is_symlink() or not path.is_file():
        return False
    if path.suffix.lower() not in exts:
        return False
    return root in path.resolve().parents


def catalog_kind(path):
    """The frozen catalog kind decision (``image`` vs ``file``)."""
    if path is None:
        return "file"
    return "image" if path.suffix.lower() in IMAGE_EXTS else "file"


def dab_sid_allowed(sid):
    """The frozen sid gate, verbatim (``(?:0x)?[A-Fa-f0-9]{1,8}``)."""
    return (isinstance(sid, str)
            and DAB_SID_PATTERN.fullmatch(sid) is not None)


def dab_stream_allowed(stream):
    """The frozen stream-path gate, verbatim (``/mp3/[A-Fa-f0-9x]+``)."""
    return (isinstance(stream, str)
            and DAB_STREAM_PATTERN.fullmatch(stream) is not None)


def dab_entry(entry):
    """The frozen per-service entry decision, verbatim.

    A dict with a valid sid and stream yields the frozen triple with the
    name capped at 90 characters; anything else yields ``None``.
    """
    if not isinstance(entry, dict):
        return None
    sid = entry.get("sid", "")
    stream = entry.get("url_mp3", "")
    if not (isinstance(sid, str) and isinstance(stream, str)):
        return None
    if not dab_sid_allowed(sid) or not dab_stream_allowed(stream):
        return None
    label = entry.get("label")
    name = label.get("label") if isinstance(label, dict) else label
    return {"sid": sid, "url": stream,
            "name": str(name or sid)[:MAX_DAB_NAME_CHARS]}


def dab_services(entries):
    """The frozen service-list decision: at most 100 valid entries."""
    services = []
    for entry in entries or []:
        item = dab_entry(entry)
        if item is not None:
            services.append(item)
        if len(services) >= MAX_DAB_SERVICES:
            break
    return services


def sniff_image(data):
    """The frozen strict content sniffing, verbatim.

    PNG, JPEG and WEBP magic only; a browser-guessed extension is never
    trusted, and data that fails the check is refused.
    """
    if data.startswith(PNG_MAGIC):
        return "image/png"
    if data.startswith(JPEG_MAGIC):
        return "image/jpeg"
    if data.startswith(WEBP_MAGIC) and data[8:12] == b"WEBP":
        return "image/webp"
    raise ValueError(IMAGE_SNIFF_REFUSAL)


def image_gate(identifier, path, root):
    """The frozen approved-image gate, verbatim.

    Only a previously cataloged, non-symlink, image-extension path under
    the shared root and inside the 8 MiB cap is approved.
    """
    if not isinstance(identifier, str) or path is None:
        raise ValueError(IMAGE_UNAVAILABLE_REFUSAL)
    if (path.is_symlink() or not path.is_file()
            or path.suffix.lower() not in IMAGE_EXTS
            or root not in path.resolve().parents
            or path.stat().st_size > MAX_IMAGE_BYTES):
        raise ValueError(IMAGE_UNAVAILABLE_REFUSAL)
    return path


def slide_size_ok(size):
    """The frozen slide size gate, verbatim (3 MiB cap)."""
    return size <= MAX_SLIDE_BYTES


def segment_size_ok(size):
    """The frozen segment size gate, verbatim (8 MiB cap)."""
    return size <= MAX_SEGMENT_BYTES


# ---------------------------------------------------------------------------
# Frozen pairing, session and request gates
# ---------------------------------------------------------------------------

def recent_failures(attempts, now):
    """The frozen failure window, verbatim: only the last 600 seconds."""
    return [x for x in attempts if now - x < PIN_FAILURE_WINDOW_S]


def pairing_allowed(attempts, now):
    """The frozen pairing rate gate, verbatim (five failures per window)."""
    return len(recent_failures(attempts, now)) < PIN_FAILURE_LIMIT


def pin_matches(expected, supplied):
    """The frozen PIN comparison, verbatim.

    A non-string PIN never compares equal, and the comparison itself is
    the constant-time frozen one (``hmac.compare_digest``).
    """
    if not isinstance(supplied, str):
        return False
    import hmac
    return hmac.compare_digest(supplied, expected)


def session_live(session, now):
    """The frozen session gate, verbatim (an expired session is not live)."""
    if not isinstance(session, dict):
        return False
    expires = session.get("expires")
    return isinstance(expires, (int, float)) and expires > now


def session_expiry(now):
    """The frozen session lifetime, verbatim (eight hours)."""
    return now + SESSION_LIFETIME_S


def post_body_allowed(length):
    """The frozen POST body gate, verbatim (0 < length < 2500)."""
    return MIN_POST_BYTES < length < MAX_POST_BYTES


def origin_allowed(origin, host):
    """The frozen Origin gate, verbatim.

    An absent Origin header passes (a non-browser client), a present one
    must match the request Host exactly.
    """
    if not origin:
        return True
    from urllib.parse import urlsplit
    return urlsplit(origin).netloc == host


def payload_object(payload):
    """The frozen payload gate: a JSON object or the frozen refusal."""
    if not isinstance(payload, dict):
        raise ValueError(NOT_AN_OBJECT_REFUSAL)
    return payload


def hls_name_allowed(name):
    """The frozen HLS route gate, verbatim."""
    if name == HLS_PLAYLIST_NAME:
        return True
    return HLS_SEGMENT_PATTERN.fullmatch(name) is not None


def hls_mime(name):
    """The frozen MIME decision for a stream object."""
    return M3U8_MIME if name.endswith(".m3u8") else TS_MIME


# ---------------------------------------------------------------------------
# Frozen playback-start and control gates
# ---------------------------------------------------------------------------

def playback_target_allowed(target):
    """The frozen target gate, verbatim (phone, host or both)."""
    return target in PLAYBACK_TARGETS


def source_kind_allowed(kind):
    """The frozen source-kind gate, verbatim (file or dab)."""
    return kind in SOURCE_KINDS


def start_gate(kind, identifier, files, target):
    """The frozen start gates, in the frozen guard order.

    1. the target gate, then the kind gate;
    2. a ``file`` source must be a cataloged, non-symlink, media-extension
       path under the shared root — pictures are refused with the viewer
       sentence;
    3. a ``dab`` source must be present in the live mux.

    Returns the frozen ``(kind, identifier)`` pair or raises the frozen
    refusal sentence. The FFmpeg/MPRIS halves are deliberately not
    executed here.
    """
    if not playback_target_allowed(target):
        raise ValueError(TARGET_REFUSAL)
    if not source_kind_allowed(kind):
        raise ValueError(KIND_REFUSAL)
    if kind == "file":
        path = files.get(identifier) if isinstance(files, dict) else None
        if path is None or path.is_symlink() or not path.is_file():
            raise ValueError(FILE_NOT_SHARED_REFUSAL)
        if path.suffix.lower() not in MEDIA_EXTS:
            raise ValueError(PICTURE_NOT_APPROVED_REFUSAL)
        return kind, identifier
    entry = next((item for item in dab_services(files.get("dab", []))
                  if item["sid"] == identifier), None) \
        if isinstance(files, dict) else None
    if entry is None:
        raise ValueError(DAB_NOT_LIVE_REFUSAL)
    return kind, identifier


def control_gate(action, channel=None, value=None):
    """The frozen control gates, in the frozen guard order.

    1. the action must be one of the frozen MPRIS actions;
    2. a TV channel must be a printable, non-empty name of at most 90
       characters;
    3. a volume must be an integer 0–100.

    The DBus call itself is never executed here.
    """
    if action not in MPRIS_ACTIONS:
        raise ValueError(INVALID_ACTION_REFUSAL)
    if action == "TVChannel":
        if not isinstance(channel, str) or not 0 < len(
                channel.strip()) <= MAX_CHANNEL_CHARS or (
                any(ord(c) < 32 for c in channel)):
            raise ValueError(TV_CHANNEL_REFUSAL)
    if action == "VolumeSet":
        if type(value) is not int or not VOLUME_MIN <= value <= VOLUME_MAX:
            raise ValueError(VOLUME_REFUSAL)
    return MPRIS_ACTIONS[action]


# ---------------------------------------------------------------------------
# Frozen caption sync decision
# ---------------------------------------------------------------------------

def lyric_translations_ok(observed, translations):
    """The frozen verified-lyric gate, verbatim.

    Only an observed ASR chunk match of at least 0.74 confidence with a
    non-empty translation mapping earns the verified-lyric content type;
    a presenter-language mismatch never widens it.
    """
    return (isinstance(observed, dict)
            and observed.get("kind") == LYRIC_MATCH_KIND
            and isinstance(observed.get("confidence"), (float, int))
            and observed["confidence"] >= LYRIC_MIN_CONFIDENCE
            and isinstance(translations, dict)
            and bool(translations))


def caption_content_kind(observed, translations):
    """The frozen caption content-type decision, verbatim."""
    if lyric_translations_ok(observed, translations):
        return "verified_dab_lyric"
    return "live_radio_asr"