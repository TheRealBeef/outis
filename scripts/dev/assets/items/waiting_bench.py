#!/usr/bin/env python3
"""Waiting-hall bench (a long slatted wooden bench on iron legs with armrests), drawn front-on, in every style. Real size
200 x 92 x 65 cm; floor item.

    python scripts/dev/assets/items/waiting_bench.py [--save]
"""
from __future__ import annotations

import sys

from _station_kit import start
from _fixture import run, slab, top_band

META = dict(id="waiting_bench", name="waiting bench", subgroup="household", main="wood",
            tags=["waiting bench", "bench", "station bench", "seat", "seating", "waiting room", "station", "fixture"],
            size_cm={"h": 92, "w": 200, "d": 65}, aliases=["station bench", "bench seat"])
COLOURS = {
    "rounded": {"wood": "#d9944f", "iron": "#5f6b79", "line": "#4a2f1a"},
    "simple": {"wood": "#c9833f", "iron": "#586472", "line": "#4a2f1a"},
    "professional": {"wood": "#9c6a40", "iron": "#535d68", "line": "#33241a"},
}


def build(style):
    r = start(META, style, COLOURS, "waiting bench seen front-on: a long bench with wooden back slats and seat on dark iron "
              "legs with armrests. Room fixture: stands on the floor.")
    k = 1.3  # px a cm
    W, H, soft = 200 * k, 92 * k, style == "rounded"
    x0 = -W / 2
    t = {"rounded": 13.0, "simple": 11.0, "professional": 8.0}[style]
    n = {"rounded": 2, "simple": 3, "professional": 4}[style]
    seat = 44 * k
    legs = (x0 + t * 0.9, 0.0, -x0 - t * 0.9)
    for x in legs:  # back posts
        r.rect(x - t / 2, -H + 5, t, H - seat - 5, "$iron", r=4 if soft else 0)
    gap = {"rounded": 0.0, "simple": 5.0, "professional": 4.0}[style]
    bh = (H - seat - (8 if soft else 20) - gap * n) / n
    for i in range(n):
        slab(r, style, x0 + 4, -H + i * (bh + gap), W - 8, bh, "$wood", shade=False)
    if soft:
        r.line([[x0 + 12, -H + bh], [-x0 - 12, -H + bh]], "$wood.shade", 4)
    if style == "professional":
        for i in range(n):
            r.rect(x0 + 8, -H + i * (bh + gap) + 1.6, W * 0.55, 3.3, "$wood.light", stroke="none")
    for x in legs:  # legs and feet
        r.rect(x - t / 2, -seat + 4, t, seat - 4, "$iron", r=4 if soft else 0)
        r.rrect(x - t, -6, 2 * t, 6, 3 if soft else 1, "$iron")
    top_band(r, style, x0 + 2, -seat, W - 4, 14, "$wood")
    slab(r, style, x0 + 2, -seat, W - 4, 12, "$wood", shade=style == "professional")
    ah = 20 * k
    for x in legs:  # armrests
        r.rect(x - t * 0.4, -seat - ah, t * 0.8, ah + 4, "$iron", r=3 if soft else 0)
        r.rrect(x - t * 0.85, -seat - ah - t * 0.5, t * 1.7, t * 0.9, t * 0.4 if soft else 1.5, "$iron")
    return r


if __name__ == "__main__":
    sys.exit(run("waiting_bench", build))
