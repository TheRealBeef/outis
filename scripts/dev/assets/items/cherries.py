#!/usr/bin/env python3
"""Cherries in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the near cherry, on y 0) + cherry_l (the far cherry, behind) + stem (both stems,
  joined at the top) + prop (the leaf, pivot at the stem join: sways), the same in every style;
- ``PROPS``: proportions per style (cherry radius, spacing, stem join height, leaf length);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the yellow colour variant.

    python scripts/dev/assets/items/cherries.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/cherries.py --style simple --save

Styles differ by shape language: rounded = two plump balls (far one in the shade tone), soft lower-right
crescent, thick bowed stems, bean leaf, no gloss; simple = two faceted 10-sided balls with a straight-chord
shade, straight two-segment stems, kite leaf; professional = real-ratio cherries with a hard shade crescent and a
white gloss streak each, slim stems, leaf with a midrib crease.

Rig coords: y down, ground at y 0, x 0 under the pair; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, ribbon  # noqa: E402

META = dict(id="cherries", name="cherries", emoji="1F352", group="food_drink", subgroup="food-fruit",
            tags=["cherries", "cherry", "fruit", "food", "red", "berry"], kind="food", template="object_rigid",
            drawn="side", main="cherry", tier=1, aliases=["cherry"])

SKELETON = {"body": (None, 0, "body"), "cherry_l": ("body", -1, None), "stem": ("body", 1, None),
            "prop": ("stem", 2, "prop")}

PROPS = {
    "rounded": {"R": 36, "far": 0.95, "dx": (44, -44), "top": 150, "sw": (9, 7), "leaf": 46, "bow": 0.22, "web": 12},
    "simple": {"R": 35, "far": 0.95, "dx": (42, -42), "top": 150, "sw": (6.5, 5), "leaf": 46, "n": 10, "bow": 0.0},
    "professional": {"R": 33, "far": 0.96, "dx": (40, -40), "top": 152, "sw": (5.4, 3.4), "leaf": 44, "bow": 0.18},
}


def centres(P):
    R = P["R"]
    rf = R * P["far"]
    return (P["dx"][0], -R, R), (P["dx"][1], -rf, rf)


def joints(P):
    (nx, ny, R), _ = centres(P)
    jx = (P["dx"][0] + P["dx"][1]) / 2 + 2
    return {"body": (nx, ny), "cherry_l": (P["dx"][1], ny), "stem": (jx, -P["top"]), "prop": (jx, -P["top"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def ngon(cx, cy, rx, ry, n, rot=0.0):
    return [(cx + rx * math.cos(math.radians(rot + 360.0 * i / n)), cy + ry * math.sin(math.radians(rot + 360.0 * i / n)))
            for i in range(n)]


def _bez(p0, c, p1, t):
    return ((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * c[0] + t * t * p1[0],
            (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * c[1] + t * t * p1[1])


def stem_poly(p0, p1, w0, w1, bow, n=10):
    """A tapered stem from p0 (on the cherry) to p1 (the join), bowed sideways by ``bow`` of its length."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dy)
    nx, ny = -dy / L, dx / L
    side = 1 if p0[0] > p1[0] else -1
    c = ((p0[0] + p1[0]) / 2 - nx * bow * L * side, (p0[1] + p1[1]) / 2 - ny * bow * L * side)
    left, right = [], []
    for i in range(n + 1):
        t = i / n
        x, y = _bez(p0, c, p1, t)
        x2, y2 = _bez(p0, c, p1, min(1, t + 0.01))
        x1, y1 = _bez(p0, c, p1, max(0, t - 0.01))
        tx, ty = x2 - x1, y2 - y1
        tl = math.hypot(tx, ty) or 1
        ox, oy = -ty / tl, tx / tl
        w = (w0 + (w1 - w0) * t) / 2
        left.append((x + ox * w, y + oy * w))
        right.append((x - ox * w, y - oy * w))
    return left + right[::-1]


def stem_centre(p0, p1, bow, t):
    """A point on a stem's centre line (stem_poly's curve), t 0 at the cherry, 1 at the join."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    L = math.hypot(dx, dy)
    nx, ny = -dy / L, dx / L
    side = 1 if p0[0] > p1[0] else -1
    c = ((p0[0] + p1[0]) / 2 - nx * bow * L * side, (p0[1] + p1[1]) / 2 - ny * bow * L * side)
    return _bez(p0, c, p1, t)


def web(P, gap):
    """The crotch between the two stems filled down to where they are ``gap`` px apart (centre to centre), so
    the thick ink never fills a narrow slot (rounded gap rule)."""
    a, b, top = stem_ends(P)
    t = 1.0
    while t > 0.3:
        pa, pb = stem_centre(a, top, P["bow"], t), stem_centre(b, top, P["bow"], t)
        if math.hypot(pa[0] - pb[0], pa[1] - pb[1]) >= gap:
            break
        t -= 0.02
    n = 8
    right = [stem_centre(a, top, P["bow"], t + (1 - t) * i / n) for i in range(n + 1)]
    left = [stem_centre(b, top, P["bow"], t + (1 - t) * i / n) for i in range(n + 1)]
    return right + left[::-1][1:]


def stem_ends(P):
    (nx, ny, R), (fx, fy, rf) = centres(P)
    J = joints(P)
    return (nx + 2, ny - R + 5), (fx - 1, fy - rf + 5), J["stem"]


def leaf_at(P, J, u, v):
    """Leaf point u along (0 at the join, 1 at the tip), v across (+ = below the midrib); up and to the right."""
    sx, sy = J["prop"]
    L = P["leaf"]
    a = math.radians(-28)
    ca, sa = math.cos(a), math.sin(a)
    return (sx + 2 + u * L * ca - v * L * sa, sy + u * L * sa + v * L * ca)


def draw_rounded(r, J, P):
    (nx, ny, R), (fx, fy, rf) = centres(P)
    a, b, top = stem_ends(P)
    part(r, J, "body").ellipse(nx, ny, R, R * 0.97, "$cherry")
    r.poly(crescent(nx, ny, R - 4, R * 0.97 - 4, -10, 110, R * 0.3), "$cherry.shade", smooth=True, stroke="none")
    part(r, J, "cherry_l").ellipse(fx, fy, rf, rf * 0.97, "$cherry.shade")
    part(r, J, "stem").poly(stem_poly(a, top, *P["sw"], P["bow"]), "$stem", smooth=True)
    r.poly(stem_poly(b, top, *P["sw"], P["bow"]), "$stem", smooth=True)
    r.poly(web(P, P["web"]), "$stem", smooth=True)
    r.ellipse(top[0], top[1], P["sw"][1] * 0.9, P["sw"][1] * 0.8, "$stem")
    part(r, J, "prop").poly([leaf_at(P, J, u, v) for u, v in
                             ((0, 0), (0.2, -0.2), (0.55, -0.27), (0.88, -0.14), (1, 0), (0.85, 0.15),
                              (0.5, 0.24), (0.18, 0.15))], "$leaf", smooth=True)


def draw_simple(r, J, P):
    (nx, ny, R), (fx, fy, rf) = centres(P)
    a, b, top = stem_ends(P)
    n = P["n"]
    ball = ngon(nx, ny, R, R, n, 90 + 180 / n)
    part(r, J, "body").poly(ball, "$cherry")
    lit, dark = chord_split(ball, (nx - R * 0.6, ny + R * 0.95), (nx + R * 0.95, ny - R * 0.55), least=6)
    if dark:
        r.poly(dark, "$cherry.shade", stroke="none")
    part(r, J, "cherry_l").poly(ngon(fx, fy, rf, rf, n, 90 + 180 / n), "$cherry.shade")
    part(r, J, "stem")
    w0, w1 = P["sw"]
    for p0, kx in ((a, 0.35), (b, -0.3)):
        mid = (p0[0] + (top[0] - p0[0]) * 0.5 + kx * 14, p0[1] + (top[1] - p0[1]) * 0.5)
        r.poly(stem_poly(p0, mid, w0, (w0 + w1) / 2, 0, 1) + [], "$stem")
        r.poly(stem_poly((mid[0] + (mid[0] - top[0]) * 0.06, mid[1] + (mid[1] - top[1]) * 0.06), top,
                         (w0 + w1) / 2 + 0.6, w1, 0, 1), "$stem")
    r.poly(ngon(top[0], top[1], w1 * 0.9, w1 * 0.8, 6), "$stem")
    part(r, J, "prop").poly([leaf_at(P, J, u, v) for u, v in ((0, 0), (0.4, -0.27), (1, 0), (0.45, 0.22))], "$leaf")


def cherry_pts(cx, cy, R, n=40):
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        x = cx + R * 1.04 * math.sin(a)
        y = cy - R * math.cos(a)
        y += R * 0.16 * math.exp(-(min(a, 2 * math.pi - a) / 0.35) ** 2)
        pts.append((x, y))
    return pts


def draw_professional(r, J, P):
    (nx, ny, R), (fx, fy, rf) = centres(P)
    a, b, top = stem_ends(P)
    part(r, J, "body").poly(cherry_pts(nx, ny, R), "$cherry", smooth=True)
    r.poly(crescent(nx, ny, R * 1.04 - 2, R - 2, -20, 120, R * 0.32), "$cherry.shade", smooth=True, stroke="none")
    r.ellipse(nx - R * 0.48, ny - R * 0.42, R * 0.09, R * 0.27, "#ffffff", rotate=42, stroke="none")
    part(r, J, "cherry_l").poly(cherry_pts(fx, fy, rf), "$cherry", smooth=True)
    r.poly(crescent(fx, fy, rf * 1.04 - 2, rf - 2, -20, 120, rf * 0.32), "$cherry.shade", smooth=True,
           stroke="none")
    r.ellipse(fx - rf * 0.48, fy - rf * 0.42, rf * 0.09, rf * 0.27, "#ffffff", rotate=42, stroke="none")
    part(r, J, "stem")
    for p0 in (a, b):
        centre = [stem_centre(p0, top, P["bow"], i / 12) for i in range(13)]
        r.poly(ribbon(centre, *P["sw"]), "$stem", smooth=True)
    part(r, J, "prop").poly([leaf_at(P, J, u, v) for u, v in
                             ((0, 0), (0.18, -0.16), (0.5, -0.24), (0.82, -0.13), (1, 0), (0.8, 0.13),
                              (0.48, 0.2), (0.16, 0.12))], "$leaf", smooth=True)
    r.poly([leaf_at(P, J, u, v) for u, v in ((0.06, -0.012), (0.55, -0.02), (0.9, -0.004), (0.9, 0.012),
                                             (0.55, 0.02), (0.06, 0.016))], "$leaf.shade", stroke="none")
    r.poly([leaf_at(P, J, u, v) for u, v in ((0.1, 0.03), (0.5, 0.04), (0.85, 0.02), (0.78, 0.11),
                                             (0.48, 0.17), (0.16, 0.1))], "$leaf.shade", smooth=True,
           stroke="none")


COLOURS = {
    "rounded": {"cherry": "#e02f3a", "stem": "#5cc46a", "leaf": "#5cc46a", "line": "#5a1014"},
    "simple": {"cherry": "#e8443a", "stem": "#5cc46a", "leaf": "#5cc46a", "line": "#94261f"},
    "professional": {"cherry": "#b8333b", "stem": "#93b552", "leaf": "#4e9a58", "line": "#4a1418"},
}
YELLOW = {
    "rounded": {"cherry": "#ffc23f", "line": "#5a3a10"},
    "simple": {"cherry": "#ffd23f", "line": "#8c6512"},
    "professional": {"cherry": "#e2b843", "line": "#5a4518"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "two plump round cherries (the far one darker) on thick bowed stems with a bean leaf",
        "simple": "two faceted cherries with a straight-cut shade on kinked straight stems with a kite leaf",
        "professional": "two glossy real-ratio cherries on slim stems with a creased leaf"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Cherries", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm={"h": 8, "w": 7}, **META)
    DRAW[style](r, J, P)
    r.variant("colour", "yellow", colours=YELLOW[style])
    r.data["description"] = (f"{style.capitalize()} cherries, side view: {LOOK[style]}; the leaf sways; "
                             "colour variant yellow.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "cherries"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"cherries-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
