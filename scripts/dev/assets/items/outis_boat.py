#!/usr/bin/env python3
"""The Outis logo's sailboat as a prop for the Outis cow, rounded style only, mirroring the logo.

    python scripts/dev/assets/items/outis_boat.py          # check sheet (no save)
    python scripts/dev/assets/items/outis_boat.py --save   # check, and save when the self-check is clear

Rig px = logo units x K, x 0 at the logo's centre (32), the wave's lowest point on y 0.

Parts (rig kind vehicle, template object_rigid like the catalogue sailboat):
  body   waterline root (no drawing): drive rocks and bobs the whole boat as it travels.
  hull   std stem_1, pivot under the keel: sway rocks the hull and all it carries.
  prop   mast + sail, pivot at the mast foot: sway swings it and fills / slackens the sail.
  wave   std leaf, on the body: sway tilts the swell line.
  deck   mount point (no drawing) at the deck line, over the hull's middle: where the cow's hooves stand.
At L1: rest "sway" (or do "sway") = bobbing at anchor; do "drive" (alias "roll") = sailing across.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), os.path.dirname(os.path.abspath(__file__))]

from outis_anim import Rig  # noqa: E402

STYLE = "rounded"
META = dict(id="outis_boat", name="Outis boat", group="travel_places", subgroup="transport-water",
            tags=["boat", "sailboat", "mascot", "outis", "logo", "water", "transport"], kind="vehicle",
            template="object_rigid", drawn="side", main="hull",
            aliases=["outis boat", "outis sailboat", "logo boat", "mascot boat"])
K = 3.2
CM_PER_UNIT = 150 / 26.4
WAVE_W, MAST_W = 3.5, 1.8
COLOURS = {"hull": "#f1ac95", "sail": "#f1ac95", "mast": "#e8744f", "wave": "#e8744f", "line": "#a3472a"}
LINE_W = 3
OUTLINE = 0.0096


def P(x, y):
    return [round((x - 32.0) * K, 2), round((y - 61.0) * K, 2)]


def fillet(pts, rad, n=3):
    """A polygon (logo units) with each corner rounded by an arc of radius rad, evenly spaced, in rig px."""
    out = []
    m = len(pts)
    for i, p in enumerate(pts):
        a, b = pts[i - 1], pts[(i + 1) % m]
        ua = [(a[0] - p[0]), (a[1] - p[1])]
        ub = [(b[0] - p[0]), (b[1] - p[1])]
        la, lb = math.hypot(*ua), math.hypot(*ub)
        ua, ub = [ua[0] / la, ua[1] / la], [ub[0] / lb, ub[1] / lb]
        ang = math.acos(max(-1.0, min(1.0, ua[0] * ub[0] + ua[1] * ub[1])))
        t = min(rad / math.tan(ang / 2), la * 0.45, lb * 0.45)
        s0 = [p[0] + ua[0] * t, p[1] + ua[1] * t]
        s1 = [p[0] + ub[0] * t, p[1] + ub[1] * t]
        for k in range(n + 1):
            u = k / n
            out.append(((1 - u) ** 2 * s0[0] + 2 * (1 - u) * u * p[0] + u * u * s1[0],
                        (1 - u) ** 2 * s0[1] + 2 * (1 - u) * u * p[1] + u * u * s1[1]))
    even = []
    for i, a in enumerate(out):
        b = out[(i + 1) % len(out)]
        steps = max(1, int(math.hypot(b[0] - a[0], b[1] - a[1]) / 1.2))
        even += [(a[0] + (b[0] - a[0]) * j / steps, a[1] + (b[1] - a[1]) * j / steps) for j in range(steps)]
    return [P(*q) for q in even]


def wave_line(n=26):
    segs = [((6, 57), (19, 50), (32, 57)), ((32, 57), (45, 64), (58, 57))]
    out = []
    for si, (p0, p1, p2) in enumerate(segs):
        for i in range(n // 2 + (1 if si else 0)):
            t = i / (n // 2)
            out.append(((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
                        (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]))
    return out


def band(cl, w):
    """The logo's round-capped stroke as a filled band (logo units in, rig px out)."""
    left, right = [], []
    n = len(cl)
    for i, p in enumerate(cl):
        q0, q1 = cl[max(0, i - 1)], cl[min(n - 1, i + 1)]
        dx, dy = q1[0] - q0[0], q1[1] - q0[1]
        d = math.hypot(dx, dy) or 1.0
        left.append(P(p[0] - dy / d * w / 2, p[1] + dx / d * w / 2))
        right.append(P(p[0] + dy / d * w / 2, p[1] - dx / d * w / 2))

    def cap(p, u, nrm, a0, a1):
        """A half circle round end p: outward u, from angle a0 to a1 (0 = straight out, 90 = the normal side)."""
        out = []
        for i in range(1, 6):
            a = math.radians(a0 + (a1 - a0) * i / 6)
            out.append(P(p[0] + (u[0] * math.cos(a) + nrm[0] * math.sin(a)) * w / 2,
                         p[1] + (u[1] * math.cos(a) + nrm[1] * math.sin(a)) * w / 2))
        return out

    def unit(a, b):
        d = math.hypot(b[0] - a[0], b[1] - a[1]) or 1.0
        return ((b[0] - a[0]) / d, (b[1] - a[1]) / d)
    ue, us = unit(cl[-2], cl[-1]), unit(cl[1], cl[0])
    ne, ns = (-ue[1], ue[0]), (-us[1], us[0])
    return left + cap(cl[-1], ue, ne, 90, -90) + right[::-1] + cap(cl[0], us, ns, 90, -90)

def build() -> Rig:
    r = Rig("Outis boat", "vehicle", line={"colour": "$line", "width": LINE_W}, colours=dict(COLOURS))
    r.asset(style=STYLE, **META)
    r.part("body", P(32, 50), std="body", z=0)
    r.part("hull", P(32, 52), parent="body", std="stem_1", z=2)
    r.poly(fillet([(8, 44), (56, 44), (50, 52), (14, 52)], 0.9), "$hull", smooth=True)
    r.part("deck", P(31.4, 44), parent="hull")
    r.part("prop", P(12, 44), parent="hull", std="prop", z=1)
    r.poly(fillet([(12.4, 4.6), (12.4, 22), (25, 22)], 0.8), "$sail", smooth=True)
    r.capsule(P(12, 4.0), P(12, 44.2), MAST_W * K / 2, MAST_W * K / 2, "$mast")
    r.part("wave", P(32, 57), parent="body", std="leaf", z=1)
    r.poly(band(wave_line(), WAVE_W), "$wave", smooth=True)
    r.render(outline_weight=OUTLINE)
    r.data["description"] = ("The Outis boat (the app logo's sailboat, rounded style only): light triangular sail on a "
                             "thin mast, light trapezoid hull, coral wave line; part deck = where the Outis cow stands. "
                             "sway = rocks at anchor (sail swings, swell tilts); drive = sails across, bobbing.")
    return r


def sized() -> dict:
    from src.gallery.visuals import rigs as R
    raw = build().data
    x0, y0, x1, y1 = R.bounds(R.validate_rig(raw)[0])
    raw["asset"]["size_cm"] = {"h": round((y1 - y0) / K * CM_PER_UNIT), "w": round((x1 - x0) / K * CM_PER_UNIT)}
    return raw


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23c", "outis"))
    ap.add_argument("--save", action="store_true", help="write the pack when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file name suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    raw = sized()
    sheet, found = SH.check_sheet(raw)
    sheet.save(os.path.join(a.out, f"outis_boat-{STYLE}-sheet{a.tag}.png"))
    if a.save and not found:
        print("saved", AS.save_item(raw))
    print(STYLE, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
