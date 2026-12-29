#!/usr/bin/env python3
"""Storage rack (steel uprights, four shelves of boxes, tins and crates) in every style, from the room fixture kit
(_fixture.py). Drawn front-on. Real size 120 x 180 x 45 cm; floor item for the back row.

    python scripts/dev/assets/items/storage_rack.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="storage_rack", name="storage rack", group="objects", subgroup="tool",
            tags=["storage rack", "shelving", "metal shelves", "garage shelves", "workshop", "storeroom", "boxes", "paint tins", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 180, "w": 120, "d": 45}, drawn="front", main="frame", tier=2,
            aliases=["storage shelves", "shelving unit", "utility shelves"])
PROPS = {"rounded": {"W": 150, "H": 226, "u": 9, "t": 9}, "simple": {"W": 150, "H": 226, "u": 8, "t": 8},
         "professional": {"W": 150, "H": 226, "u": 6, "t": 6}}
COLOURS = {
    "rounded": {"frame": "#6f9bd1", "back": "#dfe8ee", "box": "#dba968", "tape": "#f4e3c0", "red": "#e8694f",
                "yellow": "#f4c84a", "green": "#7fbf7a", "metal": "#b8c2cc", "wood": "#b87a3c", "line": "#3a2c22"},
    "simple": {"frame": "#5a89c4", "back": "#d6e0e7", "box": "#cf9a56", "tape": "#f0dcb4", "red": "#d95a43",
               "yellow": "#edbb38", "green": "#6cb067", "metal": "#b8c0c8", "wood": "#a86c36", "line": "#3f3a36"},
    "professional": {"frame": "#3f6fa3", "back": "#c9d0d5", "box": "#b48a5a", "tape": "#dccba6", "red": "#a9483a",
                     "yellow": "#c9a24a", "green": "#6d8f68", "metal": "#c3cad1", "wood": "#80583a", "line": "#33302d"},
}


def _box(r, style, x, y, w, h):
    slab(r, style, x, y - h, w, h, "$box", shade=style != "rounded")
    r.rect(x + w * 0.4, y - h + 1.5, w * 0.2, h * 0.45, "$tape", stroke="none")


def _tin(r, style, x, y, w, h, fill):
    slab(r, style, x, y - h, w, h, "$metal", shade=False)
    r.rect(x + 1, y - h * 0.78, w - 2, h * 0.56, fill, stroke="none")


def _crate(r, style, x, y, w, h):
    """An open slatted wood crate."""
    n = 3
    slab(r, style, x + 2, y - h + 2, w - 4, h - 3, "$wood.shade", shade=False)
    for i in range(n):
        slab(r, style, x, y - h + i * h / n, w, h / n - 2, "$wood", shade=False)


def _case(r, style, x, y, w, h):
    """A red tool case with its handle."""
    poly(r, style, [[x + w * 0.34, y - h + 1], [x + w * 0.34, y - h - 7], [x + w * 0.66, y - h - 7], [x + w * 0.66, y - h + 1],
            [x + w * 0.59, y - h + 1], [x + w * 0.59, y - h - 3], [x + w * 0.41, y - h - 3], [x + w * 0.41, y - h + 1]],
         "$metal", rad=1.5)
    slab(r, style, x, y - h, w, h, "$red", shade=style != "rounded")
    for k in (0.24, 0.68):
        slab(r, style, x + w * k, y - h * 0.72, w * 0.12, h * 0.3, "$metal", shade=False)


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Storage rack", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    W, H, u, t = P["W"], P["H"], P["u"], P["t"]
    x0 = -W / 2
    slab(r, style, x0 + u - 1, -H + 8, W - 2 * u + 2, H - 22, "$back", shade=False)
    gap = (H - 14 - 44 - t) / 3
    ys = [-14 - t - i * gap for i in range(4)]
    a = x0 + u + 3
    _crate(r, style, a, ys[0], 56, 36)
    _case(r, style, a + 63, ys[0], 58, 28)
    _box(r, style, a, ys[1], 44, 38)
    for i, f in enumerate(("$red", "$green", "$yellow")):
        _tin(r, style, a + 50 + i * 25, ys[1], 22, 24, f)
    _tin(r, style, a + 62, ys[1] - 24, 22, 17, "$green")
    for i, f in enumerate(("$yellow", "$green")):
        _tin(r, style, a + i * 25, ys[2], 22, 26, f)
    _box(r, style, a + 54, ys[2], 34, 26)
    _box(r, style, a + 90, ys[2], 34, 38)
    _box(r, style, a, ys[3], 60, 28)
    _crate(r, style, a + 67, ys[3], 56, 25)
    for y in ys:
        slab(r, style, x0 + 2, y, W - 4, t, "$frame", shade=False)
    for x in (x0, -x0 - u):
        slab(r, style, x, -H, u, H, "$frame", shade=style == "professional")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} storage rack seen front-on: blue steel uprights and four shelves holding "
                             "cardboard boxes, paint tins, wooden crates and a red tool case. Room fixture: stands in a "
                             "floor slot against a wall.")
    return r


if __name__ == "__main__":
    sys.exit(run("storage_rack", build))
