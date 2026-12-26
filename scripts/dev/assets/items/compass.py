#!/usr/bin/env python3
"""Compass in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the case centre, standing on its edge on y 0), bow (the ring on top, behind
  the case), prop (the needle, pivot at the centre pin), the same in every style;
- ``PROPS``: proportions per style (case radius, rim, bow, needle);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the needle states (north / east / south / west) + the silver
  colour variant. The items row's default motion is sway (the needle wavers on its pin, the case rocks a little).

    python scripts/dev/assets/items/compass.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/compass.py --style simple --save

Styles differ by shape language: rounded = one soft round case with a chunky ring, dot marks and a fat soft
needle, a lower-right shade crescent on the rim, no gloss; simple = a 14-facet case and dial, an octagon ring,
sharp triangle marks and needle, one straight-chord shade; professional = a real-ratio case with a bezel band,
fine tick marks and an N, a slim needle, hard shade + white gloss streak on the glass.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, crescent, even, fillet, thick  # noqa: E402

META = dict(id="compass", name="compass", emoji="1F9ED", group="travel_places", subgroup="place-map",
            tags=["compass", "navigation", "direction", "north", "map", "orienteering", "travel"], kind="object",
            template="object_rigid", drawn="side", main="case", tier=1, aliases=["magnetic compass"])

SKELETON = {"body": (None, 0, "body"), "bow": ("body", -1, None), "prop": ("body", 2, "prop")}

PROPS = {
    "rounded": {"R": 58, "rim": 13, "bo": 17, "bi": 8.5, "cw": 20, "ch": 12, "L": 0.58, "nw": 10,
                "size": {"h": 6.5, "w": 5.0, "d": 1.6}},
    "simple": {"R": 58, "rim": 11, "bo": 16, "bi": 8.5, "cw": 18, "ch": 12, "L": 0.58, "nw": 8.5, "n": 14,
               "size": {"h": 6.5, "w": 5.0, "d": 1.6}},
    "professional": {"R": 60, "rim": 10, "bo": 13, "bi": 9.0, "cw": 14, "ch": 11, "L": 0.62, "nw": 6,
                     "size": {"h": 6.5, "w": 5.2, "d": 1.4}},
}


def joints(P):
    R, ch, bo = P["R"], P["ch"], P["bo"]
    return {"body": (0, -R), "bow": (0, -2 * R - ch + 2), "prop": (0, -R)}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def ngon(cx, cy, rr, n, rot=-90.0):
    return [(cx + rr * math.cos(math.radians(rot + 360.0 * i / n)), cy + rr * math.sin(math.radians(rot + 360.0 * i / n)))
            for i in range(n)]


def n_glyph(cx, cy, h, w, sw):
    """The letter N as one thick polyline (centre cx, cy; height h, width w, stroke sw)."""
    x0, x1, y0, y1 = cx - w / 2, cx + w / 2, cy + h / 2, cy - h / 2
    return thick([(x0, y0), (x0, y1), (x1, y0), (x1, y1)], sw, join="mitre", cap="butt")


def chord(R, cy):
    """The simple style's shade line: lower left -> upper right, a quarter radius below right of the centre."""
    o = 0.36 * R
    return (o - 2 * R, cy + o + 2 * R), (o + 2 * R, cy + o - 2 * R)


def draw_rounded(r, J, P):
    R, rim = P["R"], P["rim"]
    cy, rd = -R, R - rim
    part(r, J, "body")
    r.circle(0, cy, R, "$case")
    r.poly(crescent(0, cy, R - 3, R - 3, -25, 115, rim - 4), "$case.shade", smooth=True, stroke="none")
    r.circle(0, cy, rd, "$dial", stroke="none")
    r.poly(even(fillet(n_glyph(0, cy - rd * 0.73, 14, 12, 4.4), 1.2), 1.5), "$mark", stroke="none")
    for a in (0, 90, 180):
        t = math.radians(a)
        r.circle(rd * 0.74 * math.cos(t), cy + rd * 0.74 * math.sin(t), 4.2, "$mark", stroke="none")
    part(r, J, "bow")
    by = J["bow"][1] - P["bo"] + 3
    r.ring(0, by, P["bo"], P["bi"], "$case")
    r.rrect(-P["cw"] / 2, J["bow"][1] - 4, P["cw"], P["ch"] + 8, 6, "$case")
    part(r, J, "prop")
    L, w = rd * P["L"], P["nw"]
    r.poly(even(fillet([(0, cy - L), (w, cy), (-w, cy)], [5, 0, 0]), 2), "$needle", smooth=True, stroke="none")
    r.poly(even(fillet([(w, cy), (0, cy + L), (-w, cy)], [0, 5, 0]), 2), "$tail", smooth=True, stroke="none")
    r.circle(0, cy, 5, "$case", stroke="none")


def draw_simple(r, J, P):
    R, rim, n = P["R"], P["rim"], P["n"]
    cy, rd = -R, R - rim
    a, b = chord(R, cy)
    part(r, J, "body")
    case = ngon(0, cy, R, n)
    r.poly(case, "$case")
    _lit, dark = chord_split(case, a, b, least=6)
    if dark:
        r.poly(dark, "$case.shade", stroke="none")
    dial = ngon(0, cy, rd, n)
    r.poly(dial, "$dial", stroke="none")
    _lit, dark = chord_split(dial, a, b, least=6)
    if dark:
        r.poly(dark, "$dial.shade", stroke="none")
    r.poly(n_glyph(0, cy - rd * 0.73, 13, 11, 3.6), "$mark", stroke="none")
    for ang in (0, 90, 180):
        t = math.radians(ang)
        ux, uy = math.cos(t), math.sin(t)
        px, py = -uy, ux
        o, i = rd * 0.88, rd * 0.62
        r.poly([(o * ux + 5 * px, cy + o * uy + 5 * py), (i * ux, cy + i * uy), (o * ux - 5 * px, cy + o * uy - 5 * py)],
               "$mark", stroke="none")
    part(r, J, "bow")
    by = J["bow"][1] - P["bo"] + 3
    r.poly(ngon(0, by, P["bo"], 8, -67.5), "$case", holes=[ngon(0, by, P["bi"], 8, -67.5)])
    r.rect(-P["cw"] / 2, J["bow"][1] - 4, P["cw"], P["ch"] + 8, "$case", r=2)
    part(r, J, "prop")
    L, w = rd * P["L"], P["nw"]
    r.poly([(0, cy - L), (w, cy), (-w, cy)], "$needle", stroke="none")
    r.poly([(w, cy), (0, cy + L), (-w, cy)], "$tail", stroke="none")
    r.poly(ngon(0, cy, 4.5, 6), "$case", stroke="none")


def draw_professional(r, J, P):
    R, rim = P["R"], P["rim"]
    cy, rd = -R, R - rim
    part(r, J, "body")
    r.circle(0, cy, R, "$case")
    r.poly(crescent(0, cy, R - 1, R - 1, -30, 120, 6), "$case.shade", smooth=True, stroke="none")
    r.circle(0, cy, rd + 3.5, "$bezel")
    r.circle(0, cy, rd, "$dial")
    r.poly(crescent(0, cy, rd - 1, rd - 1, -20, 110, 5), "$dial.shade", smooth=True, stroke="none")
    r.poly(n_glyph(0, cy - rd * 0.74, 11, 8.5, 2.4), "$mark", stroke="none")
    for k in range(8):
        if k == 6:
            continue
        t = math.radians(45 * k)
        ux, uy = math.cos(t), math.sin(t)
        o, i = rd - 2.5, rd - (9 if k % 2 == 0 else 5.5)
        r.poly(thick([(o * ux, cy + o * uy), (i * ux, cy + i * uy)], 2.4 if k % 2 == 0 else 1.8, cap="butt"),
               "$mark", stroke="none")
    r.ellipse(-rd * 0.5, cy - rd * 0.5, 4, 13, "#ffffff", rotate=45, stroke="none")
    part(r, J, "bow")
    by = J["bow"][1] - P["bo"] + 2.5
    r.ring(0, by, P["bo"], P["bi"], "$case")
    r.rect(-P["cw"] / 2, J["bow"][1] - 3, P["cw"], P["ch"] + 6, "$case", r=2.5)
    part(r, J, "prop")
    L, w = rd * P["L"], P["nw"]
    r.poly([(0, cy - L), (w, cy), (-w, cy)], "$needle")
    r.poly([(w, cy), (0, cy + L), (-w, cy)], "$tail")
    r.circle(0, cy, 3.5, "$case")


COLOURS = {
    "rounded": {"case": "#f0b040", "dial": "#fff3dc", "mark": "#4a4f5a", "needle": "#e8443a", "tail": "#4a4f5a",
                "line": "#5a3a10"},
    "simple": {"case": "#ffd23f", "dial": "#fff3dc", "mark": "#4a4f5a", "needle": "#e8443a", "tail": "#4a4f5a",
               "line": "#8c6512"},
    "professional": {"case": "#e2b843", "bezel": "#c99a2e", "dial": "#f8efdc", "mark": "#262b33", "needle": "#c94a3f",
                     "tail": "#5d6470", "line": "#5a4518"},
}
SILVER = {
    "rounded": {"case": "#b8c4d2", "line": "#3a4350"},
    "simple": {"case": "#b8c4d2", "line": "#5c6672"},
    "professional": {"case": "#c4cad1", "bezel": "#a4abb4", "line": "#474d55"},
}
NEEDLE = {"north": 0, "east": 90, "south": 180, "west": -90}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "soft round brass case with a chunky ring, dot marks and a fat red / grey needle",
        "simple": "faceted brass case and dial with an octagon ring, triangle marks and a sharp needle",
        "professional": "brass case with a bezel band, fine ticks, an N, a slim needle and a glass gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Compass", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    for name, deg in NEEDLE.items():
        r.state(name, {"prop": {"rotate": deg}})
    r.variant("colour", "silver", colours=SILVER[style])
    r.data["description"] = (f"{style.capitalize()} pocket compass standing on its edge, dial face on: "
                             f"{LOOK[style]}; needle states north / east / south / west, colour variant silver.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "compass"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"compass-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
