#!/usr/bin/env python3
""""oyster" (emoji 1F9AA) in every style (rounded, simple, professional) from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the lower valve, a cup with the pearly inside) + pearl + rim (the upper valve's
  edge on the hinge line, for the edge-on frames) + half (the open upper valve standing behind, inside showing,
  folds) + lid (std lid: the closed upper valve, folds) + hinge_side / valve_side (the upper valve as the side view
  shows it, on the side-view hinge), the same in every style;
- ``PROPS``: proportions per style (rim oval, cup depth, open valve, pearl, side profile);
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + views + states (open, closed).

    python scripts/dev/assets/items/oyster.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/oyster.py --style simple --save

Drawn three-quarter: the oyster lies on its cupped lower valve, hinge at the back; at rest (the emoji's look) the
upper valve stands open behind, its pearly inside facing the viewer, a pearl in the cup. Back-hinged fold like a
laptop / book: ``half`` (open valve, z below the body) and ``lid`` (closed valve, z above, hinge_fold) fold
through edge-on together; ``rim`` (a slab on the hinge line) keeps the edge-on frames from a hairline. The side
view turns the upper valve about its own pivot (``hinge_side``): open = lifted about 55 degrees, closed = shut on
the cup. A rigid creature: no face, no gait (an oyster does not move about); it opens and closes.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, crescent, even, hinge_fold, shade_split  # noqa: E402,F401

META = dict(id="oyster", name="oyster", emoji="1F9AA", group="animals_nature", subgroup="animal-marine",
            tags=["oyster", "shellfish", "mollusc", "bivalve", "pearl", "shell", "sea", "ocean", "seafood", "nature"],
            kind="creature", template="object_hinged", size_cm={"h": 8}, drawn="three_quarter", main="shell",
            tier=2, aliases=["pearl oyster", "open oyster", "clam", "shellfish"])

SKELETON = {"body": (None, 0, "body"), "rim": ("body", -2, None), "half": ("body", -1, None),
            "pearl": ("body", 1, None), "lid": ("body", 2, "lid"), "hinge_side": ("body", 3, None),
            "valve_side": ("hinge_side", 3, None), "head": ("body", 4, "head"), "eye_r": ("head", 5, "eye_r"),
            "mouth": ("head", 6, "mouth")}

PROPS = {
    "rounded": {"cx": 0, "cy": -56, "rx": 88, "ry": 26, "dep": 56, "hx": -6, "lrx": 80, "lry": 50, "tilt": -10,
                "lox": -12, "pr": 15, "pxy": (14, 0), "dome": 16, "wob": 0.035, "lobes": 7,
                "L": 176, "T": 44, "vt": 30, "ang": 52,
                "eyes": (17, 7), "mouth": (8, 3)},
    "simple": {"cx": 0, "cy": -54, "rx": 88, "ry": 26, "dep": 54, "hx": -6, "lrx": 80, "lry": 50, "tilt": -10,
               "lox": -12, "pr": 14, "pxy": (14, 0), "dome": 14, "L": 176, "T": 42, "vt": 28, "ang": 52,
               "eyes": (17, 7), "mouth": (8, 3)},
    "professional": {"cx": 0, "cy": -48, "rx": 92, "ry": 25, "dep": 48, "hx": -18, "lrx": 86, "lry": 52,
                     "tilt": -16, "lox": -22, "pr": 11, "pxy": (16, 0), "dome": 12, "wob": 0.022, "lobes": 13,
                     "L": 184, "T": 36, "vt": 24, "ang": 54,
                     "eyes": (14, 6), "mouth": (6, 2)},
}


class Geo:
    """Positions every style shares: the hinge line, the open valve's oval, the side hinge."""

    def __init__(self, P):
        self.P = P
        self.HY = P["cy"] - P["ry"]
        self.hinge = (P["hx"], self.HY)
        a = math.radians(P["tilt"])
        low = math.hypot(P["lrx"] * math.sin(a), P["lry"] * math.cos(a))
        self.lc = (P["hx"] + P["lox"], self.HY + 8 - low)
        self.open_top = self.lc[1] - low
        self.closed_low = P["cy"] + P["ry"] + 2
        self.k = round((self.closed_low - self.HY) / (self.HY - self.open_top), 4)
        self.side_hinge = (-P["L"] / 2 + 6, -P["T"])
        self.pearl = (P["cx"] + P["pxy"][0], P["cy"] + P["pxy"][1] - P["pr"] * 0.45)
        front = P["cy"] + P["ry"]
        self.face = (P["cx"] + 2, round(front * 0.5, 2))
        self.side_face = (P["L"] / 2 - 34, round(-P["T"] * 0.58, 2))

    def fold(self, pts):
        return [list(q) for q in hinge_fold(pts, self.HY, self.k)]


def joints(G):
    return {"body": (0.0, 0.0), "rim": G.hinge, "half": G.hinge, "lid": G.hinge, "pearl": G.pearl,
            "hinge_side": G.side_hinge, "valve_side": G.side_hinge, "head": G.face, "eye_r": G.face,
            "mouth": G.face}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def empty(r, *names):
    for n in names:
        r.draw(n)
    return r.draw()


def oval(cx, cy, rx, ry, n=72, rot=0.0, wob=0.0, lobes=0, phase=0.0, ry_low=None):
    """Points round an oval (y down), the lower half with ``ry_low`` (a cup deeper than its rim), the radius waved
    by ``wob`` with ``lobes`` bumps (a ruffled shell edge)."""
    c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    out = []
    for i in range(n):
        t = math.tau * i / n
        k = 1 + wob * math.sin(lobes * t + phase)
        ey = (ry_low if ry_low is not None and math.sin(t) > 0 else ry) * math.sin(t) * k
        ex = rx * math.cos(t) * k
        out.append([round(cx + ex * c - ey * s, 2), round(cy + ex * s + ey * c, 2)])
    return out


def rot_about(pts, c, deg):
    a = math.radians(deg)
    co, si = math.cos(a), math.sin(a)
    return [[round(c[0] + (x - c[0]) * co - (y - c[1]) * si, 2), round(c[1] + (x - c[0]) * si + (y - c[1]) * co, 2)]
            for x, y in pts]


def side_valve_pts(G, P, n, wob=0.0, lobes=0):
    """The upper valve seen from the side, shut: a flat underside on the rim, a dome above, from the hinge (left)
    to the front lip (right)."""
    hx, hy = G.side_hinge
    L, vt = P["L"] - 10, P["vt"]
    top = [[hx + L * (i / n), hy - vt * math.sin(math.pi * (i / n) ** 0.8) * (1 + wob * math.sin(lobes * i / n * 6))]
           for i in range(n + 1)]
    under = [[hx + L * (1 - i / n), hy + 3 - 4 * math.sin(math.pi * (1 - i / n))] for i in range(1, n)]
    return [[round(x, 2), round(y, 2)] for x, y in top + under]


def side_cup_pts(G, P, n, wob=0.0, lobes=0):
    """The lower valve seen from the side: a shallow bowl, flat rim on top at y -T, the belly down to y 0."""
    L, T = P["L"], P["T"]
    out = []
    for i in range(n + 1):
        t = math.pi * i / n
        out.append([-L / 2 * math.cos(t), -T + (T + 0.0) * math.sin(t) ** 0.9 * (1 + wob * math.sin(lobes * t))])
    for i in range(1, n):
        x = L / 2 - L * i / n
        out.append([x, -T - 2 * math.sin(math.pi * i / n)])
    return [[round(x, 2), round(min(y, 0.0), 2)] for x, y in out]


def face(r, J, G, P, eye):
    """Head (drawing-less pivot on the cup's front wall), both eyes in eye_r, a small mouth (neutral); the side
    view's one eye and mouth near the front lip. ``eye(r, x, y, k)`` draws one open eye (k = size share)."""
    fx, fy = G.face
    sx, sy = G.side_face
    gap, e = P["eyes"]
    part(r, J, "head")
    empty(r, "side")
    part(r, J, "eye_r")
    eye(r, fx - gap, fy - 3, 0.92)
    eye(r, fx + gap, fy - 3, 1.0)
    r.draw("side")
    eye(r, sx, sy - 3, 1.0)
    r.draw()
    part(r, J, "mouth")
    w, lw = P["mouth"]
    r.line([[fx - w, fy + e], [fx, fy + e + w * 0.35], [fx + w, fy + e]], stroke="$line", width=lw, smooth=True)
    r.draw("side")
    r.line([[sx + 10, sy + e], [sx + 10 + w * 0.8, sy + e + w * 0.3], [sx + 10 + w * 1.6, sy + e - 1]],
           stroke="$line", width=lw, smooth=True)
    r.draw()


def spoly(r, pts, fill, step=3.5, **kw):
    return r.poly([list(q) for q in even(pts, step)], fill, smooth=True, **kw)


def draw_rounded(r, J, P):
    G = Geo(P)
    cx, cy, rx, ry, dep = P["cx"], P["cy"], P["rx"], P["ry"], P["dep"]
    w, lb = P["wob"], P["lobes"]
    part(r, J, "body")
    spoly(r, oval(cx, cy, rx, ry, wob=w, lobes=lb, ry_low=dep), "$shell")
    spoly(r, crescent(cx, cy, rx - 6, dep - 6, 20, 160, 12), "$shell.shade", stroke="none")
    spoly(r, oval(cx + 2, cy - 1, rx - 14, ry - 9), "$nacre", stroke="none")
    spoly(r, crescent(cx + 2, cy - 1, rx - 16, ry - 11, 185, 300, 7), "$nacre.shade", stroke="none")
    r.draw("side")
    spoly(r, side_cup_pts(G, P, 40, 0.02, 5), "$shell")
    spoly(r, crescent(0, -P["T"], P["L"] / 2 - 8, P["T"] - 6, 25, 150, 8), "$shell.shade", stroke="none")
    r.draw()
    part(r, J, "rim")
    hx, hy = G.hinge
    r.capsule([hx - 34, hy - 5], [hx + 34, hy - 5], 6, fill="$shell")
    empty(r, "side")
    part(r, J, "half")
    lc, lrx, lry, tl = G.lc, P["lrx"], P["lry"], P["tilt"]
    spoly(r, oval(lc[0], lc[1], lrx, lry, rot=tl, wob=w, lobes=lb, phase=1.0), "$shell")
    spoly(r, oval(lc[0] + 2, lc[1] + 3, lrx - 13, lry - 12, rot=tl), "$nacre", stroke="none")
    spoly(r, crescent(lc[0] + 2, lc[1] + 3, lrx - 15, lry - 14, 190, 290, 8, rotate=tl), "$nacre.shade",
          stroke="none")
    empty(r, "shut", "side", "shut@side")
    part(r, J, "pearl")
    px, py = G.pearl
    r.circle(px, py, P["pr"], "$pearl")
    spoly(r, crescent(px, py, P["pr"] - 3, P["pr"] - 3, 0, 110, 5), "$pearl.shade", stroke="none")
    r.draw("side")
    sx, sy = side_pearl(G, P)
    r.circle(sx, sy, P["pr"], "$pearl")
    spoly(r, crescent(sx, sy, P["pr"] - 3, P["pr"] - 3, 0, 110, 5), "$pearl.shade", stroke="none")
    r.draw()
    part(r, J, "lid")
    empty(r, "side", "down@side")
    r.draw("down")
    closed = oval(cx, cy - P["dome"] * 0.5, rx + 2, ry + P["dome"] * 0.5 + 1, wob=w, lobes=lb, phase=0.5)
    spoly(r, G.fold(closed), "$shell")
    spoly(r, G.fold(crescent(cx, cy - P["dome"] * 0.5, rx - 6, ry + P["dome"] * 0.5 - 5, 10, 150, 9)),
          "$shell.shade", stroke="none")
    r.draw()
    part(r, J, "hinge_side")
    part(r, J, "valve_side")
    r.draw("side")
    vp = side_valve_pts(G, P, 30)
    spoly(r, rot_about(vp, G.side_hinge, -P["ang"]), "$shell")
    spoly(r, rot_about(nacre_strip(G, P), G.side_hinge, -P["ang"]), "$nacre", stroke="none")
    r.draw()
    face(r, J, G, P, eye_rounded)


def eye_rounded(r, x, y, k):
    r.ellipse(x, y, 5.5 * k, 7 * k, "$eye", stroke="none")
    r.circle(x + 1.8 * k, y - 2.6 * k, 2.6 * k, "#ffffff", stroke="none")


def side_pearl(G, P):
    return (P["pxy"][0] * 0.6, -P["T"] - P["pr"] * 0.35)


def nacre_strip(G, P):
    """The upper valve's pearly inside as a thin strip along its underside (side view; turned with the valve)."""
    hx, hy = G.side_hinge
    L = P["L"] - 10
    a, b = hx + 12, hx + L - 10
    n = 16
    low = [[a + (b - a) * i / n, hy + 1 - 3 * math.sin(math.pi * i / n)] for i in range(n + 1)]
    up = [[a + (b - a) * i / n, hy - 4 - 3 * math.sin(math.pi * i / n)] for i in range(n, -1, -1)]
    return [[round(x, 2), round(y, 2)] for x, y in low + up]


def facets(cx, cy, rx, ry, n, rot=0.0, ry_low=None, jag=()):
    """An n-sided faceted oval (straight cuts), corners in ``jag`` pulled in a little (a chipped shell edge)."""
    pts = oval(cx, cy, rx, ry, n=n, rot=rot, ry_low=ry_low)
    for j in jag:
        x, y = pts[j]
        pts[j] = [round(cx + (x - cx) * 0.93, 2), round(cy + (y - cy) * 0.93, 2)]
    return pts


def chord(r, pts, fill, a, b, least=6):
    lit, dk = shade_split(pts, a, b, least=least)
    if dk:
        r.poly([list(q) for q in dk], fill, stroke="none")


def draw_simple(r, J, P):
    G = Geo(P)
    cx, cy, rx, ry, dep = P["cx"], P["cy"], P["rx"], P["ry"], P["dep"]
    part(r, J, "body")
    hull = facets(cx, cy, rx, ry, 14, ry_low=dep, jag=(3, 10))
    r.poly(hull, "$shell")
    chord(r, hull, "$shell.shade", (cx - rx, cy + dep * 0.45), (cx + rx, cy - 2))
    nac = facets(cx + 2, cy - 1, rx - 15, ry - 9, 12)
    r.poly(nac, "$nacre", stroke="none")
    lit, dk = shade_split(nac, (cx - rx, cy + 2), (cx + rx * 0.4, cy - ry), least=5)
    if lit:
        r.poly([list(q) for q in lit], "$nacre.shade", stroke="none")
    r.draw("side")
    cup = side_cup_pts(G, P, 7)
    r.poly(cup, "$shell")
    chord(r, cup, "$shell.shade", (-P["L"] / 2, 0), (P["L"] / 2, -P["T"] * 0.3))
    r.draw()
    part(r, J, "rim")
    hx, hy = G.hinge
    r.poly([[hx - 36, hy - 10], [hx + 36, hy - 10], [hx + 36, hy + 1], [hx - 36, hy + 1]], "$shell")
    empty(r, "side")
    part(r, J, "half")
    lc, lrx, lry, tl = G.lc, P["lrx"], P["lry"], P["tilt"]
    outer = facets(lc[0], lc[1], lrx, lry, 14, rot=tl, jag=(5, 11))
    r.poly(outer, "$shell")
    inner = facets(lc[0] + 2, lc[1] + 3, lrx - 14, lry - 13, 12, rot=tl)
    r.poly(inner, "$nacre", stroke="none")
    lit, dk = shade_split(inner, (lc[0] - lrx, lc[1] + 6), (lc[0] + lrx * 0.3, lc[1] - lry), least=5)
    if lit:
        r.poly([list(q) for q in lit], "$nacre.shade", stroke="none")
    empty(r, "shut", "side", "shut@side")
    part(r, J, "pearl")
    px, py = G.pearl
    pp = facets(px, py, P["pr"], P["pr"], 10)
    r.poly(pp, "$pearl")
    chord(r, pp, "$pearl.shade", (px - P["pr"], py + P["pr"] * 0.6), (px + P["pr"], py - P["pr"] * 0.2), least=4)
    r.draw("side")
    sx, sy = side_pearl(G, P)
    pp = facets(sx, sy, P["pr"], P["pr"], 10)
    r.poly(pp, "$pearl")
    chord(r, pp, "$pearl.shade", (sx - P["pr"], sy + P["pr"] * 0.6), (sx + P["pr"], sy - P["pr"] * 0.2), least=4)
    r.draw()
    part(r, J, "lid")
    empty(r, "side", "down@side")
    r.draw("down")
    closed = facets(cx, cy - P["dome"] * 0.5, rx + 2, ry + P["dome"] * 0.5 + 1, 14, jag=(4, 9))
    r.poly(G.fold(closed), "$shell")
    lit, dk = shade_split(closed, (cx - rx, cy + ry * 0.6), (cx + rx, cy - ry * 0.7), least=6)
    if dk:
        r.poly(G.fold([list(q) for q in dk]), "$shell.shade", stroke="none")
    r.draw()
    part(r, J, "hinge_side")
    part(r, J, "valve_side")
    r.draw("side")
    vp = side_valve_pts(G, P, 6)
    r.poly(rot_about(vp, G.side_hinge, -P["ang"]), "$shell")
    r.poly(rot_about(nacre_strip_simple(G, P), G.side_hinge, -P["ang"]), "$nacre", stroke="none")
    r.draw()
    face(r, J, G, P, eye_simple)


def eye_simple(r, x, y, k):
    r.ellipse(x, y, 5 * k, 6.5 * k, "$eye", stroke="none")


def nacre_strip_simple(G, P):
    hx, hy = G.side_hinge
    L = P["L"] - 10
    return [[hx + 14, hy - 2], [hx + L - 14, hy - 2], [hx + L - 24, hy - 7], [hx + 24, hy - 7]]


def draw_professional(r, J, P):
    G = Geo(P)
    cx, cy, rx, ry, dep = P["cx"], P["cy"], P["rx"], P["ry"], P["dep"]
    w, lb = P["wob"], P["lobes"]
    part(r, J, "body")
    r.poly(oval(cx, cy, rx, ry, n=96, wob=w, lobes=lb, ry_low=dep), "$shell", smooth=True)
    for k, d in ((0.62, 4), (0.86, 5)):
        r.poly(crescent(cx, cy, rx * k, (dep - 4) * k + 4, 30, 150, d), "$shell.shade", smooth=True, stroke="none")
    r.poly(crescent(cx, cy, rx - 3, dep - 3, 15, 165, 9), "$shell.shade", smooth=True, stroke="none")
    r.poly(oval(cx + 3, cy - 1, rx - 12, ry - 8, n=72, wob=0.015, lobes=11), "$nacre", smooth=True)
    r.poly(crescent(cx + 3, cy - 1, rx - 14, ry - 10, 190, 300, 6), "$nacre.shade", smooth=True, stroke="none")
    r.ellipse(cx - 22, cy + 1, 13, 7, "$scar", stroke="none")
    r.draw("side")
    r.poly(side_cup_pts(G, P, 48, 0.03, 9), "$shell", smooth=True)
    r.poly(crescent(0, -P["T"], P["L"] / 2 - 4, P["T"] - 3, 20, 160, 7), "$shell.shade", smooth=True,
           stroke="none")
    r.draw()
    part(r, J, "rim")
    hx, hy = G.hinge
    r.capsule([hx - 34, hy - 4], [hx + 34, hy - 4], 4.5, fill="$shell")
    empty(r, "side")
    part(r, J, "half")
    lc, lrx, lry, tl = G.lc, P["lrx"], P["lry"], P["tilt"]
    r.poly(oval(lc[0], lc[1], lrx, lry, n=96, rot=tl, wob=w, lobes=lb, phase=1.3), "$shell", smooth=True)
    r.poly(oval(lc[0] + 2, lc[1] + 3, lrx - 11, lry - 10, n=72, rot=tl, wob=0.015, lobes=9), "$nacre",
           smooth=True)
    r.poly(crescent(lc[0] + 2, lc[1] + 3, lrx - 13, lry - 12, 185, 300, 7, rotate=tl), "$nacre.shade",
           smooth=True, stroke="none")
    r.poly(crescent(lc[0] + 2, lc[1] + 3, lrx - 30, lry - 26, 200, 250, 4, rotate=tl), "$nacre.light",
           smooth=True, stroke="none")
    e = oval(lc[0] - 16, lc[1] + 10, 12, 7, n=24, rot=tl)
    r.poly(e, "$scar", stroke="none")
    empty(r, "shut", "side", "shut@side")
    part(r, J, "pearl")
    px, py = G.pearl
    pr = P["pr"]
    r.circle(px, py, pr, "$pearl")
    r.poly(crescent(px, py, pr - 1.5, pr - 1.5, 0, 120, 4), "$pearl.shade", smooth=True, stroke="none")
    r.ellipse(px - pr * 0.38, py - pr * 0.42, pr * 0.34, pr * 0.16, "#ffffff", rotate=-40, stroke="none")
    r.draw("side")
    sx, sy = side_pearl(G, P)
    r.circle(sx, sy, pr, "$pearl")
    r.poly(crescent(sx, sy, pr - 1.5, pr - 1.5, 0, 120, 4), "$pearl.shade", smooth=True, stroke="none")
    r.ellipse(sx - pr * 0.38, sy - pr * 0.42, pr * 0.34, pr * 0.16, "#ffffff", rotate=-40, stroke="none")
    r.draw()
    part(r, J, "lid")
    empty(r, "side", "down@side")
    r.draw("down")
    ccy, cry = cy - P["dome"] * 0.5, ry + P["dome"] * 0.5 + 1
    r.poly(G.fold(oval(cx, ccy, rx + 2, cry, n=96, wob=w, lobes=lb, phase=0.7)), "$shell", smooth=True)
    for k, d in ((0.45, 3), (0.7, 4)):
        r.poly(G.fold(crescent(cx + 4, ccy + 2, rx * k, cry * k, 20, 160, d)), "$shell.shade", smooth=True,
               stroke="none")
    r.poly(G.fold(crescent(cx, ccy, rx - 3, cry - 3, 10, 150, 8)), "$shell.shade", smooth=True, stroke="none")
    gl = oval(cx - rx * 0.42, ccy - cry * 0.45, 20, 4, n=20, rot=-12)
    r.poly(G.fold(gl), "$shell.light", stroke="none")
    r.draw()
    part(r, J, "hinge_side")
    part(r, J, "valve_side")
    r.draw("side")
    vp = side_valve_pts(G, P, 40, 0.06, 3)
    r.poly(rot_about(vp, G.side_hinge, -P["ang"]), "$shell", smooth=True)
    r.poly(rot_about(nacre_strip(G, P), G.side_hinge, -P["ang"]), "$nacre", smooth=True)
    r.draw()
    face(r, J, G, P, eye_professional)


def eye_professional(r, x, y, k):
    r.ellipse(x, y, 3.8 * k, 4.8 * k, "$eye", stroke="none")
    r.circle(x + 1.2 * k, y - 1.7 * k, 1.6 * k, "#ffffff", stroke="none")


COLOURS = {
    "rounded": {"shell": "#a3978a", "nacre": "#efe4f8", "pearl": "#fffdf6", "eye": "#2b2118", "line": "#3d352e"},
    "simple": {"shell": "#a69a8b", "nacre": "#eee5f5", "pearl": "#fffdf6", "eye": "#2b2118", "line": "#5f564c"},
    "professional": {"shell": "#8e867b", "nacre": "#ece4ef", "pearl": "#f6f2ea", "scar": "#b4a2c4",
                     "eye": "#262b33", "line": "#3a3530"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft wavy toy shell with a big round pearl",
        "simple": "crisp faceted cut-card valves with a straight-chord shade",
        "professional": "a ruffled real-ratio oyster with growth bands, a purple muscle scar and a glossy pearl"}


def build(style: str) -> Rig:
    """One style of the oyster: the shared skeleton and metadata, that style's drawing, views, states."""
    P = PROPS[style]
    G = Geo(P)
    J = joints(G)
    r = Rig("Oyster", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {"body": {"swap": "side"}, "rim": {"swap": "side"}, "half": {"swap": "side"},
                    "lid": {"swap": "side"}, "pearl": {"swap": "side", "z": -1},
                    "valve_side": {"swap": "side"}, "head": {"swap": "side"}, "eye_r": {"swap": "side"},
                    "mouth": {"swap": "side"}})
    k = G.k
    r.state("open", {"half": {"swap": "plain", "scale_y": 1}, "lid": {"swap": "plain", "scale_y": 1},
                     "hinge_side": {"rotate": 0}})
    r.state("closed", {"half": {"swap": "shut", "scale_y": -k}, "lid": {"swap": "down", "scale_y": -k},
                       "hinge_side": {"rotate": 0}})
    # side: the upper valve turns on its own pivot (a view cannot move the three-quarter hinge)
    keep = {"swap": "side", "scale_y": 1}
    r.state("open@side", {"half": keep, "lid": keep, "hinge_side": {"rotate": 0}})
    r.state("closed@side", {"half": keep, "lid": keep, "hinge_side": {"rotate": P["ang"]}})
    import _faces
    _faces.add(r, style)
    r.view("three_quarter", {})
    r.data["description"] = (f"{style.capitalize()} oyster lying on its cupped lower shell, three-quarter view from "
                             f"the front, the upper shell open behind with a pearl inside: {LOOK[style]}; grey "
                             "rough shell, pearly lavender-white inside; side view; states open and closed (the "
                             "upper shell swings shut on its back hinge).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I1",
                                                  "oyster"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"oyster-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
