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


def counters(items, labels):
    result = {}
    for label, number in items:
        if label not in labels or labels[label] in result or not number.isdecimal():
            raise ValueError("Invalid or duplicate test counter")
        result[labels[label]] = int(number)
    return result


def unittest_counts(text):
    matches = re.findall(r"^Ran (\d+) tests? in \d+(?:\.\d+)?s\s+"
                         r"(OK|FAILED|NO TESTS RAN)(?: \(([^()\n]+)\))?[ \t]*$", text, re.M)
    if len(matches) != 1:
        raise ValueError("Expected one unittest summary")
    total, status, detail = matches[0]
    labels = {"skipped":"skipped", "failures":"failed", "errors":"errors",
              "expected failures":"expectedFailures", "unexpected successes":"unexpectedSuccesses"}
    values = counters((part.split("=") for part in detail.split(", ") if part), labels)
    failed = any(values.get(k) for k in ("failed","errors","unexpectedSuccesses"))
    if failed != (status == "FAILED") or (status == "NO TESTS RAN" and int(total)):
        raise ValueError("Inconsistent unittest verdict")
    # A single method can emit several subtest failures or errors.
    passed = None if failed else int(total) - sum(values.values())
    return {"total":int(total), "passed":passed, "failed":0, "skipped":0, **values}


def node_counts(text):
    # Node uses both TAP (#) and the spec reporter (ℹ) in supported releases.
    labels = {"tests":"total", "pass":"passed", "fail":"failed",
              "skipped":"skipped", "cancelled":"cancelled", "todo":"todo"}
    items = re.findall(r"^[ \t]*[#ℹ] (tests|pass|fail|skipped|cancelled|todo) (\d+)[ \t]*$", text, re.M)
    values = counters(items, labels)
    if len(values) != len(labels):
        raise ValueError("Incomplete Node test summary")
    return values


def vitest_counts(text):
    matches = re.findall(r"^[ \t]*Tests[ \t]+(.+?) \((\d+)\)[ \t]*$", text, re.M)
    if len(matches) != 1:
        raise ValueError("Expected one Vitest summary")
    detail, total = matches[0]
    labels = {name:name for name in ("passed","failed","skipped","todo")}
    items = (part.split()[::-1] for part in detail.split("|"))
    return {"total":int(total), "passed":0, "failed":0, "skipped":0, **counters(items, labels)}


def geometry_counts(text):
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("Expected geometry JSON object")
    total, passed, cases = data.get("cases"), data.get("passed"), data.get("results")
    if (type(total) is not int or type(passed) is not int or not isinstance(cases, list) or len(cases) != total
            or not all(isinstance(c, dict) and type(c.get("passed")) is bool for c in cases)
            or sum(c["passed"] for c in cases) != passed):
        raise ValueError("Geometry summary contradicts case results")
    return {"total":total, "passed":passed, "failed":total-passed, "skipped":0}


def test_counts(name, text):
    parser = {"extension-tests":vitest_counts, "evaluation-node":node_counts, "skill-scripts":node_counts,
              "geometry-microtasks":geometry_counts}.get(name, unittest_counts)
    text = re.sub(r"\x1b\[[0-9;]*m", "", text).replace("\r\n", "\n")
    try:
        values = parser(text)
        if values["passed"] is not None:
            outcomes = [n for key,n in values.items() if key != "total"]
            if min(outcomes) < 0 or sum(outcomes) != values["total"]:
                raise ValueError("Test counts do not add up")
        return values
    except ValueError as exc:
        return {"total":None, "passed":None, "skipped":None, "failed":None, "reason":str(exc)}


def test_issue(counts):
    if counts["total"] is None:
        return counts["reason"]
    if any(counts.get(k) for k in ("failed","errors","unexpectedSuccesses","cancelled")):
        return "Failed or cancelled tests"
    if not counts["passed"]:
        return "No passing tests"
    return None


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
                raw = log.read_bytes()
                check = {"name": name, "exitCode": result.returncode, "log": log.name,
                         "seconds": round(monotonic() - start, 3), "logSha256": hashlib.sha256(raw).hexdigest()}
                report["checks"].append(check)
                if name not in ("dependency-install", "extension-build"):
                    check["counts"] = test_counts(name, raw.decode("utf-8", errors="replace"))
                if result.returncode:
                    raise ValueError(f"{name} exited with {result.returncode}, see {log.name}")
                if "counts" in check and (issue := test_issue(check["counts"])):
                    raise ValueError(f"{name}: {issue}, see {log.name}")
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
