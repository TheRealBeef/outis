#!/usr/bin/env python3
"""Wall shower (a riser rail with a hand shower, its hose and the mixer) in every style, from the room fixture kit
(_fixture.py; worked example kitchen_counter.py). Drawn front-on, over a bath. Real size 95 x 45 x 20 cm; items row room
{place wall, mount_cm 110}. The free-standing shower is the item ``shower``.

    python scripts/dev/assets/items/wall_shower.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run  # noqa: E402

META = dict(id="wall_shower", name="wall shower", group="objects", subgroup="household",
            tags=["wall shower", "shower", "shower head", "hand shower", "hose", "bathroom", "fixture"], kind="object",
            template="object_rigid", size_cm={"h": 95, "w": 45, "d": 20}, drawn="front", main="metal", tier=2,
            aliases=["hand shower", "bath shower", "shower rail"], shadow="none")

PROPS = {
    "rounded": {"H": 152, "t": 13, "hose": 8, "hw": 46, "hh": 18, "mw": 54, "mh": 22},
    "simple": {"H": 152, "t": 12, "hose": 7.5, "hw": 46, "hh": 17, "mw": 54, "mh": 21},
    "professional": {"H": 152, "t": 8, "hose": 6, "hw": 44, "hh": 14, "mw": 54, "mh": 17},
}

COLOURS = {
    "rounded": {"metal": "#aab6c2", "hose": "#7c8995", "face": "#dfe8ee", "line": "#2c3a42"},
    "simple": {"metal": "#9fabb7", "hose": "#6f7c88", "face": "#dce6ec", "line": "#3a4d57"},
    "professional": {"metal": "#b9c1c9", "hose": "#7f8a94", "face": "#e4eaee", "line": "#35424a"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    H, t, hose, hw, hh, mw, mh = (P[k] for k in ("H", "t", "hose", "hw", "hh", "mw", "mh"))
    r = Rig("Wall shower", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    rx, my = 12.0, -26.0
    # hose: from the mixer down in a loop and up to the hand shower
    r.line([[rx - 6, my + 4], [rx - 12, -8], [rx - 24, -6], [rx - 31, -28], [rx - 30, -70], [rx - 21, -H + 44]],
           "$hose", hose)
    if style == "rounded":
        r.capsule([rx, my], [rx, -H + 33], t / 2, fill="$metal")
        r.capsule([rx - mw / 2 + mh / 2, my], [rx + mw / 2 - mh / 2, my], mh / 2, fill="$metal")
    else:
        r.rect(rx - t / 2, -H + 6, t, H - 6 + my, "$metal")
        r.rect(rx - mw / 2, my - mh / 2, mw, mh, "$metal", r=mh / 2 if style == "professional" else 0)
        for x in (rx - mw / 2 + 11, rx + mw / 2 - 11):
            r.rect(x - 2, my - mh / 2 + 1, 4, mh - 2, "$metal.shade", stroke="none")
    r.rrect(rx - t, -H + 34, t * 2, 10, 3 if style == "rounded" else 0, "$metal")
    # the hand shower in its holder, tilted down to the left
    r.part("spray", [rx, round(-H + 39, 1)], parent="body", z=1)
    hx, hy = rx - 26, -H + hh / 2 + 4
    if style == "rounded":
        r.capsule([rx - 21, -H + 46], [hx + 4, hy + 4], t * 0.55, fill="$metal")
        r.capsule([rx - 20, -H + 39], [rx, -H + 39], t * 0.45, fill="$metal")
        r.capsule([hx - hw / 2 + hh / 2, hy], [hx + hw / 2 - hh / 2, hy], hh / 2, fill="$metal")
    else:
        poly(r, style, [[rx - 24, -H + 48], [rx - 18, -H + 48], [hx + 8, hy], [hx, hy]], "$metal")
        r.rect(rx - 20, -H + 37, 20, 5, "$metal")
        poly(r, style, [[hx - hw * 0.3, hy - hh / 2], [hx + hw * 0.3, hy - hh / 2], [hx + hw / 2, hy + hh / 2],
                        [hx - hw / 2, hy + hh / 2]], "$metal")
    r.rrect(hx - hw / 2 + 4, hy + hh / 2 - 1, hw - 8, 5, 2 if style == "rounded" else 0, "$face")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} wall shower seen front-on: a steel riser rail with a hand shower in "
                             "its holder, a looped hose and a bar mixer. Room fixture: hangs in a wall slot over a bath.")
    return r


if __name__ == "__main__":
    sys.exit(run("wall_shower", build))
