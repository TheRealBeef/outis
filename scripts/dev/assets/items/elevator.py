#!/usr/bin/env python3
"""Elevator: a lift car on its own, front-on, hanging from its roof pulley (the wall fixture is lift_doors.py).
Real size 180 x 300 x 150 cm.

- ``SKELETON``: body (root = the car's shell and the cabin seen through the doorway), door_l / door_r (leaves that slide
  behind the front panels), front (the painted front with the doorway cut out), panel (floor indicator over the doors),
  arrow_up / arrow_down, sill, beam (steel beam across the roof), ropes, pulley (turns on its hub), deck (drawing-less
  spot on the cabin floor), hook (drawing-less spot at the rope ends).
- States: closed, open, up, down (doors shut, that arrow lit, the pulley turned).

    python scripts/dev/assets/items/elevator.py [--save] [--style <s>] [--out <folder>]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, clip, in_px, shade_split, soft  # noqa: E402
from _fixture import LINE_W, run  # noqa: E402

META = dict(id="elevator", name="elevator", group="objects", subgroup="household", emoji="1F6D7", kind="object",
            template="object_rigid", size_cm={"h": 300, "w": 180, "d": 150}, drawn="front", main="paint", tier=2,
            aliases=["lift", "lift car", "elevator car"],
            tags=["elevator", "lift", "lift car", "doors", "building", "hotel", "office", "up", "down"])
# part: (parent, std, z)
SKELETON = {"body": (None, "body", 0), "ropes": ("body", None, -3), "beam": ("body", None, -2),
            "pulley": ("beam", None, -1), "door_l": ("body", None, 1), "door_r": ("body", None, 1),
            "front": ("body", None, 2), "sill": ("body", None, 3), "panel": ("front", None, 3),
            "arrow_up": ("panel", None, 4), "arrow_down": ("panel", None, 4), "deck": ("body", None, 5),
            "hook": ("ropes", None, 5)}
# W, H: the car; ow, oh: doorway; sill: its height; beam: half width, height; hub: pulley centre above the roof, r: its
# radius; top: rope ends above the roof; pw, ph: indicator panel; a: arrow half width
PROPS = {
    "rounded": {"W": 132, "H": 160, "ow": 60, "oh": 116, "sill": 10, "beam": (40, 12), "hub": 25, "r": 16, "top": 57,
                "pw": 62, "ph": 24, "a": 8.5},
    "simple": {"W": 126, "H": 158, "ow": 62, "oh": 118, "sill": 9, "beam": (44, 11), "hub": 24, "r": 14, "top": 55,
               "pw": 58, "ph": 22, "a": 8.0},
    "professional": {"W": 122, "H": 156, "ow": 60, "oh": 124, "sill": 7, "beam": (46, 9), "hub": 21, "r": 11, "top": 52,
                     "pw": 44, "ph": 15, "a": 5.2},
}
COLOURS = {
    "rounded": {"paint": "#3d8bff", "metal": "#cdd8e4", "steel": "#8d9bb0", "cabin": "#ffd98a", "carpet": "#e8443a",
                "panel": "#3a4a66", "off": "#dbe8f7", "lit": "#ffd23f", "line": "#143468"},
    "simple": {"paint": "#3d8bff", "metal": "#c3cfdc", "steel": "#8794a6", "cabin": "#f5cf85", "carpet": "#e8443a",
               "panel": "#42506a", "off": "#d3e0ee", "lit": "#ffd23f", "line": "#1f4f99"},
    "professional": {"paint": "#3a7cc4", "metal": "#c4cad1", "steel": "#8b929b", "cabin": "#d9b98c",
                     "carpet": "#a8453c", "panel": "#3b4452", "off": "#c9d3dd", "lit": "#f0b040", "line": "#17324f"},
}


def cabin(r, style, P):
    """The inside through the doorway: back wall, side walls, ceiling light, hand rail, red floor."""
    x, w, y, h = -P["ow"] / 2, P["ow"], -P["sill"] - P["oh"], P["oh"]
    k, lid, fl, b = w * 0.17, h * 0.09, h * 0.12, -P["sill"]
    # tucked under the front panel all round
    r.rect(x - 2, y - 2, w + 4, h + 4, "$cabin", stroke="none")
    for a, c in ((x - 2, x + k), (x + w + 2, x + w - k)):
        r.poly([[a, y], [c, y + lid], [c, b - fl], [a, b]], "$cabin.shade", stroke="none")
    r.poly([[x - 2, y - 2], [x + w + 2, y - 2], [x + w - k, y + lid], [x + k, y + lid]], "$off", stroke="none")
    r.poly([[x - 2, b + 2], [x + k, b - fl], [x + w - k, b - fl], [x + w + 2, b + 2]], "$carpet", stroke="none")
    rail, t = b - h * 0.42, {"rounded": 6.5, "simple": 5.5, "professional": 3.4}[style]
    if style == "rounded":
        r.capsule([x + k + 5, rail], [x + w - k - 5, rail], t / 2, fill="$steel", stroke="none")
    else:
        r.rect(x + k + 2, rail - t / 2, w - 2 * k - 4, t, "$steel", stroke="none")
    if style == "professional":
        r.rect(x + k + 5, y + lid + 8, w - 2 * k - 10, h * 0.3, "$metal", stroke="none")
        r.poly([[x + k + 8, y + lid + 11], [x + k + 17, y + lid + 11], [x + k + 8, y + lid + 30]], "$metal.light",
               stroke="none")


def leaf(r, style, P, side):
    """One sliding door leaf; the right one carries the seal on x 0."""
    w, h, y = P["ow"] / 2, P["oh"], -P["sill"] - P["oh"]
    x = -w if side < 0 else 0.0
    r.rect(x - (2 if side < 0 else 0), y - 2, w + 2, h + 4, "$metal", stroke="none")
    if style == "rounded":
        r.rrect(x + 7, y + 11, w - 14, h * 0.42, 7, "$off", stroke="none")
        e = 5.6
    elif style == "simple":
        r.poly([[x + w, y + h * 0.5], [x + w, y + h], [x + w * 0.05, y + h]], "$metal.shade", stroke="none")
        e = 5.4
    else:
        r.poly([[x + 5, y + 7], [x + 12, y + 7], [x + 8, y + h * 0.55], [x + 5, y + h * 0.55]], "$metal.light",
               stroke="none")
        e = 2.6
    if side > 0:
        r.rect(-e / 2, y - 2, e, h + 4, "$steel", stroke="none")


def shell(style, P):
    W, H = P["W"], P["H"]
    if style == "rounded":
        return soft([[-W / 2, 0], [-W / 2, -H], [W / 2, -H], [W / 2, 0]], 20, count=96)
    c = 7 if style == "simple" else 2.5
    return [[-W / 2, 0], [-W / 2, -H + c], [-W / 2 + c, -H], [W / 2 - c, -H], [W / 2, -H + c], [W / 2, 0]]


def front(r, style, P):
    """The painted front with the doorway cut through it."""
    W, H, ow, oh, s = P["W"], P["H"], P["ow"], P["oh"], P["sill"]
    x, y = -ow / 2, -s - oh
    pts = shell(style, P)
    if style == "rounded":
        door = soft([[x, -s + 2], [x, y], [-x, y], [-x, -s + 2]], 9, count=180)
        r.poly(pts, "$paint", smooth=True, holes=[door])
        q = W / 2 - 13
        r.poly(clip(pts, [[q, -H - 5], [W / 2 + 5, -H - 5], [W / 2 + 5, 5], [q, 5]]), "$paint.shade", stroke="none")
        return
    door = [[x, -s + 1], [x, y], [-x, y], [-x, -s + 1]]
    r.poly(pts, "$paint", holes=[door])
    if style == "simple":
        side = [[-x, -s], [-x, y], [W / 2, y], [W / 2, -s]]
        _lit, dark = shade_split(side, (-x - 2, -s - oh * 0.3), (W / 2 + 2, y + oh * 0.28), least=4)
        if dark:
            r.poly([list(q) for q in dark], "$paint.shade", stroke="none")
        return
    r.poly([[W / 2 - 5, -s], [W / 2 - 5, -H + 6], [W / 2, -H + 2.5], [W / 2, -s]], "$paint.shade", stroke="none")
    # door casing and one gloss streak
    c = 3.4
    r.poly([[x - c, -s], [x - c, y - c], [-x + c, y - c], [-x + c, -s], [-x, -s], [-x, y], [x, y], [x, -s]], "$metal")
    r.poly([[-W / 2 + 5, -H + 7], [-W / 2 + 13, -H + 7], [-W / 2 + 9, -H * 0.42], [-W / 2 + 5, -H * 0.42]],
           "$paint.light", stroke="none")


def gear(r, style, P, J):
    """Ropes, roof beam with its bracket, pulley."""
    H, R, hub = P["H"], P["r"], -P["H"] - P["hub"]
    bw, bh = P["beam"]
    t = {"rounded": 6.5, "simple": 5.5, "professional": 3.0}[style]
    r.on("ropes")
    for s in (-1, 1):
        cx = s * (R - t / 2)
        if style == "rounded":
            r.capsule([cx, -H - P["top"] + t / 2], [cx, hub], t / 2, fill="$steel")
        else:
            r.rect(cx - t / 2, -H - P["top"], t, P["top"] - P["hub"], "$steel")
    r.on("beam")
    if style == "rounded":
        r.rrect(-bw, -H - bh, 2 * bw, bh + 8, 6, "$steel")
    else:
        r.rect(-bw, -H - bh, 2 * bw, bh + 3, "$steel")
        if style == "professional":
            r.rect(-bw + 1, -H - 3, 2 * bw - 2, 3, "$steel.shade", stroke="none")
    k = R * 0.62
    foot = -H - bh + 3
    if style == "rounded":
        r.capsule([0, hub], [0, foot], k, fill="$steel")
    else:
        r.poly([[-k, hub], [k, hub], [k * 1.5, foot], [-k * 1.5, foot]], "$steel")
    r.on("pulley")
    r.circle(0, hub, R, "$metal")
    if style == "professional":
        r.circle(0, hub, R - 3, "$metal.shade", stroke="none")
    # three spokes: the turn shows
    from math import cos, pi, sin
    q, sw = R - (4.5 if style != "professional" else 3.6), {"rounded": 6.0, "simple": 5.6, "professional": 2.6}[style]
    for i in range(3):
        a = -pi / 2 + i * 2 * pi / 3
        r.capsule([0, hub], [q * cos(a), hub + q * sin(a)], sw / 2, fill="$steel", stroke="none")


def arrow(r, style, P, at, up):
    """An indicator arrow: pale at rest, amber in the drawing "lit"."""
    a, (cx, cy) = P["a"], at
    s = 1 if up else -1
    pts = [[cx, cy - s * a * 0.9], [cx + a, cy + s * a * 0.8], [cx - a, cy + s * a * 0.8]]
    for name, fill in ((None, "$off"), ("lit", "$lit")):
        if name:
            r.draw(name)
        if style == "rounded":
            r.poly(soft(pts, 2.2, count=36), fill, smooth=True, stroke="none")
        else:
            r.poly(pts, fill, stroke="none")
    r.draw()


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, s, ow = P["W"], P["H"], P["sill"], P["ow"]
    hub = -H - P["hub"]
    py = -H + (H - s - P["oh"]) / 2 - (1.0 if style == "professional" else 0.0)
    ax = P["pw"] * 0.23
    J = {"body": (0, 0), "ropes": (0, hub), "beam": (0, -H), "pulley": (0, hub), "door_l": (0, -s), "door_r": (0, -s),
         "front": (0, 0), "sill": (0, 0), "panel": (0, py), "arrow_up": (-ax, py), "arrow_down": (ax, py),
         "deck": (0, -s), "hook": (0, -H - P["top"])}
    r = Rig("Elevator", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, (parent, std, z) in SKELETON.items():
        r.part(pid, [float(v) for v in J[pid]], parent=parent, std=std, z=z)
    gear(r, style, P, J)
    r.on("body")
    r.poly(shell(style, P), "$paint", smooth=style == "rounded")
    cabin(r, style, P)
    r.on("door_l")
    leaf(r, style, P, -1)
    r.on("door_r")
    leaf(r, style, P, 1)
    r.on("front")
    front(r, style, P)
    r.on("sill")
    if style == "rounded":
        r.rrect(-ow / 2 - 9, -s, ow + 18, s, 4.5, "$steel", stroke="none")
    else:
        r.rect(-W / 2, -s, W, s, "$steel")
    r.on("panel")
    pw, ph = P["pw"], P["ph"]
    r.rrect(-pw / 2, py - ph / 2, pw, ph, {"rounded": ph / 2, "simple": 3, "professional": 1.6}[style], "$panel",
            stroke="none")
    r.on("arrow_up")
    arrow(r, style, P, J["arrow_up"], True)
    r.on("arrow_down")
    arrow(r, style, P, J["arrow_down"], False)
    r.view("front", {})
    slide = ow / 2 - (3 if style == "rounded" else 2)
    for name, gap, lit, turn in (("closed", 0, None, 0), ("open", slide, None, 0), ("up", 0, "arrow_up", 120),
                                 ("down", 0, "arrow_down", -120)):
        r.state(name, {"door_l": {"x": in_px(-gap)}, "door_r": {"x": in_px(gap)}, "pulley": {"rotate": turn},
                       **{p: {"swap": "lit" if p == lit else "plain"} for p in ("arrow_up", "arrow_down")}})
    r.data["description"] = (
        f"{style.capitalize()} elevator (lift) car seen front-on: blue front, two silver sliding doors, an indicator "
        "with an up and a down arrow over them, a pulley and ropes on the roof. States: closed, open (doors slide "
        "behind the front; the cabin shows), up and down (doors shut, that arrow amber, the pulley turns). Move the "
        "whole car up or down for a ride. Someone standing in the open doorway: attach to part deck. Part hook is where "
        "the ropes end: run a line on from there to a taller shaft. The doorway set in a wall is lift_doors.")
    return r


if __name__ == "__main__":
    sys.exit(run("elevator", build))
