import unittest

from preview_gap_pour import native_candidate_bounds


class NativeCandidateClearance(unittest.TestCase):
    def test_two_axis_anchor_rounding_and_radius_are_outward(self):
        # The first end is displaced by (2.54,2.54) nm, the other by (2.54,0).
        # A 2.54 nm difference in width is 1.27 nm of radial displacement.
        result = {"gap":{"start":[0.0001,0.0001],"end":[1.0001,1],"widthMil":1.0001},
                  "projectedCandidate":{"startNm":[0,0],"endNm":[25400,25400],"diameterNm":25400},
                  "lowerNm":10.5,"upperNm":12.5}
        observed = native_candidate_bounds(result)
        self.assertEqual(observed["maxEndpointDisplacementUpperNm"],4)
        self.assertEqual(observed["radiusDifferenceUpperNm"],2)
        self.assertEqual((observed["lowerNm"],observed["upperNm"]),(4.5,18.5))
        result["lowerNm"] = 1.5
        self.assertEqual(native_candidate_bounds(result)["lowerNm"],0)

    def test_exact_native_and_gerber_geometry_preserves_clearance(self):
        observed = native_candidate_bounds({"gap":{"start":[0,0],"end":[1,1],"widthMil":5},
            "projectedCandidate":{"startNm":[0,0],"endNm":[25400,25400],"diameterNm":127000},
            "lowerNm":0.5,"upperNm":2.5})
        self.assertEqual((observed["lowerNm"],observed["upperNm"]),(0.5,2.5))
