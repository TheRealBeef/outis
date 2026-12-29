#!/usr/bin/env python3
"""Bus driver's cab (seen from the aisle: a half-high panel with a door, a glass screen over it, behind it the
dashboard, the steering wheel and the driver's seat in profile, driving to the left). Real size 196 x 110 x 80 cm; floor item. In every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Used by the room set bus_interior.

    python scripts/dev/assets/items/drivers_cab.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, plinth, poly, run, slab  # noqa: E402

META = dict(id="drivers_cab", name="driver's cab", group="objects", subgroup="transport-ground",
            tags=["driver's cab", "bus driver", "cab", "steering wheel", "driver's seat", "bus", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 196, "w": 110, "d": 80}, drawn="front",
            main="panel", tier=2, aliases=["bus cab", "driver seat", "cockpit of a bus"])
# W, H outer size; L the solid panel's height; f frame thickness; B plinth; rim the wheel's thickness
PROPS = {"rounded": {"W": 112, "H": 200, "L": 84, "f": 8, "B": 9, "rim": 6},
         "simple": {"W": 112, "H": 200, "L": 84, "f": 7, "B": 8, "rim": 5},
         "professional": {"W": 112, "H": 200, "L": 84, "f": 5, "B": 8, "rim": 3.6}}
COLOURS = {
    "rounded": {"panel": "#6f9ee0", "glass": "#c4ebff", "seat": "#48577a", "wheel": "#39435a", "dash": "#7d8799",
                "rail": "#ffd23f", "plinth": "#48536a", "line": "#26304a"},
    "simple": {"panel": "#5b8fd6", "glass": "#bfe3fa", "seat": "#445070", "wheel": "#353e54", "dash": "#737d90",
               "rail": "#f2c43c", "plinth": "#465067", "line": "#2f3e5e"},
    "professional": {"panel": "#6c8db4", "glass": "#cddfe9", "seat": "#4d5870", "wheel": "#2c323d", "dash": "#6e7683",
                     "rail": "#d9ae3e", "plinth": "#505866", "line": "#282d37"},
}


def _bar(r, style, cx, cy, length, vertical, fill, t):
    """A grab bar centred on (cx, cy), t thick (simple: squared ends)."""
    w, h = (t, length) if vertical else (length, t)
    r.rrect(cx - w / 2, cy - h / 2, w, h, t * 0.14 if style == "simple" else t / 2, fill)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, L, f, B = (P[k] for k in ("W", "H", "L", "f", "B"))
    r = Rig("Driver's cab", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0 = -W / 2
    t = {"rounded": 7.0, "simple": 6.0, "professional": 4.5}[style]
    slab(r, style, x0, -H, W, H - B, "$panel", shade=False)
    plinth(r, style, x0, W, B)
    gx, gy, gw, gh = x0 + f, -H + f + 12, W - 2 * f, H - L - f - 12
    r.rect(gx, gy, gw, gh, "$glass", r=5 if style == "rounded" else 0)
    base, n = gy + gh - 1.5, dict(stroke="none")
    r.poly([[gx + 1.5, base - 38], [gx + 15, base - 38], [gx + 27, base - 26], [gx + 27, base], [gx + 1.5, base]],
           "$dash", **n)  # the dashboard, the wheel tilted over it, the seat in profile (driving to the left)
    r.poly([[gx + 22, base - 28], [gx + 26, base - 31], [gx + 37, base - 45], [gx + 33, base - 48]], "$wheel", **n)
    a = P["rim"] / 2 + 0.6
    r.poly([[gx + 26 - a, base - 63], [gx + 26 + a, base - 65], [gx + 45 + a, base - 31], [gx + 45 - a, base - 29]],
           "$wheel", **n)
    poly(r, style, [[gx + 66, base - 73], [gx + 79, base - 73], [gx + 79, base], [gx + 48, base], [gx + 48, base - 14],
                    [gx + 63, base - 17]], "$seat", rad=6.0)
    slab(r, style, gx + 68, base - 93, 12, 17, "$seat", shade=False)
    if style != "rounded":
        r.poly([[gx + gw * 0.2, gy + 2], [gx + gw * 0.38, gy + 2], [gx + gw * 0.12, gy + gh * 0.6],
                [gx + 2, gy + gh * 0.6], [gx + 2, gy + gh * 0.5]], "#ffffff", opacity=0.45, stroke="none")
    dy, dh = -L + 9, L - B - 14
    slab(r, style, x0 + f + 2, dy, W - 2 * f - 4, dh, "$panel", shade=True, gloss=style == "professional")
    _bar(r, style, W * 0.27, dy + 20, 16, False, "$rail", t)
    r.part("rail", [0.0, -L], parent="body", z=2)
    _bar(r, style, 0, -L, W - 6, False, "$rail", t)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} bus driver's cab seen from the aisle: a blue panel with a "
                             "half door and a yellow rail, a glass screen, behind it the dashboard, wheel and "
                             "driver's seat in profile, driving to the left. Room fixture: stands in a floor_back_* slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("drivers_cab", build))
