from pathlib import Path
import argparse, hashlib, json, platform, sqlite3, statistics, sys, time

parser = argparse.ArgumentParser(
    description="Measure warm retrieval on 3,200 synthetic project passages."
)
parser.add_argument(
    "--engine",
    type=Path,
    default=Path(__file__).resolve().parent,
    help="knowledge directory of the trusted checkout to measure",
)
args = parser.parse_args()
sys.path.insert(0, str(args.engine.resolve()))
import kb

n = 3200
groups = (
    "connector orientation",
    "mask expansion",
    "crystal placement",
    "thermal pad",
    "via stitching",
    "USB return path",
    "keepout region",
    "bypass capacitor",
)
rows = [
    {
        "id": f"note-{i:04d}",
        "scope": "synth",
        "title": f"Board revision {i // 16}, lane {i % 16}",
        "summary": f"{groups[i % 8]} netname{i:04d} process lot{i % 23}",
        "keywords": [f"netname{i:04d}"],
        "requires": "synthetic",
        "citations": [],
    }
    for i in range(n)
]
db = sqlite3.connect(":memory:")
kb.populate_rows(db, rows, "synthetic")
queries = [f"netname{i:04d}" for i in range(0, n, 160)] + list(groups)
out = {
    "python": platform.python_version(),
    "sqlite": sqlite3.sqlite_version,
    "cpu": platform.processor(),
    "cards": n,
    "queries": len(queries),
    "runsPerQuery": 3,
    "modes": {},
}
for mode in ("lexical", "vector", "hybrid"):

    def query(q):
        return kb.search_index(db, q, "synth", 5, mode)["hits"]

    hits = [[(r["id"], r["score"], r["cosine"]) for r in query(q)] for q in queries]
    t = []
    for _ in range(3):
        for q in queries:
            start = time.perf_counter_ns()
            query(q)
            t.append((time.perf_counter_ns() - start) / 1e6)
    out["modes"][mode] = {
        "top5Sha256": hashlib.sha256(json.dumps(hits).encode()).hexdigest(),
        "p50Ms": round(statistics.median(t), 3),
        "p95Ms": round(sorted(t)[(len(t) * 95 + 99) // 100 - 1], 3),
    }
print(json.dumps(out, indent=2))
