#!/usr/bin/env python3
""""screwdriver" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the plastic handle, pivot at the butt on the ground) + shaft (the steel shaft and flat
  blade with its ferrule collar: another material sticking out of the handle, its own part, behind the handle) +
  grip (drawing-less hand point on the handle, made by ``r.wear``), the same in every style;
- ``PROPS``: per style the length, handle length / width, shaft and blade widths;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + wear hint.

    python scripts/dev/assets/items/screwdriver.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/screwdriver.py --style simple --save

Side view of a flat-blade screwdriver leaning 40 degrees, the butt on the ground at the lower left, the blade tip
up and right. Rounded = one chunky soft handle hull with two groove pills, a fat steel shaft with a soft flared
blade, flat, the lower-right side in the shade tone; simple = cut-card chamfered handle, straight shaft and a
squared blade, one straight-chord shade; professional = real-ratio slim handle with a domed butt and grip ribs,
a silver ferrule, a thin shaft and flared blade, thin colour edges, hard shade and a white gloss streak.

Local coords: u along the tool from the butt (0) to the tip (L), v across it (+ = the lower-right side); turned
to ANGLE, then r.ground() stands the lowest point on y 0 and centres x.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, even, fillet, shade_split  # noqa: E402

META = dict(id="screwdriver", name="screwdriver", emoji="1FA9B", group="objects", subgroup="tool",
            tags=["screwdriver", "tool", "screw", "fix", "repair", "diy", "build", "flat blade", "workshop"],
            kind="object", template="object_rigid", drawn="side", main="plastic", tier=1)

SKELETON = {"body": (None, 0, "body"), "shaft": ("body", -1, None)}

ANGLE = 40.0
REAL_CM = 20.0

PROPS = {
    "rounded": {"L": 172, "Hl": 86, "Hw": 38, "Fw": 26, "Sw": 14, "Bw": 20, "Bl": 22, "Cl": 12, "Cw": 22},
    "simple": {"L": 184, "Hl": 88, "Hw": 32, "Fw": 22, "Sw": 11, "Bw": 16, "Bl": 20, "Cl": 10, "Cw": 17},
    "professional": {"L": 204, "Hl": 92, "Hw": 25, "Fw": 15, "Sw": 7, "Bw": 10.5, "Bl": 20, "Cl": 10, "Cw": 11},
}

COLOURS = {
    "rounded": {"plastic": "#e8443a", "metal": "#b8c4d2", "line": "#5a1410"},
    "simple": {"plastic": "#e8443a", "metal": "#b8c4d2", "line": "#8a2a22"},
    "professional": {"plastic": "#c94a3f", "metal": "#c4cad1", "line": "#521e19"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}

class Frame:
    """Local (u, v) -> rig px: turned to ANGLE (u up and right, v down and right)."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def pt(self, u, v):
        return [round(u * self.c + v * self.s, 2), round(-u * self.s + v * self.c, 2)]

    def __call__(self, pts):
        return [self.pt(u, v) for u, v in pts]


def handle_pts(P, waist=0.0):
    """The handle (local): butt (u 0) along the full width, tapering to the ferrule end (u Hl, width Fw)."""
    Hl, Hw, Fw = P["Hl"], P["Hw"], P["Fw"]
    return [(0, -Hw / 2), (Hl * 0.42, -Hw / 2 + waist), (Hl * 0.74, -Hw / 2), (Hl, -Fw / 2),
            (Hl, Fw / 2), (Hl * 0.74, Hw / 2), (Hl * 0.42, Hw / 2 - waist), (0, Hw / 2)]


def shaft_pts(P):
    """The shaft + blade (local): from inside the handle to the tip, the blade flaring over its last Bl px."""
    L, Hl, Sw, Bw, Bl = P["L"], P["Hl"], P["Sw"], P["Bw"], P["Bl"]
    return [(Hl - 10, -Sw / 2), (L - Bl, -Sw / 2), (L - 3, -Bw / 2), (L, -Bw / 2),
            (L, Bw / 2), (L - 3, Bw / 2), (L - Bl, Sw / 2), (Hl - 10, Sw / 2)]


def collar_pts(P):
    Hl, Cl, Cw = P["Hl"], P["Cl"], P["Cw"]
    return [(Hl - 3, -Cw / 2), (Hl + Cl, -Cw / 2 + 2), (Hl + Cl, Cw / 2 - 2), (Hl - 3, Cw / 2)]


def parts(r, F, P):
    r.part("body", F.pt(0, 0), parent=None, std="body", z=0)


def shaft_part(r, F, P):
    r.part("shaft", F.pt(P["Hl"], 0), parent="body", z=-1)


def draw_rounded(r, P, F):
    L, Hl, Hw, Fw, Sw, Bw, Bl = (P[k] for k in ("L", "Hl", "Hw", "Fw", "Sw", "Bw", "Bl"))
    parts(r, F, P)
    hp = handle_pts(P, waist=2.5)
    r.poly(F(even(fillet(hp, [Hw / 2 - 2, 14, 12, 6, 6, 12, 14, Hw / 2 - 2]), 3)), "$plastic", smooth=True)
    band = [(8, Hw * 0.12), (Hl * 0.42, Hw * 0.12), (Hl * 0.74, Hw * 0.14), (Hl - 4, Fw * 0.14),
            (Hl - 4, Fw / 2 - 3), (Hl * 0.74, Hw / 2 - 3), (Hl * 0.42, Hw / 2 - 5.5), (8, Hw / 2 - 3)]
    r.poly(F(even(fillet(band, 5), 3)), "$plastic.shade", smooth=True, stroke="none")
    for v in (-Hw * 0.26, -Hw * 0.02):
        a, b = F.pt(Hl * 0.26, v), F.pt(Hl * 0.62, v)
        r.capsule(a, b, 3.2, fill="$plastic.shade", stroke="none")
    shaft_part(r, F, P)
    r.poly(F(even(fillet(shaft_pts(P), [3, 6, 6, 4, 4, 6, 6, 3]), 3)), "$metal", smooth=True)
    r.poly(F(even(fillet(collar_pts(P), 4), 2.5)), "$metal", smooth=True)
    sh = [(Hl + P["Cl"] + 2, Sw * 0.08), (L - Bl, Sw * 0.08), (L - 4, Bw * 0.1), (L - 4, Bw / 2 - 3.5),
          (L - Bl - 1, Sw / 2 - 3), (Hl + P["Cl"] + 2, Sw / 2 - 3)]
    r.poly(F(sh), "$metal.shade", stroke="none")


def draw_simple(r, P, F):
    L, Hl, Hw, Fw, Sw, Bw, Bl = (P[k] for k in ("L", "Hl", "Hw", "Fw", "Sw", "Bw", "Bl"))
    parts(r, F, P)
    hp = [(0, -Hw / 2 + 6), (6, -Hw / 2), (Hl * 0.74, -Hw / 2), (Hl, -Fw / 2),
          (Hl, Fw / 2), (Hl * 0.74, Hw / 2), (6, Hw / 2), (0, Hw / 2 - 6)]
    r.poly(F(fillet(hp, 2.5)), "$plastic")
    inner = [(1.5, -Hw / 2 + 6), (6, -Hw / 2 + 1.5), (Hl * 0.74, -Hw / 2 + 1.5), (Hl - 1.5, -Fw / 2 + 1.5),
             (Hl - 1.5, Fw / 2 - 1.5), (Hl * 0.74, Hw / 2 - 1.5), (6, Hw / 2 - 1.5), (1.5, Hw / 2 - 6)]
    lit, dark = shade_split(inner, (-2, Hw * 0.16), (Hl + 2, Fw * 0.06), least=4)
    if dark:
        r.poly(F(dark), "$plastic.shade", stroke="none")
    for v in (-Hw * 0.3, -Hw * 0.08):
        r.poly(F([(Hl * 0.2, v - 2), (Hl * 0.64, v - 2), (Hl * 0.64, v + 2), (Hl * 0.2, v + 2)]),
               "$plastic.shade", stroke="none")
    shaft_part(r, F, P)
    r.poly(F(fillet(shaft_pts(P), [0, 0, 0, 1.5, 1.5, 0, 0, 0])), "$metal")
    r.poly(F(fillet(collar_pts(P), 2)), "$metal")
    inner = [(P["Hl"] + P["Cl"] + 1, -Sw / 2 + 1.2), (L - Bl, -Sw / 2 + 1.2), (L - 3, -Bw / 2 + 1.2),
             (L - 1.2, -Bw / 2 + 1.2), (L - 1.2, Bw / 2 - 1.2), (L - 3, Bw / 2 - 1.2), (L - Bl, Sw / 2 - 1.2),
             (P["Hl"] + P["Cl"] + 1, Sw / 2 - 1.2)]
    lit, dark = shade_split(inner, (Hl, Sw * 0.05), (L + 2, Bw * 0.05), least=3)
    if dark:
        r.poly(F(dark), "$metal.shade", stroke="none")


def draw_professional(r, P, F):
    L, Hl, Hw, Fw, Sw, Bw, Bl = (P[k] for k in ("L", "Hl", "Hw", "Fw", "Sw", "Bw", "Bl"))
    parts(r, F, P)
    hp = handle_pts(P, waist=1.5)
    r.poly(F(fillet(hp, [Hw / 2 - 1.5, 10, 8, 3, 3, 8, 10, Hw / 2 - 1.5])), "$plastic")
    r.poly(F([(5, Hw * 0.16), (Hl * 0.42, Hw * 0.14), (Hl * 0.74, Hw * 0.16), (Hl - 1.5, Fw * 0.16),
              (Hl - 1.5, Fw / 2 - 0.9), (Hl * 0.74, Hw / 2 - 0.9), (Hl * 0.42, Hw / 2 - 2.3),
              (5, Hw / 2 - 1.2)]), "$plastic.shade", stroke="none")
    for v in (-Hw * 0.2, Hw * 0.02, Hw * 0.24):
        r.poly(F([(Hl * 0.2, v - 1), (Hl * 0.66, v - 1), (Hl * 0.66, v + 1), (Hl * 0.2, v + 1)]),
               "$plastic.shade", stroke="none")
    r.poly(F([(16, -Hw / 2 + 2.8), (Hl * 0.6, -Hw / 2 + 3.2), (Hl * 0.6, -Hw / 2 + 5.0),
              (16, -Hw / 2 + 5.0)]), "#ffffff", stroke="none")
    shaft_part(r, F, P)
    r.poly(F(fillet(shaft_pts(P), [0, 6, 4, 1, 1, 4, 6, 0])), "$metal")
    r.poly(F(fillet(collar_pts(P), [1.5, 1.5, 1.5, 1.5])), "$metal")
    Cl, Cw = P["Cl"], P["Cw"]
    r.poly(F([(Hl - 2, Cw * 0.12), (Hl + Cl - 0.7, Cw * 0.1), (Hl + Cl - 0.7, Cw / 2 - 2.5),
              (Hl - 2, Cw / 2 - 0.9)]), "$metal.shade", stroke="none")
    r.poly(F([(Hl + Cl + 1, Sw * 0.1), (L - Bl, Sw * 0.1), (L - 1.5, Bw * 0.1), (L - 1.5, Bw / 2 - 0.9),
              (L - 3, Bw / 2 - 0.9), (L - Bl, Sw / 2 - 0.8), (Hl + Cl + 1, Sw / 2 - 0.8)]), "$metal.shade",
           stroke="none")
    r.poly(F([(Hl + Cl + 6, -Sw / 2 + 1.2), (L - Bl - 6, -Sw / 2 + 1.2), (L - Bl - 6, -Sw / 2 + 2.6),
              (Hl + Cl + 6, -Sw / 2 + 2.6)]), "#ffffff", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "chunky soft handle with grip grooves and a fat steel shaft",
        "simple": "cut-card chamfered handle, straight shaft and squared blade, one chord shade",
        "professional": "slim real-ratio ribbed handle, silver ferrule, thin shaft and flared blade, gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    F = Frame()
    r = Rig("Screwdriver", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, P, F)
    r.view("side", {})
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = REAL_CM / float(P["L"])
    r.asset(size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": round(P["Hw"] * k, 1)})
    body = next(p for p in r.data["parts"] if p["id"] == "body")["joint"]
    F2 = Frame()
    g = F2.pt(P["Hl"] * 0.5, 0)
    spot = (round(body[0] + g[0], 2), round(body[1] + g[1], 2))
    r.wear("hand_r", "centre", fit="held", spot=spot)
    r.data["description"] = (
        f"{style.capitalize()} flat-blade screwdriver leaning 40 degrees, butt on the ground, blade tip up and "
        f"right: {LOOK[style]}; red plastic handle, silver steel shaft and blade. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch8",
                                                  "screwdriver"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"screwdriver-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
