"""Replay the Claude enclosure tool and restoration on the released 0.6.0 package."""
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "companion"))
from chatelectra import ensure, verify


def read(name):
    return json.loads((HERE / name).read_bytes())


def replay():
    expected = read("sha256.json")
    observed = {name: hashlib.sha256((HERE / name).read_bytes()).hexdigest()
                for name in ("fixture.json", "manifest.json", "report.json")}
    ensure(observed == expected, "Raw fixture, manifest or host report differs")
    checked = verify(HERE)
    manifest, host, journal = read("manifest.json"), read("report.json"), read("journal.json")
    release = json.loads((ROOT / "docs/evidence/qualification-v060.json").read_bytes())["release"]
    model, fixture = host["model"], read("fixture.json")
    ensure(journal["id"] == manifest["id"] and journal["started"] == manifest["started"]
           and journal["status"] == checked["status"] == "passed" and journal["report_hash"] == checked["reportHash"],
           "Journal disagrees with verified host result")
    ensure(manifest["gitCommit"] == "540eb29c5654f80f77a64b54da5fc5daf3456b29"
           and host["bridge"]["source"] == "packaged-entry" and host["bridge"]["version"] == release["version"]
           and host["bridge"]["packageSha256"] == release["eextSha256"], "Another controller or EEXT ran")
    ensure(host["sourceBoardId"] != host["copyBoardId"] and host["net"] == fixture["target"]
           and sorted(host["layers"]) == sorted(fixture["allowedCopperLayers"])
           and host["lockedTracks"] == sum(len(w["blockerIds"]) for w in host["certificate"]["witnesses"]),
           "Unexpected board identities, layers, or locked copper count")
    ensure(manifest["harness"] == model["provider"] == "claude" and model["evidenceMode"] == "verified-enclosure"
           and model["reportedModel"] and model["answerSource"] in ("structured_output", "result"),
           "Incomplete Claude enclosure evidence")
    return {**checked, "runId": manifest["id"], "bridge": host["bridge"], "model": model["reportedModel"],
            "reads": len(model["reads"]), "responseSha256": model["workbenchResponseSha256"],
            "decision": model["answer"]["action"], "restoredSourceSha256": host["restoredDesignHash"],
            "lockedTracks": host["lockedTracks"], "baselineDrc": len(host["drc"]), "remainingRatlines": host["afterRatlines"]}


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
