#!/usr/bin/env python3
"""Tangerine in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the fruit, base on y 0) + prop (stem nub and near leaf, sways) + leaf_back (far leaf,
  behind the fruit, sways with the prop), the same in every style;
- ``PROPS``: proportions per style (half width, height, squareness, top dip, stem / leaf size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/tangerine.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/tangerine.py --style simple --save

Styles differ by shape language: rounded = plump squashed ball, soft lower-right shade crescent, capsule stem,
bean leaves, no gloss; simple = faceted squashed ball (straight sides between corners), one straight-chord shade,
quad stem, kite leaves; professional = real-ratio oblate fruit with a few peel dimples, hard shade band + white
gloss streak, slim stem, leaves with a midrib.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, even  # noqa: E402

META = dict(id="tangerine", name="tangerine", emoji="1F34A", group="food_drink", subgroup="food-fruit",
            tags=["tangerine", "mandarin", "orange", "citrus", "fruit", "food", "healthy"], kind="food",
            template="object_rigid", drawn="side", main="peel", tier=1, aliases=["mandarin", "orange"])

SKELETON = {"body": (None, 0, "body"), "leaf_back": ("prop", -1, None), "prop": ("body", 2, "prop")}

PROPS = {
    "rounded": {"W": 64, "H": 102, "n": 2.3, "dip": 0.07, "stem": 13, "stem_w": 11, "leaf": 44, "far": 0.72,
                "size": {"h": 7.6, "w": 7.2}},
    "simple": {"W": 64, "H": 100, "n": 2.4, "dip": 0.06, "stem": 14, "stem_w": 10, "leaf": 44, "far": 0.72,
               "deg": -36,
               "size": {"h": 7.6, "w": 7.2}},
    "professional": {"W": 62, "H": 96, "n": 2.35, "dip": 0.05, "stem": 12, "stem_w": 6, "leaf": 42, "far": 0.7,
                     "size": {"h": 7.4, "w": 7.2}},
}
N = 72


def _raw(P, a):
    """Outline point at angle a (0 = top, pi / 2 = right side, pi = bottom), before normalising."""
    W, H, e = P["W"], P["H"], 2.0 / P["n"]
    s, c = math.sin(a), math.cos(a)
    x = W * math.copysign(abs(s) ** e, s)
    y = -H / 2 - H / 2 * math.copysign(abs(c) ** e, c)
    y += P["dip"] * H * 1.4 * math.exp(-(min(a, 2 * math.pi - a) / 0.34) ** 2)
    return x, y


def outline_pts(P):
    """N outline points clockwise from the top dip, scaled so the shoulders reach y -H and the base sits on y 0."""
    raw = [_raw(P, 2 * math.pi * i / N) for i in range(N)]
    lo, hi = min(y for _, y in raw), max(y for _, y in raw)
    k = P["H"] / (hi - lo)
    return [(x, (y - hi) * k) for x, y in raw]


def joints(P):
    top = outline_pts(P)[0]
    return {"body": (0, 0), "prop": (top[0], top[1] + 3), "leaf_back": (top[0] - 2, top[1] + 3)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def leaf_pts(P, J, deg, length, sharp=False, origin=None):
    """A leaf from the stem foot pointing at ``deg`` (0 = right, -90 = up): (outline, midrib centre line)."""
    ax, ay = origin or J["prop"]
    ang = math.radians(deg)
    ca, sa = math.cos(ang), math.sin(ang)

    def at(u, v):
        return (ax + u * length * ca - v * length * sa, ay + u * length * sa + v * length * ca)
    if sharp:
        pts = [at(0.04, 0), at(0.4, -0.22), at(1, 0), at(0.55, 0.2)]
    else:
        pts = [at(0.02, 0), at(0.22, -0.2), at(0.55, -0.26), at(0.86, -0.13), at(1, 0), at(0.84, 0.13),
               at(0.55, 0.22), at(0.22, 0.15)]
    return pts, [at(0.12, 0), at(0.5, -0.02), at(0.86, 0)]


def stem_quad(P, J, bend=0.25):
    sx, sy = J["prop"]
    L, sw = P["stem"], P["stem_w"]
    tip = (sx + L * bend, sy - L)
    return [(sx - sw / 2, sy + 4), (sx + sw / 2, sy + 4), (tip[0] + sw * 0.38, tip[1]), (tip[0] - sw * 0.38, tip[1])]


def midrib(c, w0=2.2, w1=0.6):
    """A thin stroke-none tapered sliver along the leaf centre (professional crease, never a line shape)."""
    (x0, y0), (x1, y1), (x2, y2) = c
    dx, dy = x2 - x0, y2 - y0
    d = math.hypot(dx, dy) or 1
    nx, ny = -dy / d, dx / d
    return [(x0 + nx * w0 / 2, y0 + ny * w0 / 2), (x1 + nx * (w0 + w1) / 4, y1 + ny * (w0 + w1) / 4),
            (x2 + nx * w1 / 2, y2 + ny * w1 / 2), (x2 - nx * w1 / 2, y2 - ny * w1 / 2),
            (x1 - nx * (w0 + w1) / 4, y1 - ny * (w0 + w1) / 4), (x0 - nx * w0 / 2, y0 - ny * w0 / 2)]


NEAR_DEG, FAR_DEG = -24, -150


def draw_rounded(r, J, P):
    W, H = P["W"], P["H"]
    part(r, J, "body").poly(even(outline_pts(P), 4), "$peel", smooth=True)
    r.poly(crescent(0, -H / 2, W - 5, H / 2 - 5, -20, 112, W * 0.3), "$peel.shade", smooth=True, stroke="none")
    lx, ly = J["leaf_back"]
    part(r, J, "leaf_back").poly(even(leaf_pts(P, J, FAR_DEG, P["leaf"] * P["far"], origin=(lx, ly - 4))[0], 3),
                                 "$leaf.shade", smooth=True)
    sx, sy = J["prop"]
    part(r, J, "prop").capsule((sx, sy + 4), (sx + P["stem"] * 0.25, sy - P["stem"]), P["stem_w"] / 2,
                               P["stem_w"] * 0.42, "$stem")
    r.poly(even(leaf_pts(P, J, NEAR_DEG, P["leaf"], origin=(sx + 3, sy - 4))[0], 3), "$leaf", smooth=True)


FACETS = (0, 4, 9, 15, 21, 27, 33, 39, 45, 51, 57, 63, 68)


def draw_simple(r, J, P):
    W, H = P["W"], P["H"]
    pts = outline_pts(P)
    body = [pts[i] for i in FACETS]
    part(r, J, "body").poly(body, "$peel")
    lit, dark = chord_split(body, (-W * 0.2, 2), (W * 1.2, -H * 0.66), least=6)
    if dark:
        r.poly(dark, "$peel.shade", stroke="none")
    lx, ly = J["leaf_back"]
    part(r, J, "leaf_back").poly(leaf_pts(P, J, FAR_DEG, P["leaf"] * P["far"], True, origin=(lx, ly - 4))[0],
                                 "$leaf.shade")
    sx, sy = J["prop"]
    part(r, J, "prop").poly(stem_quad(P, J), "$stem")
    r.poly(leaf_pts(P, J, P["deg"], P["leaf"], True, origin=(sx + 3, sy - 5))[0], "$leaf")


DIMPLES = ((-0.42, -0.42), (-0.14, -0.6), (0.2, -0.5), (0.48, -0.66), (-0.3, -0.18), (0.06, -0.26),
           (-0.52, -0.62), (0.34, -0.3), (-0.06, -0.8))


def draw_professional(r, J, P):
    W, H = P["W"], P["H"]
    part(r, J, "body").poly(even(outline_pts(P), 3), "$peel", smooth=True)
    r.poly(crescent(0, -H / 2, W - 2, H / 2 - 2, -30, 125, W * 0.26), "$peel.shade", smooth=True, stroke="none")
    for u, v in DIMPLES:
        r.ellipse(u * W, H * (v - 0.0), 1.6, 1.3, "$peel.shade", stroke="none")
    r.ellipse(-W * 0.52, -H * 0.66, 3.4, 11.0, "#ffffff", rotate=38, stroke="none")
    lx, ly = J["leaf_back"]
    pts, rib = leaf_pts(P, J, FAR_DEG, P["leaf"] * P["far"], origin=(lx, ly - 3))
    part(r, J, "leaf_back").poly(even(pts, 2.5), "$leaf.shade", smooth=True)
    sx, sy = J["prop"]
    part(r, J, "prop").poly(stem_quad(P, J), "$stem")
    pts, rib = leaf_pts(P, J, NEAR_DEG, P["leaf"], origin=(sx + 2, sy - 3))
    r.poly(even(pts, 2.5), "$leaf", smooth=True)
    r.poly(midrib(rib), "$leaf.shade", stroke="none")


COLOURS = {
    "rounded": {"peel": "#ff7a2e", "leaf": "#5cc46a", "stem": "#3d8f4a", "line": "#5c260c"},
    "simple": {"peel": "#ff9a2e", "leaf": "#5cc46a", "stem": "#3d8f4a", "line": "#8f5014"},
    "professional": {"peel": "#d9843a", "leaf": "#4e9a58", "stem": "#356b3c", "line": "#573517"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "plump squashed ball with a soft shade crescent and bean leaves",
        "simple": "faceted squashed ball with one straight shade cut and kite leaves",
        "professional": "real-ratio oblate fruit with peel dimples, a gloss streak and leaves with a midrib"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Tangerine", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.data["description"] = (f"{style.capitalize()} tangerine, side view: {LOOK[style]}; "
                             "green stem nub with two leaves (sway).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "tangerine"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"tangerine-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
