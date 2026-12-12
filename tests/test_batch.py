# -*- coding: utf-8 -*-
"""一次提交多步：按顺序执行，遇到需要玩家重新判断的事就停下。"""

import json
import os
import sys
import unittest
import warnings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
warnings.simplefilter("ignore", ResourceWarning)

from wanwusheng.engine import Engine  # noqa: E402
from wanwusheng.judge import MockJudge  # noqa: E402
from wanwusheng.server import render  # noqa: E402


def step(action, note=None, **params):
    return dict({"action": action, "params": params}, **({"note": note} if note else {}))


class BatchTest(unittest.TestCase):
    def setUp(self):
        self.judge = MockJudge({"冻土": ["土"], "裂隙": ["土"], "地热": ["热"], "苔藓": ["生"], "菌毯": ["生"], "磷光": ["光"],
                                "冰晶": ["寒"], "雾凇": ["水"], "菌林": ["生", "光"], "甲": ["土"], "乙": ["土"], "丙": ["水"]},
                               imagery_map={"菌林": ["EN-03"]})
        self.engine = Engine(":memory:", self.judge)
        self.addCleanup(self.engine.close)

    def call(self, tool, **args):
        return json.loads(render(self.engine, tool, args))

    def start(self, chapter, seed):
        return self.call("start_world", chapter_id=chapter, seed_word=seed)["state"]["world_id"]

    def test_several_steps_in_one_call(self):
        wid = self.start("eternal_night", "寒")
        out = self.call("take_action", world_id=wid, steps=[
            step("EXTEND", "先铺地。", vein_id="#1", new_word="冻土"),
            step("EXTEND", vein_id="last", new_word="裂隙"),
            step("EXTEND", vein_id="last", new_word="地热"),
            step("BRANCH", source_word="地热", new_word="菌毯"),
            step("EXTEND", vein_id="last", new_word="磷光"),             # last 现在是刚分出来的 #2
            step("BRANCH", source_type="seed", new_word="冰晶"),
            step("EXTEND", vein_id="last", new_word="雾凇"),
            step("MERGE", vein_a_id="#2", vein_b_id="last", new_word="菌林"),
        ])
        self.assertEqual((out["result"], len(out["steps"]), "stopped" in out), ("ok", 8, False))
        self.assertEqual([s["word"] for s in out["steps"]], ["冻土", "裂隙", "地热", "菌毯", "磷光", "冰晶", "雾凇", "菌林"])
        self.assertEqual([s["vein"] for s in out["steps"]], ["#1", "#1", "#1", "#2", "#2", "#3", "#3", "#4"])
        self.assertEqual((out["steps"][7]["kinship"], out["steps"][7]["resonance"]), ("异血", True))
        self.assertEqual((out["state"]["turn_used"], out["state"]["slots"]), (8, "2/3"))        # 状态只在最后给一次
        self.assertEqual(self.engine.conn.execute("SELECT COUNT(*) FROM action_logs WHERE note='先铺地。'").fetchone()[0], 1)

        out = self.call("take_action", world_id=wid, steps=[step("SOLIDIFY", vein_id="#4"), step("SEAL", closing_note="好了。")])
        self.assertEqual((out["result"], out["steps"][0]["unlocked"], out["bottle"]["code"]), ("sealed", "荧光森林", "永夜之境·001"))

    def test_stops_at_the_first_step_that_fails(self):
        wid = self.start("eternal_night", "寒")
        out = self.call("take_action", world_id=wid, steps=[
            step("EXTEND", vein_id="#1", new_word="冻土"),
            step("EXTEND", vein_id="#1", new_word="苔藓"),               # 无源不生：受阻
            step("EXTEND", vein_id="#1", new_word="裂隙"),               # 不会执行
        ])
        self.assertEqual((out["result"], out["stopped"], out["not_run"]), ("stopped", "第 2 步没有成立", 1))
        self.assertEqual((out["steps"][1]["result"], out["steps"][1]["kind"], out["steps"][1]["retries_used"]),
                         ("blocked", "rule_blocked", "1/2"))
        self.assertEqual((out["state"]["turn_used"], out["state"]["veins"][0]["path"]), (1, "寒 → 冻土"))

        out = self.call("take_action", world_id=wid, steps=[step("SOLIDIFY", vein_id="#1")])     # 第一步就不成立
        self.assertEqual((out["result"], out["steps"][0]["code"]), ("precondition_failed", "below_threshold"))
        out = self.call("take_action", world_id=wid, steps=[step("EXTEND", vein_id="last", new_word="裂隙")])
        self.assertEqual(out["steps"][0]["code"], "no_last_vein")
        self.assertEqual(self.call("take_action", world_id=wid, steps=[])["code"], "bad_steps")
        self.assertEqual(self.call("take_action", world_id=wid, steps=[step("EXTEND")] * 9)["code"], "bad_steps")

    def test_stops_after_a_mutation(self):
        wid = self.start("garden_of_time", "循环")
        out = self.call("take_action", world_id=wid, steps=[
            step("EXTEND", vein_id="#1", new_word="甲"), step("EXTEND", vein_id="#1", new_word="乙"),
            step("BRANCH", source_type="seed", new_word="丙"),            # 第 3 回合末：衰老落在 #1
            step("EXTEND", vein_id="#1", new_word="冻土"),                # 末端已经变了，留给玩家重新决定
        ])
        self.assertEqual((out["result"], out["not_run"]), ("stopped", 1))
        self.assertIn("蜕变", out["stopped"])
        self.assertEqual(out["steps"][2]["mutation"], {"type": "衰老", "vein": "#1", "from": "乙", "word": "枯乙", "tags": ["时", "死"]})
        self.assertEqual(out["state"]["shift"]["type"], "结晶")

    def test_single_action_still_works(self):
        wid = self.start("free", "石")
        out = self.call("take_action", world_id=wid, action="EXTEND", params={"vein_id": 1, "new_word": "甲"})
        self.assertEqual((out["result"], "steps" in out, out["state"]["turn_used"]), ("ok", False, 1))


if __name__ == "__main__":
    unittest.main()
