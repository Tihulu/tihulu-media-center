"""Verbose isolated unittest runner with bounded-time hang diagnostics."""

import faulthandler
from pathlib import Path
import sys
import unittest


def main():
    root = Path(sys.argv[1]).resolve()
    portable = Path(__file__).resolve().parent
    if root.parent != portable or not root.is_dir():
        raise SystemExit("Expected a direct portable test directory")
    # Diagnostic only: neither a timeout increase nor a test skip.
    faulthandler.dump_traceback_later(45, repeat=False)
    try:
        suite = unittest.defaultTestLoader.discover(str(root), pattern="test_*.py")
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        return 0 if result.wasSuccessful() else 1
    finally:
        faulthandler.cancel_dump_traceback_later()


if __name__ == "__main__":
    sys.exit(main())
