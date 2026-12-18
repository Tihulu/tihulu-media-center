#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline DAB/DLS/MOT read-only bridge contracts (candidate for the
frozen ``radio.dab`` row: DAB+ service selection, favourites, library, SNR,
DLS and slideshow).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's DAB read-only decoder bridge. The registry row carries the label
DOC_ONLY, but the anchor is a REAL implementation, so its pure decision
contracts are ported here, decision for decision, string for string, bound for
bound and guard order for guard order, on caller-supplied SYNTHETIC input
only:

* ``textcenter/dab_bridge.py`` (frozen ref ``7821769…``, blob
  ``fa4aeb204333668f753f64608c1724b30a37258a``, registry anchor line 1) — the
  bridge itself, a READ-ONLY client of an ALREADY-RUNNING welle-cli web
  receiver on ``127.0.0.1:7979``:
  * ``clean_text`` (its own companion ``textcenter/core.py``, blob
    ``3e13a5bca174d78b646981e46472e683a1474d4b``, line 34) — the whitespace
    collapse and character bound behind every decoder label, ported verbatim
    as ``clean_text``;
  * ``_label`` (line 52) — the decoder label selection ORDER
    (``utf8label``, ``utf8_label``, ``label``, ``text``, ``shortlabel``), the
    recursive mapping walk and the "" fallback, ported as ``decoder_label``;
  * ``_safe_sid`` (line 62) — the service-id shape contract
    (``0x[0-9a-fA-F]{4,8}``), ported as ``safe_sid``;
  * ``_real_timestamp`` (line 68) — the decoder-reported time contract:
    a real ``int``/``float`` inside the frozen 1_500_000_000–4_100_000_000
    window becomes a UTC ISO-8601 seconds string, anything else (including a
    boot-uptime clock, a bool or a string) becomes ``None`` so it can never be
    archived as a receive time, ported as ``decoder_timestamp``;
  * ``parse_mux`` (line 77) — the complete mux-JSON decision: the 350 000-byte
    payload cap, the two JSON refusals, the welle-cli identity refusal, the
    128-record service bound, the channel preset regex whose failure degrades
    to ``UNKNOWN`` instead of guessing a frequency, the ensemble label and
    every derived per-service row (sid, name with the frozen
    "Unlabelled decoded service" fallback, the 512-character DLS label, the
    two decoder timestamps, the 80-character program type and the
    ``audio_advertised`` flag), ported verbatim;
  * the capability statements of that result (``already_running_welle_cli``,
    ``radio_not_retuned`` and ``not_official_alert``) and the derived
    ``frequency_hz`` preset lookup, ported unchanged;
  * ``_local_get``'s path allow-list (line 36) — the only three request
    shapes this bridge may ever issue, and its refusal message, ported as
    ``local_endpoint_allowed``/``local_endpoint_refusal``;
  * ``refresh``'s decision half (line 125) — the 48-service archive cap, the
    frequency precondition, the frozen ``welle:<channel>:<sid>`` source id,
    the DLS archive condition (a non-empty label AND a genuine decoder time),
    the MOT slide condition and its frozen endpoint, the frozen event/save
    field values and the "Unknown channel frequency" archive notice, ported as
    ``archive_plan`` (the ported half of ``refresh``);
  * the frozen slide floor decision (``if len(raw)<40: continue``, line 148)
    and the frozen ``MAX_IMAGE`` slide fetch limit (companion
    ``textcenter/media.py``, blob ``f68884f2118a46a8825988f02d59f958dc72c192``),
    ported as ``mot_slide_accepted`` and ``SLIDE_FETCH_LIMIT``;
  * the frozen ``/channel`` normalization (line 126: ASCII-decode, strip,
    upper-case) that decides which channel name reaches the preset lookup,
    ported as ``normalized_channel``.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported decision is an exact
  transcription of the frozen anchor: identical regexes, identical bounds,
  identical guard order, identical refusal strings, identical result keys and
  identical event/save field values. The offline suite proves it by running
  the frozen blob and this module on the SAME synthetic mux payloads, service
  records, timestamps, labels and channel names and comparing outputs exactly,
  and by quoting every frozen string, bound and guard order from the blob's
  own source text.
* **Synthetic input only.** No welle-cli, no SDR, no ``/dev`` node, no
  ``127.0.0.1:7979`` connection, no browser, no archive write, no HOME and no
  owner data is read, started or required: payloads are plain JSON ``bytes``,
  channels are plain strings, timestamps are plain ints/floats and plans are
  plain dicts of plain values.
* **The IO halves stay in the live bridge.** The frozen ``_local_get``'s
  proxy-disabling opener, its redirect-refusing handler, the GET request with
  its Accept header and 1.3-second timeout, the non-200 and unreachable
  refusals, the ``response.read(limit+1)`` size check, ``refresh``'s fetcher
  calls and its ``store.import_data``/``MediaStore.save`` persistence (the
  validated PNG/JPEG image check, the SQL insert, the 120-image retention
  bound) are HTTP, file and database actions this offline surface
  deliberately does NOT decide and never performs; they are quoted and
  parity-tested through the frozen code — the frozen ``DABReader.refresh`` is
  executed verbatim against synthetic fetchers over a test-owned archive —
  instead of being silently re-implemented.
* **Nothing is invented.** The two channel presets, the 350 000-byte mux cap,
  the 128-record bound, the 48-service archive cap, the 40-byte slide floor,
  the 320 KiB slide limit, the label bounds, the timestamp window, the
  "Unlabelled decoded service" fallback and every refusal, provenance and
  notice string are the frozen constants. No third preset, no retune, no
  welle-cli start, no background polling, no posted ``/channel`` and no
  fabricated receive frequency is added here, exactly like the frozen anchor.
* **Standard library only**, no imports outside it, and no import of the
  protected snapshot at runtime: the frozen blobs are a TEST reference, never
  a runtime dependency.

This is an offline contract surface. It is NOT the live DAB receiver, NOT a
retune, NOT a DAB+ service claim and NOT a reception-quality claim: the actual
decoder process, the physical reception and the archived library contents
remain separate owner-authorized acceptance gates. Journaline is not
implemented here, exactly as in the frozen anchor.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# Frozen constants (dab_bridge.py, 7821769…, module level; media.py MAX_IMAGE)
# ---------------------------------------------------------------------------

# The frozen verified channel presets: other channels can be VIEWED, but are
# NOT archived with a fabricated receive frequency.
DAB_HZ = {"5C": 178_352_000, "11D": 222_064_000}

# The frozen always-loopback endpoint of the ALREADY-RUNNING welle-cli web
# receiver. Quoted as a label only: this surface never builds a request, an
# opener or a connection.
WELLE_BASE = "http://127.0.0.1:7979"
# The frozen per-request byte limits: the mux JSON is capped at 350 000 B
# (dab_bridge.py line 23), the channel name at 64 B (line 126) and a MOT
# slide at the companion media.py MAX_IMAGE (320 KiB, line 147).
MUX_LIMIT = 350_000
CHANNEL_FETCH_LIMIT = 64
SLIDE_FETCH_LIMIT = 320 * 1024

# The frozen record bounds: at most 128 service records in one mux document
# (line 90) and at most 48 archived per refresh (line 131).
MAX_SERVICE_RECORDS = 128
ARCHIVE_SERVICE_LIMIT = 48

# The frozen label bounds: a decoder label is 160 characters unless it is a
# DLS label (512, line 104) or a program type (80, line 107).
LABEL_LIMIT = 160
DLS_LABEL_LIMIT = 512
PTY_LABEL_LIMIT = 80
# The frozen slide floor: a shorter response is treated as no image at all.
MIN_SLIDE_BYTES = 40

# The frozen channel preset shape: a DAB block 5–9 or 10–13 with an upper-case
# hexadecimal sub-channel letter. Anything else degrades to UNKNOWN.
_CHANNEL_RE = re.compile(r"(?:[5-9]|1[0-3])[A-F]")
# The frozen service-id shape (line 63).
_SID_RE = re.compile(r"0x[0-9a-fA-F]{4,8}")
# The frozen slide request shape, used by the path allow-list (line 36).
_SLIDE_PATH_RE = re.compile(r"/slide/0x[0-9a-fA-F]{4,8}")
# The frozen label selection order (line 56).
_LABEL_KEYS = ("utf8label", "utf8_label", "label", "text", "shortlabel")

# The frozen capability statements of a bridge result.
RECEIVER_STATEMENT = "already_running_welle_cli"
RADIO_NOT_RETUNED = True
NOT_OFFICIAL_ALERT = True
# The frozen degradation channel name, the unlabelled-service fallback and
# the frozen archive notice.
UNKNOWN_CHANNEL = "UNKNOWN"
UNLABELLED_SERVICE = "Unlabelled decoded service"
ARCHIVE_NOTICE = ("Unknown channel frequency; displayed data not archived")

# The frozen archive event/save field values (lines 137–152).
DLS_TITLE = "DAB+ DLS dynamic label"
DLS_LANGUAGE = "und"
DLS_MEDIUM = "dab_dls"
MOT_MEDIUM = "dab_mot"
DLS_PROVENANCE = ("welle-cli mux.json; read-only local DAB decoder bridge")
MOT_PROVENANCE = "welle-cli MOT slideshow; read-only local receiver"
# The frozen source-id rule (line 134).
SOURCE_ID_TEMPLATE = "welle:{channel}:{sid}"

# ---------------------------------------------------------------------------
# Frozen refusals (dab_bridge.py, 7821769…)
# ---------------------------------------------------------------------------

# The pure request-shape refusal (line 37). The three HTTP-level refusals
# below are the network half and are QUOTED, never decided here.
UNSUPPORTED_ENDPOINT_REFUSAL = "Unsupported local welle-cli path"
MUX_TOO_LARGE_REFUSAL = "DAB service JSON too large"
INVALID_JSON_REFUSAL = "Invalid welle-cli JSON"
INVALID_MUX_REFUSAL = "Invalid DAB mux object"
NON_WELLE_REFUSAL = "Refusing non-welle-cli local endpoint"
EXCESSIVE_SERVICES_REFUSAL = "Invalid or excessive DAB service records"


class DABError(RuntimeError):
    """The frozen bridge error type (dab_bridge.py, line 26).

    Same base and same name, so a caller can tell a refusal from a crash
    exactly like the live bridge; the messages are the frozen strings.
    """


# ---------------------------------------------------------------------------
# Frozen label and value decisions
# ---------------------------------------------------------------------------

def utc_now():
    """The frozen companion ``utc_now`` (core.py, line 30), verbatim."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def clean_text(value, limit=4000):
    """The frozen ``core.clean_text``, verbatim.

    The companion's whitespace collapse and character bound behind every
    decoder label: a non-string is empty and every whitespace run becomes a
    single space before the frozen truncation.
    """
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()[:limit]


def decoder_label(value, limit=LABEL_LIMIT):
    """The frozen ``_label`` decision, verbatim.

    A string is cleaned and bounded; a mapping is walked in the frozen key
    order — ``utf8label``, ``utf8_label``, ``label``, ``text``,
    ``shortlabel`` — and the FIRST present key wins, recursively; anything
    else (``None``, a number, a list) is the empty string, never a guess.
    """
    if isinstance(value, str):
        return clean_text(value, limit)
    if isinstance(value, dict):
        for key in _LABEL_KEYS:
            if key in value:
                return decoder_label(value[key], limit)
    return ""


def safe_sid(value):
    """The frozen ``_safe_sid`` decision, verbatim.

    Only a ``0x``-prefixed 4-to-8 hexadecimal digit string is a DAB service id
    this surface may mention; every other shape (int, bare hex, wrong length,
    upper/lower mix beyond the frozen character class, list, dict) is
    discarded, so a malformed record never enters an archive.
    """
    if isinstance(value, str) and _SID_RE.fullmatch(value):
        return value
    return None


def decoder_timestamp(epoch):
    """The frozen ``_real_timestamp`` decision, verbatim.

    Only a real ``int``/``float`` inside the frozen 2017-07–2100 window is a
    decoder-reported time and is converted to a UTC ISO-8601 seconds string.
    Anything else — a bool, a string, a list, an out-of-window or overflowing
    value — becomes ``None``, so an uptime clock or a fabricated time can
    never be archived as a receive time.
    """
    if type(epoch) not in (int, float) or not 1_500_000_000 <= epoch <= 4_100_000_000:
        return None
    try:
        return datetime.fromtimestamp(epoch, timezone.utc).isoformat(
            timespec="seconds")
    except (ValueError, OverflowError, OSError):
        return None


def mot_slide_accepted(raw):
    """The frozen slide floor decision (line 148), verbatim.

    A response shorter than 40 bytes is not an image; the frozen validation
    of a genuine PNG/JPEG slide stays in the live ``MediaStore.save``.
    """
    return len(raw) >= MIN_SLIDE_BYTES


def channel_label(raw):
    """The frozen ``/channel`` answer normalization, verbatim (line 126).

    The live bridge decodes the channel answer as ASCII (broken bytes are
    dropped, never repaired), strips surrounding whitespace and upper-cases
    it, so exactly this normalized text reaches the preset regex and the
    ``welle:<channel>:<sid>`` source ids. The HTTP read of ``/channel``
    itself is the quoted network half.
    """
    return raw.decode("ascii", errors="ignore").strip().upper()


def normalized_channel(channel):
    """The frozen channel-name decision, verbatim (line 126 + 92–93).

    The live bridge first normalizes the ``/channel`` answer (ASCII-decode,
    strip, upper-case); this half then applies the frozen preset regex to the
    normalized name. A non-preset channel is reported as ``UNKNOWN`` instead
    of guessing a receive frequency, and a non-string raises the frozen
    ``TypeError`` from the regex rather than being silently coerced.
    """
    if not _CHANNEL_RE.fullmatch(channel):
        return UNKNOWN_CHANNEL
    return channel


def service_source_id(channel, sid):
    """The frozen ``welle:<channel>:<sid>`` source-id rule (line 134)."""
    return SOURCE_ID_TEMPLATE.format(channel=channel, sid=sid)


# ---------------------------------------------------------------------------
# Frozen request-shape allow-list (the pure half of _local_get)
# ---------------------------------------------------------------------------

def local_endpoint_allowed(path):
    """The frozen local-endpoint allow-list, verbatim (line 36).

    Exactly three request shapes may ever leave the live bridge: the fixed
    ``/channel`` and ``/mux.json`` reads and a slide read of a safe
    ``0x``-prefixed 4-to-8 hexadecimal digit service id. A foreign path, a
    posted ``/channel``, a retune, a non-slide image path or any traversal
    attempt is refused before a request exists. The HTTP GET itself — the
    proxy-disabling opener, the redirect refusal, the timeout, the non-200
    and unreachable refusals, the bounded read — is the quoted network half.
    """
    return (path in ("/channel", "/mux.json")
            or _SLIDE_PATH_RE.fullmatch(path) is not None)


def local_endpoint_refusal(path):
    """The frozen refusal for a disallowed local endpoint, or ``None``."""
    if local_endpoint_allowed(path):
        return None
    return UNSUPPORTED_ENDPOINT_REFUSAL


# ---------------------------------------------------------------------------
# Frozen mux-JSON decision (parse_mux)
# ---------------------------------------------------------------------------

def parse_mux(payload, channel):
    """The frozen ``parse_mux``, verbatim.

    Decides everything that can be decided from the welle-cli mux document
    and a channel name: the payload cap, the JSON and object refusals, the
    welle-cli identity refusal (a foreign local endpoint is never parsed as
    DAB data), the service-record bound, the channel preset degradation and
    every derived per-service row. ``checked_at`` is the frozen wall-clock
    field of the live result; every other key is a pure decision.
    """
    if len(payload) > MUX_LIMIT:
        raise DABError(MUX_TOO_LARGE_REFUSAL)
    try:
        obj = json.loads(payload)
    except (ValueError, UnicodeError) as exc:
        raise DABError(INVALID_JSON_REFUSAL) from exc
    if not isinstance(obj, dict):
        raise DABError(INVALID_MUX_REFUSAL)
    software = ((obj.get("receiver") or {}).get("software")
                if isinstance(obj.get("receiver"), dict) else None)
    name = software.get("name", "") if isinstance(software, dict) else ""
    if not isinstance(name, str) or not name.lower().startswith("welle"):
        raise DABError(NON_WELLE_REFUSAL)
    services = obj.get("services")
    if not isinstance(services, list) or len(services) > MAX_SERVICE_RECORDS:
        raise DABError(EXCESSIVE_SERVICES_REFUSAL)
    channel = normalized_channel(channel)
    ensemble = decoder_label(
        (obj.get("ensemble") or {}).get("label")
        if isinstance(obj.get("ensemble"), dict) else None)
    items = []
    for svc in services:
        if not isinstance(svc, dict):
            continue
        sid = safe_sid(svc.get("sid"))
        if not sid:
            continue
        items.append({
            "sid": sid,
            "name": decoder_label(svc.get("label")) or UNLABELLED_SERVICE,
            "dls": decoder_label(svc.get("dls_label"), DLS_LABEL_LIMIT),
            "dls_received_at": decoder_timestamp(svc.get("dls_time")),
            "mot_received_at": decoder_timestamp(svc.get("mot_time")),
            "program_type": decoder_label(svc.get("ptystring"), PTY_LABEL_LIMIT),
            "audio_advertised": bool(svc.get("url_mp3")),
        })
    return {
        "receiver": RECEIVER_STATEMENT, "channel": channel,
        "frequency_hz": DAB_HZ.get(channel),
        "ensemble": ensemble, "services": items,
        "checked_at": utc_now(), "radio_not_retuned": RADIO_NOT_RETUNED,
        "not_official_alert": NOT_OFFICIAL_ALERT,
    }


# ---------------------------------------------------------------------------
# Frozen archive decision (the pure half of DABReader.refresh)
# ---------------------------------------------------------------------------

def archive_plan(mux, include_images=True):
    """The pure half of the frozen ``DABReader.refresh``, verbatim.

    Decides, from an already-parsed mux result, which decoded services the
    live bridge would archive: at most the frozen 48 services per refresh,
    and only when the channel has a known preset frequency — an UNKNOWN
    channel is displayed but never archived with a fabricated frequency, and
    raises the frozen archive notice instead. For each in-scope service the
    plan carries the frozen DLS archive event (only when a non-empty label
    AND a genuine decoder-reported time are both present) and the frozen MOT
    slide save (only when a genuine slide time is present and images were
    requested), each with the frozen source id, field values and provenance.

    What is NOT decided here, exactly like the live caller's own halves: the
    ``/channel`` and ``/mux.json`` reads, the slide fetch, the image
    validation, the ``store.import_data`` and ``MediaStore.save`` writes, and
    therefore the frozen ``saved_mot_images`` counter (a planned slide that
    is shorter than 40 bytes or fails the PNG/JPEG validation is fetched and
    then skipped by the live half). The plan reports the slide floor and the
    fetch limit so the caller applies the same decision.
    """
    channel = mux["channel"]
    frequency = mux["frequency_hz"]
    events = []
    slides = []
    for service in mux["services"][:ARCHIVE_SERVICE_LIMIT]:
        if not frequency:
            continue
        sid = service["sid"]
        source = service_source_id(channel, sid)
        if service["dls"] and service["dls_received_at"]:
            events.append({
                "source_id": source, "title": DLS_TITLE,
                "body": service["dls"], "station": service["name"],
                "language": DLS_LANGUAGE, "frequency_hz": frequency,
                "medium": DLS_MEDIUM, "provenance": DLS_PROVENANCE,
                "received_at": service["dls_received_at"],
            })
        if include_images and service["mot_received_at"]:
            slides.append({
                "endpoint": "/slide/" + sid, "medium": MOT_MEDIUM,
                "station": service["name"], "source_id": source,
                "frequency_hz": frequency,
                "received_at": service["mot_received_at"],
                "provenance": MOT_PROVENANCE,
            })
    return {
        "channel": channel, "frequency_hz": frequency,
        "receiver": RECEIVER_STATEMENT, "radio_not_retuned": RADIO_NOT_RETUNED,
        "not_official_alert": NOT_OFFICIAL_ALERT,
        "imported_dls": len(events), "dls_events": events, "mot_slides": slides,
        "mot_slide_floor_bytes": MIN_SLIDE_BYTES,
        "mot_slide_fetch_limit": SLIDE_FETCH_LIMIT,
        "archive_notice": (ARCHIVE_NOTICE if not frequency else None),
    }