#!/usr/bin/env python3
"""Briefcase in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the case, its front face full height, latches below the seam) + rim (the lid's
  edge for the edge-on frames) + lid_face (the open lid's lining side, standing behind the case on the back hinge)
  + papers (state-only: sheets that show when open) + lid (std lid: the closed lid, on the back top hinge) +
  handle (std handle: on the case's front top edge, a part of the body, it never folds) + hinge_side / lid_side
  (the lid as the side view shows it, on the side-view hinge);
- ``PROPS``: proportions per style (width, case height, lid band, depth, corner radius, handle);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (closed, open).

    python scripts/dev/assets/items/briefcase.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/briefcase.py --style simple --save

Drawn three-quarter: the case stands upright, handle up, front face to the viewer turned a little right (the depth
recedes up-left, the left end and the top show). The lid hinges on the back top edge and swings up and back: in
the three-quarter view two parts on that hinge fold through edge-on (scale_y 1 <-> -b, drawings swap at the
crossing): ``lid_face`` (the open lid's lining, behind the case) and ``lid`` (the closed lid, hinge_fold: drawn
mirrored about the hinge and stretched by 1 / b, so scale -b lays it shut). The rest drawing (no state) is the
closed case. Side view: ``hinge_side`` (drawing-less pivot on the back top edge) turns ``lid_side``.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, even, hinge_fold  # noqa: E402

META = dict(id="briefcase", name="briefcase", emoji="1F4BC", group="objects", subgroup="office",
            tags=["briefcase", "case", "attache", "work", "office", "business", "bag"], kind="object",
            template="object_hinged", size_cm={"h": 42}, drawn="three_quarter", main="case", tier=1,
            aliases=["attache case", "business case"])

SKELETON = {"body": (None, 0, "body"), "rim": ("body", -2, None), "lid_face": ("body", -1, None),
            "papers": ("body", 1, None), "lid": ("body", 2, "lid"), "handle": ("body", 3, "handle"),
            "hinge_side": ("body", 2, None), "lid_side": ("hinge_side", 2, None)}

PROPS = {
    "rounded": {"W": 150, "Hb": 90, "L": 12, "k": 22, "dy": 18, "S": 40, "t": 4, "rr": 12, "ha": 34, "hh": 30,
                "ht": 9, "hv": 0.12, "lean": 105},
    "simple": {"W": 156, "Hb": 95, "L": 11, "k": 22, "dy": 17, "S": 38, "t": 4, "rr": 3, "ha": 30, "hh": 30,
               "ht": 7, "hv": 0.12, "lean": 105},
    "professional": {"W": 160, "Hb": 102, "L": 10, "k": 20, "dy": 15, "S": 36, "t": 3, "rr": 2.5, "ha": 25,
                     "hh": 25, "ht": 6, "hv": 0.12, "lean": 105},
}


class Geo:
    """The three-quarter case shared by every style: pt(u, h, v) = a point on the case (u 0..1 left to right, h px
    above the ground, v 0..1 front to back); scr(u, s) = a point on the open lid's lining (s 0..1 hinge to top)."""

    def __init__(self, P):
        self.P = P
        self.x0 = -P["W"] / 2 + P["k"] / 2
        self.HY = -P["Hb"] - P["dy"]
        self.b = round((P["dy"] + P["L"]) / P["S"], 4)

    def pt(self, u, h, v):
        P = self.P
        return [round(self.x0 + u * P["W"] - v * P["k"], 2), round(-h - v * P["dy"], 2)]

    def scr(self, u, s):
        P = self.P
        return [round(self.x0 - P["k"] + u * P["W"] - s * P["t"], 2), round(self.HY - s * P["S"], 2)]

    def hull(self, h0, h1, e=0.0):
        """The slab between heights h0 and h1 (e = overhang in u): front face + left end + top, one hexagon."""
        p = self.pt
        return [p(-e, h0, 0), p(1 + e, h0, 0), p(1 + e, h1, 0), p(1 + e, h1, 1), p(-e, h1, 1), p(-e, h0, 1)]

    def front(self, h0, h1, u0=0.0, u1=1.0):
        p = self.pt
        return [p(u0, h0, 0), p(u1, h0, 0), p(u1, h1, 0), p(u0, h1, 0)]

    def end(self, h0, h1, e=0.0):
        p = self.pt
        return [p(-e, h0, 0), p(-e, h1, 0), p(-e, h1, 1), p(-e, h0, 1)]

    def top(self, h, u0=0.0, u1=1.0, v0=0.0, v1=1.0):
        p = self.pt
        return [p(u0, h, v0), p(u1, h, v0), p(u1, h, v1), p(u0, h, v1)]

    def face(self, u0, u1, s0, s1):
        return [self.scr(u0, s0), self.scr(u1, s0), self.scr(u1, s1), self.scr(u0, s1)]

    def fold(self, pts):
        """The closed lid's drawing for the fold (the closed state's scale_y -b lays it back in place)."""
        return [list(q) for q in hinge_fold(pts, self.HY, self.b)]


def joints(G, P):
    hinge = (G.pt(0.5, P["Hb"], 1)[0], G.HY)
    side = (-P["S"] / 2, -P["Hb"])
    return {"body": (0.0, 0.0), "rim": hinge, "lid_face": hinge, "papers": tuple(G.pt(0.5, P["Hb"], 0.55)),
            "lid": hinge, "handle": tuple(G.pt(0.5, P["Hb"], P["hv"])), "hinge_side": side, "lid_side": side}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def empty(r, *names):
    for n in names:
        r.draw(n)
    return r.draw()


def soft(pts, rads, n=3):
    """Each corner replaced by a short quadratic curve; ``rads`` = one radius or one per corner (0 = sharp)."""
    rads = rads if isinstance(rads, (list, tuple)) else [rads] * len(pts)
    out = []
    for i, p in enumerate(pts):
        rad = rads[i]
        if rad <= 0:
            out.append(list(p))
            continue
        a, b = pts[i - 1], pts[(i + 1) % len(pts)]
        da, db = math.dist(a, p) or 1, math.dist(b, p) or 1
        ka, kb = min(rad, da * 0.45) / da, min(rad, db * 0.45) / db
        p0 = [p[0] + (a[0] - p[0]) * ka, p[1] + (a[1] - p[1]) * ka]
        p1 = [p[0] + (b[0] - p[0]) * kb, p[1] + (b[1] - p[1]) * kb]
        for j in range(n + 1):
            t = j / n
            out.append([round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p[0] + t * t * p1[0], 2),
                        round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p[1] + t * t * p1[1], 2)])
    return out


def softpts(pts, rads, step=3.0):
    return [list(q) for q in even(soft(pts, rads, n=6), step)]


def spoly(r, pts, fill, rads, **kw):
    """Rounded's soft poly: filleted corners, evenly spaced points, smoothed."""
    return r.poly(softpts(pts, rads), fill, smooth=True, **kw)


def handle_u(cx, cy, a, hh, t, c=0.0):
    """A squared U handle standing on (cx, cy): outer half width a, height hh, bar thickness t, corner cut c;
    the feet sink 3 px in."""
    o = [[cx - a, cy + 3], [cx - a, cy - hh + c], [cx - a + c, cy - hh], [cx + a - c, cy - hh], [cx + a, cy - hh + c],
         [cx + a, cy + 3]]
    ci = max(c - t * 0.4, 0)
    i = [[cx + a - t, cy + 3], [cx + a - t, cy - hh + t + ci], [cx + a - t - ci, cy - hh + t],
         [cx - a + t + ci, cy - hh + t], [cx - a + t, cy - hh + t + ci], [cx - a + t, cy + 3]]
    return o + i


def handle_arch(cx, cy, a, hh, t, n=14):
    """Rounded's handle: a C blob arching up (outer half ellipse, inner one back), feet sunk in."""
    out = [[cx - a, cy + 3]]
    for j in range(n + 1):
        ang = math.pi + math.pi * j / n
        out.append([round(cx + a * math.cos(ang), 2), round(cy - 2 + (hh - 2) * math.sin(ang), 2)])
    out.append([cx + a, cy + 3])
    out.append([cx + a - t, cy + 3])
    ai, hi = a - t, hh - t
    for j in range(n + 1):
        ang = -math.pi * j / n
        out.append([round(cx + ai * math.cos(ang), 2), round(cy - 2 + hi * math.sin(ang), 2)])
    out.append([cx - a + t, cy + 3])
    return out


OPEN_V = (0.32, 0.9)


def lid_shapes(G, P, seam, lip=2.0):
    """The closed lid as it sits on the case: hull (its lower edge ``seam`` px under the top, overlapping the
    case's rounded top corners), left end band, front band, top."""
    Hb, L = P["Hb"], P["L"]
    e = lip / P["W"]
    h0, h1 = Hb - seam, Hb + L
    return dict(hull=G.hull(h0, h1, e), end=G.end(h0, h1, e), front=G.front(h0, h1, -e, 1 + e),
                top=G.top(h1, -e, 1 + e), h0=h0, h1=h1)


def paper_sheets(G, P):
    """Two sheets standing in the open case at v 0.55, cut off at the opening's front edge."""
    Hb = P["Hb"]
    out = []
    for u0, u1, lift, tilt in ((0.1, 0.4, 34, -4), (0.6, 0.9, 28, 3)):
        a, b = G.pt(u0, Hb, OPEN_V[0]), G.pt(u1, Hb, OPEN_V[0])
        c, d = G.pt(u1, Hb + lift, 0.55), G.pt(u0, Hb + lift, 0.55)
        c[0] += tilt
        d[0] += tilt
        a[0], b[0] = a[0] - 0.23 * P["k"], b[0] - 0.23 * P["k"]
        out.append([a, b, c, d])
    return out


def side_parts(P):
    S, Hb, L = P["S"], P["Hb"], P["L"]
    case = [[-S / 2, -Hb], [S / 2, -Hb], [S / 2, 0], [-S / 2, 0]]
    lid = [[-S / 2, -Hb - L], [S / 2, -Hb - L], [S / 2, -Hb + 3], [-S / 2, -Hb + 3]]
    hx = S / 2 - P["hv"] * S - P["ht"] / 2
    return case, lid, hx


def draw_rounded(r, J, P):
    G = Geo(P)
    rr, Hb, L, S = P["rr"], P["Hb"], P["L"], P["S"]
    seam = 6
    part(r, J, "body")
    spoly(r, G.hull(0, Hb), "$case", [rr, rr, seam, seam, seam, rr])
    spoly(r, G.end(4, Hb), "$case.shade", [3, 0, 5, 3], stroke="none")
    spoly(r, G.top(Hb, 0.05, 0.95, *OPEN_V), "$lining", [3, 3, 3, 3], stroke="none")
    for u in (0.2, 0.8):
        x, y = G.pt(u, Hb - 20, 0)
        r.rrect(x - 8, y - 5, 16, 11, 4.5, "$gold", stroke="none")
    case, lid, hx = side_parts(P)
    r.draw("side")
    spoly(r, case, "$case", [2, 2, rr * 0.7, rr * 0.7])
    r.rrect(S / 2 - 8, -Hb + 9, 5, 11, 2.5, "$gold", stroke="none")
    r.draw()
    part(r, J, "rim")
    x0, x1 = G.pt(0, Hb, 1)[0], G.pt(1, Hb, 1)[0]
    r.capsule([x0 + rr, G.HY - L / 2 + 1], [x1 - rr, G.HY - L / 2 + 1], L / 2, fill="$case")
    empty(r, "side")
    part(r, J, "lid_face")
    r.draw("face")
    spoly(r, G.face(0, 1, 0, 1), "$case", rr * 0.8)
    spoly(r, G.face(0.06, 0.94, 0.16, 0.8), "$lining", 5, stroke="none")
    empty(r, "face@side", "shut", "shut@side", "side")
    part(r, J, "papers")
    r.draw("out")
    for pts in paper_sheets(G, P):
        spoly(r, pts, "$paper", [1, 1, 4, 4])
    r.draw("out@side")
    spoly(r, [[-4, -Hb + 4], [4, -Hb + 4], [4, -Hb - 22], [-4, -Hb - 22]], "$paper", [1, 1, 3, 3])
    empty(r, "side")
    part(r, J, "lid")
    s = lid_shapes(G, P, seam + 6, lip=0)

    def closed(mir):  # small lower corners: smoothing never bulges past the case's sides
        spoly(r, mir(s["hull"]), "$case", [4, 4, rr, rr, rr, 4])
        spoly(r, mir(G.end(s["h0"], s["h1"] - 2)), "$case.shade", [0, 2, 2, 0], stroke="none")

    closed(lambda p: p)
    r.draw("down")
    closed(G.fold)
    empty(r, "down@side", "open", "open@side", "side")
    part(r, J, "handle")
    hc = G.pt(0.5, Hb, P["hv"])
    r.poly(handle_arch(hc[0], hc[1], P["ha"], P["hh"] + L, P["ht"]), "$strap", smooth=True)
    r.draw("side")
    t = P["ht"] / 2
    r.capsule([hx, -Hb + 2], [hx, -Hb - L - P["hh"] + t + 2], t + 0.5, fill="$strap")
    r.draw()
    part(r, J, "hinge_side")
    part(r, J, "lid_side")
    r.draw("side")
    spoly(r, lid, "$case", [rr * 0.7, rr * 0.7, 0, 0])
    r.draw()


def draw_simple(r, J, P):
    G = Geo(P)
    Hb, L, S = P["Hb"], P["L"], P["S"]
    seam = 3
    part(r, J, "body")
    r.poly(G.hull(0, Hb), "$case")
    r.poly(G.end(0, Hb), "$case.shade", stroke="none")
    dark = chord_split(G.front(0, Hb), G.pt(0.42, 0, 0), G.pt(1, Hb * 0.62, 0), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$case.shade", stroke="none")
    r.poly(G.top(Hb, 0.04, 0.96, *OPEN_V), "$lining", stroke="none")
    for u in (0.2, 0.8):
        x, y = G.pt(u, Hb - 13, 0)
        r.poly([[x - 8, y - 5], [x + 8, y - 5], [x + 8, y + 6], [x - 8, y + 6]], "$gold", stroke="none")
    case, lid, hx = side_parts(P)
    r.draw("side").poly(case, "$case")
    dark = chord_split(case, (-S * 0.1, 0), (S / 2, -Hb * 0.55), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$case.shade", stroke="none")
    r.poly([[S / 2 - 7, -Hb + 8], [S / 2 - 2, -Hb + 8], [S / 2 - 2, -Hb + 19], [S / 2 - 7, -Hb + 19]], "$gold",
           stroke="none")
    r.draw()
    part(r, J, "rim")
    i = P["rr"] + 1
    x0, x1 = G.pt(0, Hb, 1)[0] + i, G.pt(1, Hb, 1)[0] - i
    r.poly([[x0, G.HY - L + 1], [x1, G.HY - L + 1], [x1, G.HY + 2], [x0, G.HY + 2]], "$case")
    empty(r, "side")
    part(r, J, "lid_face")
    r.draw("face")
    r.poly(G.face(0, 1, 0, 1), "$case")
    r.poly(G.face(0.05, 0.95, 0.15, 0.82), "$lining", stroke="none")
    empty(r, "face@side", "shut", "shut@side", "side")
    part(r, J, "papers")
    r.draw("out")
    for pts in paper_sheets(G, P):
        r.poly(pts, "$paper")
    r.draw("out@side")
    r.poly([[-4, -Hb + 4], [4, -Hb + 4], [4, -Hb - 20], [-4, -Hb - 20]], "$paper")
    empty(r, "side")
    part(r, J, "lid")
    s = lid_shapes(G, P, seam, lip=0)

    def closed(mir):
        r.poly(mir(s["hull"]), "$case")
        r.poly(mir(s["end"]), "$case.shade", stroke="none")

    closed(lambda p: p)
    r.draw("down")
    closed(G.fold)
    empty(r, "down@side", "open", "open@side", "side")
    part(r, J, "handle")
    hc = G.pt(0.5, Hb, P["hv"])
    r.poly(handle_u(hc[0], hc[1], P["ha"], P["hh"] + L, P["ht"], c=4), "$strap")
    t, top = P["ht"] / 2, -Hb - L - P["hh"]
    r.draw("side").poly([[hx - t, -Hb + 3], [hx - t, top + 2], [hx - t + 2, top], [hx + t - 2, top],
                         [hx + t, top + 2], [hx + t, -Hb + 3]], "$strap")
    r.draw()
    part(r, J, "hinge_side")
    part(r, J, "lid_side")
    r.draw("side").poly(lid, "$case")
    r.draw()


def draw_professional(r, J, P):
    G = Geo(P)
    Hb, L, S = P["Hb"], P["L"], P["S"]
    seam = 2
    part(r, J, "body")
    r.poly(G.hull(0, Hb), "$case")
    r.poly(G.end(0, Hb), "$case.shade")
    r.poly(G.top(Hb, 0.03, 0.97, *OPEN_V), "$lining")
    r.poly(G.front(0, 7), "$case.shade", stroke="none")
    a, b = G.pt(0.05, Hb * 0.62, 0), G.pt(0.1, Hb * 0.62, 0)
    c, d = G.pt(0.26, Hb * 0.8, 0), G.pt(0.21, Hb * 0.8, 0)
    r.poly([a, b, c, d], "$case.light", stroke="none")
    for u in (0.2, 0.8):
        x, y = G.pt(u, Hb - 12, 0)
        r.rrect(x - 7, y - 5, 14, 11, 1.5, "$gold")
        r.rrect(x - 3.5, y - 1, 7, 4, 1, "$gold.shade", stroke="none")
    case, lid, hx = side_parts(P)
    r.draw("side").poly(case, "$case")
    r.poly([[-S / 2, -7], [S / 2, -7], [S / 2, 0], [-S / 2, 0]], "$case.shade", stroke="none")
    r.rrect(S / 2 - 5, -Hb + 7, 5, 10, 1, "$gold")
    r.draw()
    part(r, J, "rim")
    i = P["rr"] + 1
    x0, x1 = G.pt(0, Hb, 1)[0] + i, G.pt(1, Hb, 1)[0] - i
    r.poly([[x0, G.HY - L + 1], [x1, G.HY - L + 1], [x1, G.HY + 2], [x0, G.HY + 2]], "$case")
    empty(r, "side")
    part(r, J, "lid_face")
    r.draw("face")
    r.poly(G.face(0, 1, 0, 1), "$case")
    r.poly(G.face(0.04, 0.96, 0.14, 0.84), "$lining")
    empty(r, "face@side", "shut", "shut@side", "side")
    part(r, J, "papers")
    r.draw("out")
    for pts in paper_sheets(G, P):
        r.poly(pts, "$paper")
        a, b, c, d = pts
        for f in (0.35, 0.6):
            y0, y1 = d[1] + (a[1] - d[1]) * f, d[1] + (a[1] - d[1]) * f + 2
            xa, xb = d[0] + (c[0] - d[0]) * 0.15, d[0] + (c[0] - d[0]) * 0.8
            r.poly([[xa, y0], [xb, y0], [xb, y1], [xa, y1]], "$paper.shade", stroke="none")
    r.draw("out@side")
    r.poly([[-3, -Hb + 4], [3, -Hb + 4], [3, -Hb - 18], [-3, -Hb - 18]], "$paper")
    empty(r, "side")
    part(r, J, "lid")
    s = lid_shapes(G, P, seam)

    def closed(mir):
        r.poly(mir(s["hull"]), "$case")
        r.poly(mir(s["end"]), "$case.shade")
        r.poly(mir(s["top"]), "$case.light")
        r.poly(mir(G.front(s["h0"], s["h0"] + 3)), "$case.shade", stroke="none")

    closed(lambda p: p)
    r.draw("down")
    closed(G.fold)
    empty(r, "down@side", "open", "open@side", "side")
    part(r, J, "handle")
    hc = G.pt(0.5, Hb, P["hv"])
    r.poly(handle_u(hc[0], hc[1], P["ha"], P["hh"] + L, P["ht"], c=7), "$strap")
    for sgn in (-1, 1):
        x = hc[0] + sgn * (P["ha"] - P["ht"] / 2)
        r.rrect(x - 5, hc[1] - 4, 10, 6, 1.5, "$gold")
    t, top = P["ht"] / 2, -Hb - L - P["hh"]
    r.draw("side").poly([[hx - t, -Hb + 3], [hx - t, top + 3], [hx - t + 3, top], [hx + t - 3, top],
                         [hx + t, top + 3], [hx + t, -Hb + 3]], "$strap")
    r.rrect(hx - 5, -Hb - 4, 10, 6, 1.5, "$gold")
    r.draw()
    part(r, J, "hinge_side")
    part(r, J, "lid_side")
    r.draw("side").poly(lid, "$case")
    r.poly([[-S / 2, -Hb - L], [S / 2, -Hb - L], [S / 2, -Hb - L + 3], [-S / 2, -Hb - L + 3]], "$case.light",
           stroke="none")
    r.draw()


COLOURS = {
    "rounded": {"case": "#c9783a", "strap": "#8a4a1e", "gold": "#f0b040", "lining": "#5d3a1e", "paper": "#fff3dc",
                "line": "#4f2a0e"},
    "simple": {"case": "#c98a4b", "strap": "#8f5a2c", "gold": "#ffd23f", "lining": "#6b4423", "paper": "#fff3dc",
               "line": "#6b4423"},
    "professional": {"case": "#975f3c", "strap": "#6e4228", "gold": "#e2b843", "lining": "#5d4037",
                     "paper": "#f8efdc", "line": "#3c2618"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the briefcase: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    G = Geo(P)
    J = joints(G, P)
    r = Rig("Briefcase", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    r.view("side", {"body": {"swap": "side"}, "rim": {"swap": "side"}, "lid_face": {"swap": "side"},
                    "papers": {"swap": "side"}, "lid": {"swap": "side"}, "lid_side": {"swap": "side"},
                    "handle": {"swap": "side"}})
    b = G.b
    r.state("closed", {"lid": {"swap": "down", "scale_y": -b}, "lid_face": {"swap": "shut", "scale_y": -b},
                       "papers": {"swap": "plain"}, "hinge_side": {"rotate": 0}})
    r.state("open", {"lid": {"swap": "open", "scale_y": 1}, "lid_face": {"swap": "face", "scale_y": 1},
                     "papers": {"swap": "out"}, "hinge_side": {"rotate": 0}})
    r.state("closed@side", {"lid": {"swap": "side", "scale_y": 1}, "lid_face": {"swap": "side", "scale_y": 1},
                            "papers": {"swap": "side"}, "hinge_side": {"rotate": 0}})
    r.state("open@side", {"lid": {"swap": "side", "scale_y": 1}, "lid_face": {"swap": "side", "scale_y": 1},
                          "papers": {"swap": "out@side"}, "hinge_side": {"rotate": -P["lean"]}})
    r.data["description"] = (f"{style.capitalize()} brown leather briefcase standing upright, handle on the front top "
                             "edge, three-quarter view from the front; side view; states closed and open (the lid "
                             "swings up and back on its back hinge, showing its lining and the papers inside).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j",
                                                  "briefcase"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"briefcase-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
