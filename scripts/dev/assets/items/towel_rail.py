#!/usr/bin/env python3
"""Towel rail (a heated ladder rail with a towel folded over it) in every style, from the room fixture kit
(_fixture.py; worked example kitchen_counter.py). Drawn front-on. Real size 100 x 56 x 12 cm; items row room {place
wall, mount_cm 75}.

    python scripts/dev/assets/items/towel_rail.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run  # noqa: E402

META = dict(id="towel_rail", name="towel rail", group="objects", subgroup="household",
            tags=["towel rail", "towel", "radiator", "towel warmer", "bathroom", "fixture"], kind="object",
            template="object_rigid", size_cm={"h": 100, "w": 56, "d": 12}, drawn="front", main="towel", tier=2,
            aliases=["towel radiator", "towel rack", "heated towel rail"], shadow="none")

# cx / over: where the towel hangs and on which bar (rounded: at one side, so its thick outline leaves the gaps open)
PROPS = {
    "rounded": {"W": 92, "H": 160, "t": 9, "bars": 4, "tw": 52, "th": 96, "cx": -21, "over": 0},
    "simple": {"W": 90, "H": 160, "t": 7, "bars": 6, "tw": 54, "th": 84, "cx": 0, "over": 1},
    "professional": {"W": 90, "H": 161, "t": 5, "bars": 8, "tw": 54, "th": 86, "cx": 0, "over": 1},
}

COLOURS = {
    "rounded": {"metal": "#b8c2cc", "towel": "#f08a7a", "band": "#fff1e6", "line": "#2c3a42"},
    "simple": {"metal": "#aab4be", "towel": "#ec7766", "band": "#fff1e6", "line": "#3a4d57"},
    "professional": {"metal": "#c3cad1", "towel": "#c9786c", "band": "#f0e4da", "line": "#35424a"},
}


def _bar(r, style, a, b, t):
    if style == "rounded":
        r.capsule(list(a), list(b), t / 2, fill="$metal")
        return
    x0, x1 = min(a[0], b[0]) - t / 2, max(a[0], b[0]) + t / 2
    y0, y1 = min(a[1], b[1]) - t / 2, max(a[1], b[1]) + t / 2
    r.rect(x0, y0, x1 - x0, y1 - y0, "$metal", r=t / 2 if style == "professional" else 0)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, t, n, tw, th = (P[k] for k in ("W", "H", "t", "bars", "tw", "th"))
    r = Rig("Towel rail", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    xs = W / 2 - t / 2
    ys = [-H + 12 + (H - 24) * i / (n - 1) for i in range(n)]
    for y in ys:
        _bar(r, style, (-xs, y), (xs, y), t * 0.8)
    for x in (-xs, xs):
        _bar(r, style, (x, -H + t / 2), (x, -t / 2), t)
    # the towel over an upper bar: the back half shows under the front one
    k = P["over"]
    top, c = ys[k] - t * 0.9, P["cx"]
    x0, x1 = c - tw / 2, c + tw / 2
    r.part("towel", [float(c), round(ys[k], 1)], parent="body", z=1)
    poly(r, style, [[x0 + 5, top + 4], [x1 + 5, top + 4], [x1 + 5, top + th + 9], [x0 + 5, top + th + 9]],
         "$towel.shade", rad=4.0)
    poly(r, style, [[x0, top], [x1, top], [x1, top + th], [x0, top + th]], "$towel", rad=6.0)
    r.rrect(x0 + 1.5, top + th * 0.74, tw - 3, th * 0.1, 0, "$band", stroke="none")
    if style == "simple":
        r.poly([[x1 - 1.5, top + th * 0.2], [x1 - 1.5, top + th * 0.7], [c + tw * 0.22, top + th * 0.7]],
               "$towel.shade", stroke="none")
    elif style == "professional":
        for u in (-0.22, 0.2):
            r.line([[c + tw * u, top + 8], [c + tw * u + 1, top + th * 0.7]], "$towel.shade", 1.6)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} towel rail seen front-on: a steel ladder radiator with a coral towel "
                             "folded over an upper bar. Room fixture: hangs in a wall or side wall slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("towel_rail", build))
