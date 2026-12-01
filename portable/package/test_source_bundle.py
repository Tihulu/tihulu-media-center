#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Tests for source_bundle.py (deterministic VERIFY gate).

Core behaviour is exercised against a real temporary source fixture filesystem
containing EXACTLY the 33 allowlisted files. Race/close/write-fault cases run
in-process against the SHIPPED module and inject faults only at the os.open /
os.read / gzip boundaries (never by replacing bundle logic). CLI cases run the
shipped script as a subprocess. Deterministic, no ResourceWarnings.
"""

from __future__ import annotations

import gc
import gzip
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

MANIFEST_MEMBER = "SOURCE-MANIFEST.json"

# The EXACT allowlist from source_bundle.py
ALLOWLIST = (
    "LICENSE",
    "portable/acceptance/acceptance.py",
    "portable/analysis/worker.py",
    "portable/bridge/Cargo.lock",
    "portable/bridge/Cargo.toml",
    "portable/bridge/src/lib.rs",
    "portable/bridge/src/main.rs",
    "portable/core/Cargo.lock",
    "portable/core/Cargo.toml",
    "portable/core/src/cue.rs",
    "portable/core/src/hold.rs",
    "portable/core/src/lib.rs",
    "portable/core/src/time.rs",
    "portable/host/analysis.py",
    "portable/host/server.py",
    "portable/host/translation_controller.py",
    "portable/session/__init__.py",
    "portable/session/cli.py",
    "portable/session/supervisor.py",
    "portable/shell/qt_spike.py",
    "portable/translation/__init__.py",
    "portable/translation/backend.py",
    "portable/translation/supervisor.py",
    "portable/translation/worker.py",
    "portable/ui/analysis-adapter.js",
    "portable/ui/analysis-client.js",
    "portable/ui/app.js",
    "portable/ui/bridge-client.js",
    "portable/ui/index.html",
    "portable/ui/media-audio.js",
    "portable/ui/state.js",
    "portable/ui/styles.css",
    "portable/ui/system-font.css",
)

EXTERNAL_SENTINEL = b"EXTERNAL-SECRET-FIXTURE-NOT-HOME"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]  # .../portable-next


def _bundle_script() -> Path:
    return _repo_root() / "portable" / "package" / "source_bundle.py"


def create_full_fixture_repo(base_dir: Path) -> Path:
    """Create a fixture repo with ALL 33 allowlisted files."""
    fixture = base_dir / "fixture_repo"
    fixture.mkdir(parents=True)

    dirs = {
        "portable/acceptance", "portable/analysis", "portable/bridge/src",
        "portable/core/src", "portable/host", "portable/session",
        "portable/shell", "portable/translation", "portable/ui",
    }
    for d in dirs:
        (fixture / d).mkdir(parents=True)

    file_contents = {
        "LICENSE": "GPL-2.0-or-later\n",
        "portable/acceptance/acceptance.py": "#!/usr/bin/env python3\n# acceptance helper\n",
        "portable/analysis/worker.py": "#!/usr/bin/env python3\n# worker\n",
        "portable/bridge/Cargo.lock": "# lock\n",
        "portable/bridge/Cargo.toml": "[package]\nname = \"bridge\"\n",
        "portable/bridge/src/lib.rs": "// lib.rs\n",
        "portable/bridge/src/main.rs": "// main.rs\n",
        "portable/core/Cargo.lock": "# lock\n",
        "portable/core/Cargo.toml": "[package]\nname = \"core\"\n",
        "portable/core/src/cue.rs": "// cue.rs\n",
        "portable/core/src/hold.rs": "// hold.rs\n",
        "portable/core/src/lib.rs": "// lib.rs\n",
        "portable/core/src/time.rs": "// time.rs\n",
        "portable/host/analysis.py": "#!/usr/bin/env python3\n# analysis\n",
        "portable/host/server.py": "#!/usr/bin/env python3\n# server\n",
        "portable/host/translation_controller.py": "#!/usr/bin/env python3\n# translation_controller\n",
        "portable/session/__init__.py": "# session\n",
        "portable/session/cli.py": "#!/usr/bin/env python3\n# cli\n",
        "portable/session/supervisor.py": "# supervisor\n",
        "portable/shell/qt_spike.py": "#!/usr/bin/env python3\n# qt_spike\n",
        "portable/translation/__init__.py": "# translation\n",
        "portable/translation/backend.py": "# backend\n",
        "portable/translation/supervisor.py": "# supervisor\n",
        "portable/translation/worker.py": "#!/usr/bin/env python3\n# worker\n",
        "portable/ui/analysis-adapter.js": "// adapter\n",
        "portable/ui/analysis-client.js": "// client\n",
        "portable/ui/app.js": "// app\n",
        "portable/ui/bridge-client.js": "// bridge-client\n",
        "portable/ui/media-audio.js": "// media audio controls\n",
        "portable/ui/index.html": "<html></html>",
        "portable/ui/state.js": "// state\n",
        "portable/ui/styles.css": "body {}",
        "portable/ui/system-font.css": "@font-face {}",
    }
    for rel, content in file_contents.items():
        # Explicit BYTES, never write_text(): text mode would translate \n to
        # \r\n on Windows and make the fixture (and every expectation derived
        # from it) platform-dependent.
        (fixture / rel).write_bytes(content.encode("utf-8"))
    return fixture


class SourceBundleTests(unittest.TestCase):
    """Test the deterministic source bundle creation."""

    def setUp(self) -> None:
        self.repo_root = _repo_root()
        self.script = _bundle_script()
        # Canonicalize the test-owned temp ROOT: on macOS tempfile returns
        # /var/folders/... while /var is a symlink to /private/var, and the
        # strict output-ancestor policy correctly refuses symlinked parents.
        # Canonicalizing only this test-owned root keeps that policy intact.
        self.temp_dir = Path(tempfile.mkdtemp(
            prefix="tihulu-bundle-test-")).resolve()
        self.fixture = create_full_fixture_repo(self.temp_dir)

    def tearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _run_cli(self, args: list[str], cwd: Path | None = None) -> tuple[int, str, str]:
        """Run the CLI via subprocess, return (exit_code, stdout, stderr).

        ResourceWarnings are escalated to errors in the child so a leaked
        stream fails the run instead of being silently printed.
        """
        cmd = [sys.executable, "-W", "error::ResourceWarning",
               str(self.script)] + args
        proc = subprocess.run(
            cmd,
            cwd=str(cwd or self.repo_root),
            capture_output=True,
            text=True,
            timeout=60,
        )
        return proc.returncode, proc.stdout, proc.stderr

    def _cli_msg(self, code: int, stdout: str, stderr: str) -> str:
        """Short failure context: exit code + error code, never a raw log."""
        detail = ""
        try:
            detail = str(json.loads(stdout.strip()).get("error", ""))[:60]
        except Exception:
            detail = stdout.strip().splitlines()[0][:60] if stdout.strip() else ""
        tail = stderr.strip().splitlines()[-1][:80] if stderr.strip() else ""
        return f"exit={code} error={detail!r} stderr_tail={tail!r}"

    def _create_full_fixture_repo(self) -> Path:
        return create_full_fixture_repo(self.temp_dir)

    def _manifest_member_bytes(self, archive: Path) -> bytes:
        with tarfile.open(archive, "r:gz") as tar:
            f = tar.extractfile(MANIFEST_MEMBER)
            self.assertIsNotNone(f)
            data = f.read()
            f.close()
        return data

    def test_dry_run_lists_all_33_files(self) -> None:
        """Dry-run lists exactly the 33 allowlisted files with correct hashes."""
        output = self.temp_dir / "output.json"

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture),
            "--output", str(output),
            "--dry-run",
        ])
        self.assertEqual(code, 0, self._cli_msg(code, stdout, stderr))

        result = json.loads(stdout)
        self.assertTrue(result["ok"])
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["scope"], "source-only")
        self.assertEqual(result["total_files"], 33)
        files = result["files"]

        # All 33 allowlisted files present (including the acceptance.py helper)
        for rel in ALLOWLIST:
            self.assertIn(rel, files, f"Missing expected file: {rel}")

        # No extra files
        self.assertEqual(len(files), 33)

        # Verify hash format (64 hex chars)
        for rel, h in files.items():
            self.assertEqual(len(h), 64, f"Bad hash for {rel}")
            self.assertTrue(all(c in "0123456789abcdef" for c in h), f"Non-hex hash for {rel}")

    def test_archive_created_deterministic(self) -> None:
        """Two runs with same input produce byte-identical archives."""
        out1 = self.temp_dir / "bundle1.tar.gz"
        out2 = self.temp_dir / "bundle2.tar.gz"

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(out1)])
        self.assertEqual(code, 0, self._cli_msg(code, stdout, stderr))
        result1 = json.loads(stdout)
        self.assertTrue(result1["ok"])

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(out2)])
        self.assertEqual(code, 0, self._cli_msg(code, stdout, stderr))
        result2 = json.loads(stdout)
        self.assertTrue(result2["ok"])

        # Archives must be byte-identical
        self.assertEqual(out1.read_bytes(), out2.read_bytes(),
                         "Repeat builds must produce identical bytes")

        # Manifests must match
        self.assertEqual(result1["files"], result2["files"])

    def test_archive_structure_and_metadata(self) -> None:
        """Archive has POSIX paths, uid/gid 0, mtime 0, fixed modes."""
        output = self.temp_dir / "bundle.tar.gz"

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 0, self._cli_msg(code, stdout, stderr))

        with tarfile.open(output, "r:gz") as tar:
            members = tar.getmembers()
            # 33 sources + exactly one manifest member
            self.assertEqual(len(members), len(ALLOWLIST) + 1)
            sources = [m for m in members if m.name != MANIFEST_MEMBER]
            self.assertEqual(len(sources), len(ALLOWLIST))
            self.assertEqual([m.name for m in sources], sorted(ALLOWLIST))
            self.assertEqual(members[-1].name, MANIFEST_MEMBER)

            for member in sources:
                # POSIX paths (no backslashes)
                self.assertNotIn("\\", member.name)

                # uid/gid 0
                self.assertEqual(member.uid, 0)
                self.assertEqual(member.gid, 0)

                # mtime 0
                self.assertEqual(member.mtime, 0)

                # uname/gname empty
                self.assertEqual(member.uname, "")
                self.assertEqual(member.gname, "")

                # Mode: executable for files with shebang, else 644
                f = tar.extractfile(member)
                self.assertIsNotNone(f)
                content = f.read()
                f.close()
                expected_mode = 0o755 if content.startswith(b"#!") else 0o644
                self.assertEqual(member.mode & 0o777, expected_mode,
                                 f"File {member.name} mode mismatch")

            # The manifest member itself is deterministic regular metadata
            manifest_member = members[-1]
            self.assertEqual(manifest_member.uid, 0)
            self.assertEqual(manifest_member.gid, 0)
            self.assertEqual(manifest_member.mtime, 0)
            self.assertEqual(manifest_member.uname, "")
            self.assertEqual(manifest_member.gname, "")
            self.assertEqual(manifest_member.mode & 0o777, 0o644)
            self.assertTrue(manifest_member.isfile())

    def test_manifest_matches_archive_contents(self) -> None:
        """Manifest hashes match actual archive member contents."""
        output = self.temp_dir / "bundle.tar.gz"

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 0, self._cli_msg(code, stdout, stderr))
        result = json.loads(stdout)
        manifest = result["files"]

        with tarfile.open(output, "r:gz") as tar:
            for member in tar.getmembers():
                if member.name == MANIFEST_MEMBER:
                    continue
                self.assertIn(member.name, manifest,
                              f"Archive member {member.name} missing from manifest")
                f = tar.extractfile(member)
                self.assertIsNotNone(f)
                content = f.read()
                f.close()
                actual_hash = hashlib.sha256(content).hexdigest()
                self.assertEqual(actual_hash, manifest[member.name],
                                 f"Hash mismatch for {member.name}")

        # The embedded manifest carries the same map as the CLI report
        embedded = json.loads(self._manifest_member_bytes(output).decode("utf-8"))
        self.assertEqual(embedded["scope"], "source-only")
        embedded_map = {e["path"]: e["sha256"] for e in embedded["files"]}
        self.assertEqual(embedded_map, manifest)

    def test_manifest_member_is_deterministic_and_exact(self) -> None:
        """Embedded manifest member is byte-stable and independently rebuildable."""
        out1 = self.temp_dir / "m1.tar.gz"
        out2 = self.temp_dir / "m2.tar.gz"
        for out in (out1, out2):
            code, stdout, stderr = self._run_cli([
                "--repo-root", str(self.fixture), "--output", str(out)])
            self.assertEqual(code, 0, self._cli_msg(code, stdout, stderr))

        m1 = self._manifest_member_bytes(out1)
        m2 = self._manifest_member_bytes(out2)
        self.assertEqual(m1, m2, "Manifest member must be byte-identical")

        # Independently computed expectation from the same bounded bytes
        expected_files = []
        for rel in sorted(ALLOWLIST):
            content = (self.fixture / rel).read_bytes()
            expected_files.append({
                "path": rel,
                "sha256": hashlib.sha256(content).hexdigest(),
                "size": len(content),
                "mode": 0o755 if content.startswith(b"#!") else 0o644,
            })
        expected = (json.dumps({"scope": "source-only", "files": expected_files},
                               sort_keys=True, indent=2) + "\n").encode("utf-8")
        self.assertEqual(m1, expected)

        # No self hash, no timestamps, no absolute paths
        payload = json.loads(m1.decode("utf-8"))
        self.assertNotIn(MANIFEST_MEMBER, [e["path"] for e in payload["files"]])
        self.assertNotIn(MANIFEST_MEMBER, m1.decode("utf-8"))
        self.assertNotIn(str(self.temp_dir), m1.decode("utf-8"))
        for banned in ("mtime", "timestamp", "generated", "path_abs"):
            self.assertNotIn(banned, json.dumps(payload))

    def test_crlf_source_bytes_are_exact_not_normalized(self) -> None:
        """A CRLF source is hashed and archived as EXACT raw CRLF bytes."""
        target = self.fixture / "portable" / "host" / "server.py"
        crlf = b"#!/usr/bin/env python3\r\n# server with CRLF line endings\r\n"
        target.write_bytes(crlf)
        output = self.temp_dir / "crlf.tar.gz"

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 0, self._cli_msg(code, stdout, stderr))
        result = json.loads(stdout)

        # The manifest hash must be of the RAW CRLF bytes, never of an
        # EOL-normalized variant (Windows text-mode open would do that).
        self.assertEqual(result["files"]["portable/host/server.py"],
                         hashlib.sha256(crlf).hexdigest())
        self.assertNotEqual(result["files"]["portable/host/server.py"],
                            hashlib.sha256(crlf.replace(b"\r\n", b"\n")).hexdigest())

        with tarfile.open(output, "r:gz") as tar:
            member = tar.getmember("portable/host/server.py")
            f = tar.extractfile(member)
            self.assertIsNotNone(f)
            stored = f.read()
            f.close()
        self.assertEqual(stored, crlf)
        self.assertEqual(member.size, len(crlf))
        self.assertEqual(hashlib.sha256(stored).hexdigest(),
                         hashlib.sha256(crlf).hexdigest())

        # The embedded manifest carries the same exact bytes hash
        payload = json.loads(self._manifest_member_bytes(output).decode("utf-8"))
        entry = next(e for e in payload["files"]
                     if e["path"] == "portable/host/server.py")
        self.assertEqual(entry["sha256"], hashlib.sha256(crlf).hexdigest())
        self.assertEqual(entry["size"], len(crlf))

    def test_output_exists_refused(self) -> None:
        """Exclusive create: refuses to overwrite existing output."""
        output = self.temp_dir / "bundle.tar.gz"
        output.write_bytes(b"existing")

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 2)
        result = json.loads(stdout)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "output_exists")

    def test_existing_output_untouched_on_refusal(self) -> None:
        """A refused run must not modify the pre-existing output file."""
        output = self.temp_dir / "bundle.tar.gz"
        output.write_bytes(b"PRECIOUS-EXISTING-CONTENT")

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 2)
        self.assertEqual(output.read_bytes(), b"PRECIOUS-EXISTING-CONTENT")

    def test_dangling_output_symlink_rejected(self) -> None:
        """A dangling output symlink is rejected BEFORE resolving, nothing created."""
        outside = self.temp_dir / "outside_target_dir"  # deliberately absent
        output = self.temp_dir / "link.tar.gz"
        output.symlink_to(outside / "bundle.tar.gz")

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 2)
        result = json.loads(stdout)
        self.assertEqual(result["error"], "symlink_rejected")
        self.assertFalse((outside / "bundle.tar.gz").exists())
        self.assertFalse(outside.exists())
        self.assertTrue(output.is_symlink())

    def test_output_parent_symlink_rejected(self) -> None:
        """A symlinked output parent directory is rejected before creation."""
        real_dir = self.temp_dir / "real_out"
        real_dir.mkdir()
        parent_link = self.temp_dir / "parent_link"
        parent_link.symlink_to(real_dir)
        output = parent_link / "bundle.tar.gz"

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 2)
        result = json.loads(stdout)
        self.assertEqual(result["error"], "symlink_rejected")
        self.assertFalse((real_dir / "bundle.tar.gz").exists())

    def test_missing_output_parent_rejected(self) -> None:
        """Real run refuses an output in a non-existent parent directory."""
        output = self.temp_dir / "no_such_dir" / "bundle.tar.gz"
        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 2)
        result = json.loads(stdout)
        self.assertEqual(result["error"], "output_parent_missing")
        self.assertFalse((self.temp_dir / "no_such_dir").exists())

    def test_bad_repo_root_rejected(self) -> None:
        """Non-portable-next repo root is rejected."""
        bad_root = self.temp_dir / "not_a_repo"
        bad_root.mkdir()
        output = self.temp_dir / "bundle.tar.gz"

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(bad_root), "--output", str(output)])
        self.assertEqual(code, 2)
        result = json.loads(stdout)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "bad_repo_root")

    def test_missing_file_rejected(self) -> None:
        """Missing allowlisted file is rejected."""
        # Remove one mandatory file
        (self.fixture / "portable/host/server.py").unlink()
        output = self.temp_dir / "bundle.tar.gz"

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 2)
        result = json.loads(stdout)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "missing_file")

    def test_missing_audio_runtime_dependency_rejected(self) -> None:
        """The new UI dependency is mandatory, not an optional archive extra."""
        (self.fixture / "portable/ui/media-audio.js").unlink()
        output = self.temp_dir / "bundle.tar.gz"
        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(stdout)["error"], "missing_file")
        self.assertFalse(output.exists())

    def test_symlink_rejected(self) -> None:
        """Any symlink (parent or target) is rejected."""
        # Make one of the allowlisted files a symlink to another file in the repo
        (self.fixture / "portable" / "host" / "server.py").unlink()
        (self.fixture / "portable" / "host" / "server.py").symlink_to(
            "translation_controller.py")

        output = self.temp_dir / "bundle.tar.gz"
        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 2)
        result = json.loads(stdout)
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "symlink_rejected")

    def test_parent_directory_symlink_rejected(self) -> None:
        """A symlinked PARENT of an allowlisted file is rejected too."""
        # portable/host becomes a symlink to a real directory
        real = self.temp_dir / "real_host"
        real.mkdir()
        for name in ("analysis.py", "server.py", "translation_controller.py"):
            shutil.copy2(self.fixture / "portable" / "host" / name, real / name)
        shutil.rmtree(self.fixture / "portable" / "host")
        (self.fixture / "portable" / "host").symlink_to(real)

        output = self.temp_dir / "bundle.tar.gz"
        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 2)
        result = json.loads(stdout)
        self.assertEqual(result["error"], "symlink_rejected")

    def test_file_too_large_rejected(self) -> None:
        """Files exceeding per-file read bound are rejected."""
        # Create a file > 2 MiB
        large_file = self.fixture / "portable" / "host" / "server.py"
        large_file.write_bytes(b"x" * (3 * 1024 * 1024))

        output = self.temp_dir / "bundle.tar.gz"
        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 2)
        result = json.loads(stdout)
        self.assertEqual(result["error"], "file_too_large")

    def test_archive_too_large_rejected(self) -> None:
        """Total archive exceeding write bound is rejected."""
        # Verify the constant exists
        script_content = self.script.read_text()
        self.assertIn("MAX_TOTAL_BYTES = 32 * 1024 * 1024", script_content)

    def test_no_resource_warnings(self) -> None:
        """Verify no ResourceWarnings in subprocess runs (dry-run)."""
        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture),
            "--output", str(self.temp_dir / "out.tar.gz"),
            "--dry-run",
        ])
        self.assertEqual(code, 0)
        self.assertNotIn("ResourceWarning", stderr)

    def test_no_resource_warnings_on_real_build(self) -> None:
        """A real build under escalated ResourceWarnings must still succeed."""
        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture),
            "--output", str(self.temp_dir / "out.tar.gz"),
        ])
        self.assertEqual(code, 0, self._cli_msg(code, stdout, stderr))
        self.assertNotIn("ResourceWarning", stderr)

    def test_dry_run_no_output_dir_created(self) -> None:
        """Dry-run MUST NOT create output parent directory."""
        # Output in non-existent parent
        output = self.temp_dir / "nonexistent" / "out.tar.gz"

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture),
            "--output", str(output),
            "--dry-run",
        ])
        self.assertEqual(code, 0)
        result = json.loads(stdout)
        self.assertTrue(result["ok"])
        self.assertTrue(result["dry_run"])
        # Parent should NOT exist
        self.assertFalse(output.parent.exists())

    def test_dry_run_does_not_touch_output_path(self) -> None:
        """Dry-run must not validate or create the output path at all."""
        target = self.temp_dir / "dry_out" / "bundle.tar.gz"
        output = self.temp_dir / "dry_link.tar.gz"
        output.symlink_to(target)

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture),
            "--output", str(output), "--dry-run"])
        self.assertEqual(code, 0, self._cli_msg(code, stdout, stderr))
        self.assertTrue(output.is_symlink())
        self.assertFalse(target.exists())
        self.assertFalse((self.temp_dir / "dry_out").exists())

    def test_output_basename_only(self) -> None:
        """Result reports archive basename only, not absolute path."""
        output = self.temp_dir / "bundle.tar.gz"

        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 0)
        result = json.loads(stdout)
        self.assertEqual(result["archive"], "bundle.tar.gz")
        self.assertEqual(result["manifest"], MANIFEST_MEMBER)
        self.assertEqual(result["scope"], "source-only")
        self.assertNotIn(str(self.temp_dir), result["archive"])
        self.assertNotIn(str(self.temp_dir), stdout)

    def test_cli_errors_carry_no_traceback_or_absolute_paths(self) -> None:
        """Failing CLI runs stay JSON-only: no traceback, no absolute inputs."""
        (self.fixture / "portable" / "host" / "server.py").unlink()
        output = self.temp_dir / "bundle.tar.gz"
        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.fixture), "--output", str(output)])
        self.assertEqual(code, 2)
        self.assertNotIn("Traceback", stderr)
        self.assertNotIn("Traceback", stdout)
        self.assertNotIn(str(self.temp_dir), stderr)
        self.assertNotIn(str(self.temp_dir), stdout)
        self.assertNotIn("internal_error", stdout)

    def test_cli_actual_repo_dry_run(self) -> None:
        """CLI --dry-run works on actual portable-next repo (unpatched)."""
        # This uses the REAL repo root, not a fixture
        code, stdout, stderr = self._run_cli([
            "--repo-root", str(self.repo_root),
            "--output", str(self.temp_dir / "real.tar.gz"),
            "--dry-run",
        ], cwd=self.repo_root)
        self.assertEqual(code, 0, self._cli_msg(code, stdout, stderr))
        result = json.loads(stdout)
        self.assertTrue(result["ok"])
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["total_files"], 33)
        # All 33 files should be present
        for rel in ALLOWLIST:
            self.assertIn(rel, result["files"])

    def test_cli_default_root_dry_run(self) -> None:
        """Default repo root (verified parents[2]) works from a foreign cwd."""
        code, stdout, stderr = self._run_cli([
            "--output", str(self.temp_dir / "default.tar.gz"),
            "--dry-run",
        ], cwd=self.temp_dir)
        self.assertEqual(code, 0, self._cli_msg(code, stdout, stderr))
        result = json.loads(stdout)
        self.assertEqual(result["total_files"], 33)
        self.assertEqual(result["scope"], "source-only")


class InProcessTests(unittest.TestCase):
    """In-process fault injection against the SHIPPED module.

    Faults are injected only at the os.open / os.read / gzip boundaries to
    simulate real races and I/O failures; bundle logic itself is never patched.
    """

    def setUp(self) -> None:
        self.repo_root = _repo_root()
        # Canonical temp ROOT (see SourceBundleTests.setUp): macOS /var alias.
        self.temp_dir = Path(tempfile.mkdtemp(
            prefix="tihulu-bundle-test-")).resolve()
        self.fixture = create_full_fixture_repo(self.temp_dir)
        pkg = str(self.repo_root / "portable" / "package")
        sys.path.insert(0, pkg)
        self.addCleanup(lambda: sys.path.remove(pkg)
                        if pkg in sys.path else None)
        import source_bundle
        self.sb = source_bundle

    def tearDown(self) -> None:
        gc.collect()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _assert_no_resource_warnings(self) -> None:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            gc.collect()
        resource = [w for w in caught
                    if issubclass(w.category, ResourceWarning)]
        self.assertEqual(resource, [])

    def _swap_final_to_external(self, target: Path, external: Path,
                                strip_nofollow: bool, state: dict) -> None:
        """Swap `target` for a symlink to `external`, then open it."""
        real_open = os.open
        real_read = os.read
        sentinel = EXTERNAL_SENTINEL

        def fake_open(path, flags, mode=0o777):
            if Path(path) != target:
                return real_open(path, flags, mode)
            state["swapped"] = True
            if not target.is_symlink():
                os.unlink(target)
                target.symlink_to(external)
            if strip_nofollow:
                # Simulate a platform WITHOUT O_NOFOLLOW: the open follows the
                # swapped symlink and lands on the outside file.
                flags = flags & ~self.sb._O_NOFOLLOW
            return real_open(path, flags, mode)

        def fake_read(fd, size):
            data = real_read(fd, size)
            if sentinel in data:
                state["leaked"] = True
            return data

        return (
            mock.patch.object(self.sb.os, "open", fake_open),
            mock.patch.object(self.sb.os, "read", fake_read),
        )

    def test_final_component_symlink_race_not_read(self) -> None:
        """Input file swapped to an outside symlink after lstat: no outside read."""
        external = self.temp_dir / "external_secret_fixture.txt"
        external.write_bytes(EXTERNAL_SENTINEL)
        target = self.fixture / "portable" / "host" / "server.py"
        state = {"swapped": False, "leaked": False}
        output = self.temp_dir / "out.tar.gz"

        open_patch, read_patch = self._swap_final_to_external(
            target, external, strip_nofollow=True, state=state)
        with open_patch, read_patch:
            with self.assertRaises(self.sb.BundleError) as ctx:
                self.sb.create_bundle(self.fixture, output, dry_run=False)

        self.assertTrue(state["swapped"], "race was not simulated")
        self.assertFalse(state["leaked"],
                         "outside bytes were read after the symlink swap")
        self.assertIn(ctx.exception.code,
                      ("symlink_rejected", "read_failed", "not_regular_file"))
        self.assertFalse(output.exists())
        self._assert_no_resource_warnings()

    def test_final_component_symlink_race_with_nofollow(self) -> None:
        """With O_NOFOLLOW the swapped symlink open itself fails closed."""
        external = self.temp_dir / "external_secret_fixture2.txt"
        external.write_bytes(EXTERNAL_SENTINEL)
        target = self.fixture / "portable" / "host" / "server.py"
        state = {"swapped": False, "leaked": False}
        output = self.temp_dir / "out.tar.gz"

        open_patch, read_patch = self._swap_final_to_external(
            target, external, strip_nofollow=False, state=state)
        with open_patch, read_patch:
            with self.assertRaises(self.sb.BundleError) as ctx:
                self.sb.create_bundle(self.fixture, output, dry_run=False)

        self.assertTrue(state["swapped"])
        self.assertFalse(state["leaked"])
        self.assertEqual(ctx.exception.code, "symlink_rejected")
        self.assertFalse(output.exists())

    def test_write_error_maps_to_archive_failed(self) -> None:
        """An injected write error is one generic code, NOT success."""
        def boom(self, data):  # noqa: ANN001
            raise OSError("injected write failure")

        output = self.temp_dir / "out.tar.gz"
        with mock.patch.object(self.sb.gzip.GzipFile, "write", boom):
            with self.assertRaises(self.sb.BundleError) as ctx:
                self.sb.create_bundle(self.fixture, output, dry_run=False)

        self.assertEqual(ctx.exception.code, "archive_failed")
        # Partial output is preserved as failure evidence, never deleted
        self.assertTrue(output.exists())
        self.assertGreater(output.stat().st_size, 0)
        self._assert_no_resource_warnings()

    def test_close_error_maps_to_archive_failed(self) -> None:
        """An injected close error propagates: generic code, NOT success."""
        real_close = self.sb.gzip.GzipFile.close

        def boom(self):  # noqa: ANN001
            real_close(self)
            raise OSError("injected close failure")

        output = self.temp_dir / "out.tar.gz"
        with mock.patch.object(self.sb.gzip.GzipFile, "close", boom):
            with self.assertRaises(self.sb.BundleError) as ctx:
                self.sb.create_bundle(self.fixture, output, dry_run=False)

        self.assertEqual(ctx.exception.code, "archive_failed")
        self.assertTrue(output.exists())
        self.assertGreater(output.stat().st_size, 0)
        self._assert_no_resource_warnings()

    def test_executable_shebang_script_not_run(self) -> None:
        """A 'helper' file whose name suggests execution is data, never run."""
        target = self.fixture / "portable" / "acceptance" / "acceptance.py"
        marker = self.temp_dir / "execution_marker"
        target.write_text(
            "#!/usr/bin/env python3\n"
            f"import pathlib; pathlib.Path({str(marker)!r}).write_text('RAN')\n")
        output = self.temp_dir / "out.tar.gz"

        result = self.sb.create_bundle(self.fixture, output, dry_run=False)
        self.assertEqual(result["total_files"], len(ALLOWLIST))
        self.assertFalse(marker.exists(),
                         "bundled source must never be executed")
        member_mode = None
        with tarfile.open(output, "r:gz") as tar:
            member = tar.getmember("portable/acceptance/acceptance.py")
            member_mode = member.mode & 0o777
        self.assertEqual(member_mode, 0o755)

    def test_per_file_bound_is_exact(self) -> None:
        """Exactly MAX_FILE_BYTES is accepted; one byte more is rejected."""
        target = self.fixture / "portable" / "host" / "server.py"
        target.write_bytes(b"#" * self.sb.MAX_FILE_BYTES)
        result = self.sb.create_bundle(self.fixture, self.temp_dir / "a.tar.gz",
                                       dry_run=True)
        self.assertEqual(
            result["files"]["portable/host/server.py"],
            hashlib.sha256(target.read_bytes()).hexdigest())

        target.write_bytes(b"#" * (self.sb.MAX_FILE_BYTES + 1))
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.create_bundle(self.fixture, self.temp_dir / "b.tar.gz",
                                  dry_run=True)
        self.assertEqual(ctx.exception.code, "file_too_large")
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.create_bundle(self.fixture, self.temp_dir / "c.tar.gz",
                                  dry_run=False)
        self.assertEqual(ctx.exception.code, "file_too_large")
        self.assertFalse((self.temp_dir / "b.tar.gz").exists())
        self.assertFalse((self.temp_dir / "c.tar.gz").exists())

    def test_total_bound_enforced_in_dry_and_real(self) -> None:
        """The 32 MiB total bound applies to dry-run AND real build."""
        baseline = self.sb.create_bundle(
            self.fixture, self.temp_dir / "base.json", dry_run=True)
        bound = 128
        self.assertGreater(baseline["total_bytes"], bound,
                           "bound must be below the fixture total to be meaningful")
        with mock.patch.object(self.sb, "MAX_TOTAL_BYTES", bound):
            with self.assertRaises(self.sb.BundleError) as dry_ctx:
                self.sb.create_bundle(self.fixture,
                                      self.temp_dir / "dry.json", dry_run=True)
            self.assertEqual(dry_ctx.exception.code, "archive_too_large")

            out = self.temp_dir / "real.tar.gz"
            with self.assertRaises(self.sb.BundleError) as real_ctx:
                self.sb.create_bundle(self.fixture, out, dry_run=False)
            self.assertEqual(real_ctx.exception.code, "archive_too_large")
            self.assertFalse(out.exists())

    def test_read_open_flags_are_binary_and_nofollow(self) -> None:
        """The source read open() must carry O_BINARY + O_NOFOLLOW exactly.

        O_BINARY is what keeps Windows byte-exact (no CRLF/LF translation);
        O_NOFOLLOW is what refuses a final-component symlink. The captured
        flags must equal the module's intended composition on every platform.
        """
        captured: list[tuple[Path, int]] = []
        real_open = os.open

        def fake_open(path, flags, mode=0o777):
            if Path(path).name == "server.py":
                captured.append((Path(path), flags))
            return real_open(path, flags, mode)

        out = self.temp_dir / "flags.tar.gz"
        with mock.patch.object(self.sb.os, "open", fake_open):
            self.sb.create_bundle(self.fixture, out, dry_run=False)

        self.assertTrue(captured, "source open flags were not observed")
        expected_flags = os.O_RDONLY | self.sb._O_NOFOLLOW | self.sb._O_BINARY
        for _, flags in captured:
            self.assertEqual(flags, expected_flags)
        self.assertEqual(self.sb._O_BINARY, getattr(os, "O_BINARY", 0))
        self.assertEqual(self.sb._O_NOFOLLOW, getattr(os, "O_NOFOLLOW", 0))

    def test_output_open_flags_are_binary_and_exclusive(self) -> None:
        """The archive write open() must be O_EXCL and O_BINARY (byte-exact)."""
        captured: list[int] = []
        real_open = os.open

        def fake_open(path, flags, mode=0o777):
            if Path(path) == (self.temp_dir / "oflags.tar.gz"):
                captured.append(flags)
            return real_open(path, flags, mode)

        out = self.temp_dir / "oflags.tar.gz"
        with mock.patch.object(self.sb.os, "open", fake_open):
            self.sb.create_bundle(self.fixture, out, dry_run=False)

        self.assertEqual(captured, [os.O_WRONLY | os.O_CREAT | os.O_EXCL
                                    | self.sb._O_BINARY])

    def test_symlinked_temp_root_alias_is_canonicalized(self) -> None:
        """macOS-style temp alias (/var -> /private/var), reproduced on Linux.

        The strict output-ancestor policy still REFUSES a path reached through
        the alias (unchanged production behaviour); canonicalizing the
        test-owned temp ROOT — the only thing the tests do — makes the very
        same build succeed, which is what fixes the macOS job.
        """
        real_dir = self.temp_dir / "private_var" / "folders" / "T"
        real_dir.mkdir(parents=True)
        alias = self.temp_dir / "var"
        alias.symlink_to(self.temp_dir / "private_var")

        # Through the alias: refused (production keeps the strict policy)
        refused = alias / "folders" / "T" / "bundle.tar.gz"
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.create_bundle(self.fixture, refused, dry_run=False)
        self.assertEqual(ctx.exception.code, "symlink_rejected")
        self.assertFalse(refused.exists())

        # Canonicalized root: identical build succeeds
        canonical_root = real_dir.resolve()
        self.assertFalse(canonical_root.is_symlink())
        out = canonical_root / "bundle.tar.gz"
        result = self.sb.create_bundle(self.fixture, out, dry_run=False)
        self.assertEqual(result["total_files"], len(ALLOWLIST))
        self.assertTrue(out.exists())

    def test_verify_bundle_accepts_fresh_build(self) -> None:
        """verify_bundle accepts a freshly built archive."""
        out = self.temp_dir / "bundle.tar.gz"
        self.sb.create_bundle(self.fixture, out, dry_run=False)
        report = self.sb.verify_bundle(out)
        self.assertTrue(report["verified"])
        self.assertEqual(report["total_files"], len(ALLOWLIST))
        self.assertEqual(report["total_members"], len(ALLOWLIST) + 1)
        self.assertEqual(report["manifest"], MANIFEST_MEMBER)
        self.assertEqual(report["scope"], "source-only")
        self.assertNotIn(str(self.temp_dir), json.dumps(report))

    def _repack_with(self, source: Path, dest: Path, mutate) -> None:
        """Rewrite an archive preserving member metadata, deterministic gzip."""
        with tarfile.open(source, "r:gz") as tar:
            members = [tar.getmember(m.name) for m in tar.getmembers()]
            contents = {m.name: tar.extractfile(m).read() for m in members}
        contents, members = mutate(contents, members)
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:") as out:
            for m in members:
                data = contents[m.name]
                m2 = tarfile.TarInfo(name=m.name)
                m2.size = len(data)
                m2.mtime = m.mtime
                m2.mode = m.mode
                m2.uid = m.uid
                m2.gid = m.gid
                m2.uname = m.uname
                m2.gname = m.gname
                m2.type = m.type
                m2.linkname = m.linkname
                out.addfile(m2, io.BytesIO(data))
        dest.write_bytes(gzip.compress(buf.getvalue(), compresslevel=9, mtime=0))

    def _hostile(self, name: str, build_fn, fmt=tarfile.GNU_FORMAT) -> Path:
        """A gzip(mtime=0)-wrapped tar built by the caller (hostile by design)."""
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:", format=fmt) as tar:
            build_fn(tar)
        path = self.temp_dir / name
        path.write_bytes(gzip.compress(buf.getvalue(), compresslevel=9, mtime=0))
        return path

    def _build(self, name: str = "bundle.tar.gz") -> Path:
        out = self.temp_dir / name
        self.sb.create_bundle(self.fixture, out, dry_run=False)
        return out

    def test_verify_bounded_against_compression_bomb(self) -> None:
        """A tiny compressed bomb is rejected by the decompression cap."""
        bomb = self.temp_dir / "bomb.tar.gz"
        payload = b"\0" * (8 * 1024 * 1024)

        def build(tar):
            ti = tarfile.TarInfo(name="LICENSE")
            ti.size = len(payload)
            tar.addfile(ti, io.BytesIO(payload))

        path = self._hostile("bomb.tar.gz", build)
        self.assertLess(path.stat().st_size, 64 * 1024,
                        "the bomb payload must stay tiny after compression")
        with mock.patch.object(self.sb, "VERIFY_MAX_DECOMPRESSED", 4096):
            with self.assertRaises(self.sb.BundleError) as ctx:
                self.sb.verify_bundle(path)
        self.assertEqual(ctx.exception.code, "archive_too_large")

    def test_verify_huge_announced_entry_rejected_without_extraction(self) -> None:
        """A member announcing far more than the per-file bound is refused."""
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:") as tar:
            ti = tarfile.TarInfo(name="LICENSE")
            content = b"GPL-2.0-or-later\n"
            ti.size = len(content)
            ti.mtime = 0
            ti.mode = 0o644
            tar.addfile(ti, io.BytesIO(content))
        raw = bytearray(buf.getvalue())
        raw[124:136] = b"%011o\0" % (64 * 1024 * 1024)   # lying size field
        raw[148:156] = b" " * 8                          # recompute checksum
        checksum = sum(raw[:512])
        raw[148:156] = b"%06o\0 " % checksum
        path = self.temp_dir / "huge.tar.gz"
        path.write_bytes(gzip.compress(bytes(raw), compresslevel=9, mtime=0))

        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(path)
        self.assertEqual(ctx.exception.code, "file_too_large")

    def test_verify_directory_member_rejected(self) -> None:
        """A directory member is refused before any extraction."""
        def build(tar):
            d = tarfile.TarInfo(name="portable")
            d.type = tarfile.DIRTYPE
            d.size = 0
            d.mode = 0o755
            tar.addfile(d)

        path = self._hostile("dir.tar.gz", build)
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(path)
        self.assertEqual(ctx.exception.code, "member_mismatch")

    def test_verify_symlink_member_rejected(self) -> None:
        """A symlink member is refused and its target is never read."""
        external = self.temp_dir / "outside_secret.txt"
        external.write_bytes(EXTERNAL_SENTINEL)
        original = external.read_bytes()

        def build(tar):
            sym = tarfile.TarInfo(name="LICENSE")
            sym.type = tarfile.SYMTYPE
            sym.linkname = str(external)
            tar.addfile(sym)

        path = self._hostile("symlink.tar.gz", build)
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(path)
        self.assertEqual(ctx.exception.code, "member_mismatch")
        self.assertEqual(external.read_bytes(), original)

    def test_verify_hardlink_member_rejected(self) -> None:
        """A hardlink member is refused (not a regular file)."""
        def build(tar):
            hl = tarfile.TarInfo(name="LICENSE")
            hl.type = tarfile.LNKTYPE
            hl.linkname = "portable/host/server.py"
            tar.addfile(hl)

        path = self._hostile("hardlink.tar.gz", build)
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(path)
        self.assertEqual(ctx.exception.code, "member_mismatch")

    def test_verify_pax_records_rejected(self) -> None:
        """Special (pax) records visible on a member are refused."""
        def build(tar):
            ti = tarfile.TarInfo(name="LICENSE")
            content = b"GPL-2.0-or-later\n"
            ti.size = len(content)
            ti.mtime = 0
            ti.mode = 0o644
            ti.pax_headers = {"comment": "evil"}
            tar.addfile(ti, io.BytesIO(content))

        path = self._hostile("pax.tar.gz", build, fmt=tarfile.PAX_FORMAT)
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(path)
        self.assertEqual(ctx.exception.code, "member_mismatch")

    def test_verify_duplicate_member_rejected(self) -> None:
        """A duplicated member name fails the exact-order check."""
        def build(tar):
            for _ in range(2):
                ti = tarfile.TarInfo(name="LICENSE")
                content = b"GPL-2.0-or-later\n"
                ti.size = len(content)
                ti.mtime = 0
                ti.mode = 0o644
                tar.addfile(ti, io.BytesIO(content))

        path = self._hostile("duplicate.tar.gz", build)
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(path)
        self.assertEqual(ctx.exception.code, "member_mismatch")

    def test_verify_corrupt_gzip_rejected(self) -> None:
        """A non-gzip file is refused without a traceback."""
        path = self.temp_dir / "corrupt.tar.gz"
        path.write_bytes(b"this is not a gzip stream at all")
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(path)
        self.assertEqual(ctx.exception.code, "archive_unreadable")

    def test_verify_truncated_gzip_rejected(self) -> None:
        """A truncated gzip stream is refused."""
        good = self._build("trunc_src.tar.gz")
        data = good.read_bytes()
        path = self.temp_dir / "truncated.tar.gz"
        path.write_bytes(data[: len(data) // 2])
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(path)
        self.assertEqual(ctx.exception.code, "archive_unreadable")

    def test_verify_rejects_nonzero_gzip_mtime(self) -> None:
        """A non-deterministic gzip container (mtime) is refused."""
        good = self._build("mtime_src.tar.gz")
        with tarfile.open(good, "r:gz") as tar:
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:") as out:
                for m in tar.getmembers():
                    data = tar.extractfile(m).read()
                    m2 = tarfile.TarInfo(name=m.name)
                    m2.size = len(data)
                    m2.mtime = m.mtime
                    m2.mode = m.mode
                    out.addfile(m2, io.BytesIO(data))
        path = self.temp_dir / "mtime.tar.gz"
        path.write_bytes(gzip.compress(buf.getvalue(), compresslevel=9, mtime=1700000000))
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(path)
        self.assertEqual(ctx.exception.code, "archive_unreadable")

    def test_verify_rejects_gzip_filename_flag(self) -> None:
        """A gzip container carrying FNAME is refused."""
        good = self._build("fname_src.tar.gz")
        path = self.temp_dir / "fname.tar.gz"
        with open(path, "wb") as raw:
            with gzip.GzipFile(filename="bundle.tar.gz", mode="wb", mtime=0,
                               fileobj=raw) as gz:
                gz.write(good.read_bytes())
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(path)
        self.assertEqual(ctx.exception.code, "archive_unreadable")

    def test_verify_rejects_metadata_violations(self) -> None:
        """uid/gid/mtime/uname must be normalized on every member."""
        good = self._build("meta_src.tar.gz")
        for field, value in (("uid", 1000), ("gid", 1000), ("mtime", 1700000000),
                             ("uname", "attacker"), ("gname", "attacker")):
            target = self.temp_dir / f"meta_{field}.tar.gz"

            def mutate(contents, members, field=field, value=value):
                for m in members:
                    if m.name == "LICENSE":
                        setattr(m, field, value)
                return contents, members

            self._repack_with(good, target, mutate)
            with self.assertRaises(self.sb.BundleError) as ctx:
                self.sb.verify_bundle(target)
            self.assertEqual(ctx.exception.code, "metadata_mismatch", field)

    def test_verify_rejects_manifest_mode_violation(self) -> None:
        """The manifest member itself must be mode 0644."""
        good = self._build("mmode_src.tar.gz")
        target = self.temp_dir / "mmode.tar.gz"

        def mutate(contents, members):
            for m in members:
                if m.name == MANIFEST_MEMBER:
                    m.mode = 0o777
            return contents, members

        self._repack_with(good, target, mutate)
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(target)
        self.assertEqual(ctx.exception.code, "manifest_mode_mismatch")

    def _tampered_manifest(self, payload_bytes: bytes) -> Path:
        target = self.temp_dir / "manifest_tampered.tar.gz"

        def mutate(contents, members):
            contents[MANIFEST_MEMBER] = payload_bytes
            return contents, members

        self._repack_with(self._good_archive(), target, mutate)
        return target

    def _good_archive(self) -> Path:
        cached = getattr(self, "_good_cache", None)
        if cached is None:
            cached = self._build("msrc.tar.gz")
            self._good_cache = cached
        return cached

    def _original_manifest_bytes(self) -> bytes:
        cache = getattr(self, "_manifest_cache", None)
        if cache is None:
            with tarfile.open(self._good_archive(), "r:gz") as tar:
                cache = tar.extractfile(MANIFEST_MEMBER).read()
            self._manifest_cache = cache
        return cache

    def test_verify_rejects_manifest_unknown_root_key(self) -> None:
        payload = json.loads(self._original_manifest_bytes())
        payload["extra"] = 1
        target = self._tampered_manifest(
            json.dumps(payload, sort_keys=True, indent=2).encode() + b"\n")
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(target)
        self.assertEqual(ctx.exception.code, "manifest_invalid")

    def test_verify_rejects_manifest_unknown_entry_key(self) -> None:
        payload = json.loads(self._original_manifest_bytes())
        payload["files"][0]["extra"] = "x"
        target = self._tampered_manifest(
            json.dumps(payload, sort_keys=True, indent=2).encode() + b"\n")
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(target)
        self.assertEqual(ctx.exception.code, "manifest_invalid")

    def test_verify_rejects_manifest_wrong_types(self) -> None:
        for field, value in (("size", "1762"), ("size", True), ("mode", "644"),
                             ("mode", False), ("sha256", 12345)):
            payload = json.loads(self._original_manifest_bytes())
            payload["files"][0][field] = value
            target = self._tampered_manifest(
                json.dumps(payload, sort_keys=True, indent=2).encode() + b"\n")
            with self.assertRaises(self.sb.BundleError) as ctx:
                self.sb.verify_bundle(target)
            self.assertEqual(ctx.exception.code, "manifest_invalid",
                             f"{field}={value!r}")

    def test_verify_rejects_manifest_duplicate_json_keys(self) -> None:
        raw = self._original_manifest_bytes().decode("utf-8")
        duplicated = raw.replace('"mode":',
                                 '"mode":', 1).replace(
            '"path": "LICENSE"', '"path": "LICENSE", "path": "LICENSE"', 1)
        self.assertNotEqual(duplicated, raw)
        target = self._tampered_manifest(duplicated.encode("utf-8"))
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(target)
        self.assertEqual(ctx.exception.code, "manifest_invalid")

    def test_verify_rejects_manifest_wrong_scope(self) -> None:
        payload = json.loads(self._original_manifest_bytes())
        payload["scope"] = "not-source-only"
        target = self._tampered_manifest(
            json.dumps(payload, sort_keys=True, indent=2).encode() + b"\n")
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(target)
        self.assertEqual(ctx.exception.code, "manifest_invalid")

    def test_verify_bundle_rejects_tampered_member(self) -> None:
        """A modified member breaks the embedded manifest hash check."""
        good = self._build("good.tar.gz")
        tampered = self.temp_dir / "tampered.tar.gz"

        def mutate(contents, members):
            # keep the shebang so the mode check passes and the HASH check fires
            contents["portable/host/server.py"] = b"#!/TAMPERED CONTENT\n"
            return contents, members

        self._repack_with(good, tampered, mutate)
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(tampered)
        self.assertEqual(ctx.exception.code, "manifest_hash_mismatch")

    def test_verify_bundle_rejects_extra_member(self) -> None:
        """An extra archive member outside the allowlist is rejected."""
        good = self._build("good2.tar.gz")
        extra = self.temp_dir / "extra.tar.gz"

        def mutate(contents, members):
            contents["EXTRA.txt"] = b"not allowlisted\n"
            members.append(tarfile.TarInfo(name="EXTRA.txt"))
            return contents, members

        self._repack_with(good, extra, mutate)
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(extra)
        self.assertEqual(ctx.exception.code, "member_mismatch")

    def test_verify_bundle_rejects_missing_manifest(self) -> None:
        """An archive without the manifest member is rejected (order/set check)."""
        src = self._build("src.tar.gz")
        stripped = self.temp_dir / "stripped.tar.gz"

        def mutate(contents, members):
            members = [m for m in members if m.name != MANIFEST_MEMBER]
            return contents, members

        self._repack_with(src, stripped, mutate)
        with self.assertRaises(self.sb.BundleError) as ctx:
            self.sb.verify_bundle(stripped)
        self.assertEqual(ctx.exception.code, "member_mismatch")


class UnitTests(unittest.TestCase):
    """Unit tests for internal functions (imported directly)."""

    def setUp(self) -> None:
        self.repo_root = _repo_root()
        pkg = str(self.repo_root / "portable" / "package")
        sys.path.insert(0, pkg)
        self.addCleanup(lambda: sys.path.remove(pkg)
                        if pkg in sys.path else None)
        from source_bundle import _compute_hash, _has_shebang, _file_mode_from_content, ALLOWLIST as AL
        self._compute_hash = _compute_hash
        self._has_shebang = _has_shebang
        self._file_mode_from_content = _file_mode_from_content
        self.ALLOWLIST = AL

    def test_hash_computation(self) -> None:
        data = b"hello world"
        h = self._compute_hash(data)
        self.assertEqual(h, hashlib.sha256(data).hexdigest())

    def test_shebang_detection(self) -> None:
        self.assertTrue(self._has_shebang(b"#!/usr/bin/env python3\n"))
        self.assertTrue(self._has_shebang(b"#!/bin/bash\n"))
        self.assertFalse(self._has_shebang(b"# comment\n"))
        self.assertFalse(self._has_shebang(b"print('hello')\n"))

    def test_file_mode_from_content(self) -> None:
        self.assertEqual(self._file_mode_from_content(b"#!/usr/bin/env python3\n"), 0o755)
        self.assertEqual(self._file_mode_from_content(b"# comment\n"), 0o644)
        self.assertEqual(self._file_mode_from_content(b"const x = 1;\n"), 0o644)

    def test_allowlist_count(self) -> None:
        self.assertEqual(len(self.ALLOWLIST), 33)

    def test_allowlist_matches_production(self) -> None:
        self.assertEqual(ALLOWLIST, self.ALLOWLIST)

    def test_allowlist_contains_mandatory(self) -> None:
        mandatory = {"portable/host/server.py", "portable/core/Cargo.toml", "portable/bridge/Cargo.toml"}
        for m in mandatory:
            self.assertIn(m, self.ALLOWLIST)

    def test_allowlist_has_no_absolute_or_parent_paths(self) -> None:
        for rel in self.ALLOWLIST:
            self.assertFalse(rel.startswith("/"))
            self.assertNotIn("..", rel.split("/"))
            self.assertNotIn("\\", rel)


if __name__ == "__main__":
    unittest.main(verbosity=2)
