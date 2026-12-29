#!/usr/bin/env python3
"""Bus grab pole (a yellow floor-to-ceiling pole with the red stop button box on it). Drawn front-on. Real size
218 x 20 x 14 cm; floor item. In every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Used by the room set bus_interior.

    python scripts/dev/assets/items/grab_pole.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="grab_pole", name="grab pole", group="objects", subgroup="transport-ground",
            tags=["grab pole", "stop button", "bell button", "handrail", "bus", "tram", "metro", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 218, "w": 20, "d": 14}, drawn="front",
            main="pole", tier=2, aliases=["bus pole", "handrail pole", "bell button"])
# H height; t the pole's thickness; F the flanges' width; (bw, bh) the button box
PROPS = {"rounded": {"H": 218, "t": 9, "F": 20, "bw": 19, "bh": 28}, "simple": {"H": 218, "t": 8, "F": 20, "bw": 18, "bh": 27},
         "professional": {"H": 218, "t": 6, "F": 20, "bw": 16, "bh": 26}}
COLOURS = {
    "rounded": {"pole": "#ffd23f", "box": "#5b6b86", "stop": "#e5484d", "lit": "#ffe9a8", "line": "#3d3320"},
    "simple": {"pole": "#f2c43c", "box": "#56657f", "stop": "#d93f3f", "lit": "#fbe39a", "line": "#4f431f"},
    "professional": {"pole": "#d9ae3e", "box": "#4a5464", "stop": "#b8443f", "lit": "#f0dca0", "line": "#34301f"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    H, t, F, bw, bh = (P[k] for k in ("H", "t", "F", "bw", "bh"))
    r = Rig("Grab pole", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    r.rrect(-t / 2, -H + 3, t, H - 6, 1, "$pole")
    slab(r, style, -F / 2, -6, F, 6, "$pole", shade=False)
    slab(r, style, -F / 2, -H, F, 6, "$pole", shade=False)
    by = -128
    r.part("button", [0.0, by], parent="body", z=2)
    slab(r, style, -bw / 2, by - bh / 2, bw, bh, "$box", shade=False)
    r.circle(0, by + 5, bw * 0.3, "$stop")
    r.rect(-bw * 0.3, by - bh * 0.4, bw * 0.6, 5.6, "$lit", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} yellow grab pole from floor to ceiling with a dark box and the red stop "
                             "button at hand height. Room fixture: a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("grab_pole", build))
