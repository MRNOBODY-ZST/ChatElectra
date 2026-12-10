from concurrent.futures import ThreadPoolExecutor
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
        self.args = {"boardId":"source","session":"one","requestId":"once","nets":["LED"]}
        self.result = {"state":"completed","sourceBoardId":"source","requestId":"once","saved":True,"copyId":"copy"}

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
