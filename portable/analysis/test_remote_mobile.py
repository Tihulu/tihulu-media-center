#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``remote.mobile`` candidate surface.

Synthetic input ONLY: no socket, no ``/dev/dvb``, no ``$XDG_RUNTIME_DIR``
read, no ``$HOME`` write, no subprocess, no DBus, no HTTP server, no HLS
pipeline and no network is read, started or required: a datagram is plain
bytes, a caption is a plain mapping and a refusal is a plain sentence.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the service-change decision, the 8-second
   liveness and streaming decisions, the 12-second expiry decision, the
   snapshot answers, the caption-publishing decisions (caps, filtering,
   history rules, buffer verification) and the remote-command gates.
2. **Parity tests** — the frozen baseline blob ``7821769...`` is a PYTHON
   module, and it is imported read-only (bounded ``git cat-file``) from
   test-owned temp files together with its frozen companions
   (``kaffeine_next/mpegts.py`` plus ``tv_center/lan.py``,
   ``tv_center/streaming.py`` and ``tv_center/remote_controls.py``): the
   frozen ``KaffeineMobile`` is INSTANTIATED and driven with synthetic
   captions, options and commands, and every answer and raised sentence is
   compared exactly with the candidate; the frozen ``receive`` is driven
   through a synthetic PAT datagram with a stub streamer, comparing the
   service-change decision; and the frozen sentences are asserted verbatim
   present in the sha1-verified blob. The HTTP/LAN/HLS halves of the frozen
   module are never started.
3. **Honesty tests** — nothing is invented: no second frontend is spawned,
   no channel is tuned from the phone, ``pi5_hardware_verified`` stays
   false, a stale native state is never reported as a verified buffer, the
   imports are standard-library only and there is no runtime dependency on
   the protected snapshot.

Boundaries: the CP121 remote-hub row is a separate row and is not
duplicated here; the tune/scan and recording rows are untouched.
"""
from __future__ import annotations

import ast
import atexit
import importlib
import importlib.util
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_remote_mobile.py, so the worktree root
# is exactly one directory above this one. It is VERIFIED against git
# below: the frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import remote_mobile as candidate  # noqa: E402
import tv_timeshift  # noqa: F401  the frozen-shaped CaptionConfig port

REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
MOBILE_PATH = candidate.FROZEN_MOBILE_PATH
MOBILE_BLOB = candidate.FROZEN_MOBILE_BLOB
KAFFEINE_FILES = {
    "mobile": MOBILE_PATH,
    "mpegts": candidate.FROZEN_MPEGTS_PATH,
}
TVCENTER_FILES = {
    "lan": "source/installed-package/tv_center/lan.py",
    "streaming": "source/installed-package/tv_center/streaming.py",
    "remote_controls": "source/installed-package/tv_center/remote_controls.py",
}
BLOB_LIMIT = 4_000_000


def _git_bytes(path, ref=REF):
    """Read one frozen blob read-only, bounded, from THIS worktree."""
    top = subprocess.run(["git", "-C", str(WORKTREE), "rev-parse",
                          "--show-toplevel"],
                         capture_output=True, timeout=60, check=True)
    if top.stdout.decode().strip() != str(WORKTREE):
        raise AssertionError("test must run inside the verified worktree")
    out = subprocess.run(["git", "-C", str(WORKTREE), "cat-file", "blob",
                          "{}:{}".format(ref, path)],
                         capture_output=True, timeout=60)
    if out.returncode:
        raise AssertionError("frozen blob missing: {}:{}".format(ref, path))
    if len(out.stdout) > BLOB_LIMIT:
        raise AssertionError("frozen blob unexpectedly large")
    return out.stdout


def _git_text(path, ref=REF):
    return _git_bytes(path, ref).decode("utf-8", "replace")


def _norm(text):
    """Collapse whitespace so wrapped prose still matches verbatim."""
    return re.sub(r"\s+", " ", text).strip()


def _tree_blob_id(path, ref=REF):
    out = subprocess.run(["git", "-C", str(WORKTREE), "rev-parse",
                          "{}:{}".format(ref, path)],
                         capture_output=True, timeout=60)
    if out.returncode:
        raise AssertionError("no such path in the frozen tree: " + path)
    return out.stdout.decode().strip()


_FROZEN = {}


def _frozen_mobile():
    """Import the frozen mobile module with its companions.

    The frozen module imports ``.mpegts`` and the ``tv_center`` companions
    at module level; they are materialised in the same test-owned temp
    root, and an already-registered package from another test file is
    extended instead of being replaced. No server code runs at import.
    """
    if "mobile" in _FROZEN:
        return _FROZEN["mobile"]
    root = Path(tempfile.mkdtemp(prefix="remote-mobile-frozen-"))
    atexit.register(shutil.rmtree, str(root), ignore_errors=True)
    kaf = root / "kaffeine_next"
    tvc = root / "tv_center"
    kaf.mkdir(parents=True)
    tvc.mkdir(parents=True)
    (kaf / "__init__.py").write_text("")
    (tvc / "__init__.py").write_text("")
    for name, path in KAFFEINE_FILES.items():
        (kaf / "{}.py".format(name)).write_bytes(_git_bytes(path))
    for name, path in TVCENTER_FILES.items():
        (tvc / "{}.py".format(name)).write_bytes(_git_bytes(path))
    for package, directory in (("kaffeine_next", kaf), ("tv_center", tvc)):
        existing = sys.modules.get(package)
        if existing is not None and hasattr(existing, "__path__"):
            if str(directory) not in list(existing.__path__):
                existing.__path__.append(str(directory))
        elif existing is None:
            spec = importlib.util.spec_from_file_location(
                package, directory / "__init__.py")
            module = importlib.util.module_from_spec(spec)
            module.__path__ = [str(directory)]
            sys.modules[package] = module
    module = importlib.import_module("kaffeine_next.mobile")
    mpegts = importlib.import_module("kaffeine_next.mpegts")
    _FROZEN["mobile"] = module
    _FROZEN["mpegts"] = mpegts
    return module


def _pat_datagram(service_id, ts_id=7):
    """One synthetic TS packet carrying a one-program PAT."""
    body = struct.pack(">HBBB", 1, 0xc1, 0, 0)
    body += struct.pack(">HH", service_id, 0x0100)

    def crc(data):
        value = 0xffffffff
        for byte in data:
            value ^= byte << 24
            for _ in range(8):
                value = ((value << 1) ^
                         (0x04c11db7 if value & 0x80000000 else 0)
                         ) & 0xffffffff
        return value

    head = bytearray(3) + body
    head[0] = 0x00
    length = len(body) + 4
    head[1] = 0xc0 | ((length >> 8) & 0x0f)
    head[2] = length & 0xff
    section = bytes(head) + crc(bytes(head)).to_bytes(4, "big")
    packet = bytearray(188)
    packet[0] = 0x47
    packet[1] = 0x40
    packet[2] = 0x00
    packet[3] = 0x10
    packet[4] = 0
    packet[5:5 + len(section)] = section
    return bytes(packet)


class _StubStreamer:
    """The frozen HLS streamer seam, driven in memory."""

    def __init__(self):
        self.offered = []
        self.stopped = 0

    def offer(self, datagram):
        self.offered.append(datagram)

    def stop(self):
        self.stopped += 1

    def get_dir(self):
        return "/tmp/fake-hls"


class BlobAnchorTests(unittest.TestCase):
    """The frozen blob, and the cited blob id, are this worktree's."""

    def test_mobile_blob_matches_the_cited_id(self):
        self.assertEqual(_tree_blob_id(MOBILE_PATH), MOBILE_BLOB)

    def test_scope_sentences_are_verbatim(self):
        text = _norm(_git_text(MOBILE_PATH))
        self.assertIn(_norm(candidate.NO_SECOND_FRONTEND_NOTE), text)
        self.assertIn(_norm(candidate.TRUSTED_LAN_NOTE), text)


class LivenessContractTests(unittest.TestCase):
    """The ported liveness, streaming and expiry decisions."""

    def test_service_change(self):
        changed = candidate.service_change_decision(100, 200)
        self.assertTrue(changed["stop_stream"])
        self.assertTrue(changed["switch_service"])
        self.assertEqual(changed["notify"],
                         candidate.CHANNEL_SWITCH_NOTE)
        same = candidate.service_change_decision(100, 100)
        self.assertFalse(same["stop_stream"])
        self.assertIsNone(same["notify"])
        unknown = candidate.service_change_decision(None, None)
        self.assertFalse(unknown["stop_stream"])

    def test_liveness_window(self):
        self.assertTrue(candidate.is_live(100, 0))
        self.assertTrue(candidate.is_live(100, 7.999))
        self.assertFalse(candidate.is_live(100, 8))
        self.assertFalse(candidate.is_live(None, 1))
        # A never-seen packet is not live, like the frozen answer.
        self.assertFalse(candidate.is_live(100, None))

    def test_streaming_decision(self):
        self.assertTrue(candidate.is_streaming(100, 1, True, True))
        self.assertFalse(candidate.is_streaming(100, 1, True, False))
        self.assertFalse(candidate.is_streaming(100, 1, False, True))
        self.assertFalse(candidate.is_streaming(None, 1, True, True))
        self.assertFalse(candidate.is_streaming(100, 9, True, True))

    def test_expiry_window(self):
        self.assertTrue(candidate.should_expire(100, 12))
        self.assertTrue(candidate.should_expire(100, 30))
        self.assertFalse(candidate.should_expire(100, 11.999))
        self.assertFalse(candidate.should_expire(None, 30))

    def test_mobile_sources(self):
        dvb = candidate.mobile_source("dvb", True, True)
        self.assertEqual(dvb["available"], True)
        self.assertEqual(dvb["streamable"], True)
        self.assertEqual(dvb["reason"], "")
        offline = candidate.mobile_source("dvb", False, False)
        self.assertEqual(offline["reason"], candidate.DVB_SOURCE_REASON)
        captions = candidate.mobile_source("captions", False, False)
        self.assertTrue(captions["available"])
        self.assertTrue(captions["streamable"])

    def test_snapshot_answer(self):
        options = {"mode": "teletext", "source": "de",
                   "targets": ("tr",), "page": 150,
                   "playback_delay_ms": 6000, "offset_ms": 250,
                   "on_video": True}
        live = candidate.snapshot_answer(
            service_id=100, seconds_since_packet=1, streaming=True,
            options=options, caption={"original": "hallo"},
            caption_timing={"x": 1}, caption_events=[{"sequence": 1}],
            mode="both")
        self.assertEqual(live["source"], "live_native_dvb")
        self.assertEqual(live["channel"], "Kaffeine DVB service 100")
        self.assertTrue(live["mobile_video"])
        self.assertEqual(live["playback_target"], "both")
        self.assertEqual(live["desktop_caption_settings"]["mode"],
                         "teletext")
        self.assertEqual(live["desktop_caption_settings"]
                         ["requested_buffer_ms"], 6000)
        self.assertEqual(live["desktop_caption_settings"]["offset_ms"], 250)
        self.assertEqual(live["supported_languages"], ["de", "en", "tr"])
        self.assertEqual(live["web_video"],
                         candidate.WEB_VIDEO_ANSWER)
        self.assertIs(live["pi5_hardware_verified"], False)
        self.assertEqual(live["stream_disclaimer"],
                         candidate.STREAM_DISCLAIMER)
        self.assertEqual(live["mobile_sources"][0]["available"], True)
        self.assertEqual(live["mobile_sources"][0]["streamable"], True)
        offline = candidate.snapshot_answer()
        self.assertEqual(offline["source"], "offline")
        self.assertIsNone(offline["channel"])
        self.assertFalse(offline["mobile_video"])
        self.assertEqual(offline["desktop_caption_settings"]["mode"],
                         candidate.DEFAULT_MODE)
        self.assertEqual(offline["desktop_caption_settings"]["page"],
                         candidate.DEFAULT_PAGE)


class CaptionContractTests(unittest.TestCase):
    """The ported caption-publishing decisions."""

    def test_non_mapping_is_refused(self):
        with self.assertRaises(ValueError) as ctx:
            candidate.caption_event(["not", "a", "mapping"], 1)
        self.assertEqual(str(ctx.exception),
                         "Caption event must be a decoded mapping")

    def test_caps_and_filtering(self):
        event = candidate.caption_event({
            "original": "x" * 2000,
            "translations": {"de": "y" * 2000, "en": "   ", "tr": 5,
                             "fr": "bonjour", "es": "hola", "it": "ciao",
                             "pt": "ola"},
            "source": "s" * 80,
            "source_language": "l" * 40,
        }, 3)
        self.assertEqual(len(event["original"]),
                         candidate.ORIGINAL_MAX_CHARS)
        # The frozen slice takes the first six entries BEFORE filtering,
        # so the non-string and the empty entry consume slots: de, fr, es
        # and it survive, exactly like the frozen dict comprehension.
        self.assertEqual(list(event["translations"]),
                         ["de", "fr", "es", "it"])
        for key, value in event["translations"].items():
            self.assertLessEqual(len(key),
                                 candidate.TRANSLATION_KEY_MAX_CHARS)
            self.assertLessEqual(len(value),
                                 candidate.TRANSLATION_VALUE_MAX_CHARS)
            self.assertTrue(value.strip())
        self.assertNotIn("en", event["translations"])
        self.assertNotIn("tr", event["translations"])
        self.assertEqual(event["sequence"], 3)
        self.assertLessEqual(len(event["source"]),
                             candidate.SOURCE_MAX_CHARS)
        self.assertEqual(event["source_language"][:4], "llll")

    def test_translated_join(self):
        event = candidate.caption_event(
            {"original": "hallo", "translations": {"de": "hallo"}}, 1)
        self.assertEqual(event["translated"], "[DE] hallo")

    def test_defaults(self):
        event = candidate.caption_event({}, 5)
        self.assertEqual(event["original"], "")
        self.assertEqual(event["source"], "none")
        self.assertEqual(event["source_language"],
                         candidate.UNDETERMINED_LANGUAGE)

    def test_history_reset_sources(self):
        self.assertTrue(candidate.history_resets("stopped"))
        self.assertTrue(candidate.history_resets("channel_changed"))
        self.assertFalse(candidate.history_resets("live_radio_asr"))

    def test_buffer_verification(self):
        self.assertEqual(
            candidate.host_buffer_verified(
                {"requested_ms": 6000, "primed": True, "effective_ms": 3500},
                6000), 3500)
        self.assertIsNone(candidate.host_buffer_verified(
            {"requested_ms": 3000, "primed": True, "effective_ms": 3500},
            6000))
        self.assertIsNone(candidate.host_buffer_verified(
            {"requested_ms": 6000, "primed": False, "effective_ms": 3500},
            6000))
        self.assertIsNone(candidate.host_buffer_verified(None, 6000))
        self.assertIsNone(candidate.host_buffer_verified("x", 6000))

    def test_history_window_and_bound(self):
        now = 1_000_000
        self.assertTrue(candidate.history_keeps(
            {"received_epoch_ms": now - 89_999}, now))
        self.assertFalse(candidate.history_keeps(
            {"received_epoch_ms": now - 90_001}, now))
        self.assertEqual(
            len(candidate.caption_history_bounded(
                [{"sequence": i} for i in range(40)])),
            candidate.HISTORY_LIMIT)
        self.assertEqual(candidate.caption_history_bounded(
            [{"sequence": i} for i in range(3)]), [{"sequence": 0},
                                                   {"sequence": 1},
                                                   {"sequence": 2}])


class CommandGateTests(unittest.TestCase):
    """The ported remote-command gates."""

    def test_entry_gate(self):
        self.assertEqual(candidate.remote_command_gate("sources", {}),
                         "sources")
        for action, params in ((None, {}), (5, {}), ("sources", None),
                               ("sources", []), ("sources", "x")):
            with self.assertRaises(ValueError) as ctx:
                candidate.remote_command_gate(action, params)
            self.assertEqual(str(ctx.exception),
                             candidate.INVALID_COMMAND_REFUSAL)

    def test_target_gate(self):
        for mode in ("phone", "host", "both"):
            self.assertEqual(candidate.player_target_gate(mode), mode)
        for mode in ("", "all", None, 5):
            with self.assertRaises(ValueError) as ctx:
                candidate.player_target_gate(mode)
            self.assertEqual(str(ctx.exception), candidate.TARGET_REFUSAL)

    def test_video_gate(self):
        self.assertTrue(candidate.video_enabled_gate(True))
        self.assertFalse(candidate.video_enabled_gate(False))
        for bad in (None, "true", 1, 0):
            with self.assertRaises(ValueError) as ctx:
                candidate.video_enabled_gate(bad)
            self.assertEqual(str(ctx.exception),
                             candidate.VIDEO_BOOLEAN_REFUSAL)

    def test_desktop_caption_gates(self):
        gui = lambda action, params: None  # never called by the gates
        answer = candidate.desktop_caption_gate(
            "set_desktop_caption_mode", {"mode": "asr"}, gui)
        self.assertEqual(answer, {"queued": True,
                                  "action": "set_desktop_caption_mode",
                                  "note": candidate.GUI_QUEUE_NOTE})
        with self.assertRaises(ValueError) as ctx:
            candidate.desktop_caption_gate(
                "set_desktop_caption_mode", {"mode": "nope"}, gui)
        self.assertEqual(str(ctx.exception),
                         candidate.INVALID_DESKTOP_MODE_REFUSAL)
        for action, params, sentence in (
                ("set_desktop_caption_offset", {"offset_ms": 10001},
                 candidate.OFFSET_REFUSAL),
                ("set_desktop_caption_offset", {"offset_ms": "5"},
                 candidate.OFFSET_REFUSAL),
                ("set_desktop_tv_buffer", {"buffer_ms": 20001},
                 candidate.BUFFER_REFUSAL),
                ("set_desktop_tv_buffer", {"buffer_ms": -1},
                 candidate.BUFFER_REFUSAL),
                ("desktop_subtitles_running", {"running": "yes"},
                 candidate.RUNNING_BOOLEAN_REFUSAL)):
            with self.assertRaises(ValueError) as ctx:
                candidate.desktop_caption_gate(action, params, gui)
            self.assertEqual(str(ctx.exception), sentence, action)
        with self.assertRaises(RuntimeError) as ctx:
            candidate.desktop_caption_gate(
                "set_desktop_caption_mode", {"mode": "asr"}, None)
        self.assertEqual(str(ctx.exception),
                         candidate.DESKTOP_CONTROL_NOT_ATTACHED_REFUSAL)

    def test_action_classification(self):
        self.assertEqual(candidate.command_class("sources"), "local")
        self.assertEqual(candidate.command_class("player_target"), "local")
        self.assertEqual(candidate.command_class("video"), "local")
        for action in candidate.DESKTOP_CAPTION_ACTIONS:
            self.assertEqual(candidate.command_class(action),
                             "desktop_caption")
        for action in candidate.NATIVE_PLAYER_ACTIONS:
            self.assertEqual(candidate.command_class(action),
                             "native_player")
        with self.assertRaises(RuntimeError) as ctx:
            candidate.command_class("open_url")
        self.assertEqual(str(ctx.exception),
                         candidate.UNKNOWN_ACTION_REFUSAL)

    def test_video_enable_gates(self):
        self.assertEqual(candidate.video_enable_gates(True, 100, 1),
                         {"start": True, "note": None})
        with self.assertRaises(RuntimeError) as ctx:
            candidate.video_enable_gates(False, 100, 1)
        self.assertEqual(str(ctx.exception),
                         candidate.SHARING_NOT_ENABLED_REFUSAL)
        for service, age in ((None, 1), (100, 8)):
            with self.assertRaises(RuntimeError) as ctx:
                candidate.video_enable_gates(True, service, age)
            self.assertEqual(str(ctx.exception),
                             candidate.NO_TS_SERVICE_REFUSAL)


class FrozenParityTests(unittest.TestCase):
    """The SAME synthetic input through the frozen module."""

    OPTIONS = {"mode": "teletext", "source": "de", "targets": ("tr",),
               "page": 150, "playback_delay_ms": 6000, "offset_ms": 250,
               "on_video": True}

    def _frozen(self):
        return _frozen_mobile()

    def _mobile(self, frozen, notifications):
        return frozen.KaffeineMobile(lambda: dict(self.OPTIONS),
                                     notifications.append)

    def test_snapshot_matches(self):
        frozen = self._frozen()
        notes = []
        mobile = self._mobile(frozen, notes)
        live = mobile.snapshot()
        want = candidate.snapshot_answer(
            seconds_since_packet=10 ** 9, streaming=False,
            options=self.OPTIONS, caption=live["caption"],
            caption_timing=live["caption_timing"],
            caption_events=live["caption_events"], mode="phone",
            # The frozen answer stamps its own clock; the port passes the
            # caller's reading through instead of reading one.
            server_epoch_ms=live["server_epoch_ms"])
        self.assertEqual(live, want)

    def test_caption_event_matches(self):
        frozen = self._frozen()
        notes = []
        mobile = self._mobile(frozen, notes)
        result = {"original": "Guten Tag zusammen",
                  "translations": {"tr": "Günaydın", "en": "Hello"},
                  "source": "live_radio_asr"}
        config = tv_timeshift.CaptionConfig(playback_delay_ms=6000,
                                            offset_ms=250)
        native = {"requested_ms": 6000, "primed": True,
                  "effective_ms": 3500}
        mobile.set_caption(result, cue=None, config=config,
                           native_state=native)
        frozen_caption = mobile.caption
        frozen_timing = mobile.caption_timing
        got = candidate.caption_event(result, 1)
        self.assertEqual(frozen_caption["original"], got["original"])
        self.assertEqual(frozen_caption["translated"], got["translated"])
        self.assertEqual(frozen_caption["translations"],
                         got["translations"])
        self.assertEqual(frozen_caption["source"], got["source"])
        self.assertEqual(frozen_caption["source_language"],
                         got["source_language"])
        self.assertEqual(frozen_timing["host_requested_buffer_ms"], 6000)
        self.assertEqual(frozen_timing["host_effective_buffer_ms"], 3500)
        self.assertIs(frozen_timing["host_buffer_verified"], True)
        self.assertEqual(frozen_timing["host_caption_offset_ms"], 250)
        self.assertEqual(frozen_timing["latency_note"],
                         candidate.CAPTION_LATENCY_NOTE)
        # A stale native state never verifies a buffer, and a real caption
        # still lands in the history.
        mobile.set_caption(result, cue=None, config=config,
                           native_state={"requested_ms": 3000,
                                         "primed": True,
                                         "effective_ms": 3500})
        self.assertIs(mobile.caption_timing["host_buffer_verified"], False)
        self.assertIsNone(mobile.caption_timing["host_effective_buffer_ms"])
        self.assertEqual(len(mobile.caption_history), 2)
        # A stopped caption clears the history.
        mobile.set_caption({"original": "", "source": "stopped"})
        self.assertEqual(mobile.caption_history, [])
        self.assertEqual(mobile.caption_timing, {})
        # A non-mapping caption is refused.
        with self.assertRaises(ValueError):
            mobile.set_caption(["nope"])

    def test_command_gates_raise_the_same_sentences(self):
        frozen = self._frozen()
        notes = []
        mobile = self._mobile(frozen, notes)
        with self.assertRaises(ValueError) as ctx:
            mobile.remote_command("sources", "not a mapping")
        self.assertEqual(str(ctx.exception),
                         candidate.INVALID_COMMAND_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            mobile.remote_command(5, {})
        self.assertEqual(str(ctx.exception),
                         candidate.INVALID_COMMAND_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            mobile.remote_command("player_target", {"target": "all"})
        self.assertEqual(str(ctx.exception), candidate.TARGET_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            mobile.remote_command("video", {"enabled": "yes"})
        self.assertEqual(str(ctx.exception),
                         candidate.VIDEO_BOOLEAN_REFUSAL)
        # The desktop actions need an attached GUI command; the frozen
        # checks the attachment BEFORE the value gates, so the attached
        # mobile is created first and drives the value gates.
        attached = frozen.KaffeineMobile(lambda: dict(self.OPTIONS),
                                         notes.append,
                                         gui_commands=lambda action,
                                         params: None)
        for action, params, sentence in (
                ("set_desktop_caption_mode", {"mode": "nope"},
                 candidate.INVALID_DESKTOP_MODE_REFUSAL),
                ("set_desktop_caption_offset", {"offset_ms": 10001},
                 candidate.OFFSET_REFUSAL),
                ("set_desktop_tv_buffer", {"buffer_ms": 20001},
                 candidate.BUFFER_REFUSAL),
                ("desktop_subtitles_running", {"running": "yes"},
                 candidate.RUNNING_BOOLEAN_REFUSAL)):
            with self.assertRaises(ValueError) as ctx:
                attached.remote_command(action, params)
            self.assertEqual(str(ctx.exception), sentence, action)
        with self.assertRaises(RuntimeError) as ctx:
            mobile.remote_command("open_url", {})
        self.assertEqual(str(ctx.exception),
                         candidate.UNKNOWN_ACTION_REFUSAL)
        with self.assertRaises(RuntimeError) as ctx:
            mobile.remote_command("set_desktop_caption_mode",
                                  {"mode": "asr"})
        self.assertEqual(str(ctx.exception),
                         candidate.DESKTOP_CONTROL_NOT_ATTACHED_REFUSAL)
        answer = attached.remote_command("set_desktop_caption_offset",
                                         {"offset_ms": 250})
        self.assertEqual(answer, {"queued": True,
                                  "action": "set_desktop_caption_offset",
                                  "note": candidate.GUI_QUEUE_NOTE})

    def test_service_change_matches_the_frozen_receive(self):
        frozen = self._frozen()
        notes = []
        mobile = self._mobile(frozen, notes)
        first = _pat_datagram(100)
        second = _pat_datagram(200)
        self.assertEqual(frozen.current_program_id(first), 100)
        self.assertEqual(frozen.current_program_id(second), 200)
        streamer = _StubStreamer()
        mobile.hls = streamer
        mobile.service_id = 100
        mobile.receive(first)
        self.assertEqual(mobile.service_id, 100)
        self.assertEqual(streamer.offered, [first])
        self.assertEqual(streamer.stopped, 0)
        mobile.receive(second)
        # The former service is stopped, never relayed; the datagram of the
        # new service is not offered to the stopped streamer.
        self.assertEqual(streamer.stopped, 1)
        self.assertEqual(streamer.offered, [first])
        self.assertEqual(mobile.service_id, 200)
        self.assertEqual(notes, [candidate.CHANNEL_SWITCH_NOTE])
        changed = candidate.service_change_decision(100, 200)
        self.assertEqual(changed["notify"], notes[-1])

    def test_video_gates_raise_the_same_sentences(self):
        frozen = self._frozen()
        notes = []
        mobile = self._mobile(frozen, notes)
        with self.assertRaises(RuntimeError) as ctx:
            mobile.enable_video()
        self.assertEqual(str(ctx.exception),
                         candidate.SHARING_NOT_ENABLED_REFUSAL)
        mobile.http = object()  # sharing "enabled" without a server
        with self.assertRaises(RuntimeError) as ctx:
            mobile.enable_video()
        self.assertEqual(str(ctx.exception),
                         candidate.NO_TS_SERVICE_REFUSAL)

    def test_frozen_sentences_are_verbatim(self):
        text = _git_text(MOBILE_PATH)
        for sentence in (candidate.CHANNEL_SWITCH_NOTE,
                         candidate.OWNER_TUNE_NOTE,
                         candidate.IDLE_NOTE,
                         candidate.SHARING_NOT_ENABLED_REFUSAL,
                         candidate.NO_TS_SERVICE_REFUSAL,
                         candidate.ALREADY_SHARING_REFUSAL,
                         candidate.INVALID_COMMAND_REFUSAL,
                         candidate.TARGET_REFUSAL,
                         candidate.VIDEO_BOOLEAN_REFUSAL,
                         candidate.DESKTOP_CONTROL_NOT_ATTACHED_REFUSAL,
                         candidate.INVALID_DESKTOP_MODE_REFUSAL,
                         candidate.OFFSET_REFUSAL,
                         candidate.BUFFER_REFUSAL,
                         candidate.RUNNING_BOOLEAN_REFUSAL,
                         "This control needs the desktop's native DVB "
                         "bridge; ",
                         "not available from the caption sidecar. No action "
                         "taken.",
                         "Caption event must be a decoded mapping",
                         candidate.DVB_SOURCE_REASON,
                         candidate.WEB_VIDEO_ANSWER,
                         candidate.CAPTION_SIDECAR_BACKEND,
                         candidate.GUI_QUEUE_NOTE,
                         candidate.TARGET_NOTE):
            self.assertIn(sentence, text, sentence)
        # The frozen thresholds, quoted as arithmetic.
        self.assertIn("last_packet_at < 8", text)
        self.assertIn(">= 12", text)
        self.assertIn("<=10000", text)
        self.assertIn("<=20000", text)
        self.assertIn("[:1200]", text)
        self.assertIn("[-24:]", text)
        self.assertIn("-90000", text)
        self.assertIn('"pi5_hardware_verified":False', text)


class HonestyTests(unittest.TestCase):
    """Nothing invented, no snapshot dependency, no row duplication."""

    def test_module_imports_stdlib_only(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertEqual(alias.name.split(".")[0], "__future__",
                                     alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertEqual((node.module or "").split(".")[0],
                                 "__future__", node.module)

    def test_no_runtime_snapshot_dependency(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        forbidden_calls = {"subprocess", "os.system", "open", "socket",
                           "urlopen", "Request", "exec", "eval"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                func = node.func
                dotted = []
                while isinstance(func, ast.Attribute):
                    dotted.append(func.attr)
                    func = func.value
                if isinstance(func, ast.Name):
                    dotted.append(func.id)
                dotted = ".".join(reversed(dotted))
                for bad in forbidden_calls:
                    self.assertFalse(
                        dotted == bad or dotted.endswith("." + bad),
                        "{} called {}".format(node.lineno, dotted))
        source = Path(candidate.__file__).read_text()
        for name in ("kaffeine_next", "mobile", "tv_center", "mpegts"):
            self.assertNotIn("import " + name, source)
            self.assertNotIn("from " + name, source)

    def test_no_second_frontend_and_no_hardware_claim(self):
        for forbidden in ("tune_channel", "open_frontend", "start_recording",
                          "start_server", "enable_hls", "probe_network"):
            self.assertFalse(hasattr(candidate, forbidden), forbidden)
        self.assertIs(candidate.snapshot_answer()["pi5_hardware_verified"],
                      False)

    def test_stale_state_is_never_verified(self):
        self.assertIsNone(candidate.host_buffer_verified(
            {"requested_ms": 6000, "primed": False, "effective_ms": 100}, 6000))
        self.assertIsNone(candidate.host_buffer_verified(
            {"requested_ms": 5000, "primed": True, "effective_ms": 100}, 6000))

    def test_hub_row_is_not_duplicated(self):
        import remote_hub
        import types

        def decisions(module):
            # Name AND value: the hub and the mobile row may share a
            # constant NAME (TARGET_REFUSAL) with a DIFFERENT frozen
            # sentence; that is not a duplicated decision.
            return {(name, repr(vars(module)[name]))
                    for name in vars(module)
                    if not name.startswith("__")
                    and not isinstance(vars(module)[name], types.ModuleType)}

        # The shared names are the frozen reference constant, the
        # __future__ artifact and the frozen playback-target vocabulary
        # that both frozen rows spell identically; everything else must be
        # disjoint, and a shared NAME with a different sentence is not a
        # duplicated decision.
        shared = {("FROZEN_REF", repr(candidate.FROZEN_REF)),
                  ("annotations", repr(candidate.annotations)),
                  ("PLAYBACK_TARGETS",
                   repr(candidate.PLAYBACK_TARGETS))}
        self.assertEqual(decisions(candidate) & decisions(remote_hub),
                         shared)


if __name__ == "__main__":
    unittest.main()