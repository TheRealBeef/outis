#!/usr/bin/env python3
"""House in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) + door (hinged at its left edge: states closed / open) + prop (chimney smoke,
  sways), the same in every style;
- ``PROPS``: proportions per style (wall half width / height, eave overhang, ridge height, door, windows);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + door states.

    python scripts/dev/assets/items/house.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/house.py --style simple --save

Styles differ by shape language: rounded = one soft rounded hull (walls + roof) with the faces laid on, round
window, arched door, tube smoke; simple = straight-sided blocks with small corners, one hard straight-chord shade
on the wall and the roof, tapered smoke wisps; professional = real ratios (lower roof pitch, eaves with fascia,
foundation), under-eave shade, gloss streaks on the glass, panelled door.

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

from outis_anim import Rig  # noqa: E402

META = dict(id="house", name="house", emoji="1F3E0", group="travel_places", subgroup="place-building",
            tags=["house", "home", "building", "cottage", "place"], kind="place", template="object_rigid",
            size_cm={"h": 900, "w": 880}, drawn="side", main="walls", tier=1, aliases=["home", "cottage"])

SKELETON = {"body": (None, 0), "door": ("body", 1), "prop": ("body", 2)}

# ww = wall half width, wh = wall height, eave = roof overhang past the wall, ridge = ridge height (y up),
# door = (left x, width, height), win = window centre x list + (centre y, half size), chim = (x0, x1, top y)
PROPS = {
    "rounded": {"ww": 66, "wh": 74, "eave": 16, "ridge": 140, "door": (-48, 30, 50), "win": ([26], -40, 17),
                "chim": (34, 54, -142)},
    "simple": {"ww": 68, "wh": 76, "eave": 14, "ridge": 140, "door": (-50, 28, 50), "win": ([24], -42, 17),
               "chim": (36, 54, -140)},
    "professional": {"ww": 74, "wh": 82, "eave": 12, "ridge": 134, "door": (-54, 24, 50), "win": ([5, 47], -44, 14),
                     "chim": (40, 54, -138)},
}


def joints(P):
    x0 = P["door"][0]
    c0, c1, ct = P["chim"]
    return {"body": (0, 0), "door": (x0, -P["door"][2] / 2), "prop": ((c0 + c1) / 2, ct - 2)}


SMOKE_EMIT = {"preset": "steam", "copies": 3, "distance": 1.4}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="prop" if pid == "prop" else pid, z=z,
                  emit=SMOKE_EMIT if pid == "prop" else None)


def puff(cx, cy, rad, n):
    """A smoke puff: an n-gon (simple: few facets) round (cx, cy)."""
    return [[round(cx + rad * math.cos(2 * math.pi * (i + 0.5) / n), 2),
             round(cy + rad * 0.86 * math.sin(2 * math.pi * (i + 0.5) / n), 2)] for i in range(n)]


def roof_y(P, x):
    """Height of the roof's top edge at x (y negative up): the eave line at the overhang, the ridge in the middle."""
    half = P["ww"] + P["eave"]
    return -P["wh"] + (P["ridge"] - P["wh"]) * (abs(x) / half - 1)


def rpoly(r, pts, fill, rad=4.0, **kw):
    import _rounded
    return _rounded.rpoly(r, pts, fill, rad=rad, **kw)


def draw_rounded(r, J, P):
    ww, wh, ev, rg = P["ww"], P["wh"], P["eave"], P["ridge"]
    c0, c1, ct = P["chim"]
    part(r, J, "body")
    rpoly(r, [[c0, roof_y(P, c0) + 6], [c0, ct], [c1, ct], [c1, roof_y(P, c1) + 6]], "$roof", rad=6)
    hull = [[-ww, 0], [ww, 0], [ww, -wh + 2], [ww + ev, -wh], [0, -rg], [-ww - ev, -wh], [-ww, -wh + 2]]
    rpoly(r, hull, "$walls", rad=10)
    rpoly(r, [[-ww - ev - 1, -wh + 1], [0, -rg - 2], [ww + ev + 1, -wh + 1], [ww - 2, -wh + 12],
              [0, -rg + 26], [-ww + 2, -wh + 12]], "$roof", rad=9, stroke="none")
    rpoly(r, [[c0 - 2, ct + 1], [c1 + 2, ct + 1], [c1 + 2, ct + 8], [c0 - 2, ct + 8]], "$roof.shade", rad=3,
          stroke="none")
    for x in P["win"][0]:
        y, s = P["win"][1], P["win"][2]
        r.rrect(x - s, y - s, 2 * s, 2 * s, s * 0.55, "$frame", stroke="none")
        r.rrect(x - s + 4, y - s + 4, 2 * s - 8, 2 * s - 8, s * 0.4, "$glass", stroke="none")
        r.rrect(x - 2, y - s + 4, 4, 2 * s - 8, 2, "$frame", stroke="none")
        r.rrect(x - s + 4, y - 2, 2 * s - 8, 4, 2, "$frame", stroke="none")
    ell = P["ridge"] - 24
    r.circle(0, -ell, 9, "$frame", stroke="none").circle(0, -ell, 5.5, "$glass", stroke="none")
    dx, dw, dh = P["door"]
    r.path(f"M {dx} 0 L {dx} {-dh + dw / 2} A {dw / 2} {dw / 2} 0 0 1 {dx + dw} {-dh + dw / 2} L {dx + dw} 0 Z",
           "$dark", stroke="none")
    part(r, J, "door")
    r.path(f"M {dx} 0 L {dx} {-dh + dw / 2} A {dw / 2} {dw / 2} 0 0 1 {dx + dw} {-dh + dw / 2} L {dx + dw} 0 Z",
           "$door", stroke="none")
    r.circle(dx + dw - 7, -dh * 0.45, 3, "$frame", stroke="none")
    part(r, J, "prop")
    for i, x in enumerate((-6, 4)):
        bx, by = (c0 + c1) / 2 + x * 0.6, ct - 6 - i * 4
        pts = [[bx, by], [bx - 5, by - 9], [bx + 3, by - 18], [bx - 2, by - 27]]
        r.line(pts, "$smoke_edge", 8.5)
        r.line(pts, "$smoke", 5)


def draw_simple(r, J, P):
    ww, wh, ev, rg = P["ww"], P["wh"], P["eave"], P["ridge"]
    c0, c1, ct = P["chim"]
    part(r, J, "body")
    rpoly(r, [[c0, roof_y(P, c0) + 6], [c0, ct], [c1, ct], [c1, roof_y(P, c1) + 6]], "$roof", rad=2)
    r.poly([[c0, roof_y(P, c0) + 2], [c0 + 6, ct + 6], [c1, ct + 6], [c1, roof_y(P, c1) + 2]], "$roof.shade",
           stroke="none")
    rpoly(r, [[-ww, -wh - 2], [ww, -wh - 2], [ww, 0], [-ww, 0]], "$walls", rad=3)
    r.poly([[ww * 0.15, 0], [ww, -wh * 0.62], [ww, 0]], "$walls.shade", stroke="none")
    roof = [[-ww - ev, -wh + 4], [0, -rg], [ww + ev, -wh + 4], [ww + ev - 4, -wh + 10], [-ww - ev + 4, -wh + 10]]
    rpoly(r, roof, "$roof", rad=3)
    t = 0.55
    r.poly([[ww * 0.25, -wh + 10], [ww + ev - 4, -wh + 10], [ww + ev, -wh + 4],
            [(ww + ev) * t, -wh + 4 - (rg - wh + 4) * (1 - t)]], "$roof.shade", stroke="none")
    for x in P["win"][0]:
        y, s = P["win"][1], P["win"][2]
        r.rrect(x - s, y - s, 2 * s, 2 * s, 2, "$frame", stroke="none")
        r.rrect(x - s + 4, y - s + 4, 2 * s - 8, 2 * s - 8, 1, "$glass", stroke="none")
        r.rrect(x - 2.25, y - s + 4, 4.5, 2 * s - 8, 0, "$frame", stroke="none")
        r.rrect(x - s + 4, y - 2.25, 2 * s - 8, 4.5, 0, "$frame", stroke="none")
    a = P["ridge"] - 24
    r.poly([[0, -a - 10], [8, -a - 4], [8, -a + 6], [-8, -a + 6], [-8, -a - 4]], "$frame", stroke="none")
    r.poly([[0, -a - 6], [4.5, -a - 2.5], [4.5, -a + 2.5], [-4.5, -a + 2.5], [-4.5, -a - 2.5]], "$glass",
           stroke="none")
    dx, dw, dh = P["door"]
    r.rrect(dx, -dh, dw, dh, 2, "$dark", stroke="none")
    part(r, J, "door")
    r.rrect(dx, -dh, dw, dh, 2, "$door", stroke="none")
    r.poly([[dx + dw * 0.35, 0], [dx + dw, -dh * 0.5], [dx + dw, 0]], "$door.shade", stroke="none")
    r.rrect(dx + dw - 8, -dh * 0.5 - 2, 4, 4, 0.5, "$frame", stroke="none")
    part(r, J, "prop")
    cx = (c0 + c1) / 2
    r.poly(puff(cx - 1, ct - 11, 7.5, 7), "$smoke", stroke="none")
    r.poly(puff(cx + 6, ct - 21, 5.5, 6), "$smoke", stroke="none")


def draw_professional(r, J, P):
    ww, wh, ev, rg = P["ww"], P["wh"], P["eave"], P["ridge"]
    c0, c1, ct = P["chim"]
    part(r, J, "body")
    r.poly([[c0, roof_y(P, c0) + 6], [c0, ct], [c1, ct], [c1, roof_y(P, c1) + 6]], "$brick")
    r.poly([[c1 - 4, roof_y(P, c1) + 4], [c1 - 4, ct], [c1, ct], [c1, roof_y(P, c1) + 4]], "$brick.shade",
           stroke="none")
    r.rrect(c0 - 2, ct - 4, c1 - c0 + 4, 5, 1, "$stone")
    r.rrect(-ww, -wh, 2 * ww, wh, 0, "$walls")
    r.poly([[ww - 9, -wh], [ww, -wh], [ww, -6], [ww - 9, -6]], "$walls.shade", stroke="none")
    r.poly([[-ww, -wh], [ww, -wh], [ww, -wh + 8], [-ww, -wh + 8]], "$walls.shade", stroke="none")
    r.rrect(-ww - 2, -6, 2 * ww + 4, 6, 0, "$stone")
    roof = [[-ww - ev, -wh + 3], [0, -rg], [ww + ev, -wh + 3]]
    r.poly(roof, "$roof")
    r.poly([[ww * 0.2, -wh + 3], [0, -rg + 1], [ww + ev - 1, -wh + 3]], "$roof.shade", stroke="none")
    r.poly([[-ww - ev + 6, -wh + 2], [-2, -rg + 6], [-8, -rg + 13], [-ww - ev + 20, -wh + 2]], "$roof.light",
           stroke="none")
    r.poly([[-ww - ev, -wh + 3], [ww + ev, -wh + 3], [ww + ev, -wh + 7], [-ww - ev, -wh + 7]], "$frame")
    for x in P["win"][0]:
        y, s = P["win"][1], P["win"][2]
        r.rrect(x - s - 1, y - s - 1, 2 * s + 2, 2 * s + 2, 1, "$frame")
        r.rrect(x - s + 2, y - s + 2, 2 * s - 4, 2 * s - 4, 0, "$glass")
        r.poly([[x - s + 2, y - s + 2], [x + s - 2, y - s + 2], [x + s - 2, y - s + 6], [x - s + 2, y - s + 6]],
               "$glass.shade", stroke="none")
        r.rrect(x - 1.25, y - s + 2, 2.5, 2 * s - 4, 0, "$frame", stroke="none")
        r.rrect(x - s + 2, y - 1.25, 2 * s - 4, 2.5, 0, "$frame", stroke="none")
        r.poly([[x - s + 4, y - 4], [x - 6.5, y - s + 7], [x - 4, y - s + 7], [x - s + 4, y - 1.5]], "#ffffff",
               stroke="none")
        r.rrect(x - s - 3, y + s, 2 * s + 6, 3, 0.5, "$frame")
    a = P["ridge"] - 26
    r.circle(0, -a, 7, "$frame").circle(0, -a, 4.5, "$glass")
    dx, dw, dh = P["door"]
    r.rrect(dx - 2, -dh - 3, dw + 4, dh - 3, 0, "$frame")
    r.rrect(dx, -dh, dw, dh - 6, 0, "$dark", stroke="none")
    r.rrect(dx - 6, -6, dw + 12, 4, 0.5, "$stone")
    part(r, J, "door")
    r.rrect(dx, -dh, dw, dh - 6, 0, "$door")
    for py, ph in ((-dh + 4, 16), (-dh + 24, 16)):
        r.rrect(dx + 4, py, dw - 8, ph, 1, "$door.shade", stroke="none")
    r.circle(dx + dw - 5, -dh * 0.5 + 2, 1.8, "$knob", stroke="none")
    part(r, J, "prop")
    cx = (c0 + c1) / 2
    r.ellipse(cx - 1, ct - 11, 7, 5.6, "$smoke", stroke="none")
    r.ellipse(cx + 5, ct - 19, 5.2, 4.2, "$smoke", stroke="none")
    r.ellipse(cx + 2.5, ct - 13, 3.4, 2.2, "$smoke.light", stroke="none")


COLOURS = {
    "rounded": {"walls": "#ffd23f", "roof": "#e8443a", "door": "#c98a4b", "glass": "#bfe3ff", "frame": "#fff3dc",
                "dark": "#4a3a30", "smoke": "#f4f6fa", "smoke_edge": "#adb7c4", "line": "#5a3a10"},
    "simple": {"walls": "#ffd23f", "roof": "#e8443a", "door": "#c98a4b", "glass": "#8fc4ff", "frame": "#fff3dc",
               "dark": "#4a3a30", "smoke": "#c9d0da", "line": "#8a6510"},
    "professional": {"walls": "#e2b843", "roof": "#c94a3f", "brick": "#a9483c", "door": "#975f3c",
                     "glass": "#a9cbe6", "frame": "#f8efdc", "stone": "#9b9ea3", "dark": "#3b2f28",
                     "knob": "#e2b843", "smoke": "#c4cad1", "line": "#5a4a1b"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("House", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("closed", {"door": {"scale_x": 1}})
    r.state("open", {"door": {"scale_x": 0.15}})
    look = {"rounded": "a soft rounded hull, round attic window, arched door",
            "simple": "straight-sided blocks, one hard shade facet", "professional": "clean clipart at real ratios, "
            "eaves with fascia, foundation, gloss on the glass"}[style]
    r.data["description"] = (f"{style.capitalize()} house, front: yellow walls, red gabled roof, chimney with smoke "
                             f"(rising puffs, emit steam), brown door (states closed / open); {look}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23e", "house"),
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
        sheet.save(os.path.join(a.out, f"house-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
