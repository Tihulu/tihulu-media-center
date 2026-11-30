#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Portable Next analysis session: bounded supervisor, bridge client, thin CLI.

Library and CLI only — no models, no inference, no playback, no GUI, no
network. Real Faster-Whisper inference remains HOLD/unverified: nothing in
this package starts a model on its own.
"""
from .supervisor import (
    BRIDGE_ARITY,
    BridgeClient,
    SessionError,
    Supervisor,
    WorkerResult,
    build_worker_command,
    valid_identity,
    validate_media_file,
)

__all__ = [
    "BRIDGE_ARITY",
    "BridgeClient",
    "SessionError",
    "Supervisor",
    "WorkerResult",
    "build_worker_command",
    "valid_identity",
    "validate_media_file",
]