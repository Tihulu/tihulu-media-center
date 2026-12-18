import importlib.util
import io
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("portable_checks", Path(__file__).with_name("check.py"))
checks = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checks)

runner_spec = importlib.util.spec_from_file_location(
    "portable_run_tests", Path(__file__).with_name("run_tests.py"))
run_tests = importlib.util.module_from_spec(runner_spec)
runner_spec.loader.exec_module(run_tests)


class _FakeFaulthandler:
    """Records arming/cancelling on a FAKE clock: no real 45 s is ever slept."""

    def __init__(self) -> None:
        self.now = 0.0
        self.events = []                      # ("arm", deadline) / ("cancel",)

    def dump_traceback_later(self, seconds, repeat=True):
        self.events.append(("arm", self.now + float(seconds), bool(repeat)))

    def cancel_dump_traceback_later(self):
        self.events.append(("cancel", self.now))


class _FakeStream:
    """A minimal unittest result stream: writeln + flush, nothing else."""

    def __init__(self) -> None:
        self.lines: list[str] = []

    def writeln(self, text=None) -> None:
        self.lines.append(text or "")

    def write(self, text) -> None:
        self.lines.append(text)

    def flush(self) -> None:
        pass


class CheckRunnerTests(unittest.TestCase):
    def test_feature_registry_integrity_is_not_replacement_readiness(self):
        stages = dict(checks.checks())
        self.assertEqual(stages["feature-preservation-contract-tests"][-1],
                         "portable/preservation")
        self.assertEqual(stages["feature-preservation-registry-integrity"][-1],
                         "--check")
        with patch.object(checks.subprocess, "run",
                          return_value=subprocess.CompletedProcess([], 0, "", "")):
            report = checks.run()
        self.assertTrue(report["passed"])
        self.assertFalse(report["feature_preservation_readiness_evaluated"])
        self.assertFalse(report["application_runtime_acceptance"])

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


class BoundedDiagnosticTests(unittest.TestCase):
    """The runner's PER-TEST 45 s diagnostic, on a fake clock."""

    @staticmethod
    @contextmanager
    def instrumented(fake):
        """Patches the real faulthandler for the duration of a test body."""
        with patch.object(run_tests.faulthandler, "dump_traceback_later",
                          fake.dump_traceback_later), \
                patch.object(run_tests.faulthandler,
                             "cancel_dump_traceback_later",
                             fake.cancel_dump_traceback_later):
            yield

    def result(self, fake):
        with self.instrumented(fake):
            return run_tests.BoundedDiagnosticResult(_FakeStream(), False, 2)

    def test_start_test_arms_exactly_one_bounded_timer(self):
        fake = _FakeFaulthandler()
        test = unittest.FunctionTestCase(lambda: None)
        with self.instrumented(fake):
            result = run_tests.BoundedDiagnosticResult(_FakeStream(), False, 2)
            result.startTest(test)
            self.assertEqual(fake.events, [("arm", 45.0, False)])
            result.stopTest(test)
            self.assertEqual(fake.events[-1], ("cancel", fake.now))
        self.assertFalse(result._armed)

    def test_a_failing_test_still_cancels_its_timer(self):
        fake = _FakeFaulthandler()
        test = unittest.FunctionTestCase(lambda: None)
        with self.instrumented(fake):
            result = run_tests.BoundedDiagnosticResult(_FakeStream(), False, 2)
            result.startTest(test)
            result.addFailure(test, (AssertionError, AssertionError("x"), None))
            result.stopTest(test)
            self.assertEqual(fake.events[-1], ("cancel", fake.now))
            self.assertFalse(result._armed)

    def test_keyboard_interrupt_cancels_its_timer(self):
        """unittest's matched start/stop pair must survive an interrupt."""
        fake = _FakeFaulthandler()
        case = unittest.FunctionTestCase(lambda: None)
        with self.instrumented(fake):
            result = run_tests.BoundedDiagnosticResult(_FakeStream(), False, 2)
            try:
                result.startTest(case)
                raise KeyboardInterrupt
            except KeyboardInterrupt:
                pass
            finally:
                result.stopTest(case)
            self.assertEqual(fake.events[-1], ("cancel", fake.now))
            self.assertFalse(result._armed)

    def test_long_aggregate_never_accumulates_a_suite_timer(self):
        """100 fake seconds of aggregate work: no test ever waits for 45 s."""
        fake = _FakeFaulthandler()
        with self.instrumented(fake):
            result = run_tests.BoundedDiagnosticResult(_FakeStream(), False, 2)
            for _index in range(100):
                test = unittest.FunctionTestCase(lambda: None)
                started = fake.now
                result.startTest(test)
                fake.now += 1.0                   # one second of real work
                self.assertEqual(fake.events[-1], ("arm", started + 45.0, False),
                                 "each timer is 45 s from its own test start")
                result.stopTest(test)
            arms = [e for e in fake.events if e[0] == "arm"]
            cancels = [e for e in fake.events if e[0] == "cancel"]
            self.assertEqual(len(arms), 100, "one timer per test, never per suite")
            self.assertEqual(len(cancels), 100)
            # Every arm is cancelled BEFORE the next one is armed: no overlap.
            for index, event in enumerate(fake.events):
                if event[0] == "arm" and index:
                    self.assertEqual(fake.events[index - 1][0], "cancel")

    def test_subtests_never_re_arm(self):
        fake = _FakeFaulthandler()
        case = unittest.FunctionTestCase(lambda: None)
        with self.instrumented(fake):
            result = run_tests.BoundedDiagnosticResult(_FakeStream(), False, 2)
            result.startTest(case)
            result.addSubTest(case, case,
                              (AssertionError, AssertionError("x"), None))
            result.stopTest(case)
            self.assertEqual(len([e for e in fake.events if e[0] == "arm"]), 1)

    def test_invalid_root_is_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(run_tests.sys, "argv",
                              ["run_tests.py", str(Path(tmp) / "nowhere")]):
                with self.assertRaises(SystemExit):
                    run_tests.main()

    def test_runner_reports_resource_warnings_not_silenced(self):
        """The shipped runner still fails on a leaked stream (needs -W)."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "portable"
            package = root / "host"
            package.mkdir(parents=True)
            shutil.copyfile(Path(__file__).with_name("run_tests.py"),
                            root / "run_tests.py")
            (package / "test_synthetic.py").write_text(
                "import unittest\nimport warnings\n\n\n"
                "class Synthetic(unittest.TestCase):\n"
                "    def test_leak(self):\n"
                "        warnings.warn('ResourceWarning: synthetic leaked "
                "process', ResourceWarning)\n")
            probe = subprocess.run(
                [sys.executable, "-W", "error::ResourceWarning", "-B",
                 str(root / "run_tests.py"), str(package)],
                capture_output=True, text=True, timeout=60, cwd=str(root))
            self.assertNotEqual(probe.returncode, 0, probe.stderr)
            self.assertIn("ResourceWarning", probe.stderr + probe.stdout)


if __name__ == "__main__":
    unittest.main()
