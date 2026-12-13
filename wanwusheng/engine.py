"""硬骨架：回合、槽位、DAG、血统、章节规则、图鉴脉象、封瓶。所有会形成策略压力的规则都在这里由代码校验。"""

import glob
import json
import os
import random
import re
import sys
import traceback
from collections import Counter

from . import db as dbm
from .judge import JUDGE_VERSION, JudgeError, clean_tags, normalize_law
from .tags import TAGS, VISUAL, display_bloodline, signature, sort_tags, visual_from_tags, visual_set

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")

# 基准初值，盲测后按实测调整。
CONFIG = {
    "max_turns": 15,
    "slots": 3,
    "free_retries": 2,            # 每回合免费重试次数，第 3 次失败空转
    "solidify_total_len": 3,
    "solidify_new_len": 2,
    "energy_min_len": 3,          # 永夜：生光/生热所在脉的全长下限
    "hints_per_entry": 2,         # 每个图鉴条目累计最多揭几条脉象提示
    "probes_per_world": 2,        # 每局定型前探查（PROBE）的次数
}

TIER_RANK = {"传世": 0, "深藏": 1, "常藏": 2}
STRUCTURE_DEPTH = {"single": 0, "merge": 1, "double_merge": 2}
WORD_RE = re.compile(r"[㐀-䶿一-鿿A-Za-z0-9·]{1,6}")
NAME_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fffA-Za-z0-9·]{1,16}")
ACTION_NAMES = {"EXTEND": "接词", "BRANCH": "分枝", "MERGE": "融合"}

FREE_CHAPTER = {
    "chapter_id": "free",
    "chapter_name": "自由创世",
    "rule_id": None,
    "seeds": [
        {"word": "水", "tags": ["水"]}, {"word": "石", "tags": ["土"]}, {"word": "风", "tags": ["风"]},
        {"word": "火", "tags": ["热", "光"]}, {"word": "种子", "tags": ["生"]}, {"word": "骨", "tags": ["死"]},
        {"word": "钟", "tags": ["器", "时"]}, {"word": "梦", "tags": ["梦"]}, {"word": "歌", "tags": ["声"]},
        {"word": "盐", "tags": ["土"]},
    ],
    "codex": [],
}

RULES = {
    "no_life_without_source": {
        "title": "无源不生",
        "text": "本世界没有太阳，光与热须亲手培育。① 带【生】的词，所在脉本局长出的血统里必须已有【光】或【热】"
                "（融合按两父脉之并）；② 带【光】或【热】的词，只能接在全长已经 ≥ {energy_min_len} 的脉上（按接上这个词之前的全长算；融合按较长父脉）；"
                "③ 语义上依赖太阳与日照的词会被裁判拦下。遗痕标签不能用来满足本规则。",
        "semantic_ban": "本界不存在太阳。凡是让太阳、阳光、日光或白昼在此界真实存在，或依赖日照才能成立的词"
                        "（如日照、晒场、光合作用），判 chapter_violation。"
                        "只是怀念、记忆、传说或梦见白昼的词不算违禁（如「念昼树」「怀昼古树」：此界仍然没有白昼，它只是记得）；"
                        "月光、荧光、磷光、地热、化能合成等替代机制也允许。",
    },
}


RULES["periodic_mutation"] = {"title": "周期蜕变", "semantic_ban": None}
RULES["law_collapse"] = {
    "title": "法则坍缩", "semantic_ban": None,
    "text": "此界尚无定法。本局第一次异血融合（两条脉分开之后各自长出了对方没有的标签）会撞出一条只属于本界的法则："
            "由裁判根据相撞的两条脉和交汇出的新词写成一句话。一局只立这一条，立了就不能改；近亲融合撞不出法则。"
            "异血看的是两条脉分开之后各自新长的那一段（共有的种子和祖段不算）：一边新长出了【光】、另一边新长出了【水】，就是异血；"
            "要是一边新长的标签另一边全都有，就是近亲。"
            "立律之后，裁判在这一个维度上按新法则判定与描述，法则没说到的照旧从严。"
            "本章的图鉴只在立了律的世界里才点化得了。其中几页还要求造物成于立律之后：看的是造物末端那个词，"
            "要在立律那一回合之后才写下；立律的那次融合本身直接定型不算。"
            "所以先想好要一条什么样的法则，再选哪两条脉去撞；撞的那一步可以在 note 里写下你想要的方向，裁判会参考，"
            "但法则终究要从这两条脉里长出来。还没做过异血融合，就还没有立律。",
}
RULES["fade_on_stall"] = {
    "title": "久置则忘", "semantic_ban": None,
    "text": "这片海会忘事。每条活跃词脉各自记着自己被搁置了几回合：一个回合里它没有被接词、也没有被用作分枝源，"
            "回合末搁置数加一；被照看到就归零，刚分枝或融合出来的新脉从零起。定型别的脉、空转的回合，同样算搁置；"
            "从永驻种子分枝不算照看任何一条脉；从几条脉共用的词上分枝，要用 vein_id 指明从哪条脉分出来，只照看那一条。"
            "搁置满 {limit} 回合，它来路上最早写下、还没褪色的那个词就会褪色，然后重新计数。种子和末端不会褪色，只剩它们时无可再忘。"
            "褪色的词还留在路径上（写作〔词〕），但不再算进这条脉的血统和全长，也不能再作分枝源；新生数不变。所以忘得多了，全长可能掉回定型门槛以下。"
            "遗忘是各脉各自的事：同一个词，这条脉忘了，另一条共用它的脉还记得。分枝和融合出来的新脉，会继承来路上已有的遗忘。"
            "遗忘不全是坏事：有的东西要忘掉一点才成形，有的要一样都不丢。",
}
# 裁判失联时用的备用蜕变词：游戏不能因为它卡住。取第一个不在路径上的。
MUTATION_FALLBACK = {
    "衰老": ["残迹", "枯痕", "朽影", "旧蜕"], "结晶": ["凝晶", "时晶", "结核", "定影"],
    "逆转": ["回流", "逆影", "返照", "倒序"], "再生": ["新芽", "复苏", "重萌", "又春"],
}


class Precondition(Exception):
    """代码前置条件失败：0 回合、不计重试、不调裁判。"""

    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def load_chapters():
    chapters = {"free": FREE_CHAPTER}
    for path in sorted(glob.glob(os.path.join(DATA_DIR, "*.json"))):
        with open(path, encoding="utf-8") as f:
            ch = json.load(f)
        chapters[ch["chapter_id"]] = ch
    return chapters


def vein_rules_ok(rules, info):
    """图鉴脉象：纯代码校验。info 见 Engine._vein_info。"""
    structure = rules.get("structure", "single")
    if structure == "single":
        if info["merge_depth"] != 0:
            return False
    elif structure == "branch":
        if not info.get("branched"):
            return False
    elif structure != "any" and info["merge_depth"] < STRUCTURE_DEPTH[structure]:
        return False
    if rules.get("distinct_parent_signatures") and not info["distinct_ok"]:
        return False
    if info["total_len"] < rules.get("min_total_len", 0):
        return False
    if rules.get("requires_law_active") and not info.get("law_active"):
        return False
    if rules.get("require_post_law_step") and not info.get("post_law"):
        return False
    if rules.get("requires_relic") and not info.get("has_relic"):
        return False
    faded = info.get("faded_count", 0)
    if faded < (rules.get("min_faded_nodes") or 0):
        return False
    if rules.get("max_faded_nodes") is not None and faded > rules["max_faded_nodes"]:
        return False
    relic = set(info["relic_tags"])
    blood = set(info["active_tags"]) | relic
    if not set(rules.get("required_tags", [])) <= blood:
        return False
    if set(rules.get("forbidden_tags", [])) & blood:
        return False
    if not set(rules.get("required_relic_tags", [])) <= relic:
        return False
    marks = info.get("mutations") or []
    if len(marks) < rules.get("min_mutations", 0):
        return False
    if not set(rules.get("required_mutations", [])) <= set(marks):
        return False
    if set(rules.get("forbidden_mutations", [])) & set(marks):
        return False
    any_has, pair_has = rules.get("parent_any_has") or [], rules.get("parent_pair_has") or []
    if any_has or pair_has:
        last = info["last_merge"]
        if not last:
            return False
        a, b = set(last["sig_a"]), set(last["sig_b"])
        if any_has and not (set(any_has) <= a or set(any_has) <= b):
            return False
        if pair_has:
            x, y = set(pair_has[0]), set(pair_has[1])
            if not ((x <= a and y <= b) or (x <= b and y <= a)):
                return False
    return True


_COUNT = "零一两三四五六七八九"


def vein_rule_gaps(rules, info):
    """脉象差在哪几类。返回 [(类别, 给玩家的一句方向性提示)]，按要紧程度排序；空列表等价于 vein_rules_ok。
    提示只说差在哪一类（结构、深浅、缺几样、多了东西），不说具体要什么：那是封瓶后才揭开的确切脉象。"""
    gaps = []
    structure, depth = rules.get("structure", "single"), info["merge_depth"]
    kind = "异血" if rules.get("distinct_parent_signatures") else ""
    if structure == "single":
        if depth != 0:
            gaps.append(("structure", "那一页上的东西是一条脉独自长成的，而它是交汇的产物。"))
    elif structure == "branch":
        if not info.get("branched"):
            gaps.append(("structure", "它一直长在自己的主脉上；那一页上的东西，是从一条词脉的某个词上分出去之后才长成的。"))
    elif structure != "any" and depth < STRUCTURE_DEPTH[structure]:
        if structure == "merge":
            gaps.append(("structure", "它是独自长成的；那一页上的东西，要两条脉%s交汇才有。" % kind))
        elif depth == 0:
            gaps.append(("structure", "它是独自长成的；那一页上的东西，要两条脉%s交汇才有，而且不止一次。" % kind))
        else:
            gaps.append(("structure", "交汇一次还不够，那一页上的东西经过了不止一次%s交汇。" % kind))
    if rules.get("distinct_parent_signatures") and not info["distinct_ok"]:
        gaps.append(("distinct", "交汇的两条脉太相像了：分开之后，有一方没有长出对方没有的东西（那一页要的每一次交汇都得是异血）。"))
    if rules.get("requires_law_active") and not info.get("law_active"):
        if rules.get("require_post_law_step"):
            gaps.append(("law", "此界还没有立下自己的法则；那一页上的东西，要先立律，再在新法则底下写下它的末端。"))
        else:
            gaps.append(("law", "此界还没有立下自己的法则；那一页上的东西，只在立了律的世界里才有。"))
    elif rules.get("require_post_law_step") and not info.get("post_law"):
        gaps.append(("post_law", "它的末端写在立律之前，或者就是立律的那一下；那一页上的东西，要在新法则底下再写一个词才长得出来。"))
    relic = set(info["relic_tags"])
    blood = set(info["active_tags"]) | relic
    if not set(rules.get("required_relic_tags", [])) <= relic or (rules.get("requires_relic") and not info.get("has_relic")):
        gaps.append(("relic", "那一页要的东西里，有一样这个世界自己长不出来，得从别的瓶子里带进来。"))
    if info["total_len"] < rules.get("min_total_len", 0):
        gaps.append(("length", "它的来路还不够长。"))
    faded = info.get("faded_count", 0)
    if faded < (rules.get("min_faded_nodes") or 0):
        gaps.append(("faded_min", "它什么都还记得；那一页上的东西，是忘掉了一些来路之后才成形的。"))
    if rules.get("max_faded_nodes") is not None and faded > rules["max_faded_nodes"]:
        gaps.append(("faded_max", "它的来路上已经有东西被忘掉了；那一页要的，是一样都没丢的。"))
    missing = set(rules.get("required_tags", [])) - blood
    if missing:
        gaps.append(("required", "它的血统里还缺%s样东西。" % _COUNT[min(len(missing), 9)]))
    if set(rules.get("forbidden_tags", [])) & blood:
        gaps.append(("forbidden", "它的血统里混进了那一页容不下的东西。"))
    marks = info.get("mutations") or []
    if len(marks) < rules.get("min_mutations", 0):
        gaps.append(("mutations", "时间在它的来路上留下的痕迹还不够。"))
    if not set(rules.get("required_mutations", [])) <= set(marks):
        gaps.append(("mutation_kind", "它的来路上，还没有经历过那一页所要的那种蜕变。"))
    if set(rules.get("forbidden_mutations", [])) & set(marks):
        gaps.append(("mutation_ban", "它的来路上，经历了一种那一页容不下的蜕变。"))
    any_has, pair_has = rules.get("parent_any_has") or [], rules.get("parent_pair_has") or []
    if any_has or pair_has:
        last, bad = info["last_merge"], False
        if not last:
            bad = not any(kind == "structure" for kind, _ in gaps)
        else:
            a, b = set(last["sig_a"]), set(last["sig_b"])
            if any_has and not (set(any_has) <= a or set(any_has) <= b):
                bad = True
            if pair_has:
                x, y = set(pair_has[0]), set(pair_has[1])
                bad = bad or not ((x <= a and y <= b) or (x <= b and y <= a))
        if bad:
            gaps.append(("parents", "交汇的两条脉，各自带来的东西还不对。"))
    return gaps


_GAP_WORDS = {
    "structure": ("单脉", "融合", "分枝", "交汇", "脉型", "长法"), "distinct": ("异血",), "parents": ("父脉",),
    "length": ("全长",), "law": ("立律", "法则"), "post_law": ("立律那一回合之后", "立律之后"),
    "relic": ("遗痕", "取种"), "faded_min": ("褪色",), "faded_max": ("褪色",),
    "mutations": ("蜕变",), "mutation_kind": ("蜕变",), "mutation_ban": ("蜕变",),
}


def hint_pref(entry, info):
    """擦肩之后，封瓶时先揭哪一条确切提示：挑讲到这次缺口最多的那一条（同分取靠前的）。
    血统缺口按提示里点到的标签认：缺的标签、或混进来的禁忌标签出现在哪条提示里，就是哪条在讲它。"""
    rules, hints = entry["vein_rules"], entry.get("hints") or []
    gaps = {kind for kind, _ in vein_rule_gaps(rules, info)}
    blood = set(info["active_tags"]) | set(info["relic_tags"])
    missing = set(rules.get("required_tags", [])) - blood
    banned = set(rules.get("forbidden_tags", [])) & blood

    def score(text):
        s = sum(1 for kind in gaps if any(word in text for word in _GAP_WORDS.get(kind, ())))
        if "required" in gaps and any("【%s】" % t in text for t in missing):
            s += 2
        if "forbidden" in gaps and any("【%s】" % t in text for t in banned):
            s += 2
        return s
    scores = [score(h) for h in hints]
    return max(range(len(hints)), key=lambda i: (scores[i], -i)) if hints else 0


class Engine:
    def __init__(self, db_path, judge, config=None, rng=None):
        self.db_path = db_path
        self.conn = dbm.connect(db_path)
        self.judge = judge
        # 自评模式：没有裁判，语义部分由玩家在参数里自己填。看类型上的标记，免得惰性后端提前去建客户端。
        self.self_play = bool(getattr(type(judge), "self_play", False))
        self.cfg = dict(CONFIG, **(config or {}))
        self.chapters = load_chapters()
        self.rng = rng or random.Random()

    def close(self):
        self.conn.close()

    def __del__(self):
        try:
            self.conn.close()
        except Exception:
            pass

    # ------------------------------------------------------------ helpers
    def _q(self, sql, *args):
        return self.conn.execute(sql, args).fetchall()

    def _one(self, sql, *args):
        return self.conn.execute(sql, args).fetchone()

    def _world(self, world_id):
        bad = isinstance(world_id, bool) or (isinstance(world_id, float) and not world_id.is_integer())
        try:
            wid = int(world_id)
        except (TypeError, ValueError):
            bad = True
        if bad:
            raise Precondition("bad_world_id", "world_id 不合法：%r" % (world_id,))
        w = self._one("SELECT * FROM worlds WHERE id=?", wid)
        if not w:
            raise Precondition("bad_world_id", "没有这个世界：%s" % world_id)
        return w

    def _self_tags(self, raw, what="tags"):
        try:
            return clean_tags(raw)
        except JudgeError:
            raise Precondition("bad_tags", "自评模式下 %s 须是 1–2 个脉性标签，只能从这 16 个里选：%s" % (what, "、".join(TAGS)))

    def _self_verdict(self, w, params):
        """自评模式的「判定」：玩家说成立就成立，标签由玩家给，景观按标签确定。词表和数量照样核对。"""
        tags = self._self_tags(params.get("tags"))
        feedback = self._short(params.get("feedback"), 120, "feedback") or ""
        return {"verdict": "pass", "reason": "", "tags": tags, "feedback": feedback,
                "visual_tags": visual_from_tags(w["chapter_id"], tags)}

    def _lock(self, w):
        """要写这一局之前：抢写锁，再核对这一局在我们读状态、等裁判的这段时间里有没有被别处动过。
        动过就放弃这一步（另一个窗口、或者一次重发已经先走了）。网络调用都在这之前做完，锁只持很短。"""
        if self.conn.in_transaction:
            self.conn.commit()               # 之前只写了判例缓存这类与这一局无关的东西
        self.conn.execute("BEGIN IMMEDIATE")
        now = self._one("SELECT turn_used, turn_retries, status FROM worlds WHERE id=?", w["id"])
        if tuple(now) != (w["turn_used"], w["turn_retries"], w["status"]):
            raise Precondition("state_changed", "这一局刚在别处被动过（另一个窗口，或是一次重发的请求），这一步没有生效。"
                                                "请先读取最新状态再走。")

    def _nodes(self, world_id):
        return {r["id"]: r for r in self._q("SELECT * FROM nodes WHERE world_id=?", world_id)}

    @staticmethod
    def _ancestors(nodes, tip_id):
        seen, stack = set(), [tip_id]
        while stack:
            nid = stack.pop()
            if nid is None or nid in seen:
                continue
            seen.add(nid)
            stack += [nodes[nid]["parent_a_id"], nodes[nid]["parent_b_id"]]
        return seen

    def _path_text(self, nodes, nid, faded=(), shown=None):
        """faded：这条脉已经褪色的节点，写作〔词〕。
        融合处两边共用的祖段只写一遍：第二条来路走到前面已经写过的词就停，只留那个词作接头，
        比如（海 → 甲 → 乙 → 丁 ⊕ 乙 → 丙）→ 戊。反复分枝又融合时，路径不会成倍变长。"""
        shown = set() if shown is None else shown
        n = nodes[nid]
        word = "〔%s〕" % n["word"] if nid in faded else n["word"]
        if nid in shown:
            return word
        shown.add(nid)
        if n["parent_b_id"] is not None:
            a = self._path_text(nodes, n["parent_a_id"], faded, shown)
            b = self._path_text(nodes, n["parent_b_id"], faded, shown)
            return "（%s ⊕ %s）→ %s" % (a, b, word)
        if n["parent_a_id"] is not None:
            return "%s → %s" % (self._path_text(nodes, n["parent_a_id"], faded, shown), word)
        return word

    @staticmethod
    def _live_len(nodes, tip_id, faded):
        """全长：从种子到末端的最长路径上，没有褪色的节点数。没有褪色时就是节点自带的 depth。"""
        if not faded:
            return nodes[tip_id]["depth"]
        memo = {}

        def walk(nid):
            if nid is None:
                return 0
            if nid not in memo:
                n = nodes[nid]
                memo[nid] = (nid not in faded) + max(walk(n["parent_a_id"]), walk(n["parent_b_id"]))
            return memo[nid]
        return walk(tip_id)

    @staticmethod
    def _faded_of(vein):
        return set(json.loads(vein["faded_node_ids_json"] or "[]"))

    def _branched(self, world, nodes, anc):
        """这条来路上有没有一个词，是从别的词脉的某个词（不是永驻种子）上分枝出来的。
        每回合只有一个动作，所以「这一回合新开了一条脉」而节点又不是融合、不是蜕变，就是分枝。"""
        turns = {r[0] for r in self._q("SELECT created_turn FROM veins WHERE world_id=? AND label>1", world["id"])}
        seed = world["seed_node_id"]
        return any(nodes[i]["parent_b_id"] is None and nodes[i]["parent_a_id"] not in (None, seed)
                   and nodes[i]["created_turn"] in turns and not self._mutation_of(nodes[i]) for i in anc)

    def _tags_of(self, nodes, ids):
        tags = []
        for nid in ids:
            tags += json.loads(nodes[nid]["tags_json"])
        return sort_tags(tags)

    def _vein_info(self, world, nodes, vein):
        tip = nodes[vein["tip_node_id"]]
        anc = self._ancestors(nodes, tip["id"])
        merges = sorted((nodes[i] for i in anc if nodes[i]["parent_b_id"] is not None),
                        key=lambda m: (m["depth"], m["id"]))
        faded = self._faded_of(vein) & anc
        metas = [self._merge_kin(nodes, m["parent_a_id"], m["parent_b_id"], faded) for m in merges]
        last = metas[-1] if metas else None
        active = self._tags_of(nodes, anc - faded)
        relic = json.loads(world["relic_tags_json"])
        total_len, new_len = self._live_len(nodes, tip["id"], faded), vein["new_len"]
        law = self._law(world)
        return {
            "label": vein["label"], "vein_row_id": vein["id"], "tip_id": tip["id"], "tip_word": tip["word"],
            "ancestor_ids": anc, "total_len": total_len, "new_len": new_len,
            "faded_ids": faded, "faded_count": len(faded), "branched": self._branched(world, nodes, anc),
            "active_tags": active, "relic_tags": relic, "sig": signature(active + relic),
            "merge_depth": tip["merge_depth"], "distinct_ok": all(m["distinct"] for m in metas),
            "last_merge": last,
            "mutations": [self._mutation_of(nodes[i]) for i in sorted(anc) if self._mutation_of(nodes[i])],
            "can_solidify": (total_len >= self.cfg["solidify_total_len"] and new_len >= self.cfg["solidify_new_len"]),
            "law_active": bool(law), "post_law": bool(law) and tip["created_turn"] > law["turn"],
            "has_relic": bool(world["seed_relic_creation_id"]),
        }

    @staticmethod
    def _law(world):
        """本局已立的法则：{text, turn, between}；没有立律（或不是立律的章节）返回 None。"""
        if "world_law" not in world.keys() or not world["world_law"]:      # 只读打开的旧库可能还没有这几列
            return None
        return {"text": world["world_law"], "turn": world["law_turn"],
                "between": json.loads(world["law_meta_json"] or "[[],[]]")}

    def _merge_kin(self, nodes, a_id, b_id, faded=()):
        """一次融合的两条父脉。sig_a / sig_b 是各自本局的完整标签（遗痕每条脉都一样，不算）。
        异血的判据只看两条脉分开之后各自长出来的那一段：各有对方那一段没有的标签才算。
        一条脉的末端本来就在另一条的路径上（比如枝的源头就是母脉的末端、母脉之后没再长）时，它那一段是空的，必为近亲。
        已经褪色的词哪里都不算。"""
        gone = set(faded)
        path_a, path_b = self._ancestors(nodes, a_id) - gone, self._ancestors(nodes, b_id) - gone
        own_a = set(self._tags_of(nodes, path_a - path_b))
        own_b = set(self._tags_of(nodes, path_b - path_a))
        return {"sig_a": self._tags_of(nodes, path_a), "sig_b": self._tags_of(nodes, path_b),
                "distinct": bool(own_a - own_b) and bool(own_b - own_a),
                "only_a": sort_tags(own_a - own_b), "only_b": sort_tags(own_b - own_a)}

    @staticmethod
    def _mutation_of(node):
        return node["mutation"] if "mutation" in node.keys() else None    # 旧存档没有这一列

    def _rule_view(self, ch):
        """本章法则的标题与正文，给玩家看。"""
        rule_id = ch.get("rule_id")
        if not rule_id:
            return None
        if rule_id == "periodic_mutation":
            steps = "、".join("第 %d 回合末「%s」【%s】" % (m["turn"], m["type"], "·".join(m["tags"]))
                             for m in ch["mutation_schedule"])
            text = ("时间自己会动。%s：到点时，诞生最早的那条活跃词脉的末端会自动接上一个蜕变词，带上对应的标签。"
                    "「最早」按词脉诞生的先后算：开局的 #1 最早，之后分枝、融合出来的依次往后；那一刻没有活跃词脉就落空。"
                    "它不耗回合，计入全长与新生数。蜕变词会成为那条脉的新末端，如果这时定型，造物就是这个蜕变词；"
                    "想让造物是你自己的词，蜕变之后再接一个。"
                    "把更早的脉定型或融合掉，蜕变就会落到下一条上，所以蜕变可以引，也可以躲。" % steps)
            return {"title": RULES[rule_id]["title"], "text": text}
        if rule_id == "fade_on_stall":
            return {"title": RULES[rule_id]["title"], "text": RULES[rule_id]["text"].format(limit=self._stall_limit(ch))}
        return {"title": RULES[rule_id]["title"], "text": RULES[rule_id]["text"].format(**self.cfg)}

    # ------------------------------------------------------------ 第三章：久置则忘
    @staticmethod
    def _stall_limit(ch):
        return int(ch.get("stall_threshold", 3))

    def _next_to_fade(self, w, nodes, vein):
        """这条脉下一个会褪色的节点：来路上最早写下、还没褪色的词；种子与末端除外。没有就返回 None。"""
        anc = self._ancestors(nodes, vein["tip_node_id"])
        faded = self._faded_of(vein)
        left = [i for i in anc if i not in faded and i not in (w["seed_node_id"], vein["tip_node_id"])]
        return min(left, key=lambda i: (nodes[i]["created_turn"], i)) if left else None

    def _fade(self, w, turn, touched):
        """回合刚结束。本章若是久置则忘：这一回合没被照看的活跃脉搁置数加一，满了就忘掉一个词。
        touched 是这一回合被接词或被用作分枝源的脉；这一回合新开的脉从零起。返回褪色记录的列表，或 None。"""
        ch = self._chapter(w)
        if ch.get("rule_id") != "fade_on_stall":
            return None
        limit = self._stall_limit(ch)
        nodes = self._nodes(w["id"])
        events = []
        for v in self._active_veins(w["id"]):
            if v["id"] in touched or v["created_turn"] == turn:
                if v["stall_count"]:
                    self.conn.execute("UPDATE veins SET stall_count=0 WHERE id=?", (v["id"],))
                continue
            stall = v["stall_count"] + 1
            target = self._next_to_fade(w, nodes, v) if stall >= limit else None
            if target is None:
                self.conn.execute("UPDATE veins SET stall_count=? WHERE id=?", (0 if stall >= limit else stall, v["id"]))
                continue
            before = self._vein_info(w, nodes, v)
            faded = before["faded_ids"] | {target}
            kept = self._tags_of(nodes, before["ancestor_ids"] - faded)
            self.conn.execute("UPDATE veins SET stall_count=0, faded_node_ids_json=?, resonance_codex_id=NULL WHERE id=?",
                              (json.dumps(sorted(faded)), v["id"]))
            event = {"vein_id": "#%d" % v["label"], "word": nodes[target]["word"],
                     "tags": json.loads(nodes[target]["tags_json"]),
                     "lost_tags": [t for t in before["active_tags"] if t not in kept],
                     "total_len": self._live_len(nodes, v["tip_node_id"], faded), "after": limit}
            self._log(w, "FADE", {}, None, "ok", dict(event, node_id=target))   # 节点 id 只进日志：观察端靠它认是哪一个
            events.append(event)
        return events or None

    def _next_mutation(self, w):
        """下一次蜕变：什么时候、哪一型、此刻会落在哪条脉上。"""
        ch = self._chapter(w)
        if ch.get("rule_id") != "periodic_mutation" or w["status"] != "active":
            return None
        coming = [m for m in ch["mutation_schedule"] if m["turn"] > w["turn_used"]]
        if not coming:
            return None
        target = self._oldest_active(w["id"])
        return {"at_end_of_turn": coming[0]["turn"], "type": coming[0]["type"], "tags": coming[0]["tags"],
                "vein_id": "#%d" % target["label"] if target else None}

    def _oldest_active(self, world_id):
        veins = self._active_veins(world_id)
        return min(veins, key=lambda v: (v["created_turn"], v["label"])) if veins else None

    def _mutate(self, w, turn):
        """回合刚结束。若本章此刻有蜕变，让它落在最早诞生的活跃脉上。返回这次蜕变的记录，或 None。"""
        ch = self._chapter(w)
        if ch.get("rule_id") != "periodic_mutation":
            return None
        step = next((m for m in ch["mutation_schedule"] if m["turn"] == turn), None)
        if not step:
            return None
        vein = self._oldest_active(w["id"])
        if not vein:
            event = {"type": step["type"], "skipped": True}
            self._log(w, "MUTATION", {}, None, "skipped", event)
            return event
        nodes = self._nodes(w["id"])
        tip = nodes[vein["tip_node_id"]]
        taken = {nodes[i]["word"] for i in self._ancestors(nodes, tip["id"])}
        path = self._path_text(nodes, tip["id"])
        visual = visual_set(ch["chapter_id"])
        got, fallback = None, False
        for _ in range(0 if self.self_play else 2):   # 裁判给的词不合用就再要一次；自评模式直接用备用词
            try:
                out = self.judge.mutate(ch["chapter_name"], step["type"], path, tip["word"], self._world_context(w), visual)
            except JudgeError:
                continue
            if WORD_RE.fullmatch(out["word"]) and out["word"] not in taken:
                got = out
                break
        if not got:                              # 两次都不行：用备用词，并如实记下
            fallback = True
            word = next(x for x in self._fallback_words(step["type"]) if x not in taken)
            got = {"word": word, "feedback": "时间在「%s」上落了一笔。" % tip["word"], "visual_tags": None}
        nid = self.conn.execute(
            "INSERT INTO nodes(world_id,word,tags_json,parent_a_id,depth,merge_depth,feedback,visual_json,created_turn,"
            "mutation) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (w["id"], got["word"], json.dumps(step["tags"], ensure_ascii=False), tip["id"], tip["depth"] + 1,
             tip["merge_depth"], got["feedback"], json.dumps(got["visual_tags"]), turn, step["type"])).lastrowid
        self.conn.execute("UPDATE veins SET tip_node_id=?, new_len=new_len+1, resonance_codex_id=NULL WHERE id=?",
                          (nid, vein["id"]))
        event = {"type": step["type"], "vein_id": "#%d" % vein["label"], "from": tip["word"], "new_word": got["word"],
                 "tags": step["tags"], "feedback": got["feedback"], "visual_tags": got["visual_tags"]}
        if fallback and not self.self_play:
            event["fallback"] = True
        self._log(w, "MUTATION", {}, None, "ok", dict(event, node_id=nid))
        return event

    @staticmethod
    def _fallback_words(kind):
        """备用蜕变词：先用手写的几个，再用型名，再用「型名·二」「型名·三」……总能找到路径上没有的。"""
        yield from MUTATION_FALLBACK.get(kind, [])
        yield kind
        n = 2
        while True:
            yield "%s·%s" % (kind, "二三四五六七八九"[n - 2] if n < 10 else n)
            n += 1

    def _active_veins(self, world_id):
        return self._q("SELECT * FROM veins WHERE world_id=? AND status='active' ORDER BY label", world_id)

    def _vein_by_label(self, world_id, raw):
        try:
            label = int(str(raw).lstrip("#"))
        except (TypeError, ValueError):
            raise Precondition("bad_vein_id", "vein_id 不合法：%r" % (raw,))
        v = self._one("SELECT * FROM veins WHERE world_id=? AND label=?", world_id, label)
        if not v:
            raise Precondition("bad_vein_id", "没有词脉 #%s" % label)
        if v["status"] != "active":
            raise Precondition("vein_not_active", "词脉 #%s 已不是活跃状态（%s）" % (label, v["status"]))
        return v

    def _chapter(self, world):
        return self.chapters[world["chapter_id"]]

    def _unlocked_ids(self, world_id=None):
        rows = self._q(
            "SELECT DISTINCT c.codex_id FROM creations c JOIN worlds w ON w.id=c.world_id "
            "WHERE c.codex_id IS NOT NULL AND (w.status='sealed' OR w.id=?)", world_id if world_id else -1)
        return {r[0] for r in rows}

    def _hint_order(self, codex_id):
        """这一页已经揭开的确切提示：[(擦肩记录 id, 提示下标)]，按揭开的先后。
        每次擦肩优先揭讲到它当时缺口最多的那一条（见 hint_pref）；
        那一条已经揭过，就揭剩下的。旧存档没有记优先项，一律按从头往后揭。"""
        entry = self._codex_entry(codex_id)
        total = min(self.cfg["hints_per_entry"], len(entry.get("hints", [])))
        order = []
        for m in self._q("SELECT m.* FROM near_misses m JOIN worlds w ON w.id=m.world_id "
                         "WHERE m.codex_id=? AND (w.status='sealed' OR m.hint_index IS NOT NULL) "
                         "ORDER BY COALESCE(w.seal_seq, 0), m.id" if self._has_seal_seq() else
                         "SELECT m.* FROM near_misses m JOIN worlds w ON w.id=m.world_id "
                         "WHERE m.codex_id=? AND w.status='sealed' ORDER BY m.id", codex_id):
            keys = m.keys()
            if "hint_index" in keys and m["hint_index"] is not None:     # 封瓶时已经定下
                if m["hint_index"] >= 0:
                    order.append((m["id"], m["hint_index"]))
                continue
            if len(order) >= total:
                continue
            used = {i for _, i in order}
            pref = (m["hint_pref"] if "hint_pref" in keys else None) or 0     # 只读打开的旧库可能还没有这一列
            index = pref if pref < total and pref not in used else min(i for i in range(total) if i not in used)
            order.append((m["id"], index))
        return order

    def _seal_order(self):
        return "COALESCE(w.seal_seq, 0)" if self._has_seal_seq() else "w.id"

    def _has_seal_seq(self):
        if not hasattr(self, "_seal_seq_known"):
            self._seal_seq_known = "seal_seq" in {r[1] for r in self.conn.execute("PRAGMA table_info(worlds)")} and \
                "hint_index" in {r[1] for r in self.conn.execute("PRAGMA table_info(near_misses)")}
        return self._seal_seq_known

    def _hints_committed(self, codex_id):
        return len(self._hint_order(codex_id))

    def _revealed_hints(self, entry):
        return [entry["hints"][i] for i in sorted(i for _, i in self._hint_order(entry["id"]))]

    def _locked_entries(self, world):
        unlocked = self._unlocked_ids(world["id"])
        return [e for e in self._chapter(world)["codex"] if e["id"] not in unlocked]

    @staticmethod
    def _by_priority(entries):
        return sorted(entries, key=lambda e: (TIER_RANK.get(e["tier"], 9), e["id"]))

    def _check_word(self, word, what="new_word"):
        if not isinstance(word, str) or not WORD_RE.fullmatch(word.strip()):
            raise Precondition("bad_word", "%s 须为 1–6 个字的词（是词，不是句子），不含空白与标点：%r" % (what, word))
        return word.strip()

    @staticmethod
    def _short(text, limit, what):
        if text is None:
            return None
        if not isinstance(text, str):
            raise Precondition("bad_text", "%s 须为文本" % what)
        text = " ".join(text.split())
        if len(text) > limit:
            raise Precondition("bad_text", "%s 不能超过 %d 字" % (what, limit))
        return text or None

    def _log(self, world, action, params, note, status, detail=None, cache_hit=None, raw=None):
        self.conn.execute(
            "INSERT INTO action_logs(world_id,turn,attempt_no,action,params_json,note,result_status,detail_json,"
            "judge_cache_hit,judge_raw_json) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (world["id"], world["turn_used"] + 1, world["turn_retries"] + 1, action,
             json.dumps(params, ensure_ascii=False), note, status,
             json.dumps(detail, ensure_ascii=False) if detail is not None else None,
             None if cache_hit is None else int(cache_hit),
             json.dumps(raw, ensure_ascii=False) if raw is not None else None))

    def _spend_turn(self, world, touched=()):
        """touched：这一回合被接词或被用作分枝源的词脉行 id（第三章用）。"""
        used = world["turn_used"] + 1
        status = "awaiting_seal" if used >= world["max_turns"] else world["status"]
        self.conn.execute("UPDATE worlds SET turn_used=?, turn_retries=0, status=? WHERE id=?",
                          (used, status, world["id"]))
        self._mutation_event = self._mutate(world, used)
        self._fade_events = self._fade(world, used, set(touched))

    # ------------------------------------------------------------ state views
    def _state(self, world_id):
        w = self._world(world_id)
        ch = self._chapter(w)
        nodes = self._nodes(w["id"])
        seed = nodes[w["seed_node_id"]]
        veins = []
        fading = ch.get("rule_id") == "fade_on_stall"
        for v in self._active_veins(w["id"]):
            info = self._vein_info(w, nodes, v)
            ordered = sorted(info["ancestor_ids"], key=lambda i: (nodes[i]["depth"], i))
            item = {
                "vein_id": "#%d" % v["label"],
                "path": self._path_text(nodes, info["tip_id"], info["faded_ids"]),
                "nodes": [dict({"node_id": i, "word": nodes[i]["word"], "tags": json.loads(nodes[i]["tags_json"])},
                               **({"faded": True} if i in info["faded_ids"] else {})) for i in ordered],
                "total_len": info["total_len"], "new_len": info["new_len"],
                "active_tags": info["active_tags"], "relic_tags": info["relic_tags"],
                "bloodline": display_bloodline(info["active_tags"], info["relic_tags"]),
                "can_solidify": info["can_solidify"],
                "codex_resonance": bool(v["resonance_codex_id"]),
            }
            if fading:
                target = self._next_to_fade(w, nodes, v)
                item["stall"] = {"count": v["stall_count"], "limit": self._stall_limit(ch),
                                 "next_to_fade": nodes[target]["word"] if target else None}
            veins.append(item)
        rule = self._rule_view(ch)
        kin = self._kin_preview(w, nodes)
        creations = [self._creation_view(c) for c in
                     self._q("SELECT * FROM creations WHERE world_id=? ORDER BY id", w["id"])]
        clues = [{"id": e["id"], "tier": e["tier"], "clue": e["clue"],
                  "hints": self._revealed_hints(e)} for e in self._locked_entries(w)]
        state = {
            "world_id": w["id"], "status": w["status"],
            "chapter": {"id": ch["chapter_id"], "name": ch["chapter_name"]},
            "turn": {"current": min(w["turn_used"] + 1, w["max_turns"]), "used": w["turn_used"],
                     "max": w["max_turns"], "remaining": w["max_turns"] - w["turn_used"]},
            "retries": {"used": w["turn_retries"], "left": self.cfg["free_retries"] - w["turn_retries"]},
            "seed": {"word": seed["word"], "node_id": seed["id"], "tags": json.loads(seed["tags_json"]),
                     "relic_tags": json.loads(w["relic_tags_json"]),
                     "note": "永驻初始种子：不占槽位，随时可作分枝源。"},
            "rule": rule, "thesis": w["thesis"],
            "slots": "%d/%d" % (len(veins), self.cfg["slots"]),
            "veins": veins, "creations": creations, "codex_clues": clues,
        }
        if kin:
            state["merge_preview"] = kin
        state["probes"] = {"used": self._probes_used(w["id"]), "max": self.cfg["probes_per_world"]}
        coming = self._next_mutation(w)
        if coming:
            state["next_mutation"] = coming
        if ch.get("rule_id") == "law_collapse":
            state["law"] = self._law(w)            # None：还没有立律
        if w["status"] == "awaiting_seal":
            state["next"] = "回合已尽。请用 SEAL 留下结语封瓶（或 ABANDON 放弃）。"
            if w["thesis"]:
                state["next"] += "开局你问过：「%s」封瓶结语可以回答它。" % w["thesis"]
        return state

    SOLIDIFY_REMINDER = "定型之后，这条脉便不再生长，也不能再从它身上分枝；若还有想从它身上带走的东西，要趁定型之前。"

    def _solidify_reminder(self, w, out):
        """本局第一次有脉够格定型、而且还没定型过任何东西时，提醒一句定型的分量。每局只说一次。"""
        wid = w["id"]
        if self._one("SELECT COUNT(*) FROM creations WHERE world_id=?", wid)[0]:
            return
        if self._one("SELECT COUNT(*) FROM action_logs WHERE world_id=? AND detail_json LIKE '%\"solidify_reminder\": true%'",
                     wid)[0]:
            return
        w2 = self._world(wid)
        nodes = self._nodes(wid)
        ready = [v for v in self._active_veins(wid) if self._vein_info(w2, nodes, v)["can_solidify"]]
        if not ready:
            return
        out["message"] += " " + self.SOLIDIFY_REMINDER
        out.setdefault("detail", {})["solidify_reminder"] = True
        row = self._one("SELECT id, detail_json FROM action_logs WHERE world_id=? AND result_status='ok' "
                        "AND action IN ('EXTEND','BRANCH','MERGE') ORDER BY id DESC LIMIT 1", wid)
        if row:
            d = json.loads(row["detail_json"] or "null") or {}
            d["solidify_reminder"] = True
            self.conn.execute("UPDATE action_logs SET detail_json=? WHERE id=?", (json.dumps(d, ensure_ascii=False), row["id"]))

    def _kin_preview(self, w, nodes):
        """每两条能融合的活跃脉，此刻融合会是异血还是近亲。纯代码算，不问裁判。"""
        active = [v for v in self._active_veins(w["id"]) if v["new_len"] >= 1]
        infos = [self._vein_info(w, nodes, v) for v in active]
        out = []
        for i in range(len(infos)):
            for j in range(i + 1, len(infos)):
                a, b = infos[i], infos[j]
                if a["tip_word"] == b["tip_word"]:
                    continue
                meta = self._merge_kin(nodes, a["tip_id"], b["tip_id"], a["faded_ids"] | b["faded_ids"])
                # 分开之后各自新长出、对方没有的标签：近亲时能看出是哪一边没长出东西
                out.append({"veins": ["#%d" % a["label"], "#%d" % b["label"]],
                            "kinship": "异血" if meta["distinct"] else "近亲",
                            "own_tags": {"#%d" % a["label"]: meta["only_a"], "#%d" % b["label"]: meta["only_b"]}})
        return out

    def _probes_used(self, world_id):
        return self._one("SELECT COUNT(*) FROM action_logs WHERE world_id=? AND action='PROBE' AND result_status='ok'",
                         world_id)[0]

    def _creation_view(self, c):
        view = {"creation_id": c["id"], "display_name": c["display_name"], "canonical_word": c["canonical_word"],
                "path": c["path_text"], "bloodline": self._creation_bloodline(c),
                "active_tags": json.loads(c["active_tags_json"]), "relic_tags": json.loads(c["relic_tags_json"]),
                "total_len": c["total_len"],
                "discovery": c["discovery_type"], "is_lingering": bool(c["is_lingering"])}
        if c["codex_id"]:
            entry = self._codex_entry(c["codex_id"])
            view["codex"] = {"id": entry["id"], "name": entry["name"], "tier": entry["tier"]}
        return view

    @staticmethod
    def _nudge_tail(nudge):
        # 不合的类别已经全部列在提示里了。只有一类、且不是结构问题时，才敢说只差这一处：
        # 结构不对时，交汇之后的条件还无从判断。
        return "只差这一处。" if nudge.get("count", 1) == 1 and nudge["kind"] != "structure" else ""

    @staticmethod
    def _creation_bloodline(c):
        return display_bloodline(json.loads(c["active_tags_json"]), json.loads(c["relic_tags_json"]))

    def _codex_entry(self, codex_id):
        for ch in self.chapters.values():
            for e in ch["codex"]:
                if e["id"] == codex_id:
                    return e
        return {"id": codex_id, "name": codex_id, "tier": "?"}

    def _bottle(self, w):
        ch = self._chapter(w)
        creations = self._q("SELECT * FROM creations WHERE world_id=? ORDER BY id", w["id"])
        notes = [{"turn": r["turn"], "note": r["note"]} for r in self._q(
            "SELECT turn, note FROM action_logs WHERE world_id=? AND note IS NOT NULL "
            "AND result_status IN ('ok','sealed','incomplete','abandoned') ORDER BY id", w["id"])]
        origin = None
        if w["seed_relic_creation_id"]:
            src = self._one("SELECT c.display_name, c.canonical_word, w.code FROM creations c JOIN worlds w "
                            "ON w.id=c.world_id WHERE c.id=?", w["seed_relic_creation_id"])
            origin = {"world": src["code"], "creation": src["canonical_word"]}
        passed_on = []
        for c in creations:
            if c["relic_used_by_world_id"]:
                t = self._one("SELECT id, code, status FROM worlds WHERE id=?", c["relic_used_by_world_id"])
                passed_on.append({"creation": c["canonical_word"], "to_world_id": t["id"],
                                  "to_world": t["code"] or "（%s）" % t["status"]})
        hints = []
        for m in self._q("SELECT * FROM near_misses WHERE world_id=? ORDER BY id", w["id"]):
            e = self._codex_entry(m["codex_id"])
            index = dict(self._hint_order(m["codex_id"])).get(m["id"])
            if index is not None:
                hints.append({"id": e["id"], "clue": e.get("clue"), "hint": e["hints"][index]})
        return {
            "world_id": w["id"], "status": w["status"],
            "nameplate": {"code": w["code"], "world_name": w["world_name"], "chapter": ch["chapter_name"],
                          "seed": w["seed_word"]},
            "thesis": w["thesis"], "law": self._law(w),
            "creations": [self._creation_view(c) for c in creations if not c["is_lingering"]],
            "lingering_scenes": [self._creation_view(c) for c in creations if c["is_lingering"]],
            "scattered_words": json.loads(w["scattered_json"] or "[]"),
            "notes": notes, "closing_note": w["closing_note"], "chronicle": w["chronicle"],
            "visual_summary": json.loads(w["visual_summary_json"] or "{}"),
            "lineage": {"seed_from": origin, "seeded_to": passed_on},
            "revealed_hints": hints,
            "relic_candidates": [{"creation_id": c["id"], "canonical_word": c["canonical_word"],
                                  "bloodline": self._creation_bloodline(c)} for c in creations
                                 if not c["is_lingering"] and not c["relic_used_by_world_id"]],
        }

    # ------------------------------------------------------------ public API
    def start_world(self, chapter_id, seed_word=None, relic_creation_id=None, thesis=None, seed_tags=None):
        try:
            return self._start_world(chapter_id, seed_word, relic_creation_id, thesis, seed_tags)
        except Precondition as e:
            self.conn.rollback()
            return {"result": "precondition_failed", "code": e.code, "message": e.message}
        except JudgeError as e:
            self.conn.rollback()
            return {"result": "technical_error", "message": "裁判服务异常：%s" % e.public}
        except Exception:
            self.conn.rollback()
            traceback.print_exc(file=sys.stderr)
            return {"result": "technical_error", "message": "内部错误，这一局没有开成，可以再试一次。"}

    def _start_world(self, chapter_id, seed_word, relic_creation_id, thesis, seed_tags_in=None):
        ch = self.chapters.get(chapter_id)
        if not ch:
            raise Precondition("bad_chapter", "没有这个章节：%r（可用：%s）" % (chapter_id, "、".join(self.chapters)))
        thesis = self._short(thesis, 200, "创世命题")
        relic_tags, seed_tags, relic_id = [], None, None
        if relic_creation_id is not None:
            if seed_word:
                raise Precondition("bad_seed", "取种开局时不要再指定 seed_word")
            c = self._one("SELECT c.*, w.status AS wstatus FROM creations c JOIN worlds w ON w.id=c.world_id "
                          "WHERE c.id=?", relic_creation_id)
            if not c or c["wstatus"] != "sealed":
                raise Precondition("bad_relic", "只能从已封瓶世界的定型造物里取种")
            if c["is_lingering"]:
                raise Precondition("bad_relic", "余景不能被取种")
            if c["relic_used_by_world_id"]:
                raise Precondition("relic_used", "这个造物已经被取过种了（一物一传）")
            seed_word, relic_id, seed_tags = c["canonical_word"], c["id"], []
            relic_tags = sort_tags(json.loads(c["active_tags_json"]) + json.loads(c["relic_tags_json"]))
        else:
            pool = {s["word"]: s["tags"] for s in ch["seeds"]}
            if not seed_word:
                seed_word = self.rng.choice(sorted(pool))
            if seed_word in pool:
                seed_tags = list(pool[seed_word])
            elif chapter_id == "free":
                seed_word = self._check_word(seed_word, "seed_word")
                if self.self_play:
                    if seed_tags_in is None:
                        raise Precondition("bad_tags", "自评模式下自拟种子要同时给 seed_tags（1–2 个脉性标签）")
                    seed_tags = self._self_tags(seed_tags_in, "seed_tags")
                else:
                    seed_tags = self.judge.tag_seed(seed_word)
            else:
                raise Precondition("bad_seed", "本章种子池：%s" % "、".join(pool))
        if self.conn.in_transaction:
            self.conn.commit()
        self.conn.execute("BEGIN IMMEDIATE")
        cur = self.conn.execute(
            "INSERT INTO worlds(chapter_id,status,seed_word,seed_relic_creation_id,relic_tags_json,thesis,max_turns) "
            "VALUES(?,?,?,?,?,?,?)",
            (chapter_id, "active", seed_word, relic_id, json.dumps(relic_tags, ensure_ascii=False), thesis,
             self.cfg["max_turns"]))
        wid = cur.lastrowid
        nid = self.conn.execute(
            "INSERT INTO nodes(world_id,word,tags_json,depth,created_turn) VALUES(?,?,?,1,0)",
            (wid, seed_word, json.dumps(seed_tags, ensure_ascii=False))).lastrowid
        self.conn.execute("UPDATE worlds SET seed_node_id=? WHERE id=?", (nid, wid))
        self.conn.execute("INSERT INTO veins(world_id,label,tip_node_id,status,new_len,created_turn) "
                          "VALUES(?,1,?,'active',0,0)", (wid, nid))
        if relic_id:     # 条件占用：同一件造物同时被两处取种，只有一处成功
            taken = self.conn.execute("UPDATE creations SET relic_used_by_world_id=? WHERE id=? AND relic_used_by_world_id IS NULL",
                                      (wid, relic_id)).rowcount
            if taken != 1:
                raise Precondition("relic_used", "这个造物刚刚已经被取过种了（一物一传）")
        self.conn.commit()
        return {"result": "ok", "message": "世界已开局。", "state": self._state(wid)}

    def get_world_state(self, world_id):
        try:
            w = self._world(world_id)
        except Precondition as e:
            return {"result": "precondition_failed", "code": e.code, "message": e.message}
        if w["status"] == "sealed":
            return {"result": "ok", "bottle": self._bottle(w)}
        return {"result": "ok", "state": self._state(w["id"])}

    def _replay(self, request_id):
        """同一个请求号之前已经做成过：原样回放那一次的结果，附上现在的状态，不再判、不再扣。"""
        if not request_id:
            return None
        row = self._one("SELECT world_id, response_json FROM requests WHERE request_id=?", request_id)
        if not row:
            return None
        out = json.loads(row["response_json"])
        out["replayed"] = True
        w = self._world(row["world_id"])
        out["bottle" if w["status"] == "sealed" else "state"] = self._bottle(w) if w["status"] == "sealed" else self._state(w["id"])
        return out

    def take_action(self, world_id, action, params=None, note=None, expected_turn=None, request_id=None):
        params = params or {}
        if request_id is not None and (not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_.:#-]{1,80}", request_id)):
            return {"result": "precondition_failed", "code": "bad_request_id",
                    "message": "request_id 须为 1–80 个字母、数字或 _.:#- 组成的字符串"}
        try:
            w = self._world(world_id)
        except Precondition as e:
            return {"result": "precondition_failed", "code": e.code, "message": e.message}
        replay = self._replay(request_id)
        if replay:
            return replay
        self._mutation_event = self._fade_events = None
        try:
            if not isinstance(params, dict):
                raise Precondition("bad_params", "params 须为对象")
            action = str(action or "").upper()
            if w["status"] not in ("active", "awaiting_seal"):
                raise Precondition("world_closed", "这个世界已经结束（%s）" % w["status"])
            if expected_turn is not None:
                if isinstance(expected_turn, bool) or not isinstance(expected_turn, int):
                    raise Precondition("bad_params", "expected_turn 须为整数")
                # 回合用尽之后，状态里显示的「当前回合」是最后一回合，照填也认
                ok = {w["turn_used"] + 1} | ({w["max_turns"]} if w["status"] == "awaiting_seal" else set())
                if expected_turn not in ok:
                    raise Precondition("turn_mismatch", "当前是第 %d 回合，不是第 %s 回合（可能是重复提交）"
                                       % (min(w["turn_used"] + 1, w["max_turns"]), expected_turn))
            note = self._short(note, 200, "创作札记")
            if action == "ABANDON":
                out = self._abandon(w, note)
            elif action == "SEAL":
                out = self._seal(w, params, note)
            elif w["status"] == "awaiting_seal":
                raise Precondition("awaiting_seal", "回合已尽，只能 SEAL 或 ABANDON")
            elif action in ACTION_NAMES:
                out = self._grow(w, action, params, note)
            elif action == "SOLIDIFY":
                out = self._solidify(w, params, note)
            elif action == "PROBE":
                out = self._probe(w, params, note)
            else:
                raise Precondition("bad_action", "未知动作：%r（EXTEND / BRANCH / MERGE / SOLIDIFY / PROBE / SEAL / ABANDON）"
                                   % action)
            event = self._mutation_event
            if event:
                out["mutation"] = event
                if event.get("skipped"):
                    out["message"] += " 这一回合末的「%s」没有活跃词脉可落，落空了。" % event["type"]
                else:
                    out["message"] += " 回合末，时间动了一下：%s 的末端「%s」经「%s」化为「%s」【%s】。" % (
                        event["vein_id"], event["from"], event["type"], event["new_word"], "·".join(event["tags"]))
            if self._fade_events:
                out["faded"] = self._fade_events
                for f in self._fade_events:
                    out["message"] += " 回合末，%s 已经搁置了 %d 回合：「%s」从它的来路上褪去了，全长剩 %d%s。" % (
                        f["vein_id"], f["after"], f["word"], f["total_len"],
                        "，血统里不再有【%s】" % "·".join(f["lost_tags"]) if f["lost_tags"] else "，血统没变（它的脉性别的词还带着）")
            if action in ACTION_NAMES and out.get("result") == "ok":
                self._solidify_reminder(w, out)
            if request_id:
                self.conn.execute("INSERT INTO requests(request_id, world_id, response_json) VALUES(?,?,?)",
                                  (request_id, w["id"], json.dumps(out, ensure_ascii=False)))
            self.conn.commit()
        except Precondition as e:
            self.conn.rollback()
            replay = self._replay(request_id)     # 同一个请求的另一份先做成了：回放它
            if replay:
                return replay
            try:   # 记一笔供统计；它不占回合、不计重试
                self._log(w, str(action)[:20], params if isinstance(params, dict) else {}, None, "precondition",
                          {"code": e.code})
                self.conn.commit()
            except Exception:
                self.conn.rollback()
            return {"result": "precondition_failed", "code": e.code, "message": e.message,
                    "turn_consumed": False, "state": self._state(w["id"])}
        except JudgeError as e:
            self.conn.rollback()
            return {"result": "technical_error", "message": "裁判服务异常，本次不计回合也不计重试：%s" % e.public,
                    "turn_consumed": False, "state": self._state(w["id"])}
        except Exception:
            self.conn.rollback()
            traceback.print_exc(file=sys.stderr)
            return {"result": "technical_error", "message": "内部错误，这一步没有生效，不计回合也不计重试，可以再试一次。",
                    "turn_consumed": False, "state": self._state(w["id"])}
        w2 = self._world(w["id"])
        if w2["status"] == "sealed":
            out["bottle"] = self._bottle(w2)
        else:
            out["state"] = self._state(w["id"])
        return out

    # ------------------------------------------------------------ growth
    def _judge_evolve(self, w, action, parents, new_word, rule_check=None):
        """parents: [(tip_word, sig)]。返回 (判定, 是否命中缓存)。rule_check(tags) 返回受阻原因或 None。"""
        ch = self._chapter(w)
        if action == "MERGE":
            key = [JUDGE_VERSION, ch["chapter_id"], "merge", sorted(parents), new_word]
        else:
            key = [JUDGE_VERSION, ch["chapter_id"], "grow", parents[0][0], new_word]
        law = (self._law(w) or {}).get("text")
        if law:
            key.append(law)          # 同一对词在不同法则下各算各的；没有法则的章节键不变
        key = json.dumps(key, ensure_ascii=False)
        world = self._world_context(w)
        prev_words = [p[0] for p in parents]
        hit = self._one("SELECT response_json FROM judge_cache WHERE cache_key=?", key)
        if hit:
            # 通过的判定与标签来自缓存，保证同一对词的血统始终一致；反馈与视觉标签按当前世界现写。
            res = json.loads(hit[0])
            if rule_check and rule_check(res["tags"]):
                return res, True                 # 反正要被章节法则拦下，不必再写反馈
            res.update(self.judge.describe(ch["chapter_name"], ACTION_NAMES[action], prev_words, new_word,
                                           res["tags"], world, visual_set(ch["chapter_id"]), **({"law": law} if law else {})))
            return res, True
        ban = RULES[ch["rule_id"]]["semantic_ban"] if ch.get("rule_id") else None
        res = self.judge.evolve(ch["chapter_name"], ban, ACTION_NAMES[action], prev_words, new_word, world,
                                visual_set(ch["chapter_id"]), **({"law": law} if law else {}))
        if res["verdict"] == "pass":
            # 只缓存通过的判定。驳回不缓存：裁判偶发的误判可以重试，防刷由每回合的免费重试上限兜底。
            static = {k: res[k] for k in ("verdict", "reason", "tags") if k in res}
            self.conn.execute("INSERT OR REPLACE INTO judge_cache(cache_key,judge_version,response_json) VALUES(?,?,?)",
                              (key, JUDGE_VERSION, json.dumps(static, ensure_ascii=False)))
        return res, False

    def _world_context(self, w):
        """给裁判写反馈用的轻量世界背景：种子、活跃词脉的完整路径、已定型造物。"""
        nodes = self._nodes(w["id"])
        return {
            "种子": w["seed_word"],
            "活跃词脉": [self._path_text(nodes, v["tip_node_id"], self._faded_of(v)) for v in self._active_veins(w["id"])],
            "已定型造物": [{"名": c["display_name"], "末端词": c["canonical_word"]} for c in self._q(
                "SELECT display_name, canonical_word FROM creations WHERE world_id=? ORDER BY id", w["id"])],
        }

    def _chapter_rule(self, world, tags, base_len, parent_active):
        """返回受阻原因；通过则返回 None。"""
        if self._chapter(world).get("rule_id") != "no_life_without_source":
            return None
        relic_note = "（遗痕标签不算）" if json.loads(world["relic_tags_json"]) else ""
        need = self.cfg["energy_min_len"]
        energy = [t for t in tags if t in ("光", "热")]
        if energy and base_len < need:
            return "无源不生：带【%s】的词只能接在全长已经 ≥ %d 的脉上（按接上它之前算），这条脉现在全长 %d，还要先长 %d 个别的词。" % (
                "·".join(energy), need, base_len, need - base_len)
        if "生" in tags and not set(parent_active) & {"光", "热"}:
            return "无源不生：带【生】的词，所在脉本局的血统里必须已有【光】或【热】，现在是【%s】%s。" % (
                signature(parent_active) or "空", relic_note)
        return None

    def _grow(self, w, action, params, note):
        wid = w["id"]
        nodes = self._nodes(wid)
        new_word = self._check_word(params.get("new_word"))
        active = self._active_veins(wid)
        infos = {v["label"]: self._vein_info(w, nodes, v) for v in active}
        gone, touched = set(), set()     # gone：新词来路上已经褪色的节点；touched：这一回合被照看到的脉
        if action == "EXTEND":
            v = self._vein_by_label(wid, params.get("vein_id"))
            info = infos[v["label"]]
            parent_ids, base_len, parent_active = [info["tip_id"]], info["total_len"], info["active_tags"]
            lineage, gone, touched = info["ancestor_ids"], info["faded_ids"], {v["id"]}
        elif action == "BRANCH":
            if len(active) >= self.cfg["slots"]:
                raise Precondition("slots_full", "活跃词脉已满 %d 条，先定型或融合腾出槽位" % self.cfg["slots"])
            source_type = params.get("source_type", "node" if params.get("source_id") is not None else None)
            if source_type is None and params.get("source_word"):
                source_type = "node"
            pool = list(infos.values())
            if source_type == "node" and params.get("vein_id") is not None:
                pool = [infos[self._vein_by_label(wid, params["vein_id"])["label"]]]
            if source_type == "seed":
                src = w["seed_node_id"]
            elif source_type == "node" and params.get("source_id") is None and params.get("source_word"):
                # 用词指定源节点：在指定的活跃词脉（不指定则在全部活跃词脉）的路径上找这个词。
                word = str(params["source_word"]).strip()
                found = sorted({i for info in pool for i in info["ancestor_ids"] if nodes[i]["word"] == word})
                if not found:
                    raise Precondition("bad_source", "活跃词脉的路径上没有「%s」这个词" % word)
                if len(found) > 1:
                    if len(pool) == 1:     # 同一条（融合出来的）脉上就有两个同名词：只能按节点 id 指定
                        raise Precondition("bad_source", "这条脉上有不止一个「%s」，请用 get_world_state 查到节点 id，"
                                                         "改用 source_id 指定" % word)
                    raise Precondition("bad_source", "有不止一个「%s」，请加 vein_id 指明是哪条脉上的" % word)
                src = found[0]
            elif source_type == "node":
                try:
                    src = int(params.get("source_id"))
                except (TypeError, ValueError):
                    raise Precondition("bad_source", "source_id 须为节点 id")
                if src not in nodes:
                    raise Precondition("bad_source", "本局没有节点 %s" % src)
                on_active = set().union(*[i["ancestor_ids"] for i in infos.values()]) if infos else set()
                if src != w["seed_node_id"] and src not in on_active:
                    raise Precondition("bad_source", "节点「%s」已不在任何活跃词脉上，不能再作分枝源（定型造物不可分枝）"
                                       % nodes[src]["word"])
            else:
                raise Precondition("bad_source", 'source_type 须为 "seed" 或 "node"')
            lineage = self._ancestors(nodes, src)
            if src != w["seed_node_id"]:
                # 源节点所在、且还记得它的那些脉：它们这一回合算被照看到；新枝继承它们对这段来路的遗忘。
                holders = [i for i in pool if src in i["ancestor_ids"] and src not in i["faded_ids"]]
                if not holders:
                    if any(src in i["faded_ids"] for i in pool):
                        raise Precondition("faded_source", "「%s」已经从词脉的来路上褪色了，不能再作分枝源" % nodes[src]["word"])
                    raise Precondition("bad_source", "指定的词脉上没有「%s」这个节点" % nodes[src]["word"])
                if len(holders) > 1 and self._chapter(w).get("rule_id") == "fade_on_stall":
                    # 遗忘之海：一次分枝只照看一条源脉，新枝也只继承那一条的来路。
                    raise Precondition("ambiguous_source", "「%s」同时在 %s 上，请加 vein_id 指明从哪条脉分出来"
                                       "（那条脉算被照看，新枝继承它的遗忘）" % (
                                           nodes[src]["word"], "、".join("#%d" % i["label"] for i in holders)))
                touched = {i["vein_row_id"] for i in holders}
                gone = set().union(*[i["faded_ids"] & lineage for i in holders])
            parent_ids, base_len = [src], self._live_len(nodes, src, gone)
            parent_active = self._tags_of(nodes, lineage - gone)
        else:  # MERGE
            a = self._vein_by_label(wid, params.get("vein_a_id"))
            b = self._vein_by_label(wid, params.get("vein_b_id"))
            if a["id"] == b["id"]:
                raise Precondition("same_vein", "融合需要两条不同的词脉")
            ia, ib = infos[a["label"]], infos[b["label"]]
            if a["new_len"] < 1 or b["new_len"] < 1:
                raise Precondition("too_young", "参与融合的两条脉新生数都要 ≥ 1")
            if ia["tip_word"] == ib["tip_word"]:
                raise Precondition("same_tip", "两条脉的末端是同一个词，不能融合")
            parent_ids = [ia["tip_id"], ib["tip_id"]]
            base_len = max(ia["total_len"], ib["total_len"])
            parent_active = sort_tags(ia["active_tags"] + ib["active_tags"])
            lineage = ia["ancestor_ids"] | ib["ancestor_ids"]
            gone = ia["faded_ids"] | ib["faded_ids"]            # 融合出来的脉，两边忘掉的都算忘了
        if new_word in {nodes[i]["word"] for i in lineage}:
            raise Precondition("repeat_word", "「%s」已经在这条血统的路径上了" % new_word)

        relic = json.loads(w["relic_tags_json"])
        parents = [(nodes[i]["word"], signature(self._tags_of(nodes, self._ancestors(nodes, i) - gone) + relic))
                   for i in parent_ids]
        self._self_law = None
        if self.self_play:
            res, cache_hit = self._self_verdict(w, params), False
            if action == "MERGE" and self._chapter(w).get("rule_id") == "law_collapse" and not self._law(w) \
                    and self._merge_kin(nodes, ia["tip_id"], ib["tip_id"], gone)["distinct"]:
                if not params.get("law"):
                    raise Precondition("law_needed", "这是本局第一次异血融合，会立律：请在 params.law 里写一句 25 字以内的本界法则"
                                                     "（只改动一个维度，要看得出是从这两条脉里来的）。")
                try:
                    self._self_law = normalize_law(params["law"])
                except JudgeError as e:
                    raise Precondition("bad_law", e.public)
        else:
            res, cache_hit = self._judge_evolve(w, action, parents, new_word,
                                                lambda tags: self._chapter_rule(w, tags, base_len, parent_active))
        self._lock(w)
        kind, reason = None, None
        if res["verdict"] != "pass":
            kind, reason = res["verdict"], res.get("reason") or "裁判未通过"
        else:
            reason = self._chapter_rule(w, res["tags"], base_len, parent_active)
            kind = "rule_blocked" if reason else None
        if kind:
            return self._blocked(w, action, params, note, kind, reason, cache_hit, res)

        turn = w["turn_used"] + 1
        depth = max(nodes[i]["depth"] for i in parent_ids) + 1          # 节点的 depth 只记结构，不受褪色影响
        merge_depth = max(nodes[i]["merge_depth"] for i in parent_ids)
        meta = None
        if action == "MERGE":
            merge_depth += 1
            meta = self._merge_kin(nodes, ia["tip_id"], ib["tip_id"], gone)   # 存一份作记录；校验时从 DAG 现算
        nid = self.conn.execute(
            "INSERT INTO nodes(world_id,word,tags_json,parent_a_id,parent_b_id,depth,merge_depth,merge_meta_json,"
            "feedback,visual_json,created_turn) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (wid, new_word, json.dumps(res["tags"], ensure_ascii=False), parent_ids[0],
             parent_ids[1] if len(parent_ids) > 1 else None, depth, merge_depth,
             json.dumps(meta, ensure_ascii=False) if meta else None, res.get("feedback"),
             json.dumps(res.get("visual_tags")), turn)).lastrowid
        detail = {"new_word": new_word, "tags": res["tags"], "feedback": res.get("feedback"),
                  "visual_tags": res.get("visual_tags")}
        vein_row = None
        if action == "EXTEND":
            self.conn.execute("UPDATE veins SET tip_node_id=?, new_len=new_len+1, resonance_codex_id=NULL WHERE id=?",
                              (nid, v["id"]))
            detail["vein_id"] = "#%d" % v["label"]
        else:
            label = self._one("SELECT MAX(label) FROM veins WHERE world_id=?", wid)[0] + 1
            new_len = 2 if action == "MERGE" else 1
            vein_row = self.conn.execute(
                "INSERT INTO veins(world_id,label,tip_node_id,status,new_len,created_turn,faded_node_ids_json) "
                "VALUES(?,?,?,'active',?,?,?)", (wid, label, nid, new_len, turn, json.dumps(sorted(gone)))).lastrowid
            detail["vein_id"] = "#%d" % label
            if action == "MERGE":
                self.conn.execute("UPDATE veins SET status='merged' WHERE id IN (?,?)", (a["id"], b["id"]))
                chapter = self._chapter(w)
                if chapter.get("rule_id") == "law_collapse" and not self._law(w):
                    if meta["distinct"]:
                        # 裁判失败就是技术故障：整步回滚，不耗回合，可以重试。
                        text = self._self_law if self.self_play else self.judge.law(chapter["chapter_name"],
                                              [self._path_text(nodes, ia["tip_id"], ia["faded_ids"]),
                                               self._path_text(nodes, ib["tip_id"], ib["faded_ids"])], new_word,
                                              **({"note": note} if note else {}))
                        between = [meta["only_a"], meta["only_b"]]
                        self.conn.execute("UPDATE worlds SET world_law=?, law_turn=?, law_meta_json=? WHERE id=?",
                                          (text, turn, json.dumps(between, ensure_ascii=False), wid))
                        w = self._world(wid)
                        detail["law"] = {"text": text, "between": between}
                    else:
                        detail["law_missed"] = True
                detail["codex_resonance"] = self._resonance(w, vein_row)
                detail["kinship"] = "异血" if meta["distinct"] else "近亲"
        self._log(w, action, params, note, "ok", dict(detail, node_id=nid), cache_hit, res)
        self._spend_turn(w, touched)
        if detail.get("codex_resonance") and vein_row and not self._one(
                "SELECT resonance_codex_id FROM veins WHERE id=?", vein_row)[0]:
            detail["codex_resonance"] = False    # 回合末的蜕变换掉了末端，共鸣跟着作废
        msg = "%s成立。" % ACTION_NAMES[action]
        if detail.get("kinship") == "异血":
            msg += "两条脉分开之后各自长出了对方没有的东西，是一次异血融合。"
        elif detail.get("kinship") == "近亲":
            msg += "两条脉分开之后，有一方没有长出对方没有的东西，算近亲融合（有些图鉴只认异血融合）。"
        if detail.get("law"):
            msg += "两脉相撞，此界立律：「%s」（生于【%s】与【%s】之间）。本局只此一律，往后都按它来。" % (
                detail["law"]["text"], "·".join(detail["law"]["between"][0]), "·".join(detail["law"]["between"][1]))
        elif detail.get("law_missed"):
            msg += "近亲融合撞不出法则，此界仍未立律。"
        if detail.get("codex_resonance"):
            msg += "此物与图鉴中的某一页共鸣，定型即可点化。"
        return {"result": "ok", "message": msg, "turn_consumed": True, "detail": detail}

    def _law_arg(self, w):
        law = self._law(w)
        return {"law": law["text"]} if law else {}

    def _resonance(self, w, vein_row_id):
        """融合后：脉象已中的未解锁条目若意象也中，记下共鸣预告，定型时沿用。"""
        nodes = self._nodes(w["id"])
        vein = self._one("SELECT * FROM veins WHERE id=?", vein_row_id)
        info = self._vein_info(w, nodes, vein)
        candidates = [e for e in self._locked_entries(w) if vein_rules_ok(e["vein_rules"], info)]
        if not candidates or self.self_play:
            return False
        try:
            ids = self.judge.imagery(info["tip_word"], self._path_text(nodes, info["tip_id"], info["faded_ids"]), info["sig"],
                                     [{"id": e["id"], "imagery": e["imagery"]} for e in candidates],
                                     self._chapter(w)["chapter_name"], **self._law_arg(w))
        except JudgeError:
            return False
        matched = self._by_priority([e for e in candidates if e["id"] in ids])
        if not matched:
            return False
        self.conn.execute("UPDATE veins SET resonance_codex_id=? WHERE id=?", (matched[0]["id"], vein_row_id))
        return True

    def _blocked(self, w, action, params, note, kind, reason, cache_hit, raw):
        used = w["turn_retries"]
        if used < self.cfg["free_retries"]:
            self._log(w, action, params, note, kind, {"reason": reason}, cache_hit, raw)
            self.conn.execute("UPDATE worlds SET turn_retries=? WHERE id=?", (used + 1, w["id"]))
            if used + 1 >= self.cfg["free_retries"]:
                reason += " 本回合的免费重试已用完：下一次再不成立会空转，耗掉 1 回合。"
            return {"result": "blocked", "kind": kind, "message": reason, "turn_consumed": False,
                    "retries_used": "%d/%d" % (used + 1, self.cfg["free_retries"])}
        self._log(w, action, params, note, "idle_turn", {"kind": kind, "reason": reason}, cache_hit, raw)
        self._spend_turn(w)
        return {"result": "idle_turn", "kind": kind, "turn_consumed": True,
                "message": "%s 本回合第 3 次未成立，记为空转，消耗 1 回合。" % reason}

    # ------------------------------------------------------------ solidify
    def _probed_ids(self, w, v, info):
        """这条脉此刻的末端、血统和法则都没变时，上一次探查裁判给的「像哪几页」；没有就返回 None。"""
        law = self._law(w)
        for r in self._q("SELECT detail_json FROM action_logs WHERE world_id=? AND action='PROBE' AND result_status='ok' "
                         "ORDER BY id DESC", w["id"]):
            p = (json.loads(r["detail_json"] or "null") or {}).get("_probe") or {}
            if p.get("vein_row") == v["id"]:
                if p.get("tip") == info["tip_id"] and p.get("sig") == info["sig"] and p.get("law") == (law["text"] if law else None):
                    return set(p.get("ids") or [])
                return None
        return None

    def _codex_check(self, w, v, info, path, params, fresh=False):
        """定型（或探查）时对图鉴：返回 (点化的页, 要记擦肩的页, 裁判认为像的页 id, 方向提示, 脉象合格的页)。
        fresh：探查时要真问一次裁判；定型时末端没变就沿用上一次探查的结果。"""
        wid = w["id"]
        word = info["tip_word"]
        locked = self._locked_entries(w)
        vein_ok = [e for e in locked if vein_rules_ok(e["vein_rules"], info)]
        unlocked, near, ids, nudge = None, None, None, None
        if v["resonance_codex_id"] and v["resonance_codex_id"] in {e["id"] for e in vein_ok}:
            unlocked = next(e for e in vein_ok if e["id"] == v["resonance_codex_id"])
        elif locked and self.self_play:
            guess = params.get("codex_guess")
            if guess is not None and (not isinstance(guess, str) or guess not in {e["id"] for e in self._chapter(w)["codex"]}):
                raise Precondition("bad_guess", "codex_guess 须是本章图鉴的编号（如 %s），不像任何一页就不填"
                                   % "、".join(e["id"] for e in self._chapter(w)["codex"][:2]))
            ids = {guess} & {e["id"] for e in locked} if guess else set()
            both = self._by_priority([e for e in vein_ok if e["id"] in ids])
            if both:
                unlocked = both[0]
            else:
                brushed = self._by_priority([e for e in locked if e["id"] in ids])
                if brushed:
                    gaps = vein_rule_gaps(brushed[0]["vein_rules"], info)
                    nudge = {"codex_id": brushed[0]["id"], "clue": brushed[0]["clue"], "kind": gaps[0][0],
                             "text": "".join(text for _, text in gaps), "count": len(gaps), "other_gaps": 0}
                    e = brushed[0]
                    here = self._one("SELECT COUNT(*) FROM near_misses WHERE world_id=? AND codex_id=?", wid, e["id"])[0]
                    if not here and self._hints_committed(e["id"]) < min(self.cfg["hints_per_entry"], len(e["hints"])):
                        near = e
        elif locked:
            ids = None if fresh else self._probed_ids(w, v, info)
            if ids is None:
                extra = {"seen": True} if fresh else {}      # 探查时顺带要一句裁判眼里的造物
                ids = set(self.judge.imagery(word, path, info["sig"],
                                             [{"id": e["id"], "imagery": e["imagery"]} for e in locked],
                                             self._chapter(w)["chapter_name"], **self._law_arg(w), **extra))
            both = self._by_priority([e for e in vein_ok if e["id"] in ids])
            if both:
                unlocked = both[0]
            else:  # 擦肩：只认「意象中、脉象差」
                ok_ids = {e["id"] for e in vein_ok}
                brushed = self._by_priority([e for e in locked if e["id"] in ids and e["id"] not in ok_ids])
                for e in brushed:
                    here = self._one("SELECT COUNT(*) FROM near_misses WHERE world_id=? AND codex_id=?",
                                     wid, e["id"])[0]
                    if not here and self._hints_committed(e["id"]) < min(self.cfg["hints_per_entry"], len(e["hints"])):
                        near = e
                        break
                if brushed:
                    # 当下就给一句方向性的提示：按这次的造物现算，只说差在哪一类。每次擦肩都给，不设上限。
                    # 封瓶后要揭的那一页和当下提示的是同一页。
                    page = near or brushed[0]
                    gaps = vein_rule_gaps(page["vein_rules"], info)
                    nudge = {"codex_id": page["id"], "clue": page["clue"], "kind": gaps[0][0],
                             "text": "".join(text for _, text in gaps), "count": len(gaps), "other_gaps": 0}

        return unlocked, near, ids, nudge, vein_ok

    def _probe(self, w, params, note):
        """定型前的探查：不耗回合，每局有限次。问一句这条脉此刻定型的话像不像哪一页、长法差在哪一类；
        确切的标签和数字照旧等封瓶后揭。末端没变就去定型时，直接沿用这次的结果。"""
        wid = w["id"]
        nodes = self._nodes(wid)
        v = self._vein_by_label(wid, params.get("vein_id"))
        info = self._vein_info(w, nodes, v)
        if info["new_len"] < 1:
            raise Precondition("too_young", "#%d 还没长出自己的词，没什么可探查的" % v["label"])
        locked = self._locked_entries(w)
        if not locked:
            raise Precondition("codex_complete", "本章的图鉴已经全部点化，没有可探查的了")
        if v["resonance_codex_id"]:
            raise Precondition("already_resonant", "#%d 已经和图鉴的一页共鸣，定型即可点化，不必探查" % v["label"])
        used, limit = self._probes_used(wid), self.cfg["probes_per_world"]
        if used >= limit:
            raise Precondition("no_probes_left", "这一局的 %d 次探查已经用完了" % limit)
        path = self._path_text(nodes, info["tip_id"], info["faded_ids"])
        unlocked, near, ids, nudge, _ = self._codex_check(w, v, info, path, params, fresh=True)
        self._lock(w)
        word = info["tip_word"]
        detail = {"vein_id": "#%d" % v["label"], "tip_word": word, "probes_left": limit - used - 1}
        if unlocked and not info["can_solidify"]:
            # 样子对上了，可这条脉还够不上定型：再接一个词末端就换了，不能许诺「定型即点化」。
            detail["match"] = {"codex_id": unlocked["id"], "clue": unlocked["clue"], "can_solidify": False}
            msg = ("「%s」此刻的样子正对着图鉴里的一页（%s：%s），可这条脉还够不上定型（全长 %d · 新生 %d，"
                   "定型要全长 ≥ %d、新生 ≥ %d）。再接一个词，末端就换了，到时得重新看。") % (
                word, unlocked["id"], unlocked["clue"], info["total_len"], info["new_len"],
                self.cfg["solidify_total_len"], self.cfg["solidify_new_len"])
        elif unlocked:
            self.conn.execute("UPDATE veins SET resonance_codex_id=? WHERE id=?", (unlocked["id"], v["id"]))
            detail["match"] = {"codex_id": unlocked["id"], "clue": unlocked["clue"]}
            msg = "「%s」已经是图鉴里一页的样子了（%s：%s）。现在定型就能点化；再往下长，就得重新看。" % (
                word, unlocked["id"], unlocked["clue"])
        elif nudge:
            detail["nudge"] = nudge
            msg = "「%s」与你读过的一页隐隐相合（%s：%s），只是长法还差一些：%s你可以接着培育，也可以让它就此成形。" % (
                word, nudge["codex_id"], nudge["clue"], nudge["text"])
        else:
            seen = None if self.self_play else getattr(self.judge, "last_seen", None)
            msg = "「%s」不像图鉴里还没点化的任何一页。" % word
            if seen:
                detail["seen"] = seen
                msg += "裁判眼里的它：%s " % seen
            msg += "它照样可以成为这个世界的一部分。"
        msg += "（本局探查还剩 %d 次。）" % detail["probes_left"]
        probe = {"vein_row": v["id"], "tip": info["tip_id"], "sig": info["sig"],
                 "law": (self._law(w) or {}).get("text"), "ids": sorted(ids or [])}
        self._log(w, "PROBE", params, note, "ok", dict(detail, _probe=probe))   # _probe 只进日志：定型时沿用
        return {"result": "ok", "message": msg, "turn_consumed": False, "detail": detail}

    def _solidify(self, w, params, note):
        wid = w["id"]
        nodes = self._nodes(wid)
        v = self._vein_by_label(wid, params.get("vein_id"))
        info = self._vein_info(w, nodes, v)
        if not info["can_solidify"]:
            raise Precondition("below_threshold", "定型需要全长 ≥ %d 且新生数 ≥ %d，#%d 现在是全长 %d · 新生 %d" % (
                self.cfg["solidify_total_len"], self.cfg["solidify_new_len"], v["label"],
                info["total_len"], info["new_len"]))
        word = info["tip_word"]
        display = params.get("display_name")
        if display is None or display == "":
            display = word
        elif not isinstance(display, str) or not NAME_RE.fullmatch(display.strip()):
            raise Precondition("bad_name", "display_name 须为 1–16 个字，不含空白与标点")
        else:
            display = display.strip()
        path = self._path_text(nodes, info["tip_id"], info["faded_ids"])

        unlocked, near, ids, nudge, vein_ok = self._codex_check(w, v, info, path, params)

        self._lock(w)
        if unlocked:
            discovery = "codex"
        else:
            prior = self._q(
                "SELECT c.bloodline_sig FROM creations c JOIN worlds x ON x.id=c.world_id "
                "WHERE c.canonical_word=? AND c.is_lingering=0 AND (x.status='sealed' OR x.id=?)", word, wid)
            if not prior:
                discovery = "first"
            elif info["sig"] not in {r[0] for r in prior}:
                discovery = "variant"
            else:
                discovery = "none"
        turn = w["turn_used"] + 1
        cid = self.conn.execute(
            "INSERT INTO creations(world_id,vein_id,canonical_word,display_name,bloodline_sig,active_tags_json,"
            "relic_tags_json,path_text,total_len,merge_depth,codex_id,discovery_type,created_turn) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (wid, v["id"], word, display, info["sig"], json.dumps(info["active_tags"], ensure_ascii=False),
             json.dumps(info["relic_tags"], ensure_ascii=False), path, info["total_len"], info["merge_depth"],
             unlocked["id"] if unlocked else None, discovery, turn)).lastrowid
        self.conn.execute("UPDATE veins SET status='solidified' WHERE id=?", (v["id"],))
        if near:
            # 封瓶后先揭讲到这次缺口最多的那一条；它已经被别的瓶子揭过，就揭剩下的。
            self.conn.execute("INSERT INTO near_misses(world_id,codex_id,creation_id,hint_pref) VALUES(?,?,?,?)",
                              (wid, near["id"], cid, hint_pref(near, info)))
        shown = display_bloodline(info["active_tags"], info["relic_tags"])
        detail = {"creation_id": cid, "vein_id": "#%d" % v["label"], "canonical_word": word, "display_name": display, "bloodline": shown,
                  "discovery": discovery, "near_miss": bool(near)}
        if nudge:
            detail["nudge"] = nudge
        msg = "定型成功：【%s】。" % display
        if display != word:
            msg += "（图鉴与初生认的是末端词「%s」，别名只用于展示。）" % word
        if unlocked:
            detail["codex_unlocked"] = {"id": unlocked["id"], "name": unlocked["name"], "tier": unlocked["tier"]}
            msg += "点化图鉴【%s】（%s），封瓶后生效。" % (unlocked["name"], unlocked["tier"])
        elif discovery == "first":
            msg += "「%s」获「初生」标记，封瓶后生效。" % word
        elif discovery == "variant":
            msg += "「%s」以新血统 %s 成形，记为「异种」，封瓶后生效。" % (word, shown)
        if nudge:
            msg += "它与图鉴的一页擦肩而过（%s：%s）%s%s" % (
                nudge["codex_id"], nudge["clue"], nudge["text"], self._nudge_tail(nudge))
        if near:
            msg += "封瓶后还会揭开这一页的一条确切脉象。"
        audit = {"vein_ok": sorted(e["id"] for e in vein_ok), "imagery": None if ids is None else sorted(ids)}
        self._log(w, "SOLIDIFY", params, note, "ok", dict(detail, _audit=audit))   # _audit 只进日志，不回给玩家
        self._spend_turn(w)
        return {"result": "ok", "message": msg, "turn_consumed": True, "detail": detail}

    # ------------------------------------------------------------ endings
    def _seal(self, w, params, note):
        wid = w["id"]
        closing = self._short(params.get("closing_note"), 120, "结语")
        manual = self._q("SELECT * FROM creations WHERE world_id=? ORDER BY id", wid)
        if w["status"] == "active" and not manual:
            raise Precondition("nothing_solidified", "主动封瓶前至少要手动定型 1 个造物")
        nodes = self._nodes(wid)
        lingering, scattered = [], []
        for v in self._active_veins(wid):
            info = self._vein_info(w, nodes, v)
            (lingering if info["can_solidify"] else scattered).append((v, info))
        scattered_words = [i["tip_word"] for _, i in scattered if i["new_len"] > 0]
        if not manual and not lingering:
            self._lock(w)
            self.conn.execute("UPDATE veins SET status='scattered' WHERE world_id=? AND status='active'", (wid,))
            self.conn.execute("UPDATE worlds SET status='incomplete', closing_note=?, scattered_json=?, "
                              "sealed_at=datetime('now') WHERE id=?",
                              (closing, json.dumps(scattered_words, ensure_ascii=False), wid))
            self._log(w, "SEAL", params, note, "incomplete")
            return {"result": "incomplete", "turn_consumed": False,
                    "message": "这一局没有留下任何定型造物或达标余景，记为「未完成的创世实验」，不入收藏柜。"}

        ch = self._chapter(w)
        payload = {
            "章节": ch["chapter_name"], "种子词": w["seed_word"], "创世命题": w["thesis"],
            "定型造物": [{"名": c["display_name"], "末端词": c["canonical_word"], "路径": c["path_text"],
                      "血统": self._creation_bloodline(c), "标识": c["discovery_type"]} for c in manual],
            "余景": [{"末端词": i["tip_word"], "路径": self._path_text(nodes, i["tip_id"], i["faded_ids"]),
                    "血统": display_bloodline(i["active_tags"], i["relic_tags"])}
                   for _, i in lingering],
            "结语": closing,
        }
        if self._law(w):
            payload["本界法则"] = self._law(w)["text"]
        if self.self_play:
            name, text = params.get("world_name"), params.get("chronicle")
            if not (isinstance(name, str) and NAME_RE.fullmatch(name.strip() or "-")) or not isinstance(text, str) or not text.strip():
                raise Precondition("chronicle_needed", "自评模式下封瓶要你自己起名、写《创世志》：params 里写 world_name"
                                                       "（4–7 个字，不含标点）和 chronicle（80–140 字，只写瓶中确有之物）。")
            named = {"world_name": name.strip()[:12], "chronicle": self._short(text, 400, "chronicle")}
        else:
            named = self.judge.chronicle(payload)  # 失败即技术故障，状态不变，可重试 SEAL
        self._lock(w)
        self._settle(wid)

        turn = w["turn_used"] + 1
        tip_ids = [r["tip_node_id"] for r in self._q(
            "SELECT v.tip_node_id FROM creations c JOIN veins v ON v.id=c.vein_id WHERE c.world_id=?", wid)]
        for v, info in lingering:
            self.conn.execute(
                "INSERT INTO creations(world_id,vein_id,canonical_word,display_name,bloodline_sig,active_tags_json,"
                "relic_tags_json,path_text,total_len,merge_depth,discovery_type,is_lingering,created_turn) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,'none',1,?)",
                (wid, v["id"], info["tip_word"], info["tip_word"], info["sig"],
                 json.dumps(info["active_tags"], ensure_ascii=False), json.dumps(info["relic_tags"], ensure_ascii=False),
                 self._path_text(nodes, info["tip_id"], info["faded_ids"]), info["total_len"], info["merge_depth"], turn))
            self.conn.execute("UPDATE veins SET status='lingering' WHERE id=?", (v["id"],))
            tip_ids.append(info["tip_id"])
        for v, _ in scattered:
            self.conn.execute("UPDATE veins SET status='scattered' WHERE id=?", (v["id"],))
        counts = {k: Counter() for k in VISUAL}
        for tip in tip_ids:
            for nid in self._ancestors(nodes, tip):
                vis = json.loads(nodes[nid]["visual_json"] or "null") or {}
                for k in VISUAL:
                    if vis.get(k):
                        counts[k][vis[k]] += 1
        visual = {k: (c.most_common(1)[0][0] if c else VISUAL[k][0]) for k, c in counts.items()}
        seq = self._one("SELECT COUNT(*) FROM worlds WHERE chapter_id=? AND status='sealed'", w["chapter_id"])[0] + 1
        code = "%s·%03d" % (ch["chapter_name"], seq)
        order = (self._one("SELECT MAX(seal_seq) FROM worlds")[0] or 0) + 1
        self.conn.execute(
            "UPDATE worlds SET status='sealed', code=?, world_name=?, chronicle=?, closing_note=?, "
            "visual_summary_json=?, scattered_json=?, sealed_at=datetime('now'), seal_seq=? WHERE id=?",
            (code, named["world_name"], named["chronicle"], closing, json.dumps(visual),
             json.dumps(scattered_words, ensure_ascii=False), order, wid))
        self._log(w, "SEAL", params, note, "sealed")
        return {"result": "sealed", "turn_consumed": False,
                "message": "封瓶成界：《%s》（%s）。" % (named["world_name"], code)}

    def _settle(self, wid):
        """封瓶这一刻才算数：定型时说的「封瓶后生效」，在这里按已经封好的瓶子重新裁定一遍。
        别的局先封瓶点化了同一页，这一页就归它；初生、异种也按封瓶先后算；擦肩要揭的提示，在这里定下是第几条。"""
        sealed_codex = {r[0] for r in self._q(
            "SELECT c.codex_id FROM creations c JOIN worlds x ON x.id=c.world_id "
            "WHERE x.status='sealed' AND c.codex_id IS NOT NULL")}
        seen = {}
        for r in self._q("SELECT c.canonical_word, c.bloodline_sig FROM creations c JOIN worlds x ON x.id=c.world_id "
                         "WHERE x.status='sealed' AND c.is_lingering=0"):
            seen.setdefault(r[0], set()).add(r[1])
        for c in self._q("SELECT * FROM creations WHERE world_id=? AND is_lingering=0 ORDER BY id", wid):
            codex = c["codex_id"] if c["codex_id"] and c["codex_id"] not in sealed_codex else None
            if codex:
                kind = "codex"
                sealed_codex.add(codex)
            elif c["canonical_word"] not in seen:
                kind = "first"
            elif c["bloodline_sig"] not in seen[c["canonical_word"]]:
                kind = "variant"
            else:
                kind = "none"
            seen.setdefault(c["canonical_word"], set()).add(c["bloodline_sig"])
            if (codex, kind) != (c["codex_id"], c["discovery_type"]):
                self.conn.execute("UPDATE creations SET codex_id=?, discovery_type=? WHERE id=?", (codex, kind, c["id"]))
        for m in self._q("SELECT * FROM near_misses WHERE world_id=? ORDER BY id", wid):
            entry = self._codex_entry(m["codex_id"])
            total = min(self.cfg["hints_per_entry"], len(entry.get("hints", [])))
            used = {i for _, i in self._hint_order(m["codex_id"])}
            free = [i for i in range(total) if i not in used]
            pref = m["hint_pref"] or 0
            index = (pref if pref in free else free[0]) if free else -1
            self.conn.execute("UPDATE near_misses SET hint_index=? WHERE id=?", (index, m["id"]))

    def _abandon(self, w, note):
        self._lock(w)
        self.conn.execute("UPDATE veins SET status='scattered' WHERE world_id=? AND status='active'", (w["id"],))
        self.conn.execute("UPDATE worlds SET status='abandoned', sealed_at=datetime('now') WHERE id=?", (w["id"],))
        self._log(w, "ABANDON", {}, note, "abandoned")
        return {"result": "abandoned", "turn_consumed": False,
                "message": "已放弃本局。不入收藏柜，本局的图鉴、初生、异种与擦肩全部作废；取种次数不退回。"}

    # ------------------------------------------------------------ codex / collection
    def view_codex(self, chapter_id=None):
        if chapter_id is not None and chapter_id not in self.chapters:
            return {"result": "precondition_failed", "code": "bad_chapter", "message": "没有这个章节：%r" % chapter_id}
        unlocked = self._unlocked_ids()
        chapters = []
        for cid, ch in self.chapters.items():
            if chapter_id not in (None, cid) or not ch["codex"]:
                continue
            entries = []
            for e in ch["codex"]:
                item = {"id": e["id"], "tier": e["tier"], "clue": e["clue"], "unlocked": e["id"] in unlocked,
                        "hints": self._revealed_hints(e)}
                if item["unlocked"]:
                    c = self._one(
                        "SELECT c.display_name, c.canonical_word, c.active_tags_json, c.relic_tags_json, w.code, c.world_id "
                        "FROM creations c "
                        "JOIN worlds w ON w.id=c.world_id WHERE c.codex_id=? AND w.status='sealed' ORDER BY %s, c.id" % self._seal_order(),
                        e["id"])
                    item.update(name=e["name"], hints=e["hints"],
                                unlocked_by={"world": c["code"], "world_id": c["world_id"], "creation": c["canonical_word"],
                                             "display_name": c["display_name"],
                                             "bloodline": self._creation_bloodline(c),
                                             "active_tags": json.loads(c["active_tags_json"]),
                                             "relic_tags": json.loads(c["relic_tags_json"])})
                else:
                    item["name"] = "？？？"
                entries.append(item)
            chapters.append({"chapter_id": cid, "chapter_name": ch["chapter_name"],
                             "unlocked": sum(1 for i in entries if i["unlocked"]), "total": len(entries),
                             "entries": entries})
        words = {}
        for r in self._q(
                "SELECT c.canonical_word, c.bloodline_sig, c.discovery_type, c.active_tags_json, c.relic_tags_json, "
                "w.code, c.id AS creation_id, c.world_id, c.display_name, c.path_text FROM creations c "
                "JOIN worlds w ON w.id=c.world_id WHERE w.status='sealed' AND c.is_lingering=0 "
                "AND c.discovery_type IN ('first','variant') ORDER BY %s, c.id" % self._seal_order()):
            entry = words.setdefault(r["canonical_word"], {"word": r["canonical_word"], "bloodlines": []})
            entry["bloodlines"].append({"sig": r["bloodline_sig"], "bloodline": self._creation_bloodline(r),
                                        "active_tags": json.loads(r["active_tags_json"]),
                                        "relic_tags": json.loads(r["relic_tags_json"]), "world": r["code"],
                                        "world_id": r["world_id"], "creation_id": r["creation_id"],
                                        "display_name": r["display_name"], "path": r["path_text"],
                                        "kind": "初生" if r["discovery_type"] == "first" else "异种"})
        return {"result": "ok", "chapters": chapters, "discoveries": list(words.values())}

    def view_collection(self, world_id=None):
        if world_id is not None:
            try:
                w = self._world(world_id)
            except Precondition as e:
                return {"result": "precondition_failed", "code": e.code, "message": e.message}
            if w["status"] != "sealed":
                return {"result": "precondition_failed", "code": "not_sealed",
                        "message": "这个世界还没有封瓶（%s），用 get_world_state 查看" % w["status"]}
            return {"result": "ok", "bottle": self._bottle(w)}
        bottles = []
        for w in self._q("SELECT * FROM worlds WHERE status='sealed' ORDER BY id"):
            n = self._one("SELECT COUNT(*) FROM creations WHERE world_id=? AND is_lingering=0", w["id"])[0]
            bottles.append({"world_id": w["id"], "code": w["code"], "world_name": w["world_name"],
                            "chapter": self._chapter(w)["chapter_name"], "seed": w["seed_word"], "creations": n,
                            "sealed_at": w["sealed_at"]})
        edges = [{"from_world_id": r["world_id"], "creation": r["canonical_word"],
                  "to_world_id": r["relic_used_by_world_id"]}
                 for r in self._q("SELECT * FROM creations WHERE relic_used_by_world_id IS NOT NULL ORDER BY id")]
        in_progress = [{"world_id": w["id"], "chapter": self._chapter(w)["chapter_name"], "seed": w["seed_word"],
                        "status": w["status"], "turn_used": w["turn_used"]}
                       for w in self._q("SELECT * FROM worlds WHERE status IN ('active','awaiting_seal') ORDER BY id")]
        return {"result": "ok", "bottles": bottles, "lineage_edges": edges, "in_progress": in_progress}
