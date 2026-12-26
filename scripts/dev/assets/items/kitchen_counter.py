#!/usr/bin/env python3
"""Kitchen counter (a base unit with a sink) in every style: the worked fixture for room sets
(Manual/Agent/Guides/Making interiors; the kit: scripts/dev/assets/items/_fixture.py).

- ``SKELETON``: body (root, on y 0: plinth, carcass, two doors, worktop with its top band, the sink in it) + tap
  (the mixer tap on the back edge; its own part so a scene can attach a splash or steam to it);
- ``PROPS``: proportions per style (width, height, worktop, overhang, plinth, top band, gaps);
- ``draw_<style>(r, J, P)``: that style's shapes from the kit;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/kitchen_counter.py              # check sheets python
    scripts/dev/assets/items/kitchen_counter.py --save       # write the packs whose self-check is clear

Drawn front-on (room fixtures face the camera from the back wall): the worktop's top shows as a thin band (the room's
eye level is above it). Real size 120 x 90 x 60 cm; items row room.place floor (the default): it stands in a
floor_back_* slot against the back wall.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, door, handle, plinth, poly, run, slab, top_band  # noqa: E402

META = dict(id="kitchen_counter", name="kitchen counter", group="objects", subgroup="household",
            tags=["kitchen counter", "counter", "worktop", "sink", "kitchen", "cupboard", "base unit", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 110, "w": 124, "d": 60}, drawn="front",
            main="cupboard", tier=2, aliases=["kitchen sink", "kitchen unit", "countertop"])

SKELETON = {"body": (None, 0, "body"), "tap": ("body", 2, None)}

PROPS = {
    "rounded": {"W": 150, "H": 116, "T": 13, "o": 5, "B": 9, "D": 16, "g": 5},
    "simple": {"W": 152, "H": 114, "T": 10, "o": 4, "B": 8, "D": 15, "g": 4},
    "professional": {"W": 156, "H": 117, "T": 7, "o": 3, "B": 8, "D": 14, "g": 3},
}

COLOURS = {
    "rounded": {"cupboard": "#fff3dc", "worktop": "#c98a4b", "metal": "#b8c2cc", "plinth": "#5a4636",
                "sink": "#9aa3ad", "line": "#3a2c22"},
    "simple": {"cupboard": "#f6f1e7", "worktop": "#c98a4b", "metal": "#b8c0c8", "plinth": "#6b5442",
               "sink": "#9aa3ad", "line": "#5a4a3c"},
    "professional": {"cupboard": "#f3f1ec", "worktop": "#a8784e", "metal": "#c9d0d7", "plinth": "#5d4a3e",
                     "sink": "#a7afb7", "line": "#3d3a36"},
}


def joints(P):
    return {"body": (0.0, 0.0), "tap": (P["W"] * 0.12, -P["H"] - P["D"] * 0.8)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def _body(r, style, P):
    W, H, T, o, B, D, g = (P[k] for k in ("W", "H", "T", "o", "B", "D", "g"))
    x0 = -W / 2
    plinth(r, style, x0, W, B)
    slab(r, style, x0, -H + T, W, H - T - B, "$cupboard.shade", shade=False)
    dw = (W - 3 * g) / 2
    for i, hinge in enumerate(("left", "right")):
        door(r, style, x0 + g + i * (dw + g), -H + T + g, dw, H - T - B - 2 * g, "$cupboard", hinge=hinge)
    top = top_band(r, style, x0 - o, -H, W + 2 * o, D, "$worktop")
    slab(r, style, x0 - o, -H, W + 2 * o, T, "$worktop", shade=style != "rounded")
    sx, sw = W * 0.12, W * 0.36
    sy, sd = -H - D * 0.2, D * 0.62
    k = sd * 0.6
    basin = [[sx - sw / 2, sy], [sx + sw / 2, sy], [sx + sw / 2 - k, sy - sd], [sx - sw / 2 + k, sy - sd]]
    poly(r, style, basin, "$sink", rad=3.0)
    if style == "professional":
        r.poly([[sx - sw / 2 + k, sy - sd], [sx + sw / 2 - k, sy - sd], [sx + sw / 2 - k * 1.3, sy - sd * 0.45],
                [sx - sw / 2 + k * 1.3, sy - sd * 0.45]], "$sink.shade", stroke="none")
    return top


def _tap(r, style, P):
    """A gooseneck mixer tap standing on the back edge, the spout over the sink."""
    W, H, D = P["W"], P["H"], P["D"]
    bx, by = W * 0.12, -H - D * 0.85
    t = {"rounded": 6.0, "simple": 5.0, "professional": 3.6}[style]
    rise = {"rounded": 26.0, "simple": 26.0, "professional": 28.0}[style]
    if style == "rounded":
        r.capsule([bx, by], [bx, by - rise], t / 2, fill="$metal")
        r.capsule([bx, by - rise], [bx + 12, by - rise + 2], t / 2, fill="$metal")
    else:
        r.rect(bx - t / 2, by - rise, t, rise, "$metal")
        r.poly([[bx - t / 2, by - rise], [bx + 13, by - rise + 1], [bx + 13, by - rise + 1 + t],
                [bx + t / 2, by - rise + t]], "$metal")
    handle(r, style, bx - 9, by - 6, 8, False, "$metal")


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Kitchen counter", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    part(r, J, "body")
    _body(r, style, P)
    part(r, J, "tap")
    _tap(r, style, P)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} kitchen counter seen front-on: a base unit with two cream "
                             "cupboard doors on a dark plinth, a wooden worktop (its top a thin band) with a steel "
                             "sink and a mixer tap. Room fixture: stands in a floor_back_* slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("kitchen_counter", build))
