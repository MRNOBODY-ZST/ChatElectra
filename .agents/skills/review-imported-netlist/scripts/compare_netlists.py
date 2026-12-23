"""Read two exported electrical netlists and compare exact ref/pin identities and net memberships."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "evaluation"))
from probe_tinyfpga_project_import import electrical_rows
from kicad_outline_fidelity import sexpr_tree
from tinyfpga_electrical import field, one


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def label(value):
    require(isinstance(value, str) and value.strip(), f"Missing or invalid identity: {value!r}")
    return value


def distinct_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key " + key)
        result[key] = value
    return result


def select(document, pointer):
    if pointer:
        require(pointer.startswith("/"), "Expected a JSON pointer starting with /")
        for token in pointer[1:].split("/"):
            require(not re.search(r"~(?![01])", token), "Invalid JSON pointer escape")
            key = token.replace("~1", "/").replace("~0", "~")
            if isinstance(document, list):
                require(re.fullmatch(r"0|[1-9][0-9]*", key), f"Invalid array index {key}")
                document = document[int(key)]
            else:
                document = document[key]
    return document


def validate(refs, rows):
    parts, pins = set(), {}
    for ref in refs:
        require(label(ref) not in parts, f"Duplicate designator {ref}")
        parts.add(ref)
    for row in rows:
        require(isinstance(row, (list, tuple)) and len(row) == 3, "Invalid ref/pin/net row")
        ref, number, net = row
        key = (label(ref), label(number))
        require(ref in parts, f"Pin belongs to unlisted component {ref}")
        require(key not in pins, f"Duplicate endpoint {ref}.{number}")
        require(net is None or isinstance(net, str) and (net == "" or net.strip()), f"Invalid net on {ref}.{number}")
        pins[key] = net or None
    return parts, pins


def observed(rows):
    require(rows["status"] == "observed", "Electrical observation unavailable: " + str(rows["status"]))
    refs, ids, pins = rows["refs"], rows["nativeIds"], rows["pins"]
    require(all(isinstance(v, list) for v in (refs, ids, pins)), "Incomplete host record inventory")
    require(re.fullmatch(r"[a-f0-9]{64}", rows["rawSha256"]), "Missing original host export digest")
    uids = set()
    for ref, uid, declared in ids:
        require(label(uid) == declared and uid not in uids, f"Invalid or duplicate Unique ID for {ref}")
        uids.add(uid)
    require(sorted(refs) == sorted(row[0] for row in ids), "Host reference/UID inventories disagree")
    return validate(refs, pins)


def load_json(doc):
    if isinstance(doc, list) and len(doc) == 1 and isinstance(doc[0], dict) and "components" in doc[0]:
        doc = doc[0]
    if isinstance(doc, dict) and "components" in doc and "status" not in doc:
        require(doc.get("version") == "2.0.0" and isinstance(doc["components"], dict), "Unsupported JLCEDA netlist version or components")
        # Reuse the official project-import probe's JLCEDA reader after checking
        # raw object keys during JSON decoding; only complete pin maps qualify.
        return "JLCEDA 2.0.0", observed(electrical_rows(json.dumps(doc)))
    if isinstance(doc, dict) and "status" in doc:
        if doc["status"] == "observed-empty-components":
            require(type(doc["components"]) is int and doc["components"] == 0 and type(doc["pins"]) is int and doc["pins"] == 0
                    and re.fullmatch(r"[a-f0-9]{64}", doc["returnedNetlistSha256"]), "Incomplete empty-page observation")
            return "ChatElectra empty schematic-page readback", validate([], [])
        return "ChatElectra schematic-page electrical readback", observed(doc)
    if isinstance(doc, dict) and "sch" in doc:
        parts = doc["sch"]
        require(isinstance(parts, list), "Incomplete schematic signature")
        refs, rows, uids = [], [], set()
        for comp in parts:
            ref, uid = comp["ref"], label(comp["uid"])
            require(uid not in uids and isinstance(comp["pins"], list), f"Invalid component signature {ref}")
            uids.add(uid)
            refs.append(ref)
            for pin in comp["pins"]:
                require(isinstance(pin, list) and len(pin) == 2, f"Invalid pin signature on {ref}")
                rows.append([ref, *pin])
        return "ChatElectra schematic-readback", validate(refs, rows)
    if isinstance(doc, dict) and "endpointRows" in doc and "netlistMetadata" in doc:
        # This report lists the union of KiCad PCB pads and exported nodes.
        # A PCB-only pad contributes no schematic netlist row.
        refs = [r["ref"] for r in doc["parts"] if r["export"] is not None]
        rows = [(r["ref"], r["pin"], r["exportNet"]) for r in doc["endpointRows"] if r["exportNet"] is not None]
        parts, pins = validate(refs, rows)
        require(len(parts) == doc["counts"]["exportComponents"] and len(pins) == doc["counts"]["exportNodes"]
                and len(set(pins.values())) == doc["netlistMetadata"]["nets"], "KiCad evidence coverage differs from export")
        return "ChatElectra KiCad export readback", (parts, pins)
    raise ValueError("Unsupported input. Expected KiCad D or XML E export, JLCEDA 2.0.0 or a supported electrical readback")


def kicad(raw):
    export = sexpr_tree(raw, "export")
    require(field(export, "version") == "D", "Expected KiCad export version D")
    refs, rows, names, codes = [], [], set(), set()
    for comp in one(export, "components")[1:]:
        require(isinstance(comp, list) and comp[:1] == ["comp"], "Unrecognized KiCad component row")
        refs.append(field(comp, "ref"))
    for group in one(export, "nets")[1:]:
        require(isinstance(group, list) and group[:1] == ["net"], "Unrecognized KiCad net row")
        name, code = label(field(group, "name")), label(field(group, "code"))
        require(name not in names and code not in codes, f"Duplicate KiCad net name/code {name}/{code}")
        names.add(name)
        codes.add(code)
        nodes = 0
        for item in group[1:]:
            require(isinstance(item, list) and item and item[0] in ("name", "code", "node"),
                    f"Unrecognized KiCad membership on {name}")
            if item[0] == "node":
                rows.append((field(item, "ref"), field(item, "pin"), name))
                nodes += 1
        require(nodes, f"KiCad net {name} contains no nodes")
    parts, pins = validate(refs, rows)
    require(not any("\\" in item for item in parts | names | {pin for _, pin in pins}),
            "Escaped KiCad identities are outside this reader's scope")
    return parts, pins


def xml_section(parent, tag):
    sections = parent.findall(tag)
    require(len(sections) == 1, f"Expected one {tag} in {parent.tag}")
    return sections[0]


def xml_rows(parent, tag):
    require(len(parent) and all(item.tag == tag for item in parent),
            f"Expected nonempty {tag} rows in {parent.tag}")
    return parent


def kicad_xml(text):
    # Accept the UTF-8 export with an explicit per-unit pin inventory.
    # Do not load DTDs, expand user-defined entities or infer NC from net names.
    require("<!DOCTYPE" not in text and "<!ENTITY" not in text, "Unsupported XML declaration")
    try:
        export = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid XML: {exc}") from exc
    require(export.tag == "export" and export.get("version") == "E", "Expected KiCad XML export E")
    require(all(child.tag in ("design", "components", "libparts", "libraries", "nets") for child in export),
            "Unsupported KiCad XML section")
    refs, declared = [], set()
    for comp in xml_rows(xml_section(export, "components"), "comp"):
        ref = label(comp.get("ref"))
        refs.append(ref)
        units = set()
        for unit in xml_rows(xml_section(comp, "units"), "unit"):
            unit_name = label(unit.get("name"))
            require(unit_name not in units, f"Duplicate unit on {ref}")
            units.add(unit_name)
            for pin in xml_rows(xml_section(unit, "pins"), "pin"):
                number = label(pin.get("num"))
                require(not len(pin) and (ref, number) not in declared,
                        f"Unsupported or duplicate logical pin {ref}.{number}")
                declared.add((ref, number))
    rows, names, codes, nc = [], set(), set(), []
    for group in xml_rows(xml_section(export, "nets"), "net"):
        name, code = label(group.get("name")), label(group.get("code"))
        require(name not in names and code not in codes, f"Duplicate KiCad net name/code {name}/{code}")
        names.add(name)
        codes.add(code)
        for node in xml_rows(group, "node"):
            ref, number = label(node.get("ref")), label(node.get("pin"))
            kind = label(node.get("pintype")).split("+")
            require(not len(node) and kind[0] == kind[0].strip() and kind[0] and kind[1:] in ([], ["no_connect"]),
                    f"Unsupported KiCad node on {ref}.{number}")
            if kind[1:]:
                require(len(group) == 1, f"Marked NC has other members on {name}")
                nc.append([ref, number])
            rows.append((ref, number, name))
    parts, pins = validate(refs, rows)
    require(declared == pins.keys() and len(rows) == len(export.findall(".//node")),
            "KiCad unit pin inventory differs from net nodes")
    return parts, pins, sorted(nc)


def eagle_schematic(text):
    """Flat EAGLE XML. Resolve gate/pin to physical pad before comparing with JLCEDA."""
    # Strip only the standard declaration. Never resolve an external DTD.
    text = text.replace('<!DOCTYPE eagle SYSTEM "eagle.dtd">', "", 1)
    require("<!DOCTYPE" not in text and "<!ENTITY" not in text, "Unsupported XML declaration")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid EAGLE XML: {exc}") from exc
    version = label(root.get("version"))
    require(root.tag == "eagle" and re.fullmatch(r"[6-9]\.\d+\.\d+", version), "Expected EAGLE 6–9 XML")
    sch = xml_section(xml_section(root, "drawing"), "schematic")
    require(not any(sch.findall(".//" + tag) for tag in
                    ("module", "moduleinst", "portref", "variant", "variantdef", "bus")),
            "EAGLE hierarchy, variants and buses require separate review")

    def named(parent, path, name):
        hits = [item for item in parent.findall(path) if item.get("name") == name]
        require(len(hits) == 1, f"Expected one {path} named {name!r}")
        return hits[0]

    libraries = xml_section(sch, "libraries")
    gates, physical, supply, graphics, seen = set(), {}, {}, {}, set()
    for part in xml_rows(xml_section(sch, "parts"), "part"):
        ref = label(part.get("name"))
        require(ref not in seen, f"Duplicate EAGLE part {ref}")
        seen.add(ref)
        lib = named(libraries, "library", label(part.get("library")))
        ds = named(lib, "devicesets/deviceset", label(part.get("deviceset")))
        dev = named(ds, "devices/device", part.attrib["device"])
        declared = {}
        for gate in xml_rows(xml_section(ds, "gates"), "gate"):
            unit = label(gate.get("name"))
            require((ref, unit) not in gates, f"Duplicate gate {ref}.{unit}")
            gates.add((ref, unit))
            symbol = named(lib, "symbols/symbol", label(gate.get("symbol")))
            for pin in symbol.findall("pin"):
                key = ref, unit, label(pin.get("name"))
                require(key not in declared, f"Duplicate symbol pin {key}")
                declared[key] = pin.get("direction")
        pads = []
        if "package" in dev.attrib:
            package = named(lib, "packages/package", label(dev.get("package")))
            pads = [label(item.get("name")) for item in package if item.tag in ("smd", "pad")]
        links = dev.findall("connects/connect")
        if not declared and not links:
            # Pinless drawings may own copper (e.g. fiducials). Never invent a net for it.
            graphics[ref] = pads
            continue
        if not pads and not links and len(declared) == 1 and "sup" in declared.values():
            supply.update(declared)
            continue
        used = set()
        for link in links:
            key = ref, label(link.get("gate")), label(link.get("pin"))
            pad = label(link.get("pad"))
            require(key in declared and key not in physical and len(pad.split()) == 1
                    and pad not in used, f"Ambiguous EAGLE pin mapping {key} to {pad}")
            physical[key] = pad
            used.add(pad)
        require(used and sorted(used) == sorted(pads) and declared.keys() <= physical.keys(),
                f"Gate, connect and package inventories disagree on {ref}")

    instances, connected, rows, symbols = set(), set(), [], {}
    for sheet in xml_rows(xml_section(sch, "sheets"), "sheet"):
        local = set()
        for inst in xml_rows(xml_section(sheet, "instances"), "instance"):
            key = inst.get("part"), inst.get("gate")
            require(key in gates and key not in instances, f"Unknown or duplicate EAGLE instance {key}")
            local.add(key)
            instances.add(key)
        names = set()
        for net in xml_rows(xml_section(sheet, "nets"), "net"):
            name = label(net.get("name"))
            members = net.findall("segment/pinref")
            require(members and name not in names, f"Empty or repeated EAGLE net {name}")
            names.add(name)
            for pin in members:
                key = pin.get("part"), pin.get("gate"), pin.get("pin")
                require(key[:2] in local and key not in connected, f"Invalid EAGLE pin reference {key}")
                connected.add(key)
                if key in supply:
                    symbols[key[0]] = name
                else:
                    require(key in physical, f"Unmapped EAGLE pin {key}")
                    rows.append((key[0], physical[key], name))
    require(connected == physical.keys() | supply.keys() and len(connected) == len(sch.findall(".//pinref")),
            "Incomplete EAGLE pin coverage; unassigned or implicit pins require review")
    parts, pins = validate({ref for ref, _, _ in physical}, rows)
    return parts, pins, {"eagleVersion": version, "supplySymbols": symbols, "pinlessGraphicsPads": graphics}


def read(path, pointer):
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig")
    origin = {}
    if text.lstrip().startswith("(export"):
        require(not pointer, "JSON pointer supplied for a KiCad netlist")
        parts, pins = kicad(raw)
        fmt = "KiCad legacy export D"
    elif text.lstrip().startswith("<"):
        require(not pointer, "JSON pointer supplied for XML")
        if re.search(r"<eagle(?:\s|>)", text):
            parts, pins, origin = eagle_schematic(text)
            fmt = "EAGLE XML schematic"
        else:
            parts, pins, origin["explicitNoConnect"] = kicad_xml(text)
            fmt = "KiCad XML export E"
    else:
        document = json.loads(text, object_pairs_hook=distinct_keys)
        item = select(document, pointer)
        fmt, (parts, pins) = load_json(item)
        if isinstance(item, dict):
            origin = {k: item[k] for k in ("projectId", "rawSha256", "returnedNetlistSha256", "revision") if k in item}
        if pointer.endswith("/electrical"):
            page = select(document, pointer.rsplit("/", 1)[0])
            origin.update({k: page[k] for k in ("project", "schematic", "page", "documentUuid", "drawingRecords",
                                                "drawingKinds", "drawingSha256") if k in page})
            if isinstance(document, dict) and type(document.get("originalSchematicImported")) is bool:
                origin["originalSchematicImported"] = document["originalSchematicImported"]
    about = {"file": path.name, "sha256": sha256(raw).hexdigest(), "pointer": pointer, "format": fmt,
             "components": len(parts), "endpoints": len(pins), "assigned": sum(v is not None for v in pins.values()), **origin}
    return about, parts, pins


def groups(pins):
    result = defaultdict(set)
    for key, net in pins.items():
        if net is not None:
            result[net].add(key)
    return result


def compare(source, host):
    src_info, src_parts, src = source
    dst_info, dst_parts, dst = host
    nc_comparable = "explicitNoConnect" in src_info and "explicitNoConnect" in dst_info
    nc_changed = nc_comparable and src_info["explicitNoConnect"] != dst_info["explicitNoConnect"]
    left, right = groups(src), groups(dst)
    by_group = {frozenset(keys): net for net, keys in right.items()}
    aliases, missing_groups, matched_right = [], [], set()
    exact_names = set()
    for name, members in sorted(left.items()):
        new = by_group.get(frozenset(members))
        if new is None:
            missing_groups.append({"net": name, "members": sorted(members),
                                   "observedNets": sorted({dst[k] for k in members if dst.get(k) is not None})})
        else:
            matched_right.add(new)
            if new == name:
                exact_names.add(name)
            else:
                aliases.append({"sourceNet": name, "hostNet": new, "members": sorted(members)})
    extra_groups = [{"net": n, "members": sorted(right[n])} for n in sorted(right.keys() - matched_right)]
    renamed = {row["sourceNet"]: row["hostNet"] for row in aliases}
    endpoints = []
    for key in sorted(src.keys() | dst.keys()):
        a, b = src.get(key), dst.get(key)
        if key not in src:
            state = "host-only"
        elif key not in dst:
            state = "missing-in-host"
        elif a == b:
            if a is None:
                state = "both-unassigned"
            else:
                state = "same-name" if a in exact_names else "same-name-group-changed"
        elif a is None:
            state = "source-unassigned"
        elif b is None:
            state = "host-unassigned"
        elif renamed.get(a) == b:
            state = "same-members-renamed"
        else:
            state = "different-net"
        endpoints.append({"ref": key[0], "pin": key[1], "sourceNet": a, "hostNet": b, "state": state})
    if not left:
        status = "no-assigned-reference"
    elif not dst_parts:
        status = "empty-host-netlist"
    elif not dst:
        status = "host-components-without-pins"
    elif src_parts != dst_parts or src.keys() != dst.keys() or missing_groups or extra_groups or nc_changed:
        status = "different"
    elif aliases:
        status = "equivalent-groups-with-renamed-nets"
    else:
        status = "match"
    return {"status": status, "source": src_info, "host": dst_info,
            "explicitNoConnectMatch": not nc_changed if nc_comparable else None,
            "missingComponents": sorted(src_parts - dst_parts), "extraComponents": sorted(dst_parts - src_parts),
            "sourceNamedGroups": len(left), "hostNamedGroups": len(right), "sameNameAndMembers": len(exact_names),
            "renamedWithIdenticalMembers": aliases, "unmatchedSourceGroups": missing_groups,
            "unmatchedHostGroups": extra_groups, "endpoints": endpoints}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("host", type=Path)
    parser.add_argument("--source-at", default="", help="RFC 6901 pointer into source JSON")
    parser.add_argument("--host-at", default="", help="RFC 6901 pointer into host JSON")
    args = parser.parse_args()
    inputs = []
    for side, path, pointer in (("source", args.source, args.source_at), ("host", args.host, args.host_at)):
        try:
            inputs.append(read(path, pointer))
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, OSError) as exc:
            result = {"status": "incomplete", "input": side, "file": path.name, "pointer": pointer, "reason": str(exc)}
            break
    else:
        result = compare(*inputs)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result["status"] == "match":
        return 0
    return 2 if result["status"] in ("incomplete", "no-assigned-reference") else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    sys.exit(main())
