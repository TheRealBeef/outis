#!/usr/bin/env python3
"""Bus windscreen (the big front window from inside, a street ahead, two wipers). Drawn front-on. Real size
105 x 145 cm; wall item, mount_cm 88. In every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Used by the room set bus_interior.

    python scripts/dev/assets/items/bus_windscreen.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, poly, run, slab  # noqa: E402

META = dict(id="bus_windscreen", name="bus windscreen", group="objects", subgroup="transport-ground",
            tags=["bus windscreen", "windshield", "front window", "bus", "coach", "street view", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 105, "w": 145, "d": 10}, drawn="front",
            main="frame", tier=2, aliases=["windscreen", "windshield", "bus front window"], shadow="none")
# W, H outer size; f rubber frame; hz horizon (share of the glass from the top)
PROPS = {"rounded": {"W": 210, "H": 152, "f": 11, "hz": 0.56}, "simple": {"W": 210, "H": 152, "f": 9, "hz": 0.55},
         "professional": {"W": 210, "H": 152, "f": 7, "hz": 0.54}}
COLOURS = {
    "rounded": {"frame": "#5b6b86", "sky": "#9ad8ff", "road": "#8b93a6", "mark": "#fff8e6", "house": "#f5a56b",
                "house2": "#f7d774", "tree": "#6cc06a", "pane": "#eaf7ff", "wiper": "#39435a", "line": "#26304a"},
    "simple": {"frame": "#56657f", "sky": "#93cdfb", "road": "#7f879a", "mark": "#fdf6e0", "house": "#e8925a",
               "house2": "#f0c95a", "tree": "#57ad58", "pane": "#e2f1fb", "wiper": "#353e54", "line": "#39445c"},
    "professional": {"frame": "#4a5464", "sky": "#b5d3e8", "road": "#767d89", "mark": "#f1ede0", "house": "#c08a66",
                     "house2": "#d2b880", "tree": "#6d9b66", "pane": "#dbe7ee", "wiper": "#2c323d", "line": "#282d37"},
}


def _street(r, style, x0, y0, w, h, hz):
    """The street ahead inside the glass box: houses both sides, trees, a road to the vanishing point."""
    y1, yh, cx = y0 + h, y0 + h * hz, x0 + w * 0.5
    n = dict(stroke="none")
    for side in (-1, 1):
        def X(v):
            return cx + side * v * w / 2
        near, far = ("$house", "$house2") if side < 0 else ("$house2", "$house")
        r.poly([[X(1.0), y0 + h * 0.1], [X(0.6), y0 + h * 0.22], [X(0.6), yh + h * 0.12], [X(1.0), yh + h * 0.26]],
               near, **n)
        r.poly([[X(0.6), y0 + h * 0.29], [X(0.34), y0 + h * 0.36], [X(0.34), yh + h * 0.04], [X(0.6), yh + h * 0.12]],
               far, **n)
        for v in (0.7, 0.86):
            for q in (0.0, 0.2):
                a, b = y0 + h * (0.27 - 0.1 * (v - 0.7) + q), h * 0.11
                r.poly([[X(v), a], [X(v + 0.08), a - 2], [X(v + 0.08), a + b], [X(v), a + b - 1]], "$pane", **n)
        r.circle(X(0.27), yh - h * 0.06, h * 0.085, "$tree", **n)
        r.rect(X(0.27) - 3, yh - 1, 6, h * 0.05, "$frame", **n)
    r.poly([[cx - w * 0.05, yh], [cx + w * 0.05, yh], [x0 + w * 0.86, y1], [x0 + w * 0.14, y1]], "$road", **n)
    for a, b in ((0.2, 0.42), (0.6, 0.98)):
        ya, yb = yh + (y1 - yh) * a, yh + (y1 - yh) * b
        r.poly([[cx - 1 - 4 * a, ya], [cx + 1 + 4 * a, ya], [cx + 1 + 4 * b, yb], [cx - 1 - 4 * b, yb]],
               "$mark", **n)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, f = P["W"], P["H"], P["f"]
    r = Rig("Bus windscreen", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    slab(r, style, -W / 2, -H, W, H, "$frame", shade=False)
    gx, gy, gw, gh = -W / 2 + f, -H + f, W - 2 * f, H - 2 * f - 10
    r.rect(gx, gy, gw, gh, "$sky", stroke="none")
    r.poly([[gx, gy + gh * 0.76], [gx + gw * 0.45, gy + gh * P["hz"]], [gx + gw * 0.55, gy + gh * P["hz"]],
            [gx + gw, gy + gh * 0.76], [gx + gw, gy + gh], [gx, gy + gh]], "$mark.shade", stroke="none")
    _street(r, style, gx, gy, gw, gh, P["hz"])
    if style != "rounded":
        for a, b in ((0.1, 0.09), (0.23, 0.04)):
            r.poly([[gx + gw * (a + 0.14), gy], [gx + gw * (a + b + 0.14), gy], [gx + gw * (a + b), gy + gh * 0.5],
                    [gx + gw * a, gy + gh * 0.5]], "#ffffff", opacity=0.3, stroke="none")
    t = {"rounded": 5.0, "simple": 4.0, "professional": 3.0}[style]
    for bx in (-W * 0.2, W * 0.24):
        ex, ey = bx - W * 0.17, -H * 0.36
        poly(r, style, [[bx - t / 2, -f - 6], [bx + t / 2, -f - 6], [ex + t / 2, ey], [ex - t / 2, ey]], "$wiper",
             rad=1.0, stroke="none")
        r.poly([[ex - 15, ey - 17], [ex - 12, ey - 19], [ex + 17, ey + 17], [ex + 14, ey + 19]], "$wiper", stroke="none")
    r.rect(gx, gy, gw, gh, "none", r=5 if style == "rounded" else 0)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} bus windscreen seen from inside: a dark rubber frame, a street with "
                             "houses, trees and a road running ahead, two wipers. Room fixture: a back wall slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("bus_windscreen", build))
