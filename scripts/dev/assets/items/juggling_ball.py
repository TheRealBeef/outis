#!/usr/bin/env python3
""""juggling ball" (a beanbag ball) in every style from one shared structure (Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the ball) + panels (its light cloth panels) + shade (steady: the light stays top left);
- ``PROPS``: per style the radii and the panels' width;
- variant colour: red, blue, green, yellow, purple, so three in the air can differ.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

import math  # noqa: E402

from outis_anim import Rig, clip, crescent, shade_split, spline  # noqa: E402

from _tool_kit import LINE_W, cli, facets, turned  # noqa: E402

META = dict(id="juggling_ball", name="juggling ball", group="activities", subgroup="game",
            tags=["juggling ball", "juggling", "juggle", "juggler", "ball", "beanbag", "circus", "toy"],
            kind="object", template="object_rigid", drawn="side", main="ball", tier=2, size_cm={"h": 7, "w": 7},
            aliases=["juggling balls", "beanbag ball", "bean bag ball"])

SKELETON = {"body": (None, 0, None), "panels": ("body", 1, None), "shade": ("body", 2, True)}
TURN = 24.0

PROPS = {"rounded": {"rx": 63, "ry": 60, "lens": 0.34, "side": 0.76, "in": 5},
         "simple": {"rx": 62, "ry": 60, "n": 12, "lens": 0.36, "side": 0.68, "in": 2},
         "professional": {"rx": 62, "ry": 60.5, "lens": 0.34, "side": 0.8, "in": 1.2}}
COLOURS = {
    "rounded": {"ball": "#e8443a", "panel": "#fff3dc", "line": "#5a1410"},
    "simple": {"ball": "#e8443a", "panel": "#fff3dc", "line": "#8c2a22"},
    "professional": {"ball": "#c94a3f", "panel": "#f4ead6", "line": "#511e19"},
}
VARIANTS = {"red": {}, "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#255399"),
                                "professional": ("#3a7cc4", "#1b3a5e")},
            "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f7a3a"),
                      "professional": ("#4e9a58", "#22492a")},
            "yellow": {"rounded": ("#ffd23f", "#5a4310"), "simple": ("#ffd23f", "#8a6a14"),
                       "professional": ("#e2b843", "#5a4416")},
            "purple": {"rounded": ("#9b6bff", "#35206a"), "simple": ("#9b6bff", "#553a96"),
                       "professional": ("#7d62b8", "#33274f")}}


def panels(P, simple):
    """The middle panel and the two rim panels, between seams that run from pole to pole."""
    rx, ry = P["rx"] - P["in"], P["ry"] - P["in"]
    arc = [90 - 180 * i / (4 if simple else 16) for i in range((4 if simple else 16) + 1)]

    def seam(k):
        return [(rx * k * math.cos(math.radians(a)), -ry * math.sin(math.radians(a))) for a in arc]
    a, b, c, d = seam(-P["lens"]), seam(P["lens"]), seam(P["side"]), seam(1.0)
    mid = a + b[::-1]
    return [mid[:-1], c + d[::-1][1:-1], [(-x, y) for x, y in c + d[::-1][1:-1]]]


def draw(r, style, P, c):
    simple = style == "simple"
    rx, ry = P["rx"], P["ry"]
    r.part("body", c, std="body", z=0)
    if simple:
        r.poly(facets(*c, rx, ry, P["n"]), "$ball")
    else:
        r.ellipse(*c, rx, ry, "$ball")
    r.part("panels", c, parent="body", z=1)
    for k, pts in enumerate(panels(P, simple)):
        pts = [turned((c[0] + x, c[1] + y), c, TURN) for x, y in pts]
        if simple and k:  # a straight cut across the rim's facets
            x0, x1 = (P["side"] * rx, rx * 2) if k == 1 else (-rx * 2, -P["side"] * rx)
            window = [turned((c[0] + x, c[1] + y), c, TURN) for x, y in
                      ((x0, -ry * 2), (x1, -ry * 2), (x1, ry * 2), (x0, ry * 2))]
            pts = clip(facets(*c, rx - 2, ry - 2, P["n"]), window)
        r.poly(pts, "$panel", **({} if style == "professional" else {"stroke": "none"}))
    r.part("shade", c, parent="body", z=2, steady=True)
    if simple:
        inner = facets(*c, rx - 1.5, ry - 1.5, P["n"])
        _lit, low = shade_split(inner, (c[0] - rx * 0.5, c[1] + ry + 4), (c[0] + rx + 4, c[1] - ry * 0.45), least=6)
        r.poly(low, "#000000", stroke="none", opacity=0.16)
    else:
        e = 5 if style == "rounded" else 1.6
        r.poly(crescent(*c, rx - e, ry - e, -25, 115, 15), "#000000", smooth=True, stroke="none", opacity=0.16)
    if style == "professional":
        g = [(c[0] - rx * 0.72, c[1] - ry * 0.22), (c[0] - rx * 0.56, c[1] - ry * 0.54), (c[0] - rx * 0.3, c[1] - ry * 0.76),
             (c[0] - rx * 0.36, c[1] - ry * 0.62), (c[0] - rx * 0.54, c[1] - ry * 0.42)]
        r.poly(spline(g, per=5, closed=True), "#ffffff", stroke="none", opacity=0.75)


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Juggling ball", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    draw(r, style, P, [0.0, -P["ry"]])
    r.ground()
    r.asset(style=style, **META)
    for name, tones in VARIANTS.items():
        ball, line = tones.get(style, (COLOURS[style]["ball"], COLOURS[style]["line"]))
        r.variant("colour", name, colours={"ball": ball, "line": line})
    look = {"rounded": "a soft fat ball with one light panel", "simple": "a faceted ball with straight-cut panels",
            "professional": "a sewn ball with three light panels and a gloss streak"}[style]
    r.data["description"] = (f"{style.capitalize()} juggling beanbag ball, 7 cm, fits a hand: {look}; variant colour "
                             "red, blue, green, yellow, purple (use three). Bounces, rolls and spins; hold it by its "
                             "middle (attach to hand_r, point centre).")
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
