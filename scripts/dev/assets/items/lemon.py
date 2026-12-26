#!/usr/bin/env python3
"""Lemon in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the fruit lying on its side, tilted tip-up) + prop (stem nub and leaf at the stem
  end, sways), the same in every style;
- ``PROPS``: proportions per style (half length, half height, tip nubs, tilt, leaf / stem size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/lemon.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/lemon.py --style simple --save

Styles differ by shape language: rounded = plump soft oval with soft nubs, lower-right shade crescent, bean
leaf, capsule stem, no gloss; simple = faceted oval (straight cuts, pointed nubs), one straight-chord shade, kite
leaf; professional = real-ratio lemon with a pointed tip, hard shade band + white gloss streak, leaf with a
midrib crease.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even  # noqa: E402

META = dict(id="lemon", name="lemon", emoji="1F34B", group="food_drink", subgroup="food-fruit",
            tags=["lemon", "citrus", "fruit", "food", "yellow", "sour"], kind="food",
            template="object_rigid", drawn="side", main="lemon", tier=1)

SKELETON = {"body": (None, 0, "body"), "prop": ("body", 1, "prop")}

PROPS = {
    "rounded": {"A": 62, "B": 45, "tip": 0.16, "back": 0.08, "nw": 0.26, "tilt": -12, "leaf": 56, "lw": 0.42, "leaf_dir": -78,
                "stem": 11, "stem_w": 10, "size": {"h": 6.5, "w": 10.3}},
    "simple": {"A": 63, "B": 43, "tip": 0.15, "back": 0.08, "nw": 0.26, "tilt": -12, "leaf": 56, "lw": 0.4, "leaf_dir": -76,
               "stem": 12, "stem_w": 8, "size": {"h": 6.3, "w": 10.6}},
    "professional": {"A": 64, "B": 41, "tip": 0.15, "back": 0.08, "nw": 0.22, "tilt": -12, "leaf": 52,
                     "lw": 0.36, "leaf_dir": -74, "stem": 10, "stem_w": 6, "size": {"h": 6.0, "w": 10.7}},
}
N = 72


def _raw(P, t):
    """Fruit point at angle t (0 = blossom tip, right; pi / 2 = bottom) before tilt: an ellipse, a little fuller
    on the stem side, with a nub at each end."""
    A, B, nw = P["A"], P["B"], P["nw"]
    d0 = math.atan2(math.sin(t), math.cos(t))
    dpi = math.atan2(math.sin(t - math.pi), math.cos(t - math.pi))
    k = 1 + P["tip"] * math.exp(-(d0 / nw) ** 2) + P["back"] * math.exp(-(dpi / (nw * 1.2)) ** 2)
    x, y = A * math.cos(t) * k, B * math.sin(t) * (1 - 0.06 * math.cos(t))
    return x, y


def _place(P, pts):
    """Tilt, then stand the lowest point on y 0 and centre the fruit's box on x 0."""
    a = math.radians(P["tilt"])
    c, s = math.cos(a), math.sin(a)
    rot = [(x * c - y * s, x * s + y * c) for x, y in pts]
    return rot


def frame(P):
    """(dx, dy) that moves tilted fruit coords so the fruit stands on y 0, centred on x 0."""
    pts = _place(P, [_raw(P, math.tau * i / 360) for i in range(360)])
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return -(min(xs) + max(xs)) / 2, -max(ys)


def to_rig(P, pts):
    dx, dy = frame(P)
    return [(round(x + dx, 2), round(y + dy, 2)) for x, y in _place(P, pts)]


def outline_pts(P, n=N):
    """n fruit outline points clockwise from the blossom tip (right), in rig coords."""
    return to_rig(P, [_raw(P, math.tau * i / n) for i in range(n)])


def at(P, u, v):
    """Rig point at u, v (fruit coords before tilt: u along the length, v down)."""
    return to_rig(P, [(u, v)])[0]


def joints(P):
    sx, sy = at(P, -P["A"] * (1 + P["back"]) + 3, 0)
    return {"body": (0, 0), "prop": (sx, sy)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def band(pts, i0, i1, c, k):
    """A crescent hugging the outline from point i0 to i1: the rim, then back pulled towards c by (1 - k) at the
    middle, tapering to nothing at both ends."""
    rim = [pts[i % len(pts)] for i in range(i0, i1 + 1)]
    n = len(rim) - 1
    inner = []
    for j, (x, y) in enumerate(rim):
        t = math.sin(math.pi * j / n)
        inner.append((x + (c[0] - x) * (1 - k) * t, y + (c[1] - y) * (1 - k) * t))
    return rim + list(reversed(inner[1:-1]))


def inset(pts, d):
    """Pull every point d px towards the centroid (keeps shade fills inside the ink)."""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    out = []
    for x, y in pts:
        dx, dy = cx - x, cy - y
        m = math.hypot(dx, dy) or 1
        out.append((x + dx / m * d, y + dy / m * d))
    return out


def leaf_pts(P, J, shape):
    """Leaf from the stem end, rising up and back over the fruit's shoulder: (outline, midrib centre line).
    shape: "bean" (rounded), "kite" (simple), "blade" (professional)."""
    sx, sy = J["prop"]
    L, wd = P["leaf"], P["lw"]
    ang = math.radians(P["leaf_dir"])
    ca, sa = math.cos(ang), math.sin(ang)
    ox, oy = sx + 6, sy - 4

    def p(u, v):
        return (round(ox + u * L * ca - v * L * sa, 2), round(oy + u * L * sa + v * L * ca, 2))
    if shape == "kite":
        pts = [p(0, 0), p(0.4, -wd * 0.55), p(1, 0), p(0.45, wd * 0.5)]
    elif shape == "bean":
        pts = [p(0, 0), p(0.2, -wd * 0.45), p(0.5, -wd * 0.55), p(0.82, -wd * 0.34), p(1, 0),
               p(0.8, wd * 0.36), p(0.5, wd * 0.5), p(0.2, wd * 0.4)]
    else:
        pts = [p(0, 0), p(0.18, -wd * 0.42), p(0.5, -wd * 0.52), p(0.8, -wd * 0.3), p(1, 0),
               p(0.78, wd * 0.28), p(0.48, wd * 0.46), p(0.18, wd * 0.36)]
    rib = [p(0.1, 0.03), p(0.5, -0.01), p(0.86, 0.0)]
    return pts, rib


def stem_pts(P, J):
    """Short stem nub quad poking out of the stem end, back along the fruit's axis."""
    sx, sy = J["prop"]
    a = math.radians(180 + P["tilt"] - 15)
    L, w = P["stem"] + 4, P["stem_w"]
    ca, sa = math.cos(a), math.sin(a)
    nx, ny = -sa, ca

    def p(u, v):
        return (round(sx + u * ca + v * nx, 2), round(sy + u * sa + v * ny, 2))
    return [p(-3, -w / 2), p(L, -w * 0.32), p(L, w * 0.32), p(-3, w / 2)]


def draw_rounded(r, J, P):
    pts = outline_pts(P)
    part(r, J, "body").poly(even(pts, 4), "$lemon", smooth=True)
    cx, cy = at(P, -P["A"] * 0.25, -P["B"] * 0.35)
    r.poly(band(inset(pts, 4), 3, 30, (cx, cy), 0.74), "$lemon.shade", smooth=True, stroke="none")
    sx, sy = J["prop"]
    a = math.radians(180 + P["tilt"] - 15)
    part(r, J, "prop").capsule((sx + 2 * math.cos(a), sy + 2 * math.sin(a)),
                               (sx + P["stem"] * math.cos(a), sy + P["stem"] * math.sin(a)),
                               P["stem_w"] / 2, P["stem_w"] * 0.4, "$stem")
    lf, _ = leaf_pts(P, J, "bean")
    r.poly(lf, "$leaf", smooth=True)


FACETS = (0, 3, 8, 14, 21, 28, 33, 36, 39, 44, 51, 58, 64, 69)


def draw_simple(r, J, P):
    pts = outline_pts(P)
    body = [pts[i] for i in FACETS]
    part(r, J, "body").poly(body, "$lemon")
    a = at(P, -P["A"] * 0.7, P["B"] * 1.0)
    b = at(P, P["A"] * 1.0, -P["B"] * 0.05)
    _, dark = chord_split(inset(body, 2.5), a, b, least=6)
    if dark:
        r.poly(dark, "$lemon.shade", stroke="none")
    part(r, J, "prop").poly(stem_pts(P, J), "$stem")
    lf, _ = leaf_pts(P, J, "kite")
    r.poly(lf, "$leaf")


def draw_professional(r, J, P):
    pts = outline_pts(P)
    part(r, J, "body").poly(even(pts, 3), "$lemon", smooth=True)
    cx, cy = at(P, -P["A"] * 0.2, -P["B"] * 0.4)
    r.poly(band(inset(pts, 1.5), 2, 32, (cx, cy), 0.78), "$lemon.shade", smooth=True, stroke="none")
    gx, gy = at(P, -P["A"] * 0.32, -P["B"] * 0.55)
    r.ellipse(gx, gy, 15, 3.6, "#ffffff", rotate=P["tilt"] - 8, stroke="none")
    part(r, J, "prop").poly(stem_pts(P, J), "$stem")
    lf, rib = leaf_pts(P, J, "blade")
    r.poly(lf, "$leaf", smooth=True)
    (x0, y0), (x1, y1), (x2, y2) = rib
    r.poly([(x0, y0), (x1 - 0.9, y1 - 0.9), (x2, y2), (x1 + 0.9, y1 + 0.9)], "$leaf.shade", stroke="none")


COLOURS = {
    "rounded": {"lemon": "#ffd23f", "stem": "#c98a4b", "leaf": "#5cc46a", "line": "#5a4510"},
    "simple": {"lemon": "#ffd23f", "stem": "#c98a4b", "leaf": "#5cc46a", "line": "#8a6c14"},
    "professional": {"lemon": "#e8c44c", "stem": "#975f3c", "leaf": "#4e9a58", "line": "#5a4a1b"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "plump soft oval with soft nubs and a bean leaf",
        "simple": "faceted oval with pointed nubs and a kite leaf",
        "professional": "real-ratio lemon with a pointed tip, a gloss streak and a ribbed leaf"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Lemon", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} lemon lying on its side, tip up to the right: {LOOK[style]}; "
                             "short stem nub and one green leaf at the stem end (sways).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "lemon"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"lemon-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
