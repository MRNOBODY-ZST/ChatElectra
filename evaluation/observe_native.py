"""Sidecar observations for an unchanged run_native.py in a frozen worktree."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from threading import Event, Thread
from time import monotonic, time_ns
from unittest.mock import patch


def phase(script):
    s=script.strip()
    if s=="return await eda.dmt_Pcb.getAllPcbsInfo()":
        return "first-board-tree-read"
    if "dmt_Schematic.createSchematic" in s:
        return "import-board-association"
    if "source}=__CLI__.args" in s or "annulus}=__CLI__.args" in s:
        return "import-rule-translation"
    if "__CLI__.args.changes.every" in s:
        return "reopened-rule-readback"
    if "openDocument" in s or "closeDocument" in s:
        return "board-focus-or-reopen"
    if s=="return await eda.pcb_Document.save()":
        return "import-board-save"
    if s=="return await eda.sys_FileManager.getDocumentSource()":
        return "native-copper-readback"
    return "other-native-command" if s else None


def describe(result, events):
    if result.get("job",{}).get("jobId"):
        return "native-job-acknowledged"
    if result.get("reason")=="model-call-timeout":
        return "harness-process-timeout"
    if result.get("toolCalls"):
        return "model-tool-call-returned"
    if result.get("reason")=="native-attempt-error" and events and events[-1]["phase"]=="first-board-tree-read":
        return "initial-board-tree-request-ended-with-error"
    return "see-last-observed-phase"


def run_frozen(checkout, args):
    """Execute the pinned runner, observing only its transient command markers."""
    parser=argparse.ArgumentParser(add_help=False)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--board",required=True)
    parser.add_argument("--mode",action="append",required=True)
    parser.add_argument("--trials",type=int,default=3)
    opts,_=parser.parse_known_args(args)
    actual_run=subprocess.run
    runner=checkout/"evaluation"/"run_native.py"
    frozen=subprocess.check_output(["git","show","HEAD:evaluation/run_native.py"],cwd=checkout)
    stages=opts.out/"stages"
    launched=False
    launched_trace=None
    def invoke(command,*pos,**kw):
        nonlocal launched, launched_trace
        if not (isinstance(command,list) and len(command)>2 and command[0]=="node"
                and Path(command[1]).name=="native_baseline.mjs"):
            return actual_run(command,*pos,**kw)
        cfg=json.loads(Path(command[2]).read_text(encoding="utf8"))
        work=Path(cfg["directory"])
        mode=cfg["mode"]
        trial=next(i for i in range(1,opts.trials+1)
                   if not (opts.out/f"{opts.board}-{mode}-{i}.json").exists())
        log={"board":opts.board,"mode":mode,"trial":trial,"runnerSha256":sha256(frozen).hexdigest(),
             "phases":[]}
        stages.mkdir(parents=True,exist_ok=True)
        path=stages/f"{opts.board}-{mode}-{trial}.json"
        launched_trace=path
        launched=True
        with path.open("x",encoding="utf8",newline="\n") as pending:
            pending.write(json.dumps({**log,"classification":"native-child-launch-pending"})+"\n")
        start=monotonic()
        stop=Event()
        def sample():
            last=None
            while not stop.is_set():
                try:
                    # We never store EDA source, prompts, options or document IDs.
                    readback=work/"readback.js"
                    if readback.stat().st_mtime_ns==old_command:
                        stop.wait(0.25)
                        continue
                    with readback.open(encoding="utf8") as f:
                        current=phase(f.read(640))
                    if binding.exists() and binding.stat().st_mtime_ns!=old_binding:
                        current="model-binding-created"
                    if current and current!=last:
                        log["phases"].append({"phase":current,"seconds":round(monotonic()-start,2)})
                        last=current
                except (OSError,UnicodeError):
                    pass
                stop.wait(0.25)
        binding=work/"bound.json"
        old_binding=binding.stat().st_mtime_ns if binding.exists() else None
        marker=work/"readback.js"
        old_command=marker.stat().st_mtime_ns if marker.exists() else None
        watcher=Thread(target=sample,daemon=True)
        watcher.start()
        result={}
        try:
            proc=actual_run(command,*pos,**kw)
            if proc.returncode==0:
                result=json.loads(proc.stdout)
                recovery=path.with_suffix(".raw")
                recovery.write_text(json.dumps(result,ensure_ascii=False)+"\n",encoding="utf8",newline="\n")
            return proc
        except subprocess.TimeoutExpired:
            log["processOutcome"]="outer-process-timeout"
            raise
        finally:
            stop.set()
            watcher.join()
            log["childWallSeconds"]=round(monotonic()-start,3)
            log["classification"]=describe(result,log["phases"])
            if result:
                log["nativeStatus"]=result.get("status")
            path.write_text(json.dumps(log,indent=2)+"\n",encoding="utf8",newline="\n")
    # Imports inside the runner use the checkout's own modules, including its
    # import routines. Do not launch a second native attempt in this wrapper.
    for attempt in range(1,4):
        try:
            with patch.object(subprocess,"run",side_effect=invoke), patch.object(sys,"argv",[str(runner),*args]), \
                    patch.object(sys,"path",[str(runner.parent),*sys.path]):
                exec(compile(frozen,str(runner),"exec"),{"__name__":"__main__","__file__":str(runner)})
            for raw in stages.glob("*.raw"):
                if (opts.out/(raw.stem+".json")).is_file():
                    raw.unlink()
            return
        except (RuntimeError,subprocess.SubprocessError,OSError,json.JSONDecodeError) as error:
            if launched:
                # On Windows a process can release the temporary working directory
                # after the complete scored receipt has already been written.
                receipt=opts.out/launched_trace.name
                if receipt.is_file():
                    final=json.loads(receipt.read_bytes())
                    trace=json.loads(launched_trace.read_bytes())
                    if all(final.get(k)==trace.get(k) for k in ("board","mode","trial")):
                        trace["afterReceiptError"]={"type":type(error).__name__,"winerror":getattr(error,"winerror",None)}
                        launched_trace.write_text(json.dumps(trace,indent=2)+"\n",encoding="utf8",newline="\n")
                raise
            stages.mkdir(parents=True,exist_ok=True)
            kind="timeout" if "timeout" in str(error).lower() else type(error).__name__
            issue={"stage":"before-native-child","type":kind,"board":opts.board,"modes":opts.mode,"attempt":attempt}
            (stages/f"setup-{time_ns()}.json").write_text(json.dumps(issue)+"\n",encoding="utf8")
            if attempt==3 or "--resume" not in args:
                raise


if __name__=="__main__":
    if len(sys.argv)<3:
        raise SystemExit("Usage: python observe_native.py FROZEN_CHECKOUT --board ... --mode ... --out ...")
    run_frozen(Path(sys.argv[1]).resolve(),sys.argv[2:])
