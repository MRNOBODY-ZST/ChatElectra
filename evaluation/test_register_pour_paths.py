import copy
from hashlib import sha256
import json
from pathlib import Path
import unittest

from register_pour_paths import captured_fills, compare_arc, register_pour_paths


CAPTURE = Path(__file__).parent / "rule-regression" / "bmp280-copper-capture"
FROZEN_NATIVE_SHA256 = "8d5bfeab19db5f7c14a6f5986f3e7d0528979482dd7229b474480cc24a1b72e8"


class Registration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native = json.loads((CAPTURE / "native.json").read_bytes())
        cls.gerber = (CAPTURE / "bottom-copperfilled.gbl").read_bytes()

    def test_whole_frozen_export_is_registered(self):
        result = register_pour_paths(self.native, self.gerber, expected_native_sha256=FROZEN_NATIVE_SHA256)
        self.assertEqual(result["nativeSemanticSha256"], FROZEN_NATIVE_SHA256)
        self.assertEqual(result["gerberSha256"], sha256(self.gerber).hexdigest())
        self.assertEqual((result["pathFrame"], result["positiveSweep"]), ("pcb-y-up", "cartesian-ccw"))
        self.assertEqual((result["milPerPathUnit"], result["milPerWidthUnit"], result["solidBoundaryStrokeMil"]),
                         (10, 10, 10))
        evidence = result["evidence"]
        self.assertTrue(evidence["regionFollowedBySolidOutlines"])
        self.assertEqual(evidence["counts"], {"paths": 9, "solidBoundarySegments": 100, "lines": 42,
                                              "G02": 4, "G03": 57, "nativeStrokeSegments": 4})
        (x,y), (u,v), (i,j) = (anchor["gerberNm"] for anchor in evidence["anchors"])
        self.assertNotEqual((u-x)*(j-y), (v-y)*(i-x))
        for key in ("G02", "G03"):
            arc = evidence["arcExamples"][key]
            self.assertAlmostEqual(arc["nativeDegrees"], arc["gerberDirectedDegrees"], places=3)
        self.assertLess(evidence["arcExamples"]["G02"]["nativeDegrees"], 0)
        self.assertGreater(evidence["arcExamples"]["G03"]["nativeDegrees"], 0)
        self.assertLess(evidence["maxEndpointAxisResidualNm"], 5)
        self.assertLess(evidence["maxCenterAxisResidualNm"], 2)
        self.assertLess(evidence["maxSweepResidualDegrees"], 0.001)
        pen, = evidence["strokeWidthExamples"]
        self.assertEqual((pen["nativeWidth"], pen["gerberDiameterNm"]), (1, 254_000))
        chord, = evidence["nativeArcExportedAsChord"]
        self.assertAlmostEqual(chord["nativeSagittaNm"], 25.4)

    def test_pair_digest_and_optional_native_attestation(self):
        another = copy.deepcopy(self.native)
        another["boardId"] = "other-session-reopened-project"
        register_pour_paths(another, self.gerber)
        with self.assertRaisesRegex(ValueError, "native-capture-digest"):
            register_pour_paths(another, self.gerber, expected_native_sha256=FROZEN_NATIVE_SHA256)
        with self.assertRaisesRegex(ValueError, "gerber-capture-digest"):
            register_pour_paths(self.native, self.gerber.replace(b"Reflected: No", b"Reflected: XX"))
        another["gerber"]["bottom-copperfilled.gbl"]["options"]["objects"] = None
        with self.assertRaisesRegex(ValueError, "export-options"):
            register_pour_paths(another, self.gerber)

    def test_rejects_wrong_y_units_sign_and_complementary_major_arc(self):
        for idx, value, reason in ((1, -10, "coordinate-transform"), (4, 600, "coordinate-transform"),
                                   (6, 90, "arc-direction"), (6, -270, "arc-center")):
            with self.subTest(index=idx, value=value):
                another = copy.deepcopy(self.native)
                another["frames"][0]["linked"]["fills"][0]["paths"][0][idx] = value
                with self.assertRaisesRegex(ValueError, reason):
                    register_pour_paths(another, self.gerber)
        another = copy.deepcopy(self.native)
        another["frames"][0]["linked"]["fills"][1]["width"] = 0.1
        with self.assertRaisesRegex(ValueError, "stroke-width"):
            register_pour_paths(another, self.gerber)

    def test_region_and_fill_ids_are_scoped_to_the_owning_frame(self):
        native = copy.deepcopy(self.native)
        frame = copy.deepcopy(native["frames"][0])
        frame["id"] = frame["linked"]["parent"] = "second-frame"
        native["frames"].append(frame)
        native["globalBottomPoured"].append({**native["globalBottomPoured"][0], "parent": frame["id"]})
        self.assertEqual(len(captured_fills(native)), 2 * len(frame["linked"]["fills"]))
        frame["net"] = "different-net"
        with self.assertRaisesRegex(ValueError, "need-one-registered-pour-net"):
            captured_fills(native)

    def test_rejects_rebound_gerber_with_changed_stroke_or_arc(self):
        for old, new, reason in ((b"G01X1016000Y139446D01*", b"G01X1016001Y139446D01*", "coordinate-transform"),
                                 (b"G02X254000Y1739646", b"G03X254000Y1739646", "arc-direction"),
                                 (b"%ADD10C,0.254*%", b"%ADD10C,0.256*%", "stroke-width")):
            with self.subTest(reason=reason):
                raw = self.gerber.replace(old, new)
                self.assertNotEqual(raw, self.gerber)
                another = copy.deepcopy(self.native)
                another["gerber"]["bottom-copperfilled.gbl"].update(sha256=sha256(raw).hexdigest(), bytes=len(raw))
                with self.assertRaisesRegex(ValueError, reason):
                    register_pour_paths(another, raw)

    def test_same_endpoints_can_describe_a_distinct_270_degree_arc(self):
        a, b = (1_000_000, 0), (0, 1_000_000)
        obj = {"startNm": a, "endNm": b, "centerNm": (1_000_000, 1_000_000),
               "clockwise": False, "fullCircle": False}
        self.assertAlmostEqual(compare_arc(a, b, 270, obj, 10)[0], 270)
        with self.assertRaisesRegex(ValueError, "arc-center"):
            compare_arc(a, b, 90, obj, 10)
        obj.update(clockwise=True)
        self.assertAlmostEqual(compare_arc(a, b, -90, obj, 10)[0], -90)


if __name__ == "__main__":
    unittest.main()
