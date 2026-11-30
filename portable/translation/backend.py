#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Isolated Argos Translate backend for the translation worker.

One worker process owns one explicit extracted package directory. Every
safety property of the upstream integration is enforced HERE, before and
around the dependency:

* environment isolation happens before any ``argostranslate`` import and
  forces every unsafe inherited knob to a safe value with no fallback
  (``ARGOS_MODEL_PROVIDER=OPENNMT`` local packages, ``ARGOS_CHUNK_TYPE=NONE``
  so no sentence-boundary model is needed, ``ARGOS_DEVICE_TYPE=cpu``,
  ``ARGOS_COMPUTE_TYPE=int8``, single threads, ``ARGOS_DEBUG=0``), and the
  owned temp root prefers /tmp/opencode when it exists. There is NO test-only
  marker, flag or factory that can skip isolation;
* the import fails closed when ANY ``argostranslate`` or ``argostranslate.*``
  module is already imported (an inherited module would bypass the isolated
  environment), whether or not it carries a forged marker attribute;
* the package is validated before the upstream ``Package`` constructor:
  a contained, bounded metadata.json without duplicate keys, required
  ``from_code``/``to_code`` matching the configured pair, a real model
  directory and a contained tokenizer file, with containment inside the
  explicit package directory (any symlink escape is rejected);
* translation calls the PUBLIC packaged-translation function directly:
  ``ctranslate2.Translator(model_path=..., device='cpu', compute_type='int8',
  inter_threads=1, intra_threads=1)`` built ONCE at load, a local
  no-sentence-boundary sentencizer (``split_sentences`` -> ``[text]``) and
  ``argostranslate.translate.apply_packaged_translation(pkg, text, translator,
  sentencizer, num_hypotheses=1)``. ``PackageTranslation`` is NEVER used:
  upstream v1.11 (tag 63b84ec) does not implement ``ChunkType.NONE`` and has
  no ``NoSentenceBoundaryDetection`` class, so that path raises
  ``NotImplementedError``. This is the selected path on every tested version,
  not a fallback: no default installed-language scan, no chunk-package
  detection, no model download, no switch of model/deps/provider;
* dependency stdout/stderr is silenced at the FILE DESCRIPTOR level around
  load and translate only; if a descriptor cannot be silenced the dependency
  does not run at all (fail closed), and saved descriptors are always
  restored;
* translations are never silently truncated: non-string output, invalid
  Unicode or text over the byte bound fail closed as ``translate_failed``;
* every failure path restores the environment and removes ONLY the owned
  temp root, idempotently; a shutdown backend is terminal and refuses to
  load again.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

MAX_METADATA_BYTES = 64 * 1024
MAX_CUE_TEXT_BYTES = 400
PREFERRED_TEMP_ROOT = "/tmp/opencode"
ARGOS_ROOT_MODULE = "argostranslate"

# Exact safe values for every inherited Argos knob: no fallback, no probing.
FORCED_ENV = {
    "ARGOS_PACKAGES_DIR": None,          # filled with the package dir
    "ARGOS_CHUNK_TYPE": "NONE",          # no sentence-boundary model needed
    "ARGOS_DEVICE_TYPE": "cpu",          # never "auto" (may probe CUDA)
    "ARGOS_COMPUTE_TYPE": "int8",        # fixed CPU compute, never "auto"
    "ARGOS_INTER_THREADS": "1",
    "ARGOS_INTRA_THREADS": "1",
    "ARGOS_MODEL_PROVIDER": "OPENNMT",   # never libretranslate/openai (network)
    "ARGOS_DEBUG": "0",
}
# Inherited keys that must be REMOVED so no owner/CI value leaks in.
CLEARED_ENV = ("ARGOS_DEV_MODE", "ARGOS_PACKAGE_INDEX", "ARGOS_TRANSLATE_PACKAGE_DIR",
               "ARGOS_EXPERIMENTAL_ENABLED", "ARGOS_STANZA_AVAILABLE", "SNAP",
               "SNAP_USER_DATA", "LIBRETRANSLATE_API_KEY", "OPENAI_API_KEY")
REDIRECTED_HOME = ("HOME", "XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME")


class BackendError(Exception):
    """Backend error with a short code; never carries a raw path."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _owned_temp_root() -> str:
    """An owned temporary root; /tmp/opencode when it exists."""
    if os.path.isdir(PREFERRED_TEMP_ROOT) and os.access(PREFERRED_TEMP_ROOT, os.W_OK):
        return tempfile.mkdtemp(prefix="tihulu-argos-", dir=PREFERRED_TEMP_ROOT)
    return tempfile.mkdtemp(prefix="tihulu-argos-")


def _remove_owned_tree(path: Optional[str]) -> None:
    """Remove ONLY an owned temporary tree; never a broad delete."""
    if not path or not os.path.isdir(path):
        return
    root = os.path.realpath(path)
    for base in (os.path.realpath(tempfile.gettempdir()),
                 os.path.realpath(PREFERRED_TEMP_ROOT)):
        if base and root.startswith(base + os.sep) and root != base:
            shutil.rmtree(path, ignore_errors=True)
            return


@contextlib.contextmanager
def quiet_fds():
    """Silence fd 1/2 (dependency prints, os.write) around a guarded block.

    Fail closed: if a descriptor cannot be duplicated or redirected, the
    guarded block does NOT execute, so dependency output can never leak.
    Saved descriptors are always restored, even after a failure.
    """
    saved: List[int] = []
    devnull: Optional[int] = None
    try:
        for fd in (1, 2):
            try:
                saved.append(os.dup(fd))
            except OSError as exc:
                raise RuntimeError(f"cannot silence fd {fd}") from exc
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            for fd in (1, 2):
                os.dup2(devnull, fd)
        except OSError as exc:
            raise RuntimeError("cannot redirect a descriptor") from exc
        yield
    finally:
        # Flush the stdio buffers while the descriptors are still silenced:
        # a dependency's buffered print must not land on the real fd 1/2
        # after the window closes.
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.flush()
            except (OSError, ValueError):
                pass
        for fd, saved_fd in zip((1, 2), saved):
            if saved_fd is not None and saved_fd >= 0:
                try:
                    os.dup2(saved_fd, fd)
                except OSError:
                    pass
                try:
                    os.close(saved_fd)
                except OSError:
                    pass
        if devnull is not None:
            try:
                os.close(devnull)
            except OSError:
                pass


class _NoSBDSentencizer:
    """Local no-sentence-boundary sentencizer.

    Upstream v1.11 has no ``NoSentenceBoundaryDetection`` class and its
    ``PackageTranslation`` does not implement ``ChunkType.NONE``, so the
    public ``apply_packaged_translation`` is called with this local sentencizer:
    every paragraph is passed to the model whole, with no SBD model, no
    chunk package and no dependency download.
    """

    def __init__(self, pkg: Any = None) -> None:
        self.pkg = pkg

    def split_sentences(self, text: str) -> List[str]:
        return [text]


def _argos_already_imported() -> bool:
    """True when any argostranslate (or submodule) is already imported.

    There is no marker, flag or factory that can bypass this: a preloaded
    module - even one forged to look test-injected - means the isolated
    environment can no longer be guaranteed, so the caller fails closed.
    """
    if ARGOS_ROOT_MODULE in sys.modules:
        return True
    prefix = ARGOS_ROOT_MODULE + "."
    return any(name.startswith(prefix) for name in sys.modules)


class ArgosBackend:
    """One owned Argos translation model for the lifetime of the worker."""

    def __init__(self, package_dir: Path, source_lang: str, target_lang: str) -> None:
        self.package_dir = Path(package_dir)
        self.source_lang = source_lang
        self.target_lang = target_lang
        self._translator = None
        self._pkg = None
        self._apply_packaged_translation = None
        self._original_env: Dict[str, Optional[str]] = {}
        self._temp_root: Optional[str] = None
        self._cleaned = False

    # -- environment -----------------------------------------------------

    def _isolate_environment(self) -> None:
        """Isolate HOME/XDG and force every Argos knob to a safe value."""
        forced = dict(FORCED_ENV)
        forced["ARGOS_PACKAGES_DIR"] = str(self.package_dir)
        tracked = list(FORCED_ENV) + list(CLEARED_ENV) + list(REDIRECTED_HOME)
        for var in tracked:
            self._original_env[var] = os.environ.get(var)
        self._temp_root = _owned_temp_root()
        for var, value in forced.items():
            os.environ[var] = str(self.package_dir) if value is None else value
        for var in CLEARED_ENV:
            os.environ.pop(var, None)
        os.environ["HOME"] = self._temp_root
        os.environ["XDG_DATA_HOME"] = os.path.join(self._temp_root, "data")
        os.environ["XDG_CONFIG_HOME"] = os.path.join(self._temp_root, "config")
        os.environ["XDG_CACHE_HOME"] = os.path.join(self._temp_root, "cache")
        for path in (self._temp_root, os.environ["XDG_DATA_HOME"],
                     os.environ["XDG_CONFIG_HOME"], os.environ["XDG_CACHE_HOME"]):
            os.makedirs(path, exist_ok=True)

    def _restore_environment(self) -> None:
        for var, value in self._original_env.items():
            if value is None:
                os.environ.pop(var, None)
            else:
                os.environ[var] = value
        self._original_env = {}

    def _cleanup(self) -> None:
        """Idempotent: restore the environment, remove only the owned tree."""
        if self._cleaned:
            return
        self._cleaned = True
        self._translator = None
        self._pkg = None
        self._apply_packaged_translation = None
        self._restore_environment()
        _remove_owned_tree(self._temp_root)
        self._temp_root = None

    # -- package validation (before any upstream import) -----------------

    def _contained(self, candidate: Path, must_exist: bool) -> bool:
        """A real path contained inside the package dir (no symlink escape)."""
        try:
            resolved = candidate.resolve()
            root = self.package_dir.resolve()
        except OSError:
            return False
        if resolved != root and root not in resolved.parents:
            return False
        return resolved.exists() if must_exist else True

    def _read_metadata(self) -> Dict[str, Any]:
        metadata_path = self.package_dir / "metadata.json"
        # A symlinked metadata file is rejected BEFORE it is opened.
        if not self._contained(metadata_path, must_exist=False):
            raise BackendError("package_not_found")
        try:
            with open(metadata_path, "rb") as handle:
                # The bound is applied to the ACTUAL bytes read, not to a
                # stat() size that can change between check and read.
                raw = handle.read(MAX_METADATA_BYTES + 1)
        except OSError:
            raise BackendError("package_not_found") from None
        if len(raw) > MAX_METADATA_BYTES:
            raise BackendError("model_error")   # bounded before any parse
        try:
            document = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_reject_duplicate_keys)
        except (UnicodeDecodeError, ValueError):
            raise BackendError("package_not_found") from None
        if not isinstance(document, dict):
            raise BackendError("model_error")
        return document

    def _validate_package(self) -> None:
        metadata = self._read_metadata()
        for key in ("from_code", "to_code"):
            value = metadata.get(key)
            if not isinstance(value, str) or not value:
                raise BackendError("model_error")
        if metadata["from_code"] != self.source_lang or metadata["to_code"] != self.target_lang:
            raise BackendError("model_error")   # the configured pair must match
        model_dir = self.package_dir / "model"
        if not model_dir.is_dir() or not self._contained(model_dir, must_exist=True):
            raise BackendError("model_error")
        tokenizers = [self.package_dir / "sentencepiece.model",
                      self.package_dir / "bpe.model"]
        if not any(path.is_file() and self._contained(path, must_exist=True)
                   for path in tokenizers):
            raise BackendError("model_error")

    # -- load ------------------------------------------------------------

    def load(self) -> None:
        """Isolate, validate, import and build the translator exactly once."""
        if self._translator is not None:
            return
        if self._cleaned:
            # A shutdown backend is terminal: it never loads again.
            raise BackendError("backend_unavailable")
        self._validate_package()
        if _argos_already_imported():
            # An already-imported module bypassed our environment isolation:
            # fail closed instead of using unsafe settings. No marker, flag
            # or factory can bypass this check.
            raise BackendError("backend_unavailable")
        try:
            self._isolate_environment()
        except Exception:
            # A partial environment or temp tree must never survive.
            self._cleanup()
            raise BackendError("model_error") from None
        try:
            with quiet_fds():
                self._load_locked()
        except BackendError:
            self._cleanup()
            raise
        except Exception:
            self._cleanup()
            raise BackendError("model_error") from None

    def _load_locked(self) -> None:
        # The selected, version-stable path: the PUBLIC packaged-translation
        # function with an explicit CPU CTranslate2 translator. ChunkType NONE
        # is still forced pre-import so the argostranslate.sbd import cannot
        # take the SPACY download path; the sentencizer itself is local.
        try:
            import ctranslate2
            from argostranslate.package import Package
            from argostranslate.translate import apply_packaged_translation
        except ImportError:
            # A genuinely missing dependency fails closed honestly.
            raise BackendError("backend_unavailable") from None
        try:
            pkg = Package(self.package_dir)
        except FileNotFoundError:
            raise BackendError("package_not_found") from None
        # The upstream package must agree with the validated metadata.
        if pkg.from_code != self.source_lang or pkg.to_code != self.target_lang:
            raise BackendError("model_error")
        try:
            self._translator = ctranslate2.Translator(
                model_path=str(pkg.package_path / "model"),
                device="cpu",
                compute_type="int8",
                inter_threads=1,
                intra_threads=1,
            )
        except Exception:
            raise BackendError("model_error") from None
        self._pkg = pkg
        self._apply_packaged_translation = apply_packaged_translation

    # -- translate ---------------------------------------------------------

    def translate(self, texts: List[str]) -> List[str]:
        """Translate a batch; never truncates, never fakes success.

        One persistent CTranslate2 model built at load; one hypothesis per
        text; the local no-SBD sentencizer passes each paragraph whole.
        """
        if self._translator is None or self._pkg is None:
            raise BackendError("backend_unavailable")
        sentencizer = _NoSBDSentencizer(self._pkg)
        results: List[str] = []
        try:
            with quiet_fds():
                for text in texts:
                    hypotheses = self._apply_packaged_translation(
                        self._pkg, text, self._translator, sentencizer,
                        num_hypotheses=1)
                    results.append(self._single_hypothesis(hypotheses))
        except BackendError:
            raise
        except Exception:
            raise BackendError("translate_failed") from None
        return results

    @staticmethod
    def _single_hypothesis(hypotheses: Any) -> str:
        """Exactly one hypothesis, a string value inside the byte bound."""
        if not isinstance(hypotheses, list) or len(hypotheses) != 1:
            raise BackendError("translate_failed")
        hypothesis = hypotheses[0]
        value = getattr(hypothesis, "value", None)
        if not isinstance(value, str):
            raise BackendError("translate_failed")
        try:
            encoded = value.encode("utf-8")
        except UnicodeEncodeError:
            raise BackendError("translate_failed") from None
        if len(encoded) > MAX_CUE_TEXT_BYTES:
            # No silent truncation: the host must see the honest failure.
            raise BackendError("translate_failed")
        return value

    # -- shutdown ----------------------------------------------------------

    def shutdown(self) -> None:
        """Idempotent cleanup: environment restored, owned temp removed.

        The backend is terminal afterwards: load() refuses to run again.
        """
        self._cleanup()


def _reject_duplicate_keys(pairs: List) -> Dict[str, Any]:
    seen: Dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError("duplicate object key")
        seen[key] = value
    return seen
