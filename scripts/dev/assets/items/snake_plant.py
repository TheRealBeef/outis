#!/usr/bin/env python3
"""Snake plant (upright sword leaves in a white pot) in every style. Room extra (kit: _fixture.py, guide: Making interiors).

    python scripts/dev/assets/items/snake_plant.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from _fixture import poly, run  # noqa: E402
from _room_extras import by, start  # noqa: E402

META = dict(id="snake_plant", name="snake plant", size_cm={"h": 75, "w": 42, "d": 30}, main="leaf",
            tags=["snake plant", "sansevieria", "house plant", "plant", "pot", "office", "fixture"],
            aliases=["sansevieria", "sword plant"])
COLOURS = {
    "rounded": {"leaf": "#3fb87a", "edge": "#e6e27a", "pot": "#f3f5f7", "line": "#1b4a38"},
    "simple": {"leaf": "#45b07a", "edge": "#e2dc74", "pot": "#eef1f4", "line": "#2a6a4b"},
    "professional": {"leaf": "#4a8560", "edge": "#cfc777", "pot": "#e9ebec", "line": "#294436"},
}
# (foot x, tip x, tip y, half width)
BACK = ((-9, -34, -104, 8.5), (10, 35, -98, 8.5), (3, 11, -140, 9.0))
FRONT = ((-6, -13, -124, 9.0), (8, 24, -114, 9.0))


def _blade(r, style, x, tx, ty, w, fill):
    foot = -44.0
    mx, my = x + (tx - x) * .45, foot + (ty - foot) * .5
    poly(r, style, [[x - w * .6, foot], [mx - w, my], [tx, ty], [mx + w, my], [x + w * .6, foot]], fill, rad=3.0)


def build(style):
    r = start(META, style, COLOURS, "snake plant: five upright green sword leaves with pale yellow streaks in a white pot. "
              "Room furniture: a floor slot, by a desk or a door.")
    for q in BACK:
        _blade(r, style, *q, "$leaf.shade")
    for x, tx, ty, w in FRONT:
        _blade(r, style, x, tx, ty, w, "$leaf")
        k = by(style, .3, .3, .22) * w
        mx, my = x + (tx - x) * .45, -44 + (ty + 44) * .5
        r.poly([[x - k, -46], [mx - k, my], [tx - (tx - mx) * .2, ty * .84], [mx + k, my], [x + k, -46]], "$edge", stroke="none")
    pot = [[-25, -50], [25, -50], [21, 0], [-21, 0]]
    poly(r, style, pot, "$pot", rad=7.0)
    if style == "rounded":
        r.rrect(-18, -12, 36, 8, 4, "$pot.shade", stroke="none")
    else:
        a = by(style, 0, 6, 12)
        r.poly([[a + 3, -49], [24, -49], [20.4, -1], [a - 3, -1]], "$pot.shade", stroke="none")
    return r


if __name__ == "__main__":
    sys.exit(run("snake_plant", build))
