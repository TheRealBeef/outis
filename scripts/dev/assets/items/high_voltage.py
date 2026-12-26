#!/usr/bin/env python3
"""High voltage (a zig-zag lightning bolt) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the bolt, one rigid piece) + glow (``Rig.glow`` halo behind it, shown at rest and in
  state on, hidden in state off), the same in every style. Default motion flicker (items row): the glow wavers and
  the bolt pulses a touch; the sky props' drift / float / spin / pulse move the whole drawing;
- ``PROPS``: the bolt's seven corners per style (top edge, step, bottom tip, inner step) + corner radii;
- ``draw_<style>(r, J, P)``: that style's own shapes (rounded: one fat soft hull, flat, thick deep ink; simple: a
  crisp cut-card bolt with a straight-chord shade down the lower-right side of each blade; professional: a slim
  sharp bolt bevelled along its ridge (the lower-right halves in the shade tone) with a light streak on the
  upper-left edge);
- ``build(style)``: skeleton + drawing + metadata + states.

    python scripts/dev/assets/items/high_voltage.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/high_voltage.py --style simple --save

The bolt is two convex blades (upper quad, lower wedge) sharing the cut P2 -> P5, so each blade takes its own
chord / ridge shade. Rig coords: y down, the bottom tip on y 0, x 0 under the centre; light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, fillet, shade_split, soft  # noqa: E402

META = dict(id="high_voltage", name="high voltage", emoji="26A1", group="travel_places", subgroup="sky & weather",
            tags=["high voltage", "lightning", "bolt", "electric", "electricity", "zap", "power", "danger",
                  "thunder", "weather"],
            kind="prop", template="object_rigid", size_cm={"h": 80, "w": 46}, drawn="side", main="bolt", tier=1,
            aliases=["lightning", "lightning bolt", "zap", "electricity", "thunderbolt"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"pts": [(0, -154), (58, -154), (29, -96), (56, -96), (-29, 0), (0, -58), (-38, -58)],
                "rad": [10, 10, 6, 10, 8, 6, 10], "glow": (8, -78, 44)},
    "simple": {"pts": [(8, -150), (50, -150), (21, -91), (46, -91), (-28, 0), (-7, -63), (-34, -63)],
               "rad": [2.5, 2.5, 0, 2.5, 1.5, 0, 2.5], "glow": (8, -76, 44), "chord": 0.12},
    "professional": {"pts": [(13, -152), (47, -152), (19, -93), (41, -93), (-27, 0), (-6, -65), (-30, -65)],
                     "rad": [1.5, 1.5, 0, 1.5, 0.8, 0, 1.5], "glow": (8, -78, 42)},
}


def joints(P):
    gx, gy, _ = P["glow"]
    return {"body": (0.0, -76.0), "glow": (gx, gy)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def blades(pts):
    """The bolt's two convex blades: upper (P6, P0, P1, P2, P5) and lower (P2, P3, P4, P5)."""
    p0, p1, p2, p3, p4, p5, p6 = pts
    return [p6, p0, p1, p2, p5], [p2, p3, p4, p5]


def axis_chord(top, bottom, shift):
    """A line along a blade's axis (top mid -> bottom tip), moved ``shift`` px to its right and lengthened so it
    crosses the whole blade."""
    (ax, ay), (bx, by) = top, bottom
    dx, dy = bx - ax, by - ay
    n = math.hypot(dx, dy)
    px, py = -dy / n, dx / n
    if px < 0:
        px, py = -px, -py
    ax, ay, bx, by = ax + px * shift, ay + py * shift, bx + px * shift, by + py * shift
    return (ax - dx * 0.4, ay - dy * 0.4), (bx + dx * 0.4, by + dy * 0.4)


def blade_axes(pts):
    p0, p1, p2, p3, p4, p5, p6 = pts
    up = (((p0[0] + p1[0]) / 2, p0[1]), ((p2[0] + p5[0]) / 2, (p2[1] + p5[1]) / 2))
    lo = (((p2[0] + p3[0]) / 2, p2[1]), p4)
    return up, lo


def draw_rounded(r, J, P):
    part(r, J, "body").poly(soft(P["pts"], P["rad"], 96), "$bolt", smooth=True)


def draw_simple(r, J, P):
    pts = P["pts"]
    part(r, J, "body").poly(fillet(pts, P["rad"], 3), "$bolt")
    for blade, (top, bot) in zip(blades(pts), blade_axes(pts)):
        half = min(abs(pts[1][0] - pts[0][0]), abs(pts[3][0] - pts[2][0])) / 2
        a, b = axis_chord(top, bot, half * P["chord"])
        _, dark = shade_split(blade, a, b, least=5)
        if dark:
            r.poly(dark, "$bolt.shade", stroke="none")


def draw_professional(r, J, P):
    pts = P["pts"]
    part(r, J, "body").poly(fillet(pts, P["rad"], 3), "$bolt")
    for blade, (top, bot) in zip(blades(pts), blade_axes(pts)):
        a, b = axis_chord(top, bot, 0.0)
        _, dark = shade_split(blade, a, b, least=4)
        if dark:
            r.poly(dark, "$bolt.shade", stroke="none")
    (x6, y6), (x0, y0) = pts[6], pts[0]
    ex, ey = x0 - x6, y0 - y6
    n = math.hypot(ex, ey)
    ix, iy = ey / n, -ex / n
    if ix < 0:
        ix, iy = -ix, -iy

    def at(t, d):
        return (round(x6 + ex * t + ix * d, 2), round(y6 + ey * t + iy * d, 2))
    r.poly([at(0.3, 4.0), at(0.78, 3.6), at(0.8, 6.4), at(0.34, 7.6)], "$bolt.light", stroke="none")


COLOURS = {
    "rounded": {"bolt": "#ffd23f", "line": "#5a4410"},
    "simple": {"bolt": "#ffd23f", "line": "#8c6d14"},
    "professional": {"bolt": "#e2b843", "line": "#5c4818"},
}
GLOW = {"rounded": "#ffe680", "simple": "#ffdf5a", "professional": "#f2d26a"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a fat soft toy bolt in flat bright yellow",
        "simple": "a crisp cut-card bolt with a straight-chord shade down each blade",
        "professional": "a slim sharp bolt bevelled along its ridge with a light streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("High voltage", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    gr = P["glow"][2]
    J2 = {"glow": (round((x0 + x1) / 2, 2), round((y0 + y1) / 2, 2))}
    r.view("side", {})
    r.state("on", {"body": {"scale": 1.0}})
    r.state("off", {"body": {"scale": 1.0}})
    # the charged bolt glows (a soft halo behind it, no rays: rays would read as a sun); flicker wavers it; at
    # rest too (state off hides it)
    r.glow(J2["glow"], gr, GLOW[style], states=("on",), rays=0, parent="body", z=-5, rest=True)
    r.data["description"] = (f"{style.capitalize()} high voltage: {LOOK[style]}. One rigid piece with a soft glow "
                             "behind it (flicker by default: the glow wavers, the bolt pulses a touch); states on "
                             "(glow) / off (no glow). No ground shadow: a sky / sign prop to place beside a scene.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "high_voltage"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"high_voltage-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
