"""Physical round-hole inventory for two-layer EAGLE XML boards, in board-space mm."""
from collections import Counter
import math
import re
from xml.etree import ElementTree as ET

from pad_layer_fidelity import unique


def xy(node):
    point = tuple(float(node.attrib[k]) for k in ("x", "y"))
    if not all(map(math.isfinite, point)):
        raise ValueError("Non-finite EAGLE coordinates")
    return point


def placed_point(element, item):
    x, y = xy(item)
    if element is None:
        return [x, y]
    rot = element.get("rot", "R0")
    match = re.fullmatch(r"S?(M?)R(\d+(?:\.\d+)?)", rot)
    if not match:
        raise ValueError("Unsupported element rotation "+rot)
    theta = math.radians(float(match[2]))
    c, s = math.cos(theta), math.sin(theta)
    dx, dy = c*x-s*y, s*x+c*y
    # EAGLE rotation is viewed from the placed side. A bottom-side element
    # reverses the resulting X coordinate before board-space translation.
    ex, ey = xy(element)
    return [ex-dx if match[1] else ex+dx, ey+dy]


def extract_holes(raw):
    board = unique(ET.fromstring(raw).findall("./drawing/board"), "EAGLE board")
    setup = unique(board.findall("./designrules/param[@name='layerSetup']"), "layer setup")
    if setup.get("value") != "(1*16)":
        raise ValueError("Only two-layer through holes in (1*16) are supported")
    signals = board.findall("signals/signal")
    nets = {}
    for signal in signals:
        for contact in signal.findall("contactref"):
            key = contact.attrib["element"], contact.attrib["pad"]
            if key in nets:
                raise ValueError(f"Duplicate contact assignment {key}")
            nets[key] = signal.attrib["name"]
    rows, unmodeled, land_diameters = [], [], {}

    def holes(container, prefix, element=None):
        for index, item in enumerate(container):
            if item.get("layer") in {"44","45","46"}:
                unmodeled.append(f"{prefix}/{index}: explicit drill, hole or milling artwork")
            if item.tag not in {"hole","pad"}:
                continue
            ref = element.get("name") if element is not None else None
            pin = item.attrib["name"] if item.tag == "pad" else None
            net = nets.get((ref, pin)) if pin is not None else None
            uid = f"{prefix}/pad/{pin}" if pin is not None else f"{prefix}/hole/{index}"
            if pin is not None and item.get("diameter") is not None:
                land_diameters[uid] = float(item.attrib["diameter"])
            rows.append({"id":uid, "source":item.tag, "ref":ref, "pin":pin, "net":net,
                         "pointMm":placed_point(element, item), "diameterMm":float(item.attrib["drill"]),
                         "plating":"PTH" if item.tag == "pad" else "NPTH"})

    holes(unique(board.findall("plain"), "plain"), "plain")
    libraries = board.findall("libraries/library")
    for element in board.findall("elements/element"):
        lib = unique([l for l in libraries if l.get("name") == element.attrib["library"]], "library")
        pkg = unique([p for p in lib.findall("packages/package") if p.get("name") == element.attrib["package"]], "package")
        holes(pkg, element.attrib["name"], element)
    for signal in signals:
        for i, via in enumerate(signal.findall("via"), 1):
            net = signal.attrib["name"]
            uid = f"signal/{net}/via/{i}"
            if via.get("extent") != "1-16":
                unmodeled.append(uid+": unsupported span")
                continue
            if via.get("diameter") is not None:
                land_diameters[uid] = float(via.attrib["diameter"])
            rows.append({"id":uid, "source":"via", "net":net, "pointMm":list(xy(via)),
                         "diameterMm":float(via.attrib["drill"]), "plating":"PTH"})
    if len({r["id"] for r in rows}) != len(rows) or any(not math.isfinite(r["diameterMm"]) or r["diameterMm"] <= 0 for r in rows):
        raise ValueError("Duplicate drill identity or invalid diameter")
    return {"status":"unmodeled" if unmodeled else "observed", "unmodeled":unmodeled, "rows":rows,
            "explicitLandDiametersMm":land_diameters,
            "counts":dict(sorted(Counter(r["source"] for r in rows).items()))}
