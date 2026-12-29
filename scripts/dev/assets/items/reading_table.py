#!/usr/bin/env python3
"""Reading table (a long library table with two green-shaded lamps, an open book and a pile of books, two chairs
tucked in at the near side) in every style, from the room fixture kit (_fixture.py). Drawn front-on. Real size
190 x 118 x 95 cm (lamps included, the top 75 cm); floor item.

    python scripts/dev/assets/items/reading_table.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab, top_band  # noqa: E402

META = dict(id="reading_table", name="reading table", group="objects", subgroup="household",
            tags=["reading table", "library table", "study table", "table", "banker's lamp", "library", "books", "chair",
                  "furniture"], kind="object", template="object_rigid", size_cm={"h": 118, "w": 190, "d": 95},
            drawn="front", main="wood", tier=2, aliases=["library table", "study table"])
PROPS = {"rounded": {"W": 252, "H": 100, "T": 13, "D": 24, "L": 15, "S": 58, "leg": 9, "stem": 6, "lamp": 58},
         "simple": {"W": 252, "H": 100, "T": 10, "D": 23, "L": 13, "S": 56, "leg": 8, "stem": 5, "lamp": 56},
         "professional": {"W": 252, "H": 100, "T": 8, "D": 22, "L": 11, "S": 54, "leg": 6, "stem": 4, "lamp": 56}}
COLOURS = {
    "rounded": {"wood": "#c98a4b", "chair": "#c2453f", "shade": "#35a866", "brass": "#e0b040", "page": "#fff8e8",
                "red": "#e8443a", "blue": "#3d8bff", "glow": "#fff0a8", "line": "#3a2c22"},
    "simple": {"wood": "#bf7f43", "chair": "#b5433b", "shade": "#33955c", "brass": "#d9aa3c", "page": "#fbf6ea",
               "red": "#d9483b", "blue": "#3f86e0", "glow": "#ffeb9c", "line": "#5a3f28"},
    "professional": {"wood": "#94633d", "chair": "#8e3a35", "shade": "#2f7350", "brass": "#b8954a", "page": "#f1ecdf",
                     "red": "#a8433a", "blue": "#3c6a9e", "glow": "#f7e6a6", "line": "#33251a"},
}


def _chair(r, style, P, cx):
    """A chair from behind: two legs, the seat edge, a padded red back."""
    S, g = P["S"], P["leg"]
    seat, top = -52.0, -92.0
    for sx in (cx - S / 2 + 3, cx + S / 2 - 3 - g):
        slab(r, style, sx, top + 20, g, -top - 20, "$wood.shade", shade=False)
    slab(r, style, cx - S / 2, seat, S, 9, "$chair.shade", shade=False)
    if style == "rounded":
        r.rrect(cx - S / 2, top, S, 34, 11, "$chair")
    else:
        slab(r, style, cx - S / 2, top, S, 30, "$chair", shade=style == "simple", gloss=False)
    if style == "professional":
        r.rect(cx - S / 2 + 4, top + 4, S * 0.5, 3.2, "$chair.light", stroke="none")


def _lamp(r, style, P, cx, y):
    """A banker's lamp: brass foot and stem, a long green shade, its warm underside."""
    h, s = P["lamp"], P["stem"]
    slab(r, style, cx - 13, y - 6, 26, 6, "$brass", shade=False)
    slab(r, style, cx - s / 2, y - h + 14, s, h - 18, "$brass", shade=False)
    slab(r, style, cx - 22, y - h + 19, 44, 6, "$glow", shade=False)
    pts = [[cx - 19, y - h], [cx + 19, y - h], [cx + 28, y - h + 21], [cx - 28, y - h + 21]]
    poly(r, style, pts, "$shade", rad=7.0)
    if style == "simple":
        r.poly([[cx + 6, y - h], [cx + 19, y - h], [cx + 28, y - h + 21], [cx + 14, y - h + 21]], "$shade.shade",
               stroke="none")
    elif style == "professional":
        r.poly([[cx - 15, y - h + 4], [cx + 4, y - h + 4], [cx + 3, y - h + 8], [cx - 17, y - h + 8]], "$shade.light",
               stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, T, D, L = (P[k] for k in ("W", "H", "T", "D", "L"))
    r = Rig("Reading table", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0, k = -W / 2, D * 0.6
    for sx in (x0 + k + 10, W / 2 - k - 10 - L):
        slab(r, style, sx, -H + T, L, H - T - D * 0.5, "$wood.shade", shade=False)
    for sx in (x0 + 5, W / 2 - 5 - L):
        slab(r, style, sx, -H + T, L, H - T, "$wood", shade=False)
    slab(r, style, x0 + 9, -H + T, W - 18, 18, "$wood.shade", shade=False)
    top_band(r, style, x0, -H, W, D, "$wood")
    y1, y2 = -H - 3, -H - D + 6
    poly(r, style, [[-33, y1], [0, y1 - 1], [0, y2], [-27, y2 + 1]], "$page", rad=2.0)
    poly(r, style, [[0, y1 - 1], [33, y1], [27, y2 + 1], [0, y2]], "$page.shade", rad=2.0)
    for i, (dx, bw, fill) in enumerate(((0, 38, "$blue"), (2, 34, "$red"))):
        slab(r, style, W * 0.36 - bw / 2 + dx, -H - 5 - (i + 1) * 10, bw, 10, fill, shade=False)
    for cx in (-W * 0.3, W * 0.2):
        _lamp(r, style, P, cx, -H - D * 0.4)
    slab(r, style, x0, -H, W, T, "$wood", shade=style == "simple")
    for cx in (-W * 0.22, W * 0.22):
        _chair(r, style, P, cx)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} library reading table seen front-on: a long wooden table with two "
                             "green-shaded brass lamps, an open book and two closed ones, two chairs with red backs tucked in, "
                             "their backs to the camera. Room furniture: floor_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("reading_table", build))
