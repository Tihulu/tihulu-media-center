"""Real loopback HTTP tests for configured media. Generated files only.

Spawns the actual server.py as a subprocess against a generated WAV and
speaks HTTP over 127.0.0.1. When the built Rust bridge binary exists, the
server runs with it so the API surface is the real host, not a replica.
"""

import http.client
import json
import os
import queue
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
BINARY = (HERE.parent / "bridge" / "target" / "debug" /
          ("tihulu-playback-bridge.exe" if os.name == "nt" else "tihulu-playback-bridge"))
RESERVED_MEDIA_ID = "18446744073709551615"


def generate_wav(path, frames=2000):
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(8000)
        handle.writeframes(struct.pack("<%dh" % frames, *range(frames)))
    return Path(path).read_bytes()


class HostHarness:
    def __init__(self, media=None, bridge=None):
        diagnostic_entry = (
            "import faulthandler,runpy,sys;"
            "faulthandler.dump_traceback_later(3,repeat=False);"
            "sys.argv=sys.argv[1:];runpy.run_path(sys.argv[0],run_name='__main__')"
        )
        command = [sys.executable, "-c", diagnostic_entry, str(HERE / "server.py"), "--bridge",
                   str(bridge or sys.executable)]
        if media is not None:
            command += ["--media", str(media)]
        self.process = subprocess.Popen(command, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE, text=True)
        self.stderr_parts = []
        def drain_stderr():
            retained = 0
            while True:
                chunk = self.process.stderr.read(1024)
                if not chunk:
                    return
                if retained < 16384:
                    self.stderr_parts.append(chunk[:16384-retained])
                    retained += len(self.stderr_parts[-1])
        self.stderr_reader = threading.Thread(target=drain_stderr, daemon=True)
        self.stderr_reader.start()
        startup = queue.Queue(maxsize=1)
        self.reader = threading.Thread(
            target=lambda: startup.put(self.process.stdout.readline(256)), daemon=True)
        self.reader.start()
        try:
            self.url = startup.get(timeout=5).strip()
            if not self.url.startswith("http://127.0.0.1:"):
                raise AssertionError("server did not produce its loopback startup address")
        except (queue.Empty, AssertionError) as error:
            self.close()
            raise AssertionError("bounded host startup failed\n" +
                                 "".join(self.stderr_parts)) from error
        self.port = int(self.url.rsplit(":", 1)[1])

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=6)
        try:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            payload = response.read()
            return response.status, dict(response.getheaders()), payload
        finally:
            connection.close()

    def close(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=3)
        else:
            self.process.wait()
        self.reader.join(timeout=1)
        self.stderr_reader.join(timeout=1)
        for pipe in (self.process.stdout, self.process.stderr):
            if pipe:
                pipe.close()


class MediaHostTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wav = Path(self.tmp.name) / "generated.wav"
        self.data = generate_wav(self.wav)

    def host(self, media=None, bridge=None):
        harness = HostHarness(media=media, bridge=bridge)
        self.addCleanup(harness.close)
        return harness

    def test_absent_by_default(self):
        host = self.host()
        status, headers, body = host.request("GET", "/api/media",
                                             headers={"X-Tihulu-Client": "1"})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"ok": True, "available": False})
        self.assertEqual(host.request("GET", "/media/whatever")[0], 404)

    def test_descriptor_is_opaque_without_path(self):
        host = self.host(media=self.wav)
        status, _, body = host.request("GET", "/api/media",
                                      headers={"X-Tihulu-Client": "1"})
        self.assertEqual(status, 200)
        descriptor = json.loads(body)
        self.assertTrue(descriptor["available"])
        self.assertTrue(descriptor["url"].startswith("/media/"))
        self.assertEqual(descriptor["media_id"], RESERVED_MEDIA_ID)
        self.assertNotIn(str(self.wav), body.decode())
        self.assertNotIn("generated.wav", body.decode())

    def test_full_get_matches_file(self):
        host = self.host(media=self.wav)
        url = json.loads(host.request("GET", "/api/media",
                                      headers={"X-Tihulu-Client": "1"})[2])["url"]
        status, headers, body = host.request("GET", url)
        self.assertEqual(status, 200)
        self.assertEqual(body, self.data)
        self.assertEqual(headers["Content-Length"], str(len(self.data)))
        self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_single_range_and_clamp(self):
        host = self.host(media=self.wav)
        url = json.loads(host.request("GET", "/api/media",
                                      headers={"X-Tihulu-Client": "1"})[2])["url"]
        size = len(self.data)
        status, headers, body = host.request("GET", url, headers={"Range": "bytes=0-99"})
        self.assertEqual(status, 206)
        self.assertEqual(body, self.data[:100])
        self.assertEqual(headers["Content-Range"], f"bytes 0-99/{size}")
        self.assertEqual(headers["Content-Length"], "100")
        status, headers, body = host.request(
            "GET", url, headers={"Range": f"bytes={size - 10}-{size + 500}"})
        self.assertEqual(status, 206)
        self.assertEqual(body, self.data[size - 10:])
        self.assertEqual(headers["Content-Range"], f"bytes {size - 10}-{size - 1}/{size}")

    def test_suffix_ranges(self):
        host = self.host(media=self.wav)
        url = json.loads(host.request("GET", "/api/media",
                                      headers={"X-Tihulu-Client": "1"})[2])["url"]
        size = len(self.data)
        status, headers, body = host.request("GET", url, headers={"Range": "bytes=-100"})
        self.assertEqual(status, 206)
        self.assertEqual(body, self.data[size - 100:])
        self.assertEqual(headers["Content-Range"], f"bytes {size - 100}-{size - 1}/{size}")
        # A suffix at least the file size serves the whole file, one range.
        status, headers, body = host.request("GET", url, headers={"Range": "bytes=-99999"})
        self.assertEqual(status, 206)
        self.assertEqual(body, self.data)
        self.assertEqual(headers["Content-Range"], f"bytes 0-{size - 1}/{size}")

    def test_invalid_and_multirange_rejected(self):
        host = self.host(media=self.wav)
        url = json.loads(host.request("GET", "/api/media",
                                      headers={"X-Tihulu-Client": "1"})[2])["url"]
        size = len(self.data)
        for header in ("bytes=abc", "bytes=-", "items=0-10", "bytes=1-2,5-6",
                       "bytes = 0-1"):
            with self.subTest(header=header):
                status, headers, body = host.request("GET", url, headers={"Range": header})
                self.assertEqual(status, 416)
                self.assertEqual(headers["Content-Range"], f"bytes */{size}")
                self.assertFalse(json.loads(body)["ok"])
        status, _, _ = host.request("GET", url, headers={"Range": f"bytes={size}-{size + 9}"})
        self.assertEqual(status, 416)

    def test_empty_file_range_is_416(self):
        empty = Path(self.tmp.name) / "empty.wav"
        empty.write_bytes(b"")
        host = self.host(media=empty)
        url = json.loads(host.request("GET", "/api/media",
                                      headers={"X-Tihulu-Client": "1"})[2])["url"]
        status, headers, body = host.request("GET", url, headers={"Range": "bytes=0-0"})
        self.assertEqual(status, 416)
        self.assertEqual(headers["Content-Range"], "bytes */0")
        status, headers, body = host.request("GET", url)
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertEqual(headers["Content-Length"], "0")

    def test_head_media_has_no_body(self):
        host = self.host(media=self.wav)
        url = json.loads(host.request("GET", "/api/media",
                                      headers={"X-Tihulu-Client": "1"})[2])["url"]
        size = len(self.data)
        status, headers, body = host.request("HEAD", url)
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertEqual(headers["Content-Length"], str(size))
        status, headers, body = host.request("HEAD", url, headers={"Range": "bytes=5-9"})
        self.assertEqual(status, 206)
        self.assertEqual(body, b"")
        self.assertEqual(headers["Content-Range"], f"bytes 5-9/{size}")
        status, headers, body = host.request("HEAD", url, headers={"Range": "bytes=zz"})
        self.assertEqual(status, 416)
        self.assertEqual(body, b"")
        self.assertEqual(headers["Content-Range"], f"bytes */{size}")

    def test_media_authorization_matrix(self):
        host = self.host(media=self.wav)
        url = json.loads(host.request("GET", "/api/media",
                                      headers={"X-Tihulu-Client": "1"})[2])["url"]
        # A <video> request carries no custom header and must still stream.
        status, _, body = host.request("GET", url)
        self.assertEqual((status, body == self.data), (200, True))
        # Unknown or malformed tokens fail closed.
        self.assertEqual(host.request("GET", "/media/unknown-token-value")[0], 404)
        self.assertEqual(host.request("GET", "/media/")[0], 404)
        self.assertEqual(host.request("GET", url + "/etc/passwd")[0], 404)
        self.assertEqual(host.request("GET", "/media/%2e%2e/etc/passwd")[0], 404)
        # Foreign origin and cross-site fetches are rejected.
        for headers in ({"Origin": "https://evil.example"},
                        {"Sec-Fetch-Site": "cross-site"}):
            with self.subTest(headers=headers):
                self.assertEqual(host.request("GET", url, headers=headers)[0], 403)
        # Same-origin discovery still requires the custom header.
        self.assertEqual(host.request("GET", "/api/media")[0], 403)

    def test_host_pinning_for_media(self):
        host = self.host(media=self.wav)
        url = json.loads(host.request("GET", "/api/media",
                                      headers={"X-Tihulu-Client": "1"})[2])["url"]
        self.assertEqual(host.request("GET", url, headers={"Host": "evil.example"})[0], 403)

    def test_retained_descriptor_survives_path_replacement(self):
        host = self.host(media=self.wav)
        url = json.loads(host.request("GET", "/api/media",
                                      headers={"X-Tihulu-Client": "1"})[2])["url"]
        replacement = Path(self.tmp.name) / "replacement.wav"
        generate_wav(replacement, frames=64)
        try:
            os.replace(replacement, self.wav)  # new inode where the OS permits it
        except PermissionError:
            # Windows can deny replacement of a retained open descriptor.
            # That also preserves identity; still verify the served bytes.
            if os.name != "nt":
                raise
            self.assertEqual(self.wav.read_bytes(), self.data)
        status, _, body = host.request("GET", url)
        self.assertEqual(status, 200)
        # The served bytes are the fstat snapshot from the opened descriptor.
        self.assertEqual(body, self.data)

    def rejection(self, candidate):
        process = subprocess.Popen(
            [sys.executable, str(HERE / "server.py"), "--bridge", sys.executable,
             "--media", str(candidate)],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            _, stderr = process.communicate(timeout=5)
            return process.returncode, stderr
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=3)

    def test_directory_and_url_sources_rejected_without_raw_path(self):
        for candidate in (Path(self.tmp.name), Path("http://evil.example/x.wav"),
                          Path("/dev/stdin"), Path("/dev/zero")):
            with self.subTest(candidate=str(candidate)):
                code, stderr = self.rejection(candidate)
                self.assertNotEqual(code, 0)
                self.assertIn("media rejected", stderr)
                self.assertNotIn(str(candidate), stderr)

    def test_real_bridge_serves_commands(self):
        if not BINARY.is_file():
            self.skipTest("Build portable/bridge first to run against the real host")
        host = self.host(media=self.wav, bridge=BINARY)
        status, _, body = host.request(
            "POST", "/api/command", '{"command":"state","args":[]}',
            headers={"X-Tihulu-Client": "1", "Origin": host.url,
                     "Content-Type": "application/json"})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)["ok"])

    def test_bridge_open_accepts_reserved_media_id(self):
        if not BINARY.is_file():
            self.skipTest("Build portable/bridge first to run against the real host")
        host = self.host(media=self.wav, bridge=BINARY)
        body = json.dumps({"command": "open", "args": [RESERVED_MEDIA_ID]})
        status, _, payload = host.request(
            "POST", "/api/command", body,
            headers={"X-Tihulu-Client": "1", "Origin": host.url,
                     "Content-Type": "application/json"})
        self.assertEqual(status, 200)
        result = json.loads(payload)
        self.assertTrue(result["ok"])
        self.assertEqual(result["media"], RESERVED_MEDIA_ID)


if __name__ == "__main__":
    unittest.main()
