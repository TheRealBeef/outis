#!/usr/bin/env python3
"""Waiter's station (a restaurant sideboard) in every style: doors and drawers, stacked plates, folded napkins, a water jug.
Room fixture for interior sets (Manual/Agent/Guides/Making interiors; the kit: _fixture.py).

    python scripts/dev/assets/items/waiter_station.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, door, drawer, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="waiter_station", name="waiter's station", group="objects", subgroup="household",
            tags=["waiter's station", "sideboard", "service station", "buffet", "plates", "napkins", "jug",
                  "restaurant", "dining room", "furniture"],
            kind="object", template="object_rigid", size_cm={"h": 104, "w": 140, "d": 50}, drawn="front",
            main="wood", tier=2, aliases=["sideboard", "service station", "buffet cabinet"])
PROPS = {"rounded": {"W": 160, "H": 90, "T": 11, "o": 4, "B": 9, "D": 14, "g": 5, "dr": 21},
         "simple": {"W": 160, "H": 90, "T": 9, "o": 4, "B": 8, "D": 13, "g": 4, "dr": 20},
         "professional": {"W": 160, "H": 91, "T": 6, "o": 3, "B": 7, "D": 12, "g": 3, "dr": 19}}
COLOURS = {
    "rounded": {"wood": "#a8683a", "top": "#d9a05a", "metal": "#f0b040", "plinth": "#5a3a26", "china": "#ffffff",
                "napkin": "#e8443a", "glass": "#bfe3ff", "line": "#3a2418"},
    "simple": {"wood": "#a5693a", "top": "#cf9a5c", "metal": "#e2b04a", "plinth": "#5c402c", "china": "#ffffff",
               "napkin": "#d9483b", "glass": "#bcdcee", "line": "#4e3424"},
    "professional": {"wood": "#7d5236", "top": "#a8784e", "metal": "#c2a05a", "plinth": "#5f4532", "china": "#fbfaf7",
                     "napkin": "#a8352f", "glass": "#c6dbe6", "line": "#33241a"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, T, o, B, D, g, dr = (P[k] for k in ("W", "H", "T", "o", "B", "D", "g", "dr"))
    r = Rig("Waiter's station", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    plinth(r, style, x0, W, B, fill="$plinth")
    slab(r, style, x0, -H + T, W, H - T - B, "$wood.shade", shade=False)
    cw = (W - 4 * g) / 3
    for i, hinge in enumerate(("left", "left", "right")):
        x = x0 + g + i * (cw + g)
        drawer(r, style, x, -H + T + g, cw, dr, "$wood")
        door(r, style, x, -H + T + 2 * g + dr, cw, H - T - B - 3 * g - dr, "$wood", hinge=hinge)
    top_band(r, style, x0 - o, -H, W + 2 * o, D, "$top")
    y = -H - D * 0.35
    # a stack of plates
    px = -W * 0.32
    for k in range(4):
        r.ellipse(px, y - 3 - k * 5.4, 22, 4.4, "$china")
    r.ellipse(px, y - 3 - 3 * 5.4 - 0.6, 13, 2.6, "$china.shade", stroke="none")
    # napkins folded as standing fans
    for nx in (-13, 13):
        fan = [[nx - 11, y], [nx - 12, y - 14], [nx, y - 24], [nx + 12, y - 14], [nx + 11, y]]
        poly(r, style, fan, "$napkin", rad=3.0)
        r.poly([[nx, y - 21], [nx + 9.5, y - 13], [nx + 9, y - 2], [nx, y - 2]], "$napkin.shade", stroke="none")
    # a glass jug of water
    jx = W * 0.32
    r.ring(jx + 14, y - 16, 9, 5.4, "$glass")
    jug = [[jx - 14, y - 31], [jx + 11, y - 31], [jx + 10, y - 22], [jx + 14, y - 8], [jx + 11, y], [jx - 11, y],
           [jx - 14, y - 8], [jx - 10, y - 22]]
    poly(r, style, jug, "$china", rad=4.0)
    r.poly([[jx - 9.6, y - 19], [jx + 9.6, y - 19], [jx + 12, y - 8], [jx + 9.6, y - 2.4], [jx - 9.6, y - 2.4],
            [jx - 12, y - 8]], "$glass", stroke="none")
    slab(r, style, x0 - o, -H, W + 2 * o, T, "$top", shade=style == "simple")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} waiter's station seen front-on: a dark wooden sideboard with three "
                             "drawers over three doors, brass handles, a stack of white plates, two folded red napkins "
                             "and a jug of water on top. Room fixture: floor_back_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("waiter_station", build))
