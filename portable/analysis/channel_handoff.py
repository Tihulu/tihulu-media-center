#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline ASR channel-handoff contracts (candidate for
``asr.channel.handoff``: a new TV generation invalidates pending clips and
captions).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's channel-handoff decisions. Kaffeine alone owns the DVB tuner; the
caption sidecar never tunes anything, it only OBSERVES the owner's tune and
invalidates stale ASR results. That observation-to-invalidation chain is
reproduced here, decision for decision and string for string, on
caller-supplied SYNTHETIC input only:

* ``kaffeine_next/tv_tune_state.py`` (``7821769…``, blob 8fd1280803d1c55ce5
  54a15a8864ae7f7ffe7321, ``read_native_tune``, line 17) — the two pure
  halves of the owner-tune marker reader, ported verbatim:
  ``owner_marker_filename`` (the socket-name contract: the private
  ``tihulu-dvb-<PID>.sock`` endpoint name decides the sibling
  ``tihulu-tv-tune-<PID>.txt`` marker file, and only an ABSOLUTE path with a
  matching name is accepted — a relative or foreign name is ignored, never
  guessed) and ``parse_tune_marker`` (the marker payload contract: three
  integers ``owner_epoch service_id transport_stream_id``, optional trailing
  newline, then the frozen bounds — epoch >= 1, service <= 65535, multiplex
  <= 65535, and SID=0 only together with TSID=0, the Idle/Stop marker);
* ``kaffeine_next/captions_overlay.py`` (``7821769…``, blob 2fb624c963703bc
  63d90d0b23b306dc9864a9fec, ``CaptionTap``) — the handoff state machine:
  ``observe_owner_tune`` is the frozen ``poll_owner_tune`` (line 190): an
  observation that is absent or unchanged changes nothing; a NEW
  ``(epoch, SID, TSID)`` bumps ``program_epoch``, drops the accepted program
  id and emits the frozen ``native_tv_tune`` event, so every pending clip,
  discovered track and translated line from the previous channel is
  invalidated *even when the next TV stream has not produced a PAT*;
* the same file's native SID+TSID gate (``_reader``, line 274): the copied TS
  must match the newly selected service AND multiplex — old multiplex data
  left in the Unix socket after a tune is discarded, a matching service ID
  alone is insufficient, and a stopped TV (SID=TSID=0) never reuses old TS
  — ported as ``ts_identity_allowed``;
* the same file's PAT trigger (``_reader``, line 287): Kaffeine may switch
  services without reopening the sidecar, and a changed program id bumps the
  epoch exactly ONCE, with the frozen warning — ported as
  ``observe_program``;
* the frozen epoch gate that makes the handoff effective for ASR: a result,
  track list or queued event tagged with an older ``program_epoch`` is
  rejected at publication time (``options.get("program_epoch") !=
  self.program_epoch``, lines 587 and 807; the GUI applies a ``native_tv_tune``
  event only when ``data.get("program_epoch") == tap.program_epoch``, so a
  previous queued event can never reset a newer tune, line 2896) — ported as
  ``result_is_current`` and used by ``native_tv_tune_status``, which also
  reproduces the frozen status line strings for a new SID/TSID pair and for
  the stopped/retuning marker.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported decision is an exact
  transcription of the frozen anchor: identical regexes, identical bounds,
  identical guard order, identical event keys, identical status and warning
  strings, identical epoch semantics. The offline suite proves it by running
  the frozen blob and this module on the SAME synthetic input and comparing
  outputs: the frozen ``read_native_tune`` reads caller-built marker files
  from a test-owned temporary directory, and the frozen ``poll_owner_tune``
  method is extracted from its blob and executed verbatim against synthetic
  marker sequences.
* **Synthetic input only.** No tuner, no /dev/dvb, no socket, no
  ``$XDG_RUNTIME_DIR`` read, no MPEG-TS stream, no Whisper model, no Qt, no
  HOME, no network, no installation and no owner data is read, started or
  required: markers are plain byte strings, observations are plain
  ``(epoch, SID, TSID)`` tuples and identities are plain ``(SID, TSID)``
  tuples or ``None``.
* **The IO gates stay in the live sidecar.** The frozen marker reader's
  file-level guards — the symlink refusal, the owning-uid match, the 80-byte
  size bound and the bounded 81-byte read — run before the payload decision
  and are file-system state this offline surface deliberately does NOT
  decide; they are quoted and parity-tested through the frozen function
  instead of being silently re-implemented.
* **Nothing is invented.** The status strings, the one ported warning and
  every bound are the frozen constants; no second generation counter, no
  epoch reset, no fallback to the subtitle UI selection and no extra tuner
  is ever added, exactly like the frozen anchor.
* **Standard library only**, no imports outside it, and no import of the
  protected snapshot at runtime: the frozen blobs are a TEST reference, never
  a runtime dependency.

This is an offline contract surface. It is NOT the live DVB/Whisper ASR
pipeline, NOT a tuner and NOT a channel-switch claim: the physical switch
timing, the copied MPEG-TS stream and the accuracy of the resulting
transcripts remain separate owner-authorized acceptance gates.
"""
from __future__ import annotations

import re
from pathlib import Path

# The frozen private socket-name contract (tv_tune_state.py, 7821769…,
# line 14): the Kaffeine-owned private DVB datagram endpoint. The same
# capture group decides the sibling marker file name.
_SOCKET = re.compile(r"tihulu-dvb-([0-9]{1,10})\.sock\Z")
# The frozen private marker payload contract (tv_tune_state.py, 7821769…,
# line 13): "owner_epoch service_id transport_stream_id", one optional
# trailing newline, nothing else.
_TUNE = re.compile(rb"([0-9]{1,19}) ([0-9]{1,5}) ([0-9]{1,5})\n?\Z")

# The frozen warning emitted once when the copied PAT proves a service change
# for an already accepted program (captions_overlay.py, 7821769…, line 302).
# Repeated verbatim so the offline surface reports the same note.
SERVICE_CHANGED_WARNING = ("TV service changed; cleared previous-channel "
                           "ASR queue.")


def owner_marker_filename(socket_path):
    """Return the owner marker file name for a DVB socket path, or None.

    Exact offline port of the frozen path half of ``read_native_tune``
    (tv_tune_state.py, ``7821769…``, line 21): the socket must be an ABSOLUTE
    path whose final name matches ``tihulu-dvb-<PID>.sock`` exactly; only
    then the sibling marker ``tihulu-tv-tune-<PID>.txt`` is the one owned
    file this surface may consider. Anything else — a relative path, a
    foreign name, an over-long PID — is ignored, never guessed, and never
    inferred from the current subtitle UI selection.
    """
    path = Path(socket_path)
    match = _SOCKET.fullmatch(path.name)
    if not match or not path.is_absolute():
        return None
    return f"tihulu-tv-tune-{match.group(1)}.txt"


def parse_tune_marker(raw):
    """Return ``(owner_epoch, service_id, transport_stream_id)`` or None.

    Exact offline port of the frozen payload half of ``read_native_tune``
    (tv_tune_state.py, ``7821769…``, line 37): the marker must be exactly the
    three integers separated by single spaces, with at most one trailing
    newline and nothing more. The frozen bounds are then applied unchanged:
    the tune generation must be at least 1, the service and multiplex ids
    must fit 16 bits, and a zero service id is valid ONLY together with a
    zero multiplex id — the Idle/Stop marker the owner writes when TV stops,
    which is a real observation this surface carries onward, not an error.
    """
    found = _TUNE.fullmatch(raw)
    if not found:
        return None
    epoch, service, multiplex = (int(v) for v in found.groups())
    if (epoch < 1 or service > 65535 or multiplex > 65535 or
            (service == 0 and multiplex != 0)):
        return None
    return epoch, service, multiplex


class ChannelHandoff:
    """Offline mirror of the frozen ``CaptionTap`` channel-handoff state.

    One instance describes ONE caption session against ONE owner (Kaffeine)
    tune stream, driven by caller-supplied synthetic observations:

    * ``observe_owner_tune(marker)`` consumes an already-parsed owner marker
      tuple (or ``None``), exactly like the frozen ``poll_owner_tune``
      consumes the return value of ``read_native_tune``. The frozen split is
      preserved: marker READING is an IO gate of the live sidecar, the
      handoff DECISION is this surface;
    * ``ts_identity_allowed(identity)`` decides whether a copied-TS program
      identity ``(SID, TSID)`` may be accepted for the current tune;
    * ``observe_program(identity)`` consumes a program identity parsed from
      the copied PAT and performs the frozen once-only service-change bump;
    * ``result_is_current(result_epoch)`` and ``native_tv_tune_status(event)``
      are the frozen publication-time epoch gate: nothing from a previous
      channel is ever displayed.

    Nothing here opens the tuner, reads a marker file, touches a socket or
    starts a thread: the tuples and the event dicts are returned for the
    caller to drive the live pipeline with.
    """

    def __init__(self):
        self.program_epoch = 0
        self.native_tune_state = None
        self.program_id = None

    def observe_owner_tune(self, marker):
        """The frozen ``poll_owner_tune`` decision on one marker observation.

        An absent marker, or one identical to the last accepted observation,
        changes NOTHING — a repeated poll of the same tune is not a handoff.
        A new ``(epoch, SID, TSID)`` is a channel handoff: the accepted
        program id is dropped (the next PAT must re-prove the new service),
        ``program_epoch`` is bumped, and the frozen ``native_tv_tune`` event
        is returned so the caller can clear the previous channel's captions,
        pending clips, discovered tracks and translated text before any new
        packet is accepted. The live reset of those containers is the frozen
        caller's job; this surface reports the decision and the event.
        """
        if marker is None or marker == self.native_tune_state:
            return {"changed": False,
                    "program_epoch": self.program_epoch,
                    "event": None}
        self.native_tune_state = marker
        self.program_epoch += 1
        self.program_id = None
        return {"changed": True,
                "program_epoch": self.program_epoch,
                "event": ("native_tv_tune", {
                    "owner_epoch": marker[0],
                    "service_id": marker[1],
                    "transport_stream_id": marker[2],
                    "program_epoch": self.program_epoch})}

    def ts_identity_allowed(self, identity):
        """The frozen native SID+TSID gate for copied TS packets.

        Exact offline port of ``_reader``'s identity validation
        (captions_overlay.py, ``7821769…``, line 274): old multiplex data can
        remain in the Unix socket after a tune, so a matching service ID
        alone is insufficient. Without a native marker (an older Kaffeine
        host) PAT discovery stays allowed. With one, the copied identity must
        equal the owner-selected ``(SID, TSID)``; a stopped TV
        (SID=TSID=0) never reuses old TS; and while no program has been
        accepted yet, only the PAT of the NEW owner-selected service is
        awaited. A stale old service or a recycled SID/multiplex is
        discarded.
        """
        if self.native_tune_state is None:
            return True
        expected = self.native_tune_state[1:]
        if expected[0] == 0:
            return False
        if self.program_id is None and identity != expected:
            return False
        if identity is not None and identity != expected:
            return False
        return True

    def observe_program(self, identity):
        """The frozen PAT trigger: one service change, one epoch bump.

        Exact offline port of ``_reader``'s program tracking
        (captions_overlay.py, ``7821769…``, line 287): Kaffeine may switch
        services without reopening this sidecar, and never concatenates
        clips or deduplicates speech across TV channels. The first identity
        only records the program; every later DIFFERENT service id bumps the
        epoch once and reports the frozen warning so the caller can clear the
        previous channel's ASR queue. A missing identity changes nothing.
        """
        observed = identity[0] if identity is not None else None
        changed = False
        if observed and observed != self.program_id:
            if self.program_id is not None:
                self.program_epoch += 1
                changed = True
            self.program_id = observed
        return {"changed": changed,
                "program_epoch": self.program_epoch,
                "warning": (SERVICE_CHANGED_WARNING if changed else None)}

    def result_is_current(self, result_epoch):
        """Whether a tagged result belongs to the CURRENT channel.

        The frozen publication-time gate (``options.get("program_epoch") !=
        self.program_epoch``, captions_overlay.py, ``7821769…``, lines 587
        and 807, and the GUI's ``data.get("program_epoch") ==
        tap.program_epoch``, line 2896): results from a previous channel are
        rejected even if the GPU finishes them after tuning; a previous
        queued event must never reset a newer tune.
        """
        return result_epoch == self.program_epoch

    def native_tv_tune_status(self, event):
        """The frozen GUI application of one ``native_tv_tune`` payload.

        The argument is the event's PAYLOAD (the frozen ``data`` dict the
        GUI unpacks from the ``("native_tv_tune", data)`` tuple), never the
        whole frozen event tuple.

        An event tagged with an older epoch is ignored (``None``): a previous
        queued event must never reset a newer tune. Otherwise the frozen
        status line is reproduced exactly — the new SID/TSID pair with the
        owner's tune generation, or the stopped/retuning line for the
        Idle/Stop marker where the old caption source was cleared.
        """
        if event.get("program_epoch") != self.program_epoch:
            return None
        if event["service_id"]:
            return ("Kaffeine TV: new SID %s / TSID %s · tune %s" % (
                event["service_id"], event["transport_stream_id"],
                event["owner_epoch"]))
        return "Kaffeine TV stopped/retuning · old caption source cleared"
