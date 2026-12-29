#!/usr/bin/env python3
"""train_window (a wide passenger-coach window) in every style: rounded frame with a dark seal, a top vent, a roller blind
rolled up. States day (hills and fields passing), night (dark, lights far off). Drawn front-on; 150 x 92 cm, wall item.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/train_window.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="train_window", name="train window", group="objects", subgroup="household",
            tags=["train window", "carriage window", "railway", "train", "window", "landscape", "view", "travel",
                  "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 92, "w": 150, "d": 8}, drawn="front", main="frame",
            tier=2, aliases=["carriage window", "coach window", "railway window"])
# W, H outside; f frame, g seal, R outer corner radius, b blind box height
PROPS = {"rounded": {"W": 204, "H": 125, "f": 11, "g": 5, "R": 24, "b": 15},
         "simple": {"W": 204, "H": 125, "f": 10, "g": 5, "R": 14, "b": 14},
         "professional": {"W": 204, "H": 125, "f": 8, "g": 4, "R": 16, "b": 12}}
COLOURS = {
    "rounded": {"frame": "#dfe6ee", "seal": "#4a5564", "sky": "#8fd0ff", "far": "#7fb59a", "field": "#8fd46a",
                "crop": "#ffd86a", "night": "#26345e", "blind": "#e8b64c",
                "line": "#33404f"},
    "simple": {"frame": "#dbe1e8", "seal": "#465160", "sky": "#8fc4ff", "far": "#74a890", "field": "#7fc45c",
               "crop": "#f2cb58", "night": "#243056", "blind": "#dba83f",
                "line": "#3a4756"},
    "professional": {"frame": "#cfd5db", "seal": "#3a424c", "sky": "#a9cbe6", "far": "#7d9c94", "field": "#86a866",
                     "crop": "#cdb468", "night": "#1f2a48", "blind": "#b89a5c",
                "line": "#2d353e"},
}


def _band(r, style, x, y, w, base, ups, fill, rb=0.0):
    """Land across the pane from x to x + w: its skyline through ``ups`` (heights over ``base``), flat below;
    ``rb`` rounds the pane's lower corners."""
    n = len(ups) - 1
    pts = [(x + w * i / n, base - u) for i, u in enumerate(ups)]
    if style == "simple":
        d = f"M {pts[0][0]:.1f} {pts[0][1]:.1f} " + " ".join(f"L {a:.1f} {b:.1f}" for a, b in pts[1:])
    else:
        d = f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"
        for (a, b), (c, e) in zip(pts, pts[1:]):
            m = (a + c) / 2
            d += f" C {m:.1f} {b:.1f} {m:.1f} {e:.1f} {c:.1f} {e:.1f}"
    d += (f" L {x + w:.1f} {y - rb:.1f} Q {x + w:.1f} {y:.1f} {x + w - rb:.1f} {y:.1f} L {x + rb:.1f} {y:.1f} "
          f"Q {x:.1f} {y:.1f} {x:.1f} {y - rb:.1f} Z")
    r.path(d, fill, stroke="none")


def _view(r, style, box, rad, night=False):
    x, y0, w, h = box
    y = y0 + h
    r.rect(x, y0, w, h, "$night" if night else "$sky", r=rad, stroke="none")
    _band(r, style, x, y, w, y - h * .3, [h * .16, h * .3, h * .12, h * .26, h * .1], "$night.shade" if night else "$far", rad)
    if night:
        for u, v in ((.1, .2), (.16, .17), (.42, .22), (.47, .18), (.53, .21), (.8, .16), (.86, .2)):
            r.circle(x + w * u, y - h * v, 2.8 if style != "professional" else 1.9, "$crop", stroke="none")
        r.circle(x + w * .76, y0 + h * .3, h * .085, "$crop", stroke="none")
        return
    _band(r, style, x, y, w, y - h * .2, [h * .1, h * .04, h * .13, h * .06, h * .12], "$field", rad)
    _band(r, style, x, y, w, y - h * .06, [h * .02, h * .1, h * .07, h * .03, h * .01], "$crop", rad)
    for u, s in ((.17, 1.0), (.25, .75), (.82, 1.1)):
        tx, ty, t = x + w * u, y - h * .2, h * .12 * s
        if style == "simple":
            r.poly([[tx - t * .7, ty], [tx, ty - t * 1.9], [tx + t * .7, ty]], "$field.shade", stroke="none")
        else:
            r.ellipse(tx, ty - t * .7, t * .72, t * .95, "$field.shade", stroke="none")


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, f, g, R, b = (P[k] for k in ("W", "H", "f", "g", "R", "b"))
    r = Rig("Train window", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    r.rect(-W / 2, -H, W, H, "$frame", r=R)
    if style == "professional":
        r.rect(-W / 2 + R, -H + 2.5, W - 2 * R, 2, "$frame.light", r=1, stroke="none")
        r.rect(-W / 2 + R, -4.5, W - 2 * R, 2.5, "$frame.shade", stroke="none")
    r.rect(-W / 2 + f, -H + f, W - 2 * f, H - 2 * f, "$seal", r=R * .7, stroke="none")
    e = f + g
    box, rad = (-W / 2 + e, -H + e, W - 2 * e, H - 2 * e), R * .5
    r.part("view", [0.0, -H / 2], parent="body", z=1)
    _view(r, style, box, rad)
    r.draw("night")
    _view(r, style, box, rad, night=True)
    r.draw(None)
    r.part("fittings", [0.0, -H + e], parent="body", z=2)
    x, y0, w, h = box
    if style != "rounded":
        for u, k in ((.52, .13), (.7, .05)):
            r.poly([[x + w * u, y0 + b + 4], [x + w * (u + k), y0 + b + 4], [x + w * (u + k - .2), y0 + h - 4],
                    [x + w * (u - .2), y0 + h - 4]], "#ffffff", opacity=0.22, stroke="none")
    slab(r, style, x - 1, y0 - 2, w + 2, b, "$blind", shade=style == "professional")
    slab(r, style, -13, y0 + b - 4, 26, 7, "$frame", shade=False)
    r.view("front", {})
    r.state("day", {"view": 0})
    r.state("night", {"view": {"swap": "night"}})
    r.data["description"] = (f"{style.capitalize()} wide train window seen from inside: a light rounded frame with a "
                             "dark seal, a rolled-up yellow blind, hills, fields and trees outside (state day) or a "
                             "dark land with far lights and a moon (night). Room fixture: a wall item.")
    return r


if __name__ == "__main__":
    sys.exit(run("train_window", build))
