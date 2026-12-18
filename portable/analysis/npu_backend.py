#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Offline NPU/Hailo ASR backend-selection contracts (candidate for
``asr.backend.npu``: Hailo-10H readiness and explicit backend choice, no
device probing).

This module is the Portable Next **offline candidate surface** for the frozen
baseline's optional Hailo-10H (AI HAT+ 2) speech path. It reproduces the
observable behaviour of the frozen anchors, decision for decision and string
for string, on caller-supplied SYNTHETIC state only:

* ``tv_center/pi_hailo.py`` (``a059f40e…``, i.e. the frozen blob at
  ``7821769eb7aed576dd426ec18ffce3696d93a00d``, registry row
  ``asr.backend.npu``, baseline status SOURCE) — ``parse_architecture``
  (a Hailo-8/8L/10/10H firmware-identity parse that can never be confused
  with one another), ``readiness`` (the ordered refusal table: not a Pi 5,
  no Hailo node, unverified architecture, uninspected runtime, missing
  assets, and the final "real inference test still required" statement) and
  ``environment`` (the explicit model-path environment mapping, which never
  invents a path);
* ``textcenter/compute.py`` (``7821769…``) — ``LANGUAGES``, ``BACKENDS``,
  ``choose_backend`` (auto selection walks npu→gpu→cpu over VERIFIED runtimes
  only, never over device presence) and ``validate_language``;
* ``tv_center/ai_profiles.py`` (``7821769…``) — ``hardware_issue`` (the
  per-profile gate, including the HAT+ 2 Hailo checks) and the frozen
  activation promotion: speech moves to the NPU only for ``pi5_hat2`` and
  only when readiness actually inspected model files and runtime;
* ``tv_center/captions.py`` (``7821769…``) — the frozen caller splice of that
  choice: the language/backend validation pair, the NPU language-mode
  refusal (spoken Auto on an unverified NPU either falls back to the Pi CPU
  with the frozen notice or is refused), the diagnostics statements and the
  CPU-fallback decision after a failed NPU transcription.

Guarantees enforced here:

* **Preserved behaviour, not a redesign.** Every ported function is an exact
  port of its frozen anchor: identical guard clauses, identical refusal
  strings, identical decision order, identical promote-or-not rule. The
  offline suite proves this by running the frozen blobs and this module on
  the SAME synthetic input and comparing outputs, and by quoting every
  frozen caller line it composes.
* **Synthetic input only.** No Hailo device, no ``hailortcli`` subprocess, no
  model file, no HEF/NPY asset, no ``/proc`` or ``/dev`` probe, no Python
  package probe, no owner settings file, no HOME data, no Qt, no network and
  no installation is read, started or required: the readiness state is a
  plain caller-supplied mapping shaped exactly like the frozen ``hardware``
  parameter, and the language/backend choice is a plain caller-supplied
  string. This surface never stats a path, never expands ``~`` and never
  imports a package to decide.
* **What is deliberately NOT ported** (and reproduced as refusals or fixed
  statements instead): ``pi_hailo.hardware_architecture`` (spawns
  ``hailortcli fw-control identify``), ``pi_hailo.runtime_available`` and the
  ``importlib.util.find_spec`` probes (inspect the live Python environment),
  ``pi_hailo.model_files_ready``/``_is_regular`` and every
  ``Path(...).is_file()/is_dir()/glob()`` check (real filesystem), and
  ``captions.asr_from_clip``'s ffmpeg/whisper/media calls. Because the frozen
  ``readiness(settings, *, hardware=None, runtime=None)`` defaults ARE those
  probes, this offline signature makes ``hardware`` and ``runtime`` REQUIRED
  caller-supplied decisions (omitting them raises TypeError rather than
  silently inventing a device state), and an uninspected asset set fails
  closed onto the frozen missing-assets refusal. ``environment`` keeps every
  frozen mapping but passes a caller-supplied ``~``-prefixed value through
  verbatim: this surface never expands it against the owner's HOME.
  The frozen ``"remote"`` backend selection is likewise not served here: it
  is dispatched to the authenticated HTTPS remote-GPU worker (a network
  service), so an offline ``"remote"`` request is only validated against the
  frozen tuple and then refused by the frozen ``choose_backend`` ValueError.
* **Nothing is inferred.** A detected device node never proves Hailo-10H
  model compatibility, an installed runtime never proves the HEF/NPY assets,
  and "ready" never means tested speech inference: the frozen statement says
  so and is returned verbatim.
* **Standard library only** (``__future__``, ``re``, ``pathlib``), no imports
  outside it, and no import of the protected snapshot at runtime: the frozen
  blobs are a TEST reference, never a runtime dependency. The frozen
  ``captions.py`` caller is quoted, not imported: it imports the Text Center
  runtime and uses relative imports, so it cannot be loaded from an offline
  temp file at all.

This is an offline contract surface. It is NOT the live Hailo-10H speech
pipeline, NOT an ASR accuracy claim and NOT a latency claim: a real AI HAT+ 2
device, the real vendor Whisper Base HEF/NPY models and real measured
inference latency remain separate owner-authorized acceptance gates.
"""
from __future__ import annotations

import re
from pathlib import Path

# Frozen asset field names (pi_hailo.py, 7821769…): the two compiled HEF
# weights and the decoder NPY folder the operator must install explicitly.
HEF_FIELDS = ("hailo_encoder_hef", "hailo_decoder_hef")
HAILO_ASSETS = HEF_FIELDS + ("hailo_npy_dir",)

# The Whisper tokenizer vocabulary accepted as a transcription source
# language (compute.py, 7821769…). "auto" is a speech-detection MODE, not an
# ISO code, and is handled separately by the frozen caller.
LANGUAGES = tuple("""
en zh de es ru ko fr ja pt tr pl ca nl ar sv it id hi fi vi he uk el ms cs ro da hu ta no th ur hr bg lt la mi ml cy sk te fa lv bn sr az sl kn et mk br eu is hy ne mn bs kk sq sw gl mr pa si km sn yo so af oc ka be tg sd gu am yi lo uz fo ht ps tk nn mt sa lb my bo tl mg as tt haw ln ha ba jw su yue
""".split())
# The compute.py backend option set used by choose_backend.
BACKENDS = ("auto", "cpu", "gpu", "npu")
# The captions.py caller additionally accepts the remote worker selection,
# which choose_backend itself does not offer.
CAPTION_BACKENDS = ("auto", "cpu", "gpu", "npu", "remote")

# The only AI profile whose speech contract may be promoted to the NPU.
NPU_PROFILE_KEY = "pi5_hat2"
# The only firmware identity the frozen checks accept as Hailo-10H.
NPU_ARCH = "HAILO10H"

# Frozen per-profile hardware minimums (ai_profiles.py PROFILES, 7821769…).
PROFILE_MIN_RAM_MIB = {"pi5": 6000, "pi5_hat2": 6000, "normal": 7500,
                       "performance": 16000, "experimental": 32000}
PROFILE_MIN_VRAM_MIB = {"pi5": 0, "pi5_hat2": 0, "normal": 0,
                        "performance": 12000, "experimental": 24000}
# The frozen per-profile speech backend (ai_profiles.py PROFILES[..]["backend"],
# 7821769…). The NPU promotion for pi5_hat2 is decided at activation time.
PROFILE_BACKENDS = {"pi5": "cpu", "pi5_hat2": "cpu", "normal": "cpu",
                    "performance": "gpu", "experimental": "gpu"}

# The frozen capability/policy statements (compute.py, 7821769…), repeated
# verbatim so the offline surface can report them without running a probe.
NPU_POLICY = ("auto selects a verified runtime, never assumes an NPU/GPU can "
              "run arbitrary Whisper or Argos models")
SPEECH_ENGINE_NOTE = ("whisper.cpp model must already be installed; "
                      "configured with TIHULU_WHISPER_MODEL. No inference can "
                      "be claimed without real capture and model.")

# The frozen firmware-identity line of `hailortcli fw-control identify`
# (pi_hailo.py, 7821769…). Hailo-8/8L, Hailo-10 and Hailo-10H are separate
# alternatives: never one is rewritten into another.
_ARCHITECTURE = re.compile(
    r"^\s*Device Architecture\s*:\s*"
    r"(HAILO[-_]?10H|HAILO[-_]?8L?|HAILO[-_]?10)\b",
    flags=re.I | re.M)


def parse_architecture(output):
    """Return the normalized Hailo architecture named in a probe line.

    Exact offline port of the frozen ``parse_architecture``
    (pi_hailo.py, ``7821769…``): a non-string output is not a device line at
    all (``""``), and a recognized ``Device Architecture:`` line is upper-cased
    with its separators removed (``hailo-10h`` → ``HAILO10H``). This offline
    port never RUNS ``hailortcli``: the caller supplies the captured output
    line, exactly like a caller-supplied synthetic probe.
    """
    if not isinstance(output, str):
        return ""
    match = _ARCHITECTURE.search(output)
    return match.group(1).upper().replace("-", "").replace("_", "") if match else ""


def readiness(settings, *, hardware, runtime, model_files=None):
    """Return the frozen Hailo readiness statement, or its refusal.

    Exact offline port of the frozen ``readiness`` decision table
    (pi_hailo.py, ``7821769…``), with the same order and the same reasons:

    1. not a Raspberry Pi 5 → ``"Requires Raspberry Pi 5"``;
    2. no node with "hailo" in its name → the AI HAT+ 2 refusal;
    3. architecture not ``HAILO10H`` → the unverified-firmware refusal;
    4. runtime not verified → the hailo_platform + hailo_apps refusal;
    5. model files not verified → the install-the-assets refusal;
    6. otherwise the frozen statement, which still requires a real inference
       test.

    ``hardware`` is the caller-supplied synthetic device state in the frozen
    shape (``{"raspberry_pi_5": …, "npu": {"devices": […],
    "hailo_arch": …}}``); ``runtime`` is the caller-supplied outcome of the
    frozen ``hailo_platform``/``hailo_apps`` inspection; ``model_files`` is
    the caller-supplied outcome of the frozen ``model_files_ready``
    filesystem check. Both required keywords exist because the frozen
    defaults (``hardware=None``/``runtime=None``) are the real-device probes
    this surface does not port — see the module docstring. An uninspected
    asset set (``model_files=None``) fails closed onto the frozen
    missing-assets refusal instead of being claimed. ``settings`` is accepted
    for frozen call-shape parity and is NEVER inspected: no path is stat()ed,
    expanded or read here.
    """
    is_pi = bool(hardware.get("raspberry_pi_5"))
    nodes = hardware.get("npu", {}).get("devices", [])
    arch = hardware.get("npu", {}).get("hailo_arch", "")
    if not is_pi:
        return {"ready": False, "reason": "Requires Raspberry Pi 5"}
    if not any("hailo" in str(node).lower() for node in nodes):
        return {"ready": False,
                "reason": "Hailo device missing; install AI HAT+ 2 and driver"}
    if arch != NPU_ARCH:
        return {"ready": False,
                "reason": ("Hailo-10H firmware identity not verified "
                           "(hailortcli fw-control identify)")}
    if not bool(runtime):
        return {"ready": False,
                "reason": ("hailo_platform + hailo_apps not installed in "
                           "this Python")}
    if not model_files:
        return {"ready": False,
                "reason": ("Install Hailo-10H Whisper Base encoder/decoder "
                           "HEFs and NPY decoder files; then choose paths")}
    return {"ready": True,
            "reason": ("Hailo-10H + local model files recognized; real "
                       "inference test still required")}


def environment(settings):
    """Return the explicit model-path environment for configured assets.

    Exact offline port of the frozen ``environment`` (pi_hailo.py,
    ``7821769…``): only the three frozen HAILO asset names are mapped, only
    when the caller actually configured a value, and no path is ever invented
    or defaulted. The ONE deliberate difference from the frozen mapping is
    documented here: the frozen ``Path(value).expanduser()`` is not executed,
    so a caller-supplied ``~``-prefixed value is passed through VERBATIM
    instead of being expanded against the owner's HOME. Absolute synthetic
    paths are mapped exactly as the frozen function maps them.
    """
    values = {}
    for name, env in (
            ("hailo_encoder_hef", "TIHULU_HAILO_ENCODER_HEF"),
            ("hailo_decoder_hef", "TIHULU_HAILO_DECODER_HEF"),
            ("hailo_npy_dir", "TIHULU_HAILO_WHISPER_NPY_DIR")):
        value = settings.get(name, "")
        if value:
            values[env] = str(Path(value))
    return values


def validate_language(value):
    """Return the language, or refuse one the tokenizer cannot offer.

    Exact offline port of the frozen ``validate_language``
    (compute.py, ``7821769…``): the accepted set is the frozen Whisper
    tokenizer vocabulary and nothing else.
    """
    if value not in LANGUAGES:
        raise ValueError("Not a language supported by the installed Whisper "
                         "tokenizer")
    return value


def choose_backend(profile, selection="auto"):
    """Return the frozen backend decision for one synthetic device profile.

    Exact offline port of the frozen ``choose_backend`` (compute.py,
    ``7821769…``): an unknown selection is refused, ``auto`` walks
    npu→gpu→cpu over VERIFIED runtimes only (a detected device alone never
    selects itself), and an explicit selection reports ready/detected with the
    frozen reason. ``profile`` is the caller-supplied synthetic
    ``detect_devices``-shaped dict; this surface never detects devices.
    """
    if selection not in BACKENDS:
        raise ValueError("Backend must be auto/cpu/gpu/npu")
    available = {x["id"]: x for x in profile["devices"]}
    if selection == "auto":
        # Whitelisted runtime, not GPU presence. Later adapters can report
        # ready_gpu.
        for key in ("npu", "gpu", "cpu"):
            if profile["speech"].get("ready_" + key) and available[key]["detected"]:
                return {"selected": key, "ready": True,
                        "detected_device": available[key]["name"]}
        return {"selected": "cpu", "ready": False,
                "detected_device": available["cpu"]["name"],
                "reason": "No compatible installed speech executable/model"}
    item = available[selection]
    ready = bool(profile["speech"].get("ready_" + selection)
                 and item["detected"])
    return {"selected": selection, "ready": ready,
            "detected_device": item["name"],
            "reason": None if ready else
            "Selected hardware is detected only or model runtime is missing"}


def hardware_issue(key, hardware):
    """Return the frozen profile issue string, or ``None`` when it passes.

    Exact offline port of the frozen ``hardware_issue`` (ai_profiles.py,
    ``7821769…``), including the ``pi5_hat2`` Hailo checks: a device node
    alone never proves Hailo-10H model compatibility, and the firmware
    identity must have been verified. ``hardware`` is the caller-supplied
    synthetic hardware mapping; nothing is probed.
    """
    if key not in PROFILE_BACKENDS:
        raise ValueError("Unknown AI profile")
    ram = hardware.get("ram_mib")
    if isinstance(ram, int) and ram < PROFILE_MIN_RAM_MIB[key]:
        return "System RAM below profile minimum"
    gpu = hardware.get("gpu") or {}
    if PROFILE_MIN_VRAM_MIB[key]:
        if not gpu.get("detected"):
            return "A verified NVIDIA CUDA GPU is required"
        vram = gpu.get("vram_mib")
        if not isinstance(vram, int) or vram < PROFILE_MIN_VRAM_MIB[key]:
            return "NVIDIA VRAM below profile minimum"
    if key.startswith("pi5") and not hardware.get("raspberry_pi_5"):
        return ("This mode is for Raspberry Pi 5 hardware "
                "(preview only on this PC)")
    if key == NPU_PROFILE_KEY:
        # /dev/hailo does not prove Hailo-10H model compatibility.
        npu = hardware.get("npu", {})
        detected = npu.get("devices") or []
        if not any("hailo" in str(device).lower() for device in detected):
            return "Hailo device not detected; HAT+ 2 mode is preview-only"
        if npu.get("hailo_arch") != NPU_ARCH:
            return "Hailo-10H not verified (hailortcli fw-control identify)"
    return None


def profile_backend(key, *, hailo_ready=False):
    """Return the frozen speech backend for one profile's activation.

    Exact offline port of the frozen promotion inside ``selection_patch``
    (ai_profiles.py, ``7821769…``): the HAT profile keeps its installed Tiny
    CPU backend and is promoted to the NPU ONLY for ``pi5_hat2`` and ONLY
    when readiness actually inspected model files and local runtime. This is
    not a fallback or auto-selection tweak: an unverified Hailo state stays
    on the profile's own backend.
    """
    if key not in PROFILE_BACKENDS:
        raise ValueError("Unknown AI profile")
    return ("npu" if key == NPU_PROFILE_KEY and hailo_ready
            else PROFILE_BACKENDS[key])


def npu_engine_name(*, hailo_ready=False, ov_ready=False):
    """Return the frozen NPU engine name, or ``None`` when none is verified.

    Exact offline port of the frozen ``npu_engine`` expression inside
    ``detect_devices`` (compute.py, ``7821769…``): the Hailo engine is named
    only when the Hailo assets/runtime were actually inspected, the OpenVINO
    engine only when its model was, and neither is ever advertised for a
    device node alone.
    """
    return ("hailo_whisper" if hailo_ready else
            "openvino_genai" if ov_ready else None)


def npu_device_summary(hailo_devices=(), intel_npu=None, *,
                       hailo_ready=False, ov_ready=False):
    """Return the frozen NPU device row for one synthetic device state.

    Exact offline port of the frozen ``npu`` device entry built inside
    ``detect_devices`` (compute.py, ``7821769…``): the detected device list is
    the caller-supplied Hailo node names (sorted and capped at five, exactly
    like the frozen ``/dev`` glob), the label names Intel OpenVINO or the
    Hailo nodes when either is present and "No NPU detected" otherwise, and
    the detail statement distinguishes a configured Hailo-10H Whisper Base
    asset set (still "inference not yet benchmarked") from a configured
    OpenVINO model and from a bare device. ``runtime_ready`` is the frozen
    ``ov_ready or hailo_ready`` OR, never a device-presence claim.
    """
    npus = sorted(hailo_devices)[:5]
    detected = bool(npus or intel_npu)
    label = ("Intel OpenVINO " + intel_npu if intel_npu else
             "Hailo NPU (" + ", ".join(npus) + ")" if npus else
             "No NPU detected")
    detail = ("Hailo-10H local Whisper Base HEF/NPY configured "
              "(inference not yet benchmarked)" if hailo_ready else
              "OpenVINO NPU Whisper model locally configured" if ov_ready else
              "NPU device alone is insufficient; compatible model/runtime "
              "missing.")
    return {"id": "npu", "name": label, "detected": detected,
            "runtime_ready": bool(ov_ready or hailo_ready), "detail": detail}


def requested_backend_choice(language, requested_backend="auto"):
    """Validate the frozen caller request pair, return the backend choice.

    Exact offline port of the head of the frozen ``asr_from_clip``
    (captions.py, ``7821769…``) in the frozen order: a language that is
    neither the ``"auto"`` speech-detection MODE nor a frozen tokenizer code
    is refused, an ``"off"`` selection is refused as disabled in Settings, and
    any selection outside the frozen accepted tuple (which additionally
    allows the remote worker) is refused as an invalid backend. The default
    is the frozen ``TIHULU_TV_ASR_BACKEND`` default; this surface never reads
    the environment, so the caller supplies the choice it stands for.
    """
    # "auto" is a speech-detection MODE, not an ISO language code. All
    # existing speech backends except unverified NPUs handle it.
    if language != "auto" and language not in LANGUAGES:
        raise ValueError("Unsupported transcription language: " + str(language))
    if requested_backend == "off":
        raise RuntimeError("Offline transcription disabled in Settings")
    if requested_backend not in CAPTION_BACKENDS:
        raise RuntimeError("Invalid offline speech backend")
    return requested_backend


class NpuAsrRequest:
    """Offline mirror of the frozen NPU ASR decode request decision.

    One instance describes ONE ASR decode request, driven by a caller-supplied
    synthetic request: the language, the requested backend (the value the
    frozen caller reads from ``TIHULU_TV_ASR_BACKEND``), a
    ``detect_devices``-shaped profile and the owner-settings mapping the
    frozen caller reads from ``AISettings().values``. The frozen call wirings
    are reproduced exactly and never mixed up:

    * ``select()`` is the frozen splice: the request pair is validated, the
      frozen ``choose_backend`` runs, and the NPU language-mode rule then
      applies — an unverified NPU with spoken Auto either falls back to the
      Pi CPU backend (recording the frozen notice) or is refused outright,
      because this vendor Whisper Base path has no proven automatic
      language-detection contract;
    * ``diagnostics()`` is the frozen diagnostics pair: the backend that
      really receives audio, the model that really receives it (never the UI
      fallback label), the engine and the ready state;
    * ``require_ready()`` is the frozen not-ready refusal;
    * ``require_cpu_model()`` is the frozen CPU-path model refusal, minus the
      real file stat: this surface never stats the caller's model path, so it
      refuses an ABSENT model only;
    * ``cpu_fallback()`` is the frozen CPU-fallback decision after a failed
      NPU transcription: nothing falls back unless the owner selected the
      pi5_hat2 preset WITH the CPU fallback, the CPU backend itself must be
      ready, and the frozen fallback statement replaces the failed NPU
      diagnostics. It returns ``None`` where the frozen path re-raises (the
      offline surface holds no exception to re-raise).
    """

    def __init__(self, *, language, requested_backend="auto", profile,
                 settings=None, model=""):
        self.language = language
        self.requested_backend = requested_backend_choice(
            language, requested_backend)
        self.profile = profile
        self.settings = settings if settings is not None else {}
        self.model = model
        self.selected = choose_backend(profile, self.requested_backend)
        self.npu_notice = None
        if self.selected.get("selected") == "npu" and language == "auto":
            # This vendor Whisper Base path currently lacks a proven automatic
            # language-detection contract. Keep spoken=Auto useful via CPU
            # Tiny, instead of labeling an unsupported NPU language mode as
            # working.
            if (self.settings.get("active_profile") == NPU_PROFILE_KEY
                    and self.settings.get("hailo_cpu_fallback")):
                self.selected = choose_backend(profile, "cpu")
                self.npu_notice = (
                    "Spoken Auto detect uses Pi CPU fallback; set a language "
                    "to test Hailo Whisper Base")
            else:
                raise RuntimeError(
                    "Selected NPU Whisper requires a known source language")

    def diagnostics(self):
        """The frozen diagnostics statements for this request."""
        selected = self.selected
        speech = self.profile["speech"]
        is_gpu = selected.get("selected") == "gpu"
        is_npu = selected.get("selected") == "npu"
        # The user may have a GGML Tiny selected for CPU fallback while
        # managed CUDA actually runs a separate CTranslate2 Large-v3 Turbo.
        # Report the model that really receives audio, not the UI fallback.
        actual = (speech.get("gpu_model_path") if is_gpu else
                  speech.get("npu_model_path") if is_npu else self.model)
        reported = {"backend": selected.get("selected", "unknown"),
                    "model": Path(actual).name if actual else "not configured",
                    "engine": (speech.get("gpu_engine") if is_gpu else
                               speech.get("npu_engine") if is_npu else
                               speech.get("engine", "whisper.cpp CLI")),
                    "ready": bool(selected.get("ready"))}
        if self.npu_notice is not None:
            reported["npu_notice"] = self.npu_notice
        return reported

    def require_ready(self):
        """Return the frozen selection, or refuse an unready one."""
        if not self.selected.get("ready"):
            raise RuntimeError(self.selected.get(
                "reason", "Offline speech engine unavailable"))
        return self.selected

    def require_cpu_model(self):
        """Refuse an absent CPU Whisper model, like the frozen CPU path.

        The frozen check is ``if selected["selected"] == "cpu": if not model
        or not Path(model).expanduser().is_file(): raise ...``. The file half
        is a real filesystem probe this surface does not port; the refusal
        itself is reproduced verbatim for a caller-declared absent model.
        """
        if not self.model:
            raise RuntimeError("CPU Whisper model missing. Install/select a "
                               "multilingual GGML model.")

    def cpu_fallback(self, exc_message):
        """Return the frozen CPU-fallback decision for a failed NPU decode.

        ``None`` where the frozen path re-raises (the selected backend is not
        the NPU, or the owner did not select the pi5_hat2 preset with the CPU
        fallback enabled), the frozen RuntimeError refusal when even the CPU
        backend is not ready, and otherwise the frozen fallback payload: the
        recorded NPU error, the "Whisper Tiny CPU" statement, the backend the
        caller must now use and the CPU selection itself.
        """
        if self.selected.get("selected") != "npu":
            return None
        if (self.settings.get("active_profile") != NPU_PROFILE_KEY
                or not self.settings.get("hailo_cpu_fallback")):
            return None
        cpu = choose_backend(self.profile, "cpu")
        if not cpu.get("ready"):
            raise RuntimeError("Hailo ASR failed and Whisper Tiny CPU "
                               "fallback is unavailable")
        return {"npu_error": str(exc_message)[:180],
                "npu_fallback": "Whisper Tiny CPU",
                "backend": "cpu",
                "model": Path(self.model).name if self.model else "CPU model",
                "engine": "whisper.cpp CPU fallback",
                "cpu": cpu}


class NpuBackendPlan:
    """Offline mirror of the frozen NPU-profile activation decision.

    One instance is the frozen ``pi5_hat2`` activation plan on synthetic
    state: the readiness table (``readiness``), the per-profile hardware gate
    (``hardware_issue``) and the promotion (``profile_backend``) composed in
    the frozen ``selection_patch`` order — a hardware issue fails closed
    BEFORE any backend is chosen, and speech is promoted to the NPU only when
    readiness actually inspected the runtime and the model files. The frozen
    patch's ``model_path``/``model_dir`` keys come from the caller's model
    library (real filesystem) and are therefore NOT reproduced here.
    """

    def __init__(self, *, hardware, runtime, settings=None, model_files=None):
        self.settings = settings if settings is not None else {}
        self.readiness = readiness(self.settings, hardware=hardware,
                                   runtime=runtime, model_files=model_files)
        self.issue = hardware_issue(NPU_PROFILE_KEY, hardware)

    def hailo_ready(self):
        """Whether the frozen readiness gate verified everything."""
        return bool(self.readiness["ready"])

    def backend(self):
        """The frozen promote-or-keep-CPU decision for this plan."""
        return profile_backend(NPU_PROFILE_KEY,
                               hailo_ready=self.hailo_ready())

    def activate(self):
        """Return the frozen activation patch, or refuse it fail-closed."""
        if self.issue:
            raise RuntimeError(self.issue)
        return {"active_profile": NPU_PROFILE_KEY,
                "asr_enabled": True,
                "translation_enabled": True,
                "pi_cpu_threads": 3,
                "backend": self.backend(),
                "translation_model": "argos",
                "hailo_ready": self.hailo_ready()}