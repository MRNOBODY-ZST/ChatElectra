"""Compare frozen TinyFPGA-BX KiCad sources and the available LCEDA Pro import observations."""

import argparse
from base64 import b64decode
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from holdout import MANIFEST, ROOT, digest, put_checked
from kicad_outline_fidelity import board_tree, sexpr_tree
from tinyfpga_legacy_schematic import read_connections


BOARD = next(board for board in MANIFEST["boards"] if board["id"] == "tinyfpga-bx")
REV = BOARD["revision"]
PAIRED_RECEIPT = ROOT / "rule-regression" / "tinyfpga-paired-workbench" / "trial-3.json"
PAIRED_SHA256_LF = "282f14ee2d1eb3c0b44f35ec95d9c1e91a20e828fc3abc3125794043b3381e7c"
REPO = BOARD["repository"]
HASHES = {
    "TinyFPGA-BX.kicad_pcb": BOARD["sourceSha256"],
    "TinyFPGA-BX.sch": "274b86a8f7ab0ebb189f8152376e3aacfad540a6abd654af13aa2344ff2d4a16",
    "TinyFPGA-BX.net": "053f78bac5b2e51f46cb24b50fde6095c723b064a5a11f793e50775965fb7c45",
    "TinyFPGA-BX-cache.lib": "e18aad87f8ec9fa743a736e4acd1eba0d15075b86d8489d77af7e424a5b7abab",
    "TinyFPGA-BX.xml": "3e6ef26ddf5db0f786f0061c421570729926db566a2596ef92e5878b243f6665",
}
IMPORT_SHA256 = "5150bdd245d8db6ace81568db536b192e326e4215fc1171d6742d89196a25477"


def source_files(cache, fetch):
    cache.mkdir(parents=True, exist_ok=True)
    result = {}
    for name, expected in HASHES.items():
        path = cache / name
        if fetch and not path.exists():
            url = f"https://api.github.com/repos/{REPO}/contents/board/{name}?ref={REV}"
            with urlopen(
                Request(url, headers={"User-Agent": "ChatElectra-electrical-review"}), timeout=45
            ) as response:
                item = json.loads(response.read(1024 * 1024 + 1))
            if item["encoding"] != "base64" or item["path"] != "board/" + name:
                raise ValueError(f"Invalid upstream blob for {name}")
            data = b64decode("".join(item["content"].split()), validate=True)
            put_checked(path, data, expected)
        data = path.read_bytes()
        if digest(data) != expected:
            raise ValueError("Frozen source hash mismatch for " + name)
        result[name] = data
    return result


def children(row, key):
    return [x for x in row[1:] if isinstance(x, list) and x[:1] == [key]]


def one(row, key):
    (entry,) = children(row, key)
    return entry


def field(row, key):
    _, value = one(row, key)
    return value


def unique(table, key, value):
    if key in table:
        raise ValueError(f"Duplicate record {key}")
    table[key] = value


def read_board(raw):
    pcb = board_tree(raw)
    if field(pcb, "version") != "4":
        raise ValueError("Expected legacy KiCad PCB version 4")
    names, parts, numbered, unnumbered = {}, {}, defaultdict(list), []
    for _, code, name in children(pcb, "net"):
        unique(names, code, name)
    for module in children(pcb, "module"):
        fields = {row[1]: row[2] for row in children(module, "fp_text") if row[1] in ("reference", "value")}
        ref = fields["reference"]
        paths = children(module, "path")
        pads = children(module, "pad")
        unique(
            parts,
            ref,
            {
                "value": fields["value"],
                "footprint": module[1],
                "paths": [row[1] for row in paths],
                "attributes": [x for row in children(module, "attr") for x in row[1:]],
                "physicalPads": len(pads),
                "padNumbers": [row[1] for row in pads if row[1]],
            },
        )
        for ordinal, pad in enumerate(pads, 1):
            assigned = children(pad, "net")
            if assigned:
                ((_, code, name),) = assigned
                if names[code] != name:
                    raise ValueError(f"Pad name/code disagree on {ref}.{pad[1]}")
            else:
                name = None
            item = {
                "ordinal": ordinal,
                "net": name,
                "type": pad[2],
                "at": one(pad, "at")[1:],
                "layers": one(pad, "layers")[1:],
            }
            if pad[1]:
                numbered[ref, pad[1]].append(item)
            else:
                unnumbered.append({"ref": ref, **item})
    return parts, numbered, unnumbered


def read_export(raw):
    data = sexpr_tree(raw, "export")
    if field(data, "version") != "D":
        raise ValueError("Expected KiCad version D netlist")
    parts, by_pin, names = {}, {}, set()
    for row in children(one(data, "components"), "comp"):
        unique(parts, field(row, "ref"), {k: field(row, k) for k in ("tstamp", "value", "footprint")})
    for net in children(one(data, "nets"), "net"):
        name = field(net, "name")
        if not name or name in names:
            raise ValueError("Repeated or missing exported net name")
        names.add(name)
        for node in children(net, "node"):
            ref, pin = field(node, "ref"), field(node, "pin")
            if ref not in parts or not pin:
                raise ValueError(f"Invalid exported endpoint {ref}.{pin}")
            unique(by_pin, (ref, pin), name)
    design = one(data, "design")
    return (
        parts,
        by_pin,
        {
            "sheet": field(one(one(design, "sheet"), "title_block"), "source"),
            "date": field(design, "date"),
            "tool": field(design, "tool"),
            "nets": len(names),
        },
    )


def schematic_parts(text):
    result = defaultdict(list)
    for block in re.findall(r"^\$Comp\n(.*?)^\$EndComp$", text, re.MULTILINE | re.DOTALL):
        symbol, ref = re.search(r"^L (\S+) (\S+)$", block, re.MULTILINE).groups()
        if ref.startswith("#"):
            continue
        unit, stamp = re.search(r"^U (\d+) \d+ (\w+)$", block, re.MULTILINE).groups()
        fields = {int(i): val for i, val in re.findall(r'^F (\d+) "([^"\n]*)"', block, re.MULTILINE)}
        if fields[0] != ref or any(entry["unit"] == int(unit) for entry in result[ref]):
            raise ValueError(f"Ambiguous schematic identity for {ref}")
        result[ref].append(
            {"unit": int(unit), "stamp": stamp, "symbol": symbol, "value": fields[1], "footprint": fields[2]}
        )
    return result


def older_xml(raw, target):
    root = ElementTree.fromstring(raw)
    return {
        "sheet": root.findtext("./design/sheet/title_block/source"),
        "tool": root.findtext("./design/tool"),
        "date": root.findtext("./design/date"),
        "components": len(root.findall("./components/comp")),
        "nets": len(root.findall("./nets/net")),
        "nodes": len(root.findall("./nets/net/node")),
        "targetPresent": any(x.get("name") == target for x in root.findall("./nets/net")),
        "usedForBxComparison": False,
    }


def compare_pins(numbered, exported):
    rows = []
    for ref, pin in sorted(numbered.keys() | exported.keys()):
        pads, net = numbered.get((ref, pin), []), exported.get((ref, pin))
        if not pads:
            status = "missing-board-pad"
        elif net is None:
            status = "missing-export-node"
        elif all(p["net"] == net for p in pads):
            status = "match"
        else:
            status = "net-mismatch"
        rows.append({"ref": ref, "pin": pin, "exportNet": net, "status": status, "pcbPads": pads})
    return rows


def compare_parts(pcb, exported, schematic):
    rows = []
    for ref in sorted(pcb.keys() | exported.keys() | schematic.keys()):
        part, comp, symbols = pcb.get(ref), exported.get(ref), schematic.get(ref, [])
        issues = []
        if not comp or not symbols or not part:
            issues.append("incomplete-source-set")
        else:
            if {"/" + comp["tstamp"]} != set(part["paths"]) or comp["tstamp"] not in {
                s["stamp"] for s in symbols
            }:
                issues.append("schematic-path")
            for name in ("value", "footprint"):
                if comp[name] != part[name] or any(s[name] != comp[name] for s in symbols):
                    issues.append(name)
        rows.append({"ref": ref, "pcb": part, "export": comp, "schematicUnits": symbols, "issues": issues})
    return rows


def compare_graph(graph, exported):
    by_net = defaultdict(set)
    for pin, net in exported.items():
        by_net[net].add(pin)
    by_members = {frozenset(pins): net for net, pins in by_net.items()}
    matched, seen = [], set()
    for group in graph["groups"]:
        pins = frozenset(map(tuple, group["pins"]))
        name = by_members.get(pins)
        labels = group["labels"]
        if name is None or not pins or len(pins) != len(group["pins"]) or pins & seen:
            status = "membership-mismatch"
        elif labels and labels != [name]:
            status = "net-label-mismatch"
        else:
            status = "exact-membership"
            matched.append(name)
        group.update(exportNet=name, comparison=status)
        seen.update(pins)
    return {
        **graph,
        "matchCount": len(matched),
        "unmatchedExportNets": sorted(by_net.keys() - set(matched)),
        "unlabeledMembershipMatches": sum(
            not g["labels"] and g["comparison"] == "exact-membership" for g in graph["groups"]
        ),
    }


def host_observations(pcb, exported):
    raw = (ROOT / "holdout-native-import.json").read_bytes().replace(b"\r\n", b"\n")
    if digest(raw) != IMPORT_SHA256:
        raise ValueError("Frozen LCEDA Pro import evidence changed")
    board = next(b for b in json.loads(raw)["boards"] if b["id"] == BOARD["id"])
    if board["sourceSha256"] != BOARD["sourceSha256"]:
        raise ValueError("Import evidence belongs to another KiCad board")
    stages = {}
    for stage in ("original", "masked"):
        obs = board[stage]
        target = board["targetNet"]
        captured = sorted(obs["targetPads"])
        expected = sorted([r, p] for (r, p), n in exported.items() if n == target)
        count = sum(bool(physical["net"]) for pads in pcb.values() for physical in pads)
        stages[stage] = {
            "boardId": obs["boardId"],
            "recordedPinMultisetEqual": obs["checks"]["netPadMembership"],
            "recordedReferencesEqual": obs["checks"]["designators"],
            "recordedNamedPadCounts": [obs["sourceCounts"]["namedPads"], obs["nativeCounts"]["namedPads"]],
            "physicalCountReproduced": count == obs["sourceCounts"]["namedPads"],
            "targetNet": target,
            "recordedHostEndpoints": captured,
            "targetMatchesExport": captured == expected,
            "namedNetSetEqual": obs["checks"]["netNames"],
            "recordedNetDifferenceSamples": obs["netDifferences"],
        }
    return {
        "receipt": "evaluation/holdout-native-import.json",
        "sha256LF": IMPORT_SHA256,
        "allHostPinRowsArchived": False,
        "originalSchematicImported": False,
        "stages": stages,
    }


def review(files):
    board, pads, unnumbered = read_board(files["TinyFPGA-BX.kicad_pcb"])
    exported, by_pin, metadata = read_export(files["TinyFPGA-BX.net"])
    text = files["TinyFPGA-BX.sch"].decode("utf8").replace("\r\n", "\n")
    graph = compare_graph(read_connections(text, files["TinyFPGA-BX-cache.lib"].decode("utf8")), by_pin)
    parts = compare_parts(board, exported, schematic_parts(text))
    endpoints = compare_pins(pads, by_pin)
    counts = {
        "pcbFootprints": len(board),
        "exportComponents": len(exported),
        "boardNumberedPads": sum(map(len, pads.values())),
        "boardUnnumberedPads": len(unnumbered),
        "uniqueBoardEndpoints": len(pads),
        "exportNodes": len(by_pin),
        "matchedEndpointIdentities": sum(row["status"] == "match" for row in endpoints),
        "componentIssueCounts": dict(Counter(issue for row in parts for issue in row["issues"])),
        "schematicToExportGroups": graph["matchCount"],
    }
    return {
        "revision": REV,
        "repository": REPO,
        "sources": {
            name: {"sha256": h, "url": f"https://github.com/{REPO}/blob/{REV}/board/{name}"}
            for name, h in HASHES.items()
        },
        "netlistMetadata": metadata,
        "excludedXml": older_xml(files["TinyFPGA-BX.xml"], BOARD["targetNet"]),
        "counts": counts,
        "parts": parts,
        "schematicConnectivity": graph,
        "endpointRows": endpoints,
        "unnumberedPads": unnumbered,
        "host": host_observations(pads, by_pin),
    }


def read_paired_receipt():
    raw = PAIRED_RECEIPT.read_bytes().replace(b"\r\n", b"\n")
    if digest(raw) != PAIRED_SHA256_LF:
        raise ValueError("Unrecognized native paired-copy receipt")
    host = json.loads(raw)
    if host["sourceSha256"] != BOARD["sourceSha256"] or host["originalSchematicImported"] is not False:
        raise ValueError("Unexpected host import identity")
    return host


def review_native_pads(files):
    from tinyfpga_native_pin_hashes import recover

    parts, _, _ = read_board(files["TinyFPGA-BX.kicad_pcb"])
    _, by_pin, _ = read_export(files["TinyFPGA-BX.net"])
    host = read_paired_receipt()
    stages, inventories = {}, {}
    for stage in ("original", "before", "source", "copy"):
        snapshot = host[stage]
        evidence = recover(snapshot, parts, by_pin)
        canonical = json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf8"
        )
        key = digest(canonical)
        inventories[key] = evidence
        stages[stage] = {
            "boardId": snapshot["boardId"],
            "project": snapshot["projectLinks"]["project"],
            "inventorySha256": key,
            "status": evidence["status"],
            "counts": evidence.get("counts", {}),
        }
    return {
        "sourceRevision": REV,
        "sourcePcbSha256": BOARD["sourceSha256"],
        "sourceNetlistSha256": HASHES["TinyFPGA-BX.net"],
        "receipt": PAIRED_RECEIPT.relative_to(ROOT.parent).as_posix(),
        "receiptSha256LF": PAIRED_SHA256_LF,
        "originalSchematicImported": host["originalSchematicImported"],
        "stages": stages,
        "inventories": inventories,
        "counts": {stage: row["counts"] for stage, row in stages.items()},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    base = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    parser.add_argument(
        "--cache", type=Path, default=base / "ChatElectra" / "holdout-v1" / "tinyfpga-electrical" / REV
    )
    parser.add_argument("--fetch", action="store_true", help="fetch missing frozen inputs from GitHub")
    parser.add_argument(
        "--native-pads",
        action="store_true",
        help="compare the archived host PAD_NET fingerprints across all four reads",
    )
    parser.add_argument("--out", type=Path, help="write the full report to a new JSON file")
    parser.add_argument("--verify", type=Path, help="compare the full reconstruction with an archived report")
    args = parser.parse_args()
    files = source_files(args.cache, args.fetch)
    result = review_native_pads(files) if args.native_pads else review(files)
    if args.verify and result != json.loads(args.verify.read_bytes()):
        raise ValueError("Reconstruction differs from saved report")
    if args.out:
        with args.out.open("x", encoding="utf8", newline="\n") as f:
            f.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result["counts"], ensure_ascii=False))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    main()
