#!/usr/bin/env python3
"""Crystal cluster (tall six-sided crystals growing from a rock) in every style, from the cave kit
(_cave_kit.py). Colour variants purple (default), blue, green, pink. Real size 100 x 96 x 55 cm; items row room {place floor}.

    python scripts/dev/assets/items/crystal_cluster.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _cave_kit import INK, ROCK, lump  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402

import math

META = dict(id="crystal_cluster", name="crystal cluster", group="objects", subgroup="household",
            tags=["crystal", "crystals", "crystal cluster", "amethyst", "quartz", "mineral", "gem", "cave", "magic",
                  "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 96, "w": 100, "d": 55}, drawn="front",
            main="crystal", tier=2, aliases=["crystals", "amethyst", "quartz"])
COLOURS = {
    "rounded": {"crystal": "#b07cff", "rock": ROCK["rounded"], "line": "#3a2560"},
    "simple": {"crystal": "#a873f0", "rock": ROCK["simple"], "line": "#553a80"},
    "professional": {"crystal": "#8f74b8", "rock": ROCK["professional"], "line": "#3a3050"},
}
VARIANTS = {
    "blue": {"rounded": ("#4fb4ff", "#173a63"), "simple": ("#4aa8ee", "#24588a"), "professional": ("#5f93b8", "#27405a")},
    "green": {"rounded": ("#4fd08a", "#14482f"), "simple": ("#47c07e", "#226a46"), "professional": ("#5fa583", "#24483a")},
    "pink": {"rounded": ("#ff8fc0", "#6b2344"), "simple": ("#f483b4", "#8f3a62"), "professional": ("#c48aa6", "#5a3448")},
}
CRYSTALS = ((-20, -10, 58, 20, -24), (24, -10, 62, 21, 20), (2, -8, 88, 27, -2), (-33, -8, 34, 16, -34),
            (38, -8, 34, 16, 32), (16, -8, 42, 17, 9))  # base x, y, length, width, lean (degrees)


def _crystal(r, style, x, y, n, w, lean):
    a = math.radians(lean)
    ux, uy = math.sin(a), -math.cos(a)
    vx, vy = math.cos(a), math.sin(a)

    def p(s, t):
        return (x + vx * s * w + ux * t * n, y + vy * s * w + uy * t * n)
    side = 1 - .62 * w / n
    hull = [p(-.5, 0), p(-.5, side), p(-.08, 1), p(.5, side - .04), p(.5, 0)]
    if style == "rounded":
        from outis_anim import soft
        r.poly([list(q) for q in soft(hull, w * .16, count=44)], "$crystal", smooth=True)
        r.poly([p(.12, .02), p(.12, side - .1), p(.4, side - .08), p(.4, .02)], "$crystal.shade", stroke="none")
        r.capsule(list(p(-.26, .34)), list(p(-.26, side - .08)), max(1.6, w * .085), fill="$crystal.light", stroke="none")
        return
    r.poly(hull, "$crystal")
    r.poly([p(.1, 0), p(.1, side - .08), p(-.08, 1), p(.5, side - .04), p(.5, 0)], "$crystal.shade", stroke="none")
    if style == "professional":
        r.poly([p(-.5, 0), p(-.5, side), p(-.22, side - .05), p(-.22, 0)], "$crystal.light", stroke="none")
    r.poly(hull, "none")


def build(style: str) -> Rig:
    r = Rig("Crystal cluster", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    for c in CRYSTALS:
        _crystal(r, style, *c)
    lump(r, style, [(-46, 0), (-50, -9), (-34, -20), (-8, -16), (14, -21), (38, -17), (50, -8), (46, 0)], rad=8)
    for name, got in VARIANTS.items():
        r.variant("colour", name, colours={"crystal": got[style][0], "line": got[style][1]})
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} crystal cluster seen front-on: six tall pointed crystals fanning out "
                             "of a rock; purple by default, colour variants blue, green, pink. Room fixture: any floor "
                             "slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("crystal_cluster", build))
