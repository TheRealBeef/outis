#!/usr/bin/env python3
""""carpentry saw" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the steel blade, teeth down) + handle (the closed wooden grip at the heel, its own part)
  + grip (drawing-less: the palm inside the handle), the same in every style;
- ``PROPS``: per style the blade's length, depths, teeth and the handle's size;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + wear hint.

    python scripts/dev/assets/items/carpentry_saw.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/carpentry_saw.py --style simple --save

Side view of a hand saw, handle at the left, blade to the right with its toe a little lower and the teeth down: the
way it is held at work (a held thing keeps the way it is drawn).

Local coords: u along the blade from the palm (0) to the toe (L), v across it (+ = the teeth); turned ANGLE, then
r.ground() stands the lowest point on y 0 and centres x.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, fillet, shade_split, soft  # noqa: E402

META = dict(id="carpentry_saw", name="carpentry saw", emoji="1FA9A", group="objects", subgroup="tool",
            tags=["saw", "hand saw", "handsaw", "tool", "wood", "cut", "carpenter", "carpentry", "workshop", "diy"],
            kind="object", template="object_rigid", drawn="side", main="metal", tier=2,
            aliases=["hand saw", "handsaw", "wood saw"])

SKELETON = {"body": (None, 0), "handle": ("body", 1), "grip": ("body", 2)}

ANGLE = 12.0

PROPS = {  # U0 blade's heel, Vt / Vb its top / tooth line at the heel, toe_t / toe_b at the toe, n teeth, td their depth
    "rounded": {"L": 142, "U0": 22, "Vt": -20, "Vb": 24, "toe_t": -6, "toe_b": 20, "n": 8, "td": 9,
                "Hl": -30, "Hr": 38, "Ht": -36, "Hb": 36, "bar": 15},
    "simple": {"L": 150, "U0": 19, "Vt": -20, "Vb": 23, "toe_t": -7, "toe_b": 17, "n": 11, "td": 7,
               "Hl": -22, "Hr": 34, "Ht": -32, "Hb": 32, "bar": 15},
    "professional": {"L": 176, "U0": 21, "Vt": -19, "Vb": 20, "toe_t": -6, "toe_b": 11, "n": 24, "td": 4,
                     "Hl": -19, "Hr": 32, "Ht": -29, "Hb": 30, "bar": 12},
}

COLOURS = {
    "rounded": {"metal": "#b8c4d2", "wood": "#e08a3c", "screw": "#ffd23f", "line": "#4a3222"},
    "simple": {"metal": "#b8c4d2", "wood": "#d9853b", "screw": "#ffd23f", "line": "#5f5148"},
    "professional": {"metal": "#b4bac1", "wood": "#a9683f", "screw": "#e2b843", "line": "#42464d"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE_W = 58.0


class Frame:
    """Local (u, v) -> rig px: turned to ANGLE, toe down."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [(round(u * self.c - v * self.s, 2), round(u * self.s + v * self.c, 2)) for u, v in pts]

    def pt(self, u, v):
        return list(self([(u, v)])[0])


def tooth_line(P, u):
    return P["Vb"] + (P["toe_b"] - P["Vb"]) * (u - P["U0"]) / (P["L"] - P["U0"])


def back_line(P, u):
    return P["Vt"] + (P["toe_t"] - P["Vt"]) * (u - P["U0"]) / (P["L"] - P["U0"])


def teeth(P, u0, u1, lean):
    """The tooth points (local) from the toe (u1) back to u0: tips ``td`` under the tooth line, each leaning by
    ``lean`` of its width towards the toe."""
    n, out = P["n"], []
    w = (u1 - u0) / n
    for i in range(n):
        a = u1 - i * w
        tip = a - w * (0.5 - lean)
        out += [(a, tooth_line(P, a)), (tip, tooth_line(P, tip) + P["td"])]
    return out + [(u0, tooth_line(P, u0))]


def blade_outline(P, lean):
    L, u0 = P["L"], P["U0"]
    start = P["Hr"] + 4
    return [(u0, back_line(P, u0)), (L - 6, back_line(P, L - 6)), (L, back_line(P, L) + 7)] \
        + teeth(P, start, L, lean) + [(u0, tooth_line(P, u0))]


def handle_outline(P):
    """The handle (local) from its top horn round: a closed grip, its front edge slanting down on to the blade."""
    hl, hr, ht, hb = P["Hl"], P["Hr"], P["Ht"], P["Hb"]
    return [(hl - 2, ht), (hr - 12, ht + 6), (hr, ht + 24), (hr - 8, hb - 16), (hr - 16, hb), (hl + 2, hb),
            (hl - 3, hb * 0.45), (hl + 1, 0), (hl - 3, ht * 0.5)]


def handle_hole(P):
    """The finger hole (local): right of the grip bar, narrower at the bottom."""
    a, ht, hb, b = P["Hl"] + P["bar"], P["Ht"], P["Hb"], P["bar"]
    r = P["Hr"] - b * 1.25
    return [(a, ht + b * 1.05), (r - 2, ht + b * 1.15), (r, 0), (r - 6, hb - b), (a + 1, hb - b)]


def start(r, P, F):
    r.part("body", F.pt(P["U0"], 0), parent=None, std="body", z=0)


def handle_part(r, P, F):
    r.part("handle", F.pt(P["U0"], 0), parent="body", z=1)


def draw_rounded(r, P, F):
    start(r, P, F)
    pts = blade_outline(P, 0.0)
    r.poly(soft(F(pts), [2, 7, 7] + [1, 2.5] * P["n"] + [1, 2], 110), "$metal", smooth=True)
    handle_part(r, P, F)
    r.poly(soft(F(handle_outline(P)), [11, 12, 12, 10, 12, 12, 10, 14, 10], 60), "$wood", smooth=True,
           holes=[soft(F(handle_hole(P)), [6, 6, 6, 6, 6], 32)])
    r.circle(*F.pt(P["Hr"] - 11, -2), 4.4, "$screw", stroke="none")


def draw_simple(r, P, F):
    start(r, P, F)
    pts = blade_outline(P, 0.2)
    r.poly(fillet(F(pts), [1, 3, 3] + [0, 0] * P["n"] + [0, 1], 2), "$metal")
    u0, u1 = P["Hr"] - 6, P["L"] - 4
    r.poly(F([(u0, back_line(P, u0) * 0.1 + 6), (u1, 4), (u1, tooth_line(P, u1) - 1),
              (u0, tooth_line(P, u0) - 1)]), "$metal.shade", stroke="none")
    handle_part(r, P, F)
    hole = fillet(F(handle_hole(P)), [2, 2, 2, 2, 2], 2)
    r.poly(fillet(F(handle_outline(P)), [4, 4, 3, 3, 4, 4, 3, 3, 3], 2), "$wood", holes=[hole])
    hl, hb, hr, b = P["Hl"], P["Hb"], P["Hr"], P["bar"]
    r.poly(F([(hl + 1, hb - b * 0.55), (hr - 13, hb - b * 0.55), (hr - 16.5, hb - 1.5), (hl + 4, hb - 1.5)]),
           "$wood.shade", stroke="none")
    r.circle(*F.pt(P["Hr"] - 9, -2), 4.2, "$screw", stroke="none")


def draw_professional(r, P, F):
    start(r, P, F)
    pts = blade_outline(P, 0.3)
    r.poly(fillet(F(pts), [1, 3, 4] + [0, 0] * P["n"] + [0, 1], 3), "$metal")
    u0, u1 = P["Hr"] - 4, P["L"] - 2
    r.poly(F([(u0, tooth_line(P, u0) - 7), (u1, tooth_line(P, u1) - 5), (u1, tooth_line(P, u1) - 0.6),
              (u0, tooth_line(P, u0) - 0.6)]), "$metal.shade", stroke="none")
    a, b = P["Hr"] + 8, P["L"] - 26
    r.poly(F([(a, back_line(P, a) + 4), (b, back_line(P, b) + 3.4), (b - 6, back_line(P, b) + 6.4),
              (a, back_line(P, a) + 7.6)]), "#ffffff", stroke="none")
    handle_part(r, P, F)
    r.poly(soft(F(handle_outline(P)), [6, 9, 9, 8, 7, 7, 8, 14, 9], 90), "$wood", smooth=True,
           holes=[soft(F(handle_hole(P)), [6, 6, 8, 5, 5], 40)])
    hl, hb, hr, bar = P["Hl"], P["Hb"], P["Hr"], P["bar"]
    r.poly(soft(F([(hl + 3, hb - bar * 0.55), (hr - 14, hb - bar * 0.55), (hr - 18, hb - 1.2), (hl + 4, hb - 1.2)]),
                [2, 2, 2, 2], 20), "$wood.shade", stroke="none", smooth=True)
    r.poly(soft(F([(hl + 3, P["Ht"] + 2.5), (hr - 16, P["Ht"] + 7), (hr - 16, P["Ht"] + 9.5), (hl + 3, P["Ht"] + 5.5)]),
                [1, 1, 1, 1], 16), "$wood.light", stroke="none", smooth=True)
    for u, v in ((hr - 7, -3), (hr - 11, 10)):
        r.circle(*F.pt(u, v), 2.4, "$screw", stroke="none")


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky blade with a few big soft teeth and a fat ring handle",
        "simple": "a cut-card blade with straight triangle teeth, one shade strip, and a block handle",
        "professional": "a slim tapering blade with fine teeth and a gloss streak, a shaped handle with two brass "
                        "screws"}


def build(style: str) -> Rig:
    P, F = PROPS[style], Frame()
    r = Rig("Carpentry saw", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    DRAW[style](r, P, F)
    r.part("grip", F.pt(P["Hl"] + P["bar"] / 2, 0), parent="body", z=2)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    r.asset(style=style, size_cm={"h": round(SIZE_W * (y1 - y0) / (x1 - x0), 1), "w": SIZE_W, "d": 3.0}, **META)
    r.wear("hand_r", "centre", fit="held")
    r.data["description"] = (f"{style.capitalize()} hand saw seen from the side, handle at the left, toe a little "
                             f"lower, teeth down: {LOOK[style]}; grey steel, orange-brown wood. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "carpentry_saw"),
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
        sheet.save(os.path.join(a.out, f"carpentry_saw-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
