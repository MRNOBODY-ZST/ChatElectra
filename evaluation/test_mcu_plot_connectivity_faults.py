"""Inject local fabrication faults into a byte-for-byte copy of the measured MCU A2 run."""
from hashlib import sha256
from importlib.util import find_spec
from io import BytesIO
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile, ZIP_DEFLATED


HAS_CAM = find_spec("gerbonara") is not None and find_spec("shapely") is not None
if HAS_CAM:
    from mcu_plot_connectivity import audit


RUN = Path(__file__).resolve().parent/"claude-mcu/540eb29-1e8057ab"
TOP = "Gerber_TopLayer.GTL"
PROBE = "FlyingProbeTesting.json"


def replace_once(raw, before, after):
    if raw.count(before) != 1:
        raise AssertionError("Named fabrication object is absent or ambiguous")
    return raw.replace(before,after)


def alter_zip(run, name, alter):
    archive = run/"output/gerber.zip"
    image = BytesIO()
    with ZipFile(archive) as source, ZipFile(image, "w", compression=ZIP_DEFLATED) as target:
        if source.namelist().count(name) != 1:
            raise AssertionError("Missing or duplicate input member")
        for member in source.namelist():
            payload = source.read(member)
            edited = alter(payload) if member == name else payload
            if member == name and edited == payload:
                raise AssertionError("Fault did not change the fixture")
            target.writestr(member,edited)
    payload = image.getvalue()
    archive.write_bytes(payload)
    # Exercise the CAM gate, past the digest guard. Only the temporary copy's
    # manifest changes; the independent pin specification and native reads stay fixed.
    index = run/"sha256.json"
    data = json.loads(index.read_bytes())
    data["output/gerber.zip"] = sha256(payload).hexdigest()
    index.write_text(json.dumps(data),encoding="utf8")


def edit_probe(raw, edit):
    data = json.loads(raw)
    columns = {name:i for i,name in enumerate(data["pins"]["fields"])}
    rows = data["pins"]["rows"]
    edit(rows,columns)
    return json.dumps(data).encode()


@unittest.skipUnless(HAS_CAM, "requires optional gerbonara and Shapely CAM dependencies")
class McuFabricationFaults(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = audit(RUN)
        if cls.reference["status"] != "passed" or cls.reference["terminalCount"] != 84:
            raise AssertionError("Unmodified physical A2 fixture must pass first")

    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.copy = Path(scratch.name)/RUN.name
        copytree(RUN,self.copy)

    def assert_rejected(self):
        try:
            result = audit(self.copy)
        except ValueError as error:
            self.assertNotIn("frozen file differs",str(error))
            return
        self.assertEqual(result["status"],"failed")

    def test_added_top_trace_shorts_real_header_io_to_ground(self):
        # D22 is the A2 0.254 mm circular track tool. Flash centres are the
        # J1.1 and J1.2 holes on the two existing, distinct copper nets.
        stroke = b"G54D22*\nG01X508000Y762000D02*\nG01X508000Y1016000D01*\n"
        alter_zip(self.copy,TOP,lambda raw: replace_once(raw,b"\nM02*",b"\n"+stroke+b"M02*"))
        result = audit(self.copy)
        self.assertEqual(result["status"],"failed")
        self.assertFalse(result["geometryMatchesFixture"])
        self.assertTrue(result["probeGroupsMatchFixture"])
        self.assertTrue(any({"J1_1","J1_2","R1_2"} <= set(group) for group in result["actualGroups"]))

    def test_removed_top_stroke_disconnects_only_real_header_pin(self):
        # Replace one draw with a move at the same endpoint. The following
        # segment still starts at its original coordinate.
        alter_zip(self.copy,TOP,lambda raw: replace_once(raw,b"X978761Y761998D01*",b"X978761Y761998D02*"))
        result = audit(self.copy)
        self.assertEqual(result["status"],"failed")
        self.assertTrue(result["probeGroupsMatchFixture"])
        self.assertIn(["J1_1"],result["actualGroups"])
        self.assertIn(["R1_2"],result["actualGroups"])

    def test_missing_header_drill_and_missing_supplemental_via_are_rejected(self):
        for name,hit in (("Drill_PTH_Through.DRL",b"X5.08Y7.62"),("Drill_PTH_Through_Via.DRL",b"X26.10707Y22.31994")):
            with self.subTest(file=name):
                alter_zip(self.copy,name,lambda raw: replace_once(raw,hit+b"\n",b""))
                self.assert_rejected()
                # Each case changes one file in the actual baseline.
                for f in ("output/gerber.zip","sha256.json"):
                    (self.copy/f).write_bytes((RUN/f).read_bytes())

    def test_same_net_physical_pin_cannot_reuse_another_header_hole(self):
        def duplicate_position(rows, c):
            source, = {tuple(row[i] for i in (c["PIN_X"],c["PIN_Y"])) for row in rows if row[c["PIN_NAME"]]=="J1_2"}
            target = [row for row in rows if row[c["PIN_NAME"]]=="J2_2"]
            self.assertEqual(len(target),2)
            for row in target:
                self.assertEqual(row[c["NET_NAME"]],"GND")
                row[c["PIN_X"]],row[c["PIN_Y"]] = source
        alter_zip(self.copy,PROBE,lambda raw: edit_probe(raw,duplicate_position))
        self.assert_rejected()

    def test_swapped_named_supply_labels_do_not_count_as_anonymous_net_aliases(self):
        def swap(rows,c):
            for row in rows:
                value = row[c["NET_NAME"]]
                if value in ("VCC","GND"):
                    row[c["NET_NAME"]] = {"VCC":"GND","GND":"VCC"}[value]
        alter_zip(self.copy,PROBE,lambda raw: edit_probe(raw,swap))
        self.assert_rejected()


if __name__ == "__main__":
    unittest.main()
