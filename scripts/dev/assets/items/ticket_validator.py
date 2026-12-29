#!/usr/bin/env python3
"""Ticket validator (a card reader on a yellow post: a screen, a tap pad, a ticket slot). Drawn front-on. Real
size 112 x 30 x 24 cm; floor item. In every style, from the room fixture kit
(scripts/dev/assets/items/_fixture.py; worked example kitchen_counter.py). Used by the room set bus_interior.

    python scripts/dev/assets/items/ticket_validator.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402
from _fixture import LINE_W, run, slab  # noqa: E402

META = dict(id="ticket_validator", name="ticket validator", group="objects", subgroup="transport-ground",
            tags=["ticket validator", "card reader", "fare box", "ticket machine", "tap in", "bus", "tram", "fixture"],
            kind="object", template="object_rigid", size_cm={"h": 112, "w": 30, "d": 24}, drawn="front",
            main="case", tier=2, aliases=["fare reader", "ticket reader", "ticket puncher"])
# W, H outer size; K the case's height; t the post's thickness; F the foot's width
PROPS = {"rounded": {"W": 46, "H": 172, "K": 76, "t": 12, "F": 44}, "simple": {"W": 46, "H": 172, "K": 76, "t": 10, "F": 44},
         "professional": {"W": 46, "H": 172, "K": 76, "t": 8, "F": 42}}
COLOURS = {
    "rounded": {"case": "#ff9d4d", "screen": "#2f4a6b", "ok": "#7fe08a", "pad": "#eaf7ff", "wave": "#4f86e0",
                "post": "#ffd23f", "line": "#46301f"},
    "simple": {"case": "#f08c3c", "screen": "#2b4463", "ok": "#6fd47c", "pad": "#e2f1fb", "wave": "#3f78d2",
               "post": "#f2c43c", "line": "#5a3d22"},
    "professional": {"case": "#c9824a", "screen": "#2d3d50", "ok": "#7dbb84", "pad": "#dbe7ee", "wave": "#4a6a9c",
                     "post": "#d9ae3e", "line": "#36291f"},
}


def build(style: str) -> Rig:
    P = PROPS[style]
    W, H, K, t, F = (P[k] for k in ("W", "H", "K", "t", "F"))
    r = Rig("Ticket validator", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    r.part("body", [0.0, 0.0], std="body", z=0)
    r.rrect(-t / 2, -H + K - 4, t, H - K, 1, "$post")
    slab(r, style, -F / 2, -9, F, 9, "$post", shade=False)
    r.part("case", [0.0, -H + K], parent="body", z=2)
    top = -H
    slab(r, style, -W / 2, top, W, K, "$case", shade=style == "professional")
    slab(r, style, -W / 2 + 7, top + 8, W - 14, 20, "$screen", shade=False, stroke="none")
    a = {"rounded": 5.0, "simple": 4.4, "professional": 3.4}[style]
    r.line([[-7, top + 18], [-2, top + 23], [8, top + 13]], "$ok", a * 0.8, smooth=False)
    cy = top + 47
    r.circle(0, cy, 13, "$pad")
    for q in (3.0, 7.0):
        r.line([[-5 + q, cy - q - 1], [-3 + q * 1.5, cy], [-5 + q, cy + q + 1]], "$wave", a * 0.6)
    r.circle(-5.5, cy, a * 0.52, "$wave", stroke="none")
    r.rect(-W * 0.28, top + K - 11, W * 0.56, 5, "$screen", stroke="none")
    r.view("front", {})
    r.data["description"] = (f"{style.capitalize()} ticket validator: an orange card reader with a dark screen showing a green "
                             "tick, a round tap pad and a ticket slot, on a yellow post. Room fixture: a floor slot.")
    return r


if __name__ == "__main__":
    sys.exit(run("ticket_validator", build))
