#!/usr/bin/env python3
"""Globe pendant lamp (a cream glass ball on a cord with a brass cap) in every style. States off / on (glows). Room extra (kit: _fixture.py, guide: Making interiors).

    python scripts/dev/assets/items/globe_lamp.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from _fixture import run  # noqa: E402
from _room_extras import by, start  # noqa: E402

META = dict(id="globe_lamp", name="globe lamp", size_cm={"h": 75, "w": 36, "d": 36}, main="globe", shadow="none",
            tags=["globe lamp", "pendant lamp", "ball lamp", "ceiling light", "lamp", "cafe", "fixture"],
            aliases=["ball lamp", "globe pendant"])
COLOURS = {
    "rounded": {"globe": "#fff3dc", "brass": "#d99a34", "cord": "#5a4a3a", "line": "#4a3218"},
    "simple": {"globe": "#fbeed4", "brass": "#d39a3a", "cord": "#6a5540", "line": "#80602c"},
    "professional": {"globe": "#d3bd90", "brass": "#b98f45", "cord": "#5d5146", "line": "#4d3c22"},
}


def build(style):
    import math
    R, H = 34.0, 146.0
    r = start(META, style, COLOURS, "globe pendant lamp seen front-on: a cream glass ball under a brass cap on a long cord; "
              "state on lights the ball and glows. Room fixture: the ceiling slot.")
    c = by(style, 5.0, 4.6, 2.8)
    r.rrect(-c / 2, -H, c, H - 2 * R + 4, by(style, 2, 0, 0), "$cord")

    def ball(fill, shade):
        if style == "simple":
            pts = [[R * math.sin(math.pi * (i + .5) / 6), -R - R * math.cos(math.pi * (i + .5) / 6) * 1.035] for i in range(12)]
            r.poly(pts, fill)
            r.poly([[R * .3, -4], [R * .72, -R * .3], [R, -R * .74], [R, -R * 1.2], [R * .1, -R * .1]], shade, stroke="none")
            return
        r.circle(0, -R, R, fill)
        r.ellipse(R * .3, -R * .42, R * .42, R * .2, shade, rotate=-32, stroke="none")
        if style == "professional":
            r.ellipse(-R * .42, -R * 1.42, 7, 3.4, "$globe.light", rotate=-42, stroke="none")
    r.part("ball", [0.0, -R], parent="body", z=1)
    ball("$globe", "$globe.shade")
    r.draw("lit")
    ball("#ffe58a", "#ffd866")
    r.part("cap", [0.0, -2 * R], parent="body", z=2)
    r.rrect(-11, -2 * R - 7, 22, 12, by(style, 4, 0, 2), "$brass")
    r.state("off", {"ball": {"swap": "plain"}})
    r.state("on", {"ball": {"swap": "lit"}})
    r.glow([0.0, -R], R * 1.05, "#ffe27a", states=("on",), parent="body", rays=0)
    return r


if __name__ == "__main__":
    sys.exit(run("globe_lamp", build))
