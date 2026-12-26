#!/usr/bin/env python3
"""Crown in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, the whole crown seen from the front: a band with five points, the band's bottom
  edge on y 0), the same in every style; one rigid piece (no state, no default motion: clothing);
- ``PROPS``: proportions per style (band width / height, point heights, ball size, flare);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the silver colour variant.

    python scripts/dev/assets/items/crown.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/crown.py --style simple --save

Shared layout: a band flaring a little upward, five points (the middle one tallest) each topped by a ball, a red gem
in the middle of the band and a blue gem either side. Styles differ by shape language: rounded = one soft hull with
fat soft points and big gold balls, flat with one soft lower-right shade, round gems, no gloss; simple = a
straight-sided cut-card hull with sharp points, octagon balls, diamond / square gems, one straight-chord shade;
professional = slim real-ratio points with pearl tips, a band with darker rims, faceted oval gems, hard shade on the
right faces + a white gloss streak.

Wearable: the anchor is the middle of the band's bottom edge (x 0, y 0), so the crown sits on a head when attached
{"attach": {"to": <person id>, "part": "head", "point": "top", "at": [0, <a few px down>],
"follow": "position_rotation"}}: it turns with the head; scale it to the head width in the scene (real width 18 cm
against a head about 16 cm wide). It also stands on its own (a cushion, a table).

Rig coords: y down, the band's bottom edge on y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, shade_split  # noqa: E402

META = dict(id="crown", name="crown", emoji="1F451", group="objects", subgroup="clothing",
            tags=["crown", "king", "queen", "royal", "gold", "jewel", "headwear", "wearable", "hat"], kind="object",
            template="object_rigid", drawn="side", main="gold", tier=1, aliases=["royal crown", "king's crown"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"bw": 58, "flare": 8, "bh": 38, "tips": [(1.0, 88), (0.5, 98), (0.0, 110)], "notch": 64,
                "ball": 10, "gem": 9, "size": {"h": 14, "w": 18}},
    "simple": {"bw": 60, "flare": 8, "bh": 36, "tips": [(1.0, 90), (0.5, 100), (0.0, 112)], "notch": 56,
               "ball": 7, "gem": 9, "size": {"h": 14, "w": 18}},
    "professional": {"bw": 60, "flare": 7, "bh": 32, "tips": [(1.0, 90), (0.5, 98), (0.0, 110)], "notch": 52,
                     "ball": 5.5, "gem": 7, "size": {"h": 14, "w": 18}},
}


def joints(P):
    return {"body": (0, -P["bh"] / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def layout(P):
    """Shared geometry: band corners, the five tips (left -> right) and the four notch bottoms."""
    bw, fl, bh = P["bw"], P["flare"], P["bh"]
    top = bw + fl
    tips = []
    for share, h in P["tips"][:-1]:
        tips.append((-top * share, -h))
    tips.append((0.0, -P["tips"][-1][1]))
    for share, h in reversed(P["tips"][:-1]):
        tips.append((top * share, -h))
    notches = [((a[0] + b[0]) / 2, -P["notch"]) for a, b in zip(tips, tips[1:])]
    band = [(-bw, 0.0), (bw, 0.0), (top, -bh), (-top, -bh)]
    return band, tips, notches


def outline(P, tip_w=0.0):
    """The crown hull, clockwise from the bottom left: band bottom, right side up to the outer tip, the points
    and notches across, left side down. ``tip_w`` = half width of a flat tip (simple / professional pearls)."""
    band, tips, notches = layout(P)
    pts = [band[0], band[1], band[2]]
    seq = []
    for i, t in enumerate(reversed(tips)):
        seq += [(t[0] + tip_w, t[1]), (t[0] - tip_w, t[1])] if tip_w else [t]
        if i < len(notches):
            seq.append(list(reversed(notches))[i])
    return pts + seq + [band[3]]


def draw_rounded(r, J, P):
    band, tips, notches = layout(P)
    part(r, J, "body")
    hull = outline(P)
    rad = [6, 6, 5] + [8 if i % 2 == 0 else 9 for i in range(len(hull) - 4)] + [4]
    r.poly(even(fillet(hull, rad), 3), "$gold", smooth=True)
    for x, y in tips:
        r.ellipse(x, y - P["ball"] * 0.55, P["ball"], P["ball"], "$gold")
    bw, bh = P["bw"], P["bh"]
    top = bw + P["flare"]
    k = 9
    r.poly(even(fillet([(-6, -1.5), (bw - 1.5, -1.5), (top - 1.5, -bh - 8), (top - 1.5 - k, -bh - 8),
                        (bw - 1.5 - k * 0.9, -1.5 - k), (-2, -1.5 - k)], [3, 4, 3, 3, 4, 3]), 2), "$gold.shade",
           smooth=True, stroke="none")
    gy = -bh * 0.55
    g = P["gem"]
    r.ellipse(0, gy, g * 1.15, g * 1.15, "$ruby", stroke="none")
    for sx in (-1, 1):
        r.ellipse(sx * bw * 0.6, gy, g * 0.85, g * 0.85, "$sapphire", stroke="none")


def ngon(cx, cy, rad, n, rot=0.0):
    return [(cx + rad * math.cos(math.radians(rot + 360.0 * i / n)), cy + rad * math.sin(math.radians(rot + 360.0 * i / n)))
            for i in range(n)]


def draw_simple(r, J, P):
    band, tips, notches = layout(P)
    part(r, J, "body")
    hull = outline(P)
    rad = [3, 3, 2] + [0 if i % 2 == 0 else 2 for i in range(len(hull) - 4)] + [2]
    r.poly(fillet(hull, rad), "$gold")
    for x, y in tips:
        r.poly(ngon(x, y - P["ball"] * 0.5, P["ball"], 8, 22.5), "$gold")
    bw, bh, top = P["bw"], P["bh"], P["bw"] + P["flare"]
    a, b = (-10, 4), (top + 30, -P["notch"] - 40)
    lit, dark = shade_split(fillet(hull, rad), a, b, least=6)
    if dark:
        r.poly(dark, "$gold.shade", stroke="none")
    r.poly([(-top + 3, -bh - 1), (top - 3, -bh - 1), (top - 3.6, -bh + 4), (-top + 3.6, -bh + 4)], "$gold.shade",
           stroke="none")
    gy = -bh * 0.5
    g = P["gem"]
    r.poly([(0, gy - g * 1.25), (g * 1.0, gy), (0, gy + g * 1.25), (-g * 1.0, gy)], "$ruby", stroke="none")
    for sx in (-1, 1):
        cx = sx * bw * 0.6
        r.poly(ngon(cx, gy, g * 0.85, 6, 0), "$sapphire", stroke="none")


def draw_professional(r, J, P):
    band, tips, notches = layout(P)
    bw, bh, top = P["bw"], P["bh"], P["bw"] + P["flare"]
    part(r, J, "body")
    hull = outline(P)
    rad = [2, 2, 1.5] + [1 if i % 2 == 0 else 2 for i in range(len(hull) - 4)] + [1.5]
    r.poly(fillet(hull, rad), "$gold")
    full = [band[3]] + [tips[0]] + [p for pair in zip(notches, tips[1:]) for p in pair] + [band[2]]
    for i in range(1, len(full) - 2, 2):
        t, nr = full[i], full[i + 1]
        r.poly([(t[0] + 0.6, t[1] + 4), (nr[0] - 0.5, nr[1] - 0.5), (t[0] + (nr[0] - t[0]) * 0.25, nr[1] - 0.5)],
               "$gold.shade", stroke="none")
    r.poly([(-top, -bh), (top, -bh), (top - 0.9, -bh + 6), (-top + 0.9, -bh + 6)], "$rim")
    r.poly([(-bw - 0.1, 0), (bw + 0.1, 0), (bw + 1.0, -6), (-bw - 1.0, -6)], "$rim")
    r.poly([(bw * 0.55, -6.5), (bw + 1.0, -6.5), (top - 1.0, -bh + 6.5), (bw * 0.62, -bh + 6.5)], "$gold.shade",
           stroke="none")
    r.poly([(-top + 8, -bh + 8.5), (-top + 25, -bh + 8.2), (-top + 24, -bh + 11.2), (-top + 9, -bh + 11.8)],
           "#ffffff", stroke="none")
    for x, y in tips:
        r.ellipse(x, y - P["ball"] * 0.6, P["ball"], P["ball"], "$pearl")
    gy = -bh / 2 - 0.5
    g = P["gem"]
    r.ellipse(0, gy, g * 0.95, g * 1.25, "$ruby")
    r.poly([(0.5, gy - g * 0.9), (g * 0.85, gy), (0.5, gy + g * 1.15)], "$ruby.shade", stroke="none")
    r.ellipse(-g * 0.35, gy - g * 0.45, 1.9, 3.4, "#ffffff", rotate=30, stroke="none")
    for sx in (-1, 1):
        cx = sx * bw * 0.6
        r.ellipse(cx, gy, g * 0.8, g * 0.8, "$sapphire")
        r.poly([(cx + 0.5, gy - g * 0.6), (cx + g * 0.7, gy), (cx + 0.5, gy + g * 0.7)], "$sapphire.shade",
               stroke="none")


COLOURS = {
    "rounded": {"gold": "#f0b040", "ruby": "#e8443a", "sapphire": "#3d8bff", "line": "#5a3a10"},
    "simple": {"gold": "#ffd23f", "ruby": "#e8443a", "sapphire": "#3d8bff", "line": "#8c6512"},
    "professional": {"gold": "#e2b843", "rim": "#c99a2e", "pearl": "#f8efdc", "ruby": "#c94a3f",
                     "sapphire": "#3a7cc4", "line": "#5a4518"},
}
SILVER = {
    "rounded": {"gold": "#b8c4d2", "line": "#3a4350"},
    "simple": {"gold": "#b8c4d2", "line": "#5c6672"},
    "professional": {"gold": "#c4cad1", "rim": "#a4abb4", "line": "#474d55"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft chunky crown with fat points, big gold balls and round gems",
        "simple": "a cut-card crown with sharp points, octagon balls, a diamond ruby and hexagon sapphires",
        "professional": "a gold crown with slim points, pearl tips, darker band rims and faceted gems"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Crown", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.variant("colour", "silver", colours=SILVER[style])
    _b = __import__("outis_anim").bounds(r.shapes())
    r.wear("head", "top", fit=0.75, spot=(0.0, -0.21 * (_b[3] - _b[1])))
    r.data["description"] = (
        f"{style.capitalize()} crown seen from the front: {LOOK[style]}; colour variant silver. One rigid piece "
        "(no state, no default motion). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "crown"),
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
        sheet.save(os.path.join(a.out, f"crown-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
