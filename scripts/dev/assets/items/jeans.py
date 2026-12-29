#!/usr/bin/env python3
"""jeans in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole pair laid out face-on, hems on y 0), the same in every style; one rigid piece;
- ``PROPS``: proportions per style (waist, hip, hem and crotch points; trim widths);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + colour variants + how it is worn.

    python scripts/dev/assets/items/jeans.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/jeans.py --style simple --save

The jeans: legs a little apart, a darker waistband with belt loops and a brass button, the inside back of the waist
in the shade tone, two curved front pockets and a J-shaped fly in golden stitching, pale turned-up cuffs. Styles
differ by shape language: rounded = chunky blob hips and pill legs with puffy cuffs, flat; simple = a straight-sided
cut-card hull with a hard straight-edged shade; professional = a real-ratio contour (hip curve, knee, slim hems) with
a shade strip per leg, thigh creases and a faded light streak.

Rig coords: y down, hems on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, convex, even, fillet, ribbon, soft, split_pieces, thick  # noqa: E402
from outis_anim import spline as _spline  # noqa: E402

META = dict(id="jeans", name="jeans", emoji="1F456", group="objects", subgroup="clothing",
            tags=["jeans", "trousers", "pants", "denim", "clothing", "clothes", "laundry", "wearable"],
            kind="object", template="object_rigid", size_cm={"h": 100, "w": 63, "d": 3}, drawn="front",
            main="denim", tier=2)

SKELETON = {"body": (None, 0)}

# H height, w waist half width, hip / knee (x, y) on the outer side, ho / hi hem outer / inner x, kn_in inner knee,
# cr crotch (half width, y), dip front waist dip, bw waistband, cuff cuff height, puff cuff overhang, st stitch width
PROPS = {
    "rounded": {"H": 134, "w": 33, "hip": (44, -88), "knee": None, "ho": 47, "hi": 13, "kn_in": None,
                "cr": (8, -58), "dip": 9, "bw": 15, "cuff": 19, "puff": 3.5, "st": 4.2, "btn": 5.2},
    "simple": {"H": 150, "w": 32, "hip": (41, -112), "knee": None, "ho": 48, "hi": 17, "kn_in": None,
               "cr": (5, -84), "dip": 9, "bw": 14, "cuff": 16, "puff": 2.5, "st": 4.0, "btn": 4.6},
    "professional": {"H": 170, "w": 30, "hip": (39, -132), "knee": (43.5, -72), "ho": 48, "hi": 20.5, "kn_in": (13, -70),
                     "cr": (2.5, -115), "dip": 7, "bw": 10, "cuff": 11, "puff": 1.5, "st": 2.2, "btn": 3.2},
}


def curve(pts, per=6):
    """An open curve through the points."""
    return _spline(pts, per=per, closed=False)


def joints(P):
    return {"body": (0.0, -P["H"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def _mirror(pts):
    return [(-x, y) for x, y in pts]


def right_half(P):
    """Waist corner -> hip -> knee -> hem outer -> hem inner -> inner knee -> crotch (x > 0)."""
    mid = [P["knee"]] if P["knee"] else []
    inner = [P["kn_in"]] if P["kn_in"] else []
    return [(P["w"], -P["H"]), P["hip"]] + mid + [(P["ho"], -3), (P["hi"], -3)] + inner + [P["cr"]]


def hull_pts(P):
    rh = right_half(P)
    return rh + _mirror(rh)[::-1]


def outer_x(P, y):
    """The outer side's x at height y (straight between the contour points)."""
    side = [(P["w"], -P["H"]), P["hip"]] + ([P["knee"]] if P["knee"] else []) + [(P["ho"], 0)]
    for (x0, y0), (x1, y1) in zip(side, side[1:]):
        if y0 <= y <= y1:
            return x0 + (x1 - x0) * (y - y0) / (y1 - y0)
    return side[-1][0]


def dip_y(P, x, hw):
    """The front waist edge: a shallow curve from the corners down to the middle."""
    return -P["H"] + P["dip"] * math.cos(max(-1.0, min(1.0, x / hw)) * math.pi / 2)


def waist(P, inset=0.0, n=13):
    """(inside back of the waist, the front waistband) as point lists."""
    hw = P["w"] - inset
    xs = [-hw + 2 * hw * i / (n - 1) for i in range(n)]
    top = [(x, dip_y(P, x, hw)) for x in xs]
    lw = outer_x(P, -P["H"] + P["bw"]) - inset
    low = [(x * lw / hw, dip_y(P, x, hw) + P["bw"]) for x in xs]
    return top + [(hw, -P["H"]), (-hw, -P["H"])], top + low[::-1]


def cuff(P, sign):
    """The turned-up cuff of one leg: four corners, square to the leg, a little wider than it."""
    h, e = P["cuff"], P["puff"]
    k = h / 100.0
    a, b = P["hi"], P["ho"]
    inner = (P["kn_in"] or P["cr"])
    lean_o = (outer_x(P, -h) - b)
    lean_i = (inner[0] - a) * h / abs(inner[1])
    pts = [(a + lean_i - e, -h), (b + lean_o + e, -h), (b + e, 0), (a - e, k)]
    return [(x * sign, min(0, y)) for x, y in pts]


def pocket(P, sign):
    """A front pocket's opening: from the waistband curving out to the side seam."""
    y0 = -P["H"] + P["bw"] + P["dip"] * 0.55
    x0 = P["w"] * 0.52
    y1 = P["hip"][1] + P["H"] * 0.03
    x1 = outer_x(P, y1) - P["H"] * 0.036
    pts = curve([(x0, y0), (x0 + (x1 - x0) * 0.22, y0 + (y1 - y0) * 0.62), (x1, y1)], per=6)
    return [(x * sign, y) for x, y in pts]


def fly(P):
    """The J of the fly stitching, on the viewer's right of the centre seam."""
    y0 = -P["H"] + P["dip"] + P["bw"]
    y1 = P["cr"][1] - P["H"] * 0.075
    x = P["w"] * 0.27
    return curve([(x, y0), (x, y0 + (y1 - y0) * 0.6), (x * 0.72, y0 + (y1 - y0) * 0.88), (0, y1)], per=6)


def details(r, P, hull, round_ends):
    """Waistband, loops, button, pocket and fly stitching: the same marks everywhere, stroke none."""
    yb = -P["H"] + P["bw"] + P["dip"] + 6
    xb = outer_x(P, yb)
    window = convex([p for p in hull if p[1] <= yb] + [(-xb, yb), (xb, yb)])
    for pts, fill in zip(waist(P), ("$denim.shade", "$band")):
        for pc in split_pieces(clip(pts, window)):
            r.poly(pc, fill, stroke="none")
    join = "round" if round_ends else "mitre"
    for s in (1, -1):
        r.poly(thick(pocket(P, s), P["st"], join=join), "$stitch", stroke="none")
    r.poly(thick(fly(P), P["st"], join=join), "$stitch", stroke="none")
    lw = P["st"] * 1.35
    for s in (1, -1):
        x = s * P["w"] * 0.62
        y = dip_y(P, x, P["w"])
        r.rect(x - lw / 2, y + 0.5, lw, P["bw"] + 1.5, "$denim", r=lw * (0.45 if round_ends else 0.12), stroke="none")
    r.ellipse(0, -P["H"] + P["dip"] + P["bw"] / 2, P["btn"], P["btn"], "$stitch", stroke="none")


def draw_rounded(r, J, P):
    body = part(r, J, "body")
    pts = hull_pts(P)
    rad = [5, 26, 6, 6, 8]
    hull = soft(pts, rad + rad[::-1], count=90)
    body.poly(hull, "$denim", smooth=True)
    details(r, P, hull, True)
    for s in (1, -1):
        c = cuff(P, s)
        r.poly(even(fillet(c, 8), 3), "$cuff", smooth=True)


def draw_simple(r, J, P):
    body = part(r, J, "body")
    pts = hull_pts(P)
    rad = [2, 5, 0, 0, 2]
    hull = fillet(pts, rad + rad[::-1], 3)
    body.poly(hull, "$denim")
    # one straight cut down the right of each leg
    h, cy = P["cuff"], P["cr"][1]
    ho, hi, hy = P["ho"], P["hi"], P["hip"][1]
    r.poly([(outer_x(P, hy + 12), hy + 12), (outer_x(P, -h), -h), (ho - 13, -h)], "$denim.shade", stroke="none")
    r.poly([(-P["cr"][0], cy), (-hi + (hi - P["cr"][0]) * (h - 3) / (-cy - 3), -h), (-hi - 13, -h)], "$denim.shade", stroke="none")
    details(r, P, hull, False)
    for s in (1, -1):
        r.poly(fillet(cuff(P, s), 2, 3), "$cuff")


def draw_professional(r, J, P):
    body = part(r, J, "body")
    rh = right_half(P)
    side = curve([rh[0], rh[1], rh[2], rh[3]], per=8)
    inner = curve([rh[4], rh[5], rh[6]], per=8)
    half = side + inner
    hull = half + _mirror(half)[::-1]
    body.poly(hull, "$denim")
    h = P["cuff"]
    out = [p for p in side if P["hip"][1] + 6 <= p[1] <= -h]
    r.poly([(x, y) for x, y in out] + [(x - 7.5 * min(1, (y - P["hip"][1]) / 40), y) for x, y in out[::-1]],
           "$denim.shade", stroke="none")
    ins = [p for p in inner if p[1] <= -h]
    r.poly([(-x, y) for x, y in ins] + [(-x - 6 * min(1, (y - P["cr"][1]) / 40), y) for x, y in ins[::-1]],
           "$denim.shade", stroke="none")
    cy = P["cr"][1]
    r.poly(ribbon([(4, cy + 1), (13, cy - 2), (22, cy - 6)], 2.8, 0.7, tip=3), "$denim.shade", stroke="none")
    r.poly(ribbon([(-4, cy + 1), (-13, cy - 2), (-22, cy - 6)], 2.8, 0.7, tip=3), "$denim.shade", stroke="none")
    r.poly(soft([(-31, cy + 8), (-27, cy + 9), (-30, -72), (-34, -72)], 1.8, count=20), "$denim.light", smooth=True,
           stroke="none")
    r.poly(soft([(20, cy + 10), (23.5, cy + 10), (25, -80), (21.5, -80)], 1.6, count=20), "$denim.light", smooth=True,
           stroke="none")
    details(r, P, hull, False)
    for s in (1, -1):
        c = cuff(P, s)
        r.poly(fillet(c, 1.5, 3), "$cuff")
        xs = sorted(x for x, _y in c)
        far = clip(c, [(xs[-1] - 7, -h - 2), (xs[-1] + 2, -h - 2), (xs[-1] + 2, 2), (xs[-1] - 7, 2)])
        if far:
            r.poly([(min(x, xs[-1] - 1.2), max(-h + 0.8, min(-0.8, y))) for x, y in far], "$cuff.shade", stroke="none")


COLOURS = {
    "rounded": {"denim": "#3b7df0", "band": "#2a5fc4", "cuff": "#a8d0ff", "stitch": "#ffc23a", "line": "#14295a"},
    "simple": {"denim": "#3d7be0", "band": "#2f62b8", "cuff": "#a8cbf5", "stitch": "#ffb83a", "line": "#22498c"},
    "professional": {"denim": "#3f6ea8", "band": "#345c8f", "cuff": "#a3bdd9", "stitch": "#dba64c", "line": "#1a2f4a"},
}
VARIANTS = {
    "light_blue": {
        "rounded": {"denim": "#7db8ff", "band": "#5a98e8", "cuff": "#dcecff", "line": "#1f4270"},
        "simple": {"denim": "#7fb4f2", "band": "#5f97d8", "cuff": "#dcebfb", "line": "#2f5f99"},
        "professional": {"denim": "#7fa6cc", "band": "#6a90b6", "cuff": "#d3e0ec", "line": "#33485e"}},
    "grey": {
        "rounded": {"denim": "#6b7380", "band": "#565d69", "cuff": "#b4bcc8", "line": "#2f3a48"},
        "simple": {"denim": "#6b7380", "band": "#565d69", "cuff": "#b4bcc8", "line": "#3a4350"},
        "professional": {"denim": "#666d79", "band": "#555b66", "cuff": "#9ba2ad", "line": "#2f3a48"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FIT = {"rounded": 1.14, "simple": 1.12, "professional": 1.08}
LOOK = {"rounded": "chunky pill legs with puffy cuffs, flat bright denim",
        "simple": "a straight-sided cut-card pair with a hard straight shade",
        "professional": "a real-ratio contour with shade strips, thigh creases and faded streaks"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Jeans", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    _x0, y0, _x1, y1 = bounds(r.shapes())
    r.wear("hips", "top", fit=FIT[style], spot=(0.0, y0 + 0.03 * (y1 - y0)))
    r.data["description"] = (
        f"{style.capitalize()} blue jeans from the front, golden stitching, turned-up pale cuffs: {LOOK[style]}. One "
        "piece (float / shake move it; it does not bend with a walking wearer's legs). " + r.wear_text()
        + " Colour variants light_blue, grey.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2", "jeans"),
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
        sheet.save(os.path.join(a.out, f"jeans-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
