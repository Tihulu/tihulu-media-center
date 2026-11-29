"""Loopback-only development host; no model, media upload, or production settings."""

import argparse
import json
import mimetypes
import queue
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


UI_ROOT = Path(__file__).resolve().parents[1] / "ui"
ARITY = {
    "open": 1, "play": 0, "pause": 0, "resume": 0, "position": 1,
    "seek": 1, "appearance": 0, "stop": 0, "state": 0,
}


class BridgeError(Exception):
    """Short, non-sensitive boundary error."""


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


class Handler(BaseHTTPRequestHandler):
    server_version = "TihuluDevelopmentHost"

    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def log_message(self, *_args):
        pass  # Do not log selected filenames, bodies, or local diagnostic details.

    def _reply(self, status, data, content_type="application/json"):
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
        self.wfile.write(data)

    def _error(self, status, code):
        self._reply(status, {"ok": False, "error": code})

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
        if path.startswith("/api/"):
            self._error(404, "not_found")
            return
        relative = unquote(path).lstrip("/") or "index.html"
        # Explicit allowlist: never serve source tests, arbitrary directories or symlinks.
        allowed = {"index.html", "app.js", "state.js", "bridge-client.js",
                   "styles.css", "system-font.css"}
        if relative not in allowed:
            self._error(404, "not_found")
            return
        target = UI_ROOT / relative
        if target.is_symlink() or not target.is_file():
            self._error(404, "not_found")
            return
        content_type = mimetypes.guess_type(relative)[0] or "application/octet-stream"
        self._reply(200, target.read_bytes(), content_type)

    def do_POST(self):
        self.close_connection = True
        if not self._host_ok() or not self._client_ok():
            return
        if urlsplit(self.path).path != "/api/command":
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
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("port must be in 0..65535")
    executable = args.bridge.resolve(strict=True)
    bridge = Bridge([str(executable)])
    try:
        with HTTPServer(("127.0.0.1", args.port), Handler) as server:
            server.bridge = bridge
            print(f"http://127.0.0.1:{server.server_port}", flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        bridge.close()


if __name__ == "__main__":
    main()
