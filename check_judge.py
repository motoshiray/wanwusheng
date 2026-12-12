#!/usr/bin/env python3
"""裁判连通性自检：真的调用裁判（Claude API），会产生费用。

顺利跑完是 14 次模型调用：接词判定 9 次、补写反馈 1 次、意象判定 3 次、《创世志》1 次
（前 10 次用轻量模型，后 4 次用写作模型）。中途出错会提前结束；网络层的自动重试另算。
发送的内容只有这个文件里写死的示例词。

用法：python3 check_judge.py --yes        不带 --yes 只打印这段说明，不调用任何东西。
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from wanwusheng.engine import RULES  # noqa: E402
from wanwusheng.judge import JudgeError, default_judge  # noqa: E402

if __name__ == "__main__":
    if "--yes" not in sys.argv[1:]:
        print(__doc__)
        sys.exit(0)
    ban = RULES["no_life_without_source"]["semantic_ban"]
    try:
        judge = default_judge()
        for prev, new in (("冻土", "裂隙"), ("寒", "日照"), ("水", "液体")):
            out = judge.evolve("永夜之境", ban, "接词", [prev], new)
            print("%s → %s：" % (prev, new), json.dumps(out, ensure_ascii=False))
        sea = {"种子": "夜", "活跃词脉": ["夜 → 深海 → 海沟 → 热泉", "夜 → 深海 → 海沟 → 热泉 → 蛸 → 触腕"], "已定型造物": []}
        print("--- 带世界背景（海底）；看反馈是否还在海里、标签是否收紧：")
        for prev, new in (("夜", "寂静"), ("夜", "深海"), ("深海", "海沟"), ("海沟", "热泉"), ("热泉", "蛸"), ("冰晶", "雾凇")):
            out = judge.evolve("永夜之境", ban, "接词", [prev], new, sea)
            print("%s → %s【%s】%s" % (prev, new, "·".join(out.get("tags", [])), out.get("feedback")))
        out = judge.describe("永夜之境", "分枝", ["夜"], "远声", ["声"], sea)
        print("只补反馈（夜 → 远声）：", out["feedback"], out["visual_tags"]["terrain"])
        ids = judge.imagery("磷光菌林", "（寒 → 冻土 → 裂隙 → 地热 → 化能菌毯 → 磷光 ⊕ 寒 → 冰晶 → 雾凇）→ 磷光菌林",
                            "光·热·寒·水·土·生", [
                                {"id": "EN-02", "imagery": "黑暗岩层中孕育、自身透光或折光的非生命晶体、矿石或矿脉。"},
                                {"id": "EN-03", "imagery": "在永夜中依靠自身微光或磷光生长的森林、菌林或发光植物群落。"}])
        print("意象判定（应为 EN-03）：", ids)
        warm_sea = [{"id": "EN-04", "imagery": "藏于永夜或地底深处、受地热或暗火温煦的暖海、暗湖或热泉水域。"}]
        ids = judge.imagery("余温", "夜 → 深海 → 海沟 → 热泉 → 蛸穴 → 余温", "热·暗·水·土·生·忆", warm_sea)
        print("意象判定·余温（应为空）：", ids)
        ids = judge.imagery("暖海", "（夜 → 岩层 → 裂隙 → 地热 ⊕ 夜 → 暗河）→ 暖海", "热·暗·水·土", warm_sea)
        print("意象判定·暖海（应为 EN-04）：", ids)
        out = judge.chronicle({
            "章节": "永夜之境", "种子词": "寒", "创世命题": "在没有太阳的寒夜里，养出一片自己发光的森林。",
            "定型造物": [
                {"名": "磷光菌林", "末端词": "磷光菌林", "路径": "寒 → 冻土 → 裂隙 → 地热 → 化能菌毯 → 磷光，与 寒 → 冰晶 → 雾凇 相融",
                 "血统": "光·热·寒·水·土·生", "标识": "codex"},
                {"名": "盲眼歌者", "末端词": "盲眼歌者", "路径": "寒 → 冻土 → 裂隙 → 地热 → 暗窟回声 → 盲眼歌者",
                 "血统": "热·寒·土·生·声", "标识": "first"},
                {"名": "地热裂谷", "末端词": "地热", "路径": "寒 → 冻土 → 裂隙 → 地热", "血统": "热·寒·土", "标识": "first"}],
            "余景": [], "结语": "愿这片从未见过白昼的寒谷，永远有自己的微光。"})
        print("《创世志》：", json.dumps(out, ensure_ascii=False))
    except JudgeError as e:
        print("裁判不可用：%s" % e)
        sys.exit(1)
