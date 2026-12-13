"""观察前端的本地服务：只读 API + 静态页面 + 美术素材，单端口，不依赖第三方库。

每个请求各开一个只读的 SQLite 连接（mode=ro），所以它不可能改动存档；库是 WAL 模式，
MCP 那边写库时这里照常能读。

运行：python3 run_viewer.py     （默认 http://127.0.0.1:8791）
环境变量：WWS_VIEWER_PORT、WWS_PLAYER / WWS_DB（不设则取 ~/.wanwusheng 里最近改动的那个库）
"""

import glob
import hashlib
import json
import mimetypes
import os
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

from .engine import CONFIG, Engine, load_chapters

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "viewer")
HERE = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(ROOT, "static")
ASSET_DIR = os.path.join(ROOT, "assets")
SAVE_DIR = os.path.expanduser("~/.wanwusheng")
CHAPTER_ORDINAL = {"eternal_night": "第一章", "garden_of_time": "第二章", "sea_of_oblivion": "第三章", "unwritten_cosmos": "第四章"}
DEFAULT_PORT = 8791
KIND = {"EXTEND": "extend", "BRANCH": "branch", "MERGE": "merge", "SOLIDIFY": "solidify", "SEAL": "seal",
        "ABANDON": "abandon"}


class NotFound(Exception):
    pass


# ------------------------------------------------------------------ 存档定位
def _touched(path):
    """存档最后一次写入的时间：WAL 模式下新写的东西先进 -wal 文件，主库的修改时间不一定动。"""
    return max(os.path.getmtime(p) for p in (path, path + "-wal") if os.path.exists(p))


def list_players():
    names = []
    for path in glob.glob(os.path.join(SAVE_DIR, "*.sqlite")):
        names.append((_touched(path), os.path.basename(path)[:-len(".sqlite")]))
    return [n for _, n in sorted(names, reverse=True)]


def resolve_db(player=None):
    """返回 (玩家名, 库路径)。没有任何存档时路径为 None。"""
    if player:
        safe = "".join(c for c in player if c.isalnum() or c in "-_")
        if safe != player:             # 不悄悄改名：两个不同的名字不能落到同一个存档上
            raise NotFound("玩家名只能用字母、数字、- 和 _")
        path = os.path.join(SAVE_DIR, safe + ".sqlite")
        root = os.path.realpath(SAVE_DIR)
        if not os.path.exists(path) or os.path.dirname(os.path.realpath(path)) != root:
            raise NotFound("没有玩家「%s」的存档" % player)
        return safe, path
    if os.environ.get("WWS_DB"):
        path = os.path.expanduser(os.environ["WWS_DB"])
        return os.path.basename(path), (path if os.path.exists(path) else None)
    if os.environ.get("WWS_PLAYER"):
        return resolve_db(os.environ["WWS_PLAYER"])
    players = list_players()
    if not players:
        return None, None
    return players[0], os.path.join(SAVE_DIR, players[0] + ".sqlite")


class Reader(Engine):
    """只读地借用引擎里现成的查询与视图，不建表、不写库、没有裁判。"""

    def __init__(self, path):  # 故意不调用父类的 __init__
        self.conn = sqlite3.connect("file:%s?mode=ro" % quote(path), uri=True)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA busy_timeout=3000")
        self.judge, self.rng = None, None
        self.cfg = dict(CONFIG)
        self.chapters = load_chapters()


# ------------------------------------------------------------------ 素材
def load_manifest():
    try:
        with open(os.path.join(ASSET_DIR, "manifest.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def asset_url(manifest, role):
    """素材地址带上文件的修改时间：图一换，浏览器就不会再用缓存里的旧图。"""
    item = manifest.get(role)
    if not item:
        return None
    try:
        version = int(os.path.getmtime(os.path.join(ASSET_DIR, item["file"])))
    except OSError:
        version = 0
    return "/assets/%s?v=%d" % (item["file"], version)


def plate_urls(manifest):
    """瓶内底景：plate-<章节>-<地貌>。每章第一张也记作 default，裁判选了没有图的地貌时用它。"""
    plates = {}
    for role in sorted(manifest):
        if role.startswith("plate-"):
            chapter, terrain = role[len("plate-"):].rsplit("-", 1)
            urls = plates.setdefault(chapter, {})
            urls[terrain] = asset_url(manifest, role)
    for chapter, urls in plates.items():
        order = PLATE_DEFAULT.get(chapter)
        urls["default"] = urls.get(order) or next(iter(urls.values()))
    return plates


def cabinet_urls(manifest):
    """收藏柜的三段图；缺一段就当没有，前端退回旧的陈列架。"""
    urls = {part: asset_url(manifest, "cabinet-" + part) for part in ("top", "row", "bottom")}
    return urls if all(urls.values()) else None


PLATE_DEFAULT = {"eternal_night": "void", "garden_of_time": "flower_bed", "sea_of_oblivion": "open_sea",
                 "unwritten_cosmos": "loom_field"}


def bottle_urls(manifest):
    """每章一只瓶子；没有专属瓶子的章节用默认那只。"""
    urls = {"default": asset_url(manifest, "bottle")}
    for role in manifest:
        if role.startswith("bottle-"):
            urls[role[len("bottle-"):]] = asset_url(manifest, role)
    return urls


# ------------------------------------------------------------------ 数据拼装
def world_dag(r, world_id):
    """完整的词脉图与逐回合事件，供星图与回放使用。"""
    nodes = []
    by_id = {}
    for n in r._q("SELECT * FROM nodes WHERE world_id=? ORDER BY id", world_id):
        item = {"id": n["id"], "word": n["word"], "tags": json.loads(n["tags_json"]),
                "parents": [p for p in (n["parent_a_id"], n["parent_b_id"]) if p is not None],
                "depth": n["depth"], "turn": n["created_turn"], "feedback": n["feedback"],
                "mutation": r._mutation_of(n),
                "visual": json.loads(n["visual_json"] or "null")}
        nodes.append(item)
        by_id[n["id"]] = item
    creations = {c["vein_id"]: c for c in r._q("SELECT * FROM creations WHERE world_id=?", world_id)}
    rows = r._nodes(world_id)
    veins = []
    for v in r._q("SELECT * FROM veins WHERE world_id=? ORDER BY label", world_id):
        c = creations.get(v["id"])
        veins.append({"label": v["label"], "status": v["status"], "tip": v["tip_node_id"],
                      "born": v["created_turn"], "new_len": v["new_len"],
                      "creation": None if not c else {
                          "display_name": c["display_name"], "canonical_word": c["canonical_word"],
                          "turn": c["created_turn"], "discovery": c["discovery_type"],
                          "lingering": bool(c["is_lingering"])}})
    events = []
    fade_at = _fade_turns(r, world_id, rows)
    for nid, turns in fade_at.items():
        if nid in by_id:
            by_id[nid].update(turns)
    for log in r._q("SELECT * FROM action_logs WHERE world_id=? ORDER BY id", world_id):
        d = json.loads(log["detail_json"] or "null") or {}
        params = json.loads(log["params_json"] or "null") or {}
        status = log["result_status"]
        if status == "precondition":      # 没发生任何事，只是统计用的记录
            continue
        if log["action"] == "MUTATION":   # 第二章：回合末时间自己动了一下
            node = by_id.get(d.get("node_id")) or next(
                (n for n in nodes if n["mutation"] and n["word"] == d.get("new_word") and n["turn"] == log["turn"]), None)
            events.append({"turn": log["turn"], "attempt": 1, "action": "mutation", "status": status, "ok": True,
                           "note": None, "mtype": d.get("type"), "skipped": bool(d.get("skipped")),
                           "word": d.get("new_word"), "from": [d["from"]] if d.get("from") else [], "tags": d.get("tags"),
                           "feedback": d.get("feedback"), "vein": d.get("vein_id"), "visual": d.get("visual_tags"),
                           "node": node["id"] if node else None})
            continue
        if log["action"] == "PROBE":      # 定型前的探查：不耗回合
            events.append({"turn": log["turn"], "attempt": 1, "action": "probe", "status": status, "ok": True,
                           "note": log["note"], "vein": d.get("vein_id"), "word": d.get("tip_word"),
                           "match": d.get("match"), "nudge": d.get("nudge"), "probes_left": d.get("probes_left")})
            continue
        if log["action"] == "FADE":       # 第三章：回合末，一条被搁置的脉忘了一个词（褪色画在哪见 _fade_turns）
            events.append({"turn": log["turn"], "attempt": 1, "action": "fade", "status": status, "ok": True,
                           "note": None, "word": d.get("word"), "tags": d.get("tags"), "vein": d.get("vein_id"),
                           "lost": d.get("lost_tags") or [], "total_len": d.get("total_len")})
            continue
        ok = status in ("ok", "sealed")
        ev = {"turn": log["turn"], "attempt": log["attempt_no"], "action": KIND.get(log["action"], "other"),
              "status": status, "note": log["note"] if ok else None, "ok": ok}
        if status == "ok" and "new_word" in d:
            node = by_id.get(d.get("node_id")) or next(
                (n for n in nodes if not n["mutation"] and n["word"] == d["new_word"] and n["turn"] == log["turn"]), None)
            ev.update(word=d["new_word"], tags=d.get("tags"), feedback=d.get("feedback"), vein=d.get("vein_id"),
                      visual=d.get("visual_tags"), resonance=bool(d.get("codex_resonance")), law=d.get("law"),
                      node=node["id"] if node else None,
                      **{"from": [by_id[p]["word"] for p in node["parents"]] if node else []})
        elif status == "ok" and log["action"] == "SOLIDIFY":
            ev.update(word=d.get("canonical_word"), display_name=d.get("display_name"),
                      sig=d.get("bloodline") or d.get("bloodline_sig"), discovery=d.get("discovery"),
                      near_miss=bool(d.get("near_miss")), nudge=d.get("nudge"), codex=d.get("codex_unlocked"),
                      vein=str(params.get("vein_id", "")))
        elif status in ("stagnant", "broken", "chapter_violation", "rule_blocked", "idle_turn"):
            ev.update(word=params.get("new_word"), reason=d.get("reason"), kind=d.get("kind") or status)
        events.append(ev)
    return {"nodes": nodes, "veins": veins, "events": events}


def _fade_turns(r, world_id, rows):
    """第三章的褪色是各脉各自的事。返回 {节点 id: {"faded_turn": 回合, "faded_in": {"#脉": 回合}}}：
    faded_in 是哪几条脉在第几回合忘了它；只有还记着它的脉都忘了，才有 faded_turn（整个世界都忘了，词脉图上整个画淡）。
    「还记着它的脉」：路径上有它的所有脉，融合掉的那几条除外（它们的记忆已经并进融合出来的新脉）。
    新脉开出来时就继承来路上的遗忘，算在它诞生的那一回合。旧日志没记节点 id，按词在那条脉忘掉的节点里认。"""
    veins = r._q("SELECT * FROM veins WHERE world_id=? ORDER BY label", world_id)
    if not veins or "faded_node_ids_json" not in veins[0].keys():
        return {}
    by_label = {v["label"]: v for v in veins}
    anc = {v["label"]: r._ancestors(rows, v["tip_node_id"]) for v in veins}
    forgot = {v["label"]: set(json.loads(v["faded_node_ids_json"] or "[]")) & anc[v["label"]] for v in veins}
    when = {}                                            # (脉, 节点) → 回合
    for log in r._q("SELECT turn, detail_json FROM action_logs WHERE world_id=? AND action='FADE' ORDER BY id", world_id):
        d = json.loads(log["detail_json"] or "null") or {}
        label = int(str(d.get("vein_id") or "#0").lstrip("#") or 0)
        if label not in by_label:
            continue
        nid = d.get("node_id")
        if nid is None:
            cand = sorted((i for i in forgot[label] if rows[i]["word"] == d.get("word") and (label, i) not in when),
                          key=lambda i: (rows[i]["created_turn"], i))
            nid = cand[0] if cand else None
        if nid is not None:
            when.setdefault((label, nid), log["turn"])
    out = {}
    for nid in set().union(*forgot.values()):
        holders = [v["label"] for v in veins if nid in anc[v["label"]] and v["status"] != "merged"]
        faded_in = {"#%d" % l: when.get((l, nid), by_label[l]["created_turn"]) for l in holders if nid in forgot[l]}
        if not faded_in:
            continue
        item = {"faded_in": faded_in}
        if len(faded_in) == len(holders):
            item["faded_turn"] = max(faded_in.values())
        out[nid] = item
    return out


def bottle_card(r, w, manifest):
    creations = r._q("SELECT * FROM creations WHERE world_id=? ORDER BY id", w["id"])
    codex = [r._codex_entry(c["codex_id"]) for c in creations if c["codex_id"]]
    return {
        "world_id": w["id"], "code": w["code"], "world_name": w["world_name"],
        "chapter": r._chapter(w)["chapter_name"], "chapter_id": w["chapter_id"], "seed": w["seed_word"],
        "creations": sum(1 for c in creations if not c["is_lingering"]),
        "lingering": sum(1 for c in creations if c["is_lingering"]),
        "codex": [{"id": e["id"], "name": e["name"], "tier": e["tier"]} for e in codex],
        "visual_summary": json.loads(w["visual_summary_json"] or "null"),
        "sealed_at": w["sealed_at"],
        "seed_from_world_id": None if not w["seed_relic_creation_id"] else r._one(
            "SELECT world_id FROM creations WHERE id=?", w["seed_relic_creation_id"])[0],
    }


def api_active_world(r, manifest):
    w = r._one("SELECT * FROM worlds WHERE status IN ('active','awaiting_seal') ORDER BY id DESC LIMIT 1")
    if w:
        return {"mode": "active", "state": r._state(w["id"]), "dag": world_dag(r, w["id"])}
    latest = r._one("SELECT * FROM worlds WHERE status='sealed' ORDER BY id DESC LIMIT 1")
    if latest:
        return {"mode": "resting", "latest": dict(bottle_card(r, latest, manifest),
                                                   chronicle=latest["chronicle"], closing_note=latest["closing_note"])}
    return {"mode": "empty"}


def api_codex(r, manifest):
    view = r.view_codex()
    for ch in view["chapters"]:
        meta = r.chapters[ch["chapter_id"]]
        ch.update(ordinal=CHAPTER_ORDINAL.get(ch["chapter_id"], ""), subtitle=meta.get("chapter_subtitle"),
                  epigraph=meta.get("epigraph"), cover=asset_url(manifest, "cover-" + ch["chapter_id"]))
        for e in ch["entries"]:
            if e["unlocked"]:
                e["image"] = asset_url(manifest, e["id"])
                e["imagery"] = next(x["imagery"] for x in meta["codex"] if x["id"] == e["id"])
    return view


def api_collection(r, manifest):
    bottles = [bottle_card(r, w, manifest) for w in r._q("SELECT * FROM worlds WHERE status='sealed' ORDER BY id")]
    codes = {b["world_id"]: b["code"] for b in bottles}
    edges = []
    for c in r._q("SELECT * FROM creations WHERE relic_used_by_world_id IS NOT NULL ORDER BY id"):
        target = r._one("SELECT status FROM worlds WHERE id=?", c["relic_used_by_world_id"])
        edges.append({"from_world_id": c["world_id"], "creation": c["canonical_word"],
                      "to_world_id": c["relic_used_by_world_id"], "to_status": target["status"] if target else None,
                      "from_code": codes.get(c["world_id"]), "to_code": codes.get(c["relic_used_by_world_id"])})
    return {"bottles": bottles, "lineage_edges": edges, "bottle_image": asset_url(manifest, "bottle")}


def api_bottle(r, manifest, world_id):
    w = r._one("SELECT * FROM worlds WHERE id=?", world_id)
    if not w or w["status"] != "sealed":
        raise NotFound("没有这只世界瓶：%s" % world_id)
    bottle = r._bottle(w)
    for entry in bottle["lineage"]["seeded_to"]:
        target = r._one("SELECT status, world_name FROM worlds WHERE id=?", entry["to_world_id"])
        entry.update(to_status=target["status"], to_world_name=target["world_name"])
    if bottle["lineage"]["seed_from"]:
        src = r._one("SELECT w.id, w.world_name FROM creations c JOIN worlds w ON w.id=c.world_id WHERE c.id=?",
                     w["seed_relic_creation_id"])
        bottle["lineage"]["seed_from"].update(world_id=src["id"], world_name=src["world_name"])
    bottle["relic_tags"] = json.loads(w["relic_tags_json"])
    bottle["chapter_id"] = w["chapter_id"]
    bottle["turn_used"], bottle["max_turns"] = w["turn_used"], w["max_turns"]
    return {"bottle": bottle, "dag": world_dag(r, w["id"]), "card": bottle_card(r, w, manifest)}


# ------------------------------------------------------------------ HTTP
def build_id():
    """前端的版本：页面脚本、样式、素材清单和服务端代码的指纹（文件名、大小、纳秒级修改时间）。
    任何一个变了，开着的页面就自己重新加载；只是重启服务、内容没变，就不打断正在看的页面。存档变化不算。"""
    h = hashlib.sha1()
    for folder, exts in ((STATIC_DIR, (".js", ".css", ".html")), (ASSET_DIR, (".json",)), (HERE, (".py",))):
        for name in sorted(os.listdir(folder)):
            if name.endswith(exts):
                st = os.stat(os.path.join(folder, name))
                h.update(("%s|%d|%d;" % (name, st.st_size, st.st_mtime_ns)).encode())
    return h.hexdigest()[:12]


def route_api(path, query):
    """返回 (状态码, 可序列化对象)。"""
    try:
        player, db_path = resolve_db((query.get("player") or [None])[0])
    except NotFound as e:
        return 404, {"error": str(e)}
    manifest = load_manifest()
    base = {"player": player, "players": list_players(), "build": build_id()}
    if path == "/api/meta":
        return 200, dict(base, bottle_image=asset_url(manifest, "bottle"), bottles=bottle_urls(manifest), plates=plate_urls(manifest),
                              cabinet=cabinet_urls(manifest), texture=asset_url(manifest, "page-texture"),
                         has_save=bool(db_path))
    if not db_path:
        empty = {"/api/active-world": {"mode": "empty"}, "/api/codex": {"chapters": [], "discoveries": []},
                 "/api/collection": {"bottles": [], "lineage_edges": []}}
        if path in empty:
            return 200, dict(empty[path], **base)
        return 404, {"error": "还没有任何存档"}
    r = Reader(db_path)
    try:
        r.conn.execute("BEGIN")              # 只读快照：一个请求里读到的要么全是旧态，要么全是新态
        if path == "/api/active-world":
            return 200, dict(api_active_world(r, manifest), **base)
        if path == "/api/codex":
            return 200, dict(api_codex(r, manifest), **base)
        if path == "/api/collection":
            return 200, dict(api_collection(r, manifest), **base)
        if path.startswith("/api/collection/"):
            tail = path[len("/api/collection/"):]
            if not tail.isdigit():
                return 404, {"error": "世界编号须为数字"}
            return 200, dict(api_bottle(r, manifest, int(tail)), **base)
        return 404, {"error": "没有这个接口：%s" % path}
    except NotFound as e:
        return 404, {"error": str(e)}
    finally:
        r.close()


class Handler(BaseHTTPRequestHandler):
    server_version = "wanwusheng-viewer"

    def log_message(self, fmt, *args):  # 轮询很密，不往终端刷访问日志
        pass

    def _send(self, code, body, ctype, cache="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _file(self, base, rel, cache):
        full = os.path.realpath(os.path.join(base, rel))
        if not full.startswith(os.path.realpath(base) + os.sep) or not os.path.isfile(full):
            return self._send(404, b"not found", "text/plain; charset=utf-8")
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with open(full, "rb") as f:
            self._send(200, f.read(), ctype, cache)

    def do_GET(self):
        url = urlparse(self.path)
        path = unquote(url.path)
        if path.startswith("/api/"):
            try:
                code, obj = route_api(path, parse_qs(url.query))
            except Exception as e:  # 单个请求出错不该让服务退出
                code, obj = 500, {"error": "%s: %s" % (type(e).__name__, e)}
            return self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                              "application/json; charset=utf-8")
        if path.startswith("/assets/") and not path.endswith(".private.json"):
            return self._file(ASSET_DIR, path[len("/assets/"):], "max-age=3600")
        if path.startswith("/static/"):
            return self._file(STATIC_DIR, path[len("/static/"):], "no-cache")
        if path in ("/", "/index.html"):
            return self._file(STATIC_DIR, "index.html", "no-cache")
        self._send(404, b"not found", "text/plain; charset=utf-8")

    do_HEAD = do_GET


def main():
    port = int(os.environ.get("WWS_VIEWER_PORT") or os.environ.get("PORT") or DEFAULT_PORT)
    args = sys.argv[1:]
    if args[:1] == ["--port"] and len(args) > 1:
        args = args[1:]
    if args and args[0].isdigit():
        port = int(args[0])
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        print("端口 %d 已被占用。换一个：python3 run_viewer.py %d" % (port, port + 1))
        sys.exit(1)
    player, db_path = resolve_db()
    print("万物生 · 观察前端  http://127.0.0.1:%d" % port)
    print("存档：%s" % (db_path or "（还没有存档，开一局之后刷新页面即可）"))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
