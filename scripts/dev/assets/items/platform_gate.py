#!/usr/bin/env python3
"""Way to a station platform (an arch in the wall with folding iron gates pushed open, a train at the platform behind),
drawn front-on, in every style. Real size 320 x 290 cm; wall item standing on the floor, people walk through it.

    python scripts/dev/assets/items/platform_gate.py [--save]
"""
from __future__ import annotations

import sys

from _station_kit import arch, glare, start
from _fixture import poly, run, slab

META = dict(id="platform_gate", name="platform gate", subgroup="household", main="brick",
            tags=["platform gate", "platform", "station gate", "archway", "train", "station", "gate", "fixture"],
            size_cm={"h": 290, "w": 320, "d": 20}, aliases=["platform entrance", "station arch", "platform archway"], shadow="none")
COLOURS = {
    "rounded": {"brick": "#e8795a", "stone": "#fff0d6", "sky": "#bfe6f7", "train": "#3d8ae0", "band": "#ffffff",
                "floor": "#b9bec6", "edge": "#ffd35a", "iron": "#4a5563", "sign": "#2f63b8", "line": "#46261c"},
    "simple": {"brick": "#d9623f", "stone": "#f8e8c8", "sky": "#a9dcf3", "train": "#2f7ad6", "band": "#f8fafb",
               "floor": "#a9afb8", "edge": "#ffc83d", "iron": "#3f4a57", "sign": "#2a57a5", "line": "#4a261a"},
    "professional": {"brick": "#a9563f", "stone": "#e5d8bf", "sky": "#b5d3e2", "train": "#33659f", "band": "#e9edf0", "floor": "#969ba2", "edge": "#d9b04c", "iron": "#38414b", "sign": "#2d4a7c",
                     "line": "#2e1f1a"},
}


def build(style):
    r = start(META, style, COLOURS, "platform gate seen front-on: a brick arch with a stone rim and a blue number 1 sign, dark "
              "folding gates pushed open to both sides, a blue train at the platform behind. Room fixture: stands in a wall "
              "slot; people walk through it.")
    W, H, soft = 320.0, 290.0, style == "rounded"
    ow, oh, rise = 244.0, 238.0, 70.0
    rim = {"rounded": 15, "simple": 13, "professional": 11}[style]
    x0, ox = -W / 2, -ow / 2
    slab(r, style, x0, -H + 8, W, H - 8, "$brick", shade=False)
    if not soft:  # a few bricks
        for i, (bx, by) in enumerate(((-150, -258), (112, -262), (-152, -196), (126, -160), (-154, -96), (128, -60), (-126, -240),
                                      (128, -228))):
            r.rect(bx, by, 20 if abs(bx) > 120 else 26, 8, "$brick.shade", stroke="none")
    r.poly(arch(ox - rim, 0, ow + 2 * rim, oh + rim, rise + rim, foot=4 if soft else 0), "$stone")
    r.poly(arch(ox, 0, ow, oh, rise, foot=4 if soft else 0), "$sky")
    r.rect(ox + 1.5, -44, ow - 3, 44, "$floor", stroke="none")
    r.rect(ox + 1.5, -44, ow - 3, 9 if style != "professional" else 6, "$edge", stroke="none")
    ty, th = -170.0, 126.0  # train side: goes on past the opening
    r.rect(ox + 1.5, ty, ow - 3, th, "$train", r=4 if soft else 0)
    r.rect(ox + 1.5, ty - 9, ow - 3, 9, "$iron.light", stroke="none")
    r.rect(ox + 1.5, ty + 78, ow - 3, 10, "$band", stroke="none")
    r.rrect(-27, ty + 14, 54, th - 14, 7 if soft else 2, "$band")  # double door
    r.line([[0, ty + 16], [0, -45]], "$line", 4.2 if style != "professional" else 2.0)
    for s in (-1, 1):
        r.rrect(s * 13.5 - 8.5, ty + 26, 17, 48, 4 if soft else 1, "$sky", stroke_width=1.8)
        wx = -84.0 if s < 0 else 40.0
        r.rrect(wx, ty + 24, 44, 42, 7 if soft else 2, "$sky")
        glare(r, wx + 3, ty + 26, 38, 38, "$sky")
    n = {"rounded": 3, "simple": 3, "professional": 4}[style]  # folding gates, pushed open
    t = {"rounded": 6.0, "simple": 4.8, "professional": 3.4}[style]
    gw, gh = 34.0, 150.0
    for s in (-1, 1):
        xs = [s * (ow / 2 - 4 - gw * i / (n - 1)) for i in range(n)]
        for i in range(n - 1):
            for a, b in (((-14, -72), (-78, -136)) if style == "professional" else ((-16, -134),)):
                r.line([[xs[i], a], [xs[i + 1], b]], "$iron", max(t * 0.6, 4.2 if style != "professional" else 2.0))
                r.line([[xs[i], b], [xs[i + 1], a]], "$iron", max(t * 0.6, 4.2 if style != "professional" else 2.0))
        for x in xs:
            r.line([[x, -3], [x, -gh]], "$iron", t)
    slab(r, style, x0, -H, W, 13, "$stone", shade=False)
    cy, R = -oh - 11.0, 25.0
    r.circle(0, cy, R, "$sign")
    k = {"rounded": 7.0, "simple": 6.0, "professional": 5.0}[style]
    poly(r, style, [[-k / 2 - 1, cy - 14], [k / 2 + 1, cy - 14], [k / 2 + 1, cy + 14], [-k / 2 - 1, cy + 14], [-k / 2 - 1, cy - 5],
                    [-k / 2 - 6, cy - 2], [-k / 2 - 6, cy - 8]], "$band", rad=1.5, stroke="none")
    return r


if __name__ == "__main__":
    sys.exit(run("platform_gate", build))
