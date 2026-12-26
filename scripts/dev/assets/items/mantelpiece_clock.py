#!/usr/bin/env python3
"""Mantelpiece clock in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making
assets).

- ``SKELETON``: body (root: the wooden camelback case on its plinth, standing on y 0), feet (the brass feet under
  the plinth, behind), hand_hour / hand_minute (the hands, pivots at the dial centre), the same in every style;
- ``PROPS``: proportions per style (plinth, case, hump, dial, hands);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the time states. The hands are drawn at ten past ten; each time
  state turns them about the dial centre (unwrapped: minutes since 10:10, so a later state turns the minute hand
  round the right number of times and the hour hand a twelfth as far).

    python scripts/dev/assets/items/mantelpiece_clock.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/mantelpiece_clock.py --style simple --save

Styles differ by shape language: rounded = one soft camelback hull with a chunky brass bezel, dot marks and fat
soft hands, a soft shade on the lower right, no gloss; simple = a faceted hump of straight cuts, a 12-facet bezel
and dial, bar marks and sharp tapered hands, one straight-chord shade; professional = a real-ratio camelback case
on a moulded plinth, a thin brass bezel, twelve fine ticks, slim hands, a hard shade + wood light streak and a
white gloss on the glass.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import (Rig, crescent, even, fillet, shade_split, split_pieces, clip,  # noqa: E402
                        thick)

META = dict(id="mantelpiece_clock", name="mantelpiece clock", emoji="1F570 FE0F", group="travel_places",
            subgroup="time", tags=["clock", "mantel clock", "mantelpiece", "time", "hour", "antique", "wooden clock",
                                   "home"],
            kind="object", template="object_rigid", drawn="side", main="wood", tier=1,
            aliases=["mantel clock", "shelf clock", "camelback clock"])

SKELETON = {"body": (None, 0, "body"), "feet": ("body", -1, None), "hand_hour": ("body", 2, None),
            "hand_minute": ("body", 3, None)}

PROPS = {
    "rounded": {"pw": 98, "ph": 18, "fh": 9, "cw": 84, "sh": 26, "top": 120, "dy": 70, "br": 42, "dr": 33,
                "hl": 19, "hw": 5.5, "ml": 27, "mw": 4.2},
    "simple": {"pw": 98, "ph": 17, "fh": 8, "cw": 84, "sh": 26, "top": 118, "dy": 69, "br": 41, "dr": 33,
               "hl": 19, "hw": 5.0, "ml": 27, "mw": 3.8},
    "professional": {"pw": 98, "ph": 15, "fh": 7, "cw": 86, "sh": 24, "top": 116, "dy": 68, "br": 38, "dr": 32,
                     "hl": 17, "hw": 2.8, "ml": 26, "mw": 2.0},
}
SIZE = {"h": 24, "w": 38, "d": 12}
DRAWN_TIME = (10, 10)
TIMES = {"ten_past_ten": 0, "noon": 110, "three_oclock": 290, "half_past_six": 500, "quarter_to_nine": 635}


def joints(P):
    c = (0, -P["dy"])
    return {"body": (0, -P["fh"] - P["ph"]), "feet": (0, -P["fh"]), "hand_hour": c, "hand_minute": c}


def part(r, J, pid):
    parent, z, std = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=std, z=z)


def angles():
    h, m = DRAWN_TIME
    return (30.0 * (h % 12) + 0.5 * m), 6.0 * m


def turned(pts, cx, cy, deg):
    """Points drawn pointing up (12 o'clock) about (cx, cy), turned clockwise by ``deg`` (y down)."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(round(cx + (x - cx) * c - (y - cy) * s, 2), round(cy + (x - cx) * s + (y - cy) * c, 2)) for x, y in pts]


def ngon(cx, cy, rr, n, rot=-90.0):
    return [(cx + rr * math.cos(math.radians(rot + 360.0 * i / n)), cy + rr * math.sin(math.radians(rot + 360.0 * i / n)))
            for i in range(n)]


def mirror(left):
    """A left half (bottom left -> top centre) closed into a symmetric outline."""
    right = [(-x, y) for x, y in reversed(left) if abs(x) > 1e-6]
    return left + right


def plinth_y(P):
    return -P["fh"], -P["fh"] - P["ph"]


def chord(x, y):
    """The simple style's shade line through (x, y): lower left -> upper right (cuts off the lower right)."""
    return (x - 200, y + 200), (x + 200, y - 200)


def draw_rounded(r, J, P):
    yb, yt = plinth_y(P)
    cx, cy = 0, -P["dy"]
    pw, cw = P["pw"], P["cw"]
    left = [(-pw, yb), (-pw, yt), (-cw, yt), (-cw, yt - P["sh"]), (-cw + 22, yt - P["sh"] - 9),
            (-46, -86), (-26, -110), (0, -P["top"])]
    hull = mirror(left)
    rad = [7, 4, 0, 16, 12, 22, 26, 30, 26, 22, 12, 16, 0, 4, 7]
    hull = even(fillet(hull, rad, 6), 3)
    part(r, J, "body")
    r.poly(hull, "$wood", smooth=True)
    win = [(150 + 105 * math.cos(math.radians(t)), -30 + 125 * math.sin(math.radians(t))) for t in range(0, 360, 10)]
    for pc in split_pieces(clip(hull, win)):
        r.poly(pc, "$wood.shade", stroke="none")
    r.poly(even(fillet([(-cw + 6, yt - 1), (cw - 6, yt - 1), (cw - 6, yt + 4), (-cw + 6, yt + 4)], 2, 3), 2),
           "$wood.shade", stroke="none")
    r.circle(cx, cy, P["br"], "$brass", stroke="none")
    r.poly(crescent(cx, cy, P["br"] - 2, P["br"] - 2, -20, 110, 5), "$brass.shade", smooth=True, stroke="none")
    r.circle(cx, cy, P["dr"], "$dial", stroke="none")
    for k in range(12):
        t = math.radians(30 * k - 90)
        big = k % 3 == 0
        rr = P["dr"] - (7.5 if big else 6.5)
        r.circle(cx + rr * math.cos(t), cy + rr * math.sin(t), 3.9 if big else 2.6, "$mark", stroke="none")
    part(r, J, "feet")
    for x in (-74, 74):
        r.ellipse(x, -P["fh"] - 2, 14, P["fh"] + 2 - 0.01, "$brass")
    ha, ma = angles()
    part(r, J, "hand_hour")
    r.poly(turned(even(fillet([(cx - P["hw"], cy + 5), (cx - P["hw"], cy - P["hl"] + 6), (cx, cy - P["hl"]),
                                (cx + P["hw"], cy - P["hl"] + 6), (cx + P["hw"], cy + 5)], [3, 2, 3, 2, 3], 4), 1.5),
                  cx, cy, ha), "$hand", smooth=True, stroke="none")
    part(r, J, "hand_minute")
    r.poly(turned(even(fillet([(cx - P["mw"], cy + 6), (cx - P["mw"], cy - P["ml"] + 5), (cx, cy - P["ml"]),
                                (cx + P["mw"], cy - P["ml"] + 5), (cx + P["mw"], cy + 6)], [3, 2, 3, 2, 3], 4), 1.5),
                  cx, cy, ma), "$hand", smooth=True, stroke="none")
    r.circle(cx, cy, 4.6, "$brass", stroke="none")


def draw_simple(r, J, P):
    yb, yt = plinth_y(P)
    cx, cy = 0, -P["dy"]
    pw, cw = P["pw"], P["cw"]
    left = [(-cw, yt + 3), (-cw, yt - P["sh"]), (-cw + 20, yt - P["sh"] - 8), (-50, -84), (-30, -106),
            (-12, -P["top"] + 2), (0, -P["top"])]
    case = fillet(mirror(left), [3, 4, 3, 3, 3, 3, 0, 3, 3, 3, 3, 4, 3], 3)
    part(r, J, "body")
    r.poly(case, "$wood")
    lit, dark = shade_split(case, *chord(48, -40), least=6)
    for pc in split_pieces(dark) if dark else []:
        r.poly(pc, "$wood.shade", stroke="none")
    plinth = fillet([(-pw, yb), (-pw, yt), (pw, yt), (pw, yb)], 3, 3)
    r.poly(plinth, "$wood")
    _l, dark = shade_split(plinth, *chord(70, yb), least=6)
    if dark:
        r.poly(dark, "$wood.shade", stroke="none")
    r.poly([(-cw + 4, yt), (cw - 4, yt), (cw - 4, yt + 5.5), (-cw + 4, yt + 5.5)], "$wood.shade", stroke="none")
    bez = ngon(cx, cy, P["br"], 12, -75)
    r.poly(bez, "$brass", stroke="none")
    _l, dark = shade_split(bez, *chord(cx + 0.42 * P["br"], cy + 0.42 * P["br"]), least=6)
    if dark:
        r.poly(dark, "$brass.shade", stroke="none")
    dial = ngon(cx, cy, P["dr"], 12, -75)
    r.poly(dial, "$dial", stroke="none")
    _l, dark = shade_split(dial, *chord(cx + 0.5 * P["dr"], cy + 0.5 * P["dr"]), least=6)
    if dark:
        r.poly(dark, "$dial.shade", stroke="none")
    for k in range(12):
        big = k % 3 == 0
        o, i = P["dr"] - 4, P["dr"] - (13 if big else 10)
        w = 3.2 if big else 2.6
        pts = [(cx - w, cy - o), (cx + w, cy - o), (cx + w, cy - i), (cx - w, cy - i)]
        r.poly(turned(pts, cx, cy, 30 * k), "$mark", stroke="none")
    part(r, J, "feet")
    for x in (-74, 74):
        r.poly([(x - 14, yb - 3), (x + 14, yb - 3), (x + 10, 0), (x - 10, 0)], "$brass")
    ha, ma = angles()
    part(r, J, "hand_hour")
    r.poly(turned([(cx - P["hw"], cy + 5), (cx - P["hw"] * 0.7, cy - P["hl"] + 6), (cx, cy - P["hl"]),
                   (cx + P["hw"] * 0.7, cy - P["hl"] + 6), (cx + P["hw"], cy + 5)], cx, cy, ha), "$hand",
           stroke="none")
    part(r, J, "hand_minute")
    r.poly(turned([(cx - P["mw"], cy + 6), (cx - P["mw"] * 0.7, cy - P["ml"] + 5), (cx, cy - P["ml"]),
                   (cx + P["mw"] * 0.7, cy - P["ml"] + 5), (cx + P["mw"], cy + 6)], cx, cy, ma), "$hand",
           stroke="none")
    r.poly(ngon(cx, cy, 4.6, 6), "$brass", stroke="none")


def draw_professional(r, J, P):
    yb, yt = plinth_y(P)
    cx, cy = 0, -P["dy"]
    pw, cw = P["pw"], P["cw"]
    left = [(-cw, yt + 2), (-cw, yt - P["sh"]), (-cw + 18, yt - P["sh"] - 7), (-50, -80), (-30, -104),
            (0, -P["top"])]
    case = even(fillet(mirror(left), [0, 10, 12, 18, 22, 26, 22, 18, 12, 10, 0], 8), 2)
    part(r, J, "body")
    r.poly(case, "$wood", smooth=True)
    for pc in split_pieces(clip(case, [(54, -110), (140, -110), (140, 10), (54, 10)])):
        r.poly(pc, "$wood.shade", stroke="none")
    r.poly(even([(-42, -86), (-33, -97), (-20, -104), (-18, -101), (-30, -93), (-39, -83)], 2), "$wood.light",
           smooth=True, stroke="none")
    mould = fillet([(-pw + 6, yt - 3), (pw - 6, yt - 3), (pw, yt + 3), (pw, yb), (-pw, yb), (-pw, yt + 3)], 2.5, 3)
    r.poly(mould, "$plinth")
    r.poly([(-pw + 1, yb - 4), (pw - 1, yb - 4), (pw - 1, yb - 1), (-pw + 1, yb - 1)], "$plinth.shade",
           stroke="none")
    r.poly([(60, yt + 2), (pw - 1, yt + 2), (pw - 1, yb - 1), (60, yb - 1)], "$plinth.shade", stroke="none")
    r.circle(cx, cy, P["br"], "$brass")
    r.poly(crescent(cx, cy, P["br"] - 1, P["br"] - 1, -25, 115, 3.5), "$brass.shade", smooth=True, stroke="none")
    r.circle(cx, cy, P["dr"], "$dial")
    r.poly(crescent(cx, cy, P["dr"] - 1, P["dr"] - 1, -15, 105, 4), "$dial.shade", smooth=True, stroke="none")
    for k in range(12):
        big = k % 3 == 0
        o, i = P["dr"] - 3, P["dr"] - (10 if big else 6.5)
        pts = thick([(cx, cy - o), (cx, cy - i)], 2.6 if big else 1.7, cap="butt")
        r.poly(turned(pts, cx, cy, 30 * k), "$mark", stroke="none")
    r.ellipse(cx - P["dr"] * 0.5, cy - P["dr"] * 0.5, 3.2, 11, "#ffffff", rotate=45, stroke="none", opacity=0.85)
    part(r, J, "feet")
    for x in (-78, 78):
        r.ellipse(x, -P["fh"] - 1, 11, P["fh"] + 1 - 0.01, "$brass")
    ha, ma = angles()
    part(r, J, "hand_hour")
    r.poly(turned([(cx - P["hw"], cy + 6), (cx - P["hw"], cy - P["hl"] + 7), (cx - P["hw"] * 1.8, cy - P["hl"] + 4),
                   (cx, cy - P["hl"]), (cx + P["hw"] * 1.8, cy - P["hl"] + 4), (cx + P["hw"], cy - P["hl"] + 7),
                   (cx + P["hw"], cy + 6)], cx, cy, ha), "$hand", stroke="none")
    part(r, J, "hand_minute")
    r.poly(turned([(cx - P["mw"], cy + 7), (cx - P["mw"] * 0.8, cy - P["ml"] + 4), (cx, cy - P["ml"]),
                   (cx + P["mw"] * 0.8, cy - P["ml"] + 4), (cx + P["mw"], cy + 7)], cx, cy, ma), "$hand",
           stroke="none")
    r.circle(cx, cy, 3.4, "$brass")


COLOURS = {
    "rounded": {"wood": "#c4622d", "brass": "#f0b040", "dial": "#fff3dc", "mark": "#4a4f5a", "hand": "#4a4f5a",
                "line": "#4f2711"},
    "simple": {"wood": "#c8743a", "brass": "#ffd23f", "dial": "#fff3dc", "mark": "#4a4f5a", "hand": "#4a4f5a",
               "line": "#7a4520"},
    "professional": {"wood": "#975f3c", "plinth": "#7a4a2c", "brass": "#e2b843", "dial": "#f8efdc",
                     "mark": "#262b33", "hand": "#262b33", "line": "#4a2e1c"},
}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "one soft camelback wooden hull on a plinth, a chunky brass bezel, dot hour marks, fat soft hands",
        "simple": "a faceted camelback case of straight cuts on a plinth block, a 12-facet brass bezel and dial, "
                  "bar marks, sharp hands",
        "professional": "a real-ratio mahogany camelback case on a moulded plinth with brass bun feet, a thin brass "
                        "bezel, twelve ticks, slim hands and a glass gloss"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Mantelpiece clock", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, size_cm=dict(SIZE), **META)
    DRAW[style](r, J, P)
    r.view("side", {})
    for name, mins in TIMES.items():
        r.state(name, {"hand_hour": {"rotate": round(0.5 * mins, 3)}, "hand_minute": {"rotate": round(6.0 * mins, 3)}})
    r.ground()
    r.data["description"] = (f"{style.capitalize()} mantelpiece clock, dial face on: {LOOK[style]}. The hour and "
                             "minute hands are parts hand_hour / hand_minute turning about the dial centre, drawn "
                             "at ten past ten; time states ten_past_ten (rest), noon, three_oclock, half_past_six, "
                             "quarter_to_nine wind the hands forward to that time.")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "mantelpiece_clock"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"mantelpiece_clock-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
