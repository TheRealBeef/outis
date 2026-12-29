#!/usr/bin/env python3
"""Bus side window (two wide panes with sliding vents over them, a red stop button on the pillar between, a
street outside). Drawn front-on. Real size 98 x 215 cm; wall item, mount_cm 97. In every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Used by the room set bus_interior.

    python scripts/dev/assets/items/bus_window.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="bus_window", name="bus window", group="objects", subgroup="transport-ground",
            tags=["bus window", "side window", "stop button", "bell button", "bus", "coach", "street view", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 98, "w": 215, "d": 8}, drawn="front",
            main="frame", tier=2, aliases=["coach window", "bus side window"], shadow="none")
# W, H outer size; f frame; p pillar width; v the vent strip's height
PROPS = {"rounded": {"W": 285, "H": 130, "f": 9, "p": 22, "v": 25}, "simple": {"W": 285, "H": 130, "f": 7, "p": 21, "v": 25},
         "professional": {"W": 285, "H": 130, "f": 5, "p": 19, "v": 24}}
COLOURS = {
    "rounded": {"frame": "#6b7a96", "glass": "#9ad8ff", "house": "#f5a56b", "house2": "#f7d774", "pane": "#eaf7ff",
                "tree": "#6cc06a", "kerb": "#d9d3c6", "stop": "#e5484d", "plate": "#ffd23f", "line": "#26304a"},
    "simple": {"frame": "#63718b", "glass": "#93cdfb", "house": "#e8925a", "house2": "#f0c95a", "pane": "#e2f1fb",
               "tree": "#57ad58", "kerb": "#d0cabd", "stop": "#d93f3f", "plate": "#f2c43c", "line": "#39445c"},
    "professional": {"frame": "#545e6e", "glass": "#b5d3e8", "house": "#c08a66", "house2": "#d2b880", "pane": "#dbe7ee",
                     "tree": "#6d9b66", "kerb": "#c4beb2", "stop": "#b8443f", "plate": "#d9ae3e", "line": "#282d37"},
}


def _view(r, x, y, w, h, first):
    """One pane: sky, two houses with windows, a tree, the pavement."""
    n = dict(stroke="none")
    r.rect(x, y, w, h, "$glass", **n)
    a, b = ("$house", "$house2") if first else ("$house2", "$house")
    foot = y + h * 0.84
    r.rect(x + w * 0.06, y + h * 0.3, w * 0.34, h * 0.54, a, **n)
    r.rect(x + w * 0.4, y + h * 0.42, w * 0.3, h * 0.42, b, **n)
    for i in range(2):
        for j in range(2):
            r.rect(x + w * (0.11 + 0.14 * i), y + h * (0.38 + 0.2 * j), w * 0.08, h * 0.12, "$pane", **n)
        r.rect(x + w * (0.45 + 0.12 * i), y + h * 0.52, w * 0.07, h * 0.12, "$pane", **n)
    r.rect(x + w * 0.82 - 3.7, y + h * 0.55, 7.4, h * 0.3, "$frame", **n)
    r.circle(x + w * 0.82, y + h * 0.5, h * 0.17, "$tree", **n)
    r.rect(x, foot, w, h * 0.16, "$kerb", **n)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, f, p, v = (P[k] for k in ("W", "H", "f", "p", "v"))
    r = Rig("Bus window", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W / 2, -H, W, H, "$frame", shade=False)
    bar = 4.5 if style == "professional" else 7.4  # the vents' rails
    pw, gy, gh = (W - 2 * f - p) / 2, -H + f, H - 2 * f
    for i, x in enumerate((-W / 2 + f, p / 2)):
        _view(r, x, gy, pw, gh, i == 0)
        if style != "rounded":
            for a, b in ((0.3, 0.1), (0.45, 0.04)):
                r.poly([[x + pw * (a + 0.2), gy + v + 5], [x + pw * (a + b + 0.2), gy + v + 5],
                        [x + pw * (a + b), gy + gh - 2], [x + pw * a, gy + gh - 2]], "#ffffff", opacity=0.3, stroke="none")
        r.rect(x, gy, pw, gh, "none", r=6 if style == "rounded" else 0)
        r.rect(x, gy + v, pw, bar, "$frame", stroke="none")
        r.rect(x + pw / 2 - bar / 2, gy + 1, bar, v, "$frame", stroke="none")
    r.part("button", [0.0, -H * 0.42], parent="body", z=2)
    slab(r, style, -8, -H * 0.42 - 13, 16, 26, "$plate", shade=False)
    r.circle(0, -H * 0.42, 5.2, "$stop")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} bus side window seen from inside: two wide panes with sliding vents, "
                             "houses and trees outside, a yellow plate with the red stop button on the pillar. Room "
                             "fixture: a wall or side wall slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("bus_window", build))
