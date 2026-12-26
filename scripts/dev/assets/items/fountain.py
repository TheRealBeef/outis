#!/usr/bin/env python3
"""Fountain in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root on y 0: the wide pool basin seen a little from above, its water surface) + column (the
  pedestal standing in the pool) -> bowl (the upper tier, its water surface) -> jet (the water plume over the
  finial) + prop (one row of drops under the bowl rim: a rain emitter whose copies fall into the pool);
- ``PROPS``: proportions per style (basin, column, bowl, jet, drops);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + states (on, off).

    python scripts/dev/assets/items/fountain.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/fountain.py --style simple --save

Large scenery (a place): no motion of its own beyond the water; rest = running (the drops fall and loop), state
``off`` = dry jet and no drops (the pool keeps its water), ``on`` = running. Rig coords: y down, ground at y 0, x 0
under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, crescent, even, shade_split, soft  # noqa: E402

META = dict(id="fountain", name="fountain", emoji="26F2", group="travel_places", subgroup="place-other",
            tags=["fountain", "park", "plaza", "water", "basin", "place", "scenery"], kind="place",
            template="object_rigid", drawn="side", main="stone", tier=1, aliases=["water fountain", "park fountain"])

# part id: (parent, z, std); the column stands in the pool, the jet and the falling drops hang off the bowl
SKELETON = {"body": (None, 0, "body"), "column": ("body", 1, None), "bowl": ("column", 2, None),
            "jet": ("bowl", 3, None), "prop": ("bowl", 4, "prop")}

PROPS = {
    "rounded": {"bw": 114, "by": -38, "bry": 11, "cw": 12, "cb": 20, "wy": -112, "ww": 58, "wb": 16, "wd": 22,
                "fy": -124, "jy": -160, "js": 24, "drops": [(2, 0.0)], "dl": 17, "dw": 12, "gap": 12},
    "simple": {"bw": 114, "by": -36, "bry": 10, "cw": 10, "cb": 17, "wy": -112, "ww": 58, "wb": 14, "wd": 20,
               "fy": -124, "jy": -160, "js": 24, "drops": [(2, 0.0)], "dl": 17, "dw": 11, "gap": 10},
    "professional": {"bw": 116, "by": -34, "bry": 9, "cw": 7, "cb": 13, "wy": -116, "ww": 60, "wb": 10, "wd": 18,
                     "fy": -130, "jy": -164, "js": 26, "drops": [(4, 0.0), (-6, 8.0)], "dl": 12,
                     "dw": 5, "gap": 8},
}
PX_CM = 0.62


def joints(P):
    return {"body": (0.0, 0.0), "column": (0.0, P["by"]), "bowl": (0.0, P["wy"] + P["wd"]),
            "jet": (0.0, P["fy"]), "prop": (0.0, P["wy"] + P["gap"])}


def drop_tops(P):
    """Drop tips just under the bowl rim, both sides (mirrored)."""
    y0 = P["wy"] + P["gap"]
    out = []
    for dx, dy in P["drops"]:
        out += [(-(P["ww"] + dx), y0 + dy), (P["ww"] + dx, y0 + dy)]
    return out


def emit(P):
    """Rain emitter: the row falls from under the bowl rim to the pool surface (distance = x the row's height)."""
    row_h = P["dl"] + max(dy for _x, dy in P["drops"])
    fall = (P["by"] - P["bry"] * 0.3) - (P["wy"] + P["gap"]) - row_h
    dist = min(4.0, fall / row_h)
    return {"preset": "rain", "copies": max(2, min(4, int(dist))), "distance": round(dist, 2)}


def part(r, J, pid, P=None):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, emit=emit(P) if pid == "prop" else None)


def arc(cx, cy, rx, ry, a0, a1, n=16):
    """Points on an ellipse from angle a0 to a1 (degrees, 0 = right, 90 = down: 180 -> 360 = the upper half)."""
    return [(round(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)), 2),
             round(cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n)), 2)) for i in range(n + 1)]


def teardrop(x, y, L, w, n=18):
    """Evenly spaced teardrop points: soft tip at (x, y) on top, round belly below."""
    return [(x + 0.5 * w * math.sin(t) * (math.sin(t / 2) ** 1.1) / 0.77, y + L * (1 - math.cos(t)) / 2)
            for t in (2 * math.pi * i / n for i in range(n))]


def facets(cx, cy, rx, ry, n, rot=0.0):
    return [(round(cx + rx * math.cos(math.radians(rot + 360 * i / n)), 2),
             round(cy + ry * math.sin(math.radians(rot + 360 * i / n)), 2)) for i in range(n)]


def dry(r):
    """The off drawing of a water part: empty (the state hides it)."""
    r.draw("dry")
    r.draw()


def draw_rounded(r, J, P):
    bw, by, bry = P["bw"], P["by"], P["bry"]
    part(r, J, "body")
    hull = arc(0, by, bw, bry, 180, 360, 18) + [(bw - 3, -6), (bw - 10, 0), (-bw + 10, 0), (-bw + 3, -6)]
    r.poly(soft(hull, 7, 60), "$stone", smooth=True)
    r.poly(even(arc(0, by + 1, bw - 11, bry - 4, 0, 360, 40)[:-1], 4), "$water", smooth=True, stroke="none")
    r.poly(soft([(bw - 24, by + bry + 3), (bw - 9, by + bry - 2), (bw - 9, -9), (bw - 16, -6), (bw - 24, -6)], 6,
                40), "$stone.shade", smooth=True, stroke="none")
    part(r, J, "column")
    cw, cb, wy, wd = P["cw"], P["cb"], P["wy"], P["wd"]
    col = [(-cb, by + 2), (-cw, by - 12), (-cw, wy + wd - 2), (cw, wy + wd - 2), (cw, by - 12), (cb, by + 2)]
    r.poly(soft(col, 6, 40), "$stone", smooth=True)
    r.poly(even([(cw * 0.2, by - 8), (cw - 3, by - 12), (cw - 3, wy + wd + 2), (cw * 0.2, wy + wd + 2)], 3),
           "$stone.shade", smooth=True, stroke="none")
    part(r, J, "bowl")
    ww, wb = P["ww"], P["wb"]
    bowl = arc(0, wy, ww, 7, 180, 360, 14) + [(ww - 2, wy + 4), (wb + 8, wy + wd - 2), (wb, wy + wd + 2),
                                              (-wb, wy + wd + 2), (-wb - 8, wy + wd - 2), (-ww + 2, wy + 4)]
    r.poly(soft(bowl, 6, 48), "$stone", smooth=True)
    r.poly(even(arc(0, wy + 0.5, ww - 9, 3.6, 0, 360, 28)[:-1], 3), "$water", smooth=True, stroke="none")
    r.poly(crescent(0, wy + 4, ww - 10, wd - 6, 20, 100, 6), "$stone.shade", smooth=True, stroke="none")
    r.poly(soft([(-5, wy - 2), (-4, P["fy"]), (4, P["fy"]), (5, wy - 2)], 3, 20), "$stone", smooth=True)
    part(r, J, "jet")
    js, jy, fy = P["js"], P["jy"], P["fy"]
    tulip = [(-5, fy + 2), (-7, fy - 12), (-js, fy - 18), (-js + 2, jy + 12), (-12, jy + 4), (0, jy),
             (12, jy + 4), (js - 2, jy + 12), (js, fy - 18), (7, fy - 12), (5, fy + 2)]
    r.poly(soft(tulip, 5, 56), "$water", smooth=True)
    dry(r)
    part(r, J, "prop", P)
    for x, y in drop_tops(P):
        r.poly(teardrop(x, y, P["dl"], P["dw"]), "$water", smooth=True)
    dry(r)


def draw_simple(r, J, P):
    bw, by, bry = P["bw"], P["by"], P["bry"]
    part(r, J, "body")
    rim = facets(0, by, bw, bry, 12, 15)
    top = [p for p in rim if p[1] <= by + 0.01]
    top.sort(key=lambda p: p[0])
    basin = [(-bw, by), (-bw + 4, -2), (-bw + 7, 0), (bw - 7, 0), (bw - 4, -2), (bw, by)] + list(reversed(top))
    r.poly(basin, "$stone")
    water = facets(0, by + 1, bw - 11, bry - 4, 12, 15)
    r.poly(water, "$water", stroke="none")
    lit, dark = shade_split([(-bw + 6, by + bry), (bw - 6, by + bry), (bw - 5, -2), (-bw + 7, -2)],
                            (bw * 0.25, -1), (bw - 2, by + bry - 2), least=5)
    if dark:
        r.poly(dark, "$stone.shade", stroke="none")
    part(r, J, "column")
    cw, cb, wy, wd = P["cw"], P["cb"], P["wy"], P["wd"]
    col = [(-cb, by + 3), (-cb, by - 6), (-cw, by - 12), (-cw, wy + wd - 2), (cw, wy + wd - 2), (cw, by - 12),
           (cb, by - 6), (cb, by + 3)]
    r.poly(col, "$stone")
    r.poly([(1, by - 10), (cw, by - 12), (cw, wy + wd + 2), (1, wy + wd + 2)], "$stone.shade", stroke="none")
    part(r, J, "bowl")
    ww, wb = P["ww"], P["wb"]
    rimb = facets(0, wy, ww, 7, 10, 18)
    upper = sorted([p for p in rimb if p[1] <= wy + 0.01], key=lambda p: p[0])
    bowl = [(-ww, wy), (-ww, wy + 4), (-wb, wy + wd + 2), (wb, wy + wd + 2), (ww, wy + 4), (ww, wy)] + \
        list(reversed(upper))
    r.poly(bowl, "$stone")
    r.poly(facets(0, wy + 0.5, ww - 9, 3.6, 10, 18), "$water", stroke="none")
    lit, dark = shade_split([(-ww + 3, wy + 5), (ww - 3, wy + 5), (wb, wy + wd), (-wb, wy + wd)],
                            (-wb, wy + wd + 1), (ww, wy + 3), least=4)
    if dark:
        r.poly(dark, "$stone.shade", stroke="none")
    r.poly([(-4, wy - 2), (-4, P["fy"] + 3), (0, P["fy"]), (4, P["fy"] + 3), (4, wy - 2)], "$stone")
    part(r, J, "jet")
    js, jy, fy = P["js"], P["jy"], P["fy"]
    crown = [(-4, fy + 2), (-6, fy - 10), (-js, fy - 16), (-js + 4, jy + 12), (-11, jy + 3), (0, jy),
             (11, jy + 3), (js - 4, jy + 12), (js, fy - 16), (6, fy - 10), (4, fy + 2)]
    r.poly(crown, "$water")
    dry(r)
    part(r, J, "prop", P)
    L, w = P["dl"], P["dw"]
    for x, y in drop_tops(P):
        r.poly([(x, y), (x + w * 0.5, y + L * 0.55), (x + w * 0.42, y + L * 0.85), (x + w * 0.2, y + L),
                (x - w * 0.2, y + L), (x - w * 0.42, y + L * 0.85), (x - w * 0.5, y + L * 0.55)], "$water")
    dry(r)


def draw_professional(r, J, P):
    bw, by, bry = P["bw"], P["by"], P["bry"]
    part(r, J, "body")
    basin = arc(0, by, bw, bry, 180, 360, 24) + [(bw, by + 5), (bw - 5, by + 7), (bw - 5, -1), (bw - 3, 0),
                                                (-bw + 3, 0), (-bw + 5, -1), (-bw + 5, by + 7), (-bw, by + 5)]
    r.poly(basin, "$stone")
    r.poly(arc(0, by + 0.6, bw - 6, bry - 3, 0, 360, 40)[:-1], "$water")
    r.poly([(-bw + 5, by + 7), (bw - 5, by + 7), (bw - 5, by + 10), (-bw + 5, by + 10)], "$stone.shade",
           stroke="none")
    r.poly([(bw - 22, by + 10), (bw - 5, by + 10), (bw - 5, -1), (bw - 22, -1)], "$stone.shade", stroke="none")
    r.poly([(-bw + 5, -4), (bw - 5, -4), (bw - 5, -1), (-bw + 5, -1)], "$stone.shade", stroke="none")
    r.ellipse(-bw * 0.42, by - 2, bw * 0.22, 1.4, "$water.light", stroke="none")
    part(r, J, "column")
    cw, cb, wy, wd = P["cw"], P["cb"], P["wy"], P["wd"]
    top = wy + wd
    r.poly([(-cb, by + 3), (-cb, by - 5), (-cw - 2, by - 9), (-cw, by - 12), (-cw, top + 4), (-cw - 3, top + 1),
            (-cw - 3, top - 2), (cw + 3, top - 2), (cw + 3, top + 1), (cw, top + 4), (cw, by - 12),
            (cw + 2, by - 9), (cb, by - 5), (cb, by + 3)], "$stone")
    r.poly([(2, by - 10), (cw - 0.6, by - 12), (cw - 0.6, top + 5), (2, top + 5)], "$stone.shade", stroke="none")
    r.poly([(-cw + 1, by - 14), (-cw + 4, by - 14), (-cw + 4, top + 8), (-cw + 1, top + 8)],
           "$stone.light", stroke="none")
    part(r, J, "bowl")
    ww, wb = P["ww"], P["wb"]
    bowl = arc(0, wy, ww, 6, 180, 360, 20) + [(ww, wy + 3)] + \
        [(round(ww - (ww - wb) * math.sin(math.pi / 2 * i / 8), 2), round(wy + 3 + (wd - 3) * (1 - math.cos(
            math.pi / 2 * i / 8)), 2)) for i in range(1, 9)]
    bowl += [(-x, y) for x, y in reversed(bowl[21:])]
    r.poly(bowl, "$stone")
    r.poly(arc(0, wy + 0.4, ww - 5, 3.2, 0, 360, 32)[:-1], "$water")
    curve = [(x - 0.6, y - 0.6) for x, y in bowl[21:30]]
    r.poly(curve + [(x - 1.5, max(wy + 3.4, y - 3.2)) for x, y in reversed(curve)], "$stone.shade",
           stroke="none")
    r.ellipse(-ww * 0.55, wy + 1.6, 9, 1.4, "#ffffff", stroke="none")
    r.poly([(-3, wy - 1), (-2.4, P["fy"] + 5), (-4, P["fy"] + 2), (0, P["fy"] - 2), (4, P["fy"] + 2),
            (2.4, P["fy"] + 5), (3, wy - 1)], "$stone")
    part(r, J, "jet")
    js, jy, fy = P["js"], P["jy"], P["fy"]
    r.poly(soft([(-2.5, fy + 1), (-2, jy + 6), (0, jy), (2, jy + 6), (2.5, fy + 1)], 1.5, 24), "$water",
           smooth=True, stroke="none")
    for s in (-1, 1):
        c = [(0, jy + 4), (s * js * 0.45, jy - 1), (s * js * 0.85, jy + 8), (s * js, fy - 4), (s * (js + 2), fy + 6)]
        from outis_anim import ribbon, spline
        r.poly(ribbon(even(spline(c, 6), 2.5, False), 4.2, 2.0), "$water", smooth=True, stroke="none")
    dry(r)
    part(r, J, "prop", P)
    for x, y in drop_tops(P):
        r.poly(teardrop(x, y, P["dl"], P["dw"]), "$water", smooth=True, stroke="none")
    dry(r)


COLOURS = {
    "rounded": {"stone": "#c9cfd8", "water": "#4aa3ff", "line": "#2f3a48"},
    "simple": {"stone": "#c4cad3", "water": "#4aa3ff", "line": "#4f5b6b"},
    "professional": {"stone": "#c9c6bf", "water": "#5b9bd5", "line": "#4a4f57"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the fountain: the shared skeleton and metadata, that style's drawing, view and states."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Fountain", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, J, P)
    x0, y0, x1, _y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": round(-y0 / PX_CM), "w": round((x1 - x0) / PX_CM)}, **META)
    r.view("side", {})
    r.state("on", {"jet": {"swap": "plain"}, "prop": {"swap": "plain"}})
    r.state("off", {"jet": {"swap": "dry"}, "prop": {"swap": "dry"}})
    look = {"rounded": "a chunky toy tub of a pool, a fat pillar and a round bowl, a tulip blob of a jet",
            "simple": "crisp cut-card blocks, faceted rims, a faceted jet crown",
            "professional": "clean clipart at real ratios, a moulded basin lip, a pedestal with plinth and capital, "
                            "slim water arcs"}[style]
    r.data["description"] = (f"{style.capitalize()} fountain (a tiered park / plaza fountain, large scenery), side "
                             f"view a little from above: a wide grey stone pool with light blue water, a pedestal "
                             f"in it carrying an upper bowl, a water jet over the finial, drops falling from the "
                             f"bowl rim into the pool (rain emitter on the prop part, looping at rest); states on "
                             f"(rest: running) and off (dry jet, no drops; the pool keeps its water); no other "
                             f"motion; {look}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "fountain"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"fountain-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
