#!/usr/bin/env python3
"""brick (one clay building brick with three core holes) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

    python scripts/dev/assets/items/brick.py                       # every style: check sheets (no save)
    python scripts/dev/assets/items/brick.py --style simple --save # check, and save when clear

Rig coords: y down, ground at y 0, x 0 under the centre. Side view only (object_rigid): the long face towards the
viewer, the top with its holes and the shaded right end receding up-right. State "broken": the body swaps to its left
part, the state-only "half" starts where it was and slides off, crumbs lie in the gap.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, clip, even, fillet, in_px, shade_split, split_pieces  # noqa: E402

META = dict(id="brick", name="brick", emoji="1F9F1", group="travel_places", subgroup="place-building",
            tags=["brick", "clay", "building", "wall", "masonry", "construction", "material"], kind="prop",
            template="object_rigid", drawn="side", main="brick", tier=2,
            aliases=["building brick", "clay brick", "house brick"])

LENGTH_CM = 24.5  # a 21.5 cm brick plus the end face seen beside it

SKELETON = {"body": (None, 0), "half": ("body", 1), "crumbs": ("body", 2)}

# W, H the long face; k, dy the depth offset; rad corner radius; hole half axes; jag the break line (dx, share down)
PROPS = {
    "rounded": {"W": 146, "H": 62, "k": 30, "dy": 44, "rad": 13, "hole": (15, 9), "slide": 40,
                "jag": ((4, 0), (-7, 0.36), (7, 0.68), (-3, 1))},
    "simple": {"W": 152, "H": 56, "k": 30, "dy": 40, "rad": 4, "hole": (15, 9), "slide": 32,
               "jag": ((6, 0), (-8, 0.34), (8, 0.62), (-4, 1))},
    "professional": {"W": 160, "H": 50, "k": 30, "dy": 36, "rad": 2.5, "hole": (12.5, 7), "slide": 30,
                     "jag": ((5, 0), (-3, 0.2), (4, 0.42), (-6, 0.66), (3, 0.84), (-2, 1))},
}
COLOURS = {
    "rounded": {"brick": "#e8543a", "top": "#ff8763", "hole": "#7a2416", "line": "#5a1a10"},
    "simple": {"brick": "#e0593f", "top": "#f58a68", "hole": "#8a3020", "line": "#86301f", "end": "#a84030"},
    "professional": {"brick": "#b9573f", "top": "#d07e62", "hole": "#6b2e20", "line": "#4f241a"},
}
VARIANTS = {
    "yellow": {"rounded": {"brick": "#f2b632", "top": "#ffd566", "hole": "#7d5512", "line": "#5a3d0e"},
               "simple": {"brick": "#e8b040", "top": "#f7cf74", "hole": "#8a6420", "line": "#80591a", "end": "#a87a26"},
               "professional": {"brick": "#cfa758", "top": "#e2c484", "hole": "#77592a", "line": "#574020"}},
    "grey": {"rounded": {"brick": "#9aa3ad", "top": "#c3cad2", "hole": "#4a4f5a", "line": "#363b44"},
             "simple": {"brick": "#9aa3ad", "top": "#c0c7cf", "hole": "#555b66", "line": "#4c525c", "end": "#6d7580"},
             "professional": {"brick": "#9b9ea3", "top": "#bfc2c6", "hole": "#555860", "line": "#3f4248"}},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


class Geo:
    def __init__(self, P):
        self.P = P
        self.x0 = -(P["W"] + P["k"]) / 2
        self.x1 = self.x0 + P["W"]
        self.mid = (self.x0 + self.x1) / 2
        self.cut = [[self.mid + dx, -P["H"] * (1 - t)] for dx, t in P["jag"]]

    def back(self, p):
        return [p[0] + self.P["k"], p[1] - self.P["dy"]]

    def hull(self, piece):
        """(outline, corner radii) of the whole brick, its left part or its right part."""
        a, b = [self.x0, -self.P["H"]], [self.x0, 0]
        c, d = [self.x1, 0], [self.x1, -self.P["H"]]
        R = self.P["rad"]
        s = min(R, 3)
        if piece == "whole":
            return [a, b, c, self.back(c), self.back(d), self.back(a)], R
        if piece == "left":
            rim = [self.back(p) for p in self.cut[::-1]]
            return [a, b, self.cut[-1], *rim, self.back(a)], [R, R, s] + [s] * len(rim) + [R]
        return ([self.cut[0], *self.cut[1:], c, self.back(c), self.back(d), self.back(self.cut[0])],
                [s] * len(self.cut) + [R, R, R, s])

    def top(self, piece):
        a = self.cut[0] if piece == "right" else [self.x0, -self.P["H"]]
        d = self.cut[0] if piece == "left" else [self.x1, -self.P["H"]]
        return [a, d, self.back(d), self.back(a)]

    def end(self):
        c, d = [self.x1, 0], [self.x1, -self.P["H"]]
        return [d, c, self.back(c), self.back(d)]

    def holes(self, n):
        """The three core holes on the top as n-sided outlines."""
        P = self.P
        rx, ry = P["hole"]
        cy = -P["H"] - P["dy"] / 2
        out = []
        for u in (0.2, 0.5, 0.8):
            cx = self.x0 + u * P["W"] + P["k"] / 2
            out.append([[round(cx + rx * math.cos(math.tau * (i + 0.5) / n), 2),
                         round(cy + ry * math.sin(math.tau * (i + 0.5) / n), 2)] for i in range(n)])
        return out


def faces(r, hull, window, fill, least=6):
    for pc in split_pieces(clip(hull, window)):
        x0, y0, x1, y1 = min(p[0] for p in pc), min(p[1] for p in pc), max(p[0] for p in pc), max(p[1] for p in pc)
        if min(x1 - x0, y1 - y0) >= least:
            r.poly(pc, fill, stroke="none")


def draw_piece(r, G, style, piece):
    """One solid in the style's own construction: rounded a soft hull with flat faces, simple cut card with a chord
    shade, professional crisp edges with a foot shade, a lit edge and hole depth."""
    P = G.P
    pts, rad = G.hull(piece)
    # simple's front has a chord shade too: its end is a darker clay, so the box corner still reads
    end = "$end" if style == "simple" else "$brick.shade"
    if style == "rounded":
        hull = even(fillet(pts, rad, 8), 3)
        r.poly(hull, "$brick", smooth=True)
    else:
        hull = fillet(pts, rad, 3)
        r.poly(hull, "$brick")
    faces(r, hull, G.top(piece), "$top")
    if piece == "left":
        # the broken end: the break line swept back, in the shade tone
        r.poly(G.cut + [G.back(p) for p in G.cut[::-1]], end, stroke="none")
    else:
        faces(r, hull, G.end(), end)
    left = G.cut if piece == "right" else [[G.x0, -P["H"]], [G.x0, 0]]
    right = G.cut if piece == "left" else [[G.x1, -P["H"]], [G.x1, 0]]
    if style == "simple" and piece != "left":
        _, dark = shade_split([[left[0][0] + 12, -P["H"]], [G.x1, -P["H"]], [G.x1, 0], [left[-1][0] + 12, 0]],
                              (G.x1 - 62, 0), (G.x1, -P["H"] * 0.72), least=6)
        if dark:
            faces(r, hull, dark, "$brick.shade")
    if style == "professional":
        lo, hi = left[-1][0], right[-1][0]
        faces(r, hull, [[lo - 8, -8], [hi, -8], [hi, 1], [lo - 8, 1]], "$brick.shade")
        if piece != "right":
            r.poly([[G.x0 + 6, -P["H"] + 5], [G.x0 + 46, -P["H"] + 5], [G.x0 + 43, -P["H"] + 8.5],
                    [G.x0 + 6, -P["H"] + 8.5]], "$brick.light", stroke="none")
    n = {"rounded": 28, "simple": 8, "professional": 32}[style]
    for i, hole in enumerate(G.holes(n)):
        if piece != "whole" and i != 1 and (i == 0) != (piece == "left"):
            continue
        shown = [hole]
        if piece != "whole" and i == 1:
            shown = split_pieces(clip(hole, G.top(piece)))
        for h in shown:
            r.poly(h, "$hole", stroke="none")


def crumbs(r, G, style):
    s = {"rounded": 7, "simple": 7, "professional": 5}[style]
    # rounded: one crumb, its thick outline would close the gap between two
    for dx, k in ((32, 1.0),) if style == "rounded" else ((22, 1.0), (43, 0.75)):
        x, w = G.mid + dx, s * k
        if style == "rounded":
            r.ellipse(x, -w * 0.8, w, w * 0.8, "$brick")
        else:
            r.poly([[x - w, 0], [x - w * 0.7, -w], [x + w * 0.2, -w * 1.5], [x + w, -w * 0.6], [x + w * 0.9, 0]],
                   "$brick")


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Geo(P)
    r = Rig("Brick", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    at = {"body": [0, -(P["H"] + P["dy"]) / 2], "half": [(G.mid + G.x1) / 2, 0], "crumbs": [G.mid + 32, 0]}
    for pid, (parent, z) in SKELETON.items():
        r.part(pid, at[pid], parent=parent, std="body" if pid == "body" else None, z=z)
        if pid == "body":
            draw_piece(r, G, style, "whole")
            r.draw("broken")
            draw_piece(r, G, style, "left")
        elif pid == "half":
            r.draw("half")
            draw_piece(r, G, style, "right")
        else:
            r.draw("crumbs")
            crumbs(r, G, style)
        r.draw()
    r.view("side", {})
    r.state("whole", {"body": {"swap": "plain"}, "half": {"swap": "plain", "x": in_px(0)},
                      "crumbs": {"swap": "plain"}})
    r.state("broken", {"body": {"swap": "broken"}, "half": {"swap": "half", "x": in_px(P["slide"] + P["k"])},
                       "crumbs": {"swap": "crumbs"}})
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    w, h = P["W"] + P["k"], P["H"] + P["dy"]
    r.asset(size_cm={"h": round(LENGTH_CM * h / w, 1), "w": LENGTH_CM, "d": 10})
    r.wear("hand_r", "centre", fit="held", spot=[G.mid, -P["H"] / 2])
    r.data["description"] = (f"{style.capitalize()} red clay brick with three round holes in its top, side view: the "
                             "long face, the top and the shaded end. States whole / broken (snapped in two, crumbs "
                             "in the gap); colour yellow or grey. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "brick"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(PROPS):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"brick-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
