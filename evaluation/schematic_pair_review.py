"""Review native Board/schematic ownership and the complete DRC changes in a saved-copy trial."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re


CASE = Path(__file__).with_name("native-holdout")
IMPORT_CHANGES = ("Netlist Error", "Import Changes")


def named(value):
    return isinstance(value, str) and bool(value.strip())


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def review_links(snapshot, expected_pcb, project_id, frozen=None):
    """Cross-check PCB → Board → schematic → pages against the reverse membership lists."""
    try:
        links = snapshot.get("projectLinks")
        need(isinstance(links, dict), "missing-project-links")
        pcb, project, parent = links["pcb"], links["project"], links["parentBoardName"]
        need(named(pcb) and pcb == expected_pcb == snapshot["boardId"], "pcb-identity-mismatch")
        need(named(project_id) and project == project_id, "project-identity-mismatch")
        need(parent is None or named(parent), "invalid-pcb-parent")
        boards, schematics = links["boards"], links["schematics"]
        need(isinstance(boards, list) and isinstance(schematics, list), "missing-project-inventory")
        need(all(b["project"] == project and all(named(b[k]) for k in ("name", "pcb", "schematic"))
                 for b in boards), "incomplete-board-inventory")
        for key in ("name", "pcb", "schematic"):
            need(len({b[key] for b in boards}) == len(boards), "ambiguous-board-" + key)
        need(all(s["project"] == project and named(s["uuid"]) for s in schematics),
             "incomplete-schematic-inventory")
        indexed = {s["uuid"]: s for s in schematics}
        need(len(indexed) == len(schematics), "ambiguous-schematic-uuid")
        board_schematics = {b["schematic"]: b["name"] for b in boards}
        need(all(sid in indexed and indexed[sid]["parentBoardName"] == name for sid, name in board_schematics.items())
             and all(s["parentBoardName"] == board_schematics.get(s["uuid"]) for s in schematics),
             "schematic-parent-conflicts-with-board-membership")
        owners = [b for b in boards if b["pcb"] == pcb]
        if parent is None:
            need(not owners, "pcb-parent-conflicts-with-board-membership")
            return {"status": "detached", "project": project, "pcb": pcb, "boardName": None}
        need(len(owners) == 1 and owners[0]["name"] == parent, "pcb-parent-conflicts-with-board-membership")
        schematic = owners[0]["schematic"]
        pages = indexed[schematic]["pages"]
        need(isinstance(pages, list) and pages and all(
            named(p["uuid"]) and p["parentSchematicUuid"] == schematic for p in pages), "missing-or-invalid-page-parent")
        page_ids = sorted(p["uuid"] for p in pages)
        need(len(set(page_ids)) == len(page_ids), "ambiguous-schematic-pages")
        for other in schematics:
            if other["uuid"] != schematic:
                need(isinstance(other["pages"], list) and all(p["uuid"] not in page_ids for p in other["pages"]),
                     "ambiguous-schematic-pages")
        if frozen is None:
            status = "paired"
        elif schematic == frozen["schematicUuid"]:
            need(frozen["sheetUuid"] in page_ids, "frozen-page-not-observed")
            status = "paired-frozen"
        else:
            need(frozen["sheetUuid"] not in page_ids, "frozen-page-has-different-parent")
            status = "paired-other-unverified"
        return {"status": status, "project": project, "pcb": pcb, "boardName": parent,
                "schematic": schematic, "pages": page_ids}
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        return {"status": "unknown", "reason": str(error)}


def drc_rows(snapshot, expected_pcb):
    need(named(expected_pcb) and snapshot.get("boardId") == expected_pcb, "drc-pcb-identity-mismatch")
    rows = snapshot.get("drc")
    need(isinstance(rows, list), "missing-full-drc-list")
    need(all(isinstance(r, dict) and named(r.get("kind")) and named(r.get("rule")) for r in rows),
         "invalid-drc-row")
    return rows


def summarize_drc(rows):
    kinds = Counter(r["kind"] for r in rows)
    kinds_rules = Counter((r["kind"], r["rule"]) for r in rows)
    return {"status": "observed", "total": len(rows), "kinds": dict(sorted(kinds.items())),
            "rules": [{"kind": k, "rule": r, "count": n} for (k, r), n in sorted(kinds_rules.items())],
            "importChanges": kinds_rules[IMPORT_CHANGES]}


def compare_drc(left, right):
    def multiset(rows):
        return Counter(json.dumps(row, sort_keys=True, separators=(",", ":")) for row in rows)

    def changes(delta):
        return [{"count": count, "record": json.loads(key)} for key, count in sorted(delta.items())]

    a, b = multiset(left), multiset(right)
    imports = [sum((r["kind"], r["rule"]) == IMPORT_CHANGES for r in stage) for stage in (left, right)]
    return {"status": "observed", "removed": changes(a-b), "added": changes(b-a),
            "importChanges": {"before": imports[0], "after": imports[1]}}


def page_observations(pages, binding):
    """Bind each native header to its observed page. Keep per-page netlist counts separate."""
    need(isinstance(pages, list), "missing-page-observations")
    indexed = {}
    for p in pages:
        uid = p["uuid"]
        need(named(uid) and uid not in indexed and uid == p["documentUuid"] and p["docType"] == "SCH_PAGE",
             "invalid-or-duplicate-page-document")
        need(named(p["name"]), "missing-page-name")
        kinds, count, electrical = p["drawingKinds"], p["drawingRecords"], p["electrical"]
        need(isinstance(kinds, dict) and kinds and all(named(k) and type(v) is int and v > 0 for k, v in kinds.items())
             and type(count) is int and sum(kinds.values()) == count, "invalid-drawing-inventory")
        need(electrical["status"] == "observed" and type(electrical["components"]) is int and electrical["components"] > 0
             and type(electrical["pins"]) is int and electrical["pins"] >= 0, "invalid-netlist-counts")
        for digest in (p["drawingSha256"], electrical["canonicalNetlistSha256"], electrical["componentAndPinSha256"]):
            need(isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest), "invalid-page-digest")
        indexed[uid] = {"name": p["name"], "drawingRecords": count, "drawingKinds": kinds,
                        "drawingSha256": p["drawingSha256"], "components": electrical["components"],
                        "pins": electrical["pins"], "canonicalNetlistSha256": electrical["canonicalNetlistSha256"],
                        "componentAndPinSha256": electrical["componentAndPinSha256"]}
    need(sorted(indexed) == binding["pages"], "observed-pages-differ-from-reopened-tree")
    return indexed


def paired_copy_review(report, pairs):
    try:
        attempt = report["attempt"]
        write = attempt["write"]
        source, copy = pairs["reopenedSource"], pairs["reopenedCopy"]
        need(write["copyScope"] == "board-with-schematic" and write["state"] == "completed" and write["saved"] is True,
             "missing-completed-paired-write")
        need(named(attempt["requestId"]) and write["requestId"] == attempt["requestId"] and
             attempt["boardId"] == write["sourceBoardId"], "paired-write-request-mismatch")
        need(source["status"] == "paired-frozen" and source == pairs["masked"] and
             copy["status"] == "paired-other-unverified", "reopened-board-pairing-unverified")
        need(write["copyBoardName"] == copy["boardName"] and copy["boardName"] != source["boardName"] and
             source["project"] == copy["project"], "unexpected-copy-board")
        source_docs = [source["pcb"], source["schematic"], *source["pages"]]
        copy_docs = [copy["pcb"], copy["schematic"], *copy["pages"]]
        need(len(set(source_docs + copy_docs)) == len(source_docs) + len(copy_docs), "aliased-document-uuid")
        for receipt, binding in ((write["sourcePair"], source), (write["copyPair"], copy)):
            need((receipt["projectId"], receipt["boardName"], receipt["pcbId"], receipt["schematicId"]) ==
                 (binding["project"], binding["boardName"], binding["pcb"], binding["schematic"])
                 and isinstance(receipt["pageIds"], list) and sorted(receipt["pageIds"]) == binding["pages"],
                 "paired-write-receipt-differs-from-reopened-tree")
        verification = report["pairedVerification"]
        before = page_observations(report["sourcePagesBefore"], source)
        after = page_observations(verification["sourcePages"], source)
        copied = page_observations(verification["copyPages"], copy)
        need(before == after, "source-schematic-changed-after-reopen")
        # Names can repeat across sheets. Compare the full evidence multiset instead of zipping rows.
        def signatures(index):
            return Counter(json.dumps(value, sort_keys=True, separators=(",", ":")) for value in index.values())
        need(signatures(after) == signatures(copied), "copy-drawing-or-netlist-differs")
        return {"status": "paired-copy-verified", "sourcePages": after, "copyPages": copied}
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        return {"status": "unverified", "reason": str(error)}


def review(report, original, preflight):
    frozen = preflight["project"]
    need(all(named(frozen[k]) for k in ("pcbUuid", "schematicUuid", "sheetUuid")), "missing-frozen-identities")
    hashes = {f["sha256"] for f in preflight["source"]["files"] if f["path"].lower().endswith(".epro")}
    need(report.get("sourceSha256") == original.get("sourceSha256") and report.get("sourceSha256") in hashes,
         "source-archive-mismatch")
    masked = report.get("maskedHost") or {}
    verification = report.get("verification") or {}
    source, copy = verification.get("sourceHost") or {}, verification.get("copyHost") or {}
    source_id = frozen["pcbUuid"]
    project = (masked.get("board") or {}).get("projectId")
    if project is None and isinstance(masked.get("projectLinks"), dict):
        project = masked["projectLinks"].get("project")
    write = (report.get("attempt") or {}).get("write") or {}
    copy_id = write.get("copyId")
    if (write.get("saved") is not True or write.get("sourceBoardId") != source_id
            or not named(copy_id) or copy_id == source_id or copy_id != verification.get("boardId")):
        copy_id = None
    hosts = {"original": (original.get("host") or {}, source_id), "masked": (masked, source_id),
             "reopenedSource": (source, source_id), "reopenedCopy": (copy, copy_id)}
    stages, rows, pairs = {}, {}, {}
    for stage, (snap, pcb) in hosts.items():
        try:
            rows[stage] = drc_rows(snap, pcb)
            stages[stage] = summarize_drc(rows[stage])
        except (ValueError, TypeError, AttributeError) as error:
            stages[stage] = {"status": "unknown", "reason": str(error)}
        if stage != "original":
            pairs[stage] = review_links(snap, pcb, project, frozen)
    changes = {}
    for left, right in (("original", "masked"), ("masked", "reopenedSource"), ("reopenedSource", "reopenedCopy")):
        key = left + "To" + right[0].upper() + right[1:]
        changes[key] = compare_drc(rows[left], rows[right]) if left in rows and right in rows else {"status": "unknown"}
    before, after = pairs["masked"], pairs["reopenedSource"]
    source_change = "unknown" if "unknown" in (before["status"], after["status"]) else (
        "unchanged" if before == after else "changed")
    result = {"frozen": {k: frozen[k] for k in ("pcbUuid", "schematicUuid", "sheetUuid")}, "pairing": pairs,
              "sourcePairingComparison": source_change, "drc": {"stages": stages, "changes": changes},
              "netlistConsistency": "unverified"}
    if write.get("copyScope") == "board-with-schematic" or "pairedVerification" in report:
        result["pairedCopyReview"] = paired_copy_review(report, pairs)
        if result["pairedCopyReview"]["status"] == "paired-copy-verified":
            pairs["reopenedCopy"]["status"] = "paired-copy-verified"
        changes["originalToReopenedCopy"] = (compare_drc(rows["original"], rows["reopenedCopy"])
                                             if "original" in rows and "reopenedCopy" in rows else {"status": "unknown"})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--preflight", type=Path, default=CASE / "preflight.json")
    parser.add_argument("--original", type=Path, default=CASE / "original-host-1.json")
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_bytes())
        raw = args.original.read_bytes()
        need(sha256(raw).hexdigest() == report.get("originalEvidenceSha256"), "original-host-evidence-digest-mismatch")
        result = review(report, json.loads(raw), json.loads(args.preflight.read_bytes()))
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        print(json.dumps({"status": "unknown", "reason": str(error)}, ensure_ascii=True))
        return 1
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
