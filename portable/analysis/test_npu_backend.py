#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``asr.backend.npu`` candidate surface.

Synthetic input ONLY: no Hailo device, no ``hailortcli`` subprocess, no model
file, no HEF/NPY asset, no ``/proc`` or ``/dev`` probe, no Python package
probe, no owner settings file, no HOME data, no Qt, no network and no
installation is read, started or required. Every device state, runtime
outcome, asset outcome, profile and request is a plain in-process value.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   contract on synthetic state: the firmware-identity parse, the ordered
   readiness refusal table, the explicit environment mapping, the language and
   backend validation, the backend choice over VERIFIED runtimes, the
   per-profile hardware gate, the promotion rule, the NPU device row, the
   language-mode refusal with its CPU fallback, the diagnostics pair, the
   not-ready and CPU-model refusals, the post-failure CPU fallback and the
   activation plan.
2. **Parity tests** — the SAME synthetic input is fed to the SHIPPED
   candidate (``portable/analysis/npu_backend.py``) and to the FROZEN
   baseline blobs (``7821769…``, read read-only through a bounded
   ``git cat-file`` and imported from test-owned temp files):
   ``pi_hailo.parse_architecture`` / ``readiness`` / ``environment``,
   ``compute.LANGUAGES`` / ``choose_backend`` / ``validate_language`` and
   ``ai_profiles.hardware_issue`` must agree exactly, and every frozen caller
   line the composition mirrors (``captions.py``) is quoted verbatim from its
   blob.
3. **Honesty tests** — nothing is inferred: a device node never proves
   Hailo-10H model compatibility, "ready" never means tested inference, no
   ``~`` is ever expanded, and the candidate module imports the standard
   library only with no runtime dependency on the protected snapshot.

The frozen blobs are the parity reference, never a runtime dependency of the
candidate: the candidate module imports the standard library only.
"""
from __future__ import annotations

import ast
import importlib.util
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_npu_backend.py, so the worktree root is
# exactly one directory above this one. It is VERIFIED against git below:
# the frozen blobs must come from THIS worktree's object store, never from a
# parent repository a wrong path could silently resolve to.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import npu_backend as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_BLOBS = {
    "pi_hailo": "source/installed-package/tv_center/pi_hailo.py",
    "compute": "source/installed-package/textcenter/compute.py",
    "ai_profiles": "source/installed-package/tv_center/ai_profiles.py",
}
# The frozen CALLER whose splices the composition mirrors. It imports the
# Text Center runtime and uses relative imports, so it is NEVER imported:
# only its verbatim lines are asserted.
FROZEN_CALLERS = {
    "captions": "source/installed-package/tv_center/captions.py",
}
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# Verbatim lines of the frozen anchors, quoted so a silent drift of the
# candidate cannot hide behind the parity comparison.
FROZEN_LINES = {
    "pi_hailo": (
        'HEF_FIELDS = ("hailo_encoder_hef", "hailo_decoder_hef")',
        'HAILO_ASSETS = HEF_FIELDS + ("hailo_npy_dir",)',
        'return {"ready":False,"reason":"Requires Raspberry Pi 5"}',
        '"Hailo device missing; install AI HAT+ 2 and driver"}',
        '"Hailo-10H firmware identity not verified "',
        '"(hailortcli fw-control identify)")}',
        '"hailo_platform + hailo_apps not installed in this Python"}',
        '"Install Hailo-10H Whisper Base encoder/decoder "',
        '"HEFs and NPY decoder files; then choose paths")}',
        '"Hailo-10H + local model files recognized; real inference test still required"',
        '(HAILO[-_]?10H|HAILO[-_]?8L?|HAILO[-_]?10)\\b',
        'return match.group(1).upper().replace("-", "").replace("_", "") if match else ""',
        '("hailo_npy_dir","TIHULU_HAILO_WHISPER_NPY_DIR")):',
        'values[env]=str(Path(value).expanduser())',
    ),
    "compute": (
        'BACKENDS = ("auto", "cpu", "gpu", "npu")',
        'raise ValueError("Backend must be auto/cpu/gpu/npu")',
        'for key in ("npu","gpu","cpu"):',
        'if profile["speech"].get("ready_"+key) and available[key]["detected"]:',
        'return {"selected":"cpu","ready":False,',
        '"detected_device":available["cpu"]["name"],',
        '"reason":"No compatible installed speech executable/model"}',
        'ready=bool(profile["speech"].get("ready_"+selection) and item["detected"])',
        '"reason":None if ready else "Selected hardware is detected only or model runtime is missing"',
        'raise ValueError("Not a language supported by the installed Whisper tokenizer")',
        '"npu_engine":"hailo_whisper" if hailo_ready else',
        '"openvino_genai" if ov_ready else None,',
        '"policy":"auto selects a verified runtime, never assumes an NPU/GPU can run arbitrary Whisper or Argos models"',
        '"note":"whisper.cpp model must already be installed; configured with TIHULU_WHISPER_MODEL. No inference can be claimed without real capture and model."',
        'npus=sorted(x.name for x in dev.glob("hailo*"))[:5]',
        'else "NPU device alone is insufficient; compatible model/runtime missing.")}',
    ),
    "ai_profiles": (
        '"speech": "tiny", "backend": "cpu", "translator": "argos",',
        '"min_ram_mib": 6000, "min_vram_mib": 0,',
        '"min_ram_mib": 7500, "min_vram_mib": 0,',
        '"min_ram_mib": 16000, "min_vram_mib": 12000,',
        '"min_ram_mib": 32000, "min_vram_mib": 24000,',
        'if isinstance(ram,int) and ram < spec["min_ram_mib"]:',
        'return "System RAM below profile minimum"',
        'return "A verified NVIDIA CUDA GPU is required"',
        'return "NVIDIA VRAM below profile minimum"',
        'return "This mode is for Raspberry Pi 5 hardware (preview only on this PC)"',
        'return "Hailo device not detected; HAT+ 2 mode is preview-only"',
        'return "Hailo-10H not verified (hailortcli fw-control identify)"',
        'backend = ("npu" if key=="pi5_hat2" and hailo_ready',
        'else spec["backend"])',
        '"pi_cpu_threads":3 if key.startswith("pi5") else 3,',
    ),
    "captions": (
        'raise ValueError("Unsupported transcription language: " + str(language))',
        'raise RuntimeError("Offline transcription disabled in Settings")',
        'raise RuntimeError("Invalid offline speech backend")',
        'if selected.get("selected")=="npu" and language=="auto":',
        '"Spoken Auto detect uses Pi CPU fallback; set a language "',
        '"to test Hailo Whisper Base")',
        'raise RuntimeError(',
        '"Selected NPU Whisper requires a known source language")',
        'diagnostics["backend"] = selected.get("selected", "unknown")',
    ),
}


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
    try:
        texts = {name: _frozen_source(path).decode("utf-8", "replace")
                 for name, path in list(FROZEN_BLOBS.items()) +
                 list(FROZEN_CALLERS.items())}
    except (OSError, ValueError):
        return None
    if any(text is None for text in texts.values()):
        return None
    return {"modules": modules, "texts": texts}


FROZEN = _load_frozen_baseline()
FROZEN_READY = FROZEN is not None


def skip_unless_frozen(func):
    """Mark a parity test as skipped when the frozen blobs are unreadable."""
    return unittest.skipUnless(FROZEN_READY,
                               "frozen blobs unreadable from this worktree"
                               )(func)


# ---------------------------------------------------------------------------
# Synthetic helpers (plain in-process values, no device and no probe).
# ---------------------------------------------------------------------------
def probe_line(arch):
    """One synthetic `hailortcli fw-control identify` output line."""
    return ("Board Name: Hailo-8\n"
            "Device Architecture: %s\n"
            "Firmware Version: 4.20.0\n" % arch)


def hailo_pi(hardware, settings, runtime=True, model_files=True):
    """The frozen readiness call on fully inspected synthetic state."""
    return candidate.readiness(settings, hardware=hardware, runtime=runtime,
                               model_files=model_files)


def profile_profile(ready_npu=False, ready_gpu=False, ready_cpu=True,
                    detected=("npu", "gpu", "cpu")):
    """One synthetic ``detect_devices``-shaped profile.

    ``ready_*`` is a VERIFIED runtime; ``detected`` is device presence. The
    two are deliberately independent, exactly like the frozen contract.
    """
    devices = []
    names = {"cpu": "System CPU", "gpu": "NVIDIA RTX 4070",
             "npu": "Hailo NPU (/dev/hailo0)"}
    for key in ("cpu", "gpu", "npu"):
        devices.append({"id": key, "name": names[key],
                        "detected": key in detected,
                        "runtime_ready": key == "cpu"})
    return {"devices": devices,
            "speech": {"engine": "whisper.cpp CLI",
                       "ready_cpu": ready_cpu,
                       "ready_gpu": ready_gpu,
                       "ready_npu": ready_npu,
                       "npu_engine": ("hailo_whisper" if ready_npu else None),
                       "npu_model_path": "/models/ov" if ready_npu else None,
                       "gpu_model_path": "/models/turbo" if ready_gpu else None,
                       "gpu_engine": ("faster_whisper_managed"
                                      if ready_gpu else None)}}


def hat_hardware():
    """Synthetic state that passes every frozen HAT+ 2 gate."""
    return {"raspberry_pi_5": True, "ram_mib": 8000,
            "gpu": {"detected": False},
            "npu": {"devices": ["/dev/hailo0"],
                    "hailo_arch": "HAILO10H"}}


def hat_settings(configured=True):
    """Synthetic Hailo asset settings, configured or empty."""
    if not configured:
        return {}
    return {"hailo_encoder_hef": "/models/hef/encoder.hef",
            "hailo_decoder_hef": "/models/hef/decoder.hef",
            "hailo_npy_dir": "/models/hef/npy"}


# ---------------------------------------------------------------------------
# 1. Contract tests.
# ---------------------------------------------------------------------------
class FirmwareIdentityContractTests(unittest.TestCase):
    """The frozen firmware-identity parse, never confusing architectures."""

    def test_a_non_string_is_not_a_device_line(self):
        self.assertEqual(candidate.parse_architecture(None), "")
        self.assertEqual(candidate.parse_architecture(123), "")
        self.assertEqual(candidate.parse_architecture(
            b"Device Architecture: HAILO10H"), "")

    def test_the_hailo_10h_identity_is_normalized(self):
        self.assertEqual(candidate.parse_architecture(
            probe_line("HAILO-10H")), "HAILO10H")
        self.assertEqual(candidate.parse_architecture(
            probe_line("hailo_10h")), "HAILO10H")

    def test_a_other_hailo_family_identity_is_not_10h(self):
        self.assertEqual(candidate.parse_architecture(
            probe_line("HAILO-8L")), "HAILO8L")
        self.assertEqual(candidate.parse_architecture(
            probe_line("HAILO8")), "HAILO8")
        self.assertEqual(candidate.parse_architecture(
            probe_line("HAILO-10")), "HAILO10")

    def test_an_unrelated_line_is_not_a_device_identity(self):
        self.assertEqual(candidate.parse_architecture(
            "Device Architecture: CORAL"), "")


class ReadinessContractTests(unittest.TestCase):
    """The frozen Hailo readiness refusal table, in the frozen order."""

    def test_not_a_pi_5_is_refused_first(self):
        hardware = hat_hardware()
        hardware["raspberry_pi_5"] = False
        state = hailo_pi(hardware, hat_settings())
        self.assertFalse(state["ready"])
        self.assertEqual(state["reason"], "Requires Raspberry Pi 5")

    def test_a_missing_hailo_node_is_refused_before_the_firmware(self):
        hardware = hat_hardware()
        hardware["npu"]["devices"] = []
        state = hailo_pi(hardware, hat_settings())
        self.assertEqual(state["reason"],
                         "Hailo device missing; install AI HAT+ 2 and driver")

    def test_an_unverified_firmware_identity_is_refused(self):
        hardware = hat_hardware()
        hardware["npu"]["hailo_arch"] = "HAILO8L"
        state = hailo_pi(hardware, hat_settings())
        self.assertIn("Hailo-10H firmware identity not verified",
                      state["reason"])

    def test_an_uninspected_runtime_is_refused(self):
        state = hailo_pi(hat_hardware(), hat_settings(), runtime=False)
        self.assertIn("hailo_platform + hailo_apps not installed",
                      state["reason"])

    def test_uninspected_model_files_fail_closed_onto_the_asset_refusal(self):
        state = hailo_pi(hat_hardware(), hat_settings(), model_files=False)
        self.assertIn("Install Hailo-10H Whisper Base encoder/decoder",
                      state["reason"])

    def test_an_uninspected_asset_set_refuses_rather_than_claiming_ready(self):
        state = hailo_pi(hat_hardware(), hat_settings(), model_files=None)
        self.assertFalse(state["ready"])
        self.assertEqual(state["reason"], candidate.readiness(
            hat_settings(), hardware=hat_hardware(), runtime=True,
            model_files=False)["reason"])

    def test_ready_still_requires_a_real_inference_test(self):
        state = hailo_pi(hat_hardware(), hat_settings())
        self.assertTrue(state["ready"])
        self.assertIn("real inference test still required", state["reason"])

    def test_the_settings_are_never_inspected_here(self):
        # The frozen filesystem probe is not ported: `settings` is accepted
        # for call-shape parity only, so a nonsense mapping cannot crash it.
        state = candidate.readiness({"nonsense": object()},
                                    hardware=hat_hardware(), runtime=True,
                                    model_files=True)
        self.assertTrue(state["ready"])


class EnvironmentContractTests(unittest.TestCase):
    """The explicit model-path environment mapping, never inventing paths."""

    def test_only_configured_assets_are_mapped(self):
        values = candidate.environment(hat_settings())
        self.assertEqual(values, {
            "TIHULU_HAILO_ENCODER_HEF": "/models/hef/encoder.hef",
            "TIHULU_HAILO_DECODER_HEF": "/models/hef/decoder.hef",
            "TIHULU_HAILO_WHISPER_NPY_DIR": "/models/hef/npy"})

    def test_an_unconfigured_asset_is_not_defaulted(self):
        self.assertEqual(candidate.environment({}), {})
        self.assertEqual(candidate.environment(
            {"hailo_encoder_hef": "/a.hef"}), {
                "TIHULU_HAILO_ENCODER_HEF": "/a.hef"})

    def test_a_tilde_is_never_expanded_against_the_owner_home(self):
        values = candidate.environment(
            {"hailo_encoder_hef": "~/models/encoder.hef"})
        self.assertEqual(values["TIHULU_HAILO_ENCODER_HEF"],
                         "~/models/encoder.hef")
        self.assertNotIn(str(Path.home()), values["TIHULU_HAILO_ENCODER_HEF"])

    def test_the_mapped_names_are_the_frozen_environment_names(self):
        self.assertEqual(
            sorted(candidate.environment(hat_settings())),
            ["TIHULU_HAILO_DECODER_HEF", "TIHULU_HAILO_ENCODER_HEF",
             "TIHULU_HAILO_WHISPER_NPY_DIR"])


class LanguageAndBackendContractTests(unittest.TestCase):
    """The frozen language/backend validation pair."""

    def test_a_frozen_tokenizer_language_is_accepted(self):
        for language in ("en", "tr", "de", "ja"):
            self.assertEqual(candidate.validate_language(language), language)

    def test_an_unknown_language_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.validate_language("xx")
        self.assertIn("Not a language supported by the installed Whisper "
                      "tokenizer", str(caught.exception))

    def test_the_language_set_is_the_frozen_one(self):
        self.assertEqual(candidate.LANGUAGES[0], "en")
        self.assertEqual(candidate.LANGUAGES[-1], "yue")
        self.assertIn("tr", candidate.LANGUAGES)
        self.assertNotIn("auto", candidate.LANGUAGES)

    def test_an_unknown_backend_selection_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.choose_backend(profile_profile(), "tpu")
        self.assertEqual(str(caught.exception),
                         "Backend must be auto/cpu/gpu/npu")

    def test_auto_walks_only_verified_runtimes(self):
        # A detected NPU alone selects nothing: no runtime is verified at
        # all here, so the frozen "no compatible" refusal is the outcome.
        selected = candidate.choose_backend(
            profile_profile(ready_cpu=False, ready_gpu=False), "auto")
        self.assertEqual(selected["selected"], "cpu")
        self.assertFalse(selected["ready"])
        self.assertIn("No compatible installed speech executable/model",
                      selected["reason"])

    def test_a_verified_npu_wins_auto(self):
        selected = candidate.choose_backend(
            profile_profile(ready_npu=True), "auto")
        self.assertEqual(selected["selected"], "npu")
        self.assertTrue(selected["ready"])
        self.assertEqual(selected["detected_device"], "Hailo NPU (/dev/hailo0)")

    def test_a_verified_gpu_second_and_cpu_last(self):
        selected = candidate.choose_backend(
            profile_profile(ready_gpu=True), "auto")
        self.assertEqual(selected["selected"], "gpu")

    def test_an_explicit_selection_reports_ready_or_detected_only(self):
        selected = candidate.choose_backend(profile_profile(), "npu")
        self.assertEqual(selected["selected"], "npu")
        self.assertFalse(selected["ready"])
        self.assertEqual(selected["reason"],
                         "Selected hardware is detected only or model "
                         "runtime is missing")

    def test_the_frozen_caller_backend_tuple_is_wider(self):
        self.assertEqual(candidate.BACKENDS,
                         ("auto", "cpu", "gpu", "npu"))
        self.assertEqual(candidate.CAPTION_BACKENDS,
                         ("auto", "cpu", "gpu", "npu", "remote"))

    def test_the_request_pair_is_validated_in_the_frozen_order(self):
        self.assertEqual(
            candidate.requested_backend_choice("tr", "npu"), "npu")
        with self.assertRaises(ValueError) as language:
            candidate.requested_backend_choice("xx", "npu")
        self.assertIn("Unsupported transcription language",
                      str(language.exception))
        with self.assertRaises(RuntimeError) as disabled:
            candidate.requested_backend_choice("tr", "off")
        self.assertEqual(str(disabled.exception),
                         "Offline transcription disabled in Settings")
        with self.assertRaises(RuntimeError) as invalid:
            candidate.requested_backend_choice("tr", "tpu")
        self.assertEqual(str(invalid.exception),
                         "Invalid offline speech backend")

    def test_auto_is_a_speech_detection_mode_not_a_language_code(self):
        self.assertEqual(candidate.requested_backend_choice("auto"), "auto")


class ProfileGateContractTests(unittest.TestCase):
    """The frozen per-profile gate, including the HAT+ 2 Hailo checks."""

    def test_an_unknown_profile_is_refused(self):
        with self.assertRaises(ValueError) as caught:
            candidate.hardware_issue("telepathy", hat_hardware())
        self.assertEqual(str(caught.exception), "Unknown AI profile")

    def test_low_ram_is_refused(self):
        hardware = hat_hardware()
        hardware["ram_mib"] = 4096
        self.assertEqual(candidate.hardware_issue("pi5_hat2", hardware),
                         "System RAM below profile minimum")

    def test_a_cuda_profile_requires_a_verified_gpu(self):
        self.assertEqual(candidate.hardware_issue("performance", {}),
                         "A verified NVIDIA CUDA GPU is required")

    def test_low_vram_is_refused(self):
        self.assertEqual(candidate.hardware_issue(
            "performance", {"gpu": {"detected": True, "vram_mib": 8000}}),
            "NVIDIA VRAM below profile minimum")

    def test_a_pi5_preset_requires_pi5_hardware(self):
        hardware = hat_hardware()
        hardware["raspberry_pi_5"] = False
        self.assertIn("This mode is for Raspberry Pi 5 hardware",
                      candidate.hardware_issue("pi5", hardware))

    def test_a_device_node_alone_is_not_hailo_10h_compatibility(self):
        hardware = hat_hardware()
        hardware["npu"]["hailo_arch"] = "HAILO8L"
        self.assertEqual(candidate.hardware_issue("pi5_hat2", hardware),
                         "Hailo-10H not verified (hailortcli fw-control "
                         "identify)")

    def test_a_missing_node_is_preview_only(self):
        hardware = hat_hardware()
        hardware["npu"]["devices"] = []
        self.assertEqual(candidate.hardware_issue("pi5_hat2", hardware),
                         "Hailo device not detected; HAT+ 2 mode is "
                         "preview-only")

    def test_a_healthy_preset_passes_the_gate(self):
        self.assertIsNone(candidate.hardware_issue("pi5_hat2",
                                                   hat_hardware()))

    def test_the_profile_backends_and_minimums_are_the_frozen_ones(self):
        self.assertEqual(candidate.PROFILE_BACKENDS, {
            "pi5": "cpu", "pi5_hat2": "cpu", "normal": "cpu",
            "performance": "gpu", "experimental": "gpu"})
        self.assertEqual(candidate.PROFILE_MIN_RAM_MIB["pi5_hat2"], 6000)
        self.assertEqual(candidate.PROFILE_MIN_RAM_MIB["performance"], 16000)
        self.assertEqual(candidate.PROFILE_MIN_RAM_MIB["experimental"], 32000)
        self.assertEqual(candidate.PROFILE_MIN_VRAM_MIB["performance"], 12000)
        self.assertEqual(candidate.PROFILE_MIN_VRAM_MIB["experimental"], 24000)
        self.assertEqual(candidate.PROFILE_MIN_VRAM_MIB["pi5_hat2"], 0)

    def test_the_promotion_requires_the_hat_profile_and_readiness(self):
        self.assertEqual(candidate.profile_backend("pi5_hat2",
                                                   hailo_ready=False), "cpu")
        self.assertEqual(candidate.profile_backend("pi5_hat2",
                                                   hailo_ready=True), "npu")
        self.assertEqual(candidate.profile_backend("normal",
                                                   hailo_ready=True), "cpu")
        with self.assertRaises(ValueError):
            candidate.profile_backend("telepathy", hailo_ready=True)

    def test_the_npu_engine_is_never_named_for_a_device_node_alone(self):
        self.assertIsNone(candidate.npu_engine_name())
        self.assertEqual(candidate.npu_engine_name(hailo_ready=True),
                         "hailo_whisper")
        self.assertEqual(candidate.npu_engine_name(ov_ready=True),
                         "openvino_genai")
        self.assertEqual(candidate.npu_engine_name(ov_ready=True,
                                                 hailo_ready=True),
                         "hailo_whisper")

    def test_the_npu_device_row_distinguishes_a_configured_asset_set(self):
        row = candidate.npu_device_summary(["/dev/hailo0"], None,
                                           hailo_ready=True)
        self.assertEqual(row["id"], "npu")
        self.assertTrue(row["detected"])
        self.assertTrue(row["runtime_ready"])
        self.assertIn("inference not yet benchmarked", row["detail"])
        bare = candidate.npu_device_summary(["/dev/hailo0"], None)
        self.assertFalse(bare["runtime_ready"])
        self.assertIn("NPU device alone is insufficient", bare["detail"])
        self.assertEqual(candidate.npu_device_summary(
            [], None)["name"], "No NPU detected")

    def test_the_npu_device_list_is_sorted_and_capped_at_five(self):
        row = candidate.npu_device_summary(
            ["/dev/hailo%d" % index for index in (3, 1, 9, 7, 5, 2, 0)],
            None)
        self.assertEqual(row["name"], "Hailo NPU (/dev/hailo0, /dev/hailo1, "
                                      "/dev/hailo2, /dev/hailo3, /dev/hailo5)")

    def test_an_intel_npu_names_openvino(self):
        row = candidate.npu_device_summary([], "NPU", ov_ready=True)
        self.assertEqual(row["name"], "Intel OpenVINO NPU")


class NpuAsrRequestContractTests(unittest.TestCase):
    """The frozen NPU ASR request decision, including the language mode."""

    def test_a_cpu_selection_stays_on_the_cpu(self):
        request = candidate.NpuAsrRequest(
            language="tr", requested_backend="cpu",
            profile=profile_profile(), model="/models/ggml-small.bin")
        self.assertEqual(request.selected["selected"], "cpu")
        self.assertIsNone(request.npu_notice)

    def test_spoken_auto_on_an_unverified_npu_falls_back_with_the_notice(self):
        request = candidate.NpuAsrRequest(
            language="auto", requested_backend="npu",
            profile=profile_profile(ready_npu=True),
            settings={"active_profile": "pi5_hat2",
                      "hailo_cpu_fallback": True})
        self.assertEqual(request.selected["selected"], "cpu")
        self.assertIn("Spoken Auto detect uses Pi CPU fallback",
                      request.npu_notice)
        self.assertIn("set a language", request.npu_notice)

    def test_spoken_auto_on_an_unverified_npu_without_fallback_is_refused(self):
        with self.assertRaises(RuntimeError) as caught:
            candidate.NpuAsrRequest(
                language="auto", requested_backend="npu",
                profile=profile_profile(ready_npu=True))
        self.assertEqual(str(caught.exception),
                         "Selected NPU Whisper requires a known source "
                         "language")

    def test_a_known_language_keeps_the_npu(self):
        request = candidate.NpuAsrRequest(
            language="tr", requested_backend="npu",
            profile=profile_profile(ready_npu=True))
        self.assertEqual(request.selected["selected"], "npu")
        self.assertIsNone(request.npu_notice)

    def test_an_invalid_request_is_refused_before_any_selection(self):
        with self.assertRaises(ValueError):
            candidate.NpuAsrRequest(language="xx", requested_backend="npu",
                                    profile=profile_profile())

    def test_the_diagnostics_report_the_model_that_really_receives_audio(self):
        request = candidate.NpuAsrRequest(
            language="tr", requested_backend="gpu",
            profile=profile_profile(ready_gpu=True),
            model="/models/ggml-small.bin")
        reported = request.diagnostics()
        self.assertEqual(reported["backend"], "gpu")
        self.assertEqual(reported["model"], "turbo")
        self.assertEqual(reported["engine"], "faster_whisper_managed")
        self.assertTrue(reported["ready"])

    def test_the_diagnostics_name_the_npu_engine_for_the_npu(self):
        request = candidate.NpuAsrRequest(
            language="tr", requested_backend="npu",
            profile=profile_profile(ready_npu=True))
        self.assertEqual(request.diagnostics()["engine"], "hailo_whisper")
        self.assertEqual(request.diagnostics()["model"], "ov")

    def test_an_absent_model_is_reported_as_not_configured(self):
        request = candidate.NpuAsrRequest(
            language="tr", requested_backend="cpu",
            profile=profile_profile(), model="")
        self.assertEqual(request.diagnostics()["model"], "not configured")

    def test_a_fallback_request_carries_the_notice_in_diagnostics(self):
        request = candidate.NpuAsrRequest(
            language="auto", requested_backend="npu",
            profile=profile_profile(ready_npu=True),
            settings={"active_profile": "pi5_hat2",
                      "hailo_cpu_fallback": True})
        self.assertIn("npu_notice", request.diagnostics())

    def test_an_unready_selection_is_refused(self):
        request = candidate.NpuAsrRequest(
            language="tr", requested_backend="npu",
            profile=profile_profile())
        with self.assertRaises(RuntimeError) as caught:
            request.require_ready()
        self.assertEqual(str(caught.exception),
                         "Selected hardware is detected only or model "
                         "runtime is missing")

    def test_a_ready_selection_is_returned(self):
        request = candidate.NpuAsrRequest(
            language="tr", requested_backend="cpu",
            profile=profile_profile())
        self.assertTrue(request.require_ready()["ready"])

    def test_an_absent_cpu_model_is_refused(self):
        request = candidate.NpuAsrRequest(
            language="tr", requested_backend="cpu",
            profile=profile_profile(), model="")
        with self.assertRaises(RuntimeError) as caught:
            request.require_cpu_model()
        self.assertIn("CPU Whisper model missing", str(caught.exception))

    def test_a_present_cpu_model_is_accepted_without_statting_it(self):
        request = candidate.NpuAsrRequest(
            language="tr", requested_backend="cpu",
            profile=profile_profile(), model="/nonexistent/model.bin")
        self.assertIsNone(request.require_cpu_model())

    def test_nothing_falls_back_unless_the_owner_selected_it(self):
        for settings in ({}, {"active_profile": "normal"},
                         {"active_profile": "pi5_hat2",
                          "hailo_cpu_fallback": False}):
            request = candidate.NpuAsrRequest(
                language="tr", requested_backend="npu",
                profile=profile_profile(ready_npu=True), settings=settings)
            self.assertIsNone(request.cpu_fallback("NPU decode failed"))

    def test_the_cpu_fallback_refuses_when_even_the_cpu_is_unready(self):
        request = candidate.NpuAsrRequest(
            language="tr", requested_backend="npu",
            profile=profile_profile(ready_npu=True, ready_cpu=False),
            settings={"active_profile": "pi5_hat2",
                      "hailo_cpu_fallback": True})
        with self.assertRaises(RuntimeError) as caught:
            request.cpu_fallback("NPU decode failed")
        self.assertIn("Whisper Tiny CPU fallback is unavailable",
                      str(caught.exception))

    def test_the_cpu_fallback_records_the_frozen_payload(self):
        request = candidate.NpuAsrRequest(
            language="tr", requested_backend="npu",
            profile=profile_profile(ready_npu=True),
            settings={"active_profile": "pi5_hat2",
                      "hailo_cpu_fallback": True},
            model="/models/ggml-tiny.bin")
        fallback = request.cpu_fallback("hailo runtime exploded")
        self.assertEqual(fallback["npu_fallback"], "Whisper Tiny CPU")
        self.assertEqual(fallback["backend"], "cpu")
        self.assertEqual(fallback["engine"], "whisper.cpp CPU fallback")
        self.assertEqual(fallback["model"], "ggml-tiny.bin")
        self.assertIn("hailo runtime exploded", fallback["npu_error"])
        self.assertTrue(fallback["cpu"]["ready"])


class ActivationPlanContractTests(unittest.TestCase):
    """The frozen activation plan fails closed before any backend choice."""

    def test_a_hardware_issue_fails_closed(self):
        hardware = hat_hardware()
        hardware["npu"]["hailo_arch"] = "HAILO8L"
        plan = candidate.NpuBackendPlan(hardware=hardware, runtime=True,
                                        settings=hat_settings())
        with self.assertRaises(RuntimeError) as caught:
            plan.activate()
        self.assertIn("Hailo-10H not verified", str(caught.exception))

    def test_an_unready_state_stays_on_the_profile_cpu_backend(self):
        plan = candidate.NpuBackendPlan(
            hardware=hat_hardware(), runtime=True,
            settings=hat_settings(), model_files=False)
        self.assertFalse(plan.hailo_ready())
        self.assertEqual(plan.backend(), "cpu")
        self.assertEqual(plan.activate()["backend"], "cpu")

    def test_a_ready_state_promotes_speech_to_the_npu(self):
        plan = candidate.NpuBackendPlan(
            hardware=hat_hardware(), runtime=True, settings=hat_settings(),
            model_files=True)
        self.assertTrue(plan.hailo_ready())
        self.assertEqual(plan.backend(), "npu")
        patch = plan.activate()
        self.assertEqual(patch["active_profile"], "pi5_hat2")
        self.assertTrue(patch["asr_enabled"])
        self.assertTrue(patch["translation_enabled"])
        self.assertEqual(patch["pi_cpu_threads"], 3)
        self.assertEqual(patch["translation_model"], "argos")

    def test_a_missing_runtime_is_not_promoted(self):
        plan = candidate.NpuBackendPlan(
            hardware=hat_hardware(), runtime=False, settings=hat_settings())
        self.assertFalse(plan.hailo_ready())
        self.assertEqual(plan.activate()["backend"], "cpu")

    def test_an_unverified_architecture_fails_closed_before_promotion(self):
        hardware = hat_hardware()
        hardware["npu"]["hailo_arch"] = ""
        plan = candidate.NpuBackendPlan(hardware=hardware, runtime=True,
                                        settings=hat_settings())
        self.assertFalse(plan.hailo_ready())
        self.assertEqual(plan.backend(), "cpu")
        # The per-profile gate refuses an unverified firmware identity
        # outright, so the plan never even reaches the promotion.
        with self.assertRaises(RuntimeError) as caught:
            plan.activate()
        self.assertIn("Hailo-10H not verified", str(caught.exception))


# ---------------------------------------------------------------------------
# 2. Parity tests: the same synthetic input to frozen blob and candidate.
# ---------------------------------------------------------------------------
@skip_unless_frozen
class FrozenIdentityParityTests(unittest.TestCase):
    """pi_hailo.parse_architecture, line for line."""

    def test_the_same_probe_lines_yield_the_same_identity(self):
        frozen = FROZEN["modules"]["pi_hailo"]
        lines = [
            "", None, "Board Name: Hailo-8", "Device Architecture: HAILO10H",
            "Device Architecture: HAILO-10H", "device architecture: hailo_10h",
            "Device Architecture: HAILO-8L", "Device Architecture: HAILO8",
            "Device Architecture: HAILO-10", "Device Architecture: CORAL",
            "  Device Architecture : HAILO10H extra text",
            "Device Architecture:HAILO10H",
        ]
        for line in lines:
            self.assertEqual(candidate.parse_architecture(line),
                             frozen.parse_architecture(line), repr(line))

    def test_the_regex_is_anchored_to_the_frozen_one(self):
        frozen = FROZEN["modules"]["pi_hailo"]
        rng = random.Random(3)
        alphabet = " :;-HAILO0189abcxyz"
        for _ in range(200):
            noise = "".join(rng.choice(alphabet)
                            for _ in range(rng.randint(0, 60)))
            for line in (noise, "Device Architecture:" + noise):
                self.assertEqual(candidate.parse_architecture(line),
                                 frozen.parse_architecture(line),
                                 repr(line))


@skip_unless_frozen
class FrozenReadinessParityTests(unittest.TestCase):
    """pi_hailo.readiness, refusal for refusal."""

    def test_every_gate_refusal_matches_the_frozen_one(self):
        frozen = FROZEN["modules"]["pi_hailo"]
        # The frozen `readiness` reaches its own ASSET gate through a real
        # filesystem check this suite never runs; every state that gets that
        # far therefore fails closed onto the same frozen asset refusal, so
        # the candidate is driven with `model_files=False` — the offline
        # outcome of the frozen check on synthetic paths.
        for pi5 in (True, False):
            for devices in ([], ["/dev/hailo0"]):
                for arch in ("HAILO10H", "HAILO8L", ""):
                    hardware = {"raspberry_pi_5": pi5,
                                "npu": {"devices": devices,
                                        "hailo_arch": arch}}
                    self.assertEqual(
                        candidate.readiness(hat_settings(),
                                            hardware=hardware,
                                            runtime=False,
                                            model_files=False),
                        frozen.readiness(hat_settings(), hardware=hardware,
                                         runtime=False),
                        hardware)


@skip_unless_frozen
class FrozenBackendParityTests(unittest.TestCase):
    """compute.choose_backend / validate_language / LANGUAGES."""

    def test_the_backend_choice_matches_on_randomized_state(self):
        frozen = FROZEN["modules"]["compute"]
        rng = random.Random(5)
        for _ in range(120):
            profile = profile_profile(
                ready_npu=rng.choice([True, False]),
                ready_gpu=rng.choice([True, False]),
                ready_cpu=rng.choice([True, False]),
                detected=tuple(key for key in ("npu", "gpu", "cpu")
                               if rng.choice([True, False])))
            for selection in candidate.BACKENDS:
                self.assertEqual(
                    candidate.choose_backend(profile, selection),
                    frozen.choose_backend(profile, selection),
                    (profile, selection))

    def test_a_detected_device_never_selects_itself(self):
        frozen = FROZEN["modules"]["compute"]
        profile = profile_profile(ready_npu=False, ready_gpu=False)
        for selection in candidate.BACKENDS:
            self.assertEqual(
                candidate.choose_backend(profile, selection),
                frozen.choose_backend(profile, selection), selection)

    def test_the_language_set_is_the_frozen_vocabulary(self):
        frozen = FROZEN["modules"]["compute"]
        self.assertEqual(candidate.LANGUAGES, frozen.LANGUAGES)
        self.assertEqual(candidate.BACKENDS, frozen.BACKENDS)

    def test_the_same_languages_are_refused_the_same_way(self):
        frozen = FROZEN["modules"]["compute"]
        for value in ("en", "tr", "auto", "xx", "", "EN", None, 7):
            for module in (candidate, frozen):
                if value in module.LANGUAGES:
                    self.assertEqual(module.validate_language(value),
                                     value)
                else:
                    with self.assertRaises(ValueError):
                        module.validate_language(value)


@skip_unless_frozen
class FrozenProfileParityTests(unittest.TestCase):
    """ai_profiles.hardware_issue and the frozen promotion."""

    def test_every_profile_gate_matches_the_frozen_one(self):
        frozen = FROZEN["modules"]["ai_profiles"]
        rng = random.Random(7)
        keys = list(candidate.PROFILE_BACKENDS)
        for _ in range(150):
            hardware = {
                "ram_mib": rng.choice([2048, 4096, 6000, 8000, 16000, 32000,
                                       None, "big"]),
                "gpu": rng.choice([
                    {}, {"detected": False},
                    {"detected": True,
                     "vram_mib": rng.choice(
                         [0, 4096, 8000, 12000, 24000, None, "12"])}]),
                "raspberry_pi_5": rng.choice([True, False]),
                "npu": rng.choice([
                    {}, {"devices": [], "hailo_arch": "HAILO10H"},
                    {"devices": ["/dev/hailo0"], "hailo_arch": "HAILO10H"},
                    {"devices": ["/dev/hailo0"], "hailo_arch": "HAILO8L"},
                    {"devices": ["/dev/hailo1"], "hailo_arch": ""},
                    {"devices": ["HAILO0"], "hailo_arch": "HAILO10H"}])}
            key = rng.choice(keys)
            self.assertEqual(candidate.hardware_issue(key, hardware),
                             frozen.hardware_issue(key, hardware),
                             (key, hardware))

    def test_the_promotion_matches_the_frozen_spec_backend(self):
        frozen = FROZEN["modules"]["ai_profiles"]
        for key, backend in candidate.PROFILE_BACKENDS.items():
            self.assertEqual(frozen.profile(key)["backend"], backend, key)
            self.assertEqual(frozen.profile(key)["translator"],
                             "argos" if key != "experimental" else "madlad")
        self.assertEqual(candidate.PROFILE_MIN_RAM_MIB, {
            key: frozen.profile(key)["min_ram_mib"]
            for key in candidate.PROFILE_BACKENDS})
        self.assertEqual(candidate.PROFILE_MIN_VRAM_MIB, {
            key: frozen.profile(key)["min_vram_mib"]
            for key in candidate.PROFILE_BACKENDS})

    def test_the_frozen_promotion_expression_is_quoted(self):
        frozen = FROZEN["modules"]["ai_profiles"]
        for key in ("pi5_hat2", "normal", "performance"):
            for hailo_ready in (True, False):
                promoted = ("npu" if key == "pi5_hat2" and hailo_ready
                            else frozen.profile(key)["backend"])
                self.assertEqual(
                    candidate.profile_backend(key,
                                              hailo_ready=hailo_ready),
                    promoted, (key, hailo_ready))


@skip_unless_frozen
class FrozenEnvironmentParityTests(unittest.TestCase):
    """pi_hailo.environment, path for path (minus the HOME expansion)."""

    def test_absolute_synthetic_paths_map_exactly(self):
        frozen = FROZEN["modules"]["pi_hailo"]
        settings = hat_settings()
        self.assertEqual(candidate.environment(settings),
                         frozen.environment(settings))
        self.assertEqual(candidate.environment({}),
                         frozen.environment({}))

    def test_only_configured_assets_are_mapped_in_both(self):
        frozen = FROZEN["modules"]["pi_hailo"]
        for settings in ({"hailo_encoder_hef": "/a.hef"},
                         {"hailo_npy_dir": "/npy"},
                         {"hailo_decoder_hef": "/d.hef",
                          "hailo_npy_dir": "/npy"},
                         {}):
            self.assertEqual(candidate.environment(settings),
                             frozen.environment(settings), settings)


@skip_unless_frozen
class FrozenCallerQuoteTests(unittest.TestCase):
    """Every verbatim frozen line the composition claims to mirror."""

    def test_the_quoted_lines_exist_in_their_frozen_blobs(self):
        for name, lines in FROZEN_LINES.items():
            text = FROZEN["texts"][name]
            for line in lines:
                self.assertIn(line, text, f"{name}: {line!r}")


# ---------------------------------------------------------------------------
# 3. Honesty tests.
# ---------------------------------------------------------------------------
class HonestyTests(unittest.TestCase):
    """Nothing is inferred, probed or silently degraded."""

    def test_the_candidate_imports_the_standard_library_only(self):
        allowed = {"__future__", "re", "pathlib"}
        tree = ast.parse(Path(candidate.__file__).read_text(
            encoding="utf-8"))
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0]
                                for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertTrue(imported <= allowed, imported - allowed)

    def test_the_candidate_never_depends_on_the_protected_snapshot(self):
        source = Path(candidate.__file__).read_text(encoding="utf-8")
        lines = source.splitlines()
        # Executable statements only, and lines that NAME what this surface
        # never starts (hailortcli, find_spec) — the frozen refusal strings
        # and the docstring prose — are honesty statements, not dependencies.
        code = "\n".join(
            line for line in lines
            if not line.lstrip().startswith(("*", "#"))
            and "``" not in line
            and "hailortcli" not in line
            and "Hailo-10H" not in line)
        for marker in ("installed-package", "git cat-file", "importlib",
                       "os.system", "urllib", "requests", "subprocess"):
            self.assertNotIn(marker, code, marker)
        self.assertNotIn("source/installed-package",
                         candidate.__file__.replace("\\", "/"))

    def test_no_runtime_process_or_probe_object_exists_in_the_module(self):
        for name in dir(candidate):
            self.assertFalse(name.startswith("subprocess"), name)

    def test_a_device_node_alone_never_proves_hailo_10h_compatibility(self):
        hardware = hat_hardware()
        hardware["npu"]["hailo_arch"] = ""
        plan = candidate.NpuBackendPlan(hardware=hardware, runtime=True,
                                        settings=hat_settings())
        self.assertFalse(plan.hailo_ready())
        self.assertEqual(plan.backend(), "cpu")

    def test_a_ready_state_never_means_tested_speech_inference(self):
        state = hailo_pi(hat_hardware(), hat_settings())
        self.assertTrue(state["ready"])
        self.assertIn("still required", state["reason"])

    def test_the_absence_of_assets_is_a_refusal_not_a_default(self):
        self.assertEqual(candidate.environment({}), {})
        # A caller-supplied path is passed through verbatim: nothing is
        # defaulted, completed or redirected behind the caller's back.
        mapped = candidate.environment({"hailo_encoder_hef": "~/whisper.hef"})
        self.assertEqual(list(mapped),
                         ["TIHULU_HAILO_ENCODER_HEF"])
        self.assertEqual(mapped["TIHULU_HAILO_ENCODER_HEF"], "~/whisper.hef")

    def test_a_fallback_request_reports_the_cpu_backend_it_must_use(self):
        request = candidate.NpuAsrRequest(
            language="auto", requested_backend="npu",
            profile=profile_profile(ready_npu=True),
            settings={"active_profile": "pi5_hat2",
                      "hailo_cpu_fallback": True})
        self.assertEqual(request.selected["selected"], "cpu")
        self.assertEqual(request.diagnostics()["backend"], "cpu")
        self.assertIn("npu_notice", request.diagnostics())


if __name__ == "__main__":
    unittest.main()