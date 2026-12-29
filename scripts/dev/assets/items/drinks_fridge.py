#!/usr/bin/env python3
"""Drinks fridge (a shop's upright cooler: two glass doors, shelves of bottles and cans, a lit header) in every
style, from the room fixture kit (_fixture.py). Drawn front-on. Real size 130 x 200 x 70 cm; floor item, against a
wall.

    python scripts/dev/assets/items/drinks_fridge.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, poly, run, slab  # noqa: E402
from shop_shelves import goods, row  # noqa: E402

META = dict(id="drinks_fridge", name="drinks fridge", group="objects", subgroup="household",
            tags=["drinks fridge", "cooler", "display fridge", "glass door", "bottles", "shop", "store", "cafe",
                  "refrigerator", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 200, "w": 130, "d": 70}, drawn="front", main="case",
            tier=2, aliases=["drinks cooler", "display fridge", "beverage cooler"])
PROPS = {"rounded": {"W": 160, "H": 246, "t": 9, "B": 24, "head": 34, "s": 7},
         "simple": {"W": 160, "H": 246, "t": 8, "B": 24, "head": 34, "s": 7},
         "professional": {"W": 160, "H": 246, "t": 7, "B": 22, "head": 32, "s": 6}}
CASE = {"rounded": {"case": "#3d6fd6", "inside": "#dff1fb", "metal": "#b8c2cc", "plinth": "#5a4636"},
        "simple": {"case": "#3a6cc4", "inside": "#dcedf6", "metal": "#b8c0c8", "plinth": "#626772"},
        "professional": {"case": "#34609f", "inside": "#d8e7ef", "metal": "#c9d0d7", "plinth": "#62666d"}}
STOCK = [("bottle", "$orange", "$green"), ("tin", "$red", "$yellow"), ("bottle", "$yellow", "$orange")]


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, t, B, head, s = (P[k] for k in ("W", "H", "t", "B", "head", "s"))
    r = Rig("Drinks fridge", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours={**CASE[style], **goods(style, "blue")})
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    plinth(r, style, x0, W, 8)
    slab(r, style, x0, -H, W, H - 6, "$case", shade=False, gloss=False)
    r.rect(x0 + 18, -B + 3, W - 36, 7, "$case.shade", stroke="none")  # the air grille under the doors
    # the lit header: a bottle and two bubbles
    r.rrect(x0 + 10, -H + 7, W - 20, head - 13, {"rounded": 8, "simple": 2, "professional": 2}[style], "$label")
    for k, fill in enumerate(("$orange", "$red", "$green")):
        cx, cy = -30 + 30 * k, -H + head / 2 + 0.5
        if style == "simple":
            r.poly([[cx, cy - 7], [cx + 7, cy], [cx, cy + 7], [cx - 7, cy]], fill, stroke="none")
        else:
            r.circle(cx, cy, 6.5, fill, stroke="none")
    dw, top, dh = (W - 2 * t - 4) / 2, -H + head, H - head - B - 4
    ih = dh / len(STOCK)
    for i in range(2):
        x = x0 + t + i * (dw + 4)
        r.rrect(x, top, dw, dh, {"rounded": 6, "simple": 1, "professional": 1}[style], "$inside")
        for j, stock in enumerate(STOCK):
            y = top + (j + 1) * ih - s
            kind, fill = stock[0], stock[1 + i]
            w, share = (18, 0.86) if kind == "bottle" else (19, 0.6)
            row(r, style, x + 3, x + dw - 3, y, ih - s, [(kind, 3, w, share, fill)])
            r.rect(x + 1, y, dw - 2, s, "$metal", stroke="none")
        # the pane's glare, then the door frame over the goods
        g = [[x + dw * 0.1, top + dh * 0.34], [x + dw * 0.52, top + 4], [x + dw * 0.74, top + 4],
             [x + dw * 0.1, top + dh * 0.5]]
        poly(r, style, g, "$label", rad=4.0, stroke="none", opacity=0.35)
        r.rrect(x, top, dw, dh, {"rounded": 6, "simple": 1, "professional": 1}[style], "none",
                stroke="$metal", stroke_width={"rounded": 5, "simple": 4, "professional": 3}[style])
        slab(r, style, x + dw - 11 if i == 0 else x + 3, top + dh * 0.4, 8, 46, "$metal", shade=False)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} shop drinks fridge seen front-on: a tall blue cooler with a white "
                             "header, two glass doors with steel handles and three shelves of bottles and cans. Room "
                             "fixture: stands in a floor_back_* slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("drinks_fridge", build))
