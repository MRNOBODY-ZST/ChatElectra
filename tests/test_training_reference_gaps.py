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


@pytest.fixture
def four(snapshot):
    audit, board, reg = snapshot
    initial = board["initial"]
    initial["projectId"] = "lab"
    initial["counts"]["copperLayers"] = 4
    initial["copperLayers"].extend([dict(id=15), dict(id=16)])
    # The second segment runs on inner layer 16, beside the bottom face.
    audit["region"][0]["items"][2]["layer"] = 16
    audit["nets"]["D"]["geometry"]["items"][1]["layerId"] = 16
    layers = [dict(layerId=k, zIndex=i, kind="dielectric" if i % 2 else "copper", thickness=i+1)
              for i, k in enumerate([1, 361, 15, 362, 16, 363, 2])]
    capture = dict(b=json.loads(json.dumps(initial)), s=dict(unit="mil", layers=layers))
    reg["adjacent_layer"] = {"1": 15, "16": 2}
    reg["reference_wkt_mm"]["15"] = reg["reference_wkt_mm"].pop("1")
    return audit, board, reg, capture


def test_four_distinguishes_both_neighbors_of_an_inner_layer(four):
    audit, board, reg, stack = four
    with pytest.raises(ValueError, match="require --stack"):
        screen(audit, board, reg, ["D"])
    faces = screen(audit, board, reg, ["D"], stack=stack)["nets"]["D"]["faces"]
    assert faces["1"]["reference_layer"] == 15
    assert faces["1"]["missing_mm"] == pytest.approx(2.54)
    assert faces["1"]["dielectric_mm"] == pytest.approx(2 * .0254)
    assert faces["16"]["reference_layer"] == 2
    assert faces["16"]["missing_mm"] == pytest.approx(2.54)
    assert faces["16"]["dielectric_mm"] == pytest.approx(6 * .0254)
    reg["adjacent_layer"]["16"] = 15
    del reg["reference_wkt_mm"]["2"]
    inner = screen(audit, board, reg, ["D"], stack=stack)["nets"]["D"]["faces"]["16"]
    assert inner["missing_mm"] == pytest.approx(1.46)
    assert inner["dielectric_mm"] == pytest.approx(4 * .0254)


@pytest.mark.parametrize("mapping", [
    None, {}, {"1": 1, "16": 2}, {"1": 2, "16": 15}, {"1": 16, "16": 2},
    {"1": 15, "16": 1}, {"1": 361, "16": 2}, {"01": 15, "16": 2},
    {"1": 15, "16": False}, {"1": 15, "16": 2, "2": 16}, {"1": 15},
])
def test_reject_ambiguous_adjacent_maps(four, mapping):
    audit, board, reg, stack = four
    reg["adjacent_layer"] = mapping
    if mapping and all(k in (2, 15, 16) for k in mapping.values()):
        reg["reference_wkt_mm"] = {str(k): sh.box(0, 0, 1, 1).wkt for k in mapping.values()}
    with pytest.raises(ValueError):
        screen(audit, board, reg, ["D"], stack=stack)


@pytest.mark.parametrize("idx,key,value", [
    (1, "thickness", 0), (3, "thickness", float("nan")), (5, "kind", "other"),
    (1, "kind", "unknown"), (3, "zIndex", 2), (4, "layerId", 15),
    (0, "layerId", 5), (4, "layerId", 25), (2, "layerId", True),
])
def test_bad_stack_readback(four, idx, key, value):
    audit, board, reg, stack = four
    stack["s"]["layers"][idx][key] = value
    with pytest.raises(ValueError):
        screen(audit, board, reg, ["D"], stack=stack)


@pytest.mark.parametrize("section,key", [
    ("b", "projectId"), ("b", "boardId"), ("b", "unit"), ("s", "unit")
])
def test_reject_other_stack_source(four, section, key):
    audit, board, reg, stack = four
    stack[section][key] = "other"
    with pytest.raises(ValueError):
        screen(audit, board, reg, ["D"], stack=stack)


def test_four_layer_cli_binds_stack(four, tmp_path):
    audit, board, reg, stack = four
    reg["sha256"] = {}
    for key, value in [("audit", audit), ("board", board), ("stack", stack), ("cam", "fixture")]:
        data = json.dumps(value).encode()
        (tmp_path / key).write_bytes(data)
        reg["sha256"][key] = hashlib.sha256(data).hexdigest()
    (tmp_path / "reg").write_text(json.dumps(reg), encoding="utf-8")
    files = [tmp_path / k for k in ("audit", "board", "cam", "reg")]
    path = tmp_path / "stack"
    report = tmp_path / "out"
    main([*map(str, files), "--stack", str(path), "--net", "D", "--output", str(report)])
    result = json.loads(report.read_bytes())
    assert result["nets"]["D"]["faces"]["16"]["reference_layer"] == 2
    with pytest.raises(ValueError, match="stack hash"):
        run(*files, ["D"])
    path.write_bytes(b"{}")
    with pytest.raises(ValueError, match="stack hash mismatch"):
        run(*files, ["D"], stack=path)
