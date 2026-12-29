#!/usr/bin/env python3
"""Menu board in every style (room-set fixture, kit: _fixture.py): a framed chalkboard with a steaming cup drawn on
it and two columns of chalk lines with prices (no real text). Front view, 150 x 80 x 4 cm, wall item.

    python scripts/dev/assets/items/menu_board.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="menu_board", name="menu board", group="objects", subgroup="household",
            tags=["menu board", "menu", "chalkboard", "price list", "cafe", "restaurant", "coffee shop", "sign",
                  "fixture"], kind="object", template="object_rigid", size_cm={"h": 80, "w": 150, "d": 4},
            drawn="front", main="board", tier=2, aliases=["cafe menu", "chalkboard menu", "price board"])
PROPS = {"rounded": {"W": 210, "H": 112, "f": 10, "c": 4.6}, "simple": {"W": 210, "H": 112, "f": 9, "c": 4.2},
         "professional": {"W": 210, "H": 112, "f": 7, "c": 3.4}}
COLOURS = {
    "rounded": {"board": "#3b4a4a", "wood": "#c98a4b", "chalk": "#fff8ea", "pink": "#ffb0bd", "gold": "#ffd36b",
                "line": "#3a2c22"},
    "simple": {"board": "#36444a", "wood": "#b97a40", "chalk": "#fbf6ec", "pink": "#f5a0b0", "gold": "#f2c65a",
               "line": "#2f2a26"},
    "professional": {"board": "#2e3436", "wood": "#8f5f3b", "chalk": "#eeebe3", "pink": "#dba0a8", "gold": "#d8b765",
                     "line": "#26221f"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, f, c = P["W"], P["H"], P["f"], P["c"]
    r = Rig("Menu board", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    slab(r, style, x0, -H, W, H, "$wood", shade=False)
    slab(r, style, x0 + f, -H + f, W - 2 * f, H - 2 * f, "$board", shade=False)

    def chalk(x, y, w, col="$chalk"):
        r.line([[x, y], [x + w, y]], col, c, smooth=False)

    cx, cy = x0 + W * 0.2, -H * 0.3
    r.ring(cx + 19, cy - 11, 9.5, 5.0, "$chalk", stroke="none")
    poly(r, style, [[cx - 20, cy - 24], [cx + 20, cy - 24], [cx + 12, cy + 3], [cx - 12, cy + 3]], "$chalk", rad=4.0,
         stroke="none")
    chalk(cx - 24, cy + 10, 48)
    for dx in (-9, 4):
        r.line([[cx + dx, cy - 32], [cx + dx + 5, cy - 39], [cx + dx, cy - 46], [cx + dx + 5, cy - 53]], "$chalk", c)
    for col, (tone, widths) in enumerate((("$pink", (30, 24, 28)), ("$gold", (26, 31, 22)))):
        lx = x0 + W * (0.38 + 0.29 * col)
        chalk(lx, -H + f + 17, 38, tone)
        for i, w in enumerate(widths):
            y = -H + f + 36 + i * 18
            chalk(lx, y, w)
            chalk(lx + 42, y, 8, tone)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} cafe menu board seen front-on: a dark chalkboard in a wooden frame, "
                             "a steaming cup in chalk on the left, two lists of chalk lines with prices under a pink "
                             "and a yellow heading. Room fixture: wall_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("menu_board", build))
