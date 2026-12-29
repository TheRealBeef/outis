#!/usr/bin/env python3
"""Chandelier in every style: a hotel lobby fixture for room sets (Manual/Agent/Guides/Making interiors; the kit:
scripts/dev/assets/items/_fixture.py). Real size 130 x 110 cm, its rod included; the ceiling slot.

    python scripts/dev/assets/items/chandelier.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="chandelier", name="chandelier", group="objects", subgroup="household",
            tags=["chandelier", "ceiling light", "lamp", "light", "hotel", "lobby", "ballroom", "castle", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 110, "w": 130}, drawn="front", main="brass", tier=2,
            aliases=["candelabra lamp", "crystal lamp", "grand ceiling lamp"], shadow="none")
PROPS = {"rounded": {"H": 176, "b": 9}, "simple": {"H": 176, "b": 8}, "professional": {"H": 176, "b": 5.5}}
COLOURS = {
    "rounded": {"brass": "#ffd23f", "shade": "#fff3dc", "drop": "#9fdcf5", "line": "#5a3a10"},
    "simple": {"brass": "#f5c93a", "shade": "#fbf1da", "drop": "#9bd3ec", "line": "#6b4c1a"},
    "professional": {"brass": "#cfa443", "shade": "#f6ecd6", "drop": "#b4d8e6", "line": "#45341a"},
}
LAMPS = {"rounded": (-82.0, 0.0, 82.0), "simple": (-84.0, -44.0, 0.0, 44.0, 84.0),
         "professional": (-84.0, -44.0, 0.0, 44.0, 84.0)}


def _drop(r, style, x, y, s):
    """A glass drop hanging from (x, y)."""
    if style == "rounded":
        r.ellipse(x, y + s, s * 0.62, s, "$drop")
    else:
        r.poly([[x, y], [x + s * 0.62, y + s], [x, y + 2 * s], [x - s * 0.62, y + s]], "$drop")
        if s > 10 or style == "professional":
            r.poly([[x, y + 2], [x + s * 0.5, y + s], [x, y + 2 * s - 2]], "$drop.shade", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    H, b, ring = P["H"], P["b"], -36.0
    r = Rig("Chandelier", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    hub = -126.0 if style == "rounded" else -112.0
    slab(r, style, -17, -H, 34, 9, "$brass", shade=False)
    slab(r, style, -b / 2, -H + 6, b, H + hub - 6, "$brass", shade=False)
    for s in (-1, 1):
        x = s * 84.0
        poly(r, style, [[0, hub - b * 0.6], [0, hub + b * 0.6], [x - s * b * 0.7, ring], [x + s * b * 0.7, ring]], "$brass", rad=2.0)
    for x in LAMPS[style]:
        _drop(r, style, x, ring + 8, 9.0 if x else 14.0)
    slab(r, style, -94, ring - 2, 188, 13, "$brass", shade=False)
    if style == "professional":
        r.rect(-90, ring + 0.5, 120, 2.5, "$brass.light", stroke="none")
    r.circle(0.0, hub, 11, "$brass")
    r.part("light", [0.0, ring], parent="body", z=1)
    k = 1.2 if style == "rounded" else 1.0
    for x in LAMPS[style]:
        slab(r, style, x - 4, ring - 13, 8, 13, "$brass", shade=False)
        poly(r, style, [[x - 16 * k, ring - 10], [x - 10 * k, ring - 34 * k], [x + 10 * k, ring - 34 * k],
                        [x + 16 * k, ring - 10]], "$shade", rad=4.0)
        if style != "rounded":
            r.poly([[x + 3, ring - 33], [x + 9, ring - 33], [x + 14.5, ring - 11], [x + 7, ring - 11]], "$shade.shade",
                   stroke="none")
    r.view("front", {})
    r.state("off", {})
    r.state("on", {})
    r.glow([0.0, ring - 20], 100, "#ffe27a", states=("on",), parent="light", rays=0)
    r.data["description"] = (f"{style.capitalize()} chandelier seen front-on: a brass rod from the ceiling to a wide "
                             "ring with cream shades on it and glass drops under it; state on glows. Room "
                             "fixture: the ceiling slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("chandelier", build))
