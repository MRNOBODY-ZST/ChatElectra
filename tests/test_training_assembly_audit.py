import csv
import hashlib
import json

import pytest

from training.tools.compare_eda_assembly import compare, main


FIELDS = ["No.", "Quantity", "Designator", "Comment", "Footprint", "Value",
          "Manufacturer Part", "Manufacturer", "Supplier Part", "Supplier"]


def exports(tmp_path, include_r5=False, layer="B"):
    bom = tmp_path / "bom.csv"
    with bom.open("w", encoding="utf-16", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(FIELDS)
        writer.writerow(["1", "1", "R6", "", "R0402", "0", "PN", "Maker", "", "LCSC"])
    placement = tmp_path / "placement.csv"
    cols = ["Designator", "Footprint", "Ref X", "Ref Y", "Layer", "Rotation"]
    with placement.open("w", encoding="utf-16", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=cols, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerow(dict(Designator="R6", Footprint="R0402", **{"Ref X": "2.5mm", "Ref Y": "1.0mm"}, Layer=layer, Rotation="0"))
        if include_r5:
            writer.writerow(dict(Designator="R5", Footprint="R0402", **{"Ref X": "3.0mm", "Ref Y": "1.0mm"}, Layer=layer, Rotation="0"))
    board = tmp_path / "board.json"
    rows = [dict(designator="R6", x=2.5 / 0.0254, y=1.0 / 0.0254, layer=2, rotation=0)]
    if include_r5:
        rows.append(dict(designator="R5", x=3.0 / 0.0254, y=1.0 / 0.0254, layer=2, rotation=0))
    board.write_text(json.dumps({"initial": {"components": rows, "unit": "mil",
                     "componentsTruncated": False, "offset": 0,
                     "counts": {"components": len(rows)}}}), encoding="utf-8")
    return bom, placement, board


def test_reports_unlisted_zero_ohm_placement_without_inventing_dnp(tmp_path):
    bom, pnp, board = exports(tmp_path, include_r5=True)
    result = compare(bom, pnp, board)
    assert result["status"] == "review"
    assert result["issues"]["placement_missing_from_bom"] == ["R5"]
    assert result["issues"]["board_missing_from_bom"] == ["R5"]
    assert "does not infer intent" in result["policy"]


def test_accepts_reconciled_sets_and_native_coordinates(tmp_path):
    bom, pnp, board = exports(tmp_path)
    result = compare(bom, pnp, board)
    assert result["status"] == "passed"
    for key, path in (("bom", bom), ("placement", pnp), ("board", board)):
        assert result[key + "_sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()


def test_footprint_mismatch_is_independent_of_position(tmp_path):
    bom, pnp, board = exports(tmp_path)
    pnp.write_text(pnp.read_text(encoding="utf-16").replace("R0402", "C0603"), encoding="utf-8-sig")
    result = compare(bom, pnp, board)
    assert result["status"] == "review"
    assert not result["issues"]["pose_differences"]
    assert result["issues"]["footprint_differences"]["R6"] == {"bom": "R0402", "placement": "C0603"}


@pytest.mark.parametrize("old,new", [
    ("2.5mm", "2.5mil"), ("2.5mm", "infmm"), ("2.5mm", "1_0mm"), ("R0402", ""),
    ("1.0mm", "1.0mm\textra"), ("\tB\t0", "\tB"), ("R6", "R6,R7"),
    ("R6", "R6\0"), ("Rotation", "Layer"), ("\tB\t0", "\tZ\t0"),
    ("\tB\t0", "\tB\tnan"), ("\tB\t0", "\tB\t90rad"),
])
def test_rejects_bad_placement(tmp_path, old, new):
    bom, pnp, board = exports(tmp_path)
    table = pnp.read_text(encoding="utf-16")
    assert old in table
    pnp.write_text(table.replace(old, new), encoding="utf-16")
    with pytest.raises(ValueError):
        compare(bom, pnp, board)


@pytest.mark.parametrize("fields", [
    {"componentsTruncated": True}, {"offset": 1}, {"unit": "mm"},
    {"counts": {"components": 2}}, {"components": [None]}, {"counts": None},
])
def test_rejects_ambiguous_units_or_incomplete_readback(tmp_path, fields):
    bom, pnp, board = exports(tmp_path)
    doc = json.loads(board.read_text(encoding="utf-8"))
    doc["initial"].update(fields)
    board.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError):
        compare(bom, pnp, board)


@pytest.mark.parametrize("fields", [{"x": False}, {"y": float("inf")}, {"rotation": True},
                                    {"layer": True},
                                    {"layer": 12}, {"rotation": None}, {"designator": "R?"}])
def test_rejects_invalid_board_component(tmp_path, fields):
    bom, pnp, board = exports(tmp_path)
    doc = json.loads(board.read_text(encoding="utf-8"))
    doc["initial"]["components"][0].update(fields)
    board.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError):
        compare(bom, pnp, board)


@pytest.mark.parametrize("rotation", [359.999, -0.001, 719.999])
def test_wraparound_and_negative_coordinates(tmp_path, rotation):
    bom, pnp, board = exports(tmp_path)
    doc = json.loads(board.read_text(encoding="utf-8"))
    doc["initial"]["components"][0].update(rotation=rotation, x=-2.5 / .0254)
    board.write_text(json.dumps(doc), encoding="utf-8")
    pnp.write_text(pnp.read_text(encoding="utf-16").replace("2.5mm", "-2.5mm"), encoding="utf-8")
    assert compare(bom, pnp, board)["status"] == "passed"
    assert compare(bom, pnp, board, rotation_tolerance_deg=.0001)["status"] == "review"


def test_incomplete_json_returns_2_without_writing(tmp_path):
    bom, pnp, board = exports(tmp_path)
    board.write_text("[]", encoding="utf-8")
    output = tmp_path / "report.json"
    assert main(["--bom", str(bom), "--placement", str(pnp), "--board", str(board), "--output", str(output)]) == 2
    assert not output.exists()


def test_origin_must_be_explicit_and_does_not_hide_local_move(tmp_path):
    bom, pnp, board = exports(tmp_path)
    doc = json.loads(board.read_text(encoding="utf-8"))
    c = doc["initial"]["components"][0]
    c["x"] += 500
    c["y"] -= 200
    board.write_text(json.dumps(doc), encoding="utf-8")
    assert compare(bom, pnp, board)["status"] == "review"
    result = compare(bom, pnp, board, origin_mil=[500, -200])
    assert result["status"] == "passed" and result["origin_mil"] == [500, -200]
    c["x"] += 1
    board.write_text(json.dumps(doc), encoding="utf-8")
    assert compare(bom, pnp, board, origin_mil=[500, -200])["status"] == "review"


@pytest.mark.parametrize("origin", [[1], [float("nan"), 1], ["x", -2], [0, False]])
def test_bad_origin_fails(tmp_path, origin):
    with pytest.raises(ValueError, match="origin"):
        compare(*exports(tmp_path), origin_mil=origin)


def test_flags_layer_drift(tmp_path):
    bom, pnp, board = exports(tmp_path, layer="T")
    result = compare(bom, pnp, board)
    assert result["status"] == "review"
    assert result["issues"]["pose_differences"]["R6"]["layer"] == {"placement": "T", "board": "B"}


def test_rejects_ambiguous_duplicate_placement(tmp_path):
    bom, pnp, board = exports(tmp_path, include_r5=True)
    pnp.write_text(pnp.read_text(encoding="utf-16").replace("R6", "R5", 1), encoding="utf-16")
    with pytest.raises(ValueError, match="duplicate"):
        compare(bom, pnp, board)


def test_cli_review_returns_nonzero_and_does_not_write_over_output(tmp_path):
    bom, pnp, board = exports(tmp_path, include_r5=True)
    output = tmp_path / "report.json"
    assert main(["--bom", str(bom), "--placement", str(pnp), "--board", str(board), "--output", str(output)]) == 1
    assert json.loads(output.read_text(encoding="utf-8"))["status"] == "review"
    assert main(["--bom", str(bom), "--placement", str(pnp), "--board", str(board), "--output", str(output)]) == 2
