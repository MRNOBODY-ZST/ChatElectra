"""Read a native route job against its pre-solve source and save only a freshly reviewed copy."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import write_receipts


def root():
    path = os.environ.get("CHATELECTRA_NATIVE_BASELINES")
    return Path(path) if path else write_receipts.database_path().parent / "native-route-baselines"


def invoke(action, session, args):
    script = Path(__file__).resolve().parents[1] / "extension/scripts/native-route-scope.mjs"
    proc = subprocess.run(["node", str(script)], input=json.dumps({"action":action, "session":session, "args":args}),
                          capture_output=True, encoding="utf8", timeout=110)
    if proc.returncode:
        raise ValueError((proc.stderr or "Missing official MCP reply").strip()[-900:])
    return json.loads(proc.stdout)


def key(value):
    return isinstance(value,str) and re.fullmatch("[0-9a-f]{64}",value)


def run(action, args):
    session = args["session"]
    if action == "capture":
        nets, layers = args["nets"], args.get("layers")
        if (not isinstance(nets,list) or not nets or not all(isinstance(n,str) and n.strip() for n in nets)
                or len(nets)!=len(set(nets))):
            raise ValueError("Supply distinct, nonempty net names")
        if layers is not None and (not isinstance(layers,list) or not layers
                or not all(type(v) is int and v>0 for v in layers) or len(layers)!=len(set(layers))):
            raise ValueError("Supply distinct positive integer layers")
        try:
            result = invoke(action,session,{"boardId":args["boardId"]})
        except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
            return {"status":"unknown","reason":str(exc)}
        if result.get("status") != "captured":
            return result
        if result.get("sourceBoardId")!=args["boardId"] or not key(result.get("sourceDigest")):
            raise ValueError("Host returned an unexpected baseline")
        baseline = {**result,"session":session,"nets":sorted(nets),"layers":sorted(layers) if layers else None,
                    "routeRequestId":args["routeRequestId"]}
        raw = json.dumps(baseline,sort_keys=True,separators=(",",":"),allow_nan=False).encode()
        identity = hashlib.sha256(raw).hexdigest()
        folder = root()
        folder.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=folder,delete=False) as out:
            temporary = Path(out.name)
            out.write(raw)
        try:
            os.replace(temporary, folder / (identity+".json"))
        finally:
            temporary.unlink(missing_ok=True)
        return {k:v for k,v in {**baseline,"baselineId":identity}.items() if k not in {"existingPcbIds","session","sourceTab"}}

    identity = args["baselineId"]
    if not key(identity) or (action=="save" and not key(args["reviewId"])):
        raise ValueError("Supply the baselineId and, for save, the reviewId returned by the workbench")
    path = root() / (identity+".json")
    if not path.is_file():
        return {"status":"unknown","saved":None,"reason":"No local pre-solve baseline","saveDisposition":"not-dispatched"}
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=identity:
        raise ValueError("Baseline digest differs")
    baseline = json.loads(raw)
    if baseline["session"]!=session or baseline["sourceBoardId"]==args["boardId"]:
        raise ValueError("Expected the result copy in the captured session")
    if action == "review":
        offset,limit=args.get("offset",0),args.get("limit",40)
        if "inspectTargetLine" in args and type(args["inspectTargetLine"]) is not bool:
            raise ValueError("Expected a boolean for inspectTargetLine")
        if type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=100:
            raise ValueError("Expected offset >= 0 and limit 1–100")
        try:
            return invoke(action,session,{**args,"baseline":baseline})
        except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
            return {"status":"unknown","saved":None,"reason":str(exc)}

    source = baseline["sourceBoardId"]
    if args["requestId"] == baseline["routeRequestId"]:
        raise ValueError("Use a separate requestId for save")
    def execute():
        result=invoke(action,session,{**args,"baseline":baseline})
        if result.get("saveDisposition")=="saved-and-read-back":
            if (result.get("status")!="in-scope" or result.get("saved") is not True or result.get("sourceBoardId")!=source
                    or result.get("copyId")!=args["boardId"] or result.get("jobId")!=args["jobId"] or result.get("reviewId")!=args["reviewId"]):
                raise ValueError("Unexpected host save receipt")
            state="completed"
        elif result.get("saveDisposition")=="outcome-unknown":
            state="partial"
        else:
            state="failed"
        return {**result,"operation":"save-reviewed-native-route","sourceBoardId":source,"requestId":args["requestId"],"state":state}
    return write_receipts.dispatch({**args,"boardId":source,"copyId":args["boardId"],"operation":"save-reviewed-native-route"},execute)
