#!/usr/bin/env python3
""""stethoscope" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root = the headset: two ear tubes in a U with rubber ear tips and the yoke stem; pivot at the
  yoke's foot), prop (the hanging tube and the chest piece, pivot at the yoke's foot: sway swings it like a
  stethoscope held up by its yoke) and grip (drawing-less, the yoke: where a hand holds it), the same in every style;
- ``PROPS``: per style the headset, tube and chest-piece sizes;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + the black tube variant.

    python scripts/dev/assets/items/stethoscope.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/stethoscope.py --style simple --save

Drawn front (laid out flat, the way the thing is known): the silver U headset at the upper left with dark ear tips
at its two tops, a short yoke stem under it, the blue tube hanging down, curling round along the ground and up to
the right into the round chest piece (drum) at the right. Rounded = fat soft tubes, a big toy drum with a sky
face and a soft lower-right crescent; simple = cut-card tubes with straight runs and crisp bends, a faceted drum
with a straight-chord shade; professional = slim real-ratio tubes, a drum with a metal rim, a dark diaphragm, a
hard shade and a white gloss streak.

Held (attach): the anchor is the ground point (bottom centre); a scene attaches a person's hand to the ``grip``
part (the yoke), or attaches the stethoscope to {"to": <person>, "part": "hand_r", "point": "centre"} with ``at``
lifting it by about the drawn height of the yoke above the ground; it is drawn flat, not draped round a neck.

Rig coords: y down, ground at y 0, x 0 under the drawing's centre (r.ground()); light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import (Rig, bounds, crescent, ellipse_points, even, fillet, shade_split, spline,  # noqa: E402
                        thick)

META = dict(id="stethoscope", name="stethoscope", emoji="1FA7A", group="objects", subgroup="medical",
            tags=["stethoscope", "doctor", "nurse", "medical", "health", "hospital", "listen", "heartbeat"],
            kind="object", template="object_rigid", drawn="front", main="tube", tier=1,
            aliases=["doctor's stethoscope", "medical stethoscope"])
REAL_H = 40

# part id: (parent, z, std); the tube hangs behind the yoke stem
SKELETON = {"body": (None, 0, "body"), "prop": ("body", -1, "prop"), "grip": ("body", 1, None)}

PROPS = {
    "rounded": {"H": 150, "hw": 27, "yk": 0.50, "st": 9, "mw": 9, "tw": 12, "cr": 23, "tip": (8, 6), "cx": 80},
    "simple": {"H": 150, "hw": 26, "yk": 0.50, "st": 9, "mw": 7, "tw": 10, "cr": 21, "tip": (7, 5), "cx": 78},
    "professional": {"H": 150, "hw": 24, "yk": 0.48, "st": 10, "mw": 4.5, "tw": 6.5, "cr": 17, "tip": (5.5, 4),
                     "cx": 74},
}

COLOURS = {
    "rounded": {"tube": "#3d8bff", "metal": "#b8c4d2", "tip": "#555a63", "drum": "#bfe3ff", "line": "#143468"},
    "simple": {"tube": "#3d8bff", "metal": "#b8c4d2", "tip": "#555a63", "drum": "#a8d4ff", "line": "#22508f"},
    "professional": {"tube": "#3a7cc4", "metal": "#c4cad1", "tip": "#555a63", "drum": "#7f9cc0", "line": "#17324f",
                     "gloss": "#ffffff"},
}
BLACK = {
    "rounded": {"tube": "#555a63", "line": "#23262b", "drum": "#d6dce3"},
    "simple": {"tube": "#555a63", "line": "#2f333a", "drum": "#d6dce3"},
    "professional": {"tube": "#555a63", "line": "#23262b", "drum": "#9ea6b0"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def geometry(P):
    """Shared layout (before r.ground()): headset centre hx, yoke y, stem foot, drum centre, ear-tip tops."""
    H, hw = P["H"], P["hw"]
    hx = -40.0
    yk = -H * P["yk"]
    foot = (hx, yk + P["st"])
    drum = (hx + P["cx"], yk - 6 + P["cr"] * 0.2)
    tops = [(hx - hw - 4, -H + P["tip"][1] + 2), (hx + hw + 4, -H + P["tip"][1] + 2)]
    return {"hx": hx, "yk": yk, "foot": foot, "drum": drum, "tops": tops}


def joints(P):
    g = geometry(P)
    return {"body": g["foot"], "prop": g["foot"], "grip": (g["hx"], g["yk"])}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, [round(J[pid][0], 2), round(J[pid][1], 2)], parent=parent, std=std, z=z)


def tube_line(P, g):
    """The tube's centre line control points: down from the yoke, round along the ground, up into the drum's stem."""
    fx, fy = g["foot"]
    dx, dy = g["drum"]
    cr, tw = P["cr"], P["tw"]
    end = (dx - cr * 0.78, dy + cr * 0.78)
    return [(fx, fy - 3), (fx - 3, fy + 26), (fx + 6, -tw / 2 - 8), (fx + 30, -tw / 2),
            (end[0] - 4, -tw / 2 - 14), (end[0] - 1, end[1] + 6)], end


def headset_line(P, g, k=1.0):
    """The U of the ear tubes: from the left ear tip down to the yoke and up to the right one (k = bottom bend)."""
    hx, yk, hw = g["hx"], g["yk"], P["hw"]
    (lx, ly), (rx, ry) = g["tops"]
    return [(lx, ly + 3), (hx - hw, ly + 26), (hx - hw * 0.8, yk - 14 * k), (hx - hw * 0.35, yk - 1.5), (hx, yk),
            (hx + hw * 0.35, yk - 1.5), (hx + hw * 0.8, yk - 14 * k), (hx + hw, ry + 26), (rx, ry + 3)]


def ear_tips(r, P, g, fill="$tip", **kw):
    rx, ry = P["tip"]
    for (x, y), rot in zip(g["tops"], (-35, 35)):
        r.ellipse(x, y, rx, ry, fill, rotate=rot, **kw)


def draw_rounded(r, J, P):
    g = geometry(P)
    part(r, J, "body")
    r.poly(even(thick(spline(headset_line(P, g), 5, closed=False), P["mw"]), 2.5), "$metal", smooth=True)
    fx, fy = g["foot"]
    r.capsule((fx, g["yk"] - 2), (fx, fy + 2), P["mw"] / 2 + 1, fill="$metal")
    ear_tips(r, P, g)
    part(r, J, "prop")
    ctrl, end = tube_line(P, g)
    r.poly(even(thick(spline(ctrl, 6, closed=False), P["tw"]), 2.5), "$tube", smooth=True)
    dx, dy = g["drum"]
    cr = P["cr"]
    r.capsule(end, (dx - cr * 0.45, dy + cr * 0.45), P["mw"] / 2 + 1, fill="$metal")
    r.circle(dx, dy, cr, "$metal")
    r.circle(dx - 1.5, dy - 1.5, cr * 0.62, "$drum", stroke="none")
    r.poly(crescent(dx, dy, cr - 4, cr - 4, -20, 120, 6), "$metal.shade", smooth=True, stroke="none")
    part(r, J, "grip")


def facets(cx, cy, rad, n=10, rot=0.0):
    return [(round(cx + rad * math.cos(math.radians(rot + 360 * i / n)), 2),
             round(cy + rad * math.sin(math.radians(rot + 360 * i / n)), 2)) for i in range(n)]


def draw_simple(r, J, P):
    g = geometry(P)
    hx, yk, hw = g["hx"], g["yk"], P["hw"]
    (lx, ly), (rx, ry) = g["tops"]
    part(r, J, "body")
    u = [(lx, ly + 3), (hx - hw, yk - 22), (hx - hw * 0.55, yk), (hx + hw * 0.55, yk), (hx + hw, yk - 22),
         (rx, ry + 3)]
    r.poly(thick(u, P["mw"], join="mitre"), "$metal")
    fx, fy = g["foot"]
    r.rect(fx - P["mw"] / 2 - 1, yk - 2, P["mw"] + 2, fy - yk + 4, "$metal", r=1.5)
    for (x, y), rot in zip(g["tops"], (-35, 35)):
        tip = [(x - 7, y - 4.5), (x + 7, y - 4.5), (x + 5.5, y + 4.5), (x - 5.5, y + 4.5)]
        c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        r.poly(fillet([(x + (px - x) * c - (py - y) * s, y + (px - x) * s + (py - y) * c) for px, py in tip], 1.5),
               "$tip")
    part(r, J, "prop")
    dx, dy = g["drum"]
    cr, tw = P["cr"], P["tw"]
    end = (dx - cr * 0.78, dy + cr * 0.78)
    run = [(fx, fy - 3), (fx - 2, -tw / 2 - 16), (fx + 12, -tw / 2), (end[0] - 10, -tw / 2),
           (end[0] - 2, -tw / 2 - 12), (end[0], end[1] + 4)]
    r.poly(thick(run, P["tw"], join="mitre"), "$tube")
    sa = (dx - cr * 0.45, dy + cr * 0.45)
    ang = math.atan2(sa[1] - end[1], sa[0] - end[0])
    w = P["mw"] / 2 + 1
    nx, ny = -math.sin(ang) * w, math.cos(ang) * w
    r.poly([(end[0] + nx, end[1] + ny), (sa[0] + nx, sa[1] + ny), (sa[0] - nx, sa[1] - ny),
            (end[0] - nx, end[1] - ny)], "$metal")
    face = facets(dx, dy, cr, 10, 18)
    r.poly(fillet(face, 1.5), "$metal")
    inner = facets(dx - 1, dy - 1, cr * 0.6, 10, 18)
    _, dark = shade_split(facets(dx, dy, cr - 3, 10, 18), (dx - cr, dy + cr * 0.55), (dx + cr * 0.55, dy - cr),
                          least=6)
    if dark:
        r.poly(dark, "$metal.shade", stroke="none")
        r.poly(facets(dx - 1, dy - 1, cr * 0.6, 10, 18), "$drum", stroke="none")
        _, d2 = shade_split(inner, (dx - cr, dy + cr * 0.55), (dx + cr * 0.55, dy - cr), least=4)
        if d2:
            r.poly(d2, "$drum.shade", stroke="none")
    part(r, J, "grip")


def draw_professional(r, J, P):
    g = geometry(P)
    part(r, J, "body")
    r.poly(thick(spline(headset_line(P, g, 0.8), 6, closed=False), P["mw"]), "$metal")
    fx, fy = g["foot"]
    r.rect(fx - P["mw"] / 2 - 1, g["yk"] - 2, P["mw"] + 2, fy - g["yk"] + 3, "$metal", r=1)
    ear_tips(r, P, g)
    lx, ly = g["tops"][0]
    r.poly(thick([(lx + 1.5, ly + 12), (g["hx"] - P["hw"] + 0.5, ly + 34)], 1.4), "$gloss", stroke="none")
    part(r, J, "prop")
    ctrl, end = tube_line(P, g)
    r.poly(thick(spline(ctrl, 8, closed=False), P["tw"]), "$tube")
    dx, dy = g["drum"]
    cr = P["cr"]
    r.capsule(end, (dx - cr * 0.5, dy + cr * 0.5), P["mw"] / 2 + 0.6, r2=P["mw"] / 2 + 1.2, fill="$metal")
    r.circle(dx, dy, cr, "$metal")
    r.circle(dx, dy, cr * 0.72, "$drum")
    r.poly(crescent(dx, dy, cr * 0.72 - 1, cr * 0.72 - 1, -10, 110, 4), "$drum.shade", smooth=True, stroke="none")
    r.poly(crescent(dx, dy, cr - 1, cr - 1, -15, 115, 2.6), "$metal.shade", smooth=True, stroke="none")
    pts = ellipse_points(dx - cr * 0.3, dy - cr * 0.32, 1.4, 4.2, 16, 45)
    r.poly(pts, "$gloss", stroke="none")
    part(r, J, "grip")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "fat soft toy tubes and a big drum with a sky face and a soft crescent shade",
        "simple": "cut-card tubes with straight runs and crisp bends, a faceted drum with a straight-chord shade",
        "professional": "slim real-ratio tubes, a metal-rimmed drum with a dark diaphragm, a hard shade and gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Stethoscope", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), 1)}, **META)
    r.variant("colour", "black", colours=BLACK[style])
    r.data["description"] = (
        f"{style.capitalize()} stethoscope laid out flat, seen from the front: {LOOK[style]}. Silver U headset with "
        "dark ear tips at the upper left, the blue tube (variant black) hanging from the yoke, curling along the "
        "ground and up into the round chest piece at the right. Default motion sway swings the tube and chest "
        "piece (part prop) from the yoke. Holdable: a scene attaches a person's hand to the drawing-less part grip "
        "(the yoke), or attaches the stethoscope to {\"to\": <person>, \"part\": \"hand_r\", \"point\": "
        "\"centre\"} (its anchor is the bottom centre: lift it with \"at\"); drawn flat, not draped round a neck.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "stethoscope"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"stethoscope-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
