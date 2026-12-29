#!/usr/bin/env python3
"""Convenience store in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: walls, fascia, roof sign, the shop seen through the doorway), the two sliding
  door leaves, front (the shop windows, in front of the leaves so an open leaf slides behind them), text (no drawing:
  the free band of the fascia where a scene writes the shop's name);
- ``PROPS``: proportions per style;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states closed / open + the lights-on variant.

    python scripts/dev/assets/items/convenience_store.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/convenience_store.py --style simple --save

A low, wide shop front: green fascia with a white and an orange stripe, a "24" sign on the flat roof, big windows
with shelves of goods, glass sliding doors in the middle. Rounded = one soft toy hull, fat pill goods, flat; simple =
crisp cut-card blocks, one straight-chord shade; professional = real ratios, parapet cap, door frames, soffit shade
and gloss streaks on the glass.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from _digits import block_digits, number_strokes  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402
from outis_anim import Rig, bounds, in_px, shade_split, soft  # noqa: E402

META = dict(id="convenience_store", name="convenience store", emoji="1F3EA", group="travel_places",
            subgroup="place-building", kind="place", template="object_rigid", drawn="side", main="fascia", tier=2,
            tags=["convenience store", "shop", "store", "corner shop", "mini market", "building", "city", "shopping"],
            aliases=["corner shop", "corner store", "mini market", "24-hour shop"])
REAL_H = 600
GLYPHS = {"2": [[(0.04, 0.24), (0.2, 0.05), (0.5, 0.0), (0.8, 0.05), (0.94, 0.26), (0.84, 0.46), (0.04, 1.0), (1.0, 1.0)]],
          "4": [[(0.76, 1.0), (0.76, 0.0), (0.0, 0.7), (1.0, 0.7)]]}

SKELETON = {"body": (None, 0), "door_l": ("body", 1), "door_r": ("body", 1), "front": ("body", 2),
            "text": ("body", 3)}

# w = wall half width, over = fascia overhang, fas = fascia (top, bottom), sign = roof sign (half width, top),
# door = (doorway half width, height), win = window (inner x, outer x, top, bottom), base = base panel height
PROPS = {
    "rounded": {"w": 92, "over": 9, "fas": (-104, -66), "sign": (33, -146), "door": (25, 58),
                "win": (32, 84, -58, -17), "base": 11},
    "simple": {"w": 94, "over": 8, "fas": (-102, -66), "sign": (32, -142), "door": (24, 57),
               "win": (31, 87, -58, -16), "base": 11},
    "professional": {"w": 102, "over": 5, "fas": (-98, -66), "sign": (27, -132), "door": (23, 56),
                     "win": (29, 97, -58, -11), "base": 7},
}


def joints(P):
    half, h = P["door"]
    top, bot = P["fas"]
    return {"body": (0, 0), "door_l": (-half / 2, -h / 2), "door_r": (half / 2, -h / 2), "front": (0, -h / 2),
            "text": (0, top + (bot - top) * 0.3)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def draw_rounded(r, J, P):
    w, ov, (ft, fb), (sw, st) = P["w"], P["over"], P["fas"], P["sign"]
    half, dh = P["door"]
    x0, x1, wt, wb = P["win"]
    part(r, J, "body")
    r.poly(soft([(-sw, st), (sw, st), (sw, ft + 12), (-sw, ft + 12)], 13, 48), "$fascia", smooth=True)
    r.poly(soft([(-w, fb - 12), (w, fb - 12), (w, 0), (-w, 0)], [4, 4, 11, 11], 60), "$wall", smooth=True)
    r.poly(soft([(-w - ov, ft), (w + ov, ft), (w + ov, fb), (-w - ov, fb)], 15, 72), "$fascia", smooth=True)
    r.rrect(-sw + 6, st + 6, sw * 2 - 12, ft - st - 9, 9, "$wall", stroke="none")
    for s in number_strokes(0, (st + ft) / 2 + 1.5, 18, "24", gap=0.5, aspect=0.66, glyphs=GLYPHS):
        r.line(s, "$stripe", 5.6, smooth=False)
    r.rrect(-w - ov + 5, fb - 15, (w + ov - 5) * 2, 6, 3, "$wall", stroke="none")
    r.rrect(-w - ov + 8, fb - 9, (w + ov - 8) * 2, 6, 3, "$stripe", stroke="none")
    r.rrect(-half, -dh, half * 2, dh, 6, "$inside", stroke="none")
    r.rrect(-14, -44, 28, 5, 2.5, "$frame", stroke="none")
    for x, c in ((-8, "$red"), (0, "$fascia"), (8, "$stripe")):
        r.capsule([x, -52], [x, -46], 3.2, 3.2, c, stroke="none")
    r.rrect(-17, -24, 34, 22, 6, "$stripe", stroke="none")
    r.rrect(-19, -28, 38, 7, 3.5, "$wall", stroke="none")
    for side, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        a = -half if side < 0 else 0
        r.rrect(a, -dh, half, dh, 0, "$frame", stroke="none")
        r.rrect(a + (4.5 if side < 0 else 2.7), -dh + 5, half - 7.2, dh - 11, 5, "$glass", stroke="none")
    part(r, J, "front")
    for side in (-1, 1):
        a, b = sorted((side * half, side * (w - 6)))
        r.rrect(a, -dh - 1, b - a, dh - 7, 0, "$wall", stroke="none")
        a, b = sorted((side * half, side * (w - 12)))
        r.rrect(a, -10, b - a, 10, 0, "$wall", stroke="none")
        a, b = sorted((side * half, side * (w - 2)))
        r.rrect(a, -P["base"] - 2, b - a, P["base"], 5, "$fascia", stroke="none")
        a, b = sorted((side * x0, side * x1))
        r.rrect(a, wt, b - a, wb - wt, 8, "$inside", stroke="none")
        for y in (wt + 19, wb - 4):
            r.rrect(a + 3, y - 1, b - a - 6, 5, 2.5, "$frame", stroke="none")
        c = (a + b) / 2
        top, low = (("$red", "$stripe", "$red"), ("$fascia", "$blue", "$fascia"))[::side]
        for dx, f in zip((-15, 0, 15), top):
            r.capsule([c + dx, wt + 9], [c + dx, wt + 14], 5, 5, f, stroke="none")
        for dx, f in zip((-15, 0, 15), low):
            r.circle(c + dx, wb - 11, 6, f, stroke="none")


def draw_simple(r, J, P):
    w, ov, (ft, fb), (sw, st) = P["w"], P["over"], P["fas"], P["sign"]
    half, dh = P["door"]
    x0, x1, wt, wb = P["win"]

    def shaded(pts, fill, a, b, **kw):
        lit, dark = shade_split(pts, a, b, least=5)
        r.poly(pts, fill, **kw)
        if dark:
            r.poly(dark, f"{fill}.shade", stroke="none")

    part(r, J, "body")
    shaded(rect(-sw, st, sw, ft + 2), "$fascia", (sw - 16, ft + 2), (sw, st + 8))
    shaded(rect(-w, fb - 2, w, 0), "$wall", (w - 30, 0), (w, fb - 2))
    shaded(rect(-w - ov, ft, w + ov, fb), "$fascia", (w - 34, fb), (w + ov, ft))
    r.poly(rect(-sw + 6, st + 6, sw - 6, ft - 4), "$wall", stroke="none")
    for q in block_digits(0, (st + ft) / 2 + 1, 23, 5.6, "24", gap=0.24, aspect=0.72):
        r.poly(q, "$stripe", stroke="none")
    r.poly(rect(-w - ov + 1, fb - 15, w + ov - 1, fb - 9), "$wall", stroke="none")
    r.poly(rect(-w - ov + 1, fb - 9, w + ov - 1, fb - 2.5), "$stripe", stroke="none")
    r.poly(rect(-half, -dh, half, 0), "$inside", stroke="none")
    r.poly(rect(-15, -43, 15, -37), "$frame", stroke="none")
    for x, c in ((-7, "$red"), (7, "$fascia")):
        r.poly(rect(x - 4, -53, x + 4, -43), c, stroke="none")
    r.poly(rect(-16, -22, 16, 0), "$stripe", stroke="none")
    r.poly(rect(-19, -27, 19, -21), "$wall", stroke="none")
    for side, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        a = -half if side < 0 else 0
        r.poly(rect(a, -dh, a + half, 0), "$frame", stroke="none")
        gx0, gx1, gy0, gy1 = a + 4, a + half - 4, -dh + 5, -6
        r.poly(rect(gx0, gy0, gx1, gy1), "$glass", stroke="none")
        r.poly([(gx0, gy1), (gx1, gy1 - 22), (gx1, gy1)], "$glass.shade", stroke="none")
    part(r, J, "front")
    for side in (-1, 1):
        a, b = sorted((side * half, side * (w - 6)))
        r.poly(rect(a, -dh - 1, b, 0), "$wall", stroke="none")
        a, b = sorted((side * half, side * (w - 1)))
        r.poly(rect(a, -P["base"], b, -1), "$fascia" if side < 0 else "$fascia.shade", stroke="none")
        a, b = sorted((side * x0, side * x1))
        r.poly(rect(a, wt, b, wb), "$inside", stroke="none")
        r.poly(rect(a, wt + 17, b, wt + 23), "$frame", stroke="none")
        top, low = (("$red", "$stripe", "$red"), ("$fascia", "$blue", "$fascia"))[::side]
        c = (a + b) / 2
        for dx, f in zip((-17, 0, 17), top):
            r.poly([(c + dx - 5, wt + 17), (c + dx - 5, wt + 9), (c + dx - 2.8, wt + 5), (c + dx + 2.8, wt + 5),
                    (c + dx + 5, wt + 9), (c + dx + 5, wt + 17)], f, stroke="none")
        for dx, f in zip((-17, 0, 17), low):
            r.poly(rect(c + dx - 7, wb - 13, c + dx + 7, wb), f, stroke="none")


def draw_professional(r, J, P):
    w, ov, (ft, fb), (sw, st) = P["w"], P["over"], P["fas"], P["sign"]
    half, dh = P["door"]
    x0, x1, wt, wb = P["win"]
    part(r, J, "body")
    for x in (-sw + 7, sw - 7):
        r.poly(rect(x - 2, ft - 7, x + 2, ft + 1), "$frame")
    r.rrect(-sw, st, sw * 2, ft - st - 4, 3, "$fascia")
    r.poly(rect(sw - 3.5, st + 3, sw - 0.4, ft - 5.5), "$fascia.shade", stroke="none")
    r.rrect(-sw + 5, st + 4.5, sw * 2 - 10, ft - st - 13, 1.5, "$wall")
    for s in number_strokes(0, (st + ft) / 2 - 2, 14, "24", gap=0.3, glyphs=GLYPHS):
        r.line(s, "$stripe", 3.4, smooth=False)
    r.poly(rect(-w, fb - 2, w, 0), "$wall")
    r.poly(rect(-w, fb, w, fb + 5), "$wall.shade", stroke="none")
    r.poly(rect(w - 4, fb, w, -1), "$wall.shade", stroke="none")
    r.rrect(-w - ov, ft, (w + ov) * 2, fb - ft, 1.5, "$fascia")
    r.poly(rect(-w - ov + 2, ft + 3, 20, ft + 6), "$fascia.light", stroke="none")
    r.poly(rect(-w - ov, fb - 13, w + ov, fb - 8.5), "$wall")
    r.poly(rect(-w - ov, fb - 8.5, w + ov, fb - 4), "$stripe")
    r.poly(rect(-w - ov + 0.4, fb - 4, w + ov - 0.4, fb - 0.4), "$fascia.shade", stroke="none")
    r.poly(rect(-half, -dh, half, 0), "$inside")
    r.poly(rect(-15, -36, 15, -33), "$frame.shade", stroke="none")
    for x, c in ((-9, "$red"), (0, "$blue"), (9, "$fascia")):
        r.poly(rect(x - 3, -46, x + 3, -36), c, stroke="none")
    r.poly(rect(-14, -20, 14, -3), "$stripe")
    r.poly(rect(-16, -23.5, 16, -20), "$wall")
    for side, pid in ((-1, "door_l"), (1, "door_r")):
        part(r, J, pid)
        a = -half if side < 0 else 0
        r.poly(rect(a, -dh, a + half, -1), "$frame")
        r.poly(rect(a + 2.6, -dh + 3, a + half - 2.6, -6), "$glass")
        r.poly([(a + 5, -30), (a + 13, -dh + 6), (a + 17, -dh + 6), (a + 5, -23)], "#ffffff", stroke="none")
        r.poly(rect(a + 2.6, -27, a + half - 2.6, -24), "$stripe", stroke="none")
    part(r, J, "front")
    for side in (-1, 1):
        a, b = sorted((side * half, side * (w - 5)))
        r.poly(rect(a, -dh - 1, b, 0), "$wall", stroke="none")
        a, b = sorted((side * half, side * (w - 0.5)))
        r.poly(rect(a, -P["base"], b, 0), "$fascia", stroke="none")
        a, b = sorted((side * x0, side * x1))
        r.poly(rect(a, wt, b, wb), "$frame")
        r.poly(rect(a + 3, wt + 3, b - 3, wb - 3), "$inside")
        lines = (("$red", "$stripe", "$blue", "$blue"), ("$fascia", "$fascia", "$red", "$stripe"))
        for y, row in zip((wt + 22, wb - 3), lines):
            for k, (c, x) in enumerate(zip(row[::side], (11, 24, 44, 57))):
                gx = a + x
                tall = (k < 2) == (y == wt + 22)
                r.poly([(gx - 3.6, y), (gx - 3.6, y - 9), (gx - 1.8, y - 14), (gx + 1.8, y - 14), (gx + 3.6, y - 9),
                        (gx + 3.6, y)] if tall else rect(gx - 5, y - 10, gx + 5, y), c, stroke="none")
        r.poly(rect(a + 3, wt + 22, b - 3, wt + 25), "$frame.shade", stroke="none")
        r.poly(rect((a + b) / 2 - 1.5, wt + 3, (a + b) / 2 + 1.5, wb - 3), "$frame", stroke="none")
        r.poly(rect(a + 3, wt + 3, b - 3, wt + 6), "$inside.shade", stroke="none")


COLOURS = {
    "rounded": {"fascia": "#2fb457", "wall": "#fff8ea", "stripe": "#ff7a2e", "inside": "#d9eefb", "glass": "#7cc4ff",
                "frame": "#aab6c4", "red": "#e8443a", "blue": "#3d8bff", "line": "#1a4a26"},
    "simple": {"fascia": "#4cbc5c", "wall": "#fff3dc", "stripe": "#ff9a2e", "inside": "#d9eefb", "glass": "#6fb4ff",
               "frame": "#9aa3ad", "red": "#e8443a", "blue": "#3d8bff", "line": "#2a6b37"},
    "professional": {"fascia": "#4e9a58", "wall": "#f1ede2", "stripe": "#d9843a", "inside": "#dbe7ee",
                     "glass": "#9cc3e2", "frame": "#c4cad1", "red": "#c94a3f", "blue": "#3a7cc4", "line": "#234a2a"},
}
LIGHTS = {
    "rounded": {"inside": "#ffe27a", "glass": "#ffd23f"},
    "simple": {"inside": "#ffe27a", "glass": "#ffd23f"},
    "professional": {"inside": "#f3dc93", "glass": "#e2b843"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a soft toy shop with pill and ball goods in round-cornered windows",
        "simple": "crisp cut-card blocks, boxes and bottles on the shelves, one straight shade cut",
        "professional": "real ratios, framed windows, a sign on posts and gloss on the door glass"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Convenience store", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    part(r, J, "text")
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), -1)})
    r.view("side", {})
    slide = P["door"][0]
    r.state("closed", {"door_l": {"x": 0}, "door_r": {"x": 0}})
    r.state("open", {"door_l": {"x": in_px(-slide)}, "door_r": {"x": in_px(slide)}})
    r.variant("lights", "on", colours=LIGHTS[style])
    box = (round((P["w"] - 6) * 2), round((P["fas"][1] - P["fas"][0]) * 0.42))
    r.data["description"] = (f"{style.capitalize()} convenience store (corner shop), front: {LOOK[style]}; green "
                             "fascia with a white and an orange stripe, a 24 sign on the flat roof, shelves of goods "
                             "in the windows, glass sliding doors (states closed / open: the leaves slide behind the "
                             "windows and show the counter); variant lights on (warm interior); part text = the free "
                             f"green band for the shop's name ({box[0]} x {box[1]} rig px); large scenery.")
    return r


if __name__ == "__main__":
    sys.exit(run("convenience_store", build))
