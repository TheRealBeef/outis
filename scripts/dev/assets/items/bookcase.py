#!/usr/bin/env python3
"""Bookcase (a low open bookcase with two shelves of books and a globe on top) in every style, from the room
fixture kit (_fixture.py). Drawn front-on. Real size 125 x 120 x 35 cm (globe included, the case itself 88 cm); floor
item, against a wall.

    python scripts/dev/assets/items/bookcase.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="bookcase", name="bookcase", group="objects", subgroup="household",
            tags=["bookcase", "bookshelf", "books", "globe", "classroom", "library", "study", "furniture"],
            kind="object", template="object_rigid", size_cm={"h": 125, "w": 120, "d": 35}, drawn="front", main="wood",
            tier=2, aliases=["bookshelf", "low bookcase"])
PROPS = {"rounded": {"W": 164, "H": 118, "t": 10, "D": 9, "B": 8, "R": 19},
         "simple": {"W": 164, "H": 118, "t": 8, "D": 9, "B": 8, "R": 19},
         "professional": {"W": 164, "H": 120, "t": 6, "D": 8, "B": 7, "R": 18}}
COLOURS = {
    "rounded": {"wood": "#d29a55", "red": "#e8443a", "blue": "#3d8bff", "green": "#5cc46a", "yellow": "#ffd23f",
                "sea": "#5ab8f5", "land": "#5cc46a", "metal": "#8a6a3a", "plinth": "#5a4636", "line": "#3a2c22"},
    "simple": {"wood": "#c98a4b", "red": "#d9483b", "blue": "#3f86e0", "green": "#5aa356", "yellow": "#f5c93a",
               "sea": "#58aee6", "land": "#5aa356", "metal": "#8a6a3a", "plinth": "#6b5442", "line": "#5a3f28"},
    "professional": {"wood": "#a8784e", "red": "#c94a3f", "blue": "#3a7cc4", "green": "#4e9a58",
                     "yellow": "#e2b843", "sea": "#6aa7d6", "land": "#4e9a58", "metal": "#8f7a4c",
                     "plinth": "#5d4a3e", "line": "#3d2f24"},
}
# (width, share of the shelf's height, colour) left to right, per shelf; a gap = None
BOOKS = [[(14, 0.86, "$red"), (11, 0.74, "$yellow"), (15, 0.9, "$blue"), (12, 0.78, "$green"), (14, 0.84, "$red"),
          (22, 0, None), (13, 0.8, "$blue"), (15, 0.88, "$yellow")],
         [(15, 0.8, "$green"), (13, 0.88, "$blue"), (24, 0, None), (12, 0.76, "$yellow"), (15, 0.9, "$red"),
          (13, 0.8, "$green"), (12, 0.86, "$blue"), (13, 0.74, "$red")]]


def _globe(r, style, y, R):
    cx, cy = 34.0, y - 13 - R
    slab(r, style, cx - 15, y - 6, 30, 6, "$metal", shade=False)
    slab(r, style, cx - 3, y - 14, 6, 10, "$metal", shade=False)
    if style == "simple":
        a, c = R * 0.42, R
        r.poly([[cx - a, cy - c], [cx + a, cy - c], [cx + c, cy - a], [cx + c, cy + a], [cx + a, cy + c],
                [cx - a, cy + c], [cx - c, cy + a], [cx - c, cy - a]], "$sea")
    else:
        r.circle(cx, cy, R, "$sea")
    poly(r, style, [[cx - 13, cy - 7], [cx - 5, cy - 14], [cx + 3, cy - 10], [cx - 2, cy - 2], [cx - 5, cy + 5],
                    [cx - 10, cy + 1]], "$land", rad=3.0, stroke="none")
    poly(r, style, [[cx + 3, cy + 1], [cx + 11, cy - 3], [cx + 14, cy + 4], [cx + 6, cy + 13]], "$land", rad=3.0,
         stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, t, D, B, R = (P[k] for k in ("W", "H", "t", "D", "B", "R"))
    r = Rig("Bookcase", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    plinth(r, style, x0, W, B)
    slab(r, style, x0, -H + t, W, H - t - B, "$wood", shade=False)
    ih = (H - B - 3 * t) / 2
    for row, books in enumerate(BOOKS):
        y0 = -H + t + row * (ih + t)
        slab(r, style, x0 + t, y0, W - 2 * t, ih, "$wood.shade", shade=False)
        x = x0 + t + 4
        for bw, share, fill in books:
            if fill:
                slab(r, style, x, y0 + ih * (1 - share), bw, ih * share, fill, shade=False)
                if style == "professional":
                    r.rect(x + 3, y0 + ih * (1 - share) + 6, bw - 6, 3, f"{fill}.light", stroke="none")
            x += bw + 1.5
    top_band(r, style, x0 - 3, -H, W + 6, D, "$wood")
    _globe(r, style, -H - D * 0.4, R)
    slab(r, style, x0 - 3, -H, W + 6, t, "$wood", shade=False, gloss=False)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} low bookcase seen front-on: a wooden case with two shelves of coloured "
                             "books, a globe on a stand on top. Room furniture: stands in a floor_back_* slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("bookcase", build))
