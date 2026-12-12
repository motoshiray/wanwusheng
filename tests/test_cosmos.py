# -*- coding: utf-8 -*-
"""第四章「未知万象」：8 条图鉴各一条走得通的路（用正式配置）。法则坍缩本身的机制测试在 test_law.py。"""

import os
import sys
import unittest
import warnings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
warnings.simplefilter("ignore", ResourceWarning)

from wanwusheng.engine import Engine, vein_rule_gaps, vein_rules_ok  # noqa: E402
from wanwusheng.judge import MockJudge  # noqa: E402

UC = "unwritten_cosmos"


def ext(vein, word):
    return ("EXTEND", {"vein_id": vein, "new_word": word})


def seed_branch(word):
    return ("BRANCH", {"source_type": "seed", "new_word": word})


def branch(source, word):
    return ("BRANCH", {"source_word": source, "new_word": word})


def merge(a, b, word):
    return ("MERGE", {"vein_a_id": a, "vein_b_id": b, "new_word": word})


def solid(vein):
    return ("SOLIDIFY", {"vein_id": vein})


class Reachability(unittest.TestCase):
    def run_game(self, seed, words, imagery, steps, expect, max_turns, engine=None, relic=None):
        e = engine or Engine(":memory:", MockJudge())
        e.judge.words.update(words)
        e.judge.imagery_map.update(imagery)
        s = e.start_world(UC, seed, relic_creation_id=relic)["state"]
        outs = []
        for action, params in steps:
            out = e.take_action(s["world_id"], action, dict(params))
            self.assertEqual(out["result"], "ok", "%s %s → %s" % (action, params, out.get("message")))
            outs.append(out)
        got = [o["detail"]["codex_unlocked"]["id"] for o in outs if (o.get("detail") or {}).get("codex_unlocked")]
        self.assertEqual(got, expect)
        self.assertLessEqual(outs[-1]["state"]["turn"]["used"], max_turns)
        return e, outs

    def test_chapter_loads(self):
        e = Engine(":memory:", MockJudge())
        s = e.start_world(UC, "界石")["state"]
        self.assertEqual((s["chapter"]["name"], s["rule"]["title"], s["law"]), ("未知万象", "法则坍缩", None))
        self.assertEqual([c["id"] for c in s["codex_clues"]], ["UC-0%d" % i for i in range(1, 9)])

    def test_uc01_stone_falls_up(self):
        _, outs = self.run_game("界石", {"岩": ["土"], "天穹": ["风"], "逆坠之石": ["土"]}, {"逆坠之石": ["UC-01"]},
                                [ext(1, "岩"), seed_branch("天穹"), merge(1, 2, "逆坠之石"), solid(3)], ["UC-01"], 4)
        self.assertTrue(outs[2]["detail"]["law"])

    def test_uc02_box_holds_the_sky(self):
        self.run_game("矛盾", {"匣": ["器"], "天穹": ["风"], "方寸天地": ["器", "风"], "纳穹之匣": ["器"]}, {"纳穹之匣": ["UC-02"]},
                      [ext(1, "匣"), seed_branch("天穹"), merge(1, 2, "方寸天地"), ext(3, "纳穹之匣"), solid(3)], ["UC-02"], 5)

    def test_uc03_lamp_lit_by_its_shadow(self):
        self.run_game("矛盾", {"微光": ["光"], "黑影": ["暗"], "明影之灯": ["光", "暗"]}, {"明影之灯": ["UC-03"]},
                      [ext(1, "微光"), seed_branch("黑影"), merge(1, 2, "明影之灯"), solid(3)], ["UC-03"], 4)

    def test_uc04_fruit_that_does_not_lessen(self):
        words = {"果实": ["生"], "刀": ["器"], "剖果": ["生"], "半果": ["生"], "不减之果": ["生"]}
        self.run_game("律尺", words, {"不减之果": ["UC-04"]},
                      [ext(1, "果实"), seed_branch("刀"), merge(1, 2, "剖果"), branch("果实", "半果"), ext(4, "不减之果"), solid(4)],
                      ["UC-04"], 6)
        # 先分枝、后立律也算：要的只是「本局已立律」和「从词脉的词上分出去」。
        self.run_game("律尺", dict(words, 枝=["生"]), {"不减之果": ["UC-04"]},
                      [ext(1, "果实"), branch("果实", "半果"), seed_branch("刀"), merge(1, 3, "剖果"), ext(2, "不减之果"), solid(2)],
                      ["UC-04"], 6)

    def test_uc05_mirror_of_two_truths(self):
        _, outs = self.run_game("矛盾", {"镜": ["器"], "倒影": ["暗"], "双真之镜": ["器"]}, {"双真之镜": ["UC-05"]},
                                [ext(1, "镜"), seed_branch("倒影"), merge(1, 2, "双真之镜"), solid(3)], ["UC-05"], 4)
        self.assertTrue(outs[2]["detail"]["codex_resonance"])

    def test_uc06_corridor_without_a_back(self):
        words = {"墙": ["器"], "回廊": ["器"], "背面": ["虚"], "莫比乌斯": ["器"], "无背回廊": ["器"]}
        img = {"无背回廊": ["UC-06"], "莫比乌斯": ["UC-06"]}
        self.run_game("界石", words, img, [ext(1, "墙"), ext(1, "回廊"), seed_branch("背面"), merge(1, 2, "莫比乌斯"),
                                         ext(3, "无背回廊"), solid(3)], ["UC-06"], 6)
        # 立律那一步就落成的回廊不算：要在新法则底下再走一步。
        e, outs = self.run_game("界石", dict(words, 长廊=["器"]), img,
                                [ext(1, "墙"), ext(1, "回廊"), ext(1, "长廊"), seed_branch("背面"), merge(1, 2, "莫比乌斯"), solid(3)],
                                [], 6)
        nudge = outs[-1]["detail"]["nudge"]
        self.assertEqual((nudge["codex_id"], nudge["kind"], nudge["count"]), ("UC-06", "post_law", 1))

    def test_uc07_twin_stars_with_no_first(self):
        words = {"晨星": ["光"], "暮星": ["暗"], "双星": ["光"], "星尘": ["风"], "无初双星": ["光"]}
        self.run_game("永恒", words, {"无初双星": ["UC-07"]},
                      [ext(1, "晨星"), seed_branch("暮星"), merge(1, 2, "双星"), seed_branch("星尘"), merge(3, 4, "无初双星"),
                       solid(5)], ["UC-07"], 6)

    def test_uc08_law_core_needs_a_relic(self):
        e = Engine(":memory:", MockJudge({"刻度": ["器"], "年轮": ["时"]}))
        wid = e.start_world("free", "钟")["state"]["world_id"]
        for action, params in [ext(1, "刻度"), ext(1, "年轮"), solid(1)]:
            e.take_action(wid, action, dict(params))
        relic = e.take_action(wid, "SEAL", {})["bottle"]["relic_candidates"][0]["creation_id"]
        words = {"晶": ["土"], "理": ["虚"], "律晶": ["土"], "万象律核": ["器"]}
        steps = [ext(1, "晶"), seed_branch("理"), merge(1, 2, "律晶"), ext(3, "万象律核"), solid(3)]
        self.run_game(None, words, {"万象律核": ["UC-08"]}, steps, ["UC-08"], 5, engine=e, relic=relic)
        _, outs = self.run_game("矛盾", words, {"万象律核": ["UC-08"]}, steps, [], 5)      # 没取种：擦肩
        self.assertEqual(outs[-1]["detail"]["nudge"]["kind"], "relic")

    def test_seed_tags_never_decide_kinship(self):
        """种子是两条脉共有的，异血只比分开之后各自长的那一段：律尺【器】→ 刀【器】撞 律尺 → 果实【生】照样立律。"""
        _, outs = self.run_game("律尺", {"刀": ["器"], "果实": ["生"], "剖果": ["生"]}, {},
                                [ext(1, "刀"), seed_branch("果实"), merge(1, 2, "剖果")], [], 3)
        self.assertEqual((outs[2]["detail"]["kinship"], bool(outs[2]["detail"].get("law"))), ("异血", True))
        # 真正的近亲：一边新长的标签全被另一边包住（沃土【土】果树【生】对 石刃【土】）。
        _, outs = self.run_game("界石", {"沃土": ["土"], "果树": ["生"], "石刃": ["土"], "剖开的果": ["生"]}, {},
                                [ext(1, "沃土"), ext(1, "果树"), seed_branch("石刃"), merge(1, 2, "剖开的果")], [], 4)
        self.assertEqual((outs[3]["detail"]["kinship"], outs[3]["detail"].get("law_missed")), ("近亲", True))

    def test_branching_from_the_seed_is_not_the_fruit_split(self):
        """Gemini 稿里的 UC-04 路线（立律后从永驻种子分枝再长果）只会擦肩：要从词脉的词上分出去。"""
        words = {"果实": ["生"], "裂隙": ["虚"], "剖果": ["生"], "青果": ["生"], "不减之果": ["生"]}
        _, outs = self.run_game("律尺", words, {"不减之果": ["UC-04"]},
                                [ext(1, "果实"), seed_branch("裂隙"), merge(1, 2, "剖果"), seed_branch("青果"),
                                 ext(4, "不减之果"), solid(4)], [], 6)
        nudge = outs[-1]["detail"]["nudge"]
        self.assertEqual((nudge["codex_id"], nudge["kind"], nudge["count"]), ("UC-04", "structure", 1))

    def test_nothing_unlocks_before_the_law(self):
        _, outs = self.run_game("界石", {"岩": ["土"], "逆坠之石": ["土"]}, {"逆坠之石": ["UC-01"]},
                                [ext(1, "岩"), ext(1, "逆坠之石"), solid(1)], [], 3)
        self.assertEqual(outs[-1]["detail"]["nudge"]["kind"], "law")

    def test_gaps_agree_with_rules(self):
        e = Engine(":memory:", MockJudge())
        last = {"sig_a": ["土"], "sig_b": ["器"]}
        checked = 0
        for entry in e.chapters[UC]["codex"]:
            for depth in (0, 1, 2):
                for length in (3, 4, 5):
                    for tags in ([], ["土"], ["器"], ["暗"], ["生"], ["土", "器", "暗", "生"]):
                        for law_active, post_law in ((False, False), (True, False), (True, True)):
                            for has_relic in (False, True):
                                for branched in (False, True):
                                    info = {"merge_depth": depth, "distinct_ok": True, "total_len": length,
                                            "active_tags": tags, "relic_tags": [], "last_merge": last if depth else None,
                                            "mutations": [], "law_active": law_active, "post_law": post_law,
                                            "has_relic": has_relic, "branched": branched}
                                    gaps = vein_rule_gaps(entry["vein_rules"], info)
                                    self.assertEqual(not gaps, vein_rules_ok(entry["vein_rules"], info), (entry["id"], info))
                                    checked += 1
        self.assertGreater(checked, 3000)


if __name__ == "__main__":
    unittest.main()
