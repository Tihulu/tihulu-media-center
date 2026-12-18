#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``asr.singing`` candidate surface.

Synthetic input ONLY: no audio, PCM file, ffmpeg process, Whisper model, GPU,
Qt, HOME, network, installation or owner data is read, started or required.
Every preference and request is a plain local boolean, dict or object built
in-process.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of each preserved
   contract (the ASR-input-only dialogue filter fragment, the bounded VAD
   choice set and the caller-side decode-variant derivation), asserted
   directly on synthetic flags and requests.
2. **Parity tests** — the SAME synthetic flags and requests are fed to the
   SHIPPED candidate (``portable/analysis/singing.py``) and to the FROZEN
   baseline blob (``7821769…``, read read-only through a bounded
   ``git cat-file`` and imported from a test-owned temp file), and every
   observable output must match exactly: the filter fragment, the complete
   VAD settings dict, the derived priority, the diagnostics pair, and the
   refusal type and message for non-boolean preferences. The frozen CALLER
   splices (``captions.py`` and ``cuda_faster_whisper.py`` at the same
   frozen ref) are quoted verbatim from their blobs to prove the
   composition is the frozen wiring, not a redesign.
3. **Honesty tests** — nothing is invented, downloaded or separated: the
   filter string is the frozen constant object, music mode is a real VAD
   off (not a relaxed threshold), the caller's request is never modified,
   and the module imports the standard library only.

The frozen blobs are the parity reference, never a runtime dependency of
the candidate: the candidate module imports the standard library only.
"""
from __future__ import annotations

import importlib.util
import json
import random
import subprocess
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_singing.py, so the worktree root is
# exactly one directory above this one. It is VERIFIED against git below:
# the frozen blobs must come from THIS worktree's object store, never from a
# parent repository a wrong path could silently resolve to.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import singing as candidate  # noqa: E402

FROZEN_REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
FROZEN_BLOBS = {
    "speech_focus": "source/installed-package/tv_center/speech_focus.py",
}
# The frozen CALLERS whose splice wiring the composition mirrors. They are
# read (bounded, read-only) so the quotes below can be verified verbatim.
FROZEN_CALLERS = {
    "captions": "source/installed-package/tv_center/captions.py",
    "cuda_faster_whisper": "source/installed-package/tv_center/cuda_faster_whisper.py",
}
BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 1024 * 1024

# The frozen CPU-path diagnostics note, quoted from captions.py at the
# frozen ref (verified verbatim against the captured blob below).
FROZEN_NOTE = ("Gentle dialogue-band ASR conditioning; TV audio unchanged. "
               "This is not music/source separation.")

# Verbatim lines of the frozen callers, quoted so the composition cannot
# silently drift from the wiring it claims to mirror.
FROZEN_CALLER_QUOTES = {
    "captions": (
        "focus_filter = ffmpeg_audio_filter(",
        "speech_priority=speech_priority, "
        "music_transcription=music_transcription)",
        'diagnostics["speech_priority"] = bool(focus_filter)',
        '"Gentle dialogue-band ASR conditioning; TV audio unchanged. "',
        '"This is not music/source separation." if focus_filter else None)',
    ),
    "cuda_faster_whisper": (
        'dialogue_priority = (bool(request.get("speech_priority")) and',
        'not bool(request.get("music_mode")))',
        "vad = whisper_vad_settings(",
        "speech_priority=dialogue_priority,",
        'music_transcription=bool(request.get("music_mode")))',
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
        callers = {name: _frozen_source(path).decode("utf-8", "replace")
                   for name, path in FROZEN_CALLERS.items()}
    except (OSError, ValueError, ImportError, SyntaxError):
        return None
    if any(module is None for module in modules.values()):
        return None
    if any(text is None for text in callers.values()):
        return None
    return {"modules": modules, "callers": callers}


FROZEN = _load_frozen_baseline()
FROZEN_READY = FROZEN is not None


def request(mapping):
    """One caller-supplied synthetic decode request (mapping shape)."""
    return dict(mapping)


def variant(request_like):
    """One candidate decode variant driven by a synthetic request."""
    return candidate.ASRDecodeVariant(request_like)


# The frozen VAD profiles, asserted as literals so a silent re-tune of the
# candidate cannot hide behind the frozen blob comparison.
VAD_DISABLED = {"vad_filter": False, "vad_parameters": None}
VAD_PRIORITY = {"vad_filter": True,
                "vad_parameters": {
                    "threshold": 0.35,
                    "min_speech_duration_ms": 230,
                    "min_silence_duration_ms": 450,
                    "speech_pad_ms": 200}}
VAD_DEFAULT = {"vad_filter": True,
               "vad_parameters": {
                   "threshold": 0.52,
                   "min_speech_duration_ms": 350,
                   "min_silence_duration_ms": 450,
                   "speech_pad_ms": 180}}


class FrozenAudioFilterContractTests(unittest.TestCase):
    """The frozen ASR-input-only conditioning fragment, on synthetic flags."""

    def test_default_flags_send_no_filter_argument(self):
        self.assertEqual(candidate.ffmpeg_audio_filter(), ())
        self.assertNotIn("-af", candidate.ffmpeg_audio_filter(
            speech_priority=False, music_transcription=False))

    def test_speech_priority_splices_the_frozen_dialogue_filter(self):
        fragment = candidate.ffmpeg_audio_filter(speech_priority=True)
        self.assertEqual(fragment, ("-af", candidate.DIALOGUE_FILTER))
        self.assertIs(fragment[1], candidate.DIALOGUE_FILTER)

    def test_music_transcription_sends_no_filter(self):
        self.assertEqual(candidate.ffmpeg_audio_filter(music_transcription=True),
                         ())

    def test_singing_and_dialogue_together_keep_the_singing_behaviour(self):
        # Singing mode and dialogue mode are different: a caller attempting
        # both gets the existing singing behavior, not a silent model change.
        self.assertEqual(
            candidate.ffmpeg_audio_filter(speech_priority=True,
                                          music_transcription=True), ())

    def test_non_boolean_preferences_are_refused_with_the_frozen_message(self):
        refusal = "Speech focus and singing preferences must be booleans"
        for value in (None, 0, 1, "", "yes", [], {}, 0.0, 1.0):
            for keyword in ("speech_priority", "music_transcription"):
                with self.subTest(value=repr(value), keyword=keyword):
                    with self.assertRaises(ValueError) as raised:
                        candidate.ffmpeg_audio_filter(**{keyword: value})
                    self.assertEqual(str(raised.exception), refusal)

    def test_flags_are_keyword_only(self):
        with self.assertRaises(TypeError):
            candidate.ffmpeg_audio_filter(True)
        with self.assertRaises(TypeError):
            candidate.whisper_vad_settings(True)

    def test_the_fragment_is_never_a_modified_filter(self):
        for speech_priority, music_transcription in product((False, True),
                                                            repeat=2):
            fragment = candidate.ffmpeg_audio_filter(
                speech_priority=speech_priority,
                music_transcription=music_transcription)
            self.assertIn(fragment, ((), ("-af", candidate.DIALOGUE_FILTER)))


class FrozenVadSettingsContractTests(unittest.TestCase):
    """The frozen bounded VAD choice set, on synthetic flags."""

    def test_default_vad_profile_is_the_untouched_one(self):
        self.assertEqual(candidate.whisper_vad_settings(), VAD_DEFAULT)

    def test_speech_priority_tightens_every_bound(self):
        settings = candidate.whisper_vad_settings(speech_priority=True)
        self.assertEqual(settings, VAD_PRIORITY)
        priority = settings["vad_parameters"]
        default = VAD_DEFAULT["vad_parameters"]
        self.assertLess(priority["threshold"], default["threshold"])
        self.assertLess(priority["min_speech_duration_ms"],
                        default["min_speech_duration_ms"])
        self.assertGreater(priority["speech_pad_ms"],
                           default["speech_pad_ms"])
        # The frozen silence bound is shared by the dialogue profiles.
        self.assertEqual(priority["min_silence_duration_ms"],
                         default["min_silence_duration_ms"])

    def test_music_mode_disables_the_vad_filter_outright(self):
        settings = candidate.whisper_vad_settings(music_transcription=True)
        self.assertEqual(settings, VAD_DISABLED)
        self.assertIsNone(settings["vad_parameters"])

    def test_the_vad_choice_set_is_bounded_to_three_profiles(self):
        profiles = []
        for speech_priority, music_transcription in product((False, True),
                                                            repeat=2):
            profiles.append(candidate.whisper_vad_settings(
                speech_priority=speech_priority,
                music_transcription=music_transcription))
        self.assertEqual(len({json.dumps(p, sort_keys=True)
                              for p in profiles}), 3)
        for profile in profiles:
            self.assertIn(profile, (VAD_DEFAULT, VAD_PRIORITY, VAD_DISABLED))

    def test_non_boolean_flags_are_not_validated_here(self):
        # The frozen VAD function has no boolean guard: its truthiness
        # behaviour is part of the preserved contract, deliberately unlike
        # the filter function above.
        self.assertEqual(candidate.whisper_vad_settings(speech_priority="yes"),
                         VAD_PRIORITY)
        self.assertEqual(candidate.whisper_vad_settings(
            music_transcription=1), VAD_DISABLED)
        self.assertEqual(candidate.whisper_vad_settings(speech_priority=0),
                         VAD_DEFAULT)


class ASRDecodeVariantContractTests(unittest.TestCase):
    """The frozen caller-side derivation, on synthetic requests."""

    def test_default_request_decodes_without_conditioning(self):
        chosen = variant(request({}))
        self.assertFalse(chosen.dialogue_priority())
        self.assertFalse(chosen.music_transcription())
        self.assertEqual(chosen.vad_settings(), VAD_DEFAULT)
        self.assertEqual(chosen.cpu_audio_filter(), ())
        self.assertEqual(chosen.diagnostics(),
                         {"speech_priority": False,
                          "speech_priority_note": None})

    def test_speech_priority_request_derives_priority_and_a_filter(self):
        chosen = variant(request({"speech_priority": True}))
        self.assertTrue(chosen.dialogue_priority())
        self.assertFalse(chosen.music_transcription())
        self.assertEqual(chosen.vad_settings(), VAD_PRIORITY)
        self.assertEqual(chosen.cpu_audio_filter(),
                         ("-af", candidate.DIALOGUE_FILTER))
        self.assertEqual(chosen.diagnostics(),
                         {"speech_priority": True,
                          "speech_priority_note": candidate.CONDITIONING_NOTE})

    def test_music_mode_request_disables_both_conditionings(self):
        chosen = variant(request({"music_mode": True}))
        self.assertTrue(chosen.music_transcription())
        self.assertFalse(chosen.dialogue_priority())
        self.assertEqual(chosen.vad_settings(), VAD_DISABLED)
        self.assertEqual(chosen.cpu_audio_filter(), ())
        self.assertIsNone(chosen.diagnostics()["speech_priority_note"])

    def test_conflicting_request_keeps_the_singing_behaviour(self):
        chosen = variant(request({"speech_priority": True, "music_mode": True}))
        self.assertTrue(chosen.music_transcription())
        # The derived priority is never set together with music: the frozen
        # derivation exists so a caller attempting both cannot silently
        # change models.
        self.assertFalse(chosen.dialogue_priority())
        self.assertEqual(chosen.vad_settings(), VAD_DISABLED)
        self.assertEqual(chosen.cpu_audio_filter(), ())

    def test_non_boolean_request_flags_are_coerced_like_the_frozen_callers(self):
        spoken = variant(request({"speech_priority": "yes", "music_mode": ""}))
        self.assertTrue(spoken.dialogue_priority())
        self.assertFalse(spoken.music_transcription())
        self.assertEqual(spoken.cpu_audio_filter(),
                         ("-af", candidate.DIALOGUE_FILTER))
        silent = variant(request({"speech_priority": 0, "music_mode": "music"}))
        self.assertFalse(silent.dialogue_priority())
        self.assertTrue(silent.music_transcription())
        self.assertEqual(silent.vad_settings(), VAD_DISABLED)

    def test_missing_request_flags_default_to_off(self):
        chosen = variant(request({"unrelated": True}))
        self.assertFalse(chosen.dialogue_priority())
        self.assertFalse(chosen.music_transcription())
        self.assertEqual(chosen.vad_settings(), VAD_DEFAULT)

    def test_attribute_objects_are_the_same_lookup(self):
        flags = SimpleNamespace(speech_priority=True, music_mode=False)
        chosen = variant(flags)
        self.assertTrue(chosen.dialogue_priority())
        self.assertFalse(chosen.music_transcription())
        self.assertEqual(chosen.vad_settings(), VAD_PRIORITY)
        self.assertEqual(chosen.cpu_audio_filter(),
                         ("-af", candidate.DIALOGUE_FILTER))

    def test_priority_and_music_are_never_true_together(self):
        for speech_priority, music_mode in product((False, True), repeat=2):
            chosen = variant(request({"speech_priority": speech_priority,
                                      "music_mode": music_mode}))
            self.assertFalse(chosen.dialogue_priority()
                             and chosen.music_transcription())


@unittest.skipUnless(FROZEN_READY, "frozen baseline blob unavailable")
class FrozenBaselineParityTests(unittest.TestCase):
    """The candidate must behave EXACTLY like the frozen baseline.

    The same synthetic flags and requests run through the shipped candidate
    and through the frozen blob imported from ``7821769…``; every observable
    output is compared, including the refusal type and message. The frozen
    caller splices are reproduced from their own verbatim source lines. This
    is the mechanical form of "inspect baseline and preserve behaviour".
    """

    SEED = 20261206

    FLAG_VALUES = (False, True, None, 0, 1, "", "yes", "0", [], {}, 0.0, 1.0)

    REQUEST_POOL = [
        {},
        {"speech_priority": True},
        {"music_mode": True},
        {"speech_priority": True, "music_mode": True},
        {"speech_priority": False, "music_mode": False},
        {"speech_priority": "yes", "music_mode": ""},
        {"speech_priority": 0, "music_mode": "music"},
        {"speech_priority": None, "music_mode": None},
        {"speech_priority": 1, "music_mode": 0},
        {"music_mode": "0"},
        {"speech_priority": []},
        {"unrelated_flag": True},
    ]

    def setUp(self):
        if GIT_ROOT is None:
            raise unittest.SkipTest("git toplevel unavailable")
        if not ROOT_VERIFIED:
            self.fail(f"frozen blobs must come from {WORKTREE}, "
                      f"git reports toplevel {GIT_ROOT}")

    @property
    def frozen(self):
        return FROZEN["modules"]["speech_focus"]

    def assertPortParity(self, name, **flags):
        """One call, both implementations, identical outcomes only."""
        frozen_function = getattr(self.frozen, name)
        candidate_function = getattr(candidate, name)
        try:
            expected = frozen_function(**flags)
        except ValueError as refusal:
            with self.assertRaises(ValueError) as raised:
                candidate_function(**flags)
            self.assertEqual(str(raised.exception), str(refusal))
            return
        self.assertEqual(candidate_function(**flags), expected)

    def frozen_cuda_splice(self, request_like):
        """The frozen CUDA worker wiring, quoted from its blob."""
        dialogue_priority = (bool(request_like.get("speech_priority"))
                             and not bool(request_like.get("music_mode")))
        return (dialogue_priority,
                bool(request_like.get("music_mode")),
                self.frozen.whisper_vad_settings(
                    speech_priority=dialogue_priority,
                    music_transcription=bool(
                        request_like.get("music_mode"))))

    def frozen_cpu_splice(self, request_like):
        """The frozen CPU path wiring, quoted from its blob."""
        fragment = self.frozen.ffmpeg_audio_filter(
            speech_priority=bool(request_like.get("speech_priority")),
            music_transcription=bool(request_like.get("music_mode")))
        return fragment, {"speech_priority": bool(fragment),
                          "speech_priority_note": (FROZEN_NOTE if fragment
                                                   else None)}

    def test_the_frozen_anchor_blob_matches_the_worktree_file(self):
        anchor = next(iter(FROZEN_BLOBS.values()))
        listed = subprocess.run(
            ["git", "ls-tree", FROZEN_REF, anchor],
            cwd=str(WORKTREE), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=BLOB_PROBE_S)
        self.assertEqual(listed.returncode, 0)
        blob_hash = listed.stdout.decode("utf-8", "replace").split()[2]
        worktree = WORKTREE / anchor
        hashed = subprocess.run(
            ["git", "hash-object", str(worktree)],
            cwd=str(WORKTREE), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=BLOB_PROBE_S)
        self.assertEqual(hashed.returncode, 0)
        self.assertEqual(hashed.stdout.decode("utf-8", "replace").strip(),
                         blob_hash)

    def test_the_frozen_caller_splices_are_quoted_from_the_frozen_blobs(self):
        for name, quotes in FROZEN_CALLER_QUOTES.items():
            text = FROZEN["callers"][name]
            for quote in quotes:
                with self.subTest(caller=name, quote=quote):
                    self.assertIn(quote, text)

    def test_the_complete_frozen_surface_is_ported(self):
        public = {name for name in dir(self.frozen)
                  if not name.startswith("_")}
        self.assertEqual(public, {"DIALOGUE_FILTER", "ffmpeg_audio_filter",
                                  "whisper_vad_settings"})
        self.assertEqual(candidate.DIALOGUE_FILTER,
                         self.frozen.DIALOGUE_FILTER)

    def test_the_flag_matrix_is_reproduced_exactly(self):
        for speech_priority, music_transcription in product((False, True),
                                                            repeat=2):
            flags = {"speech_priority": speech_priority,
                     "music_transcription": music_transcription}
            with self.subTest(**flags):
                self.assertPortParity("ffmpeg_audio_filter", **flags)
                self.assertPortParity("whisper_vad_settings", **flags)

    def test_non_boolean_flags_behave_exactly_like_the_frozen_anchor(self):
        combinations = list(product(self.FLAG_VALUES, repeat=2))
        for speech_priority, music_transcription in combinations:
            flags = {"speech_priority": speech_priority,
                     "music_transcription": music_transcription}
            with self.subTest(speech_priority=repr(speech_priority),
                              music_transcription=repr(music_transcription)):
                self.assertPortParity("ffmpeg_audio_filter", **flags)
                self.assertPortParity("whisper_vad_settings", **flags)

    def test_positional_calls_are_refused_like_the_frozen_anchor(self):
        for name in ("ffmpeg_audio_filter", "whisper_vad_settings"):
            with self.subTest(function=name):
                with self.assertRaises(TypeError):
                    getattr(candidate, name)(True)
                with self.assertRaises(TypeError):
                    getattr(self.frozen, name)(True)

    def test_the_frozen_cuda_splice_is_reproduced(self):
        for request_like in self.REQUEST_POOL:
            with self.subTest(request=request_like):
                expected_priority, expected_music, expected_vad = \
                    self.frozen_cuda_splice(request_like)
                chosen = variant(request(request_like))
                self.assertEqual(chosen.dialogue_priority(),
                                 expected_priority)
                self.assertEqual(chosen.music_transcription(),
                                 expected_music)
                self.assertEqual(chosen.vad_settings(), expected_vad)

    def test_the_frozen_cpu_splice_is_reproduced(self):
        for request_like in self.REQUEST_POOL:
            with self.subTest(request=request_like):
                expected_fragment, expected_diagnostics = \
                    self.frozen_cpu_splice(request_like)
                chosen = variant(request(request_like))
                self.assertEqual(chosen.cpu_audio_filter(),
                                 expected_fragment)
                self.assertEqual(chosen.diagnostics(),
                                 expected_diagnostics)

    def test_randomized_request_parity(self):
        rng = random.Random(self.SEED)
        for case in range(200):
            request_like = {
                key: rng.choice(self.FLAG_VALUES)
                for key in ("speech_priority", "music_mode")
                if rng.random() < 0.8}
            if rng.random() < 0.2:
                request_like["unrelated"] = rng.choice(self.FLAG_VALUES)
            with self.subTest(case=case):
                expected_priority, expected_music, expected_vad = \
                    self.frozen_cuda_splice(request_like)
                expected_fragment, expected_diagnostics = \
                    self.frozen_cpu_splice(request_like)
                chosen = variant(request(request_like))
                self.assertEqual(chosen.dialogue_priority(),
                                 expected_priority)
                self.assertEqual(chosen.music_transcription(),
                                 expected_music)
                self.assertEqual(chosen.vad_settings(), expected_vad)
                self.assertEqual(chosen.cpu_audio_filter(),
                                 expected_fragment)
                self.assertEqual(chosen.diagnostics(),
                                 expected_diagnostics)


class HonestyTests(unittest.TestCase):
    """Nothing is invented, downloaded, separated or silently modified."""

    def source(self):
        return (HERE / "singing.py").read_text(encoding="utf-8")

    def test_the_module_imports_only_the_standard_library(self):
        import ast
        tree = ast.parse(self.source())
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0]
                                for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add((node.module or "").split(".")[0])
        self.assertLessEqual(imported, {"__future__"})

    def test_the_module_never_reads_files_or_starts_processes(self):
        import ast
        tree = ast.parse(self.source())
        forbidden = {"open", "eval", "exec", "compile", "__import__",
                     "system", "popen", "urlopen", "check_output", "run",
                     "check_call"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "id", None)
                if name is None:
                    name = getattr(node.func, "attr", None)
                self.assertNotIn(name, forbidden)

    def test_the_candidate_adds_only_the_documented_composition(self):
        public = {name for name in dir(candidate)
                  if not name.startswith("_")}
        # `annotations` is the binding created by the module's
        # `from __future__ import annotations`, not part of the surface.
        public.discard("annotations")
        self.assertEqual(public, {"DIALOGUE_FILTER", "CONDITIONING_NOTE",
                                  "ffmpeg_audio_filter",
                                  "whisper_vad_settings",
                                  "ASRDecodeVariant"})

    def test_the_conditioning_note_is_the_frozen_one(self):
        self.assertEqual(candidate.CONDITIONING_NOTE, FROZEN_NOTE)
        self.assertIn("not music/source separation",
                      candidate.CONDITIONING_NOTE)
        # The note never accompanies a decode without a filter: no honest
        # conditioning claim is made where nothing was conditioned.
        self.assertIsNone(candidate.ASRDecodeVariant(
            {"music_mode": True}).diagnostics()["speech_priority_note"])

    def test_the_fragment_is_always_the_frozen_constant_object(self):
        for speech_priority, music_transcription in product((False, True),
                                                            repeat=2):
            fragment = candidate.ffmpeg_audio_filter(
                speech_priority=speech_priority,
                music_transcription=music_transcription)
            if fragment:
                self.assertIs(fragment[1], candidate.DIALOGUE_FILTER)
            else:
                self.assertEqual(fragment, ())

    def test_music_mode_is_a_real_off_not_a_threshold_tweak(self):
        settings = candidate.whisper_vad_settings(music_transcription=True)
        self.assertEqual(settings["vad_filter"], False)
        self.assertIsNone(settings["vad_parameters"])
        self.assertNotIn("threshold", settings)

    def test_each_call_returns_fresh_unshared_settings(self):
        first = candidate.whisper_vad_settings(speech_priority=True)
        first["vad_parameters"]["threshold"] = 9.9
        first["vad_filter"] = "tampered"
        second = candidate.whisper_vad_settings(speech_priority=True)
        self.assertEqual(second, VAD_PRIORITY)
        # The returned payloads stay plain, JSON-serialisable data for the
        # caller to splice into its own transcribe call.
        json.dumps(second)
        json.dumps(candidate.ffmpeg_audio_filter(speech_priority=True))

    def test_the_callers_request_is_never_modified(self):
        as_mapping = {"speech_priority": True, "music_mode": True}
        snapshot = dict(as_mapping)
        chosen = variant(as_mapping)
        chosen.dialogue_priority()
        chosen.music_transcription()
        chosen.vad_settings()
        chosen.cpu_audio_filter()
        chosen.diagnostics()
        self.assertEqual(as_mapping, snapshot)
        as_object = SimpleNamespace(speech_priority="yes", music_mode="")
        before = (as_object.speech_priority, as_object.music_mode)
        chosen = variant(as_object)
        chosen.vad_settings()
        chosen.cpu_audio_filter()
        chosen.diagnostics()
        self.assertEqual((as_object.speech_priority, as_object.music_mode),
                         before)

    def test_no_second_model_or_download_is_ever_required(self):
        source = self.source()
        for claim in ("WhisperModel", "model_dir", "url", "http",
                      "download_url"):
            self.assertNotIn(claim, source)


if __name__ == "__main__":
    unittest.main()