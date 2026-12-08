"""配件目录、通用搭配和可保存的搭配数据。"""

import math

MIN_ACCESSORY_SCALE, MAX_ACCESSORY_SCALE = 50, 160
MAX_LAYERS = 8
ACCESSORIES = {
    "": "无配件", "hat": "帽子", "star_clip": "星星发卡", "bow_clip": "蝴蝶结发卡", "bell": "铃铛",
    "cap_blue": "深蓝棒球帽", "cap_black": "黑色鸭舌帽", "sport_visor": "白色遮阳帽",
    "beret": "米色贝雷帽", "bucket": "浅色渔夫帽", "straw": "草编帽", "rain_hat": "黄色雨帽",
    "knit": "红棕针织帽", "sleep": "浅紫睡帽", "party": "奶油尖顶帽",
    "dot_pin": "白色圆徽章", "stripe_pin": "蓝色条纹徽章", "bar_clip": "一字发卡",
    "silver_star": "银色星星发卡", "daisy": "雏菊徽章", "blue_bow": "浅蓝蝴蝶结",
    "drop": "水滴发卡", "pom": "奶白毛球", "moon": "月亮徽章", "confetti": "彩色星星",
}
HATS = ("hat", "cap_blue", "cap_black", "sport_visor", "beret", "bucket", "straw", "rain_hat", "knit", "sleep", "party")
ACCESSORY_ANCHORS = {kind: (500, 55) if kind in HATS else (750, 155) for kind in ACCESSORIES}
ACCESSORY_ANCHORS.update({"": (500, 500), "star_clip": (755, 135), "bow_clip": (740, 165), "bell": (620, 795)})


def layer(kind, x, y, scale=100):
    return {"kind": kind, "x": x, "y": y, "scale": scale}


PRESETS = {
    "日常休闲": [layer("cap_blue", 500, 75, 120), layer("dot_pin", 545, 38, 52)],
    "简约通勤": [layer("beret", 455, 69, 115), layer("bar_clip", 735, 150, 80)],
    "清新出游": [layer("bucket", 500, 60, 118), layer("daisy", 565, 87, 58)],
    "甜酷": [layer("cap_black", 515, 74, 115), layer("silver_star", 765, 148, 80)],
    "运动风": [layer("sport_visor", 500, 114, 120), layer("stripe_pin", 546, 110, 58)],
    "度假风": [layer("straw", 500, 54, 122), layer("blue_bow", 584, 67, 55)],
    "雨天款": [layer("rain_hat", 493, 65, 118), layer("drop", 722, 162, 82)],
    "冬日款": [layer("knit", 505, 76, 120), layer("pom", 497, 0, 78)],
    "睡衣款": [layer("sleep", 468, 45, 122), layer("moon", 516, 64, 59)],
    "生日款": [layer("party", 502, 40, 115), layer("confetti", 750, 109, 84)],
}


def normalize_outfit(items):
    if not isinstance(items, (list, tuple)):
        return []

    def bounded(value, default, low, high):
        return max(low, min(high, value)) if type(value) is int else default

    result = []
    for item in items[:MAX_LAYERS]:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        if not isinstance(kind, str) or not kind or kind not in ACCESSORIES:
            continue
        x, y = ACCESSORY_ANCHORS[kind]
        result.append(layer(
            kind, bounded(item.get("x"), x, 0, 1000), bounded(item.get("y"), y, 0, 1000),
            bounded(item.get("scale"), 100, MIN_ACCESSORY_SCALE, MAX_ACCESSORY_SCALE),
        ))
    return result


def accessory_unit(sprite_size, scale):
    return max(2, min(sprite_size) * .11 * scale / 100)


def draw_extra(draw, kind, unit, edge, box, points):
    cap_colors = {"cap_blue": ("#344b76", "#202e4d"), "cap_black": ("#45414d", "#25222c")}
    soft_hats = {
        "bucket": ("#dfd9bb", "#b2ab89"), "straw": ("#e9c57e", "#b07845"),
        "rain_hat": ("#edbf49", "#aa7731"), "knit": ("#ba7367", "#844c52"),
    }
    if kind in cap_colors or kind == "sport_visor":
        light, dark = cap_colors.get(kind, ("#fff8e8", "#8ea3bc"))
        upper = (-1.08, -.80, .96, .77) if kind != "sport_visor" else (-1.08, -.33, .96, .67)
        draw.rounded_rectangle(box(*upper), radius=unit * .44, fill=light, outline=dark, width=edge)
        draw.line(points((-.10, upper[1] + .12), (-.10, .47)), fill=dark, width=edge)
        draw.ellipse(box(-.39, .29, 1.47, .84), fill=light, outline=dark, width=edge)
    elif kind in soft_hats:
        light, dark = soft_hats[kind]
        draw.rounded_rectangle(box(-.94, -.88, .94, .52), radius=unit * .42, fill=light, outline=dark, width=edge)
        draw.rounded_rectangle(box(-1.42, .13, 1.42, .69), radius=unit * .22, fill=light, outline=dark, width=edge)
        draw.line(points((-.85, .13), (.85, .13)), fill=dark, width=edge * 2)
        if kind == "knit":
            for stripe in (-.51, -.25, 0, .25, .51):
                draw.line(points((stripe, -.69), (stripe, -.08)), fill="#a6605c", width=edge)
    elif kind == "beret":
        draw.ellipse(box(-1.19, -.80, 1.12, .54), fill="#e6c79f", outline="#91674e", width=edge)
        draw.rounded_rectangle(box(-.87, .26, 1.12, .61), radius=unit * .20, fill="#cda47a", outline="#91674e", width=edge)
        draw.line(points((-.30, -.73), (-.17, -.97)), fill="#91674e", width=edge * 2)
    elif kind in ("sleep", "party"):
        light, dark = ("#c9b1eb", "#8168a6") if kind == "sleep" else ("#f7deb0", "#af795e")
        tip = (.92, -.99) if kind == "sleep" else (0, -1.18)
        draw.polygon(points((-1.05, .47), (-.51, -.65), tip, (.84, .49)), fill=light, outline=dark, width=edge)
        draw.rounded_rectangle(box(-1.09, .24, 1.0, .65), radius=unit * .23, fill="#fff5e8", outline=dark, width=edge)
        draw.ellipse(box(tip[0] - .21, tip[1] - .20, tip[0] + .21, tip[1] + .23), fill="#ffefd0", outline=dark, width=edge)
    elif kind in ("dot_pin", "stripe_pin", "pom"):
        fill = {"dot_pin": "#fff3dc", "stripe_pin": "#eaf2ff", "pom": "#fff1d5"}[kind]
        draw.ellipse(box(-.62, -.62, .62, .62), fill=fill, outline="#a68c7c", width=edge)
        if kind == "stripe_pin":
            for offset in (-.19, .18):
                draw.line(points((-.35, offset + .12), (.37, offset - .12)), fill="#6e8cb2", width=edge * 2)
        elif kind == "pom":
            draw.arc(box(-.47, -.46, .43, .37), 195, 318, fill="#d9ba9c", width=edge)
    elif kind == "bar_clip":
        draw.rounded_rectangle(box(-1.02, -.22, 1.02, .24), radius=unit * .24, fill="#b68669", outline="#704d44", width=edge)
        draw.line(points((-.70, -.06), (.60, -.06)), fill="#efd0aa", width=edge)
    elif kind in ("silver_star", "confetti"):
        stars = [(0, 0, .84, "#dce2ed")] if kind == "silver_star" else [
            (-.44, .02, .55, "#f6c870"), (.43, -.35, .49, "#e697ae"), (.53, .42, .36, "#8cb5d7"),
        ]
        for x, y, radius, color in stars:
            vertices = []
            for index in range(10):
                angle = -math.pi / 2 + math.pi * index / 5
                arm = radius if index % 2 == 0 else radius * .45
                vertices.append((x + arm * math.cos(angle), y + arm * math.sin(angle)))
            draw.polygon(points(*vertices), fill=color, outline="#776b83", width=edge)
    elif kind == "daisy":
        for index in range(5):
            angle = index * math.tau / 5
            x, y = .38 * math.cos(angle), .38 * math.sin(angle)
            draw.ellipse(box(x - .29, y - .29, x + .29, y + .29), fill="#fffaf1", outline="#c7af94", width=edge)
        draw.ellipse(box(-.23, -.23, .23, .23), fill="#f3c661")
    elif kind == "blue_bow":
        for side in (-1, 1):
            draw.polygon(points((0, 0), (side * .88, -.50), (side * .96, .45), (side * .53, .40)),
                         fill="#8bb9db", outline="#557b9e", width=edge)
        draw.rounded_rectangle(box(-.22, -.26, .22, .28), radius=unit * .14, fill="#b4d7ee", outline="#557b9e", width=edge)
    elif kind == "drop":
        draw.polygon(points((0, -.84), (-.48, -.04), (-.48, .32), (-.27, .63),
                            (.27, .63), (.48, .32), (.48, -.04)), fill="#84b9df", outline="#507fa4", width=edge)
        draw.line(points((-.22, .04), (-.20, .35)), fill="#d0ebfa", width=edge)
    elif kind == "moon":
        draw.pieslice(box(-.72, -.74, .72, .74), 42, 317, fill="#f7cc74", outline="#b78d55", width=edge)
