#!/usr/bin/env python3
""""cooking pot" with a ladle in it, in every style from one shared structure (Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the front wall) + inside (the far rim and the hollow, behind) + food (soup, state full) +
  ladle (between the food and the front wall, pivot where it leans on the rim, so it can turn) > grip (drawing-less:
  the top of its handle); steam (emitter, state full); lugs (the side handles);
- ``PROPS``: per style the pot's box, the rim and the ladle;
- states empty, full, serving (full, the ladle lifted with soup in its bowl).
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

import math  # noqa: E402

from outis_anim import Rig, bounds, clip, in_px, spline, thick  # noqa: E402

from _tool_kit import Frame, LINE_W, cli, dark, disc, face, facets, hull  # noqa: E402

META = dict(id="cooking_pot", name="cooking pot", group="food_drink", subgroup="dishware",
            tags=["cooking pot", "pot", "saucepan", "stockpot", "ladle", "soup", "cook", "stir", "kitchen"],
            kind="object", template="object_rigid", drawn="side", main="pot", tier=1,
            aliases=["pot with ladle", "soup pot", "stockpot", "stock pot"])

SKELETON = {"body": (None, 0, "body"), "inside": ("body", -5, None), "food": ("body", -4, None),
            "ladle": ("body", -2, None), "grip": ("ladle", 1, None), "lugs": ("body", -6, None),
            "steam": ("body", 4, "prop")}
LEAN = 66.0
REAL_POT_W = 26.0
LIFT = 92.0

PROPS = {  # w half width, h height, ry the rim ellipse, L ladle above the rim, t its handle, b its bowl's radius
    "rounded": {"w": 78, "h": 88, "ry": 13, "rad": 24, "L": 104, "t": 11, "b": 19, "lug": 10},
    "simple": {"w": 78, "h": 86, "ry": 12, "rad": 4, "L": 104, "t": 10, "b": 19, "lug": 9},
    "professional": {"w": 76, "h": 82, "ry": 11, "rad": 16, "L": 112, "t": 5.5, "b": 17, "lug": 6.5},
}
COLOURS = {
    "rounded": {"pot": "#3d8bff", "hollow": "#23559f", "soup": "#ff9a2e", "carrot": "#e8443a", "herb": "#5cc46a",
                "steel": "#c9d3df", "steam": "#adb7c4", "line": "#143468"},
    "simple": {"pot": "#3d8bff", "hollow": "#23559f", "soup": "#ff9a2e", "carrot": "#e8443a", "herb": "#5cc46a",
               "steel": "#c3cdd9", "steam": "#adb7c4", "line": "#255399"},
    "professional": {"pot": "#3a7cc4", "hollow": "#234d7a", "soup": "#d9843a", "carrot": "#c94a3f", "herb": "#4e9a58",
                     "steel": "#bfc5cc", "steam": "#b5beca", "line": "#1b3a5e"},
}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    emit = {"preset": "steam", "copies": 3, "distance": 1.6} if pid == "steam" else None
    return r.part(pid, J[pid], parent=parent, std=std, z=z, emit=emit)


def rim(style, w, ry, y, low):
    """The lower (``low``) or upper half of the rim ellipse, left to right."""
    n = 6 if style == "simple" else 24
    s = 1 if low else -1
    return [(round(-w * math.cos(math.pi * i / n), 2), round(y + s * ry * math.sin(math.pi * i / n), 2))
            for i in range(n + 1)]


def wall(style, P, inset=0.0):
    """The front wall: the rim's near edge, the sides and the rounded floor."""
    w, h, ry, rad = P["w"] - inset, P["h"], P["ry"], P["rad"]
    top = rim(style, w, ry, -h + inset, True)
    n = 1 if style == "simple" else 8
    k = 12 if style == "simple" else rad
    a = [(w - k + k * math.cos(math.pi / 2 * i / n), -inset - k + k * math.sin(math.pi / 2 * i / n)) for i in range(n + 1)]
    return top + a + [(-x, y) for x, y in reversed(a)]


def draw_ladle(r, style, P, F, served):
    """Hook at the top, handle down through the rim (u 0), bowl at the bottom (u below 0)."""
    L, t, b = P["L"], P["t"], P["b"]
    down = -(P["h"] - 34)
    line = [(down, 0), (L - 10, 0), (L + 1, 4), (L + 3, 13), (L - 6, 17)]
    if style == "simple":
        r.poly(F(thick([(down, 0), (L, 0), (L, 17), (L - 9, 17)], t, join="mitre", cap="butt")), "$steel")
        face(r, style, F([(down, t * 0.1), (L - t / 2, t * 0.1), (L - t / 2, t / 2 - 1), (down, t / 2 - 1)]), "$steel.shade", 0)
    else:
        pts = [line[0], (L * 0.5, 0)] + spline(line[1:], per=6, closed=False)
        hull(r, style, F(thick(pts, t)), "$steel", 1.5)
        if style == "professional":
            face(r, style, F([(down, 0.6), (L - 12, 0.6), (L - 12, t / 2 - 0.5), (down, t / 2 - 0.5)]), "$steel.shade", 0)
    c = F.pt(down - 4)
    x, y = c
    if served:
        disc(r, style, x, y - 1, b * 0.9, b * 0.42, "$soup", 8)
    n = 5 if style == "simple" else 16
    cup = [(x + b * math.cos(math.pi * i / n), y + b * 0.95 * math.sin(math.pi * i / n)) for i in range(n + 1)]
    hull(r, style, cup, "$steel", 3)
    if style != "rounded":
        dark(r, [(x + (q[0] - x) * 0.93, y + (q[1] - y) * 0.93) for q in cup], (x - b * 0.1, y + b), (x + b, y - 4), "$steel.shade", 2)


def draw_food(r, style, P):
    w, ry, y = P["w"], P["ry"], -P["h"] + 2
    k = 0.9
    disc(r, style, 0, y, w * k, ry * 0.86, "$soup", 14, stroke="none")
    s = 6.5 if style != "professional" else 4.6
    for i, (u, v, slot) in enumerate(((-0.62, 0.1, "carrot"), (-0.36, -0.4, "herb"), (-0.12, 0.2, "carrot"), (0.14, -0.45, "herb"),
                                      (0.66, -0.1, "carrot"))):
        disc(r, style, w * u, y + ry * v, s, s * 0.6, f"${slot}", 6, stroke="none")


def draw(r, style, P, J):
    w, h, ry = P["w"], P["h"], P["ry"]
    part(r, J, "body")
    out = wall(style, P)
    hull(r, style, out, "$pot", 5)
    if style == "rounded":
        face(r, style, [(w * 0.62, -h + 26), (w - 6, -h + 20), (w - 6, -26), (w * 0.72, -9), (w * 0.45, -9)], "$pot.shade", 9)
    elif style == "simple":
        dark(r, wall(style, P, 1.5), (w * 0.05, 0), (w + 2, -h * 0.62), "$pot.shade", 5)
    else:
        low = clip(wall(style, P, 1.0), [(w * 0.62, 5), (w * 0.62, -h * 2), (w * 2, -h * 2), (w * 2, 5)])
        r.poly(low, "$pot.shade", stroke="none")
        face(r, style, [(-w + 8, -h + 20), (-w + 14, -h + 22), (-w + 14, -24), (-w + 8, -26)], "#ffffff", 2)
    e = 8 if style != "professional" else 5
    band = rim(style, w - 1, ry, -h + 1, True) + rim(style, w - 1, ry, -h + e, True)[::-1]
    face(r, style, band, "$pot.light" if style == "professional" else "$pot.shade", 2)
    part(r, J, "inside")
    ring = rim(style, w, ry, -h, False) + rim(style, w, ry, -h, True)[::-1][1:-1]
    hull(r, style, ring, "$pot", 3)
    k = 1 - (9 if style != "professional" else 5) / w
    face(r, style, [(x * k, -h + (y + h) * (0.72 if style != "professional" else 0.82)) for x, y in ring], "$hollow", 3)
    part(r, J, "food")
    r.draw("soup")
    draw_food(r, style, P)
    r.draw()
    F = Frame(LEAN, J["ladle"])
    part(r, J, "ladle")
    draw_ladle(r, style, P, F, False)
    r.draw("soup")
    draw_ladle(r, style, P, F, True)
    r.draw()
    part(r, J, "grip")
    part(r, J, "lugs")
    y, g = -h + 32, P["lug"]
    for s in (-1, 1):
        pts = [(s * (w - 6), y - 15), (s * (w + 20), y - 12), (s * (w + 20), y + 12), (s * (w - 6), y + 15)]
        if style != "simple":
            pts = spline(pts, per=5, closed=False)
        hull(r, style, thick(pts, g, join="mitre" if style == "simple" else "round", cap="butt"), "$pot.shade", 2)
    part(r, J, "steam")
    r.draw("puffs")
    sx, sy = J["steam"]
    for dx, dy, q in ((-26, 0, 8.5), (0, -9, 7), (22, 2, 7.5)):
        if style == "simple":
            r.poly(facets(sx + dx, sy + dy, q, q * 0.8, 7), "$steam", stroke="none")
        else:
            r.ellipse(sx + dx, sy + dy, q, q * 0.8, "$steam", stroke="none")
    r.draw()


LOOK = {"rounded": "a fat round-cornered pot", "simple": "a crisp cut-card pot with one chord shade",
        "professional": "a real-ratio enamel pot with a slim steel ladle and gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Cooking pot", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    h = P["h"]
    at = [P["w"] * 0.4, -h + 2.0]
    J = {"body": [0.0, 0.0], "inside": [0.0, -float(h)], "food": [0.0, -float(h)], "ladle": at,
         "grip": Frame(LEAN, at).pt(P["L"] * 0.8), "lugs": [0.0, -h + 32.0], "steam": [-P["w"] * 0.3, -h - P["ry"] - 16.0]}
    draw(r, style, P, J)
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_POT_W / (2 * P["w"])
    r.asset(style=style, size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 26}, **META)
    r.view("side", {})
    still = {"y": 0, "swap": "plain"}
    r.state("empty", {"food": {"swap": "plain"}, "ladle": still, "steam": {"swap": "plain"}})
    r.state("full", {"food": {"swap": "soup"}, "ladle": still, "steam": {"swap": "puffs"}})
    r.state("serving", {"food": {"swap": "soup"}, "ladle": {"y": in_px(-LIFT), "swap": "soup"}, "steam": {"swap": "puffs"}})
    r.data["description"] = (f"{style.capitalize()} blue cooking pot with two side handles and a steel ladle standing in "
                             f"it: {LOOK[style]}. States empty, full (orange soup with carrot and herbs, steaming), "
                             "serving (full, the ladle lifted with soup in it). Part ladle turns where it leans on the "
                             "rim; grip = the hand's place at the top of its handle.")
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
