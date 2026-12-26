#!/usr/bin/env python3
"""Top hat in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: crown, band and curled brim in one piece, the brim's lowest point on y 0) + wear (a
  drawing-less pivot at the middle of the brim's underside, where the hat sits on a head), the same in every style;
- ``PROPS``: proportions per style (brim half-width, tip rise, thickness; crown base / top half-width, height;
  band depth);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata.

    python scripts/dev/assets/items/top_hat.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/top_hat.py --style simple --save

Drawn side (a little from above: the top's ellipse shows): a tall crown flaring a little to its top, a ribbon band
round its base, a brim curling up at both ends. Wearable: ``r.wear`` sets asset.wear (head top, 1.15 x the head
width; the ``wear`` pivot inside the crown lands on the head top), so attach {"to": "<person>"} puts it on. Styles differ by shape language: rounded = one soft chunky hull, a thick pill brim
with round upturned tips, a shade band down the right of the crown; simple = straight card sides with small
corners, a faceted top, the brim cut in flat facets, one straight chord shading the lower right; professional = real
ratios (a slight waist in the crown, a thin brim), a silk gloss streak on the left, a shade strip on the right, a
small flat bow on the band.
Rig coords: y down, ground at y 0, x 0 under the crown; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, clip, ellipse_points, fillet, shade_split, soft, spline  # noqa: E402

META = dict(id="top_hat", name="top hat", emoji="1F3A9", group="objects", subgroup="clothing",
            tags=["top hat", "hat", "tophat", "magician", "gentleman", "formal", "clothing", "headwear", "wearable"],
            kind="object", template="object_rigid", drawn="side", main="felt", tier=1,
            aliases=["silk hat", "stovepipe hat", "magician's hat"])
REAL_H = 19

SKELETON = {"body": (None, 0), "wear": ("body", 1)}

PROPS = {
    "rounded": {"B": 82, "rise": 18, "t": 17, "tt": 13, "cb": 46, "ct": 52, "H": 124, "ry": 8, "bh": 22},
    "simple": {"B": 86, "rise": 16, "t": 13, "tt": 9, "cb": 44, "ct": 50, "H": 130, "ry": 7, "bh": 20},
    "professional": {"B": 90, "rise": 14, "t": 9, "tt": 6, "cb": 42, "ct": 47, "H": 136, "ry": 6, "bh": 16},
}


def joints(P):
    return {"body": (0.0, 0.0), "wear": (0.0, 0.0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = pid if pid == "body" else None
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def brim_y(P, x):
    """(top edge y, bottom edge y) of the brim at x: the centre line rises as (x / B)^3, thinning to the tips."""
    k = min(1.0, abs(x) / P["B"])
    th = P["t"] - (P["t"] - P["tt"]) * k * k
    yc = -P["t"] / 2 - P["rise"] * k ** 3
    return yc - th / 2, yc + th / 2


def crown_base_y(P):
    return brim_y(P, P["cb"])[0] + 2


def draw_rounded(r, J, P):
    B, cb, ct, H, ry = P["B"], P["cb"], P["ct"], P["H"], P["ry"]
    yb = crown_base_y(P)
    part(r, J, "body")
    xs = [-B, -B * 0.8, -B * 0.62]
    left_top = [(x, brim_y(P, x)[0]) for x in xs]
    right_top = [(-x, brim_y(P, -x)[0]) for x in reversed(xs)]
    bottom = [(x, brim_y(P, x)[1]) for x in (B * 0.8, B * 0.45, 0, -B * 0.45, -B * 0.8)]
    tip_r = (B + 5, brim_y(P, B)[0] + P["tt"] * 0.35)
    tip_l = (-B - 5, brim_y(P, B)[0] + P["tt"] * 0.35)
    hull = ([tip_l] + left_top + [(-cb, yb), (-ct, -H), (ct, -H), (cb, yb)] + right_top + [tip_r] + bottom)
    rads = [7, 6, 8, 8, 5, 16, 16, 5, 8, 8, 6, 7, 10, 14, 14, 14, 10]
    shell = soft(hull, rads, count=56)
    r.poly(shell, "$felt", smooth=True)
    win = ellipse_points(ct * 1.55, (yb - H) / 2 - 4, ct * 1.05, H * 0.62, n=40)
    sh = clip(clip(shell, win), [(0, -H - 10), (ct + 20, -H - 10), (cb + 20, yb - 3), (0, yb - 3)])
    if sh:
        r.poly(soft(sh, 3, count=40), "$felt.shade", smooth=True, stroke="none")
    band = clip(shell, [(-cb - 1, yb - P["bh"] - 3), (cb + 1, yb - P["bh"] - 3), (cb, yb - 3), (-cb, yb - 3)])
    r.poly(band, "$band", stroke="none")
    bsh = clip(band, win)
    if bsh:
        r.poly(bsh, "$band.shade", stroke="none")
    r.ellipse(0, -H + ry - 1, ct - 9, ry - 2, "$top", stroke="none")
    part(r, J, "wear")


def draw_simple(r, J, P):
    B, cb, ct, H, ry = P["B"], P["cb"], P["ct"], P["H"], P["ry"]
    yb = crown_base_y(P)
    part(r, J, "body")
    xs = [-B, -B * 0.72]
    left_top = [(x, brim_y(P, x)[0]) for x in xs]
    right_top = [(-x, brim_y(P, -x)[0]) for x in reversed(xs)]
    bottom = [(x, brim_y(P, x)[1]) for x in (B * 0.72, B * 0.3, -B * 0.3, -B * 0.72)]
    tip_r = (B + 3, brim_y(P, B)[0] + P["tt"] * 0.5)
    tip_l = (-B - 3, brim_y(P, B)[0] + P["tt"] * 0.5)
    hull = [tip_l] + left_top + [(-cb, yb), (-ct, -H), (ct, -H), (cb, yb)] + right_top + [tip_r] + bottom
    shell = fillet(hull, [3, 2, 2, 0, 3, 3, 0, 2, 2, 3, 2, 2, 2, 2], 3)
    r.poly(shell, "$felt")
    a, b = (-cb * 0.1, 2), (ct + 6, -H * 0.62)
    lit, dark = shade_split(shell, a, b, least=6)
    if dark:
        r.poly(dark, "$felt.shade", stroke="none")
    band = clip(shell, [(-cb - 8, yb - P["bh"]), (cb + 8, yb - P["bh"]), (cb + 8, yb - 1), (-cb - 8, yb - 1)])
    band = clip(band, [(-cb - 2, yb - P["bh"]), (cb + 2, yb - P["bh"]), (cb + 2, yb), (-cb - 2, yb)])
    blit, bdark = shade_split(band, a, b, least=4)
    if blit:
        r.poly(blit, "$band", stroke="none")
    if bdark:
        r.poly(bdark, "$band.shade", stroke="none")
    top = [((ct - 7) * math.cos(math.pi * 2 * i / 8), -H + ry - 1 + (ry - 2.5) * math.sin(math.pi * 2 * i / 8))
           for i in range(8)]
    r.poly(top, "$top", stroke="none")
    part(r, J, "wear")


def draw_professional(r, J, P):
    B, cb, ct, H, ry = P["B"], P["cb"], P["ct"], P["H"], P["ry"]
    yb = crown_base_y(P)
    part(r, J, "body")
    n = 10
    left_top = [(-B + (B - cb) * i / n, brim_y(P, -B + (B - cb) * i / n)[0]) for i in range(n)]
    right_top = [(-x, y) for x, y in reversed(left_top)]
    bottom = [(B - 2 * B * i / 16, brim_y(P, B - 2 * B * i / 16)[1]) for i in range(1, 16)]
    def side(sgn):
        out = []
        for i in range(9):
            t = i / 8
            w = cb + (ct - cb) * t ** 1.6 - 2.5 * math.sin(math.pi * t)
            out.append((sgn * w, yb + (-H - yb) * t))
        return out
    lside, rside = side(-1), list(reversed(side(1)))
    tip_r = (B + 2.5, brim_y(P, B)[0] + P["tt"] * 0.5)
    tip_l = (-B - 2.5, brim_y(P, B)[0] + P["tt"] * 0.5)
    hull = [tip_l] + left_top + lside + rside + right_top + [tip_r] + bottom
    shell = fillet(hull, 2.5, 3)
    r.poly(shell, "$felt")
    crown = lside + rside
    win = [(ct * 0.5, -H - 10), (ct + 20, -H - 10), (cb + 20, yb), (cb * 0.6, yb)]
    sh = clip(shell, win)
    if sh:
        r.poly(sh, "$felt.shade", stroke="none")
    under = [(x, y) for x, y in bottom if x > -B * 0.3]
    x_lo, x_hi = under[-1][0], under[0][0]
    usub = [(x, y - 1.2 - 3.2 * math.sin(math.pi * (x - x_lo) / (x_hi - x_lo))) for x, y in reversed(under)]
    r.poly(under + usub, "$felt.shade", stroke="none")
    gx = -cb * 0.62
    r.poly(spline([(gx - 2.5, yb - P["bh"] - 6), (gx - 4.5, -H * 0.62), (gx - 3, -H + ry * 2 + 6),
                   (gx + 1, -H + ry * 2 + 8), (gx + 0.5, -H * 0.62), (gx + 2.5, yb - P["bh"] - 6)], per=4),
           "$felt.light", stroke="none")
    band = clip(crown, [(-ct - 9, yb - P["bh"]), (ct + 9, yb - P["bh"]), (ct + 9, yb), (-ct - 9, yb)])
    r.poly(band, "$band")
    bsh = clip(band, win)
    if bsh:
        r.poly(bsh, "$band.shade", stroke="none")
    bx, by = -cb * 0.45, yb - P["bh"] / 2
    bow = [(bx - 12, by - 6), (bx - 2, by - 1.5), (bx + 2, by - 1.5), (bx + 11, by - 5.5), (bx + 11, by + 5.5),
           (bx + 2, by + 1.5), (bx - 2, by + 1.5), (bx - 12, by + 6)]
    r.poly(fillet(bow, 1.5, 3), "$band.shade", stroke="none")
    r.rect(bx - 3, by - 4, 6, 8, "$band.light", r=1.2, stroke="none")
    r.ellipse(0, -H + ry - 0.5, ct - 4, ry - 1.5, "$top")
    part(r, J, "wear")


COLOURS = {
    "rounded": {"felt": "#50555f", "felt_shade": "#3e424b", "top": "#666c78", "band": "#e8443a",
                "band_shade": "#c2352d", "line": "#1d2027"},
    "simple": {"felt": "#4d525b", "felt_shade": "#3b3f47", "top": "#626873", "band": "#e8443a",
               "band_shade": "#bd352c", "line": "#30343c"},
    "professional": {"felt": "#33363d", "felt_shade": "#25272d", "felt_light": "#6a707b", "top": "#565b65",
                     "band": "#c94a3f", "band_shade": "#9e372f", "band_light": "#d96b60", "line": "#15171b"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft chunky hull, a thick brim with round upturned tips and a shade band down the right of "
                   "the crown",
        "simple": "straight card sides with small corners, a faceted top, a brim cut in flat facets and one "
                  "straight chord shading the lower right",
        "professional": "a crown with a slight waist at real ratios, a thin curled brim, a silk gloss streak on the "
                        "left, a shade strip on the right and a small flat bow on the band"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Top hat", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_H / (y1 - y0)
    r.asset(style=style, size_cm={"h": REAL_H, "w": round((x1 - x0) * k)}, **META)
    r.view("side", {})
    _b = __import__("outis_anim").bounds(r.shapes())
    r.wear("head", "top", fit=1.15, spot=(0.0, -0.30 * (_b[3] - _b[1])))
    r.data["description"] = (
        f"{style.capitalize()} black top hat with a red band: {LOOK[style]}. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "top_hat"),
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
        sheet.save(os.path.join(a.out, f"top_hat-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
