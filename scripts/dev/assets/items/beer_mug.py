#!/usr/bin/env python3
""""beer mug" (a glass mug of beer with a foam head) in every style (rounded, simple, professional) from one
shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/beer_mug.py                       # every style: check sheets (no save)
    python scripts/dev/assets/items/beer_mug.py --style simple --save # check, and save when clear

Rig coords face right, y down, ground at y 0, x 0 under the mug centre. Side view only (object_rigid): a straight
glass mug, handle on the right, amber beer behind the glass, a white foam head heaped over the rim (own part: another
material sticking out of the silhouette), fizz bubbles rising in the beer (prop part, a rising emitter).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, even, fillet, soft, spline  # noqa: E402,F401

META = dict(id="beer_mug", name="beer mug", emoji="1F37A", group="food_drink", subgroup="drink",
            tags=["beer", "mug", "drink", "pint", "ale", "lager", "pub", "glass", "foam", "cheers"], kind="food",
            template="object_rigid", size_cm={"h": 14, "w": 13, "d": 9}, drawn="side", main="beer", tier=1,
            aliases=["beer", "pint", "lager", "ale", "stein"])

SKELETON = {"body": (None, 0), "prop": ("body", 1), "foam": ("body", 3)}

PROPS = {
    "rounded": {"h": 104, "half": 44, "wall": 7, "base": 13, "reach": 34, "grip": 13, "foam": 22, "over": 5},
    "simple": {"h": 110, "half": 42, "wall": 6, "base": 12, "reach": 30, "grip": 12, "foam": 19, "over": 4},
    "professional": {"h": 116, "half": 40, "wall": 5, "base": 14, "reach": 28, "grip": 10, "foam": 16, "over": 3},
}

FIZZ_EMIT = {"preset": "steam", "copies": 3, "period": 2.2, "distance": 4.0, "drift": 0.04, "grow": 0.15,
             "fade": 0.3}
FIZZ = ((-0.45, 7, 1.0), (0.05, 13, 0.85), (0.5, 4, 1.0))


def joints(P):
    return {"body": (0, -P["h"] * 0.5), "prop": (0, -P["base"] - 8), "foam": (0, -P["h"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=None if pid == "foam" else pid, z=z,
                  emit=FIZZ_EMIT if pid == "prop" else None)


def handle_pts(P, round_=True):
    """A closed C (outer arc then inner arc) whose ends tuck into the mug wall, so no closing edge shows."""
    h, reach, g, half = P["h"], P["reach"], P["grip"], P["half"]
    y_top, y_bot = -h * 0.84, -h * 0.24
    cy, ry = (y_top + y_bot) / 2, (y_bot - y_top) / 2
    x_in, cx = half - 9, half - 2
    out, inn = [], []
    if round_:
        for i in range(15):
            a = math.radians(-90 + 180 * i / 14)
            out.append([cx + (reach + 2) * math.cos(a), cy + ry * math.sin(a)])
            inn.append([cx + (reach + 2 - g) * math.cos(a), cy + (ry - g) * math.sin(a)])
    else:
        R, ch = cx + reach + 2, 8
        out = [[cx, y_top], [R - ch, y_top], [R, y_top + ch], [R, y_bot - ch], [R - ch, y_bot], [cx, y_bot]]
        Ri, c2 = R - g, 4
        inn = [[cx, y_top + g], [Ri - c2, y_top + g], [Ri, y_top + g + c2], [Ri, y_bot - g - c2],
               [Ri - c2, y_bot - g], [cx, y_bot - g]]
    return [[x_in, out[0][1]]] + out + [[x_in, out[-1][1]], [x_in, inn[-1][1]]] + inn[::-1] + [[x_in, inn[0][1]]]


def foam_outline(P, bumps, facet=False):
    """Foam head: a scalloped top over the rim, a straight-ish underside a little below the rim with one drip down
    the front (left of centre). Rounded / professional: arcs (smoothed after); simple: straight facets."""
    h, half, ov, fh = P["h"], P["half"], P["over"], P["foam"]
    x0, x1 = -half - ov, half + ov
    y_low = -h + fh * 0.45
    top = []
    w = (x1 - x0) / bumps
    for i in range(bumps):
        cx = x0 + w * (i + 0.5)
        lift = fh * (0.85 + 0.25 * math.sin(i * 1.7 + 0.6))
        if facet:
            top += [[cx - w * 0.5, -h - lift * 0.55], [cx - w * 0.3, -h - lift], [cx + w * 0.3, -h - lift],
                    [cx + w * 0.5, -h - lift * 0.55]]
        else:
            for k in range(7):
                a = math.pi + math.pi * k / 6
                top.append([cx + w * 0.55 * math.cos(a), -h - lift * 0.4 + lift * 0.6 * math.sin(a)])
    top.append([x1, -h - fh * 0.3])
    dx = -half * 0.38
    under = [[x1, y_low - 2], [dx + 7, y_low], [dx + 6, y_low + fh * 0.55], [dx, y_low + fh * 0.7],
             [dx - 6, y_low + fh * 0.55], [dx - 7, y_low], [x0, y_low - 2]]
    return [[x0, -h - fh * 0.3]] + top + under


def bubble(cx, cy, rad, n):
    return [[round(cx + rad * math.cos(math.tau * (i + 0.5) / n), 2),
             round(cy + rad * math.sin(math.tau * (i + 0.5) / n), 2)] for i in range(n)]


def fizz(r, J, P, size, n=0):
    """The emitter row: a few bubbles just over the glass floor (ellipses, or n-gons when n)."""
    part(r, J, "prop")
    inner = P["half"] - P["wall"]
    for xs, rise, k in FIZZ:
        x, y, rad = inner * xs, -P["base"] - 4 - rise, size * k
        if n:
            r.poly(bubble(x, y, rad, n), "$fizz", stroke="none")
        else:
            r.circle(x, y, rad, "$fizz", stroke="none")


def draw_rounded(r, J, P):
    h, half, wall, base = P["h"], P["half"], P["wall"], P["base"]
    part(r, J, "body").poly(even(handle_pts(P), 3), "$glass", smooth=True)
    hull = [[-half, -h], [half, -h], [half + 1.5, 0], [-half - 1.5, 0]]
    r.poly(even(fillet(hull, [10, 10, 18, 18], 6), 3), "$glass", smooth=True)
    iw, top, bot = half - wall, -h + 6, -base
    beer = [[-iw, top], [iw, top], [iw, bot], [-iw, bot]]
    r.poly(even(fillet(beer, [2, 2, 9, 9], 6), 3), "$beer", smooth=True, stroke="none")
    band = [[iw - 15, top], [iw, top], [iw, bot], [iw - 15, bot]]
    r.poly(even(fillet(band, [2, 2, 9, 6], 6), 3), "$beer.shade", smooth=True, stroke="none")
    fizz(r, J, P, 5.2)
    part(r, J, "foam").poly(even(soft(foam_outline(P, 4), 5, 40), 3), "$foam", smooth=True)


def draw_simple(r, J, P):
    h, half, wall, base = P["h"], P["half"], P["wall"], P["base"]
    part(r, J, "body").poly(handle_pts(P, round_=False), "$glass")
    r.poly(fillet([[-half, -h], [half, -h], [half, 0], [-half, 0]], [3, 3, 5, 5], 3), "$glass")
    iw, top, bot = half - wall, -h + 5, -base
    beer = [[-iw, top], [iw, top], [iw, bot], [-iw, bot]]
    lit, dark = chord_split(beer, (iw * 0.15, bot), (iw, -h * 0.5), least=5)
    r.poly(lit, "$beer", stroke="none")
    r.poly(dark, "$beer.shade", stroke="none")
    fizz(r, J, P, 5.0, n=6)
    part(r, J, "foam").poly(foam_outline(P, 4, facet=True), "$foam")


def draw_professional(r, J, P):
    h, half, wall, base = P["h"], P["half"], P["wall"], P["base"]
    part(r, J, "body").poly(even(handle_pts(P), 2.5), "$glass", smooth=True)
    r.poly(fillet([[-half, -h], [half, -h], [half, 0], [-half, 0]], [2, 2, 6, 6], 4), "$glass")
    iw, top, bot = half - wall, -h + 4, -base
    r.poly(fillet([[-iw, top], [iw, top], [iw, bot], [-iw, bot]], [1, 1, 4, 4], 3), "$beer", stroke="none")
    r.poly([[iw - 11, top], [iw, top], [iw, bot + 0.5], [iw - 11, bot + 0.5]], "$beer.shade", stroke="none")
    r.poly([[-half + 2, -base + 4], [half - 2, -base + 4], [half - 2, -3], [-half + 2, -3]], "$glass.shade",
           stroke="none")
    gx, gy = -iw + 6, -h + P["foam"] + 6
    r.poly(even(fillet([[gx, gy], [gx + 6, gy], [gx + 4.5, gy + h * 0.48], [gx + 1.5, gy + h * 0.48]], 2.5, 4),
                2), "#ffffff", smooth=True, stroke="none")
    fizz(r, J, P, 3.8)
    part(r, J, "foam").poly(even(soft(foam_outline(P, 5), 3, 56), 2.5), "$foam", smooth=True)
    r.poly([[-half - 1, -h + 2], [half + 1, -h + 2], [half - 6, -h + 5.5], [-half + 6, -h + 5.5]], "$foam.shade",
           stroke="none")


COLOURS = {
    "rounded": {"beer": "#ffb21f", "glass": "#fff1c4", "foam": "#fffdf6", "fizz": "#fffbe6", "line": "#5a3a10"},
    "simple": {"beer": "#ffb52e", "glass": "#fff3dc", "foam": "#ffffff", "fizz": "#fffdf0", "line": "#8a5a14"},
    "professional": {"beer": "#dc9a35", "glass": "#f3ead2", "foam": "#fbf8f1", "fizz": "#fdf1cf",
                     "line": "#5a3c12", "foam_shade": "#e9dfc6", "glass_shade": "#e6d4a4"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Beer mug", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.data["description"] = f"{style.capitalize()} glass mug of beer with a foam head, side view; bubbles rise."
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "beer_mug"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"beer_mug-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
