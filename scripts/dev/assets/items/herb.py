#!/usr/bin/env python3
"""Herb in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making assets
prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style). A green herb sprig standing on its
cut end: a slim, gently curved stem with three opposite leaf pairs that get smaller towards the top and one
tip leaf.

    python scripts/dev/assets/items/herb.py                        # every style: check sheets
    python scripts/dev/assets/items/herb.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the stem. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split  # noqa: E402

META = dict(id="herb", name="herb", emoji="1F33F", group="animals_nature", subgroup="plant-other", tier=1,
            tags=["herb", "sprig", "basil", "mint", "plant", "leaves", "cooking", "garden", "nature"], kind="plant",
            template="plant", size_cm=15, drawn="side", main="leaf",
            aliases=["sprig", "herbs", "basil", "mint", "leafy sprig"])

SKELETON = {
    "roots": (None, 0, None), "stem_1": ("roots", 0, None), "stem_2": ("stem_1", 0, 0.1),
    "stem_3": ("stem_2", 0, 0.15),
    "leaf_1a": ("stem_1", -1, 0.2), "leaf_1b": ("stem_1", 1, 0.2),
    "leaf_2a": ("stem_2", -1, 0.25), "leaf_2b": ("stem_2", 1, 0.25),
    "leaf_3a": ("stem_3", -1, 0.3), "leaf_3b": ("stem_3", 1, 0.3),
    "leaf": ("stem_3", 1, 0.3),
}
STD = {"stem_1": "stem_1", "stem_2": "stem_2", "stem_3": "stem_3", "leaf": "leaf"}

PROPS = {
    "rounded": {"sw": 11, "st": 7, "ny": [44, 86, 118, 132], "nx": [1, 4, 3, 2], "L": [46, 40, 31, 34],
                "W": [28, 25, 20, 22], "a": [22, 30, 40]},
    "simple": {"sw": 8, "st": 5, "ny": [46, 88, 122, 136], "nx": [1, 4, 3, 2], "L": [46, 40, 31, 34],
               "W": [24, 21, 17, 19], "a": [22, 30, 40]},
    "professional": {"sw": 5.5, "st": 3.2, "ny": [48, 92, 128, 142], "nx": [1, 4, 3, 2], "L": [44, 38, 30, 32],
                     "W": [21, 19, 15, 16], "a": [24, 32, 42]},
}


def joints(P):
    ny, nx = P["ny"], P["nx"]
    J = {"roots": (0, 0), "stem_1": (0, -6), "stem_2": (nx[0], -ny[0] + 6), "stem_3": (nx[1], -ny[1] + 6)}
    for i in range(3):
        J[f"leaf_{i + 1}a"] = (nx[i] - 1, -ny[i])
        J[f"leaf_{i + 1}b"] = (nx[i] + 1, -ny[i])
    J["leaf"] = (nx[3], -ny[3])
    return J


def part(r, J, pid):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag)


def leaf_specs(J, P):
    """(part id, root, length, width, angle in degrees: 0 = right, -90 = up) for every leaf."""
    out = []
    for i in range(3):
        a = P["a"][i]
        out.append((f"leaf_{i + 1}a", J[f"leaf_{i + 1}a"], P["L"][i] * 0.94, P["W"][i] * 0.94, -180 + a))
        out.append((f"leaf_{i + 1}b", J[f"leaf_{i + 1}b"], P["L"][i], P["W"][i], -a))
    out.append(("leaf", J["leaf"], P["L"][3], P["W"][3], -84))
    return out


def axis(at, length, deg, t, off=0.0):
    a = math.radians(deg)
    return (round(at[0] + math.cos(a) * length * t - math.sin(a) * off, 2),
            round(at[1] + math.sin(a) * length * t + math.cos(a) * off, 2))


def smooth_leaf(at, length, width, deg, k=12, stalk=0.16):
    """A pointed oval herb leaf from its root at ``at``: widest a little below the middle, narrowing to a short
    stalk and a soft point; evenly spaced points (smooth polys)."""
    pts = []
    for side in (1, -1):
        rng = range(k + 1) if side == 1 else range(k - 1, 0, -1)
        for j in rng:
            t = j / k
            w = width / 2 * math.sin(math.pi * t ** 0.85) ** 0.9
            w = max(w, width * stalk / 2 * (1 - t))
            pts.append(axis(at, length, deg, t, w * side))
    out = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 0.6:
            out.append(p)
    return out


def draw_rounded(r, J, P):
    sw, st = P["sw"] / 2, P["st"] / 2
    ny, nx = P["ny"], P["nx"]
    wid = [sw, sw - (sw - st) * 0.35, sw - (sw - st) * 0.7, st]
    part(r, J, "roots").capsule([0, -sw], [0, -12], sw, sw, "$stem")
    part(r, J, "stem_1").capsule([0, -8], [nx[0], -ny[0]], wid[0], wid[1], "$stem")
    part(r, J, "stem_2").capsule([nx[0], -ny[0] + 4], [nx[1], -ny[1]], wid[1], wid[2], "$stem")
    part(r, J, "stem_3").capsule([nx[1], -ny[1] + 4], [nx[3], -ny[3] + 6], wid[2], wid[3], "$stem")
    for pid, at, ln, wd, deg in leaf_specs(J, P):
        fill = "$leaf.shade" if pid.endswith("a") else "$leaf"
        part(r, J, pid).poly(smooth_leaf(at, ln, wd, deg), fill, smooth=True)


def facet_leaf(at, length, width, deg):
    """Straight-sided leaf: short stalk, two shoulders, a sharp tip (8 corners)."""
    prof = [(0.0, 0.07), (0.22, 0.4), (0.55, 0.5), (0.82, 0.3), (1.0, 0.0)]
    side1 = [axis(at, length, deg, t, width * w) for t, w in prof]
    side2 = [axis(at, length, deg, t, -width * w) for t, w in prof[:-1]]
    return side1 + side2[::-1]


def draw_simple(r, J, P):
    sw, st = P["sw"] / 2, P["st"] / 2
    ny, nx = P["ny"], P["nx"]
    wid = [sw, sw - (sw - st) * 0.35, sw - (sw - st) * 0.7, st]
    part(r, J, "roots").poly([[-sw, 0], [-sw, -14], [sw, -14], [sw, 0]], "$stem")
    part(r, J, "stem_1").poly([[-wid[0], -8], [nx[0] - wid[1], -ny[0]], [nx[0] + wid[1], -ny[0]], [wid[0], -8]],
                              "$stem")
    part(r, J, "stem_2").poly([[nx[0] - wid[1], -ny[0] + 5], [nx[1] - wid[2], -ny[1]], [nx[1] + wid[2], -ny[1]],
                               [nx[0] + wid[1], -ny[0] + 5]], "$stem")
    part(r, J, "stem_3").poly([[nx[1] - wid[2], -ny[1] + 5], [nx[3] - wid[3], -ny[3] + 6],
                               [nx[3] + wid[3], -ny[3] + 6], [nx[1] + wid[2], -ny[1] + 5]], "$stem")
    for pid, at, ln, wd, deg in leaf_specs(J, P):
        pts = facet_leaf(at, ln, wd, deg)
        part(r, J, pid).poly(pts, "$leaf")
        lo = chord_split(pts, axis(at, ln, deg, -0.2), axis(at, ln, deg, 1.2), least=4)
        if pid == "leaf":
            dark = max(lo, key=lambda q: sum(x for x, _ in q) / len(q) if q else -1e9)
        else:
            dark = max(lo, key=lambda q: sum(y for _, y in q) / len(q) if q else -1e9)
        if dark:
            r.poly(dark, "$leaf.shade", stroke="none")


def draw_professional(r, J, P):
    sw, st = P["sw"] / 2, P["st"] / 2
    ny, nx = P["ny"], P["nx"]
    wid = [sw, sw - (sw - st) * 0.35, sw - (sw - st) * 0.7, st]

    def seg(x0, y0, x1, y1, w0, w1):
        mx, my = (x0 + x1) / 2 + 1.2, (y0 + y1) / 2
        wm = (w0 + w1) / 2
        return [[x0 - w0, y0], [mx - wm, my], [x1 - w1, y1], [x1 + w1, y1], [mx + wm, my], [x0 + w0, y0]]

    part(r, J, "roots").poly([[-sw, 0], [-sw, -14], [sw, -14], [sw, 0]], "$stem")
    part(r, J, "stem_1").poly(seg(0, -8, nx[0], -ny[0], wid[0], wid[1]), "$stem", smooth=True)
    part(r, J, "stem_2").poly(seg(nx[0], -ny[0] + 5, nx[1], -ny[1], wid[1], wid[2]), "$stem", smooth=True)
    part(r, J, "stem_3").poly(seg(nx[1], -ny[1] + 5, nx[3], -ny[3] + 6, wid[2], wid[3]), "$stem", smooth=True)
    k = 14
    for pid, at, ln, wd, deg in leaf_specs(J, P):
        pts = smooth_leaf(at, ln, wd, deg, k=k)
        part(r, J, pid).poly(pts, "$leaf", smooth=True)
        if pid == "leaf" or deg > -90:
            half = pts[:k + 1]
        else:
            half = pts[k:] + pts[:1]
        r.poly(half, "$leaf.shade", stroke="none")
        a0, a1 = axis(at, ln, deg, 0.08, 0.5), axis(at, ln, deg, 0.8, 0.3)
        b1, b0 = axis(at, ln, deg, 0.8, -0.3), axis(at, ln, deg, 0.08, -0.5)
        r.poly([a0, a1, axis(at, ln, deg, 0.9), b1, b0], "$leaf.shade", stroke="none")
        lit = 1 if (pid != "leaf" and deg <= -90) else -1
        cx, cy = axis(at, ln, deg, 0.45, lit * wd * 0.22)
        r.ellipse(cx, cy, ln * 0.18, max(wd * 0.07, 1.5), "$leaf.light", rotate=deg, stroke="none")


COLOURS = {
    "rounded": {"leaf": "#5cc46a", "stem": "#4aa858", "line": "#1f4a24"},
    "simple": {"leaf": "#5cc46a", "stem": "#4aa858", "line": "#297032"},
    "professional": {"leaf": "#4e9a58", "stem": "#468a4f", "line": "#1f3e23"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat pill stem, fat soft leaves with the back ones in the shade tone",
        "simple": "tapered-quad stem, faceted leaves each cut by a straight midrib shade",
        "professional": "slim curved stem, smooth pointed leaves with shade half, midrib crease and light streak"}


def states(r):
    # fresh: as drawn; wilted: the top bows over and the leaves hang; folded: the leaves close up along the
    # stem
    leaves = [p for p in SKELETON if p.startswith("leaf")]
    r.state("fresh", {"stem_2": {"rotate": 0}, "stem_3": {"rotate": 0}, **{p: {"rotate": 0} for p in leaves}})
    wilt = {"stem_2": {"rotate": 20}, "stem_3": {"rotate": 38}}
    for p in leaves:
        wilt[p] = {"rotate": 34 if p == "leaf" else (-44 if p.endswith("a") else 46)}
    r.state("wilted", wilt)
    fold = {"stem_2": {"rotate": 0}, "stem_3": {"rotate": 0}}
    for p in leaves:
        fold[p] = {"rotate": 0 if p == "leaf" else (30 if p.endswith("a") else -30)}
    r.state("folded", fold)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Herb", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    states(r)
    r.data["merge_outline"] = [p for p in SKELETON if p != "roots"]
    r.data["description"] = (f"{style.capitalize()} herb sprig, side view: {LOOK[style]}; the cut stem end (roots) "
                             "stays planted, stem_1 -> stem_3 sway up the sprig, each with an opposite leaf pair "
                             "(leaf_Na back, leaf_Nb front), the tip leaf (leaf) crowns it; states fresh / wilted "
                             "(top bows, leaves hang) / folded (leaves close up along the stem).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "herb"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"herb-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
