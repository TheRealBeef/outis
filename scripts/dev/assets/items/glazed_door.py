#!/usr/bin/env python3
"""Glazed door (a blue frame with one big pane and a push bar: shops, cafes, wards) in every style. Room extra (kit: _fixture.py, guide: Making interiors).

    python scripts/dev/assets/items/glazed_door.py [--save]
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from _fixture import poly, run, slab  # noqa: E402
from _room_extras import by, start  # noqa: E402

META = dict(id="glazed_door", name="glazed door", size_cm={"h": 220, "w": 104, "d": 8}, main="frame", shadow="none",
            tags=["glass door", "glazed door", "shop door", "door", "entrance", "fixture"],
            aliases=["glass door", "shop door"])
COLOURS = {
    "rounded": {"frame": "#3d8bff", "case": "#f3f5f7", "glass": "#bfe3ff", "metal": "#8d98a5", "line": "#143468"},
    "simple": {"frame": "#3d8bff", "case": "#eef1f4", "glass": "#bfe0ff", "metal": "#8d98a5", "line": "#2556a0"},
    "professional": {"frame": "#4c78a8", "case": "#e6e8ea", "glass": "#b4cfe0", "metal": "#b4bcc4", "line": "#26405e"},
}


def build(style):
    W, H = 98.0, 208.0
    r = start(META, style, COLOURS, "glazed door seen front-on: a blue leaf with one big pane, a steel push bar and a kick "
              "plate in a white case. Room fixture: a wall or side slot at floor level.")
    t = by(style, 9.0, 8.0, 7.0)
    slab(r, style, -W / 2, -H, W, H, "$case", shade=False)
    slab(r, style, -W / 2 + t, -H + t, W - 2 * t, H - t, "$frame", shade=False)
    gx, gy, gw, gh = -W / 2 + t + 11, -H + t + 12, W - 2 * t - 22, H * .62
    slab(r, style, gx, gy, gw, gh, "$glass", shade=False, stroke="none")
    r.poly([[gx + 8, gy + gh * .5], [gx + gw * .62, gy + 8], [gx + gw * .82, gy + 8], [gx + 8, gy + gh * .66]], "$glass.light",
           stroke="none")
    slab(r, style, gx, -24, gw, 15, "$metal", shade=False, stroke="none")
    if style == "simple":
        r.poly([[W / 2 - t - 1, -H * .2], [W / 2 - t - 1, -1], [W / 2 - t - 48, -1]], "$frame.shade", stroke="none")
    y = -H * .46
    poly(r, style, [[gx - 6, y], [gx + gw + 6, y], [gx + gw + 6, y + 9], [gx - 6, y + 9]], "$metal", rad=4.0)
    return r


if __name__ == "__main__":
    sys.exit(run("glazed_door", build))
