#!/usr/bin/env python3
"""Christmas tree in rounded / simple / professional from one shared structure (Manual/Agent/Guides/Making
assets prompt): SKELETON, PROPS per style, one shared tier + decoration layout (TIERS, DECOR),
draw_<style>(r, J, P), build(style).

- ``SKELETON``: body (root on y 0: red tub + trunk), tier_1 / tier_2 / tier_3 (stacked needle tiers, each its
  own part so the tiers read layered), star (on the tip), glow (state lit + rest: halo round the star; flicker
  wavers it); the same in every style;
- states lit (rest: fairy-light bulbs bright, star glows) / off (bulbs dull, no glow);
- ``draw_<style>``: that style's own tiers, tub, star, baubles and bulbs.

    python scripts/dev/assets/items/christmas_tree.py                        # every style: check sheets
    python scripts/dev/assets/items/christmas_tree.py --style simple --save  # check, save when all clear

Rig coords: y down, ground at y 0, x 0 under the trunk. Light from the top left: shade on the lower right.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, chord_split, crescent, even, fillet, shade_split  # noqa: E402

META = dict(id="christmas_tree", name="Christmas tree", emoji="1F384", tier=1, group="activities",
            subgroup="event", kind="prop", template="object_rigid", drawn="side", main="leaf",
            tags=["christmas", "tree", "xmas", "holiday", "festive", "decorations", "lights", "winter", "fir"],
            aliases=["xmas tree", "christmas tree", "decorated tree", "fir tree with lights"])
REAL_H_CM = 180

SKELETON = {
    "body": (None, 0), "tier_1": ("body", 1), "tier_2": ("body", 2), "tier_3": ("body", 3), "star": ("body", 5),
}
TIER_PARTS = ("tier_1", "tier_2", "tier_3")

PROPS = {
    "rounded": {"base": -35, "tip": -138, "W": 62, "pot_h": 26, "pot_t": 24, "pot_b": 18, "tw": 8,
                "star": (17, 9.0)},
    "simple": {"base": -32, "tip": -142, "W": 58, "pot_h": 24, "pot_t": 22, "pot_b": 17, "tw": 6,
               "star": (16, 7.5)},
    "professional": {"base": -26, "tip": -150, "W": 54, "pot_h": 22, "pot_t": 20, "pot_b": 15, "tw": 4.5,
                     "star": (14, 6.0)},
}

TIERS = {"tier_1": (0.0, 0.56, 1.0), "tier_2": (0.3, 0.8, 0.76), "tier_3": (0.56, 1.0, 0.52)}

DECOR = {
    "tier_1": [(-0.62, 0.62, "bauble_red"), (0.1, 0.72, "bauble_blue"), (0.7, 0.5, "bauble_red"),
               (-0.3, 0.3, "bulb"), (0.42, 0.24, "bulb"), (-0.86, 0.2, "bulb")],
    "tier_2": [(-0.5, 0.62, "bauble_blue"), (0.45, 0.66, "bauble_red"), (-0.02, 0.36, "bulb"),
               (0.78, 0.28, "bulb"), (-0.8, 0.22, "bulb")],
    "tier_3": [(0.4, 0.78, "bauble_red"), (-0.5, 0.7, "bulb"), (0.0, 0.18, "bulb")],
}
BAUBLE_R = {"rounded": 6.0, "simple": 6.0, "professional": 5.0}
BULB_R = {"rounded": 3.6, "simple": 3.6, "professional": 3.0}


def tiers(P):
    """Each tier as (half width, base y, top y) in rig px."""
    C = P["base"] - P["tip"]
    return {pid: (w * P["W"], P["base"] - b * C, P["base"] - t * C) for pid, (b, t, w) in TIERS.items()}


def joints(P):
    tt = tiers(P)
    J = {"body": (0, 0), "star": (0, P["tip"] + 6)}
    for pid, (w, base, top) in tt.items():
        J[pid] = (0, base - 2)
    return J


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, z=z)


def edge_x(w, base, top, y):
    return max(0.0, (y - top) / (base - top) * w)


def decor(P, pid, inset):
    """Decoration centres of one tier (x, y, kind), inside its visible band, ``inset`` from its sides."""
    tt = tiers(P)
    w, base, top = tt[pid]
    i = TIER_PARTS.index(pid)
    hi = tt[TIER_PARTS[i + 1]][1] + 4 if i < len(TIER_PARTS) - 1 else top + (base - top) * 0.36
    lo = base - 7
    out = []
    for u, v, kind in DECOR[pid]:
        y = hi + (lo - hi) * v
        out.append((u * max(0.0, edge_x(w, base, top, y) - inset), y, kind))
    return out


def star_pts(cx, cy, ro, ri, rot=-90.0):
    pts = []
    for k in range(10):
        a = math.radians(rot + k * 36)
        rr = ro if k % 2 == 0 else ri
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    return pts


def star_centre(P):
    return 0.0, P["tip"] - P["star"][0] * 0.55


def facet(cx, cy, rr, n=8, rot=22.5):
    return [(cx + rr * math.cos(math.radians(rot + 360 * k / n)), cy + rr * math.sin(math.radians(rot + 360 * k / n)))
            for k in range(n)]


def r_tier(w, base, top, bulge):
    return even(fillet([(-w, base), (0, top), (w, base), (0, base + bulge)], [9, 7, 9, 30]), 3)


def draw_rounded(r, J, P):
    tt = tiers(P)
    h, pt, pb, tw = P["pot_h"], P["pot_t"], P["pot_b"], P["tw"]
    part(r, J, "body").poly(even(fillet([(-tw - 1, -h + 4), (-tw, P["base"] - 14), (tw, P["base"] - 14),
                                         (tw + 1, -h + 4)], [3, 4, 4, 3]), 2.5), "$bark", smooth=True)
    r.poly(even(fillet([(-pb, 0), (-pt, -h), (pt, -h), (pb, 0)], [6, 7, 7, 6]), 3), "$pot", smooth=True)
    r.poly(even(fillet([(-pt + 3, -h + 8), (pt - 3, -h + 8), (pt - 3.4, -h + 12.5), (-pt + 3.4, -h + 12.5)],
                       [2, 2, 2, 2]), 2), "$pot.shade", stroke="none", smooth=True)
    r.poly(crescent(0, -h / 2 + 1, pb + 2, h / 2 - 3.5, -30, 70, 5), "$pot.shade", stroke="none")
    for pid in TIER_PARTS:
        w, base, tp = tt[pid]
        part(r, J, pid)
        for name in (None, "off"):
            r.draw(name)
            r.poly(r_tier(w, base, tp, 5), "$leaf", smooth=True)
            inner = r_tier(w - 6, base - 4, tp + 10, 3)
            _, dark = chord_split(inner, (-0.35 * w, base + 4), (w * 0.9, base - (base - tp) * 0.62), least=5)
            if dark:
                r.poly(dark, "$leaf.shade", stroke="none")
            for x, y, kind in decor(P, pid, 9):
                if kind == "bulb":
                    r.circle(x, y, BULB_R["rounded"], "$bulb_off" if name else "$bulb", stroke="none")
                else:
                    r.circle(x, y, BAUBLE_R["rounded"], "$" + kind.split("_")[1], stroke="none")
        r.draw()
    cx, cy = star_centre(P)
    ro, ri = P["star"]
    part(r, J, "star").poly(even(fillet(star_pts(cx, cy, ro, ri), [4.5, 2.5] * 5), 1.8), "$star", smooth=True)


def s_tier(w, base, top):
    return fillet([(-w, base), (0, top), (w, base)], [2.5, 1.5, 2.5], n=2)


def draw_simple(r, J, P):
    tt = tiers(P)
    h, pt, pb, tw = P["pot_h"], P["pot_t"], P["pot_b"], P["tw"]
    part(r, J, "body").poly([(-tw, -h + 3), (-tw, P["base"] - 12), (tw, P["base"] - 12), (tw, -h + 3)], "$bark")
    tub = fillet([(-pb, 0), (-pt + 1, -h + 7), (pt - 1, -h + 7), (pb, 0)], [1.5, 0.5, 0.5, 1.5], n=2)
    r.poly(tub, "$pot")
    rim = fillet([(-pt, -h + 7), (-pt, -h), (pt, -h), (pt, -h + 7)], [1, 1.5, 1.5, 1], n=2)
    r.poly(rim, "$pot")
    _, dark = shade_split(tub, (pb * 0.1, 0), (pt, -h + 9), least=4)
    if dark:
        r.poly(dark, "$pot.shade", stroke="none")
    r.poly([(-pt + 2, -h + 7), (pt - 2, -h + 7), (pt - 2.6, -h + 12), (-pt + 2.6, -h + 12)], "$pot.shade",
           stroke="none")
    for pid in TIER_PARTS:
        w, base, tp = tt[pid]
        part(r, J, pid)
        for name in (None, "off"):
            r.draw(name)
            pts = s_tier(w, base, tp)
            r.poly(pts, "$leaf")
            _, dark = shade_split(pts, (-0.25 * w, base + 2), (w * 0.75, base - (base - tp) * 0.78), least=6)
            if dark:
                r.poly(dark, "$leaf.shade", stroke="none")
            for x, y, kind in decor(P, pid, 9):
                if kind == "bulb":
                    br = BULB_R["simple"]
                    r.poly([(x, y - br * 1.25), (x + br, y), (x, y + br * 1.25), (x - br, y)],
                           "$bulb_off" if name else "$bulb", stroke="none")
                else:
                    r.poly(facet(x, y, BAUBLE_R["simple"]), "$" + kind.split("_")[1], stroke="none")
        r.draw()
    cx, cy = star_centre(P)
    ro, ri = P["star"]
    pts = fillet(star_pts(cx, cy, ro, ri), [1.2, 0.6] * 5, n=2)
    part(r, J, "star").poly(pts, "$star")
    _, dark = shade_split(pts, (cx - ro, cy + ro * 0.6), (cx + ro, cy - ro * 0.3), least=4)
    if dark:
        r.poly(dark, "$star.shade", stroke="none")


def p_tier(w, base, top, tips=5, notch=6.0):
    pts = [(0.0, top), (w, base + 2)]
    for k in range(1, tips * 2):
        x = w - 2 * w * k / (tips * 2)
        pts.append((x, base - notch if k % 2 else base + 1))
    pts.append((-w, base + 2))
    return pts


def draw_professional(r, J, P):
    tt = tiers(P)
    h, pt, pb, tw = P["pot_h"], P["pot_t"], P["pot_b"], P["tw"]
    part(r, J, "body").poly([(-tw, -h + 3), (-tw + 0.5, P["base"] - 12), (tw - 0.5, P["base"] - 12), (tw, -h + 3)],
                            "$bark")
    r.poly([(tw - 2.6, -h + 3), (tw - 2.4, P["base"] - 12), (tw - 0.5, P["base"] - 12), (tw, -h + 3)], "$bark.shade",
           stroke="none")
    tub = fillet([(-pb, 0), (-pt + 1.5, -h + 6), (pt - 1.5, -h + 6), (pb, 0)], [1.5, 0, 0, 1.5], n=2)
    r.poly(tub, "$pot")
    r.poly([(pt * 0.45, -h + 6), (pt - 1.5, -h + 6), (pb, 0), (pb * 0.5, 0)], "$pot.shade", stroke="none")
    r.poly(fillet([(-pt, -h + 6), (-pt, -h), (pt, -h), (pt, -h + 6)], [1, 1.5, 1.5, 1], n=2), "$pot")
    r.poly([(-pt + 3, -h + 1.8), (-pt * 0.2, -h + 1.8), (-pt * 0.22, -h + 4.3), (-pt + 3, -h + 4.3)], "$pot.light",
           stroke="none")
    for pid in TIER_PARTS:
        w, base, tp = tt[pid]
        part(r, J, pid)
        for name in (None, "off"):
            r.draw(name)
            r.poly(p_tier(w, base, tp), "$leaf.shade")
            r.poly([(x - 2.2, y) for x, y in p_tier(w * 0.8, base - 6, tp + 8, notch=5)], "$leaf", stroke="none")
            if pid == "tier_3":
                hh = base - tp
                r.poly([(-w * 0.08, tp + hh * 0.24), (-w * 0.04, tp + hh * 0.28), (-w * 0.4, tp + hh * 0.78),
                        (-w * 0.48, tp + hh * 0.76)], "$leaf.light", stroke="none")
            for x, y, kind in decor(P, pid, 8):
                if kind == "bulb":
                    br = BULB_R["professional"]
                    r.ellipse(x, y, br, br * 1.3, "$bulb_off" if name else "$bulb")
                else:
                    br = BAUBLE_R["professional"]
                    r.rect(x - 1.6, y - br - 2.2, 3.2, 2.6, "$star")
                    r.circle(x, y, br, "$" + kind.split("_")[1])
                    r.poly([(x - br * 0.62, y - br * 0.05), (x - br * 0.5, y - br * 0.5), (x - br * 0.05, y - br * 0.68),
                            (x - br * 0.35, y - br * 0.35)], "#ffffff", stroke="none")
        r.draw()
    cx, cy = star_centre(P)
    ro, ri = P["star"]
    pts = star_pts(cx, cy, ro, ri)
    part(r, J, "star").poly(pts, "$star")
    for k in range(5):
        if k in (1, 2, 3):
            tipp, a, b = pts[2 * k], pts[2 * k - 1], pts[2 * k + 1]
            r.poly([(cx, cy), tipp, b if k < 3 else a], "$star.shade", stroke="none")
    r.poly([(cx - ro * 0.18, cy - ro * 0.62), (cx - ro * 0.08, cy - ro * 0.55), (cx - ro * 0.22, cy - ro * 0.12),
            (cx - ro * 0.32, cy - ro * 0.16)], "$star.light", stroke="none")


COLOURS = {
    "rounded": {"leaf": "#38b45c", "bark": "#a0623a", "pot": "#e8443a", "star": "#ffd23f", "red": "#ff5a4a",
                "blue": "#3d8bff", "bulb": "#fff27a", "bulb_off": "#a7b49a", "line": "#1f4a24"},
    "simple": {"leaf": "#35a862", "bark": "#c98a4b", "pot": "#e8443a", "star": "#ffd23f", "red": "#ff5a4a",
               "blue": "#3d8bff", "bulb": "#fff07a", "bulb_off": "#9fb29c", "line": "#1f6239"},
    "professional": {"leaf": "#3a8250", "bark": "#975f3c", "pot": "#c94a3f", "star": "#e2b843", "red": "#d4483c",
                     "blue": "#3a7cc4", "bulb": "#f7e27a", "bulb_off": "#9aa58f", "line": "#173420"},
}
GLOW = {"rounded": "#ffe45a", "simple": "#ffdf4a", "professional": "#f2cf5c"}
GLOW_RAYS = {"rounded": 0, "simple": 0, "professional": 0}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "three soft bulging tiers, a chunky round red tub, a puffy star, round baubles and bulbs",
        "simple": "three cut-card triangle tiers with chord shades, a straight-sided tub, a crisp star, faceted "
                  "baubles and diamond bulbs",
        "professional": "a slim fir of three tiers with drooping bough tips, shaded undersides and a gloss, a tub "
                        "with a rim band, a bevelled star, capped glossy baubles"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Christmas tree", "object", line={"colour": "$line", "width": LINE_W[style]},
            colours=dict(COLOURS[style]))
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    dx, dy = r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    ppc = (y1 - y0) / REAL_H_CM
    r.asset(size_cm={"h": REAL_H_CM, "w": round((x1 - x0) / ppc)})
    r.view("side", {})
    r.state("lit", {pid: {"swap": "plain"} for pid in TIER_PARTS})
    r.state("off", {pid: {"swap": "off"} for pid in TIER_PARTS})
    cx, cy = star_centre(P)
    r.glow((round(cx + dx, 2), round(cy + dy, 2)), P["star"][0] * 0.8, GLOW[style], states=("lit",),
           rays=GLOW_RAYS[style], parent="body", z=4, rest=True)
    r.data["description"] = (
        f"{style.capitalize()} decorated Christmas tree, side view: {LOOK[style]}; body = tub + trunk (root on "
        "the ground), tier_1 / tier_2 / tier_3 = the needle tiers (baubles and fairy-light bulbs drawn on them), "
        "star on the tip; states lit (rest: bulbs bright, the star glows; flicker wavers the glow) / off (bulbs "
        "dull, no glow).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "christmas_tree"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"christmas_tree-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
