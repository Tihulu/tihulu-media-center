#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline remote-GPU ASR worker contracts (candidate for ``asr.remote.gpu``:
an explicit opt-in, HTTPS-only remote CUDA speech endpoint with a private
token).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's remote-GPU speech worker. It reproduces the observable behaviour of
the frozen anchors, decision for decision, string for string and threshold for
threshold, on caller-supplied SYNTHETIC input only:

* ``tv_center/remote_gpu.py`` (``587d9fe7…``, i.e. the frozen blob at
  ``7821769eb7aed576dd426ec18ffce3696d93a00d``, registry row
  ``asr.remote.gpu``, baseline status SOURCE) — ``validate_endpoint`` (the
  whole URL/host decision: HTTPS-only, no credentials, no query, no fragment,
  only the frozen empty/``/``/``/v1/transcribe`` paths, printable ASCII, a
  real port range, and the single canonical address it returns), the frozen
  token shape rules (``save_token``'s 16-256 printable-ASCII rule and
  ``_private_token_file``'s owner/mode/size refusal), the frozen request shape
  (method, canonical address, headers, compact ASCII body, the 25 s timeout),
  the frozen response classification (HTTP status, the 60 000 byte bound, the
  "not an object" refusal), the bounded PCM/language gates, the frozen
  transcript parse and the health-check result shape;
* ``tv_center/remote_gpu_server.py`` (``e5356fdc…``, same ref) — the worker
  request table: ``_authorized`` (the exact ``Bearer`` comparison), the
  ``/health`` and ``/v1/transcribe`` path gates, the 5 500 000 byte request
  bound, the 2-slot bound, the 401/404/413/429/422 payloads and every frozen
  error string, plus the result-key selection and the startup gates;
* ``tv_center/captions.py`` and ``tv_center/ai_settings.py`` (``7821769…``) —
  the frozen caller splice of that choice: the backend tuple, the explicit
  "Enable remote GPU explicitly before selecting it" settings gate, the
  "Remote GPU not enabled in AI Model Market" refusal, the fallback decision
  and the remote diagnostics statements.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported function is an exact
  port of its frozen anchor: identical guard clauses, identical order,
  identical refusal strings, identical thresholds and booleans. The offline
  suite proves this by running the frozen blobs and this module on the SAME
  synthetic input and comparing outputs exactly, and by quoting every frozen
  line it composes.
* **Synthetic input only.** No HTTPS request is ever made and no socket is
  ever opened: the endpoint is a plain caller-supplied string, the "captured"
  response is a plain caller-supplied status/bytes pair, the worker request is
  a plain method/path/header/body tuple, the token-file state is a plain
  caller-supplied ``stat``-shaped value and the settings are a plain
  caller-supplied mapping. This surface never stats a path, never expands
  ``~``, never touches ``Path.home()``, never reads an environment variable,
  never reads the owner's settings or token file, never imports a model, never
  writes a file and never resolves a host name.
* **What is deliberately NOT ported** (and reproduced as the frozen refusals
  or fixed statements instead): ``remote_gpu._request`` (builds a real
  ``urllib.request`` opener and performs the HTTPS call), ``save_token`` /
  ``read_token`` / ``delete_token`` (a real mode-0600 private token file in the
  owner's HOME), ``test_connection`` / ``transcribe`` (they reach the frozen
  ``read_token`` and then the network), ``remote_gpu_server.make_handler``'s
  socket-level I/O and the ``FasterWhisperCUDA`` / ``transcribe_cuda_details``
  probes, and ``remote_gpu_server.main``'s real TLS socket server. Their pure
  decisions ARE ported and the network/device halves are refused: a caller
  that asks for a token gets the offline refusal instead of an invented token,
  a well-formed worker request reaches the documented CUDA-model boundary
  instead of a hidden import, and the frozen ``_private_token_file`` stat is a
  caller-supplied decision (never a real ``stat()``).
* **Nothing is inferred.** A configured endpoint never proves a reachable GPU
  host, a stored token never proves a working service, a 200 ``/health`` never
  proves live CUDA inference (the frozen note says so and is returned
  verbatim), and "remote" never silently falls back to a local backend: the
  fallback is the owner's explicit ``remote_gpu_fallback`` setting only.
* **Standard library only** (``__future__``, ``base64``, ``hmac``, ``json``,
  ``urllib.parse``), no imports outside it, and no import of the protected
  snapshot at runtime: the frozen blobs are a TEST reference, never a runtime
  dependency. No third-party package, no Qt, no model and no network client is
  imported — ``urllib.parse`` is pure parsing and never opens a socket.

This is an offline contract surface. It is NOT a live remote-GPU speech
client, NOT a GPU throughput claim, NOT a latency claim, NOT an accuracy claim
and NOT a security audit of a real deployment: a real GPU host, a real TLS
certificate, a real private token and real measured remote inference latency
remain separate owner-authorized acceptance gates.
"""
from __future__ import annotations

import base64
import hmac
import json
import urllib.parse

# --- frozen caller constants (captions.py / ai_settings.py, 7821769…) --
# The frozen caller backend tuple: the remote worker is one explicit option
# beside the local backends, never an automatic choice.
CALLER_BACKENDS = ("auto", "cpu", "gpu", "npu", "remote")
# The frozen Whisper tokenizer vocabulary: compute.LANGUAGES, which the frozen
# captions caller imports as SUPPORTED (7821769…). "auto" is a speech-detection
# MODE, not an ISO code, and is handled separately by the frozen caller.
LANGUAGES = tuple("""
en zh de es ru ko fr ja pt tr pl ca nl ar sv it id hi fi vi he uk el ms cs ro da hu ta no th ur hr bg lt la mi ml cy sk te fa lv bn sr az sl kn et mk br eu is hy ne mn bs kk sq sw gl mr pa si km sn yo so af oc ka be tg sd gu am yi lo uz fo ht ps tk nn mt sa lb my bo tl mg as tt haw ln ha ba jw su yue
""".split())
SUPPORTED_LANGUAGES = LANGUAGES

# --- frozen client constants (remote_gpu.py, 587d9fe7…) ----------------
# The frozen endpoint length cap; the frozen token is 16-256 characters and a
# private token file never exceeds 1024 bytes.
ENDPOINT_MAX_LEN = 512
TOKEN_MIN_LEN = 16
TOKEN_MAX_LEN = 256
TOKEN_FILE_MAX_BYTES = 1024
# The frozen audio/response budgets: mono s16le PCM, a 60 000 byte response
# read, and the server-side 5 500 000 byte request bound.
MAX_AUDIO = 4_000_000
MAX_RESPONSE = 60_000
MAX_REQUEST = 5_500_000
# The frozen hard request timeout, in seconds.
REQUEST_TIMEOUT = 25
# The frozen paths the endpoint may carry, and the two canonical routes.
REMOTE_PATHS = ("", "/", "/v1/transcribe")
TRANSCRIBE_PATH = "/v1/transcribe"
HEALTH_PATH = "/health"
# The frozen transcript bounds.
LANGUAGE_MAX_LEN = 40
TEXT_MAX_LEN = 3000
WORDS_MAX = 240
WORD_END_MAX = 60
# The frozen protocol constants.
USER_AGENT = "TIHULU-Remote-GPU/1"
SERVER_VERSION = "TIHULU-RemoteCUDA/1"
WORKER_SLOTS = 2
WORKER_CONTENT_TYPE = "application/json; charset=utf-8"
CACHE_CONTROL = "no-store"
AUTH_SCHEME = "Bearer "
# The frozen capability statements, repeated verbatim so the offline surface
# can report them without contacting anything.
HEALTH_NOTE = "Health checks cannot prove successful live inference"
SERVER_HEALTH_NOTE = "Installed marker only; live CUDA unverified"
# The frozen token file location, kept as an UNRESOLVED label: this surface
# never expands it against the owner's HOME.
TOKEN_PATH_LABEL = "~/.config/tihulu-tv-center/remote-gpu-token"

# The frozen transport policy (remote_gpu._request): environment proxies are
# disabled, redirects are refused by _NoRedirect, and TLS verification and
# hostname checks stay mandatory — the statements are reproduced because the
# real opener is not built here.
PROXY_POLICY = ("Environment-configured proxies are disabled "
                "(urllib.request.ProxyHandler({}))")
REDIRECT_REFUSAL = "Remote GPU refused HTTP redirect"
TLS_POLICY = ("System TLS certificate verification and hostname checks "
              "remain mandatory, including localhost/SSH forwarding")

# The frozen offline refusals: what this surface answers instead of reaching a
# network service, a private token file or a CUDA model.
REQUEST_REFUSAL = ("Offline surface never contacts a remote GPU host; the "
                   "frozen worker request builds a real HTTPS opener")
TOKEN_READ_REFUSAL = ("Offline surface never reads a private remote GPU "
                      "token file and never invents a token")
TOKEN_WRITE_REFUSAL = ("Offline surface never writes a private remote GPU "
                       "token file; the frozen file is chmod 600 owner data")
TOKEN_DELETE_REFUSAL = ("Offline surface never removes a private remote GPU "
                        "token file")
WORKER_MODEL_REFUSAL = ("Offline surface never probes the remote CUDA model; "
                        "the frozen handler imports "
                        "cuda_faster_whisper.FasterWhisperCUDA")
WORKER_SERVER_REFUSAL = ("Offline surface never starts the TLS remote GPU "
                         "service; the frozen main() binds a real socket")

# The response keys the frozen worker returns for a transcription, and the
# diagnostics keys the frozen caller reports for a remote success.
RESPONSE_KEYS = ("text", "words", "language", "language_probability",
                 "recognition_rejected")


def validate_endpoint(value):
    """Return the canonical frozen remote-GPU address for one URL.

    Exact offline port of the frozen ``validate_endpoint``
    (remote_gpu.py, ``587d9fe7…``), clause for clause: a non-string or an
    over-512-character value is not an endpoint at all, the scheme must be
    ``https``, a hostname must exist, credentials/query/fragment are refused,
    only the frozen empty/``/``/``/v1/transcribe`` paths are accepted, the URL
    must be printable ASCII, the port must parse and be in range, and the
    returned address is the frozen ``https://netloc/v1/transcribe`` rebuild.
    This offline port never opens a connection and never resolves the host:
    the URL is only PARSED, exactly like the frozen function parses it.
    """
    if not isinstance(value, str) or len(value) > ENDPOINT_MAX_LEN:
        raise ValueError("Remote GPU endpoint must be a short HTTPS URL")
    parts = urllib.parse.urlsplit(value.strip())
    if (parts.scheme != "https" or not parts.hostname or parts.username or
            parts.password or parts.query or parts.fragment or
            parts.path not in REMOTE_PATHS):
        raise ValueError("Remote GPU requires https://host[:port] (no "
                         "credentials/query/path)")
    if any(ord(x) < 33 or ord(x) > 126 for x in value):
        raise ValueError("Remote GPU URL must be printable ASCII")
    try:
        port = parts.port
    except ValueError as exc:
        raise ValueError("Invalid remote GPU port") from exc
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Invalid remote GPU port")
    return f"https://{parts.netloc}{TRANSCRIBE_PATH}"


def request_route(endpoint, payload=None):
    """Return the frozen method and canonical address for one request.

    Exact offline port of the address half of the frozen ``_request``
    (remote_gpu.py, ``587d9fe7…``): the endpoint is validated first, a payload
    selects ``POST`` against the canonical ``/v1/transcribe`` address, and a
    payload-less request selects the frozen ``GET`` health route
    (``address.removesuffix("/v1/transcribe") + "/health"``). No socket is
    opened here; only the frozen routing decision is reproduced.
    """
    address = validate_endpoint(endpoint)
    method = "POST" if payload is not None else "GET"
    if method == "GET":
        address = address.removesuffix(TRANSCRIBE_PATH) + HEALTH_PATH
    return {"method": method, "address": address}


def request_headers(token):
    """Return the frozen request headers for one caller-supplied token.

    Exact offline port of the frozen header mapping (remote_gpu.py,
    ``587d9fe7…``): the bearer credential, the JSON content type, the JSON
    accept header and the frozen user agent. The token is whatever the caller
    passes — this surface never reads, invents or validates a private token
    file.
    """
    return {"Authorization": AUTH_SCHEME + token,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": USER_AGENT}


def request_body(payload):
    """Return the frozen compact ASCII request body, or ``None``.

    Exact offline port of the frozen body construction (remote_gpu.py,
    ``587d9fe7…``): ``json.dumps(payload, separators=(",", ":"))`` encoded as
    ASCII, and ``None`` for the payload-less health request.
    """
    if payload is None:
        return None
    return json.dumps(payload, separators=(",", ":")).encode("ascii")


def request_plan(endpoint, token, payload=None):
    """Return the frozen request shape: method, address, headers, body, timeout.

    The complete frozen ``_request`` DECISION minus the network call: the same
    validated address, the same method branch, the same headers, the same body
    and the same 25 s hard timeout. The frozen opener (no proxies, refused
    redirects, verified TLS) is NOT built — ``transport_statements()`` reports
    the frozen policy instead. Building this plan never touches a socket.
    """
    route = request_route(endpoint, payload)
    return {"method": route["method"], "address": route["address"],
            "headers": request_headers(token),
            "body": request_body(payload), "timeout": REQUEST_TIMEOUT}


def transport_statements():
    """The frozen transport policy, as fixed statements (no opener is built)."""
    return (PROXY_POLICY, REDIRECT_REFUSAL, TLS_POLICY)


def classify_response(status, body):
    """Return the decoded frozen response, or refuse one the frozen checks refuse.

    Exact offline port of the frozen response classification
    (remote_gpu.py, ``587d9fe7…``): any non-200 status raises
    ``RuntimeError(f"Remote GPU HTTP {status}")``, a body over the frozen
    ``MAX_RESPONSE`` bound raises the oversized refusal, a body that is not a
    JSON object raises the not-an-object refusal, and otherwise the decoded
    object is returned. The ONE deliberate offline difference is documented
    here: the frozen bound is applied to the socket read
    (``response.read(MAX_RESPONSE + 1)``); this port applies the SAME threshold
    to the caller-supplied body, which is the already-bounded chunk a real
    read would have returned, so no byte is ever read from anywhere.
    """
    if status != 200:
        raise RuntimeError(f"Remote GPU HTTP {status}")
    if len(body) > MAX_RESPONSE:
        raise RuntimeError("Remote GPU oversized response")
    decoded = json.loads(body)
    if not isinstance(decoded, dict):
        raise RuntimeError("Remote GPU response is not an object")
    return decoded


def health_report(response):
    """Return the frozen health-check result for one synthetic response.

    Exact offline port of the frozen ``test_connection`` result construction
    (remote_gpu.py, ``587d9fe7…``): the caller-declared reachability, the
    frozen ``cuda_installed`` coercion and the frozen note that a health check
    never proves live inference. The health REQUEST is not ported.
    """
    return {"reachable": True,
            "cuda_installed": bool(response.get("cuda_installed")),
            "note": HEALTH_NOTE}


def test_connection(endpoint):
    """Refuse the frozen owner-clicked health check: no HTTPS request is made.

    The frozen ``test_connection`` resolves the private token and then performs
    a real GET against the configured host ("NEVER uploads TV audio" — it is
    still a network call). This offline port keeps the frozen ORDER (the token
    is resolved first) and refuses there: no token file is read and no
    connection is attempted, so an unreachable or unconfigured host produces
    the same offline answer rather than a fabricated health result.
    """
    read_token()
    validate_endpoint(endpoint)
    raise RuntimeError(REQUEST_REFUSAL)


def validate_pcm(pcm):
    """Return the bounded PCM, or refuse what the frozen gate refuses.

    Exact offline port of the frozen ``transcribe`` PCM gate
    (remote_gpu.py, ``587d9fe7…``): real ``bytes``, a strictly positive length
    at or below ``MAX_AUDIO`` and an even length (mono s16le samples). No audio
    is decoded, uploaded or generated here.
    """
    if not isinstance(pcm, bytes) or not 0 < len(pcm) <= MAX_AUDIO or len(pcm) % 2:
        raise ValueError("Remote audio must be bounded mono s16le PCM")
    return pcm


def validate_source_language(language):
    """Return the source language, or refuse one the frozen gate refuses.

    Exact offline port of the frozen ``transcribe`` language gate
    (remote_gpu.py, ``587d9fe7…``): a string of at most 40 characters.
    """
    if not isinstance(language, str) or len(language) > LANGUAGE_MAX_LEN:
        raise ValueError("Invalid source language")
    return language


def transcribe_payload(pcm, language):
    """Return the frozen transcription request payload for synthetic audio.

    Exact offline port of the frozen payload construction (remote_gpu.py,
    ``587d9fe7…``): the bounded PCM is validated, base64-encoded to ASCII and
    paired with the validated language. Building the payload never sends it.
    """
    validate_pcm(pcm)
    validate_source_language(language)
    return {"audio": base64.b64encode(pcm).decode("ascii"),
            "language": language}


def parse_transcription(response, language):
    """Return the frozen transcript contract for one synthetic response.

    Exact offline port of the frozen ``transcribe`` result construction
    (remote_gpu.py, ``587d9fe7…``): a reported error is refused with the frozen
    message (truncated to 160 characters), a non-string/oversized text or a
    non-list ``words`` is refused with the frozen "invalid transcript"
    message, and the returned mapping carries the frozen text, the frozen
    language fallback with its 40-character cap, the frozen
    ``language_probability`` coercion, the frozen word filter (at most 240
    entries, each a dict with a string ``text`` and numeric
    ``start``/``end`` inside 0..60, in order) and the frozen
    ``recognition_rejected`` passthrough.
    """
    if response.get("error"):
        raise RuntimeError("Remote GPU failed: " + str(response["error"])[:160])
    text = response.get("text")
    words = response.get("words", [])
    if not isinstance(text, str) or len(text) > TEXT_MAX_LEN or not isinstance(words, list):
        raise RuntimeError("Remote CUDA returned invalid transcript")
    return {
        "text": text,
        "language": str(response.get("language") or language)[:LANGUAGE_MAX_LEN],
        "language_probability": float(response.get("language_probability") or 0),
        "words": [w for w in words[:WORDS_MAX] if isinstance(w, dict)
                  and isinstance(w.get("text"), str)
                  and type(w.get("start")) in (int, float)
                  and type(w.get("end")) in (int, float)
                  and 0 <= w["start"] <= w["end"] <= WORD_END_MAX],
        "recognition_rejected": response.get("recognition_rejected"),
    }


def transcribe(pcm, language, endpoint):
    """Refuse the frozen remote transcription: no audio is ever uploaded.

    The frozen ``transcribe`` resolves the private token, POSTs the encoded
    audio to the configured host and parses the answer. Its pure decisions are
    ported above (``validate_pcm``, ``validate_source_language``,
    ``transcribe_payload``, ``parse_transcription``); this entry point
    reproduces the frozen boundary instead: the audio is validated and then the
    request is refused, so no PCM ever leaves this process and no host is
    contacted. A silent local fallback is NOT performed — the fallback
    decision belongs to the caller (``RemoteAsrRequest.fallback``).
    """
    transcribe_payload(pcm, language)
    read_token()
    validate_endpoint(endpoint)
    raise RuntimeError(REQUEST_REFUSAL)


def validate_token(token):
    """Return the caller-supplied token, or refuse one the frozen rules refuse.

    Exact offline port of the frozen ``save_token`` shape rules
    (remote_gpu.py, ``587d9fe7…``): a string of 16 to 256 ASCII characters,
    every character printable ASCII (33..126). No token file is written and no
    token is generated here — the caller supplies the value it already owns.
    """
    if (not isinstance(token, str) or not TOKEN_MIN_LEN <= len(token) <= TOKEN_MAX_LEN
            or not token.isascii()):
        raise ValueError("Remote GPU token must be 16–256 ASCII characters")
    if any(ord(x) < 33 or ord(x) > 126 for x in token):
        raise ValueError("Remote GPU token contains invalid characters")
    return token


def require_private_token_file(*, symlinked, regular, uid, mode, size,
                               current_uid):
    """Refuse a token file state the frozen ownership check refuses.

    Exact offline port of the frozen ``_private_token_file`` decision
    (remote_gpu.py, ``587d9fe7…``): a symlink or a non-regular file is refused
    outright, and a file owned by another user, group/world-accessible
    (``st_mode & 0o077``) or larger than 1024 bytes is refused as not private.
    The frozen ``stat()`` is NOT ported: the caller passes the state it
    inspected, so no path is ever stat()ed, followed or read here.
    """
    if symlinked or not regular:
        raise ValueError("Private remote GPU token file missing or symlinked")
    if uid != current_uid or mode & 0o077 or size > TOKEN_FILE_MAX_BYTES:
        raise ValueError("Remote GPU token must be private to current user "
                         "(chmod 600)")
    return None


def token_presence():
    """The fixed token-presence statement: nothing is read or invented.

    The frozen client resolves its credential through ``read_token()`` on
    every request. This offline surface has no private file to resolve and
    invents none, so it reports the absence instead of a fabricated token.
    """
    return {"path": TOKEN_PATH_LABEL,
            "present": False,
            "statement": TOKEN_READ_REFUSAL}


def save_token(token, *, path=None):
    """Validate the token shape, then refuse to write a private token file.

    The frozen ``save_token`` validates the token and then creates a
    mode-0600 private file through an owned temporary file and ``os.replace``.
    Only the validation half is portable offline; the write itself is owner
    data and is refused. ``path`` is accepted for frozen call-shape parity and
    is NEVER inspected, created, expanded or resolved.
    """
    validate_token(token)
    raise RuntimeError(TOKEN_WRITE_REFUSAL)


def read_token(*, path=None):
    """Refuse to read a private token file: no credential is invented.

    The frozen ``read_token`` stats and reads the owner's mode-0600 token file
    and is the first thing every frozen request resolves. This offline port
    refuses instead: ``path`` is accepted for frozen call-shape parity, is
    never inspected, and the refusal precedes every endpoint and network
    decision exactly where the frozen call resolves its token.
    """
    raise RuntimeError(TOKEN_READ_REFUSAL)


def delete_token(*, path=None):
    """Refuse to remove a private token file: no owner data is touched."""
    raise RuntimeError(TOKEN_DELETE_REFUSAL)


def authorize(authorization, expected_token):
    """Whether one synthetic Authorization header matches the worker token.

    Exact offline port of the frozen ``_authorized`` (remote_gpu_server.py,
    ``e5356fdc…``): a constant-time comparison of the whole header against the
    frozen ``"Bearer " + expected_token`` form. The comparison is a decision,
    not a service: no request is accepted or refused over a real socket here.
    """
    return hmac.compare_digest(authorization, AUTH_SCHEME + expected_token)


class WorkerSlots:
    """The frozen 2-slot GPU worker bound, as a pure in-process decision.

    Exact offline port of the frozen ``threading.BoundedSemaphore(2)`` built in
    ``make_handler`` (remote_gpu_server.py, ``e5356fdc…``) and of its
    non-blocking acquire/release use: the third concurrent request is refused
    (the frozen 429) while two are in flight, and releasing never raises the
    counter above the bound. No thread is started and no request is queued;
    only the frozen bound decision is reproduced.
    """

    def __init__(self, slots=WORKER_SLOTS):
        self._slots = max(0, int(slots))
        self._taken = 0

    def acquire(self, blocking=False):
        """Take one slot, or return False when the worker is busy."""
        if self._taken >= self._slots:
            return False
        self._taken += 1
        return True

    def release(self):
        """Release one slot; over-releasing is a ValueError, as frozen."""
        if self._taken <= 0:
            raise ValueError("BoundedSemaphore released too many times")
        self._taken -= 1

    @property
    def taken(self):
        """How many slots the frozen bound currently holds."""
        return self._taken


def worker_error_payload(exc):
    """Return the frozen 422 payload for one refused worker request.

    Exact offline port of the frozen ``except`` arm of ``do_POST``
    (remote_gpu_server.py, ``e5356fdc…``): the short error message truncated to
    160 characters, with no path, log or model metadata. The frozen handler
    catches ``(RuntimeError, ValueError, TypeError, KeyError)``; the same
    classes drive this port's classification.
    """
    return {"error": str(exc)[:160]}


def worker_request_status(*, method, path, authorization, expected_token,
                          size="0", body=b"", slots=None):
    """Return the frozen worker decision for one synthetic request.

    Exact offline port of the frozen handler decision table
    (remote_gpu_server.py, ``e5356fdc…``), in the frozen order:

    * an Authorization header that does not match the expected token →
      ``401 {"error": "Unauthorized"}``;
    * a path other than the method's frozen route →
      ``404 {"error": "Unknown endpoint"}``;
    * a ``Content-Length`` that is absent (the frozen ``"0"`` default),
      unparsable or outside 1..MAX_REQUEST → ``413 {"error": "Audio request
      size limit"}``;
    * both worker slots taken → ``429 {"error": "GPU worker busy"}``;
    * a body that is not JSON, not an object, whose ``audio`` is not a string
      (``"Missing audio"``), whose PCM breaks the frozen bound/parity rule
      (``"Invalid PCM"``) or whose language breaks the frozen rule
      (``"Invalid language"``) → ``422`` with the frozen payload;
    * otherwise the request passed every frozen gate and reaches the CUDA
      model probe, which is a real device/model dependency this surface does
      not port: the result reports ``stage: "cuda_model"`` with the frozen
      refusal statement instead of importing anything.

    The ONE deliberate offline difference is documented here: the frozen
    handler reads the body from a real socket (``self.rfile.read(size)``) and
    writes its answer to one; this port takes the caller-supplied body and its
    ``Content-Length`` header value instead, so no byte is read from anywhere
    and no response is ever written. A missing header is the frozen ``"0"``
    default, and a non-string header value raises exactly like the frozen
    ``int(...)``.
    """
    if not authorize(authorization, expected_token):
        return {"status": 401, "payload": {"error": "Unauthorized"}}
    if method == "GET":
        if path != HEALTH_PATH:
            return {"status": 404, "payload": {"error": "Unknown endpoint"}}
        return {"status": 200, "stage": "cuda_model",
                "refusal": WORKER_MODEL_REFUSAL}
    if path != TRANSCRIBE_PATH:
        return {"status": 404, "payload": {"error": "Unknown endpoint"}}
    try:
        length = int(size)
    except ValueError:
        # The frozen parse of the Content-Length header: an unparsable value
        # is treated as the missing-header default of 0. A non-string caller
        # value raises, exactly like the frozen `int(...)` would.
        length = 0
    if not 1 <= length <= MAX_REQUEST:
        return {"status": 413, "payload": {"error": "Audio request size limit"}}
    if slots is not None and not slots.acquire():
        return {"status": 429, "payload": {"error": "GPU worker busy"}}
    try:
        try:
            item = json.loads(body[:length])
            if not isinstance(item, dict) or not isinstance(item.get("audio"),
                                                            str):
                raise ValueError("Missing audio")
            pcm = base64.b64decode(item["audio"], validate=True)
            if not 0 < len(pcm) <= MAX_AUDIO or len(pcm) % 2:
                raise ValueError("Invalid PCM")
            language = item.get("language", "auto")
            if not isinstance(language, str) or len(language) > LANGUAGE_MAX_LEN:
                raise ValueError("Invalid language")
        except (RuntimeError, ValueError, TypeError, KeyError) as exc:
            return {"status": 422, "payload": worker_error_payload(exc)}
        return {"status": 200, "stage": "cuda_model",
                "refusal": WORKER_MODEL_REFUSAL}
    finally:
        if slots is not None:
            slots.release()


def worker_health_payload(cuda_installed):
    """Return the frozen ``/health`` payload for one caller-declared state.

    Exact offline port of the frozen ``do_GET`` health body
    (remote_gpu_server.py, ``e5356fdc…``): the ``cuda_installed`` marker and
    the frozen note that an installed marker never proves live CUDA. The
    caller declares the marker; no model, CUDA runtime or device is probed.
    """
    return {"cuda_installed": bool(cuda_installed),
            "note": SERVER_HEALTH_NOTE}


def worker_result_payload(result):
    """Return the frozen transcription response selection.

    Exact offline port of the frozen ``do_POST`` response construction
    (remote_gpu_server.py, ``e5356fdc…``): only the frozen response keys are
    selected from the GPU result, so no system path, log or arbitrary model
    metadata can leave the worker.
    """
    return {key: result.get(key) for key in RESPONSE_KEYS}


def worker_defaults():
    """The frozen worker startup defaults, as fixed statements."""
    return {"host": "127.0.0.1", "port": 8443}


def validate_worker_port(port):
    """Return the port, or refuse one outside the frozen 1..65535 range.

    Exact offline port of the frozen ``main`` port gate
    (remote_gpu_server.py, ``e5356fdc…``). The frozen call site reports through
    ``argparse`` ``parser.error`` (which exits); this port raises the same
    decision as a ``ValueError`` so an offline caller can observe it.
    """
    if not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("Port out of range")
    return port


def require_worker_tls_files(*, symlinked, regular):
    """Return None, or refuse the frozen TLS material state.

    Exact offline port of the frozen ``main`` loop
    (remote_gpu_server.py, ``e5356fdc…``): a symlinked or non-regular
    certificate/key is refused because the service must be explicitly
    provisioned with real TLS material. The frozen ``is_symlink()`` /
    ``is_file()`` probes are NOT ported: the caller passes the state it
    inspected.
    """
    if symlinked or not regular:
        raise ValueError("TLS certificate and key must be regular files")
    return None


def require_worker_token(expected):
    """Return the token, or refuse an empty one like the frozen startup gate.

    Exact offline port of the frozen ``main`` token gate
    (remote_gpu_server.py, ``e5356fdc…``): the server must be provisioned with
    a nonempty private token. The token value is whatever the caller already
    holds — no token file is read and none is invented.
    """
    if not expected:
        raise ValueError("A nonempty private token is required")
    return expected


def requested_backend_choice(language, requested_backend="auto"):
    """Validate the frozen caller request pair, return the backend choice.

    Exact offline port of the head of the frozen ``asr_from_clip``
    (captions.py, ``7821769…``) in the frozen order: a language that is
    neither the ``"auto"`` speech-detection MODE nor a frozen tokenizer code is
    refused, an ``"off"`` selection is refused as disabled in Settings, and a
    selection outside the frozen tuple (which additionally allows the remote
    worker) is refused as an invalid backend. The default is the frozen
    ``TIHULU_TV_ASR_BACKEND`` default; this surface never reads the
    environment, so the caller supplies the choice it stands for.
    """
    # "auto" is a speech-detection MODE, not an ISO language code.
    if language != "auto" and language not in SUPPORTED_LANGUAGES:
        raise ValueError("Unsupported transcription language: " + str(language))
    if requested_backend == "off":
        raise RuntimeError("Offline transcription disabled in Settings")
    if requested_backend not in CALLER_BACKENDS:
        raise RuntimeError("Invalid offline speech backend")
    return requested_backend


def validate_remote_settings(values):
    """Return the values, or refuse a remote-GPU settings patch.

    Exact offline port of the remote half of the frozen ``AISettings.update``
    (ai_settings.py, ``7821769…``), in the frozen order: the three frozen
    switch keys must be real booleans, the stored endpoint must be a string of
    at most 512 characters, and selecting the remote backend without the
    explicit remote-GPU switch is refused. The frozen owner settings FILE is
    never read here: the caller passes the mapping it wants validated.
    """
    for key in ("remote_gpu_enabled", "remote_gpu_fallback", "hailo_cpu_fallback"):
        if type(values[key]) is not bool:
            raise ValueError("Remote GPU switches must be boolean")
    if (not isinstance(values["remote_gpu_url"], str)
            or len(values["remote_gpu_url"]) > ENDPOINT_MAX_LEN):
        raise ValueError("Invalid remote GPU URL")
    if values["backend"] == "remote" and not values["remote_gpu_enabled"]:
        raise ValueError("Enable remote GPU explicitly before selecting it")
    return values


class RemoteAsrRequest:
    """Offline mirror of the frozen remote-GPU caller splice.

    One instance describes ONE remote-ASR decision on synthetic state: the
    owner settings mapping the frozen caller reads from ``AISettings().values``
    and the endpoint/language/PCM a caller supplies. The frozen call wirings
    are reproduced exactly and never mixed up:

    * ``require_enabled()`` is the frozen gate BEFORE any audio is produced:
      remote speech is refused as "not enabled in AI Model Market" when the
      owner did not explicitly allow sending spoken TV audio;
    * ``dispatch()`` is the frozen ``remote_gpu.transcribe`` call, offline: the
      bounded PCM and language are validated exactly like the frozen client and
      the request is then refused, so no audio ever leaves the process;
    * ``fallback()`` is the frozen except branch — with
      ``remote_gpu_fallback`` disabled the failure is re-raised as the frozen
      "Remote GPU unavailable" RuntimeError (truncated to 150 characters), and
      with it enabled the frozen diagnostics patch is returned and the caller
      continues on the local ``auto`` backend. Nothing falls back implicitly;
    * ``diagnostics()`` is the frozen success branch: the backend, the model
      that really receives audio, the engine, the ready state, the remote word
      timestamps, the detected language, its confidence and the
      ``recognition_rejected`` passthrough.

    The frozen caller MUTATES its ``diagnostics`` dict in place; this offline
    surface RETURNS the frozen patch instead, so no caller state is ever
    changed behind its back.
    """

    def __init__(self, *, settings, endpoint="", language="auto"):
        self.settings = dict(settings or {})
        self.endpoint = endpoint
        self.language = language

    def require_enabled(self):
        """Refuse remote speech the owner did not explicitly allow."""
        if not self.settings.get("remote_gpu_enabled"):
            raise RuntimeError("Remote GPU not enabled in AI Model Market")
        return True

    def dispatch(self, pcm, language=None, endpoint=None):
        """Refuse the frozen remote transcription; never upload audio."""
        return transcribe(pcm, self.language if language is None else language,
                          self.endpoint if endpoint is None else endpoint)

    def fallback(self, exc):
        """Return the frozen fallback decision for a failed remote request.

        ``None`` never happens here: with the owner's ``remote_gpu_fallback``
        disabled the frozen failure is re-raised (the caller keeps the
        exception type and message), and with it enabled the frozen diagnostics
        patch is returned and the frozen fallback backend is ``auto``.
        """
        if not self.settings.get("remote_gpu_fallback"):
            raise RuntimeError("Remote GPU unavailable: " + str(exc)[:150])
        return {"remote_error": str(exc)[:140],
                "remote_fallback": "local auto",
                "backend": "auto"}

    def diagnostics(self, details):
        """The frozen remote diagnostics statements for a successful request."""
        return {"backend": "remote",
                "model": "Remote managed Faster-Whisper CUDA",
                "engine": "authenticated HTTPS remote GPU",
                "ready": True,
                "words": details["words"],
                "detected_language": details["language"],
                "language_confidence": details["language_probability"],
                "word_timing_source": "remote_cuda_word_timestamps",
                "recognition_rejected": details.get("recognition_rejected")}