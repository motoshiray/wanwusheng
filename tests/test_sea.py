# -*- coding: utf-8 -*-
"""第三章「遗忘之海」：久置则忘的机制，以及 8 条图鉴各一条走得通的路。"""

import json
import os
import sys
import tempfile
import unittest
import warnings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
warnings.simplefilter("ignore", ResourceWarning)

from wanwusheng import viewer  # noqa: E402
from wanwusheng.engine import Engine, vein_rule_gaps, vein_rules_ok  # noqa: E402
from wanwusheng.judge import MockJudge  # noqa: E402
from wanwusheng.server import render  # noqa: E402

SO = "sea_of_oblivion"
LETTERS = {"甲": ["忆"], "乙": ["土"], "丙": ["虚"], "丁": ["水"], "戊": ["声"], "己": ["土"], "庚": ["风"], "辛": ["灵"],
           "壬": ["梦"], "癸": ["器"]}


def make(words=None, imagery=None, blocked=None):
    judge = MockJudge(dict(LETTERS, **(words or {})), blocked=blocked, imagery_map=imagery)
    return Engine(":memory:", judge), judge


def play(tc, e, wid, steps):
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


def branch(source, word, vein=None):
    return ("BRANCH", dict({"source_word": source, "new_word": word}, **({"vein_id": vein} if vein else {})))


def solid(vein):
    return ("SOLIDIFY", {"vein_id": vein})


def merge(a, b, word):
    return ("MERGE", {"vein_a_id": a, "vein_b_id": b, "new_word": word})


def vein(state, label):
    return next(v for v in state["veins"] if v["vein_id"] == label)


class Mechanics(unittest.TestCase):
    def test_a_neglected_vein_forgets_its_oldest_word(self):
        e, _ = make()
        s = e.start_world(SO, "海")["state"]
        wid = s["world_id"]
        self.assertEqual(s["rule"]["title"], "久置则忘")
        self.assertIn("满 3 回合", s["rule"]["text"])
        self.assertEqual(s["veins"][0]["stall"], {"count": 0, "limit": 3, "next_to_fade": None})   # 只有种子，无可再忘
        outs = play(self, e, wid, [ext(1, "甲"), ext(1, "乙"), seed_branch("丙"), ext(2, "丁")])
        self.assertTrue(all("faded" not in o for o in outs))
        self.assertEqual(vein(outs[1]["state"], "#1")["stall"], {"count": 0, "limit": 3, "next_to_fade": "甲"})
        self.assertEqual(vein(outs[2]["state"], "#1")["stall"]["count"], 1)       # 从永驻种子分枝，不算照看 #1
        self.assertEqual(vein(outs[3]["state"], "#1")["stall"]["count"], 2)

        out = play(self, e, wid, [ext(2, "戊")])[0]                                # 第 5 回合末：#1 搁置满 3
        self.assertEqual(out["faded"], [{"vein_id": "#1", "word": "甲", "tags": ["忆"], "lost_tags": ["忆"],
                                         "total_len": 2, "after": 3}])
        self.assertIn("「甲」从它的来路上褪去了", out["message"])
        v1, v2 = vein(out["state"], "#1"), vein(out["state"], "#2")
        self.assertEqual((v1["path"], v1["total_len"], v1["new_len"], v1["active_tags"], v1["can_solidify"]),
                         ("海 → 〔甲〕 → 乙", 2, 2, ["水", "土"], False))              # 全长少一，新生数不变，血统里没有【忆】了
        self.assertEqual(v1["stall"], {"count": 0, "limit": 3, "next_to_fade": None})   # 只剩种子和末端
        self.assertEqual([n.get("faded", False) for n in v1["nodes"]], [False, True, False])
        self.assertEqual((v2["path"], v2["stall"]["count"]), ("海 → 丙 → 丁 → 戊", 0))

        self.assertEqual(e.take_action(wid, "SOLIDIFY", {"vein_id": 1})["code"], "below_threshold")
        self.assertEqual(e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "甲"})["code"], "repeat_word")  # 忘了，但它还在路上
        done = play(self, e, wid, [ext(1, "己"), solid(1)])[1]
        c = done["state"]["creations"][0]
        self.assertEqual((c["path"], c["total_len"], c["active_tags"]), ("海 → 〔甲〕 → 乙 → 己", 3, ["水", "土"]))
        log = e.conn.execute("SELECT turn, result_status FROM action_logs WHERE world_id=? AND action='FADE'", (wid,)).fetchall()
        self.assertEqual([tuple(r) for r in log], [(5, "ok")])

    def test_what_counts_as_tending_a_vein(self):
        e, _ = make(blocked={("乙", "坏"): ("broken", "接不上")})
        wid = e.start_world(SO, "海")["state"]["world_id"]
        outs = play(self, e, wid, [ext(1, "甲"), ext(1, "乙"), seed_branch("丙"), branch("甲", "丁"), ext(3, "戊")])
        st = outs[3]["state"]                                    # 第 4 回合：从 #1 的「甲」上分枝，#1 算被照看到
        self.assertEqual([vein(st, v)["stall"]["count"] for v in ("#1", "#2", "#3")], [0, 1, 0])
        st = outs[4]["state"]
        self.assertEqual([vein(st, v)["stall"]["count"] for v in ("#1", "#2", "#3")], [1, 2, 0])
        self.assertEqual(vein(st, "#3")["path"], "海 → 甲 → 丁 → 戊")

        for expect in ("blocked", "blocked", "idle_turn"):       # 第 6 回合空转：谁也没被照看
            out = e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "坏"})
            self.assertEqual(out["result"], expect)
        self.assertNotIn("faded", out)                           # #2 满 3，可它只有种子和末端，无可再忘
        st = out["state"]
        self.assertEqual([vein(st, v)["stall"]["count"] for v in ("#1", "#2", "#3")], [2, 0, 1])

        out = play(self, e, wid, [solid(3)])[0]                  # 第 7 回合定型 #3：#1 又被搁了一回合，忘了「甲」
        self.assertEqual([(f["vein_id"], f["word"]) for f in out["faded"]], [("#1", "甲")])
        self.assertEqual(out["state"]["creations"][0]["path"], "海 → 甲 → 丁 → 戊")      # 遗忘是各脉各自的事
        self.assertEqual(vein(out["state"], "#1")["path"], "海 → 〔甲〕 → 乙")

    def test_memory_is_per_vein_and_new_veins_inherit_it(self):
        e, _ = make()
        wid = e.start_world(SO, "海")["state"]["world_id"]
        outs = play(self, e, wid, [ext(1, "甲"), ext(1, "乙"), branch("乙", "丙"), ext(1, "丁"), ext(1, "戊"), ext(1, "己")])
        out = outs[5]                                            # #2 分出去之后一直没人管，第 6 回合末忘了「甲」
        self.assertEqual([(f["vein_id"], f["word"]) for f in out["faded"]], [("#2", "甲")])
        self.assertEqual(vein(out["state"], "#1")["path"], "海 → 甲 → 乙 → 丁 → 戊 → 己")   # 共用这个词的 #1 还记得
        self.assertEqual((vein(out["state"], "#2")["path"], vein(out["state"], "#2")["total_len"]), ("海 → 〔甲〕 → 乙 → 丙", 3))

        refused = e.take_action(wid, "BRANCH", {"source_word": "甲", "vein_id": 2, "new_word": "庚"})
        self.assertEqual((refused["result"], refused["code"]), ("precondition_failed", "faded_source"))
        out = play(self, e, wid, [branch("乙", "庚", vein=2)])[0]       # 从 #2 上分枝：新枝继承 #2 的遗忘
        v3 = vein(out["state"], "#3")
        self.assertEqual((v3["path"], v3["total_len"], v3["new_len"], v3["active_tags"]),
                         ("海 → 〔甲〕 → 乙 → 庚", 3, 1, ["水", "土", "风"]))
        self.assertEqual(vein(out["state"], "#2")["stall"]["count"], 0)       # 被用作分枝源，算照看

        out = play(self, e, wid, [merge(1, 3, "辛")])[0]                # 融合：两边忘掉的都算忘了
        v4 = vein(out["state"], "#4")
        self.assertIn("〔甲〕", v4["path"])
        self.assertEqual((v4["total_len"], v4["active_tags"]), (6, ["水", "土", "风", "声", "灵"]))       # #1 自己还记得「甲」，融合之后也算忘了
        info = e._vein_info(e._world(wid), e._nodes(wid), e._one("SELECT * FROM veins WHERE world_id=? AND label=4", wid))
        self.assertEqual((info["faded_count"], info["branched"]), (1, True))

    def test_nothing_fades_outside_the_chapter(self):
        e, _ = make()
        wid = e.start_world("free", "水")["state"]["world_id"]
        outs = play(self, e, wid, [ext(1, "甲"), ext(1, "乙"), seed_branch("丙"), ext(2, "丁"), ext(2, "戊"), ext(2, "己")])
        self.assertTrue(all("faded" not in o for o in outs))
        self.assertNotIn("stall", outs[-1]["state"]["veins"][0])
        self.assertEqual(vein(outs[-1]["state"], "#1")["path"], "水 → 甲 → 乙")

    def test_gaps_agree_with_rules(self):
        e, _ = make()
        last = {"sig_a": ["水", "生"], "sig_b": ["水", "声"]}
        tagsets = [["水"], ["水", "声"], ["水", "梦", "生"], ["水", "土"], ["水", "忆", "生"], ["水", "虚"], ["水", "土", "虚"],
                   ["水", "器", "虚"], ["水", "器", "虚", "忆"], ["水", "声", "生", "忆"], ["水", "忆"]]
        checked = 0
        for entry in e.chapters[SO]["codex"]:
            for depth in (0, 1):
                for length in (2, 3, 4):
                    for tags in tagsets:
                        for faded in (0, 1, 2):
                            for branched in (False, True):
                                for relic in ([], ["时"], ["忆", "时"]):
                                    for distinct in (True, False):
                                        info = {"merge_depth": depth, "distinct_ok": distinct, "total_len": length,
                                                "active_tags": tags, "relic_tags": relic, "last_merge": last if depth else None,
                                                "mutations": [], "faded_count": faded, "branched": branched}
                                        gaps = vein_rule_gaps(entry["vein_rules"], info)
                                        self.assertEqual(not gaps, vein_rules_ok(entry["vein_rules"], info), (entry["id"], info))
                                        for _, text in gaps:      # 提示不点名标签，也不报数字
                                            self.assertFalse(any(ch.isdigit() for ch in text) or "【" in text, text)
                                        checked += 1
        self.assertGreater(checked, 5000)


class Reachability(unittest.TestCase):
    """8 条图鉴各一条走得通的路，全部在 15 回合内。"""

    def run_game(self, seed, words, imagery, steps, expect, max_turns, engine=None, relic=None):
        e = engine or make()[0]
        e.judge.words.update(words)
        e.judge.imagery_map.update(imagery)
        s = e.start_world(SO, seed, relic_creation_id=relic)["state"]
        outs = play(self, e, s["world_id"], steps)
        got = [o["detail"]["codex_unlocked"]["id"] for o in outs if (o.get("detail") or {}).get("codex_unlocked")]
        self.assertEqual(got, expect)
        self.assertLessEqual(outs[-1]["state"]["turn"]["used"], max_turns)
        return e, s["world_id"], outs

    def test_so01_nameless_shell(self):
        self.run_game("回声", {"潮汐": ["水"], "失名之贝": ["器"]}, {"失名之贝": ["SO-01"]},
                      [ext(1, "潮汐"), ext(1, "失名之贝"), solid(1)], ["SO-01"], 3)

    def test_so02_dream_jellyfish_must_leave_a_vein(self):
        words = {"夜海": ["水"], "游梦": ["梦"], "浮梦水母": ["生"], "浅海": ["水"]}
        img = {"浮梦水母": ["SO-02"]}
        self.run_game("梦", words, img, [ext(1, "夜海"), branch("夜海", "游梦"), ext(2, "浮梦水母"), solid(2)], ["SO-02"], 4)
        # 一直长在主脉上，或从永驻种子直接分枝，都不算「分出去」：擦肩，提示差在长法。
        for steps in ([ext(1, "夜海"), ext(1, "浮梦水母"), solid(1)], [seed_branch("浅海"), ext(2, "浮梦水母"), solid(2)]):
            _, _, outs = self.run_game("梦", words, img, steps, [], 3)
            nudge = outs[-1]["detail"]["nudge"]
            self.assertEqual((nudge["codex_id"], nudge["kind"], nudge["count"]), ("SO-02", "structure", 1))
            self.assertIn("分出去", nudge["text"])

    def test_so03_and_so05_in_one_game(self):
        """搁置 #1 的三回合里顺手做一条洗忆之潮；回来时碑上的字已经褪了。"""
        words = {"古铭": ["忆"], "石碑": ["土"], "空潮": ["虚"], "洗忆之潮": ["水"], "褪色沉碑": ["土"]}
        _, _, outs = self.run_game("海", words, {"洗忆之潮": ["SO-05"], "褪色沉碑": ["SO-03"]},
                                   [ext(1, "古铭"), ext(1, "石碑"), seed_branch("空潮"), ext(2, "洗忆之潮"), solid(2),
                                    ext(1, "褪色沉碑"), solid(1)], ["SO-05", "SO-03"], 7)
        self.assertEqual([(f["vein_id"], f["word"]) for f in outs[4]["faded"]], [("#1", "古铭")])
        self.assertEqual(outs[-1]["state"]["creations"][1]["path"], "海 → 〔古铭〕 → 石碑 → 褪色沉碑")

    def test_so03_needs_a_real_fade(self):
        words = {"石碑": ["土"], "褪色沉碑": ["土"]}
        _, _, outs = self.run_game("海", words, {"褪色沉碑": ["SO-03"]}, [ext(1, "石碑"), ext(1, "褪色沉碑"), solid(1)], [], 3)
        nudge = outs[-1]["detail"]["nudge"]
        self.assertEqual((nudge["kind"], nudge["count"]), ("faded_min", 1))
        self.assertIn("忘掉了一些", nudge["text"])

    def test_so04_memory_coral(self):
        self.run_game("记忆", {"沉海": ["水"], "虹贝": ["器"], "寄忆珊瑚": ["生"]}, {"寄忆珊瑚": ["SO-04"]},
                      [ext(1, "沉海"), ext(1, "虹贝"), ext(1, "寄忆珊瑚"), solid(1)], ["SO-04"], 4)

    def test_so05_no_sand(self):
        words = {"轻寂": ["虚"], "洗忆之潮": ["水"], "沙岸": ["土"]}
        self.run_game("海", words, {"洗忆之潮": ["SO-05"]}, [ext(1, "轻寂"), ext(1, "洗忆之潮"), solid(1)], ["SO-05"], 3)
        _, _, outs = self.run_game("海", words, {"洗忆之潮": ["SO-05"]},
                                   [ext(1, "沙岸"), ext(1, "轻寂"), ext(1, "洗忆之潮"), solid(1)], [], 4)
        self.assertEqual(outs[-1]["detail"]["nudge"]["kind"], "forbidden")

    def test_so06_forget_the_way_back(self):
        """先沾上【忆】，再靠搁置把它洗掉；之后还要长到全长 4。"""
        words = {"旧航忆": ["忆"], "迷雾": ["虚"], "低语": ["声"], "失名之贝": ["器"], "空卷": ["器"], "无岸航图": ["器"]}
        img = {"失名之贝": ["SO-01"], "无岸航图": ["SO-06"]}
        steps = [ext(1, "旧航忆"), ext(1, "迷雾"), seed_branch("低语"), ext(2, "失名之贝"), solid(2),
                 ext(1, "空卷"), ext(1, "无岸航图"), solid(1)]
        _, _, outs = self.run_game("海", words, img, steps, ["SO-01", "SO-06"], 8)
        self.assertEqual(outs[4]["faded"][0]["lost_tags"], ["忆"])
        self.assertEqual(outs[-1]["state"]["creations"][1]["active_tags"], ["水", "器", "虚"])
        # 种子自带【忆】的局里，这一页够不到：洗不掉种子。
        steps = [ext(1, "旧航忆"), ext(1, "海水"), seed_branch("低语"), ext(2, "失名之贝"), solid(2),
                 ext(1, "迷雾"), ext(1, "无岸航图"), solid(1)]
        _, _, outs = self.run_game("记忆", dict(words, 海水=["水"]), img, steps, ["SO-01"], 8)   # 贝不必沾水
        nudge = outs[-1]["detail"]["nudge"]
        self.assertEqual((nudge["codex_id"], nudge["kind"], nudge["count"]), ("SO-06", "forbidden", 1))

    def test_so07_whales_meet_before_anything_fades(self):
        words = {"古鲸": ["生"], "残歌": ["声"], "旧忆": ["忆"], "回响": ["忆"], "重逢鲸歌": ["声", "生"], "潮音": ["声"]}
        img = {"重逢鲸歌": ["SO-07"]}
        _, _, outs = self.run_game("海", words, img,
                                   [ext(1, "古鲸"), seed_branch("残歌"), ext(1, "旧忆"), ext(2, "回响"),
                                    merge(1, 2, "重逢鲸歌"), solid(3)], ["SO-07"], 6)
        self.assertEqual((outs[4]["detail"]["kinship"], outs[4]["detail"]["codex_resonance"]), ("异血", True))
        # 一条脉被搁到忘了词：歌还能合，但那一页要的是一样都没丢的。
        _, _, outs = self.run_game("海", words, img,
                                   [ext(1, "古鲸"), ext(1, "旧忆"), seed_branch("残歌"), ext(2, "回响"), ext(2, "潮音"),
                                    merge(1, 2, "重逢鲸歌"), solid(3)], [], 7)
        self.assertEqual(outs[4]["faded"][0]["word"], "古鲸")
        self.assertFalse(outs[5]["detail"]["codex_resonance"])
        self.assertIn("一样都没丢", outs[-1]["detail"]["nudge"]["text"])

    def test_sea_creatures_need_no_water_word(self):
        """盲测里四个瞄着图鉴做的造物只因为血统缺【水】没点化：这一章本来就是海，除了潮，不再要求路上有水的词。"""
        # 承宵的无字碑：记忆 → 刻痕 → 石碑 → 无字碑，晾到忘了刻痕。
        words = {"刻痕": ["忆"], "石碑": ["土"], "无字碑": ["土"], "低语": ["声"], "海螺": ["生"]}
        e, _, outs = self.run_game("记忆", words, {"无字碑": ["SO-03"], "海螺": ["SO-01"]},
                                   [ext(1, "刻痕"), ext(1, "石碑"), ext(1, "无字碑"), seed_branch("低语"), ext(2, "海螺"),
                                    solid(2), solid(1)], ["SO-01", "SO-03"], 7)
        self.assertEqual(outs[-1]["state"]["creations"][1]["active_tags"], ["土", "忆"])
        self.assertEqual(set(e.judge.imagery_chapters), {"遗忘之海"})          # 意象裁判知道这是哪一章
        # Gemini 的鲸歌：种子「梦」，路上没有【忆】。
        words = {"白鲸": ["生"], "旧歌": ["声"], "余音": ["声"], "鲸歌": ["声", "生"]}
        self.run_game("梦", words, {"鲸歌": ["SO-07"]},
                      [ext(1, "白鲸"), seed_branch("旧歌"), ext(2, "余音"), merge(1, 2, "鲸歌"), solid(3)], ["SO-07"], 5)

    def test_so08_pearl_carries_time_across_three_chapters(self):
        e, _ = make({"刻度": ["器"], "年轮": ["时"]})
        wid = e.start_world("free", "钟")["state"]["world_id"]
        play(self, e, wid, [ext(1, "刻度"), ext(1, "年轮"), solid(1)])
        bottle = e.take_action(wid, "SEAL", {})["bottle"]
        relic = bottle["relic_candidates"][0]["creation_id"]

        words = {"落季": ["生"], "深海": ["水"], "潮声": ["水"], "海螺": ["声"], "失名之贝": ["器"], "封忆": ["忆"], "遗岁之珠": ["器"]}
        steps = [ext(1, "落季"), ext(1, "深海"), seed_branch("潮声"), ext(2, "海螺"), ext(2, "失名之贝"),
                 ext(1, "封忆"), ext(1, "遗岁之珠"), solid(1)]
        _, wid3, outs = self.run_game(None, words, {"遗岁之珠": ["SO-08"]}, steps, ["SO-08"], 8, engine=e, relic=relic)
        self.assertEqual((outs[4]["faded"][0]["word"], outs[4]["faded"][0]["lost_tags"]), ("落季", ["生"]))
        pearl = outs[-1]["state"]["creations"][0]
        self.assertEqual((pearl["active_tags"], pearl["relic_tags"]), (["水", "忆", "器"], ["时", "器"]))
        self.assertEqual(pearl["path"], "年轮 → 〔落季〕 → 深海 → 封忆 → 遗岁之珠")

        # 把珠带回永夜：遗痕里必有【忆】和【时】，三章接得上。
        sealed = e.take_action(wid3, "SEAL", {})["bottle"]
        pearl_id = next(c["creation_id"] for c in sealed["relic_candidates"] if c["canonical_word"] == "遗岁之珠")
        night = e.start_world("eternal_night", relic_creation_id=pearl_id)["state"]
        self.assertTrue({"忆", "时"} <= set(night["seed"]["relic_tags"]))

        # 没有带【时】的遗痕，同样的长法只是擦肩。
        _, _, outs = self.run_game("海", dict(words, 海沟=["水"]), {"遗岁之珠": ["SO-08"]},
                                   [ext(1, "落季"), ext(1, "海沟")] + steps[2:], [], 8)     # 另开一个存档：那一页还没解开
        nudge = outs[-1]["detail"]["nudge"]
        self.assertEqual(nudge["kind"], "relic")


class SealedHints(unittest.TestCase):
    def test_the_hint_revealed_is_the_one_that_was_missing(self):
        words = {"浅湾": ["水"], "礁盘": ["土"], "珊瑚": ["生"], "枝丛": ["生"], "海扇": ["生"]}
        e, _ = make(words, {"珊瑚": ["SO-04"], "枝丛": ["SO-04"], "海扇": ["SO-04"]})
        entry = next(x for x in e.chapters[SO]["codex"] if x["id"] == "SO-04")
        shape, blood = entry["hints"]

        def game(seed, steps):
            wid = e.start_world(SO, seed)["state"]["world_id"]
            outs = play(self, e, wid, steps)
            return outs[-1], e.take_action(wid, "SEAL", {})["bottle"]

        # 第一局：长法都对，只差一样血统 → 封瓶后揭的是讲血统的那条，不是它已经做对的那条。
        out, bottle = game("海", [ext(1, "浅湾"), ext(1, "礁盘"), ext(1, "珊瑚"), solid(1)])
        self.assertEqual((out["detail"]["nudge"]["kind"], out["detail"]["near_miss"]), ("required", True))
        self.assertEqual([h["hint"] for h in bottle["revealed_hints"]], [blood])
        clue = next(c for c in e.view_codex(SO)["chapters"][0]["entries"] if c["id"] == "SO-04")
        self.assertEqual(clue["hints"], [blood])
        # 第二局：血统齐了，短了一截 → 揭剩下那条。
        out, bottle = game("记忆", [ext(1, "浅湾"), ext(1, "枝丛"), solid(1)])
        self.assertEqual(out["detail"]["nudge"]["kind"], "length")
        self.assertEqual([h["hint"] for h in bottle["revealed_hints"]], [shape])
        clue = next(c for c in e.view_codex(SO)["chapters"][0]["entries"] if c["id"] == "SO-04")
        self.assertEqual(clue["hints"], [shape, blood])
        # 两条都揭过了：再擦肩只有当下的方向提示，封瓶不再揭。
        out, bottle = game("海", [ext(1, "礁盘"), ext(1, "海扇"), solid(1)])
        self.assertEqual((bool(out["detail"].get("nudge")), out["detail"]["near_miss"], bottle["revealed_hints"]), (True, False, []))

    def test_notes_on_failed_steps_stay_out_of_the_bottle(self):
        e, _ = make(blocked={("海", "坏"): ("broken", "接不上")})
        wid = e.start_world(SO, "海")["state"]["world_id"]
        self.assertEqual(e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "坏"}, note="这句不该留下。")["result"], "blocked")
        e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "丁"}, note="先有水。")
        play(self, e, wid, [ext(1, "乙"), solid(1)])
        bottle = e.take_action(wid, "SEAL", {})["bottle"]
        self.assertEqual([n["note"] for n in bottle["notes"]], ["先有水。"])


class Surfaces(unittest.TestCase):
    def test_brief_state_and_steps_stop_on_fade(self):
        e, _ = make()
        call = lambda tool, **args: json.loads(render(e, tool, args))     # noqa: E731
        wid = call("start_world", chapter_id=SO, seed_word="海")["state"]["world_id"]
        step = lambda action, **params: {"action": action, "params": params}     # noqa: E731
        out = call("take_action", world_id=wid, steps=[
            step("EXTEND", vein_id=1, new_word="甲"), step("EXTEND", vein_id=1, new_word="乙"),
            step("BRANCH", source_type="seed", new_word="丙"), step("EXTEND", vein_id=2, new_word="丁")])
        self.assertEqual(out["result"], "ok")
        v1, v2 = out["state"]["veins"]
        self.assertEqual((v1["idle"], v1["fades"]), ("2/3", "甲"))
        self.assertNotIn("idle", v2)                                       # 刚被照看过的脉不占这两个字段
        out = call("take_action", world_id=wid, steps=[
            step("EXTEND", vein_id=2, new_word="戊"), step("EXTEND", vein_id=2, new_word="己")])
        self.assertEqual((out["result"], out["stopped"], out["not_run"]), ("stopped", "第 1 步之后有词褪色了", 1))
        self.assertEqual(out["steps"][0]["faded"], [{"vein": "#1", "word": "甲", "lost": "忆"}])
        self.assertEqual(out["state"]["veins"][0]["path"], "海 → 〔甲〕 → 乙")

    def test_viewer_marks_the_faded_node(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "t.sqlite")
        e = Engine(path, MockJudge(LETTERS))
        self.addCleanup(e.close)
        wid = e.start_world(SO, "海")["state"]["world_id"]
        play(self, e, wid, [ext(1, "甲"), ext(1, "乙"), seed_branch("丙"), ext(2, "丁"), ext(2, "戊")])
        r = viewer.Reader(path)
        self.addCleanup(r.close)
        live = viewer.api_active_world(r, {})
        fades = [ev for ev in live["dag"]["events"] if ev["action"] == "fade"]
        self.assertEqual([(ev["turn"], ev["vein"], ev["word"], ev["lost"]) for ev in fades], [(5, "#1", "甲", ["忆"])])
        marks = {n["word"]: n.get("faded_turn") for n in live["dag"]["nodes"]}
        self.assertEqual((marks["甲"], marks["乙"]), (5, None))
        self.assertEqual(live["state"]["veins"][0]["stall"]["next_to_fade"], None)
        self.assertEqual(viewer.CHAPTER_ORDINAL[SO], "第三章")


if __name__ == "__main__":
    unittest.main()
