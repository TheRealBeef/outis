#!/usr/bin/env python3
"""Billed cap in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the crown, x 0 under its middle) + bill (the peak, sticking out to the right, under
  the crown's front edge) + button (the top button, half sunk into the crown) + wear (drawing-less: where the
  wearer's head top meets the inside of the crown);
- ``PROPS``: proportions per style (crown back / front x, crown height, base heights, bill tip and thickness);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + view + colour variants.

    python scripts/dev/assets/items/billed_cap.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/billed_cap.py --style simple --save

Wearable: a scene puts it on a person with attach {"to": <person>, "part": "head", "point": "top", "at": [0, d]}
(d about 0.4 of the cap's drawn height in scene px, so the crown covers the skull and the band sits on the brow);
the side view faces right like the person, bill forward. Rig coords: y down, ground at y 0 (the back of the band
and the bill tip rest on it), light from the top left.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, even, shade_split, soft, spline  # noqa: E402

META = dict(id="billed_cap", name="billed cap", emoji="1F9E2", group="objects", subgroup="clothing",
            tags=["cap", "baseball cap", "hat", "headwear", "clothing", "wearable", "sport"], kind="object",
            template="object_rigid", size_cm={"h": 13, "w": 28, "d": 19}, drawn="side", main="cap", tier=1,
            aliases=["baseball cap", "cap", "peaked cap"])

SKELETON = {"body": (None, 0, "body"), "bill": ("body", -1, None), "button": ("body", -2, None),
            "wear": ("body", 1, None)}

PROPS = {
    "rounded": {"cb": -74, "cf": 64, "ch": 100, "yb": -2, "yf": -18, "bt": 140, "bw": 15, "br": 11},
    "simple": {"cb": -76, "cf": 66, "ch": 100, "yb": -2, "yf": -20, "bt": 146, "bw": 12, "br": 8},
    "professional": {"cb": -78, "cf": 66, "ch": 100, "yb": -2, "yf": -22, "bt": 148, "bw": 8, "br": 6},
}


def joints(P):
    top = (0.0, -P["ch"])
    return {"body": (0.0, -P["ch"] * 0.5), "bill": (P["cf"] - 8, P["yf"] - 4), "button": top,
            "wear": (0.0, -P["ch"] * 0.62)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def base_y(P, x):
    """The band's bottom edge y at x (a straight line from the back down-tilted ... up to the front)."""
    t = (x - P["cb"]) / (P["cf"] - P["cb"])
    return P["yb"] + (P["yf"] - P["yb"]) * t


def bill_line(P, n=12):
    """The bill's centre line (a stiff peak curving gently down from under the crown front to the tip) as
    (centre points, unit normals pointing down); its underside touches y 0 at the tip."""
    cf, yf, bt, bw = P["cf"], P["yf"], P["bt"], P["bw"]
    a, b, c = (cf - 30, yf - bw * 0.5 + 1), (cf + 40, yf - bw * 0.5 - 2), (bt, -bw * 0.5 - 0.5)
    pts, nor = [], []
    for j in range(n + 1):
        t = j / n
        x = (1 - t) ** 2 * a[0] + 2 * t * (1 - t) * b[0] + t * t * c[0]
        y = (1 - t) ** 2 * a[1] + 2 * t * (1 - t) * b[1] + t * t * c[1]
        dx = 2 * (1 - t) * (b[0] - a[0]) + 2 * t * (c[0] - b[0])
        dy = 2 * (1 - t) * (b[1] - a[1]) + 2 * t * (c[1] - b[1])
        d = math.hypot(dx, dy) or 1.0
        pts.append((x, y))
        nor.append((-dy / d, dx / d))
    return pts, nor


def bill_edges(P, n=12, k=0.5):
    """(top edge, underside edge) of the bill, root -> tip; k = half thickness share of bw."""
    pts, nor = bill_line(P, n)
    h = P["bw"] * k
    top = [(round(x - nx * h, 2), round(y - ny * h, 2)) for (x, y), (nx, ny) in zip(pts, nor)]
    bot = [(round(x + nx * h, 2), round(y + ny * h, 2)) for (x, y), (nx, ny) in zip(pts, nor)]
    return top, bot


def draw_rounded(r, J, P):
    cb, cf, ch = P["cb"], P["cf"], P["ch"]
    part(r, J, "button")
    r.circle(0, -ch + 2, P["br"], "$cap")
    part(r, J, "bill")
    top, bot = bill_edges(P, 10)
    tip = bill_line(P, 10)[0][-1]
    cap_tip = [(tip[0] + P["bw"] * 0.45, tip[1])]
    r.poly(soft(top + cap_tip + bot[::-1], [6] + [0] * (len(top) - 1) + [8] + [0] * (len(bot) - 1), 34),
           "$cap", smooth=True)
    t2, b2 = bill_edges(P, 10, 0.12)
    lo = [p for p in zip(b2, bot)][3:-2]
    r.poly(even([a for a, _ in lo] + [b for _, b in lo][::-1], 3), "$cap.shade", smooth=True, stroke="none")
    part(r, J, "body")
    mx, rx = (cb + cf) / 2, (cf - cb) / 2
    dome = []
    for j in range(1, 24):
        a = math.pi + math.pi * j / 24
        c, s_ = math.cos(a), -math.sin(a)
        x = mx + rx * math.copysign(abs(c) ** 0.85, c)
        dome.append([x, base_y(P, x) - (ch + base_y(P, x)) * s_ ** 0.7])
    hull = [[cb + 2, P["yb"]]] + dome + [[cf - 2, P["yf"]]]
    r.poly(soft(hull, [12] + [0] * (len(hull) - 2) + [12], 34), "$cap", smooth=True)
    cy = base_y(P, mx)
    r.poly(crescent(mx, cy - 3, rx - 7, ch + cy - 9, -82, -6, 24), "$cap.shade", smooth=True,
           stroke="none")


def draw_simple(r, J, P):
    cb, cf, ch, bt, bw, yb, yf = P["cb"], P["cf"], P["ch"], P["bt"], P["bw"], P["yb"], P["yf"]
    part(r, J, "button")
    b = P["br"]
    r.poly([[-b, -ch + 3], [-b * 0.6, -ch - b * 0.7], [b * 0.6, -ch - b * 0.7], [b, -ch + 3]], "$cap")
    part(r, J, "bill")
    top, bot = bill_edges(P, 3)
    tip = bill_line(P, 3)[0][-1]
    r.poly(top + [(tip[0] + P["bw"] * 0.4, tip[1] - 1)] + bot[::-1], "$cap")
    t2, b2 = bill_edges(P, 3, 0.05)
    r.poly(b2[1:] + bot[1:][::-1], "$cap.shade", stroke="none")
    part(r, J, "body")
    crown = [[cb, yb], [cb - 4, -ch * 0.42], [cb + 16, -ch * 0.8], [-24, -ch], [24, -ch], [cf - 12, -ch * 0.78],
             [cf + 4, -ch * 0.42], [cf, yf]]
    lit, dark = shade_split(crown, (-10, yb - 6), (cf + 10, -ch * 0.62), least=6)
    r.poly(crown, "$cap")
    if dark:
        r.poly([list(p) for p in dark], "$cap.shade", stroke="none")


def draw_professional(r, J, P):
    cb, cf, ch, bt, bw, yb, yf = P["cb"], P["cf"], P["ch"], P["bt"], P["bw"], P["yb"], P["yf"]
    part(r, J, "button")
    r.ellipse(0, -ch + 1, P["br"] + 1, P["br"], "$cap")
    part(r, J, "bill")
    top, bot = bill_edges(P, 14)
    tip = bill_line(P, 14)[0][-1]
    nose = [(tip[0] + bw * 0.35, tip[1] - bw * 0.25), (tip[0] + bw * 0.45, tip[1] + bw * 0.1)]
    r.poly(top + nose + bot[::-1], "$cap", smooth=False)
    t2, b2 = bill_edges(P, 14, 0.1)
    r.poly(b2[2:] + bot[2:][::-1], "$cap.shade", stroke="none")
    part(r, J, "body")
    crown = spline([(cb, yb), (cb - 5, -ch * 0.38), (cb + 14, -ch * 0.78), (-30, -ch * 0.98), (8, -ch),
                    (cf - 26, -ch * 0.84), (cf - 2, -ch * 0.5), (cf, yf)], per=6, closed=False)
    r.poly(crown, "$cap", smooth=False)
    sh = spline([(10, -ch * 0.99), (cf - 26, -ch * 0.84), (cf - 2, -ch * 0.5), (cf - 1, yf - 1)], per=6,
                closed=False) + spline([(cf - 1, yf - 1), (36, base_y(P, 36) - 1), (34, -ch * 0.5),
                                        (22, -ch * 0.85), (10, -ch * 0.99)], per=5, closed=False)[1:-1]
    r.poly(sh, "$cap.shade", stroke="none")
    for x0, x1 in ((-2, -34), (4, 30)):
        seam = spline([(x0, -ch + 3), ((x0 + x1) / 2 + (x1 - x0) * 0.08, -ch * 0.55), (x1, base_y(P, x1) - 9)],
                      per=6, closed=False)
        r.poly(seam + [(p[0] + 2.2, p[1]) for p in seam[::-1]], "$cap.shade", stroke="none")
    r.poly(spline([(base_y(P, cb) * 0 + cb + 4, base_y(P, cb + 4) - 3), (0, base_y(P, 0) - 4),
                   (cf - 6, yf - 4)], per=6, closed=False) +
           [(cf - 4, yf - 1), (0, base_y(P, 0) - 0.8), (cb + 2, yb - 0.5)], "$cap.shade", stroke="none")
    r.poly(spline([(-62, -ch * 0.52), (-50, -ch * 0.8), (-30, -ch * 0.92), (-46, -ch * 0.76)], per=5),
           "$cap.light", stroke="none")


COLOURS = {
    "rounded": {"cap": "#3d8bff", "line": "#143468"},
    "simple": {"cap": "#3d8bff", "line": "#255399"},
    "professional": {"cap": "#3a7cc4", "line": "#1b3a5e"},
}
RED = {"rounded": {"cap": "#e8443a", "line": "#5a1410"}, "simple": {"cap": "#e8443a", "line": "#8c2a24"},
       "professional": {"cap": "#c94a3f", "line": "#552019"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def build(style: str) -> Rig:
    """One style of the billed cap: the shared skeleton and metadata, that style's drawing, view and variants."""
    P = PROPS[style]
    J = joints(P)
    r = Rig("Billed cap", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    part(r, J, "wear")
    r.view("side", {})
    r.variant("colour", "blue", colours=COLOURS[style])
    r.variant("colour", "red", colours=RED[style])
    _b = __import__("outis_anim").bounds(r.shapes())
    r.wear("head", "top", fit=1.55, spot=(0.0, _b[3] - 0.41 * (_b[3] - _b[1])))
    r.data["description"] = (
        f"{style.capitalize()} blue baseball cap (billed cap), side view facing right: domed crown with a top "
        "button, the bill sticking out to the right; colour variants blue / red. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch7",
                                                  "billed_cap"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"billed_cap-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
