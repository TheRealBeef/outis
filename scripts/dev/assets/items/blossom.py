#!/usr/bin/env python3
"""blossom (a single showy five-petal flower, emoji 1F33C) in rounded / simple / professional from one shared
structure (Manual/Agent/Guides/Making assets prompt): SKELETON, PROPS per style, draw_<style>(r, J, P),
build(style). Apart from the scenery `flower` (an eight-petal daisy): five broad petals, a golden throat
round the centre, two leaves; states open / bud / wilted.

    python scripts/dev/assets/items/blossom.py                        # every style: check sheets
    python scripts/dev/assets/items/blossom.py --style simple --save  # check, save when all clear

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

META = dict(id="blossom", name="blossom", emoji="1F33C", group="animals_nature", subgroup="plant-flower",
            tags=["blossom", "flower", "bloom", "primrose", "plant", "nature", "spring"], kind="plant",
            template="plant", size_cm=30, drawn="side", main="petal", tier=1,
            aliases=["bloom", "yellow flower", "primrose"])

SKELETON = {
    "stem_1": (None, 0, None), "leaf_2": ("stem_1", -1, 0.12), "leaf": ("stem_1", 1, 0.15),
    "stem_2": ("stem_1", 0, 0.1), "bloom": ("stem_2", 2, 0.2),
}
STD = {"stem_1": "stem_1", "stem_2": "stem_2", "leaf": "leaf", "bloom": "bloom"}

PROPS = {
    "rounded": {"by": 108, "R": 42, "rc": 12, "rt": 19, "sw": 11, "st": 9, "bx": 4, "sj": 52, "ll": 40, "lw": 20},
    "simple": {"by": 112, "R": 40, "rc": 11, "rt": 18, "sw": 9, "st": 7, "bx": 3, "sj": 54, "ll": 40, "lw": 18},
    "professional": {"by": 124, "R": 36, "rc": 8.5, "rt": 15, "sw": 5.5, "st": 4, "bx": 5, "sj": 60, "ll": 42,
                     "lw": 15},
}


def joints(P):
    return {"stem_1": (0, 0), "stem_2": (P["bx"] * 0.35, -P["sj"]), "leaf": (0.5, -P["sj"] * 0.36),
            "leaf_2": (-0.5, -P["sj"] * 0.26), "bloom": (P["bx"], -P["by"])}


def part(r, J, pid):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag)


def polar(cx, cy, rr, deg):
    a = math.radians(deg)
    return (round(cx + rr * math.cos(a), 2), round(cy + rr * math.sin(a), 2))


def local(cx, cy, deg, pts, k):
    """Petal points given as (radial u, tangential v) in petal-reach units k, turned to angle deg round (cx, cy)."""
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return [(round(cx + (u * c - v * s) * k, 2), round(cy + (u * s + v * c) * k, 2)) for u, v in pts]


def leaf_pts(at, length, width, deg, tip=0.5, k=9):
    """Smooth lance leaf from its root at `at`, `length` long at `deg` (0 = right, -90 = up)."""
    x0, y0 = at
    a = math.radians(deg)
    ux, uy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    pts = []
    for side in (1, -1):
        for j in (range(k + 1) if side == 1 else range(k, -1, -1)):
            t = j / k
            w = width / 2 * math.sin(math.pi * min(1.0, t ** 0.8)) * (1 - tip * t ** 3)
            pts.append((round(x0 + ux * length * t + nx * w * side, 2), round(y0 + uy * length * t + ny * w * side, 2)))
    out = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 0.5:
            out.append(p)
    if math.dist(out[0], out[-1]) < 0.5:
        out.pop()
    return out


ANGLES = [-90 + 72 * i for i in range(5)]


def draw_rounded(r, J, P):
    (x2, y2), (bx, by) = J["stem_2"], J["bloom"]
    sw, st = P["sw"] / 2, P["st"] / 2
    part(r, J, "stem_1").capsule([0, -sw], [x2, y2 - 1], sw, st + 0.6, "$stem")
    part(r, J, "leaf_2").poly(even(leaf_pts(J["leaf_2"], P["ll"] * 0.85, P["lw"] * 0.9, -150), 3), "$stem.shade",
                              smooth=True)
    part(r, J, "leaf").poly(even(leaf_pts(J["leaf"], P["ll"], P["lw"], -32), 3), "$stem", smooth=True)
    part(r, J, "stem_2").capsule([x2, y2 + 4], [bx, by + P["rc"]], st + 0.6, st, "$stem")
    _bloom_rounded(r, J, P)
    r.draw("bud")
    _bud_rounded(r, J, P)
    r.draw()


def _bloom_rounded(r, J, P):
    bx, by = J["bloom"]
    part(r, J, "bloom")
    R = P["R"]
    for a in ANGLES:
        px, py = polar(bx, by, R * 0.56, a)
        r.ellipse(px, py, R * 0.46, R * 0.43, "$petal", rotate=a)
    r.circle(bx, by, P["rt"] * 0.95, "$throat", stroke="none")
    r.circle(bx, by, P["rc"], "$centre", stroke="none")
    r.poly(crescent(bx, by, P["rc"] - 1.5, P["rc"] - 1.5, -20, 150, P["rc"] * 0.45), "$centre.shade",
           smooth=True, stroke="none")


def _bud_rounded(r, J, P):
    bx, by = J["bloom"]
    cy = by + P["rc"] - 14
    r.ellipse(bx, cy, 11, 17, "$petal")
    cup = [(bx - 12, cy + 2), (bx - 7, cy - 6), (bx - 3, cy + 1), (bx, cy - 8), (bx + 3, cy + 1), (bx + 7, cy - 6),
           (bx + 12, cy + 2), (bx + 8, cy + 14), (bx, cy + 18), (bx - 8, cy + 14)]
    r.poly(even(cup, 2.5), "$stem", smooth=True)


PETAL_S = [(0.14, -0.1), (0.5, -0.33), (0.84, -0.36), (1.0, -0.16), (0.88, 0.0), (1.0, 0.16), (0.84, 0.36),
           (0.5, 0.33), (0.14, 0.1)]


def draw_simple(r, J, P):
    (x2, y2), (bx, by) = J["stem_2"], J["bloom"]
    sw, st = P["sw"] / 2, P["st"] / 2
    part(r, J, "stem_1").poly([[-sw, 0], [x2 - st - 0.6, y2 - 2], [x2 + st + 0.6, y2 - 2], [sw, 0]], "$stem")
    lx, ly = J["leaf_2"]
    part(r, J, "leaf_2").poly([[lx + 2, ly + 4], [lx - 14, ly - 4], [lx - 34, ly - 20], [lx - 18, ly - 18],
                               [lx + 1, ly - 3]], "$stem.shade")
    lx, ly = J["leaf"]
    part(r, J, "leaf").poly([[lx - 2, ly + 4], [lx + 14, ly - 10], [lx + 36, ly - 26], [lx + 22, ly - 4],
                             [lx + 2, ly + 6]], "$stem")
    r.poly([[lx + 14, ly - 10], [lx + 36, ly - 26], [lx + 22, ly - 4], [lx + 6, ly + 4]], "$stem.shade",
           stroke="none")
    part(r, J, "stem_2").poly([[x2 - st - 0.6, y2 + 4], [bx - st, by + P["rc"]], [bx + st, by + P["rc"]],
                               [x2 + st + 0.6, y2 + 4]], "$stem")
    part(r, J, "bloom")
    R = P["R"]
    a, b = (bx - R * 0.35, by + R), (bx + R, by - R * 0.15)
    petals = [local(bx, by, ang, PETAL_S, R) for ang in ANGLES]
    for pts in petals:
        r.poly(pts, "$petal")
    for pts in petals:
        _, dark = chord_split(pts, a, b, least=6)
        if dark:
            r.poly(dark, "$petal.shade", stroke="none")
    throat = [polar(bx, by, P["rt"] * (1.0 if i % 2 == 0 else 0.62), -90 + 36 * i) for i in range(10)]
    r.poly(throat, "$throat", stroke="none")
    disc = [polar(bx, by, P["rc"], 360 * i / 8 + 22.5) for i in range(8)]
    r.poly(disc, "$centre", stroke="none")
    _, dd = chord_split(disc, (bx - P["rc"] * 0.3, by + P["rc"]), (bx + P["rc"], by - P["rc"] * 0.1), least=3)
    if dd:
        r.poly(dd, "$centre.shade", stroke="none")
    r.draw("bud")
    cy = by + P["rc"] - 14
    bud = [(bx, cy - 19), (bx + 9, cy - 9), (bx + 11, cy + 4), (bx - 11, cy + 4), (bx - 9, cy - 9)]
    r.poly(bud, "$petal")
    _, dark = chord_split(bud, (bx + 1, cy + 6), (bx + 6, cy - 20), least=3)
    if dark:
        r.poly(dark, "$petal.shade", stroke="none")
    r.poly([(bx - 12, cy + 1), (bx - 7, cy - 7), (bx - 3, cy + 1), (bx, cy - 9), (bx + 3, cy + 1), (bx + 7, cy - 7),
            (bx + 12, cy + 1), (bx + 7, cy + 15), (bx - 7, cy + 15)], "$stem")
    r.draw()


PETAL_P = [(0.12, -0.08), (0.3, -0.26), (0.55, -0.36), (0.8, -0.36), (0.96, -0.22), (1.0, -0.08), (0.9, 0.0),
           (1.0, 0.08), (0.96, 0.22), (0.8, 0.36), (0.55, 0.36), (0.3, 0.26), (0.12, 0.08)]


def draw_professional(r, J, P):
    (x2, y2), (bx, by) = J["stem_2"], J["bloom"]
    sw, st = P["sw"] / 2, P["st"] / 2
    part(r, J, "stem_1").poly([[-sw, 0], [-sw * 0.85, y2 / 2], [x2 - st - 0.4, y2 - 2], [x2 + st + 0.4, y2 - 2],
                               [sw * 0.85, y2 / 2], [sw, 0]], "$stem", smooth=True)
    blade = leaf_pts(J["leaf_2"], P["ll"] * 0.85, P["lw"] * 0.9, -152, tip=0.8)
    part(r, J, "leaf_2").poly(blade, "$stem.shade", smooth=True)
    blade = leaf_pts(J["leaf"], P["ll"], P["lw"], -36, tip=0.8)
    part(r, J, "leaf").poly(blade, "$stem", smooth=True)
    half = len(blade) // 2
    r.poly(blade[:half + 1], "$stem.shade", smooth=True, stroke="none")
    lx, ly = J["leaf"]
    r.poly(leaf_pts((lx + 3, ly - 2), P["ll"] * 0.78, 1.6, -36, tip=0.3), "$stem.light", smooth=True,
           stroke="none")
    part(r, J, "stem_2").poly([[x2 - st - 0.4, y2 + 5], [(x2 + bx) / 2 - st * 0.9, (y2 + by) / 2],
                               [bx - st * 0.8, by + 6], [bx + st * 0.8, by + 6], [(x2 + bx) / 2 + st * 0.9, (y2 + by) / 2],
                               [x2 + st + 0.4, y2 + 5]], "$stem", smooth=True)
    part(r, J, "bloom")
    R = P["R"]
    order = [2, 3, 4, 0, 1]
    for i in order:
        ang = ANGLES[i] + 4
        pts = local(bx, by, ang, PETAL_P, R)
        r.poly(even(pts, 2.2), "$petal", smooth=True)
        if i in (1, 2):
            sh = local(bx, by, ang, [(0.2, 0.05), (0.5, 0.0), (0.84, 0.03), (0.93, 0.2), (0.78, 0.32),
                                     (0.55, 0.32), (0.3, 0.22)], R)
            r.poly(even(sh, 2.2), "$petal.shade", smooth=True, stroke="none")
        vein = local(bx, by, ang, [(0.3, -0.025), (0.72, -0.012), (0.74, 0.0), (0.72, 0.012), (0.3, 0.025)], R)
        r.poly(vein, "$petal.shade", stroke="none")
        if i == 4:
            g = local(bx, by, ang, [(0.45, -0.18), (0.75, -0.24), (0.78, -0.17), (0.48, -0.1)], R)
            r.poly(g, "$petal.light", smooth=True, stroke="none")
    throat = [polar(bx, by, P["rt"] * (1.0 if i % 2 == 0 else 0.66), -86 + 36 * i) for i in range(10)]
    r.poly(even(throat, 2), "$throat", smooth=True, stroke="none")
    r.circle(bx, by, P["rc"], "$centre")
    r.poly(crescent(bx, by, P["rc"] - 1, P["rc"] - 1, -10, 160, P["rc"] * 0.45), "$centre.shade", smooth=True,
           stroke="none")
    r.ellipse(bx - P["rc"] * 0.35, by - P["rc"] * 0.45, P["rc"] * 0.42, P["rc"] * 0.15, "$centre.light",
              rotate=-30, stroke="none")
    r.draw("bud")
    cy = by + P["rc"] - 12
    bud = [(bx, cy - 20), (bx + 6, cy - 14), (bx + 9, cy - 3), (bx + 8, cy + 5), (bx - 8, cy + 5), (bx - 9, cy - 3),
           (bx - 6, cy - 14)]
    r.poly(even(bud, 2), "$petal", smooth=True)
    r.poly(even([(bx + 1, cy - 18), (bx + 6, cy - 12), (bx + 8, cy - 2), (bx + 7, cy + 4), (bx + 2, cy + 4)], 2),
           "$petal.shade", smooth=True, stroke="none")
    r.poly(even([(bx - 10, cy + 1), (bx - 5, cy - 9), (bx - 3, cy - 1), (bx, cy - 11), (bx + 3, cy - 1),
                 (bx + 5, cy - 9), (bx + 10, cy + 1), (bx + 6, cy + 11), (bx - 6, cy + 11)], 2), "$stem",
           smooth=True)
    r.draw()


COLOURS = {
    "rounded": {"petal": "#ffd23f", "throat": "#f0a020", "centre": "#e8642a", "stem": "#5cc46a", "line": "#5a4410"},
    "simple": {"petal": "#ffd23f", "throat": "#f0a020", "centre": "#c96a2b", "stem": "#5cc46a", "line": "#866814"},
    "professional": {"petal": "#e2b843", "throat": "#d9843a", "centre": "#a9562f", "stem": "#4e9a58",
                     "line": "#5a4a1b"},
}
VARIANTS = {
    "rounded": {"white": {"petal": "#fdfbf4"}, "pink": {"petal": "#ff8fa3", "line": "#5a1a28"}},
    "simple": {"white": {"petal": "#fdfbf4"}, "pink": {"petal": "#ff8fa3", "line": "#8a3346"}},
    "professional": {"white": {"petal": "#f6f3ea"}, "pink": {"petal": "#e08a9c", "line": "#5a2733"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "five fat round petals, a soft golden throat, a button centre on a pill stem",
        "simple": "five flat-ended notched petals, a faceted throat star, octagon centre, one straight chord shade",
        "professional": "five broad notched petals in a pinwheel with shade and gloss, domed centre, slim stem"}


def states(r):
    """open (as drawn) / bud (the head swaps to a sepal-cupped bud) / wilted (the upper stem droops the head)."""
    r.state("open", {"bloom": {"swap": "plain", "rotate": 0}, "stem_2": {"rotate": 0}})
    r.state("bud", {"bloom": {"swap": "bud", "rotate": 0}, "stem_2": {"rotate": 0}})
    r.state("wilted", {"bloom": {"swap": "plain", "rotate": 26}, "stem_2": {"rotate": 30}})


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Blossom", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.data["merge_outline"] = ["stem_1", "stem_2", "leaf", "leaf_2"]
    states(r)
    for value, cols in VARIANTS[style].items():
        r.variant("colour", value, colours=cols)
    r.data["description"] = (f"{style.capitalize()} blossom (single five-petal flower), side view: {LOOK[style]}; "
                             "stem_1 planted at the ground with the leaves, stem_2 and the bloom trail as it sways; "
                             "states open / bud / wilted; colour variants white / pink (yellow default).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "blossom"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"blossom-{name}-sheet{'-' + a.tag if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
