"""Synthetic LCEDA snapshots and registered geometry only."""
import hashlib
import json

import pytest

sh = pytest.importorskip("shapely", minversion="2.0")
from training.tools.measure_reference_gaps import main, measure, run, screen


def line(a, b):
    return sh.LineString([a, b])


def test_clips_holes_and_merges_through_an_unordered_bend():
    plane = sh.box(-1, -2, 8, 8) - sh.box(1, -1, 6, 2) - sh.box(2, 3, 5, 4)
    m = measure([line((4, 5), (4, 0)), line((0, 0), (4, 0))], plane)
    assert m["line_mm"] == 9
    assert m["chains"] == 1
    assert m["gap_count"] == 2
    assert m["missing_mm"] == 6
    assert m["longest_mm"] == 5
    assert (4, 0) in m["longest_path_mm"]


def test_branch_break_is_preserved_if_third_arm_has_reference():
    plane = sh.Polygon([(0, 0), (-1, 2), (1, 2)])
    tracks = [line((-2, 0), (3, 0)), line((0, 0), (0, 1))]
    assert measure(tracks, plane)["longest_mm"] == 3
    assert measure(tracks[:1], plane)["longest_mm"] == 5


def test_boundary_contact_and_full_coverage_are_separate():
    plane = sh.box(-1, 0, 3, 1)
    r = measure([line((0, 0), (2, 0))], plane)
    assert r["on_boundary_mm"] == 2 and r["longest_path_mm"] == []
    assert r["gap_count"] == r["longest_mm"] == r["missing_mm"] == 0
    assert measure([line((0, .5), (2, .5))], plane)["on_boundary_mm"] == 0


@pytest.mark.parametrize("tracks", [
    [], [line((0, 0), (0, 0))], [line((0, 0), (3, 0)), line((5, 0), (2, 0))],
    [line((0, 0), (1, 0)), line((1, 0), (0, 1)), line((0, 1), (0, 0))],
    [line((0, 0, 0), (1, 2, 0))], [sh.LineString([(0, 0), (3, 0), (4, 2)])]
])
def test_ambiguous_line_input(tracks):
    with pytest.raises(ValueError):
        measure(tracks, sh.box(1, 1, 2, 2))


@pytest.fixture
def snapshot():
    common = dict(unit="mil", boardId="demo")
    layers = [dict(id=1), dict(id=2)]
    counts = dict(copperLayers=2, tracks=2, nets=2, vias=0)
    board = dict(initial=dict(common, counts=counts, copperLayers=layers))
    empty = dict(items=[], total=0, hasMore=False)
    items = [dict(id="r", net="GND", type="Pour", layer=2)]
    for k in (1, 2):
        detail = dict(kind="line", start=dict(x=100*k, y=-50),
                      end=dict(x=100*k+100, y=-50), widthMil=6)
        items.append(dict(id=str(k), net="D", type="Line", layer=k, detail=detail))
    region = [dict(common, bbox={}, items=items, total=3, hasMore=False)]
    nets = {}
    for net, count in (("GND", 0), ("D", 2)):
        group = [dict(net=net, layerId=x["layer"], primitiveId=x["id"], type=x["type"])
                 for x in items if x["net"] == net]
        nets[net] = dict(common, net=net, traces=dict(arcs=0, polylines=0, lines=count, vias=0),
                         ratlineCalculation="active", nativeLength=count*100, ratlines=empty,
                         geometry=dict(total=len(group), items=group, hasMore=False))
    drc = dict(common, truncated=False, groupsTruncated=False, offset=0, pages=1, totalCount=0,
               availableCount=0, failedItems=0, violations=[], state="passed")
    audit = dict(region=region, nets=nets, rats=[empty], drc=drc)
    # x = 0..2.54 top, x = 2.54..5.08 bottom. A change of face must split the gap.
    ref = {"1": sh.box(4, -1, 9, 1).wkt, "2": sh.box(-1, -1, 1, 1).wkt}
    reg = dict(origin_mil=[100, -50], reference="GND", board_id="demo", reference_wkt_mm=ref)
    return audit, board, reg


def test_registration_and_layer_change(snapshot):
    m = screen(*snapshot, ["D"])["nets"]["D"]
    assert m["missing_mm"] == pytest.approx(3)
    assert m["longest_mm"] == pytest.approx(1.54)
    assert m["faces"]["2"]["longest_mm"] == pytest.approx(1.46)


@pytest.mark.parametrize("names", [[], ["D", "D"], ["GND"], ["unknown"]])
def test_signal_selection(snapshot, names):
    with pytest.raises(ValueError):
        screen(*snapshot, names)


@pytest.mark.parametrize("field,value", [
    ("board_id", "copy"), ("origin_mil", None), ("origin_mil", [False, 1]),
    ("reference", "AGND"), ("reference_wkt_mm", {"1": "POLYGON EMPTY"}),
    ("reference_wkt_mm", {"1": "POLYGON EMPTY", "2": "POINT (3 0)"}),
])
def test_bad_registration(snapshot, field, value):
    snapshot[2][field] = value
    with pytest.raises(ValueError):
        screen(*snapshot, ["D"])


@pytest.mark.parametrize("field", ["nets", "tracks", "vias", "copperLayers"])
def test_inventory_drift(snapshot, field):
    snapshot[1]["initial"]["counts"][field] += 2
    with pytest.raises(ValueError):
        screen(*snapshot, ["D"])


@pytest.mark.parametrize("which", ["audit", "board", "cam"])
def test_bound_files_and_exclusive_output(snapshot, tmp_path, which):
    audit, board, reg = snapshot
    reg["sha256"] = {}
    for key, data in (("audit", audit), ("board", board), ("cam", "fixture")):
        raw = json.dumps(data).encode()
        (tmp_path / key).write_bytes(raw)
        reg["sha256"][key] = hashlib.sha256(raw).hexdigest()
    (tmp_path / "reg").write_text(json.dumps(reg), encoding="utf-8")
    files = [tmp_path / key for key in ("audit", "board", "cam", "reg")]
    out = tmp_path / "report"
    args = [*map(str, files), "--net", "D", "--output", str(out)]
    main(args)
    assert json.loads(out.read_text(encoding="utf-8"))["nets"]["D"]["missing_mm"] == 3
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2
    (tmp_path / which).write_bytes(b"{}")
    with pytest.raises(ValueError, match="hash mismatch"):
        run(*files, ["D"])
