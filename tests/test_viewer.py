# -*- coding: utf-8 -*-
"""观察前端的只读 API：数据拼装正确，且确实写不进库。"""

import os
import sqlite3
import sys
import tempfile
import unittest
import warnings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
warnings.simplefilter("ignore", ResourceWarning)

from wanwusheng import viewer  # noqa: E402
from wanwusheng.engine import Engine  # noqa: E402
from wanwusheng.judge import MockJudge  # noqa: E402

WORDS = {"岩层": ["土"], "矿隙": ["土", "暗"], "幽辉晶": ["土", "光"], "石头": ["土"], "暗河": ["水"]}


class ViewerApiTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, "t.sqlite")
        self.engine = Engine(self.path, MockJudge(WORDS, blocked={("夜", "石头"): ("stagnant", "同义反复")},
                                                  imagery_map={"幽辉晶": ["EN-02"]}))
        self.addCleanup(self.dir.cleanup)
        self.addCleanup(self.engine.close)

    def act(self, wid, action, note=None, **params):
        return self.engine.take_action(wid, action, params, note)

    def test_active_then_sealed(self):
        e, manifest = self.engine, {"EN-02": {"file": "en-02.jpg"}, "bottle": {"file": "bottle.png"}}
        self.assertEqual(e.conn.execute("PRAGMA journal_mode").fetchone()[0], "wal")
        wid = e.start_world("eternal_night", "夜", thesis="试一试")["state"]["world_id"]
        self.act(wid, "EXTEND", "第一步。", vein_id=1, new_word="石头")           # 驳回
        self.act(wid, "EXTEND", "换一个。", vein_id=1, new_word="岩层")
        self.act(wid, "EXTEND", vein_id=1, new_word="矿隙")
        self.act(wid, "BRANCH", source_type="seed", new_word="暗河")

        r = viewer.Reader(self.path)
        self.addCleanup(r.close)
        live = viewer.api_active_world(r, manifest)
        self.assertEqual((live["mode"], live["state"]["slots"], live["state"]["turn"]["used"]), ("active", "2/3", 3))
        events = live["dag"]["events"]
        self.assertEqual([(ev["turn"], ev["status"]) for ev in events],
                         [(1, "stagnant"), (1, "ok"), (2, "ok"), (3, "ok")])
        self.assertEqual((events[1]["from"], events[1]["word"], events[1]["note"]), (["夜"], "岩层", "换一个。"))
        self.assertEqual(events[3]["vein"], "#2")
        self.assertEqual([n["word"] for n in live["dag"]["nodes"]], ["夜", "岩层", "矿隙", "暗河"])
        with self.assertRaises(sqlite3.OperationalError):                         # 只读连接写不进去
            r.conn.execute("UPDATE worlds SET turn_used=0")

        self.act(wid, "EXTEND", vein_id=1, new_word="幽辉晶")
        self.act(wid, "SOLIDIFY", vein_id=1, display_name="深岩之辉")
        self.assertEqual(self.act(wid, "SEAL", closing_note="到此。")["result"], "sealed")

        r2 = viewer.Reader(self.path)
        self.addCleanup(r2.close)
        self.assertEqual(viewer.api_active_world(r2, manifest)["mode"], "resting")
        codex = viewer.api_codex(r2, manifest)
        entry = next(x for x in codex["chapters"][0]["entries"] if x["id"] == "EN-02")
        self.assertEqual((entry["unlocked"], entry["image"].split("?v=")[0], entry["unlocked_by"]["world_id"]),
                         (True, "/assets/en-02.jpg", wid))          # 地址带版本号，图一换浏览器就重新取
        locked = next(x for x in codex["chapters"][0]["entries"] if x["id"] == "EN-01")
        self.assertEqual((locked["name"], "image" in locked), ("？？？", False))     # 未解锁不泄露名字与插画
        self.assertEqual(codex["chapters"][0]["ordinal"], "第一章")
        shelf = viewer.api_collection(r2, manifest)
        self.assertEqual((len(shelf["bottles"]), shelf["bottles"][0]["codex"][0]["name"], shelf["bottles"][0]["lingering"]),
                         (1, "幽辉晶脉", 0))
        detail = viewer.api_bottle(r2, manifest, wid)
        self.assertEqual(detail["bottle"]["creations"][0]["display_name"], "深岩之辉")
        self.assertEqual(detail["dag"]["veins"][0]["creation"]["canonical_word"], "幽辉晶")
        self.assertEqual(detail["dag"]["events"][-1]["action"], "seal")
        with self.assertRaises(viewer.NotFound):
            viewer.api_bottle(r2, manifest, 999)

    def test_routes_without_any_save(self):
        old_dir, old_env = viewer.SAVE_DIR, {k: os.environ.pop(k, None) for k in ("WWS_DB", "WWS_PLAYER")}
        viewer.SAVE_DIR = os.path.join(self.dir.name, "nothing-here")
        try:
            self.assertEqual(viewer.route_api("/api/active-world", {})[1]["mode"], "empty")
            self.assertEqual(viewer.route_api("/api/collection", {})[1]["bottles"], [])
            self.assertEqual(viewer.route_api("/api/collection/1", {})[0], 404)
            self.assertEqual(viewer.route_api("/api/codex", {"player": ["../etc"]})[0], 404)
        finally:
            viewer.SAVE_DIR = old_dir
            os.environ.update({k: v for k, v in old_env.items() if v is not None})


if __name__ == "__main__":
    unittest.main()
