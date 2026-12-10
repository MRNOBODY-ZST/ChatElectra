"""Convert a pinned native EasyEDA Pro archive in an isolated project and audit its actual host readback."""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import tempfile
from zipfile import ZipFile
from io import BytesIO

from holdout import ROOT, digest
from import_live import hidden, import_project, invoke
from probe_poured import copy_native_project, directory_digest


def rows(raw):
    return [json.loads(line) for line in raw.splitlines() if line.strip()]


def package_checks(manifest, cache):
    base = cache / manifest["id"] / manifest["revision"]
    for entry in manifest["files"]:
        if digest((base / entry["path"]).read_bytes()) != entry["sha256"]:
            raise ValueError("Cached file differs from frozen source: " + entry["path"])
    package = base / manifest["files"][0]["path"]
    raw = package.read_bytes()
    with ZipFile(BytesIO(raw)) as z:
        for key, expected in manifest["documents"].items():
            if z.namelist().count(key) != 1 or digest(z.read(key)) != expected:
                raise ValueError("Native archive document differs: " + key)
    return package, raw


def source_comparison(manifest, raw, actual):
    with ZipFile(BytesIO(raw)) as archive:
        name = next(k for k in manifest["documents"] if k.endswith(".epcb"))
        pcb = archive.read(name)
        source = rows(pcb)
    lines = [r for r in source if r[0] == "LINE"]
    host = {r["id"]:r for r in actual["lines"]}
    def geometries(row, sign):
        points = [[row[5], sign*row[6]], [row[7], sign*row[8]]]
        current = host.get(row[1])
        if not current or (row[3],row[4],bool(row[10])) != (current["net"],current["layer"],current["locked"]):
            return False
        return abs(row[9] - current["width"]) <= 0.001 and all(
            abs(p-q) <= 0.001 for a,b in zip(sorted(points),sorted([current["a"],current["b"]])) for p,q in zip(a,b))
    refs = {r[3]: r[8] for r in source if r[0] == "ATTR" and r[7] == "Designator"}
    src_pads = Counter((refs.get(r[1]),r[2],r[3]) for r in source if r[0]=="PAD_NET" and r[3])
    live_pads = Counter((r["ref"],r["number"],r["net"]) for r in actual["pins"] if r.get("net"))
    src_nets = {r[1] for r in source if r[0]=="NET" and r[1]}
    return {"packagePcbSha256":digest(pcb), "namedNetSetMatches":src_nets==set(actual["names"])-{""},
        "sourceNetCount":len(src_nets), "hostNetCount":len(set(actual["names"])-{""}),
        "designatorsMatch":sorted(refs.values())==actual["designators"], "sourceLineCount":len(lines),
        "hostLineCount":len(actual["lines"]), "matchesByRawIdAndMilGeometry":{
            "preserveY":sum(geometries(r,1) for r in lines),"negateY":sum(geometries(r,-1) for r in lines)},
        "sourceViaCount":sum(r[0]=="VIA" for r in source),"hostViaCount":len(actual["vias"]),
        "sourceConnectedComponentPadAssignments":sum(src_pads.values()),"hostConnectedComponentPadAssignments":sum(live_pads.values()),
        "componentPadNetMultisetsMatch":src_pads==live_pads,
        "missingPadAssignments":[list(x) for x in (src_pads-live_pads).elements()],
        "additionalPadAssignments":[list(x) for x in (live_pads-src_pads).elements()]}


def convert(work, payload):
    seed=json.loads(subprocess.check_output(["node",str(ROOT.parent/"extension/scripts/routing-benchmark.mjs"),
                                            "--export",str(work/"seed")],encoding="utf8"))
    with hidden(Path(seed["projectPath"])) as converter:
        try:
            return import_project(work,converter,work/"converted",payload,".epro",file_type="EasyEDA Pro")
        except (RuntimeError,ValueError,subprocess.SubprocessError) as err:
            # Query only our isolated converter, before its guaranteed close.
            try:
                recent=invoke(work,converter,"return (await eda.sys_Log.sort()).slice(-8).map(l=>({type:l.type,message:String(l.message).replace(/<[^>]*>/g,'').slice(0,220)}));")
            except (RuntimeError,ValueError,subprocess.SubprocessError) as log_error:
                recent={"unavailable":str(log_error)}
            raise RuntimeError(str(err)+"; converterMessages="+json.dumps(recent,ensure_ascii=False).replace(str(work),"<converter>")) from err


def snapshot(work, project, nets, wanted=None, timeout=180):
    with hidden(project) as session:
        cfg=work/"read-config.json"
        cfg.write_text(json.dumps({"work":str(work),"session":session,"nets":nets,"wantedBoardId":wanted}),encoding="utf8")
        proc=subprocess.run(["node",str(ROOT/"keygle-snapshot.mjs"),str(cfg)],capture_output=True,encoding="utf8",errors="replace",timeout=timeout)
        if proc.returncode:
            raise RuntimeError(proc.stderr.replace(str(work),"<isolated-project>")[-1400:])
        return json.loads(proc.stdout)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path)
    parser.add_argument("--cache",type=Path,default=Path(os.environ["LOCALAPPDATA"])/"ChatElectra"/"native-holdout")
    args=parser.parse_args()
    if args.report.exists():
        raise FileExistsError(args.report)
    manifest=json.loads((ROOT/"native-holdout"/"key-gle.json").read_bytes())
    package,raw=package_checks(manifest,args.cache)
    report={"board":manifest["id"], "sourceSha256":digest(raw), "variant":"original", "nativeArchiveType":"EasyEDA Pro",
            "hostOpenMethod":"official importProjectByProjectFile to isolated EPRJ3 then a whole-project copy",
            "runnerRevision":subprocess.check_output(["git","rev-parse","HEAD"],cwd=ROOT,text=True).strip(),
            "phase":"convert-native-archive"}
    try:
        with tempfile.TemporaryDirectory(prefix="ce-keygle-") as tmp:
            work=Path(tmp)
            project=convert(work,raw)
            report["phase"]="duplicate-converted-project"
            clone,fingerprint=copy_native_project(work/"converted",project,work/"independent")
            report["convertedDirectorySha256"]=fingerprint
            try:
                report["phase"]="read-independent-project"
                state=snapshot(work,clone,manifest["lowSpeedNetsForFutureMask"])
                report.update(host=state,sourceToHost=source_comparison(manifest,raw,state))
                report["phase"]="completed"
            finally:
                report["convertedDirectoryAfterSha256"]=directory_digest(work/"converted")[0]
                if report["convertedDirectoryAfterSha256"]!=fingerprint:raise ValueError("Original converted project changed")
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as err:
        report["error"]=str(err)
    report["sourceAfterSha256"]=digest(package.read_bytes())
    if report["sourceAfterSha256"]!=report["sourceSha256"]:report["error"]="Original cache hash changed"
    with args.report.open("x",encoding="utf8",newline="\n") as f:
        json.dump(report,f,ensure_ascii=False,separators=(",",":"));f.write("\n")
    print(json.dumps({"phase":report["phase"], "error":report.get("error"), "host":report.get("host",{}).get("bridge")}))
    return int("error" in report)


if __name__=="__main__":
    raise SystemExit(main())
