#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Translation worker — standalone JSONL text translation (offline).

Protocol (one JSON object per line on stdin, one JSON response per line on
stdout); see docs/portable-next/TRANSLATION-CONTRACT-DRAFT.md, which this
worker implements:

Request:
  {"request_id": "decimal u32 string",
   "identity": {"media": u64 str, "epoch": u64 str,
                "revision": u64 str, "generation": u64 str},
   "cues": [{"cue_id": "u64 str", "start_ms": "i64 str",
             "end_ms": "i64 str", "text": "string <=400B UTF-8"}],
   "source": "en", "target": "de"}

Response (success):
  {"ok": true, "request_id": "...", "identity": {...},
   "translations": [{"cue_id": "...", "text": "translated <=400B UTF-8"}],
   "error": null}

Response (error):
  {"ok": false, "request_id": "...", "identity": {...}, "error": "short_code"}

Hardening rules enforced here:
* identity uses the SAME canonical 4-field u64 contract as the ASR session
  supervisor (read-only reference): decimal strings, 1..20 digits, value
  <= 2^64-1, ZERO allowed (real Rust epoch/revision/generation start at 0);
* duplicate JSON keys are rejected at EVERY nesting level (object_pairs_hook)
  and NaN/Infinity constants never parse (parse_constant);
* malformed input can never raise: non-string language codes, unpaired
  surrogates and missing fields return short-code errors, never a traceback;
* the byte cap counts UTF-8 BYTES on the wire, so multibyte lines are capped
  correctly, and the response is re-checked before it is written;
* source/target must match the backend-configured pair exactly;
* a malformed translation result (wrong count, wrong type, over-bound or
  invalid Unicode) fails the whole request atomically as translate_failed;
* no process is spawned, no model is loaded and no network is touched by
  validation; only the isolated backend loads the model.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# Import bootstrap: the supervisor launches this file as a SCRIPT
# (``python <abs>/portable/translation/worker.py``), where ``__package__`` is
# None/empty and a relative import cannot resolve. Package imports
# (``from translation import worker``) keep the relative form. This is an
# explicit branch on the launch mode - NOT a try/except ImportError fallback,
# which could hide a genuinely missing dependency.
if __package__ in (None, ""):
    _PORTABLE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if _PORTABLE_ROOT not in sys.path:
        sys.path.insert(0, _PORTABLE_ROOT)
    from translation.backend import ArgosBackend, BackendError
else:
    from .backend import ArgosBackend, BackendError

MAX_LINE_BYTES = 65536
MAX_CUES = 64
MAX_CUE_TEXT_BYTES = 400
MAX_POSITION_MS = 6 * 3600 * 1000  # 6 hours, matching the ASR contract
MAX_COUNTER_DIGITS = 20
U32_MAX = 2 ** 32 - 1
U64_MAX = 2 ** 64 - 1
I64_MAX = 2 ** 63 - 1
LANGUAGE_RE = re.compile(r"^[a-z]{2,3}$")
DECIMAL_RE = re.compile(r"^[0-9]+$")
IDENTITY_KEYS = ("media", "epoch", "revision", "generation")
CUE_KEYS = ("cue_id", "start_ms", "end_ms", "text")
REQUEST_KEYS = ("request_id", "identity", "cues", "source", "target")


# --------------------------------------------------------------------------
# Canonical scalar validation (mirrors the ASR session contract exactly:
# session/supervisor.py u32_str / u64_str, read-only reference)
# --------------------------------------------------------------------------

def u32_str(value: Any) -> bool:
    if not isinstance(value, str) or not DECIMAL_RE.fullmatch(value):
        return False
    if not 1 <= len(value) <= 10:
        return False
    return 1 <= int(value) <= U32_MAX


def u64_str(value: Any) -> bool:
    """Canonical u64 decimal string: 1..20 digits, <= 2^64-1, ZERO allowed.

    Real Rust epochs, revisions and generations are all zero initially, so a
    zero field is a valid session value, never a malformed one.
    """
    if not isinstance(value, str) or not DECIMAL_RE.fullmatch(value):
        return False
    if not 1 <= len(value) <= MAX_COUNTER_DIGITS:
        return False
    return int(value) <= U64_MAX


def position_str(value: Any) -> bool:
    """Non-negative bounded media position as a decimal string."""
    if not isinstance(value, str) or not DECIMAL_RE.fullmatch(value):
        return False
    if not 1 <= len(value) <= MAX_COUNTER_DIGITS:
        return False
    return 0 <= int(value) <= MAX_POSITION_MS


def validate_language(code: Any) -> bool:
    return isinstance(code, str) and LANGUAGE_RE.fullmatch(code) is not None


def valid_utf8_text(text: Any) -> bool:
    """A real string whose UTF-8 encoding fits the byte bound.

    A lone surrogate pair member cannot be encoded: it is rejected here
    instead of raising inside encode().
    """
    if not isinstance(text, str):
        return False
    try:
        encoded = text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return len(encoded) <= MAX_CUE_TEXT_BYTES


def validate_identity(identity: Any) -> bool:
    if not isinstance(identity, dict):
        return False
    if tuple(identity) != IDENTITY_KEYS and set(identity) != set(IDENTITY_KEYS):
        return False
    return all(u64_str(identity[key]) for key in IDENTITY_KEYS)


def validate_cue(cue: Any) -> bool:
    if not isinstance(cue, dict):
        return False
    if set(cue) != set(CUE_KEYS):
        return False
    if not u64_str(cue["cue_id"]):
        return False
    if not (position_str(cue["start_ms"]) and position_str(cue["end_ms"])):
        return False
    start = int(cue["start_ms"])
    end = int(cue["end_ms"])
    if not start < end:
        return False
    return valid_utf8_text(cue["text"])


# --------------------------------------------------------------------------
# Strict JSON parsing: duplicate keys and non-finite constants are rejected
# --------------------------------------------------------------------------

def _reject_duplicate_keys(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    seen: Dict[str, Any] = {}
    for key, value in pairs:
        if key in seen:
            raise ValueError("duplicate object key")
        seen[key] = value
    return seen


def _reject_constant(name: str) -> Any:
    raise ValueError(f"non-finite JSON constant: {name}")


def parse_request_line(line: str) -> Any:
    return json.loads(line, object_pairs_hook=_reject_duplicate_keys,
                      parse_constant=_reject_constant)


# --------------------------------------------------------------------------
# Responses
# --------------------------------------------------------------------------

def error_response(request_id: Optional[str], identity: Optional[Dict],
                   code: str) -> Dict:
    return {
        "ok": False,
        "request_id": request_id,
        "identity": identity,
        "error": code
    }


def success_response(request_id: str, identity: Dict,
                     translations: List[Dict]) -> Dict:
    return {
        "ok": True,
        "request_id": request_id,
        "identity": identity,
        "translations": translations,
        "error": None
    }


class Worker:
    """One owned backend; one request at a time; fail closed on anything."""

    def __init__(self, backend: ArgosBackend) -> None:
        self.backend = backend

    def handle_line(self, line: str) -> Dict:
        try:
            payload = parse_request_line(line)
        except (ValueError, TypeError, RecursionError):
            return error_response(None, None, "bad_json")
        if not isinstance(payload, dict):
            return error_response(None, None, "bad_request")
        if set(payload) != set(REQUEST_KEYS):
            return error_response(None, None, "bad_request")

        request_id = payload["request_id"]
        if not u32_str(request_id):
            return error_response(None, None, "bad_request")

        identity = payload["identity"]
        if not validate_identity(identity):
            return error_response(request_id, None, "bad_identity")

        cues = payload["cues"]
        if not isinstance(cues, list) or not cues or len(cues) > MAX_CUES:
            return error_response(request_id, identity, "bad_cues")
        for cue in cues:
            if not validate_cue(cue):
                return error_response(request_id, identity, "bad_cues")
        cue_ids = [cue["cue_id"] for cue in cues]
        if len(set(cue_ids)) != len(cue_ids):
            return error_response(request_id, identity, "bad_cues")

        source = payload["source"]
        target = payload["target"]
        if not (validate_language(source) and validate_language(target)):
            return error_response(request_id, identity, "bad_language")
        # The configured pair is authoritative: distinct-but-wrong pairs
        # (including a swapped direction) are rejected, never translated.
        if (source != self.backend.source_lang
                or target != self.backend.target_lang):
            return error_response(request_id, identity, "bad_language")

        texts = [cue["text"] for cue in cues]
        try:
            translated = self.backend.translate(texts)
        except BackendError as exc:
            return error_response(request_id, identity, exc.code)
        except Exception:
            return error_response(request_id, identity, "translate_failed")
        # Atomic result validation INSIDE the failure domain: a malformed
        # backend result can never escape as an IndexError/TypeError.
        try:
            if not isinstance(translated, list) or len(translated) != len(texts):
                raise BackendError("translate_failed")
            translations = []
            for cue_id, output in zip(cue_ids, translated):
                if not isinstance(output, str) or not valid_utf8_text(output):
                    raise BackendError("translate_failed")
                translations.append({"cue_id": cue_id, "text": output})
        except BackendError as exc:
            return error_response(request_id, identity, exc.code)
        return success_response(request_id, identity, translations)

    # -- protocol loop ----------------------------------------------------

    def serve(self, stdin, stdout) -> None:
        while True:
            # The cap counts UTF-8 BYTES on the wire, so a multibyte line is
            # bounded before any decode.
            raw = stdin.readline(MAX_LINE_BYTES + 1)
            if not raw:
                return  # EOF exits cleanly
            if len(raw) > MAX_LINE_BYTES:
                self._emit(stdout, error_response(None, None, "worker_oversized"))
                return  # leftovers are never drained
            content = raw[:-1] if raw.endswith(b"\n") else raw
            try:
                line = content.decode("utf-8")
            except UnicodeDecodeError:
                self._emit(stdout, error_response(None, None, "bad_json"))
                return
            response = self.handle_line(line)
            if not self._emit(stdout, response):
                return

    def _emit(self, stdout, response: Dict) -> bool:
        for attempt in (0, 1):
            try:
                encoded = json.dumps(response, separators=(",", ":"),
                                     ensure_ascii=True).encode("ascii") + b"\n"
            except (UnicodeEncodeError, ValueError, TypeError):
                if attempt:
                    return False
                response = error_response(response.get("request_id"),
                                          response.get("identity"),
                                          "bad_json")
                continue
            if len(encoded) > MAX_LINE_BYTES:
                if attempt:
                    self._emit_raw(stdout, error_response(
                        response.get("request_id"), response.get("identity"),
                        "worker_oversized"))
                    return True
                response = error_response(response.get("request_id"),
                                          response.get("identity"),
                                          "worker_oversized")
                continue
            return self._emit_raw(stdout, response)
        return False

    def _emit_raw(self, stdout, response: Dict) -> bool:
        try:
            stdout.write(json.dumps(response, separators=(",", ":"),
                                    ensure_ascii=True) + "\n")
            stdout.flush()
            return True
        except Exception:
            return False


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def validate_package_dir(path: Any) -> Optional[str]:
    if not isinstance(path, str) or not path or len(path) > 1024:
        return "bad_package_dir"
    if "://" in path:
        return "bad_package_dir"
    candidate = Path(path)
    if not candidate.exists() or not candidate.is_dir():
        return "bad_package_dir"
    if not (candidate / "metadata.json").exists():
        return "bad_package_dir"
    return None


def startup_error(code: str) -> int:
    sys.stdout.write(json.dumps(error_response(None, None, code)) + "\n")
    sys.stdout.flush()
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tihulu-translation-worker",
        description="Standalone offline text translation worker (Argos Translate).")
    parser.add_argument("--package-dir", required=True,
                        help="explicit local extracted Argos package directory")
    parser.add_argument("--source", required=True,
                        help="configured source language code (ISO 639)")
    parser.add_argument("--target", required=True,
                        help="configured target language code (ISO 639)")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    err = validate_package_dir(args.package_dir)
    if err:
        return startup_error(err)
    if not validate_language(args.source) or not validate_language(args.target):
        return startup_error("bad_language")
    if args.source == args.target:
        return startup_error("bad_language")

    # The isolated backend validates the package and the dependency BEFORE
    # any model work; every path restores the environment and temp tree.
    backend = ArgosBackend(Path(args.package_dir), args.source, args.target)
    try:
        backend.load()
    except BackendError as exc:
        return startup_error(exc.code)
    except Exception:
        return startup_error("backend_unavailable")

    worker = Worker(backend)
    try:
        worker.serve(sys.stdin.buffer, sys.stdout)
    finally:
        backend.shutdown()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
