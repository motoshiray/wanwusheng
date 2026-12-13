# -*- coding: utf-8 -*-
"""澄盲测后加的三样：定型前探查（PROBE）、融合前的异血/近亲预判、第一次够格定型时的提醒。"""

import os
import sys
import unittest
import warnings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
warnings.simplefilter("ignore", ResourceWarning)

from wanwusheng.engine import Engine  # noqa: E402
from wanwusheng.judge import MockJudge  # noqa: E402
from wanwusheng import server  # noqa: E402


def make(words, imagery=None):
    judge = MockJudge(words, imagery_map=imagery)
    return Engine(":memory:", judge), judge


def ok(tc, e, wid, action, **params):
    out = e.take_action(wid, action, params)
    tc.assertEqual(out["result"], "ok", out.get("message"))
    return out


class MergePreview(unittest.TestCase):
    def test_state_says_which_pairs_would_be_distinct(self):
        e, _ = make({"甲": ["土"], "乙": ["水"], "丙": ["土"]})
        wid = e.start_world("free", "石")["state"]["world_id"]
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="甲")
        out = ok(self, e, wid, "BRANCH", source_type="seed", new_word="乙")
        self.assertEqual(out["state"]["merge_preview"], [{"veins": ["#1", "#2"], "kinship": "异血",
                                                          "own_tags": {"#1": ["土"], "#2": ["水"]}}])
        out = ok(self, e, wid, "BRANCH", source_word="甲", vein_id=1, new_word="丙")   # 丙只带【土】，#1 那边也只有【土】
        kin = {tuple(k["veins"]): k for k in out["state"]["merge_preview"]}
        self.assertEqual(kin[("#1", "#3")]["kinship"], "近亲")
        self.assertEqual(kin[("#1", "#3")]["own_tags"], {"#1": [], "#3": ["土"]})    # #1 分开之后什么都没长：看得出为什么近亲
        kin = {k: v["kinship"] for k, v in kin.items()}
        self.assertEqual(kin[("#1", "#2")], "异血")
        brief = server.brief_state(out["state"])
        self.assertEqual(brief["kin"]["#1×#3"], "近亲")

    def test_preview_matches_the_real_merge(self):
        e, _ = make({"甲": ["土"], "乙": ["水"], "丁": ["风"]})
        wid = e.start_world("free", "石")["state"]["world_id"]
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="甲")
        st = ok(self, e, wid, "BRANCH", source_type="seed", new_word="乙")["state"]
        said = st["merge_preview"][0]["kinship"]
        out = ok(self, e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="丁")
        self.assertEqual(out["detail"]["kinship"], said)

    def test_no_preview_with_a_single_vein(self):
        e, _ = make({"甲": ["土"]})
        wid = e.start_world("free", "石")["state"]["world_id"]
        st = ok(self, e, wid, "EXTEND", vein_id=1, new_word="甲")["state"]
        self.assertNotIn("merge_preview", st)
        self.assertNotIn("kin", server.brief_state(st))


class SolidifyReminder(unittest.TestCase):
    def test_said_once_when_a_vein_first_qualifies(self):
        e, _ = make({"甲": ["土"], "乙": ["水"], "丙": ["风"]})
        wid = e.start_world("free", "石")["state"]["world_id"]
        out = ok(self, e, wid, "EXTEND", vein_id=1, new_word="甲")
        self.assertNotIn("不再生长", out["message"])
        out = ok(self, e, wid, "EXTEND", vein_id=1, new_word="乙")               # 全长 3、新生 2：够格了
        self.assertIn("定型之后，这条脉便不再生长", out["message"])
        self.assertTrue(out["detail"]["solidify_reminder"])
        out = ok(self, e, wid, "EXTEND", vein_id=1, new_word="丙")
        self.assertNotIn("不再生长", out["message"])                               # 每局只说一次

    def test_shown_in_multi_step_view(self):
        e, _ = make({"甲": ["土"], "乙": ["水"]})
        wid = e.start_world("free", "石")["state"]["world_id"]
        out = server.run_steps(e, {"world_id": wid, "steps": [
            {"action": "EXTEND", "params": {"vein_id": 1, "new_word": "甲"}},
            {"action": "EXTEND", "params": {"vein_id": 1, "new_word": "乙"}}]})
        self.assertIn("不再生长", out["steps"][1]["note"])


class Probe(unittest.TestCase):
    def setUp(self):
        # 「浅潭」像 EN-01，但没有【光】、也不够长；「丁」像 EN-02 而且长法全对（单脉、全长 5、暗土光、无生）。
        # 永夜的法则：带【光】的词要接在全长 ≥ 3 的脉上，所以先长甲、丙。
        words = {"寒潭": ["水", "寒"], "浅潭": ["水"], "甲": ["土"], "丙": ["风"], "乙": ["光"], "丁": ["土"]}
        self.e, self.judge = make(words, imagery={"浅潭": ["EN-01"], "丁": ["EN-02"]})
        self.wid = self.e.start_world("eternal_night", "夜")["state"]["world_id"]

    def test_near_miss_gives_direction_without_a_turn(self):
        e, wid = self.e, self.wid
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="寒潭")
        before = e.get_world_state(wid)["state"]["turn"]["used"]
        out = ok(self, e, wid, "PROBE", vein_id=1)
        self.assertFalse(out["turn_consumed"])
        self.assertEqual(e.get_world_state(wid)["state"]["turn"]["used"], before)
        out = ok(self, e, wid, "EXTEND", vein_id=1, new_word="浅潭")
        out = ok(self, e, wid, "PROBE", vein_id=1)
        self.assertEqual(out["detail"]["nudge"]["codex_id"], "EN-01")
        self.assertIn("隐隐相合", out["message"])
        self.assertNotIn("【光】", out["message"])                      # 确切的标签不说
        self.assertEqual(out["detail"]["probes_left"], 0)
        self.assertEqual(out["state"]["probes"], {"used": 2, "max": 2})

    def test_solidify_reuses_the_probe(self):
        e, wid = self.e, self.wid
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="寒潭")
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="浅潭")
        ok(self, e, wid, "PROBE", vein_id=1)
        calls = self.judge.calls["imagery"]
        out = ok(self, e, wid, "SOLIDIFY", vein_id=1)
        self.assertEqual(self.judge.calls["imagery"], calls)          # 末端没变：不再问裁判
        self.assertEqual(out["detail"]["nudge"]["codex_id"], "EN-01")
        self.assertTrue(out["detail"]["near_miss"])                    # 擦肩照常记下，封瓶后揭

    def test_probe_is_stale_after_the_tip_changes(self):
        e, wid = self.e, self.wid
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="甲")
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="丙")
        ok(self, e, wid, "PROBE", vein_id=1)
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="乙")
        calls = self.judge.calls["imagery"]
        ok(self, e, wid, "SOLIDIFY", vein_id=1)
        self.assertEqual(self.judge.calls["imagery"], calls + 1)

    def test_a_full_match_turns_into_resonance(self):
        e, wid = self.e, self.wid
        for w in ("甲", "丙", "乙", "丁"):
            ok(self, e, wid, "EXTEND", vein_id=1, new_word=w)
        out = ok(self, e, wid, "PROBE", vein_id=1)
        self.assertEqual(out["detail"]["match"]["codex_id"], "EN-02")
        self.assertTrue(out["state"]["veins"][0]["codex_resonance"])
        refused = e.take_action(wid, "PROBE", {"vein_id": 1})
        self.assertEqual(refused["code"], "already_resonant")         # 不白耗一次
        calls = self.judge.calls["imagery"]
        out = ok(self, e, wid, "SOLIDIFY", vein_id=1)
        self.assertEqual(out["detail"]["codex_unlocked"]["id"], "EN-02")
        self.assertEqual(self.judge.calls["imagery"], calls)

    def test_limit_and_preconditions(self):
        e, wid = self.e, self.wid
        self.assertEqual(e.take_action(wid, "PROBE", {"vein_id": 1})["code"], "too_young")
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="甲")
        ok(self, e, wid, "PROBE", vein_id=1)
        ok(self, e, wid, "PROBE", vein_id=1)
        out = e.take_action(wid, "PROBE", {"vein_id": 1})
        self.assertEqual((out["result"], out["code"]), ("precondition_failed", "no_probes_left"))
        self.assertEqual(server.brief_state(out["state"])["probes_left"], 0)

    def test_multi_step_stops_after_a_probe(self):
        e, wid = self.e, self.wid
        out = server.run_steps(e, {"world_id": wid, "steps": [
            {"action": "EXTEND", "params": {"vein_id": 1, "new_word": "甲"}},
            {"action": "PROBE", "params": {"vein_id": 1}},
            {"action": "EXTEND", "params": {"vein_id": 1, "new_word": "乙"}}]})
        self.assertEqual(out["stopped"], "第 2 步探查了，看完结果再决定")
        self.assertEqual(out["not_run"], 1)
        self.assertIn("不像", out["steps"][1]["say"])

    def test_self_play_probe_uses_the_guess(self):
        e = Engine(":memory:", None)
        e.self_play = True
        wid = e.start_world("eternal_night", "夜")["state"]["world_id"]
        e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "寒潭", "tags": ["水"]})
        out = e.take_action(wid, "PROBE", {"vein_id": 1, "codex_guess": "EN-01"})
        self.assertEqual(out["result"], "ok", out.get("message"))
        self.assertEqual(out["detail"]["nudge"]["codex_id"], "EN-01")


class ViewerShowsProbes(unittest.TestCase):
    def test_probe_event_in_the_replay(self):
        import tempfile
        from wanwusheng import viewer
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "t.sqlite")
            e = Engine(path, MockJudge({"寒潭": ["水", "寒"], "浅潭": ["水"]}, imagery_map={"浅潭": ["EN-01"]}))
            wid = e.start_world("eternal_night", "夜", thesis="水能走多远")["state"]["world_id"]
            e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "寒潭"}, note="先冷下来")
            e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "浅潭"})
            e.take_action(wid, "PROBE", {"vein_id": 1}, note="看看像不像")
            r = viewer.Reader(path)
            events = viewer.api_active_world(r, {})["dag"]["events"]
            probe = next(ev for ev in events if ev["action"] == "probe")
            self.assertEqual((probe["vein"], probe["word"], probe["nudge"]["codex_id"], probe["note"]),
                             ("#1", "浅潭", "EN-01", "看看像不像"))
            self.assertEqual([ev["note"] for ev in events if ev.get("note")], ["先冷下来", "看看像不像"])
            r.close()
            e.close()


class ProbeDoesNotOverpromise(unittest.TestCase):
    """澄指出：新生数只有 1 的脉，样子对上了也定不了型，探查不能说「现在定型就能点化」。"""

    def test_match_on_a_vein_that_cannot_solidify_yet(self):
        e, _ = make({"甲": ["忆"], "乙": ["土"], "戊": ["声"]}, imagery={"戊": ["SO-01"]})
        wid = e.start_world("sea_of_oblivion", "海")["state"]["world_id"]
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="甲")
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="乙")
        ok(self, e, wid, "BRANCH", source_word="乙", vein_id=1, new_word="戊")    # 全长 4，新生 1
        out = ok(self, e, wid, "PROBE", vein_id=2)
        self.assertEqual(out["detail"]["match"]["codex_id"], "SO-01")
        self.assertFalse(out["detail"]["match"]["can_solidify"])
        self.assertIn("够不上定型", out["message"])
        self.assertNotIn("现在定型就能点化", out["message"])
        self.assertFalse(next(v for v in out["state"]["veins"] if v["vein_id"] == "#2")["codex_resonance"])


class MinimalAdditions(unittest.TestCase):
    """澄第二回测评后的最小改动：探查没命中时说一句裁判眼里的造物；最后两回合再给开局命题。"""

    def test_probe_miss_says_what_the_judge_sees(self):
        e, judge = make({"甲": ["土"]})
        wid = e.start_world("eternal_night", "夜")["state"]["world_id"]
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="甲")
        out = ok(self, e, wid, "PROBE", vein_id=1)
        self.assertEqual(out["detail"]["seen"], "（裁判眼里的甲）")
        self.assertIn("裁判眼里的它", out["message"])

    def test_solidify_does_not_ask_for_it(self):
        e, judge = make({"甲": ["土"], "乙": ["水"]})
        wid = e.start_world("eternal_night", "夜")["state"]["world_id"]
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="甲")
        ok(self, e, wid, "EXTEND", vein_id=1, new_word="乙")
        out = ok(self, e, wid, "SOLIDIFY", vein_id=1)
        self.assertIsNone(judge.last_seen)
        self.assertNotIn("裁判眼里", out["message"])

    def test_imagery_prompt_only_asks_when_probing(self):
        from wanwusheng.judge import prompt_imagery
        self.assertIn('"seen"', prompt_imagery(True))
        self.assertNotIn('"seen"', prompt_imagery())

    def test_thesis_comes_back_near_the_end(self):
        words = {w: ["土"] for w in "甲乙丙丁戊己庚辛壬癸子丑寅卯辰"}
        e, _ = make(words)
        wid = e.start_world("free", "石", thesis="石头会记得什么")["state"]["world_id"]
        letters = list("甲乙丙丁戊己庚辛壬癸子丑寅卯")
        for i, w in enumerate(letters[:12]):
            st = ok(self, e, wid, "EXTEND", vein_id=1, new_word=w)["state"]
            self.assertNotIn("thesis", server.brief_state(st), i)
        st = ok(self, e, wid, "EXTEND", vein_id=1, new_word=letters[12])["state"]     # 用了 13 回合，还剩 2
        self.assertEqual(server.brief_state(st)["thesis"], "石头会记得什么")
        ok(self, e, wid, "EXTEND", vein_id=1, new_word=letters[13])
        st = ok(self, e, wid, "SOLIDIFY", vein_id=1)["state"]
        self.assertIn("石头会记得什么", st["next"])                                 # 回合尽了，封瓶前再提一次


class ShareWithYourHuman(unittest.TestCase):
    """封瓶回执里告诉 AI：人类没在看前端的话，可以把瓶子链接和点化的插画发给 ta。"""

    def test_seal_lists_images_and_link(self):
        e, _ = make({"甲": ["土"], "丙": ["风"], "乙": ["光"], "丁": ["土"]}, imagery={"丁": ["EN-02"]})
        wid = e.start_world("eternal_night", "夜")["state"]["world_id"]
        for w in ("甲", "丙", "乙", "丁"):
            ok(self, e, wid, "EXTEND", vein_id=1, new_word=w)
        ok(self, e, wid, "SOLIDIFY", vein_id=1)
        out = server.brief_result(e.take_action(wid, "SEAL", {}))
        share = out["bottle"]["for_your_human"]
        self.assertIn("没有在看观察前端", share["tip"])
        self.assertTrue(share["bottle_page"].endswith("#/collection/%d" % wid))
        self.assertEqual(len(share["codex_images"]), 1)
        self.assertTrue(os.path.exists(share["codex_images"][0]["file"]))


if __name__ == "__main__":
    unittest.main()
