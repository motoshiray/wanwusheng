"""窗口裁判：让另一个 AI 窗口来当裁判。

玩家的 MCP 服务需要裁判时，把题目（和 API 裁判收到的一模一样：守则、输入、回答格式）放进一个任务队列，
然后等着；裁判窗口通过 judge_next 领题、judge_answer 交卷。两个窗口各自起一个 MCP 服务进程，
靠同一个玩家名找到同一个队列文件（存档旁边的 <存档>.judge.sqlite，和存档分开，免得互相抢锁）。

同一道题重发（玩家那一步超时后再试一次）会复用队列里已有的那道题和它的答案，不会重复出题。
"""

import hashlib
import json
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    key TEXT NOT NULL,                 -- 题目的指纹：同一道题重发时复用
    task TEXT NOT NULL,                -- evolve / describe / mutate / seed / imagery / law / chronicle
    system TEXT NOT NULL,              -- 给裁判的守则
    input TEXT NOT NULL,               -- 题目本身（JSON）
    schema TEXT NOT NULL,              -- 回答必须符合的格式（JSON Schema）
    status TEXT NOT NULL,              -- pending | taken | answered | consumed
    answer TEXT,
    created_at REAL NOT NULL,
    taken_at REAL,
    answered_at REAL
);
CREATE INDEX IF NOT EXISTS idx_jobs_key ON jobs(key);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status, id);
"""

TASK_NAMES = {"evolve": "判一步接词（能不能成立、打什么脉性标签、写一句观察）",
              "describe": "给一步已经成立的接词写观察和选景观",
              "mutate": "写出一次时间蜕变之后的词",
              "seed": "给自拟的种子词打脉性标签",
              "imagery": "判断造物契合哪几页图鉴的意象",
              "law": "根据两条相撞的词脉写一句本界法则",
              "chronicle": "给封瓶的世界起名、写《创世志》"}

RECLAIM_AFTER = 180          # 领走的题这么久没交卷，就放回去让别的裁判（或同一个裁判）重领


def queue_path(db_path):
    return db_path + ".judge.sqlite" if db_path != ":memory:" else ":memory:"


def check(schema, value, where="答案"):
    """只认我们用到的那部分 JSON Schema：object / array / string（含 enum）。返回错误说明，合格返回 None。"""
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict):
            return "%s应该是一个对象" % where
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                return "%s缺少字段 %s" % (where, key)
        if schema.get("additionalProperties") is False:
            extra = [k for k in value if k not in props]
            if extra:
                return "%s多了不认识的字段：%s" % (where, "、".join(extra))
        for key, sub in props.items():
            if key in value:
                err = check(sub, value[key], "%s.%s" % (where, key))
                if err:
                    return err
        return None
    if kind == "array":
        if not isinstance(value, list):
            return "%s应该是一个列表" % where
        for i, item in enumerate(value):
            err = check(schema.get("items", {}), item, "%s[%d]" % (where, i))
            if err:
                return err
        return None
    if kind == "string":
        if not isinstance(value, str):
            return "%s应该是文本" % where
        if "enum" in schema and value not in schema["enum"]:
            return "%s只能是这些之一：%s" % (where, "、".join(schema["enum"]))
        return None
    return None


class Queue:
    def __init__(self, path):
        self.conn = sqlite3.connect(path, timeout=10, isolation_level=None)   # 自动提交：每次读写都立刻落地
        self.conn.row_factory = sqlite3.Row
        if path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)

    def close(self):
        self.conn.close()

    # ---------------------------------------------------------------- 玩家这边：出题、等答案
    def submit(self, task, system, user, schema, wait, poll=0.4):
        """出一道题并等答案；等不到就返回 None（题留在队列里，下次重发同一道题会接着等它）。"""
        key = hashlib.sha256(json.dumps([task, system, user], ensure_ascii=False).encode("utf-8")).hexdigest()
        row = self.conn.execute("SELECT id FROM jobs WHERE key=? AND status IN ('pending','taken','answered') "
                                "ORDER BY id DESC LIMIT 1", (key,)).fetchone()
        if row:
            job_id = row["id"]
        else:
            job_id = self.conn.execute(
                "INSERT INTO jobs(key, task, system, input, schema, status, created_at) VALUES(?,?,?,?,?,'pending',?)",
                (key, task, system, user, json.dumps(schema, ensure_ascii=False), time.time())).lastrowid
        deadline = time.time() + wait
        while True:
            got = self.conn.execute("SELECT status, answer FROM jobs WHERE id=?", (job_id,)).fetchone()
            if got and got["status"] == "answered":
                self.conn.execute("UPDATE jobs SET status='consumed' WHERE id=?", (job_id,))
                return got["answer"]
            if time.time() >= deadline:
                return None
            time.sleep(poll)

    # ---------------------------------------------------------------- 裁判这边：领题、交卷
    def next(self, wait, poll=0.5):
        deadline = time.time() + max(0, wait)
        while True:
            self.conn.execute("UPDATE jobs SET status='pending', taken_at=NULL WHERE status='taken' AND taken_at < ?",
                              (time.time() - RECLAIM_AFTER,))
            row = self.conn.execute("SELECT * FROM jobs WHERE status='pending' ORDER BY id LIMIT 1").fetchone()
            if row:
                taken = self.conn.execute("UPDATE jobs SET status='taken', taken_at=? WHERE id=? AND status='pending'",
                                          (time.time(), row["id"])).rowcount
                if taken:
                    return {"result": "job", "job_id": row["id"], "task": row["task"],
                            "what": TASK_NAMES.get(row["task"], row["task"]),
                            "instructions": row["system"], "input": json.loads(row["input"]),
                            "answer_format": json.loads(row["schema"]),
                            "how_to_answer": "按 instructions 判断 input，用 judge_answer 交回一个符合 answer_format 的 JSON 对象。"}
            if time.time() >= deadline:
                return {"result": "idle", "message": "现在没有要判的题。接着调用 judge_next 等下一道。"}
            time.sleep(poll)

    def answer(self, job_id, answer):
        row = self.conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            return {"result": "error", "message": "没有这道题：%r" % (job_id,)}
        if row["status"] in ("answered", "consumed"):
            return {"result": "error", "message": "这道题已经交过卷了"}
        if isinstance(answer, str):
            try:
                answer = json.loads(answer)
            except ValueError:
                return {"result": "error", "message": "answer 不是合法的 JSON，请交一个 JSON 对象"}
        err = check(json.loads(row["schema"]), answer)
        if err:
            return {"result": "error", "message": "答案格式不对：%s。改好再交一次（这道题还归你）。" % err}
        self.conn.execute("UPDATE jobs SET status='answered', answer=?, answered_at=? WHERE id=?",
                          (json.dumps(answer, ensure_ascii=False), time.time(), job_id))
        return {"result": "ok", "message": "收到。接着调用 judge_next 领下一道。"}
