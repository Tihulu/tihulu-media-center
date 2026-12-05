#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``asr.queue.integrity`` candidate surface.

Synthetic input ONLY: no RF hardware, tuner, socket, Qt, HOME, network, model,
installation or owner data is read, started or required. MPEG-TS datagrams are
built byte by byte in-process and Whisper segments are plain local objects.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of each preserved
   contract (packet classification, continuity accounting, the conservative
   ASR acceptance gate and the bounded queue intake), asserted directly.
2. **Parity tests** — the SAME synthetic streams and segments are fed to the
   SHIPPED candidate (``portable/analysis/queue_integrity.py``) and to the
   FROZEN baseline blobs (``7821769…``, read read-only through a bounded
   ``git cat-file`` and imported from a test-owned temp file), and every
   observable output must match exactly: kept bytes, every statistics
   counter, every snapshot key, the accepted segment objects themselves and
   every rejection reason.
3. **Honesty tests** — nothing is repaired, clamped, rewritten or invented:
   accepted text is the caller's own object, and a damaged clip is discarded
   whole instead of being fed on as intact dialogue.

The frozen blobs are the parity reference, never a runtime dependency of the
candidate: the candidate module imports the standard library only.
"""
from __future__ import annotations

import importlib.util
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_queue_integrity.py, so the worktree root
# is exactly one directory above this one. It is VERIFIED against git below:
# the frozen blobs must come from THIS worktree's object store, never from a
# parent repository a wrong path could silently resolve to.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import queue_integrity as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_BLOBS = {
    "ts_capture_integrity":
        "source/installed-package/kaffeine_next/ts_capture_integrity.py",
    "transport_health":
        "source/installed-package/kaffeine_next/transport_health.py",
    "asr_quality": "source/installed-package/tv_center/asr_quality.py",
}
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024
TS = candidate.TS_PACKET_BYTES


def _git_toplevel(cwd: Path):
    """The verified git toplevel of `cwd`, or None when git cannot answer."""
    try:
        probe = subprocess.run(["git", "rev-parse", "--show-toplevel"],
                               cwd=str(cwd), stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or not probe.stdout:
        return None
    try:
        return Path(probe.stdout.decode("utf-8", "replace").strip())
    except ValueError:
        return None


GIT_ROOT = _git_toplevel(HERE)
ROOT_VERIFIED = GIT_ROOT is not None and GIT_ROOT == WORKTREE


def _frozen_source(path: str):
    """Bounded, read-only frozen-blob read (blob only, never a tree)."""
    try:
        probe = subprocess.run(
            ["git", "cat-file", "blob", f"{FROZEN_REF}:{path}"],
            cwd=str(WORKTREE), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or probe.stdout is None:
        return None
    if len(probe.stdout) > BLOB_MAX_BYTES:
        return None
    return probe.stdout


def _load_frozen(name: str, blob: bytes):
    """Import one frozen single-file module from a test-owned temp file."""
    with tempfile.TemporaryDirectory(prefix="tihulu-frozen-") as temp:
        path = Path(temp) / f"{name}.py"
        path.write_bytes(blob)
        spec = importlib.util.spec_from_file_location(f"_frozen_{name}", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


def _load_frozen_baseline():
    """Load the frozen blobs from the VERIFIED worktree only."""
    if not ROOT_VERIFIED:
        return None
    try:
        modules = {name: _load_frozen(name, _frozen_source(path))
                   for name, path in FROZEN_BLOBS.items()}
    except (OSError, ValueError, ImportError, SyntaxError):
        return None
    if any(module is None for module in modules.values()):
        return None
    return modules


FROZEN = _load_frozen_baseline()
FROZEN_READY = FROZEN is not None


def ts_packet(pid, cc, *, content=0xAA, tei=False, afc=0x10,
              discontinuity=False, adaptation_length=None):
    """Build one synthetic 188-byte TS packet.

    ``afc`` is the adaptation-field-control value shifted into place by the
    caller: ``0x10`` payload only, ``0x20`` adaptation only, ``0x30`` both.
    ``adaptation_length`` is the adaptation_field_length byte (None means an
    absent field); ``discontinuity`` sets that field's discontinuity flag.
    The result is always exactly 188 bytes unless the caller deliberately
    truncates it afterwards.
    """
    header = bytes((0x47,
                    (0x80 if tei else 0x00) | ((pid >> 8) & 0x1F),
                    pid & 0xFF,
                    (afc & 0x30) | (cc & 15)))
    body = bytearray()
    if afc & 0x20:
        length = 0 if adaptation_length is None else adaptation_length
        field = bytearray((length,))
        if length >= 1:
            field.append(0x80 if discontinuity else 0x00)
        field.extend(bytes(max(0, length - (len(field) - 1))))
        body.extend(field)
    if afc & 0x10:
        body.extend(bytes((content,)) * (TS - 4 - len(body)))
    else:
        body.extend(bytes(TS - 4 - len(body)))
    assert len(header) + len(body) == TS
    return bytes(header) + bytes(body)


def payload_packet(pid, cc, content=0xAA):
    return ts_packet(pid, cc, content=content)


def adaptation_packet(pid, cc, *, discontinuity=False, adaptation_length=1,
                      afc=0x30, content=0xAA):
    return ts_packet(pid, cc, content=content, afc=afc,
                     discontinuity=discontinuity,
                     adaptation_length=adaptation_length)


def null_packet(cc):
    return ts_packet(0x1FFF, cc)


def fuzz_datagram(rng):
    """One synthetic datagram from a deterministic pseudo-random mix.

    The mix deliberately covers every classification branch of both transport
    contracts: clean payload, transport-error, adaptation-only, both, null
    PID, reserved adaptation-field control, broken sync, truncated/padded
    datagrams, raw noise, and a bytearray that is not even a `bytes` object.
    """
    kind = rng.randrange(12)
    pid = rng.choice((0x110, 0x111, 0x200, 0x1FFF, 0x30, 0x0, 0x1FFE))
    cc = rng.randrange(16)
    if kind == 0:
        return payload_packet(pid, cc, content=rng.randrange(256))
    if kind == 1:
        return ts_packet(pid, cc, content=rng.randrange(256), tei=True)
    if kind == 2:
        if rng.random() < 0.25:
            # A lying adaptation_field_length: a well-formed packet whose
            # length byte claims more than the packet can hold.
            packet = bytearray(adaptation_packet(
                pid, cc, discontinuity=rng.random() < 0.5,
                adaptation_length=1, content=rng.randrange(256)))
            packet[4] = rng.choice((183, 184, 255))
            return bytes(packet)
        return adaptation_packet(pid, cc,
                                 discontinuity=rng.random() < 0.5,
                                 adaptation_length=rng.choice(
                                     (0, 1, 2, 100, 182)),
                                 content=rng.randrange(256))
    if kind == 3:
        if rng.random() < 0.25:
            packet = bytearray(adaptation_packet(
                pid, cc, afc=0x20, adaptation_length=183,
                discontinuity=rng.random() < 0.5))
            packet[4] = rng.choice((184, 255))
            return bytes(packet)
        return adaptation_packet(pid, cc, afc=0x20,
                                 adaptation_length=rng.choice((0, 1, 183)),
                                 discontinuity=rng.random() < 0.5)
    if kind == 4:
        return null_packet(cc)
    if kind == 5:
        packet = bytearray(payload_packet(pid, cc))
        # Any high nibble whose low two bits read as adaptation-field
        # control 0 (reserved): the contracts must reject it.
        packet[3] = (packet[3] & 0x0F) | rng.choice((0x00, 0x40, 0x80, 0xC0))
        return bytes(packet)
    if kind == 6:
        packet = bytearray(payload_packet(pid, cc))
        packet[0] = rng.choice((0x00, 0x46, 0x48, 0xFF))
        return bytes(packet)
    if kind == 7:
        return payload_packet(pid, cc, content=0xAA)[:rng.choice(
            (0, 1, 100, 187))]
    if kind == 8:
        return payload_packet(pid, cc, content=0xAA) + b"\x47"
    if kind == 9:
        return rng.randbytes(188)
    if kind == 10:
        return bytes(rng.randbytes(188)) if rng.random() < 0.5 \
            else bytearray(payload_packet(pid, cc))
    return payload_packet(pid, cc, content=rng.randrange(256))


def segment(text, *, start=0.0, end=2.5, no_speech_prob=0.05,
            avg_logprob=-0.2, compression_ratio=1.2):
    return SimpleNamespace(
        text=text, start=start, end=end, no_speech_prob=no_speech_prob,
        avg_logprob=avg_logprob, compression_ratio=compression_ratio,
        words=())


class CaptionPacketGuardContractTests(unittest.TestCase):
    """The frozen packet-filter contract, asserted on synthetic datagrams."""

    def test_clean_payload_stream_passes_unchanged(self):
        guard = candidate.CaptionPacketGuard()
        data = b"".join(payload_packet(0x110, index & 15) for index in range(8))
        clean, stats = guard.filter(data)
        self.assertEqual(clean, data)
        self.assertEqual(stats["kept_packets"], 8)
        self.assertEqual((stats["invalid"], stats["duplicates"],
                          stats["gaps"], stats["critical_gaps"]), (0, 0, 0, 0))

    def test_exact_repeated_packet_is_dropped_as_duplicate(self):
        guard = candidate.CaptionPacketGuard()
        packet = payload_packet(0x110, 4, 0x32)
        clean, stats = guard.filter(packet + packet, audio_pid=0x110)
        self.assertEqual(clean, packet)
        self.assertEqual(stats["duplicates"], 1)
        self.assertEqual(stats["gaps"], 0)

    def test_same_counter_with_different_bytes_is_a_gap_not_a_duplicate(self):
        guard = candidate.CaptionPacketGuard()
        first = payload_packet(0x110, 4, 0x32)
        second = payload_packet(0x110, 4, 0x33)
        clean, stats = guard.filter(first + second, audio_pid=0x110)
        self.assertEqual(clean, first + second)
        self.assertEqual(stats["duplicates"], 0)
        self.assertEqual(stats["gaps"], 1)

    def test_critical_pid_gaps_are_counted_separately(self):
        guard = candidate.CaptionPacketGuard()
        audio = payload_packet(0x110, 0) + payload_packet(0x110, 2)
        other = payload_packet(0x200, 0) + payload_packet(0x200, 2)
        _, audio_stats = guard.filter(audio, audio_pid=0x110)
        _, other_stats = guard.filter(other, audio_pid=0x110)
        self.assertEqual((audio_stats["gaps"], audio_stats["critical_gaps"]),
                         (1, 1))
        self.assertEqual((other_stats["gaps"], other_stats["critical_gaps"]),
                         (1, 0))

    def test_teletext_pid_is_critical_too(self):
        guard = candidate.CaptionPacketGuard()
        data = payload_packet(0x30, 1) + payload_packet(0x30, 5)
        _, stats = guard.filter(data, teletext_pid=0x30)
        self.assertEqual(stats["critical_gaps"], 1)

    def test_transport_error_packet_is_never_passed_on(self):
        guard = candidate.CaptionPacketGuard()
        damaged = bytearray(payload_packet(0x110, 7))
        damaged[1] |= 0x80
        clean, stats = guard.filter(bytes(damaged), audio_pid=0x110)
        self.assertEqual(clean, b"")
        self.assertEqual(stats["invalid"], 1)

    def test_wrong_sync_byte_is_rejected(self):
        guard = candidate.CaptionPacketGuard()
        broken = bytearray(payload_packet(0x110, 7))
        broken[0] = 0x00
        clean, stats = guard.filter(bytes(broken))
        self.assertEqual(clean, b"")
        self.assertEqual(stats["invalid"], 1)

    def test_reserved_adaptation_field_control_is_rejected(self):
        guard = candidate.CaptionPacketGuard()
        packet = bytearray(payload_packet(0x110, 7))
        packet[3] = (packet[3] & 0x0F)  # afc == 0
        clean, stats = guard.filter(bytes(packet))
        self.assertEqual(clean, b"")
        self.assertEqual(stats["invalid"], 1)

    def test_oversized_adaptation_field_is_rejected(self):
        guard = candidate.CaptionPacketGuard()
        for afc in (0x20, 0x30):
            # A real damaged packet lies about its adaptation_field_length:
            # build a well-formed one, then overwrite that byte.
            packet = bytearray(adaptation_packet(0x110, 3, afc=afc,
                                                 adaptation_length=1))
            packet[4] = 184
            clean, stats = guard.filter(bytes(packet))
            self.assertEqual(clean, b"")
            self.assertEqual(stats["invalid"], 1)

    def test_discontinuity_indicator_resets_the_counter_expectation(self):
        guard = candidate.CaptionPacketGuard()
        data = (payload_packet(0x110, 2)
                + adaptation_packet(0x110, 9, discontinuity=True)
                + payload_packet(0x110, 10))
        clean, stats = guard.filter(data, audio_pid=0x110)
        self.assertEqual(clean, data)
        self.assertEqual(stats["gaps"], 0)
        self.assertEqual(stats["critical_gaps"], 0)
        self.assertEqual(stats["kept_packets"], 3)

    def test_null_pid_packets_are_kept_but_not_tracked(self):
        guard = candidate.CaptionPacketGuard()
        data = null_packet(1) + null_packet(8) + payload_packet(0x110, 3)
        clean, stats = guard.filter(data)
        self.assertEqual(clean, data)
        self.assertEqual((stats["kept_packets"], stats["gaps"]), (3, 0))

    def test_misaligned_datagram_is_refused_whole(self):
        guard = candidate.CaptionPacketGuard()
        clean, stats = guard.filter(payload_packet(0x110, 0) + b"\x47")
        self.assertEqual(clean, b"")
        self.assertEqual(stats["invalid"], 1)

    def test_empty_and_non_bytes_are_refused_whole(self):
        guard = candidate.CaptionPacketGuard()
        for value in (b"", bytearray(payload_packet(0x110, 0)),
                      memoryview(payload_packet(0x110, 0)), None, 0):
            clean, stats = guard.filter(value)
            self.assertEqual(clean, b"")
            self.assertEqual(stats["invalid"], 1)

    def test_reset_forgets_per_pid_state(self):
        guard = candidate.CaptionPacketGuard()
        guard.filter(payload_packet(0x110, 4), audio_pid=0x110)
        guard.reset()
        _, stats = guard.filter(payload_packet(0x110, 9), audio_pid=0x110)
        self.assertEqual(stats["gaps"], 0)
        self.assertEqual(stats["critical_gaps"], 0)

    def test_counter_wraparound_is_not_a_gap(self):
        guard = candidate.CaptionPacketGuard()
        data = b"".join(payload_packet(0x110, index & 15)
                        for index in range(40))
        _, stats = guard.filter(data)
        self.assertEqual((stats["gaps"], stats["invalid"]), (0, 0))

    def test_boolean_pid_is_never_a_critical_pid(self):
        guard = candidate.CaptionPacketGuard()
        data = payload_packet(0x110, 0) + payload_packet(0x110, 4)
        _, stats = guard.filter(data, audio_pid=True, teletext_pid=False)
        self.assertEqual(stats["gaps"], 1)
        self.assertEqual(stats["critical_gaps"], 0)

    def test_out_of_range_pid_is_not_critical(self):
        guard = candidate.CaptionPacketGuard()
        data = payload_packet(0x110, 0) + payload_packet(0x110, 4)
        _, stats = guard.filter(data, audio_pid=8191, teletext_pid=0)
        self.assertEqual(stats["critical_gaps"], 0)


class TransportContinuityMeterContractTests(unittest.TestCase):
    """The frozen read-only continuity-measurement contract."""

    def test_clean_stream_with_counter_wrap_has_no_gaps(self):
        meter = candidate.TransportContinuityMeter()
        meter.inspect(b"".join(payload_packet(200, index & 15)
                               for index in range(40)))
        snapshot = meter.snapshot()
        self.assertEqual(snapshot["ts_packets"], 40)
        self.assertEqual(snapshot["continuity_gaps"], 0)

    def test_gap_duplicate_and_adaptation_only_are_distinguished(self):
        meter = candidate.TransportContinuityMeter()
        meter.inspect(b"".join(payload_packet(350, cc) for cc in (0, 1, 3)))
        self.assertEqual(meter.snapshot()["continuity_gaps"], 1)
        meter.inspect(payload_packet(350, 3))
        self.assertEqual(meter.snapshot()["duplicate_packets"], 1)
        meter.inspect(adaptation_packet(350, 3, afc=0x20,
                                        adaptation_length=183)
                      + payload_packet(350, 4))
        self.assertEqual(meter.snapshot()["continuity_gaps"], 1)

    def test_explicit_discontinuity_resets_the_expectation(self):
        meter = candidate.TransportContinuityMeter()
        meter.inspect(payload_packet(200, 2)
                      + adaptation_packet(200, 9, discontinuity=True)
                      + payload_packet(200, 10))
        snapshot = meter.snapshot()
        self.assertEqual(snapshot["continuity_gaps"], 0)
        self.assertEqual(snapshot["explicit_discontinuities"], 1)

    def test_null_pid_is_counted_but_not_tracked(self):
        meter = candidate.TransportContinuityMeter()
        meter.inspect(null_packet(1) + null_packet(8) + payload_packet(100, 5))
        snapshot = meter.snapshot()
        self.assertEqual(snapshot["ts_packets"], 3)
        self.assertEqual(snapshot["continuity_gaps"], 0)

    def test_reset_clears_expectations_and_keeps_counters(self):
        meter = candidate.TransportContinuityMeter()
        meter.inspect(payload_packet(100, 5))
        meter.reset()
        meter.inspect(payload_packet(100, 12))
        snapshot = meter.snapshot()
        self.assertEqual(snapshot["continuity_gaps"], 0)
        self.assertEqual(snapshot["ts_packets"], 2)

    def test_invalid_packets_are_not_fabricated_gaps(self):
        meter = candidate.TransportContinuityMeter()
        meter.inspect(b"\0" * TS)
        meter.inspect(b"\x47" * 9)
        self.assertEqual(meter.snapshot()["invalid_packets"], 2)

    def test_tei_and_reserved_afc_are_invalid_and_counted(self):
        meter = candidate.TransportContinuityMeter()
        tei = bytearray(payload_packet(300, 1))
        tei[1] |= 0x80
        reserved = bytearray(payload_packet(300, 1))
        reserved[3] &= 0x0F
        meter.inspect(bytes(tei) + bytes(reserved))
        snapshot = meter.snapshot()
        self.assertEqual(snapshot["ts_packets"], 2)
        self.assertEqual(snapshot["invalid_packets"], 2)

    def test_misalformed_input_is_one_invalid_reading(self):
        meter = candidate.TransportContinuityMeter()
        meter.inspect(b"\x47")
        # An empty (but well-typed) reading measures nothing at all — like
        # the frozen meter, it is neither a packet nor an invalid one.
        meter.inspect(b"")
        meter.inspect(bytearray(payload_packet(300, 1)))
        self.assertEqual(meter.snapshot()["invalid_packets"], 2)
        self.assertEqual(meter.snapshot()["ts_packets"], 0)

    def test_snapshot_note_never_claims_an_rf_fault(self):
        snapshot = candidate.TransportContinuityMeter().snapshot()
        self.assertIn("not necessarily RF", snapshot["note"])
        self.assertEqual(set(snapshot), {"ts_packets", "continuity_gaps",
                                         "duplicate_packets",
                                         "explicit_discontinuities",
                                         "invalid_packets", "note"})


class AcceptedWhisperSegmentsContractTests(unittest.TestCase):
    """The frozen conservative post-decode acceptance gate."""

    def test_credible_dialogue_and_short_interjection_remain(self):
        clips = [segment("Wir treffen uns am Bahnhof."),
                 segment("Ja", end=0.8, avg_logprob=-0.12)]
        chosen, reason = candidate.accepted_whisper_segments(
            clips, source_language="de")
        self.assertEqual(chosen, clips)
        self.assertIsNone(reason)

    def test_jingle_year_and_no_speech_are_not_subtitles(self):
        jingles = [segment("BR 2018", end=0.7, no_speech_prob=0.32,
                           avg_logprob=-0.48),
                   segment("Thanks for watching", no_speech_prob=0.88)]
        chosen, reason = candidate.accepted_whisper_segments(
            jingles, source_language="de")
        self.assertEqual(chosen, [])
        # The first suppression reason of the batch is the diagnostic.
        self.assertEqual(reason, "unverified_short_phrase")

    def test_repetitive_and_low_confidence_are_rejected(self):
        for kwargs in ({"compression_ratio": 3.3},
                       {"avg_logprob": -1.20},
                       {"no_speech_prob": 0.90}):
            chosen, reason = candidate.accepted_whisper_segments(
                [segment("glaubwürdiger Satz", **kwargs)],
                source_language="de")
            self.assertEqual(chosen, [])
            self.assertIsNotNone(reason)

    def test_mixed_audio_keeps_only_supported_speech(self):
        good = segment("Wir sprechen auf Deutsch", start=2.0, end=4.2)
        unreliable = segment("BR 2018", end=0.7, avg_logprob=-0.5)
        chosen, reason = candidate.accepted_whisper_segments(
            [unreliable, good], source_language="de")
        self.assertEqual(chosen, [good])
        self.assertIsNone(reason)

    def test_uncertain_auto_language_abstains_instead_of_guessing(self):
        chosen, reason = candidate.accepted_whisper_segments(
            [segment("Unknown speech")], source_language="auto",
            detected_probability=0.28)
        self.assertEqual(chosen, [])
        self.assertEqual(reason, "uncertain_auto_detect_language")
        known, known_reason = candidate.accepted_whisper_segments(
            [segment("Guten Tag")], source_language="de",
            detected_probability=0.28)
        self.assertEqual(len(known), 1)
        self.assertIsNone(known_reason)

    def test_confident_auto_language_decodes(self):
        chosen, reason = candidate.accepted_whisper_segments(
            [segment("Guten Tag")], source_language="auto",
            detected_probability=0.91)
        self.assertEqual(len(chosen), 1)
        self.assertIsNone(reason)

    def test_music_mode_uses_the_accompaniment_silence_limit(self):
        sung = segment("La la la la la", no_speech_prob=0.80,
                       avg_logprob=-0.30)
        chosen, reason = candidate.accepted_whisper_segments(
            [sung], source_language="de", music_mode=True)
        self.assertEqual(chosen, [sung])
        self.assertIsNone(reason)
        spoken = segment("La la la la la", no_speech_prob=0.80,
                         avg_logprob=-0.30)
        rejected, spoken_reason = candidate.accepted_whisper_segments(
            [spoken], source_language="de")
        self.assertEqual(rejected, [])
        self.assertEqual(spoken_reason, "probable_silence_or_background_audio")

    def test_speech_priority_keeps_a_sustained_mixed_audio_phrase(self):
        phrase = segment("Wir sprechen heute über das Wetter", start=1.0,
                         end=3.4, no_speech_prob=0.72, avg_logprob=-0.30,
                         compression_ratio=2.0)
        chosen, reason = candidate.accepted_whisper_segments(
            [phrase], source_language="de", speech_priority=True)
        self.assertEqual(chosen, [phrase])
        self.assertIsNone(reason)

    def test_empty_and_whitespace_segments_vanish_without_a_reason(self):
        chosen, reason = candidate.accepted_whisper_segments(
            [segment("   "), segment("\t\n")], source_language="de")
        self.assertEqual(chosen, [])
        self.assertEqual(reason, "no_speech_detected")

    def test_only_the_spelled_test_page_prefix_is_stripped(self):
        cleaned, removed = candidate.strip_test_page_artifact(
            "T E S T S E I T E Guten Abend", broadcaster=True)
        self.assertTrue(removed)
        self.assertEqual(cleaned, "Guten Abend")

    def test_ordinary_testseite_word_is_never_stripped(self):
        text = "Das ist die Testseite des Senders"
        cleaned, removed = candidate.strip_test_page_artifact(text)
        self.assertFalse(removed)
        self.assertEqual(cleaned, text)


class CaptionQueueIntegrityContractTests(unittest.TestCase):
    """The bounded offline intake mirroring the frozen reader loop."""

    def build(self, count, *, pid=0x110, audio_pid=0x110, start_cc=0):
        queue = candidate.CaptionQueueIntegrity()
        datagrams = []
        for index in range(count):
            data = b"".join(payload_packet(pid, (start_cc + offset) & 15)
                            for offset in range(4))
            datagrams.append(data)
            queue.offer(data, audio_pid=audio_pid)
        return queue, datagrams

    def test_misaligned_datagram_never_enters_the_queue(self):
        queue = candidate.CaptionQueueIntegrity()
        refused = queue.offer(payload_packet(0x110, 0) + b"\x47")
        self.assertIsNone(refused)
        self.assertEqual(queue.refused_datagrams, 1)
        self.assertEqual(queue.pending_packets(), 0)
        self.assertEqual(queue.meter.snapshot()["invalid_packets"], 0)

    def test_well_formed_datagram_is_metered_then_filtered(self):
        queue = candidate.CaptionQueueIntegrity()
        data = b"".join(payload_packet(0x110, cc) for cc in (0, 1, 2))
        measured = queue.offer(data, audio_pid=0x110)
        self.assertEqual(measured["kept_packets"], 3)
        snapshot = queue.meter.snapshot()
        self.assertEqual(snapshot["ts_packets"], 3)
        self.assertEqual(snapshot["continuity_gaps"], 0)
        self.assertEqual(queue.pending_packets(), 3)

    def test_empty_filter_output_keeps_quality_but_no_bytes(self):
        queue = candidate.CaptionQueueIntegrity()
        broken = bytearray(payload_packet(0x110, 1))
        broken[0] = 0x00
        measured = queue.offer(bytes(broken), audio_pid=0x110)
        self.assertEqual(measured["invalid"], 1)
        self.assertEqual(queue.pending_packets(), 0)
        self.assertEqual(queue.meter.snapshot()["invalid_packets"], 1)

    def test_clip_is_refused_below_the_frozen_minimum(self):
        queue = candidate.CaptionQueueIntegrity()
        for index in range(candidate.MIN_CLIP_PACKETS - 1):
            queue.offer(payload_packet(0x110, index & 15))
        self.assertIsNone(queue.take_clip())
        self.assertEqual(queue.pending_packets(),
                         candidate.MIN_CLIP_PACKETS - 1)

    def test_healthy_clip_carries_bytes_quality_and_transport(self):
        queue = candidate.CaptionQueueIntegrity()
        stream = [payload_packet(0x110, index & 15) for index
                  in range(candidate.MIN_CLIP_PACKETS)]
        for packet in stream:
            queue.offer(packet, audio_pid=0x110)
        clip = queue.take_clip()
        self.assertIsNotNone(clip)
        self.assertFalse(clip["damaged"])
        self.assertEqual(clip["clip"], b"".join(stream))
        self.assertEqual(clip["quality"], {"invalid": 0, "duplicates": 0,
                                           "gaps": 0, "critical_gaps": 0})
        self.assertEqual(clip["transport"]["ts_packets"],
                         candidate.MIN_CLIP_PACKETS)
        self.assertEqual(queue.pending_packets(), 0)

    def test_severely_damaged_clip_is_discarded_whole(self):
        queue = candidate.CaptionQueueIntegrity()
        for index in range(candidate.MIN_CLIP_PACKETS // 4):
            data = b"".join(payload_packet(0x110, (4 * index + offset) & 15)
                            for offset in (0, 4, 8, 12))  # one gap per packet
            queue.offer(data, audio_pid=0x110)
        clip = queue.take_clip()
        self.assertTrue(clip["damaged"])
        self.assertGreaterEqual(clip["quality"]["critical_gaps"],
                                candidate.DAMAGED_CRITICAL_GAPS)
        # Nothing is handed on: the damaged bytes are dropped, not repaired,
        # not trimmed and not partially queued.
        self.assertNotIn("clip", clip)
        self.assertEqual(queue.pending_packets(), 0)

    def test_invalid_packet_flood_also_discards_the_clip(self):
        queue = candidate.CaptionQueueIntegrity()
        broken = bytearray(payload_packet(0x110, 1))
        broken[0] = 0x00
        for _ in range(candidate.DAMAGED_INVALID_PACKETS):
            queue.offer(bytes(broken), audio_pid=0x110)
        for index in range(candidate.MIN_CLIP_PACKETS):
            queue.offer(payload_packet(0x110, index & 15))
        clip = queue.take_clip()
        self.assertTrue(clip["damaged"])
        self.assertEqual(clip["quality"]["invalid"],
                         candidate.DAMAGED_INVALID_PACKETS)
        self.assertNotIn("clip", clip)

    def test_quality_accumulates_across_datagrams_of_one_clip(self):
        queue = candidate.CaptionQueueIntegrity()
        queue.offer(payload_packet(0x110, 0) + payload_packet(0x110, 2),
                    audio_pid=0x110)
        self.assertEqual(queue.pending_packets(), 2)
        queue.offer(payload_packet(0x110, 0) + payload_packet(0x110, 2),
                    audio_pid=0x110)
        self.assertEqual(queue.pending_packets(), 4)

    def test_duplicate_is_still_recognized_across_a_clip_boundary(self):
        queue = candidate.CaptionQueueIntegrity()
        stream = [payload_packet(0x110, index & 15, 0x5A + index % 7)
                  for index in range(candidate.MIN_CLIP_PACKETS)]
        for packet in stream:
            queue.offer(packet, audio_pid=0x110)
        first = queue.take_clip()
        self.assertIsNotNone(first)
        self.assertFalse(first["damaged"])
        self.assertEqual(first["quality"]["duplicates"], 0)
        # The guard keeps per-PID state across the cut (frozen behaviour):
        # an exact repeat is still a duplicate and the sequence continues
        # without a fabricated gap.
        repeated = queue.offer(stream[-1], audio_pid=0x110)
        self.assertEqual(repeated["duplicates"], 1)
        self.assertEqual(repeated["gaps"], 0)
        continued = queue.offer(
            payload_packet(0x110, candidate.MIN_CLIP_PACKETS & 15,
                           0x5A + candidate.MIN_CLIP_PACKETS % 7),
            audio_pid=0x110)
        self.assertEqual(continued["gaps"], 0)

    def test_options_change_clears_queue_and_guard_state(self):
        queue = candidate.CaptionQueueIntegrity()
        queue.offer(payload_packet(0x110, 4), audio_pid=0x110)
        queue.options_changed()
        self.assertEqual(queue.pending_packets(), 0)
        measured = queue.offer(payload_packet(0x110, 9), audio_pid=0x110)
        self.assertEqual(measured["gaps"], 0)

    def test_service_change_clears_queue_guard_and_meter_state(self):
        queue = candidate.CaptionQueueIntegrity()
        queue.offer(payload_packet(0x110, 4), audio_pid=0x110)
        queue.reset()
        self.assertEqual(queue.pending_packets(), 0)
        measured = queue.offer(payload_packet(0x110, 9), audio_pid=0x110)
        self.assertEqual(measured["gaps"], 0)
        # The meter keeps its counters across a service reset and simply
        # forgets the per-PID expectation: two packets were measured.
        self.assertEqual(queue.meter.snapshot()["ts_packets"], 2)

    def test_frozen_constants_are_not_tunables_in_disguise(self):
        self.assertEqual(candidate.TS_PACKET_BYTES, 188)
        self.assertEqual(candidate.MIN_CLIP_PACKETS, 300)
        self.assertEqual(candidate.MAX_TS_BYTES, 24 * 1024 * 1024)
        self.assertEqual(candidate.DAMAGED_CRITICAL_GAPS, 3)
        self.assertEqual(candidate.DAMAGED_INVALID_PACKETS, 12)
        self.assertEqual(candidate.SEGMENT_QUALITY_KEYS,
                         ("invalid", "duplicates", "gaps", "critical_gaps"))

    def test_randomized_intake_stays_bounded_and_consistent(self):
        """A randomized intake run stays bounded and internally consistent."""
        rng = random.Random(20261204 + 2)
        for case in range(25):
            queue = candidate.CaptionQueueIntegrity()
            pids = {}
            if rng.random() < 0.5:
                pids["audio_pid"] = rng.choice((0x110, 0x111))
            accepted = 0
            with self.subTest(case=case):
                # Keep offering synthetic datagrams (bounded) until the frozen
                # minimum clip size is reached; damaged and refused inputs
                # simply never contribute bytes.
                for _ in range(candidate.MIN_CLIP_PACKETS * 8):
                    if queue.pending_packets() >= candidate.MIN_CLIP_PACKETS:
                        break
                    if queue.offer(fuzz_datagram(rng), **pids) is not None:
                        accepted += 1
                self.assertGreaterEqual(queue.pending_packets(),
                                        candidate.MIN_CLIP_PACKETS)
                clip = queue.take_clip()
                self.assertIsNotNone(clip)
                if clip["damaged"]:
                    self.assertNotIn("clip", clip)
                    continue
                # A healthy clip holds exactly what was kept: 188-aligned,
                # never more packets than the datagrams that were accepted,
                # and the pending buffer is consumed by the cut.
                self.assertEqual(len(clip["clip"]) % TS, 0)
                self.assertGreaterEqual(len(clip["clip"]),
                                        TS * candidate.MIN_CLIP_PACKETS)
                self.assertLessEqual(len(clip["clip"]) // TS, accepted)
                self.assertEqual(queue.pending_packets(), 0)


@unittest.skipUnless(FROZEN_READY, "frozen baseline blob unavailable")
class FrozenBaselineParityTests(unittest.TestCase):
    """The candidate must behave EXACTLY like the frozen baseline.

    The same synthetic datagrams and segments run through the shipped
    candidate and through the frozen blobs imported from ``7821769…``; every
    observable output is compared. This is the mechanical form of
    "inspect baseline and preserve behaviour".
    """

    SEED = 20261204

    def setUp(self):
        if GIT_ROOT is None:
            raise unittest.SkipTest("git toplevel unavailable")
        if not ROOT_VERIFIED:
            self.fail(f"frozen blobs must come from {WORKTREE}, "
                      f"git reports toplevel {GIT_ROOT}")
        self.frozen_guard = FROZEN["ts_capture_integrity"].CaptionPacketGuard()
        self.candidate_guard = candidate.CaptionPacketGuard()
        self.frozen_meter = FROZEN["transport_health"].TransportContinuityMeter()
        self.candidate_meter = candidate.TransportContinuityMeter()

    def assertGuardParity(self, data, **pids):
        expected_clean, expected_stats = self.frozen_guard.filter(data, **pids)
        actual_clean, actual_stats = self.candidate_guard.filter(data, **pids)
        self.assertEqual(actual_clean, expected_clean)
        self.assertEqual(actual_stats, expected_stats)

    def test_the_baseline_regression_matrix_is_reproduced(self):
        frozen = FROZEN["ts_capture_integrity"]
        first = payload_packet(0x110, 0, 0x32)
        second = payload_packet(0x110, 2, 0x33)
        self.assertGuardParity(first + first + second, audio_pid=0x110)
        damaged = bytearray(payload_packet(0x110, 3))
        damaged[1] |= 0x80
        self.assertGuardParity(bytes(damaged), audio_pid=0x110)
        self.candidate_guard.reset()
        self.frozen_guard.reset()
        self.assertGuardParity(payload_packet(0x110, 4), audio_pid=0x110)

    def test_meter_contract_parity_on_the_frozen_examples(self):
        frozen = FROZEN["transport_health"]
        expected = frozen.TransportContinuityMeter()
        expected.inspect(b"".join(payload_packet(200, index & 15)
                                  for index in range(40)))
        for index in range(40):
            self.candidate_meter.inspect(payload_packet(200, index & 15))
        self.assertEqual(self.candidate_meter.snapshot(), expected.snapshot())
        for data in (b"".join(payload_packet(350, cc) for cc in (0, 1, 3)),
                     payload_packet(350, 3),
                     adaptation_packet(350, 3, afc=0x20,
                                       adaptation_length=183)
                     + payload_packet(350, 4),
                     payload_packet(200, 2)
                     + adaptation_packet(200, 9, discontinuity=True)
                     + payload_packet(200, 10),
                     null_packet(1) + null_packet(8) + payload_packet(100, 5),
                     b"\0" * TS, b"\x47" * 9, b"\x47"):
            expected.inspect(data)
            self.candidate_meter.inspect(data)
        self.assertEqual(self.candidate_meter.snapshot(), expected.snapshot())

    def test_asr_gate_parity_on_the_frozen_examples(self):
        frozen = FROZEN["asr_quality"].accepted_whisper_segments
        cases = [
            ({"source_language": "de"}, [
                segment("Wir treffen uns am Bahnhof."),
                segment("Ja", end=0.8, avg_logprob=-0.12)]),
            ({"source_language": "de"}, [
                segment("BR 2018", end=0.7, no_speech_prob=0.32,
                        avg_logprob=-0.48),
                segment("Thanks for watching", no_speech_prob=0.88)]),
            ({"source_language": "auto", "detected_probability": 0.28},
             [segment("Unknown speech")]),
            ({"source_language": "de", "music_mode": True},
             [segment("La la la la la", no_speech_prob=0.80)]),
            ({"source_language": "de", "speech_priority": True},
             [segment("Wir sprechen heute über das Wetter", start=1.0,
                      end=3.4, no_speech_prob=0.72, avg_logprob=-0.30,
                      compression_ratio=2.0)]),
            ({"source_language": "de"}, [segment("")]),
            ({"source_language": "de"}, [segment("BR 2018", end=0.7,
                                                 no_speech_prob=0.32,
                                                 avg_logprob=-0.48)]),
        ]
        for kwargs, segments in cases:
            with self.subTest(**kwargs):
                expected_accepted, expected_reason = frozen(segments, **kwargs)
                actual_accepted, actual_reason = \
                    candidate.accepted_whisper_segments(segments, **kwargs)
                self.assertEqual(len(actual_accepted),
                                 len(expected_accepted))
                for actual, expected in zip(actual_accepted, expected_accepted):
                    self.assertIs(actual, expected)
                self.assertEqual(actual_reason, expected_reason)

    def test_test_page_artifact_parity(self):
        frozen = FROZEN["asr_quality"].strip_test_page_artifact
        texts = ["T E S T S E I T E Guten Abend", "Testseite",
                 "Das ist die Testseite des Senders", "t-e-s-t-s-e-i-t-e",
                 "", "   ", "testseite", "T E S T S E I T E", 5, None]
        for text in texts:
            for broadcaster in (False, True):
                with self.subTest(text=text, broadcaster=broadcaster):
                    self.assertEqual(
                        candidate.strip_test_page_artifact(
                            text, broadcaster=broadcaster),
                        frozen(text, broadcaster=broadcaster))

    def test_randomized_guard_and_meter_parity(self):
        rng = random.Random(self.SEED)
        for case in range(200):
            data = b"".join(fuzz_datagram(rng) for _ in range(6))
            pids = {}
            if rng.random() < 0.5:
                pids["audio_pid"] = rng.choice((0x110, 0x111, 0x200, 0x30))
            if rng.random() < 0.3:
                pids["teletext_pid"] = rng.choice((0x30, 0x0, 0x200))
            with self.subTest(case=case):
                self.assertGuardParity(data, **pids)
                self.frozen_meter.inspect(data)
                self.candidate_meter.inspect(data)
                self.assertEqual(self.candidate_meter.snapshot(),
                                 self.frozen_meter.snapshot())

    def fuzz_segment(self, rng):
        words = ["Guten Morgen", "BR 2018", "Ja", "Wir treffen uns",
                 "La la la", "T E S T S E I T E", " Testseite ", "2024",
                 "Neuigkeiten für alle", "", "   ", "x" * 120]
        text = rng.choice(words)
        start = rng.choice((0.0, 0.3, 1.0, 2.5, -1.0))
        end = rng.choice((0.8, 1.1, 2.5, 4.2, 0.2))
        metrics = {
            "no_speech_prob": rng.choice((0.05, 0.2, 0.43, 0.65, 0.87,
                                          0.9, None, "0.5", True)),
            "avg_logprob": rng.choice((-0.2, -0.38, -1.2, -0.5, None,
                                       "-0.3", 0.0)),
            "compression_ratio": rng.choice((1.2, 2.5, 2.9, 3.3, None,
                                             "2.0", False)),
        }
        return segment(text, start=start, end=end, **metrics)

    def test_randomized_asr_gate_parity(self):
        frozen = FROZEN["asr_quality"].accepted_whisper_segments
        rng = random.Random(self.SEED + 1)
        for case in range(200):
            segments = [self.fuzz_segment(rng) for _ in range(5)]
            kwargs = {"source_language": rng.choice(("de", "auto", "tr"))}
            if rng.random() < 0.6:
                kwargs["detected_probability"] = rng.choice(
                    (0.28, 0.5, 0.91, None, "0.4"))
            if rng.random() < 0.4:
                kwargs["music_mode"] = rng.random() < 0.5
            if rng.random() < 0.4:
                kwargs["speech_priority"] = rng.random() < 0.5
            with self.subTest(case=case):
                expected_accepted, expected_reason = frozen(segments, **kwargs)
                actual_accepted, actual_reason = \
                    candidate.accepted_whisper_segments(segments, **kwargs)
                self.assertEqual(len(actual_accepted),
                                 len(expected_accepted))
                for actual, expected in zip(actual_accepted, expected_accepted):
                    self.assertIs(actual, expected)
                self.assertEqual(actual_reason, expected_reason)


class HonestyTests(unittest.TestCase):
    """Nothing is repaired, clamped, rewritten or invented."""

    def test_accepted_text_is_the_callers_own_object(self):
        original = segment("Guten Abend zusammen")
        accepted, reason = candidate.accepted_whisper_segments(
            [original], source_language="de")
        self.assertIs(accepted[0], original)
        self.assertIsNone(reason)

    def test_a_damaged_clip_drops_bytes_instead_of_repairing_them(self):
        queue = candidate.CaptionQueueIntegrity()
        for index in range(candidate.MIN_CLIP_PACKETS // 4):
            queue.offer(b"".join(payload_packet(0x110,
                                                (4 * index + offset) & 15)
                                 for offset in (0, 4, 8, 12)),
                        audio_pid=0x110)
        clip = queue.take_clip()
        self.assertTrue(clip["damaged"])
        self.assertNotIn("clip", clip)
        self.assertGreaterEqual(clip["quality"]["critical_gaps"],
                                candidate.DAMAGED_CRITICAL_GAPS)

    def test_the_module_imports_only_the_standard_library(self):
        import ast
        tree = ast.parse(
            (HERE / "queue_integrity.py").read_text(encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0]
                                for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertLessEqual(imported, {"__future__", "re"})


if __name__ == "__main__":
    unittest.main()