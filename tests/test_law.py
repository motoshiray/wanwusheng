# -*- coding: utf-8 -*-
"""第四章的机制「法则坍缩」：本局第一次异血融合立律。章节文案还没定，这里用一个只在测试里存在的章节。"""

import json
import os
import sys
import unittest
import warnings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
warnings.simplefilter("ignore", ResourceWarning)

from wanwusheng.engine import Engine, vein_rule_gaps, vein_rules_ok  # noqa: E402
from wanwusheng.judge import MockJudge, prompt_evolve, prompt_imagery, prompt_law  # noqa: E402
from wanwusheng.server import brief_state, run_steps  # noqa: E402

CH = "test_cosmos"
WORDS = {"岩": ["土"], "坠石": ["土"], "天井": ["风"], "逆坠之石": ["土"], "匣": ["器"], "灯": ["器"], "影": ["暗"],
         "镜": ["器"], "星": ["光"], "双星": ["光"], "核": ["器"], "苗": ["生"], "果": ["生"], "另一果": ["生"], "碎岩": ["土"]}


def rules(**kw):
    base = {"structure": "any", "distinct_parent_signatures": False, "min_total_len": 3, "required_tags": [],
            "forbidden_tags": [], "required_relic_tags": [], "requires_law_active": True}
    return dict(base, **kw)


def chapter():
    def entry(cid, tier, name, **kw):
        return {"id": cid, "tier": tier, "name": name, "clue": "（%s 的线索）" % name, "imagery": name,
                "vein_rules": rules(**kw), "hints": ["长法提示", "血统提示"]}
    return {
        "chapter_id": CH, "chapter_name": "未知万象", "rule_id": "law_collapse",
        "seeds": [{"word": "虚无", "tags": ["虚"]}, {"word": "界石", "tags": ["土"]}],
        "codex": [
            entry("UC-01", "常藏", "逆坠之石", required_tags=["土"]),
            entry("UC-05", "常藏", "双真之镜", structure="merge", distinct_parent_signatures=True, required_tags=["器"]),
            entry("UC-06", "深藏", "无背回廊", structure="merge", distinct_parent_signatures=True, min_total_len=5,
                  required_tags=["器"], require_post_law_step=True),
            entry("UC-08", "传世", "万象律核", min_total_len=4, require_post_law_step=True, requires_relic=True),
        ],
    }


def make(imagery=None, blocked=None):
    judge = MockJudge(WORDS, blocked=blocked, imagery_map=imagery)
    e = Engine(":memory:", judge)
    e.chapters[CH] = chapter()
    return e, judge


def act(e, wid, action, **params):
    return e.take_action(wid, action, params)


class LawCollapse(unittest.TestCase):
    def test_first_distinct_merge_writes_the_law(self):
        e, judge = make({"逆坠之石": ["UC-01"]})
        s = e.start_world(CH, "虚无")["state"]
        wid = s["world_id"]
        self.assertEqual((s["rule"]["title"], s["law"]), ("法则坍缩", None))
        self.assertIn("第一次异血融合", s["rule"]["text"])
        self.assertEqual(brief_state(s)["law"], "未立")
        act(e, wid, "EXTEND", vein_id=1, new_word="岩")
        act(e, wid, "BRANCH", source_type="seed", new_word="天井")
        self.assertEqual(judge.laws_seen, [None, None])
        out = act(e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="逆坠之石")
        self.assertEqual(out["result"], "ok")
        self.assertEqual(out["detail"]["law"], {"text": "逆坠之石自成其理", "between": [["土"], ["风"]]})
        self.assertIn("此界立律：「逆坠之石自成其理」（生于【土】与【风】之间）", out["message"])
        self.assertEqual(out["state"]["law"], {"text": "逆坠之石自成其理", "turn": 3, "between": [["土"], ["风"]]})
        self.assertTrue(out["detail"]["codex_resonance"])            # 立律的同一步，意象裁判已经看得到法则
        self.assertEqual(judge.laws_seen[-1], "逆坠之石自成其理")
        self.assertEqual(judge.calls["law"], 1)

        out = act(e, wid, "SOLIDIFY", vein_id=3)                     # 常藏：立律那次融合直接落成造物也算
        self.assertEqual(out["detail"]["codex_unlocked"]["id"], "UC-01")
        # 立律之后的每次判定都带着法则；再融合也不会改它。
        act(e, wid, "BRANCH", source_type="seed", new_word="匣")
        act(e, wid, "BRANCH", source_type="seed", new_word="影")
        self.assertEqual(judge.laws_seen[-2:], ["逆坠之石自成其理"] * 2)
        out = act(e, wid, "MERGE", vein_a_id=4, vein_b_id=5, new_word="灯")
        self.assertNotIn("law", out["detail"])
        self.assertEqual((judge.calls["law"], out["state"]["law"]["turn"]), (1, 3))
        bottle = act(e, wid, "SEAL")["bottle"]
        self.assertEqual(bottle["law"]["text"], "逆坠之石自成其理")

    def test_the_note_on_the_collision_reaches_the_law_judge(self):
        e, judge = make()
        wid = e.start_world(CH, "虚无")["state"]["world_id"]
        act(e, wid, "EXTEND", vein_id=1, new_word="岩")
        act(e, wid, "BRANCH", source_type="seed", new_word="天井")
        out = e.take_action(wid, "MERGE", {"vein_a_id": 1, "vein_b_id": 2, "new_word": "逆坠之石"}, note="想让石头往天上掉。")
        self.assertEqual(out["result"], "ok")
        self.assertEqual(judge.law_notes, ["想让石头往天上掉。"])
        self.assertIn("note", out["state"]["rule"]["text"])

    def test_kin_merge_writes_no_law(self):
        e, judge = make()
        wid = e.start_world(CH, "界石")["state"]["world_id"]
        act(e, wid, "EXTEND", vein_id=1, new_word="岩")
        act(e, wid, "BRANCH", source_type="seed", new_word="碎岩")      # 两条脉分开之后长的都是【土】
        out = act(e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="坠石")
        self.assertEqual((out["detail"]["kinship"], out["detail"].get("law_missed"), out["state"]["law"]), ("近亲", True, None))
        self.assertIn("此界仍未立律", out["message"])
        self.assertEqual(judge.calls["law"], 0)
        act(e, wid, "BRANCH", source_type="seed", new_word="天井")      # 之后的第一次异血融合照样立律
        out = act(e, wid, "MERGE", vein_a_id=3, vein_b_id=4, new_word="逆坠之石")
        self.assertEqual(out["state"]["law"]["turn"], 5)

    def test_judge_failure_costs_nothing_and_can_be_retried(self):
        e, judge = make()
        wid = e.start_world(CH, "虚无")["state"]["world_id"]
        act(e, wid, "EXTEND", vein_id=1, new_word="岩")
        act(e, wid, "BRANCH", source_type="seed", new_word="天井")
        judge.law_fails = 1
        out = act(e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="逆坠之石")
        self.assertEqual((out["result"], out["turn_consumed"]), ("technical_error", False))
        self.assertEqual((out["state"]["turn"]["used"], out["state"]["slots"], out["state"]["law"]), (2, "2/3", None))
        out = act(e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="逆坠之石")
        self.assertEqual((out["result"], out["state"]["law"]["turn"]), ("ok", 3))

    def test_cache_is_split_by_law_and_other_chapters_never_see_one(self):
        e, judge = make()
        wid = e.start_world(CH, "虚无")["state"]["world_id"]
        act(e, wid, "EXTEND", vein_id=1, new_word="岩")
        act(e, wid, "BRANCH", source_type="seed", new_word="天井")
        act(e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="逆坠之石")
        act(e, wid, "BRANCH", source_type="seed", new_word="匣")
        keys = [json.loads(r[0]) for r in e.conn.execute("SELECT cache_key FROM judge_cache ORDER BY rowid")]
        self.assertEqual([k[-1] for k in keys], ["岩", "天井", "逆坠之石", "逆坠之石自成其理"])   # 立律后的判定，键里带法则
        # 另一局、还没立律：同一对词（虚无 → 匣）不能吃到带法则的那条缓存。
        before = judge.calls["evolve"]
        wid2 = e.start_world(CH, "虚无")["state"]["world_id"]
        act(e, wid2, "BRANCH", source_type="seed", new_word="匣")
        self.assertEqual(judge.calls["evolve"], before + 1)
        # 别的章节根本没有法则这回事。
        wid3 = e.start_world("free", "石")["state"]["world_id"]
        out = act(e, wid3, "EXTEND", vein_id=1, new_word="岩")
        self.assertNotIn("law", out["state"])
        self.assertIsNone(judge.laws_seen[-1])

    def test_post_law_step_and_relic_conditions(self):
        e, _ = make({"镜": ["UC-05"], "核": ["UC-08"]})
        wid = e.start_world(CH, "虚无")["state"]["world_id"]
        act(e, wid, "EXTEND", vein_id=1, new_word="岩")
        act(e, wid, "BRANCH", source_type="seed", new_word="天井")
        act(e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="镜")
        act(e, wid, "BRANCH", source_word="镜", new_word="匣")
        act(e, wid, "EXTEND", vein_id=4, new_word="核")                  # 立律之后才写下的词
        out = act(e, wid, "SOLIDIFY", vein_id=4)                        # 没有取种开局：传世那页只是擦肩
        nudge = out["detail"]["nudge"]
        self.assertEqual((nudge["codex_id"], nudge["kind"], nudge["count"]), ("UC-08", "relic", 1))
        out = act(e, wid, "SOLIDIFY", vein_id=3)
        self.assertEqual(out["detail"]["codex_unlocked"]["id"], "UC-05")
        cid = next(c["creation_id"] for c in act(e, wid, "SEAL")["bottle"]["relic_candidates"] if c["canonical_word"] == "镜")

        wid = e.start_world(CH, relic_creation_id=cid)["state"]["world_id"]
        act(e, wid, "EXTEND", vein_id=1, new_word="岩")
        act(e, wid, "BRANCH", source_type="seed", new_word="天井")
        act(e, wid, "EXTEND", vein_id=1, new_word="碎岩")
        act(e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="核")
        out = act(e, wid, "SOLIDIFY", vein_id=3)                        # 立律的那一刻就成形：还差「之后再走一步」
        nudge = out["detail"]["nudge"]
        self.assertEqual((nudge["codex_id"], nudge["kind"]), ("UC-08", "post_law"))
        self.assertIn("再写一个词", nudge["text"])

    def test_no_law_means_no_page(self):
        e, _ = make({"逆坠之石": ["UC-01"]})
        wid = e.start_world(CH, "界石")["state"]["world_id"]
        act(e, wid, "EXTEND", vein_id=1, new_word="岩")
        act(e, wid, "EXTEND", vein_id=1, new_word="逆坠之石")
        out = act(e, wid, "SOLIDIFY", vein_id=1)
        nudge = out["detail"]["nudge"]
        self.assertEqual((nudge["kind"], nudge["count"]), ("law", 1))
        self.assertIn("还没有立下自己的法则", nudge["text"])

    def test_gaps_agree_with_rules(self):
        last = {"sig_a": ["土"], "sig_b": ["器"]}
        for entry in chapter()["codex"]:
            for depth in (0, 1):
                for length in (3, 4, 5):
                    for tags in (["土"], ["器"], ["土", "器"], []):
                        for law_active, post_law in ((False, False), (True, False), (True, True)):
                            for has_relic in (False, True):
                                info = {"merge_depth": depth, "distinct_ok": True, "total_len": length, "active_tags": tags,
                                        "relic_tags": [], "last_merge": last if depth else None, "mutations": [],
                                        "law_active": law_active, "post_law": post_law, "has_relic": has_relic}
                                gaps = vein_rule_gaps(entry["vein_rules"], info)
                                self.assertEqual(not gaps, vein_rules_ok(entry["vein_rules"], info), (entry["id"], info))

    def test_steps_stop_when_the_law_is_written(self):
        e, _ = make()
        wid = e.start_world(CH, "虚无")["state"]["world_id"]
        out = run_steps(e, {"world_id": wid, "steps": [
            {"action": "EXTEND", "params": {"vein_id": 1, "new_word": "岩"}},
            {"action": "BRANCH", "params": {"source_type": "seed", "new_word": "天井"}},
            {"action": "MERGE", "params": {"vein_a_id": 1, "vein_b_id": 2, "new_word": "逆坠之石"}},
            {"action": "EXTEND", "params": {"vein_id": 3, "new_word": "坠石"}}]})
        self.assertEqual((out["result"], out["stopped"], out["not_run"]), ("stopped", "第 3 步立了律，往后都按它来", 1))
        self.assertEqual((out["steps"][2]["law"], out["steps"][2]["law_between"]), ("逆坠之石自成其理", "【土】×【风】"))
        self.assertEqual(out["state"]["law"], "逆坠之石自成其理")

    def test_prompts(self):
        self.assertNotIn("本界法则", prompt_evolve(None))               # 没有法则的章节，判定的提示一个字都不变
        self.assertIn("本界法则", prompt_evolve(None, with_law=True))
        self.assertEqual(prompt_evolve(None, with_law=True).replace(prompt_evolve(None).split("\n\n")[0] + "\n\n", "", 1)
                         .split("\n\n", 1)[1], prompt_evolve(None).split("\n\n", 1)[1])
        self.assertIn("25 个字", prompt_law())
        self.assertIn("本界法则", prompt_imagery())


if __name__ == "__main__":
    unittest.main()
