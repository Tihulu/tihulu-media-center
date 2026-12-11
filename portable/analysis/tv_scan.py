#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline TV antenna-scan decision contracts (candidate for the frozen
``tv.scan`` row: native antenna scan — targeted source + full scan).

The registry row carries the DOC_ONLY baseline label and the anchor
``source/installed-package/kaffeine_next/README.md`` ("Kaffeine-style player
and native antenna scan"), i.e. a documentation anchor. The frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` nevertheless carries a REAL native
antenna-scan implementation, and its pure decision halves are ported here,
decision for decision, guard order for guard order, string for string and
bound for bound:

* ``source/installed-package/kaffeine_next/patch_upstream.py`` (frozen ref
  ``7821769…``, blob ``e5de236e7c8fde637ea8d3264c6abd52a3d1d351``) — the native
  Kaffeine antenna scanner (the row's own workflow, "targeted source + full
  scan"), beyond the CP115 ``tv.tune`` scope. CP115 already ports the targeted
  scan source and its detected multiplex table (blob lines 1721–1757);
  NOTHING of that is duplicated here — this row ports the REST of the frozen
  scan decisions:
  * the scan menu surface (line 1759: "Only clarify the built-in "Channels"
    control also opens scan."; lines 1769–1776: the ``dvb_channels`` item
    relabelled ``i18n("Channels / Antenna Scan")`` and the additional
    ``tihulu_dvb_full_scan`` action with the ``edit-find`` icon and the
    frozen label), ported as ``CHANNELS_MENU_LABEL``/
    ``FULL_SCAN_LABEL``/``dvb_menu_actions``;
  * the confirmation-protected full scanner (lines 1780–1804,
    ``DvbTab::showFullScanDialog``): a running scan is resumed instead of
    starting a second one, a live view that owns the device is asked the
    frozen ``QMessageBox::question`` sentence with ``QMessageBox::No`` as the
    frozen default, playback is stopped and the scan dialog is opened one
    event-loop turn later after the frozen ``750`` ms settling delay, and a
    declined question returns without touching playback — ported as
    ``CONFIRM_QUESTION``/``CONFIRM_DEFAULT_ANSWER``/``RELEASE_SETTLE_MS``/
    ``full_scan_request_decision``/``full_scan_confirmed``/``full_scan_plan``;
  * the Current Transponder fallback (lines 1763–1766): the full sweep must
    never silently shrink to the currently playing multiplex, which is why
    the stock Channels editor keeps its "Current Transponder" scope and the
    full scanner is an explicit, separate, confirmation-protected action —
    quoted verbatim as ``CURRENT_TRANSPONDER_NOTE`` because the comment IS
    the contract;
  * the single-owner scan dialog (lines 1811–1836): modeless instead of
    application-modal, exactly ONE scan dialog / frontend owner, reopening
    Channels focuses the original running scan, a new dialog is registered in
    the ``QPointer`` and created with ``WA_DeleteOnClose`` — ported as
    ``SCAN_DIALOG_MODELESS``/``SCAN_DIALOG_DELETE_ON_CLOSE``/
    ``SINGLE_SCAN_DIALOG_LIMIT``/``scan_dialog_open_decision``/
    ``scan_dialog_window_contract``;
  * the scanner-owned refusals (lines 1848–1882): tuning another channel,
    changing DVB receiver settings and starting an instant DVB recording are
    refused with the frozen ``QMessageBox::information`` sentences while the
    scanner owns the frontend, in the frozen guard order (tuning and
    recording require ``isScanning()``; the receiver settings guard requires
    only the open editor; a declined instant-record request is unchecked) —
    ported as ``SCAN_IN_PROGRESS_TITLE``/``CHANNEL_EDITOR_OPEN_TITLE``/
    ``TUNE_DURING_SCAN_REFUSAL``/``CONFIGURE_DURING_SCAN_REFUSAL``/
    ``RECORD_DURING_SCAN_REFUSAL``/``scan_owner_refusal``;
  * the ``isScanning`` decision (lines 1890–1892): the dialog "has a real
    DvbScan worker" exactly when its ``internal`` pointer is non-NULL —
    ported as ``is_scanning``;
  * the scan teardown ordering (lines 1935–1956): the pending status timer is
    stopped, the scan worker is deleted and cleared BEFORE the exclusive
    frontend release, and the release itself is conditional on
    ``!isLive && device`` with the device cleared afterwards — ported as
    ``scan_dialog_teardown_steps``;
  * the queued-callback guards (lines 1960–1992): a dialog accepted while the
    scanner still delivers ``foundChannels`` never flushes the channel model
    before its scan button is blocked and unchecked, a queued status tick
    after stop/release is ignored, a channel removed during scan/selection is
    skipped, and a queued completion must not stop a different scan — ported
    as ``dialog_accepted_steps``/``status_tick_allowed``/
    ``found_channel_allowed``/``scan_finish_allowed``;
  * the default scan source for a fresh tuner (lines 1994–2006): "No Source"
    is not a usable default for an auto-scannable T2 tuner, so a Gen2 DVB-T
    device with an empty configured source selects Kaffeine's own
    ``AUTO-T2-Normal`` source, while every explicit saved source stays
    unchanged — ported as ``AUTO_T2_NORMAL_INDEX``/
    ``default_scan_source_index``;
  * the scan/channel-import guard (lines 24–38, ``fix_sql_free_key``): the
    pinned upstream ``std::prev(container.constEnd(), -1)`` SIGSEGV that
    appears when scan results are imported is replaced by the backward
    iterator, fail-closed with the frozen ``ValueError`` sentences on any
    unexpected upstream shape — ported verbatim as ``sql_free_key_fixed``;
* ``source/installed-package/kaffeine_next/README.md`` (frozen ref
  ``7821769…``, blob ``33f9224d48e3a01d2f9acec864f02eda4eee6031``, the row's
  own baseline anchor) and ``TROUBLESHOOTING_2026-11-08.md`` (blob
  ``8b7475f3e66cb88c31536af338ececa69b349272``) plus ``HARDWARE_PANEL.md``
  (blob ``c482bffbb095f80e4462f6c7d191f8701c06d689``) — the frozen capability
  statements, quoted as ``TARGETED_SOURCE_NOTE``,
  ``NATIVE_SCANNER_ROUTE_NOTE``, ``LEGACY_SCANNER_WITHDRAWN_NOTE``,
  ``FULL_SWEEP_RELEASE_NOTE``, ``NATIVE_SCANNER_STOPS_PLAYBACK_NOTE``,
  ``NO_SCANNER_FRONTEND_THEFT_NOTE``, ``STOP_SCANNER_BEFORE_TUNING_NOTE``,
  ``NO_BLIND_SCAN_NOTE``, ``NO_SECOND_SCANNER_NOTE`` and
  ``SCAN_VERIFICATION_NOTE``.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported decision is an exact
  transcription of the frozen anchor: the same menu items, labels, icons and
  action names; the same confirmation sentence with the same fail-safe "No"
  default; the same 750 ms settling delay; exactly one scan dialog; the same
  guard conditions (tuning and recording check ``isScanning()``, receiver
  settings check the open editor, instant recording checks ``checked`` too);
  the same teardown and flush ordering; the same index arithmetic and the
  same fail-closed validator messages. The offline suite proves it by quoting
  every frozen C++ line, constant and comment from the blob's own source text
  and checking the guard order positionally, and by EXECUTING the frozen
  Python anchor (``fix_sql_free_key``, blob lines 24–38) on the same synthetic
  upstream sources and comparing the answers exactly (the Qt halves cannot
  execute in Python, so their parity is verbatim presence plus an arithmetic
  reference of the quoted C++ expressions, stated explicitly in the suite).
* **Synthetic input only.** No tuner, no ``/dev/dvb``, no DVB device manager,
  no scanner subprocess, no Qt, no ``w_scan_cpp``, no ``dvbv5-scan``, no
  channel database, no settings file, no HOME, no network and no owner data
  is read, started or required: dialog and action names are plain strings,
  ownership facts are plain booleans, the settling delay is a plain integer
  and the import guard rearranges plain text.
* **The scanner, the tuner and the channel model stay in Kaffeine.** The
  frequency sweep, the service tables, the filter buttons, the
  ``DvbScanDialog``/``DvbScan`` worker, the exclusive frontend acquisition and
  release, the ``QMessageBox`` presentation and the channel-database write are
  the quoted mechanism: this surface decides whether a full scan is offered,
  when it must confirm, what happens on refusal, how many scan dialogs may
  exist, which actions the scanner refuses, in which order the scanner is
  torn down, which queued callbacks are dropped and which default source a
  fresh tuner receives — and never opens a frontend, never starts a scanner
  and never rewrites a channel database.
* **Nothing is invented.** The confirmation sentence, the three refusals, the
  750 ms defer, the single-dialog bound, the modeless/delete-on-close window
  facts, the teardown order, the ``AUTO-T2-Normal`` index and every
  capability statement are the frozen constants. No second scanner is
  started, no frequency is swept, no channel is added, no saved scan source
  is overridden and no reception is claimed here, exactly like the frozen
  anchor.
* **Standard library only** — in fact NO import at all — and no runtime
  dependency on the protected snapshot: the frozen blobs are a TEST
  reference, never a runtime dependency.

This is an offline contract surface. It is NOT a channel scan and NOT proof
of reception: the actual frequency sweep, the real tuner lock and the import
of found services remain separate owner-authorized acceptance gates. The ASR
invalidation that follows a tuned channel is the shipped ``channel_handoff``
row, and the targeted scan source with its detected multiplex table is the
CP115 ``tv.tune`` row; neither is duplicated here.

A documented, deliberate exclusion: ``source/installed-package/tv_center/
scanner.py`` / ``scan_ui.py`` (frozen ref ``7821769…``, blobs
``6aca8cb4485ecdac386117a0afac6e9a7a6b7d2e`` /
``3562923e485db694b10e859fcb6ffd12f5de3e3c``) are a REAL scan
implementation, but they
are the withdrawn legacy route: the row's own baseline anchor states that
"The separate Python player and w_scan_cpp scanner have been withdrawn from
the default route; the old preview is available explicitly through
``tihulu-tv-center legacy-player`` for debugging only" (README lines 41–44),
and the native patch this row preserves forbids that route outright — "Use
Kaffeine's OWN DVB scan engine; absolutely no w_scan_cpp, dvbv5-scan
background child, or second frontend ownership" (patch_upstream.py lines
1719–1720). Its ``w_scan_cpp``/``dvbv5-scan`` subprocess halves are therefore
NOT ported here; the registry row's workflow is explicitly the native
antenna scan.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Frozen constants (patch_upstream.py, 7821769…, blob e5de236e…)
# ---------------------------------------------------------------------------

# The frozen menu clarification (line 1761-1762): the built-in "Channels"
# control also opens the scan, so the label says so.
CHANNELS_MENU_LABEL = "Channels / Antenna Scan"

# The frozen action object names (lines 1770 and 1775), verbatim.
CHANNELS_ACTION = "dvb_channels"
FULL_SCAN_ACTION = "tihulu_dvb_full_scan"

# The frozen full-scan action label (line 1773) and icon (line 1772),
# verbatim: the ellipsis marks the confirmation-protected dialog.
FULL_SCAN_LABEL = "Full Antenna Scan..."
FULL_SCAN_ICON = "edit-find"

# The frozen confirmation dialog (lines 1793-1795), verbatim: the title, the
# question and the Yes|No button set whose frozen DEFAULT is No.
CONFIRM_TITLE = "Full Antenna Scan"
CONFIRM_QUESTION = "Stop live TV temporarily to scan multiple frequencies?"
CONFIRM_BUTTONS = ("yes", "no")
CONFIRM_DEFAULT_ANSWER = "no"
ANSWER_YES = "yes"

# The frozen settling delay (line 1800): one event-loop turn is approximated
# by a single 750 ms timer so the asynchronous player has released the
# exclusive frontend before the scan dialog opens the same one.
RELEASE_SETTLE_MS = 750

# The frozen refusal titles (lines 1853, 1867, 1878), verbatim.
SCAN_IN_PROGRESS_TITLE = "Antenna scan in progress"
CHANNEL_EDITOR_OPEN_TITLE = "Channel editor is open"

# The frozen refusal sentences (lines 1854-1855, 1868, 1879), verbatim. The
# frozen C++ string concatenation across source lines is joined with single
# spaces exactly like the compiled i18n sentence.
TUNE_DURING_SCAN_REFUSAL = ("Stop or finish the antenna scan before tuning "
                            "another TV channel. Other media and application "
                            "tools remain available.")
CONFIGURE_DURING_SCAN_REFUSAL = ("Close the Channels window before changing "
                                 "DVB receiver settings.")
RECORD_DURING_SCAN_REFUSAL = ("An instant DVB recording cannot start on the "
                              "tuner during its scan.")

# The frozen full-scan request outcomes, in the frozen branch order of
# DvbTab::showFullScanDialog (lines 1780-1804).
OUTCOME_RESUME = "resume"
OUTCOME_CONFIRM = "confirm"
OUTCOME_DECLINED = "declined"
OUTCOME_STOP_AND_SCAN = "stop_and_scan"
OUTCOME_OPEN = "open"

# The frozen scan-dialog outcomes (lines 1822-1836).
DIALOG_FOCUS = "focus"
DIALOG_CREATE = "create"

# The frozen single-owner window facts (lines 1814-1815 and 1832-1835):
# exactly ONE scan dialog / frontend owner, MODELESS so the user may navigate
# local media, online radio, subtitles and settings during a long RF sweep,
# and WA_DeleteOnClose so the QPointer clears when the dialog is destroyed.
SINGLE_SCAN_DIALOG_LIMIT = 1
SCAN_DIALOG_MODELESS = False
SCAN_DIALOG_DELETE_ON_CLOSE = True

# The frozen default scan source (lines 2000-2004): Kaffeine's own
# AUTO-T2-Normal entry is sourceBox index 1 for a Gen2 DVB-T device whose
# configured scan source is empty; every explicit saved source is unchanged.
AUTO_T2_NORMAL_INDEX = 1
TRANSMISSION_TYPE_T = "DvbT"

# The frozen scan/channel-import guard (lines 30-31 and 33/38): the pinned
# upstream iterator defect, its fix, and its two fail-closed refusals.
SQL_ALLOCATOR_OLD = "std::prev(container.constEnd(), -1)"
SQL_ALLOCATOR_FIXED = "std::prev(container.constEnd())"
SQL_EMPTY_GUARD = "if (!container.isEmpty()) {"
SQL_MISSING_GUARD_REFUSAL = ("Unexpected Kaffeine SQL allocator: missing "
                             "empty-container guard")
SQL_UNIDENTIFIED_REFUSAL = ("Unexpected Kaffeine SQL allocator: cannot "
                            "identify invalid iterator")

# The frozen DVBTab action identifiers the scanner refuses, matching the
# patched member functions (playChannel, configureDvb, instantRecord).
ACTION_TUNE_CHANNEL = "tune_channel"
ACTION_CONFIGURE_DVB = "configure_dvb"
ACTION_INSTANT_RECORD = "instant_record"


# ---------------------------------------------------------------------------
# Frozen capability statements (README.md, TROUBLESHOOTING_2026-11-08.md,
# HARDWARE_PANEL.md — quoted verbatim, including their markdown emphasis)
# ---------------------------------------------------------------------------

# The row's own baseline anchor: README "Kaffeine-style player and native
# antenna scan" (blob 33f9224d…), the targeted-source capability statement.
TARGETED_SOURCE_NOTE = ("The targeted scan source is implemented *inside "
                        "Kaffeine's own DvbManager::getTransponders* so it "
                        "continues working even if the optional scanfile.dvb "
                        "is missing or stale. This does not use w_scan_cpp, "
                        "dvbv5-scan, Python USB access or WebUSB, and does "
                        "not touch saved channel databases.")

# The frozen single-default-interface statement (README lines 38-41): the
# native Kaffeine interface is the only default television route.
NATIVE_SCANNER_ROUTE_NOTE = ("**There is now only one default television "
                             "interface:** Kaffeine's original channel "
                             "sidebar, live player, normal playback controls, "
                             "EPG, channel editor, Teletext and recording UI. "
                             "Opening either `tihulu-tv-center` or "
                             "`tihulu-kaffeine` launches **Kaffeine's "
                             "Television tab**.")

# The frozen withdrawal of the legacy Python scanner (README lines 42-44):
# the reason the TV Center w_scan_cpp scanner is NOT this row's route.
LEGACY_SCANNER_WITHDRAWN_NOTE = ("The separate Python player and w_scan_cpp "
                                 "scanner have been withdrawn from the "
                                 "default route; the old preview is available "
                                 "explicitly through `tihulu-tv-center "
                                 "legacy-player` for debugging only.")

# The frozen user-facing description of the confirmation-protected full sweep
# (README lines 56-59), quoted verbatim.
FULL_SWEEP_RELEASE_NOTE = ("If video is playing, confirm that Kaffeine may "
                           "stop live playback temporarily: this releases the "
                           "frontend for a full frequency sweep rather than "
                           "restricting the normal **Channels** editor to the "
                           "currently playing transponder.")

# The frozen troubleshooting statement (TROUBLESHOOTING_2026-11-08.md line 12),
# quoted verbatim: the native scanner stops playback only when the operator
# confirms it, and found channels require real tuner lock and broadcast
# tables.
NATIVE_SCANNER_STOPS_PLAYBACK_NOTE = ("Use **Television → Full Antenna "
                                      "Scan...**; the native scanner stops "
                                      "live playback first when requested. "
                                      "Found channels require real tuner "
                                      "lock and broadcast tables.")

# The frozen no-frontend-theft statement (TROUBLESHOOTING_2026-11-08.md lines
# 52-53), quoted verbatim: a running scan's frontend is never taken.
NO_SCANNER_FRONTEND_THEFT_NOTE = ("It will never automatically remap a "
                                  "channel's source, take a scanner's "
                                  "frontend, restart arbitrary services or "
                                  "force-disconnect other software.")

# The frozen "stop the scanner first" statement
# (TROUBLESHOOTING_2026-11-08.md lines 64-65), quoted verbatim.
STOP_SCANNER_BEFORE_TUNING_NOTE = ("If a scanner is still running, "
                                   "stop/finish it before changing TV "
                                   "channels.")

# The frozen no-blind-sweep statement (HARDWARE_PANEL.md line 44), quoted
# verbatim: opening TV tunes the remembered channel and sweeps nothing.
NO_BLIND_SCAN_NOTE = "No blind full-band scan is performed."

# The frozen no-second-scanner statement (README.md line 425), quoted
# verbatim: the tuner and Kaffeine are never replaced by another scanner.
NO_SECOND_SCANNER_NOTE = ("The tuner and Kaffeine must not be replaced with "
                          "another scanner.")

# The frozen verification statement (README.md lines 883-885), quoted
# verbatim: passing tests never proves a physical receiver scan.
SCAN_VERIFICATION_NOTE = ("GitHub CI validates source patch application, Qt5 "
                          "compilation and Python tests. It cannot verify "
                          "physical receiver scans, live latency/quality, "
                          "hardware audio output or desktop compositor "
                          "behavior.")


# ---------------------------------------------------------------------------
# Frozen comments quoted from patch_upstream.py (the comment IS the contract)
# ---------------------------------------------------------------------------

# Lines 1763-1766, verbatim: why the full scanner is explicit and
# confirmation-protected instead of shrinking to the playing multiplex.
CURRENT_TRANSPONDER_NOTE = ("A full frequency sweep must not silently shrink "
                            "to the currently playing mux. Kaffeine's "
                            "original Channels dialog deliberately provides "
                            "\"Current Transponder\" when the live view owns "
                            "the tuner. Add an explicit, confirmation-"
                            "protected full scanner instead.")

# Line 1759, verbatim: the built-in Channels control also opens scan.
CHANNELS_LABEL_NOTE = ("Only clarify the built-in \"Channels\" control also "
                       "opens scan.")

# Lines 1811-1815, verbatim: the modeless single-owner dialog decision.
MODELESS_SINGLE_OWNER_NOTE = ("Kaffeine's stock Channels dialog is "
                              "application-modal even while the scanner runs "
                              "asynchronously. Make it modeless so the user "
                              "may navigate local media, online radio, "
                              "subtitles and settings during a long RF sweep. "
                              "Keep exactly ONE scan dialog / frontend owner, "
                              "and protect live DVB tuning from stealing the "
                              "single receiver while it is scanning.")

# Lines 1789-1791, verbatim: why the confirmation exists at all.
EXCLUSIVE_OWNERSHIP_NOTE = ("The native DVB scanner needs exclusive tuner "
                            "ownership for changing frequencies; Kaffeine's "
                            "Channels editor can instead stay attached to a "
                            "single currently playing transponder.")

# Line 1825, verbatim: reopening Channels focuses the running scan.
REOPEN_FOCUSES_SCAN_NOTE = ("Reopening Channels focuses the original running "
                            "scan.")

# Lines 1864-1865, verbatim: the receiver-settings guard reason.
CONFIGURE_RACE_NOTE = ("Changing DVB sources while its channel editor is open "
                       "would race the editor's cloned channel model or "
                       "active tuner ownership.")

# Lines 1841-1842, verbatim: the dialog must die before the manager.
DIALOG_BEFORE_MANAGER_NOTE = ("Child QObjects may otherwise destroy the "
                              "manager BEFORE the dialog. Stop the scanner / "
                              "release the tuner while its manager still "
                              "exists.")

# Line 1891, verbatim: what isScanning() means.
IS_SCANNING_NOTE = ("When true, this dialog has a real DvbScan worker and "
                    "must retain its frontend.")

# Line 1949, verbatim: the teardown order that stops the import/teardown
# crash.
STOP_BEFORE_RELEASE_NOTE = ("A live scan must stop using the frontend BEFORE "
                            "exclusive release.")

# Lines 1962-1963, verbatim: the channel model is never flushed mid-scan.
NO_FLUSH_DURING_SCAN_NOTE = ("Never mutate/flush the channel model while the "
                             "scanner is still delivering foundChannels and "
                             "holding a backend tuner.")

# Line 1977, verbatim: a queued status tick after stop/release is ignored.
QUEUED_TICK_NOTE = ("A queued status tick can arrive just after "
                    "stop/release.")

# Lines 1990-1991, verbatim: a queued completion must not stop another scan.
QUEUED_COMPLETION_NOTE = ("A previously queued completion must not stop a "
                          "different scan.")

# Line 1982, verbatim: a channel removed during scan/selection is skipped.
REMOVED_CHANNEL_NOTE = "removed during scan/selection"

# Lines 2000-2001, verbatim: the auto-scannable tuner default.
NO_SOURCE_DEFAULT_NOTE = ("No Source is not a usable default for an "
                          "auto-scannable T2 tuner. Keep all explicit saved "
                          "scan sources unchanged.")


# ---------------------------------------------------------------------------
# Frozen scan menu surface
# ---------------------------------------------------------------------------

def dvb_menu_actions():
    """The frozen Television menu scan entries, in the frozen order.

    The built-in ``dvb_channels`` item comes first with the clarified label
    (it opens the scan-capable Channels editor; its own connect predates the
    patch and is not quoted here), followed by the additional
    ``tihulu_dvb_full_scan`` action with the ``edit-find`` theme icon, the
    ellipsis label and the frozen connect to ``showFullScanDialog``. The
    addition is never a replacement: Kaffeine's own sidebar, playback buttons
    and channel editor stay exactly where they were.
    """
    return (
        {"action": CHANNELS_ACTION, "label": CHANNELS_MENU_LABEL,
         "icon": None, "callback": None},
        {"action": FULL_SCAN_ACTION, "label": FULL_SCAN_LABEL,
         "icon": FULL_SCAN_ICON, "callback": "showFullScanDialog"},
    )


def channels_menu_label():
    """The frozen relabelled Channels menu text, verbatim (line 1762)."""
    return CHANNELS_MENU_LABEL


# ---------------------------------------------------------------------------
# Frozen confirmation-protected full scanner (DvbTab::showFullScanDialog)
# ---------------------------------------------------------------------------

def full_scan_request_decision(scan_dialog_open, live_device_owned):
    """The frozen full-scan request branch, verbatim (lines 1780-1804).

    Decides what a full-scan request does, in the frozen order:

    1. a scan dialog that already exists owns the sole frontend, so the
       request is answered by RESUMING that window — a second scanner, a
       second dialog and a second frontend owner are impossible by
       construction;
    2. a live view that currently owns the device must be asked first,
       because the full sweep needs the exclusive tuner;
    3. with no live playback the channel (scan) dialog opens immediately.

    ``live_device_owned`` is the caller-observed answer to the frozen
    ``manager->getLiveView()->getDevice() != NULL``; no device is inspected
    here.
    """
    if scan_dialog_open:
        return OUTCOME_RESUME
    if live_device_owned:
        return OUTCOME_CONFIRM
    return OUTCOME_OPEN


def full_scan_confirmed(answer):
    """The frozen confirmation gate, verbatim (line 1795).

    Only the explicit Yes passes. Every other answer — including the frozen
    ``QMessageBox::No`` default — is a refusal, so an unattended or dismissed
    question can never stop the user's live playback.
    """
    return answer == ANSWER_YES


def full_scan_request_needs_confirmation(live_device_owned):
    """The frozen confirmation precondition, verbatim (line 1792)."""
    return bool(live_device_owned)


def full_scan_plan(scan_dialog_open, live_device_owned,
                   answer=CONFIRM_DEFAULT_ANSWER):
    """The frozen full-scan plan, verbatim (lines 1780-1804).

    Composes the frozen branch order into the plan the live view executes:

    * ``resume`` — raise the existing scan window and touch nothing else;
    * ``declined`` — return without stopping playback, without opening a
      dialog and without a timer;
    * ``stop_and_scan`` — stop live playback, then open the scan dialog one
      event-loop turn later after the frozen 750 ms settling delay, so the
      asynchronous player has released the DVB frontend first;
    * ``open`` — open the scan dialog immediately, because no live view holds
      the tuner.

    The plan is a decision only: it stops nothing, opens nothing and tunes
    nothing by itself.
    """
    decision = full_scan_request_decision(scan_dialog_open,
                                          live_device_owned)
    if decision == OUTCOME_RESUME:
        return {"outcome": OUTCOME_RESUME, "confirm": False,
                "stop_live": False, "settle_ms": 0, "open_scan_dialog": False}
    if decision == OUTCOME_OPEN:
        return {"outcome": OUTCOME_OPEN, "confirm": False,
                "stop_live": False, "settle_ms": 0, "open_scan_dialog": True}
    if not full_scan_confirmed(answer):
        return {"outcome": OUTCOME_DECLINED, "confirm": True,
                "stop_live": False, "settle_ms": 0, "open_scan_dialog": False}
    return {"outcome": OUTCOME_STOP_AND_SCAN, "confirm": True,
            "stop_live": True, "settle_ms": RELEASE_SETTLE_MS,
            "open_scan_dialog": True}


def release_settle_delay_ms():
    """The frozen frontend-release settling delay, verbatim (line 1800)."""
    return RELEASE_SETTLE_MS


# ---------------------------------------------------------------------------
# Frozen single-owner scan dialog (DvbTab::showChannelDialog)
# ---------------------------------------------------------------------------

def scan_dialog_open_decision(scan_dialog_open):
    """The frozen single-owner dialog decision, verbatim (lines 1822-1836).

    When a scan dialog already exists the request is answered by FOCUSING it
    (show / raise / activateWindow) — the original running scan is never
    replaced, duplicated or restarted. Only when no dialog exists is a new
    ``DvbScanDialog`` registered in the ``QPointer`` and shown.
    """
    return DIALOG_FOCUS if scan_dialog_open else DIALOG_CREATE


def scan_dialog_window_contract():
    """The frozen scan-dialog window facts, verbatim (lines 1814-1835).

    Exactly one dialog, modeless instead of application-modal, created with
    ``WA_DeleteOnClose`` so the ``QPointer`` clears when it is destroyed — the
    bound that keeps exactly ONE scan dialog / frontend owner alive.
    """
    return {"max_dialogs": SINGLE_SCAN_DIALOG_LIMIT,
            "modal": SCAN_DIALOG_MODELESS,
            "delete_on_close": SCAN_DIALOG_DELETE_ON_CLOSE}


def is_scanning(internal_present):
    """The frozen ``DvbScanDialog::isScanning`` decision (lines 1890-1892).

    The dialog is scanning exactly when it holds a real ``DvbScan`` worker
    (a non-NULL ``internal``), which is also the condition under which it
    must retain its frontend. An editor that is merely open after a finished
    scan answers False: tuning is allowed again, the receiver-settings guard
    is not.
    """
    return bool(internal_present)


# ---------------------------------------------------------------------------
# Frozen scanner-owned refusals
# ---------------------------------------------------------------------------

def scan_owner_refusal(action, scan_dialog_open, scanning,
                       checked=True):
    """The frozen scanner-ownership refusals, in the frozen guard order.

    Three patched member functions refuse to steal the frontend from the
    native scanner, each with its OWN guard:

    * tuning another channel (``playChannel``, lines 1850-1857) requires an
      open dialog that IS scanning, and answers with the frozen
      "Stop or finish the antenna scan…" sentence — other media and
      application tools stay available;
    * changing DVB receiver settings (``configureDvb``, lines 1861-1871)
      requires only the open channel editor — even a finished one, because
      reconfiguring would race its cloned channel model — and raises the
      editor beside the frozen sentence;
    * starting an instant DVB recording (``instantRecord``, lines 1874-1882)
      additionally requires the request to be a real ``checked`` toggle, and
      unchecks the action again before answering the frozen sentence.

    Returns the frozen ``(title, sentence, uncheck)`` triple when the action
    is refused and ``None`` when it is allowed. An unknown action is never
    guessed: it answers ``None`` only for the exact frozen action names.
    """
    if action == ACTION_TUNE_CHANNEL:
        if scan_dialog_open and is_scanning(scanning):
            return {"title": SCAN_IN_PROGRESS_TITLE,
                    "sentence": TUNE_DURING_SCAN_REFUSAL, "uncheck": False}
        return None
    if action == ACTION_CONFIGURE_DVB:
        if scan_dialog_open:
            return {"title": CHANNEL_EDITOR_OPEN_TITLE,
                    "sentence": CONFIGURE_DURING_SCAN_REFUSAL,
                    "uncheck": False}
        return None
    if action == ACTION_INSTANT_RECORD:
        if checked and scan_dialog_open and is_scanning(scanning):
            return {"title": SCAN_IN_PROGRESS_TITLE,
                    "sentence": RECORD_DURING_SCAN_REFUSAL, "uncheck": True}
        return None
    return None


# ---------------------------------------------------------------------------
# Frozen scan teardown ordering and queued-callback guards
# ---------------------------------------------------------------------------

def scan_dialog_teardown_steps(device, is_live):
    """The frozen ``~DvbScanDialog`` ordering, verbatim (lines 1945-1956).

    The pinned upstream destructor released the exclusive tuner BEFORE
    destroying the scan worker, and the worker could still reference the
    frontend during its own destruction. The frozen order is therefore:
    stop the pending status timer, delete the worker, clear the pointer, and
    only THEN — for a scan dialog (``!isLive``) that actually holds a device —
    release the device exclusively and clear it.
    """
    steps = ["stop_status_timer", "delete_internal", "clear_internal"]
    if not is_live and device:
        steps.append("release_device_exclusive")
        steps.append("clear_device")
    return tuple(steps)


def status_tick_allowed(device_present):
    """The frozen ``updateStatus`` guard, verbatim (lines 1975-1979).

    A status tick queued just after stop/release must be dropped, so a NULL
    device ends the update instead of dereferencing it.
    """
    return bool(device_present)


def found_channel_allowed(channel_present):
    """The frozen foundChannels guard, verbatim (lines 1980-1984).

    A channel pointer that was removed during scan/selection is skipped
    instead of being copied into the model.
    """
    return bool(channel_present)


def scan_finish_allowed(scanning):
    """The frozen ``scanFinished`` guard, verbatim (lines 1988-1992).

    A previously queued completion must not stop a DIFFERENT scan, so a
    dialog without a worker ignores it.
    """
    return bool(scanning)


def dialog_accepted_steps(scanning):
    """The frozen ``dialogAccepted`` ordering, verbatim (lines 1960-1969).

    While the scanner is still delivering ``foundChannels`` and holding a
    backend tuner the channel model must NEVER be flushed first: the scan
    button's signals are blocked, the button is unchecked and stopped, and
    only then is the model cloned. Without a worker the clone happens
    immediately, exactly like the frozen branch.
    """
    if not is_scanning(scanning):
        return ("clone_channel_model",)
    return ("block_scan_button_signals", "uncheck_scan_button",
            "scan_button_clicked_false", "clone_channel_model")


# ---------------------------------------------------------------------------
# Frozen default scan source for a fresh tuner (dvbconfigdialog.cpp)
# ---------------------------------------------------------------------------

def default_scan_source_index(is_gen2, transmission_type, configured_source,
                              source_index):
    """The frozen default scan-source decision, verbatim (lines 1998-2006).

    A freshly selected Gen2 DVB-T tuner must be immediately scannable, so
    "No Source" is replaced by Kaffeine's OWN real ``AUTO-T2-Normal`` source
    (``sourceBox`` index 1). Every explicitly saved scan source is kept
    unchanged — including the targeted source, which the user opted into —
    and every other transmission type keeps the frozen ``sourceIndex + 1``
    placement.
    """
    if is_gen2 and transmission_type == TRANSMISSION_TYPE_T and \
            not configured_source:
        return AUTO_T2_NORMAL_INDEX
    return int(source_index) + 1


def auto_t2_normal_applies(is_gen2, transmission_type, configured_source):
    """The frozen AUTO-T2-Normal precondition, verbatim (lines 2002-2003)."""
    return bool(is_gen2 and transmission_type == TRANSMISSION_TYPE_T
                and not configured_source)


# ---------------------------------------------------------------------------
# Frozen scan/channel-import guard (fix_sql_free_key)
# ---------------------------------------------------------------------------

def sql_free_key_fixed(source: str) -> str:
    """Fix Kaffeine 2.0.19's invalid QMap iterator in scan/channel import.

    Guard the expected implementation shape to avoid applying this
    narrowly targeted fix against an unrelated upstream revision.

    Transcribed decision for decision from the frozen ``fix_sql_free_key``
    (blob lines 24-38): the upstream ``std::prev(container.constEnd(), -1)``
    moves FORWARD from ``end()`` and dereferences an invalid map iterator
    when two or more scan results are imported (KDE #503740), so it is
    replaced by the backward ``std::prev(container.constEnd())``. The
    empty-container guard is required before the rewrite, an already-correct
    upstream is returned unchanged (idempotent), and ANY other shape raises
    the frozen ValueError instead of guessing.
    """
    old = SQL_ALLOCATOR_OLD
    fixed = SQL_ALLOCATOR_FIXED
    if SQL_EMPTY_GUARD not in source:
        raise ValueError(SQL_MISSING_GUARD_REFUSAL)
    if source.count(old) == 1:
        return source.replace(old, fixed)
    if old not in source and source.count(fixed) == 1:
        return source
    raise ValueError(SQL_UNIDENTIFIED_REFUSAL)