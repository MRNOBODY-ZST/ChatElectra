"""Serially finish the pinned v2 worktrees, preserving every previously scored receipt."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from time import sleep

from holdout import MANIFEST, ROOT, digest, run_matrix


PINS = ("31527b6bda0c62c8c4206d402279a6b2516602c4", "5269daf2dbbfc44cbb923d5656f0bab736a95989")


def slots():
    for board in sorted(spec["id"] for spec in MANIFEST["boards"]):
        for index, mode in enumerate(MANIFEST["budget"]["modes"]):
            for trial in range(1, MANIFEST["budget"]["repetitions"] + 1):
                yield board, index, mode, trial


def ledger(output, boards):
    """Verify the published index before accepting any new receipts."""
    index_path = output / "runs.json"
    saved = json.loads(index_path.read_bytes()) if index_path.exists() else []
    if saved:
        run_matrix(saved, boards, output)
    rows = []
    for board, index, mode, trial in slots():
        path = output / f"{board}-r{index}" / f"{board}-{mode}-{trial}.json"
        if not path.exists():
            continue
        payload = path.read_bytes()
        data = json.loads(payload)
        identity = data["board"], data["mode"], data["trial"]
        if identity != (board, mode, trial) or data["runnerRevision"] != PINS[int(index != 0)]:
            raise ValueError(f"Unexpected slot or runner for {path}")
        row = {k: data[k] for k in ("board", "mode", "trial", "status", "maskedSha256", "wallSeconds")}
        row.update(evidenceFile=path.relative_to(output).as_posix(), evidenceSha256=digest(payload),
                   candidates=data.get("candidates", 1), replans=data.get("replans", 0))
        rows.append(row)
    if any(old not in rows for old in saved):
        raise ValueError("Previously indexed evidence changed")
    summary = run_matrix(rows, boards, output)
    if rows != saved or not index_path.exists():
        pending = output / "runs.json.pending"
        pending.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf8", newline="\n")
        pending.replace(index_path)
    return summary


def finish(r0, planners, output, pause_file=None):
    boards = json.loads((ROOT / "holdout-preflight.json").read_bytes())["boards"]
    for tree, pin in zip((r0, planners), PINS):
        if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=tree, text=True).strip() != pin:
            raise ValueError(f"Expected worktree revision {pin}")
        subprocess.run(["git", "diff", "--exit-code", "HEAD", "--", "evaluation", "extension", "companion"],
                       cwd=tree, check=True)
    output.mkdir(parents=True, exist_ok=True)
    ledger(output, boards)
    blocked_groups = set()
    for board, index, mode, trial in slots():
        group = output / f"{board}-r{index}"
        tag = f"{board}-{mode}-{trial}"
        target = group / (tag + ".json")
        if target.exists() or group in blocked_groups:
            continue
        trace = group / "stages" / (tag + ".json")
        if trace.exists():
            print("Unreconciled child; preserving", trace, flush=True)
            blocked_groups.add(group)
            continue
        if pause_file and pause_file.exists():
            print("Paused before", tag, "until the marker is removed", flush=True)
            while pause_file.exists():
                sleep(2)
        tree = r0 if index == 0 else planners
        cmd = [sys.executable, str(ROOT / "observe_native.py"), str(tree), "--board", board,
               "--mode", mode, "--trials", str(trial), "--resume", "--out", str(group)]
        child = subprocess.run(cmd, cwd=tree, stdout=subprocess.DEVNULL)
        if not target.exists():
            print(tag, "not finalized; see setup/child sidecars, exit", child.returncode, flush=True)
            blocked_groups.add(group)
            continue
        summary = ledger(output, boards)
        print(tag, json.loads(target.read_bytes())["status"], sum(s["observed"] for s in summary),
              "/", sum(s["planned"] for s in summary), flush=True)
    return ledger(output, boards)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--r0", type=Path, required=True)
    parser.add_argument("--planners", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ROOT / "holdout-v2")
    parser.add_argument("--pause-file", type=Path, help="Wait between slots while this file exists")
    args = parser.parse_args()
    summary = finish(args.r0.resolve(), args.planners.resolve(), args.out.resolve(), args.pause_file)
    print(json.dumps(summary, indent=2))
    raise SystemExit(int(any(row["notRun"] for row in summary)))
