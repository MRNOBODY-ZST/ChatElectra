"""Small artificial CAM graphs, without board or customer data."""

from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

HAS_CAM = find_spec("gerbonara") and find_spec("shapely")
if HAS_CAM:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] /
                           ".agents/skills/review-manufacturing-outputs/scripts"))
    from barrel_paths import audit, classify, main


STAMP = "EasyEDA Pro v4.1.128, 2026-01-02 03:04:05"


def copper(side, pad=1, track=True, second=False, width="0.20"):
    path = ("G04 Track Start*\nG54D12*\nG01X100000Y100000D02*\n"
            "G01X300000Y100000D01*\nG04 Track End*\n") if track else ""
    extra = "G01X300000Y100000D03*\n" if second else ""
    return f"""G04 Layer: {side}Layer*
G04 {STAMP}*
G04 Scale: 100 percent, Rotated: No, Reflected: No*
G04 Layer Configs: 1,2,3,4,5,6,7,8,9,10,11,13,14,56*
%FSLAX45Y45*%
%MOMM*%
%ADD10C,0.6*%
%ADD11C,0.50*%
%ADD12C,{width}*%
G75*
G04 Pad Start*
G54D10*
G01X{pad}00000Y100000D03*
G04 Pad End*
G04 Via Start*
G54D11*
G01X200000Y100000D03*
{extra}G04 Via End*
{path}M02*
"""


def drill(role, points="X2.0Y1.0", diameter="0.25"):
    plating = "NON_PLATED" if role.startswith("N") else "PLATED"
    return f""";TYPE={plating}
;Layer: {role}
;{STAMP}
M48
METRIC,LZ,0000.00000
T01C{diameter}
%
G05
G90
T01
{points}
M30
"""


@unittest.skipUnless(HAS_CAM, "requires gerbonara and shapely")
class BarrelTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "plot.zip"

    def package(self, top=None, bottom=None, primary=None, via=None, npth=None, extra=None):
        with ZipFile(self.file, "w") as out:
            out.writestr("Gerber_TopLayer.GTL", top or copper("Top"))
            out.writestr("Gerber_BottomLayer.GBL", bottom or copper("Bottom"))
            out.writestr("Drill_PTH_Through.DRL", primary or drill("PTH_Through"))
            out.writestr("Drill_PTH_Through_Via.DRL", via or drill("PTH_Through_Via"))
            if npth is not False:
                out.writestr("Drill_NPTH_Through.DRL", npth or drill("NPTH_Through", "X5.0Y4.0"))
            if extra:
                out.writestr(extra, copper("Top"))
        return self.file

    def test_sole_barrel_separates_faces(self):
        report = audit(self.package())
        self.assertEqual(report["totals"], {"pad-split": 1})
        self.assertEqual(report["drills"]["physical_count"], 2)
        self.assertEqual(report["vias"][0]["split_pad_flashes"], [1, 1])
        self.assertEqual(report["vias"][0]["center_mm"], [2, 1])

    def test_annulus_is_not_a_component_pad(self):
        row = audit(self.package(bottom=copper("Bottom", track=False)))["vias"][0]
        self.assertEqual(row["status"], "padless-side")
        self.assertEqual(row["split_pad_flashes"], [1, 0])

    def test_both_padless(self):
        row = audit(self.package(copper("Top", track=False), copper("Bottom", track=False)))
        self.assertEqual(row["vias"][0]["split_pad_flashes"], [0, 0])

    def test_parallel_barrels_remain_separate(self):
        points = "X2.0Y1.0\nX3.0Y1.0"
        report = audit(self.package(copper("Top", second=True), copper("Bottom", second=True),
                                    drill("PTH_Through", points), drill("PTH_Through_Via", points)))
        self.assertEqual(report["totals"], {"alternate-barrel-path": 2})

    def test_non_via_plated_barrel_can_bypass(self):
        report = audit(self.package(primary=drill("PTH_Through", "X2.0Y1.0\nX1.0Y1.0")))
        self.assertEqual(report["totals"], {"alternate-barrel-path": 1})

    def test_nonplated_hole_cuts_track(self):
        report = audit(self.package(bottom=copper("Bottom", pad=3),
                                    npth=drill("NPTH_Through", "X1.5Y1.0", "0.3")))
        self.assertEqual(report["vias"][0]["split_pad_flashes"], [0, 1])

    def test_slot_opens_one_face(self):
        slot = drill("NPTH_Through", "X1.5Y0.8G85X1.5Y1.2", "0.1")
        report = audit(self.package(bottom=copper("Bottom", pad=3), npth=slot))
        self.assertEqual(report["drills"]["slots"], 1)
        self.assertEqual(report["vias"][0]["split_pad_flashes"], [0, 1])

    def test_every_small_bipartite_graph(self):
        # 3 x 2 islands, plus the option of a second barrel at the first pair.
        import itertools

        pairs = [(i, j) for i in range(3) for j in (3, 4)] + [(0, 3)]
        for mask in range(1, 1 << len(pairs)):
            edges = {k: p for k, p in enumerate(pairs) if mask & 1 << k}
            for pads in ([], [0], [1, 4], [0, 1, 2, 3, 4]):
                rows = classify(edges, dict.fromkeys(pads, 1), edges)
                for missing, (a, b) in edges.items():
                    # Rebuild the equivalence classes independently by transitive closure.
                    reach = {(i, i) for i in range(5)}
                    for idx, (u, v) in edges.items():
                        if idx != missing:
                            reach.update(((u, v), (v, u)))
                    for k in range(5):
                        reach.update((u, v) for u, v in itertools.product(range(5), repeat=2)
                                     if (u, k) in reach and (k, v) in reach)
                    if (a, b) in reach:
                        self.assertEqual(rows[missing]["status"], "alternate-barrel-path")
                    else:
                        counts = [sum((v, q) in reach for q in pads) for v in (a, b)]
                        self.assertEqual(rows[missing]["split_pad_flashes"], counts)

    def test_neck_smaller_than_numerical_band(self):
        report = audit(self.package(top=copper("Top", width="0.00030")))
        self.assertEqual(report["totals"], {"sensitive": 1})

    def test_multigraph_uses_only_affected_component(self):
        edges = {1: (0, 1), 2: (2, 1), 3: (2, 3), 4: (0, 3), 5: (0, 5), 6: (6, 7)}
        rows = classify(edges, {3: 2, 5: 1, 6: 6}, edges)
        self.assertEqual(rows[5]["status"], "pad-split")
        self.assertEqual(rows[5]["split_pad_flashes"], [2, 1])
        self.assertEqual(rows[6]["split_pad_flashes"], [6, 0])
        self.assertEqual(rows[1]["component_pad_flashes"], 3)

    def test_missing_drill_is_not_zero(self):
        with self.assertRaises(ValueError):
            audit(self.package(npth=False))
        self.assertEqual(audit(self.file, no_npth=True)["drills"]["physical_count"], 1)
        with self.assertRaises(ValueError):
            audit(self.package(), no_npth=True)

    def test_unregistered_or_overlapping_holes(self):
        for change in ({"via": drill("PTH_Through_Via", "X2.1Y1.0")},
                       {"primary": drill("PTH_Through", diameter="0.26")},
                       {"primary": drill("PTH_Through", "X2.0Y1.0\nX3.0Y4.0")},
                       {"npth": drill("NPTH_Through", "X2.01Y1.0")},
                       {"via": drill("PTH_Through_Via").replace(STAMP, STAMP[:-1]+"6")}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                audit(self.package(**change))

    def test_unknown_polarity_group_or_version(self):
        source = copper("Top")
        for a, b in (("G75*", "%LPC*%\nG75*"), ("TopLayer", "BottomLayer"),
                     ("Pad Start", "Via Start"), ("Via End", "Other End"),
                     ("Via Start", "Via Start*\nG36"), ("100 percent", "90 percent"),
                     ("11,13", "11,15,13"), ("v4.1.128", "v4.1.999"),
                     ("X200000", "X200001"), ("0.50", "0.25"), ("MOMM", "MOIN")):
            with self.subTest(a=a), self.assertRaises(ValueError):
                audit(self.package(top=source.replace(a, b)))

    def test_reject_additional_layer(self):
        for name in ("other.GTL", "Gerber_InnerLayer1.G1", "misc.gbr", "copper.GBL"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                audit(self.package(extra=name))

    def test_cli(self):
        capture = io.StringIO()
        with redirect_stdout(capture):
            main([str(self.package())])
        self.assertEqual(json.loads(capture.getvalue())["totals"], {"pad-split": 1})
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            main([str(self.package(npth=False))])
        self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
