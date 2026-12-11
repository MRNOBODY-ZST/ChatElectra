"""Compare two registered, millimetre-scale drill inventories with explicit per-axis tolerances."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal


def number(value):
    if type(value) not in (int, float, Decimal):
        raise ValueError("expected a finite numeric dimension")
    value = Decimal(str(value))
    if not value.is_finite():
        raise ValueError("expected a finite numeric dimension")
    return value


def point(value):
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError("expected two coordinates")
    return tuple(number(n) for n in value)


@dataclass(frozen=True)
class Hole:
    uid: str
    ends: tuple
    diameter: Decimal
    plating: str

    def evidence(self):
        points = [[float(x), float(y)] for x, y in self.ends]
        data = {"id": self.uid, "pointMm": points[0], "diameterMm": float(self.diameter), "plating": self.plating}
        if len(points) == 2:
            data["endMm"] = points[1]
        return data


def parse(rows, side):
    if not isinstance(rows, (list, tuple)):
        raise ValueError(f"{side} inventory must be an array")
    result = {}
    for index, row in enumerate(rows):
        try:
            uid = row["id"]
            if not isinstance(uid, str) or not uid.strip() or uid in result:
                raise ValueError("missing or duplicate hole ID")
            ends = (point(row["pointMm"]),)
            if "endMm" in row:
                ends += (point(row["endMm"]),)
                if ends[0] == ends[1]:
                    raise ValueError("slot has coincident endpoints")
            diameter = number(row["diameterMm"])
            plating = row["plating"]
            if diameter <= 0 or plating not in ("PTH", "NPTH"):
                raise ValueError("invalid diameter or plating")
            result[uid] = Hole(uid, ends, diameter, plating)
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"{side} row {index}: {error}") from error
    return result


def alignment(left, right):
    # Choose the undirected slot orientation with the smallest maximum
    # coordinate error, then smallest total error. Round holes have one center.
    arrangements = [right.ends]
    if len(right.ends) == 2:
        arrangements.append(tuple(reversed(right.ends)))
    choices = []
    for reverse, ends in enumerate(arrangements):
        deltas = [(abs(a-x), abs(b-y)) for (a,b), (x,y) in zip(left.ends, ends)]
        maximum = max(max(v) for v in deltas)
        choices.append((maximum, sum(dx+dy for dx,dy in deltas), bool(reverse), deltas))
    maximum, _, reverse, deltas = min(choices)
    return maximum, {"expectedId": left.uid, "observedId": right.uid, "maxCoordinateDeltaMm": float(maximum),
                     "diameterDeltaMm": float(abs(left.diameter-right.diameter)),
                     "endpointDeltasMm": [[float(x), float(y)] for x,y in deltas], "reversedSlot": reverse}


def nearby(expected, observed, tolerance):
    # Undirected slot correspondence implies the two minimum X coordinates
    # differ by at most the axis tolerance. Filter on that before checking both endpoints.
    indexed = defaultdict(list)
    for hole in observed.values():
        indexed[len(hole.ends)].append((min(x for x,_ in hole.ends), hole.uid))
    lookup = {}
    for shape, pairs in indexed.items():
        pairs.sort()
        lookup[shape] = ([x for x,_ in pairs], [uid for _,uid in pairs])
    for left in expected.values():
        xs, ids = lookup.get(len(left.ends), ([], []))
        x = min(x for x,_ in left.ends)
        for uid in ids[bisect_left(xs, x-tolerance):bisect_right(xs, x+tolerance)]:
            right = observed[uid]
            delta, match = alignment(left, right)
            if delta <= tolerance:
                yield left, right, match


def compare_holes(expected_rows, observed_rows, coordinate_tolerance_mm, diameter_tolerance_mm):
    """Match only unique physical holes. Neither coordinates nor hole attributes are adjusted."""
    result = {"status": "invalid-input", "expectedCount": len(expected_rows) if isinstance(expected_rows, (list, tuple)) else None,
              "observedCount": len(observed_rows) if isinstance(observed_rows, (list, tuple)) else None,
              "matchedCount": 0, "matches": [], "discrepancies": [], "duplicateGroups": [], "ambiguousGroups": []}
    try:
        xy, diameter = number(coordinate_tolerance_mm), number(diameter_tolerance_mm)
        if xy < 0 or diameter < 0:
            raise ValueError("tolerances must be nonnegative")
        expected = parse(expected_rows, "expected")
        observed = parse(observed_rows, "observed")
    except ValueError as error:
        result["discrepancies"].append({"kind": "invalid-input", "reason": str(error)})
        return result

    graph = {}
    for side, items in (("expected", expected), ("observed", observed)):
        coincident = defaultdict(list)
        for uid, hole in items.items():
            graph[side, uid] = set()
            coincident[tuple(sorted(hole.ends))].append(uid)
        for ids in coincident.values():
            if len(ids) < 2:
                continue
            ids.sort()
            result["duplicateGroups"].append({"side": side, "ids": ids, "rows": [items[i].evidence() for i in ids]})
            for uid in ids[1:]:
                graph[side, ids[0]].add((side, uid))
                graph[side, uid].add((side, ids[0]))
    edges, conflicts = {}, defaultdict(list)
    for left, right, match in nearby(expected, observed, xy):
        a, b = ("expected", left.uid), ("observed", right.uid)
        reasons = []
        if left.plating != right.plating:
            reasons.append("plating")
        if abs(left.diameter-right.diameter) > diameter:
            reasons.append("diameter")
        if reasons:
            detail = {**match, "fields": reasons, "expectedDiameterMm": float(left.diameter),
                      "observedDiameterMm": float(right.diameter), "expectedPlating": left.plating, "observedPlating": right.plating}
            conflicts[a].append(detail)
            conflicts[b].append(detail)
        else:
            graph[a].add(b)
            graph[b].add(a)
            edges[left.uid, right.uid] = match
    visited = set()
    for (left_id, right_id), match in sorted(edges.items()):
        a, b = ("expected", left_id), ("observed", right_id)
        if graph[a] == {b} and graph[b] == {a}:
            result["matches"].append(match)
            visited.update((a, b))
    # Keep both sides of an attribute discrepancy in one report where possible.
    # Such evidence edges are added only after the unique matches are decided.
    unresolved = {node: neighbors.copy() for node, neighbors in graph.items() if node not in visited}
    for a in unresolved:
        for conflict in conflicts[a]:
            left, right = ("expected", conflict["expectedId"]), ("observed", conflict["observedId"])
            if left in unresolved and right in unresolved:
                unresolved[left].add(right)
                unresolved[right].add(left)
    for seed in sorted(graph):
        if seed in visited:
            continue
        pending, group = [seed], set()
        while pending:
            node = pending.pop()
            if node not in group:
                group.add(node)
                pending.extend(unresolved[node]-group)
        visited.update(group)
        left = sorted(uid for side,uid in group if side == "expected")
        right = sorted(uid for side,uid in group if side == "observed")
        ids = {"expectedIds": left, "observedIds": right}
        if any(graph[node] for node in group):
            kind = "ambiguous"
            strict = [edges[uid, other] for uid in left for side,other in sorted(graph["expected",uid])
                      if side == "observed"]
            result["ambiguousGroups"].append({**ids, "eligiblePairs": strict})
        else:
            kind = "missing" if left else "extra"
        evidence = {(c["expectedId"], c["observedId"]): c for node in group for c in conflicts[node]}
        if evidence and kind in ("missing", "extra"):
            kind = "attribute-conflict"
        result["discrepancies"].append({"kind": kind, **ids, "expectedRows": [expected[i].evidence() for i in left],
                                       "observedRows": [observed[i].evidence() for i in right],
                                       "nearbyAttributeConflicts": [evidence[k] for k in sorted(evidence)]})
    result["matchedCount"] = len(result["matches"])
    result["status"] = "discrepancies" if result["discrepancies"] else "matched"
    return result
