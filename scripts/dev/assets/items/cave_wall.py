#!/usr/bin/env python3
"""Cave wall (a rough rock face of stacked boulders and bulges, floor to ceiling) in every style, from the
cave kit (_cave_kit.py). Real size 260 x 380 cm; items row room {place wall, mount_cm 0}.

    python scripts/dev/assets/items/cave_wall.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _cave_kit import INK, ROCK, lump  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402

META = dict(id="cave_wall", name="cave wall", group="objects", subgroup="household",
            tags=["cave wall", "rock face", "rock wall", "cave", "cliff", "boulders", "mine", "stone", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 380, "w": 260, "d": 40}, drawn="front",
            main="rock", tier=2, aliases=["rock wall", "rock face"])
COLOURS = {s: {"rock": ROCK[s], "moss": m, "line": INK[s]}
           for s, m in (("rounded", "#8fbf5a"), ("simple", "#7fae52"), ("professional", "#76875a"))}
MASS = [(-122, 0), (-130, -90), (-114, -190), (-122, -290), (-96, -352), (-50, -380), (6, -364), (52, -380),
        (100, -350), (124, -280), (114, -180), (130, -80), (122, 0)]
BULGES = [  # back to front
    ([(-104, -214), (-108, -286), (-72, -340), (-24, -330), (-2, -270), (-20, -212)], True),
    ([(4, -190), (-4, -262), (26, -322), (78, -330), (108, -276), (100, -186)], False),
    ([(-118, -70), (-116, -160), (-78, -206), (-32, -186), (-14, -120), (-28, -66)], False),
    ([(-36, -50), (-40, -130), (-2, -184), (48, -178), (70, -112), (62, -46)], True),
    ([(40, -70), (46, -150), (84, -172), (116, -130), (122, -66)], False),
    ([(20, 0), (22, -56), (56, -100), (104, -94), (128, -44), (126, 0)], True),
    ([(-126, 0), (-128, -50), (-96, -88), (-56, -72), (-40, -30), (-44, 0)], False),
    ([(-62, 0), (-58, -36), (-24, -62), (18, -52), (38, -20), (36, 0)], False),
]


def build(style: str) -> Rig:
    r = Rig("Cave wall", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    lump(r, style, MASS, "$rock.shade", rad=30, shade=False)
    for pts, crack in BULGES:
        lump(r, style, pts, rad=30, crack=crack)
    for x, y, w in ((-76, -336, 44), (70, -98, 46), (-94, -84, 36)):  # moss on the ledges
        if style == "rounded":
            r.capsule([x - w / 2, y + 3], [x + w / 2, y + 1], 7, fill="$moss", stroke="none")
            r.circle(x - w * .18, y + 10, 7, "$moss", stroke="none")
        elif style == "simple":
            r.poly([(x - w / 2, y + 4), (x - w * .3, y - 5), (x + w / 2, y - 3), (x + w * .34, y + 9), (x, y + 7),
                    (x - w * .2, y + 15)], "$moss", stroke="none")
        else:
            r.poly([(x - w / 2, y + 3), (x - w * .3, y - 4), (x + w * .2, y - 4), (x + w / 2, y + 2),
                    (x + w * .36, y + 9), (x + w * .2, y + 5), (x + w * .06, y + 13), (x - w * .1, y + 6),
                    (x - w * .24, y + 16), (x - w * .32, y + 6)], "$moss", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} cave wall seen front-on: a grey-brown rock face of stacked bulges "
                             "and boulders with a little moss on the ledges, floor to ceiling. Room fixture: a wall_* "
                             "or side_* slot; two beside each other (one with facing left) make a rough cave side.")
    return r


if __name__ == "__main__":
    sys.exit(run("cave_wall", build))
