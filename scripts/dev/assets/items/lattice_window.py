#!/usr/bin/env python3
"""Lattice window (a pointed stone arch filled with a pierced stone screen, daylight behind it) in every style, from the
room fixture kit (_fixture.py). Drawn front-on. Real size 175 x 115 cm; items row room {place wall, mount_cm 110}.

    python scripts/dev/assets/items/lattice_window.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="lattice_window", name="lattice window", group="objects", subgroup="household",
            tags=["lattice window", "jali", "arched window", "stone screen", "temple", "palace", "mosque", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 175, "w": 115}, drawn="front",
            main="frame", tier=2, aliases=["jali", "stone lattice", "pierced screen"])
SKELETON = {"body": (None, 0, "body")}
PROPS = {"rounded": {"W": 118, "H": 186, "k": 6.4, "dx": 16, "dy": 17},
         "simple": {"W": 118, "H": 186, "k": 7.4, "dx": 16, "dy": 17},
         "professional": {"W": 118, "H": 186, "k": 6.6, "dx": 16, "dy": 16.5}}
COLOURS = {
    "rounded": {"stone": "#fff0d2", "frame": "#ffb26b", "sky": "#6cc8f5", "line": "#5a2a0c"},
    "simple": {"stone": "#fdf0d8", "frame": "#ffae62", "sky": "#63c0f0", "line": "#964a12"},
    "professional": {"stone": "#efe4cd", "frame": "#d79a66", "sky": "#8fbdd6", "line": "#5a3216"},
}


def _arch(style, a, foot, spring, top):
    """The pointed arch's outline as SVG path data."""
    if style == "simple":
        m = spring + (top - spring) * .62
        return f"M {-a} {foot} L {-a} {spring} L {-a * .62} {m} L 0 {top} L {a * .62} {m} L {a} {spring} L {a} {foot} Z"
    return (f"M {-a} {foot} L {-a} {spring} C {-a} {spring + (top - spring) * .6} {-a * .4} "
            f"{spring + (top - spring) * .8} 0 {top} C {a * .4} {spring + (top - spring) * .8} {a} "
            f"{spring + (top - spring) * .6} {a} {spring} L {a} {foot} Z")


def _opening(r, style, x, y, k):
    if style == "rounded":
        r.circle(x, y, k, "$sky")
    elif style == "simple":
        r.poly([[x - k, y], [x, y - k], [x + k, y], [x, y + k]], "$sky")
    else:
        q = k * .42
        r.poly([[x - k, y - q], [x - q, y - k], [x + q, y - k], [x + k, y - q], [x + k, y + q], [x + q, y + k],
                [x - q, y + k], [x - k, y + q]], "$sky")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, k, dx, dy = (P[q] for q in ("W", "H", "k", "dx", "dy"))
    r = Rig("Lattice window", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    sill, spring, a = 13.0, -H * .6, W / 2 - 5
    r.path(_arch(style, a, -sill + 2, spring, -H), "$frame")
    b, top = a - 11, -H + 17
    r.path(_arch(style, b, -sill, spring, top), "$stone")
    y = -sill - 5 - k
    while y > top + k:
        up = max(0.0, (spring - (y - k)) / (spring - top))   # how far into the arch's head this row reaches
        half = b * (1 - up ** 1.5) - k - 3
        n = int(half // dx)
        for i in range(-n, n + 1) if half >= 0 else ():
            _opening(r, style, i * dx, y, k)
        y -= dy
    slab(r, style, -W / 2, -sill, W, sill, "$frame", shade=style == "professional")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} pointed arched window seen front-on: an orange sandstone frame and "
                             "sill, a pierced cream stone screen (jali) with the blue sky behind its openings. Room "
                             "fixture: a wall or side slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("lattice_window", build))
