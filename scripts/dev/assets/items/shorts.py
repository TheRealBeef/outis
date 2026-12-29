#!/usr/bin/env python3
"""shorts in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole pair laid out face-on, hems on y 0) and prop (the drawstring, pivot at its knot);
- ``PROPS``: proportions per style (waist, hip, hem and crotch points; trim widths);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + colour variants + how it is worn.

    python scripts/dev/assets/items/shorts.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/shorts.py --style simple --save

The shorts: two short wide legs either side of a crotch notch, a darker elastic waistband dipping at the front with the
darker inside back showing, a pale drawstring bow, pale side stripes and hem binding. Styles differ by shape language: rounded
= a puffy hull with pill hems, flat; simple = a straight-sided cut-card pair with a hard straight shade; professional =
a real-ratio contour with gathers, slanted pockets, folds and a light streak.

Rig coords: y down, hems on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, convex, even, fillet, ribbon, soft, spline, split_pieces, thick  # noqa: E402

META = dict(id="shorts", name="shorts", emoji="1FA73", group="objects", subgroup="clothing",
            tags=["shorts", "sports shorts", "gym shorts", "bermuda", "pants", "clothing", "clothes", "summer",
                  "sport", "wearable"],
            kind="object", template="object_rigid", size_cm={"h": 46, "w": 56, "d": 3}, drawn="front",
            main="cloth", tier=2)

SKELETON = {"body": (None, 0), "prop": ("body", 4)}

# H height, w waist half width, hip (x, y) on the outer side, ho / hi hem outer / inner (x, y), cr crotch (half width,
# y), dip front waist dip, bw waistband, hem binding height, st stripe width, si stripe inset
PROPS = {
    "rounded": {"H": 118, "w": 45, "hip": (60, -70), "ho": (70, -8), "hi": (17, 0), "cr": (5, -38),
                "dip": 9, "bw": 19, "hem": 13, "st": 9, "si": 7},
    "simple": {"H": 122, "w": 45, "hip": (60, -74), "ho": (73, -9), "hi": (13, 0), "cr": (3, -46),
               "dip": 9, "bw": 17, "hem": 11, "st": 9, "si": 7},
    "professional": {"H": 134, "w": 48, "hip": (65, -84), "ho": (80, -9), "hi": (10, 0), "cr": (1.5, -58),
                     "dip": 8, "bw": 14, "hem": 7, "st": 6.5, "si": 5.5},
}


def joints(P):
    return {"body": (0.0, -P["H"] / 2), "prop": (0.0, -P["H"] + P["dip"] + P["bw"] * 0.62)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def _mirror(pts):
    return [(-x, y) for x, y in pts]


def _side(P, curved):
    """The outer side, waist corner to hem."""
    pts = [(P["w"], -P["H"]), P["hip"], P["ho"]]
    return spline(pts, per=8, closed=False) if curved else pts


def side_x(P, y, curved):
    """The outer side's x at height y."""
    pts = _side(P, curved)
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if y0 <= y <= y1:
            return x0 + (x1 - x0) * (y - y0) / (y1 - y0)
    return pts[-1][0]


def dip_y(P, x):
    """The front waist edge: a shallow curve from the corners down to the middle."""
    return -P["H"] + P["dip"] * math.cos(max(-1.0, min(1.0, x / P["w"])) * math.pi / 2)


def waist(r, P, curved, hull):
    """The inside back of the waist and the elastic band in front of it, cut to the hull."""
    n, hw = 13, P["w"]
    xs = [-hw + 2 * hw * i / (n - 1) for i in range(n)]
    front = [(x, dip_y(P, x)) for x in xs]
    lw = side_x(P, -P["H"] + P["bw"], curved)
    low = [(x * lw / hw, dip_y(P, x) + P["bw"]) for x in xs]
    yb = -P["H"] + P["bw"] + P["dip"] + 6
    xb = side_x(P, yb, curved)
    window = convex([p for p in hull if p[1] <= yb] + [(-xb, yb), (xb, yb)])
    for pts, fill in ((front + low[::-1], "$band"), (front[::-1] + [(-hw, -P["H"]), (hw, -P["H"])], "$band.shade")):
        for pc in split_pieces(clip(pts, window)):
            r.poly(pc, fill, stroke="none")


def hem(P, s, curved):
    """One leg's binding: the strip along the slanted hem."""
    (xo, yo), (xi, yi), h = P["ho"], P["hi"], P["hem"]
    k = h / (yi - P["cr"][1])
    top_in = (xi + (P["cr"][0] - xi) * k, yi - h)
    top_out = (side_x(P, yo - h, curved), yo - h)
    return [(x * s, y) for x, y in (top_in, top_out, (xo, yo), (xi, yi))]


def stripe(P, s, curved):
    """The side stripe: a band following the outer seam from the waistband to the binding."""
    y0, y1 = -P["H"] + P["bw"] + 1.0, P["ho"][1] - P["hem"] + 1.5
    n = 12 if curved else 2
    ys = [y0 + (y1 - y0) * i / n for i in range(n + 1)]
    if not curved:
        ys = [y0, P["hip"][1], y1]
    out = [(side_x(P, y, curved) - P["si"], y) for y in ys]
    return [(x * s, y) for x, y in out + [(x - P["st"], y + 1.2) for x, y in out[::-1]]]


def draw_rounded(r, J, P):
    part(r, J, "body")
    rh = [(P["w"], -P["H"]), P["hip"], P["ho"], P["hi"], P["cr"]]
    rad = [7, 30, 11, 9, 6]
    hull = soft(rh + _mirror(rh)[::-1], rad + rad[::-1], count=96)
    r.poly(hull, "$cloth", smooth=True)
    waist(r, P, False, hull)
    for s in (1, -1):
        r.poly(stripe(P, s, True), "$trim", stroke="none")
        r.poly(even(fillet(hem(P, s, False), [2, 2, 13, 11]), 3), "$trim", smooth=True, stroke="none")
    x, y = J["prop"]
    part(r, J, "prop")
    for s in (1, -1):
        r.line([(x, y), (x + s * 9, y + 13), (x + s * 8, y + 27)], "$trim", 5.5)
        r.ellipse(x + s * 9, y - 1.5, 8.5, 5.5, "$trim", stroke="none")
    r.ellipse(x, y, 4.6, 4.6, "$trim", stroke="none")


def draw_simple(r, J, P):
    part(r, J, "body")
    rh = [(P["w"], -P["H"]), P["hip"], P["ho"], P["hi"], P["cr"]]
    rad = [2, 4, 3, 3, 1]
    hull = fillet(rh + _mirror(rh)[::-1], rad + rad[::-1], 3)
    r.poly(hull, "$cloth")
    # one straight cut down the right of each leg
    (xo, yo), (xi, yi), (cx, cy) = P["ho"], P["hi"], P["cr"]
    r.poly([P["hip"], (xo, yo), (xo - 28, yo + 3)], "$cloth.shade", stroke="none")
    r.poly([(-cx, cy), (-xi, yi - 1), (-xi - 20, yi - 3)], "$cloth.shade", stroke="none")
    waist(r, P, False, hull)
    for s in (1, -1):
        r.poly(stripe(P, s, False), "$trim", stroke="none")
        r.poly(fillet(hem(P, s, False), [0, 0, 3, 3], 3), "$trim", stroke="none")
    x, y = J["prop"]
    part(r, J, "prop")
    for s in (1, -1):
        r.poly([(x + s * 1, y - 1), (x + s * 6.5, y), (x + s * 13, y + 26), (x + s * 7, y + 27)], "$trim", stroke="none")
        r.poly([(x, y), (x + s * 15, y - 7), (x + s * 16, y + 5)], "$trim", stroke="none")
    r.rect(x - 4, y - 4, 8, 8, "$trim", r=1, stroke="none")


def draw_professional(r, J, P):
    part(r, J, "body")
    side = _side(P, True)
    inner = spline([P["hi"], (P["hi"][0] * 0.62, P["cr"][1] * 0.5), P["cr"]], per=6, closed=False)
    half = side + inner
    hull = half + _mirror(half)[::-1]
    r.poly(hull, "$cloth")
    hy, cy = P["hip"][1], P["cr"][1]
    # far side of each leg, folds from the crotch, gathers under the elastic
    low = [p for p in side if p[1] >= hy]
    r.poly(low + [(x - 13 * (y - hy) / (P["ho"][1] - hy), y) for x, y in low[::-1]], "$cloth.shade", stroke="none")
    ins = _mirror(inner)
    r.poly(ins + [(x - 11 * (y - cy) / -cy, y - 2.0 * (y - cy) / -cy) for x, y in ins[::-1]], "$cloth.shade", stroke="none")
    for s in (1, -1):
        r.poly(ribbon([(s * 3, cy + 1), (s * 15, cy - 5), (s * 27, cy - 14)], 3.0, 0.8, tip=3), "$cloth.shade", stroke="none")
        for x, ln in ((17, 15), (31, 11)):
            y = dip_y(P, x) + P["bw"]
            r.poly(ribbon([(s * x, y), (s * x * 1.05, y + ln / 2), (s * x * 1.1, y + ln)], 2.6, 0.8, tip=2),
                   "$cloth.shade", stroke="none")
    r.poly(ribbon([(3.2, -P["H"] + P["dip"] + P["bw"] + 2), (2.4, cy - 20), (0.6, cy)], 2.2, 1.4, tip=2), "$cloth.shade",
           stroke="none")
    r.poly(soft([(-49, hy + 6), (-44, hy + 6), (-49, -24), (-55, -24)], 2.2, count=24), "$cloth.light", smooth=True,
           stroke="none")
    waist(r, P, True, hull)
    for s in (1, -1):
        r.poly(stripe(P, s, True), "$trim", stroke="none")
        r.poly(hem(P, s, True), "$trim", stroke="none")
    x, y = J["prop"]
    part(r, J, "prop")
    for s in (1, -1):
        r.poly(thick(spline([(x, y), (x + s * 5, y + 12), (x + s * (6 if s > 0 else 8), y + 30)], per=6, closed=False), 3.0,
                     join="round"), "$trim", stroke="none")
        loop = spline([(x, y), (x + s * 9, y - 5.5), (x + s * 14, y - 0.5), (x + s * 9, y + 4)], per=6, closed=False)
        r.poly(thick(loop + [(x, y)], 2.8, join="round"), "$trim", stroke="none")
    r.ellipse(x, y, 3, 2.6, "$trim", stroke="none")


COLOURS = {
    "rounded": {"cloth": "#5cc46a", "band": "#3a9a4c", "trim": "#fff3dc", "line": "#17491f"},
    "simple": {"cloth": "#4cbf5e", "band": "#3b9149", "trim": "#fff3dc", "line": "#2a6b36"},
    "professional": {"cloth": "#4e9a58", "band": "#3c7d46", "trim": "#f8efdc", "line": "#1f4226"},
}
VARIANTS = {
    "blue": {
        "rounded": {"cloth": "#3d8bff", "band": "#2766cc", "line": "#143468"},
        "simple": {"cloth": "#3d8bff", "band": "#2c69c8", "line": "#22508f"},
        "professional": {"cloth": "#3a7cc4", "band": "#2d629c", "line": "#18324f"}},
    "red": {
        "rounded": {"cloth": "#e8443a", "band": "#b92d25", "line": "#5a1410"},
        "simple": {"cloth": "#e8443a", "band": "#ba332b", "line": "#8a2820"},
        "professional": {"cloth": "#c94a3f", "band": "#a03a31", "line": "#501d19"}},
    "grey": {
        "rounded": {"cloth": "#9aa3ad", "band": "#717a86", "line": "#2f3a48"},
        "simple": {"cloth": "#9aa3ad", "band": "#747d88", "line": "#48515c"},
        "professional": {"cloth": "#8b9097", "band": "#6b7077", "line": "#33383f"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FIT = {"rounded": 1.3, "simple": 1.3, "professional": 1.3}
LOOK = {"rounded": "a puffy pair with soft pill hems, flat bright cloth",
        "simple": "a straight-sided cut-card pair with a hard straight shade",
        "professional": "a real-ratio contour with gathers, folds and a light streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Shorts", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    _x0, y0, _x1, y1 = bounds(r.shapes())
    r.wear("hips", "top", fit=FIT[style], spot=(0.0, y0 + 0.05 * (y1 - y0)))
    r.data["description"] = (
        f"{style.capitalize()} green sports shorts from the front, darker elastic waistband, pale side stripes, hems and "
        f"drawstring bow: {LOOK[style]}. The drawstring (part prop) swings from its knot; the rest is one piece (float / "
        "shake move it; it does not bend with a walking wearer's legs). " + r.wear_text()
        + " Colour variants blue, red, grey.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2", "shorts"),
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
        sheet.save(os.path.join(a.out, f"shorts-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
