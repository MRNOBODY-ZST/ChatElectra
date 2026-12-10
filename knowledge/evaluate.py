"""Compare the three retrieval modes on the versioned engineering queries."""
from contextlib import closing
import json
import math
import sqlite3
import sys
from time import perf_counter

from kb import DATA_DIR, ensure_index, search


def evaluate(db):
    digest = ensure_index(db)
    cases = json.loads((DATA_DIR / "queries.json").read_text(encoding="utf-8"))
    result = {"catalogHash": digest, "questions": len(cases), "modes": {}}
    for mode in ("lexical", "vector", "hybrid"):
        positive = hits = top1 = empty = 0
        delays = []
        misses = []
        for case in cases:
            start = perf_counter()
            actual = search(db, case["query"], case["scope"], mode=mode)["hits"]
            delays.append((perf_counter() - start) * 1000)
            ids = [card["id"] for card in actual]
            expected = case["expected"]
            if expected:
                positive += 1
                hits += expected in ids
                top1 += ids[:1] == [expected]
                if expected not in ids:
                    misses.append({"query":case["query"], "expected":expected, "returned":ids})
            else:
                empty += not ids
        result["modes"][mode] = {"positive":positive, "hitAt1":top1, "hitAt5":hits,
            "recallAt5":round(hits / positive, 4), "negative":len(cases) - positive, "correctEmpty":empty,
            "warmQueryP95Ms":round(sorted(delays)[math.ceil(0.95 * len(delays)) - 1], 3), "misses": misses}
    return result


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    with closing(sqlite3.connect(":memory:")) as db:
        print(json.dumps(evaluate(db), ensure_ascii=False, indent=2))
