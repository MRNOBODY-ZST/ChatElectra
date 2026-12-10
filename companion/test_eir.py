import copy
import sqlite3
import sys
import unittest

sys.dont_write_bytecode = True
from eir import compare, ingest, nm, query


def sample():
    bbox={"left":-1.5,"bottom":1,"right":10,"top":2}
    objects=[{"id":str(i),"type":kind,"bbox":bbox,"layer":layer,"net":"N","locked":i==1,
              "detail":detail} for i,(kind,layer,detail) in enumerate([
                  ("ComponentPad",2,{"rotation":90,"padNumber":"7","center":{"x":-1,"y":1}}),
                  ("Via",12,{"holeDiameterMil":6,"viaType":0}),
                  ("Pour",1,{"kind":"summary"})])]
    return {"schema":"chatelectra.region/1","unit":"mil","coordinateFrame":"native-board",
            "bounds":bbox,"projectId":"P","boardId":"B","revision":"a"*64,"layers":[1,2],"objects":objects}


class GeometryTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)

    def test_roundtrip_and_boundary(self):
        doc=sample()
        key=ingest(self.db,doc)["snapshot"]
        self.assertEqual(nm(-1.5),-38100)
        self.assertTrue(ingest(self.db,doc)["existing"])
        self.assertEqual(query(self.db,key,"0")["items"],[doc["objects"][0]])
        edge={"left":10,"right":11,"bottom":2,"top":3}
        self.assertTrue(query(self.db,key,area=edge,limit=2)["hasMore"])
        edge["left"]=10.01
        self.assertEqual(query(self.db,key,area=edge)["items"],[])

    def test_diff_and_wrong_project(self):
        doc=sample(); original=ingest(self.db,doc)["snapshot"]
        other=copy.deepcopy(doc);other["boardId"]="copy";other["objects"].pop(1);other["objects"][0]["detail"]["padNumber"]="3"
        new=ingest(self.db,other)["snapshot"]
        diff=compare(self.db,original,new)
        self.assertEqual(diff["changedOrMissingPreviouslyLocked"],["1"])
        self.assertEqual(diff["changed"],["0"])
        other["projectId"]="unrelated"
        with self.assertRaisesRegex(ValueError,"same project"):
            compare(self.db,original,ingest(self.db,other)["snapshot"])

    def test_collisions_and_partial_ingest_rolled_back(self):
        doc=sample(); ingest(self.db,doc)
        doc["objects"].pop()
        with self.assertRaisesRegex(ValueError,"different content"):ingest(self.db,doc)
        doc["revision"]="b"*64
        doc["objects"].append(doc["objects"][0])
        with self.assertRaises(sqlite3.IntegrityError):ingest(self.db,doc)
        self.assertEqual(self.db.execute("SELECT count(*) FROM snapshots").fetchone()[0],1)


if __name__=="__main__":
    unittest.main()
