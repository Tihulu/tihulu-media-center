#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``ai.model.market`` candidate surface.

Synthetic input ONLY: no model, no download, no pip, no venv, no subprocess,
no network, no HOME, no ``~`` expansion and no owner data is read, written,
started or required. The catalog is plain data, every path fact is a
caller-supplied label, predicate or mapping, every package is a plain
caller-supplied stand-in object and every byte count is a plain int.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the curated catalog and filename rule, the
   manifest guard and verified-entry predicate, the refresh metadata filter,
   the entry/catalog/download/remove guard chains in their frozen order, the
   streaming size caps and the digest comparison, the redirect and
   Content-Length decisions, the capability shape, the remote-listing
   validator and the Argos decisions.
2. **Parity tests** — the SAME synthetic input is fed to the SHIPPED
   candidate (``portable/analysis/model_market.py``) and to the FROZEN
   baseline blobs (``7821769…``, read read-only through a bounded
   ``git cat-file`` and imported from test-owned temp files inside a
   ``tv_center`` package): ``online_models.parse_remote_catalog`` runs
   directly on randomized listings, the frozen manifest predicate and the two
   frozen Argos filters are EXECUTED from the blobs' own source text, and
   every frozen string, guard order and bound is quoted verbatim.
3. **Honesty tests** — nothing is invented: no third curated model, no wider
   size bound, no extra Argos language, no auto-download, no merged refusal
   string that the frozen anchor keeps distinct, and the candidate imports
   the standard library only with no runtime dependency on the protected
   snapshot.

The frozen blobs are the parity reference, never a runtime dependency of the
candidate: the candidate module imports the standard library only.
"""
from __future__ import annotations

import ast
import importlib
import random
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_model_market.py, so the worktree root is
# exactly one directory above this one. It is VERIFIED against git below: the
# frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import model_market as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_PACKAGE_FILES = {
    "model_market": "source/installed-package/tv_center/model_market.py",
    "online_models": "source/installed-package/tv_center/online_models.py",
}
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Verbatim lines of the frozen anchors, quoted so a silent drift of the
# candidate cannot hide behind the parity comparison.
FROZEN_LINES = {
    "model_market": (
        '"size_mb": 78, "backend": "whisper.cpp CPU",',
        '"filename": "ggml-tiny.bin", "max_bytes": 90000000,',
        '"filename": "ggml-small.bin", "max_bytes": 550000000,',
        'self.root.mkdir(mode=0o700, parents=True, exist_ok=True)',
        'if self.manifest.is_file() and not self.manifest.is_symlink():',
        'if self.manifest.stat().st_size <= 80_000:',
        'and re.fullmatch(r"[a-f0-9]{64}", desc["sha256"])',
        'and type(desc.get("max_bytes")) is int',
        'and 1_000_000 < desc["max_bytes"] <= 4_200_000_000):',
        'metadata = {key: value for key,value in self.catalog.items()',
        'if key not in CATALOG}',
        'raise ModelError("Unknown curated/verified model")',
        'raise ModelError("Invalid Whisper model size")',
        'raise ModelError("Model exceeds size limit")',
        'raise ModelError("SHA-256 mismatch: refusing unverified model")',
        'raise ModelError("Unknown model catalog entry")',
        'raise ModelError("This model is already installed")',
        'raise ModelError("Insecure model download redirect")',
        'raise ModelError("Download exceeds size limit")',
        'raise ModelError("Refusing to follow model symlink")',
        '"User-Agent":"TIHULU-TV-Center/0.1"})',
        'urllib.request.urlopen(req, timeout=20)',
        'if response.url.split("/")[0] != "https:":',
        'expected = int(raw_length)',
        'if expected is not None and not 0 < expected <= desc["max_bytes"]:',
        'while chunk := response.read(256 * 1024):',
        'while chunk := inp.read(1024 * 1024):',
        'raise ModelError("Argos Translate Python package unavailable")',
        'raise ModelError("Argos catalog not available")',
        'raise ModelError("Invalid Argos language pair")',
        'raise ModelError("Requested translation package is unavailable from official Argos index")',
        'raise ModelError("Expected exactly one installed Argos package for this language pair")',
        'raise ModelError("Refusing to uninstall Argos package outside the user\'s home directory")',
        'return f"{source} -> {target}"',
        'for p in found if p.from_code in ("tr", "de", "en")',
        'and getattr(p, "type", "translate") == "translate"]',
        'if len(installed) != 1:',
        'location = Path(installed[0].package_path).resolve()',
    ),
    "online_models": (
        'API = "https://huggingface.co/api/models/ggerganov/whisper.cpp/tree/main"',
        'BASE = "https://huggingface.co/ggerganov/whisper.cpp/resolve/main/"',
        'LIMIT = 4_100_000_000',
        'raise ValueError("Unexpected model listing")',
        'query = str(search or "").lower().strip()[:70]',
        'r"ggml-[a-z0-9_.-]{3,45}\\.bin", path):',
        'if name not in ALLOWED or (query and query not in name):',
        'if sha.startswith("sha256:"):',
        'if not re.fullmatch(r"[a-f0-9]{64}", sha):',
        'if type(size) is not int or not 1_000_000 <= size <= LIMIT:',
        '"max_bytes": max(size + 1024, size * 101 // 100),',
        'raise ValueError("Model index was redirected to untrusted host")',
        'if int(response.headers.get("Content-Length", "0")) > 2_000_000:',
        'raise ValueError("Model index unexpectedly large")',
        'payload = response.read(2_000_001)',
        'if len(payload) > 2_000_000:',
        'raise ValueError("Model index too large")',
        '"User-Agent": "TIHULU-TV-Center/0.2"})',
    ),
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


def _frozen_source(path: str):
    """Bounded, read-only frozen-blob read (blob only, never a tree)."""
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


def _load_frozen_package():
    """Import the frozen `tv_center` market modules from test-owned files.

    The two blobs are written into a test-owned package directory and
    imported as ``tv_center.<name>``, so the frozen relative import
    (``from .online_models import ALLOWED, BASE``) resolves exactly as it
    does in the protected snapshot. Only module-level code runs: no market
    method that touches the filesystem, a subprocess or the network is ever
    called.
    """
    if not ROOT_VERIFIED:
        return None, None
    temp = tempfile.mkdtemp(prefix="tihulu-frozen-")
    package = Path(temp) / "tv_center"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    for name, path in FROZEN_PACKAGE_FILES.items():
        blob = _frozen_source(path)
        if blob is None:
            return None, None
        (package / f"{name}.py").write_bytes(blob)
    sys.path.insert(0, temp)
    try:
        modules = {name: importlib.import_module(f"tv_center.{name}")
                   for name in FROZEN_PACKAGE_FILES}
    except (ImportError, SyntaxError, OSError, ValueError):
        return None, None
    finally:
        sys.path.remove(temp)
    return modules, temp


FROZEN, FROZEN_TEMP = _load_frozen_package()
FROZEN_READY = FROZEN is not None


def frozen_model_market_source():
    """The frozen model_market blob as text, for the quoted expressions."""
    return _frozen_source(
        FROZEN_PACKAGE_FILES["model_market"]).decode("utf-8", "replace")


def frozen_source_of(name):
    """One frozen blob as text."""
    return _frozen_source(FROZEN_PACKAGE_FILES[name]).decode("utf-8",
                                                              "replace")


def _first_if_test(module_source, anchor):
    """The first `if` test that follows `anchor`, as source text.

    The frozen guard/expression blocks are executed from the blob's own
    source text, exactly like the frozen methods run them.
    """
    position = module_source.index(anchor)
    tree = ast.parse(module_source)
    found = None
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and node.lineno >= 1:
            segment = ast.get_source_segment(module_source, node.test)
            if (segment and node.test.col_offset >= 0
                    and module_source.count("\n", 0, node.test.lineno - 1)
                    >= position_len(module_source, anchor)):
                if found is None or node.test.lineno < found.lineno:
                    found = node.test
    return ast.get_source_segment(module_source, found) if found else None


def position_len(text, anchor):
    """How many lines precede `anchor` in `text`."""
    return text.count("\n", 0, text.index(anchor))


def skip_unless_frozen(func):
    """Mark a parity test as skipped when the frozen blobs are unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blobs unreadable from this worktree"
                               )(func)


# ---------------------------------------------------------------------------
# Synthetic helpers (plain in-process values, no model and no download).
# ---------------------------------------------------------------------------
def package_row(source, target, version="1.0", kind="translate",
                path="/home/owner/.local/argos/de_en"):
    """One synthetic Argos package stand-in."""
    return SimpleNamespace(from_code=source, to_code=target,
                           package_version=version, type=kind,
                           package_path=path)


def listing_row(name, size, oid, path=None):
    """One synthetic upstream Hugging Face listing row."""
    return {"path": path or f"ggml-{name}.bin", "type": "file",
            "size": size, "lfs": {"oid": "sha256:" + oid}}


def good_oid():
    """One synthetic 64-hex LFS object id."""
    return "a" * 64


def manifest_entry(key, size=2_000_000_000):
    """One synthetic verified-manifest catalog entry."""
    return {"filename": candidate.model_filename(key),
            "url": candidate.UPSTREAM_BASE + candidate.model_filename(key),
            "sha256": "b" * 64, "max_bytes": size}


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class CatalogContractTests(unittest.TestCase):
    """The frozen curated catalog and the filename rule."""

    def test_the_catalog_is_exactly_the_two_frozen_rows(self):
        self.assertEqual(sorted(candidate.CATALOG), ["small", "tiny"])
        tiny = candidate.CATALOG["tiny"]
        self.assertEqual(tiny["name"], "Whisper Tiny multilingual")
        self.assertEqual(tiny["size_mb"], 78)
        self.assertEqual(tiny["backend"], "whisper.cpp CPU")
        self.assertEqual(tiny["sha256"],
                         "be07e048e1e599ad46341c8d2a135645097a"
                         "538221678b7acdd1b1919c6e1b21")
        self.assertEqual(tiny["max_bytes"], 90000000)
        self.assertEqual(candidate.CATALOG["small"]["max_bytes"], 550000000)

    def test_the_filename_rule_is_the_frozen_one(self):
        self.assertEqual(candidate.model_filename("tiny"), "ggml-tiny.bin")
        self.assertEqual(candidate.model_filename("large-v3-turbo"),
                         "ggml-large-v3-turbo.bin")

    def test_the_upstream_allow_list_and_base_are_the_frozen_ones(self):
        self.assertEqual(candidate.ALLOWED_MODELS, (
            "base", "small", "medium", "large-v3", "large-v3-q5_0",
            "large-v3-turbo", "large-v3-turbo-q5_0"))
        self.assertEqual(candidate.UPSTREAM_BASE,
                         "https://huggingface.co/ggerganov/whisper.cpp/"
                         "resolve/main/")
        self.assertEqual(candidate.UPSTREAM_API,
                         "https://huggingface.co/api/models/ggerganov/"
                         "whisper.cpp/tree/main")
        self.assertEqual(candidate.UPSTREAM_HOST_PREFIX,
                         "https://huggingface.co/")
        self.assertEqual(candidate.REMOTE_LIMIT_BYTES, 4_100_000_000)


class ManifestContractTests(unittest.TestCase):
    """The frozen manifest guard conjunction and verified-entry predicate."""

    def test_a_regular_small_file_is_accepted(self):
        self.assertTrue(candidate.manifest_accepted(True, False, 1000))
        self.assertTrue(candidate.manifest_accepted(True, False,
                                                    candidate.MANIFEST_MAX_BYTES))

    def test_a_missing_symlinked_or_oversized_manifest_is_ignored(self):
        self.assertFalse(candidate.manifest_accepted(False, False, 1000))
        self.assertFalse(candidate.manifest_accepted(True, True, 1000))
        self.assertFalse(candidate.manifest_accepted(
            True, False, candidate.MANIFEST_MAX_BYTES + 1))

    def test_a_canonical_verified_entry_is_accepted(self):
        self.assertTrue(candidate.verified_manifest_entry(
            "base", manifest_entry("base")))

    def test_a_key_outside_the_allow_list_is_skipped(self):
        self.assertFalse(candidate.verified_manifest_entry(
            "tiny", manifest_entry("tiny")))
        self.assertFalse(candidate.verified_manifest_entry(
            "telepathy", manifest_entry("telepathy")))

    def test_a_wrong_filename_or_url_is_skipped(self):
        entry = manifest_entry("base")
        entry["filename"] = "ggml-base-q8_0.bin"
        self.assertFalse(candidate.verified_manifest_entry("base", entry))
        entry = manifest_entry("base")
        entry["url"] = "https://example.com/ggml-base.bin"
        self.assertFalse(candidate.verified_manifest_entry("base", entry))

    def test_a_bad_sha256_is_skipped(self):
        for sha in ("z" * 64, "a" * 63, "A" * 64, None, 5):
            entry = manifest_entry("base")
            entry["sha256"] = sha
            self.assertFalse(candidate.verified_manifest_entry("base", entry),
                             sha)

    def test_a_size_bound_must_be_a_real_int_in_the_frozen_range(self):
        for size in (True, False, "2000", 2000.0, 1_000_000,
                     candidate.MANIFEST_MODEL_MAX_BYTES + 1, None):
            entry = manifest_entry("base")
            entry["max_bytes"] = size
            self.assertFalse(candidate.verified_manifest_entry("base", entry),
                             size)
        entry = manifest_entry("base",
                               size=candidate.MANIFEST_MODEL_MAX_BYTES)
        self.assertTrue(candidate.verified_manifest_entry("base", entry))

    def test_the_remote_limit_and_the_manifest_bound_stay_distinct(self):
        self.assertEqual(candidate.REMOTE_LIMIT_BYTES, 4_100_000_000)
        self.assertEqual(candidate.MANIFEST_MODEL_MAX_BYTES, 4_200_000_000)
        self.assertNotEqual(candidate.REMOTE_LIMIT_BYTES,
                            candidate.MANIFEST_MODEL_MAX_BYTES)

    def test_the_merge_keeps_only_verified_entries_in_order(self):
        saved = {"base": manifest_entry("base"),
                 "tiny": manifest_entry("tiny"),
                 "medium": manifest_entry("medium")}
        self.assertEqual(candidate.verified_manifest_catalog(saved),
                         {"base": manifest_entry("base"),
                          "medium": manifest_entry("medium")})

    def test_a_non_mapping_manifest_contributes_nothing(self):
        self.assertEqual(candidate.verified_manifest_catalog("nonsense"), {})
        self.assertEqual(candidate.verified_manifest_catalog(None), {})


class RefreshContractTests(unittest.TestCase):
    """The frozen refresh_online metadata filter and result decision."""

    def test_only_non_curated_entries_are_remembered(self):
        self.assertEqual(candidate.refresh_metadata(
            {"tiny": {}, "base": {}, "medium": {}}),
            {"base": {}, "medium": {}})

    def test_an_empty_result_leaves_the_catalog_untouched(self):
        self.assertEqual(candidate.refresh_outcome([]), [])
        self.assertEqual(candidate.refresh_outcome(None), [])
        self.assertEqual(candidate.refresh_outcome([{"id": "base"}]),
                         [{"id": "base"}])


class GuardChainContractTests(unittest.TestCase):
    """Every frozen guard chain, in its frozen order."""

    def test_the_path_entry_guard_is_its_own_message(self):
        self.assertEqual(candidate.entry_refusal("telepathy",
                                                 candidate.CATALOG),
                         candidate.UNKNOWN_MODEL_REFUSAL)
        self.assertIsNone(candidate.entry_refusal("tiny",
                                                  candidate.CATALOG))

    def test_the_download_entry_guard_is_a_distinct_message(self):
        self.assertEqual(candidate.download_entry_refusal("telepathy",
                                                          candidate.CATALOG),
                         candidate.UNKNOWN_ENTRY_REFUSAL)
        self.assertNotEqual(candidate.UNKNOWN_ENTRY_REFUSAL,
                            candidate.UNKNOWN_MODEL_REFUSAL)

    def test_the_download_guards_come_in_the_frozen_order(self):
        self.assertEqual(candidate.download_guard_chain(
            "telepathy", candidate.CATALOG, already_installed=False),
            candidate.UNKNOWN_ENTRY_REFUSAL)
        self.assertEqual(candidate.download_guard_chain(
            "tiny", candidate.CATALOG, already_installed=True),
            candidate.ALREADY_INSTALLED_REFUSAL)
        self.assertIsNone(candidate.download_guard_chain(
            "tiny", candidate.CATALOG, already_installed=False))

    def test_add_local_decides_the_entry_before_the_size(self):
        self.assertEqual(candidate.add_local_guard_chain(
            "telepathy", candidate.CATALOG, False, 10),
            candidate.UNKNOWN_MODEL_REFUSAL)
        self.assertEqual(candidate.add_local_guard_chain(
            "tiny", candidate.CATALOG, True, 10),
            candidate.INVALID_LOCAL_SIZE_REFUSAL)
        self.assertEqual(candidate.add_local_guard_chain(
            "tiny", candidate.CATALOG, False,
            candidate.CATALOG["tiny"]["max_bytes"] + 1),
            candidate.INVALID_LOCAL_SIZE_REFUSAL)
        self.assertIsNone(candidate.add_local_guard_chain(
            "tiny", candidate.CATALOG, False, 10))

    def test_the_copy_cap_is_strict(self):
        limit = candidate.CATALOG["tiny"]["max_bytes"]
        self.assertEqual(candidate.copy_size_refusal(limit + 1, limit),
                         candidate.SIZE_LIMIT_REFUSAL)
        self.assertIsNone(candidate.copy_size_refusal(limit, limit))

    def test_a_digest_mismatch_refuses_the_model(self):
        self.assertEqual(candidate.digest_refusal("a" * 64, "b" * 64),
                         candidate.SHA_MISMATCH_REFUSAL)
        self.assertIsNone(candidate.digest_refusal("a" * 64, "a" * 64))

    def test_the_remove_guard_order_is_entry_then_symlink(self):
        self.assertEqual(candidate.remove_guard_chain(
            "telepathy", candidate.CATALOG, True),
            candidate.UNKNOWN_MODEL_REFUSAL)
        self.assertEqual(candidate.remove_guard_chain(
            "tiny", candidate.CATALOG, True),
            candidate.SYMLINK_REFUSAL)
        self.assertIsNone(candidate.remove_guard_chain(
            "tiny", candidate.CATALOG, False))


class DownloadDecisionContractTests(unittest.TestCase):
    """The frozen redirect, Content-Length and streaming decisions."""

    def test_only_an_https_redirect_is_accepted(self):
        self.assertIsNone(candidate.download_redirect_refusal(
            "https://cdn.example.com/ggml-tiny.bin"))
        for url in ("http://cdn.example.com/x", "file:///etc/passwd",
                    "ftp://host/x"):
            self.assertEqual(candidate.download_redirect_refusal(url),
                             candidate.INSECURE_REDIRECT_REFUSAL)

    def test_a_plausible_length_is_the_only_one_reported(self):
        limit = candidate.CATALOG["tiny"]["max_bytes"]
        self.assertEqual(candidate.expected_download_length("12345", limit),
                         12345)
        self.assertIsNone(candidate.expected_download_length(None, limit))
        self.assertIsNone(candidate.expected_download_length("abc", limit))
        self.assertIsNone(candidate.expected_download_length("0", limit))
        self.assertIsNone(candidate.expected_download_length("-1", limit))
        self.assertIsNone(candidate.expected_download_length(
            str(limit + 1), limit))
        self.assertEqual(candidate.expected_download_length(str(limit),
                                                            limit), limit)

    def test_the_download_cap_is_strict(self):
        limit = candidate.CATALOG["tiny"]["max_bytes"]
        self.assertEqual(candidate.download_size_refusal(limit + 1, limit),
                         candidate.DOWNLOAD_SIZE_REFUSAL)
        self.assertIsNone(candidate.download_size_refusal(limit, limit))


class StatusShapeContractTests(unittest.TestCase):
    """The frozen installed() report and capability() shape."""

    def test_the_installed_report_is_the_frozen_shape(self):
        rows = candidate.installed_models(
            candidate.CATALOG, "/models", lambda key: key == "tiny")
        self.assertEqual([row["id"] for row in rows], ["tiny", "small"])
        self.assertEqual(rows[0]["path"], "/models/ggml-tiny.bin")
        self.assertEqual(rows[0]["installed"], True)
        self.assertEqual(rows[1]["installed"], False)
        self.assertEqual(list(rows[0]), ["id", "name", "size_mb", "path",
                                         "installed"])

    def test_the_path_join_is_purely_lexical(self):
        self.assertEqual(candidate.model_file_path("/models", "ggml-tiny.bin"),
                         "/models/ggml-tiny.bin")
        # The join is lexical, exactly like the frozen `self.root /
        # filename`: no normalization, no resolution and no escaping check
        # happens here — that half belongs to the live market.
        self.assertEqual(candidate.model_file_path("/models", ".."),
                         "/models/..")
        self.assertEqual(candidate.model_file_path("/models", "x/../y"),
                         "/models/x/../y")

    def test_the_capability_report_is_the_frozen_shape(self):
        report = candidate.capability_report("devices", "speech",
                                             [{"source": "en"}],
                                             [{"id": "tiny"}])
        self.assertEqual(list(report), list(candidate.CAPABILITY_KEYS))
        self.assertEqual(report["argos_pairs"], [{"source": "en"}])


class RemoteListingContractTests(unittest.TestCase):
    """The frozen remote-listing validator."""

    def test_a_canonical_row_is_derived_the_frozen_way(self):
        catalog = candidate.parse_remote_catalog(
            [listing_row("base", 145_000_000, good_oid())])
        row = catalog["base"]
        self.assertEqual(row["name"],
                         "Whisper Base multilingual")
        self.assertEqual(row["size_mb"], 145)
        self.assertEqual(row["backend"], candidate.REMOTE_BACKEND)
        self.assertEqual(row["url"],
                         candidate.UPSTREAM_BASE + "ggml-base.bin")
        self.assertEqual(row["sha256"], good_oid())
        self.assertEqual(row["filename"], "ggml-base.bin")
        self.assertEqual(row["max_bytes"], max(145_000_000 + 1024,
                                               145_000_000 * 101 // 100))
        self.assertEqual(row["quality"], "balanced")
        self.assertEqual(row["source"], candidate.REMOTE_SOURCE)

    def test_a_quality_label_marks_the_large_and_medium_rows(self):
        catalog = candidate.parse_remote_catalog(
            [listing_row("large-v3-turbo", 1_600_000_000, good_oid()),
             listing_row("medium", 1_500_000_000, good_oid()),
             listing_row("base", 145_000_000, good_oid())])
        self.assertEqual(catalog["large-v3-turbo"]["quality"], "high")
        self.assertEqual(catalog["medium"]["quality"], "high")
        self.assertEqual(catalog["base"]["quality"], "balanced")

    def test_a_non_list_or_oversized_listing_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.parse_remote_catalog("nonsense")
        self.assertEqual(str(caught.exception),
                         candidate.REMOTE_LISTING_REFUSAL)
        with self.assertRaises(ValueError):
            candidate.parse_remote_catalog(
                [listing_row("base", 145_000_000, good_oid())
                 for _ in range(601)])

    def test_a_non_canonical_path_is_skipped(self):
        catalog = candidate.parse_remote_catalog([
            {"path": "ggml-base.safetensors", "size": 145_000_000,
             "lfs": {"oid": "sha256:" + good_oid()}},
            {"path": "README.md", "size": 145_000_000,
             "lfs": {"oid": "sha256:" + good_oid()}},
            {"path": 5, "size": 145_000_000,
             "lfs": {"oid": "sha256:" + good_oid()}},
            "not a row",
            {}])
        self.assertEqual(catalog, {})

    def test_an_unlisted_name_is_skipped(self):
        self.assertEqual(candidate.parse_remote_catalog(
            [listing_row("telepathy", 145_000_000, good_oid())]), {})

    def test_a_bad_lfs_hash_is_skipped(self):
        catalog = candidate.parse_remote_catalog([
            {"path": "ggml-base.bin", "size": 145_000_000,
             "lfs": {"oid": "z" * 64}},
            {"path": "ggml-base.bin", "size": 145_000_000, "lfs": {}},
            {"path": "ggml-base.bin", "size": 145_000_000,
             "lfs": "nonsense"}])
        self.assertEqual(catalog, {})

    def test_a_size_outside_the_frozen_range_is_skipped(self):
        for size in (True, "145", 999_999, candidate.REMOTE_LIMIT_BYTES + 1,
                     145.0, None):
            self.assertEqual(candidate.parse_remote_catalog(
                [{"path": "ggml-base.bin", "size": size,
                  "lfs": {"oid": "sha256:" + good_oid()}}]), {}, size)
        self.assertIn("base", candidate.parse_remote_catalog(
            [{"path": "ggml-base.bin", "size": 1_000_000,
              "lfs": {"oid": "sha256:" + good_oid()}}]))

    def test_the_query_filter_is_bounded_and_case_insensitive(self):
        rows = [listing_row("large-v3", 3_100_000_000, good_oid()),
                listing_row("base", 145_000_000, good_oid())]
        self.assertEqual(sorted(candidate.parse_remote_catalog(
            rows, "LARGE")), ["large-v3"])
        self.assertEqual(sorted(candidate.parse_remote_catalog(
            rows, "  large  ")), ["large-v3"])
        self.assertEqual(candidate.parse_remote_catalog(rows, "x" * 200), {})

    def test_at_most_the_frozen_number_of_entries_is_read(self):
        rows = [listing_row("base", 145_000_000, good_oid())
                for _ in range(candidate.MAX_REMOTE_ENTRIES)]
        self.assertIn("base", candidate.parse_remote_catalog(rows))
        with self.assertRaises(ValueError):
            candidate.parse_remote_catalog(
                rows + [listing_row("base", 145_000_000, good_oid())])

    def test_the_index_guards_are_two_distinct_bounds(self):
        self.assertEqual(candidate.remote_index_host_refusal(
            "https://evil.example.com/api"),
            candidate.REMOTE_HOST_REFUSAL)
        self.assertIsNone(candidate.remote_index_host_refusal(
            candidate.UPSTREAM_API))
        self.assertEqual(candidate.remote_index_length_refusal(
            candidate.REMOTE_INDEX_MAX_BYTES + 1),
            candidate.REMOTE_LENGTH_REFUSAL)
        self.assertEqual(candidate.remote_index_length_refusal("0"), None)
        self.assertEqual(candidate.remote_index_size_refusal(
            candidate.REMOTE_INDEX_MAX_BYTES + 1),
            candidate.REMOTE_SIZE_REFUSAL)
        self.assertNotEqual(candidate.REMOTE_LENGTH_REFUSAL,
                            candidate.REMOTE_SIZE_REFUSAL)


class ArgosContractTests(unittest.TestCase):
    """The frozen Argos decisions."""

    def test_only_the_frozen_languages_may_be_installed(self):
        self.assertIsNone(candidate.argos_pair_refusal("de", "en"))
        for source, target in (("fr", "en"), ("en", "en"), ("de", "de"),
                               ("", "en")):
            self.assertEqual(candidate.argos_pair_refusal(source, target),
                             candidate.INVALID_ARGOS_PAIR_REFUSAL)

    def test_an_unavailable_package_is_refused(self):
        self.assertEqual(candidate.argos_lookup_refusal(None),
                         candidate.ARGOS_UNAVAILABLE_REFUSAL)
        self.assertIsNone(candidate.argos_lookup_refusal(
            SimpleNamespace(from_code="de", to_code="en")))

    def test_the_pair_label_is_the_frozen_one(self):
        self.assertEqual(candidate.argos_pair_label("de", "en"),
                         "de -> en")

    def test_the_available_filter_keeps_only_translate_packages(self):
        first = package_row("de", "en", version="1.2")
        second = package_row("tr", "en", version="2.0")
        entries = candidate.argos_available_entries([
            first,
            package_row("fr", "en"),
            package_row("en", "en"),
            package_row("de", "tr", kind="ctranslate2"),
            second,
        ])
        self.assertEqual(entries, [
            {"source": "de", "target": "en", "version": "1.2",
             "name": str(first)},
            {"source": "tr", "target": "en", "version": "2.0",
             "name": str(second)},
        ])

    def test_the_installed_filter_is_deliberately_different(self):
        rows = candidate.argos_installed_entries([
            package_row("de", "en"),
            package_row("fr", "en"),
            package_row("en", "en", path="/home/owner/x"),
        ])
        self.assertEqual([row["source"] for row in rows],
                         ["de", "en"])
        self.assertEqual([row["target"] for row in rows], ["en", "en"])
        self.assertIn("path", rows[0])
        self.assertNotIn("version", rows[0])

    def test_an_ambiguous_removal_is_refused(self):
        self.assertEqual(candidate.argos_single_package_refusal(0),
                         candidate.ARGOS_ONE_PACKAGE_REFUSAL)
        self.assertEqual(candidate.argos_single_package_refusal(2),
                         candidate.ARGOS_ONE_PACKAGE_REFUSAL)
        self.assertIsNone(candidate.argos_single_package_refusal(1))

    def test_a_package_outside_home_is_never_uninstalled(self):
        self.assertEqual(candidate.argos_home_refusal(
            "/opt/argos/de_en", "/home/owner"),
            candidate.ARGOS_HOME_REFUSAL)
        self.assertIsNone(candidate.argos_home_refusal(
            "/home/owner/.local/argos/de_en", "/home/owner"))

    def test_the_remove_guard_order_is_count_then_home(self):
        self.assertEqual(candidate.argos_remove_guard_chain(
            0, "/home/owner/x", "/home/owner"),
            candidate.ARGOS_ONE_PACKAGE_REFUSAL)
        self.assertEqual(candidate.argos_remove_guard_chain(
            1, "/opt/x", "/home/owner"),
            candidate.ARGOS_HOME_REFUSAL)
        self.assertIsNone(candidate.argos_remove_guard_chain(
            1, "/home/owner/x", "/home/owner"))


# ---------------------------------------------------------------------------
# 2. Parity tests: the same synthetic input to frozen blob and candidate.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenCatalogParityTests(unittest.TestCase):
    """The frozen CATALOG and ALLOWED/BASE/LIMIT tables."""

    def test_the_catalogs_are_identical(self):
        frozen = FROZEN["model_market"]
        self.assertEqual(candidate.CATALOG, frozen.CATALOG)

    def test_the_companion_tables_are_identical(self):
        frozen = FROZEN["online_models"]
        self.assertEqual(candidate.ALLOWED_MODELS, frozen.ALLOWED)
        self.assertEqual(candidate.UPSTREAM_BASE, frozen.BASE)
        self.assertEqual(candidate.UPSTREAM_API, frozen.API)
        self.assertEqual(candidate.REMOTE_LIMIT_BYTES, frozen.LIMIT)


@skip_unless_frozen
class FrozenRemoteListingParityTests(unittest.TestCase):
    """online_models.parse_remote_catalog, row for row."""

    def test_randomized_listings_match_the_frozen_parser(self):
        frozen = FROZEN["online_models"]
        rng = random.Random(37)
        names = list(candidate.ALLOWED_MODELS) + ["telepathy", "tiny",
                                                  "small", "x" * 50]
        paths = [f"ggml-{name}.bin" for name in names] + [
            "ggml-.bin", "ggml-base.safetensors", "ggml-" + "a" * 46 + ".bin",
            "ggml-" + "A" * 5 + ".bin", "README.md"]
        oids = [good_oid(), "z" * 64, "a" * 63, "", "sha256:" + good_oid(),
                "A" * 64]
        sizes = [1_000_000, 999_999, 145_000_000, 4_100_000_000,
                 4_100_000_001, True, "145", None, 145.0]
        for _ in range(120):
            rows = []
            for _ in range(rng.randint(0, 8)):
                row = {"path": rng.choice(paths), "size": rng.choice(sizes),
                       "lfs": {"oid": rng.choice(oids)}}
                if rng.choice([True, False]):
                    row["lfs"] = rng.choice([row["lfs"], "nonsense", {}])
                rows.append(row)
            if rng.choice([True, False]):
                rows.append("not a row")
            query = rng.choice(["", "large", "base", "TURBO", " " * 3,
                                "x" * 200])
            try:
                expected = frozen.parse_remote_catalog(rows, query)
            except ValueError as exc:
                expected = ("raised", str(exc))
            try:
                found = candidate.parse_remote_catalog(rows, query)
            except ValueError as exc:
                found = ("raised", str(exc))
            self.assertEqual(found, expected, (rows, query))

    def test_the_entry_count_bound_matches_the_frozen_one(self):
        frozen = FROZEN["online_models"]
        for count in (600, 601):
            rows = [listing_row("base", 145_000_000, good_oid())
                    for _ in range(count)]
            try:
                expected = frozen.parse_remote_catalog(rows)
            except ValueError as exc:
                expected = ("raised", str(exc))
            try:
                found = candidate.parse_remote_catalog(rows)
            except ValueError as exc:
                found = ("raised", str(exc))
            self.assertEqual(found, expected, count)


@skip_unless_frozen
class FrozenManifestPredicateParityTests(unittest.TestCase):
    """The frozen verified-entry predicate, executed from its own source."""

    def test_randomized_entries_match_the_frozen_predicate(self):
        frozen_online = FROZEN["online_models"]
        source = frozen_model_market_source()
        anchor = "for key, desc in saved.items():"
        self.assertIn(anchor, source)
        tree = ast.parse(source)
        predicate = None
        for node in ast.walk(tree):
            if isinstance(node, ast.If):
                segment = ast.get_source_segment(source, node.test)
                if segment and "key in ALLOWED" in segment:
                    predicate = segment
        self.assertIsNotNone(predicate)
        # The frozen `if` test spans several source lines; the only
        # normalization is whitespace, so the expression itself is verbatim.
        frozen_predicate = eval(
            "lambda key, desc: " + " ".join(predicate.split()),
            {"ALLOWED": frozen_online.ALLOWED, "BASE": frozen_online.BASE,
             "re": re})
        rng = random.Random(41)
        keys = list(candidate.ALLOWED_MODELS) + ["tiny", "telepathy", "base"]
        for _ in range(150):
            key = rng.choice(keys)
            desc = rng.choice([
                manifest_entry(key),
                manifest_entry(key, size=rng.choice(
                    [1_000_000, 1_000_001, 4_200_000_000, 4_200_000_001,
                     True, "x", None, 2.5])),
                {"filename": "wrong.bin", **manifest_entry(key)},
                {"url": "https://evil/x", **manifest_entry(key)},
                {"sha256": "z" * 64, **manifest_entry(key)},
                "not a dict",
            ])
            if isinstance(desc, dict) and rng.choice([True, False]):
                desc.pop(rng.choice(["filename", "url", "sha256",
                                     "max_bytes"]), None)
            self.assertEqual(candidate.verified_manifest_entry(key, desc),
                             bool(frozen_predicate(key, desc)), (key, desc))

    def test_the_frozen_manifest_guard_conjunction_is_reproduced(self):
        source = frozen_model_market_source()
        for line in ("if self.manifest.is_file() and not "
                     "self.manifest.is_symlink():",
                     "if self.manifest.stat().st_size <= 80_000:"):
            self.assertIn(line, source, line)
        self.assertEqual(candidate.MANIFEST_MAX_BYTES, 80_000)


@skip_unless_frozen
class FrozenArgosFilterParityTests(unittest.TestCase):
    """The two frozen Argos list filters, executed from their own source."""

    def _frozen_filter(self, anchor, keyword):
        """One frozen list comprehension, executed from the blob source.

        The comprehension's own live iterable (``package
        .get_installed_packages()``) is replaced by the caller-supplied list,
        which is the ONLY substitution: the filter itself is the frozen
        source text, executed verbatim.
        """
        source = frozen_model_market_source()
        tree = ast.parse(source)
        found = None
        for node in ast.walk(tree):
            if isinstance(node, ast.Return) and isinstance(node.value,
                                                           ast.ListComp):
                segment = ast.get_source_segment(source, node.value)
                if segment and keyword in segment:
                    found = segment
        self.assertIsNotNone(found, anchor)
        found = found.replace("package.get_installed_packages()", "found")
        return found

    def test_the_available_filter_matches_the_frozen_one(self):
        expression = self._frozen_filter("available",
                                         "package_version")
        frozen_filter = eval("lambda found: " + expression, {})
        rng = random.Random(43)
        languages = ["de", "en", "tr", "fr", ""]
        for _ in range(80):
            rows = [package_row(rng.choice(languages), rng.choice(languages),
                                version=rng.choice(["1.0", "", None]),
                                kind=rng.choice(["translate", "ctranslate2"]))
                    for _ in range(rng.randint(0, 6))]
            self.assertEqual(candidate.argos_available_entries(rows),
                             frozen_filter(rows), rows)

    def test_the_installed_filter_matches_the_frozen_one(self):
        expression = self._frozen_filter("installed", "package_path")
        frozen_filter = eval("lambda found: " + expression, {})
        rng = random.Random(47)
        languages = ["de", "en", "tr", "fr", ""]
        for _ in range(80):
            rows = [package_row(rng.choice(languages), rng.choice(languages),
                                version=rng.choice(["1.0", None]),
                                path=rng.choice(["/home/owner/x", "/opt/y"]))
                    for _ in range(rng.randint(0, 6))]
            self.assertEqual(candidate.argos_installed_entries(rows),
                             frozen_filter(rows), rows)


@skip_unless_frozen
class FrozenQuoteTests(unittest.TestCase):
    """Every verbatim frozen line the composition claims to mirror."""

    def test_the_quoted_lines_exist_in_their_frozen_blobs(self):
        for name, lines in FROZEN_LINES.items():
            text = frozen_source_of(name)
            for line in lines:
                self.assertIn(line, text, f"{name}: {line!r}")

    def test_the_two_entry_refusals_are_distinct_in_the_frozen_source(self):
        source = frozen_model_market_source()
        self.assertIn('raise ModelError("Unknown curated/verified model")',
                      source)
        self.assertIn('raise ModelError("Unknown model catalog entry")',
                      source)

    def test_the_guard_orders_are_the_frozen_source_orders(self):
        source = frozen_model_market_source()
        # In the frozen source the entry guard is the `self._path(key)` call
        # whose message lives in `_path`; the ORDER of that call against the
        # later guard is what this surface reproduces.
        add_local = source[source.index("def add_local"):source.index(
            "def _copy_verified")]
        self.assertLess(add_local.index("self._path(key)"),
                        add_local.index("Invalid Whisper model size"))
        download = source[source.index("def download"):source.index(
            "def remove")]
        self.assertLess(download.index("Unknown model catalog entry"),
                        download.index("This model is already installed"))
        self.assertLess(download.index("This model is already installed"),
                        download.index("urlopen"))
        remove = source[source.index("def remove"):source.index(
            "def capability")]
        self.assertLess(remove.index("self._path(key)"),
                        remove.index("Refusing to follow model symlink"))
        self.assertLess(source.index("Expected exactly one installed Argos"),
                        source.index("Refusing to uninstall Argos package "
                                     "outside"))


# ---------------------------------------------------------------------------
# 3. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is invented, downloaded or silently claimed."""

    def test_the_candidate_imports_the_standard_library_only(self):
        allowed = {"__future__", "re", "pathlib"}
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
        source = Path(candidate.__file__).read_text(encoding="utf-8")
        lines = source.splitlines()
        code = "\n".join(line for line in lines
                         if not line.lstrip().startswith(("*", "#"))
                         and "``" not in line)
        for marker in ("source/installed-package", "git cat-file",
                       "importlib", "urllib", "hashlib", "urlopen"):
            self.assertNotIn(marker, code, marker)
        self.assertNotIn("source/installed-package",
                         candidate.__file__.replace("\\", "/"))

    def test_no_filesystem_network_or_subprocess_call_exists(self):
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        forbidden = {"system", "popen", "run", "stat", "expanduser", "home",
                     "mkdir", "unlink", "write_text", "read_text",
                     "is_file", "is_symlink", "glob", "getenv", "environ",
                     "open", "urlopen", "Request", "geteuid",
                     "snapshot_download", "sha256", "install_from_path",
                     "get_available_packages", "get_installed_packages",
                     "update_package_index", "uninstall", "download"}
        called = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(
                    node.func, "id", None)
                if name:
                    called.add(name)
        self.assertFalse(called & forbidden, sorted(called & forbidden))

    def test_no_third_curated_model_is_invented(self):
        self.assertEqual(sorted(candidate.CATALOG), ["small", "tiny"])
        for key, desc in candidate.CATALOG.items():
            self.assertEqual(desc["filename"], candidate.model_filename(key))

    def test_no_wider_size_bound_is_invented(self):
        self.assertEqual(candidate.MANIFEST_MAX_BYTES, 80_000)
        self.assertEqual(candidate.MANIFEST_MODEL_MAX_BYTES, 4_200_000_000)
        self.assertEqual(candidate.REMOTE_LIMIT_BYTES, 4_100_000_000)
        self.assertEqual(candidate.REMOTE_INDEX_MAX_BYTES, 2_000_000)
        self.assertEqual(candidate.COPY_CHUNK_BYTES, 1024 * 1024)
        self.assertEqual(candidate.DOWNLOAD_CHUNK_BYTES, 256 * 1024)

    def test_no_extra_argos_language_is_invented(self):
        self.assertEqual(candidate.ARGOS_LANGUAGES, ("de", "en", "tr"))
        pairs = candidate.argos_available_entries(
            [package_row(source, target)
             for source in ("de", "en", "tr", "fr")
             for target in ("de", "en", "tr", "fr")])
        self.assertEqual(sorted((row["source"], row["target"])
                                for row in pairs),
                         [("de", "en"), ("de", "tr"), ("en", "de"),
                          ("en", "tr"), ("tr", "de"), ("tr", "en")])
        self.assertNotIn("fr", [row["source"] for row in pairs] +
                         [row["target"] for row in pairs])

    def test_no_auto_download_or_background_refresh_is_reproduced(self):
        # The frozen ACTION names (the live market's methods) are absent;
        # what this module carries are their pure decision halves, named as
        # decisions and refusals rather than as actions.
        for name in dir(candidate):
            self.assertNotIn(name, ("download", "install", "refresh_online",
                                    "search_official_models", "argos_install",
                                    "argos_remove", "add_local", "remove",
                                    "capability", "installed"), name)
        self.assertTrue(candidate.refresh_outcome([]) == [])
        self.assertEqual(candidate.download_entry_refusal("x", {}),
                         candidate.UNKNOWN_ENTRY_REFUSAL)

    def test_the_two_entry_refusals_stay_distinct(self):
        self.assertNotEqual(candidate.UNKNOWN_MODEL_REFUSAL,
                            candidate.UNKNOWN_ENTRY_REFUSAL)
        self.assertNotEqual(candidate.SIZE_LIMIT_REFUSAL,
                            candidate.DOWNLOAD_SIZE_REFUSAL)
        self.assertNotEqual(candidate.REMOTE_LENGTH_REFUSAL,
                            candidate.REMOTE_SIZE_REFUSAL)


if __name__ == "__main__":
    unittest.main()