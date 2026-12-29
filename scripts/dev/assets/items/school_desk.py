#!/usr/bin/env python3
"""School desk (a pupils' double desk with its two chairs) in every style, from the room fixture kit
(_fixture.py). Drawn as the camera behind the class sees it, the pupils facing the blackboard: the two chair backs in
front, the desk top a band above them with an open book and a pencil pot. Real size 88 x 130 x 85 cm (pot included);
floor item.

    python scripts/dev/assets/items/school_desk.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab, top_band  # noqa: E402

META = dict(id="school_desk", name="school desk", group="objects", subgroup="household",
            tags=["school desk", "pupil desk", "desk", "classroom", "school", "chair", "furniture"], kind="object",
            template="object_rigid", size_cm={"h": 88, "w": 130, "d": 85}, drawn="front", main="wood", tier=2,
            aliases=["pupil's desk", "classroom desk"])
PROPS = {"rounded": {"W": 190, "H": 100, "T": 12, "D": 20, "L": 9, "S": 56, "B": 34, "leg": 8},
         "simple": {"W": 190, "H": 100, "T": 9, "D": 19, "L": 8, "S": 56, "B": 28, "leg": 7},
         "professional": {"W": 190, "H": 101, "T": 7, "D": 18, "L": 6, "S": 54, "B": 28, "leg": 5}}
COLOURS = {
    "rounded": {"wood": "#e0a860", "metal": "#7d8894", "seat": "#3d8bff", "page": "#fff8e8", "pot": "#e8443a",
                "pencil": "#ffd23f", "green": "#5cc46a", "line": "#3a2c22"},
    "simple": {"wood": "#d9a05a", "metal": "#7f8a96", "seat": "#3f86e0", "page": "#fbf6ea", "pot": "#d9483b",
               "pencil": "#f5c93a", "green": "#5aa356", "line": "#5a4028"},
    "professional": {"wood": "#c0935f", "metal": "#8b949d", "seat": "#3a7cc4", "page": "#f4f2ec", "pot": "#b84a40",
                     "pencil": "#e2b843", "green": "#4e9a58", "line": "#3a332c"},
}


def _chair(r, style, P, cx):
    """A chair from behind: legs, the seat's back edge, two posts and the back board."""
    S, B, g = P["S"], P["B"], P["leg"]
    seat, top = -52.0, -92.0
    for sx in (cx - S / 2 + 3, cx + S / 2 - 3 - g):
        slab(r, style, sx, top + B * 0.6, g, -top - B * 0.6, "$metal", shade=False)
    slab(r, style, cx - S / 2, seat, S, 9, "$seat.shade", shade=False)
    if style == "rounded":
        r.rrect(cx - S / 2, top, S, B, 11, "$seat")
    elif style == "simple":
        slab(r, style, cx - S / 2, top, S, B, "$seat")
    else:
        poly(r, style, [[cx - S / 2 + 3, top], [cx + S / 2 - 3, top], [cx + S / 2, top + 4], [cx + S / 2, top + B],
                        [cx - S / 2, top + B], [cx - S / 2, top + 4]], "$seat")
        r.rect(cx - S / 2 + 5, top + 4, S * 0.5, 3, "$seat.light", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, T, D, L = (P[k] for k in ("W", "H", "T", "D", "L"))
    r = Rig("School desk", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0, k = -W / 2, D * 0.6
    for sx in (x0 + k + 8, W / 2 - k - 8 - L):
        slab(r, style, sx, -H + T, L, H - T - D * 0.55, "$metal.shade", shade=False)
    slab(r, style, x0 + 8, -H + T, W - 16, 16, "$wood.shade", shade=False)
    for sx in (x0 + 5, W / 2 - 5 - L):
        slab(r, style, sx, -H + T, L, H - T, "$metal", shade=False)
    top_band(r, style, x0, -H, W, D, "$wood")
    y1, y2 = -H - 3, -H - D + 4
    bx = -W * 0.24
    poly(r, style, [[bx - 29, y1], [bx, y1 - 1], [bx, y2], [bx - 24, y2 + 1]], "$page", rad=2.0)
    poly(r, style, [[bx, y1 - 1], [bx + 29, y1], [bx + 24, y2 + 1], [bx, y2]], "$page.shade", rad=2.0)
    px, py = W * 0.32, -H - D * 0.4
    for dx, fill, up in ((-5, "$pencil", 33), (4, "$green", 29)):
        slab(r, style, px + dx - 3, py - up, 6, up - 6, fill, shade=False)
    slab(r, style, px - 10, py - 19, 20, 19, "$pot", shade=style == "simple")
    slab(r, style, x0, -H, W, T, "$wood", shade=style == "simple", gloss=False)
    for cx in (-W * 0.24, W * 0.24):
        _chair(r, style, P, cx)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} double school desk seen from behind the pupils' places: a wooden "
                             "top on metal legs with an open book and a pencil pot, two blue chairs tucked in, their "
                             "backs to the camera. Room furniture: floor_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("school_desk", build))
