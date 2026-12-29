"""Project pictures of the demo: a few scenes from the built-in asset library, else plain title cards and simple drawings."""
from __future__ import annotations

import io
import math
import multiprocessing
import os
import pathlib
import random
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[3]
W, H, SS = 720, 480, 2  # drawn at SS times the size
NAVY, INK, CREAM, CORAL = "#1c2a38", "#243647", "#fbf1df", "#ff7449"
DAY, DUSK, MINT, NIGHT = ("#8fd0ee", "#dff3f7"), ("#ff9a6b", "#ffe0b0"), ("#9fdcc4", "#e9f7ea"), ("#101c33", "#33507e")
GRASS, GRASS_DARK, SOIL = "#74bd5c", "#4f9a48", "#7a4f35"
STONE = {"fur": "#c3cad1", "spot": "#a3adb7", "muzzle": "#b4bdc6", "udder": "#b4bdc6", "horn": "#dbe0e5", "hoof": "#8d98a3",
         "tuft": "#a3adb7", "nose": "#76818c", "eye": "#76818c", "line": "#66717c"}


@lru_cache(maxsize=None)
def _render(rig: str, do: str, face: str, state: str, variant: tuple, colours: tuple) -> Image.Image:
    from src.gallery.visuals import render
    who = {"id": "it", "rig": f"rounded/{rig}", "at": "centre", "y": 1150, "scale": 1.6, "shadow": "none"}
    who.update({k: v for k, v in (("face", face), ("state", state), ("variant", dict(variant)), ("colours", dict(colours))) if v})
    v = render("cutout", {"scenery": "none", "background": "transparent", "width": 1500, "height": 1300, "still": 0.4, "captions": False,
                          "characters": [who], "beats": [{"who": "it", "do": do, "length": 1}]}, fmt="png", scale=1)
    pic = Image.open(io.BytesIO(v.raster)).convert("RGBA")
    return pic.crop(pic.getchannel("A").getbbox())


def font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(ROOT / "resources/latex/fonts/Figtree-Bold.ttf"), size * SS)


class Scene:
    """Flat picture; coordinates in W x H, items stand on their feet (x = middle, y = ground)."""

    def __init__(self, sky=DAY, w: int = W, h: int = H):
        self.w, self.h = w, h
        strip = Image.new("RGB", (1, 2))
        strip.putpixel((0, 0), _rgb(sky[0]))
        strip.putpixel((0, 1), _rgb(sky[1]))
        self.im = Image.linear_gradient("L").resize((w * SS, h * SS))
        self.im = Image.composite(Image.new("RGB", self.im.size, sky[1]), Image.new("RGB", self.im.size, sky[0]), self.im).convert("RGBA")

    @property
    def pen(self) -> ImageDraw.ImageDraw:
        return ImageDraw.Draw(self.im)

    def hill(self, x, y, rx, ry, fill):
        self.pen.ellipse([(x - rx) * SS, (y - ry) * SS, (x + rx) * SS, (y + ry) * SS], fill=fill)
        return self

    def ground(self, y=370, fill=GRASS, back=GRASS_DARK):
        if back:
            self.hill(150, y + 90, 330, 140, back).hill(600, y + 100, 360, 165, back)
        self.pen.rectangle([0, y * SS, self.w * SS, self.h * SS], fill=fill)
        return self

    def stars(self, n=46, below=1.0, seed=4):
        r = random.Random(seed)
        for _ in range(n):
            x, y, s = r.uniform(0, self.w), r.uniform(0, self.h * below), r.choice((1, 1.4, 2.2))
            self.hill(x, y, s, s, "#f4f1de")
        return self

    def disc(self, x, y, r, fill):
        return self.hill(x, y, r, r, fill)

    def moon(self, x, y, r):
        self.disc(x, y, r, "#f2ead3")
        for dx, dy, k in ((-.35, -.3, .2), (.25, .05, .27), (-.2, .42, .16), (.42, -.45, .12)):
            self.disc(x + dx * r, y + dy * r, k * r, "#dccfae")
        return self

    def earth(self, x, y, r):
        size = int(2 * r * SS)
        ball = Image.new("RGBA", (size, size), "#4a9fd8")
        d = ImageDraw.Draw(ball)
        for a, b, c, e in ((.08, .12, .52, .46), (.3, .36, .56, .84), (.62, .2, 1.05, .5), (.7, .56, .95, .78)):
            d.ellipse([a * size, b * size, c * size, e * size], fill=GRASS)
        mask = Image.new("L", (size, size))
        ImageDraw.Draw(mask).ellipse([0, 0, size - 1, size - 1], fill=255)
        self.im.paste(ball, (int((x - r) * SS), int((y - r) * SS)), mask)
        return self

    def fence(self, y, x0=0, x1=W, fill="#a8734a"):
        for x in range(int(x0), int(x1) + 1, 72):
            self.pen.rounded_rectangle([(x - 8) * SS, (y - 92) * SS, (x + 8) * SS, y * SS], 5 * SS, fill=fill)
        for dy in (72, 38):
            self.pen.rounded_rectangle([x0 * SS, (y - dy) * SS, x1 * SS, (y - dy + 14) * SS], 5 * SS, fill=fill)
        return self

    def block(self, x0, y0, x1, y1):
        """Stone plinth."""
        self.pen.rounded_rectangle([x0 * SS, y0 * SS, x1 * SS, y1 * SS], 6 * SS, fill="#8d98a3", outline="#66717c", width=5 * SS)
        self.pen.rounded_rectangle([(x0 - 18) * SS, y0 * SS, (x1 + 18) * SS, (y0 + 26) * SS], 6 * SS, fill="#b4bdc6", outline="#66717c", width=5 * SS)
        return self

    def put(self, rig, x, y, h, *, do="idle", face="", state="", variant=None, colours=None, flip=False, turn=0, shadow=True, paint=None):
        """``h``: drawn height; ``turn`` in degrees, counter-clockwise; ``paint(image)`` changes the drawing."""
        pic = _render(rig, do, face, state, tuple(sorted((variant or {}).items())), tuple(sorted((colours or {}).items())))
        if paint:
            pic = paint(pic.copy())
        if flip:
            pic = pic.transpose(Image.FLIP_LEFT_RIGHT)
        k = h * SS / pic.height
        pic = pic.resize((max(1, round(pic.width * k)), round(h * SS)), Image.LANCZOS)
        if shadow and not turn:
            soft = Image.new("RGBA", self.im.size)
            rx = pic.width * .44
            ImageDraw.Draw(soft).ellipse([x * SS - rx, (y - 9) * SS, x * SS + rx, (y + 9) * SS], fill=(20, 30, 40, 70))
            self.im.alpha_composite(soft.filter(ImageFilter.GaussianBlur(4 * SS)))
        if turn:
            pic = pic.rotate(turn, Image.BICUBIC, expand=True)
            at = (round(x * SS - pic.width / 2), round((y - h / 2) * SS - pic.height / 2))
        else:
            at = (round(x * SS - pic.width / 2), round(y * SS - pic.height))
        layer = Image.new("RGBA", self.im.size)
        layer.paste(pic, at)
        self.im.alpha_composite(layer)
        return self

    def stroke(self, points, fill, width=4):
        self.pen.line([(x * SS, y * SS) for x, y in points], fill=fill, width=round(width * SS), joint="curve")
        for x, y in points[:1] + points[-1:]:
            self.disc(x, y, width / 2, fill)
        return self

    def text(self, x, y, text, size, fill=CREAM, anchor="lm"):
        self.pen.text((x * SS, y * SS), text, font=font(size), fill=fill, anchor=anchor)
        return self

    def webp(self) -> bytes:
        out = io.BytesIO()
        self.im.convert("RGB").resize((self.w, self.h), Image.LANCZOS).save(out, "WEBP", quality=90)
        return out.getvalue()


def _rgb(colour: str) -> tuple[int, int, int]:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def _patches(pic: Image.Image) -> Image.Image:
    """Brown cow patches on the cloth of the white flag."""
    marks = Image.new("RGBA", pic.size)
    d, (w, h) = ImageDraw.Draw(marks), pic.size
    for x, y, rx, ry in ((.36, .14, .15, .08), (.72, .1, .12, .06), (.6, .29, .17, .08), (.3, .4, .1, .05), (.88, .38, .1, .07)):
        d.ellipse([(x - rx) * w, (y - ry) * h, (x + rx) * w, (y + ry) * h], fill="#8a5a3c")
    keep = pic.convert("RGB").convert("L").point(lambda v: 255 if v > 205 else 0)
    keep.paste(0, (0, int(h * .58), w, h))
    out = Image.composite(marks, Image.new("RGBA", pic.size), keep)
    pic.alpha_composite(out)
    return pic


def card(text: str, back: str, mark=None, *, size=80, fill=CREAM) -> Scene:
    """Title card: the name on one calm colour; ``mark(scene, light)`` adds one plain shape in a softer tone."""
    s = Scene((back, back))
    if mark:
        mark(s, _mix(back, fill, .2))
    lines = text.split("\n")
    y = 240 - (len(lines) - 1) * size * .56
    for i, line in enumerate(lines):
        s.text(52, y + i * size * 1.12, line, size, fill)
    return s


# marks: one quiet shape per card
def corner(s, c):
    s.disc(720, 480, 210, c)


def rings(s, c):
    for r in (70, 130, 190):
        s.pen.ellipse([(690 - r) * SS, (50 - r) * SS, (690 + r) * SS, (50 + r) * SS], outline=c, width=7 * SS)


def stripe(s, c):
    s.pen.rectangle([0, 0, 18 * SS, 480 * SS], fill=c)


def rule(s, c):
    s.pen.rounded_rectangle([54 * SS, 366 * SS, 214 * SS, 376 * SS], 5 * SS, fill=c)


def staves(s, c):
    for i in range(5):
        s.stroke([(0, 372 + i * 20), (720, 340 + i * 20)], c, 3)


def spots(s, c):
    for i in range(5):
        for k in range(3):
            s.disc(500 + i * 44, 368 + k * 40, 7, c)


# plain pictures
def _barn_plan() -> Scene:
    s = Scene((NAVY, NAVY))
    for x in range(0, W, 40):
        s.stroke([(x, 0), (x, H)], "#26394b", 1)
    for y in range(0, H, 40):
        s.stroke([(0, y), (W, y)], "#26394b", 1)
    c = "#9cc7dd"
    s.stroke([(180, 400), (180, 200), (250, 120), (360, 80), (470, 120), (540, 200), (540, 400), (180, 400)], c, 5)
    s.stroke([(180, 200), (540, 200)], c, 3).stroke([(310, 400), (310, 270), (410, 270), (410, 400)], c, 4)
    s.stroke([(310, 270), (410, 400)], c, 3).stroke([(410, 270), (310, 400)], c, 3)
    s.stroke([(330, 160), (390, 160), (390, 128), (330, 128), (330, 160)], c, 3)
    s.stroke([(180, 432), (540, 432)], CORAL, 2).stroke([(180, 422), (180, 442)], CORAL, 2).stroke([(540, 422), (540, 442)], CORAL, 2)
    return s


def _roof() -> Scene:
    s = Scene(("#e9e2d3", "#e9e2d3"))
    s.stroke([(110, 300), (360, 110), (610, 300)], INK, 8).stroke([(170, 256), (170, 420), (550, 420), (550, 256)], INK, 6)
    s.stroke([(430, 163), (446, 196), (424, 214)], CORAL, 6)
    for y in (260, 310, 360):
        s.disc(428, y, 7, "#5f93b0")
    return s


def _orbit() -> Scene:
    s = Scene(("#16243a", "#3c5f86")).stars(40).disc(360, 760, 420, "#5f8fb5")
    s.pen.arc([-60 * SS, 200 * SS, 780 * SS, 1040 * SS], 200, 340, fill="#c9d9e6", width=3 * SS)
    return s.disc(520, 232, 13, CREAM)


def _meadow() -> Scene:
    s = Scene(("#d9a27c", "#f3dcc0")).disc(520, 190, 46, "#fbeedb")
    for x, y, rx, ry, c in ((120, 420, 460, 160, "#a5a283"), (610, 470, 480, 170, "#7f8f6c"), (260, 560, 620, 190, "#56705a")):
        s.hill(x, y, rx, ry, c)
    return s


def _beds() -> Scene:
    s = Scene(("#e4dcc6", "#e4dcc6"))
    for k, c in enumerate(("#7d9b6a", "#c98a5a", "#9a7f9c")):
        y = 60 + k * 128
        s.pen.rounded_rectangle([70 * SS, y * SS, 650 * SS, (y + 100) * SS], 10 * SS, fill="#a98a6c")
        for i in range(9 - 2 * k):
            s.disc(115 + i * (490 / (8 - 2 * k)), y + 50, 19 + 5 * k, c)
    return s


def _checked() -> Scene:
    s = Scene(("#223449", "#223449"))
    for i, v in enumerate((250, 205, 290, 150, 95, 180, 50)):
        s.pen.rounded_rectangle([(86 + i * 80) * SS, (400 - v) * SS, (134 + i * 80) * SS, 400 * SS], 6 * SS, fill=CORAL if i == 6 else "#7fa9c4")
    return s.stroke([(64, 402), (656, 402)], "#c9d9e6", 3)


def _clock() -> Scene:
    s = Scene(("#dfe7e4", "#dfe7e4"))
    s.pen.ellipse([200 * SS, 80 * SS, 520 * SS, 400 * SS], outline=INK, width=8 * SS)
    for i in range(12):
        a = math.tau * i / 12
        s.stroke([(360 + k * math.sin(a), 240 - k * math.cos(a)) for k in (128, 142)], INK, 5)
    return s.stroke([(360, 240), (360, 142)], INK, 7).stroke([(360, 240), (424, 277)], CORAL, 9)


def _choir() -> Scene:
    s = Scene(("#2d3c57", "#2d3c57"))
    for i, v in enumerate((40, 86, 60, 130, 170, 104, 150, 190, 120, 76, 140, 96, 50, 72, 34)):
        s.pen.rounded_rectangle([(64 + i * 41) * SS, (240 - v / 1.2) * SS, (82 + i * 41) * SS, (240 + v / 1.2) * SS], 9 * SS, fill=_mix("#7fa9c4", CORAL, i / 14))
    return s


def _mix(a, b, k):
    return "#" + "".join(f"{round(p + (q - p) * k):02x}" for p, q in zip(_rgb(a), _rgb(b)))


# project -> picture
PROJECTS = {
    "Rocket to the Moon": lambda: Scene(NIGHT).stars().moon(590, 120, 92).ground(410, "#2f5a4a", "#27493f")
        .put("rocket", 400, 330, 330, turn=-14).put("outis_cow", 165, 442, 200, face="happy"),
    "900-metre statue": lambda: Scene(DAY).hill(110, 110, 80, 26, "#ffffff").hill(640, 170, 90, 28, "#ffffff").ground(410)
        .put("houses", 110, 425, 80).put("houses", 630, 430, 88)
        .block(238, 330, 482, 432).put("cow", 360, 334, 300, colours=STONE, shadow=False),
    "Take over the world": lambda: Scene(DUSK).earth(360, 560, 300).put("cow", 360, 300, 230, face="happy", shadow=False)
        .put("crown", 459, 88, 56, shadow=False, turn=-14),
    "Replace all flags": lambda: Scene(MINT).ground(420).put("white_flag", 140, 440, 300, paint=_patches, state="waving")
        .put("white_flag", 360, 455, 390, paint=_patches, state="waving").put("white_flag", 590, 440, 300, paint=_patches, state="waving"),
    "Grand Barn": _barn_plan,
    "Fix the barn roof": _roof,
    "Orbital hay barn": _orbit,
    "Tunnel to the good meadow": _meadow,
    "Vegetable garden": _beds,
    "Predictions, checked": _checked,
    "Learn to read clocks": _clock,
    "Train the choir": _choir,
    "Win over the farmers": lambda: card("Win over\nthe farmers", "#4f6b57", corner),
    "Family reunion": lambda: card("Family\nreunion", "#8a5648", spots, size=92),
    "Birthday calendar": lambda: card("Birthday\ncalendar", "#e3c9ae", rule, fill=INK, size=92),
    "Treaty with the horses": lambda: card("Treaty with\nthe horses", "#2c4257", stripe),
    "Dentist": lambda: card("Dentist", "#3d7275", None, size=118),
    "Immortality, notes": lambda: card("Immortality,\nnotes", "#554f74", rings),
    "Learn the accordion": lambda: card("Learn the\naccordion", "#7a4550", staves, size=86),
    "Why they drink our milk": lambda: card("Why they\ndrink our milk", "#f1e8d8", stripe, fill=INK, size=76),
    "Autobiography, vol. 412": lambda: card("Autobiography,\nvol. 412", "#33475c", rule, size=74),
    "A history of grass": lambda: card("A history\nof grass", "#5d7a55", corner, size=92),
}


def _draw(name: str) -> tuple[str, bytes]:
    return name, PROJECTS[name]().webp()


def draw_all() -> dict[str, bytes]:
    """Every picture, drawn in parallel: project name -> WebP."""
    with ProcessPoolExecutor(min(8, os.cpu_count() or 2), multiprocessing.get_context("spawn")) as pool:
        return dict(pool.map(_draw, PROJECTS))
