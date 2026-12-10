"""Exercise native-source validation with an in-memory project and a private test cache."""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import warnings
from zipfile import ZipFile

from native_source_preflight import inspect_package, load_sources


PCB_ID, SCH_ID = "1" * 32, "2" * 32
SYMBOL, FOOTPRINT = "3" * 32, "4" * 32
BOARD_NAME = "Test input board"
PCB_PATH, SHEET_PATH = f"PCB/{PCB_ID}.epcb", f"SHEET/{SCH_ID}/1.esch"
PACKAGE = "hardware/fixture board.epro"
NETS = ["IN1", "IN2", "IN3"]
RIGHTS = {"LICENSE": b"Fixture hardware license\n", "NOTICE.md": b"Test author\n",
          "hardware/README.md": b"Native board fixture\n"}


def checksum(data):
    return sha256(data).hexdigest()


def document(rows):
    return b"".join(json.dumps(row).encode("utf8") + b"\n" for row in rows)


def fixture():
    project = {"boards": {BOARD_NAME: {"pcb": PCB_ID, "schematic": SCH_ID}},
               "pcbs": {PCB_ID: BOARD_NAME}, "schematics": {SCH_ID: {"name": BOARD_NAME,
                   "sheets": [{"id": 1, "name": "P1", "uuid": "5" * 32}]}},
               "symbols": {SYMBOL: {"title": "Test symbol"}},
               "footprints": {FOOTPRINT: {"title": "Test footprint"}},
               "config": {"title": BOARD_NAME, "editorVersion": "2.2.47.7"}}
    pcb = [["DOCTYPE", "PCB", "1.8"], ["HEAD", {"editorVersion": "2.2.47.7"}],
           ["LAYER", 1, "TOP", "Top Layer", 3, "#ff0000", 1, "#7f0000", 0.5],
           ["LAYER", 2, "BOTTOM", "Bottom Layer", 3, "#0000ff", 1, "#00007f", 0.5]]
    sheet = [["DOCTYPE", "SCH", "1.1"], ["HEAD", {"originX": 0, "originY": 0}]]
    for ref in ("u1", "u2"):
        pcb.extend([["COMPONENT", ref, 0, 1, 0, 0, 0, {}, 0, None],
                    ["ATTR", ref + "-fp", 0, ref, 3, None, None, "Footprint", FOOTPRINT, 0, 0]])
        sheet.extend([["COMPONENT", ref, "", 0, 0, 0, 0, {}, 0],
                      ["ATTR", ref + "-sym", ref, "Symbol", SYMBOL, 0, 0, None, None, 0, "st1", 0]])
    for i, net in enumerate(NETS, 1):
        pcb.extend([["NET", net, None, None, 1, None, 0, None],
                    ["PAD_NET", "u1", str(i), net, "pinA" + str(i)],
                    ["PAD_NET", "u2", str(i), net, "pinB" + str(i)],
                    ["LINE", "t" + str(i), 0, net, 1, 0, i, 10, i, 6, 0]])
        sheet.extend([["WIRE", "w" + str(i), [[0, i, 10, i]], "st1", 0],
                      ["ATTR", "label" + str(i), "w" + str(i), "NET", net, 0, 0, None, None, 0, "st1", 0]])
    members = {"project.json": json.dumps(project).encode(), PCB_PATH: document(pcb), SHEET_PATH: document(sheet),
               f"FOOTPRINT/{FOOTPRINT}.efoo": document([["DOCTYPE", "FOOTPRINT", "1.8"]]),
               f"SYMBOL/{SYMBOL}.esym": document([["DOCTYPE", "SYMBOL", "1.1"]])}
    return members


def package(members, duplicate=None):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, payload in members.items():
            archive.writestr(name, payload)
        if duplicate:
            with warnings.catch_warnings():
                warnings.filterwarnings("ignore", message="Duplicate name:", category=UserWarning)
                archive.writestr(duplicate, members[duplicate])
    raw = stream.getvalue()
    spec = {"id": "fixture", "revision": "6" * 40, "repository": "example/test", "author": "Test",
            "hardwareLicense": "CC-BY-SA-4.0", "board": BOARD_NAME, "packageBytes": len(raw),
            "files": [{"path": n, "sha256": checksum(data)} for n, data in {PACKAGE: raw, **RIGHTS}.items()],
            "documents": {n: checksum(members[n]) for n in ("project.json", PCB_PATH, SHEET_PATH)},
            "lowSpeedNetsForFutureMask": list(NETS)}
    return raw, spec


class NativeSourcePreflight(unittest.TestCase):
    def setUp(self):
        self.members = fixture()

    def test_native_documents_and_links_are_verified_without_editor(self):
        raw, manifest = package(self.members)
        result = inspect_package(raw, manifest)
        self.assertEqual(result["status"], "offline-native-source-verified")
        self.assertEqual(result["project"]["pcbUuid"], PCB_ID)
        self.assertEqual(set(result["lowSpeedNetEvidence"]), set(NETS))
        for net in NETS:
            item = result["lowSpeedNetEvidence"][net]
            self.assertEqual((item["padNetRecords"], item["copperLineRecords"], item["schematicNetLabels"]),
                             (2, 1, 1))
        for step in ("hostOpen", "nativeMigration", "maskedConnectivity", "solver", "drc"):
            self.assertEqual(result[step], "not-run")

    def test_each_cached_file_is_checked_even_if_package_bytes_are_valid(self):
        raw, manifest = package(self.members)
        with TemporaryDirectory() as tmp:
            cache = Path(tmp) / manifest["revision"]
            for relative, content in {PACKAGE: raw, **RIGHTS}.items():
                path = cache / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            with patch("socket.create_connection", side_effect=AssertionError("Offline cache requested a socket")):
                self.assertEqual(load_sources(cache, manifest, False), raw)
                for relative, content in {PACKAGE: raw, **RIGHTS}.items():
                    with self.subTest(corrupted=relative):
                        path = cache / relative
                        path.write_bytes(content + b"!")
                        with self.assertRaises(ValueError):
                            load_sources(cache, manifest, False)
                        self.assertEqual(path.read_bytes(), content + b"!")
                        path.write_bytes(content)

    def test_duplicate_document_rejected_even_when_bytes_match(self):
        for name in ("project.json", PCB_PATH, SHEET_PATH):
            with self.subTest(member=name):
                raw, manifest = package(self.members, duplicate=name)
                with self.assertRaises(ValueError):
                    inspect_package(raw, manifest)

    def test_document_digest_must_match_at_each_pinned_member(self):
        raw, manifest = package(self.members)
        for name in manifest["documents"]:
            with self.subTest(member=name):
                changed = deepcopy(manifest)
                changed["documents"][name] = "0" * 64
                with self.assertRaises(ValueError):
                    inspect_package(raw, changed)

    def test_board_must_refer_to_registered_pcb_schematic_and_sheet(self):
        for change in ("pcb", "schematic", "sheet", "pcb-registry", "schematic-registry"):
            with self.subTest(relationship=change):
                project = json.loads(self.members["project.json"])
                if change in ("pcb", "schematic"):
                    project["boards"][BOARD_NAME][change] = "7" * 32
                elif change == "sheet":
                    project["schematics"][SCH_ID]["sheets"][0]["id"] = 2
                elif change == "pcb-registry":
                    del project["pcbs"][PCB_ID]
                else:
                    del project["schematics"][SCH_ID]
                # Pin the changed project and archive so the rejection checks the link itself.
                raw, manifest = package({**self.members, "project.json": json.dumps(project).encode()})
                with self.assertRaises(ValueError):
                    inspect_package(raw, manifest)

    def test_component_pad_and_footprint_references_must_resolve(self):
        for tag, field, invalid in [("PAD_NET", 1, "missing-owner"), ("PAD_NET", 3, "missing-net"),
                                    ("ATTR", 3, "missing-owner"), ("ATTR", 8, "missing-footprint")]:
            with self.subTest(tag=tag, field=field):
                rows = [json.loads(line) for line in self.members[PCB_PATH].splitlines()]
                next(row for row in rows if row[0] == tag)[field] = invalid
                raw, manifest = package({**self.members, PCB_PATH: document(rows)})
                with self.assertRaises(ValueError):
                    inspect_package(raw, manifest)

    def test_candidate_requires_two_pad_assignments_copper_and_schematic_net_label(self):
        for source, tag in ((PCB_PATH, "PAD_NET"), (PCB_PATH, "LINE"), (SHEET_PATH, "ATTR")):
            with self.subTest(source=source, removed=tag):
                rows = [json.loads(line) for line in self.members[source].splitlines()]
                rows.remove(next(row for row in rows if row[0] == tag and NETS[0] in row))
                raw, manifest = package({**self.members, source: document(rows)})
                with self.assertRaises(ValueError):
                    inspect_package(raw, manifest)

    def test_physical_pad_identity_is_owner_and_native_pad_id(self):
        rows = [json.loads(line) for line in self.members[PCB_PATH].splitlines()]
        pad = next(row for row in rows if row[0] == "PAD_NET")
        # One footprint may expose two physical copper pads with the same logical pin number.
        raw, manifest = package({**self.members, PCB_PATH: document([*rows, [*pad[:4], "another-pad-object"]])})
        self.assertEqual(inspect_package(raw, manifest)["lowSpeedNetEvidence"][NETS[0]]["padNetRecords"], 3)
        # Repeating the native physical object under a different pin number is still a duplicate.
        rows.append([pad[0], pad[1], "another-logical-number", pad[3], pad[4]])
        raw, manifest = package({**self.members, PCB_PATH: document(rows)})
        with self.assertRaises(ValueError):
            inspect_package(raw, manifest)

    def test_schematic_net_attribute_must_belong_to_an_existing_wire(self):
        rows = [json.loads(line) for line in self.members[SHEET_PATH].splitlines()]
        next(row for row in rows if row[0] == "ATTR" and row[3] == "NET")[2] = "detached-wire"
        raw, manifest = package({**self.members, SHEET_PATH: document(rows)})
        with self.assertRaises(ValueError):
            inspect_package(raw, manifest)

    def test_registered_library_member_must_exist_and_have_content(self):
        for name in (f"SYMBOL/{SYMBOL}.esym", f"FOOTPRINT/{FOOTPRINT}.efoo"):
            for mode in ("missing", "empty"):
                with self.subTest(member=name, mode=mode):
                    members = dict(self.members)
                    if mode == "missing":
                        del members[name]
                    else:
                        members[name] = b""
                    raw, manifest = package(members)
                    with self.assertRaises(ValueError):
                        inspect_package(raw, manifest)

    def test_document_headers_reject_unknown_versions_and_concatenated_documents(self):
        for name, expected in ((PCB_PATH, "PCB"), (SHEET_PATH, "SCH")):
            rows = [json.loads(line) for line in self.members[name].splitlines()]
            for bad_rows in ([["DOCTYPE", expected, "9.9"], *rows[1:]], [*rows, rows[0]]):
                with self.subTest(member=name, header=bad_rows[0], records=len(bad_rows)):
                    raw, manifest = package({**self.members, name: document(bad_rows)})
                    with self.assertRaises(ValueError):
                        inspect_package(raw, manifest)
