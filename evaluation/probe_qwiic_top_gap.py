"""Capture isolated LCEDA top-layer pours on the pinned Qwiic Twist gap and its original control."""
import argparse
import base64
from collections import Counter
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile
from uuid import uuid4

from holdout import MANIFEST, ROOT, digest, get_board, inspect_eagle
from import_live import hidden, import_project, invoke
from probe_poured import copy_native_project, directory_digest
from probe_whole_board_copy import owner, read_pages
from probe_tinyfpga_paired_workbench import node
from review_qwiic_top_gap import compare, source_rule
from run_native import eagle_import_rules

NET = "ENCODER_A"
OPTIONS = {"unit": "mm", "digitalFormat": {"integerNumber": 4, "decimalNumber": 5},
           "layers": [{"layerId": 1, "isMirror": False}]}


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf8")


def read_stage(work, session, pcb):
    return node(work, "keygle-snapshot.mjs", {"work": str(work), "session": session,
                                             "nets": [NET, "GND"], "wantedBoardId": pcb})


def summary(stage):
    counts = Counter(r["net"] for r in stage["rats"])
    return {"boardId": stage["boardId"], "designSha256": stage["normalizedRecordSha256"],
            "recordCount": len(stage["recordHashes"]), "ruleSha256": stage["ruleHash"],
            "drc": stage["drc"], "ratsByNet": dict(sorted(counts.items())), "pairing": stage["projectLinks"]}


def bound(work, session, pcb, code):
    return invoke(work, session,
        "const boardId=" + json.dumps(pcb) + "; const guard=async()=>{"
        "if ((await eda.dmt_SelectControl.getCurrentDocumentInfo())?.uuid!==boardId) throw Error('wrong PCB');};"
        "await guard(); const out=await (async()=>{" + code + "})(); await guard(); return out;")


def inventory(work, session, pcb):
    data = bound(work, session, pcb, """
    const region=r=>({id:r.getState_PrimitiveId(),parent:r.getState_PourPrimitiveId(),layer:r.getState_Layer(),
      fills:r.getState_PourFills().map(f=>({id:f.id,width:f.lineWidth,fill:f.fill,paths:f.path.getSourceStrictComplex()}))});
    const frames=[];
    for(const p of await eda.pcb_PrimitivePour.getAll()){
      if(p.getState_Layer()!==1) continue;
      const linked=await p.getCopperRegion();
      frames.push({id:p.getState_PrimitiveId(),net:p.getState_Net(),layer:p.getState_Layer(),linked:linked?region(linked):null});
    }
    const global=(await eda.pcb_PrimitivePoured.getAll()).filter(p=>p.getState_Layer()===1).map(region);
    return {frames,global};""")
    ground = [f for f in data["frames"] if f["net"] == "GND"]
    if len(ground) != 1 or any(f["linked"] is not None for f in data["frames"] if f["net"] != "GND"):
        raise ValueError("Expected exactly one top GND frame and no foreign filled copper")
    frame = ground[0]
    linked = frame["linked"]
    if linked is None or linked["parent"] != frame["id"] or linked["layer"] != 1 or data["global"] != [linked]:
        raise ValueError("Top GND linked and global inventories disagree")
    if not linked["fills"] or any(not f["paths"] for f in linked["fills"]):
        raise ValueError("Missing filled top GND paths")
    def hash_value(v):
        return digest(json.dumps(v, sort_keys=True, separators=(",", ":")).encode())
    return {"frame": frame["id"], "layer": 1, "net": "GND", "region": linked["id"], "fills": len(linked["fills"]),
            "unfilledFrames": [{k:f[k] for k in ("id","net","layer")} for f in data["frames"] if f["linked"] is None],
            "geometrySha256": hash_value(sorted(hash_value([f["width"], f["fill"], f["paths"]]) for f in linked["fills"]))}


def export(work, session, pcb, output):
    result = {}
    for file_name, selected in (("top-full.gtl", None), ("top-copperfilled.gtl", ["CopperFilled"])):
        opts = {**OPTIONS, "objects": selected}
        archive = bound(work, session, pcb, "const o=" + json.dumps(opts) + """;
          const args=['qwiic',false,o.unit,o.digitalFormat,{metallicDrillingInformation:false,
            nonMetallicDrillingInformation:false,drillTable:false,flyingProbeTestingFile:false},o.layers];
          if(o.objects)args.push(o.objects);
          const f=await eda.pcb_ManufactureData.getGerberFile(...args);
          if(!f || f.size>16*1024*1024)throw Error('Gerber file unavailable');
          const b=new Uint8Array(await f.arrayBuffer()); let bytes='';
          for(let i=0;i<b.length;i+=16384) bytes+=String.fromCharCode(...b.subarray(i,i+16384));
          return btoa(bytes);""")
        with ZipFile(BytesIO(base64.b64decode(archive, validate=True))) as z:
            members = [e for e in z.infolist() if e.filename.lower().endswith(".gtl")]
            if len(members) != 1 or members[0].file_size > 8 * 1024 * 1024:
                raise ValueError("Missing unique top copper plot")
            raw = z.read(members[0])
        (output / file_name).write_bytes(raw)
        result[file_name] = {"options": opts, "bytes": len(raw), "sha256": digest(raw)}
    return result


def changes(before, after):
    keys = before.keys() | after.keys()
    return [{"header": json.loads(k), "before": before.get(k), "after": after.get(k)}
            for k in sorted(keys) if before.get(k) != after.get(k)]


def refill(work, session, pcb):
    result = bound(work, session, pcb, """
      const result=await eda.pcb_PrimitivePour.rebuildCopperRegionsByLayer(1);
      return result.map(p=>({id:p.getState_PrimitiveId(),parent:p.getState_PourPrimitiveId(),layer:p.getState_Layer(),
        count:p.getState_PourFills().length}));""")
    if not bound(work, session, pcb, "return await eda.pcb_Document.save();"):
        raise ValueError("Could not save disposable board")
    return result


def candidate(stage):
    rats = [r for r in stage["rats"] if r["net"] == NET]
    if len(rats) != 1 or stage["ratlineCalculation"] != "active":
        raise ValueError("Expected one active target gap")
    rat = rats[0]
    anchors = []
    for side in ("start", "end"):
        tip = [rat[side]["x"], rat[side]["y"]]
        lines = [l for l in stage["lines"] if l["id"] == rat[side+"Id"] and l["net"] == NET and l["layer"] == 1]
        if len(lines) != 1 or tip not in (lines[0]["a"], lines[0]["b"]) or lines[0]["a"] == lines[0]["b"]:
            raise ValueError("Gap does not terminate on an identified top straight copper endpoint")
        anchors.append({**lines[0], "tip": tip})
    if anchors[0]["width"] != anchors[1]["width"] or anchors[0]["width"] <= 0 or anchors[0]["tip"] == anchors[1]["tip"]:
        raise ValueError("Unequal widths or degenerate straight gap")
    return {"rat": rat, "anchors": anchors, "widthMil": anchors[0]["width"], "net": NET, "layer": 1}


def arm(work, project, raw, name, out):
    dest = out / name
    dest.mkdir()
    with hidden(project) as session:
        prep = node(work, "native_baseline.mjs", {"session": session, "directory": str(work),
            "net": NET, "layer": 1, "mode": "R1-deterministic", "preparedHierarchyOnly": True,
            "sourceAnnulus": eagle_import_rules(raw, NET)})
        if prep["status"] != "prepared":
            raise ValueError("Could not prepare the imported hierarchy")
        pcb = prep["sourceBoardId"]
        before = read_stage(work, session, pcb)
        write_json(dest / "adapter.json", prep)
        print(name, "top rebuild", flush=True)
        rebuilt = refill(work, session, pcb)
    with hidden(project) as session:
        print(name, "fresh reopen", flush=True)
        after = read_stage(work, session, pcb)
        inv = inventory(work, session, pcb)
        gerber = export(work, session, pcb, dest)
        again = inventory(work, session, pcb)
        final = read_stage(work, session, pcb)
        if (inv != again or after["recordHashes"] != final["recordHashes"] or after["rats"] != final["rats"]
                or after["ruleHash"] != final["ruleHash"] or after["projectLinks"] != final["projectLinks"]):
            raise ValueError("Design or geometry changed during export")
        report = {"host": after["bridge"], "session": session, "rebuildOutput": rebuilt,
            "beforeRebuild": summary(before), "reopened": summary(after), "topGround": inv, "gerber": gerber,
            "recordChanges": changes(before["recordHashes"], after["recordHashes"]), "targetRules": after["netRules"][NET],
            "exportWindowStable": True}
        if name == "masked":
            report["candidate"] = candidate(after)
        write_json(dest / "capture.json", report)
        print(name, "captured", inv, len(report["recordChanges"]), flush=True)


def prospective(work, mask_project, out, *, source_folder="masked", clone_folder="prospective"):
    """Test a speculative paired copy in a separate clone using only the masked board."""
    source_capture = json.loads((out / "masked/capture.json").read_bytes())
    pcb = source_capture["reopened"]["boardId"]
    project, fingerprint = copy_native_project(work/source_folder, mask_project, work/clone_folder)
    dest = out/"prospective"
    dest.mkdir()
    with hidden(project) as session:
        before = read_stage(work, session, pcb)
        gap = candidate(before)
        if before["normalizedRecordSha256"] != source_capture["reopened"]["designSha256"] or gap != source_capture["candidate"]:
            raise ValueError("Prospective clone differs from captured mask")
        trial = node(work, "qwiic-prospective-refill.mjs", {"session":session,"net":NET,"layer":1,
            "boardId":pcb,"gap":gap,"requestId":"qwiic-refill-"+uuid4().hex})
        receipt = trial["receipt"]
        write_json(dest / "trial.json", trial)
        if not (receipt["state"] == "completed" and receipt["saved"] and receipt["protectedRecordsVerified"]):
            raise ValueError("Speculative copy rejected: " + str(receipt))
        copy = receipt["copyId"]
        if copy == pcb or receipt.get("copyScope") != "board-with-schematic":
            raise ValueError("Unexpected copy identity or scope")
        pre = read_stage(work, session, copy)
        rebuilt = refill(work, session, copy)
    with hidden(project) as session:
        export_session = session
        after = read_stage(work, session, copy)
        inv = inventory(work, session, copy)
        gerber = export(work, session, copy, dest)
        again = inventory(work, session, copy)
        final = read_stage(work, session, copy)
        if (inv != again or after["recordHashes"] != final["recordHashes"] or after["rats"] != final["rats"]
                or after["ruleHash"] != final["ruleHash"] or after["projectLinks"] != final["projectLinks"]):
            raise ValueError("Prospective export not stable")
    with hidden(project) as session:
        unchanged = read_stage(work, session, pcb)
    if (before["recordHashes"] != unchanged["recordHashes"] or before["ruleHash"] != unchanged["ruleHash"] or
            before["rats"] != unchanged["rats"] or Counter(map(json.dumps, before["drc"])) != Counter(map(json.dumps, unchanged["drc"])) or
            directory_digest(work/source_folder)[0] != fingerprint):
        raise ValueError("Prospective run changed its source")
    report = {"host":after["bridge"], "rebuildOutput":rebuilt, "session":export_session,
        "reopened":summary(after), "beforeRefill":summary(pre), "sourceReopened":summary(unchanged),
        "sourceOwner":owner(unchanged["projectLinks"]), "copyOwner":owner(after["projectLinks"]),
        "sourcePages":read_pages(work, project, owner(unchanged["projectLinks"]), adapter_pages=True),
        "copyPages":read_pages(work, project, owner(after["projectLinks"]), adapter_pages=True),
        "sourceToCopyChanges":changes(before["recordHashes"],after["recordHashes"]),
        "changesOnRefill":changes(pre["recordHashes"],after["recordHashes"]),
        "capturedSourceDirectorySha256":fingerprint, "sourceUnchanged":True, "exportWindowStable":True,
        "gerber":gerber, "topGround":inv}
    write_json(dest/"capture.json", report)


def run(work, output):
    board = next(b for b in MANIFEST["boards"] if b["id"] == "qwiic-twist")
    raw = get_board(board, Path(os.environ["LOCALAPPDATA"])/"ChatElectra/holdout-v1", False)
    mask = inspect_eagle(raw, NET)[2].encode()
    frozen = next(b for b in json.loads((ROOT/"holdout-native-import.json").read_bytes())["boards"] if b["id"]==board["id"])
    if digest(raw)!=board["sourceSha256"] or digest(mask)!=frozen["maskedSha256"]:
        raise ValueError("Frozen source or mask mismatch")
    write_json(output/"source.json", {"board": board, "maskedSha256": digest(mask), "topGroundRule":source_rule(raw)})
    seed = json.loads(subprocess.check_output(["node", str(ROOT.parent/"extension/scripts/routing-benchmark.mjs"),
        "--export", str(work/"seed")], encoding="utf8"))
    for name, data in (("masked", mask), ("original", raw)):
        print(name, "convert", flush=True)
        with hidden(Path(seed["projectPath"])) as converter:
            project = import_project(work, converter, work/name, data, ".brd")
        arm(work, project, data, name, output)
        if name == "masked":
            mask_project = project
    prospective(work, mask_project, output)
    write_json(output/"review.json", compare(output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="ce-holdout-native-") as directory:
        run(Path(directory), args.output)
