"""Compare one EAGLE net's package contact layers against independently captured LCEDA component pins."""
from collections import Counter
from decimal import Decimal, InvalidOperation
import re


EAGLE_SMD = {"1": "top", "16": "bottom"}
LCEDA_LAYER = {1: "top", 2: "bottom", 12: "multilayer"}


def unique(rows, description):
    if len(rows) != 1:
        raise ValueError(f"{description} resolves to {len(rows)} objects")
    return rows[0]


def mirrored(rotation):
    value = rotation if rotation is not None else "R0"
    match = re.fullmatch(r"S?(M?)R(?:[0-9]+(?:\.[0-9]+)?)", value)
    if not match:
        raise ValueError(f"Unsupported EAGLE rotation {value}")
    return bool(match[1])


def eagle_contacts(board, net):
    """Resolve each contactref through its placed element and exact library/package."""
    signal = unique([s for s in board.findall("signals/signal") if s.get("name") == net], net)
    elements = board.findall("elements/element")
    libraries = board.findall("libraries/library")
    result = []
    for contact in signal.findall("contactref"):
        ref, pin = contact.get("element"), contact.get("pad")
        if not ref or not pin:
            raise ValueError("Contactref missing element or pad")
        element = unique([e for e in elements if e.get("name") == ref], ref)
        lib_name, pkg_name = element.get("library"), element.get("package")
        if not lib_name or not pkg_name:
            raise ValueError(f"Missing library/package for {ref}")
        lib = unique([lib for lib in libraries if lib.get("name") == lib_name], f"{ref} library")
        pkg = unique([p for p in lib.findall("packages/package") if p.get("name") == pkg_name], f"{ref} package")
        pad = unique([p for p in pkg if p.tag in ("smd", "pad") and p.get("name") == pin], f"{ref}.{pin}")
        flip = mirrored(element.get("rot"))
        evidence = {"ref": ref, "pin": pin, "library": lib_name, "package": pkg_name,
                    "elementRotation": element.get("rot", "R0"), "elementMirrored": flip, "primitive": pad.tag}
        if pad.tag == "smd":
            layer = pad.get("layer")
            if layer not in EAGLE_SMD or mirrored(pad.get("rot")):
                raise ValueError(f"Unsupported local SMD layer/rotation on {ref}.{pin}")
            side = EAGLE_SMD[layer]
            if flip:
                side = "top" if side == "bottom" else "bottom"
            evidence["packageLayer"] = layer
        else:
            drill = Decimal(pad.get("drill", "NaN"))
            if not drill.is_finite() or drill <= 0:
                raise ValueError(f"Missing through-pad drill on {ref}.{pin}")
            side = "multilayer"
            evidence["sourceDrillMm"] = str(drill)
        result.append({**evidence, "side": side})
    if len({(r["ref"], r["pin"]) for r in result}) != len(result):
        raise ValueError("Repeated EAGLE contactref points to the same physical pad")
    return sorted(result, key=lambda r: (r["ref"], r["pin"]))


def native_contacts(pins):
    """Input is the complete component.getAllPins() capture filtered to the named net by the probe."""
    if not isinstance(pins, list):
        raise ValueError("Missing complete net pin list")
    seen, result = set(), []
    for row in pins:
        if not isinstance(row, dict) or any(not isinstance(row.get(k), str) or not row[k] for k in ("ref", "pin", "id")):
            raise ValueError("Incomplete LCEDA component pin identity")
        layer = row.get("layer")
        if type(layer) is not int or layer not in LCEDA_LAYER:
            raise ValueError(f"Unsupported LCEDA pin layer {layer}")
        if row["id"] in seen:
            raise ValueError(f"Repeated native primitive id {row['id']}")
        seen.add(row["id"])
        result.append({"ref": row["ref"], "pin": row["pin"], "id": row["id"], "layer": layer, "side": LCEDA_LAYER[layer]})
    return sorted(result, key=lambda r: (r["ref"], r["pin"], r["id"]))


def compare_net_pin_layers(board, net, captures):
    """Return per-phase differences and physical witnesses. This checks the pad's layer category only."""
    result = {"net": net, "sourcePins": [], "stages": {}, "scope": "component pin identity and copper-layer category"}
    try:
        source = eagle_contacts(board, net)
    except (ValueError, InvalidOperation) as exc:
        return {**result, "status": "unverified", "reason": str(exc)}
    result["sourcePins"] = source
    if not source or not captures:
        return {**result, "status": "unverified", "reason": "No source contacts or capture stages"}
    source_keys = Counter((p["ref"], p["pin"], p["side"]) for p in source)
    result["sourceLayerCounts"] = dict(sorted(Counter(p["side"] for p in source).items()))
    for stage, pins in captures.items():
        try:
            native = native_contacts(pins)
        except ValueError as exc:
            result["stages"][stage] = {"status": "unverified", "reason": str(exc)}
            continue
        actual = Counter((p["ref"], p["pin"], p["side"]) for p in native)
        result["stages"][stage] = {"status": "verified" if source_keys == actual else "mismatch",
                                   "pins": native, "missing": sorted((source_keys - actual).elements()),
                                   "extra": sorted((actual - source_keys).elements())}
    statuses = {v["status"] for v in result["stages"].values()}
    status = "verified"
    if "mismatch" in statuses:
        status = "mismatch"
    elif "unverified" in statuses:
        status = "unverified"
    return {**result, "status": status}
