"""Electrical observations for the cross-board audit, bound to the frozen TinyFPGA inputs."""

import json

from holdout import ROOT, digest
from tinyfpga_electrical import HASHES, REV, read_paired_receipt, review, review_native_pads
from tinyfpga_drc_pad_locations import review as review_markers
from tinyfpga_owner_review import NATIVE_SHA, previous_coverage, review as review_owners


ARCHIVE = ROOT / "rule-regression" / "tinyfpga-electrical"
PINNED = {
    "upstream-v1.json": "7ab58700514a3dbf47fcef44238e77a336716ae40a618df53b77a59d820ee85f",
    "native-pads-v1.json": "b866f8e7c181cae96803d220500623e626d2e1a2f000a5e1ffe94fda5b1c7977",
    "drc-pad-locations-v1.json": "d5db713baac7b6cd3f5770fa1b2721348ff6ee6d064beffba3498b1799f89dfd",
    "native-geometry.json": NATIVE_SHA,
    "owner-summary.json": "77c9091f79d493cefce8ed634b4ef20c7ae7c9ff616bfc59bb1ea31dd803a9e9",
}
PCB = "TinyFPGA-BX.kicad_pcb"


def archive(name):
    path = ARCHIVE / name
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if digest(raw) != PINNED[name]:
        raise ValueError(f"Electrical evidence differs from the pinned report: {name}")
    return json.loads(raw), {"file": path.relative_to(ROOT.parent).as_posix(), "sha256LF": PINNED[name]}


def cache_replay(directory, original, upstream, native):
    files = {PCB: original}
    missing, invalid = [], []
    for name, expected in HASHES.items():
        path = directory / name
        if name == PCB and not path.exists():
            continue  # The regular holdout cache has already supplied the exact PCB.
        if not path.is_file():
            missing.append(name)
            continue
        try:
            data = path.read_bytes()
        except OSError:
            invalid.append(name)
            continue
        if digest(data) != expected:
            invalid.append(name)
        else:
            files[name] = data
    if invalid or missing:
        return {
            "status": "invalid-cache" if invalid else "not-cached",
            "invalid": invalid,
            "missing": missing,
            "fetchCommand": [
                "python",
                "evaluation/tinyfpga_electrical.py",
                "--fetch",
                "--cache",
                str(directory),
            ],
        }
    matches = {"upstream": review(files) == upstream, "nativePads": review_native_pads(files) == native}
    return {
        "status": "replayed" if all(matches.values()) else "replay-mismatch",
        "matchesArchivedReports": matches,
    }


def electrical_evidence(cache, original):
    upstream, source_report = archive("upstream-v1.json")
    native, native_report = archive("native-pads-v1.json")
    if (
        upstream["revision"] != REV
        or native["sourceRevision"] != REV
        or upstream["sources"][PCB]["sha256"] != digest(original)
        or native["sourcePcbSha256"] != digest(original)
    ):
        raise ValueError("Electrical reports do not describe the selected board and revision")
    directory = cache / "tinyfpga-electrical" / REV
    graph = upstream["schematicConnectivity"]
    differences = [
        {
            "reference": p["ref"],
            "schematic": sorted({s["footprint"] for s in p["schematicUnits"]}),
            "export": p["export"]["footprint"],
            "pcb": p["pcb"]["footprint"],
        }
        for p in upstream["parts"]
        if "footprint" in p["issues"]
    ]
    source = native["stages"]["source"]
    pins = native["inventories"][source["inventorySha256"]]
    markers, marker_report = archive("drc-pad-locations-v1.json")
    historical = read_paired_receipt()
    if review_markers(original, historical, native) != markers:
        raise ValueError("DRC marker correspondence differs from the frozen report")
    capture, geometry_file = archive("native-geometry.json")
    archived_owners, owner_file = archive("owner-summary.json")
    owners = review_owners(original, capture, historical)
    owner_summary = {k: v for k, v in owners.items() if k not in {"geometricOwnerCandidates", "rows"}}
    owner_summary["previousCoverage"] = previous_coverage(owners)
    if owner_summary != archived_owners:
        raise ValueError("Placement ownership differs from the frozen summary")
    return {
        "revision": REV,
        "sources": upstream["sources"],
        "cacheReplay": cache_replay(directory, original, upstream, native),
        "upstream": {
            "scope": "KiCad 原理图几何、网表与 PCB 焊盘声明的归网",
            "report": source_report,
            "counts": upstream["counts"],
            "schematicGroups": graph["groupCount"],
            "unlabeledMembershipMatches": graph["unlabeledMembershipMatches"],
            "footprintDifferences": differences,
            "excludedXml": upstream["excludedXml"],
        },
        "native": {
            "scope": "宿主 PAD_NET 负载网名及可唯一对应到上游位号的物理焊盘",
            "report": native_report,
            "physicalPadRows": pins["physicalPadRows"],
            "decodedPadNets": pins["nativePadNetsDecoded"],
            "uniquelyBoundOwners": pins["uniquelyBoundOwners"],
            "comparablePhysicalPads": pins["comparablePhysicalPads"],
            "sourceStage": source,
            "counts": pins["counts"],
            "sameInventoryAcrossFourReads": len({row["inventorySha256"] for row in native["stages"].values()})
            == 1,
            "originalSchematicImported": native["originalSchematicImported"],
            "drcMarkerCorrespondence": {
                "report": marker_report,
                "scope": markers["scope"],
                "counts": markers["counts"],
                "references": {k: v["reference"] for k, v in markers["witnesses"].items()},
                "allFourMarkerInventoriesEqual": markers["allFourMarkerInventoriesEqual"],
            },
            "placementOwnership": {
                **owner_summary,
                "status": "replayed",
                "scope": "按源 PCB 和独立宿主回读核对器件放置、焊盘几何和位号，并比对四个归档阶段的元件、位号与焊盘归网记录。",
                "capture": geometry_file,
                "report": owner_file,
            },
        },
        "scopeLimit": "实际布铜连通、原理图在宿主中的逐脚导入结果和完整导入保真仍需独立核对。",
    }
