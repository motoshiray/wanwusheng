# -*- coding: utf-8 -*-
"""发布前审查（2026-12-13）复现过的问题，逐条的回归测试。"""

import json
import os
import sys
import tempfile
import unittest
import warnings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
warnings.simplefilter("ignore", ResourceWarning)

from wanwusheng import viewer  # noqa: E402
from wanwusheng.engine import Engine  # noqa: E402
from wanwusheng.judge import Judge, JudgeError, MockJudge  # noqa: E402
from wanwusheng.server import render  # noqa: E402

WORDS = {"甲": ["土"], "乙": ["风"], "丙": ["水"], "丁": ["土"], "戊": ["声"], "庚": ["声"], "幽辉晶": ["土", "光"]}


def act(e, wid, action, **params):
    return e.take_action(wid, action, params)


class Scripted(Judge):
    """走 Judge 基类真实的解析与校验，只把模型的原始输出换成脚本。"""

    def __init__(self, replies):
        self.replies = replies

    def _complete(self, system, user, schema=None, task=None):
        reply = self.replies[task]
        return reply(user) if callable(reply) else reply


class Transactions(unittest.TestCase):
    def test_malformed_judge_output_leaves_no_half_step(self):
        """M04：意象裁判返回异形数据时，这一步整体回滚；之后在别的局成功操作，也不会把它带进存档。"""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        e = Engine(os.path.join(folder.name, "t.sqlite"), MockJudge(WORDS))
        self.addCleanup(e.close)
        bad = Scripted({"imagery": '{"matched_ids":[{}]}'})
        e.judge.imagery = bad.imagery
        wid = e.start_world("unwritten_cosmos", "界石")["state"]["world_id"]
        act(e, wid, "EXTEND", vein_id=1, new_word="甲")
        act(e, wid, "BRANCH", source_type="seed", new_word="乙")
        e.judge.words["丙"] = ["水"]
        out = act(e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="丙")
        # 共鸣预判失败可以当作「这次没预判」，融合本身照常成立；关键是存档必须是完整的一步
        self.assertFalse(e.conn.in_transaction)
        if out["result"] == "ok":
            self.assertEqual((out["state"]["turn"]["used"], out["state"]["law"]["turn"]), (3, 3))
        else:
            self.assertEqual(out["result"], "technical_error")
            self.assertEqual(out["state"]["turn"]["used"], 2)
        other = e.start_world("free", "水")["state"]["world_id"]
        act(e, other, "EXTEND", vein_id=1, new_word="丁")
        nodes = e.conn.execute("SELECT COUNT(*) FROM nodes WHERE world_id=?", (wid,)).fetchone()[0]
        used = e.conn.execute("SELECT turn_used FROM worlds WHERE id=?", (wid,)).fetchone()[0]
        self.assertEqual(nodes, used + 1)          # 每用一回合多一个节点（加上种子），不多不少

    def test_unexpected_exception_rolls_back(self):
        e = Engine(":memory:", MockJudge(WORDS))

        def boom(*a, **k):
            raise RuntimeError("内部爆炸 secret-xyz")
        wid = e.start_world("free", "水")["state"]["world_id"]
        e.judge.evolve = boom
        out = act(e, wid, "EXTEND", vein_id=1, new_word="甲")
        self.assertEqual((out["result"], out["state"]["turn"]["used"]), ("technical_error", 0))
        self.assertNotIn("secret", out["message"])
        self.assertFalse(e.conn.in_transaction)

    def test_two_writers_cannot_spend_the_same_turn(self):
        """M05：A 在等裁判时，B 先用掉了这一回合；A 的旧结果作废，不会写进存档。"""
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "t.sqlite")
        a, b = Engine(path, MockJudge(WORDS)), Engine(path, MockJudge(WORDS))
        self.addCleanup(a.close)
        self.addCleanup(b.close)
        wid = a.start_world("free", "水")["state"]["world_id"]
        real = a.judge.evolve

        def slow(*args, **kw):
            self.assertEqual(b.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "乙"}, expected_turn=1)["result"], "ok")
            return real(*args, **kw)
        a.judge.evolve = slow
        out = a.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "甲"}, expected_turn=1)
        self.assertEqual((out["result"], out["code"]), ("precondition_failed", "state_changed"))
        rows = a.conn.execute("SELECT word FROM nodes WHERE world_id=? ORDER BY id", (wid,)).fetchall()
        self.assertEqual([r[0] for r in rows], ["水", "乙"])
        self.assertEqual(a.conn.execute("SELECT turn_used FROM worlds WHERE id=?", (wid,)).fetchone()[0], 1)

    def test_relic_cannot_be_taken_twice(self):
        e = Engine(":memory:", MockJudge(WORDS))
        wid = e.start_world("free", "水")["state"]["world_id"]
        for action, params in [("EXTEND", {"vein_id": 1, "new_word": "甲"}), ("EXTEND", {"vein_id": 1, "new_word": "乙"}),
                               ("SOLIDIFY", {"vein_id": 1})]:
            e.take_action(wid, action, params)
        cid = e.take_action(wid, "SEAL", {})["bottle"]["relic_candidates"][0]["creation_id"]
        self.assertEqual(e.start_world("free", relic_creation_id=cid)["result"], "ok")
        self.assertEqual(e.start_world("free", relic_creation_id=cid)["code"], "relic_used")
        users = e.conn.execute("SELECT COUNT(*) FROM worlds WHERE seed_relic_creation_id=?", (cid,)).fetchone()[0]
        self.assertEqual(users, 1)


class SealOrder(unittest.TestCase):
    def make_two(self, imagery=None):
        e = Engine(":memory:", MockJudge(WORDS, imagery_map=imagery))
        worlds = []
        for _ in range(2):
            wid = e.start_world("eternal_night", "夜")["state"]["world_id"]
            for action, params in [("EXTEND", {"vein_id": 1, "new_word": "甲"}), ("EXTEND", {"vein_id": 1, "new_word": "丁"}),
                                   ("EXTEND", {"vein_id": 1, "new_word": "幽辉晶"})]:
                self.assertEqual(e.take_action(wid, action, params)["result"], "ok")
            worlds.append(wid)
        return e, worlds

    def test_first_is_decided_by_seal_order(self):
        """M06：两局都定型了同词同血，先封的那只拿初生；后封的不再重复记一条初生。"""
        e, (a, b) = self.make_two()
        for wid in (a, b):
            self.assertEqual(e.take_action(wid, "SOLIDIFY", {"vein_id": 1})["detail"]["discovery"], "first")
        e.take_action(b, "SEAL", {})
        e.take_action(a, "SEAL", {})
        kinds = dict(e.conn.execute("SELECT world_id, discovery_type FROM creations").fetchall())
        self.assertEqual((kinds[b], kinds[a]), ("first", "none"))
        found = e.view_codex()["discoveries"]
        self.assertEqual([len(d["bloodlines"]) for d in found if d["word"] == "幽辉晶"], [1])

    def test_codex_belongs_to_whoever_seals_first(self):
        e = Engine(":memory:", MockJudge(dict(WORDS, 暗河=["水"], 晶光=["光"]), imagery_map={"幽辉晶": ["EN-02"]}))
        worlds = []
        for _ in range(2):
            wid = e.start_world("eternal_night", "夜")["state"]["world_id"]
            for action, params in [("EXTEND", {"vein_id": 1, "new_word": "甲"}), ("EXTEND", {"vein_id": 1, "new_word": "丁"}),
                                   ("EXTEND", {"vein_id": 1, "new_word": "幽辉晶"}), ("SOLIDIFY", {"vein_id": 1})]:
                out = e.take_action(wid, action, params)
            self.assertEqual(out["detail"].get("codex_unlocked", {}).get("id"), "EN-02")
            worlds.append(wid)
        a, b = worlds
        e.take_action(b, "SEAL", {})
        e.take_action(a, "SEAL", {})
        codex = dict(e.conn.execute("SELECT world_id, codex_id FROM creations WHERE codex_id IS NOT NULL").fetchall())
        self.assertEqual(codex, {b: "EN-02"})
        page = next(x for x in e.view_codex("eternal_night")["chapters"][0]["entries"] if x["id"] == "EN-02")
        self.assertEqual(page["unlocked_by"]["world"], e.conn.execute("SELECT code FROM worlds WHERE id=?", (b,)).fetchone()[0])

    def test_revealed_hints_do_not_move_after_later_seals(self):
        e, (a, b) = self.make_two(imagery={"幽辉晶": ["EN-01"]})       # 月光湖要【水】：长法差一点，擦肩
        e.judge.words["光尘"] = ["光"]
        for wid in (a, b):
            out = e.take_action(wid, "SOLIDIFY", {"vein_id": 1})
            self.assertTrue(out["detail"]["near_miss"])
        first = e.take_action(b, "SEAL", {})["bottle"]["revealed_hints"]
        e.take_action(a, "SEAL", {})
        again = e.view_collection(b)["bottle"]["revealed_hints"]
        self.assertEqual(first, again)


class Resends(unittest.TestCase):
    def test_same_request_id_replays_instead_of_spending_retries(self):
        """M07：同一个被驳回的请求超时重发三次，只扣一次免费重试。"""
        e = Engine(":memory:", MockJudge(WORDS, blocked={("水", "坏"): ("broken", "接不上")}))
        wid = e.start_world("free", "水")["state"]["world_id"]
        outs = [e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "坏"}, expected_turn=1, request_id="r-1") for _ in range(3)]
        self.assertEqual([o["result"] for o in outs], ["blocked"] * 3)
        self.assertEqual([bool(o.get("replayed")) for o in outs], [False, True, True])
        self.assertEqual(outs[-1]["state"]["retries"]["used"], 1)
        fresh = e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "坏"}, request_id="r-2")
        self.assertEqual(fresh["state"]["retries"]["used"], 2)       # 换了编号，就是一次诚实的重试

    def test_last_turn_guard_accepts_the_displayed_turn(self):
        e = Engine(":memory:", MockJudge(WORDS), config={"max_turns": 3})
        wid = e.start_world("free", "水")["state"]["world_id"]
        for word in ("甲", "乙"):
            e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": word})
        st = e.take_action(wid, "SOLIDIFY", {"vein_id": 1})["state"]
        self.assertEqual((st["status"], st["turn"]["current"]), ("awaiting_seal", 3))
        self.assertEqual(e.take_action(wid, "SEAL", {}, expected_turn=3)["result"], "sealed")

    def test_bad_world_ids_are_rejected(self):
        e = Engine(":memory:", MockJudge(WORDS))
        e.start_world("free", "水")
        for bad in (True, 1.9, "x"):
            self.assertEqual(e.take_action(bad, "EXTEND", {"vein_id": 1, "new_word": "甲"})["code"], "bad_world_id")


class Batches(unittest.TestCase):
    def setUp(self):
        self.e = Engine(":memory:", MockJudge(WORDS))
        self.addCleanup(self.e.close)
        self.wid = self.e.start_world("free", "水")["state"]["world_id"]

    def call(self, **args):
        return json.loads(render(self.e, "take_action", dict(args, world_id=self.wid)))

    def test_action_and_steps_together_is_refused(self):
        """M08：同时传单步和多步时，什么都不执行。"""
        out = self.call(action="EXTEND", params={"vein_id": 1, "new_word": "甲"}, steps=[{"action": "ABANDON"}])
        self.assertEqual(out["code"], "bad_steps")
        self.assertEqual(self.e.get_world_state(self.wid)["state"]["status"], "active")

    def test_bad_step_is_caught_before_anything_runs(self):
        out = self.call(steps=[{"action": "EXTEND", "params": {"vein_id": 1, "new_word": "甲"}}, {"action": "EXTEND", "params": 4}])
        self.assertEqual(out["code"], "bad_steps")
        self.assertEqual(self.e.get_world_state(self.wid)["state"]["turn"]["used"], 0)

    def test_last_after_solidify_does_not_fall_back_to_an_older_vein(self):
        out = self.call(steps=[
            {"action": "EXTEND", "params": {"vein_id": 1, "new_word": "甲"}},
            {"action": "EXTEND", "params": {"vein_id": 1, "new_word": "乙"}},
            {"action": "BRANCH", "params": {"source_type": "seed", "new_word": "丙"}},
            {"action": "SOLIDIFY", "params": {"vein_id": 1}},
            {"action": "EXTEND", "params": {"vein_id": "last", "new_word": "丁"}}])
        self.assertEqual(out["steps"][-1]["code"], "vein_not_active")
        self.assertEqual(out["state"]["turn_used"], 4)

    def test_steps_with_request_id_resume_without_redoing(self):
        steps = [{"action": "EXTEND", "params": {"vein_id": 1, "new_word": "甲"}},
                 {"action": "EXTEND", "params": {"vein_id": 1, "new_word": "乙"}}]
        self.call(steps=steps, request_id="batch-1")
        again = self.call(steps=steps, request_id="batch-1")
        self.assertEqual([s.get("replayed") for s in again["steps"]], [True, True])
        self.assertEqual(again["state"]["turn_used"], 2)

    def test_verbose_steps_return_the_full_state(self):
        out = self.call(steps=[{"action": "EXTEND", "params": {"vein_id": 1, "new_word": "甲"}}], verbose=True)
        self.assertIn("codex_clues", out["state"])


class JudgeOutputs(unittest.TestCase):
    def test_punctuation_only_or_long_law_is_a_technical_error(self):
        """M09：立律裁判只回了标点或超长句子，这一步回滚，可以重试。"""
        for bad in ('{"law":"。"}', '{"law":"%s"}' % ("长" * 26), '{"law":"重物向天而坠。影子负责照明"}'):
            e = Engine(":memory:", MockJudge(WORDS))
            e.judge.law = Scripted({"law": bad}).law
            wid = e.start_world("unwritten_cosmos", "界石")["state"]["world_id"]
            act(e, wid, "EXTEND", vein_id=1, new_word="甲")
            act(e, wid, "BRANCH", source_type="seed", new_word="乙")
            out = act(e, wid, "MERGE", vein_a_id=1, vein_b_id=2, new_word="丙")
            self.assertEqual((out["result"], out["state"]["turn"]["used"], out["state"]["law"]), ("technical_error", 2, None), bad)
        good = Scripted({"law": '{"law":"「重物向天而坠。」"}'}).law("未知万象", ["a", "b"], "c")
        self.assertEqual(good, "重物向天而坠")

    def test_invalid_imagery_ids_are_not_a_miss(self):
        """M10：意象裁判回的全是不在候选里的 id，算技术故障：脉不关、回合不扣。"""
        e = Engine(":memory:", MockJudge(WORDS))
        e.judge.imagery = Scripted({"imagery": '{"matched_ids":["unknown"]}'}).imagery
        wid = e.start_world("sea_of_oblivion", "海")["state"]["world_id"]
        act(e, wid, "EXTEND", vein_id=1, new_word="甲")
        act(e, wid, "EXTEND", vein_id=1, new_word="庚")
        out = act(e, wid, "SOLIDIFY", vein_id=1)
        self.assertEqual((out["result"], out["state"]["turn"]["used"], len(out["state"]["veins"])), ("technical_error", 2, 1))
        empty = Scripted({"imagery": '{"matched_ids":[]}'}).imagery("x", "y", "z", [{"id": "A", "imagery": "i"}])
        self.assertEqual(empty, [])

    def test_raw_model_text_never_reaches_the_player(self):
        """M11：裁判回了一段夹着隐藏页名的非 JSON 文字，玩家看到的只有稳定的说法。"""
        e = Engine(":memory:", MockJudge(WORDS))
        e.judge.imagery = Scripted({"imagery": "失名之贝 is the answer, not json"}).imagery
        wid = e.start_world("sea_of_oblivion", "海")["state"]["world_id"]
        act(e, wid, "EXTEND", vein_id=1, new_word="甲")
        act(e, wid, "EXTEND", vein_id=1, new_word="庚")
        out = act(e, wid, "SOLIDIFY", vein_id=1)
        self.assertEqual(out["result"], "technical_error")
        self.assertNotIn("失名之贝", out["message"])
        self.assertNotIn("失名之贝", render(e, "get_world_state", {"world_id": wid}))

    def test_failed_notes_stay_out_of_every_public_view(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "t.sqlite")
        e = Engine(path, MockJudge(WORDS, blocked={("水", "坏"): ("broken", "接不上")}))
        self.addCleanup(e.close)
        wid = e.start_world("free", "水")["state"]["world_id"]
        e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": "坏"}, note="哨兵札记-不该出现")
        for word in ("甲", "乙"):
            e.take_action(wid, "EXTEND", {"vein_id": 1, "new_word": word})
        e.take_action(wid, "SOLIDIFY", {"vein_id": 1})
        e.take_action(wid, "SEAL", {})
        r = viewer.Reader(path)
        self.addCleanup(r.close)
        spec = json.dumps(viewer.api_bottle(r, {}, wid), ensure_ascii=False)
        self.assertNotIn("哨兵札记", spec)
        self.assertNotIn("哨兵札记", render(e, "view_collection", {"world_id": wid}))


class PublicFiles(unittest.TestCase):
    def test_manifest_has_no_local_paths(self):
        """M01：公开的素材清单只有文件名和尺寸。"""
        path = os.path.join(os.path.dirname(__file__), "..", "viewer", "assets", "manifest.json")
        manifest = json.load(open(path, encoding="utf-8"))
        for role, item in manifest.items():
            self.assertEqual(set(item) - {"file", "width", "height"}, set(), role)
            self.assertNotIn("/", item["file"])


if __name__ == "__main__":
    unittest.main()
