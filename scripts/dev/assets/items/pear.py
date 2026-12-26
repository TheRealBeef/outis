#!/usr/bin/env python3
"""Pear in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making assets
prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style). A pear seen from the side: a wide
bulb tapering to a narrow neck, a short brown stem and one green leaf.

- ``SKELETON``: body (root, on y 0) + prop (stem and leaf, pivot on the neck top, sways);
- ``PROPS``: proportions per style (height, bulb half width, neck share, waist, bottom flatness, lean, stem, leaf);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the ripe yellow colour variant.

    python scripts/dev/assets/items/pear.py                        # every style: check sheets
    python scripts/dev/assets/items/pear.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the bulb. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, fillet  # noqa: E402

META = dict(id="pear", name="pear", emoji="1F350", group="food_drink", subgroup="food-fruit", tier=1,
            tags=["pear", "fruit", "food", "green", "healthy"], kind="food", template="object_rigid",
            drawn="side", main="pear")
SIZE = {"h": 13, "w": 8, "d": 7}

SKELETON = {"body": (None, 0), "prop": ("body", 2)}

PROPS = {
    "rounded": {"H": 116, "R": 46, "neck": 0.6, "waist": 0.56, "soft": 0.1, "flat": 0.8, "lean": -4,
                "stem": 20, "sw": 11, "leaf": 36},
    "simple": {"H": 118, "R": 44, "neck": 0.56, "waist": 0.55, "soft": 0.09, "flat": 0.75, "lean": -4,
               "stem": 22, "sw": 8, "leaf": 36},
    "professional": {"H": 124, "R": 41, "neck": 0.5, "waist": 0.52, "soft": 0.1, "flat": 0.8, "lean": -6,
                     "stem": 22, "sw": 5.5, "leaf": 34},
}
N = 64


def outline_pts(P, n=N):
    """Clockwise outline from the top: down the right side to the bottom, up the left side."""
    H, R = P["H"], P["R"]

    def g(t):
        return P["neck"] + (1 - P["neck"]) / (1 + math.exp((t - P["waist"]) / P["soft"]))
    half = n // 2
    prof = []
    for j in range(half + 1):
        phi = math.pi * j / half
        t = (1 - math.cos(phi)) / 2
        s = math.sin(phi)
        if t < 0.5:
            s = s ** P["flat"]
        prof.append((t, s * g(t)))
    k = R / max(w for _, w in prof)
    right = [(round(w * k + P["lean"] * t * t, 2), round(-t * H, 2)) for t, w in prof]
    left = [(round(-w * k + P["lean"] * t * t, 2), round(-t * H, 2)) for t, w in prof]
    return list(reversed(right)) + left[1:-1]


def joints(P):
    top = outline_pts(P)[0]
    return {"body": (0, 0), "prop": (round(top[0], 2), round(top[1] + 3, 2))}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def shade_band(P, f0, f1, c, k, inset=0.0):
    """A crescent hugging the outline from f0 to f1 (fractions along the clockwise outline from the top): the rim,
    then back pulled towards c by (1 - k) at the middle, tapering to nothing at both ends."""
    pts = outline_pts(P)
    n = len(pts)
    idx = list(range(round(f0 * n), round(f1 * n) + 1))
    rim, inner = [], []
    m = len(idx) - 1
    for j, i in enumerate(idx):
        x, y = pts[i % n]
        dx, dy = c[0] - x, c[1] - y
        d = math.hypot(dx, dy) or 1
        x, y = x + dx / d * inset, y + dy / d * inset
        t = math.sin(math.pi * j / m)
        rim.append((round(x, 2), round(y, 2)))
        inner.append((round(x + (c[0] - x) * (1 - k) * t, 2), round(y + (c[1] - y) * (1 - k) * t, 2)))
    return rim + list(reversed(inner[1:-1]))


def stem_quad(P, J, bend=0.35):
    sx, sy = J["prop"]
    L, sw = P["stem"], P["sw"]
    tip = (sx + L * bend, sy - L)
    return [(sx - sw / 2, sy + 4), (sx + sw / 2, sy + 4), (tip[0] + sw * 0.3, tip[1]), (tip[0] - sw * 0.3, tip[1])]


def leaf_at(P, J, ang=-18, u0=0.45):
    """at(u, v): a point on the leaf frame (u along, v across, + below the midrib), from the stem's lower half."""
    sx, sy = J["prop"]
    L = P["leaf"]
    ax, ay = sx + P["stem"] * 0.35 * u0 + 1, sy - P["stem"] * u0
    a = math.radians(ang)
    ca, sa = math.cos(a), math.sin(a)

    def at(u, v):
        return (round(ax + u * L * ca - v * L * sa, 2), round(ay + u * L * sa + v * L * ca, 2))
    return at


def draw_rounded(r, J, P):
    H, R = P["H"], P["R"]
    part(r, J, "body").poly(even(outline_pts(P, 72), 3), "$pear", smooth=True)
    r.poly(shade_band(P, 0.2, 0.5, (-R * 0.25, -H * 0.36), 0.7, inset=4), "$pear.shade", smooth=True,
           stroke="none")
    part(r, J, "prop")
    sx, sy = J["prop"]
    r.capsule([sx, sy + 4], [round(sx + P["stem"] * 0.3, 2), round(sy - P["stem"], 2)], P["sw"] / 2, fill="$stem")
    at = leaf_at(P, J)
    pts = [at(0, 0), at(0.2, -0.2), at(0.55, -0.27), at(0.9, -0.12), at(1, 0), at(0.85, 0.14), at(0.55, 0.22),
           at(0.2, 0.15)]
    r.poly(even(pts, 3), "$leaf", smooth=True)


FACETS = (0, 4, 8, 12, 16, 20, 24, 28, 32, 36, 40, 44, 48, 52, 56, 60)


def draw_simple(r, J, P):
    H, R = P["H"], P["R"]
    pts = outline_pts(P)
    body = [pts[i] for i in FACETS]
    part(r, J, "body").poly(body, "$pear")
    _, dark = chord_split(body, (-R * 0.55, 0), (R * 0.75, -H * 0.62), least=6)
    if dark:
        r.poly(dark, "$pear.shade", stroke="none")
    part(r, J, "prop").poly(stem_quad(P, J), "$stem")
    at = leaf_at(P, J)
    r.poly([at(0, 0), at(0.45, -0.26), at(1, 0), at(0.45, 0.2)], "$leaf")


def draw_professional(r, J, P):
    H, R = P["H"], P["R"]
    part(r, J, "body").poly(even(outline_pts(P, 80), 3), "$pear", smooth=True)
    r.poly(shade_band(P, 0.06, 0.52, (-R * 0.4, -H * 0.4), 0.7, inset=1.5), "$pear.shade", smooth=True,
           stroke="none")
    r.ellipse(round(-R * 0.48, 2), round(-H * 0.42, 2), R * 0.11, H * 0.11, "#ffffff", rotate=18, stroke="none")
    part(r, J, "prop").poly(stem_quad(P, J, bend=0.3), "$stem")
    at = leaf_at(P, J, ang=-16)
    pts = [at(0, 0), at(0.2, -0.17), at(0.55, -0.24), at(0.88, -0.1), at(1, 0), at(0.85, 0.12), at(0.55, 0.2),
           at(0.2, 0.13)]
    r.poly(even(pts, 2.5), "$leaf", smooth=True)
    r.poly([at(0.05, -0.012), at(0.5, -0.03), at(0.9, -0.005), at(0.5, 0.012), at(0.05, 0.012)], "$leaf.shade",
           stroke="none")


COLOURS = {
    "rounded": {"pear": "#a6d63a", "stem": "#a8703a", "leaf": "#3fae4f", "line": "#3a4c14"},
    "simple": {"pear": "#a6d63a", "stem": "#a8703a", "leaf": "#3fae4f", "line": "#5f7a22"},
    "professional": {"pear": "#a9b84a", "stem": "#7a4e30", "leaf": "#4e9a58",
                     "line": "#424a1d"},
}
YELLOW = {
    "rounded": {"pear": "#ffd23f", "line": "#5a4410"},
    "simple": {"pear": "#ffd23f", "line": "#8c6e12"},
    "professional": {"pear": "#e2b843", "line": "#584416"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat soft bulb-and-neck hull with a soft lower-right shade, a pill stem and a bean leaf",
        "simple": "a faceted bulb-and-neck body with one straight-chord shade, a quad stem and a kite leaf",
        "professional": "a real pear contour with a hard right-side shade, a white gloss streak, a slim "
                        " stem and a leaf with a midrib"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Pear", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.variant("colour", "yellow", colours=YELLOW[style])
    r.data["description"] = (f"{style.capitalize()} pear, side view: {LOOK[style]}; the stem and leaf (prop) sway "
                             "on the neck top; colour variant yellow (ripe; green-yellow default).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "pear"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"pear-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
