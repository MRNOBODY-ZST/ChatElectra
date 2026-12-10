"""Run real LCEDA baselines against an imported, preflighted holdout board."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import re
from collections import Counter
from xml.etree import ElementTree as ET

from holdout import MANIFEST, ROOT, digest, get_board, inspect_eagle, inspect_kicad
from import_live import hidden, import_project


def eagle_import_rules(raw, target):
    board = ET.fromstring(raw).find("./drawing/board")
    rules = board.find("designrules")
    if rules is None:
        return None
    fields = {e.get("name"):e.get("value") for e in rules.findall("param")}
    def millimeters(name):
        match = re.fullmatch(r"(\d+(?:\.\d+)?)(mil|mm)", fields.get(name,""))
        return float(match[1])*(0.0254 if match[2]=="mil" else 1) if match else None
    fraction = fields.get("rvViaOuter","")
    low, high = millimeters("rlMinViaOuter"), millimeters("rlMaxViaOuter")
    if (not re.fullmatch(r"\d+(?:\.\d+)?",fraction) or low is None or high is None
            or not 0 < low <= high or not 0 <= float(fraction) <= 1):
        return None
    classes = {}
    signals_for_target = [s for s in board.findall("signals/signal") if s.get("name") == target]
    for cls in board.findall("classes/class"):
        key = cls.attrib["number"]
        signals = [s for s in board.findall("signals/signal") if s.get("class","0")==key]
        # Derive a policy for the missing *nominal* from remaining copper.
        # The original segment and its width never enter this calculation.
        widths = Counter(float(w.attrib["width"]) for s in signals for w in s.findall("wire")
                         if w.get("layer") in ("1","16") and float(w.attrib["width"])>0)
        same_net = {float(w.attrib["width"]) for s in signals if s.get("name")==target for w in s.findall("wire")
                    if w.get("layer") in ("1","16") and float(w.attrib["width"])>0}
        nominal = next(iter(same_net)) if len(same_net)==1 else min(widths,key=lambda v:(-widths[v],v)) if widths else None
        classes["default" if key=="0" else cls.attrib["name"]] = {
            "classWidthMm":float(cls.attrib["width"]), "classDrillMm":float(cls.attrib["drill"]),
            "nominalCandidateMm":nominal, "widthPolicy":"uniform-remaining-target-copper" if len(same_net)==1
            else "most-frequent-class-copper", "remainingTargetWidthsMm":sorted(same_net)}
    return {"fraction":float(fraction),"minMm":low,"maxMm":high,"minWidthMm":millimeters("msWidth"),
            "outerLayersOnly":fields.get("layerSetup") == "(1*16)",
            "targetUsesDefaultClass":len(signals_for_target)==1 and signals_for_target[0].get("class","0")=="0",
            "minDrillMm":millimeters("msDrill"),"classes":classes,
            "sourceParameters":{k:fields[k] for k in ("rvViaOuter","rlMinViaOuter","rlMaxViaOuter","msWidth","msDrill")}}


def result_record(path, data):
    candidates = data.get("candidates", 1)
    if data.get("diagnostic", {}).get("kind") == "read-only-planner-region-observation":
        candidates = int(data["diagnostic"]["plan"]["status"] == "planned")
    elif data.get("mode") == "R1-deterministic" and "plannerStatus" in data:
        candidates = int(data["plannerStatus"] == "planned")
    return {**{key:data[key] for key in ("board","mode","trial","status","wallSeconds","maskedSha256")},
            "evidenceFile":path.name,"evidenceSha256":digest(path.read_bytes()),
            "candidates":candidates,"replans":data.get("replans",0)}


def run(board, preflight, tools, cache, output, repeat, inspect_region_only=False):
    revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip()
    original = get_board(board, cache, False)
    ext = Path(board["path"]).suffix
    _, _, masked = (inspect_eagle if ext == ".brd" else inspect_kicad)(original,board["targetNet"])
    payload = masked.encode()
    if digest(payload) != preflight["maskedSha256"]:
        raise ValueError("Imported evidence belongs to a different input")
    # The held-out copper is visible only to this outer verifier. The solver
    # receives the source mask, its net, and its original copper layer.
    if preflight["targetCopperDiff"]["removed"] != 1 or preflight["targetCopperDiff"]["added"]:
        raise ValueError("Cannot identify one masked source segment")
    reference = preflight["targetCopperDiff"]["removedGeometryMil"][0]
    source_checks = {f"{v}.{k}": val for v in ("original","masked") for k,val in preflight[v]["checks"].items()}
    source_annulus = eagle_import_rules(payload,board["targetNet"]) if ext==".brd" else None
    results=[]
    with tempfile.TemporaryDirectory(prefix="ce-holdout-native-") as temp:
        work=Path(temp)
        seed=json.loads(subprocess.check_output(["node",str(ROOT.parent/"extension/scripts/routing-benchmark.mjs"),
                                                "--export",str(work/"seed")],encoding="utf-8"))
        with hidden(Path(seed["projectPath"])) as converter:
            for mode in tools:
                for trial in range(1,repeat+1):
                    tag=f"{board['id']}-{mode}-{trial}"
                    path=output/(tag+".json")
                    if path.exists():
                        data=json.loads(path.read_text(encoding="utf8"))
                        identity=(data.get("board"),data.get("mode"),data.get("trial"),data.get("maskedSha256"))
                        if identity!=(board["id"],mode,trial,preflight["maskedSha256"]) or data.get("runnerRevision")!=revision:
                            raise ValueError(f"Existing report does not match its slot: {path}")
                        results.append(result_record(path,data))
                        continue
                    project=import_project(work,converter,work/tag,payload,ext)
                    with hidden(project) as session:
                        cfg=work/"args.json"
                        cfg.write_text(json.dumps({"directory":temp,"session":session,"mode":mode,
                                                   "layer":reference[0],"net":board["targetNet"],
                                                   "sourceAnnulus":source_annulus,
                                                   "inspectRegionOnly":inspect_region_only}),encoding="utf8")
                        proc=subprocess.run(["node",str(ROOT/"native_baseline.mjs"),str(cfg)],capture_output=True,
                                            encoding="utf8",errors="replace",timeout=150)
                    if proc.returncode:
                        raise RuntimeError(proc.stderr[-2000:])
                    data=json.loads(proc.stdout)
                    status=data.pop("status")
                    data.update({"board":board["id"],"trial":trial,"runnerRevision":revision,"maskedSha256":digest(payload),
                                 "sourceImportChecks":source_checks})
                    # Via counts, pins, names and silk coverage are useful but do not
                    # prove an entire stackup/rule set has been faithfully transported.
                    data["nativeFidelity"]=False
                    data["unverifiedSourceFields"]=["complete stackup and materials","rule priorities and regional overrides",
                                                   "all copper, drawings and plated-hole dimensions"]
                    if status=="observed":
                        data["noNewDrc"]=not data["introducedViolations"]
                        data["maskRestored"]=matches_reference(data["actualCopper"],reference)
                        status="passed" if all(data.get(k) is True for k in (
                            "nativeFidelity","noNewDrc","reopenedConnected","protectedRecords","maskRestored")) else "failed"
                    if not inspect_region_only and data["wallSeconds"] > MANIFEST["budget"]["maxWallSecondsPerRun"]:
                        status="timeout"
                    data["status"]=status
                    with path.open("x",encoding="utf8",newline="\n") as f:
                        f.write(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
                    results.append(result_record(path,data))
    return results


def matches_reference(lines, reference):
    if len(lines)!=1:
        return False
    l=lines[0]
    endpoints=sorted([(l["startX"],l["startY"]),(l["endX"],l["endY"])])
    return (l["layerId"]==reference[0] and abs(l["width"]-reference[3])<=0.001 and
            all(math.dist(a,b)<=0.001 for a,b in zip(endpoints, reference[1:3])))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board",required=True,choices=[b["id"] for b in MANIFEST["boards"]])
    parser.add_argument("--mode",action="append",choices=MANIFEST["budget"]["modes"],required=True)
    parser.add_argument("--trials",type=int,choices=[1,2,3],default=3)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--resume",action="store_true",help="Reuse completed slots in a previously interrupted output directory")
    parser.add_argument("--inspect-region-only",action="store_true",
                        help="Capture one R1 preview and native region evidence in a fresh output directory, without applying or scoring")
    base=os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home()/".cache"
    parser.add_argument("--cache-dir",type=Path,default=Path(base)/"ChatElectra"/"holdout-v1")
    args=parser.parse_args()
    if args.inspect_region_only and (args.trials != 1 or args.mode != ["R1-deterministic"] or args.resume):
        parser.error("--inspect-region-only requires one R1-deterministic trial and a fresh output directory")
    args.out.mkdir(parents=True,exist_ok=args.resume)
    b=next(b for b in MANIFEST["boards"] if b["id"]==args.board)
    preflight=json.loads((ROOT/"holdout-native-import.json").read_text(encoding="utf-8"))
    p=next(p for p in preflight["boards"] if p["id"]==args.board)
    runs=run(b,p,args.mode,args.cache_dir,args.out,args.trials,args.inspect_region_only)
    index="diagnostics.json" if args.inspect_region_only else "runs.json"
    (args.out/index).write_text(json.dumps(runs,indent=2)+"\n",encoding="utf8",newline="\n")
    print(json.dumps(runs,indent=2))
    if args.inspect_region_only and any(r["status"] != "diagnostic" for r in runs):
        raise SystemExit(1)
