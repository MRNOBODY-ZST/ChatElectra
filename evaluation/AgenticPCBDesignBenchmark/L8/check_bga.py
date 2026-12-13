"""Compare an independent BGA pad reference with a native library readback."""
import argparse
import csv
from decimal import Decimal, InvalidOperation

HEADER = ["Ball", "X_mm", "Y_mm", "Diameter_mm"]


def read(path):
    pads = {}
    with open(path, encoding="utf-8-sig", newline="") as file:
        rows = csv.reader(file)
        if next(rows, None) != HEADER:
            raise ValueError(f"{path}: expected {HEADER}")
        for line, row in enumerate(rows, 2):
            if len(row) != 4:
                raise ValueError(f"{path}:{line}: expected four columns")
            ball = row[0].strip()
            if not ball or ball in pads:
                raise ValueError(f"{path}:{line}: empty or duplicate ball {ball!r}")
            values = tuple(map(Decimal, row[1:]))
            if not all(v.is_finite() for v in values) or values[2] <= 0:
                raise ValueError(f"{path}:{line}: invalid geometry")
            pads[ball] = values
    if "A1" not in pads:
        raise ValueError(f"{path}: missing A1")
    if len({v[:2] for v in pads.values()}) != len(pads):
        raise ValueError(f"{path}: coincident pads")
    return pads


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reference")
    parser.add_argument("readback")
    parser.add_argument("--tolerance-mm", default="0", help="EDA rounding allowance")
    args = parser.parse_args()
    try:
        tol = Decimal(args.tolerance_mm)
        if not tol.is_finite() or tol < 0:
            raise ValueError("invalid tolerance")
        ref, actual = read(args.reference), read(args.readback)
    except (ValueError, InvalidOperation, OSError, csv.Error) as error:
        parser.error(str(error))
    mismatches = 0
    for ball in sorted(ref.keys() | actual.keys()):
        a, b = ref.get(ball), actual.get(ball)
        if a is None or b is None or any(abs(x-y) > tol for x, y in zip(a, b)):
            print(ball, "expected", a, "got", b)
            mismatches += 1
    print(f"reference={len(ref)} readback={len(actual)} mismatches={mismatches}")
    return int(bool(mismatches))


if __name__ == "__main__":
    raise SystemExit(main())
