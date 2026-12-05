#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline FM RDS/DLS read-only receive contracts (candidate for the frozen
``radio.rds.dls`` row: RDS programme service name, RadioText, RT+ items and
the RDS2 RFT image promotion into the local text archive).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's FM RDS read-only capture. The registry row carries the label
DOC_ONLY, but the anchor is a REAL implementation, so its pure decision
contracts are ported here, decision for decision, string for string, bound for
bound and guard order for guard order, on caller-supplied SYNTHETIC input
only:

* ``textcenter/fm_rds.py`` (frozen ref ``7821769…``, blob
  ``954515c32e4ea3c7ca8543516579cc189847653e``, registry anchor line 49 —
  which is the ``def build_commands`` line of a real decoder bridge, not a
  documentation marker) — the explicit, bounded, receive-only capture
  (``rtl_fm -> redsea`` JSON) behind ``FM RadioText``:
  * ``validate_request`` (lines 38–47) — the frequency/duration validation and
    the derived integer hertz value, ported verbatim as ``validate_request``;
  * the ``rds2_images`` Boolean check of ``start`` (line 185) — the option
    validation that precedes every device half, ported as
    ``validate_rds2_option``;
  * the pure preflight ORDER of ``start`` (lines 184–192: validate the request,
    validate the option, check the running session, then the availability
    capability decision) ported as ``start_gate``, whose busy-session and
    not-ready refusals are raised as the same frozen messages through the
    offline ``CaptureRefusal`` stand-in, never as the live ``CaptureError``;
  * ``build_commands`` (lines 49–58) — the complete decoder argv decision (the
    bounded frequency guard and both argv lists, including the conditional
    ``--streams`` argument), ported verbatim as ``build_commands``. The frozen
    module docstring's promise of no shell interpolation is preserved: argv
    lists only, never a command string;
  * ``decode_rds_group`` (lines 60–113) — the complete decoder decision: the
    non-object refusal, the station label with its 80-character bound and the
    frozen ``FM <frequency> MHz`` fallback, the RadioText/PS/label flags, the
    RT+ ``radiotext_plus.tags`` order and bounds (12 tags, the two accepted
    content-types, the control-character strip, the 250-character value bound,
    the ``Artist: ``/``Title: `` prefixes), the 1000-character RadioText bound,
    the metadata rows (programme type at 80 characters, and the traffic/music
    flags that are reported only when redsea decoded a real Boolean), the body
    ordering, the terminal-escape strip, the PI shape decision
    (``0x[0-9a-fA-F]{4}``), the title order, the ``und`` language (no invented
    language detection) and every frozen field value of the archive event,
    ported verbatim;
  * ``availability`` (lines 150–167) — the capability statement decision:
    Linux-only, exactly one RTL2832U-compatible device, contention names, the
    two missing-executable refusals and the ready statement (which explicitly
    does NOT claim device ownership or RF reception), ported as
    ``availability`` with the inventory/conflicts/lookup halves as REQUIRED
    arguments so no real device, process table or ``PATH`` is ever consulted;
  * ``_save_group``'s image half (lines 273–291) — the RDS2 RFT decision: the
    companion extraction (``textcenter/media.py``, blob
    ``f68884f2118a46a8825988f02d59f958dc72c192``, line 127), the station
    fallback, the ``fm_rds2:`` source id with the frozen ``0x``+length-6 rule
    and every frozen save field, ported as ``rds2_image_plan``;
  * the dedup fingerprint and saturation decision of ``_save_group``
    (lines 295–298) — the frozen event identity and the
    ``MAX_EVENT_ITEMS`` bound, ported as ``record_fingerprint``/
    ``record_admitted``;
  * the frozen capability statements of a session snapshot (lines 232–235):
    ``decoder_kind`` and ``source_trust``, ported as ``DECODER_KIND`` and
    ``SOURCE_TRUST``;
  * the bounded decoder-line decision of ``_worker`` (lines 397–402 and
    414–418) — one JSON line is decoded only when it is at most the frozen
    8192-byte limit, or the 500 000-byte limit when RDS2 image groups were
    requested, ported as ``json_line_accepted``.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported decision is an exact
  transcription of the frozen anchor: identical bounds, identical guard order,
  identical refusal strings, identical result keys and identical event/save
  field values. The offline suite proves it by running the frozen blob and
  this module on the SAME synthetic RDS groups, frequencies, durations, option
  flags and inventories and comparing outputs exactly, and by quoting every
  frozen string, bound and guard order from the blob's own source text.
* **Synthetic input only.** No rtl_fm, no redsea, no RTL-SDR, no ``/dev``
  node, no cooperative lock file, no browser, no archive write, no HOME and no
  owner data is read, started or required: groups are plain JSON objects,
  frequencies are plain ints/floats and inventories are plain dicts.
* **The device and process halves stay in the live supervisor.** The frozen
  ``FMRSDSupervisor.start``/``stop``/``status`` thread and mutex machine, the
  cooperative ``flock`` in ``_acquire_lock``, the ``shutil.which`` executable
  lookup, the ``rtl_fm``/``redsea`` process spawn and the pipe/selector loop of
  ``_worker``, and the ``store.import_data``/``MediaStore.save`` persistence
  (the base64 decode, the PNG/JPEG magic check, the 40 B–320 KiB bound, the SQL
  insert and the 120-image retention bound) are device, process, file and
  database actions this offline surface deliberately does NOT decide and never
  performs; they are quoted and parity-tested through the frozen code — the
  frozen ``availability``, the frozen ``start`` refusal path and the frozen
  ``_worker`` are executed verbatim against synthetic inventories, synthetic
  ``Popen`` stand-ins that never exec anything and recording store/media
  stand-ins — instead of being silently re-implemented.
* **Nothing is invented.** The 87.5–108.0 MHz band, the 10–90 second window,
  the 80/250/1000/12 character bounds, the 8192/500 000-byte line limits, the
  100-archive-event bound, the idle window, the ``und`` language, the
  ``redsea JSON via local rtl_fm receiver`` provenance and every refusal,
  notice and capability string are the frozen constants. No third content-type,
  no language detection, no traffic-alert escalation, no station-name guess, no
  invented PI, no background scan, no preemptive retune, no welle/rtl_fm start
  and no fabricated receive time is added here, exactly like the frozen anchor.
* **Standard library only**, no imports outside it, and no import of the
  protected snapshot at runtime: the frozen blobs are a TEST reference, never
  a runtime dependency.

This is an offline contract surface. It is NOT the live RDS receiver, NOT an
RF reception claim, NOT a traffic-alert or Emergency Center warning and NOT a
station identity claim: the actual decoder process, the physical reception and
the archived library contents remain separate owner-authorized acceptance
gates. RDS group text stays broadcaster-provided and unauthenticated, exactly
as the frozen anchor requires.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

# ---------------------------------------------------------------------------
# Frozen constants (fm_rds.py, 7821769…, module level)
# ---------------------------------------------------------------------------

# The frozen capture window bound in seconds (line 32) and the frozen idle
# window in seconds (line 35): one explicit, user-started session.
MAX_DURATION = 90
IDLE_SECONDS = 12.0
# The frozen per-decoder-line limits (lines 33, 397–402): RDS2 image groups are
# the only reason a line may exceed the plain JSON limit.
MAX_JSON_LINE = 500_000
PLAIN_JSON_LINE_LIMIT = 8192
# The frozen per-session archive bound (line 34).
MAX_EVENT_ITEMS = 100

# The frozen label bounds of a decoded event (lines 65, 79, 84, 89).
STATION_LIMIT = 80
RICH_VALUE_LIMIT = 250
RADIOTEXT_LIMIT = 1000
PROGRAMME_TYPE_LIMIT = 80
# The frozen RT+ tag bound (line 74): only the first twelve tags are decoded.
RICH_TAG_LIMIT = 12

# The frozen capability statements of a session snapshot (lines 232–235).
DECODER_KIND = "rtl_fm_plus_redsea"
SOURCE_TRUST = "received_rf_not_official_alert"

# The frozen archive event field values (lines 104–112).
EVENT_MEDIUM = "fm_rds"
EVENT_LANGUAGE = "und"
EVENT_PROVENANCE = "redsea JSON via local rtl_fm receiver"
EVENT_TITLE_TEXT = "FM RadioText"
EVENT_TITLE_RICH = "FM RadioText+"
EVENT_TITLE_LABEL = "RDS station label"
# The frozen RDS2 image save field values (lines 282–286).
IMAGE_MEDIUM = "fm_rds2_logo"
IMAGE_PROVENANCE = "redsea RDS2 RFT image via local RTL-SDR; source not authenticated"

# The frozen availability capability refusals (lines 153–167). Quoted as
# labels: this surface never inspects a device, a process table or a PATH.
LINUX_ONLY_REFUSAL = "This RF backend currently supports Linux only"
SINGLE_DEVICE_REFUSAL = "Exactly one RTL2832U-compatible USB device is required"
CONTENTION_REFUSAL = ("SDR reserved/possibly in use by {names}. Stop it "
                      "manually or use a separate receiver.")
RTL_FM_MISSING_REFUSAL = "rtl_fm is missing"
REDSEA_MISSING_REFUSAL = "redsea is missing: install it before starting FM RadioText"
READY_REASON = ("Executable and USB checks passed; device ownership and RF "
                "reception unverified")

# The frozen request/option refusals (lines 40, 43, 45, 52, 186). The pure
# validation halves raise the frozen ``ValueError`` messages; the device,
# lock, contention and thread halves raise the live ``CaptureError`` and stay
# quoted in the frozen supervisor.
FREQUENCY_RANGE_REFUSAL = "Frequency must be 87.500–108.000 MHz"
FREQUENCY_BOUNDS_REFUSAL = "FM broadcast frequency out of bounds"
DURATION_RANGE_REFUSAL = "Capture duration must be 10–90 seconds"
FREQUENCY_UNSUPPORTED_REFUSAL = "Unsupported FM frequency"
RDS2_OPTION_REFUSAL = "RDS2 image option must be a Boolean"
# The frozen session-state refusal of start (line 189).
SESSION_BUSY_REFUSAL = "An FM RDS capture is already running"


# ---------------------------------------------------------------------------
# Frozen label, title and ordering decisions
# ---------------------------------------------------------------------------

def station_label(ps, hz):
    """The frozen station decision, verbatim (lines 65 and 277–278).

    The programme service name is trimmed and bounded at 80 characters; a
    missing, non-string or whitespace-only name degrades to the frozen
    ``FM <frequency> MHz`` fallback instead of being invented. The same rule
    decides the station of a decoded event and the station of an RDS2 image,
    exactly like the frozen anchor.
    """
    return (ps.strip()[:STATION_LIMIT]
            if isinstance(ps, str) and ps.strip()
            else f"FM {hz / 1e6:g} MHz")


def event_title(rich, is_text):
    """The frozen title order, verbatim (line 105).

    A group carrying RT+ items is a ``FM RadioText+`` entry, a group carrying
    RadioText is a ``FM RadioText`` entry, and a group carrying only a
    programme service label is an ``RDS station label`` entry — in that frozen
    order, never a guessed one.
    """
    return (EVENT_TITLE_RICH if rich
            else EVENT_TITLE_TEXT if is_text
            else EVENT_TITLE_LABEL)


# ---------------------------------------------------------------------------
# Frozen request validation (validate_request and start's option check)
# ---------------------------------------------------------------------------

def validate_request(frequency_mhz, duration):
    """The frozen ``validate_request``, verbatim (lines 38–47).

    Decides everything that can be decided about a requested capture before any
    device exists: the frequency must be a real ``int``/``float`` inside the
    frozen 87.5–108.0 MHz broadcast band (a ``bool`` is not a number here), the
    derived hertz value must round back inside the frozen
    87 500 000–108 000 000 Hz band, and the duration must be a real ``int``
    inside the frozen 10–90 second window. The refusal messages are the frozen
    strings.
    """
    if type(frequency_mhz) not in (int, float) or not 87.5 <= frequency_mhz <= 108.0:
        raise ValueError(FREQUENCY_RANGE_REFUSAL)
    hz = round(float(frequency_mhz) * 1_000_000)
    if not 87_500_000 <= hz <= 108_000_000:
        raise ValueError(FREQUENCY_BOUNDS_REFUSAL)
    if type(duration) is not int or not 10 <= duration <= MAX_DURATION:
        raise ValueError(DURATION_RANGE_REFUSAL)
    return hz, duration


def validate_rds2_option(rds2_images):
    """The frozen RDS2 option check, verbatim (line 185).

    Only a real Boolean enables the RDS2 image path; anything else (an int, a
    string, ``None``) is refused before a decoder is configured, because the
    option decides the decoder argv and the JSON line bound.
    """
    if type(rds2_images) is not bool:
        raise ValueError(RDS2_OPTION_REFUSAL)
    return rds2_images


# ---------------------------------------------------------------------------
# Frozen capability decision (the pure half of FMRSDSupervisor.availability)
# ---------------------------------------------------------------------------

def availability(inventory, conflicts, lookup):
    """The frozen ``FMRSDSupervisor.availability`` decision, verbatim
    (lines 150–167), with the three device halves as required arguments.

    ``inventory()``, ``conflicts()`` and ``lookup(name)`` are the frozen
    injected halves: the live supervisor binds them to ``receiver_inventory``,
    ``find_receiver_conflicts`` and ``shutil.which``. This surface requires the
    caller to supply them, so no sysfs read, no ``/proc`` scan and no ``PATH``
    lookup is ever performed here, and the decision is decidable on synthetic
    input:

    1. a non-Linux platform is refused;
    2. anything other than exactly one RTL2832U-compatible USB candidate is
       refused;
    3. a contention report refuses with the frozen sorted, de-duplicated
       process names and the live conflict rows;
    4. a missing ``rtl_fm``, then a missing ``redsea``, is refused;
    5. otherwise the frozen ready statement, which explicitly does NOT claim
       device ownership or RF reception.
    """
    inventory = inventory()
    if inventory.get("platform") != "Linux":
        return {"ready": False, "reason": LINUX_ONLY_REFUSAL}
    if inventory.get("rtl_usb_count") != 1:
        return {"ready": False, "reason": SINGLE_DEVICE_REFUSAL}
    conflicts = conflicts()
    if conflicts:
        names = ", ".join(sorted(set(x["process"] for x in conflicts)))
        return {"ready": False,
                "reason": CONTENTION_REFUSAL.format(names=names),
                "conflicts": conflicts}
    if not lookup("rtl_fm"):
        return {"ready": False, "reason": RTL_FM_MISSING_REFUSAL}
    if not lookup("redsea"):
        return {"ready": False, "reason": REDSEA_MISSING_REFUSAL}
    return {"ready": True, "reason": READY_REASON}


class CaptureRefusal(RuntimeError):
    """The offline stand-in for the frozen ``CaptureError`` (line 116).

    Same base (``RuntimeError``) and the SAME frozen messages the live
    supervisor raises from ``start``, so a caller can tell a frozen refusal
    from a crash exactly like the live one. It is deliberately a DIFFERENT
    type: the device, lock, contention and thread refusals of the live
    supervisor (a busy SDR lock, contention appearing after the lock is held,
    a decoder disappearing before launch) are never performed here and must not
    be confused with a ported gate decision.
    """


def start_gate(frequency_mhz, duration, rds2_images, inventory, conflicts,
               lookup, active=False):
    """The frozen ``start`` preflight ORDER, verbatim (lines 184–192).

    Returns the frozen ``(hz, seconds, availability)`` decision after applying
    the frozen guards in the frozen order:

    1. ``validate_request`` — a malformed frequency or duration is refused
       BEFORE any inventory is consulted;
    2. ``validate_rds2_option`` — a non-Boolean RDS2 option is refused next,
       also before any inventory is consulted;
    3. the running-session precondition (``active``) — a busy session is
       refused BEFORE the capability decision, exactly like the live
       supervisor reading ``self._state["active"]`` under its mutex;
    4. ``availability`` — the capability decision, whose not-ready reason is
       reported with the frozen message.

    ``inventory()``, ``conflicts()`` and ``lookup(name)`` are the same required
    device halves as in ``availability``: a caller may pass a "must not be
    called" sentinel to prove that the earlier guards short-circuit. The lock,
    the second contention preflight and the worker thread that follow in the
    live ``start`` are its own device/thread halves and stay quoted.
    """
    hz, seconds = validate_request(frequency_mhz, duration)
    validate_rds2_option(rds2_images)
    if active:
        raise CaptureRefusal(SESSION_BUSY_REFUSAL)
    ok = availability(inventory, conflicts, lookup)
    if not ok["ready"]:
        raise CaptureRefusal(ok["reason"])
    return hz, seconds, ok


# ---------------------------------------------------------------------------
# Frozen decoder argv decision (build_commands)
# ---------------------------------------------------------------------------

def build_commands(rtl_fm, redsea, hz, rds2_images=False):
    """The frozen ``build_commands``, verbatim (lines 49–58).

    Decides the complete decoder argv from a frequency and the RDS2 option: the
    bounded-frequency guard (a real ``int`` inside the frozen band only — a
    ``bool`` or a ``float`` hertz value is refused) and the two argv lists, one
    per process, in redsea's own documented 171 kHz multiplex format. There is
    no shell interpolation here, exactly like the frozen anchor: the caller
    hands each list to a process spawn it owns.

    The executable PATHS come from the frozen ``shutil.which`` lookup, which is
    the quoted device half: this surface never searches a ``PATH``.
    """
    if type(hz) is not int or not 87_500_000 <= hz <= 108_000_000:
        raise ValueError(FREQUENCY_UNSUPPORTED_REFUSAL)
    # redsea's own documented 171-kHz multiplex format. No shell interpolation.
    return (
        [rtl_fm, "-d", "0", "-M", "fm", "-l", "0", "-A", "std",
         "-p", "0", "-s", "171k", "-g", "20", "-F", "9", "-f", str(hz)],
        [redsea, "--input", "mpx", "-r", "171k"] + (["--streams"] if rds2_images else []),
    )


# ---------------------------------------------------------------------------
# Frozen decoder JSON decision (decode_rds_group)
# ---------------------------------------------------------------------------

def decode_rds_group(group, hz, observed_at=None):
    """The frozen ``decode_rds_group``, verbatim (lines 60–113).

    Decides the complete archive event of one decoded RDS group on synthetic
    input: the non-object refusal, the station label with its fallback, the
    RadioText/label/RT+ flags, the RT+ tag loop with its frozen bounds and
    content-types, the metadata rows, the body ordering with its
    terminal-escape strip, the PI shape decision and every frozen field value.

    Anything the decoder did not report is not invented: a group with no
    RadioText, no label and no RT+ item yields ``None``; a traffic flag is
    reported only when redsea decoded a real Boolean; the language is always
    ``und``; and the provenance never claims an official alert source.
    ``observed_at`` is the caller-supplied stamp; the frozen default is the
    wall clock, exactly like the live anchor.
    """
    if not isinstance(group, dict):
        return None
    ps = group.get("ps")
    rt = group.get("radiotext")
    station = station_label(ps, hz)
    is_text = isinstance(rt, str) and bool(rt.strip())
    is_label = isinstance(ps, str) and bool(ps.strip())
    # Official redsea JSON represents RT+ as radiotext_plus.tags with
    # content-type item.title / item.artist and data delivered by the broadcaster.
    plus = group.get("radiotext_plus")
    tags = plus.get("tags") if isinstance(plus, dict) else None
    rich: list[str] = []
    if isinstance(tags, list):
        for tag in tags[:RICH_TAG_LIMIT]:
            if not isinstance(tag, dict):
                continue
            kind, value = tag.get("content-type"), tag.get("data")
            if kind in ("item.artist", "item.title") and isinstance(value, str):
                val = re.sub(r"[\x00-\x1f\x7f]", "", value).strip()[:RICH_VALUE_LIMIT]
                if val:
                    rich.append(("Artist" if kind == "item.artist" else "Title") + ": " + val)
    if not is_text and not is_label and not rich:
        return None
    original = (rt if is_text else ps if is_label else "").strip()[:RADIOTEXT_LIMIT]
    # Preserve only RDS metadata explicitly decoded by redsea, without
    # guessing traffic alerts or converting station data into official alerts.
    metadata = []
    if isinstance(group.get("prog_type"), str) and group["prog_type"].strip():
        metadata.append("Programme type: " + group["prog_type"].strip()[:PROGRAMME_TYPE_LIMIT])
    if type(group.get("tp")) is bool:
        metadata.append("Traffic programme: " + ("yes" if group["tp"] else "no"))
    if type(group.get("ta")) is bool:
        metadata.append("Traffic announcement: " + ("yes" if group["ta"] else "no"))
    if type(group.get("is_music")) is bool:
        metadata.append("Music flag: " + ("yes" if group["is_music"] else "no"))
    # Do not fabricate metadata or infer artists from free-text RadioText.
    body = "\n".join(part for part in (original, *rich, *metadata) if part)
    # Disallow nonprinting terminal escapes, retaining line breaks for RT+ tags.
    body = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", body)
    pi = group.get("pi", "")
    valid_pi = pi if isinstance(pi, str) and re.fullmatch(r"0x[0-9a-fA-F]{4}", pi) else None
    stamp = observed_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "source_id": f"fm_rds:{hz}" + (f":{valid_pi}" if valid_pi else ""),
        "title": event_title(rich, is_text),
        "body": body,
        "language": EVENT_LANGUAGE,  # no invented language detection
        "station": station,
        "received_at": stamp,
        "frequency_hz": hz,
        "medium": EVENT_MEDIUM,
        "provenance": EVENT_PROVENANCE + (f"; RDS PI {valid_pi}" if valid_pi else ""),
    }


# ---------------------------------------------------------------------------
# Frozen RDS2 RFT image decision (the pure half of _save_group)
# ---------------------------------------------------------------------------

def rds2_image_group(data):
    """The frozen companion ``media.rds2_image_group``, verbatim
    (media.py, blob ``f68884f2118a46a8825988f02d59f958dc72c192``, line 127).

    The redsea v1.2 RDS2 RFT shape only: a non-object answer, a missing ``rft``
    mapping, a missing ``data`` mapping and a missing/non-string/empty
    ``file_contents`` entry each mean no image at all, rather than a
    RadioVIS/Internet art guess. This is the broadcaster-supplied base64
    payload, still unauthenticated.
    """
    rft = data.get("rft") if isinstance(data, dict) else None
    body = rft.get("data") if isinstance(rft, dict) else None
    item = body.get("file_contents") if isinstance(body, dict) else None
    return item if isinstance(item, str) and item else None


def rds2_image_plan(group, hz, observed_at=None):
    """The frozen RDS2 image decision of ``_save_group``, verbatim
    (fm_rds.py, lines 273–286).

    Decides the archive save of an RDS2 RFT logo on synthetic input: whether
    the decoder reported an embedded image at all, the station fallback, the
    frozen ``fm_rds2:<hz>`` source id with the frozen ``0x``-prefixed
    length-6 PI suffix rule, and every frozen save field. ``observed_at`` is
    the caller-supplied stamp; the frozen default is the wall clock, exactly
    like the live anchor.

    What is NOT decided here, exactly like the live supervisor's own halves:
    the ``MediaStore.save`` validation (the base64 decode, the PNG/JPEG magic
    and dimension check, the 40 B–320 KiB bound, the SQL insert and the
    120-image retention bound). The live save is the quoted persistence half;
    a plan merely states what the live half would validate.
    """
    embedded = rds2_image_group(group)
    if not embedded:
        return None
    pi = group.get("pi") if isinstance(group.get("pi"), str) else ""
    station = station_label(group.get("ps"), hz)
    source_id = f"fm_rds2:{hz}" + (":" + pi if pi.startswith("0x") and len(pi) == 6 else "")
    return {
        "medium": IMAGE_MEDIUM,
        "source_id": source_id,
        "station": station,
        "frequency_hz": hz,
        "received_at": (observed_at
                        or datetime.now(timezone.utc).isoformat(timespec="seconds")),
        "provenance": IMAGE_PROVENANCE,
        "image_base64": embedded,
    }


# ---------------------------------------------------------------------------
# Frozen archive bound and bounded-line decision
# ---------------------------------------------------------------------------

def record_fingerprint(event):
    """The frozen archive identity, verbatim (line 295).

    A decoded event is the same event exactly when its source id, its title
    and its body are the same triple; nothing else (no receive time, no
    station spelling) distinguishes two decoded groups.
    """
    return (event["source_id"], event["title"], event["body"])


def record_admitted(fingerprint, seen, saved_items):
    """The frozen duplicate-and-saturation decision, verbatim (lines 296–298).

    A group is admitted only when its fingerprint is new AND the frozen
    100-event per-session bound has not been reached, so a repeated
    broadcaster text is archived once and a long capture cannot grow the
    archive without bound.
    """
    return fingerprint not in seen and saved_items < MAX_EVENT_ITEMS


def json_line_accepted(raw, rds2_images=False):
    """The frozen bounded decoder-line decision, verbatim (lines 397–402 and
    414–418).

    One decoder JSON line is decoded only when it is at most the frozen
    8192-byte plain limit, or the frozen 500 000-byte limit when RDS2 image
    groups were requested, so a single oversized broadcaster line cannot
    exhaust the archive. The offline suite executes the frozen ``_worker`` loop
    verbatim against synthetic pipes (no process is ever spawned) and compares
    which of the same synthetic lines each side admits, so this decision is
    parity-tested even though the spawn, pipe and selector halves around it stay
    in the live supervisor.
    """
    return len(raw) <= (MAX_JSON_LINE if rds2_images else PLAIN_JSON_LINE_LIMIT)