"""Synthetic, shareable fixtures. Never require ignored training evidence."""
import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

from training.tools.analyze_audit_trace_style import analyze, segment, summarize


def line(x, y):
    return dict(kind="line", start=dict(x=0, y=0), end=dict(x=x, y=y), widthMil=6)


def audit():
    common = dict(unit="mil", boardId="board")
    copper = [
        dict(id="a", type="Line", net="D", layer=1, detail=line(-4, 4)),
        dict(id="b", type="Line", net="D", layer=2, detail=line(0, -6)),
        dict(id="c", type="Via", net="D", layer=12),
        dict(id="d", type="Via", net="", layer=12),
    ]
    geo = [dict(primitiveId=i["id"], layerId=i["layer"], net="D", type=i["type"])
           for i in copper[:3]]
    rat = dict(primitiveId="r1", net="D", startId="a", endId="b")
    rats = dict(total=1, items=[rat], hasMore=False)
    first = dict(common, bbox=dict(left=-10, right=10, top=10, bottom=-10), total=4)
    return dict(
        region=[dict(first, items=copper[:2], hasMore=True, nextCursor="b"),
                dict(first, items=copper[2:], hasMore=False)],
        nets={"D": dict(common, net="D", nativeLength=math.sqrt(32) + 6,
                       traces=dict(lines=2, vias=1, arcs=0, polylines=0),
                       geometry=dict(items=geo, total=3, hasMore=False, pageCount=2),
                       ratlineCalculation="active", ratlines=dict(rats, pageCount=1))},
        rats=[rats],
        drc=dict(common, state="failed", totalCount=1, availableCount=1,
                 failedItems=0, truncated=False, offset=0, groupsTruncated=False,
                 pages=1, violations=[dict(globalIndex="err1")]),
    )


@pytest.mark.parametrize("x,y,direction", [
    (100, 0, "horizontal"), (0.00005, -5, "vertical"), (2, -2, "diagonal45"),
    (1, 0.9, "other"), (0, 0, "zero"), (1, 1.0002, "other"),
])
def test_endpoints(x, y, direction):
    orientation, length = segment(line(x, y))
    assert orientation == direction
    assert length == pytest.approx(math.hypot(x, y))


def test_stored_decimal_boundary():
    detail = line(1015.945, 1015.9449)
    detail["start"] = dict(x=1000, y=1000)
    assert segment(detail)[0] == "diagonal45"


def test_measure(tmp_path):
    source = tmp_path / "audit.json"
    source.write_text(json.dumps(audit()), encoding="utf-8-sig")
    out = analyze(source)
    assert out["totals"] == dict(nets=1, line_count=2, via_count=2, unassigned_vias=1,
                                 ratline_count=1)
    assert out["drc"] == dict(state="failed", violations=1)
    net, = out["nets"]
    assert net["direction_counts"] == {"vertical": 1, "diagonal45": 1}
    assert net["line_layers"] == {"1": 1, "2": 1}
    assert net["via_count"] == 1
    assert net["line_length_mm"] == pytest.approx((math.sqrt(32) + 6) * 0.0254)
    assert "switches" not in net


@pytest.mark.parametrize("path,value", [
    ("region.1.hasMore", True), ("region.0.nextCursor", "stale"),
    ("region.1.boardId", "old"), ("region.1.unit", "mm"), ("region.0.total", 5),
    ("region.1.items.1.id", "a"), ("region.0.items.0.detail.end.x", float("nan")),
    ("region.0.items.0.detail.widthMil", False), ("region.0.items.0.net", ""),
    ("nets.D.geometry.hasMore", True), ("nets.D.geometry.items.0.layerId", 2),
    ("nets.D.geometry.items.1.primitiveId", "other"), ("nets.D.nativeLength", 5),
    ("nets.D.traces.arcs", 1), ("nets.D.traces.vias", 0), ("nets.D.traces.lines", 0),
    ("nets.D.ratlineCalculation", "disabled"), ("nets.D.ratlines.hasMore", True),
    ("rats.0.total", 0), ("drc.truncated", True), ("drc.availableCount", 0),
    ("drc.state", "passed"), ("drc.failedItems", 1), ("drc.groupsTruncated", True),
    ("drc.boardId", "old"), ("drc.violations", []),
])
def test_incomplete_or_conflicting_input(path, value):
    data = json.loads(json.dumps(audit()))
    obj = data
    *keys, field = path.split(".")
    for key in keys:
        obj = obj[int(key) if isinstance(obj, list) else key]
    obj[field] = value
    with pytest.raises(ValueError):
        summarize(data)


def test_cli_refuses_missing_endpoints_and_overwrite(tmp_path):
    script = Path(__file__).resolve().parents[1] / "training/tools/analyze_audit_trace_style.py"
    source, output = tmp_path / "data.json", tmp_path / "out.json"
    cmd = [sys.executable, str(script), str(source), "--output", str(output)]
    obj = audit()
    del obj["region"][0]["items"][0]["detail"]["end"]
    source.write_text(json.dumps(obj))
    result = subprocess.run(cmd, capture_output=True)
    assert result.returncode != 0 and not output.exists()
    source.write_text(json.dumps(audit()))
    subprocess.run(cmd, check=True)
    assert json.loads(output.read_text())["rats"] == 1
    output.write_text("protected")
    assert subprocess.run(cmd, capture_output=True).returncode != 0
    assert output.read_text() == "protected"
