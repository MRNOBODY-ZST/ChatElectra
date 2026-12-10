"""Compare a registered gap-to-pour distance with the same capture's nominal spacing matrices."""
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re
import subprocess

from review_pour_distance import bound_frames, capture_identity, identifier
from verify_pour_spacing import track_to_pour


def snapshot_digest(snapshot):
    """Use the collector's number serialization and recursive key ordering."""
    process = subprocess.run(
        ["node", "--input-type=module", "-e", """
            import {readFileSync} from 'node:fs';
            import {sha} from './copper-inventory.mjs';
            process.stdout.write(sha(JSON.parse(readFileSync(0,'utf8'))));
        """], cwd=Path(__file__).resolve().parent,
        input=json.dumps(snapshot, allow_nan=False, separators=(",", ":")).encode(),
        capture_output=True, timeout=10, check=True)
    return process.stdout.decode("ascii")


def matrices(snapshot, names):
    assignments = snapshot["assignments"]
    if not isinstance(assignments, list) or any(
            r.get("type") not in ("net", "netClass") or
            (r["type"] == "netClass" and not isinstance(r.get("sub"), list)) for r in assignments):
        raise ValueError("missing-net-assignments")
    category = snapshot["rules"]["config"]["Spacing"]["Safe Spacing"]
    result = []
    for name in names:
        direct = [r for r in assignments if r.get("type") == "net" and r.get("name") == name]
        if len(direct) != 1 or any(r.get("type") == "netClass" and
                any(m.get("name") == name for m in r.get("sub", [])) for r in assignments):
            raise ValueError("needs-one-direct-assignment:" + name)
        for field in ("Safe Spacing", "Copper Safe Spacing"):
            ref = direct[0].get(field)
            if ref == "default":
                selected = [key for key, rule in category.items() if rule.get("isSetDefault") is True]
                if len(selected) != 1:
                    raise ValueError("ambiguous-default-spacing")
                key = selected[0]
            else:
                key = ref
            if not isinstance(key, str) or key not in category:
                raise ValueError("unresolved-spacing-reference:" + name)
            rule = category[key]
            if (type(rule.get("status")) is not int or rule["status"] != 0 or
                    set(rule["tables"]) != {"1"} or type(rule["tables"]["1"].get("status")) is not int
                    or rule["tables"]["1"]["status"] != 1):
                raise ValueError("unverified-layer-table-mode:" + key)
            result.append({"net": name, "field": field, "reference": ref, "key": key,
                           "ruleStatus": rule["status"], **track_to_pour(rule, "1")})
    return result


def review_rule_matrices(native, lower_nm, upper_nm):
    result = {"status": "unknown", "scope": "nominal-track-to-bottom-pour-union",
              "regionalAndManufacturingApplicability": "not-certified"}
    try:
        lower, upper = Decimal(str(lower_nm)), Decimal(str(upper_nm))
        if not (lower.is_finite() and upper.is_finite() and 0 <= lower <= upper):
            raise ValueError("invalid-distance-bounds")
        if (native["kind"] != "unrouted-bottom-gap/v1" or native["ratlineCalculation"] != "active"
                or type(native["ratlineCount"]) is not int or native["ratlineCount"] != 1):
            raise ValueError("expected-one-active-gap")
        capture_identity(native)
        start, end = native["captureStart"], native["captureEnd"]
        digest = start["ruleSha256"]
        if (start != end or not re.fullmatch("[a-f0-9]{64}", digest) or not identifier(start["tabId"])
                or any(native[key] != start[key] or not identifier(start[key])
                       for key in ("boardId", "projectId", "sessionId", "ratlineId"))
                or native["designSha256"] != start["designSha256"]):
            raise ValueError("unbound-rule-capture")
        snapshot = native["ruleSnapshot"]
        if snapshot_digest(snapshot) != digest:
            raise ValueError("rule-snapshot-digest-mismatch")
        result["ruleSha256"] = digest
        target = native["gap"]["net"]
        additional = native.get("additionalPourNets", [])
        if not isinstance(additional, list):
            raise ValueError("invalid-reference-net-list")
        names = [target, native["pourNet"], *additional]
        if (native["gap"]["layer"] != 2 or native["unit"] != "mil" or
                not all(identifier(name) for name in names) or len(set(names)) != len(names)):
            raise ValueError("invalid-bottom-net-scope")
        bound_frames(native, set(names[1:]))
        types = native["nativeRecordTypes"]
        if (not isinstance(types, list) or not {"RULE", "RULE_SELECTOR", "RULE_TEMPLATE"}.issubset(types)
                or any(not identifier(kind) or "REGION" in kind.upper() for kind in types)):
            raise ValueError("regional-rule-applicability-unresolved")
        if snapshot["pairs"] != {"Safe Spacing": [], "Creepage Distance": []}:
            raise ValueError("net-pair-rules-unresolved")
        rows = matrices(snapshot, names)
        result.update(matrices=rows, targetNet=target, pourNets=names[1:], layer=2)
        # A single union distance cannot identify which net supplied the nearest
        # feature. Leave different per-net thresholds for per-net evidence.
        thresholds = {Decimal(row["cells"][0]["value"]) *
                      (1_000_000 if row["nativeUnit"] == "mm" else 25_400) for row in rows}
        if len(thresholds) != 1:
            raise ValueError("different-nominal-thresholds-need-per-net-review")
        limit = thresholds.pop()
        status = "indeterminate"
        if lower >= limit:
            status = "meets-nominal-matrix"
        elif upper < limit:
            status = "below-nominal-matrix"
        result.update(status=status, thresholdNm=str(limit), thresholdMil=str(limit / 25_400),
                      lowerMarginNm=str(lower - limit), upperMarginNm=str(upper - limit))
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, RecursionError,
            InvalidOperation, subprocess.SubprocessError) as error:
        result["reason"] = str(error)
    return result
