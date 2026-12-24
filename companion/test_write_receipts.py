from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
import write_receipts


class WriteReceipts(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "state" / "writes.sqlite3"
        self.args = {"boardId":"source","session":"one","requestId":"once","nets":["LED"],"layer":1}
        self.result = {"state":"completed","sourceBoardId":"source","requestId":"once","saved":True,"copyId":"copy",
                       "net":"LED","layer":1,"widthMil":6,"copyScope":"pcb-only","verified":False,
                       "protectedRecordsVerified":True,"geometryVerified":True,
                       "segments":[{"id":"one","start":{"x":1,"y":0},"end":{"x":9,"y":0}}]}

    def run_action(self, function):
        return write_receipts.dispatch(self.args, function, self.path)

    def test_no_record_does_not_create_file(self):
        self.assertEqual(write_receipts.status("source","once",self.path)["state"],"no-local-record")
        self.assertFalse(self.path.exists())

    def test_concurrent_dispatch_and_restart(self):
        started, finish = Event(), Event()
        def write():
            started.set()
            self.assertTrue(finish.wait(10))
            return self.result
        with ThreadPoolExecutor() as pool:
            first = pool.submit(self.run_action, write)
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(self.run_action(lambda: self.fail("duplicate"))["state"], "outcome-unknown")
            finally:
                finish.set()
            self.assertEqual(first.result(), self.result)
        self.assertEqual(write_receipts.status("source","once",self.path),self.result)
        self.assertEqual(self.run_action(lambda: self.fail("duplicate")),self.result)
        with self.assertRaisesRegex(ValueError, "different planning"):
            write_receipts.dispatch({**self.args,"session":"new-host"},lambda: self.fail(),self.path)

    def test_reply_loss_or_wrong_board_cannot_trigger_retry(self):
        def lost():
            raise TimeoutError("lost host reply")
        self.assertIsNone(self.run_action(lost)["saved"])
        self.assertEqual(self.run_action(lambda: self.fail())["reason"],"lost host reply")
        self.args["requestId"] = "other"
        self.assertEqual(self.run_action(lambda: self.result)["state"],"outcome-unknown")

    def test_partial_receipt_preserves_copy_and_segments(self):
        partial = {**self.result,"state":"partial","saved":False,"segments":["one"]}
        self.assertEqual(self.run_action(lambda:partial), partial)
        self.assertEqual(write_receipts.status("source","once",self.path),partial)

    def test_incomplete_or_conflicting_success_is_unknown_and_not_reissued(self):
        for i, change in enumerate((
            {"saved":None}, {"saved":1}, {"copyId":"source"}, {"copyId":" "}, {"net":"wrong"},
            {"layer":2}, {"segments":[]}, {"geometryVerified":False}, {"protectedRecordsVerified":None},
            {"operation":"refill-route-copy"}, {"copyScope":"board-with-schematic"}, {"sourceBoardId":"other"},
            {"requestId":"other"}, {"state":"invalid"}, {"error":{"code":"SAVE_FAILED"}},
        )):
            key = str(i)
            self.args["requestId"] = key
            raw = {**self.result, "requestId":key, **change}
            with self.subTest(change=change):
                result = self.run_action(lambda:raw)
                self.assertEqual(result["state"], "outcome-unknown")
                self.assertIsNone(result["saved"])
                self.assertEqual(result["hostReceipt"], raw)
                self.assertEqual(result["sourceBoardId"], "source")
                self.assertEqual(result["requestId"], key)
                self.assertEqual(self.run_action(lambda:self.fail("duplicate")), result)
                self.assertEqual(write_receipts.status("source",key,self.path), result)

    def test_legacy_completed_record_is_checked_on_lookup_and_replay(self):
        self.run_action(lambda:self.result)
        with closing(write_receipts.open_database(self.path)) as db, db:
            raw = {**self.result, "saved":False}
            db.execute("UPDATE writes SET result=?", (json.dumps(raw),))
        result = write_receipts.status("source","once",self.path)
        self.assertEqual(result["state"], "outcome-unknown")
        self.assertEqual(result["hostReceipt"], raw)
        self.assertEqual(self.run_action(lambda:self.fail("duplicate")), result)

    def test_multi_net_receipt_can_reorder_but_cannot_drop_requested_nets(self):
        self.args["nets"].append("KEY")
        route = {key:self.result.pop(key) for key in ("net","widthMil","layer","segments")}
        self.result["paths"] = [{**route,"net":"KEY"},route]
        self.assertEqual(self.run_action(lambda:self.result),self.result)
        self.args["requestId"] = "two"
        raw = {**self.result,"requestId":"two","paths":[route,route]}
        self.assertEqual(self.run_action(lambda:raw)["state"],"outcome-unknown")
