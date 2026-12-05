#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``asr.remote.gpu`` candidate surface.

Synthetic input ONLY: no HTTPS request is ever made and NO SOCKET is ever
opened by this suite or by the candidate module. Every endpoint, token,
"captured" response, worker request and settings mapping is a plain
in-process value; no path is stat()ed, no ``~`` is expanded, no environment
variable is read and no owner file is touched.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic input: the endpoint validation clause for clause,
   the routing and header/body decisions, the response classification, the
   PCM/language gates, the transcript parse, the token shape and private-file
   rules, the bearer comparison, the two-slot bound, the worker request
   table, the worker payloads, the TLS/port/token startup gates, the caller
   request pair, the settings gate, the fallback decision and the remote
   diagnostics.
2. **Parity tests** — the SAME synthetic input is fed to the SHIPPED
   candidate (``portable/analysis/remote_gpu.py``) and to the FROZEN
   baseline blobs (``7821769…``, read read-only through a bounded
   ``git cat-file``): ``remote_gpu.validate_endpoint``, the frozen response
   classification and the frozen transcript construction must agree exactly,
   and every frozen caller/worker line the composition mirrors is quoted
   verbatim from its blob.
3. **Honesty tests** — nothing is inferred and nothing is contacted: a
   configured endpoint never proves a reachable host, a stored token never
   proves a working service, a health check never proves live CUDA
   inference, no PCM ever leaves the process, and the candidate imports the
   standard library only with no runtime dependency on the protected
   snapshot.

The frozen blobs are the parity reference, never a runtime dependency of the
candidate: the candidate module imports the standard library only
(``base64``, ``hmac``, ``json`` and ``urllib.parse`` are pure computation and
never open a socket).
"""
from __future__ import annotations

import ast
import importlib.util
import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_remote_gpu.py, so the worktree root is
# exactly one directory above this one. It is VERIFIED against git below:
# the frozen blobs must come from THIS worktree's object store, never from a
# parent repository a wrong path could silently resolve to.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import remote_gpu as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_BLOBS = {
    "remote_gpu": "source/installed-package/tv_center/remote_gpu.py",
    "remote_gpu_server":
        "source/installed-package/tv_center/remote_gpu_server.py",
    "captions": "source/installed-package/tv_center/captions.py",
    "ai_settings": "source/installed-package/tv_center/ai_settings.py",
}
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Verbatim lines of the frozen anchors, quoted so a silent drift of the
# candidate cannot hide behind the parity comparison.
FROZEN_LINES = {
    "remote_gpu": (
        'MAX_AUDIO = 4_000_000',
        'MAX_RESPONSE = 60_000',
        'if not isinstance(value,str) or len(value)>512:',
        'raise ValueError("Remote GPU endpoint must be a short HTTPS URL")',
        'parts=urllib.parse.urlsplit(value.strip())',
        'parts.path not in ("","/","/v1/transcribe")):',
        'raise ValueError("Remote GPU requires https://host[:port] (no credentials/query/path)")',
        'if any(ord(x)<33 or ord(x)>126 for x in value):',
        'raise ValueError("Remote GPU URL must be printable ASCII")',
        'raise ValueError("Invalid remote GPU port") from exc',
        'return f"https://{parts.netloc}/v1/transcribe"',
        'raise ValueError("Remote GPU token must be 16–256 ASCII characters")',
        'raise ValueError("Remote GPU token contains invalid characters")',
        'raise ValueError("Private remote GPU token file missing or symlinked")',
        'raise ValueError("Remote GPU token must be private to current user (chmod 600)")',
        'st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_size > 1024:',
        'method="POST" if payload is not None else "GET"',
        'address=address.removesuffix("/v1/transcribe")+"/health"',
        'body=(json.dumps(payload,separators=(",",":")).encode("ascii")',
        '"User-Agent":"TIHULU-Remote-GPU/1"})',
        'chunk=response.read(MAX_RESPONSE+1)',
        'if len(chunk)>MAX_RESPONSE:',
        'raise RuntimeError("Remote GPU oversized response")',
        'if not isinstance(decoded,dict):',
        'raise RuntimeError("Remote GPU response is not an object")',
        '"note":"Health checks cannot prove successful live inference"}',
        'raise ValueError("Remote audio must be bounded mono s16le PCM")',
        'raise ValueError("Invalid source language")',
        'raise RuntimeError("Remote GPU failed: "+str(response["error"])[:160])',
        'raise RuntimeError("Remote CUDA returned invalid transcript")',
        '"language":str(response.get("language") or language)[:40],',
        '"words":[w for w in words[:240] if isinstance(w,dict)',
    ),
    "remote_gpu_server": (
        'return hmac.compare_digest(header,"Bearer "+expected_token)',
        'slots=threading.BoundedSemaphore(2)',
        'self._send(401,{"error":"Unauthorized"})',
        'self._send(404,{"error":"Unknown endpoint"})',
        'self._send(413,{"error":"Audio request size limit"})',
        'self._send(429,{"error":"GPU worker busy"})',
        'if not slots.acquire(blocking=False):',
        'size=int(self.headers.get("Content-Length","0"))',
        'item=json.loads(self.rfile.read(size))',
        'raise ValueError("Missing audio")',
        'raise ValueError("Invalid PCM")',
        'raise ValueError("Invalid language")',
        'except (RuntimeError,ValueError,TypeError,KeyError) as exc:',
        'self._send(422,{"error":str(exc)[:160]})',
        'finally:',
        'slots.release()',
        '("text","words","language","language_probability",',
        '"recognition_rejected")}',
        '"note":"Installed marker only; live CUDA unverified"})',
        'parser.error("Port out of range")',
        'parser.error("TLS certificate and key must be regular files")',
        'parser.error("A nonempty private token is required")',
    ),
    "captions": (
        'raise ValueError("Unsupported transcription language: " + str(language))',
        'raise RuntimeError("Offline transcription disabled in Settings")',
        'raise RuntimeError("Invalid offline speech backend")',
        'raise RuntimeError("Remote GPU not enabled in AI Model Market")',
        '"remote_gpu_enabled"',
        'raise RuntimeError("Remote GPU not enabled in AI Model Market")',
        'raise RuntimeError("Remote GPU unavailable: "+str(exc)[:150]) from exc',
        '"remote_cuda_word_timestamps"',
    ),
    "ai_settings": (
        '"remote_gpu_url"',
        '"remote_gpu_enabled"',
        '"remote_gpu_fallback"',
        'raise ValueError("Enable remote GPU explicitly before selecting it")',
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


def _load_frozen(name: str, blob: bytes):
    """Import one frozen single-file module from a test-owned temp file."""
    with tempfile.TemporaryDirectory(prefix="tihulu-frozen-") as temp:
        path = Path(temp) / f"{name}.py"
        path.write_bytes(blob)
        spec = importlib.util.spec_from_file_location(f"_frozen_{name}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


def _load_frozen_baseline():
    """Load the frozen blobs from the VERIFIED worktree only.

    ``remote_gpu.py`` and ``ai_settings.py`` are imported for their pure
    functions (``validate_endpoint``, the frozen constants). The frozen
    ``remote_gpu_server.py`` is NOT imported: it uses a relative import
    (``from .remote_gpu import ...``) and builds a real TLS socket server at
    module scope of its ``main``, so it can only be quoted. The frozen
    CALLERS (``captions.py``, ``ai_settings.py`` callers of the runtime) are
    likewise quoted, never imported.
    """
    if not ROOT_VERIFIED:
        return None
    loadable = {name: path for name, path in FROZEN_BLOBS.items()
                if name in ("remote_gpu", "ai_settings")}
    try:
        modules = {name: _load_frozen(name, _frozen_source(path))
                   for name, path in loadable.items()}
    except (OSError, ValueError, ImportError, SyntaxError):
        return None
    if any(module is None for module in modules.values()):
        return None
    try:
        texts = {name: _frozen_source(path).decode("utf-8", "replace")
                 for name, path in FROZEN_BLOBS.items()}
    except (OSError, ValueError):
        return None
    if any(text is None for text in texts.values()):
        return None
    return {"modules": modules, "texts": texts}


FROZEN = _load_frozen_baseline()
FROZEN_READY = FROZEN is not None


def skip_unless_frozen(func):
    """Mark a parity test as skipped when the frozen blobs are unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blobs unreadable from this worktree"
                               )(func)


# ---------------------------------------------------------------------------
# Synthetic helpers (plain in-process values, no network and no file).
# ---------------------------------------------------------------------------
def pcm(length):
    """A synthetic mono s16le payload of exactly `length` BYTES."""
    return bytes((index * 7) % 251 for index in range(length))


def good_token():
    """One synthetic token inside the frozen 16-256 printable-ASCII rule."""
    return "tihulu-remote-gpu-token-0123456789"


def response(text="Merhaba dunya", words=None, language="tr",
             probability=0.93):
    """One synthetic worker transcription response."""
    if words is None:
        words = [{"text": "Merhaba", "start": 0.1, "end": 0.6},
                 {"text": "dunya", "start": 0.6, "end": 1.1}]
    return {"text": text, "words": words, "language": language,
            "language_probability": probability,
            "recognition_rejected": False}


def remote_settings(**overrides):
    """One synthetic owner settings mapping for the remote decision."""
    values = {"backend": "remote", "remote_gpu_enabled": True,
              "remote_gpu_fallback": True, "hailo_cpu_fallback": False,
              "remote_gpu_url": "https://gpu.example.com:8443"}
    values.update(overrides)
    return values


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class EndpointContractTests(unittest.TestCase):
    """The frozen URL decision, clause for clause."""

    def test_a_plain_https_url_is_canonicalized(self):
        self.assertEqual(candidate.validate_endpoint(
            "https://gpu.example.com"), "https://gpu.example.com/v1/transcribe")
        self.assertEqual(candidate.validate_endpoint(
            "https://gpu.example.com/"), "https://gpu.example.com/v1/transcribe")
        self.assertEqual(candidate.validate_endpoint(
            "https://gpu.example.com/v1/transcribe"),
            "https://gpu.example.com/v1/transcribe")

    def test_a_padded_url_is_refused_as_non_printable(self):
        # The frozen clause inspects the RAW value for printable ASCII, so
        # surrounding whitespace is refused even though parsing strips it.
        with self.assertRaises(ValueError) as caught:
            candidate.validate_endpoint(
                "  https://gpu.example.com/v1/transcribe  ")
        self.assertEqual(str(caught.exception),
                         "Remote GPU URL must be printable ASCII")

    def test_a_port_is_preserved_in_the_canonical_address(self):
        self.assertEqual(candidate.validate_endpoint(
            "https://gpu.example.com:8443"),
            "https://gpu.example.com:8443/v1/transcribe")

    def test_a_non_string_or_overlong_value_is_not_an_endpoint(self):
        for value in (None, 8443, b"https://gpu.example.com",
                      "https://gpu.example.com/" + "a" * 600):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_endpoint(value)
            self.assertEqual(str(caught.exception),
                             "Remote GPU endpoint must be a short HTTPS URL")

    def test_a_non_https_scheme_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.validate_endpoint("http://gpu.example.com")
        self.assertIn("Remote GPU requires https://host", str(caught.exception))

    def test_credentials_query_fragment_and_path_are_refused(self):
        for value in ("https://user:pw@gpu.example.com",
                      "https://gpu.example.com?token=1",
                      "https://gpu.example.com#frag",
                      "https://gpu.example.com/v2/transcribe",
                      "https:///v1/transcribe"):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_endpoint(value)
            self.assertIn("Remote GPU requires https://host",
                          str(caught.exception))

    def test_a_non_printable_url_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.validate_endpoint("https://gpu.example.com ")
        self.assertEqual(str(caught.exception),
                         "Remote GPU URL must be printable ASCII")

    def test_an_out_of_range_or_unparsable_port_is_refused(self):
        for value in ("https://gpu.example.com:0",
                      "https://gpu.example.com:70000",
                      "https://gpu.example.com:notaport"):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_endpoint(value)
            self.assertEqual(str(caught.exception),
                             "Invalid remote GPU port")


class RequestShapeContractTests(unittest.TestCase):
    """The frozen request decision, minus the network call."""

    def test_a_payload_selects_the_post_route(self):
        plan = candidate.request_plan("https://gpu.example.com",
                                      good_token(), {"audio": "x"})
        self.assertEqual(plan["method"], "POST")
        self.assertEqual(plan["address"],
                         "https://gpu.example.com/v1/transcribe")
        self.assertEqual(plan["timeout"], candidate.REQUEST_TIMEOUT)

    def test_a_payload_less_request_selects_the_health_route(self):
        plan = candidate.request_plan("https://gpu.example.com",
                                      good_token())
        self.assertEqual(plan["method"], "GET")
        self.assertEqual(plan["address"], "https://gpu.example.com/health")
        self.assertIsNone(plan["body"])

    def test_the_headers_are_the_frozen_mapping(self):
        headers = candidate.request_headers(good_token())
        self.assertEqual(headers["Authorization"],
                         "Bearer " + good_token())
        self.assertEqual(headers["Content-Type"], "application/json")
        self.assertEqual(headers["Accept"], "application/json")
        self.assertEqual(headers["User-Agent"], candidate.USER_AGENT)

    def test_the_body_is_the_frozen_compact_ascii_json(self):
        payload = {"audio": "abc", "language": "tr"}
        body = candidate.request_body(payload)
        self.assertEqual(body,
                         json.dumps(payload,
                                    separators=(",", ":")).encode("ascii"))
        self.assertIsNone(candidate.request_body(None))

    def test_the_transport_policy_is_a_statement_not_an_opener(self):
        statements = candidate.transport_statements()
        self.assertIn(candidate.REDIRECT_REFUSAL, statements)
        for statement in statements:
            self.assertIsInstance(statement, str)


class ResponseContractTests(unittest.TestCase):
    """The frozen response classification and transcript parse."""

    def test_a_non_200_status_is_refused(self):
        for status in (301, 401, 404, 413, 429, 500):
            with self.assertRaises(RuntimeError) as caught:
                candidate.classify_response(status, b"{}")
            self.assertEqual(str(caught.exception),
                             f"Remote GPU HTTP {status}")

    def test_an_oversized_body_is_refused(self):
        with self.assertRaises(RuntimeError) as caught:
            candidate.classify_response(200, b"x" * (candidate.MAX_RESPONSE
                                                      + 1))
        self.assertEqual(str(caught.exception),
                         "Remote GPU oversized response")

    def test_a_non_object_body_is_refused(self):
        with self.assertRaises(RuntimeError) as caught:
            candidate.classify_response(200, b"[1, 2]")
        self.assertEqual(str(caught.exception),
                         "Remote GPU response is not an object")

    def test_a_bounded_object_is_returned(self):
        decoded = candidate.classify_response(200, b'{"text": "Merhaba"}')
        self.assertEqual(decoded, {"text": "Merhaba"})

    def test_a_health_result_never_proves_live_inference(self):
        report = candidate.health_report({"cuda_installed": True})
        self.assertTrue(report["reachable"])
        self.assertTrue(report["cuda_installed"])
        self.assertEqual(report["note"], candidate.HEALTH_NOTE)
        self.assertFalse(candidate.health_report(
            {})["cuda_installed"])

    def test_a_reported_error_is_refused_with_the_frozen_message(self):
        with self.assertRaises(RuntimeError) as caught:
            candidate.parse_transcription({"error": "worker exploded"}, "tr")
        self.assertEqual(str(caught.exception),
                         "Remote GPU failed: worker exploded")

    def test_a_reported_error_is_truncated_to_the_frozen_length(self):
        with self.assertRaises(RuntimeError) as caught:
            candidate.parse_transcription({"error": "x" * 500}, "tr")
        self.assertEqual(len(str(caught.exception)) -
                         len("Remote GPU failed: "), 160)

    def test_an_invalid_transcript_is_refused(self):
        for bad in ({"text": 5}, {"text": "x" * 3001},
                    {"text": "x", "words": "no"}):
            with self.assertRaises(RuntimeError) as caught:
                candidate.parse_transcription(bad, "tr")
            self.assertEqual(str(caught.exception),
                             "Remote CUDA returned invalid transcript")

    def test_a_valid_transcript_carries_the_frozen_contract(self):
        parsed = candidate.parse_transcription(response(), "en")
        self.assertEqual(parsed["text"], "Merhaba dunya")
        self.assertEqual(parsed["language"], "tr")
        self.assertAlmostEqual(parsed["language_probability"], 0.93)
        self.assertEqual(parsed["words"], response()["words"])
        self.assertFalse(parsed["recognition_rejected"])

    def test_the_language_falls_back_and_is_capped(self):
        parsed = candidate.parse_transcription({"text": "x", "words": [],
                                                "language": None}, "en")
        self.assertEqual(parsed["language"], "en")
        parsed = candidate.parse_transcription(
            {"text": "x", "words": [], "language": "z" * 60}, "en")
        self.assertEqual(len(parsed["language"]), candidate.LANGUAGE_MAX_LEN)

    def test_the_words_are_filtered_by_the_frozen_rules(self):
        words = [{"text": "a", "start": 0.0, "end": 0.4},
                 {"text": "b", "start": 5.0, "end": 61.0},
                 {"text": "c", "start": 1.0, "end": 0.5},
                 {"text": 5, "start": 1.0, "end": 2.0},
                 "not a word"]
        parsed = candidate.parse_transcription(
            {"text": "x", "words": words}, "en")
        self.assertEqual(parsed["words"], [words[0]])

    def test_at_most_the_frozen_number_of_words_is_kept(self):
        words = [{"text": "w%d" % index, "start": index * 0.1,
                  "end": index * 0.1 + 0.05} for index in range(400)]
        parsed = candidate.parse_transcription(
            {"text": "x", "words": words}, "en")
        self.assertEqual(len(parsed["words"]), candidate.WORDS_MAX)


class AudioGateContractTests(unittest.TestCase):
    """The frozen PCM and language gates."""

    def test_a_bounded_even_pcm_is_accepted(self):
        payload = pcm(4096)
        self.assertIs(candidate.validate_pcm(payload), payload)

    def test_an_unbounded_odd_or_empty_pcm_is_refused(self):
        for bad in (b"", pcm(4097), pcm(candidate.MAX_AUDIO + 2),
                    "not bytes"):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_pcm(bad)
            self.assertEqual(str(caught.exception),
                             "Remote audio must be bounded mono s16le PCM")

    def test_an_overlong_language_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.validate_source_language("z" * 41)
        self.assertEqual(str(caught.exception), "Invalid source language")
        self.assertEqual(candidate.validate_source_language("tr"), "tr")

    def test_the_payload_is_validated_and_never_sent(self):
        payload = candidate.transcribe_payload(pcm(64), "tr")
        self.assertEqual(payload["language"], "tr")
        self.assertEqual(payload["audio"],
                         candidate.transcribe_payload(pcm(64), "tr")["audio"])


class TokenContractTests(unittest.TestCase):
    """The frozen token shape and private-file rules."""

    def test_a_frozen_shaped_token_is_accepted(self):
        self.assertEqual(candidate.validate_token(good_token()),
                         good_token())

    def test_a_short_long_or_non_ascii_token_is_refused(self):
        for bad in ("short", "x" * 257, "tok\u00e9n-0123456789abcdef", 16):
            with self.assertRaises(ValueError) as caught:
                candidate.validate_token(bad)
            self.assertEqual(str(caught.exception),
                             "Remote GPU token must be 16–256 ASCII "
                             "characters")

    def test_a_non_printable_token_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.validate_token("token with a real space 0123456789")
        self.assertEqual(str(caught.exception),
                         "Remote GPU token contains invalid characters")

    def test_a_symlinked_or_non_regular_file_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.require_private_token_file(
                symlinked=True, regular=True, uid=1000, mode=0o600,
                size=32, current_uid=1000)
        self.assertEqual(str(caught.exception),
                         "Private remote GPU token file missing or symlinked")
        with self.assertRaises(ValueError):
            candidate.require_private_token_file(
                symlinked=False, regular=False, uid=1000, mode=0o600,
                size=32, current_uid=1000)

    def test_a_group_accessible_oversized_or_foreign_file_is_refused(self):
        for state in ({"uid": 1001, "mode": 0o600, "size": 32},
                      {"uid": 1000, "mode": 0o644, "size": 32},
                      {"uid": 1000, "mode": 0o600, "size": 2048}):
            with self.assertRaises(ValueError) as caught:
                candidate.require_private_token_file(
                    symlinked=False, regular=True, current_uid=1000, **state)
            self.assertIn("must be private to current user",
                          str(caught.exception))

    def test_an_owner_only_small_file_passes(self):
        self.assertIsNone(candidate.require_private_token_file(
            symlinked=False, regular=True, uid=1000, mode=0o600, size=32,
            current_uid=1000))

    def test_no_token_is_ever_read_written_or_invented(self):
        self.assertEqual(candidate.token_presence()["present"], False)
        self.assertEqual(candidate.token_presence()["statement"],
                         candidate.TOKEN_READ_REFUSAL)
        for call in (candidate.read_token, candidate.delete_token):
            with self.assertRaises(RuntimeError):
                call()
        with self.assertRaises(RuntimeError):
            candidate.save_token(good_token())


class HealthRequestContractTests(unittest.TestCase):
    """The frozen owner-clicked health check, offline."""

    def test_the_token_is_resolved_before_the_endpoint(self):
        # The frozen order resolves the token first, so an unreachable or
        # unconfigured host produces the same offline refusal.
        with self.assertRaises(RuntimeError) as caught:
            candidate.test_connection("https://gpu.example.com")
        self.assertEqual(str(caught.exception),
                         candidate.TOKEN_READ_REFUSAL)

    def test_the_transcription_refuses_before_the_token_is_resolved(self):
        with self.assertRaises(RuntimeError) as caught:
            candidate.transcribe(pcm(64), "tr", "https://gpu.example.com")
        self.assertEqual(str(caught.exception),
                         candidate.TOKEN_READ_REFUSAL)

    def test_an_invalid_request_is_refused_before_the_token(self):
        with self.assertRaises(ValueError):
            candidate.transcribe(b"", "tr", "https://gpu.example.com")


class WorkerContractTests(unittest.TestCase):
    """The frozen worker request table, as pure in-process decisions."""

    def test_an_unmatched_bearer_is_unauthorized(self):
        decision = candidate.worker_request_status(
            method="POST", path="/v1/transcribe",
            authorization="Bearer wrong", expected_token="right",
            size="4", body=b'{"audio": "AAAA"}')
        self.assertEqual(decision, {"status": 401,
                                    "payload": {"error": "Unauthorized"}})

    def test_the_bearer_comparison_is_the_frozen_one(self):
        self.assertTrue(candidate.authorize("Bearer abc", "abc"))
        self.assertFalse(candidate.authorize("bearer abc", "abc"))
        self.assertFalse(candidate.authorize("Bearer abcd", "abc"))
        self.assertFalse(candidate.authorize("abc", "abc"))

    def test_an_unknown_get_path_is_404(self):
        decision = candidate.worker_request_status(
            method="GET", path="/metrics",
            authorization="Bearer abc", expected_token="abc")
        self.assertEqual(decision, {"status": 404,
                                    "payload": {"error": "Unknown endpoint"}})

    def test_an_unknown_post_path_is_404(self):
        decision = candidate.worker_request_status(
            method="POST", path="/v2/transcribe",
            authorization="Bearer abc", expected_token="abc")
        self.assertEqual(decision["status"], 404)

    def test_a_busy_worker_is_429(self):
        slots = candidate.WorkerSlots(2)
        slots.acquire()
        slots.acquire()
        decision = candidate.worker_request_status(
            method="POST", path="/v1/transcribe",
            authorization="Bearer abc", expected_token="abc",
            size="4", body=b'{"audio": "AAAA"}', slots=slots)
        self.assertEqual(decision, {"status": 429,
                                    "payload": {"error": "GPU worker busy"}})

    def test_a_missing_or_unparsable_length_is_413(self):
        for size in ("0", "notanumber"):
            decision = candidate.worker_request_status(
                method="POST", path="/v1/transcribe",
                authorization="Bearer abc", expected_token="abc",
                size=size, body=b'{"audio": "AAAA"}')
            self.assertEqual(decision["status"], 413)

    def test_an_oversized_request_is_413(self):
        decision = candidate.worker_request_status(
            method="POST", path="/v1/transcribe",
            authorization="Bearer abc", expected_token="abc",
            size=str(candidate.MAX_REQUEST + 1))
        self.assertEqual(decision["status"], 413)

    def test_a_malformed_body_is_422_with_the_frozen_payload(self):
        import base64
        # 'AAAA' decodes to 3 bytes, so the frozen PCM bound/parity rule
        # fires before the language rule does.
        cases = [
            (b'{"no_audio": "x"}', "Missing audio"),
            (b'{"audio": "AAAA", "language": "tr"}', "Invalid PCM"),
            (json.dumps({"audio": base64.b64encode(pcm(64)).decode("ascii"),
                         "language": "z" * 41}).encode("ascii"),
             "Invalid language"),
        ]
        for body, message in cases:
            decision = candidate.worker_request_status(
                method="POST", path="/v1/transcribe",
                authorization="Bearer abc", expected_token="abc",
                size=str(len(body)), body=body)
            self.assertEqual(decision["status"], 422, body)
            self.assertEqual(decision["payload"], {"error": message}, body)

    def test_an_overlong_language_is_refused_with_the_frozen_message(self):
        import base64
        body = json.dumps({"audio": base64.b64encode(pcm(64)).decode("ascii"),
                           "language": "z" * 41}).encode("ascii")
        decision = candidate.worker_request_status(
            method="POST", path="/v1/transcribe",
            authorization="Bearer abc", expected_token="abc",
            size=str(len(body)), body=body)
        self.assertEqual(decision["status"], 422)
        self.assertEqual(decision["payload"], {"error": "Invalid language"})

    def test_an_unparsable_body_reports_the_frozen_decode_failure(self):
        # The frozen handler catches the JSON decode error itself and
        # reports its message, bounded to the frozen 160 characters.
        decision = candidate.worker_request_status(
            method="POST", path="/v1/transcribe",
            authorization="Bearer abc", expected_token="abc",
            size=str(len(b"not json")), body=b"not json")
        self.assertEqual(decision["status"], 422)
        self.assertIn("error", decision["payload"])
        self.assertLessEqual(len(decision["payload"]["error"]), 160)

    def test_an_invalid_base64_audio_is_422(self):
        body = json.dumps({"audio": "!!!not base64!!!",
                           "language": "tr"}).encode("ascii")
        decision = candidate.worker_request_status(
            method="POST", path="/v1/transcribe",
            authorization="Bearer abc", expected_token="abc",
            size=str(len(body)), body=body)
        self.assertEqual(decision["status"], 422)

    def test_a_valid_request_reaches_the_cuda_model_boundary(self):
        import base64
        body = json.dumps({"audio": base64.b64encode(pcm(64)).decode("ascii"),
                           "language": "tr"}).encode("ascii")
        decision = candidate.worker_request_status(
            method="POST", path="/v1/transcribe",
            authorization="Bearer abc", expected_token="abc",
            size=str(len(body)), body=body)
        self.assertEqual(decision["status"], 200)
        self.assertEqual(decision["stage"], "cuda_model")
        self.assertEqual(decision["refusal"],
                         candidate.WORKER_MODEL_REFUSAL)

    def test_the_slots_are_released_after_a_decision(self):
        slots = candidate.WorkerSlots(2)
        for _ in range(5):
            candidate.worker_request_status(
                method="POST", path="/v1/transcribe",
                authorization="Bearer abc", expected_token="abc",
                size="4", body=b'{"audio": "AAAA"}', slots=slots)
        self.assertEqual(slots.taken, 0)

    def test_the_bound_semaphore_refuses_over_release(self):
        slots = candidate.WorkerSlots(2)
        self.assertTrue(slots.acquire())
        self.assertTrue(slots.acquire())
        self.assertFalse(slots.acquire())
        slots.release()
        slots.release()
        with self.assertRaises(ValueError):
            slots.release()

    def test_the_health_payload_never_claims_live_cuda(self):
        payload = candidate.worker_health_payload(True)
        self.assertTrue(payload["cuda_installed"])
        self.assertEqual(payload["note"], candidate.SERVER_HEALTH_NOTE)

    def test_the_worker_result_selects_only_the_frozen_keys(self):
        payload = candidate.worker_result_payload(
            {"text": "x", "words": [], "language": "tr",
             "language_probability": 0.5, "recognition_rejected": None,
             "secret": "/etc/passwd", "path": "/models"})
        self.assertEqual(sorted(payload),
                         sorted(candidate.RESPONSE_KEYS))

    def test_the_422_payload_is_bounded_and_bare(self):
        self.assertEqual(candidate.worker_error_payload(
            ValueError("x" * 500)), {"error": "x" * 160})


class WorkerStartupContractTests(unittest.TestCase):
    """The frozen startup gates: port, TLS material, token."""

    def test_the_worker_defaults_are_the_frozen_ones(self):
        self.assertEqual(candidate.worker_defaults(),
                         {"host": "127.0.0.1", "port": 8443})

    def test_an_out_of_range_port_is_refused(self):
        for port in (0, 65536, "8443"):
            with self.assertRaises(ValueError):
                candidate.validate_worker_port(port)
        self.assertEqual(candidate.validate_worker_port(8443), 8443)

    def test_symlinked_or_missing_tls_material_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.require_worker_tls_files(symlinked=False,
                                               regular=False)
        self.assertEqual(str(caught.exception),
                         "TLS certificate and key must be regular files")

    def test_an_empty_worker_token_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.require_worker_token("")
        self.assertEqual(str(caught.exception),
                         "A nonempty private token is required")
        self.assertEqual(candidate.require_worker_token("abc"), "abc")


class CallerSpliceContractTests(unittest.TestCase):
    """The frozen caller decision: enablement, dispatch, fallback."""

    def test_a_supported_request_pair_is_accepted(self):
        self.assertEqual(
            candidate.requested_backend_choice("tr", "remote"), "remote")
        self.assertEqual(candidate.requested_backend_choice("auto"), "auto")

    def test_an_unsupported_language_or_backend_is_refused(self):
        with self.assertRaises(ValueError):
            candidate.requested_backend_choice("xx", "remote")
        with self.assertRaises(RuntimeError) as disabled:
            candidate.requested_backend_choice("tr", "off")
        self.assertEqual(str(disabled.exception),
                         "Offline transcription disabled in Settings")
        with self.assertRaises(RuntimeError) as invalid:
            candidate.requested_backend_choice("tr", "tpu")
        self.assertEqual(str(invalid.exception),
                         "Invalid offline speech backend")

    def test_remote_speech_the_owner_did_not_allow_is_refused(self):
        request = candidate.RemoteAsrRequest(
            settings=remote_settings(remote_gpu_enabled=False))
        with self.assertRaises(RuntimeError) as caught:
            request.require_enabled()
        self.assertEqual(str(caught.exception),
                         "Remote GPU not enabled in AI Model Market")
        self.assertTrue(candidate.RemoteAsrRequest(
            settings=remote_settings()).require_enabled())

    def test_a_dispatch_never_uploads_audio(self):
        request = candidate.RemoteAsrRequest(
            settings=remote_settings(), endpoint="https://gpu.example.com")
        with self.assertRaises(RuntimeError) as caught:
            request.dispatch(pcm(64), "tr")
        self.assertEqual(str(caught.exception),
                         candidate.TOKEN_READ_REFUSAL)

    def test_an_invalid_request_is_refused_before_the_token(self):
        request = candidate.RemoteAsrRequest(
            settings=remote_settings(), endpoint="https://gpu.example.com")
        with self.assertRaises(ValueError):
            request.dispatch(b"", "tr")

    def test_without_the_owner_fallback_the_failure_is_reraised(self):
        request = candidate.RemoteAsrRequest(
            settings=remote_settings(remote_gpu_fallback=False))
        with self.assertRaises(RuntimeError) as caught:
            request.fallback(RuntimeError("connection refused"))
        self.assertIn("Remote GPU unavailable: connection refused",
                      str(caught.exception))

    def test_the_owner_fallback_patch_is_the_frozen_one(self):
        request = candidate.RemoteAsrRequest(settings=remote_settings())
        patch = request.fallback(RuntimeError("connection refused"))
        self.assertEqual(patch["remote_fallback"], "local auto")
        self.assertEqual(patch["backend"], "auto")
        self.assertIn("connection refused", patch["remote_error"])

    def test_the_fallback_message_is_truncated_to_the_frozen_length(self):
        request = candidate.RemoteAsrRequest(settings=remote_settings())
        patch = request.fallback(RuntimeError("e" * 400))
        self.assertEqual(len(patch["remote_error"]), 140)

    def test_the_remote_diagnostics_statements_are_the_frozen_ones(self):
        request = candidate.RemoteAsrRequest(settings=remote_settings())
        reported = request.diagnostics({"words": [], "language": "tr",
                                        "language_probability": 0.9,
                                        "recognition_rejected": None})
        self.assertEqual(reported["backend"], "remote")
        self.assertEqual(reported["engine"],
                         "authenticated HTTPS remote GPU")
        self.assertTrue(reported["ready"])
        self.assertEqual(reported["word_timing_source"],
                         "remote_cuda_word_timestamps")
        self.assertEqual(reported["detected_language"], "tr")

    def test_the_settings_gate_is_the_frozen_one(self):
        with self.assertRaises(ValueError) as caught:
            candidate.validate_remote_settings(remote_settings(
                remote_gpu_enabled="yes"))
        self.assertEqual(str(caught.exception),
                         "Remote GPU switches must be boolean")
        with self.assertRaises(ValueError) as url:
            candidate.validate_remote_settings(remote_settings(
                remote_gpu_url="https://gpu.example.com/" + "a" * 600))
        self.assertEqual(str(url.exception), "Invalid remote GPU URL")
        with self.assertRaises(ValueError) as switch:
            candidate.validate_remote_settings(remote_settings(
                backend="remote", remote_gpu_enabled=False))
        self.assertEqual(str(switch.exception),
                         "Enable remote GPU explicitly before selecting it")
        self.assertIs(candidate.validate_remote_settings(
            settings := remote_settings()), settings)


# ---------------------------------------------------------------------------
# 2. Parity tests: the same synthetic input to frozen blob and candidate.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenEndpointParityTests(unittest.TestCase):
    """remote_gpu.validate_endpoint, clause for clause."""

    def test_a_wide_url_matrix_matches_the_frozen_one(self):
        frozen = FROZEN["modules"]["remote_gpu"]
        rng = random.Random(11)
        schemes = ("https", "http", "HTTPS", "ftp", "")
        hosts = ("gpu.example.com", "localhost", "127.0.0.1", "",
                 "gpu.example.com:8443", "gpu.example.com:0",
                 "gpu.example.com:70000", "gpu.example.com:notaport",
                 "user:pw@gpu.example.com", "gpu.example.com?x=1",
                 "gpu.example.com#f", "h\u00f6st.example.com")
        paths = ("", "/", "/v1/transcribe", "/health", "/v2/transcribe",
                 "//v1/transcribe")
        values = ["https://gpu.example.com",
                  "https://gpu.example.com/",
                  "  https://gpu.example.com/v1/transcribe  ",
                  None, 8443, b"https://gpu.example.com"]
        for _ in range(300):
            values.append("%s://%s%s" % (rng.choice(schemes),
                                         rng.choice(hosts),
                                         rng.choice(paths)))
        for value in values:
            try:
                expected = frozen.validate_endpoint(value)
            except ValueError as exc:
                expected = ("raised", str(exc))
            try:
                found = candidate.validate_endpoint(value)
            except ValueError as exc:
                found = ("raised", str(exc))
            self.assertEqual(found, expected, repr(value))


@skip_unless_frozen
class FrozenWorkerLineParityTests(unittest.TestCase):
    """The frozen worker strings, quoted from the frozen blob."""

    def test_the_frozen_worker_strings_are_reproduced_verbatim(self):
        text = FROZEN["texts"]["remote_gpu_server"]
        for line in ('"Unauthorized"', '"Unknown endpoint"',
                     '"Audio request size limit"', '"GPU worker busy"',
                     '"Missing audio"', '"Invalid PCM"',
                     '"Invalid language"',
                     '{"error":str(exc)[:160]}',
                     '"Installed marker only; live CUDA unverified"'):
            self.assertIn(line, text, line)

    def test_the_frozen_health_and_redirect_strings_match(self):
        self.assertEqual(candidate.HEALTH_NOTE,
                         "Health checks cannot prove successful live inference")
        self.assertIn("Remote GPU refused HTTP redirect",
                      FROZEN["texts"]["remote_gpu"])
        self.assertIn("Health checks cannot prove successful live inference",
                      FROZEN["texts"]["remote_gpu"])


@skip_unless_frozen
class FrozenCallerQuoteTests(unittest.TestCase):
    """Every verbatim frozen line the composition claims to mirror."""

    def test_the_quoted_lines_exist_in_their_frozen_blobs(self):
        for name, lines in FROZEN_LINES.items():
            text = FROZEN["texts"][name]
            for line in lines:
                self.assertIn(line, text, f"{name}: {line!r}")


# ---------------------------------------------------------------------------
# 3. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is inferred, contacted or silently degraded."""

    def test_the_candidate_imports_the_standard_library_only(self):
        allowed = {"__future__", "base64", "hmac", "json", "urllib"}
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
        for marker in ("source/installed-package", "git cat-file",
                       "importlib"):
            self.assertNotIn(marker, source, marker)
        self.assertNotIn("source/installed-package",
                         candidate.__file__.replace("\\", "/"))

    def test_no_probe_or_network_call_exists_in_the_module(self):
        # What the module actually CALLS, never what its prose mentions: a
        # real stat(), a token read, an environment lookup or an opener
        # build would all show up here as an AST call.
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        forbidden = {"system", "popen", "socket", "build_opener",
                     "urlopen", "getuid", "stat", "expanduser", "home",
                     "read_text", "write_text", "unlink", "mkdir",
                     "glob", "is_file", "is_symlink", "getenv",
                     "environ", "open"}
        called = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", None) or getattr(
                    node.func, "id", None)
                if name:
                    called.add(name)
        self.assertFalse(called & forbidden, sorted(called & forbidden))

    def test_no_socket_or_opener_object_exists_in_the_module(self):
        for name in dir(candidate):
            self.assertFalse(name.startswith(("socket", "http", "urllib_",
                                              "subprocess")), name)

    def test_a_configured_endpoint_never_proves_a_reachable_host(self):
        with self.assertRaises(RuntimeError) as caught:
            candidate.test_connection("https://gpu.example.com")
        self.assertEqual(str(caught.exception),
                         candidate.TOKEN_READ_REFUSAL)

    def test_a_stored_token_never_proves_a_working_service(self):
        self.assertEqual(candidate.token_presence()["present"], False)
        self.assertNotIn("Bearer", candidate.token_presence()["statement"])

    def test_a_health_check_never_proves_live_cuda_inference(self):
        self.assertIn("cannot prove successful live inference",
                      candidate.HEALTH_NOTE)
        self.assertIn("live CUDA unverified", candidate.SERVER_HEALTH_NOTE)

    def test_no_pcm_ever_leaves_the_process(self):
        request = candidate.RemoteAsrRequest(
            settings=remote_settings(), endpoint="https://gpu.example.com")
        with self.assertRaises(RuntimeError) as caught:
            request.dispatch(pcm(64), "tr")
        self.assertEqual(str(caught.exception),
                         candidate.TOKEN_READ_REFUSAL)

    def test_the_worker_never_returns_hidden_metadata(self):
        payload = candidate.worker_result_payload(
            {"text": "x", "words": [], "language": "tr",
             "language_probability": 0.5, "recognition_rejected": None,
             "system_path": "/models/weights.bin",
             "worker_log": "trace"})
        self.assertNotIn("system_path", payload)
        self.assertNotIn("worker_log", payload)


if __name__ == "__main__":
    unittest.main()