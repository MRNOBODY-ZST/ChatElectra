"""Compare plotted solder-mask openings with the drill-registered first cell of SparkFun's production panel."""
import argparse
from collections import Counter
from importlib.metadata import version
import io
import json
import math
import re
from warnings import catch_warnings, simplefilter
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from drill_source_eagle import extract_holes
from esp32_drill_review import require
from holdout import digest
from qwiic_drill_review import ARCHIVE_SHA as ORIGINAL_SHA, FIXTURE
from review_qwiic_explicit_lands import ARCHIVE_SHA as EXPLICIT_SHA


REFERENCE_SHA = "c8648c659818a3f192cf92016e0024fea2ead84b00d355eba3a214376bd5e74e"
TARGET_RADIUS = {"J7":0.8, "SW1":1.70}


def outline_bounds(raw):
    board = ET.fromstring(raw).find("drawing/board")
    edges = [e for e in board.find("plain") if e.get("layer") == "20"]
    segments = []
    for edge in edges:
        require(edge.tag == "wire" and "curve" not in edge.attrib, "Non-rectangular outline")
        segments.append(tuple(sorted((tuple(float(edge.attrib[k+str(i)]) for k in "xy") for i in (1,2)))))
    corners = [(0,0),(30.48,0),(30.48,25.4),(0,25.4)]
    require(Counter(segments)==Counter(tuple(sorted(pair)) for pair in zip(corners,corners[1:]+corners[:1])),
            "Unrecognized source board profile")
    return (0,0,30.48,25.4)


def register_panel(program, holes, bounds):
    # SparkFun's frozen EAGLE Excellon is M72, absolute, 2.4 inch with explicitly selected tools.
    lines = program.decode("ascii").splitlines()
    require(lines[:3] == ["%","M48","M72"] and lines[-1] == "M30", "Unknown panel drill header")
    split = lines.index("%",3)
    tools, hits = {}, []
    for line in lines[3:split]:
        tool = re.fullmatch(r"T(\d+)C(\d+\.\d{4})",line)
        require(tool and tool[1] not in tools, "Unknown panel drill tool")
        tools[tool[1]] = float(tool[2])*25.4
    current = None
    for line in lines[split+1:-1]:
        tool = re.fullmatch(r"T(\d+)",line)
        if tool:
            current = tools[tool[1]]
            continue
        hit = re.fullmatch(r"X(\d+)Y(\d+)",line)
        require(hit and current is not None, "Unknown panel drill instruction")
        hits.append((int(hit[1])*0.00254,int(hit[2])*0.00254,current))
    npth = [h for h in holes if h["plating"]=="NPTH"]
    diameter, = {h["diameterMm"] for h in npth}
    panel_mounts = [p for p in hits if abs(p[2]-diameter)<1e-6]
    dx,dy = (min(p[i] for p in panel_mounts)-min(h["pointMm"][i] for h in npth) for i in (0,1))
    cell = [(x-dx,y-dy,d) for x,y,d in hits if bounds[0]<=x-dx<=bounds[2] and bounds[1]<=y-dy<=bounds[3]]
    require(len(hits)==14*len(holes) and len(cell)==len(holes)==59, "Unexpected panel/cell drill count")
    accepted = []
    for h in holes:
        x,y=h["pointMm"]
        matches = [i for i,(gx,gy,d) in enumerate(cell) if max(abs(x-gx),abs(y-gy),abs(h["diameterMm"]-d))<=0.001271]
        require(len(matches)==1, "Unregistered panel drill: "+h["id"])
        accepted.append(matches[0])
    require(len(set(accepted))==len(cell),"Duplicate registered panel drill")
    return dx,dy


def compare_cell_packages(raw, panel):
    single, repeated=(ET.fromstring(data).find("drawing/board") for data in (raw,panel))
    count=0
    for e in single.findall("elements/element"):
        pkgpath='libraries/library[@name="'+e.attrib["library"]+'"]/packages/package[@name="'+e.attrib["package"]+'"]'
        def features(board):
            return [ET.tostring(p,encoding="unicode").strip() for p in board.find(pkgpath)
                    if p.tag in ("smd","pad","hole") or p.get("layer") in ("29","30")]
        p=repeated.find('elements/element[@name="'+e.attrib["name"]+'"]')
        if p is None:
            require(e.get("name")=="FRAME1" and not features(single), "Mask-producing package missing from panel")
            continue
        require(all(e.get(k)==p.get(k) for k in ("library","package","rot","x","y"))
                and features(single)==features(repeated),"Panel package mismatch: "+e.attrib["name"])
        count+=1
    return count


def source_artwork(raw):
    board=ET.fromstring(raw).find("drawing/board")
    artwork={}
    for ref in ("J7","SW1"):
        element=board.find(f'./elements/element[@name="{ref}"]')
        library=board.find('./libraries/library[@name="'+element.attrib["library"]+'"]')
        package=library.find('./packages/package[@name="'+element.attrib["package"]+'"]')
        mirrored=element.get("rot","").startswith("M")
        for pin in (tuple("123456") if ref=="J7" else ("M1","M2")):
            pad=package.find(f'./pad[@name="{pin}"]')
            require(pad.get("stop")=="no","Expected stop=no at "+ref+"."+pin)
            x,y=(float(pad.attrib[k]) for k in "xy")
            sides={"Top":[], "Bottom":[]}
            for mark in (m for m in package if m.get("layer") in ("29","30")):
                side="Top" if (mark.get("layer")=="29") != mirrored else "Bottom"
                width=float(mark.attrib["width"])
                if mark.tag=="circle":
                    if math.dist((x,y),tuple(float(mark.attrib[k]) for k in "xy"))>1e-7:
                        continue
                    require(width==0,"Unknown manual circle stroke")
                    radius=float(mark.attrib["radius"])
                else:
                    require(mark.tag=="polygon","Unmodeled artwork on source package mask")
                    vertices=mark.findall("vertex")
                    points=[(float(v.attrib["x"]),float(v.attrib["y"])) for v in vertices]
                    mid=tuple(sum(p[i] for p in points)/len(points) for i in (0,1))
                    if math.dist((x,y),mid)>1e-7:
                        continue
                    radii=[math.dist(p,mid) for p in points]
                    require(len(points)==4 and max(radii)-min(radii)<1e-7 and width>0,"Noncircular manual polygon")
                    for i, (a,b) in enumerate(zip(points,points[1:]+points[:1])):
                        angle=math.degrees(math.atan2((a[0]-x)*(b[1]-y)-(a[1]-y)*(b[0]-x),
                                                       (a[0]-x)*(b[0]-x)+(a[1]-y)*(b[1]-y)))
                        require(abs(angle-float(vertices[i].attrib["curve"]))<1e-7 and abs(abs(angle)-90)<1e-7,
                                "Unexpected polygon quarter arc")
                    radius=radii[0]
                sides[side].append({"shape":mark.tag,"sourceLayer":int(mark.attrib["layer"]),
                                    "centerlineRadiusMm":round(radius,8),"strokeWidthMm":width})
            require([len(sides[s]) for s in ("Top","Bottom")]==([1,0] if ref=="J7" else [1,1]),
                    "Unexpected mask artwork multiplicity")
            artwork[f"{ref}/pad/{pin}"]=sides
    return artwork


def arc_points(start, end, center, clockwise, resolution):
    x,y=center
    radius=math.dist(start,center)
    require(radius>0 and abs(radius-math.dist(end,center))<=0.000025,"Unsupported non-circular arc")
    begin=math.atan2(start[1]-y,start[0]-x)
    finish=math.atan2(end[1]-y,end[0]-x)
    sign=-1 if clockwise else 1
    angle=(sign*(finish-begin)) % math.tau
    if start==end:
        angle=math.tau
    n=max(1,math.ceil(angle/(math.pi/2/resolution)))
    points=[(x+radius*math.cos(begin+sign*angle*i/n),y+radius*math.sin(begin+sign*angle*i/n)) for i in range(n+1)]
    points[0],points[-1]=start,end
    return points


def polygonize(p, resolution):
    from gerbonara import graphic_primitives as gp
    from shapely.geometry import LineString, Point, Polygon

    require(p.polarity_dark, "Aperture clear exposure requires separate compositing")
    if isinstance(p,gp.Circle):
        return Point(p.x,p.y).buffer(p.r,quad_segs=resolution)
    if isinstance(p,(gp.Line,gp.Arc)):
        start,end=(p.x1,p.y1),(p.x2,p.y2)
        points=arc_points(start,end,(p.cx,p.cy),p.clockwise,resolution) if isinstance(p,gp.Arc) else [start,end]
        return LineString(points).buffer(p.width/2,quad_segs=resolution)
    require(isinstance(p,(gp.ArcPoly,gp.Rectangle)),"Unmodeled photoplotter primitive")
    outline=[]
    for start,end,(clockwise,center) in p.to_arc_poly().segments:
        if clockwise is None:
            outline.append(start)
        else:
            outline.extend(arc_points(start,end,center,clockwise,resolution)[:-1])
    poly=Polygon(outline)
    require(poly.is_valid or poly.area==0,"Invalid contour in solder-mask image")
    return poly


def mask(raw, side, kind, offset, bounds, resolution):
    from gerbonara.rs274x import GerberFile
    from gerbonara.utils import MM
    from shapely import union_all
    from shapely.affinity import translate
    from shapely.geometry import box

    text=raw.decode("ascii")
    if kind=="panel":
        required=("%FSLAX25Y25*%","%MOIN*%","%IPPOS*%","%OFA0B0*%")
    elif kind=="kicad":
        tag="Top" if side=="Top" else "Bot"
        required=("%TF.FileFunction,Soldermask,"+tag+"*%","%TF.FilePolarity,Negative*%","%TF.SameCoordinates,Original*%","%MOMM*%")
    else:
        required=("G04 Layer: "+side+"SolderMaskLayer*","G04 Scale: 100 percent, Rotated: No, Reflected: No*","%FSLAX45Y45*%","%MOMM*%")
    require(all(t in text for t in required) and text.strip().endswith("M02*"),"Incorrect mask file registration")
    with catch_warnings():
        simplefilter("error")
        objects=GerberFile.from_string(text).objects
    dx,dy=offset
    crop=box(bounds[0]+dx,bounds[1]+dy,bounds[2]+dx,bounds[3]+dy)
    xmin,ymin,xmax,ymax=crop.bounds
    shapes=[]
    for o in objects:
        require(o.polarity_dark,"Clear object in opening image")
        (left,bottom),(right,top)=o.bounding_box(unit=MM)
        if right<xmin or left>xmax or top<ymin or bottom>ymax:
            continue
        shapes.extend(polygonize(p,resolution) for p in o.to_primitives(unit=MM))
    return translate(union_all(shapes).intersection(crop),xoff=-dx,yoff=-dy)


def compare_images(reference, other):
    return {"referenceAreaMm2":round(reference.area,7),"otherAreaMm2":round(other.area,7),
            "missingOpeningMm2":round(reference.difference(other).area,7),
            "excessOpeningMm2":round(other.difference(reference).area,7)}


def review(resolution=128):
    from shapely.geometry import Point
    captures={"panel":(FIXTURE/"mask-review/reference.zip",REFERENCE_SHA),
              "unmodified":(FIXTURE/"evidence.zip",ORIGINAL_SHA),"explicit":(FIXTURE/"explicit-lands/evidence.zip",EXPLICIT_SHA)}
    files={}
    for key,(path,expected) in captures.items():
        raw=path.read_bytes()
        require(digest(raw)==expected,"Modified capture: "+key)
        with ZipFile(io.BytesIO(raw)) as z:
            if key=="panel":
                program=z.read("panel/Qwiic Twist-Panel.TXT")
                panel_brd=z.read("panel/Qwiic Twist-Panel.brd")
                for side,ext,k in (("Top","GTS","F"),("Bottom","GBS","B")):
                    files[side,"panel"]=z.read("panel/Qwiic Twist-Panel."+ext)
                    files[side,"kicad"]=z.read("kicad/display-layer-copy-"+k+"_Mask."+ext.lower())
            else:
                if key=="unmodified":
                    source=z.read("upstream/Qwiic Twist.brd")
                for stage in ("original","masked"):
                    with ZipFile(io.BytesIO(z.read(stage+"/gerber.zip"))) as cam:
                        for side,ext in (("Top","GTS"),("Bottom","GBS")):
                            files[side,key+"-"+stage]=cam.read(f"Gerber_{side}SolderMaskLayer.{ext}")
    holes=extract_holes(source)["rows"]
    artwork=source_artwork(source)
    bounds=outline_bounds(source)
    offset=register_panel(program,holes,bounds)
    sides={}
    for side in ("Top","Bottom"):
        plots={key:mask(raw,side,key,offset if key=="panel" else (0,0),bounds,resolution)
               for (s,key),raw in files.items() if s==side}
        for key in ("unmodified","explicit"):
            require(plots[key+"-original"].equals(plots[key+"-masked"]),key+" mask differs on the masked-wire control")
        images={key:plots[name] for key,name in (("panel","panel"),("kicad","kicad"),
                                                  ("unmodified","unmodified-original"),("explicit","explicit-original"))}
        whole={key:compare_images(images["panel"],im) for key,im in images.items() if key!="panel"}
        whole["explicitVsUnmodified"]=compare_images(images["unmodified"],images["explicit"])
        rows=[]
        for h in holes:
            point=Point(h["pointMm"])
            disk=point.buffer(h["diameterMm"]/2,quad_segs=resolution)
            row={"id":h["id"],"centerMm":h["pointMm"],"diameterMm":h["diameterMm"],
                 "drillDiskOpeningFraction":{k:round(v.intersection(disk).area/disk.area,6) for k,v in images.items()}}
            if h["id"] in artwork or h["plating"]=="NPTH":
                radius=1.8 if h["plating"]=="NPTH" else TARGET_RADIUS[h["ref"]]
                roi=point.buffer(radius,quad_segs=resolution)
                local={k:v.intersection(roi) for k,v in images.items()}
                row.update(radiusMm=radius,openingAreaMm2={k:round(v.area,7) for k,v in local.items()},
                           localDifference={k:compare_images(local["panel"],v) for k,v in local.items() if k!="panel"},
                           openOutsideDrillMm2={k:round(v.difference(disk).area,7) for k,v in local.items()})
                if h["id"] in artwork:
                    row["stop"]="no"
                    row["sourceArtwork"]=artwork[h["id"]][side]
            rows.append(row)
        sides[side]={"wholeBoard":whole,"holes":rows}
    return {"panelMaskSource":"SparkFun f9bbde3fad9b549a7cbdb31b192a003f8ffae182, first drill-registered board in production panel",
            "archives":{k:v[1] for k,v in captures.items()}, "panelOffsetMm":offset,"panelHoles":14*len(holes),
            "registeredDrills":len(holes),"referenceCellMm":bounds,"arcSegmentsPerQuadrant":resolution,
            "panelCellPackagesMatched":compare_cell_packages(source,panel_brd),
            "gerbonara":version("gerbonara"),"shapely":version("shapely"),"sides":sides}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--detail",action="store_true")
    parser.add_argument("--resolution",type=int,choices=(64,128,256),default=128)
    args=parser.parse_args()
    result=review(args.resolution)
    if not args.detail:
        for layer in result["sides"].values():
            layer["targetHoles"]=[r for r in layer.pop("holes") if "localDifference" in r]
    print(json.dumps(result,ensure_ascii=False,indent=2))
