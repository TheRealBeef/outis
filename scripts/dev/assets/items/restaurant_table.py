#!/usr/bin/env python3
"""Restaurant table laid for two in every style: a cloth with a white overlay, plates, wine glasses, a candle, a chair at each end.
Room fixture for interior sets (Manual/Agent/Guides/Making interiors; the kit: _fixture.py).

    python scripts/dev/assets/items/restaurant_table.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab, top_band  # noqa: E402

META = dict(id="restaurant_table", name="restaurant table", group="objects", subgroup="household",
            tags=["restaurant table", "dining table", "laid table", "tablecloth", "table for two", "candle", "dinner",
                  "restaurant", "chairs", "furniture"],
            kind="object", template="object_rigid", size_cm={"h": 112, "w": 174, "d": 85}, drawn="front",
            main="cloth", tier=2, aliases=["table for two", "laid table", "dinner table"])
# W half table, H table height, D top band, S chair depth, B chair back height, leg, hem height above the floor
PROPS = {"rounded": {"W": 56, "H": 90, "D": 18, "S": 52, "B": 116, "leg": 10, "hem": 24, "cand": 9},
         "simple": {"W": 56, "H": 90, "D": 17, "S": 52, "B": 115, "leg": 8, "hem": 22, "cand": 8},
         "professional": {"W": 56, "H": 90, "D": 16, "S": 51, "B": 114, "leg": 6, "hem": 18, "cand": 6}}
COLOURS = {
    "rounded": {"cloth": "#e8443a", "linen": "#fff3dc", "wood": "#a8683a", "glass": "#d8ecf8", "wine": "#8e1f3a",
                "china": "#ffffff", "wax": "#fff8e8", "flame": "#ffb52e", "line": "#3a1c18"},
    "simple": {"cloth": "#d9483b", "linen": "#fbf3e2", "wood": "#a5693a", "glass": "#d3e6f2", "wine": "#8a2438",
               "china": "#ffffff", "wax": "#fbf6ea", "flame": "#f5a93a", "line": "#5a2c26"},
    "professional": {"cloth": "#a8352f", "linen": "#f3eee3", "wood": "#7d5236", "glass": "#d5e1e8", "wine": "#6f1f30",
                     "china": "#fbfaf7", "wax": "#f4f0e4", "flame": "#eda63c", "line": "#38211e"},
}


def _chair(r, style, P, s):
    """A chair from the side at the end of the table (s -1 left, 1 right), its seat running in under the cloth."""
    out, S, B, g = P["W"] + 44, P["S"], P["B"], P["leg"]
    seat = -55.0

    def box(xa, y, w, h, fill, **kw):  # xa = distance of the outer edge from the centre
        slab(r, style, (xa - w) if s > 0 else -xa, y, w, h, fill, **kw)

    lean = 5.0
    back = [[s * out, -B], [s * (out - g), -B], [s * (out - g - lean), seat], [s * (out - g - lean), 0],
            [s * (out - lean), 0], [s * (out - lean), seat]]
    box(out - S + g + 4, seat + 4, g, -seat - 4, "$wood.shade", shade=False)
    poly(r, style, back, "$wood", rad=4.0)
    box(out - 3, seat - 4, S, 11 if style != "professional" else 8, "$cloth.shade", shade=False)


def _glass(r, style, x, y):
    """A wine glass standing at (x, y), a third full of red."""
    t = {"rounded": 5.4, "simple": 5.2, "professional": 2.8}[style]
    h, b = 30.0, 7.0
    r.ellipse(x, y, 7.0, 2.7, "$glass")
    r.rect(x - t / 2, y - 14, t, 13, "$glass", stroke="none")
    bowl = [[x - b + 1, y - h], [x + b - 1, y - h], [x + b, y - h + 9], [x + 3, y - 13], [x - 3, y - 13],
            [x - b, y - h + 9]]
    poly(r, style, bowl, "$glass", rad=3.0)
    r.poly([[x - b + 1.4, y - h + 8], [x + b - 1.4, y - h + 8], [x + 2.6, y - 14.4], [x - 2.6, y - 14.4]], "$wine",
           stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, D, hem, c = (P[k] for k in ("W", "H", "D", "hem", "cand"))
    r = Rig("Restaurant table", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    for s in (-1, 1):
        _chair(r, style, P, s)
    slab(r, style, -7, -hem - 8, 14, hem + 4, "$wood", shade=False)
    slab(r, style, -28, -8, 56, 8, "$wood", shade=False)
    n, y0 = 6, -hem
    hemline = []
    for i in range(n + 1):
        x = (W + 5) * (1 - 2 * i / n)
        hemline.append([x, y0 - (6 if i % 2 else 0)])
    poly(r, style, [[-W, -H], [W, -H]] + hemline, "$cloth", rad=5.0)
    folds = (-0.62, -0.05, 0.55)
    for f in folds if style != "rounded" else ():
        x = W * f
        r.poly([[x, -H + 34], [x + 7, y0 - 6], [x - 4, y0 - 5]], "$cloth.shade", stroke="none")
    top_band(r, style, -W, -H, 2 * W, D, "$linen", back_inset=8)
    drape = [[-W, -H], [W, -H], [W * 0.98, -H + 10], [0, -H + 36], [-W * 0.98, -H + 10]]
    poly(r, style, drape, "$linen", rad=3.0)
    if style != "rounded":
        r.poly([[W * 0.2, -H + 1], [W - 1, -H + 1], [W * 0.95, -H + 9.5], [2, -H + 33]], "$linen.shade", stroke="none")
    for s in (-1, 1):
        r.ellipse(s * W * 0.6, -H - D * 0.32, 16, 5.2, "$china")
        r.ellipse(s * W * 0.6, -H - D * 0.32, 9, 2.7, "$linen.shade", stroke="none")
        _glass(r, style, s * W * 0.36, -H - D * 0.62)
    base = -H - D * 0.5
    r.ellipse(0, base, c + 2, 3.2, "$wood")
    slab(r, style, -c / 2, base - 23, c, 23, "$wax", shade=False)
    f = base - 23
    poly(r, style, [[0, f - 14], [4.4, f - 5], [3, f - 0.5], [-3, f - 0.5], [-4.4, f - 5]], "$flame", rad=2.0)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} restaurant table for two seen front-on: a red cloth under a white "
                             "overlay, two plates, two glasses of red wine and a lit candle, a wooden chair at each "
                             "end. Room furniture: floor_* slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("restaurant_table", build))
