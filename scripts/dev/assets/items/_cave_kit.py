"""Shared kit for cave fixtures (cave_wall, cave_mouth, cave_painting, stalactites, stalagmites, campfire,
crystal_cluster): rock lumps and dripstone cones, one construction per style. Rounded = soft fat blobs with a soft
lower-right shade, simple = cut-card facets with one straight-chord shade, professional = broken outlines with a lit
top-left face, a shaded right face and fine cracks. 1 unit = 1 cm, y down, light from the top left.
"""
from __future__ import annotations

import math

from outis_anim import clip, convex, fillet, soft, split_pieces

ROCK = {"rounded": "#a3948c", "simple": "#9c8b80", "professional": "#8d8078"}
REAR = {"rounded": "#857870", "simple": "#7d6e64", "professional": "#6f635c"}  # rock further back, in the dark
INK = {"rounded": "#3a2f2b", "simple": "#5a4b43", "professional": "#3b3430"}


def jag(pts, k=0.05, keep_ground=True):
    """A broken edge: every long edge gets two extra corners pushed in / out by turns (deterministic)."""
    out, n = [], len(pts)
    for i, (x0, y0) in enumerate(pts):
        x1, y1 = pts[(i + 1) % n]
        out.append((x0, y0))
        d = math.hypot(x1 - x0, y1 - y0)
        if d < 26 or (keep_ground and abs(y0) < 0.5 and abs(y1) < 0.5):
            continue
        nx, ny = (y1 - y0) / d, -(x1 - x0) / d
        s = 1 if i % 2 else -1
        for t, a in ((0.34, 1.0), (0.68, -0.7)):
            j = min(7.0, d * k) * a * s
            y = y0 + (y1 - y0) * t + ny * j
            out.append((x0 + (x1 - x0) * t + nx * j, min(0.0, y) if keep_ground else y))
    return out


def outline(style, pts, rad=16.0, keep_ground=True):
    if style == "rounded":
        got = [tuple(q) for q in soft(pts, rad, count=72)]
        return [(x, min(0.0, y)) for x, y in got] if keep_ground else got
    if style == "simple":
        return [tuple(q) for q in pts]
    return [tuple(q) for q in fillet(jag(pts, keep_ground=keep_ground), 1.5)]


def patch(r, pts, hull, fill):
    for pc in split_pieces(clip(hull, convex(pts))):
        r.poly(pc, fill, stroke="none")


def lump(r, style, pts, fill="$rock", rad=16.0, shade=True, keep_ground=True, crack=False):
    """One rock mass (outline + shade)."""
    hull = outline(style, pts, rad, keep_ground)
    r.poly(hull, fill, **({"smooth": True} if style == "rounded" else {}))
    if not shade:
        return hull
    x0, x1 = min(p[0] for p in hull), max(p[0] for p in hull)
    y0, y1 = min(p[1] for p in hull), max(p[1] for p in hull)
    w, h = x1 - x0, y1 - y0
    if style == "rounded":
        patch(r, [(x0 + w * .98 + w * .36 * math.cos(a), y0 + h * .8 + h * .56 * math.sin(a))
                  for a in (math.tau * i / 40 for i in range(40))], hull, f"{fill}.shade")
        return hull
    if style == "simple":
        patch(r, [(x0 + w * .58, y0 - 9), (x0 + w * .72, y1 + 9), (x1 + 9, y1 + 9), (x1 + 9, y0 - 9)], hull,
              f"{fill}.shade")
        return hull
    patch(r, [(x0 - 9, y0 - 9), (x0 + w * .62, y0 - 9), (x0 + w * .42, y0 + h * .15), (x0 + w * .16, y0 + h * .34),
              (x0 - 9, y0 + h * .4)], hull, f"{fill}.light")
    patch(r, [(x0 + w * .74, y0 - 9), (x0 + w * .64, y0 + h * .45), (x0 + w * .8, y1 + 9), (x1 + 9, y1 + 9),
              (x1 + 9, y0 - 9)], hull, f"{fill}.shade")
    if crack:
        cx, cy = x0 + w * .4, y0 + h * .4
        r.poly([(cx, cy), (cx + 5, cy - 1), (cx + 1, cy + h * .14), (cx + 9, cy + h * .27), (cx - 5, cy + h * .15)],
               f"{fill}.shade", stroke="none")
    return hull


def cone(r, style, x, y, length, w, down=True, fill="$rock", lean=0.0, shade=True):
    """A dripstone cone from its base (x, y): down = stalactite, up = stalagmite; ``w`` its width at the base."""
    s = 1 if down else -1
    tip = {"rounded": .2, "simple": .1, "professional": .07}[style] * w

    def q(a, t):
        return x + a * w + lean * t * t, y + s * length * t
    if style == "rounded":
        pts = [q(-.5, 0), q(-.36, .3), q(-.25, .62), (q(0, 1)[0] - tip, q(0, .93)[1]), q(0, 1),
               (q(0, 1)[0] + tip, q(0, .93)[1]), q(.25, .62), q(.36, .3), q(.5, 0)]
        rad = w * .12
    elif style == "simple":
        pts = [q(-.5, 0), q(-.3, .42), (q(0, 1)[0] - tip, q(0, 1)[1]), (q(0, 1)[0] + tip, q(0, 1)[1]), q(.3, .42),
               q(.5, 0)]
        rad = 0
    else:
        pts = [q(-.5, 0), q(-.36, .13), q(-.38, .18), q(-.25, .4), q(-.27, .45), q(-.13, .74),
               (q(0, 1)[0] - tip, q(0, 1)[1]), (q(0, 1)[0] + tip, q(0, 1)[1]), q(.14, .7), q(.27, .4), q(.25, .35),
               q(.37, .15), q(.5, 0)]
        rad = 0
    hull = [tuple(p) for p in soft(pts, rad, count=48)] if style == "rounded" else pts
    r.poly(hull, fill, **({"smooth": True} if style == "rounded" else {}))
    if not shade:
        return hull
    if style == "rounded":
        patch(r, [q(.2, 0), q(.17, .3), q(.12, .62), q(.1, .9), (q(0, 1)[0] + w, q(0, .9)[1]), q(1.0, 0)], hull,
              f"{fill}.shade")
    else:
        dark = [q(.1, 0), q(.06, .45), q(.0, 1), (q(0, 1)[0] + w, q(0, 1)[1]), q(1.0, 0)]
        patch(r, dark, hull, f"{fill}.shade")
        if style == "professional":
            r.poly([q(-.3, .08), q(-.19, .08), q(-.12, .5), q(-.15, .5)], f"{fill}.light", stroke="none")
    return hull
