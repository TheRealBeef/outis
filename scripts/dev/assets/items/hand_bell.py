#!/usr/bin/env python3
""""hand bell" (a school bell on a wooden handle) in every style from one shared structure (Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root: the dome and lip band) + handle (the turned wood on top, its brass collar) + clapper (std
  prop: behind the dome, pivot high inside it) + piece_1 / piece_2 (ring lines left / right, drawn only when ringing);
- ``PROPS``: per style the dome's profile, the handle's profile, the ring lines.

Stands on its lip, handle up; held by the handle.
"""
from __future__ import annotations

import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, soft, spline, thick  # noqa: E402

from _tool_kit import LINE_W, cli  # noqa: E402
from bell import box, chorded, facets, mirror, side_band  # noqa: E402

META = dict(id="hand_bell", name="hand bell", group="objects", subgroup="sound",
            tags=["hand bell", "school bell", "bell", "ring", "ringing", "town crier", "call", "sound"],
            kind="object", template="object_rigid", drawn="side", main="bell", tier=2,
            aliases=["school bell", "dinner bell", "handheld bell"])
SKELETON = {"clapper": ("body", -1, "prop"), "handle": ("body", 1, None), "body": (None, 0, "body"),
            "piece_1": ("body", 4, None), "piece_2": ("body", 4, None), "grip": ("handle", 2, None)}
HEIGHT_CM = 34.0
CENTRE_Y = -70

PROPS = {
    "rounded": {"dome": [(0, -138), (24, -134), (40, -120), (47, -98), (52, -72), (60, -50), (70, -36), (78, -28)],
                "LW": 80, "LT": -32, "LB": -8, "CB": 15, "AR": 104, "AS": 24, "AW": 12, "SPAN": 32,
                "handle": [(9, -132), (11, -160), (17, -186), (19, -208), (16, -232), (9, -243), (0, -246)], "collar": (17, -148, -130)},
    "simple": {"dome": [(0, -138), (22, -137), (38, -126), (45, -108), (50, -80), (57, -54), (66, -40), (76, -31)],
               "LW": 80, "LT": -33, "LB": -8, "CB": 14, "AR": 102, "AS": 23, "AW": 11, "SPAN": 30,
               "handle": [(9, -132), (10, -164), (17, -190), (17, -222), (10, -246), (0, -246)], "collar": (15, -148, -132)},
    "professional": {"dome": [(0, -136), (20, -134), (35, -124), (42, -104), (47, -78), (54, -54), (63, -40), (71, -32)],
                     "LW": 78, "LT": -29, "LB": -9, "CB": 13, "AR": 98, "AS": 19, "AW": 6, "SPAN": 30,
                     "handle": [(6.5, -130), (7, -156), (12.5, -182), (14.5, -204), (12, -228), (8, -240), (0, -248)],
                     "collar": (12, -146, -131)},
}
COLOURS = {
    "rounded": {"bell": "#ffd23f", "lip": "#f0b040", "clapper": "#c98a4b", "wood": "#a8643a", "sound": "#fff3dc",
                "line": "#5a3a10"},
    "simple": {"bell": "#ffd23f", "lip": "#f0b040", "clapper": "#c98a4b", "wood": "#a8643a", "sound": "#fff3dc",
               "line": "#8a6418"},
    "professional": {"bell": "#e2b843", "lip": "#c9962f", "clapper": "#975f3c", "wood": "#7d4a2c", "sound": "#f8efdc",
                     "line": "#5a4719"},
}


def ring(P, k, side, n):
    rad, a = P["AR"] + k * P["AS"], P["SPAN"] - 5 * k
    return [(side * rad * math.cos(math.radians(-a + 2 * a * i / (n - 1))),
             CENTRE_Y + rad * math.sin(math.radians(-a + 2 * a * i / (n - 1)))) for i in range(n)]


def draw(r, style, P):
    J = {"body": (0.0, CENTRE_Y), "clapper": (0.0, -60.0), "handle": (0.0, -136.0), "grip": (0.0, -200.0),
         "piece_1": (-P["AR"], CENTRE_Y), "piece_2": (P["AR"], CENTRE_Y)}

    def part(pid):
        parent, z, std = SKELETON[pid]
        r.part(pid, list(J[pid]), parent=parent, std=std, z=z)
    simple, rounded = style == "simple", style == "rounded"
    LW, LT, LB, CB = P["LW"], P["LT"], P["LB"], P["CB"]
    part("clapper")
    if simple:
        r.poly(box(-5, -60, 5, -CB), "$clapper")
        r.poly(facets(0, -CB, CB, 8, 22.5), "$clapper")
    else:
        r.capsule([0, -60], [0, -CB], 7 if rounded else 3.5, fill="$clapper")
        r.circle(0, -CB, CB, "$clapper")
    part("body")
    if rounded:
        hull = soft(mirror(P["dome"] + [(LW, LT + 6), (LW, LB + 4), (LW - 6, LB)]), 6, count=44)
        r.poly(hull, "$bell", smooth=True)
        r.poly(clip(hull, box(-LW - 4, LT, LW + 4, LB + 1)), "$lip", stroke="none")
        r.poly(side_band(P["dome"], 14, 6, -118, LT - 2), "$bell.shade", smooth=True, stroke="none")
    elif simple:
        chorded(r, mirror(P["dome"] + [(LW - 4, LT + 4)]), "$bell", (18, -146), (74, -18))
        chorded(r, box(-LW, LT, LW, LB), "$lip", (22, LB + 2), (LW + 4, LT - 4))
    else:
        half = spline(P["dome"] + [(LW - 8, LT + 6)], per=6, closed=False)
        r.poly(mirror(half), "$bell")
        r.poly(side_band(P["dome"], 11, 1.5, -124, LT), "$bell.shade", stroke="none")
        r.poly(soft([[-31, -118], [-22, -128], [-28, -110], [-37, -84], [-40, -82]], 2, count=16), "$bell.light",
               stroke="none")
        r.rrect(-LW, LT, 2 * LW, LB - LT, 5, "$lip")
        r.poly(box(-LW + 6, LB - 6, LW - 6, LB - 1.5), "$lip.shade", stroke="none")
    part("handle")
    prof = P["handle"]
    if simple:
        chorded(r, mirror(prof[::-1]), "$wood", (2, -120), (6, -250))
    else:
        half = spline(prof[::-1], per=6, closed=False)
        r.poly(mirror(half), "$wood", smooth=rounded)
        r.poly(side_band(half, 7 if rounded else 5, 4 if rounded else 1.2, prof[-2][1] + 6, -152), "$wood.shade",
               stroke="none")
    w, a, b = P["collar"]
    if simple:
        r.poly(box(-w, a, w, b), "$lip")
    else:
        r.rrect(-w, a, 2 * w, b - a, 7 if rounded else 3, "$lip")
    part("grip")
    for pid, side in (("piece_1", -1), ("piece_2", 1)):
        part(pid)
        r.draw("wave")
        for k in (0, 1):
            pts = ring(P, k, side, 3 if simple else 9)
            r.poly(thick(pts, P["AW"], **({"join": "mitre", "cap": "butt"} if simple else {})), "$sound")
        r.draw()


def build(style: str) -> Rig:
    P = PROPS[style]
    r = Rig("Hand bell", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    draw(r, style, P)
    r.ground()
    w = round(2 * P["LW"] * HEIGHT_CM / -P["handle"][-1][1], 1)
    r.asset(style=style, size_cm={"h": HEIGHT_CM, "w": w, "d": w}, **META)
    r.view("side", {})
    r.state("quiet", {"clapper": {"rotate": 0}, "piece_1": {"swap": "plain"}, "piece_2": {"swap": "plain"}})
    r.state("ringing", {"clapper": {"rotate": 16}, "piece_1": {"swap": "wave"}, "piece_2": {"swap": "wave"}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} brass hand bell on a turned wooden handle (a school bell, 34 cm), "
                             "standing on its lip. States quiet (rest) and ringing (ring lines either side, the clapper "
                             "swung). Parts: handle, grip = the palm on it, clapper. " + r.wear_text())
    return r


def main(argv=None) -> int:
    return cli(build, META["id"], __doc__, argv)


if __name__ == "__main__":
    sys.exit(main())
