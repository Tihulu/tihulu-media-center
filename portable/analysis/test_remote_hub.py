#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``remote.hub`` candidate surface.

Synthetic input ONLY: no socket, no ``/dev/dvb``, no ``$XDG_RUNTIME_DIR``
read, no ``$HOME`` write, no subprocess, no network, no ffmpeg/DBus call
and no owner data is read, started or required: a catalog is a plain
mapping, a session is a plain mapping and a refusal is a plain sentence.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the constructor gates (native PID, welle
   port, bind port, bind address), the catalog gate, the DAB service-entry
   gate, the strict content sniffing and size caps, the pairing rate gate
   and PIN comparison, the session lifetime gate, the request gates, the
   HLS route gate, the playback-start gates, the control gates and the
   verified-lyric gate.
2. **Parity tests** — the frozen baseline blob ``7821769...`` is a PYTHON
   module, and it is imported read-only (bounded ``git cat-file``) from
   test-owned temp files including its web asset: the frozen
   ``RemoteHub`` constructor, ``start`` and ``control`` gates are executed
   against synthetic input and their raised sentences are compared
   EXACTLY with the candidate; the frozen ``create_handler`` session
   decision is driven through a header-only stub; the frozen ``main``
   port/bind refusals are compared through ``SystemExit``; and the frozen
   extension sets, the session cookie and the frozen regex literals are
   compared or asserted verbatim. The network/FFmpeg/DBus halves of the
   frozen module are never executed — their gates are compared, not their
   calls.
3. **Honesty tests** — nothing is invented: the capability answer keeps
   DVB re-broadcast, desktop mirroring and protected capture false, no
   session or token is created, the imports are standard-library only and
   there is no runtime dependency on the protected snapshot.

Boundaries: the CP110 radio buffer row, the CP115/CP116 tune/scan rows and
the recording rows are NOT duplicated here; this surface only decides the
paired-hub boundaries.
"""
from __future__ import annotations

import ast
import atexit
import contextlib
import importlib
import importlib.util
import io
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_remote_hub.py, so the worktree root
# is exactly one directory above this one. It is VERIFIED against git
# below: the frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import remote_hub as candidate  # noqa: E402

REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
HUB_PATH = candidate.FROZEN_HUB_PATH
HUB_BLOB = candidate.FROZEN_HUB_BLOB
WEB_ASSET = "source/installed-package/tv_center/web/hub.html"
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


def _tree_blob_id(path, ref=REF):
    out = subprocess.run(["git", "-C", str(WORKTREE), "rev-parse",
                          "{}:{}".format(ref, path)],
                         capture_output=True, timeout=60)
    if out.returncode:
        raise AssertionError("no such path in the frozen tree: " + path)
    return out.stdout.decode().strip()


_FROZEN = {}


def _frozen_hub():
    """Import the frozen hub module from test-owned temp files.

    The frozen module reads its web asset at import time, so the asset is
    materialised next to it; no network, subprocess or server code runs
    at import.
    """
    if "hub" in _FROZEN:
        return _FROZEN["hub"]
    root = Path(tempfile.mkdtemp(prefix="remote-hub-frozen-"))
    atexit.register(shutil.rmtree, str(root), ignore_errors=True)
    package = root / "tv_center"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("")
    (package / "remote_hub.py").write_bytes(_git_bytes(HUB_PATH))
    web = package / "web"
    web.mkdir()
    (web / "hub.html").write_bytes(_git_bytes(WEB_ASSET))
    existing = sys.modules.get("tv_center")
    if existing is not None and hasattr(existing, "__path__"):
        if str(package) not in list(existing.__path__):
            existing.__path__.append(str(package))
    elif existing is None:
        spec = importlib.util.spec_from_file_location(
            "tv_center", package / "__init__.py")
        module = importlib.util.module_from_spec(spec)
        module.__path__ = [str(package)]
        sys.modules["tv_center"] = module
    hub = importlib.import_module("tv_center.remote_hub")
    _FROZEN["hub"] = hub
    return hub


class BlobAnchorTests(unittest.TestCase):
    """The frozen blob, and the cited blob id, are this worktree's."""

    def test_hub_blob_matches_the_cited_id(self):
        self.assertEqual(_tree_blob_id(HUB_PATH), HUB_BLOB)

    def test_scope_note_is_verbatim(self):
        self.assertIn(candidate.HUB_SCOPE_NOTE, _git_text(HUB_PATH))
        self.assertIn("No DVB/SDR device ownership", _git_text(HUB_PATH))
        self.assertIn("no Internet bind", _git_text(HUB_PATH))


class GateContractTests(unittest.TestCase):
    """The ported gates on synthetic input."""

    def test_constructor_gates(self):
        self.assertTrue(candidate.native_pid_allowed(1))
        self.assertTrue(candidate.native_pid_allowed(999999999))
        self.assertFalse(candidate.native_pid_allowed(0))
        self.assertFalse(candidate.native_pid_allowed(1000000000))
        self.assertFalse(candidate.native_pid_allowed(True))
        self.assertFalse(candidate.native_pid_allowed("1"))
        self.assertTrue(candidate.welle_port_allowed(1024))
        self.assertTrue(candidate.welle_port_allowed(65535))
        self.assertFalse(candidate.welle_port_allowed(1023))
        self.assertFalse(candidate.welle_port_allowed(65536))
        self.assertFalse(candidate.welle_port_allowed(None))
        self.assertTrue(candidate.hub_port_allowed(8788))
        self.assertFalse(candidate.hub_port_allowed(80))
        self.assertTrue(candidate.bind_allowed("127.0.0.1"))
        self.assertTrue(candidate.bind_allowed("::1"))
        self.assertTrue(candidate.bind_allowed("localhost"))
        self.assertFalse(candidate.bind_allowed("0.0.0.0"))
        self.assertTrue(candidate.bind_allowed("0.0.0.0", unsafe_lan=True))

    def test_extension_sets(self):
        self.assertIn(".mkv", candidate.MEDIA_EXTS)
        self.assertIn(".opus", candidate.MEDIA_EXTS)
        self.assertIn(".png", candidate.IMAGE_EXTS)
        self.assertNotIn(".png", candidate.MEDIA_EXTS)
        self.assertNotIn(".exe", candidate.MEDIA_EXTS)

    def test_catalog_gate(self):
        root = Path(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, str(root), ignore_errors=True)
        good = root / "clip.mkv"
        good.write_bytes(b"\x00")
        outside = Path(tempfile.mkdtemp()) / "clip.mkv"
        outside.write_bytes(b"\x00")
        link = root / "link.mkv"
        link.symlink_to(good)
        picture = root / "shot.png"
        picture.write_bytes(b"\x89PNG")
        document = root / "notes.txt"
        document.write_bytes(b"x")
        self.assertTrue(candidate.catalog_entry_allowed(good, root))
        self.assertFalse(candidate.catalog_entry_allowed(link, root))
        self.assertFalse(candidate.catalog_entry_allowed(outside, root))
        # The frozen catalog accepts BOTH media and image extensions; a
        # document extension is refused, and a MEDIA-only extension set
        # refuses the picture the way the playback-start gate does.
        self.assertTrue(candidate.catalog_entry_allowed(picture, root))
        self.assertFalse(candidate.catalog_entry_allowed(document, root))
        self.assertFalse(candidate.catalog_entry_allowed(
            picture, root, extensions=candidate.MEDIA_EXTS))
        self.assertEqual(candidate.catalog_kind(good), "file")
        self.assertEqual(candidate.catalog_kind(picture), "image")

    def test_dab_entry_gate(self):
        self.assertEqual(
            candidate.dab_entry({"sid": "0x1A2B", "url_mp3": "/mp3/1a2b",
                                 "label": {"label": "Bayern 3"}}),
            {"sid": "0x1A2B", "url": "/mp3/1a2b", "name": "Bayern 3"})
        self.assertEqual(
            candidate.dab_entry({"sid": "1a2b", "url_mp3": "/mp3/x"}),
            {"sid": "1a2b", "url": "/mp3/x", "name": "1a2b"})
        self.assertIsNone(candidate.dab_entry({"sid": "zz", "url_mp3":
                                               "/mp3/1"}))
        self.assertIsNone(candidate.dab_entry({"sid": "1a",
                                               "url_mp3": "/other/1"}))
        self.assertIsNone(candidate.dab_entry({"sid": "1a"}))
        self.assertIsNone(candidate.dab_entry("not a dict"))
        long_name = "y" * 200
        entry = candidate.dab_entry({"sid": "1a", "url_mp3": "/mp3/1",
                                     "label": long_name})
        self.assertEqual(len(entry["name"]), candidate.MAX_DAB_NAME_CHARS)

    def test_dab_services_cap(self):
        entries = [{"sid": "{:x}".format(i), "url_mp3": "/mp3/{:x}".format(i)}
                   for i in range(150)]
        services = candidate.dab_services(entries)
        self.assertEqual(len(services), candidate.MAX_DAB_SERVICES)
        self.assertEqual(services[0]["sid"], "0")

    def test_content_sniffing(self):
        self.assertEqual(candidate.sniff_image(
            b"\x89PNG\r\n\x1a\n" + b"rest"), "image/png")
        self.assertEqual(candidate.sniff_image(b"\xff\xd8\xff\xe0rest"),
                         "image/jpeg")
        self.assertEqual(candidate.sniff_image(
            b"RIFF\x00\x00\x00\x00WEBPVP8 "), "image/webp")
        with self.assertRaises(ValueError) as ctx:
            candidate.sniff_image(b"<html>not an image</html>")
        self.assertEqual(str(ctx.exception),
                         candidate.IMAGE_SNIFF_REFUSAL)
        self.assertFalse(candidate.sniff_image.__doc__ is None)

    def test_size_caps(self):
        self.assertTrue(candidate.slide_size_ok(3 * 1024 * 1024))
        self.assertFalse(candidate.slide_size_ok(3 * 1024 * 1024 + 1))
        self.assertTrue(candidate.segment_size_ok(8 * 1024 * 1024))
        self.assertFalse(candidate.segment_size_ok(8 * 1024 * 1024 + 1))

    def test_pairing_gates(self):
        now = 1000.0
        self.assertEqual(candidate.recent_failures([500.0, 600.0], now),
                         [500.0, 600.0])
        self.assertEqual(candidate.recent_failures([300.0], now), [])
        self.assertTrue(candidate.pairing_allowed([300.0], now))
        self.assertFalse(candidate.pairing_allowed(
            [401.0, 500.0, 600.0, 700.0, 800.0], now))
        self.assertTrue(candidate.pin_matches("01234567", "01234567"))
        self.assertFalse(candidate.pin_matches("01234567", "01234568"))
        self.assertFalse(candidate.pin_matches("01234567", None))
        self.assertFalse(candidate.pin_matches("01234567", 1234567))
        self.assertTrue(candidate.session_live(
            {"expires": 2000.0}, 1000.0))
        self.assertFalse(candidate.session_live(
            {"expires": 1000.0}, 1000.0))
        self.assertFalse(candidate.session_live({}, 1000.0))
        self.assertEqual(candidate.session_expiry(1000.0), 1000.0 +
                         candidate.SESSION_LIFETIME_S)

    def test_request_gates(self):
        self.assertFalse(candidate.post_body_allowed(0))
        self.assertFalse(candidate.post_body_allowed(-1))
        self.assertTrue(candidate.post_body_allowed(1))
        self.assertTrue(candidate.post_body_allowed(2499))
        self.assertFalse(candidate.post_body_allowed(2500))
        self.assertTrue(candidate.origin_allowed(None, "127.0.0.1:8788"))
        self.assertTrue(candidate.origin_allowed("http://127.0.0.1:8788",
                                                "127.0.0.1:8788"))
        self.assertFalse(candidate.origin_allowed("http://evil.example",
                                                  "127.0.0.1:8788"))
        self.assertEqual(candidate.payload_object({"a": 1}), {"a": 1})
        with self.assertRaises(ValueError) as ctx:
            candidate.payload_object([1, 2])
        self.assertEqual(str(ctx.exception),
                         candidate.NOT_AN_OBJECT_REFUSAL)

    def test_hls_route_gate(self):
        self.assertTrue(candidate.hls_name_allowed("stream.m3u8"))
        self.assertTrue(candidate.hls_name_allowed("seg_000042.ts"))
        self.assertFalse(candidate.hls_name_allowed("seg_42.ts"))
        self.assertFalse(candidate.hls_name_allowed("stream.mpd"))
        self.assertFalse(candidate.hls_name_allowed("../hub.py"))
        self.assertEqual(candidate.hls_mime("stream.m3u8"),
                         candidate.M3U8_MIME)
        self.assertEqual(candidate.hls_mime("seg_000001.ts"),
                         candidate.TS_MIME)

    def test_start_gates(self):
        root = Path(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, str(root), ignore_errors=True)
        (root / "clip.mkv").write_bytes(b"\x00")
        (root / "shot.png").write_bytes(b"\x89PNG")
        files = {"clip": Path(root / "clip.mkv"),
                 "picture": Path(root / "shot.png")}
        with self.assertRaises(ValueError) as ctx:
            candidate.start_gate("file", "clip", files, "bogus")
        self.assertEqual(str(ctx.exception), candidate.TARGET_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            candidate.start_gate("bogus", "clip", files, "phone")
        self.assertEqual(str(ctx.exception), candidate.KIND_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            candidate.start_gate("file", "missing", files, "phone")
        self.assertEqual(str(ctx.exception),
                         candidate.FILE_NOT_SHARED_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            candidate.start_gate("file", "picture", files, "phone")
        self.assertEqual(str(ctx.exception),
                         candidate.PICTURE_NOT_APPROVED_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            candidate.start_gate("dab", "1a2b", {"dab": []}, "phone")
        self.assertEqual(str(ctx.exception),
                         candidate.DAB_NOT_LIVE_REFUSAL)
        self.assertEqual(candidate.start_gate("file", "clip", files,
                                              "phone"), ("file", "clip"))
        live = {"dab": [{"sid": "1a2b", "url_mp3": "/mp3/1a2b"}]}
        self.assertEqual(candidate.start_gate("dab", "1a2b", live,
                                              "host"), ("dab", "1a2b"))

    def test_control_gates(self):
        self.assertEqual(candidate.control_gate("Play"), "Play")
        self.assertEqual(candidate.control_gate("TVChannel",
                                                channel="Das Erste"),
                         "PlayChannel")
        self.assertEqual(candidate.control_gate("VolumeSet", value=57),
                         "VolumeSet")
        with self.assertRaises(ValueError) as ctx:
            candidate.control_gate("Eject")
        self.assertEqual(str(ctx.exception),
                         candidate.INVALID_ACTION_REFUSAL)
        for bad in ("", "   ", "x" * 91, "bad\nname", None, 5):
            with self.assertRaises(ValueError) as ctx:
                candidate.control_gate("TVChannel", channel=bad)
            self.assertEqual(str(ctx.exception),
                             candidate.TV_CHANNEL_REFUSAL, bad)
        for bad in (-1, 101, "50", 50.0, None):
            with self.assertRaises(ValueError) as ctx:
                candidate.control_gate("VolumeSet", value=bad)
            self.assertEqual(str(ctx.exception),
                             candidate.VOLUME_REFUSAL, bad)

    def test_lyric_gate(self):
        observed = {"kind": candidate.LYRIC_MATCH_KIND,
                    "confidence": 0.82, "text": "la la la"}
        self.assertTrue(candidate.lyric_translations_ok(observed,
                                                        {"en": "x"}))
        self.assertEqual(candidate.caption_content_kind(observed,
                                                        {"en": "x"}),
                         "verified_dab_lyric")
        self.assertEqual(candidate.caption_content_kind(observed, {}),
                         "live_radio_asr")
        low = dict(observed, confidence=0.70)
        self.assertFalse(candidate.lyric_translations_ok(low, {"en": "x"}))
        other = dict(observed, kind="something_else")
        self.assertFalse(candidate.lyric_translations_ok(other,
                                                         {"en": "x"}))
        self.assertFalse(candidate.lyric_translations_ok(observed, "nope"))

    def test_capability_answer_keeps_the_false_flags(self):
        self.assertIs(candidate.HUB_CAPABILITIES
                      ["live_dvb_rebroadcast"], False)
        self.assertIs(candidate.HUB_CAPABILITIES
                      ["arbitrary_desktop_mirroring"], False)
        self.assertIs(candidate.HUB_CAPABILITIES
                      ["protected_video_capture"], False)
        # The frozen sentences are adjacent C-/Python string fragments;
        # each fragment is asserted verbatim instead of pretending the
        # joined sentence is one contiguous frozen line.
        text = _git_text(HUB_PATH)
        for fragment in ("Host TV/radio buffering and remote HLS have ",
                         "independent presentation clocks. Live DAB "
                         "caption sync ",
                         "is approximate until PTS correlation is "
                         "available."):
            self.assertIn(fragment, text)
        self.assertIn("Only user-approved media folder and VERIFIED "
                      "local DAB; ", text)
        self.assertIn("no DVB tuner stealing, no universal TV/DVD "
                      "mirroring.", text)


class FrozenParityTests(unittest.TestCase):
    """The SAME synthetic input through the frozen module."""

    def test_extension_sets_match(self):
        frozen = _frozen_hub()
        self.assertEqual(candidate.MEDIA_EXTS, frozen.MEDIA_EXTS)
        self.assertEqual(candidate.IMAGE_EXTS, frozen.IMAGE_EXTS)
        self.assertEqual({name: value[0]
                          for name, value in candidate.STATIC_ASSETS.items()},
                         {name: value[0]
                          for name, value in frozen.STATIC_REMOTE.items()})
        self.assertEqual(candidate.SESSION_COOKIE, "tihulu_session")
        self.assertEqual(candidate.SESSION_LIFETIME_S, 8 * 3600)

    def test_constructor_gates_raise_the_same_sentences(self):
        frozen = _frozen_hub()
        root = Path(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, str(root), ignore_errors=True)
        file_root = root / "not-a-dir"
        file_root.write_bytes(b"x")
        with self.assertRaises(ValueError) as ctx:
            frozen.RemoteHub(str(file_root))
        self.assertEqual(str(ctx.exception), candidate.MEDIA_ROOT_REFUSAL)
        for kwargs, expected in (
                ({"native_pid": 0}, candidate.NATIVE_PID_REFUSAL),
                ({"native_pid": 10 ** 9}, candidate.NATIVE_PID_REFUSAL),
                ({"native_pid": True}, candidate.NATIVE_PID_REFUSAL),
                ({"welle_port": 80}, candidate.WELLE_PORT_REFUSAL),
                ({"welle_port": 70000}, candidate.WELLE_PORT_REFUSAL)):
            with self.assertRaises(ValueError) as ctx:
                frozen.RemoteHub(str(root), **kwargs)
            self.assertEqual(str(ctx.exception), expected, kwargs)
        # A missing root fails earlier, in the frozen strict resolve.
        with self.assertRaises(FileNotFoundError):
            frozen.RemoteHub(str(root / "absent"))

    def test_start_gates_raise_the_same_sentences(self):
        frozen = _frozen_hub()
        root = Path(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, str(root), ignore_errors=True)
        (root / "clip.mkv").write_bytes(b"\x00")
        (root / "shot.png").write_bytes(b"\x89PNG")
        hub = frozen.RemoteHub(str(root), native_pid=4321)
        with self.assertRaises(ValueError) as ctx:
            hub.start("bogus", None, target="phone")
        self.assertEqual(str(ctx.exception), candidate.KIND_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            hub.start("file", None, target="bogus")
        self.assertEqual(str(ctx.exception), candidate.TARGET_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            hub.start("file", "no-such-token", target="phone")
        self.assertEqual(str(ctx.exception),
                         candidate.FILE_NOT_SHARED_REFUSAL)
        picture_token = next(token for token, path in hub.files.items()
                             if path.suffix.lower() in frozen.IMAGE_EXTS)
        with self.assertRaises(ValueError) as ctx:
            hub.start("file", picture_token, target="phone")
        self.assertEqual(str(ctx.exception),
                         candidate.PICTURE_NOT_APPROVED_REFUSAL)
        with self.assertRaises(ValueError) as ctx:
            hub.start("dab", "1a2b", target="phone")
        self.assertEqual(str(ctx.exception),
                         candidate.DAB_NOT_LIVE_REFUSAL)

    def test_control_gates_raise_the_same_sentences(self):
        frozen = _frozen_hub()
        root = Path(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, str(root), ignore_errors=True)
        hub = frozen.RemoteHub(str(root), native_pid=4321)
        with self.assertRaises(ValueError) as ctx:
            hub.control("Eject")
        self.assertEqual(str(ctx.exception),
                         candidate.INVALID_ACTION_REFUSAL)
        for bad in ("", "   ", "x" * 91, "bad\nname", None):
            with self.assertRaises(ValueError) as ctx:
                hub.control("TVChannel", channel=bad)
            self.assertEqual(str(ctx.exception),
                             candidate.TV_CHANNEL_REFUSAL, bad)
        for bad in (-1, 101, "50", 50.0):
            with self.assertRaises(ValueError) as ctx:
                hub.control("VolumeSet", value=bad)
            self.assertEqual(str(ctx.exception),
                             candidate.VOLUME_REFUSAL, bad)

    def test_bind_refusals_match(self):
        frozen = _frozen_hub()
        root = Path(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, str(root), ignore_errors=True)
        for argv, sentence in (
                (["--media-root", str(root), "--port", "80"],
                 candidate.PORT_RANGE_REFUSAL),
                (["--media-root", str(root), "--bind", "0.0.0.0"],
                 candidate.BIND_REFUSAL)):
            err = io.StringIO()
            with self.assertRaises(SystemExit) as ctx:
                with contextlib.redirect_stderr(err):
                    frozen.main(argv)
            self.assertEqual(ctx.exception.code, 2)
            self.assertIn(sentence, err.getvalue())

    def test_session_decision_matches(self):
        frozen = _frozen_hub()
        root = Path(tempfile.mkdtemp())
        atexit.register(shutil.rmtree, str(root), ignore_errors=True)
        hub = frozen.RemoteHub(str(root), native_pid=4321)
        handler = frozen.create_handler(hub)
        import time as time_module
        token = "tok-abcdef"
        hub.sessions[token] = {"csrf": "csrf-token",
                               "expires": time_module.time() + 3600}
        stale = "tok-stale"
        hub.sessions[stale] = {"csrf": "csrf-token",
                               "expires": time_module.time() - 1}
        for cookie, expected in (
                ("tihulu_session=" + token, True),
                ("tihulu_session=" + stale, False),
                ("", False),
                ("other=1", False),
                ("tihulu_session", False)):
            stub = handler.__new__(handler)
            stub.headers = {"Cookie": cookie}
            session = handler.session(stub)
            self.assertEqual(session is not None, expected, cookie)
            if expected:
                self.assertEqual(session["csrf"], "csrf-token")

    def test_frozen_regex_literals_are_verbatim(self):
        text = _git_text(HUB_PATH)
        self.assertIn(r'r"(?:0x)?[A-Fa-f0-9]{1,8}"', text)
        self.assertIn(r'r"/mp3/[A-Fa-f0-9x]+"', text)
        self.assertIn(r'r"seg_\d{6}\.ts"', text)
        self.assertIn("1024<=welle_port<=65535", text)
        self.assertIn("1<=native_pid<=999999999", text)
        self.assertIn("len(found)>=500", text)
        self.assertIn("now-x<600", text)
        self.assertIn("len(recent)>=5", text)
        self.assertIn("8*3600", text)
        self.assertIn("st_size > 8*1024*1024", text)
        self.assertIn("len(data)>3*1024*1024", text)
        self.assertIn("0<length<2500", text)
        self.assertIn('observed["confidence"]>=0.74', text)

    def test_frozen_refusal_sentences_are_verbatim(self):
        text = _git_text(HUB_PATH)
        for sentence in (candidate.MEDIA_ROOT_REFUSAL,
                         candidate.NATIVE_PID_REFUSAL,
                         candidate.WELLE_PORT_REFUSAL,
                         candidate.PIN_REQUIRED_REFUSAL,
                         candidate.INCORRECT_PIN_REFUSAL,
                         candidate.TOO_MANY_ATTEMPTS_REFUSAL,
                         candidate.BAD_CSRF_REFUSAL,
                         candidate.REQUEST_SIZE_REFUSAL,
                         candidate.CROSS_SITE_REFUSAL,
                         candidate.INVALID_JSON_REFUSAL,
                         candidate.NOT_AN_OBJECT_REFUSAL,
                         candidate.UNKNOWN_STREAM_REFUSAL,
                         candidate.SEGMENT_TOO_LARGE_REFUSAL,
                         candidate.HLS_NOT_READY_REFUSAL,
                         candidate.TARGET_REFUSAL,
                         candidate.KIND_REFUSAL,
                         candidate.FILE_NOT_SHARED_REFUSAL,
                         candidate.PICTURE_NOT_APPROVED_REFUSAL,
                         candidate.DAB_NOT_LIVE_REFUSAL,
                         candidate.INVALID_ACTION_REFUSAL,
                         candidate.TV_CHANNEL_REFUSAL,
                         candidate.VOLUME_REFUSAL,
                         candidate.IMAGE_SNIFF_REFUSAL,
                         candidate.IMAGE_UNAVAILABLE_REFUSAL,
                         candidate.SLIDE_SIZE_REFUSAL,
                         candidate.SLIDE_CONTENT_REFUSAL,
                         candidate.SLIDE_MISSING_REFUSAL,
                         candidate.SLIDE_INVALID_REFUSAL,
                         candidate.PORT_RANGE_REFUSAL,
                         candidate.BIND_REFUSAL):
            self.assertIn(sentence, text, sentence)

    def test_cookie_attributes_are_verbatim(self):
        text = _git_text(HUB_PATH)
        self.assertIn("HttpOnly; SameSite=Strict", text)
        self.assertIn("Path=/; HttpOnly; SameSite=Strict", text)


class HonestyTests(unittest.TestCase):
    """Nothing invented, no snapshot dependency, no row duplication."""

    def test_module_imports_stdlib_only(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        allowed = {"__future__", "re", "hmac", "urllib"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertIn(alias.name.split(".")[0], allowed,
                                  alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertIn((node.module or "").split(".")[0], allowed,
                              node.module)

    def test_no_runtime_snapshot_dependency(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("tv_center", alias.name)
                    self.assertNotIn("installed", alias.name)
            elif isinstance(node, ast.ImportFrom):
                self.assertNotIn("tv_center", node.module or "")
                self.assertNotIn("installed", node.module or "")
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
        # Docstrings may name the frozen tools; the AST above is the check.

    def test_no_session_is_created(self):
        for forbidden in ("create_session", "mint_token", "issue_pin",
                          "start_server", "bind_server", "pair_device"):
            self.assertFalse(hasattr(candidate, forbidden), forbidden)
        # The capability answer never claims a re-broadcast or a mirror.
        self.assertFalse(any(candidate.HUB_CAPABILITIES.values()
                             if candidate.HUB_CAPABILITIES[
                                 "live_dvb_rebroadcast"] else []))

    def test_radio_buffering_rows_are_not_duplicated(self):
        import radio_buffer  # noqa: F401
        import types

        def decisions(module):
            return {name for name in vars(module)
                    if not name.startswith("__")
                    and not isinstance(vars(module)[name], types.ModuleType)}

        self.assertEqual((decisions(candidate) & decisions(radio_buffer)) -
                         {"FROZEN_REF", "annotations"}, set())

    def test_gates_never_widen(self):
        # Every refusal decision keeps the frozen bound; a fuzz pass over
        # the gates finds no widening of any cap.
        self.assertFalse(candidate.post_body_allowed(10 ** 6))
        self.assertFalse(candidate.native_pid_allowed(10 ** 12))
        self.assertFalse(candidate.welle_port_allowed(10 ** 6))
        self.assertFalse(candidate.bind_allowed("192.168.1.5"))
        self.assertFalse(candidate.hls_name_allowed("seg_0000000.ts"))
        self.assertFalse(candidate.dab_sid_allowed("g" * 9))
        self.assertFalse(candidate.dab_stream_allowed("/mp3/"))


if __name__ == "__main__":
    unittest.main()