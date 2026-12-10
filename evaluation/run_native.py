"""Run real LCEDA baselines against an imported, preflighted holdout board."""
import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile

from holdout import MANIFEST, ROOT, digest, get_board, inspect_eagle, inspect_kicad
from import_live import hidden, import_project


def result_record(path, data):
    return {**{key:data[key] for key in ("board","mode","trial","status","wallSeconds","maskedSha256")},
            "evidenceFile":path.name,"evidenceSha256":digest(path.read_bytes()),
            "candidates":data.get("candidates",1),"replans":data.get("replans",0)}


def run(board, preflight, tools, cache, output, repeat):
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
                        if identity!=(board["id"],mode,trial,preflight["maskedSha256"]):
                            raise ValueError(f"Existing report does not match its slot: {path}")
                        results.append(result_record(path,data))
                        continue
                    project=import_project(work,converter,work/tag,payload,ext)
                    with hidden(project) as session:
                        cfg=work/"args.json"
                        cfg.write_text(json.dumps({"directory":temp,"session":session,"mode":mode,
                                                   "layer":reference[0],"net":board["targetNet"]}),encoding="utf8")
                        proc=subprocess.run(["node",str(ROOT/"native_baseline.mjs"),str(cfg)],capture_output=True,
                                            encoding="utf8",errors="replace",timeout=150)
                    if proc.returncode:
                        raise RuntimeError(proc.stderr[-2000:])
                    data=json.loads(proc.stdout)
                    status=data.pop("status")
                    data.update({"board":board["id"],"trial":trial,"maskedSha256":digest(payload),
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
                    if data["wallSeconds"] > MANIFEST["budget"]["maxWallSecondsPerRun"]:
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
    base=os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home()/".cache"
    parser.add_argument("--cache-dir",type=Path,default=Path(base)/"ChatElectra"/"holdout-v1")
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=args.resume)
    b=next(b for b in MANIFEST["boards"] if b["id"]==args.board)
    preflight=json.loads((ROOT/"holdout-native-import.json").read_text(encoding="utf-8"))
    p=next(p for p in preflight["boards"] if p["id"]==args.board)
    runs=run(b,p,args.mode,args.cache_dir,args.out,args.trials)
    (args.out/"runs.json").write_text(json.dumps(runs,indent=2)+"\n",encoding="utf8",newline="\n")
    print(json.dumps(runs,indent=2))
