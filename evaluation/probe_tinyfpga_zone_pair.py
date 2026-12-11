"""Import the three-byte TinyFPGA zone variant and bind its real recovered sheet in visible LCEDA."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from copy import deepcopy
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from holdout import digest, ROOT
from probe_tinyfpga_native_pair import ARCHIVE, PCB_NAME, RESULT, analyze, binding, pack
from probe_tinyfpga_project_import import FOCUS_PAGE, INVENTORY, PCB, electrical_rows
from probe_tinyfpga_split_junctions import save_gzip
from probe_whole_board_copy import canonical
from review_rescued_tinyfpga import CASE, SCHEMATIC
from review_tinyfpga_zone_import import source_contours, summarize_arm, variant_inputs
from tinyfpga_split_junctions import split_wires
from tinyfpga_power_plane import native_documents


ZIPPED = "TinyFPGA-BX-zone-pair.zip"
ORIGINAL_ZIP = "c2966763dcde59e5761d68ef8eb726c54c06094b9b577a15272d2561b5c159b9"
ORIGINAL_PCB = "d306995aa8af2915ec273a1a34d3da432d4a729a11690b1ca40c8fad5f323e97"
STAMPED_PCB = "ff035484845ba9c5467881636437420e67da757baf270328db872b6b276c8ad5"
SPLIT_SHEET = "b053c61527a2f7e554d90b0853a8eb5ca0ba1b6e83a6165b7d25bc61d76a52c0"
BASELINE_STAGE = "2b6f93564f7be9329a3f6b51c2ec5c588559c2da24fd9e6f5ac89d5a37af4b35"


def source_pcb():
    with ZipFile(CASE / "project-input.zip") as archive:
        return archive.read(PCB_NAME)


def stamped_pcb():
    raw = source_pcb()
    updated = variant_inputs(raw)["distinct-timestamps"]
    if digest(raw) != ORIGINAL_PCB or digest(updated) != STAMPED_PCB:
        raise ValueError("Frozen original or three-byte intervention changed")
    return updated


def portable_zip(project, work, out):
    clean = work / "deidentified.zip"
    pack(project, clean)
    notice = ("\nThis editable derivative was rebuilt with three KiCad zone timestamps set to 1, 2 and 3. "
              "The original recovered schematic and the corrected board were imported separately and "
              "attached in LCEDA Pro. See the paired-native/zone-paired study in the same repository.\n")
    with ZipFile(clean) as src, ZipFile(out, "x") as dst:
        for item in src.infolist():
            body = src.read(item)
            if item.filename.endswith("/NOTICE.txt"):
                body += notice.encode()
            dst.writestr(item, body, compress_type=ZIP_DEFLATED)
    with ZipFile(out) as zipfile:
        return {n: digest(zipfile.read(n)) for n in zipfile.namelist()}


def node(work, op, project=None):
    cfg = {"inventory": INVENTORY, "focusPage": FOCUS_PAGE, "pcb": PCB,
           "project": project.relative_to(work).as_posix() if project else None}
    (work / "args.json").write_text(json.dumps(cfg), encoding="utf8")
    subprocess.run(["node", str(ROOT / "probe-tinyfpga-zone-pair.mjs"), str(work), op], check=True, timeout=600)
    return json.loads((work / (op + ".json")).read_bytes())


def capture(work, out):
    sheet, _ = split_wires((CASE / SCHEMATIC).read_bytes())
    if digest(sheet) != SPLIT_SHEET or digest((RESULT / ARCHIVE).read_bytes()) != ORIGINAL_ZIP:
        raise ValueError("Frozen original native pair or sheet changed")
    (work / "sheet").write_bytes(sheet)
    (work / "pcb").write_bytes(stamped_pcb())
    created = node(work, "create")
    project = work / created.pop("project")
    cold = node(work, "cold", project)
    files = portable_zip(project, work, out / ZIPPED)
    with ZipFile(out / ZIPPED) as archive:
        archive.extractall(work / "portable")
    restored, = (work / "portable").rglob("*.eprj3")
    portable = node(work, "portable", restored)
    report = {"baseArchiveSha256": ORIGINAL_ZIP, "sourcePcbSha256": ORIGINAL_PCB, "stampedPcbSha256": STAMPED_PCB,
              "splitSchematicSha256": SPLIT_SHEET, "creation": created, "stages": {},
              "archive": {"file": ZIPPED, "sha256": digest((out / ZIPPED).read_bytes()), "files": files}}
    for name, stage in (("cold", cold), ("portable", portable)):
        p = out / (name + ".json.gz")
        save_gzip(p, canonical(stage).encode())
        report["stages"][name] = {"file": p.name, "sha256": digest(p.read_bytes())}
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8", newline="\n")


def read_stage(directory, info):
    path = directory / info["file"]
    raw = path.read_bytes()
    if digest(raw) != info["sha256"]:
        raise ValueError("Stage digest mismatch")
    return json.loads(gzip.decompress(raw))


def raw_drc_items(groups):
    # The SDK assigns new errN values on each run, even for the same object pair.
    items = Counter()
    for group in groups:
        if group["count"] != sum(p["count"] for p in group["list"]):
            raise ValueError("Incomplete raw DRC group")
        for problem in group["list"]:
            if problem["count"] != len(problem["list"]):
                raise ValueError("Incomplete raw DRC leaf list")
            for row in problem["list"]:
                leaf = deepcopy(row)
                index = leaf.pop("globalIndex")
                if leaf["objs"] == [index]:
                    leaf["objs"] = []
                leaf["explanation"].get("errData", {}).pop("globalIndex", None)
                items[group["name"], problem["name"], canonical(leaf)] += 1
    return items


def check_stage(stage, original):
    q = stage["binding"]
    native = stage["native"]
    if (stage["mode"] != "visible" or binding(stage["tree"]) != q or
            stage["tree"]["boards"] != [{"name": stage["tree"]["boards"][0]["name"],
                                         "schematic": q["schematic"], "pcb": q["pcb"]}] or
            (native["boardId"], native["projectId"]) != (q["pcb"], q["project"]) or
            not native["host"] or not native["plugin"]):
        raise ValueError("Unbound native board/schematic")
    analysis = analyze(stage["electrical"])
    if (analysis["pcbPhysicalPads"] != 231 or not analysis["pcbPhysicalPadNetMultisetEqualsUpstream"] or
            not analysis["pcbLogicalNetsEqualUpstream"] or len(analysis["uids"]) != 44 or
            len({u["schKey"] for u in analysis["uids"]}) != 44 or
            any(not u["schKey"] or u["schKey"] != u["schUniqueId"] or u["schKey"] != u["pcbUniqueId"]
                for u in analysis["uids"])):
        raise ValueError("Incomplete electrical mapping")
    for grp in ("sch", "pcb"):
        source = original["electrical"][grp]
        test = stage["electrical"][grp]
        if grp == "sch":
            source, test = source["data"], test["data"]
        if electrical_rows(source["netlist"])["pins"] != electrical_rows(test["netlist"])["pins"]:
            raise ValueError("Electrical membership changed: " + grp)
        if json.loads(test["netlist"])["projectId"] != q["project"]:
            raise ValueError("Netlist project changed: " + grp)
    pours = sorted((p["net"], p["layer"]) for p in native["pours"])
    if (pours != [("+1V2", 16), ("+3V3", 16), ("GND", 15)] or
            len({p["id"] for p in native["pours"]}) != 3 or
            sorted(canonical(p["linked"]) for p in native["pours"]) != sorted(map(canonical, native["globalFills"])) or
            any(not p["linked"] or p["linked"]["parent"] != p["id"] or p["linked"]["id"] != p["id"]
                or p["linked"]["layer"] != p["layer"] or p["linked"]["count"] != 1
                for p in native["pours"])):
        raise ValueError("Incomplete linked copper")
    endpoints = {p["pin"]: p["id"] for p in native["targets"] if (p["ref"],p["net"],p["layer"]) == ("U1","+3V3",1)}
    baseline = original["host"]
    old_drc = Counter(map(canonical, baseline["drc"]))
    new_drc = Counter(map(canonical, native["drc"]))
    removed = list(map(json.loads, (old_drc - new_drc).elements()))
    added = list(map(json.loads, (new_drc - old_drc).elements()))
    expected = {p for r in baseline["rats"] if r["net"] == "+3V3" for p in (r["startId"], r["endId"])}
    if (len(baseline["rats"]) != 2 or len(expected) != 3 or set(endpoints) != {"C6","C8","H8"} or
            set(endpoints.values()) != expected or len(native["targets"]) != 3 or
            native["ratlineCalculation"] != "active" or native["rats"]):
        raise ValueError("Power pad or calculated ratline result changed")
    if endpoints != {"C6":"ie0ie33", "C8":"ie0ie35", "H8":"ie0ie80"}:
        raise ValueError("Power pad identity changed")
    markers = {r["objects"][0][1]: r["position"] for r in removed if r["kind"] == "No Connection" and
               r["rule"] == "Common" and r["layers"] == [1] and len(r["objects"]) == 1 and r["objects"][0][0] == "SMD Pad"}
    if len(removed) != 3 or added or set(markers) != expected or not all(
            abs(p[axis] - markers[p["id"]][axis]) <= 0.05 for p in native["targets"] for axis in ("x","y")):
        raise ValueError("Unexpected PCB DRC change or power marker position")
    raw_before = raw_drc_items(original["electrical"]["pcb"]["drc"])
    raw_after = raw_drc_items(stage["electrical"]["pcb"]["drc"])
    raw_removed = list((raw_before - raw_after).elements())
    expected_raw = {("Connection Error", "+3V3", endpoints[pin], "(+3V3): U1_" + pin) for pin in endpoints}
    actual_raw = set()
    for group, kind, data in raw_removed:
        row = json.loads(data)
        if len(row["objs"]) == 1:
            actual_raw.add((group, kind, row["objs"][0], row["obj1"]["suffix"]))
    if (len(raw_removed) != 3 or actual_raw != expected_raw or raw_after - raw_before or
            raw_after.total() != len(native["drc"]) or stage["electrical"]["sch"]["drc"] != original["electrical"]["sch"]["drc"]):
        raise ValueError("Raw PCB DRC or baseline schematic DRC differs")
    return {"nativeCounts": native["counts"], "pours": pours, "endpoints": endpoints, "ratlines": len(native["rats"]),
            "physicalPads": analysis["pcbPhysicalPads"], "commonUidCount": len(analysis["uids"]),
            "schematicVsUpstream": analysis["schematicVsUpstream"], "schematicDrc": analysis["schematicDrcRecords"],
            "pcbDrc": analysis["pcbDrc"], "originalDrcCount": sum(old_drc.values()), "newDrcCount": sum(new_drc.values()),
            "removed": removed, "added": added}


def zone_geometry(raw, board, live):
    records = []
    selected = False
    for line in raw.decode("utf8").splitlines():
        header, body = line.split("||", 1)
        kind = json.loads(header)["type"]
        if kind == "DOCHEAD":
            selected = json.loads(body.removesuffix("|"))["uuid"] == live["boardId"]
        elif selected and kind in ("POUR", "POURED"):
            records.append(line)
    disk = {"pcbId": live["boardId"],
            "pours": [{"id": k, "net": p["netName"], "layer": p["layerId"], "paths": len(p["path"])}
                      for k, p in board["POUR"].items()],
            "filled": [{"id": k, "count": len(p["pourFill"])} for k, p in board["POURED"].items()]}
    # SDK enumeration may have a different order than the native document.
    owners = {p["id"]: {k: p[k] for k in ("id", "net", "layer")} for p in live["pours"]}
    if owners.keys() != board["POUR"].keys():
        raise ValueError("Native filled copper lost its parent")
    cold = {"boardId": live["boardId"], "pours": [owners[k] for k in board["POUR"]]}
    return summarize_arm(records, disk, cold, source_contours(source_pcb()))


def verify_project(archive, original, portable):
    q, live = portable["binding"], portable["native"]
    def member(z, suffix):
        name, = [n for n in z.namelist() if n.endswith(suffix)]
        return z.read(name)
    profile = json.loads(member(archive,".eprj3"))["profile"]
    bid, = profile["boards"]
    if (list(profile["pcbs"]) != [q["pcb"]] or list(profile["sheets"]) != [q["page"]] or
            list(profile["schematics"]) != [q["schematic"]] or profile["boards"][bid]["title"] != portable["tree"]["boards"][0]["name"] or
            profile["pcbs"][q["pcb"]]["board"] != bid or profile["schematics"][q["schematic"]]["board"] != bid or
            profile["sheets"][q["page"]]["schematic_uuid"] != q["schematic"]):
        raise ValueError("Editable project's Board link differs from the portable readback")
    a, b = (native_documents(member(z, ".esch2")) for z in (archive, original))
    if a.keys() != b.keys() or q["page"] not in a or a[q["page"]]["DOCHEAD"][""]["docType"] != "SCH_PAGE":
        raise ValueError("Schematic document inventory changed")
    for key in a:
        for data in (a[key]["DOCHEAD"][""],b[key]["DOCHEAD"][""]):
            for transient in ("updateTime","version","client"):
                data.pop(transient,None)
        if a[key] != b[key]:
            raise ValueError("Native schematic drawing, symbol or device changed")
    pcb_bytes = member(archive, ".epcb2")
    docs = native_documents(pcb_bytes)
    board = docs[q["pcb"]]
    old, = [d for d in native_documents(member(original,".epcb2")).values() if d["DOCHEAD"][""]["docType"] == "PCB"]
    protected = ("LINE","VIA","COMPONENT","PAD_NET","LAYER","RULE")
    if board["DOCHEAD"][""]["docType"] != "PCB" or any(board[k] != old[k] for k in protected):
        raise ValueError("Native copper, components, pad assignments, layers or rules changed")
    pad_nets = {row["padNet"] for row in board["PAD_NET"].values() if row["padNet"]}
    if (live["counts"] != {"components":len(board["COMPONENT"]), "nets":len(pad_nets), "tracks":len(board["LINE"]),
                          "vias":len(board["VIA"]), "copperLayers":len(live["copperLayers"])} or
            {(l["id"],l["type"]) for l in live["copperLayers"]} != {(i,"SIGNAL") for i in (1,2,15,16)}):
        raise ValueError("Counts or active physical layers differ")
    return {"schematicDocuments":len(a), "drawingRecords":sum(len(v) for k,v in a[q["page"]].items() if k!="DOCHEAD"),
            "preservedNativeRecords":{k:len(board[k]) for k in protected},
            "zoneGeometry":zone_geometry(pcb_bytes, board, live)}


def verify(directory):
    report = json.loads((directory / "report.json").read_bytes())
    if (report["baseArchiveSha256"],report["sourcePcbSha256"],report["stampedPcbSha256"],report["splitSchematicSha256"]) != (
            ORIGINAL_ZIP, ORIGINAL_PCB, digest(stamped_pcb()), digest(split_wires((CASE / SCHEMATIC).read_bytes())[0])):
        raise ValueError("Input binding differs")
    info = report["archive"]
    zip_path = directory / ZIPPED
    if (report["stages"].keys() != {"cold","portable"} or any(
            report["stages"][stage]["file"] != stage+".json.gz" for stage in ("cold","portable"))):
        raise ValueError("Unexpected readback files")
    cold, portable = [read_stage(directory, report["stages"][s]) for s in ("cold","portable")]
    creation = report["creation"]
    sessions = [*creation["sessions"], cold["session"], portable["session"]]
    if (len(sessions) != 5 or len(set(sessions)) != 5 or not all(sessions) or
            creation["initial"] != creation["detached"] or binding(creation["detached"]) != cold["binding"] or
            creation["detached"]["boards"] != [{"name": creation["detached"]["schematics"][0]["name"],
                                                "schematic": cold["binding"]["schematic"]}] or
            cold["tree"] != creation["tree"] or cold["binding"]["project"] == portable["binding"]["project"] or
            any(cold["binding"][k] != portable["binding"][k] for k in ("schematic","page","pcb")) or
            cold["tree"]["boards"] != portable["tree"]["boards"]):
        raise ValueError("Cold portable generation lost its Board pairing")
    control = (RESULT / "led-route/original.json.gz").read_bytes()
    if digest(control) != BASELINE_STAGE or digest((RESULT / ARCHIVE).read_bytes()) != ORIGINAL_ZIP:
        raise ValueError("Baseline evidence changed")
    original = json.loads(gzip.decompress(control))
    result = check_stage(cold, original)
    if (result != check_stage(portable, original) or cold["electrical"]["pcb"]["drc"] != portable["electrical"]["pcb"]["drc"] or
            {k:v for k,v in cold["native"].items() if k!="projectId"} != {k:v for k,v in portable["native"].items() if k!="projectId"}):
        raise ValueError("Cold and portable results differ")
    with ZipFile(zip_path) as archive, ZipFile(RESULT / ARCHIVE) as reference:
        if (info["file"] != ZIPPED or digest(zip_path.read_bytes()) != info["sha256"] or
                Counter(archive.namelist()) != Counter(reference.namelist()) or
                {n:digest(archive.read(n)) for n in archive.namelist()} != info["files"]):
            raise ValueError("Portable archive differs")
        result["archiveContents"] = verify_project(archive, reference, portable)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--out", type=Path)
    group.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.out:
        args.out.mkdir()
        with tempfile.TemporaryDirectory(prefix="ce-tiny-zone-pair-") as temp:
            capture(Path(temp), args.out)
    result = verify(args.out or args.verify)
    print(json.dumps(result, indent=2))
