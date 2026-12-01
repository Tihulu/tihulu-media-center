"""Run isolated portable gates without models, downloads, or installed-app access."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]


def checks(lint=False):
    stages = []
    for crate in ("core", "bridge"):
        manifest = f"portable/{crate}/Cargo.toml"
        stages.append((f"{crate}-tests",
                       ["cargo", "test", "--offline", "--locked",
                        "--manifest-path", manifest, "--quiet"]))
        if lint:
            stages.append((f"{crate}-format",
                           ["cargo", "fmt", "--manifest-path", manifest, "--", "--check"]))
            stages.append((f"{crate}-clippy",
                           ["cargo", "clippy", "--offline", "--locked",
                            "--manifest-path", manifest, "--all-targets", "--", "-D", "warnings"]))
    for module in sorted((ROOT / "portable/ui").glob("*.js")):
        if not module.name.endswith(".test.js"):
            stages.append((f"syntax-{module.name}",
                           ["node", "--check", str(module.relative_to(ROOT))]))
    stages.extend([
        ("ui-tests", ["node", "--test", *[
            str(path.relative_to(ROOT))
            for path in sorted((ROOT / "portable/ui").glob("*.test.js"))
        ]]),
        ("bridge-build", ["cargo", "build", "--offline", "--locked",
                          "--manifest-path", "portable/bridge/Cargo.toml"]),
        ("host-real-rust-tests", [sys.executable, "-B", "portable/run_tests.py", "portable/host"]),
        ("analysis-worker-tests", [sys.executable, "-B", "portable/run_tests.py", "portable/analysis"]),
        ("analysis-session-tests", [sys.executable, "-B", "portable/run_tests.py", "portable/session"]),
        ("translation-contract-tests", [sys.executable, "-B", "portable/run_tests.py", "portable/translation"]),
        ("source-archive-contract-tests", [sys.executable, "-B", "portable/run_tests.py", "portable/package"]),
        ("feature-preservation-contract-tests", [sys.executable, "-B", "portable/run_tests.py", "portable/preservation"]),
        ("feature-preservation-registry-integrity", [sys.executable, "-B", "portable/preservation/guard.py", "--check"]),
    ])
    return stages


def run(lint=False):
    evidence = {"scope": "portable synthetic contracts and host/Rust integration",
                "application_runtime_acceptance": False,
                "feature_preservation_readiness_evaluated": False, "stages": []}
    environment = dict(os.environ, TIHULU_REQUIRE_BRIDGE="1", PYTHONDONTWRITEBYTECODE="1",
                       PYTHONWARNINGS="always::ResourceWarning")
    for name, command in checks(lint):
        start = time.perf_counter()
        try:
            result = subprocess.run(command, cwd=ROOT, env=environment,
                                    capture_output=True, text=True, timeout=120)
            leaked_resource = "ResourceWarning:" in result.stdout + result.stderr
            item = {"name": name, "exit_code": result.returncode or int(leaked_resource),
                    "seconds": round(time.perf_counter()-start, 3)}
            if leaked_resource:
                item["error"] = "resource_warning"
            if item["exit_code"]:
                # Small diagnostics only; never dump full logs or private machine state.
                item["diagnostic_tail"] = (result.stdout + result.stderr).splitlines()[-40:]
        except subprocess.TimeoutExpired as error:
            def text(value):
                return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value or ""
            item = {"name": name, "exit_code": 1, "error": "stage_timed_out",
                    "diagnostic_tail": (text(error.stdout) + text(error.stderr)).splitlines()[-40:]}
        except OSError:
            item = {"name": name, "exit_code": 1,
                    "error": "tool_missing"}
        evidence["stages"].append(item)
        if item["exit_code"]:
            evidence["passed"] = False
            return evidence
    evidence["passed"] = True
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lint", action="store_true",
                        help="also run offline Rust Clippy and formatting gates")
    args = parser.parse_args()
    report = run(args.lint)
    print(json.dumps(report, indent=2))
    sys.exit(0 if report["passed"] else 1)
