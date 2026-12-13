# -*- coding: utf-8 -*-
"""MCP 服务：握手、工具清单、调用与错误处理。"""

import io
import json
import os
import sys
import unittest
import warnings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
warnings.simplefilter("ignore", ResourceWarning)

from wanwusheng.engine import Engine  # noqa: E402
from wanwusheng.judge import MockJudge  # noqa: E402
from wanwusheng.server import serve  # noqa: E402


def talk(engine, messages):
    stdin = io.StringIO("".join(json.dumps(m, ensure_ascii=False) + "\n" for m in messages))
    stdout = io.StringIO()
    serve(engine, stdin, stdout)
    return [json.loads(line) for line in stdout.getvalue().splitlines()]


class ServerTest(unittest.TestCase):
    def test_session(self):
        engine = Engine(":memory:", MockJudge({"冻土": ["土", "寒"]}))
        replies = talk(engine, [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "start_world", "arguments": {"chapter_id": "eternal_night", "seed_word": "寒"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "take_action", "arguments": {
                 "world_id": 1, "action": "EXTEND", "params": {"vein_id": "#1", "new_word": "冻土"}, "note": "先铺一层地。"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
             "params": {"name": "take_action", "arguments": {"world_id": 1, "action": "SEAL"}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 7, "method": "resources/list"},
            {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "view_codex", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "view_collection", "arguments": {}}},
        ])
        by_id = {r["id"]: r for r in replies}
        self.assertEqual(len(replies), 9)  # 通知不回
        self.assertEqual(by_id[1]["result"]["protocolVersion"], "2025-06-18")
        self.assertEqual([t["name"] for t in by_id[2]["result"]["tools"]],
                         ["start_world", "get_world_state", "take_action", "view_codex", "view_collection"])
        started = json.loads(by_id[3]["result"]["content"][0]["text"])
        self.assertEqual(started["state"]["seed"]["word"], "寒")
        ext = json.loads(by_id[4]["result"]["content"][0]["text"])
        self.assertEqual((ext["result"], ext["state"]["turn_used"], ext["state"]["turn_left"]), ("ok", 1, 14))
        # 每步只回精简状态：没有法则、图鉴线索、节点列表，也没有只给前端用的视觉标签
        self.assertEqual(set(ext["state"]), {"world_id", "turn_used", "turn_left", "retries_left", "slots", "seed", "veins", "probes_left"})
        self.assertEqual(ext["state"]["veins"], [{"id": "#1", "path": "寒 → 冻土", "len": 2, "new": 1, "blood": "【寒·土】"}])
        self.assertEqual(set(ext["detail"]), {"new_word", "tags", "feedback", "vein_id"})
        self.assertNotIn("\n", by_id[4]["result"]["content"][0]["text"])
        self.assertIn("codex_clues", started["state"])                       # 不变的东西只在开局给一次
        self.assertFalse(by_id[4]["result"]["isError"])
        self.assertTrue(by_id[5]["result"]["isError"])  # 还没定型就封瓶：前置条件失败
        self.assertEqual(by_id[6]["error"]["code"], -32602)
        self.assertEqual(by_id[7]["error"]["code"], -32601)
        self.assertEqual(json.loads(by_id[8]["result"]["content"][0]["text"])["chapters"][0]["total"], 8)
        self.assertEqual(len(json.loads(by_id[9]["result"]["content"][0]["text"])["in_progress"]), 1)


if __name__ == "__main__":
    unittest.main()
