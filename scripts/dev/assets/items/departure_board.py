#!/usr/bin/env python3
"""Departure board of a station (a wide dark panel: a header with a train sign, rows of time, destination and platform),
drawn front-on, in every style. Real size 440 x 150 cm; wall item, high over the way to the platforms.

    python scripts/dev/assets/items/departure_board.py [--save]
"""
from __future__ import annotations

import sys

from _station_kit import start, train_icon
from _fixture import run, slab

META = dict(id="departure_board", name="departure board", subgroup="household", main="board",
            tags=["departure board", "departures", "timetable", "train times", "station", "airport", "sign", "fixture"],
            size_cm={"h": 150, "w": 440, "d": 15}, aliases=["arrivals board", "train board", "flight board"], shadow="none")
ROWS = {"rounded": 3, "simple": 4, "professional": 5}
FRAME = {"rounded": 10, "simple": 9, "professional": 6}
COLOURS = {
    "rounded": {"board": "#3a63b0", "row": "#24406f", "amber": "#ffd35a", "white": "#ffffff", "line": "#1f2c47"},
    "simple": {"board": "#2f5aa8", "row": "#1f3866", "amber": "#ffc83d", "white": "#f6f8fb", "line": "#1c2a48"},
    "professional": {"board": "#2d4a7c", "row": "#1b2a44", "amber": "#e9b949", "white": "#eef1f4", "line": "#161f30"},
}
NAMES = (0.86, 0.62, 0.95, 0.7, 0.8)  # length of each destination, share of its column


def build(style):
    r = start(META, style, COLOURS, "departure board seen front-on: a wide blue panel with a white train sign in its "
              "header and dark rows of yellow times, destinations and platform numbers. Room fixture: hangs high on a wall.")
    W, H, f, n = 440.0, 150.0, FRAME[style], ROWS[style]
    x0, soft = -W / 2, style == "rounded"
    slab(r, style, x0, -H, W, H, "$board", shade=False)
    hh = 48.0
    train_icon(r, style, x0 + f + 20, -H + f / 2 + hh / 2 + 1, hh - 3, "$white", "$board", style == "professional")
    bar = {"rounded": 11, "simple": 9, "professional": 7}[style]
    cols = ((0.0, 0.17), (0.22, 0.56), (0.86, 0.14))
    iw = W - 2 * f
    for (a, w), k in zip(cols[1:], (0.5, 0.75)):
        r.rrect(x0 + f + a * iw + 8, -H + f / 2 + hh / 2 - bar / 2 + 1, w * iw * k, bar, bar / 2 if soft else 1, "$white",
                stroke="none")
    gap = {"rounded": 6, "simple": 4, "professional": 3}[style]
    top = -H + hh + 4
    rh = (-f - top - gap * (n - 1)) / n
    for i in range(n):
        y = top + i * (rh + gap)
        r.rrect(x0 + f, y, iw, rh, 7 if soft else 1.5, "$row", stroke="none")
        t = min(bar + 2, rh * 0.5)
        cy = y + rh / 2
        rad = t / 2 if soft else 0.8
        tx, tw = x0 + f + 12, iw * 0.17 - 16
        r.rrect(tx, cy - t / 2, tw * 0.4, t, rad, "$amber", stroke="none")  # time: hours : minutes
        r.rrect(tx + tw * 0.6, cy - t / 2, tw * 0.4, t, rad, "$amber", stroke="none")
        dx, dw = x0 + f + iw * 0.22 + 8, (iw * 0.56) * NAMES[i]
        first = 0.58 if i % 2 else 0.42
        r.rrect(dx, cy - t / 2, dw * first, t, rad, "$white", stroke="none")
        r.rrect(dx + dw * (first + 0.04), cy - t / 2, dw * (0.96 - first), t, rad, "$white", stroke="none")
        pw = min(rh - 5, 24)
        r.rrect(x0 + f + iw * 0.93 - pw * 0.7, cy - pw / 2, pw * 1.4, pw, pw * 0.3 if soft else 1.5, "$amber", stroke="none")
    return r


if __name__ == "__main__":
    sys.exit(run("departure_board", build))
