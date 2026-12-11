"""Offline import audit. Frozen runs and matrices are never written by this module."""
import argparse
from collections import Counter
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path

from holdout import MANIFEST, ROOT, digest, get_board, inspect_eagle, inspect_kicad
from import_live import source_inventory
from run_native import matches_reference


# Each qualified reader enumerates its native format, canonicalizes units, and
# identifies *every* source field which contributed to a comparable observation.
DOMAINS = {
    "stackup-materials": "完整层序、层角色、铜厚、介质厚度与材料参数",
    "rules-and-overrides": "全部规则定义、网类绑定、区域轮廓、优先级、有效局部规则",
    "nets-and-components": "所有网络、器件身份、位姿/面、焊盘编号及网归属",
    "routed-copper-and-vias": "逐段真实铜与各过孔网络、层跨、直径、孔径、镀孔和位置",
    "pads-and-mechanical-holes": "焊盘逐层形状、旋转、过孔/槽/非镀孔尺寸与层归属",
    "zones-and-derived-copper": "覆铜轮廓、开窗、实际填充、孤岛规则及焊盘连接",
    "outlines-and-drawings": "所有板边、内孔、文字、丝印、阻焊、锡膏及绘图",
}


def item(key, status, detail, evidence):
    return {"id": key, "status": status, "detail": detail, "evidence": evidence}


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


@dataclass
class Extraction:
    """Trusted, format-specific code returns its independently enumerated physical observations.

    inventory is the set of all raw field IDs yielded by the format parser.
    consumed[field-ID] names its physical domain. Unknown, unimplemented or
    opaque fields remain in inventory. values[domain] is either a collection
    of fully attributed physical objects, or an explicitly enumerated empty
    collection. Empty collections also need a consumed inventory marker.
    """
    inventory: set
    consumed: dict
    values: dict


def compare_complete_import(masked_bytes, native_bytes, source_reader, native_reader):
    """New-series API for reviewed readers, never JSON-provided callbacks or booleans."""
    records = []
    hashes = {"maskedSha256": digest(masked_bytes), "nativeSha256": digest(native_bytes)}
    if not masked_bytes or not native_bytes or (source_reader is not None and source_reader is native_reader):
        raise ValueError("Expected two populated artifacts and independent reviewed readers")
    sides = {}
    for name, raw, reader in (("source", masked_bytes, source_reader), ("native", native_bytes, native_reader)):
        if reader is None:
            records.append(item(name + "-coverage", "unverified", "缺少该格式完整、独立的物理语义读取器", hashes))
            continue
        extracted = reader(raw)
        if not isinstance(extracted, Extraction):
            raise ValueError("Reader must return a field-level extraction")
        sides[name] = extracted
        unseen = sorted(extracted.inventory - extracted.consumed.keys())
        foreign = sorted(extracted.consumed.keys() - extracted.inventory)
        bad = {k: v for k, v in extracted.consumed.items() if v not in DOMAINS}
        complete = bool(extracted.inventory) and not unseen and not foreign and not bad and set(extracted.values) == set(DOMAINS)
        records.append(item(name + "-coverage", "verified" if complete else "unverified", "原始清点与解析覆盖核对",
                            {"fields": len(extracted.inventory), "unconsumed": unseen, "absentFromInput": foreign,
                             "unclassified": bad, **hashes}))
    for domain, description in DOMAINS.items():
        if len(sides) != 2 or any(domain not in side.consumed.values() or not isinstance(side.values.get(domain), list)
                                 for side in sides.values()):
            records.append(item(domain, "unverified", description, hashes))
            continue
        # Compare multisets. Reordered records are allowed. Duplicate objects
        # remain significant. Readers normalize only witnessed unit/frame changes.
        normalized = {}
        for name, side in sides.items():
            rows = side.values[domain]
            if any(not isinstance(row, dict) or set(row) != {"kind", "identity", "properties"}
                   or not isinstance(row["kind"], str) or not row["kind"] or not isinstance(row["identity"], str)
                   or not row["identity"] or not isinstance(row["properties"], dict) or not row["properties"] for row in rows):
                raise ValueError("Expected physical records with kind, identity and properties")
            normalized[name] = Counter(canonical(row) for row in rows)
        left, right = normalized["source"], normalized["native"]
        status = "verified" if left == right else "mismatch"
        if not left and not right and domain != "zones-and-derived-copper":
            status = "unverified"
        records.append(item(domain, status, description, {
            "sourceObjects": sum(left.values()), "nativeObjects": sum(right.values()),
            "missingSample": list((left - right).elements())[:3], "extraSample": list((right - left).elements())[:3]}))
    return {**hashes, "nativeFidelity": all(r["status"] == "verified" for r in records), "checks": records}


def legacy_checks(board, original, masked, evidence):
    result = []
    segment_counts = (inspect_eagle if board["path"].endswith(".brd") else inspect_kicad)(original, board["targetNet"])[0]
    for variant, raw in (("original", original), ("masked", masked)):
        src = source_inventory(raw, board)
        capture = evidence[variant]
        observed = capture["nativeCounts"]
        checks = {
            "component-count": (len(src["refs"]), observed["components"]),
            "named-net-count": (len(src["nets"]), observed["nets"]),
            "assigned-pad-count": (len(src["padMap"]), observed["namedPads"]),
            "via-count": (src["vias"], observed["vias"]),
            "enabled-copper-layer-count": (segment_counts["copperLayers"], len(observed["copperLayers"])),
            "target-trace-count": (segment_counts["targetTrackRecords"] - (variant == "masked"), observed["targetLines"]),
        }
        for key, (left, right) in checks.items():
            result.append(item(variant + "." + key, "verified" if left == right else "mismatch",
                               "计数，不证明所有对象几何或归属", {"source": left, "native": right}))
        foreign_nets = capture.get("netDifferences", {})
        if any(foreign_nets.get(k) for k in ("missing", "extra")):
            result.append(item(variant + ".net-name-difference", "known-difference", "导入后网名差异样本", foreign_nets))
        if capture.get("missingSourceBoardSilkTexts"):
            result.append(item(variant + ".silk-difference", "mismatch", "原生回读缺少源板文字",
                               capture["missingSourceBoardSilkTexts"]))
    return result


def inspect_trial(path, preflight, board):
    path = path.resolve(strict=True)
    raw = path.read_bytes()
    run = json.loads(raw)
    match = []
    for candidate in (path.parent / "runs.json", ROOT / "holdout-runs-v1.json", ROOT / "holdout-v2/runs.json"):
        if candidate.is_file() and path.is_relative_to(candidate.parent):
            index = json.loads(candidate.read_bytes())
            match = [r for r in index if (candidate.parent / r.get("evidenceFile","")).resolve() == path]
            if match:
                break
    keys = ("board", "mode", "trial", "status", "wallSeconds", "maskedSha256")
    if (len(match) != 1 or match[0].get("evidenceSha256") != digest(raw) or
            any(k not in run or run[k] != match[0].get(k) for k in keys) or
            run["board"] != board["id"] or run["maskedSha256"] != preflight["maskedSha256"]):
        raise ValueError("Trial does not match the hashed slot and masked board")
    reference = preflight["targetCopperDiff"]
    if reference["removed"] != 1 or reference["added"] != 0 or len(reference["removedGeometryMil"]) != 1:
        raise ValueError("Native mask reference is ambiguous")
    checks = []
    lines = run.get("actualCopper")
    if isinstance(lines, list):
        agrees = (all(isinstance(l, dict) and l.get("netName") == board["targetNet"]
                      and all(type(l.get(k)) in (int, float) and math.isfinite(l[k])
                              for k in ("layerId","width","startX","startY","endX","endY")) for l in lines)
                  and matches_reference(lines, reference["removedGeometryMil"][0]))
        checks.append(item("maskRestored", "verified" if agrees else "mismatch",
                           "冻结口径要求单段，按网、层、宽和端点与独立遮盖差比较，容差 0.001 mil",
                           {"reference": reference["removedGeometryMil"], "actual": lines}))
    else:
        checks.append(item("maskRestored", "unverified", "该次没有重开副本的新增铜几何", {}))
    for field, detail, samples in (
        ("noNewDrc", "需完整、同一快照内分页的前后 DRC 多重集", ("beforeDrc", "afterDrc", "introducedViolations")),
        ("protectedRecords", "需源板及重开副本的全原生对象与锁定状态", ("changedOtherTypes", "removedTypes")),
        ("reopenedConnected", "需重开副本上目标网的完整飞线与实际铜端点连通", ("beforeRatlines", "reopenedRats", "actualRatline")),
    ):
        known = {k: run[k] for k in samples if k in run}
        contradicted = ((field == "noNewDrc" and bool(known.get("introducedViolations"))) or
                        (field == "protectedRecords" and any(known.get(k) for k in samples)) or
                        (field == "reopenedConnected" and known.get("reopenedRats", 0) > 0))
        checks.append(item(field, "mismatch" if contradicted or run.get(field) is False else "unverified", detail, known))
    limits = MANIFEST["budget"]
    valid_seconds = type(run["wallSeconds"]) in (int, float) and math.isfinite(run["wallSeconds"]) and 0 <= run["wallSeconds"] <= limits["maxWallSecondsPerRun"]
    explicit = all(k in run and k in match[0] for k in ("candidates","replans"))
    bounded = (explicit and all(type(run[k]) is int and run[k] == match[0][k] for k in ("candidates","replans"))
               and 1 <= run["candidates"] <= limits["maxCandidates"] and 0 <= run["replans"] <= limits["maxReplans"])
    checks.append(item("budget", "mismatch" if not valid_seconds or explicit and not bounded else "verified" if bounded else "unverified",
                       "比对明确记录的耗时、候选和重规划；历史索引的缺省值不能补成已观测动作",
                       {k:run.get(k) for k in ("wallSeconds","candidates","replans")}))
    return {"sealedStatus": run["status"], "slot": {k: run[k] for k in keys}, "receiptSha256": digest(raw),
            "historicalNativeFidelityFlag": run.get("nativeFidelity"), "checks": checks}


def audit(board, cache, trial=None):
    original = get_board(board, cache, False)
    inspector = inspect_eagle if board["path"].endswith(".brd") else inspect_kicad
    _, _, mask_text = inspector(original, board["targetNet"])
    masked = mask_text.encode()
    public = json.loads((ROOT / "holdout-native-import.json").read_bytes())
    preflight = next(b for b in public["boards"] if b["id"] == board["id"])
    if preflight["maskedSha256"] != digest(masked) or preflight["sourceSha256"] != digest(original):
        raise ValueError("The independent source/mask hashes do not bind to this preflight")
    partial = legacy_checks(board, original, masked, preflight)
    from outline_fidelity import audit_outline
    partial.append(audit_outline(board, original, masked))
    if board["id"] == "qwiic-twist":
        from fidelity_qwiic import qwiic_checks
        partial.extend(qwiic_checks(masked, preflight))
    # Older receipts contain selective counts and comparisons. No complete raw
    # pre-run native snapshot is stored here. Never use an empty artifact in its place.
    remaining = [item(k, "unverified", v, {"reason":"complete-semantic-captures-unavailable"}) for k,v in DOMAINS.items()]
    extra = {}
    if board["id"] == "tinyfpga-bx":
        from fidelity_tinyfpga import electrical_evidence
        extra["tinyfpgaElectrical"] = electrical_evidence(cache, original)
    return {"board": board["id"], "sourceSha256": digest(original), "maskedSha256": digest(masked),
            "nativeFidelity": all(r["status"] == "verified" for r in remaining),
            "scope": "retrospective evidence audit; no score or matrix mutation",
            "importObservations": partial, "fullImportGates": remaining,
            **extra, **({"trial": inspect_trial(trial, preflight, board)} if trial else {})}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--board", required=True, choices=[b["id"] for b in MANIFEST["boards"]])
    parser.add_argument("--cache-dir", type=Path, default=Path(os.environ.get("LOCALAPPDATA") or Path.home()/".cache")/"ChatElectra"/"holdout-v1")
    parser.add_argument("--trial", type=Path, help="Optional receipt, bound to a batch or frozen series index")
    args = parser.parse_args()
    selected = next(b for b in MANIFEST["boards"] if b["id"] == args.board)
    print(json.dumps(audit(selected, args.cache_dir, args.trial), ensure_ascii=False, indent=2))
