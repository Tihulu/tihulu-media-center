import io
import unittest
from unittest.mock import Mock, patch

import worker


class DecoderStartupTests(unittest.TestCase):
    def test_thread_start_failure_reaps_child_without_joining_unstarted_thread(self):
        child = Mock()
        child.stdout = io.BytesIO()
        child.stderr = io.BytesIO()
        child.poll.return_value = 0
        with patch.object(worker.subprocess, "Popen", return_value=child), \
                patch.object(worker.threading.Thread, "start",
                             side_effect=RuntimeError("synthetic thread startup failure")):
            with self.assertRaises(worker.DecoderError) as error:
                worker.FfmpegDecoder("synthetic.wav", "synthetic-decoder").decode(0, 2000)
        self.assertEqual(error.exception.code, "decoder_failed")
        child.wait.assert_called()
        self.assertTrue(child.stdout.closed)
        self.assertTrue(child.stderr.closed)


if __name__ == "__main__":
    unittest.main()
