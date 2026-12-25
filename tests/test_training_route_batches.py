"""Small synthetic audits only. No PCB source material or private logs."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

from training.tools.check_route_batches import compare


def audit(board, count=0):
    common = dict(boardId=board, unit="mil")
    bounds = dict(left=-5, right=100, top=100, bottom=-5)
    common_item = dict(layer=1, locked=False, bbox=dict(left=1, right=3, bottom=1, top=3))
    items = [
        dict(common_item, id="ic", type="Component", net="", detail={"kind": "summary"}),
        dict(common_item, id="pad", type="ComponentPad", componentId="ic", designator="U1",
             net="D", detail=dict(padNumber="1", kind="pad", shape=["RECT", 2, 2])),
        dict(common_item, id="pour", type="Pour", net="GND",
             detail=dict(kind="pour", link=dict(state="linked-fills-observed", parent="pour",
                                                layer=1, fillCount=1 + count))),
    ]
    if count:
        items.append(dict(common_item, id="first", net="D", type="Line",
                          detail=dict(kind="line", start=dict(x=1, y=2),
                                      end=dict(x=3, y=2), widthMil=1)))
    if count == 2:
        items.append(dict(common_item, id="second", net="GND", type="Via",
                          detail=dict(kind="via", center=dict(x=2, y=2),
                                      diameterMil=2, holeDiameterMil=1)))
    for entry in items:
        entry["bbox"] = entry["bbox"].copy()
    rats = dict(hasMore=False, items=[], total=0)
    nets, rules = {}, {}
    for name in ("D", "GND"):
        names = [dict(net=name, primitiveId=v["id"], type=v["type"], layerId=v["layer"])
                 for v in items if v["net"] == name]
        lines, vias = int(count > 0 and name == "D"), int(count == 2 and name == "GND")
        nets[name] = dict(common, net=name, nativeLength=2 * lines, ratlineCalculation="active",
                          ratlines=rats, geometry=dict(total=len(names), items=names, hasMore=False),
                          traces=dict(lines=lines, vias=vias, arcs=0, polylines=0))
        rules[name] = dict(common, net=name, assignments=[dict(scope="net", name=name)])
    return dict(rules=rules, nets=nets, rats=[rats],
                region=[dict(common, bbox=bounds, items=items, total=len(items), hasMore=False)],
                drc=dict(common, truncated=False, groupsTruncated=False, offset=0, pages=1,
                         availableCount=1, state="failed", failedItems=0, totalCount=1,
                         violations=[dict(globalIndex="err1")]))


def test_changes_survive_repour_without_implying_quality():
    seq = [(audit("first", 1), ["D"]), (audit("second", 2), ["GND"])]
    keep = deepcopy(seq)
    out = compare(audit("blank"), seq)
    assert seq == keep
    assert out["stages"][1]["added_lines"] == out["stages"][2]["added_vias"] == 1
    assert out["stages"][2]["violations"] == 1
    assert out["stages"][1]["violation_delta"] == 0
    assert "passed" not in out


@pytest.mark.parametrize("path,value", [
    ("region.0.items.1.bbox.left", 0),
    ("region.0.items.1.net", "GND"),
    ("region.0.items.1.designator", "U2"),
    ("region.0.items.3.detail.widthMil", 2),
    ("region.0.items.3.locked", True),
    ("region.0.items.2.detail.link.fillCount", 0),
    ("region.0.items.2.detail.link.parent", "absent"),
    ("region.0.items.4.detail.holeDiameterMil", 2),
    ("region.0.items.4.detail.center.x", float("nan")),
    ("region.0.hasMore", True),
    ("region.0.bbox.top", 101),
    ("rules.D.assignments.0.scope", "wrong"),
    ("rules.D.boardId", "first"),
    ("nets.D.ratlineCalculation", "disabled"),
    ("drc.truncated", True),
])
def test_reject_drift_or_truncation(path, value):
    current = audit("next", 2)
    *keys, field = path.split(".")
    obj = current
    for k in keys:
        obj = obj[int(k) if isinstance(obj, list) else k]
    obj[field] = value
    with pytest.raises(ValueError):
        compare(audit("blank"), [(audit("first", 1), ["D"]), (current, ["GND"])])


@pytest.mark.parametrize("batch", [
    [], [(audit("blank", 1), ["D"])], [(audit("first", 1), ["GND"])],
    [(audit("first", 1), ["D", "D"])], [(audit("first", 1), [])],
    [(audit("first", 2), ["D"])], [(audit("first", 1), "D")],
    [(audit("first", 1), ["D"]), (audit("second"), ["GND"])],
])
def test_reject_incorrect_ledger(batch):
    with pytest.raises(ValueError):
        compare(audit("blank"), batch)


def test_no_residual_lines_or_vias_at_start():
    with pytest.raises(ValueError, match="residual"):
        compare(audit("blank", 1), [(audit("next", 2), ["GND"])])


def unfilled(board, count=0):
    a = audit(board, count)
    a["region"][0]["items"][2]["detail"]["link"] = {"state": "no-linked-region"}
    return a


def test_unfilled_prefix_is_explicit_reported_and_never_accepted_by_default():
    empty = unfilled("blank")
    seq = [(unfilled("first", 1), ["D"]), (audit("second", 2), ["GND"])]
    keep = deepcopy((empty, seq))
    with pytest.raises(ValueError, match="unconfirmed"):
        compare(empty, seq)
    result = compare(empty, iter(seq), allow_interim_unfilled=True)
    assert [r["unfilled_pours"] for r in result["stages"]] == [["pour"], ["pour"], []]
    assert (empty, seq) == keep
    strict = compare(audit("base"), [(audit("p", 1), ["D"])])
    assert "unfilled_pours" not in strict["stages"][0]


@pytest.mark.parametrize("reason", ["linked-empty", "unknown", "no-linked-region"])
def test_unconfirmed_states_and_mixed_evidence_fail(reason):
    empty = unfilled("blank")
    empty["region"][0]["items"][2]["detail"]["link"] = dict(state=reason, fillCount=0)
    with pytest.raises(ValueError):
        compare(empty, [(audit("next", 1), ["D"])], allow_interim_unfilled=True)


def test_unfilled_final_and_reversion_both_fail():
    with pytest.raises(ValueError, match="final"):
        compare(unfilled("blank"), [(unfilled("first", 1), ["D"])], allow_interim_unfilled=True)
    with pytest.raises(ValueError, match="lost"):
        compare(audit("blank"), [(unfilled("first", 1), ["D"]), (audit("second", 2), ["GND"])],
                allow_interim_unfilled=True)


def test_link_id_can_differ_from_frame_but_cannot_drift():
    a, b = audit("first", 1), audit("second", 2)
    for data in (a, b):
        data["region"][0]["items"][2]["detail"]["link"]["id"] = "fill"
    seq = [(a, ["D"]), (b, ["GND"])]
    compare(unfilled("blank"), seq, allow_interim_unfilled=True)
    b["region"][0]["items"][2]["detail"]["link"]["id"] = "different"
    with pytest.raises(ValueError, match="changed"):
        compare(unfilled("blank"), seq, allow_interim_unfilled=True)


def test_allowing_interim_missing_keeps_frame_and_parent_checks():
    a = audit("filled", 1)
    frame = a["region"][0]["items"][2]
    frame["detail"]["method"] = "changed"
    with pytest.raises(ValueError, match="fixed"):
        compare(unfilled("empty"), [(a, ["D"])], allow_interim_unfilled=True)
    frame["detail"]["link"]["parent"] = "wrong"
    with pytest.raises(ValueError, match="unconfirmed"):
        compare(unfilled("empty"), [(a, ["D"])], allow_interim_unfilled=True)


def test_cli_protects_output_and_rejects_invalid_audit(tmp_path):
    tool = Path(__file__).resolve().parents[1] / "training/tools/check_route_batches.py"
    empty, added, out = (tmp_path / name for name in ("empty", "added", "out"))
    empty.write_text(json.dumps(audit("blank")), encoding="utf-8")
    added.write_text(json.dumps(audit("next", 1)), encoding="utf-8-sig")
    cmd = [sys.executable, str(tool), str(empty), "--batch", str(added), "D"]
    subprocess.run([*cmd, "--output", str(out)], check=True)
    assert json.loads(out.read_text(encoding="utf-8"))["final_counts"]["line_count"] == 1
    saved = out.read_bytes()
    assert subprocess.run([*cmd, "--output", str(out)], capture_output=True).returncode == 2
    assert out.read_bytes() == saved
    added.write_text("{}", encoding="utf-8")
    assert subprocess.run(cmd, capture_output=True).returncode == 2
