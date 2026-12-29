#!/usr/bin/env python3
"""Workbench (thick wooden top, a drawer stack, a low shelf, a bench vise) in every style, from the room fixture kit
(_fixture.py). Drawn front-on. Real size 160 x 108 x 70 cm (the top at 90 cm); floor item, people work at its front.

    python scripts/dev/assets/items/workbench.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab, top_band  # noqa: E402

META = dict(id="workbench", name="workbench", group="objects", subgroup="tool",
            tags=["workbench", "work bench", "bench", "vise", "carpentry", "workshop", "garage", "woodwork", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 108, "w": 160, "d": 70}, drawn="front", main="wood", tier=2,
            aliases=["work table", "carpenters bench"])
PROPS = {
    "rounded": {"W": 200, "H": 113, "T": 17, "leg": 19, "D": 15},
    "simple": {"W": 200, "H": 113, "T": 15, "leg": 17, "D": 14},
    "professional": {"W": 200, "H": 113, "T": 12, "leg": 14, "D": 13},
}
COLOURS = {
    "rounded": {"wood": "#d99a55", "top": "#efbd7c", "dark": "#7a4c2a", "vise": "#4f86c6", "metal": "#b8c2cc",
                "box": "#e8694f", "tin": "#f4c84a", "line": "#3a2c22"},
    "simple": {"wood": "#c98645", "top": "#e5ae6c", "dark": "#70462a", "vise": "#3f78bb", "metal": "#b8c0c8",
               "box": "#d95a43", "tin": "#edbb38", "line": "#4a3828"},
    "professional": {"wood": "#a8784e", "top": "#c79b6b", "dark": "#5a3f2c", "vise": "#3b648f", "metal": "#c3cad1",
                     "box": "#a9483a", "tin": "#c9a24a", "line": "#33302d"},
}


def _vise(r, style, cx, y):
    """A bench vise on the top's front edge: base, two jaws with steel faces, screw and turning bar."""
    slab(r, style, cx - 17, y - 5, 34, 7, "$vise.shade", shade=False)
    slab(r, style, cx - 10, y - 12, 20, 9, "$vise", shade=False)
    slab(r, style, cx + 14, y - 15, 16, 6, "$metal", shade=False)
    slab(r, style, cx - 20, y - 22, 17, 13, "$vise", shade=style == "professional")
    slab(r, style, cx + 1, y - 22, 14, 13, "$vise", shade=style == "professional")
    slab(r, style, cx + 28, y - 22, 5, 20, "$metal", shade=False)


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Workbench", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    W, H, T, leg, D = (P[k] for k in ("W", "H", "T", "leg", "D"))
    x0 = -W / 2
    iw = W - 2 * leg
    slab(r, style, x0 + leg - 2, -H + T - 2, iw + 4, H - T - 20, "$dark", shade=False)
    split = x0 + leg + iw * 0.42
    dh = (H - T - 28) / 3
    for i in range(3):
        x, y, w = x0 + leg + 1, -H + T + 2 + i * dh, split - x0 - leg - 3
        slab(r, style, x, y, w, dh - 2, "$wood", shade=style != "rounded")
        slab(r, style, x + w / 2 - 13, y + dh / 2 - 4, 26, 6, "$metal", shade=False)
    sy = -24.0
    slab(r, style, split + 6, sy - 26, 36, 26, "$box", shade=style != "rounded")
    slab(r, style, split + 17, sy - 19, 14, 6, "$metal", shade=False)
    slab(r, style, split + 48, sy - 26, 23, 26, "$metal", shade=False)
    r.rect(split + 49, sy - 20, 21, 14, "$tin", stroke="none")
    slab(r, style, x0 + leg - 4, sy, iw + 8, 11, "$wood", shade=False)
    for x in (x0 + 4, -x0 - 4 - leg):
        slab(r, style, x, -H + T - 3, leg, H - T + 3, "$wood", shade=style != "rounded")
    if style == "rounded":  # no inner lines: the seen top is a lighter soft slab behind the front edge
        slab(r, style, x0 + 8, -H - D, W - 16, D + 10, "$top.light", shade=False)
    else:
        top_band(r, style, x0, -H, W, D, "$top" if style == "professional" else "$top.light")
    slab(r, style, x0, -H, W, T, "$top", shade=False)
    poly(r, style, [[x0 + 24, -H - 4], [x0 + 92, -H - 4], [x0 + 92, -H - 11], [x0 + 24, -H - 11]], "$wood", rad=2.0)
    _vise(r, style, W * 0.3, -H)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} workbench seen front-on: a thick wooden top on heavy legs, three "
                             "drawers on the left, a low shelf with a red box and a yellow paint tin, a blue bench vise and a "
                             "wood offcut on the top. Room fixture: stands in a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("workbench", build))
