#!/usr/bin/env python3
"""Couch and lamp in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root, on y 0: the couch frame = backrest, arms, base and legs) + cushion (the seat cushions,
  in front of the backrest) + seat (drawing-less spot on the cushion top: attach a sitter) + lamp (the floor lamp's
  stand: pole and weighted base, its own part beside the couch) + lamp_shade (on the pole top; a "lit" drawing) +
  glow (lit state only), the same in every style;
- ``PROPS``: proportions per style (couch width, back / arm / seat heights, leg height, lamp height, shade size);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states off / on (the lamp lights: warm shade + glow).

    python scripts/dev/assets/items/couch_and_lamp.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/couch_and_lamp.py --style simple --save

Drawn side (the catalogue view: the couch's long face, seen from the front) with the floor lamp standing at its
right arm. Rounded = soft overlapping blobs (a puffy backrest in the shade tone, round-topped pill arms, plump
cushions, a rounded lamp shade), flat toy colours; simple = cut-card blocks with small corners and one
straight-chord shade per block; professional = one real-ratio couch hull with rolled arms, outlined cushions, hard
underside shades and a white gloss streak on the near arm.
Rig coords: y down, ground at y 0, x 0 under the middle of the whole drawing; light from the top left.
"""
from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, even, fillet, shade_split, soft  # noqa: E402

META = dict(id="couch_and_lamp", name="couch and lamp", emoji="1F6CB FE0F", group="objects", subgroup="household",
            tags=["couch", "sofa", "lamp", "living room", "furniture", "household", "rest", "home"], kind="object",
            template="object_rigid", size_cm={"h": 160, "w": 255, "d": 90}, drawn="side", main="fabric", tier=1,
            aliases=["couch and lamp", "sofa", "couch", "settee"])

SKELETON = {"body": (None, 0), "cushion": ("body", 1), "seat": ("body", 2), "lamp": ("body", 0),
            "lamp_shade": ("lamp", 1)}

PROPS = {
    "rounded": {"W": 168, "BH": 84, "AH": 60, "SH": 46, "LG": 12, "AW": 28, "CH": 18, "gap": 26, "LH": 152,
                "ST": 30, "SB": 50, "SHH": 34, "pw": 7, "BW": 36, "BHt": 10},
    "simple": {"W": 176, "BH": 80, "AH": 58, "SH": 44, "LG": 11, "AW": 24, "CH": 16, "gap": 20, "LH": 150,
               "ST": 28, "SB": 46, "SHH": 32, "pw": 6, "BW": 32, "BHt": 8},
    "professional": {"W": 190, "BH": 80, "AH": 60, "SH": 45, "LG": 12, "AW": 22, "CH": 20, "gap": 16, "LH": 152,
                     "ST": 26, "SB": 42, "SHH": 30, "pw": 5, "BW": 30, "BHt": 6},
}


class Geo:
    """The layout shared by every style: couch on the left, lamp at its right arm, the whole drawing centred."""

    def __init__(self, P):
        self.P = P
        total = P["W"] + P["gap"] + P["BW"] / 2 + max(P["BW"], P["SB"]) / 2
        self.xl = round(-total / 2, 1)
        self.xr = self.xl + P["W"]
        self.px = self.xr + P["gap"] + P["BW"] / 2
        self.sy = -P["LH"] + P["SHH"]
        self.cx = (self.xl + self.xr) / 2


def joints(G):
    P = G.P
    return {"body": (0.0, 0.0), "cushion": (round(G.cx, 1), -P["LG"] - 4), "seat": (round(G.cx, 1), -P["SH"]),
            "lamp": (round(G.px, 1), 0.0), "lamp_shade": (round(G.px, 1), round(G.sy, 1)),
            "glow": (round(G.px, 1), round(G.sy - P["SHH"] * 0.4, 1))}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def shade_trap(G, inset=0.0):
    """The lamp shade's trapezoid (top narrower), inset by ``inset``."""
    P = G.P
    t, b = P["ST"] / 2 - inset, P["SB"] / 2 - inset
    y0, y1 = -P["LH"] + inset, G.sy - inset
    return [[G.px - t, y0], [G.px + t, y0], [G.px + b, y1], [G.px - b, y1]]


def draw_rounded(r, J, P):
    G = Geo(P)
    xl, xr, AW, LG = G.xl, G.xr, P["AW"], P["LG"]
    part(r, J, "body")
    r.rrect(xl + AW - 10, -P["BH"], P["W"] - 2 * AW + 20, P["BH"] - LG - 10, 20, "$fabric.shade")
    for x in (xl + 8, xr - 22):
        r.rrect(x, -LG - 6, 14, LG + 6, 6, "$wood")
    r.rrect(xl + 6, -P["SH"] + 6, P["W"] - 12, P["SH"] - LG - 6, 12, "$fabric")
    for x in (xl, xr - AW):
        r.rrect(x, -P["AH"], AW, P["AH"] - LG, AW / 2, "$fabric")
    for x in (xl + AW - 9, xr - AW + 3):
        r.rrect(x, -P["AH"] + 16, 6, P["AH"] - LG - 26, 3, "$fabric.shade", stroke="none")
    part(r, J, "cushion")
    iw = P["W"] - 2 * AW + 8
    for i in range(2):
        x = xl + AW - 4 + i * iw / 2
        r.rrect(x, -P["SH"], iw / 2, P["CH"] + 4, 9, "$fabric")
    r.rrect(G.cx - 3, -P["SH"] + 5, 6, P["CH"] - 6, 3, "$fabric.shade", stroke="none")
    part(r, J, "seat")
    part(r, J, "lamp")
    px = G.px
    r.rrect(px - P["pw"] / 2, G.sy - 4, P["pw"], -G.sy - 2, P["pw"] / 2, "$brass")
    r.rrect(px - P["BW"] / 2, -P["BHt"], P["BW"], P["BHt"], P["BHt"] / 2, "$brass")
    part(r, J, "lamp_shade")
    r.poly(_round_shade(G), "$lampshade", smooth=True)
    r.draw("lit")
    r.poly(_round_shade(G), "$lit", smooth=True)
    r.draw()


def _round_shade(G):
    return even(fillet(shade_trap(G), [6, 6, 8, 8]), 3)


def chorded(r, pts, fill, a, b, shade_fill=None):
    r.poly(pts, fill)
    _lit, dark = shade_split(pts, a, b, least=6)
    if dark:
        r.poly(dark, shade_fill or fill + ".shade", stroke="none")


def box(x0, y0, x1, y1, c=0.0):
    """A block with small cut corners (c) at the top."""
    if not c:
        return [[x0, y1], [x1, y1], [x1, y0], [x0, y0]]
    return [[x0, y1], [x1, y1], [x1, y0 + c], [x1 - c, y0], [x0 + c, y0], [x0, y0 + c]]


def draw_simple(r, J, P):
    G = Geo(P)
    xl, xr, AW, LG = G.xl, G.xr, P["AW"], P["LG"]
    part(r, J, "body")
    r.poly(box(xl + AW - 6, -P["BH"], xr - AW + 6, -LG - 4, 4), "$fabric.shade")
    for x0 in (xl + 6, xr - 18):
        r.poly([[x0 + 2, 0], [x0 + 10, 0], [x0 + 12, -LG - 4], [x0, -LG - 4]], "$wood")
    base = box(xl + 4, -P["SH"] + 6, xr - 4, -LG)
    chorded(r, base, "$fabric", (xr - AW - 24, -LG + 1), (xr - AW - 12, -P["SH"] + 5))
    for x0 in (xl, xr - AW):
        arm = box(x0, -P["AH"], x0 + AW, -LG, 3)
        chorded(r, arm, "$fabric", (x0 + AW * 0.5, -LG + 1), (x0 + AW + 1, -P["AH"] + 14))
    part(r, J, "cushion")
    iw = P["W"] - 2 * AW + 6
    for i in range(2):
        x0 = xl + AW - 3 + i * iw / 2
        cush = box(x0, -P["SH"], x0 + iw / 2, -P["SH"] + P["CH"] + 3, 3)
        chorded(r, cush, "$fabric", (x0 + iw / 2 - 18, -P["SH"] + P["CH"] + 4), (x0 + iw / 2 - 8, -P["SH"] - 1))
    part(r, J, "seat")
    part(r, J, "lamp")
    px = G.px
    r.poly(box(px - P["pw"] / 2, G.sy - 3, px + P["pw"] / 2, -P["BHt"] + 1), "$brass")
    r.poly([[px - P["BW"] / 2, 0], [px + P["BW"] / 2, 0], [px + P["BW"] / 2 - 6, -P["BHt"]],
            [px - P["BW"] / 2 + 6, -P["BHt"]]], "$brass")
    part(r, J, "lamp_shade")
    _simple_shade(r, G, "$lampshade")
    r.draw("lit")
    _simple_shade(r, G, "$lit")
    r.draw()


def _simple_shade(r, G, fill):
    P = G.P
    pts = shade_trap(G)
    chorded(r, pts, fill, (G.px - P["SB"] * 0.1, G.sy + 1), (G.px + P["ST"] / 2 + 2, -P["LH"] + P["SHH"] * 0.3))


def draw_professional(r, J, P):
    G = Geo(P)
    xl, xr, AW, LG = G.xl, G.xr, P["AW"], P["LG"]
    part(r, J, "body")
    for x0 in (xl + 5, xr - 15):
        r.poly([[x0 + 2.5, 0], [x0 + 7.5, 0], [x0 + 10, -LG - 3], [x0, -LG - 3]], "$wood")
    hull = [[xl, -LG], [xl, -P["AH"]], [xl + AW, -P["AH"]], [xl + AW, -P["BH"]], [xr - AW, -P["BH"]],
            [xr - AW, -P["AH"]], [xr, -P["AH"]], [xr, -LG]]
    r.poly(fillet(hull, [2, 9, 0, 6, 6, 0, 9, 2]), "$fabric")
    s = 3.2
    for x in (xl + AW, xr - AW - s):
        r.poly([[x, -P["AH"] + 4], [x + s, -P["AH"] + 4], [x + s, -LG - 3], [x, -LG - 3]], "$fabric.shade",
               stroke="none")
    r.poly([[xl + 3, -LG - 4.4], [xr - 3, -LG - 4.4], [xr - 3, -LG - 1], [xl + 3, -LG - 1]], "$fabric.shade",
           stroke="none")
    r.poly([[xl + AW + s, -P["SH"] - 6], [xr - AW - s, -P["SH"] - 6], [xr - AW - s, -P["SH"]],
            [xl + AW + s, -P["SH"]]], "$fabric.shade", stroke="none")
    r.poly(soft([[xl + 3, -P["AH"] + 5], [xl + 7, -P["AH"] + 3], [xl + 15, -P["AH"] + 3],
                 [xl + 6, -P["AH"] + 7]], 1.5), "#ffffff", smooth=True, stroke="none")
    part(r, J, "cushion")
    iw = P["W"] - 2 * AW - 2
    for i in range(2):
        x0 = xl + AW + 1 + i * iw / 2
        y0 = -P["SH"]
        r.rrect(x0, y0, iw / 2, P["CH"], 3, "$fabric")
        r.poly([[x0 + 3, y0 + 1.5], [x0 + iw / 2 - 3, y0 + 1.5], [x0 + iw / 2 - 3, y0 + 5],
                [x0 + 3, y0 + 5]], "$fabric.light", stroke="none")
        r.poly([[x0 + 3, y0 + P["CH"] - 5], [x0 + iw / 2 - 3, y0 + P["CH"] - 5], [x0 + iw / 2 - 3, y0 + P["CH"] - 1.5],
                [x0 + 3, y0 + P["CH"] - 1.5]], "$fabric.shade", stroke="none")
    part(r, J, "seat")
    part(r, J, "lamp")
    px, pw = G.px, P["pw"]
    r.rrect(px - pw / 2, G.sy - 3, pw, -G.sy, 1.5, "$brass")
    r.poly(fillet([[px - P["BW"] / 2, 0], [px + P["BW"] / 2, 0], [px + P["BW"] / 2 - 3, -P["BHt"]],
                   [px - P["BW"] / 2 + 3, -P["BHt"]]], [1, 1, 2, 2]), "$brass")
    r.poly([[px + 2, -3.8], [px + P["BW"] / 2 - 2.2, -3.8], [px + P["BW"] / 2 - 1.2, -0.4], [px + 2, -0.4]],
           "$brass.shade", stroke="none")
    part(r, J, "lamp_shade")
    _pro_shade(r, G, "$lampshade")
    r.draw("lit")
    _pro_shade(r, G, "$lit")
    r.draw()


def _pro_shade(r, G, fill):
    P = G.P
    r.poly(fillet(shade_trap(G), [2, 2, 1.5, 1.5]), fill)
    t, b = P["ST"] / 2, P["SB"] / 2
    y0, y1 = -P["LH"], G.sy
    r.poly([[G.px + t * 0.55, y0 + 1.5], [G.px + t - 1.5, y0 + 1.5], [G.px + b - 2, y1 - 1.5],
            [G.px + b * 0.62, y1 - 1.5]], fill + ".shade", stroke="none")
    r.poly([[G.px - b + 2, y1 - 4.4], [G.px + b - 2, y1 - 4.4], [G.px + b - 2, y1 - 1], [G.px - b + 2, y1 - 1]],
           fill + ".shade", stroke="none")


COLOURS = {
    "rounded": {"fabric": "#3d8bff", "wood": "#c98a4b", "brass": "#f0b040", "lampshade": "#fff3dc",
                "lit": "#ffd23f", "line": "#143468"},
    "simple": {"fabric": "#3d8bff", "wood": "#c98a4b", "brass": "#ffd23f", "lampshade": "#fff3dc",
               "lit": "#ffd23f", "line": "#1f4f99"},
    "professional": {"fabric": "#3a7cc4", "wood": "#975f3c", "brass": "#e2b843", "lampshade": "#f8efdc",
                     "lit": "#f2d26a", "line": "#1d3e62"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
GLOW = {"rounded": "#ffd84a", "simple": "#ffcf3a", "professional": "#f2c94c"}
GLOW_RAYS = {"rounded": 8, "simple": 8, "professional": 12}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft blobs: a puffy shaded backrest, round-topped pill arms, plump cushions, a rounded shade",
        "simple": "cut-card blocks with small corners and one straight-chord shade per block",
        "professional": "a real-ratio couch with rolled arms, outlined cushions, hard underside shades and gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    G = Geo(P)
    J = joints(G)
    r = Rig("Couch and lamp", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.state("off", {"lamp_shade": {"swap": "plain"}})
    r.state("on", {"lamp_shade": {"swap": "lit"}})
    r.glow(J["glow"], P["SB"] * 0.5, GLOW[style], states=("on",), rays=GLOW_RAYS[style], parent="lamp", z=-5)
    r.data["description"] = (f"{style.capitalize()} couch and lamp, front of a blue couch with a floor lamp at its "
                             f"right arm: {LOOK[style]}; furniture (stands still); states off / on (the shade "
                             f"lights warm yellow and glows); part seat = where a sitter sits (attach).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "couch_and_lamp"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"couch_and_lamp-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
