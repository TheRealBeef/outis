#!/usr/bin/env python3
""""layer cake" that can be cut, in every style from one shared structure (Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the cake) + board (the plate) + topping (cream dots and cherries);
- ``PROPS``: per style the radii, the height, the drips;
- states whole, cut (one slice missing: the gap shows the layers), half (the front half gone): body and topping
  drawings per state.

Seen from the front and a little above. Angles run from 0 (right) over 90 (front) to 180 (left).
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

import math  # noqa: E402

from outis_anim import Rig, bounds  # noqa: E402

from _tool_kit import LINE_W, cli, disc, facets  # noqa: E402

META = dict(id="layer_cake", name="layer cake", group="food_drink", subgroup="food-sweet",
            tags=["cake", "layer cake", "chocolate cake", "slice", "cut", "dessert", "party", "birthday", "bake"],
            kind="food", template="object_rigid", drawn="side", main="icing", tier=2,
            aliases=["chocolate cake", "cream cake", "cut cake", "gateau"])

SKELETON = {"body": (None, 0, "body"), "board": ("body", -2, None), "topping": ("body", 2, None)}
REAL_W = 30.0
CUTS = {"cut": (48.0, 106.0), "half": (0.0, 180.0)}

PROPS = {
    "rounded": {"R": 80, "ry": 25, "h": 62, "n": 48, "drip": 6, "deep": 17, "dot": 11},
    "simple": {"R": 80, "ry": 25, "h": 60, "n": 12, "drip": 6, "deep": 15, "dot": 10.5},
    "professional": {"R": 78, "ry": 23, "h": 58, "n": 60, "drip": 11, "deep": 13, "dot": 7.5},
}
COLOURS = {
    "rounded": {"icing": "#a5562c", "cream": "#fff3dc", "sponge": "#f7c763", "cherry": "#e8443a", "plate": "#c9d9ea",
                "line": "#45200f"},
    "simple": {"icing": "#a5562c", "cream": "#fff3dc", "sponge": "#f7c763", "cherry": "#e8443a", "plate": "#c9d9ea",
               "line": "#6e3a1d"},
    "professional": {"icing": "#7d452b", "cream": "#f6ead2", "sponge": "#e0b566", "cherry": "#c94a3f", "plate": "#cfd8e0",
                     "line": "#3a1f12"},
}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, J[pid], parent=parent, std=std, z=z)


class Round:
    """The cake's drum: points on its top edge by angle, simple's on its facets."""

    def __init__(self, P):
        self.P, self.top = P, -P["h"] - P["ry"] - 6.0

    def at(self, a, k=1.0, down=0.0):
        P = self.P
        n = P["n"]
        s = a / 360 * n
        i = math.floor(s)
        p, q = [(math.cos(math.tau * j / n), math.sin(math.tau * j / n)) for j in (i, i + 1)]
        t = s - i
        return (round(P["R"] * k * (p[0] + (q[0] - p[0]) * t), 2),
                round(self.top + P["ry"] * k * (p[1] + (q[1] - p[1]) * t) + down, 2))

    def arc(self, a, b, k=1.0, down=0.0):
        step = 360 / self.P["n"]
        n = max(1, round(abs(b - a) / step))
        return [self.at(a + (b - a) * i / n, k, down) for i in range(n + 1)] if self.P["n"] > 20 else \
            [self.at(x, k, down) for x in sorted({a, b, *(step * i for i in range(-13, 26) if a < step * i < b)})]


def drips(style, P, G, a, b):
    """The cream's scalloped lower edge along the wall from angle a to b (right to left)."""
    n = max(1, round(P["drip"] * (b - a) / 180))
    out = []
    for i in range(n):
        lo, hi = a + (b - a) * i / n, a + (b - a) * (i + 1) / n
        deep = P["deep"] * (1.0 if i % 2 else 0.68)
        if style == "simple":
            out += [G.at(lo, 1, 5), G.at((lo + hi) / 2, 1, deep + 3)]
        else:
            for t in range(6):
                k = t / 6
                out.append(G.at(lo + (hi - lo) * k, 1, 4 + deep * math.sin(math.pi * k) ** 0.7))
    return out + [G.at(b, 1, 5)]


def cake(r, style, P, G, gap=None):
    """The drum; ``gap`` = the missing wedge's angles."""
    h = P["h"]
    c0, c1 = (0.0, G.top), (0.0, G.top + h)
    a, b = gap or (90.0, 90.0)
    if not gap:
        out = G.arc(180, 360) + G.arc(0, 180, down=h)
        r.poly(out, "$icing")
        walls = [(0.0, 180.0)]
    else:
        right = G.arc(0, a, down=h) if a > 0 else []
        left = G.arc(b, 180, down=h) if b < 180 else []
        base = right + ([c1] if a > 0 else [G.at(0, 1, h), G.at(180, 1, h)]) + left
        r.poly(G.arc(180, 360) + base, "$icing")
        walls = [w for w in ((0.0, a), (b, 180.0)) if w[1] - w[0] > 1]
    for lo, hi in walls:  # the wall's shade on the right
        x = min(hi, 60.0 if style == "simple" else 58.0)
        if lo < x:
            band = G.arc(lo, x, 0.985, 6) + G.arc(lo, x, 0.985, h - 2)[::-1]
            r.poly(band, "$icing.shade", stroke="none")
    top = G.arc(0, 360)[:-1] if not gap else ([c0] if a > 0 else []) + G.arc(b, 360 + a)
    r.poly(top, "$cream", **({} if style == "professional" else {"stroke": "none"}))
    for lo, hi in walls:
        edge = drips(style, P, G, lo, hi)
        r.poly(G.arc(lo, hi)[::-1] + edge, "$cream", stroke="none")
    if not gap:
        return
    faces = [(G.at(b), c0, ""), (c0, G.at(a), ".shade")] if a > 0 else [(G.at(180), G.at(0), "")]
    for p, q, tone in faces:  # the cut faces: icing, sponge, cream, sponge
        def at(k, t):
            return (p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k + h * t)

        def strip(t0, t1, slot, e=0.0):
            r.poly([at(e, t0), at(1 - e, t0), at(1 - e, t1), at(e, t1)], slot + tone, stroke="none")
        strip(0.0, 0.99, "$sponge")
        strip(0.0, 0.13, "$cream")
        strip(0.47, 0.62, "$cream")
        if style == "professional":
            strip(0.52, 0.565, "$cherry")


def topping(r, style, P, G, gap=None):
    d = P["dot"]
    spots = [20, 72, 126, 170, 218, 270, 322] if style != "professional" else [8, 38, 68, 98, 128, 158, 190, 224, 258, 292, 326]
    a, b = gap or (999, -999)
    pad = 9 if style == "professional" else 13
    for ang in sorted(spots, key=lambda q: math.sin(math.radians(q))):
        if gap and a - pad < ang < b + pad:
            continue
        x, y = G.at(ang, 0.76)
        disc(r, style, x, y, d, d * 0.62, "$cream.shade", 8, stroke="none")
        if style == "simple":
            r.poly(facets(x, y - d * 0.55, d * 0.76, d * 0.76, 8), "$cherry")
        else:
            r.circle(x, y - d * 0.55, d * 0.76, "$cherry")
            if style == "professional":
                r.ellipse(x - d * 0.25, y - d * 0.8, d * 0.2, d * 0.15, "#ffffff", stroke="none")


LOOK = {"rounded": "a fat soft drum with big drips", "simple": "a faceted drum with zigzag drips",
        "professional": "a neat drum with fine drips and a jam line"}


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Round(P)
    r = Rig("Layer cake", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    J = {"body": [0.0, 0.0], "board": [0.0, 0.0], "topping": [0.0, G.top]}
    part(r, J, "body")
    cake(r, style, P, G)
    for name, gap in CUTS.items():
        r.draw(name)
        cake(r, style, P, G, gap)
    r.draw()
    part(r, J, "board")
    y = G.top + P["h"]
    disc(r, style, 0, y + 6, P["R"] * 1.2, P["ry"] * 1.2, "$plate.shade", 16)
    disc(r, style, 0, y + 2, P["R"] * 1.2, P["ry"] * 1.2, "$plate", 16, stroke="none")
    part(r, J, "topping")
    topping(r, style, P, G)
    for name, gap in CUTS.items():
        r.draw(name)
        topping(r, style, P, G, gap)
    r.draw()
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": round(REAL_W * (y1 - y0) / (x1 - x0), 1), "w": REAL_W, "d": 30}, **META)
    r.view("side", {})
    for name in ("whole", *CUTS):
        sw = {"swap": "plain" if name == "whole" else name}
        r.state(name, {"body": dict(sw), "topping": dict(sw)})
    r.data["description"] = (f"{style.capitalize()} chocolate layer cake on a plate, cream drips and cherries on top: "
                             f"{LOOK[style]}. States whole, cut (one slice missing, the golden layers show), half (the "
                             "front half gone). Swap whole > cut after a knife's stroke.")
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
