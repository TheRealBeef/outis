#!/usr/bin/env python3
"""Iron wheel chandelier (an iron ring of candles on a long chain) in every style, drawn front-on from a little below. States
on (rest: lit) and off. Real size 250 x 480 cm, its chain included (a high hall); items row room {place ceiling}.

    python scripts/dev/assets/items/iron_chandelier.py [--save]
"""
from __future__ import annotations

import sys

from _castle_kit import by, finish, start
from outis_anim import ellipse_points
from _fixture import run

META = dict(id="iron_chandelier", name="iron chandelier", main="iron", size_cm={"h": 480, "w": 248, "d": 248},
            tags=["chandelier", "candle wheel", "iron chandelier", "castle", "great hall", "medieval", "candles", "light",
                  "fixture"],
            aliases=["candle chandelier", "wheel chandelier", "candle wheel"], shadow="none")
COLOURS = {
    "rounded": {"iron": "#7d8796", "wax": "#fff6e4", "flame": "#ff9a2e", "core": "#ffe27a", "line": "#2c323c"},
    "simple": {"iron": "#545d6b", "wax": "#f8f1e2", "flame": "#ff922a", "core": "#ffd95e", "line": "#39414d"},
    "professional": {"iron": "#555a63", "wax": "#f1ead9", "flame": "#e0803a", "core": "#f0cd6a", "line": "#22272d"},
}
R, RY, Y = 104.0, 19.0, -30.0
FRONT = ((-92.0, 9.0), (-50.0, 17.0), (0.0, 19.0), (50.0, 17.0), (92.0, 9.0))
TOP = -406.0


def flame(r, style, x, y, k=1.0):
    w, h = 10.5 * k, 29 * k
    if style == "simple":
        r.poly([[x - w, y - h * .3], [x, y - h], [x + w, y - h * .3], [x + w * .5, y], [x - w * .5, y]], "$flame")
        r.poly([[x - 5.3, y - h * .22], [x, y - h * .58], [x + 5.3, y - h * .22], [x, y - 1]], "$core", stroke="none")
        return
    r.path(f"M {x} {y} C {x - w * 1.5:.2f} {y - 1} {x - w:.2f} {y - h * .5:.2f} {x} {y - h:.2f} "
           f"C {x + w:.2f} {y - h * .5:.2f} {x + w * 1.5:.2f} {y - 1} {x} {y} Z", "$flame")
    r.ellipse(x, y - h * .3, by(style, 5.4, 5.4, 4), by(style, 6.4, 6, 6), "$core", stroke="none")


def build(style):
    r = start(META, style, COLOURS, "iron wheel chandelier seen front-on: a black iron ring with five lit candles on a long chain; "
              "state on (as drawn, glows) / off (no flames). Room fixture: the ceiling slot of a high hall.")
    t = by(style, 10.8, 10.6, 5.0)
    hub = -128.0
    lw = by(style, 3, 3, 2)
    n = by(style, 7, 7, 11)  # the chain: a dark bar with a lighter link every other step
    step = (hub - TOP) / n
    r.rect(-t * by(style, .48, .5, .5), TOP, t * by(style, .96, 1, 1), hub - TOP, "$iron")
    if style == "rounded":  # open links, so the thick ink leaves them apart
        for i in range(0, n, 2):
            r.rrect(-14, TOP + i * step - 1, 28, step + 2, 13, "$iron.light", holes=[
                ellipse_points(0, TOP + (i + .5) * step, 5, step * .5 - 10, 24)])
    for i in range(0, n if style != "rounded" else 0, 2):
        r.rrect(-t * .8, TOP + i * step + 2, t * 1.6, step - 4, by(style, t * .7, 0, 2), "$iron.light")
    for sx in (-1, 1):  # hangers to the ring
        r.poly([[-t / 2, hub], [t / 2, hub], [sx * 88 + t / 2, Y - 4], [sx * 88 - t / 2, Y - 4]], "$iron")
    r.rect(-t / 2, hub, t, Y - RY - hub, "$iron")
    if style == "simple":
        r.poly([[-11, hub], [0, hub - 11], [11, hub], [0, hub + 11]], "$iron")
    else:
        r.circle(0, hub, by(style, 11, 10, 9), "$iron")
    for x in (-60.0, 60.0):  # far candles
        r.rect(x - 5.4, Y - 40, 10.8, 26, "$wax", stroke_width=lw * .8)
    r.ring(0, Y, R, R - 8, "$iron.shade", ry_out=RY, ry_in=RY - 8)
    r.part("ring", [0.0, Y], parent="body", z=3)
    h = by(style, 15.0, 14.0, 12.0)
    import math
    arc = [(-R * math.cos(math.pi * i / 24), Y + RY * math.sin(math.pi * i / 24)) for i in range(25)]
    r.poly([[x, y - h / 2] for x, y in arc] + [[x, y + h / 2] for x, y in reversed(arc)], "$iron")
    if style != "rounded":
        r.poly([[x, y - h / 2 + 2] for x, y in arc[3:12]] + [[x, y - h / 2 + 4.6] for x, y in reversed(arc[3:12])],
               "$iron.light", stroke="none")
    for x, dy in FRONT:
        y = Y + dy - h / 2
        r.rect(x - 6, y - 32, 12, 30, "$wax")
        r.poly([[x - 12, y - 6], [x + 12, y - 6], [x + 7, y + 4.5], [x - 7, y + 4.5]], "$iron")
    r.part("flames", [0.0, Y - 30], parent="body", z=4)
    for x in (-60.0, 60.0):
        flame(r, style, x, Y - 40, 0.85)
    for x, dy in FRONT:
        flame(r, style, x, Y + dy - h / 2 - 32)
    r.draw("off")
    r.draw(None)
    r.state("on", {"flames": 0})
    r.state("off", {"flames": {"swap": "off"}})
    for i, (x, dy) in enumerate(FRONT[2:3] if style == "simple" else FRONT[::2]):
        r.glow([x, Y + dy - 48], by(style, 13, 26, 13), "#ffcf6a", states=("on",), parent="body", rays=0, rest=True, z=-1,
               pid="glow" if not i else f"glow_{i + 1}")
    r.ground(centre=False)
    return finish(r, style)


if __name__ == "__main__":
    sys.exit(run("iron_chandelier", build))
