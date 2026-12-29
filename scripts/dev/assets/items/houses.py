#!/usr/bin/env python3
"""Houses (three neighbouring homes) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the lawn and the tall middle house) + house_l / house_r (the lower neighbours,
  a gap of sky between the homes) + garden (bushes) + panes (window glass: states off / lights) + prop (chimney smoke), the same in every style;
- ``PROPS``: per style each house's walls, roof, door and windows;
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states.

    python scripts/dev/assets/items/houses.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/houses.py --style simple --save

Styles differ by shape language: rounded = one soft hull per house, arched doors, pill windows, round bushes;
simple = straight-sided blocks with one hard chord shade, faceted bushes; professional = real ratios with eaves,
foundations, side shade and gloss on the glass.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

import _rounded  # noqa: E402
from outis_anim import Rig, shade_split  # noqa: E402

META = dict(id="houses", name="houses", emoji="1F3D8 FE0F", group="travel_places", subgroup="place-building",
            tags=["houses", "homes", "buildings", "village", "neighbourhood", "street", "place"], kind="place",
            template="object_rigid", size_cm={"h": 1000, "w": 1720}, drawn="side", main="walls", tier=2,
            aliases=["homes", "neighbourhood", "village"])

SKELETON = {"body": (None, 0), "house_l": ("body", 1), "house_r": ("body", 2), "garden": ("body", 3),
            "panes": ("body", 4), "prop": ("body", -1)}

# per house: hx = centre x, ww = wall half width, wh = wall height, eave = overhang, ridge = ridge height (y up),
# flat = half length of the ridge (0 = a gable), door = (centre x, width, height), wins = [(centre x, y, half w,
# half h)]; lawn = (x0, x1, height); attic = (y, radius) of the middle house's round window; chim = (x0, x1, top y); bushes = [(x, half w, h)]
PROPS = {
    "rounded": {
        "body": {"hx": 0, "ww": 30, "wh": 98, "eave": 9, "ridge": 144, "flat": 0, "door": (0, 20, 36),
                 "wins": [(-13, -74, 10, 11), (13, -74, 10, 11)]},
        "house_l": {"hx": -92, "ww": 28, "wh": 54, "eave": 8, "ridge": 96, "flat": 0, "door": (-105, 19, 34),
                    "wins": [(-80, -30, 10.5, 10.5)]},
        "house_r": {"hx": 92, "ww": 28, "wh": 58, "eave": 8, "ridge": 92, "flat": 15, "door": (105, 19, 34),
                    "wins": [(80, -32, 10.5, 10.5)]},
        "attic": (-110, 8), "chim": (13, 28, -146), "lawn": (-126, 126, 10),
        "bushes": [(-46, 14, 22), (46, 14, 22)]},
    "simple": {
        "body": {"hx": 0, "ww": 31, "wh": 100, "eave": 8, "ridge": 146, "flat": 0, "door": (0, 18, 36),
                 "wins": [(-14, -76, 10, 11), (14, -76, 10, 11)]},
        "house_l": {"hx": -90, "ww": 30, "wh": 54, "eave": 7, "ridge": 96, "flat": 0, "door": (-104, 18, 34),
                    "wins": [(-77, -30, 10.5, 10.5)]},
        "house_r": {"hx": 90, "ww": 30, "wh": 58, "eave": 7, "ridge": 92, "flat": 17, "door": (104, 18, 34),
                    "wins": [(77, -32, 10.5, 10.5)]},
        "attic": (-114, 8), "chim": (15, 28, -146), "lawn": (-124, 124, 9),
        "bushes": [(-46, 13, 20), (46, 13, 20)]},
    "professional": {
        "body": {"hx": 0, "ww": 34, "wh": 104, "eave": 6, "ridge": 142, "flat": 0, "door": (0, 15, 36),
                 "wins": [(-17, -80, 8, 11), (17, -80, 8, 11), (-22, -32, 6, 10), (22, -32, 6, 10)]},
        "house_l": {"hx": -88, "ww": 33, "wh": 56, "eave": 6, "ridge": 90, "flat": 0, "door": (-104, 15, 35),
                    "wins": [(-75, -30, 11, 10.5)]},
        "house_r": {"hx": 88, "ww": 33, "wh": 60, "eave": 6, "ridge": 88, "flat": 21, "door": (104, 15, 35),
                    "wins": [(75, -32, 11, 10.5)]},
        "attic": (-120, 6), "chim": (17, 28, -146), "lawn": (-126, 126, 6),
        "bushes": [(-45, 9, 15), (45, 9, 15)]},
}
HOUSES = ("body", "house_l", "house_r")
WALLS = {"body": "$walls", "house_l": "$blue", "house_r": "$frame"}
ROOF = {"body": "$roof", "house_l": "$wood", "house_r": "$roof"}
DOOR = {"body": "$wood", "house_l": "$roof", "house_r": "$wood"}
TRIM = {"body": "$frame", "house_l": "$frame", "house_r": "$wood"}


def joints(P):
    c0, c1, ct = P["chim"]
    return {"body": (0, 0), "house_l": (P["house_l"]["hx"], 0), "house_r": (P["house_r"]["hx"], 0),
            "garden": (0, 0), "panes": (0, -40), "prop": ((c0 + c1) / 2, ct - 2)}


SMOKE_EMIT = {"preset": "steam", "copies": 2, "distance": 2.2}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid if pid in ("body", "prop") else None, z=z,
                  emit=SMOKE_EMIT if pid == "prop" else None)


def roof_line(H, drop=0.0):
    """The roof's top edge, left eave to right eave: a gable's peak or a hipped roof's flat ridge."""
    hx, half, f = H["hx"], H["ww"] + H["eave"], H["flat"]
    top = [[hx, -H["ridge"]]] if not f else [[hx - f, -H["ridge"]], [hx + f, -H["ridge"]]]
    return [[hx - half, -H["wh"] + drop], *top, [hx + half, -H["wh"] + drop]]


def roof_y(H, x):
    half = H["ww"] + H["eave"]
    return -H["wh"] + (H["ridge"] - H["wh"]) * (abs(x - H["hx"]) / half - 1)


def chimney(P, extra=6):
    c0, c1, ct = P["chim"]
    B = P["body"]
    return [[c0, roof_y(B, c0) + extra], [c0, ct], [c1, ct], [c1, roof_y(B, c1) + extra]]


def lawn(r, P, rad):
    x0, x1, h = P["lawn"]
    r.rrect(x0, -h, x1 - x0, h, rad, "$leaf")


def chord(r, pts, a, b, fill, least=6):
    _lit, dark = shade_split(pts, a, b, least=least)
    if dark:
        r.poly(dark, fill, stroke="none")


# rounded ---------------------------------------------------------------------------------------------------------
def draw_rounded(r, J, P):
    for pid in HOUSES:
        H = P[pid]
        hx, ww, wh = H["hx"], H["ww"], H["wh"]
        part(r, J, pid)
        if pid == "body":
            lawn(r, P, P["lawn"][2] / 2)
            _rounded.rpoly(r, chimney(P), "$roof", rad=5)
        eave_l, *top, eave_r = roof_line(H)
        _rounded.rpoly(r, [[hx - ww, 0], [hx - ww, -wh + 2], eave_l, *top, eave_r, [hx + ww, -wh + 2], [hx + ww, 0]],
                       WALLS[pid], rad=8)
        under = [[hx + ww - 2, -wh + 11]] + ([[hx, -H["ridge"] + 23]] if not H["flat"] else []) \
            + [[hx - ww + 2, -wh + 11]]
        _rounded.rpoly(r, [[eave_l[0] - 1, eave_l[1] + 1], *[[x, y - 1] for x, y in top],
                           [eave_r[0] + 1, eave_r[1] + 1], *under], ROOF[pid], rad=7, stroke="none")
        dx, dw, dh = H["door"]
        a, b, k = dx - dw / 2, dx + dw / 2, dw / 2
        r.path(f"M {a} 0 L {a} {-dh + k} A {k} {k} 0 0 1 {b} {-dh + k} L {b} 0 Z", DOOR[pid], stroke="none")
        r.circle(b - 5.5, -dh * 0.42, 3.3, "$frame", stroke="none")
        for x, y, w, h in H["wins"]:
            r.rrect(x - w, y - h, 2 * w, 2 * h, w * 0.55, TRIM[pid], stroke="none")
        if pid == "body":
            ay, ar = P["attic"]
            r.circle(hx, ay, ar, "$frame", stroke="none")
    part(r, J, "garden")
    for x, w, h in P["bushes"]:
        s = 1 if x > 0 else -1
        r.circle(x - s * w * 0.55, -h * 0.42, h * 0.42, "$leaf")
        r.circle(x + s * w * 0.1, -h * 0.58, h * 0.58, "$leaf")


def panes_rounded(r, P, glass):
    for pid in HOUSES:
        for x, y, w, h in P[pid]["wins"]:
            r.rrect(x - w + 3, y - h + 3, 2 * w - 6, 2 * h - 6, w * 0.35, glass, stroke="none")
    ay, ar = P["attic"]
    r.circle(P["body"]["hx"], ay, ar - 2.8, glass, stroke="none")


def smoke_rounded(r, x, y):
    for cx, cy, rad in ((x - 1, y - 14, 7.5), (x + 6, y - 24, 6)):
        r.circle(cx, cy, rad, "$smoke", stroke="none")


# simple ----------------------------------------------------------------------------------------------------------
def draw_simple(r, J, P):
    for pid in HOUSES:
        H = P[pid]
        hx, ww, wh = H["hx"], H["ww"], H["wh"]
        part(r, J, pid)
        if pid == "body":
            c0, c1, ct = P["chim"]
            lawn(r, P, 1)
            _rounded.rpoly(r, chimney(P), "$roof", rad=2)
            r.poly([[c0 + 6, roof_y(H, c0 + 6) + 2], [c0 + 6, ct + 2], [c1, ct + 2], [c1, roof_y(H, c1) + 2]],
                   "$roof.shade", stroke="none")
        walls = [[hx - ww, -wh - 2], [hx + ww, -wh - 2], [hx + ww, 0], [hx - ww, 0]]
        _rounded.rpoly(r, walls, WALLS[pid], rad=2)
        r.poly([[hx + ww * 0.1, 0], [hx + ww, -wh * 0.62], [hx + ww, 0]], WALLS[pid] + ".shade", stroke="none")
        half = ww + H["eave"]
        roof = [*roof_line(H, 4), [hx + half - 3, -wh + 9], [hx - half + 3, -wh + 9]]
        _rounded.rpoly(r, roof, ROOF[pid], rad=2)
        chord(r, roof, [hx + half * 0.25, -wh + 9], [hx + half * 0.72, -H["ridge"]], ROOF[pid] + ".shade")
        dx, dw, dh = H["door"]
        r.rrect(dx - dw / 2, -dh, dw, dh, 1.5, DOOR[pid], stroke="none")
        r.poly([[dx - dw * 0.15, 0], [dx + dw / 2, -dh * 0.5], [dx + dw / 2, 0]], DOOR[pid] + ".shade",
               stroke="none")
        r.rrect(dx + dw / 2 - 8.5, -dh * 0.55, 6.5, 6.5, 0.5, "$frame", stroke="none")
        for x, y, w, h in H["wins"]:
            r.rrect(x - w, y - h, 2 * w, 2 * h, 1.5, TRIM[pid], stroke="none")
        if pid == "body":
            ay, ar = P["attic"]
            r.poly(gable_pane(hx, ay, ar), "$frame", stroke="none")
    part(r, J, "garden")
    for x, w, h in P["bushes"]:
        bush = [[x - w, 0], [x - w, -h * 0.5], [x - w * 0.5, -h], [x + w * 0.4, -h], [x + w, -h * 0.55], [x + w, 0]]
        _rounded.rpoly(r, bush, "$leaf", rad=2)
        chord(r, bush, [x - w * 0.2, 0], [x + w, -h * 0.6], "$leaf.shade")


def gable_pane(x, y, s):
    return [[x, y - s], [x + s, y - s * 0.25], [x + s, y + s * 0.75], [x - s, y + s * 0.75], [x - s, y - s * 0.25]]


def panes_simple(r, P, glass):
    for pid in HOUSES:
        for x, y, w, h in P[pid]["wins"]:
            r.rrect(x - w + 3, y - h + 3, 2 * w - 6, 2 * h - 6, 0.5, glass, stroke="none")
    ay, ar = P["attic"]
    r.poly(gable_pane(P["body"]["hx"], ay + 0.4, ar - 3), glass, stroke="none")


def smoke_simple(r, x, y):
    for cx, cy, rad, n in ((x - 1, y - 10, 6.5, 7), (x + 5, y - 19, 5, 6)):
        r.poly([[round(cx + rad * math.cos(2 * math.pi * (i + 0.5) / n), 2),
                 round(cy + rad * 0.86 * math.sin(2 * math.pi * (i + 0.5) / n), 2)] for i in range(n)], "$smoke",
               stroke="none")


# professional ----------------------------------------------------------------------------------------------------
def draw_professional(r, J, P):
    for pid in HOUSES:
        H = P[pid]
        hx, ww, wh, half = H["hx"], H["ww"], H["wh"], H["ww"] + H["eave"]
        wall, roof = WALLS[pid], ROOF[pid]
        part(r, J, pid)
        if pid == "body":
            c0, c1, ct = P["chim"]
            lawn(r, P, 1)
            r.poly(chimney(P), "$roof")
            r.poly([[c1 - 4, roof_y(H, c1 - 4) + 3], [c1 - 4, ct], [c1, ct], [c1, roof_y(H, c1) + 3]], "$roof.shade",
                   stroke="none")
            r.rrect(c0 - 2, ct - 3, c1 - c0 + 4, 4, 1, "$stone")
        gable = not H["flat"]
        eave_l, *top, eave_r = roof_line(H)
        if gable:
            # a gable end: the wall runs up under two thin roof slopes
            r.poly([[hx - ww, 0], [hx - ww, roof_y(H, hx - ww)], [hx, -H["ridge"]], [hx + ww, roof_y(H, hx + ww)],
                    [hx + ww, 0]], wall)
        else:
            r.rrect(hx - ww, -wh, 2 * ww, wh, 0, wall)
            r.poly([[hx - ww, -wh], [hx + ww, -wh], [hx + ww, -wh + 6], [hx - ww, -wh + 6]], wall + ".shade",
                   stroke="none")
        r.poly([[hx + ww - 6, -wh + 4], [hx + ww, -wh + 1], [hx + ww, -4], [hx + ww - 6, -4]], wall + ".shade",
               stroke="none")
        r.rrect(hx - ww - 1.5, -5, 2 * ww + 3, 5, 0, "$stone")
        if gable:
            t = 9
            px, py = top[0]
            r.poly([eave_l, [px, py], eave_r, [eave_r[0], eave_r[1] + t - 1], [px, py + t + 2],
                    [eave_l[0], eave_l[1] + t - 1]], roof)
            r.poly([[px, py + 1], [eave_r[0] - 0.5, eave_r[1] + 0.5], [eave_r[0] - 0.5, eave_r[1] + t - 2],
                    [px, py + t + 1]], roof + ".shade", stroke="none")
        else:
            r.poly([eave_l, *top, eave_r], roof)
            r.poly([[top[1][0] - 2, top[1][1] + 1], [top[1][0], top[1][1] + 1], [eave_r[0] - 2, eave_r[1] - 1],
                    [hx + ww * 0.62, eave_r[1] - 1]], roof + ".shade", stroke="none")
            r.poly([[top[0][0] + 1, top[0][1] + 4], [top[0][0] + 30, top[0][1] + 4], [top[0][0] + 29, top[0][1] + 7.6],
                    [top[0][0] - 2, top[0][1] + 7.6]], roof + ".light", stroke="none")
            r.poly([[hx - half, -wh], [hx + half, -wh], [hx + half, -wh + 4], [hx - half, -wh + 4]], "$wood")
        dx, dw, dh = H["door"]
        r.rrect(dx - dw / 2 - 2, -dh - 2, dw + 4, dh + 2, 0, TRIM[pid])
        r.rrect(dx - dw / 2, -dh, dw, dh - 3, 0, DOOR[pid] if TRIM[pid] != DOOR[pid] else "$roof")
        r.rrect(dx - dw / 2 + 3, -dh + 4, dw - 6, 8, 0.5, (DOOR[pid] if TRIM[pid] != DOOR[pid] else "$roof")
                + ".shade", stroke="none")
        for x, y, w, h in H["wins"]:
            r.rrect(x - w, y - h, 2 * w, 2 * h, 0.5, TRIM[pid])
        if pid == "body":
            ay, ar = P["attic"]
            r.circle(hx, ay, ar, "$frame")
    part(r, J, "garden")
    for x, w, h in P["bushes"]:
        r.ellipse(x, -h * 0.5, w, h * 0.5, "$leaf")
        r.ellipse(x + w * 0.1, -h * 0.22, w * 0.8, h * 0.2, "$leaf.shade", stroke="none")
        r.ellipse(x - w * 0.35, -h * 0.76, w * 0.36, h * 0.11, "$leaf.light", rotate=-14, stroke="none")


def panes_professional(r, P, glass):
    for pid in HOUSES:
        for x, y, w, h in P[pid]["wins"]:
            r.rrect(x - w + 2, y - h + 2, 2 * w - 4, 2 * h - 4, 0, glass, stroke="none")
            if glass == "$glass" and w > 6:
                r.poly([[x - w + 3, y + 1], [x + w - 5.5, y - h + 3], [x + w - 3, y - h + 3], [x - w + 3, y + 4]],
                       "#ffffff", stroke="none")
            r.rrect(x - w + 2, y - 1.6, 2 * w - 4, 3.2, 0, TRIM[pid], stroke="none")
    ay, ar = P["attic"]
    r.circle(P["body"]["hx"], ay, ar - 1.8, glass, stroke="none")


def smoke_professional(r, x, y):
    r.ellipse(x - 1, y - 9, 6, 4.8, "$stone.light", stroke="none")
    r.ellipse(x + 4, y - 16, 4.6, 3.8, "$stone.light", stroke="none")


COLOURS = {
    "rounded": {"walls": "#ffd23f", "roof": "#e8443a", "blue": "#3d8bff", "wood": "#c98a4b", "frame": "#fff3dc",
                "glass": "#bfe3ff", "lit": "#ffb02e", "leaf": "#5cc46a", "smoke": "#c3ccd8",
                "line": "#5a3a10"},
    "simple": {"walls": "#ffd23f", "roof": "#e8443a", "blue": "#3d8bff", "wood": "#c98a4b", "frame": "#fff3dc",
               "glass": "#8fc4ff", "lit": "#ff9a2e", "leaf": "#5cc46a", "smoke": "#c9d0da", "line": "#8a6510"},
    "professional": {"walls": "#e2b843", "roof": "#c94a3f", "blue": "#6f9fcf", "wood": "#975f3c",
                     "frame": "#f8efdc", "glass": "#a9cbe6", "lit": "#ffe08a", "stone": "#9b9ea3",
                     "leaf": "#4e9a58", "line": "#5a4a1b"},
}
DRAW = {"rounded": (draw_rounded, panes_rounded, smoke_rounded), "simple": (draw_simple, panes_simple, smoke_simple),
        "professional": (draw_professional, panes_professional, smoke_professional)}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Houses", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    body, panes, smoke = DRAW[style]
    body(r, J, P)
    part(r, J, "panes")
    panes(r, P, "$glass")
    r.draw("lit")
    panes(r, P, "$lit")
    r.draw()
    part(r, J, "prop")
    smoke(r, *J["prop"])
    r.state("off", {"panes": {"swap": "plain"}})
    r.state("lights", {"panes": {"swap": "lit"}})
    look = {"rounded": "one soft hull per house, arched doors, round bushes",
            "simple": "straight-sided blocks, one hard shade facet per shape, faceted bushes",
            "professional": "clean clipart at real ratios, eaves, foundations, gloss on the glass"}[style]
    r.data["description"] = (f"{style.capitalize()} houses, front: three neighbouring homes, a tall yellow one with a "
                             f"red roof and a smoking chimney (rising puffs, emit steam) between a low blue one "
                             f"with a brown roof (left) and a low cream one with a red roof (right), on a green lawn with "
                             f"a bush in each gap; "
                             f"states off / lights (every window lit); large scenery (street, village, "
                             f"neighbourhood); {look}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I3",
                                                  "houses"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"houses-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
