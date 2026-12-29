#!/usr/bin/env python3
"""carriage_display (the passenger information screen hanging in a train carriage) in every style: a dark housing on two
hangers, a train sign, the line's next stops as lamps. States on, off. Drawn front-on, no lettering; 100 x 30 cm; ceiling item.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/carriage_display.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="carriage_display", name="carriage display", group="objects", subgroup="household",
            tags=["carriage display", "passenger information display", "next stop screen", "led display", "railway",
                  "train", "bus", "screen", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 30, "w": 100, "d": 12}, drawn="front", main="case",
            tier=2, aliases=["next stop display", "passenger information screen", "train display"])
PROPS = {"rounded": {"W": 200, "H": 60, "top": 14, "f": 7, "R": 11, "s": 6},
         "simple": {"W": 200, "H": 60, "top": 14, "f": 6, "R": 4, "s": 5.4},
         "professional": {"W": 200, "H": 60, "top": 14, "f": 5, "R": 4, "s": 4.8}}
COLOURS = {
    "rounded": {"case": "#5f6b7a", "screen": "#1f2a3c", "metal": "#b8c2cc", "amber": "#ffc93f", "go": "#5fe08a",
                "line": "#26303c"},
    "simple": {"case": "#5a6675", "screen": "#1d2738", "metal": "#b8c0c8", "amber": "#ffbf33", "go": "#4fd07a",
               "line": "#2c3643"},
    "professional": {"case": "#4c5560", "screen": "#171d27", "metal": "#b4bcc4", "amber": "#f0b040", "go": "#62b883",
                     "line": "#232a32"},
}


def _signs(r, style, P, lit):
    """What the screen shows: a train front, an arrow, the stops ahead (passed dim, next one green)."""
    W, H, top, s = P["W"], P["H"], P["top"], P["s"]
    cy, c = -(H - top) / 2, "$amber" if lit else "$case"
    x = -W / 2 + 28
    r.rect(x - 10, cy - 13, 20, 22, c, r=5 if style != "simple" else 3, stroke="none")
    r.rect(x - 7, cy - 9, 14, 8, "$screen", r=2 if style == "rounded" else 1, stroke="none")
    for k in (-1, 1):
        r.circle(x + k * 5, cy + 4, 2 if style == "professional" else 2.6, "$screen", stroke="none")
        r.poly([[x + k * 2, cy + 8], [x + k * 9, cy + 8], [x + k * 13, cy + 15], [x + k * 6, cy + 15]], c, stroke="none")
    ax = x + 24
    r.poly([[ax, cy - 9], [ax + 13, cy], [ax, cy + 9]], c, stroke="none")
    a, b = ax + 32, W / 2 - 20
    r.rect(a, cy - 2.6, b - a, 5.2, c, stroke="none")
    for i in range(5):
        px = a + (b - a) * i / 4
        if i == 1:
            r.circle(px, cy, s * 1.55, "$go" if lit else "$case", stroke="none")
        else:
            r.circle(px, cy, s, c, stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, top, f, R = (P[k] for k in ("W", "H", "top", "f", "R"))
    r = Rig("Carriage display", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    for s in (-1, 1):  # both hangers under the ceiling plate the room draws (a quarter of the width each side)
        slab(r, style, s * W * .13 - 5, -H, 10, top + 4, "$metal", shade=False)
    h = H - top
    r.rect(-W / 2, -h, W, h, "$case", r=R)
    r.rect(-W / 2 + f, -h + f, W - 2 * f, h - 2 * f, "$screen", r=max(1, R - 4), stroke="none")
    if style == "professional":
        r.rect(-W / 2 + 5, -h + 1.6, W - 10, 2.5, "$case.light", stroke="none")
    r.part("signs", [0.0, -h / 2], parent="body", z=1)
    _signs(r, style, P, True)
    r.draw("off")
    _signs(r, style, P, False)
    r.draw(None)
    r.view("front", {})
    r.state("on", {"signs": 0})
    r.state("off", {"signs": {"swap": "off"}})
    r.data["description"] = (f"{style.capitalize()} information screen hanging in a train carriage: a dark case on two "
                             "steel hangers, an amber train sign and arrow, a row of stops with the next one green (on) "
                             "or dark (off). Room fixture: a ceiling item.")
    return r


if __name__ == "__main__":
    sys.exit(run("carriage_display", build))
