#!/usr/bin/env python3
"""Offering table (a low table under a red cloth with a golden hem: a brass plate of fruit, a bowl of marigolds, a pot of
incense sticks) in every style, from the room fixture kit (_fixture.py). Drawn front-on. Real size 76 x 114 x 50 cm; a
floor item.

    python scripts/dev/assets/items/offering_table.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, poly, run, slab, top_band  # noqa: E402

META = dict(id="offering_table", name="offering table", group="objects", subgroup="household",
            tags=["offering table", "puja table", "altar table", "incense", "offerings", "marigold", "fruit", "temple",
                  "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 76, "w": 114, "d": 50}, drawn="front",
            main="cloth", tier=2, aliases=["puja table", "low altar"])
SKELETON = {"body": (None, 0, "body"), "fruit": ("body", 2, None), "flowers": ("body", 2, None),
            "incense": ("body", 2, None)}
PROPS = {"rounded": {"W": 176, "H": 66, "D": 13}, "simple": {"W": 176, "H": 66, "D": 13},
         "professional": {"W": 178, "H": 68, "D": 12}}
COLOURS = {
    "rounded": {"cloth": "#e8483f", "gold": "#ffd23f", "wood": "#a85a2e", "orange": "#ff9a2e", "leaf": "#5cb85c",
                "coconut": "#8a5a36", "stick": "#7a4326", "line": "#5a1a18"},
    "simple": {"cloth": "#e0453c", "gold": "#ffd23f", "wood": "#a85a2e", "orange": "#ff932a", "leaf": "#4fae55",
               "coconut": "#8a5a36", "stick": "#7a4326", "line": "#8a2520"},
    "professional": {"cloth": "#b83e38", "gold": "#dcb24a", "wood": "#7d4a2c", "orange": "#e08a35", "leaf": "#5f9a55",
                     "coconut": "#75502f", "stick": "#6b3f28", "line": "#451a18"},
}


def _ball(r, style, x, y, k, fill, **kw):
    if style == "simple":
        r.poly([[x - k, y - k * .4], [x - k * .4, y - k], [x + k * .4, y - k], [x + k, y - k * .4], [x + k, y + k * .4],
                [x + k * .4, y + k], [x - k * .4, y + k], [x - k, y + k * .4]], fill, **kw)
    else:
        r.circle(x, y, k, fill, **kw)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, D = P["W"], P["H"], P["D"]
    r = Rig("Offering table", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    x0, y = -W / 2, -H - D * .45
    r.part("body", [0.0, 0.0], std="body", z=0)
    for s in (-1, 1):
        slab(r, style, s * (W / 2 - 17) - 8, -16, 16, 16, "$wood", shade=False)
    top_band(r, style, x0, -H, W, D, "$cloth")
    slab(r, style, x0, -H, W, H - 9, "$cloth", shade=style != "rounded")
    hem = {"rounded": 10.0, "simple": 9.0, "professional": 8.0}[style]
    slab(r, style, x0, -9 - hem, W, hem, "$gold", shade=False)
    n = 5
    for i in range(n):   # golden lozenges along the cloth
        x, k = x0 + W * (i + .5) / n, 8.0
        cy = -H + (H - 9 - hem) * .5
        if style == "rounded":
            r.circle(x, cy, k * .85, "$gold", stroke="none")
        else:
            r.poly([[x - k, cy], [x, cy - k * 1.25], [x + k, cy], [x, cy + k * 1.25]], "$gold", stroke="none")

    r.part("fruit", [-W * .27, y], parent="body", z=2)
    fx = -W * .27
    _ball(r, style, fx, y - 27, 11, "$orange")
    _ball(r, style, fx - 14, y - 14, 11, "$orange")
    _ball(r, style, fx + 14, y - 14, 11, "$orange")
    _ball(r, style, fx, y - 14, 11, "$coconut")
    poly(r, style, [[fx - 30, y - 8], [fx + 30, y - 8], [fx + 18, y], [fx - 18, y]], "$gold", rad=2.0)

    r.part("flowers", [W * .07, y], parent="body", z=2)
    cx = W * .07
    for s in (-1, 1):
        poly(r, style, [[cx + s * 10, y - 12], [cx + s * 20, y - 23], [cx + s * 31, y - 20], [cx + s * 22, y - 10]],
             "$leaf", rad=2.0)
    for dx, dy, k in ((-11, -18, 9), (11, -18, 9), (0, -24, 9.5)):
        _ball(r, style, cx + dx, y + dy, k, "$orange" if dy != -24 else "$gold")
        _ball(r, style, cx + dx, y + dy, k * .42, "$orange.shade" if dy != -24 else "$gold.shade", stroke="none")
    poly(r, style, [[cx - 23, y - 14], [cx + 23, y - 14], [cx + 13, y], [cx - 13, y]], "$gold", rad=3.0)

    r.part("incense", [W * .36, y], parent="body", z=2)
    ix = W * .36
    t = {"rounded": 4.6, "simple": 4.4, "professional": 3.4}[style]
    for dx in (-13, 0, 13):
        ex, ey = ix + dx, y - 42 + abs(dx) * .25
        r.line([[ix + dx * .3, y - 8], [ex, ey]], "$stick", t, smooth=False)
        _ball(r, style, ex, ey, t * .8, "$orange", stroke="none")
    poly(r, style, [[ix - 13, y - 15], [ix + 13, y - 15], [ix + 9, y], [ix - 9, y]], "$gold", rad=3.0)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} low offering table seen front-on: a red cloth with a golden hem, on "
                             "it a brass plate of oranges with a coconut (part fruit), a bowl of marigolds (part "
                             "flowers) and a pot of incense sticks (part incense). Room fixture: a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("offering_table", build))
