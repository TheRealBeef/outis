#!/usr/bin/env python3
"""Lift (elevator) doors in every style: a hotel lobby fixture for room sets (Manual/Agent/Guides/Making interiors; the kit:
scripts/dev/assets/items/_fixture.py). Real size 140 x 240 x 15 cm; a wall slot at the floor, people walk through.

    python scripts/dev/assets/items/lift_doors.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="lift_doors", name="lift doors", group="objects", subgroup="household",
            tags=["lift", "elevator", "lift doors", "elevator doors", "hotel", "lobby", "office", "hospital", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 240, "w": 140, "d": 15}, drawn="front", main="frame",
            tier=2, aliases=["elevator doors", "lift entrance"], shadow="none")
PROPS = {"rounded": {"W": 146, "H": 250, "t": 17, "hd": 34, "open": 0.1},
         "simple": {"W": 146, "H": 250, "t": 16, "hd": 34, "open": 0.12},
         "professional": {"W": 146, "H": 250, "t": 14, "hd": 32, "open": 0.12}}
COLOURS = {
    "rounded": {"metal": "#b8c6d6", "frame": "#ffd23f", "glass": "#bfe3ff", "glow": "#fff6d8", "cabin": "#f0b878", "carpet": "#e8443a", "panel": "#5a606b",
                "lit": "#ff9a3d", "line": "#2f3a4a"},
    "simple": {"metal": "#b3c0ce", "frame": "#f5c93a", "glass": "#bfe0f5", "glow": "#fff3cf", "cabin": "#e5b076", "carpet": "#d9483b", "panel": "#5a606b",
               "lit": "#ff9a3d", "line": "#46525f"},
    "professional": {"metal": "#aab4bf", "frame": "#c9a24a", "glass": "#a9c4d6", "glow": "#f6ecd0", "cabin": "#c99a68", "carpet": "#a8453c",
                     "panel": "#565b64", "lit": "#f0a040", "line": "#333b45"},
}


def _cabin(r, x, y, w):
    """What shows when the doors part: the cabin's back wall with a hand rail, the red floor."""
    h, k, lid, floor = -y, 24.0, 20.0, 30.0
    r.rect(x, y, w, h, "$cabin", stroke="none")
    r.poly([[x, y], [x + w, y], [x + w - k, y + lid], [x + k, y + lid]], "$cabin.light", stroke="none")
    r.poly([[x + w * 0.36, y + 5], [x + w * 0.64, y + 5], [x + w * 0.6, y + 14], [x + w * 0.4, y + 14]], "$glow", stroke="none")
    for a, b in ((x, x + k), (x + w, x + w - k)):
        r.poly([[a, y], [b, y + lid], [b, -floor], [a, 0]], "$cabin.shade", stroke="none")
    r.poly([[x, 0], [x + k, -floor], [x + w - k, -floor], [x + w, 0]], "$carpet", stroke="none")
    r.rect(x + k + 9, y + lid + 16, w - 2 * k - 18, h * 0.34, "$glass", stroke="none")
    r.poly([[x + k + 14, y + lid + 16 + h * 0.3], [x + k + 14, y + lid + 40], [x + k + 30, y + lid + 20],
            [x + k + 40, y + lid + 20]], "$glass.light", stroke="none")
    rail = -h * 0.36
    r.rect(x + k + 3, rail, w - 2 * k - 6, 6.6, "$metal", stroke="none")
    for a, b in ((x + 5, x + k - 3), (x + w - 5, x + w - k + 3)):
        r.poly([[a, rail + 7], [b, rail], [b, rail + 6.6], [a, rail + 14]], "$metal", stroke="none")


def _leaf(r, style, x, y, w, inner):
    """One sliding leaf (brushed metal), ``inner`` = the x of its closing edge."""
    h = -y
    r.rect(x, y, w, h, "$metal", r=2 if style == "rounded" else 0)
    if style == "rounded":
        r.rrect(x + 8, y + 12, w - 16, h - 26, 7, "$metal.light", stroke="none")
    elif style == "simple":
        r.poly([[x + w, y + h * 0.35], [x + w, y + h], [x + w * 0.1, y + h]], "$metal.shade", stroke="none")
    else:
        r.rect(x + 7, y + 8, w - 14, h - 18, "$metal", stroke="$metal.shade", stroke_width=1.4)
        r.poly([[x + 11, y + 14], [x + 20, y + 14], [x + 14, y + h * 0.6], [x + 11, y + h * 0.6]], "$metal.light", stroke="none")
    if inner > x:
        r.rect(inner - 6.5, y + 2, 6.5, h - 3, "$metal.shade", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, t, hd = P["W"], P["H"], P["t"], P["hd"]
    x0, ow, top = -W / 2 + t, W - 2 * t, -H + hd
    r = Rig("Lift doors", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    _cabin(r, x0, top, ow)
    r.part("door_l", [x0, 0.0], parent="body", z=1)
    _leaf(r, style, x0, top, ow / 2, 0.0)
    r.part("door_r", [x0 + ow, 0.0], parent="body", z=1)
    _leaf(r, style, 0.0, top, ow / 2, 0.0)
    r.part("frame", [0.0, -H], parent="body", z=2)
    slab(r, style, -W / 2, -H + hd - 4, t, H - hd + 4, "$frame", shade=False)
    slab(r, style, W / 2 - t, -H + hd - 4, t, H - hd + 4, "$frame", shade=False)
    slab(r, style, -W / 2, -H, W, hd, "$frame", shade=False)
    slab(r, style, -27, -H + 7, 54, hd - 14, "$panel", shade=False)
    cy = -H + hd / 2
    r.poly([[-18, cy + 5], [-11, cy - 6], [-4, cy + 5]], "$lit", stroke="none")
    r.rect(7, cy - 7, 7, 14, "$lit", stroke="none")
    bx, by = W / 2 - t / 2, -H * 0.44
    r.rect(bx - 5, by - 14, 10, 28, "$panel", r=3 if style == "rounded" else 1, stroke="none")
    r.circle(bx, by - 6, 3.6, "$lit", stroke="none")
    r.circle(bx, by + 6, 3.6, "$metal", stroke="none")
    r.view("front", {})
    r.state("closed", {"door_l": {"scale_x": 1}, "door_r": {"scale_x": 1}})
    r.state("open", {"door_l": {"scale_x": P["open"]}, "door_r": {"scale_x": P["open"]}})
    r.data["description"] = (f"{style.capitalize()} lift entrance seen front-on: two metal sliding doors in a brass "
                             "frame, a floor display with an up arrow over them, call buttons on the right jamb; "
                             "states closed and open (the cabin with a hand rail and a red floor shows). Room "
                             "fixture: a wall slot at floor level.")
    return r


if __name__ == "__main__":
    sys.exit(run("lift_doors", build))
