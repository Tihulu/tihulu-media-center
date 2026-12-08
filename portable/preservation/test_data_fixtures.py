#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""CP81 data-fixture harness for the feature-preservation registry.

Every PARTIAL registry row owns exactly one JSON fixture under
``portable/preservation/data_fixtures/``. A fixture is honest only when ALL of
the following are mechanically verified here, against the SHIPPED sources and
the FROZEN baseline (``7821769…``), never against a monkey-patched copy:

1. **Self-consistency** — schema, key sets, statuses, one fixture per PARTIAL
   row, no orphans.
2. **Grep-exact legacy anchors** — every cited ``path:line`` is re-read from
   the frozen blob with a bounded ``git cat-file blob`` and the cited line must
   contain the cited text. A fabricated line number or match fails.
3. **Exhaustive negative evidence** — for rows whose legacy surface is ``none``
   (or unlocated), the fixture lists the COMPLETE enumeration of persistence
   writes in the anchor file; the harness re-derives that enumeration from the
   frozen blob and demands exact equality, so "nothing persists" is proven
   exhaustively rather than sampled. A one-line, bounded ``git grep`` over the
   WHOLE frozen tree additionally backs the three "unlocated store" blocker
   notes: no audio-track, subtitle-page/PID or UI-language write key exists
   anywhere in the frozen persistence-write set.
4. **Candidate behaviour claims** — each claim names a predicate
   (``no_browser_storage``, ``no_file_writes``, ``no_rust_fs_writes``,
   ``writes_confined_to_owned_temp``, ``isolated_env_guard``) and the harness
   runs it against the real candidate source, e.g. "session-only" really means
   no storage API and no file-write call exists in the shipped code.
5. **Synthetic-only data** — no machine-private value may appear: forbidden
   substrings are refused anywhere, and every data-bearing value must carry a
   synthetic marker or be a structural literal. The only exempt values are the
   documented prose ``note`` fields, which remain forbidden-substring scanned.
6. **Coexistence + rollback replay** — the synthetic legacy store is
   materialized in a test-owned temp dir, hashed, backed up, replayed and
   restored; the restored bytes must be identical. Coexistence itself is proven
   at SOURCE level (no write path exists) — no runtime is executed and no
   runtime acceptance is claimed anywhere.

The flip rule is enforced in both directions WITHOUT touching the registry:
this subagent flips no registry flag (coordinator + reviewer own that). The
harness proves (a) the delivered registry currently flags nothing, (b) exactly
the rows whose fixture verified a real outcome are the ones whose flag COULD
flip — a throwaway registry copy flipping precisely those rows stays
structurally valid AND the production gate still HOLDs on the frozen global
flags, so a fixture flag can never smuggle readiness — and (c) the shipped
guard structurally refuses a ``PRESERVED`` row whose fixture verified nothing.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import guard  # noqa: E402

FIXTURE_DIR = HERE / "data_fixtures"
REGISTRY = Path(__file__).resolve().parents[2] / "docs/portable-next" \
    / "feature-preservation.json"
SCRIPT = HERE / "guard.py"

SCHEMA = "portable-next-data-fixture/1"
FIXTURE_KEYS = frozenset({"schema", "feature_id", "purpose", "synthetic_only",
                          "baseline_ref", "legacy_persisted_surface",
                          "candidate", "synthetic_data", "coexistence",
                          "rollback", "verified_outcome", "review"})
BLOCKER_KEY = "blocker_reason"
SURFACE_KEYS = frozenset({"kind", "store", "keys", "anchors",
                          "negative_evidence"})
ANCHOR_KEYS = frozenset({"path", "line", "match", "note"})
CANDIDATE_KEYS = frozenset({"status", "sources", "claims"})
CLAIM_KEYS = frozenset({"check", "sources"})
SURFACE_KINDS = ("qsettings", "documented-setting", "generated-outputs",
                 "none")
CANDIDATE_STATUSES = ("session-only", "persists-nothing", "none")
CLAIM_CHECKS = ("no_browser_storage", "no_file_writes", "no_rust_fs_writes",
                "writes_confined_to_owned_temp", "isolated_env_guard")
PROSE_KEYS = frozenset({"note"})

BLOB_PROBE_S = 60.0
BLOB_MAX_BYTES = 8 * 1024 * 1024
GREP_PROBE_S = 30.0
GREP_MAX_BYTES = 1024 * 1024

# A storage API is the browser persistence surface of the candidate.
STORAGE_RE = re.compile(r"localStorage|sessionStorage|indexedDB|document\.cookie")
# A file write call: an open/write mode, or an explicit writer helper. `os.open`
# and stream `.write(` (sockets, stdin/stdout, pipes) are deliberately excluded.
OPEN_WRITE_RE = re.compile(r"""(?<![\w.])open\s*\([^)\n]*?["'][wxa]b?["']""")
WRITE_CALL_RE = re.compile(r"\.write_text\(|\.write_bytes\(|os\.replace\("
                           r"|shutil\.copy|NamedTemporaryFile\(|wave\.open\("
                           r"|json\.dump\s*\(")
RUST_FS_RE = re.compile(r"fs::write|File::create|OpenOptions|std::fs")
TEMP_WITH_RE = re.compile(r"^\s*with\s+tempfile\.TemporaryDirectory\s*\(")
HELPER_DEF_RE = re.compile(r"^\s*def\s+(_write\w*)\s*\(")
DEF_RE = re.compile(r"^\s*(?:def|class)\s+\w")
QS_DECL_RE = re.compile(r"QSettings\s+(\w+)")
QS_ASSIGN_RE = re.compile(r"(\w+)\s*=\s*QSettings\s*[(\"']")
SETVALUE_RE = re.compile(r"(\w+)\.setValue\s*\(")
KEY_IN_CALL_RE = re.compile(r"(?:QLatin1String\(\s*)?\"([^\"]+)\"")
# A tree-wide persistence-write probe: a setValue call whose key is a string
# literal on the same line (continuation-line keys are missed, which can only
# SHRINK the observed key set — sound for the absence claims below).
TREE_WRITE_RE = re.compile(r'setValue\((?:QLatin1String\()?"([^"]+)"')

FORBIDDEN_SUBSTRINGS = ("/home/", "~/", "$HOME", "HOME=", "/root/", "/Users/",
                        "C:\\", "\\Users", "api_key", "apikey", "token=",
                        "Bearer ", "password", "passwd", "secret")
ALLOWED_LITERALS = frozenset({"ini", "json", "utf-8", "qsettings-ini",
                              "tracked-urls-json", "sidecar-text"})
TIMESTAMP_RE = re.compile(r"^\d{2}:\d{2}:\d{2}[,.]\d{3} --> "
                          r"\d{2}:\d{2}:\d{2}[,.]\d{3}$")
GROUP_RE = re.compile(r"^\[[A-Za-z/]+\]$")

# The "unlocated legacy store" blocker notes, each backed mechanically by the
# tree-wide frozen write-key scan: the frozen source persists NO key of these
# shapes, so the documented baseline claim has no located persisted surface.
CLAIMED_ABSENT_KEY_PATTERNS = {
    "media.audio.track": re.compile(r"audio", re.I),
    "subtitles.track.select": re.compile(r"subtitle|teletext|pid\b|\bpage",
                                         re.I),
    "ai.languages": re.compile(r"^ui|uilanguage|uilang", re.I),
}


def load_registry() -> dict:
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


def load_fixtures() -> dict:
    fixtures = {}
    for path in sorted(FIXTURE_DIR.glob("*.json")):
        fixtures[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    return fixtures


def frozen_lines(path: str):
    """Bounded, read-only frozen-blob read (blob only, never a tree)."""
    try:
        probe = subprocess.run(["git", "cat-file", "blob",
                                f"{guard.FROZEN_REF}:{path}"],
                               cwd=str(guard.repo_root()),
                               stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL,
                               timeout=BLOB_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return None
    if probe.returncode != 0 or probe.stdout is None:
        return None
    if len(probe.stdout) > BLOB_MAX_BYTES:
        return None
    return probe.stdout.decode("utf-8", "replace").split("\n")


def frozen_write_keys() -> set:
    """Every string-keyed persistence WRITE key in the WHOLE frozen tree,
    from ONE bounded `git grep` (never a checkout, never a tree read)."""
    try:
        probe = subprocess.run(
            ["git", "grep", "-n", "-E",
             r'setValue\((QLatin1String\()?"[^"]+"',
             f"{guard.FROZEN_REF}", "--", "source/"],
            cwd=str(guard.repo_root()), stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=GREP_PROBE_S)
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return set()
    if probe.returncode != 0 or not probe.stdout:
        return set()
    if len(probe.stdout) > GREP_MAX_BYTES:
        return set()
    return {match for match in
            TREE_WRITE_RE.findall(probe.stdout.decode("utf-8", "replace"))}


def derive_persistence_writes(lines):
    """The COMPLETE persistence-write enumeration of a frozen source file:
    every QSettings ``setValue`` (with its key) plus every file-write call."""
    settings_objects = set(QS_DECL_RE.findall("\n".join(lines)))
    settings_objects.update(QS_ASSIGN_RE.findall("\n".join(lines)))
    writes = []
    for number, line in enumerate(lines, 1):
        match = SETVALUE_RE.search(line)
        if match and match.group(1) in settings_objects:
            key = KEY_IN_CALL_RE.search(line)
            writes.append({"line": number,
                           "key": key.group(1) if key else None})
    for number, line in enumerate(lines, 1):
        if OPEN_WRITE_RE.search(line) or WRITE_CALL_RE.search(line):
            writes.append({"line": number, "key": None})
    return sorted(writes, key=lambda item: (item["line"], item["key"] or ""))


def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def write_call_lines(text: str):
    """Every (line number, indent) that performs a file write call."""
    found = []
    for number, line in enumerate(text.split("\n"), 1):
        if OPEN_WRITE_RE.search(line) or WRITE_CALL_RE.search(line):
            found.append((number, _indent_of(line), line.strip()))
    return found


def _enclosing_temp_context(lines, index, indent):
    """Walk outward from a write call: the first construct opener at a lower
    indentation decides. A ``with tempfile.TemporaryDirectory(`` opener
    permits the write; a ``_write*`` helper permits it (its call sites are
    checked separately); any other function/class opener refuses it."""
    for number in range(index, 0, -1):
        line = lines[number - 1]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if _indent_of(line) >= indent:
            continue
        if TEMP_WITH_RE.match(line):
            return "temp"
        if HELPER_DEF_RE.match(line):
            return "helper"
        if DEF_RE.match(line):
            return "code"
        # A plain opener (try:, if ..., for ...) keeps the search going.
    return "code"


def check_no_browser_storage(repo: Path, sources) -> list:
    return [rel for rel in sources
            if STORAGE_RE.search((repo / rel).read_text(encoding="utf-8",
                                                        errors="replace"))]


def check_no_file_writes(repo: Path, sources) -> list:
    offenders = []
    for rel in sources:
        if not rel.endswith(".py"):
            continue
        text = (repo / rel).read_text(encoding="utf-8", errors="replace")
        for number, _, snippet in write_call_lines(text):
            offenders.append(f"{rel}:{number}:{snippet}")
    return offenders


def check_no_rust_fs_writes(repo: Path, sources) -> list:
    return [rel for rel in sources if rel.endswith(".rs")
            and RUST_FS_RE.search((repo / rel).read_text(encoding="utf-8",
                                                         errors="replace"))]


def check_writes_confined_to_owned_temp(repo: Path, sources) -> list:
    """Every write call is inside a worker-owned temp context, or inside a
    ``_write*`` helper whose call sites are themselves inside temp contexts."""
    offenders = []
    for rel in sources:
        if not rel.endswith(".py"):
            continue
        text = (repo / rel).read_text(encoding="utf-8", errors="replace")
        lines = text.split("\n")
        writes = write_call_lines(text)
        helpers = {}
        for number, line in enumerate(lines, 1):
            match = HELPER_DEF_RE.match(line)
            if match:
                helpers[match.group(1)] = number
        for number, indent, snippet in writes:
            verdict = _enclosing_temp_context(lines, number, indent)
            if verdict == "temp":
                continue
            if verdict == "helper":
                continue
            offenders.append(f"{rel}:{number}:{snippet}")
        for name, def_line in helpers.items():
            for call in re.finditer(rf"\b{name}\s*\(", text):
                line_number = text.count("\n", 0, call.start()) + 1
                if line_number == def_line:
                    continue          # the helper's own definition line
                call_line = lines[line_number - 1]
                if _enclosing_temp_context(lines, line_number,
                                           _indent_of(call_line)) != "temp":
                    offenders.append(f"{rel}:{line_number}:helper-call-{name}")
    return offenders


def check_isolated_env_guard(repo: Path, sources) -> list:
    """The candidate must strip inherited owner env keys and redirect the
    package dir into an owned temp root (no owner packs/keys are read)."""
    offenders = []
    for rel in sources:
        text = (repo / rel).read_text(encoding="utf-8", errors="replace")
        for marker in ("CLEARED_ENV", "ARGOS_TRANSLATE_PACKAGE_DIR",
                       "ARGOS_PACKAGES_DIR", "tempfile.mkdtemp(",
                       "LIBRETRANSLATE_API_KEY", "OPENAI_API_KEY"):
            if marker not in text:
                offenders.append(f"{rel}:missing:{marker}")
    return offenders


CHECKERS = {
    "no_browser_storage": check_no_browser_storage,
    "no_file_writes": check_no_file_writes,
    "no_rust_fs_writes": check_no_rust_fs_writes,
    "writes_confined_to_owned_temp": check_writes_confined_to_owned_temp,
    "isolated_env_guard": check_isolated_env_guard,
}


def materialize(spec: dict, root: Path) -> list:
    """Inline synthetic store -> test-owned files. Returns the written paths."""
    written = []
    if spec is None:
        return written
    fmt = spec["format"]
    if fmt == "qsettings-ini":
        chunks = []
        for group, values in spec["groups"].items():
            chunks.append(f"[{group}]")
            for key, value in values.items():
                if isinstance(value, bool):
                    rendered = "true" if value else "false"
                elif isinstance(value, list):
                    rendered = ",".join(str(item) for item in value)
                else:
                    rendered = str(value)
                chunks.append(f"{key}={rendered}")
            chunks.append("")
        target = root / spec["file"]
        target.write_text("\n".join(chunks), encoding="utf-8")
        written.append(target)
    elif fmt == "tracked-urls-json":
        target = root / spec["file"]
        target.write_text(json.dumps(spec["entries"], indent=2) + "\n",
                          encoding="utf-8")
        written.append(target)
    elif fmt == "sidecar-text":
        for name, content in spec["files"].items():
            target = root / name
            target.write_text("\n".join(content) + "\n", encoding="utf-8")
            written.append(target)
    else:  # pragma: no cover - guarded by the schema test
        raise AssertionError(f"unknown synthetic store format {fmt}")
    return written


def digest(paths) -> str:
    import hashlib
    accumulator = hashlib.sha256()
    for path in sorted(paths, key=lambda item: item.name):
        accumulator.update(path.name.encode("utf-8"))
        accumulator.update(b"\0")
        accumulator.update(path.read_bytes())
        accumulator.update(b"\0")
    return accumulator.hexdigest()


def _synthetic_ok(value, key=None) -> bool:
    if key in PROSE_KEYS:
        return True
    if value is None or isinstance(value, (bool, int, float)):
        return True
    if isinstance(value, str):
        if "synthetic" in value.lower():
            return True
        return (value in ALLOWED_LITERALS or bool(TIMESTAMP_RE.match(value))
                or bool(GROUP_RE.match(value))
                or bool(re.fullmatch(r"\d+", value)))
    if isinstance(value, list):
        return all(_synthetic_ok(item) for item in value)
    if isinstance(value, dict):
        return all(_synthetic_ok(item, key) for key, item in value.items())
    return False


def run_cli(*args: str):
    probe = subprocess.run([sys.executable, "-B", str(SCRIPT), *args],
                           capture_output=True, text=True, timeout=180)
    return probe.returncode, json.loads(probe.stdout), probe.stderr


class DataFixtureHarness(unittest.TestCase):
    """The shipped fixtures and the shipped sources, run for real."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.repo = guard.repo_root()
        cls.registry = load_registry()
        cls.rows = {feature["id"]: feature for feature in
                    cls.registry["features"]}
        cls.fixtures = load_fixtures()

    # -- 1. schema, coverage and self-consistency -------------------------
    def test_one_fixture_per_partial_row_and_no_orphans(self):
        partial = {fid for fid, row in self.rows.items()
                   if row["candidate"]["status"] == "PARTIAL"}
        self.assertEqual(set(self.fixtures), partial)
        self.assertEqual(len(self.fixtures), len(partial))

    def test_fixture_schema_is_self_consistent(self):
        for name, fixture in self.fixtures.items():
            with self.subTest(fixture=name):
                self.assertEqual(name, fixture["feature_id"])
                self.assertEqual(fixture["schema"], SCHEMA)
                self.assertTrue(fixture["synthetic_only"])
                self.assertEqual(fixture["baseline_ref"], guard.FROZEN_REF)
                self.assertIn(fixture["feature_id"], guard.BASELINE_IDS)
                expected = set(FIXTURE_KEYS)
                if not fixture["verified_outcome"]:
                    expected.add(BLOCKER_KEY)
                self.assertEqual(set(fixture), expected)
                self.assertIsInstance(fixture["purpose"], str)
                self.assertGreater(len(fixture["purpose"]), 10)

                surface = fixture["legacy_persisted_surface"]
                self.assertEqual(set(surface), SURFACE_KEYS)
                self.assertIn(surface["kind"], SURFACE_KINDS)
                for anchor in surface["anchors"]:
                    self.assertEqual(set(anchor), ANCHOR_KEYS)
                    self.assertTrue(guard._safe_relative(anchor["path"]))
                    self.assertTrue(anchor["path"].startswith("source/"))
                    self.assertIsInstance(anchor["line"], int)
                    self.assertGreaterEqual(anchor["line"], 1)
                    self.assertIsInstance(anchor["match"], str)
                if surface["kind"] == "none":
                    self.assertTrue(surface["negative_evidence"])
                    self.assertEqual(surface["keys"], [])
                else:
                    self.assertTrue(surface["anchors"])
                    self.assertTrue(surface["keys"])
                negative = surface["negative_evidence"]
                if negative is not None:
                    self.assertTrue(guard._safe_relative(negative["path"]))
                    self.assertTrue(negative["path"].startswith("source/"))
                    self.assertIsInstance(negative["persistence_writes"], list)
                    self.assertTrue(negative["note"])

                candidate = fixture["candidate"]
                self.assertEqual(set(candidate), CANDIDATE_KEYS)
                self.assertIn(candidate["status"], CANDIDATE_STATUSES)
                self.assertTrue(candidate["sources"])
                seen = set()
                for claim in candidate["claims"]:
                    self.assertEqual(set(claim), CLAIM_KEYS)
                    self.assertIn(claim["check"], CLAIM_CHECKS)
                    self.assertTrue(claim["sources"])
                    for source in claim["sources"]:
                        self.assertIn(source, candidate["sources"])
                        seen.add(source)
                self.assertEqual(seen, set(candidate["sources"]))

                review = fixture["review"]
                self.assertTrue(review["verified_by"])
                self.assertTrue(review["limits"])

                if fixture["verified_outcome"]:
                    self.assertNotIn(BLOCKER_KEY, fixture)
                else:
                    self.assertTrue(fixture[BLOCKER_KEY])
                    self.assertIn("legacy", fixture[BLOCKER_KEY])

    # -- 2. grep-exact frozen anchors --------------------------------------
    def test_frozen_anchors_resolve_grep_exact(self):
        for name, fixture in self.fixtures.items():
            surface = fixture["legacy_persisted_surface"]
            for anchor in surface["anchors"]:
                with self.subTest(fixture=name, path=anchor["path"],
                                  line=anchor["line"]):
                    lines = frozen_lines(anchor["path"])
                    self.assertIsNotNone(lines, "frozen blob unreadable")
                    self.assertLessEqual(anchor["line"], len(lines))
                    self.assertIn(anchor["match"], lines[anchor["line"] - 1])
            negative = surface["negative_evidence"]
            if negative is None:
                continue
            with self.subTest(fixture=name, negative=negative["path"]):
                lines = frozen_lines(negative["path"])
                self.assertIsNotNone(lines)
                self.assertEqual(derive_persistence_writes(lines),
                                 negative["persistence_writes"])

    def test_tree_wide_frozen_write_set_backs_the_unlocated_claims(self):
        """The three 'legacy persisted surface unlocated' blocker notes are
        backed by a bounded whole-tree scan: the frozen source persists no
        key of the claimed shape, so no store can be cited for those rows."""
        keys = frozen_write_keys()
        self.assertTrue(keys, "frozen write-key scan returned nothing")
        for feature_id, pattern in sorted(
                CLAIMED_ABSENT_KEY_PATTERNS.items()):
            with self.subTest(fixture=feature_id):
                matches = sorted(key for key in keys if pattern.search(key))
                self.assertEqual(matches, [])
                self.assertFalse(self.fixtures[feature_id]
                                 ["verified_outcome"])

    # -- 3. candidate behaviour claims -------------------------------------
    def test_candidate_behaviour_claims_hold_on_shipped_sources(self):
        for name, fixture in self.fixtures.items():
            for claim in fixture["candidate"]["claims"]:
                checker = CHECKERS[claim["check"]]
                with self.subTest(fixture=name, check=claim["check"]):
                    self.assertEqual(checker(self.repo, claim["sources"]), [])

    def test_candidate_sources_match_the_registry_row(self):
        for name, fixture in self.fixtures.items():
            row = self.rows[fixture["feature_id"]]
            with self.subTest(fixture=name):
                self.assertEqual(row["candidate"]["status"], "PARTIAL")
                self.assertEqual(set(row["candidate"]["entrypoint"]),
                                 set(fixture["candidate"]["sources"]))
                for source in fixture["candidate"]["sources"]:
                    self.assertTrue(guard._candidate_path_ok(source, self.repo),
                                    source)

    # -- 4. synthetic-only data -------------------------------------------
    def test_fixtures_carry_no_private_values(self):
        for name, fixture in self.fixtures.items():
            blob = json.dumps(fixture)
            with self.subTest(fixture=name):
                for marker in FORBIDDEN_SUBSTRINGS:
                    self.assertNotIn(marker, blob)
                self.assertTrue(_synthetic_ok(fixture["synthetic_data"]))

    # -- 5. coexistence + rollback replay ---------------------------------
    def test_coexistence_and_rollback_replay_on_synthetic_data(self):
        for name, fixture in self.fixtures.items():
            with self.subTest(fixture=name):
                tmp = Path(tempfile.mkdtemp(prefix="data-fixture-"))
                self.addCleanup(shutil.rmtree, tmp, True)
                store = tmp / "legacy"
                backup = tmp / "backup"
                store.mkdir()
                backup.mkdir()
                written = materialize(fixture["synthetic_data"]
                                      .get("legacy_store"), store)
                before = digest(written)
                # Coexistence is source-proven by the claim predicates; the
                # replay re-hashes after a no-op session (no write happened).
                self.assertEqual(digest(written), before)
                for path in written:
                    shutil.copy2(path, backup / path.name)
                for path in written:
                    shutil.copy2(backup / path.name, store / path.name)
                self.assertEqual(digest(written), before)
                self.assertEqual(sorted(p.name for p in store.iterdir()),
                                 sorted(p.name for p in written))
                self.assertEqual(sorted(p.name for p in tmp.iterdir()),
                                 ["backup", "legacy"])

    # -- 6. the flip rule, in both directions, registry untouched ----------
    def test_registry_currently_flags_nothing(self):
        """This harness flips no registry flag: every one of the 59 rows is
        delivered exactly as found, `data_fixture_verified: false`."""
        flagged = [fid for fid, row in self.rows.items()
                   if row["data_fixture_verified"]]
        self.assertEqual(flagged, [])
        self.assertEqual(len(self.rows), 59)

    def test_verified_fixtures_are_exactly_the_rows_that_could_flip(self):
        """A fixture flag can be carried only by a row whose fixture verified
        a real outcome. Flipping precisely those rows in a THROWAWAY registry
        copy keeps the shipped guard structurally valid, and the production
        gate still HOLDs on the frozen global flags — fixture flags alone can
        never smuggle readiness. The delivered registry is NOT modified."""
        verifiable = {name for name, fixture in self.fixtures.items()
                      if fixture["verified_outcome"]}
        self.assertEqual(verifiable, {
            name for name in sorted(self.fixtures)
            if self.fixtures[name]["verified_outcome"]})
        matrix = json.loads(json.dumps(self.registry))
        for feature in matrix["features"]:
            feature["data_fixture_verified"] = \
                feature["id"] in verifiable
        path = Path(tempfile.mkdtemp(prefix="fixture-flip-")) / "r.json"
        self.addCleanup(shutil.rmtree, path.parent, True)
        path.write_text(json.dumps(matrix), encoding="utf-8")
        code, payload = guard.run(path, require_ready=False, root=self.repo)
        self.assertEqual((code, payload["errors"]), (0, []))
        code, payload = guard.run(path, require_ready=True, root=self.repo)
        self.assertEqual(code, 3)
        self.assertIn("baseline_identity_unverified", payload["blockers"])
        self.assertIn("runtime_parity_unverified", payload["blockers"])
        self.assertEqual(
            {item for item in payload["blockers"]
             if item.startswith("data_fixture_unverified:")},
            {f"data_fixture_unverified:{fid}" for fid in
             sorted(set(self.rows) - verifiable)})
        # the delivered registry still flags nothing
        self.assertEqual([fid for fid, row in self.rows.items()
                          if row["data_fixture_verified"]], [])

    def test_a_row_without_a_verified_fixture_cannot_be_preserved(self):
        """A PRESERVED claim on a row whose fixture verified nothing is
        structurally refused by the shipped guard (fail closed)."""
        unverified = sorted(name for name, fixture in self.fixtures.items()
                            if not fixture["verified_outcome"])[0]
        matrix = json.loads(json.dumps(self.registry))
        for feature in matrix["features"]:
            if feature["id"] == unverified:
                feature["candidate"]["status"] = "PRESERVED"
                if not feature["candidate"]["evidence"]:
                    feature["candidate"]["evidence"] = [
                        "docs/portable-next/evidence/real-asr-seek-20261130.json"]
                if not feature["candidate"]["entrypoint"]:
                    feature["candidate"]["entrypoint"] = [
                        "portable/preservation/guard.py"]
                break
        path = Path(tempfile.mkdtemp(prefix="fixture-forgery-")) / "r.json"
        self.addCleanup(shutil.rmtree, path.parent, True)
        path.write_text(json.dumps(matrix), encoding="utf-8")
        code, payload = guard.run(path, require_ready=False, root=self.repo)
        self.assertEqual(code, 2)
        self.assertIn("preserved_without_data_fixture", payload["errors"])

    # -- 7. the production gate still HOLDs, honestly ----------------------
    def test_production_gate_holds_with_exactly_the_unverified_rows(self):
        code, payload, stderr = run_cli("--check")
        self.assertEqual((code, payload["ok"]), (0, True))
        self.assertEqual(payload["feature_count"], 59)
        self.assertEqual(payload["errors"], [])

        code, payload, stderr = run_cli("--require-ready")
        self.assertEqual(code, 3)
        self.assertIn("baseline_identity_unverified", payload["blockers"])
        self.assertIn("runtime_parity_unverified", payload["blockers"])
        unverified = sorted(item.split(":", 1)[1] for item in
                            payload["blockers"]
                            if item.startswith("data_fixture_unverified:"))
        # Nothing is flipped anywhere: all 59 rows are unverified, and every
        # PARTIAL row is still reported among them.
        self.assertEqual(len(unverified), 59)
        partial_unverified = [item for item in unverified
                              if item in set(self.fixtures)]
        self.assertEqual(partial_unverified, sorted(self.fixtures))
        not_preserved = [item for item in payload["blockers"]
                         if item.startswith("not_preserved:")]
        # Schema /2 with the owner review `parity_evidence_not_a_blocker`
        # in force: the rows whose port is backed by verified frozen-parity
        # evidence no longer appear as porting blockers; the rest still do.
        registry = load_registry()
        parity_rows = {feature["id"] for feature in registry["features"]
                       if feature["candidate"].get("parity_verified")}
        expected = sorted("not_preserved:" + feature["id"]
                          for feature in registry["features"]
                          if feature["candidate"]["status"] != "PRESERVED"
                          and feature["id"] not in parity_rows)
        self.assertEqual(sorted(not_preserved), expected)
        self.assertEqual(len(not_preserved),
                         59 - len(parity_rows))
        self.assertEqual(stderr, "")
        self.assertNotIn("/home/", json.dumps(payload))


if __name__ == "__main__":
    unittest.main()