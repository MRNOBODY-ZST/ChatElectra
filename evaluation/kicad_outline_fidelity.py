"""Read legacy KiCad Edge.Cuts lines in the board coordinate system."""
from collections import Counter, defaultdict
from decimal import Decimal
import re

from outline_fidelity import EXCEPTIONS, SCALE, edge, native_edges, number


# LCEDA's frozen KiCad import records give mil to five decimal places.
GRID = Decimal("0.00001")
TOKEN = re.compile(r'\s+|;[^\n]*|[()]|"(?:\\.|[^"\\])*"|[^\s();"]+')


def sexpr_tree(raw, root_kind):
    text = raw.decode("utf-8-sig")
    stack = [[]]
    offset = 0
    for match in TOKEN.finditer(text):
        if match.start() != offset:
            raise ValueError("Invalid KiCad token")
        offset = match.end()
        token = match[0]
        if token.isspace() or token.startswith(";"):
            continue
        if token == "(":
            group = []
            stack[-1].append(group)
            stack.append(group)
        elif token == ")":
            if len(stack) == 1:
                raise ValueError("Unexpected closing parenthesis")
            stack.pop()
        else:
            stack[-1].append(token[1:-1] if token.startswith('"') else token)
    if offset != len(text) or len(stack) != 1 or len(stack[0]) != 1 or stack[0][0][:1] != [root_kind]:
        raise ValueError(f"Malformed KiCad {root_kind}")
    return stack[0][0]


def board_tree(raw):
    return sexpr_tree(raw, "kicad_pcb")


def edge_objects(group, path=()):
    """Find layer references at any depth, including unsupported footprint-local outlines."""
    counts = Counter()
    for child in group[1:]:
        if not isinstance(child, list):
            continue
        if not child or not isinstance(child[0], str):
            raise ValueError("Invalid KiCad statement")
        kind = child[0]
        counts[kind] += 1
        location = (*path, f"{kind}[{counts[kind]}]")
        if any(isinstance(field, list) and field[:1] in (["layer"], ["layers"])
               and "Edge.Cuts" in field[1:] for field in child[1:]):
            yield child, location
        yield from edge_objects(child, location)


def source_edges(raw):
    board = board_tree(raw)
    versions = [v[1:] for v in board if isinstance(v, list) and v[:1] == ["version"]]
    if versions not in ([["4"]], [["20171130"]]):
        raise ValueError("Unsupported legacy KiCad board version")
    table, unknown = defaultdict(list), []
    for obj, location in edge_objects(board):
        ref = "/".join(location)
        try:
            if len(location) != 1 or obj[0] != "gr_line":
                raise ValueError("Only board-level straight Edge.Cuts lines are supported")
            fields = {}
            for field in obj[1:]:
                if not isinstance(field, list) or field[0] in fields:
                    raise ValueError("Unexpected or repeated line field")
                fields[field[0]] = field[1:]
            if (fields.keys() - {"start", "end", "layer", "width", "angle", "tstamp"}
                    or fields["layer"] != ["Edge.Cuts"] or len(fields["width"]) != 1
                    or any(len(fields[name]) != 2 for name in ("start", "end"))):
                raise ValueError("Unsupported Edge.Cuts line fields")
            if "angle" in fields and fields["angle"] != ["90"]:
                raise ValueError("Unsupported legacy gr_line angle field")
            width = number(fields["width"][0], "mm")
            if width < 0:
                raise ValueError("Negative source stroke")
            def point(name):
                x, y = (number(value, "mm").quantize(GRID) for value in fields[name])
                return x, -y
            key = edge(point("start"), point("end"), 0, width.quantize(GRID))
            table[key].append({"id": ref, "startMm": fields["start"], "endMm": fields["end"],
                               "widthMm": fields["width"][0]})
        except EXCEPTIONS as exc:
            unknown.append({"id": ref, "reason": str(exc)})
    return table, unknown


def compare_kicad_outline(source, native_row):
    left, unknown_source = source
    right, unknown_native = native_edges(native_row)

    def by_centerline(table):
        groups = defaultdict(list)
        for part, ids in table.items():
            groups[(part.start, part.end, part.sweep)].extend((part, ref) for ref in ids)
        return groups

    expected, observed = by_centerline(left), by_centerline(right)
    matches, missing, extra = [], [], []
    for key in sorted(expected.keys() | observed.keys()):
        src = sorted(expected[key], key=lambda row: row[0].width)
        dest = sorted(observed[key], key=lambda row: row[0].width)
        for (src_edge, src_ref), (dest_edge, dest_ref) in zip(src, dest):
            matches.append({"source": src_ref, "native": dest_ref, **dest_edge.as_dict(),
                            "sourceWidthMil": src_edge.width / SCALE,
                            "widthDeltaMil": (dest_edge.width - src_edge.width) / SCALE})
        missing.extend({"source": ref, **part.as_dict()} for part, ref in src[len(dest):])
        extra.extend({"native": ref, **part.as_dict()} for part, ref in dest[len(src):])
    centers_match = not missing and not extra
    all_known = bool(expected or observed) and not (unknown_source or unknown_native)
    widths_match = centers_match and all(m["widthDeltaMil"] == 0 for m in matches)
    return {"status": ("verified" if widths_match else "mismatch") if all_known else "unverified",
            "centerlines": ("verified" if centers_match else "mismatch") if all_known else "unverified",
            "matches": matches, "missing": missing, "extra": extra,
            "sourceUnparsed": unknown_source, "nativeUnparsed": unknown_native,
            "sourceToNative": {"x": "mm / 0.0254", "y": "-mm / 0.0254", "sourceComparisonGridMil": float(GRID)}}
