#!/usr/bin/env python3
"""Tulip in rounded / simple / professional from one shared structure (Manual/Agent/ Guides/Making assets
prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style). A cup bloom of pointed petals on a
three-piece stem, two broad leaves from the base; states closed (cup, rest) / open (petals splayed, stamens
showing); colour variants red (default), pink, yellow, orange, purple, white.

    python scripts/dev/assets/items/tulip.py                        # every style: check sheets
    python scripts/dev/assets/items/tulip.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the stem. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even  # noqa: E402

META = dict(id="tulip", name="tulip", emoji="1F337", tier=1, group="animals_nature", subgroup="plant-flower",
            tags=["tulip", "flower", "spring", "bulb", "plant", "nature", "garden"], kind="plant",
            template="plant", size_cm={"h": 45, "w": 14}, drawn="side", main="petal",
            aliases=["tulip flower", "spring flower"])

SKELETON = {
    "stem_1": (None, 0, None), "leaf_2": ("stem_1", -1, 0.12), "leaf": ("stem_1", 2, 0.15),
    "stem_2": ("stem_1", 0, 0.1), "stem_3": ("stem_2", 0, 0.12), "bloom": ("stem_3", 1, 0.2),
}
STD = {"stem_1": "stem_1", "stem_2": "stem_2", "stem_3": "stem_3", "leaf": "leaf", "bloom": "bloom"}

PROPS = {
    "rounded": {"by": 100, "H": 50, "W": 25, "sw": 11, "st": 9, "bx": 3,
                "L": 64, "LW": 28, "LA": -58, "L2": 54, "LW2": 24, "LA2": -122},
    "simple": {"by": 104, "H": 46, "W": 22, "sw": 8, "st": 7, "bx": 3,
               "L": 66, "LW": 25, "LA": -60, "L2": 56, "LW2": 21, "LA2": -120},
    "professional": {"by": 112, "H": 42, "W": 18, "sw": 5.4, "st": 4.2, "bx": 4,
                     "L": 84, "LW": 20, "LA": -66, "L2": 72, "LW2": 17, "LA2": -116},
}


def joints(P):
    by, bx = P["by"], P["bx"]
    return {"stem_1": (0, 0), "stem_2": (bx * 0.3, -by * 0.42), "stem_3": (bx * 0.7, -by * 0.75),
            "leaf": (0.5, -5), "leaf_2": (-0.5, -4), "bloom": (bx, -by)}


def part(r, J, pid):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag)


def rnd(p):
    return (round(p[0], 2), round(p[1], 2))


def stem_quad(P, J, a, b, lo=5.0, hi=6.0, k=0.8, k_hi=None):
    """Tapered stem piece from joint a to joint b: full width at both joints, reaching `lo` px back past a and
    `hi` px on past b with its ends k x narrower (the top end k_hi x when given), so both ends tuck inside the neighbouring pieces (no step or lump
    at a joint as it bends)."""
    by, sw, st = P["by"], P["sw"] / 2, P["st"] / 2

    def hw(y):
        return sw + (st - sw) * min(1.0, max(0.0, -y / by))

    (xa, ya), (xb, yb) = a, b
    L = math.dist(a, b)
    ux, uy = (xb - xa) / L, (yb - ya) / L
    pts_l, pts_r = [], []
    ends = ([(xa - ux * lo, ya - uy * lo, k)] if ya < 0 else []) + [(xa, ya, 1.0), (xb, yb, 1.0)] + \
        [(xb + ux * hi, yb + uy * hi, k if k_hi is None else k_hi)]
    for x, y, f in ends:
        w = hw(y) * f
        pts_l.append(rnd((x + uy * w, y - ux * w)))
        pts_r.append(rnd((x - uy * w, y + ux * w)))
    return pts_l + pts_r[::-1]


def leaf_pts(at, length, width, deg, bend=0.22, k=9, tip=0.6, power=0.7):
    """Broad curved tulip leaf from its root `at`, `length` long towards `deg` (0 = right, -90 = up), its tip
    bending outwards by `bend` x length; k points per side (sharp tip at the end)."""
    x0, y0 = at
    a = math.radians(deg)
    ux, uy = math.cos(a), math.sin(a)
    nx, ny = -uy, ux
    side = 1 if ux > 0 else -1
    ox, oy = nx * side * -1, ny * side * -1

    def centre(t):
        b = bend * length * t * t
        return (x0 + ux * length * t + ox * b, y0 + uy * length * t + oy * b)

    left, right = [], []
    for j in range(k + 1):
        t = j / k
        cx, cy = centre(t)
        w = width / 2 * math.sin(math.pi * min(1.0, t ** power)) * (1 - tip * t ** 3)
        left.append(rnd((cx + nx * w, cy + ny * w)))
        right.append(rnd((cx - nx * w, cy - ny * w)))
    pts = left + right[::-1][1:-1]
    return pts


def petal_pts(base, tip, width, k=8, belly=0.42, round_base=True):
    """A pointed petal from `base` to `tip`, widest at `belly` of the way, `width` across (k points a side)."""
    (x0, y0), (x1, y1) = base, tip
    L = math.dist(base, tip)
    ux, uy = (x1 - x0) / L, (y1 - y0) / L
    nx, ny = -uy, ux
    left, right = [], []
    for j in range(k + 1):
        t = j / k
        if t <= belly:
            w = math.sin(math.pi / 2 * t / belly) ** (0.6 if round_base else 1.0)
        else:
            w = math.cos(math.pi / 2 * (t - belly) / (1 - belly)) ** 0.8
        w *= width / 2
        cx, cy = x0 + ux * L * t, y0 + uy * L * t
        left.append(rnd((cx + nx * w, cy + ny * w)))
        right.append(rnd((cx - nx * w, cy - ny * w)))
    return left + right[::-1][1:-1]


def draw_rounded(r, J, P):
    H, W = P["H"], P["W"]
    (bx, byy) = J["bloom"]
    sw, st = P["sw"] / 2, P["st"] / 2
    x2, y2 = J["stem_2"]
    x3, y3 = J["stem_3"]
    part(r, J, "stem_1").capsule([0, -sw], [x2, y2 - 6], sw, sw * 0.8, "$stem")
    part(r, J, "leaf_2").poly(even(leaf_pts(J["leaf_2"], P["L2"], P["LW2"], P["LA2"], tip=0.35), 3),
                              "$stem.shade", smooth=True)
    part(r, J, "leaf").poly(even(leaf_pts(J["leaf"], P["L"], P["LW"], P["LA"], tip=0.35), 3), "$stem",
                            smooth=True)
    part(r, J, "stem_2").capsule([x2, y2 + 5], [x3, y3 - 6], sw * 0.8, st * 0.85, "$stem")
    part(r, J, "stem_3").capsule([x3, y3 + 5], [bx, byy - 6], st * 0.85, st, "$stem")
    part(r, J, "bloom")
    top = byy - H
    r.poly(even(petal_pts((bx, byy - H * 0.2), (bx + 1, top - 2), W * 1.25, belly=0.4), 3), "$petal.shade",
           smooth=True)
    _cup(r, bx, byy, H, W, top)
    r.draw("open")
    r.poly(even(petal_pts((bx, byy - 4), (bx - W * 1.25, top + H * 0.22), W * 1.05, belly=0.45), 3),
           "$petal.shade", smooth=True)
    r.poly(even(petal_pts((bx, byy - 4), (bx + W * 1.25, top + H * 0.22), W * 1.05, belly=0.45), 3),
           "$petal", smooth=True)
    r.poly(even(petal_pts((bx, byy - 2), (bx + 1, top + 2), W * 1.0, belly=0.4), 3), "$petal.shade",
           smooth=True)
    r.ellipse(bx, byy - H * 0.36, W * 0.36, H * 0.16, "$centre", stroke="none")
    r.poly(even(petal_pts((bx + 2, byy + 1), (bx - W * 0.55, top + H * 0.5), W * 0.95, belly=0.45), 3),
           "$petal", smooth=True)
    r.poly(even(petal_pts((bx - 2, byy + 1), (bx + W * 0.62, top + H * 0.48), W * 0.95, belly=0.45), 3),
           "$petal", smooth=True)
    r.draw()


def _cup(r, bx, byy, H, W, top):
    r.ellipse(bx, byy - H * 0.38, W, H * 0.4, "$petal")
    r.poly(even(petal_pts((bx - W * 0.3, byy - H * 0.42), (bx - W * 0.62, top + 1), W * 0.85), 3), "$petal",
           smooth=True)
    r.poly(even(petal_pts((bx + W * 0.3, byy - H * 0.42), (bx + W * 0.6, top + 2), W * 0.85), 3), "$petal",
           smooth=True)


def draw_simple(r, J, P):
    H, W = P["H"], P["W"]
    (bx, byy) = J["bloom"]
    part(r, J, "stem_1").poly(stem_quad(P, J, J["stem_1"], J["stem_2"]), "$stem")
    part(r, J, "leaf_2").poly(leaf_pts(J["leaf_2"], P["L2"], P["LW2"], P["LA2"], k=4, tip=0.0, power=1.0),
                              "$stem.shade")
    lf = leaf_pts(J["leaf"], P["L"], P["LW"], P["LA"], k=4, tip=0.0, power=1.0)
    part(r, J, "leaf").poly(lf, "$stem")
    part(r, J, "stem_2").poly(stem_quad(P, J, J["stem_2"], J["stem_3"]), "$stem")
    part(r, J, "stem_3").poly(stem_quad(P, J, J["stem_3"], J["bloom"], hi=6, k_hi=1.0), "$stem")
    part(r, J, "bloom")
    top = byy - H
    cup = [(bx - W * 0.55, byy), (bx - W * 0.95, byy - H * 0.3), (bx - W, byy - H * 0.62),
           (bx - W * 0.78, top), (bx - W * 0.3, byy - H * 0.72), (bx, top - 3), (bx + W * 0.3, byy - H * 0.72),
           (bx + W * 0.78, top), (bx + W, byy - H * 0.62), (bx + W * 0.95, byy - H * 0.3), (bx + W * 0.55, byy)]
    cup = [rnd(p) for p in cup]
    r.poly(cup, "$petal")
    r.poly([rnd((bx - W * 0.3, byy - H * 0.72)), rnd((bx, top - 1)), rnd((bx + W * 0.3, byy - H * 0.72)),
            rnd((bx, byy - H * 0.56))], "$petal.shade", stroke="none")
    _, dark = chord_split(cup, (bx - W * 0.2, byy + 2), (bx + W + 2, byy - H * 0.55), least=6)
    if dark:
        r.poly(dark, "$petal.shade", stroke="none")
    r.draw("open")
    for sgn, fill in ((-1, "$petal.shade"), (1, "$petal")):
        r.poly([rnd((bx, byy - 2)), rnd((bx + sgn * W * 0.75, byy - H * 0.15)), rnd((bx + sgn * W * 1.2, byy - H * 0.55)),
                rnd((bx + sgn * W * 1.15, top + 4)), rnd((bx + sgn * W * 0.55, byy - H * 0.62)),
                rnd((bx + sgn * W * 0.1, byy - H * 0.35))], fill)
    r.poly([rnd((bx - W * 0.7, byy - H * 0.3)), rnd((bx, byy - H * 0.95)), rnd((bx + W * 0.7, byy - H * 0.3))],
           "$petal.shade")
    r.poly([rnd((bx - W * 0.35, byy - H * 0.36)), rnd((bx + W * 0.35, byy - H * 0.36)),
            rnd((bx + W * 0.25, byy - H * 0.48)), rnd((bx - W * 0.25, byy - H * 0.48))], "$centre", stroke="none")
    front = [rnd((bx - W * 0.5, byy)), rnd((bx - W * 0.85, byy - H * 0.3)), rnd((bx - W * 0.5, byy - H * 0.55)),
             rnd((bx, byy - H * 0.32)), rnd((bx + W * 0.5, byy - H * 0.55)), rnd((bx + W * 0.85, byy - H * 0.3)),
             rnd((bx + W * 0.5, byy))]
    r.poly(front, "$petal")
    _, dk = chord_split(front, (bx - W * 0.1, byy + 2), (bx + W + 2, byy - H * 0.4), least=6)
    if dk:
        r.poly(dk, "$petal.shade", stroke="none")
    r.draw()


def draw_professional(r, J, P):
    H, W = P["H"], P["W"]
    (bx, byy) = J["bloom"]
    part(r, J, "stem_1").poly(stem_quad(P, J, J["stem_1"], J["stem_2"]), "$stem")
    l2 = leaf_pts(J["leaf_2"], P["L2"], P["LW2"], P["LA2"], k=10, tip=0.5)
    part(r, J, "leaf_2").poly(l2, "$stem.shade", smooth=True)
    lf = leaf_pts(J["leaf"], P["L"], P["LW"], P["LA"], k=10, tip=0.5)
    part(r, J, "leaf").poly(lf, "$stem", smooth=True)
    r.poly(lf[11:], "$stem.shade", stroke="none")
    part(r, J, "stem_2").poly(stem_quad(P, J, J["stem_2"], J["stem_3"]), "$stem")
    part(r, J, "stem_3").poly(stem_quad(P, J, J["stem_3"], J["bloom"], hi=4, k_hi=1.0), "$stem")
    part(r, J, "bloom")
    top = byy - H
    r.poly(petal_pts((bx, byy - H * 0.25), (bx + 1, top - 1), W * 1.3, k=10, belly=0.45), "$petal.shade",
           smooth=True)
    r.poly(petal_pts((bx + 2, byy), (bx - W * 0.68, top + 2), W * 1.25, k=10, belly=0.42), "$petal", smooth=True)
    r.poly(petal_pts((bx - 2, byy), (bx + W * 0.7, top + 3), W * 1.25, k=10, belly=0.42), "$petal", smooth=True)
    fr = petal_pts((bx, byy + 0.5), (bx + 0.5, top + H * 0.16), W * 1.3, k=10, belly=0.45)
    r.poly(fr, "$petal", smooth=True)
    r.poly([rnd((bx + W * 0.25, byy - 2)), rnd((bx + W * 0.62, byy - H * 0.3)), rnd((bx + W * 0.66, byy - H * 0.68)),
            rnd((bx + W * 0.42, byy - H * 0.5)), rnd((bx + W * 0.12, byy - H * 0.12))], "$petal.shade",
           smooth=True, stroke="none")
    r.ellipse(bx - W * 0.38, byy - H * 0.55, W * 0.1, H * 0.17, "$petal.light", rotate=12, stroke="none")
    r.draw("open")
    r.poly(petal_pts((bx, byy - 2), (bx - W * 1.35, top + H * 0.2), W * 1.15, k=10, belly=0.45), "$petal.shade",
           smooth=True)
    r.poly(petal_pts((bx, byy - 2), (bx + W * 1.35, top + H * 0.22), W * 1.15, k=10, belly=0.45), "$petal",
           smooth=True)
    r.poly(petal_pts((bx, byy - H * 0.15), (bx + 1, top + 2), W * 1.1, k=10, belly=0.4), "$petal.shade",
           smooth=True)
    for dx in (-0.3, 0.0, 0.3):
        r.ellipse(bx + W * dx, byy - H * 0.5 + abs(dx) * 6, W * 0.09, H * 0.08, "$centre", stroke="none")
    r.poly(petal_pts((bx + 2, byy + 0.5), (bx - W * 0.6, top + H * 0.5), W * 1.05, k=10, belly=0.45), "$petal",
           smooth=True)
    r.poly(petal_pts((bx - 2, byy + 0.5), (bx + W * 0.62, top + H * 0.48), W * 1.05, k=10, belly=0.45), "$petal",
           smooth=True)
    r.ellipse(bx - W * 0.42, byy - H * 0.3, W * 0.09, H * 0.12, "$petal.light", rotate=30, stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"petal": "#e8443a", "centre": "#4a3a2a", "stem": "#5cc46a", "line": "#5a1410"},
    "simple": {"petal": "#e8443a", "centre": "#4a3a2a", "stem": "#5cc46a", "line": "#8c2620"},
    "professional": {"petal": "#c94a3f", "centre": "#3a2e26", "stem": "#4e9a58", "line": "#501d19"},
}
VARIANTS = {
    "rounded": {"pink": {"petal": "#ff8fa3", "line": "#5a1a28"}, "yellow": {"petal": "#ffd23f", "line": "#5a4410"},
                "orange": {"petal": "#ff7a2e", "line": "#5a2410"}, "purple": {"petal": "#9b6bff", "line": "#2e1a5a"},
                "white": {"petal": "#fdfbf4", "line": "#5a5448"}},
    "simple": {"pink": {"petal": "#ff8fa3", "line": "#8a3346"}, "yellow": {"petal": "#ffd23f", "line": "#866814"},
               "orange": {"petal": "#ff9a2e", "line": "#8a4a12"}, "purple": {"petal": "#9b6bff", "line": "#4d2f8a"},
               "white": {"petal": "#fdfbf4", "line": "#7a7466"}},
    "professional": {"pink": {"petal": "#e08a9c", "line": "#5a2733"},
                     "yellow": {"petal": "#e2b843", "line": "#5a4a1b"},
                     "orange": {"petal": "#d9843a", "line": "#573316"},
                     "purple": {"petal": "#7b5ea8", "line": "#322545"},
                     "white": {"petal": "#f6f3ea", "line": "#55524a"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat egg cup with three soft petal tips on a chunky pill stem, fat soft leaves",
        "simple": "a faceted cup with a three-point crown, straight chord shade, kite leaves",
        "professional": "a tall cup of overlapping pointed petals with shade and gloss, slim stem, curved leaves"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Tulip", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("closed", {"bloom": {"swap": "plain"}})
    r.state("open", {"bloom": {"swap": "open"}})
    r.data["merge_outline"] = ["stem_1", "stem_2", "stem_3", "leaf", "leaf_2"]
    for value, cols in VARIANTS[style].items():
        r.variant("colour", value, colours=cols)
    r.data["description"] = (f"{style.capitalize()} tulip, side view: {LOOK[style]}; stem_1 planted at the "
                             "ground with the two leaves on it, stem_2 / stem_3 and the bloom trail as it sways; "
                             "states closed (cup) / open (petals splayed); colour variants pink / yellow / orange "
                             "/ purple / white (red default).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "tulip"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"tulip-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
