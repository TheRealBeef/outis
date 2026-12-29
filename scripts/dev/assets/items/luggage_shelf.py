#!/usr/bin/env python3
"""luggage_shelf (the tiered luggage rack at a train carriage's end) in every style: a tube frame with three tiers holding
suitcases, a backpack and a duffel bag. Drawn front-on. Real size 92 x 50 cm, 172 cm high; floor item.
From the room fixture kit (scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py).

    python scripts/dev/assets/items/luggage_shelf.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="luggage_shelf", name="luggage shelf", group="objects", subgroup="household",
            tags=["luggage shelf", "train luggage rack", "baggage rack", "suitcases", "backpack", "railway", "train",
                  "airport", "travel", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 172, "w": 92, "d": 50}, drawn="front", main="metal",
            tier=2, aliases=["carriage luggage rack", "baggage shelf", "train luggage rack"])
# W, H; t tube, b shelf thickness, Y the tiers' tops above the floor
PROPS = {"rounded": {"W": 125, "H": 232, "t": 9, "b": 9, "Y": (14, 92, 164), "R": 9},
         "simple": {"W": 125, "H": 232, "t": 7, "b": 8, "Y": (14, 92, 164), "R": 3},
         "professional": {"W": 125, "H": 232, "t": 5.5, "b": 6, "Y": (12, 91, 163), "R": 5}}
COLOURS = {
    "rounded": {"metal": "#aab6c4", "red": "#f0645a", "teal": "#2fae9b", "yellow": "#ffc93f", "bag": "#8a6bd0",
                "canvas": "#c98a4b", "dark": "#5a6675", "line": "#33404f"},
    "simple": {"metal": "#a5b0bd", "red": "#e0584f", "teal": "#2a9f8e", "yellow": "#f2bd38", "bag": "#7c5fc0",
               "canvas": "#bd8044", "dark": "#526070", "line": "#3a4756"},
    "professional": {"metal": "#9aa4af", "red": "#a8443f", "teal": "#3b7f78", "yellow": "#c79d45", "bag": "#5d5488",
                     "canvas": "#96704a", "dark": "#59626d", "line": "#2d353e"},
}


def _case(r, style, x, y, w, h, fill, R):
    """A hard case standing or lying with its bottom at y: grip on top, ribs across the shell."""
    slab(r, style, x + w / 2 - 11, y - h - 7, 22, 10, "$dark", shade=False)
    r.rect(x, y - h, w, h, fill, r=R)
    n, q = 2, 3 if style == "professional" else 6
    for i in range(1, n + 1):
        r.rect(x + w * i / (n + 1) - q / 2, y - h + 7, q, h - 14, f"{fill}.shade", r=q / 2 if style == "rounded" else 0, stroke="none")
    if style == "professional":
        r.rect(x + 4, y - h + 3, w - 8, 2.9, f"{fill}.light", stroke="none")


def _backpack(r, style, x, y, w, h, R):
    slab(r, style, x + w / 2 - 8, y - h - 6, 16, 9, "$dark", shade=False)
    r.path(f"M {x} {y} L {x} {y - h * .55} Q {x} {y - h} {x + w / 2} {y - h} Q {x + w} {y - h} {x + w} {y - h * .55} "
           f"L {x + w} {y} Z", "$bag")
    r.rect(x + 6, y - h * .48, w - 12, h * .42, "$bag.light" if style != "rounded" else "$yellow", r=min(R, 6))
    r.rect(x + 9, y - h * .36, w - 18, 3 if style == "professional" else 6, "$dark", stroke="none")


def _duffel(r, style, x, y, w, h, R):
    r.rect(x, y - h, w, h, "$canvas", r=h * .42 if style != "simple" else 5)
    for u in (.24, .7):
        r.rect(x + w * u, y - h + 1, 6, h - 2, "$dark", stroke="none")
    slab(r, style, x + w * .35, y - h - 6, w * .3, 7, "$dark", shade=False)


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, t, b, Y, R = (P[k] for k in ("W", "H", "t", "b", "Y", "R"))
    r = Rig("Luggage shelf", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    x0, inner = -W / 2 + t + 2, W - 2 * t - 4
    r.rect(-W / 2 + t / 2, -H + 6, W - t, H - 16, "$metal.shade", r=4 if style == "rounded" else 0)
    _case(r, style, x0 + 1, -Y[0] - b + 2, 40, 58, "$red", R)
    _case(r, style, x0 + 46, -Y[0] - b + 2, inner - 48, 46, "$teal", R)
    _backpack(r, style, x0 + 2, -Y[1] - b + 2, 38, 52, R)
    _case(r, style, x0 + 46, -Y[1] - b + 2, inner - 50, 38, "$yellow", R)
    _duffel(r, style, x0 + 9, -Y[2] - b + 2, inner - 20, 36, R)
    for y in Y:
        slab(r, style, -W / 2 + 2, -y - b, W - 4, b, "$metal", shade=False)
    for s in (-1, 1):
        cx = s * (W / 2 - t / 2)
        if style == "rounded":
            r.capsule([cx, -t / 2], [cx, -H + t / 2], t / 2, fill="$metal")
        else:
            r.rect(cx - t / 2, -H, t, H, "$metal")
            if style == "professional":
                r.rect(cx - t / 2 + 1, -H + 2, 2.9, H - 4, "$metal.light", stroke="none")
    slab(r, style, -W / 2 + t / 2, -H, W - t, t, "$metal", shade=False)
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} luggage rack of a train carriage: a grey tube frame with three "
                             "tiers, a red and a teal suitcase below, a purple backpack and a yellow case in the "
                             "middle, a brown duffel bag on top. Room fixture: a floor item.")
    return r


if __name__ == "__main__":
    sys.exit(run("luggage_shelf", build))
