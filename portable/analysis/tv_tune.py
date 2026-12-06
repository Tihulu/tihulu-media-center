#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline TV tuning decision contracts (candidate for the frozen ``tv.tune``
row: native Kaffeine DVB-T2 tuning owns the frontend; no second tuner open).

The registry row carries the DOC_ONLY baseline label and the anchor
``source/installed-package/kaffeine_next/README.md`` ("Feature architecture
→ Real TV"), i.e. a documentation anchor. The frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` nevertheless carries REAL
implementations of the tune decision, and their pure decision halves are
ported here, decision for decision, bound for bound, guard order for guard
order and string for string:

* ``source/installed-package/kaffeine_next/patch_upstream.py`` (frozen ref
  ``7821769…``, blob ``e5de236e7c8fde637ea8d3264c6abd52a3d1d351``) — the
  native Kaffeine DVB-T2 tuning decisions:
  * the targeted scan source (line 1727: ``list.prepend`` of
    ``"TIHULU tested: 538 / 586 / 626 MHz"`` for ``DvbT2``), ported as
    ``TARGETED_SCAN_SOURCE``/``SOURCE_TYPE_T2``/``scan_source_list``;
  * the detected frequency table (lines 1737–1751: ``const int hz[] = {
    538000000, 586000000, 626000000 };`` with the typed DVB-T2 properties
    ``Bandwidth8MHz``, ``ModulationAuto``, ``FecAuto``,
    ``TransmissionModeAuto``, ``GuardIntervalAuto``, ``HierarchyAuto`` and
    ``streamId = 0``), ported as ``TESTED_FREQUENCIES_HZ``/
    ``t2_transponder_properties``/``targeted_transponders``;
  * the connected-frontend inventory decisions (lines 862–868: skip a NULL
    device, count the connected frontends, skip an empty configured source
    name, collect the usable names, and match the requested source against
    them), ported as ``connected_frontend_count``/
    ``usable_source_names``/``source_matches_connected``;
  * the reacquire retry decision (lines 876–884: ``hasConnectedMatchingSource
    && !recording && internal->tihuluDeviceRetryCount < 2``, then
    ``++count`` and ``QTimer::singleShot(attempt * 400, …)``), ported as
    ``MAX_REACQUIRE_ATTEMPTS``/``REACQUIRE_BACKOFF_MS``/
    ``reacquire_retry_delay_ms``/``tune_reacquire_decision``;
  * the deferred-replay validity guard (lines 885–886:
    ``internal->tihuluTuneEpoch != epoch || channel.constData() == NULL``
    aborts the pending reacquire), ported as ``retry_still_valid``;
  * the four refusal branches (lines 916–935) with their frozen
    ``KMessageBox`` sentences, ported as ``frontend_refusal_message`` and
    the frozen strings ``REFUSAL_NO_TUNER``/``REFUSAL_SOURCE_MISMATCH``/
    ``REFUSAL_NOT_ACQUIRED``/``REFUSAL_RECORDING``;
  * the two frozen diagnostic notes (lines 880–883 and 891–898), ported as
    ``RETUNE_PENDING_NOTE``/``UNUSABLE_FRONTEND_NOTE`` and rendered by
    ``render_diagnostic`` (the frozen ``qCWarning``/``qPrintable``
    argument order), while the frozen ``i18nc`` sentences are rendered
    by ``render_placeholders`` (the frozen ``.arg()`` chain);
* ``source/installed-package/kaffeine_next/tv_tune_state.py`` (frozen ref
  ``7821769…``, blob ``8fd1280803d1c55ce554a15a8864ae7f7ffe7321``) — the
  observe-only owner marker reader, the mechanism that keeps a second tuner
  closed:
  * the socket-name contract (line 14: ``_SOCKET`` fullmatch, line 24) plus
    the frozen absolute-path gate (line 25) and the sibling marker
    derivation (line 27), ported as ``socket_owner_pid``/
    ``marker_name_for_socket``;
  * the marker payload contract (line 13: ``_TUNE`` fullmatch, line 39) plus
    the frozen bounds (lines 43–44): ``epoch >= 1``, ``service <= 65535``,
    ``multiplex <= 65535`` and ``service == 0`` only together with
    ``multiplex == 0``, ported as ``tune_marker_identity``;
  * the composed frozen guard order, ported as ``observe_owner_marker``:
    name → absolute path → ownership facts → payload grammar → bounds, and
    EVERY failed gate answers the frozen ``None`` (unavailable), never a
    guess;
* ``source/installed-package/textcenter/live_tv.py`` (frozen ref
  ``7821769…``, blob ``adaf7252852d63c590a8585001c6fe53d969bd9c``) — the
  relay surface that must never become a second tuner:
  * the loopback source guard (line 40: ``validate_local_tv_url``), ported
    as ``local_tv_url_allowed`` with the five frozen refusal sentences
    (lines 42, 45, 47, 49 and 51);
  * the operator-configured channel decision (line 55: ``load_channels``),
    ported as ``channel_entries_allowed`` with the frozen ``MAX_CHANNELS``
    (line 33), version-1 gate (line 66), identifier pattern and
    deduplication (line 77) and the ``operator_configured_not_rf_verified``
    capability statement (line 83);
  * the availability decision (lines 130–138), ported as
    ``tv_relay_availability`` with its four frozen reasons, and the
    owner-authorization gate as ``require_upstream_lease`` (line 145);
* ``source/installed-package/kaffeine_next/README.md`` (frozen ref
  ``7821769…``, blob ``33f9224d48e3a01d2f9acec864f02eda4eee6031``, the
  row's own baseline anchor) and ``TV_CAPTION_CHANNEL_TRANSITIONS.md``
  (blob ``a4b69bc39930f8b218bd776238f727ec6f7fe859``) — the frozen
  capability statements, quoted as ``SAME_TUNER_NOTE``,
  ``REAL_TV_NOTE``, ``NO_SECOND_FRONTEND_NOTE``,
  ``SCAN_ENGINE_NOTE`` and ``VERIFICATION_NOTE``.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported decision is an
  exact transcription of the frozen anchor: identical frequency values and
  transponder properties, identical bounds (``< 2`` attempts, ``400`` ms
  backoff, 80-byte marker, 16-bit ids, 1-or-more epoch), identical
  identifier patterns, identical guard order, identical refusal sentences
  and identical note arguments. The offline suite proves it by executing
  the frozen Python anchors on the SAME synthetic inputs and comparing the
  answers exactly — the frozen ``tv_tune_state.read_native_tune`` reads
  caller-built marker files, and the frozen ``live_tv.validate_local_tv_url``
  / ``live_tv.load_channels`` are extracted verbatim from their blob's own
  source text and executed — while every frozen C++ line, constant and
  guard order is quoted from the blob's own source text (the Qt halves
  cannot execute in Python, so their parity is verbatim presence plus an
  arithmetic reference of the quoted C++ expressions, stated explicitly in
  the suite).
* **Synthetic input only.** No tuner, no ``/dev/dvb``, no DVB device
  manager, no socket, no ``$XDG_RUNTIME_DIR`` read, no MPEG-TS stream, no
  Qt, no fuser, no subprocess, no HOME, no network and no owner data is
  read, started or required: source names are plain strings, frequencies
  are plain integers, refusals are plain sentences and markers are plain
  byte strings.
* **The tuner, the device manager and the file halves stay in Kaffeine.**
  The frontend acquisition and release, the ``QSaveFile`` write, the
  ``QTimer`` reacquire callbacks, the recording model, the
  ``KMessageBox``/``qCWarning`` presentation and the marker's symlink /
  owning-uid / size / bounded-read guards are the quoted mechanism: this
  surface decides the source, the frequencies, the retry bound and backoff,
  the refusal branch and sentence, the URL gate, the channel entries and
  the marker grammar, and never touches a device, a settings file, a media
  URL or a subprocess.
* **Nothing is invented.** The three detected multiplexes, the 8 MHz
  bandwidth, the auto modulation/FEC/guard/hierarchy, PLP 0, the two-retry
  bound, the 400 ms settling delay, every refusal sentence and every
  capability statement are the frozen constants. No second tuner open, no
  frequency sweep beyond the detected ones, no automatic scan, no PLP
  discovery, no source rewriting and no fabricated channel catalog is added
  here, exactly like the frozen anchor.
* **Standard library only** (``re``, ``os``-free ``pathlib`` and
  ``urllib.parse``) — and no import of the protected snapshot at runtime:
  the frozen blobs are a TEST reference, never a runtime dependency.

This is an offline contract surface. It is NOT a DVB tuner action, NOT a
channel scan and NOT proof of reception: the actual frontend acquisition,
the real frequency sweep and the RF lock remain separate owner-authorized
acceptance gates. The ASR invalidation that follows a tune change is the
shipped ``channel_handoff`` row and is deliberately NOT duplicated here.

A deliberate, documented overlap: the owner-marker grammar decisions
(``marker_name_for_socket``/``tune_marker_identity``) transcribe the same
frozen ``tv_tune_state`` anchor that ``channel_handoff.py`` also ships,
because this row's contract IS the observe-only gate that keeps a second
tuner closed. No decision differs between the two transcriptions, and both
are parity-tested against the frozen function itself.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

# ---------------------------------------------------------------------------
# Frozen constants (patch_upstream.py, 7821769…)
# ---------------------------------------------------------------------------

# The frozen DvbT2 enum value the targeted source is prepended for.
SOURCE_TYPE_T2 = "DvbT2"

# The frozen targeted scan-source label (line 1727), verbatim.
TARGETED_SCAN_SOURCE = "TIHULU tested: 538 / 586 / 626 MHz"

# The frozen detected multiplex frequencies (line 1737), in Hz, verbatim.
TESTED_FREQUENCIES_HZ = (538000000, 586000000, 626000000)

# The frozen typed DVB-T2 transponder properties (lines 1744–1751), verbatim.
T2_BANDWIDTH = "Bandwidth8MHz"
T2_MODULATION = "ModulationAuto"
T2_FEC_RATE_HIGH = "FecAuto"
T2_FEC_RATE_LOW = "FecAuto"
T2_TRANSMISSION_MODE = "TransmissionModeAuto"
T2_GUARD_INTERVAL = "GuardIntervalAuto"
T2_HIERARCHY = "HierarchyAuto"

# The frozen previously tested PLP (line 1751): other PLPs require discovery.
TESTED_PLP_STREAM_ID = 0

# The frozen reacquire bound (line 877) and settling delay (line 884).
MAX_REACQUIRE_ATTEMPTS = 2
REACQUIRE_BACKOFF_MS = 400

# The frozen reacquire outcomes (lines 876–890 versus 891–935).
OUTCOME_RETRY = "retry"
OUTCOME_REFUSE = "refuse"

# The frozen refusal sentences (lines 916–935), quoted verbatim. The two
# ``%1``/``%2`` placeholders are the frozen ``i18nc`` arguments; the Qt
# ``\n\n`` paragraph breaks are kept as real newlines in the sentence.
REFUSAL_RECORDING = ("Didn't find a device with valid settings or access "
                     "permissions are wrong.\n\n"
                     "Please check the Configure Television window.")
REFUSAL_NO_TUNER = ("No connected DVB television tuner is available. "
                    "Check the USB device, its driver, and Television → "
                    "Receiver / tuner diagnostics.")
REFUSAL_SOURCE_MISMATCH = ("This TV channel uses the source '%1', but no "
                           "connected DVB tuner has that exact source "
                           "name. Configured sources: %2.\n\n"
                           "Open Television → Configure Television and "
                           "match the DVB-T2 source Name used by the "
                           "saved channel, or rescan the service.")
REFUSAL_NOT_ACQUIRED = ("The DVB tuner was detected and its channel source "
                        "matches, but the tuner could not be acquired "
                        "after a short retry. Check whether another TV "
                        "program, a scan, or a driver operation is holding "
                        "the frontend.\n\n"
                        "Run tihulu-media-center --diagnose-tuner. "
                        "No tuner reset or channel settings were performed.")

# The frozen diagnostic notes (lines 880–883 and 891–898), verbatim.
RETUNE_PENDING_NOTE = ("TIHULU DVB channel retune pending: source='%s', "
                       "attempt %d/2; waiting for the previous frontend "
                       "release.")
UNUSABLE_FRONTEND_NOTE = ("TIHULU no usable DVB frontend: requested channel "
                          "source='%s'; connected receivers=%d; "
                          "configured channel sources='%s'; source matches "
                          "connected tuner=%d; attempts=%d. "
                          "Inspect Configure Television and run "
                          "--diagnose-tuner.")

# The frozen refusal branch identifiers, in the frozen branch order.
BRANCH_RECORDING = "recording"
BRANCH_NO_TUNER = "no_tuner"
BRANCH_SOURCE_MISMATCH = "source_mismatch"
BRANCH_NOT_ACQUIRED = "not_acquired"


# ---------------------------------------------------------------------------
# Frozen constants (tv_tune_state.py, 7821769…)
# ---------------------------------------------------------------------------

# The frozen socket-name pattern (line 14), verbatim including ``\Z``.
SOCKET_NAME_PATTERN = r"tihulu-dvb-([0-9]{1,10})\.sock\Z"

# The frozen marker payload pattern (line 13), verbatim on bytes: three
# decimal integers, single spaces, at most one trailing newline, nothing
# more.
TUNE_MARKER_PATTERN = rb"([0-9]{1,19}) ([0-9]{1,5}) ([0-9]{1,5})\n?\Z"

# The frozen marker naming halves and the frozen byte bounds (lines 27, 31-34,
# 36 and 43-44).
SOCKET_NAME_PREFIX = "tihulu-dvb-"
SOCKET_NAME_SUFFIX = ".sock"
MARKER_NAME_PREFIX = "tihulu-tv-tune-"
MARKER_NAME_SUFFIX = ".txt"

# The frozen refusal sizes: an unexpectedly large marker is refused before
# it is read, and the read itself is bounded one byte beyond that.
MARKER_MAX_BYTES = 80
MARKER_READ_LIMIT = 81

# The frozen id bounds (line 43): a 16-bit service and multiplex id, and a
# tune generation that starts at 1.
OWNER_EPOCH_MIN = 1
SERVICE_ID_MAX = 65535
TRANSPORT_STREAM_ID_MAX = 65535


# ---------------------------------------------------------------------------
# Frozen constants (live_tv.py, 7821769…)
# ---------------------------------------------------------------------------

# The frozen request bound (line 37) and the frozen loopback port window
# (line 41): an explicit, unprivileged port on loopback only.
TV_SOURCE_URL_MAX_CHARS = 600
LOOPBACK_HOST = "127.0.0.1"
LOOPBACK_PORT_MIN = 1024
LOOPBACK_PORT_MAX = 65535
TV_STREAM_PATH_PREFIX = "/stream/"

# The frozen channel-configuration bounds (lines 33, 70, 77, 79 and 83).
CHANNEL_CONFIG_VERSION = 1
MAX_CHANNELS = 64
CHANNEL_FILE_MAX_BYTES = 24_000
CHANNEL_KEY_PATTERN = r"[a-z0-9_-]{1,32}"
CHANNEL_NAME_MAX_CHARS = 100
CHANNEL_SOURCE_STATUS = "operator_configured_not_rf_verified"

# The frozen refusal sentences (lines 42, 45, 47, 49 and 51), verbatim.
TV_SOURCE_LONG_REFUSAL = "TV source URL too long or missing"
TV_SOURCE_LOOPBACK_REFUSAL = ("TV source must be loopback HTTP without "
                              "credentials")
TV_SOURCE_PORT_REFUSAL = "TV source port must be explicit, unprivileged"
TV_SOURCE_PATH_REFUSAL = "TV stream path must be /stream/<known channel>"
TV_SOURCE_CHARS_REFUSAL = ("TV source URL queries and control characters "
                           "are disabled")

# The frozen availability reasons (lines 132, 134, 136 and 138), verbatim.
AVAILABILITY_NO_CHANNELS = "No authorized upstream TV channel stream configured"
AVAILABILITY_NO_FFMPEG = "ffmpeg missing"
AVAILABILITY_ALREADY_ACTIVE = "TV stream already active"
AVAILABILITY_READY = ("Configured upstream MPEG-TS relay available (not a "
                      "DVB tuner lock)")

# The frozen owner-authorization refusal (line 145) and the frozen unknown
# channel refusal (line 151), verbatim.
UPSTREAM_LEASE_REFUSAL = "User must confirm dedicated upstream TV tuner lease"
UNKNOWN_CHANNEL_REFUSAL = "Unknown configured TV channel"

# The frozen flag-type refusal (line 143), verbatim: a flag that is not a
# real bool is refused before the lease gate is even consulted.
TV_FLAGS_REFUSAL = "TV flags must be Boolean"

# The frozen state-level source-status statements, verbatim.
STATE_NO_SOURCE = "no source configured"
STATE_NOT_DVB_VERIFIED = "operator_configured_upstream_stream_not_dvb_verified"


# ---------------------------------------------------------------------------
# Frozen capability statements (README.md, TV_CAPTION_CHANNEL_TRANSITIONS.md)
# ---------------------------------------------------------------------------

# The row's own baseline anchor: README.md "Feature architecture → Real
# TV" and "Same tuner, selected channel" (blob 33f9224d…), quoted verbatim.
REAL_TV_NOTE = ("**Real TV:** upstream Kaffeine owns USB DVB device, "
                "discovery/scanning, EPG, favorites, DVR/timeshift, "
                "built-in Teletext and existing libVLC player. The user's "
                "Kaffeine scan results, not new synthetic channel "
                "catalogs, are the starting point.")
SAME_TUNER_NOTE = ("No second frontend open, scan or PID filter; slow AI "
                   "consumers drop their own copies and cannot block "
                   "ordinary TV playback.")
NO_SECOND_FRONTEND_NOTE = ("No caption process ever opens or takes the DVB "
                           "tuner.")

# The frozen scan-engine statements (patch_upstream.py lines 1719–1723), the
# comments that ARE the targeted-source contract.
SCAN_ENGINE_NOTE = ("Use Kaffeine's OWN DVB scan engine; absolutely no "
                    "w_scan_cpp, dvbv5-scan background child, or second "
                    "frontend ownership. These multiplexes were physically "
                    "detected on the original local setup. The user opts "
                    "into this targeted source from native Configure "
                    "Television.")
RETUNE_SETTLE_NOTE = ("A channel switch may release the old DVB frontend "
                         "and immediately reacquire it for a different "
                         "multiplex. Allow the USB/backend release to "
                         "settle, but NEVER retry a nonconfigured source "
                         "or steal a tuner from recordings. The guard is "
                         "scoped to the selected channel generation.")
MARKER_NOT_A_COMMAND_NOTE = ("One-way notification of the DVB owner's "
                             "selected channel. It is an atomic, private "
                             "runtime marker, NOT a tuner command or second "
                             "receiver. The captions panel can invalidate "
                             "old-PID work immediately, even before a new "
                             "multiplex supplies its next PAT packet.")

# The frozen verification statement (TV_CAPTION_CHANNEL_TRANSITIONS.md),
# quoted verbatim: passing tests never proves RF reception.
VERIFICATION_NOTE = ("Passing CI does not prove successful physical channel "
                     "retuning or accurate audio/video PTS on the user's "
                     "Pop!_OS / Hauppauge DVB-T2 receiver.")


# ---------------------------------------------------------------------------
# Frozen targeted scan source and frequency decisions
# ---------------------------------------------------------------------------

def scan_source_list(sources, source_type):
    """The frozen ``getScanSources`` prepend decision, verbatim (line 1727).

    The targeted source is PREPENDED to the existing DVB-T2 source list and
    the list is returned unchanged for every other source type, exactly
    like the frozen ``QStringList`` branch. The prepend is never a dedup,
    a reorder or a replacement: Kaffeine's own sources stay selectable, so
    the user's channel database and the broader auto scan are never
    rewritten by this surface.
    """
    listed = [str(source) for source in sources]
    if source_type == SOURCE_TYPE_T2:
        return [TARGETED_SCAN_SOURCE] + listed
    return listed


def is_targeted_scan_source(source_name):
    """The frozen targeted-source match, verbatim (line 1735).

    Only the exact frozen label selects the detected multiplex table; a
    partial or differently spelled source falls through to the ordinary
    scan data, exactly like the frozen ``==`` comparison.
    """
    return source_name == TARGETED_SCAN_SOURCE


def t2_transponder_properties(frequency_hz):
    """The frozen per-frequency DVB-T2 properties, verbatim (lines 1739–1751).

    Every detected multiplex is requested with the SAME auto properties:
    8 MHz bandwidth, auto modulation, auto FEC high/low, auto transmission
    mode, auto guard interval, auto hierarchy, and the previously tested PLP
    0. Nothing is extrapolated to untested frequencies or other PLPs — the
    frozen comment is explicit that other PLPs require discovery.
    """
    return {
        "frequency": int(frequency_hz),
        "bandwidth": T2_BANDWIDTH,
        "modulation": T2_MODULATION,
        "fec_rate_high": T2_FEC_RATE_HIGH,
        "fec_rate_low": T2_FEC_RATE_LOW,
        "transmission_mode": T2_TRANSMISSION_MODE,
        "guard_interval": T2_GUARD_INTERVAL,
        "hierarchy": T2_HIERARCHY,
        "stream_id": TESTED_PLP_STREAM_ID,
    }


def targeted_transponders():
    """The frozen ``known`` list, verbatim (lines 1736–1754).

    Exactly the three physically detected multiplexes, in the frozen
    order. This is not a channel catalog: it is a scan SOURCE, and the
    services that come back are Kaffeine's own real service tables.
    """
    return [t2_transponder_properties(frequency)
            for frequency in TESTED_FREQUENCIES_HZ]


# ---------------------------------------------------------------------------
# Frozen connected-frontend inventory decisions
# ---------------------------------------------------------------------------

def _device_present(entry):
    """The frozen ``entry.device == NULL`` skip, verbatim (line 862)."""
    if not isinstance(entry, dict):
        return False
    return entry.get("device") is not None


def connected_frontend_count(device_configs):
    """The frozen ``++connectedDvbFrontends`` count, verbatim (line 863).

    Every device entry with a device pointer counts as one connected
    frontend, whether or not it carries any usable configured source: a
    present frontend with no source is still a connected receiver, and the
    refusal branch that distinguishes them depends on this exact count.
    """
    return sum(1 for entry in device_configs if _device_present(entry))


def _configured_source_name(configured):
    """The frozen ``configured->name`` read, over a synthetic config.

    A configured source is modelled either as its plain name string or as
    an object carrying a ``name`` key, exactly like the frozen
    ``DvbConfig`` shared pointer whose ``name`` member is read. Anything
    else — including an empty or absent name — has no usable source name.
    """
    if isinstance(configured, str):
        return configured
    if isinstance(configured, dict):
        name = configured.get("name")
        return name if isinstance(name, str) else None
    return None


def usable_source_names(device_configs):
    """The frozen ``usableSources`` collection, verbatim (lines 862–868).

    Walks the device configuration in order, skips a device without a
    pointer, and appends every non-empty configured source name of a
    connected device. An empty name is skipped exactly like the frozen
    ``name.isEmpty()`` check, so an unconfigured source never looks usable.
    """
    names = []
    for entry in device_configs:
        if not _device_present(entry):
            continue
        configs = entry.get("configs", ())
        if not isinstance(configs, (list, tuple)):
            continue
        for configured in configs:
            name = _configured_source_name(configured)
            if not name:
                continue
            names.append(name)
    return names


def source_matches_connected(requested_source, usable_names):
    """The frozen ``hasConnectedMatchingSource`` decision, verbatim (line 868).

    True only when a CONNECTED device carries the exact source name of the
    requested channel. The frozen source inventory is independent of the
    frontend count: a connected frontend whose configured name does not
    match is not a usable source for this channel, and that distinction is
    what the mismatch refusal reports.
    """
    return any(name == requested_source for name in usable_names)


# ---------------------------------------------------------------------------
# Frozen reacquire retry decision
# ---------------------------------------------------------------------------

def reacquire_retry_delay_ms(attempt):
    """The frozen settling delay, verbatim (line 884: ``attempt * 400``).

    The reacquire is delayed by 400 ms times the attempt number, so the
    second and last attempt waits twice as long as the first while the USB
    frontend finishes releasing. The delay is a plain multiple: it is never
    capped, never randomized and never zero.
    """
    return int(attempt) * REACQUIRE_BACKOFF_MS


def retry_still_valid(captured_epoch, current_epoch, channel_selected):
    """The frozen deferred-replay guard, verbatim (lines 885–886).

    A pending reacquire only replays while it still belongs to the CURRENT
    tune generation and a channel is still selected. A later Stop, an
    unrelated playback, a radio or media-file action, or a newer channel
    switch bumps the epoch (frozen line 837) and invalidates the callback,
    so a delayed retry can never steal the shared player after leaving
    Television.
    """
    return current_epoch == captured_epoch and bool(channel_selected)


def tune_reacquire_decision(has_matching_source, recording, attempts_used):
    """The frozen reacquire-or-refuse decision, verbatim (lines 876–890).

    Decides what a channel switch does when the frontend is not yet
    acquired, in the frozen order:

    1. a retry is scheduled only when a CONNECTED tuner carries the
       requested source name, no recording is active, and fewer than two
       attempts were already spent (``< 2``) — never a nonconfigured source
       and never a tuner stolen from a recording;
    2. the attempt counter is incremented for the scheduled retry, so the
       bound is a real bound and the loop can never run without an upper
       limit;
    3. otherwise the decision is a REFUSAL: playback stops and the frozen
       refusal branch reports why.

    Returns the frozen triple ``(outcome, attempt, delay_ms)``. The
    ``QTimer`` scheduling, the ``replay()`` call and the presentation of
    the note are the quoted mechanism, executed by the live view only.
    """
    if (bool(has_matching_source) and not recording
            and attempts_used < MAX_REACQUIRE_ATTEMPTS):
        attempt = int(attempts_used) + 1
        return (OUTCOME_RETRY, attempt, reacquire_retry_delay_ms(attempt))
    return (OUTCOME_REFUSE, int(attempts_used), 0)


def frontend_refusal_branch(recording, connected_frontends,
                            has_matching_source):
    """The frozen refusal-branch selection, verbatim (lines 916–935).

    The frozen branch order is preserved exactly: a recording explains the
    acquisition failure with the unchanged stock sentence first; then a
    zero connected-frontend count reports no tuner at all; then a missing
    exact source name reports the mismatch; and only the remaining case —
    the source matched but the frontend still could not be acquired after
    the bounded retries — reports a held frontend. This dialog only appears
    after the transient reacquire attempts were exhausted.
    """
    if recording:
        return BRANCH_RECORDING
    if connected_frontends == 0:
        return BRANCH_NO_TUNER
    if not has_matching_source:
        return BRANCH_SOURCE_MISMATCH
    return BRANCH_NOT_ACQUIRED


def frontend_refusal_message(recording, connected_frontends, has_matching_source,
                             requested_source=None, usable_names=()):
    """The frozen ``KMessageBox`` sentence for one refusal branch, verbatim.

    Returns the exact frozen sentence for the branch this surface decided,
    with the frozen ``%1`` requested source and ``%2`` comma-joined usable
    sources substituted where the branch carries them. No branch invents a
    permission instruction, and no branch performs any tuner reset or
    channel-settings change — the frozen last sentence says so explicitly.
    """
    branch = frontend_refusal_branch(recording, connected_frontends,
                                     has_matching_source)
    if branch == BRANCH_RECORDING:
        return REFUSAL_RECORDING
    if branch == BRANCH_NO_TUNER:
        return REFUSAL_NO_TUNER
    if branch == BRANCH_SOURCE_MISMATCH:
        return render_placeholders(
            REFUSAL_SOURCE_MISMATCH, requested_source,
            ", ".join(str(name) for name in usable_names))
    return REFUSAL_NOT_ACQUIRED


def retune_pending_note(requested_source, attempt):
    """The frozen pending-retune diagnostic note, verbatim (line 881).

    Reports the scheduled reacquire with the frozen argument order: the
    quoted source name, then the attempt out of the frozen bound of two.
    """
    return render_diagnostic(RETUNE_PENDING_NOTE,
                              str(requested_source), int(attempt))


def unusable_frontend_note(requested_source, connected_frontends,
                           usable_names, has_matching_source, attempts_used):
    """The frozen exhausted-frontend diagnostic note, verbatim (line 892).

    Reports the refusal with the frozen argument order: the requested
    source, the connected receiver count, the comma-joined configured
    sources, the match flag and the attempts already spent. It never
    suggests a permission change, a driver reset or a channel-database
    rewrite.
    """
    return render_diagnostic(
        UNUSABLE_FRONTEND_NOTE, str(requested_source),
        int(connected_frontends),
        ", ".join(str(name) for name in usable_names),
        int(bool(has_matching_source)), int(attempts_used))


# ---------------------------------------------------------------------------
# Frozen observe-only owner marker gate (tv_tune_state.py)
# ---------------------------------------------------------------------------

def socket_owner_pid(socket_name):
    """The frozen ``_SOCKET`` fullmatch on a socket NAME, verbatim (line 24).

    Returns the captured owner PID digits for the private
    ``tihulu-dvb-<PID>.sock`` endpoint name, or ``None``. The frozen pattern
    is anchored at both ends with full-match semantics, accepts at most ten
    digits and rejects every foreign name — including a name with a path
    separator, so a sibling marker is never derived from a foreign socket.
    """
    if not isinstance(socket_name, str):
        return None
    match = re.fullmatch(SOCKET_NAME_PATTERN, socket_name)
    return match.group(1) if match else None


def marker_name_for_socket(socket_path, absolute_path=None):
    """The frozen marker derivation, verbatim (lines 24–27).

    A RELATIVE path and a foreign name are both ignored, never guessed and
    never inferred from the current subtitle UI selection: only an ABSOLUTE
    path whose final component is the private Kaffeine socket yields the
    sibling ``tihulu-tv-tune-<PID>.txt`` marker this gate may consider.
    ``absolute_path`` is the caller-observed answer to the frozen
    ``path.is_absolute()`` and defaults to the path's own answer, so the
    synthetic surface can exercise the relative-path refusal directly.
    Path handling here is string arithmetic only: no directory is listed,
    nothing is created and no file is touched.
    """
    try:
        path = Path(socket_path)
    except TypeError:
        return None
    owner = socket_owner_pid(path.name)
    if owner is None:
        return None
    if absolute_path is None:
        absolute_path = path.is_absolute()
    if not absolute_path:
        return None
    return f"{MARKER_NAME_PREFIX}{owner}{MARKER_NAME_SUFFIX}"


def marker_read_allowed(*, regular_file, symlink, owner_uid, expected_uid,
                        size):
    """The frozen file-level guard, verbatim (lines 31–33).

    The marker is only read when it is a regular file, not a symlink, owned
    by the SAME uid as this desktop session, and no larger than the frozen
    80 bytes. The runtime directory is private to the desktop user; these
    facts are the frozen owner-private guard against an accidental symlink
    and an unexpectedly large or foreign file. They are observed by the
    caller and quoted here, never re-decided against the live filesystem.
    """
    if not regular_file:
        return False
    if symlink:
        return False
    if owner_uid != expected_uid:
        return False
    return size <= MARKER_MAX_BYTES


def tune_marker_identity(raw):
    """The frozen marker payload decision, verbatim (lines 39–46).

    The marker must be exactly ``owner_epoch service_id
    transport_stream_id`` — three decimal integers separated by single
    spaces, at most one trailing newline, nothing more — and must satisfy
    the frozen bounds: a tune generation of at least 1, a 16-bit service id,
    a 16-bit multiplex id, and a zero service id ONLY together with a zero
    multiplex id. The zero pair is the Idle/Stop marker the owner writes
    when TV stops, so it is a real observation carried onward, not an
    error. Anything else answers ``None``: unavailable, never guessed.
    """
    if not isinstance(raw, (bytes, bytearray)):
        return None
    found = re.fullmatch(TUNE_MARKER_PATTERN, bytes(raw))
    if not found:
        return None
    epoch, service, multiplex = (int(v) for v in found.groups())
    if (epoch < OWNER_EPOCH_MIN or service > SERVICE_ID_MAX or
            multiplex > TRANSPORT_STREAM_ID_MAX or
            (service == 0 and multiplex != 0)):
        return None
    return epoch, service, multiplex


def observe_owner_marker(socket_path, marker_bytes, *, absolute_path=None,
                         file_facts=None):
    """The frozen ``read_native_tune`` decision, guard order preserved.

    Composes the frozen read in the frozen order and answers the frozen
    ``None`` for every failed gate:

    1. the socket NAME must match the private pattern;
    2. the socket path must be ABSOLUTE;
    3. when file facts are supplied, the frozen owner-private file guard
       (regular file, no symlink, same uid, bounded size) must pass — the
       live reader observes these with ``lstat``/``open`` and this surface
       never re-decides them against the live filesystem;
    4. the marker PAYLOAD must match the frozen three-integer grammar;
    5. the frozen id bounds must hold.

    Reading the marker NEVER tunes, never opens a frontend and never infers
    a channel from the subtitle UI selection: it is one-way observation of
    what the DVB owner already selected (``MARKER_NOT_A_COMMAND_NOTE``).
    """
    name = marker_name_for_socket(socket_path, absolute_path=absolute_path)
    if name is None:
        return None
    if file_facts is not None and not marker_read_allowed(**file_facts):
        return None
    return tune_marker_identity(marker_bytes)


# ---------------------------------------------------------------------------
# Frozen no-second-tuner relay decisions (live_tv.py)
# ---------------------------------------------------------------------------

def local_tv_url_allowed(value):
    """The frozen ``validate_local_tv_url`` decision, verbatim (lines 40–52).

    A relay source must be a loopback HTTP URL of a TRUSTED local TV/Radio
    Center: a string within the frozen 600-character bound, ``http`` scheme,
    the loopback hostname, no credentials and no fragment, an explicit
    unprivileged port in 1024–65535, a ``/stream/<known channel>`` path, and
    no query string and no control or non-ASCII character anywhere. Each
    refusal is one of the frozen sentences, raised in the frozen order, so
    nothing else can ever become a tuner lease this surface authorised.
    """
    if not isinstance(value, str) or len(value) > TV_SOURCE_URL_MAX_CHARS:
        raise ValueError(TV_SOURCE_LONG_REFUSAL)
    parts = urlsplit(value)
    if (parts.scheme != "http" or parts.hostname != LOOPBACK_HOST or
            parts.username or parts.password or parts.fragment):
        raise ValueError(TV_SOURCE_LOOPBACK_REFUSAL)
    if not parts.port or not LOOPBACK_PORT_MIN <= parts.port <= LOOPBACK_PORT_MAX:
        raise ValueError(TV_SOURCE_PORT_REFUSAL)
    if not parts.path.startswith(TV_STREAM_PATH_PREFIX) or \
            parts.path == TV_STREAM_PATH_PREFIX:
        raise ValueError(TV_SOURCE_PATH_REFUSAL)
    if parts.query or any(ord(char) < 33 or ord(char) > 126
                          for char in value):
        raise ValueError(TV_SOURCE_CHARS_REFUSAL)
    return value


def channel_entries_allowed(payload):
    """The frozen ``load_channels`` payload decision, verbatim (lines 55–83).

    Only an operator-configured channel file is accepted: a version-1
    object whose ``channels`` member is a list, capped at the frozen 64
    entries. Each entry must be an object with a well-formed
    ``[a-z0-9_-]{1,32}`` identifier that is not a duplicate, a non-empty
    name, and a URL that passes the frozen loopback guard — and the frozen
    order matters: the URL is validated before the identifier, so a bad URL
    discards the entry even when its identifier is fine. An accepted entry
    carries the frozen ``operator_configured_not_rf_verified`` capability
    statement: it is a configured relay, never proof of RF reception.
    """
    if not isinstance(payload, dict) or \
            payload.get("version") != CHANNEL_CONFIG_VERSION or \
            not isinstance(payload.get("channels"), list):
        return []
    channels = []
    identifiers = set()
    for item in payload["channels"][:MAX_CHANNELS]:
        if not isinstance(item, dict):
            continue
        key = item.get("id")
        name = item.get("name")
        try:
            url = local_tv_url_allowed(item.get("url"))
        except ValueError:
            continue
        if not isinstance(key, str) or \
                not re.fullmatch(CHANNEL_KEY_PATTERN, key) or \
                key in identifiers:
            continue
        if not isinstance(name, str) or not name.strip():
            continue
        identifiers.add(key)
        channels.append({"id": key, "name": name.strip()[:CHANNEL_NAME_MAX_CHARS],
                         "url": url,
                         "source_status": CHANNEL_SOURCE_STATUS})
    return channels


def tv_relay_availability(channels, ffmpeg_available, active):
    """The frozen ``availability`` decision, verbatim (lines 130–138).

    A relay session is only ready when at least one configured channel
    exists, ffmpeg is available and no other session is active — and even
    then the frozen reason is explicit that this is a configured upstream
    relay and NOT a DVB tuner lock. An unconfigured surface reports no
    channels rather than inventing a source.
    """
    if not channels:
        return {"ready": False, "reason": AVAILABILITY_NO_CHANNELS}
    if not ffmpeg_available:
        return {"ready": False, "reason": AVAILABILITY_NO_FFMPEG}
    if active:
        return {"ready": False, "reason": AVAILABILITY_ALREADY_ACTIVE}
    return {"ready": True, "reason": AVAILABILITY_READY}


def requires_boolean_flags(record, subtitles, upstream_authorized):
    """The frozen flag-type guard, verbatim (lines 142–143).

    All three flags must be real ``bool`` values before anything else is
    decided: a truthy integer, string or ``None`` is refused with the frozen
    sentence rather than being coerced, so a relay session can never be
    started by an accidental truthy value.
    """
    if (type(record) is not bool or type(subtitles) is not bool or
            type(upstream_authorized) is not bool):
        raise ValueError(TV_FLAGS_REFUSAL)
    return True


class UpstreamLeaseRefused(RuntimeError):
    """The offline mirror of the frozen ``LiveTVError`` (line 36).

    The frozen lease refusal is a ``RuntimeError`` subclass raised from the
    relay surface, not a plain ``ValueError``. The class is mirrored here so
    the offline parity layer can compare the frozen class and message
    without importing the Text Center runtime; the parity test executes the
    frozen class definition verbatim from its blob.
    """


def require_upstream_lease(upstream_authorized):
    """The frozen owner-authorization gate, verbatim (lines 144–145).

    An incoming HTTP stream may have its OWN tuning side effects, so the
    operator must authorize the upstream tuner lease explicitly. Without
    that authorization the frozen refusal is raised and no session, no
    relay and no preemption of a protected TV service can start.
    """
    if not upstream_authorized:
        raise UpstreamLeaseRefused(UPSTREAM_LEASE_REFUSAL)
    return upstream_authorized


def selected_relay_channel(channels, channel_id):
    """The frozen channel selection decision, verbatim (line 151).

    Only an identifier already present in the configured channel list can
    be selected; an unknown identifier raises the frozen refusal instead of
    falling back to the first entry, a URL or the user's last channel.
    """
    for channel in channels:
        if channel.get("id") == channel_id:
            return channel
    raise ValueError(UNKNOWN_CHANNEL_REFUSAL)


# ---------------------------------------------------------------------------
# Frozen placeholder rendering
# ---------------------------------------------------------------------------

def render_placeholders(template, *values):
    """The frozen ``QString::arg(...)`` argument chain, in effect.

    The frozen C++ sentences and notes carry ``%1``/``%2`` placeholders
    filled positionally by ``.arg()``; the ``%s``/``%d`` diagnostic notes
    are filled by ``qPrintable`` in the same order. This substitutes each
    positional placeholder once, in ascending order, so the offline surface
    reports the very sentence the live view would present. No re-wording,
    no translation and no extra substitution happens here.
    """
    rendered = str(template)
    for index, value in enumerate(values, start=1):
        rendered = rendered.replace("%" + str(index), str(value))
    return rendered


def render_diagnostic(template, *values):
    """The frozen ``qCWarning``/``qPrintable`` substitution, in effect.

    The two frozen diagnostic notes are printf-style ``qCWarning`` format
    strings filled by ``qPrintable`` arguments in the frozen order, so the
    earliest remaining ``%s``/``%d`` placeholder receives the next argument
    — exactly the frozen argument order. No re-wording, no translation and
    no extra substitution happens here, and a value is never inserted into
    a placeholder that does not exist.
    """
    rendered = str(template)
    for value in values:
        found = [(rendered.find(specifier), specifier)
                 for specifier in ("%s", "%d")
                 if specifier in rendered]
        if not found:
            break
        position, specifier = min(found)
        rendered = (rendered[:position] + str(value)
                    + rendered[position + len(specifier):])
    return rendered