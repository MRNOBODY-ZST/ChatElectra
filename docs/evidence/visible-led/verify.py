"""Replay the saved LED copy's complete DRC difference and compare its source geometry."""

import json
from collections import Counter
from pathlib import Path


def read(name):
    return json.loads(Path(__file__).with_name(name).read_bytes())


def drc(board):
    report = board["drc"]
    assert report["boardId"] == board["boardId"] and not report["truncated"]
    assert report["totalCount"] == len(report["violations"])
    return Counter(json.dumps({k: v for k, v in item.items() if k != "globalIndex"}, sort_keys=True)
                   for item in report["violations"])


def geometry(board):
    page = board["geometry"]
    assert not page["hasMore"]
    return {i["primitiveId"]: i for i in page["items"]}


def main():
    source, copy = read("source-readback.json"), read("copy-readback.json")
    receipt = read("write.json")
    w = receipt["write"]
    assert receipt["headless"] is False and w["saved"] and w["protectedRecordsVerified"]
    assert source["boardId"] == w["sourceBoardId"] != w["copyId"] == copy["boardId"]
    assert w["copyScope"] == "board-with-schematic"
    assert w["sourcePair"]["schematicId"] != w["copyPair"]["schematicId"]
    assert set(w["sourcePair"]["pageIds"]).isdisjoint(w["copyPair"]["pageIds"])
    assert source["counts"]["tracks"] + 1 == copy["counts"]["tracks"]
    assert source["ratlines"]["total"] == 1 and copy["ratlines"]["total"] == 0
    old, new = geometry(source), geometry(copy)
    segment, = w["segments"]
    assert new.keys() - old.keys() == {segment["id"]} and all(new[i] == v for i, v in old.items())
    line = new[segment["id"]]
    assert (line["net"], line["type"], line["layerId"]) == ("LED", "Line", 1)
    before, after = drc(source), drc(copy)
    removed = [json.loads(item) for item in (before - after).elements()]
    assert not after - before and len(removed) == 2
    assert all(i["errorType"] == "No Connection" for i in removed)
    assert {i["obj1"] for i in removed} == set(receipt["preview"]["endpointIds"])
    print(f"LED {source['ratlines']['total']} -> 0; DRC {before.total()} -> {after.total()}; "
          f"line {segment['id']} on layer {line['layerId']}")


if __name__ == "__main__":
    main()
