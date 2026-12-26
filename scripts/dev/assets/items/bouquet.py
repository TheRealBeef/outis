#!/usr/bin/env python3
"""Bouquet in rounded / simple / professional from one shared structure (Manual/Agent/ Guides/Making assets
prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style).

Three flowers (a red rose on top, a pink bloom left, a yellow bloom right) and leaves over a paper cone wrap with a
ribbon bow; the cut stem ends stand on the ground. stem_1 = the stem bundle (planted, the whole bunch rocks from
it); wrap / wrap_back / ribbon ride on it; stem_2 = the greenery at the cone's mouth, carrying the leaves and the
three heads (stem_3 left, stem_4 right, bloom top), each pivoting at the mouth so they nod a beat apart in sway
and droop in the "wilted" state.

    python scripts/dev/assets/items/bouquet.py                        # every style: check sheets
    python scripts/dev/assets/items/bouquet.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the bundle. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, even, fillet, ribbon  # noqa: E402

META = dict(id="bouquet", name="bouquet", emoji="1F490", group="animals_nature", subgroup="plant-flower", tier=1,
            tags=["bouquet", "flowers", "bunch", "gift", "rose", "plant", "nature", "celebration"], kind="plant",
            template="plant", size_cm=45, drawn="side", main="wrap",
            aliases=["bunch of flowers", "flower bouquet", "posy"])

SKELETON = {
    "stem_1": (None, 0, None),
    "wrap_back": ("stem_1", -4, None),
    "stem_2": ("stem_1", -3, 0.1),
    "leaf": ("stem_2", -2, 0.15),
    "stem_3": ("stem_2", 1, 0.2),
    "stem_4": ("stem_2", 1, 0.25),
    "bloom": ("stem_2", 2, 0.2),
    "wrap": ("stem_1", 4, None),
    "ribbon": ("wrap", 5, None),
}
STD = {"stem_1": "stem_1", "stem_2": "stem_2", "stem_3": "stem_3", "stem_4": "stem_4", "leaf": "leaf",
       "bloom": "bloom"}

PROPS = {
    "rounded": {"tip": (-16, 11), "mouth": (-96, 46), "back": (-128, 58), "rose": (2, -144, 23),
                "pink": (-28, -118, 21), "yel": (29, -116, 20), "bow": -40},
    "simple": {"tip": (-16, 10), "mouth": (-96, 45), "back": (-130, 58), "rose": (2, -146, 22),
               "pink": (-28, -119, 21), "yel": (29, -117, 20), "bow": -40},
    "professional": {"tip": (-18, 9), "mouth": (-100, 44), "back": (-136, 56), "rose": (2, -150, 21),
                     "pink": (-27, -124, 21), "yel": (28, -123, 19), "bow": -42},
}


def joints(P):
    my = P["mouth"][0]
    return {"stem_1": (0, 0), "wrap_back": (0, my * 0.6), "stem_2": (0, my + 6), "leaf": (0, my + 2),
            "stem_3": (-4, my + 4), "stem_4": (4, my + 4), "bloom": (0, my + 2), "wrap": (0, my * 0.5),
            "ribbon": (0, P["bow"])}


def part(r, J, pid):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag)


def polar(cx, cy, rr, deg):
    a = math.radians(deg)
    return (round(cx + rr * math.cos(a), 2), round(cy + rr * math.sin(a), 2))


def blade(at, length, width, deg, tip=0.5):
    """Lance leaf from its root at `at`, `length` long at `deg` (0 = right, -90 = up), evenly spaced points."""
    x0, y0 = at
    a = math.radians(deg)
    ux, uy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    pts = []
    k = 9
    for side in (1, -1):
        rng = range(k + 1) if side == 1 else range(k, -1, -1)
        for j in rng:
            t = j / k
            w = width / 2 * math.sin(math.pi * min(1.0, t ** 0.85)) * (1 - tip * t ** 3)
            pts.append((round(x0 + ux * length * t + nx * w * side, 2), round(y0 + uy * length * t + ny * w * side, 2)))
    out = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 0.5:
            out.append(p)
    if math.dist(out[0], out[-1]) < 0.5:
        out.pop()
    return out


def cone(P, top):
    """Front wrap outline: tip at the bottom, the mouth edge given as `top` (right to left)."""
    (ty, tw), (my, mw) = P["tip"], P["mouth"]
    return [(-tw, ty), (tw, ty), (mw, my)] + top + [(-mw, my)]


def draw_rounded(r, J, P):
    (ty, tw), (my, mw), (by_, bw) = P["tip"], P["mouth"], P["back"]
    part(r, J, "stem_1").capsule([0, -8], [0, ty - 16], 8, 7, "$stem")
    pts = [(tw + 6, my * 0.55), (bw, by_ + 8)]
    for i in range(3):
        x0, x1 = bw - i * 2 * bw / 3, bw - (i + 1) * 2 * bw / 3
        cx, rad = (x0 + x1) / 2, bw / 3
        for k in range(1, 8):
            a = math.pi * k / 8
            pts.append((cx + rad * math.cos(a), by_ + 4 - rad * 0.7 * math.sin(a)))
    pts += [(-bw, by_ + 8), (-tw - 6, my * 0.55)]
    part(r, J, "wrap_back").poly(even(fillet(pts, 6), 3), "$wrap.shade", smooth=True)
    part(r, J, "stem_2")
    for cx, cy, rad in ((-17, my - 12, 17), (17, my - 12, 17), (0, my - 28, 20)):
        r.circle(cx, cy, rad, "$stem.shade")
    part(r, J, "leaf")
    r.poly(blade((-30, my - 6), 36, 17, -160), "$stem", smooth=True)
    r.poly(blade((30, my - 6), 36, 17, -20), "$stem", smooth=True)
    r.poly(blade((-14, my - 34), 30, 15, -118), "$stem", smooth=True)
    x, y, R = P["pink"]
    part(r, J, "stem_3")
    for i in range(6):
        a = 60 * i - 90
        px, py = polar(x, y, R * 0.55, a)
        r.ellipse(px, py, R * 0.47, R * 0.36, "$pink", rotate=a)
    r.circle(x, y, R * 0.36, "$centre")
    x, y, R = P["yel"]
    part(r, J, "stem_4")
    for i in range(5):
        px, py = polar(x, y, R * 0.52, 72 * i - 90)
        r.circle(px, py, R * 0.48, "$yellow")
    r.circle(x, y, R * 0.34, "$centre")
    x, y, R = P["rose"]
    part(r, J, "bloom").circle(x, y, R, "$rose")
    r.poly(crescent(x, y, R - 2.5, R - 2.5, -15, 150, R * 0.3), "$rose.shade", smooth=True, stroke="none")
    r.poly(crescent(x - 1, y - 1, R * 0.6, R * 0.6, 150, 380, R * 0.2), "$rose.shade", smooth=True, stroke="none")
    r.circle(x - 1, y - 2, R * 0.2, "$rose.shade", stroke="none")
    top = [(mw * 0.5, my + 5), (0, my + 9), (-mw * 0.5, my + 5)]
    hull = even(fillet(cone(P, top), [5, 5, 8, 6, 8, 6, 8]), 3)
    part(r, J, "wrap").poly(hull, "$wrap", smooth=True)
    r.poly(even(fillet([(tw * 0.35, ty - 6), (tw - 2.5, ty - 6), (mw - 6, my + 4), (mw * 0.55, my + 8)], 4), 3),
           "$wrap.shade", smooth=True, stroke="none")
    b = P["bow"]
    part(r, J, "ribbon")
    for s in (-1, 1):
        r.poly(even(ribbon([(s * 3, b + 1), (s * 8, b + 12), (s * 13, b + 22)], 7, 6, tip=0), 3), "$ribbon",
               smooth=True)
    for s in (-1, 1):
        r.ellipse(s * 11, b - 3, 11, 7.5, "$ribbon", rotate=s * 22)
    r.circle(0, b, 5.5, "$ribbon")


def star(cx, cy, R, r_in, n, half=16.0, rot=-90.0):
    """One straight-sided ring of n blades with faceted tips: notch at r_in between blades."""
    pts = []
    for i in range(n):
        a = rot + 360 * i / n
        pts += [polar(cx, cy, r_in, a - 180 / n), polar(cx, cy, R * 0.8, a - half),
                polar(cx, cy, R, a - half * 0.45), polar(cx, cy, R, a + half * 0.45),
                polar(cx, cy, R * 0.8, a + half)]
    return pts


def facet(cx, cy, R, n, rot=0.0):
    return [polar(cx, cy, R, rot + 360 * i / n) for i in range(n)]


def shade_chord(r, pts, fill, cx, cy, R, least=5):
    """simple's one straight chord across the lower right of a shape."""
    _, dark = chord_split(pts, (cx - R * 0.3, cy + R * 1.1), (cx + R * 1.1, cy - R * 0.1), least=least)
    if dark:
        r.poly(dark, fill, stroke="none")


def draw_simple(r, J, P):
    (ty, tw), (my, mw), (by_, bw) = P["tip"], P["mouth"], P["back"]
    part(r, J, "stem_1").poly([(-8, 0), (8, 0), (6, ty - 18), (-6, ty - 18)], "$stem")
    pts = [(tw + 6, my * 0.55), (bw, by_ + 10), (bw * 0.62, by_ + 12), (bw * 0.36, by_ - 6), (0, by_ + 8),
           (-bw * 0.36, by_ - 6), (-bw * 0.62, by_ + 12), (-bw, by_ + 10), (-tw - 6, my * 0.55)]
    part(r, J, "wrap_back").poly(fillet(pts, 1.5), "$wrap.shade")
    part(r, J, "stem_2")
    for cx, cy, rad in ((-17, my - 12, 17), (17, my - 12, 17), (0, my - 28, 19)):
        r.poly(facet(cx, cy, rad, 7, 10), "$stem.shade")
    part(r, J, "leaf")
    for (x0, y0), ln, wd, deg in (((-30, my - 6), 36, 17, -160), ((30, my - 6), 36, 17, -20),
                                  ((-14, my - 34), 30, 15, -118)):
        a = math.radians(deg)
        ux, uy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
        r.poly([(x0 + nx * 3, y0 + ny * 3), (x0 + ux * ln * 0.45 + nx * wd / 2, y0 + uy * ln * 0.45 + ny * wd / 2),
                (x0 + ux * ln, y0 + uy * ln), (x0 + ux * ln * 0.45 - nx * wd / 2, y0 + uy * ln * 0.45 - ny * wd / 2),
                (x0 - nx * 3, y0 - ny * 3)], "$stem")
    x, y, R = P["pink"]
    ring = star(x, y, R, R * 0.4, 6, half=20)
    part(r, J, "stem_3").poly(ring, "$pink")
    shade_chord(r, ring, "$pink.shade", x, y, R)
    r.poly(facet(x, y, R * 0.36, 6, 0), "$centre", stroke="none")
    x, y, R = P["yel"]
    ring = star(x, y, R, R * 0.45, 5, half=26, rot=-54)
    part(r, J, "stem_4").poly(ring, "$yellow")
    shade_chord(r, ring, "$yellow.shade", x, y, R)
    r.poly(facet(x, y, R * 0.36, 6, 0), "$centre", stroke="none")
    x, y, R = P["rose"]
    head = facet(x, y, R, 10, 18)
    part(r, J, "bloom").poly(head, "$rose")
    shade_chord(r, head, "$rose.shade", x, y, R)
    inner = facet(x - 1, y - 1, R * 0.58, 6, 30)
    lit, dark = chord_split(inner, (x - R, y + R * 0.2), (x + R, y - R * 0.5), least=4)
    if lit:
        r.poly(lit, "$rose.shade", stroke="none")
    r.poly(facet(x - 1, y - 1, R * 0.22, 4, 45), "$rose.shade", stroke="none")
    top = [(mw * 0.66, my + 10), (mw * 0.33, my + 1), (0, my + 10), (-mw * 0.33, my + 1), (-mw * 0.66, my + 10)]
    hull = fillet(cone(P, top), 1.5)
    part(r, J, "wrap").poly(hull, "$wrap")
    _, dark = chord_split(hull, (1, ty + 4), (mw * 0.55, my - 6), least=6)
    if dark:
        r.poly(dark, "$wrap.shade", stroke="none")
    b = P["bow"]
    part(r, J, "ribbon")
    for s in (-1, 1):
        r.poly([(s * 3, b + 2), (s * 9, b + 23), (s * 13, b + 18), (s * 17, b + 21), (s * 9, b)], "$ribbon")
    for s in (-1, 1):
        r.poly(fillet([(0, b), (s * 21, b - 11), (s * 21, b + 9)], 1.5), "$ribbon")
    r.poly(fillet([(-5, b - 5), (5, b - 5), (5, b + 5), (-5, b + 5)], 1.2), "$ribbon")
    r.poly([(1, b + 1), (5, b - 3), (5, b + 5), (-3, b + 5)], "$ribbon.shade", stroke="none")


def petal_ring(cx, cy, R, r_in, n, rot):
    def p(rr, deg):
        x, y = polar(cx, cy, rr, deg)
        return f"{x:.2f},{y:.2f}"
    step = 360 / n
    d = f"M{p(r_in, rot - step / 2)}"
    for i in range(n):
        a = rot + step * i
        d += f" C{p(R * 1.12, a - step * 0.55)} {p(R * 1.12, a + step * 0.55)} {p(r_in, a + step / 2)}"
    return d + " Z"


def draw_professional(r, J, P):
    (ty, tw), (my, mw), (by_, bw) = P["tip"], P["mouth"], P["back"]
    part(r, J, "stem_1").poly([(-8, 0), (8, 0), (6.5, ty - 20), (-6.5, ty - 20)], "$stem")
    for x0 in (-2.6, 2.4):
        r.poly([(x0 - 1.2, -1.5), (x0 + 1.2, -1.5), (x0 * 0.85 + 1.1, ty + 2), (x0 * 0.85 - 1.1, ty + 2)],
               "$stem.shade", stroke="none")
    pts = [(tw + 5, my * 0.55), (bw, by_ + 12)]
    for k in range(1, 12):
        t = k / 12
        pts.append((bw - 2 * bw * t, by_ + 4 * math.cos(t * math.pi * 3) - 4 * math.sin(t * math.pi)))
    pts += [(-bw, by_ + 12), (-tw - 5, my * 0.55)]
    part(r, J, "wrap_back").poly(pts, "$wrap.shade", smooth=False)
    part(r, J, "stem_2")
    for cx, cy, rad in ((-15, my - 10, 14), (15, my - 10, 14), (0, my - 24, 16)):
        r.circle(cx, cy, rad, "$stem.shade")
    part(r, J, "leaf")
    for at, ln, wd, deg in (((-28, my - 6), 38, 13, -162), ((28, my - 6), 38, 13, -18), ((-12, my - 34), 32, 11, -116)):
        bl = blade(at, ln, wd, deg, tip=0.8)
        r.poly(bl, "$stem", smooth=True)
        r.poly(bl[:len(bl) // 2 + 1], "$stem.shade", smooth=True, stroke="none")
    for fx, fy in ((-40, my - 22), (-34, my - 32), (40, my - 24), (36, my - 14), (12, my - 46), (18, my - 40)):
        r.circle(fx, fy, 2.8, "$filler")
    x, y, R = P["pink"]
    part(r, J, "stem_3").path(petal_ring(x, y, R, R * 0.2, 10, -90 + 18), "$pink.shade")
    r.path(petal_ring(x, y, R * 0.88, R * 0.2, 10, -90), "$pink")
    r.circle(x, y, R * 0.3, "$centre")
    r.poly(crescent(x, y, R * 0.3 - 1, R * 0.3 - 1, -10, 160, R * 0.13), "$centre.shade", smooth=True, stroke="none")
    x, y, R = P["yel"]
    cup = (f"M{x - R * 0.85:.2f},{y - R * 0.7:.2f} C{x - R * 0.95:.2f},{y + R * 0.4:.2f} {x - R * 0.5:.2f},"
           f"{y + R * 0.95:.2f} {x:.2f},{y + R * 0.95:.2f} C{x + R * 0.5:.2f},{y + R * 0.95:.2f} {x + R * 0.95:.2f},"
           f"{y + R * 0.4:.2f} {x + R * 0.85:.2f},{y - R * 0.7:.2f} L{x + R * 0.42:.2f},{y - R * 0.3:.2f} "
           f"L{x:.2f},{y - R * 1.0:.2f} L{x - R * 0.42:.2f},{y - R * 0.3:.2f} Z")
    part(r, J, "stem_4").path(cup, "$yellow")
    r.path(f"M{x + R * 0.06:.2f},{y - R * 0.35:.2f} L{x + R * 0.42:.2f},{y - R * 0.3:.2f} L{x + R * 0.78:.2f},"
           f"{y - R * 0.6:.2f} C{x + R * 0.86:.2f},{y + R * 0.35:.2f} {x + R * 0.45:.2f},{y + R * 0.86:.2f} "
           f"{x + R * 0.06:.2f},{y + R * 0.88:.2f} Z", "$yellow.shade", stroke="none")
    r.ellipse(x - R * 0.48, y - R * 0.05, R * 0.1, R * 0.36, "$yellow.light", rotate=8, stroke="none")
    x, y, R = P["rose"]
    part(r, J, "bloom").circle(x, y, R, "$rose")
    r.poly(crescent(x, y, R - 1.5, R - 1.5, -10, 160, R * 0.24), "$rose.shade", smooth=True, stroke="none")
    r.poly(crescent(x, y + 1, R * 0.72, R * 0.66, 20, 200, R * 0.14), "$rose.shade", smooth=True, stroke="none")
    r.poly(crescent(x - 1, y - 1, R * 0.48, R * 0.44, 170, 390, R * 0.14), "$rose.shade", smooth=True, stroke="none")
    r.circle(x, y - 1.5, R * 0.16, "$rose.shade", stroke="none")
    r.ellipse(x - R * 0.5, y - R * 0.55, R * 0.3, R * 0.1, "$rose.light", rotate=-35, stroke="none")
    top = [(mw * 0.45, my + 4), (0, my + 8), (-mw * 0.45, my + 4)]
    hull = fillet(cone(P, top), [3, 3, 4, 8, 8, 8, 4])
    part(r, J, "wrap").poly(hull, "$wrap")
    _, dark = chord_split(hull, (2, ty + 2), (mw * 0.52, my - 4), least=4)
    if dark:
        r.poly(dark, "$wrap.shade", stroke="none")
    r.poly([(-tw + 3, ty - 4), (-tw + 5, ty - 4), (-mw * 0.38, my + 10), (-mw * 0.45, my + 9)], "$wrap.shade",
           stroke="none")
    r.poly(even(ribbon([(-mw * 0.62, my + 14), (-mw * 0.45, my + 40)], 3.2, 2, tip=2), 2, True), "$wrap.light",
           smooth=True, stroke="none")
    b = P["bow"]
    part(r, J, "ribbon")
    for s in (-1, 1):
        r.poly([(s * 2.5, b + 2), (s * 8, b + 24), (s * 11, b + 20), (s * 14.5, b + 23), (s * 8, b)], "$ribbon")
    r.path(f"M0,{b} C-8,{b - 16} -24,{b - 12} -20,{b - 2} C-17,{b + 6} -8,{b + 4} 0,{b} Z", "$ribbon.shade")
    r.path(f"M0,{b} C8,{b - 16} 24,{b - 12} 20,{b - 2} C17,{b + 6} 8,{b + 4} 0,{b} Z", "$ribbon")
    r.ellipse(9, b - 6, 5, 1.6, "$ribbon.light", rotate=-25, stroke="none")
    r.ellipse(0, b, 4.2, 4.8, "$ribbon")


COLOURS = {
    "rounded": {"wrap": "#9b6bff", "rose": "#e8443a", "pink": "#ff8fa3", "yellow": "#ffd23f", "centre": "#ff7a2e",
                "stem": "#5cc46a", "ribbon": "#ff8fa3", "line": "#2c1766"},
    "simple": {"wrap": "#9b6bff", "rose": "#e8443a", "pink": "#ff8fa3", "yellow": "#ffd23f", "centre": "#ff9a2e",
               "stem": "#5cc46a", "ribbon": "#ff8fa3", "line": "#4a3089"},
    "professional": {"wrap": "#7b5ea8", "rose": "#c94a3f", "pink": "#e08a9c", "yellow": "#e2b843",
                     "centre": "#d9843a", "stem": "#4e9a58", "ribbon": "#e08a9c", "filler": "#f8efdc",
                     "line": "#3a2856"},
}
VARIANTS = {
    "rounded": {"white": {"wrap": "#f4f1fb", "line": "#3c3352"}, "pink": {"wrap": "#ff8fa3", "line": "#5a1a28",
                                                                       "ribbon": "#9b6bff"}},
    "simple": {"white": {"wrap": "#f4f1fb", "line": "#4d4466"}, "pink": {"wrap": "#ff8fa3", "line": "#8a3346",
                                                                      "ribbon": "#9b6bff"}},
    "professional": {"white": {"wrap": "#f3f0f7", "line": "#433a52"}, "pink": {"wrap": "#e08a9c", "line": "#5a2733",
                                                                            "ribbon": "#7b5ea8"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "three fat round heads, a soft scalloped paper fan and cone hull, a blob bow",
        "simple": "faceted heads with straight chord shades, a zig-zag paper cone, kite leaves, a triangle bow",
        "professional": "layered rose, slim-petalled pink and a tulip, lance leaves with baby's breath, a folded "
                        "paper cone with gloss, a satin bow"}
WILTED = {"stem_3": -30, "stem_4": 30, "bloom": 16, "leaf": 8}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bouquet", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("fresh", {pid: {"rotate": 0} for pid in WILTED})
    r.state("wilted", {pid: {"rotate": a} for pid, a in WILTED.items()})
    for value, cols in VARIANTS[style].items():
        r.variant("colour", value, colours=cols)
    r.data["description"] = (f"{style.capitalize()} bouquet, side view: {LOOK[style]}. stem_1 = the planted stem "
                             "bundle (the bunch rocks from it), stem_2 the greenery at the cone's mouth carrying the "
                             "leaves and the heads (stem_3 pink, stem_4 yellow, bloom = the rose), each nodding from "
                             "the mouth; states fresh / wilted (heads droop); paper colour variants white / pink "
                             "(purple default).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "bouquet"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bouquet-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
