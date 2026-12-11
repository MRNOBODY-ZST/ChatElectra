"""Build and test an identified revision in a fresh checkout and retain the software evidence."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from time import monotonic


REPO = Path(__file__).resolve().parents[1]


def output(command, cwd):
    return subprocess.check_output(command, cwd=cwd, encoding="utf-8", errors="replace").strip()


def verify(directory, revision, expected_sha):
    commit = output(["git", "rev-parse", "--verify", "--end-of-options", revision + "^{commit}"], REPO)
    directory.mkdir(parents=True, exist_ok=False)
    report = {"scope": "clean software checkout", "commit": commit, "checks": [],
              "platform": platform.platform(), "python": platform.python_version()}
    try:
        npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
        if not npm:
            raise ValueError("npm is required")
        report.update(node=output(["node", "--version"], REPO), npm=output([npm, "--version"], REPO))
        with tempfile.TemporaryDirectory(prefix="chatelectra-checkout-") as work:
            checkout = Path(work) / "repo"
            subprocess.run(["git", "clone", "--local", "--quiet", "--no-checkout", str(REPO), str(checkout)], check=True)
            subprocess.run(["git", "-C", str(checkout), "checkout", "--quiet", "--detach", commit], check=True)
            if output(["git", "rev-parse", "HEAD"], checkout) != commit:
                raise ValueError("Unexpected checkout revision")
            # Keep developer-cached source boards and private KBs out of the software-only result.
            cache = Path(work) / "cache"
            cache.mkdir()
            test_env = {**os.environ, "PYTHONUTF8": "1", "LOCALAPPDATA": str(cache), "XDG_CACHE_HOME": str(cache),
                        "CHATELECTRA_KB_LIBRARY": str(cache / "library.sqlite3")}
            scripts = sorted(p.relative_to(checkout).as_posix() for p in (checkout / "evaluation").glob("*.test.mjs"))
            skill_tests = sorted(p.relative_to(checkout).as_posix() for p in (checkout / ".agents/skills").rglob("*.test.mjs"))
            if not scripts:
                raise ValueError("This revision has no supported evaluation test suite")
            suites = ["evaluation", "knowledge", "companion"]
            if any((checkout / "tests").glob("test_*.py")):
                suites.append("tests")
            checks = [
                ("dependency-install", [npm, "--prefix", "extension", "ci", "--no-audit", "--fund=false"]),
                ("extension-build", [npm, "--prefix", "extension", "run", "build"]),
                ("extension-tests", [npm, "--prefix", "extension", "test"]),
                ("evaluation-node", ["node", "--test", *scripts]),
                ("geometry-microtasks", ["node", "evaluation/microtasks.mjs"]),
            ]
            if skill_tests:
                checks.append(("skill-scripts", ["node", "--test", *skill_tests]))
            checks.extend((name, [sys.executable, "-m", "unittest", "discover", "-s", name]) for name in suites)
            if any((checkout / "extension/scripts").glob("test_*.py")):
                checks.append(("harness-scripts", [sys.executable, "-m", "unittest", "discover", "-s", "extension/scripts"]))
            for name, command in checks:
                log = directory / (name + ".log")
                print(f"Checking {name}", file=sys.stderr, flush=True)
                start = monotonic()
                with log.open("xb") as stream:
                    result = subprocess.run(command, cwd=checkout, env=test_env if name in (*suites, "harness-scripts") else None,
                                            stdout=stream, stderr=subprocess.STDOUT)
                report["checks"].append({"name": name, "exitCode": result.returncode, "log": log.name,
                                         "seconds": round(monotonic() - start, 3),
                                         "logSha256": hashlib.sha256(log.read_bytes()).hexdigest()})
                if result.returncode:
                    raise ValueError(f"{name} exited with {result.returncode}, see {log.name}")
            packages = list((checkout / "extension/build").glob("*.eext"))
            if len(packages) != 1:
                raise ValueError("Expected one freshly built .eext")
            path = packages[0]
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            report["package"] = {"name": path.name, "sha256": sha, "expectedSha256": expected_sha}
            if expected_sha and expected_sha != sha:
                raise ValueError("Built .eext differs from supplied release SHA-256")
            shutil.copyfile(path, directory / path.name)
        report["status"] = "passed"
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        report.update(status="failed", reason=str(exc))
    (directory / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New output directory for logs, report and built .eext")
    parser.add_argument("--revision", default="HEAD", help="Commit, branch or locally available tag")
    parser.add_argument("--sha256", help="Optional expected release package digest")
    args = parser.parse_args()
    if args.sha256 and not re.fullmatch("[0-9A-Fa-f]{64}", args.sha256):
        parser.error("--sha256 requires 64 hexadecimal characters")
    try:
        receipt = verify(args.directory.absolute(), args.revision, args.sha256.lower() if args.sha256 else None)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(receipt, ensure_ascii=True, indent=2))
    sys.exit(int(receipt["status"] != "passed"))
