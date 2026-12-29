#!/usr/bin/env python3
"""ferry (car ferry) in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root = hull + car-deck side with its openings, pivot on the waterline: the sail clip bobs and
  rocks it), cars (the load seen through the openings), cabin (passenger deck, on top), bridge (wheelhouse), windows
  (own part: "on" = lit), funnel, mast, prop (pennant at the mast head), ramp (bow ramp, hinged on the bow at
  car-deck height: states closed / open), deck (drawing-less spot on the open foredeck), top_deck (drawing-less spot
  on the roof between funnel and wheelhouse), wave (std leaf: the swell line); the same in every style;
- ``PROPS``: proportions per style; ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + states + hull colour and load variants.

    python scripts/dev/assets/items/ferry.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/ferry.py --style simple --save

Told apart from ship (liner) and passenger_ship (cruise ship) by the job it does: a low flat hull, cars behind big
side openings, an open foredeck and a ramp at the bow. Styles differ by shape language: rounded = soft toy hull, two
big openings with a toy car each, pill windows, fat funnel; simple = cut-card blocks, three square openings, straight
chord shades; professional = long low hull at real ratios, five openings, liferafts, thin ink, gloss.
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

META = dict(id="ferry", name="ferry", emoji="26F4 FE0F", group="travel_places", subgroup="transport-water",
            tags=["ferry", "boat", "car ferry", "ship", "crossing", "harbour", "sea", "travel", "transport"],
            kind="vehicle", template="object_rigid", drawn="side", main="hull", tier=2,
            aliases=["car ferry", "ferry boat", "ferryboat"])

SKELETON = {
    "body": (None, "body", 0),
    "mast": ("body", None, -5),
    "prop": ("mast", "prop", -6),
    "funnel": ("body", None, -3),
    "bridge": ("body", None, -2),
    "cabin": ("body", None, -1),
    "ramp": ("body", None, -4),
    "cars": ("body", None, 1),
    "windows": ("body", None, 2),
    "deck": ("body", None, 3),
    "top_deck": ("body", None, 3),
    "wave": ("body", "leaf", 4),
}

# hull: low hull and car-deck side as one outline; openings (x0, x1), their top and floor line; ramp: hinge, length
PROPS = {
    "rounded": {"wl": -10, "hull": [(-150, -86), (92, -86), (104, -42), (162, -42), (138, -6), (-132, -6), (-156, -30)],
                "stripe": (-31, -21), "openings": [(-128, -34), (-18, 76)], "open_y": (-78, -40),
                "ramp": (146, -40, 46), "deck": (124, -42), "top": (-14, -118), "mast": (58, -146, -184),
                "wave": (-8, 3.0, 11, -166, 172)},
    "simple": {"wl": -10, "hull": [(-152, -84), (94, -84), (104, -40), (164, -40), (142, -6), (-136, -6), (-152, -24)],
               "stripe": (-31, -21), "openings": [(-140, -70), (-60, 10), (20, 90)], "open_y": (-78, -38),
               "ramp": (152, -38, 48), "deck": (126, -40), "top": (-10, -114), "mast": (54, -142, -182),
               "wave": (-7, 2.6, 8, -168, 176)},
    "professional": {"wl": -9, "hull": [(-176, -68), (100, -68), (112, -34), (180, -34), (158, -6), (-150, -6),
                                        (-170, -18), (-178, -34)],
                     "stripe": (-25, -20), "openings": [(-166, -120), (-114, -68), (-62, -16), (-10, 36), (42, 94)],
                     "open_y": (-63, -33), "ramp": (170, -32, 44), "deck": (138, -34), "top": (-20, -94),
                     "mast": (62, -120, -160), "wave": (-6, 2.2, 6.5, -184, 192)},
}
SIZE = {"h": 1850, "w": 3900}
RAMP_LEAN = 10       # closed: degrees out from upright
RAMP_OPEN = 88       # state open: turned down to just under level


def joints(P):
    mx, mfoot, mhead = P["mast"]
    return {"body": (0, P["wl"]), "mast": (mx, mfoot), "prop": (mx, mhead + 3), "funnel": (-70, P["top"][1]),
            "bridge": (mx, P["top"][1]), "cabin": (0, P["open_y"][0] - 8), "ramp": P["ramp"][:2],
            "cars": (0, P["open_y"][1]), "windows": (0, P["top"][1] + 14), "deck": P["deck"], "top_deck": P["top"],
            "wave": (0, P["wave"][0])}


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


def lean(P, pts):
    """Ramp points (along = up the closed ramp, across = towards the bow) placed at the hinge."""
    hx, hy, _ = P["ramp"]
    a = math.radians(RAMP_LEAN)
    return [(round(hx + u * math.sin(a) + v * math.cos(a), 2), round(hy - u * math.cos(a) + v * math.sin(a), 2))
            for u, v in pts]


def windows(r, J, boxes, rad, stroke, lit="$car2"):
    """The lit and unlit panes: one drawing each, same shapes."""
    part(r, J, "windows")
    for name, fill in (("", "$window"), ("on", lit)):
        if name:
            r.draw(name)
        for x, y, w, h in boxes:
            r.rrect(x, y, w, h, rad, fill, **stroke)
    r.draw()


def loads(r, J, draw, count):
    """The car deck's load: full (rest) and the "empty" drawing (one car left out would read as half full)."""
    part(r, J, "cars")
    for i in range(count):
        draw(i)
    r.draw("empty")
    r.draw()


def draw_rounded(r, J, P):
    hull = even(fillet(P["hull"], [12, 8, 6, 12, 18, 18, 16]), 3)
    part(r, J, "body")
    r.poly(hull, "$hull", smooth=True)
    for pc in [clip(hull, band_window(*P["stripe"]))]:
        r.poly(pc, "$cabin", stroke="none")
    top, floor = P["open_y"]
    for x0, x1 in P["openings"]:
        r.rrect(x0, top, x1 - x0, floor - top, 10, "$line", stroke="none")

    def car(i):
        cx, fill = sum(P["openings"][i]) / 2, ("$car", "$car2")[i]
        r.ellipse(cx, floor - 21, 22, 13, fill, stroke="none")
        r.rrect(cx - 36, floor - 22, 72, 16, 8, fill, stroke="none")
        r.rrect(cx - 14, floor - 29, 12, 9, 4, "$window", stroke="none")
        r.rrect(cx + 2, floor - 29, 12, 9, 4, "$window", stroke="none")
        for w in (-20, 20):
            r.circle(cx + w, floor - 6, 6.5, "$dark", stroke="none")
    loads(r, J, car, 2)
    part(r, J, "cabin")
    r.poly(even(fillet([(-142, -118), (88, -118), (108, -82), (-142, -82)], [15, 16, 6, 6]), 3), "$cabin", smooth=True)
    part(r, J, "bridge")
    r.poly(even(fillet([(22, -150), (78, -150), (92, -112), (22, -112)], [12, 12, 4, 4]), 3), "$cabin", smooth=True)
    boxes = [(x, -107, 20, 14, 7) for x in range(-126, 74, 32)]
    windows(r, J, [b[:4] for b in boxes] + [(33, -141, 18, 15), (57, -141, 20, 15)], 6.5, {"stroke": "none"})
    part(r, J, "funnel")
    fun = even(fillet([(-98, -112), (-52, -112), (-60, -158), (-100, -158)], [4, 4, 11, 11]), 3)
    r.poly(fun, "$funnel", smooth=True)
    r.poly(clip(fun, band_window(-200, -144)), "$dark", stroke="none")
    mx, mfoot, mhead = P["mast"]
    part(r, J, "mast")
    r.capsule((mx, mfoot), (mx, mhead), 4.6, fill="$metal")
    part(r, J, "prop")
    r.poly(even(fillet([(mx - 1, mhead - 1), (mx - 34, mhead + 9), (mx - 1, mhead + 20)], [3, 6, 3]), 2.5), "$car",
           smooth=True)
    part(r, J, "ramp")
    n = P["ramp"][2]
    r.poly(even(fillet(lean(P, [(-6, -6), (n, -5), (n, 6), (-6, 6)]), 5), 2.5), "$funnel", smooth=True)
    part(r, J, "deck")
    part(r, J, "top_deck")
    part(r, J, "wave")
    r.poly(thick(wave_centre(P), P["wave"][2]), "$water", smooth=True)


def draw_simple(r, J, P):
    hull = fillet(P["hull"], 3, 2)
    part(r, J, "body")
    r.poly(hull, "$hull")
    low = clip([(-152, -34), (161, -34), (142, -6), (-136, -6), (-152, -24)], band_window(-34, -6))
    _, dark = chord_split(low, (20, -5), (166, -35), least=6)
    if dark:
        r.poly(dark, "$hull.shade", stroke="none")
    r.poly(clip(hull, band_window(*P["stripe"])), "$cabin", stroke="none")
    top, floor = P["open_y"]
    for x0, x1 in P["openings"]:
        r.rect(x0, top, x1 - x0, floor - top, "$line", r=2, stroke="none")

    def car(i):
        cx, fill = sum(P["openings"][i]) / 2, ("$car", "$funnel", "$car2")[i]
        y = floor
        if i == 1:                                       # a van among the cars
            r.poly([(cx - 28, y - 33), (cx + 14, y - 33), (cx + 27, y - 19), (cx + 27, y - 5), (cx - 28, y - 5)],
                   fill, stroke="none")
            r.poly([(cx + 2, y - 29), (cx + 12, y - 29), (cx + 20, y - 19), (cx + 2, y - 19)], "$window",
                   stroke="none")
        else:
            r.poly([(cx - 30, y - 18), (cx - 20, y - 19), (cx - 13, y - 30), (cx + 9, y - 30), (cx + 18, y - 19),
                    (cx + 30, y - 16), (cx + 30, y - 5), (cx - 30, y - 5)], fill, stroke="none")
            r.poly([(cx - 14, y - 18), (cx - 9, y - 27), (cx + 6, y - 27), (cx + 13, y - 18)], "$window",
                   stroke="none")
        for w in (-17, 17):
            r.circle(cx + w, y - 5, 5, "$dark", stroke="none")
    loads(r, J, car, 3)
    part(r, J, "cabin")
    low = fillet([(-144, -114), (90, -114), (110, -80), (-144, -80)], 2.5, 2)
    r.poly(low, "$cabin")
    _, d = chord_split(low, (40, -79), (112, -116), least=6)
    if d:
        r.poly(d, "$cabin.shade", stroke="none")
    part(r, J, "bridge")
    br = fillet([(20, -146), (74, -146), (88, -110), (20, -110)], 2.5, 2)
    r.poly(br, "$cabin")
    _, d = chord_split(br, (48, -109), (90, -148), least=6)
    if d:
        r.poly(d, "$cabin.shade", stroke="none")
    windows(r, J, [(x, -105, 19, 13) for x in range(-130, 60, 29)] + [(29, -138, 18, 14), (52, -138, 20, 14)], 1.5,
            {"stroke": "none"})
    part(r, J, "funnel")
    fun = fillet([(-96, -110), (-52, -110), (-60, -154), (-96, -154)], 2.5, 2)
    r.poly(fun, "$funnel")
    _, d = chord_split(fun, (-76, -109), (-56, -156), least=5)
    if d:
        r.poly(d, "$funnel.shade", stroke="none")
    r.poly(clip(fun, band_window(-200, -142)), "$dark", stroke="none")
    mx, mfoot, mhead = P["mast"]
    part(r, J, "mast")
    r.rect(mx - 2.8, mhead, 5.6, mfoot - mhead + 4, "$metal", r=0.8)
    part(r, J, "prop")
    r.poly([(mx - 1, mhead), (mx - 34, mhead + 9), (mx - 1, mhead + 19)], "$car")
    part(r, J, "ramp")
    n = P["ramp"][2]
    r.poly(lean(P, [(-5, -5), (n, -3.5), (n, 3.5), (-5, 5)]), "$funnel")
    part(r, J, "deck")
    part(r, J, "top_deck")
    part(r, J, "wave")
    r.poly(thick(wave_centre(P, 6.0), P["wave"][2], join="mitre"), "$water")


def draw_professional(r, J, P):
    hull = fillet(P["hull"], [3, 3, 2, 4, 8, 6, 6, 4], 3)
    part(r, J, "body")
    r.poly(hull, "$hull")
    r.poly(clip(hull, band_window(-13, -4)), "$hull.shade", stroke="none")
    r.poly(clip(hull, band_window(*P["stripe"])), "$cabin", stroke="none")
    top, floor = P["open_y"]
    for x0, x1 in P["openings"]:
        r.rrect(x0, top, x1 - x0, floor - top, 3, "$line")

    def car(i):
        cx, y = sum(P["openings"][i]) / 2, floor
        fill = ("$car2", "$car", "$cabin", "$funnel", "$car")[i]
        if i == 2:                                       # a van
            r.poly(fillet([(cx - 20, y - 23), (cx + 9, y - 23), (cx + 17, y - 13), (cx + 20, y - 11), (cx + 20, y - 3),
                           (cx - 20, y - 3)], 1.5, 2), fill, stroke="none")
            r.poly([(cx + 2, y - 20), (cx + 8, y - 20), (cx + 13.5, y - 13), (cx + 2, y - 13)], "$window",
                   stroke="none")
        else:
            r.poly(fillet([(cx - 21, y - 11.5), (cx - 15, y - 12.5), (cx - 9, y - 19), (cx + 5, y - 19),
                           (cx + 12, y - 12), (cx + 21, y - 10), (cx + 21, y - 3), (cx - 21, y - 3)], 1.5, 2),
                   fill, stroke="none")
            r.poly([(cx - 11, y - 12), (cx - 7.5, y - 17), (cx + 4, y - 17), (cx + 8.8, y - 12)], "$window",
                   stroke="none")
        for w in (-12.5, 12.5):
            r.circle(cx + w, y - 3.2, 3.2, "$dark", stroke="none")
    loads(r, J, car, 5)
    part(r, J, "cabin")
    r.poly(fillet([(-168, -94), (96, -94), (116, -66), (-168, -66)], [3, 3, 0, 0], 3), "$cabin")
    r.poly([(-164, -72), (111, -72), (115, -66.5), (-164, -66.5)], "$cabin.shade", stroke="none")
    for x in (-146, -124):                               # liferaft drums on the roof
        r.capsule((x, -97), (x + 12, -97), 7, fill="$metal")
    part(r, J, "bridge")
    r.poly(fillet([(28, -122), (82, -122), (94, -92), (28, -92)], [2, 3, 0, 0], 3), "$cabin")
    r.poly(fillet([(22, -126), (90, -126), (90, -121), (22, -121)], 1.5, 2), "$cabin")
    windows(r, J, [(x, -88, 13, 10) for x in range(-158, 88, 20)] + [(34, -115, 14, 11), (51, -115, 14, 11),
                                                                     (68, -115, 14, 11)], 1.8, {}, lit="$funnel")
    part(r, J, "funnel")
    fun = fillet([(-104, -92), (-64, -92), (-72, -136), (-104, -136)], [0, 0, 3, 3], 3)
    r.poly(fun, "$funnel")
    r.poly(clip(fun, [(-78, -140), (-50, -140), (-50, -90), (-73, -90)]), "$funnel.shade", stroke="none")
    r.poly([(-100, -122), (-94.5, -122), (-94.5, -99), (-100, -99)], "$funnel.light", stroke="none")
    r.poly(clip(fun, band_window(-200, -127)), "$dark", stroke="none")
    mx, mfoot, mhead = P["mast"]
    part(r, J, "mast")
    r.poly([(mx - 2.2, mhead), (mx + 2.2, mhead), (mx + 2.6, mfoot), (mx - 2.6, mfoot)], "$metal")
    r.poly([(mx - 4, mhead + 22), (mx + 16, mhead + 22), (mx + 16, mhead + 27), (mx - 4, mhead + 27)], "$metal")
    part(r, J, "prop")
    r.poly([(mx - 1, mhead + 1), (mx - 28, mhead + 3), (mx - 25, mhead + 9), (mx - 28, mhead + 15),
            (mx - 1, mhead + 13)], "$car")
    part(r, J, "ramp")
    n = P["ramp"][2]
    r.poly(lean(P, [(-3, -3.5), (n, -2.2), (n, 2.2), (-3, 3.5)]), "$funnel")
    part(r, J, "deck")
    part(r, J, "top_deck")
    part(r, J, "wave")
    r.poly(thick(wave_centre(P, 3.0), P["wave"][2]), "$water", smooth=True)


COLOURS = {
    "rounded": {"hull": "#5cc46a", "cabin": "#fff3dc", "funnel": "#ffd23f", "window": "#3d8bff",
                "car": "#e8443a", "car2": "#ffa42e", "dark": "#4a4f5a",
                "metal": "#b8c4d2", "water": "#bfe3ff", "line": "#1f4a24"},
    "simple": {"hull": "#5cc46a", "cabin": "#fff3dc", "funnel": "#ffd23f", "window": "#3d8bff",
               "car": "#e8443a", "car2": "#ffa42e", "dark": "#4a4f5a",
               "metal": "#b8c4d2", "water": "#bfe3ff", "line": "#2f6e38"},
    "professional": {"hull": "#4e9a58", "cabin": "#f8efdc", "funnel": "#e2b843", "window": "#2c4c7c", "car": "#c94a3f",
                     "car2": "#3a7cc4", "dark": "#3b4048", "metal": "#9b9ea3", "water": "#a9cdec", "line": "#1f3e23"},
}
# hull, ink (also the dark car deck inside)
VARIANTS = {
    "blue": {"rounded": ("#3d8bff", "#143468"), "simple": ("#3d8bff", "#25549a"),
             "professional": ("#3a7cc4", "#173250")},
    "red": {"rounded": ("#e8443a", "#5a1410"), "simple": ("#e8443a", "#8f2a24"),
            "professional": ("#c94a3f", "#541d18")},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft toy hull with two big side openings, pill windows and a fat funnel",
        "simple": "cut-card blocks with three square side openings and straight-chord shades",
        "professional": "a long low hull with five side openings, a wheelhouse, liferafts and thin ink"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Ferry", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=dict(COLOURS[style]))
    r.asset(style=style, size_cm=SIZE, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("closed", {"ramp": {"rotate": 0}, "windows": {"swap": "plain"}})
    r.state("open", {"ramp": {"rotate": RAMP_OPEN}, "windows": {"swap": "plain"}})
    r.state("on", {"ramp": {"rotate": 0}, "windows": {"swap": "on"}})
    for name, per in VARIANTS.items():
        fill, ink = per[style]
        r.variant("colour", name, colours={"hull": fill, "line": ink})
    r.variant("load", "empty", swaps={"cars": "empty"})
    r.data["description"] = (
        f"{style.capitalize()} car ferry afloat, bow to the right: {LOOK[style]}; green hull (variants blue, red), "
        f"cream passenger deck and wheelhouse, yellow funnel and bow ramp, cars on the car deck (variant load empty = "
        f"none). States: closed (ramp up), open (ramp down to the quay), on (windows lit, ramp up). sail = bobs and "
        f"rocks on the swell. Spots to stand things on: part deck = the open foredeck behind the ramp, top_deck = "
        f"the roof between funnel and wheelhouse.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "ferry"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"ferry-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
