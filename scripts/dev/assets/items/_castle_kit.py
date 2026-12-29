"""Shared pieces of the castle hall fixtures (hearth, throne, banner, window, door, feast table, armour ...): the rig start,
stone courses, pointed and round arches, a heater shield. Drawn front-on with the room fixture kit (_fixture.py)."""
from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig, fillet, shade_split, soft  # noqa: E402

from _fixture import LINE_W, poly  # noqa: E402


def by(style, rounded, simple, professional):
    return {"rounded": rounded, "simple": simple, "professional": professional}[style]


def start(meta, style, colours, text):
    r = Rig(meta["name"].capitalize(), "object", line={"colour": "$line", "width": LINE_W[style]}, colours=colours[style])
    r.asset(style=style, **{"group": "objects", "subgroup": "household", "kind": "object", "template": "object_rigid",
                            "drawn": "front", "tier": 2, **meta})
    r.data["description"] = f"{style.capitalize()} {text}"
    r.view("front", {})
    r.part("body", [0.0, 0.0], std="body", z=0)
    return r


def curve(p0, p1, p2, n=10):
    """Points of a quadratic curve, both ends included."""
    return [[(1 - t) ** 2 * p0[k] + 2 * (1 - t) * t * p1[k] + t * t * p2[k] for k in (0, 1)]
            for t in (i / n for i in range(n + 1))]


def round_arch(w, foot, top, rise):
    """Outline round x 0: straight sides from ``foot`` up, an elliptic head ``rise`` high ending at ``top``."""
    a, c = w / 2, top + rise
    return [[-a, foot], *[[-a * math.cos(math.pi * i / 20), c - rise * math.sin(math.pi * i / 20)] for i in range(21)],
            [a, foot]]


def lancet(cx, w, foot, top, rise):
    """A pointed (gothic) arch outline centred on cx."""
    a, c = w / 2, top + rise
    left = curve([cx - a, c], [cx - a * 0.86, c - rise * 0.66], [cx, top], 8)
    return [[cx - a, foot], *left, *[[2 * cx - x, y] for x, y in reversed(left[:-1])], [cx + a, foot]]


def heater(cx, top, w, h):
    """A heater shield outline: flat top, sides curving to the point."""
    a = w / 2
    left = curve([cx - a, top + h * 0.36], [cx - a * 0.92, top + h * 0.78], [cx, top + h], 8)
    return [[cx - a, top], *left, *[[2 * cx - x, y] for x, y in reversed(left[:-1])], [cx + a, top]]


def chord(r, style, pts, fill, least=6.0):
    """The simple style's one straight shade cut, lower right of an outline's box."""
    if style != "simple":
        return
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    _lit, dark = shade_split(pts, (min(xs) + w * 0.55, max(ys) + 2), (max(xs) + 2, min(ys) + h * 0.45), least=least)
    if dark:
        r.poly([list(q) for q in dark], f"{fill}.shade", stroke="none")


def courses(r, style, y0, y1, rows, fill, span, block=2.0):
    """Masonry from y0 down to y1; ``span(y)`` = the (left, right) pairs of masonry at y. Rounded / simple: a few single
    stones a tone darker or lighter; professional: every joint as a thin strip."""
    rh = (y1 - y0) / rows
    bw = rh * block
    t = 4.2
    for i in range(rows):
        top = y0 + i * rh
        for j, (a, b) in enumerate(span(top + rh * 0.5)):
            if style != "professional":
                w, h = min(bw * 0.8, (b - a) * 0.62), rh * 0.56
                if (i + j) % 2 == 0:
                    x = a + 7 if (i // 2 + j) % 2 == 0 else b - 7 - w
                    r.rect(x, top + rh * 0.22, w, h, f"{fill}.shade", r=5 if style == "rounded" else 0, stroke="none")
                continue
            if i:
                a2, b2 = next(((p, q) for p, q in span(top) if p <= (a + b) / 2 <= q), (a, b))
                r.rect(a2 + 4, top - t / 2, b2 - a2 - 8, t, f"{fill}.shade", stroke="none")
            m = (a + b) / 2 + (bw / 2 if i % 2 else 0.0)
            q = m - math.ceil((m - a) / bw) * bw
            while q < b:
                if a + bw * 0.22 < q < b - bw * 0.22:
                    r.rect(q - t / 2, top + t / 2 + (0 if i else 2), t, rh - t, f"{fill}.shade", stroke="none")
                q += bw


def finish(r, style):
    """Rounded: every stroked outline still sharp gets its corners filleted (all drawings)."""
    if style != "rounded":
        return r
    for sh in r.shapes(swaps=True):
        if sh.get("shape") == "poly" and not sh.get("smooth") and sh.get("stroke") != "none" and not sh.get("holes"):
            pts = sh["points"]
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            rad = min(6.0, 0.3 * min(max(xs) - min(xs), max(ys) - min(ys)))
            if len(pts) > 12:  # a curve with a few corners: resampled and smoothed
                sh["points"], sh["smooth"] = [[round(x, 2), round(y, 2)] for x, y in soft(pts, rad, 44)], True
            else:
                sh["points"] = [[round(x, 2), round(y, 2)] for x, y in fillet(pts, rad, 12)]
    return r


def outline(r, style, pts, fill, rad=5.0, **kw):
    """A straight-edged outline in the style (rounded: soft corners)."""
    return poly(r, style, pts, fill, rad=rad, **kw)
