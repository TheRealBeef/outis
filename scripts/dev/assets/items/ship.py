#!/usr/bin/env python3
"""ship (ocean liner) in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root = hull, pivot on the waterline: the sail clip bobs and rocks it), cabin (superstructure,
  behind the hull), funnel (behind the cabins), mast (behind), prop (the pennant, pivot at the mast head: sways and
  flutters), deck (drawing-less spot on the foredeck: what stands on the ship), wave (std leaf: the swell line in
  front of the hull's foot, stays level and rolls by); the same in every style;
- ``PROPS``: proportions per style; ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + hull colour variants.

    python scripts/dev/assets/items/ship.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/ship.py --style simple --save

Styles differ by shape language: rounded = one soft toy hull with big round corners, pill windows, round
portholes, a fat raked funnel, thick deep ink, flat; simple = cut-card straight-sided hull with small corners,
square portholes, slanted-front cabin blocks, straight-chord shades lower right; professional = a long low liner
at real ratios, three decks with glazing bands, lifeboats, one hard shade + gloss streaks, thin ink.
Water craft float (no ground shadow, items rules); items row motion "sail".

Rig coords: bow to the right, y down, the wave line's lowest point on y 0, x 0 under the hull's middle.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, chord_split, clip, even, fillet, thick  # noqa: E402

META = dict(id="ship", name="ship", emoji="1F6A2", group="travel_places", subgroup="transport-water",
            tags=["ship", "boat", "liner", "cruise", "ferry", "sea", "travel", "transport"], kind="vehicle",
            template="object_rigid", drawn="side", main="hull", tier=1,
            aliases=["passenger ship", "ocean liner", "cruise ship", "steamship"])

SKELETON = {
    "body": (None, "body", 0),
    "mast": ("body", None, -4),
    "prop": ("mast", "prop", -5),
    "funnel": ("body", None, -3),
    "cabin": ("body", None, -1),
    "deck": ("body", None, 1),
    "wave": ("body", "leaf", 2),
}

PROPS = {
    "rounded": {"wl": -10, "hull": [(-150, -64), (40, -64), (165, -82), (128, -6), (-128, -6), (-157, -36)],
                "trim": -27, "deck": (136, -75), "mast": (84, -92, -170), "wave": (-8, 3.0, 11, -168, 176)},
    "simple": {"wl": -10, "hull": [(-152, -62), (36, -62), (166, -80), (130, -6), (-126, -6), (-160, -32)],
               "trim": -26, "deck": (136, -72), "mast": (84, -90, -170), "wave": (-7, 2.6, 8, -170, 178)},
    "professional": {"wl": -9, "hull": [(-166, -50), (60, -53), (184, -68), (176, -40), (152, -6), (-140, -6),
                                        (-160, -20), (-172, -38)],
                     "trim": -20, "deck": (150, -63), "mast": (104, -88, -170), "wave": (-6, 2.2, 6.5, -174, 186)},
}
SIZE = {"h": 3600, "w": 7400}


def joints(P):
    mx, mfoot, mhead = P["mast"]
    return {"body": (0, P["wl"]), "mast": (mx, mfoot), "prop": (mx, mhead + 3), "funnel": (-30, -110),
            "cabin": (0, -64), "deck": P["deck"], "wave": (0, P["wave"][0])}


def part(r, J, pid):
    parent, std, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def wave_centre(P, step=4.0):
    y0, amp, _, x0, x1 = P["wave"]
    n = int((x1 - x0) / step)
    return [(round(x0 + (x1 - x0) * i / n, 2), round(y0 + amp * math.sin(2 * math.pi * 3.0 * i / n), 2))
            for i in range(n + 1)]


def band_window(y_top, y_bot, x0=-260, x1=260):
    return [(x0, y_top), (x1, y_top), (x1, y_bot), (x0, y_bot)]


def draw_rounded(r, J, P):
    hull = even(fillet(P["hull"], [18, 40, 9, 12, 12, 18]), 3)
    part(r, J, "body")
    r.poly(hull, "$hull", smooth=True)
    trim = clip(hull, band_window(P["trim"], 0))
    if trim:
        r.poly(trim, "$trim", stroke="none")
    for x in range(-108, 112, 31):
        r.circle(x, -45, 6, "$port", stroke="none")
    part(r, J, "cabin")
    r.poly(even(fillet([(-92, -122), (60, -122), (76, -88), (-92, -88)], [13, 13, 4, 4]), 3), "$cabin",
           smooth=True)
    r.poly(even(fillet([(-120, -96), (84, -96), (106, -56), (-120, -56)], [16, 18, 4, 4]), 3), "$cabin",
           smooth=True)
    for x in range(-104, 70, 26):
        r.rrect(x, -86, 15, 11, 5.5, "$window", stroke="none")
    for x in (14, 36):
        r.rrect(x, -115, 17, 11, 5.5, "$window", stroke="none")
    part(r, J, "funnel")
    fun = even(fillet([(-52, -112), (-10, -112), (-26, -162), (-66, -162)], [4, 4, 10, 10]), 3)
    r.poly(fun, "$trim", smooth=True)
    cap = clip(fun, band_window(-200, -149))
    if cap:
        r.poly(cap, "$cap", smooth=True, stroke="none")
    mx, mfoot, mhead = P["mast"]
    part(r, J, "mast")
    r.capsule((mx, mfoot), (mx, mhead), 4.6, fill="$metal")
    part(r, J, "prop")
    r.poly(even(fillet([(mx - 1, mhead - 1), (mx - 34, mhead + 9), (mx - 1, mhead + 20)], [3, 6, 3]), 2.5), "$flag",
           smooth=True)
    part(r, J, "deck")
    part(r, J, "wave")
    r.poly(thick(wave_centre(P), P["wave"][2]), "$water", smooth=True)


def draw_simple(r, J, P):
    hull = fillet(P["hull"], 3, 2)
    part(r, J, "body")
    r.poly(hull, "$hull")
    upper = clip(hull, band_window(-200, P["trim"]))
    _, dark = chord_split(upper, (-10, P["trim"] + 2), (170, -70), least=6)
    if dark:
        r.poly(dark, "$hull.shade", stroke="none")
    trim = clip(hull, band_window(P["trim"], 0))
    if trim:
        r.poly(trim, "$trim", stroke="none")
    for x in range(-112, 112, 30):
        r.rrect(x - 5, -50, 10, 10, 1.5, "$port", stroke="none")
    part(r, J, "cabin")
    top = fillet([(-88, -120), (54, -120), (70, -90), (-88, -90)], 2.5, 2)
    r.poly(top, "$cabin")
    low = fillet([(-118, -94), (82, -94), (104, -56), (-118, -56)], 2.5, 2)
    r.poly(low, "$cabin")
    for shape in (low, top):
        _, d = chord_split(shape, (20, max(p[1] for p in shape) + 1), (110, min(p[1] for p in shape) - 6), least=6)
        if d:
            r.poly(d, "$cabin.shade", stroke="none")
    for x in range(-106, 76, 26):
        r.rect(x, -85, 15, 11, "$window", r=1.5, stroke="none")
    for x in (12, 34):
        r.rect(x, -113, 17, 11, "$window", r=1.5, stroke="none")
    part(r, J, "funnel")
    fun = fillet([(-50, -112), (-12, -112), (-26, -160), (-62, -160)], 2.5, 2)
    r.poly(fun, "$trim")
    _, d = chord_split(fun, (-30, -112), (-20, -160), least=5)
    if d:
        r.poly(d, "$trim.shade", stroke="none")
    cap = clip(fun, band_window(-200, -148))
    if cap:
        r.poly(cap, "$cap", stroke="none")
    mx, mfoot, mhead = P["mast"]
    part(r, J, "mast")
    r.rect(mx - 2.8, mhead, 5.6, mfoot - mhead, "$metal", r=0.8)
    part(r, J, "prop")
    r.poly([(mx - 1, mhead), (mx - 34, mhead + 9), (mx - 1, mhead + 19)], "$flag")
    part(r, J, "deck")
    part(r, J, "wave")
    r.poly(thick(wave_centre(P, 6.0), P["wave"][2], join="mitre"), "$water")


def draw_professional(r, J, P):
    hull = fillet(P["hull"], [4, 30, 3, 20, 4, 4, 6, 6], 3)
    part(r, J, "body")
    r.poly(hull, "$hull")
    shade = clip(hull, band_window(P["trim"] - 9, P["trim"]))
    if shade:
        r.poly(shade, "$hull.shade", stroke="none")
    trim = clip(hull, band_window(P["trim"], 0))
    if trim:
        r.poly(trim, "$trim")
    r.poly([(-148, -47), (-40, -49), (-40, -44), (-146, -42)], "$hull.light", stroke="none")
    for x in range(-138, 150, 18):
        r.circle(x, -36, 2.8, "$water", stroke="none")
    part(r, J, "cabin")
    r.poly(fillet([(-44, -116), (66, -116), (78, -96), (-44, -96)], [3, 3, 0, 0], 3), "$cabin")
    r.poly(fillet([(-118, -98), (90, -98), (110, -76), (-118, -76)], [3, 3, 0, 0], 3), "$cabin")
    r.poly(fillet([(-148, -78), (116, -78), (140, -52), (-152, -52)], [3, 3, 0, 0], 3), "$cabin")
    for x0, x1, y0 in ((-44, 72, -98), (-118, 100, -78)):
        r.poly([(x0 + 4, y0), (x1, y0), (x1 + 3, y0 + 5), (x0 + 4, y0 + 5)], "$cabin.shade", stroke="none")
    r.rrect(-140, -70, 262, 7, 2.5, "$window")
    r.rrect(-110, -92, 204, 7, 2.5, "$window")
    r.poly([(-36, -110), (62, -110), (68, -104), (-36, -104)], "$window")
    for x in (-118, -80, -42, -4, 34):
        r.capsule((x, -82), (x + 22, -82), 4.2, fill="$boat")
    part(r, J, "funnel")
    fun = fillet([(-56, -114), (-18, -114), (-34, -158), (-70, -158)], [0, 0, 3, 3], 3)
    r.poly(fun, "$trim")
    d = clip(fun, [(-30, -160), (0, -160), (0, -100), (-24, -100)])
    if d:
        r.poly(d, "$trim.shade", stroke="none")
    r.poly([(-58, -137), (-55, -120), (-51, -120), (-55, -137)], "$trim.light", stroke="none")
    cap = clip(fun, band_window(-200, -148))
    if cap:
        r.poly(cap, "$cap", stroke="none")
    mx, mfoot, mhead = P["mast"]
    part(r, J, "mast")
    r.poly([(mx - 2.4, mhead), (mx + 2.4, mhead), (mx + 2.8, mfoot), (mx - 2.8, mfoot)], "$metal")
    r.poly([(mx - 13, mhead + 22), (mx + 11, mhead + 22), (mx + 11, mhead + 27), (mx - 13, mhead + 27)], "$metal")
    part(r, J, "prop")
    r.poly([(mx - 1, mhead + 1), (mx - 28, mhead + 3), (mx - 25, mhead + 9), (mx - 28, mhead + 15),
            (mx - 1, mhead + 13)], "$flag")
    part(r, J, "deck")
    part(r, J, "wave")
    r.poly(thick(wave_centre(P, 3.0), P["wave"][2]), "$water", smooth=True)


COLOURS = {
    "rounded": {"hull": "#3d8bff", "trim": "#e8443a", "cabin": "#fff3dc", "window": "#3d8bff", "port": "#bfe3ff",
                "cap": "#4a4f5a", "metal": "#b8c4d2", "flag": "#ffd23f", "water": "#bfe3ff", "line": "#143468"},
    "simple": {"hull": "#3d8bff", "trim": "#e8443a", "cabin": "#fff3dc", "window": "#3d8bff", "port": "#bfe3ff",
               "cap": "#4a4f5a", "metal": "#b8c4d2", "flag": "#ffd23f", "water": "#bfe3ff", "line": "#25549a"},
    "professional": {"hull": "#3a7cc4", "trim": "#c94a3f", "cabin": "#f8efdc", "window": "#2c4c7c",
                     "cap": "#3b4048", "metal": "#9b9ea3", "flag": "#e2b843", "water": "#a9cdec", "boat": "#d9843a",
                     "line": "#173250"},
}
VARIANTS = {
    "green": {"rounded": ("#5cc46a", "#1f4a24"), "simple": ("#5cc46a", "#2f6e38"),
              "professional": ("#4e9a58", "#1f3e23")},
    "black": {"rounded": ("#5d636e", "#24272d"), "simple": ("#5d636e", "#33373e"),
              "professional": ("#5a5f68", "#1f2227")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft toy hull with pill windows, round portholes and a fat raked funnel",
        "simple": "cut-card hull and slanted-front cabin blocks with square portholes and straight-chord shades",
        "professional": "long low liner with three glazed decks, lifeboats, a raked funnel and gloss streaks"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Ship", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"hull": fill, "line": ink})
    r.data["description"] = (f"{style.capitalize()} ocean liner afloat, bow to the right: {LOOK[style]}; blue hull "
                             f"(variants green, black), red boot-top and funnel, cream cabins, yellow pennant. "
                             f"sail = bobs and rocks on the swell, pennant flutters, the wave line rolls by; "
                             f"part deck = the foredeck spot to stand things on.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch4",
                                                  "ship"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"ship-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
