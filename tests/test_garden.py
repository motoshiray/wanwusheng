# -*- coding: utf-8 -*-
"""第二章「时间花园」：周期蜕变的机制，以及 8 条图鉴各一条走得通的路。"""

import json
import os
import sys
import unittest
import warnings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
warnings.simplefilter("ignore", ResourceWarning)

from wanwusheng.engine import Engine, vein_rule_gaps, vein_rules_ok  # noqa: E402
from wanwusheng.judge import MockJudge  # noqa: E402

TG = "garden_of_time"


def make(words, imagery=None):
    judge = MockJudge(words, imagery_map=imagery)
    return Engine(":memory:", judge), judge


def play(tc, e, wid, steps):
    """steps: (动作, 参数)。每步都必须成立。返回每一步的结果。"""
    outs = []
    for action, params in steps:
        out = e.take_action(wid, action, dict(params))
        tc.assertEqual(out["result"], "ok", "%s %s → %s" % (action, params, out.get("message")))
        outs.append(out)
    return outs


def ext(vein, word):
    return ("EXTEND", {"vein_id": vein, "new_word": word})


def seed_branch(word):
    return ("BRANCH", {"source_type": "seed", "new_word": word})


def solid(vein, name=None):
    return ("SOLIDIFY", dict({"vein_id": vein}, **({"display_name": name} if name else {})))


def merge(a, b, word):
    return ("MERGE", {"vein_a_id": a, "vein_b_id": b, "new_word": word})


def filler(a, b, vein):
    """一条用来占回合的小脉：从种子分枝、接一个词、定型，共 3 回合。"""
    return [seed_branch(a), ext(vein, b), solid(vein)]


class Mechanics(unittest.TestCase):
    def test_mutation_lands_on_the_oldest_active_vein(self):
        e, judge = make({"甲": ["土"], "乙": ["土"], "丙": ["水"], "丁": ["水"], "戊": ["风"]})
        s = e.start_world(TG, "循环")["state"]
        wid = s["world_id"]
        self.assertEqual(s["rule"]["title"], "周期蜕变")
        self.assertEqual(s["next_mutation"], {"at_end_of_turn": 3, "type": "衰老", "tags": ["时", "死"], "vein_id": "#1"})
        outs = play(self, e, wid, [ext(1, "甲"), seed_branch("丙"), ext(2, "丁")])
        self.assertNotIn("mutation", outs[1])
        m = outs[2]["mutation"]                              # 第 3 回合末：落在 #1（最早），不是刚动过的 #2
        self.assertEqual((m["type"], m["vein_id"], m["from"], m["new_word"], m["tags"]), ("衰老", "#1", "甲", "枯甲", ["时", "死"]))
        self.assertIn("时间动了一下", outs[2]["message"])
        st = outs[2]["state"]
        v1 = next(v for v in st["veins"] if v["vein_id"] == "#1")
        self.assertEqual((v1["path"], v1["total_len"], v1["new_len"]), ("循环 → 甲 → 枯甲", 3, 2))     # 不耗回合，但计入两个数
        self.assertEqual((st["turn"]["used"], set(v1["active_tags"])), (3, {"时", "虚", "土", "死"}))
        self.assertEqual(st["next_mutation"]["type"], "结晶")
        kinds = [r[0] for r in e.conn.execute("SELECT mutation FROM nodes WHERE world_id=? AND mutation IS NOT NULL", (wid,))]
        self.assertEqual(kinds, ["衰老"])

        # 把 #1 定型掉，下一次蜕变就落到 #2 上：蜕变可以引。
        outs = play(self, e, wid, [solid(1), ext(2, "乙"), ext(2, "戊")])
        m = outs[2]["mutation"]
        self.assertEqual((m["type"], m["vein_id"], m["new_word"], m["tags"]), ("结晶", "#2", "晶戊", ["时", "土"]))

    def test_mutation_is_skipped_when_nothing_is_active(self):
        e, _ = make({"甲": ["土"], "乙": ["土"]})
        wid = e.start_world(TG, "循环")["state"]["world_id"]
        outs = play(self, e, wid, [ext(1, "甲"), ext(1, "乙"), solid(1)])     # 第 3 回合定型了唯一的脉
        self.assertEqual(outs[2]["mutation"], {"type": "衰老", "skipped": True})
        self.assertIn("落空", outs[2]["message"])
        self.assertEqual(outs[2]["state"]["next_mutation"]["vein_id"], None)

    def test_judge_failure_falls_back_and_says_so(self):
        e, judge = make({"甲": ["土"], "乙": ["土"], "丙": ["土"]})
        wid = e.start_world(TG, "循环")["state"]["world_id"]
        judge.mutate_fails = 2                                                  # 两次都失败
        outs = play(self, e, wid, [ext(1, "甲"), ext(1, "乙"), ext(1, "丙")])
        m = outs[2]["mutation"]
        self.assertEqual((m["new_word"], m.get("fallback"), m["tags"]), ("残迹", True, ["时", "死"]))
        self.assertEqual(outs[2]["state"]["turn"]["used"], 3)                    # 玩家这一步照常成立

    def test_no_mutation_outside_the_chapter(self):
        e, _ = make({"甲": ["土"], "乙": ["土"], "丙": ["土"]})
        wid = e.start_world("free", "石")["state"]["world_id"]
        outs = play(self, e, wid, [ext(1, "甲"), ext(1, "乙"), ext(1, "丙")])
        self.assertTrue(all("mutation" not in o for o in outs))
        self.assertNotIn("next_mutation", outs[2]["state"])

    def test_gaps_agree_with_rules_including_mutation_conditions(self):
        e, _ = make({})
        last = {"sig_a": ["生", "时"], "sig_b": ["器", "虚"]}
        tagsets = [["时", "虚"], ["生", "死", "时"], ["水", "时", "虚"], ["土", "生", "时", "虚"], ["生", "风", "时", "虚"],
                   ["器", "土", "时", "虚"], ["土", "水", "生", "死", "时"], ["器", "土", "生", "忆", "时"]]
        marks = [[], ["衰老"], ["结晶"], ["逆转"], ["衰老", "结晶"], ["衰老", "再生"], ["再生"]]
        checked = 0
        for entry in e.chapters[TG]["codex"]:
            for depth in (0, 1, 2):
                for length in (3, 5, 7):
                    for tags in tagsets:
                        for m in marks:
                            for relic in ([], ["生"]):
                                info = {"merge_depth": depth, "distinct_ok": True, "total_len": length, "active_tags": tags,
                                        "relic_tags": relic, "last_merge": last if depth else None, "mutations": m}
                                gaps = vein_rule_gaps(entry["vein_rules"], info)
                                self.assertEqual(not gaps, vein_rules_ok(entry["vein_rules"], info), (entry["id"], info))
                                for _, text in gaps:      # 提示不点名蜕变型、标签与数字
                                    self.assertFalse(any(k in text for k in ("衰老", "结晶", "逆转", "再生")), text)
                                checked += 1
        self.assertGreater(checked, 5000)


class Reachability(unittest.TestCase):
    """8 条图鉴各一条走得通的路，全部在 15 回合内。蜕变词由假裁判按「枯/晶/返/苏 + 末端词」生成。"""

    def run_game(self, seed, words, imagery, steps, expect, max_turns, engine=None, relic=None):
        if engine:
            e = engine
            e.judge.words.update(words)
            e.judge.imagery_map.update(imagery)
        else:
            e, _ = make(words, imagery)
        s = (e.start_world(TG, relic_creation_id=relic) if relic else e.start_world(TG, seed))["state"]
        outs = play(self, e, s["world_id"], steps)
        last = outs[-1]
        self.assertEqual(last["detail"].get("codex_unlocked", {}).get("id"), expect, last["message"])
        self.assertLessEqual(last["state"]["turn"]["used"], max_turns)
        self.assertEqual(e.take_action(s["world_id"], "SEAL")["result"], "sealed")
        return e, outs

    def test_tg01_two_branches_of_one_root(self):
        # 同根两枝：一枝在第 3 回合末老去，另一枝从同一处分出去还活着，再融回一株。近亲也算——诗里写的就是同根。
        _, outs = self.run_game("春", {"花枝": ["生"], "蓓蕾": ["生"], "秋实": ["生"], "共生花": ["生"]}, {"共生花": ["TG-01"]},
                                [ext(1, "花枝"), ext(1, "蓓蕾"), ("BRANCH", {"source_word": "花枝", "new_word": "秋实"}),
                                 merge(1, 2, "共生花"), solid(3)], "TG-01", 5)
        self.assertEqual((outs[2]["mutation"]["type"], outs[2]["mutation"]["vein_id"]), ("衰老", "#1"))
        self.assertEqual(outs[3]["detail"]["kinship"], "近亲")

    def test_no_seed_is_a_silent_dead_end_for_a_common_entry(self):
        """常藏条目不该因为随机到某颗种子就从一开始没法做：种子自带的标签不撞任何常藏条目的禁用标签，
        除非那个禁用是这一章的玩法本身（躲开衰老带来的【死】）。"""
        e, _ = make({})
        ch = e.chapters[TG]
        for entry in ch["codex"]:
            if entry["tier"] != "常藏":
                continue
            for seed in ch["seeds"]:
                clash = set(seed["tags"]) & set(entry["vein_rules"]["forbidden_tags"])
                self.assertLessEqual(len([s for s in ch["seeds"] if set(s["tags"]) & set(entry["vein_rules"]["forbidden_tags"])]), 1,
                                     (entry["id"], seed["word"], clash))

    def test_tg02_river_waits_for_reversal(self):
        # 河是最早的那条脉，一路接住衰老、结晶，等到第 9 回合末的「逆转」；必须赶在第 12 回合的「再生」之前定型。
        words = {"溪流": ["水"], "河湾": ["水"], "长河": ["水"], "逆岁河": ["水"], "石": ["土"], "岸": ["土"], "砂": ["土"], "滩": ["土"]}
        _, outs = self.run_game("瞬间", words, {"逆岁河": ["TG-02"]},
                                [ext(1, "溪流"), ext(1, "河湾"), ext(1, "长河")] + filler("石", "岸", 2) + filler("砂", "滩", 3)
                                + [ext(1, "逆岁河"), solid(1)], "TG-02", 11)
        self.assertEqual([o["mutation"]["type"] for o in outs if "mutation" in o], ["衰老", "结晶", "逆转"])
        self.assertTrue(all(o["mutation"]["vein_id"] == "#1" for o in outs if "mutation" in o))

    def test_tg03_dodge_aging_then_catch_crystal(self):
        # #1 当替身接住「衰老」后定型离场；#2 从种子另起，等「结晶」落下。
        words = {"尘": ["土"], "灰": ["土"], "花粉": ["生"], "雨滴": ["水"], "悬露": ["水"], "凝时珀": ["土"]}
        _, outs = self.run_game("瞬间", words, {"凝时珀": ["TG-03"]},
                                [ext(1, "尘"), ext(1, "灰"), seed_branch("花粉"), solid(1), ext(2, "雨滴"), ext(2, "悬露"),
                                 ext(2, "凝时珀"), solid(2)], "TG-03", 8)
        hits = [(o["mutation"]["type"], o["mutation"]["vein_id"]) for o in outs if "mutation" in o]
        self.assertEqual(hits, [("衰老", "#1"), ("结晶", "#2")])

    def test_tg04_lightning_rod(self):
        # 不动 #1，让它当避雷针接住「衰老」；蝶从种子另起的两条脉融合而生。
        words = {"茧": ["生"], "蛹": ["生"], "幼翅": ["生"], "微风": ["风"], "返龄蝶": ["生", "风"]}
        _, outs = self.run_game("瞬间", words, {"返龄蝶": ["TG-04"]},
                                [seed_branch("茧"), ext(2, "蛹"), seed_branch("微风"), ext(2, "幼翅"), merge(2, 3, "返龄蝶"),
                                 solid(4)], "TG-04", 6)
        self.assertEqual(outs[2]["mutation"]["vein_id"], "#1")
        self.assertEqual(outs[4]["detail"]["kinship"], "异血")

    def test_tg05_hourglass(self):
        words = {"细沙": ["土"], "漏壶": ["器"], "未来": ["虚"], "候时漏": ["器", "虚"]}
        self.run_game("钟", words, {"候时漏": ["TG-05"]},
                      [ext(1, "细沙"), ext(1, "漏壶"), seed_branch("未来"), merge(1, 2, "候时漏"), solid(3)], "TG-05", 5)

    def test_tg06_island_from_aging_to_rebirth(self):
        # 岛在第 4 回合融成，之后一直是最早的那条脉，接住结晶、逆转，直到第 12 回合末的「再生」。
        words = {"礁石": ["土"], "沙洲": ["土"], "潮水": ["水"], "荒屿": ["土", "水"], "往复屿": ["土"],
                 "云": ["风"], "雨": ["水"], "雾": ["水"], "霭": ["水"], "星": ["光"], "辰": ["光"]}
        _, outs = self.run_game("循环", words, {"往复屿": ["TG-06"]},
                                [ext(1, "礁石"), ext(1, "沙洲"), seed_branch("潮水"), merge(1, 2, "荒屿")]
                                + filler("云", "雨", 4) + filler("雾", "霭", 5) + [seed_branch("星"), ext(6, "辰"),
                                                                                 ext(3, "往复屿"), solid(3)], "TG-06", 14)
        self.assertEqual([(o["mutation"]["type"], o["mutation"]["vein_id"]) for o in outs if "mutation" in o],
                         [("衰老", "#1"), ("结晶", "#3"), ("逆转", "#3"), ("再生", "#3")])

    def test_tg07_city_of_two_merges(self):
        words = {"砖": ["土"], "旧墙": ["忆"], "居民": ["生"], "街坊": ["生"], "街区": ["器", "生"], "钟声": ["声"],
                 "昨日城": ["器", "忆"]}
        _, outs = self.run_game("钟", words, {"昨日城": ["TG-07"]},
                                [ext(1, "砖"), ext(1, "旧墙"), seed_branch("居民"), ext(2, "街坊"), merge(1, 2, "街区"),
                                 seed_branch("钟声"), merge(3, 4, "昨日城"), solid(5)], "TG-07", 8)
        self.assertEqual([(o["mutation"]["type"], o["mutation"]["vein_id"]) for o in outs if "mutation" in o],
                         [("衰老", "#1"), ("结晶", "#3")])

    def test_tg08_almanac_from_an_heirloom(self):
        e, _ = make({"苗": ["生"], "树": ["生"]})
        wid = e.start_world("free", "种子")["state"]["world_id"]
        relic = play(self, e, wid, [ext(1, "苗"), ext(1, "树"), solid(1)])[-1]["detail"]["creation_id"]
        self.assertEqual(e.take_action(wid, "SEAL")["result"], "sealed")
        words = {"册页": ["器"], "花谱": ["忆"], "物候": ["虚"], "花历": ["器"], "续世历": ["器"],
                 "云": ["风"], "雨": ["水"], "雾": ["水"], "霭": ["水"], "星": ["光"], "辰": ["光"]}
        e, outs = self.run_game(None, words, {"续世历": ["TG-08"]},
                                [ext(1, "册页"), ext(1, "花谱"), seed_branch("物候"), merge(1, 2, "花历")]
                                + filler("云", "雨", 4) + filler("雾", "霭", 5) + [seed_branch("星"), ext(6, "辰"),
                                                                                 ext(3, "续世历"), solid(3)],
                                "TG-08", 14, engine=e, relic=relic)
        by = next(x for x in e.view_codex(TG)["chapters"][0]["entries"] if x["id"] == "TG-08")["unlocked_by"]
        self.assertEqual(by["relic_tags"], ["生"])                       # 【生】来自遗痕；【时】来自蜕变


if __name__ == "__main__":
    unittest.main()
