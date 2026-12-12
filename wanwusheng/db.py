"""SQLite 存档。一个玩家一个库文件，图鉴进度与初生记录都从已封瓶的世界里查出来，不另存。"""

import os
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS worlds (
    id INTEGER PRIMARY KEY,
    code TEXT,                       -- 封瓶时编号，如 永夜之境·001
    chapter_id TEXT NOT NULL,
    status TEXT NOT NULL,            -- active | awaiting_seal | sealed | incomplete | abandoned
    seed_word TEXT NOT NULL,
    seed_node_id INTEGER,
    seed_relic_creation_id INTEGER,  -- 跨局取种来源，可空
    relic_tags_json TEXT NOT NULL DEFAULT '[]',
    thesis TEXT,
    turn_used INTEGER NOT NULL DEFAULT 0,
    max_turns INTEGER NOT NULL DEFAULT 15,
    turn_retries INTEGER NOT NULL DEFAULT 0,
    world_law TEXT,                  -- 第四章：本局唯一的法则，首次异血融合时确立
    law_turn INTEGER,                -- 立律的回合
    law_meta_json TEXT,              -- 相撞的两条脉各自独有的标签
    world_name TEXT,
    closing_note TEXT,
    chronicle TEXT,
    visual_summary_json TEXT,
    scattered_json TEXT,             -- 余韵散词
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    sealed_at TEXT
);
CREATE TABLE IF NOT EXISTS nodes (
    id INTEGER PRIMARY KEY,
    world_id INTEGER NOT NULL,
    word TEXT NOT NULL,
    tags_json TEXT NOT NULL,
    parent_a_id INTEGER,
    parent_b_id INTEGER,
    depth INTEGER NOT NULL,          -- 从种子到本节点的最长路径节点数
    merge_depth INTEGER NOT NULL DEFAULT 0,
    merge_meta_json TEXT,            -- 融合节点：两父脉签名与是否异血
    feedback TEXT,
    visual_json TEXT,
    created_turn INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS veins (
    id INTEGER PRIMARY KEY,
    world_id INTEGER NOT NULL,
    label INTEGER NOT NULL,          -- 局内编号 #1 #2 ...
    tip_node_id INTEGER NOT NULL,
    status TEXT NOT NULL,            -- active | solidified | merged | lingering | scattered
    new_len INTEGER NOT NULL,
    resonance_codex_id TEXT,         -- 融合时的图鉴共鸣预告，定型时沿用
    stall_count INTEGER NOT NULL DEFAULT 0,          -- 第三章预留
    faded_node_ids_json TEXT NOT NULL DEFAULT '[]',  -- 第三章预留
    created_turn INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS creations (
    id INTEGER PRIMARY KEY,
    world_id INTEGER NOT NULL,
    vein_id INTEGER NOT NULL,
    canonical_word TEXT NOT NULL,
    display_name TEXT NOT NULL,
    bloodline_sig TEXT NOT NULL,
    active_tags_json TEXT NOT NULL,
    relic_tags_json TEXT NOT NULL,
    path_text TEXT NOT NULL,
    total_len INTEGER NOT NULL,
    merge_depth INTEGER NOT NULL,
    codex_id TEXT,
    discovery_type TEXT NOT NULL,    -- codex | first | variant | none
    is_lingering INTEGER NOT NULL DEFAULT 0,
    relic_used_by_world_id INTEGER,  -- 一物一传锁
    created_turn INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS near_misses (
    id INTEGER PRIMARY KEY,
    world_id INTEGER NOT NULL,
    codex_id TEXT NOT NULL,
    creation_id INTEGER NOT NULL,
    hint_pref INTEGER                -- 这次擦肩优先揭第几条确切提示（0 结构与深浅，1 血统）；旧记录为空，按 0 算
);
CREATE TABLE IF NOT EXISTS action_logs (
    id INTEGER PRIMARY KEY,
    world_id INTEGER NOT NULL,
    turn INTEGER NOT NULL,
    attempt_no INTEGER NOT NULL,
    action TEXT NOT NULL,
    params_json TEXT,
    note TEXT,
    result_status TEXT NOT NULL,
    detail_json TEXT,
    judge_cache_hit INTEGER,
    judge_raw_json TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS judge_cache (
    cache_key TEXT PRIMARY KEY,
    judge_version TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS requests (          -- 客户端请求号去重：同一个请求重发，回放原结果
    request_id TEXT PRIMARY KEY,
    world_id INTEGER NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_nodes_world ON nodes(world_id);
CREATE INDEX IF NOT EXISTS idx_veins_world ON veins(world_id);
CREATE INDEX IF NOT EXISTS idx_creations_world ON creations(world_id);
CREATE INDEX IF NOT EXISTS idx_creations_word ON creations(canonical_word);
"""


def default_db_path():
    """WWS_DB 指定库文件；否则按 WWS_PLAYER 分库，放在 ~/.wanwusheng/ 下。"""
    explicit = os.environ.get("WWS_DB")
    if explicit:
        return os.path.expanduser(explicit)
    player = os.environ.get("WWS_PLAYER", "default")
    safe = "".join(c for c in player if c.isalnum() or c in "-_") or "default"
    return os.path.join(os.path.expanduser("~/.wanwusheng"), safe + ".sqlite")


def connect(path):
    if path != ":memory:":
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    if path != ":memory:":
        # WAL：MCP 写库时，观察前端的只读轮询不会被锁住。这个设置会留在库文件里。
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
    conn.executescript(SCHEMA)
    if "mutation" not in {r[1] for r in conn.execute("PRAGMA table_info(nodes)")}:
        conn.execute("ALTER TABLE nodes ADD COLUMN mutation TEXT")   # 第二章：自动蜕变节点记它的蜕变型
    have = {r[1] for r in conn.execute("PRAGMA table_info(worlds)")}
    for column, kind in (("world_law", "TEXT"), ("law_turn", "INTEGER"), ("law_meta_json", "TEXT"), ("seal_seq", "INTEGER")):
        if column not in have:
            conn.execute("ALTER TABLE worlds ADD COLUMN %s %s" % (column, kind))     # 第四章：法则坍缩；封瓶先后
            if column == "seal_seq":           # 旧存档：已封的瓶子按封瓶时间补上序号
                for i, (wid,) in enumerate(conn.execute(
                        "SELECT id FROM worlds WHERE status='sealed' ORDER BY sealed_at, id").fetchall(), 1):
                    conn.execute("UPDATE worlds SET seal_seq=? WHERE id=?", (i, wid))
    if "hint_index" not in {r[1] for r in conn.execute("PRAGMA table_info(near_misses)")}:
        conn.execute("ALTER TABLE near_misses ADD COLUMN hint_index INTEGER")   # 封瓶时定下揭的是第几条；-1 是没揭
    if "hint_pref" not in {r[1] for r in conn.execute("PRAGMA table_info(near_misses)")}:
        conn.execute("ALTER TABLE near_misses ADD COLUMN hint_pref INTEGER")   # 封瓶后先揭玩家当时缺的那一条
    conn.commit()
    return conn
