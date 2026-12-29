#!/usr/bin/env python3
"""Hotel luggage trolley in every style: a hotel lobby fixture for room sets (Manual/Agent/Guides/Making interiors; the kit:
scripts/dev/assets/items/_fixture.py). Real size 115 x 180 x 60 cm; a floor slot.

    python scripts/dev/assets/items/luggage_trolley.py [--save]
"""
from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="luggage_trolley", name="luggage trolley", group="objects", subgroup="household",
            tags=["luggage trolley", "luggage cart", "bellhop cart", "suitcases", "bags", "hotel", "lobby", "porter",
                  "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 180, "w": 115, "d": 60}, drawn="front", main="brass",
            tier=2, aliases=["luggage cart", "bellhop cart", "birdcage trolley"])
PROPS = {"rounded": {"W": 150, "H": 236, "b": 9}, "simple": {"W": 150, "H": 236, "b": 8},
         "professional": {"W": 150, "H": 236, "b": 6}}
COLOURS = {
    "rounded": {"brass": "#ffd23f", "carpet": "#e8443a", "tyre": "#5a606b", "brown": "#c07a45", "blue": "#3d8bff",
                "green": "#5cc46a", "cream": "#fff3dc", "line": "#3f2c13"},
    "simple": {"brass": "#f5c93a", "carpet": "#d9483b", "tyre": "#5a606b", "brown": "#b9763f", "blue": "#3f86e0",
               "green": "#5aa356", "cream": "#f6efdf", "line": "#54401f"},
    "professional": {"brass": "#d0a645", "carpet": "#a8453c", "tyre": "#565b64", "brown": "#8f5f3c", "blue": "#3a6fb0",
                     "green": "#4e8a58", "cream": "#efe8d8", "line": "#3a2e1c"},
}


def _case(r, style, x, y, w, h, fill, straps):
    """A suitcase standing on y (left edge x): handle, shell, two straps or a centre seam."""
    cx = x + w / 2
    r.rect(cx - 13, y - h - 7, 26, 11, "$tyre", holes=[[[cx - 8, y - h - 3], [cx + 8, y - h - 3], [cx + 8, y - h + 3],
                                                       [cx - 8, y - h + 3]]], stroke="none")
    slab(r, style, x, y - h, w, h, fill, shade=style != "rounded", gloss=style == "professional")
    if straps:
        for k in (0.2, 0.74):
            r.rect(x + w * k, y - h + 1.5, w * 0.12, h - 3, "$cream", stroke="none")
    else:
        r.rect(x + 2, y - h * 0.56, w - 4, 6, f"{fill}.shade", stroke="none")
        r.rect(cx - 5, y - h * 0.56 - 3, 10, 9, "$cream", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, b = P["W"], P["H"], P["b"]
    r = Rig("Luggage trolley", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    px, deck, bend = W / 2 - 12, -26.0, 46.0
    r.part("body", [0.0, 0.0], std="body", z=0)
    for sx in (-1, 1):
        r.circle(sx * (px - 6), -9.5, 9.5, "$tyre")
        r.circle(sx * (px - 6), -9.5, 3.5, "$brass", stroke="none")
    out, inn = px + b / 2, px - b / 2
    n = 12 if style == "rounded" else 8

    def arch(half, top, rise):
        return [[half * math.cos(math.pi * i / n), top + rise - rise * math.sin(math.pi * i / n)] for i in range(n + 1)]

    low = (deck, -60.0, -120.0, -170.0)  # points down each post keep a smooth outline straight
    bar = [*([out, y] for y in low), *arch(out, -H, bend), *([-out, y] for y in low[::-1]), *([-inn, y] for y in low),
           *arch(inn, -H + b, bend - b)[::-1], *([inn, y] for y in low[::-1])]
    poly(r, style, bar, "$brass", rad=2.0)
    slab(r, style, -inn, -H + bend, 2 * inn, b * 0.9, "$brass", shade=False)
    r.part("bags", [0.0, deck], parent="body", z=1)
    _case(r, style, -60, deck - 8, 66, 74, "$blue", False)
    _case(r, style, 7, deck - 8, 53, 58, "$green", False)
    _case(r, style, -60, deck - 82 - 7, 62, 34, "$brown", True)
    r.part("deck", [0.0, deck], parent="body", z=2)
    slab(r, style, -W / 2, deck - 10, W, 9, "$carpet", shade=False)
    slab(r, style, -W / 2, deck - 2, W, 10, "$brass", shade=False)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} hotel luggage trolley seen front-on: a brass birdcage frame with a "
                             "hanging rail on a red carpeted deck and rubber wheels, loaded with a blue and a green "
                             "suitcase and a brown strapped case on top. Room fixture: a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("luggage_trolley", build))
