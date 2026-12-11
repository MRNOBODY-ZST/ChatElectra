"""Split the three frozen TinyFPGA GND wires at their two documented cross-junctions."""

import argparse
from decimal import Decimal
from pathlib import Path
import re
from uuid import UUID, uuid5

from holdout import digest
from review_rescued_tinyfpga import CASE, SCHEMATIC


FROZEN = "44554a63847d10696118458421da6fa5a6114ca4e3905a39f900f827c8c6c3ce"
JUNCTIONS = [(Decimal("40.64"), Decimal("130.81")), (Decimal("88.9"), Decimal("130.81"))]
WIRE = re.compile(r"^\t\(wire\n(?:^\t\t[^\n]*\n)+^\t\)", re.M)
POINTS = re.compile(r"\(xy ([\d.-]+) ([\d.-]+)\) \(xy ([\d.-]+) ([\d.-]+)\)")
ID = re.compile(r'\(uuid "([a-f0-9-]{36})"\)')


def split_wires(data):
    if digest(data) != FROZEN:
        raise ValueError("Expected the frozen unmodified KiCad 10 rescue sheet")
    source = data.decode()
    for x, y in JUNCTIONS:
        if source.count(f"\n\t(junction\n\t\t(at {x} {y})") != 1:
            raise ValueError("Expected explicit source junction")
    changes = []

    def replace(match):
        wire = match[0]
        points = POINTS.search(wire)
        if not points:
            raise ValueError("Unsupported frozen wire encoding")
        x, y, xx, yy = map(Decimal, points.groups())
        a, b = (x, y), (xx, yy)
        inside = [p for p in JUNCTIONS if (p[0] - x) * (yy - y) == (p[1] - y) * (xx - x)
                  and min(a, b) < p < max(a, b)]
        if not inside:
            return wire
        old = ID.search(wire)[1]
        ordered = [a, *sorted(inside, reverse=a > b), b]
        pieces = []
        for i, (start, end) in enumerate(zip(ordered, ordered[1:])):
            uid = old if i == 0 else str(uuid5(UUID(old), f"junction-piece-{i}"))
            coords = f"(xy {start[0]} {start[1]}) (xy {end[0]} {end[1]})"
            pieces.append(ID.sub(f'(uuid "{uid}")', POINTS.sub(coords, wire)))
        changes.append({"sourceWire": old, "orderedPointsMm": [[str(c) for c in p] for p in ordered],
                        "pieceIds": [ID.search(w)[1] for w in pieces]})
        return "\n".join(pieces)

    result = WIRE.sub(replace, source)
    if sorted(len(row["pieceIds"]) for row in changes) != [2, 2, 3]:
        raise ValueError("Expected one horizontal wire and two crossing ground leads")
    return result.encode(), changes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New .kicad_sch file; use the original basename in a new folder")
    args = parser.parse_args()
    data, _ = split_wires((CASE / SCHEMATIC).read_bytes())
    with args.output.open("xb") as output:
        output.write(data)
