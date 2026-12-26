#!/usr/bin/env python3
"""School in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0: two wings, a centre block with a gable, a clock and a belfry) + bell (hangs in
  the belfry from its yoke: states still / ring), the same in every style;
- ``PROPS``: proportions per style (wing half width / height, centre block, gable, belfry);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + bell states + the lights-on variant.

    python scripts/dev/assets/items/school.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/school.py --style simple --save

Styles differ by shape language: rounded = one soft toy hull (wings, centre block, gable, belfry) with the faces
laid on, rounded window tiles, arched door, round clock, flat; simple = cut-card blocks with small corners, faceted
clock, one straight-chord shade on each block's lower right; professional = real ratios (long low wings, cornice,
slate roof, framed windows with glazing bars, pediment, steps), under-eave shade and a return face, gloss streaks.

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

from outis_anim import Rig, even, fillet, shade_split  # noqa: E402

META = dict(id="school", name="school", emoji="1F3EB", group="travel_places", subgroup="place-building",
            tags=["school", "building", "education", "class", "bell", "place"], kind="place",
            template="object_rigid", size_cm={"h": 1500, "w": 2600}, drawn="side", main="walls", tier=1,
            aliases=["schoolhouse", "school building"])

# part id: (parent, z); the bell hangs in the belfry opening in front of the body
SKELETON = {"body": (None, 0), "bell": ("body", 1)}

PROPS = {
    "rounded": {"W": 136, "Hw": 76, "roof": 14, "C": 46, "Hc": 100, "G": 36, "eave": 8, "bw": 15, "bh": 24,
                "cap": 18},
    "simple": {"W": 140, "Hw": 74, "roof": 12, "C": 44, "Hc": 100, "G": 34, "eave": 7, "bw": 14, "bh": 24,
               "cap": 18},
    "professional": {"W": 150, "Hw": 70, "roof": 10, "C": 38, "Hc": 98, "G": 26, "eave": 6, "bw": 12, "bh": 24,
                     "cap": 20},
}


def joints(P):
    top = -(P["Hc"] + P["G"] - 6)
    return {"body": (0, 0), "bell": (0, top - P["bh"] + 5)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std="body" if pid == "body" else None, z=z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def big(poly, least=7.5):
    return len(poly) > 2 and min(max(p[k] for p in poly) - min(p[k] for p in poly) for k in (0, 1)) >= least


def cols(C, W, n, w):
    """Left edges of n windows w wide spread evenly over a wing (C .. W) on both sides."""
    gap = (W - C - n * w) / (n + 1)
    right = [C + gap + i * (w + gap) for i in range(n)]
    return [-(x + w) for x in right] + right


def geo(P):
    """Shared landmarks (y up the page is negative)."""
    Hc, G = P["Hc"], P["G"]
    floor = -(Hc + G - 6)
    return {"apex": -(Hc + G), "floor": floor, "btop": floor - P["bh"], "ctop": floor - P["bh"] - P["cap"],
            "clock": (0, -Hc - G * 0.4)}


def draw_rounded(r, J, P):
    W, Hw, C, Hc, G, e, bw = P["W"], P["Hw"], P["C"], P["Hc"], P["G"], P["eave"], P["bw"]
    g = geo(P)
    part(r, J, "body")
    r.rrect(-W, -Hw, W * 2, Hw, 14, "$walls")
    r.rrect(-W - 4, -Hw - P["roof"], W * 2 + 8, P["roof"] + 8, 8, "$roof")
    r.rrect(-C, -Hc, C * 2, Hc, 12, "$walls")
    gable = [(-C - e, -Hc + 6), (0, g["apex"]), (C + e, -Hc + 6)]
    r.poly(even(fillet(gable, 9), 3), "$trim", smooth=True)
    r.rrect(-bw - 2, g["btop"], bw * 2 + 4, P["bh"] + 4, 6, "$trim")
    cap = [(-bw - 6, g["btop"] + 3), (0, g["ctop"]), (bw + 6, g["btop"] + 3)]
    r.poly(even(fillet(cap, 6), 2.5), "$roof", smooth=True)
    r.rrect(-bw + 3, g["btop"] + 5, (bw - 3) * 2, P["bh"] - 6, 5, "$dark", stroke="none")
    r.rrect(-C + 4, -Hc - 2, C * 2 - 8, 8, 4, "$trim", stroke="none")
    cx, cy = g["clock"]
    r.circle(cx, cy, 12, "$face", stroke="none")
    r.poly(even(fillet([(cx - 2.2, cy + 2.2), (cx - 2.2, cy - 8), (cx + 2.2, cy - 8), (cx + 2.2, cy - 2.2),
                        (cx + 6.5, cy - 2.2), (cx + 6.5, cy + 2.2)], 1.5), 1.5), "$dark", stroke="none")
    for x in cols(C, W, 3, 18):
        if True:
            for y in (-60, -32):
                r.rrect(x, y, 18, 20, 6, "$window", stroke="none")
    for x in (-32, 14):
        r.rrect(x, -88, 18, 22, 6, "$window", stroke="none")
    r.path("M -14 0 L -14 -26 Q -14 -42 0 -42 Q 14 -42 14 -26 L 14 0 Z", "$door", stroke="none")
    part(r, J, "bell")
    draw_bell_round(r, J)


def draw_bell_round(r, J):
    x, y = J["bell"]
    r.path(f"M {x - 3} {y + 1} Q {x - 6} {y + 2} {x - 6} {y + 8} L {x - 9} {y + 14} L {x + 9} {y + 14} "
           f"L {x + 6} {y + 8} Q {x + 6} {y + 2} {x + 3} {y + 1} Z", "$bell")


def chord(r, poly, a, b, fill, shade):
    lit, dark = shade_split(poly, a, b, least=7.5)
    if not big(dark):
        lit, dark = poly, []
    if big(lit):
        r.poly(lit, fill, stroke="none")
    if dark:
        r.poly(dark, shade, stroke="none")


def facets(cx, cy, rad, n=10):
    return [(cx + rad * math.cos(2 * math.pi * k / n - math.pi / 2), cy + rad * math.sin(2 * math.pi * k / n - math.pi / 2))
            for k in range(n)]


def draw_simple(r, J, P):
    W, Hw, C, Hc, G, e, bw = P["W"], P["Hw"], P["C"], P["Hc"], P["G"], P["eave"], P["bw"]
    g = geo(P)
    part(r, J, "body")
    r.rrect(-W, -Hw, W * 2, Hw, 3, "$walls")
    r.poly([(-W - 5, -Hw + 2), (-W + 6, -Hw - P["roof"]), (W - 6, -Hw - P["roof"]), (W + 5, -Hw + 2)],
           "$roof")
    r.rrect(-C, -Hc, C * 2, Hc, 3, "$walls")
    r.poly([(-C - e, -Hc + 2), (0, g["apex"]), (C + e, -Hc + 2)], "$trim")
    r.rrect(-bw, g["btop"], bw * 2, P["bh"] + 2, 2, "$trim")
    r.poly([(-bw - 5, g["btop"] + 2), (0, g["ctop"]), (bw + 5, g["btop"] + 2)], "$roof")
    for x0, x1 in ((-W, -C), (C, W)):
        wing = rect(x0, -Hw, x1, 0)
        chord(r, wing, (x1, -Hw * 0.55), (x1 - (x1 - x0) * 0.5, 0), "$walls", "$walls.shade")
    centre = rect(-C, -Hc, C, 0)
    a, b = (C, -Hc * 0.6), (-C * 0.3, 0)
    chord(r, centre, a, b, "$walls", "$walls.shade")
    gab = [(-C - e + 4, -Hc + 1), (0, g["apex"] + 4), (C + e - 4, -Hc + 1)]
    chord(r, gab, (C * 0.55, -Hc - G * 0.75), (C * 0.05, -Hc + 1), "$trim", "$trim.shade")
    r.rrect(-bw + 4, g["btop"] + 5, (bw - 4) * 2, P["bh"] - 6, 1.5, "$dark", stroke="none")
    cx, cy = g["clock"]
    r.poly(facets(cx, cy, 11.5), "$face", stroke="none")
    r.poly([(cx - 1.8, cy + 1.8), (cx - 1.8, cy - 7.5), (cx + 1.8, cy - 7.5), (cx + 1.8, cy - 1.8), (cx + 6.5, cy - 1.8),
            (cx + 6.5, cy + 1.8)], "$dark", stroke="none")
    for x in cols(C, W, 3, 18):
        side = 1 if x > 0 else -1
        if True:
            for y in (-58, -30):
                r.rrect(x, y, 18, 20, 2, "$window", stroke="none")
    for x in (-31, 13):
        r.rrect(x, -86, 18, 22, 2, "$window", stroke="none")
    r.poly([(-14, 0), (-14, -34), (-9, -40), (9, -40), (14, -34), (14, 0)], "$door", stroke="none")
    part(r, J, "bell")
    x, y = J["bell"]
    r.poly([(x - 3, y + 1), (x + 3, y + 1), (x + 6, y + 8), (x + 9, y + 14), (x - 9, y + 14), (x - 6, y + 8)],
           "$bell")


def draw_professional(r, J, P):
    W, Hw, C, Hc, G, e, bw = P["W"], P["Hw"], P["C"], P["Hc"], P["G"], P["eave"], P["bw"]
    g = geo(P)
    part(r, J, "body")
    r.poly(rect(-W, -Hw, W, 0), "$walls")
    r.poly([(-W - 3, -Hw + 1), (-W + 8, -Hw - P["roof"]), (W - 8, -Hw - P["roof"]), (W + 3, -Hw + 1)],
           "$roof")
    r.poly(rect(-W - 3, -Hw - 1, W + 3, -Hw + 3), "$trim")
    r.poly(rect(-C, -Hc, C, 0), "$walls")
    r.poly(rect(C - 6, -Hc, C, 0), "$walls.shade", stroke="none")
    r.poly([(-C - e, -Hc + 1), (0, g["apex"]), (C + e, -Hc + 1)], "$trim")
    r.poly([(-C + 8, -Hc - 3), (0, g["apex"] + 6), (C - 8, -Hc - 3)], "$trim.shade", stroke="none")
    r.poly(rect(-C - e, -Hc - 1, C + e, -Hc + 3), "$trim")
    r.poly(rect(-bw, g["btop"], bw, g["floor"] + 2), "$trim")
    r.poly([(-bw - 4, g["btop"] + 1), (0, g["ctop"]), (bw + 4, g["btop"] + 1)], "$roof")
    r.poly(rect(-bw + 3.5, g["btop"] + 4, bw - 3.5, g["floor"] - 1), "$dark", stroke="none")
    r.poly(rect(-W, -Hw + 3, -C, -Hw + 7), "$walls.shade", stroke="none")
    r.poly(rect(C, -Hw + 3, W, -Hw + 7), "$walls.shade", stroke="none")
    cx, cy = g["clock"]
    r.circle(cx, cy, 8.5, "$face")
    r.poly([(cx - 1, cy + 1), (cx - 1, cy - 6), (cx + 1, cy - 6), (cx + 1, cy - 1), (cx + 4.5, cy - 1),
            (cx + 4.5, cy + 1)], "$dark", stroke="none")
    r.poly([(cx - 6.5, cy - 2), (cx - 4, cy - 6), (cx - 2.6, cy - 5.4), (cx - 5, cy - 1)], "#ffffff",
           stroke="none")
    for x in cols(C, W, 3, 17):
        for y in (-56, -28):
            window(r, x, y, 17, 20)
    for x in (-28, 12):
        window(r, x, -86, 16, 22)
    r.poly(rect(-15, -40, 15, -6), "$trim")
    r.poly(rect(-11, -36, 11, -6), "$door")
    r.poly(rect(-2, -36, 2, -6), "$door.shade", stroke="none")
    r.poly(rect(-22, -8, 22, -4), "$step")
    r.poly(rect(-26, -4, 26, 0), "$step")
    part(r, J, "bell")
    x, y = J["bell"]
    r.path(f"M {x - 2.5} {y + 1} Q {x - 5} {y + 2} {x - 5} {y + 8} L {x - 7} {y + 13} L {x + 7} {y + 13} "
           f"L {x + 5} {y + 8} Q {x + 5} {y + 2} {x + 2.5} {y + 1} Z", "$bell")
    r.poly([(x - 4.2, y + 9.5), (x - 3.6, y + 4), (x - 0.4, y + 3.4), (x - 0.8, y + 9.5)], "$bell.light", stroke="none")


def window(r, x, y, w, h, gloss=False):
    r.poly(rect(x, y, x + w, y + h), "$window")
    mx, my, t = x + w / 2, y + h / 2, 1.2
    r.poly([(mx - t, y), (mx + t, y), (mx + t, my - t), (x + w, my - t), (x + w, my + t), (mx + t, my + t),
            (mx + t, y + h), (mx - t, y + h), (mx - t, my + t), (x, my + t), (x, my - t), (mx - t, my - t)],
           "$trim", stroke="none")
    if gloss:
        r.poly([(x + 1.5, my - 2.5), (x + 3.5, y + 2), (x + 6, y + 2), (x + 1.5, my + 1)], "#ffffff",
               stroke="none")


COLOURS = {
    "rounded": {"walls": "#e8443a", "trim": "#fff3dc", "roof": "#9aa3ad", "window": "#bfe3ff", "door": "#c98a4b",
                "face": "#ffffff", "dark": "#4a4f5a", "bell": "#f0b040", "line": "#5a1410"},
    "simple": {"walls": "#e8443a", "trim": "#fff3dc", "roof": "#9aa3ad", "window": "#bfe3ff", "door": "#c98a4b",
               "face": "#ffffff", "dark": "#4a4f5a", "bell": "#ffd23f", "line": "#8b2923"},
    "professional": {"walls": "#c94a3f", "trim": "#f8efdc", "roof": "#7d848e", "window": "#a9cbe8",
                     "door": "#975f3c", "face": "#ffffff", "dark": "#4a4f5a", "bell": "#e2b843",
                     "step": "#c4cad1", "line": "#501e19"},
}
LIGHTS = {s: {"window": "#ffd23f" if s != "professional" else "#e2b843"} for s in COLOURS}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft toy hull with rounded window tiles, an arched door and a round clock",
        "simple": "crisp cut-card blocks, a faceted clock and one straight shade cut on each block",
        "professional": "long low wings with a slate roof and cornice, framed windows, a pediment, steps and gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("School", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("still", {"bell": {"rotate": 0}})
    r.state("ring", {"bell": {"rotate": 24}})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} school, front facade: {LOOK[style]}; red brick wings and centre "
                             "block, white gable with a clock, belfry with a golden bell (states still / ring: the "
                             "bell swings); variant lights on (warm windows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "school"),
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
        sheet.save(os.path.join(a.out, f"school-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
