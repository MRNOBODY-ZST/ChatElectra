"""Repair the frozen TinyFPGA LED mask through Workbench, with its real schematic attached."""

import argparse
from io import BytesIO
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


ORIGINAL_ZIP_SHA = "c2966763dcde59e5761d68ef8eb726c54c06094b9b577a15272d2561b5c159b9"
MASKED_NATIVE_PCB_SHA = "bbfaf6bc64598694778db4fe9c66956412cb2e76f3ce3a52584eb60f3c93eb02"


def export_masked_project(destination):
    """Extract the pinned portable project, omitting exactly the proven LED LINE record."""
    archive = (RESULT / ARCHIVE).read_bytes()
    if digest(archive) != ORIGINAL_ZIP_SHA:
        raise ValueError("Original editable project ZIP differs from the verified LED reference")
    with ZipFile(BytesIO(archive)) as z:
        files = {name: z.read(name) for name in z.namelist()}
    root = "TinyFPGA-BX/"
    pcb_name = root + "pcb/TinyFPGA-BX.epcb2"
    native_board = False
    kept, removed = [], []
    lines = led_lines = 0
    for line in files[pcb_name].splitlines(keepends=True):
        header, data = line.rstrip(b"\r\n").split(b"||", 1)
        h = json.loads(header)
        if h["type"] == "DOCHEAD":
            doc = json.loads(data.removesuffix(b"|"))
            native_board = doc["docType"] == "PCB" and doc["uuid"] == "9a1a58e3baa3917f"
        if native_board and h["type"] == "LINE":
            lines += 1
            body = json.loads(data.removesuffix(b"|"))
            if body["netName"] == "LED":
                led_lines += 1
                if h["id"] == "ie1066" and body["layerId"] == 1:
                    removed.append(line)
                    continue
        kept.append(line)
    masked = b"".join(kept)
    if len(removed) != 1 or (lines, led_lines) != (803,14) or digest(masked) != MASKED_NATIVE_PCB_SHA:
        raise ValueError("Native records do not match the frozen single-line LED mask")
    files[pcb_name] = masked
    files[root + "NOTICE.txt"] += (
        b"\nChatElectra, 2026-12-10: LED routing demonstration. One top-layer LINE (ie1066) was removed "
        b"from the paired PCB. The schematic and all other design records are preserved.\n"
    )
    # Publish the assembled project directory at once. The caller's path must
    # be new, including when two exports race for the same destination.
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        for name, contents in files.items():
            path = Path(staging) / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(contents)
        destination.mkdir()
        (Path(staging) / root).rename(destination / root)
    return {"projectPath": str((destination / root / "TinyFPGA-BX.eprj3").resolve()),
            "maskedNativePcbSha256": MASKED_NATIVE_PCB_SHA, "allLines": lines-1, "ledLines": led_lines-1,
            "removedId": "ie1066"}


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
    mode = args.add_mutually_exclusive_group(required=True)
    mode.add_argument("--out", type=Path, help="New directory for route receipt and four independent cold reads")
    mode.add_argument("--export-masked-project", type=Path, help="Offline: export only the single-Board LED gap project to a new directory")
    options = args.parse_args()
    if options.export_masked_project:
        print(json.dumps(export_masked_project(options.export_masked_project), indent=2, ensure_ascii=False))
    else:
        options.out.mkdir()
        with tempfile.TemporaryDirectory(prefix="ce-holdout-native-") as scratch:
            run(Path(scratch), options.out)
