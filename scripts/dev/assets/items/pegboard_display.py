#!/usr/bin/env python3
"""Pegboard display (a wall panel with hooks of hanging bags and a shelf of jars) in every style, from the room fixture
kit (_fixture.py). Drawn front-on. Real size 180 x 130 x 20 cm; wall item, its bottom 65 cm above the floor.

    python scripts/dev/assets/items/pegboard_display.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402
from shop_shelves import good, goods, row  # noqa: E402

META = dict(id="pegboard_display", name="pegboard display", group="objects", subgroup="household",
            tags=["pegboard display", "pegboard", "wall display", "hanging goods", "shop", "store", "hooks", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 130, "w": 180, "d": 20}, drawn="front", main="board",
            tier=2, aliases=["peg board", "wall rack", "shop wall display"])
PROPS = {"rounded": {"W": 220, "H": 160, "t": 8}, "simple": {"W": 220, "H": 160, "t": 7},
         "professional": {"W": 220, "H": 160, "t": 5}}
CASE = {"rounded": {"board": "#e9c48f", "wood": "#b87a3c", "metal": "#b8c2cc"},
        "simple": {"board": "#dfb77f", "wood": "#a86c36", "metal": "#b8c0c8"},
        "professional": {"board": "#cfab7d", "wood": "#8a6040", "metal": "#c9d0d7"}}
HANG = [["$red", "$blue", "$yellow", "$green"], ["$orange", "$green", "$red", "$blue"]]


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, t = P["W"], P["H"], P["t"]
    r = Rig("Pegboard display", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours={**CASE[style], **goods(style)})
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    slab(r, style, x0, -H, W, H, "$wood", shade=False)
    r.rrect(x0 + t, -H + t, W - 2 * t, H - 2 * t, {"rounded": 6, "simple": 1, "professional": 1}[style], "$board")
    col = (W - 2 * t) / 4
    for j, packs in enumerate(HANG):
        y = -H + t + 7 + j * 50
        for i, fill in enumerate(packs):
            cx = x0 + t + col * (i + 0.5)
            good(r, style, "bag", cx - 18, y + 48, 36, 42, fill)
            slab(r, style, cx - 4, y, 8, 11, "$metal", shade=False)
    y = -t - 4
    row(r, style, x0 + t + 2, -x0 - t - 2, y, 38, [("tin", 3, 28, 0.76, "$red"), ("tin", 3, 28, 0.76, "$green")])
    slab(r, style, x0 - 2, y, W + 4, 12, "$wood", shade=False)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} pegboard display seen front-on: a tan pegboard in a wooden frame with "
                             "two rows of bags hanging on steel hooks and a shelf of tins along its bottom. Room "
                             "fixture: hangs on a wall or a side wall.")
    return r


if __name__ == "__main__":
    sys.exit(run("pegboard_display", build))
