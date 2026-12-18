#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Thin CLI driver: one explicit analysis window through the real worker.

This is a driver, not a daemon: it validates explicit CLI arguments, drives
one Rust bridge and one real `portable/analysis/worker.py` process for a
single window, prints one JSON summary and exits. It never stubs a backend,
never scans for media or models, never reads settings/HOME, never plays
media and never touches a GUI. Real inference remains unverified.
"""
from __future__ import annotations

import sys

try:  # package import (python -m portable.session.cli)
    from .supervisor import build_parser, main
except ImportError:  # direct script execution (python portable/session/cli.py)
    from supervisor import build_parser, main  # type: ignore

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())