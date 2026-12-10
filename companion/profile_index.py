"""Measure indexed identity and spatial queries on a captured PCB snapshot."""
import argparse
from contextlib import closing
import json
import math
from pathlib import Path
import random
import sqlite3
import statistics
import sys
import time

sys.dont_write_bytecode = True
from eir import ingest, query


def percentiles(values):
    values=sorted(values)
    return {"samples":len(values),"p50Ms":round(statistics.median(values),5),
            "p95Ms":round(values[math.ceil(0.95*len(values))-1],5),"maxMs":round(values[-1],5)}


def run(snapshot, count=120, seed=609):
    objects=snapshot["objects"]
    if not objects or count<100:
        raise ValueError("需要非空工程快照和至少 100 次查询")
    rng=random.Random(seed)
    tests=[rng.choice(objects) for _ in range(count)]
    with closing(sqlite3.connect(":memory:")) as db:
        started=time.perf_counter_ns()
        key=ingest(db,snapshot)["snapshot"]
        build=(time.perf_counter_ns()-started)/1e6
        by_id=[];spatial=[]
        for obj in tests:
            start=time.perf_counter_ns()
            result=query(db,key,object_id=obj["id"])
            by_id.append((time.perf_counter_ns()-start)/1e6)
            assert result["items"]==[obj]
            start=time.perf_counter_ns()
            hits=query(db,key,area=obj["bbox"],limit=1000)
            spatial.append((time.perf_counter_ns()-start)/1e6)
            if not hits["hasMore"]:
                assert obj["id"] in [v["id"] for v in hits["items"]]
        return {"schema":snapshot["schema"],"pcbRevision":snapshot["revision"],"observedObjects":len(objects),
                "seed":seed,"uniqueSelectedIds":len({o["id"] for o in tests}),"indexBuildMs":round(build,5),
                "identity":percentiles(by_id),"bbox":percentiles(spatial),"storage":"warm in-memory SQLite",
                "sqliteVersion":sqlite3.sqlite_version,"pythonVersion":sys.version.split()[0]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot",type=Path)
    parser.add_argument("--samples",type=int,default=120)
    parser.add_argument("--out",type=Path)
    args=parser.parse_args()
    result=json.dumps(run(json.loads(args.snapshot.read_bytes()),args.samples),indent=2)
    if args.out:
        with args.out.open("x",encoding="utf8") as out:out.write(result+"\n")
    print(result)
