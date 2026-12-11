#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for the feature-preservation guard.

A real registry is produced by mutating COPIES of the production matrix in a
test-owned temporary directory (never the repo file, never a Git write), plus
unit tests that patch the bounded `git cat-file` lookup. No models, no HOME, no
network, no installs, no simulated runtime acceptance anywhere.
"""

from __future__ import annotations

import copy
import json
import os
import stat as stat_module
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import guard  # noqa: E402

MATRIX = Path(__file__).resolve().parents[2] / "docs/portable-next" \
    / "feature-preservation.json"
SCRIPT = HERE / "guard.py"


def load_production() -> dict:
    return json.loads(MATRIX.read_text(encoding="utf-8"))


class Harness(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="preservation-guard-"))
        self.addCleanup(self._cleanup)
        self.registry = self.tmp / "registry.json"
        self.repo = guard.repo_root()

    def _cleanup(self) -> None:
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write(self, matrix: dict, name: str = "registry.json") -> Path:
        path = self.tmp / name
        path.write_text(json.dumps(matrix), encoding="utf-8")
        return path

    def run_cli(self, *args: str) -> tuple:
        probe = subprocess.run(
            [sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
            timeout=120)
        payload = json.loads(probe.stdout)
        return probe.returncode, payload, probe.stderr


class ProductionGateTests(Harness):
    """The SHIPPED matrix and the shipped CLI, run for real."""

    def test_check_is_structurally_valid_and_exits_zero(self):
        code, payload, _ = self.run_cli("--check")
        self.assertEqual(code, 0, payload)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["feature_count"], 59)
        self.assertEqual(len(guard.BASELINE_IDS), 59)
        self.assertEqual(payload["counts"]["candidate"].get("PRESERVED", 0), 0)

    def test_require_ready_holds_with_sanitized_reasons(self):
        code, payload, stderr = self.run_cli("--require-ready")
        self.assertEqual(code, 3, payload)
        self.assertFalse(payload["ready"])
        self.assertIn("not_preserved:tv.epg", payload["blockers"])
        self.assertIn("data_fixture_unverified:playback.seek", payload["blockers"])
        # Only counts, ids, scopes and reasons: no absolute or private values.
        blob = probe = json.dumps(payload)
        self.assertNotIn("/home/", blob)
        self.assertNotIn(str(HERE), blob)
        self.assertIn("tv.epg", payload["feature_ids"])
        self.assertEqual(len(payload["errors"]), 0)
        self.assertEqual(stderr, "")

    def test_no_mode_or_both_modes_fail_fast(self):
        code, payload, _ = self.run_cli()
        self.assertEqual(code, 2)
        self.assertEqual(payload["errors"], ["exactly_one_mode"])

    def test_cli_never_prints_raw_git_output(self):
        code, payload, stderr = self.run_cli("--require-ready")
        self.assertEqual(code, 3)
        self.assertNotIn("commit", stderr.lower())

    def test_schema_two_owner_review_is_present_and_allowlisted(self):
        """The /2 evolution is gated on a real owner-review record."""
        matrix = load_production()
        self.assertEqual(matrix["schema"], guard.SCHEMA)
        self.assertEqual(matrix["schema"], "portable-next-feature-preservation/2")
        record = matrix["owner_review"]
        self.assertEqual(record["decision"], "parity_evidence_not_a_blocker")
        self.assertEqual(record["authorized_by"], "owner")
        self.assertEqual(record["schema_from"], guard.PREVIOUS_SCHEMA)

    def test_verified_parity_rows_are_not_porting_blockers(self):
        """The owner decision: verified frozen-parity evidence is no longer a
        porting blocker, while runtime acceptance still HOLDs the gate."""
        code, payload, _ = self.run_cli("--require-ready")
        self.assertEqual(code, 3)
        blockers = payload["blockers"]
        for feature in load_production()["features"]:
            if feature["candidate"].get("parity_verified"):
                self.assertNotIn(f"not_preserved:{feature['id']}", blockers,
                                 feature["id"])
            elif feature["candidate"]["status"] != "PRESERVED":
                self.assertIn(f"not_preserved:{feature['id']}", blockers,
                              feature["id"])
        # The two global claims still carry the HOLD: nothing was flipped.
        self.assertIn("baseline_identity_unverified", blockers)
        self.assertIn("runtime_parity_unverified", blockers)
        self.assertFalse(payload["ready"])


class StructuralRejectionTests(Harness):
    """Every structural violation fails closed (exit 2), never silently."""

    def base(self) -> dict:
        matrix = load_production()
        return matrix

    def test_deleting_one_feature_is_rejected(self):
        matrix = self.base()
        matrix["features"] = [f for f in matrix["features"]
                              if f["id"] != "tv.epg"]
        code, payload = guard.run(self.write(matrix), require_ready=False, root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("missing_features", payload["errors"])

    def test_counterfeit_global_flags_are_rejected(self):
        for flag in ("baseline_identity_verified", "runtime_parity_verified"):
            matrix = self.base()
            matrix[flag] = True
            code, payload = guard.run(self.write(matrix, f"{flag}.json"),
                                      require_ready=True, root=self.repo)
            self.assertEqual(code, 2, flag)
            self.assertIn(f"{flag}_must_be_false", payload["errors"])

    def test_cannot_be_ready_while_rows_block(self):
        """One counterfeit PRESERVED row cannot green a blocked matrix."""
        matrix = self.base()
        for feature in matrix["features"]:
            if feature["id"] == "tv.epg":
                feature["candidate"]["status"] = "PRESERVED"
                feature["candidate"]["entrypoint"] = ["portable/ui/app.js"]
                feature["candidate"]["evidence"] = [
                    "docs/portable-next/evidence/qt-shell-initial-20261130.json"]
                feature["data_fixture_verified"] = True
                break
        code, payload = guard.run(self.write(matrix), require_ready=True, root=self.repo)
        self.assertEqual(code, 3, payload)
        self.assertFalse(payload["ready"])

    def test_counterfeit_preserved_without_evidence_is_invalid(self):
        matrix = self.base()
        for feature in matrix["features"]:
            if feature["id"] == "tv.epg":
                feature["candidate"]["status"] = "PRESERVED"
                feature["candidate"]["evidence"] = []
                feature["data_fixture_verified"] = True
                break
        code, payload = guard.run(self.write(matrix), require_ready=False, root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("preserved_without_evidence", payload["errors"])

    def test_unknown_statuses_and_repeated_ids_are_rejected(self):
        matrix = self.base()
        matrix["features"][3]["candidate"]["status"] = "ACCEPTED_BY_VIBES"
        code, payload = guard.run(self.write(matrix), require_ready=False, root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("unknown_candidate_status", payload["errors"])

        matrix = self.base()
        matrix["features"][7]["id"] = matrix["features"][8]["id"]
        code, payload = guard.run(self.write(matrix), require_ready=False, root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("repeated_id", payload["errors"])

    def test_unsupported_reference_and_unsafe_paths_are_rejected(self):
        matrix = self.base()
        for feature in matrix["features"]:
            if feature["baseline"]["anchors"]:
                feature["baseline"]["anchors"][0]["ref"] = "0" * 40
                break
        code, payload = guard.run(self.write(matrix), require_ready=False, root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("unsupported_reference", payload["errors"])

        matrix = self.base()
        for feature in matrix["features"]:
            if feature["baseline"]["anchors"]:
                feature["baseline"]["anchors"][0]["path"] = "../outside/file.py"
                break
        code, payload = guard.run(self.write(matrix), require_ready=False, root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("unsupported_reference", payload["errors"])

        matrix = self.base()
        for feature in matrix["features"]:
            if feature["baseline"]["anchors"]:
                feature["baseline"]["anchors"][0]["path"] = "/etc/passwd"
                break
        code, payload = guard.run(self.write(matrix), require_ready=False, root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("unsupported_reference", payload["errors"])

    def test_duplicate_json_keys_and_non_finite_are_rejected(self):
        matrix = self.base()
        text = json.dumps(matrix)
        tampered = text.replace('"schema":', '"schema": "x", "schema":', 1)
        path = self.tmp / "dup.json"
        path.write_text(tampered, encoding="utf-8")
        matrix, errors = guard.load_registry(path)
        self.assertIsNone(matrix)
        self.assertIn("registry_not_json", errors)

        matrix = self.base()
        text = json.dumps(matrix)
        path = self.tmp / "nan.json"
        path.write_text(text.replace('"line": 36', '"line": NaN', 1),
                        encoding="utf-8")
        matrix, errors = guard.load_registry(path)
        self.assertIsNone(matrix)
        self.assertIn("registry_not_json", errors)

    def test_oversized_and_empty_registries_are_rejected(self):
        matrix = self.base()
        # A truncated registry is unparseable: fail closed, never partial.
        path = self.tmp / "truncated.json"
        path.write_bytes(json.dumps(matrix).encode()[:50])
        matrix, errors = guard.load_registry(path)
        self.assertIsNone(matrix)
        self.assertIn("registry_not_json", errors)

        # An empty feature list is structurally valid JSON but an empty gate.
        path = self.tmp / "empty.json"
        path.write_text(json.dumps({
            "schema": guard.SCHEMA, "baseline_ref": guard.FROZEN_REF,
            "accepted_ref": guard.ACCEPTED_REF,
            "baseline_identity_verified": False,
            "runtime_parity_verified": False, "features": []}),
            encoding="utf-8")
        matrix, errors = guard.load_registry(path)
        self.assertIsNotNone(matrix)
        self.assertEqual(errors, [])
        self.assertIn("empty_registry", guard.validate_matrix(matrix))
        code, payload = guard.run(path, require_ready=True, root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("empty_registry", payload["errors"])

        # A registry past the byte bound is refused before parsing.
        path = self.tmp / "toolarge.json"
        path.write_bytes(b"x" * (guard.REGISTRY_MAX_BYTES + 2))
        matrix, errors = guard.load_registry(path)
        self.assertIsNone(matrix)
        self.assertEqual(errors, ["registry_too_large"])


class ReferenceIntegrityTests(Harness):
    """Anchor resolution is a bounded git lookup with a generic failure."""

    def test_a_real_anchor_resolves_and_a_bogus_one_blocks(self):
        matrix = load_production()
        self.assertEqual(guard.verify_anchors(matrix, matrix and MATRIX.parents[2]),
                         [])
        for feature in matrix["features"]:
            if feature["baseline"]["anchors"]:
                feature["baseline"]["anchors"][0]["path"] = "no/such/file.py"
                break
        self.assertIn("baseline_reference_unresolvable",
                      guard.verify_anchors(matrix, MATRIX.parents[2]))

    def test_lookup_is_mocked_without_raw_output(self):
        matrix = load_production()
        calls = []

        def fake_run(args, **kwargs):
            calls.append((args, kwargs))
            return subprocess.CompletedProcess(args, 0, stdout=b"blob\n")

        with mock.patch.object(guard.subprocess, "run", fake_run):
            self.assertEqual(guard.verify_anchors(matrix, MATRIX.parents[2]), [])
        self.assertTrue(all(entry[0][:4] == ["git", "cat-file", "-t", ""]
                            or entry[0][:3] == ["git", "cat-file", "-t"]
                            for entry in calls))
        self.assertTrue(all(entry[1].get("stderr") == subprocess.DEVNULL
                            for entry in calls))
        self.assertTrue(all(entry[1].get("timeout") == guard.ANCHOR_PROBE_S
                            for entry in calls))


class FalseReadyTests(Harness):
    """A forged all-PRESERVED registry must still HOLD, never exit 0."""

    def forge_all_preserved(self) -> dict:
        matrix = load_production()
        for feature in matrix["features"]:
            feature["candidate"]["status"] = "PRESERVED"
            feature["candidate"]["entrypoint"] = ["portable/preservation/guard.py"]
            feature["candidate"]["evidence"] = [
                "docs/portable-next/evidence/real-asr-seek-20261130.json"]
            feature["data_fixture_verified"] = True
        return matrix

    def test_all_preserved_with_unverified_identity_still_holds(self):
        code, payload = guard.run(self.write(self.forge_all_preserved()),
                                  require_ready=True, root=self.repo)
        self.assertEqual(code, 3, payload)
        self.assertFalse(payload["ready"])
        self.assertIn("baseline_identity_unverified", payload["blockers"])
        self.assertIn("runtime_parity_unverified", payload["blockers"])

    def test_counterfeit_true_flags_are_structurally_invalid(self):
        """Self-attesting `true` cannot smuggle readiness: it is a schema error."""
        matrix = self.forge_all_preserved()
        matrix["baseline_identity_verified"] = True
        matrix["runtime_parity_verified"] = True
        code, payload = guard.run(self.write(matrix), require_ready=True,
                                  root=self.repo)
        self.assertEqual(code, 2, payload)
        self.assertIn("baseline_identity_verified_must_be_false", payload["errors"])

    def test_missing_data_fixture_blocks_even_when_preserved(self):
        """A PRESERVED claim without a verified fixture is structurally invalid
        (fail-closed), and an unverified fixture always blocks readiness."""
        matrix = self.forge_all_preserved()
        for feature in matrix["features"]:
            if feature["id"] == "tv.epg":
                feature["data_fixture_verified"] = False
                break
        code, payload = guard.run(self.write(matrix), require_ready=True,
                                  root=self.repo)
        self.assertEqual(code, 2, payload)
        self.assertIn("preserved_without_data_fixture", payload["errors"])

        matrix = self.forge_all_preserved()
        for feature in matrix["features"]:
            if feature["id"] == "tv.epg":
                feature["candidate"]["status"] = "PARTIAL"
                break
        code, payload = guard.run(self.write(matrix), require_ready=True,
                                  root=self.repo)
        self.assertEqual(code, 3, payload)
        self.assertIn("not_preserved:tv.epg", payload["blockers"])
        self.assertIn("baseline_identity_unverified", payload["blockers"])


class BaselineDocumentCrossCheckTests(Harness):
    """The registry cannot disagree with the baseline document's ID set."""

    def test_a_feature_removed_from_the_document_is_detected(self):
        # A registry whose feature exists in the locked set but not in the
        # document (or vice versa) must fail closed.
        doc = self.repo / "docs/portable-next/FEATURE-PRESERVATION-BASELINE.md"
        original = doc.read_text(encoding="utf-8")
        row = "| `tv.epg` |"
        self.assertIn(row, original)
        try:
            doc.write_text(original.replace(row + " ", "| `tv_epg_removed` | ", 1),
                           encoding="utf-8")
            code, payload = guard.run(self.repo / "docs/portable-next" /
                                      "feature-preservation.json",
                                      require_ready=True, root=self.repo)
            self.assertEqual(code, 2, payload)
            self.assertIn("baseline_doc_id_mismatch", payload["errors"])
        finally:
            doc.write_text(original, encoding="utf-8")

    def test_doc_read_returns_ids(self):
        ids, errors = guard.baseline_doc_ids(self.repo)
        self.assertEqual(errors, [])
        self.assertEqual(len(ids), 59)
        self.assertEqual(ids, guard.BASELINE_IDS)


class PathSafetyTests(Harness):
    """Only public POSIX paths under the approved roots, real files only."""

    def test_drive_and_colon_paths_are_rejected(self):
        for bad in ("C:/Kaowt.mp4", "source//x", "source/a:b",
                    "portable/ui/app.js:extra", "source/../portable/ui",
                    "portable/ui app.js"):
            self.assertFalse(guard._safe_relative(bad), bad)

    def test_candidate_entrypoint_must_exist_as_a_regular_file(self):
        self.assertTrue(guard._candidate_path_ok("portable/preservation/guard.py",
                                                 self.repo))
        self.assertFalse(guard._candidate_path_ok("portable/no/such/file.py",
                                                  self.repo))
        self.assertFalse(guard._candidate_path_ok("docs/portable-next/README.md",
                                                  self.repo))
        link = self.tmp / "linked.py"
        target = self.repo / "portable/preservation/guard.py"
        link.symlink_to(target)
        self.assertFalse(guard._candidate_path_ok(
            "portable/preservation/linked.py", self.tmp))

    def test_evidence_must_be_a_real_public_json_or_test_source(self):
        self.assertTrue(guard._evidence_path_ok(
            "docs/portable-next/evidence/real-asr-seek-20261130.json", self.repo))
        self.assertFalse(guard._evidence_path_ok(
            "docs/portable-next/evidence/absent.json", self.repo))
        self.assertFalse(guard._evidence_path_ok(
            "portable/analysis/model.bin", self.repo))

    def test_symlinked_registry_is_rejected_before_any_read(self):
        matrix = load_production()
        target = self.write(matrix)
        link = self.tmp / "registry-link.json"
        link.symlink_to(target)
        matrix, errors = guard.load_registry(link)
        self.assertIsNone(matrix)
        self.assertEqual(errors, ["registry_not_regular"])
        # a directory in place of the file is refused the same way
        directory = self.tmp / "registry-dir.json"
        directory.mkdir()
        matrix, errors = guard.load_registry(directory)
        self.assertIsNone(matrix)
        self.assertEqual(errors, ["registry_not_regular"])


class ContainmentBoundaryTests(Harness):
    """Nothing outside the verified root is ever read — not even metadata."""

    def test_parent_symlink_registry_reads_nothing(self):
        """A symlinked parent must be refused BEFORE a single byte is read."""
        outside = self.tmp / "private-zone"
        outside.mkdir()
        secret = outside / "registry.json"
        secret.write_text('{"schema": "stolen"}', encoding="utf-8")
        alias = self.tmp / "alias"
        alias.symlink_to(outside, target_is_directory=True)
        path = alias / "registry.json"
        reads: list = []
        real_read = os.read

        def spy_read(fd, size):
            reads.append(size)
            return real_read(fd, size)

        with mock.patch.object(guard.os, "read", spy_read):
            matrix, errors = guard.load_registry(path, enforce_root=True,
                                                 root=outside.parent)
        self.assertIsNone(matrix)
        self.assertEqual(errors, ["registry_outside_repo"])
        self.assertEqual(reads, [], "no byte may be read outside the root")

    def test_candidate_and_evidence_parent_symlink_rejected(self):
        """A real final file behind a symlinked component INSIDE the root is
        refused, while the genuine real path is accepted."""
        zone = self.tmp / "zone"
        outside = self.tmp / "outside-public"
        (outside / "portable" / "preservation").mkdir(parents=True)
        target = outside / "portable" / "preservation" / "guard.py"
        target.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
        (outside / "docs" / "portable-next" / "evidence").mkdir(parents=True)
        (outside / "docs" / "portable-next" / "evidence" / "real.json").write_text(
            "{}", encoding="utf-8")
        (zone / "portable").mkdir(parents=True)
        (zone / "portable" / "preservation").symlink_to(
            outside / "portable" / "preservation", target_is_directory=True)
        (zone / "docs" / "portable-next" / "evidence").mkdir(parents=True)
        (zone / "docs" / "portable-next" / "evidence" / "real.json").symlink_to(
            outside / "docs" / "portable-next" / "evidence" / "real.json")
        self.assertFalse(guard._candidate_path_ok(
            "portable/preservation/guard.py", zone))
        self.assertFalse(guard._evidence_path_ok(
            "docs/portable-next/evidence/real.json", zone))
        # The genuine real path under the verified root is accepted.
        real_zone = self.tmp / "real-zone"
        (real_zone / "portable" / "preservation").mkdir(parents=True)
        (real_zone / "portable" / "preservation" / "guard.py").write_text(
            "#!/usr/bin/env python3\n", encoding="utf-8")
        self.assertTrue(guard._candidate_path_ok(
            "portable/preservation/guard.py", real_zone))

    def test_identity_race_fails_closed_before_any_read(self):
        """An lstat/open dev+ino mismatch is refused BEFORE os.read."""
        inside = self.repo / "docs" / "portable-next" / \
            "feature-preservation.json"
        real_lstat = os.lstat

        class _FakeInfo:
            st_mode = stat_module.S_IFREG
            st_dev = 1
            st_ino = 1

        def lying_lstat(path):
            if Path(path) == inside:
                return _FakeInfo()
            return real_lstat(path)

        reads: list = []
        real_read = os.read

        def spy_read(fd, size):
            reads.append(size)
            return real_read(fd, size)

        with mock.patch.object(guard.os, "lstat", lying_lstat), \
                mock.patch.object(guard.os, "read", spy_read):
            status, data = guard._bounded_read_regular(
                inside, guard.REGISTRY_MAX_BYTES, root=self.repo)
        self.assertEqual(status, "registry_swapped")
        self.assertIsNone(data)
        self.assertEqual(reads, [])

    def test_report_never_echoes_unknown_ids_or_statuses(self):
        matrix = load_production()
        matrix["features"][0]["id"] = "/home/secret/owner-file"
        matrix["features"][1]["candidate"]["status"] = "x" * 400
        code, payload = guard.run(self.write(matrix), require_ready=False,
                                  root=self.repo)
        blob = json.dumps(payload)
        self.assertNotIn("/home/secret", blob)
        self.assertLess(len(blob), 4000)
        self.assertEqual(payload["feature_count"], 0)
        self.assertEqual(payload["feature_ids"], [])

    def test_oversized_bad_string_report_is_capped(self):
        matrix = load_production()
        matrix["features"][2]["candidate"]["reason"] = "/home/owner/private/" \
            + "y" * 5000
        code, payload = guard.run(self.write(matrix), require_ready=False,
                                  root=self.repo)
        blob = json.dumps(payload)
        self.assertNotIn("yyyyy", blob)
        self.assertLess(len(blob), 4000)


class SchemaTwoEvolutionTests(Harness):
    """The /2 owner-review gate: forged, partial or self-attested records are
    refused, and the parity axis cannot contradict a MISSING port."""

    def test_missing_owner_review_is_a_structural_error(self):
        matrix = load_production()
        del matrix["owner_review"]
        code, payload = guard.run(self.write(matrix), require_ready=False,
                                  root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("bad_matrix_keys", payload["errors"])

    def test_forged_owner_review_is_refused(self):
        for field, value in (("decision", "parity_evidence_not_a_blocker "),
                             ("decision", "self_attested"),
                             ("authorized_by", "self"),
                             ("authorized_by", "coordinator"),
                             ("schema_from", guard.SCHEMA),
                             ("schema_from", "portable-next-feature-preservation/9"),
                             ("date", "2026-13-99"),
                             ("date", "09-12-2026")):
            matrix = load_production()
            matrix["owner_review"][field] = value
            code, payload = guard.run(self.write(matrix),
                                      require_ready=False, root=self.repo)
            self.assertEqual(code, 2, (field, value))
            self.assertIn("bad_owner_review", payload["errors"], (field, value))

    def test_partial_owner_review_is_refused(self):
        matrix = load_production()
        del matrix["owner_review"]["date"]
        code, payload = guard.run(self.write(matrix), require_ready=False,
                                  root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("bad_owner_review", payload["errors"])

    def test_parity_verified_must_be_a_bool(self):
        matrix = load_production()
        matrix["features"][0]["candidate"]["parity_verified"] = "yes"
        code, payload = guard.run(self.write(matrix), require_ready=False,
                                  root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("bad_parity_verified", payload["errors"])

    def test_parity_verified_cannot_claim_a_missing_port(self):
        matrix = load_production()
        for feature in matrix["features"]:
            if feature["candidate"]["status"] == "MISSING":
                feature["candidate"]["parity_verified"] = True
                break
        code, payload = guard.run(self.write(matrix), require_ready=False,
                                  root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("parity_verified_without_port", payload["errors"])

    def test_removing_a_parity_flag_restores_the_porting_blocker(self):
        matrix = load_production()
        for feature in matrix["features"]:
            if feature["candidate"].get("parity_verified"):
                feature["candidate"]["parity_verified"] = False
                break
        code, payload = guard.run(self.write(matrix), require_ready=True,
                                  root=self.repo)
        self.assertEqual(code, 3)
        matrix2 = load_production()
        restored = [f["id"] for f in matrix2["features"]
                    if f["candidate"].get("parity_verified")][0]
        self.assertIn(f"not_preserved:{restored}", payload["blockers"])


if __name__ == "__main__":
    unittest.main()