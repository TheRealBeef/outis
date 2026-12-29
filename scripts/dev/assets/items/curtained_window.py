#!/usr/bin/env python3
"""curtained_window (a window between two long curtains on a rail) in every style. Drawn front-on; states open (the
curtains tied back, sky and roofs in the panes) and closed (drawn together). Real size 145 x 145 cm; wall item.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/curtained_window.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="curtained_window", name="curtained window", group="objects", subgroup="household",
            tags=["curtained window", "window", "curtains", "drapes", "curtain rail", "hotel room", "bedroom",
                  "living room", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 145, "w": 145, "d": 12}, drawn="front",
            main="curtain", tier=2, aliases=["curtains", "drapes", "window with curtains"])
# W rail width, H height, C curtain width at the top, N at the tie, t the rail's thickness, f the frame's
PROPS = {"rounded": {"W": 196, "H": 200, "C": 54, "N": 30, "t": 8, "f": 9},
         "simple": {"W": 196, "H": 200, "C": 54, "N": 28, "t": 6, "f": 8},
         "professional": {"W": 196, "H": 200, "C": 52, "N": 26, "t": 4.5, "f": 6}}
COLOURS = {
    "rounded": {"curtain": "#e0605a", "tie": "#ffd23f", "frame": "#fff8ea", "glass": "#8fd0ff", "roof": "#7f93b8",
                "metal": "#b98a3e", "line": "#3a2c22"},
    "simple": {"curtain": "#d5534e", "tie": "#f2c43c", "frame": "#fdfaf2", "glass": "#8fc4ff", "roof": "#7488b0",
               "metal": "#a87b35", "line": "#5a3f34"},
    "professional": {"curtain": "#a8443f", "tie": "#d6ac4a", "frame": "#f4f1ea", "glass": "#a9cbe6",
                     "roof": "#7d8ba3", "metal": "#a58448", "line": "#3d2f2a"},
}


def _drape(r, style, side, P):
    """One tied-back curtain: full at the rail, gathered at the tie, flaring to the hem at y 0."""
    H, C, N, half = P["H"], P["C"], P["N"], P["W"] / 2 - 8
    top, tie = -H + 8, -H * 0.36

    def X(v):
        return side * (half - v)
    if style == "simple":
        pts = [[X(0), top], [X(C), top], [X(C * 0.86), top + (tie - top) * 0.55], [X(N), tie], [X(C * 0.72), 0], [X(0), 0]]
        r.poly(pts, "$curtain")
        r.poly([[X(1.5), top + 2], [X(13), top + 2], [X(9), tie], [X(15), -1.5], [X(1.5), -1.5]], "$curtain.shade",
               stroke="none")
        r.poly([[X(C * 0.5), top + 2], [X(C * 0.68), top + 2], [X(N * 0.78), tie], [X(N * 0.6), tie]],
               "$curtain.shade", stroke="none")
    else:
        r.path(f"M {X(0)} {top} L {X(C)} {top} C {X(C)} {top + (tie - top) * .5} {X(N + 6)} {tie - 26} {X(N)} {tie} "
               f"C {X(N + 5)} {tie + 18} {X(C * .74)} {tie * .5} {X(C * .74)} 0 L {X(0)} 0 Z", "$curtain")
        folds = ((0.3, 0.3), (0.62, 0.58)) if style == "rounded" else ((0.2, 0.2), (0.44, 0.42), (0.7, 0.66))
        w = 5 if style == "rounded" else 3.5
        for a, b in folds:
            r.path(f"M {X(C * a)} {top + 3} L {X(C * a + w)} {top + 3} C {X(C * a + w)} {top + 60} {X(N * b + 3)} "
                   f"{tie - 30} {X(N * b + 1)} {tie} C {X(N * b)} {tie - 30} {X(C * a)} {top + 60} {X(C * a)} "
                   f"{top + 3} Z", "$curtain.shade", stroke="none")
            r.path(f"M {X(N * b)} {tie} C {X(N * b + 2)} {tie * .6} {X(C * .7 * b)} {tie * .5} {X(C * .7 * b)} -3 "
                   f"L {X(C * .7 * b + w)} -3 C {X(C * .7 * b + w)} {tie * .5} {X(N * b + 4)} {tie * .6} {X(N * b)} "
                   f"{tie} Z", "$curtain.shade", stroke="none")
    x0 = min(X(-1), X(N + 2))
    slab(r, style, x0, tie - 5, N + 3, 10, "$tie", shade=False)


def _drawn(r, style, side, P):
    """One curtain drawn across its half, straight folds to the hem."""
    H, half = P["H"], P["W"] / 2 - 8
    top = -H + 8
    x = 0 if side > 0 else -half
    slab(r, style, x, top, half, -top, "$curtain", shade=False)
    n, w = (3, 6) if style == "rounded" else (4, 8 if style == "simple" else 4)
    for i in range(n):
        fx = x + half * (i + 0.75) / n - w
        r.rect(fx, top + 6, w, -top - 12, "$curtain.shade", r=3 if style == "rounded" else 0, stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, t, f = P["W"], P["H"], P["t"], P["f"]
    r = Rig("Curtained window", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    fw, y0, y1 = W * 0.76, -H + 18, -26
    slab(r, style, -fw / 2, y0, fw, y1 - y0, "$frame", shade=False)
    pw, ph = (fw - 3 * f) / 2, y1 - y0 - 2 * f
    skyline = {-1: ((0.42, 0.26), (0.7, 0.4), (1.0, 0.3)), 1: ((0.3, 0.46), (0.62, 0.32), (1.0, 0.22))}
    for s in (-1, 1):
        px = -fw / 2 + f if s < 0 else f / 2
        py = y0 + f
        r.rect(px, py, pw, ph, "$glass", r=4 if style == "rounded" else 0)
        a, base = px + 1.5, py + ph - 1.5
        pts, last = [[a, base]], a
        for end, up in skyline[s]:
            x = px + 1.5 + (pw - 3) * end
            pts += [[last, base - ph * up], [x, base - ph * up]]
            last = x
        r.poly(pts + [[last, base]], "$roof", stroke="none")
        if style != "rounded":
            r.poly([[px + pw * .55, py + 3], [px + pw * .8, py + 3], [px + pw * .5, py + ph * .4],
                    [px + pw * .25, py + ph * .4]], "#ffffff", opacity=0.45, stroke="none")
    slab(r, style, -fw / 2 - 6, y1 - 3, fw + 12, 10, "$frame", shade=style == "professional")
    r.part("curtains", [0.0, -H + 6], parent="body", z=2)
    for s in (-1, 1):
        _drape(r, style, s, P)
    r.draw("closed")
    for s in (-1, 1):
        _drawn(r, style, s, P)
    r.draw(None)
    r.part("rail", [0.0, -H + 6], parent="body", z=3)
    y = -H + 6
    if style == "rounded":
        r.capsule([-W / 2, y], [W / 2, y], t / 2, fill="$metal")
    else:
        r.rect(-W / 2, y - t / 2, W, t, "$metal")
    for s in (-1, 1):
        r.circle(s * (W / 2 - 1), y, 6 if style != "professional" else 5, "$metal")
    r.view("front", {})
    r.state("open", {"curtains": 0})
    r.state("closed", {"curtains": {"swap": "closed"}})
    r.data["description"] = (f"{style.capitalize()} window seen front-on between two long red curtains on a brass rail: "
                             "tied back with yellow bands, sky and grey roofs in the panes (state open), or drawn "
                             "together (closed). Room fixture: a wall item.")
    return r


if __name__ == "__main__":
    sys.exit(run("curtained_window", build))
