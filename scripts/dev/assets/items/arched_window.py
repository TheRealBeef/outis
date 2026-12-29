#!/usr/bin/env python3
"""Tall arched window (glazing bars and a fan of panes under the arch, a stone sill), drawn front-on, in every style. Real
size 220 x 280 cm; wall item for halls, stations, churches and big houses.

    python scripts/dev/assets/items/arched_window.py [--save]
"""
from __future__ import annotations

import sys

from _station_kit import arch, glare, start
from _fixture import poly, run, slab

import math

META = dict(id="arched_window", name="arched window", subgroup="household", main="frame",
            tags=["arched window", "tall window", "hall window", "round-top window", "station", "window", "fixture"],
            size_cm={"h": 280, "w": 220, "d": 15}, aliases=["round-top window", "hall window"], shadow="none")
COLOURS = {
    "rounded": {"frame": "#fff6e4", "glass": "#a9dff7", "sill": "#d9c4a0", "line": "#4a3a2c"},
    "simple": {"frame": "#f8f1e2", "glass": "#90d2f2", "sill": "#cbb48e", "line": "#4f4032"},
    "professional": {"frame": "#efeae0", "glass": "#a3c6d8", "sill": "#b5a68c", "line": "#3a332b"},
}


def build(style):
    r = start(META, style, COLOURS, "tall arched window seen front-on: a cream frame with glazing bars, light blue panes, a "
              "fan of panes under the round top, a stone sill. Room fixture: hangs on a wall.")
    W, H, f, b = 220.0, 280.0, *{"rounded": (17.0, 9.0), "simple": (14.0, 7.0), "professional": (11.0, 5.0)}[style]
    s, w = 14.0, 204.0
    foot = 6 if style == "rounded" else 0
    x0, rise = -w / 2, w / 2
    r.poly(arch(x0, -s + 2, w, H - s + 2, rise, foot=foot), "$frame")
    gw = w - 2 * f
    gy = -s - f + 4  # foot of the panes
    spring = -H + rise
    r.poly(arch(x0 + f, gy, gw, H + gy - f, rise - f, foot=foot), "$glass")
    n = {"rounded": 1, "simple": 2, "professional": 3}[style]
    cols = 3
    cw = gw / cols
    for i in range(cols):
        glare(r, x0 + f + i * cw + 4, spring + 12, cw - 8, (gy - spring) * 0.5)
    for i in range(1, cols):
        r.rect(x0 + f + i * cw - b / 2, spring, b, gy - spring, "$frame", r=3 if style == "rounded" else 0, stroke_width=1.6)
    for j in range(1, n + 1):
        r.rect(x0 + f, spring + (gy - spring) * j / (n + 1) - b / 2, gw, b, "$frame", r=3 if style == "rounded" else 0, stroke_width=1.6)
    R = rise - f
    for deg in ((60, 120) if style != "professional" else (45, 90, 135)):  # fan bars
        a = math.radians(deg)
        c, d = math.cos(a), -math.sin(a)
        nx, ny = -d * b / 2, c * b / 2
        p, q = (c * R * 0.3, spring + d * R * 0.3), (c * R * 0.99, spring + d * R * 0.99)
        poly(r, style, [[p[0] - nx, p[1] - ny], [q[0] - nx, q[1] - ny], [q[0] + nx, q[1] + ny], [p[0] + nx, p[1] + ny]], "$frame",
             rad=2, stroke_width=1.6)
    hub = arch(-R * 0.32, spring, R * 0.64, R * 0.32, R * 0.32)
    poly(r, style, hub, "$frame", rad=3, stroke_width=1.6)
    r.rect(x0 + f, spring - b * 0.7, gw, b * 1.4, "$frame", r=3 if style == "rounded" else 0, stroke_width=1.6)
    slab(r, style, -W / 2, -s, W, s, "$sill", shade=False)
    return r


if __name__ == "__main__":
    sys.exit(run("arched_window", build))
