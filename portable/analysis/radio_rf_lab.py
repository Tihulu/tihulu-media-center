#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline RF spectrum-survey decision contracts (candidate for the frozen
``radio.rf.lab`` row: the single-shot, on-demand ``rtl_power`` *energy* survey
surface of the TIHULU TEXT CENTER).

**THE ANCHOR IS REAL: the frozen snapshot at
``7821769eb7aed576dd426ec18ffce3696d93a00d`` carries the spectrum-survey
implementation itself** — ``source/installed-package/textcenter/fm_survey.py``
(blob ``f63ee2cbb39e5697a1f7f1673b6c167da918abdf``, 340 lines: module
functions ``survey_band`` at line 56, ``build_survey_command`` at line 66 and
``parse_power_csv`` at line 77, and class ``FMSurveySupervisor`` at line 147
whose ``availability`` readiness gates are lines 170-188).

The registry row's baseline anchor names
``source/installed-package/tv_center/radio_ai.py`` line 81 (blob
``3a66a85401f1c5db08cd9fc83387c9aaf1664085``), which is the
``def decode_radio_live(...)`` signature of the radio AI worker's live-decode
CLI, and the reason its candidate row carries — ``no RF lab source`` — is
falsified by the ``fm_survey`` blob, exactly as the CP125 lesson (never trust
a keyword search; locate the blobs) and CP124's falsified ``record.unified``
reason demonstrated. The RF survey implementation is real, so its pure
decision halves are ported here decision for decision, guard order for guard
order and string for string:

* the seven fixed, non-user-editable ``SURVEY_BANDS`` survey presets (label,
  bounds, range, direct_sampling) and the ``survey_band`` refusal for
  anything else — no band is invented and no preset is user-editable;
* the frozen survey bounds — ``MAX_SURVEY_BYTES`` 256 000,
  ``MAX_SURVEY_SECONDS`` 18, ``MIN_FM`` 87 500 000 and ``MAX_FM``
  108 000 000;
* ``build_survey_command`` — the fixed allow-listed ``rtl_power`` arguments
  (``-d 0``, ``-f <range>``, ``-i 2s`` and the single-shot ``-1``) plus the
  osmocom ``-D`` direct-sampling note, appended only for the HF profiles;
* ``parse_power_csv`` — the bounded capture-limit refusal, the frozen row and
  bin guards, the candidate/peak conversion (bin centre, frequency in MHz,
  relative power, above-median deviation and the
  ``unidentified_rf_energy`` marker), the above-median ranking with the frozen
  threshold (median + max(8.0, 3 x MAD)), the local-maximum rule and the
  24-candidate cap;
* the ``FMSurveySupervisor.availability`` readiness gates in their frozen
  order — Linux, exactly one RTL2832U USB candidate, an FM RDS capture
  already using the receiver, the SDR/USB conflict refusal with its joined
  process names, and ``rtl_power`` missing;
* the single-shot/no-background honesty decisions — the idle, running and
  finalized state notes, the ``spectrum_candidate_not_station`` snapshot
  kind, the already-running and preflight-occupied refusals, the
  lost-binary and output-overflow refusals, the user-stop and max-time
  decisions, and every frozen refusal sentence verbatim.

``RADIO_UX_SYNC_REVIEW.md`` (blob ``6b9c63a818cda99628740bf21a2ca75afc1b8b46``,
line 12) documents the row's surface as "RF Lab: FFT, spectrum,
constellation, waterfall, multiview and advanced decoder options", and
textcenter's own ``scan_catalog.py`` (blob
``15afae1c3356bc732da92c7d117069e02ff10f1f``, lines 4-5) imports
``SURVEY_BANDS`` from this very module to advertise that "A user-initiated
rtl_power *energy* survey exists only for known RF bands." — the presets
ported below are that contract.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported half is an exact
  transcription of the frozen module: identical presets, identical caps,
  identical arithmetic, identical guard order and identical sentences. The
  frozen CSV row guards keep their short-circuit order (field count, then the
  float conversion, then the empty/step-range check, then the finite check)
  and the frozen peak rule keeps ``>= prev`` against ``> following`` so a flat
  plateau still yields one candidate.
* **Nothing is invented.** The allow-list is the frozen list: no extra
  filter, no second device index, no gain argument, no integration interval
  other than the frozen ``2s``. The candidate cap is the frozen
  ``min(limit, 24)``; an unknown band is refused, never defaulted.
* **The process halves stay in the frozen textcenter module.** No
  ``subprocess.Popen``, no thread, no ``os.killpg``, no ``fcntl.flock`` and no
  ``rtl_power`` execution happen here: this module decides, it never
  measures.
* **The cooperative flock is quoted, never ported.** ``live_fm.py`` (blob
  ``971158c59267f68cb4a90871fe78d6360acf740d``, line 32) and ``fm_survey.py``
  line 194 share the lock name ``rtl_fm_rds.lock``; that lock belongs to the
  session rows, so it is not re-implemented and no directory, mode or file
  descriptor is touched here.
* **Synthetic input only.** A survey band is a plain string, an inventory is
  a plain mapping, a device list is a plain list, a conflict list is a plain
  list of mappings, a CSV payload is a plain string, a session id and a
  moment are plain strings supplied by the caller and a refusal is a plain
  sentence: no subprocess, no device, no lock, no clock, no HOME and no
  network.
* **Standard library only** (``from __future__ import annotations``, ``csv``,
  ``io``, ``math`` and ``statistics``) — and no import of the protected
  snapshot at runtime: the frozen blobs are a TEST reference, never a runtime
  dependency.

Deliberate exclusions and boundaries:

* the frozen ``_lock``/``_unlock`` cooperative lock (``fm_survey.py`` lines
  190-209) and its refusal "Receiver reserved by a cooperating Text Center
  capture" — the receiver-lock session row, quoted above and not ported;
* the frozen ``FMSurveySupervisor`` worker loop (lines 280-340) — threads,
  the ``rtl_power`` launch, the browser-heartbeat cancellation sentence and
  the ``rtl_power exited unsuccessfully`` sentence all read subprocess output
  and a clock, so they stay in the frozen module; only their decisions that
  are pure (already running, preflight occupied, lost binary, output
  overflow, user stop, maximum time) are ported;
* the SDR process scanner ``textcenter/conflicts.py`` (blob
  ``86140946be7862710fa772e6b68f0be699865234``, ``find_receiver_conflicts``
  reading ``/proc`` and ``/sys/bus/usb/devices``) and the passive inventory
  ``textcenter/receivers.py`` (blob
  ``11f246444b2ccefc6f33ff4d0ca3af7629703c9c``, ``receiver_inventory``) — the
  inventory/conflict halves of other rows; this port takes the caller's plain
  inventory mapping and plain conflict list;
* the DAB Band III block raster published by the later dab worktree variant
  of this module is NOT ported: it is absent from the frozen blob
  ``f63ee2cbb39e5697a1f7f1673b6c167da918abdf`` and belongs to the ``radio.dab``
  row;
* ``scan_catalog.py``'s per-feature catalogue rows, the Kaffeine RF Lab
  renderer and the ``radio_ai`` live-decode CLI are separate rows and are not
  duplicated here.
"""
from __future__ import annotations

import csv
import io
import math
import statistics

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"

# ---------------------------------------------------------------------------
# Frozen reference: the anchors themselves
# ---------------------------------------------------------------------------

FROZEN_FM_SURVEY_PATH = "source/installed-package/textcenter/fm_survey.py"
FROZEN_FM_SURVEY_BLOB = "f63ee2cbb39e5697a1f7f1673b6c167da918abdf"
FROZEN_CONFLICTS_PATH = "source/installed-package/textcenter/conflicts.py"
FROZEN_CONFLICTS_BLOB = "86140946be7862710fa772e6b68f0be699865234"
FROZEN_RECEIVERS_PATH = "source/installed-package/textcenter/receivers.py"
FROZEN_RECEIVERS_BLOB = "11f246444b2ccefc6f33ff4d0ca3af7629703c9c"
FROZEN_SCAN_CATALOG_PATH = "source/installed-package/textcenter/scan_catalog.py"
FROZEN_SCAN_CATALOG_BLOB = "15afae1c3356bc732da92c7d117069e02ff10f1f"
FROZEN_LIVE_FM_PATH = "source/installed-package/textcenter/live_fm.py"
FROZEN_LIVE_FM_BLOB = "971158c59267f68cb4a90871fe78d6360acf740d"
FROZEN_RADIO_AI_PATH = "source/installed-package/tv_center/radio_ai.py"
FROZEN_RADIO_AI_BLOB = "3a66a85401f1c5db08cd9fc83387c9aaf1664085"
FROZEN_RADIO_UX_REVIEW_PATH = ("source/installed-package/kaffeine_next/"
                               "RADIO_UX_SYNC_REVIEW.md")
FROZEN_RADIO_UX_REVIEW_BLOB = "6b9c63a818cda99628740bf21a2ca75afc1b8b46"

# The frozen module docstring, quoted verbatim (fm_survey.py lines 1-9). It
# is the honesty contract: candidate energy peaks only, explicit user start,
# never a background RF claim.
FM_SURVEY_DOCSTRING = '''On-demand, single-shot FM *spectrum* survey using rtl_power.

This finds candidate RF energy peaks only, not named stations or decoded
RadioText. It does not auto-tune to peaks, retune an existing lease, preempt
Flight Radar, or claim RF access in the background. User must explicitly start.

Linux + single RTL2832U + rtl_power required. The scan uses the same flock
path as FM RDS; third-party tools do not honor it, so we also refuse known
conflicting SDR processes and USB handle owners.
'''

# The registry row's baseline anchor line (radio_ai.py line 81), quoted
# verbatim: the live-decode CLI signature the row baseline names, not a
# spectrum implementation.
RADIO_AI_ANCHOR_LINE = ("def decode_radio_live(*, port: int, sid: str, source: "
                        "str, targets: tuple[str,...],")

# The companion documentation of the row's surface, quoted verbatim
# (RADIO_UX_SYNC_REVIEW.md line 12).
RF_LAB_SURFACE_LABEL = ("RF Lab: FFT, spectrum, constellation, waterfall, "
                        "multiview and advanced decoder options.")

# The frozen catalogue note, quoted verbatim (scan_catalog.py lines 4-5).
ENERGY_SURVEY_ONLY_NOTE = ("A user-initiated rtl_power *energy* survey exists "
                           "only for known RF bands.")

# ---------------------------------------------------------------------------
# Frozen constants
# ---------------------------------------------------------------------------

# The frozen capture and time bounds (fm_survey.py lines 32-33): a bounded
# CSV payload and a bounded survey duration.
MAX_SURVEY_BYTES = 256_000
MAX_SURVEY_SECONDS = 18

# The frozen FM band edges (fm_survey.py lines 34-35).
MIN_FM = 87_500_000
MAX_FM = 108_000_000

# The frozen survey presets, quoted verbatim with their comment
# (fm_survey.py lines 37-54).

# Fixed, non-user-editable survey profiles. Measurements are energy peaks,
# never validated station names or decoded text. HF profiles require Q-branch.
SURVEY_BANDS = {
    "fm": {"label":"FM broadcast / RDS", "bounds":(87_500_000,108_000_000),
           "range":"87.5M:108M:125k", "direct_sampling":False},
    "dab": {"label":"DAB Band III / DLS / Journaline / MOT", "bounds":(174_000_000,240_000_000),
           "range":"174M:240M:250k", "direct_sampling":False},
    "aprs": {"label":"Amateur VHF / APRS energy (EU candidate region)", "bounds":(144_000_000,146_000_000),
           "range":"144M:146M:12k", "direct_sampling":False},
    "drm": {"label":"DRM MF/HF energy survey", "bounds":(1_000_000,22_000_000),
           "range":"1M:22M:50k", "direct_sampling":True},
    "rtty": {"label":"HF RTTY / Radiotelex energy survey", "bounds":(2_000_000,18_000_000),
           "range":"2M:18M:25k", "direct_sampling":True},
    "navtex": {"label":"NAVTEX LF/MF energy survey (not decoding)", "bounds":(450_000,560_000),
           "range":"450k:560k:2k", "direct_sampling":True},
    "weatherfax": {"label":"HF WeatherFAX energy survey", "bounds":(2_000_000,18_000_000),
           "range":"2M:18M:25k", "direct_sampling":True},
}

# The frozen allow-listed rtl_power arguments (fm_survey.py line 69): device
# index 0, the band range, a 2 s integration interval and the single-shot
# flag that keeps the survey bounded instead of continuous.
SURVEY_DEVICE_INDEX = "0"
SURVEY_INTERVAL = "2s"
SURVEY_SINGLE_SHOT_FLAG = "-1"

# The frozen direct-sampling flag (fm_survey.py lines 70-73), appended only
# for the HF profiles because the osmocom build's -D requests direct
# sampling.
DIRECT_SAMPLING_FLAG = "-D"

# The frozen CSV row and bin guards (fm_survey.py lines 90, 97-98, 102): a
# usable rtl_power row carries its low/high/step header and at least one
# measurement, its step must sit inside the accepted sweep range, and at most
# 1000 bins per sweep are analyzed.
MIN_CSV_ROW_FIELDS = 8
MIN_SURVEY_STEP_HZ = 1000
MAX_SURVEY_STEP_HZ = 1_000_000
MAX_BINS_PER_SWEEP = 1000

# The frozen "no reading at all" sentinel used when merging duplicate bin
# centres and when probing a peak's neighbours (fm_survey.py lines 116,
# 125-126).
NO_READING_DB = -1e9

# The frozen candidate bounds (fm_survey.py line 77 default and line 142
# cap): at most 24 candidates, whatever the caller asks for.
DEFAULT_SURVEY_CANDIDATES = 24
MAX_SURVEY_CANDIDATES = 24

# The frozen refusal sentences and notes, quoted verbatim.
UNSUPPORTED_BAND_REFUSAL = "Unsupported spectrum band; use a fixed preset"
CSV_TOO_LARGE_REFUSAL = "Spectrum CSV exceeds the capture limit"
NO_MEASUREMENTS_NOTE = "No usable measurements for selected RF band"
CANDIDATES_NOTE = ("Candidate RF energy only; no broadcast service, RDS, DAB, "
                   "NAVTEX or APRS decode is verified.")
PLATFORM_REFUSAL = "RF spectrum survey requires Linux"
NOT_ONE_RTL_REFUSAL = "Exactly one RTL2832U USB candidate required"
RDS_ACTIVE_REFUSAL = "An FM RDS capture is already using the receiver"
CONFLICT_REFUSAL_PREFIX = "Receiver may be in use by: "
CONFLICT_REFUSAL_SUFFIX = ". Scan blocked to protect ongoing reception."
RTL_POWER_MISSING_REFUSAL = "rtl_power is missing (normally included with rtl-sdr)"
AVAILABLE_REASON_PREFIX = "Manual single-shot "
AVAILABLE_REASON_SUFFIX = (" energy survey available; transmissions cannot be "
                           "identified by power")
ALREADY_RUNNING_REFUSAL = "A spectrum survey is already running"
PREFLIGHT_OCCUPIED_REFUSAL = ("Receiver was occupied during preflight; scan "
                              "cancelled")
RTL_POWER_GONE_REFUSAL = "rtl_power no longer installed"
OUTPUT_TOO_LARGE_REFUSAL = "Spectrum output exceeded 256 KB"
USER_STOP_REFUSAL = "Scan stopped by user"
MAX_TIME_REFUSAL = "RF band survey exceeded its maximum time"
NO_SURVEY_NOTE = "No spectrum survey has been run"
MEASURING_NOTE_PREFIX = "Measuring RF energy in "
MEASURING_NOTE_SUFFIX = "; not decoding services"
SURVEY_STATE_KIND = "spectrum_candidate_not_station"
SURVEY_VERIFICATION = "unidentified_rf_energy"

# The three frozen sentences that belong to the process halves and are
# QUOTED ONLY, never ported: the cooperative lock (fm_survey.py line 199),
# the browser-heartbeat cancellation (line 307) and the rtl_power exit
# failure (lines 320-321).
LOCK_HELD_REFUSAL = "Receiver reserved by a cooperating Text Center capture"
BROWSER_STOP_REFUSAL = "Scan stopped because the browser stopped polling"
RTL_POWER_EXIT_REFUSAL = ("rtl_power exited unsuccessfully. SDR may be busy "
                          "or lack permissions. ")

# ---------------------------------------------------------------------------
# Frozen survey presets and the unsupported-band refusal
# ---------------------------------------------------------------------------

def survey_band(band: str) -> dict:
    """The frozen ``survey_band`` decision, verbatim (fm_survey.py lines
    56-59).

    The presets are fixed and non-user-editable: a band that is not a plain
    string naming one of the seven presets is refused with the frozen
    sentence, never defaulted to FM. The frozen function returns the live
    preset mapping itself, so the port reproduces that reference sharing —
    editability is refused by the band-name guard, not by a copy.
    """
    if not isinstance(band,str) or band not in SURVEY_BANDS:
        raise ValueError(UNSUPPORTED_BAND_REFUSAL)
    return SURVEY_BANDS[band]


def survey_bands() -> tuple[str, ...]:
    """The frozen preset names, in their frozen declaration order."""
    return tuple(SURVEY_BANDS)


def survey_bounds(band: str) -> tuple[int, int]:
    """The frozen preset bounds (low, high), as the frozen pair."""
    return survey_band(band)["bounds"]


def survey_range(band: str) -> str:
    """The frozen preset rtl_power range string."""
    return survey_band(band)["range"]


def direct_sampling_required(band: str) -> bool:
    """The frozen preset direct-sampling decision (fm_survey.py lines 41,
    42-53): only the HF profiles append the direct-sampling flag."""
    return survey_band(band)["direct_sampling"]


# ---------------------------------------------------------------------------
# Frozen survey command decision
# ---------------------------------------------------------------------------

def build_survey_command(executable: str, band: str = "fm") -> list[str]:
    """Single-shot rtl_power band scan with fixed allow-listed arguments."""
    profile = survey_band(band)
    command = [executable, "-d", "0", "-f", profile["range"], "-i", "2s", "-1"]
    if profile["direct_sampling"]:
        # In the osmocom rtl_power build -D requests direct sampling. Some
        # forks use other syntax; those are not guaranteed compatible.
        command.append("-D")
    return command


# ---------------------------------------------------------------------------
# Frozen CSV conversion decision
# ---------------------------------------------------------------------------

def candidate_cap(limit: int) -> int:
    """The frozen candidate cap, verbatim (fm_survey.py line 142):
    ``min(limit, 24)``.

    Whatever a caller requests, at most 24 candidates are ever reported.
    """
    return min(limit, MAX_SURVEY_CANDIDATES)


def peak_is_candidate(reading, previous, following, threshold) -> bool:
    """The frozen peak rule, verbatim (fm_survey.py line 128).

    A reading must reach the above-median threshold, not sit below its
    earlier neighbour and be strictly above its later neighbour, so a flat
    plateau still produces exactly one candidate. The frozen ``>= prev``
    against ``> following`` asymmetry is reproduced, not tidied into
    symmetry.
    """
    return reading >= threshold and reading >= previous and reading > following


def parse_power_csv(payload: str, *, limit: int = DEFAULT_SURVEY_CANDIDATES,
                    band: str = "fm") -> dict:
    """Convert bounded rtl_power CSV measurements to *candidate* spectrum peaks.

    Relative power can be affected by gain, front-end filters and noise.
    No measurement identifies a broadcast service or confirms successful RDS.
    """
    profile = survey_band(band)
    min_hz,max_hz = profile["bounds"]
    if len(payload.encode("utf-8")) > MAX_SURVEY_BYTES:
        raise ValueError(CSV_TOO_LARGE_REFUSAL)
    bins: list[tuple[float, float]] = []
    sweeps = 0
    for row in csv.reader(io.StringIO(payload)):
        if len(row) < MIN_CSV_ROW_FIELDS:
            continue
        try:
            low, high, step = map(float, row[2:5])
            values = [float(s) for s in row[6:]]
        except (TypeError, ValueError):
            continue
        if not values or step < MIN_SURVEY_STEP_HZ or step > MAX_SURVEY_STEP_HZ:
            continue
        if not (math.isfinite(low) and math.isfinite(high) and math.isfinite(step)):
            continue
        sweeps += 1
        for idx, power in enumerate(values[:MAX_BINS_PER_SWEEP]):
            center = low + (idx + 0.5) * step
            if min_hz <= center <= max_hz and math.isfinite(power):
                bins.append((center, power))
    if not bins:
        return {"sweeps": sweeps, "bins_analyzed":0, "candidates": [],
                "note": NO_MEASUREMENTS_NOTE}
    # More than one CSV row may cover the same bin; keep strongest observed.
    # This is for discovery only, not a dBm calibration.
    merged: dict[int, float] = {}
    for hz, power in bins:
        # Keep measured bin centers separate: 100-kHz rounding can collapse
        # adjacent bin centers (e.g. 87.55 and 87.65 MHz on a 100-kHz grid).
        key = int(round(hz))
        merged[key] = max(power, merged.get(key, NO_READING_DB))
    frequencies = sorted(merged)
    readings = [merged[hz] for hz in frequencies]
    baseline = statistics.median(readings)
    deviation = statistics.median(abs(x - baseline) for x in readings)
    threshold = baseline + max(8.0, deviation * 3)
    peaks = []
    for index, hz in enumerate(frequencies):
        reading = merged[hz]
        prev = merged.get(frequencies[index-1], NO_READING_DB) if index else NO_READING_DB
        following = merged.get(frequencies[index+1], NO_READING_DB) if index + 1 < len(frequencies) else NO_READING_DB
        # Local maxima only (flat plateaux get one candidate).
        if peak_is_candidate(reading, prev, following, threshold):
            peaks.append({
                "frequency_hz": hz,
                "frequency_mhz": round(hz / 1_000_000, 3),
                "relative_power_db": round(reading, 1),
                "above_median_db": round(reading - baseline, 1),
                "verification": SURVEY_VERIFICATION,
            })
    peaks.sort(key=lambda x: x["above_median_db"], reverse=True)
    return {
        "sweeps":sweeps,
        "bins_analyzed":len(readings),
        "relative_baseline_db":round(baseline,1),
        "threshold_above_median_db":round(threshold-baseline,1),
        "candidates":peaks[:candidate_cap(limit)],
        "note": CANDIDATES_NOTE,
    }


# ---------------------------------------------------------------------------
# Frozen readiness gates
# ---------------------------------------------------------------------------

def conflict_names(conflicts) -> str:
    """The frozen conflict-name decision, verbatim (fm_survey.py line 181):
    ``", ".join(sorted({p["process"] for p in conflicts}))``.

    The frozen set comprehension deduplicates process names and the sorted
    join makes the refusal order-independent, so the same conflict set always
    produces the same sentence.
    """
    return ", ".join(sorted({p["process"] for p in conflicts}))


def survey_available_reason(band: str) -> str:
    """The frozen ready reason, verbatim (fm_survey.py lines 187-188).

    The frozen return reads ``"Manual single-shot "+profile["label"]+
    " energy survey available; transmissions cannot be identified by power"``:
    the readiness answer itself states that a manual, single-shot, energy-only
    survey is what becomes available.
    """
    profile = survey_band(band)
    return (AVAILABLE_REASON_PREFIX + profile["label"]
            + AVAILABLE_REASON_SUFFIX)


def survey_availability(*, inventory, rds=None, conflicts=None, rtl_power=None,
                        band: str = "fm") -> dict:
    """The frozen ``FMSurveySupervisor.availability`` readiness gates, verbatim
    and in their frozen order (fm_survey.py lines 170-188).

    The frozen method reads its inputs from the supervisor's injected
    collaborators; this port takes the same decisions on caller-supplied
    plain values: ``inventory`` is the plain receiver-inventory mapping
    (``platform`` and ``rtl_usb_count``), ``rds`` is either ``None`` or the
    plain FM RDS status mapping the frozen method polls, ``conflicts`` is the
    plain conflict list ``find_receiver_conflicts`` would return, and
    ``rtl_power`` is the path ``shutil.which`` would find (or ``None``). Each
    refusal is the frozen sentence and the ready answer carries the frozen
    band-label sentence; nothing here reads /proc, /sys, PATH or HOME.
    """
    profile = survey_band(band)
    inv = inventory if inventory is not None else {}
    if inv.get("platform") != "Linux":
        return {"ready":False,"reason":PLATFORM_REFUSAL}
    if inv.get("rtl_usb_count") != 1:
        return {"ready":False,"reason":NOT_ONE_RTL_REFUSAL}
    if rds is not None and rds.get("active"):
        return {"ready":False,"reason":RDS_ACTIVE_REFUSAL}
    if conflicts:
        return {"ready":False,"reason":
            CONFLICT_REFUSAL_PREFIX + conflict_names(conflicts)
            + CONFLICT_REFUSAL_SUFFIX,
            "conflicts":conflicts}
    if not rtl_power:
        return {"ready":False,"reason":RTL_POWER_MISSING_REFUSAL}
    return {"ready":True,
            "reason":"Manual single-shot "+profile["label"]+" energy survey available; transmissions cannot be identified by power"}


# ---------------------------------------------------------------------------
# Frozen single-shot / no-background honesty decisions
# ---------------------------------------------------------------------------

def survey_idle_state() -> dict:
    """The frozen idle supervisor state, verbatim (fm_survey.py lines
    163-168).

    No survey has been run: the state starts idle, never active, never
    claiming a result and never claiming RF access in the background.
    """
    return {"status":"idle", "active":False, "session":None, "band":"fm",
            "started_at":None, "ended_at":None, "error":None,
            "sweeps":0, "bins_analyzed":0, "candidates":[],
            "note":NO_SURVEY_NOTE}


def survey_running_note(band: str) -> str:
    """The frozen running note, verbatim (fm_survey.py line 230):
    measuring RF energy in the band label, never decoding services."""
    profile = survey_band(band)
    return (MEASURING_NOTE_PREFIX + profile["label"]
            + MEASURING_NOTE_SUFFIX)


def survey_running_state(band: str, session: str, started_at: str) -> dict:
    """The frozen running supervisor state, verbatim (fm_survey.py lines
    225-231).

    The frozen method stamps the moment with
    ``datetime.now(timezone.utc).isoformat(timespec="seconds")`` and mints a
    ``uuid4`` session id; this port never reads a clock and never mints
    randomness, so the caller supplies both as plain strings. Everything else
    — the running status, the active flag, the zeroed counters and the
    measuring note — is the frozen state.
    """
    return {"status":"running","active":True,"session":session,
            "band":band,
            "started_at":started_at,
            "ended_at":None,"error":None,"sweeps":0,"bins_analyzed":0,
            "candidates":[],"note":survey_running_note(band)}


def survey_snapshot(state: dict) -> dict:
    """The frozen ``_snapshot`` decision, verbatim (fm_survey.py lines
    243-245).

    The candidates list is copied so a caller can never mutate the
    supervisor's own row, and every snapshot is tagged with the frozen kind
    marker — a spectrum candidate view, never a station view.
    """
    return {**state,"candidates":list(state["candidates"]),
            "kind":SURVEY_STATE_KIND}


def survey_stop_state(state: dict) -> dict:
    """The frozen ``stop`` status decision, verbatim (fm_survey.py lines
    254-258).

    A running survey moves to ``stopping``; an idle or already finished one
    keeps its state. The frozen method sets the stop event and returns a
    snapshot; the event is the process half, so the port returns the state
    the frozen method would have recorded.
    """
    if state.get("active"):
        return dict(state, status="stopping")
    return dict(state)


def survey_finalize_state(state: dict, status: str, ended_at: str, error,
                          data=None) -> dict:
    """The frozen ``_worker`` finally block, verbatim in its frozen order
    (fm_survey.py lines 331-340).

    The measured data is merged first, then the terminal status, the cleared
    active flag, the end moment and finally the error sentence — so a
    cancelled survey and a failed one both end inactive and honest, and a
    successful one carries its parsed candidates.
    """
    finalized = dict(state)
    finalized.update(data or {})
    finalized["status"] = status
    finalized["active"] = False
    finalized["ended_at"] = ended_at
    finalized["error"] = error
    return finalized


def survey_start_refusal(active, availability: dict):
    """The frozen ``start`` gates, verbatim (fm_survey.py lines 214-218).

    A survey that is already running is refused before anything is read, and
    only then is availability consulted: the refusal is the availability
    reason, so a caller reports exactly the readiness sentence the frozen
    supervisor raised. ``None`` means the survey may start.
    """
    if active:
        return ALREADY_RUNNING_REFUSAL
    if not availability["ready"]:
        return availability["reason"]
    return None


def survey_preflight_refusal(conflicts, rds=None):
    """The frozen post-lock preflight check, verbatim (fm_survey.py lines
    221-224).

    The frozen check re-reads the conflicts and the RDS capture after the
    lock is held, because the receiver can be occupied between readiness and
    launch; the port reproduces the same OR over the same two plain inputs
    (an ``rds`` mapping or ``None``, exactly as the frozen ``self.rds is not
    None`` guard), so a late occupant still cancels the scan.
    """
    if conflicts or (rds is not None and rds.get("active")):
        return PREFLIGHT_OCCUPIED_REFUSAL
    return None


def survey_binary_refusal(binary):
    """The frozen worker binary check, verbatim (fm_survey.py lines 286-288):
    rtl_power must still be installed when the worker starts."""
    if not binary:
        return RTL_POWER_GONE_REFUSAL
    return None


def survey_read_budget() -> int:
    """The frozen bounded read, verbatim (fm_survey.py line 325): one byte
    past the cap, so an oversized capture stays detectable."""
    return MAX_SURVEY_BYTES + 1


def survey_output_refusal(byte_length: int):
    """The frozen output bound, verbatim (fm_survey.py lines 326-327): a
    capture larger than the cap is refused, never silently truncated."""
    if byte_length > MAX_SURVEY_BYTES:
        return OUTPUT_TOO_LARGE_REFUSAL
    return None


def survey_stop_reason(stop_requested):
    """The frozen user-stop decision, verbatim (fm_survey.py line 302): an
    explicit stop cancels the survey and says so in plain words."""
    if stop_requested:
        return USER_STOP_REFUSAL
    return None


def survey_deadline_reached(elapsed_seconds: float,
                            max_seconds: float = MAX_SURVEY_SECONDS) -> bool:
    """The frozen maximum-time decision, verbatim (fm_survey.py lines 299,
    309-310): the frozen deadline is ``monotonic() + max_seconds`` and the
    comparison is inclusive.

    The caller supplies the elapsed time as a plain number; no clock is read
    here.
    """
    return elapsed_seconds >= max_seconds