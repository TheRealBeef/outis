#!/usr/bin/env python3
"""Pillar drill (a floor-standing drill press) in every style, from the room fixture kit (_fixture.py). Drawn front-on.
Real size 55 x 165 x 65 cm; floor item, people work at its front.

    python scripts/dev/assets/items/pillar_drill.py [--save]
"""
from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab, top_band  # noqa: E402

META = dict(id="pillar_drill", name="pillar drill", group="objects", subgroup="tool",
            tags=["pillar drill", "drill press", "drill", "machine", "workshop", "garage", "metalwork", "woodwork", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 165, "w": 55, "d": 65}, drawn="front", main="machine", tier=2,
            aliases=["drill press", "bench drill", "column drill"])
PROPS = {"rounded": {"H": 206, "col": 15, "head": 58}, "simple": {"H": 206, "col": 15, "head": 56},
         "professional": {"H": 206, "col": 11, "head": 52}}
COLOURS = {
    "rounded": {"machine": "#5cc487", "metal": "#ccd5dc", "steel": "#8f9aa5", "dark": "#5a626c", "red": "#e8694f",
                "green": "#8fd06c", "line": "#2f2c2a"},
    "simple": {"machine": "#3fae74", "metal": "#cbd3da", "steel": "#87929d", "dark": "#555d67", "red": "#d95a43",
               "green": "#7cc557", "line": "#2f3230"},
    "professional": {"machine": "#4a8a6a", "metal": "#c6cdd3", "steel": "#7e8891", "dark": "#555b63", "red": "#a9483a",
                     "green": "#7ba05c", "line": "#2b2b2a"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Pillar drill", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    H, col, hw = P["H"], P["col"], P["head"]
    if style == "rounded":
        slab(r, style, -30, -20, 60, 16, "$machine", shade=False)
    else:
        top_band(r, style, -34, -11, 68, 9, "$machine" if style == "professional" else "$machine.light")
    slab(r, style, -34, -11, 68, 11, "$machine" if style == "professional" else "$machine.shade", shade=False)
    slab(r, style, -col / 2, -H + 40, col, H - 56, "$metal", shade=style != "rounded")
    slab(r, style, -col / 2 - 5, -25, col + 10, 11, "$machine", shade=False)
    # the work table on its collar, a wood block on it
    slab(r, style, -col / 2 - 5, -91, col + 10, 20, "$machine", shade=False)
    top_band(r, style, -31, -92, 62, 8, "$metal")
    slab(r, style, -31, -92, 62, 8, "$steel", shade=False)
    # chuck and bit
    poly(r, style, [[-3, -122], [3, -122], [3, -102], [0, -98], [-3, -102]], "$steel", rad=1.0)
    slab(r, style, -5, -148, 10, 12, "$metal", shade=False)
    poly(r, style, [[-9, -139], [9, -139], [9, -129], [4.5, -120], [-4.5, -120], [-9, -129]], "$dark", rad=2.0)
    # head, belt cover, switches
    slab(r, style, -hw / 2, -H + 24, hw, 40, "$machine", shade=True, gloss=style == "professional")
    poly(r, style, [[-hw / 2 - 5, -H + 26], [hw / 2 + 5, -H + 26], [hw / 2 + 1, -H], [-hw / 2 - 1, -H]], "$machine" if style == "professional" else "$machine.light", rad=7.0)
    r.rrect(-hw / 2 + 5, -H + 14, hw - 10, 5.4, 0.8, "$machine.shade", stroke="none")
    slab(r, style, -hw / 2 + 7, -H + 31, 17, 24, "$dark", shade=False)
    r.circle(-hw / 2 + 15.5, -H + 37.5, 4, "$green", stroke="none")
    r.circle(-hw / 2 + 15.5, -H + 48.5, 4, "$red", stroke="none")
    # the three-spoke feed handle
    cx, cy = hw / 2 - 11, -H + 46
    for a in (100, 220, 340):
        q = math.radians(a)
        ex, ey = cx + 23 * math.cos(q), cy + 23 * math.sin(q)
        r.capsule([cx, cy], [ex, ey], 2.7, fill="$metal")
        r.circle(ex, ey, 4.6, "$red")
    r.circle(cx, cy, 6.5, "$metal")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} pillar drill seen front-on: a green drill head with a belt cover, green and "
                             "red buttons and a three-spoke feed handle on a steel column, the chuck and bit over a round-edged "
                             "work table, a heavy base. Room fixture: stands in a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("pillar_drill", build))
