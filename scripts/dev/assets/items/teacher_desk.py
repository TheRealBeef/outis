#!/usr/bin/env python3
"""Teacher's desk (a wooden desk with a front panel and a drawer block; a stack of books, papers and a red
apple on it) in every style, from the room fixture kit (_fixture.py). Drawn front-on, as the class sees it. Real size
100 x 150 x 70 cm (books included); floor item.

    python scripts/dev/assets/items/teacher_desk.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, drawer, poly, run, slab, top_band  # noqa: E402

META = dict(id="teacher_desk", name="teacher's desk", group="objects", subgroup="household",
            tags=["teacher's desk", "desk", "writing desk", "classroom", "school", "office", "furniture"],
            kind="object", template="object_rigid", size_cm={"h": 100, "w": 150, "d": 70}, drawn="front", main="wood",
            tier=2, aliases=["teacher desk", "writing desk"])
PROPS = {"rounded": {"W": 200, "H": 100, "T": 13, "D": 20, "L": 14, "Q": 62, "b": 11},
         "simple": {"W": 200, "H": 100, "T": 10, "D": 19, "L": 12, "Q": 62, "b": 11},
         "professional": {"W": 202, "H": 101, "T": 7, "D": 18, "L": 9, "Q": 60, "b": 10}}
COLOURS = {
    "rounded": {"wood": "#b9713a", "metal": "#ffd98a", "red": "#e8443a", "blue": "#3d8bff", "green": "#5cc46a",
                "page": "#fff8e8", "stem": "#5a4636", "line": "#33241a"},
    "simple": {"wood": "#b06c38", "metal": "#f0cf86", "red": "#d9483b", "blue": "#3f86e0", "green": "#5aa356",
               "page": "#fbf6ea", "stem": "#6b5442", "line": "#553620"},
    "professional": {"wood": "#8f623d", "metal": "#c9d0d7", "red": "#c94a3f", "blue": "#3a7cc4", "green": "#4e9a58",
                     "page": "#f4f2ec", "stem": "#5d4a3e", "line": "#33271d"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, T, D, L, Q, b = (P[k] for k in ("W", "H", "T", "D", "L", "Q", "b"))
    r = Rig("Teacher's desk", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    slab(r, style, x0 + 8, -H + T, L, H - T, "$wood", shade=False)
    slab(r, style, x0 + 8 + L, -H + T, W - 16 - L - Q, 56, "$wood.shade", shade=False)
    qx, qh = W / 2 - 8 - Q, H - T
    slab(r, style, qx, -qh, Q, qh, "$wood", shade=False)
    dh = (qh - 8 - 4 * 4) / 3
    for i in range(3):
        dy = -qh + 4 + i * (dh + 4)
        if style == "professional":  # the kit handle's light line is under this wide item's smallest feature
            slab(r, style, qx + 5, dy, Q - 10, dh, "$wood", shade=False)
            r.rrect(qx + Q / 2 - 9, dy + dh / 2 - 2, 18, 4, 2, "$metal")
        else:
            drawer(r, style, qx + 5, dy, Q - 10, dh, "$wood", knob="$metal")
    top_band(r, style, x0, -H, W, D, "$wood")
    y = -H - D * 0.35
    for i, (bw, fill) in enumerate(((56, "$blue"), (48, "$red"), (52, "$green"))):
        slab(r, style, x0 + 24 + i * 3, y - (i + 1) * b, bw, b, fill, shade=False)
        slab(r, style, x0 + 24 + i * 3 + bw - 9, y - (i + 1) * b + 2.5, 9, b - 5, "$page", shade=False)
    poly(r, style, [[-12, -H - 4], [32, -H - 4], [29, -H - D + 5], [-8, -H - D + 5]], "$page", rad=2.0)
    ax, ay, ar = W * 0.32, -H - D * 0.35 - 11, 12.0
    if style == "simple":
        r.poly([[ax - 11, ay - 7], [ax - 5, ay - 11], [ax + 5, ay - 11], [ax + 11, ay - 7], [ax + 12, ay + 3],
                [ax + 6, ay + 11], [ax - 6, ay + 11], [ax - 12, ay + 3]], "$red")
    else:
        r.ellipse(ax, ay, ar, ar * 0.94, "$red")
    if style == "professional":
        r.ellipse(ax - 4.5, ay - 4, 2.6, 3.6, "$red.light", stroke="none")
    r.line([[ax, ay - 9], [ax + 2, ay - 18]], "$stem", 3.6, smooth=False)
    poly(r, style, [[ax + 2, ay - 13], [ax + 9, ay - 20], [ax + 15, ay - 17], [ax + 9, ay - 12]], "$green", rad=2.0)
    slab(r, style, x0, -H, W, T, "$wood", shade=style == "simple")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} teacher's desk seen front-on: a wooden desk with a modesty panel and "
                             "three drawers, on it a stack of books, a sheet of paper and a red apple. Room "
                             "furniture: floor_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("teacher_desk", build))
