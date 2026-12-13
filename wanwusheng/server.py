"""MCP 服务（stdio，按行分隔的 JSON-RPC）。不依赖第三方库。

运行：python3 -m wanwusheng.server
环境变量：WWS_PLAYER（分库用的玩家名）、WWS_DB（直接指定库文件）、WWS_JUDGE、WWS_JUDGE_MODEL
"""

import json
import os
import sys
import traceback

from . import __version__
from .db import default_db_path
from .engine import Engine, load_chapters
from .judge import default_judge, judge_mode
from .tags import TAGS, TAG_BOUNDARIES

PROTOCOLS = ("2024-11-05", "2025-03-26", "2025-06-18")

INSTRUCTIONS = (
    "《万物生》：从一个种子词出发，在最多 15 回合里长出一座小世界，封进瓶子。\n"
    "流程：start_world 开局 → 反复 take_action → SEAL 封瓶。"
    "开局的返回里已经带着本章的法则、还没点化的图鉴线索和已经揭开的确切脉象，不必再另外查一遍图鉴。\n"
    "为了省 token：章节法则、图鉴线索和节点 id 只在 start_world 时给一次；take_action 每步只回这一步的结果和精简状态"
    "（各条活跃词脉的路径、全长 len、新生数 new、血统 blood，以及已定型的造物），够你接着走。"
    "想再看完整状态用 get_world_state，或给 take_action 加 verbose: true。"
    "更省的玩法是一次提交好几步：给 take_action 传 steps（最多 8 步），它会按顺序执行，"
    "遇到某一步没成立、回合末发生了蜕变或有词褪色、或定型时擦肩，就停下把结果给你，后面的步骤不执行（这不是出错）。"
    "新词脉的编号是本局用过的最大编号加一（已经定型、融合掉的脉也算）；步骤里的 vein_id 写 \"last\" 表示这一批里上一步动过的那条脉。"
    "时间花园里，精简状态的 shift 是下一次蜕变：第几回合末、哪一型、带什么标签、此刻会落在哪条脉上。"
    "遗忘之海里，被搁置的脉会多出 idle（已经搁置的回合数，如 2/3，满了就忘一个词）和 fades（到时会褪色的那个词）；"
    "路径里写作〔词〕的已经褪色，不再算进血统和全长。回合末有词褪色时，多步提交也会停下。"
    "有的章节要靠本局第一次异血融合来立律：精简状态的 law 是本局的法则（还没立就是「未立」），立律的那一步多步提交也会停下。\n"
    "动作（每个耗 1 回合，SEAL 与 ABANDON 不耗）：EXTEND 接词｜BRANCH 分枝（活跃词脉 < 3；源是永驻种子或活跃词脉上的节点）｜"
    "MERGE 融合两条不同活跃词脉的末端（两条的新生数都 ≥ 1，末端不能是同一个词）｜"
    "SOLIDIFY 定型（全长 ≥ 3 且新生数 ≥ 2；定型认的是末端那个词；定型后不可再延伸或分枝）｜"
    "SEAL 封瓶（主动封瓶需已定型 ≥ 1；回合用完后也能封，够格的活跃脉留作余景，什么都没留下就记为未完成）｜ABANDON 放弃。\n"
    "探查 PROBE（不耗回合，每局 2 次，精简状态里的 probes_left 是剩几次）：问一句某条脉此刻定型的话像不像图鉴的哪一页、长法差在哪一类，"
    "可以接着培育，也可以就此定型；末端没变就去定型，直接沿用探查的结果。精简状态里的 kin 是每两条活跃脉此刻融合会是异血还是近亲（完整状态里还写着两边分开之后各自新长了什么）。开局写了命题的，最后两回合精简状态会再给出 thesis，封瓶结语可以回答它。封瓶的回执里有 for_your_human：你的人类没在看观察前端的话，可以把瓶子的链接和点化的图鉴插画发给 ta。\n"
    "两个数：全长＝从种子到这条脉末端最长的一条路上的节点数（褪色的词不算），分枝会继承源节点以上的整段路径；新生数＝这条脉自己长出来的节点数"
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
    "受阻或驳回不耗回合，同一回合可重试 2 次，第 3 次空转；参数不对之类的前置条件失败、裁判的技术故障都不占重试。没有分数，觉得世界完整了就封瓶。"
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
            "thesis": {"type": "string"},
            "seed_tags": {"type": "array", "items": {"type": "string"},
                          "description": "只在自评模式下、自由创世自拟种子时用：1–2 个脉性标签"}}, "required": ["chapter_id"]},
    },
    {
        "name": "get_world_state",
        "description": "读取一局的当前完整状态（断点续玩用）。已封瓶的世界返回世界瓶全文。",
        "inputSchema": {"type": "object", "properties": {"world_id": _WORLD}, "required": ["world_id"]},
    },
    {
        "name": "take_action",
        "description": "提交一个动作，返回判定结果与精简状态（verbose: true 时返回完整状态）。params 按动作填写：\n"
                       "EXTEND {vein_id, new_word}\n"
                       "BRANCH {source_type: \"seed\", new_word} 从永驻种子分枝；"
                       "或 {source_word, vein_id?, new_word} 从活跃词脉路径上的某个词分枝（也可用 source_id 指定节点 id）\n"
                       "MERGE {vein_a_id, vein_b_id, new_word}\n"
                       "SOLIDIFY {vein_id, display_name?}（display_name 只是展示用别名）\n"
                       "PROBE {vein_id} 定型前探查，不耗回合，每局 2 次\n"
                       "SEAL {closing_note?}\n"
                       "ABANDON {}\n"
                       "也可以不传 action，改传 steps：[{action, params, note?}, …]，一次走好几步（见总说明）。\n"
                       "vein_id 写作 \"#1\" 或 1。new_word 为 1–6 个字的词（是词，不是句子）。note 选填。"
                       "expected_turn 选填：填当前回合数，可防止重复提交。request_id 选填：超时重发时带同一个编号，结果会原样回放。",
        "inputSchema": {"type": "object", "properties": {
            "world_id": _WORLD,
            "action": {"type": "string", "enum": ["EXTEND", "BRANCH", "MERGE", "SOLIDIFY", "PROBE", "SEAL", "ABANDON"]},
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


_QUEUES = {}


def seat_queue(engine):
    """裁判窗口用的任务队列：和玩家窗口靠同一个存档名找到同一个队列文件。"""
    from . import seat
    path = seat.queue_path(engine.db_path)
    if path not in _QUEUES:
        _QUEUES[path] = seat.Queue(path)
    return _QUEUES[path]


# ------------------------------------------------------------------ 三种玩法：说明和工具按 WWS_JUDGE 切换
SELF_NOTE = (
    "\n【本局是自评模式：没有独立裁判，语义由你自己判断】\n"
    "代码照样执行所有硬规则（回合、槽位、词长、章节法则、图鉴的长法），但词能不能接上、打什么标签、像不像图鉴，由你来定。"
    "请像一个公正的裁判那样对待自己：新词要真的能从前词演化而来（因果、转化、衍生或意象交融），同义反复和硬跳都不算。\n"
    "1. EXTEND / BRANCH / MERGE 的 params 里除了 new_word，还要写 tags：从下面 16 个脉性里选。默认只选 1 个，落在这个词的核心本体上；"
    "只有字面明示两种并重的本质（如热泉＝热·水）或融合出的新词才选 2 个。可以再写 feedback：一句克制的、古典博物志口吻的观察。\n"
    + "\n".join("   %s：%s" % (t, TAG_BOUNDARIES[t]) for t in TAGS) + "\n"
    "2. SOLIDIFY：如果你觉得这个造物正是图鉴里的某一页，在 params.codex_guess 写那一页的编号（如 SO-03）；"
    "长法对不对由代码核对，对上了就点化，没对上会告诉你差在哪一类。不像任何一页就不填。PROBE 探查也用同样的 codex_guess。\n"
    "3. 未知万象：本局第一次异血融合会立律，那一步要在 params.law 写一句 25 字以内、只改动一个维度的本界法则。\n"
    "4. SEAL：在 params 里写 world_name（4–7 个字）和 chronicle（80–140 字的《创世志》，只写瓶中确有之物）。\n"
    "时间花园的蜕变词由代码从备用词里取。"
)
SEAT_NOTE = (
    "\n【本局是窗口裁判模式：裁判在另一个 AI 窗口】\n"
    "这个服务有两种用法。玩游戏的窗口照常用 start_world / take_action 等工具，不要碰 judge_next / judge_answer。"
    "当裁判的窗口只用 judge_next 和 judge_answer：反复调用 judge_next 领题，按题里的 instructions 判断 input，"
    "用 judge_answer 交回符合 answer_format 的 JSON；没有题时接着调用 judge_next 等。\n"
    "玩家这边：某一步等裁判太久会返回 technical_error（不扣回合、不计重试），过一会儿把这一步原样再发一次，"
    "最好带上同一个 request_id。"
)
JUDGE_TOOLS = [
    {
        "name": "judge_next",
        "description": "【只给当裁判的窗口用】领下一道要判的题。没有题时最多等 wait_seconds 秒（默认 45）再返回 idle。"
                       "返回 job_id、instructions（裁判守则）、input（题目）、answer_format（回答格式）。",
        "inputSchema": {"type": "object", "properties": {"wait_seconds": {"type": "integer"}}},
    },
    {
        "name": "judge_answer",
        "description": "【只给当裁判的窗口用】交卷：job_id 和 answer（一个符合 answer_format 的 JSON 对象）。格式不对会说明哪里不对，改好再交。",
        "inputSchema": {"type": "object", "properties": {"job_id": {"type": "integer"}, "answer": {"type": "object"}},
                        "required": ["job_id", "answer"]},
    },
]


def instructions():
    mode = judge_mode()
    return INSTRUCTIONS + (SELF_NOTE if mode == "self" else SEAT_NOTE if mode == "seat" else "")


def tools():
    return TOOLS + (JUDGE_TOOLS if judge_mode() == "seat" else [])


def call_tool(engine, name, args):
    args = args or {}
    if name == "start_world":
        return engine.start_world(args.get("chapter_id"), args.get("seed_word"),
                                  args.get("relic_creation_id"), args.get("thesis"), args.get("seed_tags"))
    if name in ("judge_next", "judge_answer"):
        if judge_mode() != "seat":
            raise KeyError(name)
        q = seat_queue(engine)
        if name == "judge_next":
            wait = args.get("wait_seconds", 45)
            wait = min(55, max(0, wait)) if isinstance(wait, (int, float)) and not isinstance(wait, bool) else 45
            return q.next(wait)
        return q.answer(args.get("job_id"), args.get("answer"))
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
    if s.get("merge_preview"):     # 此刻融合会是异血还是近亲，如 {"#1×#2": "异血"}
        out["kin"] = {"×".join(k["veins"]): k["kinship"] for k in s["merge_preview"]}
    if s.get("thesis") and s["status"] == "active" and s["turn"]["remaining"] <= 2:
        out["thesis"] = s["thesis"]          # 快到最后了：开局的命题再给一次，封瓶结语可以回答它
    probes = s.get("probes")
    if probes and s["status"] == "active":
        out["probes_left"] = probes["max"] - probes["used"]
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
    share = for_your_human(b)
    if share:
        out["for_your_human"] = share
    return out


def for_your_human(b):
    """封瓶时给玩家 AI 的一点提示：人类没在看观察前端的话，可以把这一局点化的图鉴插画和瓶子的链接发给 ta。
    插画是现成的图片文件；瓶子本身是前端画的动态画面，没有现成图片，只给链接。"""
    from . import viewer
    manifest = viewer.load_manifest()
    images = []
    for c in b.get("creations", []):
        codex = c.get("codex")
        item = manifest.get(codex["id"]) if codex else None
        path = os.path.join(viewer.ASSET_DIR, item["file"]) if item else None
        if path and os.path.exists(path):
            images.append({"codex": codex["name"], "file": path})
    port = os.environ.get("WWS_VIEWER_PORT") or viewer.DEFAULT_PORT
    return {
        "tip": "如果你的人类没有在看观察前端，可以把这一局的瓶子和点化的图鉴发给 ta 看"
               "（用你所在环境里能发文件、发图的工具；没有就把链接告诉 ta）。",
        "bottle_page": "http://127.0.0.1:%s/#/collection/%s" % (port, b["world_id"]),
        "bottle_page_note": "瓶子是观察前端里画出来的动态画面，要先开着观察前端（python3 run_viewer.py）；能截图的话可以截一张发过去。",
        "codex_images": images,
    }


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
VALID_ACTIONS = ("EXTEND", "BRANCH", "MERGE", "SOLIDIFY", "PROBE", "SEAL", "ABANDON")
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
    elif action == "PROBE":
        view.update(word=d.get("tip_word"), vein=d.get("vein_id"), probes_left=d.get("probes_left"), say=out.get("message"))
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
    if d.get("solidify_reminder"):
        view["note"] = "定型之后这条脉不再生长，也不能再从它身上分枝；想带走什么，要趁定型之前。"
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
        if view["action"] == "PROBE":
            stopped = "第 %d 步探查了，看完结果再决定" % i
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
                      "instructions": instructions()}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": tools()}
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
