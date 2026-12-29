#!/usr/bin/env python3
"""Shop sign (a long hanging board with a loaf, an apple and a bottle: what the shelves hold, no words) in every style,
from the room fixture kit (_fixture.py). Drawn front-on. Real size 170 x 50 x 4 cm; wall item, its bottom 215 cm up.

    python scripts/dev/assets/items/shop_sign.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402
from shop_shelves import goods, good  # noqa: E402

META = dict(id="shop_sign", name="shop sign", group="objects", subgroup="household",
            tags=["shop sign", "store sign", "groceries", "sign board", "bread", "apple", "bottle", "shop", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 50, "w": 170, "d": 4}, drawn="front", main="sign",
            tier=2, aliases=["grocery sign", "store sign", "aisle sign"])
PROPS = {"rounded": {"W": 210, "H": 62}, "simple": {"W": 210, "H": 62}, "professional": {"W": 210, "H": 62}}
CASE = {"rounded": {"sign": "#3fae62", "loaf": "#e0a04f", "stalk": "#6b4426"},
        "simple": {"sign": "#35a052", "loaf": "#d5954a", "stalk": "#6b4426"},
        "professional": {"sign": "#3c8a50", "loaf": "#c08a4f", "stalk": "#5d4030"}}


def build(style: str) -> Rig:
    W, H = PROPS[style]["W"], PROPS[style]["H"]
    r = Rig("Shop sign", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours={**CASE[style], **goods(style, "yellow")})
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W / 2, -H, W, H, "$sign", shade=False)
    e = 6.0
    r.rrect(-W / 2 + e, -H + e, W - 2 * e, H - 2 * e, {"rounded": 7, "simple": 1, "professional": 2}[style], "$label")
    y = -13.0
    # loaf
    cx = -62.0
    poly(r, style, [[cx - 27, y], [cx - 30, y - 16], [cx - 20, y - 29], [cx + 20, y - 29], [cx + 30, y - 16], [cx + 27, y]],
         "$loaf", rad=8.0)
    for k in (-13, 0, 13):
        r.line([[cx + k - 3, y - 11], [cx + k + 3, y - 23]], "$loaf.shade", 5)
    # apple
    r.line([[0, y - 28], [3, y - 38]], "$stalk", 3)
    if style == "simple":
        r.poly([[0, y - 28], [9, y - 31], [17, y - 24], [17, y - 11], [8, y], [-8, y], [-17, y - 11], [-17, y - 24],
                [-9, y - 31]], "$red")
    else:
        r.poly([[0, y - 27], [9, y - 31], [17, y - 23], [15, y - 9], [7, y], [0, y - 2], [-7, y], [-15, y - 9],
                [-17, y - 23], [-9, y - 31]], "$red", smooth=True)
    poly(r, style, [[3, y - 32], [10, y - 38], [18, y - 37], [11, y - 31]], "$green", rad=2.0, stroke_width=1.6)
    for dx, fill in ((46, "$blue"), (66, "$orange")):
        good(r, style, "bottle", dx, y, 15, 37, fill)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} shop sign seen front-on: a long green board with a cream panel showing "
                             "a loaf of bread, a red apple and two bottles, no words. Room fixture: hangs high on the "
                             "back wall.")
    return r


if __name__ == "__main__":
    sys.exit(run("shop_sign", build))
