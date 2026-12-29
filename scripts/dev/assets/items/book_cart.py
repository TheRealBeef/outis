#!/usr/bin/env python3
"""Book cart (a library trolley on castors: two shelves of books between end panels, a push rail) in every style, from
the room fixture kit (_fixture.py). Drawn front-on. Real size 85 x 105 x 45 cm; floor item.

    python scripts/dev/assets/items/book_cart.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402
from library_shelves import books  # noqa: E402

META = dict(id="book_cart", name="book cart", group="objects", subgroup="household",
            tags=["book cart", "book trolley", "library cart", "trolley", "books", "library", "furniture"],
            kind="object", template="object_rigid", size_cm={"h": 105, "w": 85, "d": 45}, drawn="front", main="frame",
            tier=2, aliases=["book trolley", "library trolley"])
PROPS = {"rounded": {"W": 124, "H": 154, "t": 13, "R": 10, "wide": (15, 20)},
         "simple": {"W": 124, "H": 154, "t": 11, "R": 10, "wide": (13, 18)},
         "professional": {"W": 124, "H": 154, "t": 8, "R": 9, "wide": (10, 15)}}
COLOURS = {
    "rounded": {"frame": "#ff9f43", "back": "#8a4f1d", "red": "#e8443a", "blue": "#3d8bff", "green": "#5cc46a",
                "yellow": "#ffd23f", "cream": "#fff3dc", "wheel": "#5a606a", "hub": "#c3cad2", "line": "#3a2c22"},
    "simple": {"frame": "#ee9440", "back": "#84491c", "red": "#d9483b", "blue": "#3f86e0", "green": "#5aa356",
               "yellow": "#f5c93a", "cream": "#f6f1e7", "wheel": "#5a606a", "hub": "#b8c0c8", "line": "#5a3f28"},
    "professional": {"frame": "#c67f3f", "back": "#5e3a1c", "red": "#a8433a", "blue": "#3c6a9e", "green": "#4a8055",
                     "yellow": "#c9a040", "cream": "#e9e2d0", "wheel": "#555b64", "hub": "#a7afb7", "line": "#33251a"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, t, R = (P[k] for k in ("W", "H", "t", "R"))
    r = Rig("Book cart", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0, foot = -W / 2, -2 * R - 3
    for cx in (x0 + R + 3, W / 2 - R - 3):
        slab(r, style, cx - 4, foot - 4, 8, R + 6, "$hub", shade=False)
        r.circle(cx, -R, R, "$wheel")
        r.circle(cx, -R, R * 0.4, "$hub", stroke="none")
    top = -H + 14
    ih = (foot - top - 3 * t) / 2
    slab(r, style, x0 + 3, top + t, W - 6, foot - top - t - 2, "$back", shade=False)
    for i in range(2):
        y = top + t + i * (ih + t) + ih
        books(r, style, x0 + t + 2, y, W - 2 * t - 4, ih - 5, 4 + i * 5, P["wide"])
        slab(r, style, x0 + 3, y, W - 6, t, "$frame", shade=False)
    slab(r, style, x0 + 3, top, W - 6, t, "$frame", shade=False)
    for sx in (x0, W / 2 - t):
        slab(r, style, sx, -H, t, H + foot, "$frame", shade=False)
        if style == "professional":
            r.rect(sx + 2, -H + 6, 2, H * 0.5, "$frame.light", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} library book cart seen front-on: an orange wooden trolley on two "
                             "castors with two shelves of coloured books between its end panels. Room furniture: "
                             "floor_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("book_cart", build))
