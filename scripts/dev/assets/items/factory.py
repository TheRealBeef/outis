#!/usr/bin/env python3
"""Factory in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: the hall with its sawtooth roof) + chimney (stack behind the hall, own material)
  + door (roller loading door, pivot at its top: states closed / open) + prop (smoke, emit steam), the same in
  every style;
- ``PROPS``: proportions per style (hall half width / wall height, roof teeth, chimney, door, windows);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + door states.

    python scripts/dev/assets/items/factory.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/factory.py --style simple --save

Styles differ by shape language: rounded = one soft toy hull (walls + three rounded roof teeth) with the faces laid
on, round-cornered window tiles, a round-topped stack, tube smoke; simple = crisp cut-card hall with sharp teeth, one
hard straight-chord shade on the wall, a straight tapered stack, faceted puffs; professional = long low hall at real
ratios with four shallow teeth, glazing with gloss, plinth, banded brick stack with a cap, round puffs.

Large scenery: real size, no default motion beyond the chimney smoke (emitter).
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

from outis_anim import Rig, clip, even, fillet, shade_split  # noqa: E402

META = dict(id="factory", name="factory", emoji="1F3ED", group="travel_places", subgroup="place-building",
            tags=["factory", "industry", "plant", "works", "mill", "building", "place", "smoke"], kind="place",
            template="object_rigid", size_cm={"h": 3000, "w": 3300}, drawn="side", main="walls", tier=1,
            aliases=["industry", "plant", "works", "mill"])

SKELETON = {"body": (None, 0), "chimney": ("body", -1), "door": ("body", 1), "prop": ("body", 2)}

# W = hall half width, wh = wall height, th = tooth height over the wall, n = roof teeth, chim = (x0, x1 at
# the base, top y), door = (left x, width, height), win = (centre x list, centre y, half w, half h)
PROPS = {
    "rounded": {"W": 86, "wh": 62, "th": 30, "n": 3, "chim": (30, 54, -152), "door": (-74, 32, 40),
                "win": ([-18, 20, 58], -34, 11, 11)},
    "simple": {"W": 88, "wh": 62, "th": 28, "n": 3, "chim": (32, 54, -150), "door": (-76, 30, 40),
               "win": ([-20, 18, 56], -36, 11, 10)},
    "professional": {"W": 96, "wh": 56, "th": 20, "n": 4, "chim": (36, 54, -150), "door": (-82, 28, 38),
                     "win": ([-30, -2, 26, 54, 80], -36, 9, 9)},
}

SMOKE_EMIT = {"preset": "steam", "copies": 3, "distance": 1.4}


def joints(P):
    dx, dw, dh = P["door"]
    c0, c1, ct = P["chim"]
    return {"body": (0, 0), "chimney": ((c0 + c1) / 2, -P["wh"]), "door": (dx + dw / 2, -dh),
            "prop": ((c0 + c1) / 2, ct - 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = {"body": "body", "prop": "prop", "door": "door"}.get(pid)
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z, emit=SMOKE_EMIT if pid == "prop" else None)


def teeth(P):
    """(x0, x1) of each roof tooth, left to right: each rises from x0 to its peak at x1, then drops straight down."""
    tw = 2 * P["W"] / P["n"]
    return [(-P["W"] + i * tw, -P["W"] + (i + 1) * tw) for i in range(P["n"])]


def slope_y(P, x0, x1, x):
    """The roof slope's top at x on the tooth (x0, x1)."""
    return -P["wh"] - P["th"] * (x - x0) / (x1 - x0)


def puff(cx, cy, rad, n):
    """A smoke puff: an n-gon (simple: few facets) round (cx, cy)."""
    return [[round(cx + rad * math.cos(2 * math.pi * (i + 0.5) / n), 2),
             round(cy + rad * 0.86 * math.sin(2 * math.pi * (i + 0.5) / n), 2)] for i in range(n)]


def rpoly(r, pts, fill, rad=4.0, **kw):
    import _rounded
    return _rounded.rpoly(r, pts, fill, rad=rad, **kw)


def draw_rounded(r, J, P):
    W, wh, th = P["W"], P["wh"], P["th"]
    c0, c1, ct = P["chim"]
    part(r, J, "body")
    top = [[-W, 0]]
    for x0, x1 in teeth(P):
        top += [[x0, -wh], [x1, -wh - th]]
    top += [[W, 0]]
    hull = even(fillet(top, [10, 8] + [9, 9] * (P["n"] - 1) + [10, 10], n=6), 3)
    r.poly(hull, "$walls", smooth=True)
    for x0, x1 in teeth(P):
        band = [[x0 - 2, -wh + 2], [x1 + 2, -wh - th - 4], [x1 + 2, -wh - th + 9], [x0 + 12, -wh + 2]]
        r.poly(clip(hull, band), "$roof", stroke="none")
        gx0, gx1 = x0 + (x1 - x0) * 0.45, x1 - 6
        g = [[gx0, slope_y(P, x0, x1, gx0) + 13], [gx1, slope_y(P, x0, x1, gx1) + 13],
             [gx1, slope_y(P, x0, x1, gx1) + 21], [gx0, slope_y(P, x0, x1, gx0) + 21]]
        r.poly(even(fillet(g, 3), 2), "$glass", smooth=True, stroke="none")
    xs, wy, hw, hh = P["win"]
    for x in xs:
        r.rrect(x - hw, wy - hh, 2 * hw, 2 * hh, hw * 0.5, "$frame", stroke="none")
        r.rrect(x - hw + 3.5, wy - hh + 3.5, 2 * hw - 7, 2 * hh - 7, hw * 0.35, "$glass", stroke="none")
    dx, dw, dh = P["door"]
    r.rrect(dx, -dh, dw, dh, 6, "$dark", stroke="none")
    part(r, J, "chimney")
    stack = [[c0, -wh + 10], [c0 + 3, ct], [c1 - 3, ct], [c1, -wh + 10]]
    rpoly(r, stack, "$walls", rad=7)
    r.rrect(c0 + 4.5, ct + 14, c1 - c0 - 9, 8, 3, "$frame", stroke="none")
    part(r, J, "door")
    r.rrect(dx, -dh, dw, dh, 6, "$door", stroke="none")
    for k in (1, 2, 3):
        r.rrect(dx + 4, -dh + k * dh / 4 - 1.5, dw - 8, 3, 1.5, "$door.shade", stroke="none")
    part(r, J, "prop")
    cx = (c0 + c1) / 2
    for i, x in enumerate((-4, 5)):
        bx, by = cx + x, ct - 7 - i * 4
        pts = [[bx, by], [bx - 5, by - 9], [bx + 3, by - 18], [bx - 2, by - 27]]
        r.line(pts, "$smoke_edge", 8.5)
        r.line(pts, "$smoke", 5)


def draw_simple(r, J, P):
    W, wh, th = P["W"], P["wh"], P["th"]
    c0, c1, ct = P["chim"]
    part(r, J, "body")
    top = [[-W, 0]]
    for x0, x1 in teeth(P):
        top += [[x0, -wh], [x1, -wh - th]]
    top += [[W, 0]]
    rad = [2] * len(top)
    hull = fillet(top, rad, n=2)
    r.poly(hull, "$walls")
    wall = [[-W + 1, -wh + 1], [W - 1, -wh + 1], [W - 1, -1], [-W + 1, -1]]
    _, dark = shade_split(wall, [W * 0.1, 0], [W, -wh * 0.7], least=6)
    if dark:
        r.poly(dark, "$walls.shade", stroke="none")
    for x0, x1 in teeth(P):
        t = 7
        dxp = x0 + t * (x1 - x0) / th
        r.poly(clip(hull, [[x0 - 2, -wh + 1], [x1 + 2, -wh - th - 3], [x1 + 2, -wh - th + t], [dxp, -wh + 1]]),
               "$roof", stroke="none")
        gx0, gx1 = x0 + (x1 - x0) * 0.42, x1 - 5
        r.poly([[gx0, slope_y(P, x0, x1, gx0) + 11], [gx1, slope_y(P, x0, x1, gx1) + 11],
                [gx1, slope_y(P, x0, x1, gx1) + 19], [gx0, slope_y(P, x0, x1, gx0) + 19]], "$glass",
               stroke="none")
    xs, wy, hw, hh = P["win"]
    for x in xs:
        r.rrect(x - hw, wy - hh, 2 * hw, 2 * hh, 1.5, "$frame", stroke="none")
        r.rrect(x - hw + 3.5, wy - hh + 3.5, 2 * hw - 7, 2 * hh - 7, 1, "$glass", stroke="none")
        r.rrect(x - 2.25, wy - hh + 3.5, 4.5, 2 * hh - 7, 0, "$frame", stroke="none")
    dx, dw, dh = P["door"]
    r.rrect(dx, -dh, dw, dh, 1.5, "$dark", stroke="none")
    part(r, J, "chimney")
    r.poly(fillet([[c0, -wh + 8], [c0 + 4, ct], [c1 - 4, ct], [c1, -wh + 8]], 2, n=2), "$walls")
    r.poly([[c1 - 9, -wh + 8], [c1 - 6.5, ct + 1], [c1 - 4.3, ct + 1], [c1 - 0.3, -wh + 8]], "$walls.shade",
           stroke="none")
    r.poly([[c0 + 5, ct + 12], [c1 - 5, ct + 12], [c1 - 4.8, ct + 19], [c0 + 4.8, ct + 19]], "$frame",
           stroke="none")
    part(r, J, "door")
    r.rrect(dx, -dh, dw, dh, 1.5, "$door", stroke="none")
    for k in (1, 2, 3):
        r.rrect(dx + 3, -dh + k * dh / 4 - 2.25, dw - 6, 4.5, 0, "$door.shade", stroke="none")
    part(r, J, "prop")
    cx = (c0 + c1) / 2
    r.poly(puff(cx - 1, ct - 11, 7.5, 7), "$smoke", stroke="none")
    r.poly(puff(cx + 6, ct - 21, 5.5, 6), "$smoke", stroke="none")


def draw_professional(r, J, P):
    W, wh, th = P["W"], P["wh"], P["th"]
    c0, c1, ct = P["chim"]
    part(r, J, "body")
    top = [[-W, 0]]
    for x0, x1 in teeth(P):
        top += [[x0, -wh], [x1, -wh - th]]
    top += [[W, 0]]
    r.poly(top, "$walls")
    r.poly([[W - 8, -wh - th + 2], [W, -wh - th], [W, -5], [W - 8, -5]], "$walls.shade", stroke="none")
    for x0, x1 in teeth(P):
        r.poly([[x0, -wh], [x1, -wh - th], [x1, -wh - th + 5], [x0 + 5 * (x1 - x0) / th, -wh]], "$roof")
        r.poly([[x1 - 2.5, -wh - th + 5], [x1, -wh - th + 5], [x1, -wh], [x1 - 2.5, -wh]], "$walls.shade",
               stroke="none")
        gx0, gx1 = x0 + (x1 - x0) * 0.4, x1 - 5
        g = [[gx0, slope_y(P, x0, x1, gx0) + 8], [gx1, slope_y(P, x0, x1, gx1) + 8],
             [gx1, slope_y(P, x0, x1, gx1) + 13], [gx0, slope_y(P, x0, x1, gx0) + 13]]
        r.poly(g, "$glass")
    r.poly([[-W, -wh], [W - 8, -wh], [W - 8, -wh + 5], [-W, -wh + 5]], "$walls.shade", stroke="none")
    r.rrect(-W - 1, -6, 2 * W + 2, 6, 0, "$stone")
    xs, wy, hw, hh = P["win"]
    for x in xs:
        r.rrect(x - hw - 1, wy - hh - 1, 2 * hw + 2, 2 * hh + 2, 0.5, "$frame")
        r.rrect(x - hw + 1.5, wy - hh + 1.5, 2 * hw - 3, 2 * hh - 3, 0, "$glass")
        r.poly([[x - hw + 3, wy + 1], [x - 3, wy - hh + 3], [x - 0.5, wy - hh + 3], [x - hw + 3, wy + 4.5]],
               "#ffffff", stroke="none")
        r.rrect(x - hw - 2, wy + hh + 1, 2 * hw + 4, 2.5, 0.5, "$stone")
    dx, dw, dh = P["door"]
    r.rrect(dx - 2, -dh - 3, dw + 4, dh - 3, 0, "$frame")
    r.rrect(dx, -dh, dw, dh - 6, 0, "$dark", stroke="none")
    part(r, J, "chimney")
    r.poly([[c0, -wh + 6], [c0 + 3, ct], [c1 - 3, ct], [c1, -wh + 6]], "$walls")
    r.poly([[c1 - 6, -wh + 6], [c1 - 5, ct], [c1 - 3, ct], [c1, -wh + 6]], "$walls.shade", stroke="none")
    for by in (ct + 10, ct + 34):
        r.poly([[c0 + 2.6, by], [c1 - 2.6, by], [c1 - 2.4, by + 3.5], [c0 + 2.4, by + 3.5]], "$band")
    r.rrect(c0 + 1, ct - 4, c1 - c0 - 2, 5, 1, "$band")
    part(r, J, "door")
    r.rrect(dx, -dh, dw, dh - 6, 0, "$door")
    for k in range(1, 5):
        r.rrect(dx + 1, -dh + k * (dh - 6) / 5 - 1.25, dw - 2, 2.5, 0, "$door.shade", stroke="none")
    part(r, J, "prop")
    cx = (c0 + c1) / 2
    r.ellipse(cx - 1, ct - 11, 7, 5.6, "$smoke", stroke="none")
    r.ellipse(cx + 5, ct - 19, 5.2, 4.2, "$smoke", stroke="none")
    r.ellipse(cx + 2.5, ct - 13, 3.4, 2.2, "$smoke.light", stroke="none")


COLOURS = {
    "rounded": {"walls": "#e8443a", "roof": "#9aa3ad", "glass": "#bfe3ff", "frame": "#fff3dc", "dark": "#4a3a30",
                "door": "#b8c4d2", "smoke": "#f4f6fa", "smoke_edge": "#adb7c4", "line": "#5a1410"},
    "simple": {"walls": "#e8443a", "roof": "#9aa3ad", "glass": "#8fc4ff", "frame": "#fff3dc", "dark": "#4a3a30",
               "door": "#b8c4d2", "smoke": "#c9d0da", "line": "#8a2a20"},
    "professional": {"walls": "#a9483c", "roof": "#9b9ea3", "glass": "#a9cbe6", "frame": "#c4cad1",
                     "stone": "#9b9ea3", "dark": "#3b2f28", "door": "#c4cad1", "band": "#9b9ea3",
                     "smoke": "#c4cad1", "line": "#4f2019"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Factory", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("closed", {"door": {"scale_y": 1}})
    r.state("open", {"door": {"scale_y": 0.12}})
    look = {"rounded": "a soft toy hull with three rounded roof teeth, round-cornered window tiles, tube smoke",
            "simple": "a crisp cut-card hall with sharp roof teeth, one hard shade facet, faceted puffs",
            "professional": "clean clipart at real ratios: four shallow teeth with glazing, plinth, banded brick "
                            "stack with a cap, gloss on the glass"}[style]
    r.data["description"] = (f"{style.capitalize()} factory, side: brick red hall with a grey sawtooth roof and "
                             f"skylights, a tall chimney stack with smoke (rising puffs, emit steam), a grey roller "
                             f"loading door (states closed / open); large scenery; {look}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "factory"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"factory-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
