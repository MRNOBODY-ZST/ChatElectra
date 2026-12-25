"""Synthetic cases only. Run with unittest under both python -B and python -B -O."""
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".agents/skills/review-manufacturing-outputs/scripts"))
try:
    import drill_trace as screen
finally:
    sys.path.pop(0)


def line(**values):
    return {"id": "t", "layer": "top", "start": [-0.1, 0], "end": [0.2, 0],
            "width": 0.2, "net": "N", **values}


def drill(**values):
    return {"id": "h", "pointMm": [0, 0], "diameterMm": 1, "plating": "PTH", **values}


def case(**values):
    return {"traceUnit": "mm", "toleranceMm": 0, "traces": [line()],
            "throughHolesMm": [drill()], **values}


class DrillTraceTests(unittest.TestCase):
    def test_two_to_zero_and_partial_survivor(self):
        rows = [line(id="a", layer="bottom"), line(id="b", layer="bottom", end=[0, 0.3]),
                line(id="survives", layer="bottom", end=[0.45, 0])]
        for lines, expected in ((rows, ["a", "b"]), (rows[2:], [])):
            result = screen.analyze(case(traces=lines))
            self.assertEqual([r["traceId"] for r in result["candidates"]], expected)
            self.assertEqual(result["boundary"], [])
            self.assertEqual(result["candidateTraceCount"], len(expected))
            self.assertTrue(result["readOnly"])

    def test_net_is_evidence_not_a_filter(self):
        rows = [line(), line(id="b", layer="bottom", net="n"), line(id="u", net=None)]
        hits = screen.analyze(case(traces=rows, throughHolesMm=[drill(net="N")]))["candidates"]
        self.assertEqual([(r["netRelation"], r["layer"]) for r in hits],
                         [("same", "top"), ("different", "bottom"), ("unknown", "top")])
        hit, = screen.analyze(case(throughHolesMm=[drill(plating="NPTH", tool=1)]))["candidates"]
        self.assertEqual(hit["netRelation"], "unknown")

    def test_contained_in_centerline_only(self):
        # Both centerline endpoints inside. Each round cap must count in the test.
        for x, y in ((0.49, 0), (0.31, 0.31)):
            for a, b in (([x, y], [0, 0]), ([0, 0], [x, y])):
                out = screen.analyze(case(traces=[line(start=a, end=b)]))
                self.assertFalse(out["candidates"] or out["boundary"])

    def test_internal_tangency_and_tolerance_limits(self):
        for x, tol, expected in (
                ("0.399999999999", 0, (1, 0)), ("0.4", 0, (0, 1)),
                ("0.400000000001", 0, (0, 0)), ("0.39", 0.01, (0, 1)),
                ("0.41", 0.01, (0, 1)), ("0.410000000001", 0.01, (0, 0)),
                ("0.389999999999", 0.01, (1, 0))):
            with self.subTest(end=x, tolerance=tol):
                out = screen.analyze(case(traces=[line(end=[Decimal(x), 0])], toleranceMm=tol))
                self.assertEqual((out["candidateTraceCount"], out["boundaryTraceCount"]), expected)

    def test_external_tangency_is_not_containment(self):
        out = screen.analyze(case(traces=[line(start=[0.6, 0], end=[1.1, 0])]))
        self.assertFalse(out["candidates"] or out["boundary"])

    def test_dot_and_signed_radius(self):
        for width, tol, expected in ((0.9, 0, "candidates"), (1, 0, "boundary"),
                                     (1.02, 0.01, "boundary"), (1.02, 0, None)):
            out = screen.analyze(case(traces=[line(start=[0, 0], end=[0, 0], width=width)],
                                      toleranceMm=tol))
            if expected:
                hit, = out[expected]
                self.assertTrue(hit["zeroLength"])
                self.assertAlmostEqual(hit["marginMmEstimate"], (1-width)/2)
            else:
                self.assertFalse(out["candidates"] or out["boundary"])

    def test_slot_caps_sides_and_reversal(self):
        for start, end in (([-1, -1], [1, 1]), ([1, 1], [-1, -1])):
            out = screen.analyze(case(
                traces=[line(id="fits", start=[-1.1, -1.1], end=[0.5, 0.9]),
                        line(id="side", start=[0.3, -0.3]),
                        line(id="cap", end=[1.3, 1.3]), line(id="touch", end=[1.24, 1.32])],
                throughHolesMm=[drill(pointMm=start, endMm=end)]))
            self.assertEqual([v["traceId"] for v in out["candidates"]], ["fits"])
            self.assertEqual([v["traceId"] for v in out["boundary"]], ["touch"])

    def test_exact_oblique_slot_tangent(self):
        # Normal (-4/5,3/5) times 0.4 at the slot midpoint.
        hit, = screen.analyze(case(traces=[line(start=[1.5, 2], end=[1.18, 2.24])],
                                    throughHolesMm=[drill(endMm=[3, 4])]))["boundary"]
        self.assertEqual(hit["marginMmEstimate"], 0)

    def test_units_are_explicit(self):
        a = screen.analyze(case(traces=[line(start=[0, 0], end=[0, 0.254], width=0.127)]))
        b = screen.analyze(case(traces=[line(start=[0, 0], end=[0, 10], width=5)], traceUnit="mil"))
        self.assertEqual(a, b)
        self.assertAlmostEqual(b["candidates"][0]["marginMmEstimate"], 0.1825)

    def test_unknown_and_empty_are_distinct(self):
        self.assertEqual(screen.analyze(case(throughHolesMm=[]))["status"], "analyzed")
        self.assertEqual(screen.analyze(case(throughHolesMm=None))["status"], "incomplete")
        out = screen.analyze(case(unknownHoleIds=["unavailable"]))
        self.assertEqual((out["status"], out["candidateTraceCount"]), ("incomplete", 1))

    def test_no_union_and_no_double_counting(self):
        pair = [drill(pointMm=[-0.2, 0]), drill(id="h2", pointMm=[0.2, 0])]
        out = screen.analyze(case(traces=[line(start=[-0.4, 0], end=[0.4, 0])], throughHolesMm=pair))
        self.assertFalse(out["candidates"] or out["boundary"])
        out = screen.analyze(case(traces=[line(end=[0.1, 0])], throughHolesMm=pair))
        self.assertEqual((len(out["candidates"]), out["candidateTraceCount"]), (2, 1))

    def test_documentation_fixture(self):
        doc = ROOT / ".agents/skills/review-manufacturing-outputs/references/drill-trace.md"
        example = json.loads(doc.read_text("utf-8").split("```json", 1)[1].split("```", 1)[0])
        result = screen.analyze(example)
        self.assertEqual([p["traceId"] for p in result["candidates"]], ["a", "b"])
        example["traces"] = example["traces"][2:]
        self.assertEqual(screen.analyze(example)["candidateTraceCount"], 0)

    def test_main_inventory_with_g85(self):
        from importlib.util import module_from_spec, spec_from_file_location
        spec = spec_from_file_location("drill_excellon", ROOT / "evaluation/drill_excellon.py")
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        source = (b"M48\n;Layer: PTH_Through\n;TYPE=PLATED\nMETRIC,LZ,0000.00000\nT01C1.00000\n%\nG90\nG05\nT01\n"
                  b"X0.0Y0.0G85X1.0Y0.0\nM30\n")
        rows = module.read_drills(source, "Drill_PTH_Through.DRL")["rows"]
        self.assertEqual(screen.analyze(case(throughHolesMm=rows))["candidateTraceCount"], 1)

    def test_bad_inputs_fail_closed(self):
        missing = case()
        del missing["throughHolesMm"]
        for obj in [None, missing, case(traceUnit="in"), case(toleranceMm=-1), case(traces=[]),
                    case(traceUnit=["mm"]), case(unknownHoleIds=["h"]), case(unknownHoleIds=["x", "x"]),
                    case(throughHolesMm=[drill(), drill()]), case(traces=[line(), line()]), case(foo=1),
                    *[case(traces=[row]) for row in (
                        line(id=""), line(id="x\ny"), line(id="a"*161), line(layer="inner1"), line(net=" "), line(shape="arc"),
                        line(width=True), line(width=0), line(width=float("nan")), line(end=[0, 0, 1]),
                        line(width=Decimal("1e-13")), line(width=Decimal("1e200")), line(start=["1", 2]))],
                    *[case(throughHolesMm=[row]) for row in (
                        None, drill(plating="blind"), drill(endMm=[0, 0]), drill(diameterMm=0),
                        drill(pointMm=[0, 1000001]), drill(tool=False), drill(depthMm=0.1))]]:
            with self.subTest(obj=obj), self.assertRaises(ValueError):
                screen.analyze(obj)

    def test_resource_guards_do_not_return_partial_results(self):
        with patch.object(screen, "MAX_PAIRS_REPORTED", 1), self.assertRaises(ValueError):
            screen.analyze(case(traces=[line(), line(id="second")]))
        with patch("pour_contours.MAX_WORK", 1), self.assertRaises(ValueError):
            screen.analyze(case(traces=[line(), line(id="second")]))

    def test_cli_status_optimized_and_read_only(self):
        command = [sys.executable, "-B", "-O", screen.__file__]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "input.json"
            for raw, code, status in (
                    (json.dumps(case(throughHolesMm=[])), 0, "analyzed"),
                    (json.dumps(case()), 1, "analyzed"),
                    (json.dumps(case(toleranceMm=0.2)), 1, "analyzed"),
                    (json.dumps(case(throughHolesMm=None)), 3, "incomplete"),
                    (json.dumps(case(unknownHoleIds=["u"])), 3, "incomplete"),
                    (json.dumps(case(toleranceMm=float("nan"))), 2, "invalid-input"),
                    ('{"a":1,"a":2}', 2, "invalid-input"), ('{"x":1e9999999999999999999999}', 2, "invalid-input"),
                    ("not JSON", 2, "invalid-input")):
                with self.subTest(raw=raw):
                    path.write_bytes(raw.encode("utf-8"))
                    run = subprocess.run([*command, path], capture_output=True, text=True)
                    self.assertEqual(run.returncode, code, run.stderr)
                    self.assertEqual(json.loads(run.stdout)["status"], status)
                    self.assertEqual(path.read_bytes(), raw.encode("utf-8"))
                    self.assertEqual(list(path.parent.iterdir()), [path])


if __name__ == "__main__":
    unittest.main()
