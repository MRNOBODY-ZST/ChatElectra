"""Resolve the schematic checking context of ordinary DRC snapshots using the native pairing verifier."""
import json
import sys

from schematic_pair_review import review_links


def snapshot_context(snapshot):
    """Only accept an association observed unchanged on both sides of the DRC call."""
    window = snapshot.get("projectLinkWindow")
    if not isinstance(window, dict):
        return {"status": "unknown", "reason": "snapshot-has-no-project-link-window"}
    results = []
    for phase in ("before", "after"):
        observation = window.get(phase)
        if not isinstance(observation, dict) or "error" in observation:
            reason = observation.get("error", "missing-relation-read") if isinstance(observation, dict) else "missing-relation-read"
            return {"status": "unknown", "reason": reason, "phase": phase}
        project = observation.get("project")
        if not isinstance(project, str):
            return {"status": "unknown", "reason": "relation-has-no-project-id", "phase": phase}
        pairing = review_links({"boardId": snapshot["boardId"], "projectLinks": observation},
                               snapshot["boardId"], project)
        if pairing["status"] == "unknown":
            return {**pairing, "phase": phase}
        results.append(pairing)
    if results[0] != results[1]:
        return {"status": "unknown", "reason": "association-changed-during-drc",
                "before": results[0], "after": results[1]}
    return results[0]


def compare_context(before, after):
    source, copy = snapshot_context(before), snapshot_context(after)
    states = source["status"], copy["status"]
    if "unknown" in states:
        comparison = "unknown"
    elif source["project"] != copy["project"]:
        comparison = "different-projects"
    elif states == ("detached", "detached"):
        comparison = "both-detached"
    elif states[0] == "detached":
        comparison = "source-detached"
    elif states[1] == "detached":
        comparison = "copy-detached"
    elif source["schematic"] != copy["schematic"]:
        comparison = "different-schematics"
    elif source["pages"] != copy["pages"]:
        comparison = "different-schematic-pages"
    else:
        comparison = "same-schematic-and-pages"
    return {"source": source, "copy": copy, "comparison": comparison,
            "netlistConsistency": "unverified"}


if __name__ == "__main__":
    snapshots = json.load(sys.stdin)
    print(json.dumps(compare_context(*snapshots), ensure_ascii=True))
