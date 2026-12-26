#!/usr/bin/env python3
"""House with garden in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, on y 0: lawn, house, tree behind its right corner, hedge with flowers) + door (hinged at
  its left edge: states closed / open), the same in every style; large scenery, no default motion;
- ``PROPS``: proportions per style (house centre / half width / wall height, eave, ridge, door, window, chimney,
  tree, hedge, lawn);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + door states.

    python scripts/dev/assets/items/house_with_garden.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/house_with_garden.py --style simple --save

Styles differ by shape language: rounded = one soft hull (walls + roof) with the faces laid on, a crown of big
overlapping circles, a hedge of round bumps; simple = straight-sided blocks, a faceted crown with a flat underside,
one hard straight-chord shade on every main shape; professional = real ratios (eaves with fascia, foundation), leaf
clumps over a forked trunk, a clipped box hedge, gloss on the glass.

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

from outis_anim import Rig, shade_split  # noqa: E402

META = dict(id="house_with_garden", name="house with garden", emoji="1F3E1", group="travel_places",
            subgroup="place-building", tags=["house", "home", "garden", "yard", "tree", "hedge", "building", "place"],
            kind="place", template="object_rigid", size_cm={"h": 900, "w": 1700}, drawn="side", main="walls",
            tier=1, aliases=["home with garden", "house and garden", "cottage with garden"])

SKELETON = {"body": (None, 0), "door": ("body", 1)}

# hx = house centre x, ww = wall half width, wh = wall height, eave = roof overhang, ridge = ridge height (y
# up), door = (left x, width, height), win = (centre x, centre y, half size), chim = (x0, x1, top y), tree =
# trunk x, crown circles [(cx, cy, r)], hedge = (x0, x1, height), lawn = (x0, x1, height)
PROPS = {
    "rounded": {"hx": -42, "ww": 50, "wh": 60, "eave": 12, "ridge": 112, "door": (-80, 24, 42),
                "win": (-20, -34, 13), "chim": (-28, -14, -114), "trunk": 62,
                "crown": [(38, -78, 26), (68, -94, 28), (84, -64, 24)], "hedge": (6, 112, 26),
                "lawn": (-108, 120, 9)},
    "simple": {"hx": -42, "ww": 52, "wh": 62, "eave": 12, "ridge": 114, "door": (-82, 24, 44),
               "win": (-20, -36, 13), "chim": (-28, -14, -114), "trunk": 64, "crown": (64, -84, 40, 34),
               "hedge": (8, 112, 24), "lawn": (-108, 120, 8)},
    "professional": {"hx": -44, "ww": 56, "wh": 66, "eave": 10, "ridge": 110, "door": (-86, 20, 44),
                     "win": (-18, -38, 12), "chim": (-26, -14, -112), "trunk": 66,
                     "crown": [(42, -82, 18), (64, -98, 20), (86, -84, 18), (54, -66, 17), (80, -64, 17)],
                     "hedge": (10, 114, 22), "lawn": (-108, 122, 6)},
}


def joints(P):
    dx, dw, dh = P["door"]
    return {"body": (0, 0), "door": (dx, -dh / 2)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def roof_y(P, x):
    """Height of the roof's top edge at x (y negative up): the eave line at the overhang, the ridge over hx."""
    half = P["ww"] + P["eave"]
    return -P["wh"] + (P["ridge"] - P["wh"]) * (abs(x - P["hx"]) / half - 1)


def rpoly(r, pts, fill, rad=4.0, **kw):
    import _rounded
    return _rounded.rpoly(r, pts, fill, rad=rad, **kw)


def facets(cx, cy, rx, ry, n, flat=None, a0=0.5):
    """An n-gon round (cx, cy); flat = cut its underside straight at that y (simple's crown)."""
    pts = [[cx + rx * math.cos(2 * math.pi * (i + a0) / n), cy + ry * math.sin(2 * math.pi * (i + a0) / n)]
           for i in range(n)]
    if flat is not None:
        pts = [[x, min(y, flat)] for x, y in pts]
        out = []
        for p in pts:
            if not out or abs(out[-1][0] - p[0]) > 0.5 or abs(out[-1][1] - p[1]) > 0.5:
                out.append(p)
        pts = out
    return [[round(x, 2), round(y, 2)] for x, y in pts]


def draw_rounded(r, J, P):
    hx, ww, wh, ev, rg = P["hx"], P["ww"], P["wh"], P["eave"], P["ridge"]
    c0, c1, ct = P["chim"]
    part(r, J, "body")
    lx0, lx1, lh = P["lawn"]
    r.rrect(lx0, -lh, lx1 - lx0, lh, lh / 2, "$leaf")
    tx = P["trunk"]
    rpoly(r, [[tx - 8, 0], [tx - 5, -56], [tx + 5, -56], [tx + 8, 0]], "$wood", rad=3)
    (ax, ay, ar), (bx, by, br), (sx, sy, sr) = P["crown"]
    r.circle(sx, sy, sr, "$leaf.shade")
    r.circle(ax, ay, ar, "$leaf").circle(bx, by, br, "$leaf")
    rpoly(r, [[c0, roof_y(P, c0) + 6], [c0, ct], [c1, ct], [c1, roof_y(P, c1) + 6]], "$roof", rad=6)
    hull = [[hx - ww, 0], [hx + ww, 0], [hx + ww, -wh + 2], [hx + ww + ev, -wh], [hx, -rg], [hx - ww - ev, -wh],
            [hx - ww, -wh + 2]]
    rpoly(r, hull, "$walls", rad=10)
    rpoly(r, [[hx - ww - ev - 1, -wh + 1], [hx, -rg - 2], [hx + ww + ev + 1, -wh + 1], [hx + ww - 2, -wh + 12],
              [hx, -rg + 26], [hx - ww + 2, -wh + 12]], "$roof", rad=9)
    rpoly(r, [[c0 + 1, ct + 5], [c1 - 1, ct + 5], [c1 - 1, ct + 11], [c0 + 1, ct + 11]], "$roof.shade", rad=2,
          stroke="none")
    x, y, s = P["win"]
    r.rrect(x - s, y - s, 2 * s, 2 * s, s * 0.55, "$frame", stroke="none")
    r.rrect(x - s + 4, y - s + 4, 2 * s - 8, 2 * s - 8, s * 0.4, "$glass", stroke="none")
    r.rrect(x - 2, y - s + 4, 4, 2 * s - 8, 2, "$frame", stroke="none")
    r.rrect(x - s + 4, y - 2, 2 * s - 8, 4, 2, "$frame", stroke="none")
    a = rg - 24
    r.circle(hx, -a, 9, "$frame", stroke="none").circle(hx, -a, 5.5, "$glass", stroke="none")
    hx0, hx1, hh = P["hedge"]
    r.rrect(hx0, -hh + 10, hx1 - hx0, hh - 10, 6, "$leaf")
    n = 4
    for i in range(n):
        cx = hx0 + 13 + i * (hx1 - hx0 - 26) / (n - 1)
        r.circle(cx, -hh + 13, 13, "$leaf")
    for fx, fy in ((hx0 + 18, -hh + 10), (hx0 + 44, -hh + 16), (hx0 + 70, -hh + 9), (hx0 + 94, -hh + 15)):
        r.circle(fx, fy, 3.6, "$flower", stroke="none")
    dx, dw, dh = P["door"]
    r.path(f"M {dx} 0 L {dx} {-dh + dw / 2} A {dw / 2} {dw / 2} 0 0 1 {dx + dw} {-dh + dw / 2} L {dx + dw} 0 Z",
           "$dark", stroke="none")
    part(r, J, "door")
    r.path(f"M {dx} 0 L {dx} {-dh + dw / 2} A {dw / 2} {dw / 2} 0 0 1 {dx + dw} {-dh + dw / 2} L {dx + dw} 0 Z",
           "$wood", stroke="none")
    r.circle(dx + dw - 7, -dh * 0.45, 3, "$frame", stroke="none")


def chord(r, pts, a, b, fill, least=6):
    _lit, dark = shade_split(pts, a, b, least=least)
    if dark:
        r.poly(dark, fill, stroke="none")


def draw_simple(r, J, P):
    hx, ww, wh, ev, rg = P["hx"], P["ww"], P["wh"], P["eave"], P["ridge"]
    c0, c1, ct = P["chim"]
    part(r, J, "body")
    lx0, lx1, lh = P["lawn"]
    r.rrect(lx0, -lh, lx1 - lx0, lh, 1, "$leaf")
    tx = P["trunk"]
    r.poly([[tx - 7, 0], [tx - 5, -60], [tx + 5, -60], [tx + 7, 0]], "$wood")
    cx, cy, rx, ry = P["crown"]
    crown = facets(cx, cy, rx, ry, 10, flat=cy + ry * 0.62)
    rpoly(r, crown, "$leaf", rad=2)
    chord(r, crown, [cx - rx, cy + ry * 0.62], [cx + rx, cy - ry * 0.3], "$leaf.shade")
    rpoly(r, [[c0, roof_y(P, c0) + 6], [c0, ct], [c1, ct], [c1, roof_y(P, c1) + 6]], "$roof", rad=2)
    r.poly([[c0 + 8, roof_y(P, c0 + 8) + 2], [c0 + 8, ct + 3], [c1, ct + 3], [c1, roof_y(P, c1) + 2]],
           "$roof.shade", stroke="none")
    walls = [[hx - ww, -wh - 2], [hx + ww, -wh - 2], [hx + ww, 0], [hx - ww, 0]]
    rpoly(r, walls, "$walls", rad=3)
    r.poly([[hx + ww * 0.1, 0], [hx + ww, -wh * 0.62], [hx + ww, 0]], "$walls.shade", stroke="none")
    roof = [[hx - ww - ev, -wh + 4], [hx, -rg], [hx + ww + ev, -wh + 4], [hx + ww + ev - 4, -wh + 10],
            [hx - ww - ev + 4, -wh + 10]]
    rpoly(r, roof, "$roof", rad=3)
    t = 0.55
    r.poly([[hx + ww * 0.25, -wh + 10], [hx + ww + ev - 4, -wh + 10], [hx + ww + ev, -wh + 4],
            [hx + (ww + ev) * t, -wh + 4 - (rg - wh + 4) * (1 - t)]], "$roof.shade", stroke="none")
    x, y, s = P["win"]
    r.rrect(x - s, y - s, 2 * s, 2 * s, 2, "$frame", stroke="none")
    r.rrect(x - s + 4, y - s + 4, 2 * s - 8, 2 * s - 8, 1, "$glass", stroke="none")
    r.rrect(x - 3, y - s + 4, 6, 2 * s - 8, 0, "$frame", stroke="none")
    r.rrect(x - s + 4, y - 3, 2 * s - 8, 6, 0, "$frame", stroke="none")
    a = rg - 24
    r.poly([[hx, -a - 10], [hx + 8, -a - 4], [hx + 8, -a + 6], [hx - 8, -a + 6], [hx - 8, -a - 4]], "$frame",
           stroke="none")
    r.poly([[hx, -a - 6], [hx + 4.5, -a - 2.5], [hx + 4.5, -a + 2.5], [hx - 4.5, -a + 2.5], [hx - 4.5, -a - 2.5]],
           "$glass", stroke="none")
    hx0, hx1, hh = P["hedge"]
    hedge = [[hx0, 0], [hx0, -hh + 6], [hx0 + 6, -hh], [hx1 - 6, -hh], [hx1, -hh + 6], [hx1, 0]]
    rpoly(r, hedge, "$leaf", rad=2)
    chord(r, hedge, [hx0 + (hx1 - hx0) * 0.35, 0], [hx1, -hh * 0.75], "$leaf.shade")
    for i, (fx, fy) in enumerate(((hx0 + 14, -hh + 7), (hx0 + 38, -hh + 13), (hx0 + 62, -hh + 6),
                                  (hx0 + 86, -hh + 12))):
        r.poly([[fx, fy - 4], [fx + 4, fy], [fx, fy + 4], [fx - 4, fy]], "$flower", stroke="none")
    dx, dw, dh = P["door"]
    r.rrect(dx, -dh, dw, dh, 2, "$dark", stroke="none")
    part(r, J, "door")
    r.rrect(dx, -dh, dw, dh, 2, "$wood", stroke="none")
    r.poly([[dx + dw * 0.35, 0], [dx + dw, -dh * 0.5], [dx + dw, 0]], "$wood.shade", stroke="none")
    r.rrect(dx + dw - 8, -dh * 0.5 - 2, 4, 4, 0.5, "$frame", stroke="none")


def clumps(r, circles):
    """Leaf clumps top first: each an outlined shade disc under its lit face (stroke none, nudged up-left)."""
    for cx, cy, rad in sorted(circles, key=lambda c: c[1]):
        r.circle(cx, cy, rad, "$leaf.shade")
        r.circle(cx - rad * 0.12, cy - rad * 0.14, rad * 0.84, "$leaf", stroke="none")


def draw_professional(r, J, P):
    hx, ww, wh, ev, rg = P["hx"], P["ww"], P["wh"], P["eave"], P["ridge"]
    c0, c1, ct = P["chim"]
    part(r, J, "body")
    lx0, lx1, lh = P["lawn"]
    r.rrect(lx0, -lh, lx1 - lx0, lh, 1, "$leaf")
    r.rrect(lx0 + 1, -3, lx1 - lx0 - 2, 3, 0, "$leaf.shade", stroke="none")
    tx = P["trunk"]
    r.poly([[tx - 6, 0], [tx - 4, -40], [tx - 16, -66], [tx - 12, -68], [tx, -50], [tx + 12, -70], [tx + 16, -67],
            [tx + 4, -40], [tx + 6, 0]], "$wood", smooth=False)
    r.poly([[tx + 1, -40], [tx + 4, -40], [tx + 6, -1], [tx + 2, -1]], "$wood.shade", stroke="none")
    xs = [c[0] for c in P["crown"]]
    ys = [c[1] for c in P["crown"]]
    r.circle(sum(xs) / len(xs), sum(ys) / len(ys), 16, "$leaf.shade")
    clumps(r, P["crown"])
    gx, gy, gr = sorted(P["crown"], key=lambda c: c[1])[0]
    r.ellipse(gx - gr * 0.3, gy - gr * 0.42, gr * 0.36, gr * 0.12, "$leaf.light", rotate=-28, stroke="none")
    r.poly([[c0, roof_y(P, c0) + 6], [c0, ct], [c1, ct], [c1, roof_y(P, c1) + 6]], "$roof")
    r.poly([[c1 - 4, roof_y(P, c1) + 4], [c1 - 4, ct], [c1, ct], [c1, roof_y(P, c1) + 4]], "$roof.shade",
           stroke="none")
    r.rrect(c0 - 2, ct - 4, c1 - c0 + 4, 5, 1, "$stone")
    r.rrect(hx - ww, -wh, 2 * ww, wh, 0, "$walls")
    r.poly([[hx + ww - 8, -wh], [hx + ww, -wh], [hx + ww, -6], [hx + ww - 8, -6]], "$walls.shade", stroke="none")
    r.poly([[hx - ww, -wh], [hx + ww, -wh], [hx + ww, -wh + 7], [hx - ww, -wh + 7]], "$walls.shade", stroke="none")
    r.rrect(hx - ww - 2, -6, 2 * ww + 4, 6, 0, "$stone")
    r.poly([[hx - ww - ev, -wh + 3], [hx, -rg], [hx + ww + ev, -wh + 3]], "$roof")
    r.poly([[hx + ww * 0.2, -wh + 3], [hx, -rg + 1], [hx + ww + ev - 1, -wh + 3]], "$roof.shade", stroke="none")
    r.poly([[hx - ww - ev + 6, -wh + 2], [hx - 2, -rg + 6], [hx - 8, -rg + 13], [hx - ww - ev + 20, -wh + 2]],
           "$roof.light", stroke="none")
    r.poly([[hx - ww - ev, -wh + 3], [hx + ww + ev, -wh + 3], [hx + ww + ev, -wh + 7], [hx - ww - ev, -wh + 7]],
           "$frame")
    x, y, s = P["win"]
    r.rrect(x - s - 1, y - s - 1, 2 * s + 2, 2 * s + 2, 1, "$frame")
    r.rrect(x - s + 2, y - s + 2, 2 * s - 4, 2 * s - 4, 0, "$glass")
    r.poly([[x - s + 2, y - s + 2], [x + s - 2, y - s + 2], [x + s - 2, y - s + 6], [x - s + 2, y - s + 6]],
           "$glass.shade", stroke="none")
    r.rrect(x - 1.5, y - s + 2, 3, 2 * s - 4, 0, "$frame", stroke="none")
    r.rrect(x - s + 2, y - 1.5, 2 * s - 4, 3, 0, "$frame", stroke="none")
    r.poly([[x - s + 4, y - 4], [x - 6.5, y - s + 7], [x - 4, y - s + 7], [x - s + 4, y - 1.5]], "#ffffff",
           stroke="none")
    r.rrect(x - s - 3, y + s, 2 * s + 6, 3, 0.5, "$frame")
    a = rg - 26
    r.circle(hx, -a, 7, "$frame").circle(hx, -a, 4.5, "$glass")
    hx0, hx1, hh = P["hedge"]
    r.rrect(hx0, -hh, hx1 - hx0, hh, 4, "$leaf")
    r.rrect(hx0 + 1, -6, hx1 - hx0 - 2, 5, 0, "$leaf.shade", stroke="none")
    r.rrect(hx0 + 4, -hh + 2, (hx1 - hx0) * 0.5, 3, 1.4, "$leaf.light", stroke="none")
    for fx, fy in ((hx0 + 12, -hh + 7), (hx0 + 30, -hh + 12), (hx0 + 50, -hh + 6), (hx0 + 70, -hh + 11),
                   (hx0 + 90, -hh + 7)):
        r.circle(fx, fy, 2.4, "$flower", stroke="none")
    dx, dw, dh = P["door"]
    r.rrect(dx - 2, -dh - 3, dw + 4, dh - 3, 0, "$frame")
    r.rrect(dx, -dh, dw, dh - 6, 0, "$dark", stroke="none")
    r.rrect(dx - 5, -6, dw + 10, 4, 0.5, "$stone")
    part(r, J, "door")
    r.rrect(dx, -dh, dw, dh - 6, 0, "$wood")
    for py, ph in ((-dh + 4, 15), (-dh + 23, 13)):
        r.rrect(dx + 3.5, py, dw - 7, ph, 1, "$wood.shade", stroke="none")
    r.circle(dx + dw - 4, -dh * 0.5 + 2, 1.6, "$frame", stroke="none")


COLOURS = {
    "rounded": {"walls": "#ffd23f", "roof": "#e8443a", "wood": "#c98a4b", "glass": "#bfe3ff", "frame": "#fff3dc",
                "dark": "#4a3a30", "leaf": "#5cc46a", "flower": "#ff8fa3",
                "line": "#5a3a10"},
    "simple": {"walls": "#ffd23f", "roof": "#e8443a", "wood": "#c98a4b", "glass": "#8fc4ff", "frame": "#fff3dc",
               "dark": "#4a3a30", "leaf": "#5cc46a", "flower": "#ff8fa3",
               "line": "#8a6510"},
    "professional": {"walls": "#e2b843", "roof": "#c94a3f", "wood": "#975f3c",
                     "glass": "#a9cbe6", "frame": "#f8efdc", "stone": "#9b9ea3", "dark": "#3b2f28",
                     "leaf": "#4e9a58", "flower": "#e07a92",
                     "line": "#5a4a1b"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("House with garden", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("closed", {"door": {"scale_x": 1}})
    r.state("open", {"door": {"scale_x": 0.15}})
    look = {"rounded": "a soft rounded hull, a crown of round lobes, a hedge of round bumps",
            "simple": "straight-sided blocks, a faceted crown, one hard shade facet per shape",
            "professional": "clean clipart at real ratios, eaves with fascia, leaf clumps, box hedge, gloss on the "
                            "glass"}[style]
    r.data["description"] = (f"{style.capitalize()} house with garden, front: yellow house with a red gabled roof and "
                             f"chimney, brown door (states closed / open), a leafy tree behind its right corner, a "
                             f"green hedge with pink flowers on a strip of lawn; large scenery (backdrop or "
                             f"far-plane piece); {look}.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "house_with_garden"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"house_with_garden-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
