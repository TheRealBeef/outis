#!/usr/bin/env python3
"""Cave painting (a smooth pale rock slab with ochre animals, hunters and hand prints) in every style, from
the cave kit (_cave_kit.py). Real size 210 x 130 cm; items row room {place wall, mount_cm 95}.

    python scripts/dev/assets/items/cave_painting.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _cave_kit import INK, ROCK, lump  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402

META = dict(id="cave_painting", name="cave painting", group="objects", subgroup="household",
            tags=["cave painting", "rock art", "prehistoric", "stone age", "handprint", "hunters", "deer", "bison", "cave", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 130, "w": 210, "d": 8}, drawn="front",
            main="slab", tier=2, aliases=["rock art", "rock painting"])
COLOURS = {
    "rounded": {"slab": "#e6cfae", "ochre": "#b5512f", "coal": "#4a332b", "line": INK["rounded"]},
    "simple": {"slab": "#e0c8a4", "ochre": "#b04c2c", "coal": "#4d382f", "line": INK["simple"]},
    "professional": {"slab": "#cdb692", "ochre": "#96482e", "coal": "#46372f", "line": INK["professional"]},
}
SLAB = [(-96, -4), (-105, -46), (-94, -98), (-60, -124), (-8, -118), (44, -130), (90, -110), (105, -66), (96, -16),
        (50, 0), (-10, -7), (-56, 0)]


def _beast(r, style, x, y, k, fill, horns):
    """A running animal facing left: x, y its feet, k its scale."""
    def p(*q):
        return [(x + a * k, y + b * k) for a, b in q]
    body = p((-30, -26), (-22, -36), (-6, -40), (16, -36), (28, -30), (30, -20), (18, -16), (-4, -16), (-20, -14),
             (-32, -16), (-38, -18))
    r.poly(body, fill, stroke="none", **({"smooth": True} if style == "rounded" else {}))
    t = {"rounded": 3.4, "simple": 3.2, "professional": 2.0}[style]
    for a, b in (((-20, -18), (-30, -2)), ((-13, -18), (-14, 0)), ((18, -20), (14, -2)), ((25, -22), (34, -4))):
        (x0, y0), (x1, y1) = p(a, b)
        r.capsule([x0, y0], [x1, y1], t, fill=fill, stroke="none")
    for a, b in horns:
        (x0, y0), (x1, y1) = p(a, b)
        r.capsule([x0, y0], [x1, y1], t * (.8 if style == "professional" else .85), fill=fill, stroke="none")


def _hand(r, style, x, y, k, fill):
    r.ellipse(x, y, 7.5 * k, 8 * k, fill, stroke="none")
    for a, b in ((-13, -9), (-7, -19), (0, -21), (7, -18), (13, -5)):
        r.capsule([x + a * .4 * k, y + b * .3 * k], [x + a * k, y + b * k], 3.2 * k, fill=fill, stroke="none")


def _hunter(r, style, x, y, k, fill):
    t = {"rounded": 3.0, "simple": 3.0, "professional": 1.8}[style]
    r.circle(x, y - 34 * k, 4.6 * k, fill, stroke="none")
    for (a, b), (c, d) in (((0, -28), (0, -14)), ((0, -14), (-8, 0)), ((0, -14), (8, 0)), ((0, -25), (11, -30)),
                           ((0, -25), (-9, -18))):
        r.capsule([x + a * k, y + b * k], [x + c * k, y + d * k], t, fill=fill, stroke="none")
    r.capsule([x + 14 * k, y - 46 * k], [x + 9 * k, y - 12 * k], t * .9, fill=fill, stroke="none")


def build(style: str) -> Rig:
    r = Rig("Cave painting", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    lump(r, style, SLAB, "$slab", rad=22)
    r.part("paint", [0.0, 0.0], parent="body", z=1)
    _beast(r, style, -38, -50, 1.25, "$ochre", (((-34, -26), (-46, -34)), ((-31, -29), (-38, -42))))
    _beast(r, style, 28, -14, .95, "$coal", (((-33, -26), (-36, -44)), ((-35, -36), (-44, -42)), ((-31, -28), (-24, -44)),
                                             ((-27, -37), (-17, -42))))
    _hunter(r, style, 32, -70, 1.0, "$coal")
    _hunter(r, style, 62, -64, .95, "$ochre")
    _hand(r, style, 84, -40, .85, "$ochre")
    _hand(r, style, -66, -22, .85, "$coal")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} cave painting seen front-on: a pale rock slab painted in ochre and "
                             "charcoal with a bison, a deer, two hunters with spears and hand prints. Room fixture: a "
                             "wall_* or side_* slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("cave_painting", build))
