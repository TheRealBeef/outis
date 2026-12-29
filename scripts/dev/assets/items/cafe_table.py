#!/usr/bin/env python3
"""Cafe table in every style (room-set furniture, kit: _fixture.py): a small round pedestal table with a chair on
either side, two cups and a flower in a vase. Front view, 150 x 100 x 70 cm (vase included), floor item.

    python scripts/dev/assets/items/cafe_table.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="cafe_table", name="cafe table", group="objects", subgroup="household",
            tags=["cafe table", "bistro table", "table for two", "table and chairs", "round table", "cafe",
                  "restaurant", "furniture"], kind="object", template="object_rigid",
            size_cm={"h": 100, "w": 150, "d": 70}, drawn="front", main="seat", tier=2,
            aliases=["bistro table", "table for two", "coffee shop table"])
PROPS = {"rounded": {"R": 47, "D": 9, "T": 9, "leg": 8, "bar": 8},
         "simple": {"R": 47, "D": 8, "T": 7, "leg": 7, "bar": 7},
         "professional": {"R": 48, "D": 8, "T": 5, "leg": 5, "bar": 5}}
COLOURS = {
    "rounded": {"seat": "#3fa56d", "top": "#cf9252", "iron": "#626a74", "cup": "#fffaf0", "coffee": "#6b3f22",
                "vase": "#5aa9ff", "petal": "#ff6f7d", "stem": "#4fb35c", "line": "#3a2c22"},
    "simple": {"seat": "#3aa865", "top": "#c4854a", "iron": "#606872", "cup": "#fbf6ec", "coffee": "#6b3f22",
               "vase": "#4d95e0", "petal": "#ee5b68", "stem": "#4a9a52", "line": "#3a332c"},
    "professional": {"seat": "#3d7a57", "top": "#a8784e", "iron": "#59616a", "cup": "#f7f4ee", "coffee": "#5a3823",
                     "vase": "#4f80ae", "petal": "#c8505c", "stem": "#4a854e", "line": "#2f2c29"},
}
SEAT, BACK, TOP = -58.0, -110.0, -97.0


def _chair(r, style, P, side):
    """A side-on chair facing the table (side -1 = left of it): sloped back, seat, two splayed legs."""
    g, b = P["leg"], P["bar"]
    out, inn = side * 88.0, side * 46.0

    def bar(a, c, w, fill):
        dx = w / 2
        poly(r, style, [[a[0] - dx, a[1]], [a[0] + dx, a[1]], [c[0] + dx, c[1]], [c[0] - dx, c[1]]], fill, rad=2.0)

    bar((out - side * 5, SEAT), (out + side * 2, 0), g, "$iron")
    bar((inn + side * 5, SEAT), (inn, 0), g, "$iron")
    bar((out + side * 3, BACK), (out - side * 5, SEAT + 3), b, "$iron")
    poly(r, style, [[out + side * 8, BACK - 4], [out - side * 4, BACK - 4], [out - side * 8, BACK + 26],
                    [out + side * 4, BACK + 26]], "$seat", rad=4.0)
    lo, hi = sorted((out, inn))
    slab(r, style, lo - 2, SEAT - 4, hi - lo + 4, 10, "$seat", shade=False)


def _cup(r, style, cx, y, side):
    slab(r, style, cx - 11, y - 4, 22, 5.5, "$cup", shade=False)
    r.ring(cx + side * 8, y - 9, 5.2, 2.4, "$cup")
    poly(r, style, [[cx - 8, y - 15], [cx + 8, y - 15], [cx + 5, y - 3], [cx - 5, y - 3]], "$cup", rad=2.0)


def build(style: str) -> Rig:
    P = PROPS[style]
    R, D, T, leg = P["R"], P["D"], P["T"], P["leg"]
    r = Rig("Cafe table", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    for side in (-1, 1):
        _chair(r, style, P, side)
    poly(r, style, [[-24, 0], [-21, -6], [-leg, -11], [leg, -11], [21, -6], [24, 0]], "$iron", rad=2.0)
    slab(r, style, -leg * 0.7, TOP + T, leg * 1.4, -TOP - T - 9, "$iron", shade=False)
    if style == "simple":
        r.rect(-R, TOP, 2 * R, T, "$top.shade")
    else:
        r.ellipse(0, TOP + T, R, D, "$top.shade")
    r.ellipse(0, TOP, R, D, "$top")
    if style == "professional":
        r.ellipse(-R * 0.3, TOP - D * 0.35, R * 0.45, D * 0.35, "$top.light", stroke="none")
    y = TOP - 1
    r.line([[0, y - 14], [1, y - 25]], "$stem", 3.2, smooth=False)
    for i, (dx, dy) in enumerate(((-4.5, 0), (4.5, 0), (0, -4.5), (0, 4.5))):
        r.circle(1 + dx, y - 28 + dy, 4.0, "$petal", stroke="none")
    r.circle(1, y - 28, 2.8, "$cup", stroke="none")
    poly(r, style, [[-5, y - 16], [5, y - 16], [7, y], [-7, y]], "$vase", rad=2.0)
    _cup(r, style, -26, y + 2, 1)
    _cup(r, style, 26, y + 2, -1)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} cafe table seen front-on: a small round wooden top on an iron "
                             "pedestal, a green chair on either side facing it, two cups and a flower in a blue vase. "
                             "Room furniture: floor_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("cafe_table", build))
