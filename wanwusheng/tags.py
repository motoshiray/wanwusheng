"""封闭词表：16 脉性标签与前端视觉标签。"""

TAGS = ["光", "热", "寒", "暗", "水", "土", "风", "生", "死", "时", "忆", "梦", "声", "器", "灵", "虚"]
_ORDER = {t: i for i, t in enumerate(TAGS)}

TAG_BOUNDARIES = {
    "光": "发光、折射、辉光、星月微光等可见光现象（不含纯热源）",
    "热": "火焰、地热、熔岩、化学放热、温暖能量（不含冷光）",
    "寒": "冰雪、霜冻、低温、凝结、凛冽与永冻",
    "暗": "黑夜、阴影、深渊、盲目、隐蔽与无光（偏实体/环境）",
    "水": "雨露、海洋、暗河、潮汐、雾气、泉水与流体",
    "土": "岩石、土壤、峡谷、矿物、晶体、山脉与大地",
    "风": "气流、季风、风暴、尘埃、漂浮、羽毛与天空",
    "生": "植物、菌类、动物、族群、繁殖、生态与一切活物",
    "死": "凋零、腐朽、骸骨、寂灭、终结与幽冥",
    "时": "时间流逝、四季、衰老、瞬间、循环与永恒",
    "忆": "过去留痕、记忆、遗忘、历史、化石与档案（偏已发生）",
    "梦": "梦境、幻觉、潜意识、蜃景、睡眠与虚构（偏非现实）",
    "声": "风声、回声、旋律、震动、歌谣、耳语与寂静",
    "器": "建筑、工具、钟表、城市、书卷、文明与一切人造物",
    "灵": "意识、神性、心智、灵魂、信仰、情感与魔力",
    "虚": "空无、边界、概念、矛盾、法则、几何与纯抽象",
}

VISUAL = {
    "palette": ["abyss_indigo", "frost_silver", "ember_ochre", "phosphor_jade", "parchment_gold", "ash_violet"],
    "terrain": ["void", "tundra_rock", "abyss_water", "cavern_crystal", "glow_grove", "ruin_spire"],
    "particle": ["none", "spores", "snow_frost", "embers", "ripples", "echo_rings"],
    "atmosphere": ["still", "drifting", "pulsing", "swirling"],
}
VISUAL_LABELS = {
    "abyss_indigo": "深夜靛", "frost_silver": "寒霜银", "ember_ochre": "地热赭", "phosphor_jade": "磷光青",
    "parchment_gold": "旧纸金", "ash_violet": "余烬紫",
    "void": "虚空", "tundra_rock": "冻原岩壑", "abyss_water": "暗水深海", "cavern_crystal": "地窟晶矿",
    "glow_grove": "幽光林野", "ruin_spire": "遗迹尖塔",
    "none": "无", "spores": "荧光孢子", "snow_frost": "霜雪微尘", "embers": "地热火星", "ripples": "暗水涟漪",
    "echo_rings": "声波环纹",
    "still": "静谧", "drifting": "缓流", "pulsing": "微脉动", "swirling": "盘旋",
}


# 第二章「时间花园」的瓶内景观词表。裁判只看到本章的词表；校验时接受全部。
VISUAL_GARDEN = {
    "palette": ["ivory_dawn", "rose_dusk", "sage_noon", "apricot_glow", "dusk_blue", "autumn_gold", "verdigris"],
    "terrain": ["flower_bed", "time_court", "wither_field", "amber_crystal", "year_stream", "era_town"],
    "particle": ["none", "petals", "pollen", "seeds", "leaves"],
    "atmosphere": ["still", "drifting", "pulsing", "swirling"],
}
VISUAL_LABELS.update({
    "ivory_dawn": "象牙晨", "rose_dusk": "蔷薇暮", "sage_noon": "鼠尾草午", "apricot_glow": "杏桃暖",
    "dusk_blue": "暮时蓝", "autumn_gold": "秋实金", "verdigris": "古董青绿",
    "flower_bed": "花圃", "time_court": "时序庭院", "wither_field": "枯荣之地", "amber_crystal": "凝时晶境",
    "year_stream": "流年水域", "era_town": "岁月城邑",
    "petals": "落瓣", "pollen": "花粉", "seeds": "飞籽", "leaves": "落叶",
})
# 第三章「遗忘之海」（幻海螺钿）的瓶内景观词表。
VISUAL_SEA = {
    "palette": ["deep_lacquer", "tide_celadon", "nacre_white", "shell_mauve", "conch_pink", "old_gold"],
    "terrain": ["open_sea", "reef_garden", "sunken_ruin", "tide_flat", "abyss_trench", "pearl_bed"],
    "particle": ["none", "bubbles", "foam", "plankton", "silt"],
    "atmosphere": ["still", "drifting", "pulsing", "swirling"],
}
VISUAL_LABELS.update({
    "deep_lacquer": "深海青漆", "tide_celadon": "潮汐灰青", "nacre_white": "珍珠母白", "shell_mauve": "幻贝雾紫",
    "conch_pink": "螺光浅粉", "old_gold": "旧金细丝",
    "open_sea": "无岸海面", "reef_garden": "珊瑚礁林", "sunken_ruin": "沉没遗迹", "tide_flat": "潮间滩涂",
    "abyss_trench": "深海渊沟", "pearl_bed": "贝母珠床",
    "bubbles": "气泡", "foam": "浪沫", "plankton": "浮游微光", "silt": "沉沙",
})
# 第四章「未知万象」（创世织锦）的瓶内景观词表。
VISUAL_COSMOS = {
    "palette": ["ancient_crimson", "ochre_brown", "aged_gold", "olive_green", "ivory_silk", "umber_black"],
    "terrain": ["loom_field", "inverted_isle", "star_orrery", "endless_arcade"],      # 不给「虚空」：这一章的瓶子里总该有点什么
    "particle": ["star_motes", "gold_threads", "none"],
    "atmosphere": ["still", "drifting", "pulsing", "swirling"],
}
VISUAL_LABELS.update({
    "ancient_crimson": "古绯红", "ochre_brown": "赤赭棕", "aged_gold": "岁金丝", "olive_green": "橄榄绿",
    "ivory_silk": "象牙丝", "umber_black": "玄褐黑",
    "inverted_isle": "倒悬浮岛", "loom_field": "经纬织野", "star_orrery": "星轨浑仪", "endless_arcade": "无尽拱廊",
    "gold_threads": "金丝", "star_motes": "星屑",
})
VISUAL_NIGHT = {k: list(v) for k, v in VISUAL.items()}
VISUAL_BY_CHAPTER = {"eternal_night": VISUAL_NIGHT, "garden_of_time": VISUAL_GARDEN, "sea_of_oblivion": VISUAL_SEA,
                     "unwritten_cosmos": VISUAL_COSMOS}
for _set in (VISUAL_GARDEN, VISUAL_SEA, VISUAL_COSMOS):             # VISUAL 成为全集，用于输出校验
    for _key, _values in _set.items():
        VISUAL[_key] = VISUAL[_key] + [v for v in _values if v not in VISUAL[_key]]


def visual_set(chapter_id):
    return VISUAL_BY_CHAPTER.get(chapter_id, VISUAL)


def sort_tags(tags):
    """去重并按固定编号排序。"""
    return sorted(set(tags), key=_ORDER.__getitem__)


def signature(tags):
    """血统签名，如 寒·土·热·生·光。"""
    return "·".join(sort_tags(tags))


def display_bloodline(active, relic=()):
    """给人和 AI 看的血统写法：本局长出来的标签与旧世带来的遗痕分开写。
    无遗痕：【寒·土·热】；有遗痕：本界【忆】｜遗痕【热·暗·水·土·生】（遗痕里与本界重复的不再重复列）。"""
    active = sort_tags(active)
    relic_only = [t for t in sort_tags(relic) if t not in active]
    here = "【%s】" % ("·".join(active) or "空")
    if not relic:
        return here
    return "本界%s｜遗痕【%s】" % (here, "·".join(relic_only) or "同本界")


# 自评模式没有裁判挑景观：按这个词的脉性，在本章的词表里挑最贴近的地貌，颜色和微粒按标签确定地取。
TERRAIN_AFFINITY = {
    "void": {"虚", "暗"}, "tundra_rock": {"寒", "土"}, "abyss_water": {"水", "暗"}, "cavern_crystal": {"土", "光"},
    "glow_grove": {"生", "光"}, "ruin_spire": {"器", "忆", "死"},
    "flower_bed": {"生", "光"}, "time_court": {"时", "器"}, "wither_field": {"死", "时"}, "amber_crystal": {"土", "时"},
    "year_stream": {"水", "时"}, "era_town": {"器", "忆"},
    "open_sea": {"水", "风"}, "reef_garden": {"生", "水"}, "sunken_ruin": {"器", "忆", "土"}, "tide_flat": {"水", "土", "虚"},
    "abyss_trench": {"暗", "死"}, "pearl_bed": {"忆", "光"},
    "loom_field": {"器", "生"}, "inverted_isle": {"土", "风"}, "star_orrery": {"光", "时", "虚"}, "endless_arcade": {"器", "忆", "暗"},
}


def visual_from_tags(chapter_id, tags):
    vs = visual_set(chapter_id)
    tags = set(tags)
    terrain = max(vs["terrain"], key=lambda t: (len(TERRAIN_AFFINITY.get(t, set()) & tags), -vs["terrain"].index(t)))
    n = sum(_ORDER.get(t, 0) for t in tags)
    particles = [p for p in vs["particle"] if p != "none"] or ["none"]
    return {"palette": vs["palette"][n % len(vs["palette"])], "terrain": terrain,
            "particle": particles[n % len(particles)], "atmosphere": "drifting"}
