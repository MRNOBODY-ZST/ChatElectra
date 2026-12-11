"""Offline checks for Claude's bound MCP placement evidence parser."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


MODULE_PATH = Path(__file__).with_name("eco-4l-bank-model.py")
spec = importlib.util.spec_from_file_location("eco_4l_bank_model", MODULE_PATH)
model = importlib.util.module_from_spec(spec)
spec.loader.exec_module(model)


def observation(board="board-1"):
    return {"boardId": board, "unit": "mil", "axes": {"positiveX": "right", "positiveY": "up"},
            "components": [{"ref": ref, "id": f"id-{ref}", "x": i * 100, "y": i * 20,
                            "rotation": 0, "locked": ref == "J1",
                            "pins": [{"number": str(j), "net": f"N{i}_{j}", "x": i * 100 + j, "y": i * 20}
                                     for j in (1, 2)]}
                           for i, ref in enumerate(model.REFS)]}


def events(board="board-1", *, answer=None, refs=None, error=False):
    refs = refs or model.REFS
    answer = answer or {"boardId": board,
                        "moves": [{"ref": "J2", "id": "id-J2", "x": 1, "y": 2, "rotation": 90},
                                  {"ref": "R1", "id": "id-R1", "x": 3, "y": 4, "rotation": 0},
                                  {"ref": "R2", "id": "id-R2", "x": 5, "y": 6, "rotation": 0}],
                        "nets": ["UART_RX_DUT", "UART_TX_DUT", "UART_RX_RACK", "UART_TX_RACK"]}
    args = {"session": "session-1", "boardId": board, "refs": refs}
    return [
        {"type": "assistant", "message": {"model": "claude-test-model", "content": [
            {"type": "tool_use", "id": "tool-1", "name": model.CLAUDE_TOOL, "input": args}]}},
        {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "tool-1",
            "is_error": error, "content": [{"type": "text", "text": json.dumps(observation(board))}]}]}},
        {"type": "result", "subtype": "success", "is_error": False, "structured_output": answer,
         "usage": {"input_tokens": 12, "output_tokens": 8}},
    ]


class ClaudePlacementEvidenceTest(unittest.TestCase):
    def test_extracts_one_valid_move_object_from_prose_and_rejects_ambiguity(self):
        answer = events()[-1]["structured_output"]
        body = json.dumps(answer)
        self.assertEqual(model._extract_answer({"result": "已读四件。\n" + body + "\n使用 mil。"}, "board-1"),
                         (answer, "result"))
        with self.assertRaises(ValueError):
            model._extract_answer({"result": body + "\n" + body}, "board-1")

    def test_placement_server_lists_one_tool_and_refuses_an_unlisted_write(self):
        with tempfile.TemporaryDirectory() as directory:
            binding = Path(directory) / "binding.json"
            binding.write_text(json.dumps({"session": "session-1", "boardId": "board-1"}), encoding="utf8")
            requests = [
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
                    "name": "apply_route_copy", "arguments": {"boardId": "board-1", "session": "session-1"}}}
            ]
            proc = subprocess.run([sys.executable, str(MODULE_PATH), "--serve-read", str(binding)],
                                  input="".join(json.dumps(r) + "\n" for r in requests), capture_output=True,
                                  encoding="utf8", timeout=5, check=True)
        first, second = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
        self.assertEqual([tool["name"] for tool in first["tools"]], [model.TOOL])
        self.assertTrue(second["isError"])
        self.assertEqual(second["content"][0]["text"], "unknown action")

    def test_accepts_bound_read_and_structured_answer(self):
        trace = [{"tool": model.TOOL, "event": "started", "args": {"session": "session-1", "boardId": "board-1", "refs": model.REFS}},
                 {"tool": model.TOOL, "event": "returned", "args": {"session": "session-1", "boardId": "board-1", "refs": model.REFS}}]
        result = model._claude_answer(events(), trace, "session-1", "board-1")
        self.assertEqual(result["provider"], "claude")
        self.assertEqual(result["reportedModel"], "claude-test-model")
        self.assertEqual(result["reads"][0]["observation"]["boardId"], "board-1")

    def test_rejects_wrong_board_and_unmatched_tool_result(self):
        trace = [{"tool": model.TOOL, "event": "started", "args": {"session": "session-1", "boardId": "board-1", "refs": model.REFS}},
                 {"tool": model.TOOL, "event": "returned", "args": {"session": "session-1", "boardId": "board-1", "refs": model.REFS}}]
        wrong = events(board="board-2")
        with self.assertRaises(ValueError):
            model._claude_answer(wrong, trace, "session-1", "board-1")
        unmatched = events()
        unmatched[1]["message"]["content"][0]["tool_use_id"] = "other"
        with self.assertRaises(ValueError):
            model._claude_answer(unmatched, trace, "session-1", "board-1")

    def test_rejects_failed_tool_result(self):
        trace = [{"tool": model.TOOL, "event": "started", "args": {"session": "session-1", "boardId": "board-1", "refs": model.REFS}},
                 {"tool": model.TOOL, "event": "returned", "args": {"session": "session-1", "boardId": "board-1", "refs": model.REFS}}]
        with self.assertRaises(ValueError):
            model._claude_answer(events(error=True), trace, "session-1", "board-1")


if __name__ == "__main__":
    unittest.main()
