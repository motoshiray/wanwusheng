#!/usr/bin/env python3
"""从存档的 action_logs 里统计一份对局数据：回合、驳回与重试、标签密度、造物、图鉴。只读。

用法：python3 analyze_logs.py 存档1.sqlite [存档2.sqlite ...]
"""

import json
import os
import sqlite3
import sys
from collections import Counter
from urllib.parse import quote

BLOCK = {"stagnant": "同义停滞", "broken": "断链", "chapter_violation": "章节禁令", "rule_blocked": "法则受阻"}


def analyze(path):
    conn = sqlite3.connect("file:%s?mode=ro" % quote(os.path.abspath(path)), uri=True)
    conn.row_factory = sqlite3.Row
    out = {"save": os.path.basename(path), "worlds": []}
    total = Counter()
    tag_sizes = Counter()
    tag_counts = Counter()
    for w in conn.execute("SELECT * FROM worlds ORDER BY id"):
        logs = conn.execute("SELECT * FROM action_logs WHERE world_id=? ORDER BY id", (w["id"],)).fetchall()
        blocked = Counter()
        idle = grows = cache_hits = 0
        examples, shifts = [], []
        for log in logs:
            status = log["result_status"]
            detail = json.loads(log["detail_json"] or "null") or {}
            params = json.loads(log["params_json"] or "null") or {}
            if status == "precondition":
                total["precondition"] += 1
                continue
            if log["action"] == "MUTATION":          # 第二章：回合末的自动蜕变，不算玩家的尝试
                shifts.append("T%d %s→%s" % (log["turn"], detail.get("type"), "落空" if detail.get("skipped") else
                              "%s「%s」%s" % (detail.get("vein_id"), detail.get("new_word"), "（备用词）" if detail.get("fallback") else "")))
                continue
            if log["action"] == "FADE":              # 第三章：回合末的褪色，不算玩家的尝试
                shifts.append("T%d %s 忘了「%s」" % (log["turn"], detail.get("vein_id"), detail.get("word")))
                continue
            if status in BLOCK:
                blocked[status] += 1
                examples.append("T%d %s「%s」：%s" % (log["turn"], BLOCK[status], params.get("new_word"), (detail.get("reason") or "")[:60]))
            elif status == "idle_turn":
                idle += 1
                blocked[detail.get("kind") or "idle"] += 1
                examples.append("T%d 空转「%s」" % (log["turn"], params.get("new_word")))
            elif log["action"] in ("SOLIDIFY", "SEAL") and status in ("ok", "sealed", "incomplete"):
                total["solidify" if log["action"] == "SOLIDIFY" else "seal"] += 1
            elif status == "ok" and "tags" in detail:
                grows += 1
                cache_hits += int(bool(log["judge_cache_hit"]))
                if log["action"] != "MERGE":
                    tag_sizes[len(detail["tags"])] += 1
                tag_counts.update(detail["tags"])
        creations = conn.execute("SELECT * FROM creations WHERE world_id=? ORDER BY id", (w["id"],)).fetchall()
        near = conn.execute("SELECT codex_id FROM near_misses WHERE world_id=?", (w["id"],)).fetchall()
        merges = conn.execute("SELECT COUNT(*) FROM nodes WHERE world_id=? AND parent_b_id IS NOT NULL", (w["id"],)).fetchone()[0]
        # 第四章盲测要看的几项：首步、立律、首次定型、连续驳回
        player_logs = [l for l in logs if l["action"] not in ("MUTATION", "FADE") and l["result_status"] != "precondition"]
        first_ok = next((i for i, l in enumerate(player_logs) if l["result_status"] == "ok"), None)
        first_try = len(player_logs) if first_ok is None else first_ok + 1
        streak = best = 0
        for l in player_logs:
            streak = streak + 1 if l["result_status"] in BLOCK or l["result_status"] == "idle_turn" else 0
            best = max(best, streak)
        solid_turn = next((l["turn"] for l in logs if l["action"] == "SOLIDIFY" and l["result_status"] == "ok"), None)
        keys = w.keys()
        item = {
            "first_step_tries": first_try, "max_reject_streak": best, "first_solidify_turn": solid_turn,
            "law": w["world_law"] if "world_law" in keys else None, "law_turn": w["law_turn"] if "law_turn" in keys else None,
            "world": w["code"] or "#%d（%s）" % (w["id"], w["status"]), "name": w["world_name"], "seed": w["seed_word"],
            "relic": bool(w["seed_relic_creation_id"]), "status": w["status"], "turns": w["turn_used"],
            "grows": grows, "merges": merges, "blocked": dict(blocked), "idle_turns": idle, "cache_hits": cache_hits,
            "creations": [("%s%s" % (c["display_name"], "" if c["display_name"] == c["canonical_word"] else "（%s）" % c["canonical_word"]),
                           "余景" if c["is_lingering"] else (c["codex_id"] or c["discovery_type"])) for c in creations],
            "near_miss": [r[0] for r in near], "blocked_examples": examples, "shifts": shifts,
        }
        out["worlds"].append(item)
        total["turns"] += w["turn_used"]
        total["grows"] += grows
        total["blocked"] += sum(blocked.values())
        total["idle"] += idle
        total["attempts"] += grows + sum(blocked.values())
    out["total"] = dict(total)
    out["tags_per_word"] = dict(tag_sizes)
    out["tag_counts"] = dict(tag_counts.most_common())
    conn.close()
    return out


def show(rep):
    print("══ %s" % rep["save"])
    for w in rep["worlds"]:
        print("  %s《%s》 种子「%s」%s｜%s｜用 %d 回合｜生长 %d（融合 %d）｜驳回/受阻 %s｜空转 %d｜缓存命中 %d" % (
            w["world"], w["name"] or "—", w["seed"], "（取种）" if w["relic"] else "", w["status"], w["turns"], w["grows"],
            w["merges"], {BLOCK.get(k, k): v for k, v in w["blocked"].items()} or "无", w["idle_turns"], w["cache_hits"]))
        print("    造物：%s" % ("、".join("%s[%s]" % c for c in w["creations"]) or "无"))
        print("    首步试了 %d 次｜首次定型在第 %s 回合｜最长连续被拦 %d 次%s" % (
            w["first_step_tries"], w["first_solidify_turn"] or "—", w["max_reject_streak"],
            "｜第 %s 回合立律「%s」" % (w["law_turn"], w["law"]) if w["law"] else ""))
        if w["near_miss"]:
            print("    擦肩：%s" % "、".join(w["near_miss"]))
        if w["shifts"]:
            print("    回合末：%s" % "；".join(w["shifts"]))
        for ex in w["blocked_examples"]:
            print("    · %s" % ex)
    t = rep["total"]
    if t.get("attempts"):
        print("  合计：尝试 %d 次，被拦 %d 次（%.0f%%），空转 %d 回合，前置条件失败 %d 次" % (
            t["attempts"], t.get("blocked", 0), 100.0 * t.get("blocked", 0) / t["attempts"], t.get("idle", 0),
            t.get("precondition", 0)))
        print("  定型 %d 次，封瓶 %d 次。以上都是玩家的动作次数，不等于裁判模型的调用次数："
              "缓存命中仍要补写一次观察，定型、封瓶、立律、蜕变另有调用；裁判的技术故障整步回滚，不进日志。" % (
                  t.get("solidify", 0), t.get("seal", 0)))
    sizes = rep["tags_per_word"]
    if sizes:
        n = sum(sizes.values())
        print("  非融合词的标签数：1 个 %d，2 个 %d（%.0f%% 是双标签）" % (sizes.get(1, 0), sizes.get(2, 0), 100.0 * sizes.get(2, 0) / n))
    print("  标签出现次数：%s" % " ".join("%s%d" % kv for kv in rep["tag_counts"].items()))
    print()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    for p in sys.argv[1:]:
        show(analyze(p))
