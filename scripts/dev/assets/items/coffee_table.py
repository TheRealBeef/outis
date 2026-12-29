#!/usr/bin/env python3
"""Coffee table (a low table with a lower shelf, two books and a mug on it) in every style, from the room fixture kit
(_fixture.py). Drawn front-on, its top seen from above. Real size 55 x 100 x 55 cm (mug included, the top at 42 cm);
items row room {place floor}.

    python scripts/dev/assets/items/coffee_table.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, run, slab, top_band  # noqa: E402

META = dict(id="coffee_table", name="coffee table", group="objects", subgroup="household",
            tags=["coffee table", "low table", "side table", "living room", "lounge", "furniture", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 55, "w": 100, "d": 55}, drawn="front", main="wood",
            tier=2, aliases=["low table", "lounge table"])
PROPS = {"rounded": {"W": 172, "H": 58, "T": 11, "D": 24, "L": 13, "S": 8},
         "simple": {"W": 172, "H": 58, "T": 9, "D": 24, "L": 11, "S": 7},
         "professional": {"W": 174, "H": 59, "T": 7, "D": 24, "L": 9, "S": 5}}
COLOURS = {
    "rounded": {"wood": "#c98a4b", "red": "#e0574a", "blue": "#4a90e2", "mug": "#fff3dc", "coffee": "#7a4a2a",
                "line": "#4a2f1c"},
    "simple": {"wood": "#c98a4b", "red": "#d2483f", "blue": "#3d85e0", "mug": "#f6f1e7", "coffee": "#7a4a2a",
               "line": "#5a3f28"},
    "professional": {"wood": "#a8784e", "red": "#b84a40", "blue": "#3a72b0", "mug": "#f3eee2", "coffee": "#5f3a22",
                     "line": "#3d2f24"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, T, D, L, S = (P[k] for k in ("W", "H", "T", "D", "L", "S"))
    r = Rig("Coffee table", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0, k = -W / 2, D * 0.6
    for sx in (x0 + k + 6, W / 2 - k - 6 - L):
        slab(r, style, sx, -H + T, L, H - T - 9, "$wood.shade", shade=False)
    slab(r, style, x0 + 10, -17 - S, W - 20, S, "$wood.shade", shade=False)
    for sx in (x0 + 7, W / 2 - 7 - L):
        slab(r, style, sx, -H + T, L, H - T, "$wood", shade=style == "simple")
    top_band(r, style, x0, -H, W, D, "$wood", back_inset=k)
    slab(r, style, x0, -H, W, T, "$wood", shade=style != "rounded")
    by = -H - D * 0.3                                    # what stands on it, on the middle of the top
    slab(r, style, -46, by - 8, 52, 8, "$blue", shade=False)
    slab(r, style, -41, by - 15, 44, 7, "$red", shade=False)
    mx, mw, mh = 40.0, 18.0, 20.0
    r.ring(mx + mw / 2 + 1, by - mh * .5, 6.5, 3.2, "$mug")
    slab(r, style, mx - mw / 2, by - mh, mw, mh, "$mug", shade=style == "simple")
    r.ellipse(mx, by - mh, mw / 2, 3.6, "$coffee")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} low wooden coffee table seen front-on: its top a band seen from "
                             "above, a lower shelf, a blue and a red book and a cream mug of coffee on it. Room "
                             "furniture: floor_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("coffee_table", build))
