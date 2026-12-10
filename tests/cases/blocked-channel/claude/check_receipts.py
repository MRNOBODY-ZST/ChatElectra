"""Check the frozen Claude attempts, separated by the actual bridge version."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "companion"))
from model_barrier_claude import validate_read_evidence


def check(condition, message):
    if not condition:
        raise ValueError(message)


def audit(folder):
    index = json.loads((folder / "runs.json").read_bytes())
    fixture = (folder.parent / "board.json").read_bytes().replace(b"\r\n", b"\n")
    spec = json.loads(fixture)
    check(index["fixtureSha256"] == sha256(fixture).hexdigest(), "Fixture revision differs")
    runs = index["runs"]
    check(len(runs) == 4 and len({r["id"] for r in runs}) == len(runs), "Expected four distinct run IDs")
    classes, versions, sources = Counter(), Counter(), set()
    for ordinal, run in enumerate(index["runs"], 1):
        name = f"attempt-{ordinal}.json"
        check(run["receipt"] == name, "Unexpected receipt name")
        raw = (folder / name).read_bytes().replace(b"\r\n", b"\n")
        check(sha256(raw).hexdigest() == run["fileSha256"], name + " SHA-256 differs")
        r = json.loads(raw)
        check(r["fixture"] == spec["name"] and r["fixtureSha256"] == index["fixtureSha256"], "Wrong case")
        version = run.get("bridge", index["bridge"])
        check(r["bridge"]["version"] == version and r["bridge"]["host"] == index["host"], "Wrong runtime")
        versions[version] += 1
        check(r["net"] == spec["target"] and r["layers"] == spec["allowedCopperLayers"], "Wrong routing constraints")
        check(r["sourceBoardId"] not in sources and r["sourceBoardId"] != r["copyBoardId"], "Expected an isolated copy")
        sources.add(r["sourceBoardId"])
        proof = r["certificate"]
        check(proof["status"] == "unreachable" and proof["reason"] == spec["expected"]["proof"], "Missing proof")
        check(sorted(t["side"] for t in proof["terminals"]) == ["inside", "outside"], "Wrong terminal sides")
        witnesses = proof["witnesses"]
        check(sorted(w["layer"] for w in witnesses) == sorted(r["layers"]) and
              all(len(w["blockerIds"]) == 4 for w in witnesses) and
              len({i for w in witnesses for i in w["blockerIds"]}) == r["lockedTracks"] == 8, "Missing protected tracks")
        check(r["search"]["status"] == "blocked" and r["targetNewCopper"] == 0 and r["restored"] and
              r["copyDrcMatches"] and r["restoredDrcMatches"] and r["beforeRatlines"] == r["afterRatlines"] == 1,
              "Native recovery differs")
        check(re.fullmatch(r"[a-f0-9]{64}", r["sourceDesignHash"]) and r["sourceDesignHash"] == r["restoredDesignHash"],
              "Source design changed")
        failure = r["modelFailure"]
        check(r["ok"] is False and failure["harness"] == index["harness"] and failure["milliseconds"] > 0,
              "Unexpected decision status")
        if failure["reason"] == "model-timeout":
            check(failure["milliseconds"] >= 145000, "Timeout before the stated budget")
            cls = "model-timeout"
        else:
            check(failure["reason"].removeprefix("model-process-failed: ") in
                  ("Structured decision differs from live proof", "Chosen action differs from closed-barrier proof"),
                  "Failure is not a rejected decision")
            cls = "decision-rejected"
        if ordinal == 4:
            e = failure["evidence"]
            validate_read_evidence(e["reads"], board_id=r["copyBoardId"], target=spec["target"],
                                   guard=spec["guard"], terminals=proof["terminals"], witnesses=witnesses)
            a = e["answer"]
            check(e["reportedModel"] == "claude-opus-4-6" and e["rejected"] is True and
                  a["action"] == "need-evidence" and a["boardId"] == r["copyBoardId"] and
                  sorted(a["layers"]) == sorted(r["layers"]) and sorted(a["blockerIds"]) ==
                  sorted(i for w in witnesses for i in w["blockerIds"]), "Different model outcome or witnesses")
        check(cls == run["classification"], "Run classification differs")
        classes[cls] += 1
    return {"runs": len(sources), "runsByBridge": dict(versions), "accepted": 0, "restored": len(sources), **classes}


if __name__ == "__main__":
    print(json.dumps(audit(Path(__file__).resolve().parent), indent=2))
