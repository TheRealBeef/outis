#!/usr/bin/env python3
"""A single long-stemmed rose in rounded / simple / professional from one shared structure
(Manual/Agent/Guides/Making assets prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style).
States: open (plain), bud (bloom closed), wilted (head droops); colour variants red (default) / pink / white
/ yellow. No own ground ellipse: library plants cast the style's shadow.

    python scripts/dev/assets/items/rose.py                        # every style: check sheets
    python scripts/dev/assets/items/rose.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the stem. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, even  # noqa: E402

META = dict(id="rose", name="rose", emoji="1F339", group="animals_nature", subgroup="plant-flower", tier=1,
            tags=["rose", "flower", "plant", "nature", "love", "valentine", "romance", "garden"], kind="plant",
            template="plant", size_cm=45, drawn="side", main="petal",
            aliases=["red rose", "long-stemmed rose", "garden rose"])

SKELETON = {
    "stem_1": (None, 0, None), "leaf": ("stem_1", 1, 0.15), "stem_2": ("stem_1", 0, 0.1),
    "leaf_2": ("stem_2", -1, 0.18), "bloom": ("stem_2", 2, 0.2),
}
STD = {"stem_1": "stem_1", "stem_2": "stem_2", "leaf": "leaf", "bloom": "bloom"}

PROPS = {
    "rounded": {"by": 104, "bw": 30, "bh": 56, "sw": 10, "st": 8, "bx": 3, "sj": 56, "ll": 36, "lw": 21},
    "simple": {"by": 112, "bw": 27, "bh": 52, "sw": 8, "st": 6.5, "bx": 3, "sj": 60, "ll": 34, "lw": 18},
    "professional": {"by": 128, "bw": 22, "bh": 42, "sw": 4.6, "st": 3.4, "bx": 4, "sj": 66, "ll": 30, "lw": 14},
}


def joints(P):
    by, sj = P["by"], P["sj"]
    return {"stem_1": (0, 0), "stem_2": (P["bx"] * 0.3, -sj), "leaf": (0.5, -sj * 0.55),
            "leaf_2": (P["bx"] * 0.55, -(sj + (by - sj) * 0.45)), "bloom": (P["bx"], -by)}


def part(r, J, pid):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag)


def polar(cx, cy, rr, deg):
    a = math.radians(deg)
    return (round(cx + rr * math.cos(a), 2), round(cy + rr * math.sin(a), 2))


def _leaf(at, length, width, deg, tip=0.5, teeth=0, k=10):
    """Lance leaf from its root at `at`, `length` long at `deg` (0 = right, -90 = up); `teeth` > 0 serrates the
    edges (saw teeth that deep, px). Returns (outline, lower half) point lists (lower = the side below the
    midrib: the shade half)."""
    x0, y0 = at
    a = math.radians(deg)
    ux, uy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    sides = {}
    for side in (1, -1):
        pts = []
        for j in range(k + 1):
            t = j / k
            w = width / 2 * math.sin(math.pi * min(1.0, t ** 0.85)) * (1 - tip * t ** 3)
            if teeth and 0 < j < k and j % 2 == 0:
                w += teeth
            pts.append((round(x0 + ux * length * t + nx * w * side, 2), round(y0 + uy * length * t + ny * w * side, 2)))
        sides[side] = pts
    out = sides[1] + list(reversed(sides[-1][1:-1]))
    mid = [(round(x0 + ux * length * j / k, 2), round(y0 + uy * length * j / k, 2)) for j in range(k + 1)]
    lower = sides[1] + list(reversed(mid[1:-1]))
    return out, lower


def bloom_rounded(r, bx, by, P, colour="$petal"):
    bw, bh = P["bw"], P["bh"]
    r.circle(bx - bw * 0.5, by - bh * 0.72, bw * 0.46, "$petal.shade")
    r.circle(bx + bw * 0.52, by - bh * 0.7, bw * 0.44, "$petal.shade")
    r.ellipse(bx, by - bh * 0.42, bw * 0.98, bh * 0.44, colour)
    r.circle(bx, by - bh * 0.78, bw * 0.48, colour)
    r.ellipse(bx - bw * 0.42, by - bh * 0.44, bw * 0.6, bh * 0.4, colour, rotate=-12)
    r.ellipse(bx + bw * 0.44, by - bh * 0.44, bw * 0.6, bh * 0.4, colour, rotate=12)
    r.poly(crescent(bx, by - bh * 0.78, bw * 0.46, bw * 0.46, 20, 160, bw * 0.16), "$petal.shade", smooth=True,
           stroke="none")
    r.poly(crescent(bx, by - bh * 0.8, bw * 0.3, bw * 0.28, 200, 380, bw * 0.13), "$petal.shade", smooth=True,
           stroke="none")
    r.poly(crescent(bx, by - bh * 0.42, bw * 0.86, bh * 0.36, -5, 110, bw * 0.2), "$petal.shade", smooth=True,
           stroke="none")


def sepals_rounded(r, bx, by, P):
    bw = P["bw"]
    r.poly(even(_leaf((bx - 4, by - 4), bw * 0.95, bw * 0.42, 150, tip=0.3)[0], 2.5), "$leaf", smooth=True)
    r.poly(even(_leaf((bx + 4, by - 4), bw * 0.95, bw * 0.42, 30, tip=0.3)[0], 2.5), "$leaf", smooth=True)


def draw_rounded(r, J, P):
    (x2, y2), (bx, by) = J["stem_2"], J["bloom"]
    sw, st = P["sw"] / 2, P["st"] / 2
    part(r, J, "stem_1").capsule([0, -sw], [x2, y2 - 4], sw, st + 0.6, "$leaf")
    part(r, J, "leaf").poly(even(_leaf(J["leaf"], P["ll"], P["lw"], -32, tip=0.4)[0], 3), "$leaf", smooth=True)
    part(r, J, "stem_2").capsule([x2, y2 + 4], [bx, by + 4], st + 0.6, st, "$leaf")
    part(r, J, "leaf_2").poly(even(_leaf(J["leaf_2"], P["ll"] * 0.86, P["lw"] * 0.9, -150, tip=0.4)[0], 3),
                              "$leaf.shade", smooth=True)
    part(r, J, "bloom")
    sepals_rounded(r, bx, by, P)
    bloom_rounded(r, bx, by, P)
    r.draw("bud")
    sepals_rounded(r, bx, by, P)
    bw = P["bw"]
    r.ellipse(bx, by - bw * 0.95, bw * 0.52, bw * 0.92, "$petal")
    r.ellipse(bx + bw * 0.16, by - bw * 0.7, bw * 0.4, bw * 0.62, "$petal.shade", rotate=8, stroke="none")
    r.poly(even(_leaf((bx - 2, by - 4), bw * 0.95, bw * 0.4, -112, tip=0.6)[0], 2.5), "$leaf", smooth=True)
    r.poly(even(_leaf((bx + 2, by - 4), bw * 0.95, bw * 0.4, -68, tip=0.6)[0], 2.5), "$leaf", smooth=True)
    r.draw()


def kite(at, length, width, deg):
    x0, y0 = at
    return [polar(x0, y0, 0, 0), polar(x0, y0, length * 0.42, deg - math.degrees(math.atan2(width / 2, length * 0.42))),
            polar(x0, y0, length, deg), polar(x0, y0, length * 0.42, deg + math.degrees(math.atan2(width / 2, length * 0.42)))]


def bloom_simple(r, bx, by, P):
    bw, bh = P["bw"], P["bh"]
    r.poly([(bx - bw * 0.98, by - bh * 0.5), (bx - bw * 0.9, by - bh * 0.84), (bx - bw * 0.55, by - bh * 0.98),
            (bx - bw * 0.15, by - bh * 0.9), (bx - bw * 0.15, by - bh * 0.6)], "$petal.shade")
    r.poly([(bx + bw * 0.15, by - bh * 0.6), (bx + bw * 0.15, by - bh * 0.92), (bx + bw * 0.55, by - bh * 1.0),
            (bx + bw * 0.9, by - bh * 0.86), (bx + bw * 0.98, by - bh * 0.5)], "$petal.shade")
    bud = [polar(bx, by - bh * 0.78, bw * 0.44, 60 * i) for i in range(6)]
    r.poly(bud, "$petal")
    r.poly([(bx - bw * 0.3, by - bh * 0.86), (bx + bw * 0.22, by - bh * 0.92), (bx + bw * 0.3, by - bh * 0.8),
            (bx - bw * 0.04, by - bh * 0.76)], "$petal.shade", stroke="none")
    cup = [(bx - bw * 0.3, by), (bx + bw * 0.3, by), (bx + bw * 0.78, by - bh * 0.18), (bx + bw * 1.0, by - bh * 0.42),
           (bx + bw * 1.06, by - bh * 0.66), (bx + bw * 0.7, by - bh * 0.6), (bx + bw * 0.32, by - bh * 0.66),
           (bx, by - bh * 0.56), (bx - bw * 0.32, by - bh * 0.66), (bx - bw * 0.7, by - bh * 0.6),
           (bx - bw * 1.06, by - bh * 0.66), (bx - bw * 1.0, by - bh * 0.42), (bx - bw * 0.78, by - bh * 0.18)]
    r.poly(cup, "$petal")
    _, dark = chord_split(cup, (bx - bw * 0.1, by + 2), (bx + bw * 1.1, by - bh * 0.56), least=6)
    if dark:
        r.poly(dark, "$petal.shade", stroke="none")
    r.poly([(bx, by - bh * 0.56), (bx + bw * 0.12, by - bh * 0.3), (bx + bw * 0.02, by - bh * 0.12),
            (bx - bw * 0.06, by - bh * 0.34)], "$petal.shade", stroke="none")


def sepals_simple(r, bx, by, P):
    bw = P["bw"]
    r.poly(kite((bx - 2, by - 3), bw * 0.8, bw * 0.34, 155), "$leaf")
    r.poly(kite((bx + 2, by - 3), bw * 0.8, bw * 0.34, 25), "$leaf")


def draw_simple(r, J, P):
    (x2, y2), (bx, by) = J["stem_2"], J["bloom"]
    sw, st = P["sw"] / 2, P["st"] / 2
    ym = y2 * 0.45
    part(r, J, "stem_1").poly([[-sw, 0], [-sw * 0.95, ym + 4], [-sw - 6, ym - 2], [-sw * 0.9, ym - 4],
                               [x2 - st - 0.6, y2 - 10], [x2 + st + 0.6, y2 - 10], [sw * 0.9, ym * 1.5 + 4],
                               [sw + 6, ym * 1.5 - 2], [sw * 0.95, ym * 1.5 - 4], [sw, 0]], "$leaf")
    leaf = kite(J["leaf"], P["ll"], P["lw"], -30)
    part(r, J, "leaf").poly(leaf, "$leaf")
    _, dk = chord_split(leaf, J["leaf"], polar(*J["leaf"], P["ll"], -30), least=4)
    if dk:
        r.poly(dk, "$leaf.shade", stroke="none")
    part(r, J, "stem_2").poly(even([[x2 - st - 0.6, y2 + 10], [bx - st, by + 2], [bx + st, by + 2],
                                    [x2 + st + 0.6, y2 + 10]], 3), "$leaf")
    part(r, J, "leaf_2").poly(kite(J["leaf_2"], P["ll"] * 0.85, P["lw"] * 0.9, -150), "$leaf.shade")
    part(r, J, "bloom")
    sepals_simple(r, bx, by, P)
    bloom_simple(r, bx, by, P)
    r.draw("bud")
    bw = P["bw"]
    bud = [(bx - bw * 0.3, by), (bx + bw * 0.3, by), (bx + bw * 0.5, by - bw * 0.8), (bx + bw * 0.28, by - bw * 1.5),
           (bx, by - bw * 1.85), (bx - bw * 0.28, by - bw * 1.5), (bx - bw * 0.5, by - bw * 0.8)]
    r.poly(bud, "$petal")
    _, dark = chord_split(bud, (bx - bw * 0.1, by + 2), (bx + bw * 0.6, by - bw * 1.4), least=4)
    if dark:
        r.poly(dark, "$petal.shade", stroke="none")
    r.poly(kite((bx - 1, by - 2), bw * 1.05, bw * 0.4, -115), "$leaf")
    r.poly(kite((bx + 1, by - 2), bw * 1.05, bw * 0.4, -65), "$leaf")
    r.draw()


def bloom_professional(r, bx, by, P):
    bw, bh = P["bw"], P["bh"]
    r.path(f"M{bx - bw * 0.9:.1f},{by - bh * 0.5:.1f} C{bx - bw * 1.15:.1f},{by - bh * 0.95:.1f} "
           f"{bx - bw * 0.45:.1f},{by - bh * 1.08:.1f} {bx - bw * 0.05:.1f},{by - bh * 0.92:.1f} "
           f"C{bx + bw * 0.35:.1f},{by - bh * 1.1:.1f} {bx + bw * 1.15:.1f},{by - bh * 1.0:.1f} "
           f"{bx + bw * 0.92:.1f},{by - bh * 0.5:.1f} Z", "$petal.shade")
    r.path(f"M{bx - bw * 0.55:.1f},{by - bh * 0.6:.1f} C{bx - bw * 0.6:.1f},{by - bh * 0.98:.1f} "
           f"{bx + bw * 0.5:.1f},{by - bh * 1.0:.1f} {bx + bw * 0.55:.1f},{by - bh * 0.62:.1f} Z", "$petal")
    r.path(f"M{bx - bw * 0.3:.1f},{by - bh * 0.8:.1f} C{bx - bw * 0.1:.1f},{by - bh * 0.95:.1f} "
           f"{bx + bw * 0.4:.1f},{by - bh * 0.9:.1f} {bx + bw * 0.3:.1f},{by - bh * 0.72:.1f} "
           f"C{bx + bw * 0.2:.1f},{by - bh * 0.82:.1f} {bx - bw * 0.05:.1f},{by - bh * 0.86:.1f} "
           f"{bx - bw * 0.3:.1f},{by - bh * 0.8:.1f} Z", "$petal.shade", stroke="none")
    r.path(f"M{bx - bw * 0.35:.1f},{by:.1f} C{bx - bw * 0.95:.1f},{by - bh * 0.15:.1f} "
           f"{bx - bw * 1.05:.1f},{by - bh * 0.55:.1f} {bx - bw * 0.88:.1f},{by - bh * 0.72:.1f} "
           f"C{bx - bw * 0.6:.1f},{by - bh * 0.6:.1f} {bx - bw * 0.3:.1f},{by - bh * 0.58:.1f} "
           f"{bx + bw * 0.05:.1f},{by - bh * 0.66:.1f} "
           f"C{bx + bw * 0.4:.1f},{by - bh * 0.56:.1f} {bx + bw * 0.7:.1f},{by - bh * 0.62:.1f} "
           f"{bx + bw * 0.9:.1f},{by - bh * 0.74:.1f} "
           f"C{bx + bw * 1.08:.1f},{by - bh * 0.5:.1f} {bx + bw * 0.9:.1f},{by - bh * 0.15:.1f} "
           f"{bx + bw * 0.35:.1f},{by:.1f} Z", "$petal")
    r.path(f"M{bx + bw * 0.05:.1f},{by - bh * 0.64:.1f} C{bx + bw * 0.28:.1f},{by - bh * 0.4:.1f} "
           f"{bx + bw * 0.22:.1f},{by - bh * 0.18:.1f} {bx + bw * 0.08:.1f},{by - bh * 0.04:.1f} "
           f"C{bx + bw * 0.14:.1f},{by - bh * 0.22:.1f} {bx + bw * 0.16:.1f},{by - bh * 0.42:.1f} "
           f"{bx + bw * 0.05:.1f},{by - bh * 0.64:.1f} Z", "$petal.shade", stroke="none")
    r.poly(crescent(bx, by - bh * 0.36, bw * 0.84, bh * 0.32, -15, 95, bw * 0.24), "$petal.shade", smooth=True,
           stroke="none")
    r.ellipse(bx - bw * 0.48, by - bh * 0.45, bw * 0.3, bh * 0.07, "$petal.light", rotate=-58, stroke="none")


def sepals_professional(r, bx, by, P):
    bw = P["bw"]
    for deg, d in ((150, -1), (35, 1), (100, 0)):
        out, low = _leaf((bx + d * 2, by - 3), bw * (0.75 if d else 0.55), bw * 0.24, deg, tip=0.85)
        r.poly(out, "$leaf", smooth=True)


def draw_professional(r, J, P):
    (x2, y2), (bx, by) = J["stem_2"], J["bloom"]
    sw, st = P["sw"] / 2, P["st"] / 2
    ym = y2 * 0.42
    part(r, J, "stem_1").poly([[-sw, 0], [-sw * 0.92, ym + 3], [-sw - 5, ym - 3], [-sw * 0.85, ym - 3],
                               [x2 - st - 0.4, y2 - 12], [x2 + st + 0.4, y2 - 12], [sw * 0.85, ym * 1.6 + 3],
                               [sw + 5, ym * 1.6 - 4], [sw * 0.9, ym * 1.6 - 3], [sw, 0]], "$leaf")
    lx, ly = J["leaf"]
    part(r, J, "leaf").poly([[lx - 1, ly + 2], [lx + 9, ly - 5], [lx + 9, ly - 3], [lx, ly + 3]], "$leaf")
    out, low = _leaf((lx + 7, ly - 4), P["ll"], P["lw"], -28, tip=0.7, teeth=1.6, k=12)
    r.poly(out, "$leaf")
    r.poly(low, "$leaf.shade", stroke="none")
    part(r, J, "stem_2").poly(even([[x2 - st - 0.4, y2 + 12], [x2 - st * 0.9, (y2 + by) / 2], [bx - st * 0.8, by + 2],
                                    [bx + st * 0.8, by + 2], [x2 + st * 0.9, (y2 + by) / 2], [x2 + st + 0.4, y2 + 12]],
                                   3), "$leaf")
    l2x, l2y = J["leaf_2"]
    part(r, J, "leaf_2").poly([[l2x + 1, l2y + 2], [l2x - 8, l2y - 5], [l2x - 8, l2y - 3], [l2x, l2y + 3]], "$leaf")
    out2, _ = _leaf((l2x - 6, l2y - 4), P["ll"] * 0.85, P["lw"] * 0.9, -152, tip=0.7, teeth=1.6, k=12)
    r.poly(out2, "$leaf.shade")
    part(r, J, "bloom")
    sepals_professional(r, bx, by, P)
    bloom_professional(r, bx, by, P)
    r.draw("bud")
    bw = P["bw"]
    r.path(f"M{bx - bw * 0.42:.1f},{by - 2:.1f} C{bx - bw * 0.62:.1f},{by - bw * 0.9:.1f} "
           f"{bx - bw * 0.1:.1f},{by - bw * 1.6:.1f} {bx + bw * 0.05:.1f},{by - bw * 1.85:.1f} "
           f"C{bx + bw * 0.25:.1f},{by - bw * 1.5:.1f} {bx + bw * 0.62:.1f},{by - bw * 0.9:.1f} "
           f"{bx + bw * 0.42:.1f},{by - 2:.1f} Z", "$petal")
    r.path(f"M{bx + bw * 0.05:.1f},{by - bw * 1.8:.1f} C{bx + bw * 0.3:.1f},{by - bw * 1.4:.1f} "
           f"{bx + bw * 0.55:.1f},{by - bw * 0.9:.1f} {bx + bw * 0.38:.1f},{by - 3:.1f} "
           f"C{bx + bw * 0.2:.1f},{by - bw * 0.6:.1f} {bx + bw * 0.15:.1f},{by - bw * 1.2:.1f} "
           f"{bx + bw * 0.05:.1f},{by - bw * 1.8:.1f} Z", "$petal.shade", stroke="none")
    r.ellipse(bx - bw * 0.22, by - bw * 0.9, bw * 0.28, bw * 0.06, "$petal.light", rotate=-70, stroke="none")
    for deg, d in ((-118, -1), (-62, 1)):
        out, _ = _leaf((bx + d * 2, by - 2), bw * 1.0, bw * 0.3, deg, tip=0.85)
        r.poly(out, "$leaf", smooth=True)
    r.draw()


COLOURS = {
    "rounded": {"petal": "#e8443a", "leaf": "#5cc46a", "line": "#5a1410"},
    "simple": {"petal": "#e8443a", "leaf": "#5cc46a", "line": "#8b2923"},
    "professional": {"petal": "#c23b3d", "leaf": "#4e9a58", "line": "#4f1a1b"},
}
VARIANTS = {
    "rounded": {"pink": {"petal": "#ff8fa3", "line": "#5a1a28"}, "white": {"petal": "#fdfbf4", "line": "#3a4a3c"},
                "yellow": {"petal": "#ffd23f", "line": "#5a4410"}},
    "simple": {"pink": {"petal": "#ff8fa3", "line": "#8a3346"}, "white": {"petal": "#fdfbf4", "line": "#55604f"},
               "yellow": {"petal": "#ffd23f", "line": "#866814"}},
    "professional": {"pink": {"petal": "#e08a9c", "line": "#5a2733"},
                     "white": {"petal": "#f6f3ea", "line": "#3d443b"},
                     "yellow": {"petal": "#e2b843", "line": "#5a4a1b"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat round cup of petal blobs with a curl on top, chunky pill stem, soft leaves",
        "simple": "one faceted cup with a zigzag rim, straight chord shade, tapered stem with thorns, kite leaves",
        "professional": "layered petals with rolled rims and an inner spiral, gloss, thorny stem, serrated leaves"}
WILT = {"stem_2": 26, "bloom": 48}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Rose", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.data["merge_outline"] = ["stem_1", "stem_2", "leaf", "leaf_2"]
    r.state("open", {"bloom": {"swap": "plain", "rotate": 0}, "stem_2": {"rotate": 0}})
    r.state("bud", {"bloom": {"swap": "bud", "rotate": 0}, "stem_2": {"rotate": 0}})
    r.state("wilted", {"bloom": {"swap": "plain", "rotate": WILT["bloom"]}, "stem_2": {"rotate": WILT["stem_2"]}})
    for value, cols in VARIANTS[style].items():
        r.variant("colour", value, colours=cols)
    r.data["description"] = (f"{style.capitalize()} long-stemmed rose, side view: {LOOK[style]}; stem_1 planted at "
                             "the ground with a leaf, stem_2 (second leaf) and the bloom trail as it sways; states "
                             "open / bud / wilted; colour variants pink / white / yellow (red default).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "rose"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"rose-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
