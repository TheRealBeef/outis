#!/usr/bin/env python3
"""Cup shelf in every style (room-set fixture, kit: _fixture.py): a backed shelf of two planks with cups, bags of coffee beans and
a tin, cups hanging under the lower plank. Front view, 100 x 80 x 25 cm, wall item.

    python scripts/dev/assets/items/cup_shelf.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="cup_shelf", name="cup shelf", group="objects", subgroup="household",
            tags=["cup shelf", "mug shelf", "shelf", "cups", "mugs", "coffee beans", "cafe", "kitchen", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 80, "w": 100, "d": 25}, drawn="front", main="wood",
            tier=2, aliases=["mug shelf", "cafe shelf", "coffee shelf"])
PROPS = {"rounded": {"W": 152, "T": 9}, "simple": {"W": 152, "T": 7}, "professional": {"W": 152, "T": 5}}
COLOURS = {
    "rounded": {"wood": "#b8743c", "metal": "#626a74", "cup": "#fffaf0", "teal": "#2fa39a", "red": "#e2453a",
                "bag": "#d9b27c", "gold": "#ffc94d", "line": "#3a2c22"},
    "simple": {"wood": "#b06f3a", "metal": "#606872", "cup": "#fbf6ec", "teal": "#2b948c", "red": "#d43f34",
               "bag": "#cfa56c", "gold": "#f0bd45", "line": "#4a3526"},
    "professional": {"wood": "#8f5f3b", "metal": "#59616a", "cup": "#f7f4ee", "teal": "#2f7772", "red": "#a83a32",
                     "bag": "#b8966a", "gold": "#d0a24a", "line": "#35302b"},
}


def _mug(r, style, cx, y, fill, hang=False):
    r.ring(cx + 11, y - 10, 6.4, 3.0, fill)
    w, h = 20.0, 20.0
    if hang:
        r.line([[cx, y - h - 7], [cx, y - h + 1]], "$metal", 3.0, smooth=False)
    poly(r, style, [[cx - w / 2, y - h], [cx + w / 2, y - h], [cx + w * 0.42, y], [cx - w * 0.42, y]], fill, rad=3.0)


def _bag(r, style, cx, y, label):
    poly(r, style, [[cx - 12, y - 31], [cx + 12, y - 31], [cx + 14, y], [cx - 14, y]], "$bag", rad=2.5)
    slab(r, style, cx - 12, y - 37, 24, 7, "$bag.shade", shade=False)
    r.ellipse(cx, y - 14, 6.5, 8, label, stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, T = P["W"], P["T"]
    r = Rig("Cup shelf", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0, low, high = -W / 2, -28.0 - T, -84.0
    slab(r, style, x0 + 7, high + 1, W - 14, low - high + T - 2, "$wood.shade", shade=False)
    for cx, fill in ((-42, "$red"), (0, "$cup"), (42, "$teal")):
        _mug(r, style, cx, 0, fill, hang=True)
    for y in (low, high):
        slab(r, style, x0, y, W, T, "$wood", shade=False)
    for cx, fill in ((-48, "$cup"), (-10, "$teal")):
        _mug(r, style, cx, low, fill)
    _mug(r, style, 28, low, "$red")
    slab(r, style, 48, low - 26, 18, 26, "$gold", shade=False)
    _bag(r, style, -50, high, "$teal")
    _bag(r, style, 0, high, "$red")
    slab(r, style, 38, high - 26, 24, 26, "$gold", shade=False)
    slab(r, style, 36, high - 32, 28, 7, "$metal", shade=False)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} cup shelf seen front-on: a backed wooden shelf of two planks with "
                             "mugs, paper bags of coffee beans and a yellow tin, three mugs hanging below. Room "
                             "fixture: wall_* slots and side walls.")
    return r


if __name__ == "__main__":
    sys.exit(run("cup_shelf", build))
