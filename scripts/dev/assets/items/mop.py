#!/usr/bin/env python3
""""mop" in every style (rounded, simple, professional) from one shared structure (Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the clamp, pivot on the floor under the yarn) + head (the yarn strands on the floor, the
  working part) + handle (the stick) + puddle (state wet) + grip (drawing-less, two thirds up the stick);
- ``PROPS``: per style the stick, the clamp and the strands' ends on the floor;
- strands: rounded a few fat noodles, simple flat-ended tapered strips, professional many slim cords.

Leans like the broom: yarn at the lower left, stick up to the right, so the same moves fit both.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

import math  # noqa: E402

from outis_anim import Rig, bounds, even, ribbon, spline, thick  # noqa: E402

from _tool_kit import Frame, LINE_W, cli, dark, disc, face, hull, spindle  # noqa: E402

META = dict(id="mop", name="mop", group="objects", subgroup="household",
            tags=["mop", "mopping", "floor", "clean", "cleaning", "chores", "housework", "wash"],
            kind="object", template="object_rigid", drawn="side", main="yarn", tier=1,
            aliases=["floor mop", "string mop", "swab"])

SKELETON = {"body": (None, 0, "body"), "head": ("body", -1, None), "handle": ("body", -2, None),
            "puddle": ("body", -6, None), "grip": ("handle", 1, None)}
ANGLE = 50.0
REAL_LEN = 132.0

PROPS = {  # L stick top, T its thickness, C clamp (from, to, half width low / high), n strands, sw their width
    "rounded": {"L": 212, "T": 15, "C": (62, 88, 21, 15), "n": 5, "sw": 23, "x": (-46, 92), "root": 13},
    "simple": {"L": 216, "T": 12, "C": (62, 84, 20, 13), "n": 5, "sw": 25, "x": (-40, 88), "root": 14},
    "professional": {"L": 232, "T": 8, "C": (60, 78, 16, 9), "n": 9, "sw": 10.5, "x": (-44, 84), "root": 12},
}
COLOURS = {
    "rounded": {"yarn": "#eef1f5", "wet": "#a9cbe8", "clamp": "#3d8bff", "wood": "#f0b040", "water": "#bfe3ff",
                "line": "#2f3a48"},
    "simple": {"yarn": "#eef1f5", "wet": "#a9cbe8", "clamp": "#3d8bff", "wood": "#d9a05b", "water": "#bfe3ff",
               "line": "#4c5563"},
    "professional": {"yarn": "#e6e8ec", "wet": "#a5bfd6", "clamp": "#3a7cc4", "wood": "#b07a4a", "water": "#b5d5ea",
                     "line": "#3c434d"},
}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, J[pid], parent=parent, std=std, z=z)


def strands(r, style, P, F, slot, limp):
    """The yarn from the clamp's lower edge to the floor; ``limp`` (wet) hangs straighter and closer."""
    n, (x0, x1), sw = P["n"], P["x"], P["sw"]
    order = sorted(range(n), key=lambda i: -abs(i - (n - 1) / 2))
    for i in order:
        k = i / (n - 1)
        a = F.pt(P["C"][0] + 4, (k - 0.5) * 2 * P["root"])
        x = x0 + (x1 - x0) * k
        x = x + (a[0] - x) * (0.22 if limp else 0.0)
        fill = f"${slot}.shade" if i % 2 else f"${slot}"
        if style == "simple":
            foot = -9 if i % 2 else 0
            r.poly([[a[0] - sw * 0.28, a[1]], [a[0] + sw * 0.28, a[1]], [x + sw / 2, foot], [x - sw / 2, foot]], fill)
            continue
        up = (0.42 if limp else 0.72) * a[1]
        low = -sw / 2
        if style == "rounded":
            line = spline([a, [a[0] + (x - a[0]) * 0.55, up], [x, low]], per=6, closed=False)
            r.poly(even(thick(line, sw), 3), fill, smooth=True)
            continue
        flick = 7 if x > a[0] else -7
        line = spline([a, [a[0] + (x - a[0]) * 0.6, up], [x - flick * 0.4, low - 5], [x + flick, low * 0.9]], per=6,
                      closed=False)
        r.poly(ribbon(line, sw * 0.7, sw, tip=2), fill)


def draw(r, style, P, F, J):
    c0, c1, w0, w1 = P["C"]
    L, T = P["L"], P["T"]
    part(r, J, "body")
    clamp = spindle([(c0, w0), (c1, w1)])
    hull(r, style, F(clamp), "$clamp", 6)
    if style == "rounded":
        face(r, style, F([(c0 + 4, w0 * 0.3), (c1 - 4, w1 * 0.3), (c1 - 4, w1 - 4), (c0 + 4, w0 - 4)]), "$clamp.shade", 3)
    elif style == "simple":
        dark(r, F(spindle([(c0 + 1, w0 - 1), (c1 - 1, w1 - 1)])), F.pt(c0, 1), F.pt(c1, w1 * 0.4), "$clamp.shade")
    else:
        face(r, style, F([(c0 + 1, w0 * 0.35), (c1 - 1, w1 * 0.35), (c1 - 1, w1 - 0.8), (c0 + 1, w0 - 0.8)]),
             "$clamp.shade", 1)
        face(r, style, F([(c0 + 4, -w0 * 0.7), (c1 - 3, -w1 * 0.7), (c1 - 3, -w1 * 0.3), (c0 + 4, -w0 * 0.4)]),
             "$clamp.light", 1)
        hull(r, style, F(spindle([(c1, T * 0.8), (c1 + 14, T * 0.72)])), "$clamp", 2)
    part(r, J, "head")
    strands(r, style, P, F, "yarn", False)
    r.draw("wet")
    strands(r, style, P, F, "wet", True)
    r.draw()
    part(r, J, "handle")
    s0 = c0 + 8
    if style == "rounded":
        r.capsule(F.pt(s0), F.pt(L - T / 2), T / 2, fill="$wood")
        face(r, style, F([(c1 + 4, T * 0.1), (L - T, T * 0.1), (L - T, T / 2 - 1.5), (c1 + 4, T / 2 - 1.5)]),
             "$wood.shade", 1)
    elif style == "simple":
        hull(r, style, F([(s0, T / 2), (L, T * 0.4), (L, -T * 0.4), (s0, -T / 2)]), "$wood", 2)
        face(r, style, F([(c1, T * 0.1), (L - 1.5, T * 0.1), (L - 1.5, T * 0.4 - 1), (c1, T / 2 - 1)]), "$wood.shade", 0)
    else:
        hull(r, style, F(spindle([(s0, T / 2), (L - 3, T / 2), (L, T * 0.3)])), "$wood", 2)
        face(r, style, F([(c1 + 15, T * 0.12), (L - 17, T * 0.12), (L - 17, T / 2 - 0.6), (c1 + 15, T / 2 - 0.6)]),
             "$wood.shade", 0)
        face(r, style, F([(c1 + 24, -T * 0.3), (L - 60, -T * 0.3), (L - 60, -T * 0.08), (c1 + 24, -T * 0.08)]),
             "#ffffff", 0)
        hull(r, style, F(spindle([(L - 16, T / 2 + 0.8), (L - 1, T / 2 + 0.8), (L + 1, T * 0.3)])), "$clamp", 2)
    part(r, J, "puddle")
    r.draw("wet")
    cx = (P["x"][0] + P["x"][1]) / 2
    disc(r, style, cx - 6, -8, (P["x"][1] - P["x"][0]) * 0.68, 8, "$water", 12, stroke="none")
    r.draw()
    part(r, J, "grip")


LOOK = {"rounded": "a few fat noodle strands on a chunky stick", "simple": "flat-ended cut-card strips on a straight "
        "stick", "professional": "many slim cotton cords, a slim varnished stick with a hang cap"}


def build(style: str) -> Rig:
    P, F = PROPS[style], Frame(ANGLE)
    r = Rig("Mop", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    mid = P["C"][0]
    J = {"body": [round((P["x"][0] + P["x"][1]) / 2, 2), 0.0], "head": F.pt(mid), "handle": F.pt(P["C"][1]),
         "puddle": [0.0, 0.0], "grip": F.pt(P["L"] * 0.72)}
    draw(r, style, P, F, J)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    h = round(REAL_LEN * math.sin(math.radians(ANGLE)), 1)
    r.asset(style=style, size_cm={"h": h, "w": round(h * (x1 - x0) / (y1 - y0), 1), "d": 22}, **META)
    r.state("dry", {"head": {"swap": "plain"}, "puddle": {"swap": "plain"}})
    r.state("wet", {"head": {"swap": "wet"}, "puddle": {"swap": "wet"}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} mop leaning like the broom, yarn head on the floor at the lower "
                             f"left, stick up to the right: {LOOK[style]}; white yarn, blue clamp, wooden stick. Parts: "
                             "head = the yarn (the working end), handle = the stick, grip = where a hand holds it. "
                             "States dry, wet (blue-tinged limp yarn in a puddle). " + r.wear_text())
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
