"""Installer regression tests use private temporary HOME and fake networking.

They never execute the installed program or touch a real installation.
"""
import hashlib
import os
from pathlib import Path
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "installer/install-playback-checkpoint.sh"
ARCHIVE = ROOT / "versions/v0.2.4-playback-20261128/current.AppDir.tar"
EXPECTED = "91f2314f610689918ee14af8a938ed5f564db57bd5043bf229f1d2034cc11591"


@pytest.fixture
def sandbox(tmp_path):
    home = tmp_path / "private home"
    home.mkdir()
    tools = tmp_path / "tools"
    tools.mkdir()
    curl = tools / "curl"
    curl.write_text("""#!/usr/bin/env python3
import json, os, pathlib, shutil, sys
args = sys.argv[1:]
pathlib.Path(os.environ["TEST_CURL_ARGS"]).write_text(json.dumps(args))
if os.environ.get("TEST_NETWORK_FAIL"):
    raise SystemExit(28)
destination = args[args.index("--output")+1]
shutil.copyfile(os.environ["TEST_ARCHIVE"], destination)
""")
    curl.chmod(0o700)
    env = os.environ.copy()
    env.update(HOME=str(home), PATH=f"{tools}:/usr/bin:/bin",
               TEST_ARCHIVE=str(ARCHIVE), TEST_CURL_ARGS=str(tmp_path / "curl.json"))
    return tmp_path, env


def run(env, destination, script=SCRIPT):
    return subprocess.run(["/bin/bash", str(script), "--destination", str(destination)],
                          env=env, text=True, capture_output=True, timeout=20)


def no_staging(parent):
    assert not list(parent.glob(".playback-staging.*"))


def test_verified_install_and_no_overwrite_on_second_run(sandbox):
    root, env = sandbox
    assert hashlib.sha256(ARCHIVE.read_bytes()).hexdigest() == EXPECTED
    destination = root / "new version"
    first = run(env, destination)
    assert first.returncode == 0, first.stderr
    assert (destination / "AppRun").is_file()
    sentinel = destination / "owner-file"
    sentinel.write_text("preserve me")
    result = run(env, destination)
    assert result.returncode != 0
    assert sentinel.read_text() == "preserve me"
    no_staging(root)


@pytest.mark.parametrize("payload", [b"", b"truncated archive", b"not the approved archive"])
def test_bad_checksum_never_extracts_or_reports_success(sandbox, payload):
    root, env = sandbox
    bad = root / "bad.tar"
    bad.write_bytes(payload)
    env["TEST_ARCHIVE"] = str(bad)
    destination = root / "cancelled"
    result = run(env, destination)
    assert result.returncode != 0
    assert not destination.exists()
    assert "installed into" not in result.stdout
    no_staging(root)


def test_network_failure_preserves_existing_sibling(sandbox):
    root, env = sandbox
    previous = root / "working-version"
    previous.mkdir()
    (previous / "owner-file").write_text("unchanged")
    env["TEST_NETWORK_FAIL"] = "1"
    result = run(env, root / "new-version")
    assert result.returncode != 0
    assert (previous / "owner-file").read_text() == "unchanged"
    assert not (root / "new-version").exists()
    no_staging(root)
    import json
    args = json.loads(Path(env["TEST_CURL_ARGS"]).read_text())
    assert args[args.index("--connect-timeout")+1] == "10"
    assert args[args.index("--max-time")+1] == "120"
    assert args[args.index("--proto")+1] == "=https"


def test_symlink_destination_parent_is_refused_before_download(sandbox):
    root, env = sandbox
    protected = root / "protected"
    protected.mkdir()
    link = root / "link"
    link.symlink_to(protected, target_is_directory=True)
    result = run(env, link / "new-version")
    assert result.returncode != 0
    assert not list(protected.iterdir())
    assert not Path(env["TEST_CURL_ARGS"]).exists()


def test_existing_empty_directory_is_not_replaced(sandbox):
    root, env = sandbox
    destination = root / "existing-empty"
    destination.mkdir()
    result = run(env, destination)
    assert result.returncode != 0
    assert list(destination.iterdir()) == []
    assert not Path(env["TEST_CURL_ARGS"]).exists()


@pytest.mark.parametrize("kind", ["traversal", "symlink", "duplicate"])
def test_archive_member_validation_before_extraction(sandbox, kind):
    import io
    import tarfile
    root, env = sandbox
    archive = root / "hostile.tar"
    with tarfile.open(archive, "w") as tar:
        app = tarfile.TarInfo("AppDir/AppRun")
        app.size = 1
        app.mode = 0o700
        tar.addfile(app, io.BytesIO(b"x"))
        if kind == "traversal":
            member = tarfile.TarInfo("AppDir/../../outside")
        elif kind == "symlink":
            member = tarfile.TarInfo("AppDir/link")
            member.type = tarfile.SYMTYPE
            member.linkname = "../../outside"
        else:
            member = tarfile.TarInfo("AppDir/AppRun")
        tar.addfile(member)
    # Test-only copy pins this synthetic archive so validation itself is
    # exercised. The shipped installer has no environment/hash override.
    fixture = root / "fixture-installer.sh"
    fixture.write_text(SCRIPT.read_text().replace(
        EXPECTED, hashlib.sha256(archive.read_bytes()).hexdigest()))
    env["TEST_ARCHIVE"] = str(archive)
    result = run(env, root / "cancelled", script=fixture)
    assert result.returncode != 0
    assert "Unsafe archive member" in result.stderr
    assert not (root / "cancelled").exists()
    assert not (root / "outside").exists()
    no_staging(root)


def test_destination_race_preserves_directory_created_after_preflight(sandbox):
    root, env = sandbox
    tools = Path(env["PATH"].split(":")[0])
    mv = tools / "mv"
    mv.write_text("""#!/usr/bin/env python3
import os, pathlib, sys
destination = pathlib.Path(sys.argv[-1])
destination.mkdir()
(destination / "owner-file").write_text("race winner must survive")
os.execv("/usr/bin/mv", ["/usr/bin/mv", *sys.argv[1:]])
""")
    mv.chmod(0o700)
    destination = root / "race"
    result = run(env, destination)
    assert result.returncode != 0
    assert (destination / "owner-file").read_text() == "race winner must survive"
    assert not (destination / "AppRun").exists()
    no_staging(root)
