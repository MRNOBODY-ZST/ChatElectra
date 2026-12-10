"""Verify the pinned Key-Gle EasyEDA Pro source without opening EDA or generating a mask."""
import argparse
from collections import Counter, defaultdict
import io
import json
import os
from pathlib import Path
import sys
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

from holdout import LIMIT, digest, put_checked


CASE = Path(__file__).resolve().parent / "native-holdout"


def member(archive, path):
    matches = [entry for entry in archive.infolist() if entry.filename == path]
    if len(matches) != 1 or not 0 < matches[0].file_size <= LIMIT:
        raise ValueError(f"Missing, duplicate, empty or oversized archive member: {path}")
    return archive.read(matches[0])


def package_file(manifest):
    packages = [entry for entry in manifest["files"] if entry["path"].endswith(".epro")]
    if len(packages) != 1:
        raise ValueError("Expected exactly one pinned .epro package")
    return packages[0]


def load_sources(cache, manifest, fetch):
    """Cache is the revision directory, with upstream relative paths preserved."""
    if fetch and any(not (cache / entry["path"]).exists() for entry in manifest["files"]):
        repo, revision = manifest["repository"], manifest["revision"]
        request = Request(f"https://codeload.github.com/{repo}/zip/{revision}",
                          headers={"User-Agent": "ChatElectra-native-preflight"})
        with urlopen(request, timeout=60) as response:
            data = response.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError("Source archive exceeds download budget")
        prefix = f"{repo.rsplit('/', 1)[1]}-{revision}/"
        with ZipFile(io.BytesIO(data)) as upstream:
            for entry in manifest["files"]:
                path = cache / entry["path"]
                path.parent.mkdir(parents=True, exist_ok=True)
                put_checked(path, member(upstream, prefix + entry["path"]), entry["sha256"])
    package = package_file(manifest)
    for entry in manifest["files"]:
        path = cache / entry["path"]
        if not path.is_file():
            raise ValueError(f"Missing cached source; use --fetch: {entry['path']}")
        if digest(path.read_bytes()) != entry["sha256"]:
            raise ValueError(f"Cached source SHA-256 mismatch: {entry['path']}")
    return (cache / package["path"]).read_bytes()


def records(raw, header):
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if not rows or rows[0] != ["DOCTYPE", *header]:
        raise ValueError(f"Expected native {header[0]} {header[1]} document")
    grouped = defaultdict(list)
    for row in rows:
        if not isinstance(row, list) or not row or not isinstance(row[0], str):
            raise ValueError(f"Invalid record in {header[0]} document")
        grouped[row[0]].append(row)
    if len(grouped["DOCTYPE"]) != 1:
        raise ValueError(f"Unexpected document boundary in {header[0]}")
    return grouped, len(rows)


def inspect_package(raw, manifest):
    source = package_file(manifest)
    if len(raw) != manifest["packageBytes"] or digest(raw) != source["sha256"]:
        raise ValueError("Native package size or SHA-256 mismatch")
    try:
        with ZipFile(io.BytesIO(raw)) as package:
            docs = {path: member(package, path) for path in manifest["documents"]}
            if any(digest(data) != manifest["documents"][path] for path, data in docs.items()):
                raise ValueError("Native document SHA-256 mismatch")
            project = json.loads(docs["project.json"])
            board = project["boards"][manifest["board"]]
            pcb_id, sch_id = board["pcb"], board["schematic"]
            sheets = project["schematics"][sch_id]["sheets"]
            if pcb_id not in project["pcbs"] or len(sheets) != 1 or not sheets[0]["uuid"]:
                raise ValueError("Broken PCB or schematic sheet registration")
            pcb, pcb_rows = records(docs[f"PCB/{pcb_id}.epcb"], ("PCB", "1.8"))
            sch, sch_rows = records(docs[f"SHEET/{sch_id}/{sheets[0]['id']}.esch"], ("SCH", "1.1"))
            for table, prefix, ext in (("symbols", "SYMBOL", "esym"), ("footprints", "FOOTPRINT", "efoo")):
                if not project[table]:
                    raise ValueError(f"Empty project {table} registry")
                for uuid in project[table]:
                    member(package, f"{prefix}/{uuid}.{ext}")
        components = {r[1] for r in pcb["COMPONENT"]}
        nets = {r[1] for r in pcb["NET"]}
        if len(components) != len(pcb["COMPONENT"]) or len(nets) != len(pcb["NET"]):
            raise ValueError("Duplicate component or network registration")
        if len({(r[1], r[4]) for r in pcb["PAD_NET"]}) != len(pcb["PAD_NET"]):
            raise ValueError("Duplicate component pad assignment")
        for r in pcb["PAD_NET"]:
            if r[1] not in components or r[3] not in nets:
                raise ValueError("Unresolved component or net in PAD_NET")
        fp_attrs = [r for r in pcb["ATTR"] if r[7] == "Footprint"]
        if Counter(r[3] for r in fp_attrs) != Counter({uid: 1 for uid in components}):
            raise ValueError("Incomplete component footprint assignment")
        if any(r[8] not in project["footprints"] for r in fp_attrs):
            raise ValueError("Unregistered component footprint")
        copper_layers = {r[1] for r in pcb["LAYER"] if r[2] in ("TOP", "BOTTOM", "SIGNAL")}
        copper = [r for r in pcb["LINE"] if r[4] in copper_layers]
        if any(r[3] not in nets for r in copper):
            raise ValueError("Unresolved copper LINE net")
        pads = Counter(r[3] for r in pcb["PAD_NET"])
        tracks = Counter(r[3] for r in copper)
        wire_ids = {r[1] for r in sch["WIRE"]}
        target_labels = [r for r in sch["ATTR"] if r[3] == "NET" and r[4] in manifest["lowSpeedNetsForFutureMask"]]
        if any(r[2] not in wire_ids for r in target_labels):
            raise ValueError("Unresolved schematic wire for low-speed NET label")
        labels = Counter(r[4] for r in target_labels)
        candidates = {}
        for net in manifest["lowSpeedNetsForFutureMask"]:
            if pads[net] < 2 or not tracks[net] or not labels[net]:
                raise ValueError(f"Missing pad, copper or schematic evidence for {net}")
            candidates[net] = {"padNetRecords": pads[net], "copperLineRecords": tracks[net],
                               "schematicNetLabels": labels[net]}
        return {
            "status": "offline-native-source-verified",
            "source": {"repository": manifest["repository"], "revision": manifest["revision"],
                       "author": manifest["author"], "hardwareLicense": manifest["hardwareLicense"],
                       "files": manifest["files"], "packageBytes": len(raw),
                       "documents": manifest["documents"]},
            "project": {"board": manifest["board"], "editorVersion": project["config"]["editorVersion"],
                        "pcbUuid": pcb_id, "schematicUuid": sch_id, "sheetUuid": sheets[0]["uuid"],
                        "pcbDocumentVersion": pcb["DOCTYPE"][0][2], "schematicDocumentVersion": sch["DOCTYPE"][0][2],
                        "symbolFiles": len(project["symbols"]), "footprintFiles": len(project["footprints"])},
            "pcb": {"records": pcb_rows, "components": len(components), "padNetRecords": len(pcb["PAD_NET"]),
                    "namedNets": len(nets - {""}), "copperLineRecords": len(copper),
                    "layersWithCopperLines": sorted({r[4] for r in copper}), "vias": len(pcb["VIA"]),
                    "arcs": len(pcb["ARC"]), "pourDefinitions": len(pcb["POUR"]),
                    "pouredRecords": len(pcb["POURED"])},
            "schematic": {"records": sch_rows, "componentRecords": len(sch["COMPONENT"]),
                          "wires": len(sch["WIRE"])},
            "lowSpeedNetEvidence": candidates,
            "hostOpen": "not-run", "nativeMigration": "not-run", "maskedConnectivity": "not-run",
            "solver": "not-run", "drc": "not-run",
        }
    except (KeyError, TypeError, IndexError, BadZipFile) as exc:
        raise ValueError(f"Invalid native source structure: {exc}") from exc


def main():
    manifest = json.loads((CASE / "key-gle.json").read_text(encoding="utf-8"))
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-dir", type=Path, default=Path(base) / "ChatElectra" / "native-holdout"
                        / manifest["id"] / manifest["revision"], help="Revision cache root")
    parser.add_argument("--fetch", action="store_true", help="Populate cache with pinned upstream files")
    parser.add_argument("--check", action="store_true", help="Compare output with the committed offline report")
    args = parser.parse_args()
    report = inspect_package(load_sources(args.cache_dir, manifest, args.fetch), manifest)
    if args.check and report != json.loads((CASE / "preflight.json").read_text(encoding="utf-8")):
        raise ValueError("Computed offline result differs from the recorded report")
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, BadZipFile) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
