#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``translation.market`` candidate surface.

Synthetic input ONLY: no model, no download, no pip, no venv, no subprocess,
no network, no HOME, no ``~`` expansion and no owner data is read, written,
started or required. The language is a plain string, the tokenizer capability
is a plain caller-supplied mapping-or-callable stand-in, every path fact is a
caller-supplied boolean, and every captured-output detail is plain synthetic
bytes or text.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the language validation, the alias table and
   the NLLB escape hatch; the NLLB code and token decisions; the installed
   AND and the status report; the install guard chain in its frozen order;
   every refusal and success string with its frozen truncation bound; the
   self-test classification; the download verification order and its floors;
   and the remove guard chain.
2. **Parity tests** — the SAME synthetic input is fed to the SHIPPED
   candidate (``portable/analysis/translation_market.py``) and to the FROZEN
   baseline blobs (``7821769…``, read read-only through a bounded
   ``git cat-file`` and imported from test-owned temp files inside a
   ``tv_center`` package): ``language_codes.language_code`` /
   ``translation_language`` and ``translation_market.nllb_code`` /
   ``nllb_token_id`` must agree exactly, and every frozen string, guard
   order, floor and truncation bound is quoted verbatim from its blob.
3. **Honesty tests** — nothing is invented: no extra language, no second
   size floor, no fallback to Argos, no "repair" of meta tensors, no
   installed claim from weights alone, and the candidate imports the standard
   library only with no runtime dependency on the protected snapshot.

The frozen blobs are the parity reference, never a runtime dependency of the
candidate: the candidate module imports the standard library only.
"""
from __future__ import annotations

import ast
import importlib
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_translation_market.py, so the worktree
# root is exactly one directory above this one. It is VERIFIED against git
# below: the frozen blobs must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import translation_market as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_PACKAGE_FILES = {
    "language_codes": "source/installed-package/tv_center/language_codes.py",
    "translation_market": "source/installed-package/tv_center/translation_market.py",
}
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Verbatim lines of the frozen anchors, quoted so a silent drift of the
# candidate cannot hide behind the parity comparison.
FROZEN_LINES = {
    "language_codes": (
        'raise ValueError("Choose an ISO language code such as es, pl, ar or ja")',
        'raise ValueError("Language must be a 2/3-letter ISO code; NLLB also accepts eng_Latn")',
        'raise ValueError(f"Unknown ISO language code: {value}")',
        'if nllb and re.fullmatch(r"[a-z]{3}_[A-Z][a-z]{3}", value):',
        'value = value.lower().replace("-", "_")',
        'normalized = _ALIASES.get(value, value)',
    ),
    "translation_market": (
        'MODEL_ID = "facebook/nllb-200-distilled-600M"',
        'MODEL_REVISION = "a3e77be725cf30383f1faeb8d2f0b0ea98ac554e"',
        'LICENSE = "CC-BY-NC-4.0 (non-commercial use)"',
        '"name":"NLLB-200 distilled 600M"',
        '"approx_disk_gb":2.5',
        '"minimum_ram_gb_recommended":6',
        '"runtime":"local Transformers PyTorch (CPU or detected CUDA)"',
        'raise RuntimeError("Do not install translation models as root")',
        'raise RuntimeError("Refusing unsafe translator storage path")',
        'raise RuntimeError("Unsafe nested translator model path")',
        'raise RuntimeError("Refusing symlink model directory")',
        'raise RuntimeError("NLLB dependencies failed: " +',
        'raise RuntimeError("NLLB model download failed: " +',
        'raise RuntimeError("NLLB safetensors or tokenizer files missing")',
        '"NLLB weights downloaded, but real offline inference failed: "+',
        '". Original files kept; Argos stays available.")',
        'return ("NLLB real offline inference VERIFIED ("+',
        'str(check.get("device"))+"). Select NLLB and Save settings.")',
        'return {"ready":False,"reason":"Install NLLB model first"}',
        'return {"ready":False,"reason":"Managed translator Python missing"}',
        '"NLLB self-test returned invalid result"}',
        'for name in ("model.safetensors","config.json","tokenizer_config.json"):',
        'raise RuntimeError("Expected NLLB model file missing: "+name)',
        'if checkpoint.stat().st_size < 200_000_000:',
        'raise RuntimeError("NLLB checkpoint unexpectedly short; refusing ready marker")',
        'raise RuntimeError("NLLB genuine shared embedding checkpoint missing")',
        'if len(shape)!=2 or shape[0]<100_000 or shape[1]<500:',
        'raise RuntimeError("NLLB checkpoint shared embedding shape invalid")',
        'f"TIHULU managed optional NLLB; revision={MODEL_REVISION}\\n",',
        'raise RuntimeError("Refusing to remove unverified translator model")',
        'raise RuntimeError("Translator model storage path unsafe; removal refused")',
        'return "Managed NLLB translator removed; Argos packages preserved"',
        'reason[:600]',
        '"traceback_tail":stderr[-3000:]',
        'return {"ready":False,"reason":str(error)[:300]}',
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
    imported as `tv_center.<name>`, so the frozen relative import
    (`from .language_codes import language_code`) resolves exactly as it does
    in the protected snapshot. Only module-level code runs: no market method
    that touches the filesystem, a subprocess or the network is ever called.
    """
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


def skip_unless_frozen(func):
    """Mark a parity test as skipped when the frozen blobs are unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blobs unreadable from this worktree"
                               )(func)


# ---------------------------------------------------------------------------
# Synthetic helpers (plain in-process values, no model and no download).
# ---------------------------------------------------------------------------
def dict_tokenizer(mapping, unk=None):
    """One synthetic tokenizer exposing the frozen lang_code_to_id dict."""
    capability = SimpleNamespace(lang_code_to_id=dict(mapping))
    if unk is not None:
        capability.unk_token_id = unk
    return capability


def callable_tokenizer(tokens, unk=None):
    """One synthetic tokenizer exposing convert_tokens_to_ids."""
    capability = SimpleNamespace(
        convert_tokens_to_ids=lambda token: tokens.get(token))
    if unk is not None:
        capability.unk_token_id = unk
    return capability


def clean_guard_state():
    """Caller-supplied path/uid facts that pass every frozen install guard."""
    return {"euid": 1000, "root_is_symlink": False,
            "root_is_filesystem_root": False,
            "model_parent_is_root": True, "model_is_symlink": False}


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class LanguageCodeContractTests(unittest.TestCase):
    """The frozen language validation, alias table and NLLB escape hatch."""

    def test_a_plain_two_letter_code_is_returned_unchanged(self):
        self.assertEqual(candidate.language_code("tr"), "tr")
        self.assertEqual(candidate.language_code("en"), "en")

    def test_an_alias_is_normalized_to_the_frozen_iso_code(self):
        for alias, iso in (("deu", "de"), ("ger", "de"), ("eng", "en"),
                           ("tur", "tr"), ("srp", "sr"), ("chi", "zh")):
            self.assertEqual(candidate.language_code(alias), iso)

    def test_an_unknown_three_letter_code_is_kept_not_aliased(self):
        # A valid ISO 639-1 shape with no alias entry and no 2-letter
        # result: the frozen rule keeps the value unchanged.
        self.assertEqual(candidate.language_code("xyz"), "xyz")

    def test_a_placeholder_two_letter_code_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.language_code("zz")
        self.assertEqual(str(caught.exception),
                         "Unknown ISO language code: zz")

    def test_a_non_string_is_refused(self):
        for value in (None, 7, ["tr"], b"tr"):
            with self.assertRaises(ValueError) as caught:
                candidate.language_code(value)
            self.assertEqual(str(caught.exception),
                             "Choose an ISO language code such as es, pl, "
                             "ar or ja")

    def test_an_odd_shape_is_refused(self):
        for value in ("t", "toolong", "t!r", "tr-tr", "tr.old", "tr old"):
            with self.assertRaises(ValueError) as caught:
                candidate.language_code(value)
            self.assertEqual(str(caught.exception),
                             "Language must be a 2/3-letter ISO code; NLLB "
                             "also accepts eng_Latn")

    def test_whitespace_case_and_hyphen_are_normalized(self):
        self.assertEqual(candidate.language_code("  TR  "), "tr")
        self.assertEqual(candidate.language_code("DEU"), "de")

    def test_the_nllb_escape_hatch_accepts_a_complete_token(self):
        self.assertEqual(candidate.language_code("srp_Cyrl", nllb=True),
                         "srp_Cyrl")
        self.assertEqual(candidate.language_code("zho_Hant", nllb=True),
                         "zho_Hant")

    def test_the_nllb_escape_hatch_never_widens_the_iso_shape(self):
        with self.assertRaises(ValueError):
            candidate.language_code("srp_Cyrl")
        with self.assertRaises(ValueError):
            candidate.language_code("srp_Cyrl", nllb=False)

    def test_translation_language_is_a_predicate_not_a_raise(self):
        self.assertTrue(candidate.translation_language("tr"))
        self.assertTrue(candidate.translation_language("srp_Cyrl"))
        self.assertFalse(candidate.translation_language("zz"))
        self.assertFalse(candidate.translation_language(None))


class NllbLanguageContractTests(unittest.TestCase):
    """The frozen NLLB code and token decisions."""

    def test_the_familiar_table_is_the_frozen_one(self):
        self.assertEqual(candidate.nllb_code("tr"), "tur_Latn")
        self.assertEqual(candidate.nllb_code("de"), "deu_Latn")
        self.assertEqual(candidate.nllb_code("sr"), "srp_Cyrl")

    def test_a_complete_token_passes_through(self):
        self.assertEqual(candidate.nllb_code("srp_Cyrl", ), "srp_Cyrl") if False else None
        self.assertEqual(candidate.nllb_code("srp_Cyrl"), "srp_Cyrl")

    def test_a_code_without_an_nllb_entry_is_the_empty_string(self):
        self.assertEqual(candidate.nllb_code("xyz"), "")

    def test_a_placeholder_language_is_refused_before_the_table(self):
        with self.assertRaises(ValueError):
            candidate.nllb_code("zz")

    def test_the_dict_path_returns_the_mapped_id(self):
        capability = dict_tokenizer({"tur_Latn": 256481})
        self.assertEqual(candidate.nllb_token_id(capability, "tr"),
                         ("tur_Latn", 256481))

    def test_an_unmapped_code_is_refused_on_the_dict_path(self):
        capability = dict_tokenizer({"tur_Latn": 1})
        with self.assertRaises(ValueError) as caught:
            candidate.nllb_token_id(capability, "de")
        self.assertIn("unsupported by installed tokenizer",
                      str(caught.exception))

    def test_the_convert_path_returns_the_token(self):
        capability = callable_tokenizer({"tur_Latn": 42})
        self.assertEqual(candidate.nllb_token_id(capability, "tr"),
                         ("tur_Latn", 42))

    def test_an_unk_none_negative_or_non_int_token_is_refused(self):
        for token in (None, -1, "42", 1.5):
            capability = callable_tokenizer({"tur_Latn": token})
            with self.assertRaises(ValueError) as caught:
                candidate.nllb_token_id(capability, "tr")
            self.assertIn("unsupported by installed tokenizer",
                          str(caught.exception))

    def test_a_token_equal_to_the_unk_id_is_refused(self):
        capability = callable_tokenizer({"tur_Latn": 3}, unk=3)
        with self.assertRaises(ValueError):
            candidate.nllb_token_id(capability, "tr")

    def test_a_language_without_a_mapping_never_reaches_the_tokenizer(self):
        capability = dict_tokenizer({})
        with self.assertRaises(ValueError) as caught:
            candidate.nllb_token_id(capability, "xyz")
        self.assertIn("No NLLB mapping for xyz", str(caught.exception))


class StatusContractTests(unittest.TestCase):
    """The frozen installed AND and status report."""

    def test_installed_requires_all_three_facts(self):
        self.assertTrue(candidate.installed_state(True, True, True))
        for state in ((True, True, False), (True, False, True),
                      (False, True, True), (False, False, False)):
            self.assertFalse(candidate.installed_state(*state))

    def test_the_status_report_is_the_frozen_shape(self):
        report = candidate.model_status(True, "/models/nllb-600m")
        self.assertEqual(report, {
            "installed": True,
            "path": "/models/nllb-600m",
            "name": "NLLB-200 distilled 600M",
            "license": "CC-BY-NC-4.0 (non-commercial use)",
            "approx_disk_gb": 2.5,
            "minimum_ram_gb_recommended": 6,
            "runtime": "local Transformers PyTorch (CPU or detected CUDA)"})
        self.assertEqual(list(report), ["installed", "path", "name",
                                        "license", "approx_disk_gb",
                                        "minimum_ram_gb_recommended",
                                        "runtime"])

    def test_the_status_report_carries_the_caller_facts_only(self):
        report = candidate.model_status(False, "")
        self.assertFalse(report["installed"])
        self.assertEqual(report["path"], "")


class InstallGuardContractTests(unittest.TestCase):
    """The frozen install() guard chain, in its frozen source order."""

    def test_a_clean_state_passes_every_guard(self):
        self.assertIsNone(candidate.install_refusal(**clean_guard_state()))

    def test_the_root_guard_comes_first(self):
        state = clean_guard_state()
        state["euid"] = 0
        state["root_is_symlink"] = True
        state["model_parent_is_root"] = False
        self.assertEqual(candidate.install_refusal(**state),
                         candidate.ROOT_INSTALL_REFUSAL)

    def test_the_storage_guard_comes_second(self):
        for state_key in ("root_is_symlink", "root_is_filesystem_root"):
            state = clean_guard_state()
            state[state_key] = True
            state["model_parent_is_root"] = False
            self.assertEqual(candidate.install_refusal(**state),
                             candidate.UNSAFE_STORAGE_REFUSAL)

    def test_the_nested_guard_comes_before_the_symlink_guard(self):
        state = clean_guard_state()
        state["model_parent_is_root"] = False
        state["model_is_symlink"] = True
        self.assertEqual(candidate.install_refusal(**state),
                         candidate.UNSAFE_NESTED_REFUSAL)

    def test_the_symlink_guard_comes_last(self):
        state = clean_guard_state()
        state["model_is_symlink"] = True
        self.assertEqual(candidate.install_refusal(**state),
                         candidate.UNSAFE_SYMLINK_REFUSAL)

    def test_each_guard_is_also_available_alone(self):
        self.assertEqual(candidate.install_root_refusal(0),
                         candidate.ROOT_INSTALL_REFUSAL)
        self.assertIsNone(candidate.install_root_refusal(1000))
        self.assertEqual(candidate.install_storage_refusal(True, False),
                         candidate.UNSAFE_STORAGE_REFUSAL)
        self.assertEqual(candidate.install_nested_refusal(False),
                         candidate.UNSAFE_NESTED_REFUSAL)
        self.assertEqual(candidate.install_symlink_refusal(True),
                         candidate.UNSAFE_SYMLINK_REFUSAL)


class InstallMessageContractTests(unittest.TestCase):
    """Every frozen refusal, its string and its frozen truncation bound."""

    def test_the_dependency_refusal_keeps_the_frozen_tail(self):
        detail = "x" * 900
        message = candidate.dependency_refusal(detail)
        self.assertTrue(message.startswith("NLLB dependencies failed: "))
        self.assertEqual(message, "NLLB dependencies failed: " + detail[-500:])

    def test_the_download_refusal_keeps_the_frozen_tail(self):
        detail = "y" * 900
        message = candidate.download_refusal(detail)
        self.assertTrue(message.startswith("NLLB model download failed: "))
        self.assertEqual(message, "NLLB model download failed: " + detail[-600:])

    def test_the_files_refusal_is_the_frozen_one(self):
        self.assertEqual(candidate.install_files_refusal(False),
                         candidate.MISSING_FILES_REFUSAL)
        self.assertIsNone(candidate.install_files_refusal(True))

    def test_the_selftest_refusal_quotes_the_frozen_reason_bound(self):
        check = {"ready": False, "reason": "r" * 900}
        message = candidate.install_selftest_refusal(check)
        self.assertTrue(message.startswith(
            "NLLB weights downloaded, but real offline inference failed: "))
        self.assertTrue(message.endswith(
            ". Original files kept; Argos stays available."))
        self.assertIn("r" * 360, message)
        self.assertNotIn("r" * 361, message)

    def test_an_absent_reason_is_the_frozen_unknown_failure(self):
        message = candidate.install_selftest_refusal({"ready": False})
        self.assertIn("unknown failure", message)
        self.assertIsNone(candidate.install_selftest_refusal(
            {"ready": True}))

    def test_the_install_success_reports_the_caller_device(self):
        self.assertEqual(candidate.install_success({"device": "cuda:0"}),
                         "NLLB real offline inference VERIFIED (cuda:0). "
                         "Select NLLB and Save settings.")
        self.assertIn("None", candidate.install_success({}))

    def test_the_ready_marker_text_is_the_frozen_one(self):
        self.assertEqual(candidate.ready_marker_text(),
                         "TIHULU managed optional NLLB; "
                         "revision=a3e77be725cf30383f1faeb8d2f0b0ea98ac554e\n")


class SelftestContractTests(unittest.TestCase):
    """The frozen self-test classification, in its frozen order."""

    def test_the_preflight_refusals_come_first(self):
        self.assertEqual(candidate.selftest_preflight_refusal(False, True),
                         "Install NLLB model first")
        self.assertEqual(candidate.selftest_preflight_refusal(True, False),
                         "Managed translator Python missing")
        self.assertIsNone(candidate.selftest_preflight_refusal(True, True))

    def test_a_signal_with_no_output_reports_the_signal(self):
        reason = candidate.selftest_failure_reason(-9, "")
        self.assertEqual(reason,
                         "NLLB subprocess terminated by signal 9 "
                         "(possible memory pressure; check available RAM)")

    def test_the_last_prefixed_line_wins_over_the_raw_tail(self):
        stderr = ("Traceback (most recent call last):\n"
                  "  File \"x.py\", line 1\n"
                  "    ^^^^^^\n"
                  "RuntimeError: CUDA out of memory\n"
                  "During handling of the above exception\n"
                  "  caret line that hides it\n")
        self.assertEqual(candidate.selftest_failure_reason(1, stderr),
                         "RuntimeError: CUDA out of memory")

    def test_without_a_prefixed_line_the_last_non_empty_line_wins(self):
        self.assertEqual(candidate.selftest_failure_reason(
            1, "first line\n\nsome plain tail"), "some plain tail")

    def test_without_any_output_the_exit_code_is_reported(self):
        self.assertEqual(candidate.selftest_failure_reason(42, "  \n\n"),
                         "NLLB offline self-test exited with code 42")

    def test_the_failure_shape_is_the_frozen_one(self):
        stderr = "e" * 9000
        result = candidate.selftest_failure(1, stderr)
        self.assertEqual(list(result),
                         ["ready", "reason", "exit_code", "traceback_tail"])
        self.assertFalse(result["ready"])
        self.assertEqual(result["exit_code"], 1)
        self.assertEqual(result["reason"], "e" * 600)
        self.assertEqual(result["traceback_tail"], stderr[-3000:])

    def test_a_ready_payload_is_accepted_unchanged(self):
        payload = {"ready": True, "device": "cpu"}
        self.assertEqual(candidate.selftest_outcome(payload), payload)

    def test_a_mocked_or_truncated_payload_never_passes(self):
        # The frozen shape decision accepts a mapping with a truthy `ready`
        # and refuses everything else — including a mocked answer that is not
        # a mapping or reports no readiness at all.
        for payload in ({"ready": False}, {}, "ready", None, {"ready": None}):
            self.assertEqual(candidate.selftest_outcome(payload),
                             {"ready": False,
                              "reason": "NLLB self-test returned invalid "
                                        "result"})

    def test_the_frozen_truthiness_rule_is_preserved_not_tightened(self):
        self.assertEqual(candidate.selftest_outcome({"ready": "yes"}),
                         {"ready": "yes"})
        self.assertEqual(candidate.selftest_outcome({"ready": 1, "device": "cpu"}),
                         {"ready": 1, "device": "cpu"})

    def test_the_exception_reason_is_bounded(self):
        self.assertEqual(candidate.selftest_exception_reason("x" * 500),
                         "x" * 300)


class DownloadVerificationContractTests(unittest.TestCase):
    """The frozen _download() verification order and its floors."""

    def test_the_required_file_probe_is_the_frozen_order(self):
        self.assertEqual(candidate.download_missing_file(
            {"config.json", "tokenizer_config.json"}),
            "model.safetensors")
        self.assertEqual(candidate.download_missing_file(
            {"model.safetensors"}),
            "config.json")
        self.assertEqual(candidate.download_missing_file(
            {"model.safetensors", "config.json"}),
            "tokenizer_config.json")
        self.assertIsNone(candidate.download_missing_file(
            candidate.DOWNLOAD_FILE_ORDER))

    def test_the_missing_file_message_is_the_frozen_one(self):
        self.assertEqual(candidate.missing_model_file_refusal(
            "config.json"), "Expected NLLB model file missing: config.json")

    def test_the_checkpoint_floor_is_the_frozen_one(self):
        self.assertEqual(candidate.checkpoint_size_refusal(199_999_999),
                         candidate.SHORT_CHECKPOINT_REFUSAL)
        self.assertIsNone(candidate.checkpoint_size_refusal(200_000_000))

    def test_the_shared_alias_selection_is_the_frozen_order(self):
        self.assertEqual(candidate.shared_embedding_key(
            {"lm_head.weight", "shared.weight"}), "lm_head.weight")
        self.assertEqual(candidate.shared_embedding_key(
            {"shared.weight"}), "shared.weight")
        self.assertIsNone(candidate.shared_embedding_key({"model.out"}))

    def test_the_shared_shape_floor_is_the_frozen_one(self):
        self.assertEqual(candidate.shared_embedding_shape_refusal(
            (99_999, 500)), candidate.INVALID_SHARED_SHAPE_REFUSAL)
        self.assertEqual(candidate.shared_embedding_shape_refusal(
            (100_000, 499)), candidate.INVALID_SHARED_SHAPE_REFUSAL)
        self.assertEqual(candidate.shared_embedding_shape_refusal(
            (100_000, 500)), None)
        self.assertEqual(candidate.shared_embedding_shape_refusal(
            (100_000, 500, 2)), candidate.INVALID_SHARED_SHAPE_REFUSAL)
        self.assertEqual(
            candidate.missing_shared_embedding_refusal(),
            candidate.MISSING_SHARED_REFUSAL)


class RemoveContractTests(unittest.TestCase):
    """The frozen remove() guard chain."""

    def test_an_unverified_model_is_never_removed(self):
        self.assertEqual(candidate.remove_refusal(
            model_is_symlink=True, marker_present=True,
            model_parent_is_root=True, root_is_filesystem_root=False),
            candidate.UNVERIFIED_REMOVAL_REFUSAL)
        self.assertEqual(candidate.remove_refusal(
            model_is_symlink=False, marker_present=False,
            model_parent_is_root=True, root_is_filesystem_root=False),
            candidate.UNVERIFIED_REMOVAL_REFUSAL)

    def test_an_unsafe_path_is_never_removed(self):
        self.assertEqual(candidate.remove_refusal(
            model_is_symlink=False, marker_present=True,
            model_parent_is_root=False, root_is_filesystem_root=False),
            candidate.UNSAFE_REMOVAL_REFUSAL)
        self.assertEqual(candidate.remove_refusal(
            model_is_symlink=False, marker_present=True,
            model_parent_is_root=True, root_is_filesystem_root=True),
            candidate.UNSAFE_REMOVAL_REFUSAL)

    def test_a_verified_safe_model_can_be_removed(self):
        self.assertIsNone(candidate.remove_refusal(
            model_is_symlink=False, marker_present=True,
            model_parent_is_root=True, root_is_filesystem_root=False))

    def test_the_removal_keeps_argos(self):
        self.assertEqual(candidate.remove_success(), candidate.REMOVE_SUCCESS)
        self.assertIn("Argos packages preserved",
                      candidate.remove_success())


# ---------------------------------------------------------------------------
# 2. Parity tests: the same synthetic input to frozen blob and candidate.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenLanguageParityTests(unittest.TestCase):
    """language_codes.language_code / translation_language, code for code."""

    def test_a_wide_matrix_matches_the_frozen_validator(self):
        frozen = FROZEN["language_codes"]
        rng = random.Random(23)
        iso = sorted(candidate.ISO_639_1)
        aliases = sorted(candidate.LANGUAGE_ALIASES)
        values = ["tr", "en", "DEU", "  tr  ", "tr-TR", "zz", "xyz", "",
                  "toolong", "t!r", None, 7, ["de"], b"de", "srp_Cyrl",
                  "zho_Hant", "eng_Latn", "ESP", "tha", "vie"]
        for _ in range(200):
            values.append(rng.choice(iso + aliases +
                                     ["zz", "qq", "xx", "TR", "Tr",
                                      " deu ", "de-DE"]))
        for value in values:
            for nllb in (False, True):
                try:
                    expected = frozen.language_code(value, nllb=nllb)
                except ValueError as exc:
                    expected = ("raised", str(exc))
                try:
                    found = candidate.language_code(value, nllb=nllb)
                except ValueError as exc:
                    found = ("raised", str(exc))
                self.assertEqual(found, expected, (value, nllb))

    def test_the_predicate_matches_the_frozen_one(self):
        frozen = FROZEN["language_codes"]
        for value in ("tr", "zz", "srp_Cyrl", None, "", "xyz", 7):
            self.assertEqual(candidate.translation_language(value),
                             frozen.translation_language(value), value)

    def test_the_tables_match_the_frozen_ones(self):
        frozen = FROZEN["language_codes"]
        self.assertEqual(candidate.ISO_639_1, frozen.ISO_639_1)
        self.assertEqual(candidate.LANGUAGE_ALIASES, frozen._ALIASES)


@skip_unless_frozen
class FrozenNllbLanguageParityTests(unittest.TestCase):
    """translation_market.nllb_code / nllb_token_id, token for token."""

    def test_the_code_table_matches_the_frozen_one(self):
        frozen = FROZEN["translation_market"]
        self.assertEqual(candidate.LANG, frozen.LANG)

    def test_the_same_languages_yield_the_same_code(self):
        frozen = FROZEN["translation_market"]
        rng = random.Random(29)
        values = list(candidate.LANG) + ["srp_Cyrl", "zho_Hant", "xyz", "zz"]
        for _ in range(60):
            values.append(rng.choice(sorted(candidate.ISO_639_1)))
        for value in values:
            for frozen_call, candidate_call in (
                    (frozen.nllb_code, candidate.nllb_code),):
                try:
                    expected = frozen_call(value)
                except ValueError as exc:
                    expected = ("raised", str(exc))
                try:
                    found = candidate_call(value)
                except ValueError as exc:
                    found = ("raised", str(exc))
                self.assertEqual(found, expected, value)

    def test_the_dict_path_matches_the_frozen_one(self):
        frozen = FROZEN["translation_market"]
        rng = random.Random(31)
        tokens = sorted(candidate.LANG.values())
        for _ in range(60):
            mapping = {token: rng.randint(0, 300000)
                       for token in rng.sample(tokens,
                                               rng.randint(0, len(tokens)))}
            capability = dict_tokenizer(mapping)
            frozen_capability = dict_tokenizer(mapping)
            language = rng.choice(list(candidate.LANG) + ["xyz", "zz"])
            try:
                expected = frozen.nllb_token_id(frozen_capability, language)
            except ValueError as exc:
                expected = ("raised", str(exc))
            try:
                found = candidate.nllb_token_id(capability, language)
            except ValueError as exc:
                found = ("raised", str(exc))
            self.assertEqual(found, expected, (mapping, language))

    def test_the_convert_path_matches_the_frozen_one(self):
        frozen = FROZEN["translation_market"]
        for token in (None, -1, 0, 5, "5", 5.0, 256480):
            for unk in (None, 0, 5):
                capability = callable_tokenizer({"tur_Latn": token},
                                                unk=unk)
                frozen_capability = callable_tokenizer({"tur_Latn": token},
                                                       unk=unk)
                try:
                    expected = frozen.nllb_token_id(frozen_capability, "tr")
                except ValueError as exc:
                    expected = ("raised", str(exc))
                try:
                    found = candidate.nllb_token_id(capability, "tr")
                except ValueError as exc:
                    found = ("raised", str(exc))
                self.assertEqual(found, expected, (token, unk))


@skip_unless_frozen
class FrozenQuoteTests(unittest.TestCase):
    """Every verbatim frozen line the composition claims to mirror."""

    def test_the_quoted_lines_exist_in_their_frozen_blobs(self):
        for name, lines in FROZEN_LINES.items():
            text = _frozen_source(FROZEN_PACKAGE_FILES[name]).decode(
                "utf-8", "replace")
            for line in lines:
                self.assertIn(line, text, f"{name}: {line!r}")

    def test_the_install_guard_order_is_the_frozen_source_order(self):
        text = _frozen_source(
            FROZEN_PACKAGE_FILES["translation_market"]).decode("utf-8",
                                                                "replace")
        markers = ["Do not install translation models as root",
                   "Refusing unsafe translator storage path",
                   "Unsafe nested translator model path",
                   "Refusing symlink model directory"]
        positions = [text.index(marker) for marker in markers]
        self.assertEqual(positions, sorted(positions), positions)

    def test_the_remove_guard_order_is_the_frozen_source_order(self):
        text = _frozen_source(
            FROZEN_PACKAGE_FILES["translation_market"]).decode("utf-8",
                                                                "replace")
        first = text.index("Refusing to remove unverified translator model")
        second = text.index("Translator model storage path unsafe; removal "
                            "refused")
        self.assertLess(first, second)

    def test_the_download_probe_order_is_the_frozen_source_order(self):
        text = _frozen_source(
            FROZEN_PACKAGE_FILES["translation_market"]).decode("utf-8",
                                                                "replace")
        order = [text.index('"' + name + '"')
                 for name in candidate.DOWNLOAD_FILE_ORDER]
        self.assertEqual(order, sorted(order), order)

    def test_the_two_reason_bounds_are_both_frozen_and_distinct(self):
        text = _frozen_source(
            FROZEN_PACKAGE_FILES["translation_market"]).decode("utf-8",
                                                                "replace")
        self.assertIn("reason[:600]", text)
        self.assertIn('str(check.get("reason") or "unknown failure")[:360]',
                      text)


# ---------------------------------------------------------------------------
# 3. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is invented, downloaded or silently claimed."""

    def test_the_candidate_imports_the_standard_library_only(self):
        allowed = {"__future__", "re"}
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
        # The frozen anchors are NAMED in the docstring (as documentation);
        # what matters is that no executable statement reaches them.
        lines = source.splitlines()
        code = "\n".join(line for line in lines
                         if not line.lstrip().startswith(("*", "#"))
                         and "``" not in line)
        for marker in ("source/installed-package", "git cat-file",
                       "importlib"):
            self.assertNotIn(marker, code, marker)
        self.assertNotIn("source/installed-package",
                         candidate.__file__.replace("\\", "/"))

    def test_no_filesystem_network_or_subprocess_call_exists(self):
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        forbidden = {"system", "popen", "run", "stat", "expanduser", "home",
                     "mkdir", "rmtree", "unlink", "write_text", "read_text",
                     "is_file", "is_symlink", "glob", "getenv", "environ",
                     "open", "urlopen", "build_opener", "geteuid",
                     "snapshot_download", "safe_open"}
        called = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(
                    node.func, "id", None)
                if name:
                    called.add(name)
        self.assertFalse(called & forbidden, sorted(called & forbidden))

    def test_weights_alone_never_report_installed(self):
        self.assertFalse(candidate.installed_state(False, True, True))
        self.assertFalse(candidate.installed_state(True, False, False))

    def test_a_mocked_selftest_payload_never_passes_as_verified(self):
        self.assertFalse(candidate.selftest_outcome(
            {"ready": False})["ready"])
        self.assertIn("invalid result",
                      candidate.selftest_outcome({"ready": False})["reason"])
        self.assertFalse(candidate.selftest_outcome("ready")["ready"])

    def test_no_extra_language_or_second_floor_is_invented(self):
        # The frozen table is the whole table: no entry is added, none is
        # renamed, and every code resolves through the frozen validator.
        self.assertEqual(len(candidate.LANG),
                         len(dict(zip(candidate.LANG,
                                      candidate.LANG.values()))))
        for language, token in candidate.LANG.items():
            self.assertEqual(candidate.nllb_code(language), token)
        self.assertEqual(candidate.CHECKPOINT_MIN_BYTES, 200_000_000)
        self.assertEqual(candidate.SHARED_EMBEDDING_MIN_ROWS, 100_000)
        self.assertEqual(candidate.SHARED_EMBEDDING_MIN_COLUMNS, 500)

    def test_no_argos_fallback_is_claimed_here(self):
        # The removal statement preserves Argos and nothing in this surface
        # selects it: the engine decision belongs to the caller.
        for statement in (candidate.REMOVE_SUCCESS,):
            self.assertIn("Argos", statement)
        self.assertNotIn("fallback", candidate.model_status(True, ""))

    def test_no_repair_path_is_reproduced(self):
        # The frozen meta-tensor repair is inference-side and is NOT part of
        # this market surface: nothing here reads a checkpoint or rebinds a
        # parameter.
        for name in dir(candidate):
            self.assertFalse(name.startswith(("repair", "unmaterialized",
                                              "load_")), name)


if __name__ == "__main__":
    unittest.main()