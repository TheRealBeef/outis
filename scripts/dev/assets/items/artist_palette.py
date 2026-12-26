#!/usr/bin/env python3
""""artist palette" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the kidney-shaped wooden board with its thumb hole), paint (the dabs of paint round
  the rim: its own part so the "clean" state empties it), prop (the paintbrush lying across the board, pivot at
  its handle end: the sway clip rocks the bristles) and grip (drawing-less, in the thumb hole: where a hand holds
  it), the same in every style;
- ``PROPS``: per style the board radii, notch depth, thumb-hole size, dab size and brush thickness;
- ``draw_<style>(r, P, G)``: that style's own construction on the shared board geometry ``G`` (centre, notch,
  dab spots, brush line);
- ``build(style)``: skeleton + drawing + ground + metadata + states (paint / clean) + wear hint.

    python scripts/dev/assets/items/artist_palette.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/artist_palette.py --style simple --save

Seen face-on (a flat thing shows its face: drawn front): a tan wooden palette with a notch and a thumb hole on
the left, five paint dabs (white, yellow, red, blue, green) round the top and right rim and a brush lying across
from the lower right, its blue-tipped bristles near the middle. Rounded = one soft chunky kidney hull, round
dabs, a chunky capsule brush, one soft crescent on the lower right; simple = a faceted cut-card board, hexagon
dabs and hole, a straight-chord shade; professional = a real-ratio palette with an underside shade, a light
streak, glossy dollops and a tapered brush with a silver ferrule.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, crescent, ellipse_points, even, fillet, shade_split, soft, split_pieces  # noqa: E402

META = dict(id="artist_palette", name="artist palette", emoji="1F3A8", group="activities",
            subgroup="arts & crafts",
            tags=["artist palette", "palette", "paint", "painting", "art", "artist", "brush", "paintbrush",
                  "colours", "craft", "creative"],
            kind="object", template="object_rigid", drawn="front", main="wood", tier=1,
            aliases=["paint palette", "painter's palette"])

SKELETON = {"body": (None, 0, "body"), "paint": ("body", 1, None), "prop": ("body", 2, "prop"),
            "grip": ("body", 3, None)}

REAL_W = 40.0
CY = -80.0

PROPS = {
    "rounded": {"rx": 94, "ry": 74, "notch": 0.30, "nw": 0.34, "hole": 13, "dab": 15, "k_dab": 0.66, "bw": 7.5},
    "simple": {"rx": 96, "ry": 72, "notch": 0.28, "nw": 0.32, "hole": 11, "dab": 13.5, "k_dab": 0.68, "bw": 6.5},
    "professional": {"rx": 98, "ry": 72, "notch": 0.26, "nw": 0.30, "hole": 10, "dab": 12, "k_dab": 0.7,
                     "bw": 4.5},
}
NOTCH = 160.0
DABS = (("white", 212), ("yellow", 254), ("red", 296), ("blue", 338), ("green", 22))


class Geo:
    """The board shared by every style: outline radius by angle, the hole and dab spots, the brush line."""

    def __init__(self, P):
        self.P = P
        self.cx, self.cy = 0.0, CY

    def k(self, deg):
        """Radius share at angle ``deg``: an ellipse with a soft notch, a touch wider at the right."""
        P = self.P
        d = (deg - NOTCH + 180) % 360 - 180
        return (1 - P["notch"] * math.exp(-(math.radians(d) / P["nw"]) ** 2)) * (1 + 0.05 * math.cos(math.radians(deg)))

    def at(self, deg, share=1.0):
        a = math.radians(deg)
        k = self.k(deg) * share
        return (round(self.cx + self.P["rx"] * k * math.cos(a), 2), round(self.cy + self.P["ry"] * k * math.sin(a), 2))

    def outline(self, n=96):
        return [self.at(360 * i / n) for i in range(n)]

    def hole(self):
        """Thumb-hole centre: inside the notch."""
        a = math.radians(NOTCH)
        k = 1 - self.P["notch"] - 0.24
        return (round(self.cx + self.P["rx"] * k * math.cos(a), 2), round(self.cy + self.P["ry"] * k * math.sin(a), 2))

    def dabs(self):
        return [(slot, self.at(deg, self.P["k_dab"])) for slot, deg in DABS]

    def brush(self):
        """(end, tip): the handle end past the rim at the lower right, the bristle tip near the middle."""
        P = self.P
        end = (self.cx + P["rx"] * 0.98, self.cy + P["ry"] * 0.92)
        tip = (self.cx - P["rx"] * 0.12, self.cy - P["ry"] * 0.02)
        return end, tip


def along(end, tip, pts):
    """Brush-local (u from the handle end towards the tip, share of the length; v across, px) -> rig px."""
    dx, dy = tip[0] - end[0], tip[1] - end[1]
    L = math.hypot(dx, dy)
    ux, uy = dx / L, dy / L
    return [[round(end[0] + ux * u * L - uy * v, 2), round(end[1] + uy * u * L + ux * v, 2)] for u, v in pts]


def part(r, pid, at):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(at), parent=parent, std=std, z=z)


def hexagon(cx, cy, rad, n=6, rot=0.0):
    return [(round(cx + rad * math.cos(math.radians(rot + 360 * i / n)), 2),
             round(cy + rad * math.sin(math.radians(rot + 360 * i / n)), 2)) for i in range(n)]


def blob(cx, cy, rad, seed, n=7):
    """A soft paint dab: a circle pushed out into a few lobes (smooth poly points)."""
    pts = []
    for i in range(32):
        a = 2 * math.pi * i / 32
        k = 1 + 0.12 * math.sin(n * a / 2 + seed) + 0.06 * math.cos(3 * a + seed * 2)
        pts.append((round(cx + rad * k * math.cos(a), 2), round(cy + rad * 0.9 * k * math.sin(a), 2)))
    return pts


def draw_rounded(r, P, G):
    part(r, "body", (G.cx, G.cy))
    hx, hy = G.hole()
    r.poly(even(G.outline(), 4), "$wood", smooth=True, holes=[ellipse_points(hx, hy, P["hole"], P["hole"], 32)])
    r.poly(crescent(G.cx + 2, G.cy + 2, P["rx"] * 0.86, P["ry"] * 0.84, -5, 110, 15), "$wood.shade",
           smooth=True, stroke="none")
    part(r, "paint", (G.cx, G.cy))
    for i, (slot, (x, y)) in enumerate(G.dabs()):
        r.poly(blob(x, y, P["dab"], i * 1.7), f"$paint_{slot}", smooth=True, stroke="none")
    end, tip = G.brush()
    part(r, "prop", end)
    a, b = along(end, tip, [(0.03, 0), (0.62, 0)])
    r.capsule(a, b, P["bw"], P["bw"] * 0.75, "$handle")
    f0, f1 = along(end, tip, [(0.6, 0), (0.74, 0)])
    r.capsule(f0, f1, P["bw"] * 0.95, P["bw"] * 0.95, "$metal")
    r.poly(even(along(end, tip, [(0.72, -P["bw"] * 1.05), (0.84, -P["bw"] * 1.2), (0.96, -P["bw"] * 0.6),
                                 (1.02, 0), (0.96, P["bw"] * 0.6), (0.84, P["bw"] * 1.2), (0.72, P["bw"] * 1.05)]),
                3), "$paint_blue", smooth=True)


def draw_simple(r, P, G):
    part(r, "body", (G.cx, G.cy))
    hx, hy = G.hole()
    board = fillet(G.outline(14), 3, 2)
    r.poly(board, "$wood", holes=[hexagon(hx, hy, P["hole"], 6, 30)])
    _, dark = shade_split(board, (G.cx - P["rx"] * 0.2, G.cy + P["ry"] * 1.2), (G.cx + P["rx"] * 1.2,
                                                                                G.cy - P["ry"] * 0.15), least=6)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$wood.shade", stroke="none")
    part(r, "paint", (G.cx, G.cy))
    for i, (slot, (x, y)) in enumerate(G.dabs()):
        r.poly(hexagon(x, y, P["dab"], 6, 15 * i), f"$paint_{slot}", stroke="none")
    end, tip = G.brush()
    part(r, "prop", end)
    w = P["bw"]
    r.poly(fillet(along(end, tip, [(0.02, -w), (0.62, -w * 0.72), (0.62, w * 0.72), (0.02, w)]), 2, 2),
           "$handle")
    r.poly(along(end, tip, [(0.6, -w * 0.95), (0.74, -w * 0.95), (0.74, w * 0.95), (0.6, w * 0.95)]), "$metal")
    r.poly(along(end, tip, [(0.73, -w * 1.1), (0.86, -w * 1.15), (1.02, 0), (0.86, w * 1.15), (0.73, w * 1.1)]),
           "$paint_blue")


def draw_professional(r, P, G):
    part(r, "body", (G.cx, G.cy))
    hx, hy = G.hole()
    board = even(G.outline(), 3)
    r.poly(board, "$wood", smooth=True, holes=[ellipse_points(hx, hy, P["hole"], P["hole"] * 0.92, 32)])
    r.poly(crescent(G.cx, G.cy, P["rx"] * 0.98, P["ry"] * 0.97, 0, 112, 9), "$wood.shade", smooth=True,
           stroke="none")
    r.poly(crescent(G.cx, G.cy, P["rx"] * 0.82, P["ry"] * 0.8, 205, 250, 4), "$wood.light", smooth=True,
           stroke="none")
    part(r, "paint", (G.cx, G.cy))
    for i, (slot, (x, y)) in enumerate(G.dabs()):
        r.poly(blob(x, y, P["dab"], i * 1.7), f"$paint_{slot}", smooth=True)
        r.poly(crescent(x, y, P["dab"] * 0.62, P["dab"] * 0.5, 200, 260, 2.2), "#ffffff", stroke="none")
    end, tip = G.brush()
    part(r, "prop", end)
    w = P["bw"]
    r.poly(even(soft(along(end, tip, [(0.0, -w * 0.8), (0.03, -w), (0.62, -w * 0.62), (0.62, w * 0.62),
                                      (0.03, w), (0.0, w * 0.8)]), 2, 20), 2), "$handle", smooth=True)
    r.poly(along(end, tip, [(0.6, -w * 0.85), (0.73, -w * 0.9), (0.73, w * 0.9), (0.6, w * 0.85)]), "$metal")
    r.poly(along(end, tip, [(0.6, w * 0.3), (0.73, w * 0.35), (0.73, w * 0.9), (0.6, w * 0.85)]), "$metal.shade",
           stroke="none")
    r.poly(even(along(end, tip, [(0.72, -w * 1.0), (0.82, -w * 1.15), (0.86, -w * 1.1), (0.86, w * 1.1),
                                 (0.82, w * 1.15), (0.72, w * 1.0)]), 2), "$bristle", smooth=True)
    r.poly(even(along(end, tip, [(0.85, -w * 1.1), (0.95, -w * 0.7), (1.02, 0), (0.95, w * 0.7),
                                 (0.85, w * 1.1)]), 2), "$paint_blue", smooth=True)


COLOURS = {
    "rounded": {"wood": "#e0a45c", "paint_white": "#fff3dc", "paint_yellow": "#ffd23f", "paint_red": "#e8443a",
                "paint_blue": "#3d8bff", "paint_green": "#5cc46a", "handle": "#e8443a", "metal": "#b8c4d2",
                "line": "#5a3510"},
    "simple": {"wood": "#e0a660", "paint_white": "#fff3dc", "paint_yellow": "#ffd23f", "paint_red": "#e8443a",
               "paint_blue": "#3d8bff", "paint_green": "#5cc46a", "handle": "#e8443a", "metal": "#b8c4d2",
               "line": "#7d5228"},
    "professional": {"wood": "#cf9f6e", "paint_white": "#f8efdc", "paint_yellow": "#e2b843",
                     "paint_red": "#c94a3f", "paint_blue": "#3a7cc4", "paint_green": "#4e9a58",
                     "handle": "#c94a3f", "metal": "#c4cad1", "bristle": "#975f3c", "line": "#533f2c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft chunky kidney board with round paint dabs and a chunky capsule brush",
        "simple": "a faceted cut-card board with hexagon paint dabs, a straight-chord shade and a tapered brush",
        "professional": "a real-ratio wooden palette with glossy paint dollops, an underside shade and a tapered "
                        "brush with a silver ferrule"}


def build(style: str) -> Rig:
    """One style of the palette: the shared skeleton and metadata, that style's drawing, view, states and wear."""
    P = PROPS[style]
    G = Geo(P)
    r = Rig("Artist palette", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P, G)
    part(r, "grip", G.hole())
    paint = next(p for p in r.data["parts"] if p["id"] == "paint")
    paint.setdefault("swaps", {})["clean"] = {"shapes": []}
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    bx0, _, bx1, _ = bounds([s for p in r.data["parts"] if p["id"] == "body" for s in p["shapes"]])
    k = REAL_W / (bx1 - bx0)
    r.asset(style=style, size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 1.5}, **META)
    r.view("front", {})
    r.state("paint", {"paint": {"swap": "plain"}})
    r.state("clean", {"paint": {"swap": "clean"}})
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (
        f"{style.capitalize()} artist palette seen face-on: {LOOK[style]}; a tan wooden board with a notch and a "
        "thumb hole on the left, dabs of white, yellow, red, blue and green paint round the rim (part paint) and a "
        "red-handled brush with a blue tip lying across it (part prop: sway rocks it). States paint (dabs) and "
        "clean (bare board). " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "artist_palette"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"artist_palette-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
