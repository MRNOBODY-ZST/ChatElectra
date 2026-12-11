"""Bind a bottom refill to the saved route result in the local write ledger."""
import json
import re
import subprocess
from pathlib import Path

import write_receipts


def run(args, *, apply):
    source, copy, previous = args["sourceBoardId"], args["boardId"], args["routeRequestId"]
    route = write_receipts.status(source, previous)
    if (source == copy or route.get("state") != "completed" or route.get("saved") is not True
            or route.get("sourceBoardId") != source or route.get("copyId") != copy or route.get("requestId") != previous
            or route.get("copyScope") != "board-with-schematic" or route.get("geometryVerified") is not True
            or route.get("protectedRecordsVerified") is not True or route.get("layer") != 2
            or not route.get("net") or not route.get("segments") or route.get("operation") is not None
            or (route.get("sourcePair") or {}).get("pcbId") != source or (route.get("copyPair") or {}).get("pcbId") != copy):
        raise ValueError("需要本机已保存且几何核验成功的底层单网配对布线回执，请核对来源板、副本和 routeRequestId。")
    fields = {"boardId": copy, "routeReceipt": route}
    if apply:
        ids = args["frameIds"]
        if (args["requestId"] == previous or not re.fullmatch("[a-f0-9]{64}", args["baselineId"])
                or not isinstance(ids,list) or not ids or not all(isinstance(i,str) and i.strip() for i in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError("需要重铺预览的 baselineId、独立的 requestId 和无重复的母区 ID。")
        fields.update(frameIds=sorted(ids), baselineId=args["baselineId"], requestId=args["requestId"])

    def execute():
        path = Path(__file__).resolve().parents[1] / "extension/scripts/route-copy-refill.mjs"
        proc = subprocess.run(["node", str(path)], input=json.dumps({"session": args["session"], "apply": apply, "fields": fields}),
                              capture_output=True, encoding="utf8", timeout=180)
        if proc.returncode:
            raise ValueError(proc.stderr.strip()[-1000:] or "未收到 EDA 回执。")
        result = json.loads(proc.stdout)
        if result.get("boardId") != copy or result.get("sourceBoardId") != source or result.get("routeRequestId") != previous:
            raise ValueError("宿主回执的源板、副本或前序请求不符。")
        return result

    if not apply:
        return execute()
    # Both write receipts use the original PCB as the durable request namespace.
    return write_receipts.dispatch({**args, "operation":"refill-route-copy", "boardId":source,
                                    "copyId":copy, "frameIds":fields["frameIds"]}, execute)
