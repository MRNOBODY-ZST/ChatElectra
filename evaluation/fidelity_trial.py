"""Conditional adjudication for a new series with trusted native readback adapters."""
from collections import Counter
from base64 import b64encode
import json
import math
from time import monotonic
import uuid

from fidelity_audit import canonical, compare_complete_import
from holdout import MANIFEST, digest, inspect_eagle, inspect_kicad
from run_native import matches_reference


def native_artifact(capture):
    """Bind external native design settings to the very PCB bytes used for the physical diff."""
    raw = capture["raw"]
    attachments = capture.get("supplemental", {})
    if not isinstance(raw, bytes) or not raw or not isinstance(attachments, dict):
        raise ValueError("Invalid native capture")
    if not attachments:
        return raw
    if not all(isinstance(name,str) and name and isinstance(data,bytes) and data for name,data in attachments.items()):
        raise ValueError("Invalid supplemental native capture files")
    return b"ChatElectra-native-capture-v1\n" + canonical({"boardBase64":b64encode(raw).decode("ascii"),
        "supplementalBase64":{name:b64encode(data).decode("ascii") for name,data in attachments.items()}}).encode()


def physical_records(raw):
    # Match the frozen native comparator's treatment of presentation metadata.
    records = {}
    for line in raw.decode().splitlines():
        if not line.strip():
            continue
        header_text, payload = line.split("||", 1)
        header = json.loads(header_text)
        value = json.loads(payload.removesuffix("|"))
        if header["type"] in ("DOCHEAD", "META"):
            continue
        header.pop("ticket", None)
        if header["type"] == "PRIMITIVE" and any("0-" + name in str(header["id"])
                for name in ("DRC", "PROHIBITEDREGION", "BOARDSHAPE", "PARTITION")):
            value.pop("display", None)
        key = canonical(header)
        if key in records:
            raise ValueError("Duplicate native record")
        records[key] = value
    if not records:
        raise ValueError("Empty native board")
    return records


def dimension(value):
    return type(value) is int or type(value) is float and math.isfinite(value)


def valid_line(line):
    return (isinstance(line, dict) and type(line.get("layerId")) is int and line["layerId"] > 0
            and all(dimension(line.get(k)) for k in ("startX","startY","endX","endY","width")) and line["width"] > 0)


def source_segment(original, masked, net):
    def target_lines(records):
        lines = [line for key, line in records.items() if json.loads(key)["type"] == "LINE" and line.get("netName") == net]
        if not all(valid_line(line) for line in lines):
            raise ValueError("Invalid native target LINE dimensions")
        return Counter(canonical([l["layerId"], sorted(((l["startX"], l["startY"]), (l["endX"], l["endY"]))), l["width"]])
                       for l in lines)
    a, b = target_lines(original), target_lines(masked)
    removed = list((a - b).elements())
    if len(removed) != 1 or b - a:
        raise ValueError("Reference and masked native boards do not identify one removed target segment")
    layer, ends, width = json.loads(removed[0])
    return [layer, *ends, width]


def complete_drc(pages, board):
    if not isinstance(pages, list) or not pages:
        raise ValueError("Missing native DRC pages")
    total, stamp = pages[0]["totalCount"], pages[0]["checkedAt"]
    if type(total) is not int or total < 0 or not stamp:
        raise ValueError("Invalid DRC total or stamp")
    items = []
    for i, page in enumerate(pages):
        if (page["boardId"] != board or page["checkedAt"] != stamp or page["totalCount"] != total or
                type(page["failedItems"]) is not int or page["failedItems"] != 0 or
                page["state"] != ("failed" if total else "passed") or page["offset"] != len(items) or
                page["truncated"] is not (i != len(pages) - 1) or not isinstance(page["violations"], list)):
            raise ValueError("Incomplete or crossed native DRC snapshot")
        if not page["violations"] and total:
            raise ValueError("Empty page within a nonempty DRC snapshot")
        for v in page["violations"]:
            objects = [[v["obj1Type"], v["obj1"]]]
            if v.get("obj2"):
                objects.append([v["obj2Type"], v["obj2"]])
            items.append(canonical([v["ruleName"], v["errorType"], sorted(v["layerIds"]), sorted(objects),
                                    v.get("position"), v.get("clearance"), v.get("minDistance")]))
    if len(items) != total:
        raise ValueError("Native DRC coverage differs from total")
    return Counter(items)


def rats(read, board, net):
    if read["boardId"] != board or read["net"] != net or read["calculation"] != "active" or read["hasMore"] is not False:
        raise ValueError("Incomplete or crossed native target ratsnest")
    if not isinstance(read["items"], list):
        raise ValueError("Missing ratline rows")
    if not all(isinstance(row, dict) and all(isinstance(row.get(k), dict) and
               all(dimension(row[k].get(axis)) for axis in ("x","y")) for k in ("start","end")) for row in read["items"]):
        raise ValueError("Invalid ratline endpoint coordinates")
    return read["items"]


def evaluate_new_trial(board, original_bytes, original_native, masked_before, source_reader, native_reader,
                       execute_masked, reopen_and_capture, project_inventory, *, mode, trial, clock=monotonic):
    """Trusted runner integration. Callbacks are code, never loaded by CLI from external evidence files.

    Original reference and all adjudication stay in this verifier. The solver receives
    only the masked board ID. Its tool adapter emits one candidate/replan event per
    attempt. The verifier itself requests an independent persisted copy readback.
    Inputs for original_native/masked_before are full, already reopened native captures.
    """
    start = clock()
    net = board["targetNet"]
    if mode not in MANIFEST["budget"]["modes"] or type(trial) is not int or not 1 <= trial <= MANIFEST["budget"]["repetitions"]:
        raise ValueError("Unknown or invalid frozen slot identity")
    if digest(original_bytes) != board["sourceSha256"]:
        raise ValueError("Frozen source hash mismatch")
    reader = inspect_eagle if board["path"].endswith(".brd") else inspect_kicad
    _, _, masked = reader(original_bytes, net)
    native_original = compare_complete_import(original_bytes, native_artifact(original_native), source_reader, native_reader)
    native_mask = compare_complete_import(masked.encode(), native_artifact(masked_before), source_reader, native_reader)
    result = {"board":board["id"], "mode":mode, "trial":trial, "sourceSha256":digest(original_bytes),
              "maskedSha256": digest(masked.encode()), "originalImport": native_original, "maskedImport": native_mask}
    if not (native_original["nativeFidelity"] and native_mask["nativeFidelity"]):
        return {**result, "status": "not-qualified-for-run"}
    old = physical_records(masked_before["raw"])
    ref = source_segment(physical_records(original_native["raw"]), old, net)
    source_id = masked_before["boardId"]
    original_id = original_native.get("boardId")
    if not all(isinstance(id_, str) and id_.strip() for id_ in (source_id, original_id)):
        raise ValueError("Invalid native board identity")
    before_rats = rats(masked_before["rats"], source_id, net)
    before_drc = complete_drc(masked_before["drc"], source_id)
    events = []

    def record_event(kind, key):
        if kind not in ("candidate", "replan") or not isinstance(key, str) or not key or (kind, key) in events:
            raise ValueError("Invalid or duplicate solver-budget event")
        events.append((kind, key))

    def project_boards():
        snapshot = project_inventory()
        project, ids = snapshot["projectId"], snapshot["boards"]
        if (not isinstance(project,str) or not project.strip() or not isinstance(ids,list) or not ids or
                not all(isinstance(v,str) and v.strip() for v in ids) or len(set(ids)) != len(ids) or source_id not in ids):
            raise ValueError("Missing full masked project board inventory")
        return project, set(ids)

    project, prior_ids = project_boards()
    request = uuid.uuid4().hex
    creation = execute_masked(source_id, request, record_event)
    copy_id = creation.get("copyId") if isinstance(creation, dict) else None
    final_project, after_ids = project_boards()
    if (not isinstance(copy_id, str) or not copy_id.strip() or copy_id == original_id or copy_id in prior_ids or
            final_project != project or copy_id not in after_ids or creation.get("sourceBoardId") != source_id or
            creation.get("projectId") != project or creation.get("requestId") != request or creation.get("saved") is not True):
        return {**result, "status": "failed", "reason": "no-new-saved-copy-bound-to-this-request"}
    if after_ids != prior_ids | {copy_id}:
        return {**result, "status": "failed", "reason": "unexpected-project-inventory-change",
                "copyBoardId": copy_id, "unexpectedAdditions": sorted(after_ids - prior_ids - {copy_id}),
                "missingBoards": sorted(prior_ids - after_ids)}
    after = reopen_and_capture(copy_id)
    if after["boardId"] != copy_id:
        return {**result, "status": "failed", "reason": "wrong-reopened-board"}
    new = physical_records(after["raw"])
    additions = {k: new[k] for k in new.keys() - old.keys()}
    removed = list(old.keys() - new.keys())
    changed = [k for k in old.keys() & new.keys() if canonical(old[k]) != canonical(new[k])]
    target = [v for k, v in additions.items() if json.loads(k)["type"] == "LINE" and v.get("netName") == net]
    after_drc = complete_drc(after["drc"], copy_id)
    after_rats = rats(after["rats"], copy_id, net)
    source_again = reopen_and_capture(source_id)
    source_unchanged = (source_again.get("boardId") == source_id and canonical(physical_records(source_again["raw"])) == canonical(old)
                        and source_again.get("supplemental", {}) == masked_before.get("supplemental", {}))
    restored = compare_complete_import(original_bytes, native_artifact(after), source_reader, native_reader)
    elapsed = clock() - start
    candidates = sum(kind == "candidate" for kind, _ in events)
    replans = sum(kind == "replan" for kind, _ in events)
    budget = MANIFEST["budget"]

    def graph_node(x, y):
        # JS Math.round in the frozen native connectivity verifier.
        return (math.floor(x * 1000 + 0.5), math.floor(y * 1000 + 0.5))

    # matches_reference limits a valid solution to one segment. Verify it bridges
    # the actual pre-run ratline independently of the masked reference endpoints.
    connected = False
    valid_target = all(valid_line(line) for line in target)
    if valid_target and len(target) == 1 and len(before_rats) == 1 and not after_rats:
        line, rat = target[0], before_rats[0]
        endpoints = {graph_node(line["startX"], line["startY"]), graph_node(line["endX"], line["endY"])}
        anchors = {graph_node(rat[k]["x"], rat[k]["y"]) for k in ("start", "end")}
        connected = len(anchors) == 2 and endpoints == anchors
    flags = {"nativeFidelity": native_original["nativeFidelity"] and native_mask["nativeFidelity"],
             "maskRestored": valid_target and matches_reference(target, ref), "reopenedConnected": connected,
             "protectedRecords": not removed and not changed and len(target) == len(additions) and restored["nativeFidelity"],
             "noNewDrc": not (after_drc - before_drc), "sourceUnchanged":source_unchanged,
             "withinBudget": 1 <= candidates <= budget["maxCandidates"] and replans <= budget["maxReplans"]
                             and 0 <= elapsed <= budget["maxWallSecondsPerRun"]}
    return {**result, "status": "passed" if all(flags.values()) else "failed", "conditions": flags,
            "sourceBoardId": source_id, "copyBoardId": copy_id, "reopenedRawSha256": digest(after["raw"]),
            "creationReceipt":creation, "reopenedSemanticComparison":restored,
            "wallSeconds": elapsed, "budgetEvents": events, "referenceGeometryMil": ref, "actualCopper": target,
            "changed": changed, "removed": removed, "newViolations": list((after_drc - before_drc).elements())}
