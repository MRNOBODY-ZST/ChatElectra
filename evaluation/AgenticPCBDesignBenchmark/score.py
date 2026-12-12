"""Score a UTF-8 copy of Scorecard.csv with Python 3.9+."""
import csv
import sys
from pathlib import Path
from statistics import mean


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != "Board Item Criterion Score Evidence Block".split():
            raise ValueError("Unexpected CSV header")
        rows = {}
        for r in reader:
            key = (r["Board"], r["Item"])
            if key in rows or None in r or None in r.values():
                raise ValueError(f"Duplicate or malformed row {key}")
            rows[key] = r
        return rows


def score(path):
    template = read(Path(__file__).with_name("Scorecard.csv"))
    rows = read(path)
    if rows.keys() != template.keys() or len(rows) != 360:
        raise ValueError("Keep all 360 rows, including ungraded boards")
    levels = {}
    boards = dict.fromkeys(board for board, item in template)
    for board in boards:
        group = levels.setdefault(board[:2], [])
        points = []
        blocked = False
        for key in (k for k in template if k[0] == board):
            row = rows[key]
            value, flag = row["Score"].strip(), row["Block"].strip()
            if row["Criterion"] != template[key]["Criterion"]:
                raise ValueError(f"Changed criterion {key}")
            if value not in ("", "0", "5", "10") or flag not in ("", "BLOCK"):
                raise ValueError(f"Invalid score or flag {key}")
            if (value or flag) and not row["Evidence"].strip():
                raise ValueError(f"Missing evidence {key}")
            blocked |= bool(flag)
            if value:
                points.append(int(value))
        if len(points) < 10:
            group.append(None)
            if points or blocked:
                print(board, f"{len(points)}/10 graded", "BLOCK" if blocked else "")
            continue
        group.append(0 if blocked else sum(points))
        print(board, group[-1], f"BLOCK (raw {sum(points)})" if blocked else "")
    for level, group in levels.items():
        if None not in group:
            print(level, f"{mean(group):.2f}")
    if all(None not in g for g in levels.values()):
        print("TOTAL", f"{mean(map(mean, levels.values())):.2f}")
    else:
        print("Incomplete benchmark")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python score.py run.csv")
    try:
        score(sys.argv[1])
    except (ValueError, OSError, csv.Error) as error:
        sys.exit(str(error))
