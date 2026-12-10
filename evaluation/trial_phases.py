"""Report the furthest documented stage of each scored native v2 trial."""
import argparse
from collections import Counter
import json
from pathlib import Path

from holdout import ROOT, run_matrix


def furthest(run, side):
    if run.get("reopenedRats") is not None and run.get("copyBoardId"):
        return "saved-copy-reopened"
    if run.get("job", {}).get("jobId"):
        return "native-job-acknowledged"
    if run.get("toolCalls"):
        return "model-tool-call-returned"
    if run.get("reason") == "model-call-timeout":
        return "harness-process-timeout"
    if run.get("plannerStatus"):
        return "planner-returned"
    if side:
        if side["classification"] == "initial-board-tree-request-ended-with-error":
            return side["classification"]
        if side.get("phases"):
            return "last-observed/" + side["phases"][-1]["phase"]
    return "stage-unknown"


def report(index):
    boards = json.loads((ROOT / "holdout-preflight.json").read_bytes())["boards"]
    rows = json.loads(index.read_bytes())
    modes = run_matrix(rows, boards, index.parent)
    details = []
    for row in rows:
        evidence = index.parent / row["evidenceFile"]
        run = json.loads(evidence.read_bytes())
        trace = evidence.parent / "stages" / evidence.name
        side = json.loads(trace.read_bytes()) if trace.exists() else None
        if side and any(run[k] != side[k] for k in ("board", "mode", "trial")):
            raise ValueError(f"Stage log belongs to another trial: {trace.name}")
        details.append({**{k: row[k] for k in ("board", "mode", "trial", "status", "wallSeconds")},
                        "reason": run.get("reason"), "furthestEvidence": furthest(run, side),
                        "sidecar": trace.relative_to(index.parent).as_posix() if side else None})
    for mode in modes:
        trials = [d for d in details if d["mode"] == mode["mode"]]
        mode["timedSidecars"] = sum(d["sidecar"] is not None for d in trials)
        mode["furthestEvidence"] = dict(Counter(d["furthestEvidence"] for d in trials))
        mode["reasons"] = dict(Counter(d["reason"] for d in trials if d["reason"]))
        times = [d["wallSeconds"] for d in trials]
        mode["wallSecondsRange"] = [min(times), max(times)] if times else None
    return {"modes": modes, "trials": details}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path, nargs="?", default=ROOT / "holdout-v2/runs.json")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    data = report(args.index)
    print(json.dumps(data["modes"] if args.summary else data, indent=2))
