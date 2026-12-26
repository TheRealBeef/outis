#!/usr/bin/env python3
"""Seedling in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making assets
prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style). A young sprout: a short curved stem
out of a little soil mound, two seed leaves fanning up at the top.

    python scripts/dev/assets/items/seedling.py                        # every style: check sheets
    python scripts/dev/assets/items/seedling.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the stem. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet  # noqa: E402

META = dict(id="seedling", name="seedling", emoji="1F331", group="animals_nature", subgroup="plant-other", tier=1,
            tags=["seedling", "sprout", "plant", "growth", "garden", "nature", "spring"], kind="plant",
            template="plant", size_cm=8, drawn="side", main="leaf",
            aliases=["sprout", "young plant", "shoot"])

SKELETON = {
    "roots": (None, 3, None), "stem_1": ("roots", 0, None), "stem_2": ("stem_1", 0, 0.1),
    "leaf_2": ("stem_2", -1, 0.25), "leaf": ("stem_2", 1, 0.2),
}
STD = {"stem_1": "stem_1", "stem_2": "stem_2", "leaf": "leaf"}

PROPS = {
    "rounded": {"mw": 34, "mh": 20, "ty": 78, "sw": 12, "st": 10, "tx": 3, "L": 48, "W": 32, "a": 28},
    "simple": {"mw": 32, "mh": 18, "ty": 82, "sw": 9, "st": 7, "tx": 3, "L": 46, "W": 28, "a": 26},
    "professional": {"mw": 28, "mh": 14, "ty": 92, "sw": 6, "st": 4.4, "tx": 4, "L": 44, "W": 24, "a": 24},
}


def joints(P):
    ty, tx = P["ty"], P["tx"]
    return {"roots": (0, 0), "stem_1": (0, -P["mh"] * 0.5), "stem_2": (tx * 0.45, -ty * 0.52), "leaf": (tx + 1, -ty),
            "leaf_2": (tx - 1, -ty)}


def part(r, J, pid):
    parent, z, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=STD.get(pid), z=z, lag=lag)


def leaf_pts(at, length, width, deg, k=10, tip=0.35, root=0.18):
    """A seed leaf from its root at ``at``, ``length`` long at ``deg`` (0 = right, -90 = up): a wide oval that
    narrows to a short stalk at the root and a soft tip; evenly spaced points (smooth polys)."""
    x0, y0 = at
    a = math.radians(deg)
    ux, uy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    pts = []
    for side in (1, -1):
        rng = range(k + 1) if side == 1 else range(k, -1, -1)
        for j in rng:
            t = j / k
            w = width / 2 * (math.sin(math.pi * t) ** 0.8) * (1 - tip * t ** 4)
            w = max(w, width * root / 2 * (1 - t) ** 2)
            pts.append((round(x0 + ux * length * t + nx * w * side, 2), round(y0 + uy * length * t + ny * w * side, 2)))
    out = []
    for p in pts:
        if not out or math.dist(out[-1], p) > 0.5:
            out.append(p)
    if math.dist(out[0], out[-1]) < 0.5:
        out.pop()
    return out


def leaf_axis(at, length, deg, t):
    a = math.radians(deg)
    return (round(at[0] + math.cos(a) * length * t, 2), round(at[1] + math.sin(a) * length * t, 2))


def stem_line(J, P):
    """The stem's centre line: soil -> stem_2 -> top (a gentle S)."""
    (x1, y1), (x2, y2), (x3, y3) = (0, 0), J["stem_2"], J["leaf"]
    return (x1, y1), (x2, y2), (x3 - 1, y3)


def draw_rounded(r, J, P):
    mw, mh = P["mw"], P["mh"]
    dome = [(round(mw * math.cos(math.radians(a)), 2), round(-mh * 1.05 * math.sin(math.radians(a)), 2))
            for a in range(180, -1, -15)]
    part(r, J, "roots").poly(even(fillet([(-mw - 2, 0)] + dome[1:-1] + [(mw + 2, 0)], 6), 3), "$soil", smooth=True)
    (_, _), (x2, y2), (x3, y3) = stem_line(J, P)
    sw, st = P["sw"] / 2, P["st"] / 2
    part(r, J, "stem_1").capsule([0, -mh * 0.4], [x2, y2 - 4], sw, (sw + st) / 2, "$leaf")
    part(r, J, "stem_2").capsule([x2, y2 + 4], [x3, y3 + 2], (sw + st) / 2, st, "$leaf")
    L, W, a = P["L"], P["W"], P["a"]
    part(r, J, "leaf_2").poly(leaf_pts(J["leaf_2"], L * 0.92, W * 0.92, -180 + a), "$leaf", smooth=True)
    part(r, J, "leaf").poly(leaf_pts(J["leaf"], L, W, -a), "$leaf", smooth=True)


def facet_leaf(at, length, width, deg):
    """Straight-sided leaf: root, two shoulders, a blunt faceted tip (6 corners per side pair)."""
    a = math.radians(deg)
    ux, uy, nx, ny = math.cos(a), math.sin(a), -math.sin(a), math.cos(a)
    prof = [(0.0, 0.1), (0.25, 0.42), (0.6, 0.5), (0.88, 0.3), (1.0, 0.0)]
    x0, y0 = at
    side1 = [(x0 + ux * length * t + nx * width * w, y0 + uy * length * t + ny * width * w) for t, w in prof]
    side2 = [(x0 + ux * length * t - nx * width * w, y0 + uy * length * t - ny * width * w) for t, w in prof[:-1]]
    return [(round(x, 2), round(y, 2)) for x, y in side1 + side2[::-1]]


def draw_simple(r, J, P):
    mw, mh = P["mw"], P["mh"]
    mound = [(-mw, 0), (-mw * 0.78, -mh * 0.62), (-mw * 0.38, -mh), (mw * 0.38, -mh), (mw * 0.78, -mh * 0.62), (mw, 0)]
    part(r, J, "roots").poly(mound, "$soil")
    _, dark = chord_split(mound, (mw * 0.05, 0), (mw * 0.9, -mh * 1.2), least=6)
    if dark:
        r.poly(dark, "$soil.shade", stroke="none")
    (_, _), (x2, y2), (x3, y3) = stem_line(J, P)
    sw, st = P["sw"] / 2, P["st"] / 2
    sm = (sw + st) / 2
    part(r, J, "stem_1").poly([[-sw, -mh * 0.4], [x2 - sm, y2 - 6], [x2 + sm, y2 - 6], [sw, -mh * 0.4]], "$leaf")
    part(r, J, "stem_2").poly([[x2 - sm, y2 + 4], [x3 - st, y3 + 3], [x3 + st, y3 + 3], [x2 + sm, y2 + 4]], "$leaf")
    L, W, a = P["L"], P["W"], P["a"]
    for pid, ln, wd, deg in (("leaf_2", L * 0.92, W * 0.92, -180 + a), ("leaf", L, W, -a)):
        pts = facet_leaf(J[pid], ln, wd, deg)
        part(r, J, pid).poly(pts, "$leaf")
        p0, p1 = leaf_axis(J[pid], ln, deg, -0.2), leaf_axis(J[pid], ln, deg, 1.2)
        lo = chord_split(pts, p0, p1, least=4)
        dark = max(lo, key=lambda q: sum(y for _, y in q) / len(q) if q else -1e9)
        if dark:
            r.poly(dark, "$leaf.shade", stroke="none")


def draw_professional(r, J, P):
    mw, mh = P["mw"], P["mh"]
    part(r, J, "roots").path(f"M{-mw},0 C{-mw * 0.8},{-mh * 0.9} {-mw * 0.35},{-mh * 1.05} 0,{-mh} "
                             f"C{mw * 0.4},{-mh * 1.05} {mw * 0.8},{-mh * 0.85} {mw},0 Z", "$soil")
    r.path(f"M{mw * 0.15},0 C{mw * 0.45},{-mh * 0.35} {mw * 0.55},{-mh * 0.7} {mw * 0.42},{-mh * 0.93} "
           f"C{mw * 0.72},{-mh * 0.8} {mw * 0.86},{-mh * 0.5} {mw * 0.92},0 Z", "$soil.shade", stroke="none")
    (_, _), (x2, y2), (x3, y3) = stem_line(J, P)
    sw, st = P["sw"] / 2, P["st"] / 2
    sm = (sw + st) / 2
    part(r, J, "stem_1").poly([[-sw, -mh * 0.5], [(x2 - sm - sw) / 2, (y2 - mh * 0.5) / 2], [x2 - sm, y2 - 5],
                               [x2 + sm, y2 - 5], [(x2 + sm + sw) / 2, (y2 - mh * 0.5) / 2], [sw, -mh * 0.5]],
                              "$leaf", smooth=True)
    part(r, J, "stem_2").poly([[x2 - sm * 0.97, y2 + 5], [(x2 + x3) / 2 - (sm + st) / 2, (y2 + y3) / 2],
                               [x3 - st, y3 + 3], [x3 + st, y3 + 3], [(x2 + x3) / 2 + (sm + st) / 2, (y2 + y3) / 2],
                               [x2 + sm * 0.97, y2 + 5]], "$leaf", smooth=True)
    L, W, a = P["L"], P["W"], P["a"]
    for pid, ln, wd, deg in (("leaf_2", L * 0.92, W * 0.92, -180 + a), ("leaf", L, W, -a)):
        k = 16
        pts = leaf_pts(J[pid], ln, wd, deg, k=k)
        part(r, J, pid).poly(pts, "$leaf", smooth=True)
        half = pts[:k + 1] if deg > -90 else pts[k:] + pts[:1]
        r.poly(half, "$leaf.shade", stroke="none")
        s0, s1 = leaf_axis(J[pid], ln, deg, 0.3), leaf_axis(J[pid], ln, deg, 0.62)
        mx, my = (s0[0] + s1[0]) / 2, (s0[1] + s1[1]) / 2 - wd * 0.2
        r.ellipse(round(mx, 2), round(my, 2), ln * 0.17, wd * 0.07, "$leaf.light", rotate=deg, stroke="none")


COLOURS = {
    "rounded": {"leaf": "#5cc46a", "soil": "#b06a30", "line": "#1f4a24"},
    "simple": {"leaf": "#5cc46a", "soil": "#a86a38", "line": "#297032"},
    "professional": {"leaf": "#4e9a58", "soil": "#975f3c", "line": "#1f3e23"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat pill stem, two fat soft leaves, soft soil dome",
        "simple": "tapered-quad stem, faceted leaves with a straight midrib shade, faceted soil mound",
        "professional": "slim curved stem, smooth oval seed leaves with shade and light streak, low soil mound"}


def states(r):
    r.state("open", {"stem_2": {"rotate": 0}, "leaf": {"rotate": 0}, "leaf_2": {"rotate": 0}})
    r.state("folded", {"stem_2": {"rotate": 0}, "leaf": {"rotate": -42}, "leaf_2": {"rotate": 42}})
    r.state("droop", {"stem_2": {"rotate": 24}, "leaf": {"rotate": 38}, "leaf_2": {"rotate": -30}})


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Seedling", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    states(r)
    r.data["merge_outline"] = ["stem_1", "stem_2", "leaf", "leaf_2"]
    r.data["description"] = (f"{style.capitalize()} seedling, side view: {LOOK[style]}; the soil mound (roots) "
                             "stays planted, stem_1 sways from the soil, stem_2 and the two seed leaves (leaf, "
                             "leaf_2) trail it; states open / folded (leaves closed up) / droop (wilting).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "seedling"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"seedling-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
