#!/usr/bin/env python3
"""Cafe building in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/cafe_building.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/cafe_building.py --style simple --save

A small teal corner cafe: a round board with a steaming cup on the roof edge, a red and white awning over the shop
window and the door, one table under a parasol outside. The room inside is the interior set ``cafe``.
"""
from __future__ import annotations

import sys

from _building import Cut, cup, finish, ngon, rect, rpoly, stripes
from _fixture import run

META = dict(id="cafe_building", name="cafe", group="travel_places", subgroup="place-building", kind="place",
            template="object_rigid", drawn="side", main="walls",
            tags=["cafe", "coffee shop", "coffee", "building", "shop", "city", "street", "breakfast", "terrace"],
            aliases=["cafe", "coffee shop", "coffee house", "tea room", "tearoom", "cafe building",
                     "cafe exterior"])
REAL_H = 700
SKELETON = {"sign": ("body", -1), "body": (None, 0), "door": ("body", 1), "awning": ("body", 2),
            "table": ("body", 3)}

# wall = (left, right, top), sign = (centre y, radius), aw = awning (top, front edge), win = window box,
# door = (left, right, height), tab = table (centre x, half width, top y), sun = parasol (half width, top, edge y)
PROPS = {
    "rounded": {"wall": (-50, 92, -96), "sign": (-121, 28), "aw": (-74, -57), "win": (-39, 30, -50, -16),
                "door": (43, 79, 46), "tab": (-93, 20, -21), "sun": (30, -77, -56)},
    "simple": {"wall": (-50, 92, -96), "sign": (-121, 28), "aw": (-74, -56), "win": (-40, 31, -49, -15),
               "door": (43, 79, 46), "tab": (-93, 19, -21), "sun": (30, -77, -56)},
    "professional": {"wall": (-52, 96, -96), "sign": (-122, 23), "aw": (-71, -56), "win": (-42, 36, -52, -14),
                     "door": (50, 80, 46), "tab": (-96, 12, -18), "sun": (30, -70, -54)},
}


def joints(P):
    x0, x1, top = P["wall"]
    return {"body": (0, 0), "sign": ((x0 + x1) / 2, top), "door": (P["door"][1], -P["door"][2] / 2),
            "awning": ((x0 + x1) / 2, P["aw"][0]), "table": (P["tab"][0], 0)}


def draw_rounded(r, part, P):
    x0, x1, top = P["wall"]
    mid = (x0 + x1) / 2
    cy, rad = P["sign"]
    part("sign").circle(mid, cy, rad, "$board")
    cup(r, "rounded", mid + 1.5, cy + 1, 18.5, "$cream")
    part("body")
    rpoly(r, rect(x0, top + 4, x1, 0), "$walls", rad=8)
    rpoly(r, rect(x0 - 6, top - 5, x1 + 6, top + 9), "$cream", rad=6)
    a, b, y0, y1 = P["win"]
    r.rrect(a - 4, y0 - 6, b - a + 8, y1 - y0 + 10, 7, "$cream", stroke="none")
    r.rrect(a, y0 - 3, b - a, y1 - y0 + 3, 5, "$glass", stroke="none")
    r.rrect(a + 3, y1 - 9, b - a - 6, 9, 3, "$board", stroke="none")
    for k, x in enumerate((a + 17, (a + b) / 2, b - 17)):
        r.rrect(x - 5, y1 - 16, 10, 8, 3.5, ("$red", "$cream", "$red")[k], stroke="none")
    d0, d1, dh = P["door"]
    r.rrect(d0 - 4, -dh - 4, d1 - d0 + 8, dh + 4, 4, "$cream", stroke="none")
    r.poly(rect(d0, -dh, d1, 0), "$inside", stroke="none")
    part("door").rrect(d0, -dh, d1 - d0, dh, 3, "$wood", stroke="none")
    r.rrect(d0 + 7, -dh + 14, d1 - d0 - 14, 17, 5, "$glass", stroke="none")
    r.circle(d0 + 7, -11, 2.8, "$cream", stroke="none")
    part("awning")
    y0, y1 = P["aw"]
    n = 7
    rpoly(r, [(x0 - 1, y0), (x1 + 1, y0), (x1 + 8, y1 + 3), (x0 - 8, y1 + 3)], "$red", rad=5)
    for i, q in enumerate(stripes(x0 - 1, x1 + 1, y0, y1, n, 7)):
        f = "$cream" if i % 2 else "$red"
        if i % 2:
            r.poly(q, f, stroke="none")
        r.circle((q[2][0] + q[3][0]) / 2, y1, (q[2][0] - q[3][0]) / 2, f, stroke="none")
    cx, tw, ty = P["tab"]
    sw, s0, s1 = P["sun"]
    part("table")
    r.capsule([cx, s1], [cx, -4], 3.4, 3.4, "$wood")
    r.rrect(cx - 10, -6, 20, 6, 3, "$wood")
    r.rrect(cx - tw, ty - 4, tw * 2, 8, 4, "$cream")
    r.path(f"M {cx - sw} {s1} Q {cx - sw * .72} {s0} {cx} {s0} Q {cx + sw * .72} {s0} {cx + sw} {s1} Z", "$red")
    r.path(f"M {cx - sw * .36} {s1} Q {cx - sw * .26} {s0 + 4} {cx} {s0 + 1} Q {cx + sw * .26} {s0 + 4} "
           f"{cx + sw * .36} {s1} Z", "$cream", stroke="none")


def draw_simple(r, part, P):
    x0, x1, top = P["wall"]
    mid = (x0 + x1) / 2
    cut = Cut(r, (20, 0), (x1 + 6, -92))
    cy, rad = P["sign"]
    part("sign").poly(ngon(mid, cy, rad, n=10), "$board")
    Cut(r, (mid - 4, cy + rad), (mid + rad, cy - 5))(ngon(mid, cy, rad, n=10), "$board", lit=False)
    cup(r, "simple", mid + 1.5, cy + 1, 19, "$cream")
    part("body")
    r.poly(rect(x0, top + 4, x1, 0), "$walls")
    cut(rect(x0, top + 4, x1, 0), "$walls", lit=False)
    r.poly(rect(x0 - 6, top - 4, x1 + 6, top + 8), "$cream")
    a, b, y0, y1 = P["win"]
    r.poly(rect(a - 4, y0 - 5, b + 4, y1 + 4), "$cream", stroke="none")
    cut(rect(a, y0, b, y1), "$glass")
    r.poly(rect(a, y1 - 9, b, y1), "$board", stroke="none")
    for k, x in enumerate((a + 16, (a + b) / 2, b - 16)):
        r.poly([(x - 6, y1 - 17), (x + 6, y1 - 17), (x + 4, y1 - 9), (x - 4, y1 - 9)],
               ("$red", "$cream", "$red")[k], stroke="none")
    d0, d1, dh = P["door"]
    r.poly(rect(d0 - 4, -dh - 4, d1 + 4, 0), "$cream", stroke="none")
    r.poly(rect(d0, -dh, d1, 0), "$inside", stroke="none")
    part("door")
    cut(rect(d0, -dh, d1, 0), "$wood")
    r.poly(rect(d0 + 7, -dh + 13, d1 - 7, -dh + 30), "$glass", stroke="none")
    r.poly(rect(d0 + 4, -14, d0 + 10, -8), "$cream", stroke="none")
    part("awning")
    y0, y1 = P["aw"]
    r.poly([(x0 - 1, y0), (x1 + 1, y0), (x1 + 8, y1 + 1), (x0 - 8, y1 + 1)], "$red")
    for i, q in enumerate(stripes(x0 - 1, x1 + 1, y0, y1, 7, 7, 7)):
        r.poly(q, "$cream" if i % 2 else "$red", stroke="none")
    cx, tw, ty = P["tab"]
    sw, s0, s1 = P["sun"]
    part("table")
    r.poly(rect(cx - 3.2, s1 - 4, cx + 3.2, -3), "$wood")
    r.poly(rect(cx - 10, -6, cx + 10, 0), "$wood")
    r.poly(rect(cx - tw, ty - 4, cx + tw, ty + 3), "$cream")
    r.poly([(cx - sw, s1), (cx - 4, s0), (cx + 4, s0), (cx + sw, s1)], "$red")
    r.poly([(cx + sw * .36, s1), (cx + 2, s0), (cx + 4, s0), (cx + sw, s1)], "$red.shade", stroke="none")
    r.poly([(cx - sw * .36, s1), (cx - 2, s0), (cx + 2, s0), (cx + sw * .36, s1)], "$cream", stroke="none")


def draw_professional(r, part, P):
    x0, x1, top = P["wall"]
    mid = (x0 + x1) / 2
    cy, rad = P["sign"]
    part("sign")
    for x in (mid - 10, mid + 10):
        r.poly(rect(x - 1.6, cy, x + 1.6, top), "$wood")
    r.circle(mid, cy, rad, "$cream")
    r.circle(mid, cy, rad - 3, "$board")
    cup(r, "professional", mid + 1.2, cy + 1.5, 15.5, "$cream")
    part("body")
    r.poly(rect(x0, top, x1, 0), "$walls")
    r.poly(rect(x1 - 6, top + 6, x1, -6), "$walls.shade", stroke="none")
    r.poly(rect(x0, top + 4, x1, top + 10), "$walls.shade", stroke="none")
    r.poly(rect(x0 - 4, top - 4, x1 + 4, top + 4), "$cream")
    r.poly(rect(x0 - 2, -6, x1 + 2, 0), "$walls.shade")
    a, b, y0, y1 = P["win"]
    r.poly(rect(a - 3, y0 - 3, b + 3, y1 + 3), "$cream")
    r.poly(rect(a, y0, b, y1), "$glass")
    r.poly(rect(a, y1 - 9, b, y1), "$board", stroke="none")
    r.poly(rect(a, y1 - 12, b, y1 - 9), "$cream", stroke="none")
    for k, x in enumerate((a + 13, a + 39, b - 13)):
        r.poly([(x - 4.5, y1 - 18), (x + 4.5, y1 - 18), (x + 3, y1 - 11), (x - 3, y1 - 11)],
               ("$red", "$cream", "$red")[k], stroke="none")
    for x in (a + 26, a + 52):
        r.poly(rect(x - 1.5, y0, x + 1.5, y1), "$cream", stroke="none")
    r.poly([(a + 4, y0 + 18), (a + 14, y0 + 7), (a + 18, y0 + 7), (a + 4, y0 + 22.5)], "#ffffff", stroke="none")
    d0, d1, dh = P["door"]
    r.poly(rect(d0 - 3, -dh - 3, d1 + 3, 0), "$cream")
    r.poly(rect(d0, -dh, d1, 0), "$inside", stroke="none")
    part("door").poly(rect(d0, -dh, d1, -1), "$wood")
    r.poly(rect(d0 + 4.5, -dh + 8, d1 - 4.5, -17), "$glass")
    r.poly(rect(d0 + 5, -12.5, d1 - 5, -5), "$wood.shade", stroke="none")
    r.poly(rect(d0 + .8, -22, d0 + 3.8, -14), "$cream", stroke="none")
    part("awning")
    y0, y1 = P["aw"]
    r.poly([(x0 + 1, y0), (x1 - 1, y0), (x1 + 6, y1), (x1 + 6, y1 + 5), (x0 - 6, y1 + 5), (x0 - 6, y1)], "$red")
    for i, q in enumerate(stripes(x0 + 1, x1 - 1, y0, y1, 13, 7)):
        if i % 2:
            r.poly(q[:2] + [q[2], (q[2][0], y1 + 5), (q[3][0], y1 + 5), q[3]], "$cream", stroke="none")
    r.poly(rect(x0 - 5.6, y1 + 1.6, x1 + 5.6, y1 + 4.6), "$red.shade", stroke="none")
    cx, tw, ty = P["tab"]
    sw, s0, s1 = P["sun"]
    part("table")
    r.poly(rect(cx - 1.5, s0 - 4, cx + 1.5, -2), "$wood")
    r.poly(rect(cx - 7, -3, cx + 7, 0), "$wood")
    r.poly(rect(cx - tw, ty - 3, cx + tw, ty), "$cream")
    r.poly([(cx - sw, s1), (cx, s0), (cx + sw, s1), (cx + sw, s1 + 4), (cx - sw, s1 + 4)], "$red")
    r.poly([(cx + sw * .5, s1), (cx, s0), (cx + sw, s1), (cx + sw, s1 + 4), (cx + sw * .5, s1 + 4)], "$red.shade",
           stroke="none")
    for u, v in ((-.6, -.2), (.2, .6)):
        r.poly([(cx + sw * u, s1 + 4), (cx + sw * u, s1), (cx, s0), (cx + sw * v, s1), (cx + sw * v, s1 + 4)],
               "$cream", stroke="none")
    for s in (-1, 1):
        x = cx + s * 21
        r.poly([(x - s * 6, -10), (x + s * 4, -10), (x + s * 6, -25), (x + s * 8.6, -25), (x + s * 6.5, -8), (x + s * 7.5, 0),
                (x + s * 5, 0), (x + s * 4, -7), (x - s * 3, -7), (x - s * 4.5, 0), (x - s * 7, 0)], "$wood")


COLOURS = {
    "rounded": {"walls": "#2fbfa0", "cream": "#fff3dc", "red": "#e8443a", "board": "#8a4b22", "wood": "#b06a34",
                "glass": "#bfe3ff", "inside": "#ffd98a", "line": "#0e4a3c"},
    "simple": {"walls": "#3cbf9f", "cream": "#fff3dc", "red": "#e8443a", "board": "#8f5228", "wood": "#b8733c",
               "glass": "#bfe3ff", "inside": "#ffd98a", "line": "#1c6b58"},
    "professional": {"walls": "#3f9c8c", "cream": "#f4ecd9", "red": "#c94a3f", "board": "#6b4128", "wood": "#8a5a38",
                     "glass": "#a9cbe6", "inside": "#eccb86", "line": "#1f4a40"},
}
LIGHTS = {"rounded": {"glass": "#ffe27a", "walls": "#209479"}, "simple": {"glass": "#ffe27a", "walls": "#2a967c"},
          "professional": {"glass": "#f3d67c", "walls": "#397868"}}
STATES = {"closed": {"door": {"scale_x": 1}}, "open": {"door": {"scale_x": 0.2}}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a soft toy shop with a scalloped awning", "simple": "crisp cut-card blocks and a pointed awning",
        "professional": "real ratios, a framed shop window, a bracket sign and two chairs at the table"}
ABOUT = ("cafe (coffee shop) from outside, street front: {look}; teal walls, a round sign with a steaming cup on the "
         "roof edge, a red and white striped awning, cups in the window, a table under a parasol; wooden door (states "
         "closed / open); variant lights on (dusk, warm windows); large scenery; inside: the room set cafe.")


def build(style: str):
    return finish(globals(), style)


if __name__ == "__main__":
    sys.exit(run("cafe_building", build))
