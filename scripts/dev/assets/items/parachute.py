#!/usr/bin/env python3
"""Parachute in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the canopy, pivot at the rim's centre), lines (suspension lines, all meeting in one
  point over the harness), prop (the empty harness, pivot at that point: ``float`` swings it), wear (drawing-less,
  the middle of the harness: where a person's trunk goes);
- ``PROPS``: proportions per style (canopy radius / depth, gores, lines, harness);
- ``draw_<style>(r, J, P)``: that style's own shapes, open, streaming (lines slack) and landed;
- ``build(style)``: skeleton + drawing + metadata + view + states open / streaming / landed + colour variants.

    python scripts/dev/assets/items/parachute.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/parachute.py --style simple --save

Streaming: the canopy just pulled out, a narrow bundle; the state folds canopy and lines through edge-on
(scale_x -k), so its drawing is stored 1 / k too wide. Landed: canopy in a heap, harness lying beside it; the heap is
stored 1 / k too tall and squashed by the state, so the canopy sinks instead of popping.

Rig coords: y down, ground at y 0, x 0 under the canopy's centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, in_px, shade_split, soft, thick  # noqa: E402

META = dict(id="parachute", name="parachute", emoji="1FA82", group="travel_places", subgroup="transport-air",
            tags=["parachute", "skydive", "skydiving", "parachuting", "jump", "descent", "airdrop", "canopy", "air",
                  "sky", "landing", "fly"],
            kind="prop", template="object_rigid", drawn="side", main="canopy", tier=2,
            aliases=["chute", "skydiving parachute"])

# part: (parent, std, z)
SKELETON = {"body": (None, "body", 0), "lines": ("body", None, 1), "prop": ("body", "prop", 2)}

# H: height, R / D: canopy radius and depth, e: how far the rim opens towards the viewer, n: gores, sc: rim scallop,
# lw: line width, hh / hw: harness height and half width, k: streaming width, hs: heap height,
# fit: canopy width when worn, in trunk widths
PROPS = {
    "rounded": {"H": 186, "R": 82, "D": 74, "e": 5, "n": 5, "sc": 11, "lw": 5, "hh": 48, "hw": 20, "k": 0.24,
                "hs": 48, "fit": 6},
    "simple": {"H": 188, "R": 80, "D": 60, "e": 11, "n": 5, "sc": 9, "lw": 4.4, "hh": 44, "hw": 17, "k": 0.2,
               "hs": 44, "fit": 5},
    "professional": {"H": 192, "R": 80, "D": 56, "e": 11, "n": 7, "sc": 6, "lw": 2.3, "hh": 46, "hw": 19, "k": 0.17,
                     "hs": 38, "fit": 4.6},
}
SIZE = {"h": 720, "w": 610}
HEAP_X, LIE_X = -48, 50
NONE = {"stroke": "none"}


def part(r, J, pid):
    parent, std, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def joints(P):
    return {"body": (0, -P["H"] + P["D"]), "lines": (0, -P["hh"]), "prop": (0, -P["hh"])}


def dome(P, th, t):
    """Point on the canopy's near half: th round angle (0 right, 90 nearest, 180 left), t 0 apex .. 1 rim. Seen a
    little from below, so the near rim stands higher than the far one."""
    s = math.sin(t * math.pi / 2)
    return (P["R"] * s * math.cos(math.radians(th)),
            -P["H"] + P["D"] * (1 - math.cos(t * math.pi / 2)) - P["e"] * s * s * math.sin(math.radians(th)))


def ribs(P):
    """Rim angles of the seams, left to right."""
    return [180 - 180 * i / P["n"] for i in range(P["n"] + 1)]


def slot(i):
    return "panel" if i % 2 else "canopy"


def seam(P, th, steps, t0=0.0):
    """One seam from the apex to the rim."""
    return [dome(P, th, t0 + (1 - t0) * i / steps) for i in range(steps + 1)]


def rim(P, a0, a1, steps, rise):
    """The near rim between two seams (ends left out); rise > 0 arches up between the lines, < 0 hangs down."""
    out = []
    for j in range(1, steps):
        f = j / steps
        x, y = dome(P, a0 + (a1 - a0) * f, 1)
        out.append((x, y - rise * math.sin(math.pi * f)))
    return out


def gore(P, i, steps, edge, rise):
    a = ribs(P)
    return seam(P, a[i], steps) + rim(P, a[i], a[i + 1], edge, rise) + seam(P, a[i + 1], steps)[::-1][:-1]


def cords(r, J, P, tips, slotname="$cord", w=None):
    """Lines from the rim points to the one point over the harness."""
    end = (0, J["lines"][1] + 1)
    for q in tips:
        r.poly(thick([q, end], w or P["lw"], cap="butt"), slotname, **NONE)


# the canopy as a narrow bundle

def bundle(P, prof, steps=1):
    """(height share, half width) profile -> rows of (y, half width) stored 1 / k too wide."""
    y0, L = -P["H"], P["D"] + P["e"] + 6
    rows = [(y0 + L * s, w / P["k"]) for s, w in prof]
    if steps == 1:
        return rows
    out = []
    for i in range(len(rows) - 1):
        p0, p1, p2, p3 = rows[max(i - 1, 0)], rows[i], rows[i + 1], rows[min(i + 2, len(rows) - 1)]
        for j in range(steps):
            t = j / steps
            out.append(tuple(0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                                    + (3 * b - a - 3 * c + d) * t ** 3) for a, b, c, d in zip(p0, p1, p2, p3)))
    return out + [rows[-1]]


def stripe(rows, f0, f1):
    """The bundle between two shares of its half width (-1 .. 1)."""
    return [(w * f0, y) for y, w in rows] + [(w * f1, y) for y, w in reversed(rows)]


# the canopy in a heap (real shape: base on Y 0, up negative; stored 1 / kh too tall about the body's joint)

def heap(P, tops, crest, base, bow, steps, sag):
    """Panels of the heap, left to right. tops: the heap's upper edge as a function of x; crest / base: where each
    seam leaves the upper edge and meets the ground; bow: how far a seam bends; sag: hem lift between the seams."""
    def fold(i):
        x0, x1 = crest[i], base[i]
        y0 = tops(x0)
        return [(x0 + (x1 - x0) * t + bow * math.sin(math.pi * t) * (1 if x1 > x0 else -1), y0 * (1 - t))
                for t in (j / steps for j in range(steps + 1))]
    out = []
    for i in range(len(base) - 1):
        top = [(crest[i] + (crest[i + 1] - crest[i]) * j / steps, 0) for j in range(1, steps)]
        hem = [(base[i + 1] + (base[i] - base[i + 1]) * j / steps, -sag * math.sin(math.pi * j / steps))
               for j in range(1, steps)]
        out.append([(x, tops(x)) for x, _ in top] + fold(i + 1) + hem + fold(i)[::-1])
    return out


def merged(panels, n_top, n_fold):
    """The heap's outline from its panels: upper edges and hems, with the first and last fold."""
    up, hem = [], []
    for i, p in enumerate(panels):
        up += p[:n_top + 1]
        hem.append(p[n_top + n_fold:n_top + n_fold + n_top + 1])
    left = panels[0][-(n_fold - 1):]
    right = panels[-1][n_top:n_top + n_fold]
    return left + up + right[1:] + [q for h in reversed(hem) for q in h]


def tall(pts, jy, k):
    return [(round(x, 2), round(jy + y / k, 2)) for x, y in pts]


def heap_k(P):
    return round(P["hs"] / (P["D"] + 4), 4)


def slack(r, J, P, tops, w):
    """The lines hanging close together (streaming, landed), stored 1 / k too wide."""
    y1, y0 = J["lines"][1] + 1, J["body"][1] + P["e"] + 2
    r.draw("slack")
    for x in tops:
        r.poly([(x0 / P["k"], y) for x0, y in ((x - w / 2, y0), (x + w / 2, y0), (w / 2, y1), (-w / 2, y1))], "$cord",
               **NONE)
    r.draw()


def draw_rounded(r, J, P):
    a, n = ribs(P), P["n"]
    part(r, J, "body")
    hull = seam(P, 180, 14)[::-1] + seam(P, 0, 14)[1:]
    for i in reversed(range(n)):
        hull += rim(P, a[i + 1], a[i], 10, -P["sc"]) + ([dome(P, a[i], 1)] if i else [])
    r.poly(even(hull, 4), "$canopy", smooth=True)
    for i in range(n):
        if i % 2 or i == n - 1:
            r.poly(gore(P, i, 12, 10, -P["sc"] + 0.6), "$panel" if i % 2 else "$canopy.shade", **NONE)
    r.draw("streaming")
    rows = bundle(P, [(0, 3), (0.1, 12), (0.3, 19), (0.52, 17), (0.72, 19), (0.9, 13), (1, 7)], 5)
    r.poly(even(stripe(rows, -1, 1), 5), "$canopy", smooth=True)
    r.poly(stripe(rows, -0.52, 0.12), "$panel", **NONE)
    r.poly(stripe(rows, 0.62, 0.99), "$canopy.shade", **NONE)
    r.draw("landed")

    def tops(x):
        return -P["hs"] * max(0.0, 1 - (abs(x + 8) / 82) ** 2.6) ** 0.55 * (0.86 + 0.14 * math.cos((x + 14) / 15.5))
    ps = heap(P, tops, [-74, -42, -14, 18, 46, 66], [-78, -52, -20, 16, 50, 74], 4, 8, 4)
    k = heap_k(P)
    r.poly(even(tall(merged(ps, 7, 8), J["body"][1], k), 4), "$canopy", smooth=True)
    for i, p in enumerate(ps):
        if i % 2 or i == 4:
            r.poly(tall(p, J["body"][1], k), "$panel" if i % 2 else "$canopy.shade", **NONE)
    r.draw()
    part(r, J, "lines")
    cords(r, J, P, [dome(P, t, 1) for t in a[2:-2]] + [(-P["R"] + 4, dome(P, 180, 1)[1] + 2),
                                                      (P["R"] - 4, dome(P, 0, 1)[1] + 2)])
    slack(r, J, P, (-5, 5), 4)
    part(r, J, "prop")
    y, w = J["prop"][1], P["hw"]
    r.poly(even(soft([(0, y - 5), (w * 0.95, y + 15), (w * 0.8, y + 33), (-w * 0.8, y + 33), (-w * 0.95, y + 15)],
                     [5, 8, 8, 8, 8], count=40), 3), "$harness", smooth=True)
    for s in (-1, 1):
        r.ellipse(s * 9.5, -11, 9.5, 11, "$harness")
        r.capsule((s * 3, y + 6), (s * 10, y + 16), 3, 3, "$strap", **NONE)
        r.capsule((s * 6.5, -11), (s * 13, -11), 3, 3, "$strap", **NONE)
    r.rrect(-w * 0.66, y + 20, w * 1.32, 7, 3.5, "$strap", **NONE)


def draw_simple(r, J, P):
    a, n = ribs(P), P["n"]
    cut = ((-P["R"] * 0.2, J["body"][1] + 22), (P["R"] * 0.98, -P["H"] + 4))
    part(r, J, "body")
    top = seam(P, 180, 3)[::-1] + seam(P, 0, 3)[1:]
    jy = J["body"][1]
    far = [(P["R"] * math.cos(math.radians(t)), jy + P["e"] * math.sin(math.radians(t))) for t in (36, 72, 108, 144)]
    r.poly(top + far, "$canopy.shade")
    for i in range(n):
        lit, dark = shade_split(gore(P, i, 3, 2, P["sc"]), *cut, least=4)
        if lit:
            r.poly(lit, f"${slot(i)}", **NONE)
        if dark:
            r.poly(dark, f"${slot(i)}.shade", **NONE)
    r.draw("streaming")
    rows = bundle(P, [(0, 3), (0.22, 15), (0.5, 12), (0.76, 15), (1, 6)])
    r.poly(stripe(rows, -1, 1), "$canopy")
    r.poly(stripe(rows, -0.45, 0.2), "$panel", **NONE)
    r.poly(stripe(rows, 0.55, 1), "$canopy.shade", **NONE)
    r.draw("landed")
    pts = [(-78, 0), (-62, -24), (-40, -34), (-16, -P["hs"]), (14, -32), (34, -37), (58, -20), (76, 0)]

    def tops(x):
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if x0 <= x <= x1:
                return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
        return 0.0
    crest, base = [-62, -40, -16, 14, 34, 58], [-78, -50, -20, 18, 48, 76]
    ps = [[(crest[i], tops(crest[i])), (crest[i + 1], tops(crest[i + 1])), (base[i + 1], 0),
           ((base[i] + base[i + 1]) / 2, -5), (base[i], 0)] for i in range(5)]
    k = heap_k(P)
    outline = [(base[0], 0)] + [(x, tops(x)) for x in crest] + [(base[5], 0)]
    for i in reversed(range(5)):
        outline += [((base[i] + base[i + 1]) / 2, -5)] + ([(base[i], 0)] if i else [])
    r.poly(tall(outline, jy, k), "$canopy")
    for i, p in enumerate(ps):
        if i:
            r.poly(tall(p, jy, k), f"${slot(i)}" + (".shade" if i > 2 else ""), **NONE)
    r.draw()
    part(r, J, "lines")
    cords(r, J, P, [dome(P, t, 1) for t in a])
    slack(r, J, P, (-5.5, 0, 5.5), 2.8)
    part(r, J, "prop")
    y, w = J["prop"][1], P["hw"]
    r.poly([(-3, y - 3), (3, y - 3), (w, y + 14), (w * 0.82, y + 30), (w, -3), (w - 3, 0), (3, 0), (0, -8), (-3, 0),
            (-w + 3, 0), (-w, -3), (-w * 0.82, y + 30), (-w, y + 14)], "$harness")
    r.poly([(3, y + 1), (w, y + 14), (w * 0.82, y + 30), (w * 0.2, y + 30)], "$harness.shade", **NONE)
    for s in (-1, 1):
        r.poly([(s * 4.5, -9.5), (s * 13.5, -9.5), (s * 14, -4.5), (s * 4.5, -4.5)], "$strap", **NONE)
        r.poly(thick([(s * 2, y + 4), (s * 10, y + 15)], 5, cap="butt"), "$strap", **NONE)
    r.rect(-w * 0.8, y + 17, w * 1.6, 6, "$strap", **NONE)


def draw_professional(r, J, P):
    a, n = ribs(P), P["n"]
    jy, R, e = J["body"][1], P["R"], P["e"]
    part(r, J, "body")
    top = seam(P, 180, 16)[::-1] + seam(P, 0, 16)[1:]
    far, tips = [], [180 * i / n for i in range(n + 1)]
    for t0, t1 in zip(tips, tips[1:]):
        for j in range(8):
            t = t0 + (t1 - t0) * j / 8
            far.append((R * math.cos(math.radians(t)), jy + e * math.sin(math.radians(t))
                        - 3 * math.sin(math.pi * j / 8)))
    r.poly(top + far[1:], "$canopy.shade")
    for i in range(n):
        r.poly(gore(P, i, 14, 8, P["sc"]), f"${slot(i)}" + (".shade" if i >= n - 2 else ""))
    g0, g1 = seam(P, a[1] - 7, 12), seam(P, a[1] - 13, 12)
    r.poly(g0[5:10] + g1[5:10][::-1], "#ffffff", **NONE)
    r.poly([dome(P, 180 - 15 * i, 0.13) for i in range(13)] + [(0, -P["H"] - 2.5)], "$canopy")
    r.draw("streaming")
    rows = bundle(P, [(0, 2), (0.08, 7), (0.24, 11.5), (0.42, 9.5), (0.6, 12), (0.8, 9), (0.93, 6), (1, 3.4)], 5)
    r.poly(stripe(rows, -1, 1), "$canopy")
    r.poly(stripe(rows, -0.62, -0.2), "$panel")
    r.poly(stripe(rows, 0.2, 0.55), "$panel.shade")
    r.poly(stripe(rows, 0.55, 0.99), "$canopy.shade", **NONE)
    r.draw("landed")

    def tops(x):
        return (-P["hs"] * max(0.0, 1 - (abs(x + 10) / 84) ** 2) ** 0.7
                * (0.84 + 0.1 * math.cos((x + 10) / 11) + 0.06 * math.cos((x - 6) / 5.5)))
    ps = heap(P, tops, [-80, -58, -40, -18, 4, 26, 48, 68], [-84, -66, -46, -20, 8, 34, 56, 72], 3, 10, 2.5)
    k = heap_k(P)
    r.poly(tall(merged(ps, 9, 10), jy, k), "$canopy")
    for i, p in enumerate(ps):
        r.poly(tall(p, jy, k), f"${slot(i)}" + (".shade" if i >= n - 3 else ""))
    r.draw()
    part(r, J, "lines")
    cords(r, J, P, [(R * math.cos(math.radians(t)), jy + e * math.sin(math.radians(t))) for t in tips[2:-2]],
          "$cord.shade", P["lw"])
    cords(r, J, P, [dome(P, t, 1) for t in a])
    slack(r, J, P, (-5, -1.7, 1.7, 5), 1.7)
    part(r, J, "prop")
    y, w = J["prop"][1], P["hw"]
    for s in (-1, 1):                            # a leg loop each side, open in the middle
        loop = [(s * w * 0.12, -20), (s * w * 0.9, -20), (s * w * 1.02, -6), (s * w * 0.7, 0), (s * w * 0.3, 0),
                (s * w * 0.12, -5)]
        mid = [(s * w * 0.4, -20), (s * w * 0.68, -20), (s * w * 0.76, -7), (s * w * 0.62, -4.6), (s * w * 0.42, -4.6)]
        r.poly(fillet(loop, [0, 0, 6, 5, 4, 4], 5), "$harness", holes=[fillet(mid, [0, 0, 3, 2, 2], 4)])
    for s in (-1, 1):                            # risers
        r.poly(thick([(0, y + 1), (s * w * 0.55, y + 13)], 4.6), "$harness")
    vest = fillet([(-w * 0.72, y + 11), (w * 0.72, y + 11), (w * 0.9, -17), (-w * 0.9, -17)], [5, 5, 2, 2], 5)
    r.poly(vest, "$harness")
    r.poly([(w * 0.3, y + 11.6), (w * 0.6, y + 11.6), (w * 0.7, y + 14), (w * 0.84, -17.8), (w * 0.3, -17.8)],
           "$harness.shade", **NONE)
    r.rect(-w * 0.74, y + 17.5, w * 1.48, 4, "$strap", **NONE)
    r.rect(-4, y + 15.8, 8, 7.4, "$strap", r=1.5)
    r.circle(0, y, 3.4, "$strap")


COLOURS = {
    "rounded": {"canopy": "#f0483c", "panel": "#fff3dc", "panel_shade": "#ecd6b0", "cord": "#8a929e",
                "harness": "#3d8bff", "strap": "#ffd23f",
                "line": "#5a1410"},
    "simple": {"canopy": "#e8443a", "panel": "#fff3dc", "panel_shade": "#ecd6b0", "cord": "#8a929e",
                "harness": "#3d8bff", "strap": "#ffd23f",
               "line": "#8e2a22"},
    "professional": {"canopy": "#c94a3f", "panel": "#f8efdc", "panel_shade": "#dccba9", "cord": "#878e99",
                "harness": "#3a7cc4",
                     "strap": "#c4cad1", "line": "#521e19"},
}
VARIANTS = {
    "orange": {"rounded": ("#ff7a2e", "#5a2a10"), "simple": ("#ff9a2e", "#9a4a14"),
               "professional": ("#d9843a", "#56341a")},
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#23539c"),
             "professional": ("#3a7cc4", "#17324e")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f6e38"),
              "professional": ("#4e9a58", "#1f3e23")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a puffy toy dome with a lobed hem, fat lines and a chunky harness",
        "simple": "a cut-card dome of flat facets with a zigzag rim, its shaded inside showing, one straight shade cut",
        "professional": "a seven-gore dome seen a little from below with a scalloped rim, thin lines and a strap "
                        "harness"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Parachute", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.on("prop", "empty")                       # someone hangs there: no spare harness behind them
    r.on("body")
    r.view("side", {})
    jy, ly = J["body"][1], J["lines"][1]
    whole = {"swap": "plain", "x": 0, "y": 0, "scale_x": 1, "scale_y": 1}
    hang = {"x": 0, "y": 0, "rotate": 0}
    r.state("open", {"body": dict(whole), "lines": dict(whole, rotate=0), "prop": dict(hang)})
    r.state("streaming", {"body": dict(whole, swap="streaming", scale_x=-P["k"]),
                          "lines": dict(whole, swap="slack", scale_x=-P["k"], rotate=0), "prop": dict(hang)})
    x, y = in_px(LIE_X - HEAP_X), in_px(jy - ly - P["hw"] - 1)    # harness and lines keep their one point
    r.state("landed", {"body": dict(whole, swap="landed", x=in_px(HEAP_X), y=in_px(-jy), scale_y=heap_k(P)),
                       "lines": dict(whole, swap="slack", x=x, y=y, rotate=-92, scale_x=-P["k"],
                                     scale_y=round(48 / (ly - jy), 3)),
                       "prop": {"x": x, "y": y, "rotate": -90}})
    r.variant("colour", "red", colours={k: COLOURS[style][k] for k in ("canopy", "line")})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"canopy": fill, "line": ink})
    r.variant("harness", "none", swaps={"prop": "empty"})
    r.wear("spine", "centre", fit=P["fit"], behind=True, spot=(0, ly + P["hh"] * 0.5))
    r.data["description"] = (
        f"{style.capitalize()} red and cream parachute with an empty harness: {LOOK[style]}. States open, streaming "
        "(just pulled out, a narrow bundle) and landed (the canopy in a heap, the harness lying beside it). To let "
        'it carry a person, give the parachute variant {"harness": "none"} and the person attach {"to": '
        '"<parachute>", "part": "wear", "point": "joint", "self": "spine"} and move the parachute. Colour red, orange, '
        'blue or green; harness none leaves the empty harness out. ' + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I4", "parachute"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"parachute-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
