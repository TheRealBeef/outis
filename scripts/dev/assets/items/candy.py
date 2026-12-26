#!/usr/bin/env python3
""""candy" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, pivot at the sweet's centre), the same in every style (one piece: nothing moves; the
  food default motion pulse grows the whole drawing);
- ``PROPS``: per style the sweet (core radii), the twist and the fanned ends;
- ``draw_<style>(r, J, P)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + the lemon / mint / grape colour variants.

    python scripts/dev/assets/items/candy.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/candy.py --style simple --save

A twist-wrapped hard sweet lying on its side: an oval middle in a red wrapper with white diagonal stripes, a
twist at each side and the wrapper's ends fanned out in pleats. Rounded = a puffy toy sweet, soft three-lobed
ends, chunky stripes, one soft shade crescent low right; simple = a cut-card sweet: a faceted middle, straight
zigzag ends, straight-chord shade; professional = a real-ratio flatter sweet, finely ruffled ends with pleat
creases, hard shade + white gloss streak.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, crescent, ellipse_points, spline  # noqa: E402

META = dict(id="candy", name="candy", emoji="1F36C", group="food_drink", subgroup="food-sweet",
            tags=["candy", "sweet", "sweets", "bonbon", "hard candy", "wrapped", "treat", "snack", "sugar"],
            kind="food", template="object_rigid", drawn="side", main="wrapper", tier=1, aliases=["sweet", "bonbon"])

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"rx": 50, "ry": 40, "E": 46, "W": 100, "neck": 11, "sw": 13, "gap": 30},
    "simple": {"rx": 48, "ry": 37, "E": 44, "W": 98, "neck": 10, "sw": 12, "gap": 28},
    "professional": {"rx": 46, "ry": 33, "E": 40, "W": 98, "neck": 8, "sw": 9, "gap": 22},
}
for _p in PROPS.values():
    _p["cy"] = -_p["E"]
    _p["size"] = {"h": round(6.0 * 2 * _p["E"] / (2 * _p["W"]), 1), "w": 6.0, "d": 2.4}

COLOURS = {
    "rounded": {"wrapper": "#e8443a", "stripe": "#fff3dc", "line": "#5a1410"},
    "simple": {"wrapper": "#e8443a", "stripe": "#fff3dc", "line": "#8a2a20"},
    "professional": {"wrapper": "#c94a3f", "stripe": "#f8efdc", "gloss": "#ffffff", "line": "#501d19"},
}
VARIANTS = {
    "lemon": {"rounded": {"wrapper": "#ffd23f", "line": "#5a4410"}, "simple": {"wrapper": "#ffd23f", "line": "#8a6a1a"},
              "professional": {"wrapper": "#e2b843", "line": "#5a4618"}},
    "mint": {"rounded": {"wrapper": "#5cc46a", "line": "#1f4a24"}, "simple": {"wrapper": "#5cc46a", "line": "#2e6a36"},
             "professional": {"wrapper": "#4e9a58", "line": "#1f3e24"}},
    "grape": {"rounded": {"wrapper": "#9b6bff", "line": "#2e1a5a"}, "simple": {"wrapper": "#9b6bff", "line": "#4e3290"},
              "professional": {"wrapper": "#7b5ea8", "line": "#30244a"}},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}


def joints(P):
    return {"body": (0, P["cy"])}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def at(P, pts, side=1):
    """Points given for the right end (x out from the centre, y from the centre line) placed on one side."""
    return [(round(side * x, 2), round(P["cy"] + y, 2)) for x, y in pts]


def stripe(P, x0, w, lean=0.55):
    """A diagonal band through (x0, centre) leaning right at the top (quad, long enough to cross the oval)."""
    h = P["ry"] + 6
    return [(x0 - w / 2 - lean * h, P["cy"] + h), (x0 + w / 2 - lean * h, P["cy"] + h),
            (x0 + w / 2 + lean * h, P["cy"] - h), (x0 - w / 2 + lean * h, P["cy"] - h)]


def draw_rounded(r, J, P):
    rx, ry, E, W, n = P["rx"], P["ry"], P["E"], P["W"], P["neck"]
    part(r, J, "body")
    fan = [(rx - 12, -n - 4), (rx + 6, -n), (rx + 22, -24), (W - 14, -E + 2), (W - 2, -E + 4), (W - 6, -22),
           (W, 0), (W - 6, 22), (W - 2, E - 4), (W - 14, E - 2), (rx + 22, 24), (rx + 6, n), (rx - 12, n + 4)]
    for s in (1, -1):
        r.poly(at(P, spline(fan, per=5), s), "$wrapper", smooth=True)
        r.ellipse(s * (rx + 6), P["cy"], 9, n + 4, "$wrapper")
    for s in (1, -1):
        r.poly(at(P, [(rx + 14, 3), (W - 12, 16), (W - 16, 28), (rx + 16, 9)], s), "$wrapper.shade",
               stroke="none")
    core = ellipse_points(0, P["cy"], rx, ry, 56)
    r.poly(core, "$wrapper", smooth=True)
    r.poly(crescent(0, P["cy"], rx - 4, ry - 4, -20, 110, 11), "$wrapper.shade", smooth=True, stroke="none")
    inner = ellipse_points(0, P["cy"], rx - 1, ry - 1, 40)
    for x0 in (-P["gap"], 0, P["gap"]):
        band = clip(stripe(P, x0, P["sw"]), inner)
        if band:
            r.poly(band, "$stripe", stroke="none")


def draw_simple(r, J, P):
    rx, ry, E, W, n = P["rx"], P["ry"], P["E"], P["W"], P["neck"]
    part(r, J, "body")
    fan = [(rx - 10, -n - 3), (rx + 10, -n), (W - 4, -E), (W - 16, -E * 0.45), (W, 0), (W - 16, E * 0.45),
           (W - 4, E), (rx + 10, n), (rx - 10, n + 3)]
    for s in (1, -1):
        r.poly(at(P, fan, s), "$wrapper")
        r.rrect(s * (rx + 6) - 7, P["cy"] - n - 4, 14, 2 * n + 8, 2, "$wrapper")
    for s in (1, -1):
        r.poly(at(P, [(rx + 12, 2), (W - 16, E * 0.45), (W - 4, E), (rx + 12, n - 1)], s), "$wrapper.shade",
               stroke="none")
    core = ellipse_points(0, P["cy"], rx, ry, 12)
    r.poly(core, "$wrapper")
    a, b = (-rx * 0.25, P["cy"] + ry), (rx, P["cy"] - ry * 0.15)
    _, dark = chord_split(core, a, b, least=6)
    if dark:
        r.poly(dark, "$wrapper.shade", stroke="none")
    for x0 in (-P["gap"], 0, P["gap"]):
        band = clip(stripe(P, x0, P["sw"]), core)
        if not band:
            continue
        r.poly(band, "$stripe", stroke="none")
        _, sd = chord_split(band, a, b, least=3)
        if sd:
            r.poly(sd, "$stripe.shade", stroke="none")


def draw_professional(r, J, P):
    rx, ry, E, W, n = P["rx"], P["ry"], P["E"], P["W"], P["neck"]
    part(r, J, "body")
    edge = [(W - 4 + 4 * math.cos(math.radians(90 * k)), E * k / 4) for k in range(-4, 5)]
    fan = ([(rx - 10, -n - 2), (rx + 8, -n), (rx + 26, -E * 0.55), (W - 12, -E + 1)] + edge
           + [(W - 12, E - 1), (rx + 26, E * 0.55), (rx + 8, n), (rx - 10, n + 2)])
    for s in (1, -1):
        r.poly(at(P, spline(fan, per=4), s), "$wrapper", smooth=True)
    for s in (1, -1):
        for y1 in (-E * 0.5, E * 0.05):
            r.poly(at(P, [(rx + 12, -1.5 + y1 * 0.08), (W - 10, y1 - 1.8), (W - 10, y1 + 1.8), (rx + 12, 1.5 + y1 * 0.08)],
                      s), "$wrapper.shade", stroke="none")
        r.poly(at(P, [(rx + 14, 3), (W - 10, E * 0.5), (W - 12, E - 4), (rx + 26, E * 0.5), (rx + 12, n - 1)], s),
               "$wrapper.shade", stroke="none")
    for s in (1, -1):
        r.ellipse(s * (rx + 5), P["cy"], 7, n + 3, "$wrapper")
    core = ellipse_points(0, P["cy"], rx, ry, 64)
    r.poly(core, "$wrapper", smooth=True)
    shade = crescent(0, P["cy"], rx - 1.5, ry - 1.5, -25, 115, 9)
    r.poly(shade, "$wrapper.shade", smooth=True, stroke="none")
    inner = ellipse_points(0, P["cy"], rx - 0.5, ry - 0.5, 48)
    for x0 in (-2 * P["gap"], -P["gap"], 0, P["gap"], 2 * P["gap"]):
        band = clip(stripe(P, x0, P["sw"]), inner)
        if not band:
            continue
        r.poly(band, "$stripe", stroke="none")
        sd = clip(shade, band) if len(shade) > 2 else []
        if sd and min(max(q[k] for q in sd) - min(q[k] for q in sd) for k in (0, 1)) >= 3:
            r.poly(sd, "$stripe.shade", stroke="none")
    r.ellipse(-rx * 0.5, P["cy"] - ry * 0.55, 3.0, 12, "$gloss", rotate=70, stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "puffy toy sweet with soft three-lobed ends and chunky stripes",
        "simple": "cut-card faceted sweet with straight zigzag ends and a straight-chord shade",
        "professional": "flatter real-ratio sweet with finely ruffled pleated ends, a hard shade and a gloss streak"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Candy", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=P["size"], **META)
    DRAW[style](r, J, P)
    for name, cols in VARIANTS.items():
        r.variant("colour", name, colours=cols[style])
    r.data["description"] = (f"{style.capitalize()} twist-wrapped hard sweet on its side, red wrapper with white "
                             f"diagonal stripes and pleated fanned ends: {LOOK[style]}; colour variants lemon, mint "
                             f"and grape.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch6",
                                                  "candy"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"candy-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
