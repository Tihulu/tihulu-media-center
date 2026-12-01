"""Verbose isolated unittest runner with bounded PER-TEST hang diagnostics.

The diagnostic is a 45-second traceback dump for a test that actually hangs.
It is armed per test, not per suite: a suite whose tests are individually fast
never accumulates a suite-wide timer, while a hung test still gets exactly the
same 45-second diagnosis. No timeout is raised, no test is skipped and no
deadline is increased — the bound is unchanged.
"""

import faulthandler
from pathlib import Path
import sys
import unittest

DIAGNOSTIC_S = 45.0


class BoundedDiagnosticResult(unittest.TextTestResult):
    """Arms one bounded diagnostic per test and always cancels it.

    `unittest` calls `startTest`/`stopTest` as a matched pair per test,
    including for a failing test, a subTest failure and a KeyboardInterrupt, so
    exactly one timer exists at a time and the previous one is always cancelled
    first. Subtests use `addSubTest`, not `startTest`, so they never re-arm.
    """

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._armed = False

    def startTest(self, test) -> None:
        try:
            super().startTest(test)
        except BaseException:
            # Never leave an armed timer behind if the hook itself fails.
            self._cancel()
            raise
        # Arm only AFTER the base hook succeeded, and never on top of an
        # existing (never-overlapping) timer.
        self._cancel()
        self._armed = True
        faulthandler.dump_traceback_later(DIAGNOSTIC_S, repeat=False)

    def stopTest(self, test) -> None:
        try:
            super().stopTest(test)
        finally:
            self._cancel()

    def _cancel(self) -> None:
        if self._armed:
            self._armed = False
            faulthandler.cancel_dump_traceback_later()


def main():
    root = Path(sys.argv[1]).resolve()
    portable = Path(__file__).resolve().parent
    if root.parent != portable or not root.is_dir():
        raise SystemExit("Expected a direct portable test directory")
    suite = unittest.defaultTestLoader.discover(str(root), pattern="test_*.py")
    runner = unittest.TextTestRunner(verbosity=2,
                                     resultclass=BoundedDiagnosticResult)
    result = runner.run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
