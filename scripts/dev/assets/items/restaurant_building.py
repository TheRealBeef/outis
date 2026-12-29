#!/usr/bin/env python3
"""Restaurant building in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/restaurant_building.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/restaurant_building.py --style simple --save

A dining house: wine-red walls, a tall tiled roof with a chimney, a big plate sign with a fork and a knife, arched
windows lit warm behind curtains, double doors under a small porch roof between two lanterns, a menu board on a stand
at the right corner, a clipped bush at the left. The room inside is the interior set ``restaurant``.
"""
from __future__ import annotations

import sys

from _building import Cut, arch, finish, fork, knife, ngon, rect, rpoly
from _fixture import run
from outis_anim import crescent, soft

META = dict(id="restaurant_building", name="restaurant", group="travel_places", subgroup="place-building",
            kind="place", template="object_rigid", drawn="side", main="walls",
            tags=["restaurant", "dining", "dinner", "eating out", "building", "city", "street", "menu"],
            aliases=["restaurant", "dining house", "eatery", "bistro", "diner", "trattoria", "brasserie", "restaurant building",
                     "restaurant exterior"])
REAL_H = 900
SKELETON = {"chimney": ("body", -2), "sign": ("body", 1), "body": (None, 0), "door_l": ("body", 1),
            "door_r": ("body", 1), "porch": ("body", 2), "bush": ("body", 3), "menu": ("body", 4)}

# w = wall half width, top = eaves, ridge = (roof top, its half width), sign = (centre y, radius), wins = window
# centres, win = (half width, top, bottom, arch rise), door = (half width, height), menu = (centre x, half width,
# height), bush = (centre x, radius), chim = chimney (left, right, top)
PROPS = {
    "rounded": {"w": 88, "top": -78, "ridge": (-128, 62), "sign": (-113, 31), "wins": (-55, 55),
                "win": (18, -62, -18, 14), "door": (18, 43), "menu": (99, 16, 42), "bush": (-90, 16),
                "chim": (44, 64, -148)},
    "simple": {"w": 88, "top": -78, "ridge": (-126, 62), "sign": (-113, 31), "wins": (-55, 55),
               "win": (18, -62, -18, 12), "door": (18, 43), "menu": (99, 15, 42), "bush": (-90, 17),
               "chim": (44, 63, -146)},
    "professional": {"w": 94, "top": -76, "ridge": (-122, 74), "sign": (-110, 25), "wins": (-70, -41, 41, 70),
                     "win": (10.5, -61, -20, 9), "door": (15, 41), "menu": (105, 11, 33), "bush": (-98, 11),
                     "chim": (50, 64, -140)},
}


def joints(P):
    hw, dh = P["door"]
    return {"body": (0, 0), "chimney": (P["chim"][0], P["top"]), "sign": (0, P["sign"][0]), "door_l": (-hw, -dh / 2),
            "door_r": (hw, -dh / 2), "porch": (0, -dh), "bush": (P["bush"][0], 0), "menu": (P["menu"][0], 0)}


def cutlery(r, cy, h, w, fill, dx, wide=1.0):
    r.poly(fork(-dx, cy - h / 2, cy + h / 2, w * wide), fill, stroke="none")
    r.poly(knife(dx, cy - h / 2, cy + h / 2, w), fill, stroke="none")


def draw_rounded(r, part, P):
    w, top, (ry, rw), (sy, rad) = P["w"], P["top"], P["ridge"], P["sign"]
    c0, c1, ct = P["chim"]
    part("chimney").rrect(c0, ct, c1 - c0, 50, 5, "$walls")
    r.rrect(c0 - 4, ct - 3, c1 - c0 + 8, 11, 5, "$cream")
    part("body")
    rpoly(r, rect(-w, top - 4, w, 0), "$walls", rad=8)
    rpoly(r, [(-w - 10, top + 6), (-rw, ry), (rw, ry), (w + 10, top + 6)], "$roof", rad=10)
    r.rrect(-w - 5, top - 1, (w + 5) * 2, 6, 3, "$roof.shade", stroke="none")
    hw, y0, y1, rise = P["win"]
    for x in P["wins"]:
        r.poly(soft(arch(x - hw - 4, x + hw + 4, y0 - 4, y1 + 4, rise + 2), 3, 48), "$cream", smooth=True,
               stroke="none")
        r.poly(soft(arch(x - hw, x + hw, y0, y1, rise), 3, 48), "$glass", smooth=True, stroke="none")
        for s in (-1, 1):
            r.path(f"M {x + s * 1} {y0 + 1} Q {x + s * hw} {y0 + 2} {x + s * hw} {y0 + rise} L {x + s * hw} {y1 - 9} "
                   f"Q {x + s * (hw - 9)} {y1 - 15} {x + s * 1} {y0 + 1} Z", "$curtain", stroke="none")
    dw, dh = P["door"]
    r.poly(rect(-dw - 4, -dh, dw + 4, 0), "$cream", stroke="none")
    r.poly(rect(-dw, -dh, dw, 0), "$glass", stroke="none")
    part("sign").circle(0, sy, rad, "$cream")
    r.circle(0, sy, rad - 6, "$plate", stroke="none")
    cutlery(r, sy, 37, 15, "$walls", 9)
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(pid)
        a, b = sorted((s * dw, s * 1))
        r.rrect(a, -dh, b - a, dh, 2, "$wood", stroke="none")
        r.rrect(a + 4.5, -dh + 11, b - a - 9, 16, 4, "$glass", stroke="none")
    part("porch")
    rpoly(r, [(-dw - 11, -dh + 3), (-9, -dh - 16), (9, -dh - 16), (dw + 11, -dh + 3)], "$roof", rad=5, stroke="none")
    bx, br = P["bush"]
    part("bush")
    rpoly(r, [(bx - 11, -17), (bx + 11, -17), (bx + 8, 0), (bx - 8, 0)], "$wood", rad=4)
    r.circle(bx, -27, br, "$leaf")
    mx, mw, mh = P["menu"]
    part("menu")
    r.capsule([mx - mw + 5, -9], [mx - mw + 3, -3], 3.4, 3.4, "$wood")
    r.capsule([mx + mw - 5, -9], [mx + mw - 3, -3], 3.4, 3.4, "$wood")
    r.rrect(mx - mw, -mh, mw * 2, mh - 7, 6, "$wood")
    r.rrect(mx - mw + 5, -mh + 5, mw * 2 - 10, mh - 17, 3, "$board", stroke="none")
    for i, k in enumerate((7, 7, 5)):
        r.rrect(mx - 7.5, -mh + 8.5 + i * 7, k * 2.1, 3.6, 1.8, "$plate", stroke="none")


def draw_simple(r, part, P):
    w, top, (ry, rw), (sy, rad) = P["w"], P["top"], P["ridge"], P["sign"]
    cut = Cut(r, (14, 0), (w + 6, top - 8))
    c0, c1, ct = P["chim"]
    part("chimney").poly(rect(c0, ct, c1, top), "$walls")
    r.poly(rect((c0 + c1) / 2 + 2, ct, c1, top), "$walls.shade", stroke="none")
    r.poly(rect(c0 - 4, ct - 3, c1 + 4, ct + 6), "$cream")
    part("body")
    r.poly(rect(-w, top - 4, w, 0), "$walls")
    cut(rect(-w, top - 4, w, 0), "$walls", lit=False)
    roof = [(-w - 9, top + 5), (-rw, ry), (rw, ry), (w + 9, top + 5)]
    r.poly(roof, "$roof")
    Cut(r, (24, top + 5), (rw + 2, ry))(roof, "$roof", lit=False)
    hw, y0, y1, rise = P["win"]
    for x in P["wins"]:
        r.poly(arch(x - hw - 4, x + hw + 4, y0 - 4, y1 + 4, rise, n=4), "$cream", stroke="none")
        r.poly(arch(x - hw, x + hw, y0, y1, rise, n=4), "$glass", stroke="none")
        for s in (-1, 1):
            r.poly([(x + s * 1, y0), (x + s * hw * .7, y0 + 3.5), (x + s * hw, y0 + rise), (x + s * hw, y1 - 9),
                    (x + s * (hw - 7), y1 - 15)], "$curtain", stroke="none")
    dw, dh = P["door"]
    r.poly(rect(-dw - 4, -dh, dw + 4, 0), "$cream", stroke="none")
    r.poly(rect(-dw, -dh, dw, 0), "$glass", stroke="none")
    part("sign").poly(ngon(0, sy, rad, n=12), "$cream")
    r.poly(ngon(0, sy, rad - 6, n=12), "$plate", stroke="none")
    cutlery(r, sy, 38, 15, "$walls", 9)
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(pid)
        a, b = sorted((s * dw, s * 1))
        r.poly(rect(a, -dh, b, 0), "$wood" if s < 0 else "$wood.shade", stroke="none")
        r.poly(rect(a + 4.5, -dh + 11, b - 4.5, -dh + 28), "$glass", stroke="none")
    part("porch")
    pts = [(-dw - 10, -dh + 3), (0, -dh - 17), (dw + 10, -dh + 3)]
    r.poly(pts, "$roof", stroke="none")
    r.poly([(0, -dh - 17), (dw + 10, -dh + 3), (6, -dh + 3)], "$roof.shade", stroke="none")
    bx, br = P["bush"]
    part("bush")
    r.poly([(bx - 11, -16), (bx + 11, -16), (bx + 8, 0), (bx - 8, 0)], "$wood")
    ball = ngon(bx, -27, br, n=9)
    r.poly(ball, "$leaf")
    Cut(r, (bx - 3, -10), (bx + br, -33))(ball, "$leaf", lit=False)
    mx, mw, mh = P["menu"]
    part("menu")
    r.poly([(mx - mw, -mh), (mx + mw, -mh), (mx + mw + 2, 0), (mx + mw - 5, 0), (mx + mw - 6, -9),
            (mx - mw + 6, -9), (mx - mw + 5, 0), (mx - mw - 2, 0)], "$wood")
    r.poly(rect(mx - mw + 5, -mh + 5, mx + mw - 5, -14), "$board", stroke="none")
    for i, k in enumerate((14, 9)):
        r.poly(rect(mx - 7, -mh + 8 + i * 9, mx - 7 + k, -mh + 13.7 + i * 9), "$plate", stroke="none")


def draw_professional(r, part, P):
    w, top, (ry, rw), (sy, rad) = P["w"], P["top"], P["ridge"], P["sign"]
    c0, c1, ct = P["chim"]
    part("chimney").poly(rect(c0, ct, c1, top), "$walls")
    r.poly(rect(c1 - 4.5, ct, c1, top), "$walls.shade", stroke="none")
    r.poly(rect(c0 - 2.5, ct - 3, c1 + 2.5, ct + 3), "$cream")
    part("body")
    r.poly(rect(-w, top, w, 0), "$walls")
    r.poly(rect(w - 6, top, w, -6), "$walls.shade", stroke="none")
    r.poly(rect(-w, top, w, top + 8), "$walls.shade", stroke="none")
    r.poly([(-w - 7, top + 1), (-rw, ry), (rw, ry), (w + 7, top + 1)], "$roof")
    r.poly(rect(-rw, ry, rw, ry + 4), "$roof.light", stroke="none")
    for i in (1, 2):
        y = ry + 4 + i * 13
        k = rw + (w + 7 - rw) * (y - ry) / (top + 1 - ry)
        r.poly(rect(-k + 1, y, k - 1, y + 3), "$roof.shade", stroke="none")
    r.poly(rect(-w - 8, top - 2, w + 8, top + 3), "$cream")
    r.poly(rect(-w - 2, -6, w + 2, 0), "$cream.shade")
    hw, y0, y1, rise = P["win"]
    for x in P["wins"]:
        r.poly(arch(x - hw - 3, x + hw + 3, y0 - 3, y1 + 3, rise + 1, n=12), "$cream")
        r.poly(arch(x - hw, x + hw, y0, y1, rise, n=12), "$glass")
        r.poly([(x - hw, y0 + rise), (x - hw * .7, y0 + 3), (x, y0), (x - 2, y0 + 12), (x - hw + 3.4, y1 - 13),
                (x - hw + 3.4, y1), (x - hw, y1)], "$curtain", stroke="none")
        r.poly([(x + hw, y0 + rise), (x + hw * .7, y0 + 3), (x, y0), (x + 2, y0 + 12), (x + hw - 3.4, y1 - 13),
                (x + hw - 3.4, y1), (x + hw, y1)], "$curtain", stroke="none")
    dw, dh = P["door"]
    r.poly(rect(-dw - 3.5, -dh - 3, dw + 3.5, 0), "$cream")
    r.poly(rect(-dw, -dh, dw, 0), "$glass", stroke="none")
    for s in (-1, 1):
        r.poly([(s * 23 - 2.6, -39), (s * 23 + 2.6, -39), (s * 23 + 1.8, -30), (s * 23 - 1.8, -30)], "$glass")
    part("sign").circle(0, sy, rad, "$cream")
    r.circle(0, sy, rad - 4.5, "$plate")
    r.poly(crescent(0, sy, rad - 5.5, rad - 5.5, 0, 90, 3), "$plate.shade", stroke="none")
    cutlery(r, sy, 31, 12.5, "$walls", 7.5)
    for s, pid in ((-1, "door_l"), (1, "door_r")):
        part(pid)
        a, b = sorted((s * dw, s * .3))
        r.poly(rect(a, -dh, b, -2), "$wood")
        r.poly(rect(a + 3.5, -dh + 7, b - 3.5, -17), "$glass")
        r.poly(rect(a + 3.5, -12.5, b - 3.5, -6), "$wood.shade", stroke="none")
    part("porch")
    r.poly([(-dw - 9, -dh + 1), (-dw + 3, -dh - 11), (dw - 3, -dh - 11), (dw + 9, -dh + 1)], "$roof")
    r.poly(rect(-dw - 8, -dh - 2, dw + 8, -dh + 1), "$roof.shade", stroke="none")
    bx, br = P["bush"]
    part("bush")
    r.poly(rect(bx - 1.6, -20, bx + 1.6, -8), "$wood")
    r.poly([(bx - 7.5, -11), (bx + 7.5, -11), (bx + 5.5, 0), (bx - 5.5, 0)], "$cream.shade")
    r.circle(bx, -26, br, "$leaf")
    r.poly(crescent(bx, -26, br - 1, br - 1, -20, 110, 4), "$leaf.shade", stroke="none")
    mx, mw, mh = P["menu"]
    part("menu")
    r.poly([(mx - mw, -mh), (mx + mw, -mh), (mx + mw + 1.5, 0), (mx + mw - 2.5, 0), (mx + mw - 3.2, -6),
            (mx - mw + 3.2, -6), (mx - mw + 2.5, 0), (mx - mw - 1.5, 0)], "$wood")
    r.poly(rect(mx - mw + 3, -mh + 3, mx + mw - 3, -9), "$board")
    for i, k in enumerate((11, 11, 7)):
        r.poly(rect(mx - 5.5, -mh + 6 + i * 5.2, mx - 5.5 + k, -mh + 8.8 + i * 5.2), "$plate", stroke="none")


COLOURS = {
    "rounded": {"walls": "#d8343f", "roof": "#8a4b2a", "cream": "#fff3dc", "plate": "#ffffff", "glass": "#ffd76a",
                "curtain": "#ff9a4a", "wood": "#a8642f", "leaf": "#5cc46a", "board": "#555a63",
                "line": "#5a1418"},
    "simple": {"walls": "#d63f45", "roof": "#93552f", "cream": "#fff3dc", "plate": "#ffffff", "glass": "#ffd76a",
               "curtain": "#ff9a4a", "wood": "#b06a34", "leaf": "#5cc46a", "board": "#555a63",
               "line": "#7d1f26"},
    "professional": {"walls": "#a83a3e", "roof": "#70503c", "cream": "#f4ecd9", "plate": "#fbfaf6", "glass": "#efcb74",
                     "curtain": "#c97842", "wood": "#7d4f30", "leaf": "#4e9a58",
                     "board": "#5a5f66", "line": "#4a1c1e"},
}
LIGHTS = {"rounded": {"glass": "#fff08a", "walls": "#a8242f", "roof": "#6b381e", "cream": "#e8d9bd"},
          "simple": {"glass": "#fff08a", "walls": "#a82f36", "roof": "#724023", "cream": "#e8d9bd"},
          "professional": {"glass": "#fff0a0", "walls": "#7f2c30", "roof": "#573d2e", "cream": "#d9cfba"}}
STATES = {"closed": {"door_l": {"scale_x": 1}, "door_r": {"scale_x": 1}},
          "open": {"door_l": {"scale_x": 0.18}, "door_r": {"scale_x": 0.18}}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a soft toy house with a big round plate", "simple": "crisp cut-card blocks and a faceted plate",
        "professional": "real ratios, four arched windows, a tiled roof and lanterns by the door"}
ABOUT = ("restaurant (dining house) from outside, street front: {look}; wine-red walls, a brown tiled roof with a "
         "chimney, a plate sign with a fork and a knife, curtained windows with warm light, a menu board on a stand, "
         "a clipped bush; double doors (states closed / open); variant lights on (evening, brighter windows); large "
         "scenery; inside: the room set restaurant.")


def build(style: str):
    return finish(globals(), style)


if __name__ == "__main__":
    sys.exit(run("restaurant_building", build))
