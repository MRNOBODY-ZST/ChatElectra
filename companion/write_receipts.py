"""Keep a local dispatch record across harness restarts."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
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


def receipt(row):
    if row["result"] is not None:
        return json.loads(row["result"])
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
                return receipt(row)
            db.execute("INSERT INTO writes(board_id,request_id,signature,started) VALUES(?,?,?,?)",
                       (*key, signature, timestamp()))
        # Commit before the side effect. A killed process leaves an unresolved record.
        try:
            result = execute()
            if (not isinstance(result, dict) or result.get("sourceBoardId") != key[0] or
                    result.get("requestId") != key[1] or result.get("state") not in {"completed", "partial", "failed"}):
                raise ValueError("host returned a receipt for an unknown action or board")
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
