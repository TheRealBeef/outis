#!/usr/bin/env python3
"""Wine rack in every style: standing bottles on two shelves over a grid of lying bottles.
Room fixture for interior sets (Manual/Agent/Guides/Making interiors; the kit: _fixture.py).

    python scripts/dev/assets/items/wine_rack.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, poly, run, slab  # noqa: E402

META = dict(id="wine_rack", name="wine rack", group="objects", subgroup="household",
            tags=["wine rack", "wine shelf", "wine cabinet", "bottles", "wine", "restaurant", "bar", "cellar",
                  "furniture"],
            kind="object", template="object_rigid", size_cm={"h": 195, "w": 128, "d": 40}, drawn="front",
            main="wood", tier=2, aliases=["wine cabinet", "wine shelf", "bottle rack"])
PROPS = {"rounded": {"W": 144, "H": 220, "F": 9, "B": 10, "s": 8, "R": 10.5},
         "simple": {"W": 144, "H": 220, "F": 8, "B": 9, "s": 6, "R": 10.5},
         "professional": {"W": 144, "H": 219, "F": 6, "B": 8, "s": 5, "R": 10.5}}
COLOURS = {
    "rounded": {"wood": "#c98a4b", "back": "#6b4630", "red": "#a82a48", "green": "#3f9a58", "gold": "#f0b040",
                "label": "#fff3dc", "plinth": "#5a3a26", "line": "#3a2418"},
    "simple": {"wood": "#bd8248", "back": "#674733", "red": "#98304a", "green": "#438c55", "gold": "#e2b04a",
               "label": "#fbf3e2", "plinth": "#5c402c", "line": "#4e3424"},
    "professional": {"wood": "#94643f", "back": "#5f4532", "red": "#74283a", "green": "#3f6b48", "gold": "#c2a05a",
                     "label": "#f0eadb", "plinth": "#5f4532", "line": "#2c1f16"},
}


def _bottle(r, style, x, y, fill, cap):
    """A wine bottle standing at (x, y), 54 high."""
    b, n = 10.0, 3.8
    pts = [[x - n, y - 53], [x + n, y - 53], [x + n, y - 38], [x + b, y - 30], [x + b, y], [x - b, y], [x - b, y - 30],
           [x - n, y - 38]]
    poly(r, style, pts, fill, rad=2.4)
    r.rect(x - n, y - 54, 2 * n, 11, cap, stroke="none")
    r.rect(x - b + 1.6, y - 24, 2 * b - 3.2, 13, "$label", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, F, B, s, R = (P[k] for k in ("W", "H", "F", "B", "s", "R"))
    r = Rig("Wine rack", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2 + 4
    w = W - 8
    plinth(r, style, x0, w, B, fill="$plinth")
    slab(r, style, x0, -H + 6, w, H - 6 - B, "$wood", shade=False)
    ix, iw = x0 + F, w - 2 * F
    top, bottom = -H + 6 + F + 4, -B - F
    r.rect(ix, top, iw, bottom - top, "$back", stroke="none")
    # two shelves of standing bottles
    fills = (("$red", "$gold"), ("$green", "$red"), ("$red", "$gold"), ("$green", "$gold"), ("$red", "$gold"))
    step = iw / 4
    shelf = top
    for row in range(2):
        shelf += 61
        for i in range(4):
            f, c = fills[(i + row * 3) % 5]
            _bottle(r, style, ix + step * (i + 0.5), shelf, f, c)
        slab(r, style, ix, shelf, iw, s, "$wood", shade=False)
        shelf += s
    # a grid of lying bottles, bases to the room
    cols, rows = 4, 2
    ch, cw = (bottom - shelf) / rows, iw / cols
    for j in range(rows):
        for i in range(cols):
            if (i, j) in ((2, 0),):  # taken
                continue
            f = "$green" if (i + 2 * j) % 3 == 1 else "$red"
            cx, cy = ix + cw * (i + 0.5), shelf + ch * (j + 1) - s / 2 - R + (0 if j < rows - 1 else s / 2)
            r.ring(cx, cy, R, R * 0.38, f, stroke="none")
    for i in range(1, cols):
        r.rect(ix + cw * i - s / 2, shelf, s, bottom - shelf, "$wood", stroke="none")
    for j in range(1, rows):
        r.rect(ix, shelf + ch * j - s / 2, iw, s, "$wood", stroke="none")
    slab(r, style, -W / 2, -H, W, 11 if style != "professional" else 8, "$wood", shade=False)
    if style == "simple":
        r.rect(x0 + w - F + 1, -H + 13, F - 2, H - B - 15, "$wood.shade", stroke="none")
    if style == "professional":
        r.rect(x0 + w - 3.4, -H + 9, 3.0, H - B - 10, "$wood.shade", stroke="none")
        r.rect(-W / 2 + 4, -H + 2, W * 0.5, 3.0, "$wood.light", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} wine rack seen front-on: a tall open wooden case with two shelves "
                             "of standing red and green wine bottles over a grid of lying bottles. Room fixture: "
                             "floor_back_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("wine_rack", build))
