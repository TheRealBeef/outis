#!/usr/bin/env python3
"""Hotel in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0) + sign (rooftop panel) + door_l / door_r (hinged at the outer jambs: states
  closed / open) + awning + plant_l / plant_r, the same in every style;
- ``PROPS``: proportions per style (half width, wall height, roof, sign, window grid, door, steps);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + door states + the lights-on variant.

    python scripts/dev/assets/items/hotel.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/hotel.py --style simple --save

The look in every style: a warm orange block with rows of guest room windows, a blue roof with three gold stars, a
rooftop sign with a white bed, a striped awning over double doors, a red carpet down the steps, two clipped bushes.
Styles differ by shape language: rounded = soft toy hulls, pill windows, scalloped awning, ball bushes, flat;
simple = crisp blocks, faceted bushes, one straight-chord shade; professional = real-ratio front with cornices,
balcony rails, a shaded return face, panelled glass doors and gloss.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, crescent, shade_split, soft  # noqa: E402

META = dict(id="hotel", name="hotel", emoji="1F3E8", group="travel_places", subgroup="place-building",
            tags=["hotel", "building", "travel", "holiday", "lodging", "sleep", "city"], kind="place",
            template="object_rigid", size_cm={"h": 2200, "w": 1650, "d": 1400}, drawn="side", main="wall", tier=2,
            aliases=["inn", "guest house", "lodging", "motel"])

SKELETON = {"sign": ("body", -1), "body": (None, 0), "door_l": ("body", 1), "door_r": ("body", 1),
            "awning": ("body", 2), "plant_l": ("body", 3), "plant_r": ("body", 3)}

# W / H = wall half width / height, roof = its height, sign = half width, height, cols / rows = window grid
# (cols: centres, rows: tops), win = window size, door = leaf width, height, step = height of the steps
PROPS = {
    "rounded": {"W": 66, "H": 138, "roof": 26, "sign": (33, 44), "cols": (-45, -15, 15, 45),
                "rows": (-127, -103, -79), "win": (18, 18), "door": (15, 34), "step": 8, "plant": 47},
    "simple": {"W": 66, "H": 138, "roof": 24, "sign": (32, 38), "cols": (-45, -15, 15, 45),
               "rows": (-127, -103, -79), "win": (18, 17), "door": (15, 34), "step": 8, "plant": 47},
    "professional": {"W": 68, "H": 150, "roof": 18, "sign": (25, 28), "cols": (-54, -31, -8, 15, 38),
                     "rows": (-139, -115, -91, -67), "win": (13, 16), "door": (13, 32), "step": 7, "plant": 40},
}


def joints(P):
    dw, dh = P["door"]
    y = -P["step"] - dh / 2
    return {"body": (0, 0), "sign": (0, -P["H"] - P["roof"]), "door_l": (-dw, y), "door_r": (dw, y),
            "awning": (0, -P["step"] - dh), "plant_l": (-P["plant"], 0), "plant_r": (P["plant"], 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    std = {"std": pid} if pid == "body" else {}
    return r.part(pid, list(J[pid]), parent=parent, z=z, **std)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def star(cx, cy, R, k=0.5):
    return [(cx + (R if i % 2 == 0 else R * k) * math.sin(math.pi * i / 5),
             cy - (R if i % 2 == 0 else R * k) * math.cos(math.pi * i / 5)) for i in range(10)]


def bed(cx, cy, s):
    """A bed from the side: (frame with headboard and foot, blanket, pillow box) in half-width units s."""
    def at(pts):
        return [(cx + x * s, cy + y * s) for x, y in pts]
    frame = at([(-1, -.62), (-.74, -.62), (-.74, .16), (1, .16), (1, .66), (.74, .66), (.74, .42), (-.74, .42),
                (-.74, .66), (-1, .66)])
    blanket = at([(-.16, -.3), (.74, -.3), (1, -.06), (1, .2), (-.16, .2)])
    return frame, blanket, (cx - .45 * s, cy - .1 * s, .22 * s)


def facets(cx, cy, rx, ry, n=9):
    return [(cx + rx * math.sin(2 * math.pi * (k + .5) / n), cy + ry * math.cos(2 * math.pi * (k + .5) / n))
            for k in range(n)]


def big(poly, least=6.0):
    return len(poly) > 2 and min(max(p[k] for p in poly) - min(p[k] for p in poly) for k in (0, 1)) >= least


def draw_rounded(r, J, P):
    W, H, rf, (sw, sh), (ww, wh), (dw, dh), st = (P[k] for k in ("W", "H", "roof", "sign", "win", "door", "step"))
    top = -H - rf
    part(r, J, "sign")
    r.rrect(-sw, top - sh + 8, sw * 2, sh + 6, 13, "$trim")
    r.rrect(-sw + 6, top - sh + 14, sw * 2 - 12, sh - 20, 7, "$blue", stroke="none")
    frame, blanket, (px, py, pr) = bed(0, top - sh / 2 + 4, 17)
    r.poly(soft(frame, 2, count=60), "$trim", stroke="none", smooth=True)
    r.poly(soft(blanket, 4, count=32), "$trim", stroke="none", smooth=True)
    r.circle(px, py, pr, "$trim", stroke="none")
    part(r, J, "body")
    r.rrect(-W, -H, W * 2, H, 13, "$wall")
    r.poly(soft([(-W - 6, -H + 6), (-W + 6, top), (W - 6, top), (W + 6, -H + 6)], [8, 14, 14, 8], count=80), "$blue",
           smooth=True)
    for x in (-28, 0, 28):
        r.poly(soft(star(x, -H - rf / 2 + 4, 9.5, .55), 1.6, count=50), "$gold", stroke="none", smooth=True)
    for y in P["rows"]:
        for x in P["cols"]:
            r.rrect(x - ww / 2, y, ww, wh, 7, "$glass", stroke="none")
    r.path(f"M {-dw - 5} {-st} L {-dw - 5} {-st - dh - 4} L {dw + 5} {-st - dh - 4} L {dw + 5} {-st} Z", "$trim",
           stroke="none")
    r.poly(rect(-dw, -st - dh, dw, -st), "$gold", stroke="none")
    r.rrect(-34, -st - 1, 68, st + 1, 4, "$trim", stroke="none")
    r.rrect(-12, -st - 1, 24, st + 1, 3, "$carpet", stroke="none")
    for pid, x0, k in (("door_l", -dw, 1), ("door_r", 0, -1)):
        part(r, J, pid)
        r.rrect(x0, -st - dh, dw, dh, 3, "$door", stroke="none")
        r.rrect(x0 + 4, -st - dh + 12, dw - 8, 14, 3.4, "$glass", stroke="none")
    part(r, J, "awning")
    y0, y1 = -st - dh - 12, -st - dh + 4
    r.poly(soft([(-22, y0), (22, y0), (31, y1), (-31, y1)], 5, count=60), "$blue", stroke="none", smooth=True)
    for i in range(5):
        r.circle(-24.8 + i * 12.4, y1, 6.2, "$trim" if i % 2 else "$blue", stroke="none")
    for x in (-12.4, 12.4):
        r.poly([(x * .72 - 4.4, y0), (x * .72 + 4.4, y0), (x + 6.2, y1), (x - 6.2, y1)], "$trim", stroke="none")
    for pid, k in (("plant_l", -1), ("plant_r", 1)):
        part(r, J, pid)
        x = k * P["plant"]
        r.poly(soft([(x - 10, -16), (x + 10, -16), (x + 7, 0), (x - 7, 0)], 4, count=40), "$carpet", smooth=True)
        r.circle(x, -26, 13, "$leaf")


def draw_simple(r, J, P):
    W, H, rf, (sw, sh), (ww, wh), (dw, dh), st = (P[k] for k in ("W", "H", "roof", "sign", "win", "door", "step"))
    top = -H - rf
    part(r, J, "sign")
    r.rrect(-sw, top - sh + 2, sw * 2, sh + 4, 3, "$trim")
    panel = rect(-sw + 5, top - sh + 7, sw - 5, top - 4)
    lit, dark = shade_split(panel, (sw - 5, top - sh * .62), (sw * .1, top - 4))
    r.poly(lit, "$blue", stroke="none")
    r.poly(dark, "$blue.shade", stroke="none")
    frame, blanket, (px, py, pr) = bed(0, top - sh / 2 + 1, 19)
    r.poly(frame, "$trim", stroke="none")
    r.poly(blanket, "$trim", stroke="none")
    r.poly(rect(px - 3.4, py - 3.4, px + 2.2, py + 2.2), "$trim", stroke="none")
    part(r, J, "body")
    a, b = (W, -H * .66), (-W * .15, 0)
    r.rrect(-W, -H, W * 2, H, 2.5, "$wall")
    r.poly(shade_split(rect(-W, -H, W, 0), a, b)[1], "$wall.shade", stroke="none")
    roof = [(-W - 6, -H + 5), (-W + 7, top), (W - 7, top), (W + 6, -H + 5)]
    r.poly(roof, "$blue")
    r.poly(shade_split(roof, (W - 14, top), (W - 34, -H + 5))[1], "$blue.shade", stroke="none")
    for x in (-28, 0, 28):
        r.poly(star(x, -H - rf / 2 + 3.5, 9.5, .5), "$gold", stroke="none")
    for y in P["rows"]:
        for x in P["cols"]:
            win = rect(x - ww / 2, y, x + ww / 2, y + wh)
            lit, dark = shade_split(win, a, b, least=6)
            if not big(dark) or not big(lit):
                mid_dark = (x - a[0]) * (b[1] - a[1]) - (y + wh / 2 - a[1]) * (b[0] - a[0]) > 0
                lit, dark = ([], win) if mid_dark else (win, [])
            if lit:
                r.poly(lit, "$glass", stroke="none")
            if dark:
                r.poly(dark, "$glass.shade", stroke="none")
    r.poly(rect(-dw - 5, -st - dh - 4, dw + 5, -st), "$trim", stroke="none")
    r.poly(rect(-dw, -st - dh, dw, -st), "$gold", stroke="none")
    r.poly(rect(-34, -st, 34, 0), "$trim", stroke="none")
    r.poly(rect(-12, -st, 12, 0), "$carpet", stroke="none")
    for pid, x0 in (("door_l", -dw), ("door_r", 0)):
        part(r, J, pid)
        r.poly(rect(x0, -st - dh, x0 + dw, -st), "$door", stroke="none")
        r.poly(rect(x0 + 4, -st - dh + 12, x0 + dw - 4, -st - 8), "$glass", stroke="none")
    part(r, J, "awning")
    y0, y1, y2 = -st - dh - 12, -st - dh + 3, -st - dh + 10
    n = 5
    for i in range(n):
        u0, u1 = -1 + 2 * i / n, -1 + 2 * (i + 1) / n
        r.poly([(22 * u0, y0), (22 * u1, y0), (31 * u1, y1), (31 * u1, y2 - 3), (31 * (u0 + u1) / 2, y2),
                (31 * u0, y2 - 3), (31 * u0, y1)], "$trim" if i % 2 else "$blue", stroke="none")
    for pid, k in (("plant_l", -1), ("plant_r", 1)):
        part(r, J, pid)
        x = k * P["plant"]
        r.poly([(x - 10, -15), (x + 10, -15), (x + 7, 0), (x - 7, 0)], "$carpet")
        ball = facets(x, -26, 13.5, 13, 9)
        r.poly(ball, "$leaf")
        r.poly(shade_split(ball, (x + 13, -31), (x - 3, -13))[1], "$leaf.shade", stroke="none")


def draw_professional(r, J, P):
    W, H, rf, (sw, sh), (ww, wh), (dw, dh), st = (P[k] for k in ("W", "H", "roof", "sign", "win", "door", "step"))
    top, face, base = -H - rf, 52, -46
    part(r, J, "sign")
    r.poly([(-17, top - 10), (17, top - 10), (17, top + 4), (13, top + 4), (13, top - 7), (-13, top - 7),
            (-13, top + 4), (-17, top + 4)], "$trim.shade")
    r.rrect(-sw, top - sh - 5, sw * 2, sh, 2, "$trim")
    r.rrect(-sw + 3, top - sh - 2, sw * 2 - 6, sh - 6, 1.2, "$blue")
    frame, blanket, (px, py, pr) = bed(0, top - sh / 2 - 5, 15)
    r.poly(frame, "$trim", stroke="none")
    r.poly(soft(blanket, 1.5, count=30), "$trim", stroke="none")
    r.ellipse(px, py, pr * 1.05, pr * .85, "$trim", stroke="none")
    part(r, J, "body")
    r.poly(rect(-W, -H, W, 0), "$wall")
    r.poly(rect(face, -H, W, 0), "$wall.shade", stroke="none")
    r.poly([(-W - 2, -H + 1), (-W + 9, top), (W - 9, top), (W + 2, -H + 1)], "$blue")
    r.poly([(face, -H + 1), (face - 3, top), (W - 9, top), (W + 2, -H + 1)], "$blue.shade", stroke="none")
    r.poly(rect(-W - 4, -H - 2, W + 4, -H + 3), "$trim")
    r.poly(rect(-W - 2, base - 2, W + 2, base + 2), "$trim")
    for x in (-20, 0, 20):
        r.poly(star(x, -H - rf / 2 - .5, 6.4, .45), "$gold")
    for y in P["rows"]:
        for x in P["cols"]:
            r.poly(rect(x - ww / 2, y, x + ww / 2, y + wh), "$glass")
        r.poly(rect(-W + 4, y + wh - 3.5, face - 4, y + wh), "$trim", stroke="none")
    for x, y in ((P["cols"][0], P["rows"][0]),):
        r.poly([(x - 4.5, y + 10), (x - 4.5, y + 6), (x, y + 1.5), (x + 3.5, y + 1.5)], "#ffffff", stroke="none")
    for x in (-40, 40):
        r.poly(rect(x - 10.5, base + 9, x + 10.5, -14), "$glass")
    r.poly(rect(-dw - 3.5, -st - dh - 4, dw + 3.5, -st), "$trim")
    r.poly(rect(-dw, -st - dh, dw, -st), "$gold", stroke="none")
    r.poly([(-25, -st), (25, -st), (25, -st / 2), (28, -st / 2), (28, 0), (-28, 0), (-28, -st / 2), (-25, -st / 2)],
           "$trim")
    r.poly([(-9, -st), (9, -st), (10.5, 0), (-10.5, 0)], "$carpet", stroke="none")
    for pid, x0 in (("door_l", -dw), ("door_r", 0)):
        part(r, J, pid)
        r.poly(rect(x0, -st - dh, x0 + dw, -st), "$door")
        r.poly(rect(x0 + 3, -st - dh + 9, x0 + dw - 3, -st - 6), "$glass", stroke="none")
    part(r, J, "awning")
    y0, y1, y2 = -st - dh - 9, -st - dh + 2, -st - dh + 6.5
    r.poly([(-19, y0), (19, y0), (25, y1), (25, y2), (-25, y2), (-25, y1)], "$blue")
    n = 7
    for i in range(1, n, 2):
        u0, u1 = -1 + 2 * i / n, -1 + 2 * (i + 1) / n
        r.poly([(19 * u0, y0), (19 * u1, y0), (25 * u1, y1), (25 * u1, y2), (25 * u0, y2), (25 * u0, y1)], "$trim",
               stroke="none")
    for pid, k in (("plant_l", -1), ("plant_r", 1)):
        part(r, J, pid)
        x = k * P["plant"]
        r.poly(rect(x - 1.5, -20, x + 1.5, -9), "$door")
        r.poly([(x - 7, -11), (x + 7, -11), (x + 5, 0), (x - 5, 0)], "$carpet")
        r.circle(x, -25, 9.5, "$leaf")
        r.poly(crescent(x, -25, 8.6, 8.6, -20, 110, 4), "$leaf.shade", stroke="none")


COLOURS = {
    "rounded": {"wall": "#ff9a3d", "trim": "#fff3dc", "blue": "#3d8bff", "gold": "#ffd23f", "glass": "#bfe3ff",
                "door": "#a8642f", "carpet": "#e8443a", "leaf": "#5cc46a", "line": "#5e2c0a"},
    "simple": {"wall": "#ff9a2e", "trim": "#fff3dc", "blue": "#3d8bff", "gold": "#ffd23f", "glass": "#bfe3ff",
               "door": "#a8642f", "carpet": "#e8443a", "leaf": "#5cc46a", "line": "#97530f"},
    "professional": {"wall": "#d99a5c", "trim": "#f8efdc", "blue": "#3a6ea8", "gold": "#e2b843",
                     "glass": "#a9cbe8", "door": "#7d4a2b", "carpet": "#c94a3f", "leaf": "#4e9a58",
                     "line": "#573618"},
}
LIGHTS = {"rounded": {"glass": "#ffe98a"}, "simple": {"glass": "#ffe98a"}, "professional": {"glass": "#f6d978"}}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft toy building with rounded window tiles and a scalloped awning",
        "simple": "crisp cut-card blocks, faceted bushes and one straight shade cut on each block",
        "professional": "a real-ratio front with cornices, balcony rails, a shaded side face and glass doors"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Hotel", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    r.state("closed", {"door_l": {"scale_x": 1}, "door_r": {"scale_x": 1}})
    r.state("open", {"door_l": {"scale_x": 0.18}, "door_r": {"scale_x": 0.18}})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} hotel, front facade: {LOOK[style]}; orange walls, blue roof with "
                             "three gold stars, a rooftop sign with a white bed (no text), striped awning, red carpet "
                             "and two potted bushes; double doors (states closed / open: both leaves swing back on a "
                             "bright lobby); variant lights on (warm windows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "referencematerial", "polish", "shots", "night", "I3",
                                                  "hotel"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"hotel-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
