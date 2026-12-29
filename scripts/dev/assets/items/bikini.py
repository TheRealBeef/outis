#!/usr/bin/env python3
"""Bikini in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the bottoms, face-on, lowest edge on y 0), top (the bra top above them, a clear gap
  between), tie_r / tie_l (the side ties at the hips) + wear (drawing-less: the shoulder line), the same in every style;
- ``PROPS``: each style's own contour points and sizes;
- ``draw_<style>(r, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + colour variants.

    python scripts/dev/assets/items/bikini.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/bikini.py --style simple --save

The bikini: pink with cream dots, a two-cup top on shoulder straps with a cream band, bottoms with a
cream waistband (the inside of the back in the shade tone) tied at both hips. Styles differ by shape language:
rounded = puffy hulls, fat loops, few big dots, flat; simple = straight cuts, faceted dots, kite ties and one hard
chord shade per piece; professional = real-ratio contours with slim straps, many small dots, a shade side, creases
and light streaks.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, even, fillet, ribbon, shade_split, soft, split_pieces  # noqa: E402
from outis_anim import spline as _spline  # noqa: E402

META = dict(id="bikini", name="bikini", emoji="1F459", group="objects", subgroup="clothing",
            tags=["bikini", "two-piece swimsuit", "swimsuit", "bathing suit", "swimwear", "swimming", "beach", "pool",
                  "clothing", "clothes", "wearable"],
            kind="object", template="object_rigid", drawn="front", main="cloth", tier=2)
REAL_H = 66

# part id: (parent, z, std)
SKELETON = {"body": (None, 0, "body"), "top": ("body", 1, None), "tie_r": ("body", 1, None),
            "tie_l": ("body", 1, None), "wear": ("body", 2, None)}

# H height; cup = right half of the top (neckline centre -> strap -> underarm -> band end -> band centre); band its
# height; pants = right half of the bottoms (back waist centre -> hip -> leg opening -> crotch); dip front waist dip;
# waist waistband height; tie = side knot; dot radius, (dx, dy) spacing, clear margin
PROPS = {
    "rounded": {"H": 146, "cup": [(0, -103), (11, -112), (21, -129), (22, -146), (35, -146), (37, -127), (49, -108),
                                  (49, -86), (0, -86)],
                "band": 9, "pants": [(0, -56), (44, -56), (46, -37), (27, -25), (14, 0), (0, 0)], "dip": 7, "waist": 9,
                "tie": (46, -47), "dot": 3.9, "step": (15, 11), "clear": 4.5},
    "simple": {"H": 148, "cup": [(0, -104), (21, -126), (21, -148), (31, -148), (33, -126), (45, -104), (45, -86),
                                 (0, -86)],
               "band": 8, "pants": [(0, -56), (42, -56), (45, -38), (25, -25), (12, 0), (0, 0)], "dip": 7, "waist": 8,
               "tie": (44, -48), "dot": 3.8, "step": (14, 10.5), "clear": 3.5},
    "professional": {"H": 152, "cup": [(0, -100), (10, -108), (19, -124), (21, -152), (26.5, -152), (28, -126),
                                       (36, -111), (41, -99), (41, -90), (0, -90)],
                     "band": 6, "pants": [(0, -53), (39, -55), (41, -45), (27, -32), (14, -14), (9, 0), (0, 0)],
                     "dip": 6, "waist": 5.5, "tie": (40, -50), "dot": 2.1, "step": (11, 8), "clear": 3.0},
}


def joints(P):
    (tx, ty), H = P["tie"], P["H"]
    return {"body": (0.0, 0.0), "top": (0.0, -H * 0.66), "tie_r": (-tx, ty), "tie_l": (tx, ty), "wear": (0.0, -H + 4)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def mirror(right):
    """A symmetric outline from its right half (top centre -> bottom centre)."""
    return [tuple(p) for p in right] + [(-x, y) for x, y in reversed(right) if abs(x) > 0.01]


def flip(pts, s):
    return [(s * x, y) for x, y in pts]


def window(hull, y0, y1):
    """The hull's pieces between two heights."""
    return split_pieces(clip(hull, [(-90, y0), (90, y0), (90, y1), (-90, y1)]))


def fill(r, pieces, colour):
    for pc in pieces:
        if len(pc) > 2:
            r.poly([list(p) for p in pc], colour, stroke="none")


def dip_y(P, x, y0):
    """The front waist edge: the corners' height at the hips, ``dip`` lower in the middle."""
    hw = P["pants"][1][0]
    return y0 + P["dip"] * math.cos(max(-1.0, min(1.0, x / hw)) * math.pi / 2)


def waist(r, P, hull, inset, straight=False):
    """The inside of the back over the front's dip, then the cream waistband along the front edge."""
    y0, h = P["pants"][1][1], P["waist"]
    hw = P["pants"][1][0] + 1.5 - inset
    xs = [-hw, -hw * 0.45, hw * 0.45, hw] if straight else [-hw + 2 * hw * i / 20 for i in range(21)]
    edge = [(x, dip_y(P, x, y0)) for x in xs]
    fill(r, split_pieces(clip(hull, [(-hw, y0 - 9), (hw, y0 - 9)] + edge[::-1])) if straight else
         [[(-hw, y0 + 0.4), (0, P["pants"][0][1] + 0.4), (hw, y0 + 0.4)] + edge[::-1]], "$cloth.shade")
    r.poly([list(p) for p in edge + [(x, y + h) for x, y in reversed(edge)]], "$trim", stroke="none")


def inside(poly, x, y, clear):
    """True when (x, y) is in the polygon and at least ``clear`` from its edge."""
    hit, near = False, 1e9
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if (ay > y) != (by > y) and x < ax + (bx - ax) * (y - ay) / (by - ay):
            hit = not hit
        d = (bx - ax) ** 2 + (by - ay) ** 2 or 1e-9
        t = max(0.0, min(1.0, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / d))
        near = min(near, math.hypot(ax + t * (bx - ax) - x, ay + t * (by - ay) - y))
    return hit and near >= clear


def dots(r, P, hull, y0, y1, sides=0, shift=0.0):
    """Cream dots in staggered rows, whole ones only, between two heights."""
    (dx, dy), rad = P["step"], P["dot"]
    row, y = 0, y1
    while y >= y0:
        for i in range(-6, 7):
            x = (i + (0.5 if row % 2 else 0.0)) * dx + shift
            if inside(hull, x, y, rad + P["clear"]):
                if sides:
                    r.poly([[x + rad * math.cos(2 * math.pi * (k + 0.5) / sides),
                             y + rad * math.sin(2 * math.pi * (k + 0.5) / sides)] for k in range(sides)], "$trim",
                           stroke="none")
                else:
                    r.ellipse(x, y, rad, rad, "$trim", stroke="none")
        row, y = row + 1, y - dy


def draw_rounded(r, P):
    J = joints(P)
    tx, ty = P["tie"]
    for pid, s in (("tie_r", -1), ("tie_l", 1)):
        part(r, J, pid)
        for (x, y) in ((13, -7), (10, 12)):
            r.capsule([s * (tx - 3), ty], [s * (tx + x), ty + y], 4.2, 6.2, "$cloth")
    part(r, J, "body")
    hull = even(fillet(mirror(P["pants"]), [0, 6, 7, 16, 5, 0, 5, 16, 7, 6], 5), 3)
    r.poly(hull, "$cloth", smooth=True)
    waist(r, P, hull, 2.5)
    dots(r, P, hull, -36, -13)
    part(r, J, "top")
    hull = even(fillet(mirror(P["cup"]), [7, 9, 9, 5, 5, 12, 9, 7, 0, 7, 9, 12, 5, 5, 9, 9], 5), 3)
    r.poly(hull, "$cloth", smooth=True)
    low = P["cup"][-1][1]
    fill(r, window(hull, low - P["band"], low + 2), "$trim")
    dots(r, P, hull, -132, low - P["band"] - 7.5, shift=P["step"][0] / 2)
    part(r, J, "wear")


def draw_simple(r, P):
    J = joints(P)
    tx, ty = P["tie"]
    for pid, s in (("tie_r", -1), ("tie_l", 1)):
        part(r, J, pid)
        for quad in ([(-4, -2), (12, -13), (17, -4), (-2, 4)], [(-4, 0), (3, -3), (15, 13), (6, 17)]):
            r.poly(fillet([(s * (tx + x), ty + y) for x, y in quad], 1.5, 3), "$cloth.shade" if s > 0 else "$cloth")
    part(r, J, "body")
    hull = fillet(mirror(P["pants"]), [0, 2, 2.5, 4, 2, 0, 2, 4, 2.5, 2], 3)
    r.poly(hull, "$cloth")
    fill(r, split_pieces(shade_split(hull, (2, 4), (34, -60), least=6)[1]), "$cloth.shade")
    waist(r, P, hull, 1.5, straight=True)
    dots(r, P, hull, -36, -12, sides=8)
    part(r, J, "top")
    hull = fillet(mirror(P["cup"]), 2, 3)
    r.poly(hull, "$cloth")
    fill(r, split_pieces(shade_split(hull, (18, -84), (39, -130), least=6)[1]), "$cloth.shade")
    low = P["cup"][-1][1]
    fill(r, window(hull, low - P["band"], low + 2), "$trim")
    dots(r, P, hull, -130, low - P["band"] - 7, sides=8, shift=P["step"][0] / 2)
    part(r, J, "wear")


def draw_professional(r, P):
    J = joints(P)
    tx, ty = P["tie"]
    for pid, s in (("tie_r", -1), ("tie_l", 1)):
        part(r, J, pid)
        for line, w0, w1 in (([(-2, 0), (4, 9), (5, 20)], 2.6, 3.8), ([(-2, 0), (8, 6), (12, 15)], 2.6, 3.8)):
            r.poly(ribbon([(s * (tx + x), ty + y) for x, y in line], w0, w1, tip=0), "$cloth.shade")
        r.poly(soft([(s * (tx + x), ty + y) for x, y in ((-3, -1), (6, -9), (13, -8), (12, -2), (3, 3))], 3, count=24),
               "$cloth", smooth=True)
    part(r, J, "body")
    p = P["pants"]
    leg = _spline(p[2:6], per=8, closed=False)
    hull = mirror(p[:2] + leg + [p[-1]])
    r.poly(hull, "$cloth")
    fill(r, [leg + [(4, -0.6), (12, -20), (24, -36), (29, -48), (39, -50)]], "$cloth.shade")
    for s in (1, -1):
        r.poly(ribbon(flip([(33, -41), (24, -42), (16, -41)], s), 2.2, 0.6, tip=3), "$cloth.shade", stroke="none")
    waist(r, P, hull, 1.6)
    dots(r, P, hull, -40, -8)
    part(r, J, "top")
    c = P["cup"]
    hull = mirror(_spline(c[:4], per=6, closed=False) + _spline(c[4:8], per=6, closed=False) + c[8:])
    r.poly(hull, "$cloth")
    low = c[-1][1]
    fill(r, split_pieces(shade_split(hull, (30, low + 2), (27, -128), least=4)[1]), "$cloth.shade")
    for s in (1, -1):
        # gathers rising from the band into each cup
        r.poly(ribbon(flip([(5, low - 7), (9, low - 13), (11, low - 19)], s), 2.4, 0.6, tip=3), "$cloth.shade",
               stroke="none")
    dots(r, P, hull, -124, low - P["band"] - 5.5, shift=P["step"][0] / 2)
    r.poly(soft([(-33, -109), (-30, -111), (-25, -121), (-27, -122)], 1.2, count=16), "$cloth.light", smooth=True,
           stroke="none")
    fill(r, window(hull, low - P["band"], low + 2), "$trim")
    part(r, J, "wear")


COLOURS = {
    "rounded": {"cloth": "#ff5c9a", "trim": "#fff3dc", "line": "#5e1434"},
    "simple": {"cloth": "#ff5c9a", "trim": "#fff3dc", "line": "#992f58"},
    "professional": {"cloth": "#cf5c86", "trim": "#f8efdc", "line": "#532436"},
}
VARIANTS = {
    "blue": {"rounded": {"cloth": "#3d8bff", "line": "#143468"}, "simple": {"cloth": "#3d8bff", "line": "#1f4f99"},
             "professional": {"cloth": "#3a7cc4", "line": "#1d4a7c"}},
    "red": {"rounded": {"cloth": "#e8443a", "line": "#5a1410"}, "simple": {"cloth": "#e8443a", "line": "#8b2822"},
            "professional": {"cloth": "#c94a3f", "line": "#50201b"}},
    "green": {"rounded": {"cloth": "#5cc46a", "line": "#1f4a24"}, "simple": {"cloth": "#5cc46a", "line": "#2f7a3b"},
              "professional": {"cloth": "#4e9a58", "line": "#1f3e23"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FIT = {"rounded": 1.2, "simple": 1.2, "professional": 1.12}
# where on the drawing the chest top lands (share of its height below the strap tops; negative = straps hang lower)
HANG = {"rounded": -0.12, "simple": 0.0, "professional": -0.02}


def build(style: str) -> Rig:
    """One style of the bikini: the shared skeleton and metadata, that style's drawing, colour variants."""
    r = Rig("Bikini", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, PROPS[style])
    _x0, y0, _x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": 50, "d": 1}, **META)
    r.view("front", {})
    for name, by_style in VARIANTS.items():
        r.variant("colour", name, colours=by_style[style])
    r.wear("spine", "top", fit=FIT[style], spot=(0.0, y0 + HANG[style] * (y1 - y0)))
    r.data["description"] = (
        f"{style.capitalize()} bikini, face-on: a two-cup top on shoulder straps above bottoms tied at both hips, a "
        "clear gap between them (the wearer shows through); pink with cream dots and bands, with blue, red and green "
        "colour variants. The two pieces move together (float / shake). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2", "bikini"),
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
        sheet.save(os.path.join(a.out, f"bikini-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
