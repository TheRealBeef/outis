#!/usr/bin/env python3
"""Workshop building in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/workshop_building.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/workshop_building.py --style simple --save

A one-storey repair workshop: steel-blue walls under a low gable, a big yellow cog with a spanner over it, a wide
orange roller door that rolls up on a workbench and a wall of tools, a window, an oil drum outside. The room inside is
the interior set ``workshop``.
"""
from __future__ import annotations

import sys

from _building import Cut, cog, finish, rect, rpoly, spanner
from _fixture import run
from outis_anim import soft

META = dict(id="workshop_building", name="workshop", group="travel_places", subgroup="place-building", kind="place",
            template="object_rigid", drawn="side", main="walls",
            tags=["workshop", "garage", "repair", "tools", "building", "mechanic", "craft", "work"],
            aliases=["workshop", "garage", "repair shop", "car repair shop",
                     "workshop building", "workshop exterior"])
REAL_H = 750
SKELETON = {"body": (None, 0), "door": ("body", 1), "front": ("body", 2), "sign": ("body", 3), "drum": ("body", 4)}

# w = wall half width, top = eaves, peak = gable top, door = (left, right, height), win = window box,
# cog = (centre x, centre y, radius), drum = (centre x, half width, height), pipe = flue (left, right, top)
PROPS = {
    "rounded": {"w": 92, "top": -82, "peak": -122, "door": (-72, 24, 60), "win": (41, 78, -58, -28),
                "cog": (0, -106, 31), "drum": (101, 15, 36), "pipe": (54, 68, -128)},
    "simple": {"w": 92, "top": -82, "peak": -122, "door": (-72, 24, 60), "win": (41, 78, -58, -28),
               "cog": (0, -106, 31), "drum": (101, 15, 36), "pipe": (54, 68, -128)},
    "professional": {"w": 98, "top": -78, "peak": -116, "door": (-78, 24, 60), "win": (40, 84, -56, -28),
                     "cog": (0, -100, 24), "drum": (107, 10, 27), "pipe": (58, 68, -122)},
}


def joints(P):
    d0, d1, dh = P["door"]
    return {"body": (0, 0), "door": ((d0 + d1) / 2, -dh), "front": ((d0 + d1) / 2, -dh), "sign": P["cog"][:2],
            "drum": (P["drum"][0], 0)}


def gable(P, over, drop=0.0):
    w, k = P["w"] + over, (P["peak"] - P["top"]) / P["w"]
    return [(-w, P["top"] - k * over + drop), (0, P["peak"] + drop), (w, P["top"] - k * over + drop)]


def tools(r, style, d0, d1, dh):
    """The workbench and the tools on the wall, seen when the door is up."""
    kw = {"stroke": "none"}
    mid, soft_ = (d0 + d1) / 2, style == "rounded"
    r.poly(rect(d0, -dh, d1, 0), "$inside", **kw)

    def box(x0, y0, x1, y1, f, rad=2.5):
        r.rrect(x0, y0, x1 - x0, y1 - y0, rad, f, **kw) if soft_ else r.poly(rect(x0, y0, x1, y1), f, **kw)
    box(d0 + 9, -24, d1 - 9, -17, "$wood")
    for x in (d0 + 14, d1 - 21):
        box(x, -18, x + 7, 0, "$wood", 0)
    box(mid - 13, -14, mid + 13, 0, "$drum")
    box(mid - 13, -10, mid + 13, -4.4, "$cream", 0)
    r.poly(spanner(d0 + 21, -40, 24, 5.5, 0), "$cream", **kw)
    box(mid - 3, -49, mid + 3, -28, "$wood")
    box(mid - 10, -53, mid + 10, -45, "$cream")
    x = d1 - 34
    r.poly([(x, -50), (x + 9, -50), (x + 9, -47), (x + 24, -44), (x + 24, -40), (x, -38)], "$cream", **kw)


def draw_rounded(r, part, P):
    w, top = P["w"], P["top"]
    d0, d1, dh = P["door"]
    p0, p1, pt = P["pipe"]
    part("body")
    r.rrect(p0, pt, p1 - p0, 40, 4, "$roof")
    r.rrect(p0 - 4, pt - 4, p1 - p0 + 8, 10, 5, "$roof")
    rpoly(r, [(-w, 0), (-w, top)] + [(0, P["peak"] + 4)] + [(w, top), (w, 0)], "$walls", rad=9)
    g, h = gable(P, 9), gable(P, 9, 15)
    rpoly(r, g + h[::-1], "$roof", rad=6)
    tools(r, "rounded", d0, d1, dh)
    part("door")
    r.poly(rect(d0, -dh, d1, 0), "$door", stroke="none")
    for i in range(1, 5):
        y = -dh + i * dh / 5
        r.rrect(d0 + 4, y - 1.8, d1 - d0 - 8, 3.6, 1.8, "$door.shade", stroke="none")
    r.rrect((d0 + d1) / 2 - 11, -8, 22, 5.5, 2.7, "$cream", stroke="none")
    part("front")
    r.poly([(d0 - 6, -8), (d0 - 6, -dh - 7), (d1 + 6, -dh - 7), (d1 + 6, -8), (d1, -8), (d1, -dh), (d0, -dh), (d0, -8)],
           "$cream", stroke="none")
    a, b, y0, y1 = P["win"]
    r.rrect(a - 4.5, y0 - 4.5, b - a + 9, y1 - y0 + 9, 7, "$cream", stroke="none")
    for k in (0, 1):
        x = a + k * ((b - a) / 2 + 2)
        r.rrect(x, y0, (b - a) / 2 - 2, y1 - y0, 4, "$glass", stroke="none")
    cx, cy, rad = P["cog"]
    part("sign")
    r.poly(soft(cog(cx, cy, rad), 3, 160), "$gold", smooth=True)
    r.circle(cx, cy, rad * .5, "$walls", stroke="none")
    r.poly(soft(spanner(cx, cy, rad * 1.8, 8.5, 45), 1.6, 90), "$cream", stroke="none", smooth=True)
    x, hw, h = P["drum"]
    part("drum").rrect(x - hw, -h, hw * 2, h, 6, "$drum")
    for y in (-h * .7, -h * .36):
        r.rrect(x - hw + 3, y - 1.8, hw * 2 - 6, 3.6, 1.8, "$drum.shade", stroke="none")


def draw_simple(r, part, P):
    w, top = P["w"], P["top"]
    d0, d1, dh = P["door"]
    p0, p1, pt = P["pipe"]
    cut = Cut(r, (8, 0), (w + 6, top - 14))
    part("body")
    r.poly(rect(p0, pt, p1, top), "$roof")
    r.poly(rect(p0 - 4, pt - 4, p1 + 4, pt + 4), "$roof")
    r.poly([(-w, 0), (-w, top), (0, P["peak"] + 4), (w, top), (w, 0)], "$walls")
    cut([(-w, 0), (-w, top), (0, P["peak"] + 4), (w, top), (w, 0)], "$walls", lit=False)
    g, h = gable(P, 9), gable(P, 9, 14)
    r.poly(g + h[::-1], "$roof")
    r.poly([g[1], g[2], h[2], h[1]], "$roof.shade", stroke="none")
    tools(r, "simple", d0, d1, dh)
    part("door")
    door = rect(d0, -dh, d1, 0)
    r.poly(door, "$door", stroke="none")
    for i in range(1, 4):
        y = -dh + i * dh / 4 - 2
        r.poly(rect(d0, y - 2.9, d1, y + 2.9), "$door.shade", stroke="none")
    r.poly(rect((d0 + d1) / 2 - 11, -8, (d0 + d1) / 2 + 11, -2.2), "$cream", stroke="none")
    part("front")
    r.poly([(d0 - 6, 0), (d0 - 6, -dh - 7), (d1 + 6, -dh - 7), (d1 + 6, 0), (d1, 0), (d1, -dh), (d0, -dh), (d0, 0)],
           "$cream", stroke="none")
    a, b, y0, y1 = P["win"]
    r.poly(rect(a - 4.5, y0 - 4.5, b + 4.5, y1 + 4.5), "$cream", stroke="none")
    for k in (0, 1):
        x = a + k * ((b - a) / 2 + 2)
        x2 = x + (b - a) / 2 - 2
        r.poly(rect(x, y0, x2, y1), "$glass", stroke="none")
        r.poly([(x, y1), (x2, y1 - 15), (x2, y1)], "$glass.shade", stroke="none")
    cx, cy, rad = P["cog"]
    part("sign").poly(cog(cx, cy, rad), "$gold")
    Cut(r, (cx - 6, cy + rad), (cx + rad, cy - 8))(cog(cx, cy, rad), "$gold", lit=False)
    r.poly(cog(cx, cy, rad * .5, 4, 0)[::2], "$walls", stroke="none")
    r.poly(spanner(cx, cy, rad * 1.8, 8.5, 45), "$cream", stroke="none")
    x, hw, h = P["drum"]
    part("drum").poly(rect(x - hw, -h, x + hw, 0), "$drum")
    r.poly([(x - 2, 0), (x + hw, -h * .6), (x + hw, 0)], "$drum.shade", stroke="none")
    for y in (-h * .72, -h * .4):
        r.poly(rect(x - hw, y - 2.8, x + hw, y + 2.8), "$cream", stroke="none")


def draw_professional(r, part, P):
    w, top = P["w"], P["top"]
    d0, d1, dh = P["door"]
    p0, p1, pt = P["pipe"]
    part("body")
    r.poly(rect(p0, pt, p1, top), "$roof")
    r.poly(rect(p1 - 3.4, pt, p1, top), "$roof.shade", stroke="none")
    r.poly([(p0 - 3, pt), ((p0 + p1) / 2, pt - 6), (p1 + 3, pt)], "$roof")
    wall = [(-w, 0), (-w, top), (0, P["peak"]), (w, top), (w, 0)]
    r.poly(wall, "$walls")
    r.poly(gable(P, 0, 6) + gable(P, 0, 13)[::-1], "$walls.shade", stroke="none")
    r.poly(rect(w - 6, top + 10, w, -6), "$walls.shade", stroke="none")
    for i in range(1, 4):
        y = -14 - i * 13
        r.poly(rect(34, y, w - 6, y + 2.8), "$walls.shade", stroke="none")
    r.poly(rect(-w - 2, -6, w + 2, 0), "$roof")
    g, h = gable(P, 6), gable(P, 6, 8)
    r.poly(g + h[::-1], "$roof")
    r.poly([(g[0][0], g[0][1] + .5), (g[1][0], g[1][1] + .5), (0, g[1][1] + 3.5), (g[0][0], g[0][1] + 3.5)],
           "$roof.light", stroke="none")
    tools(r, "professional", d0, d1, dh)
    part("door").poly(rect(d0, -dh, d1, 0), "$door")
    for i in range(1, 8):
        y = -dh + i * dh / 8
        r.poly(rect(d0, y - 1.4, d1, y + 1.4), "$door.shade", stroke="none")
    r.poly(rect((d0 + d1) / 2 - 8, -5.5, (d0 + d1) / 2 + 8, -2.5), "$cream", stroke="none")
    part("front")
    r.poly([(d0 - 4, 0), (d0 - 4, -dh - 7), (d1 + 4, -dh - 7), (d1 + 4, 0), (d1, 0), (d1, -dh), (d0, -dh), (d0, 0)],
           "$cream")
    r.poly(rect(d0, -dh - 3, d1, -dh), "$cream.shade", stroke="none")
    a, b, y0, y1 = P["win"]
    r.poly(rect(a - 3, y0 - 3, b + 3, y1 + 3), "$cream")
    r.poly(rect(a, y0, b, y1), "$glass")
    for k in (1, 2):
        x = a + k * (b - a) / 3
        r.poly(rect(x - 1.5, y0, x + 1.5, y1), "$cream", stroke="none")
    r.poly(rect(a, (y0 + y1) / 2 - 1.5, b, (y0 + y1) / 2 + 1.5), "$cream", stroke="none")
    r.poly([(a + 2.5, y0 + 10), (a + 8, y0 + 2.5), (a + 11.5, y0 + 2.5), (a + 2.5, y0 + 13)], "#ffffff", stroke="none")
    cx, cy, rad = P["cog"]
    part("sign").poly(cog(cx, cy, rad, 10, .2), "$gold")
    r.circle(cx, cy, rad * .52, "$walls")
    r.poly(spanner(cx, cy, rad * 1.8, 6, 45), "$cream")
    x, hw, h = P["drum"]
    part("drum").rrect(x - hw, -h, hw * 2, h, 2, "$drum")
    r.poly(rect(x + hw - 5, -h + 1, x + hw - .5, -.5), "$drum.shade", stroke="none")
    r.poly(rect(x - hw + 2.4, -h + 3, x - hw + 5.4, -h * .4), "$drum.light", stroke="none")
    for y in (-h * .7, -h * .36):
        r.poly(rect(x - hw, y - 1.4, x + hw, y + 1.4), "$drum.shade", stroke="none")


COLOURS = {
    "rounded": {"walls": "#4a90e2", "roof": "#6b7a90", "cream": "#fff3dc", "door": "#ff8a2e", "gold": "#ffd23f",
                "glass": "#bfe3ff", "wood": "#b06a34", "inside": "#4a4f5a", "drum": "#e8443a", "line": "#143058"},
    "simple": {"walls": "#5a95d9", "roof": "#74829a", "cream": "#fff3dc", "door": "#ff9a2e", "gold": "#ffd23f",
               "glass": "#bfe3ff", "wood": "#b8733c", "inside": "#4a4f5a", "drum": "#e8443a", "line": "#28507f"},
    "professional": {"walls": "#5b80aa", "roof": "#6c747f", "cream": "#ece6d8", "door": "#cf8142", "gold": "#e2b843",
                     "glass": "#a9cbe6", "wood": "#8a5a38", "inside": "#4a4f55", "drum": "#b9463e",
                     "line": "#25384f"},
}
LIGHTS = {"rounded": {"glass": "#ffe98a", "inside": "#d9a24a", "walls": "#3570b8", "cream": "#e8d9bd"},
          "simple": {"glass": "#ffe98a", "inside": "#d9a24a", "walls": "#4274b0", "cream": "#e8d9bd"},
          "professional": {"glass": "#f6d978", "inside": "#b98d45", "walls": "#446284", "cream": "#d6ccb8"}}
STATES = {"closed": {"door": {"scale_y": 1}}, "open": {"door": {"scale_y": 0.14}}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a soft toy shed with a chunky cog", "simple": "crisp cut-card blocks and one straight shade cut",
        "professional": "real ratios, a slatted roller door, a gridded window and boarded walls"}
ABOUT = ("workshop (repair shop, garage) from outside, street front: {look}; steel-blue walls under a low grey gable, "
         "a yellow cog and spanner sign, a wide orange roller door (states closed / open: it rolls up and shows the "
         "workbench and the tools on the wall), a window, a red oil drum; variant lights on (evening, warm window and "
         "inside); large scenery; inside: the room set workshop.")


def build(style: str):
    return finish(globals(), style)


if __name__ == "__main__":
    sys.exit(run("workshop_building", build))
