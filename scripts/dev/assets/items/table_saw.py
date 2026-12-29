#!/usr/bin/env python3
"""Table saw (a cabinet saw with its blade, fence and hand wheel) in every style, from the room fixture kit (_fixture.py).
Drawn front-on. Real size 100 x 102 x 80 cm (the table at 86 cm); floor item, people work at its front.

    python scripts/dev/assets/items/table_saw.py [--save]
"""
from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, fillet  # noqa: E402
from _fixture import LINE_W, poly, run, slab, top_band  # noqa: E402

META = dict(id="table_saw", name="table saw", group="objects", subgroup="tool",
            tags=["table saw", "circular saw", "saw bench", "machine", "workshop", "woodwork", "carpentry", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 102, "w": 100, "d": 80}, drawn="front", main="machine", tier=2,
            aliases=["saw bench", "cabinet saw", "bench saw"])
PROPS = {"rounded": {"W": 126, "H": 107, "cab": 84, "T": 10}, "simple": {"W": 126, "H": 107, "cab": 82, "T": 9},
         "professional": {"W": 126, "H": 107, "cab": 80, "T": 7}}
COLOURS = {
    "rounded": {"machine": "#f0a94a", "metal": "#ccd5dc", "steel": "#98a3ad", "dark": "#5a626c", "red": "#e8694f",
                "green": "#8fd06c", "wood": "#e2b071", "line": "#3a2c22"},
    "simple": {"machine": "#e69a33", "metal": "#cbd3da", "steel": "#8f9aa4", "dark": "#555d67", "red": "#d95a43",
               "green": "#7cc557", "wood": "#d6a05e", "line": "#3f3428"},
    "professional": {"machine": "#cf8a3c", "metal": "#c6cdd3", "steel": "#868f98", "dark": "#555b63", "red": "#a9483a",
                     "green": "#7ba05c", "wood": "#b98d5e", "line": "#33302d"},
}


def _blade(r, style, cx, y, rad):
    """The half of the toothed blade standing over the table, seen three-quarter on so it reads."""
    pts, n = [], 7 if style == "rounded" else 11
    for i in range(n):
        for k, q in ((0.0, rad * (0.78 if style == "rounded" else 0.86)), (0.5, rad)):
            a = math.pi * (1 - (i + k) / n)
            pts.append([cx + q * math.cos(a), y - q * math.sin(a)])
    pts.append([cx + rad * 0.86, y])
    if style == "rounded":
        pts = fillet(pts, 1.6, 6)
    r.poly(pts, "$metal")
    r.poly([[cx - rad * 0.3, y]] + [[cx + rad * 0.3 * math.cos(math.pi * (1 - i / 8)), y - rad * 0.3 * math.sin(math.pi * i / 8)]
                                    for i in range(1, 9)], "$steel", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Table saw", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    W, H, cab, T = P["W"], P["H"], P["cab"], P["T"]
    slab(r, style, -cab / 2 - 4, -9, cab + 8, 9, "$dark", shade=False)
    slab(r, style, -cab / 2, -H + T, cab, H - T - 8, "$machine", shade=style != "rounded", gloss=style == "professional")
    for i in range(3):
        r.rrect(-cab / 2 + 9, -22 - i * 8, 26, 4, 0.6, "$machine.shade", stroke="none")
    slab(r, style, -cab / 2 + 9, -H + T + 9, 15, 24, "$dark", shade=False)
    r.circle(-cab / 2 + 16.5, -H + T + 15.5, 3.8, "$green", stroke="none")
    r.circle(-cab / 2 + 16.5, -H + T + 26.5, 3.8, "$red", stroke="none")
    # the hand wheel that sets the blade's height
    cx, cy = cab * 0.18, -H * 0.5
    r.ring(cx, cy, 16, 11.5, "$metal")
    for a in (30, 150, 270):
        q = math.radians(a)
        r.capsule([cx, cy], [cx + 12 * math.cos(q), cy + 12 * math.sin(q)], 2.2, fill="$metal")
    r.circle(cx, cy, 4, "$dark")
    r.circle(cx + 10, cy - 10, 4, "$red")
    if style == "rounded":
        slab(r, style, -W / 2 + 7, -H - 14, W - 14, 22, "$metal", shade=False)
    else:
        top_band(r, style, -W / 2, -H, W, 14, "$metal")
    _blade(r, style, -10, -H - 5, 21)
    slab(r, style, -36, -H - 7, 52, 4.5, "$dark", shade=False)
    poly(r, style, [[26, -H - 1], [36, -H - 1], [32, -H - 19], [25, -H - 19]], "$red", rad=2.0)
    slab(r, style, -W / 2, -H, W, T, "$steel", shade=False)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} table saw seen front-on: an orange machine cabinet with buttons, vents and "
                             "a hand wheel, a steel table with a toothed round blade standing through it and a red fence. Room "
                             "fixture: stands in a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("table_saw", build))
