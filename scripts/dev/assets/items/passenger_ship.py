#!/usr/bin/env python3
"""passenger_ship (a modern cruise ship) in every style from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root = hull, pivot on the waterline: the sail clip bobs and rocks it), decks (the tall
  stack of cabin decks), boats (the lifeboat row), funnel (aft, behind the decks), mast (radar mast over the
  bridge), prop (the pennant, pivot at the mast head: sways), deck (drawing-less spot on the foredeck: what
  stands on the ship), wave (std leaf: the swell line, stays level and rolls by); the same in every style;
- ``PROPS``: proportions per style; ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + hull colour variants + lights on.

    python scripts/dev/assets/items/passenger_ship.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/passenger_ship.py --style simple --save

Told apart from "ship" (the low blue liner with a red funnel): white hull with a blue band, a tall slab of
balcony decks nearly as long as the hull, a row of orange lifeboats and a blue fin funnel far aft.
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

from outis_anim import Rig, clip, even, fillet, shade_split, thick  # noqa: E402

META = dict(id="passenger_ship", name="passenger ship", emoji="1F6F3 FE0F", group="travel_places",
            subgroup="transport-water", kind="vehicle", template="object_rigid", drawn="side", main="hull", tier=2,
            tags=["passenger ship", "cruise ship", "ship", "boat", "cruise", "holiday", "sea", "travel", "transport"],
            aliases=["cruise ship", "cruise liner", "passenger liner"])
SIZE = {"h": 5000, "w": 10800}

SKELETON = {
    "body": (None, "body", 0),
    "mast": ("body", None, -4),
    "prop": ("mast", "prop", -5),
    "funnel": ("body", None, -3),
    "decks": ("body", None, -1),
    "boats": ("body", None, 1),
    "deck": ("body", None, 1),
    "wave": ("body", "leaf", 2),
}

PROPS = {
    "rounded": {"wl": -10, "hull": [(-160, -58), (70, -58), (170, -76), (132, -6), (-134, -6), (-164, -30)],
                "boot": -21, "band": (-49, -35), "deck": (134, -70), "mast": (54, -134, -178),
                "wave": (-8, 3.0, 11, -172, 178)},
    "simple": {"wl": -10, "hull": [(-164, -56), (74, -56), (176, -74), (138, -6), (-142, -6), (-168, -28)],
               "boot": -20, "band": (-46, -34), "deck": (138, -67), "mast": (58, -132, -176),
               "wave": (-7, 2.6, 8, -178, 184)},
    "professional": {"wl": -9, "hull": [(-184, -46), (96, -46), (194, -60), (178, -30), (166, -6), (-166, -6),
                                        (-180, -20)],
                     "boot": -16, "band": (-38, -30), "deck": (158, -55), "mast": (56, -130, -176),
                     "wave": (-6, 2.2, 6.5, -192, 200)},
}


def joints(P):
    mx, mfoot, mhead = P["mast"]
    return {"body": (0, P["wl"]), "mast": (mx, mfoot), "prop": (mx, mhead + 3), "funnel": (-84, -132),
            "decks": (-20, P["hull"][0][1]), "boats": (-20, P["hull"][0][1] - 6), "deck": P["deck"],
            "wave": (0, P["wave"][0])}


def part(r, J, pid):
    parent, std, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def wave_centre(P, step=4.0):
    y0, amp, _, x0, x1 = P["wave"]
    n = int((x1 - x0) / step)
    return [(round(x0 + (x1 - x0) * i / n, 2), round(y0 + amp * math.sin(2 * math.pi * 3.0 * i / n), 2))
            for i in range(n + 1)]


def level(y0, y1, x0=-260, x1=260):
    """A level window between two heights."""
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def marking(r, hull, window, fill, **kw):
    pts = clip(hull, window)
    if pts:
        r.poly(pts, fill, stroke="none", **kw)


def hull_marks(r, hull, P, lift):
    """The blue band (level aft, curving up with the sheer towards the bow by ``lift`` px) and the boot-top."""
    top, bot = P["band"]
    xs = [-260, 40, 80, 110, 140, 170, 200]
    ups = [lift * max(0.0, (x - 40) / 130) ** 1.6 for x in xs]
    for k in range(len(xs) - 1):
        (x0, u0), (x1, u1) = (xs[k], ups[k]), (xs[k + 1] + 0.5, ups[k + 1])
        marking(r, hull, [(x0, top - u0), (x1, top - u1), (x1, bot - u1), (x0, bot - u0)], "$band")
    marking(r, hull, level(P["boot"], 0), "$boot")


def lifeboat(cx, y, w, h, rad, n=4):
    """One covered lifeboat: a domed cover over a tapered keel."""
    return fillet([(cx - w * 0.32, y - h), (cx + w * 0.32, y - h), (cx + w / 2, y - h * 0.5), (cx + w * 0.36, y),
                   (cx - w * 0.36, y), (cx - w / 2, y - h * 0.5)], rad, n)


def draw_rounded(r, J, P):
    hull = even(fillet(P["hull"], [16, 40, 10, 12, 12, 18]), 3)
    part(r, J, "body")
    r.poly(hull, "$hull", smooth=True)
    hull_marks(r, hull, P, 9)
    part(r, J, "decks")
    r.poly(even(fillet([(-126, -144), (62, -144), (106, -50), (-126, -50)], [14, 22, 4, 4]), 3), "$cabin",
           smooth=True)
    r.poly(even(fillet([(-146, -124), (40, -124), (60, -50), (-146, -50)], [18, 4, 4, 4]), 3), "$cabin",
           smooth=True)
    r.rrect(18, -138, 42, 11, 5.5, "$glass", stroke="none")
    for y, xs in ((-115, range(-130, 50, 32)), (-97, range(-130, 60, 32))):
        for x in xs:
            r.rrect(x, y, 23, 11, 5.5, "$glass", stroke="none")
    part(r, J, "boats")
    for cx in (-108, -66, -24, 18, 60):
        r.poly(even(lifeboat(cx, -62, 32, 15, 6), 2.5), "$boat", smooth=True, stroke="none")
    part(r, J, "funnel")
    fun = even(fillet([(-108, -136), (-54, -136), (-74, -184), (-120, -178)], [4, 4, 12, 12]), 3)
    r.poly(fun, "$band", smooth=True)
    marking(r, fun, [(-160, -166), (-60, -166), (-60, -156), (-160, -156)], "$cabin")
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
    _, dark = shade_split(hull, (20, -6), (190, -66), least=6)
    if dark:
        r.poly(dark, "$hull.shade", stroke="none")
    hull_marks(r, hull, P, 9)
    part(r, J, "decks")
    top = fillet([(-130, -142), (60, -142), (72, -114), (-130, -114)], 2.5, 2)
    slab = fillet([(-150, -122), (69, -122), (100, -50), (-150, -50)], 2.5, 2)
    r.poly(top, "$cabin")
    r.poly(slab, "$cabin")
    _, dark = shade_split(slab, (30, -50), (86, -122), least=6)
    if dark:
        r.poly(dark, "$cabin.shade", stroke="none")
    r.poly([(18, -136), (54, -136), (61, -125), (18, -125)], "$glass", stroke="none")
    for y in (-115, -97):
        for x in range(-138, 48, 28):
            r.rect(x, y, 18, 11, "$glass", r=1.5, stroke="none")
    part(r, J, "boats")
    for cx in (-112, -70, -28, 14, 56):
        r.poly(lifeboat(cx, -61, 32, 14, 2, 2), "$boat", stroke="none")
    part(r, J, "funnel")
    fun = fillet([(-108, -136), (-56, -136), (-76, -182), (-120, -176)], 2.5, 2)
    r.poly(fun, "$band")
    _, dark = shade_split(fun, (-84, -136), (-80, -182), least=6)
    if dark:
        r.poly(dark, "$band.shade", stroke="none")
    marking(r, fun, level(-166, -156), "$cabin")
    mx, mfoot, mhead = P["mast"]
    part(r, J, "mast")
    r.rect(mx - 4.4, mhead, 8.8, mfoot - mhead, "$metal", r=0.8)
    part(r, J, "prop")
    r.poly([(mx - 1, mhead), (mx - 34, mhead + 9), (mx - 1, mhead + 19)], "$flag")
    part(r, J, "deck")
    part(r, J, "wave")
    r.poly(thick(wave_centre(P, 6.0), P["wave"][2], join="mitre"), "$water")


def draw_professional(r, J, P):
    hull = fillet(P["hull"], [3, 30, 3, 14, 6, 6, 8], 3)
    part(r, J, "body")
    r.poly(hull, "$hull")
    marking(r, hull, level(-23, P["boot"]), "$hull.shade")
    hull_marks(r, hull, P, 7)
    part(r, J, "decks")
    r.poly(fillet([(-176, -66), (112, -66), (124, -42), (-178, -42)], [3, 3, 0, 0], 3), "$cabin")
    r.poly([(-168, -62), (108, -62), (114, -51), (-168, -51)], "$cabin.shade", stroke="none")
    r.poly(fillet([(-128, -136), (76, -136), (92, -112), (-128, -112)], [3, 3, 0, 0], 3), "$cabin")
    r.poly(fillet([(-170, -118), (92, -118), (114, -64), (-172, -64)], [6, 4, 0, 0], 3), "$cabin")
    r.poly([(92, -106), (96, -106), (112.5, -65), (99, -65)], "$cabin.shade", stroke="none")
    r.poly([(20, -130), (74, -130), (81, -121), (20, -121)], "$glass", stroke="none")
    r.rrect(-118, -129, 126, 6, 2, "$glass", stroke="none")
    for y, x1 in ((-111, 80), (-96, 80), (-81, 80)):
        r.rrect(-163, y, x1 + 163, 8.5, 1.5, "$glass", stroke="none")
    for x in range(-140, 64, 22):
        r.rect(x, -112, 4.8, 41, "$cabin", stroke="none")
    part(r, J, "boats")
    for cx in range(-146, 100, 34):
        r.poly(lifeboat(cx, -50, 25, 11, 3), "$boat")
    part(r, J, "funnel")
    fun = fillet([(-114, -130), (-66, -130), (-84, -176), (-122, -171)], [0, 0, 5, 5], 3)
    r.poly(fun, "$band")
    _, dark = shade_split(fun, (-82, -130), (-95, -176), least=5)
    if dark:
        r.poly(dark, "$band.shade", stroke="none")
    marking(r, fun, level(-163, -155), "$cabin")
    r.poly([(-113, -150), (-107, -150), (-104, -140), (-110, -140)], "$band.light", stroke="none")
    mx, mfoot, mhead = P["mast"]
    part(r, J, "mast")
    r.poly([(mx - 2.4, mhead), (mx + 2.4, mhead), (mx + 4, mfoot), (mx - 4, mfoot)], "$metal")
    r.rrect(mx - 12, mhead + 24, 24, 5, 1.5, "$metal")
    part(r, J, "prop")
    r.poly([(mx - 1, mhead + 1), (mx - 28, mhead + 3), (mx - 25, mhead + 8), (mx - 28, mhead + 13),
            (mx - 1, mhead + 12)], "$flag")
    part(r, J, "deck")
    part(r, J, "wave")
    r.poly(thick(wave_centre(P, 3.0), P["wave"][2]), "$water", smooth=True)


COLOURS = {
    "rounded": {"hull": "#ffffff", "cabin": "#ffffff", "band": "#3d8bff", "boot": "#e8443a", "glass": "#3d8bff",
                "boat": "#ff7a2e", "metal": "#b8c4d2", "flag": "#ffd23f", "water": "#bfe3ff", "line": "#1b3a68"},
    "simple": {"hull": "#f6f8fb", "cabin": "#f6f8fb", "band": "#3d8bff", "boot": "#e8443a", "glass": "#3d8bff",
               "boat": "#ff9a2e", "metal": "#b8c4d2", "flag": "#ffd23f", "water": "#bfe3ff", "line": "#3f5f94"},
    "professional": {"hull": "#f1f3f6", "cabin": "#f1f3f6", "band": "#3a7cc4", "boot": "#c94a3f", "glass": "#4b7299",
                     "boat": "#d9843a", "metal": "#9b9ea3", "flag": "#e2b843", "water": "#a9cdec",
                     "line": "#2a3f5e"},
}
# hull colour variants: the hull and the band that stays readable on it
VARIANTS = {
    "navy": {"rounded": ("#3b5a94", "#ffd23f"), "simple": ("#3b5a94", "#ffd23f"),
             "professional": ("#2c4c7c", "#e2b843")},
    "teal": {"rounded": ("#2fb5b0", "#24508f"), "simple": ("#2fb5b0", "#24508f"),
             "professional": ("#2f8a8c", "#2c4c7c")},
}
LIT = {"rounded": "#ffd23f", "simple": "#ffd23f", "professional": "#f0c95c"}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a chubby toy hull and one soft slab of decks with pill windows, fat lifeboats and a round fin funnel",
        "simple": "cut-card hull and slanted deck block, balcony glass cut into squares, straight-chord shades",
        "professional": "a long hull under three balcony decks, eight covered lifeboats in their recess, a raked funnel "
                        "and a radar mast"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Passenger ship", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    for name, per in VARIANTS.items():
        hull, band = per[style]
        r.variant("colour", name, colours={"hull": hull, "band": band})
    r.variant("lights", "on", colours={"glass": LIT[style]})
    r.data["description"] = (f"{style.capitalize()} modern cruise ship afloat, bow to the right: {LOOK[style]}; white "
                             f"hull with a blue band (colour variants navy, teal), red boot-top, orange lifeboats, "
                             f"yellow pennant; variant lights on = windows lit warm yellow. sail = bobs and rocks on "
                             f"the swell, pennant flutters, the wave line rolls by; part deck = the foredeck spot to "
                             f"stand things on.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "passenger_ship"),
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
        sheet.save(os.path.join(a.out, f"passenger_ship-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
