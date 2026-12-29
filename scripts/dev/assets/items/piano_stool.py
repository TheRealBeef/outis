#!/usr/bin/env python3
""""piano stool" (round, height-adjustable) in every style from one shared structure (Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the turned column and its feet) + post (the steel screw, hidden while the seat is low) +
  seat (the cushion: where a player sits);
- ``PROPS``: per style the seat's width, the column's profile and the feet;
- states low, high (the seat 10 cm up on its screw). Looks the same from every side.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, in_px, ribbon, spline  # noqa: E402

from _tool_kit import LINE_W, cli, dark, face, hull  # noqa: E402

META = dict(id="piano_stool", name="piano stool", group="objects", subgroup="household",
            tags=["piano stool", "stool", "seat", "sit", "round stool", "music", "furniture"], kind="object",
            template="object_rigid", drawn="side", main="cushion", tier=2,
            aliases=["stool", "round stool", "music stool", "piano chair"])

SKELETON = {"body": (None, 0, "body"), "post": ("body", -2, None), "seat": ("body", 2, None)}
REAL_H = 50.0
H = 140.0
RISE = 28.0

PROPS = {
    "rounded": {"sw": 58, "sh": 27, "col": [(-H + 34, 13), (-H + 52, 17), (-62, 12), (-34, 16)], "leg": (17, 13), "x": 50},
    "simple": {"sw": 56, "sh": 24, "col": [(-H + 32, 13), (-62, 10), (-30, 15)], "leg": (16, 12), "x": 50},
    "professional": {"sw": 52, "sh": 19, "col": [(-H + 26, 11), (-H + 34, 11), (-H + 38, 6), (-84, 10.5), (-66, 7), (-52, 6),
                                                 (-46, 11), (-30, 10)], "leg": (10, 7), "x": 47},
}
COLOURS = {
    "rounded": {"cushion": "#e8443a", "wood": "#c1632f", "steel": "#b8c4d2", "line": "#5a1410"},
    "simple": {"cushion": "#e8443a", "wood": "#bd6a38", "steel": "#b8c4d2", "line": "#8c2a22"},
    "professional": {"cushion": "#c94a3f", "wood": "#8a4b2c", "steel": "#b4bac1", "line": "#511e19"},
}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, J[pid], parent=parent, std=std, z=z)


def leg(r, style, P, s, fill):
    """A foot curving out from the column to the floor."""
    w0, w1 = P["leg"]
    x = P["x"] * s
    if style == "simple":
        r.poly([[s * 3, -46], [x - s * 4, -13], [x + s * 5, 0], [x - s * 14, 0], [s * 3, -26]], fill)
        return
    foot = -w1 / 2
    line = spline([(s * 3, -38), (x * 0.5, -31), (x * 0.86, -13), (x, foot)], per=7, closed=False)
    if style == "professional":
        line = spline([(s * 3, -40), (x * 0.4, -40), (x * 0.74, -18), (x * 0.94, foot - 1), (x * 1.08, foot)], per=7,
                      closed=False)
    r.poly(even(ribbon(line, w0, w1), 2.5), fill, smooth=True)
    if style == "rounded":
        r.ellipse(x, foot, w1 * 0.75, w1 / 2, fill)


def draw(r, style, P, J):
    col, sw, sh = P["col"], P["sw"], P["sh"]
    part(r, J, "body")
    for s in (-1, 1):
        leg(r, style, P, s, "$wood")
    if style == "simple":
        r.poly([[-7, -34], [7, -34], [9, -4], [-9, -4]], "$wood.shade")
    else:
        w = P["leg"][1]
        r.capsule([0, -34], [0, -w / 2 - 3], w * 0.5, w * 0.62, fill="$wood.shade")
    pts = [(-w, y) for y, w in col] + [(w, y) for y, w in reversed(col)]
    if style == "professional":
        a = spline([(-w, y) for y, w in col], per=5, closed=False)
        pts = a + [(-x, y) for x, y in reversed(a)]
    hull(r, style, pts, "$wood", 5)
    if style != "rounded":
        k = 0.88
        dark(r, [(x * k, y) for x, y in pts], (2, 0), (3, -H), "$wood.shade", 2)
    part(r, J, "post")
    r.rect(-6, -H + 12, 12, 46, "$steel", r=0 if style != "rounded" else 3)
    if style != "rounded":
        r.rect(1, -H + 13, 4.4, 44, "$steel.shade", stroke="none")
    part(r, J, "seat")
    y0, y1 = -H, -H + sh
    hull(r, style, [(-sw * 0.8, y1 - 2), (sw * 0.8, y1 - 2), (sw * 0.74, y1 + 9), (-sw * 0.74, y1 + 9)], "$wood", 4)
    if style == "professional":
        pts = spline([(-sw * 0.9, y0 + 1.5), (0, y0), (sw * 0.9, y0 + 1.5), (sw, y0 + sh * 0.45), (sw * 0.93, y1), (0, y1 + 1),
                      (-sw * 0.93, y1), (-sw, y0 + sh * 0.45)], per=6, closed=True)
        r.poly(pts, "$cushion")
        face(r, style, [(-sw * 0.9, y1 - 6), (sw * 0.93, y1 - 6), (sw * 0.88, y1 - 0.8), (-sw * 0.86, y1 - 0.8)],
             "$cushion.shade", 2)
        face(r, style, [(-sw * 0.8, y0 + 4), (-sw * 0.1, y0 + 3), (-sw * 0.1, y0 + 5.4), (-sw * 0.82, y0 + 6.6)], "#ffffff", 1)
    else:
        box = [(-sw, y0), (sw, y0), (sw, y1), (-sw, y1)]
        if style == "simple":
            box = [(-sw * 0.9, y0), (sw * 0.9, y0), (sw, y0 + 8), (sw, y1 - 5), (sw * 0.94, y1), (-sw * 0.94, y1),
                   (-sw, y1 - 5), (-sw, y0 + 8)]
        hull(r, style, box, "$cushion", 13)
        if style == "rounded":
            face(r, style, [(-sw + 9, y1 - 10), (sw - 5, y1 - 10), (sw - 9, y1 - 4), (-sw + 14, y1 - 4)], "$cushion.shade", 3)
        else:
            dark(r, [(x * 0.97, y) for x, y in box], (-sw * 0.2, y1 + 1), (sw + 4, y0 + 4), "$cushion.shade", 4)


LOOK = {"rounded": "a puffy cushion on a fat turned column", "simple": "a cut-card cushion on straight feet",
        "professional": "a padded seat on a slim turned column with curved feet"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Piano stool", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    draw(r, style, P, {"body": [0.0, 0.0], "post": [0.0, -H + 30.0], "seat": [0.0, -H]})
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), 1), "d": 36}, **META)
    r.mark("seat", use="sit")
    r.state("low", {"seat": {"y": 0}, "post": {"y": 0}})
    r.state("high", {"seat": {"y": in_px(-RISE)}, "post": {"y": in_px(-RISE)}})
    r.data["description"] = (f"{style.capitalize()} round piano stool, {REAL_H:g} cm: {LOOK[style]}; red cushion, brown "
                             "wood. Sit on part seat. States low, high (seat 10 cm up on a steel screw). Looks the same "
                             "from every side; goes with piano.")
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
