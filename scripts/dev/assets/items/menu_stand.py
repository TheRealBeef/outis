#!/usr/bin/env python3
"""Menu stand in every style: the framed menu on a post at a restaurant's entrance.
Room fixture for interior sets (Manual/Agent/Guides/Making interiors; the kit: _fixture.py).

    python scripts/dev/assets/items/menu_stand.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="menu_stand", name="menu stand", group="objects", subgroup="household",
            tags=["menu stand", "menu", "menu board", "restaurant", "entrance", "lectern", "sign", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 140, "w": 62, "d": 40}, drawn="front",
            main="frame", tier=2, aliases=["menu holder", "restaurant menu", "menu lectern"])
PROPS = {"rounded": {"W": 76, "H": 172, "M": 98, "F": 9, "post": 11, "foot": 58},
         "simple": {"W": 76, "H": 172, "M": 98, "F": 8, "post": 9, "foot": 58},
         "professional": {"W": 76, "H": 172, "M": 100, "F": 6, "post": 7, "foot": 56}}
COLOURS = {
    "rounded": {"frame": "#a8683a", "page": "#fff3dc", "ink": "#6b4a38", "accent": "#e8443a", "post": "#f0b040",
                "line": "#3a2418"},
    "simple": {"frame": "#a5693a", "page": "#fbf3e2", "ink": "#6b5442", "accent": "#d9483b", "post": "#e2b04a",
               "line": "#4e3424"},
    "professional": {"frame": "#7d5236", "page": "#f3eee3", "ink": "#5d4a3e", "accent": "#a8352f", "post": "#c2a05a",
                     "line": "#33241a"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, M, F, p, ft = (P[k] for k in ("W", "H", "M", "F", "post", "foot"))
    r = Rig("Menu stand", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -p / 2, -H + M - 4, p, H - M, "$post", shade=False)
    poly(r, style, [[-ft / 2, 0], [-ft / 2, -6], [-10, -13], [10, -13], [ft / 2, -6], [ft / 2, 0]], "$post", rad=4.0)
    slab(r, style, -W / 2, -H, W, M, "$frame", shade=False)
    x0, y0, w, h = -W / 2 + F, -H + F, W - 2 * F, M - 2 * F
    r.rect(x0, y0, w, h, "$page", r=4 if style == "rounded" else 0)
    if style != "rounded":
        r.poly([[x0 + w - 1, y0 + h * 0.45], [x0 + w - 1, y0 + h - 1], [x0 + w * 0.4, y0 + h - 1]], "$page.shade",
               stroke="none")
    # heading: a fork and a knife
    cy = y0 + 5
    r.rect(-10, cy + 8, 4.8, 17, "$accent", stroke="none")
    r.rect(-15, cy + 8, 14.8, 4.8, "$accent", stroke="none")
    for dx in (-15, -5):
        r.rect(dx, cy, 4.8, 10, "$accent", stroke="none")
    r.poly([[6, cy], [11.5, cy + 3], [11.5, cy + 13], [9.4, cy + 13], [9.4, cy + 23], [6, cy + 23]], "$accent",
           stroke="none")
    # courses: a dish line and its price
    ly, tk = cy + 30, 3.4 if style == "professional" else 4.8
    for k, share in enumerate((0.52, 0.42, 0.56, 0.46)):
        y = ly + k * 10.5
        r.rect(x0 + 5, y, w * share, tk, "$ink", stroke="none")
        r.rect(x0 + w - 13, y, 8, tk, "$accent", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} menu stand seen front-on: a framed cream menu page with a red fork "
                             "and knife and lines of dishes, on a brass post with a wide foot. Room fixture: floor "
                             "slots.")
    return r


if __name__ == "__main__":
    sys.exit(run("menu_stand", build))
