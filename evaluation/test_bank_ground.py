import unittest

from check_bank_ground import branch, check_footprints, pin_rectangle


class GroundContactTests(unittest.TestCase):
    def setUp(self):
        self.line = dict(layerId=1, width=10, locked=True, startX=2, startY=4, endX=102, endY=4)
        self.via = dict(viaType="NORMAL", locked=True, unusedInnerLayers=[],
                        centerX=102, centerY=4, holeDiameter=16, viaDiameter=36)
        self.pad = (-10, -20, 10, 20)
        self.plane = (-100, -100, 150, 150)

    def contact(self):
        return branch(self.line, self.via, self.plane, self.pad)

    def test_trace_joins_ring_in_either_direction(self):
        self.assertEqual(self.contact()["annulusMil"], 10)
        self.line["startX"], self.line["endX"] = self.line["endX"], self.line["startX"]
        self.assertEqual(self.contact()["viaToFillEdgeMarginMil"], 30)

    def test_moved_pad_or_via_without_coincident_escape(self):
        self.pad = (3, -20, 10, 20)
        self.assertIsNone(self.contact())
        self.pad = (-10, -20, 10, 20)
        self.via["centerY"] += 20
        self.assertIsNone(self.contact())

    def test_layer_exclusion_bore_and_insufficient_plane_margin(self):
        for updated in [dict(unusedInnerLayers=[15]), dict(holeDiameter=36), dict(viaType="BLIND")]:
            with self.subTest(updated=updated), self.assertRaises(ValueError):
                branch(self.line, self.via | updated, self.plane, self.pad)
        self.plane = (-100, -100, 110, 150)
        with self.assertRaisesRegex(ValueError, "annulus"):
            self.contact()

    def test_segment_limited_to_bore_fails(self):
        self.via["centerX"] = self.line["endX"] = 3
        with self.assertRaisesRegex(ValueError, "annulus"):
            self.contact()

    def test_other_component_can_drill_through_the_shared_plane(self):
        footprint = {"PAD": {"a": {"hole": None, "layerId": 1, "specialPad": []}}, "POLY": {}, "FILL": {}}
        docs = {("FOOTPRINT", "connector"): footprint}
        pcb, attrs = {"COMPONENT": {"a": {}}}, {("a", "Footprint"): "connector"}
        check_footprints(docs, pcb, attrs)
        footprint["PAD"]["extra"] = dict(hole=["ROUND", 50], layerId=12, specialPad=[])
        with self.assertRaisesRegex(ValueError, "drill"):
            check_footprints(docs, pcb, attrs)

    def test_rotated_pad_uses_copper_polygon_and_rejects_crossed_edges(self):
        pad = dict(num="2", layerId=1, hole=None, specialPad=[], padAngle=0, padOffsetX=0, padOffsetY=0,
                   defaultPad={"padType": "POLYGON", "path": [25, 10, "L", 75, 10, 75, -125, 25, -125, 25, 10]})
        footprint = {"PAD": {"ie3": pad}, "CANVAS": {"CANVAS": {"originX": 0, "originY": 0}}}
        part = dict(layerId=1, angle=90, x=1790, y=3430)
        self.assertEqual(pin_rectangle(footprint, "ie3", "2", part), (1780, 3455, 1915, 3505))
        pad["defaultPad"]["path"][3:7] = [75, -125, 75, 10]
        with self.assertRaisesRegex(ValueError, "rectangle"):
            pin_rectangle(footprint, "ie3", "2", part)
