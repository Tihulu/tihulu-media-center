"""Real HTTP -> owned Rust executable -> core tests, no inference or media files."""

import http.client
import json
import os
import threading
import unittest
from pathlib import Path

from server import Bridge, Handler, LoopbackHTTPServer


BINARY = (Path(__file__).resolve().parents[1] / "bridge" / "target" / "debug" /
          ("tihulu-playback-bridge.exe" if os.name == "nt" else "tihulu-playback-bridge"))


class RealRustTests(unittest.TestCase):
    def setUp(self):
        if not BINARY.is_file():
            if os.environ.get("TIHULU_REQUIRE_BRIDGE") == "1":
                self.fail("Required built Rust bridge binary is missing")
            self.skipTest("Build portable/bridge first to run actual Rust integration")
        self.bridge = Bridge([str(BINARY)])
        self.server = LoopbackHTTPServer(("127.0.0.1", 0), Handler)
        self.server.bridge = self.bridge
        self.thread = threading.Thread(
            target=lambda: self.server.serve_forever(poll_interval=0.02),
            daemon=True)
        self.thread.start()

    def tearDown(self):
        if hasattr(self, "server"):
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=2)
        if hasattr(self, "bridge"):
            self.bridge.close()

    def command(self, command, *args):
        port = self.server.server_port
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
        try:
            connection.request(
                "POST", "/api/command",
                json.dumps({"command": command, "args": list(args)}),
                {"Content-Type": "application/json", "X-Tihulu-Client": "1",
                 "Origin": f"http://127.0.0.1:{port}"},
            )
            response = connection.getresponse()
            self.assertEqual(response.status, 200)
            result = json.loads(response.read())
            self.assertTrue(result["ok"], result)
            return result
        finally:
            connection.close()

    def test_open_play_seek_pause_resume_stop(self):
        self.assertEqual(self.command("open", "7")["media"], "7")
        self.assertEqual(self.command("play")["state"], "playing")
        before = self.command("state")
        after = self.command("seek", "18000")
        self.assertGreater(int(after["epoch"]), int(before["epoch"]))
        self.assertEqual(after["playhead_ms"], "18000")
        self.assertEqual(self.command("pause")["state"], "user_paused")
        self.assertEqual(self.command("resume")["state"], "playing")
        self.assertEqual(self.command("stop")["state"], "idle")

    def test_same_source_reopen_is_fresh(self):
        first = self.command("open", "7")
        second = self.command("open", "7")
        self.assertGreater(int(second["generation"]), int(first["generation"]))
        self.assertGreater(int(second["epoch"]), int(first["epoch"]))

    def test_appearance_preserves_analysis_identity_and_user_pause(self):
        self.command("open", "1")
        self.command("play")
        self.command("pause")
        before = self.command("state")
        after = self.command("appearance")
        for key in ("generation", "revision", "epoch", "state"):
            self.assertEqual(before[key], after[key])
        self.assertFalse(after["actions"]["resume"])
        self.assertFalse(after["actions"]["cancel_analysis"])

    def test_large_id_and_normal_position_update(self):
        value = str(2**64-1)
        self.assertEqual(self.command("open", value)["media"], value)
        before = self.command("state")
        after = self.command("position", "34000")
        self.assertEqual(before["epoch"], after["epoch"])
        self.assertEqual(after["playhead_ms"], "34000")


if __name__ == "__main__":
    unittest.main()
