#!/usr/bin/env python3
""""sports_medal" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root = the ribbon V + the clasp, pivot at the ribbon's top centre), prop (the disc, pivot at
  the clasp: sway swings it from the ribbon) and wear (drawing-less, the ribbon's top centre: the point that sits
  at a person's collar), the same in every style;
- ``PROPS``: per style the ribbon and disc sizes;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + the silver / bronze colour variants + how it is worn.

    python scripts/dev/assets/items/sports_medal.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/sports_medal.py --style simple --save

Drawn front (a flat thing shows its face): two blue ribbon straps with a red centre stripe meet in a V at a gold
clasp; the gold disc hangs under it, its lowest point on y 0, an embossed star on its face. Rounded = a chunky toy
medal, soft straps, a round disc with a lighter face, a soft shade crescent on the lower right; simple = cut-card
straps with straight sides, a 12-facet disc, a straight-chord shade on the lower right; professional = a real-ratio
medal, slim straps, a rim ring round a lighter face, a hard shade crescent and a white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the disc centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, crescent, even, fillet, shade_split  # noqa: E402

META = dict(id="sports_medal", name="sports medal", emoji="1F3C5", group="activities", subgroup="award-medal",
            tags=["medal", "sports medal", "award", "prize", "winner", "gold", "champion", "wearable"],
            kind="object", template="object_rigid", drawn="front", main="medal", tier=1,
            aliases=["medal", "gold medal", "award medal"])
REAL_H = 20

# part id: (parent, z, std); the disc hangs in front of the ribbon
SKELETON = {"body": (None, 0, "body"), "prop": ("body", 1, "prop"), "wear": ("body", 2, None)}

PROPS = {
    "rounded": {"H": 166, "W": 104, "sw": 36, "cb": 18, "R": 40, "ch": 14, "cw": 22, "tab": 8},
    "simple": {"H": 168, "W": 98, "sw": 32, "cb": 16, "R": 38, "ch": 12, "cw": 20, "tab": 7},
    "professional": {"H": 172, "W": 84, "sw": 26, "cb": 13, "R": 34, "ch": 10, "cw": 16, "tab": 7},
}

COLOURS = {
    "rounded": {"medal": "#f0b040", "emblem": "#ffd23f", "ribbon": "#3d8bff", "stripe": "#e8443a",
                "line": "#5a3a10"},
    "simple": {"medal": "#ffc83f", "emblem": "#ffe27a", "ribbon": "#3d8bff", "stripe": "#e8443a",
               "line": "#8c6512"},
    "professional": {"medal": "#e2b843", "emblem": "#ecca62", "ribbon": "#3a7cc4", "stripe": "#c94a3f",
                     "line": "#5a4518", "gloss": "#ffffff"},
}
SILVER = {
    "rounded": {"medal": "#b8c4d2", "emblem": "#dfe6ee", "line": "#3a4350"},
    "simple": {"medal": "#b8c4d2", "emblem": "#dce3eb", "line": "#5c6672"},
    "professional": {"medal": "#c4cad1", "emblem": "#d9dee3", "line": "#474d55"},
}
BRONZE = {
    "rounded": {"medal": "#d9813f", "emblem": "#f0a868", "line": "#4f2810"},
    "simple": {"medal": "#d9813f", "emblem": "#eda56a", "line": "#7f4518"},
    "professional": {"medal": "#c07a46", "emblem": "#d39466", "line": "#4a2c18"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FIT = {"rounded": 0.74, "simple": 0.55, "professional": 0.5}


def joints(P):
    H, R, ch, tab = P["H"], P["R"], P["ch"], P["tab"]
    clasp_bottom = -2 * R - tab
    return {"body": (0.0, -H), "prop": (0.0, clasp_bottom), "wear": (0.0, -H)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, [round(J[pid][0], 2), round(J[pid][1], 2)], parent=parent, std=std, z=z)


def clasp_y(P):
    """(top, bottom) of the clasp bar where the straps meet."""
    bottom = -2 * P["R"] - P["tab"]
    return bottom - P["ch"], bottom


def strap_pts(P, side, m=0.0):
    """One strap: from the ribbon top (outer edge at W/2) down to the clasp; side -1 = left (behind), 1 = right.
    The bottom spans the clasp's whole width so the two straps cross there (m = inset)."""
    H, W, sw, cb = P["H"], P["W"], P["sw"], P["cb"]
    ct, _ = clasp_y(P)
    yb = ct + P["ch"] * 0.6
    s = side
    pts = [(s * W / 2 - s * m, -H + m), (s * (W / 2 - sw) + s * m * 0.4, -H + m),
           (-s * cb + s * m, yb - m), (s * cb - s * m, yb - m)]
    return pts if s > 0 else pts[::-1]


def stripe_pts(P, side, share=0.32):
    """The red centre stripe of a strap: the strap's middle share, clipped inside it."""
    H, W, sw, cb = P["H"], P["W"], P["sw"], P["cb"]
    ct, _ = clasp_y(P)
    yb = ct + P["ch"] * 0.6
    s = side
    tc, bc = s * (W / 2 - sw / 2), 0.0
    tw, bw = sw * share / 2, cb * share
    band = [(tc - tw, -H - 2), (tc + tw, -H - 2), (bc + bw, yb + 2), (bc - bw, yb + 2)]
    win = strap_pts(P, side, 1.2)
    out = clip(band, win if side > 0 else win)
    return [(round(x, 2), round(y, 2)) for x, y in out]


def star(cx, cy, ro, ri, n=5, rot=-90.0):
    pts = []
    for i in range(2 * n):
        a = math.radians(rot + 180.0 * i / n)
        rad = ro if i % 2 == 0 else ri
        pts.append((round(cx + rad * math.cos(a), 2), round(cy + rad * math.sin(a), 2)))
    return pts


def facets(cx, cy, rad, n=12, rot=-90.0 + 15.0):
    return [(round(cx + rad * math.cos(math.radians(rot + 360.0 * i / n)), 2),
             round(cy + rad * math.sin(math.radians(rot + 360.0 * i / n)), 2)) for i in range(n)]


def draw_rounded(r, J, P):
    R = P["R"]
    part(r, J, "body")
    for side in (-1, 1):
        r.poly(even(fillet(strap_pts(P, side), [8, 8, 4, 4]), 3), "$ribbon", smooth=True)
        st = stripe_pts(P, side, 0.36)
        if len(st) >= 3:
            r.poly(st, "$stripe", stroke="none")
    ct, cbm = clasp_y(P)
    r.rrect(-P["cw"], ct, 2 * P["cw"], P["ch"], P["ch"] / 2, "$medal")
    part(r, J, "prop")
    r.ellipse(0, -R, R, R, "$medal")
    r.rrect(-7, cbm - 3, 14, P["tab"] + 6, 5, "$medal")
    r.ellipse(0, -R, R * 0.7, R * 0.7, "$emblem", stroke="none")
    r.poly(star(0, -R - 1, R * 0.44, R * 0.19), "$medal", stroke="none")
    r.poly(crescent(0, -R, R - 6, R - 6, -10, 110, 9), "$medal.shade", smooth=True, stroke="none")
    part(r, J, "wear")


def draw_simple(r, J, P):
    R, H, W, cb = P["R"], P["H"], P["W"], P["cb"]
    ct, cbm = clasp_y(P)
    part(r, J, "body")
    for side in (-1, 1):
        r.poly(fillet(strap_pts(P, side), [3, 3, 2, 2]), "$ribbon")
        if side > 0:
            _, rdark = shade_split(strap_pts(P, 1, 1.5), (W / 2 - 10, -H - 1), (cb - 8, ct + 2), least=6)
            if rdark:
                r.poly(rdark, "$ribbon.shade", stroke="none")
        st = stripe_pts(P, side, 0.34)
        if len(st) >= 3:
            r.poly(st, "$stripe", stroke="none")
    r.rect(-P["cw"], ct, 2 * P["cw"], P["ch"], "$medal", r=2)
    part(r, J, "prop")
    disc = facets(0, -R, R)
    r.poly(disc, "$medal")
    r.rect(-6, cbm - 3, 12, P["tab"] + 6, "$medal", r=1.5)
    r.poly(facets(0, -R, R * 0.7), "$emblem", stroke="none")
    r.poly(star(0, -R - 1, R * 0.44, R * 0.19), "$medal", stroke="none")
    _, dark = shade_split(facets(0, -R, R - 1.5), (R * 1.0, -R * 1.35), (-R * 0.3, -1), least=6)
    if dark:
        r.poly(dark, "$medal.shade", stroke="none")
    part(r, J, "wear")


def draw_professional(r, J, P):
    R = P["R"]
    part(r, J, "body")
    for side in (-1, 1):
        r.poly(fillet(strap_pts(P, side), [1.5, 1.5, 1, 1]), "$ribbon")
        st = stripe_pts(P, side, 0.3)
        if len(st) >= 3:
            r.poly(st, "$stripe", stroke="none")
    s = strap_pts(P, 1, 1.0)
    r.poly([s[0], (s[0][0] - 5, s[0][1]), (s[3][0] - 3, s[3][1]), s[3]], "$ribbon.shade", stroke="none")
    ct, cbm = clasp_y(P)
    r.rect(-P["cw"], ct, 2 * P["cw"], P["ch"], "$medal", r=2)
    r.poly([(-P["cw"] + 1, cbm - 3.6), (P["cw"] - 1, cbm - 3.6), (P["cw"] - 1, cbm - 0.2), (-P["cw"] + 1, cbm - 0.2)],
           "$medal.shade", stroke="none")
    part(r, J, "prop")
    r.ellipse(0, -R, R, R, "$medal")
    r.rect(-4.5, cbm - 3, 9, P["tab"] + 5, "$medal", r=1.5)
    r.poly(crescent(0, -R, R - 2, R - 2, -5, 115, 6), "$medal.shade", stroke="none")
    r.ellipse(0, -R, R * 0.74, R * 0.74, "$emblem")
    r.poly(crescent(0, -R, R * 0.74 - 1.5, R * 0.74 - 1.5, 140, 290, 4), "$medal.shade", stroke="none")
    r.poly(star(0, -R - 1, R * 0.42, R * 0.18), "$medal")
    r.ellipse(-R * 0.58, -R * 1.5, 2.2, 8, "$gloss", rotate=40, stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky toy medal with soft straps, a lighter face, a star and a soft shade crescent",
        "simple": "a cut-card medal with straight straps, a 12-facet disc and a straight-chord shade",
        "professional": "a real-ratio medal with slim straps, a rim round a lighter face, an embossed star, a hard "
                        "shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Sports Medal", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    if not any(p["id"] == "wear" for p in r.data["parts"]):
        part(r, J, "wear")
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), 1)}, **META)
    r.variant("colour", "silver", colours=SILVER[style])
    r.variant("colour", "bronze", colours=BRONZE[style])
    r.wear("spine", "top", fit=FIT[style], spot=(0.0, y0))
    r.data["description"] = (
        f"{style.capitalize()} gold sports medal seen from the front, a blue ribbon with a red stripe in a V over a "
        f"gold disc with a star, the disc's bottom on the ground line: {LOOK[style]}; colour variants silver and "
        "bronze. Sway (default) swings the disc from the clasp. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "sports_medal"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"sports_medal-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
