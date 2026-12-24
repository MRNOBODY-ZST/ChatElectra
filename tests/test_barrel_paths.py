"""Small artificial CAM graphs, without board or customer data."""

from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
import hashlib
import io
import math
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
    import copper_projection as cp
    from shapely import Polygon, box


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

    def test_rotated_rectangle_pad_barrel(self):
        top = copper("Top").replace(
            "%ADD10C,0.6*%", "%AMRect*21,1,$1,$2,0,0,$3*%\n%ADD10Rect,0.7X0.3X135.0*%")
        report = audit(self.package(top=top))
        self.assertEqual(report["totals"], {"pad-split": 1})
        self.assertEqual(report["vias"][0]["split_pad_flashes"], [1, 1])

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

    def seeds(self):
        return {"sha256": hashlib.sha256(self.file.read_bytes()).hexdigest(),
                "reference": {"side": "bottom", "point_mm": [1, 1]},
                "signals": {"A": {"side": "top", "point_mm": [1, 1]}}}

    def test_signal_covered_edge_and_shift(self):
        self.package(top=copper("Top", track=False))
        report = cp.audit(self.file, self.seeds(), [.05])
        self.assertEqual(set(report["signals"]["A"]), {"top"})
        row = report["signals"]["A"]["top"]
        self.assertEqual(row["status"], "boundary-review")
        self.assertAlmostEqual(row["missing_mm2"], 0)
        self.assertIn("covers_predicate", row)
        self.assertEqual(row["margin_mm"], 0)
        self.assertGreater(row["samples"][0]["worst_sample_pct"], 0)

    def test_cross_layer_signal_keeps_both_rings(self):
        points = "X2.0Y1.0\nX3.0Y1.0"
        self.package(copper("Top", track=False, second=True),
                     copper("Bottom", track=False, second=True),
                     drill("PTH_Through", points), drill("PTH_Through_Via", points))
        data = self.seeds()
        data["reference"]["point_mm"] = [3.2, 1]
        data["signals"]["A"]["point_mm"] = [2.2, 1]
        result = cp.audit(self.file, data)
        self.assertEqual(result["reference_islands"], 2)
        self.assertEqual(set(result["signals"]["A"]), {"top", "bottom"})
        for row in result["signals"]["A"].values():
            self.assertAlmostEqual(row["signal_mm2"], math.pi * (.25**2 - .125**2), places=4)
            self.assertAlmostEqual(row["missing_pct"], 100)
        data["signals"]["B"] = {"side": "bottom", "point_mm": [2.2, 1]}
        with self.assertRaisesRegex(ValueError, "repeats"):
            cp.audit(self.file, data)

    def test_cross_connected_seeds_rejected(self):
        self.package()
        with self.assertRaisesRegex(ValueError, "connected"):
            cp.audit(self.file, self.seeds())

    def test_absent_opposite_reference(self):
        self.package(top=copper("Top", track=False), bottom=copper("Bottom", track=False))
        data = self.seeds()
        data["signals"]["A"]["point_mm"] = [2.2, 1]
        with self.assertRaisesRegex(ValueError, "no copper"):
            cp.audit(self.file, data)

    def test_hash_mismatch(self):
        self.package()
        with self.assertRaisesRegex(ValueError, "hash"):
            cp.audit(self.file, dict(self.seeds(), sha256="0"*64))

    def test_boundary_hole_invalid_coordinate(self):
        self.package(top=copper("Top", track=False))
        for xy in ([1.3, 1], [2, 1], [1.29999, 1], [1, 1, 1], [1, "1"],
                   [True, 1], [1, math.inf], [math.nan, 1]):
            data = self.seeds()
            data["signals"]["A"]["point_mm"] = xy
            with self.subTest(xy=xy), self.assertRaises(ValueError):
                cp.audit(self.file, data)

    def test_inset_sensitive_copper(self):
        self.package(top=copper("Top", width="0.0003"))
        with self.assertRaisesRegex(ValueError, "splits|disappears"):
            cp.audit(self.file, self.seeds())

    def test_numerical_band(self):
        signal = box(0, 0, 1, 1)
        for gap, status in ((.001, "inside"), (0, "boundary-review"), (-.0001, "boundary-review"),
                            (.0001, "boundary-review"), (-.001, "gap")):
            row = cp.measure(signal, box(-1, -1, 1+gap, 2), [])
            self.assertEqual(row["status"], status)
            self.assertAlmostEqual(row["missing_mm2"], max(0, -gap))

    def test_closed_form_translation(self):
        for gap in (0, .01, .1, .5):
            for offset in (.001, .05, .1, .6, 1.5):
                row = cp.measure(box(0, 0, 1, 1), box(-2, -2, 1+gap, 3), [offset], 4)
                self.assertAlmostEqual(row["margin_mm"], gap)
                result = row["samples"][0]
                self.assertAlmostEqual(result["worst_sample_pct"],
                                       100 * min(1, max(0, offset - gap)))
                for a in result["missing_mm2_by_direction"][1:]:
                    self.assertAlmostEqual(a, 0)

    def test_distinct_axes(self):
        row = cp.measure(box(0, 0, 1, 1), box(-1, -1, 2, 1), [.2], 16)
        self.assertAlmostEqual(row["samples"][0]["worst_sample_deg"], 90)
        self.assertAlmostEqual(row["samples"][0]["worst_sample_pct"], 20)

    def test_hole_inside_signal(self):
        ref = box(-2, -2, 2, 2) - box(.5, .5, .6, .6)
        r = cp.measure(box(0, 0, 1, 1), ref, [])
        self.assertFalse(r["covers_predicate"])
        self.assertAlmostEqual(r["missing_mm2"], .01)
        self.assertAlmostEqual(r["missing_pct"], 1)
        self.assertEqual(r["margin_mm"], 0)

    def test_gap_includes_pad(self):
        signal = box(.1, .45, 1, .55) | box(.8, .2, 1.2, .8)
        r = cp.measure(signal, box(0, .4, 1.3, .6), [.01])
        self.assertAlmostEqual(r["missing_mm2"], .16)
        self.assertEqual(r["status"], "gap")

    def test_measure_invalid(self):
        s = box(0, 0, 1, 1)
        for x in (s.boundary, s-s, Polygon([(0, 0), (1, 1), (0, 1), (1, 0)])):
            with self.assertRaises(ValueError):
                cp.measure(x, s, [])
        for args in (([0],), ([-.05],), ([.01, .01],), ([math.inf],),
                     ([True],), ([], 3), ([], 361), ([], 4.2), (list(range(1, 34)),)):
            with self.assertRaises(ValueError):
                cp.measure(s, s, *args)

    def test_projection_cli(self):
        self.package(top=copper("Top", track=False))
        file = self.file.with_suffix(".json")
        file.write_text(json.dumps(self.seeds()), encoding="utf8")
        capture = io.StringIO()
        with redirect_stdout(capture):
            cp.main([str(self.file), str(file), "--shift-mm", ".05", "--directions", "8"])
        report = json.loads(capture.getvalue())
        self.assertEqual(report["directions"], 8)
        self.assertEqual(report["seeds"], self.seeds())
        for bad in ('{"a":2,"a":1}', '{', '[]'):
            file.write_text(bad, encoding="utf8")
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                cp.main([str(self.file), str(file)])
            self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
