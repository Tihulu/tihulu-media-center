import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

import server


class PositionalReadFallbackTests(unittest.TestCase):
    def test_loopback_startup_does_not_resolve_a_hostname(self):
        with patch("socket.getfqdn", side_effect=AssertionError("DNS must not be called")):
            with server.LoopbackHTTPServer(("127.0.0.1", 0), server.Handler) as host:
                self.assertEqual(host.server_name, "127.0.0.1")
                self.assertGreater(host.server_port, 0)

    def test_non_loopback_bind_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "loopback_only"):
            server.LoopbackHTTPServer(("0.0.0.0", 0), server.Handler)

    def test_binary_positional_reads_without_pread_do_not_share_seek_state(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic.bin"
            data = b"a\r\n\x1a\x00b" * 20000
            path.write_bytes(data)
            media = server.MediaSource(path)
            try:
                with patch.object(server.os, "pread", None, create=True):
                    self.assertEqual(media.read_at(10, 20), data[10:30])
                    self.assertEqual(media.read_at(0, 6), data[:6])
                    self.assertEqual(len(media.read_at(0, len(data))), server.MEDIA_CHUNK_SIZE)
                    chunks = []
                    self.assertEqual(media.stream(3, 70000, chunks.append), 70000)
                    self.assertEqual(b"".join(chunks), data[3:70003])
            finally:
                media.close()
            self.assertEqual(media.read_at(0, 1), b"")


if __name__ == "__main__":
    unittest.main()
