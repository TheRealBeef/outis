#!/usr/bin/env python3
""""flute" in every style (rounded, simple, professional) from one shared structure (the asset prompt,
Manual/Agent/Guides/Making assets).

- ``SKELETON``: body (root: the tube with its joint rings, lip plate and blow hole) + piece_1 ... piece_5 (the round
  keys on top; the default motion ``ripple`` pops them one after another, a fingering run) + grip (drawing-less: the
  palm of the holding hand) + hold (drawing-less: where the other hand's fingers lie), the same in every style;
- ``PROPS``: per style the tube's length and thickness, the lip plate and the keys;
- ``draw_<style>(r, P, F)``: that style's own construction;
- ``build(style)``: skeleton + drawing + metadata + wear hint.

    python scripts/dev/assets/items/flute.py                      # every style: check sheets (no save)
    python scripts/dev/assets/items/flute.py --style simple --save

Side view of a concert flute, mouth end at the upper left, foot a little lower at the right: the way it is played by
someone facing right (a held thing keeps the way it is drawn).

Local coords: u along the tube from the mouth end (0) to the foot (L), v across it (- = the keys' side); turned ANGLE,
then r.ground() stands the lowest point on y 0 and centres x.
"""
from __future__ import annotations

import argparse
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(HERE))))
sys.path[:0] = [ROOT, os.path.join(ROOT, "docker", "sandbox"), HERE]

from outis_anim import Rig, bounds, fillet, soft  # noqa: E402

META = dict(id="flute", name="flute", emoji="1FA88", group="objects", subgroup="musical-instrument",
            tags=["flute", "woodwind", "instrument", "music", "melody", "orchestra", "band", "play", "holdable"],
            kind="object", template="object_rigid", drawn="side", main="silver", tier=2,
            aliases=["concert flute", "transverse flute"])

KEYS = ("piece_1", "piece_2", "piece_3", "piece_4", "piece_5")
SKELETON = {"body": (None, 0), **{k: ("body", 1) for k in KEYS}, "grip": ("body", 2), "hold": ("body", 2)}

ANGLE = 22.0

PROPS = {  # T tube thickness, lip = plate centre / half length / height, k0 .. k1 = the keys' span, kr / kh a key
    "rounded": {"L": 196, "T": 17, "lip": (24, 15, 9), "k0": 74, "k1": 166, "kr": 8, "kh": 8, "rings": (50, 182)},
    "simple": {"L": 206, "T": 14, "lip": (25, 13, 7), "k0": 78, "k1": 176, "kr": 7, "kh": 7, "rings": (52, 192)},
    "professional": {"L": 226, "T": 10, "lip": (28, 12, 5), "k0": 84, "k1": 194, "kr": 6, "kh": 4.6,
                     "rings": (58, 208)},
}

COLOURS = {
    "rounded": {"silver": "#b8c4d2", "ring": "#8592a3", "key": "#e6edf5", "gold": "#ffc12e", "hole": "#5a3a10",
                "line": "#2f3a48"},
    "simple": {"silver": "#b8c4d2", "ring": "#848e9b", "key": "#e2e8ef", "gold": "#f2b632", "hole": "#5f4a1c",
               "line": "#4a525e"},
    "professional": {"silver": "#c4cad1", "ring": "#878e98", "key": "#eceff2", "gold": "#d9ae48", "hole": "#4a3a1c",
                     "line": "#42464d"},
}
LINE_W = {"rounded": 3, "simple": 3, "professional": 2}
SIZE_L = 67.0
GRIP, HOLD = 0.2, 0.52


class Frame:
    """Local (u, v) -> rig px: turned to ANGLE, foot down."""

    def __init__(self):
        a = math.radians(ANGLE)
        self.c, self.s = math.cos(a), math.sin(a)

    def __call__(self, pts):
        return [(round(u * self.c - v * self.s, 2), round(u * self.s + v * self.c, 2)) for u, v in pts]

    def pt(self, u, v):
        return list(self([(u, v)])[0])


def box(u0, u1, v0, v1):
    return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]


def key_us(P):
    return [P["k0"] + (P["k1"] - P["k0"]) * i / (len(KEYS) - 1) for i in range(len(KEYS))]


def tube(r, P, F, corner, smooth):
    h = P["T"] / 2
    pts = F(box(0, P["L"], -h, h))
    r.poly(soft(pts, [corner] * 4, 60) if smooth else fillet(pts, [corner] * 4, 2), "$silver", smooth=smooth)


def shade(r, P, F, inset, v0):
    h = P["T"] / 2
    r.poly(F(box(inset, P["L"] - inset, v0 * h, h - 1.4)), "$silver.shade", stroke="none")


def rings(r, P, F, w):
    h = P["T"] / 2
    for u in P["rings"]:
        r.poly(F(box(u - w, u + w, -h + 0.8, h - 0.8)), "$ring", stroke="none")


def lip(r, P, F, smooth):
    u, w, h = P["lip"]
    top = -P["T"] / 2
    pts = F([(u - w, top + h * 0.7), (u - w * 0.7, top - h * 0.35), (u + w * 0.7, top - h * 0.35),
             (u + w, top + h * 0.7)])
    r.poly(soft(pts, [h * 0.5] * 4, 32) if smooth else fillet(pts, [1.5] * 4, 2), "$gold", smooth=smooth)
    hole = F(box(u - w * 0.32, u + w * 0.32, top - h * 0.05, top + h * 0.32))
    r.poly(hole, "$hole", stroke="none")


def keys(r, P, F, smooth):
    top = -P["T"] / 2
    for pid, u in zip(KEYS, key_us(P)):
        r.part(pid, F.pt(u, top), parent="body", z=1)
        pts = F(box(u - P["kr"], u + P["kr"], top - P["kh"] * 0.6, top + P["kh"] * 0.4))
        c = P["kh"] * 0.48
        r.poly(soft(pts, [c] * 4, 28) if smooth else fillet(pts, [1.5] * 4, 2), "$key", smooth=smooth)


def draw_rounded(r, P, F):
    tube(r, P, F, 7, True)
    shade(r, P, F, 7, 0.3)
    rings(r, P, F, 4)
    lip(r, P, F, True)
    keys(r, P, F, True)


def draw_simple(r, P, F):
    tube(r, P, F, 2, False)
    shade(r, P, F, 2, 0.1)
    rings(r, P, F, 3.5)
    lip(r, P, F, False)
    keys(r, P, F, False)


def draw_professional(r, P, F):
    tube(r, P, F, 1.5, False)
    shade(r, P, F, 1.5, 0.25)
    h = P["T"] / 2
    for a, b in ((3, 14), (64, 78), (P["rings"][1] + 4, P["L"] - 3)):
        r.poly(F(box(a, b, -h + 1.8, -h + 3.6)), "#ffffff", stroke="none")
    rings(r, P, F, 2.4)
    lip(r, P, F, True)
    keys(r, P, F, True)


DRAW = {"rounded": draw_rounded, "simple": draw_simple, "professional": draw_professional}
LOOK = {"rounded": "a chunky toy tube with five fat soft keys", "simple": "a straight cut-card tube with block keys",
        "professional": "a slim gleaming tube with fine rings and low keys"}


def build(style: str) -> Rig:
    P, F = PROPS[style], Frame()
    r = Rig("Flute", "object", line={"colour": "$line", "width": LINE_W[style]}, colours=COLOURS[style])
    r.part("body", F.pt(P["L"] / 2, 0), parent=None, std="body", z=0)
    DRAW[style](r, P, F)
    r.part("grip", F.pt(P["L"] * GRIP, 0), parent="body", z=2)
    r.part("hold", F.pt(P["L"] * HOLD, 0), parent="body", z=2)
    r.ground()
    x0, y0, x1, y1 = bounds(r.shapes())
    k = SIZE_L / P["L"]
    r.asset(style=style, size_cm={"h": round((y1 - y0) * k, 1), "w": round((x1 - x0) * k, 1), "d": 3.0}, **META)
    r.wear("hand_r", "grip", fit="held")
    r.data["description"] = (f"{style.capitalize()} concert flute seen from the side, mouth end at the upper left, "
                             f"foot lower at the right, as it is played: {LOOK[style]}; silver, a gold lip plate. "
                             "Part hold = where the second hand lies. " + r.wear_text())
    return r


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--style", action="append", help="only these styles")
    ap.add_argument("--out", default=os.path.join(ROOT, "_scratch", "assets", "flute"), help="folder for check sheets")
    ap.add_argument("--tag", default="", help="file name suffix (iteration)")
    ap.add_argument("--save", action="store_true", help="write the packs when the self-check is clear")
    a = ap.parse_args(argv)
    from src.gallery.visuals import asset_sheet as SH
    from src.gallery.visuals import assets as AS
    os.makedirs(a.out, exist_ok=True)
    for name in a.style or list(DRAW):
        raw = build(name).data
        sheet, found = SH.check_sheet(raw)
        sheet.save(os.path.join(a.out, f"flute-{name}-sheet{a.tag}.png"))
        if a.save and not found:
            print("saved", AS.save_item(raw))
        print(name, "issues:", found or "none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
