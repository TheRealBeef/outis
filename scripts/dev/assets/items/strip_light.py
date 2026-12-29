#!/usr/bin/env python3
"""Ceiling strip light (a long tube in a white tray on two cords) in every style. States off / on (glows). Room extra (kit: _fixture.py, guide: Making interiors).

    python scripts/dev/assets/items/strip_light.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from _fixture import run, slab  # noqa: E402
from _room_extras import by, start  # noqa: E402

META = dict(id="strip_light", name="strip light", size_cm={"h": 40, "w": 125, "d": 15}, main="tray", shadow="none",
            tags=["strip light", "tube light", "fluorescent light", "ceiling light", "lamp", "office", "fixture"],
            aliases=["tube light", "fluorescent lamp", "office light"])
COLOURS = {
    "rounded": {"tray": "#dfe5eb", "tube": "#f4f6f8", "cord": "#6b7380", "line": "#2f3a48"},
    "simple": {"tray": "#d9dfe6", "tube": "#eef1f4", "cord": "#6b7380", "line": "#4e5966"},
    "professional": {"tray": "#cfd5db", "tube": "#eceef0", "cord": "#6a7078", "line": "#3a424b"},
}


def build(style):
    W, H = 180.0, 58.0
    r = start(META, style, COLOURS, "ceiling strip light seen front-on: a long white tray on two cords with a tube under it; state "
              "on lights the tube and glows. Room fixture: the ceiling slot.")
    c = by(style, 5.0, 5.0, 2.6)
    for x in (-W * .32, W * .32):
        r.rrect(x - c / 2, -H, c, H - 18, by(style, 2, 0, 0), "$cord")
    slab(r, style, -W / 2, -22, W, 14, "$tray", shade=False)
    r.part("tube", [0.0, -6.0], parent="body", z=-1)
    r.rrect(-W / 2 + 10, -11, W - 20, 11, by(style, 5, 0, 3), "$tube")
    r.draw("lit")
    r.rrect(-W / 2 + 10, -11, W - 20, 11, by(style, 5, 0, 3), "#fff2a8")
    r.draw(None)
    r.state("off", {"tube": {"swap": "plain"}})
    r.state("on", {"tube": {"swap": "lit"}})
    for i, x in enumerate((0.0, -W * .3, W * .3)):
        r.glow([x, -4], 24, "#fff0b0", states=("on",), parent="body", rays=0, pid="glow" if not i else f"glow_{i + 1}")
    return r


if __name__ == "__main__":
    sys.exit(run("strip_light", build))
