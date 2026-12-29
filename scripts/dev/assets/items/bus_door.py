#!/usr/bin/env python3
"""Bus folding door (two tall glazed leaves, yellow grab bars, a green button over it). States closed and open
(leaves folded to the sides, the pavement outside). Real size 205 x 112 cm; wall item, people walk through. In every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Used by the room set bus_interior.

    python scripts/dev/assets/items/bus_door.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="bus_door", name="bus door", group="objects", subgroup="transport-ground",
            tags=["bus door", "folding door", "bus", "coach", "exit", "entrance", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 205, "w": 112, "d": 12}, drawn="front",
            main="leaf", tier=2, aliases=["folding door", "bus exit", "bus entrance"], shadow="none")
# W, H outer size; f frame; T header height; m a leaf's border round its glass
PROPS = {"rounded": {"W": 110, "H": 201, "f": 7, "T": 18, "m": 8}, "simple": {"W": 110, "H": 201, "f": 6, "T": 17, "m": 7},
         "professional": {"W": 110, "H": 201, "f": 4.5, "T": 15, "m": 5.5}}
COLOURS = {
    "rounded": {"leaf": "#ffcf4a", "frame": "#6b7a96", "glass": "#a9dfff", "kerb": "#d9d3c6", "wall": "#f5a56b",
                "tree": "#6cc06a", "rail": "#e8edf5", "go": "#4cc46a", "line": "#3d3320"},
    "simple": {"leaf": "#f2c035", "frame": "#63718b", "glass": "#a3d5f7", "kerb": "#d0cabd", "wall": "#e8925a",
               "tree": "#57ad58", "rail": "#e4e9f1", "go": "#3fb35c", "line": "#4f431f"},
    "professional": {"leaf": "#d8b04a", "frame": "#545e6e", "glass": "#bfd6e3", "kerb": "#c4beb2", "wall": "#c08a66",
                     "tree": "#6d9b66", "rail": "#dfe4ea", "go": "#4a9c5e", "line": "#34301f"},
}


def _outside(r, x, y0, w, y1, cut):
    """The street behind glass or doorway: sky, a tree top, a wall and the pavement (a share of the same view)."""
    h = y1 - y0
    r.rect(x, y0, w, h, "$glass", stroke="none")
    r.rect(x, y0 + h * 0.42, w, h * 0.36, "$wall", stroke="none")
    r.rect(x, y0 + h * 0.78, w, h * 0.22, "$kerb", stroke="none")
    r.ellipse(x + w * cut, y0 + h * 0.4, w * 0.3, h * 0.11, "$tree", stroke="none")
    r.rect(x + w * cut - 2.6, y0 + h * 0.48, 5.2, h * 0.32, "$frame", stroke="none")


def _bar(r, style, cx, cy, length, vertical, fill, t):
    """A grab bar centred on (cx, cy), t thick (simple: squared ends)."""
    w, h = (t, length) if vertical else (length, t)
    r.rrect(cx - w / 2, cy - h / 2, w, h, t * 0.14 if style == "simple" else t / 2, fill)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, f, T, m = (P[k] for k in ("W", "H", "f", "T", "m"))
    r = Rig("Bus door", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W / 2, -H, W, H, "$frame", shade=False)
    ox, oy, ow = -W / 2 + f, -H + T, W - 2 * f
    _outside(r, ox, oy, ow, -4, 0.52)
    r.rect(ox, oy, ow, -4 - oy, "none", r=2 if style == "rounded" else 0)
    r.circle(0, -H + T / 2, T * 0.27, "$go")
    r.part("leaves", [0.0, oy], parent="body", z=2)
    lw = ow / 2
    t = {"rounded": 6.5, "simple": 5.5, "professional": 4.0}[style]
    for s in (-1, 1):
        x = -lw if s < 0 else 0.0
        slab(r, style, x, oy, lw, -4 - oy, "$leaf", shade=False)
        gx, gy, gw = x + m, oy + m + 1, lw - 2 * m
        _outside(r, gx, gy, gw, -20, 0.6 if s < 0 else 0.35)
        r.rect(gx, gy, gw, -20 - gy, "none", r=4 if style == "rounded" else 0)
        if style != "rounded":
            r.poly([[gx + gw * 0.55, gy + 2], [gx + gw * 0.9, gy + 2], [gx + gw * 0.4, gy + 62], [gx + gw * 0.08, gy + 62]],
                   "#ffffff", opacity=0.4, stroke="none")
        _bar(r, style, s * m * 0.95, -H * 0.46, 52, True, "$rail", t)
    r.draw("open")
    for s in (-1, 1):
        x = ox if s < 0 else -ox - 15
        slab(r, style, x, oy, 15, -4 - oy, "$leaf", shade=False)
        r.rect(x + 4.5, oy + m, 6, -20 - oy - m, "$glass", stroke="none")
        _bar(r, style, s * (-ox - 15), -H * 0.46, 52, True, "$rail", t)
    r.draw(None)
    r.view("front", {})
    r.state("closed", {"leaves": 0})
    r.state("open", {"leaves": {"swap": "open"}})
    r.data["description"] = (f"{style.capitalize()} bus folding door seen from inside: two tall yellow glazed leaves with "
                             "grab bars in a grey frame, a green button over it; state open folds the leaves to the "
                             "sides. Room fixture: a wall or side wall slot, people walk through.")
    return r


if __name__ == "__main__":
    sys.exit(run("bus_door", build))
