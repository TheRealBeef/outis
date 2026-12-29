#!/usr/bin/env python3
"""Glazed double entrance doors with a window strip above (stations, halls, schools, lobbies), drawn front-on, in every
style. Real size 230 x 270 cm; wall item standing on the floor, people walk through it.

    python scripts/dev/assets/items/entrance_doors.py [--save]
"""
from __future__ import annotations

import sys

from _station_kit import glare, start
from _fixture import run, slab

META = dict(id="entrance_doors", name="entrance doors", subgroup="household", main="wood",
            tags=["entrance doors", "double doors", "glass doors", "main entrance", "station", "lobby", "school", "door", "fixture"],
            size_cm={"h": 270, "w": 230, "d": 12}, aliases=["double doors", "main entrance"], shadow="none")
COLOURS = {
    "rounded": {"wood": "#c07a43", "glass": "#bfe8f8", "brass": "#ffd35a", "line": "#40281a"},
    "simple": {"wood": "#ad6a35", "glass": "#a6dcf2", "brass": "#f3c041", "line": "#42291a"},
    "professional": {"wood": "#80543a", "glass": "#acc9d6", "brass": "#cfa650", "line": "#2e2019"},
}


def build(style):
    r = start(META, style, COLOURS, "entrance doors seen front-on: a wide wooden double door with tall glass panes, brass pull "
              "handles and kick plates, a strip of panes above. Room fixture: stands in a wall slot; people walk through it.")
    W, H, soft = 230.0, 270.0, style == "rounded"
    f = {"rounded": 13.0, "simple": 11.0, "professional": 9.0}[style]
    x0 = -W / 2
    slab(r, style, x0, -H, W, H, "$wood", shade=False)
    n = 2 if soft else 4
    iw, th = W - 2 * f, 38.0
    pw = (iw - f * 0.7 * (n - 1)) / n
    for i in range(n):
        x = x0 + f + i * (pw + f * 0.7)
        r.rrect(x, -H + f, pw, th, 6 if soft else 1, "$glass")
        glare(r, x + 4, -H + f + 3, pw * 0.7, th - 6)
    top = -H + 2 * f + th
    lw, b = iw / 2, 5.0 if style == "professional" else 7.0  # b: pull bar
    for s in (-1, 1):
        x = x0 + f if s < 0 else 0.0
        r.rect(x, top, lw, -top, "$wood", r=5 if soft else 0)
        m = f * 1.35
        r.rrect(x + m, top + m, lw - 2 * m, -top - m - 52, 8 if soft else 1.5, "$glass")
        glare(r, x + m + 2, top + m + 12, lw - 2 * m - 4, (-top - m - 52) * 0.6)
        r.rrect(x + m, -36, lw - 2 * m, 24, 5 if soft else 1.5, "$brass")
        r.rrect(s * m * 0.52 - b / 2, -136, b, 54, b / 2 if soft else 1, "$brass")
    return r


if __name__ == "__main__":
    sys.exit(run("entrance_doors", build))
