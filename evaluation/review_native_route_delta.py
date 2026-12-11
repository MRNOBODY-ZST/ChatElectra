"""Summarize the identified copper changes of a reopened single-net native routing trial."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


def review(path):
    data = path.read_bytes()
    index = json.loads((path.parent / "runs.json").read_bytes())
    entry, = [r for r in index if r["evidenceFile"] == path.name]
    if sha256(data).hexdigest() != entry["evidenceSha256"]:
        raise ValueError("Trial receipt differs from runs.json")
    report = json.loads(data)
    net, = report["job"]["nets"]
    if (report["mode"] != "R0-native" or report["save"]["saved"] is not True
            or report["job"]["state"] != "completed" or report["save"]["nets"] != [net]
            or report["copyBoardId"] != report["save"]["copyId"] or report["sourceBoardId"] == report["copyBoardId"]
            or report["sourceBoardId"] != report["job"]["sourceBoardId"] or entry["status"] != report["status"]):
        raise ValueError("Expected a saved, distinct single-net R0 result")
    delta = report["nativeDelta"]
    changed = {}
    other_copper = Counter()
    for group in ("addedTarget", "addedOther", "edited", "removed"):
        for row in delta[group]:
            header = row["header"]
            key = json.dumps(header, sort_keys=True)
            if key in changed:
                raise ValueError("A native record was classified more than once")
            changed[key] = group
            if group in ("addedTarget", "addedOther"):
                payload = row["after"]
                target = header["type"] == "LINE" and payload.get("netName") == net
                if target != (group == "addedTarget"):
                    raise ValueError("Added record assigned to the wrong target group")
                if group == "addedOther" and header["type"] in ("LINE", "VIA", "ARC"):
                    other_copper[(header["type"], payload.get("netName"), payload.get("layerId"))] += 1
    changed_types = [r["header"]["type"] for r in delta["edited"] + delta["addedOther"]]
    if (Counter(changed_types) != Counter(report["changedOtherTypes"])
            or Counter(r["header"]["type"] for r in delta["removed"]) != Counter(report["removedTypes"])
            or [r["after"] for r in delta["addedTarget"]] != report["actualCopper"]
            or report["protectedRecords"] != (not changed_types and not delta["removed"])):
        raise ValueError("Per-record changes disagree with the original acceptance fields")
    # Host DRC 'Track' IDs can be compared directly with these native LINE IDs.
    lines = {r["header"]["id"]: {"group": group, "net": r["after"].get("netName"),
                                "layer": r["after"].get("layerId")}
             for group in ("addedTarget", "addedOther", "edited") for r in delta[group] if r["header"]["type"] == "LINE"}
    drc_links = []
    for raw in report["introducedViolations"]:
        violation = json.loads(raw)
        for kind, obj_id in violation["objects"]:
            drc_links.append({"violation": violation["kind"], "objectType": kind, "id": obj_id,
                              "changedTrack": lines.get(obj_id) if kind == "Track" else None})
    return {"board": report["board"], "sourceBoardId": report["sourceBoardId"], "copyBoardId": report["copyBoardId"],
            "targetNet": net, "ratlines": [report["beforeRatlines"], report["reopenedRats"]],
            "fullDrc": [report["beforeDrc"], report["afterDrc"]], "maskRestored": report["maskRestored"],
            "reopenedConnected": report["reopenedConnected"], "protectedRecords": report["protectedRecords"],
            "records": {k: len(v) for k,v in delta.items()},
            "otherAddedCopper": [{"type": t, "net": n, "layer": layer, "count": count}
                                 for (t,n,layer),count in other_copper.items()],
            "introducedDrcObjects": drc_links, "status": report["status"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path, help="Detailed native R0 report beside its runs.json index")
    print(json.dumps(review(parser.parse_args().receipt), ensure_ascii=False, indent=2))
