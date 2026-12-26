#!/usr/bin/env python3
"""Bank in every style from one shared structure (the asset prompt, Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root, on y 0), the same in every style (one rigid piece of scenery: nothing moves);
- ``PROPS``: proportions per style (half widths, column count / spacing, pediment height);
- ``draw_<style>(r, J, P)``: that style's own shapes;
- ``build(style)``: skeleton + drawing + metadata + the lights-on variant.

    python scripts/dev/assets/items/bank.py                    # every style: check sheets (no save)
    python scripts/dev/assets/items/bank.py --style simple --save

A classical bank front: stepped plinth, a colonnade in front of a darker back wall with the doors in the middle
bay and tall windows in the side bays, an entablature and a pediment with a gold coin (dollar sign) emblem.
Styles differ by shape language: rounded = one soft toy hull, four fat pill columns, round-topped door, flat;
simple = crisp cut-card blocks, faceted coin, one straight-chord shade across the lower right of every face;
professional = real-ratio six-column portico with capitals and bases, frieze band, three steps, shaded soffit and
column sides, gloss on the coin.

Rig coords: y down, ground at y 0, x 0 under the centre; light from the top left (shade lower right).
"""
from __future__ import annotations

import argparse
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox")]

from outis_anim import Rig, bounds, chord_split, soft, thick  # noqa: E402

META = dict(id="bank", name="bank", emoji="1F3E6", group="travel_places", subgroup="place-building",
            tags=["bank", "building", "money", "finance", "savings", "city", "columns"],
            kind="place", template="object_rigid", drawn="side", main="stone", tier=1,
            aliases=["bank building", "savings bank"])
REAL_H = 1500

SKELETON = {"body": (None, 0)}

PROPS = {
    "rounded": {"w": 84, "steps": 100, "top": -118, "peak": -156, "cols": (22, 60), "cr": 9},
    "simple": {"w": 84, "steps": 100, "top": -116, "peak": -152, "cols": (22, 62), "cr": 7.5},
    "professional": {"w": 88, "steps": 102, "top": -118, "peak": -146, "cols": (17, 46, 75), "cr": 5.2},
}


def joints(P):
    return {"body": (0, 0)}


def part(r, J, pid):
    parent, z = SKELETON[pid]
    return r.part(pid, list(J[pid]), parent=parent, std=pid, z=z)


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def octagon(cx, cy, rad, n=8):
    return [(cx + rad * math.cos(math.radians(22.5 + 360 * i / n)), cy + rad * math.sin(math.radians(22.5 + 360 * i / n)))
            for i in range(n)]


def s_curve(cx, cy, h, n=10, squash=0.95):
    """Centre line of the dollar sign's S (height h), upper right end to lower left end."""
    ry = h / 4
    rx = ry * squash
    up = [(cx + rx * math.cos(math.radians(a)), cy - ry + ry * math.sin(math.radians(a)))
          for a in [-25 - (245 * i / n) for i in range(n + 1)]]
    lo = [(cx + rx * math.cos(math.radians(a)), cy + ry + ry * math.sin(math.radians(a)))
          for a in [-90 + (245 * i / n) for i in range(1, n + 1)]]
    return up + lo


def dollar(r, cx, cy, h, w, fill, n=10, crisp=False):
    """Dollar sign on the coin: one S stroke plus a bar (stroke none: struck into the coin)."""
    bw = w * 0.8
    r.rect(cx - bw / 2, cy - h / 2 - h * 0.13, bw, h * 1.26, fill, r=0 if crisp else bw / 2.2, stroke="none")
    r.poly(thick(s_curve(cx, cy, h - w, n), w, join="mitre" if crisp else "round",
                 cap="butt" if crisp else "round"), fill, stroke="none")


def cols(P):
    return sorted([-x for x in P["cols"]] + list(P["cols"]))


def draw_rounded(r, J, P):
    w, sw, top, peak, cr = P["w"], P["steps"], P["top"], P["peak"], P["cr"]
    part(r, J, "body")
    r.poly(soft([(-w, -104), (w, -104), (w, -12), (-w, -12)], 10), "$stone", smooth=True)
    r.poly(soft([(-sw, 0), (sw, 0), (sw, -9), (sw - 9, -9), (sw - 9, -18), (-sw + 9, -18), (-sw + 9, -9),
                 (-sw, -9)], [5, 5, 4, 0, 4, 4, 0, 4], 40), "$step", smooth=True)
    r.poly(soft([(-w - 10, top), (w + 10, top), (w + 10, -100), (-w - 10, -100)], 8), "$stone", smooth=True)
    r.poly(soft([(-w - 8, top + 3), (w + 8, top + 3), (0, peak)], [7, 7, 9], 36), "$stone", smooth=True)
    r.rrect(-w + 9, -98, (w - 9) * 2, 82, 7, "$wall", stroke="none")
    r.rrect(-sw + 12, -8, (sw - 12) * 2, 4, 2, "$step.shade", stroke="none")
    r.path("M -12 -16 L -12 -50 Q -12 -64 0 -64 Q 12 -64 12 -50 L 12 -16 Z", "$door", stroke="none")
    for x in (-P["cols"][1] + 20.5, P["cols"][1] - 20.5):
        r.rrect(x - 7, -82, 14, 34, 6, "$window", stroke="none")
    for x in cols(P):
        r.capsule([x, -92], [x, -24], cr, cr, "$stone", stroke="none")
        r.rrect(x - cr - 4, -100, (cr + 4) * 2, 9, 4.5, "$stone", stroke="none")
        r.rrect(x - cr - 3, -24, (cr + 3) * 2, 8, 4, "$stone", stroke="none")
    cy = (top + peak) / 2 + 3
    r.circle(0, cy, 12.5, "$gold", stroke="none")
    dollar(r, 0, cy, 17, 4.6, "$sign")


def draw_simple(r, J, P):
    w, sw, top, peak, cr = P["w"], P["steps"], P["top"], P["peak"], P["cr"]
    part(r, J, "body")
    a, b = (w + 4, -112), (28, 0)

    def lower_right(pc):
        cx, cy = sum(p[0] for p in pc) / len(pc), sum(p[1] for p in pc) / len(pc)
        return (b[0] - a[0]) * (cy - a[1]) - (b[1] - a[1]) * (cx - a[0]) < 0

    def shaded(pts, fill, least=5):
        pieces = [pc for pc in chord_split(pts, a, b, least) if pc]
        lit = [pc for pc in pieces if not lower_right(pc)]
        dark = [pc for pc in pieces if lower_right(pc)]
        lit, dark = (lit[0] if lit else []), (dark[0] if dark else [])
        if lit:
            r.poly(lit, fill, stroke="none")
        if dark:
            r.poly(dark, f"{fill}.shade", stroke="none")
        if not lit and not dark:
            r.poly(pts, fill, stroke="none")

    hall = rect(-w, -104, w, -14)
    r.rrect(-w, -104, w * 2, 90, 2, "$stone")
    r.poly([(-sw, 0), (sw, 0), (sw, -8), (sw - 8, -8), (sw - 8, -16), (-sw + 8, -16), (-sw + 8, -8), (-sw, -8)],
           "$step")
    r.rrect(-w - 8, top, (w + 8) * 2, -102 - top, 2, "$stone")
    ped = [(-w - 10, top + 1), (w + 10, top + 1), (0, peak)]
    r.poly(ped, "$stone")
    shaded(hall, "$stone")
    shaded(rect(-w + 4, -102, w - 4, -16), "$wall")
    shaded(rect(-w - 8, top, w + 8, -102), "$stone")
    shaded([(-w - 6, top - 1), (w + 6, top - 1), (0, peak + 4)], "$stone")
    shaded(rect(-sw + 8, -16, sw - 8, -8), "$step")
    shaded(rect(-sw, -8, sw, 0), "$step")
    r.poly(rect(-w - 8, top, w + 8, top + 5), "$stone.shade", stroke="none")
    r.poly(rect(-w + 4, -102, w - 4, -96), "$wall.shade", stroke="none")
    r.poly(rect(-11, -62, 11, -16), "$door", stroke="none")
    r.poly(rect(-3, -62, 3, -16), "$door.shade", stroke="none")
    for x in (-42, 42):
        r.poly(rect(x - 7, -84, x + 7, -48), "$window", stroke="none")
    for x in cols(P):
        shaded(rect(x - cr, -92, x + cr, -24), "$stone")
        shaded(rect(x - cr - 4, -99, x + cr + 4, -91), "$stone")
        shaded(rect(x - cr - 3, -25, x + cr + 3, -17), "$stone")
    cy = (top + peak) / 2 + 3
    r.poly(octagon(0, cy, 14.5), "$gold", stroke="none")
    dollar(r, 0, cy, 21, 6.3, "$sign", n=7, crisp=True)


def draw_professional(r, J, P):
    w, sw, top, peak, cr = P["w"], P["steps"], P["top"], P["peak"], P["cr"]
    part(r, J, "body")
    r.poly(rect(-w, -100, w, -15), "$stone")
    for i, (hw, y0, y1) in enumerate(((sw, -5, 0), (sw - 5, -10, -5), (sw - 10, -15, -10))):
        r.poly(rect(-hw, y0, hw, y1), "$step")
        r.poly(rect(-hw, y0 + 2.4, hw, y1), "$step.shade", stroke="none")
    r.poly(rect(-w - 6, top, w + 6, -99), "$stone")
    r.poly(rect(-w - 2, top + 7, w + 2, top + 13), "$frieze", stroke="none")
    r.poly(rect(-w - 6, -102, w + 6, -99), "$stone.shade", stroke="none")
    r.poly([(-w - 10, top), (w + 10, top), (0, peak)], "$stone")
    r.poly([(-w + 6, top - 3), (w - 6, top - 3), (0, peak + 7)], "$frieze", stroke="none")
    r.poly(rect(-w - 4, top - 3, w + 4, top), "$stone.shade", stroke="none")
    r.poly(rect(-w + 4, -99, w - 4, -15), "$wall")
    r.poly(rect(-w + 4, -99, w - 4, -93), "$wall.shade", stroke="none")
    r.poly(rect(-10, -60, 10, -15), "$door")
    r.poly(rect(-1.3, -60, 1.3, -15), "$door.shade", stroke="none")
    r.poly(rect(-13, -64, 13, -60), "$stone")
    for x in (-60.5, -31.5, 31.5, 60.5):
        r.poly(rect(x - 6, -82, x + 6, -44), "$window")
        r.poly(rect(x - 1.3, -82, x + 1.3, -44), "$window.shade", stroke="none")
    for x in cols(P):
        r.poly(rect(x - cr, -92, x + cr, -21), "$stone")
        r.poly(rect(x + cr * 0.25, -92, x + cr - 0.6, -21), "$stone.shade", stroke="none")
        r.poly(rect(x - cr - 2.5, -98, x + cr + 2.5, -92), "$stone")
        r.poly(rect(x - cr - 2.5, -21, x + cr + 2.5, -16), "$stone")
    cy = (top + peak) / 2 + 4
    r.circle(0, cy, 9, "$gold")
    dollar(r, 0.4, cy, 12, 2.4, "$sign")
    r.poly([(-6.5, cy - 3), (-4.4, cy - 6.8), (-2.2, cy - 7.6), (-4.6, cy - 4)], "#ffffff", stroke="none")


COLOURS = {
    "rounded": {"stone": "#ebe7df", "wall": "#b7bfcb", "step": "#a6adb8", "door": "#a0663a", "window": "#bfe3ff",
                "gold": "#f0b040", "sign": "#8a5a10", "line": "#36342f"},
    "simple": {"stone": "#e6e2d8", "wall": "#b3b9c3", "step": "#9aa3ad", "door": "#9a6034", "window": "#bfe3ff",
               "gold": "#ffd23f", "sign": "#a8761c", "line": "#57534b"},
    "professional": {"stone": "#e4e0d6", "wall": "#bcc0c6", "frieze": "#d3cec2", "step": "#9b9ea3",
                     "door": "#7a5233", "window": "#a9cbe8", "gold": "#e2b843", "sign": "#8c6a1c",
                     "line": "#4b4842"},
}
LIGHTS = {s: {"window": "#ffd23f" if s != "professional" else "#e2b843"} for s in COLOURS}
DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
LOOK = {"rounded": "a soft toy temple front with four fat pill columns and a round-topped door",
        "simple": "crisp cut-card blocks, square columns and one straight shade cut",
        "professional": "a six-column portico with capitals, a frieze band and three steps"}


def build(style: str) -> Rig:
    P = PROPS[style]
    J = joints(P)
    r = Rig("Bank", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.asset(style=style, **META)
    DRAW[style](r, J, P)
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(size_cm={"h": REAL_H, "w": round(REAL_H * (x1 - x0) / (y1 - y0), -1)})
    r.view("side", {})
    r.variant("lights", "on", colours=LIGHTS[style])
    r.data["description"] = (f"{style.capitalize()} bank, front facade ({LOOK[style]}): pale stone columns and "
                             "pediment with a gold coin emblem, grey steps, brown doors; large scenery "
                             "(no motion); variant lights on (warm windows).")
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "U23g", "batch9",
                                                  "bank"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"bank-{name}-sheet{('-' + a.tag) if a.tag else ''}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
