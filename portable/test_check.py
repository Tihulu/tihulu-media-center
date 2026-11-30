import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("portable_checks", Path(__file__).with_name("check.py"))
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)


class CheckRunnerTests(unittest.TestCase):
    def test_resource_warning_fails_even_when_unittest_exits_zero(self):
        with patch.object(checks.subprocess, "run", return_value=subprocess.CompletedProcess(
                [], 0, "", "ResourceWarning: synthetic leaked process\n")):
            report = checks.run()
            self.assertFalse(report["passed"])
            self.assertEqual(report["stages"][0]["error"], "resource_warning")

    def test_all_added_ui_suites_are_included(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "portable/ui").mkdir(parents=True)
            for name in ("state.test.js", "bridge-cleanup.test.js", "future.test.js"):
                (root / "portable/ui" / name).touch()
            with patch.object(checks, "ROOT", root):
                command = dict(checks.checks())["ui-tests"]
            self.assertEqual(len(command), 5)
            self.assertTrue(any("future.test.js" in item for item in command))

    def test_each_runtime_module_checked_separately(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "portable/ui").mkdir(parents=True)
            for name in ("state.js", "app.js", "analysis-client.js", "state.test.js"):
                (root / "portable/ui" / name).touch()
            with patch.object(checks, "ROOT", root):
                syntax = [args for name, args in checks.checks() if name.startswith("syntax-")]
            self.assertEqual(len(syntax), 3)
            self.assertTrue(all(len(args) == 3 for args in syntax))
            self.assertTrue(any("analysis-client.js" in args[-1] for args in syntax))

    def test_success_requires_actual_bridge(self):
        with patch.object(checks.subprocess, "run",
                          return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            self.assertTrue(checks.run()["passed"])
            for call in run.call_args_list:
                self.assertEqual(call.kwargs["env"]["TIHULU_REQUIRE_BRIDGE"], "1")

    def test_failure_stops_remaining_stages(self):
        with patch.object(checks.subprocess, "run",
                          return_value=subprocess.CompletedProcess([], 1, "failure\n", "")) as run:
            self.assertFalse(checks.run()["passed"])
            self.assertEqual(run.call_count, 1)

    def test_timeout_preserves_only_bounded_diagnostic_tail(self):
        with patch.object(checks.subprocess, "run",
                          side_effect=subprocess.TimeoutExpired(
                              "tool", 120, stderr=b"synthetic stalled test\n" * 60)):
            result = checks.run()
            self.assertFalse(result["passed"])
            self.assertEqual(result["stages"][0]["error"], "stage_timed_out")
            self.assertEqual(len(result["stages"][0]["diagnostic_tail"]), 40)


if __name__ == "__main__":
    unittest.main()
