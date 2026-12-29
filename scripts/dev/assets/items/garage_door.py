#!/usr/bin/env python3
"""Garage door (a wide sectional door with a row of windows in its frame) in every style, from the room fixture kit
(_fixture.py). Drawn front-on. Real size 250 x 225 x 12 cm; wall item standing on the floor, people walk through it.

    python scripts/dev/assets/items/garage_door.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="garage_door", name="garage door", group="objects", subgroup="tool",
            tags=["garage door", "sectional door", "overhead door", "roller door", "garage", "workshop", "door", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 225, "w": 250, "d": 12}, drawn="front", main="panel", tier=2,
            aliases=["overhead door", "workshop door", "up-and-over door"])
PROPS = {"rounded": {"W": 260, "H": 234, "f": 12}, "simple": {"W": 260, "H": 234, "f": 11},
         "professional": {"W": 260, "H": 234, "f": 9}}
COLOURS = {
    "rounded": {"panel": "#ffd35a", "frame": "#8d6a4a", "glass": "#bfe3f2", "metal": "#8f9aa5", "line": "#3a2c22"},
    "simple": {"panel": "#f0c24e", "frame": "#7f5c3e", "glass": "#a9d8ec", "metal": "#87929d", "line": "#4a3828"},
    "professional": {"panel": "#d8b45c", "frame": "#5f4c3d", "glass": "#a9c3cf", "metal": "#7e8891", "line": "#33302d"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Garage door", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    W, H, f = P["W"], P["H"], P["f"]
    x0 = -W / 2
    slab(r, style, x0, -H, W, f + 3, "$frame", shade=False)
    for x in (x0, -x0 - f):
        slab(r, style, x, -H + 2, f, H - 2, "$frame", shade=False)
    n, iw = 4, W - 2 * f
    if style != "professional":  # no inner lines: the joints are shaded gaps, the insets lighter
        r.rrect(x0 + f, -H + f, iw, H - f, 2, "$panel.shade")
    gap = 0 if style == "professional" else 5
    ph = (H - f - 3) / n
    for j in range(n):
        y = -H + f + 3 + j * ph
        slab(r, style, x0 + f, y, iw, ph - (gap if j < n - 1 else 0), "$panel", shade=False)
        m, k = 4, 9.0
        cw = (iw - k * (m + 1)) / m
        for i in range(m):
            x = x0 + f + k + i * (cw + k)
            if j == 1:
                slab(r, style, x, y + 9, cw, ph - 18 - gap, "$glass", shade=False)
                r.poly([[x + cw * 0.2, y + ph - 13 - gap], [x + cw * 0.36, y + ph - 13 - gap], [x + cw * 0.62, y + 13],
                        [x + cw * 0.46, y + 13]], "$glass.light", stroke="none")
            elif style == "professional":
                r.rrect(x, y + 10, cw, ph - 20, 1.5, "$panel", stroke="$panel.shade", stroke_width=1.6)
            else:
                slab(r, style, x, y + 9, cw, ph - 18 - gap, "$panel.light", shade=False)
    slab(r, style, -20, -ph * 0.5 - 4, 40, 8, "$metal", shade=False)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} garage door seen front-on: a wide yellow sectional door of four panels, one "
                             "with a row of windows, a handle low in the middle, a brown frame. Room fixture: stands in a wall "
                             "or side wall slot; people walk through it.")
    return r


if __name__ == "__main__":
    sys.exit(run("garage_door", build))
