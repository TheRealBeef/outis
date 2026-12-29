#!/usr/bin/env python3
"""Castle double door (round stone arch, oak planks, iron strap hinges, ring handles) in every style, drawn front-on. States
closed (rest) and open (the leaves swung back, the dark passage shows). Real size 300 x 370 cm; items row room {place wall,
mount_cm 0, through true}.

    python scripts/dev/assets/items/castle_door.py [--save]
"""
from __future__ import annotations

import sys

from _castle_kit import by, finish, round_arch, start
from _fixture import run
from outis_anim import clip

META = dict(id="castle_door", name="castle door", main="wood", size_cm={"h": 370, "w": 306, "d": 40},
            tags=["castle door", "double door", "oak door", "arched door", "gate", "medieval", "church door", "open",
                  "close", "fixture"],
            aliases=["arched double door", "great door", "oak double door"], shadow="none")
COLOURS = {
    "rounded": {"stone": "#e4dccd", "wood": "#b97a45", "iron": "#5b6270", "dark": "#33292b", "line": "#46301f"},
    "simple": {"stone": "#d9d0be", "wood": "#ad7140", "iron": "#5b6372", "dark": "#33292b", "line": "#563c28"},
    "professional": {"stone": "#bdb4a4", "wood": "#7f5533", "iron": "#555a63", "dark": "#261f20", "line": "#30241b"},
}
OW, TOP, RISE = 176.0, -238.0, 74.0


def leaf(r, style, sx, squash=1.0):
    """One leaf (sx -1 left, 1 right); ``squash`` < 1 = swung back against its jamb."""
    half = [[p[0], p[1]] for p in round_arch(OW, 0, TOP, RISE) if p[0] * sx >= -0.01]
    pts = [[0, 0], *half] if sx > 0 else [*half, [0, 0]]
    if squash < 1:
        a = OW / 2
        pts = [[sx * a, 0], [sx * a, TOP + RISE], [sx * a * (1 - squash), TOP + RISE - 30], [sx * a * (1 - squash), 6]]
        if sx > 0:
            r.poly(pts, "$wood.shade")
        else:
            r.poly(pts, "$wood")
        return
    if style == "rounded":  # the meeting edge stays closed behind the soft corners
        r.rect(min(0, sx * 12), TOP + 1, 12, -TOP - 2, "$wood", stroke="none")
    r.poly(pts, "$wood")
    n = by(style, 3, 3, 5)
    t = by(style, 7.0, 7.0, 3.3)
    for i in range(1, n):  # plank joints
        x = sx * OW / 2 * i / n
        top = min(y for px, y in pts if abs(px - x) < 14) + 12
        r.rect(x - t / 2, top, t, -top - 6, "$wood.shade", stroke="none")
    if style == "simple" and sx > 0:
        cut = clip([[88, -120], [88, 0], [30, 0]], pts)
        r.poly([list(q) for q in cut], "$wood.shade", stroke="none")
    h = by(style, 10.0, 9.5, 7.5)
    for y in (-38, -148):  # strap hinges, a pointed end
        a = sx * (OW / 2 - 2)
        r.poly([[a, y - h / 2], [a - sx * 50, y - h / 2], [a - sx * 64, y], [a - sx * 50, y + h / 2], [a, y + h / 2]],
               "$iron", stroke_width=1.6)
        for q in (14, 38):
            r.circle(a - sx * q, y, by(style, 3.5, 3.5, 2.0), "$iron.light", stroke="none")
    r.ring(sx * 17, -92, by(style, 10.5, 10, 9), by(style, 5.5, 5.5, 5.8), "$iron", stroke_width=1.6)
    r.circle(sx * 17, -103, by(style, 5, 5, 4), "$iron", stroke_width=1.6)


def build(style):
    r = start(META, style, COLOURS, "castle double door seen front-on: a round stone arch, oak plank leaves with iron strap hinges "
              "and ring handles; state closed (as drawn) / open (leaves swung back on a dark passage). Room fixture: a wall slot.")
    g = 24.0
    r.poly(round_arch(OW + 2 * g, 0, TOP - g, RISE + g), "$stone")
    t = by(style, 7.0, 7.0, 3.3)
    for sx in (-1, 1):  # jamb joints
        for y in (-34, -72, -110, -148):
            a, b = sx * (OW / 2 + 3), sx * (OW / 2 + g - 3)
            r.rect(min(a, b), y - t / 2, abs(b - a), t, "$stone.shade", stroke="none")
    import math
    c = TOP + RISE
    for deg in (12, 38, 64, 116, 142, 168):  # voussoir joints
        u = math.radians(deg)
        e, d = math.cos(u), math.sin(u)
        p, q = (e * (OW / 2 + 3), c - d * (RISE + 3)), (e * (OW / 2 + g - 3), c - d * (RISE + g - 3))
        m = math.hypot(q[0] - p[0], q[1] - p[1])
        nx, ny = -(q[1] - p[1]) / m * t / 2, (q[0] - p[0]) / m * t / 2
        r.poly([[p[0] + nx, p[1] + ny], [q[0] + nx, q[1] + ny], [q[0] - nx, q[1] - ny], [p[0] - nx, p[1] - ny]],
               "$stone.shade", stroke="none")
    r.poly([[-15, TOP + 4], [15, TOP + 4], [20, TOP - g - 8], [-20, TOP - g - 8]], "$stone")  # keystone
    r.poly(round_arch(OW, 0, TOP, RISE), "$dark", stroke="none")
    for sx, pid in ((-1, "leaf_left"), (1, "leaf_right")):
        r.part(pid, [sx * OW / 2, 0.0], parent="body", z=2)
        leaf(r, style, sx)
        r.draw("open")
        leaf(r, style, sx, 0.3)
        r.draw(None)
    r.state("closed", {"leaf_left": 0, "leaf_right": 0})
    r.state("open", {"leaf_left": {"swap": "open"}, "leaf_right": {"swap": "open"}})
    return finish(r, style)


if __name__ == "__main__":
    sys.exit(run("castle_door", build))
