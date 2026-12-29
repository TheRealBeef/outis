#!/usr/bin/env python3
"""Wheel (a car wheel: rubber tyre on a five-spoke rim) in every style from one shared structure (the asset
prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the axle: the rim, which turns), tyre / tyre_low (upper and lower half of the
  tyre), shade and gloss; the last four are steady: the built-in ``roll`` (items row) turns the rim while the
  light stays top left and a flat stays on the ground;
- ``PROPS``: proportions per style (tyre, rim, hub radius, spoke width);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states whole / flat + the rim colour variants.

    python scripts/dev/assets/items/wheel.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/wheel.py --style simple --save

Flat: the axle sinks by R - low while the lower half squashes by the same amount about the axle, so the tyre stays
on the ground through the whole blend (its flat drawing is stored stretched to full depth).

Rig coords: y down, ground at y 0, x 0 under the axle; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, crescent, even, fillet, in_px, spline, split_pieces  # noqa: E402

META = dict(id="wheel", name="wheel", emoji="1F6DE", group="travel_places", subgroup="transport-ground",
            tags=["wheel", "tyre", "tire", "car wheel", "rim", "hubcap", "spare wheel", "flat tyre", "puncture"],
            kind="prop", template="object_rigid", drawn="side", main="tyre", tier=2,
            aliases=["tyre", "tire", "car wheel"])

# part: (parent, z, steady)
SKELETON = {"body": (None, 2, None), "tyre": ("body", 0, True), "tyre_low": ("body", 0.5, True),
            "shade": ("body", 1, True), "gloss": ("body", 3, True)}

PROPS = {
    "rounded": {"R": 66, "low": 52, "rim": 41, "well": 32, "hub": 13, "spoke": 5.5},
    "simple": {"R": 66, "low": 53, "rim": 42, "well": 35, "hub": 13, "spoke": (6.5, 5)},
    "professional": {"R": 66, "low": 54, "rim": 45, "well": 40.5, "hub": 10, "spoke": 0},
}
SIZE = {"h": 65, "w": 65, "d": 22}
N = 5


def part(r, J, pid):
    parent, z, steady = SKELETON[pid]
    if pid == "body":
        return r.part(pid, list(J["body"]), parent=parent, std=pid, z=z)
    return r.part(pid, list(J["body"]), parent=parent, z=z, steady=steady)


def polar(cy, rad, deg):
    a = math.radians(deg)
    return [rad * math.cos(a), cy + rad * math.sin(a)]


def arc(cy, rad, a0, a1, step=4):
    n = max(2, int(round(abs(a1 - a0) / step)))
    return [polar(cy, rad, a0 + (a1 - a0) * i / n) for i in range(n + 1)]


def sector(cy, r0, r1, a0, a1, half0, half1, rad):
    """A window between two spokes: a ring sector whose sides run parallel to the spokes (half0 / half1 = half the
    spoke's width at its inner / outer end), corners rounded."""
    d0, d1 = math.degrees(math.asin(half0 / r0)), math.degrees(math.asin(half1 / r1))
    pts = arc(cy, r1, a0 + d1, a1 - d1, 9) + arc(cy, r0, a1 - d0, a0 + d0, 14)
    n = len(arc(cy, r1, a0 + d1, a1 - d1, 9))
    rads = [0] * len(pts)
    for i in (0, n - 1, n, len(pts) - 1):
        rads[i] = rad
    return fillet(pts, rads, 5)


def spokes_at():
    return [-90 + 360.0 * i / N for i in range(N)]


def flat_low(cy, P, bulge, corner):
    """The lower half on the ground as it looks when flat (below the axle, relative to the sunk axle)."""
    R, low = P["R"], P["low"]
    right = [[R - 12, cy - 9]] + arc(cy, R, -8, 28, 4)
    x = R * math.cos(math.radians(28))
    right += [[x + bulge, cy + low - 11], [x + bulge - 5, cy + low]]
    pts = right + [[-a, b] for a, b in right[::-1]]
    rads = [0] * len(pts)
    k = len(right)
    rads[1] = rads[-2] = 3
    for i in (k - 3, k - 2, k - 1, k, k + 1, k + 2):
        rads[i] = corner
    return fillet(pts, rads, 6)


def stretch(pts, cy, P):
    """Stored stretched about the axle: the flat state squashes it back by low / R."""
    k = P["R"] / P["low"]
    return [[x, cy + (y - cy) * k] for x, y in pts]


def draw_tyre(r, J, P, bulge, corner, smooth=False):
    cy, R = J["body"][1], P["R"]
    def half(a0, a1):
        pts = arc(cy, R, a0, a1, 4)
        if not smooth:
            return pts
        return even(fillet(pts, [5] + [0] * (len(pts) - 2) + [5], 5), 3)

    part(r, J, "tyre")
    r.poly(half(-190, 10), "$tyre", smooth=smooth)
    part(r, J, "tyre_low")
    r.poly(half(-10, 190), "$tyre", smooth=smooth)
    low = flat_low(cy, P, bulge, corner)
    pts = stretch(low, cy, P)
    r.draw("flat").poly(even(pts, 3) if smooth else pts, "$tyre", smooth=smooth).draw()
    return low


def under(cy, P, pts, gap):
    """A shade piece cut off at the flat tyre's ground line (gap: clear of the edge)."""
    y = cy + P["low"] - gap
    return split_pieces(clip(pts, [[-90, cy + 1], [90, cy + 1], [90, y], [-90, y]]))


def flat_shade(cy, P, bulge, gap, wide):
    """The flat tyre's lower-right shade: down the side, round the bulge and along the ground, thinning out."""
    rr, low = P["R"] - gap, P["low"] - gap
    x = rr * math.cos(math.radians(28)) + bulge
    outer = arc(cy, rr, 2, 26, 4) + fillet([[x, cy + low - 12], [x - 4, cy + low], [-24, cy + low]], [0, 6, 0], 5)
    inner = spline([[-24, cy + low], [18, cy + low - wide * 0.5], [x - wide * 2.2, cy + low - wide * 1.2],
                    [x - wide * 1.2, cy + low - wide * 2.4], [rr - wide * 0.45, cy + 14], polar(cy, rr, 2)], 6, closed=False)
    return outer + inner[1:-1]


def draw_rounded(r, J, P):
    cy, R = J["body"][1], P["R"]
    draw_tyre(r, J, P, 6, 9, smooth=True)
    part(r, J, "shade")
    cres = crescent(0, cy, R - 4, R - 4, -25, 115, 12)
    r.poly(cres, "$tyre.shade", smooth=True, stroke="none")
    r.draw("flat")
    r.poly(stretch(flat_shade(cy, P, 6, 4, 11), cy, P), "$tyre.shade", stroke="none")
    r.draw()
    part(r, J, "gloss")
    part(r, J, "body")
    r.circle(0, cy, P["rim"], "$rim", stroke="none")
    for a in spokes_at():
        r.poly(sector(cy, P["hub"] + 2, P["well"], a, a + 360 / N, P["spoke"], P["spoke"], 5), "$well", stroke="none")
    r.circle(0, cy, P["hub"] * 0.6, "$rim.shade", stroke="none")


def draw_simple(r, J, P):
    cy, R = J["body"][1], P["R"]
    low = draw_tyre(r, J, P, 6, 2.5)
    a, b = (-R * 0.5, cy + R + 4), (R + 4, cy - R * 0.45)
    part(r, J, "shade")
    _lit, dark = chord_split(arc(cy, R - 0.3, 0, 356, 4), a, b, least=6)
    r.poly(dark, "$tyre.shade", stroke="none")
    r.draw("flat")
    _lit, dark = chord_split([[x * 0.995, y] for x, y in low], (-R * 0.4, cy + P["low"] + 4), (R + 4, cy - 2), least=6)
    for pc in under(cy, P, dark, 0.3):
        r.poly(stretch(pc, cy, P), "$tyre.shade", stroke="none")
    r.draw()
    part(r, J, "gloss")
    part(r, J, "body")
    r.circle(0, cy, P["rim"], "$rim", stroke="none")
    w0, w1 = P["spoke"]
    for a in spokes_at():
        r.poly(sector(cy, P["hub"] + 4, P["well"], a, a + 360 / N, w0, w1, 1.5), "$well", stroke="none")
    hub = [polar(cy, P["hub"], -90 + 36 + 72 * i) for i in range(5)]
    r.poly(hub, "$rim.shade", stroke="none")


def draw_professional(r, J, P):
    cy, R = J["body"][1], P["R"]
    draw_tyre(r, J, P, 5, 6)
    cover = arc(cy, R - 0.4, -13, 13, 2) + arc(cy, R - 0.4, 167, 193, 2)
    r.on("tyre_low")                           # the two halves meet without an inner line
    r.poly(cover, "$tyre", stroke="none")
    r.draw("flat").poly(stretch([[x, min(y, cy + 12)] for x, y in cover], cy, P), "$tyre", stroke="none").draw()
    part(r, J, "shade")
    r.poly(crescent(0, cy, R - 0.4, R - 0.4, -35, 125, 9), "$tyre.shade", smooth=True, stroke="none")
    r.draw("flat")
    r.poly(stretch(flat_shade(cy, P, 5, 0.6, 8), cy, P), "$tyre.shade", stroke="none")
    r.draw()
    part(r, J, "gloss")
    r.poly(crescent(0, cy, R - 6, R - 6, 200, 250, 4.5), "$tyre.light", smooth=True, stroke="none")
    r.poly(crescent(0, cy, P["rim"] - 0.8, P["rim"] - 0.8, 195, 262, 2.6), "#ffffff", smooth=True, stroke="none")
    part(r, J, "body")
    r.circle(0, cy, P["rim"], "$rim")
    for a in spokes_at():                      # five twin spokes: wide windows between, a slot inside each pair
        r.poly(sector(cy, 17, P["well"], a + 11, a + 61, 2.2, 2.2, 2.5), "$well", stroke="none")
        r.poly(sector(cy, 23, P["well"], a - 11, a + 11, 2.4, 2.4, 1.2), "$well", stroke="none")
    r.circle(0, cy, P["hub"], "$rim.light")
    for a in spokes_at():
        r.circle(*polar(cy, 13.6, a), 1.7, "$well", stroke="none")
    r.circle(0, cy, 5, "$rim.shade", stroke="none")
    r.capsule(polar(cy, P["well"] - 7, 36 - 90), polar(cy, P["well"] + 0.5, 36 - 90), 1.3, 1.3, "$rim.light",
              stroke="none")


COLOURS = {
    "rounded": {"tyre": "#76818f", "rim": "#d3dce7", "well": "#3f454f", "line": "#2f3a48"},
    "simple": {"tyre": "#6b7380", "rim": "#c6d0dc", "well": "#444a54", "line": "#3d434c"},
    "professional": {"tyre": "#69707a", "rim": "#c4cad1", "well": "#3a3f47", "line": "#2f3a48"},
}
RIMS = {
    "gold": {"rounded": "#ffd23f", "simple": "#ffd23f", "professional": "#e2b843"},
    "red": {"rounded": "#e8443a", "simple": "#e8443a", "professional": "#c94a3f"},
    "white": {"rounded": "#fff3dc", "simple": "#fff3dc", "professional": "#f8efdc"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat soft tyre on a toy rim with five pill spokes",
        "simple": "a plain tyre with one straight shade cut, five straight-cut spokes and a five-sided hub",
        "professional": "a low-profile tyre on an alloy rim with five twin spokes, wheel nuts and a valve"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = {"body": (0, -P["R"])}
    r = Rig("Wheel", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    k = P["low"] / P["R"]
    r.state("whole", {"body": {"y": 0}, "tyre_low": {"swap": "plain", "scale_y": 1},
                      "shade": {"swap": "plain", "scale_y": 1}})
    r.state("flat", {"body": {"y": in_px(P["R"] - P["low"])}, "tyre_low": {"swap": "flat", "scale_y": k},
                     "shade": {"swap": "flat", "scale_y": k}})
    r.variant("rim", "silver", colours={"rim": COLOURS[style]["rim"]})
    for name, tone in RIMS.items():
        r.variant("rim", name, colours={"rim": tone[style]})
    r.data["description"] = (f"{style.capitalize()} car wheel seen from the side: {LOOK[style]}; roll turns the rim "
                             "as it travels; states whole and flat (a punctured tyre, the axle sunk); rim silver, "
                             "gold, red or white.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "night", "I4", "wheel"),
                    help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"wheel-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
