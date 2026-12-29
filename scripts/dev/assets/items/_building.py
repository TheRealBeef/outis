"""Shared kit for building fronts (cafe, restaurant, library, workshop): geometry, signs, the build + command line.
Structure only: each item script keeps its own SKELETON / PROPS / COLOURS and one ``draw_<style>`` per style.

Rig coords: y down, ground at y 0; light from the top left (shade lower right).
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from _fixture import LINE_W  # noqa: E402
from _rounded import rpoly  # noqa: E402,F401
from outis_anim import Rig, bounds, chord_split, thick  # noqa: E402


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def ngon(cx, cy, rx, ry=None, n=10):
    ry = rx if ry is None else ry
    return [(cx + rx * math.cos(2 * math.pi * (i + .5) / n), cy + ry * math.sin(2 * math.pi * (i + .5) / n))
            for i in range(n)]


def arch(x0, x1, y0, y1, rise, n=8):
    """A window or door with an arched top: the arch ``rise`` high over the straight sides."""
    cx, hw = (x0 + x1) / 2, (x1 - x0) / 2
    return [(x0, y1)] + [(cx - hw * math.cos(math.pi * i / n), y0 + rise - rise * math.sin(math.pi * i / n))
                         for i in range(n + 1)] + [(x1, y1)]


class Cut:
    """Simple's one straight light line over the whole front: a face is cut into its lit and its shade piece."""

    def __init__(self, r, a, b):
        self.r, self.a, self.b = r, a, b

    def low(self, p):
        a, b = self.a, self.b
        return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) > 0

    def __call__(self, pts, fill, least=6, lit=True):
        for pc in [p for p in chord_split(pts, self.a, self.b, least) if p] or [pts]:
            c = (sum(p[0] for p in pc) / len(pc), sum(p[1] for p in pc) / len(pc))
            if self.low(c):
                self.r.poly(pc, f"{fill}.shade", stroke="none")
            elif lit:
                self.r.poly(pc, fill, stroke="none")


def stripes(x0, x1, y0, y1, n, flare=0.0, drop=0.0):
    """An awning's stripes: n quads from the wall edge (y0) to the front edge (y1, ``flare`` wider each side), each
    with a ``drop`` deep point."""
    out, c, h = [], (x0 + x1) / 2, (x1 - x0) / 2
    for i in range(n):
        a, b = -1 + 2 * i / n, -1 + 2 * (i + 1) / n
        low = [(c + b * (h + flare), y1), (c + a * (h + flare), y1)]
        if drop:
            low.insert(1, (c + (a + b) / 2 * (h + flare), y1 + drop))
        out.append([(c + a * h, y0), (c + b * h, y0)] + low)
    return out


def fork(cx, y0, y1, w):
    """A fork, tines up, as one outline."""
    t, s = w * .22, w * .17
    x = cx - w / 2
    d = y0 + w * .95
    pts = []
    for i in range(3):
        a = x + i * (t + s)
        pts += [(a, d if i else d + w * .3), (a, y0), (a + t, y0), (a + t, d if i < 2 else d + w * .3)]
    h = w * .15
    return pts + [(cx + h, d + w * .72), (cx + h * 1.15, y1), (cx - h * 1.15, y1), (cx - h, d + w * .72)]


def knife(cx, y0, y1, w):
    """A table knife, blade up, its edge to the right, as one outline."""
    h, m = w * .3, y0 + (y1 - y0) * .55
    return [(cx - h, y0), (cx + h * .5, y0 + w * .25), (cx + h * 1.2, y0 + w * .9), (cx + h * 1.2, m), (cx + h * .5, m),
            (cx + h * .6, y1), (cx - h, y1)]


def cog(cx, cy, rad, teeth=8, depth=.24, n=1):
    out = []
    for i in range(teeth):
        a = 2 * math.pi * i / teeth
        for da, k in ((-.30, 1 - depth), (-.19, 1), (.19, 1), (.30, 1 - depth)):
            t = a + da * 2 * math.pi / teeth * 1.2
            out.append((cx + rad * k * math.sin(t), cy - rad * k * math.cos(t)))
    return out


def spanner(cx, cy, length, w, deg=45):
    """An open-ended spanner, jaws up, leaning ``deg`` to the right."""
    h, k = length / 2, w / 2
    pts = [(-k, h), (-k, -h + w * 2.2), (-w * 1.15, -h + w * 1.5), (-w * 1.15, -h + w * .3), (-w * .5, -h),
           (-w * .5, -h + w), (w * .5, -h + w), (w * .5, -h), (w * 1.15, -h + w * .3), (w * 1.15, -h + w * 1.5),
           (k, -h + w * 2.2), (k, h)]
    s, c = math.sin(math.radians(deg)), math.cos(math.radians(deg))
    return [(cx + x * c - y * s, cy + x * s + y * c) for x, y in pts]


def book(cx, base, hw, h, sag=5.0, n=6):
    """An open book standing on ``base``: (cover, left page, right page); the page tops curve down to the spine."""
    def page(s, m=0.0):
        top = [(cx + s * (hw - m) * i / n, base - h + m + sag * (1 - math.sin(math.pi * (.16 + .62 * i / n))))
               for i in range(n + 1)]
        return [(cx, base - 4 - m)] + top + [(cx + s * (hw - m), base - 7 - m)]
    cover = [(cx - hw - 3, base - h + 3), (cx + hw + 3, base - h + 3), (cx + hw + 3, base - 2), (cx + 6, base),
             (cx - 6, base), (cx - hw - 3, base - 2)]
    return cover, page(-1), page(1)


def cup(r, style, cx, cy, s, fill, steam=True, hole=None):
    """A coffee cup with its saucer and two wisps of steam, about 2 s wide (stroke none: a sign's picture)."""
    kw = {"stroke": "none"}
    if style == "simple":
        r.poly([(cx - .72 * s, cy - .3 * s), (cx + .5 * s, cy - .3 * s), (cx + .34 * s, cy + .5 * s),
                (cx - .56 * s, cy + .5 * s)], fill, **kw)
        r.poly(thick([(cx + .42 * s, cy - .14 * s), (cx + .84 * s, cy - .14 * s), (cx + .7 * s, cy + .27 * s),
                      (cx + .34 * s, cy + .27 * s)], .2 * s, join="mitre", cap="butt"), fill, **kw)
        r.poly(rect(cx - .8 * s, cy + .6 * s, cx + .6 * s, cy + .9 * s), fill, **kw)
    else:
        r.path(f"M {cx - .72 * s} {cy - .3 * s} L {cx + .5 * s} {cy - .3 * s} Q {cx + .5 * s} {cy + .5 * s} "
               f"{cx + .08 * s} {cy + .5 * s} L {cx - .3 * s} {cy + .5 * s} Q {cx - .72 * s} {cy + .5 * s} "
               f"{cx - .72 * s} {cy - .3 * s} Z", fill, **kw)
        r.poly(thick([(cx + .42 * s + .36 * s * math.sin(t), cy + .02 * s - .23 * s * math.cos(t))
                      for t in [math.pi * i / 8 for i in range(9)]], .17 * s), fill, **kw)
        r.rrect(cx - .8 * s, cy + .6 * s, 1.4 * s, .2 * s, .1 * s, fill, **kw)
    if steam:
        for dx in (-.36, .14):
            x, y = cx + dx * s, cy - .46 * s
            if style == "simple":
                pts = [(x, y), (x + .13 * s, y - .16 * s), (x, y - .32 * s), (x + .13 * s, y - .48 * s)]
            else:
                pts = [(x + .1 * s * math.sin(i * math.pi / 3), y - .42 * s * i / 6) for i in range(7)]
            r.poly(thick(pts, .17 * s, join="mitre" if style == "simple" else "round",
                         cap="butt" if style == "simple" else "round"), fill, **kw)


def maker(r, skeleton, J):
    """part(pid): picks a part of the shared skeleton."""
    def part(pid):
        parent, z = skeleton[pid]
        return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)
    return part


def finish(mod, style):
    """One item script's rig in one style: its skeleton, drawing, metadata, states closed / open, lights variant."""
    r = Rig(mod["META"]["name"].capitalize(), "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=mod["COLOURS"][style])
    r.asset(style=style, **mod["META"])
    P = mod["PROPS"][style]
    mod["DRAW"][style](r, maker(r, mod["SKELETON"], mod["joints"](P)), P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": mod["REAL_H"], "w": round(mod["REAL_H"] * (x1 - x0) / (y1 - y0), -1)})
    r.view("side", {})
    for name, pose in mod["STATES"].items():
        r.state(name, pose)
    r.variant("lights", "on", colours=mod["LIGHTS"][style])
    r.data["description"] = f"{style.capitalize()} {mod['ABOUT'].format(look=mod['LOOK'][style])}"
    return r
