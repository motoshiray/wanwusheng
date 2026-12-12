#!/usr/bin/env python3
"""把美术原图整理成前端用的素材。原图只读不改；产物写到 viewer/assets/。

用法：python3 viewer/prepare_assets.py 原图目录 [原图目录 ...]
只给维护者重制素材用：玩游戏、看前端都不需要跑它。需要 Pillow。
公开的 manifest.json 只记产物的文件名和尺寸；原图从哪来，记在被 git 忽略的 manifest.private.json 里。
"""

import json
import os
import sys
import unicodedata

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "assets")

# 角色 → 原图文件名里的关键词（按实际文件名对应，不猜路径）
ROLES = {
    "bottle": "ガラス瓶",
    "cover-eternal_night": "霧の湖",
    "EN-01": "月夜に輝く湖",
    "EN-02": "水晶洞窟",
    "EN-03": "キノコ森",
    "EN-04": "地底温泉洞窟",
    "EN-05": "峡谷",
    "EN-06": "温泉都市",
    "EN-07": "オーロラ",
    "EN-08": "古樹",
    # 第二章 · 时间花园
    "bottle-garden_of_time": "花瓶",
    "cover-garden_of_time": "星空時計",
    "TG-01": "四季を紡ぐ",
    "TG-02": "逆岁之河",
    "TG-03": "琥珀",
    "TG-04": "幻想蝶",
    "TG-05": "花時計",
    "TG-06": "浮島",
    "TG-07": "街並み",
    "TG-08": "花暦",
    # 第三章 · 遗忘之海（没有专属瓶子，用默认那只）
    "cover-sea_of_oblivion": "深海世界",
    "SO-01": "貝殻",
    "SO-02": "水母",
    "SO-03": "古代碑",
    "SO-04": "珊瑚",
    "SO-05": "潮流",
    "SO-06": "航海図",
    "SO-07": "鯨",
    "SO-08": "真珠",
    # 第四章 · 未知万象
    "bottle-unwritten_cosmos": "グローブ瓶",
    "cover-unwritten_cosmos": "宇宙創世",
    "UC-01": "巨岩",
    "UC-02": "宝箱",
    "UC-03": "明影之灯",
    "UC-04": "ザクロ",
    "UC-05": "古鏡",
    "UC-06": "無背回廊",
    "UC-07": "織錦",
    "UC-08": "宝晶",
    # 收藏柜与页面底纹（cabinet 文件夹）
    "cabinet-top": "cabinet-top",
    "cabinet-row": "cabinet-row",
    "cabinet-bottom": "cabinet-bottom",
    "page-texture": "page-texture",
    # 瓶内底景（c1玻璃瓶、c4玻璃瓶 文件夹）：plate-<章节>-<地貌>
    "plate-garden_of_time-flower_bed": "c2-flower_bed",
    "plate-garden_of_time-time_court": "c2-time_court",
    "plate-garden_of_time-amber_crystal": "凝時琥珀晶境",
    "plate-garden_of_time-year_stream": "花びら流れる渓流",
    "plate-garden_of_time-wither_field": "枯野に咲く",
    "plate-garden_of_time-era_town": "歳月小町",
    "plate-sea_of_oblivion-open_sea": "c3-open_sea",
    "plate-sea_of_oblivion-reef_garden": "c3-reef_garden",
    "plate-sea_of_oblivion-sunken_ruin": "c3-sunken_ruin",
    "plate-sea_of_oblivion-tide_flat": "c3-tide_flat",
    "plate-sea_of_oblivion-abyss_trench": "c3-abyss_trench",
    "plate-sea_of_oblivion-pearl_bed": "c3-pearl_bed",
    "plate-eternal_night-void": "c1-void",
    "plate-eternal_night-tundra_rock": "c1-tundra_rock",
    "plate-eternal_night-abyss_water": "c1-abyss_water",
    "plate-eternal_night-cavern_crystal": "c1-cavern_crystal",
    "plate-eternal_night-glow_grove": "c1-glow_grove",
    "plate-eternal_night-ruin_spire": "遺塔",
    "plate-unwritten_cosmos-star_orrery": "天球儀",
    "plate-unwritten_cosmos-loom_field": "谷川景観",
    "plate-unwritten_cosmos-endless_arcade": "叙事詩の回廊",
    "plate-unwritten_cosmos-inverted_isle": "逆さ浮遊島",
}


# 窗口里铺着半透明白玻璃的瓶子：把窗口中间的玻璃调淡，只留边缘的高光。参数是窗口椭圆（中心与半径，占图宽高的比例）。
DEHAZE = {"bottle": (0.495, 0.61, 0.385, 0.305)}


def dehaze(alpha, cx, cy, rx, ry, keep=0.22, inner=0.8):
    """椭圆内 inner 以内的透明度乘 keep；inner 到椭圆边缘渐渐回到原样。"""
    w, h = alpha.size
    px = alpha.load()
    for y in range(h):
        dy = (y / h - cy) / ry
        for x in range(w):
            dx = (x / w - cx) / rx
            r = (dx * dx + dy * dy) ** 0.5
            if r < 1:
                k = keep if r <= inner else keep + (1 - keep) * (r - inner) / (1 - inner)
                px[x, y] = int(px[x, y] * k)
    return alpha


def nfc(s):
    return unicodedata.normalize("NFC", s)


def find_sources(dirs):
    """在每个目录和它的下一层子目录（如 c1、c2）里找图。桌面本身只看顶层，不进别的文件夹。"""
    desktop = os.path.expanduser("~/Desktop")
    found = {}
    for d in dirs:
        if not os.path.isdir(d):
            continue
        folders = [d]
        if os.path.abspath(d) != desktop:
            folders += sorted(os.path.join(d, x) for x in os.listdir(d) if os.path.isdir(os.path.join(d, x)))
        for folder in folders:
            for name in sorted(os.listdir(folder)):
                if not name.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                    continue
                for role, key in ROLES.items():
                    keys = key if isinstance(key, (list, tuple)) else [key]
                    if role not in found and any(k.lower() in nfc(name).lower() for k in keys):
                        found[role] = os.path.join(folder, name)
    return found


PUBLIC_KEYS = ("file", "width", "height")


def public(item):
    """公开清单里的一条：只留文件名和尺寸，不带原图路径。"""
    return {k: item[k] for k in PUBLIC_KEYS if k in item}


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    dirs = [os.path.expanduser(a) for a in sys.argv[1:]]
    sources = find_sources(dirs)
    os.makedirs(OUT, exist_ok=True)
    manifest, private = {}, {}
    try:
        previous = json.load(open(os.path.join(OUT, "manifest.json"), encoding="utf-8"))
    except (OSError, ValueError):
        previous = {}
    try:
        private = json.load(open(os.path.join(OUT, "manifest.private.json"), encoding="utf-8"))
    except (OSError, ValueError):
        private = {}
    for role in ROLES:
        src = sources.get(role)
        if not src:
            if role in previous and os.path.exists(os.path.join(OUT, previous[role]["file"])):
                manifest[role] = public(previous[role])    # 原图这次没找到，沿用已经整理好的那份
            else:
                print("缺：%s（关键词 %s）" % (role, ROLES[role]))
            continue
        im = Image.open(src)
        if role.startswith("bottle"):
            # 原图已是透明底。只做两件事：把 alpha 极低的杂色边缘像素清成全透明；缩到网页用的尺寸。
            im = im.convert("RGBA")
            alpha = im.getchannel("A").point(lambda v: 0 if v <= 6 else v)
            if role in DEHAZE:
                alpha = dehaze(alpha, *DEHAZE[role])
            im.putalpha(alpha)
            im.thumbnail((960, 960), Image.LANCZOS)
            out_name = role + ".png"
            im.save(os.path.join(OUT, out_name), optimize=True)
        elif role.startswith("cabinet-"):        # 柜子：保留透明，不缩放（三段要严丝合缝地接上）
            out_name = role + ".png"
            im.convert("RGBA").save(os.path.join(OUT, out_name), optimize=True)
        elif role == "page-texture":             # 底纹：要无缝平铺，原尺寸存
            out_name = role + ".jpg"
            im.convert("RGB").save(os.path.join(OUT, out_name), quality=90, optimize=True)
        elif role.startswith("plate-"):
            im = im.convert("RGB")
            im.thumbnail((1200, 1200), Image.LANCZOS)
            out_name = role + ".jpg"
            im.save(os.path.join(OUT, out_name), quality=88, optimize=True, progressive=True)
        else:
            im = im.convert("RGB")
            im.thumbnail((1672, 1448), Image.LANCZOS)
            out_name = role.lower() + ".jpg"
            im.save(os.path.join(OUT, out_name), quality=86, optimize=True, progressive=True)
        manifest[role] = {"file": out_name, "width": im.size[0], "height": im.size[1]}
        private[role] = src
        print("%-20s ← %s  (%dx%d, %d KB)" % (out_name, os.path.basename(src), im.size[0], im.size[1],
                                              os.path.getsize(os.path.join(OUT, out_name)) // 1024))
    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    with open(os.path.join(OUT, "manifest.private.json"), "w", encoding="utf-8") as f:
        json.dump(private, f, ensure_ascii=False, indent=1)
    missing = [r for r in ROLES if r not in manifest]
    print("完成：%d 项%s" % (len(manifest), "，缺 " + "、".join(missing) if missing else ""))


if __name__ == "__main__":
    main()
