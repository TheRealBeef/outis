#!/usr/bin/env python3
"""Temple bell (a brass bell hung on a chain, its clapper below) in every style, from the room fixture kit (_fixture.py).
Drawn front-on. Real size 170 x 44 cm, chain included; items row room place ceiling. State rung: swung to one side.

    python scripts/dev/assets/items/temple_bell.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, run  # noqa: E402

META = dict(id="temple_bell", name="temple bell", group="objects", subgroup="household",
            tags=["temple bell", "hanging bell", "ghanta", "brass bell", "temple", "ceiling", "ring", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 170, "w": 46}, drawn="front",
            main="brass", tier=2, aliases=["ghanta", "hanging bell"])
SKELETON = {"body": (None, 0, "body"), "bell": ("body", 2, None), "clapper": ("bell", 1, None)}
PROPS = {"rounded": {"W": 54, "BH": 56}, "simple": {"W": 54, "BH": 56}, "professional": {"W": 52, "BH": 58}}
COLOURS = {
    "rounded": {"brass": "#ffc93c", "chain": "#c98a2e", "line": "#5a3a0c"},
    "simple": {"brass": "#ffc83a", "chain": "#c98a2e", "line": "#8a5a12"},
    "professional": {"brass": "#d9a93f", "chain": "#9c7430", "line": "#4f3a14"},
}
H = 200.0


def build(style: str) -> Rig:
    P = PROPS[style]
    W, BH = P["W"], P["BH"]
    a, lip = W / 2, -14.0
    top = lip - BH
    r = Rig("Temple bell", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, -H], std="body", z=0)
    if style == "simple":
        r.poly([[-13, -H], [13, -H], [9, -H + 9], [-9, -H + 9]], "$brass")
    else:
        r.rrect(-13, -H, 26, 9, 4 if style == "rounded" else 1.5, "$brass")

    r.part("bell", [0.0, -H + 8], parent="body", z=2)
    n, y0, y1 = 7, -H + 7, top - 5
    step = (y1 - y0) / n
    t = {"rounded": 4.6, "simple": 5.6, "professional": 3.0}[style]
    for i in range(n):
        cy = y0 + (i + .5) * step
        if i % 2:
            r.rrect(-t / 2, cy - step * .62, t, step * 1.24, t / 2 if style != "simple" else 0,
                    "$chain" if style == "professional" else "$chain.shade")
        elif style == "simple":
            r.poly([[-6.5, cy], [-3.5, cy - step * .6], [3.5, cy - step * .6], [6.5, cy], [3.5, cy + step * .6],
                    [-3.5, cy + step * .6]], "$chain")
        else:
            r.ring(0, cy, 6.2, 2.6, "$chain", ry_out=step * .62, ry_in=step * .62 - 3.6)
    if style == "simple":
        r.poly([[-7, top + 4], [-7, top - 6], [7, top - 6], [7, top + 4]], "$brass")
        out = [[-a, lip], [-a * .8, lip - BH * .3], [-a * .7, lip - BH * .72], [-a * .4, top], [a * .4, top],
               [a * .7, lip - BH * .72], [a * .8, lip - BH * .3], [a, lip]]
        r.poly(out, "$brass")
        r.poly([[a * .3, lip], [a * .25, top], [a * .4, top], [a * .7, lip - BH * .72], [a * .8, lip - BH * .3],
                [a, lip]], "$brass.shade", stroke="none")
        r.rect(-a - 3, lip - 4, W + 6, 9, "$brass")
        r.rect(-a * .77, lip - BH * .44, a * 1.54, 6, "$chain")
    else:
        r.ellipse(0, top - 1, 8, 6.5, "$brass")
        r.path(f"M {-a} {lip} C {-a * .72} {lip - BH * .3} {-a * .84} {lip - BH * .55} {-a * .66} {lip - BH * .8} "
               f"C {-a * .5} {top} {a * .5} {top} {a * .66} {lip - BH * .8} C {a * .84} {lip - BH * .55} {a * .72} "
               f"{lip - BH * .3} {a} {lip} Z", "$brass")
        if style == "professional":
            r.path(f"M {a * .4} {lip} C {a * .5} {lip - BH * .4} {a * .5} {lip - BH * .7} {a * .3} {top + 4} "
                   f"C {a * .55} {top + 3} {a * .6} {lip - BH * .74} {a * .66} {lip - BH * .7} C {a * .8} "
                   f"{lip - BH * .5} {a * .7} {lip - BH * .3} {a * .94} {lip} Z", "$brass.shade", stroke="none")
            r.line([[-a * .5, lip - BH * .74], [-a * .56, lip - BH * .5], [-a * .52, lip - BH * .34]], "$brass.light",
                   3.4)
        bh = 9.0 if style == "rounded" else 7.0
        r.rrect(-a * .78, lip - BH * .44, a * 1.56, 6 if style == "rounded" else 5, 2.5, "$chain")
        r.rrect(-a - 3, lip - 4, W + 6, bh, bh / 2 if style == "rounded" else 2, "$brass")

    r.part("clapper", [0.0, lip - 8], parent="bell", z=1)
    c = {"rounded": 8.0, "simple": 7.6, "professional": 7.0}[style]
    r.rrect(-2.8, lip - 8, 5.6, 8 + 14 - c, 2.6 if style == "rounded" else 0, "$chain")
    if style == "simple":
        r.poly([[-c, -c], [-c * .5, -2 * c], [c * .5, -2 * c], [c, -c], [c * .5, 0], [-c * .5, 0]], "$chain")
    else:
        r.circle(0, -c, c, "$chain")
    r.view("front", {})
    r.state("still", {"bell": 0, "clapper": 0})
    r.state("rung", {"bell": 9, "clapper": -14})
    r.data["description"] = (f"{style.capitalize()} brass temple bell seen front-on, hung on a chain from a ceiling "
                             "plate, a round clapper below its lip; states still / rung (swung to one side about the "
                             "plate; parts bell, clapper). Room fixture: the ceiling slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("temple_bell", build))
