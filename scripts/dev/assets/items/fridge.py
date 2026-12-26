#!/usr/bin/env python3
"""fridge-freezer (tall, two doors: fridge above, freezer below) in every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Drawn front-on. Real size 180 x
60 x 65 cm; items row room {clear_cm 80} (its doors open into the room): a floor_back_* slot at the end of a
counter run.

    python scripts/dev/assets/items/fridge.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, run, slab  # noqa: E402

META = dict(id="fridge", name="fridge", group="objects", subgroup="household",
            tags=["fridge", "refrigerator", "freezer", "kitchen", "appliance", "fixture"], kind="object",
            template="object_rigid", size_cm={"h": 180, "w": 60, "d": 65}, drawn="front", main="body", tier=2,
            aliases=["refrigerator", "fridge freezer"])
PROPS = {"rounded": {"W": 92, "H": 276, "B": 8, "g": 6, "f": 0.62},
         "simple": {"W": 92, "H": 276, "B": 7, "g": 5, "f": 0.62},
         "professional": {"W": 92, "H": 276, "B": 6, "g": 3, "f": 0.62}}
COLOURS = {
    "rounded": {"body": "#f4f7fa", "metal": "#b8c2cc", "plinth": "#5a6470", "line": "#2f3a46"},
    "simple": {"body": "#eef2f5", "metal": "#b8c0c8", "plinth": "#66707a", "line": "#4a5662"},
    "professional": {"body": "#eceff2", "metal": "#c9d0d7", "plinth": "#5c636b", "line": "#3a4048"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, B, g, f = P["W"], P["H"], P["B"], P["g"], P["f"]
    r = Rig("Fridge", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    plinth(r, style, -W / 2, W, B)
    slab(r, style, -W / 2, -H, W, H - B, "$body.shade", shade=False)
    inner = H - B - 3 * g
    top_h = inner * f
    slab(r, style, -W / 2 + g, -H + g, W - 2 * g, top_h, "$body", gloss=style == "professional")
    slab(r, style, -W / 2 + g, -H + 2 * g + top_h, W - 2 * g, inner - top_h, "$body",
         gloss=style == "professional")
    hx = W / 2 - g - 10
    t = {"rounded": 10.0, "simple": 9.0, "professional": 6.0}[style]
    for cy, ln in ((-H + g + top_h - 34, 48), (-H + 2 * g + top_h + 30, 36)):
        if style == "rounded":
            r.rrect(hx - t / 2, cy - ln / 2, t, ln, t / 2, "$metal")
        else:
            r.rect(hx - t / 2, cy - ln / 2, t, ln, "$metal")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} fridge-freezer seen front-on: a tall white cabinet, the fridge "
                             "door above the freezer door, steel handles by the gap. Room fixture: stands in a "
                             "floor_back_* slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("fridge", build))
