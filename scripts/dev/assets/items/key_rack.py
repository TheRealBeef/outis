#!/usr/bin/env python3
"""Hotel key rack in every style: a hotel lobby fixture for room sets (Manual/Agent/Guides/Making interiors; the kit:
scripts/dev/assets/items/_fixture.py). Real size 170 x 95 x 18 cm; a wall slot behind the reception desk.

    python scripts/dev/assets/items/key_rack.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="key_rack", name="hotel key rack", group="objects", subgroup="household",
            tags=["key rack", "keys", "room keys", "pigeonholes", "hotel", "reception", "lobby", "letters", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 95, "w": 170, "d": 18}, drawn="front", main="wood",
            tier=2, aliases=["key cabinet", "pigeonhole rack", "room key board"], shadow="none")
PROPS = {"rounded": {"W": 268, "H": 150, "t": 10}, "simple": {"W": 268, "H": 150, "t": 9},
         "professional": {"W": 268, "H": 150, "t": 7}}
COLOURS = {
    "rounded": {"wood": "#c98a4b", "hole": "#7a4a2c", "brass": "#ffd23f", "paper": "#fffaf0",
                "line": "#3f2013"},
    "simple": {"wood": "#c98a4b", "hole": "#74492f", "brass": "#f5c93a", "paper": "#faf6ec",
               "line": "#54301f"},
    "professional": {"wood": "#a06c42", "hole": "#5a3a28", "brass": "#d8b04a", "paper": "#f5f2ea",
                     "line": "#38241a"},
}
COLS, ROWS = 4, 3
LETTERS = {(1, 0), (3, 1), (0, 2)}  # these holes hold post
OUT = {(2, 1), (1, 2), (3, 0)}  # these keys are with their guests


def _key(r, style, x, y):
    """A brass room key hanging bow up: ring, shaft, two teeth."""
    pts = [[x - 2.6, y + 5], [x + 2.6, y + 5], [x + 2.6, y + 11], [x + 9, y + 11], [x + 9, y + 15], [x + 2.6, y + 15],
           [x + 2.6, y + 18], [x + 9, y + 18], [x + 9, y + 22], [x - 2.6, y + 22]]
    poly(r, style, pts, "$brass", rad=1.0, stroke="none")
    r.circle(x, y, 8.2, "$brass", stroke="none")
    r.circle(x, y, 3.5, "$hole", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, t = P["W"], P["H"], P["t"]
    r = Rig("Key rack", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W / 2, -H, W, H, "$wood", shade=style == "professional")
    cw, ch = (W - t * (COLS + 1)) / COLS, (H - t * (ROWS + 1)) / ROWS
    keys = []
    for j in range(ROWS):
        for i in range(COLS):
            x, y = -W / 2 + t + i * (cw + t), -H + t + j * (ch + t)
            r.rect(x, y, cw, ch, "$hole", r=5 if style == "rounded" else 0, stroke="none")
            if style == "professional":
                r.rect(x, y, cw, 4, "$hole.shade", stroke="none")
            if (i, j) in LETTERS:
                poly(r, style, [[x + 3, y + ch - 1], [x + 6, y + ch * 0.42], [x + cw * 0.52, y + ch * 0.36],
                                [x + cw * 0.5, y + ch - 1]], "$paper", rad=1.5, stroke="none")
            if (i, j) not in OUT:
                keys.append((x + cw * (0.74 if (i, j) in LETTERS else 0.5), y + 10))
    r.part("keys", [0.0, -H], parent="body", z=1)
    for x, y in keys:
        _key(r, style, x, y)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} hotel key rack seen front-on: a wooden wall case of twelve "
                             "pigeonholes, brass room keys hanging in most and letters in some. Room "
                             "fixture: a wall slot behind the reception desk.")
    return r


if __name__ == "__main__":
    sys.exit(run("key_rack", build))
