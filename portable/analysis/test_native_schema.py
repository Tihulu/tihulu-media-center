import unittest

from worker import BackendError, whisper_entry


class NativeSchemaTests(unittest.TestCase):
    def test_real_cli_display_timestamps_are_optional_metadata(self):
        entry = {
            "timestamps": {"from": "00:00:00,000", "to": "00:00:02,680"},
            "offsets": {"from": 0, "to": 2680},
            "text": "generated speech",
        }
        self.assertEqual(whisper_entry(entry), (0.0, 2.68, "generated speech"))
        entry["offsets"]["to"] = True
        with self.assertRaises(BackendError):
            whisper_entry(entry)


if __name__ == "__main__":
    unittest.main()
