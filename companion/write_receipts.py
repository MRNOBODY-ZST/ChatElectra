"""Keep a local dispatch record across harness restarts."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3


def database_path():
    override = os.environ.get("CHATELECTRA_RECEIPT_DB")
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA" if os.name == "nt" else "XDG_STATE_HOME")
    return Path(base or Path.home() / ".local/state") / "ChatElectra" / "write-receipts.sqlite3"


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def open_database(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=20)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS writes (
        board_id TEXT NOT NULL, request_id TEXT NOT NULL, signature TEXT NOT NULL,
        started TEXT NOT NULL, finished TEXT, result TEXT, reason TEXT,
        PRIMARY KEY (board_id, request_id))""")
    return db


def read_row(db, board_id, request_id):
    return db.execute("SELECT * FROM writes WHERE board_id=? AND request_id=?",
                      (board_id, request_id)).fetchone()


def named(value):
    return isinstance(value, str) and bool(value.strip())


def distinct_ids(values):
    return (isinstance(values, list) and bool(values) and all(map(named, values))
            and len(set(values)) == len(values))


def valid_path(path):
    if not isinstance(path, dict) or not named(path.get("net")):
        return False
    layer, width, segments = path.get("layer"), path.get("widthMil"), path.get("segments")
    if (type(layer) is not int or layer < 1 or type(width) not in (int, float)
            or not math.isfinite(width) or width <= 0 or not isinstance(segments, list) or not segments):
        return False
    for segment in segments:
        if not isinstance(segment, dict) or not named(segment.get("id")):
            return False
        for point in (segment.get("start"), segment.get("end")):
            if not isinstance(point, dict) or not all(
                    type(point.get(k)) in (int, float) and math.isfinite(point[k]) for k in ("x", "y")):
                return False
    return True


def route_verified(result, args):
    batch = "paths" in result
    paths = result["paths"] if batch else [result]
    if (result.get("geometryVerified") is not True or not isinstance(paths, list)
            or (batch and not 2 <= len(paths) <= 3) or not all(map(valid_path, paths))):
        return False
    nets = [p["net"] for p in paths]
    scope = result.get("copyScope", "pcb-only")
    if not distinct_ids(nets) or scope not in ("pcb-only", "board-with-schematic"):
        return False
    if scope == "board-with-schematic":
        if batch or any(not isinstance(result.get(pair), dict) or result[pair].get("pcbId") != result[board]
                        for pair, board in (("sourcePair", "sourceBoardId"), ("copyPair", "copyId"))):
            return False
    if args is None:
        return True
    if args.get("copyScope", "pcb-only") != scope:
        return False
    # The planner may reorder nets, but never change the selected layer.
    return (distinct_ids(args.get("nets")) and sorted(nets) == sorted(args["nets"])
            and all(p["layer"] == args.get("layer") for p in paths))


def refill_verified(result):
    frames, rebuilt = result.get("frameIds"), result.get("rebuilt")
    if (result.get("boardId") != result["copyId"] or result.get("layer") != 2
            or not named(result.get("routeRequestId")) or result["routeRequestId"] == result["requestId"]
            or not named(result.get("baselineId")) or not distinct_ids(frames)
            or not isinstance(rebuilt, list) or len(rebuilt) != len(frames)):
        return False
    return (all(isinstance(item, dict) and item.get("parent") in frames and item.get("layer") == 2
                and type(item.get("fills")) is int and item["fills"] > 0 for item in rebuilt)
            and distinct_ids([item.get("id") for item in rebuilt])
            and distinct_ids([item["parent"] for item in rebuilt]))


def completed(result, args=None):
    """Verify operation-specific readback, including on lookup of older ledger entries."""
    if (not isinstance(result, dict) or result.get("state") != "completed" or result.get("error")
            or result.get("saved") is not True
            or not all(named(result.get(k)) for k in ("sourceBoardId", "requestId", "copyId"))
            or result["sourceBoardId"] == result["copyId"]):
        return False
    operation = result.get("operation")
    if args is not None and (result["sourceBoardId"] != args.get("boardId")
                             or result["requestId"] != args.get("requestId") or operation != args.get("operation")):
        return False
    if operation == "save-reviewed-native-route":
        return (result.get("status") == "in-scope" and result.get("saveDisposition") == "saved-and-read-back"
                and named(result.get("jobId")) and named(result.get("reviewId"))
                and (args is None or all(result[k] == args.get(k) for k in ("copyId", "jobId", "reviewId"))))
    if result.get("protectedRecordsVerified") is not True:
        return False
    if operation == "refill-route-copy":
        keys = ("copyId", "routeRequestId", "baselineId", "frameIds")
        return refill_verified(result) and (args is None or all(result[k] == args.get(k) for k in keys))
    return operation is None and route_verified(result, args)


def unconfirmed(board_id, request_id, result, reason):
    return {"state":"outcome-unknown", "sourceBoardId":board_id, "requestId":request_id,
            "saved":None, "reason":reason, "hostReceipt":result}


def checked(result, board_id, request_id, args=None):
    if (isinstance(result, dict) and result.get("sourceBoardId") == board_id
            and result.get("requestId") == request_id):
        if result.get("state") in ("partial", "failed") or completed(result, args):
            return result
        if result.get("state") == "outcome-unknown" and result.get("saved") is None:
            return result
    return unconfirmed(board_id, request_id, result,
                       "Incomplete or mismatched host receipt. Inspect the project before another write.")


def receipt(row, args=None):
    if row["result"] is not None:
        return checked(json.loads(row["result"]), row["board_id"], row["request_id"], args)
    return {"state": "outcome-unknown", "sourceBoardId": row["board_id"],
            "requestId": row["request_id"], "started": row["started"], "saved": None,
            "reason": row["reason"] or "No confirmed host reply yet. Inspect existing boards before another write."}


def status(board_id, request_id, path=None):
    path = path or database_path()
    if path.is_file():
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=20)) as db:
            db.row_factory = sqlite3.Row
            table = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='writes'").fetchone()
            row = read_row(db, board_id, request_id) if table else None
            if row is not None:
                return receipt(row)
    return {"state": "no-local-record", "sourceBoardId": board_id, "requestId": request_id}


def dispatch(args, execute, path=None):
    encoded = json.dumps(args, sort_keys=True, separators=(",", ":"), allow_nan=False)
    signature = hashlib.sha256(encoded.encode()).hexdigest()
    key = (args["boardId"], args["requestId"])
    with closing(open_database(path or database_path())) as db:
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = read_row(db, *key)
            if row is not None:
                if row["signature"] != signature:
                    raise ValueError("requestId already bound to different planning parameters or session")
                return receipt(row, args)
            db.execute("INSERT INTO writes(board_id,request_id,signature,started) VALUES(?,?,?,?)",
                       (*key, signature, timestamp()))
        # Commit before the side effect. A killed process leaves an unresolved record.
        try:
            result = checked(execute(), *key, args)
            body = json.dumps(result, allow_nan=False)
        except Exception as exc:
            with db:
                db.execute("UPDATE writes SET finished=?,reason=? WHERE board_id=? AND request_id=?",
                           (timestamp(), str(exc)[:1000], *key))
            return receipt(read_row(db, *key))
        with db:
            db.execute("UPDATE writes SET finished=?,result=? WHERE board_id=? AND request_id=?",
                       (timestamp(), body, *key))
        return result
