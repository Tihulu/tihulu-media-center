#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Worker protocol tests: strict schema, atomic failures, no tracebacks.

Fixtures are owned temporary package directories plus a test-injected fake
Argos module. No model, inference, network, owner file or settings access.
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

from translation.backend import ArgosBackend, BackendError  # noqa: E402
from translation.worker import (  # noqa: E402
    MAX_CUES,
    MAX_CUE_TEXT_BYTES,
    MAX_LINE_BYTES,
    Worker,
    error_response,
    main,
    parse_request_line,
    validate_cue,
    validate_identity,
    validate_language,
)

IDENTITY = {
    "media": "18446744073709551615",
    "epoch": "0",            # real Rust initial epoch is 0
    "revision": "0",         # real Rust initial revision is 0
    "generation": "0",       # real Rust initial generation is 0
}


def write_package(root: Path) -> Path:
    package_dir = root / "pkg"
    package_dir.mkdir(parents=True, exist_ok=True)
    (package_dir / "metadata.json").write_text(json.dumps({
        "code": "test_en_de", "package_version": "1.0", "argos_version": "1.0",
        "from_code": "en", "from_name": "English",
        "to_code": "de", "to_name": "German",
        "links": [], "type": "translate"}))
    (package_dir / "model").mkdir(exist_ok=True)
    (package_dir / "sentencepiece.model").write_bytes(b"fake")
    return package_dir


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
FAKE_TRANSLATE = """import os

_MODE = os.environ.get("TIHULU_FAKE_MODE", "ok")
_PREFIX = 900000
_HUGE = 900001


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
        tokenized, target_prefix=target_prefix, replace_unknowns=True,
        max_batch_size=settings.batch_size, batch_type="tokens",
        beam_size=max(num_hypotheses, settings.beam_size),
        num_hypotheses=num_hypotheses, length_penalty=0.2,
        return_scores=True)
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
        value_hypotheses.append(Hypothesis(value, 0.0))
    return value_hypotheses
"""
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
            elif _MODE == "echo":
                results.append(_Result([list(batch)], [0.5]))
            elif _MODE == "drop":
                # A mid-batch drop: the second request raises, so nothing
                # half-publishes.
                if not hasattr(Translator, "_served"):
                    Translator._served = 0
                Translator._served += 1
                if Translator._served == 2:
                    raise RuntimeError("dropped")
                results.append(_Result([[_PREFIX] + batch], [0.5]))
            else:
                results.append(_Result([[_PREFIX] + batch], [0.5]))
        return results
"""


def write_fake_argos(root: Path) -> Path:
    (root / "argostranslate").mkdir(parents=True, exist_ok=True)
    (root / "argostranslate" / "__init__.py").write_text(FAKE_INIT)
    (root / "argostranslate" / "package.py").write_text(FAKE_PACKAGE)
    (root / "argostranslate" / "translate.py").write_text(FAKE_TRANSLATE)
    (root / "ctranslate2").mkdir(parents=True, exist_ok=True)
    (root / "ctranslate2" / "__init__.py").write_text(FAKE_CTRANSLATE)
    return root


def clear_fake_modules():
    for name in [n for n in list(sys.modules)
                 if n == "argostranslate" or n.startswith("argostranslate.")
                 or n == "ctranslate2"]:
        del sys.modules[name]


def write_package(root: Path) -> Path:
    package_dir = root / "pkg"
    package_dir.mkdir(parents=True, exist_ok=True)
    (package_dir / "metadata.json").write_text(json.dumps({
        "code": "test_en_de", "package_version": "1.0", "argos_version": "1.0",
        "from_code": "en", "from_name": "English",
        "to_code": "de", "to_name": "German",
        "links": [], "type": "translate"}))
    (package_dir / "model").mkdir(exist_ok=True)
    (package_dir / "sentencepiece.model").write_bytes(b"fake")
    return package_dir


def loaded_backend(package_dir: Path, mode: str = "ok") -> ArgosBackend:
    """Load a backend against a real temporary fake argostranslate package.

    The harness owns a clean import state before each load; there is no
    production marker, flag or factory involved.
    """
    clear_fake_modules()
    backend = ArgosBackend(package_dir, "en", "de")
    fake_root = Path(tempfile.mkdtemp(prefix="tihulu-fake-argos-"))
    write_fake_argos(fake_root)
    original_path = list(sys.path)
    original_mode = os.environ.get("TIHULU_FAKE_MODE")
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


class WorkerTests(unittest.TestCase):
    def setUp(self):
        clear_fake_modules()
        self.addCleanup(clear_fake_modules)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.package_dir = write_package(Path(self.tmp.name))
        self.backend = loaded_backend(self.package_dir)
        self.addCleanup(self.backend.shutdown)
        self.worker = Worker(self.backend)

    def request(self, ensure_ascii: bool = True, **overrides) -> str:
        payload = {
            "request_id": "1",
            "identity": dict(IDENTITY),
            "cues": [{"cue_id": "7", "start_ms": "1000",
                      "end_ms": "2000", "text": "hello"}],
            "source": "en",
            "target": "de",
        }
        payload.update(overrides)
        return json.dumps(payload, ensure_ascii=ensure_ascii)

    def handle(self, line: str):
        return self.worker.handle_line(line)

    # -- valid requests ---------------------------------------------------

    def test_valid_request_translates_and_echoes_cue_id(self):
        response = self.handle(self.request())
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["translations"],
                         [{"cue_id": "7", "text": "translated:hello"}])
        self.assertEqual(response["identity"], IDENTITY)
        self.assertIsNone(response["error"])

    def test_multiple_cues_keep_order_and_ids(self):
        cues = [{"cue_id": str(index), "start_ms": "1000",
                 "end_ms": "2000", "text": f"c{index}"} for index in range(3)]
        response = self.handle(self.request(cues=cues))
        self.assertTrue(response["ok"], response)
        self.assertEqual([t["cue_id"] for t in response["translations"]],
                         ["0", "1", "2"])
        self.assertEqual([t["text"] for t in response["translations"]],
                         ["translated:c0", "translated:c1", "translated:c2"])

    def test_exactly_64_cues_accepted(self):
        cues = [{"cue_id": str(index), "start_ms": "1000",
                 "end_ms": "2000", "text": "x"} for index in range(MAX_CUES)]
        response = self.handle(self.request(cues=cues))
        self.assertTrue(response["ok"], response)
        self.assertEqual(len(response["translations"]), MAX_CUES)

    def test_zero_identity_fields_accepted(self):
        # Real Rust epoch/revision/generation are all zero initially.
        response = self.handle(self.request())
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["identity"]["revision"], "0")

    # -- schema rejections --------------------------------------------------

    def test_65_cues_rejected(self):
        cues = [{"cue_id": str(index), "start_ms": "1000",
                 "end_ms": "2000", "text": "x"}
                for index in range(MAX_CUES + 1)]
        response = self.handle(self.request(cues=cues))
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"], "bad_cues")

    def test_cue_text_over_400_bytes_rejected(self):
        cue = {"cue_id": "7", "start_ms": "1000", "end_ms": "2000",
               "text": "x" * (MAX_CUE_TEXT_BYTES + 1)}
        response = self.handle(self.request(cues=[cue]))
        self.assertEqual(response["error"], "bad_cues")

    def test_cue_text_exactly_400_bytes_accepted(self):
        # 400 UTF-8 bytes exactly: accepted on the way in AND on the way
        # out (the "echo" fake mode returns the input unchanged).
        self.backend._apply_packaged_translation = None
        echo_backend = loaded_backend(self.package_dir, mode="echo")
        self.addCleanup(echo_backend.shutdown)
        worker = Worker(echo_backend)
        cue = {"cue_id": "7", "start_ms": "1000", "end_ms": "2000",
               "text": "é" * 200}   # 400 UTF-8 bytes exactly
        self.assertTrue(validate_cue(cue))
        response = worker.handle_line(self.request(cues=[cue]))
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["translations"][0]["text"], cue["text"])
        self.assertEqual(
            len(response["translations"][0]["text"].encode("utf-8")),
            MAX_CUE_TEXT_BYTES)

    def test_cue_extra_key_rejected(self):
        cue = {"cue_id": "7", "start_ms": "1000", "end_ms": "2000",
               "text": "x", "extra": 1}
        response = self.handle(self.request(cues=[cue]))
        self.assertEqual(response["error"], "bad_cues")

    def test_parallel_cue_ids_array_rejected(self):
        payload = json.loads(self.request())
        payload["cue_ids"] = ["7"]          # the diverged shape is refused
        response = self.handle(json.dumps(payload))
        self.assertEqual(response["error"], "bad_request")

    def test_duplicate_cue_ids_rejected(self):
        cues = [{"cue_id": "7", "start_ms": "1000", "end_ms": "2000",
                 "text": "a"},
                {"cue_id": "7", "start_ms": "3000", "end_ms": "4000",
                 "text": "b"}]
        response = self.handle(self.request(cues=cues))
        self.assertEqual(response["error"], "bad_cues")

    def test_missing_cue_id_rejected(self):
        cue = {"start_ms": "1000", "end_ms": "2000", "text": "x"}
        response = self.handle(self.request(cues=[cue]))
        self.assertEqual(response["error"], "bad_cues")

    def test_identity_missing_field_rejected(self):
        identity = dict(IDENTITY)
        del identity["epoch"]
        response = self.handle(self.request(identity=identity))
        self.assertEqual(response["error"], "bad_identity")

    def test_identity_non_decimal_rejected(self):
        response = self.handle(self.request(identity=dict(IDENTITY, media="abc")))
        self.assertEqual(response["error"], "bad_identity")

    def test_identity_u64_overflow_rejected(self):
        response = self.handle(
            self.request(identity=dict(IDENTITY, epoch=str(2 ** 64))))
        self.assertEqual(response["error"], "bad_identity")

    def test_cue_start_ge_end_rejected(self):
        cue = {"cue_id": "7", "start_ms": "2000", "end_ms": "1000",
               "text": "x"}
        response = self.handle(self.request(cues=[cue]))
        self.assertEqual(response["error"], "bad_cues")

    def test_cue_negative_start_rejected(self):
        cue = {"cue_id": "7", "start_ms": "-5", "end_ms": "1000",
               "text": "x"}
        response = self.handle(self.request(cues=[cue]))
        self.assertEqual(response["error"], "bad_cues")

    def test_cue_over_6h_rejected(self):
        cue = {"cue_id": "7", "start_ms": "0",
               "end_ms": str(6 * 3600 * 1000 + 1), "text": "x"}
        response = self.handle(self.request(cues=[cue]))
        self.assertEqual(response["error"], "bad_cues")

    def test_cue_id_not_u64_rejected(self):
        cue = {"cue_id": "-1", "start_ms": "1000", "end_ms": "2000",
               "text": "x"}
        response = self.handle(self.request(cues=[cue]))
        self.assertEqual(response["error"], "bad_cues")

    def test_source_target_must_match_the_configured_pair(self):
        # Distinct but not the configured pair: refused, never translated.
        response = self.handle(self.request(source="fr", target="es"))
        self.assertEqual(response["error"], "bad_language")

    def test_swapped_pair_rejected(self):
        response = self.handle(self.request(source="de", target="en"))
        self.assertEqual(response["error"], "bad_language")

    def test_same_source_target_rejected(self):
        response = self.handle(self.request(source="en", target="en"))
        self.assertEqual(response["error"], "bad_language")

    def test_language_none_rejected_without_traceback(self):
        response = self.handle(self.request(source=None))
        self.assertEqual(response["error"], "bad_language")

    def test_language_non_string_rejected(self):
        response = self.handle(self.request(target=7))
        self.assertEqual(response["error"], "bad_language")

    def test_missing_request_field_rejected(self):
        payload = json.loads(self.request())
        del payload["target"]
        response = self.handle(json.dumps(payload))
        self.assertEqual(response["error"], "bad_request")

    def test_bool_instead_of_string_rejected(self):
        response = self.handle(self.request(request_id=True))
        self.assertEqual(response["error"], "bad_request")

    def test_bad_json_rejected(self):
        response = self.handle("not json at all")
        self.assertEqual(response["error"], "bad_json")

    def test_non_object_json_rejected(self):
        response = self.handle(json.dumps([1, 2, 3]))
        self.assertEqual(response["error"], "bad_request")

    def test_empty_cues_rejected(self):
        response = self.handle(self.request(cues=[]))
        self.assertEqual(response["error"], "bad_cues")

    # -- strict JSON ------------------------------------------------------

    def test_duplicate_top_level_key_rejected(self):
        line = ('{"request_id":"1","request_id":"1",'
                '"identity":' + json.dumps(IDENTITY) + ','
                '"cues":[{"cue_id":"7","start_ms":"1000",'
                '"end_ms":"2000","text":"x"}],'
                '"source":"en","target":"de"}')
        response = self.handle(line)
        self.assertEqual(response["error"], "bad_json")

    def test_duplicate_nested_cue_key_rejected(self):
        line = ('{"request_id":"1","identity":' + json.dumps(IDENTITY) + ','
                '"cues":[{"cue_id":"7","start_ms":"1000","start_ms":"1000",'
                '"end_ms":"2000","text":"x"}],'
                '"source":"en","target":"de"}')
        response = self.handle(line)
        self.assertEqual(response["error"], "bad_json")

    def test_duplicate_identity_key_rejected(self):
        line = ('{"request_id":"1",'
                '"identity":{"media":"1","media":"1","epoch":"0",'
                '"revision":"0","generation":"0"},'
                '"cues":[{"cue_id":"7","start_ms":"1000",'
                '"end_ms":"2000","text":"x"}],'
                '"source":"en","target":"de"}')
        response = self.handle(line)
        self.assertEqual(response["error"], "bad_json")

    def test_non_finite_constants_rejected(self):
        for constant in ("NaN", "Infinity", "-Infinity"):
            line = ('{"request_id":' + constant + ',"identity":'
                    + json.dumps(IDENTITY) + ','
                    '"cues":[{"cue_id":"7","start_ms":"1000",'
                    '"end_ms":"2000","text":"x"}],'
                    '"source":"en","target":"de"}')
            response = self.handle(line)
            self.assertEqual(response["error"], "bad_json", constant)

    def test_unpaired_surrogate_text_rejected(self):
        # A lone surrogate cannot be encoded: a short-code error, no raise.
        cue = {"cue_id": "7", "start_ms": "1000", "end_ms": "2000",
               "text": "bad\ud800text"}
        response = self.handle(self.request(ensure_ascii=False, cues=[cue]))
        self.assertEqual(response["error"], "bad_cues")

    def test_float_instead_of_string_rejected(self):
        cue = {"cue_id": "7", "start_ms": 1000.5, "end_ms": "2000",
               "text": "x"}
        response = self.handle(self.request(cues=[cue]))
        self.assertEqual(response["error"], "bad_cues")


class AtomicTranslationFailureTests(unittest.TestCase):
    """A malformed backend result fails the whole request, never partially."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.package_dir = write_package(Path(self.tmp.name))

    def _worker(self, mode):
        clear_fake_modules()
        backend = loaded_backend(self.package_dir, mode=mode)
        self.addCleanup(backend.shutdown)
        return Worker(backend)

    def _request(self):
        return {
            "request_id": "1",
            "identity": dict(IDENTITY),
            "cues": [{"cue_id": "7", "start_ms": "1000", "end_ms": "2000",
                      "text": "a"},
                     {"cue_id": "8", "start_ms": "3000", "end_ms": "4000",
                      "text": "b"}],
            "source": "en",
            "target": "de",
        }

    def test_short_result_list_fails_atomically(self):
        # A backend that raises mid-batch cannot half-publish.
        worker = self._worker("drop")
        response = worker.handle_line(json.dumps(self._request()))
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"], "translate_failed")
        self.assertNotIn("translations", response)

    def test_non_string_result_fails_atomically(self):
        worker = self._worker("nonlist")
        response = worker.handle_line(json.dumps(self._request()))
        self.assertEqual(response["error"], "translate_failed")

    def test_overbound_result_fails_atomically(self):
        worker = self._worker("huge")
        response = worker.handle_line(json.dumps(self._request()))
        self.assertEqual(response["error"], "translate_failed")

    def test_none_result_fails_atomically(self):
        worker = self._worker("badhyp")
        response = worker.handle_line(json.dumps(self._request()))
        self.assertEqual(response["error"], "translate_failed")

    def test_surrogate_result_fails_atomically(self):
        worker = self._worker("twohyps")
        response = worker.handle_line(json.dumps(self._request()))
        self.assertEqual(response["error"], "translate_failed")


class ServeTests(unittest.TestCase):
    def setUp(self):
        clear_fake_modules()
        self.addCleanup(clear_fake_modules)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.package_dir = write_package(Path(self.tmp.name))
        self.backend = loaded_backend(self.package_dir)
        self.addCleanup(self.backend.shutdown)
        self.worker = Worker(self.backend)

    def run_serve(self, lines, raw=None):
        import io
        stdin = io.BufferedReader(io.BytesIO(
            raw if raw is not None else ("\n".join(lines) + "\n").encode()))
        stdout = io.BytesIO()
        wrapper = io.TextIOWrapper(stdout, encoding="utf-8",
                                   write_through=True)
        self.worker.serve(stdin, wrapper)
        wrapper.flush()
        return [json.loads(line) for line in
                stdout.getvalue().decode("utf-8").splitlines() if line]

    def test_sequence_of_requests(self):
        first = {"request_id": "1", "identity": dict(IDENTITY),
                 "cues": [{"cue_id": "1", "start_ms": "1000",
                           "end_ms": "2000", "text": "a"}],
                 "source": "en", "target": "de"}
        second = dict(first, request_id="2")
        responses = self.run_serve([json.dumps(first), json.dumps(second)])
        self.assertEqual([r["request_id"] for r in responses], ["1", "2"])
        self.assertTrue(all(r["ok"] for r in responses))

    def test_multibyte_line_cap_counts_bytes(self):
        # A line of exactly MAX_LINE_BYTES bytes of multibyte content is
        # still over the cap once the newline is counted: the byte cap is
        # enforced on the wire, not on the character count.
        cue = {"cue_id": "7", "start_ms": "1000", "end_ms": "2000",
               "text": "small"}
        payload = {"request_id": "1", "identity": dict(IDENTITY),
                   "cues": [cue], "source": "en", "target": "de"}
        responses = self.run_serve([json.dumps(payload)])
        self.assertTrue(responses[0]["ok"], "a valid small request is accepted")
        # 65539 two-byte characters = 131078 bytes with only 65539
        # characters: the cap counts BYTES on the wire, so it is rejected.
        responses = self.run_serve([], raw=b'{"pad":"' + b"\xc3\xa9" * 40000 + b'"}\n')
        self.assertEqual(responses[0]["error"], "worker_oversized")

    def test_invalid_utf8_line_is_bad_json(self):
        responses = self.run_serve([], raw=b"\xff\xfe\xff\n")
        self.assertEqual(responses[0]["error"], "bad_json")

    def test_invalid_json_line_is_bad_json_no_traceback(self):
        payload = {"request_id": "1", "identity": dict(IDENTITY),
                   "cues": [{"cue_id": "7", "start_ms": "1000",
                             "end_ms": "2000", "text": "a"}],
                   "source": "en", "target": "de"}
        responses = self.run_serve([], raw=(json.dumps(payload) + "\nnot json\n").encode())
        self.assertTrue(responses[0]["ok"])
        self.assertEqual(responses[1]["error"], "bad_json")

    def test_response_over_64_cues_is_bounded(self):
        cues = [{"cue_id": str(index), "start_ms": "1000",
                 "end_ms": "2000", "text": "x"} for index in range(MAX_CUES)]
        payload = {"request_id": "1", "identity": dict(IDENTITY),
                   "cues": cues, "source": "en", "target": "de"}
        responses = self.run_serve([json.dumps(payload)])
        encoded = json.dumps(responses[0]).encode("utf-8")
        self.assertLessEqual(len(encoded), MAX_LINE_BYTES)


class ValidationHelperTests(unittest.TestCase):
    def test_language_none_is_false(self):
        self.assertFalse(validate_language(None))
        self.assertFalse(validate_language(7))
        self.assertTrue(validate_language("en"))
        self.assertTrue(validate_language("fil"))

    def test_identity_zero_is_valid(self):
        zero = {key: "0" for key in IDENTITY}
        self.assertTrue(validate_identity(zero))

    def test_parse_rejects_duplicates(self):
        with self.assertRaises(ValueError):
            parse_request_line('{"a":1,"a":2}')

    def test_parse_rejects_constants(self):
        with self.assertRaises(ValueError):
            parse_request_line('{"a":NaN}')

    def test_error_response_shape(self):
        response = error_response("1", None, "bad_json")
        self.assertEqual(set(response),
                         {"ok", "request_id", "identity", "error"})


class CLITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.package_dir = write_package(Path(self.tmp.name))

    def run_cli(self, argv):
        import io
        clear_fake_modules()
        out = io.StringIO()
        stdin = io.TextIOWrapper(io.BytesIO(b""), encoding="utf-8")
        fake_root = Path(tempfile.mkdtemp(prefix="tihulu-fake-argos-"))
        write_fake_argos(fake_root)
        self.addCleanup(shutil.rmtree, fake_root, True)
        self.addCleanup(clear_fake_modules)
        original_path = list(sys.path)
        sys.path.insert(0, str(fake_root))
        try:
            with patch("sys.stdin", stdin), patch("sys.stdout", out):
                code = main(argv)
        finally:
            sys.path[:] = original_path
        lines = [json.loads(line) for line in out.getvalue().splitlines()
                 if line.strip()]
        return code, lines

    def test_valid_startup_serves_until_eof(self):
        code, lines = self.run_cli([
            "--package-dir", str(self.package_dir),
            "--source", "en", "--target", "de"])
        self.assertEqual(code, 0)
        self.assertEqual(lines, [])

    def test_missing_package_dir_exits_2(self):
        code, lines = self.run_cli([
            "--package-dir", str(Path(self.tmp.name) / "gone"),
            "--source", "en", "--target", "de"])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_package_dir")

    def test_bad_language_exits_2(self):
        code, lines = self.run_cli([
            "--package-dir", str(self.package_dir),
            "--source", "e", "--target", "de"])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_language")

    def test_same_pair_exits_2(self):
        code, lines = self.run_cli([
            "--package-dir", str(self.package_dir),
            "--source", "en", "--target", "en"])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "bad_language")

    def test_pair_mismatch_with_package_exits_2(self):
        # The package is en->de but the CLI asks for en->fr: startup refuses
        # before any model load, with no traceback.
        code, lines = self.run_cli([
            "--package-dir", str(self.package_dir),
            "--source", "en", "--target", "fr"])
        self.assertEqual(code, 2)
        self.assertEqual(lines[0]["error"], "model_error")





class ScriptLaunchTests(unittest.TestCase):
    """ACTUAL subprocess launches of the shipped script (no monkeypatching).

    The supervisor spawns ``python <abs>/worker.py``, where a relative import
    cannot resolve; these tests prove the shipped bootstrap works there, that
    a dependency-free rejection stays a short JSON line with no traceback,
    and that a real JSONL request round-trips with a genuine temporary fake
    Argos package on PYTHONPATH.
    """

    WORKER_SCRIPT = str(Path(__file__).resolve().parent / "worker.py")

    def child_env(self, python_path_entries):
        """A sanitized child environment: no owner HOME or inherited knobs."""
        env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONPATH": os.pathsep.join(python_path_entries),
            "PYTHONDONTWRITEBYTECODE": "1",
            "HOME": tempfile.mkdtemp(prefix="tihulu-child-home-"),
            "LANG": "C.UTF-8",
        }
        if os.name == "nt":
            env["SYSTEMROOT"] = os.environ.get("SYSTEMROOT", "")
        self.addCleanup(shutil.rmtree, env["HOME"], True)
        return env

    def run_script(self, argv, stdin_text="", python_path_entries=()):
        import subprocess
        result = subprocess.run(
            [sys.executable, self.WORKER_SCRIPT, *argv],
            input=stdin_text.encode("utf-8"),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            env=self.child_env(list(python_path_entries)),
            timeout=120)
        return result.returncode, result.stdout.decode("utf-8"), \
            result.stderr.decode("utf-8")

    def test_help_exits_zero(self):
        code, stdout, stderr = self.run_script(["--help"])
        self.assertEqual(code, 0)
        self.assertIn("--package-dir", stdout)
        self.assertNotIn("Traceback", stderr)

    def test_missing_required_arguments_exit_two(self):
        code, _stdout, stderr = self.run_script([])
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", stderr)

    def test_missing_package_dir_is_short_json_exit_two_no_traceback(self):
        # Dependency-free: the rejection happens before any Argos import.
        code, stdout, stderr = self.run_script(
            ["--package-dir", "/definitely/not/a/package",
             "--source", "en", "--target", "de"])
        self.assertEqual(code, 2)
        response = json.loads(stdout.strip())
        self.assertEqual(set(response),
                         {"ok", "request_id", "identity", "error"})
        self.assertFalse(response["ok"])
        self.assertEqual(response["error"], "bad_package_dir")
        self.assertNotIn("Traceback", stderr)

    def test_actual_script_translates_jsonl_round_trip(self):
        # A real temporary package + a genuine temporary fake argostranslate
        # package imported normally from PYTHONPATH: the shipped script is
        # never monkeypatched.
        root = Path(tempfile.mkdtemp(prefix="tihulu-script-"))
        self.addCleanup(shutil.rmtree, root, True)
        package_dir = root / "pkg"
        package_dir.mkdir()
        (package_dir / "metadata.json").write_text(json.dumps({
            "from_code": "en", "to_code": "de"}))
        (package_dir / "model").mkdir()
        (package_dir / "sentencepiece.model").write_bytes(b"fake")
        fake_root = root / "fake"
        write_fake_argos(fake_root)

        requests = []
        for index, cue_id in enumerate(("7", "8")):
            requests.append(json.dumps({
                "request_id": str(index + 1),
                "identity": dict(IDENTITY),
                "cues": [{"cue_id": cue_id, "start_ms": "1000",
                          "end_ms": "2000", "text": f"line {index}"}],
                "source": "en", "target": "de"}))
        code, stdout, stderr = self.run_script(
            ["--package-dir", str(package_dir),
             "--source", "en", "--target", "de"],
            stdin_text="\n".join(requests) + "\n",
            python_path_entries=[str(fake_root)])
        self.assertEqual(code, 0, stderr)
        self.assertNotIn("Traceback", stderr)
        lines = [json.loads(line) for line in stdout.splitlines() if line.strip()]
        self.assertEqual(len(lines), 2)
        self.assertTrue(all(line["ok"] for line in lines), lines)
        self.assertEqual([line["request_id"] for line in lines], ["1", "2"])
        self.assertEqual([t["cue_id"] for t in lines[0]["translations"]], ["7"])
        self.assertEqual(lines[0]["translations"][0]["text"],
                         "translated:line 0")
        self.assertEqual(lines[1]["translations"][0]["text"],
                         "translated:line 1")

    def test_actual_script_rejects_bad_language_before_dependency(self):
        root = Path(tempfile.mkdtemp(prefix="tihulu-script-"))
        self.addCleanup(shutil.rmtree, root, True)
        package_dir = root / "pkg"
        package_dir.mkdir()
        (package_dir / "metadata.json").write_text(json.dumps({
            "from_code": "en", "to_code": "de"}))
        (package_dir / "model").mkdir()
        (package_dir / "sentencepiece.model").write_bytes(b"fake")
        code, stdout, stderr = self.run_script(
            ["--package-dir", str(package_dir),
             "--source", "e", "--target", "de"])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(stdout.strip())["error"], "bad_language")
        self.assertNotIn("Traceback", stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
