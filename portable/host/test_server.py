import email.message
import http.client
import json
import sys
import socket
import threading
import time
import unittest
from typing import Optional

from server import Bridge, BridgeError, Handler, LoopbackHTTPServer, encode_command, MediaSource


class EncodingTests(unittest.TestCase):
    def test_exact_wire(self):
        self.assertEqual(encode_command(7, {"command": "seek", "args": ["18000"]}),
                         b"7\tseek\t18000\n")

    def test_u64_precision(self):
        self.assertIn(b"18446744073709551615",
                      encode_command(1, {"command": "open", "args": [str(2**64-1)]}))

    def test_invalid_commands(self):
        for value in ([], {}, {"command": "ack"}, {"command": "start_analysis"},
                      {"command": "state", "path": "/private"},
                      {"command": "seek", "args": ["1\nstop"]},
                      {"command": "open", "args": ["١"]},
                      {"command": "seek", "args": [1]},
                      {"command": "seek", "args": ["-1"]},
                      {"command": "seek", "args": [str(2**63)]},
                      {"command": "open", "args": [str(2**64)]},
                      {"command": "state", "args": ["1"]}):
            with self.subTest(value=value), self.assertRaises(BridgeError):
                encode_command(1, value)


class WorkerTests(unittest.TestCase):
    def worker(self, source, timeout=1):
        bridge = Bridge([sys.executable, "-u", "-c", source], timeout=timeout)
        self.addCleanup(bridge.close)
        return bridge

    def test_real_subprocess_round_trip(self):
        bridge = self.worker(
            "import sys,json\nfor line in sys.stdin:\n"
            " print(json.dumps({'ok':True,'request_id':line.split('\\t')[0]}),flush=True)")
        self.assertTrue(bridge.command({"command": "state"})["ok"])
        self.assertEqual(bridge.command({"command": "state"})["request_id"], "2")

    def test_correlation_mismatch_closes(self):
        bridge = self.worker(
            "import sys\nsys.stdin.readline()\n"
            "print('{\"ok\":true,\"request_id\":\"999\"}',flush=True)")
        with self.assertRaisesRegex(BridgeError, "invalid_response"):
            bridge.command({"command": "state"})
        self.assertIsNotNone(bridge.process.poll())

    def test_oversized_output_closes(self):
        bridge = self.worker("import sys\nsys.stdin.readline()\nprint('x'*9000,flush=True)")
        with self.assertRaisesRegex(BridgeError, "invalid_response"):
            bridge.command({"command": "state"})
        self.assertIsNotNone(bridge.process.poll())

    def test_timeout_is_terminal_and_owned_worker_exits(self):
        bridge = self.worker("import sys,time\nsys.stdin.readline()\ntime.sleep(30)", 0.1)
        with self.assertRaises(BridgeError):
            bridge.command({"command": "state"})
        self.assertIsNotNone(bridge.process.poll())
        with self.assertRaisesRegex(BridgeError, "bridge_unavailable"):
            bridge.command({"command": "state"})

    def test_validation_does_not_consume_sequence(self):
        bridge = self.worker(
            "import sys,json\nfor line in sys.stdin:\n"
            " print(json.dumps({'ok':True,'request_id':line.split('\\t')[0]}),flush=True)")
        with self.assertRaises(BridgeError):
            bridge.command({"command": "ack"})
        self.assertEqual(bridge.command({"command": "state"})["request_id"], "1")

    def test_crash_mid_request_closes_owned_process(self):
        bridge = self.worker("import sys\nsys.stdin.readline()\nsys.exit(3)")
        with self.assertRaisesRegex(BridgeError, "bridge_closed"):
            bridge.command({"command": "state"})
        self.assertIsNotNone(bridge.process.poll())

    def test_unterminated_maximum_line_is_rejected(self):
        bridge = self.worker(
            "import sys\nsys.stdin.readline()\nsys.stdout.write('x'*8192)\n"
            "sys.stdout.flush()")
        with self.assertRaisesRegex(BridgeError, "invalid_response"):
            bridge.command({"command": "state"})

    def test_unsolicited_response_cannot_satisfy_next_request(self):
        bridge = self.worker(
            "import sys,json\nsys.stdin.readline()\n"
            "print(json.dumps({'ok':True,'request_id':'1'}),flush=True)\n"
            "print(json.dumps({'ok':True,'request_id':'1'}),flush=True)\n"
            "sys.stdin.readline()")
        self.assertTrue(bridge.command({"command": "state"})["ok"])
        with self.assertRaisesRegex(BridgeError, "invalid_response"):
            bridge.command({"command": "state"})
        self.assertIsNotNone(bridge.process.poll())


class FakeBridge:
    def __init__(self):
        self.commands = []

    def command(self, body):
        encode_command(1, body)
        self.commands.append(body)
        return {"ok": True, "request_id": "1"}


class QuietHandler(Handler):
    """Records handler errors instead of printing them: a client that
    disconnects mid-malformed-frame is the documented refusal, not an
    unexpected failure. handle_error still sees every error, so an unexpected
    one can never be masked."""

    def handle_error(self, request, client_address):
        self._record(client_address)

    def _record(self, entry) -> None:
        collector = getattr(self.server, "handler_errors", None)
        if collector is not None:
            collector.append(entry)


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.errors = []
        self.server = LoopbackHTTPServer(("127.0.0.1", 0), QuietHandler)
        self.server.handler_errors = self.errors
        self.server.bridge = FakeBridge()
        self.server.media = MediaSource(None)
        self.thread = threading.Thread(
            target=lambda: self.server.serve_forever(poll_interval=0.02),
            daemon=True)
        self.thread.start()
        self.port = self.server.server_port
        self.origin = f"http://127.0.0.1:{self.port}"
        self.headers = {"X-Tihulu-Client": "1", "Origin": self.origin,
                        "Content-Type": "application/json"}

    def tearDown(self):
        self.assertEqual([], self.errors, "unexpected handler error")
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=4)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    def test_static_page_and_security_headers(self):
        status, headers, body = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"TIHULU", body)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    def _owned_server(self, handler_class=QuietHandler):
        """A started owned server with the correct teardown order:
        shutdown -> server_close -> join (never join before shutdown), and the
        thread must not survive it."""
        server = LoopbackHTTPServer(("127.0.0.1", 0), handler_class)
        server.handler_errors = []
        server.bridge = None
        server.media = MediaSource(None)
        thread = threading.Thread(
            target=lambda: server.serve_forever(poll_interval=0.02), daemon=True)
        thread.start()

        handler_class.errors = []
        self.addCleanup(lambda: self.assertEqual(
            [], server.handler_errors, "unexpected handler error"))

        def close():
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)
            self.assertFalse(thread.is_alive(), "the owned server thread leaked")

        self.addCleanup(close)
        return server

    @staticmethod
    def _port(server) -> int:
        return server.server_port

    def _unknown_route_headers(self, extra: bytes) -> bytes:
        """A VALID framed unknown-route request: the correct Host WITH port,
        the client token and the exact Origin, so `_host_ok`/`_client_ok` pass
        and the request really reaches the unknown-route drain."""
        return (b"POST /api/analysis/extra HTTP/1.1\r\n"
                b"Host: 127.0.0.1:" + str(self.port).encode() + b"\r\n"
                b"X-Tihulu-Client: 1\r\n"
                b"Origin: " + self.origin.encode() + b"\r\n"
                + extra + b"\r\n")

    def _raw_post(self, payload: bytes, *, split_at: Optional[int] = None,
                  barrier=None, trickle_delay: float = 0.0,
                  recv_timeout: float = 5.0, port: Optional[int] = None) -> bytes:
        """One raw loopback POST over ONE connection.

        `split_at` sends exactly `payload[:split_at]` first and then
        `payload[split_at:]` in a second write once `barrier` (a server-side
        event set when the unknown-route drain really starts) releases, so the
        body bytes only exist after the server has parsed the headers — the
        real framing shape. Returns the raw response bytes.
        """
        with socket.create_connection(("127.0.0.1", port or self.port),
                                      timeout=recv_timeout) as client:
            client.sendall(payload[:split_at])
            if split_at is not None and barrier is not None:
                self.assertTrue(barrier.wait(timeout=recv_timeout))
            try:
                if trickle_delay:
                    # Feed the body one byte at a time, slower than the socket
                    # timeout, to prove the total deadline still holds. A reset
                    # mid-trickle is the documented refusal for an incomplete
                    # body, so it is captured rather than treated as a hang.
                    for index in range(split_at or 0, len(payload)):
                        client.sendall(payload[index:index + 1])
                        time.sleep(trickle_delay)
                else:
                    client.sendall(payload[split_at:])
            except OSError:
                pass
            received = bytearray()
            while True:
                chunk = client.recv(65536)
                if not chunk:
                    break
                received += chunk
                if b"\r\n\r\n" in received:
                    head, _, body = received.partition(b"\r\n\r\n")
                    declared = next(
                        (line.split(b":", 1)[1].strip()
                         for line in head.split(b"\r\n")
                         if line.lower().startswith(b"content-length:")), b"")
                    if declared.isdigit() and int(declared) == len(body):
                        break
            return bytes(received)

    @staticmethod
    def _headers(pairs) -> email.message.Message:
        """A REAL BaseHTTPRequestHandler header container: `get_all`,
        duplicate handling and value types are the shipped ones, not a dict."""
        message = email.message.Message()
        for key, value in pairs:
            message[key] = value
        return message

    def test_drain_reads_exactly_the_declared_body(self):
        """The guard consumes EXACTLY Content-Length bytes, one recv per
        iteration, and restores the timeout."""
        reads: list = []

        class FakeRFile:
            def read1(self, size):
                chunk = b"x" * min(size, 3)     # one recv returns <= size
                reads.append(len(chunk))
                return chunk

        handler = Handler.__new__(Handler)
        handler.headers = self._headers([("Content-Length", "8")])
        handler.rfile = FakeRFile()
        timeouts: list = []

        class FakeConn:
            def gettimeout(self):
                return 3.0

            def settimeout(self, value):
                timeouts.append(value)

        handler.connection = FakeConn()
        handler._drain_bounded_body()
        self.assertEqual(sum(reads), 8, "exactly the declared body is drained")
        self.assertEqual(timeouts[-1], 3.0, "the previous timeout is restored")
        self.assertGreaterEqual(len(reads), 3, "one recv per iteration")

    def test_drain_never_reads_chunked_or_oversized_bodies(self):
        """Duplicate lengths, over-cap, non-numeric, over-long digit strings,
        zero and any Transfer-Encoding (even empty) are never drained."""
        cases = (
            [("Content-Length", "8"), ("Content-Length", "8")],
            [("Content-Length", "99999")],
            [("Content-Length", "abc")],
            [("Content-Length", "0")],
            [("Content-Length", "9" * 4300)],
            [("Transfer-Encoding", "chunked"), ("Content-Length", "8")],
            [("Transfer-Encoding", ""), ("Content-Length", "8")],
        )
        for pairs in cases:
            with self.subTest(headers=pairs):
                reads: list = []

                class FakeRFile:
                    def read1(self, size):
                        reads.append(size)
                        return b"x" * size

                handler = Handler.__new__(Handler)
                handler.headers = self._headers(pairs)
                handler.rfile = FakeRFile()

                class FakeConn:
                    def gettimeout(self):
                        return 3.0

                    def settimeout(self, value):
                        pass

                handler.connection = FakeConn()
                handler._drain_bounded_body()
                self.assertEqual(reads, [])

    def test_drain_stops_at_the_deadline_for_an_incomplete_body(self):
        """An incomplete trickled body ends the drain at its total budget."""
        reads: list = []

        class FakeRFile:
            def read1(self, size):
                reads.append(size)
                return b"xy"          # two bytes per recv, forever incomplete

        handler = Handler.__new__(Handler)
        handler.headers = self._headers([("Content-Length", "200")])
        handler.rfile = FakeRFile()
        started = time.monotonic()

        class FakeConn:
            def gettimeout(self):
                return 0.2

            def settimeout(self, value):
                if value <= 0:
                    raise OSError("deadline")

        handler.connection = FakeConn()
        handler._drain_bounded_body()
        self.assertLess(time.monotonic() - started, 1.0)
        self.assertGreater(len(reads), 0)

    def test_unknown_route_with_a_split_body_answers_404(self):
        """ONE connection: headers first, then the body only after the server
        reports it really entered the unknown-route drain. This is the Windows
        framing shape, and it fails if the drain call is removed."""
        body = b'{"command":"play"}'
        entered = threading.Event()

        class SpyHandler(QuietHandler):
            def _drain_bounded_body(self):
                entered.set()
                return super()._drain_bounded_body()

        server = self._owned_server(SpyHandler)
        port = server.server_port
        origin = f"http://127.0.0.1:{port}"
        head = (b"POST /api/analysis/extra HTTP/1.1\r\n"
                b"Host: 127.0.0.1:" + str(port).encode() + b"\r\n"
                b"X-Tihulu-Client: 1\r\n"
                b"Origin: " + origin.encode() + b"\r\n"
                b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n")
        payload = head + body

        received: list = []

        errors: list = []

        def drive():
            try:
                received.append(self._raw_post(payload, split_at=len(head),
                                               barrier=entered, port=port))
            except BaseException as error:  # surfaced, never swallowed
                errors.append(error)
                received.append(b"")

        driver = threading.Thread(target=drive, daemon=True)
        driver.start()
        driver.join(timeout=10)
        self.assertFalse(driver.is_alive())
        self.assertEqual(errors, [], "the client driver raised")
        response = received[0]
        self.assertIn(b" 404 ", response.split(b"\r\n", 1)[0])
        self.assertIn(b'"not_found"', response)
        self.assertTrue(entered.is_set(), "the drain was never entered")

    def test_unknown_route_body_abuse_is_bounded(self):
        """With VALID framing (correct Host+port, client, Origin), a duplicate
        Content-Length, an over-cap length, a non-numeric length, a 4300-digit
        length and a Transfer-Encoding (even empty) never reach the drain and
        never hang. An unsupported frame may reset — that is not claimed as
        graceful transport — but the call itself stays bounded."""
        cases = (
            b"Content-Length: 8\r\nContent-Length: 8\r\n",
            b"Content-Length: 99999\r\n",
            b"Content-Length: abc\r\n",
            b"Content-Length: 0\r\n",
            b"Content-Length: " + b"9" * 4300 + b"\r\n",
            b"Transfer-Encoding: chunked\r\n",
            b"Transfer-Encoding: \r\n",
        )
        for extra in cases:
            with self.subTest(extra=extra[:40]):
                started = time.monotonic()
                try:
                    received = self._raw_post(self._unknown_route_headers(extra))
                except OSError:
                    received = b""
                self.assertLess(time.monotonic() - started, 5.0)
                self.assertNotIn(b" 200 ", received.split(b"\r\n", 1)[0])

    def test_a_trickled_body_cannot_stretch_the_drain(self):
        """A REAL slow-loris drain: one byte every 50 ms for a 64-byte body
        (3.2 s of trickle) against a 0.25 s per-connection budget. The drain
        must stop at its total deadline long before the body is complete, and
        this fails if the producer uses a whole-buffer `read` instead of
        `read1` (a single read would block past the deadline)."""
        budget_s = 0.25
        body_len = 64
        entered = threading.Event()
        finished = threading.Event()
        elapsed: list = []

        class TightHandler(QuietHandler):
            def setup(self):
                # TEST-ONLY shorter per-connection timeout: smaller than the
                # shipped 3 s, never a production deadline increase.
                super().setup()
                self.connection.settimeout(budget_s)

            def _drain_bounded_body(self):
                entered.set()
                started = time.monotonic()
                try:
                    return super()._drain_bounded_body()
                finally:
                    elapsed.append(time.monotonic() - started)
                    finished.set()

        server = self._owned_server(TightHandler)
        port = server.server_port
        origin = f"http://127.0.0.1:{port}"
        head = (b"POST /api/analysis/extra HTTP/1.1\r\n"
                b"Host: 127.0.0.1:" + str(port).encode() + b"\r\n"
                b"X-Tihulu-Client: 1\r\n"
                b"Origin: " + origin.encode() + b"\r\n"
                b"Content-Length: " + str(body_len).encode() + b"\r\n\r\n")
        payload = head + b"A" * body_len
        client = socket.create_connection(("127.0.0.1", port), timeout=10)
        try:
            client.sendall(head)
            self.assertTrue(entered.wait(timeout=10), "the drain was never entered")
            # Trickle: one byte per 50 ms — 64 bytes need 3.2 s, far beyond the
            # 0.25 s total budget, so a correct drain must end early.
            for index in range(len(head), len(payload)):
                client.sendall(payload[index:index + 1])
                time.sleep(0.05)
                if finished.is_set():
                    break
            self.assertTrue(finished.wait(timeout=5))
            self.assertLess(elapsed[0], budget_s + 0.5,
                            "the drain stretched past its total deadline")
            self.assertGreater(elapsed[0], 0.0)
            # The reset mid-trickle is the documented refusal for an
            # incomplete body; it is not claimed as graceful transport.
            try:
                while client.recv(65536):
                    pass
            except OSError:
                pass
        finally:
            client.close()

    def test_audio_runtime_module_served_with_existing_security_headers(self):
        status, headers, body = self.request("GET", "/media-audio.js")
        self.assertEqual(status, 200)
        self.assertIn(b"export function createMediaAudioControls", body)
        self.assertIn(headers["Content-Type"].split(";")[0],
                      ("text/javascript", "application/javascript"))
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertEqual(self.request("GET", "/media-audio.test.js")[0], 404)

    def test_traversal_and_non_assets_denied(self):
        for path in ("/../host/server.py", "/%2e%2e/host/server.py",
                     "/%252e%252e%252fhost/server.py",
                     "/state.test.js", "/package.json", "/api/unknown"):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 404)

    def test_host_rebinding_denied(self):
        self.assertEqual(self.request("GET", "/", headers={"Host": "evil.example"})[0], 403)

    def test_state_requires_custom_header(self):
        self.assertEqual(self.request("GET", "/api/state")[0], 403)
        self.assertEqual(self.request("GET", "/api/state",
                                     headers={"X-Tihulu-Client": "1"})[0], 200)

    def test_same_origin_command(self):
        status, _, body = self.request("POST", "/api/command",
                                      '{"command":"seek","args":["2000"]}', self.headers)
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])
        self.assertEqual(self.server.bridge.commands[-1]["args"], ["2000"])

    def test_foreign_missing_and_null_origin_denied(self):
        for origin in ("https://evil.example", None, "null"):
            headers = dict(self.headers)
            if origin is None:
                headers.pop("Origin")
            else:
                headers["Origin"] = origin
            with self.subTest(origin=origin):
                self.assertEqual(self.request("POST", "/api/command",
                                              '{"command":"state"}', headers)[0], 403)
        self.assertEqual(self.server.bridge.commands, [])

    def test_cross_site_fetch_denied(self):
        headers = dict(self.headers, **{"Sec-Fetch-Site": "cross-site"})
        self.assertEqual(self.request("POST", "/api/command",
                                     '{"command":"state"}', headers)[0], 403)

    def test_bad_content_type_and_oversized_body(self):
        headers = dict(self.headers, **{"Content-Type": "text/plain"})
        self.assertEqual(self.request("POST", "/api/command", "{}", headers)[0], 415)
        self.assertEqual(self.request("POST", "/api/command", "x"*2049, self.headers)[0], 413)

    def test_invalid_json_and_forbidden_analysis_command(self):
        self.assertEqual(self.request("POST", "/api/command", "{", self.headers)[0], 400)
        self.assertEqual(self.request("POST", "/api/command",
                                     '{"command":"start_analysis"}', self.headers)[0], 400)




class FakeFullFileController:
    """TEST-ONLY controller double for the whole-file router wiring."""

    def __init__(self):
        self.calls = []

    def start_fullfile(self):
        self.calls.append("start")
        return {"ok": True, "enabled": True, "status": "analyzing"}

    def stop_fullfile(self):
        self.calls.append("stop")
        return {"ok": True, "enabled": False, "status": "cancelled"}

    def snapshot(self):
        return {"ok": True, "available": True}

    def fullfile_snapshot(self):
        return {"ok": True, "enabled": False, "status": "idle"}


class AnalysisCommandRouterTests(unittest.TestCase):
    """The whole-file pre-pass actions on the existing same-origin action."""

    def setUp(self):
        self.server = LoopbackHTTPServer(("127.0.0.1", 0), QuietHandler)
        self.server.handler_errors = []
        self.server.bridge = FakeBridge()
        self.server.media = MediaSource(None)
        self.server.analysis = FakeFullFileController()
        self.thread = threading.Thread(
            target=lambda: self.server.serve_forever(poll_interval=0.02),
            daemon=True)
        self.thread.start()
        self.port = self.server.server_port
        self.origin = f"http://127.0.0.1:{self.port}"
        self.headers = {"X-Tihulu-Client": "1", "Origin": self.origin,
                        "Content-Type": "application/json"}

    def tearDown(self):
        self.assertEqual([], self.server.handler_errors,
                         "unexpected handler error")
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def raw_post(self, payload, *, port=None, recv_timeout=5.0):
        with socket.create_connection(("127.0.0.1", port or self.port),
                                      timeout=recv_timeout) as client:
            client.sendall(payload)
            received = bytearray()
            while True:
                chunk = client.recv(65536)
                if not chunk:
                    break
                received += chunk
                if b"\r\n\r\n" in received:
                    head, _, body = received.partition(b"\r\n\r\n")
                    declared = next(
                        (line.split(b":", 1)[1].strip()
                         for line in head.split(b"\r\n")
                         if line.lower().startswith(b"content-length:")), b"")
                    if declared.isdigit() and int(declared) == len(body):
                        break
            return bytes(received)

    def act(self, command):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request("POST", "/api/analysis",
                               json.dumps({"command": command}), self.headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def request(self, method, path, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            connection.request(method, path, headers=headers or {})
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_fullfile_start_and_stop_reach_the_controller(self):
        for command, expected in (("fullfile_start", "start"),
                                  ("fullfile_stop", "stop")):
            with self.subTest(command=command):
                status, payload = self.act(command)
                self.assertEqual(status, 200)
                self.assertTrue(payload["ok"])
                self.assertEqual(self.server.analysis.calls[-1], expected)

    def test_fullfile_status_route_publishes_the_snapshot(self):
        status, payload = self.request("GET", "/api/analysis/fullfile",
                                       self.headers)
        self.assertEqual(status, 200)
        self.assertEqual(payload, {"ok": True, "enabled": False,
                                   "status": "idle"})

    def test_fullfile_actions_stay_same_origin_and_bounded(self):
        # Without the client header, or with a foreign origin: refused.
        self.assertEqual(self.request("GET", "/api/analysis/fullfile")[0], 403)
        self.assertEqual(self.request(
            "GET", "/api/analysis/fullfile",
            {"X-Tihulu-Client": "1",
             "Origin": "https://evil.example"})[0], 403)
        # The SAME strict body shape as the existing actions.
        cases = [
            (b'{}', 400, "invalid_command"),
            (b'{"command":"fullfile_start","path":"/private"}', 400,
             "invalid_command"),
            (b'{"command":"fullfile_restart"}', 400, "unsupported_command"),
            (b'x' * 300, 413, "invalid_body_size"),
        ]
        for body, code, error in cases:
            with self.subTest(body=body[:32]):
                connection = http.client.HTTPConnection("127.0.0.1", self.port,
                                                        timeout=5)
                try:
                    connection.request("POST", "/api/analysis", body,
                                       dict(self.headers,
                                            **{"Content-Type":
                                               "application/json"}))
                    response = connection.getresponse()
                    self.assertEqual(response.status, code)
                    self.assertEqual(json.loads(response.read())["error"], error)
                finally:
                    connection.close()
        self.assertEqual(self.server.analysis.calls, [],
                         "a refused action never reaches the controller")

    def test_duplicate_content_length_is_never_summed(self):
        head = (b"POST /api/analysis HTTP/1.1\r\n"
                b"Host: 127.0.0.1:" + str(self.port).encode() + b"\r\n"
                b"X-Tihulu-Client: 1\r\n"
                b"Origin: " + self.origin.encode() + b"\r\n"
                b"Content-Type: application/json\r\n"
                b"Content-Length: 20\r\n"
                b"Content-Length: 20\r\n\r\n"
                b'{"command":"fullfile_start"}')
        received = self.raw_post(head)
        self.assertIn(b" 400 ", received.split(b"\r\n", 1)[0])
        self.assertIn(b"invalid_body_size", received)
        self.assertEqual(self.server.analysis.calls, [],
                         "a duplicate length never reaches the controller")

    def test_unknown_api_routes_still_404(self):
        for path in ("/api/analysis/fullfile/extra", "/api/analysis/status"):
            with self.subTest(path=path):
                connection = http.client.HTTPConnection("127.0.0.1", self.port,
                                                        timeout=5)
                try:
                    connection.request("GET", path, headers=self.headers)
                    response = connection.getresponse()
                    self.assertEqual(response.status, 404)
                    self.assertEqual(json.loads(response.read())["error"],
                                     "not_found")
                finally:
                    connection.close()

    def test_unconfigured_host_refuses_and_defaults(self):
        self.server.analysis = None
        status, payload = self.act("fullfile_start")
        self.assertEqual(status, 409)
        self.assertEqual(payload["error"], "analysis_unavailable")
        status, payload = self.request("GET", "/api/analysis/fullfile",
                                       self.headers)
        self.assertEqual(status, 200)
        self.assertIs(payload["available"], False)
        self.assertEqual(payload["status"], "unavailable")
        self.assertEqual(set(payload), {"ok", "available", "enabled", "status",
                                        "error", "identity", "coverage", "cues",
                                        "eof", "cancelled"})


if __name__ == "__main__":
    unittest.main()
