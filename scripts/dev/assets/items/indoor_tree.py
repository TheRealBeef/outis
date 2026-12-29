#!/usr/bin/env python3
"""Indoor tree (a small-leaved fig on a slim trunk in a round pot) in every style. Room extra (kit: _fixture.py, guide: Making interiors).

    python scripts/dev/assets/items/indoor_tree.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from _fixture import poly, run  # noqa: E402
from _room_extras import by, start  # noqa: E402

META = dict(id="indoor_tree", name="indoor tree", size_cm={"h": 170, "w": 85, "d": 80}, main="leaf",
            tags=["indoor tree", "fig", "ficus", "house plant", "plant", "pot", "lobby", "fixture"],
            aliases=["house tree", "ficus", "potted tree"])
COLOURS = {
    "rounded": {"leaf": "#4cc764", "trunk": "#a8693a", "pot": "#8a93a0", "soil": "#6b4a34", "line": "#1c4a2a"},
    "simple": {"leaf": "#53bf66", "trunk": "#a8693a", "pot": "#8a93a0", "soil": "#6b4a34", "line": "#2c6b3a"},
    "professional": {"leaf": "#4f8f4b", "trunk": "#80593a", "pot": "#8b9097", "soil": "#5a4233", "line": "#27421f"},
}
CROWN = ((-21, -122, 25), (22, -118, 24), (0, -152, 29), (-3, -112, 24))


def _facets(cx, cy, k, n, turn=0.3):
    import math
    return [[cx + k * math.cos(turn + 2 * math.pi * i / n), cy + k * .92 * math.sin(turn + 2 * math.pi * i / n)]
            for i in range(n)]


def build(style):
    r = start(META, style, COLOURS, "indoor fig tree: a slim brown trunk with a full green crown in a round grey pot. "
              "Room furniture: any floor slot, a corner best.")
    w = by(style, 6.0, 5.4, 4.0)
    poly(r, style, [[-w, -30], [w, -30], [w * .7, -104], [-w * .7, -104]], "$trunk", rad=1.0)
    for s in (-1, 1):
        poly(r, style, [[-w * .6, -76], [w * .6, -80], [s * 22 + 2, -112], [s * 22 - 3, -113]], "$trunk", rad=1.0)
    poly(r, style, [[-25, -38], [25, -38], [19, 0], [-19, 0]], "$pot", rad=6.0)
    if style == "simple":
        r.poly([[8, -37], [24, -37], [18, -1], [2, -1]], "$pot.shade", stroke="none")
    elif style == "professional":
        r.poly([[13, -37], [24.4, -37], [18.6, -1], [10, -1]], "$pot.shade", stroke="none")
        r.poly([[-20, -34], [-16, -34], [-13, -8], [-15.6, -8]], "$pot.light", stroke="none")
    poly(r, style, [[-28, -45], [28, -45], [28, -36], [-28, -36]], "$pot", rad=4.0)
    r.part("crown", [0.0, -100.0], parent="body", z=1)
    if style == "simple":
        for cx, cy, k in CROWN:
            r.poly(_facets(cx, cy, k, 9), "$leaf")
        r.poly([[8, -92], [44, -106], [45, -124], [26, -122], [12, -108]], "$leaf.shade", stroke="none")
        r.poly([[-22, -170], [2, -181], [-6, -160], [-24, -154]], "$leaf.light", stroke="none")
        return r
    for i, (cx, cy, k) in enumerate(CROWN):
        r.ellipse(cx, cy, k, k * .92, "$leaf.shade" if style == "rounded" and i == 3 else "$leaf")
    if style == "rounded":
        r.ellipse(24, -106, 15, 8, "$leaf.shade", stroke="none")
        return r
    for cx, cy, a in ((-30, -112, 20), (-10, -100, -10), (10, -102, 24), (32, -108, -30), (16, -132, 20), (-14, -132, -28),
                      (4, -152, 12), (22, -144, -20), (-20, -152, 30)):
        r.ellipse(cx, cy, 7.5, 3.4, "$leaf.shade", rotate=a, stroke="none")
    for cx, cy, a in ((-32, -128, -24), (-12, -166, -30), (6, -170, 14), (14, -120, -16), (-4, -120, 18)):
        r.ellipse(cx, cy, 7, 3, "$leaf.light", rotate=a, stroke="none")
    return r


if __name__ == "__main__":
    sys.exit(run("indoor_tree", build))
