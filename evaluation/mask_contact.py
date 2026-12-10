"""Verify positive copper contact in masked EAGLE inputs, independently of LCEDA."""
import argparse
import json
import math
import os
from pathlib import Path
import re
from xml.etree import ElementTree as ET

from holdout import MANIFEST, digest, get_board, inspect_eagle


def inspect(spec,cache):
    _,edge,masked=inspect_eagle(get_board(spec,cache,False),spec["targetNet"])
    board=ET.fromstring(masked).find("./drawing/board")
    net=next(n for n in board.findall("signals/signal") if n.get("name")==spec["targetNet"])
    endpoints=[tuple(map(float,edge[k])) for k in ("a","b")]
    report={"board":spec["id"],"net":spec["targetNet"],"layer":edge["layer"],"unit":"mm",
            "maskedSha256":digest(masked.encode()),"endpoints":endpoints}
    for ref in net.findall("contactref"):
        elt=next(e for e in board.findall("elements/element") if e.get("name")==ref.attrib["element"])
        rotation=re.fullmatch(r"R(-?[\d.]+)",elt.get("rot","R0"))
        if not rotation:
            continue
        lib=next(l for l in board.findall("libraries/library") if l.get("name")==elt.get("library"))
        pkg=next(p for p in lib.findall("packages/package") if p.get("name")==elt.get("package"))
        pad=next((p for p in pkg.findall("smd") if p.get("name")==ref.get("pad") and p.get("layer")==edge["layer"]),None)
        if pad is None:
            continue
        # This inscribed disk is inside the SMD for any permitted corner
        # roundness or pad rotation. Unsupported mirror transforms are skipped.
        angle=math.radians(float(rotation[1]))
        x,y=float(pad.attrib["x"]),float(pad.attrib["y"])
        c=(float(elt.attrib["x"])+x*math.cos(angle)-y*math.sin(angle),
           float(elt.attrib["y"])+x*math.sin(angle)+y*math.cos(angle))
        radius=min(float(pad.attrib["dx"]),float(pad.attrib["dy"]))/2
        if all(math.dist(p,c)<radius for p in endpoints):
            return {**report,"status":"connected-before-repair","witness":{"type":"one-smd-pad",
                    "designator":elt.attrib["name"],"pad":ref.get("pad"),"center":c,"inscribedRadius":radius}}
    return {**report,"status":"no-shared-smd-witness"}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    base=os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home()/".cache"
    parser.add_argument("--cache-dir",type=Path,default=Path(base)/"ChatElectra"/"holdout-v1")
    cache=parser.parse_args().cache_dir
    print(json.dumps([inspect(b,cache) for b in MANIFEST["boards"] if b["path"].endswith(".brd")],indent=2))
