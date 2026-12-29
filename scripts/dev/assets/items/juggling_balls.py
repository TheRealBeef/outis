#!/usr/bin/env python3
""""juggling balls" (a set of three) in every style from one shared structure (Manual/Agent/Guides/Making assets).

- ``SKELETON``: set (root, drawing-less) + piece_1 .. piece_3 (the balls, side by side under it: a clip moves each on
  its own path) + shade_1 .. shade_3 (steady: the light stays top left) + body, grip (drawing-less: the palm under them);
- ``PROPS``: per style the radii and the panels' width.

Rest: two balls with the third on top, the way they lie and are held. The unit is one ball's width, so a clip's x / y
count in balls.
"""
from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, crescent, shade_split, spline  # noqa: E402

from _tool_kit import LINE_W, cli, facets, turned  # noqa: E402
from juggling_ball import panels  # noqa: E402

META = dict(id="juggling_balls", name="juggling balls", group="activities", subgroup="game",
            tags=["juggling balls", "juggling", "juggle", "juggler", "three balls", "cascade", "beanbag", "circus", "toy"],
            kind="object", template="object_rigid", drawn="side", main="ball_1", tier=2,
            aliases=["three juggling balls", "juggling set", "beanbag balls"])

PX_PER_CM = 7.5
UNIT = 90.0
TURNS = (24.0, -38.0, 82.0)

PROPS = {"rounded": {"rx": 45, "ry": 43.5, "lens": 0.34, "side": 0.76, "in": 4},
         "simple": {"rx": 45, "ry": 44, "n": 12, "lens": 0.36, "side": 0.68, "in": 2},
         "professional": {"rx": 44, "ry": 43.5, "lens": 0.34, "side": 0.8, "in": 1.2}}
COLOURS = {
    "rounded": {"ball_1": "#e8443a", "ball_2": "#3d8bff", "ball_3": "#ffd23f", "panel": "#fff3dc", "line": "#4a2a22"},
    "simple": {"ball_1": "#e8443a", "ball_2": "#3d8bff", "ball_3": "#ffd23f", "panel": "#fff3dc", "line": "#6b4636"},
    "professional": {"ball_1": "#c94a3f", "ball_2": "#3a7cc4", "ball_3": "#e2b843", "panel": "#f4ead6",
                     "line": "#40302a"},
}


def ball(r, style, P, k, c):
    """One ball: its mass and panels in a part of its own, the shade steady on it."""
    simple, rx, ry = style == "simple", P["rx"], P["ry"]
    r.part(f"piece_{k}", c, parent="set", z=k)
    if simple:
        r.poly([turned(q, c, TURNS[k - 1]) for q in facets(*c, rx, ry, P["n"])], f"$ball_{k}")
    else:
        r.ellipse(*c, rx, ry, f"$ball_{k}")
    for j, pts in enumerate(panels(P, simple)):
        pts = [turned((c[0] + x, c[1] + y), c, TURNS[k - 1]) for x, y in pts]
        if simple and j:
            x0, x1 = (P["side"] * rx, rx * 2) if j == 1 else (-rx * 2, -P["side"] * rx)
            window = [turned((c[0] + x, c[1] + y), c, TURNS[k - 1]) for x, y in
                      ((x0, -ry * 2), (x1, -ry * 2), (x1, ry * 2), (x0, ry * 2))]
            pts = clip([turned(q, c, TURNS[k - 1]) for q in facets(*c, rx - 2, ry - 2, P["n"])], window)
        r.poly(pts, "$panel", **({} if style == "professional" else {"stroke": "none"}))
    r.part(f"shade_{k}", c, parent=f"piece_{k}", z=k + 0.5, steady=True)
    if simple:
        inner = facets(*c, rx - 3.5, ry - 3.5, P["n"])
        _lit, low = shade_split(inner, (c[0] - rx * 0.5, c[1] + ry + 4), (c[0] + rx + 4, c[1] - ry * 0.45), least=6)
        r.poly(low, "#000000", stroke="none", opacity=0.16)
    else:
        e = 4 if style == "rounded" else 1.6
        r.poly(crescent(*c, rx - e, ry - e, -25, 115, 11), "#000000", smooth=True, stroke="none", opacity=0.16)
    if style == "professional":
        g = [(c[0] - rx * 0.72, c[1] - ry * 0.22), (c[0] - rx * 0.56, c[1] - ry * 0.54), (c[0] - rx * 0.3, c[1] - ry * 0.76),
             (c[0] - rx * 0.36, c[1] - ry * 0.62), (c[0] - rx * 0.54, c[1] - ry * 0.42)]
        r.poly(spline(g, per=5, closed=True), "#ffffff", stroke="none", opacity=0.75)


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Juggling balls", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.data["unit"] = UNIT
    rx, ry = P["rx"], P["ry"]
    top = -ry - math.sqrt((2 * ry) ** 2 - rx ** 2) - 1
    r.part("set", [0.0, -ry], z=0)
    r.part("body", [0.0, -ry], parent="set", std="body", z=0)
    for k, c in ((1, [-rx, -ry]), (2, [rx, -ry]), (3, [0.0, top])):
        ball(r, style, P, k, c)
    r.part("grip", [0.0, -6.0], parent="set", z=0)
    r.ground()
    r.asset(style=style, size_cm={"h": round((ry - top) / PX_PER_CM, 1), "w": round(4 * rx / PX_PER_CM, 1),
                                  "d": round(2 * rx / PX_PER_CM, 1)}, **META)
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} set of three juggling balls, red, blue and yellow with light panels, "
                             "12 cm each: at rest two with the third on top. Parts piece_1, piece_2, piece_3 = the balls "
                             "(each moves on its own: juggle throws them in a cascade). " + r.wear_text())
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
