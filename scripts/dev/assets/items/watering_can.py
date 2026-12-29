#!/usr/bin/env python3
""""watering can" in every style from one shared structure (Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, drawing-less, on the floor) > can (the tank, pivot at the grip, so it tips about the hand)
  > handle, spout > rose (the sprinkler head, the working part), grip (drawing-less); water (emitter, child of the
  root: the drops fall straight down however far the can is tipped);
- ``PROPS``: per style the tank, the handle's loop and the spout;
- states level, pouring (can tipped, drops under the rose).
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

import math  # noqa: E402

from outis_anim import Rig, bounds, clip, even, in_px, ribbon, spline, thick  # noqa: E402
from outis_anim import _shape_pts  # noqa: E402

from _tool_kit import LINE_W, cli, dark, disc, face, hull, turned  # noqa: E402

META = dict(id="watering_can", name="watering can", group="objects", subgroup="household",
            tags=["watering can", "water", "watering", "garden", "gardening", "plant", "pour", "sprinkle"],
            kind="object", template="object_rigid", drawn="side", main="can", tier=1,
            aliases=["garden can", "watering pot", "sprinkling can"])

SKELETON = {"body": (None, 0, "body"), "can": ("body", 0, None), "handle": ("can", -2, None),
            "spout": ("can", -1, None), "rose": ("spout", 1, None), "grip": ("can", 3, None),
            "water": ("body", -3, "prop")}
TILT = 34.0
REAL_H = 34.0

PROPS = {  # tw / bw tank half widths top / bottom, th its height, loop = handle points, sp = spout, rose (half, len)
    "rounded": {"tw": 46, "bw": 54, "th": 88, "hw": 14, "sp": [(34, -30), (72, -44), (98, -86), (112, -112)],
                "sw": (30, 15), "rose": (22, 20),
                "loop": [(30, -84), (26, -122), (-12, -144), (-58, -132), (-84, -92), (-78, -52), (-46, -34)]},
    "simple": {"tw": 46, "bw": 52, "th": 86, "hw": 12, "sp": [(38, -26), (74, -48), (112, -112)], "sw": (26, 13),
               "rose": (21, 18), "loop": [(28, -82), (18, -134), (-46, -134), (-84, -98), (-78, -48), (-44, -34)]},
    "professional": {"tw": 42, "bw": 45, "th": 84, "hw": 7.5, "sp": [(36, -16), (66, -40), (98, -88), (116, -118)],
                     "sw": (17, 7.5), "rose": (17, 17),
                     "loop": [(28, -82), (20, -122), (-14, -140), (-52, -128), (-76, -92), (-72, -52), (-40, -28)]},
}
COLOURS = {
    "rounded": {"can": "#5cc46a", "rose": "#ffd23f", "holes": "#8a6414", "inside": "#2c6b38", "water": "#58b4ff",
                "line": "#1f4a24"},
    "simple": {"can": "#5cc46a", "rose": "#ffd23f", "holes": "#8a6414", "inside": "#2c6b38", "water": "#58b4ff",
               "line": "#2f7a3a"},
    "professional": {"can": "#4e9a58", "rose": "#c9a24a", "holes": "#6b5220", "inside": "#2b5a33", "water": "#6aaede",
                     "line": "#22492a"},
}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    emit = {"preset": "rain", "copies": 4, "distance": 3.4, "period": 0.7} if pid == "water" else None
    return r.part(pid, J[pid], parent=parent, std=std, z=z, emit=emit)


def aim(P):
    """(end, unit along the spout's end, unit across it)."""
    a, b = P["sp"][-2], P["sp"][-1]
    d = math.dist(a, b)
    u = ((b[0] - a[0]) / d, (b[1] - a[1]) / d)
    return b, u, (-u[1], u[0])


def rose_pt(P, along, across):
    e, u, n = aim(P)
    return [e[0] + u[0] * along + n[0] * across, e[1] + u[1] * along + n[1] * across]


def tank(P, inset=0.0):
    t, b, h = P["tw"] - inset, P["bw"] - inset, P["th"]
    return [(-t, -h + inset), (t, -h + inset), (b, -inset), (-b, -inset)]


def draw(r, style, P, J):
    th, tw, bw = P["th"], P["tw"], P["bw"]
    part(r, J, "body")
    part(r, J, "can")
    hull(r, style, tank(P), "$can", 15)
    if style == "rounded":
        face(r, style, [(bw * 0.52, -8), (tw * 0.56, -th + 24), (tw - 5, -th + 24), (bw - 6, -8)], "$can.shade", 7)
        r.ellipse(-6, -th + 8, tw * 0.62, 5, "$inside", stroke="none")
    elif style == "simple":
        dark(r, tank(P, 1.5), (0, 2), (tw + 4, -th * 0.72), "$can.shade", 5)
        r.poly([[-tw + 8, -th + 3], [tw - 22, -th + 3], [tw - 28, -th + 11], [-tw + 13, -th + 11]], "$inside", stroke="none")
    else:
        dark(r, tank(P, 0.8), (bw * 0.45, 0), (tw * 0.5, -th), "$can.shade", 3)
        face(r, style, [(-tw + 6, -th + 16), (-tw + 12, -th + 16), (-bw + 14, -14), (-bw + 8, -14)], "#ffffff", 1)
        for y in (-th + 9, -11):
            face(r, style, [(-bw + 1, y - 2), (bw - 1, y - 2), (bw - 1, y + 1.4), (-bw + 1, y + 1.4)]
                 if y > -40 else [(-tw + 1, y - 2), (tw - 1, y - 2), (tw - 1, y + 1.4), (-tw + 1, y + 1.4)], "$can.shade", 0)
        r.poly(clip([[-tw * 0.95 + 1.9 * tw * i / 24, -th - 5 * math.sin(math.pi * i / 24)] for i in range(25)],
                    [(-99, -200), (99, -200), (99, 0), (-99, 0)]), "$inside")
    part(r, J, "handle")
    if style == "simple":
        r.poly(thick(P["loop"], P["hw"], join="mitre", cap="butt"), "$can.shade")
    else:
        r.poly(even(thick(spline(P["loop"], per=7, closed=False), P["hw"]), 3), "$can.shade" if style == "rounded" else
               "$can", smooth=True)
    part(r, J, "spout")
    line = P["sp"] if style == "simple" else spline(P["sp"], per=7, closed=False)
    r.poly(ribbon(line, *P["sw"]), "$can" if style != "simple" else "$can.shade", smooth=style != "simple")
    if style == "professional":
        cut = line[3:-3]
        r.poly(ribbon([(x + 2.4, y + 2.0) for x, y in cut], P["sw"][0] * 0.32, P["sw"][1] * 0.3), "$can.shade",
               stroke="none", smooth=True)
    part(r, J, "rose")
    half, ln = P["rose"]
    w1 = P["sw"][1] / 2 + 1.5
    cone = [rose_pt(P, -5, -w1), rose_pt(P, ln, -half), rose_pt(P, ln + 5, -half * 0.8), rose_pt(P, ln + 5, half * 0.8),
            rose_pt(P, ln, half), rose_pt(P, -5, w1)]
    hull(r, style, cone, "$rose", 5)
    if style != "rounded":
        r.poly([rose_pt(P, 0, w1 * 0.3), rose_pt(P, ln, half * 0.3), rose_pt(P, ln, half * 0.9), rose_pt(P, 0, w1 * 0.8)],
               "$rose.shade", stroke="none")
    n = 5 if style == "professional" else 3
    for i in range(n):
        k = (i / (n - 1) - 0.5) * 2
        x, y = rose_pt(P, ln - 0.5, k * half * 0.62)
        disc(r, style, x, y, *((3.6, 3.6) if style != "professional" else (1.6, 1.6)), "$holes", 6, stroke="none")
    part(r, J, "grip")
    part(r, J, "water")
    r.draw("drops")
    drops(r, style, P, J)
    r.draw()


def drops(r, style, P, J):
    """One row of drops under the tipped rose."""
    half, ln = P["rose"]
    n = 4 if style == "professional" else 3
    s = {"rounded": 5.2, "simple": 5.0, "professional": 3.4}[style]
    for i in range(n):
        k = (i / (n - 1) - 0.5) * 2
        x, y = turned(rose_pt(P, ln + 6, k * half * 0.72), J["grip"], TILT)
        y += s * 2.6 + (4 if i % 2 else 0)
        x += 2 + k * 2
        if style == "simple":
            r.poly([[x, y - s * 1.9], [x + s, y + s * 0.3], [x, y + s * 1.2], [x - s, y + s * 0.3]], "$water",
                   stroke="none")
        else:
            r.poly(spline([(x, y - s * 1.9), (x + s * 0.9, y), (x + s * 0.6, y + s), (x, y + s * 1.25), (x - s * 0.6, y + s),
                           (x - s * 0.9, y)], per=4, closed=True), "$water", stroke="none")


LOOK = {"rounded": "a fat soft tank with a chunky loop", "simple": "a cut-card tank with a straight-sided loop",
        "professional": "a slim banded metal can with a brass rose and gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Watering can", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    loop = P["loop"]
    if style == "simple":
        g = [(loop[1][0] + loop[2][0]) / 2 - 6, loop[1][1]]
    else:
        g = [round(v, 2) for v in min(spline(loop, per=7, closed=False), key=lambda q: abs(q[0] + 30) + (q[1] > -100) * 99)]
    J = {"body": [0.0, 0.0], "can": list(g), "grip": list(g), "handle": list(loop[0]), "spout": list(P["sp"][0]),
         "rose": list(P["sp"][-1]), "water": turned(rose_pt(P, P["rose"][1] + 5, 0), g, TILT)}
    draw(r, style, P, J)
    r.ground()
    J = {p["id"]: p["joint"] for p in r.data["parts"]}
    low = max(turned(q, J["grip"], TILT)[1] for p in r.data["parts"] if p["id"] != "water"
              for q in _shape_pts(p["shapes"]))
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), 1), "d": 16}, **META)
    r.view("side", {})
    r.state("level", {"body": {"y": 0}, "can": {"rotate": 0}, "water": {"swap": "plain"}})
    r.state("pouring", {"body": {"y": in_px(round(-low, 2))}, "can": {"rotate": TILT}, "water": {"swap": "drops", "delay": 0.7}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} green watering can, handle at the left, spout up to the right with a "
                             f"yellow rose: {LOOK[style]}. Parts: grip = the hand's place on top of the loop, spout, "
                             "rose = the sprinkler head (the working end), water = the drops. States level, pouring "
                             "(tipped about the grip, drops falling straight down from the rose). " + r.wear_text())
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
