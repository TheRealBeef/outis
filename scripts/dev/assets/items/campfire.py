#!/usr/bin/env python3
"""Campfire (a ring of stones, crossed logs and a fire) in every style, from the cave kit (_cave_kit.py) and
the fireplace's flame. States lit (rest: flames + glow) and out (logs only). Real size 96 x 84 x 90 cm (a round ring); items row room
{place floor}.

    python scripts/dev/assets/items/campfire.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _cave_kit import INK, ROCK, lump  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402
from fireplace import _flame  # noqa: E402

META = dict(id="campfire", name="campfire", group="objects", subgroup="household",
            tags=["campfire", "camp fire", "bonfire", "fire", "camping", "logs", "cave", "outdoors", "warm", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 84, "w": 96, "d": 90}, drawn="front",
            main="flame", tier=2, aliases=["camp fire", "bonfire", "fire pit"])
COLOURS = {
    "rounded": {"rock": "#a9adb5", "log": "#8a5a36", "ash": "#4a3b38", "flame": "#ff7a2e", "core": "#ffd23f",
                "line": "#43271b"},
    "simple": {"rock": "#a4a9b1", "log": "#8a5a36", "ash": "#4a3d3a", "flame": "#ff7a2e", "core": "#ffd23f",
               "line": "#6b3f28"},
    "professional": {"rock": "#9b9ea3", "log": "#75502f", "ash": "#3b3230", "flame": "#d6603a", "core": "#e9c24e",
                     "line": "#3f2a20"},
}


def _stone(r, style, x, y, w, h):
    lump(r, style, [(x - w * .46, y), (x - w * .5, y - h * .5), (x - w * .28, y - h), (x + w * .2, y - h),
                    (x + w * .5, y - h * .55), (x + w * .46, y)], rad=h * .38)


def _log(r, style, a, b, t):
    if style == "simple":
        r.poly([(a[0], a[1] - t), (b[0], b[1] - t), (b[0], b[1] + t), (a[0], a[1] + t)], "$log")
    else:
        r.capsule(list(a), list(b), t, fill="$log")
    r.ellipse(b[0], b[1], t * .55, t * .7, "$log.light", stroke="none")


def build(style: str) -> Rig:
    r = Rig("Campfire", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    for x in (-27, 0, 27):  # the far side of the ring
        _stone(r, style, x, -17, 24, 12)
    r.ellipse(0, -12, 38, 9, "$ash", stroke="none")
    r.part("fire", [0.0, -20.0], parent="body", z=2)
    _flame(r, style, 0.0, -18, 54, 66, "$flame")
    _flame(r, style, 0.0, -18, 30, 40, "$core", stroke="none")
    r.draw("out")
    r.draw(None)
    r.part("logs", [0.0, -12.0], parent="body", z=3)
    t = {"rounded": 6.4, "simple": 6.0, "professional": 5.2}[style]
    _log(r, style, (27, -14), (-24, -27), t)
    _log(r, style, (-27, -14), (24, -27), t)
    r.part("ring", [0.0, 0.0], parent="body", z=4)
    for x, y, w, h in ((-37, -6, 22, 17), (37, -6, 22, 17), (-14, 0, 27, 17), (15, 0, 28, 16)):
        _stone(r, style, x, y, w, h)
    r.view("front", {})
    r.state("lit", {"fire": 0})
    r.state("out", {"fire": {"swap": "out"}})
    r.glow([0.0, -42.0], 22, "#ffb347", states=("lit",), parent="body", rays=0, rest=True, z=1)
    r.data["description"] = (f"{style.capitalize()} campfire seen front-on: a ring of grey stones, two crossed logs and an "
                             "orange and yellow fire; state lit (as drawn, glows) / out (logs and ash only). Room "
                             "fixture and outdoor prop: any floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("campfire", build))
