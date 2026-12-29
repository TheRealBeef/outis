#!/usr/bin/env python3
"""Flight map screen in every style: a room fixture (kit: _fixture.py, guide: Making interiors).

A bulkhead screen with the moving map: sea, two coasts, the dashed route with a plane on it, a progress bar.
Real size 88 x 56 cm, mounted 118 cm up.

    python scripts/dev/assets/items/flight_screen.py --save
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, slab, run  # noqa: E402


def box(r, style, x, y, w, h, fill, **kw):
    """A small plain block (rounded: soft corners)."""
    r.rrect(x, y, w, h, min(3.0, w / 2, h / 2) if style == "rounded" else 0, fill, **kw)


META = dict(id="flight_screen", name="flight map screen", group="objects", subgroup="household",
            tags=["flight map", "flight screen", "moving map", "seat screen", "bulkhead screen", "route map", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 56, "w": 88, "d": 6}, drawn="front",
            main="frame", tier=2, aliases=["flight map", "in flight screen"])

SKELETON = {"body": (None, 0, "body"), "plane": ("body", 1, None)}

PROPS = {
    "rounded": {"W": 220, "H": 140, "f": 13, "bar": 16, "k": 1.25, "r": 14},
    "simple": {"W": 220, "H": 140, "f": 11, "bar": 15, "k": 1.2, "r": 5},
    "professional": {"W": 220, "H": 140, "f": 7, "bar": 14, "k": 1.1, "r": 3},
}

COLOURS = {
    "rounded": {"frame": "#4c5a6b", "sea": "#5bb8f5", "land": "#7fd08c", "route": "#ffd84d", "plane": "#ffffff",
                "bar": "#2f3b4a", "line": "#232c38"},
    "simple": {"frame": "#445263", "sea": "#3fa4ea", "land": "#5fbf74", "route": "#ffcf33", "plane": "#ffffff",
               "bar": "#2a3542", "line": "#26313e"},
    "professional": {"frame": "#3b434c", "sea": "#33699a", "land": "#6b9a6c", "route": "#e6c35c", "plane": "#f4f5f6",
                     "bar": "#252b32", "line": "#1f252b"},
}


def _route(P, u):
    w = P["W"] - 2 * P["f"]
    x0, x1, base, up = -w * 0.36, w * 0.36, -P["H"] * 0.4, P["H"] * 0.3
    return x0 + (x1 - x0) * u, base - up * 4 * u * (1 - u)


def joints(P):
    return {"body": (0.0, 0.0), "plane": _route(P, 0.56)}


def _body(r, style, P):
    W, H, f, b = P["W"], P["H"], P["f"], P["bar"]
    r.rrect(-W / 2, -H, W, H, P["r"], "$frame")
    x, y, w, h = -W / 2 + f, -H + f, W - 2 * f, H - 2 * f
    box(r, style, x, y, w, h - b, "$sea")
    m = h - b
    poly(r, style, [[x + 1, y + m * 0.3], [x + w * 0.13, y + m * 0.24], [x + w * 0.22, y + m * 0.5], [x + w * 0.17, y + m * 0.7],
                    [x + w * 0.25, y + m - 1], [x + 1, y + m - 1]], "$land", rad=5.0, stroke="none")
    poly(r, style, [[x + w - 1, y + 1], [x + w * 0.72, y + 1], [x + w * 0.8, y + m * 0.28], [x + w * 0.76, y + m * 0.6],
                    [x + w * 0.86, y + m * 0.86], [x + w - 1, y + m * 0.9]], "$land", rad=5.0, stroke="none")
    t = {"rounded": 6.0, "simple": 5.8, "professional": 3.6}[style]
    n = 11
    for i in range(n):
        a, c = _route(P, i / n), _route(P, (i + 0.55) / n)
        r.line([list(a), list(c)], "$route", t, smooth=False)
    for u in (0.0, 1.0):
        r.circle(*_route(P, u), t * 1.4, "$route", stroke_width=LINE_W[style] * 0.6)
    box(r, style, x, y + m, w, b, "$bar", stroke="none")
    box(r, style, x + 8, y + m + b / 2 - 3, w - 16, 6, "$frame.light", stroke="none")
    box(r, style, x + 8, y + m + b / 2 - 3, (w - 16) * 0.56, 6, "$route", stroke="none")
    if style == "professional":
        poly(r, style, [[x + 2, y + 2], [x + w * 0.2, y + 2], [x + 2, y + m * 0.24]], "$sea.light", stroke="none")


def _plane(r, style, P):
    """Plan view, nose to the right."""
    cx, cy = _route(P, 0.56)
    k = P["k"]
    half = [[24, 0], [19, -3.6], [7, -4], [-4, -21], [-10, -21], [-4.5, -4], [-15, -3.4], [-20, -9.5], [-24, -9.5], [-21, 0]]
    pts = half + [[a, -b] for a, b in reversed(half[1:-1])]
    poly(r, style, [[cx + a * k, cy + b * k] for a, b in pts], "$plane", rad=2.0, **({"stroke_width": 2}))
    if style != "rounded":
        poly(r, style, [[cx + a * k, cy + b * k] for a, b in ([19, 3], [7, 3.2], [-3, 16], [-6, 16], [-2, 3], [-19, 2.4], [-19, 0.6],
                                                     [20, 0.6])], "$plane.shade", stroke="none")


DRAW = (("body", _body), ("plane", _plane))


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig('Flight map screen', "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    for pid, draw in DRAW:
        part(r, J, pid)
        draw(r, style, P)
    r.view("front", {})
    r.data["description"] = f"{style.capitalize()} flight map screen seen front-on: a dark frame, a blue sea between two green coasts, a dashed yellow route with a white plane on it and a progress bar under the map. Room fixture: hangs on a wall."
    return r


if __name__ == "__main__":
    sys.exit(run('flight_screen', build))
