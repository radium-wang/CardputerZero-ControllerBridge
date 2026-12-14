"""320x170 pixel UI. The font, sprites and geometry come from the same simulator export."""

import ctypes as ct
import gzip
import json
import math
import struct
import sys
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BASE = Path(__file__).resolve().parent
LIB = ct.CDLL(str(BASE / "render.so"))
LIB.rgb565.restype = None
GLYPHS = set((BASE / "glyphs.txt").read_text())
PADS = json.loads((BASE / "pads.json").read_text())
THEMES = [
    ("首页", "#49321e", "#ffd487", "#77502a", "#7c7566"),
    ("手柄", "#163c58", "#9fdcff", "#285f83", "#5a788f"),
    ("自检", "#123a32", "#a2edc1", "#2b6650", "#5b7e7a"),
    ("诊断", "#40294e", "#e7c2ff", "#6a467c", "#73708f"),
]
FEEDBACK_ROWS = (
    (("left", "左握把"), ("right", "右握把"), ("both", "同时振动")),
    (("L2", "L2"), ("R2", "R2")),
    ((None, "停止测试"),),
)
INK = "#fff5de"
DARK = "#15271f"


@lru_cache
def font(size):
    return ImageFont.truetype(str(BASE / "pixel.ttf"), size, layout_engine=ImageFont.Layout.BASIC)


@lru_cache
def sprite(model, layer):
    with Image.open(BASE / f"{model}-{layer}.png") as image:
        return image.convert("RGBA")


@lru_cache(maxsize=1)
def geometry(model):
    data = gzip.decompress((BASE / "mesh.gz").read_bytes())
    (n,) = struct.unpack_from("<I", data)
    scale, ranges, profiles = json.loads(data[4 : 4 + n])
    center, size, parts = profiles[model]
    body = data[4 + n :]
    table = bytearray()
    for index, _, _, color in parts:
        offset, vertices, k = ranges[index]
        end = offset + vertices * 9 + (vertices & 1)
        if k % 3 or end + k * 2 > len(body) or max(struct.unpack_from(f"<{k}H", body, end)) >= vertices:
            raise ValueError("Bad geometry")
        table.extend(struct.pack("<iii3f", offset, vertices, k, *color))
    distance = 2 * max(size) * scale
    lens = distance * min(320 / size[0], 136 / size[1]) * 0.93 / scale
    return (
        body,
        bytes(table),
        len(parts),
        struct.pack("<5f", *(v * scale for v in center), distance, lens),
    )


def mesh(model, q):
    w, x, y, z = q
    r = struct.pack(
        "<9f",
        1 - 2 * (y * y + z * z),
        2 * (x * y - z * w),
        2 * (x * z + y * w),
        2 * (x * y + z * w),
        1 - 2 * (x * x + z * z),
        2 * (y * z - x * w),
        2 * (x * z - y * w),
        2 * (y * z + x * w),
        1 - 2 * (x * x + y * y),
    )
    out = ct.create_string_buffer(320 * 136 * 4)
    if not LIB.paint(*geometry(model), r, out):
        raise MemoryError()
    return Image.frombytes("RGBA", (320, 136), out.raw)


def pack(image):
    out = ct.create_string_buffer(320 * 170 * 2)
    LIB.rgb565(image.tobytes(), out)
    return out.raw


@lru_cache
def fallback(size):
    family = (
        "/System/Library/Fonts/STHeiti Light.ttc"
        if sys.platform == "darwin"
        else "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf"
    )
    return ImageFont.truetype(family, size, layout_engine=ImageFont.Layout.BASIC)


class Screen:
    def __init__(self, tab):
        self.tab = tab
        _, self.bg, self.key, self.fill, _ = THEMES[tab]
        self.image = Image.new("RGB", (320, 170), self.bg)
        self.draw = ImageDraw.Draw(self.image)
        self.sub = ["#e2d5aa", "#b4d9e2", "#b6e1c5", "#d7ccec"][tab]

    def text(self, x, y, s, color=INK, size=12, anchor="lm"):
        if all(c in GLYPHS for c in s):
            self.draw.text((x, y), s, font=font(size), fill=color, anchor=anchor)
            return
        runs = [(c, font(size) if c in GLYPHS else fallback(size)) for c in s]
        width = sum(f.getlength(c) for c, f in runs)
        x -= round({"lm": 0, "mm": 0.5, "rm": 1}[anchor] * width)
        for c, f in runs:
            self.draw.text((x, y), c, font=f, fill=color, anchor="lm")
            x += round(f.getlength(c))

    def button(self, x, y, label, on, width=0):
        w = max(width, round(font(12).getlength(label)) + 20)
        self.draw.rectangle(
            (x, y, x + w - 1, y + 24), self.key if on else self.bg, self.key if on else self.fill
        )
        self.text(x + w // 2, y + 12, label, DARK if on else INK, 12, "mm")
        return x + w + 8

    def hints(self, items, x=None):
        spans = [
            (max(14, round(font(10).getlength(k)) + 8), round(font(11).getlength(t))) for k, t in items
        ]
        if x is None:
            x = 298 - sum(a + b + 8 for a, b in spans)
        for (k, t), (w, b) in zip(items, spans):
            self.draw.rounded_rectangle((x, 155, x + w - 1, 166), 6, outline=self.key)
            self.text(x + w // 2, 161, k, self.key, 10, "mm")
            self.text(x + w + 3, 161, t, self.sub, 11)
            x += w + b + 8

    def rail(self, width):
        for i, (title, _, key, fill, muted) in enumerate(THEMES):
            y = 5 + 41 * i
            if self.tab == i:
                self.draw.rectangle((300, y, 319, y + 37), fill)
                self.draw.rectangle((300, y, 301, y + 37), key)
                for j, t in enumerate(title):
                    self.text(311, y + 12 + 13 * j, t, key, 12, "mm")
            else:
                self.draw.rectangle((315, y, 319, y + 37), muted)
        if width:
            x = 320 - width
            self.draw.rectangle((x, 0, 319, 169), self.bg)
            for i, (title, bg, key, fill, muted) in enumerate(THEMES):
                y = 5 + 41 * i
                self.draw.rectangle((x, y, x + 71, y + 37), key if self.tab == i else bg)
                self.draw.rectangle((x, y, x + 3, y + 37), key if self.tab == i else muted)
                self.text(x + 37, y + 19, title, DARK if self.tab == i else "#b7c8c9", 12, "mm")

    def pad(self, pad):
        model = pad.model
        profile = PADS[model]
        rear = model == "edge" and pad.rear
        art = sprite(model, "rear" if rear else "art")
        if model == "joycon":
            for i, dx in enumerate((-16, 16)):
                half = art.crop((80 * i, 0, 80 * (i + 1), 106))
                self.image.paste(half, (10 + 80 * i + dx, 33), half)
        else:
            self.image.paste(art, (10, 33), art)
        for j, side in enumerate(() if rear else ("left", "right")):
            dx, dy = pad.axes[j * 2 : j * 2 + 2]
            spec = profile["stickSprite"]
            sx, sy = spec[side]
            cap = sprite(model, "cap")
            offset = 32 * j - 16 if model == "joycon" else 0
            pos = (
                round(sx + 10 + offset - cap.width / 2 + spec["travel"] * dx),
                round(sy + 33 - cap.height / 2 + spec["travel"] * dy),
            )
            self.image.paste(cap, pos, cap)
            x = 72 + 36 * j if model != "joycon" else 76 + 28 * j
            y = 119
            self.draw.ellipse((x - 10, y - 10, x + 10, y + 10), self.bg, "#659d85")
            self.draw.line((x - 9, y, x + 9, y), "#40775e")
            self.draw.line((x, y - 9, x, y + 9), "#40775e")
            ratio = 10 / max(1, math.hypot(dx, dy))
            px, py = x + round(dx * ratio), y + round(dy * ratio)
            self.draw.line((x, y, px, py), self.key)
            self.draw.rectangle((px - 1, py - 1, px + 1, py + 1), self.key)
            self.text(x, 135, "LR"[j], self.sub, 8, "mm")
        for k, x, y, w, h in profile["rearKeys" if rear else "keys"]:
            if k not in pad.held:
                continue
            x, y = round(x) + 10, round(y) + 33
            box = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
            color = "#ffd575"
            if k in ("up", "down", "left", "right"):
                a = {"up": 0, "down": math.pi, "left": -math.pi / 2, "right": math.pi / 2}[k]
                self.draw.polygon(
                    [
                        (
                            x + round(u * math.cos(a) - v * math.sin(a)),
                            y + round(u * math.sin(a) + v * math.cos(a)),
                        )
                        for u, v in [(-4, -4), (4, -4), (4, 1), (0, 5), (-4, 1)]
                    ],
                    color,
                )
            elif k in ("cross", "triangle", "square", "circle", "L3", "R3", "ps"):
                self.draw.ellipse(box, outline=color, width=2)
            else:
                self.draw.rounded_rectangle(box, 2, outline=color, width=2)
        self.text(186, 47, "已测按键", self.sub)
        self.text(186, 73, f"{len(pad.seen):02}", INK, 30)
        self.text(
            219, 79, "/ " + str(len(profile["keys"]) + len(profile.get("rearKeys", []))), self.key
        )
        for j, value in enumerate(pad.axes[4:]):
            y = 104 + 20 * j
            self.text(186, y, "LR"[j] + "2", self.key)
            self.draw.rectangle((207, y - 2, 257, y + 1), self.fill)
            if value:
                self.draw.rectangle((207, y - 2, 207 + round(50 * value), y + 1), self.key)
            self.text(289, y, f"{value:.0%}", self.key, 11, "rm")
        self.text(6, 161, pad.last, INK, 11)
        if model == "edge":
            self.hints([("M", "陀螺仪"), ("Tab", "反馈"), ("Enter", "翻面"), ("Esc", "页签")])
        else:
            self.hints([("M", "陀螺仪"), ("Tab", "振动/扳机"), ("Esc", "页签")])

    def gyro(self, pad):
        art = mesh(pad.model, pad.q)
        self.image.paste(art, (0, 17), art)
        self.hints([("Enter", "回正"), ("Esc", "退出")])

    def feedback(self, row, focus, note):
        for j, title in enumerate(("握把振动", "扳机阻力")):
            y = 32 + j * 29
            self.text(10, y + 12, title, self.sub)
            choices = FEEDBACK_ROWS[j]
            step = 222 // len(choices)
            for i, (_, label) in enumerate(choices):
                self.button(82 + i * step, y, label, (j, i) == (row, focus), step - 6)
        self.text(10, 101, note or ("小星星 · 再按一次停止" if row == 0 else "选择一项测试"))
        self.button(10, 122, FEEDBACK_ROWS[2][0][1], row == 2)
        self.hints([("↑↓←→", "选择"), ("Enter", "确认"), ("Tab", "按键自检"), ("Esc", "页签")])
