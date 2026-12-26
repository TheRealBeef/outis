#!/usr/bin/env python3
"""A desert island in rounded / simple / professional from one shared structure (Manual/ Agent/Guides/Making
assets prompt): SKELETON, PROPS per style, draw_<style>(r, J, P), build(style). A sand mound (body) in a sea
band (water, in front of its foot), one curved palm (prop: the trunk, rising from behind the sand top) with
its crown (near fronds + coconuts in front, a far pair in the shade tone behind). Large scenery: also a
backdrop / far-plane piece (no ground shadow: it sits in the sea). No default motion; states rest / windy
(the palm blown over to the right); the prop part takes the sway clip.

    python scripts/dev/assets/items/desert_island.py                        # every style: check sheets
    python scripts/dev/assets/items/desert_island.py --style simple --save  # check, save when all clear

Rig coords: y down, sea surface foot at y 0, x 0 under the mound centre. Light from the top left: shade lower right.
The frond / facet geometry comes from the palm tree builder (same crown layout, so the two read as one palm).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, chord_split, crescent, even, fillet, shade_split  # noqa: E402
from palm_tree import FRONDS, NUTS, _r, facets, frond  # noqa: E402

META = dict(id="desert_island", name="desert island", emoji="1F3DD FE0F", group="travel_places",
            subgroup="place-geographic", tier=1, kind="place", template="object_rigid", drawn="side", main="sand",
            tags=["island", "desert island", "beach", "palm", "tropical", "sea", "holiday", "scenery", "backdrop"],
            aliases=["island", "tropical island", "deserted island"])

SKELETON = {
    "body": (None, 0, "body", None), "crown_far": ("prop", -2, None, 0.3), "prop": ("body", -1, "prop", None),
    "nuts": ("prop", 2, None, 0.22), "crown": ("prop", 3, None, 0.26), "water": ("body", 5, None, None),
}

PROPS = {
    "rounded": {"mw": 88, "mh": 44, "sw": 110, "sh": 18, "bx": -20, "by": -34, "Hc": 104, "cx": 18, "bow": -14,
                "wb": 9.5, "wt": 7, "L": 56, "W": 0.32, "seg": 5, "nut": 7.5},
    "simple": {"mw": 90, "mh": 42, "sw": 110, "sh": 18, "bx": -20, "by": -32, "Hc": 108, "cx": 18, "bow": -13,
               "wb": 10, "wt": 7.5, "L": 56, "W": 0.33, "seg": 5, "nut": 6.8},
    "professional": {"mw": 92, "mh": 38, "sw": 112, "sh": 15, "bx": -22, "by": -28, "Hc": 118, "cx": 20,
                     "bow": -13, "wb": 6.5, "wt": 4.6, "L": 56, "W": 0.25, "seg": 8, "nut": 5.4},
}


def bez(P, t):
    """The trunk's centre line from its base (behind the sand top) up to the crown root, bowing left."""
    x0, y0 = P["bx"], P["by"]
    x1, y1 = x0 + P["bow"], y0 - P["Hc"] * 0.55
    x2, y2 = x0 + P["cx"], y0 - P["Hc"]
    u = 1 - t
    return (u * u * x0 + 2 * u * t * x1 + t * t * x2, u * u * y0 + 2 * u * t * y1 + t * t * y2)


def tangent(P, t):
    a, b = bez(P, max(0.0, t - 0.01)), bez(P, min(1.0, t + 0.01))
    d = math.dist(a, b) or 1.0
    return (b[0] - a[0]) / d, (b[1] - a[1]) / d


def half(P, t):
    return P["wb"] + (P["wt"] - P["wb"]) * t


def joints(P):
    c = bez(P, 1.0)
    J = {"body": (0, -P["mh"] * 0.45), "prop": (P["bx"], P["by"]), "crown": c, "crown_far": c,
         "nuts": (c[0], c[1] + 3), "water": (0, -P["sh"] * 0.5), "_c": c}
    return {k: _r(v) for k, v in J.items()}


def part(r, J, pid):
    parent, z, std, lag = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, lag=lag)


def dome(P, n=24, foot=-3.0):
    """The mound's upper outline, left foot to right foot (a squashed half ellipse, a little fuller on the left)."""
    pts = []
    for i in range(n + 1):
        a = math.pi * (1 - i / n)
        x = P["mw"] * math.cos(a)
        pts.append(_r((x, foot - P["mh"] * math.sin(a) ** 0.85)))
    return pts


def sea_top(P, waves, amp, x0=None, x1=None, n=8):
    """The sea band's crest line, left to right: waves humps of amp px."""
    x0 = -P["sw"] if x0 is None else x0
    x1 = P["sw"] if x1 is None else x1
    pts = []
    for i in range(waves * n + 1):
        t = i / (waves * n)
        x = x0 + (x1 - x0) * t
        pts.append(_r((x, -P["sh"] + amp * (1 - math.cos(2 * math.pi * t * waves)) / 2)))
    return pts


def trunk_outline(P, t0, t1, k=10):
    left, right = [], []
    for i in range(k + 1):
        t = t0 + (t1 - t0) * i / k
        (x, y), (tx, ty) = bez(P, t), tangent(P, t)
        nx, ny = -ty, tx
        w = half(P, t)
        left.append(_r((x - nx * w, y - ny * w)))
        right.append(_r((x + nx * w, y + ny * w)))
    return left, right


def draw_rounded(r, J, P):
    C = J["_c"]
    part(r, J, "body")
    hull = dome(P) + [_r((P["mw"] - 4, -2)), _r((-P["mw"] + 4, -2))]
    r.poly(even(fillet(hull, 8), 3), "$sand", smooth=True)
    r.poly(crescent(0, -3, P["mw"] - 6, P["mh"] - 6, -62, -8, 13), "$sand.shade", smooth=True, stroke="none")
    part(r, J, "prop")
    segs = P["seg"]
    for i in range(segs):
        ta, tb = i / segs, (i + 1) / segs
        tm = (ta + tb) / 2
        (x, y), (tx, ty) = bez(P, tm), tangent(P, tm)
        seg_len = math.dist(bez(P, ta), bez(P, tb))
        r.ellipse(x, y, half(P, tm) + 1.5, seg_len * 0.66, "$bark", rotate=math.degrees(math.atan2(ty, tx)) + 90)
    r.ellipse(C[0], C[1] + 2, P["wt"] + 3, P["wt"] + 2, "$bark")
    part(r, J, "crown_far")
    for spec in FRONDS["frond_far"]:
        r.poly(even(frond(C, spec, P)[0], 3), "$leaf.shade", smooth=True)
    part(r, J, "nuts")
    nx, ny = J["nuts"]
    R = P["nut"]
    for i, (dx, dy) in enumerate(NUTS):
        r.circle(nx + dx * R, ny + dy * R, R, "$nut.shade" if i == 0 else "$nut")
    part(r, J, "crown")
    for pid in ("frond_l", "leaf", "frond_top"):
        for spec in FRONDS[pid]:
            r.poly(even(frond(C, spec, P)[0], 3), "$leaf", smooth=True)
    part(r, J, "water")
    band = sea_top(P, 4, 5) + [_r((P["sw"], 0)), _r((-P["sw"], 0))]
    r.poly(even(fillet(band, 6), 3), "$water", smooth=True)
    for cx in (-58, 46):
        r.ellipse(cx, -P["sh"] * 0.45, 12, 2.8, "$foam", stroke="none")


def draw_simple(r, J, P):
    C = J["_c"]
    part(r, J, "body")
    top = dome(P, n=8)
    hull = top + [_r((P["mw"], -2)), _r((-P["mw"], -2))]
    r.poly(hull, "$sand")
    lit, dark = chord_split(hull, (P["mw"] * 0.05, 4), (P["mw"] + 6, -P["mh"] * 0.75), least=6)
    if dark:
        r.poly(dark, "$sand.shade", stroke="none")
    part(r, J, "prop")
    segs = P["seg"]
    for i in range(segs):
        ta, tb = i / segs, (i + 1) / segs
        (xa, ya), (xb, yb) = bez(P, max(0.0, ta - 0.02)), bez(P, tb)
        tx, ty = tangent(P, (ta + tb) / 2)
        nx, ny = -ty, tx
        wa, wb = half(P, ta) * 0.74, half(P, tb) * 1.12
        r.poly([_r((xa - nx * wa, ya - ny * wa)), _r((xb - nx * wb, yb - ny * wb)), _r((xb + nx * wb, yb + ny * wb)),
                _r((xa + nx * wa, ya + ny * wa))], "$bark")
        r.poly([_r((xa + nx * wa * 0.25, ya + ny * wa * 0.25)), _r((xb + nx * wb * 0.3, yb + ny * wb * 0.3)),
                _r((xb + nx * (wb - 1.2), yb + ny * (wb - 1.2))), _r((xa + nx * (wa - 1), ya + ny * (wa - 1)))],
               "$bark.shade", stroke="none")
    part(r, J, "crown_far")
    for spec in FRONDS["frond_far"]:
        r.poly(frond(C, spec, P, n=4, teeth=3, depth=0.45)[0], "$leaf.shade")
    part(r, J, "nuts")
    nx0, ny0 = J["nuts"]
    R = P["nut"]
    for i, (dx, dy) in enumerate(NUTS):
        r.poly(facets(nx0 + dx * R, ny0 + dy * R, R), "$nut.shade" if i == 0 else "$nut")
    part(r, J, "crown")
    for pid in ("frond_l", "leaf", "frond_top"):
        for spec in FRONDS[pid]:
            outline, lower = frond(C, spec, P, n=4, teeth=3, depth=0.45)
            r.poly(outline, "$leaf")
            r.poly(lower, "$leaf.shade", stroke="none")
    part(r, J, "water")
    sw, sh = P["sw"], P["sh"]
    crest = [(-sw, -sh * 0.55)]
    k = 5
    for i in range(k):
        xa = -sw + 2 * sw * i / k
        xm = xa + sw / k
        crest += [(xm, -sh), (xa + 2 * sw / k, -sh * 0.55)]
    band = [_r(p) for p in crest] + [_r((sw - 3, 0)), _r((-sw + 3, 0))]
    r.poly(band, "$water")
    lit, dark = shade_split(band, (-sw, -3), (sw, -9), least=6)
    if dark:
        r.poly(dark, "$water.shade", stroke="none")


# ── professional (clipart): a smooth sand dune with a hard lower-right shade and a lit top-left streak, a
# smooth tapered ringed trunk, slim pinnate fronds with a shaded hanging half, glossy coconuts, a gently
# rolling sea band with a darker foot strip and pale crest streaks ──

def draw_professional(r, J, P):
    C = J["_c"]
    part(r, J, "body")
    top = dome(P, n=28)
    hull = top + [_r((P["mw"], -2)), _r((-P["mw"], -2))]
    r.poly(even(hull, 3), "$sand", smooth=True)
    shade = [p for p in top if p[0] > P["mw"] * 0.18]
    inner = [_r((x - 10 - 6 * (1 - (x - P["mw"] * 0.18) / (P["mw"] * 0.82)), min(-2, y + 9))) for x, y in shade]
    r.poly(shade + [_r((P["mw"] - 1, -2))] + list(reversed(inner)), "$sand.shade", stroke="none")
    r.ellipse(-P["mw"] * 0.5, -P["mh"] * 0.62, 14, 2.4, "$sand.light", rotate=-14, stroke="none")
    part(r, J, "prop")
    left, right = trunk_outline(P, 0.0, 1.0, k=16)
    r.poly(left + list(reversed(right)), "$bark")
    strip = []
    for i in range(1, 16):
        t = i / 16
        (x, y), (tx, ty) = bez(P, t), tangent(P, t)
        strip.append(((x - ty * (half(P, t) - 0.8)), (y + tx * (half(P, t) - 0.8))))
    r.poly([_r(p) for p in strip] + [_r((x - 2.6, y)) for x, y in reversed(strip)], "$bark.shade", stroke="none")
    for i in range(P["seg"]):
        t = (i + 0.5) / P["seg"]
        (x, y), (tx, ty) = bez(P, t), tangent(P, t)
        nx, ny = -ty, tx
        w = half(P, t) - 1.0
        r.poly([_r((x - nx * w, y - ny * w)), _r((x + nx * w, y + ny * w)), _r((x + nx * w + tx * 3, y + ny * w + ty * 3)),
                _r((x - nx * w + tx * 3, y - ny * w + ty * 3))], "$bark.shade", stroke="none")
    r.ellipse(C[0], C[1] + 2, P["wt"] + 2.5, P["wt"] + 1.5, "$bark")
    part(r, J, "crown_far")
    for spec in FRONDS["frond_far"]:
        r.poly(frond(C, spec, P, n=10, teeth=7, depth=0.6)[0], "$leaf.shade")
    part(r, J, "nuts")
    nx0, ny0 = J["nuts"]
    R = P["nut"]
    for i, (dx, dy) in enumerate(NUTS):
        cx, cy = nx0 + dx * R, ny0 + dy * R
        r.circle(cx, cy, R, "$nut.shade" if i == 0 else "$nut")
        if i:
            r.poly(crescent(cx, cy, R - 1, R - 1, -20, 150, R * 0.35), "$nut.shade", smooth=True, stroke="none")
    gx, gy = nx0 + NUTS[2][0] * R, ny0 + NUTS[2][1] * R
    r.ellipse(gx - R * 0.35, gy - R * 0.45, R * 0.5, 1.5, "$nut.light", rotate=-35, stroke="none")
    part(r, J, "crown")
    for pid in ("frond_l", "leaf", "frond_top"):
        for spec in FRONDS[pid]:
            outline, lower = frond(C, spec, P, n=10, teeth=7, depth=0.6)
            r.poly(outline, "$leaf")
            r.poly(lower, "$leaf.shade", stroke="none")
    r.ellipse(C[0] - 3, C[1] - P["L"] * 0.3, 1.6, P["L"] * 0.09, "$leaf.light", rotate=-8, stroke="none")
    part(r, J, "water")
    band = sea_top(P, 5, 3.5, n=6) + [_r((P["sw"], 0)), _r((-P["sw"], 0))]
    r.poly(even(fillet(band, 3), 2.5), "$water", smooth=True)
    r.poly([_r((-P["sw"] + 3, -4.6)), _r((P["sw"] - 3, -4.6)), _r((P["sw"] - 2, -1)), _r((-P["sw"] + 2, -1))],
           "$water.shade", stroke="none")
    for cx, w in ((-72, 13), (-8, 10), (58, 14)):
        r.ellipse(cx, -P["sh"] * 0.55, w, 1.7, "$foam", stroke="none")


COLOURS = {
    "rounded": {"sand": "#f5c64e", "leaf": "#5cc46a", "bark": "#c98a4b", "nut": "#8a5426", "water": "#3d8bff",
                "foam": "#bfe3ff", "line": "#5a4210"},
    "simple": {"sand": "#f2c25a", "leaf": "#5cc46a", "bark": "#c98a4b", "nut": "#9a5f30", "water": "#3d8bff",
               "foam": "#bfe3ff", "line": "#8a6420"},
    "professional": {"sand": "#e2c07a", "leaf": "#4e9a58", "bark": "#b98554", "nut": "#7a4b2a", "water": "#3a7cc4",
                     "foam": "#d8ebf7", "line": "#5c4720"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft sand dome with a soft lower-right crescent, bumpy egg-segment palm, fat soft fronds, "
                   "humped sea band",
        "simple": "faceted sand dome cut by a straight chord shade, stepped block trunk, sawtooth fronds, flat sea "
                  "band with triangle crests",
        "professional": "smooth dune with a hard shade and lit streak, ringed tapered trunk, pinnate fronds, glossy "
                        "coconuts, rolling sea band with pale crest streaks"}
WINDY = {"prop": 5, "crown": 14, "crown_far": 10, "nuts": 5}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Desert island", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    DRAW[style](r, J, P)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    h_px, w_px = (y1 - y0) or 1, (x1 - x0) or 1
    r.asset(style=style, size_cm={"h": round(1200 * h_px / w_px), "w": 1200}, **META)
    r.view("side", {})
    r.state("rest", {pid: {"rotate": 0} for pid in WINDY})
    r.state("windy", {pid: {"rotate": deg} for pid, deg in WINDY.items()})
    r.data["description"] = (
        f"{style.capitalize()} desert island, side view: {LOOK[style]}. Large scenery (12 m wide on stage scale), "
        "also a backdrop or far-plane piece; no ground shadow (it sits in the sea, the water band's foot on y 0). "
        "Parts: body (sand mound, root), prop (palm trunk, pivot at its base behind the sand top: the sway clip bends "
        "the palm), crown / crown_far / nuts (fronds and coconuts trail the trunk), water (sea band in front of the "
        "mound's foot). States rest / windy (palm blown over to the right).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "desert_island"), help="folder for check sheets")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    ap.add_argument("--tag", default="", help="sheet file suffix (iteration)")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"desert_island-{name}-sheet{a.tag and '-' + a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "parts", len(raw["parts"]), "shapes", sum(len(p["shapes"]) for p in raw["parts"]),
              "size", raw.get("asset", {}).get("size_cm"), "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
