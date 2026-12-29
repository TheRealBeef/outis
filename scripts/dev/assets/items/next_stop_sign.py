#!/usr/bin/env python3
"""Next stop sign (a dark display over the windscreen: a route line with its stops, the next one lit, and an
arrow). Drawn front-on, no words. Real size 19 x 92 cm; wall item, mount_cm 197. In every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Used by the room set bus_interior.

    python scripts/dev/assets/items/next_stop_sign.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="next_stop_sign", name="next stop sign", group="objects", subgroup="transport-ground",
            tags=["next stop sign", "route display", "stop display", "bus", "tram", "train", "passenger information",
                  "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 19, "w": 92, "d": 8}, drawn="front",
            main="case", tier=2, aliases=["route display", "bus display", "passenger display"], shadow="none")
# W, H outer size; f the case's border; e the route line's thickness; R a stop's radius
PROPS = {"rounded": {"W": 290, "H": 60, "f": 8, "e": 8, "R": 9}, "simple": {"W": 290, "H": 60, "f": 7, "e": 7.6, "R": 9},
         "professional": {"W": 290, "H": 60, "f": 5, "e": 5, "R": 7.5}}
COLOURS = {
    "rounded": {"case": "#5b6b86", "screen": "#263350", "route": "#ffb84d", "next": "#ff6b5e", "line": "#1d2740"},
    "simple": {"case": "#56657f", "screen": "#25304a", "route": "#f7a93a", "next": "#f0564a", "line": "#39445c"},
    "professional": {"case": "#4a5464", "screen": "#1f2733", "route": "#e0a04a", "next": "#d2574c", "line": "#282d37"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, f, e, R = (P[k] for k in ("W", "H", "f", "e", "R"))
    r = Rig("Next stop sign", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W / 2, -H, W, H, "$case", shade=False)
    slab(r, style, -W / 2 + f, -H + f, W - 2 * f, H - 2 * f, "$screen", shade=False, stroke="none")
    cy, xs = -H / 2, [-W * 0.38, -W * 0.2, -W * 0.02, W * 0.16]
    r.rect(xs[0], cy - e / 2, W * 0.76, e, "$route", stroke="none")
    ax = W * 0.41
    r.poly([[ax - 15, cy - 12], [ax, cy], [ax - 15, cy + 12]], "$route", stroke="none")
    for i, x in enumerate(xs):
        if style == "simple":  # squared stops
            a, b, c = (R * 1.7, R * 1.05, "$next") if i == 1 else (R, R * 0.48, "$screen")
            r.rect(x - a, cy - a, 2 * a, 2 * a, "$route", stroke="none")
            r.rect(x - b, cy - b, 2 * b, 2 * b, c, stroke="none")
        elif i == 1:
            r.circle(x, cy, R * 1.75, "$route", stroke="none")
            r.circle(x, cy, R * 1.15, "$next", stroke="none")
        else:
            r.circle(x, cy, R, "$route", stroke="none")
            r.circle(x, cy, R * 0.5, "$screen", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} next stop display: a dark screen with an amber route line, its stops as "
                             "dots, the next stop lit red. Room fixture: a wall slot high up.")
    return r


if __name__ == "__main__":
    sys.exit(run("next_stop_sign", build))
