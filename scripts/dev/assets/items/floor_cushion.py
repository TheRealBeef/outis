#!/usr/bin/env python3
"""Floor cushion (a round, plump sitting cushion with a button and a piped seam) in every style, from the room fixture kit
(_fixture.py). Drawn front-on, its top seen from above. Real size 20 x 62 x 60 cm; a floor item.

    python scripts/dev/assets/items/floor_cushion.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, run  # noqa: E402

META = dict(id="floor_cushion", name="floor cushion", group="objects", subgroup="household",
            tags=["floor cushion", "cushion", "meditation cushion", "prayer cushion", "seat", "pouffe", "temple",
                  "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 22, "w": 62, "d": 60}, drawn="front",
            main="cloth", tier=2, aliases=["meditation cushion", "zafu", "sitting cushion"])
SKELETON = {"body": (None, 0, "body")}
PROPS = {"rounded": {"W": 164, "H": 59}, "simple": {"W": 164, "H": 58}, "professional": {"W": 166, "H": 58}}
COLOURS = {
    "rounded": {"cloth": "#a86ae0", "trim": "#ffd23f", "line": "#3a1a5a"},
    "simple": {"cloth": "#9c5fd6", "trim": "#ffd23f", "line": "#5c2f8a"},
    "professional": {"cloth": "#7c5a9e", "trim": "#dcb24a", "line": "#38264a"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H = P["W"], P["H"]
    a = W / 2
    r = Rig("Floor cushion", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    ty, ry = -H + 17.0, 17.0
    if style == "simple":
        r.poly([[-a + 14, 0], [-a, -14], [-a, ty - 1], [a, ty - 1], [a, -14], [a - 14, 0]], "$cloth.shade")
        r.rect(-a, -H * .42, W, 7, "$trim")
        r.poly([[-a, ty], [-a * .66, -H + 4], [-a * .3, -H], [a * .3, -H], [a * .66, -H + 4], [a, ty], [a * .66, ty + 13],
                [a * .3, ty + 17], [-a * .3, ty + 17], [-a * .66, ty + 13]], "$cloth")
        r.poly([[-13, ty], [-6, ty - 6], [6, ty - 6], [13, ty], [6, ty + 6], [-6, ty + 6]], "$trim")
    else:
        q = {"rounded": 20.0, "professional": 14.0}[style]
        r.path(f"M {-a + 4} {ty} C {-a - q * .1} {-H * .4} {-a} {-2} {-a + q * 1.6} 0 L {a - q * 1.6} 0 C {a} {-2} "
               f"{a + q * .1} {-H * .4} {a - 4} {ty} Z", "$cloth.shade")
        b = 3.6 if style == "rounded" else 2.6
        r.line([[-a + 6, -H * .42], [-a * .5, -H * .42 + 12], [0, -H * .42 + 15], [a * .5, -H * .42 + 12],
                [a - 6, -H * .42]], "$trim", b * 2)
        r.ellipse(0, ty, a - 2, ry, "$cloth")
        if style == "professional":
            r.ellipse(-a * .4, ty - 6, a * .26, 4.0, "$cloth.light", stroke="none", rotate=-5)
        r.ellipse(0, ty, 13, 6, "$trim")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} round floor cushion seen front-on and a little from above: a plump "
                             "purple sitting cushion with a golden button and piping. Room fixture: a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("floor_cushion", build))
