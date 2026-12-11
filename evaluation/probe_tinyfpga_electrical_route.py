"""Repair the frozen TinyFPGA LED mask through Workbench, with its real schematic attached."""

import argparse
import json
from pathlib import Path
import tempfile
from uuid import uuid4
from zipfile import ZipFile

from holdout import ROOT, digest, inspect_kicad
from import_live import hidden, invoke
from probe_tinyfpga_native_pair import ARCHIVE, PCB_NAME, RESULT, binding, prepare_pair, snapshot
from probe_tinyfpga_paired_workbench import compact, mcp, node
from probe_tinyfpga_project_import import INVENTORY
from probe_tinyfpga_split_junctions import save_gzip
from probe_whole_board_copy import canonical
from review_rescued_tinyfpga import CASE, SCHEMATIC
from tinyfpga_split_junctions import split_wires


def capture_stage(work, project, pcb, label, out):
    with hidden(project) as session:
        tree = invoke(work, session, INVENTORY)
        board, = [b for b in tree["boards"] if b.get("pcb") == pcb]
        sch, = [s for s in tree["schematics"] if s["uuid"] == board["schematic"]]
        page, = sch["pages"]
        q = {"project": tree["project"], "pcb": pcb, "schematic": sch["uuid"], "page": page["uuid"]}
        host = node(work, "keygle-snapshot.mjs", {"work": str(work), "session": session, "nets": ["LED"], "wantedBoardId": pcb})
        raw = snapshot(work, session, q)
    stage = {"session": session, "binding": q, "tree": tree, "host": compact(host), "electrical": raw}
    save_gzip(out / f"{label}.json.gz", canonical(stage).encode())
    return stage


def run(work, output):
    frozen, = [b for b in json.loads((ROOT / "holdout-native-import.json").read_bytes())["boards"] if b["id"] == "tinyfpga-bx"]
    original_meta = json.loads((RESULT / "report.json").read_bytes())
    if digest((RESULT / ARCHIVE).read_bytes()) != original_meta["zipSha256"]:
        raise ValueError("Editable original archive changed")
    with ZipFile(CASE / "project-input.zip") as z:
        original = z.read(PCB_NAME)
    mask = inspect_kicad(original, "LED")[2].encode()
    sheet, _ = split_wires((CASE / SCHEMATIC).read_bytes())
    if digest(mask) != frozen["maskedSha256"] or digest(original) != frozen["sourceSha256"] or digest(sheet) != original_meta["schematicSha256"]:
        raise ValueError("Frozen inputs changed")
    report = {"originalZipSha256": original_meta["zipSha256"], "pcbSha256": digest(original), "maskedSha256": digest(mask),
              "splitSchematicSha256": digest(sheet), "scope": "one frozen LED mask; real schematic"}
    project, q, _, _, adapter = prepare_pair(work, sheet, mask)
    report["adapter"] = adapter
    before = capture_stage(work, project, q["pcb"], "before", output)
    rats = [r for r in before["host"]["rats"] if r["net"] == "LED"]
    if len(rats) != 1 or before["host"]["ratlineCalculation"] != "active":
        raise ValueError("Expected one active LED ratline")
    a, b = rats[0]["start"], rats[0]["end"]
    bounds = {"left": min(a["x"], b["x"])-50, "bottom": min(a["y"], b["y"])-50,
              "right": max(a["x"], b["x"])+50, "top": max(a["y"], b["y"])+50}
    with hidden(project) as session:
        if binding(invoke(work, session, INVENTORY)) != q:
            raise ValueError("Wrong project or documents before routing")
        # Each hidden session activates its own extension. Read the bound board and rules on
        # this session before handing it to the regular Workbench CLI.
        active = node(work, "keygle-snapshot.mjs", {"work": str(work), "session": session, "nets": ["LED"], "wantedBoardId": q["pcb"]})
        if active["normalizedRecordSha256"] != before["host"]["normalizedRecordSha256"] or active["rats"] != before["host"]["rats"]:
            raise ValueError("Masked board changed after the cold preflight")
        query = report["query"] = {"session": session, "boardId": q["pcb"], "nets": ["LED"], "layer": 1,
                                   "bounds": bounds, "copyScope": "board-with-schematic"}
        preview = report["preview"] = mcp(work, "preview_routes", query)
        if preview.get("status") != "planned" or preview.get("copyScope") != query["copyScope"]:
            raise ValueError("Workbench preview: " + canonical(preview)[:1200])
        req = report["applyRequest"] = {**query, "requestId": "tinyfpga-real-led-" + uuid4().hex, "baselineId": preview["baselineId"]}
        write = report["write"] = mcp(work, "apply_route_copy", req)
    report["persistentReceipt"] = mcp(work, "route_copy_receipt", {"boardId": q["pcb"], "requestId": req["requestId"]})
    if (write != report["persistentReceipt"] or not write.get("saved") or write.get("copyId") in (None, q["pcb"])
            or write.get("state") != "completed"):
        raise ValueError("Workbench write or persistent receipt: " + canonical(write)[:1500])
    (output / "workbench.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    # Only now open the original control. Its answers never enter the planning request.
    with ZipFile(RESULT / ARCHIVE) as z:
        z.extractall(work / "original")
    control, = (work / "original").rglob("*.eprj3")
    capture_stage(work, control, binding(original_meta["portable"])["pcb"], "original", output)
    capture_stage(work, project, q["pcb"], "source", output)
    capture_stage(work, project, write["copyId"], "copy", output)
    return report


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--out", type=Path, required=True, help="New directory for route receipt and four independent cold reads")
    output = args.parse_args().out
    output.mkdir()
    with tempfile.TemporaryDirectory(prefix="ce-holdout-native-") as scratch:
        run(Path(scratch), output)
