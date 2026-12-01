import http.client
import json
import sys
import threading
import unittest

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


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.server = LoopbackHTTPServer(("127.0.0.1", 0), Handler)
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


if __name__ == "__main__":
    unittest.main()
