#!/usr/bin/env python3
"""Library shelves (a tall double bay of wall shelving packed with books, a coloured sign panel over each bay) in
every style, from the room fixture kit (_fixture.py). Drawn front-on. Real size 230 x 240 x 35 cm; built-in shelving
fixed to the wall and standing on the floor (place wall, mount 0), so it fits the back wall and the side walls.

    python scripts/dev/assets/items/library_shelves.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, poly, run, slab  # noqa: E402

META = dict(id="library_shelves", name="library shelves", group="objects", subgroup="household",
            tags=["library shelves", "book stack", "bookshelves", "bookcase", "books", "library", "study", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 240, "w": 230, "d": 35}, drawn="front", main="wood",
            tier=2, aliases=["book stacks", "library bookcase", "wall of books"])
PROPS = {"rounded": {"W": 268, "H": 280, "t": 11, "top": 34, "B": 12, "rows": 4, "wide": (17, 23)},
         "simple": {"W": 268, "H": 280, "t": 9, "top": 32, "B": 12, "rows": 4, "wide": (14, 20)},
         "professional": {"W": 268, "H": 280, "t": 6, "top": 28, "B": 11, "rows": 5, "wide": (10, 16)}}
COLOURS = {
    "rounded": {"wood": "#c98a4b", "back": "#7a4e2a", "red": "#e8443a", "blue": "#3d8bff", "green": "#5cc46a",
                "yellow": "#ffd23f", "cream": "#fff3dc", "plinth": "#5a4636", "line": "#3a2c22"},
    "simple": {"wood": "#bf7f43", "back": "#74492a", "red": "#d9483b", "blue": "#3f86e0", "green": "#5aa356",
               "yellow": "#f5c93a", "cream": "#f6f1e7", "plinth": "#6b5442", "line": "#5a3f28"},
    "professional": {"wood": "#94633d", "back": "#54371f", "red": "#a8433a", "blue": "#3c6a9e", "green": "#4a8055",
                     "yellow": "#c9a040", "cream": "#e9e2d0", "plinth": "#5d4a3e", "line": "#33251a"},
}
FILLS = ("$red", "$blue", "$cream", "$green", "$yellow", "$blue", "$red", "$green")


def books(r, style, x, y, w, h, seed, wide, sets=3):
    """A shelf of upright books standing on y, from x over w, at most h high: ``sets`` runs of same-coloured books (one
    stepped outline each) and one path of the spine edges, a gap at one end. The run comes from ``seed`` (no
    random: the same shelf every build)."""
    lo, hi = wide
    gap = lo * (0.5 + 0.25 * (seed % 3))
    n = max(sets, round((w - gap) / ((lo + hi) / 2)))
    raw = [lo + (seed * 7 + i * 5) % (hi - lo + 1) for i in range(n)]
    k = (w - gap) / sum(raw)
    left = x + (gap if seed % 2 else 0)
    cuts = [round(n * (j + (0.12 if (seed + j) % 2 else -0.1) * (0 < j < sets)) / sets) for j in range(sets + 1)]
    edges = []
    for j in range(sets):
        pts, x0 = [], left
        for i in range(cuts[j], cuts[j + 1]):
            top = y - h * (0.7 + 0.055 * ((seed * 3 + i * 4) % 6))
            pts += [[left, top], [left + raw[i] * k, top]]
            if i > cuts[j]:
                edges.append(f"M {left:.1f} {max(top, pts[-3][1]):.1f} L {left:.1f} {y:.1f}")
            left += raw[i] * k
        poly(r, style, pts + [[left, y], [x0, y]], FILLS[(seed * 3 + j) % len(FILLS)], rad=2.5)
    r.path(" ".join(edges), "none", stroke="$line", stroke_width=LINE_W[style] * 0.7)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, t, top, B, rows = (P[k] for k in ("W", "H", "t", "top", "B", "rows"))
    r = Rig("Library shelves", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    plinth(r, style, x0, W, B)
    slab(r, style, x0, -H + 8, W, H - 8 - B, "$wood", shade=False)
    bw = (W - 3 * t) / 2
    y0 = -H + top
    ih = (H - top - B - t * rows) / rows
    for bay in range(2):
        bx = x0 + t + bay * (bw + t)
        slab(r, style, bx, y0, bw, rows * (ih + t) - t, "$back", shade=False)
        for row in range(rows - 1):
            slab(r, style, bx, y0 + (row + 1) * (ih + t) - t, bw, t, "$wood", shade=False)
        for row in range(rows):
            y = y0 + row * (ih + t)
            books(r, style, bx + 2, y + ih, bw - 4, ih - 3, 1 + row * 3 + bay * 5, P["wide"])
        sign = ("$green", "$blue")[bay]
        slab(r, style, bx + bw * 0.2, -H + 13, bw * 0.6, top - 19, sign, shade=False)
    slab(r, style, x0 - 4, -H, W + 8, 10, "$wood", shade=False)
    if style == "professional":
        r.rect(x0, -H + 2, W * 0.45, 3.6, "$wood.light", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} library shelves seen front-on: a tall wooden double bay packed with "
                             "coloured books, a green and a blue sign panel over the bays. Room fixture fixed to a wall "
                             "and standing on the floor: wall_* and side_* slots (mount 0).")
    return r


if __name__ == "__main__":
    sys.exit(run("library_shelves", build))
