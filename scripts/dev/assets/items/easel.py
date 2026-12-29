#!/usr/bin/env python3
""""easel" with its canvas in every style from one shared structure (Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the wooden legs and mast) + canvas (the stretched cloth, the part to paint on) + picture
  (what is painted so far) + tray (the ledge and the top clamp, in front of the canvas);
- ``PROPS``: per style the wood's thickness and the canvas's box;
- views: front (drawn), three_quarter and side: the canvas looks LEFT there, at a painter who stands on the left and
  faces right;
- states blank, part_painted, painted (a landscape): drawings of the picture part, one per view.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

import math  # noqa: E402

from outis_anim import Rig, bounds, even, fillet, shade_split, spline, thick  # noqa: E402

from _tool_kit import LINE_W, cli, facets, face, hull  # noqa: E402

META = dict(id="easel", name="easel", group="objects", subgroup="writing",
            tags=["easel", "canvas", "painting", "picture", "paint", "painter", "artist", "art", "studio"],
            kind="object", template="object_rigid", drawn="front", main="wood", tier=1,
            aliases=["painter's easel", "easel with canvas", "canvas", "painting easel"])

SKELETON = {"body": (None, 0, "body"), "canvas": ("body", 2, None), "picture": ("canvas", 3, None),
            "tray": ("body", 4, None)}
REAL_H = 170.0
H = 200.0

PROPS = {  # t wood thickness, cw / ch canvas, cy its bottom, leg = half the feet's spread
    "rounded": {"t": 13, "cw": 118, "ch": 92, "cy": -80, "leg": 52, "lean": 14, "slab": 13},
    "simple": {"t": 12, "cw": 118, "ch": 90, "cy": -82, "leg": 52, "lean": 14, "slab": 12},
    "professional": {"t": 8, "cw": 112, "ch": 86, "cy": -86, "leg": 50, "lean": 16, "slab": 7},
}
COLOURS = {
    "rounded": {"wood": "#d9893f", "canvas": "#fffaf0", "sky": "#8fcbff", "sun": "#ffd23f", "hill": "#5cc46a",
                "far": "#3f9e6a", "line": "#5a3414"},
    "simple": {"wood": "#d08c4a", "canvas": "#fffaf0", "sky": "#8fcbff", "sun": "#ffd23f", "hill": "#5cc46a",
               "far": "#3f9e6a", "line": "#855226"},
    "professional": {"wood": "#a9683f", "canvas": "#f8f5ee", "sky": "#a8cfe8", "sun": "#e2b843", "hill": "#6fae62",
                     "far": "#4b8565", "line": "#4a2d1a"},
}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, J[pid], parent=parent, std=std, z=z)


def bar(r, style, a, b, t, fill="$wood"):
    """One wooden bar from a to b."""
    if style == "rounded":
        r.capsule(a, b, t / 2, fill=fill)
    else:
        r.poly(thick([a, b], t, join="mitre", cap="butt"), fill)


def quad(P, view):
    """The canvas's corners: top left, top right, bottom right, bottom left."""
    w, y1, y0 = P["cw"] / 2, P["cy"], P["cy"] - P["ch"]
    if view == "three_quarter":  # its right edge nearer: taller and lower
        return [(-w * 0.72, y0 + 5), (w * 0.52, y0 - 4), (w * 0.52, y1 + 5), (-w * 0.72, y1 - 5)]
    return [(-w, y0), (w, y0), (w, y1), (-w, y1)]


def on_quad(q, u, v):
    """(u right, v down, 0-1) on the canvas."""
    top = [q[0][i] + (q[1][i] - q[0][i]) * u for i in (0, 1)]
    low = [q[3][i] + (q[2][i] - q[3][i]) * u for i in (0, 1)]
    return [round(top[i] + (low[i] - top[i]) * v, 2) for i in (0, 1)]


def picture(r, style, q, full):
    """The landscape: sky, sun and two hills; half done = the sky brushed in down to a ragged edge and the sun."""
    m = 0.06

    def put(pts, slot, smooth=False):
        pts = [on_quad(q, m + (1 - 2 * m) * u, m + (1 - 2 * m) * v) for u, v in pts]
        if style == "simple" or not smooth:
            r.poly(pts, slot, stroke="none")
        else:
            r.poly(even(fillet(pts, 3), 3), slot, stroke="none", smooth=True)
    sim = style == "simple"
    if full:
        put([(0, 0), (1, 0), (1, 1), (0, 1)], "$sky")
    elif sim:
        put([(0, 0), (1, 0), (1, 0.34), (0.8, 0.44), (0.62, 0.36), (0.42, 0.58), (0.22, 0.5), (0, 0.62)], "$sky")
    else:
        put([(0, 0), (1, 0), (1, 0.32), (0.9, 0.4), (0.78, 0.36), (0.66, 0.46), (0.52, 0.42), (0.4, 0.56),
             (0.26, 0.5), (0.12, 0.62), (0, 0.58)], "$sky", smooth=style == "rounded")
    c = 0.74, 0.22 if full else 0.2
    k = (q[1][0] - q[0][0]) / (r_h(q))
    rad = 0.13
    ring = facets(0, 0, 1, 1, 8 if sim else 24)
    put([(c[0] + x * rad / max(k, 0.6), c[1] + y * rad) for x, y in ring], "$sun")
    if not full:
        return

    def hill(ctrl, slot):
        top = ctrl if sim else spline(ctrl, per=6, closed=False)
        put([(min(1, max(0, u)), v) for u, v in top] + [(ctrl[-1][0], 1), (ctrl[0][0], 1)], slot)
    hill([(0.3, 0.72), (0.55, 0.5), (0.72, 0.46), (0.88, 0.52), (1, 0.62)], "$far")
    hill([(0, 0.56), (0.2, 0.52), (0.42, 0.62), (0.7, 0.8), (1, 0.84)], "$hill")


def r_h(q):
    return q[3][1] - q[0][1]


def shade_canvas(r, style, q):
    if style == "simple":
        _lit, low = shade_split([list(p) for p in q], on_quad(q, 0.66, 1.02), on_quad(q, 1.02, 0.5), least=5)
        if low:
            r.poly(low, "$canvas.shade", stroke="none")
    elif style == "professional":
        r.poly([on_quad(q, *p) for p in ((0.012, 0.955), (0.955, 0.955), (0.955, 0.012), (0.99, 0.012), (0.99, 0.99),
                                         (0.012, 0.99))], "$canvas.shade", stroke="none")


def frame_front(r, style, P, k=1.0, turn=False):
    """The three legs and the mast (``turn`` = seen three-quarter: the far leg shorter, the rear leg behind right)."""
    t, s = P["t"], P["leg"]
    foot = -t / 2 if style == "rounded" else 0.0
    if turn:
        bar(r, style, (6, -H * 0.8), (s * 1.12, foot - 9), t * 0.85, "$wood.shade")
        bar(r, style, (-6, -H + t), (-s * 0.94, foot - 6), t)
        bar(r, style, (2, -H + t), (s * 0.24, foot), t)
    else:
        bar(r, style, (0, -H * 0.8), (0, foot - 12), t * 0.85, "$wood.shade")
        bar(r, style, (-5, -H + t), (-s, foot), t)
        bar(r, style, (5, -H + t), (s, foot), t)
        y = -44
        w = s * (1 - (-y) / H) + 5 - t * 0.5
        bar(r, style, (-w, y), (w, y), t * 0.8)
    top = (-2 if turn else 0)
    bar(r, style, (top, -H + t / 2 if style == "rounded" else -H), (top, P["cy"]), t)


def ledge(r, style, P, view):
    """The tray under the canvas and the clamp on its top edge."""
    q = quad(P, view)
    t = P["t"]
    a, b = q[3], q[2]
    over = 7 if view == "front" else 5
    pts = [(a[0] - over, a[1] - 2), (b[0] + over, b[1] - 2), (b[0] + over, b[1] + t * 0.95), (a[0] - over, a[1] + t * 0.95)]
    hull(r, style, pts, "$wood", 5)
    if style != "rounded":
        d = t * 0.4
        face(r, style, [(a[0] - over + 1, a[1] + d), (b[0] + over - 1, b[1] + d), (b[0] + over - 1, b[1] + t * 0.95 - 1),
                        (a[0] - over + 1, a[1] + t * 0.95 - 1)], "$wood.shade", 0)
    c = on_quad(q, 0.5 if view == "front" else 0.58, 0)
    w = t * 1.1
    hull(r, style, [(c[0] - w, c[1] - t * 0.7), (c[0] + w, c[1] - t * 0.7), (c[0] + w, c[1] + t * 0.5),
                    (c[0] - w, c[1] + t * 0.5)], "$wood", 4)


def side_axis(P):
    """The front legs' line seen from the side: foot at the left, leaning back to the right."""
    a = math.radians(P["lean"])
    ux, uy = math.sin(a), -math.cos(a)

    def at(up, out=0.0):
        d = up / math.cos(a)
        return round(-30 + ux * d + uy * out, 2), round(uy * d - ux * out, 2)
    return at


def draw_side(r, J, style, P):
    t = P["t"]
    at = side_axis(P)
    foot = t / 2 if style == "rounded" else 0.0
    r.on("body", "side")
    bar(r, style, at(H * 0.86), (62, -foot), t * 0.9, "$wood.shade")
    if style == "rounded":
        bar(r, style, at(foot), at(H - foot), t)
    else:
        a, b = at(0), at(H)
        r.poly([[a[0] - t / 2, 0], [a[0] + t / 2, 0], [b[0] + t / 2, b[1]], [b[0] - t / 2, b[1]]], "$wood")
    y0, y1, d, s = -P["cy"], -P["cy"] + P["ch"], t / 2 - 1, P["slab"]
    r.on("canvas", "side")
    hull(r, style, [at(y0, d), at(y1, d), at(y1, d + s), at(y0, d + s)], "$canvas", 3)
    if style != "rounded":
        face(r, style, [at(y0 + 1, d + 1), at(y1 - 1, d + 1), at(y1 - 1, d + s * 0.4), at(y0 + 1, d + s * 0.4)],
             "$canvas.shade", 0)
    r.on("tray", "side")
    e = d + s + 11
    hull(r, style, [at(y0 - t * 0.9, -d), at(y0 + 1, -d), at(y0 + 1, e), at(y0 - t * 0.9, e)], "$wood", 4)
    hull(r, style, [at(y1 - 3, -d), at(y1 + t * 0.8, -d), at(y1 + t * 0.8, d + s + 3), at(y1 - 3, d + s + 3)],
         "$wood", 3)
    for name in ("side", "part@side", "full@side"):  # edge on: no picture to see
        r.on("picture", name)
    r.draw()


def draw(r, J, style, P):
    for pid in SKELETON:
        part(r, J, pid)
    for view in ("front", "three_quarter"):
        name = None if view == "front" else view
        q = quad(P, view)
        r.on("body", name)
        frame_front(r, style, P, turn=view != "front")
        r.on("canvas", name)
        if view != "front":  # the stretcher's thickness at the near edge
            e = P["slab"] * 0.75
            hull(r, style, [q[1], (q[1][0] + e, q[1][1] + 3), (q[2][0] + e, q[2][1] - 2), q[2]], "$canvas.shade", 1)
        hull(r, style, q, "$canvas", 4)
        shade_canvas(r, style, q)
        r.on("tray", name)
        ledge(r, style, P, view)
        for state, full in (("part", False), ("full", True)):
            r.on("picture", state + (f"@{view}" if name else ""))
            picture(r, style, q, full)
        if name:
            r.on("picture", view)
    draw_side(r, J, style, P)


LOOK = {"rounded": "fat soft wooden bars", "simple": "straight cut-card bars and a flat faceted sun",
        "professional": "slim real-ratio bars and a tidy little landscape"}


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Easel", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    mid = [0.0, P["cy"] - P["ch"] / 2]
    J = {"body": [0.0, 0.0], "canvas": mid, "picture": list(mid), "tray": [0.0, float(P["cy"])]}
    draw(r, J, style, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), 1), "d": 75}, **META)
    at = side_axis(P)
    c, tr = at(-mid[1], P["t"] / 2 + P["slab"]), at(-P["cy"], P["t"] / 2 + P["slab"])
    r.view("front", {})
    for view, px, tx in (("three_quarter", -6.0, 0.0), ("side", c[0], tr[0])):
        r.view(view, {"body": {"swap": view}, "canvas": {"swap": view, "joint_x": px},
                      "picture": {"swap": view, "joint_x": px}, "tray": {"swap": view, "joint_x": tx}})
    for name, art in (("blank", ""), ("part_painted", "part"), ("painted", "full")):
        r.state(name, {"picture": {"swap": art or "plain"}})
        r.state(f"{name}@three_quarter", {"picture": {"swap": f"{art}@three_quarter" if art else "three_quarter"}})
        r.state(f"{name}@side", {"picture": {"swap": f"{art}@side" if art else "side"}})
    r.data["description"] = (f"{style.capitalize()} painter's easel with a canvas on it, {REAL_H:g} cm tall: "
                             f"{LOOK[style]}. States blank, part_painted (sky and sun), painted (hills under a sunny "
                             "sky). Views front, three_quarter and side: there the canvas looks left, so the painter "
                             "stands on its left facing right. Reach for part canvas to paint; tray = the ledge.")
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
