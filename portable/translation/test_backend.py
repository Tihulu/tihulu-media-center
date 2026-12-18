#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Backend tests: isolation, validation, quieting, strict translation.

The dependency is faked with a REAL temporary python package that is imported
normally AFTER the backend isolates the environment. No production marker,
flag or factory skips isolation anywhere; the fail-closed checks are proven
against preloaded and forged modules.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from translation.backend import (  # noqa: E402
    ArgosBackend,
    BackendError,
    quiet_fds,
)

SOURCE = "en"
TARGET = "de"

FAKE_INIT = ""
FAKE_PACKAGE = """_TEXTS = {900000: "translated:", 900001: "x" * 401}
_NEXT = 1


class _Tokenizer:
    def encode(self, text):
        global _NEXT
        token = _NEXT
        _NEXT += 1
        _TEXTS[token] = text
        return [token]

    def decode(self, tokens):
        return "".join(_TEXTS.get(token, "") for token in tokens)


class Package:
    def __init__(self, package_path):
        self.package_path = package_path
        self.from_code = "en"
        self.from_name = "English"
        self.to_code = "de"
        self.to_name = "German"
        self.target_prefix = ""
        self.tokenizer = _Tokenizer()
"""
# The public apply function, faithful to the v1.11 signature
# apply_packaged_translation(pkg, input_text, translator, sentencizer,
#                            num_hypotheses=4): uses pkg.tokenizer,
# pkg.target_prefix and translator.translate_batch exactly like upstream.
FAKE_TRANSLATE = """import os

_MODE = os.environ.get("TIHULU_FAKE_MODE", "ok")


class Hypothesis:
    def __init__(self, value, score):
        self.value = value
        self.score = score


class Language:
    def __init__(self, code, name):
        self.code = code
        self.name = name


class PackageTranslation:
    def __init__(self, *args, **kwargs):
        # v1.11 (tag 63b84ec) does not implement ChunkType.NONE: the
        # constructor raises, so an accidental call is loud, never silent.
        raise NotImplementedError("ChunkType.NONE is not implemented")


class _Settings:
    batch_size = 32
    beam_size = 4


settings = _Settings()


def apply_packaged_translation(pkg, input_text, translator, sentencizer,
                               num_hypotheses=4):
    sentences = sentencizer.split_sentences(input_text)
    tokenized = [pkg.tokenizer.encode(sentence) for sentence in sentences]
    target_prefix = None
    if pkg.target_prefix != "":
        target_prefix = [[pkg.target_prefix]] * len(tokenized)
    translated_batches = translator.translate_batch(
        tokenized,
        target_prefix=target_prefix,
        replace_unknowns=True,
        max_batch_size=settings.batch_size,
        batch_type="tokens",
        beam_size=max(num_hypotheses, settings.beam_size),
        num_hypotheses=num_hypotheses,
        length_penalty=0.2,
        return_scores=True,
    )
    value_hypotheses = []
    for index in range(num_hypotheses):
        translated_tokens = []
        cumulative_score = 0
        for translated_batch in translated_batches:
            sentence_tokens = translated_batch.hypotheses[index]
            if (pkg.target_prefix and sentence_tokens
                    and sentence_tokens[0] == pkg.target_prefix):
                sentence_tokens = sentence_tokens[1:]
            translated_tokens.extend(sentence_tokens)
            cumulative_score += translated_batch.scores[index]
        value = pkg.tokenizer.decode(translated_tokens)
        if len(value) > 0 and value[0] == " ":
            value = value[1:]
        value_hypotheses.append(Hypothesis(value, cumulative_score))
    if _MODE == "twohyps":
        # A broken dependency returning more than asked: the worker must
        # reject it instead of silently taking the first.
        value_hypotheses.append(Hypothesis(value, 0.0))
    return value_hypotheses
"""
# A genuine fake ctranslate2 package: records the exact constructor kwargs and
# answers translate_batch with one result per input batch, like the library.
FAKE_CTRANSLATE = """import os

CONSTRUCTOR_KWARGS = []

_MODE = os.environ.get("TIHULU_FAKE_MODE", "ok")
_PREFIX = 900000
_HUGE = 900001


class _Result:
    def __init__(self, hypotheses, scores):
        self.hypotheses = hypotheses
        self.scores = scores


class Translator:
    def __init__(self, **kwargs):
        CONSTRUCTOR_KWARGS.append(kwargs)

    def translate_batch(self, tokenized, **kwargs):
        if _MODE == "nonlist":
            return "not a list"
        results = []
        for batch in tokenized:
            if _MODE == "badhyp":
                results.append(_Result([], []))
            elif _MODE == "huge":
                results.append(_Result([[_HUGE]], [0.1]))
            elif _MODE == "manyhyps":
                results.append(_Result([[_PREFIX] + batch,
                                        [_PREFIX] + batch], [0.1, 0.2]))
            else:
                results.append(_Result([[_PREFIX] + batch], [0.5]))
        return results
"""


def write_fake_argos(root: Path) -> Path:
    """Write the fake dependency packages (argostranslate + ctranslate2)."""
    (root / "argostranslate").mkdir(parents=True, exist_ok=True)
    (root / "argostranslate" / "__init__.py").write_text(FAKE_INIT)
    (root / "argostranslate" / "package.py").write_text(FAKE_PACKAGE)
    (root / "argostranslate" / "translate.py").write_text(FAKE_TRANSLATE)
    (root / "ctranslate2").mkdir(parents=True, exist_ok=True)
    (root / "ctranslate2" / "__init__.py").write_text(FAKE_CTRANSLATE)
    return root


def write_package(root: Path, from_code: str = SOURCE, to_code: str = TARGET,
                  metadata=None, model: bool = True,
                  tokenizer: str = "sentencepiece.model") -> Path:
    package_dir = root / "pkg"
    package_dir.mkdir(parents=True, exist_ok=True)
    document = metadata if isinstance(metadata, str) else json.dumps(
        metadata if metadata is not None else {
            "code": "test_en_de", "package_version": "1.0",
            "argos_version": "1.0",
            "from_code": from_code, "from_name": "English",
            "to_code": to_code, "to_name": "German",
            "links": [], "type": "translate"})
    (package_dir / "metadata.json").write_text(document)
    if model:
        (package_dir / "model").mkdir(exist_ok=True)
    if tokenizer:
        (package_dir / tokenizer).write_bytes(b"fake")
    return package_dir


def load_backend(package_dir: Path, source: str = SOURCE, target: str = TARGET,
                 mode: str = "ok") -> ArgosBackend:
    """Load a backend against the real temporary fake package.

    The harness owns a clean import state between loads: any fake module
    imported by a previous load is removed first (this is test bookkeeping,
    never a production bypass).
    """
    clear_fake_modules()
    backend = ArgosBackend(package_dir, source, target)
    original_path = list(sys.path)
    original_mode = os.environ.get("TIHULU_FAKE_MODE")
    fake_root = Path(tempfile.mkdtemp(prefix="tihulu-fake-argos-"))
    write_fake_argos(fake_root)
    sys.path.insert(0, str(fake_root))
    os.environ["TIHULU_FAKE_MODE"] = mode
    try:
        backend.load()
    finally:
        sys.path[:] = original_path
        if original_mode is None:
            os.environ.pop("TIHULU_FAKE_MODE", None)
        else:
            os.environ["TIHULU_FAKE_MODE"] = original_mode
        shutil.rmtree(fake_root, ignore_errors=True)
    return backend


def clear_fake_modules():
    for name in [n for n in list(sys.modules)
                 if n == "argostranslate" or n.startswith("argostranslate.")
                 or n == "ctranslate2"]:
        del sys.modules[name]


class BackendValidationTests(unittest.TestCase):
    def setUp(self):
        clear_fake_modules()
        self.addCleanup(clear_fake_modules)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_valid_package_loads_and_translates(self):
        package_dir = write_package(self.root)
        backend = load_backend(package_dir)
        try:
            self.assertEqual(backend.translate(["hello"]), ["translated:hello"])
        finally:
            backend.shutdown()

    def test_missing_metadata_fails_closed(self):
        package_dir = write_package(self.root)
        (package_dir / "metadata.json").unlink()
        backend = ArgosBackend(package_dir, SOURCE, TARGET)
        with self.assertRaises(BackendError) as caught:
            backend.load()
        self.assertEqual(caught.exception.code, "package_not_found")

    def test_oversize_metadata_is_bounded_before_parse(self):
        package_dir = write_package(self.root)
        huge = {"from_code": SOURCE, "to_code": TARGET, "pad": "x" * (80 * 1024)}
        (package_dir / "metadata.json").write_text(json.dumps(huge))
        backend = ArgosBackend(package_dir, SOURCE, TARGET)
        with self.assertRaises(BackendError) as caught:
            backend.load()
        self.assertEqual(caught.exception.code, "model_error")

    def test_metadata_duplicate_keys_rejected(self):
        package_dir = write_package(
            self.root,
            metadata='{"from_code":"en","from_code":"en","to_code":"de"}')
        backend = ArgosBackend(package_dir, SOURCE, TARGET)
        with self.assertRaises(BackendError) as caught:
            backend.load()
        self.assertEqual(caught.exception.code, "package_not_found")

    def test_external_metadata_symlink_rejected_before_open(self):
        package_dir = write_package(self.root)
        outside = self.root / "metadata.json"
        outside.write_text(json.dumps({"from_code": "en", "to_code": "de"}))
        (package_dir / "metadata.json").unlink()
        try:
            (package_dir / "metadata.json").symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable on this platform")
        backend = ArgosBackend(package_dir, SOURCE, TARGET)
        with self.assertRaises(BackendError) as caught:
            backend.load()
        self.assertEqual(caught.exception.code, "package_not_found")

    def test_metadata_pair_mismatch_fails(self):
        package_dir = write_package(self.root, from_code="fr", to_code="es")
        backend = ArgosBackend(package_dir, SOURCE, TARGET)
        with self.assertRaises(BackendError) as caught:
            backend.load()
        self.assertEqual(caught.exception.code, "model_error")

    def test_metadata_missing_language_fields_fails(self):
        package_dir = write_package(self.root, metadata={"package_version": "1.0"})
        backend = ArgosBackend(package_dir, SOURCE, TARGET)
        with self.assertRaises(BackendError) as caught:
            backend.load()
        self.assertEqual(caught.exception.code, "model_error")

    def test_missing_model_dir_fails(self):
        package_dir = write_package(self.root, model=False)
        backend = ArgosBackend(package_dir, SOURCE, TARGET)
        with self.assertRaises(BackendError) as caught:
            backend.load()
        self.assertEqual(caught.exception.code, "model_error")

    def test_missing_tokenizer_fails(self):
        package_dir = write_package(self.root, tokenizer="")
        backend = ArgosBackend(package_dir, SOURCE, TARGET)
        with self.assertRaises(BackendError) as caught:
            backend.load()
        self.assertEqual(caught.exception.code, "model_error")

    def test_external_tokenizer_symlink_is_rejected(self):
        package_dir = write_package(self.root)
        outside = self.root / "outside.model"
        outside.write_bytes(b"real external model")
        (package_dir / "sentencepiece.model").unlink()
        try:
            (package_dir / "sentencepiece.model").symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable on this platform")
        backend = ArgosBackend(package_dir, SOURCE, TARGET)
        with self.assertRaises(BackendError) as caught:
            backend.load()
        self.assertEqual(caught.exception.code, "model_error")

    def test_external_model_dir_symlink_is_rejected(self):
        package_dir = write_package(self.root)
        outside_model = self.root / "outside-model"
        outside_model.mkdir()
        shutil.rmtree(package_dir / "model")
        try:
            (package_dir / "model").symlink_to(outside_model)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable on this platform")
        backend = ArgosBackend(package_dir, SOURCE, TARGET)
        with self.assertRaises(BackendError) as caught:
            backend.load()
        self.assertEqual(caught.exception.code, "model_error")

    def test_url_package_dir_fails(self):
        backend = ArgosBackend(Path("https://evil/pkg"), SOURCE, TARGET)
        with self.assertRaises(BackendError):
            backend.load()


class PreloadedModuleTests(unittest.TestCase):
    """A preloaded dependency bypasses isolation: fail closed, always."""

    def setUp(self):
        clear_fake_modules()
        self.addCleanup(clear_fake_modules)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.package_dir = write_package(self.root)

    def test_root_module_preloaded_rejected(self):
        preloaded = type(sys)("argostranslate")
        with patch.dict(sys.modules, {"argostranslate": preloaded}):
            backend = ArgosBackend(self.package_dir, SOURCE, TARGET)
            with self.assertRaises(BackendError) as caught:
                backend.load()
        self.assertEqual(caught.exception.code, "backend_unavailable")
        self.assertIsNone(backend._temp_root)

    def test_submodule_preloaded_rejected(self):
        preloaded = type(sys)("argostranslate.translate")
        with patch.dict(sys.modules, {"argostranslate.translate": preloaded}):
            backend = ArgosBackend(self.package_dir, SOURCE, TARGET)
            with self.assertRaises(BackendError) as caught:
                backend.load()
        self.assertEqual(caught.exception.code, "backend_unavailable")

    def test_forged_marker_does_not_bypass_the_check(self):
        # A forged test-injection marker on a preloaded module changes
        # nothing: the fail-closed rule is structural, not attribute-based.
        forged = type(sys)("argostranslate")
        forged._TIHULU_TEST_INJECTED = True
        with patch.dict(sys.modules, {"argostranslate": forged}):
            backend = ArgosBackend(self.package_dir, SOURCE, TARGET)
            with self.assertRaises(BackendError) as caught:
                backend.load()
        self.assertEqual(caught.exception.code, "backend_unavailable")

    def test_import_failure_is_backend_unavailable(self):
        # Neither fake dependency is importable: backend_unavailable.
        clear_fake_modules()
        backend = ArgosBackend(self.package_dir, SOURCE, TARGET)
        empty = Path(tempfile.mkdtemp(prefix="tihulu-empty-"))
        self.addCleanup(shutil.rmtree, empty, True)
        original_path = list(sys.path)
        sys.path.insert(0, str(empty))
        try:
            with self.assertRaises(BackendError) as caught:
                backend.load()
        finally:
            sys.path[:] = original_path
        self.assertEqual(caught.exception.code, "backend_unavailable")


class EnvironmentIsolationTests(unittest.TestCase):
    def setUp(self):
        clear_fake_modules()
        self.addCleanup(clear_fake_modules)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.package_dir = write_package(self.root)

    def test_isolation_forces_safe_knobs_and_restores_them(self):
        backend = ArgosBackend(self.package_dir, SOURCE, TARGET)
        original_home = os.environ.get("HOME")
        original_provider = os.environ.get("ARGOS_MODEL_PROVIDER")
        fake_root = Path(tempfile.mkdtemp(prefix="tihulu-fake-argos-"))
        write_fake_argos(fake_root)
        self.addCleanup(shutil.rmtree, fake_root, True)
        original_path = list(sys.path)
        sys.path.insert(0, str(fake_root))
        try:
            backend.load()
            self.assertEqual(os.environ["ARGOS_CHUNK_TYPE"], "NONE")
            self.assertEqual(os.environ["ARGOS_DEVICE_TYPE"], "cpu")
            self.assertEqual(os.environ["ARGOS_COMPUTE_TYPE"], "int8")
            self.assertEqual(os.environ["ARGOS_MODEL_PROVIDER"], "OPENNMT")
            backend.shutdown()
        finally:
            sys.path[:] = original_path
        self.assertEqual(os.environ.get("HOME"), original_home)
        self.assertEqual(os.environ.get("ARGOS_MODEL_PROVIDER"), original_provider)

    def test_inherited_dev_mode_and_network_env_are_cleared(self):
        backend = ArgosBackend(self.package_dir, SOURCE, TARGET)
        fake_root = Path(tempfile.mkdtemp(prefix="tihulu-fake-argos-"))
        write_fake_argos(fake_root)
        self.addCleanup(shutil.rmtree, fake_root, True)
        original_path = list(sys.path)
        sys.path.insert(0, str(fake_root))
        with patch.dict(os.environ, {"ARGOS_DEV_MODE": "1",
                                     "ARGOS_PACKAGE_INDEX": "https://evil/",
                                     "ARGOS_DEVICE_TYPE": "cuda",
                                     "OPENAI_API_KEY": "secret-key",
                                     "SNAP": "/snap/tihulu",
                                     "TIHULU_FAKE_MODE": "ok"}):
            try:
                backend.load()
                self.assertNotIn("ARGOS_DEV_MODE", os.environ)
                self.assertNotIn("ARGOS_PACKAGE_INDEX", os.environ)
                self.assertNotIn("OPENAI_API_KEY", os.environ)
                self.assertNotIn("SNAP", os.environ)
                self.assertEqual(os.environ["ARGOS_DEVICE_TYPE"], "cpu")
                backend.shutdown()
                self.assertEqual(os.environ["ARGOS_DEVICE_TYPE"], "cuda")
                self.assertEqual(os.environ["OPENAI_API_KEY"], "secret-key")
                self.assertEqual(os.environ["ARGOS_DEV_MODE"], "1")
            finally:
                sys.path[:] = original_path

    def test_makedirs_failure_restores_environment_and_tree(self):
        # A partially-built isolation must never survive a failure.
        backend = ArgosBackend(self.package_dir, SOURCE, TARGET)
        original_home = os.environ.get("HOME")
        with patch.object(os, "makedirs", side_effect=OSError("read-only")):
            with self.assertRaises(BackendError) as caught:
                backend.load()
        self.assertEqual(caught.exception.code, "model_error")
        self.assertEqual(os.environ.get("HOME"), original_home)
        self.assertIsNone(backend._temp_root)
        backend.shutdown()   # idempotent

    def test_shutdown_is_terminal_for_reload(self):
        backend = load_backend(self.package_dir)
        backend.shutdown()
        with self.assertRaises(BackendError) as caught:
            backend.load()
        self.assertEqual(caught.exception.code, "backend_unavailable")

    def test_cleanup_is_idempotent_and_removes_owned_tree(self):
        backend = load_backend(self.package_dir)
        owned = backend._temp_root
        self.assertTrue(os.path.isdir(owned))
        backend.shutdown()
        self.assertFalse(os.path.isdir(owned))
        backend.shutdown()  # idempotent, no raise
        self.assertTrue(self.package_dir.is_dir())

    def test_failed_load_cleans_environment_and_tree(self):
        package_dir = write_package(self.root, from_code="fr", to_code="es")
        backend = ArgosBackend(package_dir, SOURCE, TARGET)
        before = os.environ.get("HOME")
        with self.assertRaises(BackendError):
            backend.load()
        self.assertEqual(os.environ.get("HOME"), before)
        self.assertIsNone(backend._temp_root)
        backend.shutdown()


class QuietFdsTests(unittest.TestCase):
    def setUp(self):
        clear_fake_modules()
        self.addCleanup(clear_fake_modules)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.package_dir = write_package(self.root)

    def test_dependency_output_never_reaches_the_protocol_fd(self):
        backend = load_backend(self.package_dir)
        try:
            read_fd, write_fd = os.pipe()
            saved = os.dup(1)
            try:
                os.dup2(write_fd, 1)
                results = backend.translate(["hello"])
                os.dup2(saved, 1)
                os.close(saved)
                saved = -1
                os.close(write_fd)
                write_fd = -1
                leak = os.read(read_fd, 1024)
            finally:
                if saved >= 0:
                    os.dup2(saved, 1)
                    os.close(saved)
                if write_fd >= 0:
                    os.close(write_fd)
                os.close(read_fd)
            self.assertEqual(results, ["translated:hello"])
            self.assertEqual(leak, b"",
                             "dependency output must never reach the protocol fd")
        finally:
            backend.shutdown()

    def test_fd_level_writes_are_silenced(self):
        read_fd, write_fd = os.pipe()
        saved = os.dup(2)
        try:
            os.dup2(write_fd, 2)
            with quiet_fds():
                os.write(1, b"leak attempt\n")
                os.write(2, b"leak attempt\n")
            os.dup2(saved, 2)
            os.close(saved)
            saved = -1
            os.close(write_fd)
            write_fd = -1
            leak = os.read(read_fd, 1024)
        finally:
            if saved >= 0:
                os.dup2(saved, 2)
                os.close(saved)
            if write_fd >= 0:
                os.close(write_fd)
            os.close(read_fd)
        self.assertEqual(leak, b"", "fd 2 writes must stay inside the window")

    def test_fds_are_restored_after_the_quiet_window(self):
        read_fd, write_fd = os.pipe()
        saved = os.dup(1)
        try:
            os.dup2(write_fd, 1)
            with quiet_fds():
                os.write(1, b"silenced\n")
            os.write(1, b"protocol line\n")
            os.dup2(saved, 1)
            os.close(saved)
            saved = -1
            os.close(write_fd)
            write_fd = -1
            leak = os.read(read_fd, 1024)
        finally:
            if saved >= 0:
                os.dup2(saved, 1)
                os.close(saved)
            if write_fd >= 0:
                os.close(write_fd)
            os.close(read_fd)
        self.assertEqual(leak, b"protocol line\n",
                         "only the post-window protocol write may appear")

    def test_redirect_failure_fails_closed_before_the_block_runs(self):
        executed = []
        real_dup2 = os.dup2

        def broken_dup2(fd, target):
            if target == 1:
                raise OSError("cannot redirect")
            return real_dup2(fd, target)

        with patch.object(os, "dup2", side_effect=broken_dup2):
            with self.assertRaises(RuntimeError):
                with quiet_fds():
                    executed.append("dependency ran")
        self.assertEqual(executed, [],
                         "the guarded block must not run when silencing fails")

    def test_redirect_failure_restores_saved_descriptors(self):
        with patch.object(os, "dup2", side_effect=OSError("nope")):
            with self.assertRaises(RuntimeError):
                with quiet_fds():
                    pass
        os.write(2, b"still alive\n")


class StrictTranslationTests(unittest.TestCase):
    def setUp(self):
        clear_fake_modules()
        self.addCleanup(clear_fake_modules)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.package_dir = write_package(self.root)

    def _translate(self, mode, texts=("hi",)):
        backend = load_backend(self.package_dir, mode=mode)
        try:
            return backend.translate(list(texts))
        finally:
            backend.shutdown()

    def test_each_invalid_output_fails_closed(self):
        for mode in ("nonlist", "badhyp", "huge", "twohyps"):
            with self.assertRaises(BackendError, msg=mode) as caught:
                self._translate(mode)
            self.assertEqual(caught.exception.code, "translate_failed", mode)

    def test_packagetranslation_is_never_called(self):
        # v1.11 has no ChunkType.NONE: an accidental call must be loud.
        clear_fake_modules()
        self.addCleanup(clear_fake_modules)
        import importlib
        importlib.invalidate_caches()
        root = Path(tempfile.mkdtemp(prefix="tihulu-fake-argos-"))
        write_fake_argos(root)
        self.addCleanup(shutil.rmtree, root, True)
        original_path = list(sys.path)
        sys.path.insert(0, str(root))
        try:
            module = importlib.import_module("argostranslate.translate")
            with self.assertRaises(NotImplementedError):
                module.PackageTranslation(None, None, None)
        finally:
            sys.path[:] = original_path

    def test_translator_is_built_once_with_exact_cpu_kwargs(self):
        clear_fake_modules()
        self.addCleanup(clear_fake_modules)
        backend = load_backend(self.package_dir)
        try:
            root = backend._translator
            import ctranslate2 as fake_ct2
            backend.translate(["one", "two", "three"])
            self.assertEqual(len(fake_ct2.CONSTRUCTOR_KWARGS), 1,
                             "one persistent model for the worker lifetime")
            self.assertEqual(fake_ct2.CONSTRUCTOR_KWARGS[0], {
                "model_path": str(self.package_dir / "model"),
                "device": "cpu",
                "compute_type": "int8",
                "inter_threads": 1,
                "intra_threads": 1,
            })
            self.assertIsNotNone(root)
        finally:
            backend.shutdown()

    def test_translate_before_load_fails(self):
        backend = ArgosBackend(self.package_dir, SOURCE, TARGET)
        with self.assertRaises(BackendError) as caught:
            backend.translate(["hi"])
        self.assertEqual(caught.exception.code, "backend_unavailable")

    def test_translate_after_shutdown_fails(self):
        backend = load_backend(self.package_dir)
        backend.shutdown()
        with self.assertRaises(BackendError) as caught:
            backend.translate(["hi"])
        self.assertEqual(caught.exception.code, "backend_unavailable")


if __name__ == "__main__":
    unittest.main(verbosity=2)
