"""MCP 服务（stdio，按行分隔的 JSON-RPC）。不依赖第三方库。

运行：python3 -m wanwusheng.server
环境变量：WWS_PLAYER（分库用的玩家名）、WWS_DB（直接指定库文件）、WWS_JUDGE、WWS_JUDGE_MODEL
"""

import json
import sys
import traceback

from . import __version__
from .db import default_db_path
from .engine import Engine, load_chapters
from .judge import default_judge

PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18")

INSTRUCTIONS = (
    "《万物生》：从一个种子词出发，在最多 15 回合里长出一座小世界，封进瓶子。\n"
    "流程：start_world 开局 → 反复 take_action → SEAL 封瓶。"
    "开局的返回里已经带着本章的法则和全部图鉴线索，不必再另外查一遍图鉴。\n"
    "为了省 token：章节法则、图鉴线索和节点 id 只在 start_world 时给一次；take_action 每步只回这一步的结果和精简状态"
    "（各条活跃词脉的路径、全长 len、新生数 new、血统 blood，以及已定型的造物），够你接着走。"
    "想再看完整状态用 get_world_state，或给 take_action 加 verbose: true。"
    "更省的玩法是一次提交好几步：给 take_action 传 steps（最多 8 步），它会按顺序执行，"
    "遇到某一步没成立、回合末发生了蜕变或有词褪色、或定型时擦肩，就停下把结果给你，后面的步骤不执行（这不是出错）。"
    "新词脉的编号总是当前最大编号加一；步骤里的 vein_id 写 \"last\" 表示这一批里上一步动过的那条脉。"
    "时间花园里，精简状态的 shift 是下一次蜕变：第几回合末、哪一型、带什么标签、此刻会落在哪条脉上。"
    "遗忘之海里，被搁置的脉会多出 idle（已经搁置的回合数，如 2/3，满了就忘一个词）和 fades（到时会褪色的那个词）；"
    "路径里写作〔词〕的已经褪色，不再算进血统和全长。回合末有词褪色时，多步提交也会停下。"
    "有的章节要靠本局第一次异血融合来立律：精简状态的 law 是本局的法则（还没立就是「未立」），立律的那一步多步提交也会停下。\n"
    "动作（每个耗 1 回合，SEAL 与 ABANDON 不耗）：EXTEND 接词｜BRANCH 分枝（活跃词脉 < 3；源是永驻种子或活跃词脉上的节点）｜"
    "MERGE 融合两条活跃词脉的末端｜SOLIDIFY 定型（全长 ≥ 3 且新生数 ≥ 2；定型后不可再延伸或分枝）｜"
    "SEAL 封瓶（需已定型 ≥ 1）｜ABANDON 放弃。\n"
    "两个数：全长＝从种子到这条脉末端的节点数，分枝会继承源节点以上的整段路径；新生数＝这条脉自己长出来的节点数"
    "（分枝从 1 起，融合记 2）。一个造物最少要 3 回合。\n"
    "每个新词会被打上 1–2 个脉性标签，一条脉路径上的标签合起来是它的血统；章节规则和隐藏图鉴都查血统。\n"
    "血统分开写：本界＝这一局长出来的标签，遗痕＝取种时从旧世界带来的标签（如 本界【忆】｜遗痕【热·暗】）。"
    "章节规则只认本界；隐藏图鉴两者都算，包括「不得含某标签」的条件，所以取种会改变这一局够得到哪些图鉴。\n"
    "隐藏图鉴看两样：造物本身是什么，以及它是怎么长出来的（单脉还是融合、血统里有什么、长了多深）。"
    "融合分异血与近亲：两条脉分开之后各自新长的那一段，各有对方那一段没有的标签，才算异血（共有的种子和祖段不算）。"
    "从一条脉上分出去的枝，和母脉照样可以异血融合，只要分开之后两边都长出了对方没有的东西；"
    "一方分开之后什么都没长（比如枝就是从母脉的末端分出去、母脉之后没再接词），必是近亲。"
    "定型的造物「是什么」对上了某一页、长法却不对时，算一次「擦肩」：当下会告诉你差在哪一类（结构、深浅、缺几样、多了什么），"
    "不合的每一类都会列出来，但不说具体要什么；封瓶后再揭开那一页的一条确切脉象。\n"
    "受阻或驳回不耗回合，同一回合可重试 2 次，第 3 次空转。没有分数，觉得世界完整了就封瓶。"
    "note 是选填的一句创作札记，会留在瓶子里。"
)

_WORLD = {"type": "integer", "description": "世界 id（start_world 返回）"}
_CHAPTERS = load_chapters()          # 章节清单从配置目录读，加一章不用改这里
TOOLS = [
    {
        "name": "start_world",
        "description": "开一局。chapter_id：" + "、".join("%s（%s）" % (k, v["chapter_name"]) for k, v in _CHAPTERS.items()) + "。"
                       "每章有一条自己的法则，开局时给出。"
                       "seed_word 不填则从章节种子池随机；自由创世可自拟种子词。"
                       "relic_creation_id：从自己旧瓶里取一个定型造物作种子（跨局取种，每个造物只能被取一次），与 seed_word 二选一。"
                       "thesis：选填的一句创世命题。返回初始态势。",
        "inputSchema": {"type": "object", "properties": {
            "chapter_id": {"type": "string", "enum": list(_CHAPTERS)},
            "seed_word": {"type": "string"},
            "relic_creation_id": {"type": "integer"},
            "thesis": {"type": "string"}}, "required": ["chapter_id"]},
    },
    {
        "name": "get_world_state",
        "description": "读取一局的当前完整状态（断点续玩用）。已封瓶的世界返回世界瓶全文。",
        "inputSchema": {"type": "object", "properties": {"world_id": _WORLD}, "required": ["world_id"]},
    },
    {
        "name": "take_action",
        "description": "提交一个动作，返回判定结果与更新后的完整状态。params 按动作填写：\n"
                       "EXTEND {vein_id, new_word}\n"
                       "BRANCH {source_type: \"seed\", new_word} 从永驻种子分枝；"
                       "或 {source_word, vein_id?, new_word} 从活跃词脉路径上的某个词分枝（也可用 source_id 指定节点 id）\n"
                       "MERGE {vein_a_id, vein_b_id, new_word}\n"
                       "SOLIDIFY {vein_id, display_name?}（display_name 只是展示用别名）\n"
                       "SEAL {closing_note?}\n"
                       "ABANDON {}\n"
                       "也可以不传 action，改传 steps：[{action, params, note?}, …]，一次走好几步（见总说明）。\n"
                       "vein_id 写作 \"#1\" 或 1。new_word 为 1–6 个字的词（是词，不是句子）。note 选填。"
                       "expected_turn 选填：填当前回合数，可防止重复提交。request_id 选填：超时重发时带同一个编号，结果会原样回放。",
        "inputSchema": {"type": "object", "properties": {
            "world_id": _WORLD,
            "action": {"type": "string", "enum": ["EXTEND", "BRANCH", "MERGE", "SOLIDIFY", "SEAL", "ABANDON"]},
            "params": {"type": "object"},
            "steps": {"type": "array", "items": {"type": "object"}, "description": "一次提交多步，与 action 二选一"},
            "note": {"type": "string"},
            "expected_turn": {"type": "integer"},
            "request_id": {"type": "string", "description": "选填，你为这次提交起的唯一编号；超时重发同一个编号不会重复执行、也不会多扣重试"},
            "verbose": {"type": "boolean", "description": "true 时返回完整状态；默认只回精简状态"}},
            "required": ["world_id"]},
    },
    {
        "name": "view_codex",
        "description": "翻看隐藏图鉴：进度、诗意线索、已揭开的脉象提示，以及自己收集的初生词条与异种血统。chapter_id 不填看全部。",
        "inputSchema": {"type": "object", "properties": {"chapter_id": {"type": "string"}}},
    },
    {
        "name": "view_collection",
        "description": "世界收藏柜。不传 world_id：已封存的世界瓶列表、瓶谱关系与进行中的对局。"
                       "传 world_id：该世界瓶完整详情（铭牌、谱系、札记、结语、《创世志》、可取种造物）。",
        "inputSchema": {"type": "object", "properties": {"world_id": _WORLD}},
    },
]


def call_tool(engine, name, args):
    args = args or {}
    if name == "start_world":
        return engine.start_world(args.get("chapter_id"), args.get("seed_word"),
                                  args.get("relic_creation_id"), args.get("thesis"))
    if name == "get_world_state":
        return engine.get_world_state(args.get("world_id"))
    if name == "take_action":
        return engine.take_action(args.get("world_id"), args.get("action"), args.get("params"),
                                  args.get("note"), args.get("expected_turn"), args.get("request_id"))
    if name == "view_codex":
        return engine.view_codex(args.get("chapter_id"))
    if name == "view_collection":
        return engine.view_collection(args.get("world_id"))
    raise KeyError(name)


# ------------------------------------------------------------------ 省 token 的精简输出
# 这是给 AI 玩的游戏，玩家每走一步都要把返回读进上下文。所以每步只回「变了什么 + 接下来要用的」，
# 不变的东西（章节法则、图鉴线索、创世命题）只在开局给一次；要完整状态用 verbose 或 get_world_state。
_MARK = {"first": "初生", "variant": "异种"}


def dumps(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def _brief_creation(c, with_id=False):
    name = c["display_name"] if c["display_name"] == c["canonical_word"] else "%s＝%s" % (c["display_name"], c["canonical_word"])
    mark = "图鉴·" + c["codex"]["name"] if c.get("codex") else _MARK.get(c["discovery"])
    text = name + ("｜" + mark if mark else "")
    return {"id": c["creation_id"], "name": text, "blood": c["bloodline"]} if with_id else text


def brief_state(s):
    veins = []
    for v in s["veins"]:
        item = {"id": v["vein_id"], "path": v["path"], "len": v["total_len"], "new": v["new_len"], "blood": v["bloodline"]}
        if v["can_solidify"]:
            item["can_solidify"] = True
        if v["codex_resonance"]:
            item["resonance"] = True
        stall = v.get("stall") or {}
        if stall.get("count") and stall.get("next_to_fade"):    # 遗忘之海：被搁置了几回合、到时忘哪个词
            item["idle"] = "%d/%d" % (v["stall"]["count"], v["stall"]["limit"])
            item["fades"] = v["stall"]["next_to_fade"]
        veins.append(item)
    out = {"world_id": s["world_id"], "turn_used": s["turn"]["used"], "turn_left": s["turn"]["remaining"],
           "retries_left": s["retries"]["left"], "slots": s["slots"], "seed": s["seed"]["word"], "veins": veins}
    if s["creations"]:
        out["made"] = [_brief_creation(c) for c in s["creations"]]
    if s.get("next_mutation"):
        m = s["next_mutation"]
        out["shift"] = {"at_end_of_turn": m["at_end_of_turn"], "type": m["type"], "tags": "·".join(m["tags"]),
                        "vein": m["vein_id"]}
    if "law" in s:
        out["law"] = s["law"]["text"] if s["law"] else "未立"
    if s["status"] != "active":
        out["status"] = s["status"]
    if s.get("next"):
        out["next"] = s["next"]
    return out


def brief_bottle(b):
    out = {"world_id": b["world_id"], "code": b["nameplate"]["code"], "world_name": b["nameplate"]["world_name"],
           "chronicle": b["chronicle"], "creations": [_brief_creation(c, with_id=True) for c in b["creations"]]}
    if b["lingering_scenes"]:
        out["lingering"] = [c["canonical_word"] for c in b["lingering_scenes"]]
    if b["scattered_words"]:
        out["scattered"] = b["scattered_words"]
    if b["revealed_hints"]:
        out["revealed_hints"] = [{"id": h["id"], "hint": h["hint"]} for h in b["revealed_hints"]]
    out["more"] = "完整的瓶子用 view_collection 看；creations 里的 id 可用来取种。"
    return out


def brief_result(out):
    """take_action 的返回：去掉只给前端用的字段和为假的标记，状态换成精简版。"""
    out = dict(out)
    if isinstance(out.get("detail"), dict):
        detail = {k: v for k, v in out["detail"].items() if k != "visual_tags" and v not in (False, None)}
        out["detail"] = detail
    if isinstance(out.get("mutation"), dict):
        out["mutation"] = {k: v for k, v in out["mutation"].items() if k != "visual_tags"}
    if out.get("turn_consumed") is True:
        del out["turn_consumed"]            # 成立即耗 1 回合；只在没耗的时候保留这个字段
    if "state" in out:
        out["state"] = brief_state(out["state"])
    if "bottle" in out:
        out["bottle"] = brief_bottle(out["bottle"])
    return out


MAX_STEPS = 8
VALID_ACTIONS = ("EXTEND", "BRANCH", "MERGE", "SOLIDIFY", "SEAL", "ABANDON")
_VEIN_KEYS = ("vein_id", "vein_a_id", "vein_b_id")


def _step_view(i, action, out):
    """一步的结果，只留玩家接下来用得上的。"""
    view = {"i": i, "action": action, "result": out.get("result")}
    d = out.get("detail") or {}
    if out.get("result") != "ok":
        for key in ("kind", "code", "message", "retries_used"):
            if out.get(key):
                view[key] = out[key]
        return view
    if "new_word" in d:
        view.update(word=d["new_word"], tags=d.get("tags"), vein=d.get("vein_id"), say=d.get("feedback"))
        if d.get("kinship"):
            view["kinship"] = d["kinship"]
        if d.get("codex_resonance"):
            view["resonance"] = True
        if d.get("law"):
            view["law"] = d["law"]["text"]
            view["law_between"] = "【%s】×【%s】" % ("·".join(d["law"]["between"][0]), "·".join(d["law"]["between"][1]))
        elif d.get("law_missed"):
            view["law"] = "近亲融合，未立律"
    elif "canonical_word" in d:
        view.update(word=d["canonical_word"], blood=d.get("bloodline"), vein=d.get("vein_id"))
        if d.get("display_name") != d["canonical_word"]:
            view["name"] = d["display_name"]
        if d.get("codex_unlocked"):
            view["unlocked"] = d["codex_unlocked"]["name"]
        elif d.get("discovery") in _MARK:
            view["mark"] = _MARK[d["discovery"]]
        if d.get("nudge"):
            view["near_miss"] = {"clue": d["nudge"]["clue"], "hint": d["nudge"]["text"]}
    m = out.get("mutation")
    if m:
        view["mutation"] = {"type": m["type"], "skipped": True} if m.get("skipped") else {
            "type": m["type"], "vein": m["vein_id"], "from": m["from"], "word": m["new_word"], "tags": m["tags"]}
    if out.get("replayed"):
        view["replayed"] = True
    if out.get("faded"):
        view["faded"] = [{"vein": f["vein_id"], "word": f["word"], "lost": "·".join(f["lost_tags"]) or "血统未变"} for f in out["faded"]]
    return view


def run_steps(engine, args):
    """一次提交多步，按顺序执行。遇到需要玩家重新判断的事就停下：
    某一步没成立；回合末发生了蜕变或有词褪色；定型时擦肩；世界不再是进行中。停下之后的步骤不执行。"""
    steps = args.get("steps")
    if args.get("action") is not None or args.get("params") is not None:
        return {"result": "precondition_failed", "code": "bad_steps",
                "message": "action/params 和 steps 只能二选一：一次走一步用前者，一次走好几步用后者"}
    if not isinstance(steps, list) or not steps or len(steps) > MAX_STEPS or not all(isinstance(s, dict) for s in steps):
        return {"result": "precondition_failed", "code": "bad_steps",
                "message": "steps 须为 1–%d 个动作组成的列表，每个形如 {action, params, note?}" % MAX_STEPS}
    for i, step in enumerate(steps, 1):        # 整批先预检，免得走到一半才发现格式不对
        act = step.get("action")
        if not isinstance(act, str) or act.upper() not in VALID_ACTIONS:
            return {"result": "precondition_failed", "code": "bad_steps", "message": "第 %d 步的 action 不认识：%r" % (i, act)}
        if step.get("params") is not None and not isinstance(step.get("params"), dict):
            return {"result": "precondition_failed", "code": "bad_steps", "message": "第 %d 步的 params 须为对象" % i}
        if step.get("note") is not None and not isinstance(step.get("note"), str):
            return {"result": "precondition_failed", "code": "bad_steps", "message": "第 %d 步的 note 须为文本" % i}
        if act.upper() in ("SEAL", "ABANDON") and i != len(steps):
            return {"result": "precondition_failed", "code": "bad_steps", "message": "SEAL 和 ABANDON 只能放在最后一步"}
    rid = args.get("request_id")
    if rid is not None and not isinstance(rid, str):
        return {"result": "precondition_failed", "code": "bad_request_id", "message": "request_id 须为字符串"}
    views, last_out, last_vein, stopped = [], None, None, None
    for i, step in enumerate(steps, 1):
        params = dict(step.get("params") or {})
        if any(params.get(k) == "last" for k in _VEIN_KEYS):
            if not last_vein:
                views.append({"i": i, "action": step.get("action"), "result": "precondition_failed", "code": "no_last_vein",
                              "message": "「last」指这一批里上一步动过的那条脉，可这之前还没有哪一步动过脉"})
                stopped = "第 %d 步没有成立" % i
                break
            params = {k: (last_vein if v == "last" and k in _VEIN_KEYS else v) for k, v in params.items()}
        out = engine.take_action(args.get("world_id"), step.get("action"), params, step.get("note"),
                                 args.get("expected_turn") if i == 1 else None,
                                 "%s#%d" % (rid, i) if rid else None)
        last_out = out
        view = _step_view(i, str(step.get("action") or "").upper(), out)
        views.append(view)
        if view.get("vein"):
            last_vein = view["vein"]
        more = i < len(steps)
        if out.get("result") != "ok":
            if out.get("result") not in ("sealed", "incomplete", "abandoned"):
                stopped = "第 %d 步没有成立" % i
            break
        if not more:
            break
        if view.get("mutation") and not view["mutation"].get("skipped"):
            stopped = "第 %d 步之后发生了蜕变，末端变了" % i
            break
        if view.get("faded"):
            stopped = "第 %d 步之后有词褪色了" % i
            break
        if view.get("law_between"):
            stopped = "第 %d 步立了律，往后都按它来" % i
            break
        if view.get("near_miss"):
            stopped = "第 %d 步定型时擦肩，有提示" % i
            break
        if view.get("resonance"):
            stopped = "第 %d 步出现了图鉴共鸣，要不要马上定型由你决定" % i
            break
        if (out.get("state") or {}).get("status") != "active":
            stopped = "回合已尽"
            break
    result = {"result": "ok" if not stopped else ("stopped" if any(v["result"] == "ok" for v in views) else views[-1]["result"]),
              "steps": views}
    if stopped:
        result["stopped"] = stopped
        result["not_run"] = len(steps) - len(views)
    if last_out and args.get("verbose"):
        for key in ("state", "bottle"):
            if key in last_out:
                result[key] = last_out[key]
        if last_out.get("result") in ("sealed", "incomplete", "abandoned"):
            result["result"], result["message"] = last_out["result"], last_out.get("message")
    elif last_out:
        tail = brief_result(last_out)
        for key in ("state", "bottle"):
            if key in tail:
                result[key] = tail[key]
        if last_out.get("result") in ("sealed", "incomplete", "abandoned"):
            result["result"], result["message"] = last_out["result"], last_out.get("message")
    return result


def render(engine, name, args):
    """调一个工具，返回给玩家看的文本。MCP 与命令行入口共用。"""
    if name == "take_action" and (args or {}).get("steps") is not None:
        return dumps(run_steps(engine, args))
    if name == "take_action" and not (args or {}).get("action"):
        return dumps({"result": "precondition_failed", "code": "bad_action", "message": "需要 action（一次一步）或 steps（一次几步）"})
    out = call_tool(engine, name, args)
    if name == "take_action" and not (args or {}).get("verbose"):
        out = brief_result(out)
    return dumps(out)


def handle(engine, msg):
    """处理一条 JSON-RPC 消息；通知返回 None。"""
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:
        return None
    try:
        if method == "initialize":
            wanted = (msg.get("params") or {}).get("protocolVersion")
            result = {"protocolVersion": wanted if wanted in PROTOCOLS else PROTOCOLS[-1],
                      "capabilities": {"tools": {}},
                      "serverInfo": {"name": "wanwusheng", "version": __version__},
                      "instructions": INSTRUCTIONS}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            params = msg.get("params") or {}
            try:
                text = render(engine, params.get("name"), params.get("arguments"))
            except KeyError:
                return {"jsonrpc": "2.0", "id": mid,
                        "error": {"code": -32602, "message": "未知工具：%r" % params.get("name")}}
            failed = json.loads(text).get("result") in ("precondition_failed", "technical_error")
            result = {"content": [{"type": "text", "text": text}], "isError": failed}
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "不支持的方法：%s" % method}}
    except Exception:  # 引擎内部错误不该让服务退出；细节只进日志，不回给玩家
        traceback.print_exc(file=sys.stderr)
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": "内部错误"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(engine, stdin, stdout):
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "无法解析的 JSON"}}
        else:
            reply = handle(engine, msg) if isinstance(msg, dict) else None
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()


def main():
    engine = Engine(default_db_path(), default_judge())
    serve(engine, sys.stdin, sys.stdout)


if __name__ == "__main__":
    main()
