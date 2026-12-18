import hashlib
import itertools
import json
import subprocess
import sys
import tempfile
import unittest

from test_pcb_geometry import ARCHIVE, HAS_GEOMETRY, L2A, ROOT, fixture

if HAS_GEOMETRY:
    from pcb_geometry import read_layout
    from route_audit import analyze
    from route_search import Budget, Space, bounds, find_path, length
    from route_topology import Network
    from trace_style import read_board, records


def pad(key, x, y, net="S", layer=1, width=12, height=12):
    return ["PAD", key, 0, net, layer, key, x, y, 0, None, ["RECT", width, height, 0]]


def chain(prefix, points, *, net="S", layer=1, width=6, lock=False):
    return [
        ["LINE", prefix + str(i), int(lock), net, layer, *a, *b, width]
        for i, (a, b) in enumerate(itertools.pairwise(points))
    ]


def via(key, x, y, net="S", lock=False):
    return ["VIA", key, int(lock), net, "", x, y, 10, 18]


def loop():
    return [pad("A", 0, 0), pad("B", 180, 0), *chain("l", [(0, 0), (0, 80), (180, 80), (180, 0)])]


def layout(*rows):
    with tempfile.TemporaryDirectory() as tmp:
        return read_layout(fixture(tmp, *rows), clearance=6, edge=10)


def paths(board, **options):
    result = analyze(board, nets=["S"], signals=["S"], **options)
    return result["networks"][0]["branches"]


@unittest.skipUnless(HAS_GEOMETRY, "install shapely==2.1.2 for route audits")
class DetourTests(unittest.TestCase):
    def test_archive_inventory_accounts_for_each_id_once(self):
        for f in ARCHIVE:
            with self.subTest(board=f.stem):
                _, text = read_board(f, None)
                original_lines = [r[1] for r in records(text) if r[0] == "LINE"]
                original_vias = [
                    r[1] for line in text.splitlines() if line and (r := json.loads(line))[0] == "VIA"
                ]
                inventory = analyze(read_layout(f))
                nets = inventory["networks"]
                self.assertCountEqual(
                    [i for n in nets for b in n["branches"] for i in b["ids"]], original_lines
                )
                self.assertCountEqual([v["id"] for n in nets for v in n["vias"]], original_vias)
                self.assertEqual(inventory["totals"]["lines"], len(original_lines))
                self.assertEqual(inventory["totals"]["vias"], len(original_vias))
                self.assertFalse(any("candidate" in p for n in nets for p in n["branches"]))

    def test_split_lines_and_other_layer_do_not_inflate_or_block(self):
        b = layout(*loop(), *chain("hidden", [(90, -100), (90, 100)], net="Q", layer=2))
        (row,) = paths(b)
        self.assertEqual(row["status"], "shorter-candidate")
        self.assertEqual(len(row["ids"]), 3)
        self.assertEqual(row["candidate"]["pointsMil"], [(0, 0), (180, 0)])
        self.assertAlmostEqual(row["candidate"]["savedMm"], 160 * 0.0254)
        self.assertEqual(row["candidate"]["viaDelta"], 0)
        self.assertEqual(row["trials"][0]["straightBlockers"], [])

    def test_detour_uses_actual_pad_and_board_clearance(self):
        b = layout(*loop(), pad("wall", 90, 0, "Q", 12, 30, 60))
        (row,) = paths(b)
        self.assertEqual(row["trials"][0]["straightBlockers"][0]["id"], "wall")
        c = row["candidate"]
        self.assertEqual(c["nonStandard"], 0)
        from shapely.geometry import LineString

        geom = LineString(c["pointsMil"])
        self.assertGreaterEqual(geom.distance(b.by_id["wall"].geom), 9 - 1e-7)
        self.assertGreaterEqual(geom.distance(b.outline.boundary), 13)
        self.assertGreater(geom.length, 180)
        self.assertLess(geom.length, 340)

    def test_cut_at_pad_offers_another_attachment_on_retained_island(self):
        b = layout(
            pad("A", 0, 0),
            pad("B", 200, 0),
            pad("C", 0, 40),
            *chain("l", [(0, 0), (200, 0), (200, 40), (0, 40)]),
        )
        out = paths(b)
        self.assertEqual(len(out), 2)
        moved = next(x for x in out if x["anchors"] == [["A"], ["B"]])
        self.assertEqual(moved["candidate"]["topology"], "other-tap")
        self.assertAlmostEqual(moved["candidate"]["netAfterMm"], 280 * 0.0254)
        self.assertEqual(moved["candidate"]["anchors"], [["A"], ["C"]])
        self.assertFalse(
            any(
                "candidate" in r
                for r in paths(b, budget=Budget(attachments=1))
                if r["anchors"] == [["A"], ["B"]]
            )
        )

    def test_no_cut_if_mid_segment_t_or_pad_would_be_lost(self):
        for extra in [[pad("C", 90, 80)], [pad("C", 90, 120), *chain("t", [(90, 80), (90, 120)])]]:
            b = layout(*loop(), *extra)
            row = next(x for x in paths(b) if "l0" in x["ids"])
            self.assertEqual(row["status"], "ambiguous-cut")
            self.assertNotIn("candidate", row)

    def test_locked_mixed_unconfirmed_incomplete_and_disconnected(self):
        for label, change in [
            ("locked", lambda rows: rows[2].__setitem__(2, 1)),
            ("mixed-width", lambda rows: rows[2].__setitem__(9, 8)),
            ("incomplete-model", lambda rows: rows.append(["ARC", "arc", 0, "Q", 1])),
            ("disconnected-explicit-copper", lambda rows: rows.append(pad("C", 150, 110))),
        ]:
            rows = loop()
            change(rows)
            self.assertEqual(paths(layout(*rows))[0]["status"], label)
        b = layout(*loop())
        self.assertEqual(analyze(b)["networks"][0]["guard"], "role-unconfirmed")
        self.assertEqual(analyze(b, special=["S"])["networks"][0]["guard"], "protected-net")
        for options in [{"nets": ["wrong"]}, {"signals": ["S"], "special": ["S"]}]:
            with self.assertRaises(ValueError):
                analyze(b, **options)
        for args in [{"states": 0}, {"grid": float("nan")}, {"min_saving": -1}, {"long_mm": float("inf")}]:
            with self.assertRaises(ValueError):
                Budget(**args)

    def test_grid_exhaustion_and_closed_channel_stay_inconclusive(self):
        b = layout(*loop(), pad("wall", 90, 0, "Q", 12, 30, 60))
        self.assertEqual(paths(b, budget=Budget(states=1))[0]["status"], "budget-exhausted")
        space = Space(b, "S", 1, 6, bounds([(0, 0), (180, 0)], 15), ["l0", "l1", "l2"], [(0, 0), (180, 0)])
        self.assertEqual(find_path(space, (0, 0), (180, 0), Budget())[1], "no-grid-path")
        self.assertEqual(paths(b, budget=Budget(min_saving=8))[0]["status"], "below-threshold")

    def test_cut_at_junction_and_reject_crossing_kept_trace(self):
        b = layout(
            pad("A", 0, 0),
            pad("B", 200, 0),
            pad("C", 90, 40),
            *chain("l", [(0, 0), (90, 0), (200, 0)]),
            *chain("j", [(90, 0), (90, 40)]),
        )
        n = Network(b, "S")
        self.assertEqual(len(n.branches), 3)
        self.assertEqual(sum(t.span for t in n.branches), 240)
        self.assertTrue(all(p["status"] == "below-threshold" for p in paths(b)))

    def test_exact_off_grid_end_and_thin_crossing_between_nodes(self):
        b = layout(*loop(), *chain("block", [(72, -5), (72, 12)], net="Q", width=1, lock=True))
        a, c = (0.0, 0.0), (180.25, 0.125)
        s = Space(b, "S", 1, 6, bounds([a, c], 70), ["l0", "l1", "l2"], (a, c))
        route, kind, _ = find_path(s, a, c, Budget(grid=30))
        self.assertEqual(kind, "grid")
        self.assertEqual((route[0], route[-1]), (a, c))
        self.assertGreater(length(route), 181)
        self.assertFalse(s.blockers(route))

    def test_saved_l2a_full_cli_is_read_only_and_compares_style(self):
        sha = hashlib.sha256(L2A.read_bytes()).digest()
        script = ROOT / ".agents/skills/pcb-routing-style/scripts/route_audit.py"
        data = subprocess.check_output([sys.executable, str(script), str(L2A), "--signal-net", "RXD"])
        j = json.loads(data)
        self.assertEqual(j["totals"]["lines"], 162)
        n = next(n for n in j["networks"] if n["net"] == "RXD")
        self.assertEqual(n["padCount"], 4)
        self.assertEqual(len(n["branches"]), 3)
        self.assertAlmostEqual(n["totalMm"], 25.49655, places=4)
        row = max(n["branches"], key=lambda x: x["lengthMm"])
        self.assertAlmostEqual(row["lengthMm"], 16.697445, places=5)
        self.assertEqual(row["anchors"], [["U1.25"], ["U4.3"]])
        c = row["candidate"]
        self.assertGreater(c["savedMm"], 1)
        self.assertGreater(c["longCount"], 0)
        self.assertEqual(c["shortCorners"]["longCount"], 0)
        self.assertGreater(c["shortCorners"]["savedMm"], 0.5)
        self.assertEqual(sha, hashlib.sha256(L2A.read_bytes()).digest())

    def test_markdown_cli_flags_partial_input_and_unconfirmed_roles(self):
        script = ROOT / ".agents/skills/pcb-routing-style/scripts/route_audit.py"

        def call(*args):
            return subprocess.run(
                [sys.executable, str(script), *map(str, args), "--format", "markdown"],
                capture_output=True,
                encoding="utf-8",
                check=False,
            )

        report = call(L2A, "--net", "RX_L", "--signal-net", "RX_L", "--neighbor-net", "RXD")
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn("e317", report.stdout)
        self.assertIn("1.270 mm", report.stdout)
        self.assertIn("12000", report.stdout)
        self.assertIn("（短转角）", report.stdout)
        self.assertIn("-0.338", report.stdout)
        self.assertIn("+0.703", report.stdout)
        self.assertIn("e70, e72", report.stdout)
        self.assertNotIn("e64, e67", report.stdout)
        inventory = call(L2A)
        self.assertIn("--signal-net", inventory.stdout)
        self.assertNotIn("## 候选比较", inventory.stdout)
        with tempfile.TemporaryDirectory() as tmp:
            partial = call(fixture(tmp, *loop()), "--signal-net", "S")
            self.assertNotEqual(partial.returncode, 0)
            self.assertIn("missing-clearance-or-edge-rule", partial.stdout)
            self.assertNotIn("## 候选比较", partial.stdout)
