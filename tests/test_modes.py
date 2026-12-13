# -*- coding: utf-8 -*-
"""三种玩法里的两种新玩法：自评模式（没有裁判）和窗口裁判（另一个 AI 窗口当裁判）。"""

import json
import os
import sys
import tempfile
import threading
import time
import unittest
import warnings
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
warnings.simplefilter("ignore", ResourceWarning)

from wanwusheng import seat, server  # noqa: E402
from wanwusheng.engine import Engine  # noqa: E402
from wanwusheng.judge import SeatJudge, SelfJudge  # noqa: E402


def act(e, wid, action, **params):
    return e.take_action(wid, action, params)


class SelfMode(unittest.TestCase):
    def setUp(self):
        self.e = Engine(":memory:", SelfJudge())
        self.addCleanup(self.e.close)

    def test_a_whole_game_of_the_unwritten_cosmos(self):
        e = self.e
        self.assertTrue(e.self_play)
        wid = e.start_world("unwritten_cosmos", "界石")["state"]["world_id"]
        self.assertEqual(act(e, wid, "EXTEND", vein_id=1, new_word="岩")["code"], "bad_tags")      # 没给标签
        self.assertEqual(act(e, wid, "EXTEND", vein_id=1, new_word="岩", tags=["石头"])["code"], "bad_tags")
        out = act(e, wid, "EXTEND", vein_id=1, new_word="岩", tags=["土"], feedback="界石边上碎出一块岩。")
        self.assertEqual((out["result"], out["detail"]["tags"], out["detail"]["feedback"]), ("ok", ["土"], "界石边上碎出一块岩。"))
        self.assertIn(out["detail"]["visual_tags"]["terrain"], ("loom_field", "inverted_isle", "star_orrery", "endless_arcade"))
        act(e, wid, "BRANCH", source_type="seed", new_word="天穹", tags=["风"])
        out = act(e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="逆坠之石", tags=["土"])
        self.assertEqual(out["code"], "law_needed")                                     # 第一次异血融合要自己写法则
        self.assertEqual(act(e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="逆坠之石", tags=["土"], law="。")["code"], "bad_law")
        out = act(e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="逆坠之石", tags=["土"], law="坠落的石头总朝天穹而去。")
        self.assertEqual(out["state"]["law"]["text"], "坠落的石头总朝天穹而去")
        out = act(e, wid, "SOLIDIFY", vein_id=3, codex_guess="UC-01")
        self.assertEqual(out["detail"]["codex_unlocked"]["id"], "UC-01")                # 长法由代码核对，对上了就点化
        act(e, wid, "BRANCH", source_type="seed", new_word="匣", tags=["器"])
        act(e, wid, "EXTEND", vein_id=4, new_word="小匣", tags=["器"])
        out = act(e, wid, "SOLIDIFY", vein_id=4, codex_guess="UC-02")                   # 猜对了页，全长不够：擦肩
        self.assertEqual((out["detail"]["nudge"]["codex_id"], out["detail"]["nudge"]["kind"]), ("UC-02", "length"))
        self.assertEqual(act(e, wid, "SEAL")["code"], "chronicle_needed")
        out = act(e, wid, "SEAL", world_name="逆坠石原", chronicle="此界以界石为始。岩与天穹相撞，石头从此向天而坠。")
        self.assertEqual((out["result"], out["bottle"]["nameplate"]["world_name"]), ("sealed", "逆坠石原"))

    def test_guess_must_be_a_page_of_this_chapter(self):
        e = self.e
        wid = e.start_world("sea_of_oblivion", "海")["state"]["world_id"]
        act(e, wid, "EXTEND", vein_id=1, new_word="潮声", tags=["声"])
        act(e, wid, "EXTEND", vein_id=1, new_word="海螺", tags=["生"])
        self.assertEqual(act(e, wid, "SOLIDIFY", vein_id=1, codex_guess="EN-01")["code"], "bad_guess")
        out = act(e, wid, "SOLIDIFY", vein_id=1)                                         # 不猜就是普通造物
        self.assertEqual((out["result"], out["detail"]["discovery"]), ("ok", "first"))

    def test_chapter_rules_still_hold(self):
        e = self.e
        wid = e.start_world("eternal_night", "夜")["state"]["world_id"]
        out = act(e, wid, "EXTEND", vein_id=1, new_word="苔藓", tags=["生"])             # 无源不生：自评也拦
        self.assertEqual(out["result"], "blocked")
        wid = e.start_world("garden_of_time", "循环")["state"]["world_id"]
        outs = [act(e, wid, "EXTEND", vein_id=1, new_word=w, tags=["土"]) for w in ("甲", "乙", "丙")]
        m = outs[2]["mutation"]
        self.assertEqual((m["type"], m["new_word"], "fallback" in m), ("衰老", "残迹", False))     # 蜕变词用备用词

    def test_own_seed_needs_tags(self):
        e = self.e
        self.assertEqual(e.start_world("free", "雾")["code"], "bad_tags")
        s = e.start_world("free", "雾", seed_tags=["水"])["state"]
        self.assertEqual(s["seed"]["tags"], ["水"])


def scripted_answer(task):
    return {
        "evolve": {"verdict": "pass", "reason": "", "tags": ["土"], "feedback": "（裁判窗口写的观察）",
                   "visual_tags": {"palette": "abyss_indigo", "terrain": "void", "particle": "none", "atmosphere": "still"}},
        "imagery": {"matched_ids": []},
        "chronicle": {"world_name": "窗判之界", "chronicle": "此界以水为始。"},
    }[task]


class SeatMode(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = os.path.join(folder.name, "p.sqlite")
        self.qpath = seat.queue_path(self.db)

    def judge_window(self, stop, answered):
        """另一个窗口：一直领题、交卷，直到被叫停。"""
        q = seat.Queue(self.qpath)
        while not stop.is_set():
            job = q.next(0.3, poll=0.05)
            if job["result"] == "job":
                self.assertIn("instructions", job)
                self.assertEqual(q.answer(job["job_id"], scripted_answer(job["task"]))["result"], "ok")
                answered.append(job["task"])
        q.close()

    def test_a_game_judged_from_another_window(self):
        e = Engine(self.db, SeatJudge(self.qpath, wait=5))
        self.addCleanup(e.close)
        stop, answered = threading.Event(), []
        t = threading.Thread(target=self.judge_window, args=(stop, answered))
        t.start()
        try:
            wid = e.start_world("free", "水")["state"]["world_id"]
            outs = [act(e, wid, "EXTEND", vein_id=1, new_word=w) for w in ("甲", "乙")]
            self.assertEqual([o["result"] for o in outs], ["ok", "ok"])
            self.assertEqual(outs[0]["detail"]["feedback"], "（裁判窗口写的观察）")
            act(e, wid, "SOLIDIFY", vein_id=1)
            out = act(e, wid, "SEAL")
            self.assertEqual(out["bottle"]["nameplate"]["world_name"], "窗判之界")
        finally:
            stop.set()
            t.join()
        self.assertEqual(answered, ["evolve", "evolve", "chronicle"])     # 自由创世没有图鉴，定型不判意象

    def test_a_late_judge_is_picked_up_on_retry(self):
        """裁判窗口来得晚：第一次等不到，不扣回合；裁判交卷后玩家重发，接上的是同一道题。"""
        e = Engine(self.db, SeatJudge(self.qpath, wait=0.3))
        self.addCleanup(e.close)
        wid = e.start_world("free", "水")["state"]["world_id"]
        out = e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "甲"}, request_id="r1")
        self.assertEqual((out["result"], out["state"]["turn"]["used"]), ("technical_error", 0))
        self.assertIn("judge_next", out["message"])
        q = seat.Queue(self.qpath)
        self.addCleanup(q.close)
        job = q.next(0)
        self.assertEqual(job["task"], "evolve")
        bad = q.answer(job["job_id"], {"verdict": "maybe"})
        self.assertEqual(bad["result"], "error")                              # 格式不对，退回去改
        q.answer(job["job_id"], scripted_answer("evolve"))
        out = e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "甲"}, request_id="r1")
        self.assertEqual((out["result"], out["state"]["turn"]["used"]), ("ok", 1))
        self.assertEqual(q.conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 1)    # 没有重复出题


class Surfaces(unittest.TestCase):
    def test_instructions_and_tools_follow_the_mode(self):
        with mock.patch.dict(os.environ, {"WWS_JUDGE": "self"}):
            self.assertIn("自评模式", server.instructions())
            self.assertIn("codex_guess", server.instructions())
            self.assertNotIn("judge_next", [t["name"] for t in server.tools()])
        with mock.patch.dict(os.environ, {"WWS_JUDGE": "seat"}):
            self.assertIn("窗口裁判", server.instructions())
            self.assertEqual([t["name"] for t in server.tools()][-2:], ["judge_next", "judge_answer"])
        with mock.patch.dict(os.environ, {"WWS_JUDGE": "anthropic_api"}):
            self.assertNotIn("自评模式", server.instructions())
            self.assertNotIn("judge_next", [t["name"] for t in server.tools()])

    def test_judge_tools_over_mcp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = os.path.join(folder.name, "p.sqlite")
        with mock.patch.dict(os.environ, {"WWS_JUDGE": "seat"}):
            e = Engine(db, SeatJudge(seat.queue_path(db), wait=0.2))
            self.addCleanup(e.close)
            out = json.loads(server.render(e, "judge_next", {"wait_seconds": 0}))
            self.assertEqual(out["result"], "idle")

    def test_schema_check(self):
        schema = {"type": "object", "properties": {"ids": {"type": "array", "items": {"type": "string", "enum": ["A"]}}},
                  "required": ["ids"], "additionalProperties": False}
        self.assertIsNone(seat.check(schema, {"ids": ["A"]}))
        self.assertIn("缺少", seat.check(schema, {}))
        self.assertIn("只能是", seat.check(schema, {"ids": ["B"]}))
        self.assertIn("多了", seat.check(schema, {"ids": [], "x": 1}))


if __name__ == "__main__":
    unittest.main()
