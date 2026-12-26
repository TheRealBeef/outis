#!/usr/bin/env python3
"""Broccoli in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the stalk, base on y 0) + crown (the floret cluster, in front), the same in every
  style;
- ``PROPS``: proportions per style (crown half width, stalk height / widths);
- ``LOBES``: the one floret layout every style draws (crown units);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/broccoli.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/broccoli.py --style simple --save

Styles differ by shape language: rounded = a cloud of big overlapping floret circles (lower right ones in the
shade tone) over a shade core, on a chunky soft trumpet stalk; simple = a faceted floret crown (hexagon union,
straight sides) with one straight-chord shade, on a straight-sided flared stalk; professional = floret clumps
(each a shade disc under its lit face: thin colour edges) on a stalk that forks into three visible branches,
a gloss streak top left.

Default motion: pulse (food). Rig coords: y down, ground at y 0, x 0 under the stalk; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet, soft  # noqa: E402

META = dict(id="broccoli", name="broccoli", emoji="1F966", group="food_drink", subgroup="food-vegetable",
            tags=["broccoli", "vegetable", "food", "green", "healthy", "floret"], kind="food",
            template="object_rigid", drawn="side", main="floret", tier=1)

SKELETON = {"body": (None, 0, "body"), "crown": ("body", 1, None)}

PROPS = {
    "rounded": {"cw": 66, "S": 48, "base": 21, "waist": 17, "top": 38, "size": {"h": 16, "w": 15}},
    "simple": {"cw": 64, "S": 50, "base": 19, "waist": 15, "top": 36, "size": {"h": 16, "w": 15}},
    "professional": {"cw": 62, "S": 58, "base": 14, "waist": 11.5, "top": 30, "size": {"h": 16, "w": 15}},
}

LOBES = [
    (-0.42, -0.5, 0.32), (0.0, -0.6, 0.34), (0.42, -0.48, 0.32),
    (-0.74, -0.06, 0.3), (-0.36, -0.2, 0.36), (0.06, -0.24, 0.36), (0.46, -0.18, 0.34),
    (0.78, -0.02, 0.28),
    (-0.5, 0.2, 0.28), (-0.1, 0.24, 0.3), (0.3, 0.24, 0.3), (0.66, 0.2, 0.27),
]
LOW = 0.54


def joints(P):
    cw = P["cw"]
    cy = -P["S"] - LOW * cw
    return {"body": (0, 0), "crown": (0, cy + 0.3 * cw), "_c": (0, cy)}


def lobes(P, J, k=1.0):
    cw = P["cw"]
    cx, cy = J["_c"]
    return [(cx + u * cw, cy + v * cw, rr * cw * k) for u, v, rr in LOBES]


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def _centre(circles):
    return sum(c[0] for c in circles) / len(circles), sum(c[1] for c in circles) / len(circles)


def ngon(cx, cy, rr, n, rot=0.0):
    return [(cx + rr * math.cos(rot + 2 * math.pi * i / n), cy + rr * math.sin(rot + 2 * math.pi * i / n))
            for i in range(n)]


def draw_rounded(r, J, P):
    cw, S = P["cw"], P["S"]
    cx, cy = J["_c"]
    b, w, t = P["base"], P["waist"], P["top"]
    stalk = [(-b, 0), (-w, -S * 0.45), (-w - 4, -S * 0.85), (-t, -S - 0.1 * cw), (-t * 0.6, cy + 0.1 * cw),
             (t * 0.6, cy + 0.1 * cw), (t, -S - 0.1 * cw), (w + 4, -S * 0.85), (w, -S * 0.45), (b, 0)]
    part(r, J, "body").poly(even(fillet(stalk, [3, 10, 10, 8, 0, 0, 8, 10, 10, 3]), 3), "$stalk", smooth=True)
    r.poly(even(fillet([(b * 0.3, -4), (w * 0.35, -S * 0.45), (w * 0.45, -S * 0.78), (w + 2, -S * 0.8),
                        (w - 3.5, -S * 0.45), (b - 5, -4)], 3), 2), "$stalk.shade", smooth=True, stroke="none")
    part(r, J, "crown")
    L = lobes(P, J)
    hull = ngon(cx, cy, 1.0, 24)
    r.poly([(cx + (x - cx) * 0.82 * cw, cy + (y - cy) * 0.5 * cw + 0.02 * cw) for x, y in hull], "$floret.shade",
           smooth=True, stroke="none")
    shaded = {7, 10, 11}
    for i, (x, y, rr) in enumerate(L):
        r.circle(x, y, rr, "$floret.shade" if i in shaded else "$floret")


def facet(cx, cy, rr, sides=6):
    k = rr * 1.04
    return [(cx + k * math.cos(2 * math.pi * i / sides), cy + k * math.sin(2 * math.pi * i / sides))
            for i in range(sides)]


def _ray_poly(polys, mx, my, a):
    dx, dy = math.cos(a), math.sin(a)
    best = 0.0
    for pg in polys:
        for (x1, y1), (x2, y2) in zip(pg, pg[1:] + pg[:1]):
            ex, ey = x2 - x1, y2 - y1
            den = dx * ey - dy * ex
            if abs(den) < 1e-9:
                continue
            t = ((x1 - mx) * ey - (y1 - my) * ex) / den
            u = ((x1 - mx) * dy - (y1 - my) * dx) / den
            if 0 <= u <= 1:
                best = max(best, t)
    return mx + dx * best, my + dy * best


def _simplify(pts, turn=4.0):
    def keep(i):
        (ax, ay), (bx, by), (qx, qy) = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
        a1, a2 = math.atan2(by - ay, bx - ax), math.atan2(qy - by, qx - bx)
        return abs(math.degrees((a2 - a1 + math.pi) % (2 * math.pi) - math.pi)) > turn
    return [(round(x, 1), round(y, 1)) for i, (x, y) in enumerate(pts) if keep(i)]


def facet_outline(circles, n=360, sides=6):
    polys = [facet(*c, sides=sides) for c in circles]
    mx, my = _centre(circles)
    return _simplify([_ray_poly(polys, mx, my, 2 * math.pi * i / n) for i in range(n)])


def draw_simple(r, J, P):
    cw, S = P["cw"], P["S"]
    cx, cy = J["_c"]
    b, w, t = P["base"], P["waist"], P["top"]
    top = cy + 0.15 * cw
    stalk = [(-b, 0), (-w, -S * 0.5), (-t, -S - 0.05 * cw), (-t * 0.7, top), (t * 0.7, top), (t, -S - 0.05 * cw),
             (w, -S * 0.5), (b, 0)]
    part(r, J, "body").poly(stalk, "$stalk")
    r.poly([(w * 0.3, -S * 0.5), (w - 1.5, -S * 0.5), (b - 1.5, -1.5), (b * 0.35, -1.5)], "$stalk.shade",
           stroke="none")
    part(r, J, "crown")
    crown = facet_outline(lobes(P, J, 0.95), sides=8)
    r.poly(crown, "$floret")
    _, dark = chord_split(crown, (cx - cw * 1.1, cy + cw * 0.6), (cx + cw * 1.1, cy - cw * 0.2), least=6)
    if dark:
        r.poly(dark, "$floret.shade", stroke="none")


def lit(circles, k=0.84, d=0.12):
    return [(x - rr * d, y - rr * d, rr * k) for x, y, rr in circles]


def draw_professional(r, J, P):
    cw, S = P["cw"], P["S"]
    cx, cy = J["_c"]
    b, w = P["base"], P["waist"]
    L = lobes(P, J)
    yb = -S * 0.62
    L = L[:8] + [(x, y - rr * 0.12, rr * 0.88) for x, y, rr in L[8:]]
    tips = [L[8], ((L[9][0] + L[10][0]) / 2, L[9][1], 0), L[11]]
    lx, ly = tips[0][0], tips[0][1]
    mx, my = tips[1][0], tips[1][1]
    rx, ry = tips[2][0], tips[2][1]
    stalk = [(-b, 0), (-w, -S * 0.5), (-w - 1, yb + 6), (lx - 6, ly + 2), (lx + 4, ly - 2), (-4, yb - 6),
             (mx - 4, my), (mx + 5, my), (5, yb - 6), (rx - 4, ry - 2), (rx + 6, ry + 2), (w + 1, yb + 6),
             (w, -S * 0.5), (b, 0)]
    part(r, J, "body").poly(soft(stalk, 3, count=60), "$stalk", smooth=True)
    r.poly(soft([(w * 0.25, -S * 0.55), (w - 1, -S * 0.55), (b - 1, -1), (b * 0.3, -1)], 1.5, count=16),
           "$stalk.shade", smooth=True, stroke="none")
    part(r, J, "crown")
    hull = ngon(cx, cy, 1.0, 28)
    r.poly([(cx + (x - cx) * 0.84 * cw, cy + (y - cy) * 0.52 * cw) for x, y in hull], "$floret.shade",
           smooth=True, stroke="none")
    for c, l in sorted(zip(L, lit(L)), key=lambda q: q[0][1]):
        r.circle(*c, "$floret.shade")
        r.circle(*l, "$floret", stroke="none")
    gx, gy, gr = lit(L)[0]
    r.ellipse(gx - gr * 0.15, gy - gr * 0.4, gr * 0.42, gr * 0.13, "$floret.light", rotate=-30, stroke="none")


COLOURS = {
    "rounded": {"floret": "#3fae4f", "stalk": "#b4e07a", "line": "#1a4a22"},
    "simple": {"floret": "#45b052", "stalk": "#b4e07a", "line": "#2a6e31"},
    "professional": {"floret": "#4a8f50", "stalk": "#a9c878", "line": "#1f3e23"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a cloud of big round florets on a chunky soft stalk",
        "simple": "a faceted floret crown on a straight flared stalk",
        "professional": "bumpy floret clumps on a stalk forking into three branches, a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Broccoli", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} broccoli, side view: {LOOK[style]}; one piece (food pulse).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "broccoli"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"broccoli-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
