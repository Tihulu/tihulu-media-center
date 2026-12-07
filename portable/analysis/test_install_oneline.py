#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Focused offline tests for the ``install.oneline`` candidate surface.

Synthetic input ONLY: no bash, no sudo, no apt-get, no dpkg, no cmake, no
git, no mkdir/cp/ln/chmod, no filesystem, no network, no clock, no HOME
read and no install is started or required: an os-release payload is a
plain mapping, a version/SHA is a plain string, an EUID is a plain
integer, an environment is a plain mapping, a refusal is a plain sentence
and an exit decision is a plain integer.

The owner authorized this row as an OFFLINE decision-surface port only:
the ported module decides, it never installs, and these tests prove that.

Three layers, in order:

1. **Contract tests** — the documented frozen behaviour of every preserved
   decision on synthetic input: the platform guards and the exit mapping,
   the argument gate (the only exit-2 decision), the dependency plan, the
   target/permission plans, the coexistence guards, the build-environment
   decision, the version/SHA/SQL/sidecar pins, the build-failure and logo
   decisions, the launcher decisions (first-argument-only case semantics,
   the shift, the VLC profiles, the autoplay opt-in) and the AI/DAB/final
   decisions.
2. **Parity tests** — the frozen anchor is a BASH installer, so it cannot
   be executed here: every quoted sentence, constant and heredoc body is
   asserted VERBATIM present (byte-contained) in the sha1-verified blob,
   the guard ORDER is verified positionally inside the frozen script, the
   exit-code mapping is read from the frozen ``exit`` statements, and the
   frozen conditionals are re-checked as text against the ported halves.
   Limitation: the frozen execution halves (apt/dpkg/cmake/git outcomes,
   real uname/os-release reads, filesystem side effects) are quoted,
   never executed — stated here instead of being papered over.
3. **Honesty tests** — nothing is invented or executed: standard-library
   imports only, no shell/package-manager/filesystem/network/HOME/clock
   API, no runtime dependency on the protected snapshot, the frozen
   dollar holes stay text, and the module never claims an installation
   happened.
"""
from __future__ import annotations

import ast
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
# This file is portable/analysis/test_install_oneline.py, so the worktree
# root is exactly one directory above this one. It is VERIFIED against git
# below: the frozen blob must come from THIS worktree's object store.
WORKTREE = HERE.parents[1]
sys.path.insert(0, str(HERE))

import install_oneline as candidate  # noqa: E402

REF = "7821769eb7aed576dd426ec18ffce3696d93a00d"
INSTALL_PATH = candidate.FROZEN_INSTALL_PATH
INSTALL_BLOB = candidate.FROZEN_INSTALL_BLOB
WELLE_PATH = candidate.FROZEN_WELLE_PATH
WELLE_BLOB = candidate.FROZEN_WELLE_BLOB
BLOB_LIMIT = 4_000_000


def _git_bytes(path, ref=REF):
    """Read one frozen blob read-only, bounded, from THIS worktree."""
    top = subprocess.run(["git", "-C", str(WORKTREE), "rev-parse",
                          "--show-toplevel"],
                         capture_output=True, timeout=60, check=True)
    if top.stdout.decode().strip() != str(WORKTREE):
        raise AssertionError("test must run inside the verified worktree")
    out = subprocess.run(["git", "-C", str(WORKTREE), "cat-file", "blob",
                          "{}:{}".format(ref, path)],
                         capture_output=True, timeout=60)
    if out.returncode:
        raise AssertionError("frozen blob missing: {}:{}".format(ref, path))
    if len(out.stdout) > BLOB_LIMIT:
        raise AssertionError("frozen blob unexpectedly large")
    return out.stdout


def _git_text(path, ref=REF):
    return _git_bytes(path, ref).decode("utf-8")


def _tree_blob_id(path, ref=REF):
    out = subprocess.run(["git", "-C", str(WORKTREE), "rev-parse",
                          "{}:{}".format(ref, path)],
                         capture_output=True, timeout=60)
    if out.returncode:
        raise AssertionError("no such path in the frozen tree: " + path)
    return out.stdout.decode().strip()


def _norm(text):
    """Collapse whitespace so wrapped prose still matches verbatim."""
    return re.sub(r"\s+", " ", text).strip()


class BlobAnchorTests(unittest.TestCase):
    """The frozen blobs, and the cited blob ids, are this worktree's."""

    def test_blob_ids_match(self):
        self.assertEqual(_tree_blob_id(INSTALL_PATH), INSTALL_BLOB)
        self.assertEqual(_tree_blob_id(WELLE_PATH), WELLE_BLOB)

    def test_header_and_strict_mode_are_verbatim(self):
        text = _git_text(INSTALL_PATH)
        self.assertIn(candidate.INSTALL_HEADER, text)
        self.assertIn(candidate.FROZEN_STRICT_MODE, text)

    def test_refusal_sentences_are_verbatim(self):
        text = _git_text(INSTALL_PATH)
        for sentence in (
                candidate.PLATFORM_REFUSAL, candidate.DISTRO_REFUSAL,
                candidate.ROOT_REFUSAL, candidate.USAGE_REFUSAL,
                candidate.BUILD_BANNER, candidate.PRESERVATION_BANNER,
                candidate.ANALOG_SENTENCE, candidate.MIGRATION_SENTENCE,
                candidate.CONDA_SENTENCE, candidate.SQL_FIX_REFUSAL,
                candidate.SQL_FIX_VERIFIED_SENTENCE,
                candidate.LAUNCHER_WITHHELD_SENTENCE,
                candidate.LOGO_REGULAR_REFUSAL, candidate.LOGO_PNG_REFUSAL,
                candidate.LEGACY_ICON_KEPT_SENTENCE,
                candidate.LEGACY_ICON_HINT, candidate.DAB_SENTENCE,
                candidate.FINAL_MESSAGE_OPEN, candidate.FINAL_MESSAGE_AI,
                candidate.FINAL_MESSAGE_SOURCE, candidate.FINAL_MESSAGE_SDR,
                candidate.FINAL_MESSAGE_DAB):
            self.assertIn(sentence, text, sentence)

    def test_interpolating_refusals_keep_their_holes(self):
        text = _git_text(INSTALL_PATH)
        self.assertIn(_norm("Unexpected upstream revision: $CURRENT_SHA "
                            "(expected $UPSTREAM_SHA)"), _norm(text))
        self.assertIn(_norm("CMake configuration failed; see "
                            "$LOGDIR/configure.log"), _norm(text))
        self.assertIn(_norm("Kaffeine build failed; see $LOGDIR/build.log"),
                      _norm(text))

    def test_pins_and_markers_are_verbatim(self):
        text = _git_text(INSTALL_PATH)
        self.assertIn(candidate.UPSTREAM_SHA, text)
        self.assertIn(candidate.TIHULU_SOURCE_BRANCH, text)
        self.assertIn(candidate.SQL_FIX_PENDING_MARKER, text)
        self.assertIn(candidate.SQL_FIX_FIXED_MARKER, text)
        self.assertIn(candidate.SIDECAR_DEB_NAME, text)
        self.assertIn("--reinstall", text)
        self.assertIn(candidate.KAFFEINE_VERSION, text)
        for package in candidate.SYSTEM_DEPENDENCIES:
            self.assertIn(package, text, package)
        for package in candidate.ANALOG_DEPENDENCIES:
            self.assertIn(package, text, package)
        self.assertIn("--no-install-recommends", text)
        for marker in candidate.CONDA_ENV_MARKERS:
            self.assertIn(marker, text, marker)
        for name in candidate.LAUNCHER_ARGUMENT_CASES:
            self.assertIn(name, text, name)
        for variable in candidate.LAUNCHER_CLEANED_VARS:
            self.assertIn(variable, text, variable)

    def test_python_probe_and_heredocs_are_byte_contained(self):
        text = _git_text(INSTALL_PATH)
        # The frozen logo probe's signature bytes and its 4 MiB bound.
        self.assertIn("bytes((137,80,78,71,13,10,26,10))", text)
        self.assertIn("4194304", text)
        self.assertEqual(candidate.MAX_LOGO_BYTES, 4194304)
        self.assertEqual(candidate.PNG_SIGNATURE,
                         bytes((137, 80, 78, 71, 13, 10, 26, 10)))
        # The launcher (quoted) heredoc body, byte for byte.
        self.assertIn(candidate.LAUNCHER_SCRIPT, text)
        # The desktop entry (unquoted) heredoc body, byte for byte.
        self.assertIn(candidate.DESKTOP_ENTRY, text)
        # The AI banner and failure notice.
        for line in candidate.AI_BANNER_LINES:
            self.assertIn(line, text)
        self.assertIn(candidate.AI_BASELINE_FAILURE_FIRST, text)
        self.assertIn(candidate.AI_BASELINE_FAILURE_SECOND, text)

    def test_exit_code_mapping_is_the_frozen_one(self):
        # Every gate exits 1 except the unknown-argument gate (exit 2).
        lines = _git_text(INSTALL_PATH).splitlines()
        usage = next(i for i, l in enumerate(lines, 1) if "Usage: bash install.sh" in l)
        self.assertIn("exit 2", lines[usage - 1])
        # Some frozen echoes end with `>&2` and their `exit 1` sits on the
        # next line; the mapping is checked within a two-line window.
        for marker in ("Native Kaffeine DVB requires Linux",
                       "Requires Debian/Ubuntu/Pop!_OS",
                       "Run as your desktop user",
                       "Unexpected upstream revision",
                       "FATAL: DVB scan channel-import SQL iterator fix missing",
                       "Custom logo must be a readable regular PNG file",
                       "Custom logo failed PNG signature / 4 MiB safety check",
                       "CMake configuration failed",
                       "Kaffeine build failed"):
            index = next(i for i, l in enumerate(lines, 1)
                         if marker in l)
            window = "\n".join(lines[index - 1:index + 2])
            self.assertIn("exit 1", window, marker)

    def test_guard_order_is_positional_in_the_blob(self):
        lines = _git_text(INSTALL_PATH).splitlines()

        def line_of(marker):
            return next(i for i, l in enumerate(lines, 1) if marker in l)

        self.assertLess(line_of("uname -s"), line_of("Requires Debian/Ubuntu"))
        self.assertLess(line_of("Requires Debian/Ubuntu"),
                        line_of("Run as your desktop user"))
        self.assertLess(line_of("Run as your desktop user"),
                        line_of("Usage: bash install.sh"))
        self.assertLess(line_of("Unexpected upstream revision"),
                        line_of("FATAL: DVB scan channel-import SQL iterator"))
        self.assertLess(line_of("FATAL: DVB scan channel-import SQL iterator"),
                        line_of("CMake configuration failed"))
        self.assertLess(line_of("Custom logo must be a readable regular PNG"),
                        line_of("Custom logo failed PNG signature"))


class GuardDecisionTests(unittest.TestCase):
    """The frozen platform, distro and root guards."""

    def test_platform_guard(self):
        self.assertEqual(candidate.platform_guard("Linux", True),
                         {"proceed": True, "exit": 0, "sentence": None})
        for kernel, present, sentence in (
                ("Darwin", True, candidate.PLATFORM_REFUSAL),
                ("Linux", False, candidate.PLATFORM_REFUSAL),
                ("MINGW64_NT-10.0", False, candidate.PLATFORM_REFUSAL)):
            result = candidate.platform_guard(kernel, present)
            self.assertFalse(result["proceed"])
            self.assertEqual(result["exit"], 1)
            self.assertEqual(result["sentence"], sentence)

    def test_case_subject_is_space_padded(self):
        self.assertEqual(
            candidate.os_release_family_string({"ID": "ubuntu",
                                                "ID_LIKE": "debian"}),
            " ubuntu debian ")
        # " $ID $ID_LIKE " with both empty is three spaces.
        self.assertEqual(candidate.os_release_family_string({}), "   ")

    def test_distro_guard_requires_a_family_marker(self):
        for os_release in ({"ID": "debian"}, {"ID": "ubuntu"},
                           {"ID": "pop"}, {"ID": "raspbian"},
                           {"ID_LIKE": "ubuntu"},
                           {"ID": "linuxmint", "ID_LIKE": "ubuntu debian"}):
            self.assertTrue(candidate.distro_guard(os_release)["proceed"],
                            os_release)
        for os_release in ({"ID": "fedora"}, {"ID": "arch"},
                           {"ID": "", "ID_LIKE": ""}, {}):
            result = candidate.distro_guard(os_release)
            self.assertFalse(result["proceed"])
            self.assertEqual(result["exit"], 1)
            self.assertEqual(result["sentence"], candidate.DISTRO_REFUSAL)

    def test_root_guard(self):
        self.assertTrue(candidate.root_guard(1000)["proceed"])
        result = candidate.root_guard(0)
        self.assertFalse(result["proceed"])
        self.assertEqual(result["exit"], 1)
        self.assertEqual(result["sentence"], candidate.ROOT_REFUSAL)


class ArgumentGateTests(unittest.TestCase):
    """The frozen argument loop and its usage exit."""

    def test_defaults(self):
        result = candidate.argument_decisions([])
        self.assertTrue(result["proceed"])
        self.assertEqual(result["mode"], "default")
        self.assertEqual(result["with_dab"], 0)
        self.assertEqual(result["with_analog"], 0)

    def test_all_three_flags_in_any_order(self):
        result = candidate.argument_decisions(["--with-analog", "--no-ai",
                                              "--with-dab"])
        self.assertEqual(result["mode"], "--no-ai")
        self.assertEqual(result["with_dab"], 1)
        self.assertEqual(result["with_analog"], 1)

    def test_unknown_argument_is_the_only_exit_two(self):
        for argv in (["--help"], ["--with-dab", "extra"], ["no-ai"], [""]):
            result = candidate.argument_decisions(argv)
            self.assertFalse(result["proceed"])
            self.assertEqual(result["exit"], 2)
            self.assertEqual(result["sentence"], candidate.USAGE_REFUSAL)

    def test_analog_decision(self):
        result = candidate.analog_decision(1)
        self.assertTrue(result["proceed"])
        self.assertEqual(result["sentence"], candidate.ANALOG_SENTENCE)
        self.assertFalse(candidate.analog_decision(0)["proceed"])


class PlanDecisionTests(unittest.TestCase):
    """The frozen dependency, path, permission and coexistence plans."""

    def test_dependency_plan(self):
        base = candidate.dependency_install_decision(0)
        self.assertEqual(base["flags"], ["-y", "--no-install-recommends"])
        self.assertEqual(base["packages"], list(candidate.SYSTEM_DEPENDENCIES))
        analog = candidate.dependency_install_decision(1)
        self.assertEqual(analog["packages"],
                         list(candidate.SYSTEM_DEPENDENCIES)
                         + list(candidate.ANALOG_DEPENDENCIES))

    def test_target_directories_compose_the_frozen_paths(self):
        paths = candidate.target_directories("/home/u")
        approot = "/home/u/.local/share/tihulu-kaffeine"
        self.assertEqual(paths["APPROOT"], approot)
        self.assertEqual(paths["SOURCE"], approot + "/upstream-v2.0.19")
        self.assertEqual(paths["BUILD"], approot + "/build-system-qt5")
        self.assertEqual(paths["LOGDIR"], approot + "/logs")
        self.assertEqual(paths["LEGACY_DATA"],
                         "/home/u/.local/share/kaffeine")
        self.assertEqual(paths["TIHULU_DATA"],
                         "/home/u/.local/share/tihulu-media-center")
        self.assertEqual(paths["CONFIG_DIR"], "/home/u/.config")

    def test_helper_and_launcher_plans(self):
        home = "/home/u"
        helpers = candidate.helper_install_plan(home)
        approot = "%s/.local/share/%s" % (home,
                                          candidate.APPROOT_DIR_NAME)
        self.assertEqual(helpers["welle_installer"]["path"],
                         approot + "/install_welle.sh")
        self.assertEqual(helpers["welle_installer"]["mode"], 0o755)
        self.assertEqual(helpers["dvb_diagnostics"]["mode"], 0o755)
        launcher = candidate.launcher_install_plan(home)
        local_bin = home + "/.local/bin"
        self.assertEqual(launcher["launcher"]["path"],
                         local_bin + "/tihulu-kaffeine")
        self.assertEqual(launcher["launcher"]["mode"], 0o755)
        self.assertEqual(launcher["symlink"]["path"],
                         local_bin + "/tihulu-media-center")
        self.assertEqual(launcher["symlink"]["target"], "tihulu-kaffeine")

    def test_launcher_executable_decision(self):
        self.assertTrue(candidate.launcher_executable_decision(True)["proceed"])
        result = candidate.launcher_executable_decision(False)
        self.assertFalse(result["proceed"])
        self.assertEqual(result["exit"], 1)

    def test_migration_guard_needs_all_three_terms(self):
        self.assertTrue(candidate.legacy_migration_decision(
            True, False, False)["proceed"])
        for triple in ((True, True, False), (True, False, True),
                       (False, False, False)):
            self.assertFalse(
                candidate.legacy_migration_decision(*triple)["proceed"],
                triple)
        migrating = candidate.legacy_migration_decision(True, False, False)
        self.assertEqual(migrating["sentence"],
                         candidate.MIGRATION_SENTENCE)
        self.assertEqual(migrating["patterns"],
                         ["config.dvb", "*.db", "*.sqlite"])
        self.assertTrue(migrating["no_clobber"])

    def test_config_copy_guard(self):
        self.assertTrue(candidate.config_copy_decision(True, False)["proceed"])
        self.assertFalse(candidate.config_copy_decision(True, True)["proceed"])
        self.assertFalse(candidate.config_copy_decision(False, False)["proceed"])

    def test_build_environment_and_conda_detection(self):
        env = candidate.system_build_env("/home/u", "u")
        self.assertEqual(env["PATH"],
                         "/usr/bin:/bin:/usr/sbin:/sbin")
        self.assertEqual(env["LANG"], "C.UTF-8")
        for marker in candidate.CONDA_ENV_MARKERS:
            result = candidate.conda_environment_decision({marker: "/opt/x"})
            self.assertTrue(result["proceed"])
            self.assertEqual(result["sentence"], candidate.CONDA_SENTENCE)
        self.assertFalse(candidate.conda_environment_decision({})["proceed"])


class PinGateTests(unittest.TestCase):
    """The frozen version, SHA, SQL, sidecar and worktree pins."""

    def test_branch_pin_and_override(self):
        self.assertEqual(candidate.source_branch_decision({}),
                         candidate.TIHULU_SOURCE_BRANCH)
        self.assertEqual(candidate.source_branch_decision(
            {candidate.TIHULU_SOURCE_BRANCH_ENV: "release/2.0"}),
            "release/2.0")

    def test_source_repo_decision(self):
        self.assertTrue(candidate.source_repo_decision(False))
        self.assertFalse(candidate.source_repo_decision(True))

    def test_upstream_revision_gate(self):
        self.assertTrue(candidate.upstream_revision_decision(
            candidate.UPSTREAM_SHA)["proceed"])
        result = candidate.upstream_revision_decision("deadbeef")
        self.assertFalse(result["proceed"])
        self.assertEqual(result["exit"], 1)
        self.assertEqual(result["sentence"],
                         candidate.UPSTREAM_REVISION_REFUSAL
                         % ("deadbeef", candidate.UPSTREAM_SHA))

    def test_sql_iterator_fix_gate(self):
        fixed = ("void f() {\n"
                 "  auto it = std::prev(container.constEnd());\n}\n")
        result = candidate.sql_iterator_fix_decision(fixed)
        self.assertTrue(result["proceed"])
        self.assertEqual(result["sentence"],
                         candidate.SQL_FIX_VERIFIED_SENTENCE)
        pending = fixed.replace("std::prev(container.constEnd())",
                                "std::prev(container.constEnd(), -1)")
        for broken in (pending, "no fix here at all"):
            refusal = candidate.sql_iterator_fix_decision(broken)
            self.assertFalse(refusal["proceed"])
            self.assertEqual(refusal["exit"], 1)
            self.assertEqual(refusal["sentence"],
                             candidate.SQL_FIX_REFUSAL)

    def test_sidecar_reinstall_is_always_forced(self):
        plan = candidate.sidecar_reinstall_decision()
        self.assertEqual(plan["package"], candidate.SIDECAR_DEB_NAME)
        self.assertEqual(plan["version"], "0.1.0~dev1")
        self.assertEqual(plan["flags"], ["-y", "--reinstall"])

    def test_worktree_cleanup_guard(self):
        self.assertTrue(candidate.worktree_cleanup_decision(
            "/tmp/wt", True, True)["proceed"])
        for triple in (("", True, True), ("/tmp/wt", False, True),
                       ("/tmp/wt", True, False)):
            self.assertFalse(
                candidate.worktree_cleanup_decision(*triple)["proceed"])


class BuildAndLogoDecisionTests(unittest.TestCase):
    """The frozen build-failure and custom-logo decisions."""

    def test_configure_failure_refusal(self):
        result = candidate.configure_failure_decision("/logs")
        self.assertFalse(result["proceed"])
        self.assertEqual(result["exit"], 1)
        self.assertEqual(result["sentence"],
                         candidate.CONFIGURE_FAILURE_REFUSAL
                         % ("/logs/configure.log",))

    def test_build_failure_withholds_the_launcher(self):
        result = candidate.build_failure_decision("/logs")
        self.assertEqual(result["sentence"],
                         candidate.BUILD_FAILURE_REFUSAL
                         % ("/logs/build.log",))
        self.assertEqual(result["companion"],
                         candidate.LAUNCHER_WITHHELD_SENTENCE)
        self.assertEqual(result["exit"], 1)

    def test_logo_regular_file_guard(self):
        self.assertTrue(candidate.logo_regular_file_decision(True, False)
                        ["proceed"])
        for is_file, is_symlink in ((False, False), (True, True),
                                    (False, True)):
            result = candidate.logo_regular_file_decision(is_file, is_symlink)
            self.assertFalse(result["proceed"])
            self.assertEqual(result["sentence"],
                             candidate.LOGO_REGULAR_REFUSAL)

    def test_logo_png_gate_is_strict(self):
        prefix = bytes((137, 80, 78, 71, 13, 10, 26, 10))
        self.assertTrue(candidate.logo_png_decision(1000, prefix)["proceed"])
        self.assertTrue(candidate.logo_png_decision(
            candidate.MAX_LOGO_BYTES - 1, prefix)["proceed"])
        for length, head in ((candidate.MAX_LOGO_BYTES, prefix),
                             (1000, b"\x89PNGwrong"),
                             (1000, prefix[:4]), (0, b"")):
            result = candidate.logo_png_decision(length, head)
            self.assertFalse(result["proceed"], (length, head))
            self.assertEqual(result["sentence"],
                             candidate.LOGO_PNG_REFUSAL)

    def test_legacy_icon_and_icon_target(self):
        kept = candidate.legacy_icon_decision(True, None)
        self.assertTrue(kept["proceed"])
        self.assertEqual(kept["sentence"],
                         candidate.LEGACY_ICON_KEPT_SENTENCE)
        self.assertIn("TIHULU_USE_LEGACY_LOGO=1", kept["hint"])
        self.assertFalse(candidate.legacy_icon_decision(True, "/logo.png")
                         ["proceed"])
        self.assertFalse(candidate.legacy_icon_decision(False, None)["proceed"])
        default = candidate.icon_target_decision("/home/u", None)
        self.assertTrue(default["desktop_icon"].endswith(
            "tihulu-media-center.svg"))
        custom = candidate.icon_target_decision("/home/u", "/logo.png")
        self.assertTrue(custom["desktop_icon"].endswith(
            "64x64/apps/tihulu-media-center.png"))


class LauncherDecisionTests(unittest.TestCase):
    """The frozen launcher decisions, with the first-argument case."""

    def test_platform_decision_under_wayland_only(self):
        self.assertEqual(candidate.launcher_platform_decision("wayland-0")
                         ["platform"], "xcb")
        self.assertIsNone(candidate.launcher_platform_decision(None)["platform"])
        self.assertIsNone(candidate.launcher_platform_decision("")["platform"])

    def test_vlc_profile_explicit_wins(self):
        self.assertEqual(candidate.vlc_profile_decision("software-no-audio",
                                                        True, True)["profile"],
                         "software-no-audio")

    def test_vlc_profile_nvidia_wayland_defaults_software(self):
        self.assertEqual(candidate.vlc_profile_decision(None, True, True)
                         ["profile"], "software")

    def test_vlc_profile_never_forces_software_without_nvidia(self):
        for wayland, nvidia in ((True, False), (False, True), (False, False)):
            self.assertEqual(
                candidate.vlc_profile_decision(None, wayland, nvidia)
                ["profile"], "auto", (wayland, nvidia))

    def test_argument_case_matches_only_the_first_argument(self):
        # The frozen `case "${1:-}"` matches ONLY the first argument: a
        # case flag in a later position falls through unchanged.
        first = candidate.launcher_argument_decisions(["--software-video",
                                                       "extra"])
        self.assertTrue(first["proceed"])
        self.assertEqual(first["profile"], "software")
        self.assertEqual(first["arguments"], ["extra"])
        later = candidate.launcher_argument_decisions(["extra",
                                                      "--software-video"])
        self.assertFalse(later["proceed"])
        self.assertIsNone(later["profile"])
        self.assertEqual(later["arguments"],
                         ["extra", "--software-video"])

    def test_diagnose_tuner_hands_over_the_rest(self):
        result = candidate.launcher_argument_decisions(
            ["--diagnose-tuner", "--verbose"])
        self.assertTrue(result["diagnose_tuner"])
        self.assertIsNone(result["profile"])
        self.assertEqual(result["arguments"], ["--verbose"])

    def test_all_four_cases(self):
        cases = {"--software-video": "software",
                 "--auto-video": "auto",
                 "--diagnose-no-audio": "software-no-audio"}
        for flag, profile in cases.items():
            result = candidate.launcher_argument_decisions([flag])
            self.assertEqual(result["profile"], profile)
            self.assertEqual(result["arguments"], [])
            self.assertFalse(result["diagnose_tuner"])

    def test_no_case_leaves_everything_unchanged(self):
        result = candidate.launcher_argument_decisions(["--lastchannel"])
        self.assertFalse(result["proceed"])
        self.assertEqual(result["arguments"], ["--lastchannel"])
        self.assertEqual(candidate.launcher_argument_decisions([])
                         ["arguments"], [])

    def test_autoplay_opt_in(self):
        self.assertEqual(candidate.autoplay_decision(0, "1")["arguments"],
                         ["--lastchannel"])
        for count, value in ((1, "1"), (0, "0"), (0, None), (0, "")):
            self.assertEqual(
                candidate.autoplay_decision(count, value)["arguments"], [])


class FinalDecisionTests(unittest.TestCase):
    """The frozen AI baseline, DAB and closing decisions."""

    def test_ai_baseline_gate(self):
        running = candidate.ai_baseline_decision("default")
        self.assertTrue(running["proceed"])
        self.assertEqual(running["banner"], list(candidate.AI_BANNER_LINES))
        opted_out = candidate.ai_baseline_decision("--no-ai")
        self.assertFalse(opted_out["proceed"])
        self.assertIsNone(opted_out["banner"])

    def test_dab_gate(self):
        result = candidate.dab_decision(1)
        self.assertTrue(result["proceed"])
        self.assertEqual(result["sentence"], candidate.DAB_SENTENCE)
        self.assertEqual(result["script"], "install_welle.sh")
        self.assertFalse(candidate.dab_decision(0)["proceed"])

    def test_final_messages_substitute_the_frozen_holes(self):
        lines = candidate.final_message_lines("/home/u", "/opt/app")
        self.assertEqual(lines[1], "  /home/u/.local/bin/tihulu-media-center")
        self.assertEqual(lines[8], "  bash /opt/app/install_welle.sh")
        self.assertEqual(len(lines), 9)
        self.assertEqual(lines[0], candidate.FINAL_MESSAGE_OPEN)

    def test_final_messages_match_the_frozen_echoes(self):
        text = _git_text(INSTALL_PATH)
        for line in candidate.final_message_lines("$HOME", "$APPROOT"):
            if line.startswith("  "):
                continue
            self.assertIn(line, text, line)


class HonestyTests(unittest.TestCase):
    """Nothing is invented, executed or installed."""

    @staticmethod
    def _module_source():
        return (HERE / "install_oneline.py").read_text(encoding="utf-8")

    def test_standard_library_imports_only(self):
        tree = ast.parse(self._module_source())
        allowed = {"__future__"}
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                roots.add((node.module or "").split(".")[0])
        self.assertEqual(roots - allowed, set())

    def test_no_shell_package_filesystem_home_or_clock_api(self):
        tree = ast.parse(self._module_source())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0],
                                     ("subprocess", "os", "socket",
                                      "shutil", "pathlib", "datetime",
                                      "platform", "pwd", "tempfile"))
            if isinstance(node, ast.Call):
                name = ast.unparse(node.func)
                for banned in ("open", "datetime.now", "Path.home",
                               "subprocess.", "os.", "system("):
                    self.assertFalse(name == banned
                                     or name.startswith(banned),
                                     "banned call: " + name)

    def test_no_runtime_dependency_on_the_snapshot(self):
        tree = ast.parse(self._module_source())
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0)
                self.assertNotIn("source/", node.module or "")
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn("source/", alias.name)
        # The cited frozen paths are documented TEST references only.
        self.assertTrue(candidate.FROZEN_INSTALL_PATH.startswith(
            "source/installed-package/"))

    def test_dollar_holes_stay_text(self):
        # The frozen heredocs keep their shell holes; the port never
        # expands them at import and never reads HOME.
        self.assertIn("$HOME", candidate.DESKTOP_ENTRY)
        self.assertIn("$DESKTOP_ICON", candidate.DESKTOP_ENTRY)
        self.assertIn("$HOME", candidate.LAUNCHER_SCRIPT)
        self.assertIn("${WAYLAND_DISPLAY:-}", candidate.LAUNCHER_SCRIPT)
        self.assertIn("$HOME", candidate.FINAL_MESSAGE_LAUNCHER)
        self.assertIn("$APPROOT", candidate.FINAL_MESSAGE_WELLE)

    def test_nothing_claims_an_installation_happened(self):
        source = self._module_source()
        for oversold in ("installation complete", "successfully installed",
                         "installed ok", "verification passed"):
            self.assertNotIn(oversold, source.lower())

    def test_welle_installer_is_reported_not_ported(self):
        # The sibling installer's internals must not leak into this row.
        source = self._module_source()
        self.assertNotIn("INADDR_LOOPBACK", source)
        self.assertNotIn("REVISION=", source)
        # Only the two decisions install.sh itself makes about it.
        self.assertIn(candidate.HELPER_WELLE_INSTALLER, source)
        self.assertEqual(candidate.HELPER_WELLE_INSTALLER, "install_welle.sh")


if __name__ == "__main__":
    unittest.main()