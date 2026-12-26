#!/usr/bin/env python3
"""Window in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the outer frame with its depth, the recess and the dark room behind) + sill (the
  ledge under the frame, sticking out to the front) + sash_r (std door: the right casement, its joint on the right
  hinge) + sash_l (the left casement, hinged on the left) + sash_side (the open casements as the side view shows
  them, a pivot on the frame front);
- ``PROPS``: proportions per style (width, height, bar widths, depth, corner radius);
- ``draw_<style>(r, J, P)``: that style's shapes;
- ``build(style)``: skeleton + drawing + metadata + views + states (closed, open) + colour variant wood.

    python scripts/dev/assets/items/window.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/window.py --style simple --save

Drawn three-quarter: a two-casement window on its sill, the front face to the viewer turned a little right (the
depth recedes up-left: the frame's left end and top show, inside the recess the right and bottom reveals). Open =
both casements swing out on their outer hinges (three-quarter: scale_x about the hinge; side: sash_side widens out
of the frame front), the dark room shows between them.
Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, fillet  # noqa: E402

META = dict(id="window", name="window", emoji="1FA9F", group="objects", subgroup="household",
            tags=["window", "casement", "glass", "pane", "frame", "home", "house", "view"], kind="object",
            template="object_hinged", size_cm={"h": 130}, drawn="three_quarter", main="frame", tier=1)

SKELETON = {"body": (None, 0, "body"), "sash_side": ("body", -1, None), "sill": ("body", 1, None),
            "sash_l": ("body", 2, None), "sash_r": ("body", 2, "door")}

PROPS = {
    "rounded": {"W": 112, "H": 134, "t": 10, "k": 16, "dy": 11, "rec": 0.55, "sh": 13, "so": 9, "sp": 0.7,
                "ts": 5, "rr": 11, "open": 0.3, "sw": 44},
    "simple": {"W": 108, "H": 138, "t": 10, "k": 15, "dy": 10, "rec": 0.55, "sh": 11, "so": 8, "sp": 0.7,
               "ts": 5, "rr": 3, "open": 0.3, "sw": 44},
    "professional": {"W": 104, "H": 142, "t": 8, "k": 14, "dy": 9, "rec": 0.6, "sh": 8, "so": 7, "sp": 0.75,
                     "ts": 4.5, "rr": 1.5, "open": 0.3, "sw": 44},
}


class Geo:
    """The three-quarter window shared by every style: pt(x, h, v) = a point at x across the face (centre 0),
    h px up from the ground, v depth (0 frame front, 1 frame back, negative = in front)."""

    def __init__(self, P):
        self.P = P
        self.xs = (P["k"] - P["sp"] * P["k"]) / 2
        self.ys = -P["sp"] * P["dy"]

    def pt(self, x, h, v):
        P = self.P
        return [round(x + self.xs - v * P["k"], 2), round(-h - v * P["dy"] + self.ys, 2)]

    def box(self, x0, x1, h0, h1, a, b):
        """A box between depth a (front) and b: front face + left end + top as one hexagon."""
        p = self.pt
        return [p(x0, h0, a), p(x1, h0, a), p(x1, h1, a), p(x1, h1, b), p(x0, h1, b), p(x0, h0, b)]

    def face(self, x0, x1, h0, h1, v):
        p = self.pt
        return [p(x0, h0, v), p(x1, h0, v), p(x1, h1, v), p(x0, h1, v)]

    def end(self, x, h0, h1, a, b):
        p = self.pt
        return [p(x, h0, a), p(x, h1, a), p(x, h1, b), p(x, h0, b)]

    def top(self, x0, x1, h, a, b):
        p = self.pt
        return [p(x0, h, a), p(x1, h, a), p(x1, h, b), p(x0, h, b)]

    def frame(self):
        P = self.P
        return -P["W"] / 2, P["W"] / 2, P["sh"], P["sh"] + P["H"]

    def opening(self):
        x0, x1, h0, h1 = self.frame()
        t = self.P["t"]
        return x0 + t, x1 - t, h0 + t, h1 - t

    def sash_box(self):
        """The casements' visible area (screen px): the recessed sash plane clipped by the opening's left / top."""
        P = self.P
        ox0, ox1, oh0, oh1 = self.opening()
        a = self.pt(ox0, oh1, 0)
        b = self.pt(ox1, oh0, P["rec"])
        return a[0], b[0], a[1], b[1]


def joints(G, P):
    x0, x1, yt, yb = G.sash_box()
    ym = round((yt + yb) / 2, 2)
    D = P["k"] * 1.6
    return {"body": (0.0, 0.0), "sill": tuple(G.pt(0, P["sh"] / 2, -P["sp"] / 2)), "sash_l": (x0, ym),
            "sash_r": (x1, ym), "sash_side": (round(-D / 2 + 1.5, 2), ym), "_D": D}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def soft(pts, rad, n=3):
    """Rounded: each corner replaced by a short quadratic curve (fillet of about ``rad``)."""
    out = []
    for i, p in enumerate(pts):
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


def even(pts, step):
    out = []
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        n = max(1, int(math.dist(p, q) // max(step, 1)))
        out += [[round(p[0] + (q[0] - p[0]) * j / n, 2), round(p[1] + (q[1] - p[1]) * j / n, 2)] for j in range(n)]
    return out


def spoly(r, pts, fill, rad, **kw):
    """Rounded's soft poly: filleted corners, evenly spaced points, smoothed."""
    return r.poly(even(soft(pts, rad), max(rad * 0.6, 3)), fill, smooth=True, **kw)


def rect(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]


def sash_rects(G, P, side):
    """One casement (screen px): its outer rect and its two panes (upper, lower), split by a cross bar."""
    x0, x1, yt, yb = G.sash_box()
    xm = (x0 + x1) / 2
    a, b = (x0, xm + 1) if side == "l" else (xm - 1, x1)
    ts = P["ts"]
    ym = yt + (yb - yt) * 0.46
    outer = rect(a, yt, b, yb)
    panes = [rect(a + ts, yt + ts, b - ts, ym - ts / 2), rect(a + ts, ym + ts / 2, b - ts, yb - ts)]
    return outer, panes


def side_geo(J, P):
    """Side view (facing right = outside): the frame's side face, the sill reaching out to the front."""
    D = J["_D"]
    h0, h1 = P["sh"], P["sh"] + P["H"]
    frame = rect(-D / 2, -h1, D / 2, -h0)
    sill = rect(-D / 2 - 2, -h0, D / 2 + P["sp"] * D, 0)
    return frame, sill


def side_sash(J, P):
    """The open casements seen from the side: a narrow face standing out of the frame front (local to the joint
    the drawing starts at the joint and runs right; the closed state squashes it to nothing)."""
    jx, jy = J["sash_side"]
    x0, x1 = jx, jx + P["sw"]
    oh0, oh1 = P["sh"] + P["t"], P["sh"] + P["H"] - P["t"]
    return rect(x0, -oh1, x1, -oh0), x0, x1, -oh1, -oh0


def soft_r(pts, rads, n=4):
    """soft() with a radius per corner (big frame corners, small ledge corners)."""
    out = []
    for i, p in enumerate(pts):
        out += _corner(pts[i - 1], p, pts[(i + 1) % len(pts)], rads[i], n)
    return out


def _corner(a, p, b, rad, n):
    da, db = math.dist(a, p) or 1, math.dist(b, p) or 1
    ka, kb = min(rad, da * 0.45) / da, min(rad, db * 0.45) / db
    p0 = [p[0] + (a[0] - p[0]) * ka, p[1] + (a[1] - p[1]) * ka]
    p1 = [p[0] + (b[0] - p[0]) * kb, p[1] + (b[1] - p[1]) * kb]
    return [[round((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p[0] + t * t * p1[0], 2),
             round((1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p[1] + t * t * p1[1], 2)]
            for t in (j / n for j in range(n + 1))]


def rounded_hull(G, P):
    """Frame + sill as one outline (three-quarter): sill front, its right end, the frame's right edge, top and
    left end, straight down to the sill's back left foot (no step where the sill meets the frame). Returns the
    points, their corner radii and the convex window (the same outline without the ledge's inner corners)."""
    fx0, fx1, fh0, fh1 = G.frame()
    so, sp, sb, sh, rr = P["so"], P["sp"], 0.3, P["sh"], P["rr"]
    sx0, sx1 = fx0 - so, fx1 + so
    p = G.pt
    pts = [p(sx0, 0, -sp), p(sx1, 0, -sp), p(sx1, sh, -sp), p(sx1, sh, sb), p(fx1 + sb * P["k"], sh, sb),
           p(fx1, fh1, 0), p(fx1, fh1, 1), p(fx0, fh1, 1), p(fx0, fh0, 1), p(sx0, 0, sb)]
    rads = [5, 5, 3.5, 3.5, 4, rr, rr, rr, 4, 5]
    keep = [i for i in range(len(pts)) if i not in (3, 4)]
    window = soft_r([pts[i] for i in keep], [rads[i] for i in keep])
    return pts, rads, window


def side_hull(J, P):
    """Side view: frame and sill as one L outline."""
    D = J["_D"]
    h0, h1 = P["sh"], P["sh"] + P["H"]
    return [[-D / 2, 0], [D / 2 + P["sp"] * D, 0], [D / 2 + P["sp"] * D, -h0], [D / 2, -h0], [D / 2, -h1],
            [-D / 2, -h1]]


def draw_rounded(r, J, P):
    G = Geo(P)
    rr = P["rr"]
    fx0, fx1, fh0, fh1 = G.frame()
    ox0, ox1, oh0, oh1 = G.opening()
    so, sp, sb = P["so"], P["sp"], 0.3
    part(r, J, "body")
    pts, rads, win = rounded_hull(G, P)
    r.poly(even(soft_r(pts, rads), 3), "$frame", smooth=True)
    sx0, sh, p = fx0 - so, P["sh"], G.pt
    left = [p(fx0, fh1, 0), p(fx0, fh1, 1), p(fx0, fh0, 1), p(sx0, 0, sb), p(sx0, 0, -sp), p(sx0, sh, -sp),
            p(sx0, sh, sb), p(fx0, fh0, sb), p(fx0, fh0, 0)]
    r.poly(clip(left, win), "$frame.shade", stroke="none")
    r.poly(fillet(G.face(ox0, ox1, oh0, oh1, 0), 6), "$room", stroke="none")
    reveal_r = [G.pt(ox1, oh0, 0), G.pt(ox1, oh1, 0), G.pt(ox1, oh1, P["rec"]), G.pt(ox1, oh0, P["rec"])]
    reveal_b = [G.pt(ox0, oh0, 0), G.pt(ox1, oh0, 0), G.pt(ox1, oh0, P["rec"]), G.pt(ox0, oh0, P["rec"])]
    r.poly(reveal_r, "$frame.shade", stroke="none")
    r.poly(reveal_b, "$frame.shade", stroke="none")
    r.draw("side")
    spoly(r, side_hull(J, P), "$frame", rr * 0.5)
    r.draw()
    part(r, J, "sash_side")
    r.draw("side")
    r.draw("out")
    r.draw("out@side")
    pane, x0, x1, y0, y1 = side_sash(J, P)
    spoly(r, pane, "$frame", 4)
    ym = y0 + (y1 - y0) * 0.46
    for a, b in ((y0 + 6, ym - 3), (ym + 3, y1 - 6)):
        spoly(r, rect(x0 + 6, a, x1 - 6, b), "$glass.shade", 3, stroke="none")
    r.draw()
    part(r, J, "sill")
    win = rounded_hull(G, P)[2]
    r.poly(clip(G.face(fx0 - so, fx1 + so, 0, P["sh"], -sp), win), "$frame.shade", stroke="none")
    r.draw("side")
    r.draw()
    for side in ("l", "r"):
        part(r, J, f"sash_{side}")
        outer, panes = sash_rects(G, P, side)
        spoly(r, outer, "$frame", 1.5)
        for p in panes:
            spoly(r, p, "$glass", 4, stroke="none")
        if side == "r":
            x, y = outer[0][0] + P["ts"] / 2, (outer[0][1] + outer[2][1]) / 2
            r.capsule([x, y - 2], [x, y + 9], 3, fill="$metal", stroke="none")
        r.draw("side")
        r.draw()


def draw_simple(r, J, P):
    G = Geo(P)
    fx0, fx1, fh0, fh1 = G.frame()
    ox0, ox1, oh0, oh1 = G.opening()
    part(r, J, "body")
    r.poly(G.box(fx0, fx1, fh0, fh1, 0, 1), "$frame")
    r.poly(G.end(fx0, fh0, fh1, 0, 1), "$frame.shade", stroke="none")
    face = [G.pt(fx0, fh0, 0), G.pt(fx1, fh0, 0), G.pt(fx1, fh1, 0), G.pt(fx0, fh1, 0)]
    dark = chord_split(face, G.pt(fx0 + P["W"] * 0.72, fh0, 0), G.pt(fx1, fh0 + P["H"] * 0.24, 0), least=6)[1]
    if dark:
        r.poly([list(p) for p in dark], "$frame.shade", stroke="none")
    r.poly(G.face(ox0, ox1, oh0, oh1, 0), "$room", stroke="none")
    r.poly([G.pt(ox1, oh0, 0), G.pt(ox1, oh1, 0), G.pt(ox1, oh1, P["rec"]), G.pt(ox1, oh0, P["rec"])],
           "$frame.shade", stroke="none")
    r.poly([G.pt(ox0, oh0, 0), G.pt(ox1, oh0, 0), G.pt(ox1, oh0, P["rec"]), G.pt(ox0, oh0, P["rec"])],
           "$frame.shade", stroke="none")
    frame, sill = side_geo(J, P)
    r.draw("side").poly(frame, "$frame")
    d = chord_split(frame, (frame[0][0], frame[2][1]), (frame[1][0], frame[2][1] - P["H"] * 0.35), least=6)[1]
    if d:
        r.poly([list(p) for p in d], "$frame.shade", stroke="none")
    r.draw()
    part(r, J, "sash_side")
    r.draw("side")
    r.draw("out")
    r.draw("out@side")
    pane, x0, x1, y0, y1 = side_sash(J, P)
    r.poly(pane, "$frame")
    ym = y0 + (y1 - y0) * 0.46
    for a, b in ((y0 + 5, ym - 3), (ym + 3, y1 - 5)):
        r.poly(rect(x0 + 5, a, x1 - 5, b), "$glass.shade", stroke="none")
    r.draw()
    part(r, J, "sill")
    so, sp = P["so"], P["sp"]
    r.poly(G.box(fx0 - so, fx1 + so, 0, P["sh"], -sp, 0.3), "$frame")
    r.poly(G.end(fx0 - so, 0, P["sh"], -sp, 0.3), "$frame.shade", stroke="none")
    r.poly(G.face(fx0 - so, fx1 + so, 0, P["sh"] * 0.45, -sp), "$frame.shade", stroke="none")
    r.draw("side").poly(sill, "$frame")
    r.draw()
    for side in ("l", "r"):
        part(r, J, f"sash_{side}")
        outer, panes = sash_rects(G, P, side)
        r.poly(outer, "$frame")
        for p in panes:
            r.poly(p, "$glass", stroke="none")
            (px0, py0), (px1, py1) = p[0], p[2]
            dark = chord_split(p, (px0 + (px1 - px0) * 0.25, py1), (px1, py0 + (py1 - py0) * 0.3), least=4)[1]
            if dark:
                r.poly([list(q) for q in dark], "$glass.shade", stroke="none")
        if side == "r":
            x, y = outer[0][0] + P["ts"] / 2, (outer[0][1] + outer[2][1]) / 2
            r.poly(rect(x - 2.5, y - 2, x + 2.5, y + 10), "$metal", stroke="none")
        r.draw("side")
        r.draw()


def draw_professional(r, J, P):
    G = Geo(P)
    fx0, fx1, fh0, fh1 = G.frame()
    ox0, ox1, oh0, oh1 = G.opening()
    part(r, J, "body")
    r.poly(G.box(fx0, fx1, fh0, fh1, 0, 1), "$frame")
    r.poly(G.end(fx0, fh0, fh1, 0, 1), "$frame.shade")
    r.poly(G.top(fx0, fx1, fh1, 0, 1), "$frame.light")
    r.poly(G.face(ox0, ox1, oh0, oh1, 0), "$room")
    r.poly([G.pt(ox1, oh0, 0), G.pt(ox1, oh1, 0), G.pt(ox1, oh1, P["rec"]), G.pt(ox1, oh0, P["rec"])],
           "$frame.shade", stroke="none")
    r.poly([G.pt(ox0, oh0, 0), G.pt(ox1, oh0, 0), G.pt(ox1, oh0, P["rec"]), G.pt(ox0, oh0, P["rec"])],
           "$frame.shade", stroke="none")
    frame, sill = side_geo(J, P)
    r.draw("side").poly(frame, "$frame")
    D = J["_D"]
    r.poly(rect(D / 2 - D * 0.3, frame[0][1], D / 2, frame[2][1]), "$frame.shade", stroke="none")
    r.draw()
    part(r, J, "sash_side")
    r.draw("side")
    r.draw("out")
    r.draw("out@side")
    pane, x0, x1, y0, y1 = side_sash(J, P)
    r.poly(pane, "$frame")
    ym = y0 + (y1 - y0) * 0.46
    for a, b in ((y0 + 4, ym - 2), (ym + 2, y1 - 4)):
        r.poly(rect(x0 + 4, a, x1 - 4, b), "$glass.shade")
    r.draw()
    part(r, J, "sill")
    so, sp = P["so"], P["sp"]
    r.poly(G.box(fx0 - so, fx1 + so, 0, P["sh"], -sp, 0.3), "$frame")
    r.poly(G.end(fx0 - so, 0, P["sh"], -sp, 0.3), "$frame.shade")
    r.poly(G.top(fx0 - so, fx1 + so, P["sh"], -sp, 0.3), "$frame.light")
    r.draw("side").poly(sill, "$frame")
    r.poly(rect(sill[0][0], -P["sh"] * 0.35, sill[1][0], 0), "$frame.shade", stroke="none")
    r.draw()
    for side in ("l", "r"):
        part(r, J, f"sash_{side}")
        outer, panes = sash_rects(G, P, side)
        r.poly(outer, "$frame")
        for p in panes:
            (px0, py0), (px1, py1) = p[0], p[2]
            r.poly(p, "$glass")
            w, h = px1 - px0, py1 - py0
            r.poly([[px0 + w * 0.5, py1], [px1, py1], [px1, py0 + h * 0.62], [px0 + w * 0.5, py1]],
                   "$glass.shade", stroke="none")
            r.poly([[px0 + w * 0.14, py0 + h * 0.42], [px0 + w * 0.5, py0 + h * 0.08],
                    [px0 + w * 0.62, py0 + h * 0.08], [px0 + w * 0.14, py0 + h * 0.56]],
                   "$glass.light", stroke="none")
        if side == "r":
            x, y = outer[0][0] + P["ts"] / 2, (outer[0][1] + outer[2][1]) / 2
            r.rrect(x - 1.8, y - 2, 3.6, 12, 1.5, "$metal")
        r.draw("side")
        r.draw()


COLOURS = {
    "rounded": {"frame": "#fdfaf2", "glass": "#8fd0ff", "room": "#3d4f73", "metal": "#b8c4d2", "line": "#2e3644"},
    "simple": {"frame": "#fdfaf2", "glass": "#8fc4ff", "room": "#45557a", "metal": "#9aa3ad", "line": "#56606e"},
    "professional": {"frame": "#f6f4ef", "glass": "#a9cbe6", "room": "#505d73", "metal": "#9b9ea3",
                     "line": "#3c424b"},
}
VARIANTS = {
    "rounded": {"wood": {"frame": "#c98a4b", "line": "#4f2a0e"}},
    "simple": {"wood": {"frame": "#c98a4b", "line": "#6b4423"}},
    "professional": {"wood": {"frame": "#975f3c", "line": "#3c2618"}},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chunky soft-cornered toy window, flat bright glass",
        "simple": "crisp cut-card frame, a straight-chord shade on each pane",
        "professional": "slim real-ratio frame with colour edges, shaded glass with gloss streaks"}


def build(style: str) -> Rig:
    """One style of the window: the shared skeleton and metadata, that style's drawing, views and states."""
    P = PROPS[style]
    G = Geo(P)
    J = joints(G, P)
    r = Rig("Window", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("three_quarter", {})
    r.view("side", {"body": {"swap": "side"}, "sill": {"swap": "side"}, "sash_l": {"swap": "side"},
                    "sash_r": {"swap": "side"}, "sash_side": {"swap": "side"}})
    o = P["open"]
    r.state("closed", {"sash_l": {"scale_x": 1}, "sash_r": {"scale_x": 1}, "sash_side": {"scale_x": 1}})
    r.state("open", {"sash_l": {"scale_x": o}, "sash_r": {"scale_x": o}, "sash_side": {"scale_x": 1}})
    r.state("closed@side", {"sash_l": {"swap": "side", "scale_x": 1}, "sash_r": {"swap": "side", "scale_x": 1},
                            "sash_side": {"swap": "out", "scale_x": round((J["_D"] - 3) / P["sw"], 3)}})
    r.state("open@side", {"sash_l": {"swap": "side", "scale_x": 1}, "sash_r": {"swap": "side", "scale_x": 1},
                          "sash_side": {"swap": "out", "scale_x": 1}})
    for value, cols in VARIANTS[style].items():
        r.variant("colour", value, colours=cols)
    r.data["description"] = (f"{style.capitalize()} two-casement window on its sill, three-quarter view from the "
                             f"front: {LOOK[style]}; side view; states closed and open (both casements swing out "
                             "on their outer hinges, the dark room shows); colour variant wood.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23j", "window"),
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
        sheet.save(os.path.join(a.out, f"window-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
