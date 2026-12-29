#!/usr/bin/env python3
"""Library building in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/library_building.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/library_building.py --style simple --save

A broad old town library: brown brick wings with tall arched windows and full bookshelves behind the glass, a pale
column porch with steps in the middle, a big open book standing on its cornice. The room inside is the interior set
``library``.
"""
from __future__ import annotations

import sys

from _building import Cut, arch, book, finish, rect, rpoly
from _fixture import run
from outis_anim import soft

META = dict(id="library_building", name="library", group="travel_places", subgroup="place-building", kind="place",
            template="object_rigid", drawn="side", main="walls",
            tags=["library", "books", "reading", "study", "building", "city", "columns", "public library"],
            aliases=["library", "public library", "town library", "city library", "library building",
                     "library exterior"])
REAL_H = 1200
SKELETON = {"book": ("body", -1), "body": (None, 0), "door_l": ("body", 1), "door_r": ("body", 1),
            "porch": ("body", 2)}

# w = wing half width, top = wing top, por = (porch half width, beam top, beam bottom), step = steps height,
# cols = column centres, cr = column half width, wins = window centres, win = (half width, top, bottom, rise),
# door = (half width, height over the steps), bk = open book (half width, height)
PROPS = {
    "rounded": {"w": 110, "top": -84, "por": (48, -108, -88), "step": 12, "cols": (-37, 37), "cr": 7,
                "wins": (-84, 84), "win": (15, -66, -22, 14), "door": (18, 48), "bk": (37, 34)},
    "simple": {"w": 110, "top": -84, "por": (48, -108, -89), "step": 12, "cols": (-37, 37), "cr": 7,
               "wins": (-84, 84), "win": (15, -66, -22, 11), "door": (18, 48), "bk": (37, 34)},
    "professional": {"w": 118, "top": -82, "por": (46, -102, -86), "step": 10, "cols": (-39, -22, 22, 39), "cr": 4.4,
                     "wins": (-101, -76.5, 76.5, 101), "win": (8.5, -64, -20, 8), "door": (13, 44), "bk": (29, 27)},
}
SPINES = (("$red", 15), ("$gold", 12), ("$book", 17), ("$red", 13), ("$gold", 16))


def joints(P):
    dw, dh = P["door"]
    y = -P["step"] - dh / 2
    return {"body": (0, 0), "book": (0, P["por"][1]), "door_l": (-dw, y), "door_r": (dw, y),
            "porch": (0, P["por"][2])}


def shelf(r, style, x, hw, y, n, tall):
    """A row of book spines on a shelf at y."""
    s = hw * 2 / n
    for i in range(n):
        f, h = SPINES[i % len(SPINES)]
        a, h = x - hw + i * s, h * tall
        if style == "rounded":
            r.rrect(a + .3, y - h, s - .6, h, 2, f, stroke="none")
        else:
            r.poly(rect(a + .2, y - h, a + s - .2, y), f, stroke="none")


def draw_rounded(r, part, P):
    w, top, (pw, b0, b1), st = P["w"], P["top"], P["por"], P["step"]
    cover, left, right = book(0, b0 + 3, *P["bk"], sag=9)
    part("book")
    rpoly(r, cover, "$book", rad=5)
    r.poly(soft(left, 2, 48), "$cream", stroke="none", smooth=True)
    r.poly(soft(right, 2, 48), "$cream", stroke="none", smooth=True)
    for s in (-1, 1):
        for y in (-20, -10):
            r.capsule([s * 10, b0 + y + 1.5], [s * 25, b0 + y - 1.5], 2.95, 2.95, "$cream.shade", stroke="none")
    part("body")
    rpoly(r, rect(-w, top, w, 0), "$walls", rad=9)
    for s in (-1, 1):
        a, b = sorted((s * (pw - 6), s * (w + 6)))
        rpoly(r, rect(a, top - 7, b, top + 6), "$book", rad=6)
    hw, y0, y1, rise = P["win"]
    for x in P["wins"]:
        r.poly(soft(arch(x - hw - 4.5, x + hw + 4.5, y0 - 4.5, y1 + 4.5, rise + 3), 3, 48), "$cream", stroke="none",
               smooth=True)
        r.poly(soft(arch(x - hw, x + hw, y0, y1, rise), 2, 48), "$glass", stroke="none", smooth=True)
        shelf(r, "rounded", x, hw - 1, y1 - 1, 4, 1.15)
    rpoly(r, rect(-pw + 3, b1 - 4, pw - 3, 0), "$cream.shade", rad=2)
    dw, dh = P["door"]
    r.poly(rect(-dw, -st - dh, dw, -st), "$inside", stroke="none")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(pid)
        a, b = sorted((s * dw, s * 1))
        r.rrect(a, -st - dh, b - a, dh, 2, "$wood", stroke="none")
        r.rrect(a + 4.5, -st - dh + 9, b - a - 9, 18, 4, "$glass", stroke="none")
    part("porch")
    for x in P["cols"]:
        r.capsule([x, b1], [x, -st - 5], P["cr"], P["cr"], "$cream", stroke="none")
        r.rrect(x - 11, -st - 8, 22, 8, 3, "$cream", stroke="none")
    rpoly(r, rect(-pw - 6, b0, pw + 6, b1), "$cream", rad=6)
    rpoly(r, [(-pw - 13, 0), (-pw - 13, -6), (-pw - 6, -6), (-pw - 6, -st), (pw + 6, -st), (pw + 6, -6),
              (pw + 13, -6), (pw + 13, 0)], "$cream", rad=3)
    r.rrect(-pw - 8, -6, pw * 2 + 16, 3, 1.5, "$cream.shade", stroke="none")


def draw_simple(r, part, P):
    w, top, (pw, b0, b1), st = P["w"], P["top"], P["por"], P["step"]
    cut = Cut(r, (26, 0), (w + 4, top - 10))
    hwb, hb = P["bk"]
    cover, left, right = book(0, b0 + 3, hwb, hb, sag=9, n=2)
    part("book")
    r.poly(cover, "$book")
    r.poly(left, "$cream", stroke="none")
    r.poly(right, "$cream.shade", stroke="none")
    for s, f in ((-1, "$cream.shade"), (1, "$cream")):
        r.poly([(s * 9, b0 - 17), (s * 27, b0 - 20), (s * 27, b0 - 14), (s * 9, b0 - 11)], f, stroke="none")
    part("body")
    r.poly(rect(-w, top, w, 0), "$walls")
    cut(rect(-w, top, w, 0), "$walls", lit=False)
    for s in (-1, 1):
        a, b = sorted((s * (pw - 6), s * (w + 6)))
        r.poly(rect(a, top - 6, b, top + 6), "$book")
    hw, y0, y1, rise = P["win"]
    for x in P["wins"]:
        r.poly(arch(x - hw - 4.5, x + hw + 4.5, y0 - 4.5, y1 + 4.5, rise, n=4), "$cream", stroke="none")
        r.poly(arch(x - hw, x + hw, y0, y1, rise, n=4), "$glass", stroke="none")
        shelf(r, "simple", x, hw, y1, 4, 1.15)
    r.poly(rect(-pw + 3, b1 - 4, pw - 3, 0), "$cream.shade")
    dw, dh = P["door"]
    r.poly(rect(-dw, -st - dh, dw, -st), "$inside", stroke="none")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(pid)
        a, b = sorted((s * dw, s * 1))
        r.poly(rect(a, -st - dh, b, -st), "$wood" if s < 0 else "$wood.shade", stroke="none")
        r.poly(rect(a + 4.5, -st - dh + 9, b - 4.5, -st - dh + 27), "$glass", stroke="none")
    part("porch")
    cr = P["cr"]
    for x in P["cols"]:
        r.poly(rect(x - cr, b1, x + cr, -st), "$cream", stroke="none")
        r.poly(rect(x - cr - 4, -st - 8, x + cr + 4, -st), "$cream", stroke="none")
    r.poly(rect(-pw - 6, b0, pw + 6, b1), "$cream")
    Cut(r, (pw - 26, b1), (pw + 2, b0))(rect(-pw - 6, b0, pw + 6, b1), "$cream", lit=False)
    r.poly([(-pw - 13, 0), (-pw - 13, -6), (-pw - 6, -6), (-pw - 6, -st), (pw + 6, -st), (pw + 6, -6), (pw + 13, -6),
            (pw + 13, 0)], "$cream")
    r.poly(rect(-pw - 13, -6, pw + 13, 0), "$cream.shade", stroke="none")


def draw_professional(r, part, P):
    w, top, (pw, b0, b1), st = P["w"], P["top"], P["por"], P["step"]
    cover, left, right = book(0, b0 + 1, *P["bk"], sag=7, n=10)
    part("book")
    r.poly(cover, "$book")
    r.poly(left, "$cream")
    r.poly(right, "$cream")
    r.poly([(0, b0 - 4)] + right[1:4] + [(8, b0 - 5)], "$cream.shade", stroke="none")
    for s in (-1, 1):
        for y in (-17.5, -12.5):
            r.poly([(s * 9, b0 + y + 1), (s * 24, b0 + y - 1.6), (s * 24, b0 + y + 1.2), (s * 9, b0 + y + 3.8)],
                   "$cream.shade", stroke="none")
    part("body")
    r.poly(rect(-w, top, w, 0), "$walls")
    r.poly(rect(w - 6, top, w, -8), "$walls.shade", stroke="none")
    for s in (-1, 1):
        a, b = sorted((s * (pw - 4), s * (w + 4)))
        r.poly(rect(a, top + 2, b, top + 8), "$walls.shade", stroke="none") if s < 0 else r.poly(
            rect(a, top + 2, w, top + 8), "$walls.shade", stroke="none")
        r.poly(rect(a, top - 5, b, top + 3), "$book")
        a, b = sorted((s * (pw - 4), s * (w + 2)))
        r.poly(rect(a, -9, b, 0), "$stone")
    hw, y0, y1, rise = P["win"]
    for x in P["wins"]:
        r.poly(arch(x - hw - 2.8, x + hw + 2.8, y0 - 2.8, y1 + 3, rise + 1, n=12), "$cream")
        r.poly(arch(x - hw, x + hw, y0, y1, rise, n=12), "$glass")
        shelf(r, "professional", x, hw - .4, y1 - .3, 4, .92)
        r.poly(rect(x - hw, y1 - 23, x + hw, y1 - 20), "$cream", stroke="none")
    r.poly(rect(-pw + 1, b1, pw - 1, -st), "$stone")
    r.poly(rect(-pw + 1, b1, pw - 1, b1 + 5), "$stone.shade", stroke="none")
    dw, dh = P["door"]
    r.poly(rect(-dw - 2.8, -st - dh - 3, dw + 2.8, -st), "$cream")
    r.poly(rect(-dw, -st - dh, dw, -st), "$inside", stroke="none")
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(pid)
        a, b = sorted((s * dw, s * .3))
        r.poly(rect(a, -st - dh, b, -st), "$wood")
        r.poly(rect(a + 3, -st - dh + 6, b - 3, -st - 19), "$glass")
        r.poly(rect(a + 3, -st - 14, b - 3, -st - 5), "$wood.shade", stroke="none")
    part("porch")
    cr = P["cr"]
    for x in P["cols"]:
        r.poly([(x - cr - 2.4, b1), (x + cr + 2.4, b1), (x + cr + 2.4, b1 + 4), (x + cr, b1 + 6), (x + cr, -st - 5),
                (x + cr + 2.4, -st - 4), (x + cr + 2.4, -st), (x - cr - 2.4, -st), (x - cr - 2.4, -st - 4),
                (x - cr, -st - 5), (x - cr, b1 + 6), (x - cr - 2.4, b1 + 4)], "$cream")
        r.poly(rect(x + cr - 3.5, b1 + 6, x + cr - .3, -st - 5), "$cream.shade", stroke="none")
    r.poly(rect(-pw - 2, b0 + 4, pw + 2, b1), "$cream")
    r.poly(rect(-pw - 2, b1 - 3.2, pw + 2, b1), "$cream.shade", stroke="none")
    r.poly(rect(-pw - 5, b0, pw + 5, b0 + 5), "$cream")
    for i in (1, 0):
        r.poly(rect(-pw - 4 - 4 * (1 - i), -st * (i + 1) / 2, pw + 4 + 4 * (1 - i), -st * i / 2), "$cream")


COLOURS = {
    "rounded": {"walls": "#b5622f", "cream": "#fff3dc", "book": "#3d8bff",
                "glass": "#bfe3ff", "wood": "#7a4424", "inside": "#ffd98a", "red": "#e8443a", "gold": "#ffc83a",
                "line": "#4a230c"},
    "simple": {"walls": "#bd6c38", "cream": "#fff3dc", "book": "#3d8bff",
               "glass": "#bfe3ff", "wood": "#7f4a28", "inside": "#ffd98a", "red": "#e8443a", "gold": "#ffc83a",
               "line": "#733c17"},
    "professional": {"walls": "#9a5f40", "cream": "#f0e8d6", "book": "#3a6ea8",
                     "glass": "#a9cbe6", "wood": "#6b4128", "inside": "#eccb86", "red": "#b9463e", "gold": "#d9a63c",
                     "stone": "#bdb4a4", "line": "#432a1c"},
}
LIGHTS = {"rounded": {"glass": "#ffe98a", "walls": "#8f4a20", "cream": "#e8d9bd"},
          "simple": {"glass": "#ffe98a", "walls": "#95522a", "cream": "#e8d9bd"},
          "professional": {"glass": "#f6d978", "walls": "#764731", "cream": "#d6ccb8"}}
STATES = {"closed": {"door_l": {"scale_x": 1}, "door_r": {"scale_x": 1}},
          "open": {"door_l": {"scale_x": 0.18}, "door_r": {"scale_x": 0.18}}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a soft toy front with two fat columns", "simple": "crisp cut-card blocks and square columns",
        "professional": "real ratios, four columns under a cornice and tall framed windows"}
ABOUT = ("library from outside, street front: {look}; brown brick wings with a blue roof edge, full bookshelves "
         "behind tall arched windows, a cream column porch with steps, a big open book standing on top; wooden double "
         "doors (states closed / open); variant lights on (evening, warm windows); large scenery; inside: the room "
         "set library.")


def build(style: str):
    return finish(globals(), style)


if __name__ == "__main__":
    sys.exit(run("library_building", build))
