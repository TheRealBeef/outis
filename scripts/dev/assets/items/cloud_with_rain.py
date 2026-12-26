#!/usr/bin/env python3
"""Cloud with rain in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root joint on y 0; the cloud floats above the rain) + prop (the rain, hangs from the cloud's
  underside and sways like rain in the wind), the same in every style;
- ``PROPS``: proportions per style (cloud base / top, rain drop size);
- ``draw_<style>(r, J, P)``: that style's own shapes (rounded: overlapping circle puffs on a soft base, round
  teardrops; simple: faceted cut-card cloud with a flat underside and kite drops; professional: smooth cumulus
  contour, hard underside shade, gloss streak, slim slanted drops);
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/cloud_with_rain.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/cloud_with_rain.py --style simple --save

Rig coords: y down, ground at y 0 (the lowest drop), x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig  # noqa: E402

META = dict(id="cloud_with_rain", name="cloud with rain", emoji="1F327 FE0F", group="travel_places",
            subgroup="sky & weather", tags=["cloud", "rain", "weather", "rainy", "shower", "sky"], kind="prop",
            template="object_rigid", size_cm={"h": 300, "w": 198}, ground=[0, 0], drawn="side", main="cloud", tier=1,
            aliases=["rain cloud", "rain", "raining"])

# part id: (parent, z); the rain hangs behind the cloud from its underside (its joint)
SKELETON = {"body": (None, 0), "prop": ("body", -1)}

PROPS = {
    "rounded": {"base": -78, "top": -154, "drop": 24, "dw": 16},
    "simple": {"base": -78, "top": -152, "drop": 24, "dw": 15},
    "professional": {"base": -80, "top": -150, "drop": 20, "dw": 8},
}
DROPS = [(-46, 0.0), (-16, 9.0), (14, 0.0), (44, 9.0)]
GAP = 12
LIFT = 72


for _p in PROPS.values():
    _p["base"] -= LIFT
    _p["top"] -= LIFT


def joints(P):
    return {"body": (0, 0), "prop": (0, P["base"] + 4)}


def part(r, J, pid, P=None):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z, emit=emit(P) if pid == "prop" else None)


def drop_tops(P):
    """Drop tip points of the emitted row, just under the cloud base."""
    y0 = P["base"] + GAP
    return [(x, y0 + dy) for x, dy in DROPS]


def emit(P):
    """Rain emitter: the row falls from under the cloud to the ground (y 0) in one cycle (distance = x the row's
    drawn height)."""
    row_h = P["drop"] + max(dy for _x, dy in DROPS)
    fall = -(P["base"] + GAP) - row_h
    return {"preset": "rain", "copies": 3, "distance": round(fall / row_h, 2)}


def teardrop(x, y, L, w, n=18, tilt=0.0):
    """Evenly spaced teardrop points: soft tip at (x, y) on top, round belly below; tilt in degrees (lean)."""
    pts = []
    for i in range(n):
        t = 2 * math.pi * i / n
        px = 0.5 * w * math.sin(t) * (math.sin(t / 2) ** 1.1) / 0.77
        py = L * (1 - math.cos(t)) / 2
        a = math.radians(tilt)
        pts.append((x + px * math.cos(a) - py * math.sin(a), y + px * math.sin(a) + py * math.cos(a)))
    return pts


def draw_rounded(r, J, P):
    b = P["base"]
    part(r, J, "body")
    r.rrect(-70, b - 28, 140, 28, 14, "$cloud")
    for cx, cy, rad in ((-48, b - 26, 24), (-12, b - 44, 32), (30, b - 34, 27), (56, b - 18, 18)):
        r.circle(cx, cy, rad, "$cloud")
    r.path(f"M -14 {b - 4} Q 48 {b - 3} 64 {b - 10} Q 74 {b - 18} 66 {b - 30} Q 66 {b - 18} 46 {b - 15} "
           f"Q 20 {b - 12} -14 {b - 4} Z", "$cloud.shade", stroke="none")
    part(r, J, "prop", P)
    for x, y in drop_tops(P):
        r.poly(teardrop(x, y, P["drop"], P["dw"]), "$rain", smooth=True)


def draw_simple(r, J, P):
    b = P["base"]
    pts = [(-64, b), (64, b), (74, b - 12), (76, b - 28), (68, b - 40), (52, b - 44), (46, b - 44), (44, b - 56),
           (34, b - 68), (16, b - 76), (-4, b - 74), (-20, b - 64), (-28, b - 52), (-32, b - 46), (-40, b - 54),
           (-56, b - 56), (-68, b - 46), (-76, b - 30), (-74, b - 12)]
    part(r, J, "body").poly(pts, "$cloud")
    r.poly([(76, b - 28), (74, b - 12), (64, b), (-6, b)], "$cloud.shade", stroke="none")
    part(r, J, "prop", P)
    L, w = P["drop"], P["dw"]
    for x, y in drop_tops(P):
        r.poly([(x, y), (x + w * 0.5, y + L * 0.55), (x + w * 0.42, y + L * 0.85), (x + w * 0.2, y + L),
                (x - w * 0.2, y + L), (x - w * 0.42, y + L * 0.85), (x - w * 0.5, y + L * 0.55)], "$rain")
        r.poly([(x + w * 0.5, y + L * 0.55), (x + w * 0.42, y + L * 0.85), (x + w * 0.2, y + L),
                (x - w * 0.05, y + L)], "$rain.shade", stroke="none")


PRO_LOBES = ((-56, 16, 20), (-32, 34, 26), (-2, 46, 30), (32, 38, 24), (56, 20, 20))


def _pro_inside(P, x, y):
    b = P["base"]
    if -64 <= x <= 64 and b - 22 <= y <= b:
        return True
    return any(math.hypot(x - cx, y - (b - up)) <= rad for cx, up, rad in PRO_LOBES)


def pro_outline(P, n=72):
    """Union of the lobes and the base slab, sampled on rays from the cloud centre (evenly spaced angles)."""
    cx, cy = 0, P["base"] - 22
    out = []
    for i in range(n):
        a = 2 * math.pi * i / n
        dx, dy = math.cos(a), math.sin(a)
        rr = 0.0
        while _pro_inside(P, cx + dx * (rr + 0.5), cy + dy * (rr + 0.5)) and rr < 200:
            rr += 0.5
        out.append((cx + dx * rr, cy + dy * rr))
    return out


def draw_professional(r, J, P):
    b = P["base"]
    pts = pro_outline(P)
    part(r, J, "body").poly(pts, "$cloud", smooth=True)
    cut = b - 12
    low = sorted((p for p in pts if p[1] > cut), key=lambda p: math.atan2(p[1] - (b - 22), p[0]))
    xs = [p[0] for p in low]
    edge = [(x, cut + 1.5 * math.sin(x / 8)) for x in range(int(min(xs)) + 6, int(max(xs)) - 5, 12)]
    r.poly(low + edge, "$cloud.shade", stroke="none")
    r.ellipse(-38, b - 50, 11, 3.6, "#ffffff", rotate=-32, stroke="none")
    part(r, J, "prop", P)
    for x, y in drop_tops(P):
        r.poly(teardrop(x + 4, y, P["drop"], P["dw"], tilt=14), "$rain", smooth=True)


COLOURS = {
    "rounded": {"cloud": "#eef2f8", "rain": "#3d8bff", "line": "#28344a"},
    "simple": {"cloud": "#e2e7ee", "rain": "#3d8bff", "line": "#556070"},
    "professional": {"cloud": "#c4cad1", "rain": "#3a7cc4", "line": "#4a525c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Cloud with rain", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    look = {"rounded": "puffy round", "simple": "faceted", "professional": "smooth cumulus"}[style]
    r.data["description"] = (f"{style.capitalize()} cloud with rain, side view: a {look} grey-white cloud with "
                             "blue raindrops falling from it to the ground, looping (emit rain).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g",
                                                  "cloud_with_rain"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"cloud_with_rain-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
