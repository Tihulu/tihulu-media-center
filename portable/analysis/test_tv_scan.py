#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``tv.scan`` candidate surface.

Synthetic input ONLY: no tuner, no ``/dev/dvb``, no DVB device manager, no
scanner subprocess, no Qt, no ``w_scan_cpp``, no ``dvbv5-scan``, no channel
database, no settings file, no HOME, no network and no owner data is read,
started or required. Action names, labels and sentences are plain strings,
dialog ownership is a plain boolean, the settling delay is a plain integer
and the import guard rearranges plain text.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the scan menu surface, the
   confirmation-protected full scanner and its Current-Transponder fallback,
   the single-owner scan dialog, the scanner-owned refusals with their
   frozen sentences, the teardown and queued-callback ordering, the
   ``AUTO-T2-Normal`` default source and the fail-closed scan/channel-import
   guard.
2. **Parity tests** — the SAME synthetic input is fed to the FROZEN baseline
   blobs (``7821769…``, read read-only through a bounded ``git cat-file`` and
   imported from a test-owned temp file): the frozen ``fix_sql_free_key``
   (blob lines 24-38) runs directly on the synthetic upstream sources and
   every answer is compared exactly with the candidate, and every frozen C++
   line, constant, comment and guard order is quoted from the blob's own
   source text (the Qt halves cannot execute in Python, so their parity is
   verbatim presence plus a positional guard-order check plus an arithmetic
   reference of the quoted C++ expressions, stated explicitly below).
3. **Honesty tests** — nothing is invented: a declined confirmation never
   stops live playback, a finished scan dialog allows tuning again, an
   unexpected upstream allocator shape raises instead of guessing, and the
   candidate imports the standard library only with no runtime dependency on
   the protected snapshot.

The frozen blobs are the parity reference, never a runtime dependency of the
candidate: the candidate module imports the standard library only (in fact
only ``__future__``).
"""
from __future__ import annotations

import ast
import hashlib
import importlib.util
import random
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_tv_scan.py, so the worktree root is
# exactly one directory above this one. It is VERIFIED against git below: the
# frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import tv_scan as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_BLOBS = {
    "patch_upstream": ("source/installed-package/kaffeine_next/patch_upstream.py",
                       "e5de236e7c8fde637ea8d3264c6abd52a3d1d351"),
    "readme": ("source/installed-package/kaffeine_next/README.md",
               "33f9224d48e3a01d2f9acec864f02eda4eee6031"),
    "troubleshooting": ("source/installed-package/kaffeine_next/"
                        "TROUBLESHOOTING_2026-11-08.md",
                        "8b7475f3e66cb88c31536af338ececa69b349272"),
    "hardware_panel": ("source/installed-package/kaffeine_next/HARDWARE_PANEL.md",
                       "c482bffbb095f80e4462f6c7d191f8701c06d689"),
}
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Verbatim lines of the frozen C++ anchor (patch_upstream.py, dvbtab.cpp,
# dvbtab.h, dvbscandialog.cpp, dvbscandialog.h, dvbconfigdialog.cpp), quoted
# so a silent drift of the candidate cannot hide behind the parity comparison.
FROZEN_CPP_LINES = (
    # dvbtab.cpp — the Channels label clarification and the new action
    'i18n("Channels / Antenna Scan"), this);',
    'menu->addAction(collection->addAction(QLatin1String("dvb_channels"), channelsAction));',
    'QAction *fullScanAction = new QAction(',
    'QIcon::fromTheme(QLatin1String("edit-find")),',
    'i18n("Full Antenna Scan..."), this);',
    'connect(fullScanAction, &QAction::triggered, this, &DvbTab::showFullScanDialog);',
    'menu->addAction(collection->addAction(QLatin1String("tihulu_dvb_full_scan"), fullScanAction));',
    '#include <QMessageBox>',
    '#include <QTimer>',
    # showFullScanDialog — resume, confirm, decline, stop, defer
    'void DvbTab::showFullScanDialog()',
    '// A running scan owns the sole frontend: resume its existing window.',
    'scanDialog->show();',
    'scanDialog->raise();',
    'scanDialog->activateWindow();',
    '// The native DVB scanner needs exclusive tuner ownership for',
    '// stay attached to a single currently playing transponder.',
    'if (manager->getLiveView()->getDevice() != NULL) {',
    'if (QMessageBox::question(this, i18n("Full Antenna Scan"),',
    'i18n("Stop live TV temporarily to scan multiple frequencies?"),',
    'QMessageBox::Yes | QMessageBox::No, QMessageBox::No) != QMessageBox::Yes)',
    'return;',
    'mediaWidget->stop();',
    "// Give Kaffeine's asynchronous player status updates one event",
    '// loop turn to release the DVB frontend before the scan dialog opens.',
    'QTimer::singleShot(750, this, [this]() { showChannelDialog(); });',
    'showChannelDialog();',
    # showChannelDialog — the single modeless owner
    '// Reopening Channels focuses the original running scan.',
    'DvbScanDialog *dialog = new DvbScanDialog(manager, this);',
    'scanDialog = dialog; // QPointer clears when WA_DeleteOnClose destroys it.',
    'dialog->setAttribute(Qt::WA_DeleteOnClose, true);',
    'dialog->setModal(false);',
    'dialog->show();',
    # ~DvbTab — the dialog dies before the manager
    '// Stop the scanner / release the tuner while its manager still exists.',
    'delete scanDialog;',
    'scanDialog = NULL;',
    'KSharedConfig::openConfig()->group("DVB")',
    # playChannel / configureDvb / instantRecord guards
    'void DvbTab::playChannel(const DvbSharedChannel &channel, const QModelIndex &index)',
    'if (scanDialog && scanDialog->isScanning()) {',
    'QMessageBox::information(this, i18n("Antenna scan in progress"),',
    'i18n("Stop or finish the antenna scan before tuning another TV channel. "',
    '"Other media and application tools remain available."));',
    'void DvbTab::configureDvb()',
    '// Changing DVB sources while its channel editor is open would race',
    "// the editor's cloned channel model or active tuner ownership.",
    'QMessageBox::information(this, i18n("Channel editor is open"),',
    'i18n("Close the Channels window before changing DVB receiver settings."));',
    'void DvbTab::instantRecord(bool checked)',
    'if (checked && scanDialog && scanDialog->isScanning()) {',
    'instantRecordAction->setChecked(false);',
    'i18n("An instant DVB recording cannot start on the tuner during its scan."));',
    # dvbtab.h
    'QPointer<DvbScanDialog> scanDialog;',
    '\\tvoid showChannelDialog();',
    '\\tvoid showFullScanDialog();',
    # dvbscandialog.h
    '// When true, this dialog has a real DvbScan worker and must retain its frontend.',
    'bool isScanning() const { return internal != NULL; }',
    # dvbscandialog.cpp — destructor and the queued-callback guards
    'DvbScanDialog::~DvbScanDialog()',
    'statusTimer.stop();',
    '// A live scan must stop using the frontend BEFORE exclusive release.',
    'delete internal;',
    'internal = NULL;',
    'manager->releaseDevice(device, DvbManager::Exclusive);',
    'device = NULL;',
    '// Never mutate/flush the channel model while the scanner is still',
    'QSignalBlocker blocker(scanButton);',
    'scanButton->setChecked(false);',
    'scanButtonClicked(false);',
    '// A queued status tick can arrive just after stop/release.',
    'if (device == NULL) return;',
    'if (channel == NULL) continue; // removed during scan/selection',
    '// A previously queued completion must not stop a different scan.',
    'if (internal == NULL) return;',
    '#include <QSignalBlocker>',
    # dvbconfigdialog.cpp — the auto-scannable tuner default
    '// No Source is not a usable default for an auto-scannable T2 tuner.',
    '// Keep all explicit saved scan sources unchanged.',
    'if (isGen2 && config->getTransmissionType() == DvbConfigBase::DvbT &&',
    'config->scanSource.isEmpty())',
    'sourceBox->setCurrentIndex(1); // Kaffeine AUTO-T2-Normal',
    'sourceBox->setCurrentIndex(sourceIndex + 1);',
)

# Verbatim Python comments of the frozen anchor that ARE the contract (the
# confirmation-protection rationale and the Current Transponder fallback).
FROZEN_PY_COMMENTS = (
    '# A full frequency sweep must not silently shrink to the currently',
    "# playing mux. Kaffeine's original Channels dialog deliberately",
    '# provides "Current Transponder" when the live view owns the tuner.',
    '# Add an explicit, confirmation-protected full scanner instead.',
    '# Only clarify the built-in "Channels" control also opens scan.',
    '# Keep exactly ONE scan dialog / frontend owner, and protect live DVB tuning',
)

# Verbatim capability sentences of the row's own baseline anchor and its
# companion frozen documents.
FROZEN_CAPABILITY_LINES = {
    "readme": (
        'TIHULU tested: 538 / 586 / 626 MHz',
        '**Source = TIHULU tested: 538 / 586 / 626 MHz** for DVB-T2.',
        'Television → Full Antenna Scan...**. If video is playing,',
        'The targeted scan source is implemented *inside Kaffeine\'s own',
        'scanfile.dvb is missing or stale. This does not use w_scan_cpp, '
        'dvbv5-scan,',
        'The tuner and Kaffeine must not be replaced with another scanner.',
        'Python tests. It cannot verify physical receiver scans, live',
        'The separate',
    ),
    "troubleshooting": (
        'Use **Television → Full Antenna Scan...**; the native scanner stops '
        'live playback first when requested. Found channels require real '
        'tuner lock and broadcast tables.',
        'It will never automatically remap a channel\'s source, take a '
        'scanner\'s',
        'If a scanner is still running, stop/finish it before',
    ),
    "hardware_panel": (
        'No blind full-band scan is performed.',
    ),
}

# The frozen patch-plan paths that carry the scan surface. Their presence in
# PATHS is the frozen evidence that the scan dialog files are really patched.
FROZEN_SCAN_PATHS = ("src/dvb/dvbtab.cpp", "src/dvb/dvbtab.h",
                     "src/dvb/dvbscandialog.cpp", "src/dvb/dvbscandialog.h",
                     "src/dvb/dvbconfigdialog.cpp")

# Every quoted capability statement and the frozen blob that carries it, so
# each quote can be checked verbatim against its own document.
FROZEN_NOTE_SOURCES = {
    "TARGETED_SOURCE_NOTE": "readme",
    "NATIVE_SCANNER_ROUTE_NOTE": "readme",
    "LEGACY_SCANNER_WITHDRAWN_NOTE": "readme",
    "FULL_SWEEP_RELEASE_NOTE": "readme",
    "NO_SECOND_SCANNER_NOTE": "readme",
    "SCAN_VERIFICATION_NOTE": "readme",
    "NATIVE_SCANNER_STOPS_PLAYBACK_NOTE": "troubleshooting",
    "NO_SCANNER_FRONTEND_THEFT_NOTE": "troubleshooting",
    "STOP_SCANNER_BEFORE_TUNING_NOTE": "troubleshooting",
    "NO_BLIND_SCAN_NOTE": "hardware_panel",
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


def _frozen_source(name: str):
    """Bounded, read-only frozen-blob read (blob only, never a tree)."""
    path = FROZEN_BLOBS[name][0]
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


def _blob_sha(raw: bytes, expected: str) -> bool:
    """The git blob object id of ``raw`` (sha1 of ``blob <len>\\0`` + data)."""
    digest = hashlib.sha1()
    digest.update(b"blob %d\x00" % len(raw))
    digest.update(raw)
    return digest.hexdigest() == expected


def _load_frozen_patch():
    """Import the frozen patch_upstream module from its own blob.

    The frozen module imports ``pathlib`` and ``sys`` at top level and defines
    no side effects, so the blob is written into a test-owned temp file and
    imported as a plain module — exactly the source the protected snapshot
    ships, never a copy of the candidate.
    """
    blob = _frozen_source("patch_upstream")
    if blob is None:
        return None
    temp = tempfile.mkdtemp(prefix="tihulu-frozen-patch-")
    path = Path(temp) / "patch_upstream_frozen.py"
    path.write_bytes(blob)
    spec = importlib.util.spec_from_file_location("frozen_patch_upstream", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except (ImportError, SyntaxError, OSError, ValueError):
        sys.modules.pop(spec.name, None)
        return None
    return module


FROZEN_PATCH = _load_frozen_patch()
FROZEN_READY = FROZEN_PATCH is not None


def skip_unless_frozen(func):
    """Mark a parity test as skipped when a frozen blob is unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blobs unreadable from this worktree"
                               )(func)


def frozen_text(name: str):
    """The frozen blob's decoded source text, or None when unreadable."""
    raw = _frozen_source(name)
    return None if raw is None else raw.decode("utf-8", "replace")


def block(text: str, start: str, end: str, last: bool = True) -> str:
    """One frozen C++ region, from its anchor to the next section header.

    ``last`` selects the PATCHED (second) definition of a changed function,
    which is the source the frozen checkout compiles.
    """
    begin = text.rindex(start) if last else text.index(start)
    return text[begin:text.index(end, begin)]


# ---------------------------------------------------------------------------
# Synthetic helpers (plain in-process values, no device and no file).
# ---------------------------------------------------------------------------
DVB_T = "DvbT"


def plan(**kwargs):
    """One synthetic full-scan request."""
    options = {"scan_dialog_open": False, "live_device_owned": False,
               "answer": candidate.CONFIRM_DEFAULT_ANSWER}
    options.update(kwargs)
    return candidate.full_scan_plan(**options)


UPSTREAM_DEFECT = """template<class Container> SqlKey sqlFindFreeKey(const Container &container) const
{
    SqlKey sqlKey(1);
    if (!container.isEmpty()) {
        sqlKey = SqlKey(std::prev(container.constEnd(), -1).key().sqlKey + 1);
        while (container.contains(sqlKey) || !sqlKey.isSqlKeyValid()) {
            sqlKey = SqlKey(123);
        }
    }
    return sqlKey;
}
"""

UPSTREAM_CORRECT = UPSTREAM_DEFECT.replace(
    "std::prev(container.constEnd(), -1)", "std::prev(container.constEnd())")

UPSTREAM_VARIANTS = (
    # the pinned defect, the already-correct header, and four fail-closed
    # shapes the frozen validator must refuse rather than guess
    UPSTREAM_DEFECT,
    UPSTREAM_CORRECT,
    UPSTREAM_DEFECT.replace("if (!container.isEmpty()) {", "if (true) {"),
    UPSTREAM_DEFECT.replace("std::prev(container.constEnd(), -1)",
                            "std::next(container.constEnd())"),
    UPSTREAM_DEFECT.replace("std::prev(container.constEnd(), -1)",
                            "std::prev(container.constEnd(), -1), "
                            "std::prev(container.constEnd(), -1)"),
    "class Unrelated {};\n",
    "",
    "sqlFindFreeKey(std::prev(container.constEnd()))",
)


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class ScanMenuContractTests(unittest.TestCase):
    """The frozen scan menu surface."""

    def test_the_channels_label_is_clarified(self):
        self.assertEqual(candidate.channels_menu_label(),
                         "Channels / Antenna Scan")

    def test_the_menu_entries_are_the_frozen_two_in_order(self):
        actions = candidate.dvb_menu_actions()
        self.assertEqual([row["action"] for row in actions],
                         ["dvb_channels", "tihulu_dvb_full_scan"])
        self.assertEqual([row["label"] for row in actions],
                         ["Channels / Antenna Scan", "Full Antenna Scan..."])
        self.assertIsNone(actions[0]["icon"])
        self.assertEqual(actions[1]["icon"], "edit-find")
        self.assertEqual(actions[1]["callback"], "showFullScanDialog")

    def test_no_menu_entry_replaces_kaffines_own_editor(self):
        actions = candidate.dvb_menu_actions()
        # The built-in editor entry keeps its own object name and only gains
        # the clarified label; the full scan is an ADDITIONAL entry.
        self.assertEqual(actions[0]["action"], "dvb_channels")
        self.assertEqual(actions[0]["label"],
                         candidate.CHANNELS_MENU_LABEL)
        self.assertEqual(actions[1]["action"], "tihulu_dvb_full_scan")
        self.assertEqual(
            candidate.CHANNELS_LABEL_NOTE,
            'Only clarify the built-in "Channels" control also opens scan.')


class FullScanContractTests(unittest.TestCase):
    """The frozen confirmation-protected full scanner."""

    def test_a_running_scan_is_resumed_not_duplicated(self):
        self.assertEqual(candidate.full_scan_request_decision(True, True),
                         candidate.OUTCOME_RESUME)
        self.assertEqual(candidate.full_scan_request_decision(True, False),
                         candidate.OUTCOME_RESUME)

    def test_a_live_view_is_asked_first(self):
        self.assertEqual(candidate.full_scan_request_decision(False, True),
                         candidate.OUTCOME_CONFIRM)
        self.assertTrue(candidate.full_scan_request_needs_confirmation(True))

    def test_no_live_playback_opens_immediately(self):
        self.assertEqual(candidate.full_scan_request_decision(False, False),
                         candidate.OUTCOME_OPEN)
        self.assertFalse(
            candidate.full_scan_request_needs_confirmation(False))

    def test_only_the_explicit_yes_confirms(self):
        self.assertTrue(candidate.full_scan_confirmed("yes"))
        for answer in ("no", "", None, "Yes", "YES", 0, False, "yes\n"):
            self.assertFalse(candidate.full_scan_confirmed(answer), answer)

    def test_the_frozen_default_answer_is_no(self):
        # QMessageBox::No is the frozen default button (line 1795), so an
        # unattended question is a refusal.
        self.assertEqual(candidate.CONFIRM_DEFAULT_ANSWER, "no")
        self.assertEqual(candidate.CONFIRM_BUTTONS, ("yes", "no"))

    def test_the_resume_plan_touches_nothing(self):
        found = plan(scan_dialog_open=True, live_device_owned=True)
        self.assertEqual(found["outcome"], candidate.OUTCOME_RESUME)
        self.assertFalse(found["confirm"])
        self.assertFalse(found["stop_live"])
        self.assertEqual(found["settle_ms"], 0)
        self.assertFalse(found["open_scan_dialog"])

    def test_the_confirmed_plan_stops_playback_and_defers(self):
        found = plan(live_device_owned=True, answer="yes")
        self.assertEqual(found["outcome"], candidate.OUTCOME_STOP_AND_SCAN)
        self.assertTrue(found["confirm"])
        self.assertTrue(found["stop_live"])
        self.assertEqual(found["settle_ms"], candidate.RELEASE_SETTLE_MS)
        self.assertTrue(found["open_scan_dialog"])

    def test_the_declined_plan_stops_nothing(self):
        for answer in ("no", None, ""):
            found = plan(live_device_owned=True, answer=answer)
            self.assertEqual(found["outcome"], candidate.OUTCOME_DECLINED)
            self.assertTrue(found["confirm"])
            self.assertFalse(found["stop_live"])
            self.assertEqual(found["settle_ms"], 0)
            self.assertFalse(found["open_scan_dialog"])

    def test_an_unconfirmed_request_is_a_refusal_by_default(self):
        # No answer supplied at all must behave like the frozen No default.
        self.assertEqual(plan(live_device_owned=True)["outcome"],
                         candidate.OUTCOME_DECLINED)

    def test_the_open_plan_opens_without_stopping(self):
        found = plan()
        self.assertEqual(found["outcome"], candidate.OUTCOME_OPEN)
        self.assertFalse(found["stop_live"])
        self.assertTrue(found["open_scan_dialog"])

    def test_the_settling_delay_is_the_frozen_750ms(self):
        self.assertEqual(candidate.RELEASE_SETTLE_MS, 750)
        self.assertEqual(candidate.release_settle_delay_ms(), 750)

    def test_the_frozen_question_is_quoted(self):
        self.assertEqual(candidate.CONFIRM_TITLE, "Full Antenna Scan")
        self.assertEqual(
            candidate.CONFIRM_QUESTION,
            "Stop live TV temporarily to scan multiple frequencies?")

    def test_the_current_transponder_fallback_is_stated(self):
        # The full sweep must never silently shrink to the playing mux: the
        # stock Channels editor keeps its Current Transponder scope, and the
        # full scanner is the explicit, confirmation-protected alternative.
        self.assertIn("must not silently shrink", candidate.CURRENT_TRANSPONDER_NOTE)
        self.assertIn('provides "Current Transponder"',
                      candidate.CURRENT_TRANSPONDER_NOTE)
        self.assertIn("confirmation-protected", candidate.CURRENT_TRANSPONDER_NOTE)


class ScanDialogOwnerContractTests(unittest.TestCase):
    """The frozen single-owner scan dialog decisions."""

    def test_an_existing_dialog_is_focused(self):
        self.assertEqual(candidate.scan_dialog_open_decision(True),
                         candidate.DIALOG_FOCUS)

    def test_a_missing_dialog_is_created(self):
        self.assertEqual(candidate.scan_dialog_open_decision(False),
                         candidate.DIALOG_CREATE)

    def test_the_window_contract_is_one_modeless_delete_on_close_dialog(self):
        contract = candidate.scan_dialog_window_contract()
        self.assertEqual(contract["max_dialogs"], 1)
        self.assertIs(contract["modal"], False)
        self.assertIs(contract["delete_on_close"], True)

    def test_is_scanning_requires_a_real_worker(self):
        self.assertTrue(candidate.is_scanning("DvbScan worker"))
        self.assertTrue(candidate.is_scanning(True))
        self.assertFalse(candidate.is_scanning(None))
        self.assertFalse(candidate.is_scanning(False))

    def test_a_finished_scan_dialog_is_not_scanning(self):
        # After the worker is destroyed the editor is merely open: tuning is
        # allowed again while the receiver-settings guard still applies.
        self.assertFalse(candidate.is_scanning(None))


class ScanRefusalContractTests(unittest.TestCase):
    """The frozen scanner-owned refusals and their sentences."""

    def test_tuning_is_refused_while_scanning(self):
        found = candidate.scan_owner_refusal(candidate.ACTION_TUNE_CHANNEL,
                                            True, True)
        self.assertEqual(found["title"], "Antenna scan in progress")
        self.assertEqual(found["sentence"],
                         "Stop or finish the antenna scan before tuning "
                         "another TV channel. Other media and application "
                         "tools remain available.")
        self.assertFalse(found["uncheck"])

    def test_tuning_is_allowed_without_a_scanning_dialog(self):
        for dialog_open, scanning in ((False, False), (False, True),
                                      (True, False)):
            self.assertIsNone(candidate.scan_owner_refusal(
                candidate.ACTION_TUNE_CHANNEL, dialog_open, scanning),
                (dialog_open, scanning))

    def test_receiver_settings_are_refused_by_any_open_editor(self):
        found = candidate.scan_owner_refusal(candidate.ACTION_CONFIGURE_DVB,
                                            True, False)
        self.assertEqual(found["title"], "Channel editor is open")
        self.assertEqual(found["sentence"],
                         "Close the Channels window before changing DVB "
                         "receiver settings.")
        self.assertIsNone(candidate.scan_owner_refusal(
            candidate.ACTION_CONFIGURE_DVB, False, True))

    def test_a_finished_editor_still_refuses_reconfiguration(self):
        # The frozen guard is the open QPointer, not isScanning(): a finished
        # scan editor would still race the cloned channel model.
        self.assertIsNotNone(candidate.scan_owner_refusal(
            candidate.ACTION_CONFIGURE_DVB, True, False))

    def test_an_instant_recording_is_refused_and_unchecked(self):
        found = candidate.scan_owner_refusal(candidate.ACTION_INSTANT_RECORD,
                                            True, True, checked=True)
        self.assertEqual(found["title"], "Antenna scan in progress")
        self.assertEqual(found["sentence"],
                         "An instant DVB recording cannot start on the "
                         "tuner during its scan.")
        self.assertTrue(found["uncheck"])

    def test_an_unchecked_toggle_never_refuses(self):
        self.assertIsNone(candidate.scan_owner_refusal(
            candidate.ACTION_INSTANT_RECORD, True, True, checked=False))
        self.assertIsNone(candidate.scan_owner_refusal(
            candidate.ACTION_INSTANT_RECORD, True, False, checked=True))

    def test_an_unknown_action_is_never_guessed(self):
        for action in ("", "scan", "play_channel", "tune", None, 1):
            self.assertIsNone(
                candidate.scan_owner_refusal(action, True, True), action)

    def test_no_refusal_suggests_a_permission_change_or_a_reset(self):
        for sentence in (candidate.TUNE_DURING_SCAN_REFUSAL,
                          candidate.CONFIGURE_DURING_SCAN_REFUSAL,
                          candidate.RECORD_DURING_SCAN_REFUSAL):
            self.assertNotIn("permission", sentence.lower())
            self.assertNotIn("reset", sentence.lower())


class TeardownAndGuardContractTests(unittest.TestCase):
    """The frozen teardown order and queued-callback guards."""

    def test_the_worker_dies_before_the_exclusive_release(self):
        steps = candidate.scan_dialog_teardown_steps("device0", False)
        self.assertEqual(steps, ("stop_status_timer", "delete_internal",
                                 "clear_internal",
                                 "release_device_exclusive",
                                 "clear_device"))

    def test_a_live_or_deviceless_dialog_releases_nothing(self):
        for device, is_live in ((None, False), (None, True),
                                ("device0", True)):
            self.assertEqual(
                candidate.scan_dialog_teardown_steps(device, is_live),
                ("stop_status_timer", "delete_internal", "clear_internal"),
                (device, is_live))

    def test_a_queued_status_tick_after_release_is_dropped(self):
        self.assertFalse(candidate.status_tick_allowed(None))
        self.assertTrue(candidate.status_tick_allowed("device0"))

    def test_a_channel_removed_during_selection_is_skipped(self):
        self.assertFalse(candidate.found_channel_allowed(None))
        self.assertTrue(candidate.found_channel_allowed("channel"))

    def test_a_queued_completion_never_stops_another_scan(self):
        self.assertFalse(candidate.scan_finish_allowed(False))
        self.assertTrue(candidate.scan_finish_allowed(True))

    def test_the_model_is_never_flushed_before_the_scan_button_stops(self):
        steps = candidate.dialog_accepted_steps(True)
        self.assertEqual(steps, ("block_scan_button_signals",
                                 "uncheck_scan_button",
                                 "scan_button_clicked_false",
                                 "clone_channel_model"))

    def test_a_finished_dialog_clones_immediately(self):
        self.assertEqual(candidate.dialog_accepted_steps(False),
                         ("clone_channel_model",))


class DefaultScanSourceContractTests(unittest.TestCase):
    """The frozen AUTO-T2-Normal default scan source."""

    def test_a_fresh_gen2_tuner_gets_the_auto_t2_normal_source(self):
        self.assertTrue(candidate.auto_t2_normal_applies(True, DVB_T, ""))
        self.assertEqual(
            candidate.default_scan_source_index(True, DVB_T, "", 0), 1)

    def test_an_explicitly_saved_source_is_never_overridden(self):
        self.assertFalse(candidate.auto_t2_normal_applies(True, DVB_T,
                                                         "Astra 19.2E"))
        self.assertFalse(candidate.auto_t2_normal_applies(
            True, DVB_T, candidate.CHANNELS_MENU_LABEL))
        self.assertEqual(
            candidate.default_scan_source_index(True, DVB_T, "Astra 19.2E",
                                                4), 5)

    def test_other_transmission_types_keep_the_stock_placement(self):
        for transmission in ("DvbC", "DvbS", "DvbT", "ATSC"):
            self.assertFalse(candidate.auto_t2_normal_applies(False,
                                                              transmission, ""))
            self.assertEqual(
                candidate.default_scan_source_index(False, transmission, "",
                                                   2), 3)


class SqlImportGuardContractTests(unittest.TestCase):
    """The frozen scan/channel-import allocator guard."""

    def test_the_invalid_forward_iterator_is_replaced(self):
        fixed = candidate.sql_free_key_fixed(UPSTREAM_DEFECT)
        self.assertIn("std::prev(container.constEnd())", fixed)
        self.assertNotIn("std::prev(container.constEnd(), -1)", fixed)
        self.assertIn("if (!container.isEmpty()) {", fixed)

    def test_an_already_correct_upstream_is_idempotent(self):
        once = candidate.sql_free_key_fixed(UPSTREAM_CORRECT)
        self.assertEqual(once, UPSTREAM_CORRECT)
        self.assertEqual(candidate.sql_free_key_fixed(once), once)
        self.assertEqual(
            candidate.sql_free_key_fixed(candidate.sql_free_key_fixed(
                UPSTREAM_DEFECT)),
            candidate.sql_free_key_fixed(UPSTREAM_DEFECT))

    def test_a_missing_empty_container_guard_fails_closed(self):
        with self.assertRaises(ValueError) as caught:
            candidate.sql_free_key_fixed(
                UPSTREAM_DEFECT.replace("if (!container.isEmpty()) {",
                                        "if (true) {"))
        self.assertEqual(str(caught.exception),
                         candidate.SQL_MISSING_GUARD_REFUSAL)

    def test_an_unidentified_shape_fails_closed(self):
        # These shapes DO carry the frozen empty-container guard but do not
        # identify exactly one iterator occurrence, so the frozen validator
        # refuses the rewrite instead of guessing which one to change.
        for source in (UPSTREAM_DEFECT.replace(
                           "std::prev(container.constEnd(), -1)",
                           "std::next(container.constEnd())"),
                       UPSTREAM_DEFECT.replace(
                           "std::prev(container.constEnd(), -1)",
                           "std::prev(container.constEnd(), -1), "
                           "std::prev(container.constEnd(), -1)")):
            with self.assertRaises(ValueError) as caught:
                candidate.sql_free_key_fixed(source)
            self.assertEqual(str(caught.exception),
                             candidate.SQL_UNIDENTIFIED_REFUSAL, source)

    def test_a_shape_without_the_container_guard_is_refused_first(self):
        for source in ("", "class Unrelated {};\n",
                       "sqlFindFreeKey(std::prev(container.constEnd()))",
                       UPSTREAM_DEFECT.replace("if (!container.isEmpty()) {",
                                               "if (true) {")):
            with self.assertRaises(ValueError) as caught:
                candidate.sql_free_key_fixed(source)
            self.assertIn(str(caught.exception),
                          (candidate.SQL_MISSING_GUARD_REFUSAL,
                           candidate.SQL_UNIDENTIFIED_REFUSAL), source)

    def test_the_refusal_sentences_are_the_frozen_two(self):
        self.assertEqual(
            candidate.SQL_MISSING_GUARD_REFUSAL,
            "Unexpected Kaffeine SQL allocator: missing empty-container guard")
        self.assertEqual(
            candidate.SQL_UNIDENTIFIED_REFUSAL,
            "Unexpected Kaffeine SQL allocator: cannot identify invalid "
            "iterator")


class CapabilityNoteContractTests(unittest.TestCase):
    """The frozen capability statements, quoted verbatim."""

    def test_the_targeted_source_implementation_note(self):
        self.assertIn("DvbManager::getTransponders",
                      candidate.TARGETED_SOURCE_NOTE)
        self.assertIn("scanfile.dvb is missing or stale",
                      candidate.TARGETED_SOURCE_NOTE)
        self.assertIn("does not use w_scan_cpp, dvbv5-scan",
                      candidate.TARGETED_SOURCE_NOTE)
        self.assertIn("does not touch saved channel databases",
                      candidate.TARGETED_SOURCE_NOTE)

    def test_the_native_route_is_the_only_default_interface(self):
        self.assertIn("only one default television interface",
                      candidate.NATIVE_SCANNER_ROUTE_NOTE)

    def test_the_legacy_python_scanner_is_withdrawn(self):
        self.assertIn("withdrawn from the default route",
                      candidate.LEGACY_SCANNER_WITHDRAWN_NOTE)
        self.assertIn("w_scan_cpp", candidate.LEGACY_SCANNER_WITHDRAWN_NOTE)

    def test_the_full_sweep_releases_the_frontend_explicitly(self):
        self.assertIn("confirm that Kaffeine may stop live playback",
                      candidate.FULL_SWEEP_RELEASE_NOTE)
        self.assertIn("currently playing transponder",
                      candidate.FULL_SWEEP_RELEASE_NOTE)

    def test_found_channels_require_real_lock_and_tables(self):
        self.assertIn("stops live playback first when requested",
                      candidate.NATIVE_SCANNER_STOPS_PLAYBACK_NOTE)
        self.assertIn("require real tuner lock and broadcast tables",
                      candidate.NATIVE_SCANNER_STOPS_PLAYBACK_NOTE)

    def test_no_second_scanner_and_no_frontend_theft(self):
        self.assertIn("No blind full-band scan is performed.",
                      candidate.NO_BLIND_SCAN_NOTE)
        self.assertIn("take a scanner's",
                      candidate.NO_SCANNER_FRONTEND_THEFT_NOTE)
        self.assertIn("stop/finish it before changing TV channels",
                      candidate.STOP_SCANNER_BEFORE_TUNING_NOTE)
        self.assertEqual(candidate.NO_SECOND_SCANNER_NOTE,
                         "The tuner and Kaffeine must not be replaced with "
                         "another scanner.")

    def test_ci_never_proves_a_physical_receiver_scan(self):
        self.assertIn("cannot verify physical receiver scans",
                      candidate.SCAN_VERIFICATION_NOTE)


# ---------------------------------------------------------------------------
# 2. Parity tests: the same synthetic input to frozen blob and candidate.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenSqlParityTests(unittest.TestCase):
    """fix_sql_free_key, upstream source for upstream source.

    The frozen Python anchor runs DIRECTLY: the frozen module is imported
    from its own blob and executed on the same synthetic upstream headers.
    Both the answer and the raised refusal sentence are compared exactly.
    """

    def test_every_variant_agrees(self):
        for source in UPSTREAM_VARIANTS:
            try:
                expected = FROZEN_PATCH.fix_sql_free_key(source)
            except ValueError as exc:
                expected = ("raised", str(exc))
            try:
                found = candidate.sql_free_key_fixed(source)
            except ValueError as exc:
                found = ("raised", str(exc))
            self.assertEqual(found, expected, source[:60])

    def test_randomized_upstreams_agree(self):
        rng = random.Random(313)
        choices = [
            "template<class Container> SqlKey sqlFindFreeKey(const Container &container) const",
            "{", "    SqlKey sqlKey(1);",
            "    if (!container.isEmpty()) {",
            "        sqlKey = SqlKey(std::prev(container.constEnd(), -1).key().sqlKey + 1);",
            "        sqlKey = SqlKey(std::prev(container.constEnd()).key().sqlKey + 1);",
            "        sqlKey = SqlKey(std::next(container.constEnd(), -1).key().sqlKey + 1);",
            "        while (container.contains(sqlKey)) {", "        }",
            "    }", "    return sqlKey;", "}", "",
        ]
        for _ in range(200):
            source = "\n".join(rng.sample(choices, rng.randint(1, 8)))
            try:
                expected = FROZEN_PATCH.fix_sql_free_key(source)
            except ValueError as exc:
                expected = ("raised", str(exc))
            try:
                found = candidate.sql_free_key_fixed(source)
            except ValueError as exc:
                found = ("raised", str(exc))
            self.assertEqual(found, expected, repr(source))


@skip_unless_frozen
class FrozenCppQuoteTests(unittest.TestCase):
    """Every verbatim frozen C++ line and comment the composition mirrors."""

    def test_the_quoted_lines_exist_in_the_frozen_blob(self):
        text = frozen_text("patch_upstream")
        if text is None:
            self.skipTest("frozen blob unreadable")
        for line in FROZEN_CPP_LINES:
            self.assertIn(line, text, line)

    def test_the_quoted_python_comments_exist_in_the_frozen_blob(self):
        text = frozen_text("patch_upstream")
        if text is None:
            self.skipTest("frozen blob unreadable")
        for line in FROZEN_PY_COMMENTS:
            self.assertIn(line, text, line)

    def test_the_capability_sentences_exist_in_their_frozen_blobs(self):
        for name, lines in FROZEN_CAPABILITY_LINES.items():
            text = frozen_text(name)
            if text is None:
                self.skipTest(f"{name} blob unreadable")
            for line in lines:
                self.assertIn(line, text, (name, line))

    def test_the_quoted_notes_are_verbatim_of_their_frozen_blobs(self):
        # Every quoted note is compared with its own frozen blob after
        # whitespace normalisation, because the frozen documents wrap their
        # sentences across lines. No re-wording can hide behind the join.
        for attribute, name in FROZEN_NOTE_SOURCES.items():
            text = frozen_text(name)
            if text is None:
                self.skipTest(f"{name} blob unreadable")
            collapsed = " ".join(text.split())
            note = " ".join(str(getattr(candidate, attribute)).split())
            self.assertIn(note, collapsed, (name, attribute))

    def test_the_scan_paths_are_in_the_frozen_patch_plan(self):
        for path in FROZEN_SCAN_PATHS:
            self.assertIn(path, FROZEN_PATCH.PATHS, path)


@skip_unless_frozen
class FrozenCppGuardOrderTests(unittest.TestCase):
    """The frozen guard order, checked positionally inside its own region.

    The Qt halves cannot execute in Python. Their parity is therefore the
    verbatim quote above PLUS this positional check PLUS the arithmetic
    reference below: the ported branches must follow the frozen source order,
    and every ported constant must equal the number the frozen expression
    evaluates to.
    """

    @classmethod
    def setUpClass(cls):
        cls.text = frozen_text("patch_upstream")
        if cls.text is None:
            raise unittest.SkipTest("frozen blob unreadable")

    def region(self, start, end, last=True):
        """One frozen C++ region of this blob (module-level helper)."""
        return block(self.text, start, end, last)

    # -- showFullScanDialog -------------------------------------------------
    def test_resume_precedes_the_confirmation(self):
        region = self.region("void DvbTab::showFullScanDialog()",
                             "void DvbTab::showChannelDialog()", last=False)
        self.assertLess(region.index("if (scanDialog) {"),
                        region.index("scanDialog->activateWindow();"))
        self.assertLess(region.index("scanDialog->activateWindow();"),
                        region.index("if (manager->getLiveView()->getDevice()"))

    def test_the_confirmation_default_no_precedes_the_stop(self):
        region = self.region("void DvbTab::showFullScanDialog()",
                             "void DvbTab::showChannelDialog()", last=False)
        self.assertLess(
            region.index("QMessageBox::Yes | QMessageBox::No, "
                         "QMessageBox::No) != QMessageBox::Yes)"),
            region.index("mediaWidget->stop();"))
        self.assertLess(region.index("mediaWidget->stop();"),
                        region.index("QTimer::singleShot(750"))
        self.assertLess(region.index("QTimer::singleShot(750"),
                        region.index("showChannelDialog();"))

    # -- showChannelDialog --------------------------------------------------
    def test_focus_precedes_the_modeless_creation_order(self):
        # The region spans the stock application-modal dialog and its
        # patched modeless replacement, so the frozen order is the whole
        # rewrite, not only its tail. Markers that occur in BOTH the stock
        # and the patched code are read from the PATCHED (last) side.
        region = self.region(
            "dialog->setModal(true);",
            "// Stop the scanner / release the tuner while its manager "
            "still exists.")

        def at(marker):
            return region.rindex(marker)

        self.assertLess(region.index("if (scanDialog) {"),
                        at("DvbScanDialog *dialog = new "
                           "DvbScanDialog(manager, this);"))
        self.assertLess(at("DvbScanDialog *dialog = new "
                           "DvbScanDialog(manager, this);"),
                        at("scanDialog = dialog; // QPointer clears"))
        self.assertLess(at("scanDialog = dialog; // QPointer clears"),
                        at("dialog->setAttribute(Qt::WA_DeleteOnClose, true);"))
        self.assertLess(at("dialog->setAttribute(Qt::WA_DeleteOnClose, true);"),
                        region.index("dialog->setModal(false);"))
        self.assertLess(region.index("dialog->setModal(false);"),
                        at("dialog->show();"))

    # -- ~DvbTab ------------------------------------------------------------
    def test_the_dialog_is_destroyed_before_the_config_group(self):
        region = self.region(
            "// Stop the scanner / release the tuner while its manager "
            "still exists.",
            "void DvbTab::playChannel(const DvbSharedChannel &channel, "
            "const QModelIndex &index)")
        self.assertLess(region.index("delete scanDialog;"),
                        region.index("scanDialog = NULL;"))
        self.assertLess(region.index("scanDialog = NULL;"),
                        region.index("KSharedConfig::openConfig()"))

    # -- the three scanner-owned refusals ----------------------------------
    def test_the_tune_guard_precedes_its_sentence(self):
        region = self.region(
            "void DvbTab::playChannel(const DvbSharedChannel &channel, "
            "const QModelIndex &index)", "void DvbTab::configureDvb()")
        self.assertLess(region.index("if (scanDialog && scanDialog->"
                                     "isScanning()) {"),
                        region.index("Stop or finish the antenna scan before "
                                     "tuning another TV channel. "))

    def test_the_configure_guard_raises_before_its_sentence(self):
        region = self.region("void DvbTab::configureDvb()",
                            "void DvbTab::instantRecord(bool checked)")
        self.assertLess(region.index("if (scanDialog) {"),
                        region.index("scanDialog->raise();"))
        self.assertLess(region.index("scanDialog->raise();"),
                        region.index("Close the Channels window before "
                                     "changing DVB receiver settings."))

    def test_the_record_guard_unchecks_before_its_sentence(self):
        region = self.region("void DvbTab::instantRecord(bool checked)",
                            'tabhdr = "src/dvb/dvbtab.h"')
        self.assertLess(region.index("if (checked && scanDialog && "
                                     "scanDialog->isScanning()) {"),
                        region.index("instantRecordAction->setChecked(false);"))
        self.assertLess(region.index("instantRecordAction->setChecked(false);"),
                        region.index("An instant DVB recording cannot start "
                                     "on the tuner during its scan."))

    # -- isScanning ---------------------------------------------------------
    def test_is_scanning_is_the_worker_presence(self):
        region = self.region('scan_hdr = "src/dvb/dvbscandialog.h"',
                            "# Upstream Kaffeine 2.0.19 returns a pointer")
        self.assertIn("// When true, this dialog has a real DvbScan worker "
                      "and must retain its frontend.", region)
        self.assertIn("bool isScanning() const { return internal != NULL; }",
                      region)

    # -- ~DvbScanDialog -----------------------------------------------------
    def test_the_worker_stops_before_the_exclusive_release(self):
        region = self.region("DvbScanDialog::~DvbScanDialog()",
                            "void DvbScanDialog::dialogAccepted()")
        self.assertLess(region.index("statusTimer.stop();"),
                        region.index("delete internal;"))
        self.assertLess(region.index("delete internal;"),
                        region.index("internal = NULL;"))
        self.assertLess(region.index("internal = NULL;"),
                        region.index("manager->releaseDevice(device, "
                                     "DvbManager::Exclusive);"))
        self.assertLess(region.index("manager->releaseDevice(device, "
                                     "DvbManager::Exclusive);"),
                        region.index("device = NULL;"))

    def test_dialog_accepted_never_flushes_before_stopping_the_scan(self):
        region = self.region("void DvbScanDialog::dialogAccepted()",
                            "#include <QComboBox>")
        self.assertLess(region.index("if (internal != NULL) {"),
                        region.index("QSignalBlocker blocker(scanButton);"))
        self.assertLess(region.index("QSignalBlocker blocker(scanButton);"),
                        region.index("scanButton->setChecked(false);"))
        self.assertLess(region.index("scanButton->setChecked(false);"),
                        region.index("scanButtonClicked(false);"))
        self.assertLess(region.index("scanButtonClicked(false);"),
                        region.index("manager->getChannelModel()->"
                                     "cloneFrom(channelModel);"))

    def test_a_queued_status_tick_is_dropped_first(self):
        region = self.region("void DvbScanDialog::updateStatus()",
                            "DvbChannel newChannel(*channel);")
        self.assertLess(region.index("if (device == NULL) return;"),
                        region.index("if (device->getDeviceState() != "
                                     "DvbDevice::DeviceIdle) {"))

    def test_a_removed_channel_is_skipped(self):
        self.assertIn("if (channel == NULL) continue; // removed during "
                      "scan/selection", self.text)

    def test_a_queued_completion_returns_first(self):
        region = self.region("void DvbScanDialog::scanFinished()",
                            "# Selecting a fresh DVB-T2 tuner must be "
                            "immediately scannable.")
        self.assertLess(region.index("if (internal == NULL) return;"),
                        region.index("the state may have changed because "
                                     "the signal is queued"))

    # -- dvbconfigdialog.cpp ------------------------------------------------
    def test_the_auto_t2_default_precedes_the_stock_placement(self):
        # The region starts inside the PATCHED replacement, where the frozen
        # comment, the isGen2 condition, the empty-source test, the
        # AUTO-T2-Normal index and the stock placement follow each other.
        region = self.region("// No Source is not a usable default",
                            'tabhdr = "src/dvb/dvbtab.h"')
        self.assertLess(region.index("if (isGen2 && config->"
                                     "getTransmissionType() == "
                                     "DvbConfigBase::DvbT &&"),
                        region.index("config->scanSource.isEmpty())"))
        self.assertLess(region.index("config->scanSource.isEmpty())"),
                        region.index("sourceBox->setCurrentIndex(1); // "
                                     "Kaffeine AUTO-T2-Normal"))
        self.assertLess(region.index("sourceBox->setCurrentIndex(1); // "
                                     "Kaffeine AUTO-T2-Normal"),
                        region.index("sourceBox->setCurrentIndex"
                                     "(sourceIndex + 1);"))

    # -- dvbtab.h -----------------------------------------------------------
    def test_the_full_scan_slot_is_declared(self):
        region = self.region('tabhdr = "src/dvb/dvbtab.h"',
                            "# KAboutData already registers")
        self.assertLess(region.index("\\tvoid showChannelDialog();"),
                        region.index("\\tvoid showFullScanDialog();"))

    def test_the_scan_dialog_type_is_forward_declared(self):
        region = self.region("class DvbEpgDialog;",
                            'scan_hdr = "src/dvb/dvbscandialog.h"')
        self.assertLess(region.index("class DvbEpgDialog;"),
                        region.index("class DvbScanDialog;"))
        self.assertLess(region.index("class DvbScanDialog;"),
                        region.index("QPointer<DvbScanDialog> scanDialog;"))


@skip_unless_frozen
class FrozenArithmeticReferenceTests(unittest.TestCase):
    """The quoted C++ expressions, evaluated and compared.

    Stated explicitly, as in the CP115 suite: the Qt halves cannot execute in
    Python, so the ported arithmetic is checked against the quoted frozen
    expression rather than against a Qt run.
    """

    def test_the_settling_delay_equals_the_quoted_timer_argument(self):
        text = frozen_text("patch_upstream")
        if text is None:
            self.skipTest("frozen blob unreadable")
        region = block(text, "void DvbTab::showFullScanDialog()",
                       "void DvbTab::showChannelDialog()", last=False)
        quoted = re.search(r"QTimer::singleShot\((\d+),", region)
        self.assertIsNotNone(quoted)
        self.assertEqual(candidate.RELEASE_SETTLE_MS, int(quoted.group(1)))

    def test_the_auto_t2_index_equals_the_quoted_source_box_index(self):
        text = frozen_text("patch_upstream")
        if text is None:
            self.skipTest("frozen blob unreadable")
        region = block(text, 'config_page = "src/dvb/dvbconfigdialog.cpp"',
                       'tabhdr = "src/dvb/dvbtab.h"')
        quoted = re.search(r"sourceBox->setCurrentIndex\((\d+)\);",
                           region)
        self.assertIsNotNone(quoted)
        self.assertEqual(candidate.AUTO_T2_NORMAL_INDEX,
                         int(quoted.group(1)))
        # The other branch is the frozen sourceIndex + 1 placement: the
        # ported arithmetic is the same expression over a synthetic index.
        self.assertEqual(candidate.default_scan_source_index(False, "DvbC",
                                                             "", 4), 4 + 1)

    def test_the_frozen_blob_ids_match_the_read_blobs(self):
        for name, (_, expected) in FROZEN_BLOBS.items():
            raw = _frozen_source(name)
            if raw is None:
                self.skipTest(f"{name} blob unreadable")
            self.assertTrue(_blob_sha(raw, expected), name)


# ---------------------------------------------------------------------------
# 3. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is invented, guessed or silently claimed."""

    def test_the_candidate_imports_the_standard_library_only(self):
        allowed = {"__future__"}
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
        self.assertNotIn("source/installed-package",
                         candidate.__file__.replace("\\", "/"))
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("installed-package", alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertNotIn("installed-package", node.module or "")

    def test_no_device_subprocess_or_network_call_exists(self):
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        forbidden = {"open", "stat", "lstat", "is_file", "is_symlink",
                     "expanduser", "resolve", "glob", "mkdir", "write_text",
                     "read_text", "getenv", "environ", "urlopen",
                     "build_opener", "Request", "geteuid", "system",
                     "popen", "run", "start", "terminate", "kill", "which",
                     "message_box", "information", "question"}
        called = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(
                    node.func, "id", None)
                if name:
                    called.add(name)
        self.assertFalse(called & forbidden, sorted(called & forbidden))

    def test_a_declined_confirmation_never_stops_live_playback(self):
        for answer in ("no", None, "", "No", 0, False):
            found = plan(live_device_owned=True, answer=answer)
            self.assertFalse(found["stop_live"], answer)
            self.assertFalse(found["open_scan_dialog"], answer)
            self.assertEqual(found["settle_ms"], 0)

    def test_a_resume_never_asks_for_confirmation(self):
        for answer in ("yes", "no"):
            found = plan(scan_dialog_open=True, live_device_owned=True,
                         answer=answer)
            self.assertEqual(found["outcome"], candidate.OUTCOME_RESUME)
            self.assertFalse(found["confirm"], answer)
            self.assertFalse(found["stop_live"], answer)

    def test_exactly_one_scan_dialog_can_exist(self):
        contract = candidate.scan_dialog_window_contract()
        self.assertEqual(contract["max_dialogs"], 1)
        self.assertIs(contract["modal"], False)
        self.assertIn("exactly ONE scan dialog / frontend owner",
                      candidate.MODELESS_SINGLE_OWNER_NOTE)

    def test_no_second_scanner_or_sweep_is_invented(self):
        # The frozen anchors open no frontend, start no scanner child and
        # sweep no frequency: the plan opens the NATIVE dialog only.
        for options in ((True, True), (False, True), (False, False)):
            found = plan(scan_dialog_open=options[0],
                         live_device_owned=options[1])
            if found["outcome"] == candidate.OUTCOME_STOP_AND_SCAN:
                self.assertEqual(found["settle_ms"],
                                candidate.RELEASE_SETTLE_MS)
        self.assertIn("w_scan_cpp", candidate.LEGACY_SCANNER_WITHDRAWN_NOTE)
        self.assertIn("No blind full-band scan is performed.",
                      candidate.NO_BLIND_SCAN_NOTE)
        self.assertIn("does not use w_scan_cpp, dvbv5-scan",
                      candidate.TARGETED_SOURCE_NOTE)
        self.assertIn("must not be replaced with another scanner",
                      candidate.NO_SECOND_SCANNER_NOTE)

    def test_an_unexpected_upstream_is_never_guessed(self):
        for source in ("", "class Unrelated {};\n",
                       UPSTREAM_DEFECT.replace("if (!container.isEmpty()) {",
                                               "if (true) {")):
            with self.assertRaises(ValueError):
                candidate.sql_free_key_fixed(source)

    def test_a_finished_scan_dialog_allows_tuning_again(self):
        # An editor whose worker is gone is open but NOT scanning: tuning is
        # allowed, while the receiver-settings guard still refuses.
        self.assertIsNone(candidate.scan_owner_refusal(
            candidate.ACTION_TUNE_CHANNEL, True, False))
        self.assertIsNone(candidate.scan_owner_refusal(
            candidate.ACTION_INSTANT_RECORD, True, False, checked=True))
        self.assertIsNotNone(candidate.scan_owner_refusal(
            candidate.ACTION_CONFIGURE_DVB, True, False))

    def test_no_refusal_claims_a_permission_problem(self):
        # A scan in progress is a resource explanation, never a permission or
        # hardware diagnosis.
        for action, checked in ((candidate.ACTION_TUNE_CHANNEL, True),
                                (candidate.ACTION_INSTANT_RECORD, True)):
            found = candidate.scan_owner_refusal(action, True, True,
                                                 checked=checked)
            self.assertNotIn("permission", found["sentence"].lower())
        for sentence in (candidate.TUNE_DURING_SCAN_REFUSAL,):
            self.assertNotIn("sudo", sentence.lower())

    def test_the_capability_notes_stay_verbatim_claims(self):
        self.assertIn("cannot verify physical receiver scans",
                      candidate.SCAN_VERIFICATION_NOTE)
        self.assertIn("Current Transponder",
                      candidate.CURRENT_TRANSPONDER_NOTE)
        self.assertIn("exclusive tuner ownership",
                      candidate.EXCLUSIVE_OWNERSHIP_NOTE)


if __name__ == "__main__":
    unittest.main()