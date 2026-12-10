"""Local B-tree identity index and spatial R-tree for versioned LCEDA region snapshots."""
import argparse
from contextlib import closing
from decimal import Decimal, ROUND_HALF_EVEN
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys

KEYS = ("left", "right", "bottom", "top")


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def nm(value):
    if isinstance(value, bool) or not isinstance(value,(int,float)):
        raise ValueError("expected numerical mil coordinate")
    scaled = Decimal(str(value))*25400
    if not scaled.is_finite():
        raise ValueError("nonfinite coordinate")
    result = int(scaled.to_integral_value(rounding=ROUND_HALF_EVEN))
    if abs(result) > 2147483647:
        raise ValueError("coordinate exceeds the signed 32-bit nanometre index")
    return result


def rectangle(box):
    left,right,bottom,top = (nm(box[k]) for k in KEYS)
    if left>right or bottom>top:
        raise ValueError("invalid bounds")
    return left,right,bottom,top


def ingest(store, document):
    if document["schema"]!="chatelectra.region/1" or document["unit"]!="mil" or document["coordinateFrame"]!="native-board":
        raise ValueError("unsupported region snapshot")
    project,board,rev=(document[k] for k in ("projectId","boardId","revision"))
    if not project or not board or not re.fullmatch("[a-f0-9]{64}",rev):
        raise ValueError("incomplete identity")
    region=canonical(rectangle(document["bounds"]))
    signature=hashlib.sha256(canonical([project,board,rev,region]).encode()).hexdigest()
    payload_hash=hashlib.sha256(canonical(sorted(document["objects"],key=lambda o:o["id"])).encode()).hexdigest()
    with store:
        store.execute("BEGIN IMMEDIATE")
        store.execute("CREATE TABLE IF NOT EXISTS snapshots(id TEXT PRIMARY KEY,project TEXT,board TEXT,revision TEXT,region TEXT,layers TEXT,content TEXT)")
        store.execute("CREATE TABLE IF NOT EXISTS objects(rowid INTEGER PRIMARY KEY,snapshot TEXT,identifier TEXT,net TEXT,data TEXT,UNIQUE(snapshot,identifier))")
        store.execute("CREATE VIRTUAL TABLE IF NOT EXISTS geometry USING rtree_i32(rowid,xmin,xmax,ymin,ymax)")
        row=store.execute("SELECT content,layers FROM snapshots WHERE id=?",(signature,)).fetchone()
        layers=canonical(document["layers"])
        if row:
            if row!=(payload_hash,layers):
                raise ValueError("different content for same source revision and region")
            return {"snapshot":signature,"existing":True}
        store.execute("INSERT INTO snapshots VALUES(?,?,?,?,?,?,?)",(signature,project,board,rev,region,layers,payload_hash))
        for o in document["objects"]:
            if not isinstance(o["id"],str) or not o["id"] or not isinstance(o["type"],str):
                raise ValueError("object needs native identity and type")
            coords=rectangle(o["bbox"])
            cursor=store.execute("INSERT INTO objects(snapshot,identifier,net,data) VALUES(?,?,?,?)",
                                 (signature,o["id"],o.get("net"),canonical(o)))
            store.execute("INSERT INTO geometry VALUES(?,?,?,?,?)",(cursor.lastrowid,*coords))
    return {"snapshot":signature,"existing":False,"objects":len(document["objects"])}


def metadata(db,key):
    row=db.execute("SELECT project,board,revision,region,layers FROM snapshots WHERE id=?",(key,)).fetchone()
    if not row:
        raise ValueError("unknown snapshot")
    return row


def query(db,key,object_id=None,area=None,limit=25):
    metadata(db,key)
    if not 1<=limit<=1000:
        raise ValueError("limit must be 1–1000")
    if object_id is not None:
        rows=db.execute("SELECT data FROM objects WHERE snapshot=? AND identifier=?",(key,object_id)).fetchall()
    else:
        left,right,bottom,top=rectangle(area)
        rows=db.execute("""SELECT o.data FROM geometry g JOIN objects o ON o.rowid=g.rowid
            WHERE g.xmin<=? AND g.xmax>=? AND g.ymin<=? AND g.ymax>=? AND o.snapshot=?
            ORDER BY o.identifier LIMIT ?""",(right,left,top,bottom,key,limit+1)).fetchall()
    return {"items":[json.loads(r[0]) for r in rows[:limit]],"hasMore":len(rows)>limit}


def compare(db,source,target):
    p1,b1,r1,area1,layers1=metadata(db,source)
    p2,b2,r2,area2,layers2=metadata(db,target)
    if p1!=p2 or area1!=area2:
        raise ValueError("compare snapshots from the same project and observed region")
    rows=lambda k:dict(db.execute("SELECT identifier,data FROM objects WHERE snapshot=?",(k,)))
    left,right=rows(source),rows(target)
    changed=sorted(k for k in left.keys() & right.keys() if left[k]!=right[k])
    removed=sorted(left.keys()-right.keys())
    added=sorted(right.keys()-left.keys())
    locked=[k for k in changed+removed if json.loads(left[k]).get("locked") is True]
    return {"sourceBoard":b1,"targetBoard":b2,"sourceRevision":r1,"targetRevision":r2,
            "layersChanged":layers1!=layers2,"added":added,"removed":removed,"changed":changed,
            "changedOrMissingPreviouslyLocked":locked, "scope":"objects observed inside the common region"}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",required=True,type=Path)
    sub=parser.add_subparsers(dest="action",required=True)
    sub.add_parser("ingest").add_argument("file",type=Path)
    q=sub.add_parser("query")
    q.add_argument("snapshot")
    pick=q.add_mutually_exclusive_group(required=True)
    pick.add_argument("--id")
    pick.add_argument("--box",help="left,bottom,right,top in mil")
    q.add_argument("--limit",type=int,default=25)
    cmp=sub.add_parser("diff")
    cmp.add_argument("source")
    cmp.add_argument("target")
    args=parser.parse_args()
    if args.action!="ingest" and not args.db.is_file():
        raise ValueError("snapshot database does not exist")
    with closing(sqlite3.connect(args.db,timeout=30)) as db:
        if args.action=="ingest":
            return ingest(db,json.loads(args.file.read_bytes()))
        if args.action=="query":
            area=None
            if args.box:
                left,bottom,right,top=map(float,args.box.split(","))
                area=dict(left=left,bottom=bottom,right=right,top=top)
            return query(db,args.snapshot,args.id,area,args.limit)
        return compare(db,args.source,args.target)


if __name__=="__main__":
    sys.stdout.reconfigure(encoding="utf8")
    try:
        print(json.dumps(main(),indent=2,ensure_ascii=False))
    except (OSError,ValueError,KeyError,sqlite3.Error) as error:
        print(str(error),file=sys.stderr)
        sys.exit(1)
