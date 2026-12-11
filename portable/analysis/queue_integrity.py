#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline ASR caption-queue integrity contracts (candidate for
``asr.queue.integrity``: captured-clip integrity, TS continuity, no invented
words).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's live-TV ASR queue intake. It reproduces the observable behaviour of
the three frozen anchors, byte for byte and decision for decision, on
SYNTHETIC input only:

* ``kaffeine_next/ts_capture_integrity.py`` (``7821769…``, line 11)
  ``CaptionPacketGuard`` — the sidecar-copy packet filter: damaged headers,
  transport-error packets and duplicated payload packets never reach the ASR
  decoder, and PES continuity gaps are counted, never repaired;
* ``kaffeine_next/transport_health.py`` (``7821769…``, line 11)
  ``TransportContinuityMeter`` — the read-only end-to-end continuity meter:
  a transport gap is a MEASUREMENT, never claimed to be an RF fault and never
  confused with ASR latency;
* ``tv_center/asr_quality.py`` (``7821769…``, line 19)
  ``accepted_whisper_segments`` (and its test-page artifact stripper from the
  same anchor file) — the conservative post-decode gate: probable silence,
  background audio, low-confidence decoding and repetition hallucinations are
  suppressed instead of being shown as captions, and no word is ever invented.

``CaptionQueueIntegrity`` composes the two transport contracts into the
bounded intake loop of the frozen reader: meter the received datagram, filter
the copy, accumulate per-clip quality and discard a SEVERELY DAMAGED clip
whole (the frozen ``critical_gaps >= 3`` / ``invalid >= 12`` gate) instead of
feeding damaged audio to the decoder as if it were intact dialogue.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** The three contracts are exact
  ports of the frozen anchors: identical packet classification, identical
  statistics, identical segment acceptance and identical rejection reasons.
  The offline suite proves this by running the frozen blobs and this module
  on the SAME synthetic input and comparing outputs.
* **Synthetic input only.** No RF hardware, tuner, socket, Qt, HOME, network,
  model, installation or owner data is read, started or required. Datagrams
  and ASR segments are plain caller-supplied bytes / objects.
* **Nothing is repaired, clamped or invented.** A dropped packet stays
  dropped (a counted gap), a duplicate stays a duplicate, and a rejected
  segment keeps its rejection reason as the only diagnostic.
* **Bounded.** The clip buffer is capped at the frozen ``MAX_TS_BYTES``; the
  minimum clip size, the damage thresholds and every counter are frozen
  constants, not tunables.
* **Standard library only**, no imports outside it, and no import of the
  protected snapshot at runtime: the frozen blobs are a TEST reference, never
  a runtime dependency.

This is an offline contract surface. It is NOT the live DVB pipeline, NOT a
transport-parity claim and NOT an ASR accuracy claim: real DVB TS
discontinuities, real Whisper behaviour and real broadcast audio remain
separate owner-authorized acceptance gates.
"""
from __future__ import annotations

import re

TS_PACKET_BYTES = 188
# Frozen intake constants (kaffeine_next/captions_overlay.py, 7821769…).
MIN_CLIP_PACKETS = 300                      # a clip is cut at >= 188*300 bytes
MAX_TS_BYTES = 24 * 1024 * 1024             # clip buffer cap
DAMAGED_CRITICAL_GAPS = 3                   # discard a damaged clip at >= 3
DAMAGED_INVALID_PACKETS = 12                # discard a damaged clip at >= 12
# The per-clip quality counters accumulated across one clip (frozen key set).
SEGMENT_QUALITY_KEYS = ("invalid", "duplicates", "gaps", "critical_gaps")


def _fresh_quality():
    return {key: 0 for key in SEGMENT_QUALITY_KEYS}


class CaptionPacketGuard:
    """Exact offline port of the frozen ``CaptionPacketGuard``.

    Filters the *copy* of a captured MPEG-TS datagram that is sent to the ASR
    decoder: it never changes any live stream, tuner or broadcaster packet.
    Rejects damaged sync bytes, transport-error-indicator packets, reserved
    adaptation-field-control values and oversized adaptation fields; drops
    exact repeated payload packets; counts continuity gaps (and the subset on
    caller-declared critical PIDs, e.g. the caption audio PID); and forgets
    per-PID continuity state on an explicit discontinuity indicator.
    """

    def __init__(self):
        self.cc = {}
        self.last_payload = {}

    def reset(self):
        self.cc.clear()
        self.last_payload.clear()

    def filter(self, datagram: bytes, *, audio_pid=None, teletext_pid=None):
        stats = {"invalid": 0, "duplicates": 0, "gaps": 0,
                 "critical_gaps": 0, "kept_packets": 0}
        if (not isinstance(datagram, bytes) or
                not datagram or len(datagram) % TS_PACKET_BYTES):
            stats["invalid"] += 1
            return b"", stats
        # `type(pid) is int` is deliberate: a bool is never a critical PID.
        critical = {pid for pid in (audio_pid, teletext_pid)
                    if type(pid) is int and 1 <= pid <= 8190}
        output = bytearray()
        for start in range(0, len(datagram), TS_PACKET_BYTES):
            packet = datagram[start:start + TS_PACKET_BYTES]
            if packet[0] != 0x47 or packet[1] & 0x80:
                stats["invalid"] += 1
                continue
            pid = ((packet[1] & 0x1f) << 8) | packet[2]
            afc = (packet[3] >> 4) & 3
            if afc == 0:
                stats["invalid"] += 1
                continue
            if afc in (2, 3):
                length = packet[4]
                if length > 183 or (afc == 3 and length > 182):
                    stats["invalid"] += 1
                    continue
                if length >= 1 and packet[5] & 0x80:
                    self.cc.pop(pid, None)
                    self.last_payload.pop(pid, None)
            if afc in (1, 3) and pid != 0x1fff:
                value = packet[3] & 15
                prev = self.cc.get(pid)
                if prev is not None:
                    if value == prev and self.last_payload.get(pid) == packet:
                        stats["duplicates"] += 1
                        continue  # exact repeated TS packet, no new audio
                    if value != (prev + 1) & 15:
                        stats["gaps"] += 1
                        if pid in critical:
                            stats["critical_gaps"] += 1
                self.cc[pid] = value
                self.last_payload[pid] = packet
            output.extend(packet)
            stats["kept_packets"] += 1
        return bytes(output), stats


class TransportContinuityMeter:
    """Exact offline port of the frozen ``TransportContinuityMeter``.

    Read-only end-to-end continuity measurement of a received MPEG-TS byte
    stream (which may lose data from RF reception OR nonblocking sidecar
    sends). A counted gap is a MEASUREMENT of loss between the antenna and
    the subtitle consumer; it is not claimed to be an RF fault and must not
    be confused with ASR latency. Adaptation-only packets may repeat the same
    continuity counter without loss, and an explicit discontinuity indicator
    resets the per-PID expectation instead of fabricating a gap.
    """

    def __init__(self):
        self.last_payload_cc = {}
        self.packets = 0
        self.continuity_gaps = 0
        self.duplicated_payload_packets = 0
        self.discontinuity_signals = 0
        self.invalid_packets = 0

    def reset(self):
        # The frozen reset clears per-PID expectations only; the counters
        # keep whatever was measured before it.
        self.last_payload_cc.clear()

    def inspect(self, data: bytes):
        if not isinstance(data, bytes) or len(data) % TS_PACKET_BYTES:
            self.invalid_packets += 1
            return
        for offset in range(0, len(data), TS_PACKET_BYTES):
            packet = data[offset:offset + TS_PACKET_BYTES]
            if packet[0] != 0x47:
                self.invalid_packets += 1
                continue
            self.packets += 1
            if packet[1] & 0x80:  # transport_error_indicator
                self.invalid_packets += 1
                continue
            pid = ((packet[1] & 0x1f) << 8) | packet[2]
            if pid == 0x1fff:
                continue
            afc = (packet[3] >> 4) & 3
            if afc == 0:
                self.invalid_packets += 1
                continue
            has_adaptation = afc in (2, 3)
            has_payload = afc in (1, 3)
            cc = packet[3] & 15
            if has_adaptation:
                length = packet[4]
                if length > 183:
                    self.invalid_packets += 1
                    continue
                if length >= 1 and (packet[5] & 0x80):
                    self.last_payload_cc.pop(pid, None)
                    self.discontinuity_signals += 1
            if not has_payload:
                # Adaptation-only packets can repeat the same CC without loss.
                continue
            previous = self.last_payload_cc.get(pid)
            if previous is not None:
                expected = (previous + 1) & 15
                if cc == previous:
                    self.duplicated_payload_packets += 1
                elif cc != expected:
                    self.continuity_gaps += 1
            self.last_payload_cc[pid] = cc

    def snapshot(self):
        return {
            "ts_packets": self.packets,
            "continuity_gaps": self.continuity_gaps,
            "duplicate_packets": self.duplicated_payload_packets,
            "explicit_discontinuities": self.discontinuity_signals,
            "invalid_packets": self.invalid_packets,
            "note": "Gaps indicate TS loss between antenna and subtitle "
                    "consumer, not necessarily RF.",
        }


def _number(field, value, default):
    try:
        return float(value if value is not None else default)
    except (ValueError, TypeError, OverflowError):
        return default


def accepted_whisper_segments(
        segments, *, source_language="auto", detected_probability=None,
        music_mode=False, speech_priority=False,
):
    """Return (accepted segments, suppression reason or None).

    Exact offline port of the frozen conservative post-decode gate. Whisper
    confidence is heuristic, not a certainty of transcription: short captions
    are rejected only with additional measurable concerns, and everything
    suppressed keeps its first rejection reason as the diagnostic. No text is
    rewritten, repaired or invented here.
    """
    if source_language == "auto" and detected_probability is not None:
        confidence = _number("lang", detected_probability, 0.0)
        if confidence < 0.50:
            return [], "uncertain_auto_detect_language"

    accepted = []
    reasons = []
    for segment in segments:
        text = str(getattr(segment, "text", "") or "").strip()
        if not text:
            continue
        tokens = text.split()
        no_speech = _number("no_speech", getattr(segment, "no_speech_prob", 0.), 0.)
        logprob = _number("logprob", getattr(segment, "avg_logprob", 0.), 0.)
        compression = _number("compression", getattr(segment, "compression_ratio", 0.), 0.)
        start = _number("start", getattr(segment, "start", 0.), 0.)
        end = _number("end", getattr(segment, "end", start), start)
        duration = max(0., end - start)
        reason = None
        # Accompaniment increases the measured no-speech probability even
        # when a real human is talking. Do not open the floodgates for
        # music-only clips: require sustained, confidently decoded words
        # before exempting a mixed-audio phrase from the normal VAD gate.
        confident_mixed_dialogue = (
            speech_priority and not music_mode and
            len(tokens) >= 4 and duration >= 1.2 and
            no_speech < 0.78 and logprob >= -0.38 and
            compression <= 2.5)
        silence_limit = (0.87 if music_mode else 0.65)
        if (no_speech >= silence_limit and not confident_mixed_dialogue) or (
                not music_mode and no_speech >= 0.43
                and logprob < -0.35):
            reason = "probable_silence_or_background_audio"
        elif logprob < -1.0:
            reason = "low_ASR_confidence"
        elif compression > 2.8:
            reason = "repetitive_ASR_hallucination"
        elif (not music_mode and len(tokens) <= 3 and duration < 1.1
              and (no_speech > 0.18 or logprob < -0.40)
              and not (speech_priority and duration >= 0.65
                       and no_speech < 0.48 and logprob >= -0.18)):
            reason = "unverified_short_phrase"
        elif (not music_mode and len(tokens) <= 3
              and sum(c.isdigit() for c in text) >= 2
              and (no_speech > 0.12 or logprob < -0.35
                   or duration < 1.3)):
            # Broadcast logos, clipped years and jingles are common
            # hallucination patterns. An explicit long, confident spoken
            # year may still pass.
            reason = "unverified_short_numeric_phrase"
        if reason:
            reasons.append(reason)
        else:
            accepted.append(segment)
    return accepted, (None if accepted else
                      reasons[0] if reasons else "no_speech_detected")


# Some DVB test pages/jingles and Whisper loop errors emit the title
# T E S T S E I T E letter by letter before genuine German dialogue.
# Remove ONLY that distinctive spelled-out prefix, not the spoken word
# "Testseite" in an ordinary sentence. No generic upper-case filters.
_SPELLED_TESTSEITE = re.compile(
    r"^\s*T[\s.\-]+E[\s.\-]+S[\s.\-]+T[\s.\-]+"
    r"S[\s.\-]+E[\s.\-]+I[\s.\-]+T[\s.\-]+E"
    r"(?=\s|[,.!?;:\u2013\u2014]|$)[\s,.:;!\?\-\u2013\u2014]*",
    re.IGNORECASE)
_TEST_PAGE_ONLY = re.compile(
    r"^\s*(?:testseite|t[\s.\-]+e[\s.\-]+s[\s.\-]+t"
    r"[\s.\-]+s[\s.\-]+e[\s.\-]+i[\s.\-]+t[\s.\-]+e)"
    r"\s*[:.\-]?\s*$", re.IGNORECASE)


def strip_test_page_artifact(text, *, broadcaster=False):
    """Return (clean text, removed).

    Exact offline port of the frozen artifact stripper from the same anchor
    file: an isolated broadcaster test-page title is not subtitle speech, and
    only the unnatural nine-letter spelled prefix is suppressed — an ordinary
    "Testseite" word inside a genuine spoken sentence is never stripped.
    """
    if not isinstance(text, str) or not text:
        return text, False
    if broadcaster and _TEST_PAGE_ONLY.fullmatch(text):
        return "", True
    cleaned, removed = _SPELLED_TESTSEITE.subn("", text, count=1)
    return (cleaned.strip(), True) if removed else (text, False)


class CaptionQueueIntegrity:
    """Bounded offline mirror of the frozen live-caption queue intake.

    One instance accumulates ONE pending clip, exactly like the frozen
    reader's ``chunks`` buffer:

    * ``offer(datagram)`` feeds one received datagram. A datagram that is not
      a non-empty multiple of 188 bytes is REFUSED whole (the frozen reader
      rejects partial packets instead of inserting invalid bytes into the
      clip) and counted in ``refused_datagrams``; it is never metered,
      filtered or queued. A well-formed datagram is metered first
      (read-only), then filtered into the clip copy, and its quality
      counters accumulate into the pending clip. Clean bytes append to the
      buffer; a buffer that would exceed ``MAX_TS_BYTES`` is dropped whole
      with the guard state reset (an overflow event, never a silent trim).
    * ``take_clip()`` cuts one clip, or returns ``None`` while the buffer is
      below the frozen ``MIN_CLIP_PACKETS`` minimum. A clip whose accumulated
      quality reached the frozen damage thresholds is DISCARDED whole and
      reported with ``damaged: True`` — damaged audio is never fed to the
      decoder as though it were intact broadcast dialogue, and nothing is
      repaired. A healthy clip carries its bytes, its per-clip quality and a
      fresh transport snapshot. The packet guard intentionally keeps its
      per-PID state across a normal cut, like the frozen reader: a repeated
      packet is still recognized across a clip boundary.
    * ``reset()`` / ``options_changed()`` reproduce the frozen resets: a
      service change clears the queue, the guard state and the meter's
      per-PID expectations; an options revision change clears the queue and
      the guard state only.
    """

    def __init__(self):
        self.guard = CaptionPacketGuard()
        self.meter = TransportContinuityMeter()
        self._chunks = bytearray()
        self._quality = _fresh_quality()
        self.refused_datagrams = 0
        self.overflow_events = 0

    def reset(self):
        """A service change: clear queue, guard and meter expectations."""
        self.guard.reset()
        self.meter.reset()
        self._chunks.clear()
        self._quality = _fresh_quality()

    def options_changed(self):
        """An options revision change: clear queue and guard state only."""
        self.guard.reset()
        self._chunks.clear()
        self._quality = _fresh_quality()

    def offer(self, datagram: bytes, *, audio_pid=None, teletext_pid=None):
        if (not isinstance(datagram, bytes) or not datagram
                or len(datagram) % TS_PACKET_BYTES):
            self.refused_datagrams += 1
            return None
        self.meter.inspect(datagram)
        clean, measured = self.guard.filter(
            datagram, audio_pid=audio_pid, teletext_pid=teletext_pid)
        for key in SEGMENT_QUALITY_KEYS:
            self._quality[key] += measured[key]
        if not clean:
            return measured
        if len(self._chunks) + len(clean) > MAX_TS_BYTES:
            self._chunks.clear()
            self.guard.reset()
            self._quality = _fresh_quality()
            self.overflow_events += 1
            return measured
        self._chunks.extend(clean)
        return measured

    def pending_packets(self) -> int:
        return len(self._chunks) // TS_PACKET_BYTES

    def take_clip(self):
        if len(self._chunks) < TS_PACKET_BYTES * MIN_CLIP_PACKETS:
            return None
        quality = self._quality
        self._quality = _fresh_quality()
        damaged = (quality["critical_gaps"] >= DAMAGED_CRITICAL_GAPS
                   or quality["invalid"] >= DAMAGED_INVALID_PACKETS)
        # The frozen reader resets the packet guard only on a service or
        # options change and on a buffer overflow — NEVER on a clip cut, so
        # per-PID continuity state (and duplicate detection) survives a
        # clip boundary exactly as it does there.
        if damaged:
            # Damaged audio is discarded whole: the frozen reader queues
            # NOTHING for a clip that reached the damage thresholds, so the
            # bytes are dropped here instead of being handed on (even
            # partially) as though the capture were intact.
            self._chunks.clear()
            return {"quality": quality, "transport": self.meter.snapshot(),
                    "damaged": True}
        clip = bytes(self._chunks)
        self._chunks.clear()
        return {"clip": clip, "quality": quality,
                "transport": self.meter.snapshot(), "damaged": False}