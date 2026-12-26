#!/usr/bin/env python3
"""Potted plant (a leafy house plant in a terracotta pot) in rounded / simple / professional from one shared
structure (Manual/Agent/Guides/Making assets prompt): SKELETON, one shared leaf layout (LEAVES), PROPS per
style, draw_<style>(r, J, P), build(style).

- ``pot``: the still root part (the planted base, on y 0);
- ``stem_1``: the short core tuft at the soil (sways from its base); every leaf hangs off it at the soil point;
- ``stem_2`` middle tall leaf, ``stem_3`` right leaf, ``stem_4`` left leaf, ``stem_5`` back-left low leaf (far
  side, shade tone), ``leaf`` front low leaf draped over the rim (in front of the pot).

States: ``fresh`` (rest) and ``wilted`` (every leaf droops about its root). Variants: pot colour terracotta
(default) / white / blue.

    python scripts/dev/assets/items/potted_plant.py                        # every style: check sheets
    python scripts/dev/assets/items/potted_plant.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the pot. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, even, fillet  # noqa: E402

META = dict(id="potted_plant", name="potted plant", emoji="1FAB4", group="animals_nature", subgroup="plant-other",
            tags=["potted plant", "house plant", "plant", "pot", "leaves", "nature", "home", "office"],
            kind="plant", template="plant", size_cm={"h": 50, "w": 46}, drawn="side", main="leaf", tier=1,
            aliases=["house plant", "houseplant", "pot plant", "plant pot"])

SKELETON = {
    "pot": (None, 5, None, None),
    "stem_1": ("pot", 0, None, "stem_1"),
    "stem_5": ("stem_1", -3, 0.25, "stem_5"),
    "stem_4": ("stem_1", -1, 0.2, "stem_4"),
    "stem_3": ("stem_1", 1, 0.2, "stem_3"),
    "stem_2": ("stem_1", 2, 0.12, "stem_2"),
    "leaf": ("stem_1", 7, 0.3, "leaf"),
}
DRAW_ORDER = ["pot", "stem_1", "stem_5", "stem_4", "stem_3", "stem_2", "leaf"]

LEAVES = {
    "stem_2": (0.0, -93, 26, 70, 36),
    "stem_3": (3.0, -44, 18, 64, 32),
    "stem_4": (-3.0, -136, 18, 62, 32),
    "stem_5": (-2.0, -166, 10, 52, 28),
    "leaf": (2.0, -12, 10, 54, 28),
}
WILT = {"stem_2": 38, "stem_3": 34, "stem_4": -34, "stem_5": -16, "leaf": 22}

PROPS = {
    "rounded": {"ph": 62, "rim": 42, "rb": 15, "top": 36, "foot": 27, "k": 1.0, "sw": 8},
    "simple": {"ph": 58, "rim": 39, "rb": 13, "top": 34, "foot": 25, "k": 1.03, "sw": 6},
    "professional": {"ph": 56, "rim": 36, "rb": 11, "top": 32, "foot": 23, "k": 1.08, "sw": 3.4},
}


def soil(P):
    return (0.0, -P["ph"] + 5.0)


def joints(P):
    sx, sy = soil(P)
    J = {"pot": (0.0, -P["ph"] * 0.5), "stem_1": (sx, sy)}
    for pid, (dx, *_rest) in LEAVES.items():
        J[pid] = (sx + dx, sy - 2.0)
    return J


def part(r, J, pid):
    parent, z, lag, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, lag=lag)


def _axis(J, P, pid):
    dx, deg, stalk, L, W = LEAVES[pid]
    k = P["k"]
    a = math.radians(deg)
    return J[pid], (math.cos(a), math.sin(a)), stalk * k, L * k, W * k, deg


def lower_side(deg):
    """+1 / -1: which side of a leaf's axis faces the lower right (light from the top left)."""
    a = math.radians(deg)
    return 1 if (-math.sin(a) + math.cos(a)) > 0 else -1


def leaf_outline(J, P, pid, profile, n=14, stalk_w=None):
    """One closed outline: the stalk from the root, then the blade (half width = profile(t) x W / 2) to its tip.
    Returns (outline, axis points (blade start, tip), side lists per +1 / -1 for the shade half)."""
    (x0, y0), (ux, uy), S, L, W, _deg = _axis(J, P, pid)
    nx, ny = -uy, ux
    sw = (stalk_w if stalk_w is not None else P["sw"]) / 2

    def at(d, w, side):
        return (round(x0 + ux * d + nx * w * side, 2), round(y0 + uy * d + ny * w * side, 2))

    sides = {}
    for side in (1, -1):
        pts = [at(0, sw, side), at(S * 0.6, sw, side)]
        for j in range(n + 1):
            t = j / n
            w = max(sw if t < 0.3 else 0.0, profile(t) * W / 2)
            pts.append(at(S + L * t, w, side))
        sides[side] = pts
    tip = sides[1][-1]
    outline = sides[1][:-1] + [tip] + list(reversed(sides[-1][:-1]))
    return outline, (at(S, 0, 1), tip), sides


def _r_profile(t):
    return math.sin(math.pi * min(1.0, t ** 0.75)) * (1 - 0.25 * t ** 3) + 0.02


def pot_outline(P):
    ph, rim, rb, top, foot = P["ph"], P["rim"], P["rb"], P["top"], P["foot"]
    return [(-rim, -ph), (rim, -ph), (rim, -ph + rb), (top, -ph + rb), (foot, 0), (-foot, 0), (-top, -ph + rb),
            (-rim, -ph + rb)]


def pot_body(P):
    ph, rb, top, foot = P["ph"], P["rb"], P["top"], P["foot"]
    return [(-top, -ph + rb), (top, -ph + rb), (foot, 0), (-foot, 0)]


def draw_rounded(r, J, P):
    ph, rb, top, foot = P["ph"], P["rb"], P["top"], P["foot"]
    hull = even(fillet(pot_outline(P), [9, 9, 5, 5, 8, 8, 5, 5]), 3)
    part(r, J, "pot").poly(hull, "$pot", smooth=True)
    body = pot_body(P)
    r.poly(clip([(-top, -ph + rb - 1), (top, -ph + rb - 1), (top, -ph + rb + 4), (-top, -ph + rb + 4)], body),
           "$pot.shade", stroke="none")
    r.poly(clip([(top * 0.42, -ph + rb + 4), (top + 4, -ph + rb + 4), (foot + 4, -2.5), (foot * 0.42, -2.5)], body),
           "$pot.shade", stroke="none")
    sx, sy = soil(P)
    part(r, J, "stem_1").ellipse(sx + 1, sy - 13, 17, 19, "$leaf")
    for pid in ("stem_5", "stem_4", "stem_3", "stem_2", "leaf"):
        outline, _ax, _s = leaf_outline(J, P, pid, _r_profile, n=12)
        fill = "$leaf.shade" if pid == "stem_5" else "$leaf"
        part(r, J, pid).poly(even(outline, 3), fill, smooth=True)


def _s_profile(t):
    pts = [(0.0, 0.15), (0.18, 0.78), (0.45, 1.0), (0.78, 0.62), (1.0, 0.0)]
    for (t0, w0), (t1, w1) in zip(pts, pts[1:]):
        if t <= t1:
            return w0 + (w1 - w0) * (t - t0) / (t1 - t0)
    return 0.0


def draw_simple(r, J, P):
    ph, rim, rb = P["ph"], P["rim"], P["rb"]
    part(r, J, "pot").poly(fillet(pot_outline(P), 2.5), "$pot")
    body = pot_body(P)
    _, dark = chord_split(body, (P["top"] * 0.1, 2), (P["top"] + 6, -ph + rb + 10), least=6)
    if dark:
        r.poly(dark, "$pot.shade", stroke="none")
    r.poly(clip([(-P["top"], -ph + rb - 1), (P["top"], -ph + rb - 1), (P["top"], -ph + rb + 5.5),
                 (-P["top"], -ph + rb + 5.5)], body), "$pot.shade", stroke="none")
    lip = [(-rim + 1.5, -ph + 1.5), (rim - 1.5, -ph + 1.5), (rim - 1.5, -ph + rb - 1), (-rim + 1.5, -ph + rb - 1)]
    _, ld = chord_split(lip, (rim * 0.35, -ph + rb), (rim + 2, -ph + 2), least=4)
    if ld:
        r.poly(ld, "$pot.shade", stroke="none")
    sx, sy = soil(P)
    part(r, J, "stem_1").poly([(sx - 6, sy + 3), (sx - 3, sy - 13), (sx + 3, sy - 13), (sx + 6, sy + 3)], "$leaf")
    for pid in ("stem_5", "stem_4", "stem_3", "stem_2", "leaf"):
        outline, _ax, sides = leaf_outline(J, P, pid, _s_profile, n=20)
        outline = _keep_corners(outline)
        fill = "$leaf.shade" if pid == "stem_5" else "$leaf"
        part(r, J, pid).poly(outline, fill)
        if pid != "stem_5":
            r.poly(_half(J, P, pid, _s_profile, simple=True), "$leaf.shade", stroke="none")


def _keep_corners(pts, turn=3.0):
    out = []
    n = len(pts)
    for i in range(n):
        a, p, b = pts[i - 1], pts[i], pts[(i + 1) % n]
        d1 = math.atan2(p[1] - a[1], p[0] - a[0])
        d2 = math.atan2(b[1] - p[1], b[0] - p[0])
        d = abs((math.degrees(d2 - d1) + 180) % 360 - 180)
        if d > turn and (not out or math.dist(out[-1], p) > 0.8):
            out.append(p)
    return out


def _half(J, P, pid, profile, simple=False, inset=1.2):
    """The lower-right half of a blade, cut along the straight midrib (blade start -> tip), a little inside."""
    (x0, y0), (ux, uy), S, L, W, deg = _axis(J, P, pid)
    nx, ny = -uy, ux
    side = lower_side(deg)
    n = 20 if simple else 14
    pts = []
    for j in range(n + 1):
        t = j / n
        w = max(0.0, profile(t) * W / 2 - inset)
        d = S + L * (0.04 + 0.93 * t)
        pts.append((round(x0 + ux * d + nx * w * side, 2), round(y0 + uy * d + ny * w * side, 2)))
    axis = [(round(x0 + ux * (S + L * 0.97), 2), round(y0 + uy * (S + L * 0.97), 2)),
            (round(x0 + ux * (S + L * 0.04), 2), round(y0 + uy * (S + L * 0.04), 2))]
    pts = pts + axis
    return _keep_corners(pts) if simple else pts


def _p_profile(t):
    return math.sin(math.pi * min(1.0, t ** 0.8)) * (1 - 0.55 * t ** 2.5)


def draw_professional(r, J, P):
    ph, rim, rb, top, foot = P["ph"], P["rim"], P["rb"], P["top"], P["foot"]
    body = pot_body(P)
    part(r, J, "pot").poly(fillet(body, [1, 1, 3, 3]), "$pot")
    r.poly(clip([(top * 0.45, -ph + rb), (top + 4, -ph + rb), (foot + 4, 0), (foot * 0.45, 0)], body),
           "$pot.shade", stroke="none")
    r.poly(clip([(-top, -ph + rb), (top, -ph + rb), (top, -ph + rb + 3.5), (-top, -ph + rb + 3.5)], body),
           "$pot.shade", stroke="none")
    r.poly([(-top + 6, -ph + rb + 9), (-top + 10.5, -ph + rb + 9), (-foot + 7.5, -8), (-foot + 4.5, -8)],
           "$pot.light", stroke="none")
    r.poly(fillet([(-rim, -ph), (rim, -ph), (rim, -ph + rb), (-rim, -ph + rb)], 2), "$rim")
    r.poly([(rim * 0.45, -ph + 2), (rim - 1.5, -ph + 2), (rim - 1.5, -ph + rb - 1.5), (rim * 0.45, -ph + rb - 1.5)],
           "$rim.shade", stroke="none")
    sx, sy = soil(P)
    part(r, J, "stem_1").poly([(sx - 3, sy + 3), (sx - 1.6, sy - 12), (sx + 1.6, sy - 12), (sx + 3, sy + 3)], "$leaf")
    for pid in ("stem_5", "stem_4", "stem_3", "stem_2", "leaf"):
        outline, (b0, tip), _s = leaf_outline(J, P, pid, _p_profile, n=16)
        fill = "$leaf.shade" if pid == "stem_5" else "$leaf"
        part(r, J, pid).poly(outline, fill, smooth=True)
        if pid != "stem_5":
            r.poly(_half(J, P, pid, _p_profile), "$leaf.shade", smooth=True, stroke="none")
            (x0, y0), (ux, uy), S, L, W, _d = _axis(J, P, pid)
            nx, ny = -uy, ux
            c = [(x0 + ux * (S + L * t) + nx * w, y0 + uy * (S + L * t) + ny * w)
                 for t, w in ((0.06, 0.9), (0.75, 0.35))]
            c += [(x0 + ux * (S + L * t) - nx * w, y0 + uy * (S + L * t) - ny * w) for t, w in ((0.75, 0.35), (0.06, 0.9))]
            r.poly([(round(x, 2), round(y, 2)) for x, y in c], "$leaf.light", stroke="none")


COLOURS = {
    "rounded": {"leaf": "#5cc46a", "pot": "#ec7a3c", "line": "#1f4a24"},
    "simple": {"leaf": "#5cc46a", "pot": "#e3814a", "line": "#2f6a37"},
    "professional": {"leaf": "#4e9a58", "pot": "#c2693d", "rim": "#c2693d", "line": "#1f3e23"},
}
VARIANTS = {
    "rounded": {"white": {"pot": "#f4efe4"}, "blue": {"pot": "#3d8bff"}},
    "simple": {"white": {"pot": "#f4efe4"}, "blue": {"pot": "#3d8bff"}},
    "professional": {"white": {"pot": "#ece7dc", "rim": "#ece7dc"}, "blue": {"pot": "#3a7cc4", "rim": "#3a7cc4"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "fat soft-tipped leaves on pill stalks over a chunky soft pot",
        "simple": "faceted kite leaves with a straight midrib shade over a block pot with a chord shade",
        "professional": "lance leaves with a hard shade half and midrib, terracotta pot with rim band and gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Potted plant", "plant", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.data["merge_outline"] = ["stem_1"]
    leaves = list(WILT)
    r.state("fresh", {pid: {"rotate": 0} for pid in leaves})
    r.state("wilted", {pid: {"rotate": WILT[pid]} for pid in leaves})
    for value, cols in VARIANTS[style].items():
        r.variant("colour", value, colours=cols)
    r.data["description"] = (f"{style.capitalize()} potted house plant, side view: {LOOK[style]}; the pot is the "
                             "still root, stem_1 the core at the soil, five leaves (stem_2-5, leaf) trail it as it "
                             "sways; states fresh / wilted; pot colour variants white / blue (terracotta default).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch5",
                                                  "potted_plant"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"potted_plant-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
