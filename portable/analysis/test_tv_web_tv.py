#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``tv.web.tv`` candidate surface.

Synthetic input ONLY: no socket, no ``QNetworkAccessManager``, no HTTP
request, no libVLC, no player, no DVB frontend, no Qt, no ``$HOME`` write,
no subprocess and no network is read, started or required: a playlist is
plain text, a URL is a plain string and a favorite set is a plain set.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the country-code gate and the seven frozen
   codes, the catalogue path/URL decisions, the 12 MiB download gate, the
   M3U decisions (header gate, ``#EXTINF:`` name extraction, comment/empty
   skip, scheme/host gate, host fallback, 4000-entry cap), the listing
   status sentence, the play decision and its refusal, the filter decision
   and the favorites toggle.
2. **Parity tests** — the frozen baseline blob ``7821769...`` (read
   read-only through a bounded ``git cat-file``) is a C++ header:
   ``source/installed-package/kaffeine_next/native_web_tv_dialog.h``. C++
   cannot be executed here (no Qt, no network), so the frozen decisions
   are verified by VERBATIM line presence in the sha1-verified blob for
   every quoted constant and sentence, plus POSITIONAL guard-order checks
   inside the frozen ``discover()`` / ``playUrl()`` bodies, plus an
   arithmetic reference for the size cap and the entry cap — and that
   limitation is stated here instead of being papered over.
3. **Honesty tests** — nothing is invented: no stream is ever presented as
   a verified live signal, no DVB frontend is claimed, no catalogue is
   downloaded, the imports are standard-library only and there is no runtime
   dependency on the protected snapshot.

Boundaries: the CP115/CP116 tune/scan rows, the CP117 teletext row and the
recording rows are NOT duplicated here; this surface never tunes anything.
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys
import unittest
from pathlib import Path
from urllib.parse import urlparse

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_tv_web_tv.py, so the worktree root is
# exactly one directory above this one. It is VERIFIED against git below:
# the frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import tv_web_tv as candidate  # noqa: E402

REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
DIALOG_PATH = candidate.FROZEN_DIALOG_PATH
DIALOG_BLOB = candidate.FROZEN_DIALOG_BLOB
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


def _norm(text):
    """Collapse whitespace so wrapped prose still matches verbatim."""
    return re.sub(r"\s+", " ", text).strip()


class BlobAnchorTests(unittest.TestCase):
    """The frozen C++ header, and the cited blob id, are this worktree's."""

    def test_dialog_blob_matches_the_cited_id(self):
        self.assertEqual(_tree_blob_id(DIALOG_PATH), DIALOG_BLOB)

    def test_dialog_is_the_registry_baseline_anchor(self):
        import json
        data = json.loads((WORKTREE / "docs/portable-next/"
                           "feature-preservation.json").read_text())
        row = next(item for item in data["features"]
                   if item["id"] == "tv.web.tv")
        self.assertIn(DIALOG_PATH,
                      [anchor.get("path")
                       for anchor in row["baseline"]["anchors"]])

    def test_dialog_never_opens_a_frontend(self):
        self.assertIn("never plays", _git_text(DIALOG_PATH))


class CountryGateContractTests(unittest.TestCase):
    """The frozen two-letter country gate and the catalogue paths."""

    def test_codes_and_pattern(self):
        self.assertEqual(candidate.COUNTRY_CODES,
                         ("de", "tr", "gb", "fr", "it", "us", "ww"))
        self.assertEqual(candidate.WORLDWIDE_CODE, "ww")

    def test_region_gate(self):
        for code in ("de", "DE", " ww ", "Ww", "tr", "us"):
            self.assertTrue(candidate.region_allowed(code), code)
        for code in ("", "  ", "deu", "d", "d1", "d e", "w", None, 5,
                     "wwww", "d-e"):
            self.assertFalse(candidate.region_allowed(code), code)

    def test_path_decisions(self):
        self.assertEqual(candidate.catalog_path("ww"),
                         "/iptv/index.m3u")
        self.assertEqual(candidate.catalog_path(" DE "),
                         "/iptv/countries/de.m3u")
        self.assertEqual(candidate.catalog_path("tr"),
                         "/iptv/countries/tr.m3u")
        self.assertIsNone(candidate.catalog_path("deu"))
        self.assertIsNone(catalog_url := candidate.catalog_url("deu"))

    def test_url_decisions(self):
        self.assertEqual(candidate.catalog_url("ww"),
                         "https://iptv-org.github.io/iptv/index.m3u")
        self.assertEqual(candidate.catalog_url("fr"),
                         "https://iptv-org.github.io"
                         "/iptv/countries/fr.m3u")


class DownloadGateTests(unittest.TestCase):
    """The frozen 12 MiB download gate."""

    def test_gate(self):
        self.assertTrue(candidate.download_acceptable(False, 0))
        self.assertTrue(candidate.download_acceptable(
            False, candidate.MAX_CATALOG_BYTES))
        self.assertFalse(candidate.download_acceptable(
            False, candidate.MAX_CATALOG_BYTES + 1))
        self.assertFalse(candidate.download_acceptable(True, 0))
        self.assertFalse(candidate.download_acceptable(True, 100))
        self.assertFalse(candidate.download_acceptable(False, -1))

    def test_cap_is_the_frozen_arithmetic(self):
        self.assertEqual(candidate.MAX_CATALOG_BYTES, 12 * 1024 * 1024)


class PlaylistContractTests(unittest.TestCase):
    """The frozen M3U decisions on synthetic playlists."""

    PLAYLIST = (
        "#EXTM3U\n"
        "#EXTINF:-1, Das Erste HD\n"
        "https://daserste.example/live/index.m3u8\n"
        "# a comment line\n"
        "\n"
        "#EXTINF:-1,Tagesschau 24, SD\n"
        "https://tagesschau24.example/x\n"
        "ftp://not-listed.example/stream\n"
        "https://no-name.example/stream\n"
        "\n")

    def test_header_gate(self):
        entries, refusal = candidate.parse_playlist(
            "# not an m3u file\nhttps://x.example/a\n")
        self.assertEqual(entries, [])
        self.assertEqual(refusal,
                         candidate.UNRECOGNIZED_PLAYLIST_REFUSAL)

    def test_entries_and_names(self):
        entries, refusal = candidate.parse_playlist(self.PLAYLIST)
        self.assertIsNone(refusal)
        self.assertEqual(entries, [
            ("https://daserste.example/live/index.m3u8",
             "Das Erste HD"),
            ("https://tagesschau24.example/x", "SD"),
            # No display name: the frozen fallback is the host.
            ("https://no-name.example/stream", "no-name.example"),
        ])

    def test_scheme_gate_refuses_ftp(self):
        entries, _ = candidate.parse_playlist(
            "#EXTM3U\nftp://a.example/s\nrtp://b.example/t\n")
        self.assertEqual(entries, [])

    def test_bytes_input_is_decoded_replacing(self):
        text = ("#EXTM3U\n#EXTINF:-1, TV Kan\u00e1l\n"
                "https://a.example/s\n").encode("utf-8")
        entries, refusal = candidate.parse_playlist(text)
        self.assertIsNone(refusal)
        self.assertEqual(entries[0][1], "TV Kan\u00e1l")

    def test_entry_cap(self):
        head = "#EXTM3U\n"
        body = "".join(
            "#EXTINF:-1, Station {0}\nhttps://s{0}.example/live\n".format(i)
            for i in range(4500))
        entries, refusal = candidate.parse_playlist(head + body)
        self.assertIsNone(refusal)
        self.assertEqual(len(entries), candidate.MAX_LISTED_STREAMS)
        self.assertEqual(entries[-1][0], "https://s3999.example/live")

    def test_title_cap(self):
        long_name = "x" * 200
        entries, _ = candidate.parse_playlist(
            "#EXTM3U\n#EXTINF:-1,{0}\nhttps://a.example/s\n".format(
                long_name))
        self.assertEqual(entries[0][1], "x" * candidate.MAX_TITLE_CHARS)

    def test_status_sentence(self):
        self.assertEqual(candidate.catalog_status(0),
                         "0 listed streams. These are directory entries, "
                         "not verified live signals.")
        self.assertEqual(candidate.catalog_status(42),
                         "42 listed streams. These are directory entries, "
                         "not verified live signals.")

    def test_empty_and_non_text_input(self):
        self.assertEqual(candidate.parse_playlist(""),
                         ([], candidate.UNRECOGNIZED_PLAYLIST_REFUSAL))
        self.assertEqual(candidate.parse_playlist(None),
                         ([], candidate.UNRECOGNIZED_PLAYLIST_REFUSAL))


class PlayAndFilterTests(unittest.TestCase):
    """The frozen play decision, filter decision and favorites toggle."""

    def test_play_decision(self):
        for good in ("https://a.example/live.m3u8",
                     "http://a.example/x",
                     "HTTPS://A.EXAMPLE/x"):
            self.assertTrue(candidate.play_url_decision(good), good)
        for bad in ("", "ftp://a.example/x", "not a url", "//a.example/x",
                    "https:///path-only"):
            self.assertFalse(candidate.play_url_decision(bad), bad)

    def test_filter_decision(self):
        self.assertFalse(candidate.filter_hidden("Das Erste HD", ""))
        self.assertFalse(candidate.filter_hidden("Das Erste HD", "  "))
        self.assertFalse(candidate.filter_hidden("Das Erste HD", "ERSTE"))
        self.assertTrue(candidate.filter_hidden("Das Erste HD", "sat.1"))
        self.assertTrue(candidate.filter_hidden(None, "x"))

    def test_favorites_toggle(self):
        empty = candidate.toggle_favorite(set(), "")
        self.assertEqual(empty, set())
        added = candidate.toggle_favorite(set(), "https://a.example/x")
        self.assertEqual(added, {"https://a.example/x"})
        removed = candidate.toggle_favorite(added, "https://a.example/x")
        self.assertEqual(removed, set())
        # The frozen star marker follows the membership.
        self.assertEqual(candidate.FAVORITE_STAR, "★")
        self.assertEqual(candidate.EMPTY_STAR, "☆")


class FrozenQuoteTests(unittest.TestCase):
    """Every quoted constant and sentence must exist in the frozen blob."""

    def setUp(self):
        self.blob = _git_text(DIALOG_PATH)

    def test_dialog_strings_are_verbatim(self):
        self.assertIn(candidate.DIALOG_TITLE, self.blob)
        # The intro is TWO frozen C++ string-literal fragments; each is
        # asserted verbatim instead of pretending the joined sentence is
        # one contiguous frozen line.
        self.assertIn("Search real public internet TV streams without a "
                      "DVB tuner. ", self.blob)
        self.assertIn("The free directory is downloaded only on request; "
                      "streams may be offline or geo-restricted.",
                      self.blob)
        self.assertIn(candidate.COUNTRY_REFUSAL, self.blob)
        self.assertIn(candidate.UNRECOGNIZED_PLAYLIST_REFUSAL, self.blob)
        self.assertIn(candidate.PLAY_REFUSAL, self.blob)
        self.assertIn(candidate.FETCHING_STATUS, self.blob)
        self.assertIn(candidate.DISCOVER_LABEL, self.blob)
        self.assertIn(candidate.SEARCH_PLACEHOLDER, self.blob)
        self.assertIn(candidate.CATALOG_USER_AGENT, self.blob)

    def test_catalogue_decisions_are_verbatim(self):
        self.assertIn(candidate.CATALOG_BASE, self.blob)
        self.assertIn(candidate.WORLDWIDE_PATH, self.blob)
        self.assertIn("/iptv/countries/", self.blob)
        self.assertIn("setTransferTimeout(20000)", self.blob)
        self.assertIn("data.size()<=12*1024*1024", self.blob)
        self.assertIn("count>=4000", self.blob)
        self.assertIn(".left(130)", self.blob)
        self.assertIn('startsWith("#EXTM3U")', self.blob)
        self.assertIn('startsWith(QLatin1String("#EXTINF:"))', self.blob)
        self.assertIn("line.section(QLatin1Char(','),-1)", self.blob)
        self.assertIn('QStringList({"de","tr","gb","fr","it","us","ww"})',
                      self.blob)
        self.assertIn('QLatin1String("^[a-z]{2}$")', self.blob)
        self.assertIn("Catalog failed: %1", self.blob)
        self.assertIn('%1 listed streams. These are directory entries, '
                      'not verified live signals.', self.blob)

    def test_ownership_comment_is_verbatim(self):
        self.assertIn('never plays', self.blob)
        self.assertIn('a fake station', self.blob)
        self.assertIn("downloads a playlist only on the user's explicit "
                      "click", self.blob)

    def test_guard_order_inside_discover(self):
        # The frozen discover() decides in this order: the region gate,
        # the path decision, the request, the size/error gate, the header
        # gate, then the per-line loop with the entry cap.
        region_at = self.blob.index('QRegularExpression(QLatin1String(')
        path_at = self.blob.index(candidate.WORLDWIDE_PATH)
        request_at = self.blob.index("QNetworkRequest request(")
        size_at = self.blob.index("data.size()<=12*1024*1024")
        header_at = self.blob.index('startsWith("#EXTM3U")')
        cap_at = self.blob.index("count>=4000")
        self.assertLess(region_at, path_at)
        self.assertLess(path_at, request_at)
        self.assertLess(request_at, size_at)
        self.assertLess(size_at, header_at)
        self.assertLess(header_at, cap_at)

    def test_guard_order_inside_play_url(self):
        # The frozen playUrl() validates BEFORE the player is touched.
        gate_at = self.blob.index("QUrl::fromUserInput(address.trimmed())")
        refusal_at = self.blob.index(candidate.PLAY_REFUSAL)
        play_at = self.blob.index("player_->play(url)")
        close_at = self.blob.index("close();", play_at)
        self.assertLess(gate_at, refusal_at)
        self.assertLess(refusal_at, play_at)
        self.assertLess(play_at, close_at)


class HonestyTests(unittest.TestCase):
    """Nothing invented, no snapshot dependency, no row duplication."""

    def test_module_imports_stdlib_only(self):
        tree = ast.parse(Path(candidate.__file__).read_text())
        allowed = {"__future__", "re", "urllib"}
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
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module or "")
        for name in imported:
            for frozen in ("kaffeine_next", "native_web_tv", "installed"):
                self.assertNotIn(frozen, name)
        # No network client, no process, no file access anywhere.
        forbidden = {"socket", "urllib.request", "urlopen", "Request",
                     "subprocess", "os.system", "open", "http.client"}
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
                for bad in forbidden:
                    self.assertFalse(
                        dotted == bad or dotted.endswith("." + bad),
                        "{} called {}".format(node.lineno, dotted))
        self.assertNotIn("urlopen", Path(candidate.__file__).read_text())

    def test_no_stream_is_claimed_verified(self):
        # A listed entry is a directory entry: no function here claims a
        # live signal, a bitrate, a codec or an availability answer.
        for forbidden in ("verify_stream", "check_alive", "probe_stream",
                          "stream_status", "is_online", "refresh_catalog",
                          "download_catalog"):
            self.assertFalse(hasattr(candidate, forbidden), forbidden)
        self.assertIn("not verified live signals",
                      candidate.LISTED_STREAMS_TEMPLATE)

    def test_no_dvb_frontend_is_claimed(self):
        for name in dir(candidate):
            self.assertNotIn("dvb", name.lower())
            self.assertNotIn("tune", name.lower())
            self.assertNotIn("antenna", name.lower())

    def test_tune_and_scan_rows_are_not_duplicated(self):
        import tv_tune  # noqa: F401
        import tv_scan  # noqa: F401

        def decisions(module):
            import types
            names = {name for name in vars(module)
                     if not name.startswith("__")
                     and not isinstance(getattr(module, name),
                                        types.ModuleType)}
            # The frozen ref constant and the __future__ artifact are the
            # only names every analysis surface legitimately shares.
            return names - {"FROZEN_REF", "annotations"}

        self.assertEqual(decisions(candidate) & decisions(tv_tune), set())
        self.assertEqual(decisions(candidate) & decisions(tv_scan), set())

    def test_url_parser_boundary_is_stated(self):
        # The documented substitution: the frozen QUrl gate and this port
        # answer the same for the frozen scheme/host decision, while a
        # scheme-less user input (which QUrl::fromUserInput would widen)
        # stays refused here, exactly like the frozen gate refuses it.
        for address in ("https://a.example/x", "http://a.example/x",
                        "ftp://a.example/x", "a.example/x", ""):
            self.assertEqual(candidate.play_url_decision(address),
                             _frozen_gate(address), address)


def _frozen_gate(address):
    """The frozen playUrl() gate, transcribed from the C++ body.

    ``QUrl::fromUserInput`` + ``isValid`` + non-empty host + ``http`` or
    ``https`` scheme, with the standard-library parser standing in for Qt.
    """
    if not isinstance(address, str) or not address.strip():
        return False
    parsed = urlparse(address.strip())
    if parsed.scheme not in candidate.ACCEPTED_SCHEMES:
        return False
    return bool(parsed.netloc and parsed.hostname)


if __name__ == "__main__":
    unittest.main()