#!/usr/bin/env python3
"""Bookshelf (a tall open case, four shelves of books, a vase and a storage box) in every style, from the room fixture
kit (_fixture.py). Drawn front-on. Real size 190 x 90 x 30 cm; items row room {place floor}.

    python scripts/dev/assets/items/bookshelf.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, plinth, run, slab  # noqa: E402

META = dict(id="bookshelf", name="bookshelf", group="objects", subgroup="household",
            tags=["bookshelf", "bookcase", "books", "shelves", "library", "living room", "furniture", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 190, "w": 90, "d": 30}, drawn="front", main="wood",
            tier=2, aliases=["bookcase", "book shelf", "shelves"])
PROPS = {"rounded": {"W": 104, "H": 218, "T": 9, "B": 9, "n": 6},
         "simple": {"W": 104, "H": 218, "T": 7, "B": 9, "n": 6},
         "professional": {"W": 104, "H": 219, "T": 5, "B": 8, "n": 9}}
COLOURS = {
    "rounded": {"wood": "#c98a4b", "back": "#7a5132", "red": "#e0574a", "blue": "#4a90e2", "green": "#5cb85c",
                "yellow": "#ffcf4a", "cream": "#fff3dc", "line": "#4a2f1c"},
    "simple": {"wood": "#c98a4b", "back": "#7a5132", "red": "#d2483f", "blue": "#3d85e0", "green": "#4fa857",
               "yellow": "#f2c033", "cream": "#f6f1e7", "line": "#5a3f28"},
    "professional": {"wood": "#a8784e", "back": "#65452f", "red": "#b84a40", "blue": "#3a72b0", "green": "#4f8f5b",
                     "yellow": "#d9b04a", "cream": "#efe8d8", "line": "#3d2f24"},
}
# per shelf, top down: (colour, height share, width share) of each book; the share of the shelf the row fills
ROWS = ((("$red", .82, 1.0), ("$blue", .72, .9), ("$cream", .8, 1.1), ("$green", .66, .9), ("$yellow", .76, 1.0),
         ("$blue", .84, 1.1), ("$red", .7, .9), ("$green", .8, 1.0), ("$cream", .72, 1.0)),
        (("$green", .8, 1.1), ("$yellow", .68, .9), ("$red", .78, 1.0), ("$blue", .82, 1.0), ("$cream", .7, 1.0),
         ("$red", .8, 1.0), ("$green", .74, 1.0), ("$yellow", .8, .9), ("$blue", .7, 1.1)),
        (("$blue", .78, 1.0), ("$red", .84, 1.1), ("$yellow", .7, .9), ("$green", .8, 1.0), ("$cream", .82, 1.0),
         ("$blue", .72, .9), ("$yellow", .8, 1.0), ("$red", .74, 1.0), ("$green", .82, 1.1)),
        (("$cream", .8, 1.0), ("$green", .84, 1.0), ("$blue", .76, 1.1), ("$red", .82, 1.0), ("$yellow", .72, .9),
         ("$green", .8, 1.0), ("$cream", .74, 1.0), ("$blue", .84, 1.0), ("$red", .78, 1.0)))


def _books(r, style, x, base, w, h, row, n):
    """A row of upright books, touching, standing on ``base``."""
    row = row[:n]
    unit = w / sum(b[2] for b in row)
    for i, (fill, hs, ws) in enumerate(row):
        bw, bh = unit * ws, h * hs
        slab(r, style, x, base - bh, bw, bh, fill, shade=False)
        if style != "rounded" and i % 2 == 0:
            tone = "$back" if fill == "$cream" else "$cream"
            r.rect(x + bw * 0.2, base - bh * 0.8, bw * 0.6, 6.0 if style == "simple" else 3.0, tone, stroke="none")
        x += bw


def _vase(r, style, cx, base, h):
    w = h * 0.62
    if style == "simple":
        pts = [[cx - w * .3, base], [cx + w * .3, base], [cx + w * .5, base - h * .5], [cx + w * .22, base - h * .8],
               [cx + w * .3, base - h], [cx - w * .3, base - h], [cx - w * .22, base - h * .8], [cx - w * .5, base - h * .5]]
        r.poly(pts, "$blue")
    else:
        r.path(f"M {cx - w * .3} {base} L {cx + w * .3} {base} C {cx + w * .75} {base - h * .5} {cx + w * .2} "
               f"{base - h * .65} {cx + w * .3} {base - h} L {cx - w * .3} {base - h} C {cx - w * .2} {base - h * .65} "
               f"{cx - w * .75} {base - h * .5} {cx - w * .3} {base} Z", "$blue")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, T, B, n = P["W"], P["H"], P["T"], P["B"], P["n"]
    r = Rig("Bookshelf", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    plinth(r, style, x0, W, B + 2, fill="$back")
    slab(r, style, x0, -H, W, H - B, "$wood", shade=False)
    ix, iw = x0 + T, W - 2 * T
    cell = (H - B - 5 * T) / 4
    for i, row in enumerate(ROWS):
        top = -H + T + i * (cell + T)
        base = top + cell
        r.rect(ix, top, iw, cell, "$back", r=4 if style == "rounded" else 0)
        room = cell - 3
        if i == 1:      # half a row of books, a vase beside them
            _books(r, style, ix + 3, base, iw * 0.6, room, row, max(3, round(n * 0.6)))
            _vase(r, style, ix + iw * 0.81, base, room * 0.72)
        elif i == 3:    # a storage box, then books
            bw = iw * 0.44
            slab(r, style, ix + 3, base - room * 0.66, bw, room * 0.66, "$cream", shade=style == "simple")
            slab(r, style, ix + 3 + bw * 0.3, base - room * 0.42, bw * 0.4, 6, "$back", shade=False)
            _books(r, style, ix + iw * 0.5, base, iw * 0.47, room, row, max(3, round(n * 0.5)))
        else:
            _books(r, style, ix + 3, base, iw - 6, room, row, n)
    if style == "professional":
        e = 3.0
        r.rect(x0 + 1, -H + 1, W - 2, e, "$wood.light", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} tall wooden bookshelf seen front-on: four shelves of upright red, "
                             "blue, green, yellow and cream books, a blue vase, a cream storage box. Room furniture: "
                             "a floor_back_* slot against the back wall.")
    return r


if __name__ == "__main__":
    sys.exit(run("bookshelf", build))
