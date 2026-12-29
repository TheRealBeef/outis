#!/usr/bin/env python3
""""empty nest" (a small bird's nest) in every style from one shared structure (Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the woven front wall) + hollow (the far rim and the lined cup, behind) + eggs (state eggs)
  + twigs (loose ends sticking out, behind) + seat (drawing-less: where a bird settles, low in the cup);
- ``PROPS``: per style the bowl's box and the twigs;
- states empty, eggs, brooding (front wall only: for a bird drawn just behind the nest, so it sits IN it).
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

import math  # noqa: E402

from outis_anim import Rig, bounds, clip, crescent, ribbon, spline  # noqa: E402

from _tool_kit import LINE_W, cli, dark, facets, hull  # noqa: E402

META = dict(id="empty_nest", name="empty nest", emoji="1FAB9", group="animals_nature", subgroup="plant-other",
            tags=["nest", "bird's nest", "bird", "twigs", "eggs", "home", "tree", "spring", "brood"], kind="prop",
            template="object_rigid", drawn="side", main="straw", tier=1,
            aliases=["nest", "bird's nest", "birds nest", "bird nest"])

SKELETON = {"body": (None, 0, "body"), "hollow": ("body", -2, None), "eggs": ("body", -1, None),
            "twigs": ("body", -4, None), "seat": ("body", 1, None)}
REAL_W = 20.0

PROPS = {  # w half width, h height, ry the rim, n weave strips, tw twig width
    "rounded": {"w": 92, "h": 74, "ry": 15, "foot": 0.34, "tw": 9, "n": 3, "tilt": 9},
    "simple": {"w": 92, "h": 72, "ry": 14, "foot": 0.4, "tw": 8, "n": 3, "tilt": 9},
    "professional": {"w": 92, "h": 68, "ry": 14, "foot": 0.34, "tw": 3.6, "n": 7, "tilt": 6},
}
COLOURS = {
    "rounded": {"straw": "#c98a4b", "twig": "#e0ab62", "deep": "#6e4322", "egg": "#8fd3ff", "line": "#4f2f12"},
    "simple": {"straw": "#c98a4b", "twig": "#e0ab62", "deep": "#6e4322", "egg": "#8fd3ff", "line": "#7a5024"},
    "professional": {"straw": "#a87a4c", "twig": "#c79f6b", "deep": "#573a22", "egg": "#a8d3e2", "line": "#46301b"},
}
TWIGS = ((-0.86, -0.92, -156), (-0.95, -0.62, 172), (0.88, -0.94, -28), (0.97, -0.6, 8), (-0.76, -0.24, 158), (0.78, -0.24, 20))


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, J[pid], parent=parent, std=std, z=z)


def rim(style, w, ry, y, low):
    n = 6 if style == "simple" else 24
    s = 1 if low else -1
    return [(round(-w * math.cos(math.pi * i / n), 2), round(y + s * ry * math.sin(math.pi * i / n), 2))
            for i in range(n + 1)]


def bowl(style, P):
    w, h, f = P["w"], P["h"], P["foot"] * P["w"]
    right = [(w, -h), (w * 0.97, -h * 0.6), (w * 0.78, -h * 0.2), (f, 0)]
    if style != "simple":
        right = spline(right, per=7, closed=False)
    return rim(style, w, P["ry"], -h, True)[1:-1] + right + [(-x, y) for x, y in reversed(right)]


def weave(r, style, P, out):
    """Straws laid across the wall, light and dark, kept inside it."""
    w, h = P["w"], P["h"]
    k = 0.93
    inner = [(x * k, -h * 0.44 + (y + h * 0.44) * k) for x, y in out]
    left = [q for q in inner if q[0] <= 0]
    lim = max(-q[0] for q in left)
    n = P["n"]
    for i in range(n):
        y = -h * (0.66 - 0.5 * i / max(1, n - 1))
        half = min(lim, w * (0.9 - 0.36 * i / max(1, n - 1)))
        sag = P["ry"] * (0.95 - 0.3 * i / max(1, n - 1))
        for a, b in (((-0.92, -0.1), (0.16, 0.8)) if i % 2 else ((-0.66, 0.24), (0.46, 0.9))):
            slot = "$twig" if (i + (a > 0)) % 2 == 0 else "$straw.shade"
            line = [(half * (a + (b - a) * t / 8), y + sag * (1 - (a + (b - a) * t / 8) ** 2) + (P["tilt"] if i % 2 else -P["tilt"]) * (t / 8 - 0.5))
                    for t in range(9)]
            t = P["tw"] * (0.72 if style != "professional" else 0.95)
            if style == "simple":
                line = line[::4]
            r.poly(ribbon(line, t, t * 0.8, tip=0 if style == "simple" else 1), slot, stroke="none")


def draw(r, style, P, J):
    w, h, ry = P["w"], P["h"], P["ry"]
    part(r, J, "body")
    out = bowl(style, P)
    hull(r, style, out, "$straw", 5)
    if style == "rounded":
        r.poly(crescent(0, -h * 0.98, w * 0.9, h * 0.9, 18, 88, 13), "$straw.shade", stroke="none", smooth=True)
    elif style == "simple":
        dark(r, [(x * 0.975, y * 0.985 - 0.6) for x, y in out], (w * 0.1, 2), (w, -h * 0.72), "$straw.shade", 5)
    else:
        low = clip(crescent(0, -h * 0.98, w * 0.93, h * 0.94, 8, 100, 13), [(-w, 0), (-w, -h), (w, -h), (w, 0)])
        r.poly(low, "$straw.shade", stroke="none")
    weave(r, style, P, out)
    part(r, J, "hollow")
    ring = rim(style, w, ry, -h, False) + rim(style, w, ry, -h, True)[::-1][1:-1]
    hull(r, style, ring, "$straw", 3)
    k = 0.86
    hull(r, style, [(x * k, -h + (y + h) * 0.72) for x, y in ring], "$deep", 3, stroke="none")
    r.draw("gone")
    r.draw()
    part(r, J, "eggs")
    r.draw("eggs")
    s = 1.0 if style != "professional" else 0.88
    back = "$egg.shade"  # the middle one lies behind
    for x, y, a in ((1, -h - 13, 0), (-25, -h - 5, -8), (27, -h - 5, 8)):
        if style == "simple":
            r.poly(facets(x, y, 19, 21, 10), back if a == 0 else "$egg")
            if a:
                dark(r, facets(x, y, 17.5, 19.5, 10), (x - 4, y + 24), (x + 22, y - 10), "$egg.shade", 3)
        else:
            r.ellipse(x, y, 19 * s, 23 * s, back if a == 0 else "$egg", rotate=a)
            if style == "professional" and a:
                r.poly(crescent(x, y, 15.2, 18.6, -30, 60, 5), "$egg.shade", stroke="none", smooth=True)
                r.ellipse(x - 6, y - 9, 2.4, 5, "#ffffff", rotate=24, stroke="none")
    r.draw()
    part(r, J, "twigs")
    ends = TWIGS if style != "professional" else TWIGS + ((-0.7, -0.35, 176), (0.76, -0.36, -4), (-0.72, -1.02, -128), (0.68, -1.0, -46))
    for u, v, a in ends:
        x, y = w * u, h * v
        n = 30 if style != "professional" else 26
        dx, dy = math.cos(math.radians(a)), math.sin(math.radians(a))
        p, q = [x - dx * 16, y - dy * 16], [x + dx * n * 0.78, y + dy * n * 0.78]
        t = P["tw"]
        if style == "rounded":
            r.capsule(p, q, t / 2, fill="$twig")
        else:
            r.poly(ribbon([p, q], t, t * 0.7), "$twig")
    part(r, J, "seat")


LOOK = {"rounded": "a soft fat bowl with a few thick straws", "simple": "a faceted bowl with straight-cut straws",
        "professional": "a finely woven cup with many thin twigs"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Empty nest", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    h = P["h"]
    draw(r, style, P, {"body": [0.0, 0.0], "hollow": [0.0, -float(h)], "eggs": [0.0, -float(h)],
                       "twigs": [0.0, -h / 2], "seat": [0.0, round(-h * 0.2, 1)]})
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": round(REAL_W * (y1 - y0) / (x1 - x0), 1), "w": REAL_W, "d": 17}, **META)
    r.view("side", {})
    r.state("empty", {"hollow": {"swap": "plain"}, "eggs": {"swap": "plain"}})
    r.state("eggs", {"hollow": {"swap": "plain"}, "eggs": {"swap": "eggs"}})
    r.state("brooding", {"hollow": {"swap": "gone"}, "eggs": {"swap": "plain"}})
    r.data["description"] = (f"{style.capitalize()} bird's nest, {REAL_W:g} cm wide, fits a small bird (bird, "
                             f"baby_chick): {LOOK[style]}. States empty, eggs (three blue eggs), brooding (front wall "
                             "only: attach the bird to part seat, drawn behind the nest, and it sits in it).")
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
