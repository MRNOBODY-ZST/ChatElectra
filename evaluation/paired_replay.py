"""Offline TinyFPGA replay from frozen cold reads. No LCEDA or external writes.

The planner sees only the two LED anchors and the top-layer trace geometry.
The archived schematic and protected native records stay byte-for-byte intact.
"""
import argparse
import gzip
import json
import math
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED
from collections import Counter

from holdout import ROOT, digest
from import_live import hidden, invoke, cli
from probe_tinyfpga_native_pair import binding, code, snapshot, analyze
from probe_tinyfpga_project_import import INVENTORY
from probe_tinyfpga_electrical_route import export_masked_project
from probe_tinyfpga_native_pair import ARCHIVE, RESULT
from review_tinyfpga_electrical_route import TRIAL, review
from review_rescued_tinyfpga import CASE, SCHEMATIC
from tinyfpga_split_junctions import split_wires


def solve(host, preview):
    from shapely import LineString
    gap, = (r for r in host["rats"] if r["net"] == "LED")
    if gap["locked"] or preview["layer"] != 1 or preview["net"] != "LED":
        raise ValueError("unexpected scope")
    plan = {k: preview[k] for k in ("bounds", "widthMil", "clearanceMil", "gridMil", "maxStates")}
    plan.update(start=gap["start"], end=gap["end"], obstacles=[])
    line = LineString([(gap[side]["x"], gap[side]["y"]) for side in ("start", "end")])
    other = []
    for row in host["lines"]:
        if row["layer"] != 1 or row["net"] == "LED":
            continue
        geometry = LineString([row["a"], row["b"]])
        half = row["width"] / 2
        left, bottom, right, top = geometry.bounds
        rect = dict(left=left-half, right=right+half, bottom=bottom-half, top=top+half)
        plan["obstacles"].append({"id": row["id"], "bbox": rect})
        other.append((line.distance(geometry) - half - plan["widthMil"]/2, row["id"]))
    js = """import {planTrace} from './extension/scripts/route-planner.mjs';
    import {readFileSync} from 'node:fs';
    console.log(JSON.stringify(planTrace(JSON.parse(readFileSync(0,'utf8')))));"""
    result = json.loads(subprocess.check_output(["node","--input-type=module","-e",js], cwd=ROOT.parent,
                        input=json.dumps(plan, allow_nan=False).encode(), timeout=10))
    # This fixture has exactly one axis-aligned straight gap. Independently test
    # its full-width capsule against every other-net LINE, never clear a blocker
    # from the production model or generalize the check to missing pad geometry.
    closest, uid = min(other)
    if (gap["start"]["x"] != gap["end"]["x"] or line.length <= 0 or not math.isfinite(closest)
            or closest <= plan["clearanceMil"] or not all(
                plan["bounds"]["left"] + plan["widthMil"]/2 < p["x"] < plan["bounds"]["right"] - plan["widthMil"]/2
                and plan["bounds"]["bottom"] + plan["widthMil"]/2 < p["y"] < plan["bounds"]["top"] - plan["widthMil"]/2
                for p in (gap["start"], gap["end"]))):
        raise ValueError("straight-gap screen failed")
    return {"boxSearch": result, "foreignLines": len(other), "nearest": uid, "gapMil": closest,
            "clearanceMil": plan["clearanceMil"], "lengthMil": line.length,
            "line": {"startX": gap["start"]["x"], "startY": gap["start"]["y"],
                     "endX": gap["end"]["x"], "endY": gap["end"]["y"],
                     "width": plan["widthMil"], "layerId": 1, "netName": "LED"}}


RATLINES = """
const guard = async () => {
  const v=await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if(v?.uuid!==q.pcb||v.parentProjectUuid!==q.project)throw Error('binding changed');
};
await guard();
if(await eda.pcb_Document.getCalculatingRatlineStatus()!=='active')throw Error('ratlines inactive');
const page=await eda.pcb_Document.getRatlines({limit:100});
if(page.hasMore!==false || page.total!==page.items.length ||
   new Set(page.items.map(r=>r.primitiveId)).size!==page.total)throw Error('incomplete ratlines');
await guard();
return page.items.map(r=>r.net);
"""


def host_readback(directory):
    project = directory / "TinyFPGA-BX/TinyFPGA-BX.eprj3"
    with hidden(project) as session:
        target = binding(invoke(directory, session, INVENTORY))
        raw = snapshot(directory, session, target)
        rats = code(directory, session, target, RATLINES)
    return summarize(raw, rats)


def summarize(raw, rats):
    data = analyze(raw)
    # Match complete error rows (including object identity and position) as a
    # multiset. Host presentation order can renumber globalIndex.
    def stable(obj):
        if isinstance(obj, dict):
            return {key:stable(v) for key,v in obj.items() if key != "globalIndex"}
        if isinstance(obj, list):
            return [stable(v) for v in obj]
        return obj

    def stamp(value):
        return digest(json.dumps(stable(value), sort_keys=True, allow_nan=False).encode())
    errors = sorted(stamp([g["name"], s["name"], r]) for g in raw["pcb"]["drc"]
                    for s in g["list"] for r in s["list"])
    return {"pcbDrcFingerprints": errors, "schDrcFingerprints": sorted(map(stamp, raw["sch"]["drc"])),
            "endpointMap": stamp([data["uids"], data["groups"], data["blankSchematicEndpoints"]]),
            "pcbDrc": data["pcbDrc"], "schematicDrc": data["schematicDrcRecords"],
            "ratlineNets": sorted(rats), "pcbPhysicalPads": data["pcbPhysicalPads"],
            "commonUids": sum(bool(x["schUniqueId"]) and x["schUniqueId"] == x["pcbUniqueId"] for x in data["uids"]),
            "commonPins": data["schematicVsUpstream"]["commonPins"],
            "physicalPadNetsMatch": data["pcbPhysicalPadNetMultisetEqualsUpstream"],
            "logicalNetsMatch": data["pcbLogicalNetsEqualUpstream"],
            "renamedGroups": data["renamedWithSameMembers"],
            "blankSchematicEndpoints": len(data["blankSchematicEndpoints"])}


def compare_hosts(before, after):
    old, new = (Counter(x["pcbDrcFingerprints"]) for x in (before, after))
    return {"ledRatlineCleared": before["ratlineNets"].count("LED") == 1 and "LED" not in after["ratlineNets"],
            "otherRatlineNetCountsStable": [n for n in before["ratlineNets"] if n != "LED"]
                                           == [n for n in after["ratlineNets"] if n != "LED"],
            "pcbDrcAdded": sum((new-old).values()), "pcbDrcRemoved": sum((old-new).values()),
            "schematicDrcStable": before["schDrcFingerprints"] == after["schDrcFingerprints"],
            "bindingsStable": before["endpointMap"] == after["endpointMap"] and all(
                v["commonUids"] == 44 and v["commonPins"] == 224 and v["pcbPhysicalPads"] == 231
                and v["logicalNetsMatch"] and v["physicalPadNetsMatch"] for v in (before, after))}


def replay(destination, host=False):
    if destination.exists():
        raise FileExistsError(destination)
    manifest = json.loads((TRIAL/"workbench.json").read_bytes())
    frozen = json.loads(gzip.decompress((TRIAL/"before.json.gz").read_bytes()))["host"]
    route = solve(frozen, manifest["preview"])
    # Open the reference only after selecting the segment.
    evidence = review(TRIAL)
    if not evidence["verified"]:
        raise ValueError("archived readbacks no longer match fixture")
    schematic, changes = split_wires((CASE/SCHEMATIC).read_bytes())
    if digest(schematic) != manifest["splitSchematicSha256"]:
        raise ValueError("different schematic")
    pcb = "TinyFPGA-BX/pcb/TinyFPGA-BX.epcb2"
    with tempfile.TemporaryDirectory() as tmp, ZipFile(RESULT/ARCHIVE) as source:
        masked = Path(tmp)/"mask"
        export_masked_project(masked)
        rows = source.read(pcb).splitlines(keepends=True)
        # Keep the frozen ID, ticket and all non-geometric fields for a precise diff.
        index, = [i for i, raw in enumerate(rows) if b'"id":"ie1066"' in raw.split(b"||",1)[0]]
        header, body = rows[index].rstrip(b"\r\n").split(b"||",1)
        value = json.loads(body.removesuffix(b"|"))
        value.update(route["line"])
        segment = header+b"||"+json.dumps(value, separators=(",",":"), allow_nan=False).encode()+b"|"
        new = (masked/pcb).read_bytes().splitlines(keepends=True)
        new.insert(index, segment+rows[index][len(rows[index].rstrip(b"\r\n")):])
        built = b"".join(new)
        if built != source.read(pcb):
            raise ValueError("recomputed native record differs from archived board")
        stats = {k: {key: v[key] for key in ("ledRats","rats","commonUids","schematicEndpoints","physicalPads")}
                 | {"pcbDrc":v["pcbDrc"]["total"]} for k,v in evidence["counts"].items()}
        report = {"status":"offline-replay", "route":route, "splitSourceWires":len(changes),
                  "pcbSha256":digest(built), "schematicSha256":digest(schematic),
                  "matchesOriginalPcb":True, "archivedReadbacks":stats, "freshHostDrc":None}
        if host:
            report["status"] = "replayed-with-host"
            fresh = report["freshHostDrc"] = {"version": cli("doctor")["bridgeVersion"]}
            for label in ("before", "after"):
                # The editor only sees disposable copies. Never redistribute a folder
                # that the host may have enriched with account-specific metadata.
                directory = (Path(tmp)/label).resolve()
                export_masked_project(directory)
                if label == "after":
                    (directory/pcb).write_bytes(built)
                    (directory/"TinyFPGA-BX/NOTICE.txt").write_bytes(source.read("TinyFPGA-BX/NOTICE.txt"))
                fresh[label] = host_readback(directory)
            report["hostComparison"] = compare_hosts(fresh["before"], fresh["after"])
        with ZipFile(destination,"x",compression=ZIP_DEFLATED) as out:
            for name in source.namelist():
                out.writestr("before/"+name, (masked/name).read_bytes())
                out.writestr("after/"+name, built if name==pcb else source.read(name))
            out.writestr("schematic/"+SCHEMATIC, schematic)
            out.writestr("schematic/LICENSE.upstream",source.read("TinyFPGA-BX/LICENSE.upstream"))
            out.writestr("replay.json",json.dumps(report,indent=2)+"\n")
            out.writestr("README.txt", "TinyFPGA-BX 离线回放\n解压后分别打开 before 和 after 中的 TinyFPGA-BX.eprj3。"
                         "两工程沿用相同标识，避免同时打开或导入同一工程。\n"
                         "before 移除 LED 铜段，after 用端点重算补回一段，PCB 与归档参考逐字节一致。"
                         "schematic 保留在两处 GND 交点切分三根导线的 KiCad 源图，配对 LCEDA 页保持原样。\n"
                         "replay.json 中 archivedReadbacks 为历史数据，freshHostDrc 为本次宿主读数，空值表示未运行。"
                         "参考板仍有报项，不供投产。\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path,help="New ZIP path. Requires Node 22+ and Shapely 2.")
    parser.add_argument("--host", action="store_true", help="Additionally open two disposable OFFLINE copies and check DRC")
    args = parser.parse_args()
    print(json.dumps(replay(args.output, args.host), indent=2))
