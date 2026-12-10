"""Run the shared bottom-copper capture and measurement CLIs for an MCP client."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4


EVALUATION = Path(__file__).resolve().parents[1] / "evaluation"
sys.path.insert(0, str(EVALUATION))
from model_process import run_harness


TIME_LIMIT_SECONDS = 210
MAX_REPLY_BYTES = 8192
CAPTURE_FILES = ("native.json", "bottom-full.gbl", "bottom-copperfilled.gbl")


def capture_root():
    override = os.environ.get("CHATELECTRA_POUR_CAPTURES")
    if override:
        return Path(override).expanduser().resolve()
    base = os.environ.get("LOCALAPPDATA" if os.name == "nt" else "XDG_STATE_HOME")
    return (Path(base or Path.home() / ".local/state") / "ChatElectra" / "pour-captures").resolve()


def published(directory):
    return all((directory / name).is_file() and not (directory / name).is_symlink() for name in CAPTURE_FILES)


def harness_reply(result):
    def size(data):
        return len(json.dumps(data, ensure_ascii=False).encode("utf8"))

    if size(result) <= MAX_REPLY_BYTES:
        return result
    result = dict(result)
    result["responseCompacted"] = True
    if "pourFrames" in result:
        result["pourFrameCount"] = len(result.pop("pourFrames"))
        result["frameEvidence"] = "native.json#/frames"
    if size(result) <= MAX_REPLY_BYTES:
        return result
    # A long path or net name must not hide the actual numerical answer.
    compact = {k: result[k] for k in ("status", "captureId", "reason", "responseCompacted", "pourFrameCount",
               "frameEvidence", "lowerNm", "upperNm", "lowerMil", "upperMil") if k in result}
    if "pourNets" in result:
        compact["pourNetCount"] = len(result["pourNets"])
        compact["netScope"] = "union-of-requested-pour-nets"
        compact["netEvidence"] = "native.json#/frames"
    if "nominalRuleReview" in result:
        reviewed = result["nominalRuleReview"]
        compact["nominalRuleReview"] = {k: reviewed[k] for k in ("status","scope","reason","thresholdNm","lowerMarginNm",
            "upperMarginNm","regionalAndManufacturingApplicability","ruleSha256") if k in reviewed}
        if "reason" in compact["nominalRuleReview"]:
            compact["nominalRuleReview"]["reason"] = compact["nominalRuleReview"]["reason"][:300]
        compact["matrixEvidence"] = "native.json#/ruleSnapshot"
        compact["nativeCandidateClearance"] = result["nativeCandidateClearance"]
    for key in ("boardId", "designSha256", "net", "startId", "endId", "projectedCandidate", "pourNets",
                "pourNet", "captureDir", "trace", "gerberSha256", "upperWitness"):
        if key in result and size({**compact, key: result[key]}) <= MAX_REPLY_BYTES:
            compact[key] = result[key]
    return compact


def run(args, *, gap=False):
    live = "session" in args
    if live == ("captureId" in args):
        raise ValueError("Supply exactly one of session (capture) or captureId (offline replay)")
    fields = ("net","startId","endId") if gap else ("traceId","traceNet")
    for field in ("boardId", *fields, "pourNet", "session" if live else "captureId"):
        value = args[field]
        if not isinstance(value, str) or not value or value != value.strip() or "\0" in value:
            raise ValueError("Expected nonempty, unpadded text for " + field)
    extra_nets = args.get("additionalPourNets", [])
    if not isinstance(extra_nets, list) or not all(
            isinstance(net, str) and net and net == net.strip() and "\0" not in net for net in extra_nets):
        raise ValueError("additionalPourNets must be a list of exact nonempty net names")
    net_names = [args["pourNet"], *extra_nets]
    if len(net_names) != len(set(net_names)) or args["net" if gap else "traceNet"] in net_names:
        raise ValueError("Target net and reference pour nets must all be distinct")
    if gap:
        if args["startId"] == args["endId"]:
            raise ValueError("The gap must bind two different anchor IDs")
        if (not live or "designSha256" in args) and not re.fullmatch("[0-9a-f]{64}", str(args.get("designSha256",""))):
            raise ValueError("Expected the source PCB designSha256")
    capture_id = uuid4().hex if live else args["captureId"]
    if not re.fullmatch(r"[0-9a-f]{32}", capture_id):
        raise ValueError("Expected a 32-character lowercase hexadecimal captureId")
    root = capture_root()
    directory = root / capture_id
    if directory.resolve().parent != root or directory.is_symlink():
        raise ValueError("Invalid workbench capture directory")
    if live and directory.exists():
        raise FileExistsError("Capture ID already exists")
    if not live and not published(directory):
        return {"status": "unknown", "reason": "capture-not-found-or-incomplete"}
    if gap:
        command = [sys.executable, str(EVALUATION / "preview_gap_pour.py"), str(directory), "--board-id="+args["boardId"],
                   "--net="+args["net"], "--start-id="+args["startId"], "--end-id="+args["endId"]]
        if "designSha256" in args:
            command.append("--design-sha256="+args["designSha256"])
    else:
        script = "capture_pour_clearance.py" if live else "review_pour_distance.py"
        command = [sys.executable, str(EVALUATION / script), str(directory),
                   "--trace-id=" + args["traceId"], "--trace-net=" + args["traceNet"]]
        if live:
            command.append("--board-id=" + args["boardId"])
    command.append("--pour-net=" + args["pourNet"])
    command.extend("--additional-pour-net=" + net for net in extra_nets)
    if live:
        command.append("--session=" + args["session"])
    try:
        expected_status = "bounded"
        try:
            output = run_harness(command, "\n", EVALUATION, TIME_LIMIT_SECONDS).stdout
        except subprocess.CalledProcessError as error:
            # Both shared CLIs use exit 1 for a valid, evidence-based unknown.
            if error.returncode != 1 or not error.stdout:
                raise ValueError((error.stderr or "").strip()[:1200] or f"worker-exit-{error.returncode}") from error
            expected_status = "unknown"
            output = error.stdout
        result = json.loads(output)
        if result.get("status") != expected_status:
            raise ValueError("Copper measurement status contradicts the worker exit")
        if expected_status == "bounded":
            if gap:
                bound = (result.get("kind") == "unrouted-bottom-gap/v1" and result.get("pourNets") == net_names
                         and result.get("layer") == 2 and all(result.get(k) == args[k] for k in fields)
                         and re.fullmatch("[0-9a-f]{64}",str(result.get("designSha256","")))
                         and ("designSha256" not in args or result["designSha256"] == args["designSha256"]))
            else:
                trace = result["trace"]
                bound = ((trace["id"], trace["net"], trace["layer"]) == (args["traceId"], args["traceNet"], 2) and
                         (result.get("pourNets") == net_names and "pourNet" not in result if extra_nets
                          else result.get("pourNet") == args["pourNet"] and "pourNets" not in result))
            if result["boardId"] != args["boardId"] or (live and result["sessionId"] != args["session"]) or not bound:
                return {"status": "unknown", "reason": "measurement-identity-mismatch"}
        else:
            reason = result.get("reason")
            if not isinstance(reason, str) or not reason:
                raise ValueError("Unrecognized copper measurement response")
            result = {"status": "unknown", "reason": reason[:1200]}
    except subprocess.TimeoutExpired:
        result = {"status": "unknown", "reason": "workbench-measurement-timeout", "timeoutSeconds": TIME_LIMIT_SECONDS}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        result = {"status": "unknown", "reason": str(error)[:1200]}
    # The capture CLI publishes all three files together after checking the live
    # readback. A later analysis timeout can leave a valid capture for replay.
    result.pop("captureDir", None)
    result.pop("captureId", None)
    if published(directory):
        result.update(captureId=capture_id, captureDir=str(directory))
    elif result["status"] == "bounded":
        return {"status": "unknown", "reason": "capture-not-found-or-incomplete"}
    return harness_reply(result)
