#!/usr/bin/env python3
"""Cave mouth (a ragged arch in the rock people walk through) in every style, from the cave kit
(_cave_kit.py). States day (rest: sky and hills outside), night (stars) and dark (a passage deeper into the rock).
Real size 280 x 330 cm; items row room {place wall, mount_cm 0, through true}.

    python scripts/dev/assets/items/cave_mouth.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _cave_kit import INK, ROCK, lump, outline, patch  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402

META = dict(id="cave_mouth", name="cave mouth", group="objects", subgroup="household",
            tags=["cave mouth", "cave entrance", "cave exit", "tunnel", "passage", "opening", "arch", "cave", "mine",
                  "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 330, "w": 280, "d": 40}, drawn="front",
            main="rock", tier=2, aliases=["cave entrance", "cave exit", "cave tunnel"])
COLOURS = {
    "rounded": {"rock": ROCK["rounded"], "sky": "#8fd3ff", "hill": "#7cc46a", "far": "#a9dc9a", "sun": "#ffd23f",
                "night": "#2f3f78", "star": "#fff3b0", "dark": "#2e2624", "deep": "#1a1514", "line": INK["rounded"]},
    "simple": {"rock": ROCK["simple"], "sky": "#8ecbf5", "hill": "#6cb35c", "far": "#9ccf8e", "sun": "#ffd23f",
               "night": "#31406f", "star": "#ffe99a", "dark": "#352c28", "deep": "#201a18", "line": INK["simple"]},
    "professional": {"rock": ROCK["professional"], "sky": "#a9c9de", "hill": "#6f8f5f", "far": "#93ad8f",
                     "sun": "#f3dc98", "night": "#26324f", "star": "#e8e2c4", "dark": "#2b2522", "deep": "#171312",
                     "line": INK["professional"]},
}
LUMPS = [
    [(-128, 0), (-140, -84), (-122, -190), (-134, -262), (-92, -312), (-36, -322), (10, -330), (74, -316),
     (126, -270), (124, -180), (140, -80), (130, 0)],
]
STONES = [  # round the opening, left foot over the top to the right foot
    [(-132, -84), (-128, -156), (-104, -184), (-74, -160), (-70, -92), (-92, -72)],
    [(-124, -176), (-128, -238), (-88, -270), (-50, -238), (-68, -184), (-96, -164)],
    [(-92, -258), (-62, -306), (-6, -314), (10, -270), (-20, -234), (-62, -230)],
    [(0, -268), (14, -318), (72, -306), (92, -258), (58, -228), (22, -232)],
    [(66, -232), (96, -274), (122, -250), (118, -178), (92, -162), (68, -186)],
    [(70, -96), (74, -166), (104, -186), (126, -150), (132, -82), (94, -70)],
]
FEET = [[(-136, 0), (-138, -60), (-110, -96), (-78, -80), (-62, -34), (-66, 0)],
        [(62, 0), (60, -42), (84, -88), (120, -90), (138, -48), (136, 0)]]
HOLE = [(-74, 0), (-80, -80), (-72, -168), (-52, -222), (-14, -240), (30, -236), (62, -204), (78, -140), (72, -64),
        (74, 0)]


def _inset(k, dy=0.0):
    return [(x * k, min(0.0, y * k + dy)) for x, y in HOLE]


def build(style: str) -> Rig:
    r = Rig("Cave mouth", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    lump(r, style, LUMPS[0], "$rock.shade", rad=30, shade=False)
    for i, pts in enumerate(STONES):
        lump(r, style, pts, rad=22, crack=i in (1, 5))
    hole = outline(style, HOLE, 26)
    smooth = {"smooth": True} if style == "rounded" else {}

    r.part("outside", [0.0, 0.0], parent="body", z=1)
    for name, sky in ((None, "$sky"), ("night", "$night")):
        if name:
            r.draw(name)
        r.poly(hole, sky, stroke="none", **smooth)
        if name:
            for x, y, q in ((-40, -176, 5), (4, -206, 6), (44, -168, 5), (-14, -136, 4.5), (28, -120, 5)):
                if style == "simple":
                    r.poly([(x - q, y), (x, y - q * 1.3), (x + q, y), (x, y + q * 1.3)], "$star", stroke="none")
                else:
                    r.circle(x, y, q * (.9 if style == "rounded" else .6), "$star", stroke="none")
        else:
            r.circle(26, -180, {"rounded": 20, "simple": 18, "professional": 14}[style], "$sun", stroke="none")
        far, hill = ("$far", "$hill") if not name else ("$night.shade", "$dark")
        patch(r, [(-90, 0), (-90, -78), (-44, -112), (6, -76), (90, -40), (90, 0)], hole, far)
        patch(r, [(-90, 0), (-90, -30), (-20, -40), (40, -66), (90, -78), (90, 0)], hole, hill)
        r.poly(hole, "none", **smooth)
    r.draw("dark")
    r.poly(hole, "$dark", stroke="none", **smooth)
    r.poly(hole, "none", **smooth)
    r.poly(outline(style, _inset(.72), 18), "$deep", stroke="none", **smooth)
    r.draw(None)

    r.part("feet", [0.0, 0.0], parent="body", z=2)
    for i, pts in enumerate(FEET):
        lump(r, style, pts, rad=22, crack=i == 1)
    r.view("front", {})
    r.state("day", {"outside": 0})
    r.state("night", {"outside": {"swap": "night"}})
    r.state("dark", {"outside": {"swap": "dark"}})
    r.data["description"] = (f"{style.capitalize()} cave mouth seen front-on from inside: a ragged arch of boulders "
                             "people walk through; states day (as drawn: sky, sun and green hills outside) / night "
                             "(stars) / dark (a black passage deeper into the rock). Room fixture: a wall_* or side_* "
                             "slot, on the floor line.")
    return r


if __name__ == "__main__":
    sys.exit(run("cave_mouth", build))
