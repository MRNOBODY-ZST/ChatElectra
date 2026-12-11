"""Reconstruct a single-sheet legacy KiCad schematic from wire geometry and its cached symbol library."""
from collections import defaultdict
import re


def symbol_library(text):
    library = {}
    symbol = None
    for line in text.splitlines():
        fields = line.split()
        if not fields:
            continue
        if fields[0] == "DEF":
            if symbol is not None or fields[1] in library:
                raise ValueError("duplicate or unterminated library DEF")
            symbol = {"pins": [], "power": fields[-1] == "P"}
            library[fields[1]] = symbol
        elif fields[0] == "ALIAS" and symbol is not None:
            for alias in fields[1:]:
                if alias in library:
                    raise ValueError("duplicate library ALIAS " + alias)
                library[alias] = symbol
        elif fields[0] == "X" and symbol is not None:
            _, name, number, x, y, _length, _direction, _s1, _s2, unit, convert, kind, *shapes = fields
            symbol["pins"].append((number, name, int(x), int(y), int(unit), int(convert), kind, "N" in shapes))
        elif fields[0] == "ENDDEF":
            symbol = None
    if not library or symbol is not None:
        raise ValueError("missing or unterminated symbol definitions")
    return library


def place(block, library):
    def require(tag):
        rows = [line.split() for line in block if line.startswith(tag+" ")]
        if len(rows) != 1:
            raise ValueError("component has missing or ambiguous " + tag)
        return rows[0]

    if any(row.startswith("AR ") for row in block):
        raise ValueError("unmodeled hierarchical reference annotation")
    _, model, ref = require("L")
    _, unit, convert, _stamp = require("U")
    _, origin_x, origin_y = require("P")
    matrices = [line.split() for line in block if re.fullmatch(r"\s*(?:-?[01]\s+){3}-?[01]\s*", line)]
    if len(matrices) != 1 or int(unit) < 1 or int(convert) < 1:
        raise ValueError("missing or invalid orientation or variant for "+ref)
    a, b, c, d = map(int, matrices[0])
    if a*a+b*b != 1 or c*c+d*d != 1 or a*c+b*d != 0:
        raise ValueError("non-orthogonal orientation for "+ref)
    symbol = library.get(model)
    if symbol is None:
        raise ValueError("missing cached symbol "+model)
    pins = []
    for number, name, x, y, pin_unit, pin_convert, kind, hidden in symbol["pins"]:
        if pin_unit not in (0, int(unit)) or pin_convert not in (0, int(convert)):
            continue
        xy = (int(origin_x)+a*x+b*y, int(origin_y)+c*x+d*y)
        power_name = name if symbol["power"] or hidden and kind == "W" else None
        if ref.startswith("#") != symbol["power"] or power_name in ("", "~"):
            raise ValueError("unsupported virtual component or power name for "+ref)
        pins.append((None if symbol["power"] else (ref, number), xy, power_name))
    if not pins:
        raise ValueError("no pins for symbol unit "+ref+"."+unit)
    return (ref, int(unit)), pins


def on_segment(point, segment):
    (x, y), ((a, b), (c, d)) = point, segment
    return (min(a, c) <= x <= max(a, c) and min(b, d) <= y <= max(b, d)
            and (x-a)*(d-b) == (y-b)*(c-a))


class Groups:
    def __init__(self, coordinates):
        self.parent = {p: p for p in coordinates}

    def root(self, p):
        while p != self.parent[p]:
            self.parent[p] = self.parent[self.parent[p]]
            p = self.parent[p]
        return p

    def join(self, a, b):
        self.parent[self.root(a)] = self.root(b)


def read_connections(sch_text, lib_text):
    """Return groups with physical [ref, pin] pairs, explicit labels and their schematic coordinates.

    pin-only groups retain isolated pins. Automatic names assigned by a netlist exporter are
    deliberately left empty. Unknown constructs prevent an affirmative whole-sheet result.
    """
    result = {"status": "unknown", "unknown": [], "groups": []}
    try:
        library = symbol_library(lib_text)
        rows = sch_text.splitlines()
        if not rows or rows[0] not in ("EESchema Schematic File Version 2", "EESchema Schematic File Version 4"):
            raise ValueError("unsupported schematic header")
        wires, labels, joins, no_connect = [], defaultdict(set), set(), set()
        pin_points, units, sheets = {}, set(), []
        line = 1
        while line < len(rows):
            entry = rows[line].strip()
            line += 1
            if entry.startswith("$Descr "):
                end = rows.index("$EndDescr", line)
                sheets.extend(row.split()[1:] for row in rows[line:end] if row.startswith("Sheet "))
                line = end + 1
            elif entry == "$Comp":
                end = rows.index("$EndComp", line)
                identity, pins = place(rows[line:end], library)
                if identity in units:
                    raise ValueError("duplicate component unit "+str(identity))
                units.add(identity)
                for pin, xy, power in pins:
                    if power:
                        labels[power].add(xy)
                    if pin:
                        if pin in pin_points and pin_points[pin] != xy:
                            raise ValueError("pin has ambiguous multiple positions "+str(pin))
                        pin_points[pin] = xy
                line = end + 1
            elif entry == "Wire Wire Line":
                x1, y1, x2, y2 = map(int, rows[line].split())
                line += 1
                if (x1, y1) == (x2, y2):
                    raise ValueError("zero-length wire")
                wires.append(((x1, y1), (x2, y2)))
            elif entry.startswith(("Text GLabel ", "Text Label ")):
                name = rows[line].strip()
                line += 1
                if not name or re.search(r"[\[\]{}~\\]", name):
                    raise ValueError("unsupported bus or formatted net label "+name)
                labels[name].add(tuple(map(int, entry.split()[2:4])))
            elif entry.startswith(("Connection ~ ", "NoConn ~ ")):
                xy = tuple(map(int, entry.split()[2:]))
                if len(xy) != 2:
                    raise ValueError("malformed junction or no-connect marker")
                (joins if entry.startswith("Connection ") else no_connect).add(xy)
            elif entry.startswith("Text Notes "):
                line += 1
            elif entry == "Wire Notes Line":
                line += 1
            elif entry.startswith(("LIBS:", "EELAYER ")) or entry in ("", "$EndSCHEMATC"):
                continue
            else:
                raise ValueError(f"unmodeled schematic record at line {line}: {entry}")
        if rows[-1].strip() != "$EndSCHEMATC" or sheets != [["1", "1"]] or not pin_points:
            raise ValueError("incomplete or non-single-sheet schematic")
        label_points = {p for points in labels.values() for p in points}
        ends = {p for wire in wires for p in wire}
        vertices = {*ends, *joins, *no_connect, *label_points, *pin_points.values()}
        groups = Groups(vertices)
        # Crossing wire interiors with no connecting object stay distinct. An explicit
        # junction joins every wire there. Refuse unmarked multi-wire crossings with a
        # pin/label rather than choosing its conductor by record order.
        for p in vertices:
            touching = [w for w in wires if on_segment(p, w)]
            if len(touching) > 1 and p not in ends and p not in joins:
                raise ValueError(f"ambiguous attachment at wire crossing {p}")
            if p in no_connect and (touching or p in label_points or sum(xy == p for xy in pin_points.values()) != 1):
                raise ValueError(f"conflicting or unattached no-connect marker {p}")
            if p in joins and not touching:
                raise ValueError(f"orphan junction {p}")
            for start, _end in touching:
                groups.join(start, p)
        for coordinates in labels.values():
            first = min(coordinates)
            for p in coordinates:
                groups.join(p, first)
        parts = defaultdict(lambda: {"pins": [], "pinLocations": [], "labels": [], "wires": [],
                                     "labelAnchors": [], "noConnect": []})
        for pin, p in sorted(pin_points.items()):
            group = parts[groups.root(p)]
            group["pins"].append(list(pin))
            group["pinLocations"].append({"pin": list(pin), "xy": list(p)})
            if p in no_connect:
                group["noConnect"].append(list(pin))
        for name, coordinates in sorted(labels.items()):
            group = parts[groups.root(min(coordinates))]
            group["labels"].append(name)
            group["labelAnchors"].extend({"name": name, "xy": list(p)} for p in sorted(coordinates))
        for a, b in wires:
            parts[groups.root(a)]["wires"].append([list(a), list(b)])
        result["groups"] = sorted(parts.values(), key=lambda g: (g["pins"], g["labels"]))
        result["componentUnits"] = len(units)
        result["physicalComponents"] = len({ref for ref, _ in pin_points})
        result["physicalPins"] = len(pin_points)
        result["wireCount"] = len(wires)
        result["junctions"] = len(joins)
        result["groupCount"] = len(parts)
        result["status"] = "observed"
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
        result["unknown"].append(str(error))
    return result
