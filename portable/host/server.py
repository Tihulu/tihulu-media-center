"""Loopback-only development host; no model, media upload, or production settings."""

import argparse
import hashlib
import json
import mimetypes
import os
import queue
import secrets
import stat as stat_module
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer, ThreadingMixIn
from pathlib import Path
from urllib.parse import unquote, urlsplit


UI_ROOT = Path(__file__).resolve().parents[1] / "ui"
ARITY = {
    "open": 1, "play": 0, "pause": 0, "resume": 0, "position": 1,
    "seek": 1, "appearance": 0, "stop": 0, "state": 0,
}
# Analysis intents are deliberately NOT part of the public command table:
# arming, acknowledgement and release stay internal to the host's own analysis
# controller and go through Bridge.internal on the same owned Rust process.
INTERNAL_ARITY = {"start_analysis": 0, "stop_analysis": 0, "ack": 6}

MEDIA_CHUNK_SIZE = 65536  # 64 KiB
U64_MAX = (1 << 64) - 1
U32_MAX = (1 << 32) - 1
I64_MAX = (1 << 63) - 1
MAX_CONCURRENT_CLIENTS = 8          # bounded clients; never an unbounded queue
REQUEST_QUEUE_SIZE = 16             # bounded listen backlog
CLIENT_GATE_TIMEOUT_S = 1.0         # bounded wait before refusing a client
MAX_ANALYSIS_BODY_BYTES = 256       # bounded JSON body for analysis actions
MAX_PROFILE_BODY_BYTES = 2048       # bounded JSON body for named-profile CRUD


class LoopbackHTTPServer(ThreadingMixIn, TCPServer):
    """Numeric loopback only; bounded clients; startup avoids reverse DNS.

    Concurrency is bounded: a request is only handed to a handler thread when a
    client slot is free (8), the listen backlog is bounded and no unbounded
    executor queue is created. Saturation refuses the connection instead of
    queueing it, so a long media stream or a long inference can never starve
    the API. Startup still never waits for a reverse-DNS lookup.
    """

    daemon_threads = True
    block_on_close = False            # never wait on already detached handlers
    allow_reuse_address = True
    request_queue_size = REQUEST_QUEUE_SIZE

    def __init__(self, *args, **kwargs):
        self.client_slots = threading.BoundedSemaphore(MAX_CONCURRENT_CLIENTS)
        super().__init__(*args, **kwargs)

    def server_bind(self):
        if self.server_address[0] != "127.0.0.1":
            raise ValueError("loopback_only")
        # HTTPServer.server_bind calls socket.getfqdn; TCPServer performs the
        # same socket bind without that unnecessary external resolver lookup.
        TCPServer.server_bind(self)
        self.server_name = "127.0.0.1"
        self.server_port = self.server_address[1]

    def process_request(self, request, client_address):
        """Accept, then gate before a thread is ever created."""
        if not self.client_slots.acquire(timeout=CLIENT_GATE_TIMEOUT_S):
            try:
                request.close()      # bounded: refuse, never queue
            except OSError:          # pragma: no cover - defensive
                pass
            return
        try:
            super().process_request(request, client_address)
        except Exception:            # pragma: no cover - defensive
            self.client_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.client_slots.release()


MEDIA_PATH_PREFIX = '/media/'
# Fixed reserved opaque media id for host-configured media. It is u64::MAX:
# the UI BigInt counter is prevented from ever producing it, so a configured
# session identity can never collide with a browser-file session.
RESERVED_MEDIA_ID = str((1 << 64) - 1)
MEDIA_TOKEN_PATTERN = __import__('re').compile(r'[A-Za-z0-9_-]{16,}')


class BridgeError(Exception):
    """Short, non-sensitive boundary error."""


try:
    from analysis import AnalysisConfigError
except ImportError:            # pragma: no cover - analysis is optional
    AnalysisConfigError = Exception


def encode_command(request_id, body):
    if not isinstance(body, dict) or set(body) - {"command", "args"}:
        raise BridgeError("invalid_command")
    command, args = body.get("command"), body.get("args", [])
    if not isinstance(command, str) or command not in ARITY:
        raise BridgeError("unsupported_command")
    if not isinstance(args, list) or len(args) != ARITY[command]:
        raise BridgeError("invalid_arguments")
    for arg in args:
        if (not isinstance(arg, str) or not arg.isascii() or
                not arg.isdecimal() or len(arg) > 20):
            raise BridgeError("invalid_arguments")
        limit = (1 << 63) - 1 if command in ("position", "seek") else (1 << 64) - 1
        if int(arg) > limit:
            raise BridgeError("out_of_range")
    return ("\t".join([str(request_id), command, *args]) + "\n").encode("ascii")


def encode_internal(request_id, command, args=()):
    """Internal analysis intents; never reachable from an HTTP request body.

    The public table above stays deliberately strict. This private adapter
    only lets the host's own analysis controller use the *same* owned Rust
    process, serialization lock, request-id sequence and correlation for
    arming/acknowledging an analysis hold.
    """
    args = list(args)
    if command not in INTERNAL_ARITY or len(args) != INTERNAL_ARITY[command]:
        raise BridgeError("invalid_command")
    for index, arg in enumerate(args):
        if (not isinstance(arg, str) or not arg.isascii() or
                not arg.isdecimal() or len(arg) > 20):
            raise BridgeError("invalid_arguments")
        # The last two ack arguments are media positions (i64); the four
        # identity arguments are u64 tokens.
        limit = I64_MAX if (command == "ack" and index >= 4) else U64_MAX
        if int(arg) > limit:
            raise BridgeError("out_of_range")
    return ("\t".join([str(request_id), command, *args]) + "\n").encode("ascii")


class Bridge:
    """One owned worker, serialized requests, bounded response, terminal timeout."""

    def __init__(self, executable, timeout=2.0):
        self.timeout = timeout
        self.lock = threading.Lock()
        self.responses = queue.Queue(maxsize=2)
        self.sequence = 0
        self.closed = False
        self.process = subprocess.Popen(
            executable, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, bufsize=0,
        )
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            while True:
                line = self.process.stdout.readline(8193)
                if not line:
                    self.responses.put_nowait(BridgeError("bridge_closed"))
                    return
                if len(line) > 8192 or not line.endswith(b"\n"):
                    self.responses.put_nowait(BridgeError("invalid_response"))
                    return
                self.responses.put_nowait(line)
        except (OSError, ValueError, queue.Full):
            return

    def command(self, body):
        with self.lock:
            if self.closed:
                raise BridgeError("bridge_unavailable")
            next_id = self.sequence + 1
            if next_id > (1 << 32) - 1:
                self.close()
                raise BridgeError("request_counter_exhausted")
            wire = encode_command(next_id, body)
            self.sequence = next_id
            return self._round_trip(next_id, wire)

    def internal(self, command, args=()):
        """One private analysis command on the same owned Rust process.

        Shares the serialization lock, the request-id sequence and the bounded
        response queue with the public path, so bridge requests stay strictly
        one-at-a-time and no second Rust state is ever spawned. Never reachable
        from an HTTP request body: the public command table keeps its strict
        arity and argument validation.
        """
        with self.lock:
            if self.closed:
                raise BridgeError("bridge_unavailable")
            next_id = self.sequence + 1
            if next_id > (1 << 32) - 1:
                self.close()
                raise BridgeError("request_counter_exhausted")
            wire = encode_internal(next_id, command, args)
            self.sequence = next_id
            return self._round_trip(next_id, wire)

    def _round_trip(self, next_id, wire):
        try:
            self.process.stdin.write(wire)
            self.process.stdin.flush()
            response = self.responses.get(timeout=self.timeout)
            if isinstance(response, BridgeError):
                raise response
            result = json.loads(response)
            if (not isinstance(result, dict) or
                    result.get("request_id") != str(next_id) or
                    not isinstance(result.get("ok"), bool)):
                raise BridgeError("invalid_response")
            return result
        except (OSError, ValueError, queue.Empty, BridgeError) as error:
            self.close()
            if isinstance(error, BridgeError):
                raise
            raise BridgeError("bridge_unavailable") from None

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=1)
        for stream in (self.process.stdin, self.process.stdout):
            stream.close()
        self.reader.join(timeout=1)


class MediaSourceError(Exception):
    """Rejected media source. Carries a short code, never a raw path."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class MediaSource:
    """Single explicitly selected regular file, served under one opaque token.

    The file is opened once (O_RDONLY) and the descriptor is retained: reads
    use pread with an explicit offset, so there is no shared seek state, no
    reopen-per-request TOCTOU, and the size comes from fstat at open time.
    URLs, stdin, devices, directories and any other source are rejected
    before the open, with a short code instead of a raw path.
    """

    def __init__(self, path: Path | None):
        self._read_lock = threading.Lock()
        self._fd: int | None = None
        self._size = 0
        self._token: str | None = None
        self._media_id: str | None = None
        self._mime = "application/octet-stream"
        if path is None:
            return
        raw = str(path)
        # URL / stdin / device / directory style sources are rejected by
        # shape and by stat before any open happens.
        if raw.startswith("-") or "://" in raw or raw in (
                "/dev/stdin", "/dev/stdout", "/dev/stderr"):
            raise MediaSourceError("media_source_rejected")
        try:
            info = os.stat(raw)
        except OSError:
            raise MediaSourceError("media_source_unreadable") from None
        if not stat_module.S_ISREG(info.st_mode):
            raise MediaSourceError("media_not_regular_file")
        try:
            fd = os.open(raw, os.O_RDONLY | getattr(os, "O_BINARY", 0))
        except OSError:
            raise MediaSourceError("media_source_unreadable") from None
        # The opened descriptor is authoritative: re-check the file type and
        # take the size snapshot from it, not from the path.
        opened = os.fstat(fd)
        if not stat_module.S_ISREG(opened.st_mode):
            os.close(fd)
            raise MediaSourceError("media_not_regular_file")
        self._fd = fd
        self._size = opened.st_size
        self._token = secrets.token_urlsafe(32)
        self._media_id = RESERVED_MEDIA_ID
        mime, _ = mimetypes.guess_type(os.path.basename(raw))
        self._mime = mime or "application/octet-stream"

    def is_available(self) -> bool:
        return self._fd is not None

    def token(self) -> str | None:
        return self._token

    def media_id(self) -> str | None:
        return self._media_id

    def size(self) -> int:
        return self._size

    def mime(self) -> str:
        return self._mime

    def label(self) -> str:
        return "Configured local media" if self._fd is not None else ""

    def read_at(self, offset: int, length: int) -> bytes:
        """Bounded positional read from the retained descriptor."""
        with self._read_lock:
            if self._fd is None or length <= 0 or offset < 0:
                return b""
            count = min(length, MEDIA_CHUNK_SIZE)
            positional_read = getattr(os, "pread", None)
            if callable(positional_read):
                return positional_read(self._fd, count, offset)
            # Windows has no pread; serialize seek/read on the same retained
            # binary descriptor, never reopen the selected path.
            os.lseek(self._fd, offset, os.SEEK_SET)
            return os.read(self._fd, count)

    def stream(self, start: int, length: int, sink) -> int:
        """Feed [start, start+length) to sink in <=64 KiB chunks.

        Never allocates the whole range; returns the number of bytes written.
        """
        written = 0
        offset = start
        remaining = max(0, length)
        while remaining > 0:
            chunk = self.read_at(offset, remaining)
            if not chunk:
                break
            sink(chunk)
            written += len(chunk)
            offset += len(chunk)
            remaining -= len(chunk)
        return written

    def close(self) -> None:
        with self._read_lock:
            if self._fd is not None:
                try:
                    os.close(self._fd)
                except OSError:
                    pass
                self._fd = None


class Handler(BaseHTTPRequestHandler):
    server_version = "TihuluDevelopmentHost"
    # Dev simplicity on purpose: a single-threaded server with one request
    # (and its bounded media stream) per connection. A large full-file
    # stream occupies the host while it runs; API requests queue in the
    # listen backlog until it closes. Streaming large files concurrently is
    # an explicit current limitation, not a hidden one (tests use small
    # generated files).
    protocol_version = "HTTP/1.0"

    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def log_message(self, *_args):
        pass  # Do not log selected filenames, bodies, or local diagnostic details.

    def _reply(self, status, data, content_type="application/json", head=False):
        if isinstance(data, dict):
            data = json.dumps(data, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; media-src 'self' blob:; "
                         "style-src 'self' 'unsafe-inline'; connect-src 'self'; "
                         "object-src 'none'; frame-ancestors 'none'")
        self.end_headers()
        if not head:
            self.wfile.write(data)

    def _error(self, status, code, head=False):
        self._reply(status, {"ok": False, "error": code}, head=head)

    def _media_origin_ok(self):
        """Video requests cannot carry custom headers: the token plus the
        exact loopback origin is the authorization. No CORS is offered."""
        origin = self.headers.get("Origin")
        expected = f"http://127.0.0.1:{self.server.server_port}"
        if origin is not None and origin != expected:
            return False
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return False
        return True

    def _media_token(self, path):
        """Exactly one opaque segment after /media/; nothing else."""
        if not path.startswith(MEDIA_PATH_PREFIX):
            return None
        rest = path[len(MEDIA_PATH_PREFIX):]
        if not rest or "/" in rest or "\\" in rest:
            return None
        if not MEDIA_TOKEN_PATTERN.fullmatch(rest):
            return None
        return rest

    def _media_authorized(self, path):
        """Single authorization point for /media: host, token, origin.
        Responds at most once; returns True only when the request may read
        the configured file."""
        if not self._host_ok():
            return False
        media = getattr(self.server, "media", None)
        if media is None or not media.is_available():
            self._media_error(404, "not_found")
            return False
        token = self._media_token(path)
        if token is None or not secrets.compare_digest(token, media.token() or ""):
            self._media_error(404, "not_found")
            return False
        if not self._media_origin_ok():
            self._media_error(403, "invalid_client")
            return False
        return True

    def _media_error(self, status, code, content_range=None):
        """Media-path JSON error; no body is written for HEAD."""
        payload = json.dumps({"ok": False, "error": code},
                             separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        if content_range is not None:
            self.send_header("Content-Range", content_range)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def _media_headers(self, status, content_length, content_range=None):
        self.send_response(status)
        self.send_header("Content-Type", self.server.media.mime())
        self.send_header("Content-Length", str(content_length))
        if content_range is not None:
            self.send_header("Content-Range", content_range)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        # Cross-Origin-Resource-Policy on every media response; no CORS
        # headers are ever sent.
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.end_headers()

    def _parse_single_range(self, header, size):
        """Return (start, end_inclusive) or a status tuple for rejection.

        Only one single byte range is accepted: no multipart ranges, no
        unknown units, no empty files, nothing unbounded.
        """
        try:
            unit, _, spec = header.partition("=")
        except ValueError:
            return ("invalid",)
        if unit.lower() != "bytes" or not spec:
            return ("invalid",)
        if any(character.isspace() for character in spec):
            return ("invalid",)
        if "," in spec or not spec:
            return ("unsatisfiable",)  # multipart ranges are not served
        if spec.startswith("-"):
            digits = spec[1:]
            if not digits.isascii() or not digits.isdigit():
                return ("invalid",)
            suffix = int(digits)
            if suffix <= 0 or size == 0:
                return ("unsatisfiable",)
            start = max(0, size - suffix)
            return (start, size - 1)
        first, sep, second = spec.partition("-")
        if not sep or not first.isascii() or not first.isdigit():
            return ("invalid",)
        start = int(first)
        if second == "":
            end = size - 1
        else:
            if not second.isascii() or not second.isdigit():
                return ("invalid",)
            end = int(second)
        if size == 0 or start < 0 or end < start or start >= size:
            return ("unsatisfiable",)
        return (start, min(end, size - 1))

    def _media_descriptor(self):
        media = self.server.media
        if not media.is_available():
            return {"ok": True, "available": False}
        return {
            "ok": True,
            "available": True,
            "url": f"/media/{media.token()}",
            "media_id": media.media_id(),
            "label": media.label()
        }

    def do_HEAD(self):
        self.close_connection = True
        if not self._host_ok():
            return
        path = urlsplit(self.path).path
        if path == "/api/media":
            if self._client_ok():
                self._reply(200, self._media_descriptor(), head=True)
            return
        if path.startswith(MEDIA_PATH_PREFIX):
            if self._media_authorized(path):
                self._serve_media(head=True)
            return
        if path.startswith("/api/"):
            self._error(404, "not_found", head=True)
            return
        self._error(404, "not_found", head=True)

    def _serve_media(self, head=False):
        """Bounded single-range/full streaming from the retained fd."""
        media = self.server.media
        size = media.size()
        range_header = self.headers.get("Range")
        if range_header is None:
            self._media_headers(200, size)
            if not head:
                self._pump(media, 0, size)
            return
        parsed = self._parse_single_range(range_header, size)
        if parsed[0] == "invalid":
            self._media_error(416, "invalid_range", f"bytes */{size}")
            return
        if parsed[0] == "unsatisfiable":
            self._media_error(416, "range_not_satisfiable", f"bytes */{size}")
            return
        start, end = parsed
        length = end - start + 1
        self._media_headers(206, length, f"bytes {start}-{end}/{size}")
        if not head:
            self._pump(media, start, length)

    def _pump(self, media, start, length):
        try:
            media.stream(start, length, self.wfile.write)
        except (BrokenPipeError, ConnectionError, OSError):
            self.close_connection = True  # client vanished: stop cleanly

    def _host_ok(self):
        expected = f"127.0.0.1:{self.server.server_port}"
        if self.headers.get("Host") != expected:
            self._error(403, "invalid_host")
            return False
        return True

    def _client_ok(self):
        origin = self.headers.get("Origin")
        expected = f"http://127.0.0.1:{self.server.server_port}"
        if (self.headers.get("X-Tihulu-Client") != "1" or
                (origin is not None and origin != expected) or
                (self.command == "POST" and origin != expected) or
                self.headers.get("Sec-Fetch-Site") == "cross-site"):
            self._error(403, "invalid_client")
            return False
        return True

    def _analysis_unavailable(self):
        """Bounded status payload when no analysis backend is configured."""
        return {
            "ok": True, "available": False, "enabled": False,
            "status": "unavailable", "error": None, "identity": None,
            "coverage": None, "cues": [], "eof": False, "control": None,
        }

    def _analysis_handle(self):
        """Current bounded analysis snapshot, or the unavailable default."""
        controller = getattr(self.server, "analysis", None)
        if controller is None:
            return self._analysis_unavailable()
        # The translation root key is OPTIONAL for compatibility with earlier
        # hosts: a configured host always carries the full object (the
        # controller adds it), an unconfigured host omits it entirely. The
        # frozen analysis snapshot key set therefore stays untouched.
        return controller.snapshot()

    def _analysis_profiles_handle(self):
        controller = getattr(self.server, "analysis", None)
        if controller is None:
            self._error(409, "analysis_unavailable")
            return {"ok": False}
        return controller.profile_snapshot()

    def _analysis_profiles_post(self):
        """Explicit bounded CRUD on the named-profile surface.

        Its own route because a profile payload is larger than the frozen
        256-byte command body; the framing discipline is IDENTICAL (one
        content type, one single declared Content-Length, chunked refused)
        and the body limit is its own constant, never a raised global one.
        """
        if (self.headers.get("Content-Type", "").split(";")[0].strip() !=
                "application/json" or self.headers.get("Transfer-Encoding")):
            self._error(415, "invalid_content_type")
            return
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) > 1:
            self._error(400, "invalid_body_size")
            return
        try:
            length = int(self.headers.get("Content-Length", "-1"))
            if not 0 < length <= MAX_PROFILE_BODY_BYTES:
                self._error(413, "invalid_body_size")
                return
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError
            body = json.loads(raw)
        except (ValueError, OSError):
            self._error(400, "invalid_json")
            return
        if not isinstance(body, dict) or not isinstance(body.get("command"), str):
            self._error(400, "invalid_command")
            return
        if set(body) - {"command", "name", "profile"}:
            self._error(400, "invalid_command")
            return
        command = body["command"]
        name = body.get("name")
        profile = body.get("profile")
        controller = getattr(self.server, "analysis", None)
        if controller is None:
            self._error(409, "analysis_unavailable")
            return
        actions = {
            "profile_create": lambda: controller.profile_create(name, profile),
            "profile_update": lambda: controller.profile_update(name, profile),
            "profile_delete": lambda: controller.profile_delete(name),
            "profile_select": lambda: controller.profile_select(name),
        }
        action = actions.get(command)
        if action is None:
            self._error(400, "unsupported_command")
            return
        try:
            self._reply(200, action())
        except AnalysisConfigError as error:
            self._error(409, str(error))
        except Exception:
            self._error(503, "analysis_unavailable")

    def _analysis_diagnostics_handle(self):
        controller = getattr(self.server, "analysis", None)
        if controller is None:
            self._error(409, "analysis_unavailable")
            return {"ok": False}
        return controller.analysis_diagnostics()

    def _analysis_fullfile_handle(self):
        """Current bounded whole-file pre-pass snapshot, or its default.

        A separate route and key set: the frozen windowed analysis snapshot
        above is unchanged, so an earlier client keeps its exact contract.
        """
        controller = getattr(self.server, "analysis", None)
        if controller is None:
            return {
                "ok": True, "available": False, "enabled": False,
                "status": "unavailable", "error": None, "identity": None,
                "coverage": None, "cues": [], "eof": False, "cancelled": False,
            }
        return controller.fullfile_snapshot()

    def _analysis_command(self):
        """Same-origin protected start/stop only; no argument, no path, no model."""
        if (self.headers.get("Content-Type", "").split(";")[0].strip() !=
                "application/json" or self.headers.get("Transfer-Encoding")):
            self._error(415, "invalid_content_type")
            return
        if len(self.headers.get_all("Content-Length") or []) > 1:
            # A duplicate declared length is never merged or summed: the one
            # bounded single-declared body below stays the only framing.
            self._error(400, "invalid_body_size")
            return
        try:
            length = int(self.headers.get("Content-Length", "-1"))
            if not 0 < length <= MAX_ANALYSIS_BODY_BYTES:
                self._error(413, "invalid_body_size")
                return
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError
            body = json.loads(raw)
        except (ValueError, OSError):
            self._error(400, "invalid_json")
            return
        if not isinstance(body, dict):
            self._error(400, "invalid_command")
            return
        command = body.get("command")
        if not isinstance(command, str):
            self._error(400, "invalid_command")
            return
        if set(body) != {"command"}:
            self._error(400, "invalid_command")
            return
        controller = getattr(self.server, "analysis", None)
        if command == "start":
            action = controller.start_analysis if controller else None
        elif command == "stop":
            action = controller.stop_analysis if controller else None
        elif command == "fullfile_start":
            # Explicit whole-file pre-pass Start: bounded same-origin action,
            # never reachable from the public command table and never
            # triggered implicitly.
            action = controller.start_fullfile if controller else None
        elif command == "fullfile_stop":
            action = controller.stop_fullfile if controller else None
        elif command == "translation_start":
            action = controller.start_translation if controller else None
        elif command == "translation_stop":
            action = controller.stop_translation if controller else None
        else:
            self._error(400, "unsupported_command")
            return
        if action is None:
            self._error(409, "analysis_unavailable")
            return
        try:
            self._reply(200, action())
        except AnalysisConfigError as error:
            # A rejected translation action is a short code, never a traceback.
            self._error(409, str(error))
        except Exception:
            # A controller failure is a short code; never a path or a traceback.
            self._error(503, "analysis_unavailable")

    def _dispatch(self, body):
        try:
            result = self.server.bridge.command(body)
            self._reply(200, result)
        except BridgeError as error:
            code = str(error)
            status = 400 if code in {
                "invalid_command", "unsupported_command", "invalid_arguments", "out_of_range"
            } else 503
            self._error(status, code)

    def do_GET(self):
        if not self._host_ok():
            return
        path = urlsplit(self.path).path
        if path == "/api/state":
            if self._client_ok():
                self._dispatch({"command": "state", "args": []})
            return
        if path == "/api/analysis":
            # Origin-protected status: same-origin custom header, bounded JSON.
            if self._client_ok():
                self._reply(200, self._analysis_handle())
            return
        if path == "/api/analysis/profiles":
            # Origin-protected named-profile surface: names and the active
            # selection only, never a payload, model or path. Same shape as
            # the whole-file snapshot; every other /api path stays a 404.
            if self._client_ok():
                self._reply(200, self._analysis_profiles_handle())
            return
        if path == "/api/analysis/diagnostics":
            # Origin-protected READ-ONLY AI readiness report: the frozen
            # legacy ai_diagnostics contract. No RF access, no download, no
            # inference, no settings write; detected hardware is never
            # represented as a working backend. Every other /api path stays
            # a 404.
            if self._client_ok():
                self._reply(200, self._analysis_diagnostics_handle())
            return
        if path == "/api/analysis/fullfile":
            # Origin-protected whole-file pre-pass status: the same client
            # gate, a separate bounded key set; every other /api path below
            # stays a 404.
            if self._client_ok():
                self._reply(200, self._analysis_fullfile_handle())
            return
        if path == "/api/media":
            if self._client_ok():
                self._reply(200, self._media_descriptor())
            return
        if path.startswith(MEDIA_PATH_PREFIX):
            # Media authorization is separate: exact host + opaque token +
            # origin policy. A <video> request carries no custom header.
            if self._media_authorized(path):
                self._serve_media()
            return
        if path.startswith("/api/"):
            self._error(404, "not_found")
            return
        relative = unquote(path).lstrip("/") or "index.html"
        # Explicit allowlist: never serve source tests, arbitrary directories or symlinks.
        allowed = {"index.html", "app.js", "state.js", "bridge-client.js",
                   "styles.css", "system-font.css", "analysis-client.js",
                    "analysis-adapter.js", "media-audio.js"}
        if relative not in allowed:
            self._error(404, "not_found")
            return
        target = UI_ROOT / relative
        if target.is_symlink() or not target.is_file():
            self._error(404, "not_found")
            return
        content_type = mimetypes.guess_type(relative)[0] or "application/octet-stream"
        self._reply(200, target.read_bytes(), content_type)

    def _drain_bounded_body(self, cap: int = MAX_ANALYSIS_BODY_BYTES) -> None:
        """Bounded drain of a KNOWN-length body before a rejection reply.

        An unknown route answers 404 and closes the connection. Closing a
        socket that still holds UNREAD received bytes can reset the connection.
        This is a plausible explanation for the observed Windows error 10053,
        not a packet-level diagnosis. A valid, fully framed body is therefore
        drained first, under these bounds only:

        * ONE single `Content-Length` header (duplicates are refused, never
          merged or summed) and NO `Transfer-Encoding` at all, including an
          empty value: a chunked or unknown-length body is never read, it is
          refused and may reset, and that is never claimed as graceful
          transport for an attacker;
        * the length text is pure ASCII digits and short enough to count
          before conversion. An oversized, non-numeric or comma-list length
          is never drained; long digit strings never reach int();
        * the drain reads at most one recv per iteration (`read1`, so a single
          call can never buffer more than the socket timeout allows), the
          socket timeout is set to the REMAINING total budget before each
          read, and the loop stops at a total monotonic deadline — a client
          that trickles bytes cannot stretch it beyond the per-connection
          timeout;
        * the previous timeout is always restored, and an incomplete body ends
          the drain at the deadline instead of blocking the reply.

        This is a guard for the unknown-route rejection only; the validated
        API handlers below are unchanged.
        """
        if self.headers.get_all("Transfer-Encoding"):
            return
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1:
            return
        length_text = lengths[0].strip()
        if not length_text or len(length_text) > 4:
            return                      # count BEFORE any int() conversion
        if not (length_text.isascii() and length_text.isdigit()):
            return
        length = int(length_text)
        if not 0 < length <= cap:
            return
        previous = self.connection.gettimeout()
        budget = min(3.0, previous if previous and previous > 0 else 3.0)
        deadline = time.monotonic() + budget
        try:
            while length > 0:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return
                self.connection.settimeout(remaining)
                chunk = self.rfile.read1(min(length, 256))
                if not chunk:
                    return
                length -= len(chunk)
        except OSError:
            return
        finally:
            try:
                self.connection.settimeout(previous)
            except OSError:
                pass

    def do_POST(self):
        self.close_connection = True
        if not self._host_ok() or not self._client_ok():
            return
        path = urlsplit(self.path).path
        if path == "/api/analysis":
            # Origin-protected start/stop only; strict body, no argument or path.
            self._analysis_command()
            return
        if path == "/api/analysis/profiles":
            # Origin-protected explicit named-profile CRUD: one bounded body,
            # the same framing discipline, its own constant (never a raised
            # global bound). Nothing implicit and nothing auto-selected.
            self._analysis_profiles_post()
            return
        if path != "/api/command":
            # Drain a bounded, fully framed body before 404 to avoid an
            # unread-body close potentially masking the response with a reset.
            self._drain_bounded_body()
            self._error(404, "not_found")
            return
        if (self.headers.get("Content-Type", "").split(";")[0].strip() !=
                "application/json" or self.headers.get("Transfer-Encoding")):
            self._error(415, "invalid_content_type")
            return
        try:
            length = int(self.headers.get("Content-Length", "-1"))
            if not 0 < length <= 2048:
                self._error(413, "invalid_body_size")
                return
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise ValueError
            body = json.loads(raw)
        except (ValueError, OSError):
            self._error(400, "invalid_json")
            return
        self._dispatch(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bridge", type=Path, required=True)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--media", type=Path, default=None,
                        help="Single explicit media file to serve (no directory, no stdin, no device)")
    # Optional real analysis wiring: explicit existing local assets only. The
    # worker starts only on an authenticated same-origin Start action; nothing
    # is scanned, downloaded, loaded or exposed over HTTP. Default: disabled.
    parser.add_argument("--analysis-model", type=Path, default=None,
                        help="explicit existing local model directory (optional)")
    parser.add_argument("--analysis-backend", default="faster-whisper",
                        choices=["faster-whisper", "whisper-cpp"],
                        help="analysis backend (default: faster-whisper)")
    parser.add_argument("--analysis-whisper-cli", type=Path, default=None,
                        help="explicit local whisper.cpp CLI executable (native backend)")
    parser.add_argument("--analysis-python", default=None,
                        help="interpreter for the analysis worker (default: current)")
    parser.add_argument("--analysis-device", default="cpu", choices=["cpu", "cuda"])
    parser.add_argument("--analysis-ffmpeg", default=None,
                        help="explicit local ffmpeg executable (optional)")
    # Optional real translation wiring: all four are required if any is
    # supplied (no defaults, no discovery). Disabled otherwise; nothing is
    # imported, loaded or scanned when unconfigured.
    parser.add_argument("--translation-python", default=None,
                        help="interpreter for the translation worker")
    parser.add_argument("--translation-package-dir", type=Path, default=None,
                        help="explicit local extracted Argos package directory")
    parser.add_argument("--translation-source", default=None,
                        help="configured source language code (ISO 639)")
    parser.add_argument("--translation-target", default=None,
                        help="configured target language code (ISO 639)")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("port must be in 0..65535")
    executable = args.bridge.resolve(strict=True)
    bridge = Bridge([str(executable)])
    media = MediaSource(None)
    try:
        media = MediaSource(args.media)
    except MediaSourceError as error:
        # Short code only: never echo the requested raw path.
        print(f"host: media rejected ({error.code})", file=sys.stderr, flush=True)
        bridge.close()
        return 2

    controller = None
    if args.analysis_model is not None:
        # Imported only for the optional path: default startup stays light.
        from analysis import (AnalysisConfig, AnalysisController,
                              validate_analysis_config)
        error = validate_analysis_config(
            media=str(args.media), model=str(args.analysis_model),
            device=args.analysis_device, ffmpeg=args.analysis_ffmpeg,
            whisper_cli=(str(args.analysis_whisper_cli)
                         if args.analysis_whisper_cli else None),
            python=args.analysis_python, backend=args.analysis_backend)
        if error:
            # Short code only: never echo a raw path or model name.
            print(f"host: analysis config rejected ({error})", file=sys.stderr,
                  flush=True)
            bridge.close()
            media.close()
            return 2
        config = AnalysisConfig(
            media=str(args.media), model=str(args.analysis_model),
            device=args.analysis_device, ffmpeg=(str(args.analysis_ffmpeg)
                                                 if args.analysis_ffmpeg else None),
            whisper_cli=(str(args.analysis_whisper_cli)
                         if args.analysis_whisper_cli else None),
            python=args.analysis_python, backend=args.analysis_backend)
        controller = AnalysisController(bridge=bridge, media=media, config=config)
        controller.start()      # bounded polling only: no worker, no model load

    translation_controller = None
    translation_error = None
    # argparse converts --translation-package-dir to a Path; the config
    # contract is plain strings. Convert ONLY the value the CLI owns, and
    # only when it was supplied: no semantic relaxation, no other coercion.
    translation_values = (
        args.translation_python,
        str(args.translation_package_dir)
        if args.translation_package_dir is not None else None,
        args.translation_source, args.translation_target)
    if any(value is not None for value in translation_values):
        # All-or-none, validated BEFORE the socket binds. Translation
        # consumes ASR cues, so it requires the analysis wiring: without it
        # there is no identity/position provider and no cues at all.
        from translation_controller import translation_config_dict
        translation_settings = translation_config_dict(
            python=translation_values[0], package_dir=translation_values[1],
            source=translation_values[2], target=translation_values[3])
        if translation_settings is None or "__error__" in translation_settings:
            translation_error = "bad_translation_config"
        elif controller is None:
            # Explicit code, never an AttributeError on a null controller.
            translation_error = "analysis_not_configured"
        else:
            from translation.supervisor import validate_translation_config
            translation_error = validate_translation_config(
                **translation_settings)
        if translation_error:
            # Short code only: never echo a raw path, package or model name.
            print(f"host: translation config rejected ({translation_error})",
                  file=sys.stderr, flush=True)
            if controller is not None:
                controller.shutdown()
            bridge.close()
            media.close()
            return 2
        from translation_controller import TranslationController
        translation_controller = TranslationController(
            config=translation_settings,
            identity_provider=controller.fresh_identity,
            position_provider=controller.fresh_playhead)
        controller.attach_translation(translation_controller)

    server = None
    try:
        server = LoopbackHTTPServer(("127.0.0.1", args.port), Handler)
        server.bridge = bridge
        server.media = media
        server.analysis = controller
        server.translation = translation_controller
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
    finally:
        # Ordered teardown: stop the analysis controller (which stops the
        # translation controller and its owned worker FIRST), then the server,
        # then the owned bridge and media descriptor.
        if controller is not None:
            controller.shutdown()
        if translation_controller is not None and controller is None:
            translation_controller.shutdown()
        if server is not None:
            server.server_close()
        bridge.close()
        media.close()


if __name__ == "__main__":
    sys.exit(main())
