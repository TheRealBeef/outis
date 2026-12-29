#!/usr/bin/env python3
"""Bathroom mirror (a framed wall mirror with a light bar over it and a slim shelf under the glass) in every style, from
the room fixture kit (_fixture.py; worked example kitchen_counter.py). Drawn front-on. Real size 82 x 60 x 12 cm; items
row room {place wall, mount_cm 120}. The hand / table mirror is the item ``mirror``.

    python scripts/dev/assets/items/bathroom_mirror.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="bathroom_mirror", name="bathroom mirror", group="objects", subgroup="household",
            tags=["bathroom mirror", "wall mirror", "mirror", "bathroom", "light", "fixture"], kind="object",
            template="object_rigid", size_cm={"h": 82, "w": 60, "d": 12}, drawn="front", main="frame", tier=2,
            aliases=["wall mirror", "washbasin mirror"], shadow="none")

PROPS = {
    "rounded": {"W": 116, "G": 128, "F": 9, "L": 13, "S": 10, "gap": 7},
    "simple": {"W": 116, "G": 130, "F": 8, "L": 11, "S": 9, "gap": 7},
    "professional": {"W": 116, "G": 134, "F": 5, "L": 10, "S": 6, "gap": 6},
}

COLOURS = {
    "rounded": {"frame": "#4fadc6", "glass": "#d6eef6", "streak": "#ffffff", "metal": "#b8c2cc", "lamp": "#fff3c4",
                "line": "#2c3a42"},
    "simple": {"frame": "#3f9dba", "glass": "#cbe8f3", "streak": "#ffffff", "metal": "#b0b9c2", "lamp": "#ffefb0",
               "line": "#3a4d57"},
    "professional": {"frame": "#6d929d", "glass": "#cfdfe6", "streak": "#f4f9fb", "metal": "#c3cad1",
                     "lamp": "#fbf0cc", "line": "#35424a"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, G, F, L, S, gap = (P[k] for k in ("W", "G", "F", "L", "S", "gap"))
    r = Rig("Bathroom mirror", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    top = -S - G
    r.rrect(-6, top - gap - 2, 12, gap + 4, 2 if style == "rounded" else 0, "$metal")
    slab(r, style, -W / 2 + 6, top, W - 12, G, "$frame", shade=False)
    x, y, w, h = -W / 2 + 6 + F, top + F, W - 12 - 2 * F, G - 2 * F
    slab(r, style, x, y, w, h, "$glass", shade=False)
    # slanted reflections, clear of the frame
    for u, wide in ((0.2, 0.17), (0.46, 0.07)):
        a, b = x + w * (u + 0.3), x + w * (u + 0.3 + wide)
        c, d = x + w * u, x + w * (u + wide)
        poly(r, style, [[a, y + h * 0.1], [b, y + h * 0.1], [d, y + h * 0.62], [c, y + h * 0.62]], "$streak",
             rad=3.0, stroke="none")
    if style == "simple":
        r.poly([[x + w - 2, y + h * 0.55], [x + w - 2, y + h - 2], [x + w * 0.4, y + h - 2]], "$glass.shade",
               stroke="none")
    slab(r, style, -W / 2, -S, W, S, "$frame", shade=style == "professional")
    r.part("lamp", [0.0, round(top - gap, 1)], parent="body", z=1)
    lw = W * 0.62
    if style == "rounded":
        r.capsule([-lw / 2 + L / 2, top - gap - L / 2], [lw / 2 - L / 2, top - gap - L / 2], L / 2, fill="$lamp")
    else:
        r.rect(-lw / 2, top - gap - L, lw, L, "$lamp")
        for sx in (-lw / 2, lw / 2 - 6):
            r.rect(sx, top - gap - L, 6, L, "$metal")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} bathroom mirror seen front-on: pale blue glass with two slanted "
                             "reflections in a blue-green frame, a light bar above, a slim shelf below. Room fixture: "
                             "hangs in a wall slot over a washbasin.")
    return r


if __name__ == "__main__":
    sys.exit(run("bathroom_mirror", build))
