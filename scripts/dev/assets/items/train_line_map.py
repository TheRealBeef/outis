#!/usr/bin/env python3
"""train_line_map (a framed railway line map) in every style: coloured lines with stop rings, an interchange, a river.
Drawn front-on, no lettering. Real size 72 x 42 cm; wall item.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/train_line_map.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="train_line_map", name="train line map", group="objects", subgroup="household",
            tags=["train line map", "route map", "metro map", "network map", "railway", "train", "stops", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 42, "w": 72, "d": 3}, drawn="front", main="paper",
            tier=2, aliases=["route map", "line map", "network map", "subway map"])
PROPS = {"rounded": {"W": 150, "H": 88, "f": 8, "t": 7, "s": 5.4}, "simple": {"W": 150, "H": 88, "f": 6, "t": 6, "s": 4.8},
         "professional": {"W": 150, "H": 88, "f": 4.5, "t": 4.2, "s": 3.9}}
COLOURS = {
    "rounded": {"paper": "#fffaf0", "frame": "#7f8b9a", "red": "#f0564c", "blue": "#3f8fe0", "green": "#43b86a",
                "river": "#c4e6fb", "line": "#33404f"},
    "simple": {"paper": "#fdfaf2", "frame": "#7a8593", "red": "#e04e46", "blue": "#3a7fd0", "green": "#3aa65c",
               "river": "#c0e0f8", "line": "#3a4756"},
    "professional": {"paper": "#f6f4ee", "frame": "#7c858f", "red": "#bd4840", "blue": "#33608f", "green": "#4c8a5e",
                     "river": "#cfdfe9", "line": "#2d353e"},
}
# each line's points and stops on the sheet, u right and v down (0..1)
LINES = (("green", ((.06, .8), (.3, .8), (.5, .5), (.68, .18), (.94, .18)), ((.17, .8), (.8, .18), (.94, .18))),
         ("blue", ((.06, .2), (.28, .2), (.5, .5), (.7, .8), (.94, .8)), ((.06, .2), (.2, .2), (.8, .8), (.94, .8))),
         ("red", ((.06, .5), (.94, .5)), ((.06, .5), (.2, .5), (.34, .5), (.66, .5), (.8, .5), (.94, .5))))


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, f, t, s = (P[k] for k in ("W", "H", "f", "t", "s"))
    r = Rig("Train line map", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W / 2, -H, W, H, "$frame", shade=False)
    x, y, w, h = -W / 2 + f, -H + f, W - 2 * f, H - 2 * f
    slab(r, style, x, y, w, h, "$paper", shade=False)
    r.poly([[x + w * .36, y + 2], [x + w * .47, y + 2], [x + w * .4, y + h - 2], [x + w * .27, y + h - 2]], "$river",
           stroke="none")

    def at(p):
        return [x + w * (.03 + .94 * p[0]), y + h * p[1]]
    for name, pts, _stops in LINES:
        r.line([at(p) for p in pts], f"${name}", t, smooth=False)
    for name, _pts, stops in LINES:
        for p in stops:
            a, b = at(p)
            if style == "simple":
                r.rect(a - s - 2.4, b - s - 2.4, 2 * s + 4.8, 2 * s + 4.8, f"${name}", stroke="none")
                r.rect(a - s * .6, b - s * .6, 1.2 * s, 1.2 * s, "$paper", stroke="none")
            else:
                r.circle(a, b, s + 2.4, f"${name}", stroke="none")
                r.circle(a, b, s * .62, "$paper", stroke="none")
    r.circle(*at((.5, .5)), s * 2.4, "$line", stroke="none")
    r.circle(*at((.5, .5)), s * 1.5, "$paper", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} railway line map in a grey frame: red, blue and green lines with "
                             "ringed stops crossing at one interchange, a pale river. No lettering. Room fixture: a "
                             "wall item.")
    return r


if __name__ == "__main__":
    sys.exit(run("train_line_map", build))
