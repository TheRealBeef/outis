#!/usr/bin/env python3
"""Woman's clothes (a blouse) in every style from one shared structure (the asset prompt, Making assets guide).

- ``SKELETON``: body (root: bodice, puffed short sleeves with cuffs, collar, buttons, waist band) + prop (the flared
  hem frill, its joint at the waist centre, behind the band) + wear (drawing-less: the collar line, where the blouse
  sits on a wearer's chest), the same in every style;
- ``PROPS``: proportions per style; ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + colour variants.

    python scripts/dev/assets/items/womans_clothes.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/womans_clothes.py --style simple --save

Drawn face-on. Default motion sway (items row): the hem frill swishes about the waist.
Rounded = balloon sleeves (ellipses) on a soft bodice, petal collar; simple = straight-sided card blocks, faceted
sleeves, pointed collar, chord shades; professional = a fitted contour with gathered sleeves, a wavy hem, fold
creases, a shade side and a light streak.
Rig coords: y down, the hem on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, even, fillet, shade_split, soft, spline  # noqa: E402

META = dict(id="womans_clothes", name="woman’s clothes", emoji="1F45A", group="objects", subgroup="clothing",
            tags=["blouse", "woman's clothes", "womans clothes", "top", "shirt", "clothing", "clothes", "fashion",
                  "wearable"],
            kind="object", template="object_rigid", drawn="front", main="blouse", tier=2)
REAL_H = 62

# part id: (parent, z, std)
SKELETON = {"body": (None, 0, "body"), "prop": ("body", -1, "prop"), "wear": ("body", 1, None)}

# H top; ni / nd neck half width, V depth; sx, sy shoulder end; ax, ay underarm; ww, wy waist; bh band height;
# hw hem half width
PROPS = {
    "rounded": {"H": 132, "ni": 20, "nd": 30, "sx": 46, "sy": 122, "ax": 43, "ay": 78, "ww": 37, "wy": 48,
                "bh": 11, "hw": 58},
    "simple": {"H": 134, "ni": 18, "nd": 30, "sx": 44, "sy": 125, "ax": 41, "ay": 84, "ww": 33, "wy": 48,
               "bh": 9, "hw": 54},
    "professional": {"H": 138, "ni": 16, "nd": 34, "sx": 41, "sy": 129, "ax": 38, "ay": 90, "ww": 30, "wy": 50,
                     "bh": 6, "hw": 47},
}


def joints(P):
    return {"body": (0.0, 0.0), "prop": (0.0, -P["wy"] + P["bh"] / 2), "wear": (0.0, -P["H"] + 4)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def flip(pts):
    return [(-x, y) for x, y in pts]


def both(right):
    """A symmetric outline from its right half, top to bottom."""
    return list(right) + flip(right)[::-1]


def bodice(P):
    return both([(P["ni"], -P["H"]), (P["sx"], -P["sy"]), (P["ax"], -P["ay"]), (P["ww"], -P["wy"]),
                 (P["ww"], -P["wy"] + P["bh"])])


def neck(P):
    """The inside back of the neck, seen in the V opening."""
    return [(-P["ni"], -P["H"]), (P["ni"], -P["H"]), (0, -P["H"] + P["nd"])]


def shoulder_y(P, x):
    return -P["H"] + (P["H"] - P["sy"]) * (x - P["ni"]) / (P["sx"] - P["ni"])


def draw_rounded(r, J, P):
    part(r, J, "body")
    r.poly(soft(bodice(P), [4, 14, 8, 5, 4, 4, 5, 8, 14, 4], count=56), "$blouse", smooth=True)
    for s in (1, -1):
        r.capsule([s * 56, -78], [s * 73, -85], 9.5, fill="$trim")
        r.ellipse(s * 58, -104, 27, 23, "$blouse", rotate=s * 28)
    r.poly(neck(P), "$blouse.shade", stroke="none")
    for s in (1, -1):
        petal = [(0, -P["H"] + P["nd"] - 1), (P["ni"] - 1, -P["H"] + 1), (P["ni"] + 11, shoulder_y(P, P["ni"] + 11) + 1),
                 (P["ni"] + 13, -P["H"] + 25), (P["ni"] - 1, -P["H"] + 39)]
        r.poly(soft([(s * x, y) for x, y in petal], [1, 1, 3, 9, 9], count=32), "$trim", smooth=True, stroke="none")
    for y in (-83, -65):
        r.circle(0, y, 4.6, "$trim", stroke="none")
    r.poly(soft(both([(P["ww"] + 2, -P["wy"]), (P["ww"] + 2, -P["wy"] + P["bh"])]), 5, count=32), "$trim", smooth=True)
    part(r, J, "prop")
    top = -P["wy"] + 3
    hw = P["hw"]
    hem = [(hw, -8), (hw * 0.62, 0), (hw * 0.33, -5), (0, 0)]
    r.poly(soft(both([(P["ww"] - 1, top)] + hem[:-1]), [3, 10, 10, 10, 10, 10, 10, 3], count=64), "$blouse",
           smooth=True)
    r.poly(soft([(P["ww"] - 10, top + 9), (P["ww"] - 1, top + 9), (hw - 3, -10), (hw * 0.68, -3), (hw * 0.52, -4)],
                [2, 2, 7, 6, 2], count=32),
           "$blouse.shade", smooth=True, stroke="none")
    part(r, J, "wear")


def sleeve_simple(s):
    puff = [(38, -126), (54, -127), (73, -114), (81, -96), (78, -82), (50, -76), (38, -86)]
    cuff = [(50, -80), (77, -86), (75, -73), (52, -68)]
    return [(s * x, y) for x, y in puff], [(s * x, y) for x, y in cuff]


def draw_simple(r, J, P):
    part(r, J, "body")
    bod = fillet(bodice(P), 2, 3)
    r.poly(bod, "$blouse")
    dark = shade_split(bod, (-6, -P["wy"] + 12), (P["sx"] + 6, -P["ay"] - 14), least=6)[1]
    if dark:
        r.poly(dark, "$blouse.shade", stroke="none")
    for s in (1, -1):
        puff, cuff = sleeve_simple(s)
        r.poly(fillet(cuff, 2, 3), "$trim")
        hull = fillet(puff, 3, 3)
        r.poly(hull, "$blouse")
        cut = ((42, -72), (88, -106)) if s > 0 else ((-84, -80), (-36, -94))
        dark = shade_split(hull, *cut, least=6)[1]
        if dark:
            r.poly(dark, "$blouse.shade", stroke="none")
    r.poly(neck(P), "$blouse.shade", stroke="none")
    for s in (1, -1):
        col = [(0, -P["H"] + P["nd"]), (P["ni"], -P["H"] + 0.5), (P["ni"] + 10, shoulder_y(P, P["ni"] + 10) + 0.5),
               (P["ni"] + 11, -P["H"] + 37)]
        r.poly([(s * x, y) for x, y in col], "$trim", stroke="none")
    for y in (-88, -72, -56):
        r.circle(0, y, 3.4, "$trim", stroke="none")
    r.rect(-P["ww"] - 2, -P["wy"], 2 * P["ww"] + 4, P["bh"], "$trim", r=1.3)
    part(r, J, "prop")
    top = -P["wy"] + 3
    hw = P["hw"]
    fr = fillet(both([(P["ww"] - 1, top), (hw, -5), (hw * 0.5, 0)]), [0, 3, 2, 2, 3, 0], 3)
    r.poly(fr, "$blouse")
    dark = shade_split(fr, (hw * 0.1, 3), (P["ww"] + 8, top - 2), least=6)[1]
    if dark:
        r.poly(dark, "$blouse.shade", stroke="none")
    part(r, J, "wear")


def draw_professional(r, J, P):
    part(r, J, "body")
    H, ww, wy, ax, ay = P["H"], P["ww"], P["wy"], P["ax"], P["ay"]
    side = spline([(ax, -ay), (ax - 1, -ay + 10), (ww + 1, -wy - 9), (ww, -wy)], 5, closed=False)
    bod = both([(P["ni"], -H), (P["sx"], -P["sy"])] + [tuple(p) for p in side] + [(ww, -wy + P["bh"])])
    r.poly(bod, "$blouse")
    inner = [(x - 8 * min(1, i / 7), y) for i, (x, y) in enumerate(side)]
    r.poly([tuple(p) for p in side] + inner[::-1], "$blouse.shade", stroke="none")
    # bust darts and the button placket: creases
    for s in (1, -1):
        r.poly([(s * 17, -wy - 1), (s * 19.4, -wy - 1), (s * 21, -wy - 25)], "$blouse.shade", stroke="none")
    r.poly([(4.2, -H + P["nd"] + 5), (6, -H + P["nd"] + 5), (6, -wy), (4.2, -wy)], "$blouse.shade", stroke="none")
    for s in (1, -1):
        cuff = [(46, -84), (69, -92), (71.5, -85), (48.5, -77)]
        r.poly([(s * x, y) for x, y in fillet(cuff, 1.2, 3)], "$trim")
        puff = spline([(35, -127), (42, -131), (54, -127.5), (66, -116), (73, -101), (71, -91), (58, -85.5), (45, -82),
                       (38, -90), (36, -108)], 6)
        r.poly([(s * x, y) for x, y in puff], "$blouse")
        # gathers at the cuff and the armhole
        for (x0, y0), (x1, y1) in (((52, -85), (50, -100)), ((61, -88), (60, -104)), ((44, -128), (50, -115))):
            r.poly([(s * (x0 - 1.2), y0), (s * (x0 + 1.2), y0), (s * x1, y1)], "$blouse.shade", stroke="none")
    r.poly([(47, -83.5), (58, -86.8), (69.5, -91.5), (71, -100), (64, -95), (54, -91), (45, -90)], "$blouse.shade",
           stroke="none")
    r.poly(soft([(-64, -112), (-56, -120.5), (-53, -118.5), (-61, -109)], 1.5, count=16), "$blouse.light", smooth=True,
           stroke="none")
    r.poly(neck(P), "$blouse.shade", stroke="none")
    for s in (1, -1):
        col = [(0, -H + P["nd"]), (P["ni"] - 1, -H - 2), (P["ni"] + 6, shoulder_y(P, P["ni"] + 6) - 0.5),
               (P["ni"] + 9, -H + 28), (P["ni"] - 5, -H + 35)]
        r.poly(fillet([(s * x, y) for x, y in col], [0, 1, 1.5, 1.5, 1], 3), "$trim")
    for y in (-94, -80, -66):
        r.circle(0, y, 2.2, "$trim", stroke="none")
    r.rect(-ww - 1, -wy, 2 * ww + 2, P["bh"], "$trim", r=1)
    part(r, J, "prop")
    top, hw = -wy + 2, P["hw"]
    hem = []
    for j in range(41):
        u = 1 - 2 * j / 40
        hem.append((hw * u, -5 * u * u - 3.2 * (0.5 - 0.5 * math.cos(6 * math.pi * abs(u)))))
    r.poly([(-ww + 1, top), (ww - 1, top)] + hem, "$blouse")
    r.poly([(ww - 8, top + 4), (ww - 1.2, top + 2), (hw - 1.5, -7), (hw * 0.72, -6)], "$blouse.shade", stroke="none")
    for a, b in ((-0.62, -0.66), (-0.12, -0.3), (0.34, 0.33)):
        r.poly([(a * ww - 0.6, top + 7), (a * ww + 0.6, top + 7), (b * hw + 1.8, -5.5), (b * hw - 1.8, -5.5)],
               "$blouse.shade", stroke="none")
    part(r, J, "wear")


COLOURS = {
    "rounded": {"blouse": "#ff8fa3", "trim": "#fff3dc", "line": "#6b1f30"},
    "simple": {"blouse": "#ff8fa3", "trim": "#fff3dc", "line": "#a3405a"},
    "professional": {"blouse": "#d97a92", "trim": "#f8efdc", "line": "#5a2533"},
}
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#1f5299"),
             "professional": ("#3a7cc4", "#18324f")},
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f7a3a"),
              "professional": ("#4e9a58", "#1f3f24")},
    "purple": {"rounded": ("#9b6bff", "#372068"), "simple": ("#9b6bff", "#573a99"),
               "professional": ("#7b5ea8", "#322546")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
FIT = {"rounded": 1.6, "simple": 1.45, "professional": 1.3}
# share of the height from the hem up that lands on the wearer's collar line (rounded: lower, clear of the chin)
SPOT = {"rounded": 1.17, "simple": 0.99, "professional": 0.98}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Woman's clothes", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    r.view("front", {})
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0)), "d": 1}, **META)
    for name, by_style in VARIANTS.items():
        cloth, line = by_style[style]
        r.variant("colour", name, colours={"blouse": cloth, "line": line})
    r.wear("spine", "top", fit=FIT[style], spot=(0.0, -SPOT[style] * (y1 - y0)))
    r.data["description"] = (
        f"{style.capitalize()} blouse from the front: cream collar, buttons, cuffs and waist band, puffed short "
        "sleeves and a flared hem frill; pink, with blue, green and purple colour variants. Default motion sway: the "
        "frill (prop part, pivot at the waist) swishes. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I2",
                                                  "womans_clothes"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"womans_clothes-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
