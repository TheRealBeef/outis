#!/usr/bin/env python3
"""Stalagmites (a cluster of dripstone cones on a low mound) in every style, from the cave kit
(_cave_kit.py). Real size 130 x 150 x 60 cm; items row room {place floor}.

    python scripts/dev/assets/items/stalagmites.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

from _cave_kit import INK, REAR, ROCK, cone, lump  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402

META = dict(id="stalagmites", name="stalagmites", group="objects", subgroup="household",
            tags=["stalagmites", "dripstone", "cave", "rock", "spikes", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 150, "w": 130, "d": 60}, drawn="front",
            main="rock", tier=2, aliases=["stalagmite", "dripstone"])
COLOURS = {s: {"rock": ROCK[s], "rear": REAR[s], "line": INK[s]} for s in ROCK}
MOUND = [(-62, 0), (-65, -10), (-46, -24), (-12, -22), (18, -28), (48, -22), (65, -10), (62, 0)]


def build(style: str) -> Rig:
    r = Rig("Stalagmites", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    cone(r, style, 20, -10, 88, 40, down=False, fill="$rear", shade=False)
    cone(r, style, -12, -10, 140, 52, down=False)
    cone(r, style, 42, -8, 66, 36, down=False)
    cone(r, style, -44, -8, 54, 34, down=False)
    lump(r, style, MOUND, rad=9)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} stalagmites seen front-on: four grey-brown dripstone cones of "
                             "different heights rising from a low rock mound. Room fixture: any floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("stalagmites", build))
